"""Private computational helpers for :func:`jnwb.spiking.detect_cell_assemblies`."""

from __future__ import annotations

import math
import warnings
from typing import Any, Dict, Optional, Tuple

import numpy as np

from ._crossnobis import _contains_masked_element
from ._pop_coupling import _parse_float_param
from ._rsa_ceiling import _contains_bool_element, _is_dataframe_like
from ._timescale import _safe_unit_centered

_VALID_NULL_METHODS = ("marchenko_pastur", "circular_shift")
_VALID_ROTATIONS = ("ica", "pca")


def _validate_activity_matrix(activity: Any, func_name: str) -> Tuple[np.ndarray, bool]:
    """Validate 2-D (n_units, n_bins) or 3-D (n_trials, n_units, n_bins) real numeric array."""
    if (
        isinstance(activity, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(activity)
        or _is_dataframe_like(activity)
    ):
        raise ValueError(
            f"{func_name}: activity must be a 2-D or 3-D real numeric array; "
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
    if arr.ndim not in (2, 3):
        raise ValueError(
            f"{func_name}: activity must be 2-D (n_units, n_bins) or "
            f"3-D (n_trials, n_units, n_bins); got shape {arr.shape}."
        )
    try:
        out = np.asarray(arr, dtype=np.float64)
    except OverflowError as exc:
        raise ValueError(f"{func_name}: activity contains values outside float64 range.") from exc
    if not np.all(np.isfinite(out)):
        raise ValueError(f"{func_name}: activity contains non-finite values.")

    is_3d = out.ndim == 3
    arr_3d = out.copy() if is_3d else out[np.newaxis, :, :].copy()
    n_trials, n_units, n_bins = arr_3d.shape
    if n_trials < 1:
        raise ValueError(f"{func_name}: activity must have at least 1 trial; got {n_trials}.")
    if n_units < 2:
        raise ValueError(f"{func_name}: activity must have at least 2 units; got {n_units}.")
    if n_bins < 2:
        raise ValueError(f"{func_name}: activity must have at least 2 time bins; got {n_bins}.")
    if n_trials * n_bins < 3:
        raise ValueError(
            f"{func_name}: total time bins (n_trials * n_bins) must be >= 3; "
            f"got {n_trials * n_bins}."
        )
    return arr_3d, is_3d


def _parse_int_param(
    value: Any,
    name: str,
    *,
    min_value: int,
    func_name: str,
) -> int:
    """Validate an integer parameter (rejecting booleans and floats)."""
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, np.integer)):
        raise ValueError(f"{func_name}: {name} must be an integer; got {value!r}.")
    out = int(value)
    if out < min_value:
        raise ValueError(f"{func_name}: {name} must be >= {min_value}; got {out}.")
    return out


