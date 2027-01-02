"""Private computational helpers for :func:`jnwb.decoding.temporal_response_function`.

Implements cross-validated ridge-regularized Multivariate Temporal Response
Functions (mTRF) for forward encoding and backward decoding using valid-slice
lag matrices (no zero-padding, no cross-trial wrapping), thin-SVD ridge
regularization, and surrogate inference reusing precomputed fold SVDs.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np

from ._crossnobis import _contains_masked_element, _validate_labels_1d
from ._rsa_ceiling import _contains_bool_element, _is_dataframe_like
from ._spread import is_constant, r_squared
from .connectivity._cca import _check_nonbool_int
from .permutation import _count_at_least_as_extreme, _p_from_count
from .statistics import fdr_correct

__all__ = [
    "_compute_trf",
    "_validate_trf_inputs",
]

_DEFAULT_ALPHAS = tuple(float(a) for a in np.logspace(-2.0, 6.0, 9))
_MAX_PY_INT_FLOAT = 10**308


def _is_pandas_like(obj: Any) -> bool:
    """Reject pandas DataFrame / Series objects without importing pandas."""
    if _is_dataframe_like(obj):
        return True
    mod = type(obj).__module__
    return (mod == "pandas" or mod.startswith("pandas.")) and hasattr(obj, "index") and hasattr(obj, "iloc")


def _check_finite_float(val: Any, name: str, func_name: str, *, positive: bool = False) -> float:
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


def _validate_signal_array(arr_in: Any, name: str, func_name: str) -> tuple[np.ndarray, int]:
    """Validate 1-D (T,), 2-D (T, F), or 3-D (R, T, F) real finite array.

    Returns ``(arr_3d, orig_ndim)``.
    """
    if (
        isinstance(arr_in, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(arr_in)
        or _is_pandas_like(arr_in)
    ):
        raise ValueError(
            f"{func_name}: {name} must be a real numeric 1-D, 2-D, or 3-D array; "
            f"got {type(arr_in).__name__}."
        )
    if _contains_bool_element(arr_in):
        raise ValueError(f"{func_name}: {name} must be real numeric, not boolean.")
    try:
        arr = np.asarray(arr_in)
    except Exception as exc:
        raise ValueError(f"{func_name}: {name} must be a real numeric array.") from exc
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(f"{func_name}: {name} must be real numeric; got dtype {arr.dtype}.")
    if arr.ndim not in (1, 2, 3):
        raise ValueError(
            f"{func_name}: {name} must be 1-D (n_samples,), 2-D (n_samples, n_features), or "
            f"3-D (n_trials, n_samples, n_features); got shape {arr.shape}."
        )
    out = np.asarray(arr, dtype=np.float64)
    if not np.all(np.isfinite(out)):
        raise ValueError(
            f"{func_name}: {name} contains {int(np.sum(~np.isfinite(out)))} non-finite value(s)."
        )
    if any(dim < 1 for dim in out.shape):
        raise ValueError(f"{func_name}: {name} must have non-empty dimensions; got {out.shape}.")
    if out.ndim == 1:
        return out[np.newaxis, :, np.newaxis].copy(), 1
    if out.ndim == 2:
        return out[np.newaxis, :, :].copy(), 2
    return out.copy(), 3


def _safe_shift_scale_2d(
    mat: np.ndarray, *, standardize: bool, col_max_scale: bool = False
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Compute overflow-safe, Sterbenz-preserving shift/scale on 2-D ``(N, P)``.

    Returns ``(anchor, cshift, scale, col_const, scaled_mat)`` such that
    ``scaled_mat[:, j] = ((mat[:, j] - anchor[j]) - cshift[j]) / scale[j]``
    for non-constant columns and ``0.0`` for constant columns (with
    ``anchor[col_const] = mat[0, col_const]`` so constant-target intercepts
    remain exact). Keeping ``anchor`` separate from ``cshift`` prevents adding
    a large baseline (e.g. ``1e8``) to a tiny mean offset (e.g. ``1e-8``).
    """
    n_cols = int(mat.shape[1])
    col_const = np.asarray(is_constant(mat, axis=0), dtype=bool)
    anchor = np.zeros(n_cols, dtype=np.float64)
    cshift = np.zeros(n_cols, dtype=np.float64)
    scale = np.ones(n_cols, dtype=np.float64)
    scaled = np.zeros_like(mat, dtype=np.float64)

    if np.any(col_const):
        anchor[col_const] = mat[0, col_const]

    active = np.flatnonzero(~col_const)
    if active.size == 0:
        return anchor, cshift, scale, col_const, scaled

    sub = mat[:, active]
    hi = np.max(sub, axis=0)
    lo = np.min(sub, axis=0)
    with np.errstate(over="ignore", invalid="ignore"):
        spans = hi - lo
    finite_span = np.isfinite(spans)

    anc_act = np.zeros(active.size, dtype=np.float64)
    csh_act = np.zeros(active.size, dtype=np.float64)
    u_centered = np.empty_like(sub, dtype=np.float64)
    col_pre = np.ones(active.size, dtype=np.float64)

    if np.any(finite_span):
        idx_f = np.flatnonzero(finite_span)
        ref_f = sub[0, idx_f]
        diff_f = sub[:, idx_f] - ref_f[np.newaxis, :]
        max_abs_f = np.max(np.abs(diff_f), axis=0)
        pre_f = np.where(max_abs_f > 0.0, max_abs_f, 1.0)
        u_f = diff_f / pre_f[np.newaxis, :]
        mu_u = np.mean(u_f, axis=0)
        u_centered[:, idx_f] = u_f - mu_u[np.newaxis, :]
        anc_act[idx_f] = ref_f
        csh_act[idx_f] = mu_u * pre_f
        col_pre[idx_f] = pre_f

    if np.any(~finite_span):
        idx_o = np.flatnonzero(~finite_span)
        max_abs_o = np.max(np.abs(sub[:, idx_o]), axis=0)
        pre_o = np.where(max_abs_o > 0.0, max_abs_o, 1.0)
        u_o = sub[:, idx_o] / pre_o[np.newaxis, :]
        mu_u = np.mean(u_o, axis=0)
        u_centered[:, idx_o] = u_o - mu_u[np.newaxis, :]
        anc_act[idx_o] = 0.0
        csh_act[idx_o] = mu_u * pre_o
        col_pre[idx_o] = pre_o

    anchor[active] = anc_act
    cshift[active] = csh_act

    if standardize:
        s_u = np.std(u_centered, axis=0, ddof=0)
        s_u_ok = np.where(s_u > 0.0, s_u, 1.0)
        sc_out = col_pre * s_u_ok
        # Guard against subnormal underflow of col_pre * s_u_ok.
        sub_zero = sc_out <= 0.0
        if np.any(sub_zero):
            sc_out[sub_zero] = col_pre[sub_zero]
            s_u_ok[sub_zero] = 1.0
        scaled[:, active] = u_centered / s_u_ok[np.newaxis, :]
        scale[active] = sc_out
    elif col_max_scale:
        # Scale each non-constant target column independently so ridge decouples cleanly
        # without cross-channel underflow (e.g., 1e200 beside 1e-200).
        col_u_max = np.max(np.abs(u_centered), axis=0)
        u_ok = np.where(col_u_max > 0.0, col_u_max, 1.0)
        sc_out = col_pre * u_ok
        sub_zero = sc_out <= 0.0
        if np.any(sub_zero):
            sc_out[sub_zero] = col_pre[sub_zero]
            u_ok[sub_zero] = 1.0
        scaled[:, active] = u_centered / u_ok[np.newaxis, :]
        scale[active] = sc_out
    else:
        if np.all(finite_span):
            g_max = float(np.max(col_pre * np.max(np.abs(u_centered), axis=0)))
            if g_max > 1e100 or (0.0 < g_max < 1e-100):
                scaled[:, active] = u_centered * (col_pre / g_max)[np.newaxis, :]
                scale[active] = g_max
            else:
                scaled[:, active] = u_centered * col_pre[np.newaxis, :]
                scale[active] = 1.0
        else:
            g_pre = float(np.max(col_pre))
            scaled[:, active] = u_centered * (col_pre / g_pre)[np.newaxis, :]
            scale[active] = g_pre

    return anchor, cshift, scale, col_const, scaled


