"""Empirical target extraction, scoring, and multi-alpha AGSDR fitting for ``jnwb.jaxfne``.

Strictly duck-typed with zero imports of ``jaxfne``. Spikes and LFP remain strictly
separated (``signal_class="spikes"`` vs ``signal_class="lfp"``), and uncalibrated
``RELATIVE_PROXY`` fields refuse amplitude-level losses.
"""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, is_dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
from pynwb import NWBHDF5IO

from jnwb._bins import bin_edges, check_bin_label, refuse_nonfinite_times, whole_bin_count
from jnwb._rng import recorded_rng
from jnwb._units import require_positive_fs
from jnwb.spectral import CANONICAL_BANDS, compute_psd, spectral_tilt
from jnwb.spiking import SpikeTrainsCSR, _count_fano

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
_ALL_SERIES_FIELDS = (*_PROXY_FIELDS, *_OPTIONAL_SERIES_FIELDS)

_DEFAULT_ALPHA_LEVELS = (0.2, 0.4, 0.65, 0.85)
_LOG_EPS = 1e-30
_CANONICAL_VOLT_UNITS = {
    "v": "V",
    "volt": "V",
    "volts": "V",
    "mv": "mV",
    "millivolt": "mV",
    "millivolts": "mV",
    "uv": "uV",
    "microvolt": "uV",
    "microvolts": "uV",
}


def _readonly_array(x: Any) -> np.ndarray | None:
    if x is None:
        return None
    arr = np.array(x, copy=True)
    arr.setflags(write=False)
    return arr


def _json_safe(obj: Any) -> Any:
    if obj is None or isinstance(obj, (bool, int, float, str)):
        if isinstance(obj, float) and not math.isfinite(obj):
            return None
        return obj
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        val = float(obj)
        return val if math.isfinite(val) else None
    if isinstance(obj, np.ndarray):
        return _json_safe(obj.tolist())
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, Mapping):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return str(obj)


@dataclass(frozen=True)
class SimulationView:
    """Read-only duck-typed simulation view matching :class:`SimulationViewLike`."""

    fs_hz: float
    dt_ms: float
    t0_s: float
    n_steps: int
    spike_times_s: tuple[np.ndarray, ...]
    V_m: np.ndarray | None = None
    sources: np.ndarray | None = None
    lfp_proxy: np.ndarray | None = None
    csd_proxy: np.ndarray | None = None
    phi_e_proxy: np.ndarray | None = None
    contact_depths: np.ndarray | None = None
    field_level: str | None = None
    field_calibration: Any = None
    representation: Any = None
    neuron_metadata: Any = None
    metadata: dict[str, Any] = field(default_factory=dict)
    V_d: np.ndarray | None = None
    I_ax_solved: np.ndarray | None = None
    I_ax_raw: np.ndarray | None = None
    I_ax_active: np.ndarray | None = None
    I_reset: np.ndarray | None = None
    q: np.ndarray | None = None

    def __post_init__(self) -> None:
        frozen_spikes = tuple(_readonly_array(np.asarray(st, dtype=np.float64).ravel()) for st in self.spike_times_s)
        object.__setattr__(self, "spike_times_s", frozen_spikes)
        for name in (
            "V_m",
            "sources",
            "lfp_proxy",
            "csd_proxy",
            "phi_e_proxy",
            "contact_depths",
            "V_d",
            "I_ax_solved",
            "I_ax_raw",
            "I_ax_active",
            "I_reset",
            "q",
        ):
            val = getattr(self, name)
            if val is not None:
                object.__setattr__(self, name, _readonly_array(val))

    @property
    def time_s(self) -> np.ndarray:
        """Sample times in seconds (float64), rebuilt from ``t0_s`` and ``dt_ms``."""
        return self.t0_s + np.arange(self.n_steps, dtype=np.float64) * (self.dt_ms / 1000.0)


def _parse_nwb_notes(nwb: Any) -> dict[str, Any]:
    notes_raw = getattr(nwb, "notes", None)
    if not (isinstance(notes_raw, str) and notes_raw.strip()):
        return {}
    try:
        parsed = json.loads(notes_raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"read_simulation_view_nwb: corrupt JSON in nwb.notes: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError(
            f"read_simulation_view_nwb: nwb.notes must decode to a JSON object, got {type(parsed).__name__}."
        )
    return parsed


def _read_nwb_acquisitions(nwb: Any) -> tuple[dict[str, np.ndarray | None], dict[str, str], float | None, float, int | None, bool]:
    series_map: dict[str, np.ndarray | None] = {name: None for name in _ALL_SERIES_FIELDS}
    series_units: dict[str, str] = {}
    fs_hz: float | None = None
    t0_s = 0.0
    n_steps: int | None = None
    saw_starting_time = False
    acq = getattr(nwb, "acquisition", {}) or {}
    for name in _ALL_SERIES_FIELDS:
        if name not in acq:
            continue
        ts = acq[name]
        data = np.asarray(ts.data[:], dtype=np.float64)
        data.setflags(write=False)
        series_map[name] = data
        if getattr(ts, "unit", None):
            series_units[f"{name}_unit"] = str(ts.unit)
        if fs_hz is None and getattr(ts, "rate", None) is not None:
            fs_hz = float(ts.rate)
        if getattr(ts, "starting_time", None) is not None:
            saw_starting_time = True
            if n_steps is None:
                t0_s = float(ts.starting_time)
        if n_steps is None and data.ndim >= 1:
            n_steps = int(data.shape[0])
    return series_map, series_units, fs_hz, t0_s, n_steps, saw_starting_time


def _read_nwb_trials(nwb: Any) -> list[dict[str, Any]] | None:
    trials_table = getattr(nwb, "trials", None)
    if trials_table is None or len(trials_table) == 0:
        return None
    trial_cols = list(trials_table.colnames)
    return [
        {str(col): _json_safe(trials_table[col][ti]) for col in trial_cols}
        for ti in range(len(trials_table))
    ]


def _read_nwb_units(nwb: Any, neuron_metadata: Any) -> tuple[tuple[np.ndarray, ...], list[int] | None, Any]:
    units = getattr(nwb, "units", None)
    if units is None or len(units) == 0:
        return (), None, neuron_metadata
    unit_ids_list = [int(u) for u in units.id[:]] if hasattr(units, "id") and units.id is not None else None
    spike_times_list: list[np.ndarray] = []
    for idx in range(len(units)):
        st = np.asarray(units["spike_times"][idx], dtype=np.float64).ravel()
        st.setflags(write=False)
        spike_times_list.append(st)
    if neuron_metadata is None:
        extra_cols = [
            c
            for c in units.colnames
            if c not in ("spike_times", "obs_intervals", "electrodes", "waveform_mean", "waveform_sd")
        ]
        if extra_cols:
            neuron_metadata = {c: list(units[c][:]) for c in extra_cols}
    return tuple(spike_times_list), unit_ids_list, neuron_metadata


