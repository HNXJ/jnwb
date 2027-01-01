"""Single-trial oscillatory burst detection on Morlet time-frequency representations.

Implements frequency-wise median-normalized Morlet wavelet burst detection with
cone-of-influence exclusion and duration-in-cycles filtering (Shin et al., 2017;
Lundqvist et al., 2016) alongside optional PSD-matched Fourier phase-randomized
stationary Gaussian surrogate testing (Theiler et al., 1992).
"""

from __future__ import annotations

import warnings
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
from scipy.ndimage import find_objects, label as nd_label

from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._units import _OMITTED, _check_signal_class
from ..permutation import _count_at_least_as_extreme, _p_from_count
from ..tfr import complex_tfr
from ._gp import _contains_bool_element

_CONNECTIVITY_8 = np.ones((3, 3), dtype=np.int8)
_SILENT_REL_FLOOR = 1e-24
_SILENT_ABS_FLOOR = 1e-300
_CYCLE_TOL = 1e-12


def _to_finite_float(val: Any, label: str, func_name: str) -> float:
    if isinstance(val, (bool, np.bool_)) or not isinstance(val, (int, float, np.integer, np.floating)):
        raise ValueError(f"{func_name}: {label} must be a finite real scalar; got {val!r}.")
    try:
        out = float(val)
    except OverflowError as exc:
        raise ValueError(f"{func_name}: {label} overflows float64; got {val!r}.") from exc
    if not np.isfinite(out):
        raise ValueError(f"{func_name}: {label} must be finite; got {val!r}.")
    return out


def _rescale_power_scalar(scaled_val: float, log_scale_sq: float) -> float:
    """Map scaled power back to input units^2 via log-space without 0*inf NaN warnings."""
    if not np.isfinite(scaled_val):
        return float("nan")
    if scaled_val <= 0.0:
        return 0.0
    with np.errstate(over="ignore", under="ignore"):
        return float(np.exp(np.log(scaled_val) + log_scale_sq))


def _rescale_power_array(scaled_arr: np.ndarray, log_scale_sq: float) -> np.ndarray:
    out = np.full_like(scaled_arr, np.nan, dtype=np.float64)
    pos = np.isfinite(scaled_arr) & (scaled_arr > 0.0)
    zero = np.isfinite(scaled_arr) & (scaled_arr <= 0.0)
    out[zero] = 0.0
    if np.any(pos):
        with np.errstate(over="ignore", under="ignore"):
            out[pos] = np.exp(np.log(scaled_arr[pos]) + log_scale_sq)
    return out


def _validate_freqs_hz(freqs_hz: Any, fs_val: float, func_name: str) -> np.ndarray:
    if _contains_bool_element(freqs_hz):
        raise ValueError(f"{func_name}: freqs_hz must be real numeric, not boolean.")
    try:
        f_raw = np.asarray(freqs_hz)
    except ValueError as exc:
        raise ValueError(f"{func_name}: freqs_hz must be a 1-D numeric array.") from exc
    if f_raw.dtype == np.bool_ or np.iscomplexobj(f_raw) or not np.issubdtype(f_raw.dtype, np.number):
        raise ValueError(f"{func_name}: freqs_hz must be real numeric; got dtype {f_raw.dtype}.")
    f_arr = np.asarray(f_raw, dtype=np.float64)
    if f_arr.ndim != 1 or f_arr.size < 1:
        raise ValueError(f"{func_name}: freqs_hz must be a non-empty 1-D array; got shape {f_arr.shape}.")
    if not np.all(np.isfinite(f_arr)):
        raise ValueError(f"{func_name}: freqs_hz contains non-finite values.")
    if np.any(f_arr <= 0.0) or np.any(f_arr >= fs_val / 2.0):
        raise ValueError(
            f"{func_name}: all freqs_hz must lie strictly inside (0, fs / 2) = (0, {fs_val / 2.0:g}) Hz."
        )
    if f_arr.size > 1 and np.any(np.diff(f_arr) <= 0.0):
        raise ValueError(f"{func_name}: freqs_hz must be strictly increasing.")
    return f_arr


def _validate_n_cycles(n_cycles: Any, n_freqs: int, func_name: str) -> np.ndarray:
    if _contains_bool_element(n_cycles):
        raise ValueError(f"{func_name}: n_cycles must be positive real numeric, not boolean.")
    if isinstance(n_cycles, (int, float, np.integer, np.floating)):
        nc_val = _to_finite_float(n_cycles, "n_cycles", func_name)
        if nc_val <= 0.0:
            raise ValueError(f"{func_name}: n_cycles must be > 0; got {n_cycles!r}.")
        return np.full(n_freqs, nc_val, dtype=np.float64)
    try:
        nc_raw = np.asarray(n_cycles)
    except ValueError as exc:
        raise ValueError(f"{func_name}: n_cycles must be a positive scalar or 1-D array.") from exc
    if nc_raw.dtype == np.bool_ or np.iscomplexobj(nc_raw) or not np.issubdtype(nc_raw.dtype, np.number):
        raise ValueError(f"{func_name}: n_cycles must be real numeric; got dtype {nc_raw.dtype}.")
    nc_arr = np.asarray(nc_raw, dtype=np.float64)
    if nc_arr.ndim == 0:
        nc_val = float(nc_arr)
        if not np.isfinite(nc_val) or nc_val <= 0.0:
            raise ValueError(f"{func_name}: n_cycles must be finite and > 0; got {n_cycles!r}.")
        return np.full(n_freqs, nc_val, dtype=np.float64)
    if nc_arr.ndim != 1 or nc_arr.size != n_freqs:
        raise ValueError(
            f"{func_name}: n_cycles array must match freqs_hz length ({n_freqs}); got shape {nc_arr.shape}."
        )
    if not np.all(np.isfinite(nc_arr)) or np.any(nc_arr <= 0.0):
        raise ValueError(f"{func_name}: n_cycles must be finite and > 0.")
    return nc_arr


