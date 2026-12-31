"""Bidirectional bridge between duck-typed simulation views and validated NWB files.

Converts single-run or trial-grouped simulation views into ``pynwb.NWBFile``
objects using ``TimeSeries`` containers for continuous proxies and ``units`` /
``trials`` tables for spikes and trial intervals, persisted via
:func:`jnwb.write_nwb`. Also reads simulation-view NWB files back into
immutable :class:`SimulationView` instances, extracts empirical raster and LFP
targets, scores simulated outputs with strict spike/LFP separation, and runs
bounded multi-``alpha`` Adaptive Genetic Stochastic Delta Rule (AGSDR) fits.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

import numpy as np
from pynwb import NWBHDF5IO, NWBFile, TimeSeries

from jnwb._jaxfne_fit import (
    AGSDRAlphaRun,
    AGSDRFitResult,
    FitEvaluation,
    LFPTarget,
    RasterTarget,
    SimulationView,
    agsdr_optimize,
    extract_lfp_target,
    extract_raster_target,
    fit_lfp_agsdr,
    fit_multimodal_agsdr,
    fit_raster_agsdr,
    make_jaxfne_simulator,
    read_simulation_view_nwb,
    score_lfp_fit,
    score_raster_fit,
)
from jnwb._units import require_positive_fs
from jnwb.nwb_write import MutationReport, UndeclaredUnitError, write_nwb

__all__ = [
    "SimulationViewLike",
    "SimulationTrialsLike",
    "SimulationView",
    "write_simulation_view_nwb",
    "read_simulation_view_nwb",
    "RasterTarget",
    "LFPTarget",
    "FitEvaluation",
    "AGSDRAlphaRun",
    "AGSDRFitResult",
    "extract_raster_target",
    "score_raster_fit",
    "extract_lfp_target",
    "score_lfp_fit",
    "make_jaxfne_simulator",
    "agsdr_optimize",
    "fit_raster_agsdr",
    "fit_lfp_agsdr",
    "fit_multimodal_agsdr",
]

_PROXY_FIELDS = ("lfp_proxy", "csd_proxy", "phi_e_proxy")
_DECLARED_UNIT_SERIES_FIELDS = (
    "V_d",
    "I_ax_solved",
    "I_ax_raw",
    "I_ax_active",
    "I_reset",
    "q",
)
_OPTIONAL_SERIES_FIELDS = ("V_m", "sources", *_DECLARED_UNIT_SERIES_FIELDS)
_KNOWN_VIEW_ATTRS = frozenset(
    {
        "fs_hz",
        "dt_ms",
        "t0_s",
        "n_steps",
        "spike_times_s",
        "contact_depths",
        "field_level",
        "field_calibration",
        "representation",
        "neuron_metadata",
        "metadata",
        "trials",
        "time_s",
        *_PROXY_FIELDS,
        *_OPTIONAL_SERIES_FIELDS,
    }
)
_KNOWN_TRIALS_ATTRS = frozenset(
    {
        "fs_hz",
        "dt_ms",
        "t0_s",
        "n_steps",
        "trial_ids",
        "condition_labels",
        "views",
        "batch_id",
        "metadata",
        "time_s",
    }
)


def _unsupported_non_none_attrs(obj: Any, allowed: frozenset[str]) -> list[str]:
    attr_names = (
        set(getattr(obj, "__dataclass_fields__", ()))
        | set(getattr(obj, "__dict__", ()))
    )
    return sorted(
        name
        for name in attr_names
        if not name.startswith("_")
        and name not in allowed
        and getattr(obj, name, None) is not None
    )


@runtime_checkable
class SimulationViewLike(Protocol):
    """Structural protocol for a single simulation view."""

    fs_hz: float
    dt_ms: float
    t0_s: float
    n_steps: int
    spike_times_s: Any
    V_m: Any
    sources: Any
    lfp_proxy: Any
    csd_proxy: Any
    phi_e_proxy: Any
    contact_depths: Any
    field_level: str | None
    field_calibration: Any
    representation: Any
    neuron_metadata: Any
    metadata: Any


@runtime_checkable
class SimulationTrialsLike(Protocol):
    """Structural protocol for a trial-grouped collection of simulation views."""

    fs_hz: float
    dt_ms: float
    t0_s: float
    n_steps: int
    trial_ids: Sequence[Any]
    condition_labels: Sequence[Any]
    views: Sequence[SimulationViewLike]


def _to_jsonable(obj: Any) -> Any:
    """Convert numpy/path objects into JSON-serializable Python values."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, Mapping):
        return {str(k): _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_jsonable(v) for v in obj]
    return str(obj)