def _extract_simulation_view(nwb: Any) -> SimulationView:
    notes = _parse_nwb_notes(nwb)
    series_map, series_units, fs_hz, t0_s, n_steps, saw_starting_time = _read_nwb_acquisitions(nwb)
    if fs_hz is None and notes.get("fs_hz") is not None:
        fs_hz = float(notes["fs_hz"])
    if fs_hz is None and notes.get("dt_ms") is not None:
        fs_hz = 1000.0 / float(notes["dt_ms"])
    if fs_hz is None:
        raise ValueError("read_simulation_view_nwb: could not determine fs_hz from NWB acquisitions or notes.")
    fs_hz = require_positive_fs(fs_hz, "read_simulation_view_nwb")
    dt_ms = float(notes["dt_ms"]) if notes.get("dt_ms") is not None else 1000.0 / fs_hz
    if n_steps is None and notes.get("n_steps") is not None:
        n_steps = int(notes["n_steps"])
    if not saw_starting_time and notes.get("t0_s") is not None:
        t0_s = float(notes["t0_s"])

    spike_times_s, unit_ids_list, neuron_metadata = _read_nwb_units(nwb, notes.get("neuron_metadata"))
    if n_steps is None:
        if spike_times_s:
            max_t = max((float(s.max()) for s in spike_times_s if s.size), default=0.0)
            n_steps = max(1, int(math.ceil((max_t - t0_s) * fs_hz)) + 1)
        else:
            n_steps = 0

    contact_depths_raw = notes.get("contact_depths")
    contact_depths = _readonly_array(
        np.asarray(contact_depths_raw, dtype=np.float64) if contact_depths_raw is not None else None
    )
    metadata: dict[str, Any] = dict(notes["metadata"]) if isinstance(notes.get("metadata"), Mapping) else {}
    for k, v in series_units.items():
        metadata.setdefault(k, v)
    if unit_ids_list is not None:
        metadata.setdefault("unit_ids", unit_ids_list)
    trials_rows = _read_nwb_trials(nwb)
    if trials_rows is not None:
        metadata.setdefault("trials", trials_rows)

    return SimulationView(
        fs_hz=fs_hz,
        dt_ms=dt_ms,
        t0_s=t0_s,
        n_steps=int(n_steps),
        spike_times_s=spike_times_s,
        V_m=series_map["V_m"],
        sources=series_map["sources"],
        lfp_proxy=series_map["lfp_proxy"],
        csd_proxy=series_map["csd_proxy"],
        phi_e_proxy=series_map["phi_e_proxy"],
        contact_depths=contact_depths,
        field_level=notes.get("field_level"),
        field_calibration=notes.get("field_calibration"),
        representation=notes.get("representation"),
        neuron_metadata=neuron_metadata,
        metadata=metadata,
        V_d=series_map["V_d"],
        I_ax_solved=series_map["I_ax_solved"],
        I_ax_raw=series_map["I_ax_raw"],
        I_ax_active=series_map["I_ax_active"],
        I_reset=series_map["I_reset"],
        q=series_map["q"],
    )


def read_simulation_view_nwb(path_or_nwb: str | Path | Any) -> SimulationView:
    """Read a simulation-view NWB file produced by :func:`write_simulation_view_nwb`.

    Restores continuous ``TimeSeries`` acquisitions, ``units/spike_times``, unit
    metadata columns, and JSON ``notes`` metadata into an immutable
    :class:`SimulationView`.

    Raises:
        FileNotFoundError: If ``path_or_nwb`` is a path that does not exist.
        ValueError: If required sampling metadata cannot be inferred.
    """
    if isinstance(path_or_nwb, (str, Path)):
        p = Path(path_or_nwb)
        if not p.exists():
            raise FileNotFoundError(f"read_simulation_view_nwb: file not found: {p}")
        with NWBHDF5IO(str(p), "r") as io:
            return _extract_simulation_view(io.read())
    return _extract_simulation_view(path_or_nwb)


@dataclass(frozen=True)
class RasterTarget:
    """Summary statistics extracted from spike trains for AGSDR raster fitting."""

    psth_hz: np.ndarray
    bin_centers_s: np.ndarray
    window_s: tuple[float, float]
    bin_ms: float
    unit_rates_hz: np.ndarray
    raster_counts: np.ndarray
    fano_factor: float
    cv_isi: float
    n_units: int
    n_trials: int
    label: str = "center"
    signal_class: str = "spikes"

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(
            {
                "signal_class": self.signal_class,
                "window_s": list(self.window_s),
                "bin_ms": self.bin_ms,
                "label": self.label,
                "n_units": self.n_units,
                "n_trials": self.n_trials,
                "psth_hz": self.psth_hz,
                "bin_centers_s": self.bin_centers_s,
                "unit_rates_hz": self.unit_rates_hz,
                "fano_factor": self.fano_factor,
                "cv_isi": self.cv_isi,
            }
        )


@dataclass(frozen=True)
class LFPTarget:
    """Spectral and waveform summary statistics for gain-invariant LFP fitting."""

    freqs_hz: np.ndarray
    psd: np.ndarray
    rel_log_psd: np.ndarray
    band_powers: dict[str, float]
    band_ratios: dict[str, float]
    aperiodic_slope: float
    z_waveform: np.ndarray
    fs_hz: float
    freq_range_hz: tuple[float, float]
    bands_hz: dict[str, tuple[float, float]]
    contact_depths_um: np.ndarray | None = None
    unit: str = "V"
    nperseg: int | None = None
    signal_class: str = "lfp"

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(
            {
                "signal_class": self.signal_class,
                "fs_hz": self.fs_hz,
                "freq_range_hz": list(self.freq_range_hz),
                "bands_hz": {k: list(v) for k, v in self.bands_hz.items()},
                "unit": self.unit,
                "nperseg": self.nperseg,
                "band_powers": self.band_powers,
                "band_ratios": self.band_ratios,
                "aperiodic_slope": self.aperiodic_slope,
            }
        )


@dataclass(frozen=True)
class FitEvaluation:
    """Result of scoring one simulated modality against its empirical target."""

    loss: float
    components: dict[str, float]
    signal_class: str
    field_level: str | None = None
    amplitude_loss_used: bool = False
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(
            {
                "loss": self.loss,
                "components": self.components,
                "signal_class": self.signal_class,
                "field_level": self.field_level,
                "amplitude_loss_used": self.amplitude_loss_used,
                "diagnostics": self.diagnostics,
            }
        )


@dataclass(frozen=True)
class AGSDRAlphaRun:
    """Optimization trace for a single AGSDR ``alpha`` step-size level."""

    alpha: float
    best_parameters: dict[str, float]
    best_loss: float
    history: tuple[dict[str, Any], ...]
    best_evaluation: FitEvaluation | None
    n_evals: int
    seed_entropy: int

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(
            {
                "alpha": self.alpha,
                "best_parameters": self.best_parameters,
                "best_loss": self.best_loss,
                "n_evals": self.n_evals,
                "seed_entropy": self.seed_entropy,
                "history": list(self.history),
                "best_evaluation": None if self.best_evaluation is None else self.best_evaluation.to_dict(),
            }
        )


@dataclass(frozen=True)
class AGSDRFitResult:
    """Result of a multi-``alpha`` AGSDR fit with optional random-search null baseline."""

    best_alpha: float
    best_parameters: dict[str, float]
    best_loss: float
    alpha_runs: tuple[AGSDRAlphaRun, ...]
    random_null_best_loss: float | None
    improvement_vs_null: float | None
    best_evaluation: FitEvaluation | None
    signal_class: str
    rng_seed_entropy: int
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(
            {
                "best_alpha": self.best_alpha,
                "best_parameters": self.best_parameters,
                "best_loss": self.best_loss,
                "random_null_best_loss": self.random_null_best_loss,
                "improvement_vs_null": self.improvement_vs_null,
                "signal_class": self.signal_class,
                "rng_seed_entropy": self.rng_seed_entropy,
                "alpha_runs": [r.to_dict() for r in self.alpha_runs],
                "best_evaluation": None if self.best_evaluation is None else self.best_evaluation.to_dict(),
                "diagnostics": self.diagnostics,
            }
        )


