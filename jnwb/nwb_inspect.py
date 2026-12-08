"""Structured NWB file discovery for jnwb."""

from __future__ import annotations

import functools
import os
import warnings
from pathlib import Path
from typing import Any

import h5py
import numpy as np
from hdmf.container import Container, Data
from pynwb import NWBHDF5IO, NWBFile, get_type_map

from jnwb.nwb_io import (
    ContainerTypeContradictionWarning,
    NWBInput,
    _with_nwb,
    nwb_read_io,
)

_MAX_SAMPLES = 5


class NWBInspectError(Exception):
    """Base for every error raised while addressing an NWB file's contents.

    The four classes below were independent, and one of them inherited `IndexError`
    while its three siblings inherited `Exception`, so no single `except` clause caught
    them. They keep their existing bases, so `except IndexError` around
    `ChannelIndexError` still works.
    """


class AmbiguousLayoutError(NWBInspectError):
    """The channel axis of a 2-D continuous series cannot be determined.

    Raised when neither dimension of the data matches the series' electrode count, or
    when both do. Guessing here returns a slice taken across channels at one instant as
    though it were one channel's time course.
    """


class AmbiguousAcquisitionError(NWBInspectError):
    """Several acquisitions are present and ``name`` was not specified."""


class AcquisitionNotFoundError(NWBInspectError):
    """The requested acquisition does not exist."""


class ChannelIndexError(NWBInspectError, IndexError):
    """The requested channel index is out of range for the continuous series."""


class UnitNotFoundError(NWBInspectError):
    """The requested units-table row does not exist."""


def _decode_bytes_replace(value: Any) -> Any:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _ndt(obj: h5py.Group | h5py.Dataset) -> str | None:
    raw = obj.attrs.get("neurodata_type")
    if raw is None:
        return None
    return _decode_bytes_replace(raw)


def _stored_description(ds: h5py.Dataset) -> str | None:
    """The column's stored NWB ``description``: ``""`` when stored empty, ``None`` when
    absent (an ``id`` column stores none)."""
    raw = ds.attrs.get("description")
    return None if raw is None else str(_decode_bytes_replace(raw))


def _sample_values(data: Any, n: int = _MAX_SAMPLES) -> list[Any]:
    shape = getattr(data, "shape", None)
    length = int(shape[0]) if shape is not None else len(data)
    if length == 0:
        return []
    take = min(n, length)
    values = data[:take]
    out: list[Any] = []
    for item in values:
        if isinstance(item, (bytes, np.bytes_)):
            out.append(item.decode("utf-8", errors="replace"))
        elif isinstance(item, np.generic):
            # `np.isnan` is defined only for floats and complex; calling it on a
            # string, a compound row or an object scalar raises TypeError, which is how
            # one nonnumeric interval column broke inspection of a whole real file. A NaN
            # still reads as None. Every other dtype passes through untouched, so a
            # malformed value stays visible as itself rather than being coerced into a
            # plausible one.
            if isinstance(item, (np.floating, np.complexfloating)) and np.isnan(item):
                out.append(None)
            else:
                out.append(item.item())
        else:
            out.append(item)
    return out


def _sample_column(ds: h5py.Dataset, n: int = _MAX_SAMPLES) -> list[Any]:
    return _sample_values(ds, n=n)


def _series_rate(group: h5py.Group) -> float | None:
    """Sampling rate declared by one series group, in Hz."""
    st = group.get("starting_time")
    if st is not None and "rate" in getattr(st, "attrs", {}):
        return float(st.attrs["rate"])
    rate = group.get("rate")
    if isinstance(rate, h5py.Dataset):
        return float(rate[()])
    return None


def _series_members(group: h5py.Group) -> list[tuple[str | None, str, h5py.Dataset, float | None]]:
    """Every continuous series directly under one container, as
    ``(series_name, data_relpath, data_dataset, rate_hz)``.

    The predecessor walked the whole subtree with ``visititems``, taking the first
    ``data`` leaf and the first ``rate`` leaf **independently**. On an `LFP` container
    holding `lfp_alpha` at 1000 Hz and `lfp_beta` at 500 Hz it reported `lfp_alpha`'s
    shape and path beside `lfp_beta`'s rate -- a sampling rate that belonged to a
    different array. Here ``data`` and ``rate`` always come from the same group, and a
    container holding several series returns several members rather than one blend of
    them.

    ``series_name`` is ``None`` for a series that is itself the container (a direct
    `ElectricalSeries`), and the wrapped name otherwise.
    """
    direct = group.get("data")
    if isinstance(direct, h5py.Dataset):
        return [(None, "data", direct, _series_rate(group))]
    members: list[tuple[str | None, str, h5py.Dataset, float | None]] = []
    for name in sorted(group.keys()):
        child = group[name]
        if not isinstance(child, h5py.Group):
            continue
        for sub_name, rel, ds, rate in _series_members(child):
            members.append((name if sub_name is None else f"{name}/{sub_name}",
                            f"{name}/{rel}", ds, rate))
    return members


def _interval_table_h5py(grp: h5py.Group, name: str, path: str) -> dict[str, Any]:
    """One interval table (a `TimeIntervals` group), from the file."""
    columns: list[dict[str, Any]] = []
    n_rows = None
    if "start_time" in grp and isinstance(grp["start_time"], h5py.Dataset):
        n_rows = int(grp["start_time"].shape[0])
    for col_name in sorted(grp.keys()):
        ds = grp[col_name]
        if not isinstance(ds, h5py.Dataset):
            continue
        columns.append(
            {
                "name": col_name,
                "dtype": str(ds.dtype),
                "shape": list(ds.shape),
                "sample_values": _sample_column(ds),
                "description": _stored_description(ds),
            }
        )
    return {"name": name, "path": path, "n_rows": n_rows, "columns": columns}


def _inspect_intervals_h5py(intervals: h5py.Group) -> list[dict[str, Any]]:
    tables: list[dict[str, Any]] = []
    for name in sorted(intervals.keys()):
        grp = intervals[name]
        if not isinstance(grp, h5py.Group):
            continue
        tables.append(_interval_table_h5py(grp, name, f"/intervals/{name}"))
    return tables


def _inspect_processing_intervals_h5py(handle: h5py.File) -> list[dict[str, Any]]:
    """The `TimeIntervals` in processing modules, listed as interval tables with their module."""
    if "processing" not in handle:
        return []
    processing = handle["processing"]
    tables: list[dict[str, Any]] = []
    for mod_name in sorted(processing.keys()):
        mod = processing[mod_name]
        if not isinstance(mod, h5py.Group):
            continue
        for cname in sorted(mod.keys()):
            obj = mod[cname]
            if not isinstance(obj, h5py.Group) or _ndt(obj) != "TimeIntervals":
                continue
            entry = _interval_table_h5py(obj, cname, f"/processing/{mod_name}/{cname}")
            entry["module"] = mod_name
            tables.append(entry)
    return tables


TIME_BY_CHANNEL = "time_by_channel"
CHANNEL_BY_TIME = "channel_by_time"
AMBIGUOUS_LAYOUT = "ambiguous"


def _series_group(container: h5py.Group, data_relpath: str) -> h5py.Group | None:
    """The group that directly holds one series' `data`, resolved from its relpath.

    `_series_members` reports where each `data` leaf sits but not the group owning it, and the
    owner is what carries that series' own `neurodata_type`: the members of an `LFP` container
    are `ElectricalSeries` and the container is not. Resolving the path here keeps
    `_series_members`' return shape untouched.
    """
    node: Any = container
    for part in data_relpath.split("/")[:-1]:
        node = node.get(part)
        if not isinstance(node, h5py.Group):
            return None
    return node


def _h5_channel_count(group: h5py.Group, data_relpath: str | None) -> int | None:
    """Length of the electrode region sitting beside `data`, or ``None``.

    The series' own region is the arbiter, not the whole electrode table: a series may
    cover a subset of a 384-channel probe.
    """
    if data_relpath is None:
        return None
    node = _series_group(group, data_relpath)
    if node is None:
        return None
    region = node.get("electrodes")
    if region is None:
        return None
    try:
        n = len(region)
    except TypeError as error:
        warnings.warn(
            f"{group.name}: the electrode region of the series at {data_relpath!r} has no length "
            f"({type(error).__name__}: {error}), so its channel axis is guessed from the shape.",
            UserWarning,
            stacklevel=2,
        )
        return None
    return int(n) or None


