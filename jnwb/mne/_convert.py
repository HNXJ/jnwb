"""Bidirectional NWB <-> MNE-Python conversion (``from_nwb`` and ``to_nwb``)."""

from __future__ import annotations

import copy
import datetime
import json
import threading
import warnings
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

_NWB_VOLTAGE_UNIT_TO_VOLTS: dict[str, float] = {
    "v": 1.0,
    "volt": 1.0,
    "volts": 1.0,
    "mv": 1e-3,
    "millivolt": 1e-3,
    "millivolts": 1e-3,
    "uv": 1e-6,
    "µv": 1e-6,
    "microvolt": 1e-6,
    "microvolts": 1e-6,
}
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


class _ThreadSafeH5Pool:
    """Thread-local read-only ``h5py.File`` cache with deterministic bulk close."""

    def __init__(self, filename: str) -> None:
        self.filename = filename
        self._local = threading.local()
        self._lock = threading.Lock()
        self._handles: list[h5py.File] = []

    def get(self) -> h5py.File:
        h5f = getattr(self._local, "h5f", None)
        if h5f is None or not getattr(getattr(h5f, "id", None), "valid", False):
            h5f = h5py.File(self.filename, "r")
            self._local.h5f = h5f
            with self._lock:
                self._handles.append(h5f)
        return h5f

    def close_all(self) -> None:
        with self._lock:
            handles = list(self._handles)
            self._handles.clear()
        for h5f in handles:
            if getattr(getattr(h5f, "id", None), "valid", False):
                h5f.close()
        if hasattr(self._local, "h5f"):
            delattr(self._local, "h5f")


_H5POOL_INIT_LOCK = threading.Lock()


def _get_extra_h5f(extra: dict[str, Any]) -> h5py.File:
    with _H5POOL_INIT_LOCK:
        pool = extra.get("_h5pool")
        if pool is None:
            pool = _ThreadSafeH5Pool(extra["filename"])
            extra["_h5pool"] = pool
    return pool.get()


def _close_extra_h5fs(raw_extras: Any) -> None:
    for extra in raw_extras or ():
        if isinstance(extra, dict):
            pool = extra.pop("_h5pool", None)
            if pool is not None:
                pool.close_all()
            h5f = extra.pop("_h5f", None)
            if h5f is not None and getattr(getattr(h5f, "id", None), "valid", False):
                h5f.close()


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

        def __deepcopy__(self, memo: dict[int, Any]) -> Any:
            cls = self.__class__
            dup = cls.__new__(cls)
            memo[id(self)] = dup
            for k, v in self.__dict__.items():
                if k == "_raw_extras":
                    new_extras = []
                    for ex in v:
                        ex_clean = {ek: ev for ek, ev in ex.items() if ek not in ("_h5pool", "_h5f")}
                        new_extras.append(copy.deepcopy(ex_clean, memo))
                    setattr(dup, k, new_extras)
                else:
                    setattr(dup, k, copy.deepcopy(v, memo))
            return dup

        def close(self) -> None:
            _close_extra_h5fs(getattr(self, "_raw_extras", ()))
            super().close()

        def __del__(self) -> None:
            _close_extra_h5fs(getattr(self, "_raw_extras", ()))

        def _read_segment_file(self, data, idx, fi, start, stop, cals, mult):
            extra = self._raw_extras[fi]
            layout = extra["layout"]
            ds_path = extra["h5_path"]
            s0 = start - extra["first_samp"]
            s1 = stop - extra["first_samp"]
            ch_indices = extra.get("ch_indices")
            ch_conv = extra["channel_conversion"]
            h5f = _get_extra_h5f(extra)
            ds = h5f[ds_path]
            if ch_indices is not None:
                ch_arr = np.asarray(ch_indices, dtype=np.intp)
                if ch_arr.size == 0:
                    block = np.empty((0, s1 - s0), dtype=np.float64)
                else:
                    uniq, inv = np.unique(ch_arr, return_inverse=True)
                    ch_sel = uniq.tolist()
                    if layout == "1d":
                        block = np.asarray(ds[s0:s1], dtype=np.float64).reshape(1, s1 - s0)
                    else:
                        raw_chunk = ds[s0:s1, ch_sel] if layout == TIME_BY_CHANNEL else ds[ch_sel, s0:s1]
                        block = np.asarray(raw_chunk.T if layout == TIME_BY_CHANNEL else raw_chunk, dtype=np.float64)
                    if ch_conv is not None:
                        ch_conv = ch_conv[uniq]
                    block = _scale_block_physical(block, extra["conversion"], ch_conv, extra["offset"])
                    if inv.size != uniq.size or not np.array_equal(inv, np.arange(uniq.size)):
                        block = block[inv]
            else:
                if layout == "1d":
                    block = np.asarray(ds[s0:s1], dtype=np.float64).reshape(1, s1 - s0)
                else:
                    raw_chunk = ds[s0:s1, :] if layout == TIME_BY_CHANNEL else ds[:, s0:s1]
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