def _validate_assemblies_inputs(
    activity: Any,
    null_method: Any,
    n_surrogates: Any,
    alpha: Any,
    rotation: Any,
    n_assemblies: Any,
    max_iter: Any,
    tol: Any,
    func_name: str,
) -> Dict[str, Any]:
    """Validate all inputs for :func:`detect_cell_assemblies`."""
    arr_3d, is_3d = _validate_activity_matrix(activity, func_name)
    n_trials, n_units, n_bins = arr_3d.shape

    if not isinstance(null_method, str) or null_method not in _VALID_NULL_METHODS:
        raise ValueError(
            f"{func_name}: null_method must be one of {_VALID_NULL_METHODS}; "
            f"got {null_method!r}."
        )
    n_surr_i = _parse_int_param(n_surrogates, "n_surrogates", min_value=0, func_name=func_name)
    if null_method == "marchenko_pastur" and n_surr_i != 0:
        raise ValueError(
            f"{func_name}: n_surrogates must be 0 when null_method='marchenko_pastur'; "
            f"got {n_surr_i}."
        )
    if null_method == "circular_shift" and n_surr_i < 1:
        raise ValueError(
            f"{func_name}: n_surrogates must be >= 1 when null_method='circular_shift'; "
            f"got {n_surr_i}."
        )

    alpha_f = _parse_float_param(alpha, "alpha", allow_zero=False, func_name=func_name)
    if alpha_f >= 1.0:
        raise ValueError(f"{func_name}: alpha must be strictly in (0, 1); got {alpha_f!r}.")

    if not isinstance(rotation, str) or rotation not in _VALID_ROTATIONS:
        raise ValueError(
            f"{func_name}: rotation must be one of {_VALID_ROTATIONS}; got {rotation!r}."
        )

    if n_assemblies is None:
        n_asm_i: Optional[int] = None
    else:
        n_asm_i = _parse_int_param(n_assemblies, "n_assemblies", min_value=1, func_name=func_name)
        max_k = min(n_units, n_trials * n_bins - 1)
        if n_asm_i > max_k:
            raise ValueError(
                f"{func_name}: n_assemblies={n_asm_i} exceeds maximum possible "
                f"subspace dimension min(n_units, n_total_bins - 1)={max_k}."
            )

    max_iter_i = _parse_int_param(max_iter, "max_iter", min_value=1, func_name=func_name)
    tol_f = _parse_float_param(tol, "tol", allow_zero=False, func_name=func_name)
    if tol_f >= 1.0:
        raise ValueError(f"{func_name}: tol must be strictly in (0, 1); got {tol_f!r}.")

    return {
        "arr_3d": arr_3d,
        "is_3d": is_3d,
        "n_trials": n_trials,
        "n_units": n_units,
        "n_bins": n_bins,
        "n_total_bins": n_trials * n_bins,
        "null_method": null_method,
        "n_surrogates": n_surr_i,
        "alpha": alpha_f,
        "rotation": rotation,
        "n_assemblies": n_asm_i,
        "max_iter": max_iter_i,
        "tol": tol_f,
    }


