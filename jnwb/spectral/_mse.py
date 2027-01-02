"""Multiscale Sample Entropy (MSE) and Refined Composite MSE (RCMSE).

Implements signal-agnostic coarse-grained Sample Entropy (Richman & Moorman,
2000; Costa, Goldberger & Peng, 2002) and Refined Composite Multiscale Entropy
(Wu et al., 2014) using exact Chebyshev ``cKDTree`` neighbor counting on
shared ``N_t = L - m`` template index sets (guaranteeing ``0 <= A <= B``),
with explicit tolerance scaling (``"fixed"`` vs ``"per_scale"``) and optional
Fourier phase-randomized surrogates (Theiler et al., 1992) testing temporal
structure beyond the empirical power spectrum.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy.spatial import cKDTree

from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._spread import is_constant
from .._units import _OMITTED, _check_signal_class
from ..permutation import (
    _TIE_RTOL,
    _count_at_least_as_extreme,
    _p_from_count,
)
from ..statistics import fdr_correct
from ._bursts import _to_finite_float
from ._gp import _contains_bool_element
from ._itpc import _is_exact_int, _validate_strict_bool

_R_MODES = ("fixed", "per_scale")
_FLAT_SCALE_REL_TOL = 1e-12


@dataclass
class MultiscaleEntropyResult(DictAccessMixin):
    """Structured result of :func:`multiscale_entropy`.

    Attributes:
        scales: Strictly increasing positive integer coarse-graining factors,
            shape ``(n_scales,)``.
        entropy: Sample entropy (nats) at each scale, shape ``(n_scales,)``.
            ``NaN`` when the coarse-grained series has fewer than ``m + 2``
            samples or zero ``m``- or ``(m + 1)``-template matches.
        match_counts_m: Total unordered ``m``-template matches ``B`` pooled
            across active trials (and composite offsets when
            ``composite=True``), shape ``(n_scales,)``.
        match_counts_m1: Total unordered ``(m + 1)``-template matches ``A``
            (guaranteed ``0 <= A <= B``), shape ``(n_scales,)``.
        n_valid_templates: Total evaluated template vectors ``N_t = L - m``
            pooled across active trials and offsets, shape ``(n_scales,)``.
        complexity_index: Trapezoidal integral of ``entropy`` over finite
            ``scales`` when at least 2 scales are finite, else ``NaN``.
        mse_slope: Ordinary least-squares slope of ``entropy`` versus
            ``scales`` over finite scales when at least 2 scales are finite,
            else ``NaN``.
        surrogate_mean: Mean surrogate entropy per scale when
            ``n_surrogates > 0``, else ``None``.
        surrogate_std: Sample standard deviation (``ddof=1``) of surrogate
            entropy per scale when ``n_surrogates > 0`` (``NaN`` if fewer than
            2 finite surrogates), else ``None``.
        z_scores: Standardized departure ``(entropy - surrogate_mean) /
            surrogate_std`` when ``n_surrogates > 0`` (``NaN`` if
            ``surrogate_std == 0`` or non-finite), else ``None``.
        p_values: Two-sided Phipson-Smyth Monte Carlo p-values per scale when
            ``n_surrogates > 0``, else ``None``.
        q_values: Benjamini-Hochberg FDR-adjusted p-values across finite
            ``p_values`` when ``n_surrogates > 0``, else ``None``.
        p_complexity: Two-sided Phipson-Smyth p-value for ``complexity_index``
            when ``n_surrogates > 0``, else ``None``.
        n_trials: Total number of input trials (``1`` for 1-D input).
        n_active_trials: Number of non-flat trials contributing to entropy.
        n_samples: Number of samples per trial.
        m: Embedding template length.
        r: Tolerance fraction of the reference standard deviation.
        r_mode: Tolerance convention (``"fixed"`` or ``"per_scale"``).
        composite: ``True`` for RCMSE across all ``tau`` offsets, ``False`` for
            standard offset-0 MSE.
        n_surrogates: Number of Fourier phase-randomized surrogates drawn.
        is_degenerate: ``True`` when no non-flat trials exist or all scales
            yield ``NaN`` entropy.
        seed_entropy: Integer entropy reproducing surrogates via ``rng=``.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: Flat-trial indices, skipped-scale counts, and surrogate
            validity diagnostics.
    """

    scales: np.ndarray
    entropy: np.ndarray
    match_counts_m: np.ndarray
    match_counts_m1: np.ndarray
    n_valid_templates: np.ndarray
    complexity_index: float
    mse_slope: float
    surrogate_mean: np.ndarray | None
    surrogate_std: np.ndarray | None
    z_scores: np.ndarray | None
    p_values: np.ndarray | None
    q_values: np.ndarray | None
    p_complexity: float | None
    n_trials: int
    n_active_trials: int
    n_samples: int
    m: int
    r: float
    r_mode: str
    composite: bool
    n_surrogates: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize result fields into JSON-safe Python types."""

        def _opt_list(arr: np.ndarray | None) -> list[float] | None:
            return None if arr is None else arr.tolist()

        return {
            "scales": self.scales.tolist(),
            "entropy": self.entropy.tolist(),
            "match_counts_m": self.match_counts_m.tolist(),
            "match_counts_m1": self.match_counts_m1.tolist(),
            "n_valid_templates": self.n_valid_templates.tolist(),
            "complexity_index": self.complexity_index,
            "mse_slope": self.mse_slope,
            "surrogate_mean": _opt_list(self.surrogate_mean),
            "surrogate_std": _opt_list(self.surrogate_std),
            "z_scores": _opt_list(self.z_scores),
            "p_values": _opt_list(self.p_values),
            "q_values": _opt_list(self.q_values),
            "p_complexity": self.p_complexity,
            "n_trials": self.n_trials,
            "n_active_trials": self.n_active_trials,
            "n_samples": self.n_samples,
            "m": self.m,
            "r": self.r,
            "r_mode": self.r_mode,
            "composite": self.composite,
            "n_surrogates": self.n_surrogates,
            "is_degenerate": self.is_degenerate,
            "seed_entropy": self.seed_entropy,
            "params": deepcopy(self.params),
            "diagnostics": deepcopy(self.diagnostics),
        }


