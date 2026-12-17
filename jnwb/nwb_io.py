"""NWB file I/O with scoped HDMF builder repairs for malformed files.

The module is not exported. Five of its names are, because a caller meets them without asking:
``MissingRequiredNWBFieldError``, which a read raises; ``read_nwb`` and ``nwb_read_io``, whose
``allow_missing`` waives that refusal; ``SqueezedAttributeWarning``, which a read of a
repaired file emits; and ``ContainerTypeContradictionWarning``, which ``inspect`` emits on a
contradicted type. Each is reachable as ``jnwb.<name>`` with nothing but ``import jnwb``.

Repairs apply only while a jnwb-owned read is active. ``import jnwb`` does not alter
HDMF global state.

Concurrency: repairs temporarily replace ``BuildManager.construct`` on the class.
Another thread calling PyNWB/HDMF during that window inherits the patched method.
There is no smaller hook in the HDMF read path that avoids class-level replacement.
"""
from __future__ import annotations

import threading
import warnings
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ContextManager, Iterator, Sequence, Tuple, Union

import numpy as np
from pynwb import NWBFile, NWBHDF5IO

from jnwb._nwb_common import _REPAIR_SEQUENCE_ATTRIBUTES as _SEQUENCE_ATTRIBUTES

PathLike = Union[str, Path]
#: What every path-or-handle entry point in `nwb_events` and `nwb_inspect` accepts.
NWBInput = Union[PathLike, NWBFile]

_patch_depth = 0
_patch_lock = threading.Lock()
_saved_construct: Any = None

#: Required NWB fields the caller has opted to tolerate for the duration of one read, and the
#: attributes the repair squeezed during it. The HDMF patch is class-level and depth-counted, so
#: per-read state cannot ride on a parameter: a ContextVar keeps it scoped to the calling context
#: and out of the way of another thread reading a different file through the same patched method.
_ALLOW_MISSING: ContextVar[frozenset] = ContextVar("_ALLOW_MISSING", default=frozenset())
_SQUEEZED: ContextVar[Union[list, None]] = ContextVar("_SQUEEZED", default=None)  # None outside a read

#: Attribute recording which required fields a read actually waived, as opposed to the fields the
#: caller offered to waive. Set on the ``NWBFile`` when the root builder is constructed, which is
#: where the waiver happens, so every read-mode jnwb read carries it: :func:`read_nwb`,
#: ``io.read()`` inside :func:`nwb_read_io`, and the path-taking public functions. An empty tuple
#: in the ordinary case, so a caller can branch on it without a ``hasattr``.
WAIVED_REQUIREMENTS_ATTR = "jnwb_waived_requirements"


class SqueezedAttributeWarning(UserWarning):
    """A length-1 array attribute was collapsed to a scalar while reading a malformed file.

    The repair is correct and the value is right, but a caller that cannot see it happened cannot
    record, in a receipt written from the file, that the file needed repairing. One warning is
    raised per read rather than per attribute: a badly written file can carry hundreds, and a
    warning nobody can read through is a warning nobody reads.
    """


class ContainerTypeContradictionWarning(UserWarning):
    """A container's declared ``neurodata_type`` disagrees with what the file stores under it.

    jnwb reports the contradiction and reads the container unchanged. Refusing would make jnwb
    the arbiter of a corpus's metadata and would leave files with this contradiction
    unreadable without an override. Staying silent would let a container declared
    ``ElectricalSeries`` hand back an int16 array that is not extracellular voltage,
    substituting a signal class across a jnwb boundary with nothing said. The warning names the
    contradiction and leaves the data as stored.

    Raised once per container rather than once per series, for the same reason
    :class:`SqueezedAttributeWarning` is raised once per read: a warning nobody can read through
    is a warning nobody reads.
    """


class MissingRequiredNWBFieldError(Exception):
    """A required NWB field is absent from the on-disk builder tree."""

    def __init__(self, field_name: str, refused_waiver: str | None = None) -> None:
        self.field_name = field_name
        if refused_waiver is None:
            message = (
                f"NWB file is missing required field '{field_name}'; "
                "jnwb does not synthesize required metadata"
            )
        else:
            message = (
                f"NWB file stores '{field_name}' as a group, not a dataset; {refused_waiver}"
            )
        super().__init__(message)


