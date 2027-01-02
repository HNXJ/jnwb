"""Cross-Condition Generalization Performance (CCGP) and Parallelism Score.

Implements the neural abstraction geometry framework of Bernardi et al. (2020):
leave-one-condition-pair-out linear decoding across a binary dichotomy, exact
permutation-maximized Parallelism Score (PS) for balanced dichotomy sizes, an
in-distribution stratified CV decoding comparator, and two explicit null models
(random-geometry ``"geometric"`` preserving within-condition noise and centroid
norms, and ``"trial_label"`` permutation) with Phipson-Smyth (2010) p-values.

References
----------
Bernardi, S., Benna, M. K., Rigotti, M., Munuera, J., Fusi, S., & Salzman, C. D.
(2020). The geometry of abstraction in the hippocampus and prefrontal cortex.
Cell, 183(4), 954-967.e21.
https://doi.org/10.1016/j.cell.2020.09.031

Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be zero:
calculating exact p-values when permutations are randomly drawn. Statistical
Applications in Genetics and Molecular Biology, 9(1), Article 39.
https://doi.org/10.2202/1544-6115.1585
"""

from __future__ import annotations

import itertools
import math
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ._dictlike import DictAccessMixin
from ._rng import recorded_rng
from ._units import _OMITTED, _check_signal_class
from .permutation import _count_at_least_as_extreme, _p_from_count
from .spectral._bursts import _to_finite_float
from .spectral._gp import _contains_bool_element

_NULL_METHODS = ("geometric", "trial_label")
_DUST_EPS_FACTOR = 16.0
_SD_DUST_REL = 1e-12
_MAX_EXACT_PS_CONDITIONS = 6
_TINY = float(np.finfo(np.float64).tiny)


def _is_exact_int(val: Any) -> bool:
    return not isinstance(val, (bool, np.bool_)) and isinstance(val, (int, np.integer))


def _validate_strict_bool(val: Any, name: str, func_name: str) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, np.bool_):
        raise ValueError(f"{func_name}: {name} must be a Python bool, not numpy.bool_.")  # noqa: TRY004
    raise ValueError(f"{func_name}: {name} must be a bool; got {type(val).__name__}.")


def _validate_labels(val: Any, n_trials: int, label: str, func_name: str) -> list[Any]:
    if isinstance(val, (str, bytes, dict, set, frozenset)) or np.ma.isMaskedArray(val):
        raise ValueError(f"{func_name}: {label} must be a 1-D array-like of length {n_trials}.")
    arr = np.asarray(val, dtype=object)
    if arr.ndim != 1 or arr.shape[0] != n_trials:
        raise ValueError(
            f"{func_name}: {label} must be 1-D of length {n_trials}; got shape {arr.shape}."
        )
    out: list[Any] = []
    for item in arr.tolist():
        if item is None or isinstance(item, (bytes, np.bytes_)):
            raise ValueError(f"{func_name}: {label} must not contain None or bytes.")
        if isinstance(item, (float, np.floating)) and not math.isfinite(float(item)):
            raise ValueError(f"{func_name}: {label} contains non-finite values.")
        if isinstance(item, (complex, np.complexfloating)) and not (
            math.isfinite(float(item.real)) and math.isfinite(float(item.imag))
        ):
            raise ValueError(f"{func_name}: {label} contains non-finite values.")
        if isinstance(item, np.generic):
            item = item.item()
        try:
            hash(item)
        except TypeError as exc:
            raise ValueError(f"{func_name}: {label} contains unhashable elements.") from exc
        out.append(item)
    return out


def _validate_X(X_in: Any, func_name: str) -> np.ndarray:
    if isinstance(X_in, (str, bytes, dict, set, frozenset)) or np.ma.isMaskedArray(X_in):
        raise ValueError(f"{func_name}: X must be a regular 2-D real numeric array.")
    if _contains_bool_element(X_in):
        raise ValueError(f"{func_name}: X must be real numeric, not boolean.")
    try:
        raw = np.asarray(X_in)
    except ValueError as exc:
        raise ValueError(f"{func_name}: X must be a regular 2-D numeric array.") from exc
    if raw.dtype == np.bool_ or np.iscomplexobj(raw) or not np.issubdtype(raw.dtype, np.number):
        raise ValueError(f"{func_name}: X must be real numeric; got dtype {raw.dtype}.")
    if raw.ndim != 2:
        raise ValueError(f"{func_name}: X must be 2-D (n_trials, n_features); got shape {raw.shape}.")
    X = np.asarray(raw, dtype=np.float64)
    if X.shape[0] < 4 or X.shape[1] < 1:
        raise ValueError(
            f"{func_name}: X must have n_trials >= 4 and n_features >= 1; got shape {X.shape}."
        )
    if not np.all(np.isfinite(X)):
        raise ValueError(f"{func_name}: X contains non-finite values.")
    return X


