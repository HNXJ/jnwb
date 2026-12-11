"""Dataset-agnostic spatial and spatiotemporal receptive field (RF) mapping."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

import numpy as np
from scipy import optimize

from .spiking import SpikeTrainsCSR
from ._dictlike import DictAccessMixin
from ._rng import RNGLike, recorded_rng
from ._units import SIGNAL_CLASSES, require_positive_fs

__all__ = [
    "RFMapResult",
    "fit_rf_gaussian_2d",
    "map_rf_grid",
    "map_rf_spikes",
    "map_rf_continuous",
    "rf_overlap",
]

_VALID_POLARITIES = ("auto", "positive", "negative")
_VALID_SUMMARIES = ("mean", "rms", "abs_mean", "power")
_VALID_METRICS = ("bhattacharyya", "mahalanobis", "euclidean")


@dataclass
class RFMapResult(DictAccessMixin):
    """Result of spatial or spatiotemporal receptive-field mapping."""

    unique_x: np.ndarray
    unique_y: np.ndarray
    unique_sizes: Optional[np.ndarray]
    location_means: np.ndarray
    location_baseline: Optional[np.ndarray]
    location_z: np.ndarray
    location_counts: np.ndarray
    grid_x: np.ndarray
    grid_y: np.ndarray
    response_map: np.ndarray
    baseline_map: Optional[np.ndarray]
    z_map: np.ndarray
    counts: np.ndarray
    spatiotemporal_map: Optional[np.ndarray]
    peak_lag_idx: Optional[int]
    center: Tuple[float, float]
    sigma: Tuple[float, float]
    angle_rad: float
    amplitude: float
    offset: float
    r2: float
    fitted_map: Optional[np.ndarray]
    fit_converged: bool
    snr: float
    f_statistic: float
    p_value: float
    significant: bool
    n_permutations: int
    alpha: float
    scheme: str
    rng: Any
    surrogate_seed_entropy: Optional[int]
    coord_unit: str
    signal_class: str
    n_trials: int


def _require_finite_1d(values: Any, name: str, func_name: str) -> np.ndarray:
    arr = np.asarray(values, dtype=float)
    if arr.ndim != 1:
        raise ValueError(f"{func_name}: {name} must be 1D, got shape {arr.shape}.")
    if arr.size == 0:
        raise ValueError(f"{func_name}: {name} must be non-empty.")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{func_name}: {name} contains non-finite values (NaN or Inf).")
    return arr


def _validate_window(win: Tuple[float, float], name: str, func_name: str) -> Tuple[float, float]:
    if len(win) != 2:
        raise ValueError(f"{func_name}: {name} must be a (start_s, end_s) pair.")
    a, b = float(win[0]), float(win[1])
    if not (np.isfinite(a) and np.isfinite(b)) or a >= b:
        raise ValueError(f"{func_name}: {name} must satisfy finite start_s < end_s; got {win!r}.")
    return a, b


def _validate_rf_options(
    *,
    coord_unit: str,
    signal_class: str,
    n_permutations: int,
    alpha: float,
    polarity: str,
    func_name: str,
) -> None:
    if not isinstance(coord_unit, str) or not coord_unit.strip():
        raise ValueError(f"{func_name}: coord_unit must be a non-empty string; got {coord_unit!r}.")
    if signal_class not in SIGNAL_CLASSES:
        allowed = " or ".join(repr(c) for c in SIGNAL_CLASSES)
        raise ValueError(f"{func_name}: signal_class must be {allowed}; got {signal_class!r}.")
    if isinstance(n_permutations, bool) or not isinstance(n_permutations, (int, np.integer)) or n_permutations < 0:
        raise ValueError(f"{func_name}: n_permutations must be a non-negative integer; got {n_permutations!r}.")
    if not np.isfinite(alpha) or not (0.0 < float(alpha) < 1.0):
        raise ValueError(f"{func_name}: alpha must lie in (0, 1); got {alpha!r}.")
    if polarity not in _VALID_POLARITIES:
        raise ValueError(f"{func_name}: polarity must be one of {_VALID_POLARITIES}; got {polarity!r}.")


def _eval_gaussian_2d(
    x: np.ndarray,
    y: np.ndarray,
    offset: float,
    amplitude: float,
    x0: float,
    y0: float,
    sigma_x: float,
    sigma_y: float,
    theta: float,
) -> np.ndarray:
    dx = x - x0
    dy = y - y0
    ct, st = np.cos(theta), np.sin(theta)
    xr = dx * ct + dy * st
    yr = -dx * st + dy * ct
    exponent = -0.5 * ((xr / sigma_x) ** 2 + (yr / sigma_y) ** 2)
    return offset + amplitude * np.exp(exponent)


def _canonicalize_ellipse(sigma_x: float, sigma_y: float, theta: float) -> Tuple[float, float, float]:
    sx, sy = float(abs(sigma_x)), float(abs(sigma_y))
    ang = float(theta)
    if sy > sx:
        sx, sy = sy, sx
        ang += 0.5 * np.pi
    ang = float(np.mod(ang, np.pi))
    return sx, sy, ang


def _prepare_fit_inputs(
    rf_map: np.ndarray,
    grid_x: np.ndarray,
    grid_y: np.ndarray,
    weights: Optional[np.ndarray],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, bool]:
    arr = np.asarray(rf_map, dtype=float)
    gx = np.asarray(grid_x, dtype=float)
    gy = np.asarray(grid_y, dtype=float)
    if np.any(np.isinf(arr)) or not np.all(np.isfinite(gx)) or not np.all(np.isfinite(gy)):
        raise ValueError("fit_rf_gaussian_2d: inputs must not contain Inf (NaN in rf_map marks missing cells).")
    is_2d = arr.ndim == 2
    if is_2d:
        if gx.ndim != 1 or gy.ndim != 1 or arr.shape != (gy.size, gx.size):
            raise ValueError(
                f"fit_rf_gaussian_2d: 2D rf_map shape {arr.shape} must match (len(grid_y), len(grid_x)) = {(gy.size, gx.size)}."
            )
        xx, yy = np.meshgrid(gx, gy)
        x_flat, y_flat, z_flat = xx.ravel(), yy.ravel(), arr.ravel()
    elif arr.ndim == 1 and gx.ndim == 1 and gy.ndim == 1 and arr.size == gx.size == gy.size:
        x_flat, y_flat, z_flat = gx, gy, arr
    else:
        raise ValueError(
            "fit_rf_gaussian_2d: provide 2D rf_map matching (len(grid_y), len(grid_x)) or 1D equal-length arrays."
        )
    if weights is not None:
        w = np.asarray(weights, dtype=float).ravel()
        if w.size != z_flat.size or np.any(~np.isfinite(w)) or np.any(w < 0):
            raise ValueError("fit_rf_gaussian_2d: weights must be finite, non-negative, and match rf_map size.")
    else:
        w = np.ones_like(z_flat)
    return x_flat, y_flat, z_flat, w, is_2d


def _unconverged_fit(fitted_shape: Tuple[int, ...]) -> Dict[str, Any]:
    return {
        "center": (float("nan"), float("nan")),
        "sigma": (float("nan"), float("nan")),
        "angle_rad": float("nan"),
        "amplitude": float("nan"),
        "offset": float("nan"),
        "r2": float("nan"),
        "fitted_map": np.full(fitted_shape, np.nan, dtype=float),
        "converged": False,
    }


def _min_step(coords: np.ndarray, span: float) -> float:
    uniq = np.unique(coords)
    if uniq.size >= 2:
        diffs = np.diff(uniq)
        pos = diffs[diffs > 0]
        if pos.size:
            return float(np.min(pos))
    return max(span * 0.1, 1e-3)


def fit_rf_gaussian_2d(
    rf_map: np.ndarray,
    grid_x: np.ndarray,
    grid_y: np.ndarray,
    *,
    weights: Optional[np.ndarray] = None,
    polarity: str = "auto",
) -> Dict[str, Any]:
    """Fit a 2D rotated elliptical Gaussian receptive field.

    Model: ``g(x, y) = offset + amplitude * exp(-0.5 * ((x'/sigma_x)^2 + (y'/sigma_y)^2))``,
    where ``(x', y')`` is rotated by ``angle_rad`` around ``center = (x0, y0)``,
    canonicalized with ``sigma_x >= sigma_y`` and ``angle_rad`` in ``[0, pi)``.

    References:
        Jones, J. P., & Palmer, L. A. (1987). The two-dimensional spatial structure of
        simple receptive fields in cat striate cortex. J. Neurophysiol.
        doi:10.1152/jn.1987.58.6.1187
    """
    if polarity not in _VALID_POLARITIES:
        raise ValueError(f"fit_rf_gaussian_2d: polarity must be one of {_VALID_POLARITIES}; got {polarity!r}.")
    x_all, y_all, z_all, w_all, is_2d = _prepare_fit_inputs(rf_map, grid_x, grid_y, weights)
    out_shape = (len(grid_y), len(grid_x)) if is_2d else x_all.shape

    mask = np.isfinite(z_all) & (w_all > 0)
    if int(np.count_nonzero(mask)) < 6:
        return _unconverged_fit(out_shape)

    x, y, z, w = x_all[mask], y_all[mask], z_all[mask], w_all[mask]
    sqrt_w = np.sqrt(w)
    if np.ptp(z) == 0.0:
        return _unconverged_fit(out_shape)

    x_min, x_max = float(np.min(x)), float(np.max(x))
    y_min, y_max = float(np.min(y)), float(np.max(y))
    span_x = max(x_max - x_min, 1e-6)
    span_y = max(y_max - y_min, 1e-6)
    step_x = _min_step(x, span_x)
    step_y = _min_step(y, span_y)

    z_med = float(np.median(z))
    pos_peak = float(np.max(z) - z_med)
    neg_peak = float(z_med - np.min(z))
    use_neg = (polarity == "negative") or (polarity == "auto" and neg_peak > pos_peak)
    idx_peak = int(np.argmin(z) if use_neg else np.argmax(z))
    amp0 = float(z[idx_peak] - z_med)
    if amp0 == 0.0:
        amp0 = -1e-6 if use_neg else 1e-6
    sx0 = max(step_x, 0.2 * span_x)
    sy0 = max(step_y, 0.2 * span_y)
    p0 = np.array([z_med, amp0, float(x[idx_peak]), float(y[idx_peak]), sx0, sy0, 0.0], dtype=float)

    z_span = max(float(np.ptp(z)), 1e-12)
    off_lo, off_hi = float(np.min(z) - z_span), float(np.max(z) + z_span)
    amp_lo, amp_hi = (-3.0 * z_span, 0.0) if polarity == "negative" else (
        (0.0, 3.0 * z_span) if polarity == "positive" else (-3.0 * z_span, 3.0 * z_span)
    )
    sig_lo_x, sig_hi_x = max(0.25 * step_x, 1e-6), 2.5 * span_x
    sig_lo_y, sig_hi_y = max(0.25 * step_y, 1e-6), 2.5 * span_y
    lb = np.array([off_lo, amp_lo, x_min - 0.1 * span_x, y_min - 0.1 * span_y, sig_lo_x, sig_lo_y, -np.pi])
    ub = np.array([off_hi, amp_hi, x_max + 0.1 * span_x, y_max + 0.1 * span_y, sig_hi_x, sig_hi_y, np.pi])
    p0 = np.clip(p0, lb + 1e-12, ub - 1e-12)

    def _resid(p: np.ndarray) -> np.ndarray:
        return sqrt_w * (_eval_gaussian_2d(x, y, *p) - z)

    def _jac(p: np.ndarray) -> np.ndarray:
        _, amp, x0, y0, sx, sy, th = p
        dx, dy = x - x0, y - y0
        ct, st = np.cos(th), np.sin(th)
        xr = dx * ct + dy * st
        yr = -dx * st + dy * ct
        u = xr / sx
        v = yr / sy
        e = np.exp(-0.5 * (u * u + v * v))
        ae = amp * e
        j = np.empty((x.size, 7), dtype=float)
        j[:, 0] = sqrt_w
        j[:, 1] = sqrt_w * e
        j[:, 2] = sqrt_w * ae * ((u / sx) * ct - (v / sy) * st)
        j[:, 3] = sqrt_w * ae * ((u / sx) * st + (v / sy) * ct)
        j[:, 4] = sqrt_w * ae * (u * u / sx)
        j[:, 5] = sqrt_w * ae * (v * v / sy)
        j[:, 6] = sqrt_w * ae * xr * yr * (1.0 / (sy * sy) - 1.0 / (sx * sx))
        return j

    res = optimize.least_squares(_resid, p0, jac=_jac, bounds=(lb, ub), method="trf", max_nfev=400)
    off, amp, x0, y0, sx, sy, th = [float(val) for val in res.x]
    sx, sy, th = _canonicalize_ellipse(sx, sy, th)

    z_hat = _eval_gaussian_2d(x, y, off, amp, x0, y0, sx, sy, th)
    z_bar = float(np.sum(w * z) / np.sum(w))
    ss_tot = float(np.sum(w * (z - z_bar) ** 2))
    ss_res = float(np.sum(w * (z - z_hat) ** 2))
    r2 = float(1.0 - ss_res / ss_tot) if ss_tot > 0 else float("nan")

    gx_arr, gy_arr = np.asarray(grid_x, dtype=float), np.asarray(grid_y, dtype=float)
    if is_2d:
        xx, yy = np.meshgrid(gx_arr, gy_arr)
        fitted_map = _eval_gaussian_2d(xx, yy, off, amp, x0, y0, sx, sy, th)
    else:
        fitted_map = _eval_gaussian_2d(gx_arr, gy_arr, off, amp, x0, y0, sx, sy, th)

    return {
        "center": (x0, y0),
        "sigma": (sx, sy),
        "angle_rad": th,
        "amplitude": amp,
        "offset": off,
        "r2": r2,
        "fitted_map": fitted_map,
        "converged": bool(res.success),
    }


def _anova_f_and_null(
    values: np.ndarray,
    inv: np.ndarray,
    counts: np.ndarray,
    n_permutations: int,
    groups: Optional[np.ndarray],
    gen: np.random.Generator,
) -> Tuple[float, float, str]:
    n_trials = values.size
    n_cond = counts.size
    if n_trials <= n_cond or n_cond < 2:
        return float("nan"), float("nan"), "none"

    centered = values - np.mean(values)
    ss_tot = float(np.dot(centered, centered))
    if ss_tot <= 0.0:
        return 0.0, (1.0 if n_permutations > 0 else float("nan")), (
            "within_group_label_permutation" if groups is not None else "trial_label_permutation"
        ) if n_permutations > 0 else "none"

    df_between = n_cond - 1
    df_within = n_trials - n_cond

    # Orthogonalized group-sum operator M of shape (n_cond, n_trials): ||M @ centered||^2 == SS_between
    m_mat = np.zeros((n_cond, n_trials), dtype=float)
    m_mat[inv, np.arange(n_trials)] = 1.0 / np.sqrt(counts[inv])

    obs_proj = m_mat @ centered
    ss_between_obs = float(np.dot(obs_proj, obs_proj))
    ss_within_obs = max(ss_tot - ss_between_obs, 0.0)
    if ss_within_obs <= 1e-15 * ss_tot:
        f_obs = float("inf")
    else:
        f_obs = (ss_between_obs / df_between) / (ss_within_obs / df_within)

    if n_permutations == 0:
        return float(f_obs), float("nan"), "none"

    if groups is None:
        scheme = "trial_label_permutation"
        perms = np.vstack([centered[gen.permutation(n_trials)] for _ in range(n_permutations)]).T
    else:
        scheme = "within_group_label_permutation"
        _, grp_inv = np.unique(groups, return_inverse=True)
        grp_indices = [np.flatnonzero(grp_inv == g) for g in range(int(grp_inv.max()) + 1)]
        perms = np.empty((n_trials, n_permutations), dtype=float)
        for p_idx in range(n_permutations):
            perm_vals = centered.copy()
            for idxs in grp_indices:
                if idxs.size > 1:
                    perm_vals[idxs] = centered[idxs[gen.permutation(idxs.size)]]
            perms[:, p_idx] = perm_vals

    proj = m_mat @ perms
    ss_between_null = np.sum(proj * proj, axis=0)
    tol = 100.0 * np.finfo(float).eps * max(ss_tot, 1.0)
    k = int(np.count_nonzero(ss_between_null >= ss_between_obs - tol))
    p_val = float((1 + k) / (1 + n_permutations))
    return float(f_obs), p_val, scheme


def _aggregate_to_grid(
    ux: np.ndarray,
    uy: np.ndarray,
    loc_means: np.ndarray,
    loc_base: Optional[np.ndarray],
    loc_counts: np.ndarray,
    global_sd: float,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, Optional[np.ndarray], np.ndarray, np.ndarray]:
    gx = np.unique(ux)
    gy = np.unique(uy)
    ix = np.searchsorted(gx, ux)
    iy = np.searchsorted(gy, uy)

    resp_sum = np.zeros((gy.size, gx.size), dtype=float)
    cnt_sum = np.zeros((gy.size, gx.size), dtype=int)
    np.add.at(resp_sum, (iy, ix), loc_means * loc_counts)
    np.add.at(cnt_sum, (iy, ix), loc_counts)

    with np.errstate(invalid="ignore", divide="ignore"):
        resp_map = np.where(cnt_sum > 0, resp_sum / cnt_sum, np.nan)

    base_map: Optional[np.ndarray] = None
    if loc_base is not None:
        base_sum = np.zeros((gy.size, gx.size), dtype=float)
        np.add.at(base_sum, (iy, ix), loc_base * loc_counts)
        with np.errstate(invalid="ignore", divide="ignore"):
            base_map = np.where(cnt_sum > 0, base_sum / cnt_sum, np.nan)

    mean_all = float(np.nanmean(resp_map)) if np.any(cnt_sum > 0) else float("nan")
    if global_sd > 0 and np.isfinite(mean_all):
        z_map = (resp_map - mean_all) / global_sd
    else:
        z_map = np.full_like(resp_map, np.nan)
    return gx, gy, resp_map, base_map, z_map, cnt_sum


def _map_rf_grid_core(
    responses: Any,
    x: Any,
    y: Any,
    *,
    coord_unit: str,
    signal_class: str,
    n_permutations: int,
    baseline: Any = None,
    sizes: Any = None,
    groups: Any = None,
    fit_gaussian: bool = True,
    polarity: str = "auto",
    alpha: float = 0.05,
    rng: RNGLike = None,
    func_name: str = "map_rf_grid",
) -> RFMapResult:
    _validate_rf_options(
        coord_unit=coord_unit,
        signal_class=signal_class,
        n_permutations=n_permutations,
        alpha=alpha,
        polarity=polarity,
        func_name=func_name,
    )
    x_arr = _require_finite_1d(x, "x", func_name)
    y_arr = _require_finite_1d(y, "y", func_name)
    n_trials = x_arr.size
    if y_arr.size != n_trials:
        raise ValueError(f"{func_name}: x ({n_trials}) and y ({y_arr.size}) must have equal length.")

    resp = np.asarray(responses, dtype=float)
    if resp.ndim not in (1, 2) or resp.shape[0] != n_trials:
        raise ValueError(f"{func_name}: responses must be 1D ({n_trials},) or 2D ({n_trials}, n_lags); got {resp.shape}.")
    if resp.ndim == 2 and resp.shape[1] == 0:
        raise ValueError(f"{func_name}: 2D responses must have at least 1 lag.")
    if not np.all(np.isfinite(resp)):
        raise ValueError(f"{func_name}: responses contains non-finite values (NaN or Inf).")

    if baseline is not None:
        base = np.asarray(baseline, dtype=float)
        if base.ndim != 1 or base.size != n_trials or not np.all(np.isfinite(base)):
            raise ValueError(f"{func_name}: baseline must be finite 1D of length {n_trials}.")
        work = resp - base[:, None] if resp.ndim == 2 else resp - base
    else:
        base = None
        work = resp

    if sizes is not None:
        sz_arr = _require_finite_1d(sizes, "sizes", func_name)
        if sz_arr.size != n_trials:
            raise ValueError(f"{func_name}: sizes ({sz_arr.size}) must match trial count ({n_trials}).")
        cond_table = np.column_stack([x_arr, y_arr, sz_arr])
    else:
        sz_arr = None
        cond_table = np.column_stack([x_arr, y_arr])

    grp_arr = None
    if groups is not None:
        grp_arr = np.asarray(groups)
        if grp_arr.ndim != 1 or grp_arr.size != n_trials:
            raise ValueError(f"{func_name}: groups must be 1D of length {n_trials}.")

    uniq_conds, inv, loc_counts = np.unique(cond_table, axis=0, return_inverse=True, return_counts=True)
    if uniq_conds.shape[0] < 2:
        raise ValueError(f"{func_name}: at least 2 unique stimulus locations/conditions are required.")

    ux = uniq_conds[:, 0]
    uy = uniq_conds[:, 1]
    usz = uniq_conds[:, 2] if sz_arr is not None else None

    gen, entropy = recorded_rng(rng, func_name)

    st_map: Optional[np.ndarray] = None
    peak_lag_idx: Optional[int] = None
    if work.ndim == 2:
        n_lags = work.shape[1]
        best_f, best_idx = -1.0, 0
        for lag in range(n_lags):
            f_lag, _, _ = _anova_f_and_null(work[:, lag], inv, loc_counts, 0, grp_arr, gen)
            score = f_lag if np.isfinite(f_lag) else 0.0
            if score > best_f:
                best_f, best_idx = score, lag
        peak_lag_idx = best_idx
        scalar = work[:, best_idx]
    else:
        scalar = work

    loc_means = np.bincount(inv, weights=scalar, minlength=uniq_conds.shape[0]) / loc_counts
    loc_base = (
        np.bincount(inv, weights=base, minlength=uniq_conds.shape[0]) / loc_counts
        if base is not None else None
    )

    f_obs, p_val, scheme = _anova_f_and_null(scalar, inv, loc_counts, int(n_permutations), grp_arr, gen)
    significant = bool(np.isfinite(p_val) and p_val < alpha)

    loc_sd = float(np.std(loc_means, ddof=1)) if loc_means.size > 1 else 0.0
    loc_z = (loc_means - float(np.mean(loc_means))) / loc_sd if loc_sd > 0 else np.full_like(loc_means, np.nan)
    snr = float(np.max(np.abs(loc_z))) if np.any(np.isfinite(loc_z)) else float("nan")

    gx, gy, resp_map, base_map, z_map, cnt_grid = _aggregate_to_grid(ux, uy, loc_means, loc_base, loc_counts, loc_sd)

    if work.ndim == 2:
        st_map = np.full((gy.size, gx.size, work.shape[1]), np.nan, dtype=float)
        for lag in range(work.shape[1]):
            lag_means = np.bincount(inv, weights=work[:, lag], minlength=uniq_conds.shape[0]) / loc_counts
            _, _, st_map[:, :, lag], _, _, _ = _aggregate_to_grid(ux, uy, lag_means, None, loc_counts, 0.0)

    if fit_gaussian:
        fit = fit_rf_gaussian_2d(loc_means, ux, uy, weights=loc_counts.astype(float), polarity=polarity)
        xx, yy = np.meshgrid(gx, gy)
        fitted_grid = (
            _eval_gaussian_2d(
                xx, yy, fit["offset"], fit["amplitude"],
                fit["center"][0], fit["center"][1], fit["sigma"][0], fit["sigma"][1], fit["angle_rad"],
            )
            if fit["converged"] else np.full_like(resp_map, np.nan)
        )
    else:
        fit = _unconverged_fit(resp_map.shape)
        fitted_grid = None

    return RFMapResult(
        unique_x=ux,
        unique_y=uy,
        unique_sizes=usz,
        location_means=loc_means,
        location_baseline=loc_base,
        location_z=loc_z,
        location_counts=loc_counts,
        grid_x=gx,
        grid_y=gy,
        response_map=resp_map,
        baseline_map=base_map,
        z_map=z_map,
        counts=cnt_grid,
        spatiotemporal_map=st_map,
        peak_lag_idx=peak_lag_idx,
        center=fit["center"],
        sigma=fit["sigma"],
        angle_rad=fit["angle_rad"],
        amplitude=fit["amplitude"],
        offset=fit["offset"],
        r2=fit["r2"],
        fitted_map=fitted_grid,
        fit_converged=bool(fit["converged"]),
        snr=snr,
        f_statistic=f_obs,
        p_value=p_val,
        significant=significant,
        n_permutations=int(n_permutations),
        alpha=float(alpha),
        scheme=scheme,
        rng=rng,
        surrogate_seed_entropy=entropy,
        coord_unit=coord_unit,
        signal_class=signal_class,
        n_trials=n_trials,
    )


def map_rf_grid(
    responses: np.ndarray,
    x: np.ndarray,
    y: np.ndarray,
    *,
    coord_unit: str,
    signal_class: str,
    n_permutations: int,
    baseline: Optional[np.ndarray] = None,
    sizes: Optional[np.ndarray] = None,
    groups: Optional[np.ndarray] = None,
    fit_gaussian: bool = True,
    polarity: str = "auto",
    alpha: float = 0.05,
    rng: RNGLike = None,
) -> RFMapResult:
    """Estimate a 2D spatial (or spatiotemporal) receptive field from per-trial responses.

    Tests spatial selectivity via one-way ANOVA F-statistic under exact Monte Carlo
    trial-label permutation (Phipson & Smyth 2010) and optionally fits a 2D rotated
    elliptical Gaussian (Jones & Palmer 1987).

    References:
        Jones, J. P., & Palmer, L. A. (1987). J. Neurophysiol. doi:10.1152/jn.1987.58.6.1187
        Phipson, B., & Smyth, G. K. (2010). Stat. Appl. Genet. Mol. Biol. doi:10.2202/1544-6115.1585
    """
    return _map_rf_grid_core(
        responses, x, y,
        coord_unit=coord_unit, signal_class=signal_class, n_permutations=n_permutations,
        baseline=baseline, sizes=sizes, groups=groups, fit_gaussian=fit_gaussian,
        polarity=polarity, alpha=alpha, rng=rng, func_name="map_rf_grid",
    )


def map_rf_spikes(
    spike_times: Union[np.ndarray, Sequence[np.ndarray], SpikeTrainsCSR],
    onsets_s: np.ndarray,
    x: np.ndarray,
    y: np.ndarray,
    *,
    response_window_s: Tuple[float, float],
    baseline_window_s: Optional[Tuple[float, float]],
    coord_unit: str,
    n_permutations: int,
    sizes: Optional[np.ndarray] = None,
    groups: Optional[np.ndarray] = None,
    fit_gaussian: bool = True,
    polarity: str = "auto",
    alpha: float = 0.05,
    rng: RNGLike = None,
) -> Union[RFMapResult, List[RFMapResult]]:
    """Map spatial receptive fields from spike times and stimulus onsets (in seconds).

    Accepts a single 1D spike-time array (returns one ``RFMapResult``) or a sequence of
    per-unit arrays / ``SpikeTrainsCSR`` (returns a list of ``RFMapResult``). Firing rates
    are computed in ``spikes/s`` over ``response_window_s`` and optionally baseline-subtracted
    using ``baseline_window_s``.

    References:
        DeAngelis, G. C., Ohzawa, I., & Freeman, R. D. (1995). Receptive-field dynamics in
        the central visual pathways. Trends Neurosci. doi:10.1016/0166-2236(95)94496-R
    """
    onsets = _require_finite_1d(onsets_s, "onsets_s", "map_rf_spikes")
    rw = _validate_window(response_window_s, "response_window_s", "map_rf_spikes")
    bw = _validate_window(baseline_window_s, "baseline_window_s", "map_rf_spikes") if baseline_window_s is not None else None

    single_unit = isinstance(spike_times, np.ndarray) and spike_times.dtype != object and spike_times.ndim == 1
    if isinstance(spike_times, SpikeTrainsCSR):
        csr = spike_times
    elif single_unit:
        csr = SpikeTrainsCSR.from_trains([np.asarray(spike_times, dtype=float)])
    else:
        csr = SpikeTrainsCSR.from_trains([np.asarray(u, dtype=float).ravel() for u in spike_times])

    resp_hz = csr.window_counts(onsets, rw[0], rw[1]).astype(float) / (rw[1] - rw[0])
    base_hz = (
        csr.window_counts(onsets, bw[0], bw[1]).astype(float) / (bw[1] - bw[0])
        if bw is not None else None
    )

    _, entropy = recorded_rng(rng, "map_rf_spikes")
    if single_unit:
        return _map_rf_grid_core(
            resp_hz[0], x, y,
            coord_unit=coord_unit, signal_class="spikes", n_permutations=n_permutations,
            baseline=None if base_hz is None else base_hz[0],
            sizes=sizes, groups=groups, fit_gaussian=fit_gaussian, polarity=polarity,
            alpha=alpha, rng=rng, func_name="map_rf_spikes",
        )

    child_rngs: List[Any]
    if entropy is not None:
        ss = np.random.SeedSequence(entropy)
        child_rngs = [np.random.default_rng(c) for c in ss.spawn(csr.n_units)]
    else:
        child_rngs = [rng for _ in range(csr.n_units)]

    return [
        _map_rf_grid_core(
            resp_hz[u], x, y,
            coord_unit=coord_unit, signal_class="spikes", n_permutations=n_permutations,
            baseline=None if base_hz is None else base_hz[u],
            sizes=sizes, groups=groups, fit_gaussian=fit_gaussian, polarity=polarity,
            alpha=alpha, rng=child_rngs[u], func_name="map_rf_spikes",
        )
        for u in range(csr.n_units)
    ]


def _summarize_epoch(epoch_slice: np.ndarray, summary: str) -> np.ndarray:
    if summary == "mean":
        return np.mean(epoch_slice, axis=-1)
    if summary == "rms":
        return np.sqrt(np.mean(epoch_slice * epoch_slice, axis=-1))
    if summary == "abs_mean":
        return np.mean(np.abs(epoch_slice), axis=-1)
    return np.mean(epoch_slice * epoch_slice, axis=-1)


def _extract_trial_summaries(
    arr: np.ndarray,
    fs: float,
    onsets: np.ndarray,
    win: Tuple[float, float],
    summary: str,
) -> np.ndarray:
    n_samples = arr.shape[-1]
    start_off = int(np.floor(win[0] * fs))
    end_off = int(np.ceil(win[1] * fs))
    win_len = max(end_off - start_off, 1)
    onset_idx = np.rint(onsets * fs).astype(np.int64)
    starts = onset_idx + start_off
    stops = starts + win_len
    if np.any(starts < 0) or np.any(stops > n_samples):
        raise ValueError(
            f"map_rf_continuous: window {win} around onsets_s exceeds signal bounds [0, {n_samples / fs:.4g}] s."
        )
    idx_grid = starts[:, None] + np.arange(win_len, dtype=np.int64)[None, :]
    epochs = arr[:, idx_grid]  # (n_ch, n_trials, win_len)
    return _summarize_epoch(epochs, summary)


def map_rf_continuous(
    signal: np.ndarray,
    fs: float,
    onsets_s: np.ndarray,
    x: np.ndarray,
    y: np.ndarray,
    *,
    response_window_s: Tuple[float, float],
    baseline_window_s: Optional[Tuple[float, float]],
    coord_unit: str,
    signal_class: str,
    n_permutations: int,
    summary: str = "mean",
    sizes: Optional[np.ndarray] = None,
    groups: Optional[np.ndarray] = None,
    fit_gaussian: bool = True,
    polarity: str = "auto",
    alpha: float = 0.05,
    rng: RNGLike = None,
    grand_average: bool = False,
) -> Union[RFMapResult, List[RFMapResult]]:
    """Map spatial receptive fields from continuous LFP or MUAe time series.

    Accepts 1D ``(n_times,)`` (returns one ``RFMapResult``) or 2D ``(n_channels, n_times)``
    (returns one ``RFMapResult`` per channel, or one grand-average ``RFMapResult`` when
    ``grand_average=True``).

    References:
        Jones, J. P., & Palmer, L. A. (1987). J. Neurophysiol. doi:10.1152/jn.1987.58.6.1187
    """
    fs = require_positive_fs(fs, "map_rf_continuous")
    if summary not in _VALID_SUMMARIES:
        raise ValueError(f"map_rf_continuous: summary must be one of {_VALID_SUMMARIES}; got {summary!r}.")
    onsets = _require_finite_1d(onsets_s, "onsets_s", "map_rf_continuous")
    rw = _validate_window(response_window_s, "response_window_s", "map_rf_continuous")
    bw = _validate_window(baseline_window_s, "baseline_window_s", "map_rf_continuous") if baseline_window_s is not None else None

    raw = np.asarray(signal, dtype=float)
    if raw.ndim not in (1, 2) or raw.size == 0:
        raise ValueError(f"map_rf_continuous: signal must be non-empty 1D or 2D; got {raw.shape}.")
    if not np.all(np.isfinite(raw)):
        raise ValueError("map_rf_continuous: signal contains non-finite values (NaN or Inf).")

    is_1d = raw.ndim == 1
    arr = raw[None, :] if is_1d else raw
    resp_mat = _extract_trial_summaries(arr, fs, onsets, rw, summary)
    base_mat = _extract_trial_summaries(arr, fs, onsets, bw, summary) if bw is not None else None

    if is_1d or grand_average:
        r_vec = np.mean(resp_mat, axis=0)
        b_vec = None if base_mat is None else np.mean(base_mat, axis=0)
        return _map_rf_grid_core(
            r_vec, x, y,
            coord_unit=coord_unit, signal_class=signal_class, n_permutations=n_permutations,
            baseline=b_vec, sizes=sizes, groups=groups, fit_gaussian=fit_gaussian,
            polarity=polarity, alpha=alpha, rng=rng, func_name="map_rf_continuous",
        )

    _, entropy = recorded_rng(rng, "map_rf_continuous")
    n_ch = arr.shape[0]
    if entropy is not None:
        ss = np.random.SeedSequence(entropy)
        child_rngs = [np.random.default_rng(c) for c in ss.spawn(n_ch)]
    else:
        child_rngs = [rng for _ in range(n_ch)]

    return [
        _map_rf_grid_core(
            resp_mat[c], x, y,
            coord_unit=coord_unit, signal_class=signal_class, n_permutations=n_permutations,
            baseline=None if base_mat is None else base_mat[c],
            sizes=sizes, groups=groups, fit_gaussian=fit_gaussian, polarity=polarity,
            alpha=alpha, rng=child_rngs[c], func_name="map_rf_continuous",
        )
        for c in range(n_ch)
    ]


def _rf_cov_matrix(sigma: Tuple[float, float], angle_rad: float) -> np.ndarray:
    sx, sy = float(sigma[0]), float(sigma[1])
    ct, st = np.cos(angle_rad), np.sin(angle_rad)
    rot = np.array([[ct, -st], [st, ct]], dtype=float)
    return rot @ np.diag([sx * sx, sy * sy]) @ rot.T


def _extract_rf_geom(rf: Union[RFMapResult, Mapping[str, Any]], label: str) -> Tuple[np.ndarray, Tuple[float, float], float, Optional[str]]:
    center = rf["center"] if isinstance(rf, Mapping) else rf.center
    sigma = rf["sigma"] if isinstance(rf, Mapping) else rf.sigma
    angle = rf["angle_rad"] if isinstance(rf, Mapping) else rf.angle_rad
    unit = rf.get("coord_unit") if isinstance(rf, Mapping) else rf.coord_unit
    c_arr = np.asarray(center, dtype=float)
    s_tup = (float(sigma[0]), float(sigma[1]))
    ang = float(angle)
    if c_arr.shape != (2,) or not np.all(np.isfinite(c_arr)) or not all(np.isfinite(v) and v > 0 for v in s_tup) or not np.isfinite(ang):
        raise ValueError(f"rf_overlap: {label} does not carry a valid converged 2D Gaussian fit.")
    return c_arr, s_tup, ang, unit


def rf_overlap(
    rf_a: Union[RFMapResult, Mapping[str, Any]],
    rf_b: Union[RFMapResult, Mapping[str, Any], Tuple[float, float], np.ndarray],
    *,
    metric: str = "bhattacharyya",
    n_sigma: float = 2.0,
) -> Dict[str, Any]:
    """Compute analytical overlap or normalized distance between two RFs or an RF and a point.

    Supports ``metric='bhattacharyya'`` (exact Bhattacharyya coefficient in ``(0, 1]`` for
    two 2D Gaussians), ``'mahalanobis'``, and ``'euclidean'``. When ``rf_b`` is a 2-element
    coordinate ``(x, y)``, evaluates point-to-RF Mahalanobis and Euclidean distance and
    ``within_n_sigma``.

    References:
        Bhattacharyya, A. (1943). Bull. Calcutta Math. Soc. 35, 99-109.
        Mahalanobis, P. C. (1936). Proc. Natl. Inst. Sci. India 2, 49-55.
    """
    if metric not in _VALID_METRICS:
        raise ValueError(f"rf_overlap: metric must be one of {_VALID_METRICS}; got {metric!r}.")
    if not np.isfinite(n_sigma) or float(n_sigma) <= 0.0:
        raise ValueError(f"rf_overlap: n_sigma must be finite and positive; got {n_sigma!r}.")

    mu_a, sig_a, ang_a, unit_a = _extract_rf_geom(rf_a, "rf_a")
    cov_a = _rf_cov_matrix(sig_a, ang_a)

    is_point = not isinstance(rf_b, (RFMapResult, Mapping))
    if is_point:
        pt = np.asarray(rf_b, dtype=float)
        if pt.shape != (2,) or not np.all(np.isfinite(pt)):
            raise ValueError(f"rf_overlap: point target rf_b must be a finite 2-element coordinate; got {rf_b!r}.")
        diff = pt - mu_a
        euclid = float(np.linalg.norm(diff))
        mahal = float(np.sqrt(diff @ np.linalg.solve(cov_a, diff)))
        bc = float(np.exp(-0.5 * mahal * mahal))
        return {
            "target_kind": "point",
            "metric": metric,
            "overlap": bc,
            "bhattacharyya_coefficient": bc,
            "mahalanobis_distance": mahal,
            "euclidean_distance": euclid,
            "within_n_sigma": bool(mahal <= float(n_sigma)),
            "n_sigma": float(n_sigma),
            "coord_unit": unit_a,
        }

    mu_b, sig_b, ang_b, unit_b = _extract_rf_geom(rf_b, "rf_b")
    if unit_a is not None and unit_b is not None and unit_a != unit_b:
        raise ValueError(f"rf_overlap: coord_unit mismatch ({unit_a!r} vs {unit_b!r}).")
    cov_b = _rf_cov_matrix(sig_b, ang_b)
    cov_avg = 0.5 * (cov_a + cov_b)
    diff = mu_a - mu_b
    euclid = float(np.linalg.norm(diff))
    quad = float(diff @ np.linalg.solve(cov_avg, diff))
    mahal = float(np.sqrt(quad))
    _, logdet_avg = np.linalg.slogdet(cov_avg)
    _, logdet_a = np.linalg.slogdet(cov_a)
    _, logdet_b = np.linalg.slogdet(cov_b)
    db = 0.125 * quad + 0.5 * (logdet_avg - 0.5 * (logdet_a + logdet_b))
    bc = float(np.exp(-max(db, 0.0)))

    val = bc if metric == "bhattacharyya" else (mahal if metric == "mahalanobis" else euclid)
    return {
        "target_kind": "rf",
        "metric": metric,
        "overlap": val,
        "bhattacharyya_coefficient": bc,
        "mahalanobis_distance": mahal,
        "euclidean_distance": euclid,
        "within_n_sigma": bool(mahal <= float(n_sigma)),
        "n_sigma": float(n_sigma),
        "coord_unit": unit_a or unit_b,
    }
