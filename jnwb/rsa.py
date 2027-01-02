"""Representational Dissimilarity Matrix (RDM) and Representational Similarity Analysis (RSA).

Provides core generic routines for computing RDMs and comparing them across
representations, modalities, models, or time points.
"""

from __future__ import annotations

import logging
from typing import Tuple

import numpy as np
from scipy.spatial.distance import pdist, squareform
from scipy import stats

from ._backend import CUDA, resolve_device, warn_no_gpu_path
from ._spread import is_constant

_RDM_SYMMETRY_TOL = 1e-8  # tolerance on RDM asymmetry; numerical, no external source

log = logging.getLogger(__name__)


def _condensed_distances(X: np.ndarray, metric: str) -> np.ndarray:
    """Validate a feature matrix and return its `pdist` vector.

    Undefined distances are left as NaN so each caller decides how to report them:
    `rdm` raises, and the `jrsa` RSA metric propagates NaN as its pre-delegation
    `pdist` + `spearmanr` implementation did.
    """
    arr = np.asarray(X, dtype=np.float64)
    if arr.ndim < 2:
        raise ValueError(f"rdm requires at least a 2D array; got shape {arr.shape}.")
    if arr.ndim > 2:
        arr = arr.reshape(arr.shape[0], -1)

    n_conditions = arr.shape[0]
    if n_conditions < 2:
        raise ValueError(f"rdm requires at least 2 conditions/observations; got {n_conditions}.")
    if not np.all(np.isfinite(arr)):
        raise ValueError("rdm: X contains non-finite values (NaN or Inf).")

    with np.errstate(divide="ignore", invalid="ignore"):
        v = pdist(arr, metric=metric)
    if metric == "correlation":
        # A constant row's mean is not its value in floating point, so pdist centred it to
        # rounding residue: a flat 0.1 input returned an all-zero RDM where 0.3 gave NaN.
        flat = is_constant(arr, axis=1)
        if flat.any():
            i, j = np.triu_indices(n_conditions, k=1)
            v[flat[i] | flat[j]] = np.nan
    return v


def rdm(
    X: np.ndarray,
    metric: str = "correlation",
    condensed: bool = True,
    device: str = "cpu",
) -> np.ndarray:
    r"""Compute a Representational Dissimilarity Matrix (RDM) from feature vectors.

    Given an :math:`(N, D)` matrix of :math:`N` conditions / stimuli and :math:`D`
    features, computes pairwise dissimilarities :math:`d(x_i, x_j)`:

    - When ``condensed=True`` (default), returns the 1D upper-triangular vector of
      length :math:`N(N - 1) / 2` matching :func:`scipy.spatial.distance.pdist`.
    - When ``condensed=False``, returns the symmetric :math:`N \times N` square matrix
      with zero diagonal.

    Supported Metrics:
        - ``'correlation'``: Pearson correlation distance (:math:`1 - r`)
        - ``'cosine'``: Cosine distance
        - ``'euclidean'``: Euclidean distance (:math:`L_2` norm)
        - ``'cityblock'``: Manhattan distance (:math:`L_1` norm)
        - Any other metric string accepted by :func:`scipy.spatial.distance.pdist`,
          subject to that metric's own requirements (``'mahalanobis'`` needs
          :math:`N > D`).

    Complexity:
        - Time: :math:`O(N^2 \cdot D)`
        - Memory: :math:`O(N^2)` for condensed or full matrix representation.

    Args:
        X: 2D array of shape `(n_conditions, n_features)`. If an array of higher
            dimensionality is passed, it is flattened to 2D across trailing dimensions.
        metric: Distance metric string (default `'correlation'`).
        condensed: If True, returns 1D vector of shape `(N*(N-1)//2,)`. If False,
            returns 2D symmetric square matrix of shape `(N, N)`.
        device: `'cpu'` or `'cuda'`. There is no GPU implementation: `'cuda'` computes
            on CPU and emits a RuntimeWarning saying so.

    Returns:
        1D or 2D array of pairwise dissimilarities with float64 precision.

    Raises:
        ValueError: If `X` has fewer than 2 conditions, contains non-finite values
            (NaN / Inf), `device` is unrecognised, or `metric` is undefined for some
            condition pair. Correlation distance is undefined for a zero-variance
            condition and cosine distance for a zero-norm condition; reporting 0 there
            would declare the condition identical to the others.

    References:
        Kriegeskorte, N., et al. (2008). Representational similarity analysis: connecting
        the branches of systems neuroscience. Front. Syst. Neurosci.
        doi:10.3389/neuro.06.004.2008 -- the dissimilarity matrix, with correlation
        distance as the default measure ("Step 2").
    """
    if resolve_device(device, context="rdm", prefer="cupy", stacklevel=3) == CUDA:
        warn_no_gpu_path("rdm", "rdm has no GPU implementation", stacklevel=3)

    v = _condensed_distances(X, metric)
    undefined = ~np.isfinite(v)
    if np.any(undefined):
        n_conditions = int(np.asarray(X).shape[0])
        rows_i, rows_j = np.triu_indices(n_conditions, k=1)
        pairs = list(zip(rows_i[undefined].tolist(), rows_j[undefined].tolist()))
        flat = np.flatnonzero(is_constant(np.asarray(X, dtype=np.float64).reshape(
            n_conditions, -1), axis=1)).tolist()
        raise ValueError(
            f"rdm: the {metric!r} distance is undefined for {len(pairs)} condition pair(s), "
            f"e.g. {pairs[:5]}"
            + (f"; condition(s) {flat[:10]} are constant across features" if flat else "")
            + ". Correlation distance is undefined for a zero-variance row "
            "and cosine distance for a zero-norm row. Remove those conditions or choose a "
            "metric defined for them."
        )

    if condensed:
        return v
    return squareform(v)