def _safe_grand_scale(X: np.ndarray, standardize: bool) -> tuple[np.ndarray, np.ndarray, bool]:
    """Safely remove per-feature grand mean and scale active features.

    When ``standardize=True``, each active feature is scaled independently to
    unit max-abs amplitude so arbitrarily large cross-feature scale ratios
    (including ``1e200`` alongside ``1e-200``) never underflow in ``std()``.
    When ``standardize=False``, a single joint log-space factor preserves exact
    relative scales across features.
    """
    n_trials, n_feat = X.shape
    pre_max = np.max(np.abs(X), axis=0)
    active = pre_max > 0.0
    if not np.any(active):
        return np.zeros((n_trials, 0), dtype=np.float64), np.zeros(n_feat, dtype=bool), True

    centered = np.zeros((n_trials, n_feat), dtype=np.float64)
    centered[:, active] = X[:, active] / pre_max[np.newaxis, active]
    centered[:, active] -= np.mean(centered[:, active], axis=0, keepdims=True)
    post_max = np.max(np.abs(centered), axis=0)
    dust_floor = _DUST_EPS_FACTOR * np.finfo(np.float64).eps
    keep = active & (post_max > dust_floor)
    if not np.any(keep):
        return np.zeros((n_trials, 0), dtype=np.float64), np.zeros(n_feat, dtype=bool), True

    unit_keep = centered[:, keep] / post_max[np.newaxis, keep]
    if standardize:
        return unit_keep, keep, False

    log_ac = np.full(n_feat, -np.inf, dtype=np.float64)
    log_ac[keep] = np.log(pre_max[keep]) + np.log(post_max[keep])
    max_log_ac = float(np.max(log_ac[keep]))
    with np.errstate(under="ignore"):
        rel_scale = np.exp(log_ac[keep] - max_log_ac)
    return unit_keep * rel_scale[np.newaxis, :], keep, False


def _scale_features_safe(
    X_ref: np.ndarray,
    X_apply: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray | None, np.ndarray]:
    """Center and standardize using ``X_ref`` stats with a dust/constant guard."""
    mu = np.mean(X_ref, axis=0)
    Xc = X_ref - mu[np.newaxis, :]
    ptp = np.ptp(X_ref, axis=0)
    col_max = np.max(np.abs(Xc), axis=0)
    nz = (ptp > 0.0) & (col_max > 0.0)
    keep = np.zeros(X_ref.shape[1], dtype=bool)
    if np.any(nz):
        # Compute SD at unit-max scale to prevent squaring underflow/overflow.
        u = Xc[:, nz] / col_max[np.newaxis, nz]
        sd_u = np.std(u, axis=0, ddof=0)
        mu_scale = np.maximum(np.abs(mu[nz]), _TINY)
        ok = (sd_u > 0.0) & (sd_u * col_max[nz] > _SD_DUST_REL * mu_scale)
        nz_idx = np.flatnonzero(nz)[ok]
        keep[nz_idx] = True
        sd_ok = sd_u[ok] * col_max[nz_idx]
        X_out = Xc[:, nz_idx] / sd_ok[np.newaxis, :]
        if X_apply is None:
            return X_out, None, keep
        Xt_out = (X_apply[:, nz_idx] - mu[np.newaxis, nz_idx]) / sd_ok[np.newaxis, :]
        return X_out, Xt_out, keep
    empty_ref = np.zeros((X_ref.shape[0], 0), dtype=np.float64)
    empty_app = None if X_apply is None else np.zeros((X_apply.shape[0], 0), dtype=np.float64)
    return empty_ref, empty_app, keep


