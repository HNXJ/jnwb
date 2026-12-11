"""Dataset-agnostic spatial and spatiotemporal receptive field (RF) mapping."""
from __future__ import annotations

import warnings
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

import numpy as np
from scipy import optimize

from ._bins import refuse_infinite
from ._dictlike import DictAccessMixin
from ._rng import DEFAULT_SEED, RNGLike, recorded_rng
from ._spread import is_constant, percentile_interval, r_squared
from ._units import SIGNAL_CLASSES, require_positive_fs
from .continuous import epoch_continuous
from .permutation import _count_at_least_as_extreme, _p_from_count
from .spiking import SpikeTrainsCSR
from .statistics._analysis import fdr_correct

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
_VALID_FDR = ("bh", "by", None)
_VALID_BOUNDARY_POLICIES = ("error", "drop")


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
    location_sem: Optional[np.ndarray] = None
    location_sd: Optional[np.ndarray] = None
    sem_map: Optional[np.ndarray] = None
    lag_f_statistics: Optional[np.ndarray] = None
    lag_eta2: Optional[np.ndarray] = None
    lag_p_values: Optional[np.ndarray] = None
    q_value: Optional[float] = None
    fdr_correction: Optional[str] = None
    center_se: Tuple[float, float] = (float("nan"), float("nan"))
    sigma_se: Tuple[float, float] = (float("nan"), float("nan"))
    angle_se: float = float("nan")
    amplitude_se: float = float("nan")
    offset_se: float = float("nan")
    param_cov: Optional[np.ndarray] = None
    fit_dof: int = 0
    bound_status: Tuple[str, ...] = ()
    center_ci: Optional[Tuple[Tuple[float, float], Tuple[float, float]]] = None
    sigma_ci: Optional[Tuple[Tuple[float, float], Tuple[float, float]]] = None
    angle_ci: Optional[Tuple[float, float]] = None
    amplitude_ci: Optional[Tuple[float, float]] = None
    unit_id: Optional[Any] = None
    response_unit: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert result container to dictionary for serialization."""
        return {name: getattr(self, name) for name in self.__dataclass_fields__}


def _require_finite_1d(values: Any, name: str, func_name: str) -> np.ndarray:
    arr = np.asarray(values, dtype=float)
    if arr.ndim != 1:
        raise ValueError(f"{func_name}: {name} must be 1D, got shape {arr.shape}.")
    if arr.size == 0:
        raise ValueError(f"{func_name}: {name} must be non-empty.")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{func_name}: {name} contains non-finite values (NaN or Inf).")
    return arr


def _validate_window(win: Any, name: str, func_name: str) -> Tuple[float, float]:
    if isinstance(win, (str, bytes)) or not isinstance(win, (tuple, list, np.ndarray)):
        raise ValueError(f"{func_name}: {name} must be a (start_s, end_s) pair; got {win!r}.")
    if len(win) != 2:
        raise ValueError(f"{func_name}: {name} must be a (start_s, end_s) pair.")
    if isinstance(win[0], (bool, np.bool_)) or isinstance(win[1], (bool, np.bool_)):
        raise ValueError(f"{func_name}: {name} bounds must be real numbers, not bool; got {win!r}.")
    a, b = float(win[0]), float(win[1])
    if not (np.isfinite(a) and np.isfinite(b)) or a >= b:
        raise ValueError(f"{func_name}: {name} must satisfy finite start_s < end_s; got {win!r}.")
    return a, b


def _check_windows_non_overlapping(
    rw: Tuple[float, float],
    bw: Optional[Tuple[float, float]],
    func_name: str,
) -> None:
    if bw is not None and max(rw[0], bw[0]) < min(rw[1], bw[1]):
        raise ValueError(
            f"{func_name}: response_window_s {rw} and baseline_window_s {bw} must not overlap."
        )


def _validate_rf_options(
    *,
    coord_unit: str,
    signal_class: str,
    n_permutations: int,
    alpha: float,
    polarity: str,
    n_bootstrap: int = 0,
    coord_tol: Optional[float] = None,
    fdr_correction: Optional[str] = None,
    func_name: str,
) -> None:
    if not isinstance(coord_unit, str) or not coord_unit.strip():
        raise ValueError(f"{func_name}: coord_unit must be a non-empty string; got {coord_unit!r}.")
    if signal_class not in SIGNAL_CLASSES:
        allowed = " or ".join(repr(c) for c in SIGNAL_CLASSES)
        raise ValueError(f"{func_name}: signal_class must be {allowed}; got {signal_class!r}.")
    if (
        isinstance(n_permutations, (bool, np.bool_))
        or not isinstance(n_permutations, (int, np.integer))
        or n_permutations < 0
    ):
        raise ValueError(
            f"{func_name}: n_permutations must be a non-negative integer; got {n_permutations!r}."
        )
    if (
        isinstance(n_bootstrap, (bool, np.bool_))
        or not isinstance(n_bootstrap, (int, np.integer))
        or n_bootstrap < 0
    ):
        raise ValueError(
            f"{func_name}: n_bootstrap must be a non-negative integer; got {n_bootstrap!r}."
        )
    if coord_tol is not None:
        if isinstance(coord_tol, (bool, np.bool_)) or not np.isfinite(coord_tol) or float(coord_tol) < 0.0:
            raise ValueError(f"{func_name}: coord_tol must be finite and >= 0; got {coord_tol!r}.")
    if fdr_correction not in _VALID_FDR:
        raise ValueError(
            f"{func_name}: fdr_correction must be one of {_VALID_FDR}; got {fdr_correction!r}."
        )
    if isinstance(alpha, (bool, np.bool_)) or not np.isfinite(alpha) or not (0.0 < float(alpha) < 1.0):
        raise ValueError(f"{func_name}: alpha must lie in (0, 1); got {alpha!r}.")
    if polarity not in _VALID_POLARITIES:
        raise ValueError(f"{func_name}: polarity must be one of {_VALID_POLARITIES}; got {polarity!r}.")


def _snap_coords(vals: np.ndarray, tol: Optional[float]) -> np.ndarray:
    """Cluster 1D coordinates within ``tol`` to cluster centroids."""
    if tol is None or tol <= 0.0 or vals.size < 2:
        return vals
    order = np.argsort(vals, kind="mergesort")
    sorted_v = vals[order]
    out = np.empty_like(vals)
    start = 0
    for i in range(1, sorted_v.size + 1):
        if i == sorted_v.size or (sorted_v[i] - sorted_v[start]) > tol:
            out[order[start:i]] = float(np.mean(sorted_v[start:i]))
            start = i
    return out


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


def _canonicalize_ellipse(
    sigma_x: float,
    sigma_y: float,
    theta: float,
) -> Tuple[float, float, float, bool]:
    sx, sy = float(abs(sigma_x)), float(abs(sigma_y))
    ang = float(theta)
    swapped = sy > sx
    if swapped:
        sx, sy = sy, sx
        ang += 0.5 * np.pi
    ang = float(np.mod(ang, np.pi))
    return sx, sy, ang, swapped


def _prepare_fit_inputs(
    rf_map: np.ndarray,
    grid_x: np.ndarray,
    grid_y: np.ndarray,
    weights: Optional[np.ndarray],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, bool]:
    arr = np.asarray(rf_map, dtype=float)
    gx = np.asarray(grid_x, dtype=float)
    gy = np.asarray(grid_y, dtype=float)
    refuse_infinite(arr, "fit_rf_gaussian_2d", "rf_map")
    if not np.all(np.isfinite(gx)) or not np.all(np.isfinite(gy)):
        raise ValueError("fit_rf_gaussian_2d: grid_x and grid_y must be finite.")
    is_2d = arr.ndim == 2
    if is_2d:
        if gx.ndim != 1 or gy.ndim != 1 or arr.shape != (gy.size, gx.size):
            raise ValueError(
                f"fit_rf_gaussian_2d: 2D rf_map shape {arr.shape} must match "
                f"(len(grid_y), len(grid_x)) = {(gy.size, gx.size)}."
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


def _unconverged_fit(fitted_shape: Tuple[int, ...], dof: int = 0) -> Dict[str, Any]:
    nan = float("nan")
    return {
        "center": (nan, nan),
        "sigma": (nan, nan),
        "angle_rad": nan,
        "amplitude": nan,
        "offset": nan,
        "r2": nan,
        "fitted_map": np.full(fitted_shape, nan, dtype=float),
        "converged": False,
        "center_se": (nan, nan),
        "sigma_se": (nan, nan),
        "angle_se": nan,
        "amplitude_se": nan,
        "offset_se": nan,
        "param_cov": np.full((7, 7), nan, dtype=float),
        "fit_dof": int(dof),
        "bound_status": (),
    }


def _robust_step(coords: np.ndarray, span: float) -> float:
    uniq = np.unique(coords)
    if uniq.size >= 2:
        diffs = np.diff(uniq)
        pos = diffs[diffs > 1e-6 * max(span, 1.0)]
        if pos.size:
            return float(np.median(pos))
    return max(span * 0.1, 1e-3)


def _moment_starts(
    x: np.ndarray,
    y: np.ndarray,
    z: np.ndarray,
    w: np.ndarray,
    polarity: str,
    step_x: float,
    step_y: float,
    span_x: float,
    span_y: float,
) -> List[np.ndarray]:
    z_med = float(np.median(z))
    pos_peak = float(np.max(z) - z_med)
    neg_peak = float(z_med - np.min(z))
    if polarity == "negative":
        signs = (-1.0,)
    elif polarity == "positive":
        signs = (1.0,)
    elif polarity == "auto":
        signs = (-1.0, 1.0) if neg_peak >= pos_peak else (1.0, -1.0)
    else:
        raise ValueError(f"polarity must be 'positive', 'negative', or 'auto'; got {polarity!r}")

    starts: List[np.ndarray] = []
    for sgn in signs:
        idx_pk = int(np.argmin(z) if sgn < 0 else np.argmax(z))
        amp0 = float(z[idx_pk] - z_med)
        if amp0 == 0.0 or (sgn > 0 and amp0 < 0) or (sgn < 0 and amp0 > 0):
            amp0 = sgn * max(float(np.ptp(z)) * 0.5, 1e-6)
        wm = w * np.maximum(sgn * (z - z_med), 0.0)
        wsum = float(np.sum(wm))
        if wsum > 0.0:
            x0_m = float(np.sum(wm * x) / wsum)
            y0_m = float(np.sum(wm * y) / wsum)
            dx, dy = x - x0_m, y - y0_m
            cxx = float(np.sum(wm * dx * dx) / wsum)
            cyy = float(np.sum(wm * dy * dy) / wsum)
            cxy = float(np.sum(wm * dx * dy) / wsum)
            eigvals, eigvecs = np.linalg.eigh(np.array([[cxx, cxy], [cxy, cyy]]))
            sx_m = max(float(np.sqrt(max(eigvals[1], 0.0))), step_x, 0.15 * span_x)
            sy_m = max(float(np.sqrt(max(eigvals[0], 0.0))), step_y, 0.12 * span_y)
            if abs(sx_m - sy_m) < 0.05 * max(sx_m, sy_m):
                sx_m, sy_m = 1.25 * sx_m, 0.8 * sx_m
            th_m = float(np.arctan2(eigvecs[1, 1], eigvecs[0, 1]))
            starts.append(np.array([z_med, amp0, x0_m, y0_m, sx_m, sy_m, th_m], dtype=float))
        sx0 = max(1.25 * step_x, 0.25 * span_x)
        sy0 = max(0.8 * step_y, 0.16 * span_y)
        for th0 in (0.0, 0.25 * np.pi, 0.5 * np.pi, 0.75 * np.pi):
            starts.append(
                np.array([z_med, amp0, float(x[idx_pk]), float(y[idx_pk]), sx0, sy0, th0], dtype=float)
            )
    return starts


def _fit_cov_and_bounds(
    res: optimize.OptimizeResult,
    ss_res: float,
    dof: int,
    swapped: bool,
    lb: np.ndarray,
    ub: np.ndarray,
) -> Tuple[np.ndarray, Tuple[str, ...]]:
    cov = np.full((7, 7), float("nan"), dtype=float)
    if dof > 0 and res.jac is not None:
        _, s_vals, vt = np.linalg.svd(res.jac, full_matrices=False)
        if s_vals.size > 0 and s_vals[0] > 0.0:
            keep = s_vals > 1e-12 * s_vals[0]
            if np.any(keep):
                vt_k = vt[keep]
                s_k = s_vals[keep]
                cov = (vt_k.T / (s_k * s_k)) @ vt_k * (ss_res / float(dof))
                if swapped:
                    perm = [0, 1, 2, 3, 5, 4, 6]
                    cov = cov[np.ix_(perm, perm)]
    names = ("offset", "amplitude", "x0", "y0", "sigma_x", "sigma_y", "angle_rad")
    bound_hits: List[str] = []
    for i, nm in enumerate(names):
        if np.isfinite(lb[i]) and abs(float(res.x[i]) - float(lb[i])) <= 1e-6 * max(1.0, abs(float(ub[i] - lb[i]))):
            bound_hits.append(f"{nm}:lower")
        elif np.isfinite(ub[i]) and abs(float(res.x[i]) - float(ub[i])) <= 1e-6 * max(1.0, abs(float(ub[i] - lb[i]))):
            bound_hits.append(f"{nm}:upper")
    return cov, tuple(bound_hits)


def fit_rf_gaussian_2d(
    rf_map: np.ndarray,
    grid_x: np.ndarray,
    grid_y: np.ndarray,
    *,
    weights: Optional[np.ndarray] = None,
    polarity: str = "auto",
) -> Dict[str, Any]:
    """Fit a 2D rotated elliptical Gaussian receptive field with Gauss-Newton uncertainty.

    Model: ``g(x, y) = offset + amplitude * exp(-0.5 * ((x'/sigma_x)^2 + (y'/sigma_y)^2))``,
    where ``(x', y')`` is rotated by ``angle_rad`` around ``center = (x0, y0)``,
    canonicalized with ``sigma_x >= sigma_y`` and ``angle_rad`` in ``[0, pi)``.

    Raises:
        ValueError: If ``polarity`` is invalid, shapes mismatch, or inputs contain Inf.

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
    if int(np.count_nonzero(mask)) < 7:
        return _unconverged_fit(out_shape)

    x, y, z, w = x_all[mask], y_all[mask], z_all[mask], w_all[mask]
    uniq_xy = np.unique(np.column_stack([x, y]), axis=0)
    if uniq_xy.shape[0] < 7:
        return _unconverged_fit(out_shape)
    centered_xy = uniq_xy - np.mean(uniq_xy, axis=0)
    if int(np.linalg.matrix_rank(centered_xy)) < 2:
        return _unconverged_fit(out_shape)
    if is_constant(z):
        return _unconverged_fit(out_shape, dof=int(x.size - 7))

    sqrt_w = np.sqrt(w)
    x_min, x_max = float(np.min(x)), float(np.max(x))
    y_min, y_max = float(np.min(y)), float(np.max(y))
    span_x, span_y = max(x_max - x_min, 1e-6), max(y_max - y_min, 1e-6)
    step_x, step_y = _robust_step(x, span_x), _robust_step(y, span_y)

    z_med = float(np.median(z))
    z_scale = float(np.ptp(z))
    z_norm = (z - z_med) / z_scale

    off_lo, off_hi = float(np.min(z_norm) - 1.0), float(np.max(z_norm) + 1.0)
    amp_lo, amp_hi = (-3.0, 0.0) if polarity == "negative" else (
        (0.0, 3.0) if polarity == "positive" else (-3.0, 3.0)
    )
    sig_lo_x, sig_hi_x = max(0.25 * step_x, 1e-6), 2.5 * span_x
    sig_lo_y, sig_hi_y = max(0.25 * step_y, 1e-6), 2.5 * span_y
    lb = np.array([off_lo, amp_lo, x_min - 0.1 * span_x, y_min - 0.1 * span_y, sig_lo_x, sig_lo_y, -np.inf])
    ub = np.array([off_hi, amp_hi, x_max + 0.1 * span_x, y_max + 0.1 * span_y, sig_hi_x, sig_hi_y, np.inf])

    def _resid(p: np.ndarray) -> np.ndarray:
        return sqrt_w * (_eval_gaussian_2d(x, y, *p) - z_norm)

    def _jac(p: np.ndarray) -> np.ndarray:
        _, amp, x0, y0, sx, sy, th = p
        dx, dy = x - x0, y - y0
        ct, st = np.cos(th), np.sin(th)
        xr, yr = dx * ct + dy * st, -dx * st + dy * ct
        u, v = xr / sx, yr / sy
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

    starts = _moment_starts(x, y, z_norm, w, polarity, step_x, step_y, span_x, span_y)
    best_res: Optional[optimize.OptimizeResult] = None
    finite_bounds = np.isfinite(lb) & np.isfinite(ub)
    eps_clip = np.where(finite_bounds, 1e-9 * np.maximum(ub - lb, 1e-12), 0.0)
    for p0 in starts:
        p0_c = np.where(finite_bounds, np.clip(p0, lb + eps_clip, ub - eps_clip), p0)
        cand = optimize.least_squares(_resid, p0_c, jac=_jac, bounds=(lb, ub), method="trf", max_nfev=400)
        if best_res is None or (cand.success and not best_res.success) or (
            cand.success == best_res.success and cand.cost < best_res.cost
        ):
            best_res = cand

    dof = int(x.size - 7)
    if best_res is None or not best_res.success:
        return _unconverged_fit(out_shape, dof=dof)

    off_n, amp_n, x0, y0, sx, sy, th = [float(val) for val in best_res.x]
    sx, sy, th, swapped = _canonicalize_ellipse(sx, sy, th)
    z_hat_n = _eval_gaussian_2d(x, y, off_n, amp_n, x0, y0, sx, sy, th)
    ss_res_n = float(np.sum(w * (z_norm - z_hat_n) ** 2))
    cov_n, bound_hits = _fit_cov_and_bounds(best_res, ss_res_n, dof, swapped, lb, ub)
    scale_vec = np.array([z_scale, z_scale, 1.0, 1.0, 1.0, 1.0, 1.0], dtype=float)
    cov = (scale_vec[:, None] * cov_n) * scale_vec[None, :]

    off = z_med + z_scale * off_n
    amp = z_scale * amp_n
    z_hat = _eval_gaussian_2d(x, y, off, amp, x0, y0, sx, sy, th)
    z_bar = float(np.sum(w * z) / np.sum(w))
    ss_tot = float(np.sum(w * (z - z_bar) ** 2))
    ss_res = float(np.sum(w * (z - z_hat) ** 2))
    r2 = r_squared(ss_res, ss_tot)
    se = np.sqrt(np.maximum(np.diag(cov), 0.0))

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
        "converged": True,
        "center_se": (float(se[2]), float(se[3])),
        "sigma_se": (float(se[4]), float(se[5])),
        "angle_se": float(se[6]),
        "amplitude_se": float(se[1]),
        "offset_se": float(se[0]),
        "param_cov": cov,
        "fit_dof": dof,
        "bound_status": bound_hits,
    }


