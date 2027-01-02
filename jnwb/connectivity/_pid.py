"""Gaussian-Copula Partial Information Decomposition (MMI-PID).

Implements bivariate-source Partial Information Decomposition (Williams & Beer,
2010) in the Gaussian-copula Minimum Mutual Information (MMI-PID) formulation
of Barrett (2015), reusing the rank-based Gaussian-copula normalization and
analytical Wishart digamma entropy bias subtraction of Ince et al. (2017).

Decomposes the joint mutual information ``I(X1, X2; Y)`` into four atoms:
- ``redundancy = min(I(X1; Y), I(X2; Y))``
- ``unique_1   = I(X1; Y) - redundancy``
- ``unique_2   = I(X2; Y) - redundancy``
- ``synergy    = I(X1, X2; Y) - max(I(X1; Y), I(X2; Y))``

satisfying the exact additive identities ``I(X1, X2; Y) = R + U1 + U2 + S``,
``I(X1; Y) = R + U1``, ``I(X2; Y) = R + U2``, and
``co_information = R - S = I(X1; Y) + I(X2; Y) - I(X1, X2; Y)``.

References:
    Barrett, A. B. (2015). Exploration of synergistic and redundant
    information sharing in static and dynamical Gaussian systems.
    *Physical Review E*, 91(5), 052802. doi:10.1103/PhysRevE.91.052802

    Ince, R. A. A., Giordano, B. L., Kayser, C., Rousselet, G. A., Gross, J.,
    & Schyns, P. G. (2017). A statistical framework for neuroimaging data
    analysis based on mutual information estimated via a Gaussian copula.
    *Human Brain Mapping*, 38(3), 1541-1573. doi:10.1002/hbm.23471

    Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
    zero: calculating exact p-values when permutations are randomly drawn.
    *Statistical Applications in Genetics and Molecular Biology*, 9(1).
    doi:10.2202/1544-6115.1585
"""

from __future__ import annotations

import math
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._units import _OMITTED, _check_signal_class
from ..permutation import _count_at_least_as_extreme, _p_from_count
from ._cca import _check_nonbool_int
from ._gcmi import (
    _VALID_SURROGATE_METHODS,
    _VALID_Y_TYPES,
    _copnorm_and_reduce,
    _gaussian_entropy_bits,
    _make_group_bins,
    _mi_continuous_pair,
    _mi_discrete,
    _permute_indices,
    _reduce_centered,
    _validate_continuous_matrix,
    _validate_discrete_labels,
)

__all__ = [
    "PIDResult",
    "partial_information_decomposition",
]

_ATOM_KEYS = ("total_mi", "redundancy", "unique_1", "unique_2", "synergy", "net_synergy")


