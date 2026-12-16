"""Caller-held execution records and a filesystem result cache.

An execution record names what ran where: the device string the backend resolved and the
worker count the parallel loop ran with. It carries no behaviour and selects nothing; a
caller builds one beside a result and reads it back later. The cache stores one value per
key under a caller-chosen directory, with no global state: the caller passes ``cache_dir``
to every call. Entries are ``.npz`` archives with no object arrays, read with
``allow_pickle=False``; each one
carries the key and the jnwb version it was written with, so a load from another version,
or an entry filed under another key, reads as a miss.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

__all__ = [
    "ExecutionRecord",
    "cache_key",
    "cache_store",
    "cache_load",
    "cache_clear",
]


@dataclass(frozen=True)
class ExecutionRecord:
    """What ran where, recorded by the caller.

    ``device`` is the device string the backend resolved for the run, such as
    ``"cpu"``. ``n_jobs`` is the worker count the parallel loop ran with.
    """

    device: str
    n_jobs: int

    def __post_init__(self) -> None:
        """Validate `device` and `n_jobs`.

        Raises:
            TypeError: `device` is not a `str`, or `n_jobs` is a `bool` or not an `int`.
            ValueError: `n_jobs` is less than 1.
        """
        if not isinstance(self.device, str):
            raise TypeError(f"device must be a string, got {type(self.device).__name__}")
        if isinstance(self.n_jobs, bool) or not isinstance(self.n_jobs, int):
            raise TypeError(f"n_jobs must be an int, got {type(self.n_jobs).__name__}")
        if self.n_jobs < 1:
            raise ValueError(f"n_jobs must be at least 1, got {self.n_jobs!r}")


_KEY_RE = re.compile(r"[A-Za-z0-9_.-]+")


def _check_key(key: str) -> None:
    if not isinstance(key, str) or not _KEY_RE.fullmatch(key):
        raise ValueError(f"cache key must match {_KEY_RE.pattern}, got {key!r}")
    if key in (".", ".."):
        raise ValueError(f"cache key must not be {key!r}")


def _stream_array_sha256(arr: Any) -> str:
    """Hash ``arr``'s C-order bytes incrementally in bounded chunks."""
    import numpy as np

    h = hashlib.sha256()
    if arr.size == 0:
        return h.hexdigest()
    if arr.dtype.hasobject:
        h.update(arr.tobytes())
        return h.hexdigest()
    if arr.flags.c_contiguous:
        raw = memoryview(arr.view(np.uint8).reshape(-1))
        step = 4 * 1024 * 1024
        for offset in range(0, len(raw), step):
            h.update(raw[offset:offset + step])
        return h.hexdigest()
    if arr.ndim == 0:
        h.update(arr.tobytes())
        return h.hexdigest()
    row_elems = int(np.prod(arr.shape[1:])) if arr.ndim > 1 else 1
    rows_per_chunk = max(1, (512 * 1024) // max(1, row_elems))
    for start in range(0, arr.shape[0], rows_per_chunk):
        chunk = np.ascontiguousarray(arr[start:start + rows_per_chunk])
        h.update(memoryview(chunk.view(np.uint8).reshape(-1)))
    return h.hexdigest()


def _canonical(value: Any) -> Any:
    """A JSON-able form of ``value`` with arrays by dtype, shape and streamed SHA-256."""
    import numpy as np

    # Before the primitives: a NumPy float is a Python float subclass and must not share its form.
    if isinstance(value, np.generic):
        return {
            "__numpy_scalar__": True,
            "dtype": str(value.dtype),
            "data": value.tobytes().hex(),
        }
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, bytes):
        return {"__bytes__": value.hex()}
    if isinstance(value, np.ndarray):
        return {
            "__ndarray__": True,
            "dtype": str(value.dtype),
            "shape": list(value.shape),
            "sha256": _stream_array_sha256(value),
        }
    # Keys are canonical values too: as JSON object keys, an int 1 and a str "1" would collide.
    if isinstance(value, dict):
        return {
            "__dict__": [
                [_canonical(key), _canonical(value[key])] for key in sorted(value, key=repr)
            ]
        }
    if isinstance(value, list):
        return [_canonical(item) for item in value]
    if isinstance(value, tuple):
        return {"__tuple__": [_canonical(item) for item in value]}
    raise TypeError(
        f"unhashable value of type {type(value).__name__!r} has no canonical form"
    )