def _as_condensed_rdm(rdm_in: np.ndarray, name: str) -> np.ndarray:
    """Return a condensed RDM vector, rejecting inputs that are not RDMs."""
    v = np.asarray(rdm_in, dtype=np.float64)
    if v.ndim == 2:
        if v.shape[0] != v.shape[1]:
            raise ValueError(f"{name} must be square if 2D; got shape {v.shape}.")
        if not np.all(np.isfinite(v)):
            raise ValueError(f"{name} contains non-finite values (NaN or Inf).")
        tol = (_RDM_SYMMETRY_TOL * max(1.0, float(np.max(np.abs(v))))
               if v.size else _RDM_SYMMETRY_TOL)
        asymmetry = float(np.max(np.abs(v - v.T))) if v.size else 0.0
        if asymmetry > tol:
            raise ValueError(
                f"{name} is not symmetric (max |M - M.T| = {asymmetry:.3g}). Only the upper "
                "triangle would be compared, silently discarding the lower one."
            )
        diagonal = float(np.max(np.abs(np.diag(v)))) if v.size else 0.0
        if diagonal > tol:
            raise ValueError(
                f"{name} has a nonzero diagonal (max |diag| = {diagonal:.3g}). A condition's "
                "dissimilarity to itself is 0; a nonzero diagonal usually means a similarity "
                "matrix was passed."
            )
        return squareform(v, checks=False)
    if v.ndim != 1:
        raise ValueError(f"RDMs must be 1D condensed or 2D square; got ndim {v.ndim}.")
    m = v.size
    n = int(round((1.0 + np.sqrt(1.0 + 8.0 * m)) / 2.0))
    if m == 0 or n * (n - 1) // 2 != m:
        raise ValueError(
            f"{name} has length {m}, which is not N(N-1)/2 for any N >= 2 conditions, "
            "so it is not a condensed RDM."
        )
    return v


def rdm_similarity(
    rdm1: np.ndarray,
    rdm2: np.ndarray,
    metric: str = "spearman",
) -> Tuple[float, float]:
    r"""Compute second-order representational similarity between two RDMs.

    Quantifies the agreement between two representational geometries. Accepts either
    condensed 1D dissimilarity vectors or full 2D square matrices. Only the
    off-diagonal upper triangle is compared. RDM cells are not independent
    observations, so the returned p-value is not a valid test of RDM relatedness;
    use a condition-label permutation for inference.

    Supported Comparison Metrics:
        - ``'spearman'`` (default): Spearman rank correlation :math:`\rho` and two-tailed p-value.
        - ``'pearson'``: Linear Pearson correlation :math:`r` and two-tailed p-value.
        - ``'kendall'``: Kendall tau rank correlation :math:`\tau` and two-tailed p-value.
        - ``'cosine'``: Normalized vector cosine similarity :math:`\frac{v_1 \cdot v_2}{\|v_1\| \|v_2\|}` (p-value is NaN).

    Args:
        rdm1, rdm2: 1D condensed vectors of equal length :math:`N(N-1)/2` or 2D
            symmetric zero-diagonal matrices of equal shape :math:`(N, N)`.
        metric: Similarity comparison metric (`'spearman'`, `'pearson'`, `'kendall'`, or `'cosine'`).

    Returns:
        Tuple of `(similarity_coefficient, p_value)`. For `'cosine'`, `p_value` is `nan`.
        The coefficient is `nan` where it is undefined (a constant RDM under a
        correlation metric, or an all-zero RDM under `'cosine'`).

    Raises:
        ValueError: If an RDM is not square, not symmetric, has a nonzero diagonal, has
            a condensed length that is not :math:`N(N-1)/2`, the two lengths differ, or
            entries are non-finite.

    References:
        Kriegeskorte, N., et al. (2008). Representational similarity analysis: connecting
        the branches of systems neuroscience. Front. Syst. Neurosci.
        doi:10.3389/neuro.06.004.2008 -- comparison of dissimilarity matrices by Spearman
        rank correlation ("Step 4"); relatedness is tested by permuting condition labels
        ("Step 5"), which this function leaves to the caller.
    """
    v1 = _as_condensed_rdm(rdm1, "rdm1")
    v2 = _as_condensed_rdm(rdm2, "rdm2")

    if len(v1) != len(v2):
        raise ValueError(f"RDM length mismatch: {len(v1)} vs {len(v2)}.")

    for _name, _v in (("rdm1", v1), ("rdm2", v2)):
        if not np.all(np.isfinite(_v)):
            raise ValueError(
                f"rdm_similarity: {_name} contains non-finite values (NaN or Inf)."
            )

    metric_lower = metric.lower()
    if metric_lower == "spearman":
        res = stats.spearmanr(v1, v2)
        return float(res.statistic), float(res.pvalue)
    elif metric_lower == "pearson":
        if len(v1) < 2:
            return float("nan"), float("nan")
        res = stats.pearsonr(v1, v2)
        return float(res.statistic), float(res.pvalue)
    elif metric_lower == "kendall":
        res = stats.kendalltau(v1, v2)
        return float(res.statistic), float(res.pvalue)
    elif metric_lower == "cosine":
        norm1 = np.linalg.norm(v1)
        norm2 = np.linalg.norm(v2)
        if norm1 == 0 or norm2 == 0:
            return float("nan"), float("nan")
        cos_sim = float(np.dot(v1, v2) / (norm1 * norm2))
        return cos_sim, float("nan")
    else:
        raise ValueError(f"Unknown similarity metric '{metric}'. Choose 'spearman', 'pearson', 'kendall', or 'cosine'.")


