"""Private computational helpers for :func:`jnwb.decoding.decoder_activation_patterns`.

Implements exact linear backward-to-forward activation pattern transformation
:math:`A = \\Sigma_X W \\Sigma_{\\hat{S}}^{-1}` (Haufe et al., 2014) in
:math:`O(N P K)` time without forming the dense :math:`P \\times P` feature
covariance matrix, alongside feature-to-score correlation patterns,
weight-to-pattern cosine distortion diagnostics, and optional fixed-weight
trial or cluster bootstrap uncertainty intervals.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from ._spread import is_constant, percentile_interval
from ._tgm import _validate_tgm_groups
from .spectral._gp import _contains_bool_element

_NULLSPACE_RTOL = 1e-14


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


def _validate_haufe_arrays(
    X: Any,
    weights: Any,
    func_name: str,
) -> Dict[str, Any]:
    for name, val in (("X", X), ("weights", weights)):
        if _contains_bool_element(val):
            raise ValueError(f"{func_name}: {name} must be real numeric, not boolean.")
    try:
        rx = np.asarray(X)
        rw = np.asarray(weights)
    except ValueError as exc:
        raise ValueError(f"{func_name}: X and weights must be regular numeric arrays.") from exc
    for name, raw in (("X", rx), ("weights", rw)):
        if raw.dtype == np.bool_ or np.iscomplexobj(raw) or not np.issubdtype(raw.dtype, np.number):
            raise ValueError(f"{func_name}: {name} must be real numeric; got dtype {raw.dtype}.")
    ax = np.asarray(rx, dtype=np.float64)
    aw = np.asarray(rw, dtype=np.float64)
    if ax.ndim not in (2, 3):
        raise ValueError(
            f"{func_name}: X must be 2-D (n_trials, n_features) or 3-D "
            f"(n_trials, n_features, n_times); got shape {ax.shape}."
        )
    if ax.shape[0] < 2:
        raise ValueError(f"{func_name}: X must have at least 2 trials; got {ax.shape[0]}.")
    if ax.shape[1] < 1:
        raise ValueError(f"{func_name}: X must have at least 1 feature; got {ax.shape[1]}.")
    if ax.ndim == 3 and ax.shape[2] < 1:
        raise ValueError(f"{func_name}: X must have at least 1 time point; got {ax.shape[2]}.")
    if not np.all(np.isfinite(ax)):
        raise ValueError(f"{func_name}: X contains non-finite values.")
    if not np.all(np.isfinite(aw)):
        raise ValueError(f"{func_name}: weights contains non-finite values.")

    n_trials, n_features = int(ax.shape[0]), int(ax.shape[1])
    w_orig_shape = aw.shape

    if ax.ndim == 2:
        if aw.ndim == 1:
            if aw.shape[0] != n_features:
                raise ValueError(
                    f"{func_name}: 1-D weights length ({aw.shape[0]}) must match "
                    f"X n_features ({n_features})."
                )
            x_3d = ax[:, :, None]
            w_3d = aw[:, None, None]
            squeeze_target, squeeze_time = True, True
        elif aw.ndim == 2:
            if aw.shape[0] != n_features or aw.shape[1] < 1:
                raise ValueError(
                    f"{func_name}: 2-D weights for 2-D X must have shape ({n_features}, n_targets) "
                    f"with n_targets >= 1; got {aw.shape}."
                )
            x_3d = ax[:, :, None]
            w_3d = aw[:, :, None]
            squeeze_target, squeeze_time = False, True
        else:
            raise ValueError(
                f"{func_name}: for 2-D X, weights must be 1-D (n_features,) or "
                f"2-D (n_features, n_targets); got shape {aw.shape}."
            )
    else:
        n_times = int(ax.shape[2])
        if aw.ndim == 2:
            if aw.shape != (n_features, n_times):
                raise ValueError(
                    f"{func_name}: 2-D weights for 3-D X must have shape "
                    f"({n_features}, {n_times}); got {aw.shape}."
                )
            x_3d = ax
            w_3d = aw[:, None, :]
            squeeze_target, squeeze_time = True, False
        elif aw.ndim == 3:
            if aw.shape[0] != n_features or aw.shape[1] < 1 or aw.shape[2] != n_times:
                raise ValueError(
                    f"{func_name}: 3-D weights for 3-D X must have shape "
                    f"({n_features}, n_targets, {n_times}) with n_targets >= 1; got {aw.shape}."
                )
            x_3d = ax
            w_3d = aw
            squeeze_target, squeeze_time = False, False
        else:
            raise ValueError(
                f"{func_name}: for 3-D X, weights must be 2-D (n_features, n_times) or "
                f"3-D (n_features, n_targets, n_times); got shape {aw.shape}."
            )

    return {
        "x_3d": x_3d,
        "w_3d": w_3d,
        "w_orig_shape": w_orig_shape,
        "squeeze_target": squeeze_target,
        "squeeze_time": squeeze_time,
        "n_trials": n_trials,
        "n_features": n_features,
        "n_targets": int(w_3d.shape[1]),
        "n_times": int(w_3d.shape[2]),
    }


def _validate_haufe_options(
    standardize: Any,
    rcond: Any,
    n_bootstrap: Any,
    ci_level: Any,
    groups: Any,
    n_trials: int,
    func_name: str,
) -> Dict[str, Any]:
    if not isinstance(standardize, (bool, np.bool_)):
        raise ValueError(f"{func_name}: standardize must be a bool; got {standardize!r}.")
    rcond_val = _to_finite_float(rcond, "rcond", func_name)
    if not (0.0 <= rcond_val < 1.0):
        raise ValueError(f"{func_name}: rcond must lie in [0, 1); got {rcond!r}.")
    if isinstance(n_bootstrap, (bool, np.bool_)) or not isinstance(n_bootstrap, (int, np.integer)):
        raise ValueError(
            f"{func_name}: n_bootstrap must be a non-negative integer; got {n_bootstrap!r}."
        )
    n_boot = int(n_bootstrap)
    if n_boot < 0:
        raise ValueError(f"{func_name}: n_bootstrap must be >= 0; got {n_bootstrap!r}.")
    ci_val = _to_finite_float(ci_level, "ci_level", func_name)
    if not (0.0 < ci_val < 1.0):
        raise ValueError(f"{func_name}: ci_level must lie strictly inside (0, 1); got {ci_level!r}.")

    group_indices: Optional[List[np.ndarray]] = None
    codes = _validate_tgm_groups(groups, n_trials, func_name)
    if codes is not None:
        n_groups = int(codes.max()) + 1
        if n_boot > 0 and n_groups < 2:
            raise ValueError(
                f"{func_name}: cluster bootstrap with groups requires at least 2 distinct "
                f"groups; got {n_groups}."
            )
        group_indices = [np.flatnonzero(codes == g) for g in range(n_groups)]

    return {
        "standardize": bool(standardize),
        "rcond": rcond_val,
        "n_bootstrap": n_boot,
        "ci_level": ci_val,
        "group_indices": group_indices,
    }


def _solve_slice_haufe(
    xt: np.ndarray,
    wt: np.ndarray,
    standardize: bool,
    rcond: float,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, int, float, bool]:
    """Compute exact Haufe forward activation patterns for one ``(N, P)`` and ``(P, K)`` slice.

    Returns ``(patterns, corr_patterns, cos_sim, eff_rank, cond_num, is_degenerate)``.
    """
    n_features, n_targets = wt.shape
    nan_pk = np.full((n_features, n_targets), np.nan, dtype=np.float64)
    nan_k = np.full(n_targets, np.nan, dtype=np.float64)

    w_abs = float(np.max(np.abs(wt)))
    if not (np.isfinite(w_abs) and w_abs > 0.0):
        return nan_pk, nan_pk.copy(), nan_k, 0, float("inf"), True

    # Detect exact-constant columns BEFORE centering so float64 mean residue (e.g. 0.3)
    # never fabricates nonzero variance.
    const_cols = np.asarray(is_constant(xt, axis=0), dtype=bool)
    if np.all(const_cols):
        return nan_pk, nan_pk.copy(), nan_k, 0, float("inf"), True

    # Per-column unit-normalized centered columns (exact even across > 1e15 cross-feature
    # scale ratios; reused for both standardize=True and correlation_patterns).
    n_trials = xt.shape[0]
    col_unit = np.zeros((n_trials, n_features), dtype=np.float64)
    nonconst_idx = np.flatnonzero(~const_cols)
    col_max = np.max(np.abs(xt[:, nonconst_idx]), axis=0)
    col_norm_ok = np.zeros(n_features, dtype=bool)
    for pos, j in enumerate(nonconst_idx):
        cm = float(col_max[pos])
        if not np.isfinite(cm) or cm <= 0.0:
            const_cols[j] = True
            continue
        u_col = xt[:, j] / cm
        c_col = u_col - float(np.mean(u_col))
        c_norm = float(np.linalg.norm(c_col))
        if not np.isfinite(c_norm) or c_norm <= 0.0:
            const_cols[j] = True
            continue
        col_unit[:, j] = c_col / c_norm
        col_norm_ok[j] = True

    if not np.any(col_norm_ok):
        return nan_pk, nan_pk.copy(), nan_k, 0, float("inf"), True

    if standardize:
        # Z = col_unit * sqrt(N) has exact unit ddof=0 SD on every non-constant feature
        # (and ddof=0 vs ddof=1 scalar factor cancels identically in A = Sigma_Z W Sigma_S^+).
        design = col_unit * float(np.sqrt(n_trials))
    else:
        x_abs = float(np.max(np.abs(xt[:, col_norm_ok])))
        if not np.isfinite(x_abs) or x_abs <= 0.0:
            return nan_pk, nan_pk.copy(), nan_k, 0, float("inf"), True
        xt_u = np.zeros_like(xt, dtype=np.float64)
        xt_u[:, col_norm_ok] = xt[:, col_norm_ok] / x_abs
        xc_u = xt_u - np.mean(xt_u, axis=0, keepdims=True)
        xc_u[:, ~col_norm_ok] = 0.0
        xc_abs = float(np.max(np.abs(xc_u)))
        if not np.isfinite(xc_abs) or xc_abs <= 0.0:
            return nan_pk, nan_pk.copy(), nan_k, 0, float("inf"), True
        design = xc_u / xc_abs

    wt_u = wt / w_abs
    scores_u = design @ wt_u  # (N, K)

    # Componentwise backward-error bound ignores zero-weighted huge-scale irrelevant features
    # while still catching exact nullspace cancellation (e.g. X=[c, c], w=[1, -1]).
    active_bound = float(np.linalg.norm(np.abs(design) @ np.abs(wt_u), "fro"))
    u_svd, s_vals, vt_svd = np.linalg.svd(scores_u, full_matrices=False)
    s_max = float(s_vals[0]) if s_vals.size > 0 else 0.0
    null_floor = _NULLSPACE_RTOL * active_bound
    if not np.isfinite(s_max) or s_max <= null_floor:
        return nan_pk, nan_pk.copy(), nan_k, 0, float("inf"), True

    s_thresh = max(null_floor, float(np.sqrt(rcond)) * s_max)
    keep = s_vals > s_thresh
    eff_rank = int(np.sum(keep))
    if eff_rank == 0:
        return nan_pk, nan_pk.copy(), nan_k, 0, float("inf"), True

    inv_s = np.where(keep, 1.0 / np.where(keep, s_vals, 1.0), 0.0)
    # A_u = design.T @ U @ diag(1/s) @ V.T == design.T @ S_u @ (S_u.T @ S_u)^+
    a_u = (design.T @ u_svd) @ (inv_s[:, None] * vt_svd)
    with np.errstate(over="ignore", invalid="ignore"):
        patterns = a_u / w_abs
    if not np.all(np.isfinite(patterns)):
        return nan_pk, nan_pk.copy(), nan_k, 0, float("inf"), True

    if eff_rank == n_targets and s_vals.size == n_targets and s_vals[-1] > 0.0:
        with np.errstate(over="ignore"):
            cond_num = float((s_max / float(s_vals[-1])) ** 2)
    else:
        cond_num = float("inf")

    # Feature-to-score correlation patterns R_{jk} = Corr(X[:, j], scores[:, k]) using
    # per-column unit vectors so cross-feature scale ratios > 1e15 never mask valid features.
    s_norms = np.linalg.norm(scores_u, axis=0)  # (K,)
    col_active_bounds = np.linalg.norm(np.abs(design) @ np.abs(wt_u), axis=0)
    s_ok = s_norms > _NULLSPACE_RTOL * col_active_bounds
    corr = np.full((n_features, n_targets), np.nan, dtype=np.float64)
    if np.any(col_norm_ok) and np.any(s_ok):
        cov_xs = col_unit[:, col_norm_ok].T @ scores_u[:, s_ok]
        corr[np.ix_(col_norm_ok, s_ok)] = np.clip(cov_xs / s_norms[None, s_ok], -1.0, 1.0)

    # Weight-to-pattern cosine similarity per target (suppressor distortion diagnostic).
    w_norms = np.linalg.norm(wt_u, axis=0)
    a_norms = np.linalg.norm(a_u, axis=0)
    cos_sim = np.full(n_targets, np.nan, dtype=np.float64)
    both_ok = (w_norms > 0.0) & (a_norms > 0.0) & np.isfinite(a_norms)
    if np.any(both_ok):
        dots = np.sum(wt_u[:, both_ok] * a_u[:, both_ok], axis=0)
        cos_sim[both_ok] = np.clip(dots / (w_norms[both_ok] * a_norms[both_ok]), -1.0, 1.0)

    return patterns, corr, cos_sim, eff_rank, cond_num, False


def _run_haufe_bootstrap(
    x_3d: np.ndarray,
    w_3d: np.ndarray,
    standardize: bool,
    rcond: float,
    n_boot: int,
    ci_level: float,
    group_indices: Optional[List[np.ndarray]],
    gen: np.random.Generator,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Fixed-weight trial or cluster bootstrap for pattern SEM and percentile CIs."""
    n_trials, n_features, n_times = x_3d.shape
    n_targets = w_3d.shape[1]
    boot_pats = np.full((n_boot, n_features, n_targets, n_times), np.nan, dtype=np.float64)

    for b in range(n_boot):
        if group_indices is None:
            idx = gen.integers(0, n_trials, size=n_trials)
        else:
            g_draw = gen.integers(0, len(group_indices), size=len(group_indices))
            idx = np.concatenate([group_indices[int(g)] for g in g_draw])
        xb = x_3d[idx]
        for t in range(n_times):
            pat_bt, _, _, _, _, deg = _solve_slice_haufe(xb[:, :, t], w_3d[:, :, t], standardize, rcond)
            if not deg:
                boot_pats[b, :, :, t] = pat_bt

    flat = boot_pats.reshape(n_boot, -1)
    n_entries = flat.shape[1]
    sem_flat = np.full(n_entries, np.nan, dtype=np.float64)
    lo_flat = np.full(n_entries, np.nan, dtype=np.float64)
    hi_flat = np.full(n_entries, np.nan, dtype=np.float64)
    valid_counts = np.zeros(n_times, dtype=np.int64)

    for t in range(n_times):
        valid_counts[t] = int(np.sum(np.all(np.isfinite(boot_pats[:, :, :, t]), axis=(1, 2))))

    for j in range(n_entries):
        col = flat[:, j]
        fin = col[np.isfinite(col)]
        if fin.size >= 2:
            sem_flat[j] = float(np.std(fin, ddof=1))
            lo, hi = percentile_interval(fin, ci_level)
            lo_flat[j] = float(lo)
            hi_flat[j] = float(hi)

    shape = (n_features, n_targets, n_times)
    return (
        sem_flat.reshape(shape),
        lo_flat.reshape(shape),
        hi_flat.reshape(shape),
        valid_counts,
    )


def _squeeze_pk_array(arr: np.ndarray, squeeze_target: bool, squeeze_time: bool) -> np.ndarray:
    out = arr
    if squeeze_time:
        out = out[:, :, 0]
    if squeeze_target:
        out = out[:, 0] if out.ndim == 2 else out[:, 0, :]
    return np.ascontiguousarray(out)


def _squeeze_k_array(arr: np.ndarray, squeeze_target: bool, squeeze_time: bool) -> np.ndarray:
    out = arr
    if squeeze_time:
        out = out[:, 0]
    if squeeze_target:
        out = out[0] if out.ndim == 1 else out[0, :]
    return np.asarray(out, dtype=np.float64)