def cache_key(name: str, inputs: Any, params: dict) -> str:
    """A hex key from the operation name, the inputs, the parameters and the version.

    Arrays enter the hash as dtype, shape and raw bytes; mappings enter as canonical
    JSON with sorted keys, so mapping order never moves the key. The jnwb version is
    mixed in, so a key from one version never reads a value another version wrote.
    A value with no canonical form raises ``TypeError`` naming its type.

    Raises:
        TypeError: `inputs` or `params` contains a value with no canonical form.
        ValueError: `name` is not a non-empty string, or `params` is not a dict.
    """
    # top-level `from jnwb import __version__` would be a circular import.
    from jnwb import __version__ as _jnwb_version

    if not isinstance(name, str) or not name:
        raise ValueError(f"operation name must be a non-empty string, got {name!r}")
    if not isinstance(params, dict):
        raise ValueError(f"params must be a dict, got {type(params).__name__}")
    body = "\x00".join(
        (
            name,
            json.dumps(_canonical(inputs), sort_keys=True),
            json.dumps(_canonical(params), sort_keys=True),
            str(_jnwb_version),
        )
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _path_for(cache_dir: str | Path, key: str) -> Path:
    _check_key(key)
    directory = Path(cache_dir)
    return directory / (key + ".npz")


_SCALAR_TYPES = (bool, int, float, complex, str, bytes)


def _encode(value: Any, arrays: dict[str, Any], prefix: str) -> Any:
    """Split ``value`` into a JSON-able manifest; array leaves land in ``arrays``."""
    import numpy as np

    if isinstance(value, (np.ndarray, np.generic)) and value.dtype.hasobject:
        raise TypeError(f"cache values hold no object arrays, got dtype {value.dtype}")
    if isinstance(value, np.generic):
        raise TypeError(
            f"cache values hold no NumPy scalars, got {type(value).__name__!r}; "
            "store it as a 0-d array"
        )
    if isinstance(value, np.ndarray):
        leaf = prefix + f".a{len(arrays)}"
        arrays[leaf] = np.ascontiguousarray(value)
        return {
            "__leaf__": leaf,
            "dtype": str(value.dtype),
            "shape": list(value.shape),
            "array": True,
        }
    if isinstance(value, _SCALAR_TYPES):
        if isinstance(value, int) and not isinstance(value, bool):
            if not -(2**63) <= value < 2**63:
                raise ValueError(f"cache ints must fit in int64, got {value!r}")
        if isinstance(value, bytes) and b"\x00" in value:
            raise ValueError("cache bytes cannot hold a NUL byte")
        if isinstance(value, str) and value.endswith("\x00"):
            raise ValueError("cache strings cannot end in a NUL character")
        leaf = prefix + f".a{len(arrays)}"
        arrays[leaf] = np.ascontiguousarray(np.asarray(value))
        return {"__leaf__": leaf, "dtype": str(np.asarray(value).dtype), "shape": []}
    if isinstance(value, dict):
        for key in value:
            if not isinstance(key, str):
                raise TypeError(f"cache dict keys must be str, got {type(key).__name__!r}")
        return {
            "__dict__": True,
            "items": {key: _encode(value[key], arrays, prefix) for key in sorted(value, key=repr)},
        }
    if isinstance(value, list):
        return {"__list__": True, "items": [_encode(item, arrays, prefix) for item in value]}
    if isinstance(value, tuple):
        return {"__tuple__": True, "items": [_encode(item, arrays, prefix) for item in value]}
    raise TypeError(
        f"cache values hold arrays, scalars, dicts, lists and tuples, "
        f"not {type(value).__name__!r}"
    )


def _decode(manifest: Any, arrays: dict[str, Any]) -> Any:
    import numpy as np

    if isinstance(manifest, dict) and "__leaf__" in manifest:
        arr = np.asarray(arrays[manifest["__leaf__"]])
        if manifest["shape"] == [] and "array" not in manifest and arr.dtype.kind not in "mM":
            return arr.reshape(()).tolist()
        return arr.reshape(manifest["shape"]).astype(manifest["dtype"], copy=False)
    if isinstance(manifest, dict) and "__dict__" in manifest:
        return {key: _decode(manifest["items"][key], arrays) for key in manifest["items"]}
    if isinstance(manifest, dict) and "__list__" in manifest:
        return [_decode(item, arrays) for item in manifest["items"]]
    if isinstance(manifest, dict) and "__tuple__" in manifest:
        return tuple(_decode(item, arrays) for item in manifest["items"])
    raise ValueError(f"unreadable cache manifest {manifest!r}")


def cache_store(cache_dir: str | Path, key: str, value: Any) -> Path:
    """Save ``value`` under ``key`` in ``cache_dir`` and return the file path.

    Arrays, scalars, dicts, lists and tuples are stored as ``.npz`` archives; anything
    else, an object array included, raises ``TypeError``. A value that would not load back equal
    in type and value is refused before anything is written: a NumPy scalar or a dict key that
    is not a str raises ``TypeError``, and a 0-d array stores in its place; an int beyond int64,
    bytes with a NUL byte or a str ending in a NUL character raises ``ValueError``. The write
    lands atomically: bytes go to a temporary sibling file that is flushed and synced, then
    renamed over the target, so a reader never sees a half-written entry. A rename that another
    process briefly holds (a scanner on Windows) is retried for about 1.5 s; a lock that persists
    raises ``PermissionError``, the previous entry stays and no temporary file is left; a write
    that fails leaves none either.

    Raises:
        TypeError: `value` contains an unsupported type, a NumPy scalar, an object array,
            or a dict key that is not a `str`.
        ValueError: `key` is invalid, an integer overflows int64, `bytes` contains a NUL byte,
            or a `str` ends with a NUL character.
    """
    import numpy as np

    # top-level `from jnwb import __version__` would be a circular import.
    from jnwb import __version__ as _jnwb_version

    target = _path_for(cache_dir, key)
    target.parent.mkdir(parents=True, exist_ok=True)
    arrays: dict[str, Any] = {}
    manifest = _encode(value, arrays, "v")
    payload = {
        "__key__": np.asarray(key),
        "__version__": np.asarray(str(_jnwb_version)),
        "__manifest__": np.asarray(json.dumps(manifest, sort_keys=True)),
    }
    payload.update(arrays)
    # A name of its own per call: two threads of one process storing one key shared the
    # process-id name, and one renamed the other's file. "x" refuses an existing name.
    tmp = target.parent / f".{target.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    try:
        with open(tmp, "xb") as handle:
            np.savez(handle, **payload)
            handle.flush()
            os.fsync(handle.fileno())
        _replace_with_retry(tmp, target)
    finally:
        if tmp.exists():
            tmp.unlink()
    return target


#: Waits in seconds before each retry of a rename another process holds (about 1.5 s in all).
_REPLACE_RETRY_WAITS_S = (0.05, 0.1, 0.2, 0.4, 0.8)


def _replace_with_retry(src: Path, dst: Path) -> None:
    """``os.replace``, retried while another process briefly holds ``dst`` open.

    On Windows a virus scanner or the search indexer can hold a just-written file for a moment,
    and a rename over it raises ``PermissionError``. The same error after the last wait raises.
    """
    import time

    for wait_s in (*_REPLACE_RETRY_WAITS_S, None):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if wait_s is None:
                raise
            time.sleep(wait_s)


def cache_load(cache_dir: str | Path, key: str) -> Any:
    """The value stored under ``key`` in ``cache_dir``, or None on a miss.

    A missing entry reads as None, and so does a stale one: an archive whose stored
    key or stored version differs from the requested key or the running jnwb version
    never reads as a hit. A present entry from this version that cannot be read
    raises, so a corrupt file never reads as a value.

    Raises:
        ValueError: `key` is invalid or the stored manifest is unreadable.
    """
    import numpy as np

    # top-level `from jnwb import __version__` would be a circular import.
    from jnwb import __version__ as _jnwb_version

    target = _path_for(cache_dir, key)
    if not target.is_file():
        return None
    with open(target, "rb") as handle, np.load(handle, allow_pickle=False) as archive:
        stored_key = str(archive["__key__"].reshape(()).tolist())
        stored_version = str(archive["__version__"].reshape(()).tolist())
        if stored_key != key or stored_version != str(_jnwb_version):
            return None
        manifest = json.loads(str(archive["__manifest__"].reshape(()).tolist()))
        arrays = {name: archive[name] for name in archive.files if name.startswith("v")}
    return _decode(manifest, arrays)


def cache_clear(cache_dir: str | Path) -> int:
    """Remove the entries ``cache_store`` wrote directly under ``cache_dir``; return the count.

    An entry is a ``.npz`` archive whose stored key equals its file name; any other file,
    other ``.npz`` archives included, stays. A key-named file that is a zip archive but cannot
    be read raises, as in ``cache_load``.
    """
    import zipfile

    import numpy as np

    directory = Path(cache_dir)
    if not directory.is_dir():
        return 0
    removed = 0
    for child in sorted(directory.iterdir()):
        if not (child.is_file() and child.suffix == ".npz" and _KEY_RE.fullmatch(child.stem)):
            continue
        if not zipfile.is_zipfile(child):
            continue
        with open(child, "rb") as handle, np.load(handle, allow_pickle=False) as archive:
            if "__key__" not in archive.files:
                continue
            stored_key = str(archive["__key__"].reshape(()).tolist())
        if stored_key == child.stem:
            child.unlink()
            removed += 1
    return removed