def _apply_shift_scale_2d(
    mat: np.ndarray,
    anchor: np.ndarray,
    cshift: np.ndarray,
    scale: np.ndarray,
    col_const: np.ndarray,
) -> np.ndarray:
    """Apply precomputed training anchor/cshift/scale columnwise safely."""
    out = np.zeros_like(mat, dtype=np.float64)
    active = np.flatnonzero(~col_const)
    if active.size == 0:
        return out
    sub = mat[:, active]
    an = anchor[active][np.newaxis, :]
    cs = cshift[active][np.newaxis, :]
    sc = scale[active][np.newaxis, :]
    with np.errstate(over="ignore", invalid="ignore"):
        diff = (sub - an) - cs
    col_ok = np.all(np.isfinite(diff), axis=0) & np.isfinite(scale[active])
    if np.any(col_ok):
        idx = np.flatnonzero(col_ok)
        out[:, active[idx]] = diff[:, idx] / sc[:, idx]
    if np.any(~col_ok):
        idx = np.flatnonzero(~col_ok)
        out[:, active[idx]] = ((sub[:, idx] / sc[:, idx]) - (an[:, idx] / sc[:, idx])) - (
            cs[:, idx] / sc[:, idx]
        )
    return out


def _safe_pearson_r_cols(y_true: np.ndarray, y_pred: np.ndarray) -> np.ndarray:
    """Exact columnwise Pearson r returning NaN when either column is constant."""
    n_out = int(y_true.shape[1])
    out = np.full(n_out, np.nan, dtype=np.float64)
    c_t = np.asarray(is_constant(y_true, axis=0), dtype=bool)
    c_p = np.asarray(is_constant(y_pred, axis=0), dtype=bool)
    for j in range(n_out):
        if c_t[j] or c_p[j]:
            continue
        yt = y_true[:, j]
        yp = y_pred[:, j]
        yt_c = yt - float(np.mean(yt))
        yp_c = yp - float(np.mean(yp))
        s_t = float(np.max(np.abs(yt_c)))
        s_p = float(np.max(np.abs(yp_c)))
        if s_t == 0.0 or s_p == 0.0:
            continue
        u_t = yt_c / s_t
        u_p = yp_c / s_p
        denom = math.sqrt(float(np.sum(u_t * u_t)) * float(np.sum(u_p * u_p)))
        if denom > 0.0 and math.isfinite(denom):
            out[j] = float(np.clip(float(np.sum(u_t * u_p)) / denom, -1.0, 1.0))
    return out


