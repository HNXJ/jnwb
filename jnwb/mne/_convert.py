"""Bidirectional NWB <-> MNE-Python conversion (``from_nwb`` and ``to_nwb``)."""

from __future__ import annotations

import datetime
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import h5py
import numpy as np
import pandas as pd

from jnwb.devour._mne_impl import _import_mne, _resolve_picks_mne, _to_nwb_impl
from jnwb.nwb_events import _interval_tables, _processing_table, events as jnwb_events, resolve_interval_table
from jnwb.nwb_inspect import (
    AMBIGUOUS_LAYOUT,
    AmbiguousLayoutError,
    CHANNEL_BY_TIME,
    TIME_BY_CHANNEL,
    _electrical_series_from_acquisition,
    _pynwb_channel_count,
    _require_valid_rate,
    _resolve_layout,
    _resolve_series_container,
    _series_object_unit,
    _starting_time_s,
    resolve_acquisition,
)
from jnwb.nwb_io import nwb_read_io
from jnwb.nwb_write import MutationReport, UndeclaredUnitError

_SUPPORTED_NWB_UNITS = frozenset({"volts", "v", "volt"})
_COORD_UNIT_TO_METERS: dict[str, float] = {
    "m": 1.0,
    "meter": 1.0,
    "meters": 1.0,
    "mm": 1e-3,
    "millimeter": 1e-3,
    "millimeters": 1e-3,
    "um": 1e-6,
    "µm": 1e-6,
    "micrometer": 1e-6,
    "micrometers": 1e-6,
}
_MNE_COORD_FRAMES: dict[str, str] = {
    "head": "head",
    "fiffv_coord_head": "head",
    "4": "head",
    "mri": "mri",
    "fiffv_coord_mri": "mri",
    "5": "mri",
    "mni_tal": "mni_tal",
    "ras": "ras",
    "fs_tal": "fs_tal",
    "ctf_head": "ctf_head",
    "ctf_meg": "ctf_meg",
    "meg": "meg",
    "fiffv_coord_device": "meg",
    "1": "meg",
}


def to_nwb(
    obj: Any,
    *,
    dst: str | Path,
    session_description: str,
    identifier: str,
    session_start_time: datetime.datetime | None = None,
    channels: Any = None,
    picks: Any = None,
    series_name: str = "raw",
    container: str = "acquisition",
    events: Any = None,
    event_id: Mapping[str, int] | None = None,
    events_table: str = "trials",
    overwrite: bool = False,
    verify: bool = True,
    allow_unapplied_projs: bool = False,
    chunk_samples: int = 16384,
) -> MutationReport:
    """Convert an MNE ``BaseRaw``, ``BaseEpochs``, or ``Evoked`` object into an NWB file."""
    return _to_nwb_impl(
        obj,
        dst=dst,
        session_description=session_description,
        identifier=identifier,
        session_start_time=session_start_time,
        channels=channels,
        picks=picks,
        series_name=series_name,
        container=container,
        events=events,
        event_id=event_id,
        events_table=events_table,
        overwrite=overwrite,
        verify=verify,
        allow_unapplied_projs=allow_unapplied_projs,
        chunk_samples=chunk_samples,
    )


def _scale_block_physical(
    block: np.ndarray,
    conversion: float | None,
    channel_conversion: np.ndarray | None,
    offset: float | None,
) -> np.ndarray:
    out = np.asarray(block, dtype=np.float64)
    if conversion is not None and not np.isnan(conversion) and conversion != 1.0:
        out = out * conversion
    if channel_conversion is not None:
        out = out * channel_conversion[:, None]
    if offset is not None and not np.isnan(offset) and offset != 0.0:
        out = out + offset
    return out