def _pynwb_channel_count(series: Any) -> int | None:
    """The same arbiter on the pynwb path: ``len(series.electrodes)``."""
    region = getattr(series, "electrodes", None)
    if region is None:
        return None
    try:
        n = len(region)
    except TypeError as error:
        warnings.warn(
            f"the electrode region of {getattr(series, 'name', 'a series')!r} has no length "
            f"({type(error).__name__}: {error}), so its channel axis is guessed from the shape.",
            UserWarning,
            stacklevel=2,
        )
        return None
    return int(n) or None


#: Series types that carry an electrode region. The NWB schema puts time on the first axis of
#: every TimeSeries; only these types have an electrode count that can contradict it, and a
#: file of theirs that lacks the region falls back to the shape guess. Every other typed series
#: is read time-first, since the shape guess would read five samples of ten values as five
#: channels.
_ELECTRODE_TYPES = frozenset({"ElectricalSeries", "SpikeEventSeries"})


def _resolve_layout(
    shape: Any, n_channels: int | None, neurodata_type: str | None = None
) -> tuple[str, str]:
    """Decide which axis of a 2-D continuous series holds channels.

    This was ``shape[0] >= shape[1]``, which never consulted the electrode count.
    A 64-channel x 1000-sample recording came out ``channel_by_time`` only by accident of
    being wider than tall, and a 50-sample x 100-channel one came out ``channel_by_time``
    while the same ``inspect`` dict carried 100 electrodes.

    Returns ``(layout, basis)``. ``basis`` is internal and says whether the answer came
    from the electrode count or from the shape guess that is all there is without one.
    """
    rows, cols = int(shape[0]), int(shape[1])
    if n_channels:
        n = int(n_channels)
        if cols == n and rows != n:
            return TIME_BY_CHANNEL, "electrode_count"
        if rows == n and cols != n:
            return CHANNEL_BY_TIME, "electrode_count"
        # Both sides match (a square array) or neither does. Guessing here is exactly how
        # a slice across channels gets returned as a channel's time course.
        return AMBIGUOUS_LAYOUT, "electrode_count"
    if neurodata_type is not None and neurodata_type not in _ELECTRODE_TYPES:
        return TIME_BY_CHANNEL, "schema"
    # Nothing to arbitrate with. The shape heuristic is the only answer available.
    return (TIME_BY_CHANNEL if rows >= cols else CHANNEL_BY_TIME), "shape"


CONTINUOUS_KEYS = (
    "name", "path", "neurodata_type", "packaging", "series",
    "data_path", "data_shape", "data_dtype", "layout", "rate_hz", "starting_time",
    "unit", "conversion", "offset",
)


def _starting_time_s(series: Any) -> float | None:
    """A series' ``starting_time`` in seconds, or ``None`` when it has none (timestamps)."""
    start = getattr(series, "starting_time", None)
    if start is None:
        return None
    start = float(start)
    return None if np.isnan(start) else start

#: Data units the NWB core schema pins to a declared type. These are *fixed values* in the
#: standard, not defaults -- ``ElectricalSeries.data.unit`` carries ``value: volts``, which is
#: why a stored unit that differs contradicts the declaration rather than merely overriding it.
#: It is also why the file is the only place the disagreement survives: pynwb substitutes the
#: fixed value on read, so an `ElectricalSeries` whose file stores ``n.a.`` still reports
#: ``volts`` through the object model.
_SCHEMA_FIXED_DATA_UNIT = {"ElectricalSeries": "volts"}


@functools.lru_cache(maxsize=32)
def _registered_types(
    path: str, _mtime_ns: int, _size: int
) -> tuple[dict[str, frozenset] | None, str | None]:
    """``(namespaces, reason)`` for the file at ``path``.

    ``namespaces`` maps each namespace pynwb knows, pynwb's own plus every one the file embeds
    under ``/specifications`` (what a read of that file can open), to the types it registers.
    When the namespaces cannot be loaded it is ``None`` and ``reason`` names the exception, so
    nothing is claimed about a type and the caller can say why. Keyed on modification time and
    size, so a rewritten file is read again.
    """
    catalog = get_type_map().namespace_catalog
    try:
        with h5py.File(path, "r") as f:
            NWBHDF5IO.load_namespaces(catalog, file=f)
    except Exception as error:
        return None, f"{type(error).__name__}: {error}"
    return {ns: frozenset(catalog.get_namespace(ns).get_registered_types())
            for ns in catalog.namespaces}, None


def _warn_check_not_run(ndt: str, filename: str, reason: str) -> None:
    """Warn that the undefined-type check of one group could not run, and why."""
    warnings.warn(
        f"{filename}: the undefined-type check did not run for neurodata_type {ndt!r}, so a type "
        f"no namespace defines is not reported here ({reason}).",
        UserWarning,
        stacklevel=3,
    )


def _unknown_type(obj: h5py.Group, ndt: str) -> str | None:
    """The phrase for a declared type no namespace the reader loads defines, else ``None``.

    pynwb leaves such a group out of the object model, so every jnwb read refuses it while
    the file lists it. The type is looked up in the namespace the group names, or in every
    namespace when it names none. When the check cannot run, it warns with the reason.
    """
    filename = obj.file.filename
    try:
        st = os.stat(filename)
    except OSError as error:
        _warn_check_not_run(ndt, filename, f"{type(error).__name__}: {error}")
        return None
    known, reason = _registered_types(os.path.realpath(filename), st.st_mtime_ns, st.st_size)
    if known is None:
        _warn_check_not_run(ndt, filename, reason)
        return None
    ns = _decode_bytes_replace(obj.attrs.get("namespace"))
    if ns in known:
        if ndt in known[ns]:
            return None
        where = f"namespace {ns!r}"
    elif any(ndt in types for types in known.values()):
        return None
    else:
        where = "any namespace pynwb or the file defines"
    return (f"declares neurodata_type {ndt!r}, which {where} does not define, so pynwb "
            "leaves it out of the object model and no jnwb read can open it")


def _series_unit(data_ds: h5py.Dataset) -> str | None:
    """The `unit` recorded beside one series' `data`, or ``None`` when it carries none."""
    raw = data_ds.attrs.get("unit")
    return None if raw is None else _decode_bytes_replace(raw)


def _scalar_float(val: Any) -> float | None:
    """Scalar float from an object attribute, or ``None`` when absent or NaN."""
    if val is None:
        return None
    f = float(val)
    return None if np.isnan(f) else f


def _scalar_float_attr(obj: h5py.Dataset | h5py.Group, attr: str) -> float | None:
    """Scalar float attribute on an HDF5 object, or ``None`` when absent or NaN."""
    raw = obj.attrs.get(attr)
    if raw is None:
        return None
    arr = np.asarray(raw)
    if arr.size != 1:
        return None
    val = float(arr.item())
    return None if np.isnan(val) else val


def _series_object_unit(series: Any) -> str | None:
    """Unit string for a pynwb series: HDF5 ``data.attrs['unit']`` when backed, else ``series.unit``."""
    data = getattr(series, "data", None)
    if isinstance(data, h5py.Dataset):
        return _series_unit(data)
    raw = getattr(series, "unit", None)
    return None if raw is None else _decode_bytes_replace(raw)