def _safe_row_unit_vectors(diffs: np.ndarray) -> np.ndarray:
    """Normalize rows to unit Euclidean length without squaring underflow."""
    unit = np.zeros_like(diffs, dtype=np.float64)
    row_max = np.max(np.abs(diffs), axis=1)
    nz = row_max > 0.0
    if np.any(nz):
        scaled = diffs[nz] / row_max[nz, np.newaxis]
        norms = np.linalg.norm(scaled, axis=1)
        ok = norms > 0.0
        idx = np.flatnonzero(nz)[ok]
        unit[idx] = scaled[ok] / norms[ok, np.newaxis]
    return unit


def _balanced_binary_accuracy(s0: np.ndarray, s1: np.ndarray) -> float:
    """Balanced accuracy for negative (``s0``) and positive (``s1``) scores."""
    tie_tol = 64.0 * float(np.finfo(np.float64).eps)
    f0 = np.isfinite(s0)
    f1 = np.isfinite(s1)
    acc0 = (
        float(np.mean((s0[f0] < -tie_tol) + 0.5 * (np.abs(s0[f0]) <= tie_tol)))
        if np.any(f0)
        else 0.5
    )
    acc1 = (
        float(np.mean((s1[f1] > tie_tol) + 0.5 * (np.abs(s1[f1]) <= tie_tol)))
        if np.any(f1)
        else 0.5
    )
    return 0.5 * (acc0 + acc1)


def _fit_predict_ridge(
    X_tr: np.ndarray,
    y_tr: np.ndarray,
    X_te: np.ndarray,
    ridge: float,
    standardize: bool,
) -> np.ndarray:
    """Class-balanced scale-invariant thin-SVD linear ridge classifier (``y in {-1, +1}``)."""
    if standardize:
        Xc, Xtc, keep = _scale_features_safe(X_tr, X_te)
        if not np.any(keep) or Xtc is None:
            return np.zeros(X_te.shape[0], dtype=np.float64)
    else:
        mu = np.mean(X_tr, axis=0)
        Xc = X_tr - mu[np.newaxis, :]
        Xtc = X_te - mu[np.newaxis, :]

    n_neg = int(np.count_nonzero(y_tr < 0.0))
    n_pos = int(np.count_nonzero(y_tr > 0.0))
    sw = np.empty(y_tr.size, dtype=np.float64)
    sw[y_tr < 0.0] = 0.5 / float(n_neg)
    sw[y_tr > 0.0] = 0.5 / float(n_pos)
    sqrt_w = np.sqrt(sw)

    # Weighted centering keeps intercept exact under imbalanced class counts.
    mu_w = sw @ Xc
    y_w_mean = float(sw @ y_tr)
    Xw = (Xc - mu_w[np.newaxis, :]) * sqrt_w[:, np.newaxis]
    yw = (y_tr - y_w_mean) * sqrt_w

    # Prescale Xw by max-abs so SVD and s^2 never underflow/overflow.
    x_scale = float(np.max(np.abs(Xw)))
    if x_scale <= _TINY or not math.isfinite(x_scale):
        return np.full(X_te.shape[0], y_w_mean, dtype=np.float64)
    Xw_u = Xw / x_scale
    U, s, Vt = np.linalg.svd(Xw_u, full_matrices=False)
    if s.size == 0 or float(s[0]) <= 0.0:
        return np.full(X_te.shape[0], y_w_mean, dtype=np.float64)

    s_max = float(s[0])
    sn = s / s_max
    sn2 = sn * sn
    mean_sn2 = float(np.sum(sn2) / float(max(1, sn.size)))
    with np.errstate(over="ignore"):
        lam_n = ridge * mean_sn2
        denom = sn2 + lam_n
        filt = np.where(np.isfinite(denom) & (denom > 0.0), sn / denom, 0.0)
    coeff = (filt / s_max) * (U.T @ yw)
    w_u = Vt.T @ coeff
    # Project in prescaled coordinates to avoid dividing by tiny x_scale separately.
    scores = ((Xtc - mu_w[np.newaxis, :]) / x_scale) @ w_u + y_w_mean
    return scores


