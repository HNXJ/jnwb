"""Private computational helpers for :func:`jnwb.spiking.neuronal_avalanches`.

Implements non-straddling thresholded avalanche extraction and naive empirical
branching parameter (Beggs & Plenz, 2003), exact bounded/unbounded discrete and
continuous power-law MLE with KS xmin selection (Clauset, Shalizi & Newman,
2009), non-nested Vuong (1989) likelihood-ratio tests against exponential and
lognormal alternatives, crackling-noise scaling (Friedman et al., 2012), and
within-trial ``"time_shuffle"`` Phipson-Smyth surrogates.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.optimize import brentq, minimize, minimize_scalar
from scipy.special import log_ndtr, logsumexp, zeta

from ._crossnobis import _contains_masked_element
from ._rsa_ceiling import _contains_bool_element, _is_pandas_like
from ._spread import is_constant, r_squared
from .connectivity._cca import _check_nonbool_int
from .permutation import _count_at_least_as_extreme, _p_from_count

__all__ = [
    "_compute_avalanches",
    "_validate_avalanche_inputs",
]

_VALID_NULL_METHODS = ("time_shuffle",)
_MAX_PY_INT_FLOAT = 10**308
_ALPHA_MIN_UNBOUNDED = 1.001
_ALPHA_MIN_BOUNDED = 0.01
_ALPHA_MAX = 20.0
_MAX_EXACT_SPAN = 200_000
_MAX_XMIN_CANDS = 25
_EM_DIRECT_TERMS = 64
_NULL_STD_TOL = 1e-12
_LOG_SQRT_2PI = 0.5 * math.log(2.0 * math.pi)
_MIN_LOG_PROB = -700.0


def _check_real_float(
    val: Any, name: str, func_name: str, *, allow_zero: bool = False
) -> float:
    if isinstance(val, (bool, np.bool_)) or not isinstance(
        val, (int, float, np.integer, np.floating)
    ):
        raise ValueError(f"{func_name}: {name} must be a real finite float; got {val!r}.")  # noqa: TRY004
    if isinstance(val, int) and abs(val) > _MAX_PY_INT_FLOAT:
        raise ValueError(f"{func_name}: {name} overflows float64; got {val!r}.")
    out = float(val)
    if not math.isfinite(out) or (out < 0.0 if allow_zero else out <= 0.0):
        qual = "non-negative" if allow_zero else "positive"
        raise ValueError(f"{func_name}: {name} must be a {qual} finite float; got {val!r}.")
    return out


def _validate_activity(activity: Any, func_name: str) -> tuple[np.ndarray, int]:
    if (
        isinstance(activity, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(activity)
        or _is_pandas_like(activity)
        or _contains_bool_element(activity)
    ):
        raise ValueError(
            f"{func_name}: activity must be a 1-D or 2-D real numeric array; "
            f"got {type(activity).__name__}."
        )
    arr = np.asarray(activity)
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(f"{func_name}: activity must be real numeric; got dtype {arr.dtype}.")
    if arr.ndim not in (1, 2):
        raise ValueError(
            f"{func_name}: activity must be 1-D (n_bins,) or 2-D (n_trials, n_bins); "
            f"got shape {arr.shape}."
        )
    f64 = np.asarray(arr, dtype=np.float64)
    if not np.all(np.isfinite(f64)):
        n_bad = int(np.sum(~np.isfinite(f64)))
        raise ValueError(f"{func_name}: activity contains {n_bad} non-finite value(s).")
    if bool(np.any(f64 < 0.0)):
        raise ValueError(f"{func_name}: activity must be non-negative (>= 0).")
    orig_ndim = int(f64.ndim)
    if orig_ndim == 1:
        f64 = f64[np.newaxis, :]
    if f64.shape[0] < 1 or f64.shape[1] < 3:
        raise ValueError(
            f"{func_name}: requires at least 1 trial and 3 bins; got shape {f64.shape}."
        )
    return f64.copy(), orig_ndim


def _validate_avalanche_inputs(
    activity: Any,
    *,
    threshold: Any,
    size_min: Any,
    size_max: Any,
    duration_min: Any,
    duration_max: Any,
    min_avalanches: Any,
    null_method: Any,
    n_surrogates: Any,
    func_name: str,
) -> dict[str, Any]:
    """Validate inputs and hyperparameters for :func:`neuronal_avalanches`."""
    arr_2d, orig_ndim = _validate_activity(activity, func_name)
    thresh = _check_real_float(threshold, "threshold", func_name, allow_zero=True)
    s_min = None if size_min is None else _check_real_float(size_min, "size_min", func_name)
    s_max = None if size_max is None else _check_real_float(size_max, "size_max", func_name)
    if s_min is not None and s_max is not None and not (s_min < s_max):
        raise ValueError(
            f"{func_name}: size_min ({s_min}) must be strictly less than size_max ({s_max})."
        )
    d_min = None if duration_min is None else _check_nonbool_int(duration_min, "duration_min", 1, func_name)
    d_max = None if duration_max is None else _check_nonbool_int(duration_max, "duration_max", 1, func_name)
    if d_min is not None and d_max is not None and not (d_min < d_max):
        raise ValueError(
            f"{func_name}: duration_min ({d_min}) must be strictly less than duration_max ({d_max})."
        )
    min_av = _check_nonbool_int(min_avalanches, "min_avalanches", 2, func_name)
    if not isinstance(null_method, str) or null_method not in _VALID_NULL_METHODS:
        raise ValueError(
            f"{func_name}: null_method must be one of {_VALID_NULL_METHODS}; got {null_method!r}."
        )
    n_surr = _check_nonbool_int(n_surrogates, "n_surrogates", 0, func_name)
    return {
        "arr_2d": arr_2d,
        "orig_ndim": orig_ndim,
        "n_trials": int(arr_2d.shape[0]),
        "n_bins": int(arr_2d.shape[1]),
        "threshold": thresh,
        "size_min": s_min,
        "size_max": s_max,
        "duration_min": d_min,
        "duration_max": d_max,
        "min_avalanches": min_av,
        "null_method": null_method,
        "n_surrogates": n_surr,
    }


def _extract_runs_2d(
    arr_2d: np.ndarray, threshold: float
) -> tuple[np.ndarray, np.ndarray, int, float]:
    """Extract non-straddling avalanche sizes, durations, edge count, and naive sigma."""
    n_trials, n_bins = arr_2d.shape
    excess = np.where(arr_2d > threshold, arr_2d - threshold, 0.0)
    active = arr_2d > threshold
    padded = np.zeros((n_trials, n_bins + 2), dtype=np.int8)
    padded[:, 1:-1] = active.astype(np.int8)
    diff = np.diff(padded, axis=1)
    r_starts, c_starts = np.nonzero(diff == 1)
    _, c_ends = np.nonzero(diff == -1)
    if r_starts.size == 0:
        return (
            np.empty(0, dtype=np.float64),
            np.empty(0, dtype=np.int64),
            0,
            math.nan,
        )
    durations = (c_ends - c_starts).astype(np.int64)
    # Direct per-run reduceat avoids cross-avalanche cumsum cancellation after huge events.
    flat_active = excess[active]
    run_offsets = np.empty(durations.size, dtype=np.int64)
    run_offsets[0] = 0
    if durations.size > 1:
        np.cumsum(durations[:-1], out=run_offsets[1:])
    sizes = np.add.reduceat(flat_active, run_offsets)
    n_edge = int(np.sum((c_starts == 0) | (c_ends == n_bins)))
    ok_b = c_starts + 1 < n_bins
    if bool(np.any(ok_b)):
        denom = excess[r_starts[ok_b], c_starts[ok_b]]
        numer = excess[r_starts[ok_b], c_starts[ok_b] + 1]
        with np.errstate(over="ignore"):
            ratios = numer / denom
        fin_r = ratios[np.isfinite(ratios)]
        sigma_naive = float(np.mean(fin_r)) if fin_r.size > 0 else math.nan
    else:
        sigma_naive = math.nan
    return sizes, durations, n_edge, sigma_naive


def _log_norm_cdf_interval(a: np.ndarray | float, b: np.ndarray | float) -> np.ndarray | float:
    """Stable log(Phi(b) - Phi(a)) for a < b using log_ndtr and survival symmetry."""
    a_arr = np.asarray(a, dtype=np.float64)
    b_arr = np.asarray(b, dtype=np.float64)
    hi_mask = a_arr > 0.0
    la = np.where(hi_mask, log_ndtr(-b_arr), log_ndtr(a_arr))
    lb = np.where(hi_mask, log_ndtr(-a_arr), log_ndtr(b_arr))
    delta = la - lb
    safe_term = np.where(delta < 0.0, -np.expm1(np.clip(delta, -700.0, -1e-16)), 1e-300)
    out = lb + np.log(np.maximum(safe_term, 1e-300))
    return float(out) if (np.ndim(a) == 0 and np.ndim(b) == 0) else out


def _log_integral_power(alpha: float, a: float, b: float) -> float:
    """Stable log(int_a^b x^(-alpha) dx) for 0 < a < b and any real alpha > 0."""
    log_a = math.log(a)
    log_r = math.log(b / a) if b < 1e150 * a else (math.log(b) - log_a)
    one_m = 1.0 - alpha
    prod = one_m * log_r
    if abs(prod) < 1e-7:
        return one_m * log_a + math.log(log_r) + 0.5 * prod
    if prod > 700.0:
        return one_m * log_a + prod - math.log(one_m)
    if prod < 0.0:
        return one_m * log_a + math.log(-math.expm1(prod)) - math.log(alpha - 1.0)
    return one_m * log_a + math.log(math.expm1(prod)) - math.log(one_m)


def _disc_pl_log_sum(alpha: float, lo: int, hi: int | None) -> float:
    """Stable log(sum_{j=lo}^{hi} j^(-alpha)) for all alpha > 0 (finite hi) or alpha > 1."""
    if hi is None:
        z_val = float(zeta(alpha, lo))
        if math.isfinite(z_val) and z_val > 0.0:
            return math.log(z_val)
        return (1.0 - alpha) * math.log(float(lo)) - math.log(alpha - 1.0)
    if hi < lo:
        return -math.inf
    span = hi - lo
    if span <= _MAX_EXACT_SPAN:
        grid = np.arange(lo, hi + 1, dtype=np.float64)
        return float(logsumexp(-alpha * np.log(grid)))
    # Exact first _EM_DIRECT_TERMS integers + smooth midpoint-Euler-Maclaurin integral tail.
    split = lo + _EM_DIRECT_TERMS
    head = np.arange(lo, split, dtype=np.float64)
    log_head = float(logsumexp(-alpha * np.log(head)))
    log_tail = _log_integral_power(alpha, split - 0.5, hi + 0.5)
    return float(np.logaddexp(log_head, log_tail))


def _disc_pl_ks(tail: np.ndarray, alpha: float, k_min: int, k_max: int | None) -> float:
    uniq, counts = np.unique(tail, return_counts=True)
    emp_cdf = np.cumsum(counts, dtype=np.float64) / float(tail.size)
    emp_prev = np.concatenate([[0.0], emp_cdf[:-1]])
    log_z = _disc_pl_log_sum(alpha, k_min, k_max)

    if k_max is not None and k_max - k_min <= _MAX_EXACT_SPAN:
        grid = np.arange(k_min, k_max + 1, dtype=np.float64)
        pmf = np.exp(-alpha * np.log(grid) - log_z)
        full_cdf = np.cumsum(pmf)
        idx = np.round(uniq - k_min).astype(np.int64)
        model_cdf = full_cdf[idx]
        model_prev = np.where(idx > 0, full_cdf[np.maximum(idx - 1, 0)], 0.0)
    else:
        u_int = [round(float(u)) for u in uniq]
        model_cdf = np.asarray(
            [-math.expm1(min(_disc_pl_log_sum(alpha, u + 1, k_max) - log_z, 0.0)) for u in u_int],
            dtype=np.float64,
        )
        model_prev = np.asarray(
            [
                0.0 if u <= k_min else -math.expm1(min(_disc_pl_log_sum(alpha, u, k_max) - log_z, 0.0))
                for u in u_int
            ],
            dtype=np.float64,
        )
    model_cdf = np.clip(model_cdf, 0.0, 1.0)
    model_prev = np.clip(model_prev, 0.0, 1.0)
    # Exact discrete right-continuous sup-norm compares F_emp(u-) to F_model(u - 1).
    return float(max(np.max(np.abs(emp_cdf - model_cdf)), np.max(np.abs(emp_prev - model_prev))))


def _cont_pl_log_norm(alpha: float, x_min: float, x_max: float | None) -> float:
    if x_max is None:
        return (1.0 - alpha) * math.log(x_min) - math.log(alpha - 1.0)
    return _log_integral_power(alpha, x_min, x_max)


def _cont_pl_ks(tail: np.ndarray, alpha: float, x_min: float, x_max: float | None) -> float:
    s = np.sort(tail)
    n = float(s.size)
    emp_cdf = np.arange(1, s.size + 1, dtype=np.float64) / n
    emp_prev = np.arange(0, s.size, dtype=np.float64) / n
    if x_max is None:
        model_cdf = 1.0 - (s / x_min) ** (1.0 - alpha)
    else:
        log_z = _cont_pl_log_norm(alpha, x_min, x_max)
        log_r_full = math.log(x_max / x_min)
        one_m = 1.0 - alpha
        if abs(one_m * log_r_full) < 1e-7:
            model_cdf = np.log(s / x_min) / log_r_full
        else:
            vals = np.empty(s.size, dtype=np.float64)
            for i, sv in enumerate(s):
                vals[i] = 0.0 if sv <= x_min else math.exp(min(_log_integral_power(alpha, x_min, float(sv)) - log_z, 0.0))
            model_cdf = vals
    model_cdf = np.clip(model_cdf, 0.0, 1.0)
    return float(max(np.max(np.abs(emp_cdf - model_cdf)), np.max(np.abs(emp_prev - model_cdf))))


def _fit_power_law_fixed(
    tail: np.ndarray, *, domain: str, x_min: float, x_max: float | None
) -> tuple[float, np.ndarray, float]:
    log_t = np.log(tail)
    mean_log = float(np.mean(log_t))
    if domain == "discrete":
        k_min = round(x_min)
        k_max = None if x_max is None else round(x_max)
        lo = _ALPHA_MIN_UNBOUNDED if k_max is None else _ALPHA_MIN_BOUNDED

        def nll_disc(a: float) -> float:
            return a * mean_log + _disc_pl_log_sum(a, k_min, k_max)

        opt = minimize_scalar(nll_disc, bounds=(lo, _ALPHA_MAX), method="bounded")
        alpha = float(opt.x)
        ll = -alpha * log_t - _disc_pl_log_sum(alpha, k_min, k_max)
        ks = _disc_pl_ks(tail, alpha, k_min, k_max)
        return alpha, ll, ks

    if x_max is None:
        denom = float(np.sum(np.log(tail / x_min)))
        alpha = float(np.clip(1.0 + tail.size / max(denom, 1e-300), _ALPHA_MIN_UNBOUNDED, _ALPHA_MAX))
    else:
        def nll_cont(a: float) -> float:
            return a * mean_log + _cont_pl_log_norm(a, x_min, x_max)

        opt = minimize_scalar(nll_cont, bounds=(_ALPHA_MIN_BOUNDED, _ALPHA_MAX), method="bounded")
        alpha = float(opt.x)
    ll = -alpha * log_t - _cont_pl_log_norm(alpha, x_min, x_max)
    ks = _cont_pl_ks(tail, alpha, x_min, x_max)
    return alpha, ll, ks


def _trunc_exp_mean_frac(u: float) -> float:
    """Dimensionless mean E[Y]/W for Y ~ TruncExp(lam = u/W) on [0, W]."""
    if abs(u) < 1e-5:
        return 0.5 - u / 12.0 + (u * u * u) / 720.0
    if u > 700.0:
        return 1.0 / u
    return (1.0 / u) - (1.0 / math.expm1(u))


def _fit_exp_ll(
    tail: np.ndarray, *, domain: str, x_min: float, x_max: float | None
) -> np.ndarray:
    y = tail - x_min
    y_bar = float(np.mean(y))
    if domain == "discrete":
        if x_max is None:
            lam = math.log1p(1.0 / max(y_bar, 1e-12))
            log_z = -math.log(-math.expm1(-lam))
        else:
            span = round(x_max) - round(x_min) + 1
            max_lam = max(50.0, 2.0 * math.log1p(1.0 / max(y_bar, 1e-12)))

            def nll_dexp(lm: float) -> float:
                log_num = math.log(-math.expm1(-lm * span)) if lm * span < 700.0 else 0.0
                log_den = math.log(-math.expm1(-lm)) if lm < 700.0 else 0.0
                return lm * y_bar + log_num - log_den

            opt = minimize_scalar(nll_dexp, bounds=(1e-12, max_lam), method="bounded")
            lam = float(opt.x)
            log_num = math.log(-math.expm1(-lam * span)) if lam * span < 700.0 else 0.0
            log_den = math.log(-math.expm1(-lam)) if lam < 700.0 else 0.0
            log_z = log_num - log_den
        return -lam * y - log_z

    if x_max is None:
        lam = 1.0 / max(y_bar, 1e-300)
        return math.log(lam) - lam * y

    width = x_max - x_min
    frac = y_bar / width
    if frac >= 0.5 - 1e-12:
        return np.full(tail.size, -math.log(width), dtype=np.float64)
    if frac < 1e-3:
        lam = 1.0 / max(y_bar, 1e-300)
        return math.log(lam) - lam * y
    u_hi = max(10.0, 2.0 / frac)
    u_lo = 1e-12
    u_hat = float(brentq(lambda u: _trunc_exp_mean_frac(u) - frac, u_lo, u_hi))
    lam = u_hat / width
    log_z = (math.log(-math.expm1(-u_hat)) if u_hat < 700.0 else 0.0) - math.log(lam)
    return -lam * y - log_z


def _fit_lognormal_ll(
    tail: np.ndarray, *, domain: str, x_min: float, x_max: float | None
) -> tuple[np.ndarray, bool]:
    log_t = np.log(tail)
    mu0 = float(np.mean(log_t))
    sd0 = max(float(np.std(log_t, ddof=0)), 0.1)
    init = np.array([mu0, math.log(sd0)], dtype=np.float64)
    mu_step = max(abs(mu0) * 0.2, sd0 * 0.5, 0.25)
    simplex = np.array([
        init,
        [mu0 + mu_step, math.log(sd0)],
        [mu0, math.log(sd0) + 0.5],
    ], dtype=np.float64)

    use_disc = domain == "discrete" and bool(np.all(tail - 0.5 < tail))
    if use_disc:
        log_lo_i = np.log(np.maximum(tail - 0.5, 1e-12))
        log_hi_i = np.log(tail + 0.5)
        log_a = math.log(max(x_min - 0.5, 1e-12))
        log_b = None if x_max is None else math.log(x_max + 0.5)

        def ll_vec_disc(params: np.ndarray) -> np.ndarray:
            mu, log_sig = float(params[0]), float(np.clip(params[1], -6.0, 6.0))
            sig = math.exp(log_sig)
            p_i = _log_norm_cdf_interval((log_lo_i - mu) / sig, (log_hi_i - mu) / sig)
            if log_b is None:
                norm_l = float(log_ndtr(-(log_a - mu) / sig))
            else:
                norm_l = float(_log_norm_cdf_interval((log_a - mu) / sig, (log_b - mu) / sig))
            return np.clip(p_i - norm_l, _MIN_LOG_PROB, 0.0)

        opt = minimize(
            lambda p: -float(np.mean(ll_vec_disc(p))),
            init,
            method="Nelder-Mead",
            options={"initial_simplex": simplex, "maxiter": 2000, "maxfev": 2000},
        )
        return ll_vec_disc(opt.x), bool(opt.success)

    log_a = math.log(x_min)
    log_b = None if x_max is None else math.log(x_max)

    def ll_vec_cont(params: np.ndarray) -> np.ndarray:
        mu, log_sig = float(params[0]), float(np.clip(params[1], -6.0, 6.0))
        sig = math.exp(log_sig)
        z = (log_t - mu) / sig
        base = -log_t - log_sig - _LOG_SQRT_2PI - 0.5 * z * z
        if log_b is None:
            norm_l = float(log_ndtr(-(log_a - mu) / sig))
        else:
            norm_l = float(_log_norm_cdf_interval((log_a - mu) / sig, (log_b - mu) / sig))
        return np.maximum(base - norm_l, _MIN_LOG_PROB)

    opt = minimize(
        lambda p: -float(np.mean(ll_vec_cont(p))),
        init,
        method="Nelder-Mead",
        options={"initial_simplex": simplex, "maxiter": 2000, "maxfev": 2000},
    )
    return ll_vec_cont(opt.x), bool(opt.success)


def _vuong_llr(ll_pl: np.ndarray, ll_alt: np.ndarray) -> tuple[float, float, float]:
    d = ll_pl - ll_alt
    r_tot = float(np.sum(d))
    if not math.isfinite(r_tot):
        return r_tot, math.nan, math.nan
    m = int(d.size)
    if m < 2 or is_constant(d):
        return r_tot, math.nan, 1.0
    sd = float(np.std(d, ddof=1))
    if not math.isfinite(sd):
        return r_tot, math.nan, math.nan
    if sd <= _NULL_STD_TOL:
        return r_tot, math.nan, 1.0
    z_v = r_tot / (math.sqrt(m) * sd)
    p_v = float(math.erfc(abs(z_v) / math.sqrt(2.0)))
    return r_tot, float(z_v), p_v


def _choose_xmin_candidates(values: np.ndarray, x_max: float | None, min_count: int) -> list[float]:
    elig = values if x_max is None else values[values <= x_max]
    uniq = np.unique(elig)
    valid = []
    for u in uniq:
        tail = elig[elig >= u]
        if tail.size >= min_count and np.unique(tail).size >= 2:
            valid.append(float(u))
    if len(valid) <= _MAX_XMIN_CANDS:
        return valid
    idx = np.unique(np.linspace(0, len(valid) - 1, _MAX_XMIN_CANDS).round().astype(int))
    return [valid[i] for i in idx]


def _fit_tail_distribution(
    values: np.ndarray,
    *,
    domain: str,
    x_min: float | None,
    x_max: float | None,
    min_count: int,
) -> dict[str, Any]:
    """Fit power law, exponential, and lognormal on the same tail with Vuong LLRs."""
    if domain == "discrete":
        x_min_eff = None if x_min is None else float(max(1, math.ceil(x_min)))
        x_max_eff = None if x_max is None else float(math.floor(x_max))
    else:
        x_min_eff = x_min
        x_max_eff = x_max

    nan_out: dict[str, Any] = {
        "exponent": math.nan,
        "x_min": math.nan,
        "x_max": None if x_max_eff is None else float(x_max_eff),
        "ks": math.nan,
        "n_tail": 0,
        "llr_exp": {"R": math.nan, "z": math.nan, "p": math.nan},
        "llr_lognormal": {"R": math.nan, "z": math.nan, "p": math.nan},
        "lognormal_converged": None,
        "skipped_reason": "insufficient_tail_samples",
    }
    if x_min_eff is not None and x_max_eff is not None and x_min_eff >= x_max_eff:
        return nan_out

    if x_min_eff is not None:
        mask = values >= x_min_eff
        if x_max_eff is not None:
            mask &= values <= x_max_eff
        tail = values[mask]
        if tail.size < min_count or np.unique(tail).size < 2:
            return nan_out
        best_xmin = float(x_min_eff)
        alpha, ll_pl, ks = _fit_power_law_fixed(tail, domain=domain, x_min=best_xmin, x_max=x_max_eff)
    else:
        cands = _choose_xmin_candidates(values, x_max_eff, min_count)
        if not cands:
            return nan_out
        best_pack = None
        for cand in cands:
            mask = values >= cand
            if x_max_eff is not None:
                mask &= values <= x_max_eff
            tail_c = values[mask]
            a_c, ll_c, ks_c = _fit_power_law_fixed(tail_c, domain=domain, x_min=cand, x_max=x_max_eff)
            if best_pack is None or ks_c < best_pack[0]:
                best_pack = (ks_c, cand, a_c, ll_c, tail_c)
        assert best_pack is not None
        ks, best_xmin, alpha, ll_pl, tail = best_pack

    ll_exp = _fit_exp_ll(tail, domain=domain, x_min=best_xmin, x_max=x_max_eff)
    ll_ln, ln_ok = _fit_lognormal_ll(tail, domain=domain, x_min=best_xmin, x_max=x_max_eff)
    r_exp, z_exp, p_exp = _vuong_llr(ll_pl, ll_exp)
    r_ln, z_ln, p_ln = _vuong_llr(ll_pl, ll_ln)
    return {
        "exponent": float(alpha),
        "x_min": float(best_xmin),
        "x_max": None if x_max_eff is None else float(x_max_eff),
        "ks": float(ks),
        "n_tail": int(tail.size),
        "llr_exp": {"R": r_exp, "z": z_exp, "p": p_exp},
        "llr_lognormal": {"R": r_ln, "z": z_ln, "p": p_ln},
        "lognormal_converged": ln_ok,
        "skipped_reason": None,
    }


def _compute_scaling(
    sizes: np.ndarray,
    durations: np.ndarray,
    *,
    d_min_used: float,
    d_max_used: float | None,
    tau_size: float,
    alpha_dur: float,
) -> tuple[float, float, float, float, np.ndarray, np.ndarray]:
    if math.isfinite(d_min_used):
        mask = durations >= d_min_used
        if d_max_used is not None:
            mask &= durations <= d_max_used
    else:
        mask = np.ones(durations.size, dtype=bool)
    d_sub = durations[mask]
    s_sub = sizes[mask]
    uniq_t = np.unique(d_sub)
    mean_s = np.asarray([float(np.mean(s_sub[d_sub == t_val])) for t_val in uniq_t], dtype=np.float64)
    pos = (uniq_t > 0) & (mean_s > 0.0) & np.isfinite(mean_s)
    uniq_t = uniq_t[pos]
    mean_s = mean_s[pos]

    gamma_pred = (
        float((alpha_dur - 1.0) / (tau_size - 1.0))
        if (math.isfinite(tau_size) and math.isfinite(alpha_dur) and tau_size > 1.0 and alpha_dur > 1.0)
        else math.nan
    )
    if uniq_t.size < 3:
        return math.nan, gamma_pred, math.nan, math.nan, uniq_t, mean_s
    log_t = np.log(uniq_t.astype(np.float64))
    log_s = np.log(mean_s)
    if is_constant(log_t):
        return math.nan, gamma_pred, math.nan, math.nan, uniq_t, mean_s
    slope, intercept = np.polyfit(log_t, log_s, deg=1)
    log_pred = slope * log_t + intercept
    ss_res = float(np.sum((log_s - log_pred) ** 2))
    ss_tot = float(np.sum((log_s - float(np.mean(log_s))) ** 2))
    r2 = float(r_squared(ss_res, ss_tot))
    gamma_fit = float(slope)
    gap = float(abs(gamma_fit - gamma_pred)) if (math.isfinite(gamma_fit) and math.isfinite(gamma_pred)) else math.nan
    return gamma_fit, gamma_pred, gap, r2, uniq_t, mean_s


def _run_avalanche_surrogates(
    arr_2d: np.ndarray,
    *,
    threshold: float,
    obs_mean_size: float,
    obs_mean_dur: float,
    n_surr: int,
    gen: np.random.Generator,
) -> tuple[float | None, float | None, float | None, float | None, dict[str, Any]]:
    if n_surr <= 0:
        return None, None, None, None, {}
    n_trials, n_bins = arr_2d.shape
    ms_d = np.full(n_surr, math.nan, dtype=np.float64)
    md_d = np.full(n_surr, math.nan, dtype=np.float64)
    for i in range(n_surr):
        perm = np.empty_like(arr_2d)
        for k in range(n_trials):
            perm[k] = arr_2d[k, gen.permutation(n_bins)]
        s_i, d_i, _, _ = _extract_runs_2d(perm, threshold)
        if s_i.size > 0:
            ms_d[i] = float(np.mean(s_i))
            md_d[i] = float(np.mean(d_i))

    def _one_sided(draws: np.ndarray, obs: float) -> tuple[float | None, float | None, float | None, float | None, int]:
        fin = draws[np.isfinite(draws)]
        nv = int(fin.size)
        if nv == 0:
            return None, None, None, None, 0
        mu = float(np.mean(fin))
        if nv >= 2 and not is_constant(fin):
            sd = float(np.std(fin, ddof=1))
            z = float((obs - mu) / sd) if sd > _NULL_STD_TOL else math.nan
        else:
            sd = math.nan
            z = math.nan
        cnt = _count_at_least_as_extreme(fin, obs, "greater")
        return float(_p_from_count(cnt, nv, "greater")), z, mu, sd, nv

    p_ms, z_ms, mu_ms, sd_ms, nv_ms = _one_sided(ms_d, obs_mean_size)
    p_md, z_md, mu_md, sd_md, nv_md = _one_sided(md_d, obs_mean_dur)
    summary = {
        "mean_size_mean": mu_ms,
        "mean_size_std": sd_ms,
        "n_valid_mean_size": nv_ms,
        "mean_duration_mean": mu_md,
        "mean_duration_std": sd_md,
        "n_valid_mean_duration": nv_md,
    }
    return p_ms, z_ms, p_md, z_md, summary


def _compute_avalanches(
    cfg: dict[str, Any],
    *,
    gen: np.random.Generator,
    seed_entropy: int,
    checked_class: str | None,
) -> dict[str, Any]:
    """Run avalanche segmentation, power-law MLE/Vuong tests, scaling, and surrogates."""
    arr_2d = cfg["arr_2d"]
    thresh = float(cfg["threshold"])
    sizes, durations, n_edge, sigma_naive = _extract_runs_2d(arr_2d, thresh)
    n_av = int(sizes.size)

    params = {
        "threshold": thresh,
        "size_min": cfg["size_min"],
        "size_max": cfg["size_max"],
        "duration_min": cfg["duration_min"],
        "duration_max": cfg["duration_max"],
        "min_avalanches": int(cfg["min_avalanches"]),
        "null_method": cfg["null_method"],
        "n_surrogates": int(cfg["n_surrogates"]),
        "surrogate_scheme": cfg["null_method"],
        "signal_class": checked_class,
        "orig_ndim": int(cfg["orig_ndim"]),
    }
    diagnostics: dict[str, Any] = {
        "n_edge_touching": n_edge,
        "size_domain": None,
        "size_skipped_reason": None,
        "duration_skipped_reason": None,
        "size_lognormal_converged": None,
        "duration_lognormal_converged": None,
        "reason": None,
    }
    if n_av < int(cfg["min_avalanches"]):
        diagnostics["reason"] = "insufficient_avalanches"
        return {
            "sizes": sizes,
            "durations": durations,
            "n_avalanches": n_av,
            "branching_parameter_naive": sigma_naive,
            "size_exponent": math.nan,
            "size_min_used": math.nan,
            "size_max_used": cfg["size_max"],
            "size_ks": math.nan,
            "size_n_tail": 0,
            "size_llr_exp": {"R": math.nan, "z": math.nan, "p": math.nan},
            "size_llr_lognormal": {"R": math.nan, "z": math.nan, "p": math.nan},
            "duration_exponent": math.nan,
            "duration_min_used": math.nan,
            "duration_max_used": cfg["duration_max"],
            "duration_ks": math.nan,
            "duration_n_tail": 0,
            "duration_llr_exp": {"R": math.nan, "z": math.nan, "p": math.nan},
            "duration_llr_lognormal": {"R": math.nan, "z": math.nan, "p": math.nan},
            "scaling_exponent_fit": math.nan,
            "scaling_exponent_pred": math.nan,
            "scaling_gap": math.nan,
            "scaling_r2": math.nan,
            "scaling_durations": np.empty(0, dtype=np.int64),
            "scaling_mean_sizes": np.empty(0, dtype=np.float64),
            "p_mean_size": None,
            "z_mean_size": None,
            "p_mean_duration": None,
            "z_mean_duration": None,
            "surrogate_summary": {},
            "n_trials": int(cfg["n_trials"]),
            "n_bins": int(cfg["n_bins"]),
            "is_degenerate": True,
            "seed_entropy": int(seed_entropy),
            "params": params,
            "diagnostics": diagnostics,
        }

    is_discrete_size = bool(np.all(sizes >= 1.0) and np.all(np.abs(sizes - np.round(sizes)) <= 1e-12))
    size_domain = "discrete" if is_discrete_size else "continuous"
    diagnostics["size_domain"] = size_domain
    size_vals = np.round(sizes) if is_discrete_size else sizes
    min_tail = max(5, min(int(cfg["min_avalanches"]), n_av))

    s_fit = _fit_tail_distribution(
        size_vals, domain=size_domain, x_min=cfg["size_min"], x_max=cfg["size_max"], min_count=min_tail
    )
    d_fit = _fit_tail_distribution(
        durations.astype(np.float64),
        domain="discrete",
        x_min=None if cfg["duration_min"] is None else float(cfg["duration_min"]),
        x_max=None if cfg["duration_max"] is None else float(cfg["duration_max"]),
        min_count=min_tail,
    )
    diagnostics["size_skipped_reason"] = s_fit["skipped_reason"]
    diagnostics["duration_skipped_reason"] = d_fit["skipped_reason"]
    diagnostics["size_lognormal_converged"] = s_fit["lognormal_converged"]
    diagnostics["duration_lognormal_converged"] = d_fit["lognormal_converged"]

    gamma_fit, gamma_pred, gap, s_r2, sc_d, sc_ms = _compute_scaling(
        sizes, durations,
        d_min_used=float(d_fit["x_min"]),
        d_max_used=d_fit["x_max"],
        tau_size=float(s_fit["exponent"]),
        alpha_dur=float(d_fit["exponent"]),
    )
    p_ms, z_ms, p_md, z_md, surr_summary = _run_avalanche_surrogates(
        arr_2d,
        threshold=thresh,
        obs_mean_size=float(np.mean(sizes)),
        obs_mean_dur=float(np.mean(durations)),
        n_surr=int(cfg["n_surrogates"]),
        gen=gen,
    )
    return {
        "sizes": sizes,
        "durations": durations,
        "n_avalanches": n_av,
        "branching_parameter_naive": sigma_naive,
        "size_exponent": float(s_fit["exponent"]),
        "size_min_used": float(s_fit["x_min"]),
        "size_max_used": s_fit["x_max"],
        "size_ks": float(s_fit["ks"]),
        "size_n_tail": int(s_fit["n_tail"]),
        "size_llr_exp": s_fit["llr_exp"],
        "size_llr_lognormal": s_fit["llr_lognormal"],
        "duration_exponent": float(d_fit["exponent"]),
        "duration_min_used": float(d_fit["x_min"]),
        "duration_max_used": d_fit["x_max"],
        "duration_ks": float(d_fit["ks"]),
        "duration_n_tail": int(d_fit["n_tail"]),
        "duration_llr_exp": d_fit["llr_exp"],
        "duration_llr_lognormal": d_fit["llr_lognormal"],
        "scaling_exponent_fit": gamma_fit,
        "scaling_exponent_pred": gamma_pred,
        "scaling_gap": gap,
        "scaling_r2": s_r2,
        "scaling_durations": sc_d,
        "scaling_mean_sizes": sc_ms,
        "p_mean_size": p_ms,
        "z_mean_size": z_ms,
        "p_mean_duration": p_md,
        "z_mean_duration": z_md,
        "surrogate_summary": surr_summary,
        "n_trials": int(cfg["n_trials"]),
        "n_bins": int(cfg["n_bins"]),
        "is_degenerate": False,
        "seed_entropy": int(seed_entropy),
        "params": params,
        "diagnostics": diagnostics,
    }
