"""Private computational helpers for :func:`jnwb.rsa.crossnobis_rdm`."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

import numpy as np
from scipy.spatial.distance import squareform

from ._rsa_ceiling import (
    _contains_bool_element,
    _exact_column_mean,
    _is_dataframe_like,
)
from ._spread import is_constant

_VALID_SHRINKAGE_MODES = ("ledoit_wolf", "diagonal", "none")
_EIG_RCOND = 1e-12
_RESIDUAL_ZERO_RTOL = 128.0 * float(np.finfo(np.float64).eps)


def _contains_masked_element(obj: Any) -> bool:
    """Return True if *obj* is or recursively contains a MaskedArray."""
    if isinstance(obj, np.ma.MaskedArray):
        return True
    if isinstance(obj, (list, tuple)):
        return any(_contains_masked_element(x) for x in obj)
    return False


def _validate_x(X: Any, func_name: str) -> np.ndarray:
    """Validate 2-D finite real numeric trial-by-feature matrix."""
    if (
        isinstance(X, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(X)
        or _is_dataframe_like(X)
    ):
        raise ValueError(f"{func_name}: X must be a 2-D real numeric array; got {type(X).__name__}.")
    if _contains_bool_element(X):
        raise ValueError(f"{func_name}: X must be real numeric, not boolean.")
    try:
        arr = np.asarray(X)
    except Exception as exc:
        raise ValueError(f"{func_name}: X must be a regular 2-D numeric array.") from exc
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(f"{func_name}: X must be real numeric; got dtype {arr.dtype}.")
    if arr.ndim != 2:
        raise ValueError(f"{func_name}: X must be 2-D (n_trials, n_features); got shape {arr.shape}.")
    if arr.shape[0] < 4 or arr.shape[1] < 1:
        raise ValueError(
            f"{func_name}: X must have at least 4 trials and 1 feature; got shape {arr.shape}."
        )
    out = np.asarray(arr, dtype=np.float64)
    if not np.all(np.isfinite(out)):
        raise ValueError(f"{func_name}: X contains non-finite values.")
    return out


def _validate_labels_1d(
    values: Any,
    n_trials: int,
    name: str,
    func_name: str,
) -> Tuple[Tuple[Any, ...], np.ndarray]:
    """Validate 1-D condition or partition labels and return ``(sorted_unique, codes)``."""
    if (
        isinstance(values, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(values)
        or _is_dataframe_like(values)
    ):
        raise ValueError(f"{func_name}: {name} must be a 1-D sequence of length {n_trials}.")
    if not hasattr(values, "__len__") or not hasattr(values, "__iter__"):
        raise ValueError(f"{func_name}: {name} must be a 1-D sequence of length {n_trials}.")
    arr = np.asarray(values, dtype=object) if not isinstance(values, np.ndarray) else values
    if arr.ndim != 1 or int(arr.shape[0]) != n_trials:
        raise ValueError(f"{func_name}: {name} must be 1-D of length {n_trials}; got shape {arr.shape}.")

    items: List[Any] = []
    for raw in arr.tolist():
        if raw is None:
            raise ValueError(f"{func_name}: {name} contains None.")
        if isinstance(raw, (bool, np.bool_)):
            raise ValueError(f"{func_name}: {name} must not contain booleans; use strings or integers.")
        if isinstance(raw, (bytes, bytearray)):
            raise ValueError(f"{func_name}: {name} must not contain bytes; use str or numeric labels.")
        if isinstance(raw, (float, np.floating)) and not math.isfinite(float(raw)):
            raise ValueError(f"{func_name}: {name} contains non-finite values.")
        if isinstance(raw, np.generic):
            raw = raw.item()
        items.append(raw)

    try:
        unique_set = set(items)
    except TypeError as exc:
        raise ValueError(f"{func_name}: {name} labels must be hashable.") from exc
    try:
        unique_sorted = tuple(sorted(unique_set))
    except TypeError as exc:
        raise ValueError(f"{func_name}: {name} labels must be mutually comparable.") from exc
    if len(unique_sorted) < 2:
        raise ValueError(
            f"{func_name}: {name} must contain at least 2 distinct levels; got {len(unique_sorted)}."
        )
    index_map = {val: idx for idx, val in enumerate(unique_sorted)}
    codes = np.array([index_map[val] for val in items], dtype=np.int64)
    return unique_sorted, codes


def _validate_crossnobis_options(
    shrinkage: Any,
    normalize_by_features: Any,
    residual_dof: int,
    func_name: str,
) -> Tuple[str, float | None, bool]:
    """Validate ``shrinkage`` and ``normalize_by_features`` options."""
    if not isinstance(normalize_by_features, bool):
        raise ValueError(
            f"{func_name}: normalize_by_features must be a bool; got {type(normalize_by_features).__name__}."
        )
    if isinstance(shrinkage, str):
        mode = shrinkage.lower()
        if mode not in _VALID_SHRINKAGE_MODES:
            raise ValueError(
                f"{func_name}: shrinkage must be one of {_VALID_SHRINKAGE_MODES} or a float in [0, 1]; "
                f"got {shrinkage!r}."
            )
        lam_fixed: float | None = None
    elif isinstance(shrinkage, (bool, np.bool_)):
        raise ValueError(f"{func_name}: shrinkage must not be boolean; got {shrinkage!r}.")
    elif isinstance(shrinkage, (int, float, np.integer, np.floating)):
        lam_val = float(shrinkage)
        if not math.isfinite(lam_val) or lam_val < 0.0 or lam_val > 1.0:
            raise ValueError(f"{func_name}: numeric shrinkage must be finite in [0, 1]; got {shrinkage!r}.")
        mode = "fixed"
        lam_fixed = lam_val
    else:
        raise ValueError(
            f"{func_name}: shrinkage must be one of {_VALID_SHRINKAGE_MODES} or a float in [0, 1]; "
            f"got {type(shrinkage).__name__}."
        )

    if mode != "none" and residual_dof < 1:
        raise ValueError(
            f"{func_name}: residual noise whitening (shrinkage={shrinkage!r}) requires at least 1 "
            f"within-(partition, condition) residual degree of freedom (n_trials > n_partitions * "
            f"n_conditions); pass shrinkage='none' for unwhitened cross-validated squared Euclidean distance."
        )
    return mode, lam_fixed, normalize_by_features


def _cell_means_and_residuals(
    x_arr: np.ndarray,
    cond_codes: np.ndarray,
    part_codes: np.ndarray,
    n_parts: int,
    n_conds: int,
    cond_labels: Tuple[Any, ...],
    part_labels: Tuple[Any, ...],
    func_name: str,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Compute per-column scaled cell means ``B_s``, residuals ``E_s``, cell sizes, and column scales.

    Scaling each feature column by ``max(|X[:, j]|)`` prevents ``np.mean`` overflow near
    ``1e308`` and keeps all intermediate cell operations strictly within ``[-1, 1]``.
    """
    n_trials, n_features = x_arr.shape
    col_scale = np.max(np.abs(x_arr), axis=0)
    safe_scale = np.where(col_scale > 0.0, col_scale, 1.0)
    x_unit = x_arr / safe_scale[None, :]

    # Single O(T) grouping pass into (M, N) cell buckets
    buckets: List[List[List[int]]] = [[[] for _ in range(n_conds)] for _ in range(n_parts)]
    for t in range(n_trials):
        buckets[int(part_codes[t])][int(cond_codes[t])].append(t)

    means_unit = np.empty((n_parts, n_conds, n_features), dtype=np.float64)
    residuals_unit = np.zeros((n_trials, n_features), dtype=np.float64)
    cell_sizes = np.empty(n_trials, dtype=np.int64)

    for m in range(n_parts):
        for c in range(n_conds):
            idx_list = buckets[m][c]
            k = len(idx_list)
            if k < 1:
                raise ValueError(
                    f"{func_name}: missing trials for partition {part_labels[m]!r}, "
                    f"condition {cond_labels[c]!r}; every partition must include every condition."
                )
            idx = np.asarray(idx_list, dtype=np.int64)
            cell_sizes[idx] = k
            sub = x_unit[idx]
            if k == 1:
                means_unit[m, c] = sub[0]
            else:
                const_cols = is_constant(sub, axis=0)
                mu_mc = np.mean(sub, axis=0)
                if np.any(const_cols):
                    mu_mc[const_cols] = sub[0, const_cols]
                means_unit[m, c] = mu_mc
                res_mc = sub - mu_mc[None, :]
                if np.any(const_cols):
                    res_mc[:, const_cols] = 0.0
                residuals_unit[idx] = res_mc

    return means_unit, residuals_unit, cell_sizes, col_scale