#: ``_SEQUENCE_ATTRIBUTES`` is imported from :mod:`jnwb._nwb_common` so both read-time
#: repair and persistent repair share one definition. A units table with a single column carries
#: ``colnames = array(['spike_times'])``; collapsing that to the string ``'spike_times'``
#: made the next ``list(...)`` spell it out, one character per column, and every jnwb
#: entry point died on a file plain pynwb reads without complaint.


def _links_to_a_dataset(builder: Any, name: str) -> bool:
    """Whether ``name`` under ``builder`` is a link that resolves to a dataset.

    HDMF files a resolving soft or external link under ``links`` rather than ``datasets``, and
    pynwb reads the target's value through it. A link that does not resolve never reaches the
    builder at all: HDMF drops it with ``BrokenLinkWarning``, so it reads as absent.
    """
    from hdmf.build import DatasetBuilder

    link = getattr(builder, "links", {}).get(name)
    return link is not None and isinstance(getattr(link, "builder", None), DatasetBuilder)


def _is_nwbfile_root(builder: Any) -> bool:
    return hasattr(builder, "attributes") and builder.attributes.get("neurodata_type") == "NWBFile"


def _note_squeezed(name: str) -> None:
    """Record one squeezed attribute for the active read. Outside a read there is none to record."""
    squeezed = _SQUEEZED.get()
    if squeezed is not None:
        squeezed.append(name)


def _repair_builder(builder: Any) -> Tuple[str, ...]:
    """Repair ``builder`` in place and return the required fields a waiver filled on it."""
    b_name = getattr(builder, "name", None)
    waived: Tuple[str, ...] = ()

    if hasattr(builder, "attributes"):
        for key, value in builder.attributes.items():
            if key in _SEQUENCE_ATTRIBUTES:
                continue
            if isinstance(value, np.ndarray) and value.ndim == 1 and len(value) == 1:
                element = value[0]
                if isinstance(element, bytes):
                    builder.attributes[key] = element.decode("utf-8", errors="replace")
                    _note_squeezed(f"{b_name or '?'}.{key}")
                elif isinstance(element, str):
                    builder.attributes[key] = str(element)
                    _note_squeezed(f"{b_name or '?'}.{key}")

    if (
        _is_nwbfile_root(builder)
        and "session_description" not in builder.datasets
        and not _links_to_a_dataset(builder, "session_description")
    ):
        if "session_description" not in _ALLOW_MISSING.get():
            raise MissingRequiredNWBFieldError("session_description")
        if "session_description" in getattr(builder, "groups", {}):
            # A group under the name is not absent, and the empty string below would overwrite it.
            # Refused before the builder is touched, so no partial object can come of it.
            raise MissingRequiredNWBFieldError(
                "session_description",
                refused_waiver="session_description cannot be waived here: the waiver stands an "
                "empty string in for an absent field, and that would overwrite the group the file "
                "holds under this name. Repair the file.",
            )
        # Waiving jnwb's refusal is not enough to open the file: pynwb takes
        # `session_description` as a required positional argument of `NWBFile.__init__`, so
        # without it HDMF raises ConstructError from a TypeError and the read fails anyway. The
        # builder must therefore carry *something*, and the honest choice is the empty string:
        # falsy, sorts and prints as absent, and impossible to mistake for a description the file
        # actually contained. `jnwb_waived_requirements` on the returned object is what tells a
        # caller the emptiness was jnwb's doing rather than the recording's.
        from hdmf.build import DatasetBuilder

        builder.set_dataset(DatasetBuilder("session_description", ""))
        waived = ("session_description",)

    if b_name == "units":
        raw_colnames = builder.attributes.get("colnames", [])
        if isinstance(raw_colnames, (str, bytes)):
            # Belt and braces for the same defect: a bare string here would otherwise be
            # iterated character by character, whatever put it there.
            raw_colnames = [raw_colnames]
        colnames = [c.decode("utf-8") if isinstance(c, bytes) else c for c in raw_colnames]
        for index_col in (
            "spike_times_index",
            "waveform_mean_index",
            "spike_amplitudes_index",
        ):
            if index_col in colnames:
                colnames.remove(index_col)
        for col in ("spike_times", "waveform_mean", "spike_amplitudes"):
            if (
                hasattr(builder, "datasets")
                and col in builder.datasets
                and col not in colnames
            ):
                colnames.append(col)
        builder.attributes["colnames"] = np.array(colnames, dtype=object)

    if b_name in ("waveform_mean_index", "spike_amplitudes_index"):
        if hasattr(builder, "attributes"):
            builder.attributes["neurodata_type"] = "VectorIndex"
            target_name = b_name.replace("_index", "")
            if builder.parent and target_name in builder.parent:
                builder.attributes["target"] = builder.parent[target_name]

        if b_name == "waveform_mean_index" and "data" in builder:
            builder["data"] = np.array(builder["data"], dtype=np.int64)

    return waived