def _build_strata_indices(strata: Optional[np.ndarray]) -> Optional[List[np.ndarray]]:
    if strata is None:
        return None
    if strata.dtype == object and any(v is None for v in strata):
        raise ValueError("groups/strata must not contain None.")
    if np.issubdtype(strata.dtype, np.floating) and not np.all(np.isfinite(strata)):
        raise ValueError("groups/strata must not contain NaN or Inf.")
    _, grp_inv = np.unique(strata, return_inverse=True)
    grp_inv = np.asarray(grp_inv, dtype=np.intp).ravel()
    grp_indices = [np.flatnonzero(grp_inv == g) for g in range(int(grp_inv.max()) + 1)]
    if all(idx.size <= 1 for idx in grp_indices):
        warnings.warn(
            "Every permutation stratum has size <= 1; permutations reduce to identity (p=1.0).",
            UserWarning,
            stacklevel=3,
        )
    return grp_indices


def _anova_max_t_permutation(
    work_2d: np.ndarray,
    inv: np.ndarray,
    counts: np.ndarray,
    n_permutations: int,
    strata: Optional[np.ndarray],
    gen: np.random.Generator,
) -> Tuple[np.ndarray, np.ndarray, Optional[np.ndarray], float, str]:
    """Scale-invariant bounded-memory ANOVA + max-T permutation across lags."""
    n_trials, n_lags = work_2d.shape
    n_cond = counts.size
    nan_lags = np.full(n_lags, float("nan"), dtype=float)
    if n_trials <= n_cond or n_cond < 2:
        return nan_lags, nan_lags.copy(), (nan_lags.copy() if n_permutations > 0 else None), float("nan"), "none"

    df_between = float(n_cond - 1)
    df_within = float(n_trials - n_cond)
    m_mat = np.zeros((n_cond, n_trials), dtype=float)
    m_mat[inv, np.arange(n_trials)] = 1.0 / np.sqrt(counts[inv])

    normed = np.zeros_like(work_2d, dtype=float)
    f_obs = np.full(n_lags, float("nan"), dtype=float)
    eta2_obs = np.full(n_lags, float("nan"), dtype=float)
    active = np.zeros(n_lags, dtype=bool)

    for lag in range(n_lags):
        col = work_2d[:, lag]
        if is_constant(col):
            f_obs[lag] = 0.0
            eta2_obs[lag] = 0.0
            continue
        c = col - float(np.mean(col))
        ss_tot = float(np.dot(c, c))
        if ss_tot <= 0.0:
            f_obs[lag] = 0.0
            eta2_obs[lag] = 0.0
            continue
        normed[:, lag] = c / np.sqrt(ss_tot)
        active[lag] = True
        proj = m_mat @ normed[:, lag]
        eta2 = min(max(float(np.dot(proj, proj)), 0.0), 1.0)
        eta2_obs[lag] = eta2
        rem = max(1.0 - eta2, 0.0)
        f_obs[lag] = float("inf") if rem <= 1e-15 else (eta2 / df_between) / (rem / df_within)

    if not np.any(active):
        scheme = (
            ("within_group_label_permutation" if strata is not None else "trial_label_permutation")
            if n_permutations > 0 else "none"
        )
        p_const = np.ones(n_lags, dtype=float) if n_permutations > 0 else None
        return f_obs, eta2_obs, p_const, (1.0 if n_permutations > 0 else float("nan")), scheme

    if n_permutations == 0:
        return f_obs, eta2_obs, None, float("nan"), "none"

    grp_indices = _build_strata_indices(strata)
    scheme = "within_group_label_permutation" if grp_indices is not None else "trial_label_permutation"
    max_t_null = np.empty(n_permutations, dtype=float)
    batch_size = min(256, n_permutations)

    for start in range(0, n_permutations, batch_size):
        b_len = min(batch_size, n_permutations - start)
        perm_idx = np.empty((n_trials, b_len), dtype=np.intp)
        if grp_indices is None:
            for b in range(b_len):
                perm_idx[:, b] = gen.permutation(n_trials)
        else:
            for b in range(b_len):
                p_col = np.arange(n_trials, dtype=np.intp)
                for idxs in grp_indices:
                    if idxs.size > 1:
                        p_col[idxs] = idxs[gen.permutation(idxs.size)]
                perm_idx[:, b] = p_col

        # Compute eta2 across all active lags in one chunked matmul per lag
        batch_max = np.zeros(b_len, dtype=float)
        for lag in np.flatnonzero(active):
            proj = m_mat @ normed[perm_idx, lag]
            eta2_b = np.sum(proj * proj, axis=0)
            np.maximum(batch_max, eta2_b, out=batch_max)
        max_t_null[start:start + b_len] = batch_max

    tol = 100.0 * np.finfo(float).eps
    lag_p = np.array(
        [
            _p_from_count(
                _count_at_least_as_extreme(max_t_null, float(eta2_obs[lag]), "greater", atol=tol),
                n_permutations,
                "greater",
            )
            for lag in range(n_lags)
        ],
        dtype=float,
    )
    max_obs = float(np.nanmax(eta2_obs))
    p_omni = _p_from_count(
        _count_at_least_as_extreme(max_t_null, max_obs, "greater", atol=tol),
        n_permutations,
        "greater",
    )
    return f_obs, eta2_obs, lag_p, p_omni, scheme


