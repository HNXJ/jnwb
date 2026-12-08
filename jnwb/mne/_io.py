"""Core MNE inspection, bounded-memory extraction, events, and epoching."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from jnwb.mne._types import MNEInspection, MNESignalView
from jnwb.nwb_events import EventTable
from jnwb.nwb_write import UndeclaredUnitError

_VOLT_CHANNEL_TYPES = frozenset({"eeg", "seeg", "ecog", "dbs", "emg", "eog", "ecg"})
_OUTPUT_UNIT_SCALE: dict[str, float] = {"V": 1.0, "mV": 1e3, "uV": 1e6}


def _import_mne() -> Any:
    try:
        import mne
    except ImportError as exc:
        raise ImportError(
            "jnwb.mne requires MNE-Python, which jnwb installs only with the optional 'mne' extra: "
            "pip install jnwb[mne]"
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


def _resolve_picks_mne(obj: Any, picks: Any, *, exclude_bads: bool, mne: Any) -> list[int]:
    ch_names = list(obj.ch_names)
    if isinstance(picks, (Sequence, np.ndarray)) and not isinstance(picks, (str, bytes)):
        arr = np.asarray(picks)
        if arr.dtype == bool:
            if arr.shape != (len(ch_names),):
                raise ValueError(f"boolean picks mask shape {arr.shape} != ({len(ch_names)},)")
            picks = [int(i) for i in np.flatnonzero(arr)]
            if not picks:
                raise ValueError("picks selected no channels")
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
    return _resolve_picks_fallback(ch_names, picks, list(obj.info.get("bads", [])) if exclude_bads else [])


def _resolve_picks_fallback(ch_names: list[str], picks: Any, bads: list[str]) -> list[int]:
    if picks is None:
        indices = [i for i, name in enumerate(ch_names) if name not in bads]
    elif isinstance(picks, slice):
        indices = [i for i in range(*picks.indices(len(ch_names))) if ch_names[i] not in bads]
    elif isinstance(picks, str):
        if picks not in ch_names:
            raise ValueError(f"unknown channel in picks: {picks!r}")
        indices = [ch_names.index(picks)]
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


def inspect(obj: Any) -> MNEInspection:
    """Inspect an MNE ``BaseRaw``, ``BaseEpochs``, ``Evoked``, or file path without preloading."""
    mne = _import_mne()
    if isinstance(obj, (str, Path)):
        obj = mne.io.read_raw(str(obj), preload=False, verbose=False)
    kind = _classify_mne_object(obj, mne)
    sfreq = float(obj.info["sfreq"])
    ch_names = tuple(str(c) for c in obj.ch_names)
    ch_types = tuple(str(t).lower() for t in obj.get_channel_types())
    bads = tuple(str(b) for b in obj.info.get("bads", []))
    projs = list(obj.info.get("projs", []))
    has_unapplied = any(not p.get("active", False) for p in projs)
    n_times = int(len(obj.times))
    n_epochs = int(len(obj)) if kind == "epochs" else None
    first_samp = int(getattr(obj, "first_samp", 0)) if kind == "raw" else 0
    ann = getattr(obj, "annotations", None)
    n_annotations = len(ann) if ann is not None else 0
    raw_files = getattr(obj, "filenames", ()) or ()
    filenames = tuple(str(f) for f in raw_files if f is not None)
    tmin_s = float(obj.times[0]) if n_times > 0 else 0.0
    tmax_s = float(obj.times[-1]) if n_times > 0 else 0.0
    return MNEInspection(
        kind=kind,
        sfreq_hz=sfreq,
        n_channels=len(ch_names),
        n_times=n_times,
        n_epochs=n_epochs,
        first_samp=first_samp,
        duration_s=float(n_times) / sfreq if sfreq > 0 else 0.0,
        ch_names=ch_names,
        ch_types=ch_types,
        bads=bads,
        has_unapplied_projs=has_unapplied,
        n_annotations=n_annotations,
        meas_date=obj.info.get("meas_date"),
        filenames=filenames,
        tmin_s=tmin_s,
        tmax_s=tmax_s,
    )


def _slice_bounds(n_times: int, fs_hz: float, t0: float, start_s: float | None, stop_s: float | None) -> tuple[int, int]:
    start_idx = 0 if start_s is None else max(0, int(round((float(start_s) - t0) * fs_hz)))
    stop_idx = n_times if stop_s is None else min(n_times, int(round((float(stop_s) - t0) * fs_hz)))
    if start_idx >= stop_idx:
        raise ValueError(f"empty time window [{start_s}, {stop_s}] for {n_times} samples at {fs_hz} Hz")
    return start_idx, stop_idx


def get_data(
    obj: Any,
    *,
    picks: Any = None,
    start_s: float | None = None,
    stop_s: float | None = None,
    unit: str = "V",
    exclude_bads: bool = True,
    allow_unapplied_projs: bool = False,
) -> MNESignalView:
    """Extract bounded, unit-scaled signals from an MNE object."""
    if unit not in _OUTPUT_UNIT_SCALE:
        raise UndeclaredUnitError(f"unsupported unit {unit!r}; expected 'V', 'mV', or 'uV'")
    mne = _import_mne()
    kind = _classify_mne_object(obj, mne)
    _check_unapplied_projs(obj, allow_unapplied_projs)
    indices = _resolve_picks_mne(obj, picks, exclude_bads=exclude_bads, mne=mne)
    sel_types = _validate_volt_channels(obj, indices)
    fs_hz = float(obj.info["sfreq"])
    t0 = float(obj.times[0]) if len(obj.times) > 0 else 0.0
    start_idx, stop_idx = _slice_bounds(len(obj.times), fs_hz, t0, start_s, stop_s)
    if kind == "raw":
        arr = np.asarray(obj.get_data(picks=indices, start=start_idx, stop=stop_idx), dtype=np.float64)
        first_samp = int(getattr(obj, "first_samp", 0))
    elif kind == "epochs":
        arr = np.asarray(obj.get_data(picks=indices), dtype=np.float64)[..., start_idx:stop_idx]
        first_samp = 0
    elif kind == "evoked":
        arr = np.asarray(obj.data[indices, start_idx:stop_idx], dtype=np.float64)
        first_samp = 0
    else:
        raise ValueError(f"unsupported MNE object kind {kind!r}")
    scale = _OUTPUT_UNIT_SCALE[unit]
    if scale != 1.0:
        arr = arr * scale
    times_s = np.asarray(obj.times[start_idx:stop_idx], dtype=np.float64)
    ch_names = tuple(str(obj.ch_names[i]) for i in indices)
    return MNESignalView(
        data=arr,
        fs_hz=fs_hz,
        unit=unit,
        ch_names=ch_names,
        ch_types=tuple(sel_types),
        bads=tuple(str(b) for b in obj.info.get("bads", [])),
        kind=kind,
        first_samp=first_samp,
        start_s=float(times_s[0]),
        stop_s=float(times_s[-1]),
        times_s=times_s,
    )


def events(
    raw: Any,
    *,
    stim_channel: str | list[str] | None = None,
    regexp: str | None = None,
    event_id: Mapping[str, int] | None = None,
) -> EventTable:
    """Extract events from MNE ``BaseRaw`` annotations or stim channel as an ``EventTable``."""
    mne = _import_mne()
    kind = _classify_mne_object(raw, mne)
    if kind != "raw":
        raise TypeError(f"events requires mne.io.BaseRaw, got {type(raw).__name__}")
    fs_hz = float(raw.info["sfreq"])
    ann = getattr(raw, "annotations", None)
    if stim_channel is None and ann is not None and len(ann) > 0:
        ev_arr, mapped_id = mne.events_from_annotations(
            raw, event_id=dict(event_id) if event_id is not None else None,
            regexp=regexp, verbose=False,
        )
        code_to_name = {int(v): str(k) for k, v in mapped_id.items()}
        onsets = np.asarray(ev_arr[:, 0], dtype=np.float64) / fs_hz
        codes = [code_to_name.get(int(c), int(c)) for c in ev_arr[:, 2]]
        return EventTable(
            table="annotations",
            path="",
            code_column="codes",
            onset_column="start_time",
            time_unit="seconds",
            codes=codes,
            onsets=onsets,
            stop_times=onsets.copy(),
        )
    ev_arr = mne.find_events(raw, stim_channel=stim_channel, shortest_event=1, verbose=False)
    if ev_arr.size == 0:
        raise ValueError("no annotations or stim-channel events found on raw")
    onsets = np.asarray(ev_arr[:, 0], dtype=np.float64) / fs_hz
    codes = [int(c) for c in ev_arr[:, 2]]
    return EventTable(
        table="stim",
        path="",
        code_column="codes",
        onset_column="start_time",
        time_unit="seconds",
        codes=codes,
        onsets=onsets,
        stop_times=onsets.copy(),
    )


def _coerce_mne_events(events_or_onsets: Any, fs_hz: float, event_id: Mapping[str, int] | None) -> tuple[np.ndarray, dict[str, int] | None]:
    if isinstance(events_or_onsets, EventTable):
        onsets_s = np.asarray(events_or_onsets.onsets, dtype=np.float64)
        samples = np.round(onsets_s * fs_hz).astype(np.int64)
        raw_codes = events_or_onsets.codes
        if raw_codes and all(isinstance(c, (int, np.integer)) for c in raw_codes):
            codes = np.asarray(raw_codes, dtype=np.int64)
            return np.column_stack([samples, np.zeros_like(samples), codes]), (dict(event_id) if event_id else None)
        labels = [str(c) for c in raw_codes] if raw_codes else ["event"] * len(samples)
        uniq = sorted(set(labels))
        ev_map = dict(event_id) if event_id is not None else {lbl: i + 1 for i, lbl in enumerate(uniq)}
        codes = np.asarray([ev_map[lbl] for lbl in labels], dtype=np.int64)
        return np.column_stack([samples, np.zeros_like(samples), codes]), ev_map
    arr = np.asarray(events_or_onsets)
    if arr.ndim == 2 and arr.shape[1] == 3 and arr.dtype.kind in ("i", "u"):
        return arr.astype(np.int64, copy=False), (dict(event_id) if event_id is not None else None)
    if arr.ndim == 1 and arr.size > 0 and arr.dtype.kind in ("f", "i", "u"):
        samples = np.round(arr.astype(np.float64) * fs_hz).astype(np.int64)
        codes = np.ones(samples.size, dtype=np.int64)
        return np.column_stack([samples, np.zeros_like(samples), codes]), (dict(event_id) if event_id is not None else {"event": 1})
    raise ValueError("events_or_onsets must be an EventTable, (n, 3) int array, or 1-D onset array in seconds")


def epoch(
    raw: Any,
    events_or_onsets: Any,
    *,
    tmin_s: float,
    tmax_s: float,
    picks: Any = None,
    baseline_s: tuple[float | None, float | None] | None = None,
    event_id: Mapping[str, int] | None = None,
    reject: Mapping[str, float] | None = None,
    preload: bool = True,
    allow_unapplied_projs: bool = False,
) -> Any:
    """Slice an MNE ``BaseRaw`` into ``mne.Epochs`` around events or onset seconds."""
    mne = _import_mne()
    if _classify_mne_object(raw, mne) != "raw":
        raise TypeError(f"epoch requires mne.io.BaseRaw, got {type(raw).__name__}")
    if float(tmin_s) >= float(tmax_s):
        raise ValueError(f"tmin_s ({tmin_s}) must be strictly less than tmax_s ({tmax_s})")
    _check_unapplied_projs(raw, allow_unapplied_projs)
    indices = _resolve_picks_mne(raw, picks, exclude_bads=False, mne=mne)
    _validate_volt_channels(raw, indices)
    fs_hz = float(raw.info["sfreq"])
    ev_arr, resolved_id = _coerce_mne_events(events_or_onsets, fs_hz, event_id)
    return mne.Epochs(
        raw,
        ev_arr,
        event_id=resolved_id,
        tmin=float(tmin_s),
        tmax=float(tmax_s),
        picks=indices,
        baseline=baseline_s,
        reject=dict(reject) if reject is not None else None,
        preload=preload,
        verbose=False,
    )