def _normalize_ch_type(raw_type: Any) -> str:
    if raw_type is None:
        return "seeg"
    missing = pd.isna(raw_type)
    if isinstance(missing, (bool, np.bool_)) and bool(missing):
        return "seeg"
    return str(raw_type).strip().lower() or "seeg"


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
    warnings.warn(
        "NWB electrodes table lacks 'coord_units'; assuming meters (scale=1.0). "
        "Pass coord_units= explicitly if coordinates are in 'mm' or 'um'.",
        UserWarning,
        stacklevel=3,
    )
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
        ch_types = [_normalize_ch_type(v) for v in df["ch_type"].tolist()]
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
    if coord_frame == "unknown":
        warnings.warn(
            "NWB electrodes table lacks a known 'coord_frame'; skipping DigMontage attachment "
            "instead of assuming 'head' frame (channel 'loc[:3]' coordinates remain populated).",
            UserWarning,
            stacklevel=3,
        )
        return
    montage = mne.channels.make_dig_montage(ch_pos=ch_pos, coord_frame=coord_frame)
    raw_obj.set_montage(montage, on_missing="ignore", verbose=False)


_RESERVED_TRIAL_COLS = frozenset({"start_time", "stop_time", "codes", "event_label", "tags", "timeseries"})


def _read_mne_notes(nwb: Any) -> dict[str, Any]:
    raw_notes = getattr(nwb, "notes", None)
    if not isinstance(raw_notes, str):
        return {}
    stripped = raw_notes.strip()
    if not stripped.startswith("{") or '"mne_source_kind"' not in stripped:
        return {}
    parsed = json.loads(stripped)
    return parsed if isinstance(parsed, dict) else {}


def _extract_trial_metadata_df(tbl_obj: Any, keep: Sequence[int] | None, n_rows: int) -> pd.DataFrame | None:
    if tbl_obj is None:
        return None
    df = tbl_obj.to_dataframe()
    extra_cols = [str(c) for c in df.columns if str(c) not in _RESERVED_TRIAL_COLS]
    if not extra_cols or len(df) != n_rows:
        return None
    sub = df[extra_cols].reset_index(drop=True)
    if keep is not None:
        sub = sub.iloc[list(keep)].reset_index(drop=True)
    return sub


def _resolve_epoch_events_and_id(
    nwb: Any,
    table: str | None,
    code_column: str | None,
    codes: Sequence[Any] | None,
) -> tuple[Any, dict[str, int] | None, pd.DataFrame | None]:
    effective_code_col = "codes" if code_column is None else code_column
    ev_tbl = jnwb_events(nwb, table=table, code_column=effective_code_col)
    n_total = len(ev_tbl.onsets)
    resolved_name = resolve_interval_table(nwb, table)
    tbl_obj = _processing_table(nwb, resolved_name) or _interval_tables(nwb).get(resolved_name)
    event_labels: list[str] | None = None
    if tbl_obj is not None and "event_label" in getattr(tbl_obj, "colnames", ()):
        raw_labels = tbl_obj["event_label"][:]
        if len(raw_labels) == n_total:
            event_labels = [str(v) for v in raw_labels]
    keep: list[int] | None = None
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
    meta_df = _extract_trial_metadata_df(tbl_obj, keep, n_total)
    return ev_tbl, reconstructed_id, meta_df


