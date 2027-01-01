"""Private computational helpers for :func:`jnwb.trajectory.cross_validated_pca`."""

from __future__ import annotations

import math
from typing import Any, Dict, Optional, Tuple

import numpy as np
from scipy import stats

from ._crossnobis import _contains_masked_element
from ._rsa_ceiling import _contains_bool_element, _is_dataframe_like
from ._spread import is_constant

_EPS = float(np.finfo(np.float64).eps)
_ZERO_RTOL = 128.0 * _EPS
_SINGULAR_RTOL = 1e-13


def _validate_repeat_matrix(arr_in: Any, name: str, func_name: str) -> np.ndarray:
    """Validate one 2-D finite real numeric repeat matrix ``(n_stimuli, n_features)``."""
    if (
        isinstance(arr_in, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(arr_in)
        or _is_dataframe_like(arr_in)
    ):
        raise ValueError(f"{func_name}: {name} must be a 2-D real numeric array; got {type(arr_in).__name__}.")
    if _contains_bool_element(arr_in):
        raise ValueError(f"{func_name}: {name} must be real numeric, not boolean.")
    try:
        arr = np.asarray(arr_in)
    except Exception as exc:
        raise ValueError(f"{func_name}: {name} must be a regular 2-D numeric array.") from exc
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(f"{func_name}: {name} must be real numeric; got dtype {arr.dtype}.")
    if arr.ndim != 2:
        raise ValueError(
            f"{func_name}: {name} must be 2-D (n_stimuli, n_features); got shape {arr.shape}."
        )
    out = np.asarray(arr, dtype=np.float64)
    if not np.all(np.isfinite(out)):
        raise ValueError(f"{func_name}: {name} contains non-finite values.")
    return out


def _validate_strict_bool(val: Any, name: str, func_name: str) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, np.bool_):
        raise ValueError(f"{func_name}: {name} must be a Python bool, not numpy.bool_.")
    raise ValueError(f"{func_name}: {name} must be a bool; got {type(val).__name__}.")


def _validate_cvpca_inputs(
    x1_in: Any,
    x2_in: Any,
    n_components: Any,
    center: Any,
    symmetrize: Any,
    fit_range: Any,
    func_name: str,
) -> Dict[str, Any]:
    """Validate all inputs for :func:`cross_validated_pca`."""
    center_flag = _validate_strict_bool(center, "center", func_name)
    sym_flag = _validate_strict_bool(symmetrize, "symmetrize", func_name)

    x1 = _validate_repeat_matrix(x1_in, "x1", func_name)
    x2 = _validate_repeat_matrix(x2_in, "x2", func_name)
    if x1.shape != x2.shape:
        raise ValueError(
            f"{func_name}: x1 and x2 must have identical shape; got {x1.shape} and {x2.shape}."
        )
    n_stimuli, n_features = int(x1.shape[0]), int(x1.shape[1])
    min_stim = 3 if center_flag else 2
    if n_stimuli < min_stim or n_features < 2:
        raise ValueError(
            f"{func_name}: requires n_stimuli >= {min_stim} (center={center_flag}) and n_features >= 2; "
            f"got shape {x1.shape}."
        )

    dof = (n_stimuli - 1) if center_flag else n_stimuli
    k_max = min(dof, n_features)

    if n_components is None:
        n_comp = k_max
    elif isinstance(n_components, (bool, np.bool_)) or not isinstance(n_components, (int, np.integer)):
        raise ValueError(
            f"{func_name}: n_components must be None or an integer in [1, {k_max}]; got {n_components!r}."
        )
    else:
        n_comp = int(n_components)
        if n_comp < 1 or n_comp > k_max:
            raise ValueError(
                f"{func_name}: n_components must be in [1, {k_max}]; got {n_comp}."
            )

    if fit_range is None:
        fr_lo, fr_hi = 1, n_comp
    else:
        if not isinstance(fit_range, (tuple, list, np.ndarray)) or _contains_masked_element(fit_range):
            raise ValueError(f"{func_name}: fit_range must be None or a 2-tuple (k_min, k_max).")
        if isinstance(fit_range, np.ndarray) and fit_range.ndim != 1:
            raise ValueError(f"{func_name}: fit_range must be a 1-D length-2 pair (k_min, k_max).")
        seq = list(fit_range)
        if len(seq) != 2:
            raise ValueError(f"{func_name}: fit_range must be None or a 2-tuple (k_min, k_max).")
        a, b = seq[0], seq[1]
        if (
            isinstance(a, (bool, np.bool_))
            or isinstance(b, (bool, np.bool_))
            or not isinstance(a, (int, np.integer))
            or not isinstance(b, (int, np.integer))
        ):
            raise ValueError(f"{func_name}: fit_range bounds must be integers; got {fit_range!r}.")
        fr_lo, fr_hi = int(a), int(b)
        if fr_lo < 1 or fr_hi > n_comp or fr_lo > fr_hi:
            raise ValueError(
                f"{func_name}: fit_range must satisfy 1 <= k_min <= k_max <= {n_comp}; "
                f"got ({fr_lo}, {fr_hi})."
            )

    return {
        "x1": x1,
        "x2": x2,
        "n_stimuli": n_stimuli,
        "n_features": n_features,
        "dof": dof,
        "k_max": k_max,
        "n_components": n_comp,
        "center": center_flag,
        "symmetrize": sym_flag,
        "fit_range": (fr_lo, fr_hi),
    }