def _validate_burst_arrays(
    data: Any,
    fs: Any,
    freqs_hz: Any,
    n_cycles: Any,
    func_name: str,
) -> Tuple[np.ndarray, bool, float, np.ndarray, np.ndarray]:
    if _contains_bool_element(data):
        raise ValueError(f"{func_name}: data must be real numeric, not boolean.")
    try:
        raw = np.asarray(data)
    except ValueError as exc:
        raise ValueError(f"{func_name}: data must be a regular 1-D or 2-D numeric array.") from exc
    if raw.dtype == np.bool_ or np.iscomplexobj(raw) or not np.issubdtype(raw.dtype, np.number):
        raise ValueError(f"{func_name}: data must be real numeric; got dtype {raw.dtype}.")
    if raw.ndim not in (1, 2):
        raise ValueError(
            f"{func_name}: data must be 1-D (n_times,) or 2-D (n_trials, n_times); got shape {raw.shape}."
        )
    arr = np.asarray(raw, dtype=np.float64)
    is_1d = arr.ndim == 1
    arr_2d = arr[None, :] if is_1d else arr
    if arr_2d.shape[0] < 1 or arr_2d.shape[1] < 4:
        raise ValueError(
            f"{func_name}: data must have at least 1 trial and 4 time samples; got shape {raw.shape}."
        )
    if not np.all(np.isfinite(arr_2d)):
        raise ValueError(f"{func_name}: data contains non-finite values (NaN or Inf).")

    fs_val = _to_finite_float(fs, "fs", func_name)
    if fs_val <= 0.0:
        raise ValueError(f"{func_name}: fs must be > 0; got {fs!r}.")

    f_arr = _validate_freqs_hz(freqs_hz, fs_val, func_name)
    nc_arr = _validate_n_cycles(n_cycles, f_arr.size, func_name)
    return arr_2d, is_1d, fs_val, f_arr, nc_arr


def _validate_burst_options(
    threshold_medians: Any,
    min_cycles: Any,
    exclude_coi: Any,
    coi_sigma: Any,
    n_surrogates: Any,
    func_name: str,
) -> Tuple[float, float, bool, Optional[float], int]:
    thresh_val = _to_finite_float(threshold_medians, "threshold_medians", func_name)
    if thresh_val <= 1.0:
        raise ValueError(
            f"{func_name}: threshold_medians must be > 1.0; got {threshold_medians!r}."
        )

    min_cyc_val = _to_finite_float(min_cycles, "min_cycles", func_name)
    if min_cyc_val < 0.0:
        raise ValueError(f"{func_name}: min_cycles must be >= 0.0; got {min_cycles!r}.")

    if not isinstance(exclude_coi, (bool, np.bool_)):
        raise ValueError(f"{func_name}: exclude_coi must be a bool; got {exclude_coi!r}.")
    excl_coi = bool(exclude_coi)

    coi_sig_val: Optional[float] = None
    if coi_sigma is not None:
        coi_sig_val = _to_finite_float(coi_sigma, "coi_sigma", func_name)
        if coi_sig_val <= 0.0:
            raise ValueError(f"{func_name}: coi_sigma must be > 0 or None; got {coi_sigma!r}.")

    if (
        isinstance(n_surrogates, (bool, np.bool_))
        or not isinstance(n_surrogates, (int, np.integer))
        or int(n_surrogates) < 0
    ):
        raise ValueError(
            f"{func_name}: n_surrogates must be an integer >= 0; got {n_surrogates!r}."
        )
    return thresh_val, min_cyc_val, excl_coi, coi_sig_val, int(n_surrogates)


