"""Shared MNE-to-NWB conversion implementation (no top-level ``mne`` import)."""

from __future__ import annotations

import datetime
import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from jnwb.devour._arrays import (
    _VALID_CONTAINERS,
    _check_dst_format,
    _is_nonempty_text,
    _normalize_channels,
    _validate_finite_float,
    _validate_nonempty_str,
    _validate_session_start_time,
    _write_nwb_from_series,
)
from jnwb.nwb_write import MutationReport, UndeclaredUnitError

_VOLT_CHANNEL_TYPES = frozenset({"eeg", "seeg", "ecog", "dbs", "emg", "eog", "ecg"})


def _import_mne(
    caller: str = "jnwb.mne",
    *,
    extra_hint: str = "pip install jnwb[mne]",
) -> Any:
    try:
        import mne
    except ImportError as exc:
        raise ImportError(
            f"{caller} requires MNE-Python, which jnwb installs only with an optional extra: "
            f"{extra_hint}"
        ) from exc
    return mne


def _classify_mne_object(obj: Any, mne: Any) -> str:
    if isinstance(obj, mne.io.BaseRaw):
        return "raw"
    ep_cls = getattr(mne, "BaseEpochs", None)
    if ep_cls is not None and isinstance(obj, ep_cls):
        return "epochs"
    ev_cls = getattr(mne, "Evoked", None)
    if ev_cls is not None and isinstance(obj, ev_cls):
        return "evoked"
    raise TypeError(
        f"expected mne.io.BaseRaw, mne.BaseEpochs, or mne.Evoked, got {type(obj).__name__}"
    )


def _check_unapplied_projs(obj: Any, allow_unapplied_projs: bool) -> bool:
    projs = list(obj.info.get("projs", [])) if hasattr(obj, "info") else []
    inactive = [p.get("desc", "unnamed") for p in projs if not p.get("active", False)]
    if inactive and not allow_unapplied_projs:
        raise ValueError(
            f"MNE object has {len(inactive)} unapplied SSP projector(s) ({inactive}); "
            "call obj.apply_proj() first or pass allow_unapplied_projs=True"
        )
    return bool(projs) and not inactive


def _resolve_single_pick(item: Any, ch_names: list[str]) -> int:
    if isinstance(item, str):
        if item not in ch_names:
            raise ValueError(f"unknown channel in picks: {item!r}")
        return ch_names.index(item)
    if isinstance(item, (int, np.integer)) and not isinstance(item, bool):
        idx = int(item)
        if idx < 0:
            idx += len(ch_names)
        if not 0 <= idx < len(ch_names):
            raise ValueError(f"channel index {item!r} out of range for {len(ch_names)} channels")
        return idx
    raise TypeError(f"unsupported pick entry type: {type(item).__name__}")


def _resolve_picks_fallback(
    ch_names: list[str], picks: Any, bads: Sequence[str] = ()
) -> list[int]:
    bads_set = set(bads)
    if picks is None:
        indices = [i for i, name in enumerate(ch_names) if name not in bads_set]
    elif isinstance(picks, slice):
        indices = [i for i in range(*picks.indices(len(ch_names))) if ch_names[i] not in bads_set]
    elif isinstance(picks, str):
        indices = [_resolve_single_pick(picks, ch_names)]
    elif isinstance(picks, (Sequence, np.ndarray)) and not isinstance(picks, bytes):
        arr = np.asarray(picks)
        if arr.dtype == bool:
            if arr.shape != (len(ch_names),):
                raise ValueError(f"boolean picks mask shape {arr.shape} != ({len(ch_names)},)")
            indices = [int(i) for i in np.flatnonzero(arr)]
        else:
            indices = [_resolve_single_pick(item, ch_names) for item in picks]
    else:
        raise TypeError(f"unsupported picks type: {type(picks).__name__}")
    if not indices:
        raise ValueError("picks selected no channels")
    if len(set(indices)) != len(indices):
        raise ValueError("picks must not contain duplicate channels")
    return indices