from copy import deepcopy as _rsa_deepcopy  # noqa: E402
from dataclasses import dataclass as _rsa_dataclass, field as _rsa_field  # noqa: E402
from typing import Any as _RSAAny, Dict as _RSADict  # noqa: E402
from ._dictlike import DictAccessMixin as _RSADictAccessMixin  # noqa: E402


@_rsa_dataclass
class RSANoiseCeilingResult(_RSADictAccessMixin):
    """Result of :func:`rsa_noise_ceiling`.

    Supports both attribute access (``res.upper_bound``) and dictionary-style
    access (``res["upper_bound"]``).

    Attributes:
        upper_bound: Upper noise-ceiling bound (mean similarity of each
            subject/session RDM to the group reference RDM).
        lower_bound: Lower noise-ceiling bound (mean leave-one-RDM-out
            similarity of each RDM to the remaining RDMs' reference).
        upper_sem: Standard error of ``per_rdm_upper`` across RDMs
            (``std(ddof=1) / sqrt(n_rdms)``).
        lower_sem: Standard error of ``per_rdm_lower`` across RDMs
            (``std(ddof=1) / sqrt(n_rdms)``).
        per_rdm_upper: 1-D array of per-RDM upper-bound similarities, shape
            ``(n_rdms,)``.
        per_rdm_lower: 1-D array of per-RDM leave-one-out lower-bound
            similarities, shape ``(n_rdms,)``.
        reference_rdm: Unit-norm condensed group reference vector used for the
            upper bound (zero vector if standardized RDMs cancel identically,
            ``NaN`` if ``has_degenerate_rdm``), shape ``(n_pairs,)``. Note that
            when ``reference_rdm`` (or a leave-one-out reference) cancels to the
            zero vector, the corresponding ``per_rdm_upper``/``per_rdm_lower``
            entry is recorded as ``0.0`` (whereas calling :func:`rdm_similarity`
            against a zero vector directly returns ``NaN``).
        n_rdms: Number of input RDMs ``M``.
        n_conditions: Number of conditions ``N``.
        n_pairs: Number of upper-triangular pairs ``N * (N - 1) // 2``.
        metric: Similarity metric used (``'spearman'``, ``'pearson'``,
            ``'kendall'``, or ``'cosine'``).
        has_degenerate_rdm: ``True`` if any input RDM is constant (for
            correlation metrics) or all-zero (for ``'cosine'``), yielding
            ``NaN`` bounds.
        params: Recorded call parameters.
    """

    upper_bound: float
    lower_bound: float
    upper_sem: float
    lower_sem: float
    per_rdm_upper: np.ndarray
    per_rdm_lower: np.ndarray
    reference_rdm: np.ndarray
    n_rdms: int
    n_conditions: int
    n_pairs: int
    metric: str
    has_degenerate_rdm: bool
    params: _RSADict[str, _RSAAny] = _rsa_field(default_factory=dict)

    def to_dict(self) -> _RSADict[str, _RSAAny]:
        """Serialize all fields to JSON-friendly Python builtins."""
        return {
            "upper_bound": float(self.upper_bound),
            "lower_bound": float(self.lower_bound),
            "upper_sem": float(self.upper_sem),
            "lower_sem": float(self.lower_sem),
            "per_rdm_upper": self.per_rdm_upper.tolist(),
            "per_rdm_lower": self.per_rdm_lower.tolist(),
            "reference_rdm": self.reference_rdm.tolist(),
            "n_rdms": int(self.n_rdms),
            "n_conditions": int(self.n_conditions),
            "n_pairs": int(self.n_pairs),
            "metric": str(self.metric),
            "has_degenerate_rdm": bool(self.has_degenerate_rdm),
            "params": _rsa_deepcopy(self.params),
        }