def _is_trials_container(obj: Any) -> bool:
    return hasattr(obj, "views") and hasattr(obj, "trial_ids")


def _resolve_views(
    view: Any, trials: Any
) -> tuple[Any, list[Any], Any | None]:
    """Return ``(reference_view, trial_views, trials_container_or_none)``."""
    if _is_trials_container(view):
        if trials is not None:
            raise ValueError("Pass trials either via `view` or `trials=`, not both.")
        trial_views = list(view.views)
        if not trial_views:
            raise ValueError("SimulationTrialsLike.views must be non-empty.")
        return trial_views[0], trial_views, view

    resolved_trials = trials if trials is not None else getattr(view, "trials", None)
    if resolved_trials is None:
        return view, [view], None

    if _is_trials_container(resolved_trials):
        trial_views = list(resolved_trials.views)
        if not trial_views:
            raise ValueError("trials.views must be non-empty.")
        return view, trial_views, resolved_trials

    trial_views = list(resolved_trials)
    if not trial_views:
        raise ValueError("trials sequence must be non-empty.")
    return view, trial_views, None


def _normalize_session_description(session_description: str) -> str:
    if not isinstance(session_description, str) or not session_description.strip():
        raise ValueError("session_description must be a non-empty string.")
    if session_description.startswith("SYNTHETIC: "):
        return session_description
    return f"SYNTHETIC: {session_description}"


def _format_contact_depths(contact_depths: Any) -> list[float] | None:
    if contact_depths is None:
        return None
    arr = np.asarray(contact_depths, dtype=np.float64).ravel()
    if not np.all(np.isfinite(arr)):
        raise ValueError("contact_depths must contain only finite numbers.")
    return [float(x) for x in arr]


def _build_notes_payload(
    ref_view: Any,
    view: Any,
    trial_views: list[Any],
    trials_obj: Any | None = None,
    *,
    has_trials: bool | None = None,
) -> dict[str, Any]:
    resolved_has_trials = (trials_obj is not None or len(trial_views) > 1) if has_trials is None else bool(has_trials)
    note_t0_s = 0.0 if resolved_has_trials else getattr(ref_view, "t0_s", None)
    note_n_steps = (
        int(sum(int(getattr(tv, "n_steps", 0)) for tv in trial_views))
        if resolved_has_trials
        else getattr(ref_view, "n_steps", None)
    )
    payload: dict[str, Any] = {
        "schema": "jnwb.jaxfne.v2",
        "source_type": type(view).__name__,
        "n_trials": len(trial_views),
        "synthetic": True,
        "field_level": getattr(ref_view, "field_level", None),
        "t0_s": _to_jsonable(note_t0_s),
        "n_steps": _to_jsonable(note_n_steps),
        "dt_ms": _to_jsonable(getattr(ref_view, "dt_ms", None)),
        "fs_hz": _to_jsonable(getattr(ref_view, "fs_hz", None)),
        "representation": _to_jsonable(getattr(ref_view, "representation", None)),
        "contact_depths": _format_contact_depths(getattr(ref_view, "contact_depths", None)),
        "field_calibration": _to_jsonable(getattr(ref_view, "field_calibration", None)),
        "neuron_metadata": _to_jsonable(getattr(ref_view, "neuron_metadata", None)),
        "metadata": _to_jsonable(getattr(ref_view, "metadata", None)),
    }
    if trials_obj is not None:
        batch_id = getattr(trials_obj, "batch_id", None)
        if batch_id is not None:
            payload["batch_id"] = _to_jsonable(batch_id)
        trials_meta = getattr(trials_obj, "metadata", None)
        if (isinstance(trials_meta, Mapping) and len(trials_meta) > 0) or (
            trials_meta is not None and not isinstance(trials_meta, Mapping)
        ):
            payload["trials_metadata"] = _to_jsonable(trials_meta)
    return payload