def _validate_data_1d_2d(data: Any, func_name: str) -> np.ndarray:
    if isinstance(data, np.ma.MaskedArray):
        raise ValueError(f"{func_name}: data must not be a masked array.")
    if hasattr(data, "to_numpy") and hasattr(data, "columns"):
        raise ValueError(f"{func_name}: data must be a 1-D or 2-D numeric array, not a DataFrame.")
    if _contains_bool_element(data):
        raise ValueError(f"{func_name}: data must be real numeric, not boolean.")
    try:
        arr = np.asarray(data)
    except Exception as exc:  # pragma: no cover - defensive
        raise TypeError(f"{func_name}: data could not be converted to a numeric array.") from exc
    if arr.dtype.kind == "b":
        raise ValueError(f"{func_name}: data must be real numeric, not boolean.")
    if arr.dtype.kind == "c":
        raise ValueError(f"{func_name}: data must be real numeric, not complex.")
    if arr.dtype.kind not in ("i", "u", "f"):
        raise TypeError(f"{func_name}: data must be real numeric; got dtype {arr.dtype}.")
    arr = np.asarray(arr, dtype=np.float64)
    if arr.ndim not in (1, 2):
        raise ValueError(f"{func_name}: data must be 1-D or 2-D; got {arr.ndim}-D.")
    if arr.size == 0 or arr.shape[-1] == 0:
        raise ValueError(f"{func_name}: data must be non-empty.")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{func_name}: data contains non-finite values (NaN or Inf).")
    return arr


