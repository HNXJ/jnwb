"""Central path resolution for jnwb.

Two kinds of root, resolved differently:

* **Working-directory outputs/artifacts** (:func:`outputs_dir`, :func:`artifacts_dir`):
  Precedence: explicit ``override`` argument > ``$JNWB_OUTPUTS_DIR`` >
  ``Path.cwd() / 'outputs'`` or ``'artifacts'``
  (process working-directory default, independent of package installation location).
* **External data roots** (:func:`nwb_dir`, :func:`analysis_dir`, and the
  :func:`tfr_dir` / :func:`meta_dir` / :func:`conndb_dir` subtrees under it):
  Precedence: explicit ``override`` > primary ``$JNWB_*`` environment variable >
  ``None`` (raises FileNotFoundError explaining how to configure the path).

:func:`describe` reports every root and whether it currently resolves -- run it
first after any drive remap or environment configuration.

Nothing here validates existence at import time. Callers that need a path to be
present should use :func:`require`, which fails with the env var name to set
rather than with a bare ``FileNotFoundError``.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterable
from pathlib import Path

__all__ = [
    "PACKAGE_ROOT",
    "ENV_NWB_DIR",
    "ENV_TFR_DIR",
    "ENV_META_DIR",
    "ENV_CONNDB_DIR",
    "ENV_ANALYSIS_DIR",
    "ENV_OUTPUTS_DIR",
    "ENV_ARTIFACTS_DIR",
    "DEFAULT_NWB_DIR",
    "DEFAULT_ANALYSIS_DIR",
    "TFR_SUBDIR",
    "META_SUBDIR",
    "CONNDB_SUBDIR",
    "nwb_dir",
    "tfr_dir",
    "meta_dir",
    "conndb_dir",
    "analysis_dir",
    "outputs_dir",
    "artifacts_dir",
    "layer_masks_path",
    "resolve_nwb_path",
    "sha256_file",
    "sha256_groups",
    "nwb_fingerprint",
    "require",
    "describe",
]

# jnwb/paths.py -> jnwb/ -> the root of THIS package's own source tree.
#
# Named PACKAGE_ROOT, not REPO_ROOT, because it is jnwb's root and never the caller's.
# Under the old name every consumer read it as "my repository root": it resolves from
# this file's location, so in a consuming project it points at the jnwb checkout. The
# path is well-formed, it is the wrong tree, so the failure is silent. One
# project had 41 live files building inputs and outputs from it; they resolved under
# the jnwb checkout, and the script producing its stable-unit presence table had
# therefore never run. A consumer wanting its own root should anchor explicitly, e.g.
# Path(__file__).resolve().parent.parent -- not ask a library where it lives.
PACKAGE_ROOT: Path = Path(__file__).resolve().parent.parent

# Primary generic environment variable names
ENV_NWB_DIR = "JNWB_NWB_DIR"
ENV_TFR_DIR = "JNWB_TFR_DIR"
ENV_META_DIR = "JNWB_META_DIR"
ENV_CONNDB_DIR = "JNWB_CONNDB_DIR"
ENV_ANALYSIS_DIR = "JNWB_ANALYSIS_DIR"
ENV_OUTPUTS_DIR = "JNWB_OUTPUTS_DIR"
ENV_ARTIFACTS_DIR = "JNWB_ARTIFACTS_DIR"

#: No default data-volume layout. External data lives on a separate volume with a layout
#: specific to each machine and project. ``None`` means :func:`nwb_dir` / :func:`analysis_dir`
#: raise a clear, actionable error naming the env var to set, instead of silently resolving
#: to a path that is wrong (or doesn't exist) on any other machine or project.
DEFAULT_NWB_DIR = None
DEFAULT_ANALYSIS_DIR = None

#: Derived-data subtrees. Resolved under :func:`analysis_dir` so that repointing the
#: analysis volume moves all of them together.
TFR_SUBDIR = "tfr_arrays"
META_SUBDIR = "metadata"
CONNDB_SUBDIR = "connectivity_databases"


def _resolve_env(primary_var: str) -> str | None:
    """The value of ``primary_var``, or ``None`` when it is unset or empty."""
    val = os.environ.get(primary_var)
    if val:
        return val
    return None


def nwb_dir(override: str | os.PathLike | None = None) -> Path:
    """Directory holding the session NWB files.

    Precedence: explicit ``override`` > ``$JNWB_NWB_DIR`` >
    :data:`DEFAULT_NWB_DIR` (``None`` by design -- there is no machine- or project-generic default).
    Raises ``FileNotFoundError`` naming the env var when none of those resolve to a path.

    Raises:
        FileNotFoundError: No directory is configured via `override` or `$JNWB_NWB_DIR`.
    """
    if override is not None:
        return Path(override)
    resolved = _resolve_env(ENV_NWB_DIR) or DEFAULT_NWB_DIR
    if resolved is None:
        raise FileNotFoundError(
            f"No NWB directory configured. Pass override=, or set ${ENV_NWB_DIR}."
        )
    return Path(resolved)


def analysis_dir(*parts: str, override: str | os.PathLike | None = None) -> Path:
    """Root of the derived-data volume: arrays, matrices, supplements, post-process output.

    Precedence: explicit ``override`` > ``$JNWB_ANALYSIS_DIR`` >
    :data:`DEFAULT_ANALYSIS_DIR` (``None`` by design).
    Raises ``FileNotFoundError`` naming the env var when none of those resolve to a path.

    Raises:
        FileNotFoundError: No directory is configured via `override` or `$JNWB_ANALYSIS_DIR`.
    """
    if override is not None:
        root = Path(override)
    else:
        resolved = _resolve_env(ENV_ANALYSIS_DIR) or DEFAULT_ANALYSIS_DIR
        if resolved is None:
            raise FileNotFoundError(
                f"No analysis directory configured. Pass override=, or set ${ENV_ANALYSIS_DIR}."
            )
        root = Path(resolved)
    return root.joinpath(*parts)


def _configured_dir(
    override: str | os.PathLike | None,
    env: str,
    subdir: str,
) -> Path:
    """The body behind `tfr_dir`, `meta_dir` and `conndb_dir`.

    Precedence: explicit ``override`` > ``$env`` > ``<analysis_dir>/subdir``. Each caller
    supplies its own two names and documents them concretely; only this resolution order
    is shared.
    """
    if override is not None:
        return Path(override)
    env_path = _resolve_env(env)
    if env_path:
        return Path(env_path)
    return Path(analysis_dir(subdir))


def tfr_dir(override: str | os.PathLike | None = None) -> Path:
    """Directory holding precomputed TFR arrays.

    Precedence: explicit ``override`` > ``$JNWB_TFR_DIR`` > ``<analysis_dir>/tfr_arrays``.

    Raises:
        FileNotFoundError: Neither `override`, `$JNWB_TFR_DIR`, nor `$JNWB_ANALYSIS_DIR` is set.
    """
    return _configured_dir(override, ENV_TFR_DIR, TFR_SUBDIR)


def meta_dir(override: str | os.PathLike | None = None) -> Path:
    """Directory holding session metadata sidecars (channel maps, layer exports).

    Precedence: explicit ``override`` > ``$JNWB_META_DIR`` > ``<analysis_dir>/metadata``.

    Raises:
        FileNotFoundError: Neither `override`, `$JNWB_META_DIR`, nor `$JNWB_ANALYSIS_DIR` is set.
    """
    return _configured_dir(override, ENV_META_DIR, META_SUBDIR)


def conndb_dir(override: str | os.PathLike | None = None) -> Path:
    """Directory holding connectivity databases, incl. layer assignments.

    Precedence: explicit ``override`` > ``$JNWB_CONNDB_DIR`` > ``<analysis_dir>/connectivity_databases``.

    Raises:
        FileNotFoundError: Neither `override`, `$JNWB_CONNDB_DIR`, nor `$JNWB_ANALYSIS_DIR` is set.
    """
    return _configured_dir(override, ENV_CONNDB_DIR, CONNDB_SUBDIR)


def outputs_dir(*parts: str, override: str | os.PathLike | None = None) -> Path:
    """Path under the designated outputs directory.

    Precedence: explicit ``override`` > ``$JNWB_OUTPUTS_DIR`` > ``Path.cwd() / 'outputs'``
    (process working-directory default, independent of package installation location).
    """
    if override is not None:
        root = Path(override)
    else:
        resolved = _resolve_env(ENV_OUTPUTS_DIR)
        root = Path(resolved) if resolved else Path.cwd() / "outputs"
    return root.joinpath(*parts)


def artifacts_dir(*parts: str, override: str | os.PathLike | None = None) -> Path:
    """Path under the designated artifacts directory.

    Precedence: explicit ``override`` > ``$JNWB_ARTIFACTS_DIR`` > ``Path.cwd() / 'artifacts'``
    (process working-directory default, independent of package installation location).
    """
    if override is not None:
        root = Path(override)
    else:
        resolved = _resolve_env(ENV_ARTIFACTS_DIR)
        root = Path(resolved) if resolved else Path.cwd() / "artifacts"
    return root.joinpath(*parts)


def layer_masks_path(subdir: str | os.PathLike = "publication_visual_review/area_layer_tfr") -> Path:
    """``layer_masks.json`` in ``subdir`` of the outputs directory (:func:`outputs_dir`).

    Args:
        subdir: The folder under the outputs directory, relative to it. The default is one
            corpus's convention, kept so existing callers resolve the same file; a project
            with another layout passes its own.

    Raises:
        ValueError: If ``subdir`` is empty, absolute or rooted (``'/x'``, and on Windows ``'C:x'``), or has
            a ``'..'`` component; each resolves to the outputs directory itself or outside it.
    """
    parts = Path(subdir)
    if not parts.parts:
        raise ValueError(f"layer_masks_path: subdir {subdir!r} is empty; name a folder "
                         f"under the outputs directory.")
    if parts.anchor:
        raise ValueError(f"layer_masks_path: subdir {subdir!r} is absolute; it is relative "
                         f"to the outputs directory.")
    if ".." in parts.parts:
        raise ValueError(f"layer_masks_path: subdir {subdir!r} has a '..' component, which "
                         f"leaves the outputs directory.")
    return outputs_dir(subdir, "layer_masks.json")


def resolve_nwb_path(
    prefix: str,
    nwb_dir_override: str | os.PathLike | None = None,
    *,
    suffixes: tuple[str, ...] = ("_rec", ""),
) -> Path:
    """Resolve a session prefix to its NWB file: the first existing file among
    ``{prefix}{suffix}.nwb``, probed in the order of ``suffixes``.

    Raises ``FileNotFoundError`` naming every probed path when none is a file. A name that
    only starts with a probe (``{prefix}_rec-old.nwb``) never matches. Pass ``suffixes`` for
    another naming scheme: a non-empty sequence of strings. A bare ``str`` or ``bytes``
    raises ``TypeError``, since it would be probed one character at a time; an empty
    sequence raises ``ValueError``.

    Raises:
        TypeError: `suffixes` is a bare `str` or `bytes`.
        ValueError: `suffixes` is empty.
        FileNotFoundError: No NWB directory is configured or none of the probed paths exist.
    """
    if isinstance(suffixes, (str, bytes)):
        raise TypeError(f"resolve_nwb_path: suffixes must be a sequence of strings, not a "
                        f"bare {type(suffixes).__name__}; got {suffixes!r}, pass ({suffixes!r},)")
    suffixes = tuple(suffixes)
    if not suffixes:
        raise ValueError("resolve_nwb_path: suffixes is empty, so no file would be probed")
    base = nwb_dir(nwb_dir_override)
    probes = [base / (prefix + suffix + ".nwb") for suffix in suffixes]
    for probe in probes:
        if probe.is_file():
            return probe
    raise FileNotFoundError(
        f"No NWB file for session prefix {prefix!r} in {base}. "
        f"Probed: {', '.join(str(p) for p in probes)}."
    )


def sha256_file(path: str | os.PathLike, chunk_size: int = 1024 * 1024) -> str:
    """SHA-256 hex digest of a file, read in chunks (no full read into memory)."""
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def _frame(data: bytes) -> bytes:
    """``data`` with its length prefixed, so adjacent fields cannot run together."""
    return len(data).to_bytes(8, "little") + data


def _validate_chunk_bytes(chunk_bytes: int) -> None:
    if isinstance(chunk_bytes, bool) or not isinstance(chunk_bytes, int) or chunk_bytes < 1:
        raise ValueError(f"chunk_bytes must be a positive integer, got {chunk_bytes!r}")


def _validate_groups(groups: Iterable[str]) -> list[str]:
    if isinstance(groups, (str, bytes)):
        raise TypeError(
            f"groups must be an iterable of group/dataset names, not a bare "
            f"{type(groups).__name__}: {groups!r}"
        )
    group_list = list(groups)
    if not group_list:
        raise ValueError("groups is empty; name at least one group or dataset to hash")
    return group_list


def _encode_ref(f, val) -> bytes:
    import h5py

    if not val:
        return b"REF:<NULL_REF>"
    if isinstance(val, h5py.RegionReference):
        target = f[val].name.encode("utf-8")
        space = h5py.h5r.get_region(val, f.id)
        sel_type = space.get_select_type()
        if sel_type == h5py.h5s.SEL_HYPERSLABS:
            blocks = space.get_select_hyper_blocklist()
            sel_bytes = b"H:" + blocks.tobytes()
        elif sel_type == h5py.h5s.SEL_POINTS:
            pts = space.get_select_elem_pointlist()
            sel_bytes = b"P:" + pts.tobytes()
        else:
            sel_bytes = f"T:{sel_type}".encode("utf-8")
        return b"RREF:" + _frame(target) + _frame(sel_bytes)
    return b"REF:" + f[val].name.encode("utf-8")


def _encode_obj_element(f, val) -> bytes:
    import h5py

    if isinstance(val, h5py.Reference):
        return _encode_ref(f, val)
    if isinstance(val, bytes):
        return b"B:" + val
    if isinstance(val, str):
        return b"S:" + val.encode("utf-8")
    return b"R:" + repr(val).encode("utf-8")


def _encode_attr_value(f, val) -> bytes:
    import h5py
    import numpy as np

    if isinstance(val, h5py.Reference):
        return _encode_ref(f, val)
    if isinstance(val, np.ndarray):
        parts = [_frame(val.dtype.str.encode("utf-8")), _frame(repr(val.shape).encode("utf-8"))]
        if val.dtype.kind == "O":
            for elem in val.ravel():
                parts.append(_frame(_encode_obj_element(f, elem)))
        else:
            parts.append(_frame(np.ascontiguousarray(val).tobytes()))
        return b"ARR:" + b"".join(parts)
    if isinstance(val, (bytes, np.bytes_)):
        return b"B:" + bytes(val)
    if isinstance(val, (str, np.str_)):
        return b"S:" + str(val).encode("utf-8")
    if isinstance(val, np.generic):
        return b"NP:" + val.dtype.str.encode("utf-8") + b":" + val.tobytes()
    return b"R:" + repr(val).encode("utf-8")


def _hash_attrs(h, f, path: str, obj) -> None:
    keys = sorted(obj.attrs.keys())
    h.update(_frame(b"ATTRS:" + path.encode("utf-8")))
    h.update(len(keys).to_bytes(8, "little"))
    for k in keys:
        h.update(_frame(str(k).encode("utf-8")))
        h.update(_frame(_encode_attr_value(f, obj.attrs[k])))


def _hash_dataset(h, f, name: str, ds, chunk_bytes: int) -> None:
    import math
    import numpy as np

    h.update(_frame(repr((name, tuple(ds.shape), ds.dtype.str)).encode("utf-8")))
    if ds.ndim == 0:
        val = ds[()]
        if ds.dtype.kind == "O":
            h.update(_frame(_encode_obj_element(f, val)))
        else:
            raw = np.ascontiguousarray(np.asarray(val)).tobytes()
            h.update(_frame(raw))
        return

    n_rows = int(ds.shape[0])
    row_elems = math.prod(ds.shape[1:]) if ds.ndim > 1 else 1
    elem_bytes = max(1, int(ds.dtype.itemsize))
    row_bytes = max(1, row_elems * elem_bytes)
    step = max(1, chunk_bytes // row_bytes)

    if ds.dtype.kind == "O":
        if n_rows > 0 and row_elems > 0:
            import h5py

            str_info = h5py.check_string_dtype(ds.dtype)
            is_vlen_str = str_info is not None and str_info.length is None
            for start in range(0, n_rows, step):
                stop = min(start + step, n_rows)
                chunk = np.asarray(ds[start:stop]).ravel()
                if is_vlen_str:
                    for elem in chunk:
                        if isinstance(elem, bytes):
                            h.update(_frame(b"B:" + elem))
                        elif isinstance(elem, str):
                            h.update(_frame(b"S:" + elem.encode("utf-8")))
                        else:
                            h.update(_frame(_encode_obj_element(f, elem)))
                else:
                    for elem in chunk:
                        h.update(_frame(_encode_obj_element(f, elem)))
        return

    total_bytes = n_rows * row_elems * int(ds.dtype.itemsize)
    h.update(total_bytes.to_bytes(8, "little"))
    if n_rows > 0 and row_elems > 0:
        for start in range(0, n_rows, step):
            stop = min(start + step, n_rows)
            chunk = np.ascontiguousarray(ds[start:stop])
            h.update(chunk.tobytes())


def _collect_nodes(
    f,
    groups: list[str],
    path: str | os.PathLike,
    *,
    exclude: set[str] | None = None,
) -> tuple[dict, dict]:
    import h5py

    excl = set()
    for g in (exclude or ()):
        stripped = g.strip("/")
        if not stripped:
            raise ValueError(f"exclude_groups entries must name non-root groups; got {g!r}.")
        excl.add(f"/{stripped}")

    def _is_excluded(node_name: str) -> bool:
        return any(node_name == ex or node_name.startswith(ex + "/") for ex in excl)

    found_groups: dict = {}
    found_datasets: dict = {}
    for group in groups:
        if group not in f:
            raise KeyError(f"sha256_groups: no group {group!r} in {path}")
        node = f[group]
        if _is_excluded(node.name):
            continue
        if isinstance(node, h5py.Dataset):
            found_datasets[node.name] = node
        else:
            found_groups[node.name] = node

            def collect(_name, obj):
                if _is_excluded(obj.name):
                    return
                if isinstance(obj, h5py.Dataset):
                    found_datasets[obj.name] = obj
                elif isinstance(obj, h5py.Group):
                    found_groups[obj.name] = obj

            node.visititems(collect)
    return found_groups, found_datasets


def _hash_hdf5_nodes(
    h,
    f,
    group_names: list[str],
    path: str | os.PathLike,
    *,
    include_attrs: bool,
    include_root_attrs: bool,
    chunk_bytes: int,
    exclude: set[str] | None = None,
) -> None:
    if include_root_attrs:
        _hash_attrs(h, f, "/", f)
    found_groups, found_datasets = _collect_nodes(f, group_names, path, exclude=exclude)
    if include_attrs:
        for gname in sorted(found_groups):
            _hash_attrs(h, f, gname, found_groups[gname])
    for dname in sorted(found_datasets):
        ds = found_datasets[dname]
        if include_attrs:
            _hash_attrs(h, f, dname, ds)
        _hash_dataset(h, f, dname, ds, chunk_bytes)


def sha256_groups(
    path: str | os.PathLike,
    groups: Iterable[str],
    *,
    include_attrs: bool = False,
    include_root_attrs: bool = False,
    chunk_bytes: int = 8 * 1024 * 1024,
) -> str:
    """SHA-256 hex digest of every dataset under the named HDF5 groups of ``path``.

    Each dataset contributes its path in the file, its shape, its dtype and its bytes,
    streamed in bounded axis-0 chunks so large datasets do not require full-array allocation.
    ``h5py.Reference`` values are dereferenced to their target path so copied or repacked
    files produce identical digests. Datasets are hashed in sorted path order, so the order
    of ``groups`` changes nothing.

    Args:
        path: Path to the HDF5/NWB file or an open ``h5py.File`` handle.
        groups: Non-empty iterable of top-level or nested group/dataset names.
        include_attrs: When True, deterministically hash attributes on visited groups and
            datasets.
        include_root_attrs: When True and ``include_attrs`` is True, hash root attributes.
        chunk_bytes: Target memory budget in bytes per axis-0 read chunk (positive integer).

    Raises:
        FileNotFoundError: If ``path`` does not exist.
        KeyError: If the file holds no group or dataset of a given name; the message names it.
        TypeError: If ``groups`` is a bare ``str`` or ``bytes``.
        ValueError: If ``groups`` is empty or ``chunk_bytes`` is not a positive integer.
    """
    import h5py

    _validate_chunk_bytes(chunk_bytes)
    group_list = _validate_groups(groups)
    h = hashlib.sha256()
    if isinstance(path, h5py.File):
        _hash_hdf5_nodes(
            h,
            path,
            group_list,
            getattr(path, "filename", "<h5py.File>"),
            include_attrs=include_attrs,
            include_root_attrs=include_root_attrs,
            chunk_bytes=chunk_bytes,
        )
    else:
        with h5py.File(path, "r") as f:
            _hash_hdf5_nodes(
                h,
                f,
                group_list,
                path,
                include_attrs=include_attrs,
                include_root_attrs=include_root_attrs,
                chunk_bytes=chunk_bytes,
            )
    return h.hexdigest()


def nwb_fingerprint(
    path: str | os.PathLike,
    *,
    groups: Iterable[str] | None = None,
    exclude_groups: Iterable[str] | None = None,
    include_attrs: bool = True,
    include_root_attrs: bool | None = None,
    chunk_bytes: int = 8 * 1024 * 1024,
) -> str:
    """Content-addressed SHA-256 fingerprint of an NWB/HDF5 file.

    Hashes dataset shapes, dtypes, and contents (with ``h5py.Reference`` and
    ``h5py.RegionReference`` values dereferenced) and, by default, group/dataset/root
    attributes, independent of file-level HDF5 storage layout, chunking, compression,
    or filesystem timestamps.

    Args:
        path: Path to the NWB/HDF5 file or an already-open ``h5py.File`` handle.
        groups: Optional non-empty iterable of group/dataset names to restrict the
            fingerprint to; when ``None``, hashes root attributes (if ``include_attrs``)
            and all sorted top-level keys of the file.
        exclude_groups: Optional iterable of group/dataset paths to skip (e.g.
            ``("acquisition",)``). Mutually exclusive with ``groups``.
        include_attrs: When True (default), include sorted attributes on visited objects.
        include_root_attrs: Whether to include root attributes; defaults to ``include_attrs``.
        chunk_bytes: Target memory budget in bytes per axis-0 read chunk (positive integer).

    Raises:
        FileNotFoundError: If ``path`` does not exist.
        KeyError: If ``groups`` names a group or dataset absent from ``path``.
        TypeError: If ``groups`` or ``exclude_groups`` is a bare ``str`` or ``bytes``.
        ValueError: If ``groups`` is empty, both ``groups`` and ``exclude_groups`` are given,
            or ``chunk_bytes`` is not a positive integer.

    References:
        - Rübel, O. et al. (2022). The Neurodata Without Borders ecosystem for
          neurophysiological data science. *eLife*, 11, e78362. doi:10.7554/eLife.78362
        - National Institute of Standards and Technology (2015). Secure Hash Standard (SHS),
          FIPS PUB 180-4 (SHA-256).
    """
    import h5py

    _validate_chunk_bytes(chunk_bytes)
    if exclude_groups is not None:
        if isinstance(exclude_groups, (str, bytes)):
            raise TypeError(
                f"exclude_groups must be an iterable of group/dataset names, not a bare "
                f"{type(exclude_groups).__name__}: {exclude_groups!r}"
            )
        if groups is not None:
            raise ValueError("nwb_fingerprint: pass either groups or exclude_groups, not both.")
        excl_set = {str(g) for g in exclude_groups}
    else:
        excl_set = set()
    root_attrs_flag = include_attrs if include_root_attrs is None else bool(include_root_attrs)

    if groups is not None:
        return sha256_groups(
            path,
            groups,
            include_attrs=include_attrs,
            include_root_attrs=root_attrs_flag,
            chunk_bytes=chunk_bytes,
        )
    h = hashlib.sha256()
    if isinstance(path, h5py.File):
        top_keys = sorted(path.keys())
        _hash_hdf5_nodes(
            h,
            path,
            top_keys,
            getattr(path, "filename", "<h5py.File>"),
            include_attrs=include_attrs,
            include_root_attrs=root_attrs_flag,
            chunk_bytes=chunk_bytes,
            exclude=excl_set,
        )
    else:
        with h5py.File(path, "r") as f:
            top_keys = sorted(f.keys())
            _hash_hdf5_nodes(
                h,
                f,
                top_keys,
                path,
                include_attrs=include_attrs,
                include_root_attrs=root_attrs_flag,
                chunk_bytes=chunk_bytes,
                exclude=excl_set,
            )
    return h.hexdigest()


def require(path: str | os.PathLike, what: str, env_var: str | None = None) -> Path:
    """Return ``path`` if it exists, else raise with the fix in the message.

    Args:
        path: The resolved path to check.
        what: Human-readable description, e.g. ``"NWB session directory"``.
        env_var: Environment variable that would override it, if any.

    Raises:
        FileNotFoundError: `path` does not exist.
    """
    p = Path(path)
    if p.exists():
        return p
    hint = f" Set ${env_var} to point at it." if env_var else ""
    raise FileNotFoundError(f"{what} not found: {p}.{hint}")


def describe() -> dict:
    """Every root this module resolves, with whether it currently exists.

    Diagnostic helper -- reports whether external-data roots (``nwb_dir``, ``tfr_dir``,
    ``meta_dir``, ``analysis_dir``, ``conndb_dir``) and outputs/artifacts are configured.
    """
    result = {
        "PACKAGE_ROOT": {"path": str(PACKAGE_ROOT), "exists": PACKAGE_ROOT.exists()},
        f"outputs (${ENV_OUTPUTS_DIR})": {"path": str(outputs_dir()), "exists": outputs_dir().exists()},
        f"artifacts (${ENV_ARTIFACTS_DIR})": {"path": str(artifacts_dir()), "exists": artifacts_dir().exists()},
        "layer_masks": {"path": str(layer_masks_path()), "exists": layer_masks_path().exists()},
    }
    external_roots = {
        f"nwb_dir (${ENV_NWB_DIR})": nwb_dir,
        f"tfr_dir (${ENV_TFR_DIR})": tfr_dir,
        f"meta_dir (${ENV_META_DIR})": meta_dir,
        f"analysis_dir (${ENV_ANALYSIS_DIR})": analysis_dir,
        f"conndb_dir (${ENV_CONNDB_DIR})": conndb_dir,
    }
    for label, resolver in external_roots.items():
        try:
            p = resolver()
            result[label] = {"path": str(p), "exists": p.exists(), "configured": True}
        except FileNotFoundError as exc:
            result[label] = {"path": None, "exists": False, "configured": False, "error": str(exc)}
    return result