def _safe_r2_cols(y_true: np.ndarray, y_pred: np.ndarray) -> np.ndarray:
    """Exact columnwise R^2 using :func:`jnwb._spread.r_squared`."""
    n_out = int(y_true.shape[1])
    out = np.full(n_out, np.nan, dtype=np.float64)
    c_t = np.asarray(is_constant(y_true, axis=0), dtype=bool)
    for j in range(n_out):
        if c_t[j]:
            continue
        yt = y_true[:, j]
        yp = y_pred[:, j]
        yc = yt - float(np.mean(yt))
        res = yt - yp
        s = max(float(np.max(np.abs(yc))), float(np.max(np.abs(res))))
        if s == 0.0 or not math.isfinite(s):
            continue
        ss_tot = float(np.sum((yc / s) ** 2))
        ss_res = float(np.sum((res / s) ** 2))
        out[j] = float(r_squared(ss_res, ss_tot))
    return out


def _build_lag_design(
    x_3d: np.ndarray,
    lags_samples: np.ndarray,
    t_start: int,
    t_stop: int,
    direction: str,
) -> np.ndarray:
    """Build valid-slice design tensor ``(n_trials, n_valid, n_in * n_lags)``."""
    n_trials, _, n_in = x_3d.shape
    n_valid = t_stop - t_start
    n_lags = int(lags_samples.size)
    z = np.empty((n_trials, n_valid, n_in, n_lags), dtype=np.float64)
    for k_idx, k in enumerate(lags_samples):
        ki = int(k)
        if direction == "forward":
            z[:, :, :, k_idx] = x_3d[:, t_start - ki : t_stop - ki, :]
        else:
            z[:, :, :, k_idx] = x_3d[:, t_start + ki : t_stop + ki, :]
    return z.reshape(n_trials, n_valid, n_in * n_lags)