@dataclass
class PIDResult(DictAccessMixin):
    """Structured result of :func:`partial_information_decomposition`.

    All information atoms are in **bits** (``log2``). When
    ``bias_correct=True``, finite-sample Wishart digamma bias subtraction is
    applied without silent clamping so exact additivity and null unbiasedness
    hold (individual bias-corrected atoms may be slightly negative on finite
    null samples); uncorrected plug-in atoms are always returned alongside.

    Attributes:
        total_mi: Joint mutual information ``I(X1, X2; Y)`` in bits.
        mi_x1: Marginal mutual information ``I(X1; Y)`` in bits.
        mi_x2: Marginal mutual information ``I(X2; Y)`` in bits.
        redundancy: MMI redundancy ``min(I1, I2)`` in bits.
        unique_1: Unique information from ``x1`` (``I1 - R``) in bits.
        unique_2: Unique information from ``x2`` (``I2 - R``) in bits.
        synergy: Complementary joint information ``I12 - max(I1, I2)`` in bits.
        co_information: ``R - S = I1 + I2 - I12`` in bits (positive for net
            redundancy, matching :func:`gaussian_copula_mi`).
        net_synergy: ``S - R = I12 - I1 - I2`` in bits (positive for net
            complementary coding).
        total_mi_uncorrected: Plug-in ``I(X1, X2; Y)`` in bits.
        redundancy_uncorrected: Plug-in redundancy in bits.
        unique_1_uncorrected: Plug-in ``unique_1`` in bits.
        unique_2_uncorrected: Plug-in ``unique_2`` in bits.
        synergy_uncorrected: Plug-in ``synergy`` in bits.
        p_total: One-sided (``greater``) Phipson-Smyth p-value under the global
            independence null ``H0: (X1, X2) perp Y`` when ``n_surrogates > 0``.
        p_redundancy: One-sided (``greater``) global-null p-value for
            ``redundancy``.
        p_unique_1: One-sided (``greater``) global-null p-value for
            ``unique_1``.
        p_unique_2: One-sided (``greater``) global-null p-value for
            ``unique_2``.
        p_synergy: One-sided (``greater``) global-null p-value for ``synergy``.
        p_net_synergy: Two-sided Phipson-Smyth global-null p-value for
            ``net_synergy``.
        surrogate_means: Mapping of atom names to surrogate means when
            ``n_surrogates > 0``, else ``None``.
        surrogate_stds: Mapping of atom names to surrogate sample SDs
            (``ddof=1``) when ``n_surrogates > 0`` (``NaN`` if fewer than 2
            finite surrogate draws), else ``None``.
        n_obs: Number of observations.
        n_features_x1: Input column count in ``x1``.
        n_features_x2: Input column count in ``x2``.
        n_features_y: Input column count in ``y`` (``1`` if discrete).
        n_classes: Unique discrete class count when ``y_type="discrete"``.
        y_type: ``"continuous"`` or ``"discrete"``.
        bias_corrected: Whether Wishart digamma bias subtraction was applied.
        n_surrogates: Number of surrogate draws executed.
        is_degenerate: ``True`` if both sources or continuous ``y`` are
            constant.
        seed_entropy: Integer entropy reproducing surrogate draws via ``rng=``.
        params: Resolved call parameters including ``surrogate_seed_entropy``.
        diagnostics: Active ranks, collinearity reduction flag, and
            ``near_deterministic`` flag.
    """

    total_mi: float
    mi_x1: float
    mi_x2: float
    redundancy: float
    unique_1: float
    unique_2: float
    synergy: float
    co_information: float
    net_synergy: float
    total_mi_uncorrected: float
    redundancy_uncorrected: float
    unique_1_uncorrected: float
    unique_2_uncorrected: float
    synergy_uncorrected: float
    p_total: float | None
    p_redundancy: float | None
    p_unique_1: float | None
    p_unique_2: float | None
    p_synergy: float | None
    p_net_synergy: float | None
    surrogate_means: dict[str, float] | None
    surrogate_stds: dict[str, float] | None
    n_obs: int
    n_features_x1: int
    n_features_x2: int
    n_features_y: int
    n_classes: int | None
    y_type: str
    bias_corrected: bool
    n_surrogates: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""

        def _opt_float(val: float | None) -> float | None:
            return None if val is None else float(val)

        return {
            "total_mi": float(self.total_mi),
            "mi_x1": float(self.mi_x1),
            "mi_x2": float(self.mi_x2),
            "redundancy": float(self.redundancy),
            "unique_1": float(self.unique_1),
            "unique_2": float(self.unique_2),
            "synergy": float(self.synergy),
            "co_information": float(self.co_information),
            "net_synergy": float(self.net_synergy),
            "total_mi_uncorrected": float(self.total_mi_uncorrected),
            "redundancy_uncorrected": float(self.redundancy_uncorrected),
            "unique_1_uncorrected": float(self.unique_1_uncorrected),
            "unique_2_uncorrected": float(self.unique_2_uncorrected),
            "synergy_uncorrected": float(self.synergy_uncorrected),
            "p_total": _opt_float(self.p_total),
            "p_redundancy": _opt_float(self.p_redundancy),
            "p_unique_1": _opt_float(self.p_unique_1),
            "p_unique_2": _opt_float(self.p_unique_2),
            "p_synergy": _opt_float(self.p_synergy),
            "p_net_synergy": _opt_float(self.p_net_synergy),
            "surrogate_means": (
                None if self.surrogate_means is None else {k: float(v) for k, v in self.surrogate_means.items()}
            ),
            "surrogate_stds": (
                None if self.surrogate_stds is None else {k: float(v) for k, v in self.surrogate_stds.items()}
            ),
            "n_obs": int(self.n_obs),
            "n_features_x1": int(self.n_features_x1),
            "n_features_x2": int(self.n_features_x2),
            "n_features_y": int(self.n_features_y),
            "n_classes": None if self.n_classes is None else int(self.n_classes),
            "y_type": str(self.y_type),
            "bias_corrected": bool(self.bias_corrected),
            "n_surrogates": int(self.n_surrogates),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": deepcopy(self.params),
            "diagnostics": deepcopy(self.diagnostics),
        }


