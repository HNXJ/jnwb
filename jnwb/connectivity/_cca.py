"""Regularized cross-validated canonical correlation analysis (CCA).

Implements ridge-regularized canonical correlation analysis (Hotelling, 1936;
Vinod, 1976; Hardoon et al., 2004; Semedo et al., 2020) in thin-SVD space to
estimate symmetric shared linear dimensions between two multivariate
populations ``X`` and ``Y``, with inside-fold centering/standardization,
scale-invariant relative ridge selection, grouped cross-validation, and
explicit surrogate significance testing.

References:
    Hotelling, H. (1936). Relations between two sets of variates.
    *Biometrika*, 28(3-4), 321-377. doi:10.1093/biomet/28.3-4.321

    Vinod, H. D. (1976). Canonical ridge and econometrics of joint production.
    *Journal of Econometrics*, 4(2), 147-166.
    doi:10.1016/0304-4076(76)90010-5

    Hardoon, D. R., Szedmák, S., & Shawe-Taylor, J. (2004). Canonical
    correlation analysis: An overview with application to learning methods.
    *Neural Computation*, 16(12), 2639-2664. doi:10.1162/0899766042321814

    Semedo, J. D., Gokcen, E., Machens, C. K., Kohn, A., & Yu, B. M. (2020).
    Statistical methods for dissecting interactions between brain areas.
    *Current Opinion in Neurobiology*, 65, 59-69.
    doi:10.1016/j.conb.2020.09.009

    Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
    zero: calculating exact p-values when permutations are randomly drawn.
    *Statistical Applications in Genetics and Molecular Biology*, 9(1).
    doi:10.2202/1544-6115.1585
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np

from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._units import _OMITTED, _check_signal_class
from ..permutation import _count_at_least_as_extreme, _p_from_count
from ._subspace import (
    _VALID_SURROGATE_METHODS,
    _make_folds,
    _permute_source,
    _prepare_group_indices,
    _validate_2d_finite,
)

__all__ = [
    "CCAResult",
    "canonical_correlation",
]

_DEFAULT_CCA_RIDGE_GRID: Tuple[float, ...] = (
    1e-4,
    1e-3,
    1e-2,
    1e-1,
    1.0,
    10.0,
    100.0,
)
_TINY = float(np.finfo(np.float64).tiny)


@dataclass
class CCAResult(DictAccessMixin):
    """Result of :func:`canonical_correlation`.

    Attributes:
        cv_correlations: Mean out-of-sample signed Pearson correlation between
            projected ``X`` and ``Y`` canonical variates across CV folds,
            shape ``(n_components,)``.
        cv_correlations_sem: Observation-weighted standard error of
            ``cv_correlations`` across CV folds, shape ``(n_components,)``.
        cv_correlations_per_fold: Per-fold out-of-sample signed canonical
            correlations, shape ``(n_folds, n_components)``.
        train_correlations: Full-data sample Pearson correlations of canonical
            variates, shape ``(n_components,)``.
        regularized_correlations: Full-data regularized canonical singular
            values :math:`c_m \\in [0, 1]`, shape ``(n_components,)``.
        x_weights: Full-data canonical weight matrix for ``X`` in the
            preprocessed (centered, or standardized if ``standardize=True``)
            space, shape ``(n_x, n_components)``.
        y_weights: Full-data canonical weight matrix for ``Y`` in the
            preprocessed space, shape ``(n_y, n_components)``.
        x_basis: Canonical-order Euclidean-orthonormal basis spanning the
            non-degenerate canonical ``X`` weight vectors, shape
            ``(n_x, n_valid_x)`` (composable with :func:`jnwb.subspace_alignment`).
        y_basis: Canonical-order Euclidean-orthonormal basis spanning the
            non-degenerate canonical ``Y`` weight vectors, shape
            ``(n_y, n_valid_y)``.
        x_scores: Full-data canonical variates ``X_proc @ x_weights``,
            shape ``(n_obs, n_components)``.
        y_scores: Full-data canonical variates ``Y_proc @ y_weights``,
            shape ``(n_obs, n_components)``.
        ridge_x_selected_per_fold: Relative ridge fraction selected for ``X``
            inside each outer CV fold, shape ``(n_folds,)``.
        ridge_y_selected_per_fold: Relative ridge fraction selected for ``Y``
            inside each outer CV fold, shape ``(n_folds,)``.
        p_values: Uncorrected one-sided (``greater``) Phipson-Smyth surrogate
            p-values per component under the global independence null
            (:math:`H_0: \\Sigma_{XY} = 0`, not a sequential residual null)
            when ``n_surrogates > 0``, else ``None``.
        surrogate_mean: Mean surrogate ``cv_correlations`` per component when
            ``n_surrogates > 0``, else ``None``.
        surrogate_std: Standard deviation of surrogate ``cv_correlations`` per
            component when ``n_surrogates > 0``, else ``None``.
        seed_entropy: Integer entropy reproducing fold assignments and
            surrogates when passed back as ``rng=``.
        n_obs: Number of observations.
        n_x: Number of features in ``X``.
        n_y: Number of features in ``Y``.
        n_components: Number of requested canonical components.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: Regularization, grouping, surrogate-count, and degeneracy
            notes.
    """

    cv_correlations: np.ndarray
    cv_correlations_sem: np.ndarray
    cv_correlations_per_fold: np.ndarray
    train_correlations: np.ndarray
    regularized_correlations: np.ndarray
    x_weights: np.ndarray
    y_weights: np.ndarray
    x_basis: np.ndarray
    y_basis: np.ndarray
    x_scores: np.ndarray
    y_scores: np.ndarray
    ridge_x_selected_per_fold: np.ndarray
    ridge_y_selected_per_fold: np.ndarray
    p_values: Optional[np.ndarray]
    surrogate_mean: Optional[np.ndarray]
    surrogate_std: Optional[np.ndarray]
    seed_entropy: int
    n_obs: int
    n_x: int
    n_y: int
    n_components: int
    params: Dict[str, Any] = field(default_factory=dict)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cv_correlations": self.cv_correlations.tolist(),
            "cv_correlations_sem": self.cv_correlations_sem.tolist(),
            "cv_correlations_per_fold": self.cv_correlations_per_fold.tolist(),
            "train_correlations": self.train_correlations.tolist(),
            "regularized_correlations": self.regularized_correlations.tolist(),
            "x_weights": self.x_weights.tolist(),
            "y_weights": self.y_weights.tolist(),
            "x_basis": self.x_basis.tolist(),
            "y_basis": self.y_basis.tolist(),
            "x_scores": self.x_scores.tolist(),
            "y_scores": self.y_scores.tolist(),
            "ridge_x_selected_per_fold": self.ridge_x_selected_per_fold.tolist(),
            "ridge_y_selected_per_fold": self.ridge_y_selected_per_fold.tolist(),
            "p_values": None if self.p_values is None else self.p_values.tolist(),
            "surrogate_mean": (
                None if self.surrogate_mean is None else self.surrogate_mean.tolist()
            ),
            "surrogate_std": (
                None if self.surrogate_std is None else self.surrogate_std.tolist()
            ),
            "seed_entropy": int(self.seed_entropy),
            "n_obs": int(self.n_obs),
            "n_x": int(self.n_x),
            "n_y": int(self.n_y),
            "n_components": int(self.n_components),
            "params": dict(self.params),
            "diagnostics": dict(self.diagnostics),
        }


def _check_nonneg_real_scalar(val: Any, name: str, func_name: str) -> float:
    if isinstance(val, (bool, np.bool_)) or not isinstance(
        val, (int, float, np.integer, np.floating)
    ):
        raise ValueError(
            f"{func_name}: {name} must be a finite real number >= 0 or None; got {val!r}."
        )
    fval = float(val)
    if not np.isfinite(fval) or fval < 0.0:
        raise ValueError(
            f"{func_name}: {name} must be finite and >= 0; got {val!r}."
        )
    return fval


def _check_nonbool_int(val: Any, name: str, min_val: int, func_name: str) -> int:
    if (
        isinstance(val, (bool, np.bool_))
        or not isinstance(val, (int, np.integer))
        or int(val) < min_val
    ):
        raise ValueError(
            f"{func_name}: {name} must be an integer >= {min_val}; got {val!r}."
        )
    return int(val)


def _validate_cca_matrix(arr: Any, name: str, func_name: str) -> np.ndarray:
    raw = np.asarray(arr)
    if raw.dtype == np.bool_:
        raise ValueError(f"{func_name}: {name} must be numeric, not boolean.")
    if not (np.issubdtype(raw.dtype, np.number) or np.iscomplexobj(raw)):
        raise ValueError(
            f"{func_name}: {name} must be a real numeric 2-D array; got dtype {raw.dtype}."
        )
    return _validate_2d_finite(raw, name, func_name)


def _validate_cca_ridge_grid(
    ridge_grid: Optional[Sequence[float]],
    func_name: str,
) -> np.ndarray:
    if ridge_grid is None:
        return np.asarray(_DEFAULT_CCA_RIDGE_GRID, dtype=np.float64)
    raw = np.asarray(ridge_grid)
    if raw.dtype == np.bool_ or np.iscomplexobj(raw):
        raise ValueError(
            f"{func_name}: ridge_grid must be real-valued and non-boolean."
        )
    if not np.issubdtype(raw.dtype, np.number):
        raise ValueError(
            f"{func_name}: ridge_grid must be numeric; got dtype {raw.dtype}."
        )
    rg = np.asarray(raw, dtype=np.float64)
    if rg.ndim != 1 or rg.size == 0 or not np.all(np.isfinite(rg)) or np.any(rg < 0.0):
        raise ValueError(
            f"{func_name}: ridge_grid must be a non-empty 1-D sequence of finite values >= 0."
        )
    return rg


def _check_object_groups(groups_arr: np.ndarray, func_name: str) -> None:
    for elem in groups_arr.tolist():
        if elem is None:
            raise ValueError(
                f"{func_name}: groups contains None / missing group labels."
            )
        if isinstance(elem, (complex, np.complexfloating)):
            raise ValueError(f"{func_name}: groups must not contain complex values.")
        if isinstance(elem, (float, np.floating)) and not np.isfinite(elem):
            raise ValueError(
                f"{func_name}: groups contains non-finite values (NaN or Inf)."
            )


def _validate_cca_groups(
    groups: Optional[np.ndarray],
    n_obs: int,
    n_folds: int,
    n_surr: int,
    func_name: str,
) -> Tuple[Optional[np.ndarray], Optional[List[np.ndarray]]]:
    if groups is None:
        if n_obs < 2 * n_folds:
            raise ValueError(
                f"{func_name}: need at least 2 * n_folds observations ({2 * n_folds}) "
                f"so every held-out fold has >= 2 samples for Pearson correlation; "
                f"got n_obs={n_obs}."
            )
        return None, None
    groups_arr = np.asarray(groups)
    if groups_arr.ndim != 1 or groups_arr.shape[0] != n_obs:
        raise ValueError(
            f"{func_name}: groups must be a 1-D array of length {n_obs}; "
            f"got shape {groups_arr.shape}."
        )
    if np.iscomplexobj(groups_arr):
        raise ValueError(
            f"{func_name}: groups must be real or discrete labels, not complex."
        )
    if groups_arr.dtype == object:
        _check_object_groups(groups_arr, func_name)
    elif np.issubdtype(groups_arr.dtype, np.floating) and not np.all(
        np.isfinite(groups_arr)
    ):
        raise ValueError(
            f"{func_name}: groups contains non-finite values (NaN or Inf)."
        )
    try:
        n_groups = len(np.unique(groups_arr))
    except TypeError as exc:
        raise ValueError(
            f"{func_name}: groups elements must be mutually comparable; {exc}"
        ) from exc
    if n_groups < n_folds:
        raise ValueError(
            f"{func_name}: n_folds ({n_folds}) exceeds unique groups ({n_groups})."
        )
    group_indices = (
        _prepare_group_indices(groups_arr, func_name) if n_surr > 0 else None
    )
    return groups_arr, group_indices


def _preprocess_view(
    arr_tr: np.ndarray,
    arr_te: Optional[np.ndarray],
    standardize: bool,
) -> Tuple[np.ndarray, Optional[np.ndarray]]:
    """Center (and optionally scale) using strictly training-fold statistics.

    Columns that are constant (or float64-inexact constant within 1e-12 of
    their magnitude) on the training fold are explicitly zeroed in both
    ``arr_tr`` and ``arr_te`` whether or not ``standardize=True``.
    """
    mu = arr_tr.mean(axis=0, keepdims=True)
    tr_c = arr_tr - mu
    te_c = None if arr_te is None else (arr_te - mu)

    col_max = np.max(np.abs(tr_c), axis=0)
    safe_max = np.where(col_max > 0.0, col_max, 1.0)
    sd = col_max * np.std(tr_c / safe_max[None, :], axis=0, ddof=1)
    scale_ref = np.maximum(np.abs(mu[0]), _TINY)
    is_const = (np.ptp(arr_tr, axis=0) == 0.0) | (sd <= 1e-12 * scale_ref)
    if np.any(is_const):
        tr_c = np.where(is_const[None, :], 0.0, tr_c)
        if te_c is not None:
            te_c = np.where(is_const[None, :], 0.0, te_c)

    if not standardize:
        return tr_c, te_c

    inv_sd = np.where(is_const, 0.0, 1.0 / np.where(is_const, 1.0, sd))
    tr_s = tr_c * inv_sd[None, :]
    te_s = None if te_c is None else (te_c * inv_sd[None, :])
    return tr_s, te_s


def _svd_cache(X_tr: np.ndarray, Y_tr: np.ndarray) -> Dict[str, Any]:
    """Precompute scale-normalized thin SVDs and cross-inner-product once per fold."""
    n_tr = X_tr.shape[0]
    dof = float(n_tr - 1)
    scale_x = float(np.max(np.abs(X_tr))) if X_tr.size else 0.0
    scale_y = float(np.max(np.abs(Y_tr))) if Y_tr.size else 0.0
    if scale_x <= _TINY or scale_y <= _TINY:
        return {
            "n_tr": n_tr,
            "n_x": X_tr.shape[1],
            "n_y": Y_tr.shape[1],
            "scale_x": scale_x,
            "scale_y": scale_y,
            "degenerate_x": scale_x <= _TINY,
            "degenerate_y": scale_y <= _TINY,
            "Vtx": np.zeros((0, X_tr.shape[1]), dtype=np.float64),
            "Vty": np.zeros((0, Y_tr.shape[1]), dtype=np.float64),
            "eig_x": np.zeros(0, dtype=np.float64),
            "eig_y": np.zeros(0, dtype=np.float64),
            "var_x": 0.0,
            "var_y": 0.0,
            "Uxy": np.zeros((0, 0), dtype=np.float64),
        }

    Xs = X_tr / scale_x
    Ys = Y_tr / scale_y
    Ux, sx, Vtx = np.linalg.svd(Xs, full_matrices=False)
    Uy, sy, Vty = np.linalg.svd(Ys, full_matrices=False)
    eig_x = (sx * sx) / dof
    eig_y = (sy * sy) / dof
    var_x = float(np.sum(eig_x)) / float(X_tr.shape[1])
    var_y = float(np.sum(eig_y)) / float(Y_tr.shape[1])
    return {
        "n_tr": n_tr,
        "n_x": X_tr.shape[1],
        "n_y": Y_tr.shape[1],
        "scale_x": scale_x,
        "scale_y": scale_y,
        "degenerate_x": var_x <= _TINY,
        "degenerate_y": var_y <= _TINY,
        "Vtx": Vtx,
        "Vty": Vty,
        "eig_x": eig_x,
        "eig_y": eig_y,
        "var_x": var_x,
        "var_y": var_y,
        "Uxy": Ux.T @ Uy,
    }


def _solve_cca_from_cache(
    cache: Dict[str, Any],
    alpha_x: float,
    alpha_y: float,
    n_components: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Solve regularized CCA from precomputed scale-normalized SVD factors."""
    n_x = cache["n_x"]
    n_y = cache["n_y"]
    A_out = np.zeros((n_x, n_components), dtype=np.float64)
    B_out = np.zeros((n_y, n_components), dtype=np.float64)
    c_out = np.full(n_components, np.nan, dtype=np.float64)

    var_x = cache["var_x"]
    var_y = cache["var_y"]
    eig_x = cache["eig_x"]
    eig_y = cache["eig_y"]
    if var_x <= _TINY or var_y <= _TINY or eig_x.size == 0 or eig_y.size == 0:
        return A_out, B_out, c_out

    lam_x = alpha_x * var_x
    lam_y = alpha_y * var_y
    tol_x = max(_TINY, 1e-12 * float(eig_x[0]))
    tol_y = max(_TINY, 1e-12 * float(eig_y[0]))

    # Always filter SVD nullspace round-off modes so rank-deficient views cannot
    # leak arbitrary nullspace directions into weights, bases, or test scores.
    valid_x = eig_x > tol_x
    valid_y = eig_y > tol_y
    n_valid_x = int(np.sum(valid_x))
    n_valid_y = int(np.sum(valid_y))
    if n_valid_x == 0 or n_valid_y == 0:
        return A_out, B_out, c_out

    denom_x = np.where(valid_x, eig_x + lam_x, 1.0)
    denom_y = np.where(valid_y, eig_y + lam_y, 1.0)
    fx = np.where(valid_x, np.sqrt(np.maximum(eig_x, 0.0) / denom_x), 0.0)
    fy = np.where(valid_y, np.sqrt(np.maximum(eig_y, 0.0) / denom_y), 0.0)
    inv_sx = np.where(valid_x, 1.0 / np.sqrt(denom_x), 0.0)
    inv_sy = np.where(valid_y, 1.0 / np.sqrt(denom_y), 0.0)

    K = (fx[:, None] * cache["Uxy"]) * fy[None, :]
    P, c_vals, Qt = np.linalg.svd(K, full_matrices=False)
    m_eff = min(n_components, c_vals.size, n_valid_x, n_valid_y)
    if m_eff == 0:
        return A_out, B_out, c_out

    scale_x = cache["scale_x"]
    scale_y = cache["scale_y"]
    A_eff = ((cache["Vtx"].T * inv_sx[None, :]) @ P[:, :m_eff]) / scale_x
    B_eff = ((cache["Vty"].T * inv_sy[None, :]) @ Qt[:m_eff, :].T) / scale_y
    for j in range(m_eff):
        a_col = A_eff[:, j]
        pivot = int(np.argmax(np.abs(a_col)))
        if a_col[pivot] < 0.0:
            A_eff[:, j] = -a_col
            B_eff[:, j] = -B_eff[:, j]

    A_out[:, :m_eff] = A_eff
    B_out[:, :m_eff] = B_eff
    c_out[:m_eff] = np.clip(c_vals[:m_eff], 0.0, 1.0)
    return A_out, B_out, c_out