def _validate_scales(scales: Any, func_name: str) -> np.ndarray:
    if isinstance(scales, (bool, np.bool_)):
        raise ValueError(f"{func_name}: scales must be an int or sequence of ints, not bool.")
    if _is_exact_int(scales):
        max_s = int(scales)
        if max_s < 1:
            raise ValueError(f"{func_name}: integer scales must be >= 1; got {max_s}.")
        return np.arange(1, max_s + 1, dtype=np.int64)
    if isinstance(scales, (str, bytes)) or not isinstance(scales, (Sequence, np.ndarray)):
        raise TypeError(
            f"{func_name}: scales must be a positive int or 1-D sequence of positive ints; "
            f"got {type(scales).__name__}."
        )
    if isinstance(scales, np.ndarray) and scales.ndim != 1:
        raise ValueError(f"{func_name}: scales array must be 1-D; got {scales.ndim}-D.")
    if len(scales) == 0:
        raise ValueError(f"{func_name}: scales must be non-empty.")
    parsed: list[int] = []
    int64_max = int(np.iinfo(np.int64).max)
    for item in scales:
        if isinstance(item, (bool, np.bool_)):
            raise ValueError(f"{func_name}: scales must not contain booleans.")
        if not _is_exact_int(item):
            raise TypeError(
                f"{func_name}: scales entries must be integers; got {type(item).__name__}."
            )
        val = int(item)
        if val < 1:
            raise ValueError(f"{func_name}: every scale must be >= 1; got {val}.")
        if val > int64_max:
            raise ValueError(
                f"{func_name}: every scale must be <= {int64_max}; got {val}."
            )
        parsed.append(val)
    if len(set(parsed)) != len(parsed):
        raise ValueError(f"{func_name}: scales must not contain duplicate values.")
    return np.asarray(sorted(parsed), dtype=np.int64)


def _normalize_active_trials(
    arr_2d: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, list[int]]:
    """Center and scale non-flat trials safely across full float64 range."""
    n_trials = int(arr_2d.shape[0])
    active_rows: list[np.ndarray] = []
    active_sigmas: list[float] = []
    flat_indices: list[int] = []
    for i in range(n_trials):
        row = arr_2d[i]
        if bool(is_constant(row)):
            flat_indices.append(i)
            continue
        x_min = float(np.min(row))
        x_max = float(np.max(row))
        span = x_max - x_min
        if span > 0.0 and math.isfinite(span):
            # Subtract first so Sterbenz's lemma preserves near-ULP spacing on offset data.
            z = (row - x_min) / span
        else:
            half_span = 0.5 * x_max - 0.5 * x_min
            if half_span <= 0.0 or not math.isfinite(half_span):
                flat_indices.append(i)
                continue
            mid = 0.5 * x_max + 0.5 * x_min
            z = (row / half_span) - (mid / half_span)
        z = z - float(np.mean(z))
        sigma = float(np.std(z, ddof=0))
        if sigma <= 0.0 or not math.isfinite(sigma):
            flat_indices.append(i)
            continue
        active_rows.append(z)
        active_sigmas.append(sigma)
    if not active_rows:
        return (
            np.empty((0, arr_2d.shape[1]), dtype=np.float64),
            np.empty(0, dtype=np.float64),
            flat_indices,
        )
    return (
        np.vstack(active_rows),
        np.asarray(active_sigmas, dtype=np.float64),
        flat_indices,
    )


def _count_template_matches(y: np.ndarray, m: int, tol: float) -> tuple[int, int, int]:
    """Return unordered match counts ``(A, B, N_t)`` on identical ``N_t = L - m`` indices."""
    n_t = int(y.shape[0]) - m
    y_m1 = np.ascontiguousarray(sliding_window_view(y, m + 1))
    y_m = y_m1[:, :m]
    tree_m = cKDTree(y_m)
    tree_m1 = cKDTree(y_m1)
    b_cnt = (int(tree_m.count_neighbors(tree_m, r=tol, p=np.inf)) - n_t) // 2
    a_cnt = (int(tree_m1.count_neighbors(tree_m1, r=tol, p=np.inf)) - n_t) // 2
    return a_cnt, b_cnt, n_t