def _detect_bursts_from_power(
    power_scaled: np.ndarray,
    coi_mask_2d: np.ndarray,
    freqs_hz: np.ndarray,
    fs: float,
    threshold_medians: float,
    min_cycles: float,
    silent_floor: float,
    log_scale_sq: float,
    collect_events: bool,
) -> Dict[str, Any]:
    """Normalize power by COI-valid frequency-wise medians and extract 8-connected bursts."""
    n_trials, n_freqs, n_times = power_scaled.shape
    median_scaled = np.full(n_freqs, np.nan, dtype=np.float64)
    norm_power = np.full_like(power_scaled, np.nan, dtype=np.float64)
    usable_mask_2d = np.zeros((n_freqs, n_times), dtype=bool)

    for fi in range(n_freqs):
        valid_t = coi_mask_2d[fi]
        if not np.any(valid_t):
            continue
        med = float(np.median(power_scaled[:, fi, valid_t]))
        if med > silent_floor:
            median_scaled[fi] = med
            norm_power[:, fi, :] = power_scaled[:, fi, :] / med
            usable_mask_2d[fi, valid_t] = True
        else:
            median_scaled[fi] = 0.0

    valid_t_per_freq = np.sum(usable_mask_2d, axis=1)
    n_usable_freqs = int(np.sum(valid_t_per_freq > 0))
    usable_t_any = np.any(usable_mask_2d, axis=0)
    n_usable_t = int(np.sum(usable_t_any))
    n_usable_ft = int(np.sum(usable_mask_2d))
    valid_duration_s = float(n_trials * n_usable_t) / fs
    valid_duration_per_freq_s = [float(n_trials * int(cnt)) / fs for cnt in valid_t_per_freq]

    burst_mask = np.zeros((n_trials, n_freqs, n_times), dtype=bool)
    events: List[Dict[str, Any]] = []
    n_raw_components = 0
    n_accepted = 0

    if n_usable_ft > 0:
        for tr in range(n_trials):
            supra = usable_mask_2d & np.isfinite(norm_power[tr]) & (norm_power[tr] >= threshold_medians)
            if not np.any(supra):
                continue
            labeled, n_comp = nd_label(supra, structure=_CONNECTIVITY_8)
            n_raw_components += int(n_comp)
            slices = find_objects(labeled)
            for cid, slc in enumerate(slices, start=1):
                if slc is None:
                    continue
                f_slc, t_slc = slc
                sub_mask = labeled[f_slc, t_slc] == cid
                t_min = int(t_slc.start)
                t_max = int(t_slc.stop) - 1
                sub_norm = norm_power[tr, f_slc, t_slc]
                masked_vals = np.where(sub_mask, sub_norm, -np.inf)
                flat_peak = int(np.argmax(masked_vals))
                pf_rel, pt_rel = divmod(flat_peak, sub_norm.shape[1])
                f_peak_idx = int(f_slc.start) + pf_rel
                t_peak_idx = int(t_slc.start) + pt_rel
                peak_freq = float(freqs_hz[f_peak_idx])
                dur_s = float(t_max - t_min + 1) / fs
                dur_cycles = dur_s * peak_freq
                if dur_cycles + _CYCLE_TOL < min_cycles:
                    continue
                n_accepted += 1
                burst_mask[tr, f_slc, t_slc] |= sub_mask
                if collect_events:
                    f_min = int(f_slc.start)
                    f_max = int(f_slc.stop) - 1
                    peak_med = float(norm_power[tr, f_peak_idx, t_peak_idx])
                    peak_raw = _rescale_power_scalar(
                        float(power_scaled[tr, f_peak_idx, t_peak_idx]), log_scale_sq
                    )
                    events.append(
                        {
                            "trial_index": int(tr),
                            "onset_s": float(t_min) / fs,
                            "offset_s": float(t_max + 1) / fs,
                            "peak_time_s": float(t_peak_idx) / fs,
                            "duration_ms": dur_s * 1000.0,
                            "duration_cycles": dur_cycles,
                            "peak_freq_hz": peak_freq,
                            "freq_span_hz": float(freqs_hz[f_max] - freqs_hz[f_min]),
                            "peak_power_medians": peak_med,
                            "peak_power_raw": peak_raw,
                        }
                    )

    if collect_events and events:
        events.sort(key=lambda e: (e["trial_index"], e["onset_s"], e["peak_freq_hz"]))

    burst_rate_hz = float(n_accepted) / valid_duration_s if valid_duration_s > 0.0 else float("nan")
    burst_occupancy = (
        float(np.sum(burst_mask)) / float(n_trials * n_usable_ft) if n_usable_ft > 0 else float("nan")
    )
    burst_time_occupancy = (
        float(np.sum(np.any(burst_mask, axis=1))) / float(n_trials * n_usable_t)
        if n_usable_t > 0
        else float("nan")
    )
    return {
        "norm_power": norm_power,
        "median_scaled": median_scaled,
        "burst_mask": burst_mask,
        "events": events,
        "n_bursts": n_accepted,
        "burst_rate_hz": burst_rate_hz,
        "burst_occupancy": burst_occupancy,
        "burst_time_occupancy": burst_time_occupancy,
        "valid_duration_s": valid_duration_s,
        "valid_duration_per_freq_s": valid_duration_per_freq_s,
        "n_usable_freqs": n_usable_freqs,
        "n_usable_ft_cells": n_usable_ft,
        "n_raw_components": n_raw_components,
    }