def _prepare_half_unit(x: np.ndarray, center: bool) -> Tuple[np.ndarray, float, float]:
    """Center (per-column overflow-safe) and normalize one repeat half to unit max-abs.

    Returns ``(x_unit, scale_outer, scale_inner)`` so the exact represented matrix is
    ``x_unit * scale_outer * scale_inner`` without multiplying ``scale_outer * scale_inner``
    (preventing underflow near ``1e-315`` and overflow near ``1.5e308``). Removed constant
    columns never distort the scale of active columns.
    """
    col_mag = np.max(np.abs(x), axis=0)
    nz = col_mag > 0.0
    if not np.any(nz):
        return np.zeros_like(x), 0.0, 0.0

    x_col = np.zeros_like(x)
    x_col[:, nz] = x[:, nz] / col_mag[None, nz]

    if center:
        const_cols = is_constant(x_col, axis=0)
        mu = np.mean(x_col, axis=0)
        x_col = x_col - mu[None, :]
        if np.any(const_cols):
            x_col[:, const_cols] = 0.0
        post_max = np.max(np.abs(x_col), axis=0)
        tiny = post_max <= _ZERO_RTOL
        if np.any(tiny):
            x_col[:, tiny] = 0.0

    surv = np.max(np.abs(x_col), axis=0) > 0.0
    if not np.any(surv):
        return np.zeros_like(x), 0.0, 0.0

    scale_outer = float(np.max(col_mag[surv]))
    rel_col = col_mag[surv] / scale_outer
    x_scaled = np.zeros_like(x)
    x_scaled[:, surv] = x_col[:, surv] * rel_col[None, :]

    scale_inner = float(np.max(np.abs(x_scaled)))
    if not math.isfinite(scale_inner) or scale_inner <= 0.0:
        return np.zeros_like(x), 0.0, 0.0
    return x_scaled / scale_inner, scale_outer, scale_inner


def _participation_ratio(vals: np.ndarray) -> float:
    """Compute participation ratio ``(sum v)^2 / sum(v^2)`` over strictly positive entries."""
    pos = vals[vals > 0.0]
    if pos.size == 0:
        return float("nan")
    p_max = float(np.max(pos))
    if not math.isfinite(p_max) or p_max <= 0.0:
        return float("nan")
    scaled = pos / p_max
    s1 = float(np.sum(scaled))
    s2 = float(np.sum(scaled * scaled))
    if not math.isfinite(s2) or s2 <= 0.0:
        return float("nan")
    return float((s1 * s1) / s2)


def _fit_power_law(
    sv_unit: np.ndarray,
    fit_range: Tuple[int, int],
    log10_var_scale: float,
) -> Tuple[float, float, float, int]:
    """Fit ``log10(var_k) = intercept - alpha * log10(k)`` over positive entries in ``fit_range``."""
    k_lo, k_hi = fit_range
    ranks = np.arange(k_lo, k_hi + 1, dtype=np.float64)
    vals = sv_unit[k_lo - 1 : k_hi]
    pos_mask = np.isfinite(vals) & (vals > 0.0)
    n_fit = int(np.sum(pos_mask))
    if n_fit < 3:
        return float("nan"), float("nan"), float("nan"), n_fit

    x = np.log10(ranks[pos_mask])
    y_u = np.log10(vals[pos_mask])
    if bool(is_constant(x)):
        return float("nan"), float("nan"), float("nan"), n_fit
    y_tol = _ZERO_RTOL * max(1.0, float(np.max(np.abs(y_u))))
    if bool(is_constant(y_u)) or float(np.ptp(y_u)) <= y_tol:
        intercept = float(float(y_u[0]) + log10_var_scale)
        return 0.0, intercept, float("nan"), n_fit

    lr = stats.linregress(x, y_u)
    slope = float(lr.slope)
    alpha = float(-slope)
    intercept = float(float(lr.intercept) + log10_var_scale)
    r2 = float(np.clip(float(lr.rvalue) * float(lr.rvalue), 0.0, 1.0))
    return alpha, intercept, r2, n_fit