def _coerce_bool_picks(picks: Any, ch_names: list[str]) -> Any:
    if isinstance(picks, (Sequence, np.ndarray)) and not isinstance(picks, (str, bytes)):
        arr = np.asarray(picks)
        if arr.dtype == bool:
            if arr.shape != (len(ch_names),):
                raise ValueError(f"boolean picks mask shape {arr.shape} != ({len(ch_names)},)")
            indices = [int(i) for i in np.flatnonzero(arr)]
            if not indices:
                raise ValueError("picks selected no channels")
            return indices
    return picks


def _resolve_picks_mne(
    obj: Any, picks: Any, *, exclude_bads: bool = False, mne: Any
) -> list[int]:
    ch_names = list(obj.ch_names)
    picks = _coerce_bool_picks(picks, ch_names)
    pick_mod = getattr(getattr(mne, "io", None), "pick", None)
    picks_fn = getattr(pick_mod, "_picks_to_idx", None)
    if picks_fn is not None and hasattr(obj, "info") and "chs" in obj.info and obj.info["chs"]:
        info_chs = obj.info["chs"]
        if isinstance(info_chs[0], Mapping) and "kind" in info_chs[0]:
            exclude = "bads" if exclude_bads else ()
            idx_arr = picks_fn(obj.info, picks, none="all", exclude=exclude, allow_empty=False)
            indices = [int(i) for i in idx_arr]
            if len(set(indices)) != len(indices):
                raise ValueError("picks must not contain duplicate channels")
            return indices
    bads = list(obj.info.get("bads", [])) if exclude_bads else ()
    return _resolve_picks_fallback(ch_names, picks, bads)


def _validate_volt_channels(obj: Any, indices: list[int]) -> list[str]:
    all_types = list(obj.get_channel_types())
    sel_types = [str(all_types[i]).lower() for i in indices]
    non_volt = sorted({t for t in sel_types if t not in _VOLT_CHANNEL_TYPES})
    if non_volt:
        raise UndeclaredUnitError(
            f"non-volt channel types {non_volt} are not supported; "
            f"pass picks to select from {sorted(_VOLT_CHANNEL_TYPES)}"
        )
    return sel_types


def _extract_location_and_coords(
    ch_info: Mapping[str, Any], name: str, *, allow_origin_xyz: bool = False
) -> tuple[str, dict[str, Any]]:
    extras: dict[str, Any] = {}
    loc = ch_info.get("loc")
    has_xyz = False
    if loc is not None and len(loc) >= 3:
        xyz = [float(loc[0]), float(loc[1]), float(loc[2])]
        if all(math.isfinite(v) for v in xyz) and (any(v != 0.0 for v in xyz) or allow_origin_xyz):
            extras.update({"x": xyz[0], "y": xyz[1], "z": xyz[2], "coord_units": "m"})
            has_xyz = True
    if "coord_frame" in ch_info and ch_info["coord_frame"] is not None:
        extras["coord_frame"] = str(ch_info["coord_frame"])
    if _is_nonempty_text(ch_info.get("location")):
        return str(ch_info["location"]).strip(), extras
    if has_xyz:
        return f"({extras['x']:.6g}, {extras['y']:.6g}, {extras['z']:.6g})", extras
    raise ValueError(
        f"channel {name!r} is missing explicit location metadata; "
        "pass channels=[{'name': ..., 'location': ...}, ...]"
    )


def _has_finite_nonzero_xyz(chs: Sequence[Mapping[str, Any]], indices: Sequence[int]) -> bool:
    for idx in indices:
        if idx >= len(chs):
            continue
        loc = chs[idx].get("loc")
        if loc is not None and len(loc) >= 3:
            xyz = [float(loc[0]), float(loc[1]), float(loc[2])]
            if all(math.isfinite(v) for v in xyz) and any(v != 0.0 for v in xyz):
                return True
    return False