def _type_contradictions(
    container: h5py.Group,
    members: list[tuple[str | None, str, h5py.Dataset, float | None]],
) -> list[tuple[str, str]]:
    """One ``(case, phrase)`` per series whose own declared type disagrees with what it stores.

    Two shapes are reported and nothing else is:

    * a declared type the schema fixes a data unit for, where the stored unit is a different
      one -- the container says extracellular voltage and holds something that is not; the case
      is ``"unit"``;
    * no declared type at all, where nothing in the file says what the series holds; or a
      declared type that no namespace pynwb or the file defines, which pynwb leaves out of the
      object model. The case is ``"type"``.

    A series carrying no `unit` is deliberately not reported. An absent unit contradicts
    nothing, and a warning that also fires on every merely incomplete file carries no more
    information than one that fires on all of them.
    """
    findings: list[tuple[str, str]] = []
    for series_name, relpath, data_ds, _rate in members:
        owner = _series_group(container, relpath)
        if owner is None:
            continue
        label = series_name or "data"
        ndt = _ndt(owner)
        unit = _series_unit(data_ds)
        if ndt is None:
            stored = f"unit {unit!r}" if unit is not None else "no unit"
            findings.append(("type", (
                f"{label} declares no neurodata_type, so nothing in the file says what signal "
                f"class it holds; it stores {stored} with dtype {data_ds.dtype}"
            )))
            continue
        unknown = _unknown_type(owner, ndt)
        if unknown is not None:
            findings.append(("type", f"{label} {unknown}"))
            continue
        fixed = _SCHEMA_FIXED_DATA_UNIT.get(ndt)
        if fixed is not None and unit is not None and unit != fixed:
            findings.append(("unit", (
                f"{label} declares neurodata_type {ndt!r}, for which the NWB schema fixes the "
                f"data unit to {fixed!r}, but it stores unit {unit!r} with dtype "
                f"{data_ds.dtype}"
            )))
    return findings


def _warn_type_contradiction(
    container: h5py.Group,
    path: str,
    members: list[tuple[str | None, str, h5py.Dataset, float | None]],
) -> None:
    """Report, once per container, every series in it whose declared type disagrees.

    Warn, never refuse. The warning is the whole signal; no jnwb
    operation branches on it and the container is read exactly as it would have been.
    The first sentence names the case: a container whose only contradictions are unit-scale
    ones is headed as a unit contradiction, every other one as a type contradiction.
    """
    findings = _type_contradictions(container, members)
    if not findings:
        return
    if all(case == "unit" for case, _ in findings):
        head = (f"{path}: declared unit disagrees with the unit the NWB schema fixes for the "
                "declared neurodata_type.")
    else:
        head = f"{path}: declared type disagrees with what the file stores."
    warnings.warn(
        head + " "
        + "; ".join(phrase for _, phrase in findings)
        + ". jnwb reads the container unchanged and nothing downstream branches on this "
        "warning; the typing is the file's to correct.",
        ContainerTypeContradictionWarning,
        stacklevel=2,
    )


def _packaging_label(ndt: str | None, wraps_series: bool) -> str:
    """The `packaging` of one continuous entry: `lfp_wrapped` for an LFP, `wrapped` for any other
    container that holds its series, and `direct` for a series that holds its own data.

    Both call forms of `inspect` take their label here, so a file and the object model it was
    written from name each container the same way.
    """
    if ndt == "LFP":
        return "lfp_wrapped"
    return "wrapped" if wraps_series else "direct"


def _continuous_entry_h5py(group: h5py.Group, name: str, path: str) -> dict[str, Any]:
    """One `processing_continuous`/`acquisitions` entry, from the file.

    Every key in `CONTINUOUS_KEYS` is always present, `None` where it is not
    known, so `inspect` reports one schema rather than a key set that depends on what
    the file happened to contain.
    """
    ndt = _ndt(group)
    members = _series_members(group)
    # Report a container whose declared type contradicts its contents, and proceed.
    # This sits on the h5py path because it is the only one that can witness the
    # contradiction: pynwb substitutes the schema's fixed `unit` on read, and drops an
    # untyped container from the object model entirely.
    _warn_type_contradiction(group, path, members)
    entry: dict[str, Any] = {
        "name": name,
        "path": path,
        "neurodata_type": ndt,
        "packaging": _packaging_label(ndt, any(m[0] is not None for m in members)),
        "series": [m[0] for m in members if m[0] is not None] or None,
        "data_path": None,
        "data_shape": None,
        "data_dtype": None,
        "layout": None,
        "rate_hz": None,
        "starting_time": None,
        "unit": None,
        "conversion": None,
        "offset": None,
    }
    # Several series under one container is a question, not an answer: which one is "the"
    # rate, shape and path? The caller names the series it wants.
    if len(members) == 1:
        _, relpath, data_ds, rate = members[0]
        entry["data_path"] = f"{path}/{relpath}"
        entry["data_shape"] = list(data_ds.shape)
        entry["data_dtype"] = str(data_ds.dtype)
        node = _series_group(group, relpath)
        if len(data_ds.shape) == 2:
            entry["layout"] = _resolve_layout(
                data_ds.shape, _h5_channel_count(group, relpath),
                _ndt(node) if node is not None else None)[0]
        entry["rate_hz"] = rate
        st = node.get("starting_time") if node is not None else None
        if isinstance(st, h5py.Dataset) and st.shape == ():
            start = float(st[()])
            entry["starting_time"] = None if np.isnan(start) else start
        entry["unit"] = _series_unit(data_ds)
        entry["conversion"] = _scalar_float_attr(data_ds, "conversion")
        entry["offset"] = _scalar_float_attr(data_ds, "offset")
    return entry


def _inspect_acquisitions_h5py(acquisition: h5py.Group) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for name in sorted(acquisition.keys()):
        obj = acquisition[name]
        if not isinstance(obj, h5py.Group):
            continue
        out.append(_continuous_entry_h5py(obj, name, f"/acquisition/{name}"))
    return out


def _inspect_processing_continuous_h5py(handle: h5py.File) -> list[dict[str, Any]]:
    if "processing" not in handle:
        return []
    processing = handle["processing"]
    out: list[dict[str, Any]] = []
    for mod_name in sorted(processing.keys()):
        mod = processing[mod_name]
        if not isinstance(mod, h5py.Group):
            continue
        for cname in sorted(mod.keys()):
            obj = mod[cname]
            if not isinstance(obj, h5py.Group):
                continue
            if not _series_members(obj):
                continue
            entry = _continuous_entry_h5py(
                obj, cname, f"/processing/{mod_name}/{cname}")
            entry["module"] = mod_name
            out.append(entry)
    return out


def _inspect_electrodes_h5py(electrodes: h5py.Group) -> dict[str, Any]:
    columns = []
    n_rows = None
    if "id" in electrodes:
        n_rows = int(electrodes["id"].shape[0])
    for col_name in sorted(electrodes.keys()):
        ds = electrodes[col_name]
        if isinstance(ds, h5py.Dataset):
            columns.append({"name": col_name, "dtype": str(ds.dtype),
                            "description": _stored_description(ds)})
    return {"n_rows": n_rows, "columns": columns}


def _inspect_units_h5py(units: h5py.Group) -> dict[str, Any]:
    columns = []
    n_rows = None
    if "id" in units:
        n_rows = int(units["id"].shape[0])
    for col_name in sorted(units.keys()):
        ds = units[col_name]
        if isinstance(ds, h5py.Dataset):
            columns.append({"name": col_name, "dtype": str(ds.dtype),
                            "description": _stored_description(ds)})
    return {
        "n_rows": n_rows,
        "columns": columns,
        "has_spike_times": "spike_times" in units,
    }


#: Marks a bare series name that more than one processing container holds.
_SHARED_BARE_NAME = object()


def _register_processing_container(
    mod_name: str,
    cname: str,
    obj: Any,
    found: dict[str, Any],
    top_level: list[str],
    container_keys: dict[str, list[str]],
    held_by: dict[str, list[tuple[str, Any]]],
) -> None:
    members = _object_members(obj)
    ndt = getattr(obj, "neurodata_type", type(obj).__name__)
    # An empty container of a series type is kept, so naming it gets the refusal it always had.
    if not members and ndt not in _SERIES_CONTAINERS:
        return
    key = f"{mod_name}/{cname}"
    found[cname] = obj
    found[key] = obj
    container_keys.setdefault(cname, []).append(key)
    # A call that omits the name chooses among electrical containers and direct series; a
    # behavior container is reached by name only.
    if ndt in _ELECTRICAL_CONTAINERS or (members and members[0][0] is None):
        if cname not in top_level:
            top_level.append(cname)
    for sname, s in members:
        if sname is None:
            continue
        held_by.setdefault(sname, []).append((key, s))
        if sname not in found:
            found[sname] = s
        found[f"{key}/{sname}"] = s


