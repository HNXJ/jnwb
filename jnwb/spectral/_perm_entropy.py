"""Permutation Entropy (PE), Weighted PE, and Jensen-Shannon complexity.

Implements ordinal-pattern Permutation Entropy (Bandt & Pompe, 2002),
amplitude-weighted Permutation Entropy (Fadlallah et al., 2013), and
Jensen-Shannon statistical complexity (Rosso et al., 2007) on 1-D or 2-D
continuous time series using vectorized Lehmer ranking with stable
order-of-appearance tie breaking, overflow/underflow/Sterbenz-safe scaling,
and optional ``"time_shuffle"`` or Fourier ``"phase_randomization"``
surrogates (Theiler et al., 1992).
"""

from __future__ import annotations

import math
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._spread import is_constant
from .._units import _OMITTED, _check_signal_class
from ._itpc import _is_exact_int, _validate_strict_bool
from ._mse import _validate_data_1d_2d
from ._rqa import _safe_scale_params, _surrogate_summary

_NULL_METHODS = ("time_shuffle", "phase_randomization")
_MIN_ORDER = 2
_MAX_ORDER = 7


@dataclass
class PermutationEntropyResult(DictAccessMixin):
    """Structured result of :func:`permutation_entropy`.

    Attributes:
        entropy: Mean normalized permutation entropy ``H`` in ``[0, 1]`` across
            active trials (``NaN`` when degenerate).
        raw_entropy: Mean unnormalized ordinal-pattern Shannon entropy (nats)
            across active trials.
        statistical_complexity: Mean Jensen-Shannon statistical complexity
            ``C_JS = Q_J * H`` (Rosso et al., 2007) across active trials.
        js_divergence: Mean normalized Jensen-Shannon disequilibrium ``Q_J`` in
            ``[0, 1]`` relative to the uniform ordinal distribution.
        pattern_probs: Mean per-trial ordinal-pattern probability vector of
            length ``order!`` (Lehmer index order; ``NaN`` when degenerate).
        n_patterns_observed: Number of distinct ordinal patterns with nonzero
            mean probability.
        per_trial_entropy: Per-trial normalized permutation entropy, shape
            ``(n_trials,)``.
        per_trial_complexity: Per-trial statistical complexity ``C_JS``, shape
            ``(n_trials,)``.
        tie_fraction: Mean fraction of delay-embedded ordinal vectors containing
            at least one exact tie across active trials.
        surrogate_entropy_mean: Mean surrogate ``entropy`` when
            ``n_surrogates > 0``, else ``None``.
        surrogate_entropy_std: Sample SD (``ddof=1``) of surrogate ``entropy``
            when ``n_surrogates > 0``, else ``None``.
        z_entropy: Standardized departure for ``entropy`` when
            ``n_surrogates > 0``, else ``None``.
        p_entropy: Two-sided Phipson-Smyth p-value for ``entropy`` when
            ``n_surrogates > 0``, else ``None``.
        surrogate_complexity_mean: Mean surrogate ``statistical_complexity``
            when ``n_surrogates > 0``, else ``None``.
        surrogate_complexity_std: Sample SD (``ddof=1``) of surrogate
            ``statistical_complexity`` when ``n_surrogates > 0``, else ``None``.
        z_complexity: Standardized departure for ``statistical_complexity`` when
            ``n_surrogates > 0``, else ``None``.
        p_complexity: Two-sided Phipson-Smyth p-value for
            ``statistical_complexity`` when ``n_surrogates > 0``, else ``None``.
        order: Ordinal pattern length ``m`` in ``[2, 7]``.
        delay: Embedding lag ``tau`` in samples.
        weighted: Whether amplitude-variance weighting (Fadlallah et al., 2013)
            was used.
        n_trials: Total input trials (``1`` for 1-D input).
        n_active_trials: Number of non-degenerate trials evaluated.
        n_samples: Number of samples per trial.
        n_vectors: Number of ordinal vectors per trial.
        null_method: Surrogate scheme (``"time_shuffle"`` or
            ``"phase_randomization"``).
        n_surrogates: Number of surrogate draws executed.
        is_degenerate: ``True`` when no active trials remain.
        seed_entropy: Integer entropy reproducing surrogate draws via ``rng=``.
        params: Resolved call parameters including ``surrogate_seed_entropy``
            and ``surrogate_scheme``.
        diagnostics: Flat trial indices, zero-weight trial indices, valid
            surrogate count, and degeneracy reason if any.
    """

    entropy: float
    raw_entropy: float
    statistical_complexity: float
    js_divergence: float
    pattern_probs: np.ndarray
    n_patterns_observed: int
    per_trial_entropy: np.ndarray
    per_trial_complexity: np.ndarray
    tie_fraction: float
    surrogate_entropy_mean: float | None
    surrogate_entropy_std: float | None
    z_entropy: float | None
    p_entropy: float | None
    surrogate_complexity_mean: float | None
    surrogate_complexity_std: float | None
    z_complexity: float | None
    p_complexity: float | None
    order: int
    delay: int
    weighted: bool
    n_trials: int
    n_active_trials: int
    n_samples: int
    n_vectors: int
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
            "entropy": float(self.entropy),
            "raw_entropy": float(self.raw_entropy),
            "statistical_complexity": float(self.statistical_complexity),
            "js_divergence": float(self.js_divergence),
            "pattern_probs": self.pattern_probs.tolist(),
            "n_patterns_observed": int(self.n_patterns_observed),
            "per_trial_entropy": self.per_trial_entropy.tolist(),
            "per_trial_complexity": self.per_trial_complexity.tolist(),
            "tie_fraction": float(self.tie_fraction),
            "surrogate_entropy_mean": _opt_float(self.surrogate_entropy_mean),
            "surrogate_entropy_std": _opt_float(self.surrogate_entropy_std),
            "z_entropy": _opt_float(self.z_entropy),
            "p_entropy": _opt_float(self.p_entropy),
            "surrogate_complexity_mean": _opt_float(self.surrogate_complexity_mean),
            "surrogate_complexity_std": _opt_float(self.surrogate_complexity_std),
            "z_complexity": _opt_float(self.z_complexity),
            "p_complexity": _opt_float(self.p_complexity),
            "order": int(self.order),
            "delay": int(self.delay),
            "weighted": bool(self.weighted),
            "n_trials": int(self.n_trials),
            "n_active_trials": int(self.n_active_trials),
            "n_samples": int(self.n_samples),
            "n_vectors": int(self.n_vectors),
            "null_method": self.null_method,
            "n_surrogates": int(self.n_surrogates),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": deepcopy(self.params),
            "diagnostics": deepcopy(self.diagnostics),
        }