def _decompose_mmi(
    i1: float,
    i2: float,
    i12: float,
    *,
    r1_zero: bool = False,
    r2_zero: bool = False,
) -> tuple[float, float, float, float, float, float]:
    """Compute MMI-PID atoms handling constant sources and ``inf`` MI cleanly."""
    if r1_zero and r2_zero:
        return 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
    if r1_zero:
        # Preserve exact identities without attributing negative bias residual to constant x1.
        return 0.0, 0.0, float(i2), 0.0, 0.0, 0.0
    if r2_zero:
        return 0.0, float(i1), 0.0, 0.0, 0.0, 0.0

    i1_inf = math.isinf(i1) and i1 > 0.0
    i2_inf = math.isinf(i2) and i2 > 0.0
    i12_inf = math.isinf(i12) and i12 > 0.0

    if i1_inf and i2_inf:
        return math.inf, math.nan, math.nan, math.nan, math.nan, math.nan
    if i1_inf:
        return float(i2), math.inf, 0.0, math.nan, math.nan, math.nan
    if i2_inf:
        return float(i1), 0.0, math.inf, math.nan, math.nan, math.nan
    if i12_inf:
        red = float(min(i1, i2))
        u1 = float(i1 - red)
        u2 = float(i2 - red)
        return red, u1, u2, math.inf, -math.inf, math.inf

    if not (math.isfinite(i1) and math.isfinite(i2) and math.isfinite(i12)):
        return math.nan, math.nan, math.nan, math.nan, math.nan, math.nan

    red = float(min(i1, i2))
    u1 = float(i1 - red)
    u2 = float(i2 - red)
    syn = float(i12 - max(i1, i2))
    co_info = float(red - syn)
    net_syn = float(syn - red)
    return red, u1, u2, syn, co_info, net_syn


def _compute_single_mi(
    x_r: np.ndarray,
    y_r: np.ndarray,
    class_indices: list[np.ndarray],
    *,
    y_type: str,
    bias_correct: bool,
) -> tuple[float, float, bool]:
    """Evaluate ``I(X; Y)`` (returning ``0.0`` when ``x_r`` has 0 active columns)."""
    if x_r.shape[1] == 0:
        return 0.0, 0.0, False
    if y_type == "continuous":
        return _mi_continuous_pair(x_r, y_r, bias_correct=bias_correct)
    return _mi_discrete(x_r, class_indices, bias_correct=bias_correct)


def _mi_continuous_precomputed(
    x_r: np.ndarray,
    y_p: np.ndarray,
    hx: float,
    hy: float,
    sx: bool,
    sy: bool,
    *,
    bias_correct: bool,
) -> float:
    """Equivalent to ``_mi_continuous_pair`` up to float rounding, reusing marginals."""
    if x_r.shape[1] == 0 or sx or sy:
        return 0.0
    xy = np.concatenate([x_r, y_p], axis=1)
    hxy, _, sxy = _gaussian_entropy_bits(xy, bias_correct=bias_correct)
    if sxy:
        return math.inf
    return float(hx + hy - hxy)