def _mark_shared_processing_names(
    found: dict[str, Any],
    container_keys: dict[str, list[str]],
    held_by: dict[str, list[tuple[str, Any]]],
) -> None:
    # A bare name is marked shared, not resolved to whichever entry came first, when two
    # containers have it, or a container has it and another container holds a series of that
    # name. `resolve_acquisition` refuses a shared name and names the qualified forms.
    for sname, holders in held_by.items():
        if len(holders) > 1 and any(found.get(sname) is s for _, s in holders):
            found[sname] = _SHARED_BARE_NAME
    for cname, keys in container_keys.items():
        if len(keys) > 1 or any(owner != keys[0] for owner, _ in held_by.get(cname, [])):
            found[cname] = _SHARED_BARE_NAME


def _find_processing_series(nwb: NWBFile) -> tuple[dict[str, Any], list[str]]:
    """Return (lookup_dict, top_level_names) for series in nwb.processing.

    The lookup holds each container that holds series under its name and ``module/name``, and
    each of those series under its bare name and ``module/container/series``. ``top_level_names``
    keeps the LFP containers and direct series that a bare-name call has always chosen among, so
    a behavior container read by name does not make an omitted name ambiguous.
    """
    found: dict[str, Any] = {}
    top_level: list[str] = []
    container_keys: dict[str, list[str]] = {}
    held_by: dict[str, list[tuple[str, Any]]] = {}
    if not nwb.processing:
        return found, top_level
    for mod_name, mod in nwb.processing.items():
        for cname, obj in getattr(mod, "data_interfaces", {}).items():
            _register_processing_container(
                mod_name, cname, obj, found, top_level, container_keys, held_by
            )
    _mark_shared_processing_names(found, container_keys, held_by)
    return found, top_level


def _shared_name_error(name: str, proc_dict: dict[str, Any]) -> AmbiguousAcquisitionError:
    """The refusal for a bare processing name that more than one entry has, naming each form."""
    qualified = sorted(k for k in proc_dict if "/" in k and k.rsplit("/", 1)[-1] == name)
    return AmbiguousAcquisitionError(
        f"'{name}' names more than one processing entry: {qualified}. Pass the qualified name."
    )


#: Containers whose series are electrical series; only their refusal wording differs.
_ELECTRICAL_CONTAINERS = frozenset({"LFP", "FilteredEphys"})
#: Every container type jnwb reads series from; an empty one of these is kept by name.
_SERIES_CONTAINERS = _ELECTRICAL_CONTAINERS | frozenset({
    "BehavioralEpochs", "BehavioralEvents", "BehavioralTimeSeries", "CompassDirection",
    "EyeTracking", "Fluorescence", "Position", "PupilTracking",
})


def _object_members(obj: Any) -> list[tuple[str | None, Any]]:
    """The series ``obj`` holds, as ``(series_name, series)``, by the rule `_series_members`
    applies to a file.

    An object with its own ``data`` is one series, named ``None``. Any other object holds the
    series of each child container, named by its path below it, children taken in name order.
    `Data` children (columns, region references) are not containers and hold no series, as the
    file walk does not descend into a dataset. Both call forms of `inspect` and the reader use
    this one rule, so a container is described and unwrapped the same way from a file and from
    the object model it was written from.
    """
    if getattr(obj, "data", None) is not None:
        return [(None, obj)]
    members: list[tuple[str | None, Any]] = []
    for child in sorted(getattr(obj, "children", ()), key=lambda c: c.name):
        if isinstance(child, Data) or not isinstance(child, Container):
            continue
        for sub_name, series in _object_members(child):
            members.append((child.name if sub_name is None else f"{child.name}/{sub_name}", series))
    return members


def _acquisition_nested_series(nwb: NWBFile) -> dict[str, list[Any]]:
    """Series held inside ``/acquisition`` containers, by `_object_members`: ``LFP``,
    ``FilteredEphys``, the behavior containers and any other container that holds series.

    Keyed by the bare series name and by ``container/series``. A bare name held by two
    containers maps to both, so the caller can refuse it rather than pick one.
    """
    found: dict[str, list[Any]] = {}
    for cname, obj in (nwb.acquisition or {}).items():
        for sname, series in _object_members(obj):
            if sname is None:
                continue
            found.setdefault(sname, []).append(series)
            found.setdefault(f"{cname}/{sname}", []).append(series)
    return found


def _why_unread(nwb: NWBFile, name: str) -> str:
    """Why the file holds ``acquisition/<name>`` while the object model does not, or ``""``."""
    source = getattr(nwb, "container_source", None)
    if not source or not os.path.exists(source):
        return ""
    try:
        with h5py.File(source, "r") as f:
            obj = f.get(f"acquisition/{name}")
            if not isinstance(obj, h5py.Group):
                return ""
            ndt = _ndt(obj)
            if ndt is None:
                return (" in the object model: the file holds it but declares no "
                        "neurodata_type, so pynwb leaves it out")
            unknown = _unknown_type(obj, ndt)
    except OSError as error:
        return (f" in the object model: the file could not be read to say why "
                f"({type(error).__name__}: {error})")
    return f" in the object model: the file holds it but {unknown}" if unknown else ""


def resolve_acquisition(path_or_nwb: NWBInput, name: str | None = None) -> str:
    """Resolve an acquisition or processing continuous series name.

    When ``name`` is omitted:
    - use the sole continuous series when exactly one exists (in acquisitions or processing modules);
    - otherwise raise :class:`AmbiguousAcquisitionError`.

    Raises:
        FileNotFoundError: `path_or_nwb` is a path that does not exist.
        MissingRequiredNWBFieldError: The file lacks a required field (such as
            `session_description`).
        AcquisitionNotFoundError: the file holds no acquisition or processing continuous series, or
            `name` names none of them.
        AmbiguousAcquisitionError: `name` is omitted and several continuous series exist; `name`
            names a series in more than one container, or names both an acquisition and a processing
            series; or a bare processing name is shared by several processing entries.
    """
    def _resolve(nwb: NWBFile) -> str:
        acq_names = sorted(nwb.acquisition.keys()) if nwb.acquisition else []
        proc_dict, proc_top = _find_processing_series(nwb)

        all_available = sorted(set(acq_names) | set(proc_top))
        # A processing behavior container is reachable by name but not by omission, so a name
        # is still looked up when only such containers exist.
        if not all_available and (name is None or not proc_dict):
            raise AcquisitionNotFoundError("No acquisitions or processing continuous series found in NWB file")

        if name is not None:
            in_acquisition = bool(nwb.acquisition) and name in nwb.acquisition
            in_processing = name in proc_dict
            nested = _acquisition_nested_series(nwb)
            if name in nested and not in_acquisition:
                qualified = sorted(k for k in nested if "/" in k and k.rsplit("/", 1)[-1] == name)
                if len(nested[name]) > 1 or in_processing:
                    raise AmbiguousAcquisitionError(
                        f"'{name}' names a series in more than one container: "
                        f"{qualified + (['a processing series'] if in_processing else [])}. "
                        f"Pass the qualified name container/series."
                    )
                return name
            # Both used to be true happily, and acquisition won by the order of
            # these two `if`s. Nothing said so, and the two objects are different data.
            if in_acquisition and in_processing:
                qualified = sorted(
                    k for k in proc_dict if "/" in k and k.rsplit("/", 1)[-1] == name
                )
                raise AmbiguousAcquisitionError(
                    f"'{name}' names both /acquisition/{name} and "
                    f"{qualified or ['a processing series']}. "
                    f"Pass the qualified processing name to mean the latter."
                )
            if in_processing and proc_dict[name] is _SHARED_BARE_NAME:
                raise _shared_name_error(name, proc_dict)
            if in_acquisition or in_processing:
                return name
            nested_names = sorted(k for k in nested if "/" in k)
            raise AcquisitionNotFoundError(
                f"Series '{name}' not found{_why_unread(nwb, name)}. Available: {all_available}"
                + (f"; series inside containers: {nested_names}" if nested_names else "")
            )

        if len(all_available) == 1:
            if proc_dict.get(all_available[0]) is _SHARED_BARE_NAME:
                raise _shared_name_error(all_available[0], proc_dict)
            return all_available[0]
        raise AmbiguousAcquisitionError(
            f"Several continuous series present: {all_available}. Pass name=<series> explicitly."
        )

    return _with_nwb(path_or_nwb, _resolve)