def _compute_ccgp_matrix(
    X_act: np.ndarray,
    cond_idx: np.ndarray,
    side0_ids: list[int],
    side1_ids: list[int],
    ridge: float,
    standardize: bool,
) -> tuple[float, np.ndarray]:
    """Leave-one-condition-pair-out balanced accuracy across ``side0 x side1``."""
    m0, m1 = len(side0_ids), len(side1_ids)
    split_acc = np.empty((m0, m1), dtype=np.float64)
    side_masks = [cond_idx == c for c in range(m0 + m1)]

    for i, c0_te in enumerate(side0_ids):
        te0 = side_masks[c0_te]
        tr0_list = [c for c in side0_ids if c != c0_te]
        for j, c1_te in enumerate(side1_ids):
            te1 = side_masks[c1_te]
            tr1_list = [c for c in side1_ids if c != c1_te]
            tr_mask = np.zeros(X_act.shape[0], dtype=bool)
            for c in tr0_list:
                tr_mask |= side_masks[c]
            for c in tr1_list:
                tr_mask |= side_masks[c]
            y_tr = np.empty(int(np.count_nonzero(tr_mask)), dtype=np.float64)
            tr_cond = cond_idx[tr_mask]
            is_s1 = np.isin(tr_cond, tr1_list)
            y_tr[~is_s1] = -1.0
            y_tr[is_s1] = 1.0

            te_mask = te0 | te1
            scores = _fit_predict_ridge(X_act[tr_mask], y_tr, X_act[te_mask], ridge, standardize)
            te_cond = cond_idx[te_mask]
            split_acc[i, j] = _balanced_binary_accuracy(
                scores[te_cond == c0_te], scores[te_cond == c1_te]
            )

    return float(np.mean(split_acc)), split_acc


def _compute_parallelism_score(
    X_act: np.ndarray,
    cond_idx: np.ndarray,
    side0_ids: list[int],
    side1_ids: list[int],
    standardize: bool,
) -> tuple[float, bool]:
    """Exact permutation-maximized Parallelism Score (Bernardi et al., 2020)."""
    m0, m1 = len(side0_ids), len(side1_ids)
    if m0 != m1 or m0 > _MAX_EXACT_PS_CONDITIONS:
        return float("nan"), False

    if standardize:
        X_ps, _, keep = _scale_features_safe(X_act)
        if not np.any(keep):
            return 0.0, True
    else:
        X_ps = X_act

    mu0 = np.stack([np.mean(X_ps[cond_idx == c], axis=0) for c in side0_ids], axis=0)
    mu1 = np.stack([np.mean(X_ps[cond_idx == c], axis=0) for c in side1_ids], axis=0)

    best_ps = -1.0
    n_pairs = m0 * (m0 - 1) // 2
    tri_idx = np.triu_indices(m0, k=1)
    for perm in itertools.permutations(range(m0)):
        diffs = mu1[list(perm)] - mu0
        unit = _safe_row_unit_vectors(diffs)
        gram = unit @ unit.T
        score = float(np.sum(gram[tri_idx]) / float(n_pairs))
        best_ps = max(best_ps, score)
    return float(np.clip(best_ps, -1.0, 1.0)), True


def _compute_full_decoding_accuracy(
    X_act: np.ndarray,
    cond_idx: np.ndarray,
    y_all: np.ndarray,
    n_conds: int,
    ridge: float,
    standardize: bool,
) -> float:
    """Stratified K-fold in-distribution balanced decoding accuracy comparator.

    Uses deterministic round-robin fold assignment in input order within each
    condition (``rng``-independent).
    """
    counts = np.bincount(cond_idx, minlength=n_conds)
    min_c = int(np.min(counts))
    if min_c < 2:
        return float("nan")
    n_folds = min(5, min_c)
    fold_ids = np.empty(X_act.shape[0], dtype=np.int64)
    for c in range(n_conds):
        idx = np.flatnonzero(cond_idx == c)
        fold_ids[idx] = np.arange(idx.size) % n_folds

    accs = []
    for f in range(n_folds):
        te = fold_ids == f
        tr = ~te
        scores = _fit_predict_ridge(X_act[tr], y_all[tr], X_act[te], ridge, standardize)
        y_te = y_all[te]
        accs.append(_balanced_binary_accuracy(scores[y_te < 0.0], scores[y_te > 0.0]))
    return float(np.mean(accs))


