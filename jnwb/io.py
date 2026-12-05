"""Streaming array slice reader for NPZ archives without full-file RAM allocation.

Provides memory-bounded streaming access to arrays stored in .npz files (both compressed
via ZIP_DEFLATED and uncompressed via ZIP_STORED), strictly preserving data types, shapes,
and memory layouts.
"""
from __future__ import annotations

import functools
import io
import itertools
import zipfile
from pathlib import Path
from typing import Tuple, Union

import numpy as np

__all__ = ["stream_npz_array"]

# Supported zip compression methods for NPZ archives
SUPPORTED_COMPRESSIONS = frozenset({zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED})


def _read_skip(f, n_bytes: int, chunk_size: int = 65536) -> None:
    """Discard n_bytes from a sequential stream without accumulating memory in a buffer."""
    mv = memoryview(bytearray(chunk_size))
    while n_bytes > 0:
        take = min(n_bytes, chunk_size)
        n_read = f.readinto(mv[:take])
        if n_read == 0:
            raise EOFError("Unexpected EOF while streaming NPZ archive entry")
        n_bytes -= n_read


def _read_exact(f, buf) -> None:
    """Fill buf from the stream, failing if the entry ends first rather than leaving it unset."""
    if f.readinto(buf) != memoryview(buf).nbytes:
        raise EOFError("Unexpected EOF while streaming NPZ archive entry")


def _seek_skip(f, n_bytes: int) -> None:
    """Advance a stored (uncompressed) archive entry by n_bytes without reading them.

    ``ZipExtFile.seek`` clamps a target past the end of the entry instead of failing, so the
    landing position is checked: a header that promises more elements than the entry holds must
    fail here as it does through ``_read_skip``.
    """
    target = f.tell() + n_bytes
    if f.seek(target) != target:
        raise EOFError("Unexpected EOF while streaming NPZ archive entry")


@functools.lru_cache(maxsize=None)
def _stored_seek_is_reliable() -> bool:
    """Whether this interpreter's ``ZipExtFile.seek`` reads a stored entry correctly afterwards.

    CPython 3.12.0 loses count of the bytes left in a stored entry after a seek that lands inside
    its read buffer, so the reads that follow end early and a valid archive fails as truncated.
    One such seek on an in-memory archive decides it; where it fails, skipped bytes are read.
    """
    payload = bytes(range(256)) * 32
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("probe", payload)
    try:
        with zipfile.ZipFile(raw) as zf, zf.open("probe") as f:
            f.read(1)
            return f.seek(2) == 2 and f.read() == payload[2:]
    except Exception:
        return False


def _build_axis_index_plan(
    shape: Tuple[int, ...],
    fortran_order: bool,
    slice_tuple: Union[slice, int, Tuple[Union[slice, int], ...]],
) -> tuple[list[tuple[int, int, int]], Tuple[int, ...], Tuple[Union[int, slice], ...], list[int], str]:
    """Validate ``slice_tuple`` and build the per-axis slice plan and element strides."""
    # NumPy validates the index against a zero-stride array of the same shape, which costs no
    # memory, so every index NumPy rejects raises NumPy's own error (IndexError for too many
    # indices, an out-of-range integer or a non-integer scalar; ValueError for a zero step).
    np.broadcast_to(np.empty((), dtype=np.uint8), shape)[slice_tuple]
    items = slice_tuple if isinstance(slice_tuple, tuple) else (slice_tuple,)

    # On a 0-d array no axis pairs with an index, so every item is checked here, and NumPy's
    # ``...`` (the scalar itself) is the one allowed. On an array with axes only the items that pair
    # with an axis are checked; an item past the last axis keeps NumPy's IndexError, as before.
    for s in (items if not shape else items[:len(shape)]):
        if isinstance(s, slice) or (isinstance(s, (int, np.integer)) and not isinstance(s, bool)):
            continue
        if s is Ellipsis and not shape:
            continue
        raise TypeError(
            "slice_tuple holds integers and slices only; got "
            f"{type(s).__name__}, which NumPy reads as a different kind of index"
        )

    slices = []
    for s, dim in zip(items, shape):
        if isinstance(s, slice):
            slices.append(s)
        else:
            i = int(s) + dim if int(s) < 0 else int(s)
            slices.append(slice(i, i + 1, 1))
    while len(slices) < len(shape):
        slices.append(slice(None))

    # An integer index removes its axis, as in NumPy; the stream reads it as a length-1 slice.
    drop_int_axes = tuple(
        0 if isinstance(s, (int, np.integer)) else slice(None) for s in items
    )
    indices = [s.indices(dim) for s, dim in zip(slices, shape)]
    out_shape = tuple(len(range(*idx)) for idx in indices)
    order = "F" if fortran_order else "C"

    ndim = len(shape)
    elem_strides = [1] * ndim
    if fortran_order:
        for i in range(1, ndim):
            elem_strides[i] = elem_strides[i - 1] * shape[i - 1]
    else:
        for i in range(ndim - 2, -1, -1):
            elem_strides[i] = elem_strides[i + 1] * shape[i + 1]

    return indices, out_shape, drop_int_axes, elem_strides, order