def _coerce_spike_csr(spikes_or_nwb: Any, unit_ids: Sequence[Any] | None = None) -> SpikeTrainsCSR:
    if isinstance(spikes_or_nwb, SpikeTrainsCSR):
        if unit_ids is None:
            return spikes_or_nwb
        id_map = {int(uid): i for i, uid in enumerate(spikes_or_nwb.unit_ids)}
        rows = [id_map[int(uid)] for uid in unit_ids]
        return SpikeTrainsCSR.from_trains(
            [spikes_or_nwb.unit_spikes(r) for r in rows], unit_ids=np.asarray(unit_ids)
        )
    if isinstance(spikes_or_nwb, (str, Path)) or hasattr(spikes_or_nwb, "units"):
        return SpikeTrainsCSR.from_nwb(spikes_or_nwb, unit_ids=unit_ids)
    if hasattr(spikes_or_nwb, "spike_times_s"):
        st = spikes_or_nwb.spike_times_s
        return _coerce_spike_csr(st, unit_ids=unit_ids)
    if isinstance(spikes_or_nwb, Mapping):
        items = sorted(((int(k), np.asarray(v, dtype=np.float64).ravel()) for k, v in spikes_or_nwb.items()), key=lambda kv: kv[0])
        if unit_ids is not None:
            item_map = dict(items)
            trains = [item_map[int(uid)] for uid in unit_ids]
            return SpikeTrainsCSR.from_trains(trains, unit_ids=np.asarray(unit_ids))
        return SpikeTrainsCSR.from_trains([v for _, v in items], unit_ids=np.asarray([k for k, _ in items]))
    if isinstance(spikes_or_nwb, np.ndarray) and spikes_or_nwb.ndim == 1:
        return SpikeTrainsCSR.from_trains([spikes_or_nwb], unit_ids=unit_ids)
    trains = [np.asarray(t, dtype=np.float64).ravel() for t in spikes_or_nwb]
    return SpikeTrainsCSR.from_trains(trains, unit_ids=unit_ids)


def _compute_cv_isi(csr: SpikeTrainsCSR, onsets: np.ndarray, t0: float, t1: float) -> float:
    cvs: list[float] = []
    for u_i in range(csr.n_units):
        st = csr.unit_spikes(u_i)
        isis_parts: list[np.ndarray] = []
        for onset in onsets:
            rel = st - float(onset)
            seg = rel[(rel >= t0) & (rel < t1)]
            if seg.size >= 2:
                isis_parts.append(np.diff(seg))
        if isis_parts:
            all_isi = np.concatenate(isis_parts)
            if all_isi.size >= 2:
                mu = float(np.mean(all_isi))
                if mu > 0.0:
                    cvs.append(float(np.std(all_isi, ddof=1) / mu))
    return float(np.mean(cvs)) if cvs else float("nan")


def extract_raster_target(
    spikes_or_nwb: Any,
    *,
    window_s: tuple[float, float],
    bin_ms: float,
    onsets_s: Sequence[float] | np.ndarray | None = None,
    unit_ids: Sequence[Any] | None = None,
    label: str = "center",
) -> RasterTarget:
    """Extract PSTH, unit firing rates, Fano factor, and CV(ISI) from spike trains.

    Raises:
        ValueError: If ``window_s``, ``bin_ms``, ``label``, or ``onsets_s`` is invalid.
    """
    check_bin_label(label, "extract_raster_target")
    t0, t1 = float(window_s[0]), float(window_s[1])
    bin_sec = float(bin_ms) / 1000.0
    n_bins = whole_bin_count((t0, t1), bin_sec, "extract_raster_target", "window_s", unit="s")
    edges = bin_edges(t0, bin_sec, n_bins)
    centers = edges[1:] if label == "right" else 0.5 * (edges[:-1] + edges[1:])

    csr = _coerce_spike_csr(spikes_or_nwb, unit_ids=unit_ids)
    if onsets_s is None:
        onsets = np.array([0.0], dtype=np.float64)
    else:
        onsets = np.asarray(onsets_s, dtype=np.float64).ravel()
        refuse_nonfinite_times(onsets, "extract_raster_target", "onsets_s")
    if onsets.size == 0:
        raise ValueError("extract_raster_target: onsets_s must be non-empty.")

    counts = csr.bin_counts(onsets, (t0, t1), bin_ms, label=label, dtype=np.int64)
    dur_s = t1 - t0
    if csr.n_units == 0:
        psth = np.zeros(n_bins, dtype=np.float64)
        unit_rates = np.empty(0, dtype=np.float64)
        fano = float("nan")
        cv_isi = float("nan")
    else:
        psth = np.mean(counts, axis=(0, 1)) / bin_sec
        per_unit_trial = np.sum(counts, axis=2).astype(np.float64)
        unit_rates = np.mean(per_unit_trial, axis=1) / dur_s
        if onsets.size >= 2:
            fano_u = _count_fano(per_unit_trial)
            finite_fano = fano_u[np.isfinite(fano_u)]
            fano = float(np.mean(finite_fano)) if finite_fano.size > 0 else float("nan")
        else:
            fano = float("nan")
        cv_isi = _compute_cv_isi(csr, onsets, t0, t1)

    psth.setflags(write=False)
    centers.setflags(write=False)
    unit_rates.setflags(write=False)
    counts.setflags(write=False)
    return RasterTarget(
        psth_hz=psth,
        bin_centers_s=centers,
        window_s=(t0, t1),
        bin_ms=float(bin_ms),
        unit_rates_hz=unit_rates,
        raster_counts=counts,
        fano_factor=fano,
        cv_isi=cv_isi,
        n_units=csr.n_units,
        n_trials=int(onsets.size),
        label=label,
        signal_class="spikes",
    )