def _electrical_series_from_acquisition(acq: Any, name: str | None = None):
    """Unwrap a container to the series it holds, by `_object_members` (`LFP`, `FilteredEphys`,
    a behavior container such as `EyeTracking`, or any other container that holds series). An
    object that holds its own data is returned as is. A container with no series and no data of
    its own is refused by name, as `LFP`, `FilteredEphys` and behavior containers always were.

    This was ``next(iter(...))``, so a container holding two series silently
    returned whichever came first, while `inspect` reported a third answer built from
    both. A container that holds more than one series is a question for the caller.
    """
    members = _object_members(acq)
    if members and members[0][0] is None:
        return acq
    ndt = getattr(acq, "neurodata_type", type(acq).__name__)
    label = name or getattr(acq, "name", ndt)
    if not members:
        kind = "electrical series" if ndt in _ELECTRICAL_CONTAINERS else "series"
        raise AcquisitionNotFoundError(f"Container '{label}' holds no {kind}")
    if len(members) > 1:
        kind = "electrical series" if ndt in _ELECTRICAL_CONTAINERS else "series"
        raise AmbiguousAcquisitionError(
            f"Container '{label}' wraps {len(members)} {kind}: "
            f"{sorted(sname for sname, _ in members)}. Pass name=<series> explicitly."
        )
    return members[0][1]


def unit_spike_times(path_or_nwb: NWBInput, unit_index: int = 0) -> np.ndarray:
    """Return spike times (seconds) for one units-table row.

    Parameters
    ----------
    path_or_nwb:
        NWB path or in-memory :class:`pynwb.NWBFile`.
    unit_index:
        Row index in the units table (0-based).

    Raises
    ------
    FileNotFoundError
        `path_or_nwb` is a path that does not exist.
    MissingRequiredNWBFieldError
        The file lacks a required field (such as `session_description`).
    UnitNotFoundError
        the file has no units table, `unit_index` is outside `0..n_units - 1`, or the units table
        has no `spike_times` column.
    """

    def _read(nwb: NWBFile) -> np.ndarray:
        if nwb.units is None:
            raise UnitNotFoundError("NWB file has no units table")
        if unit_index < 0 or unit_index >= len(nwb.units):
            raise UnitNotFoundError(
                f"Unit index {unit_index} out of range for {len(nwb.units)} units"
            )
        if "spike_times" not in nwb.units.colnames:
            raise UnitNotFoundError("Units table has no spike_times column")
        return np.asarray(nwb.units["spike_times"][unit_index], dtype=np.float64)

    return _with_nwb(path_or_nwb, _read)


def _warn_if_declared_unit_contradicts_storage(series: Any, acq_name: str, channel: int) -> None:
    """Warn when the type this series declares fixes a data unit the file does not store.

    `inspect` warns where the contradiction is *declared*; the harm *lands* here.
    An int16 spike container declared `ElectricalSeries` is exactly the case where applying
    the volts conversion is wrong, and this function returned the converted array and warned
    nothing.

    The object model cannot witness the disagreement: pynwb substitutes the schema's fixed
    value on read, so `series.unit` reads ``'volts'`` for a file that stores ``'n.a.'`` --
    measured. What *is* reachable is the unit recorded beside `data`, because a lazily read
    series leaves `series.data` as a live `h5py.Dataset` carrying its own attrs. No second
    open is needed, which is cheaper than this defect was first recorded as costing.

    For an in-memory file never written to disk there is no stored unit and nothing to
    contradict, so `data` has no attrs and this returns silently.
    """
    ndt = getattr(series, "neurodata_type", type(series).__name__)
    fixed = _SCHEMA_FIXED_DATA_UNIT.get(ndt)
    if fixed is None:
        return
    data = getattr(series, "data", None)
    attrs = getattr(data, "attrs", None)
    if attrs is None:
        return
    try:
        stored = attrs.get("unit")
    except Exception as error:
        warnings.warn(
            f"acquisition_channel: series '{acq_name}' declares neurodata_type {ndt!r}, for which "
            f"the NWB schema fixes the data unit to {fixed!r}, but its stored unit could not be "
            f"read ({type(error).__name__}: {error}), so the volts scaling is unchecked.",
            RuntimeWarning,
            # Frames between the warning and the caller, as in the warning below.
            stacklevel=5,
        )
        return
    if stored is None:
        return
    stored = _decode_bytes_replace(stored)
    if stored == fixed:
        return
    conversion = getattr(series, "conversion", None)
    channel_conversion = getattr(series, "channel_conversion", None)
    factors = ("none" if channel_conversion is None
               else np.asarray(channel_conversion[:], dtype=np.float64).ravel().tolist())
    dtype = getattr(data, "dtype", None)
    warnings.warn(
        f"acquisition_channel: series '{acq_name}' declares neurodata_type {ndt!r}, for which "
        f"the NWB schema fixes the data unit to {fixed!r}, but the file stores unit "
        f"{stored!r} (dtype {dtype}). The returned array has had conversion="
        f"{conversion!r} and channel_conversion={factors} (channel {channel}) applied, and is "
        f"being presented as {fixed}, which is wrong if the series does not hold extracellular "
        f"voltage. `series.unit` cannot show you this: pynwb substitutes the schema's fixed "
        f"value on read.",
        RuntimeWarning,
        # Frames between the warning and the caller: this function, `_read`, `_with_nwb`,
        # `acquisition_channel`. The warning is attributed to the line that called it.
        stacklevel=5,
    )


def _to_physical(
    series: Any, data: np.ndarray, channel: int, n_channels: int, name: str
) -> np.ndarray:
    """Scale one channel's stored samples: ``conversion``, then ``channel_conversion``, then ``offset``.

    ``channel`` indexes the series' ``channel_conversion`` and must be below ``n_channels``, the
    channel count the factors must match. A NaN ``conversion`` or ``offset`` is skipped; a factor
    of 1.0 (or an offset of 0.0) leaves the data as it is. A ``channel_conversion`` whose length
    is not ``n_channels`` raises ``ValueError``.
    """
    conversion = getattr(series, "conversion", None)
    if conversion is not None and not np.isnan(float(conversion)):
        c_val = float(conversion)
        if c_val != 1.0:
            data = data * c_val
    # `channel_conversion` is the per-channel factor of an ElectricalSeries, applied after
    # `conversion` and before `offset`; indexed on the channel axis, like `channel`.
    channel_conversion = getattr(series, "channel_conversion", None)
    if channel_conversion is not None:
        factors = np.asarray(channel_conversion[:], dtype=np.float64).ravel()
        if factors.size != n_channels:
            raise ValueError(
                f"Series '{name}' stores {factors.size} channel_conversion factors "
                f"for {n_channels} channels; the physical value of channel {channel} "
                f"cannot be computed"
            )
        if factors[channel] != 1.0:
            data = data * factors[channel]
    offset = getattr(series, "offset", None)
    if offset is not None and not np.isnan(float(offset)):
        o_val = float(offset)
        if o_val != 0.0:
            data = data + o_val
    return data


def _resolve_series_container(nwb: NWBFile, acq_name: str) -> Any:
    nested = _acquisition_nested_series(nwb)
    if nwb.acquisition and acq_name in nwb.acquisition:
        return nwb.acquisition[acq_name]
    if acq_name in nested:
        return nested[acq_name][0]
    proc_dict, _ = _find_processing_series(nwb)
    return proc_dict[acq_name]