def _deterministic_identifier(
    session_description: str,
    notes_payload: dict[str, Any],
    trial_views: list[Any],
    trials_obj: Any | None,
    resolved_start: datetime,
) -> str:
    data_sig = []
    for v in trial_views:
        arr_digests = {}
        for fname in (*_PROXY_FIELDS, *_OPTIONAL_SERIES_FIELDS):
            arr = getattr(v, fname, None)
            if arr is not None:
                a = np.ascontiguousarray(np.asarray(arr, dtype=np.float64))
                arr_digests[fname] = (a.shape, hashlib.sha256(a.tobytes()).hexdigest()[:12])
        spikes_dict = getattr(v, "spike_times_s", None)
        spike_digests = {}
        for uid, s_arr in sorted(_iter_unit_spikes(spikes_dict), key=lambda kv: kv[0]):
            s_c = np.ascontiguousarray(s_arr, dtype=np.float64)
            spike_digests[str(uid)] = (
                s_c.shape,
                hashlib.sha256(s_c.tobytes()).hexdigest()[:12],
            )
        data_sig.append(
            {
                "t0_s": _to_jsonable(getattr(v, "t0_s", None)),
                "n_steps": _to_jsonable(getattr(v, "n_steps", None)),
                "arrays": arr_digests,
                "spikes": spike_digests,
            }
        )
    summary = {
        "session_description": session_description,
        "session_start_time": resolved_start.isoformat(),
        "notes": notes_payload,
        "n_trials": len(trial_views),
        "trial_ids": _to_jsonable(getattr(trials_obj, "trial_ids", None)) if trials_obj else None,
        "condition_labels": (
            _to_jsonable(getattr(trials_obj, "condition_labels", None)) if trials_obj else None
        ),
        "trials": data_sig,
    }
    encoded = json.dumps(summary, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(encoded).hexdigest()[:24]
    return f"simview-{digest}"


def _validate_trial_views(
    ref_view: Any,
    trial_views: list[Any],
    trials_obj: Any | None,
    fs_hz: float,
) -> str | None:
    if trials_obj is not None:
        n_trials = len(trial_views)
        trial_ids = getattr(trials_obj, "trial_ids", None)
        if trial_ids is not None and len(trial_ids) != n_trials:
            raise ValueError(
                f"trial_ids length ({len(trial_ids)}) does not match views length ({n_trials})"
            )
        cond_labels = getattr(trials_obj, "condition_labels", None)
        if cond_labels is not None and len(cond_labels) != n_trials:
            raise ValueError(
                f"condition_labels length ({len(cond_labels)}) does not match views length ({n_trials})"
            )
    ref_level_raw = getattr(ref_view, "field_level", None)
    ref_level = ref_level_raw.strip() if isinstance(ref_level_raw, str) and ref_level_raw.strip() else None
    for idx, trial in enumerate(trial_views):
        t_fs = getattr(trial, "fs_hz", None)
        if t_fs is not None and not np.isclose(float(t_fs), fs_hz, rtol=1e-12, atol=0.0):
            raise ValueError(f"Trial {idx} fs_hz ({t_fs}) does not match reference fs_hz ({fs_hz})")
        t_dt = getattr(trial, "dt_ms", None)
        if t_dt is not None and not np.isclose(float(t_dt), 1000.0 / fs_hz, rtol=1e-6, atol=0.0):
            raise ValueError(
                f"Trial {idx} dt_ms ({t_dt}) does not match 1000.0 / fs_hz ({1000.0 / fs_hz})"
            )
        has_proxy = any(getattr(trial, field, None) is not None for field in _PROXY_FIELDS)
        t_level_raw = getattr(trial, "field_level", None)
        t_level = t_level_raw.strip() if isinstance(t_level_raw, str) and t_level_raw.strip() else None
        if has_proxy and t_level is None:
            raise UndeclaredUnitError(
                "field_level must be a non-empty string when any proxy array "
                "(lfp_proxy, csd_proxy, phi_e_proxy) is present."
            )
        if has_proxy and ref_level is not None and t_level != ref_level:
            raise ValueError(
                f"Trial {idx} field_level {t_level!r} does not match reference {ref_level!r}"
            )
        if ref_level is None and t_level is not None:
            ref_level = t_level
        raw_depths = getattr(trial, "contact_depths", None)
        if raw_depths is None:
            raw_depths = getattr(ref_view, "contact_depths", None)
        if raw_depths is not None:
            depths_list = _format_contact_depths(raw_depths)
            assert depths_list is not None
            n_depths = len(depths_list)
            for field in _PROXY_FIELDS:
                raw_arr = getattr(trial, field, None)
                if raw_arr is not None:
                    arr = np.asarray(raw_arr)
                    allowed_ch = (
                        (n_depths, n_depths - 2)
                        if field == "csd_proxy" and n_depths >= 3
                        else (n_depths,)
                    )
                    if arr.ndim == 2 and arr.shape[1] not in allowed_ch:
                        expected_str = (
                            f"{n_depths} or {n_depths - 2}"
                            if len(allowed_ch) == 2
                            else f"{n_depths}"
                        )
                        raise ValueError(
                            f"Trial {idx} field {field!r} must have shape (n_steps, n_channels) "
                            f"with n_channels={expected_str} for len(contact_depths)={n_depths}; "
                            f"got {arr.shape}."
                        )
        unsupported = _unsupported_non_none_attrs(trial, _KNOWN_VIEW_ATTRS)
        if unsupported:
            raise ValueError(
                f"Trial {idx} has unsupported non-None field(s): {unsupported}"
            )
    if trials_obj is not None:
        unsupported_trials = _unsupported_non_none_attrs(trials_obj, _KNOWN_TRIALS_ATTRS)
        if unsupported_trials:
            raise ValueError(
                f"Trials container has unsupported non-None field(s): {unsupported_trials}"
            )
    return ref_level


def _resolve_series_unit(
    field_name: str, field_level: str | None, metadata: Any
) -> str:
    if isinstance(metadata, Mapping):
        explicit = metadata.get(f"{field_name}_unit")
        if isinstance(explicit, str) and explicit.strip():
            return explicit.strip()
        if field_name == "sources" and isinstance(metadata.get("source_contract"), Mapping):
            sc = metadata["source_contract"]
            sc_unit = sc.get("unit") or sc.get("units")
            if isinstance(sc_unit, str) and sc_unit.strip():
                return sc_unit.strip()
    if field_name in _DECLARED_UNIT_SERIES_FIELDS:
        raise UndeclaredUnitError(
            f"metadata['{field_name}_unit'] must be a non-empty string when {field_name!r} is present."
        )
    if field_name in _PROXY_FIELDS:
        assert field_level is not None
        return field_level
    if field_name == "V_m":
        import warnings

        warnings.warn(
            "V_m lacks metadata['V_m_unit']; writing with unit='RELATIVE_PROXY'.",
            UserWarning,
            stacklevel=3,
        )
        return "RELATIVE_PROXY"
    return "RELATIVE_PROXY"


def _concat_series_arrays(trial_views: list[Any], field_name: str) -> np.ndarray | None:
    arrays = [getattr(v, field_name, None) for v in trial_views]
    present = [a for a in arrays if a is not None]
    if not present:
        return None
    if len(present) != len(arrays):
        raise ValueError(f"Field {field_name!r} is present in some trials and missing in others.")
    converted: list[np.ndarray] = []
    for idx, (trial, raw_arr) in enumerate(zip(trial_views, present)):
        arr = np.asarray(raw_arr, dtype=np.float64)
        if arr.ndim == 0:
            raise ValueError(f"Trial {idx} field {field_name!r} must be at least 1-D")
        t_steps = getattr(trial, "n_steps", None)
        if t_steps is not None and int(t_steps) > 0 and arr.shape[0] != int(t_steps):
            raise ValueError(
                f"Trial {idx} field {field_name!r} length {arr.shape[0]} != n_steps {int(t_steps)}"
            )
        if converted and arr.shape[1:] != converted[0].shape[1:]:
            raise ValueError(
                f"Trial {idx} field {field_name!r} trailing shape {arr.shape[1:]} != {converted[0].shape[1:]}"
            )
        converted.append(arr)
    merged = converted[0] if len(converted) == 1 else np.concatenate(converted, axis=0)
    if not np.all(np.isfinite(merged)):
        raise ValueError(f"Field {field_name!r} must contain only finite values.")
    return merged


def _add_continuous_series(
    nwb: NWBFile,
    ref_view: Any,
    trial_views: list[Any],
    fs_hz: float,
    starting_time_s: float,
    field_level: str | None,
) -> list[tuple[str, str, np.ndarray]]:
    metadata = getattr(ref_view, "metadata", None)
    written: list[tuple[str, str, np.ndarray]] = []
    for field_name in (*_PROXY_FIELDS, *_OPTIONAL_SERIES_FIELDS):
        data = _concat_series_arrays(trial_views, field_name)
        if data is None:
            continue
        unit = _resolve_series_unit(field_name, field_level, metadata)
        ts = TimeSeries(
            name=field_name,
            data=data,
            unit=unit,
            rate=fs_hz,
            starting_time=starting_time_s,
            description=f"Simulation view {field_name}",
        )
        nwb.add_acquisition(ts)
        written.append((field_name, unit, data))
    return written


def _iter_unit_spikes(spike_times_s: Any) -> list[tuple[int, np.ndarray]]:
    if spike_times_s is None:
        return []
    if isinstance(spike_times_s, Mapping):
        items = list(spike_times_s.items())
        return [(int(k), np.asarray(v, dtype=np.float64).ravel()) for k, v in items]
    if isinstance(spike_times_s, np.ndarray) and spike_times_s.ndim == 1:
        return [(0, np.asarray(spike_times_s, dtype=np.float64).ravel())]
    return [
        (idx, np.asarray(arr, dtype=np.float64).ravel())
        for idx, arr in enumerate(spike_times_s)
    ]


def _trial_duration_s(
    trial: Any, fallback_dt_ms: float, fallback_n_steps: int, *, expected_fs_hz: float | None = None
) -> float:
    dt_ms = float(getattr(trial, "dt_ms", fallback_dt_ms))
    n_steps = int(getattr(trial, "n_steps", fallback_n_steps))
    if not np.isfinite(dt_ms) or dt_ms <= 0.0:
        raise ValueError(f"dt_ms must be finite and > 0, got {dt_ms!r}")
    if expected_fs_hz is not None and not np.isclose(dt_ms, 1000.0 / expected_fs_hz, rtol=1e-6, atol=0.0):
        raise ValueError(f"dt_ms ({dt_ms}) does not match 1000.0 / fs_hz ({1000.0 / expected_fs_hz})")
    if n_steps <= 0:
        raise ValueError(f"n_steps must be > 0, got {n_steps!r}")
    return n_steps * (dt_ms / 1000.0)


def _collect_shifted_spikes(
    trial_views: list[Any],
    has_trials: bool,
    fallback_dt_ms: float,
    fallback_n_steps: int,
) -> dict[int, list[np.ndarray]]:
    by_unit: dict[int, list[np.ndarray]] = {}
    offset_s = 0.0
    for trial in trial_views:
        t0_s = float(getattr(trial, "t0_s", 0.0) or 0.0)
        shift_s = (offset_s - t0_s) if has_trials else 0.0
        for uid, times in _iter_unit_spikes(getattr(trial, "spike_times_s", None)):
            if not np.all(np.isfinite(times)):
                raise ValueError(f"Unit {uid} spike_times_s contains non-finite values.")
            by_unit.setdefault(uid, []).append(times + shift_s)
        if has_trials:
            offset_s += _trial_duration_s(
                trial, fallback_dt_ms, fallback_n_steps, expected_fs_hz=1000.0 / fallback_dt_ms
            )
    return by_unit


_RESERVED_UNIT_COLS = frozenset({"id", "spike_times", "obs_intervals", "electrodes", "waveform_mean", "waveform_sd"})


def _extract_unit_metadata_columns(
    neuron_metadata: Any,
) -> tuple[dict[str, list[Any]], int | None]:
    if neuron_metadata is None:
        return {}, None
    cols: dict[str, list[Any]] = {}
    inferred_len: int | None = None
    if isinstance(neuron_metadata, Mapping):
        for key, vals in neuron_metadata.items():
            name = str(key)
            if name in _RESERVED_UNIT_COLS:
                continue
            if isinstance(vals, Sequence) and not isinstance(vals, (str, bytes)):
                if inferred_len is None:
                    inferred_len = len(vals)
                if len(vals) == inferred_len:
                    cols[name] = [_to_jsonable(v) for v in vals]
            elif isinstance(vals, np.ndarray) and vals.ndim >= 1:
                if inferred_len is None:
                    inferred_len = int(vals.shape[0])
                if vals.shape[0] == inferred_len:
                    cols[name] = [_to_jsonable(v) for v in vals]
    elif (
        isinstance(neuron_metadata, Sequence)
        and not isinstance(neuron_metadata, (str, bytes))
        and len(neuron_metadata) > 0
        and all(isinstance(row, Mapping) for row in neuron_metadata)
    ):
        inferred_len = len(neuron_metadata)
        all_keys: list[str] = []
        for row in neuron_metadata:
            for key in row:
                skey = str(key)
                if skey not in _RESERVED_UNIT_COLS and skey not in all_keys:
                    all_keys.append(skey)
        for key in all_keys:
            cols[key] = [_to_jsonable(row.get(key)) for row in neuron_metadata]
    for name, vals in list(cols.items()):
        cols[name] = [
            v if isinstance(v, (bool, int, float, str)) else json.dumps(v, sort_keys=True)
            for v in vals
        ]
    return cols, inferred_len


def _add_units(
    nwb: NWBFile,
    ref_view: Any,
    trial_views: list[Any],
    has_trials: bool,
    fallback_dt_ms: float,
    fallback_n_steps: int,
) -> None:
    by_unit = _collect_shifted_spikes(
        trial_views, has_trials, fallback_dt_ms, fallback_n_steps
    )
    if not by_unit:
        return
    unit_items = sorted(by_unit.items(), key=lambda kv: int(kv[0]))
    extra_cols, meta_len = _extract_unit_metadata_columns(
        getattr(ref_view, "neuron_metadata", None)
    )
    if meta_len is not None:
        for uid, _ in unit_items:
            if int(uid) < 0 or int(uid) >= meta_len:
                raise ValueError(
                    f"Unit id {uid} is out of bounds for neuron_metadata of length {meta_len}"
                )
    for col_name in extra_cols:
        nwb.add_unit_column(name=col_name, description=f"Neuron metadata: {col_name}")
    for uid, chunks in unit_items:
        merged = np.sort(np.concatenate(chunks) if len(chunks) > 1 else chunks[0]).astype(
            np.float64
        )
        kwargs = {col_name: vals[int(uid)] for col_name, vals in extra_cols.items()}
        nwb.add_unit(id=int(uid), spike_times=merged, **kwargs)


def _add_trials_table(
    nwb: NWBFile,
    trial_views: list[Any],
    trials_obj: Any | None,
    fallback_dt_ms: float,
    fallback_n_steps: int,
) -> None:
    nwb.add_trial_column(name="trial_id", description="Simulation trial identifier")
    nwb.add_trial_column(name="condition_label", description="Simulation trial condition label")

    raw_ids = list(getattr(trials_obj, "trial_ids", range(len(trial_views))))
    raw_labels = list(getattr(trials_obj, "condition_labels", [""] * len(trial_views)))
    all_int_ids = all(
        isinstance(tid, (int, np.integer)) and not isinstance(tid, bool)
        for tid in raw_ids
    )

    offset_s = 0.0
    for idx, trial in enumerate(trial_views):
        dur_s = _trial_duration_s(trial, fallback_dt_ms, fallback_n_steps)
        tid = int(raw_ids[idx]) if all_int_ids else str(raw_ids[idx])
        label = str(raw_labels[idx]) if idx < len(raw_labels) else ""
        nwb.add_trial(
            start_time=offset_s,
            stop_time=offset_s + dur_s,
            trial_id=tid,
            condition_label=label,
        )
        offset_s += dur_s


def _resolve_session_start_time(
    session_start_time: datetime | None, metadata: Any
) -> datetime:
    candidate: Any = session_start_time
    if candidate is None and isinstance(metadata, Mapping) and "session_start_time" in metadata:
        candidate = metadata["session_start_time"]
    if candidate is None:
        return datetime(1970, 1, 1, tzinfo=timezone.utc)
    if isinstance(candidate, str):
        candidate = datetime.fromisoformat(candidate)
    if not isinstance(candidate, datetime):
        raise ValueError(
            f"session_start_time must be a timezone-aware datetime, got {type(candidate).__name__}"
        )
    if candidate.tzinfo is None or candidate.tzinfo.utcoffset(candidate) is None:
        raise ValueError("session_start_time must be timezone-aware")
    return candidate


def write_simulation_view_nwb(
    view: SimulationViewLike | SimulationTrialsLike,
    *,
    dst: str | Path,
    session_description: str = "SYNTHETIC: simulation view",
    identifier: str | None = None,
    trials: SimulationTrialsLike | Sequence[SimulationViewLike] | None = None,
    session_start_time: datetime | None = None,
    overwrite: bool = False,
    verify: bool = True,
) -> MutationReport:
    """Convert a simulation view or trial collection to NWB and persist via :func:`jnwb.write_nwb`.

    Continuous proxies (``lfp_proxy``, ``csd_proxy``, ``phi_e_proxy``), membrane
    potential (``V_m``), ``sources``, and declared-unit multi-compartment fields
    (``V_d``, ``I_ax_solved``, ``I_ax_raw``, ``I_ax_active``, ``I_reset``, ``q``) are
    written strictly as ``pynwb.TimeSeries`` (never ``ElectricalSeries``), without
    creating ``nwb.electrodes``.

    Parameters
    ----------
    view : SimulationViewLike or SimulationTrialsLike
        Single simulation view or trial-grouped collection of views.
    dst : str or Path
        Destination ``.nwb`` file path.
    session_description : str, default "SYNTHETIC: simulation view"
        Session description; prefixed with ``"SYNTHETIC: "`` if not already prefixed.
    identifier : str or None, optional
        NWB session identifier; derived deterministically via SHA-256 when ``None``.
    trials : SimulationTrialsLike or Sequence[SimulationViewLike], optional
        Optional trial collection when ``view`` is a single view.
    session_start_time : datetime or None, optional
        Explicit timezone-aware NWB ``session_start_time``.
    overwrite : bool, default False
        Allow overwriting an existing file at ``dst``.
    verify : bool, default True
        Run :func:`jnwb.verify_nwb` after writing.

    Returns
    -------
    MutationReport
        Report returned by :func:`jnwb.write_nwb`.

    Raises
    ------
    TypeError
        If an input has an invalid type.
    ValueError
        If dimensions, timestamps, sampling rate, or metadata values are invalid.
    UndeclaredUnitError
        If any proxy array is present and ``field_level`` is missing or empty.
    MissingRequiredNWBFieldError
        If a required NWB field is empty.
    FileExistsError
        If ``dst`` exists and ``overwrite`` is False.
    NWBMutationError
        If the built NWBFile fails schema validation.
    NWBVerificationError
        If ``verify`` is True and post-write verification fails.
    """
    ref_view, trial_views, trials_obj = _resolve_views(view, trials)
    fs_hz = require_positive_fs(getattr(ref_view, "fs_hz", None), "write_simulation_view_nwb")
    raw_dt = getattr(ref_view, "dt_ms", 1000.0 / fs_hz)
    if raw_dt is None:
        raise ValueError("write_simulation_view_nwb: dt_ms must not be None")
    fallback_dt_ms = float(raw_dt)
    if not (np.isfinite(fallback_dt_ms) and fallback_dt_ms > 0):
        raise ValueError(
            f"write_simulation_view_nwb: dt_ms must be finite and positive; got {raw_dt!r}"
        )
    fallback_n_steps = int(getattr(ref_view, "n_steps", 0) or 0)
    has_trials = trials_obj is not None or len(trial_views) > 1 or trials is not None

    t0_val = 0.0
    if not has_trials:
        raw_t0 = getattr(ref_view, "t0_s", 0.0)
        t0_val = 0.0 if raw_t0 is None else float(raw_t0)
        if not np.isfinite(t0_val):
            raise ValueError(f"write_simulation_view_nwb: t0_s must be finite; got {raw_t0!r}")

    norm_desc = _normalize_session_description(session_description)
    field_level = _validate_trial_views(ref_view, trial_views, trials_obj, fs_hz)
    notes_payload = _build_notes_payload(
        ref_view, view, trial_views, trials_obj=trials_obj, has_trials=has_trials
    )
    resolved_start = _resolve_session_start_time(
        session_start_time, getattr(ref_view, "metadata", None)
    )

    if identifier is None:
        resolved_id = _deterministic_identifier(
            norm_desc, notes_payload, trial_views, trials_obj, resolved_start
        )
    elif isinstance(identifier, str) and identifier.strip():
        resolved_id = identifier
    else:
        raise ValueError("identifier must be a non-empty string when provided.")

    nwb = NWBFile(
        session_description=norm_desc,
        identifier=resolved_id,
        session_start_time=resolved_start,
        notes=json.dumps(notes_payload, sort_keys=True),
    )

    starting_time_s = 0.0 if has_trials else t0_val
    expected_series = _add_continuous_series(
        nwb, ref_view, trial_views, fs_hz, starting_time_s, field_level
    )
    _add_units(nwb, ref_view, trial_views, has_trials, fallback_dt_ms, fallback_n_steps)
    if has_trials:
        _add_trials_table(nwb, trial_views, trials_obj, fallback_dt_ms, fallback_n_steps)

    report = write_nwb(nwb, dst=dst, overwrite=overwrite, verify=verify)
    if verify:
        with NWBHDF5IO(str(dst), "r") as io:
            read_nwb = io.read()
            for name, unit, data in expected_series:
                if name not in read_nwb.acquisition:
                    raise ValueError(f"Round-trip verification failed: missing acquisition {name!r}")
                ts = read_nwb.acquisition[name]
                if ts.unit != unit:
                    raise ValueError(
                        f"Round-trip verification failed for {name!r}: unit {ts.unit!r} != {unit!r}"
                    )
                if not np.allclose(ts.data[:], data, rtol=1e-12, atol=0.0):
                    raise ValueError(f"Round-trip verification failed for {name!r}: data mismatch")
            read_notes = json.loads(read_nwb.notes)
            if "batch_id" in notes_payload and read_notes.get("batch_id") != notes_payload["batch_id"]:
                raise ValueError("Round-trip verification failed: batch_id mismatch")
            if (
                "trials_metadata" in notes_payload
                and read_notes.get("trials_metadata") != notes_payload["trials_metadata"]
            ):
                raise ValueError("Round-trip verification failed: trials_metadata mismatch")
            if has_trials and (read_nwb.trials is None or len(read_nwb.trials) != len(trial_views)):
                raise ValueError("Round-trip verification failed: trials table count mismatch")
    return report