def _empty_ccgp_result(
    n_trials: int,
    n_feat: int,
    m0: int,
    m1: int,
    seed_entropy: int,
    params: dict[str, Any],
) -> CCGPResult:
    return CCGPResult(
        ccgp_score=float("nan"),
        split_accuracies=np.full((m0, m1), float("nan"), dtype=np.float64),
        parallelism_score=float("nan"),
        parallelism_exact=False,
        full_decoding_accuracy=float("nan"),
        p_ccgp=None,
        p_parallelism=None,
        surrogate_ccgp_mean=float("nan"),
        surrogate_ccgp_std=float("nan"),
        surrogate_parallelism_mean=float("nan"),
        surrogate_parallelism_std=float("nan"),
        n_trials=int(n_trials),
        n_features=int(n_feat),
        n_conditions_side0=int(m0),
        n_conditions_side1=int(m1),
        n_splits=int(m0 * m1),
        is_degenerate=True,
        seed_entropy=int(seed_entropy),
        params=params,
    )


@dataclass
class CCGPResult(DictAccessMixin):
    """Structured result of :func:`jnwb.ccgp`.

    Attributes:
        ccgp_score: Mean leave-one-condition-pair-out balanced accuracy in
            ``[0, 1]`` (chance = ``0.5``).
        split_accuracies: Balanced accuracy per held-out condition pair
            ``(c0, c1)``, shape ``(m_0, m_1)``.
        parallelism_score: Exact permutation-maximized mean pairwise cosine
            similarity between cross-dichotomy coding vectors in ``[-1, 1]``
            (Bernardi et al., 2020) when ``m_0 == m_1 <= 6``, else ``NaN``.
        parallelism_exact: ``True`` if ``parallelism_score`` was computed by
            exact enumeration over all ``m_0!`` bijections.
        full_decoding_accuracy: Stratified in-distribution CV balanced decoding
            accuracy across all conditions (``NaN`` if any condition has ``< 2``
            trials; deterministic round-robin fold assignment in input order).
        p_ccgp: One-sided (``"greater"``) Phipson-Smyth p-value for
            ``ccgp_score`` when ``n_surrogates > 0``, else ``None``.
        p_parallelism: One-sided (``"greater"``) Phipson-Smyth p-value for
            ``parallelism_score`` when ``n_surrogates > 0`` and
            ``parallelism_exact`` is ``True``, else ``None``.
        surrogate_ccgp_mean: Mean of the null CCGP distribution (``NaN`` when
            ``n_surrogates == 0``).
        surrogate_ccgp_std: Sample SD (``ddof=1``) of the null CCGP
            distribution (``NaN`` when ``n_surrogates < 2``).
        surrogate_parallelism_mean: Mean of the null PS distribution.
        surrogate_parallelism_std: Sample SD (``ddof=1``) of the null PS
            distribution.
        n_trials: Total trial count.
        n_features: Total input feature count.
        n_conditions_side0: Number of unique conditions in dichotomy side 0.
        n_conditions_side1: Number of unique conditions in dichotomy side 1.
        n_splits: Number of leave-one-pair-out splits (``m_0 * m_1``).
        is_degenerate: ``True`` if all features are constant or below the
            ``16 * eps`` numerical dust floor.
        seed_entropy: Integer entropy reproducing null draws via ``rng=``.
        params: Run parameters including ``null_method`` and
            ``surrogate_seed_entropy``.
    """

    ccgp_score: float
    split_accuracies: np.ndarray
    parallelism_score: float
    parallelism_exact: bool
    full_decoding_accuracy: float
    p_ccgp: float | None
    p_parallelism: float | None
    surrogate_ccgp_mean: float
    surrogate_ccgp_std: float
    surrogate_parallelism_mean: float
    surrogate_parallelism_std: float
    n_trials: int
    n_features: int
    n_conditions_side0: int
    n_conditions_side1: int
    n_splits: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "ccgp_score": float(self.ccgp_score),
            "split_accuracies": np.asarray(self.split_accuracies, dtype=np.float64).tolist(),
            "parallelism_score": float(self.parallelism_score),
            "parallelism_exact": bool(self.parallelism_exact),
            "full_decoding_accuracy": float(self.full_decoding_accuracy),
            "p_ccgp": None if self.p_ccgp is None else float(self.p_ccgp),
            "p_parallelism": None if self.p_parallelism is None else float(self.p_parallelism),
            "surrogate_ccgp_mean": float(self.surrogate_ccgp_mean),
            "surrogate_ccgp_std": float(self.surrogate_ccgp_std),
            "surrogate_parallelism_mean": float(self.surrogate_parallelism_mean),
            "surrogate_parallelism_std": float(self.surrogate_parallelism_std),
            "n_trials": int(self.n_trials),
            "n_features": int(self.n_features),
            "n_conditions_side0": int(self.n_conditions_side0),
            "n_conditions_side1": int(self.n_conditions_side1),
            "n_splits": int(self.n_splits),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": deepcopy(self.params),
        }