def _mi_discrete_precomputed(
    x_r: np.ndarray,
    hx: float,
    sx: bool,
    perm_indices: list[np.ndarray],
    n_obs: float,
    *,
    bias_correct: bool,
) -> float:
    """Bit-identical to ``_mi_discrete`` reusing precomputed ``H(X)``."""
    if x_r.shape[1] == 0 or sx:
        return 0.0
    h_cond = 0.0
    for idx in perm_indices:
        xc = x_r[idx]
        xc = xc - np.mean(xc, axis=0, keepdims=True)
        hc, _, sc = _gaussian_entropy_bits(xc, bias_correct=bias_correct)
        if sc:
            return math.inf
        h_cond += (float(idx.size) / n_obs) * hc
    return float(hx - h_cond)


def _phipson_smyth_stat(obs: float, draws: np.ndarray, tail: str) -> float:
    """Compute Phipson-Smyth p-value handling finite and ``+inf`` observations."""
    n_surr = int(draws.shape[0])
    if math.isnan(obs):
        return math.nan
    if math.isfinite(obs):
        fin_mask = np.isfinite(draws)
        if np.all(fin_mask):
            cnt = _count_at_least_as_extreme(draws, obs, tail)
            return float(_p_from_count(cnt, n_surr, tail))
        valid = draws[~np.isnan(draws)]
        if valid.size == 0:
            return math.nan
        fin = valid[np.isfinite(valid)]
        upper = int(np.sum(np.isposinf(valid))) + _count_at_least_as_extreme(
            fin, obs, "greater"
        )
        if tail == "greater":
            return float(_p_from_count(upper, int(valid.size), "greater"))
        lower = int(np.sum(np.isneginf(valid))) + _count_at_least_as_extreme(
            fin, obs, "less"
        )
        return float(_p_from_count(min(upper, lower), int(valid.size), "two-sided"))
    # obs is +/- inf
    non_nan = draws[~np.isnan(draws)]
    if non_nan.size == 0:
        return math.nan
    if tail == "greater":
        cnt = int(np.sum(np.isposinf(non_nan))) if obs > 0 else int(non_nan.size)
        return float(_p_from_count(cnt, int(non_nan.size), "greater"))
    cnt = int(np.sum(np.isposinf(non_nan) if obs > 0 else np.isneginf(non_nan)))
    return float(_p_from_count(cnt, int(non_nan.size), "two-sided"))


def _run_pid_surrogates(
    x1_r: np.ndarray,
    x2_r: np.ndarray,
    x12_r: np.ndarray,
    y_r: np.ndarray,
    y_codes: np.ndarray | None,
    n_classes: int | None,
    obs_atoms: dict[str, float],
    *,
    y_type: str,
    bias_correct: bool,
    n_surrogates: int,
    group_bins: list[np.ndarray] | None,
    surrogate_method: str,
    gen: np.random.Generator,
) -> tuple[dict[str, float], dict[str, float], dict[str, float]]:
    """Evaluate global target-independence null ``H0: (X1, X2) perp Y``."""
    n_obs = int(x12_r.shape[0])
    n_obs_f = float(n_obs)

    hx1, _, sx1 = _gaussian_entropy_bits(x1_r, bias_correct=bias_correct)
    hx2, _, sx2 = _gaussian_entropy_bits(x2_r, bias_correct=bias_correct)
    hx12, _, sx12 = _gaussian_entropy_bits(x12_r, bias_correct=bias_correct)
    hy, _, sy = (
        _gaussian_entropy_bits(y_r, bias_correct=bias_correct)
        if y_type == "continuous"
        else (0.0, 0.0, False)
    )

    surr_draws = {k: np.empty(n_surrogates, dtype=np.float64) for k in _ATOM_KEYS}

    for b in range(n_surrogates):
        perm = _permute_indices(n_obs, group_bins, surrogate_method, gen)
        if y_type == "continuous":
            yp = y_r[perm]
            i1 = _mi_continuous_precomputed(x1_r, yp, hx1, hy, sx1, sy, bias_correct=bias_correct)
            i2 = _mi_continuous_precomputed(x2_r, yp, hx2, hy, sx2, sy, bias_correct=bias_correct)
            i12 = _mi_continuous_precomputed(x12_r, yp, hx12, hy, sx12, sy, bias_correct=bias_correct)
        else:
            assert y_codes is not None and n_classes is not None
            perm_codes = y_codes[perm]
            perm_idx = [np.flatnonzero(perm_codes == k) for k in range(n_classes)]
            i1 = _mi_discrete_precomputed(x1_r, hx1, sx1, perm_idx, n_obs_f, bias_correct=bias_correct)
            i2 = _mi_discrete_precomputed(x2_r, hx2, sx2, perm_idx, n_obs_f, bias_correct=bias_correct)
            i12 = _mi_discrete_precomputed(x12_r, hx12, sx12, perm_idx, n_obs_f, bias_correct=bias_correct)
        red, u1, u2, syn, _, net_syn = _decompose_mmi(
            i1, i2, i12, r1_zero=(x1_r.shape[1] == 0), r2_zero=(x2_r.shape[1] == 0)
        )
        surr_draws["total_mi"][b] = i12
        surr_draws["redundancy"][b] = red
        surr_draws["unique_1"][b] = u1
        surr_draws["unique_2"][b] = u2
        surr_draws["synergy"][b] = syn
        surr_draws["net_synergy"][b] = net_syn

    p_vals: dict[str, float] = {}
    s_means: dict[str, float] = {}
    s_stds: dict[str, float] = {}
    for key in _ATOM_KEYS:
        col = surr_draws[key]
        tail = "two-sided" if key == "net_synergy" else "greater"
        p_vals[key] = _phipson_smyth_stat(obs_atoms[key], col, tail)
        fin = col[np.isfinite(col)]
        s_means[key] = float(np.mean(fin)) if fin.size >= 1 else math.nan
        s_stds[key] = float(np.std(fin, ddof=1)) if fin.size >= 2 else math.nan

    return p_vals, s_means, s_stds