def _nwb_annotations_to_mne(nwb: Any, mne: Any, starting_time_s: float) -> Any | None:
    onsets_list: list[float] = []
    durations_list: list[float] = []
    descs_list: list[str] = []
    intervals = getattr(nwb, "intervals", None) or {}
    ann_tbl = intervals.get("annotations")
    if ann_tbl is not None and len(ann_tbl) > 0:
        df = ann_tbl.to_dataframe()
        starts = np.asarray(df["start_time"], dtype=np.float64)
        stops = np.asarray(df["stop_time"], dtype=np.float64) if "stop_time" in df.columns else starts
        durs = np.maximum(0.0, stops - starts)
        descs = [str(v) for v in df["codes"].tolist()] if "codes" in df.columns else ["event"] * len(starts)
        onsets_list.extend((starts - starting_time_s).tolist())
        durations_list.extend(durs.tolist())
        descs_list.extend(descs)
    inv_tbl = getattr(nwb, "invalid_times", None) or intervals.get("invalid_times")
    if inv_tbl is not None and len(inv_tbl) > 0:
        inv_df = inv_tbl.to_dataframe()
        for t0, t1 in zip(inv_df["start_time"], inv_df["stop_time"]):
            rel_t0 = float(t0) - starting_time_s
            dur = max(0.0, float(t1) - float(t0))
            already = any(
                abs(rel_t0 - o) <= 1e-9 and abs(dur - d) <= 1e-9 and desc.upper().startswith("BAD")
                for o, d, desc in zip(onsets_list, durations_list, descs_list)
            )
            if not already:
                onsets_list.append(rel_t0)
                durations_list.append(dur)
                descs_list.append("BAD_nwb")
    if not onsets_list:
        return None
    return mne.Annotations(onset=onsets_list, duration=durations_list, description=descs_list)