def _read_channel_slice(series: Any, acq_name: str, channel: int) -> tuple[np.ndarray, int]:
    shape = series.data.shape
    if len(shape) == 1:
        if channel != 0:
            raise ChannelIndexError(
                f"Channel index {channel} out of range for 1D series '{acq_name}' with shape {shape}"
            )
        return np.asarray(series.data[:], dtype=np.float64), 1
    if len(shape) == 2:
        n_channels = _pynwb_channel_count(series)
        layout, basis = _resolve_layout(
            shape, n_channels, getattr(series, "neurodata_type", None))
        if layout == AMBIGUOUS_LAYOUT:
            raise AmbiguousLayoutError(
                f"Cannot tell which axis of series '{acq_name}' holds channels: "
                f"shape {tuple(shape)} against {n_channels} electrodes, so neither "
                f"dimension matches or both do. Guessing would return a slice "
                f"across channels as a channel's time course."
            )
        n = shape[1] if layout == TIME_BY_CHANNEL else shape[0]
        if channel < 0 or channel >= n:
            raise ChannelIndexError(
                f"Channel index {channel} out of range for series '{acq_name}' "
                f"with {n} channels (layout {layout}, decided by {basis})"
            )
        raw = series.data[:, channel] if layout == TIME_BY_CHANNEL else series.data[channel, :]
        return np.asarray(raw, dtype=np.float64), n
    raise ValueError(
        f"Unsupported series data shape {shape} for '{acq_name}' (expected 1D or 2D)"
    )


def _require_valid_rate(series: Any, acq_name: str) -> float:
    rate = getattr(series, "rate", None)
    if rate is None:
        raise AcquisitionNotFoundError(
            f"Series '{acq_name}' has no constant sampling rate: it stores explicit "
            "timestamps. Epoching by sample index needs a constant rate, so read its "
            "timestamps instead"
        )
    if not (np.isfinite(rate) and rate > 0):
        raise AcquisitionNotFoundError(
            f"Series '{acq_name}' has sampling rate {float(rate)!r} Hz, which is not a finite "
            "positive rate, so sample times cannot be computed from it"
        )
    return float(rate)


def _collect_h5py_series_candidates(h5f: h5py.File) -> list[tuple[str, h5py.Group]]:
    """Collect ``(name, series_group)`` pairs from acquisition and processing modules."""
    containers: list[tuple[h5py.Group, bool]] = []
    acq = h5f.get("acquisition")
    if isinstance(acq, h5py.Group):
        containers.append((acq, True))
    proc = h5f.get("processing")
    if isinstance(proc, h5py.Group):
        for mod_name in sorted(proc.keys()):
            mod = proc[mod_name]
            if isinstance(mod, h5py.Group):
                containers.append((mod, False))

    candidates: list[tuple[str, h5py.Group]] = []
    for container, allow_top_alias in containers:
        for k in sorted(container.keys()):
            grp = container[k]
            if not isinstance(grp, h5py.Group):
                continue
            if isinstance(grp.get("data"), h5py.Dataset):
                candidates.append((k, grp))
                continue
            for sub_name, _rel, _ds, _r in _series_members(grp):
                if sub_name is None:
                    continue
                sub_grp = grp.get(sub_name)
                if isinstance(sub_grp, h5py.Group):
                    label = k if (allow_top_alias and "/" not in sub_name) else sub_name
                    candidates.append((label, sub_grp))
    return candidates


def _warn_h5py_channel_unit(
    series_grp: h5py.Group,
    ds: h5py.Dataset,
    acq_name: str,
    channel: int,
    ndt: str | None,
) -> None:
    """Emit unit-mismatch and relative-proxy warnings matching the PyNWB channel reader."""
    stored_unit = ds.attrs.get("unit")
    if stored_unit is None:
        return
    stored_unit = _decode_bytes_replace(stored_unit)
    fixed = _SCHEMA_FIXED_DATA_UNIT.get(ndt)
    if fixed is not None and stored_unit != fixed:
        conv_attr = ds.attrs.get("conversion")
        cc_ds = series_grp.get("channel_conversion")
        factors = (
            "none"
            if not isinstance(cc_ds, h5py.Dataset)
            else np.asarray(cc_ds[:], dtype=np.float64).ravel().tolist()
        )
        warnings.warn(
            f"acquisition_channel: series '{acq_name}' declares neurodata_type {ndt!r}, for which "
            f"the NWB schema fixes the data unit to {fixed!r}, but the file stores unit "
            f"{stored_unit!r} (dtype {ds.dtype}). The returned array has had conversion="
            f"{conv_attr!r} and channel_conversion={factors} (channel {channel}) applied, and is "
            f"being presented as {fixed}, which is wrong if the series does not hold extracellular "
            f"voltage. `series.unit` cannot show you this: pynwb substitutes the schema's fixed "
            f"value on read.",
            RuntimeWarning,
            stacklevel=4,
        )
    if stored_unit == "RELATIVE_PROXY":
        warnings.warn(
            f"acquisition_channel: series '{acq_name}' stores unit 'RELATIVE_PROXY', "
            "which is an uncalibrated relative proxy rather than physical voltage.",
            UserWarning,
            stacklevel=4,
        )


def _try_acquisition_channel_h5py(
    path: Path, name: str | None, channel: int
) -> tuple[np.ndarray, float] | None:
    """Fast direct-h5py single-channel reader; returns ``None`` to fall back to PyNWB."""
    from jnwb.nwb_io import MissingRequiredNWBFieldError

    if not path.exists():
        raise FileNotFoundError(f"NWB file not found: {path}")
    with h5py.File(str(path), "r") as h5f:
        if "session_description" not in h5f:
            raise MissingRequiredNWBFieldError("session_description")
        if isinstance(h5f["session_description"], h5py.Group):
            return None

        candidates = _collect_h5py_series_candidates(h5f)
        matches = candidates if name is None else [(n, g) for n, g in candidates if n == name]
        if len(matches) != 1:
            return None
        acq_name, series_grp = matches[0]

        ds = series_grp.get("data")
        if not isinstance(ds, h5py.Dataset):
            return None
        rate = _series_rate(series_grp)
        if rate is None or not (np.isfinite(rate) and rate > 0) or "timestamps" in series_grp:
            return None

        ndt = _ndt(series_grp)
        if ndt not in _SCHEMA_FIXED_DATA_UNIT and ndt != "TimeSeries":
            return None
        _warn_h5py_channel_unit(series_grp, ds, acq_name, channel, ndt)

        shape = ds.shape
        if len(shape) == 1:
            if channel != 0:
                raise ChannelIndexError(
                    f"Channel index {channel} out of range for 1D series '{acq_name}' with shape {shape}"
                )
            n_ch = 1
            arr = np.asarray(ds[:], dtype=np.float64)
        elif len(shape) == 2:
            elec_ds = series_grp.get("electrodes")
            n_elec = int(elec_ds.shape[0]) if isinstance(elec_ds, h5py.Dataset) and elec_ds.ndim >= 1 else None
            layout, basis = _resolve_layout(shape, n_elec, ndt)
            if layout == AMBIGUOUS_LAYOUT:
                raise AmbiguousLayoutError(
                    f"Cannot tell which axis of series '{acq_name}' holds channels: "
                    f"shape {tuple(shape)} against {n_elec} electrodes, so neither "
                    f"dimension matches or both do. Guessing would return a slice "
                    f"across channels as a channel's time course."
                )
            n_ch = shape[1] if layout == TIME_BY_CHANNEL else shape[0]
            if channel < 0 or channel >= n_ch:
                raise ChannelIndexError(
                    f"Channel index {channel} out of range for series '{acq_name}' "
                    f"with {n_ch} channels (layout {layout}, decided by {basis})"
                )
            raw_slice = ds[:, channel] if layout == TIME_BY_CHANNEL else ds[channel, :]
            arr = np.asarray(raw_slice, dtype=np.float64)
        else:
            raise ValueError(f"Unsupported series data shape {shape} for '{acq_name}' (expected 1D or 2D)")

        conversion = ds.attrs.get("conversion")
        if conversion is not None and not np.isnan(float(conversion)):
            c_val = float(conversion)
            if c_val != 1.0:
                arr = arr * c_val
        cc_ds = series_grp.get("channel_conversion")
        if isinstance(cc_ds, h5py.Dataset):
            if cc_ds.size != n_ch:
                raise ValueError(
                    f"Series '{acq_name}' stores {cc_ds.size} channel_conversion factors "
                    f"for {n_ch} channels; the physical value of channel {channel} "
                    f"cannot be computed"
                )
            factor = float(cc_ds[channel])
            if factor != 1.0:
                arr = arr * factor
        off_ds = series_grp.get("offset")
        off_val = off_ds[()] if isinstance(off_ds, h5py.Dataset) else ds.attrs.get("offset")
        if off_val is not None and not np.isnan(float(off_val)):
            o_val = float(off_val)
            if o_val != 0.0:
                arr = arr + o_val

        st_ds = series_grp.get("starting_time")
        if isinstance(st_ds, h5py.Dataset):
            start = float(st_ds[()])
            if not np.isnan(start) and start != 0.0:
                warnings.warn(
                    f"acquisition_channel: series '{acq_name}' has starting_time={start!r} s, so "
                    f"sample 0 of the returned array is at {start!r} s in session time. Event "
                    f"times from the file's interval tables are session times: subtract "
                    f"{start!r} s from them before epoch_continuous, or every epoch is misaligned "
                    f"by {start!r} s.",
                    UserWarning,
                    stacklevel=3,
                )
        return arr, float(rate)