def _aggregate_to_grid(
    ux: np.ndarray,
    uy: np.ndarray,
    loc_means: np.ndarray,
    loc_base: Optional[np.ndarray],
    loc_counts: np.ndarray,
    loc_sem: Optional[np.ndarray],
    global_sd: float,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, Optional[np.ndarray], np.ndarray, np.ndarray, np.ndarray]:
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

    sem_map = np.full((gy.size, gx.size), np.nan, dtype=float)
    if loc_sem is not None:
        sem_map[iy, ix] = loc_sem

    mean_all = float(np.nanmean(resp_map)) if np.any(cnt_sum > 0) else float("nan")
    if global_sd > 0 and np.isfinite(mean_all):
        z_map = (resp_map - mean_all) / global_sd
    else:
        z_map = np.full_like(resp_map, np.nan)
    return gx, gy, resp_map, base_map, sem_map, z_map, cnt_sum


def _group_stats(values: np.ndarray, inv: np.ndarray, counts: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    inv = np.asarray(inv, dtype=np.intp).ravel()
    n_cond = counts.size
    means = np.bincount(inv, weights=values, minlength=n_cond) / counts
    sd = np.full(n_cond, float("nan"), dtype=float)
    sem = np.full(n_cond, float("nan"), dtype=float)
    for c in range(n_cond):
        if counts[c] > 1:
            s = float(np.std(values[inv == c], ddof=1))
            sd[c] = s
            sem[c] = s / np.sqrt(float(counts[c]))
    return means, sd, sem


def _bootstrap_fit_ci(
    scalar: np.ndarray,
    spatial_inv: np.ndarray,
    ux_sp: np.ndarray,
    uy_sp: np.ndarray,
    sp_counts: np.ndarray,
    polarity: str,
    n_bootstrap: int,
    gen: np.random.Generator,
) -> Dict[str, Any]:
    if n_bootstrap <= 0:
        return {"center_ci": None, "sigma_ci": None, "angle_ci": None, "amplitude_ci": None}
    n_sp = sp_counts.size
    by_cond = [np.flatnonzero(spatial_inv == c) for c in range(n_sp)]
    cx_s, cy_s, sx_s, sy_s, ang_s, amp_s = [], [], [], [], [], []
    for _ in range(n_bootstrap):
        boot_means = np.empty(n_sp, dtype=float)
        for c in range(n_sp):
            idxs = by_cond[c]
            pick = idxs[gen.integers(0, idxs.size, size=idxs.size)]
            boot_means[c] = float(np.mean(scalar[pick]))
        fit_b = fit_rf_gaussian_2d(
            boot_means, ux_sp, uy_sp, weights=sp_counts.astype(float), polarity=polarity
        )
        if fit_b["converged"]:
            cx_s.append(fit_b["center"][0])
            cy_s.append(fit_b["center"][1])
            sx_s.append(fit_b["sigma"][0])
            sy_s.append(fit_b["sigma"][1])
            ang_s.append(fit_b["angle_rad"])
            amp_s.append(fit_b["amplitude"])
    if len(cx_s) < 2:
        return {"center_ci": None, "sigma_ci": None, "angle_ci": None, "amplitude_ci": None}
    return {
        "center_ci": (
            percentile_interval(cx_s, 0.95),
            percentile_interval(cy_s, 0.95),
        ),
        "sigma_ci": (
            percentile_interval(sx_s, 0.95),
            percentile_interval(sy_s, 0.95),
        ),
        "angle_ci": percentile_interval(ang_s, 0.95),
        "amplitude_ci": percentile_interval(amp_s, 0.95),
    }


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
    rng: RNGLike = DEFAULT_SEED,
    coord_tol: Optional[float] = None,
    n_bootstrap: int = 0,
    unit_id: Optional[Any] = None,
    response_unit: Optional[str] = None,
    func_name: str = "map_rf_grid",
) -> RFMapResult:
    _validate_rf_options(
        coord_unit=coord_unit, signal_class=signal_class, n_permutations=n_permutations,
        alpha=alpha, polarity=polarity, n_bootstrap=n_bootstrap, coord_tol=coord_tol,
        func_name=func_name,
    )
    x_arr = _snap_coords(_require_finite_1d(x, "x", func_name), coord_tol)
    y_arr = _snap_coords(_require_finite_1d(y, "y", func_name), coord_tol)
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

    sz_arr = _require_finite_1d(sizes, "sizes", func_name) if sizes is not None else None
    if sz_arr is not None and sz_arr.size != n_trials:
        raise ValueError(f"{func_name}: sizes ({sz_arr.size}) must match trial count ({n_trials}).")

    grp_arr = None
    if groups is not None:
        grp_arr = np.asarray(groups)
        if grp_arr.ndim != 1 or grp_arr.size != n_trials:
            raise ValueError(f"{func_name}: groups must be 1D of length {n_trials}.")

    # Spatial (x, y) grouping for spatial inference, grid maps, and 2D Gaussian fit
    spatial_xy, sp_inv, sp_counts = np.unique(
        np.column_stack([x_arr, y_arr]), axis=0, return_inverse=True, return_counts=True
    )
    sp_inv = np.asarray(sp_inv, dtype=np.intp).ravel()
    if spatial_xy.shape[0] < 2:
        raise ValueError(f"{func_name}: at least 2 unique spatial (x, y) locations are required.")
    ux_sp, uy_sp = spatial_xy[:, 0], spatial_xy[:, 1]

    # Condition grouping (includes size when sizes is provided) for bubble records
    if sz_arr is not None:
        cond_table = np.column_stack([x_arr, y_arr, sz_arr])
        uniq_conds, cond_inv, cond_counts = np.unique(
            cond_table, axis=0, return_inverse=True, return_counts=True
        )
        cond_inv = np.asarray(cond_inv, dtype=np.intp).ravel()
        ux, uy, usz = uniq_conds[:, 0], uniq_conds[:, 1], uniq_conds[:, 2]
        if grp_arr is not None:
            perm_strata = np.array([f"{grp_arr[i]}|{sz_arr[i]:.12g}" for i in range(n_trials)], dtype=object)
        else:
            perm_strata = sz_arr
    else:
        cond_inv, cond_counts = sp_inv, sp_counts
        ux, uy, usz = ux_sp, uy_sp, None
        perm_strata = grp_arr

    gen, entropy = recorded_rng(rng, func_name)
    is_2d_resp = work.ndim == 2
    work_2d = work if is_2d_resp else work[:, None]
    f_lags, eta2_lags, p_lags, p_val, scheme = _anova_max_t_permutation(
        work_2d, sp_inv, sp_counts, int(n_permutations), perm_strata, gen
    )
    if np.any(np.isfinite(eta2_lags)):
        peak_lag_idx: Optional[int] = int(np.nanargmax(eta2_lags))
        f_obs = float(f_lags[peak_lag_idx])
        scalar = work_2d[:, peak_lag_idx]
    else:
        peak_lag_idx = None if is_2d_resp else 0
        f_obs = float("nan")
        scalar = work_2d[:, 0]

    significant = bool(np.isfinite(p_val) and p_val < alpha)
    loc_means, loc_sd, loc_sem = _group_stats(scalar, cond_inv, cond_counts)
    loc_base = (
        np.bincount(cond_inv, weights=base, minlength=cond_counts.size) / cond_counts
        if base is not None else None
    )

    sp_means, sp_sd, sp_sem = (
        _group_stats(scalar, sp_inv, sp_counts) if sz_arr is not None else (loc_means, loc_sd, loc_sem)
    )
    sp_base = (
        np.bincount(sp_inv, weights=base, minlength=sp_counts.size) / sp_counts
        if (sz_arr is not None and base is not None) else loc_base
    )

    # Honest within-condition trial noise SNR
    df_within = n_trials - sp_counts.size
    if df_within > 0:
        ss_within = float(np.sum((scalar - sp_means[sp_inv]) ** 2))
        pooled_within_sd = float(np.sqrt(ss_within / float(df_within)))
        snr = (
            float((np.max(sp_means) - np.min(sp_means)) / pooled_within_sd)
            if pooled_within_sd > 0.0 else float("inf")
        )
    else:
        snr = float("nan")

    sd_across_loc = float(np.std(loc_means, ddof=1)) if loc_means.size > 1 else 0.0
    loc_z = (
        (loc_means - float(np.mean(loc_means))) / sd_across_loc
        if sd_across_loc > 0 else np.full_like(loc_means, np.nan)
    )

    gx, gy, resp_map, base_map, sem_map, z_map, cnt_grid = _aggregate_to_grid(
        ux_sp, uy_sp, sp_means, sp_base, sp_counts, sp_sem,
        float(np.std(sp_means, ddof=1)) if sp_means.size > 1 else 0.0,
    )

    st_map: Optional[np.ndarray] = None
    if is_2d_resp:
        st_map = np.full((gy.size, gx.size, work.shape[1]), np.nan, dtype=float)
        for lag in range(work.shape[1]):
            lag_means = np.bincount(sp_inv, weights=work[:, lag], minlength=sp_counts.size) / sp_counts
            _, _, st_map[:, :, lag], _, _, _, _ = _aggregate_to_grid(
                ux_sp, uy_sp, lag_means, None, sp_counts, None, 0.0
            )

    if fit_gaussian:
        fit = fit_rf_gaussian_2d(sp_means, ux_sp, uy_sp, weights=sp_counts.astype(float), polarity=polarity)
        xx, yy = np.meshgrid(gx, gy)
        fitted_grid = (
            _eval_gaussian_2d(
                xx, yy, fit["offset"], fit["amplitude"],
                fit["center"][0], fit["center"][1], fit["sigma"][0], fit["sigma"][1], fit["angle_rad"],
            )
            if fit["converged"] else np.full_like(resp_map, np.nan)
        )
        cis = _bootstrap_fit_ci(scalar, sp_inv, ux_sp, uy_sp, sp_counts, polarity, n_bootstrap, gen)
    else:
        fit = _unconverged_fit(resp_map.shape)
        fitted_grid = None
        cis = {"center_ci": None, "sigma_ci": None, "angle_ci": None, "amplitude_ci": None}

    return RFMapResult(
        unique_x=ux, unique_y=uy, unique_sizes=usz,
        location_means=loc_means, location_baseline=loc_base, location_z=loc_z,
        location_counts=cond_counts, grid_x=gx, grid_y=gy,
        response_map=resp_map, baseline_map=base_map, z_map=z_map, counts=cnt_grid,
        spatiotemporal_map=st_map, peak_lag_idx=peak_lag_idx if is_2d_resp else None,
        center=fit["center"], sigma=fit["sigma"], angle_rad=fit["angle_rad"],
        amplitude=fit["amplitude"], offset=fit["offset"], r2=fit["r2"],
        fitted_map=fitted_grid, fit_converged=bool(fit["converged"]),
        snr=snr, f_statistic=f_obs, p_value=p_val, significant=significant,
        n_permutations=int(n_permutations), alpha=float(alpha), scheme=scheme,
        rng=rng, surrogate_seed_entropy=entropy, coord_unit=coord_unit,
        signal_class=signal_class, n_trials=n_trials,
        location_sem=loc_sem, location_sd=loc_sd, sem_map=sem_map,
        lag_f_statistics=f_lags if is_2d_resp else None,
        lag_eta2=eta2_lags if is_2d_resp else None,
        lag_p_values=p_lags if is_2d_resp else None,
        center_se=fit["center_se"], sigma_se=fit["sigma_se"], angle_se=fit["angle_se"],
        amplitude_se=fit["amplitude_se"], offset_se=fit["offset_se"],
        param_cov=fit["param_cov"], fit_dof=fit["fit_dof"], bound_status=fit["bound_status"],
        center_ci=cis["center_ci"], sigma_ci=cis["sigma_ci"],
        angle_ci=cis["angle_ci"], amplitude_ci=cis["amplitude_ci"],
        unit_id=unit_id, response_unit=response_unit,
    )