def _record_waived(container: Any, waived: Tuple[str, ...]) -> None:
    """Set the waiver record on a freshly constructed ``NWBFile``, once."""
    if hasattr(container, WAIVED_REQUIREMENTS_ATTR):
        # HDMF returns its cached container when a builder is constructed again, and by then the
        # builder carries the filled field, so a second pass would see nothing to waive.
        return
    try:
        setattr(container, WAIVED_REQUIREMENTS_ATTR, waived)
    except (AttributeError, TypeError):  # pragma: no cover - pynwb container restriction
        # Recording it is the point of the opt-in, so a read that waived something and cannot
        # say so must not pass silently. An ordinary read loses nothing and carries on.
        if waived:
            raise


def _make_patched_construct(orig_construct: Any) -> Any:
    def patched_construct(self: Any, *args: Any, **kwargs: Any) -> Any:
        if args:
            builder = args[0]
        else:
            builder = kwargs.get("builder")
        waived: Tuple[str, ...] = ()
        if builder is not None:
            waived = _repair_builder(builder)
        container = orig_construct(self, *args, **kwargs)
        if builder is not None and _is_nwbfile_root(builder):
            _record_waived(container, waived)
        return container

    patched_construct.__name__ = "jnwb_hdmf_repair_construct"
    return patched_construct


#: Required NWB fields ``allow_missing`` recognises. Anything else is a caller error rather than a
#: silent no-op: a typo that quietly tolerates nothing is the failure mode this list exists to
#: prevent. It grows only when a refusal for that field actually exists above.
TOLERABLE_MISSING_FIELDS = frozenset({"session_description"})


def _normalise_allow_missing(allow_missing: Union[Sequence[str], str, None]) -> frozenset:
    """Validate the opt-in and return it as a set, rejecting a field jnwb never refuses on."""
    if allow_missing is None:
        return frozenset()
    if isinstance(allow_missing, str):
        allow_missing = (allow_missing,)
    requested = frozenset(allow_missing)
    unknown = requested - TOLERABLE_MISSING_FIELDS
    if unknown:
        raise ValueError(
            f"allow_missing={sorted(unknown)!r} is not a field jnwb refuses on, so tolerating it "
            f"would do nothing. Known: {sorted(TOLERABLE_MISSING_FIELDS)!r}."
        )
    return requested


@contextmanager
def hdmf_build_repair_context(
    allow_missing: Union[Sequence[str], str, None] = None,
) -> Iterator[None]:
    """Enable malformed-builder repairs for the duration of a jnwb NWB read.

    ``allow_missing`` names required fields whose absence is tolerated for this read. No
    plausible value is substituted: pynwb cannot construct an ``NWBFile`` without
    ``session_description``, so a waived ``session_description`` reads ``""`` on the constructed
    object, and ``jnwb_waived_requirements`` on that object records whether the waiver was used.
    """
    global _patch_depth, _saved_construct

    from hdmf.build.manager import BuildManager

    allow_token = _ALLOW_MISSING.set(_normalise_allow_missing(allow_missing))
    squeezed: list = []
    squeeze_token = _SQUEEZED.set(squeezed)

    with _patch_lock:
        if _patch_depth == 0:
            _saved_construct = BuildManager.construct
            BuildManager.construct = _make_patched_construct(_saved_construct)
        _patch_depth += 1
    try:
        yield
    finally:
        with _patch_lock:
            _patch_depth -= 1
            if _patch_depth == 0:
                BuildManager.construct = _saved_construct
                _saved_construct = None
        _ALLOW_MISSING.reset(allow_token)
        _SQUEEZED.reset(squeeze_token)
        if squeezed:
            shown = ", ".join(sorted(set(squeezed))[:5])
            more = len(set(squeezed)) - 5
            warnings.warn(
                f"jnwb repaired {len(squeezed)} malformed length-1 array attribute(s) while "
                f"reading this file, collapsing each to the scalar it wrapped: {shown}"
                + (f", and {more} more" if more > 0 else "")
                + ". The values are correct; the file is not. Anything written from this read "
                "records data that needed repairing.",
                SqueezedAttributeWarning,
                stacklevel=3,
            )