def ccgp(
    X: Any,
    dichotomy: Any,
    conditions: Any,
    *,
    null_method: str,
    n_surrogates: int,
    ridge: float = 1.0,
    standardize: bool = True,
    rng: Any = 42,
    signal_class: Any = _OMITTED,
) -> CCGPResult:
    """Compute Cross-Condition Generalization Performance (CCGP) and Parallelism Score.

    Evaluates whether a linear decoder trained to separate a binary
    ``dichotomy`` on a subset of ``conditions`` generalizes to held-out
    condition pairs (Bernardi et al., 2020), alongside exact
    permutation-maximized Parallelism Score (PS) for balanced dichotomy sizes
    and an in-distribution stratified CV decoding comparator.

    Args:
        X: 2-D ``(n_trials, n_features)`` finite real numeric array
            (``n_trials >= 4``, ``n_features >= 1``).
        dichotomy: 1-D sequence of length ``n_trials`` with exactly 2 distinct
            hashable non-null labels.
        conditions: 1-D sequence of length ``n_trials`` with hashable non-null
            condition labels. Each condition must belong to exactly one
            dichotomy side, with at least 2 unique conditions per side.
        null_method: Required null model name: ``"geometric"`` (random isotropic
            centroid displacements preserving Euclidean norm and within-condition
            trial noise in grand-standardized space when ``standardize=True``,
            scored without re-standardization to preserve exact isotropy and
            residuals) or ``"trial_label"`` (condition-size-preserving trial
            permutation).
        n_surrogates: Required integer ``>= 0`` specifying surrogate draws
            (``0`` skips null testing).
        ridge: Strictly positive dimensionless L2 ridge multiplier scaled by
            the mean squared singular value of the weighted training matrix.
        standardize: Exact Python ``bool``. If ``True``, standardize features
            strictly inside each fold (and grand-standardize active features for
            Parallelism Score and the ``"geometric"`` null).
        rng: Random seed, ``np.random.Generator``, or ``None`` validated via
            :func:`jnwb._rng.recorded_rng`.
        signal_class: Optional signal class tag validated via
            :func:`jnwb._units._check_signal_class`.

    Returns:
        CCGPResult: Structured dataclass supporting attribute and mapping
        access and ``.to_dict()``.

    Raises:
        TypeError: If required keyword arguments are omitted or ``rng`` is
            invalid.
        ValueError: On invalid shapes, non-finite/boolean/complex/masked inputs,
            non-binary ``dichotomy``, condition-to-dichotomy conflicts, fewer
            than 2 conditions per dichotomy side, or invalid hyperparameters.

    Notes:
        - Strong in-distribution ``full_decoding_accuracy`` paired with chance
          ``ccgp_score`` and low/negative ``parallelism_score`` indicates
          high-dimensional / nonlinear (e.g., XOR) coding rather than abstract
          factorized representations (Bernardi et al., 2020).
        - ``parallelism_score`` is computed by exact enumeration over ``m_0!``
          bijections when ``m_0 == m_1 <= 6``; unequal or larger sets return
          ``NaN`` with ``parallelism_exact=False``.
        - Zero-norm centroid differences contribute ``0.0`` cosine similarity.
        - All-constant or sub-dust (``<= 16 * eps``) ``X`` returns
          ``is_degenerate=True`` with ``NaN`` scores.
        - Under ``standardize=True``, independent per-feature unit scaling
          preserves invariance across arbitrarily large cross-feature scale
          ratios (including ``1e-200`` beside ``1e200``).

    References:
        Bernardi, S., Benna, M. K., Rigotti, M., Munuera, J., Fusi, S., &
        Salzman, C. D. (2020). The geometry of abstraction in the hippocampus
        and prefrontal cortex. Cell, 183(4), 954-967.e21.
        doi:10.1016/j.cell.2020.09.031

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
        zero: calculating exact p-values when permutations are randomly drawn.
        Statistical Applications in Genetics and Molecular Biology, 9(1).
        doi:10.2202/1544-6115.1585
    """
    func_name = "ccgp"
    _check_signal_class(func_name, signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    gen, seed_entropy = recorded_rng(rng, func_name)

    X = _validate_X(X, func_name)
    n_trials, n_feat = X.shape
    dich_list = _validate_labels(dichotomy, n_trials, "dichotomy", func_name)
    cond_list = _validate_labels(conditions, n_trials, "conditions", func_name)

    if not isinstance(null_method, str) or null_method not in _NULL_METHODS:
        raise ValueError(
            f"{func_name}: null_method must be one of {_NULL_METHODS}; got {null_method!r}."
        )
    if not _is_exact_int(n_surrogates):
        raise ValueError(f"{func_name}: n_surrogates must be an integer; got {n_surrogates!r}.")
    n_surr = int(n_surrogates)
    if n_surr < 0:
        raise ValueError(f"{func_name}: n_surrogates must be >= 0; got {n_surr}.")

    ridge_val = _to_finite_float(ridge, "ridge", func_name)
    if ridge_val <= 0.0:
        raise ValueError(f"{func_name}: ridge must be > 0; got {ridge!r}.")
    std_flag = _validate_strict_bool(standardize, "standardize", func_name)

    dich_vals = sorted(set(dich_list), key=lambda v: (type(v).__name__, str(v)))
    if len(dich_vals) != 2:
        raise ValueError(
            f"{func_name}: dichotomy must have exactly 2 unique values; got {len(dich_vals)}."
        )
    d_map = {dich_vals[0]: 0, dich_vals[1]: 1}

    cond_to_dich: dict[Any, int] = {}
    for c_val, d_val in zip(cond_list, dich_list, strict=True):
        d_int = d_map[d_val]
        if c_val in cond_to_dich and cond_to_dich[c_val] != d_int:
            raise ValueError(
                f"{func_name}: condition {c_val!r} spans both dichotomy labels; "
                "each condition must belong to exactly one dichotomy side."
            )
        cond_to_dich[c_val] = d_int

    side0_labels = sorted([c for c, d in cond_to_dich.items() if d == 0], key=lambda v: (type(v).__name__, str(v)))
    side1_labels = sorted([c for c, d in cond_to_dich.items() if d == 1], key=lambda v: (type(v).__name__, str(v)))
    m0, m1 = len(side0_labels), len(side1_labels)
    if m0 < 2 or m1 < 2:
        raise ValueError(
            f"{func_name}: each dichotomy side must contain at least 2 unique conditions; "
            f"got {m0} and {m1}."
        )

    ordered_conds = side0_labels + side1_labels
    c_to_idx = {c: i for i, c in enumerate(ordered_conds)}
    side0_ids = list(range(m0))
    side1_ids = list(range(m0, m0 + m1))
    cond_idx = np.asarray([c_to_idx[c] for c in cond_list], dtype=np.int64)
    y_all = np.where(cond_idx < m0, -1.0, 1.0)
    n_conds = m0 + m1

    params: dict[str, Any] = {
        "null_method": str(null_method),
        "n_surrogates": int(n_surr),
        "ridge": float(ridge_val),
        "standardize": bool(std_flag),
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": checked_class,
        "dichotomy_labels": [str(dich_vals[0]), str(dich_vals[1])],
        "conditions_side0": [str(c) for c in side0_labels],
        "conditions_side1": [str(c) for c in side1_labels],
    }

    X_act, _, is_flat = _safe_grand_scale(X, std_flag)
    if is_flat:
        return _empty_ccgp_result(n_trials, n_feat, m0, m1, seed_entropy, params)

    ccgp_obs, split_acc = _compute_ccgp_matrix(X_act, cond_idx, side0_ids, side1_ids, ridge_val, std_flag)
    ps_obs, ps_exact = _compute_parallelism_score(X_act, cond_idx, side0_ids, side1_ids, std_flag)
    full_acc = _compute_full_decoding_accuracy(X_act, cond_idx, y_all, n_conds, ridge_val, std_flag)

    if n_surr == 0:
        return CCGPResult(
            ccgp_score=ccgp_obs,
            split_accuracies=split_acc,
            parallelism_score=ps_obs,
            parallelism_exact=ps_exact,
            full_decoding_accuracy=full_acc,
            p_ccgp=None,
            p_parallelism=None,
            surrogate_ccgp_mean=float("nan"),
            surrogate_ccgp_std=float("nan"),
            surrogate_parallelism_mean=float("nan"),
            surrogate_parallelism_std=float("nan"),
            n_trials=int(n_trials),
            n_features=int(n_feat),
            n_conditions_side0=int(m0),
            n_conditions_side1=int(m1),
            n_splits=int(m0 * m1),
            is_degenerate=False,
            seed_entropy=int(seed_entropy),
            params=params,
        )

    null_ccgp = np.empty(n_surr, dtype=np.float64)
    null_ps = np.full(n_surr, float("nan"), dtype=np.float64)

    if null_method == "geometric":
        if std_flag:
            X_geom, _, keep_g = _scale_features_safe(X_act)
            if not np.any(keep_g):
                return _empty_ccgp_result(n_trials, n_feat, m0, m1, seed_entropy, params)
        else:
            X_geom = X_act
        cond_masks = [cond_idx == c for c in range(n_conds)]
        cond_means = np.stack([np.mean(X_geom[m], axis=0) for m in cond_masks], axis=0)
        cond_norms = np.linalg.norm(cond_means, axis=1)
        residuals = np.empty_like(X_geom, dtype=np.float64)
        for c, m in enumerate(cond_masks):
            residuals[m] = X_geom[m] - cond_means[c][np.newaxis, :]
        n_act = X_geom.shape[1]
        for draw in range(n_surr):
            X_syn = residuals.copy()
            for c, m in enumerate(cond_masks):
                if cond_norms[c] > 0.0:
                    vec = gen.normal(size=n_act)
                    v_norm = float(np.linalg.norm(vec))
                    if v_norm > 0.0:
                        X_syn[m] += (vec * (cond_norms[c] / v_norm))[np.newaxis, :]
            # Score in X_geom space directly (standardize=False) to preserve exact isotropy
            # and within-condition residual covariances.
            null_ccgp[draw], _ = _compute_ccgp_matrix(X_syn, cond_idx, side0_ids, side1_ids, ridge_val, False)
            if ps_exact:
                null_ps[draw], _ = _compute_parallelism_score(X_syn, cond_idx, side0_ids, side1_ids, False)
    elif null_method == "trial_label":
        for draw in range(n_surr):
            perm_cond = cond_idx[gen.permutation(n_trials)]
            null_ccgp[draw], _ = _compute_ccgp_matrix(X_act, perm_cond, side0_ids, side1_ids, ridge_val, std_flag)
            if ps_exact:
                null_ps[draw], _ = _compute_parallelism_score(X_act, perm_cond, side0_ids, side1_ids, std_flag)
    else:
        raise ValueError(f"{func_name}: unsupported null_method {null_method!r}.")

    ge_ccgp = _count_at_least_as_extreme(null_ccgp, ccgp_obs, "greater")
    p_ccgp = _p_from_count(ge_ccgp, n_surr, "greater")
    ccgp_mean = float(np.mean(null_ccgp))
    ccgp_std = float(np.std(null_ccgp, ddof=1)) if n_surr >= 2 else float("nan")

    if ps_exact and np.all(np.isfinite(null_ps)):
        ge_ps = _count_at_least_as_extreme(null_ps, ps_obs, "greater")
        p_ps: float | None = _p_from_count(ge_ps, n_surr, "greater")
        ps_mean = float(np.mean(null_ps))
        ps_std = float(np.std(null_ps, ddof=1)) if n_surr >= 2 else float("nan")
    else:
        p_ps = None
        ps_mean = float("nan")
        ps_std = float("nan")

    return CCGPResult(
        ccgp_score=ccgp_obs,
        split_accuracies=split_acc,
        parallelism_score=ps_obs,
        parallelism_exact=ps_exact,
        full_decoding_accuracy=full_acc,
        p_ccgp=p_ccgp,
        p_parallelism=p_ps,
        surrogate_ccgp_mean=ccgp_mean,
        surrogate_ccgp_std=ccgp_std,
        surrogate_parallelism_mean=ps_mean,
        surrogate_parallelism_std=ps_std,
        n_trials=int(n_trials),
        n_features=int(n_feat),
        n_conditions_side0=int(m0),
        n_conditions_side1=int(m1),
        n_splits=int(m0 * m1),
        is_degenerate=False,
        seed_entropy=int(seed_entropy),
        params=params,
    )