def _standardize_active_units(arr_3d: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Scale-before-center z-scoring (ddof=0) of active units into (n_active, n_total_bins)."""
    n_trials, n_units, n_bins = arr_3d.shape
    n_total = n_trials * n_bins
    sqrt_t = math.sqrt(float(n_total))
    flat = np.transpose(arr_3d, (1, 0, 2)).reshape(n_units, n_total)

    active_mask = np.zeros(n_units, dtype=bool)
    z_rows = []
    for i in range(n_units):
        u = _safe_unit_centered(flat[i])
        if u is None:
            continue
        active_mask[i] = True
        z_rows.append(u * sqrt_t)

    if not z_rows:
        return np.empty((0, n_total), dtype=np.float64), active_mask
    return np.vstack(z_rows), active_mask


def _circular_shift_null_max_eigs(
    z_act: np.ndarray,
    n_trials: int,
    n_bins: int,
    n_surrogates: int,
    gen: np.random.Generator,
) -> np.ndarray:
    """Empirical null distribution of largest correlation eigenvalue under circular shifts."""
    n_act, n_total = z_act.shape
    z_3d = z_act.reshape(n_act, n_trials, n_bins)
    max_eigs = np.empty(n_surrogates, dtype=np.float64)
    bin_idx = np.arange(n_bins, dtype=np.intp)[np.newaxis, np.newaxis, :]
    inv_t = 1.0 / float(n_total)

    for b in range(n_surrogates):
        shifts = gen.integers(0, n_bins, size=(n_act, n_trials))
        rot_idx = (bin_idx - shifts[:, :, np.newaxis]) % n_bins
        z_rot = np.take_along_axis(z_3d, rot_idx, axis=2)
        z_flat = z_rot.reshape(n_act, n_total)
        corr_b = (z_flat @ z_flat.T) * inv_t
        corr_b = 0.5 * corr_b + 0.5 * corr_b.T
        np.fill_diagonal(corr_b, 1.0)
        eigs_b = np.linalg.eigvalsh(corr_b)
        max_eigs[b] = max(0.0, float(eigs_b[-1]))
    return max_eigs


def _symmetric_fastica(
    z_white: np.ndarray,
    max_iter: int,
    tol: float,
    gen: np.random.Generator,
) -> Tuple[np.ndarray, bool, int]:
    """Symmetric FastICA (Hyvarinen, 1999) with logcosh nonlinearity and SVD decorrelation."""
    k, n_total = z_white.shape
    inv_t = 1.0 / float(n_total)
    w_init = gen.standard_normal((k, k))
    u0, _, vt0 = np.linalg.svd(w_init, full_matrices=False)
    w = u0 @ vt0

    converged = False
    n_iter = 0
    for it in range(1, max_iter + 1):
        n_iter = it
        u = w @ z_white
        g = np.tanh(u)
        g_prime = 1.0 - g * g
        mean_gp = np.mean(g_prime, axis=1)
        w_new = (g @ z_white.T) * inv_t - mean_gp[:, np.newaxis] * w
        if not np.all(np.isfinite(w_new)):
            break
        uw, _, vtw = np.linalg.svd(w_new, full_matrices=False)
        w_new = uw @ vtw
        lim = float(np.max(np.abs(1.0 - np.abs(np.sum(w_new * w, axis=1)))))
        w = w_new
        if lim < tol:
            converged = True
            break
    return w, converged, n_iter


def _orient_and_sort_patterns(
    raw_patterns: np.ndarray,
    corr: np.ndarray,
) -> np.ndarray:
    """Unit-normalize assembly patterns, orient max-abs weight positive, sort by shared variance."""
    k = raw_patterns.shape[0]
    patterns = np.zeros_like(raw_patterns)
    scores = np.empty(k, dtype=np.float64)
    lead_idx = np.empty(k, dtype=np.int64)

    for idx in range(k):
        v = raw_patterns[idx]
        nrm = float(np.linalg.norm(v))
        if nrm > 0.0 and math.isfinite(nrm):
            v = v / nrm
        top = int(np.argmax(np.abs(v)))
        if v[top] < 0.0:
            v = -v
        patterns[idx] = v
        lead_idx[idx] = top
        scores[idx] = float(v @ (corr @ v))

    order = sorted(range(k), key=lambda i: (-scores[i], int(lead_idx[i])))
    return patterns[order]


def _compute_activations(
    patterns_act: np.ndarray,
    z_act: np.ndarray,
    is_3d: bool,
    n_trials: int,
    n_bins: int,
) -> np.ndarray:
    """Zero-diagonal quadratic activation strength R_k(t) = (w_k^T z)^2 - (w_k^2)^T (z^2)."""
    proj = patterns_act @ z_act
    diag_term = (patterns_act * patterns_act) @ (z_act * z_act)
    act_2d = proj * proj - diag_term
    if is_3d:
        return act_2d.reshape(patterns_act.shape[0], n_trials, n_bins)
    return act_2d


def _empty_result(
    cfg: Dict[str, Any],
    active_mask: np.ndarray,
    eigenvalues: np.ndarray,
    threshold: float,
    eig_pvals: Optional[np.ndarray],
    n_sig: int,
    *,
    is_degenerate: bool,
) -> Dict[str, Any]:
    """Assemble a clean zero-assembly result."""
    n_units = cfg["n_units"]
    n_trials = cfg["n_trials"]
    n_bins = cfg["n_bins"]
    act_shape = (0, n_trials, n_bins) if cfg["is_3d"] else (0, n_bins)
    return {
        "patterns": np.empty((0, n_units), dtype=np.float64),
        "activations": np.empty(act_shape, dtype=np.float64),
        "member_mask": np.empty((0, n_units), dtype=bool),
        "eigenvalues": eigenvalues,
        "eigenvalue_threshold": float(threshold),
        "eigenvalue_p_values": eig_pvals,
        "n_significant": int(n_sig),
        "n_assemblies": 0,
        "active_mask": active_mask,
        "n_active_units": int(np.sum(active_mask)),
        "converged": True,
        "n_iter": 0,
        "is_degenerate": is_degenerate,
    }


def _compute_cell_assemblies(
    cfg: Dict[str, Any],
    gen: np.random.Generator,
    func_name: str,
) -> Dict[str, Any]:
    """Core numerical engine for :func:`detect_cell_assemblies`."""
    arr_3d = cfg["arr_3d"]
    n_units = cfg["n_units"]
    n_trials = cfg["n_trials"]
    n_bins = cfg["n_bins"]
    n_total = cfg["n_total_bins"]
    null_method = cfg["null_method"]
    n_surrogates = cfg["n_surrogates"]
    alpha = cfg["alpha"]
    rotation = cfg["rotation"]
    n_asm_override = cfg["n_assemblies"]

    z_act, active_mask = _standardize_active_units(arr_3d)
    n_act = int(z_act.shape[0])
    if n_act < 2:
        return _empty_result(
            cfg,
            active_mask,
            np.ones(n_act, dtype=np.float64),
            float("nan"),
            None,
            0,
            is_degenerate=True,
        )

    corr = (z_act @ z_act.T) / float(n_total)
    corr = 0.5 * corr + 0.5 * corr.T
    np.fill_diagonal(corr, 1.0)
    eigs_asc, vecs_asc = np.linalg.eigh(corr)
    eigenvalues = np.maximum(0.0, eigs_asc[::-1].copy())
    eigvecs = vecs_asc[:, ::-1].copy()

    eig_pvals: Optional[np.ndarray] = None
    if null_method == "marchenko_pastur":
        if n_act > n_total:
            warnings.warn(
                f"{func_name}: n_active_units ({n_act}) > n_total_bins ({n_total}); "
                "the sample correlation matrix is rank-deficient and departs from the "
                "asymptotic T >= N Marchenko-Pastur regime.",
                RuntimeWarning,
                stacklevel=3,
            )
        q_ratio = float(n_act) / float(n_total)
        threshold = (1.0 + math.sqrt(q_ratio)) ** 2
        n_sig = int(np.sum(eigenvalues > threshold))
    elif null_method == "circular_shift":
        null_max = _circular_shift_null_max_eigs(z_act, n_trials, n_bins, n_surrogates, gen)
        threshold = float(np.quantile(null_max, 1.0 - alpha))
        eig_pvals = np.empty(n_act, dtype=np.float64)
        for i in range(n_act):
            ev = float(eigenvalues[i])
            tol_e = 1e-12 * max(ev, float(np.max(null_max)))
            eig_pvals[i] = (1.0 + float(np.sum(null_max >= ev - tol_e))) / float(n_surrogates + 1)
        n_sig = int(np.sum(eig_pvals <= alpha))
    else:
        raise ValueError(f"{func_name}: unsupported null_method={null_method!r}.")

    max_rank = int(np.sum(eigenvalues > 1e-12 * max(1.0, float(eigenvalues[0]))))
    n_sig = min(n_sig, max_rank)

    if n_asm_override is None:
        k = n_sig
    else:
        if n_asm_override > max_rank:
            raise ValueError(
                f"{func_name}: requested n_assemblies={n_asm_override} exceeds active "
                f"correlation matrix rank ({max_rank} across {n_act} active units)."
            )
        k = n_asm_override

    if k == 0:
        return _empty_result(
            cfg, active_mask, eigenvalues, threshold, eig_pvals, n_sig, is_degenerate=False
        )

    p_sig = eigvecs[:, :k]
    lam_sig = eigenvalues[:k]

    if k == 1 or rotation == "pca":
        raw_act = p_sig.T.copy()
        converged = True
        n_iter = 0
    elif rotation == "ica":
        sqrt_lam = np.sqrt(lam_sig)
        z_white = (p_sig.T @ z_act) / sqrt_lam[:, np.newaxis]
        w_ica, converged, n_iter = _symmetric_fastica(z_white, cfg["max_iter"], cfg["tol"], gen)
        # Forward mixing columns in active-unit space recover overlapping assemblies cleanly.
        raw_act = (p_sig @ (sqrt_lam[:, np.newaxis] * w_ica.T)).T
    else:
        raise ValueError(f"{func_name}: unsupported rotation={rotation!r}.")

    patterns_act = _orient_and_sort_patterns(raw_act, corr)
    activations = _compute_activations(patterns_act, z_act, cfg["is_3d"], n_trials, n_bins)

    patterns_full = np.zeros((k, n_units), dtype=np.float64)
    patterns_full[:, active_mask] = patterns_act
    member_thresh = 1.0 / math.sqrt(float(n_act))
    member_mask = patterns_full > member_thresh

    return {
        "patterns": patterns_full,
        "activations": activations,
        "member_mask": member_mask,
        "eigenvalues": eigenvalues,
        "eigenvalue_threshold": float(threshold),
        "eigenvalue_p_values": eig_pvals,
        "n_significant": int(n_sig),
        "n_assemblies": int(k),
        "active_mask": active_mask,
        "n_active_units": int(n_act),
        "converged": bool(converged),
        "n_iter": int(n_iter),
        "is_degenerate": False,
    }