def _ledoit_wolf_corr_lambda(
    z_e: np.ndarray,
    corr_mat: np.ndarray,
    cell_sizes: np.ndarray,
    dof: int,
) -> float:
    """Analytical correlation-standardized shrinkage toward ``I`` (equivalently ``diag(S)``).

    Uses ``b2_raw = (sum_{t: k_t>=2} (k_t/(k_t-1)) * (||z_t||^4 - sum_j z_{tj}^4) - dof * d2) / dof^2``,
    the exact off-diagonal variance of standardized covariances treating marginal stds as fixed.
    """
    n_active = corr_mat.shape[0]
    if dof <= 1 or n_active <= 1:
        return 1.0
    off = corr_mat.copy()
    np.fill_diagonal(off, 0.0)
    d2 = float(np.sum(off * off))
    if not math.isfinite(d2) or d2 <= 1e-30 * float(n_active * n_active):
        return 1.0

    multi = cell_sizes >= 2
    k_multi = cell_sizes[multi].astype(np.float64)
    z_m = z_e[multi]
    z_sq = z_m * z_m
    row_sq_norm = np.sum(z_sq, axis=1)
    row_fourth_diag = np.sum(z_sq * z_sq, axis=1)
    off_fourth = np.maximum(0.0, row_sq_norm * row_sq_norm - row_fourth_diag)
    fourth_sum = float(np.sum((k_multi / (k_multi - 1.0)) * off_fourth))
    b2_raw = (fourth_sum - float(dof) * d2) / (float(dof) * float(dof))
    b2_bar = max(0.0, b2_raw)
    b2 = min(b2_bar, d2)
    return float(np.clip(b2 / d2, 0.0, 1.0))


