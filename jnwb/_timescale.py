"""Private computational helpers for :func:`jnwb.spiking.intrinsic_timescale`."""

from __future__ import annotations

import math
import sys
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from scipy.optimize import minimize_scalar

from ._crossnobis import _contains_masked_element
from ._pop_coupling import _parse_float_param, _safe_mean, _safe_std_ddof1
from ._rsa_ceiling import _contains_bool_element, _is_dataframe_like
from ._spread import is_constant, r_squared

_MIN_GRID_POINTS = 64
_MAX_GRID_POINTS = 512
_MAX_REFINE_BRACKETS = 6
_BOUND_FRAC_TOL = 1e-4
_BOUND_LOG_CAP = 1e-3
_LOG_FLOAT_MAX = math.log(sys.float_info.max)


def _safe_exp(x: float) -> float:
    """Overflow-safe math.exp clamped to finite float64 range."""
    if x >= _LOG_FLOAT_MAX:
        return sys.float_info.max
    if x <= -745.0:
        return 0.0
    return math.exp(x)


def _validate_activity_nd(activity: Any, func_name: str) -> Tuple[np.ndarray, str]:
    """Validate 1-D (n_bins,), 2-D (n_trials, n_bins), or 3-D (n_trials, n_units, n_bins) input."""
    if (
        isinstance(activity, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(activity)
        or _is_dataframe_like(activity)
    ):
        raise ValueError(
            f"{func_name}: activity must be a 1-D, 2-D, or 3-D real numeric array; "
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
    if arr.ndim not in (1, 2, 3):
        raise ValueError(
            f"{func_name}: activity must be 1-D (n_bins,), 2-D (n_trials, n_bins), or "
            f"3-D (n_trials, n_units, n_bins); got shape {arr.shape}."
        )
    try:
        out = np.asarray(arr, dtype=np.float64)
    except OverflowError as exc:
        raise ValueError(f"{func_name}: activity contains values outside float64 range.") from exc
    if not np.all(np.isfinite(out)):
        raise ValueError(f"{func_name}: activity contains non-finite values.")

    if out.ndim == 1:
        if out.size < 6:
            raise ValueError(
                f"{func_name}: 1-D continuous activity requires at least 6 time bins; "
                f"got {out.size}."
            )
        return out.copy(), "continuous"

    arr_3d = out[:, np.newaxis, :].copy() if out.ndim == 2 else out.copy()
    n_trials, n_units, n_bins = arr_3d.shape
    if n_trials < 2:
        raise ValueError(
            f"{func_name}: across-trial activity requires n_trials >= 2; got {n_trials}."
        )
    if n_units < 1:
        raise ValueError(f"{func_name}: activity requires n_units >= 1; got {n_units}.")
    if n_bins < 4:
        raise ValueError(
            f"{func_name}: across-trial activity requires n_bins >= 4; got {n_bins}."
        )
    return arr_3d, "across_trials"


def _parse_lag_range(
    min_lag_ms: Any,
    max_lag_ms: Any,
    bin_ms: float,
    n_bins: int,
    estimation_mode: str,
    func_name: str,
) -> Tuple[int, int]:
    """Validate and resolve integer lag bounds [k_min, k_max] in bins."""
    max_possible_k = (n_bins - 3) if estimation_mode == "continuous" else (n_bins - 1)

    if min_lag_ms is None:
        k_min = 1
    else:
        min_f = _parse_float_param(min_lag_ms, "min_lag_ms", allow_zero=False, func_name=func_name)
        with np.errstate(over="ignore"):
            min_ratio = min_f / bin_ms
        if not math.isfinite(min_ratio) or min_ratio > float(max_possible_k) * (1.0 + 1e-12):
            raise ValueError(
                f"{func_name}: min_lag_ms={min_f:g} exceeds usable lag range "
                f"({max_possible_k} bins at bin_ms={bin_ms:g})."
            )
        k_min = max(1, math.ceil(min_ratio * (1.0 - 1e-12)))

    if max_lag_ms is None:
        k_max = max_possible_k
    else:
        max_f = _parse_float_param(max_lag_ms, "max_lag_ms", allow_zero=False, func_name=func_name)
        with np.errstate(over="ignore"):
            max_ratio = max_f / bin_ms
        if not math.isfinite(max_ratio) or max_ratio > float(max_possible_k) * (1.0 + 1e-12):
            raise ValueError(
                f"{func_name}: max_lag_ms={max_f:g} exceeds maximum usable lag "
                f"({max_possible_k} bins at bin_ms={bin_ms:g})."
            )
        k_max = min(max_possible_k, math.floor(max_ratio * (1.0 + 1e-12)))

    if k_max - k_min + 1 < 3:
        raise ValueError(
            f"{func_name}: at least 3 lags are required between min_lag_ms and max_lag_ms "
            f"(got k_min={k_min}, k_max={k_max})."
        )
    return k_min, k_max


def _parse_tau_bounds(
    tau_bounds_ms: Any,
    bin_ms: float,
    max_eval_lag_ms: float,
    func_name: str,
) -> Tuple[float, float]:
    """Validate or construct (tau_lo_ms, tau_hi_ms) bounds."""
    if tau_bounds_ms is None:
        lo = max(0.25 * bin_ms, sys.float_info.min)
        with np.errstate(over="ignore"):
            hi = 5.0 * max_eval_lag_ms
        if not math.isfinite(hi) or hi <= lo:
            hi = max_eval_lag_ms
        if not math.isfinite(lo) or lo <= 0.0 or not math.isfinite(hi) or lo >= hi:
            raise ValueError(
                f"{func_name}: default tau_bounds_ms could not be formed for bin_ms={bin_ms:g}."
            )
        return lo, hi

    if (
        isinstance(tau_bounds_ms, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(tau_bounds_ms)
        or _is_dataframe_like(tau_bounds_ms)
    ):
        raise ValueError(f"{func_name}: tau_bounds_ms must be a 2-tuple (lo_ms, hi_ms).")
    try:
        seq = list(tau_bounds_ms)
    except TypeError as exc:
        raise ValueError(f"{func_name}: tau_bounds_ms must be a 2-tuple (lo_ms, hi_ms).") from exc
    if len(seq) != 2:
        raise ValueError(
            f"{func_name}: tau_bounds_ms must have exactly 2 elements; got {len(seq)}."
        )
    lo = _parse_float_param(seq[0], "tau_bounds_ms[0]", allow_zero=False, func_name=func_name)
    hi = _parse_float_param(seq[1], "tau_bounds_ms[1]", allow_zero=False, func_name=func_name)
    if not lo < hi:
        raise ValueError(
            f"{func_name}: tau_bounds_ms requires lo < hi; got ({lo:g}, {hi:g})."
        )
    return lo, hi


def _validate_timescale_inputs(
    activity: Any,
    bin_ms: Any,
    max_lag_ms: Any,
    min_lag_ms: Any,
    tau_bounds_ms: Any,
    n_bootstrap: Any,
    ci_level: Any,
    func_name: str,
) -> Dict[str, Any]:
    """Validate all inputs for :func:`intrinsic_timescale`."""
    arr, estimation_mode = _validate_activity_nd(activity, func_name)
    bin_ms_f = _parse_float_param(bin_ms, "bin_ms", allow_zero=False, func_name=func_name)

    if estimation_mode == "continuous":
        n_trials, n_units, n_bins = 1, 1, int(arr.size)
    else:
        n_trials, n_units, n_bins = (int(arr.shape[0]), int(arr.shape[1]), int(arr.shape[2]))

    k_min, k_max = _parse_lag_range(
        min_lag_ms, max_lag_ms, bin_ms_f, n_bins, estimation_mode, func_name
    )
    with np.errstate(over="ignore"):
        max_eval_lag_ms = float(k_max) * bin_ms_f
    if not math.isfinite(max_eval_lag_ms):
        raise ValueError(f"{func_name}: k_max * bin_ms overflows float64.")

    tau_lo, tau_hi = _parse_tau_bounds(tau_bounds_ms, bin_ms_f, max_eval_lag_ms, func_name)

    if isinstance(n_bootstrap, (bool, np.bool_)) or not isinstance(
        n_bootstrap, (int, np.integer)
    ):
        raise ValueError(
            f"{func_name}: n_bootstrap must be a non-negative integer; got {n_bootstrap!r}."
        )
    n_boot_i = int(n_bootstrap)
    if n_boot_i < 0:
        raise ValueError(f"{func_name}: n_bootstrap must be >= 0; got {n_boot_i}.")
    if n_boot_i > 0 and estimation_mode == "continuous":
        raise ValueError(
            f"{func_name}: n_bootstrap > 0 requires 2-D or 3-D across-trial input "
            "(n_trials >= 2); IID bin resampling is invalid for autocorrelated 1-D series."
        )

    ci_f = _parse_float_param(ci_level, "ci_level", allow_zero=False, func_name=func_name)
    if ci_f >= 1.0:
        raise ValueError(f"{func_name}: ci_level must be strictly in (0, 1); got {ci_f!r}.")

    return {
        "arr": arr,
        "estimation_mode": estimation_mode,
        "n_trials": n_trials,
        "n_units": n_units,
        "n_bins": n_bins,
        "bin_ms": bin_ms_f,
        "k_min": k_min,
        "k_max": k_max,
        "tau_bounds_ms": (tau_lo, tau_hi),
        "n_bootstrap": n_boot_i,
        "ci_level": ci_f,
    }


def _safe_unit_centered(vec: np.ndarray) -> Optional[np.ndarray]:
    """Scale-before-center unit-norm vector; returns None if constant or zero spread."""
    if vec.size < 2 or is_constant(vec):
        return None
    max_abs = float(np.max(np.abs(vec)))
    if max_abs == 0.0:
        return None
    scaled = vec / max_abs
    centered = scaled - float(np.mean(scaled))
    max_c = float(np.max(np.abs(centered)))
    if max_c == 0.0:
        return None
    cs = centered / max_c
    nrm = float(np.linalg.norm(cs))
    if nrm == 0.0 or not math.isfinite(nrm):
        return None
    return cs / nrm


def _safe_pearson_1d(a: np.ndarray, b: np.ndarray) -> float:
    """Scale- and constant-safe Pearson correlation between two equal-length 1-D arrays."""
    ua = _safe_unit_centered(a)
    if ua is None:
        return float("nan")
    ub = _safe_unit_centered(b)
    if ub is None:
        return float("nan")
    return float(np.clip(float(np.dot(ua, ub)), -1.0, 1.0))


def _continuous_acf(x: np.ndarray, lags_bins: np.ndarray) -> np.ndarray:
    """Compute sample lag autocorrelation on a 1-D continuous series."""
    n_bins = x.size
    acf = np.full(lags_bins.size, np.nan, dtype=np.float64)
    for idx, k in enumerate(lags_bins.tolist()):
        acf[idx] = _safe_pearson_1d(x[: n_bins - k], x[k:])
    return acf


def _unit_across_trial_acf(
    x_mt: np.ndarray,
    lags_bins: np.ndarray,
    *,
    return_pair_sem: bool = False,
) -> Tuple[np.ndarray, Optional[np.ndarray]]:
    """Compute Murray et al. (2014) across-trial lag autocorrelation for one unit (M, T)."""
    n_trials, n_bins = x_mt.shape
    z_mt = np.zeros((n_trials, n_bins), dtype=np.float64)
    valid_bin = np.zeros(n_bins, dtype=bool)

    for t in range(n_bins):
        u_col = _safe_unit_centered(x_mt[:, t])
        if u_col is None:
            continue
        z_mt[:, t] = u_col
        valid_bin[t] = True

    corr_mat = np.clip(z_mt.T @ z_mt, -1.0, 1.0)
    acf = np.full(lags_bins.size, np.nan, dtype=np.float64)
    sem = np.full(lags_bins.size, np.nan, dtype=np.float64) if return_pair_sem else None

    for idx, k in enumerate(lags_bins.tolist()):
        pair_ok = valid_bin[: n_bins - k] & valid_bin[k:]
        if not np.any(pair_ok):
            continue
        vals = np.diagonal(corr_mat, offset=k)[pair_ok]
        mu = float(np.mean(vals))
        acf[idx] = mu
        if sem is not None and vals.size >= 2:
            sem[idx] = _safe_std_ddof1(vals, mu) / math.sqrt(float(vals.size))

    return acf, sem


def _population_across_trial_acf(
    arr_3d: np.ndarray,
    lags_bins: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute per-unit and pooled across-trial autocorrelation for (M, U, T)."""
    n_units = arr_3d.shape[1]
    n_lags = lags_bins.size
    unit_acf = np.full((n_units, n_lags), np.nan, dtype=np.float64)

    if n_units == 1:
        u_acf, u_sem = _unit_across_trial_acf(arr_3d[:, 0, :], lags_bins, return_pair_sem=True)
        unit_acf[0] = u_acf
        assert u_sem is not None
        return u_acf.copy(), u_sem, unit_acf

    for u in range(n_units):
        u_acf, _ = _unit_across_trial_acf(arr_3d[:, u, :], lags_bins, return_pair_sem=False)
        unit_acf[u] = u_acf

    acf = np.full(n_lags, np.nan, dtype=np.float64)
    acf_sem = np.full(n_lags, np.nan, dtype=np.float64)
    for idx in range(n_lags):
        col = unit_acf[:, idx]
        finite = np.isfinite(col)
        n_v = int(np.sum(finite))
        if n_v == 0:
            continue
        vals = col[finite]
        mu = float(np.mean(vals))
        acf[idx] = mu
        if n_v >= 2:
            acf_sem[idx] = _safe_std_ddof1(vals, mu) / math.sqrt(float(n_v))

    return acf, acf_sem, unit_acf


def _varproj_eval(
    log_tau: float,
    lags_v: np.ndarray,
    y_mean: float,
    yc: np.ndarray,
    ss_tot: float,
) -> Tuple[float, float, float, float, float]:
    """Cancellation-free variable-projection SSE via expm1(-dt/tau) and scaled hc.

    Returns ``(sse, amp, offset, amp_scaled, h_mean_and_scale)`` where
    ``amp_scaled`` is the O(1) coefficient on ``hc / max_hc``.
    """
    tau = _safe_exp(log_tau)
    if tau <= 0.0:
        return ss_tot, 0.0, y_mean, 0.0, 0.0
    with np.errstate(over="ignore", under="ignore"):
        h = np.expm1(-lags_v / tau)
    h_mean = float(np.mean(h))
    hc = h - h_mean
    max_hc = float(np.max(np.abs(hc)))
    if max_hc == 0.0 or not math.isfinite(max_hc):
        return ss_tot, 0.0, y_mean, 0.0, 0.0

    u = hc / max_hc
    denom_u = float(np.dot(u, u))
    if denom_u <= 0.0 or not math.isfinite(denom_u):
        return ss_tot, 0.0, y_mean, 0.0, 0.0

    amp_scaled = float(np.dot(u, yc)) / denom_u
    if not math.isfinite(amp_scaled) or amp_scaled <= 0.0:
        return ss_tot, 0.0, y_mean, 0.0, 0.0

    resid = yc - amp_scaled * u
    sse = float(np.dot(resid, resid))
    with np.errstate(over="ignore"):
        amp = amp_scaled / max_hc
        offset = y_mean - amp * (1.0 + h_mean)
    if not (math.isfinite(amp) and math.isfinite(offset)):
        return ss_tot, 0.0, y_mean, 0.0, 0.0
    return sse, amp, offset, amp_scaled, max_hc


def _select_refinement_brackets(
    grid: np.ndarray,
    grid_sse: np.ndarray,
    ss_tot: float,
) -> List[Tuple[float, float]]:
    """Collect up to _MAX_REFINE_BRACKETS promising intervals around local SSE minima."""
    n = grid.size
    best_idx = int(np.argmin(grid_sse))
    indices: List[int] = [best_idx]

    for i in range(1, n - 1):
        val = float(grid_sse[i])
        if val < ss_tot and val <= float(grid_sse[i - 1]) and val <= float(grid_sse[i + 1]):
            if i not in indices:
                indices.append(i)

    # Also bracket transitions leaving a flat ss_tot plateau.
    for i in range(1, n):
        if (float(grid_sse[i - 1]) >= ss_tot) != (float(grid_sse[i]) >= ss_tot):
            cand = i if float(grid_sse[i]) < float(grid_sse[i - 1]) else i - 1
            if cand not in indices:
                indices.append(cand)

    indices.sort(key=lambda idx: (float(grid_sse[idx]), idx))
    brackets: List[Tuple[float, float]] = []
    for idx in indices[:_MAX_REFINE_BRACKETS]:
        b_lo = float(grid[max(0, idx - 1)])
        b_hi = float(grid[min(n - 1, idx + 1)])
        if b_lo < b_hi and (b_lo, b_hi) not in brackets:
            brackets.append((b_lo, b_hi))
    return brackets


def _fit_exponential_decay(
    lags_ms: np.ndarray,
    acf: np.ndarray,
    tau_bounds_ms: Tuple[float, float],
) -> Dict[str, Any]:
    """Adaptive log-grid + multi-bracket variable-projection fit of A * exp(-dt / tau) + B."""
    nan_fit: Dict[str, Any] = {
        "tau_ms": float("nan"),
        "amplitude": float("nan"),
        "offset": float("nan"),
        "r2": float("nan"),
        "converged": False,
        "bound_status": None,
        "acf_fit": np.full(lags_ms.size, np.nan, dtype=np.float64),
    }
    finite = np.isfinite(acf)
    if int(np.sum(finite)) < 3:
        return nan_fit

    lags_v = lags_ms[finite]
    y_v = acf[finite]
    y_scale = max(1.0, float(np.max(np.abs(y_v))))
    if is_constant(y_v) or float(np.ptp(y_v)) <= 1e-12 * y_scale:
        return nan_fit

    y_mean = float(np.mean(y_v))
    yc = y_v - y_mean
    ss_tot = float(np.dot(yc, yc))
    if ss_tot <= 0.0 or not math.isfinite(ss_tot):
        return nan_fit

    log_lo = math.log(tau_bounds_ms[0])
    log_hi = math.log(tau_bounds_ms[1])
    span = log_hi - log_lo
    n_grid = min(_MAX_GRID_POINTS, max(_MIN_GRID_POINTS, math.ceil(8.0 * span) + 1))
    grid = np.linspace(log_lo, log_hi, n_grid, dtype=np.float64)

    grid_sse = np.empty(n_grid, dtype=np.float64)
    for idx, lt in enumerate(grid.tolist()):
        grid_sse[idx] = _varproj_eval(lt, lags_v, y_mean, yc, ss_tot)[0]

    candidates: List[float] = [float(grid[int(np.argmin(grid_sse))]), log_lo, log_hi]
    for b_lo, b_hi in _select_refinement_brackets(grid, grid_sse, ss_tot):
        opt = minimize_scalar(
            lambda lt: _varproj_eval(float(lt), lags_v, y_mean, yc, ss_tot)[0],
            bounds=(b_lo, b_hi),
            method="bounded",
            options={"xatol": 1e-10},
        )
        if math.isfinite(float(opt.x)):
            candidates.append(float(np.clip(float(opt.x), log_lo, log_hi)))

    best_lt = candidates[0]
    best_sse, best_amp, best_off, best_as, best_mhc = _varproj_eval(
        best_lt, lags_v, y_mean, yc, ss_tot
    )
    for cand in candidates[1:]:
        sse_c, amp_c, off_c, as_c, mhc_c = _varproj_eval(cand, lags_v, y_mean, yc, ss_tot)
        if sse_c < best_sse:
            best_lt, best_sse, best_amp, best_off, best_as, best_mhc = (
                cand,
                sse_c,
                amp_c,
                off_c,
                as_c,
                mhc_c,
            )

    if not math.isfinite(best_amp) or best_amp <= 0.0 or best_sse >= ss_tot * (1.0 - 1e-15):
        return nan_fit

    # If either bound achieves the same SSE within float64 plateau tolerance
    # (e.g. exact linear decay whose true optimum is tau -> inf), report censoring.
    plateau_tol = 1e-15 * ss_tot
    sse_hi, amp_hi, off_hi, as_hi, mhc_hi = _varproj_eval(log_hi, lags_v, y_mean, yc, ss_tot)
    sse_lo, amp_lo, off_lo, as_lo, mhc_lo = _varproj_eval(log_lo, lags_v, y_mean, yc, ss_tot)
    if amp_hi > 0.0 and sse_hi <= best_sse + plateau_tol:
        best_lt, best_sse, best_amp, best_off, best_as, best_mhc = (
            log_hi,
            sse_hi,
            amp_hi,
            off_hi,
            as_hi,
            mhc_hi,
        )
    elif amp_lo > 0.0 and sse_lo <= best_sse + plateau_tol:
        best_lt, best_sse, best_amp, best_off, best_as, best_mhc = (
            log_lo,
            sse_lo,
            amp_lo,
            off_lo,
            as_lo,
            mhc_lo,
        )

    tau_ms = _safe_exp(best_lt)
    r2 = float(np.clip(r_squared(best_sse, ss_tot), 0.0, 1.0))
    bound_margin = min(_BOUND_FRAC_TOL * span, _BOUND_LOG_CAP)
    if (best_lt - log_lo) <= bound_margin:
        bound_status: Optional[str] = "lower"
    elif (log_hi - best_lt) <= bound_margin:
        bound_status = "upper"
    else:
        bound_status = None

    with np.errstate(over="ignore", under="ignore"):
        h_v = np.expm1(-lags_v / tau_ms)
        h_all = np.expm1(-lags_ms / tau_ms)
        acf_fit = y_mean + best_as * ((h_all - float(np.mean(h_v))) / best_mhc)

    return {
        "tau_ms": float(tau_ms),
        "amplitude": float(best_amp),
        "offset": float(best_off),
        "r2": r2,
        "converged": True,
        "bound_status": bound_status,
        "acf_fit": acf_fit,
    }


def _integrated_timescale(lags_ms: np.ndarray, acf: np.ndarray) -> float:
    """Non-parametric trapezoidal integral of positive ACF from lag 0 (R(0)=1) to first zero."""
    if lags_ms.size == 0 or not math.isfinite(float(acf[0])):
        return float("nan")
    prev_t = 0.0
    prev_y = 1.0
    area = 0.0
    for t_val, y_val in zip(lags_ms.tolist(), acf.tolist()):
        if not math.isfinite(y_val):
            break
        dt = t_val - prev_t
        if y_val <= 0.0:
            denom = prev_y - y_val
            if denom > 0.0:
                dt_zero = dt * (prev_y / denom)
                with np.errstate(over="ignore"):
                    area += 0.5 * prev_y * dt_zero
            break
        with np.errstate(over="ignore"):
            area += 0.5 * (prev_y + y_val) * dt
        prev_t = t_val
        prev_y = y_val
    return float(area) if math.isfinite(area) else float("nan")


def _run_trial_bootstrap(
    arr_3d: np.ndarray,
    lags_bins: np.ndarray,
    lags_ms: np.ndarray,
    tau_bounds_ms: Tuple[float, float],
    n_bootstrap: int,
    ci_level: float,
    gen: np.random.Generator,
) -> Dict[str, Any]:
    """Trial-level resampling bootstrap preserving within-trial dynamics and unit covariance."""
    n_trials = arr_3d.shape[0]
    boot_taus: List[float] = []
    for _ in range(n_bootstrap):
        idx = gen.integers(0, n_trials, size=n_trials)
        sample = arr_3d[idx]
        b_acf, _, _ = _population_across_trial_acf(sample, lags_bins)
        b_fit = _fit_exponential_decay(lags_ms, b_acf, tau_bounds_ms)
        if b_fit["converged"] and math.isfinite(b_fit["tau_ms"]):
            boot_taus.append(float(b_fit["tau_ms"]))

    conv_frac = float(len(boot_taus)) / float(n_bootstrap)
    if len(boot_taus) == 0:
        return {
            "tau_sem_ms": float("nan"),
            "tau_ci_low_ms": float("nan"),
            "tau_ci_high_ms": float("nan"),
            "bootstrap_converged_fraction": conv_frac,
        }
    tau_arr = np.asarray(boot_taus, dtype=np.float64)
    sem = (
        _safe_std_ddof1(tau_arr, _safe_mean(tau_arr))
        if tau_arr.size >= 2
        else float("nan")
    )
    alpha = 1.0 - ci_level
    ci_lo = float(np.quantile(tau_arr, 0.5 * alpha))
    ci_hi = float(np.quantile(tau_arr, 1.0 - 0.5 * alpha))
    return {
        "tau_sem_ms": sem,
        "tau_ci_low_ms": ci_lo,
        "tau_ci_high_ms": ci_hi,
        "bootstrap_converged_fraction": conv_frac,
    }


def _compute_intrinsic_timescale(
    cfg: Dict[str, Any],
    gen: np.random.Generator,
) -> Dict[str, Any]:
    """Core numerical engine for :func:`intrinsic_timescale`."""
    arr = cfg["arr"]
    estimation_mode = cfg["estimation_mode"]
    bin_ms = cfg["bin_ms"]
    k_min = cfg["k_min"]
    k_max = cfg["k_max"]
    tau_bounds_ms = cfg["tau_bounds_ms"]
    n_bootstrap = cfg["n_bootstrap"]
    ci_level = cfg["ci_level"]

    lags_bins = np.arange(k_min, k_max + 1, dtype=np.int64)
    lags_ms = lags_bins.astype(np.float64) * bin_ms

    if estimation_mode == "continuous":
        acf = _continuous_acf(arr, lags_bins)
        acf_sem = np.full(lags_ms.size, np.nan, dtype=np.float64)
        unit_acf = None
        unit_tau_ms = None
        unit_r2 = None
        unit_converged = None
        unit_bound_status = None
    else:
        acf, acf_sem, unit_acf = _population_across_trial_acf(arr, lags_bins)
        n_units = arr.shape[1]
        unit_tau_ms = np.full(n_units, np.nan, dtype=np.float64)
        unit_r2 = np.full(n_units, np.nan, dtype=np.float64)
        unit_converged = np.zeros(n_units, dtype=bool)
        unit_bound_status = []
        for u in range(n_units):
            ufit = _fit_exponential_decay(lags_ms, unit_acf[u], tau_bounds_ms)
            unit_tau_ms[u] = ufit["tau_ms"]
            unit_r2[u] = ufit["r2"]
            unit_converged[u] = ufit["converged"]
            unit_bound_status.append(ufit["bound_status"])

    pop_fit = _fit_exponential_decay(lags_ms, acf, tau_bounds_ms)
    tau_int = _integrated_timescale(lags_ms, acf)

    boot_out: Dict[str, Any] = {
        "tau_sem_ms": None,
        "tau_ci_low_ms": None,
        "tau_ci_high_ms": None,
        "bootstrap_converged_fraction": None,
    }
    if n_bootstrap > 0:
        boot_out = _run_trial_bootstrap(
            arr, lags_bins, lags_ms, tau_bounds_ms, n_bootstrap, ci_level, gen
        )

    return {
        "tau_ms": pop_fit["tau_ms"],
        "amplitude": pop_fit["amplitude"],
        "offset": pop_fit["offset"],
        "r2": pop_fit["r2"],
        "converged": pop_fit["converged"],
        "bound_status": pop_fit["bound_status"],
        "tau_integrated_ms": tau_int,
        "lags_ms": lags_ms,
        "acf": acf,
        "acf_sem": acf_sem,
        "acf_fit": pop_fit["acf_fit"],
        "unit_acf": unit_acf,
        "unit_tau_ms": unit_tau_ms,
        "unit_r2": unit_r2,
        "unit_converged": unit_converged,
        "unit_bound_status": unit_bound_status,
        **boot_out,
    }