def _forward_to_elem(f, skip, itemsize: int, curr_elem: int, target_elem: int) -> int:
    """Advance ``f`` from ``curr_elem`` to ``target_elem`` and return the new position."""
    diff_elems = target_elem - curr_elem
    if diff_elems < 0:
        raise ValueError(
            f"Internal streaming error: target element {target_elem} < current element {curr_elem}"
        )
    if diff_elems > 0:
        skip(f, diff_elems * itemsize)
        return target_elem
    return curr_elem


def _stream_contiguous_fast_axis(
    f,
    skip,
    out: np.ndarray,
    ranges: list[range],
    elem_strides: list[int],
    fast_axis: int,
    itemsize: int,
    dtype: np.dtype,
) -> None:
    ndim = len(ranges)
    fast_range = ranges[fast_axis]
    block_len = len(fast_range)
    block_bytes = block_len * itemsize
    fast_start_elem = fast_range.start * elem_strides[fast_axis]

    other_axes = [ax for ax in range(ndim) if ax != fast_axis]
    # To preserve monotonic forward streaming, sort other_axes by descending stride so that
    # the dimension with smallest stride varies in the innermost loop of itertools.product.
    other_axes.sort(key=lambda ax: elem_strides[ax], reverse=True)
    # Each outer axis is walked in ascending element order; a negative step is walked
    # reversed and written to its output position, which the index below computes.
    other_ranges = [ranges[ax] if ranges[ax].step > 0 else ranges[ax][::-1] for ax in other_axes]
    other_strides = [elem_strides[ax] for ax in other_axes]

    curr_elem = 0
    for outer_coords in itertools.product(*other_ranges):
        outer_elem_offset = sum(c * s for c, s in zip(outer_coords, other_strides))
        curr_elem = _forward_to_elem(f, skip, itemsize, curr_elem, outer_elem_offset + fast_start_elem)

        coord_map = dict(zip(other_axes, outer_coords))
        out_slice = [
            slice(None) if ax == fast_axis else (coord_map[ax] - ranges[ax].start) // ranges[ax].step
            for ax in range(ndim)
        ]

        dest_sub = out[tuple(out_slice)]
        if dest_sub.flags.c_contiguous or dest_sub.flags.f_contiguous:
            _read_exact(f, dest_sub.data)
        else:
            buf = bytearray(block_bytes)
            _read_exact(f, buf)
            out[tuple(out_slice)] = np.frombuffer(buf, dtype=dtype)
        curr_elem += block_len


def _stream_elementwise(
    f,
    skip,
    out: np.ndarray,
    ranges: list[range],
    elem_strides: list[int],
    itemsize: int,
    dtype: np.dtype,
) -> None:
    ndim = len(ranges)
    flat_tasks = [
        (sum(ranges[ax][out_idx[ax]] * elem_strides[ax] for ax in range(ndim)), out_idx)
        for out_idx in np.ndindex(*out.shape)
    ]
    flat_tasks.sort(key=lambda t: t[0])

    item_buf = bytearray(itemsize)
    mv_item = memoryview(item_buf)
    curr_elem = 0
    for elem_offset, out_idx in flat_tasks:
        curr_elem = _forward_to_elem(f, skip, itemsize, curr_elem, elem_offset)
        _read_exact(f, mv_item)
        curr_elem += 1
        out[out_idx] = np.frombuffer(item_buf, dtype=dtype)[0]


def _stream_slice(
    f,
    shape: Tuple[int, ...],
    fortran_order: bool,
    dtype: np.dtype,
    slice_tuple: Union[slice, int, Tuple[Union[slice, int], ...]],
    seekable: bool = False,
) -> np.ndarray:
    """Stream sliced elements from an open .npy stream in monotonic element order."""
    indices, out_shape, drop_int_axes, elem_strides, order = _build_axis_index_plan(
        shape, fortran_order, slice_tuple
    )

    if not shape:
        buf = bytearray(dtype.itemsize)
        _read_exact(f, buf)
        return np.frombuffer(buf, dtype=dtype).reshape(()).copy()

    if any(s == 0 for s in out_shape):
        return np.empty(out_shape, dtype=dtype, order=order)[drop_int_axes]

    ranges = [range(*idx) for idx in indices]
    itemsize = dtype.itemsize
    fast_axis = 0 if fortran_order else len(shape) - 1
    is_fast_contiguous = (ranges[fast_axis].step == 1 and elem_strides[fast_axis] == 1)

    out = np.empty(out_shape, dtype=dtype, order=order)
    # A stored entry seeks past what the slice skips, so time follows what is read. A compressed
    # entry has no random access and must be decompressed up to the last selected element.
    skip = _seek_skip if seekable else _read_skip

    if is_fast_contiguous and len(ranges[fast_axis]) > 0:
        _stream_contiguous_fast_axis(f, skip, out, ranges, elem_strides, fast_axis, itemsize, dtype)
    else:
        _stream_elementwise(f, skip, out, ranges, elem_strides, itemsize, dtype)

    return out[drop_int_axes]