def _make_nwb_backed_raw_cls(mne: Any) -> type:
    class _NWBBackedRaw(mne.io.BaseRaw):
        def __init__(self, info: Any, extra: dict[str, Any], first_samp: int, n_times: int) -> None:
            super().__init__(
                info,
                preload=False,
                first_samps=[first_samp],
                last_samps=[first_samp + n_times - 1],
                filenames=[extra["filename"]],
                raw_extras=[extra],
                verbose=False,
            )

        def _read_segment_file(self, data, idx, fi, start, stop, cals, mult):
            extra = self._raw_extras[fi]
            layout = extra["layout"]
            ds_path = extra["h5_path"]
            s0 = start - extra["first_samp"]
            s1 = stop - extra["first_samp"]
            ch_indices = extra.get("ch_indices")
            ch_conv = extra["channel_conversion"]
            if ch_indices is not None:
                ch_arr = np.asarray(ch_indices, dtype=np.intp)
                if ch_arr.size == 0:
                    block = np.empty((0, s1 - s0), dtype=np.float64)
                else:
                    uniq, inv = np.unique(ch_arr, return_inverse=True)
                    ch_sel = uniq.tolist()
                    if layout == "1d":
                        with h5py.File(extra["filename"], "r") as h5f:
                            raw_chunk = h5f[ds_path][s0:s1]
                        block = np.asarray(raw_chunk, dtype=np.float64).reshape(1, s1 - s0)
                    else:
                        with h5py.File(extra["filename"], "r") as h5f:
                            ds = h5f[ds_path]
                            raw_chunk = ds[s0:s1, ch_sel] if layout == TIME_BY_CHANNEL else ds[ch_sel, s0:s1]
                        block = np.asarray(raw_chunk.T if layout == TIME_BY_CHANNEL else raw_chunk, dtype=np.float64)
                    if ch_conv is not None:
                        ch_conv = ch_conv[uniq]
                    block = _scale_block_physical(block, extra["conversion"], ch_conv, extra["offset"])
                    if inv.size != uniq.size or not np.array_equal(inv, np.arange(uniq.size)):
                        block = block[inv]
            else:
                with h5py.File(extra["filename"], "r") as h5f:
                    ds = h5f[ds_path]
                    if layout == "1d":
                        raw_chunk = ds[s0:s1]
                    else:
                        raw_chunk = ds[s0:s1, :] if layout == TIME_BY_CHANNEL else ds[:, s0:s1]
                if layout == "1d":
                    block = np.asarray(raw_chunk, dtype=np.float64).reshape(1, s1 - s0)
                else:
                    block = np.asarray(raw_chunk.T if layout == TIME_BY_CHANNEL else raw_chunk, dtype=np.float64)
                block = _scale_block_physical(block, extra["conversion"], ch_conv, extra["offset"])
            if mult is not None:
                data[:] = mult @ block
            else:
                data[:] = block[idx] * cals

    return _NWBBackedRaw


def _normalize_coord_frame(raw_frame: Any) -> str:
    if raw_frame is None:
        return "unknown"
    text = str(raw_frame).strip().lower()
    return _MNE_COORD_FRAMES.get(text, "unknown")


def _resolve_coord_scale(df: pd.DataFrame, coord_units: str | None) -> float:
    if coord_units is not None:
        key = str(coord_units).strip().lower()
        if key not in _COORD_UNIT_TO_METERS:
            raise ValueError(
                f"unsupported coord_units {coord_units!r}; expected one of {sorted(_COORD_UNIT_TO_METERS)}"
            )
        return _COORD_UNIT_TO_METERS[key]
    if "coord_units" in df.columns:
        for val in df["coord_units"].tolist():
            if isinstance(val, str) and val.strip():
                key = val.strip().lower()
                if key in _COORD_UNIT_TO_METERS:
                    return _COORD_UNIT_TO_METERS[key]
    return 1.0


def _extract_electrode_metadata(
    nwb: Any, series: Any, n_ch: int, *, coord_units: str | None = None
) -> tuple[list[str], list[str], list[str], np.ndarray, str]:
    region = getattr(series, "electrodes", None)
    ch_names = [f"ch_{i}" for i in range(n_ch)]
    ch_types = ["seeg"] * n_ch
    bads: list[str] = []
    locs = np.full((n_ch, 3), np.nan, dtype=np.float64)
    coord_frame = "unknown"
    if region is None:
        return ch_names, ch_types, bads, locs, coord_frame
    df = region.to_dataframe()
    for name_col in ("channel_name", "label", "name"):
        if name_col in df.columns:
            ch_names = [str(v) for v in df[name_col].tolist()]
            break
    if "ch_type" in df.columns:
        ch_types = [str(v).lower() or "seeg" for v in df["ch_type"].tolist()]
    if "bad" in df.columns:
        bads = [ch_names[i] for i, flag in enumerate(df["bad"].tolist()) if bool(flag)]
    if "coord_frame" in df.columns:
        for val in df["coord_frame"].tolist():
            norm = _normalize_coord_frame(val)
            if norm != "unknown":
                coord_frame = norm
                break
    primary_cols = ("x", "y", "z")
    fallback_cols = ("rel_x", "rel_y", "rel_z")
    cols_to_use: tuple[str, str, str] | None = None
    if any(col in df.columns for col in primary_cols):
        cand = np.column_stack([
            pd.to_numeric(df[c], errors="coerce").to_numpy(dtype=np.float64)
            if c in df.columns
            else np.full(len(df), np.nan, dtype=np.float64)
            for c in primary_cols
        ])
        if np.any(np.isfinite(cand)):
            cols_to_use = primary_cols
    if cols_to_use is None and any(col in df.columns for col in fallback_cols):
        cols_to_use = fallback_cols
    if cols_to_use is not None:
        scale = _resolve_coord_scale(df, coord_units)
        for axis_i, col in enumerate(cols_to_use):
            if col in df.columns:
                vals = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=np.float64)
                locs[:, axis_i] = np.where(np.isfinite(vals), vals * scale, np.nan)
    return ch_names, ch_types, bads, locs, coord_frame