def _build_channels_from_mne(
    obj: Any, indices: list[int], ch_types: list[str], channels: Any
) -> list[dict[str, Any]]:
    selected_names = [str(obj.ch_names[i]) for i in indices]
    bads = set(str(b) for b in obj.info.get("bads", []))
    chs = obj.info.get("chs", [])
    has_any_coords = bool(obj.info.get("dig")) or _has_finite_nonzero_xyz(chs, indices)
    if channels is not None:
        records = _normalize_channels(channels)
        passed_names = [str(rec["name"]) for rec in records]
        if passed_names != selected_names:
            raise ValueError(
                f"channels names {passed_names} do not match selected channels {selected_names}"
            )
        for idx, rec, ctype in zip(indices, records, ch_types):
            rec.setdefault("ch_type", ctype)
            rec.setdefault("bad", rec["name"] in bads)
            if idx < len(chs):
                ch_info = chs[idx]
                loc = ch_info.get("loc")
                if (
                    has_any_coords
                    and not any(k in rec and rec[k] is not None for k in ("x", "y", "z"))
                    and loc is not None
                    and len(loc) >= 3
                ):
                    xyz = [float(loc[0]), float(loc[1]), float(loc[2])]
                    if all(math.isfinite(v) for v in xyz):
                        rec["x"], rec["y"], rec["z"] = xyz
                        rec.setdefault("coord_units", "m")
                if "coord_frame" in ch_info and ch_info["coord_frame"] is not None:
                    rec.setdefault("coord_frame", str(ch_info["coord_frame"]))
        return records
    if len(chs) <= max(indices):
        raise ValueError("obj.info['chs'] is missing selected channel metadata")
    records = []
    for idx, name, ctype in zip(indices, selected_names, ch_types):
        loc_str, coords = _extract_location_and_coords(
            chs[idx], name, allow_origin_xyz=has_any_coords
        )
        records.append({
            "name": name,
            "location": loc_str,
            "ch_type": ctype,
            "bad": name in bads,
            **coords,
        })
    return records


def _normalize_mne_events(
    events: Any, fs_hz: float, event_id: Mapping[str, int] | None
) -> Any:
    if events is None or isinstance(events, pd.DataFrame):
        return events
    if (
        isinstance(events, Sequence)
        and not isinstance(events, (str, bytes))
        and all(isinstance(r, Mapping) for r in events)
    ):
        return events
    arr = np.asarray(events)
    if arr.ndim != 2 or arr.shape[1] != 3 or arr.dtype.kind not in ("i", "u"):
        raise ValueError(
            "events must be an (n_events, 3) integer array, DataFrame, or sequence of mappings"
        )
    code_to_label = {int(v): str(k) for k, v in event_id.items()} if event_id is not None else None
    rows: list[dict[str, Any]] = []
    for sample, _prev, code in arr:
        t = float(sample) / fs_hz
        row: dict[str, Any] = {"start_time": t, "stop_time": t, "codes": int(code)}
        if code_to_label is not None:
            row["event_label"] = code_to_label.get(int(code), "")
        rows.append(row)
    return rows


def _annotations_to_rows(raw: Any, starting_time_s: float) -> list[dict[str, Any]]:
    ann = getattr(raw, "annotations", None)
    if ann is None or len(ann) == 0:
        return []
    del starting_time_s  # MNE's raw.annotations.onset already includes first_time
    orig_time = getattr(ann, "orig_time", None)
    meas_date = raw.info.get("meas_date") if hasattr(raw, "info") else None
    offset_s = (
        float((orig_time - meas_date).total_seconds())
        if orig_time is not None and meas_date is not None
        else 0.0
    )
    rows = []
    for onset, duration, desc in zip(ann.onset, ann.duration, ann.description):
        t0 = float(onset) + offset_s
        t1 = t0 + max(0.0, float(duration))
        rows.append({"start_time": t0, "stop_time": t1, "codes": str(desc)})
    return rows