def _pair_pearson_corr(U: np.ndarray, V: np.ndarray) -> np.ndarray:
    """Compute column-wise signed Pearson correlation with scale-relative guard."""
    k = U.shape[1]
    out = np.full(k, np.nan, dtype=np.float64)
    if U.shape[0] < 2:
        return out
    for j in range(k):
        uj = U[:, j]
        vj = V[:, j]
        u = uj - float(np.mean(uj))
        v = vj - float(np.mean(vj))
        nu = float(np.linalg.norm(u))
        nv = float(np.linalg.norm(v))
        max_u = float(np.max(np.abs(uj))) if uj.size else 0.0
        max_v = float(np.max(np.abs(vj))) if vj.size else 0.0
        if nu <= max(_TINY, 1e-12 * max_u) or nv <= max(_TINY, 1e-12 * max_v):
            continue
        out[j] = float(np.clip(np.dot(u, v) / (nu * nv), -1.0, 1.0))
    return out


def _candidate_ridge_pairs(
    ridge_x: Optional[float],
    ridge_y: Optional[float],
    grid: np.ndarray,
) -> List[Tuple[float, float]]:
    if ridge_x is not None and ridge_y is not None:
        return [(ridge_x, ridge_y)]
    if ridge_x is None and ridge_y is None:
        return [(float(a), float(a)) for a in grid]
    if ridge_x is None:
        return [(float(a), float(ridge_y)) for a in grid]
    return [(float(ridge_x), float(a)) for a in grid]


