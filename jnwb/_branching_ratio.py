"""Private computational helpers for :func:`jnwb.spiking.branching_ratio`.

Implements the subsampling-invariant multistep regression (MR) branching-ratio
estimator (Wilting & Priesemann, 2018) with exact pooled within-trial OLS
slopes, shifted/scaled variable-projection exponential fitting, taper-free
trial/block bootstrap CIs, and within-trial ``"time_shuffle"`` Phipson-Smyth
surrogate testing on the identifiable decay energy ``fit_energy``.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.optimize import minimize_scalar

from ._crossnobis import _contains_masked_element
from ._rsa_ceiling import _contains_bool_element
from ._spread import is_constant, r_squared
from ._trf import _is_pandas_like
from .connectivity._cca import _check_nonbool_int
from .permutation import _count_at_least_as_extreme, _p_from_count
from .spectral._rqa import _safe_scale_params

__all__ = [
    "_compute_branching_ratio",
    "_validate_branching_inputs",
]

_M_MIN = 1e-4
_M_MAX = 0.9999
_LOG_OM_MIN = math.log(1.0 - _M_MAX)
_LOG_OM_MAX = math.log(1.0 - _M_MIN)
_GRID_POINTS = 256
_MAX_PY_INT_FLOAT = 10**308
_LOG_FLOAT_MAX = math.log(np.finfo(np.float64).max)
_LOG_FLOAT_MIN = math.log(np.finfo(np.float64).tiny)


def _check_real_float(val: Any, name: str, func_name: str, *, positive: bool = False) -> float:
    if isinstance(val, (bool, np.bool_)) or not isinstance(
        val, (int, float, np.integer, np.floating)
    ):
        raise ValueError(f"{func_name}: {name} must be a finite real float; got {val!r}.")
    if isinstance(val, int) and abs(val) > _MAX_PY_INT_FLOAT:
        raise ValueError(f"{func_name}: {name} overflows float64; got {val!r}.")
    out = float(val)
    if not math.isfinite(out) or (positive and out <= 0.0):
        qual = "positive finite" if positive else "finite"
        raise ValueError(f"{func_name}: {name} must be a {qual} real float; got {val!r}.")
    return out


def _validate_branching_inputs(
    activity: Any,
    *,
    bin_ms: Any,
    min_lag_bins: Any,
    max_lag_bins: Any,
    fit_model: Any,
    n_bootstrap: Any,
    ci_level: Any,
    null_method: Any,
    n_surrogates: Any,
    func_name: str,
) -> dict[str, Any]:
    """Validate inputs and hyperparameters for :func:`branching_ratio`."""
    if (
        isinstance(activity, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(activity)
        or _is_pandas_like(activity)
    ):
        raise ValueError(
            f"{func_name}: activity must be a 1-D or 2-D real numeric array; "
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
    if arr.ndim not in (1, 2):
        raise ValueError(
            f"{func_name}: activity must be 1-D (n_bins,) or 2-D (n_trials, n_bins); "
            f"got shape {arr.shape}."
        )
    out = np.asarray(arr, dtype=np.float64)
    if not np.all(np.isfinite(out)):
        raise ValueError(
            f"{func_name}: activity contains {int(np.sum(~np.isfinite(out)))} non-finite value(s)."
        )
    arr_2d = out[np.newaxis, :].copy() if out.ndim == 1 else out.copy()
    n_trials, n_bins = int(arr_2d.shape[0]), int(arr_2d.shape[1])
    if n_trials < 1 or n_bins < 6:
        raise ValueError(
            f"{func_name}: requires n_trials >= 1 and n_bins >= 6; got shape {arr_2d.shape}."
        )

    bin_ms_f = _check_real_float(bin_ms, "bin_ms", func_name, positive=True)
    k_min = _check_nonbool_int(min_lag_bins, "min_lag_bins", 1, func_name)
    max_allowed = n_bins - 3
    if k_min + 2 > max_allowed:
        raise ValueError(
            f"{func_name}: min_lag_bins={k_min} leaves fewer than 3 lags for n_bins={n_bins} "
            f"(max usable lag {max_allowed})."
        )
    if max_lag_bins is None:
        k_max = min(max(k_min + 2, min(n_bins // 4, 40)), max_allowed)
    else:
        k_max = _check_nonbool_int(max_lag_bins, "max_lag_bins", k_min + 2, func_name)
        if k_max > max_allowed:
            raise ValueError(
                f"{func_name}: max_lag_bins={k_max} exceeds n_bins - 3 ({max_allowed})."
            )

    if not isinstance(fit_model, str) or fit_model not in ("exponential", "exponential_offset"):
        raise ValueError(
            f"{func_name}: fit_model must be 'exponential' or 'exponential_offset'; "
            f"got {fit_model!r}."
        )

    n_boot_i = _check_nonbool_int(n_bootstrap, "n_bootstrap", 0, func_name)
    ci_f = _check_real_float(ci_level, "ci_level", func_name, positive=True)
    if ci_f >= 1.0:
        raise ValueError(f"{func_name}: ci_level must lie in (0, 1); got {ci_f!r}.")

    if not isinstance(null_method, str) or null_method != "time_shuffle":
        raise ValueError(
            f"{func_name}: null_method must be 'time_shuffle'; got {null_method!r}. "
            "Linear Fourier phase randomization preserves the circular autocovariance "
            "identically, so linear OLS slopes r_k are invariant up to O(k/T) endpoint wrap."
        )
    n_surr_i = _check_nonbool_int(n_surrogates, "n_surrogates", 0, func_name)

    return {
        "arr_2d": arr_2d,
        "n_trials": n_trials,
        "n_bins": n_bins,
        "bin_ms": bin_ms_f,
        "k_min": k_min,
        "k_max": k_max,
        "fit_model": fit_model,
        "n_bootstrap": n_boot_i,
        "ci_level": ci_f,
        "null_method": null_method,
        "n_surrogates": n_surr_i,
    }


def _ols_slope(x: np.ndarray, y: np.ndarray) -> float:
    """Compute exact centered OLS slope Cov(x, y) / Var(x) using log-space rescaling."""
    if bool(is_constant(x)):
        return math.nan
    xc = x - float(np.mean(x))
    yc = y - float(np.mean(y))
    sx = float(np.max(np.abs(xc)))
    sy = float(np.max(np.abs(yc)))
    if sx == 0.0:
        return math.nan
    if sy == 0.0:
        return 0.0
    ux = xc / sx
    uy = yc / sy
    denom = float(np.sum(ux * ux))
    if denom <= 0.0 or not math.isfinite(denom):
        return math.nan
    num = float(np.sum(ux * uy))
    if num == 0.0:
        return 0.0
    ratio = num / denom
    log_mag = math.log(abs(ratio)) + math.log(sy) - math.log(sx)
    if log_mag > _LOG_FLOAT_MAX:
        return math.copysign(math.inf, ratio)
    if log_mag < _LOG_FLOAT_MIN:
        return 0.0
    return math.copysign(math.exp(log_mag), ratio)


def _compute_mr_slopes(scaled_2d: np.ndarray, k_min: int, k_max: int) -> tuple[np.ndarray, float]:
    """Compute pooled within-trial multistep OLS slopes r_k and naive r_1."""
    lags = np.arange(k_min, k_max + 1, dtype=np.int64)
    slopes = np.empty(lags.size, dtype=np.float64)
    r1 = math.nan
    for i, k in enumerate(lags):
        ki = int(k)
        s = _ols_slope(scaled_2d[:, :-ki].ravel(), scaled_2d[:, ki:].ravel())
        slopes[i] = s
        if ki == 1:
            r1 = s
    if k_min > 1:
        r1 = _ols_slope(scaled_2d[:, :-1].ravel(), scaled_2d[:, 1:].ravel())
    return slopes, r1


def _eval_varproj_shifted(
    m: float, k_shifted: np.ndarray, r_scaled: np.ndarray, with_offset: bool
) -> tuple[float, float, float | None]:
    """Return ``(sse, b_shifted, c_scaled)`` on shifted lags ``k - k_0`` and unit-scaled ``r``."""
    f = np.power(m, k_shifted)
    if not with_offset:
        denom = float(np.dot(f, f))
        if denom <= 0.0:
            return float(np.dot(r_scaled, r_scaled)), 0.0, None
        b = max(0.0, float(np.dot(f, r_scaled) / denom))
        resid = r_scaled - b * f
        return float(np.dot(resid, resid)), b, None

    f_mean = float(np.mean(f))
    r_mean = float(np.mean(r_scaled))
    fc = f - f_mean
    rc = r_scaled - r_mean
    denom = float(np.dot(fc, fc))
    if denom > 0.0:
        b_u = float(np.dot(fc, rc) / denom)
        if b_u >= 0.0:
            b = b_u
            c = r_mean - b * f_mean
        else:
            b = 0.0
            c = r_mean
    else:
        b = 0.0
        c = r_mean
    resid = r_scaled - (b * f + c)
    return float(np.dot(resid, resid)), b, float(c)


def _fit_mr_exponential(
    lags_bins: np.ndarray, slopes: np.ndarray, bin_ms: float, fit_model: str
) -> tuple[float, float, float, float | None, float, float, str | None, bool]:
    """Fit ``r_k = b * m^k (+ c)`` returning ``(m, tau_ms, b, c, fit_energy, r2, bound, is_deg)``."""
    fin = np.isfinite(slopes)
    if int(np.sum(fin)) < 3:
        return math.nan, math.nan, math.nan, None, math.nan, math.nan, None, True

    k_vals = lags_bins[fin].astype(np.float64)
    r_vals = slopes[fin].astype(np.float64)
    with_offset = fit_model == "exponential_offset"

    # Memoryless / non-positive lag slopes: clean lower boundary m=0 (not NaN)
    # with fit_energy=0.0 so time_shuffle null draws remain unbiased.
    if not with_offset and float(np.max(r_vals)) <= 0.0:
        r_max = float(np.max(np.abs(r_vals)))
        if r_max == 0.0:
            return 0.0, 0.0, 0.0, None, 0.0, math.nan, "lower", False
        rs = r_vals / r_max
        ss_res = float(np.dot(rs, rs))
        rc = rs - float(np.mean(rs))
        ss_tot = float(np.dot(rc, rc))
        r2 = float(r_squared(ss_res, ss_tot)) if ss_tot > 0.0 else math.nan
        return 0.0, 0.0, 0.0, None, 0.0, r2, "lower", False

    # Shift lag basis to k_0 = k_vals[0] and normalize r_vals so b_shifted and sse_grid
    # stay O(1) even for large min_lag_bins (>= 39) or extreme finite slopes (|r_k| > 1e154).
    k0 = float(k_vals[0])
    k_shifted = k_vals - k0
    r_scale = float(np.max(np.abs(r_vals)))
    if r_scale == 0.0:
        c_out = 0.0 if with_offset else None
        return 0.0, 0.0, 0.0, c_out, 0.0, math.nan, "lower", False
    r_scaled = r_vals / r_scale

    # Grid search in u = log(1 - m) using -expm1(u) avoids cancellation near m -> 0.
    u_grid = np.linspace(_LOG_OM_MIN, _LOG_OM_MAX, _GRID_POINTS)
    m_grid = -np.expm1(u_grid)
    sse_grid = np.empty(_GRID_POINTS, dtype=np.float64)
    for i, mg in enumerate(m_grid):
        sse_i, _, _ = _eval_varproj_shifted(float(mg), k_shifted, r_scaled, with_offset)
        sse_grid[i] = sse_i

    best_idx = int(np.argmin(sse_grid))
    lo_idx = max(0, best_idx - 2)
    hi_idx = min(_GRID_POINTS - 1, best_idx + 2)
    res_opt = minimize_scalar(
        lambda u: _eval_varproj_shifted(-math.expm1(float(u)), k_shifted, r_scaled, with_offset)[0],
        bounds=(float(u_grid[lo_idx]), float(u_grid[hi_idx])),
        method="bounded",
    )
    u_hat = float(res_opt.x)
    m_hat = float(np.clip(-math.expm1(u_hat), _M_MIN, _M_MAX))
    sse_opt, b_sh, c_sc = _eval_varproj_shifted(m_hat, k_shifted, r_scaled, with_offset)
    if sse_grid[best_idx] < sse_opt:
        m_hat = float(m_grid[best_idx])
        sse_opt, b_sh, c_sc = _eval_varproj_shifted(m_hat, k_shifted, r_scaled, with_offset)

    # Zero-amplitude flat fit (e.g., flat or increasing slopes under exponential_offset).
    if b_sh == 0.0:
        rc = r_scaled - float(np.mean(r_scaled))
        ss_tot = float(np.dot(rc, rc))
        c_out = float(np.mean(r_vals)) if with_offset else None
        ss_res = ss_tot if with_offset else float(np.dot(r_scaled, r_scaled))
        r2 = float(r_squared(ss_res, ss_tot)) if ss_tot > 0.0 else math.nan
        return 0.0, 0.0, 0.0, c_out, 0.0, r2, "lower", False

    # Identifiable decay energy = SSE_null - SSE_fit in original r_vals units (shifted basis).
    f_sh = np.power(m_hat, k_shifted)
    if with_offset:
        fc_sh = f_sh - float(np.mean(f_sh))
        fit_e_norm = float((b_sh * b_sh) * float(np.dot(fc_sh, fc_sh)))
    else:
        fit_e_norm = float((b_sh * b_sh) * float(np.dot(f_sh, f_sh)))
    if fit_e_norm > 0.0:
        log_e = math.log(fit_e_norm) + 2.0 * math.log(r_scale)
        fit_energy = math.inf if log_e > _LOG_FLOAT_MAX else (0.0 if log_e < _LOG_FLOAT_MIN else math.exp(log_e))
    else:
        fit_energy = 0.0

    # Unshift b = b_sh * r_scale * m_hat^(-k0) cleanly in log-space.
    log_b = math.log(b_sh) + math.log(r_scale) - k0 * math.log(m_hat)
    b_hat = math.inf if log_b > _LOG_FLOAT_MAX else (0.0 if log_b < _LOG_FLOAT_MIN else math.exp(log_b))
    c_hat = None if c_sc is None else float(c_sc * r_scale)

    rc = r_scaled - float(np.mean(r_scaled))
    ss_tot = float(np.dot(rc, rc))
    r2 = float(r_squared(sse_opt, ss_tot)) if ss_tot > 0.0 else math.nan

    neg_ln_m = -math.log(m_hat)
    log_tau = math.log(bin_ms) - math.log(neg_ln_m)
    if log_tau > _LOG_FLOAT_MAX:
        tau_ms = math.inf
    elif log_tau < _LOG_FLOAT_MIN:
        tau_ms = 0.0
    else:
        tau_ms = math.exp(log_tau)

    bound_status: str | None = None
    if m_hat <= _M_MIN * (1.0 + 1e-3):
        bound_status = "lower"
    elif m_hat >= _M_MAX - 1e-3 * (1.0 - _M_MAX):
        bound_status = "upper"
    return m_hat, tau_ms, b_hat, c_hat, fit_energy, r2, bound_status, False


def _circular_block_resample_2d(
    row_1d: np.ndarray, n_blocks: int, block_len: int, gen: np.random.Generator
) -> np.ndarray:
    """Draw ``n_blocks`` non-concatenated circular blocks ``(n_blocks, block_len)``."""
    n = int(row_1d.size)
    starts = gen.integers(0, n, size=n_blocks)
    out = np.empty((n_blocks, block_len), dtype=np.float64)
    offsets = np.arange(block_len, dtype=np.int64)
    for b, s in enumerate(starts):
        out[b] = row_1d[(int(s) + offsets) % n]
    return out


def _compute_branching_ratio(
    cfg: dict[str, Any],
    *,
    gen: np.random.Generator,
    seed_entropy: int,
    checked_class: str | None,
) -> dict[str, Any]:
    """Run Wilting & Priesemann (2018) MR estimator, bootstrap, and surrogates."""
    arr_2d = cfg["arr_2d"]
    n_trials = int(cfg["n_trials"])
    n_bins = int(cfg["n_bins"])
    bin_ms = float(cfg["bin_ms"])
    k_min = int(cfg["k_min"])
    k_max = int(cfg["k_max"])
    fit_model = str(cfg["fit_model"])
    n_boot = int(cfg["n_bootstrap"])
    ci_level = float(cfg["ci_level"])
    null_method = str(cfg["null_method"])
    n_surr = int(cfg["n_surrogates"])

    lags_bins = np.arange(k_min, k_max + 1, dtype=np.int64)
    lags_ms = lags_bins.astype(np.float64) * bin_ms

    scaled_pack = _safe_scale_params(arr_2d.ravel())
    if scaled_pack is None:
        return {
            "branching_ratio": math.nan,
            "m_naive": math.nan,
            "tau_ms": math.nan,
            "b": math.nan,
            "offset": None,
            "fit_energy": math.nan,
            "fit_r2": math.nan,
            "bound_status": None,
            "lags_bins": lags_bins,
            "lags_ms": lags_ms,
            "mr_slopes": np.full(lags_bins.size, np.nan, dtype=np.float64),
            "m_ci": None,
            "tau_ms_ci": None,
            "p_value": None,
            "z_score": None,
            "surrogate_energy_mean": None,
            "surrogate_energy_std": None,
            "fit_model": fit_model,
            "n_trials": n_trials,
            "n_bins": n_bins,
            "is_degenerate": True,
            "seed_entropy": int(seed_entropy),
            "params": {
                "bin_ms": bin_ms,
                "min_lag_bins": k_min,
                "max_lag_bins": k_max,
                "fit_model": fit_model,
                "n_bootstrap": n_boot,
                "ci_level": ci_level,
                "null_method": null_method,
                "n_surrogates": n_surr,
                "surrogate_scheme": null_method,
                "signal_class": checked_class,
            },
            "diagnostics": {
                "reason": "constant_activity",
                "n_finite_lags": 0,
                "n_valid_bootstraps": 0,
                "n_valid_surrogates": 0,
                "bootstrap_scheme": "trial_resample" if n_trials >= 2 else "circular_block",
                "bootstrap_skipped_reason": None,
                "surrogate_skipped_reason": None,
                "surrogate_statistic": "fit_energy",
            },
        }

    scaled_2d = scaled_pack[0].reshape(n_trials, n_bins)
    slopes, m_naive = _compute_mr_slopes(scaled_2d, k_min, k_max)
    m_hat, tau_ms, b_hat, c_hat, fit_energy, fit_r2, bound_status, is_deg = _fit_mr_exponential(
        lags_bins, slopes, bin_ms, fit_model
    )
    n_finite_lags = int(np.sum(np.isfinite(slopes)))

    m_ci: tuple[float, float] | None = None
    tau_ci: tuple[float, float] | None = None
    n_valid_boot = 0
    boot_scheme = "trial_resample" if n_trials >= 2 else "circular_block"
    boot_skipped_reason: str | None = None
    # Single-trial circular-block bootstrap requires at least 2 non-inflating blocks
    # of length >= 4 * k_max (so n_bins >= 8 * k_max) to avoid collapsing to a cyclic
    # rotation (n_blocks = 1) or inflating resampled length above n_bins.
    n_blocks = 0
    block_len = 0
    can_boot = True
    if n_boot > 0 and not is_deg and n_trials == 1:
        if n_bins < 8 * k_max:
            can_boot = False
            boot_skipped_reason = "insufficient_bins_for_block_bootstrap"
        else:
            n_blocks = max(2, min(4, n_bins // (4 * k_max)))
            block_len = n_bins // n_blocks

    if n_boot > 0 and not is_deg and can_boot:
        bm = np.full(n_boot, np.nan, dtype=np.float64)
        bt = np.full(n_boot, np.nan, dtype=np.float64)
        for i in range(n_boot):
            if n_trials >= 2:
                idx = gen.integers(0, n_trials, size=n_trials)
                sample_2d = scaled_2d[idx]
            else:
                sample_2d = _circular_block_resample_2d(scaled_2d[0], n_blocks, block_len, gen)
            sb, _ = _compute_mr_slopes(sample_2d, k_min, k_max)
            mi, ti, _, _, _, _, _, di = _fit_mr_exponential(lags_bins, sb, bin_ms, fit_model)
            if not di:
                bm[i] = mi
                bt[i] = ti
        fin_m = bm[np.isfinite(bm)]
        fin_t = bt[np.isfinite(bt)]
        n_valid_boot = int(fin_m.size)
        alpha_tail = 0.5 * (1.0 - ci_level)
        if fin_m.size >= 2:
            m_ci = (
                float(np.quantile(fin_m, alpha_tail)),
                float(np.quantile(fin_m, 1.0 - alpha_tail)),
            )
        if fin_t.size >= 2:
            tau_ci = (
                float(np.quantile(fin_t, alpha_tail)),
                float(np.quantile(fin_t, 1.0 - alpha_tail)),
            )

    p_value: float | None = None
    z_score: float | None = None
    surr_e_mean: float | None = None
    surr_e_std: float | None = None
    n_valid_surr = 0
    surr_skipped_reason: str | None = None

    if n_surr > 0 and not is_deg:
        if not math.isfinite(fit_energy):
            surr_skipped_reason = "nonfinite_fit_energy"
        else:
            se = np.full(n_surr, np.nan, dtype=np.float64)
            shuf_2d = np.empty_like(scaled_2d)
            for i in range(n_surr):
                for r in range(n_trials):
                    shuf_2d[r] = scaled_2d[r, gen.permutation(n_bins)]
                ss, _ = _compute_mr_slopes(shuf_2d, k_min, k_max)
                _, _, _, _, ei, _, _, di = _fit_mr_exponential(lags_bins, ss, bin_ms, fit_model)
                if not di:
                    se[i] = ei
            fin_s = se[np.isfinite(se)]
            n_valid_surr = int(fin_s.size)
            if n_valid_surr > 0:
                surr_e_mean = float(np.mean(fin_s))
                if n_valid_surr >= 2 and not is_constant(fin_s):
                    surr_e_std = float(np.std(fin_s, ddof=1))
                    z_score = (
                        float((fit_energy - surr_e_mean) / surr_e_std)
                        if surr_e_std > 0.0
                        else math.nan
                    )
                else:
                    surr_e_std = math.nan
                    z_score = math.nan
                cnt = _count_at_least_as_extreme(fin_s, fit_energy, "greater")
                p_value = float(_p_from_count(cnt, n_valid_surr, "greater"))

    return {
        "branching_ratio": m_hat,
        "m_naive": m_naive,
        "tau_ms": tau_ms,
        "b": b_hat,
        "offset": c_hat,
        "fit_energy": fit_energy,
        "fit_r2": fit_r2,
        "bound_status": bound_status,
        "lags_bins": lags_bins,
        "lags_ms": lags_ms,
        "mr_slopes": slopes,
        "m_ci": m_ci,
        "tau_ms_ci": tau_ci,
        "p_value": p_value,
        "z_score": z_score,
        "surrogate_energy_mean": surr_e_mean,
        "surrogate_energy_std": surr_e_std,
        "fit_model": fit_model,
        "n_trials": n_trials,
        "n_bins": n_bins,
        "is_degenerate": is_deg,
        "seed_entropy": int(seed_entropy),
        "params": {
            "bin_ms": bin_ms,
            "min_lag_bins": k_min,
            "max_lag_bins": k_max,
            "fit_model": fit_model,
            "n_bootstrap": n_boot,
            "ci_level": ci_level,
            "null_method": null_method,
            "n_surrogates": n_surr,
            "surrogate_scheme": null_method,
            "signal_class": checked_class,
        },
        "diagnostics": {
            "reason": "insufficient_finite_lags" if is_deg else None,
            "n_finite_lags": n_finite_lags,
            "n_valid_bootstraps": n_valid_boot,
            "n_valid_surrogates": n_valid_surr,
            "bootstrap_scheme": boot_scheme,
            "bootstrap_skipped_reason": boot_skipped_reason,
            "surrogate_skipped_reason": surr_skipped_reason,
            "surrogate_statistic": "fit_energy",
        },
    }