def _run_phase_randomized_surrogates(
    arr_scaled: np.ndarray,
    coi_mask_2d: np.ndarray,
    freqs_hz: np.ndarray,
    n_cycles_arr: np.ndarray,
    fs: float,
    threshold_medians: float,
    min_cycles: float,
    coi_sigma: Optional[float],
    obs_occupancy: float,
    obs_rate: float,
    n_surr: int,
    gen: np.random.Generator,
) -> Dict[str, Any]:
    """PSD-matched Fourier phase-randomized stationary Gaussian surrogates (Theiler et al., 1992)."""
    n_trials, n_times = arr_scaled.shape
    spec = np.fft.rfft(arr_scaled, axis=-1)
    mag = np.abs(spec)
    n_rfft = spec.shape[-1]
    hi = n_rfft - 1 if (n_times % 2 == 0) else n_rfft

    surr_occ = np.empty(n_surr, dtype=np.float64)
    surr_rate = np.empty(n_surr, dtype=np.float64)
    for b in range(n_surr):
        surr_spec = spec.copy()
        if hi > 1:
            phases = gen.uniform(0.0, 2.0 * np.pi, size=(n_trials, hi - 1))
            surr_spec[:, 1:hi] = mag[:, 1:hi] * np.exp(1j * phases)
        surr_data = np.fft.irfft(surr_spec, n=n_times, axis=-1)
        # Suppress duplicate coi_sigma RuntimeWarnings already emitted on the observed TFR.
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message=".*coi_sigma.*", category=RuntimeWarning)
            tfr_b = complex_tfr(
                surr_data,
                fs,
                freqs_hz=freqs_hz,
                n_cycles=n_cycles_arr,
                time_axis=-1,
                normalization="amplitude",
                coi_sigma=coi_sigma,
            )
        p_b = np.abs(tfr_b.z) ** 2
        surr_med_b = np.median(surr_data, axis=-1, keepdims=True)
        med_sq_b = float(np.median((surr_data - surr_med_b) ** 2))
        s_floor_b = max(_SILENT_ABS_FLOOR, _SILENT_REL_FLOOR * med_sq_b)
        det_b = _detect_bursts_from_power(
            p_b,
            coi_mask_2d,
            freqs_hz,
            fs,
            threshold_medians,
            min_cycles,
            silent_floor=s_floor_b,
            log_scale_sq=0.0,
            collect_events=False,
        )
        surr_occ[b] = det_b["burst_occupancy"]
        surr_rate[b] = det_b["burst_rate_hz"]

    valid_occ = surr_occ[np.isfinite(surr_occ)]
    valid_rate = surr_rate[np.isfinite(surr_rate)]
    if valid_occ.size > 0 and np.isfinite(obs_occupancy):
        p_occ = float(
            _p_from_count(
                _count_at_least_as_extreme(valid_occ, obs_occupancy, "greater"),
                int(valid_occ.size),
                "greater",
            )
        )
        occ_mean = float(np.mean(valid_occ))
        occ_std = float(np.std(valid_occ, ddof=1)) if valid_occ.size > 1 else float("nan")
    else:
        p_occ = occ_mean = occ_std = float("nan")

    if valid_rate.size > 0 and np.isfinite(obs_rate):
        p_rate = float(
            _p_from_count(
                _count_at_least_as_extreme(valid_rate, obs_rate, "greater"),
                int(valid_rate.size),
                "greater",
            )
        )
        rate_mean = float(np.mean(valid_rate))
        rate_std = float(np.std(valid_rate, ddof=1)) if valid_rate.size > 1 else float("nan")
    else:
        p_rate = rate_mean = rate_std = float("nan")

    return {
        "p_occupancy": p_occ,
        "p_rate": p_rate,
        "surrogate_occupancy_mean": occ_mean,
        "surrogate_occupancy_std": occ_std,
        "surrogate_rate_mean": rate_mean,
        "surrogate_rate_std": rate_std,
        "n_valid_surrogates_occupancy": int(valid_occ.size),
        "n_valid_surrogates_rate": int(valid_rate.size),
    }