def score_raster_fit(
    sim_or_spikes: Any,
    target: RasterTarget,
    *,
    weights: Mapping[str, float] | None = None,
    match_units: str = "quantile",
    window_s: tuple[float, float] | None = None,
    onsets_s: Sequence[float] | np.ndarray | None = None,
) -> FitEvaluation:
    """Score simulated spike trains against a :class:`RasterTarget` (``signal_class="spikes"``).

    Raises:
        ValueError: If ``match_units`` is invalid or ``match_units="indexed"`` has mismatched unit counts.
    """
    if match_units not in ("quantile", "indexed"):
        raise ValueError(f"score_raster_fit: match_units must be 'quantile' or 'indexed', got {match_units!r}")
    w = {"psth": 1.0, "unit_rates": 0.5, "fano": 0.25, "cv_isi": 0.25}
    if weights is not None:
        unknown = sorted(set(weights) - set(w))
        if unknown:
            raise ValueError(f"score_raster_fit: unknown weight key(s) {unknown}; expected {sorted(w)}")
        w.update({k: float(v) for k, v in weights.items()})
        bad_w = {k: v for k, v in w.items() if not (math.isfinite(v) and v >= 0.0)}
        if bad_w:
            raise ValueError(f"score_raster_fit: weights must be finite and non-negative, got {bad_w!r}.")

    win = target.window_s if window_s is None else window_s
    sim_target = extract_raster_target(
        sim_or_spikes,
        window_s=win,
        bin_ms=target.bin_ms,
        onsets_s=onsets_s,
        label=target.label,
    )
    if match_units == "indexed" and sim_target.n_units != target.n_units:
        raise ValueError(
            f"score_raster_fit: match_units='indexed' requires {target.n_units} units, got {sim_target.n_units}."
        )

    denom_psth = float(np.var(target.psth_hz)) + float(np.mean(target.psth_hz) ** 2) * 0.01 + 1e-6
    psth_err = float(np.mean((sim_target.psth_hz - target.psth_hz) ** 2) / denom_psth)

    if target.n_units > 0 and sim_target.n_units > 0:
        if match_units == "indexed":
            r_sim, r_tgt = sim_target.unit_rates_hz, target.unit_rates_hz
        else:
            q = np.linspace(0.0, 1.0, max(target.n_units, sim_target.n_units))
            r_sim = np.quantile(sim_target.unit_rates_hz, q)
            r_tgt = np.quantile(target.unit_rates_hz, q)
        denom_r = float(np.mean(r_tgt ** 2)) + 1e-6
        rate_err = float(np.mean((r_sim - r_tgt) ** 2) / denom_r)
    else:
        rate_err = 0.0 if target.n_units == sim_target.n_units else 1.0

    omitted_target: list[str] = []
    undefined_sim: list[str] = []
    if math.isfinite(target.fano_factor):
        if math.isfinite(sim_target.fano_factor):
            fano_err = float((sim_target.fano_factor - target.fano_factor) ** 2)
        else:
            fano_err = float(max(1.0, float(target.fano_factor) ** 2))
            undefined_sim.append("fano")
    else:
        fano_err = float("nan")
        omitted_target.append("fano")

    if math.isfinite(target.cv_isi):
        if math.isfinite(sim_target.cv_isi):
            cv_err = float((sim_target.cv_isi - target.cv_isi) ** 2)
        else:
            cv_err = float(max(1.0, float(target.cv_isi) ** 2))
            undefined_sim.append("cv_isi")
    else:
        cv_err = float("nan")
        omitted_target.append("cv_isi")

    components = {
        "psth": psth_err,
        "unit_rates": rate_err,
        "fano": fano_err,
        "cv_isi": cv_err,
    }
    active_finite = [k for k in w if w[k] > 0.0 and math.isfinite(components[k])]
    if not active_finite:
        raise ValueError(
            "score_raster_fit: no positively weighted scoring component is finite "
            f"(omitted_target_components={omitted_target})."
        )
    loss = float(sum(w[k] * components[k] for k in active_finite))
    return FitEvaluation(
        loss=loss,
        components=components,
        signal_class="spikes",
        field_level=None,
        amplitude_loss_used=False,
        diagnostics={
            "sim_n_units": sim_target.n_units,
            "target_n_units": target.n_units,
            "match_units": match_units,
            "sim_mean_rate_hz": float(np.mean(sim_target.unit_rates_hz)) if sim_target.n_units else 0.0,
            "target_mean_rate_hz": float(np.mean(target.unit_rates_hz)) if target.n_units else 0.0,
            "omitted_target_components": omitted_target,
            "undefined_sim_components": undefined_sim,
        },
    )


def _as_2d_time_first(arr: np.ndarray, channel_axis: int) -> np.ndarray:
    a = np.asarray(arr, dtype=np.float64)
    if a.ndim == 1:
        return a[:, None]
    if a.ndim == 2:
        ax = channel_axis % 2
        return a if ax == 1 else a.T
    raise ValueError(f"Expected 1-D or 2-D LFP array, got shape {a.shape}")


def _extract_lfp_stats(
    lfp: np.ndarray,
    fs_hz: float,
    *,
    freq_range_hz: tuple[float, float],
    bands_hz: Mapping[str, tuple[float, float]],
    nperseg: int | None,
    channel_axis: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, float], dict[str, float], float, np.ndarray, int]:
    data = _as_2d_time_first(lfp, channel_axis)
    if not np.all(np.isfinite(data)):
        raise ValueError("LFP array must contain only finite values.")
    n_samples = data.shape[0]
    seg = min(n_samples, 1024) if nperseg is None else min(n_samples, int(nperseg))
    freqs, psd_2d = compute_psd(data, fs_hz, axis=0, nperseg=seg)
    psd_mean = np.mean(psd_2d, axis=1)

    f_lo, f_hi = float(freq_range_hz[0]), float(freq_range_hz[1])
    mask = (freqs >= f_lo) & (freqs <= f_hi) & (freqs > 0.0)
    if int(np.sum(mask)) < 2:
        raise ValueError(
            f"extract_lfp_target: fewer than 2 frequency bins inside freq_range_hz={freq_range_hz!r}"
        )
    f_sel = freqs[mask]
    p_sel = np.maximum(psd_mean[mask], _LOG_EPS)
    # Log-last gain-invariant normalization: divide by linear mean power before taking log10.
    rel_log_psd = np.log10(p_sel / float(np.mean(p_sel)))

    band_powers: dict[str, float] = {}
    for bname, (blo, bhi) in bands_hz.items():
        bmask = (freqs >= float(blo)) & (freqs <= float(bhi))
        band_powers[bname] = float(np.mean(psd_mean[bmask])) if np.any(bmask) else float("nan")
    total_bp = float(sum(v for v in band_powers.values() if math.isfinite(v) and v >= 0.0))
    band_ratios = {
        k: (float(v / total_bp) if math.isfinite(v) and total_bp > 0.0 else float("nan"))
        for k, v in band_powers.items()
    }

    mean_trace = np.mean(data, axis=1)
    tilt_range = (max(f_lo, float(freqs[freqs > 0.0].min())), min(f_hi, fs_hz / 2.0))
    tilt_res = spectral_tilt(mean_trace, fs=fs_hz, freq_range_hz=tilt_range)
    slope = float(tilt_res["slope"])

    std = float(np.std(mean_trace))
    z_wave = (mean_trace - float(np.mean(mean_trace))) / std if std > 0.0 else np.zeros_like(mean_trace)
    return f_sel, p_sel, rel_log_psd, band_powers, band_ratios, slope, z_wave, int(seg)


def extract_lfp_target(
    lfp: Any,
    fs_hz: float,
    *,
    freq_range_hz: tuple[float, float] = (1.0, 150.0),
    bands_hz: Mapping[str, tuple[float, float]] | None = None,
    nperseg: int | None = None,
    contact_depths_um: Sequence[float] | np.ndarray | None = None,
    unit: str = "V",
    channel_axis: int = -1,
) -> LFPTarget:
    """Extract PSD, gain-invariant relative log-PSD shape, band ratios, and slope from LFP.

    Raises:
        ValueError: If ``fs_hz`` is non-positive, array is non-finite, or frequency band is empty.
    """
    fs = require_positive_fs(fs_hz, "extract_lfp_target")
    bands = {str(k): (float(v[0]), float(v[1])) for k, v in (CANONICAL_BANDS if bands_hz is None else bands_hz).items()}
    f_sel, p_sel, rel_log, bp, br, slope, z_wave, resolved_seg = _extract_lfp_stats(
        np.asarray(lfp, dtype=np.float64),
        fs,
        freq_range_hz=freq_range_hz,
        bands_hz=bands,
        nperseg=nperseg,
        channel_axis=channel_axis,
    )
    f_sel.setflags(write=False)
    p_sel.setflags(write=False)
    rel_log.setflags(write=False)
    z_wave.setflags(write=False)
    depths = _readonly_array(
        np.asarray(contact_depths_um, dtype=np.float64).ravel() if contact_depths_um is not None else None
    )
    return LFPTarget(
        freqs_hz=f_sel,
        psd=p_sel,
        rel_log_psd=rel_log,
        band_powers=bp,
        band_ratios=br,
        aperiodic_slope=slope,
        z_waveform=z_wave,
        fs_hz=fs,
        freq_range_hz=(float(freq_range_hz[0]), float(freq_range_hz[1])),
        bands_hz=bands,
        contact_depths_um=depths,
        unit=str(unit),
        nperseg=resolved_seg,
        signal_class="lfp",
    )