def _attach_montage(raw_obj: Any, mne: Any, locs_by_name: dict[str, np.ndarray], coord_frame: str) -> None:
    ch_pos = {
        name: locs_by_name[name]
        for name in raw_obj.ch_names
        if name in locs_by_name and np.all(np.isfinite(locs_by_name[name]))
    }
    if not ch_pos:
        return
    montage_frame = coord_frame if coord_frame != "unknown" else "head"
    montage = mne.channels.make_dig_montage(ch_pos=ch_pos, coord_frame=montage_frame)
    raw_obj.set_montage(montage, on_missing="ignore", verbose=False)


def _resolve_epoch_events_and_id(
    nwb: Any,
    table: str | None,
    code_column: str | None,
    codes: Sequence[Any] | None,
) -> tuple[Any, dict[str, int] | None]:
    effective_code_col = "codes" if code_column is None else code_column
    ev_tbl = jnwb_events(nwb, table=table, code_column=effective_code_col)
    resolved_name = resolve_interval_table(nwb, table)
    tbl_obj = _processing_table(nwb, resolved_name) or _interval_tables(nwb).get(resolved_name)
    event_labels: list[str] | None = None
    if tbl_obj is not None and "event_label" in getattr(tbl_obj, "colnames", ()):
        raw_labels = tbl_obj["event_label"][:]
        if len(raw_labels) == len(ev_tbl.onsets):
            event_labels = [str(v) for v in raw_labels]
    if codes is not None:
        want = set(codes)
        keep = [i for i, c in enumerate(ev_tbl.codes or ()) if c in want]
        if not keep and event_labels is not None:
            keep = [i for i, lbl in enumerate(event_labels) if lbl in want]
        if not keep:
            raise ValueError(f"codes filter {list(codes)!r} matched no events in table {resolved_name!r}")
        ev_tbl = replace(
            ev_tbl,
            onsets=ev_tbl.onsets[keep],
            codes=tuple(ev_tbl.codes[i] for i in keep) if ev_tbl.codes else (),
            stop_times=ev_tbl.stop_times[keep] if ev_tbl.stop_times is not None else None,
        )
        if event_labels is not None:
            event_labels = [event_labels[i] for i in keep]
    reconstructed_id: dict[str, int] | None = None
    if (
        event_labels is not None
        and ev_tbl.codes
        and all(isinstance(c, (int, np.integer)) and not isinstance(c, bool) for c in ev_tbl.codes)
    ):
        mapping: dict[str, int] = {}
        consistent = True
        for lbl, code in zip(event_labels, ev_tbl.codes):
            if not lbl:
                continue
            code_i = int(code)
            if lbl in mapping and mapping[lbl] != code_i:
                consistent = False
                break
            mapping[lbl] = code_i
        if consistent and mapping:
            reconstructed_id = mapping
    return ev_tbl, reconstructed_id


def _nwb_annotations_to_mne(nwb: Any, mne: Any, starting_time_s: float) -> Any | None:
    intervals = getattr(nwb, "intervals", None) or {}
    ann_tbl = intervals.get("annotations")
    if ann_tbl is None or len(ann_tbl) == 0:
        return None
    df = ann_tbl.to_dataframe()
    onsets = np.asarray(df["start_time"], dtype=np.float64) - starting_time_s
    stops = np.asarray(df["stop_time"], dtype=np.float64) if "stop_time" in df.columns else onsets + starting_time_s
    durations = np.maximum(0.0, stops - np.asarray(df["start_time"], dtype=np.float64))
    descs = [str(v) for v in df["codes"].tolist()] if "codes" in df.columns else ["event"] * len(onsets)
    return mne.Annotations(onset=onsets, duration=durations, description=descs)