def rsa_noise_ceiling(
    rdms: _RSAAny,
    *,
    metric: str = "spearman",
) -> RSANoiseCeilingResult:
    r"""Estimate lower and upper RSA noise-ceiling bounds across subjects, sessions, or splits.

    Given :math:`M \ge 2` independent representational dissimilarity matrices
    (RDMs) over the same :math:`N \ge 3` conditions, estimates the range of
    expected representational similarity that the true noiseless model RDM can
    achieve given measurement noise across replicates (Nili et al., 2014):

    - **Upper bound**: each RDM is normalized to its metric-specific unit
      representation :math:`u_i` (unit-norm centered ranks for ``'spearman'``
      and ``'kendall'``, unit-norm centered distances for ``'pearson'``, and
      unit-norm distances for ``'cosine'``), averaged via order-invariant
      exact summation into the group reference
      :math:`\bar{u} = \frac{1}{M}\sum_{i=1}^M u_i`, and scored via
      :math:`\frac{1}{M}\sum_{i=1}^M \mathrm{sim}(r_i, \bar{u})`. Because each
      :math:`r_i` contributes to :math:`\bar{u}`, this overfits noise and bounds
      the true model's expected similarity from above:

      - For ``'pearson'`` and ``'cosine'``, ``upper_bound`` is provably the
        exact global maximum over all candidate models (by Cauchy-Schwarz), and
        ``lower_bound <= upper_bound`` holds unconditionally.
      - For ``'spearman'``, standardized rank-averaging is the closed-form
        Nili et al. (2014) estimator: when subject RDMs and ``reference_rdm``
        are untied, it achieves the exact maximum over all *untied* candidate
        models (by the rearrangement inequality), whereas **tied (categorical)
        candidate models can strictly exceed ``upper_bound``** because ties
        shrink the rank-norm denominator.
      - For ``'kendall'``, ``jnwb`` applies the same closed-form standardized
        rank-average reference scored with Kendall's :math:`\tau_b` (matching
        :func:`rdm_similarity`) rather than Nili et al.'s (2014) iterative
        :math:`\tau_a` optimization or a discrete Kemeny-Young rank optimum;
        tied/categorical candidate models can likewise exceed ``upper_bound``.
    - **Lower bound**: for each replicate :math:`i`, forms the leave-one-out
      reference :math:`\bar{u}_{-i} = \frac{1}{M-1}\sum_{j \ne i} u_j` directly
      from the remaining replicates and averages
      :math:`\mathrm{sim}(r_i, \bar{u}_{-i})`. Because :math:`r_i` is held out,
      this underestimates the true model's expected similarity and bounds the
      ceiling from below.

    **Cancellation and metric qualifications:** When standardized RDMs cancel
    identically so that :math:`\bar{u} = 0` or :math:`\bar{u}_{-i} = 0` (within
    numerical tolerance), the corresponding similarity is defined as ``0.0``
    (exact Cauchy-Schwarz supremum for ``'pearson'``/``'cosine'``; note that
    calling :func:`rdm_similarity` directly on a zero vector returns ``NaN``).
    Nili et al. (2014) recommend :math:`\tau_a` with iterative optimization when
    comparing against heavily tied categorical model RDMs; under ``'spearman'``
    or ``'kendall'`` (:math:`\tau_b`), treat ``upper_bound`` as a closed-form
    benchmark over continuous/untied models rather than a hard supremum over
    tied categorical models. Replicates must be independent (e.g. distinct
    subjects, sessions, or disjoint trial splits); shared noise across
    replicates inflates both bounds.

    Args:
        rdms: Sequence of ``M >= 2`` matching RDMs (each 1-D condensed of length
            ``N*(N-1)//2`` or 2-D square symmetric zero-diagonal ``(N, N)`` with
            ``N >= 3``), or a 2-D ``(M, N*(N-1)//2)`` / 3-D ``(M, N, N)``
            numeric array.
        metric: Similarity metric: ``'spearman'`` (default), ``'pearson'``,
            ``'kendall'``, or ``'cosine'``.

    Returns:
        :class:`RSANoiseCeilingResult` with ``upper_bound``, ``lower_bound``,
        across-RDM SEMs, per-RDM profiles, and group ``reference_rdm``.

    Raises:
        ValueError: If fewer than 2 RDMs or fewer than 3 conditions are
            supplied, RDMs differ in size, any RDM is non-finite, non-numeric,
            boolean, complex, asymmetric, or has a nonzero diagonal, or
            ``metric`` is unsupported.

    References:
        Nili, H., Wingfield, C., Walther, A., Su, L., Marslen-Wilson, W., &
        Kriegeskorte, N. (2014). A Toolbox for Representational Similarity
        Analysis. *PLoS Computational Biology*, 10(4), e1003553.
        doi:10.1371/journal.pcbi.1003553

        Kriegeskorte, N., Mur, M., & Bandettini, P. (2008). Representational
        similarity analysis -- connecting the branches of systems neuroscience.
        *Frontiers in Systems Neuroscience*, 2, 4.
        doi:10.3389/neuro.06.004.2008
    """
    from ._rsa_ceiling import (
        _coerce_rdm_list,
        _compute_noise_ceiling,
        _validate_ceiling_metric,
    )

    func_name = "rsa_noise_ceiling"
    metric_name = _validate_ceiling_metric(metric, func_name)
    mat, n_conditions = _coerce_rdm_list(rdms, _as_condensed_rdm, func_name)
    n_rdms, n_pairs = int(mat.shape[0]), int(mat.shape[1])

    out = _compute_noise_ceiling(mat, metric_name)
    params: _RSADict[str, _RSAAny] = {
        "metric": metric_name,
        "n_rdms": n_rdms,
        "n_conditions": n_conditions,
        "n_pairs": n_pairs,
    }
    return RSANoiseCeilingResult(
        upper_bound=out["upper_bound"],
        lower_bound=out["lower_bound"],
        upper_sem=out["upper_sem"],
        lower_sem=out["lower_sem"],
        per_rdm_upper=out["per_rdm_upper"],
        per_rdm_lower=out["per_rdm_lower"],
        reference_rdm=out["reference_rdm"],
        n_rdms=n_rdms,
        n_conditions=n_conditions,
        n_pairs=n_pairs,
        metric=metric_name,
        has_degenerate_rdm=out["has_degenerate_rdm"],
        params=params,
    )