def _reconstruct_roundtrip_epochs(
    raw_obj: Any,
    nwb: Any,
    mne: Any,
    notes_meta: dict[str, Any],
    table: str | None,
    code_column: str | None,
    codes: Sequence[Any] | None,
) -> Any:
    from jnwb.mne._io import _coerce_mne_events

    n_t = int(notes_meta["n_times_per_epoch"])
    ep_tmin = float(notes_meta.get("epoch_tmin_s", 0.0))
    ev_tbl, reconstructed_id, meta_df = _resolve_epoch_events_and_id(nwb, table, code_column, codes)
    fs_hz = float(raw_obj.info["sfreq"])
    data = raw_obj.get_data()
    n_ch, total_t = data.shape
    n_ep_total = total_t // n_t
    ep_all = data[:, : n_ep_total * n_t].reshape(n_ch, n_ep_total, n_t).transpose(1, 0, 2)
    keep_idx = np.clip(np.round(ev_tbl.onsets * fs_hz / n_t).astype(np.intp), 0, n_ep_total - 1)
    ep_data = ep_all[keep_idx]
    ev_arr, resolved_id = _coerce_mne_events(ev_tbl, fs_hz, reconstructed_id)
    return mne.EpochsArray(
        ep_data,
        raw_obj.info.copy(),
        events=ev_arr,
        tmin=ep_tmin,
        event_id=resolved_id,
        metadata=meta_df,
        verbose=False,
    )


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
    mne = _import_mne()

    def _build(nwb: Any) -> Any:
        notes_meta = _read_mne_notes(nwb)
        src_kind = notes_meta.get("mne_source_kind")
        if kind in ("epochs", "evoked") and (tmin_s is None or tmax_s is None):
            if not (kind == src_kind and (kind == "evoked" or "n_times_per_epoch" in notes_meta)):
                raise ValueError(f"kind={kind!r} requires explicit tmin_s and tmax_s")
        acq_name = resolve_acquisition(nwb, name)
        container = _resolve_series_container(nwb, acq_name)
        series = _electrical_series_from_acquisition(container, acq_name)
        unit = (_series_object_unit(series) or "").strip().lower()
        if unit not in _NWB_VOLTAGE_UNIT_TO_VOLTS:
            raise UndeclaredUnitError(
                f"Series '{acq_name}' declares unit {unit!r}, which is not Volts/mV/uV; cannot load as MNE"
            )
        unit_scale = _NWB_VOLTAGE_UNIT_TO_VOLTS[unit]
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
        from .._nwb_common import _finite_optional_scalar, _validated_channel_conversion

        series_label = getattr(series, "name", None) or "series"
        conv_val = _finite_optional_scalar(
            getattr(series, "conversion", None), field="conversion", name=series_label
        )
        conv_f = unit_scale if conv_val is None else conv_val * unit_scale
        cc_arr = _validated_channel_conversion(
            getattr(series, "channel_conversion", None), n_ch, series_label
        )
        off_val = _finite_optional_scalar(
            getattr(series, "offset", None), field="offset", name=series_label
        )
        off_f = None if off_val is None else off_val * unit_scale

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
        if kind == "evoked" and (tmin_s is None or tmax_s is None):
            return mne.EvokedArray(
                raw_obj.get_data(),
                raw_obj.info.copy(),
                tmin=t0_s,
                nave=float(notes_meta.get("evoked_nave", 1.0)),
                comment=str(notes_meta.get("evoked_comment", "")),
                verbose=False,
            )
        if kind == "epochs" and (tmin_s is None or tmax_s is None):
            return _reconstruct_roundtrip_epochs(
                raw_obj, nwb, mne, notes_meta, table, code_column, codes
            )
        ev_tbl, reconstructed_id, meta_df = _resolve_epoch_events_and_id(nwb, table, code_column, codes)
        from jnwb.mne._io import epoch as mne_epoch

        epochs_obj = mne_epoch(
            raw_obj,
            ev_tbl,
            tmin_s=float(tmin_s),
            tmax_s=float(tmax_s),
            event_id=reconstructed_id,
            metadata=meta_df,
            preload=(preload if kind == "epochs" else True),
        )
        return epochs_obj.average() if kind == "evoked" else epochs_obj

    if isinstance(path_or_nwb, (str, Path)):
        with nwb_read_io(path_or_nwb) as io:
            return _build(io.read())
    return _build(path_or_nwb)