def _validate_trf_alphas(alphas: Any, func_name: str) -> np.ndarray:
    """Validate and deduplicate candidate positive ridge penalties."""
    if alphas is None:
        return np.asarray(_DEFAULT_ALPHAS, dtype=np.float64)
    if (
        isinstance(alphas, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(alphas)
        or _is_pandas_like(alphas)
        or _contains_bool_element(alphas)
    ):
        raise ValueError(f"{func_name}: alphas must be a 1-D sequence of positive floats.")
    try:
        a_raw = np.asarray(alphas)
    except Exception as exc:
        raise ValueError(f"{func_name}: alphas must be numeric.") from exc
    if a_raw.ndim != 1 or a_raw.size == 0:
        raise ValueError(f"{func_name}: alphas must be a non-empty 1-D sequence.")
    if a_raw.dtype == np.bool_ or np.iscomplexobj(a_raw) or not np.issubdtype(
        a_raw.dtype, np.number
    ):
        raise ValueError(f"{func_name}: alphas must be real numeric; got {a_raw.dtype}.")
    alpha_arr = np.unique(np.asarray(a_raw, dtype=np.float64))
    if not np.all(np.isfinite(alpha_arr)) or np.any(alpha_arr <= 0.0):
        raise ValueError(f"{func_name}: all alphas must be finite and strictly positive.")
    return alpha_arr


def _validate_trf_inputs(
    stimulus: Any,
    response: Any,
    *,
    fs: Any,
    lag_window_s: Any,
    direction: Any,
    alphas: Any,
    n_folds: Any,
    groups: Any,
    standardize: Any,
    null_method: Any,
    n_surrogates: Any,
    func_name: str,
) -> dict[str, Any]:
    """Validate all inputs and hyperparameters for :func:`temporal_response_function`."""
    stim_3d, stim_ndim = _validate_signal_array(stimulus, "stimulus", func_name)
    resp_3d, resp_ndim = _validate_signal_array(response, "response", func_name)
    if (stim_ndim == 3) != (resp_ndim == 3):
        raise ValueError(
            f"{func_name}: stimulus and response must both be 3-D (trialled) or both be "
            f"1-D/2-D (continuous); got ndim {stim_ndim} and {resp_ndim}."
        )
    if stim_3d.shape[0] != resp_3d.shape[0] or stim_3d.shape[1] != resp_3d.shape[1]:
        raise ValueError(
            f"{func_name}: stimulus and response must share n_trials and n_samples; "
            f"got {stim_3d.shape[:2]} and {resp_3d.shape[:2]}."
        )
    n_trials = int(stim_3d.shape[0])
    n_samples = int(stim_3d.shape[1])

    fs_f = _check_finite_float(fs, "fs", func_name, positive=True)
    if isinstance(lag_window_s, (str, bytes, dict, set, frozenset)) or not isinstance(
        lag_window_s, (Sequence, np.ndarray)
    ):
        raise ValueError(f"{func_name}: lag_window_s must be a (tmin_s, tmax_s) pair.")
    if isinstance(lag_window_s, np.ndarray) and lag_window_s.ndim != 1:
        raise ValueError(f"{func_name}: lag_window_s must be 1-D of length 2.")
    if len(lag_window_s) != 2:
        raise ValueError(
            f"{func_name}: lag_window_s must have length 2; got {len(lag_window_s)}."
        )
    tmin_s = _check_finite_float(lag_window_s[0], "lag_window_s[0]", func_name)
    tmax_s = _check_finite_float(lag_window_s[1], "lag_window_s[1]", func_name)
    if tmin_s > tmax_s:
        raise ValueError(
            f"{func_name}: lag_window_s must satisfy tmin_s <= tmax_s; "
            f"got ({tmin_s:g}, {tmax_s:g})."
        )
    with np.errstate(over="ignore"):
        lmin_raw = tmin_s * fs_f
        lmax_raw = tmax_s * fs_f
    if not (math.isfinite(lmin_raw) and math.isfinite(lmax_raw)):
        raise ValueError(f"{func_name}: lag_window_s * fs overflows float64.")
    lag_min = round(lmin_raw)
    lag_max = round(lmax_raw)
    if lag_min > lag_max:
        raise ValueError(f"{func_name}: rounded lag range is empty ({lag_min} > {lag_max}).")

    if not isinstance(direction, str) or direction not in ("forward", "backward"):
        raise ValueError(
            f"{func_name}: direction must be 'forward' or 'backward'; got {direction!r}."
        )

    if direction == "forward":
        t_start = max(0, lag_max)
        t_stop = min(n_samples, n_samples + lag_min)
    else:
        t_start = max(0, -lag_min)
        t_stop = min(n_samples, n_samples - lag_max)
    n_valid = t_stop - t_start
    if n_valid < 2:
        raise ValueError(
            f"{func_name}: valid cropped window has {n_valid} sample(s) (need >= 2) for "
            f"n_samples={n_samples} and lag range [{lag_min}, {lag_max}]."
        )

    n_folds_i = _check_nonbool_int(n_folds, "n_folds", 2, func_name)

    alpha_arr = _validate_trf_alphas(alphas, func_name)

    if not isinstance(standardize, bool):
        raise ValueError(
            f"{func_name}: standardize must be an exact Python bool; got {standardize!r}."
        )

    if not isinstance(null_method, str) or null_method not in ("trial_shuffle", "circular_shift"):
        raise ValueError(
            f"{func_name}: null_method must be 'trial_shuffle' or 'circular_shift'; "
            f"got {null_method!r}."
        )
    if null_method == "trial_shuffle" and n_trials < 2:
        raise ValueError(
            f"{func_name}: null_method='trial_shuffle' requires 3-D input with n_trials >= 2."
        )
    n_surr_i = _check_nonbool_int(n_surrogates, "n_surrogates", 0, func_name)

    if groups is not None:
        if n_trials < 2:
            raise ValueError(f"{func_name}: groups requires 3-D input with n_trials >= 2.")
        unique_g, g_codes = _validate_labels_1d(groups, n_trials, "groups", func_name)
        n_groups = len(unique_g)
        if n_folds_i > n_groups:
            raise ValueError(
                f"{func_name}: n_folds={n_folds_i} exceeds number of unique groups ({n_groups})."
            )
        if null_method == "trial_shuffle" and n_surr_i > 0:
            _, g_counts = np.unique(g_codes, return_counts=True)
            if int(np.max(g_counts)) < 2:
                raise ValueError(
                    f"{func_name}: null_method='trial_shuffle' with groups requires at least "
                    "one group with >= 2 trials for within-group permutation."
                )
        group_ids = g_codes
    else:
        group_ids = None
        if n_trials >= 2 and n_folds_i > n_trials:
            raise ValueError(
                f"{func_name}: n_folds={n_folds_i} exceeds n_trials={n_trials}."
            )
        if n_trials == 1 and n_valid < 2 * n_folds_i:
            raise ValueError(
                f"{func_name}: continuous input has {n_valid} valid samples; "
                f"need >= {2 * n_folds_i} for n_folds={n_folds_i}."
            )

    lags_samples = np.arange(lag_min, lag_max + 1, dtype=np.int64)
    lags_s = lags_samples.astype(np.float64) / fs_f

    return {
        "stim_3d": stim_3d,
        "resp_3d": resp_3d,
        "fs": fs_f,
        "lag_window_s": (tmin_s, tmax_s),
        "lags_samples": lags_samples,
        "lags_s": lags_s,
        "t_start": t_start,
        "t_stop": t_stop,
        "n_trials": n_trials,
        "n_samples": n_samples,
        "n_valid": n_valid,
        "direction": direction,
        "alphas": alpha_arr,
        "n_folds": n_folds_i,
        "group_ids": group_ids,
        "standardize": standardize,
        "null_method": null_method,
        "n_surrogates": n_surr_i,
    }


def _make_fold_row_indices(
    n_trials: int, n_valid: int, n_folds: int, group_ids: np.ndarray | None
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Return list of ``(tr_row_idx, va_row_idx)`` into flattened ``(n_trials * n_valid,)``."""
    n_rows = n_trials * n_valid
    all_rows = np.arange(n_rows, dtype=np.int64)
    if n_trials == 1:
        blocks = np.array_split(all_rows, n_folds)
        return [(np.setdiff1d(all_rows, va, assume_unique=True), va) for va in blocks]
    if group_ids is not None:
        uniq = np.unique(group_ids)
        g_blocks = np.array_split(uniq, n_folds)
        folds = []
        for gb in g_blocks:
            va_trials = np.flatnonzero(np.isin(group_ids, gb))
            tr_trials = np.flatnonzero(~np.isin(group_ids, gb))
            va_idx = np.concatenate([np.arange(r * n_valid, (r + 1) * n_valid) for r in va_trials])
            tr_idx = np.concatenate([np.arange(r * n_valid, (r + 1) * n_valid) for r in tr_trials])
            folds.append((tr_idx, va_idx))
        return folds
    t_blocks = np.array_split(np.arange(n_trials, dtype=np.int64), n_folds)
    folds = []
    for tb in t_blocks:
        va_mask = np.zeros(n_trials, dtype=bool)
        va_mask[tb] = True
        va_trials = np.flatnonzero(va_mask)
        tr_trials = np.flatnonzero(~va_mask)
        va_idx = np.concatenate([np.arange(r * n_valid, (r + 1) * n_valid) for r in va_trials])
        tr_idx = np.concatenate([np.arange(r * n_valid, (r + 1) * n_valid) for r in tr_trials])
        folds.append((tr_idx, va_idx))
    return folds


def _degenerate_trf_result(
    cfg: dict[str, Any],
    *,
    n_in: int,
    n_out: int,
    n_const_pred: int,
    n_const_targ: int,
    reason: str,
    seed_entropy: int,
    checked_class: str | None,
) -> dict[str, Any]:
    n_lags = int(cfg["lags_samples"].size)
    return {
        "weights": np.zeros((n_in, n_lags, n_out), dtype=np.float64),
        "intercept": np.zeros(n_out, dtype=np.float64),
        "lags_s": cfg["lags_s"],
        "lags_samples": cfg["lags_samples"],
        "best_alpha": float(cfg["alphas"][-1]),
        "alphas": cfg["alphas"],
        "alpha_cv_r": np.full(cfg["alphas"].size, np.nan, dtype=np.float64),
        "cv_r": np.full(n_out, np.nan, dtype=np.float64),
        "cv_r2": np.full(n_out, np.nan, dtype=np.float64),
        "mean_cv_r": math.nan,
        "mean_cv_r2": math.nan,
        "p_value": None,
        "z_score": None,
        "surrogate_r_mean": None,
        "surrogate_r_std": None,
        "output_p_values": None,
        "output_q_values": None,
        "direction": cfg["direction"],
        "n_trials": cfg["n_trials"],
        "n_valid_samples": cfg["n_valid"],
        "n_input_features": n_in,
        "n_output_features": n_out,
        "is_degenerate": True,
        "seed_entropy": int(seed_entropy),
        "params": {
            "fs": cfg["fs"],
            "lag_window_s": list(cfg["lag_window_s"]),
            "direction": cfg["direction"],
            "n_folds": cfg["n_folds"],
            "standardize": cfg["standardize"],
            "null_method": cfg["null_method"],
            "n_surrogates": cfg["n_surrogates"],
            "surrogate_scheme": cfg["null_method"],
            "surrogate_seed_entropy": int(seed_entropy),
            "signal_class": checked_class,
        },
        "diagnostics": {
            "reason": reason,
            "n_valid_surrogates": 0,
            "t_start": cfg["t_start"],
            "t_stop": cfg["t_stop"],
            "n_constant_predictor_cols": int(n_const_pred),
            "n_constant_target_cols": int(n_const_targ),
            "fixed_alpha_surrogates": True,
        },
    }


def _safe_dot_nonzero(vec: np.ndarray, mat: np.ndarray) -> np.ndarray:
    """Compute ``vec @ mat`` ignoring exact zero entries of ``vec`` against ``inf``."""
    n_out = int(mat.shape[1])
    out = np.zeros(n_out, dtype=np.float64)
    nz = np.flatnonzero(vec != 0.0)
    if nz.size == 0:
        return out
    with np.errstate(over="ignore", invalid="ignore"):
        out = vec[nz] @ mat[nz, :]
    return out


def _run_trf_surrogates(
    *,
    y_3d: np.ndarray,
    y_s_all: np.ndarray,
    y_ganc: np.ndarray,
    y_gcsh: np.ndarray,
    y_gscale: np.ndarray,
    y_gconst: np.ndarray,
    fold_svds: list[Any],
    best_alpha: float,
    cv_r: np.ndarray,
    mean_cv_r: float,
    n_trials: int,
    n_samples: int,
    n_valid: int,
    t_start: int,
    t_stop: int,
    n_out: int,
    n_surr: int,
    null_method: str,
    group_ids: np.ndarray | None,
    gen: np.random.Generator,
) -> tuple[
    float | None,
    float | None,
    float | None,
    float | None,
    np.ndarray | None,
    np.ndarray | None,
    int,
    bool,
]:
    """Run fixed-alpha within-group trial-shuffle or circular-shift surrogates."""
    p_value: float | None = None
    z_score: float | None = None
    surr_r_mean: float | None = None
    surr_r_std: float | None = None
    output_p_values: np.ndarray | None = None
    output_q_values: np.ndarray | None = None
    n_valid_surr = 0

    group_trial_indices = None
    if group_ids is not None and null_method == "trial_shuffle":
        group_trial_indices = [np.flatnonzero(group_ids == g) for g in np.unique(group_ids)]
    within_group = bool(group_trial_indices is not None)

    if not (n_surr > 0 and math.isfinite(mean_cv_r)):
        return (
            p_value, z_score, surr_r_mean, surr_r_std,
            output_p_values, output_q_values, n_valid_surr, within_group,
        )

    # Scale full-trial Y for circular shift without wrapping across trials.
    y_3d_s_raw = _apply_shift_scale_2d(
        y_3d.reshape(n_trials * n_samples, n_out), y_ganc, y_gcsh, y_gscale, y_gconst
    ).reshape(n_trials, n_samples, n_out)
    fold_a_va = [
        (tr_idx, va_idx, u_mat.T, z_va_v * (s_vec / (s_vec * s_vec + best_alpha))[np.newaxis, :])
        for tr_idx, va_idx, u_mat, s_vec, z_va_v in fold_svds
    ]
    surr_mean_r = np.full(n_surr, np.nan, dtype=np.float64)
    surr_out_r = np.full((n_surr, n_out), np.nan, dtype=np.float64)
    y_oof_b = np.empty_like(y_s_all)

    for b in range(n_surr):
        if null_method == "trial_shuffle":
            if group_trial_indices is not None:
                perm = np.arange(n_trials, dtype=np.int64)
                for g_idx in group_trial_indices:
                    if g_idx.size > 1:
                        perm[g_idx] = g_idx[gen.permutation(g_idx.size)]
            else:
                perm = gen.permutation(n_trials)
            y_b = y_3d_s_raw[perm, t_start:t_stop, :].reshape(n_trials * n_valid, n_out)
        else:
            shifts = gen.integers(1, n_samples, size=n_trials)
            y_shift = np.empty((n_trials, n_valid, n_out), dtype=np.float64)
            for r in range(n_trials):
                rolled = np.roll(y_3d_s_raw[r], int(shifts[r]), axis=0)
                y_shift[r] = rolled[t_start:t_stop]
            y_b = y_shift.reshape(n_trials * n_valid, n_out)

        for tr_idx, va_idx, ut_mat, a_va in fold_a_va:
            yt_b = y_b[tr_idx]
            ym_b = np.mean(yt_b, axis=0)
            y_oof_b[va_idx] = ym_b[np.newaxis, :] + a_va @ (ut_mat @ (yt_b - ym_b[np.newaxis, :]))

        rb = _safe_pearson_r_cols(y_b, y_oof_b)
        surr_out_r[b] = rb
        frb = rb[np.isfinite(rb)]
        if frb.size > 0:
            surr_mean_r[b] = float(np.mean(frb))

    fin_s = surr_mean_r[np.isfinite(surr_mean_r)]
    n_valid_surr = int(fin_s.size)
    if n_valid_surr > 0:
        surr_r_mean = float(np.mean(fin_s))
        if n_valid_surr >= 2 and not is_constant(fin_s):
            surr_r_std = float(np.std(fin_s, ddof=1))
            z_score = (
                float((mean_cv_r - surr_r_mean) / surr_r_std) if surr_r_std > 0.0 else math.nan
            )
        else:
            surr_r_std = math.nan
            z_score = math.nan
        cnt = _count_at_least_as_extreme(fin_s, mean_cv_r, "greater")
        p_value = float(_p_from_count(cnt, n_valid_surr, "greater"))

    op = np.full(n_out, np.nan, dtype=np.float64)
    for j in range(n_out):
        if not math.isfinite(cv_r[j]):
            continue
        fj = surr_out_r[:, j]
        fj = fj[np.isfinite(fj)]
        if fj.size > 0:
            cj = _count_at_least_as_extreme(fj, float(cv_r[j]), "greater")
            op[j] = float(_p_from_count(cj, int(fj.size), "greater"))
    output_p_values = op
    oq = np.full(n_out, np.nan, dtype=np.float64)
    fin_op = np.isfinite(op)
    if np.any(fin_op):
        oq[fin_op] = np.asarray(fdr_correct(op[fin_op], method="bh"), dtype=np.float64)
    output_q_values = oq

    return (
        p_value, z_score, surr_r_mean, surr_r_std,
        output_p_values, output_q_values, n_valid_surr, within_group,
    )


def _compute_trf(
    cfg: dict[str, Any],
    *,
    gen: np.random.Generator,
    seed_entropy: int,
    checked_class: str | None,
) -> dict[str, Any]:
    """Run SVD-accelerated CV mTRF fit and optional surrogate inference."""
    if cfg["direction"] == "forward":
        x_3d, y_3d = cfg["stim_3d"], cfg["resp_3d"]
    else:
        x_3d, y_3d = cfg["resp_3d"], cfg["stim_3d"]

    n_trials = int(cfg["n_trials"])
    n_samples = int(cfg["n_samples"])
    n_valid = int(cfg["n_valid"])
    t_start = int(cfg["t_start"])
    t_stop = int(cfg["t_stop"])
    n_in = int(x_3d.shape[2])
    n_out = int(y_3d.shape[2])
    lags_samples = cfg["lags_samples"]
    n_lags = int(lags_samples.size)
    alphas = cfg["alphas"]
    n_alphas = int(alphas.size)
    standardize = bool(cfg["standardize"])
    group_ids = cfg["group_ids"]

    z_3d = _build_lag_design(x_3d, lags_samples, t_start, t_stop, cfg["direction"])
    z_flat = z_3d.reshape(n_trials * n_valid, n_in * n_lags)
    y_flat = y_3d[:, t_start:t_stop, :].reshape(n_trials * n_valid, n_out)

    z_const_all = np.asarray(is_constant(z_flat, axis=0), dtype=bool)
    y_const_all = np.asarray(is_constant(y_flat, axis=0), dtype=bool)
    if bool(np.all(z_const_all)):
        return _degenerate_trf_result(
            cfg, n_in=n_in, n_out=n_out,
            n_const_pred=int(np.sum(z_const_all)), n_const_targ=int(np.sum(y_const_all)),
            reason="constant_predictor", seed_entropy=seed_entropy, checked_class=checked_class,
        )
    if bool(np.all(y_const_all)):
        return _degenerate_trf_result(
            cfg, n_in=n_in, n_out=n_out,
            n_const_pred=int(np.sum(z_const_all)), n_const_targ=int(np.sum(y_const_all)),
            reason="constant_target", seed_entropy=seed_entropy, checked_class=checked_class,
        )

    # Scale each non-constant target column independently so ridge decouples cleanly
    # without cross-channel underflow (e.g., 1e200 beside 1e-200).
    y_ganc, y_gcsh, y_gscale, y_gconst, y_s_all = _safe_shift_scale_2d(
        y_flat, standardize=False, col_max_scale=True
    )
    folds = _make_fold_row_indices(n_trials, n_valid, cfg["n_folds"], group_ids)

    # Precompute fold SVDs once and reuse across all alphas and surrogate draws.
    fold_svds = []
    for tr_idx, va_idx in folds:
        z_an, z_cs, z_sc, z_co, z_tr_s = _safe_shift_scale_2d(
            z_flat[tr_idx], standardize=standardize
        )
        z_va_s = _apply_shift_scale_2d(z_flat[va_idx], z_an, z_cs, z_sc, z_co)
        u_mat, s_vec, vt_mat = np.linalg.svd(z_tr_s, full_matrices=False)
        z_va_v = z_va_s @ vt_mat.T
        fold_svds.append((tr_idx, va_idx, u_mat, s_vec, z_va_v))

    alpha_cv_r = np.full(n_alphas, np.nan, dtype=np.float64)
    best_a_idx = n_alphas - 1
    best_mean_r = -math.inf
    oof_best_s = np.empty_like(y_s_all)
    oof_tmp = np.empty_like(y_s_all)

    for a_idx, alpha in enumerate(alphas):
        a_f = float(alpha)
        for tr_idx, va_idx, u_mat, s_vec, z_va_v in fold_svds:
            y_tr_s = y_s_all[tr_idx]
            y_tr_mu = np.mean(y_tr_s, axis=0)
            y_tr_c = y_tr_s - y_tr_mu[np.newaxis, :]
            filt = s_vec / (s_vec * s_vec + a_f)
            a_va = z_va_v * filt[np.newaxis, :]
            oof_tmp[va_idx] = y_tr_mu[np.newaxis, :] + a_va @ (u_mat.T @ y_tr_c)
        r_cols = _safe_pearson_r_cols(y_s_all, oof_tmp)
        fin_r = r_cols[np.isfinite(r_cols)]
        if fin_r.size > 0:
            mr = float(np.mean(fin_r))
            alpha_cv_r[a_idx] = mr
            # Tie-break: prefer largest alpha (>=).
            if mr >= best_mean_r:
                best_mean_r = mr
                best_a_idx = a_idx
                oof_best_s[:] = oof_tmp

    if not math.isfinite(best_mean_r):
        oof_best_s[:] = oof_tmp

    best_alpha = float(alphas[best_a_idx])
    cv_r = _safe_pearson_r_cols(y_s_all, oof_best_s)
    cv_r2 = _safe_r2_cols(y_s_all, oof_best_s)
    fin_r = cv_r[np.isfinite(cv_r)]
    fin_r2 = cv_r2[np.isfinite(cv_r2)]
    mean_cv_r = float(np.mean(fin_r)) if fin_r.size > 0 else math.nan
    mean_cv_r2 = float(np.mean(fin_r2)) if fin_r2.size > 0 else math.nan

    # Refit final weights and intercept on all valid samples at best_alpha.
    z_an_f, z_cs_f, z_sc_f, z_co_f, z_s_f = _safe_shift_scale_2d(z_flat, standardize=standardize)
    u_f, s_f, vt_f = np.linalg.svd(z_s_f, full_matrices=False)
    filt_f = s_f / (s_f * s_f + best_alpha)
    beta_s = (vt_f.T * filt_f[np.newaxis, :]) @ (u_f.T @ y_s_all)

    # Unscale weights carefully into original units: (beta_s * y_scale) / z_scale.
    beta_orig = np.zeros_like(beta_s)
    z_act = ~z_co_f
    y_act = ~y_gconst
    if np.any(z_act) and np.any(y_act):
        sub_b = beta_s[np.ix_(z_act, y_act)]
        ys = y_gscale[y_act][np.newaxis, :]
        zs = z_sc_f[z_act][:, np.newaxis]
        with np.errstate(over="ignore", invalid="ignore"):
            bo_num = np.where(sub_b != 0.0, sub_b * ys, 0.0)
            bo = bo_num / zs
        beta_orig[np.ix_(z_act, y_act)] = bo

    # Keep anchor and cshift separate and skip zero entries to avoid Sterbenz loss and 0*inf.
    with np.errstate(over="ignore", invalid="ignore"):
        intercept = (y_ganc - _safe_dot_nonzero(z_an_f, beta_orig)) + (
            y_gcsh - _safe_dot_nonzero(z_cs_f, beta_orig)
        )
    weights = beta_orig.reshape(n_in, n_lags, n_out)

    # Surrogate testing at fixed best_alpha reusing precomputed fold SVDs.
    n_surr = int(cfg["n_surrogates"])
    null_method = str(cfg["null_method"])
    (
        p_value,
        z_score,
        surr_r_mean,
        surr_r_std,
        output_p_values,
        output_q_values,
        n_valid_surr,
        within_group_shuffle,
    ) = _run_trf_surrogates(
        y_3d=y_3d,
        y_s_all=y_s_all,
        y_ganc=y_ganc,
        y_gcsh=y_gcsh,
        y_gscale=y_gscale,
        y_gconst=y_gconst,
        fold_svds=fold_svds,
        best_alpha=best_alpha,
        cv_r=cv_r,
        mean_cv_r=mean_cv_r,
        n_trials=n_trials,
        n_samples=n_samples,
        n_valid=n_valid,
        t_start=t_start,
        t_stop=t_stop,
        n_out=n_out,
        n_surr=n_surr,
        null_method=null_method,
        group_ids=group_ids,
        gen=gen,
    )

    return {
        "weights": weights,
        "intercept": intercept,
        "lags_s": cfg["lags_s"],
        "lags_samples": lags_samples,
        "best_alpha": best_alpha,
        "alphas": alphas,
        "alpha_cv_r": alpha_cv_r,
        "cv_r": cv_r,
        "cv_r2": cv_r2,
        "mean_cv_r": mean_cv_r,
        "mean_cv_r2": mean_cv_r2,
        "p_value": p_value,
        "z_score": z_score,
        "surrogate_r_mean": surr_r_mean,
        "surrogate_r_std": surr_r_std,
        "output_p_values": output_p_values,
        "output_q_values": output_q_values,
        "direction": cfg["direction"],
        "n_trials": n_trials,
        "n_valid_samples": n_valid,
        "n_input_features": n_in,
        "n_output_features": n_out,
        "is_degenerate": False,
        "seed_entropy": int(seed_entropy),
        "params": {
            "fs": cfg["fs"],
            "lag_window_s": list(cfg["lag_window_s"]),
            "direction": cfg["direction"],
            "n_folds": cfg["n_folds"],
            "standardize": standardize,
            "null_method": null_method,
            "n_surrogates": n_surr,
            "surrogate_scheme": null_method,
            "surrogate_seed_entropy": int(seed_entropy),
            "signal_class": checked_class,
        },
        "diagnostics": {
            "reason": None,
            "n_valid_surrogates": n_valid_surr,
            "t_start": t_start,
            "t_stop": t_stop,
            "n_constant_predictor_cols": int(np.sum(z_co_f)),
            "n_constant_target_cols": int(np.sum(y_gconst)),
            "fixed_alpha_surrogates": True,
            "within_group_shuffle": within_group_shuffle,
        },
    }