def _refuse_nonfinite_path(path: Any, func_name: str) -> None:
    """Refuse a non-finite scalar path by name; anything else passes through."""
    if isinstance(path, (str, Path)):
        return
    if isinstance(path, (float, complex, np.floating, np.complexfloating)) and not bool(
        np.isfinite(path)
    ):
        raise ValueError(
            f"{func_name}: path is non-finite ({path!r}); pass a file path"
        )


#: h5py file modes; one passed where ``mode`` stood before 0.2.18 is refused, not read as a field.
_HDF5_MODES = frozenset({"r", "r+", "w", "w-", "x", "a"})


def nwb_read_io(
    path: Any,
    allow_missing: Union[Sequence[str], str, None] = None,
    **kwargs: Any,
) -> ContextManager[NWBHDF5IO]:
    """Open an NWB file for reading, with jnwb's builder repairs applied.

    Use this rather than :func:`read_nwb` to read data arrays: the file stays open until the
    ``with`` block exits.

        with jnwb.nwb_read_io(path, allow_missing=("session_description",)) as io:
            nwbfile = io.read()
            nwbfile.jnwb_waived_requirements   # ("session_description",) only if it was absent

    ``allow_missing`` behaves as in :func:`read_nwb`: a waived ``session_description`` reads
    ``""``, and ``jnwb_waived_requirements`` on the object ``io.read()`` returns records the
    waivers the read used.

    The file always opens with mode ``"r"``. ``mode`` was removed in 0.2.18: passing it, by
    keyword or as the second positional argument, raises ``TypeError`` before the file is
    opened, so ``"w"`` cannot truncate it; write with ``pynwb.NWBHDF5IO``.

    A non-finite ``path`` (NaN or infinite) is refused with ``ValueError`` naming it.

    Raises:
        TypeError: `mode` is passed. Write NWB files with `pynwb.NWBHDF5IO`.
        ValueError: `path` is non-finite, or `allow_missing` names an unknown field.
        MissingRequiredNWBFieldError: A required field (such as `session_description`) is
            missing and not waived by `allow_missing`, or cannot be waived.
    """
    _refuse_nonfinite_path(path, "nwb_read_io")
    if "mode" in kwargs or (isinstance(allow_missing, str) and allow_missing in _HDF5_MODES):
        raise TypeError(
            "nwb_read_io: mode was removed in 0.2.18; the file always opens with mode='r'. "
            "Write NWB files with pynwb.NWBHDF5IO."
        )
    return _nwb_read_io_open(path, "r", allow_missing=allow_missing, **kwargs)


@contextmanager
def _nwb_read_io_open(
    path: Any,
    mode: str = "r",
    allow_missing: Union[Sequence[str], str, None] = None,
    **kwargs: Any,
) -> Iterator[NWBHDF5IO]:
    """The open-file context :func:`nwb_read_io` returns after refusing bad arguments."""
    with hdmf_build_repair_context(allow_missing=allow_missing):
        with NWBHDF5IO(path, mode, **kwargs) as io:
            yield io


def read_nwb(
    path: Any, allow_missing: Union[Sequence[str], str, None] = None, **kwargs: Any
) -> Any:
    """Read an NWB file through jnwb's scoped HDMF builder repairs.

    By default a file missing a required field is refused, with
    :class:`MissingRequiredNWBFieldError`. ``allow_missing`` names fields to tolerate for this
    read -- today only ``"session_description"``. No plausible value is substituted: pynwb cannot
    construct an ``NWBFile`` without ``session_description``, so a waived one reads ``""``.

    ``nwbfile.jnwb_waived_requirements`` records the waivers this read used, not the ones it was
    offered: a file that has the field reads ``()`` whatever ``allow_missing`` says, so a waived
    field and a recorded empty string are told apart by this attribute alone.

        nwbfile = jnwb.read_nwb(path, allow_missing=("session_description",))
        nwbfile.jnwb_waived_requirements   # ("session_description",) only if it was absent

    The file is closed when this returns, so values pynwb loaded while reading, such as
    ``session_description``, are readable and HDF5-backed datasets are not. Read those inside
    :func:`nwb_read_io`, which takes the same ``allow_missing``.

    Raises:
        TypeError: `mode` is passed. Write NWB files with `pynwb.NWBHDF5IO`.
        ValueError: `path` is non-finite, or `allow_missing` names an unknown field.
        MissingRequiredNWBFieldError: A required field (such as `session_description`) is
            missing and not waived by `allow_missing`, or cannot be waived.
    """
    with nwb_read_io(path, allow_missing=allow_missing, **kwargs) as io:
        return io.read()


