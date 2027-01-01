"""Private computational helpers for :func:`jnwb.spiking.population_coupling`."""

from __future__ import annotations

import math
from typing import Any, Dict, Tuple

import numpy as np
from scipy.ndimage import convolve1d

from ._crossnobis import _contains_masked_element
from ._rsa_ceiling import _contains_bool_element, _is_dataframe_like
from ._spread import is_constant
from .statistics import fdr_correct

_VALID_SURROGATE_METHODS = ("circular_shift", "trial_shuffle")


def _safe_mean(x: np.ndarray) -> float:
    """Overflow/underflow-safe mean of a finite numeric array."""
    arr = np.asarray(x, dtype=np.float64).ravel()
    if arr.size == 0:
        return float("nan")
    max_abs = float(np.max(np.abs(arr)))
    if max_abs == 0.0:
        return 0.0
    return max_abs * float(np.mean(arr / max_abs))


def _safe_std_ddof1(s: np.ndarray, mu: float) -> float:
    """Overflow/underflow-safe sample standard deviation (ddof=1) of a 1-D array."""
    n = s.size
    if n < 2:
        return float("nan")
    sc = s - mu
    max_sc = float(np.max(np.abs(sc)))
    if max_sc == 0.0:
        return 0.0
    return max_sc * float(np.linalg.norm(sc / max_sc)) / math.sqrt(float(n - 1))


def _parse_float_param(
    value: Any,
    name: str,
    *,
    allow_zero: bool,
    func_name: str,
) -> float:
    """Validate a finite real numeric scalar (strictly positive or non-negative)."""
    if (
        isinstance(
            value,
            (bool, np.bool_, str, bytes, dict, set, frozenset, complex, np.complexfloating),
        )
        or _contains_masked_element(value)
        or _is_dataframe_like(value)
    ):
        raise ValueError(
            f"{func_name}: {name} must be a real finite numeric scalar; "
            f"got {type(value).__name__}."
        )
    if _contains_bool_element(value):
        raise ValueError(f"{func_name}: {name} must be real numeric, not boolean.")
    if isinstance(value, np.ndarray):
        if value.ndim != 0 or not np.issubdtype(value.dtype, np.number) or np.iscomplexobj(value):
            raise ValueError(f"{func_name}: {name} must be a real numeric scalar.")
        value = value.item()
    if not isinstance(value, (int, float, np.integer, np.floating)):
        raise ValueError(
            f"{func_name}: {name} must be a real finite numeric scalar; "
            f"got {type(value).__name__}."
        )
    try:
        out = float(value)
    except OverflowError as exc:
        raise ValueError(f"{func_name}: {name} overflows float64.") from exc
    bad = (out < 0.0) if allow_zero else (out <= 0.0)
    if not math.isfinite(out) or bad:
        bound = ">= 0" if allow_zero else "> 0"
        raise ValueError(f"{func_name}: {name} must be finite and {bound}; got {value!r}.")
    return 0.0 if out == 0.0 else out