def score_lfp_fit(
    sim_or_lfp: Any,
    target: LFPTarget,
    *,
    fs_hz: float | None = None,
    weights: Mapping[str, float] | None = None,
    allow_amplitude_loss: bool = False,
    sim_unit: str | None = None,
    channel_axis: int = -1,
) -> FitEvaluation:
    """Score a simulated LFP or ``SimulationViewLike`` proxy against an :class:`LFPTarget`.

    Uncalibrated ``RELATIVE_PROXY`` fields refuse ``allow_amplitude_loss=True`` and are
    scored strictly on gain-invariant relative spectral shape, band ratios, slope, and
    optionally z-scored waveform correlation. When ``allow_amplitude_loss=True``, both
    the simulation (via ``sim_unit``, ``metadata['lfp_proxy_unit']``,
    ``field_calibration['unit']``, or voltage ``field_level``) and target must declare
    matching calibrated voltage units.

    Raises:
        ValueError: If ``allow_amplitude_loss=True`` on an uncalibrated proxy or mismatched/missing
            units, if simulation frequency coverage does not span ``target.freqs_hz``, if weighted
            ``waveform`` lengths mismatch, or if inputs are invalid.
    """
    field_level: str | None = None
    sim_meta: Mapping[str, Any] | None = None
    sim_cal: Any = None
    if hasattr(sim_or_lfp, "lfp_proxy") and getattr(sim_or_lfp, "lfp_proxy") is not None:
        arr = np.asarray(getattr(sim_or_lfp, "lfp_proxy"), dtype=np.float64)
        fs = require_positive_fs(
            fs_hz if fs_hz is not None else getattr(sim_or_lfp, "fs_hz", None),
            "score_lfp_fit",
        )
        field_level = getattr(sim_or_lfp, "field_level", None)
        raw_meta = getattr(sim_or_lfp, "metadata", None)
        if isinstance(raw_meta, Mapping):
            sim_meta = raw_meta
        sim_cal = getattr(sim_or_lfp, "field_calibration", None)
        ch_axis = -1  # SimulationViewLike stores time on axis 0
    else:
        arr = np.asarray(sim_or_lfp, dtype=np.float64)
        fs = require_positive_fs(fs_hz if fs_hz is not None else target.fs_hz, "score_lfp_fit")
        ch_axis = channel_axis

    if allow_amplitude_loss:
        if (field_level is not None and str(field_level).upper() == "RELATIVE_PROXY") or (
            str(target.unit).upper() == "RELATIVE_PROXY"
        ):
            raise ValueError(
                "score_lfp_fit: allow_amplitude_loss=True is refused on uncalibrated RELATIVE_PROXY fields."
            )
        meta_unit = None if sim_meta is None else sim_meta.get("lfp_proxy_unit")
        cal_unit = (
            sim_cal.get("unit") or sim_cal.get("units")
            if isinstance(sim_cal, Mapping)
            else None
        )
        field_level_unit = (
            field_level
            if field_level is not None and str(field_level).strip().lower() in _CANONICAL_VOLT_UNITS
            else None
        )
        candidates = [
            (label, val)
            for label, val in (
                ("sim_unit", sim_unit),
                ("metadata['lfp_proxy_unit']", meta_unit),
                ("field_calibration['unit']", cal_unit),
                ("field_level", field_level_unit),
            )
            if val is not None
        ]
        if not candidates:
            raise ValueError(
                "score_lfp_fit: allow_amplitude_loss=True requires an explicit calibrated unit on both "
                "simulation (sim_unit, metadata['lfp_proxy_unit'], or voltage field_level) and target."
            )
        resolved_sim_label, resolved_sim_unit = candidates[0]
        sim_u_canon = _CANONICAL_VOLT_UNITS.get(str(resolved_sim_unit).strip().lower())
        tgt_u_canon = _CANONICAL_VOLT_UNITS.get(str(target.unit).strip().lower())
        if sim_u_canon is None or tgt_u_canon is None:
            raise ValueError(
                f"score_lfp_fit: allow_amplitude_loss=True requires recognized voltage units; "
                f"got sim ({resolved_sim_label})={resolved_sim_unit!r}, target={target.unit!r}."
            )
        for other_label, other_val in candidates[1:]:
            other_canon = _CANONICAL_VOLT_UNITS.get(str(other_val).strip().lower())
            if other_canon is None or other_canon != sim_u_canon:
                raise ValueError(
                    f"score_lfp_fit: conflicting simulation units between {resolved_sim_label}={resolved_sim_unit!r} "
                    f"and {other_label}={other_val!r}."
                )
        if sim_u_canon != tgt_u_canon:
            raise ValueError(
                f"score_lfp_fit: amplitude loss unit mismatch between sim ({resolved_sim_unit!r}) "
                f"and target ({target.unit!r})."
            )

    w = {"rel_log_psd": 1.0, "band_ratios": 0.5, "aperiodic_slope": 0.25, "waveform": 0.0, "amplitude": 0.0}
    if allow_amplitude_loss:
        w["amplitude"] = 0.5
    if weights is not None:
        unknown = sorted(set(weights) - set(w))
        if unknown:
            raise ValueError(f"score_lfp_fit: unknown weight key(s) {unknown}; expected {sorted(w)}")
        w.update({k: float(v) for k, v in weights.items()})
        bad_w = {k: v for k, v in w.items() if not (math.isfinite(v) and v >= 0.0)}
        if bad_w:
            raise ValueError(f"score_lfp_fit: weights must be finite and non-negative, got {bad_w!r}.")
        if not allow_amplitude_loss and w["amplitude"] > 0.0:
            raise ValueError("score_lfp_fit: nonzero 'amplitude' weight requires allow_amplitude_loss=True.")

    f_sim, p_sim, rel_sim, _bp_sim, br_sim, slope_sim, z_sim, _seg_sim = _extract_lfp_stats(
        arr,
        fs,
        freq_range_hz=target.freq_range_hz,
        bands_hz=target.bands_hz,
        nperseg=target.nperseg,
        channel_axis=ch_axis,
    )
    if f_sim[0] > target.freqs_hz[0] + 1e-9 or f_sim[-1] < target.freqs_hz[-1] - 1e-9:
        raise ValueError(
            f"score_lfp_fit: simulation frequency grid [{f_sim[0]:.4g}, {f_sim[-1]:.4g}] Hz "
            f"does not cover target grid [{target.freqs_hz[0]:.4g}, {target.freqs_hz[-1]:.4g}] Hz."
        )
    rel_sim_interp = np.interp(target.freqs_hz, f_sim, rel_sim)
    rel_psd_err = float(np.mean((rel_sim_interp - target.rel_log_psd) ** 2))

    finite_tgt_bands = [k for k, v in target.band_ratios.items() if math.isfinite(v)]
    if finite_tgt_bands:
        br_errs = [
            (br_sim[k] - target.band_ratios[k]) ** 2
            if math.isfinite(br_sim.get(k, float("nan")))
            else 1.0
            for k in finite_tgt_bands
        ]
        br_err = float(np.mean(br_errs))
    elif w["band_ratios"] > 0.0:
        raise ValueError("score_lfp_fit: no finite band ratios in target.")
    else:
        br_err = float("nan")

    if math.isfinite(target.aperiodic_slope):
        slope_err = (
            float((slope_sim - target.aperiodic_slope) ** 2)
            if math.isfinite(slope_sim)
            else float(max(1.0, target.aperiodic_slope ** 2))
        )
    else:
        slope_err = float("nan")

    if w["waveform"] > 0.0:
        if z_sim.size != target.z_waveform.size or z_sim.size < 2:
            raise ValueError(
                f"score_lfp_fit: waveform loss requires matching lengths >= 2; "
                f"got sim={z_sim.size}, target={target.z_waveform.size}."
            )
        std_prod = float(np.std(z_sim) * np.std(target.z_waveform))
        corr = float(np.corrcoef(z_sim, target.z_waveform)[0, 1]) if std_prod > 0.0 else 0.0
        wave_err = float(1.0 - corr)
    else:
        wave_err = 0.0

    if allow_amplitude_loss:
        p_sim_interp = np.interp(target.freqs_hz, f_sim, np.maximum(p_sim, _LOG_EPS))
        # Log-last broadband power ratio squared: linear mean before log10.
        amp_err = float(
            math.log10(float(np.mean(p_sim_interp)) / float(np.mean(np.maximum(target.psd, _LOG_EPS)))) ** 2
        )
    else:
        amp_err = 0.0

    components = {
        "rel_log_psd": rel_psd_err,
        "band_ratios": br_err,
        "aperiodic_slope": slope_err,
        "waveform": wave_err,
        "amplitude": amp_err,
    }
    active_finite_lfp = [k for k in w if w[k] > 0.0 and math.isfinite(components[k])]
    if not active_finite_lfp:
        raise ValueError("score_lfp_fit: no positively weighted scoring component is finite.")
    loss = float(sum(w[k] * components[k] for k in active_finite_lfp))
    return FitEvaluation(
        loss=loss,
        components=components,
        signal_class="lfp",
        field_level=field_level,
        amplitude_loss_used=bool(allow_amplitude_loss),
        diagnostics={
            "sim_aperiodic_slope": slope_sim,
            "target_aperiodic_slope": target.aperiodic_slope,
            "fs_hz": fs,
        },
    )