def from_nwb(
    path_or_nwb: str | Path | Any,
    *,
    name: str | None = None,
    kind: str = "raw",
    picks: Any = None,
    preload: bool = False,
    table: str | None = None,
    tmin_s: float | None = None,
    tmax_s: float | None = None,
    code_column: str | None = None,
    codes: Sequence[Any] | None = None,
    coord_units: str | None = None,
) -> Any:
    """Load an NWB ``ElectricalSeries`` into an MNE ``BaseRaw``, ``BaseEpochs``, or ``Evoked``."""
    if kind not in ("raw", "epochs", "evoked"):
        raise ValueError(f"kind must be 'raw', 'epochs', or 'evoked', got {kind!r}")
    if kind in ("epochs", "evoked") and (tmin_s is None or tmax_s is None):
        raise ValueError(f"kind={kind!r} requires explicit tmin_s and tmax_s")
    mne = _import_mne()

    def _build(nwb: Any) -> Any:
        acq_name = resolve_acquisition(nwb, name)
        container = _resolve_series_container(nwb, acq_name)
        series = _electrical_series_from_acquisition(container, acq_name)
        unit = (_series_object_unit(series) or "").strip().lower()
        if unit not in _SUPPORTED_NWB_UNITS:
            raise UndeclaredUnitError(
                f"Series '{acq_name}' declares unit {unit!r}, which is not Volts; cannot load as MNE"
            )
        fs_hz = _require_valid_rate(series, acq_name)
        shape = series.data.shape
        n_elec = _pynwb_channel_count(series)
        if len(shape) == 1:
            layout: str = "1d"
            n_times, n_ch = int(shape[0]), 1
        else:
            layout, _ = _resolve_layout(shape, n_elec, getattr(series, "neurodata_type", None))
            if layout == AMBIGUOUS_LAYOUT:
                raise AmbiguousLayoutError(f"Ambiguous data layout {shape} for series '{acq_name}'")
            n_times, n_ch = (int(shape[0]), int(shape[1])) if layout == TIME_BY_CHANNEL else (int(shape[1]), int(shape[0]))
        ch_names, ch_types, bads, locs, coord_frame = _extract_electrode_metadata(
            nwb, series, n_ch, coord_units=coord_units
        )
        info = mne.create_info(ch_names=ch_names, sfreq=fs_hz, ch_types=ch_types)
        info["bads"] = bads
        if getattr(nwb, "session_start_time", None) is not None:
            info.set_meas_date(nwb.session_start_time.astimezone(datetime.timezone.utc))
        with info._unlock():
            for i in range(n_ch):
                if np.all(np.isfinite(locs[i])):
                    info["chs"][i]["loc"][:3] = locs[i]
        t0_s = _starting_time_s(series) or 0.0
        first_samp = int(round(t0_s * fs_hz))
        conv = getattr(series, "conversion", None)
        conv_f = None if conv is None else float(conv)
        cc_raw = getattr(series, "channel_conversion", None)
        cc_arr = None if cc_raw is None else np.asarray(cc_raw[:], dtype=np.float64).ravel()
        off = getattr(series, "offset", None)
        off_f = None if off is None else float(off)

        can_lazy = (not preload) and isinstance(path_or_nwb, (str, Path)) and hasattr(series.data, "name")
        if can_lazy:
            ch_indices = None
            if picks is not None:
                ch_indices = _resolve_picks_mne(
                    type("_InfoCarrier", (), {"ch_names": ch_names, "info": info})(),
                    picks,
                    exclude_bads=False,
                    mne=mne,
                )
                info = mne.pick_info(info, ch_indices, copy=True)
            cls = _make_nwb_backed_raw_cls(mne)
            raw_obj = cls(
                info,
                {
                    "filename": str(Path(path_or_nwb)),
                    "h5_path": str(series.data.name),
                    "layout": layout,
                    "conversion": conv_f,
                    "channel_conversion": cc_arr,
                    "offset": off_f,
                    "ch_indices": ch_indices,
                    "first_samp": first_samp,
                },
                first_samp,
                n_times,
            )
        else:
            arr = np.asarray(series.data[:], dtype=np.float64)
            block = arr.reshape(1, n_times) if layout == "1d" else (arr.T if layout == TIME_BY_CHANNEL else arr)
            block = _scale_block_physical(block, conv_f, cc_arr, off_f)
            raw_obj = mne.io.RawArray(block, info, first_samp=first_samp, verbose=False)
            if picks is not None:
                raw_obj = raw_obj.pick(picks)

        _attach_montage(raw_obj, mne, dict(zip(ch_names, locs)), coord_frame)
        ann = _nwb_annotations_to_mne(nwb, mne, t0_s)
        if ann is not None:
            raw_obj.set_annotations(ann)
        if kind == "raw":
            return raw_obj
        ev_tbl, reconstructed_id = _resolve_epoch_events_and_id(nwb, table, code_column, codes)
        from jnwb.mne._io import epoch as mne_epoch

        epochs_obj = mne_epoch(
            raw_obj,
            ev_tbl,
            tmin_s=float(tmin_s),
            tmax_s=float(tmax_s),
            event_id=reconstructed_id,
            preload=True,
        )
        return epochs_obj.average() if kind == "evoked" else epochs_obj

    if isinstance(path_or_nwb, (str, Path)):
        with nwb_read_io(path_or_nwb) as io:
            return _build(io.read())
    return _build(path_or_nwb)