def _js_norm_constant(n_states: int) -> float:
    """Exact Rosso et al. (2007) normalization constant Q_0 = 1 / J_max(N)."""
    n_f = float(n_states)
    j_max = -0.5 * (
        ((n_f + 1.0) / n_f) * math.log(n_f + 1.0)
        - 2.0 * math.log(2.0 * n_f)
        + math.log(n_f)
    )
    return 1.0 / j_max


def _lehmer_codes(perms: np.ndarray, order: int) -> np.ndarray:
    """Encode permutation rows (n_vectors, order) into exact Lehmer indices."""
    codes = np.zeros(perms.shape[0], dtype=np.int64)
    for j in range(order - 1):
        smaller = np.sum(perms[:, j + 1 :] < perms[:, j : j + 1], axis=1)
        codes += smaller * math.factorial(order - 1 - j)
    return codes


def _score_trial_pe(
    x_scaled: np.ndarray,
    *,
    order: int,
    delay: int,
    weighted: bool,
    n_patterns: int,
    ln_n: float,
    q0: float,
) -> tuple[float, float, float, float, np.ndarray, float] | None:
    """Compute (H, S_raw, C_JS, Q_J, probs, tie_frac) on one scaled trace."""
    n_vectors = int(x_scaled.shape[0]) - (order - 1) * delay
    cols = [x_scaled[d * delay : d * delay + n_vectors] for d in range(order)]
    mat = np.column_stack(cols)

    sorted_mat = np.sort(mat, axis=1)
    tie_frac = float(np.mean(np.any(np.diff(sorted_mat, axis=1) == 0.0, axis=1)))

    # Stable mergesort breaks exact ties by order of appearance.
    perms = np.argsort(mat, axis=1, kind="mergesort")
    codes = _lehmer_codes(perms, order)

    if weighted:
        weights = np.where(is_constant(mat, axis=1), 0.0, np.var(mat, axis=1, ddof=0))
        total_w = float(np.sum(weights))
        if total_w <= 0.0 or not math.isfinite(total_w):
            return None
        hist = np.bincount(codes, weights=weights, minlength=n_patterns).astype(np.float64)
        probs = hist / total_w
    else:
        hist = np.bincount(codes, minlength=n_patterns).astype(np.float64)
        probs = hist / float(n_vectors)

    nz = probs > 0.0
    s_raw = float(-np.sum(probs[nz] * np.log(probs[nz])))
    if s_raw <= 0.0:
        s_raw = 0.0
    h_norm = float(np.clip(s_raw / ln_n, 0.0, 1.0))

    p_unif = 1.0 / float(n_patterns)
    mid = 0.5 * (probs + p_unif)
    s_mid = float(-np.sum(mid * np.log(mid)))
    js_raw = s_mid - 0.5 * s_raw - 0.5 * ln_n
    q_j = float(np.clip(q0 * js_raw, 0.0, 1.0))
    c_js = float(q_j * h_norm)
    return h_norm, s_raw, c_js, q_j, probs, tie_frac