def _coerce_meta_cell(val: Any) -> Any:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return np.nan
    if isinstance(val, np.generic):
        return val.item()
    if isinstance(val, (bool, int, float, str)):
        return val
    return str(val)


def _epochs_to_trial_rows(epochs: Any, fs_hz: float) -> list[dict[str, Any]]:
    n_ep = len(epochs)
    n_times = len(epochs.times)
    dur = float(n_times) / fs_hz
    ev_arr = getattr(epochs, "events", None)
    ev_id = getattr(epochs, "event_id", None) or {}
    code_to_label = {int(v): str(k) for k, v in ev_id.items()}
    meta_df = getattr(epochs, "metadata", None)
    extra_cols: list[str] = []
    if isinstance(meta_df, pd.DataFrame) and len(meta_df) == n_ep:
        reserved = {"start_time", "stop_time", "codes", "event_label"}
        extra_cols = [str(c) for c in meta_df.columns if str(c) not in reserved]
    rows = []
    for k in range(n_ep):
        row: dict[str, Any] = {"start_time": k * dur, "stop_time": (k + 1) * dur}
        if ev_arr is not None and k < len(ev_arr):
            code = int(ev_arr[k, 2])
            row["codes"] = code
            if code in code_to_label:
                row["event_label"] = code_to_label[code]
        for col in extra_cols:
            row[col] = _coerce_meta_cell(meta_df[col].iloc[k])
        rows.append(row)
    return rows


def _stream_raw_h5dataio(raw: Any, indices: list[int], n_times: int, chunk_samples: int) -> Any:
    from hdmf.backends.hdf5.h5_utils import H5DataIO
    from hdmf.data_utils import AbstractDataChunkIterator, DataChunk

    n_ch = len(indices)
    step = max(1, min(int(chunk_samples), n_times))

    class _RawChunkIterator(AbstractDataChunkIterator):
        def __init__(self) -> None:
            self._pos = 0

        def __iter__(self):
            self._pos = 0
            return self

        def __next__(self) -> DataChunk:
            if self._pos >= n_times:
                raise StopIteration
            start = self._pos
            stop = min(n_times, start + step)
            self._pos = stop
            block = np.asarray(raw.get_data(picks=indices, start=start, stop=stop), dtype=np.float64).T
            return DataChunk(data=block, selection=np.s_[start:stop, :])

        def recommended_chunk_shape(self) -> tuple[int, int]:
            return (step, n_ch)

        def recommended_data_shape(self) -> tuple[int, int]:
            return (n_times, n_ch)

        @property
        def dtype(self) -> np.dtype:
            return np.dtype(np.float64)

        @property
        def maxshape(self) -> tuple[int, int]:
            return (n_times, n_ch)

    return H5DataIO(_RawChunkIterator(), chunks=(step, n_ch))


def _notes_for_mne_object(obj: Any, kind: str) -> str | None:
    if kind == "epochs":
        return json.dumps(
            {
                "mne_source_kind": "epochs",
                "epoch_tmin_s": float(obj.times[0]) if len(obj.times) > 0 else 0.0,
                "epoch_tmax_s": float(obj.times[-1]) if len(obj.times) > 0 else 0.0,
                "n_times_per_epoch": int(len(obj.times)),
            },
            sort_keys=True,
        )
    if kind == "evoked":
        return json.dumps(
            {
                "mne_source_kind": "evoked",
                "evoked_nave": float(getattr(obj, "nave", 1.0)),
                "evoked_comment": str(getattr(obj, "comment", "") or ""),
            },
            sort_keys=True,
        )
    if kind == "raw":
        return None
    raise ValueError(f"unsupported MNE object kind {kind!r}")