def make_jaxfne_simulator(
    model: Any,
    simulation: Any,
    *,
    to_jnwb_fn: Callable[[Any], Any] | None = None,
    parameter_setter: Callable[[Any, dict[str, float]], Any] | None = None,
) -> Callable[[dict[str, float], int | None], Any]:
    """Build a duck-typed simulator callable around a ``jaxfne``-like ``(model, simulation)`` pair.

    Zero ``jaxfne`` imports: callers pass an existing ``model`` and ``simulation``
    (plus optional ``to_jnwb_fn`` and ``parameter_setter``). The returned callable
    accepts ``(params, seed=None)`` and returns a ``JnwbView``-like object.
    When ``simulation`` is a frozen dataclass carrying ``runtime`` with a
    non-zero ``seed`` (as in ``jaxfne >= 0.5.19``), both ``simulation.seed``
    and ``runtime.seed`` are updated together via ``dataclasses.replace``.
    If ``signals`` has no ``.to_jnwb()`` method and is not already view-like,
    this checks ``<root_module>.jnwb_view.to_jnwb`` (already loaded in
    ``sys.modules``) without importing ``jaxfne``. Fixed seeds are exact on
    CPU; GPU JAX runs are not guaranteed bit-identical.
    """

    def _simulate(params: dict[str, float], seed: int | None = None) -> Any:
        if parameter_setter is not None:
            updated = parameter_setter(model, dict(params))
        elif hasattr(model, "with_parameters"):
            updated = model.with_parameters(dict(params))
        elif hasattr(model, "with_emitter_parameters"):
            updated = model.with_emitter_parameters(**dict(params))
        else:
            raise TypeError(
                "make_jaxfne_simulator: model lacks with_parameters/with_emitter_parameters; pass parameter_setter="
            )
        sim = simulation
        if seed is not None:
            seed_i = int(seed)
            if hasattr(simulation, "with_seed"):
                sim = simulation.with_seed(seed_i)
            elif is_dataclass(simulation) and not isinstance(simulation, type) and hasattr(simulation, "seed"):
                rt = getattr(simulation, "runtime", None)
                if (
                    rt is not None
                    and is_dataclass(rt)
                    and not isinstance(rt, type)
                    and hasattr(rt, "seed")
                    and getattr(rt, "seed", 0) not in (None, 0)
                ):
                    sim = replace(simulation, seed=seed_i, runtime=replace(rt, seed=seed_i))
                else:
                    sim = replace(simulation, seed=seed_i)
        signals = updated.simulate(sim)
        if to_jnwb_fn is not None:
            return to_jnwb_fn(signals)
        if hasattr(signals, "to_jnwb"):
            return signals.to_jnwb()
        if hasattr(signals, "spike_times_s") or hasattr(signals, "lfp_proxy"):
            return signals
        root_mod = type(signals).__module__.split(".")[0]
        for mod_name in (f"{root_mod}.jnwb_view", root_mod):
            mod = sys.modules.get(mod_name)
            fn = getattr(mod, "to_jnwb", None) if mod is not None else None
            if callable(fn):
                return fn(signals)
        if hasattr(signals, "time_ms") and hasattr(signals, "spikes"):
            raise TypeError(
                "make_jaxfne_simulator: raw Signals object returned without a converter; "
                "pass to_jnwb_fn=jaxfne.jnwb_view.to_jnwb."
            )
        return signals

    return _simulate


def _parse_param_bounds(
    parameters: Mapping[str, Sequence[Any]],
) -> tuple[list[str], np.ndarray, np.ndarray, list[bool]]:
    if not parameters:
        raise ValueError("parameters mapping must be non-empty.")
    names: list[str] = []
    los: list[float] = []
    his: list[float] = []
    is_log: list[bool] = []
    for name, spec in parameters.items():
        if not isinstance(spec, (tuple, list)) or len(spec) not in (2, 3):
            raise ValueError(f"Parameter {name!r} bound must be (lo, hi) or (lo, hi, 'log'), got {spec!r}")
        lo, hi = float(spec[0]), float(spec[1])
        if not (math.isfinite(lo) and math.isfinite(hi) and lo < hi):
            raise ValueError(f"Parameter {name!r} requires finite lo < hi, got ({lo!r}, {hi!r})")
        scale = str(spec[2]).lower() if len(spec) == 3 else "linear"
        if scale not in ("linear", "log"):
            raise ValueError(f"Parameter {name!r} scale must be 'linear' or 'log', got {scale!r}")
        if scale == "log" and lo <= 0.0:
            raise ValueError(f"Log-scale parameter {name!r} requires lo > 0, got {lo!r}")
        names.append(str(name))
        if scale == "log":
            los.append(math.log(lo))
            his.append(math.log(hi))
            is_log.append(True)
        else:
            los.append(lo)
            his.append(hi)
            is_log.append(False)
    return names, np.asarray(los, dtype=np.float64), np.asarray(his, dtype=np.float64), is_log


def _vec_to_params(
    names: list[str],
    u: np.ndarray,
    is_log: list[bool],
    orig_los: np.ndarray | None = None,
    orig_his: np.ndarray | None = None,
) -> dict[str, float]:
    out: dict[str, float] = {}
    for i, name in enumerate(names):
        val = float(math.exp(u[i])) if is_log[i] else float(u[i])
        if orig_los is not None and val < float(orig_los[i]):
            val = float(orig_los[i])
        if orig_his is not None and val > float(orig_his[i]):
            val = float(orig_his[i])
        out[name] = val
    return out