@dataclass(frozen=True)
class HDF5ArrayView:
    """Read-only view over an HDF5 dataset (``np.memmap`` when contiguous, else ``h5py.Dataset``)."""

    array: Any
    is_memmap: bool
    conversion: float
    offset: float
    dtype: np.dtype
    shape: tuple[int, ...]


def _coerce_hdf5_scalar_attr(attrs: Any, name: str, default: float) -> float:
    raw = attrs.get(name, default)
    arr = np.asarray(raw)
    if arr.ndim == 1 and arr.size == 1:
        warnings.warn(
            f"open_hdf5_array: squeezed length-1 attribute {name!r}.",
            SqueezedAttributeWarning,
            stacklevel=3,
        )
        val = float(arr.flat[0])
    else:
        val = float(raw)
    if not np.isfinite(val):
        warnings.warn(
            f"open_hdf5_array: non-finite attribute {name!r}={val!r}; using default {default}.",
            RuntimeWarning,
            stacklevel=3,
        )
        return float(default)
    return val


@contextmanager
def open_hdf5_array(
    path: PathLike,
    dataset_path: str,
    *,
    mmap: bool = True,
) -> Iterator[HDF5ArrayView]:
    """Open an HDF5 dataset read-only, using ``np.memmap`` when contiguous and uncompressed.

    Falls back automatically to ``h5py.Dataset`` when the dataset is compressed, chunked,
    virtual, object-typed, empty, or lacks a valid file byte offset.

    Raises:
        FileNotFoundError: If ``path`` does not exist.
        ValueError: If ``path`` is non-finite or ``dataset_path`` is not a dataset.
    """
    import h5py

    _refuse_nonfinite_path(path, "open_hdf5_array")
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"HDF5 file not found: {p}")
    with h5py.File(str(p), "r") as f:
        ds = f[dataset_path]
        if not isinstance(ds, h5py.Dataset):
            raise ValueError(f"open_hdf5_array: {dataset_path!r} is not a dataset")
        conv = _coerce_hdf5_scalar_attr(ds.attrs, "conversion", 1.0)
        offs = _coerce_hdf5_scalar_attr(ds.attrs, "offset", 0.0)
        shape = tuple(int(d) for d in ds.shape)
        dt = np.dtype(ds.dtype)
        byte_off = None
        if (
            mmap
            and ds.ndim > 0
            and ds.compression is None
            and ds.chunks is None
            and not getattr(ds, "is_virtual", False)
            and not getattr(ds, "external", None)
            and dt.kind != "O"
            and ds.size > 0
        ):
            byte_off = ds.id.get_offset()
        if byte_off is not None and byte_off >= 0:
            mm = np.memmap(str(p), dtype=dt, mode="r", offset=int(byte_off), shape=shape)
            try:
                yield HDF5ArrayView(
                    array=mm,
                    is_memmap=True,
                    conversion=conv,
                    offset=offs,
                    dtype=dt,
                    shape=shape,
                )
            finally:
                raw_mmap = getattr(mm, "_mmap", None)
                del mm
                if raw_mmap is not None:
                    raw_mmap.close()
        else:
            yield HDF5ArrayView(
                array=ds,
                is_memmap=False,
                conversion=conv,
                offset=offs,
                dtype=dt,
                shape=shape,
            )


def _with_nwb(
    path_or_nwb: NWBInput,
    fn,
    *,
    allow_missing: Union[Sequence[str], str, None] = None,
):
    """Call ``fn`` with an open NWBFile, opening and closing ``path_or_nwb`` if needed.

    An already-open handle is passed straight through and is not closed here: the caller
    that opened it owns it.
    """
    if isinstance(path_or_nwb, NWBFile):
        return fn(path_or_nwb)
    if isinstance(path_or_nwb, (int, float)) or (
        hasattr(path_or_nwb, "__float__") and not isinstance(path_or_nwb, (str, bytes))
    ):
        raise ValueError(f"path_or_nwb must be a file path or NWBFile, got {path_or_nwb!r}")
    path = Path(path_or_nwb)
    if not path.exists():
        raise FileNotFoundError(f"NWB file not found: {path}")
    with nwb_read_io(str(path), allow_missing=allow_missing, load_namespaces=True) as io:
        return fn(io.read())