@_rsa_dataclass
class CrossnobisRDMResult(_RSADictAccessMixin):
    """Result of :func:`crossnobis_rdm`.

    Supports both attribute access (``res.rdm``) and dictionary-style access
    (``res["rdm"]``).

    Attributes:
        rdm: 1-D condensed cross-validated Mahalanobis squared dissimilarity
            vector of shape ``(n_conditions * (n_conditions - 1) // 2,)``.
            Because the estimator is unbiased, entries can be negative under
            null or noisy conditions.
        rdm_matrix: 2-D symmetric zero-diagonal dissimilarity matrix of shape
            ``(n_conditions, n_conditions)`` (all ``NaN`` if
            ``has_degenerate_noise``).
        conditions: Sorted tuple of unique condition labels matching
            ``rdm_matrix`` rows/columns.
        partitions: Sorted tuple of unique partition labels.
        n_conditions: Number of conditions ``N``.
        n_partitions: Number of independent partitions ``M``.
        n_features: Number of features ``P``.
        residual_dof: Pooled within-(partition, condition) residual degrees of
            freedom ``n_trials - n_partitions * n_conditions``.
        shrinkage_intensity: Applied shrinkage weight in ``[0, 1]`` toward
            the diagonal noise-variance target ``diag(S)`` (``NaN`` for
            ``shrinkage='none'`` or ``'diagonal'``).
        effective_rank: Number of retained positive whitening eigenmodes
            (active features with non-zero residual variance).
        condition_number: Condition number of the retained standardized
            correlation-whitening spectrum (``1.0`` for ``shrinkage='none'``
            or ``'diagonal'``, ``NaN`` if degenerate).
        per_partition_pair_rdms: 2-D array of shape
            ``(n_partitions * (n_partitions - 1) // 2, n_pairs)`` giving the
            cross-validated dissimilarity vector for each unordered partition
            pair ``(m1, m2)`` with ``m1 < m2``.
        has_degenerate_noise: ``True`` when residual noise whitening was
            requested and either all features had zero residual noise, any
            informative feature had zero/rounding-residue residual noise
            (infinite Mahalanobis SNR), or extreme SNR overflowed float64,
            yielding ``NaN`` dissimilarities.
        params: Recorded call parameters.
    """

    rdm: np.ndarray
    rdm_matrix: np.ndarray
    conditions: Tuple[_RSAAny, ...]
    partitions: Tuple[_RSAAny, ...]
    n_conditions: int
    n_partitions: int
    n_features: int
    residual_dof: int
    shrinkage_intensity: float
    effective_rank: int
    condition_number: float
    per_partition_pair_rdms: np.ndarray
    has_degenerate_noise: bool
    params: _RSADict[str, _RSAAny] = _rsa_field(default_factory=dict)

    def to_dict(self) -> _RSADict[str, _RSAAny]:
        """Serialize all fields to JSON-friendly Python builtins."""
        return {
            "rdm": self.rdm.tolist(),
            "rdm_matrix": self.rdm_matrix.tolist(),
            "conditions": list(self.conditions),
            "partitions": list(self.partitions),
            "n_conditions": int(self.n_conditions),
            "n_partitions": int(self.n_partitions),
            "n_features": int(self.n_features),
            "residual_dof": int(self.residual_dof),
            "shrinkage_intensity": float(self.shrinkage_intensity),
            "effective_rank": int(self.effective_rank),
            "condition_number": float(self.condition_number),
            "per_partition_pair_rdms": self.per_partition_pair_rdms.tolist(),
            "has_degenerate_noise": bool(self.has_degenerate_noise),
            "params": _rsa_deepcopy(self.params),
        }