def _apply_batch_fdr(
    results: List[RFMapResult],
    fdr_method: Optional[str],
    alpha: float,
) -> List[RFMapResult]:
    if fdr_method is None or len(results) <= 1:
        return results
    p_arr = np.array([r.p_value for r in results], dtype=float)
    finite_idx = np.flatnonzero(np.isfinite(p_arr))
    if finite_idx.size == 0:
        for r in results:
            r.fdr_correction = fdr_method
        return results
    q_finite = fdr_correct(p_arr[finite_idx], method=fdr_method)
    for pos, idx in enumerate(finite_idx):
        q_val = float(q_finite[pos])
        results[idx].q_value = q_val
        results[idx].fdr_correction = fdr_method
        results[idx].significant = bool(q_val < alpha)
    for r in results:
        if r.fdr_correction is None:
            r.fdr_correction = fdr_method
    return results


def map_rf_grid(
    responses: np.ndarray,
    x: np.ndarray,
    y: np.ndarray,
    *,
    coord_unit: str,
    signal_class: str,
    n_permutations: int,
    baseline: Optional[np.ndarray],
    sizes: Optional[np.ndarray] = None,
    groups: Optional[np.ndarray] = None,
    fit_gaussian: bool = True,
    polarity: str = "auto",
    alpha: float = 0.05,
    rng: RNGLike = DEFAULT_SEED,
    coord_tol: Optional[float] = None,
    n_bootstrap: int = 0,
    response_unit: Optional[str] = None,
) -> RFMapResult:
    """Estimate a 2D spatial (or spatiotemporal) receptive field from per-trial responses.

    Tests spatial selectivity via one-way ANOVA F-statistic under exact Monte Carlo
    trial-label permutation (Phipson & Smyth 2010), with max-T FWER control across lags
    for 2D spatiotemporal inputs, and optionally fits a 2D rotated elliptical Gaussian
    (Jones & Palmer 1987). When ``sizes`` is supplied, spatial permutations are stratified
    by size so pure size tuning does not inflate spatial significance.

    Raises:
        TypeError: If ``rng`` is invalid.
        ValueError: If array shapes mismatch, inputs are non-finite, or options are invalid.

    References:
        Jones, J. P., & Palmer, L. A. (1987). J. Neurophysiol. doi:10.1152/jn.1987.58.6.1187
        Phipson, B., & Smyth, G. K. (2010). Stat. Appl. Genet. Mol. Biol. doi:10.2202/1544-6115.1585
    """
    return _map_rf_grid_core(
        responses, x, y,
        coord_unit=coord_unit, signal_class=signal_class, n_permutations=n_permutations,
        baseline=baseline, sizes=sizes, groups=groups, fit_gaussian=fit_gaussian,
        polarity=polarity, alpha=alpha, rng=rng, coord_tol=coord_tol,
        n_bootstrap=n_bootstrap, response_unit=response_unit, func_name="map_rf_grid",
    )