def partial_information_decomposition(
    x1: Any,
    x2: Any,
    y: Any,
    *,
    y_type: str = "continuous",
    bias_correct: bool = True,
    n_surrogates: int,
    surrogate_method: str = "row_shuffle",
    groups: Any = None,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> PIDResult:
    """Compute Gaussian-Copula Minimum Mutual Information PID (MMI-PID).

    Decomposes the joint Gaussian-copula mutual information ``I(X1, X2; Y)``
    between two source blocks (``x1``, ``x2``) and a continuous or discrete
    target ``y`` into four non-overlapping information atoms following
    Williams & Beer (2010) and Barrett (2015), reusing the rank-based
    Gaussian-copula normalization and analytical Wishart digamma entropy bias
    subtraction of Ince et al. (2017):

    - ``redundancy = min(I(X1; Y), I(X2; Y))``
    - ``unique_1   = I(X1; Y) - redundancy``
    - ``unique_2   = I(X2; Y) - redundancy``
    - ``synergy    = I(X1, X2; Y) - max(I(X1; Y), I(X2; Y))``

    All values are reported in **bits** (``log2``) and satisfy
    ``total_mi = redundancy + unique_1 + unique_2 + synergy`` and
    ``co_information = redundancy - synergy = -net_synergy``.

    Scope notes:
    - Gaussian-copula MMI-PID captures linear-covariance complementary coding
      (such as suppressor variables or anti-correlated shared inputs), not
      symmetric quadratic XOR relationships.
    - When ``bias_correct=True``, finite-sample Wishart digamma bias
      subtraction is applied without silent clamping so exact additivity and
      null unbiasedness hold; plug-in uncorrected atoms are returned alongside.
    - Surrogate p-values test the global target-independence null
      ``H0: (X1, X2) perp Y`` by permuting/shifting ``y`` while keeping the
      joint ``(X1, X2)`` distribution intact (uncorrected across atoms); they
      do not test a conditional zero-complementary-information null given
      nonzero marginal dependence.

    References:
        Barrett, A. B. (2015). Exploration of synergistic and redundant
        information sharing in static and dynamical Gaussian systems.
        Physical Review E, 91(5), 052802. doi:10.1103/PhysRevE.91.052802

        Ince, R. A. A., Giordano, B. L., Kayser, C., Rousselet, G. A., Gross,
        J., & Schyns, P. G. (2017). A statistical framework for neuroimaging
        data analysis based on mutual information estimated via a Gaussian
        copula. Human Brain Mapping, 38(3), 1541-1573.
        doi:10.1002/hbm.23471

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. Statistical Applications in Genetics and Molecular Biology,
        9(1). doi:10.2202/1544-6115.1585

    Args:
        x1: First continuous source block of shape ``(n_obs,)`` or
            ``(n_obs, n_features_x1)``.
        x2: Second continuous source block of shape ``(n_obs,)`` or
            ``(n_obs, n_features_x2)``.
        y: Continuous target of shape ``(n_obs,)`` or
            ``(n_obs, n_features_y)`` when ``y_type="continuous"``, or 1-D
            hashable discrete class labels (``>= 2`` classes) when
            ``y_type="discrete"``.
        y_type: ``"continuous"`` (default) or ``"discrete"``.
        bias_correct: Exact Python ``bool``. Subtract analytical Wishart
            digamma entropy bias when ``True`` (default).
        n_surrogates: Required keyword-only integer ``>= 0`` giving the
            number of global-null surrogate draws.
        surrogate_method: ``"row_shuffle"`` (default) or ``"circular_shift"``.
        groups: Optional 1-D length-``n_obs`` group labels constraining
            surrogates within strata.
        rng: Random seed, ``np.random.Generator``, or ``None``.
        signal_class: Optional modality tag (or tuple matching continuous
            inputs).

    Returns:
        :class:`PIDResult` supporting attribute access, mapping access, and
        ``.to_dict()``.

    Raises:
        TypeError: If ``n_surrogates`` is omitted or ``rng`` is invalid.
        ValueError: On non-numeric/boolean/complex/non-finite/masked/DataFrame
            continuous inputs, invalid labels or shapes, mismatched ``n_obs``,
            invalid hyperparameters, insufficient degrees of freedom (overall
            or per discrete class), or trivial ``groups`` when
            ``n_surrogates > 0``.
    """
    func_name = "partial_information_decomposition"
    if not isinstance(y_type, str) or y_type not in _VALID_Y_TYPES:
        raise ValueError(
            f"{func_name}: y_type must be one of {_VALID_Y_TYPES}; got {y_type!r}."
        )
    if not isinstance(surrogate_method, str) or surrogate_method not in _VALID_SURROGATE_METHODS:
        raise ValueError(
            f"{func_name}: surrogate_method must be one of {_VALID_SURROGATE_METHODS}; "
            f"got {surrogate_method!r}."
        )
    if not isinstance(bias_correct, bool):
        raise ValueError(
            f"{func_name}: bias_correct must be a Python bool; got {type(bias_correct).__name__}."
        )
    n_surr = _check_nonbool_int(n_surrogates, "n_surrogates", 0, func_name)

    n_cont_inputs = 2 + (1 if y_type == "continuous" else 0)
    _check_signal_class(func_name, signal_class, n_cont_inputs)
    checked_class = None if signal_class is _OMITTED else signal_class

    x1_arr = _validate_continuous_matrix(x1, "x1", func_name)
    x2_arr = _validate_continuous_matrix(x2, "x2", func_name)
    n_obs = int(x1_arr.shape[0])
    n_fx1 = int(x1_arr.shape[1])
    n_fx2 = int(x2_arr.shape[1])
    if x2_arr.shape[0] != n_obs:
        raise ValueError(
            f"{func_name}: x2 has {x2_arr.shape[0]} rows, expected {n_obs} matching x1."
        )

    y_arr: np.ndarray | None = None
    y_codes: np.ndarray | None = None
    n_classes: int | None = None
    if y_type == "continuous":
        y_arr = _validate_continuous_matrix(y, "y", func_name)
        if y_arr.shape[0] != n_obs:
            raise ValueError(
                f"{func_name}: y has {y_arr.shape[0]} rows, expected {n_obs} matching x1."
            )
        n_fy = int(y_arr.shape[1])
    else:
        y_codes, n_classes = _validate_discrete_labels(
            y, "y", n_obs, func_name, require_two_classes=True
        )
        n_fy = 1

    group_bins: list[np.ndarray] | None = None
    n_groups = 0
    if groups is not None:
        g_codes, n_groups = _validate_discrete_labels(
            groups, "groups", n_obs, func_name, require_two_classes=False
        )
        group_bins = _make_group_bins(g_codes)
        if n_surr > 0 and max(int(idx.size) for idx in group_bins) < 2:
            raise ValueError(
                f"{func_name}: groups must contain at least one stratum with >= 2 rows "
                "when n_surrogates > 0."
            )
        if y_type == "discrete" and n_surr > 0:
            assert y_codes is not None
            if not any(int(np.unique(y_codes[idx]).size) >= 2 for idx in group_bins):
                raise ValueError(
                    f"{func_name}: groups must contain at least one stratum with >= 2 distinct "
                    "discrete class labels when y_type='discrete' and n_surrogates > 0."
                )

    gen, seed_entropy = recorded_rng(rng, func_name)

    x1_r = _copnorm_and_reduce(x1_arr)
    x2_r = _copnorm_and_reduce(x2_arr)
    r1 = int(x1_r.shape[1])
    r2 = int(x2_r.shape[1])
    if r1 == 0 and r2 == 0:
        x12_r = np.empty((n_obs, 0), dtype=np.float64)
    elif r1 == 0:
        x12_r = x2_r
    elif r2 == 0:
        x12_r = x1_r
    else:
        # Reduce collinearity across [X1, X2] so exact duplicates (x2 == x1) stay full-rank.
        x12_r = _reduce_centered(np.concatenate([x1_r, x2_r], axis=1))
    r12 = int(x12_r.shape[1])

    if y_type == "continuous":
        assert y_arr is not None
        y_r = _copnorm_and_reduce(y_arr)
        r_y = int(y_r.shape[1])
    else:
        y_r = np.empty((n_obs, 0), dtype=np.float64)
        r_y = 0

    params: dict[str, Any] = {
        "y_type": y_type,
        "bias_correct": bias_correct,
        "n_surrogates": n_surr,
        "surrogate_method": surrogate_method,
        "surrogate_scheme": surrogate_method if n_surr > 0 else None,
        "surrogate_seed_entropy": int(seed_entropy),
        "n_groups": int(n_groups),
        "signal_class": checked_class,
    }
    diagnostics: dict[str, Any] = {
        "rank_x1": r1,
        "rank_x2": r2,
        "rank_x12": r12,
        "rank_y": r_y,
        "cross_source_collinear_dropped": bool(r12 < r1 + r2),
        "near_deterministic": False,
        "reason": None,
    }

    if r12 == 0 or (y_type == "continuous" and r_y == 0):
        diagnostics["reason"] = "constant_sources" if r12 == 0 else "constant_y"
        p_deg = math.nan if n_surr > 0 else None
        means_deg = {k: math.nan for k in _ATOM_KEYS} if n_surr > 0 else None
        stds_deg = {k: math.nan for k in _ATOM_KEYS} if n_surr > 0 else None
        return PIDResult(
            total_mi=0.0,
            mi_x1=0.0,
            mi_x2=0.0,
            redundancy=0.0,
            unique_1=0.0,
            unique_2=0.0,
            synergy=0.0,
            co_information=0.0,
            net_synergy=0.0,
            total_mi_uncorrected=0.0,
            redundancy_uncorrected=0.0,
            unique_1_uncorrected=0.0,
            unique_2_uncorrected=0.0,
            synergy_uncorrected=0.0,
            p_total=p_deg,
            p_redundancy=p_deg,
            p_unique_1=p_deg,
            p_unique_2=p_deg,
            p_synergy=p_deg,
            p_net_synergy=p_deg,
            surrogate_means=means_deg,
            surrogate_stds=stds_deg,
            n_obs=n_obs,
            n_features_x1=n_fx1,
            n_features_x2=n_fx2,
            n_features_y=n_fy,
            n_classes=n_classes,
            y_type=y_type,
            bias_corrected=bias_correct,
            n_surrogates=n_surr,
            is_degenerate=True,
            seed_entropy=int(seed_entropy),
            params=params,
            diagnostics=diagnostics,
        )

    dof_margin = 1 if bias_correct else 0
    class_indices: list[np.ndarray] = []
    if y_type == "continuous":
        needed = r12 + r_y + dof_margin
        if n_obs <= needed:
            raise ValueError(
                f"{func_name}: insufficient observations ({n_obs}) for active dimensions "
                f"(rank_x12={r12}, rank_y={r_y}, bias_correct={bias_correct}); "
                f"need n_obs > {needed}."
            )
    else:
        assert y_codes is not None and n_classes is not None
        needed_cls = r12 + dof_margin
        for k in range(n_classes):
            idx = np.flatnonzero(y_codes == k)
            if idx.size <= needed_cls:
                raise ValueError(
                    f"{func_name}: class {k} has only {idx.size} observations; "
                    f"need > {needed_cls} for rank_x12={r12}, bias_correct={bias_correct}."
                )
            class_indices.append(idx)

    i1_val, i1_raw, nd1 = _compute_single_mi(
        x1_r, y_r, class_indices, y_type=y_type, bias_correct=bias_correct
    )
    i2_val, i2_raw, nd2 = _compute_single_mi(
        x2_r, y_r, class_indices, y_type=y_type, bias_correct=bias_correct
    )
    i12_val, i12_raw, nd12 = _compute_single_mi(
        x12_r, y_r, class_indices, y_type=y_type, bias_correct=bias_correct
    )
    diagnostics["near_deterministic"] = bool(nd1 or nd2 or nd12)

    red, u1, u2, syn, co_info, net_syn = _decompose_mmi(
        i1_val, i2_val, i12_val, r1_zero=(r1 == 0), r2_zero=(r2 == 0)
    )
    red_raw, u1_raw, u2_raw, syn_raw, _, _ = _decompose_mmi(
        i1_raw, i2_raw, i12_raw, r1_zero=(r1 == 0), r2_zero=(r2 == 0)
    )

    p_total = p_red = p_u1 = p_u2 = p_syn = p_net_syn = None
    s_means: dict[str, float] | None = None
    s_stds: dict[str, float] | None = None
    if n_surr > 0:
        obs_atoms = {
            "total_mi": float(i12_val),
            "redundancy": red,
            "unique_1": u1,
            "unique_2": u2,
            "synergy": syn,
            "net_synergy": net_syn,
        }
        p_vals, s_means, s_stds = _run_pid_surrogates(
            x1_r,
            x2_r,
            x12_r,
            y_r,
            y_codes,
            n_classes,
            obs_atoms,
            y_type=y_type,
            bias_correct=bias_correct,
            n_surrogates=n_surr,
            group_bins=group_bins,
            surrogate_method=surrogate_method,
            gen=gen,
        )
        p_total = p_vals["total_mi"]
        p_red = p_vals["redundancy"]
        p_u1 = p_vals["unique_1"]
        p_u2 = p_vals["unique_2"]
        p_syn = p_vals["synergy"]
        p_net_syn = p_vals["net_synergy"]

    return PIDResult(
        total_mi=float(i12_val),
        mi_x1=float(i1_val),
        mi_x2=float(i2_val),
        redundancy=red,
        unique_1=u1,
        unique_2=u2,
        synergy=syn,
        co_information=co_info,
        net_synergy=net_syn,
        total_mi_uncorrected=float(i12_raw),
        redundancy_uncorrected=red_raw,
        unique_1_uncorrected=u1_raw,
        unique_2_uncorrected=u2_raw,
        synergy_uncorrected=syn_raw,
        p_total=p_total,
        p_redundancy=p_red,
        p_unique_1=p_u1,
        p_unique_2=p_u2,
        p_synergy=p_syn,
        p_net_synergy=p_net_syn,
        surrogate_means=s_means,
        surrogate_stds=s_stds,
        n_obs=n_obs,
        n_features_x1=n_fx1,
        n_features_x2=n_fx2,
        n_features_y=n_fy,
        n_classes=n_classes,
        y_type=y_type,
        bias_corrected=bias_correct,
        n_surrogates=n_surr,
        is_degenerate=False,
        seed_entropy=int(seed_entropy),
        params=params,
        diagnostics=diagnostics,
    )