def crossnobis_rdm(
    X: _RSAAny,
    conditions: _RSAAny,
    partitions: _RSAAny,
    *,
    shrinkage: _RSAAny = "ledoit_wolf",
    normalize_by_features: bool = True,
) -> CrossnobisRDMResult:
    r"""Compute an unbiased cross-validated Mahalanobis (crossnobis) RDM.

    Standard Euclidean and Mahalanobis RDMs carry a strictly positive
    noise-inflation bias when estimated on noisy trials. Given independent
    partitions (e.g. recording blocks, sessions, or disjoint trial splits)
    covering the same :math:`N \ge 2` conditions, the crossnobis estimator
    (Walther et al., 2016) computes the average cross-partition bilinear form
    across all :math:`M(M-1)/2` unordered partition pairs:

    .. math::

        d^2(a, b) = \frac{1}{P} \cdot \frac{2}{M(M-1)} \sum_{1 \le m < m' \le M}
        (\hat{b}_{m,a} - \hat{b}_{m,b})^\top \hat{\Sigma}^{-1}
        (\hat{b}_{m',a} - \hat{b}_{m',b})

    where :math:`\hat{b}_{m,c}` is the mean feature pattern for condition
    :math:`c` in partition :math:`m`, and :math:`\hat{\Sigma}` is the noise
    covariance estimated from pooled within-(partition, condition) residuals
    (:math:`\nu = N_{\text{trials}} - M N` degrees of freedom). Under
    independent Gaussian noise across partitions, :math:`\mathbb{E}[d^2(a,b)]`
    is strictly zero when :math:`\mu_a = \mu_b`, so individual entries can be
    negative by sampling fluctuation.

    **Noise covariance options (``shrinkage``):**

    - ``'ledoit_wolf'`` (default): analytical shrinkage toward the diagonal
      noise-variance matrix
      :math:`\hat{\Sigma} = (1-\hat{\lambda}) S + \hat{\lambda}\,\mathrm{diag}(S)`
      (Walther et al., 2016), computed on the pooled residual correlation
      matrix :math:`R` toward :math:`I` (using the standardized off-diagonal
      fourth-moment variance treating marginal variances as fixed, rather than
      Ledoit & Wolf's 2004 raw isotropic :math:`\mu I` target or Walther et
      al.'s covariance-weighted ``covdiag`` intensity) so the result is
      invariant to arbitrary per-feature scaling (sets :math:`\hat{\lambda} = 1`
      when :math:`\nu \le 1` or :math:`P_{\text{active}} = 1`).
    - ``'diagonal'``: univariate noise normalization dividing each active
      feature by its pooled within-cell residual standard deviation (equivalent
      to ``shrinkage=1.0``).
    - ``'none'``: unwhitened cross-validated squared Euclidean distance
      (:math:`\hat{\Sigma} = I`), which also runs when :math:`\nu = 0` (one
      trial per partition-condition cell).
    - ``float`` in ``[0, 1]``: explicit shrinkage weight :math:`\lambda` in
      :math:`(1-\lambda) S + \lambda\,\mathrm{diag}(S)` (``0.0`` uses the
      Moore-Penrose pseudoinverse of :math:`R` over eigenmodes above
      ``1e-12 * max_eig``; ``1.0`` equals ``'diagonal'``).

    **Degenerate-feature handling & qualifications:** Under whitening modes,
    completely flat dead features (zero residual variance and zero condition
    difference within ``128 * eps`` relative tolerance) are dropped cleanly so
    dead-channel padding does not dilute per-feature distances; by contrast, a
    noiseless informative feature (non-zero condition separation with zero or
    rounding-residue residual variance) has infinite Mahalanobis SNR and sets
    ``has_degenerate_noise=True`` (returning ``NaN``). Partitions must be
    statistically independent (shared noise across partitions reintroduces
    positive bias). Pooled within-cell residuals are independent of cell means
    under Gaussian noise; under heavy non-Gaussian noise, finite-sample
    dependence between residuals and means can introduce small higher-order
    bias. Note also that ``per_partition_pair_rdms`` share partitions and the
    pooled whitening matrix, so they are not independent replicates for
    :func:`rsa_noise_ceiling` (supply independent sessions/subjects instead).

    Args:
        X: 2-D real numeric array of shape ``(n_trials, n_features)`` with
            ``n_trials >= 4`` and ``n_features >= 1``.
        conditions: 1-D sequence of ``n_trials`` comparable condition labels
            (at least 2 distinct conditions).
        partitions: 1-D sequence of ``n_trials`` comparable independent
            partition labels (at least 2 distinct partitions; every partition
            must contain at least 1 trial for every condition).
        shrinkage: Noise-covariance estimator: ``'ledoit_wolf'`` (default),
            ``'diagonal'``, ``'none'``, or a finite float in ``[0.0, 1.0]``.
        normalize_by_features: If ``True`` (default), divide squared distances
            by the number of active non-constant features (equal to
            ``n_features`` when all features have non-zero residual variance;
            Walther et al., 2016).

    Returns:
        :class:`CrossnobisRDMResult` holding condensed ``rdm``, square
        ``rdm_matrix``, per-partition-pair RDMs, and whitening diagnostics.

    Raises:
        ValueError: On non-numeric/boolean/complex/non-finite/masked inputs,
            invalid shapes or lengths, ``< 2`` conditions or partitions,
            incomparable or missing labels, empty ``(partition, condition)``
            cells, invalid ``shrinkage``/``normalize_by_features``, or
            whitening requested with zero residual degrees of freedom.

    References:
        Walther, A., Nili, H., Ejaz, N., Alink, A., Kriegeskorte, N., &
        Diedrichsen, J. (2016). Reliability of dissimilarity measures for
        multi-voxel pattern analysis. *NeuroImage*, 137, 188-200.
        doi:10.1016/j.neuroimage.2015.12.012

        Ledoit, O., & Wolf, M. (2004). A well-conditioned estimator for
        large-dimensional covariance matrices. *Journal of Multivariate
        Analysis*, 88(2), 365-411.
        doi:10.1016/S0047-259X(03)00096-4
    """
    from ._crossnobis import (
        _compute_crossnobis,
        _validate_crossnobis_options,
        _validate_labels_1d,
        _validate_x,
    )

    func_name = "crossnobis_rdm"
    x_arr = _validate_x(X, func_name)
    n_trials, n_features = int(x_arr.shape[0]), int(x_arr.shape[1])
    cond_labels, cond_codes = _validate_labels_1d(conditions, n_trials, "conditions", func_name)
    part_labels, part_codes = _validate_labels_1d(partitions, n_trials, "partitions", func_name)

    n_conds = len(cond_labels)
    n_parts = len(part_labels)
    dof = n_trials - n_parts * n_conds
    mode, lam_fixed, norm_flag = _validate_crossnobis_options(
        shrinkage, normalize_by_features, dof, func_name
    )

    out = _compute_crossnobis(
        x_arr,
        cond_codes,
        part_codes,
        cond_labels,
        part_labels,
        mode,
        lam_fixed,
        norm_flag,
        func_name,
    )
    params: _RSADict[str, _RSAAny] = {
        "shrinkage": float(lam_fixed) if mode == "fixed" else mode,
        "normalize_by_features": norm_flag,
        "n_trials": n_trials,
        "n_conditions": n_conds,
        "n_partitions": n_parts,
        "n_features": n_features,
    }
    return CrossnobisRDMResult(
        rdm=out["rdm"],
        rdm_matrix=out["rdm_matrix"],
        conditions=cond_labels,
        partitions=part_labels,
        n_conditions=n_conds,
        n_partitions=n_parts,
        n_features=n_features,
        residual_dof=out["residual_dof"],
        shrinkage_intensity=out["shrinkage_intensity"],
        effective_rank=out["effective_rank"],
        condition_number=out["condition_number"],
        per_partition_pair_rdms=out["per_partition_pair_rdms"],
        has_degenerate_noise=out["has_degenerate_noise"],
        params=params,
    )