@dataclass
class OscillatoryBurstsResult(DictAccessMixin):
    """Result of :func:`oscillatory_bursts`.

    Attributes:
        freqs_hz: Evaluated Morlet wavelet frequencies in Hz, shape ``(n_freqs,)``.
        times_s: Time vector ``np.arange(n_times) / fs`` in seconds, shape ``(n_times,)``.
        norm_power: Morlet power normalized by the frequency-wise COI-valid median
            power (dimensionless multiples of median; ``NaN`` at frequencies with
            no usable COI-valid samples or silent median power), shape
            ``(n_freqs, n_times)`` for 1-D inputs or ``(n_trials, n_freqs, n_times)``
            for 2-D inputs. Strictly scale-invariant across finite float64 signals.
        median_power: Raw frequency-wise COI-valid median power in input units squared,
            shape ``(n_freqs,)`` (saturates to ``inf`` or ``0.0`` when raw squared
            amplitude leaves finite float64 range outside ``~[2.2e-162, 1.3e154]``).
        burst_mask: Boolean mask of cells belonging to accepted bursts after
            ``min_cycles`` filtering, same shape as ``norm_power``.
        coi_mask: Boolean cone-of-influence validity mask, shape ``(n_freqs, n_times)``
            (all ``True`` when ``exclude_coi=False``).
        events: List of per-burst dictionaries sorted by ``(trial_index, onset_s,
            peak_freq_hz)``, each holding ``trial_index``, ``onset_s``, ``offset_s``,
            ``peak_time_s``, ``duration_ms`` (bounding-box span
            ``(t_max - t_min + 1) / fs * 1000``), ``duration_cycles``
            (``duration_s * peak_freq_hz``), ``peak_freq_hz`` (peak ties broken by
            lowest frequency then earliest time), ``freq_span_hz`` (bounding-box
            ``freqs_hz[f_max] - freqs_hz[f_min]``; ``0.0`` for single-bin bursts),
            ``peak_power_medians``, and ``peak_power_raw``.
        n_bursts: Total count of accepted bursts across all trials.
        burst_rate_hz: Accepted bursts divided by the union COI-valid observation
            duration ``diagnostics["valid_duration_s"]`` across all trials (``NaN``
            if no valid observation time remains). Under constant ``n_cycles``,
            lower frequencies have wider COIs and contribute over a smaller fraction
            of that union denominator; inspect ``diagnostics["valid_duration_per_freq_s"]``.
        burst_occupancy: Fraction of usable COI-valid ``(freq, time)`` cells inside
            accepted bursts (weights frequencies proportionally to their COI-valid
            sample counts; ``NaN`` if none usable).
        burst_time_occupancy: Scalar fraction of union-valid time samples across
            trials having at least one active burst at any usable frequency (``NaN``
            if none usable). Reduce ``burst_mask`` across trials to obtain a
            time-resolved ``(n_times,)`` burst-probability curve.
        median_duration_ms: Median burst duration in ms across accepted bursts
            (``NaN`` when ``n_bursts == 0``).
        median_peak_freq_hz: Median burst peak frequency in Hz (``NaN`` if none).
        median_freq_span_hz: Median burst frequency span in Hz (``NaN`` if none).
        median_peak_power_medians: Median burst peak power in multiples of frequency
            median (``NaN`` if none).
        p_occupancy: One-sided (``"greater"``) Phipson-Smyth p-value testing whether
            ``burst_occupancy`` exceeds PSD-matched Fourier phase-randomized
            stationary linear Gaussian surrogates (Theiler et al., 1992 Algorithm 1)
            when ``n_surrogates > 0``, else ``None``.
        p_rate: One-sided (``"greater"``) Phipson-Smyth p-value for ``burst_rate_hz``
            when ``n_surrogates > 0``, else ``None``.
        surrogate_occupancy_mean: Mean surrogate ``burst_occupancy`` when
            ``n_surrogates > 0``, else ``None``.
        surrogate_occupancy_std: Sample SD (``ddof=1``; ``NaN`` if ``< 2`` valid
            surrogates) of surrogate ``burst_occupancy`` when ``n_surrogates > 0``,
            else ``None``.
        surrogate_rate_mean: Mean surrogate ``burst_rate_hz`` when ``n_surrogates > 0``,
            else ``None``.
        surrogate_rate_std: Sample SD (``ddof=1``; ``NaN`` if ``< 2`` valid
            surrogates) of surrogate ``burst_rate_hz`` when ``n_surrogates > 0``,
            else ``None``.
        seed_entropy: Integer entropy reproducing phase-randomized surrogates when
            passed back as ``rng=``.
        n_trials: Number of trials (``1`` for 1-D input).
        n_times: Number of time samples per trial.
        fs: Sampling frequency in Hz.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: Quality diagnostics including ``is_1d_input``, ``valid_duration_s``,
            ``valid_duration_per_freq_s``, ``n_usable_freqs``, ``n_usable_ft_cells``,
            ``n_raw_components_before_min_cycles``, ``flat_signal``, ``all_coi_masked``,
            ``n_valid_surrogates_occupancy``, ``n_valid_surrogates_rate``, and
            ``expected_gaussian_crossing_fraction`` (``2^(-threshold_medians)``).
    """

    freqs_hz: np.ndarray
    times_s: np.ndarray
    norm_power: np.ndarray
    median_power: np.ndarray
    burst_mask: np.ndarray
    coi_mask: np.ndarray
    events: List[Dict[str, Any]]
    n_bursts: int
    burst_rate_hz: float
    burst_occupancy: float
    burst_time_occupancy: float
    median_duration_ms: float
    median_peak_freq_hz: float
    median_freq_span_hz: float
    median_peak_power_medians: float
    p_occupancy: Optional[float]
    p_rate: Optional[float]
    surrogate_occupancy_mean: Optional[float]
    surrogate_occupancy_std: Optional[float]
    surrogate_rate_mean: Optional[float]
    surrogate_rate_std: Optional[float]
    seed_entropy: int
    n_trials: int
    n_times: int
    fs: float
    params: Dict[str, Any] = field(default_factory=dict)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "freqs_hz": self.freqs_hz.tolist(),
            "times_s": self.times_s.tolist(),
            "norm_power": self.norm_power.tolist(),
            "median_power": self.median_power.tolist(),
            "burst_mask": self.burst_mask.tolist(),
            "coi_mask": self.coi_mask.tolist(),
            "events": deepcopy(self.events),
            "n_bursts": int(self.n_bursts),
            "burst_rate_hz": float(self.burst_rate_hz),
            "burst_occupancy": float(self.burst_occupancy),
            "burst_time_occupancy": float(self.burst_time_occupancy),
            "median_duration_ms": float(self.median_duration_ms),
            "median_peak_freq_hz": float(self.median_peak_freq_hz),
            "median_freq_span_hz": float(self.median_freq_span_hz),
            "median_peak_power_medians": float(self.median_peak_power_medians),
            "p_occupancy": None if self.p_occupancy is None else float(self.p_occupancy),
            "p_rate": None if self.p_rate is None else float(self.p_rate),
            "surrogate_occupancy_mean": (
                None if self.surrogate_occupancy_mean is None else float(self.surrogate_occupancy_mean)
            ),
            "surrogate_occupancy_std": (
                None if self.surrogate_occupancy_std is None else float(self.surrogate_occupancy_std)
            ),
            "surrogate_rate_mean": (
                None if self.surrogate_rate_mean is None else float(self.surrogate_rate_mean)
            ),
            "surrogate_rate_std": (
                None if self.surrogate_rate_std is None else float(self.surrogate_rate_std)
            ),
            "seed_entropy": int(self.seed_entropy),
            "n_trials": int(self.n_trials),
            "n_times": int(self.n_times),
            "fs": float(self.fs),
            "params": deepcopy(self.params),
            "diagnostics": deepcopy(self.diagnostics),
        }