def _eval_mse_trials(
    z_active: np.ndarray,
    sigmas: np.ndarray,
    scales: np.ndarray,
    m: int,
    r: float,
    r_mode: str,
    composite: bool,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    """Evaluate pooled MSE/RCMSE across active normalized trials."""
    n_active, n_samples = z_active.shape
    n_scales = int(scales.shape[0])
    entropy = np.full(n_scales, np.nan, dtype=np.float64)
    counts_m = np.zeros(n_scales, dtype=np.int64)
    counts_m1 = np.zeros(n_scales, dtype=np.int64)
    templates = np.zeros(n_scales, dtype=np.int64)
    skipped_scales = 0

    for s_idx, tau_val in enumerate(scales):
        tau = int(tau_val)
        max_offsets = tau if composite else 1
        total_a = 0
        total_b = 0
        total_nt = 0
        any_valid_offset = False
        for k in range(max_offsets):
            length_k = (n_samples - k) // tau
            if length_k < m + 2:
                continue
            any_valid_offset = True
            end_k = k + length_k * tau
            cg_all = z_active[:, k:end_k].reshape(n_active, length_k, tau).mean(axis=2)
            for t_idx in range(n_active):
                y = cg_all[t_idx]
                if r_mode == "fixed":
                    tol = r * float(sigmas[t_idx])
                    a_cnt, b_cnt, n_t = _count_template_matches(y, m, tol)
                else:
                    sigma_tau = float(np.std(y, ddof=0))
                    if sigma_tau <= _FLAT_SCALE_REL_TOL * float(sigmas[t_idx]):
                        n_t = length_k - m
                        all_pairs = (n_t * (n_t - 1)) // 2
                        a_cnt = all_pairs
                        b_cnt = all_pairs
                    else:
                        tol = r * sigma_tau
                        a_cnt, b_cnt, n_t = _count_template_matches(y, m, tol)
                total_a += a_cnt
                total_b += b_cnt
                total_nt += n_t
        if not any_valid_offset:
            skipped_scales += 1
        counts_m[s_idx] = total_b
        counts_m1[s_idx] = total_a
        templates[s_idx] = total_nt
        if total_a > 0 and total_b > 0:
            entropy[s_idx] = 0.0 if total_a == total_b else -math.log(total_a / total_b)
    return entropy, counts_m, counts_m1, templates, skipped_scales


def _summarize_curve(entropy: np.ndarray, scales: np.ndarray) -> tuple[float, float]:
    """Return ``(complexity_index, mse_slope)`` over finite scales."""
    valid = np.isfinite(entropy)
    if int(np.sum(valid)) < 2:
        return math.nan, math.nan
    xs = scales[valid].astype(np.float64)
    ys = entropy[valid]
    ci = float(np.trapezoid(ys, xs))
    xc = xs - float(np.mean(xs))
    yc = ys - float(np.mean(ys))
    denom = float(np.dot(xc, xc))
    slope = float(np.dot(xc, yc) / denom) if denom > 0.0 else math.nan
    return ci, slope


def _two_sided_ps_pvalue(obs: float, surr: np.ndarray) -> float:
    """Two-sided Phipson-Smyth Monte Carlo p-value over finite surrogate draws."""
    valid = surr[np.isfinite(surr)]
    n_valid = int(valid.shape[0])
    if not math.isfinite(obs) or n_valid == 0:
        return math.nan
    count = _count_at_least_as_extreme(valid, obs, "two-sided", atol=_TIE_RTOL)
    return _p_from_count(count, n_valid, "two-sided")


def _run_ft_surrogates(
    z_active: np.ndarray,
    scales: np.ndarray,
    obs_entropy: np.ndarray,
    obs_complexity: float,
    *,
    m: int,
    r: float,
    r_mode: str,
    composite: bool,
    n_surrogates: int,
    gen: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, float, int]:
    """Evaluate Algorithm 1 FT phase-randomized surrogates (Theiler et al., 1992)."""
    n_active, n_samples = z_active.shape
    n_scales = int(scales.shape[0])
    spec = np.fft.rfft(z_active, axis=-1)
    n_bins = int(spec.shape[1])
    end_interior = n_bins - 1 if (n_samples % 2 == 0) else n_bins
    n_interior = max(0, end_interior - 1)

    surr_entropy = np.full((n_surrogates, n_scales), np.nan, dtype=np.float64)
    surr_complexity = np.full(n_surrogates, np.nan, dtype=np.float64)

    obs_valid = np.isfinite(obs_entropy)
    n_obs_valid = int(np.sum(obs_valid))
    obs_scales_f = scales[obs_valid].astype(np.float64)

    for b in range(n_surrogates):
        spec_b = spec.copy()
        if n_interior > 0:
            phases = gen.uniform(0.0, 2.0 * math.pi, size=(n_active, n_interior))
            spec_b[:, 1:end_interior] *= np.exp(1j * phases)
        z_surr = np.fft.irfft(spec_b, n=n_samples, axis=-1)
        z_surr = z_surr - np.mean(z_surr, axis=-1, keepdims=True)
        sig_surr = np.std(z_surr, axis=-1, ddof=0)
        # Keep strictly non-degenerate draws; Parseval preserves std up to rounding.
        sig_surr = np.where(sig_surr > 0.0, sig_surr, 1.0)
        ent_b, _, _, _, _ = _eval_mse_trials(
            z_surr, sig_surr, scales, m, r, r_mode, composite
        )
        surr_entropy[b] = ent_b
        # Integrate only when surrogate matches the exact observed finite-scale domain.
        if n_obs_valid >= 2 and np.all(np.isfinite(ent_b[obs_valid])):
            surr_complexity[b] = float(np.trapezoid(ent_b[obs_valid], obs_scales_f))

    surr_mean = np.full(n_scales, np.nan, dtype=np.float64)
    surr_std = np.full(n_scales, np.nan, dtype=np.float64)
    z_scores = np.full(n_scales, np.nan, dtype=np.float64)
    p_values = np.full(n_scales, np.nan, dtype=np.float64)

    for s_idx in range(n_scales):
        col = surr_entropy[:, s_idx]
        fin = col[np.isfinite(col)]
        if fin.size >= 1:
            mean_val = float(np.mean(fin))
            surr_mean[s_idx] = mean_val
            if fin.size >= 2:
                std_val = float(np.std(fin, ddof=1))
                surr_std[s_idx] = std_val
                if std_val > 0.0 and math.isfinite(obs_entropy[s_idx]):
                    z_scores[s_idx] = (float(obs_entropy[s_idx]) - mean_val) / std_val
        p_values[s_idx] = _two_sided_ps_pvalue(float(obs_entropy[s_idx]), col)

    q_values = np.full(n_scales, np.nan, dtype=np.float64)
    valid_p = np.isfinite(p_values)
    if np.any(valid_p):
        q_values[valid_p] = fdr_correct(p_values[valid_p], method="bh")

    p_complexity = _two_sided_ps_pvalue(obs_complexity, surr_complexity)
    valid_surr_ci = int(np.sum(np.isfinite(surr_complexity)))
    return surr_mean, surr_std, z_scores, p_values, q_values, p_complexity, valid_surr_ci


def multiscale_entropy(
    data: Any,
    *,
    scales: int | Sequence[int] = 10,
    m: int = 2,
    r: float = 0.2,
    r_mode: str = "fixed",
    composite: bool = True,
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> MultiscaleEntropyResult:
    """Compute Multiscale Sample Entropy (MSE) or Refined Composite MSE (RCMSE).

    Evaluates coarse-grained Sample Entropy (Richman & Moorman, 2000) across
    temporal scales ``tau`` following Costa, Goldberger & Peng (2002). When
    ``composite=True``, pools match counts across all ``tau`` coarse-graining
    offsets (Refined Composite MSE; Wu et al., 2014) to reduce variance and
    undefined-scale probability on finite time series. Uses exact Chebyshev
    ``cKDTree`` neighbor counting with distance threshold ``<= tol`` on
    identical ``N_t = L - m`` template sets so ``0 <= A <= B``.

    Setting ``n_surrogates > 0`` draws Algorithm 1 Fourier phase-randomized
    surrogates per trial (Theiler et al., 1992) preserving each trial's
    empirical amplitude spectrum to test temporal complexity beyond a
    stationary linear Gaussian null, with two-sided Phipson-Smyth Monte Carlo
    p-values (Phipson & Smyth, 2010) and Benjamini-Hochberg FDR adjustment
    across scales (Benjamini & Hochberg, 1995; assumes independence or PRDS
    across correlated scales). ``p_complexity`` includes only surrogates that
    are finite on the exact same scale mask as the observed curve. For 2-D
    inputs, trials are normalized independently and template counts are pooled
    across trials (no cross-trial pairs). Under ``r_mode="per_scale"``, a
    coarse-grained series with SD ``<= 1e-12 * sigma_1`` is treated as
    constant (yielding ``0.0``). Note that plain FT surrogates Gaussianize
    marginals, use no edge taper, and randomize trials independently, so
    non-Gaussian stationary noise, slow drift, or shared stimulus-locked ERPs
    can also reject.

    References:
        Costa, M., Goldberger, A. L., & Peng, C.-K. (2002).
        doi:10.1103/PhysRevLett.89.068102
        Richman, J. S., & Moorman, J. R. (2000).
        doi:10.1152/ajpheart.2000.278.6.H2039
        Wu, S.-D., Wu, C.-W., Lin, S.-G., Lee, K.-Y., & Peng, C.-K. (2014).
        doi:10.1016/j.physleta.2014.03.034
        Theiler, J., Eubank, S., Longtin, A., Galdrikian, B., & Farmer, J. D. (1992).
        doi:10.1016/0167-2789(92)90102-S
        Phipson, B., & Smyth, G. K. (2010).
        doi:10.2202/1544-6115.1585
        Benjamini, Y., & Hochberg, Y. (1995).
        doi:10.1111/j.2517-6161.1995.tb02031.x

    Args:
        data: Real numeric 1-D ``(n_samples,)`` or 2-D
            ``(n_trials, n_samples)`` time series.
        scales: Positive integer ``max_scale`` (producing ``1..max_scale``) or
            non-empty 1-D sequence of unique positive integers.
        m: Embedding template length (integer ``>= 1``).
        r: Positive tolerance fraction multiplying either the scale-1 SD
            (``r_mode="fixed"``) or each coarse-grained series SD
            (``r_mode="per_scale"``).
        r_mode: ``"fixed"`` (Costa et al., 2002; captures variance loss across
            scales) or ``"per_scale"`` (re-standardizes at every scale so
            changes reflect correlation structure rather than coarse-grained
            variance shrinkage).
        composite: If ``True``, pool match counts across all ``tau`` offsets
            (RCMSE); if ``False``, evaluate offset ``0`` only (standard MSE).
        n_surrogates: Number of FT phase-randomized surrogates (keyword-only,
            required; ``0`` skips surrogate testing).
        rng: Random seed, ``np.random.Generator``, or ``None``.
        signal_class: Optional modality tag (see ``SIGNAL_CLASSES``).

    Returns:
        :class:`MultiscaleEntropyResult`.

    Raises:
        TypeError: If ``data`` or ``scales`` has a non-numeric or unsupported
            type, ``n_surrogates`` is omitted, or ``rng`` is invalid.
        ValueError: If ``data`` is boolean, complex, masked, empty, non-finite,
            wrongly shaped, or shorter than ``m + 2``; if ``scales``, ``m``,
            ``r``, ``r_mode``, ``composite``, ``n_surrogates``, or
            ``signal_class`` is invalid; or if an integer ``rng`` is negative.
    """
    func_name = "multiscale_entropy"
    _check_signal_class(func_name, signal_class, 1)
    gen, seed_entropy = recorded_rng(rng, func_name)

    arr = _validate_data_1d_2d(data, func_name)
    if not _is_exact_int(m) or int(m) < 1:
        raise ValueError(f"{func_name}: m must be an integer >= 1; got {m!r}.")
    m_int = int(m)

    r_f = _to_finite_float(r, "r", func_name)
    if r_f <= 0.0:
        raise ValueError(f"{func_name}: r must be > 0; got {r_f}.")

    if not isinstance(r_mode, str) or r_mode not in _R_MODES:
        raise ValueError(f"{func_name}: r_mode must be one of {_R_MODES}; got {r_mode!r}.")

    composite_b = _validate_strict_bool(composite, "composite", func_name)

    if not _is_exact_int(n_surrogates) or int(n_surrogates) < 0:
        raise ValueError(
            f"{func_name}: n_surrogates must be an integer >= 0; got {n_surrogates!r}."
        )
    n_surr = int(n_surrogates)

    scale_arr = _validate_scales(scales, func_name)

    arr_2d = arr[None, :] if arr.ndim == 1 else arr
    n_trials, n_samples = int(arr_2d.shape[0]), int(arr_2d.shape[1])
    if n_samples < m_int + 2:
        raise ValueError(
            f"{func_name}: n_samples ({n_samples}) must be >= m + 2 ({m_int + 2})."
        )

    z_active, active_sigmas, flat_indices = _normalize_active_trials(arr_2d)
    n_active = int(z_active.shape[0])
    n_scales = int(scale_arr.shape[0])

    recorded_class = None if signal_class is _OMITTED else signal_class
    params: dict[str, Any] = {
        "scales": scale_arr.tolist(),
        "m": m_int,
        "r": r_f,
        "r_mode": r_mode,
        "composite": composite_b,
        "n_surrogates": n_surr,
        "signal_class": recorded_class,
        "surrogate_seed_entropy": int(seed_entropy),
        "tolerance_comparison": "chebyshev_le",
    }

    if n_active == 0:
        nan_vec = np.full(n_scales, np.nan, dtype=np.float64)
        zero_vec = np.zeros(n_scales, dtype=np.int64)
        return MultiscaleEntropyResult(
            scales=scale_arr,
            entropy=nan_vec.copy(),
            match_counts_m=zero_vec.copy(),
            match_counts_m1=zero_vec.copy(),
            n_valid_templates=zero_vec.copy(),
            complexity_index=math.nan,
            mse_slope=math.nan,
            surrogate_mean=nan_vec.copy() if n_surr > 0 else None,
            surrogate_std=nan_vec.copy() if n_surr > 0 else None,
            z_scores=nan_vec.copy() if n_surr > 0 else None,
            p_values=nan_vec.copy() if n_surr > 0 else None,
            q_values=nan_vec.copy() if n_surr > 0 else None,
            p_complexity=math.nan if n_surr > 0 else None,
            n_trials=n_trials,
            n_active_trials=0,
            n_samples=n_samples,
            m=m_int,
            r=r_f,
            r_mode=r_mode,
            composite=composite_b,
            n_surrogates=n_surr,
            is_degenerate=True,
            seed_entropy=seed_entropy,
            params=params,
            diagnostics={
                "flat_trial_indices": flat_indices,
                "n_flat_trials": len(flat_indices),
                "n_skipped_scales": n_scales,
                "n_undefined_scales": n_scales,
                "n_valid_surrogate_complexities": 0,
                "reason": "all_trials_flat",
            },
        )

    entropy, counts_m, counts_m1, templates, skipped_scales = _eval_mse_trials(
        z_active, active_sigmas, scale_arr, m_int, r_f, r_mode, composite_b
    )
    complexity_index, mse_slope = _summarize_curve(entropy, scale_arr)

    surr_mean = surr_std = z_scores = p_values = q_values = None
    p_complexity = None
    valid_surr_ci = 0
    if n_surr > 0:
        (
            surr_mean,
            surr_std,
            z_scores,
            p_values,
            q_values,
            p_complexity,
            valid_surr_ci,
        ) = _run_ft_surrogates(
            z_active,
            scale_arr,
            entropy,
            complexity_index,
            m=m_int,
            r=r_f,
            r_mode=r_mode,
            composite=composite_b,
            n_surrogates=n_surr,
            gen=gen,
        )

    is_degenerate = bool(not np.any(np.isfinite(entropy)))
    diagnostics: dict[str, Any] = {
        "flat_trial_indices": flat_indices,
        "n_flat_trials": len(flat_indices),
        "n_skipped_scales": skipped_scales,
        "n_undefined_scales": int(np.sum(~np.isfinite(entropy))),
        "n_valid_surrogate_complexities": valid_surr_ci,
        "reason": "no_finite_entropy_scales" if is_degenerate else "ok",
    }

    return MultiscaleEntropyResult(
        scales=scale_arr,
        entropy=entropy,
        match_counts_m=counts_m,
        match_counts_m1=counts_m1,
        n_valid_templates=templates,
        complexity_index=complexity_index,
        mse_slope=mse_slope,
        surrogate_mean=surr_mean,
        surrogate_std=surr_std,
        z_scores=z_scores,
        p_values=p_values,
        q_values=q_values,
        p_complexity=p_complexity,
        n_trials=n_trials,
        n_active_trials=n_active,
        n_samples=n_samples,
        m=m_int,
        r=r_f,
        r_mode=r_mode,
        composite=composite_b,
        n_surrogates=n_surr,
        is_degenerate=is_degenerate,
        seed_entropy=seed_entropy,
        params=params,
        diagnostics=diagnostics,
    )