from dataclasses import dataclass as _cka_dataclass, field as _cka_field  # noqa: E402

from ._rng import DEFAULT_SEED as _CKA_DEFAULT_SEED, RNGLike as _CKARNGLike, recorded_rng as _cka_recorded_rng  # noqa: E402
from ._units import _OMITTED as _CKA_OMITTED, _check_signal_class as _cka_check_signal_class  # noqa: E402


@_cka_dataclass
class CKAResult(_RSADictAccessMixin):
    """Structured result of :func:`centered_kernel_alignment`.

    Attributes:
        cka: Primary Centered Kernel Alignment (unbiased HSIC-1 ratio when
            ``unbiased=True``, else biased HSIC ratio).
        cka_biased: Biased Gretton-Kornblith CKA comparator computed on the
            same kernel matrices.
        hsic_xy: Cross-HSIC estimate for the selected estimator.
        hsic_xx: Self-HSIC estimate of ``X``.
        hsic_yy: Self-HSIC estimate of ``Y``.
        jackknife_se: Leave-one-row-out or leave-one-group-out jackknife SE of
            ``cka`` when ``jackknife=True`` and eligible, else ``None``.
        p_value: Right-tailed Phipson-Smyth permutation p-value when
            ``n_surrogates > 0``, else ``None``.
        z_score: Surrogate z-score when ``n_surrogates >= 2`` and null varies,
            ``NaN`` if constant/single draw, or ``None`` when skipped.
        surrogate_mean: Mean valid surrogate CKA, or ``None``.
        surrogate_std: Sample SD (``ddof=1``) of valid surrogate CKA (``NaN``
            if ``< 2`` valid or constant null), or ``None``.
        kernel: ``"linear"`` or ``"rbf"``.
        unbiased: Whether unbiased HSIC-1 U-statistics were used for ``cka``.
        n_samples: Number of shared observations (rows).
        n_features_x: Feature count of ``X``.
        n_features_y: Feature count of ``Y``.
        is_degenerate: ``True`` if either representation is constant or
            self-HSIC is non-positive.
        seed_entropy: Integer seed entropy reproducing surrogate draws.
        params: Provenance dictionary of resolved parameters.
        diagnostics: Skip reasons, RBF bandwidths, and valid draw counts.
    """

    cka: float
    cka_biased: float
    hsic_xy: float
    hsic_xx: float
    hsic_yy: float
    jackknife_se: float | None
    p_value: float | None
    z_score: float | None
    surrogate_mean: float | None
    surrogate_std: float | None
    kernel: str
    unbiased: bool
    n_samples: int
    n_features_x: int
    n_features_y: int
    is_degenerate: bool
    seed_entropy: int
    params: _RSADict[str, _RSAAny] = _cka_field(default_factory=dict)
    diagnostics: _RSADict[str, _RSAAny] = _cka_field(default_factory=dict)

    def to_dict(self) -> _RSADict[str, _RSAAny]:
        """Serialize result fields into JSON-safe Python types."""
        return {
            "cka": self.cka,
            "cka_biased": self.cka_biased,
            "hsic_xy": self.hsic_xy,
            "hsic_xx": self.hsic_xx,
            "hsic_yy": self.hsic_yy,
            "jackknife_se": self.jackknife_se,
            "p_value": self.p_value,
            "z_score": self.z_score,
            "surrogate_mean": self.surrogate_mean,
            "surrogate_std": self.surrogate_std,
            "kernel": self.kernel,
            "unbiased": self.unbiased,
            "n_samples": self.n_samples,
            "n_features_x": self.n_features_x,
            "n_features_y": self.n_features_y,
            "is_degenerate": self.is_degenerate,
            "seed_entropy": self.seed_entropy,
            "params": _rsa_deepcopy(self.params),
            "diagnostics": _rsa_deepcopy(self.diagnostics),
        }