def acquisition_channel(
    path_or_nwb: NWBInput,
    name: str | None = None,
    channel: int = 0,
) -> tuple[np.ndarray, float]:
    r"""Return one continuous acquisition channel and its sampling rate in Hz.

    Resolves direct :class:`~pynwb.ecephys.ElectricalSeries` objects and containers that hold
    series, from both ``/acquisition`` and processing modules: ``LFP`` and ``FilteredEphys``
    (e.g. ``processing/ecephys/LFP``), and behavior containers (``EyeTracking``,
    ``PupilTracking``, ``BehavioralTimeSeries``, ``Position``, ``CompassDirection``), which
    unwrap to the series they hold the same way. A container whose series carry only
    timestamps has no sampling rate, so it is refused by name with
    :class:`AcquisitionNotFoundError`. A rate that is not finite and positive (inf, nan, zero,
    negative) is refused the same way, and the message gives the rate.

    Parameters
    ----------
    path_or_nwb:
        Path to an NWB file or an in-memory :class:`~pynwb.NWBFile`.
    name:
        Name of the continuous series or container. When omitted, resolves the
        sole available series if unique.
    channel:
        Zero-based channel index, in the series' own channel axis. That axis is read
        from the series' electrode region, so ``channel=k`` is the same channel whether
        the array is stored time-by-channel or channel-by-time.
        Raises :class:`ChannelIndexError` if channel is out of range, and
        :class:`AmbiguousLayoutError` when the electrode count matches neither dimension
        of a 2-D array or matches both. For 1D series, channel must be 0.

    Returns
    -------
    data:
        1D ``float64`` array of physically scaled samples according to the NWB
        specification (:math:`x_{\mathrm{physical}} = \mathrm{conversion} \cdot c_k \cdot x_{\mathrm{stored}} + \mathrm{offset}`,
        where :math:`c_k` is the series' ``channel_conversion`` entry for the channel, 1 when absent).
        A ``channel_conversion`` whose length is not the channel count raises ``ValueError``.
        Units match the series ``unit`` attribute (typically ``"volts"`` for
        :class:`~pynwb.ecephys.ElectricalSeries`).
    rate_hz:
        Sampling rate in Hz.

    Warns
    -----
    UserWarning
        When the series' ``starting_time`` is not 0. Sample 0 is at ``starting_time`` in
        session time, so subtract it from session-time event onsets before
        :func:`epoch_continuous`. :func:`inspect` reports it per series as ``starting_time``.
        Also emitted when the series' stored ``unit`` is ``"RELATIVE_PROXY"``, indicating
        an uncalibrated relative proxy rather than physical voltage.

    Raises
    ------
    FileNotFoundError
        `path_or_nwb` is a path that does not exist.
    MissingRequiredNWBFieldError
        The file lacks a required field (such as `session_description`).
    AcquisitionNotFoundError
        The series has no readable data array, stores timestamps instead of a rate, or has a
        rate that is not finite and positive.
    AmbiguousAcquisitionError
        The series or container name is ambiguous across acquisitions, processing modules, or
        container members.
    ChannelIndexError
        ``channel`` is out of range, or not 0 for a 1D series.
    AmbiguousLayoutError
        The electrode count matches neither dimension of a 2D array, or both.
    ValueError
        The data array is neither 1D nor 2D.
    """

    def _read(nwb: NWBFile) -> tuple[np.ndarray, float]:
        acq_name = resolve_acquisition(nwb, name)
        container = _resolve_series_container(nwb, acq_name)
        series = _electrical_series_from_acquisition(container, acq_name)
        if not hasattr(series, "data") or series.data is None:
            raise AcquisitionNotFoundError(
                f"Series '{acq_name}' has no readable data array"
            )

        # Warned before the array is read and scaled, so the caller sees the contradiction
        # even if reading the slice then fails for an unrelated reason.
        _warn_if_declared_unit_contradicts_storage(series, acq_name, channel)
        if _series_object_unit(series) == "RELATIVE_PROXY":
            warnings.warn(
                f"acquisition_channel: series '{acq_name}' stores unit 'RELATIVE_PROXY', "
                "which is an uncalibrated relative proxy rather than physical voltage.",
                UserWarning,
                stacklevel=4,
            )

        data, n = _read_channel_slice(series, acq_name, channel)
        data = _to_physical(series, data, channel, n, acq_name)
        rate = _require_valid_rate(series, acq_name)
        start = _starting_time_s(series)
        if start is not None and start != 0.0:
            warnings.warn(
                f"acquisition_channel: series '{acq_name}' has starting_time={start!r} s, so "
                f"sample 0 of the returned array is at {start!r} s in session time. Event "
                f"times from the file's interval tables are session times: subtract "
                f"{start!r} s from them before epoch_continuous, or every epoch is misaligned "
                f"by {start!r} s.",
                UserWarning,
                # Frames between the warning and the caller: `_read`, `_with_nwb`,
                # `acquisition_channel`.
                stacklevel=4,
            )
        return data, rate

    if isinstance(path_or_nwb, (str, Path)):
        fast = _try_acquisition_channel_h5py(Path(path_or_nwb), name, channel)
        if fast is not None:
            return fast
    return _with_nwb(path_or_nwb, _read)


def _read_h5_scalar_str(ds: Any) -> str:
    if not isinstance(ds, h5py.Dataset):
        return ""
    raw = ds[()]
    if isinstance(raw, (bytes, np.bytes_)):
        return raw.decode("utf-8", errors="replace")
    if raw is None:
        return ""
    return str(raw)


def _session_from_h5py(handle: h5py.File) -> dict[str, Any]:
    from datetime import datetime

    start_raw = _read_h5_scalar_str(handle.get("session_start_time"))
    start_iso = datetime.fromisoformat(start_raw).isoformat() if start_raw else ""
    return {
        "identifier": _read_h5_scalar_str(handle.get("identifier")),
        "session_description": _read_h5_scalar_str(handle.get("session_description")),
        "session_start_time": start_iso,
    }


def _session_from_pynwb(nwb: NWBFile) -> dict[str, Any]:
    return {
        "identifier": str(nwb.identifier) if nwb.identifier else "",
        "session_description": str(nwb.session_description) if nwb.session_description else "",
        "session_start_time": (
            nwb.session_start_time.isoformat() if nwb.session_start_time else ""
        ),
    }


