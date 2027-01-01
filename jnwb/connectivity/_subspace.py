"""Communication subspace analysis via cross-validated reduced-rank regression.

Implements ridge-regularized reduced-rank regression (Semedo et al., 2019) to
estimate the dimensionality and basis of predictive interactions from a source
population ``X`` to a target population ``Y``.

References:
    Semedo, J. D., Zandvakili, A., Machens, C. K., Yu, B. M., & Kohn, A. (2019).
    Cortical areas interact through a communication subspace. *Neuron*, 102(1),
    249-259.e4. doi:10.1016/j.neuron.2019.01.026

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
from .._spread import r_squared
from .._units import _OMITTED, _check_signal_class
from ..permutation import _count_at_least_as_extreme, _p_from_count

__all__ = [
    "CommunicationSubspaceResult",
    "communication_subspace",
]

_DEFAULT_RIDGE_MULTIPLIERS: Tuple[float, ...] = (
    0.0,
    1e-4,
    1e-3,
    1e-2,
    1e-1,
    1.0,
    10.0,
    100.0,
    1000.0,
)
_VALID_SURROGATE_METHODS = ("circular_shift", "row_shuffle")


@dataclass
class CommunicationSubspaceResult(DictAccessMixin):
    """Result of :func:`communication_subspace`.

    Attributes:
        optimal_rank: Smallest rank within 1 SEM of peak cross-validated
            :math:`R^2` (Semedo et al., 2019 1-SE rule). Equals ``0`` when the
            zero-rank mean baseline lies within 1 SEM of peak performance.
        max_r2_rank: 1-based rank achieving the highest mean CV :math:`R^2`,
            or ``0`` if all ranks have non-finite :math:`R^2`.
        predictive_r2: Mean CV :math:`R^2` at ``optimal_rank`` (``0.0`` when
            ``optimal_rank == 0``).
        peak_r2: Maximum mean CV :math:`R^2` across ranks ``1..max_rank``.
        full_rank_r2: Mean CV :math:`R^2` of unreduced ridge regression.
        full_rank_r2_sem: Standard error of full-rank ridge CV :math:`R^2`
            across folds.
        r2_by_rank: Mean cross-validated :math:`R^2` for ranks ``1..max_rank``.
        r2_sem_by_rank: Standard error of CV :math:`R^2` across folds per rank.
        r2_per_fold: Per-fold CV :math:`R^2` array of shape
            ``(n_folds, max_rank)``.
        ridge_selected_per_fold: Ridge penalty chosen inside each training fold.
        source_basis: Orthonormal source predictive dimensions of shape
            ``(n_source, optimal_rank)``.
        target_basis: Orthonormal target predictive dimensions of shape
            ``(n_target, optimal_rank)``.
        regression_matrix: Full-data reduced-rank regression matrix of shape
            ``(n_source, n_target)`` at ``optimal_rank``.
        p_value: Exact Monte Carlo surrogate p-value on ``peak_r2`` when
            ``n_surrogates > 0``, else ``None``.
        surrogate_peak_r2_mean: Mean surrogate ``peak_r2`` when
            ``n_surrogates > 0``, else ``None``.
        surrogate_peak_r2_std: Standard deviation of surrogate ``peak_r2`` when
            ``n_surrogates > 0``, else ``None``.
        seed_entropy: Integer entropy reproducing fold assignments and
            surrogates when passed back as ``rng=``.
        n_obs: Number of observations.
        n_source: Number of source features.
        n_target: Number of target features.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: Convergence, grouping, and variance notes.
    """

    optimal_rank: int
    max_r2_rank: int
    predictive_r2: float
    peak_r2: float
    full_rank_r2: float
    full_rank_r2_sem: float
    r2_by_rank: np.ndarray
    r2_sem_by_rank: np.ndarray
    r2_per_fold: np.ndarray
    ridge_selected_per_fold: np.ndarray
    source_basis: np.ndarray
    target_basis: np.ndarray
    regression_matrix: np.ndarray
    p_value: Optional[float]
    surrogate_peak_r2_mean: Optional[float]
    surrogate_peak_r2_std: Optional[float]
    seed_entropy: int
    n_obs: int
    n_source: int
    n_target: int
    params: Dict[str, Any] = field(default_factory=dict)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "optimal_rank": int(self.optimal_rank),
            "max_r2_rank": int(self.max_r2_rank),
            "predictive_r2": float(self.predictive_r2),
            "peak_r2": float(self.peak_r2),
            "full_rank_r2": float(self.full_rank_r2),
            "full_rank_r2_sem": float(self.full_rank_r2_sem),
            "r2_by_rank": self.r2_by_rank.tolist(),
            "r2_sem_by_rank": self.r2_sem_by_rank.tolist(),
            "r2_per_fold": self.r2_per_fold.tolist(),
            "ridge_selected_per_fold": self.ridge_selected_per_fold.tolist(),
            "source_basis": self.source_basis.tolist(),
            "target_basis": self.target_basis.tolist(),
            "regression_matrix": self.regression_matrix.tolist(),
            "p_value": None if self.p_value is None else float(self.p_value),
            "surrogate_peak_r2_mean": (
                None if self.surrogate_peak_r2_mean is None else float(self.surrogate_peak_r2_mean)
            ),
            "surrogate_peak_r2_std": (
                None if self.surrogate_peak_r2_std is None else float(self.surrogate_peak_r2_std)
            ),
            "seed_entropy": int(self.seed_entropy),
            "n_obs": int(self.n_obs),
            "n_source": int(self.n_source),
            "n_target": int(self.n_target),
            "params": dict(self.params),
            "diagnostics": dict(self.diagnostics),
        }


def _validate_2d_finite(arr: Any, name: str, func_name: str) -> np.ndarray:
    raw = np.asarray(arr)
    if np.iscomplexobj(raw):
        raise ValueError(f"{func_name}: {name} must be real-valued; got complex dtype {raw.dtype}.")
    a = np.asarray(raw, dtype=np.float64)
    if a.ndim != 2 or a.shape[0] < 2 or a.shape[1] < 1:
        raise ValueError(
            f"{func_name}: {name} must be a 2-D array (n_obs, n_features) with "
            f"n_obs >= 2 and n_features >= 1; got shape {a.shape}."
        )
    if not np.all(np.isfinite(a)):
        raise ValueError(
            f"{func_name}: {name} contains {int(np.sum(~np.isfinite(a)))} non-finite value(s)."
        )
    return a


def _make_folds(
    n_obs: int,
    n_folds: int,
    groups: Optional[np.ndarray],
    gen: np.random.Generator,
) -> List[Tuple[np.ndarray, np.ndarray]]:
    """Build deterministic (train_idx, test_idx) splits, respecting groups when supplied."""
    if groups is None:
        order = gen.permutation(n_obs)
        buckets = np.array_split(order, n_folds)
        folds: List[Tuple[np.ndarray, np.ndarray]] = []
        for k in range(n_folds):
            te = np.sort(buckets[k])
            tr = np.sort(np.concatenate([buckets[j] for j in range(n_folds) if j != k]))
            folds.append((tr, te))
        return folds

    uniq = np.unique(groups)
    perm_u = uniq[gen.permutation(len(uniq))]
    u_buckets = np.array_split(perm_u, n_folds)
    folds = []
    for k in range(n_folds):
        te_mask = np.isin(groups, u_buckets[k])
        te = np.flatnonzero(te_mask)
        tr = np.flatnonzero(~te_mask)
        folds.append((tr, te))
    return folds


def _candidate_ridges(
    X_tr: np.ndarray,
    ridge_grid: Optional[Sequence[float]],
) -> np.ndarray:
    if ridge_grid is not None:
        return np.asarray(ridge_grid, dtype=np.float64)
    scale = float(np.sum(X_tr * X_tr)) / max(1, X_tr.shape[1])
    if scale <= 0.0:
        return np.array([1.0], dtype=np.float64)
    return np.asarray(_DEFAULT_RIDGE_MULTIPLIERS, dtype=np.float64) * scale


def _scale_tol(s2: np.ndarray) -> float:
    s2_max = float(s2[0]) if s2.size else 0.0
    return max(float(np.finfo(np.float64).tiny), 1e-12 * s2_max)


def _select_ridge_loo(
    U: np.ndarray,
    s: np.ndarray,
    Y_tr: np.ndarray,
    candidates: np.ndarray,
) -> float:
    """Exact leave-one-out PRESS selection in SVD space (zero outer-test leakage).

    Includes the exact ``1 / n_tr`` unpenalized-intercept leverage term from
    within-fold centering so interpolating OLS (``lam == 0`` with
    ``p >= n_tr - 1``) produces leverage ``h_i = 1`` and is skipped rather than
    appearing to achieve zero LOO error.
    """
    n_tr = U.shape[0]
    s2 = s * s
    tol = _scale_tol(s2)
    UtY = U.T @ Y_tr
    U2 = U * U
    intercept_h = 1.0 / float(n_tr)
    best_lam = float(candidates[-1])
    best_press = np.inf

    for lam in candidates:
        if lam == 0.0:
            valid = s2 > tol
        else:
            valid = (s2 + lam) > tol
        if not np.any(valid):
            continue
        denom = s2 + lam
        w = np.zeros_like(s2)
        w[valid] = s2[valid] / denom[valid]
        h = intercept_h + (U2 @ w)
        one_minus_h = 1.0 - h
        if np.any(one_minus_h < 1e-8):
            # Exact or near-exact interpolation (e.g. lam=0 when p >= n_tr - 1): LOO undefined.
            continue
        Y_hat = U @ (w[:, None] * UtY)
        resid = (Y_tr - Y_hat) / one_minus_h[:, None]
        press = float(np.sum(resid * resid))
        if np.isfinite(press) and press < best_press:
            best_press = press
            best_lam = float(lam)

    if not np.isfinite(best_press):
        positive = candidates[candidates > 0.0]
        return float(positive[0]) if positive.size else float(candidates[-1])
    return best_lam


def _select_ridge_grouped(
    X_tr: np.ndarray,
    Y_tr: np.ndarray,
    groups_tr: np.ndarray,
    candidates: np.ndarray,
    inner_gen: np.random.Generator,
) -> float:
    """Inner grouped CV for ridge penalty selection when groups are present."""
    uniq = np.unique(groups_tr)
    n_inner = min(5, len(uniq))
    if n_inner < 2:
        U, s, _ = np.linalg.svd(X_tr, full_matrices=False)
        return _select_ridge_loo(U, s, Y_tr, candidates)

    perm_u = uniq[inner_gen.permutation(len(uniq))]
    u_buckets = np.array_split(perm_u, n_inner)
    inner_losses = np.zeros(len(candidates), dtype=np.float64)
    valid_counts = np.zeros(len(candidates), dtype=np.int64)

    for k in range(n_inner):
        val_mask = np.isin(groups_tr, u_buckets[k])
        X_in_tr, Y_in_tr = X_tr[~val_mask], Y_tr[~val_mask]
        X_in_va, Y_in_va = X_tr[val_mask], Y_tr[val_mask]
        mu_x = X_in_tr.mean(axis=0, keepdims=True)
        mu_y = Y_in_tr.mean(axis=0, keepdims=True)
        Xc_tr, Yc_tr = X_in_tr - mu_x, Y_in_tr - mu_y
        Xc_va, Yc_va = X_in_va - mu_x, Y_in_va - mu_y
        U, s, Vt = np.linalg.svd(Xc_tr, full_matrices=False)
        s2 = s * s
        tol = _scale_tol(s2)
        UtY = U.T @ Yc_tr
        XV = Xc_va @ Vt.T
        for i, lam in enumerate(candidates):
            if lam == 0.0 and Xc_tr.shape[1] >= Xc_tr.shape[0] - 1:
                continue
            denom = s2 + lam
            valid = (s2 > tol) if lam == 0.0 else (denom > tol)
            filt = np.where(valid, s / np.where(valid, denom, 1.0), 0.0)
            Y_pred = XV @ (filt[:, None] * UtY)
            diff = Yc_va - Y_pred
            inner_losses[i] += float(np.sum(diff * diff))
            valid_counts[i] += 1

    valid = valid_counts > 0
    if not np.any(valid):
        positive = candidates[candidates > 0.0]
        return float(positive[0]) if positive.size else float(candidates[-1])
    mean_losses = np.where(valid, inner_losses / np.maximum(valid_counts, 1), np.inf)
    return float(candidates[int(np.argmin(mean_losses))])


def _fit_ridge_from_svd(
    U: np.ndarray,
    s: np.ndarray,
    Vt: np.ndarray,
    Y_tr: np.ndarray,
    lam: float,
) -> np.ndarray:
    s2 = s * s
    tol = _scale_tol(s2)
    denom = s2 + lam
    valid = (s2 > tol) if lam == 0.0 else (denom > tol)
    filt = np.where(valid, s / np.where(valid, denom, 1.0), 0.0)
    return (Vt.T * filt[None, :]) @ (U.T @ Y_tr)


def _evaluate_cv_rrr(
    X: np.ndarray,
    Y: np.ndarray,
    folds: List[Tuple[np.ndarray, np.ndarray]],
    max_rank: int,
    ridge_grid: Optional[Sequence[float]],
    groups: Optional[np.ndarray],
    inner_seed: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Evaluate cross-validated reduced-rank regression across folds."""
    n_folds = len(folds)
    r2_per_fold = np.full((n_folds, max_rank), np.nan, dtype=np.float64)
    full_r2_per_fold = np.full(n_folds, np.nan, dtype=np.float64)
    selected_ridges = np.zeros(n_folds, dtype=np.float64)
    inner_gen = np.random.default_rng(inner_seed)

    for k, (tr, te) in enumerate(folds):
        X_tr_raw, Y_tr_raw = X[tr], Y[tr]
        X_te_raw, Y_te_raw = X[te], Y[te]

        # Strictly inside-fold centering (zero leakage).
        mu_x = X_tr_raw.mean(axis=0, keepdims=True)
        mu_y = Y_tr_raw.mean(axis=0, keepdims=True)
        X_tr = X_tr_raw - mu_x
        Y_tr = Y_tr_raw - mu_y
        X_te = X_te_raw - mu_x
        Y_te = Y_te_raw - mu_y

        ss_tot = float(np.sum(Y_te * Y_te))
        U, s, Vt = np.linalg.svd(X_tr, full_matrices=False)
        candidates = _candidate_ridges(X_tr, ridge_grid)
        if groups is not None:
            lam = _select_ridge_grouped(X_tr, Y_tr, groups[tr], candidates, inner_gen)
        else:
            lam = _select_ridge_loo(U, s, Y_tr, candidates)
        selected_ridges[k] = lam

        if ss_tot <= 0.0:
            continue

        B_ridge = _fit_ridge_from_svd(U, s, Vt, Y_tr, lam)
        Y_te_full = X_te @ B_ridge
        diff_full = Y_te - Y_te_full
        full_r2_per_fold[k] = r_squared(float(np.sum(diff_full * diff_full)), ss_tot)

        Y_hat_tr = X_tr @ B_ridge
        _, _, Vt_yhat = np.linalg.svd(Y_hat_tr, full_matrices=False)
        avail_rank = Vt_yhat.shape[0]
        # Project full test predictions incrementally onto top-r target predictive directions:
        # X_te @ B_ridge @ V_r @ V_r^T = (Y_te_full @ V_r) @ V_r^T.
        proj_scores = Y_te_full @ Vt_yhat.T  # (n_te, avail_rank)
        Y_te_rank = np.zeros_like(Y_te)
        for r in range(1, max_rank + 1):
            if r <= avail_rank:
                Y_te_rank = Y_te_rank + np.outer(proj_scores[:, r - 1], Vt_yhat[r - 1])
            diff_r = Y_te - Y_te_rank
            r2_per_fold[k, r - 1] = r_squared(float(np.sum(diff_r * diff_r)), ss_tot)

    return r2_per_fold, full_r2_per_fold, selected_ridges