def _run_surrogates(
    active_scaled: list[np.ndarray],
    obs_h: float,
    obs_c: float,
    *,
    order: int,
    delay: int,
    weighted: bool,
    n_patterns: int,
    ln_n: float,
    q0: float,
    null_method: str,
    n_surrogates: int,
    gen: np.random.Generator,
) -> tuple[tuple[float, float, float, float], tuple[float, float, float, float], int]:
    """Run time-shuffle or Fourier phase-randomized PE/C_JS surrogates."""
    n_active = len(active_scaled)
    n_samples = int(active_scaled[0].shape[0])
    surr_h = np.full(n_surrogates, np.nan, dtype=np.float64)
    surr_c = np.full(n_surrogates, np.nan, dtype=np.float64)

    if null_method == "phase_randomization":
        specs = [np.fft.rfft(x - float(np.mean(x))) for x in active_scaled]
        n_bins = int(specs[0].shape[0])
        end_interior = n_bins - 1 if (n_samples % 2 == 0) else n_bins
        n_interior = max(0, end_interior - 1)
    else:
        specs = []
        end_interior = 0
        n_interior = 0

    for b in range(n_surrogates):
        h_list: list[float] = []
        c_list: list[float] = []
        for idx in range(n_active):
            if null_method == "time_shuffle":
                x_b = active_scaled[idx][gen.permutation(n_samples)]
            else:
                spec_b = specs[idx].copy()
                if n_interior > 0:
                    phases = gen.uniform(0.0, 2.0 * math.pi, size=(n_interior,))
                    spec_b[1:end_interior] *= np.exp(1j * phases)
                x_b = np.fft.irfft(spec_b, n=n_samples)
            if bool(is_constant(x_b)):
                continue
            scored = _score_trial_pe(
                x_b,
                order=order,
                delay=delay,
                weighted=weighted,
                n_patterns=n_patterns,
                ln_n=ln_n,
                q0=q0,
            )
            if scored is not None:
                h_list.append(scored[0])
                c_list.append(scored[2])
        if h_list:
            surr_h[b] = float(np.mean(h_list))
            surr_c[b] = float(np.mean(c_list))

    n_valid = int(np.sum(np.isfinite(surr_h)))
    h_stats = _surrogate_summary(obs_h, surr_h)
    c_stats = _surrogate_summary(obs_c, surr_c)
    return h_stats, c_stats, n_valid