def _fallback_ridge(candidates: List[Tuple[float, float]]) -> Tuple[float, float]:
    pos = [p for p in candidates if p[0] > 0.0 and p[1] > 0.0]
    return pos[len(pos) // 2] if pos else candidates[-1]


def _median_ridge(selected: np.ndarray) -> float:
    if selected.size > 0 and np.all(selected > 0.0):
        return float(np.exp(np.median(np.log(selected))))
    return float(np.median(selected))


def _make_inner_folds(
    n_tr: int,
    groups_tr: Optional[np.ndarray],
    gen: np.random.Generator,
) -> List[Tuple[np.ndarray, np.ndarray]]:
    if groups_tr is not None:
        n_u = len(np.unique(groups_tr))
        n_inner = min(3, n_u)
        if n_inner < 2:
            return []
        folds = _make_folds(n_tr, n_inner, groups_tr, gen)
    else:
        n_inner = min(3, n_tr // 2)
        if n_inner < 2:
            return []
        folds = _make_folds(n_tr, n_inner, None, gen)
    return [(tr, te) for tr, te in folds if len(tr) >= 3 and len(te) >= 2]


def _select_cca_ridge(
    X_tr: np.ndarray,
    Y_tr: np.ndarray,
    groups_tr: Optional[np.ndarray],
    candidates: List[Tuple[float, float]],
    n_components: int,
    standardize: bool,
    gen: np.random.Generator,
) -> Tuple[float, float, bool]:
    """Select relative ridge pair via inner CV maximizing held-out correlation."""
    if len(candidates) == 1:
        return candidates[0][0], candidates[0][1], False

    inner_folds = _make_inner_folds(X_tr.shape[0], groups_tr, gen)
    if not inner_folds:
        ax, ay = _fallback_ridge(candidates)
        return ax, ay, True

    scores = np.zeros(len(candidates), dtype=np.float64)
    counts = np.zeros(len(candidates), dtype=np.int64)
    denom_k = float(n_components)
    for in_tr, in_va in inner_folds:
        Xi_tr, Xi_va = _preprocess_view(X_tr[in_tr], X_tr[in_va], standardize)
        Yi_tr, Yi_va = _preprocess_view(Y_tr[in_tr], Y_tr[in_va], standardize)
        cache = _svd_cache(Xi_tr, Yi_tr)
        for idx, (ax, ay) in enumerate(candidates):
            A, B, _ = _solve_cca_from_cache(cache, ax, ay, n_components)
            corrs = _pair_pearson_corr(Xi_va @ A, Yi_va @ B)
            if np.any(np.isfinite(corrs)):
                # Penalize missing/dropped components as 0 over fixed denominator
                # n_components so dropping weaker trailing modes never inflates mean.
                scores[idx] += float(np.sum(np.where(np.isfinite(corrs), corrs, 0.0))) / denom_k
                counts[idx] += 1

    valid = counts > 0
    if not np.any(valid):
        ax, ay = _fallback_ridge(candidates)
        return ax, ay, True
    mean_scores = np.where(valid, scores / np.maximum(counts, 1), -np.inf)
    best_idx = int(np.argmax(mean_scores))
    return candidates[best_idx][0], candidates[best_idx][1], False


def _weighted_cv_summary(
    per_fold: np.ndarray,
    fold_sizes: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    """Observation-weighted mean and reliability-weight SEM across CV folds."""
    k = per_fold.shape[1]
    means = np.full(k, np.nan, dtype=np.float64)
    sems = np.full(k, np.nan, dtype=np.float64)
    for j in range(k):
        vals = per_fold[:, j]
        mask = np.isfinite(vals)
        if not np.any(mask):
            continue
        v = vals[mask]
        w = fold_sizes[mask].astype(np.float64)
        w = w / float(np.sum(w))
        mu = float(np.sum(w * v))
        means[j] = mu
        sum_w2 = float(np.sum(w * w))
        if v.size > 1 and (1.0 - sum_w2) > 1e-12:
            w_var = float(np.sum(w * (v - mu) ** 2)) / (1.0 - sum_w2)
            sems[j] = float(np.sqrt(max(0.0, w_var) * sum_w2))
        else:
            sems[j] = 0.0
    return means, sems


def _orthonormalize_weights(W: np.ndarray) -> np.ndarray:
    """Return canonical-order Euclidean-orthonormal basis via reorthogonalized MGS.

    Preserves nested subspaces so ``basis[:, :m]`` spans the leading ``m``
    linearly independent canonical weight vectors, without norm overflow or
    underflow on extreme-scale weight columns.
    """
    n_feat = W.shape[0]
    col_max = np.max(np.abs(W), axis=0) if W.size else np.zeros(0, dtype=np.float64)
    max_entry = float(np.max(col_max)) if col_max.size else 0.0
    if max_entry <= _TINY:
        return np.zeros((n_feat, 0), dtype=np.float64)

    col_tol = max(_TINY, 1e-12 * max_entry)
    basis_cols: List[np.ndarray] = []
    for j in range(W.shape[1]):
        m = float(col_max[j])
        if m <= col_tol:
            continue
        col_scaled = W[:, j] / m
        v = col_scaled / float(np.linalg.norm(col_scaled))
        for _ in range(2):
            for q in basis_cols:
                v = v - float(np.dot(q, v)) * q
        res_norm = float(np.linalg.norm(v))
        if res_norm <= 1e-12:
            continue
        v = v / res_norm
        if float(np.dot(v, col_scaled)) < 0.0:
            v = -v
        basis_cols.append(v)

    if not basis_cols:
        return np.zeros((n_feat, 0), dtype=np.float64)
    return np.column_stack(basis_cols)


def _evaluate_cv_cca(
    X: np.ndarray,
    Y: np.ndarray,
    folds: List[Tuple[np.ndarray, np.ndarray]],
    n_components: int,
    candidates: List[Tuple[float, float]],
    groups: Optional[np.ndarray],
    standardize: bool,
    gen: np.random.Generator,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    """Evaluate cross-validated regularized CCA across outer folds."""
    n_folds = len(folds)
    per_fold = np.full((n_folds, n_components), np.nan, dtype=np.float64)
    sel_rx = np.zeros(n_folds, dtype=np.float64)
    sel_ry = np.zeros(n_folds, dtype=np.float64)
    fallback_folds = 0

    for k, (tr, te) in enumerate(folds):
        groups_tr = None if groups is None else groups[tr]
        ax, ay, used_fb = _select_cca_ridge(
            X[tr], Y[tr], groups_tr, candidates, n_components, standardize, gen
        )
        sel_rx[k] = ax
        sel_ry[k] = ay
        if used_fb:
            fallback_folds += 1
        X_tr_p, X_te_p = _preprocess_view(X[tr], X[te], standardize)
        Y_tr_p, Y_te_p = _preprocess_view(Y[tr], Y[te], standardize)
        cache = _svd_cache(X_tr_p, Y_tr_p)
        A, B, _ = _solve_cca_from_cache(cache, ax, ay, n_components)
        per_fold[k] = _pair_pearson_corr(X_te_p @ A, Y_te_p @ B)

    return per_fold, sel_rx, sel_ry, fallback_folds


def _run_cca_surrogates(
    X: np.ndarray,
    Y: np.ndarray,
    folds: List[Tuple[np.ndarray, np.ndarray]],
    fold_sizes: np.ndarray,
    n_components: int,
    candidates: List[Tuple[float, float]],
    groups: Optional[np.ndarray],
    group_indices: Optional[List[np.ndarray]],
    standardize: bool,
    surrogate_method: str,
    n_surr: int,
    obs_cv: np.ndarray,
    gen: np.random.Generator,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, List[int]]:
    """Compute uncorrected one-sided global-null Phipson-Smyth surrogate p-values."""
    p_vals = np.full(n_components, np.nan, dtype=np.float64)
    s_means = np.full(n_components, np.nan, dtype=np.float64)
    s_stds = np.full(n_components, np.nan, dtype=np.float64)
    n_valid_list = [0] * n_components
    if not np.any(np.isfinite(obs_cv)):
        return p_vals, s_means, s_stds, n_valid_list

    surr_mat = np.full((n_surr, n_components), np.nan, dtype=np.float64)
    for b in range(n_surr):
        X_perm = _permute_source(X, group_indices, surrogate_method, gen)
        spf, _, _, _ = _evaluate_cv_cca(
            X_perm, Y, folds, n_components, candidates, groups, standardize, gen
        )
        s_mean, _ = _weighted_cv_summary(spf, fold_sizes)
        surr_mat[b] = s_mean

    for j in range(n_components):
        fin = surr_mat[np.isfinite(surr_mat[:, j]), j]
        n_valid_list[j] = int(fin.size)
        if fin.size == 0 or not np.isfinite(obs_cv[j]):
            continue
        n_ge = _count_at_least_as_extreme(fin, float(obs_cv[j]), "greater")
        p_vals[j] = float(_p_from_count(n_ge, int(fin.size), "greater"))
        s_means[j] = float(np.mean(fin))
        s_stds[j] = float(np.std(fin, ddof=1)) if fin.size > 1 else 0.0
    return p_vals, s_means, s_stds, n_valid_list


def canonical_correlation(
    X: np.ndarray,
    Y: np.ndarray,
    *,
    n_components: Optional[int] = None,
    ridge_x: Optional[float] = None,
    ridge_y: Optional[float] = None,
    ridge_grid: Optional[Sequence[float]] = None,
    n_folds: int = 5,
    groups: Optional[np.ndarray] = None,
    standardize: bool = False,
    n_surrogates: int,
    surrogate_method: str = "circular_shift",
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Union[str, Tuple[str, str]] = _OMITTED,
) -> CCAResult:
    """Estimate symmetric shared linear subspaces via regularized CV-CCA.

    Fits ridge-regularized canonical correlation analysis (Hotelling, 1936;
    Vinod, 1976; Hardoon et al., 2004; Semedo et al., 2020) in thin-SVD space
    with scale-invariant relative covariance penalties
    :math:`\\lambda_X = \\alpha_X \\operatorname{tr}(S_{XX}) / p` and
    :math:`\\lambda_Y = \\alpha_Y \\operatorname{tr}(S_{YY}) / q`. Centering,
    optional standardization, and ridge selection run strictly inside each
    training fold. Held-out correlations preserve training-fold sign so
    uncorrelated noise averages to zero.

    When ``n_surrogates > 0``, ``p_values[j]`` is an uncorrected one-sided
    (``greater``) Phipson-Smyth p-value testing component ``j`` against the
    ``j``-th component of the global independence null
    (:math:`H_0: \\Sigma_{XY} = 0`), not a sequential residual null given
    earlier components.

    CCA is symmetric and undirected: it measures shared linear correlation
    between ``X`` and ``Y``, not causal or monosynaptic interaction.

    Args:
        X: First population array of shape ``(n_obs, n_x)``.
        Y: Second population array of shape ``(n_obs, n_y)``.
        n_components: Number of canonical components to extract. Defaults to
            ``min(n_x, n_y, 5)``.
        ridge_x: Optional fixed non-negative relative ridge fraction for ``X``
            (``0.0`` recovers unregularized Hotelling CCA on full-rank data).
            When ``None``, selected inside each outer training fold over
            ``ridge_grid``.
        ridge_y: Optional fixed non-negative relative ridge fraction for ``Y``.
            When ``None``, selected inside each outer training fold over
            ``ridge_grid`` (tied symmetrically with ``ridge_x`` when both are
            ``None``).
        ridge_grid: Optional non-empty 1-D sequence of non-negative relative
            ridge fractions searched by inner CV when ``ridge_x`` or
            ``ridge_y`` is ``None``. Defaults to
            ``(1e-4, 1e-3, 1e-2, 1e-1, 1.0, 10.0, 100.0)``.
        n_folds: Number of outer cross-validation folds (integer >= 2).
        groups: Optional 1-D array of length ``n_obs`` assigning observations
            to independent trials or blocks so no group is split across folds.
            Grouped surrogate testing (``n_surrogates > 0``) requires equal
            group sizes.
        standardize: If ``True``, scale each feature to unit variance strictly
            inside each training fold before fitting CCA.
        n_surrogates: Number of surrogate null draws (``0`` skips significance
            testing; required keyword argument).
        surrogate_method: Null resampling scheme: ``"circular_shift"``
            (preserves sequential autocorrelation) or ``"row_shuffle"``
            (exchangeable observations or groups).
        rng: Random seed (``int``), ``numpy.random.Generator``, or ``None``
            for fresh OS entropy. Reproducible via ``result.seed_entropy``.
        signal_class: Signal modality class (one of ``SIGNAL_CLASSES`` or an
            equal 2-tuple; mixing distinct classes such as
            ``("spikes", "lfp")`` raises ``ValueError``).

    Returns:
        :class:`CCAResult` with cross-validated canonical correlations,
        canonical weights, canonical-order orthonormal subspaces ``x_basis``
        and ``y_basis``, canonical variates, and optional uncorrected
        one-sided global-null surrogate p-values.

    Raises:
        ValueError: On invalid shapes, boolean/complex/non-finite inputs,
            mismatched observation counts, invalid ``n_components``,
            ``ridge_x``, ``ridge_y``, ``ridge_grid``, ``n_folds``,
            ``groups``, ``standardize``, ``surrogate_method``, fold sizes too
            small for held-out correlation, or mixed ``signal_class``.
        TypeError: On invalid ``rng`` type or omitted ``n_surrogates``.

    References:
        Hotelling, H. (1936). Relations between two sets of variates.
        *Biometrika*, 28(3-4), 321-377. doi:10.1093/biomet/28.3-4.321

        Vinod, H. D. (1976). Canonical ridge and econometrics of joint
        production. *Journal of Econometrics*, 4(2), 147-166.
        doi:10.1016/0304-4076(76)90010-5

        Hardoon, D. R., Szedmák, S., & Shawe-Taylor, J. (2004). Canonical
        correlation analysis: An overview with application to learning methods.
        *Neural Computation*, 16(12), 2639-2664. doi:10.1162/0899766042321814

        Semedo, J. D., Gokcen, E., Machens, C. K., Kohn, A., & Yu, B. M.
        (2020). Statistical methods for dissecting interactions between brain
        areas. *Current Opinion in Neurobiology*, 65, 59-69.
        doi:10.1016/j.conb.2020.09.009

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. *Statistical Applications in Genetics and Molecular Biology*,
        9(1). doi:10.2202/1544-6115.1585
    """
    func_name = "canonical_correlation"
    _check_signal_class(func_name, signal_class, 2)

    X_arr = _validate_cca_matrix(X, "X", func_name)
    Y_arr = _validate_cca_matrix(Y, "Y", func_name)
    if X_arr.shape[0] != Y_arr.shape[0]:
        raise ValueError(
            f"{func_name}: X and Y must share n_obs; "
            f"got {X_arr.shape[0]} and {Y_arr.shape[0]}."
        )
    n_obs, n_x = X_arr.shape
    n_y = Y_arr.shape[1]

    if not isinstance(standardize, (bool, np.bool_)):
        raise ValueError(
            f"{func_name}: standardize must be a bool; got {standardize!r}."
        )
    std_flag = bool(standardize)

    n_folds_int = _check_nonbool_int(n_folds, "n_folds", 2, func_name)
    n_surr = _check_nonbool_int(n_surrogates, "n_surrogates", 0, func_name)

    max_k = min(n_x, n_y)
    if n_components is None:
        n_comp = min(max_k, 5)
    else:
        n_comp = _check_nonbool_int(n_components, "n_components", 1, func_name)
        if n_comp > max_k:
            raise ValueError(
                f"{func_name}: n_components ({n_comp}) exceeds min(n_x, n_y) ({max_k})."
            )

    rx_val = (
        None
        if ridge_x is None
        else _check_nonneg_real_scalar(ridge_x, "ridge_x", func_name)
    )
    ry_val = (
        None
        if ridge_y is None
        else _check_nonneg_real_scalar(ridge_y, "ridge_y", func_name)
    )
    grid_arr = _validate_cca_ridge_grid(ridge_grid, func_name)

    if surrogate_method not in _VALID_SURROGATE_METHODS:
        raise ValueError(
            f"{func_name}: surrogate_method must be one of {_VALID_SURROGATE_METHODS}; "
            f"got {surrogate_method!r}."
        )

    groups_arr, group_indices = _validate_cca_groups(
        groups, n_obs, n_folds_int, n_surr, func_name
    )

    gen, seed_entropy = recorded_rng(rng, func_name)
    folds = _make_folds(n_obs, n_folds_int, groups_arr, gen)
    fold_sizes = np.array([len(te) for _, te in folds], dtype=np.int64)
    min_te = int(np.min(fold_sizes))
    min_tr = min(len(tr) for tr, _ in folds)
    if min_te < 2 or min_tr < 3:
        raise ValueError(
            f"{func_name}: each CV fold needs >= 3 training and >= 2 test "
            f"observations; got min_train={min_tr}, min_test={min_te}."
        )

    candidates = _candidate_ridge_pairs(rx_val, ry_val, grid_arr)
    cv_per_fold, sel_rx, sel_ry, fallback_folds = _evaluate_cv_cca(
        X_arr, Y_arr, folds, n_comp, candidates, groups_arr, std_flag, gen
    )
    cv_mean, cv_sem = _weighted_cv_summary(cv_per_fold, fold_sizes)

    # Full-data refit using geometric median of positive outer-fold ridges.
    ax_full = _median_ridge(sel_rx) if rx_val is None else rx_val
    ay_full = _median_ridge(sel_ry) if ry_val is None else ry_val
    X_full_p, _ = _preprocess_view(X_arr, None, std_flag)
    Y_full_p, _ = _preprocess_view(Y_arr, None, std_flag)
    full_cache = _svd_cache(X_full_p, Y_full_p)
    x_weights, y_weights, reg_corrs = _solve_cca_from_cache(
        full_cache, ax_full, ay_full, n_comp
    )
    x_scores = X_full_p @ x_weights
    y_scores = Y_full_p @ y_weights
    train_corrs = _pair_pearson_corr(x_scores, y_scores)
    x_basis = _orthonormalize_weights(x_weights)
    y_basis = _orthonormalize_weights(y_weights)

    p_values: Optional[np.ndarray] = None
    surr_mean: Optional[np.ndarray] = None
    surr_std: Optional[np.ndarray] = None
    n_valid_surr: Optional[List[int]] = None
    if n_surr > 0:
        p_values, surr_mean, surr_std, n_valid_surr = _run_cca_surrogates(
            X_arr, Y_arr, folds, fold_sizes, n_comp, candidates,
            groups_arr, group_indices, std_flag, surrogate_method,
            n_surr, cv_mean, gen,
        )

    diagnostics: Dict[str, Any] = {
        "grouped_cv": groups_arr is not None,
        "n_unique_groups": None if groups_arr is None else len(np.unique(groups_arr)),
        "inner_cv_fallback_folds": int(fallback_folds),
        "full_ridge_x": float(ax_full),
        "full_ridge_y": float(ay_full),
        "degenerate_x": bool(full_cache["degenerate_x"]),
        "degenerate_y": bool(full_cache["degenerate_y"]),
        "n_valid_x_basis": int(x_basis.shape[1]),
        "n_valid_y_basis": int(y_basis.shape[1]),
        "n_valid_surrogates_per_component": n_valid_surr,
    }
    params: Dict[str, Any] = {
        "n_components": n_comp,
        "ridge_x": rx_val,
        "ridge_y": ry_val,
        "ridge_grid": [float(v) for v in grid_arr],
        "n_folds": n_folds_int,
        "standardize": std_flag,
        "n_surrogates": n_surr,
        "surrogate_method": surrogate_method,
        "surrogate_scheme": surrogate_method,
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": None if signal_class is _OMITTED else signal_class,
    }
    return CCAResult(
        cv_correlations=cv_mean,
        cv_correlations_sem=cv_sem,
        cv_correlations_per_fold=cv_per_fold,
        train_correlations=train_corrs,
        regularized_correlations=reg_corrs,
        x_weights=x_weights,
        y_weights=y_weights,
        x_basis=x_basis,
        y_basis=y_basis,
        x_scores=x_scores,
        y_scores=y_scores,
        ridge_x_selected_per_fold=sel_rx,
        ridge_y_selected_per_fold=sel_ry,
        p_values=p_values,
        surrogate_mean=surr_mean,
        surrogate_std=surr_std,
        seed_entropy=int(seed_entropy),
        n_obs=n_obs,
        n_x=n_x,
        n_y=n_y,
        n_components=n_comp,
        params=params,
        diagnostics=diagnostics,
    )