def _to_nwb_impl(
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
    dst_path = _check_dst_format(dst)
    mne = _import_mne()
    kind = _classify_mne_object(obj, mne)
    desc = _validate_nonempty_str(session_description, "session_description")
    ident = _validate_nonempty_str(identifier, "identifier")
    s_name = _validate_nonempty_str(series_name, "series_name")
    if container not in _VALID_CONTAINERS:
        raise ValueError(f"container must be one of {_VALID_CONTAINERS}, got {container!r}")
    fs_hz = _validate_finite_float(obj.info.get("sfreq"), "obj.info['sfreq']", positive=True)
    start_dt = session_start_time if session_start_time is not None else obj.info.get("meas_date")
    _validate_session_start_time(start_dt)
    projs_applied = _check_unapplied_projs(obj, allow_unapplied_projs)
    indices = _resolve_picks_mne(obj, picks, exclude_bads=False, mne=mne)
    ch_types = _validate_volt_channels(obj, indices)
    ch_records = _build_channels_from_mne(obj, indices, ch_types, channels)

    first_samp = int(getattr(obj, "first_samp", 0)) if kind == "raw" else 0
    starting_time_s = float(first_samp) / fs_hz if kind == "raw" else (
        float(obj.times[0]) if kind == "evoked" and len(obj.times) > 0 else 0.0
    )

    ann_rows = _annotations_to_rows(obj, starting_time_s) if kind == "raw" else []
    extra_intervals = {"annotations": ann_rows} if ann_rows else None
    invalid_times = [
        {"start_time": r["start_time"], "stop_time": r["stop_time"]}
        for r in ann_rows
        if str(r.get("codes", "")).upper().startswith("BAD")
    ] or None
    norm_events = _normalize_mne_events(events, fs_hz, event_id)
    if kind == "epochs" and norm_events is None:
        norm_events = _epochs_to_trial_rows(obj, fs_hz)

    notes_str = _notes_for_mne_object(obj, kind)

    if kind == "raw":
        n_times = len(obj.times) if hasattr(obj, "times") else int(obj._data.shape[1])
        is_preloaded = bool(getattr(obj, "preload", True))
        if not is_preloaded and n_times > chunk_samples:
            series_data = _stream_raw_h5dataio(obj, indices, n_times, chunk_samples)
        else:
            series_data = np.asarray(obj.get_data(picks=indices), dtype=np.float64).T
    elif kind == "epochs":
        ep_arr = np.asarray(obj.get_data(picks=indices), dtype=np.float64)
        n_ep, n_ch, n_t = ep_arr.shape
        n_times = n_ep * n_t
        series_data = np.transpose(ep_arr, (0, 2, 1)).reshape(n_times, n_ch)
    elif kind == "evoked":
        n_times = int(obj.data.shape[1])
        series_data = np.asarray(obj.data[indices, :], dtype=np.float64).T
    else:
        raise ValueError(f"unsupported MNE object kind {kind!r}")

    dropped: list[str] = []
    if obj.info.get("projs") and not projs_applied:
        dropped.append("unapplied_projs")
    if getattr(obj, "info", {}).get("dig"):
        dropped.append("dig")

    filenames = tuple(str(f) for f in (getattr(obj, "filenames", ()) or ()) if f is not None)
    prov_extra = {
        "mne_version": getattr(mne, "__version__", "unknown"),
        "source_filenames": list(filenames),
        "first_samp": first_samp,
        "starting_time_s": starting_time_s,
        "n_channels": len(indices),
        "n_times": n_times,
        "ch_types": ch_types,
        "bads": [str(b) for b in obj.info.get("bads", [])],
        "n_annotations": len(ann_rows),
        "projs_applied": projs_applied,
        "dropped_fields": dropped,
    }
    return _write_nwb_from_series(
        series_data,
        fs_hz=fs_hz,
        channels=ch_records,
        session_description=desc,
        identifier=ident,
        session_start_time=start_dt,
        dst=dst_path,
        series_name=s_name,
        container=container,
        starting_time_s=starting_time_s,
        events=norm_events,
        events_table=events_table,
        extra_intervals=extra_intervals,
        invalid_times=invalid_times,
        notes=notes_str,
        overwrite=overwrite,
        verify=verify,
        provenance_extra=prov_extra,
        source_type=f"mne.{type(obj).__name__}",
    )