def permutation_entropy(
    data: Any,
    *,
    order: int = 3,
    delay: int = 1,
    weighted: bool = False,
    null_method: str,
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> PermutationEntropyResult:
    """Compute ordinal Permutation Entropy and Jensen-Shannon complexity.

    Evaluates normalized Permutation Entropy ``H`` (Bandt & Pompe, 2002),
    optional amplitude-variance weighting (Fadlallah et al., 2013), and
    Jensen-Shannon statistical complexity ``C_JS = Q_J * H`` (Rosso et al.,
    2007) using vectorized Lehmer ranking with stable order-of-appearance tie
    breaking.

    Args:
        data: Real finite numeric 1-D ``(n_samples,)`` or 2-D
            ``(n_trials, n_samples)`` array.
        order: Ordinal pattern length ``m`` (integer in ``[2, 7]``).
        delay: Embedding lag ``tau`` in samples (integer ``>= 1``).
        weighted: Exact Python ``bool``. If ``True``, weight each ordinal
            pattern by the local embedded vector variance (ddof=0) evaluated on
            unit-scaled data (scale-invariant across float64 range).
        null_method: Required keyword-only surrogate scheme: ``"time_shuffle"``
            or ``"phase_randomization"`` (Fourier phase randomization per
            Theiler et al., 1992; preserves per-trial linear PSD without
            tapering, treats trials independently, Gaussianizes marginals, and
            ``irfft`` roundoff of ``O(1e-16)`` can break exact ties).
        n_surrogates: Required keyword-only non-negative integer number of
            surrogate draws (``0`` skips surrogate testing).
        rng: Random seed, ``np.random.Generator``, or ``None``.
        signal_class: Optional modality tag (see ``SIGNAL_CLASSES``).

    Returns:
        :class:`PermutationEntropyResult` supporting attribute access, mapping
        access, and ``.to_dict()``.

    Raises:
        TypeError: If ``null_method`` or ``n_surrogates`` is omitted, ``data``
            has an unsupported type, or ``rng`` is invalid.
        ValueError: If ``data`` is invalid, non-finite, or yields fewer than 2
            ordinal vectors; or if ``order``, ``delay``, ``weighted``,
            ``null_method``, ``n_surrogates``, or ``signal_class`` is invalid.

    References:
        Bandt, C., & Pompe, B. (2002). Permutation Entropy: A Natural
        Complexity Measure for Time Series. Physical Review Letters, 88(17),
        174102. doi:10.1103/PhysRevLett.88.174102

        Rosso, O. A., Larrondo, H. A., Martin, M. T., Plastino, A., & Fuentes,
        M. A. (2007). Distinguishing Noise from Chaos. Physical Review Letters,
        99(15), 154102. doi:10.1103/PhysRevLett.99.154102

        Fadlallah, B., Chen, B., Keil, A., & Príncipe, J. (2013).
        Weighted-permutation entropy: A complexity measure for time series
        incorporating amplitude information. Physical Review E, 87(2), 022911.
        doi:10.1103/PhysRevE.87.022911

        Theiler, J., Eubank, S., Longtin, A., Galdrikian, B., & Farmer, J. D.
        (1992). Testing for nonlinearity in time series: the method of
        surrogate data. Physica D: Nonlinear Phenomena, 58(1-4), 77-94.
        doi:10.1016/0167-2789(92)90102-S

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. Statistical Applications in Genetics and Molecular Biology,
        9(1). doi:10.2202/1544-6115.1585
    """
    func_name = "permutation_entropy"
    _check_signal_class(func_name, signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class

    if not _is_exact_int(order) or int(order) < _MIN_ORDER or int(order) > _MAX_ORDER:
        raise ValueError(
            f"{func_name}: order must be an integer in [{_MIN_ORDER}, {_MAX_ORDER}]; "
            f"got {order!r}."
        )
    m = int(order)
    if not _is_exact_int(delay) or int(delay) < 1:
        raise ValueError(f"{func_name}: delay must be an integer >= 1; got {delay!r}.")
    tau = int(delay)
    w_flag = _validate_strict_bool(weighted, "weighted", func_name)
    if not isinstance(null_method, str) or null_method not in _NULL_METHODS:
        raise ValueError(
            f"{func_name}: null_method must be one of {_NULL_METHODS}; got {null_method!r}."
        )
    if not _is_exact_int(n_surrogates) or int(n_surrogates) < 0:
        raise ValueError(
            f"{func_name}: n_surrogates must be an integer >= 0; got {n_surrogates!r}."
        )
    n_surr = int(n_surrogates)

    arr = _validate_data_1d_2d(data, func_name)
    arr_2d = arr[None, :] if arr.ndim == 1 else arr
    n_trials, n_samples = (int(d) for d in arr_2d.shape)
    n_vectors = n_samples - (m - 1) * tau
    if n_vectors < 2:
        raise ValueError(
            f"{func_name}: n_vectors={n_vectors} must be >= 2 for "
            f"order={m}, delay={tau}, n_samples={n_samples}."
        )

    n_patterns = math.factorial(m)
    ln_n = math.log(float(n_patterns))
    q0 = _js_norm_constant(n_patterns)

    gen, seed_entropy = recorded_rng(rng, func_name)
    params: dict[str, Any] = {
        "order": m,
        "delay": tau,
        "weighted": w_flag,
        "null_method": null_method,
        "n_surrogates": n_surr,
        "surrogate_scheme": null_method if n_surr > 0 else None,
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": checked_class,
    }
    diagnostics: dict[str, Any] = {
        "flat_trial_indices": [],
        "zero_weight_trial_indices": [],
        "n_valid_surrogates": 0,
        "reason": None,
    }

    per_h = np.full(n_trials, np.nan, dtype=np.float64)
    per_c = np.full(n_trials, np.nan, dtype=np.float64)
    s_list: list[float] = []
    q_list: list[float] = []
    p_list: list[np.ndarray] = []
    tie_list: list[float] = []
    active_scaled: list[np.ndarray] = []
    flat_indices: list[int] = []
    zero_w_indices: list[int] = []

    for t in range(n_trials):
        sp = _safe_scale_params(arr_2d[t])
        if sp is None:
            flat_indices.append(t)
            continue
        x_s, _, _ = sp
        scored = _score_trial_pe(
            x_s,
            order=m,
            delay=tau,
            weighted=w_flag,
            n_patterns=n_patterns,
            ln_n=ln_n,
            q0=q0,
        )
        if scored is None:
            zero_w_indices.append(t)
            continue
        h_t, s_t, c_t, q_t, probs_t, tie_t = scored
        per_h[t] = h_t
        per_c[t] = c_t
        s_list.append(s_t)
        q_list.append(q_t)
        p_list.append(probs_t)
        tie_list.append(tie_t)
        active_scaled.append(x_s)

    diagnostics["flat_trial_indices"] = flat_indices
    diagnostics["zero_weight_trial_indices"] = zero_w_indices
    n_active = len(active_scaled)

    if n_active == 0:
        diagnostics["reason"] = (
            "all_trials_zero_weight" if zero_w_indices else "all_trials_flat"
        )
        return PermutationEntropyResult(
            entropy=math.nan,
            raw_entropy=math.nan,
            statistical_complexity=math.nan,
            js_divergence=math.nan,
            pattern_probs=np.full(n_patterns, math.nan, dtype=np.float64),
            n_patterns_observed=0,
            per_trial_entropy=per_h,
            per_trial_complexity=per_c,
            tie_fraction=math.nan,
            surrogate_entropy_mean=math.nan if n_surr > 0 else None,
            surrogate_entropy_std=math.nan if n_surr > 0 else None,
            z_entropy=math.nan if n_surr > 0 else None,
            p_entropy=math.nan if n_surr > 0 else None,
            surrogate_complexity_mean=math.nan if n_surr > 0 else None,
            surrogate_complexity_std=math.nan if n_surr > 0 else None,
            z_complexity=math.nan if n_surr > 0 else None,
            p_complexity=math.nan if n_surr > 0 else None,
            order=m,
            delay=tau,
            weighted=w_flag,
            n_trials=n_trials,
            n_active_trials=0,
            n_samples=n_samples,
            n_vectors=n_vectors,
            null_method=null_method,
            n_surrogates=n_surr,
            is_degenerate=True,
            seed_entropy=int(seed_entropy),
            params=params,
            diagnostics=diagnostics,
        )

    obs_h = float(np.nanmean(per_h))
    obs_c = float(np.nanmean(per_c))
    obs_s = float(np.mean(s_list))
    obs_q = float(np.mean(q_list))
    mean_probs = np.mean(np.vstack(p_list), axis=0)
    n_obs = int(np.sum(mean_probs > 0.0))
    mean_tie = float(np.mean(tie_list))

    h_s: tuple[float | None, float | None, float | None, float | None] = (
        None,
        None,
        None,
        None,
    )
    c_s: tuple[float | None, float | None, float | None, float | None] = (
        None,
        None,
        None,
        None,
    )
    if n_surr > 0:
        h_s, c_s, n_valid_surr = _run_surrogates(
            active_scaled,
            obs_h,
            obs_c,
            order=m,
            delay=tau,
            weighted=w_flag,
            n_patterns=n_patterns,
            ln_n=ln_n,
            q0=q0,
            null_method=null_method,
            n_surrogates=n_surr,
            gen=gen,
        )
        diagnostics["n_valid_surrogates"] = n_valid_surr

    return PermutationEntropyResult(
        entropy=obs_h,
        raw_entropy=obs_s,
        statistical_complexity=obs_c,
        js_divergence=obs_q,
        pattern_probs=mean_probs,
        n_patterns_observed=n_obs,
        per_trial_entropy=per_h,
        per_trial_complexity=per_c,
        tie_fraction=mean_tie,
        surrogate_entropy_mean=h_s[0],
        surrogate_entropy_std=h_s[1],
        z_entropy=h_s[2],
        p_entropy=h_s[3],
        surrogate_complexity_mean=c_s[0],
        surrogate_complexity_std=c_s[1],
        z_complexity=c_s[2],
        p_complexity=c_s[3],
        order=m,
        delay=tau,
        weighted=w_flag,
        n_trials=n_trials,
        n_active_trials=n_active,
        n_samples=n_samples,
        n_vectors=n_vectors,
        null_method=null_method,
        n_surrogates=n_surr,
        is_degenerate=False,
        seed_entropy=int(seed_entropy),
        params=params,
        diagnostics=diagnostics,
    )