def _prepare_group_indices(
    groups: Optional[np.ndarray],
    func_name: str,
) -> Optional[List[np.ndarray]]:
    """Return index arrays per group in first-appearance order; require equal sizes for block resampling."""
    if groups is None:
        return None
    _, first_idx = np.unique(groups, return_index=True)
    ordered_groups = groups[np.sort(first_idx)]
    idx_by_g = [np.flatnonzero(groups == g) for g in ordered_groups]
    sizes = {len(ix) for ix in idx_by_g}
    if len(sizes) > 1:
        raise ValueError(
            f"{func_name}: grouped surrogate testing requires equal group sizes so whole blocks "
            f"remain aligned with CV folds; got distinct group sizes {sorted(sizes)}."
        )
    return idx_by_g


def _permute_source(
    X: np.ndarray,
    group_indices: Optional[List[np.ndarray]],
    method: str,
    gen: np.random.Generator,
) -> np.ndarray:
    """Break X-Y alignment while preserving within-group blocks and CV fold alignment."""
    n_obs = X.shape[0]
    if group_indices is None:
        if method == "circular_shift":
            shift = int(gen.integers(1, n_obs))
            return np.roll(X, shift, axis=0)
        return X[gen.permutation(n_obs)]

    n_g = len(group_indices)
    if method == "circular_shift":
        shift = int(gen.integers(1, n_g))
        src_order = [(i - shift) % n_g for i in range(n_g)]
    else:
        src_order = list(gen.permutation(n_g))
    X_out = np.empty_like(X)
    for dst_i, src_i in enumerate(src_order):
        X_out[group_indices[dst_i]] = X[group_indices[src_i]]
    return X_out


