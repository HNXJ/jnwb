"""Private computational helpers for :func:`jnwb.spiking.mean_matched_fano_factor`.

Implements time-resolved mean-matched Fano factor variability-quenching analysis
following Churchland et al. (2010), *Nature Neuroscience* 13(3), 369-378,
doi:10.1038/nn.2501.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
from scipy.stats import norm

from ._crossnobis import _contains_masked_element
from .spectral._bursts import _to_finite_float
from .spectral._gp import _contains_bool_element


def _is_exact_int(val: Any) -> bool:
    return not isinstance(val, (bool, np.bool_)) and isinstance(val, (int, np.integer))


def _validate_strict_bool(val: Any, name: str, func_name: str) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, np.bool_):
        raise ValueError(f"{func_name}: {name} must be a Python bool, not numpy.bool_.")  # noqa: TRY004
    raise ValueError(f"{func_name}: {name} must be a bool; got {type(val).__name__}.")


def _validate_single_condition_array(arr_in: Any, label: str, func_name: str) -> np.ndarray:
    if isinstance(arr_in, (str, bytes, dict, set, frozenset)) or _contains_masked_element(arr_in):
        raise ValueError(f"{func_name}: {label} must be a regular 3-D real numeric array.")
    if _contains_bool_element(arr_in):
        raise ValueError(f"{func_name}: {label} must be real numeric, not boolean.")
    try:
        raw = np.asarray(arr_in)
    except ValueError as exc:
        raise ValueError(f"{func_name}: {label} must be a regular numeric array.") from exc
    if raw.dtype == np.bool_ or np.iscomplexobj(raw) or not np.issubdtype(raw.dtype, np.number):
        raise ValueError(f"{func_name}: {label} must be real numeric; got dtype {raw.dtype}.")
    if raw.ndim != 3:
        raise ValueError(
            f"{func_name}: {label} must be 3-D (n_units, n_trials, n_times); got shape {raw.shape}."
        )
    try:
        arr = np.asarray(raw, dtype=np.float64)
    except OverflowError as exc:
        raise ValueError(f"{func_name}: {label} contains values outside float64 range.") from exc
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{func_name}: {label} contains non-finite values.")
    if np.any(arr < 0.0):
        raise ValueError(f"{func_name}: {label} must contain non-negative counts.")
    n_units, n_trials, n_times = arr.shape
    if n_units < 1 or n_times < 1:
        raise ValueError(f"{func_name}: {label} must be non-empty; got shape {arr.shape}.")
    if n_trials < 2:
        raise ValueError(
            f"{func_name}: {label} requires at least 2 trials for unbiased variance; got {n_trials}."
        )
    return arr


def _validate_counts_input(counts: Any, func_name: str) -> list[np.ndarray]:
    """Validate 3-D, 4-D, or sequence of 3-D condition count arrays."""
    if isinstance(counts, (str, bytes, dict, set, frozenset)) or _contains_masked_element(counts):
        raise ValueError(
            f"{func_name}: counts must be a 3-D array, 4-D array, or sequence of 3-D arrays."
        )
    if isinstance(counts, Sequence):
        if len(counts) == 0:
            raise ValueError(f"{func_name}: counts sequence must be non-empty.")
        first = counts[0]
        is_cond_seq = isinstance(first, np.ndarray) and first.ndim == 3
        if not is_cond_seq and isinstance(first, Sequence) and not isinstance(first, (str, bytes)):
            try:
                is_cond_seq = np.asarray(first).ndim == 3
            except ValueError as exc:
                raise ValueError(f"{func_name}: irregular nested counts input.") from exc
        if is_cond_seq:
            cond_list = [
                _validate_single_condition_array(item, f"counts[{i}]", func_name)
                for i, item in enumerate(counts)
            ]
            n_times_ref = cond_list[0].shape[2]
            for i, item in enumerate(cond_list[1:], start=1):
                if item.shape[2] != n_times_ref:
                    raise ValueError(
                        f"{func_name}: counts[{i}] has n_times={item.shape[2]}, "
                        f"expected {n_times_ref} to match counts[0]."
                    )
            return cond_list

    if _contains_bool_element(counts):
        raise ValueError(f"{func_name}: counts must be real numeric, not boolean.")
    try:
        raw = np.asarray(counts)
    except ValueError as exc:
        raise ValueError(
            f"{func_name}: counts must be a regular 3-D/4-D array or sequence of 3-D arrays."
        ) from exc
    if raw.dtype == np.bool_ or np.iscomplexobj(raw) or not np.issubdtype(raw.dtype, np.number):
        raise ValueError(f"{func_name}: counts must be real numeric; got dtype {raw.dtype}.")
    if raw.ndim == 3:
        return [_validate_single_condition_array(raw, "counts", func_name)]
    if raw.ndim == 4:
        if raw.shape[0] < 1:
            raise ValueError(f"{func_name}: counts must have at least 1 condition; got shape {raw.shape}.")
        return [
            _validate_single_condition_array(raw[c], f"counts[{c}]", func_name)
            for c in range(raw.shape[0])
        ]
    raise ValueError(
        f"{func_name}: counts must be 3-D (n_units, n_trials, n_times), "
        f"4-D (n_conditions, n_units, n_trials, n_times), or a sequence of 3-D arrays; "
        f"got shape {raw.shape}."
    )


def _validate_mmf_params(
    *,
    n_resamples: Any,
    bin_width: Any,
    n_bins: Any,
    weighted: Any,
    ci_level: Any,
    min_matched_points: Any,
    eps: Any,
    func_name: str,
) -> dict[str, Any]:
    if not _is_exact_int(n_resamples):
        raise ValueError(f"{func_name}: n_resamples must be an integer; got {n_resamples!r}.")
    n_res = int(n_resamples)
    if n_res < 1:
        raise ValueError(f"{func_name}: n_resamples must be >= 1; got {n_res}.")

    if (bin_width is None) == (n_bins is None):
        raise ValueError(
            f"{func_name}: specify exactly one of bin_width or n_bins (not both or neither)."
        )
    bw: float | None = None
    if bin_width is not None:
        bw = _to_finite_float(bin_width, "bin_width", func_name)
        if bw <= 0.0:
            raise ValueError(f"{func_name}: bin_width must be > 0; got {bin_width!r}.")

    n_bins_i: int | None = None
    if n_bins is not None:
        if not _is_exact_int(n_bins):
            raise ValueError(f"{func_name}: n_bins must be an integer; got {n_bins!r}.")
        n_bins_i = int(n_bins)
        if n_bins_i < 2:
            raise ValueError(f"{func_name}: n_bins must be >= 2; got {n_bins_i}.")

    weighted_flag = _validate_strict_bool(weighted, "weighted", func_name)

    ci_f = _to_finite_float(ci_level, "ci_level", func_name)
    if not (0.0 < ci_f < 1.0):
        raise ValueError(f"{func_name}: ci_level must lie strictly in (0, 1); got {ci_level!r}.")

    if not _is_exact_int(min_matched_points):
        raise ValueError(
            f"{func_name}: min_matched_points must be an integer; got {min_matched_points!r}."
        )
    min_pts = int(min_matched_points)
    if min_pts < 1:
        raise ValueError(f"{func_name}: min_matched_points must be >= 1; got {min_pts}.")

    eps_f = _to_finite_float(eps, "eps", func_name)
    if eps_f <= 0.0:
        raise ValueError(f"{func_name}: eps must be > 0; got {eps!r}.")

    return {
        "n_res": n_res,
        "bw": bw,
        "n_bins_i": n_bins_i,
        "weighted": weighted_flag,
        "ci_f": ci_f,
        "min_pts": min_pts,
        "eps_f": eps_f,
    }


def _zero_intercept_slope(
    mu: np.ndarray,
    var: np.ndarray,
    *,
    weighted: bool,
    eps: float,
) -> tuple[float, float]:
    """Compute zero-intercept regression slope of variance on mean and its variance.

    Restricts regression and residual degrees of freedom to active points
    (``mu > 0``), because non-negative counts with ``mu == 0`` force ``var == 0``
    and contribute zero leverage and zero residual.

    When ``weighted=True``, forms transformed regressors ``xw = mu / (mu + eps)``
    (strictly bounded in ``(0, 1]``) and ``yw = var / (mu + eps)``, avoiding any
    squaring overflow above ``sqrt(DBL_MAX)``. When ``weighted=False``, applies
    scale-safe OLS. Returns ``(slope, slope_var)``.
    """
    if mu.size == 0 or not (np.all(np.isfinite(mu)) and np.all(np.isfinite(var))):
        return float("nan"), float("nan")
    pos = mu > 0.0
    n_pos = int(np.count_nonzero(pos))
    if n_pos == 0:
        return float("nan"), float("nan")

    mu_p = mu[pos]
    var_p = var[pos]

    if weighted:
        # Avoid mu + eps overflow near float64 max while keeping exact xw = mu / (mu + eps).
        with np.errstate(over="ignore", under="ignore"):
            mu_plus_eps = mu_p + eps
            xw = np.where(np.isfinite(mu_plus_eps), mu_p / mu_plus_eps, 1.0)
            yw = np.where(np.isfinite(mu_plus_eps), var_p / mu_plus_eps, var_p / mu_p)
    else:
        max_mu = float(np.max(mu_p))
        if max_mu <= 0.0:
            return float("nan"), float("nan")
        xw = mu_p / max_mu
        yw = var_p / max_mu

    max_yw = float(np.max(np.abs(yw)))
    sy = max_yw if (max_yw > 1e100 or (0.0 < max_yw < 1e-100)) else 1.0
    yw_s = yw / sy

    denom = float(np.sum(xw * xw))
    if not np.isfinite(denom) or denom <= 0.0:
        return float("nan"), float("nan")
    slope_s = float(np.sum(xw * yw_s) / denom)
    with np.errstate(over="ignore", under="ignore"):
        slope = slope_s * sy
    if not np.isfinite(slope):
        return float("nan"), float("nan")
    if n_pos < 2:
        return slope, float("nan")
    resid_s = yw_s - slope_s * xw
    rss_s = float(np.sum(resid_s * resid_s))
    s2_s = rss_s / float(n_pos - 1)
    with np.errstate(over="ignore", under="ignore"):
        slope_var = float((s2_s / denom) * (sy * sy))
    if not np.isfinite(slope_var) or slope_var < 0.0:
        slope_var = float("nan")
    return slope, slope_var


def _pool_condition_moments(cond_arrays: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray, int]:
    """Compute per-(unit, time) overflow- and underflow-safe means and ddof=1 variances."""
    n_units_total = int(sum(arr.shape[0] for arr in cond_arrays))
    mean_list = []
    var_list = []
    for arr in cond_arrays:
        slice_max = np.max(arr, axis=1, keepdims=True)
        need_scale = (slice_max > 1e100) | ((slice_max > 0.0) & (slice_max < 1e-100))
        safe_scale = np.where(need_scale, slice_max, 1.0)
        arr_s = arr / safe_scale
        s_2d = safe_scale[:, 0, :]
        with np.errstate(over="ignore", under="ignore"):
            mu = np.mean(arr_s, axis=1) * s_2d
            var = (np.var(arr_s, axis=1, ddof=1) * s_2d) * s_2d
        mean_list.append(mu)
        var_list.append(var)
    return np.concatenate(mean_list, axis=0), np.concatenate(var_list, axis=0), n_units_total


def _compute_raw_curves(
    means: np.ndarray,
    vars_: np.ndarray,
    *,
    weighted: bool,
    eps: float,
    z_crit: float,
) -> tuple[np.ndarray, ...]:
    n_times = int(means.shape[1])
    raw_fano = np.full(n_times, float("nan"), dtype=np.float64)
    raw_se = np.full(n_times, float("nan"), dtype=np.float64)
    raw_ci_low = np.full(n_times, float("nan"), dtype=np.float64)
    raw_ci_high = np.full(n_times, float("nan"), dtype=np.float64)
    raw_mean_count = np.mean(means, axis=0).astype(np.float64)
    raw_ratio_mean = np.full(n_times, float("nan"), dtype=np.float64)
    raw_ratio_median = np.full(n_times, float("nan"), dtype=np.float64)
    for t in range(n_times):
        mu_t, v_t = means[:, t], vars_[:, t]
        slope, s_var = _zero_intercept_slope(mu_t, v_t, weighted=weighted, eps=eps)
        raw_fano[t] = slope
        if np.isfinite(s_var):
            se = math.sqrt(s_var)
            raw_se[t] = se
            raw_ci_low[t] = slope - z_crit * se
            raw_ci_high[t] = slope + z_crit * se
        pos = mu_t > 0.0
        if np.any(pos):
            ratios = v_t[pos] / mu_t[pos]
            raw_ratio_mean[t] = float(np.mean(ratios))
            raw_ratio_median[t] = float(np.median(ratios))
    return raw_fano, raw_se, raw_ci_low, raw_ci_high, raw_mean_count, raw_ratio_mean, raw_ratio_median


def _build_common_histogram(
    means: np.ndarray,
    max_mu: float,
    bw: float | None,
    n_bins_i: int | None,
    func_name: str,
) -> tuple[np.ndarray, np.ndarray, list[dict[int, np.ndarray]]]:
    """Build common histogram edges and O(T * M log M) per-(time, bin) member maps."""
    if bw is not None:
        ratio = max_mu / bw
        if not np.isfinite(ratio) or ratio > 100_000.0:
            raise ValueError(
                f"{func_name}: bin_width={bw!r} yields too many bins (> 100000) for max mean count {max_mu!r}."
            )
        n_b = max(1, math.ceil(ratio))
        with np.errstate(over="ignore"):
            upper = n_b * bw
        if np.isfinite(upper):
            edges = np.linspace(0.0, upper, n_b + 1, dtype=np.float64)
            # Only widen when max_mu genuinely exceeds upper beyond 4 ULPs.
            if edges[-1] < max_mu and (max_mu - edges[-1]) > 4.0 * float(np.finfo(np.float64).eps) * max_mu:
                with np.errstate(over="ignore"):
                    nxt = edges[-1] + bw
                if np.isfinite(nxt):
                    edges = np.append(edges, nxt)
        else:
            edges = np.linspace(0.0, max_mu, n_b + 1, dtype=np.float64)
    else:
        assert n_bins_i is not None
        edges = np.linspace(0.0, max_mu, n_bins_i + 1, dtype=np.float64)

    n_times = int(means.shape[1])
    n_hist_bins = edges.size - 1
    # Sparse per-time dict of occupied bins -> exact O(T * M log M), avoiding O(T * M * H) scan.
    bin_maps: list[dict[int, np.ndarray]] = []
    common_hist: dict[int, int] | None = None
    for t in range(n_times):
        idx_bins = np.clip(np.searchsorted(edges, means[:, t], side="right") - 1, 0, n_hist_bins - 1)
        order = np.argsort(idx_bins, kind="stable")
        sorted_bins = idx_bins[order]
        unique_b, starts, counts_b = np.unique(sorted_bins, return_index=True, return_counts=True)
        t_map: dict[int, np.ndarray] = {}
        t_counts: dict[int, int] = {}
        for b, st, cnt in zip(unique_b.tolist(), starts.tolist(), counts_b.tolist(), strict=True):
            t_map[b] = order[st : st + cnt]
            t_counts[b] = cnt
        bin_maps.append(t_map)
        if common_hist is None:
            common_hist = dict(t_counts)
        else:
            common_hist = {
                b: min(prev_c, t_counts[b])
                for b, prev_c in common_hist.items()
                if b in t_counts
            }

    common_arr = np.zeros(n_hist_bins, dtype=np.int64)
    if common_hist:
        for b, cnt in common_hist.items():
            common_arr[b] = cnt
    return edges, common_arr, bin_maps


def _run_mean_matched_resamples(
    means: np.ndarray,
    vars_: np.ndarray,
    bin_maps: list[dict[int, np.ndarray]],
    common_hist: np.ndarray,
    *,
    n_res: int,
    weighted: bool,
    eps: float,
    z_crit: float,
    gen: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    n_times = int(means.shape[1])
    n_matched = int(np.sum(common_hist))
    active_bins = np.flatnonzero(common_hist > 0).tolist()
    fano_matched = np.full(n_times, float("nan"), dtype=np.float64)
    ci_low = np.full(n_times, float("nan"), dtype=np.float64)
    ci_high = np.full(n_times, float("nan"), dtype=np.float64)
    res_sd = np.full(n_times, float("nan"), dtype=np.float64)
    matched_mean = np.full(n_times, float("nan"), dtype=np.float64)
    n_finite_res = np.zeros(n_times, dtype=np.int64)

    for t in range(n_times):
        slopes = np.full(n_res, float("nan"), dtype=np.float64)
        svars = np.full(n_res, float("nan"), dtype=np.float64)
        m_means = np.full(n_res, float("nan"), dtype=np.float64)
        t_map = bin_maps[t]
        mu_t, v_t = means[:, t], vars_[:, t]
        for r in range(n_res):
            chosen = np.empty(n_matched, dtype=np.int64)
            pos = 0
            for b in active_bins:
                g_b = int(common_hist[b])
                pool = t_map[b]
                chosen[pos : pos + g_b] = (
                    pool if g_b == pool.size else gen.choice(pool, size=g_b, replace=False)
                )
                pos += g_b
            mu_sub, v_sub = mu_t[chosen], v_t[chosen]
            m_means[r] = float(np.mean(mu_sub))
            slopes[r], svars[r] = _zero_intercept_slope(mu_sub, v_sub, weighted=weighted, eps=eps)

        fin_s = np.isfinite(slopes)
        n_fin = int(np.count_nonzero(fin_s))
        n_finite_res[t] = n_fin
        if n_fin > 0:
            s_fin = slopes[fin_s]
            est = float(np.mean(s_fin))
            fano_matched[t] = est
            # Match the exact same finite-slope resample subset as fano_matched.
            matched_mean[t] = float(np.mean(m_means[fin_s]))
            if n_fin >= 2:
                between_var = float(np.var(s_fin, ddof=1))
                res_sd[t] = math.sqrt(between_var)
                fin_v = svars[fin_s & np.isfinite(svars)]
                n_v = int(fin_v.size)
                if n_v > 0:
                    # Rubin-style law of total variance combining within- and across-resample variance.
                    total_var = float(np.mean(fin_v)) + (1.0 + 1.0 / float(n_v)) * between_var
                    se_tot = math.sqrt(max(0.0, total_var))
                    ci_low[t] = est - z_crit * se_tot
                    ci_high[t] = est + z_crit * se_tot
    return fano_matched, ci_low, ci_high, res_sd, matched_mean, n_finite_res


def _compute_mean_matched_fano(
    counts: Any,
    *,
    n_resamples: int,
    bin_width: float | None,
    n_bins: int | None,
    weighted: bool,
    ci_level: float,
    min_matched_points: int,
    eps: float,
    gen: np.random.Generator,
    seed_entropy: int,
    checked_class: Any,
) -> dict[str, Any]:
    """Validate inputs and compute time-resolved raw and mean-matched Fano factor."""
    func_name = "mean_matched_fano_factor"
    cond_arrays = _validate_counts_input(counts, func_name)
    cfg = _validate_mmf_params(
        n_resamples=n_resamples,
        bin_width=bin_width,
        n_bins=n_bins,
        weighted=weighted,
        ci_level=ci_level,
        min_matched_points=min_matched_points,
        eps=eps,
        func_name=func_name,
    )
    n_conditions = len(cond_arrays)
    n_times = int(cond_arrays[0].shape[2])
    means, vars_, n_units_total = _pool_condition_moments(cond_arrays)
    n_points = int(means.shape[0])
    # Use isf on the upper tail to avoid catastrophic cancellation near ci_level = 1.0.
    z_crit = float(norm.isf(0.5 * (1.0 - cfg["ci_f"])))
    raw_fano, raw_se, raw_ci_lo, raw_ci_hi, raw_mean, raw_r_mean, raw_r_med = _compute_raw_curves(
        means, vars_, weighted=cfg["weighted"], eps=cfg["eps_f"], z_crit=z_crit
    )
    params: dict[str, Any] = {
        "n_resamples": cfg["n_res"],
        "bin_width": cfg["bw"],
        "n_bins_requested": cfg["n_bins_i"],
        "weighted": cfg["weighted"],
        "ci_level": cfg["ci_f"],
        "min_matched_points": cfg["min_pts"],
        "eps": cfg["eps_f"],
        "exchangeability_scheme": "mean_matched_subsample",
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": checked_class,
        "n_conditions": n_conditions,
        "n_points": n_points,
        "n_times": n_times,
    }
    max_mu = float(np.max(means))
    if max_mu <= 0.0:
        if cfg["bw"] is not None:
            edges = np.array([0.0, cfg["bw"]], dtype=np.float64)
        else:
            edges = np.linspace(0.0, 1.0, cfg["n_bins_i"] + 1, dtype=np.float64)
        nan_t = np.full(n_times, float("nan"), dtype=np.float64)
        return {
            "fano_raw": raw_fano,
            "fano_raw_se": raw_se,
            "fano_raw_ci_low": raw_ci_lo,
            "fano_raw_ci_high": raw_ci_hi,
            "fano_matched": nan_t.copy(),
            "fano_matched_ci_low": nan_t.copy(),
            "fano_matched_ci_high": nan_t.copy(),
            "fano_matched_resample_sd": nan_t.copy(),
            "raw_mean_count": raw_mean,
            "matched_mean_count": nan_t.copy(),
            "raw_ratio_mean": raw_r_mean,
            "raw_ratio_median": raw_r_med,
            "common_histogram": np.zeros(edges.size - 1, dtype=np.int64),
            "bin_edges": edges,
            "n_matched_points": 0,
            "n_total_points": n_points,
            "matched_fraction": 0.0,
            "n_conditions": n_conditions,
            "n_times": n_times,
            "is_degenerate": True,
            "seed_entropy": int(seed_entropy),
            "params": params,
            "diagnostics": {
                "degenerate_mean_match": True,
                "reason": "all_zero_counts",
                "n_units_total": n_units_total,
                "n_resamples_finite": [0] * n_times,
            },
        }

    edges, common_hist, bin_maps = _build_common_histogram(
        means, max_mu, cfg["bw"], cfg["n_bins_i"], func_name
    )
    n_matched = int(np.sum(common_hist))
    degenerate_mm = n_matched < cfg["min_pts"]
    if degenerate_mm:
        nan_t = np.full(n_times, float("nan"), dtype=np.float64)
        fm, ci_lo, ci_hi, res_sd, m_mean = nan_t.copy(), nan_t.copy(), nan_t.copy(), nan_t.copy(), nan_t.copy()
        n_fin = np.zeros(n_times, dtype=np.int64)
    else:
        fm, ci_lo, ci_hi, res_sd, m_mean, n_fin = _run_mean_matched_resamples(
            means, vars_, bin_maps, common_hist,
            n_res=cfg["n_res"], weighted=cfg["weighted"], eps=cfg["eps_f"], z_crit=z_crit, gen=gen,
        )
    all_nan_matched = bool(np.all(~np.isfinite(fm)))
    return {
        "fano_raw": raw_fano,
        "fano_raw_se": raw_se,
        "fano_raw_ci_low": raw_ci_lo,
        "fano_raw_ci_high": raw_ci_hi,
        "fano_matched": fm,
        "fano_matched_ci_low": ci_lo,
        "fano_matched_ci_high": ci_hi,
        "fano_matched_resample_sd": res_sd,
        "raw_mean_count": raw_mean,
        "matched_mean_count": m_mean,
        "raw_ratio_mean": raw_r_mean,
        "raw_ratio_median": raw_r_med,
        "common_histogram": common_hist,
        "bin_edges": edges,
        "n_matched_points": n_matched,
        "n_total_points": n_points,
        "matched_fraction": float(n_matched / n_points),
        "n_conditions": n_conditions,
        "n_times": n_times,
        "is_degenerate": bool(degenerate_mm or all_nan_matched),
        "seed_entropy": int(seed_entropy),
        "params": params,
        "diagnostics": {
            "degenerate_mean_match": bool(degenerate_mm or all_nan_matched),
            "reason": (
                "insufficient_overlap"
                if degenerate_mm
                else ("zero_matched_slope" if all_nan_matched else "ok")
            ),
            "n_units_total": n_units_total,
            "n_resamples_finite": n_fin.tolist(),
        },
    }