def _continuous_entry_pynwb(obj: Any, name: str, path: str) -> dict[str, Any]:
    """The `CONTINUOUS_KEYS` entry for one container, from the object model.

    Same keys, same meanings and the same refusal as `_continuous_entry_h5py`, so the
    two call forms of `inspect` do not describe the same file with two vocabularies.
    """
    ndt = getattr(obj, "neurodata_type", type(obj).__name__)
    # Every container that holds series unwraps by `_object_members`, as the file walk does.
    members = _object_members(obj)
    entry: dict[str, Any] = {
        "name": name,
        "path": path,
        "neurodata_type": ndt,
        "packaging": _packaging_label(ndt, any(m[0] is not None for m in members)),
        "series": None,
        "data_path": None,
        "data_shape": None,
        "data_dtype": None,
        "layout": None,
        "rate_hz": None,
        "starting_time": None,
        "unit": None,
        "conversion": None,
        "offset": None,
    }
    if not members:
        return entry
    if members[0][0] is None:
        series = obj
        relpath = "data"
    else:
        entry["series"] = [sname for sname, _ in members]
        if len(members) != 1:
            return entry
        series_name, series = members[0]
        relpath = f"{series_name}/data"

    data = getattr(series, "data", None)
    if data is None:
        return entry
    shape = getattr(data, "shape", None)
    if shape is None:
        shape = np.shape(data)
    dtype = getattr(data, "dtype", None)
    if dtype is None:
        dtype = np.asarray(data).dtype
    entry["data_path"] = f"{path}/{relpath}"
    entry["data_shape"] = list(shape)
    entry["data_dtype"] = str(dtype)
    if len(shape) == 2:
        entry["layout"] = _resolve_layout(
            shape, _pynwb_channel_count(series), getattr(series, "neurodata_type", None))[0]
    rate = getattr(series, "rate", None)
    if rate is not None and not (isinstance(rate, float) and np.isnan(rate)):
        entry["rate_hz"] = float(rate)
    entry["starting_time"] = _starting_time_s(series)
    entry["unit"] = _series_object_unit(series)
    entry["conversion"] = _scalar_float(getattr(series, "conversion", None))
    entry["offset"] = _scalar_float(getattr(series, "offset", None))
    return entry


def _table_columns_pynwb(table: Any, with_shape: bool, with_samples: bool) -> list[dict[str, Any]]:
    """Columns of a `DynamicTable`, including its `id` column, sorted by name.

    Reads ``table.id`` and ``table.columns`` directly without calling ``to_dataframe()``.
    ``id`` stores no description, so its ``description`` is ``None``, as in the file form.
    """
    raw_cols: dict[str, tuple[Any, str | None]] = {}
    if getattr(table, "id", None) is not None:
        raw_cols["id"] = (table.id.data, None)
    for col in table.columns:
        raw_cols[str(col.name)] = (col.data, getattr(col, "description", None))

    out: list[dict[str, Any]] = []
    for col_name in sorted(raw_cols):
        data, desc = raw_cols[col_name]
        dtype = getattr(data, "dtype", None)
        shape = getattr(data, "shape", None)
        if dtype is None or shape is None:
            arr = np.asarray(data)
            dtype = arr.dtype
            shape = arr.shape
            sample_source: Any = arr
        else:
            sample_source = data
        entry: dict[str, Any] = {"name": col_name, "dtype": str(dtype)}
        if with_shape:
            entry["shape"] = list(shape)
        if with_samples:
            entry["sample_values"] = _sample_values(sample_source)
        entry["description"] = desc
        out.append(entry)
    return out


def _inspect_object(nwb: NWBFile) -> dict[str, Any]:
    """`inspect` for an NWB object with no file behind it.

    Produces the schema `_inspect_file` produces. The values it cannot know are the ones
    that exist only on disk -- a dtype chosen at write time, for instance -- and those
    come from the in-memory arrays instead.
    """
    from jnwb.nwb_events import (  # top-level import would be circular
        _interval_tables,
        _processing_names,
        _processing_table,
    )

    tables = _interval_tables(nwb)

    interval_tables: list[dict[str, Any]] = []
    for name in sorted(tables):
        table = tables[name]
        interval_tables.append({
            "name": name,
            "path": f"/intervals/{name}",
            "n_rows": len(table),
            "columns": _table_columns_pynwb(table, with_shape=True, with_samples=True),
        })
    for pname in _processing_names(nwb):
        _, mod_name, cname = pname.split("/")
        obj = _processing_table(nwb, pname)
        interval_tables.append({
            "name": cname,
            "path": f"/{pname}",
            "n_rows": len(obj),
            "columns": _table_columns_pynwb(obj, with_shape=True, with_samples=True),
            "module": mod_name,
        })

    acquisitions = [
        _continuous_entry_pynwb(obj, name, f"/acquisition/{name}")
        for name, obj in sorted((nwb.acquisition or {}).items())
    ]

    processing_continuous: list[dict[str, Any]] = []
    for mod_name, mod in sorted((nwb.processing or {}).items()):
        for cname, obj in sorted(getattr(mod, "data_interfaces", {}).items()):
            entry = _continuous_entry_pynwb(
                obj, cname, f"/processing/{mod_name}/{cname}")
            if entry["data_path"] is None and entry["series"] is None:
                continue          # not a continuous series at all
            entry["module"] = mod_name
            processing_continuous.append(entry)

    if nwb.electrodes is not None:
        electrodes = {
            "n_rows": len(nwb.electrodes),
            "columns": _table_columns_pynwb(
                nwb.electrodes, with_shape=False, with_samples=False),
        }
    else:
        electrodes = {"n_rows": 0, "columns": []}

    if nwb.units is not None:
        units = {
            "n_rows": len(nwb.units),
            "columns": _table_columns_pynwb(
                nwb.units, with_shape=False, with_samples=False),
            "has_spike_times": "spike_times" in nwb.units.colnames,
        }
    else:
        units = {"n_rows": 0, "columns": [], "has_spike_times": False}

    return {
        "session": _session_from_pynwb(nwb),
        "acquisitions": acquisitions,
        "processing_continuous": processing_continuous,
        "electrodes": electrodes,
        "units": units,
        "interval_tables": interval_tables,
        "time_unit": "seconds",
    }


def _inspect_file(path: Path, nwb: NWBFile | None = None) -> dict[str, Any]:
    """`inspect` for a file on disk. `nwb`, when given, is an already-read handle on the
    same file, used for the session block so the file is not opened with pynwb twice."""
    with h5py.File(path, "r") as handle:
        session = _session_from_pynwb(nwb) if nwb is not None else _session_from_h5py(handle)
        acquisitions = (
            _inspect_acquisitions_h5py(handle["acquisition"])
            if "acquisition" in handle
            else []
        )
        processing_continuous = (
            _inspect_processing_continuous_h5py(handle)
            if "processing" in handle
            else []
        )
        electrodes = (
            _inspect_electrodes_h5py(handle["general/extracellular_ephys/electrodes"])
            if handle.get("general/extracellular_ephys/electrodes") is not None
            else {"n_rows": 0, "columns": []}
        )
        units = (
            _inspect_units_h5py(handle["units"])
            if "units" in handle
            else {"n_rows": 0, "columns": [], "has_spike_times": False}
        )
        interval_tables = (
            _inspect_intervals_h5py(handle["intervals"]) if "intervals" in handle else []
        ) + _inspect_processing_intervals_h5py(handle)

    return {
        "session": session,
        "acquisitions": acquisitions,
        "processing_continuous": processing_continuous,
        "electrodes": electrodes,
        "units": units,
        "interval_tables": interval_tables,
        "time_unit": "seconds",
    }


def inspect(path_or_nwb: NWBInput) -> dict[str, Any]:
    """Return structured metadata about an NWB file or in-memory NWB object.

    Discovery only: lists acquisitions, electrodes, units, and **all** interval
    tables with columns and sample values. Does not select a default event table.
    Each column record carries the column's stored NWB ``description``: ``""`` when stored
    empty, ``None`` when the column stores none, as an ``id`` column does.

    Both call forms answer with one schema. They used to be two independent
    walks, so ``inspect(path)`` and ``inspect(nwb)`` reported different keys, different
    column lists and different dtypes for the same file. An `NWBFile` that was read from
    a file is now described by that file, which is what makes passing an open handle --
    the documented way to avoid reopening -- give the same answer as passing the path.
    An `NWBFile` with no file behind it is described from its arrays, in the same schema.

    Raises:
        FileNotFoundError: If ``path_or_nwb`` is a path and no file exists there.
    """
    if isinstance(path_or_nwb, NWBFile):
        source = getattr(path_or_nwb, "container_source", None)
        if source:
            source_path = Path(str(source))
            if source_path.exists():
                return _inspect_file(source_path, nwb=path_or_nwb)
        return _inspect_object(path_or_nwb)

    path = Path(path_or_nwb)
    if not path.exists():
        raise FileNotFoundError(f"NWB file not found: {path}")
    return _inspect_file(path)
