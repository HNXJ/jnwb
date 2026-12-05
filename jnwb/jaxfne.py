"""Bridge from duck-typed simulation views to validated NWB files.

Converts single-run or trial-grouped simulation views into ``pynwb.NWBFile``
objects using ``TimeSeries`` containers for continuous proxies and ``units`` /
``trials`` tables for spikes and trial intervals, persisted via
:func:`jnwb.write_nwb`.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

import numpy as np
from pynwb import NWBFile, TimeSeries

from jnwb._units import require_positive_fs
from jnwb.nwb_write import MutationReport, UndeclaredUnitError, write_nwb

__all__ = [
    "SimulationViewLike",
    "SimulationTrialsLike",
    "write_simulation_view_nwb",
]

_PROXY_FIELDS = ("lfp_proxy", "csd_proxy", "phi_e_proxy")
_OPTIONAL_SERIES_FIELDS = ("V_m", "sources")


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


def _build_notes_payload(ref_view: Any) -> dict[str, Any]:
    return {
        "synthetic": True,
        "field_level": getattr(ref_view, "field_level", None),
        "dt_ms": _to_jsonable(getattr(ref_view, "dt_ms", None)),
        "fs_hz": _to_jsonable(getattr(ref_view, "fs_hz", None)),
        "representation": _to_jsonable(getattr(ref_view, "representation", None)),
        "contact_depths": _format_contact_depths(getattr(ref_view, "contact_depths", None)),
        "field_calibration": _to_jsonable(getattr(ref_view, "field_calibration", None)),
        "neuron_metadata": _to_jsonable(getattr(ref_view, "neuron_metadata", None)),
        "metadata": _to_jsonable(getattr(ref_view, "metadata", None)),
    }


def _deterministic_identifier(
    session_description: str,
    notes_payload: dict[str, Any],
    trial_views: list[Any],
    trials_obj: Any | None,
) -> str:
    summary = {
        "session_description": session_description,
        "notes": notes_payload,
        "n_trials": len(trial_views),
        "trial_ids": _to_jsonable(getattr(trials_obj, "trial_ids", None)) if trials_obj else None,
        "condition_labels": (
            _to_jsonable(getattr(trials_obj, "condition_labels", None)) if trials_obj else None
        ),
        "n_steps": [_to_jsonable(getattr(v, "n_steps", None)) for v in trial_views],
    }
    encoded = json.dumps(summary, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(encoded).hexdigest()[:24]
    return f"simview-{digest}"


def _validate_field_level(ref_view: Any, trial_views: list[Any]) -> str | None:
    field_level = getattr(ref_view, "field_level", None)
    has_proxy = any(
        getattr(v, field, None) is not None
        for v in trial_views
        for field in _PROXY_FIELDS
    )
    if has_proxy and (not isinstance(field_level, str) or not field_level.strip()):
        raise UndeclaredUnitError(
            "field_level must be a non-empty string when any proxy array "
            "(lfp_proxy, csd_proxy, phi_e_proxy) is present."
        )
    return field_level.strip() if isinstance(field_level, str) and field_level.strip() else None


def _resolve_series_unit(
    field_name: str, field_level: str | None, metadata: Any
) -> str:
    if field_name in _PROXY_FIELDS:
        assert field_level is not None
        return field_level
    if field_name == "V_m":
        meta_unit = metadata.get("V_m_unit") if isinstance(metadata, Mapping) else None
        return str(meta_unit or field_level or "RELATIVE_PROXY")
    return "RELATIVE_PROXY"


def _concat_series_arrays(trial_views: list[Any], field_name: str) -> np.ndarray | None:
    arrays = [getattr(v, field_name, None) for v in trial_views]
    present = [a for a in arrays if a is not None]
    if not present:
        return None
    if len(present) != len(arrays):
        raise ValueError(f"Field {field_name!r} is present in some trials and missing in others.")
    converted = [np.asarray(a, dtype=np.float64) for a in present]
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
) -> None:
    metadata = getattr(ref_view, "metadata", None)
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


def _trial_duration_s(trial: Any, fallback_dt_ms: float, fallback_n_steps: int) -> float:
    dt_ms = float(getattr(trial, "dt_ms", fallback_dt_ms))
    n_steps = int(getattr(trial, "n_steps", fallback_n_steps))
    if not np.isfinite(dt_ms) or dt_ms <= 0.0:
        raise ValueError(f"dt_ms must be finite and > 0, got {dt_ms!r}")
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
            offset_s += _trial_duration_s(trial, fallback_dt_ms, fallback_n_steps)
    return by_unit


def _add_units(
    nwb: NWBFile,
    trial_views: list[Any],
    has_trials: bool,
    fallback_dt_ms: float,
    fallback_n_steps: int,
) -> None:
    by_unit = _collect_shifted_spikes(
        trial_views, has_trials, fallback_dt_ms, fallback_n_steps
    )
    for uid, chunks in by_unit.items():
        merged = np.sort(np.concatenate(chunks) if len(chunks) > 1 else chunks[0]).astype(
            np.float64
        )
        nwb.add_unit(id=int(uid), spike_times=merged)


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


def write_simulation_view_nwb(
    view: SimulationViewLike | SimulationTrialsLike,
    *,
    dst: str | Path,
    session_description: str = "SYNTHETIC: simulation view",
    identifier: str | None = None,
    trials: SimulationTrialsLike | Sequence[SimulationViewLike] | None = None,
    overwrite: bool = False,
    verify: bool = True,
) -> MutationReport:
    """Convert a simulation view or trial collection to NWB and persist via :func:`jnwb.write_nwb`.

    Continuous proxies (``lfp_proxy``, ``csd_proxy``, ``phi_e_proxy``), membrane
    potential (``V_m``), and ``sources`` are written strictly as
    ``pynwb.TimeSeries`` (never ``ElectricalSeries``), without creating
    ``nwb.electrodes``.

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
    fallback_dt_ms = float(getattr(ref_view, "dt_ms", 1000.0 / fs_hz))
    fallback_n_steps = int(getattr(ref_view, "n_steps", 0) or 0)
    has_trials = trials_obj is not None or len(trial_views) > 1 or trials is not None

    norm_desc = _normalize_session_description(session_description)
    field_level = _validate_field_level(ref_view, trial_views)
    notes_payload = _build_notes_payload(ref_view)

    if identifier is None:
        resolved_id = _deterministic_identifier(norm_desc, notes_payload, trial_views, trials_obj)
    elif isinstance(identifier, str) and identifier.strip():
        resolved_id = identifier
    else:
        raise ValueError("identifier must be a non-empty string when provided.")

    nwb = NWBFile(
        session_description=norm_desc,
        identifier=resolved_id,
        session_start_time=datetime(1970, 1, 1, tzinfo=timezone.utc),
        notes=json.dumps(notes_payload, sort_keys=True),
    )

    starting_time_s = 0.0 if has_trials else float(getattr(ref_view, "t0_s", 0.0) or 0.0)
    _add_continuous_series(nwb, ref_view, trial_views, fs_hz, starting_time_s, field_level)
    _add_units(nwb, trial_views, has_trials, fallback_dt_ms, fallback_n_steps)
    if has_trials:
        _add_trials_table(nwb, trial_views, trials_obj, fallback_dt_ms, fallback_n_steps)

    return write_nwb(nwb, dst=dst, overwrite=overwrite, verify=verify)