def _read_npy_header(f) -> tuple[Tuple[int, ...], bool, np.dtype]:
    version = np.lib.format.read_magic(f)
    if version == (1, 0):
        return np.lib.format.read_array_header_1_0(f)
    if version == (2, 0):
        return np.lib.format.read_array_header_2_0(f)
    return np.lib.format._read_array_header(f, version)


def stream_npz_array(
    file_path: Union[str, Path],
    key: str,
    slice_tuple: Union[slice, int, Tuple[Union[slice, int], ...]] = (slice(None),),
) -> np.ndarray:
    """Stream a memory-bounded slice from an uncompressed or compressed NPZ archive.

    Streams chunked array slices directly from the underlying archive without loading
    the full array into RAM. Supports both standard uncompressed archives (ZIP_STORED)
    and compressed archives (ZIP_DEFLATED). Preserves exact dtype, shape, and Fortran/C
    memory order.

    Time depends on the compression. A stored archive (``np.savez``) seeks past what the slice
    skips, so time follows the number of elements read. A compressed archive
    (``np.savez_compressed``) is decompressed from the start of the array to its last selected
    element. Seeking means the entry's CRC-32 is checked only when the slice skips nothing;
    read the whole array to verify the file. Where the interpreter's ``zipfile`` miscounts a
    stored entry after a seek (CPython 3.12.0), a stored archive is read forward instead.

    Args:
        file_path: Path to the .npz archive on disk.
        key: Array key within the archive (with or without '.npy' suffix).
        slice_tuple: A slice, an integer, or a tuple of them, applied as NumPy applies it:
            ``(slice(1, 4), -1)`` on shape ``(5, 6, 7)`` gives shape ``(3, 7)``, because an
            integer removes its axis.

    Returns:
        np.ndarray: Sliced array with preserved dtype and memory order.


    Raises:
        FileNotFoundError: If file_path does not exist on disk.
        KeyError: If key is not present in the NPZ archive.
        IndexError: Where NumPy raises it: too many indices, an integer out of bounds for its
                    axis, or a scalar index that is not an integer. A ``None`` item at a position
                    past the last axis, as in ``(0, None)`` on a 1-D array, also raises it, with
                    "too many indices", where NumPy returns the array with that new axis.
        TypeError: For an index NumPy accepts that is not an integer or a slice (``...``,
                   ``None``, a boolean, an array or a list). On a 0-d array ``...`` returns the
                   0-d array as NumPy does; every other such index is refused, as on an array with
                   axes.
        ValueError: If archive is corrupt, compression method is unsupported,
                    array format/header is invalid, or layout is unsupported (e.g. object dtype);
                    and for a slice step of zero, as in NumPy.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"NPZ archive not found: {path}")


    entry_name = key if key.endswith(".npy") else f"{key}.npy"

    try:
        zf = zipfile.ZipFile(path, mode="r")
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Corrupt or invalid NPZ archive: {path}") from exc
    except Exception as exc:
        raise ValueError(f"Could not open NPZ archive {path}: {exc}") from exc

    with zf:
        if entry_name not in zf.namelist():
            avail = [n[:-4] if n.endswith(".npy") else n for n in zf.namelist()]
            raise KeyError(f"Key '{key}' not found in archive {path}. Available keys: {avail}")

        info = zf.getinfo(entry_name)
        if info.compress_type not in SUPPORTED_COMPRESSIONS:
            raise ValueError(
                f"Unsupported compression method {info.compress_type} for key '{key}' in {path}. "
                "Supported methods are ZIP_STORED (0) and ZIP_DEFLATED (8)."
            )

        try:
            with zf.open(entry_name, mode="r") as f:
                shape, fortran_order, dtype = _read_npy_header(f)

                if dtype.hasobject:
                    raise ValueError(
                        f"Unsupported array layout: object dtype arrays cannot be streamed from {path}"
                    )

                return _stream_slice(
                    f=f,
                    shape=shape,
                    fortran_order=fortran_order,
                    dtype=dtype,
                    slice_tuple=slice_tuple,
                    seekable=(
                        info.compress_type == zipfile.ZIP_STORED
                        and f.seekable()
                        and _stored_seek_is_reliable()
                    ),
                )
        except (KeyError, ValueError, IndexError, TypeError):
            raise
        except Exception as exc:
            raise ValueError(f"Failed to stream array '{key}' from corrupt archive {path}: {exc}") from exc