def map_rf_spikes(
    spike_times: Union[np.ndarray, Sequence[float], Sequence[np.ndarray], SpikeTrainsCSR],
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
    rng: RNGLike = DEFAULT_SEED,
    coord_tol: Optional[float] = None,
    n_bootstrap: int = 0,
    fdr_correction: Optional[str] = "bh",
) -> Union[RFMapResult, List[RFMapResult]]:
    """Map spatial receptive fields from spike times and stimulus onsets (in seconds).

    Accepts a single 1D spike-time array/sequence (returns one ``RFMapResult``) or a
    sequence of per-unit arrays / ``SpikeTrainsCSR`` (returns a list of ``RFMapResult``
    with BH/BY FDR correction applied across units by default).

    Raises:
        TypeError: If ``rng`` is invalid.
        ValueError: If windows overlap or are invalid, inputs mismatch, or options fail.

    References:
        DeAngelis, G. C., Ohzawa, I., & Freeman, R. D. (1995). Receptive-field dynamics in
        the central visual pathways. Trends Neurosci. doi:10.1016/0166-2236(95)94496-R
    """
    _validate_rf_options(
        coord_unit=coord_unit, signal_class="spikes", n_permutations=n_permutations,
        alpha=alpha, polarity=polarity, n_bootstrap=n_bootstrap, coord_tol=coord_tol,
        fdr_correction=fdr_correction, func_name="map_rf_spikes",
    )
    onsets = _require_finite_1d(onsets_s, "onsets_s", "map_rf_spikes")
    rw = _validate_window(response_window_s, "response_window_s", "map_rf_spikes")
    bw = (
        _validate_window(baseline_window_s, "baseline_window_s", "map_rf_spikes")
        if baseline_window_s is not None else None
    )
    _check_windows_non_overlapping(rw, bw, "map_rf_spikes")

    single_unit = False
    if isinstance(spike_times, SpikeTrainsCSR):
        csr = spike_times
    elif isinstance(spike_times, np.ndarray) and spike_times.dtype != object and spike_times.ndim == 1:
        single_unit = True
        csr = SpikeTrainsCSR.from_trains([np.asarray(spike_times, dtype=float)])
    elif isinstance(spike_times, (list, tuple)) and len(spike_times) > 0 and np.ndim(spike_times[0]) == 0:
        single_unit = True
        csr = SpikeTrainsCSR.from_trains([np.asarray(spike_times, dtype=float)])
    else:
        csr = SpikeTrainsCSR.from_trains([np.asarray(u, dtype=float).ravel() for u in spike_times])

    if csr.spike_times.size > 0:
        sp_min, sp_max = float(np.min(csr.spike_times)), float(np.max(csr.spike_times))
        outside = int(np.count_nonzero((onsets + rw[1] < sp_min) | (onsets + rw[0] > sp_max)))
        if outside == onsets.size or outside > 0.5 * onsets.size:
            warnings.warn(
                f"map_rf_spikes: {outside}/{onsets.size} response windows fall outside spike-train "
                f"range [{sp_min:.4g}, {sp_max:.4g}] s (check clock/unit alignment).",
                UserWarning,
                stacklevel=2,
            )

    resp_hz = csr.window_counts(onsets, rw[0], rw[1]).astype(float) / (rw[1] - rw[0])
    base_hz = (
        csr.window_counts(onsets, bw[0], bw[1]).astype(float) / (bw[1] - bw[0])
        if bw is not None else None
    )

    unit_ids = getattr(csr, "unit_ids", None)
    if single_unit:
        uid = None if unit_ids is None else unit_ids[0]
        return _map_rf_grid_core(
            resp_hz[0], x, y,
            coord_unit=coord_unit, signal_class="spikes", n_permutations=n_permutations,
            baseline=None if base_hz is None else base_hz[0],
            sizes=sizes, groups=groups, fit_gaussian=fit_gaussian, polarity=polarity,
            alpha=alpha, rng=rng, coord_tol=coord_tol, n_bootstrap=n_bootstrap,
            unit_id=uid, response_unit="spikes/s", func_name="map_rf_spikes",
        )

    _, entropy = recorded_rng(rng, "map_rf_spikes")
    ss = np.random.SeedSequence(entropy)
    child_rngs = [np.random.default_rng(c) for c in ss.spawn(csr.n_units)]
    results = [
        _map_rf_grid_core(
            resp_hz[u], x, y,
            coord_unit=coord_unit, signal_class="spikes", n_permutations=n_permutations,
            baseline=None if base_hz is None else base_hz[u],
            sizes=sizes, groups=groups, fit_gaussian=fit_gaussian, polarity=polarity,
            alpha=alpha, rng=child_rngs[u], coord_tol=coord_tol, n_bootstrap=n_bootstrap,
            unit_id=u if unit_ids is None else unit_ids[u],
            response_unit="spikes/s", func_name="map_rf_spikes",
        )
        for u in range(csr.n_units)
    ]
    return _apply_batch_fdr(results, fdr_correction, alpha)


