"""Array-to-NWB conversion for extracellular electrophysiology and iEEG."""

from __future__ import annotations

import datetime
import math
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from jnwb.nwb_write import AmbiguousMappingError, MutationReport, UndeclaredUnitError, write_nwb
from jnwb.ontology import Lineage, Provenance

_UNIT_SCALE: dict[str, float] = {
    "V": 1.0,
    "volts": 1.0,
    "mV": 1e-3,
    "millivolts": 1e-3,
    "uV": 1e-6,
    "microvolts": 1e-6,
}

_VALID_LAYOUTS = ("auto", None, "time_by_channel", "channel_by_time")
_VALID_CONTAINERS = ("acquisition", "ecephys", "processing/ecephys", "lfp")


def _check_dst_format(dst: str | Path) -> Path:
    dst_path = Path(dst)
    lower_name = dst_path.name.lower()
    if lower_name.endswith(".nii") or lower_name.endswith(".nii.gz"):
        raise NotImplementedError(
            "4D fMRI / NIfTI output is not supported by jnwb; use BIDS for fMRI data."
        )
    return dst_path


def _resolve_unit_scale(unit: Any) -> float:
    if not isinstance(unit, str) or not unit.strip():
        raise UndeclaredUnitError(
            "unit is required and must be one of V, mV, uV, volts, millivolts, microvolts"
        )
    scale = _UNIT_SCALE.get(unit)
    if scale is None:
        raise UndeclaredUnitError(
            f"unsupported unit {unit!r}; expected one of {sorted(_UNIT_SCALE)}"
        )
    return scale


def _validate_finite_float(value: Any, name: str, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, np.number)):
        raise ValueError(f"{name} must be a finite float, got {type(value).__name__}")
    val = float(value)
    if not math.isfinite(val):
        raise ValueError(f"{name} must be finite, got {val!r}")
    if positive and val <= 0.0:
        raise ValueError(f"{name} must be positive, got {val!r}")
    return val