def _eval_objective(
    objective_fn: Callable[[dict[str, float], int], Any],
    params: dict[str, float],
    seed: int,
) -> tuple[float, FitEvaluation | None]:
    raw = objective_fn(params, seed)
    if isinstance(raw, FitEvaluation):
        loss = float(raw.loss)
        ev: FitEvaluation | None = raw
    else:
        loss = float(raw)
        ev = None
    if not math.isfinite(loss):
        raise ValueError(f"AGSDR objective returned non-finite loss {loss!r} for params={params!r}")
    return loss, ev


def _orig_bounds(parameters: Mapping[str, Sequence[Any]], names: list[str]) -> tuple[np.ndarray, np.ndarray]:
    orig_los = np.asarray([float(parameters[n][0]) for n in names], dtype=np.float64)
    orig_his = np.asarray([float(parameters[n][1]) for n in names], dtype=np.float64)
    return orig_los, orig_his


def _agsdr_optimize_core(
    objective_fn: Callable[[dict[str, float], int], Any],
    parameters: Mapping[str, Sequence[Any]],
    *,
    alpha: float,
    exploration: float,
    generations: int,
    population_size: int,
    elitism: int,
    adaptive_exploration: bool,
    common_random_numbers: bool,
    rng: Any,
    shared_crn_seed: int | None,
    func_name: str,
) -> AGSDRAlphaRun:
    a = float(alpha)
    if not (math.isfinite(a) and 0.0 < a <= 1.0):
        raise ValueError(f"{func_name}: alpha must be in (0, 1], got {alpha!r}")
    exp_scale = float(exploration)
    if not (math.isfinite(exp_scale) and exp_scale > 0.0):
        raise ValueError(f"{func_name}: exploration must be > 0, got {exploration!r}")
    gens = int(generations)
    pop = int(population_size)
    if gens < 1 or pop < 1:
        raise ValueError(f"{func_name}: generations ({gens}) and population_size ({pop}) must be >= 1")
    names, los, his, is_log = _parse_param_bounds(parameters)
    orig_los, orig_his = _orig_bounds(parameters, names)
    span = his - los

    gen, seed_entropy = recorded_rng(rng, func_name)
    crn_seed = int(shared_crn_seed) if shared_crn_seed is not None else int(gen.integers(0, 2**31 - 1))

    center = 0.5 * (los + his)
    sigma = exp_scale * span
    best_u = center.copy()
    best_loss = math.inf
    best_params: dict[str, float] = _vec_to_params(names, center, is_log, orig_los, orig_his)
    best_eval: FitEvaluation | None = None
    history: list[dict[str, Any]] = []
    n_evals = 0

    for g in range(gens):
        candidates: list[np.ndarray] = []
        if g == 0:
            candidates.append(center.copy())
        elif elitism >= 1:
            candidates.append(best_u.copy())
            if len(candidates) < pop:
                candidates.append(center.copy())
        while len(candidates) < pop:
            cand = np.clip(center + gen.normal(0.0, sigma), los, his)
            candidates.append(cand)

        gen_losses: list[float] = []
        gen_evals: list[FitEvaluation | None] = []
        gen_seeds: list[int] = []
        gen_params: list[dict[str, float]] = []
        for cand in candidates:
            c_seed = crn_seed if common_random_numbers else int(gen.integers(0, 2**31 - 1))
            params = _vec_to_params(names, cand, is_log, orig_los, orig_his)
            loss, ev = _eval_objective(objective_fn, params, c_seed)
            n_evals += 1
            gen_losses.append(loss)
            gen_evals.append(ev)
            gen_seeds.append(c_seed)
            gen_params.append(params)

        best_idx = int(np.argmin(gen_losses))
        gen_best_u = candidates[best_idx]
        gen_best_loss = gen_losses[best_idx]
        gen_best_params = gen_params[best_idx]
        gen_best_seed = gen_seeds[best_idx]
        improved = gen_best_loss < best_loss
        if improved:
            best_loss = gen_best_loss
            best_u = gen_best_u.copy()
            best_params = dict(gen_best_params)
            best_eval = gen_evals[best_idx]

        center = np.clip(center + a * (gen_best_u - center), los, his)
        if adaptive_exploration:
            sigma = np.maximum(span * 1e-4, sigma * (0.85 if improved else 0.72))

        history.append(
            {
                "generation": g,
                "gen_best_loss": gen_best_loss,
                "gen_best_parameters": dict(gen_best_params),
                "gen_best_seed": gen_best_seed,
                "best_loss": best_loss,
                "alpha": a,
                "mean_sigma_frac": float(np.mean(sigma / span)),
                "improved": improved,
            }
        )

    return AGSDRAlphaRun(
        alpha=a,
        best_parameters=best_params,
        best_loss=best_loss,
        history=tuple(history),
        best_evaluation=best_eval,
        n_evals=n_evals,
        seed_entropy=seed_entropy,
    )


def agsdr_optimize(
    objective_fn: Callable[[dict[str, float], int], Any],
    parameters: Mapping[str, Sequence[Any]],
    *,
    alpha: float = 0.65,
    exploration: float = 0.18,
    generations: int = 8,
    population_size: int = 6,
    elitism: int = 1,
    adaptive_exploration: bool = True,
    common_random_numbers: bool = False,
    rng: Any = None,
) -> AGSDRAlphaRun:
    """Minimize ``objective_fn(params, seed)`` over bounded parameters using AGSDR.

    Supports linear ``(lo, hi)`` and log ``(lo, hi, "log")`` bounds, applying the
    canonical delta-rule center update ``u_c <- clip(u_c + alpha * (u*_g - u_c))``.
    ``common_random_numbers=True`` yields identical per-candidate seeds; this is
    bit-deterministic on CPU, whereas GPU JAX runs are not guaranteed bit-identical.

    Raises:
        ValueError: If ``alpha``, ``exploration``, ``generations``, ``population_size``,
            or bounds are invalid, or if the objective returns a non-finite loss.
    """
    return _agsdr_optimize_core(
        objective_fn,
        parameters,
        alpha=alpha,
        exploration=exploration,
        generations=generations,
        population_size=population_size,
        elitism=elitism,
        adaptive_exploration=adaptive_exploration,
        common_random_numbers=common_random_numbers,
        rng=rng,
        shared_crn_seed=None,
        func_name="agsdr_optimize",
    )


