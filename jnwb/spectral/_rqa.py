"""Recurrence Quantification Analysis (RQA) for nonlinear neural dynamics.

Implements delay-embedded recurrence plots (Eckmann, Kamphorst & Ruelle, 1987)
and diagonal/vertical line recurrence quantification measures (Webber & Zbilut,
1994; Marwan et al., 2007) on 1-D or 2-D continuous time series, with
overflow/underflow/Sterbenz-safe scaling, explicit Theiler exclusion corridor,
fixed-threshold or target recurrence-rate thresholding, and optional
``"time_shuffle"`` or Fourier ``"phase_randomization"`` surrogates (Theiler et
al., 1992).
"""

from __future__ import annotations

import math
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.spatial.distance import cdist

from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._spread import is_constant
from .._units import _OMITTED, _check_signal_class
from ._bursts import _to_finite_float
from ._itpc import _is_exact_int
from ._mse import _two_sided_ps_pvalue, _validate_data_1d_2d

_METRICS = ("euclidean", "chebyshev")
_NULL_METHODS = ("time_shuffle", "phase_randomization")
_DEFAULT_TARGET_RR = 0.05


@dataclass
class RecurrenceQuantificationResult(DictAccessMixin):
    """Structured result of :func:`recurrence_quantification`.

    Attributes:
        recurrence_rate: Mean fraction of off-Theiler pairs that recur across
            active trials (``NaN`` when degenerate).
        determinism: Mean fraction of recurrence points forming diagonal lines
            of length ``>= min_line`` across active trials (``NaN`` when no
            active trial has recurrence points).
        laminarity: Mean fraction of recurrence points forming vertical lines
            of length ``>= min_line`` across active trials (``NaN`` when no
            active trial has recurrence points).
        trapping_time: Mean vertical line length (samples) for lines of length
            ``>= min_line`` across active trials (``NaN`` when none exist).
        mean_diagonal_length: Mean diagonal line length (samples) for lines of
            length ``>= min_line`` across active trials (``NaN`` when none).
        max_diagonal_length: Mean maximum diagonal line length (samples) across
            active trials (``0.0`` when no lines reach ``min_line``).
        diagonal_entropy: Mean Shannon entropy (nats) of the diagonal line
            length distribution (``>= min_line``) across active trials
            (``NaN`` when no lines reach ``min_line``).
        max_vertical_length: Mean maximum vertical line length (samples) across
            active trials (``0.0`` when no lines reach ``min_line``).
        per_trial_recurrence_rate: Per-trial recurrence rates, shape
            ``(n_trials,)``.
        per_trial_determinism: Per-trial determinism, shape ``(n_trials,)``.
        per_trial_laminarity: Per-trial laminarity, shape ``(n_trials,)``.
        threshold_used: Per-trial effective distance threshold in input units,
            shape ``(n_trials,)`` (``NaN`` for flat trials; ``inf`` if
            magnitude overflows float64).
        surrogate_determinism_mean: Mean surrogate determinism when
            ``n_surrogates > 0``, else ``None``.
        surrogate_determinism_std: Sample SD (``ddof=1``) of surrogate
            determinism when ``n_surrogates > 0``, else ``None``.
        z_determinism: Standardized departure for determinism when
            ``n_surrogates > 0``, else ``None``.
        p_determinism: Two-sided Phipson-Smyth p-value for determinism when
            ``n_surrogates > 0``, else ``None``.
        surrogate_laminarity_mean: Mean surrogate laminarity when
            ``n_surrogates > 0``, else ``None``.
        surrogate_laminarity_std: Sample SD (``ddof=1``) of surrogate
            laminarity when ``n_surrogates > 0``, else ``None``.
        z_laminarity: Standardized departure for laminarity when
            ``n_surrogates > 0``, else ``None``.
        p_laminarity: Two-sided Phipson-Smyth p-value for laminarity when
            ``n_surrogates > 0``, else ``None``.
        embed_dim: Delay-embedding dimension ``m``.
        delay: Delay-embedding lag ``tau`` in samples.
        n_states: Number of embedded state vectors per trial.
        metric: Distance metric (``"euclidean"`` or ``"chebyshev"``).
        min_line: Minimum diagonal/vertical line length in samples.
        theiler_radius: Minimum index separation ``|i - j| >= theiler_radius``.
        n_trials: Total input trials (``1`` for 1-D input).
        n_active_trials: Number of non-flat trials evaluated.
        n_samples: Number of samples per trial.
        null_method: Surrogate scheme (``"time_shuffle"`` or
            ``"phase_randomization"``).
        n_surrogates: Number of surrogate draws executed.
        is_degenerate: ``True`` when no non-flat trials exist.
        seed_entropy: Integer entropy reproducing surrogate draws via ``rng=``.
        params: Resolved call parameters including ``surrogate_seed_entropy``
            and ``surrogate_scheme``.
        diagnostics: Flat trial indices, valid surrogate count, zero-recurrence
            trial count, threshold overflow flag, and degeneracy reason.
    """

    recurrence_rate: float
    determinism: float
    laminarity: float
    trapping_time: float
    mean_diagonal_length: float
    max_diagonal_length: float
    diagonal_entropy: float
    max_vertical_length: float
    per_trial_recurrence_rate: np.ndarray
    per_trial_determinism: np.ndarray
    per_trial_laminarity: np.ndarray
    threshold_used: np.ndarray
    surrogate_determinism_mean: float | None
    surrogate_determinism_std: float | None
    z_determinism: float | None
    p_determinism: float | None
    surrogate_laminarity_mean: float | None
    surrogate_laminarity_std: float | None
    z_laminarity: float | None
    p_laminarity: float | None
    embed_dim: int
    delay: int
    n_states: int
    metric: str
    min_line: int
    theiler_radius: int
    n_trials: int
    n_active_trials: int
    n_samples: int
    null_method: str
    n_surrogates: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize result fields into JSON-safe Python types."""

        def _opt_float(val: float | None) -> float | None:
            return None if val is None else float(val)

        return {
            "recurrence_rate": float(self.recurrence_rate),
            "determinism": float(self.determinism),
            "laminarity": float(self.laminarity),
            "trapping_time": float(self.trapping_time),
            "mean_diagonal_length": float(self.mean_diagonal_length),
            "max_diagonal_length": float(self.max_diagonal_length),
            "diagonal_entropy": float(self.diagonal_entropy),
            "max_vertical_length": float(self.max_vertical_length),
            "per_trial_recurrence_rate": self.per_trial_recurrence_rate.tolist(),
            "per_trial_determinism": self.per_trial_determinism.tolist(),
            "per_trial_laminarity": self.per_trial_laminarity.tolist(),
            "threshold_used": self.threshold_used.tolist(),
            "surrogate_determinism_mean": _opt_float(self.surrogate_determinism_mean),
            "surrogate_determinism_std": _opt_float(self.surrogate_determinism_std),
            "z_determinism": _opt_float(self.z_determinism),
            "p_determinism": _opt_float(self.p_determinism),
            "surrogate_laminarity_mean": _opt_float(self.surrogate_laminarity_mean),
            "surrogate_laminarity_std": _opt_float(self.surrogate_laminarity_std),
            "z_laminarity": _opt_float(self.z_laminarity),
            "p_laminarity": _opt_float(self.p_laminarity),
            "embed_dim": int(self.embed_dim),
            "delay": int(self.delay),
            "n_states": int(self.n_states),
            "metric": self.metric,
            "min_line": int(self.min_line),
            "theiler_radius": int(self.theiler_radius),
            "n_trials": int(self.n_trials),
            "n_active_trials": int(self.n_active_trials),
            "n_samples": int(self.n_samples),
            "null_method": self.null_method,
            "n_surrogates": int(self.n_surrogates),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": deepcopy(self.params),
            "diagnostics": deepcopy(self.diagnostics),
        }


def _safe_scale_params(row: np.ndarray) -> tuple[np.ndarray, float, float] | None:
    """Return ``(scaled_row, offset, scale)`` with Sterbenz/overflow safety.

    Maps non-flat ``row`` into ``[0, 1]`` (or ``[-1, 1]`` on overflow fallback)
    such that ``row == offset + scale * scaled_row`` up to float64 rounding.
    """
    if bool(is_constant(row)):
        return None
    x_min = float(np.min(row))
    x_max = float(np.max(row))
    span = x_max - x_min
    if span > 0.0 and math.isfinite(span):
        return (row - x_min) / span, x_min, span
    half_span = 0.5 * x_max - 0.5 * x_min
    if half_span <= 0.0 or not math.isfinite(half_span):
        return None
    mid = 0.5 * x_max + 0.5 * x_min
    return (row / half_span) - (mid / half_span), mid, half_span


def _delay_embed(x: np.ndarray, embed_dim: int, delay: int) -> np.ndarray:
    """Build delay-embedded matrix of shape ``(n_states, embed_dim)``."""
    n_states = int(x.shape[0]) - (embed_dim - 1) * delay
    cols = [x[d * delay : d * delay + n_states] for d in range(embed_dim)]
    return np.column_stack(cols)


def _run_lengths(vec: np.ndarray, min_line: int) -> np.ndarray:
    """Return lengths of contiguous True runs with length ``>= min_line``."""
    if vec.size < min_line or not np.any(vec):
        return np.empty(0, dtype=np.int64)
    padded = np.empty(vec.size + 2, dtype=np.int8)
    padded[0] = 0
    padded[1:-1] = vec.view(np.int8)
    padded[-1] = 0
    diffs = np.diff(padded)
    starts = np.flatnonzero(diffs == 1)
    ends = np.flatnonzero(diffs == -1)
    lengths = ends - starts
    return lengths[lengths >= min_line]


def _rqa_from_matrix(
    rec_mat: np.ndarray,
    off_theiler: np.ndarray,
    *,
    min_line: int,
    theiler_radius: int,
) -> tuple[float, float, float, float, float, float, float, float]:
    """Compute RQA measures directly from a symmetric boolean recurrence matrix."""
    n_states = int(rec_mat.shape[0])
    n_pairs = int(np.sum(off_theiler))
    n_rec = int(np.sum(rec_mat))
    rr = float(n_rec) / float(n_pairs) if n_pairs > 0 else math.nan

    if n_rec == 0:
        return rr, math.nan, math.nan, math.nan, math.nan, 0.0, math.nan, 0.0

    # Upper diagonals (k >= theiler_radius); symmetric matrix doubles counts.
    diag_chunks: list[np.ndarray] = []
    for k in range(theiler_radius, n_states - min_line + 1):
        diag_k = np.diagonal(rec_mat, offset=k)
        rl = _run_lengths(diag_k, min_line)
        if rl.size > 0:
            diag_chunks.append(rl)
    if diag_chunks:
        diag_lengths = np.concatenate(diag_chunks)
        diag_sum = 2 * int(np.sum(diag_lengths))
        det = float(diag_sum) / float(n_rec)
        mean_diag = float(np.mean(diag_lengths))
        max_diag = float(np.max(diag_lengths))
        _, counts = np.unique(diag_lengths, return_counts=True)
        probs = counts.astype(np.float64) / float(np.sum(counts))
        diag_ent = float(-np.sum(probs * np.log(probs)))
        if diag_ent == -0.0:
            diag_ent = 0.0
    else:
        det = 0.0
        mean_diag = math.nan
        max_diag = 0.0
        diag_ent = math.nan

    # Vertical lines across all columns.
    vert_chunks: list[np.ndarray] = []
    for j in range(n_states):
        rl = _run_lengths(rec_mat[:, j], min_line)
        if rl.size > 0:
            vert_chunks.append(rl)
    if vert_chunks:
        vert_lengths = np.concatenate(vert_chunks)
        vert_sum = int(np.sum(vert_lengths))
        lam = float(vert_sum) / float(n_rec)
        tt = float(np.mean(vert_lengths))
        max_vert = float(np.max(vert_lengths))
    else:
        lam = 0.0
        tt = math.nan
        max_vert = 0.0

    return rr, det, lam, tt, mean_diag, max_diag, diag_ent, max_vert


def _evaluate_trial_rqa(
    x_scaled: np.ndarray,
    off_theiler: np.ndarray,
    upper_off_idx: tuple[np.ndarray, np.ndarray],
    *,
    embed_dim: int,
    delay: int,
    metric: str,
    min_line: int,
    theiler_radius: int,
    eps_scaled: float | None,
    target_rr: float | None,
) -> tuple[float, float, float, float, float, float, float, float, float]:
    """Run RQA on one scaled 1-D trace and return metrics + effective ``eps_scaled``."""
    v = _delay_embed(x_scaled, embed_dim, delay)
    dists = cdist(v, v, metric=metric)
    if eps_scaled is not None:
        eff_eps = eps_scaled
    else:
        assert target_rr is not None
        off_dists = dists[upper_off_idx]
        eff_eps = float(np.quantile(off_dists, target_rr))
    rec_mat = (dists <= eff_eps) & off_theiler
    metrics = _rqa_from_matrix(
        rec_mat, off_theiler, min_line=min_line, theiler_radius=theiler_radius
    )
    return (*metrics, eff_eps)


def _surrogate_summary(obs: float, surr: np.ndarray) -> tuple[float, float, float, float]:
    fin = surr[np.isfinite(surr)]
    n_valid = int(fin.size)
    s_mean = float(np.mean(fin)) if n_valid >= 1 else math.nan
    s_std = float(np.std(fin, ddof=1)) if n_valid >= 2 else math.nan
    if math.isfinite(obs) and math.isfinite(s_std) and s_std > 0.0:
        z_val = (obs - s_mean) / s_std
    else:
        z_val = math.nan
    p_val = _two_sided_ps_pvalue(obs, surr)
    return s_mean, s_std, z_val, p_val


def _run_surrogates(
    active_scaled: list[np.ndarray],
    active_eps: list[float | None],
    obs_det: float,
    obs_lam: float,
    off_theiler: np.ndarray,
    upper_off_idx: tuple[np.ndarray, np.ndarray],
    *,
    embed_dim: int,
    delay: int,
    metric: str,
    min_line: int,
    theiler_radius: int,
    target_rr: float | None,
    null_method: str,
    n_surrogates: int,
    gen: np.random.Generator,
) -> tuple[tuple[float, float, float, float], tuple[float, float, float, float], int]:
    """Run time-shuffle or Fourier phase-randomized RQA surrogates."""
    n_active = len(active_scaled)
    n_samples = int(active_scaled[0].shape[0])
    surr_det = np.full(n_surrogates, np.nan, dtype=np.float64)
    surr_lam = np.full(n_surrogates, np.nan, dtype=np.float64)

    if null_method == "phase_randomization":
        # Center each trial before rfft; centering leaves pairwise distances unchanged.
        specs = [np.fft.rfft(x - float(np.mean(x))) for x in active_scaled]
        n_bins = int(specs[0].shape[0])
        end_interior = n_bins - 1 if (n_samples % 2 == 0) else n_bins
        n_interior = max(0, end_interior - 1)
    else:
        specs = []
        end_interior = 0
        n_interior = 0

    for b in range(n_surrogates):
        det_list: list[float] = []
        lam_list: list[float] = []
        for idx in range(n_active):
            if null_method == "time_shuffle":
                x_b = active_scaled[idx][gen.permutation(n_samples)]
            else:
                spec_b = specs[idx].copy()
                if n_interior > 0:
                    phases = gen.uniform(0.0, 2.0 * math.pi, size=(n_interior,))
                    spec_b[1:end_interior] *= np.exp(1j * phases)
                x_b = np.fft.irfft(spec_b, n=n_samples)
            out_i = _evaluate_trial_rqa(
                x_b,
                off_theiler,
                upper_off_idx,
                embed_dim=embed_dim,
                delay=delay,
                metric=metric,
                min_line=min_line,
                theiler_radius=theiler_radius,
                eps_scaled=active_eps[idx],
                target_rr=target_rr,
            )
            if math.isfinite(out_i[1]):
                det_list.append(out_i[1])
            if math.isfinite(out_i[2]):
                lam_list.append(out_i[2])
        if det_list:
            surr_det[b] = float(np.mean(det_list))
        if lam_list:
            surr_lam[b] = float(np.mean(lam_list))

    n_valid = int(np.sum(np.isfinite(surr_det)))
    det_stats = _surrogate_summary(obs_det, surr_det)
    lam_stats = _surrogate_summary(obs_lam, surr_lam)
    return det_stats, lam_stats, n_valid


def recurrence_quantification(
    data: Any,
    *,
    embed_dim: int = 3,
    delay: int = 1,
    threshold: float | None = None,
    target_rr: float | None = None,
    metric: str = "euclidean",
    min_line: int = 2,
    theiler_radius: int = 1,
    null_method: str,
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> RecurrenceQuantificationResult:
    """Compute delay-embedded Recurrence Quantification Analysis (RQA).

    Constructs recurrence plots from delay-embedded trajectories (Eckmann,
    Kamphorst & Ruelle, 1987) and computes diagonal and vertical line
    quantification measures (Webber & Zbilut, 1994; Marwan et al., 2007) with
    an explicit Theiler exclusion corridor and optional ``"time_shuffle"`` or
    Fourier ``"phase_randomization"`` surrogates (Theiler et al., 1992).

    Args:
        data: Real finite numeric 1-D ``(n_samples,)`` or 2-D
            ``(n_trials, n_samples)`` array.
        embed_dim: Delay-embedding dimension (integer ``>= 1``).
        delay: Delay-embedding lag in samples (integer ``>= 1``).
        threshold: Optional fixed distance threshold in input units (finite
            float ``> 0.0``). Mutually exclusive with ``target_rr``.
        target_rr: Optional quantile target recurrence rate in ``(0.0, 1.0)``
            over off-Theiler pairs (uses non-strict ``<=``, so realized ``RR``
            can exceed ``target_rr`` on discrete/tied signals). Defaults to
            ``0.05`` when both ``threshold`` and ``target_rr`` are ``None``.
        metric: Distance metric: ``"euclidean"`` or ``"chebyshev"``.
        min_line: Minimum diagonal/vertical line length in samples (integer
            ``>= 2``).
        theiler_radius: Minimum index separation ``|i - j| >= theiler_radius``
            (integer ``>= 1``).
        null_method: Required keyword-only surrogate scheme: ``"time_shuffle"``
            or ``"phase_randomization"``. Under fixed ``threshold``, surrogates
            reuse each trial's original distance scaling (never rescaled to the
            surrogate's new range).
        n_surrogates: Required keyword-only non-negative integer number of
            surrogate draws (``0`` skips surrogate testing).
        rng: Random seed, ``np.random.Generator``, or ``None``.
        signal_class: Optional modality tag (see ``SIGNAL_CLASSES``).

    Returns:
        :class:`RecurrenceQuantificationResult` supporting attribute access,
        mapping access, and ``.to_dict()``.

    Raises:
        TypeError: If ``null_method`` or ``n_surrogates`` is omitted, ``data``
            has an unsupported type, or ``rng`` is invalid.
        ValueError: If ``data`` is invalid, non-finite, or too short for
            ``max(4, theiler_radius + min_line)`` embedded states; if both
            ``threshold`` and ``target_rr`` are given; or if any hyperparameter
            or ``signal_class`` is invalid.

    References:
        Eckmann, J.-P., Oliffson Kamphorst, S., & Ruelle, D. (1987).
        Recurrence Plots of Dynamical Systems. Europhysics Letters, 4(9),
        973-977. doi:10.1209/0295-5075/4/9/004

        Webber, C. L., Jr., & Zbilut, J. P. (1994). Dynamical assessment of
        physiological systems and states using recurrence plot strategies.
        Journal of Applied Physiology, 76(2), 965-973.
        doi:10.1152/jappl.1994.76.2.965

        Marwan, N., Carmen Romano, M., Thiel, M., & Kurths, J. (2007).
        Recurrence plots for the analysis of complex systems. Physics Reports,
        438(5-6), 237-329. doi:10.1016/j.physrep.2006.11.001

        Theiler, J., Eubank, S., Longtin, A., Galdrikian, B., & Farmer, J. D.
        (1992). Testing for nonlinearity in time series: the method of
        surrogate data. Physica D: Nonlinear Phenomena, 58(1-4), 77-94.
        doi:10.1016/0167-2789(92)90102-S

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. Statistical Applications in Genetics and Molecular Biology,
        9(1). doi:10.2202/1544-6115.1585
    """
    func_name = "recurrence_quantification"
    _check_signal_class(func_name, signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class

    if not _is_exact_int(embed_dim) or int(embed_dim) < 1:
        raise ValueError(f"{func_name}: embed_dim must be an integer >= 1; got {embed_dim!r}.")
    m = int(embed_dim)
    if not _is_exact_int(delay) or int(delay) < 1:
        raise ValueError(f"{func_name}: delay must be an integer >= 1; got {delay!r}.")
    tau = int(delay)
    if not _is_exact_int(min_line) or int(min_line) < 2:
        raise ValueError(f"{func_name}: min_line must be an integer >= 2; got {min_line!r}.")
    l_min = int(min_line)
    if not _is_exact_int(theiler_radius) or int(theiler_radius) < 1:
        raise ValueError(
            f"{func_name}: theiler_radius must be an integer >= 1; got {theiler_radius!r}."
        )
    w_th = int(theiler_radius)
    if not isinstance(metric, str) or metric not in _METRICS:
        raise ValueError(f"{func_name}: metric must be one of {_METRICS}; got {metric!r}.")
    if not isinstance(null_method, str) or null_method not in _NULL_METHODS:
        raise ValueError(
            f"{func_name}: null_method must be one of {_NULL_METHODS}; got {null_method!r}."
        )
    if not _is_exact_int(n_surrogates) or int(n_surrogates) < 0:
        raise ValueError(
            f"{func_name}: n_surrogates must be an integer >= 0; got {n_surrogates!r}."
        )
    n_surr = int(n_surrogates)

    if threshold is not None and target_rr is not None:
        raise ValueError(f"{func_name}: pass either threshold or target_rr, not both.")
    thr_f: float | None = None
    rr_f: float | None = None
    if threshold is not None:
        thr_f = _to_finite_float(threshold, "threshold", func_name)
        if thr_f <= 0.0:
            raise ValueError(f"{func_name}: threshold must be > 0.0; got {thr_f!r}.")
    else:
        rr_raw = _DEFAULT_TARGET_RR if target_rr is None else target_rr
        rr_f = _to_finite_float(rr_raw, "target_rr", func_name)
        if not (0.0 < rr_f < 1.0):
            raise ValueError(
                f"{func_name}: target_rr must be strictly in (0.0, 1.0); got {rr_f!r}."
            )

    arr = _validate_data_1d_2d(data, func_name)
    arr_2d = arr[None, :] if arr.ndim == 1 else arr
    n_trials, n_samples = (int(d) for d in arr_2d.shape)
    n_states = n_samples - (m - 1) * tau
    min_states = max(4, w_th + l_min)
    if n_states < min_states:
        raise ValueError(
            f"{func_name}: n_states={n_states} is below minimum {min_states} "
            f"for embed_dim={m}, delay={tau}, theiler_radius={w_th}, min_line={l_min}."
        )

    gen, seed_entropy = recorded_rng(rng, func_name)
    params: dict[str, Any] = {
        "embed_dim": m,
        "delay": tau,
        "threshold": thr_f,
        "target_rr": rr_f,
        "metric": metric,
        "min_line": l_min,
        "theiler_radius": w_th,
        "null_method": null_method,
        "n_surrogates": n_surr,
        "surrogate_scheme": null_method if n_surr > 0 else None,
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": checked_class,
    }
    diagnostics: dict[str, Any] = {
        "flat_trial_indices": [],
        "n_zero_recurrence_trials": 0,
        "n_valid_surrogates": 0,
        "threshold_overflow": False,
        "reason": None,
    }

    per_rr = np.full(n_trials, np.nan, dtype=np.float64)
    per_det = np.full(n_trials, np.nan, dtype=np.float64)
    per_lam = np.full(n_trials, np.nan, dtype=np.float64)
    per_tt = np.full(n_trials, np.nan, dtype=np.float64)
    per_lmean = np.full(n_trials, np.nan, dtype=np.float64)
    per_lmax = np.full(n_trials, np.nan, dtype=np.float64)
    per_ent = np.full(n_trials, np.nan, dtype=np.float64)
    per_vmax = np.full(n_trials, np.nan, dtype=np.float64)
    thr_used = np.full(n_trials, np.nan, dtype=np.float64)

    idx = np.arange(n_states)
    off_theiler = np.abs(idx[:, None] - idx[None, :]) >= w_th
    upper_off_idx = np.triu_indices(n_states, k=w_th)

    active_scaled: list[np.ndarray] = []
    active_eps: list[float | None] = []
    flat_indices: list[int] = []
    n_zero_rec = 0
    thr_overflow = False

    for t in range(n_trials):
        sp = _safe_scale_params(arr_2d[t])
        if sp is None:
            flat_indices.append(t)
            continue
        x_s, _, scale = sp
        eps_s = None if thr_f is None else (thr_f / scale)
        rr_t, det_t, lam_t, tt_t, lm_t, lx_t, en_t, vx_t, eff_eps = _evaluate_trial_rqa(
            x_s,
            off_theiler,
            upper_off_idx,
            embed_dim=m,
            delay=tau,
            metric=metric,
            min_line=l_min,
            theiler_radius=w_th,
            eps_scaled=eps_s,
            target_rr=rr_f,
        )
        per_rr[t] = rr_t
        per_det[t] = det_t
        per_lam[t] = lam_t
        per_tt[t] = tt_t
        per_lmean[t] = lm_t
        per_lmax[t] = lx_t
        per_ent[t] = en_t
        per_vmax[t] = vx_t
        if thr_f is not None:
            thr_used[t] = thr_f
        else:
            prod = eff_eps * scale
            if not math.isfinite(prod):
                thr_used[t] = math.inf
                thr_overflow = True
            else:
                thr_used[t] = prod
        if rr_t == 0.0:
            n_zero_rec += 1
        active_scaled.append(x_s)
        active_eps.append(eps_s)

    diagnostics["flat_trial_indices"] = flat_indices
    diagnostics["n_zero_recurrence_trials"] = n_zero_rec
    diagnostics["threshold_overflow"] = thr_overflow
    n_active = len(active_scaled)

    if n_active == 0:
        diagnostics["reason"] = "all_trials_flat"
        return RecurrenceQuantificationResult(
            recurrence_rate=math.nan,
            determinism=math.nan,
            laminarity=math.nan,
            trapping_time=math.nan,
            mean_diagonal_length=math.nan,
            max_diagonal_length=math.nan,
            diagonal_entropy=math.nan,
            max_vertical_length=math.nan,
            per_trial_recurrence_rate=per_rr,
            per_trial_determinism=per_det,
            per_trial_laminarity=per_lam,
            threshold_used=thr_used,
            surrogate_determinism_mean=math.nan if n_surr > 0 else None,
            surrogate_determinism_std=math.nan if n_surr > 0 else None,
            z_determinism=math.nan if n_surr > 0 else None,
            p_determinism=math.nan if n_surr > 0 else None,
            surrogate_laminarity_mean=math.nan if n_surr > 0 else None,
            surrogate_laminarity_std=math.nan if n_surr > 0 else None,
            z_laminarity=math.nan if n_surr > 0 else None,
            p_laminarity=math.nan if n_surr > 0 else None,
            embed_dim=m,
            delay=tau,
            n_states=n_states,
            metric=metric,
            min_line=l_min,
            theiler_radius=w_th,
            n_trials=n_trials,
            n_active_trials=0,
            n_samples=n_samples,
            null_method=null_method,
            n_surrogates=n_surr,
            is_degenerate=True,
            seed_entropy=int(seed_entropy),
            params=params,
            diagnostics=diagnostics,
        )

    def _safe_nanmean(arr_1d: np.ndarray) -> float:
        fin = arr_1d[np.isfinite(arr_1d)]
        return float(np.mean(fin)) if fin.size > 0 else math.nan

    obs_rr = _safe_nanmean(per_rr)
    obs_det = _safe_nanmean(per_det)
    obs_lam = _safe_nanmean(per_lam)
    obs_tt = _safe_nanmean(per_tt)
    obs_lmean = _safe_nanmean(per_lmean)
    obs_lmax = _safe_nanmean(per_lmax)
    obs_ent = _safe_nanmean(per_ent)
    obs_vmax = _safe_nanmean(per_vmax)

    det_s: tuple[float | None, float | None, float | None, float | None] = (
        None,
        None,
        None,
        None,
    )
    lam_s: tuple[float | None, float | None, float | None, float | None] = (
        None,
        None,
        None,
        None,
    )
    if n_surr > 0:
        det_s, lam_s, n_valid_surr = _run_surrogates(
            active_scaled,
            active_eps,
            obs_det,
            obs_lam,
            off_theiler,
            upper_off_idx,
            embed_dim=m,
            delay=tau,
            metric=metric,
            min_line=l_min,
            theiler_radius=w_th,
            target_rr=rr_f,
            null_method=null_method,
            n_surrogates=n_surr,
            gen=gen,
        )
        diagnostics["n_valid_surrogates"] = n_valid_surr

    return RecurrenceQuantificationResult(
        recurrence_rate=obs_rr,
        determinism=obs_det,
        laminarity=obs_lam,
        trapping_time=obs_tt,
        mean_diagonal_length=obs_lmean,
        max_diagonal_length=obs_lmax,
        diagonal_entropy=obs_ent,
        max_vertical_length=obs_vmax,
        per_trial_recurrence_rate=per_rr,
        per_trial_determinism=per_det,
        per_trial_laminarity=per_lam,
        threshold_used=thr_used,
        surrogate_determinism_mean=det_s[0],
        surrogate_determinism_std=det_s[1],
        z_determinism=det_s[2],
        p_determinism=det_s[3],
        surrogate_laminarity_mean=lam_s[0],
        surrogate_laminarity_std=lam_s[1],
        z_laminarity=lam_s[2],
        p_laminarity=lam_s[3],
        embed_dim=m,
        delay=tau,
        n_states=n_states,
        metric=metric,
        min_line=l_min,
        theiler_radius=w_th,
        n_trials=n_trials,
        n_active_trials=n_active,
        n_samples=n_samples,
        null_method=null_method,
        n_surrogates=n_surr,
        is_degenerate=False,
        seed_entropy=int(seed_entropy),
        params=params,
        diagnostics=diagnostics,
    )