def _summarize_epoch(epoch_slice: np.ndarray, summary: str) -> np.ndarray:
    if summary == "mean":
        return np.mean(epoch_slice, axis=-1)
    if summary == "rms":
        return np.sqrt(np.mean(epoch_slice * epoch_slice, axis=-1))
    if summary == "abs_mean":
        return np.mean(np.abs(epoch_slice), axis=-1)
    return np.mean(epoch_slice * epoch_slice, axis=-1)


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
    start_s: float = 0.0,
    boundary_policy: str = "error",
    sizes: Optional[np.ndarray] = None,
    groups: Optional[np.ndarray] = None,
    fit_gaussian: bool = True,
    polarity: str = "auto",
    alpha: float = 0.05,
    rng: RNGLike = DEFAULT_SEED,
    grand_average: bool = False,
    coord_tol: Optional[float] = None,
    n_bootstrap: int = 0,
    fdr_correction: Optional[str] = "bh",
) -> Union[RFMapResult, List[RFMapResult]]:
    """Map spatial receptive fields from continuous LFP or MUAe time series.

    Delegates epoch extraction to :func:`epoch_continuous` (supporting ``start_s`` and
    ``boundary_policy``). Accepts 1D ``(n_times,)`` or 2D ``(n_channels, n_times)``.
    Note that non-linear summaries (``"rms"``, ``"abs_mean"``, ``"power"``) are sensitive
    to DC offsets unless high-pass filtered, and ``grand_average=True`` averages per-channel
    trial summaries.

    Raises:
        TypeError: If ``rng`` is invalid.
        InvalidOnsetValueError: If ``onsets_s`` contains non-finite or invalid onset times.
        ValueError: If windows overlap, signal is non-finite/empty, or options are invalid.

    References:
        Jones, J. P., & Palmer, L. A. (1987). J. Neurophysiol. doi:10.1152/jn.1987.58.6.1187
    """
    fs = require_positive_fs(fs, "map_rf_continuous")
    if summary not in _VALID_SUMMARIES:
        raise ValueError(f"map_rf_continuous: summary must be one of {_VALID_SUMMARIES}; got {summary!r}.")
    if boundary_policy not in _VALID_BOUNDARY_POLICIES:
        raise ValueError(
            f"map_rf_continuous: boundary_policy must be one of {_VALID_BOUNDARY_POLICIES}; got {boundary_policy!r}."
        )
    _validate_rf_options(
        coord_unit=coord_unit, signal_class=signal_class, n_permutations=n_permutations,
        alpha=alpha, polarity=polarity, n_bootstrap=n_bootstrap, coord_tol=coord_tol,
        fdr_correction=fdr_correction, func_name="map_rf_continuous",
    )
    onsets = _require_finite_1d(onsets_s, "onsets_s", "map_rf_continuous")
    rw = _validate_window(response_window_s, "response_window_s", "map_rf_continuous")
    bw = (
        _validate_window(baseline_window_s, "baseline_window_s", "map_rf_continuous")
        if baseline_window_s is not None else None
    )
    _check_windows_non_overlapping(rw, bw, "map_rf_continuous")

    raw = np.asarray(signal, dtype=float)
    if raw.ndim not in (1, 2) or raw.size == 0:
        raise ValueError(f"map_rf_continuous: signal must be non-empty 1D or 2D; got {raw.shape}.")
    if not np.all(np.isfinite(raw)):
        raise ValueError("map_rf_continuous: signal contains non-finite values (NaN or Inf).")

    is_1d = raw.ndim == 1
    data_tc = raw[:, None] if is_1d else raw.T  # (n_times, n_channels)
    need_idx = boundary_policy == "drop"
    ep_r_out = epoch_continuous(
        data_tc, onsets, win_s=rw, fs=fs, start_s=start_s,
        boundary_policy=boundary_policy, return_indices=need_idx,
    )
    if need_idx:
        ep_r, _, idx_r = ep_r_out
    else:
        ep_r = ep_r_out[0]
        idx_r = np.arange(onsets.size, dtype=np.intp)
    x_use, y_use = _require_finite_1d(x, "x", "map_rf_continuous"), _require_finite_1d(y, "y", "map_rf_continuous")
    sz_use = None if sizes is None else np.asarray(sizes, dtype=float)
    grp_use = None if groups is None else np.asarray(groups)

    if bw is not None:
        ep_b_out = epoch_continuous(
            data_tc, onsets, win_s=bw, fs=fs, start_s=start_s,
            boundary_policy=boundary_policy, return_indices=need_idx,
        )
        if need_idx:
            ep_b, _, idx_b = ep_b_out
            kept = np.intersect1d(idx_r, idx_b)
            ep_r, ep_b = ep_r[np.isin(idx_r, kept)], ep_b[np.isin(idx_b, kept)]
        else:
            ep_b = ep_b_out[0]
            kept = idx_r
    else:
        kept = idx_r
        ep_b = None

    if kept.size != x_use.size and boundary_policy == "drop":
        x_use, y_use = x_use[kept], y_use[kept]
        if sz_use is not None:
            sz_use = sz_use[kept]
        if grp_use is not None:
            grp_use = grp_use[kept]

    # ep_r shape: (n_trials, win_len, n_ch) -> transpose to (n_ch, n_trials, win_len)
    resp_mat = _summarize_epoch(ep_r.transpose(2, 0, 1), summary)
    base_mat = None if ep_b is None else _summarize_epoch(ep_b.transpose(2, 0, 1), summary)

    if is_1d or grand_average:
        r_vec = np.mean(resp_mat, axis=0)
        b_vec = None if base_mat is None else np.mean(base_mat, axis=0)
        return _map_rf_grid_core(
            r_vec, x_use, y_use,
            coord_unit=coord_unit, signal_class=signal_class, n_permutations=n_permutations,
            baseline=b_vec, sizes=sz_use, groups=grp_use, fit_gaussian=fit_gaussian,
            polarity=polarity, alpha=alpha, rng=rng, coord_tol=coord_tol,
            n_bootstrap=n_bootstrap, func_name="map_rf_continuous",
        )

    _, entropy = recorded_rng(rng, "map_rf_continuous")
    n_ch = data_tc.shape[1]
    ss = np.random.SeedSequence(entropy)
    child_rngs = [np.random.default_rng(c) for c in ss.spawn(n_ch)]
    results = [
        _map_rf_grid_core(
            resp_mat[c], x_use, y_use,
            coord_unit=coord_unit, signal_class=signal_class, n_permutations=n_permutations,
            baseline=None if base_mat is None else base_mat[c],
            sizes=sz_use, groups=grp_use, fit_gaussian=fit_gaussian, polarity=polarity,
            alpha=alpha, rng=child_rngs[c], coord_tol=coord_tol, n_bootstrap=n_bootstrap,
            unit_id=c, func_name="map_rf_continuous",
        )
        for c in range(n_ch)
    ]
    return _apply_batch_fdr(results, fdr_correction, alpha)