def _validate_nonempty_str(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _validate_session_start_time(value: Any) -> datetime.datetime:
    if not isinstance(value, datetime.datetime):
        raise ValueError(
            f"session_start_time must be a timezone-aware datetime.datetime, got {type(value).__name__}"
        )
    if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
        raise ValueError("session_start_time must be timezone-aware")
    return value


def _is_nonempty_text(value: Any) -> bool:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return False
    return isinstance(value, str) and bool(value.strip())


def _normalize_channels(channels: Any) -> list[dict[str, Any]]:
    if isinstance(channels, pd.DataFrame):
        records = channels.to_dict(orient="records")
    elif isinstance(channels, (str, bytes)) or not isinstance(channels, Sequence):
        raise ValueError("channels must be a non-empty sequence of mappings or a DataFrame")
    else:
        records = []
        for idx, item in enumerate(channels):
            if not isinstance(item, Mapping):
                raise ValueError(f"channel {idx} must be a mapping with 'name' and 'location'")
            records.append(dict(item))
    if not records:
        raise ValueError("channels must not be empty")
    for idx, rec in enumerate(records):
        if not _is_nonempty_text(rec.get("name")):
            raise ValueError(f"channel {idx} is missing a non-empty 'name'")
        if not _is_nonempty_text(rec.get("location")):
            raise ValueError(f"channel {idx} is missing a non-empty 'location'")
    return records


def _orient_data(data: Any, n_channels: int, layout: str | None) -> np.ndarray:
    if layout not in _VALID_LAYOUTS:
        raise ValueError(f"layout must be one of {_VALID_LAYOUTS}, got {layout!r}")
    arr = np.asarray(data)
    if arr.ndim != 2 or arr.shape[0] == 0 or arr.shape[1] == 0:
        raise ValueError(f"data must be a non-empty 2-D array, got shape {arr.shape}")
    if arr.dtype.kind not in ("f", "i", "u"):
        raise ValueError(f"data must have a numeric dtype, got {arr.dtype}")
    if not np.all(np.isfinite(arr)):
        raise ValueError("data must contain only finite values")
    if layout in ("auto", None):
        if arr.shape[0] == arr.shape[1]:
            raise AmbiguousMappingError(
                f"data is square {arr.shape} and layout={layout!r}; "
                "pass layout='time_by_channel' or 'channel_by_time'"
            )
        if arr.shape[1] == n_channels:
            return arr
        if arr.shape[0] == n_channels:
            return arr.T
        raise ValueError(f"data shape {arr.shape} does not match {n_channels} channels")
    if layout == "time_by_channel":
        if arr.shape[1] != n_channels:
            raise ValueError(
                f"data shape {arr.shape} does not match {n_channels} channels for time_by_channel"
            )
        return arr
    if arr.shape[0] != n_channels:
        raise ValueError(
            f"data shape {arr.shape} does not match {n_channels} channels for channel_by_time"
        )
    return arr.T


def _populate_electrodes(nwbfile: Any, channels: list[dict[str, Any]]) -> Any:
    device = nwbfile.create_device(name="recording_device")
    groups: dict[str, Any] = {}
    nwbfile.add_electrode_column(name="channel_name", description="Channel label")
    has_ch_type = any(rec.get("ch_type") is not None for rec in channels)
    has_bad = any("bad" in rec and rec.get("bad") is not None for rec in channels)
    has_coord_frame = any(_is_nonempty_text(rec.get("coord_frame")) for rec in channels)
    has_coord_units = any(_is_nonempty_text(rec.get("coord_units")) for rec in channels)
    if has_ch_type:
        nwbfile.add_electrode_column(name="ch_type", description="Channel type")
    if has_bad:
        nwbfile.add_electrode_column(name="bad", description="Bad channel flag")
    if has_coord_frame:
        nwbfile.add_electrode_column(name="coord_frame", description="Coordinate frame")
    if has_coord_units:
        nwbfile.add_electrode_column(name="coord_units", description="Coordinate units")
    for rec in channels:
        grp_name = rec.get("group_name")
        if not _is_nonempty_text(grp_name):
            grp_name = "probe"
        if grp_name not in groups:
            groups[grp_name] = nwbfile.create_electrode_group(
                name=grp_name,
                description=f"Electrode group {grp_name}",
                location=str(rec["location"]),
                device=device,
            )
        kwargs: dict[str, Any] = {
            "location": str(rec["location"]),
            "group": groups[grp_name],
            "channel_name": str(rec["name"]),
        }
        if has_ch_type:
            kwargs["ch_type"] = "" if rec.get("ch_type") is None else str(rec["ch_type"])
        if has_bad:
            kwargs["bad"] = bool(rec.get("bad", False))
        if has_coord_frame:
            kwargs["coord_frame"] = "" if rec.get("coord_frame") is None else str(rec["coord_frame"])
        if has_coord_units:
            kwargs["coord_units"] = "" if rec.get("coord_units") is None else str(rec["coord_units"])
        for coord in ("x", "y", "z", "imp"):
            if coord in rec and rec[coord] is not None:
                kwargs[coord] = float(rec[coord])
        if _is_nonempty_text(rec.get("filtering")):
            kwargs["filtering"] = str(rec["filtering"])
        nwbfile.add_electrode(**kwargs)
    return nwbfile.create_electrode_table_region(
        region=list(range(len(channels))),
        description="all recorded channels",
    )


def _attach_series(nwbfile: Any, series: Any, container: str) -> None:
    if container == "acquisition":
        nwbfile.add_acquisition(series)
        return
    from pynwb.ecephys import LFP

    mod = nwbfile.processing.get("ecephys")
    if mod is None:
        mod = nwbfile.create_processing_module(
            name="ecephys",
            description="Extracellular electrophysiology",
        )
    if container in ("ecephys", "processing/ecephys"):
        mod.add(series)
        return
    mod.add(LFP(electrical_series=series))


def _normalize_events(events: Any) -> list[dict[str, Any]]:
    if isinstance(events, pd.DataFrame):
        rows = events.to_dict(orient="records")
    elif isinstance(events, (str, bytes)) or not isinstance(events, Sequence):
        raise ValueError("events must be a DataFrame or sequence of mappings")
    else:
        rows = []
        for idx, item in enumerate(events):
            if not isinstance(item, Mapping):
                raise ValueError(f"event row {idx} must be a mapping")
            rows.append(dict(item))
    return rows


def _attach_events(nwbfile: Any, events: Any, events_table: str) -> None:
    from pynwb.epoch import TimeIntervals

    rows = _normalize_events(events)
    if not rows:
        return
    extra_cols: list[str] = []
    for row in rows:
        for key in row:
            if key not in ("start_time", "stop_time") and key not in extra_cols:
                extra_cols.append(key)
    if events_table == "trials":
        for col in extra_cols:
            nwbfile.add_trial_column(name=col, description=col)
        for row in rows:
            start = _validate_finite_float(row.get("start_time"), "event start_time")
            stop_raw = row.get("stop_time", start)
            stop = _validate_finite_float(
                start if stop_raw is None else stop_raw, "event stop_time"
            )
            extra = {col: row.get(col) for col in extra_cols}
            nwbfile.add_trial(start_time=start, stop_time=stop, **extra)
        return
    table = TimeIntervals(name=events_table, description=f"Event intervals: {events_table}")
    for col in extra_cols:
        table.add_column(name=col, description=col)
    for row in rows:
        start = _validate_finite_float(row.get("start_time"), "event start_time")
        stop_raw = row.get("stop_time", start)
        stop = _validate_finite_float(
            start if stop_raw is None else stop_raw, "event stop_time"
        )
        extra = {col: row.get(col) for col in extra_cols}
        table.add_row(start_time=start, stop_time=stop, **extra)
    nwbfile.add_time_intervals(table)


def _write_nwb_from_series(
    series_data: Any,
    *,
    fs_hz: float,
    channels: list[dict[str, Any]],
    session_description: str,
    identifier: str,
    session_start_time: datetime.datetime,
    dst: Path,
    series_name: str = "raw",
    container: str = "acquisition",
    starting_time_s: float = 0.0,
    events: Any = None,
    events_table: str = "trials",
    extra_intervals: Mapping[str, Any] | None = None,
    invalid_times: Sequence[Mapping[str, Any]] | None = None,
    notes: str | None = None,
    series_description: str | None = None,
    overwrite: bool = False,
    verify: bool = True,
    provenance_extra: Mapping[str, Any] | None = None,
    source_type: str | None = None,
) -> MutationReport:
    """Build an ``NWBFile`` from an already-oriented Volt array or chunked ``H5DataIO`` and write it."""
    from pynwb import NWBFile
    from pynwb.ecephys import ElectricalSeries

    nwb_kwargs: dict[str, Any] = {
        "session_description": session_description,
        "identifier": identifier,
        "session_start_time": session_start_time,
    }
    if notes is not None:
        nwb_kwargs["notes"] = str(notes)
    nwbfile = NWBFile(**nwb_kwargs)
    region = _populate_electrodes(nwbfile, channels)
    es_kwargs: dict[str, Any] = {
        "name": series_name,
        "data": series_data,
        "electrodes": region,
        "rate": fs_hz,
        "starting_time": starting_time_s,
        "conversion": 1.0,
    }
    if series_description:
        es_kwargs["description"] = series_description
    es = ElectricalSeries(**es_kwargs)
    _attach_series(nwbfile, es, container)
    if events is not None:
        _validate_nonempty_str(events_table, "events_table")
        _attach_events(nwbfile, events, events_table)
    if extra_intervals:
        for tbl_name, tbl_rows in extra_intervals.items():
            if tbl_rows:
                _validate_nonempty_str(tbl_name, "extra_intervals key")
                _attach_events(nwbfile, tbl_rows, tbl_name)
    if invalid_times:
        for row in invalid_times:
            t0 = _validate_finite_float(row.get("start_time"), "invalid_times start_time")
            t1 = _validate_finite_float(row.get("stop_time", t0), "invalid_times stop_time")
            if t1 < t0:
                raise ValueError(f"invalid_times stop_time ({t1}) < start_time ({t0})")
            nwbfile.add_invalid_time_interval(start_time=t0, stop_time=t1)
    report = write_nwb(nwbfile, dst=dst, overwrite=overwrite, verify=verify)
    if provenance_extra is not None or source_type is not None:
        prov = report.provenance
        if provenance_extra is not None and prov is not None:
            merged_params = dict(prov.parameters)
            merged_params.update(provenance_extra)
            prov = Provenance(
                software_version=prov.software_version,
                backend=prov.backend,
                parameters=merged_params,
                environment=dict(prov.environment),
            )
        lin = report.lineage
        if source_type is not None and lin is not None:
            lin = Lineage(source_type=source_type, source_id=lin.source_id, operation=lin.operation)
        report = replace(report, provenance=prov, lineage=lin)
    return report


def from_arrays(
    data: Any,
    *,
    fs_hz: float,
    unit: str,
    channels: Any,
    session_description: str,
    identifier: str,
    session_start_time: datetime.datetime,
    dst: str | Path,
    layout: str | None = "auto",
    series_name: str = "raw",
    container: str = "acquisition",
    starting_time_s: float = 0.0,
    events: Any = None,
    events_table: str = "trials",
    overwrite: bool = False,
    verify: bool = True,
) -> MutationReport:
    """Convert a 2-D electrophysiology array and metadata into an NWB file.

    Values are converted from ``unit`` to volts and stored in an ``ElectricalSeries``
    with ``unit="volts"``. The file is validated and persisted solely through
    :func:`jnwb.write_nwb`.

    Parameters
    ----------
    data : array_like
        2-D finite numeric array of voltage samples.
    fs_hz : float
        Positive finite sampling rate in Hz.
    unit : str
        Voltage unit of ``data``: ``"V"``, ``"mV"``, ``"uV"``, ``"volts"``,
        ``"millivolts"``, or ``"microvolts"``.
    channels : DataFrame or Sequence[Mapping]
        Non-empty channel table; every record must provide non-empty ``name`` and
        ``location``.
    session_description : str
        Non-empty NWB session description.
    identifier : str
        Non-empty NWB session identifier.
    session_start_time : datetime.datetime
        Timezone-aware session start timestamp.
    dst : str or Path
        Destination ``.nwb`` path. ``.nii`` / ``.nii.gz`` paths are declined.
    layout : {"auto", "time_by_channel", "channel_by_time"} or None, default "auto"
        Axis order of ``data``. Square arrays with ``"auto"`` or ``None`` raise
        :class:`AmbiguousMappingError`.
    series_name : str, default "raw"
        Name of the created ``ElectricalSeries``.
    container : {"acquisition", "ecephys", "processing/ecephys", "lfp"}, default "acquisition"
        Target NWB container for the series.
    starting_time_s : float, default 0.0
        Series start time in seconds.
    events : DataFrame or Sequence[Mapping], optional
        Optional event rows with ``start_time`` (and optional ``stop_time``, ``codes``).
    events_table : str, default "trials"
        Name of the ``TimeIntervals`` table when ``events`` is provided.
    overwrite : bool, default False
        Allow overwriting an existing ``dst``.
    verify : bool, default True
        Run :func:`jnwb.verify_nwb` after writing.

    Returns
    -------
    MutationReport
        Report returned by :func:`jnwb.write_nwb` (``category="write or create"``).

    Raises
    ------
    NotImplementedError
        ``dst`` ends with ``.nii`` or ``.nii.gz`` (use BIDS for 4D fMRI).
    UndeclaredUnitError
        ``unit`` is missing, empty, or not a supported voltage unit.
    AmbiguousMappingError
        ``layout`` is ``"auto"`` or ``None`` and ``data`` is square.
    ValueError
        ``fs_hz``, ``starting_time_s``, ``data``, ``channels``, ``layout``,
        ``container``, ``session_description``, ``identifier``,
        ``session_start_time``, or ``events`` fails validation.
    FileExistsError
        ``dst`` exists and ``overwrite`` is False.
    NWBMutationError
        The constructed ``NWBFile`` fails schema validation.
    NWBVerificationError
        ``verify`` is True and a post-write check fails.
    """
    dst_path = _check_dst_format(dst)
    scale = _resolve_unit_scale(unit)
    rate = _validate_finite_float(fs_hz, "fs_hz", positive=True)
    t0 = _validate_finite_float(starting_time_s, "starting_time_s")
    desc = _validate_nonempty_str(session_description, "session_description")
    ident = _validate_nonempty_str(identifier, "identifier")
    s_name = _validate_nonempty_str(series_name, "series_name")
    start_dt = _validate_session_start_time(session_start_time)
    if container not in _VALID_CONTAINERS:
        raise ValueError(f"container must be one of {_VALID_CONTAINERS}, got {container!r}")
    ch_records = _normalize_channels(channels)
    oriented = _orient_data(data, len(ch_records), layout)
    volts = np.asarray(oriented, dtype=np.float64) * scale
    return _write_nwb_from_series(
        volts,
        fs_hz=rate,
        channels=ch_records,
        session_description=desc,
        identifier=ident,
        session_start_time=start_dt,
        dst=dst_path,
        series_name=s_name,
        container=container,
        starting_time_s=t0,
        events=events,
        events_table=events_table,
        overwrite=overwrite,
        verify=verify,
    )