def _safe_scale_variance(vals_u: np.ndarray, log10_var_scale: float) -> np.ndarray:
    """Multiply unit-scale variances by ``10**log10_var_scale`` while preserving exact zeros."""
    with np.errstate(over="ignore", under="ignore", invalid="ignore"):
        if log10_var_scale > 308.0:
            factor = float("inf")
        elif log10_var_scale < -324.0:
            factor = 0.0
        else:
            factor = float(10.0 ** log10_var_scale)
        return np.where(vals_u == 0.0, 0.0, vals_u * factor)


def _degenerate_result(n_comp: int) -> Dict[str, Any]:
    return {
        "shared_variance": np.zeros(n_comp, dtype=np.float64),
        "total_variance": np.zeros(n_comp, dtype=np.float64),
        "shared_variance_ratio": np.full(n_comp, np.nan, dtype=np.float64),
        "signal_variance_fraction": float("nan"),
        "participation_ratio": float("nan"),
        "raw_participation_ratio": float("nan"),
        "power_law_exponent": float("nan"),
        "power_law_intercept": float("nan"),
        "power_law_r2": float("nan"),
        "n_fit_components": 0,
        "components": None,
        "is_degenerate": True,
    }


def _svd_clean(x_u: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    u, s, vt = np.linalg.svd(x_u, full_matrices=False)
    s_max = float(s[0]) if s.size > 0 else 0.0
    s_clean = np.where(s > (_SINGULAR_RTOL * s_max), s, 0.0) if s_max > 0.0 else np.zeros_like(s)
    return u, s_clean, vt


def _compute_cv_pca(
    cfg: Dict[str, Any],
    pin_signs_fn: Any,
) -> Dict[str, Any]:
    """Run Stringer et al. (2019) cross-validated PCA on validated repeat halves."""
    x1 = cfg["x1"]
    x2 = cfg["x2"]
    dof = cfg["dof"]
    n_comp = cfg["n_components"]
    center = cfg["center"]
    symmetrize = cfg["symmetrize"]
    fit_range = cfg["fit_range"]

    x1_u, o1, i1 = _prepare_half_unit(x1, center)
    x2_u, o2, i2 = _prepare_half_unit(x2, center)
    nz1 = o1 > 0.0 and i1 > 0.0
    nz2 = o2 > 0.0 and i2 > 0.0

    if (not nz1 and not nz2) or (not symmetrize and not nz1):
        return _degenerate_result(n_comp)

    log10_s1 = (math.log10(o1) + math.log10(i1)) if nz1 else float("-inf")
    log10_s2 = (math.log10(o2) + math.log10(i2)) if nz2 else float("-inf")

    if nz1:
        u1, s1_c, vt1 = _svd_clean(x1_u)
        z1_12 = u1[:, :n_comp] * s1_c[:n_comp][None, :]
        z2_12 = x2_u @ vt1[:n_comp].T
        sv_12_n = np.sum(z1_12 * z2_12, axis=0) / float(dof) if nz2 else np.zeros(n_comp, dtype=np.float64)
        tv_1_n = (s1_c[:n_comp] ** 2) / float(dof)
        tv_1_all_n = float(np.sum(s1_c ** 2)) / float(dof)
    else:
        sv_12_n = np.zeros(n_comp, dtype=np.float64)
        tv_1_n = np.zeros(n_comp, dtype=np.float64)
        tv_1_all_n = 0.0
        u1 = vt1 = None

    if symmetrize:
        if nz2:
            u2, s2_c, vt2 = _svd_clean(x2_u)
            z2_21 = u2[:, :n_comp] * s2_c[:n_comp][None, :]
            z1_21 = x1_u @ vt2[:n_comp].T
            sv_21_n = np.sum(z2_21 * z1_21, axis=0) / float(dof) if nz1 else np.zeros(n_comp, dtype=np.float64)
            tv_2_n = (s2_c[:n_comp] ** 2) / float(dof)
            tv_2_all_n = float(np.sum(s2_c ** 2)) / float(dof)
        else:
            sv_21_n = np.zeros(n_comp, dtype=np.float64)
            tv_2_n = np.zeros(n_comp, dtype=np.float64)
            tv_2_all_n = 0.0

        # Scale all terms relative to max(s1, s2) in log space so disparate half scales never underflow
        log10_ref = max(log10_s1, log10_s2)
        w1 = float(10.0 ** (log10_s1 - log10_ref)) if (nz1 and log10_s1 - log10_ref > -320.0) else 0.0
        w2 = float(10.0 ** (log10_s2 - log10_ref)) if (nz2 and log10_s2 - log10_ref > -320.0) else 0.0
        sv_u_raw = 0.5 * (sv_12_n + sv_21_n)
        sv_u = sv_u_raw * (w1 * w2)
        tv_u = 0.5 * (tv_1_n * (w1 * w1) + tv_2_n * (w2 * w2))
        total_var_all_u = 0.5 * (tv_1_all_n * (w1 * w1) + tv_2_all_n * (w2 * w2))
        shared_var_all_u = (float(np.sum(x1_u * x2_u)) / float(dof)) * (w1 * w2) if (nz1 and nz2) else 0.0
        log10_sv_scale = (log10_s1 + log10_s2) if (nz1 and nz2) else 0.0
        log10_tv_scale = 2.0 * log10_ref
        components: Optional[np.ndarray] = None
    else:
        assert u1 is not None and vt1 is not None
        # Compute dimensionless power-law/PR on unscaled sv_12_n (invariant to extreme s2/s1 ratio!)
        sv_u_raw = sv_12_n
        tv_u = tv_1_n
        total_var_all_u = tv_1_all_n
        log10_sv_scale = (log10_s1 + log10_s2) if nz2 else 0.0
        log10_tv_scale = 2.0 * log10_s1
        # Ratio of sv to tv_1 is s2 / s1
        ratio_log = (log10_s2 - log10_s1) if nz2 else float("-inf")
        if nz2 and ratio_log > 308.0:
            ratio_fac = float("inf")
        elif nz2 and ratio_log < -324.0:
            ratio_fac = 0.0
        elif nz2:
            ratio_fac = float(10.0 ** ratio_log)
        else:
            ratio_fac = 0.0
        with np.errstate(over="ignore", under="ignore", invalid="ignore"):
            sv_u = np.where(sv_12_n == 0.0, 0.0, sv_12_n * ratio_fac)
            shared_raw = float(np.sum(x1_u * x2_u)) / float(dof) if nz2 else 0.0
            shared_var_all_u = 0.0 if shared_raw == 0.0 else float(shared_raw * ratio_fac)
        vt_pinned, _ = pin_signs_fn(vt1[:n_comp], u1[:, :n_comp])
        components = vt_pinned

    if not math.isfinite(total_var_all_u) or total_var_all_u <= 0.0:
        return _degenerate_result(n_comp)

    sig_frac = float(shared_var_all_u / total_var_all_u)
    sv_ratio = np.where(sv_u == 0.0, 0.0, sv_u / total_var_all_u)

    # Participation ratio and power-law exponent are computed on sv_u_raw (exact even if s2/s1 = 1e-200!)
    pr_shared = _participation_ratio(sv_u_raw) if (nz1 and nz2) else float("nan")
    pr_raw = _participation_ratio(tv_u)
    if nz1 and nz2:
        alpha, intercept, r2, n_fit = _fit_power_law(sv_u_raw, fit_range, log10_sv_scale)
    else:
        alpha = intercept = r2 = float("nan")
        n_fit = 0

    sv_out = _safe_scale_variance(sv_u_raw, log10_sv_scale) if (nz1 and nz2) else np.zeros(n_comp, dtype=np.float64)
    tv_out = _safe_scale_variance(tv_u, log10_tv_scale)

    return {
        "shared_variance": sv_out,
        "total_variance": tv_out,
        "shared_variance_ratio": sv_ratio,
        "signal_variance_fraction": sig_frac,
        "participation_ratio": pr_shared,
        "raw_participation_ratio": pr_raw,
        "power_law_exponent": alpha,
        "power_law_intercept": intercept,
        "power_law_r2": r2,
        "n_fit_components": n_fit,
        "components": components,
        "is_degenerate": False,
    }