def _rf_cov_matrix(sigma: Tuple[float, float], angle_rad: float) -> np.ndarray:
    sx, sy = float(sigma[0]), float(sigma[1])
    ct, st = np.cos(angle_rad), np.sin(angle_rad)
    rot = np.array([[ct, -st], [st, ct]], dtype=float)
    return rot @ np.diag([sx * sx, sy * sy]) @ rot.T


def _extract_rf_geom(
    rf: Union[RFMapResult, Mapping[str, Any]],
    label: str,
) -> Tuple[np.ndarray, Tuple[float, float], float, Optional[str]]:
    if isinstance(rf, Mapping):
        if rf.get("converged") is False or rf.get("fit_converged") is False:
            raise ValueError(f"rf_overlap: {label} fit did not converge.")
        center, sigma, angle, unit = rf["center"], rf["sigma"], rf["angle_rad"], rf.get("coord_unit")
    else:
        if not rf.fit_converged:
            raise ValueError(f"rf_overlap: {label} fit did not converge.")
        center, sigma, angle, unit = rf.center, rf.sigma, rf.angle_rad, rf.coord_unit
    c_arr = np.asarray(center, dtype=float)
    s_tup = (float(sigma[0]), float(sigma[1]))
    ang = float(angle)
    if (
        c_arr.shape != (2,)
        or not np.all(np.isfinite(c_arr))
        or not all(np.isfinite(v) and v > 0 for v in s_tup)
        or not np.isfinite(ang)
    ):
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
    two 2D Gaussians, or peak-normalized Gaussian density ``exp(-0.5 * mahal^2)`` for
    a point target), ``'mahalanobis'``, and ``'euclidean'``.

    Raises:
        ValueError: If ``metric`` or ``n_sigma`` is invalid, an RF did not converge,
            ``coord_unit`` mismatches, or point target ``rf_b`` is invalid.

    References:
        Bhattacharyya, A. (1943). Bull. Calcutta Math. Soc. 35, 99-109.
        Mahalanobis, P. C. (1936). Proc. Natl. Inst. Sci. India 2, 49-55.
        Jones, J. P., & Palmer, L. A. (1987). J. Neurophysiol. doi:10.1152/jn.1987.58.6.1187
    """
    if metric not in _VALID_METRICS:
        raise ValueError(f"rf_overlap: metric must be one of {_VALID_METRICS}; got {metric!r}.")
    if isinstance(n_sigma, (bool, np.bool_)) or not np.isfinite(n_sigma) or float(n_sigma) <= 0.0:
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
        norm_density = float(np.exp(-0.5 * mahal * mahal))
        val = (
            norm_density if metric == "bhattacharyya"
            else (mahal if metric == "mahalanobis" else euclid)
        )
        return {
            "target_kind": "point",
            "metric": metric,
            "overlap": val,
            "normalized_density": norm_density,
            "bhattacharyya_coefficient": None,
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