def communication_subspace(
    X: np.ndarray,
    Y: np.ndarray,
    *,
    max_rank: Optional[int] = None,
    n_folds: int = 5,
    ridge_grid: Optional[Sequence[float]] = None,
    groups: Optional[np.ndarray] = None,
    n_surrogates: int,
    surrogate_method: str = "circular_shift",
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Union[str, Tuple[str, str]] = _OMITTED,
) -> CommunicationSubspaceResult:
    """Estimate a low-dimensional predictive communication subspace from ``X`` to ``Y``.

    Fits cross-validated ridge-regularized reduced-rank regression using the
    two-step ridge-projected SVD formulation (Semedo et al., 2019: right
    singular vectors of ``X @ B_ridge``). Centering and ridge regularization
    selection are performed strictly inside each training fold. Optimal
    subspace dimensionality is chosen via the 1-SE rule (smallest rank within
    one cross-validation SEM of peak :math:`R^2`, returning ``0`` when the
    zero-rank intercept baseline lies within 1 SEM of peak performance).

    This estimator is directional in predictive sense (predicting ``Y`` from
    ``X``); it measures shared predictive variance and does not establish
    monosynaptic or causal connectivity.

    Args:
        X: Source activity array of shape ``(n_obs, n_source)``.
        Y: Target activity array of shape ``(n_obs, n_target)``.
        max_rank: Maximum subspace rank to evaluate. Defaults to
            ``min(n_source, n_target, min_train_size - 1)``.
        n_folds: Number of cross-validation folds (integer >= 2).
        ridge_grid: Optional non-negative sequence of ridge penalties. When
            ``None``, evaluates a scale-normalized logarithmic grid inside each
            training fold.
        groups: Optional 1-D array of length ``n_obs`` assigning observations to
            independent blocks/trials so observations from the same group are
            never split across train and test folds. Grouped surrogate testing
            (``n_surrogates > 0``) requires equal group sizes so whole blocks
            remain aligned with CV folds.
        n_surrogates: Number of surrogate null draws (``0`` skips significance
            testing; required keyword argument).
        surrogate_method: Null resampling scheme: ``"circular_shift"``
            (preserves sequential autocorrelation) or ``"row_shuffle"``
            (exchangeable observations or groups).
        rng: Random seed (``int``), ``numpy.random.Generator``, or ``None`` for
            fresh OS entropy. Reproducible via ``result.seed_entropy``.
        signal_class: Signal modality class (one of ``SIGNAL_CLASSES`` or an
            equal 2-tuple; mixing distinct classes such as
            ``("spikes", "lfp")`` raises ``ValueError``).

    Returns:
        :class:`CommunicationSubspaceResult` with CV :math:`R^2` curves,
        1-SE ``optimal_rank``, orthonormal ``source_basis`` and
        ``target_basis``, full-data ``regression_matrix``, and optional
        surrogate p-value.

    Raises:
        ValueError: On invalid shapes, complex or non-finite inputs, mismatched
            observation counts, invalid ``n_folds``/``max_rank``/``ridge_grid``
            /``surrogate_method``, unequal group sizes with
            ``n_surrogates > 0``, or mixed ``signal_class``.
        TypeError: On invalid ``rng`` type (e.g. ``float`` or ``bool``).

    References:
        Semedo, J. D., Zandvakili, A., Machens, C. K., Yu, B. M., & Kohn, A.
        (2019). Cortical areas interact through a communication subspace.
        *Neuron*, 102(1), 249-259.e4. doi:10.1016/j.neuron.2019.01.026

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. *Statistical Applications in Genetics and Molecular Biology*,
        9(1). doi:10.2202/1544-6115.1585
    """
    func_name = "communication_subspace"
    _check_signal_class(func_name, signal_class, 2)

    X_arr = _validate_2d_finite(X, "X", func_name)
    Y_arr = _validate_2d_finite(Y, "Y", func_name)
    if X_arr.shape[0] != Y_arr.shape[0]:
        raise ValueError(
            f"{func_name}: X and Y must share n_obs; got {X_arr.shape[0]} and {Y_arr.shape[0]}."
        )
    n_obs, n_source = X_arr.shape
    n_target = Y_arr.shape[1]

    if isinstance(n_folds, (bool, np.bool_)) or not isinstance(n_folds, (int, np.integer)) or int(n_folds) < 2:
        raise ValueError(f"{func_name}: n_folds must be an integer >= 2; got {n_folds!r}.")
    n_folds_int = int(n_folds)

    if isinstance(n_surrogates, (bool, np.bool_)) or not isinstance(n_surrogates, (int, np.integer)) or int(n_surrogates) < 0:
        raise ValueError(f"{func_name}: n_surrogates must be an integer >= 0; got {n_surrogates!r}.")
    n_surr = int(n_surrogates)

    groups_arr: Optional[np.ndarray] = None
    group_indices: Optional[List[np.ndarray]] = None
    if groups is not None:
        groups_arr = np.asarray(groups)
        if groups_arr.ndim != 1 or groups_arr.shape[0] != n_obs:
            raise ValueError(
                f"{func_name}: groups must be a 1-D array of length {n_obs}; got shape {groups_arr.shape}."
            )
        if np.issubdtype(groups_arr.dtype, np.floating) and not np.all(np.isfinite(groups_arr)):
            raise ValueError(f"{func_name}: groups contains non-finite values (NaN or Inf).")
        n_groups = len(np.unique(groups_arr))
        if n_groups < n_folds_int:
            raise ValueError(
                f"{func_name}: n_folds ({n_folds_int}) exceeds unique groups ({n_groups})."
            )
        if n_surr > 0:
            group_indices = _prepare_group_indices(groups_arr, func_name)
    elif n_obs < n_folds_int:
        raise ValueError(f"{func_name}: n_folds ({n_folds_int}) exceeds n_obs ({n_obs}).")

    if ridge_grid is not None:
        rg_raw = np.asarray(ridge_grid)
        if np.iscomplexobj(rg_raw):
            raise ValueError(f"{func_name}: ridge_grid must be real-valued.")
        rg = np.asarray(rg_raw, dtype=np.float64)
        if rg.ndim != 1 or rg.size == 0 or not np.all(np.isfinite(rg)) or np.any(rg < 0.0):
            raise ValueError(f"{func_name}: ridge_grid must be a non-empty 1-D sequence of finite values >= 0.")

    if surrogate_method not in _VALID_SURROGATE_METHODS:
        raise ValueError(
            f"{func_name}: surrogate_method must be one of {_VALID_SURROGATE_METHODS}; got {surrogate_method!r}."
        )

    gen, seed_entropy = recorded_rng(rng, func_name)
    folds = _make_folds(n_obs, n_folds_int, groups_arr, gen)
    inner_seed = int(gen.integers(0, 2**63 - 1))
    min_train = min(len(tr) for tr, _ in folds)
    rank_cap = max(1, min(n_source, n_target, max(1, min_train - 1)))

    if max_rank is None:
        max_rank_int = rank_cap
    else:
        if isinstance(max_rank, (bool, np.bool_)) or not isinstance(max_rank, (int, np.integer)) or int(max_rank) < 1:
            raise ValueError(f"{func_name}: max_rank must be an integer >= 1 or None; got {max_rank!r}.")
        max_rank_int = min(int(max_rank), min(n_source, n_target))

    r2_per_fold, full_r2_per_fold, selected_ridges = _evaluate_cv_rrr(
        X_arr, Y_arr, folds, max_rank_int, ridge_grid, groups_arr, inner_seed
    )

    finite_cols = np.any(np.isfinite(r2_per_fold), axis=0)
    r2_by_rank = np.full(max_rank_int, np.nan, dtype=np.float64)
    r2_sem_by_rank = np.full(max_rank_int, np.nan, dtype=np.float64)
    for j in range(max_rank_int):
        vals = r2_per_fold[:, j]
        vals = vals[np.isfinite(vals)]
        if vals.size >= 1:
            r2_by_rank[j] = float(np.mean(vals))
            r2_sem_by_rank[j] = float(np.std(vals, ddof=1) / np.sqrt(vals.size)) if vals.size > 1 else 0.0

    full_vals = full_r2_per_fold[np.isfinite(full_r2_per_fold)]
    full_rank_r2 = float(np.mean(full_vals)) if full_vals.size >= 1 else float("nan")
    full_rank_r2_sem = (
        float(np.std(full_vals, ddof=1) / np.sqrt(full_vals.size))
        if full_vals.size > 1
        else (0.0 if full_vals.size == 1 else float("nan"))
    )

    if not np.any(finite_cols):
        max_r2_rank = 0
        optimal_rank = 0
        peak_r2 = float("nan")
        predictive_r2 = float("nan")
    else:
        best_idx = int(np.nanargmax(r2_by_rank))
        max_r2_rank = best_idx + 1
        peak_r2 = float(r2_by_rank[best_idx])
        sem_at_peak = float(r2_sem_by_rank[best_idx]) if np.isfinite(r2_sem_by_rank[best_idx]) else 0.0
        threshold = peak_r2 - sem_at_peak
        # Rank 0 (mean baseline) achieves R^2 = 0.0; if threshold <= 0, no predictive subspace.
        if threshold <= 0.0:
            optimal_rank = 0
            predictive_r2 = 0.0
        else:
            passing = np.flatnonzero(np.isfinite(r2_by_rank) & (r2_by_rank >= threshold))
            optimal_rank = int(passing[0]) + 1 if passing.size else max_r2_rank
            predictive_r2 = float(r2_by_rank[optimal_rank - 1])

    # Full-data refit at optimal_rank using median CV ridge penalty.
    Xc = X_arr - X_arr.mean(axis=0, keepdims=True)
    Yc = Y_arr - Y_arr.mean(axis=0, keepdims=True)
    if optimal_rank == 0:
        source_basis = np.zeros((n_source, 0), dtype=np.float64)
        target_basis = np.zeros((n_target, 0), dtype=np.float64)
        B_opt = np.zeros((n_source, n_target), dtype=np.float64)
    else:
        U_full, s_full, Vt_full = np.linalg.svd(Xc, full_matrices=False)
        lam_full = float(np.median(selected_ridges))
        B_full = _fit_ridge_from_svd(U_full, s_full, Vt_full, Yc, lam_full)
        Y_hat_full = Xc @ B_full
        _, _, Vt_y = np.linalg.svd(Y_hat_full, full_matrices=False)
        r_eff = min(optimal_rank, Vt_y.shape[0])
        V_r = Vt_y[:r_eff].T  # (n_target, r_eff), orthonormal columns
        B_opt = B_full @ V_r @ V_r.T
        U_b, _, _ = np.linalg.svd(B_opt, full_matrices=False)
        source_basis = U_b[:, :r_eff]
        target_basis = V_r

    p_value: Optional[float] = None
    surr_mean: Optional[float] = None
    surr_std: Optional[float] = None
    if n_surr > 0 and np.isfinite(peak_r2):
        surr_peaks = np.empty(n_surr, dtype=np.float64)
        for b in range(n_surr):
            X_perm = _permute_source(X_arr, group_indices, surrogate_method, gen)
            surr_inner_seed = int(gen.integers(0, 2**63 - 1))
            sr2, _, _ = _evaluate_cv_rrr(
                X_perm, Y_arr, folds, max_rank_int, ridge_grid, groups_arr, surr_inner_seed
            )
            col_means = np.nanmean(sr2, axis=0)
            surr_peaks[b] = float(np.nanmax(col_means)) if np.any(np.isfinite(col_means)) else float("nan")
        finite_surr = surr_peaks[np.isfinite(surr_peaks)]
        if finite_surr.size > 0:
            n_ge = _count_at_least_as_extreme(finite_surr, peak_r2, "greater")
            p_value = float(_p_from_count(n_ge, int(finite_surr.size), "greater"))
            surr_mean = float(np.mean(finite_surr))
            surr_std = float(np.std(finite_surr, ddof=1)) if finite_surr.size > 1 else 0.0

    diagnostics: Dict[str, Any] = {
        "grouped_cv": groups_arr is not None,
        "n_unique_groups": None if groups_arr is None else int(len(np.unique(groups_arr))),
        "constant_target_folds": int(np.sum(~np.isfinite(full_r2_per_fold))),
        "one_se_threshold": float(peak_r2 - r2_sem_by_rank[max_r2_rank - 1]) if max_r2_rank > 0 else float("nan"),
        "rrr_formulation": "two_step_ridge_projected_svd",
    }
    params: Dict[str, Any] = {
        "max_rank": max_rank_int,
        "n_folds": n_folds_int,
        "ridge_grid": None if ridge_grid is None else [float(v) for v in ridge_grid],
        "n_surrogates": n_surr,
        "surrogate_method": surrogate_method,
        "surrogate_scheme": surrogate_method,
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": None if signal_class is _OMITTED else signal_class,
    }
    return CommunicationSubspaceResult(
        optimal_rank=optimal_rank,
        max_r2_rank=max_r2_rank,
        predictive_r2=predictive_r2,
        peak_r2=peak_r2,
        full_rank_r2=full_rank_r2,
        full_rank_r2_sem=full_rank_r2_sem,
        r2_by_rank=r2_by_rank,
        r2_sem_by_rank=r2_sem_by_rank,
        r2_per_fold=r2_per_fold,
        ridge_selected_per_fold=selected_ridges,
        source_basis=source_basis,
        target_basis=target_basis,
        regression_matrix=B_opt,
        p_value=p_value,
        surrogate_peak_r2_mean=surr_mean,
        surrogate_peak_r2_std=surr_std,
        seed_entropy=int(seed_entropy),
        n_obs=n_obs,
        n_source=n_source,
        n_target=n_target,
        params=params,
        diagnostics=diagnostics,
    )