def _run_multi_alpha(
    objective_fn: Callable[[dict[str, float], int], Any],
    parameters: Mapping[str, Sequence[Any]],
    *,
    alpha_levels: Sequence[float],
    generations: int,
    population_size: int,
    exploration: float,
    common_random_numbers: bool,
    include_random_null: bool,
    signal_class: str,
    rng: Any,
    func_name: str,
) -> AGSDRFitResult:
    alphas = tuple(float(a) for a in alpha_levels)
    if not alphas:
        raise ValueError(f"{func_name}: alpha_levels must be non-empty.")
    for a in alphas:
        if not (math.isfinite(a) and 0.0 < a <= 1.0):
            raise ValueError(f"{func_name}: each alpha must be in (0, 1], got {a!r}")
    names, los, his, is_log = _parse_param_bounds(parameters)
    orig_los, orig_his = _orig_bounds(parameters, names)

    root_gen, root_entropy = recorded_rng(rng, func_name)
    shared_crn_seed = int(root_gen.integers(0, 2**31 - 1)) if common_random_numbers else None
    child_seeds = [int(root_gen.integers(0, 2**31 - 1)) for _ in alphas]
    null_seed = int(root_gen.integers(0, 2**31 - 1))

    runs: list[AGSDRAlphaRun] = []
    for a, c_seed in zip(alphas, child_seeds):
        run = _agsdr_optimize_core(
            objective_fn,
            parameters,
            alpha=a,
            exploration=exploration,
            generations=generations,
            population_size=population_size,
            elitism=1,
            adaptive_exploration=True,
            common_random_numbers=common_random_numbers,
            rng=np.random.default_rng(c_seed),
            shared_crn_seed=shared_crn_seed,
            func_name=func_name,
        )
        runs.append(run)

    best_run = min(runs, key=lambda r: (r.best_loss, r.alpha))
    total_evals = int(sum(r.n_evals for r in runs))
    null_best: float | None = None
    improvement: float | None = None
    null_evals = 0
    if include_random_null:
        null_gen = np.random.default_rng(null_seed)
        null_evals = total_evals
        losses = []
        for _ in range(null_evals):
            u = null_gen.uniform(los, his)
            s = shared_crn_seed if shared_crn_seed is not None else int(null_gen.integers(0, 2**31 - 1))
            loss, _ = _eval_objective(objective_fn, _vec_to_params(names, u, is_log, orig_los, orig_his), s)
            losses.append(loss)
        null_best = float(min(losses))
        improvement = float(null_best - best_run.best_loss)

    return AGSDRFitResult(
        best_alpha=best_run.alpha,
        best_parameters=dict(best_run.best_parameters),
        best_loss=best_run.best_loss,
        alpha_runs=tuple(runs),
        random_null_best_loss=null_best,
        improvement_vs_null=improvement,
        best_evaluation=best_run.best_evaluation,
        signal_class=signal_class,
        rng_seed_entropy=root_entropy,
        diagnostics={
            "alpha_levels": list(alphas),
            "generations": int(generations),
            "population_size": int(population_size),
            "common_random_numbers": bool(common_random_numbers),
            "total_agsdr_evals": total_evals,
            "random_null_evals": null_evals,
        },
    )


def fit_raster_agsdr(
    simulate_fn: Callable[[dict[str, float], int], Any],
    target: RasterTarget,
    parameters: Mapping[str, Sequence[Any]],
    *,
    alpha_levels: Sequence[float] = _DEFAULT_ALPHA_LEVELS,
    generations: int = 8,
    population_size: int = 6,
    exploration: float = 0.18,
    weights: Mapping[str, float] | None = None,
    match_units: str = "quantile",
    window_s: tuple[float, float] | None = None,
    onsets_s: Sequence[float] | np.ndarray | None = None,
    common_random_numbers: bool = False,
    include_random_null: bool = True,
    rng: Any = None,
) -> AGSDRFitResult:
    """Fit a simulator to a :class:`RasterTarget` via multi-``alpha`` AGSDR."""

    def _obj(params: dict[str, float], seed: int) -> FitEvaluation:
        sim_out = simulate_fn(params, seed)
        return score_raster_fit(
            sim_out,
            target,
            weights=weights,
            match_units=match_units,
            window_s=window_s,
            onsets_s=onsets_s,
        )

    return _run_multi_alpha(
        _obj,
        parameters,
        alpha_levels=alpha_levels,
        generations=generations,
        population_size=population_size,
        exploration=exploration,
        common_random_numbers=common_random_numbers,
        include_random_null=include_random_null,
        signal_class="spikes",
        rng=rng,
        func_name="fit_raster_agsdr",
    )


def fit_lfp_agsdr(
    simulate_fn: Callable[[dict[str, float], int], Any],
    target: LFPTarget,
    parameters: Mapping[str, Sequence[Any]],
    *,
    alpha_levels: Sequence[float] = _DEFAULT_ALPHA_LEVELS,
    generations: int = 8,
    population_size: int = 6,
    exploration: float = 0.18,
    weights: Mapping[str, float] | None = None,
    allow_amplitude_loss: bool = False,
    sim_unit: str | None = None,
    common_random_numbers: bool = False,
    include_random_null: bool = True,
    rng: Any = None,
) -> AGSDRFitResult:
    """Fit a simulator to an :class:`LFPTarget` via multi-``alpha`` AGSDR."""

    def _obj(params: dict[str, float], seed: int) -> FitEvaluation:
        sim_out = simulate_fn(params, seed)
        return score_lfp_fit(
            sim_out,
            target,
            weights=weights,
            allow_amplitude_loss=allow_amplitude_loss,
            sim_unit=sim_unit,
        )

    return _run_multi_alpha(
        _obj,
        parameters,
        alpha_levels=alpha_levels,
        generations=generations,
        population_size=population_size,
        exploration=exploration,
        common_random_numbers=common_random_numbers,
        include_random_null=include_random_null,
        signal_class="lfp",
        rng=rng,
        func_name="fit_lfp_agsdr",
    )


def fit_multimodal_agsdr(
    simulate_fn: Callable[[dict[str, float], int], Any],
    raster_target: RasterTarget,
    lfp_target: LFPTarget,
    parameters: Mapping[str, Sequence[Any]],
    *,
    raster_weight: float = 0.5,
    lfp_weight: float = 0.5,
    alpha_levels: Sequence[float] = _DEFAULT_ALPHA_LEVELS,
    generations: int = 8,
    population_size: int = 6,
    exploration: float = 0.18,
    raster_weights: Mapping[str, float] | None = None,
    lfp_weights: Mapping[str, float] | None = None,
    match_units: str = "quantile",
    window_s: tuple[float, float] | None = None,
    onsets_s: Sequence[float] | np.ndarray | None = None,
    allow_amplitude_loss: bool = False,
    sim_unit: str | None = None,
    common_random_numbers: bool = False,
    include_random_null: bool = True,
    rng: Any = None,
) -> AGSDRFitResult:
    """Jointly fit raster and LFP targets while keeping spike and LFP arrays separate.

    Each modality is scored independently (``signal_class="spikes"`` and
    ``signal_class="lfp"``) and combined strictly as a weighted sum of scalar losses.
    """
    rw = float(raster_weight)
    lw = float(lfp_weight)
    if not (math.isfinite(rw) and math.isfinite(lw) and rw >= 0.0 and lw >= 0.0 and (rw + lw) > 0.0):
        raise ValueError("fit_multimodal_agsdr: raster_weight and lfp_weight must be non-negative with positive sum.")

    def _obj(params: dict[str, float], seed: int) -> FitEvaluation:
        sim_out = simulate_fn(params, seed)
        r_ev = score_raster_fit(
            sim_out,
            raster_target,
            weights=raster_weights,
            match_units=match_units,
            window_s=window_s,
            onsets_s=onsets_s,
        )
        l_ev = score_lfp_fit(
            sim_out,
            lfp_target,
            weights=lfp_weights,
            allow_amplitude_loss=allow_amplitude_loss,
            sim_unit=sim_unit,
        )
        total = rw * r_ev.loss + lw * l_ev.loss
        return FitEvaluation(
            loss=float(total),
            components={
                "raster": float(r_ev.loss),
                "lfp": float(l_ev.loss),
            },
            signal_class="multimodal_scalar_loss",
            field_level=l_ev.field_level,
            amplitude_loss_used=l_ev.amplitude_loss_used,
            diagnostics={
                "raster_eval": r_ev.to_dict(),
                "lfp_eval": l_ev.to_dict(),
                "raster_weight": rw,
                "lfp_weight": lw,
            },
        )

    return _run_multi_alpha(
        _obj,
        parameters,
        alpha_levels=alpha_levels,
        generations=generations,
        population_size=population_size,
        exploration=exploration,
        common_random_numbers=common_random_numbers,
        include_random_null=include_random_null,
        signal_class="multimodal_scalar_loss",
        rng=rng,
        func_name="fit_multimodal_agsdr",
    )


__all__ = [
    "SimulationView",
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