def _degenerate_whiten(lam: float = float("nan")) -> Dict[str, Any]:
    return {
        "u_parts": None,
        "shrinkage_intensity": lam,
        "effective_rank": 0,
        "n_active_features": 0,
        "condition_number": float("nan"),
        "has_degenerate_noise": True,
    }


def _whiten_partition_means(
    means_c_unit: np.ndarray,
    residuals_unit: np.ndarray,
    col_scale: np.ndarray,
    cell_sizes: np.ndarray,
    dof: int,
    mode: str,
    lam_fixed: float | None,
) -> Dict[str, Any]:
    """Compute whitened centered partition means ``U`` plus covariance diagnostics."""
    n_features = int(means_c_unit.shape[2])
    if mode == "none":
        u_parts = means_c_unit * col_scale[None, None, :]
        if not np.all(np.isfinite(u_parts)):
            return _degenerate_whiten()
        return {
            "u_parts": u_parts,
            "shrinkage_intensity": float("nan"),
            "effective_rank": n_features,
            "n_active_features": n_features,
            "condition_number": 1.0,
            "has_degenerate_noise": False,
        }

    # Columns in unit coordinates (max |X[:, j]| == 1 for nonzero columns).
    # Guard against IEEE-754 rounding residue masquerading as tiny residual noise.
    e_col_max = np.max(np.abs(residuals_unit), axis=0)
    m_col_max = np.max(np.abs(means_c_unit), axis=(0, 1))
    has_noise = np.isfinite(e_col_max) & (e_col_max > _RESIDUAL_ZERO_RTOL)
    has_signal = np.isfinite(m_col_max) & (m_col_max > _RESIDUAL_ZERO_RTOL)

    # A noiseless feature with non-zero condition separation has infinite Mahalanobis SNR.
    if np.any(has_signal & ~has_noise) or not np.any(has_noise):
        return _degenerate_whiten()

    act_idx = np.flatnonzero(has_noise)
    e_scale = e_col_max[act_idx]
    e_col = residuals_unit[:, act_idx] / e_scale[None, :]
    sd_col = np.sqrt(np.sum(e_col * e_col, axis=0) / float(dof))
    if not np.all(np.isfinite(sd_col)) or np.any(sd_col <= 0.0):
        return _degenerate_whiten()

    z_e = e_col / sd_col[None, :]
    means_std = (means_c_unit[:, :, act_idx] / e_scale[None, None, :]) / sd_col[None, None, :]
    if not np.all(np.isfinite(means_std)):
        return _degenerate_whiten()

    n_active = int(act_idx.size)
    if mode == "diagonal":
        return {
            "u_parts": means_std,
            "shrinkage_intensity": float("nan"),
            "effective_rank": n_active,
            "n_active_features": n_active,
            "condition_number": 1.0,
            "has_degenerate_noise": False,
        }

    corr_mat = (z_e.T @ z_e) / float(dof)
    corr_mat = 0.5 * (corr_mat + corr_mat.T)
    np.fill_diagonal(corr_mat, 1.0)

    lam = _ledoit_wolf_corr_lambda(z_e, corr_mat, cell_sizes, dof) if mode == "ledoit_wolf" else float(lam_fixed)
    r_hat = (1.0 - lam) * corr_mat + lam * np.eye(n_active, dtype=np.float64)
    r_hat = 0.5 * (r_hat + r_hat.T)

    eigvals, eigvecs = np.linalg.eigh(r_hat)
    max_ev = float(eigvals[-1])
    if not math.isfinite(max_ev) or max_ev <= 0.0:
        return _degenerate_whiten(lam)
    keep = eigvals > (_EIG_RCOND * max_ev)
    pos_ev = eigvals[keep]
    w_mat = eigvecs[:, keep] * (1.0 / np.sqrt(pos_ev))[None, :]
    u_parts = np.einsum("mnp,pr->mnr", means_std, w_mat)
    if not np.all(np.isfinite(u_parts)):
        return _degenerate_whiten(lam)
    cond_num = float(pos_ev[-1] / pos_ev[0])
    return {
        "u_parts": u_parts,
        "shrinkage_intensity": lam,
        "effective_rank": int(pos_ev.size),
        "n_active_features": n_active,
        "condition_number": cond_num,
        "has_degenerate_noise": False,
    }