def oscillatory_bursts(
    data: np.ndarray,
    fs: float,
    freqs_hz: Any,
    *,
    n_cycles: Union[float, np.ndarray] = 7.0,
    threshold_medians: float = 6.0,
    min_cycles: float = 1.0,
    exclude_coi: bool = True,
    coi_sigma: Optional[float] = None,
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: str = _OMITTED,
) -> OscillatoryBurstsResult:
    """Detect single-trial transient oscillatory bursts on a Morlet TFR (Shin et al., 2017; Lundqvist et al., 2016).

    Computes a Morlet wavelet time-frequency representation via :func:`jnwb.complex_tfr`,
    normalizes each frequency row by its median power pooled across all trials and
    cone-of-influence-valid time points (Shin et al., 2017), extracts 8-connected
    2-D supra-threshold regions above ``threshold_medians`` (default ``6.0``), and
    retains events whose bounding-box temporal span is at least ``min_cycles`` cycles
    at their peak frequency (default ``1.0``).

    **Scientific qualifications:**
    - For a stationary Gaussian process under well-resolved Morlet quadrature,
      power at each ``(f, t)`` is Exponentially distributed with tail probability
      ``P(power > k * median) = 2^(-k)`` (``1.5625%`` at ``k = 6``). Detecting
      ``n_bursts > 0`` therefore never proves non-stationary bursting on its own;
      set ``n_surrogates > 0`` to test ``burst_occupancy`` and ``burst_rate_hz``
      against PSD-matched Fourier phase-randomized stationary linear Gaussian
      surrogates (Theiler et al., 1992 Algorithm 1).
    - **Phase-randomization null limits:** Plain FT phase randomization preserves
      each trial's empirical amplitude spectrum but Gaussianizes amplitude marginals
      (unlike IAAFT), applies no edge taper (so slow drift, ``1/f^2`` red noise, or
      endpoint jumps can wrap across surrogate trials, mitigated at edges when
      ``exclude_coi=True``), and randomizes trials independently (so stimulus-locked
      evoked responses or trial-to-trial drift also reject H0). A small p-value
      therefore rejects stationary linear Gaussianity, not specifically spontaneous
      oscillatory bursting.
    - A sustained constant-envelope sinusoid evaluated at/near its frequency inside
      COI has constant power equal to its median (``norm_power == 1``) and produces
      zero bursts, separating transient bursts from tonic oscillations.
    - **Component & COI geometry:** Two bursts touching diagonally merge under
      8-connectivity (unlike Shin et al., 2017's separate local-maxima FWHM sizing);
      ``duration_ms`` is the wavelet-convolved bounding-box supra-threshold span
      (widened by ``sigma_t = n_cycles / (2 * pi * f)``), COI masking truncates
      events straddling the COI edge, and under constant ``n_cycles`` wider low-f
      COIs give shorter exposure inside the union ``valid_duration_s`` denominator
      (inspect ``diagnostics["valid_duration_per_freq_s"]``).

    Args:
        data: Real-valued signal array of shape ``(n_times,)`` or
            ``(n_trials, n_times)`` with at least 4 samples.
        fs: Sampling frequency in Hz (finite scalar > 0).
        freqs_hz: 1-D strictly increasing array of wavelet center frequencies in Hz
            strictly inside ``(0, fs / 2)``.
        n_cycles: Morlet wavelet cycle count (positive scalar or 1-D array matching
            ``freqs_hz``; default ``7.0``).
        threshold_medians: Power threshold in multiples of the frequency-wise
            COI-valid median power (finite scalar > 1.0; default ``6.0``).
        min_cycles: Minimum accepted burst duration in cycles at the event's peak
            frequency (finite scalar >= 0.0; default ``1.0``).
        exclude_coi: Exclude samples outside ``complex_tfr``'s cone of influence
            from both median baseline estimation and burst detection (default ``True``).
        coi_sigma: Optional COI half-width multiplier forwarded to
            :func:`jnwb.complex_tfr` (default ``None``, exact kernel support).
        n_surrogates: Number of PSD-matched Fourier phase-randomized stationary
            Gaussian surrogates (``0`` skips surrogate testing; required keyword).
        rng: Random seed (``int``), ``numpy.random.Generator``, or ``None`` for
            fresh OS entropy. Reproducible via ``result.seed_entropy``.
        signal_class: Signal class label (e.g. ``"lfp"``, ``"eeg"``, ``"meg"``,
            ``"ieeg"``, ``"muae"``, ``"spikes"``, ``"generic"``).

    Returns:
        :class:`OscillatoryBurstsResult` with normalized TFR power, burst mask,
        per-event catalog, rate/occupancy/duration/frequency summaries, and
        optional phase-randomized surrogate significance.

    Raises:
        ValueError: On non-numeric/boolean/complex/non-finite inputs, invalid
            shapes, invalid ``fs``/``freqs_hz``/``n_cycles``/``threshold_medians``/
            ``min_cycles``/``exclude_coi``/``coi_sigma``/``n_surrogates``, or
            invalid ``signal_class``.
        TypeError: On omitted ``n_surrogates`` or invalid ``rng`` type.
        IndexError: Propagated from :func:`jnwb.complex_tfr` on invalid time-axis
            indexing.

    References:
        Shin, H., Law, R., Tsutsui, S., Moore, C. I., & Jones, S. R. (2017).
        The rate of transient beta frequency events predicts behavior across
        tasks and species. *eLife*, 6, e29086. doi:10.7554/eLife.29086

        Lundqvist, M., Rose, J., Herman, P., Brincat, S. L., Buschman, T. J.,
        & Miller, E. K. (2016). Gamma and beta bursts underlie working memory.
        *Neuron*, 90(1), 152-164. doi:10.1016/j.neuron.2016.02.028

        Theiler, J., Eubank, S., Longtin, A., Galdrikian, B., & Farmer, J. D.
        (1992). Testing for nonlinearity in time series: the method of surrogate
        data. *Physica D: Nonlinear Phenomena*, 58(1-4), 77-94.
        doi:10.1016/0167-2789(92)90102-S

        Torrence, C., & Compo, G. P. (1998). A practical guide to wavelet
        analysis. *Bulletin of the American Meteorological Society*, 79(1),
        61-78. doi:10.1175/1520-0477(1998)079<0061:APGTWA>2.0.CO;2

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
        zero: calculating exact p-values when permutations are randomly drawn.
        *Statistical Applications in Genetics and Molecular Biology*, 9(1).
        doi:10.2202/1544-6115.1585
    """
    func_name = "oscillatory_bursts"
    _check_signal_class(func_name, signal_class, 1)
    sig_cls = None if signal_class is _OMITTED else str(signal_class)
    arr_2d, is_1d, fs_val, f_arr, nc_arr = _validate_burst_arrays(
        data, fs, freqs_hz, n_cycles, func_name
    )
    thresh_val, min_cyc_val, excl_coi, coi_sig_val, n_surr = _validate_burst_options(
        threshold_medians, min_cycles, exclude_coi, coi_sigma, n_surrogates, func_name
    )
    gen, seed_entropy = recorded_rng(rng, func_name)

    n_trials, n_times = arr_2d.shape
    n_freqs = f_arr.size
    times_s = np.arange(n_times, dtype=np.float64) / fs_val

    # Overflow-safe constant-trace detection and robust median DC centering (Morlet wavelets are DC-admissible).
    pre_scale = float(np.max(np.abs(arr_2d)))
    if pre_scale == 0.0 or bool(np.all(arr_2d == arr_2d[:, :1])):
        flat_signal = True
        arr_scaled = None
        log_scale_sq = 0.0
    else:
        pre_norm = arr_2d / pre_scale
        centered = pre_norm - np.median(pre_norm, axis=-1, keepdims=True)
        rel_scale = float(np.max(np.abs(centered)))
        if rel_scale <= 1e-14:
            flat_signal = True
            arr_scaled = None
            log_scale_sq = 0.0
        else:
            flat_signal = False
            arr_scaled = centered / rel_scale
            log_scale_sq = 2.0 * (float(np.log(pre_scale)) + float(np.log(rel_scale)))

    all_coi_masked = False
    n_valid_surr_occ: Optional[int] = None
    n_valid_surr_rate: Optional[int] = None

    if flat_signal or arr_scaled is None:
        tfr_zero = complex_tfr(
            np.zeros((1, n_times), dtype=np.float64),
            fs_val,
            freqs_hz=f_arr,
            n_cycles=nc_arr,
            time_axis=-1,
            normalization="amplitude",
            coi_sigma=coi_sig_val,
        )
        coi_2d = np.array(tfr_zero.coi_mask[0], dtype=bool) if excl_coi else np.ones((n_freqs, n_times), dtype=bool)
        norm_3d = np.full((n_trials, n_freqs, n_times), np.nan, dtype=np.float64)
        median_raw = np.zeros(n_freqs, dtype=np.float64)
        mask_3d = np.zeros((n_trials, n_freqs, n_times), dtype=bool)
        events: List[Dict[str, Any]] = []
        n_bursts = 0
        burst_rate_hz = float("nan")
        burst_occupancy = float("nan")
        burst_time_occupancy = float("nan")
        valid_duration_s = 0.0
        valid_duration_per_freq_s = [0.0] * n_freqs
        n_usable_freqs = 0
        n_usable_ft = 0
        n_raw_comp = 0
        if n_surr > 0:
            p_occ = p_rate = occ_mean = occ_std = rate_mean = rate_std = float("nan")
            n_valid_surr_occ = 0
            n_valid_surr_rate = 0
        else:
            p_occ = p_rate = occ_mean = occ_std = rate_mean = rate_std = None
    else:
        tfr = complex_tfr(
            arr_scaled,
            fs_val,
            freqs_hz=f_arr,
            n_cycles=nc_arr,
            time_axis=-1,
            normalization="amplitude",
            coi_sigma=coi_sig_val,
        )
        coi_2d = np.array(tfr.coi_mask[0], dtype=bool) if excl_coi else np.ones((n_freqs, n_times), dtype=bool)
        power_scaled = np.abs(tfr.z) ** 2
        # Robust squared-MAD energy reference survives >=1e15 spike outliers while filtering FFT round-off.
        arr_med = np.median(arr_scaled, axis=-1, keepdims=True)
        sig_ref_power = float(np.median((arr_scaled - arr_med) ** 2))
        silent_floor = max(_SILENT_ABS_FLOOR, _SILENT_REL_FLOOR * sig_ref_power)
        det = _detect_bursts_from_power(
            power_scaled,
            coi_2d,
            f_arr,
            fs_val,
            thresh_val,
            min_cyc_val,
            silent_floor=silent_floor,
            log_scale_sq=log_scale_sq,
            collect_events=True,
        )
        norm_3d = det["norm_power"]
        median_raw = _rescale_power_array(det["median_scaled"], log_scale_sq)
        mask_3d = det["burst_mask"]
        events = det["events"]
        n_bursts = det["n_bursts"]
        burst_rate_hz = det["burst_rate_hz"]
        burst_occupancy = det["burst_occupancy"]
        burst_time_occupancy = det["burst_time_occupancy"]
        valid_duration_s = det["valid_duration_s"]
        valid_duration_per_freq_s = det["valid_duration_per_freq_s"]
        n_usable_freqs = det["n_usable_freqs"]
        n_usable_ft = det["n_usable_ft_cells"]
        n_raw_comp = det["n_raw_components"]
        all_coi_masked = bool(not np.any(coi_2d))

        if n_surr > 0:
            if n_usable_ft > 0:
                sres = _run_phase_randomized_surrogates(
                    arr_scaled,
                    coi_2d,
                    f_arr,
                    nc_arr,
                    fs_val,
                    thresh_val,
                    min_cyc_val,
                    coi_sig_val,
                    burst_occupancy,
                    burst_rate_hz,
                    n_surr,
                    gen,
                )
                p_occ = sres["p_occupancy"]
                p_rate = sres["p_rate"]
                occ_mean = sres["surrogate_occupancy_mean"]
                occ_std = sres["surrogate_occupancy_std"]
                rate_mean = sres["surrogate_rate_mean"]
                rate_std = sres["surrogate_rate_std"]
                n_valid_surr_occ = sres["n_valid_surrogates_occupancy"]
                n_valid_surr_rate = sres["n_valid_surrogates_rate"]
            else:
                p_occ = p_rate = occ_mean = occ_std = rate_mean = rate_std = float("nan")
                n_valid_surr_occ = 0
                n_valid_surr_rate = 0
        else:
            p_occ = p_rate = occ_mean = occ_std = rate_mean = rate_std = None

    if n_bursts > 0:
        med_dur_ms = float(np.median([e["duration_ms"] for e in events]))
        med_pk_freq = float(np.median([e["peak_freq_hz"] for e in events]))
        med_fspan = float(np.median([e["freq_span_hz"] for e in events]))
        med_pk_pow = float(np.median([e["peak_power_medians"] for e in events]))
    else:
        med_dur_ms = med_pk_freq = med_fspan = med_pk_pow = float("nan")

    norm_out = norm_3d[0] if is_1d else norm_3d
    mask_out = mask_3d[0] if is_1d else mask_3d
    params: Dict[str, Any] = {
        "fs": fs_val,
        "n_cycles": float(nc_arr[0]) if np.all(nc_arr == nc_arr[0]) else nc_arr.tolist(),
        "threshold_medians": thresh_val,
        "min_cycles": min_cyc_val,
        "exclude_coi": excl_coi,
        "coi_sigma": coi_sig_val,
        "n_surrogates": n_surr,
        "surrogate_scheme": None if n_surr == 0 else "phase_randomization",
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": sig_cls,
    }
    diagnostics: Dict[str, Any] = {
        "is_1d_input": is_1d,
        "valid_duration_s": valid_duration_s,
        "valid_duration_per_freq_s": valid_duration_per_freq_s,
        "n_usable_freqs": n_usable_freqs,
        "n_usable_ft_cells": n_usable_ft,
        "n_raw_components_before_min_cycles": n_raw_comp,
        "flat_signal": flat_signal,
        "all_coi_masked": all_coi_masked,
        "n_valid_surrogates_occupancy": n_valid_surr_occ,
        "n_valid_surrogates_rate": n_valid_surr_rate,
        "expected_gaussian_crossing_fraction": float(2.0 ** (-thresh_val)),
    }
    return OscillatoryBurstsResult(
        freqs_hz=f_arr,
        times_s=times_s,
        norm_power=norm_out,
        median_power=median_raw,
        burst_mask=mask_out,
        coi_mask=coi_2d,
        events=events,
        n_bursts=n_bursts,
        burst_rate_hz=burst_rate_hz,
        burst_occupancy=burst_occupancy,
        burst_time_occupancy=burst_time_occupancy,
        median_duration_ms=med_dur_ms,
        median_peak_freq_hz=med_pk_freq,
        median_freq_span_hz=med_fspan,
        median_peak_power_medians=med_pk_pow,
        p_occupancy=p_occ,
        p_rate=p_rate,
        surrogate_occupancy_mean=occ_mean,
        surrogate_occupancy_std=occ_std,
        surrogate_rate_mean=rate_mean,
        surrogate_rate_std=rate_std,
        seed_entropy=int(seed_entropy),
        n_trials=n_trials,
        n_times=n_times,
        fs=fs_val,
        params=params,
        diagnostics=diagnostics,
    )