def centered_kernel_alignment(
    X: _RSAAny,
    Y: _RSAAny,
    *,
    kernel: str = "linear",
    rbf_sigma_scale: float = 1.0,
    unbiased: bool = True,
    groups: _RSAAny = None,
    jackknife: bool = False,
    null_method: str,
    n_surrogates: int,
    rng: _CKARNGLike = _CKA_DEFAULT_SEED,
    signal_class: _RSAAny = _CKA_OMITTED,
) -> CKAResult:
    """Compute linear or RBF Centered Kernel Alignment (CKA) with debiasing and nulls.

    Measures similarity between two representations ``X`` ``(n_samples, p_x)``
    and ``Y`` ``(n_samples, p_y)`` (Kornblith et al., 2019; Gretton et al.,
    2005), invariant to orthogonal transformations and isotropic scaling of
    each representation. When ``unbiased=True``, uses the exact ``O(n^2)``
    unbiased HSIC-1 U-statistic (Song et al., 2012, *Journal of Machine
    Learning Research* 13, 1393-1434) to remove the strong high-dimensional
    finite-sample bias of the classic biased CKA (always reported alongside as
    ``cka_biased``).

    For ``kernel="rbf"``, bandwidth is set to ``rbf_sigma_scale`` times each
    representation's median positive pairwise Euclidean distance (Kornblith et
    al., 2019, Section 3.3). Optional ``jackknife=True`` computes an exact
    ``O(n^2)`` leave-one-row-out or leave-one-group-out standard error using
    fixed kernel matrices (for RBF, bandwidth is held fixed at the full-sample
    median distance). Surrogate testing permutes rows/columns of ``L`` (within
    ``groups`` when provided) using the fixed observed denominator
    ``sqrt(hsic_xx * hsic_yy)``.

    Args:
        X: Real finite 2-D ``(n_samples, n_features_x)`` array.
        Y: Real finite 2-D ``(n_samples, n_features_y)`` array matching
            ``n_samples``.
        kernel: ``"linear"`` or ``"rbf"``.
        rbf_sigma_scale: Positive finite multiplier on each representation's
            median positive pairwise Euclidean distance (validated for both
            kernels).
        unbiased: Exact Python ``bool``. If ``True``, use Song et al. (2012)
            unbiased HSIC-1 (requires ``n_samples >= 4``); else biased HSIC
            (requires ``n_samples >= 2``).
        groups: Optional 1-D group labels of length ``n_samples`` restricting
            surrogates within groups and defining leave-one-group-out
            jackknife blocks.
        jackknife: Exact Python ``bool``. If ``True``, compute jackknife SE.
        null_method: Required keyword-only surrogate scheme: ``"row_shuffle"``
            or ``"circular_shift"``.
        n_surrogates: Required keyword-only non-negative integer number of
            surrogate draws (``0`` skips).
        rng: Random seed, ``np.random.Generator``, or ``None``.
        signal_class: Optional modality tag (one class or matching 2-tuple;
            see ``SIGNAL_CLASSES``).

    Returns:
        :class:`CKAResult` supporting attribute access, mapping access, and
        ``.to_dict()``.

    Raises:
        TypeError: If ``null_method`` or ``n_surrogates`` is omitted, or
            ``rng`` is invalid.
        ValueError: If ``X``/``Y`` are non-numeric, boolean, complex, masked,
            pandas objects, non-finite, non-2-D, shape-mismatched, or too
            short; or if any hyperparameter, ``groups``, or ``signal_class``
            is invalid.

    References:
        Kornblith, S., Norouzi, M., Lee, H., & Hinton, G. (2019). Similarity
        of neural network representations revisited. arXiv:1905.00414.
        doi:10.48550/arXiv.1905.00414

        Gretton, A., Bousquet, O., Smola, A., & Schölkopf, B. (2005).
        Measuring statistical dependence with Hilbert-Schmidt norms. Lecture
        Notes in Computer Science, 63-77. doi:10.1007/11564089_7

        Song, L., Smola, A., Gretton, A., Bedo, J., & Borgwardt, K. (2012).
        Feature Selection via Dependence Maximization. Journal of Machine
        Learning Research, 13(47), 1393-1434. (no DOI;
        http://jmlr.org/papers/v13/song12a.html)

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. Statistical Applications in Genetics and Molecular Biology,
        9(1). doi:10.2202/1544-6115.1585
    """
    from ._cka import _compute_cka, _validate_cka_inputs

    func_name = "centered_kernel_alignment"
    _cka_check_signal_class(func_name, signal_class, 2)
    checked_class = None if signal_class is _CKA_OMITTED else signal_class
    cfg = _validate_cka_inputs(
        X,
        Y,
        kernel=kernel,
        rbf_sigma_scale=rbf_sigma_scale,
        unbiased=unbiased,
        groups=groups,
        jackknife=jackknife,
        null_method=null_method,
        n_surrogates=n_surrogates,
        func_name=func_name,
    )
    gen, seed_entropy = _cka_recorded_rng(rng, func_name)
    out = _compute_cka(cfg, gen=gen, seed_entropy=seed_entropy, checked_class=checked_class)
    out["params"]["surrogate_seed_entropy"] = int(seed_entropy)
    return CKAResult(**out)