def _compute_crossnobis(
    x_arr: np.ndarray,
    cond_codes: np.ndarray,
    part_codes: np.ndarray,
    cond_labels: Tuple[Any, ...],
    part_labels: Tuple[Any, ...],
    mode: str,
    lam_fixed: float | None,
    normalize_by_features: bool,
    func_name: str,
) -> Dict[str, Any]:
    """Compute unbiased cross-validated Mahalanobis (crossnobis) RDM across partition pairs."""
    n_trials = int(x_arr.shape[0])
    n_conds = len(cond_labels)
    n_parts = len(part_labels)
    n_pairs = n_conds * (n_conds - 1) // 2
    n_part_pairs = n_parts * (n_parts - 1) // 2
    dof = n_trials - n_parts * n_conds

    means_unit, residuals_unit, cell_sizes, col_scale = _cell_means_and_residuals(
        x_arr, cond_codes, part_codes, n_parts, n_conds, cond_labels, part_labels, func_name
    )
    # Subtract per-partition grand mean across conditions (leaves all pairwise differences exact)
    means_c_unit = means_unit - np.mean(means_unit, axis=1, keepdims=True)

    whiten = _whiten_partition_means(
        means_c_unit, residuals_unit, col_scale, cell_sizes, dof, mode, lam_fixed
    )
    if whiten["has_degenerate_noise"]:
        return {
            "rdm": np.full(n_pairs, np.nan, dtype=np.float64),
            "rdm_matrix": np.full((n_conds, n_conds), np.nan, dtype=np.float64),
            "per_partition_pair_rdms": np.full((n_part_pairs, n_pairs), np.nan, dtype=np.float64),
            "residual_dof": dof,
            "shrinkage_intensity": whiten["shrinkage_intensity"],
            "effective_rank": whiten["effective_rank"],
            "condition_number": whiten["condition_number"],
            "has_degenerate_noise": True,
        }

    u_parts = whiten["u_parts"]
    pair_i, pair_j = np.triu_indices(n_conds, k=1)
    diffs = u_parts[:, pair_i, :] - u_parts[:, pair_j, :]  # (M, L, r)

    # Divide by active non-constant feature count when normalizing so dead-channel padding is invariant
    scale_div = float(whiten["n_active_features"]) if normalize_by_features else 1.0
    per_pair = np.empty((n_part_pairs, n_pairs), dtype=np.float64)
    p_idx = 0
    for m1 in range(n_parts):
        for m2 in range(m1 + 1, n_parts):
            per_pair[p_idx] = np.sum(diffs[m1] * diffs[m2], axis=1) / scale_div
            p_idx += 1

    if not np.all(np.isfinite(per_pair)):
        return {
            "rdm": np.full(n_pairs, np.nan, dtype=np.float64),
            "rdm_matrix": np.full((n_conds, n_conds), np.nan, dtype=np.float64),
            "per_partition_pair_rdms": np.full((n_part_pairs, n_pairs), np.nan, dtype=np.float64),
            "residual_dof": dof,
            "shrinkage_intensity": whiten["shrinkage_intensity"],
            "effective_rank": whiten["effective_rank"],
            "condition_number": whiten["condition_number"],
            "has_degenerate_noise": True,
        }

    rdm_vec = _exact_column_mean(per_pair)
    if not np.all(np.isfinite(rdm_vec)):
        return {
            "rdm": np.full(n_pairs, np.nan, dtype=np.float64),
            "rdm_matrix": np.full((n_conds, n_conds), np.nan, dtype=np.float64),
            "per_partition_pair_rdms": np.full((n_part_pairs, n_pairs), np.nan, dtype=np.float64),
            "residual_dof": dof,
            "shrinkage_intensity": whiten["shrinkage_intensity"],
            "effective_rank": whiten["effective_rank"],
            "condition_number": whiten["condition_number"],
            "has_degenerate_noise": True,
        }

    rdm_mat = squareform(rdm_vec)
    np.fill_diagonal(rdm_mat, 0.0)
    return {
        "rdm": rdm_vec,
        "rdm_matrix": rdm_mat,
        "per_partition_pair_rdms": per_pair,
        "residual_dof": dof,
        "shrinkage_intensity": whiten["shrinkage_intensity"],
        "effective_rank": whiten["effective_rank"],
        "condition_number": whiten["condition_number"],
        "has_degenerate_noise": False,
    }