def to_mne_tfr(
    tfr: Any,
    info: Any,
    *,
    kind: str = "power",
    times: np.ndarray | None = None,
    freqs: np.ndarray | None = None,
    events: np.ndarray | None = None,
    event_id: Mapping[str, int] | None = None,
    comment: str | None = None,
    method: str = "morlet",
) -> Any:
    """Convert a ``ComplexTFR`` or ``TFRAccumulator`` into MNE ``AverageTFRArray`` or ``EpochsTFRArray``."""
    if kind not in ("power", "amplitude", "complex"):
        raise ValueError(f"kind must be 'power', 'amplitude', or 'complex', got {kind!r}")
    mne = _import_mne()
    from jnwb.tfr import ComplexTFR
    from jnwb.tfr_accumulator import TFRAccumulator

    if isinstance(tfr, ComplexTFR):
        freqs_arr = np.asarray(tfr.freqs if freqs is None else freqs, dtype=np.float64)
        times_arr = np.asarray(tfr.times if times is None else times, dtype=np.float64)
        data = tfr.power if kind == "power" else (tfr.amplitude if kind == "amplitude" else tfr.z)
        nave = 1
    elif isinstance(tfr, TFRAccumulator):
        if freqs is None or times is None:
            raise ValueError("to_mne_tfr(TFRAccumulator, ...) requires explicit freqs and times")
        if kind == "complex":
            raise ValueError("TFRAccumulator stores power only; kind='complex' is not supported")
        freqs_arr = np.asarray(freqs, dtype=np.float64)
        times_arr = np.asarray(times, dtype=np.float64)
        pwr = np.asarray(tfr.power(), dtype=np.float64)
        data = pwr if kind == "power" else np.sqrt(np.maximum(pwr, 0.0))
        n_uniform = getattr(tfr, "_n_uniform", None)
        if n_uniform is not None and int(n_uniform) >= 1:
            nave = int(n_uniform)
        else:
            n_arr = np.asarray(getattr(tfr, "n", np.empty(0, dtype=np.int64)))
            if n_arr.size == 0:
                nave = 1
            elif np.all(n_arr == n_arr.flat[0]):
                nave = max(1, int(n_arr.flat[0]))
            else:
                n_min = int(np.min(n_arr))
                n_max = int(np.max(n_arr))
                warnings.warn(
                    f"to_mne_tfr(TFRAccumulator, ...): variable per-bin trial counts "
                    f"[{n_min}, {n_max}]; setting MNE AverageTFRArray nave={max(1, n_max)}.",
                    RuntimeWarning,
                    stacklevel=2,
                )
                nave = max(1, n_max)
    else:
        raise TypeError(f"expected ComplexTFR or TFRAccumulator, got {type(tfr).__name__}")

    if data.ndim == 3:
        return mne.time_frequency.AverageTFRArray(
            info.copy(), data, times_arr, freqs_arr, nave=nave, comment=comment, method=method
        )
    if data.ndim == 4:
        return mne.time_frequency.EpochsTFRArray(
            info.copy(),
            data,
            times_arr,
            freqs_arr,
            events=events,
            event_id=dict(event_id) if event_id is not None else None,
            comment=comment,
            method=method,
        )
    raise ValueError(f"expected 3-D or 4-D TFR data, got shape {data.shape}")


def from_mne_tfr(
    mne_tfr: Any,
    *,
    picks: Any = None,
    exclude_bads: bool = True,
    allow_real_power: bool = False,
) -> Any:
    """Convert an MNE ``BaseTFR`` (``AverageTFR`` or ``EpochsTFR``) into a ``jnwb.ComplexTFR``."""
    mne = _import_mne()
    base_tfr = getattr(getattr(mne, "time_frequency", None), "BaseTFR", None)
    if base_tfr is None or not isinstance(mne_tfr, base_tfr):
        raise TypeError(f"expected mne.time_frequency.BaseTFR, got {type(mne_tfr).__name__}")
    indices = _resolve_picks_mne(mne_tfr, picks, exclude_bads=exclude_bads, mne=mne)
    raw_data = np.asarray(mne_tfr.data)
    ch_axis = raw_data.ndim - 3
    if ch_axis < 0:
        raise ValueError(f"expected at least 3-D TFR array, got shape {raw_data.shape}")
    sel_data = np.take(raw_data, indices, axis=ch_axis)
    if np.iscomplexobj(sel_data):
        z = np.asarray(sel_data, dtype=np.complex128)
    elif allow_real_power:
        pwr = np.asarray(sel_data, dtype=np.float64)
        if not np.all(np.isfinite(pwr)) or np.any(pwr < 0.0):
            raise ValueError("MNE TFR power contains non-finite or negative values")
        z = np.sqrt(pwr).astype(np.complex128)
    else:
        raise ValueError(
            "from_mne_tfr requires complex MNE TFR data to avoid fabricating phase; "
            "pass allow_real_power=True to store sqrt(power)+0j"
        )
    from jnwb.tfr import ComplexTFR

    freqs = np.asarray(mne_tfr.freqs, dtype=np.float64)
    times = np.asarray(mne_tfr.times, dtype=np.float64)
    fs_hz = float(mne_tfr.info["sfreq"])
    return ComplexTFR(
        z=z,
        freqs=freqs,
        times=times,
        coi_mask=np.zeros((freqs.size, times.size), dtype=bool),
        fs=fs_hz,
        n_cycles=np.full(freqs.size, np.nan, dtype=np.float64),
        normalization="unknown",
    )