def _validate_activity_array(activity: Any, func_name: str) -> Tuple[np.ndarray, bool]:
    """Validate a 2-D (n_units, n_bins) or 3-D (n_trials, n_units, n_bins) non-negative array."""
    if (
        isinstance(activity, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(activity)
        or _is_dataframe_like(activity)
    ):
        raise ValueError(
            f"{func_name}: activity must be a 2-D or 3-D real numeric array; "
            f"got {type(activity).__name__}."
        )
    if _contains_bool_element(activity):
        raise ValueError(f"{func_name}: activity must be real numeric, not boolean.")
    try:
        arr = np.asarray(activity)
    except Exception as exc:
        raise ValueError(f"{func_name}: activity must be a real numeric array.") from exc
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(f"{func_name}: activity must be real numeric; got dtype {arr.dtype}.")
    if arr.ndim not in (2, 3):
        raise ValueError(
            f"{func_name}: activity must be 2-D (n_units, n_bins) or "
            f"3-D (n_trials, n_units, n_bins); got shape {arr.shape}."
        )
    try:
        out = np.asarray(arr, dtype=np.float64)
    except OverflowError as exc:
        raise ValueError(f"{func_name}: activity contains values outside float64 range.") from exc
    if not np.all(np.isfinite(out)):
        raise ValueError(f"{func_name}: activity contains non-finite values.")
    if np.any(out < 0.0):
        raise ValueError(
            f"{func_name}: activity must be non-negative (spike counts or non-negative rates)."
        )
    is_3d = out.ndim == 3
    arr_3d = out.copy() if is_3d else out[np.newaxis, :, :].copy()
    n_trials, n_units, n_bins = arr_3d.shape
    if n_trials < 1:
        raise ValueError(f"{func_name}: activity must have at least 1 trial; got {n_trials}.")
    if n_units < 2:
        raise ValueError(
            f"{func_name}: activity must have at least 2 units for leave-one-out "
            f"population coupling; got {n_units}."
        )
    if n_bins < 2:
        raise ValueError(
            f"{func_name}: activity must have at least 2 time bins; got {n_bins}."
        )
    return arr_3d, is_3d


def _validate_pop_coupling_inputs(
    activity: Any,
    bin_ms: Any,
    sigma_ms: Any,
    max_lag_ms: Any,
    n_surrogates: Any,
    surrogate_method: Any,
    func_name: str,
) -> Dict[str, Any]:
    """Validate all inputs for :func:`population_coupling`."""
    arr_3d, is_3d = _validate_activity_array(activity, func_name)
    n_trials, n_units, n_bins = arr_3d.shape

    bin_ms_f = _parse_float_param(bin_ms, "bin_ms", allow_zero=False, func_name=func_name)
    dt_s = bin_ms_f / 1000.0
    if dt_s <= 0.0 or not math.isfinite(dt_s):
        raise ValueError(f"{func_name}: bin_ms={bin_ms_f!r} underflows seconds conversion.")

    if sigma_ms is None:
        sigma_ms_f = 0.0
    else:
        sigma_ms_f = _parse_float_param(
            sigma_ms, "sigma_ms", allow_zero=True, func_name=func_name
        )

    max_lag_f = _parse_float_param(
        max_lag_ms, "max_lag_ms", allow_zero=True, func_name=func_name
    )
    with np.errstate(over="ignore"):
        lag_ratio = max_lag_f / bin_ms_f
    if not math.isfinite(lag_ratio) or lag_ratio >= float(n_bins):
        raise ValueError(
            f"{func_name}: max_lag_ms={max_lag_f:g} must be strictly less than "
            f"recording length ({n_bins} bins at bin_ms={bin_ms_f:g})."
        )
    n_half = math.floor(lag_ratio * (1.0 + 1e-12))
    if n_half >= n_bins:
        raise ValueError(
            f"{func_name}: max_lag_ms={max_lag_f:g} ({n_half} bins) must be strictly "
            f"less than recording length ({n_bins} bins)."
        )

    if isinstance(n_surrogates, (bool, np.bool_)) or not isinstance(
        n_surrogates, (int, np.integer)
    ):
        raise ValueError(
            f"{func_name}: n_surrogates must be a non-negative integer; "
            f"got {n_surrogates!r}."
        )
    n_surr_i = int(n_surrogates)
    if n_surr_i < 0:
        raise ValueError(f"{func_name}: n_surrogates must be >= 0; got {n_surr_i}.")

    if not isinstance(surrogate_method, str) or surrogate_method not in _VALID_SURROGATE_METHODS:
        raise ValueError(
            f"{func_name}: surrogate_method must be one of {_VALID_SURROGATE_METHODS}; "
            f"got {surrogate_method!r}."
        )
    if surrogate_method == "trial_shuffle" and (not is_3d or n_trials < 2):
        raise ValueError(
            f"{func_name}: surrogate_method='trial_shuffle' requires 3-D activity "
            f"(n_trials, n_units, n_bins) with n_trials >= 2."
        )

    with np.errstate(over="ignore"):
        rates = arr_3d / dt_s
    if not np.all(np.isfinite(rates)):
        raise ValueError(
            f"{func_name}: converting activity counts to Hz (activity / dt_s) overflows float64."
        )

    return {
        "arr_3d": arr_3d,
        "rates": rates,
        "is_3d": is_3d,
        "n_trials": n_trials,
        "n_units": n_units,
        "n_bins": n_bins,
        "bin_ms": bin_ms_f,
        "dt_s": dt_s,
        "sigma_ms": sigma_ms_f,
        "max_lag_ms": max_lag_f,
        "n_half": n_half,
        "n_surrogates": n_surr_i,
        "surrogate_method": surrogate_method,
    }


def _smooth_rates_normalized(
    rates: np.ndarray,
    sigma_ms: float,
    bin_ms: float,
) -> np.ndarray:
    """Apply boundary-normalized symmetric Gaussian smoothing along time axis (-1)."""
    if sigma_ms == 0.0:
        return rates.copy()
    n_bins = rates.shape[-1]
    with np.errstate(over="ignore", under="ignore"):
        sigma_bins = sigma_ms / bin_ms
    if not math.isfinite(sigma_bins):
        # Infinite-width limit: uniform mean over all bins per (trial, unit).
        out = np.empty_like(rates)
        for m in range(rates.shape[0]):
            for i in range(rates.shape[1]):
                row = rates[m, i]
                if np.all(row == row[0]):
                    out[m, i] = row
                else:
                    out[m, i] = _safe_mean(row)
        return out
    if sigma_bins <= 0.0:
        return rates.copy()

    max_radius = n_bins - 1
    if sigma_bins >= float(max_radius) / 4.0:
        radius = max_radius
    else:
        radius = max(1, math.ceil(4.0 * sigma_bins))
    offsets = np.arange(-radius, radius + 1, dtype=np.float64)
    with np.errstate(over="ignore", under="ignore"):
        z = offsets / sigma_bins
        kernel = np.exp(-0.5 * (z * z))
    k_sum = float(np.sum(kernel))
    if k_sum <= 0.0 or not math.isfinite(k_sum):
        return rates.copy()
    kernel /= k_sum

    # Center non-constant rows at their median to avoid bin-0 outlier sensitivity
    # and preserve constant rows bit-for-bit without rounding ripple.
    const_mask = np.all(rates == rates[:, :, :1], axis=-1)
    base = np.median(rates, axis=-1, keepdims=True)
    centered = rates - base
    num = convolve1d(centered, kernel, axis=-1, mode="constant", cval=0.0)
    denom = convolve1d(np.ones(n_bins, dtype=np.float64), kernel, mode="constant", cval=0.0)
    out = num / denom[np.newaxis, np.newaxis, :] + base
    if np.any(const_mask):
        out[const_mask] = rates[const_mask]
    return out


def _leave_one_out_sum(smoothed: np.ndarray, func_name: str) -> np.ndarray:
    """Exact subtraction-free leave-one-unit-out sum in O(M * N * T)."""
    prefix = np.zeros_like(smoothed)
    suffix = np.zeros_like(smoothed)
    with np.errstate(over="ignore"):
        np.cumsum(smoothed[:, :-1, :], axis=1, out=prefix[:, 1:, :])
        suffix[:, :-1, :] = np.cumsum(smoothed[:, :0:-1, :], axis=1)[:, ::-1, :]
        loo = prefix + suffix
    if not np.all(np.isfinite(loo)):
        raise ValueError(
            f"{func_name}: leave-one-out population rate sum overflows float64."
        )
    return loo


def _center_loo_rate(loo_rate: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Mean-subtract LOO population rate per unit, zeroing constant units cleanly."""
    n_units = loo_rate.shape[1]
    loo_centered = np.zeros_like(loo_rate)
    cancel_scales = np.zeros(n_units, dtype=np.float64)
    for i in range(n_units):
        sl = loo_rate[:, i, :]
        if is_constant(sl):
            continue
        mu = _safe_mean(sl)
        centered = sl - mu
        loo_centered[:, i, :] = centered
        cancel_scales[i] = float(np.max(np.abs(centered)))
    return loo_centered, cancel_scales


def _compute_stpr_curves(
    arr_3d: np.ndarray,
    loo_centered: np.ndarray,
    n_half: int,
    bin_ms: float,
    func_name: str,
) -> Tuple[np.ndarray, np.ndarray]:
    """Compute scale-safe lag-resolved spike-triggered leave-one-out population rate."""
    n_units = arr_3d.shape[1]
    n_bins = arr_3d.shape[2]
    lags_bins = np.arange(-n_half, n_half + 1, dtype=np.int64)
    lags_ms = lags_bins.astype(np.float64) * bin_ms
    stpr = np.full((n_units, lags_bins.size), np.nan, dtype=np.float64)

    for idx, k in enumerate(lags_bins.tolist()):
        if k >= 0:
            x_sl = arr_3d[:, :, : n_bins - k]
            r_sl = loo_centered[:, :, k:]
        else:
            x_sl = arr_3d[:, :, -k:]
            r_sl = loo_centered[:, :, : n_bins + k]

        with np.errstate(over="ignore"):
            denom = np.sum(x_sl, axis=(0, 2))
        if not np.all(np.isfinite(denom)):
            raise ValueError(f"{func_name}: per-unit activity sum overflows float64.")
        active = denom > 0.0
        if np.any(active):
            w = x_sl[:, active, :] / denom[np.newaxis, active, np.newaxis]
            with np.errstate(over="ignore"):
                vals = np.sum(w * r_sl[:, active, :], axis=(0, 2))
            if not np.all(np.isfinite(vals)):
                raise ValueError(f"{func_name}: weighted stPR sum overflows float64.")
            stpr[active, idx] = vals

    return lags_ms, stpr


def _compute_loo_correlations(
    smoothed: np.ndarray,
    loo_rate: np.ndarray,
) -> np.ndarray:
    """Compute scale-safe zero-lag leave-one-out Pearson correlations per unit."""
    n_units = smoothed.shape[1]
    corr = np.full(n_units, np.nan, dtype=np.float64)
    for i in range(n_units):
        a = smoothed[:, i, :].ravel()
        b = loo_rate[:, i, :].ravel()
        if is_constant(a) or is_constant(b):
            continue
        ac = a - _safe_mean(a)
        bc = b - _safe_mean(b)
        max_a = float(np.max(np.abs(ac)))
        max_b = float(np.max(np.abs(bc)))
        if max_a == 0.0 or max_b == 0.0:
            continue
        ac_s = ac / max_a
        bc_s = bc / max_b
        denom = float(np.linalg.norm(ac_s)) * float(np.linalg.norm(bc_s))
        if denom == 0.0 or not math.isfinite(denom):
            continue
        val = float(np.dot(ac_s, bc_s)) / denom
        corr[i] = float(np.clip(val, -1.0, 1.0))
    return corr


def _circular_shift_surrogates(
    w_zero: np.ndarray,
    loo_centered: np.ndarray,
    active: np.ndarray,
    n_surrogates: int,
    gen: np.random.Generator,
) -> np.ndarray:
    """Fast exact circular-shift surrogates via scale-normalized FFT cross-correlation."""
    n_trials, n_units, n_bins = w_zero.shape
    cc_table = np.zeros((n_trials, n_units, n_bins), dtype=np.float64)
    for m in range(n_trials):
        for i in range(n_units):
            if not active[i]:
                continue
            r_mi = loo_centered[m, i]
            scale_r = float(np.max(np.abs(r_mi)))
            if scale_r == 0.0:
                continue
            w_mi = w_zero[m, i]
            scale_w = float(np.max(np.abs(w_mi)))
            if scale_w == 0.0:
                continue
            if is_constant(w_mi):
                cc_table[m, i] = float(np.dot(w_mi, r_mi))
                continue
            fw = np.fft.rfft(w_mi / scale_w)
            fr = np.fft.rfft(r_mi / scale_r)
            cc = np.fft.irfft(np.conj(fw) * fr, n=n_bins)
            cc_table[m, i] = cc * (scale_w * scale_r)

    shifts = gen.integers(0, n_bins, size=(n_surrogates, n_trials, n_units))
    trial_idx = np.arange(n_trials)[np.newaxis, :, np.newaxis]
    unit_idx = np.arange(n_units)[np.newaxis, np.newaxis, :]
    gathered = cc_table[trial_idx, unit_idx, shifts]
    surr = np.sum(gathered, axis=1)
    surr[:, ~active] = np.nan
    return surr


def _trial_shuffle_surrogates(
    w_zero: np.ndarray,
    loo_centered: np.ndarray,
    coupling: np.ndarray,
    active: np.ndarray,
    n_surrogates: int,
    gen: np.random.Generator,
) -> np.ndarray:
    """Exact trial-shuffle surrogates permuting each unit's trials against fixed LOO rates."""
    n_trials, n_units, _ = w_zero.shape
    pair_mat = np.einsum("ait,bit->iab", w_zero, loo_centered)
    trial_idx = np.arange(n_trials)
    surr = np.full((n_surrogates, n_units), np.nan, dtype=np.float64)
    for i in range(n_units):
        if not active[i]:
            continue
        # If unit i has identical activity across all trials, every permutation
        # gives the exact same value; draw permutations to keep RNG stream aligned.
        identical_trials = bool(np.all(w_zero[:, i, :] == w_zero[0:1, i, :]))
        p_i = pair_mat[i]
        for b in range(n_surrogates):
            perm = gen.permutation(n_trials)
            if identical_trials:
                surr[b, i] = float(coupling[i])
            else:
                surr[b, i] = float(np.sum(p_i[perm, trial_idx]))
    return surr


def _summarize_surrogates(
    coupling: np.ndarray,
    surr: np.ndarray,
    active: np.ndarray,
    cancel_scales: np.ndarray,
) -> Dict[str, np.ndarray]:
    """Compute exchangeable two-sided and upper-tail Phipson-Smyth p-values and BH-FDR q-values."""
    n_surrogates, n_units = surr.shape
    surr_mean = np.full(n_units, np.nan, dtype=np.float64)
    surr_std = np.full(n_units, np.nan, dtype=np.float64)
    excess = np.full(n_units, np.nan, dtype=np.float64)
    z_scores = np.full(n_units, np.nan, dtype=np.float64)
    p_values = np.full(n_units, np.nan, dtype=np.float64)
    p_positive = np.full(n_units, np.nan, dtype=np.float64)
    q_values = np.full(n_units, np.nan, dtype=np.float64)

    for i in range(n_units):
        if not active[i] or not math.isfinite(coupling[i]):
            continue
        obs = float(coupling[i])
        s = surr[:, i]
        mu = _safe_mean(s)
        surr_mean[i] = mu
        excess[i] = obs - mu
        ref_scale = max(abs(obs), float(np.max(np.abs(s))), float(cancel_scales[i]))
        tol = 1e-12 * ref_scale
        surr_flat = is_constant(s) or (float(np.ptp(s)) <= tol)

        if n_surrogates >= 2:
            sd = 0.0 if surr_flat else _safe_std_ddof1(s, mu)
            surr_std[i] = sd
            if sd > 0.0 and not surr_flat:
                z_scores[i] = (obs - mu) / sd

        p_positive[i] = (1.0 + float(np.sum(s >= obs - tol))) / (n_surrogates + 1.0)

        mu_pool = obs + (mu - obs) * (float(n_surrogates) / float(n_surrogates + 1))
        obs_dev = abs(obs - mu_pool)
        null_dev = np.abs(s - mu_pool)
        tol_dev = max(tol, 1e-12 * max(obs_dev, float(np.max(null_dev))))
        p_values[i] = (1.0 + float(np.sum(null_dev >= obs_dev - tol_dev))) / (n_surrogates + 1.0)

    valid_mask = np.isfinite(p_values)
    if np.any(valid_mask):
        q_values[valid_mask] = fdr_correct(p_values[valid_mask], method="bh")

    return {
        "surrogate_mean": surr_mean,
        "surrogate_std": surr_std,
        "excess_coupling": excess,
        "z_scores": z_scores,
        "p_values": p_values,
        "p_positive": p_positive,
        "q_values": q_values,
    }


def _compute_population_coupling(
    cfg: Dict[str, Any],
    gen: np.random.Generator,
    func_name: str = "population_coupling",
) -> Dict[str, Any]:
    """Core numerical engine for :func:`population_coupling`."""
    arr_3d = cfg["arr_3d"]
    rates = cfg["rates"]
    n_units = cfg["n_units"]
    bin_ms = cfg["bin_ms"]
    sigma_ms = cfg["sigma_ms"]
    n_half = cfg["n_half"]
    n_surrogates = cfg["n_surrogates"]
    surrogate_method = cfg["surrogate_method"]

    smoothed = _smooth_rates_normalized(rates, sigma_ms, bin_ms)
    loo_rate = _leave_one_out_sum(smoothed, func_name)
    loo_centered, cancel_scales = _center_loo_rate(loo_rate)

    lags_ms, stpr = _compute_stpr_curves(arr_3d, loo_centered, n_half, bin_ms, func_name)
    coupling = stpr[:, n_half].copy()
    correlation = _compute_loo_correlations(smoothed, loo_rate)

    with np.errstate(over="ignore"):
        spike_counts = np.sum(arr_3d, axis=(0, 2))
    if not np.all(np.isfinite(spike_counts)):
        raise ValueError(f"{func_name}: per-unit activity sum overflows float64.")
    mean_rates_hz = np.array([_safe_mean(rates[:, i, :]) for i in range(n_units)], dtype=np.float64)
    active = spike_counts > 0.0

    peak_coupling = np.full(n_units, np.nan, dtype=np.float64)
    peak_lag_ms = np.full(n_units, np.nan, dtype=np.float64)
    for i in range(n_units):
        row = stpr[i]
        finite = np.isfinite(row)
        if not np.any(finite):
            continue
        if lags_ms.size == 1:
            peak_coupling[i] = float(row[0])
            peak_lag_ms[i] = float(lags_ms[0])
        elif is_constant(row[finite]):
            peak_coupling[i] = float(row[n_half]) if finite[n_half] else float(row[finite][0])
            peak_lag_ms[i] = float("nan")
        else:
            best_idx = int(np.nanargmax(row))
            peak_coupling[i] = float(row[best_idx])
            peak_lag_ms[i] = float(lags_ms[best_idx])

    surr_out: Dict[str, Any] = {
        "surrogate_mean": None,
        "surrogate_std": None,
        "excess_coupling": None,
        "z_scores": None,
        "p_values": None,
        "p_positive": None,
        "q_values": None,
    }
    if n_surrogates > 0:
        w_zero = np.zeros_like(arr_3d)
        if np.any(active):
            w_zero[:, active, :] = (
                arr_3d[:, active, :] / spike_counts[np.newaxis, active, np.newaxis]
            )
        if surrogate_method == "circular_shift":
            surr = _circular_shift_surrogates(w_zero, loo_centered, active, n_surrogates, gen)
        elif surrogate_method == "trial_shuffle":
            surr = _trial_shuffle_surrogates(
                w_zero, loo_centered, coupling, active, n_surrogates, gen
            )
        else:
            raise ValueError(f"Unsupported surrogate_method: {surrogate_method!r}.")
        surr_out = _summarize_surrogates(coupling, surr, active, cancel_scales)

    return {
        "coupling": coupling,
        "stpr": stpr,
        "lags_ms": lags_ms,
        "peak_coupling": peak_coupling,
        "peak_lag_ms": peak_lag_ms,
        "correlation": correlation,
        "spike_counts": spike_counts,
        "mean_rates_hz": mean_rates_hz,
        **surr_out,
    }
