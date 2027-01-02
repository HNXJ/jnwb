"""Detrended Fluctuation Analysis (DFA) for long-range temporal correlations.

Implements signal-agnostic Detrended Fluctuation Analysis (Peng et al., 1994;
Hardstone et al., 2012) on 1-D or 2-D continuous time series using thin-QR
orthonormal polynomial detrending (orders 1 to 3), overflow/underflow/DC-safe
scaling across trials, explicit zero-fluctuation guards for exact polynomials,
and optional time-shuffle or Fourier phase-randomized surrogates (Theiler et
al., 1992).
"""

from __future__ import annotations

import math
import sys
from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._spread import is_constant, r_squared as _r_squared
from .._units import _OMITTED, _check_signal_class
from ._bursts import _to_finite_float
from ._gp import _contains_bool_element
from ._itpc import _is_exact_int
from ._mse import _two_sided_ps_pvalue, _validate_data_1d_2d

_NULL_METHODS = ("time_shuffle", "phase_randomization")
_VALID_ORDERS = (1, 2, 3)
_ZERO_FLUCT_REL_TOL = 1e-12
_LOG10_FLOAT_MAX = math.log10(sys.float_info.max)


@dataclass
class DFAResult(DictAccessMixin):
    """Structured result of :func:`detrended_fluctuation_analysis`.

    Attributes:
        alpha: Pooled DFA scaling exponent (OLS slope of ``log10 F(n)`` vs
            ``log10 n``). ``~0.5`` corresponds to uncorrelated white noise,
            ``~1.0`` to pink (``1/f``) noise, and ``~1.5`` to Brownian motion.
            ``NaN`` when degenerate.
        intercept: OLS intercept of ``log10 F(n)`` vs ``log10 n``.
        r_squared: Coefficient of determination for the log-log linear fit
            over finite fluctuation windows (via :func:`jnwb._spread.r_squared`).
        window_sizes: Strictly increasing integer window lengths evaluated,
            shape ``(n_windows,)``.
        fluctuation: Pooled root-mean-square detrended fluctuation ``F(n)`` in
            input units, shape ``(n_windows,)``. ``0.0`` where residual
            fluctuation falls below floating-point noise on exact polynomials.
        n_segments_per_window: Total evaluated segments pooled across active
            trials for each window length, shape ``(n_windows,)``.
        per_trial_alpha: Per-trial DFA scaling exponents, shape
            ``(n_trials,)`` (``NaN`` for flat or degenerate trials).
        surrogate_mean: Mean surrogate ``alpha`` when ``n_surrogates > 0``,
            else ``None``.
        surrogate_std: Sample SD (``ddof=1``) of surrogate ``alpha`` when
            ``n_surrogates > 0`` (``NaN`` if fewer than 2 finite draws),
            else ``None``.
        z_score: ``(alpha - surrogate_mean) / surrogate_std`` when
            ``n_surrogates > 0`` (``NaN`` if ``surrogate_std == 0`` or
            non-finite), else ``None``.
        p_value: Two-sided Phipson-Smyth Monte Carlo p-value for ``alpha``
            when ``n_surrogates > 0``, else ``None``.
        n_trials: Total input trials (``1`` for 1-D input).
        n_active_trials: Number of non-flat trials contributing to ``alpha``.
        n_samples: Number of samples per trial.
        order: Detrending polynomial order (``1``, ``2``, or ``3``).
        overlap: Fractional segment overlap in ``[0.0, 1.0)``.
        null_method: Surrogate scheme (``"time_shuffle"`` or
            ``"phase_randomization"``).
        n_surrogates: Number of surrogate draws executed.
        is_degenerate: ``True`` when no active trials exist or fewer than two
            windows have strictly positive fluctuation.
        seed_entropy: Integer entropy reproducing surrogate draws via ``rng=``.
        params: Resolved call parameters including ``surrogate_seed_entropy``
            and ``surrogate_scheme``.
        diagnostics: Flat-trial indices, valid-window count, valid-surrogate
            count, and degeneracy reason if any.
    """

    alpha: float
    intercept: float
    r_squared: float
    window_sizes: np.ndarray
    fluctuation: np.ndarray
    n_segments_per_window: np.ndarray
    per_trial_alpha: np.ndarray
    surrogate_mean: float | None
    surrogate_std: float | None
    z_score: float | None
    p_value: float | None
    n_trials: int
    n_active_trials: int
    n_samples: int
    order: int
    overlap: float
    null_method: str
    n_surrogates: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize result fields into JSON-safe Python types."""
        return {
            "alpha": float(self.alpha),
            "intercept": float(self.intercept),
            "r_squared": float(self.r_squared),
            "window_sizes": self.window_sizes.tolist(),
            "fluctuation": self.fluctuation.tolist(),
            "n_segments_per_window": self.n_segments_per_window.tolist(),
            "per_trial_alpha": self.per_trial_alpha.tolist(),
            "surrogate_mean": None if self.surrogate_mean is None else float(self.surrogate_mean),
            "surrogate_std": None if self.surrogate_std is None else float(self.surrogate_std),
            "z_score": None if self.z_score is None else float(self.z_score),
            "p_value": None if self.p_value is None else float(self.p_value),
            "n_trials": int(self.n_trials),
            "n_active_trials": int(self.n_active_trials),
            "n_samples": int(self.n_samples),
            "order": int(self.order),
            "overlap": float(self.overlap),
            "null_method": str(self.null_method),
            "n_surrogates": int(self.n_surrogates),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": deepcopy(self.params),
            "diagnostics": deepcopy(self.diagnostics),
        }


def _validate_window_grid(
    window_sizes: Sequence[int] | np.ndarray | None,
    min_window: int | None,
    max_window: int | None,
    n_windows: int,
    order: int,
    n_samples: int,
    func_name: str,
) -> np.ndarray:
    """Validate and resolve strictly increasing DFA window lengths."""
    min_allowed = order + 2
    max_allowed = n_samples // 2
    if max_allowed < min_allowed + 1:
        raise ValueError(
            f"{func_name}: n_samples ({n_samples}) is too short for order={order}; "
            f"need n_samples >= {2 * (min_allowed + 1)}."
        )

    if window_sizes is not None:
        if min_window is not None or max_window is not None:
            raise ValueError(
                f"{func_name}: cannot specify min_window or max_window when window_sizes is given."
            )
        if isinstance(window_sizes, (str, bytes, dict, set, frozenset)) or not isinstance(
            window_sizes, (Sequence, np.ndarray)
        ):
            raise TypeError(
                f"{func_name}: window_sizes must be a 1-D sequence of integers; "
                f"got {type(window_sizes).__name__}."
            )
        if isinstance(window_sizes, np.ndarray) and window_sizes.ndim != 1:
            raise ValueError(
                f"{func_name}: window_sizes must be 1-D; got {window_sizes.ndim}-D."
            )
        if len(window_sizes) < 2:
            raise ValueError(
                f"{func_name}: window_sizes must contain at least 2 entries; got {len(window_sizes)}."
            )
        if _contains_bool_element(window_sizes):
            raise ValueError(f"{func_name}: window_sizes must not contain booleans.")
        parsed: list[int] = []
        for item in window_sizes:
            if isinstance(item, (bool, np.bool_)):
                raise ValueError(f"{func_name}: window_sizes must not contain booleans.")
            if not _is_exact_int(item):
                raise TypeError(
                    f"{func_name}: window_sizes entries must be integers; "
                    f"got {type(item).__name__}."
                )
            val = int(item)
            if val < min_allowed or val > max_allowed:
                raise ValueError(
                    f"{func_name}: window size {val} outside valid range "
                    f"[{min_allowed}, {max_allowed}] for order={order} and n_samples={n_samples}."
                )
            parsed.append(val)
        if any(parsed[i] >= parsed[i + 1] for i in range(len(parsed) - 1)):
            raise ValueError(
                f"{func_name}: window_sizes must be strictly increasing with no duplicates."
            )
        return np.asarray(parsed, dtype=np.int64)

    if isinstance(n_windows, (bool, np.bool_)) or not _is_exact_int(n_windows):
        raise ValueError(f"{func_name}: n_windows must be an integer >= 2; got {n_windows!r}.")
    n_win = int(n_windows)
    if n_win < 2:
        raise ValueError(f"{func_name}: n_windows must be >= 2; got {n_win}.")

    if min_window is None:
        lo = max(min_allowed, 4) if n_samples >= 16 else min_allowed
    else:
        if isinstance(min_window, (bool, np.bool_)) or not _is_exact_int(min_window):
            raise ValueError(f"{func_name}: min_window must be an integer; got {min_window!r}.")
        lo = int(min_window)
        if lo < min_allowed:
            raise ValueError(
                f"{func_name}: min_window ({lo}) must be >= order + 2 ({min_allowed})."
            )

    if max_window is None:
        hi = min(max_allowed, max(n_samples // 4, lo + 1))
    else:
        if isinstance(max_window, (bool, np.bool_)) or not _is_exact_int(max_window):
            raise ValueError(f"{func_name}: max_window must be an integer; got {max_window!r}.")
        hi = int(max_window)
        if hi > max_allowed:
            raise ValueError(
                f"{func_name}: max_window ({hi}) must be <= n_samples // 2 ({max_allowed})."
            )

    if lo >= hi:
        raise ValueError(
            f"{func_name}: resolved window bounds require min_window ({lo}) < max_window ({hi})."
        )

    grid = np.unique(np.clip(np.round(np.geomspace(lo, hi, n_win)).astype(np.int64), lo, hi))
    if grid.size < 2:
        raise ValueError(
            f"{func_name}: window range [{lo}, {hi}] produced fewer than 2 unique window sizes."
        )
    return grid


def _scale_active_trials(
    arr_2d: np.ndarray,
) -> tuple[np.ndarray, list[np.ndarray], float, list[int], list[int]]:
    """Center and scale non-flat trials safely across full float64 range.

    Uses subtract-before-divide (Sterbenz's lemma) whenever ``x_max - x_min``
    is finite so near-ULP offset traces keep full spacing, with a ``half_span``
    fallback when ``x_max - x_min`` overflows (e.g. ``[-1.5e308, 1.5e308]``).

    Returns ``(c_mat, per_trial_unit, log10_scale, active_indices, flat_indices)``
    where ``c_mat`` preserves relative raw trial amplitudes with
    ``max(|c_mat|) == 1.0`` and each entry of ``per_trial_unit`` is zero-mean
    with peak ``1.0`` for scale-invariant ``per_trial_alpha`` estimation.
    """
    n_trials = int(arr_2d.shape[0])
    z_rows: list[np.ndarray] = []
    s_vals: list[float] = []
    per_trial_unit: list[np.ndarray] = []
    active_indices: list[int] = []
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
            scale_i = span
        else:
            half_span = 0.5 * x_max - 0.5 * x_min
            if half_span <= 0.0 or not math.isfinite(half_span):
                flat_indices.append(i)
                continue
            mid = 0.5 * x_max + 0.5 * x_min
            z = (row / half_span) - (mid / half_span)
            scale_i = half_span
        z = z - float(np.mean(z))
        peak_i = float(np.max(np.abs(z)))
        if peak_i <= 0.0 or not math.isfinite(peak_i):
            flat_indices.append(i)
            continue
        z_rows.append(z)
        s_vals.append(scale_i)
        per_trial_unit.append(z / peak_i)
        active_indices.append(i)

    if not z_rows:
        return (
            np.empty((0, arr_2d.shape[1]), dtype=np.float64),
            [],
            math.nan,
            active_indices,
            flat_indices,
        )

    global_scale = max(s_vals)
    c_mat = np.empty((len(z_rows), arr_2d.shape[1]), dtype=np.float64)
    for k, (z_i, s_i) in enumerate(zip(z_rows, s_vals)):
        c_mat[k] = z_i * (s_i / global_scale)
    peak_c = float(np.max(np.abs(c_mat)))
    if peak_c <= 0.0 or not math.isfinite(peak_c):
        return (
            np.empty((0, arr_2d.shape[1]), dtype=np.float64),
            [],
            math.nan,
            [],
            list(range(n_trials)),
        )
    c_mat /= peak_c
    log10_scale = math.log10(global_scale) + math.log10(peak_c)
    return c_mat, per_trial_unit, log10_scale, active_indices, flat_indices


def _build_qr_bases(
    window_sizes: np.ndarray, order: int, overlap: float
) -> list[tuple[int, int, np.ndarray]]:
    """Precompute ``(w, step, Q_w)`` thin-QR orthonormal polynomial bases."""
    bases: list[tuple[int, int, np.ndarray]] = []
    for w_val in window_sizes:
        w = int(w_val)
        step = w if overlap == 0.0 else max(1, int(round(w * (1.0 - overlap))))
        t = np.linspace(-1.0, 1.0, w, dtype=np.float64)
        vander = np.vander(t, N=order + 1, increasing=True)
        q_w, _ = np.linalg.qr(vander, mode="reduced")
        bases.append((w, step, q_w))
    return bases


def _compute_log_fluctuation_pooled(
    c_mat: np.ndarray,
    bases: list[tuple[int, int, np.ndarray]],
) -> tuple[np.ndarray, np.ndarray]:
    """Compute scaled ``log10 F_scaled(w)`` and segment counts pooled across trials."""
    n_active = int(c_mat.shape[0])
    n_win = len(bases)
    y_mat = np.cumsum(c_mat, axis=-1)
    log10_f_scaled = np.full(n_win, np.nan, dtype=np.float64)
    n_segs = np.zeros(n_win, dtype=np.int64)
    rel_tol_sq = _ZERO_FLUCT_REL_TOL * _ZERO_FLUCT_REL_TOL

    for idx, (w, step, q_w) in enumerate(bases):
        segs = sliding_window_view(y_mat, w, axis=-1)[:, ::step, :]
        n_segs[idx] = int(n_active * segs.shape[1])
        proj = (segs @ q_w) @ q_w.T
        resid = segs - proj
        mse_scaled = float(np.mean(resid * resid))
        y_ms = float(np.mean(segs * segs))
        if mse_scaled <= rel_tol_sq * max(y_ms, 1.0):
            continue
        log10_f_scaled[idx] = 0.5 * math.log10(mse_scaled)
    return log10_f_scaled, n_segs


def _fit_log_log_ols(
    log10_w: np.ndarray,
    log10_f: np.ndarray,
) -> tuple[float, float, float, int]:
    """Fit ``log10 F = alpha * log10 w + intercept`` over finite windows."""
    valid = np.isfinite(log10_f)
    n_valid = int(np.sum(valid))
    if n_valid < 2:
        return math.nan, math.nan, math.nan, n_valid
    x = log10_w[valid]
    y = log10_f[valid]
    x_mean = float(np.mean(x))
    y_mean = float(np.mean(y))
    xc = x - x_mean
    yc = y - y_mean
    sxx = float(np.dot(xc, xc))
    if sxx <= 0.0:
        return math.nan, math.nan, math.nan, n_valid
    alpha = float(np.dot(xc, yc) / sxx)
    intercept = float(y_mean - alpha * x_mean)
    pred = alpha * x + intercept
    ss_res = float(np.sum((y - pred) ** 2))
    ss_tot = float(np.sum(yc * yc))
    r2 = float(_r_squared(ss_res, ss_tot))
    return alpha, intercept, r2, n_valid


def _run_dfa_surrogates(
    c_mat: np.ndarray,
    bases: list[tuple[int, int, np.ndarray]],
    log10_w: np.ndarray,
    obs_alpha: float,
    *,
    null_method: str,
    n_surrogates: int,
    gen: np.random.Generator,
) -> tuple[float, float, float, float, int]:
    """Evaluate time-shuffle or FT phase-randomized DFA surrogates."""
    n_active, n_samples = c_mat.shape
    surr_alphas = np.full(n_surrogates, np.nan, dtype=np.float64)

    if null_method == "phase_randomization":
        spec = np.fft.rfft(c_mat, axis=-1)
        n_bins = int(spec.shape[1])
        end_interior = n_bins - 1 if (n_samples % 2 == 0) else n_bins
        n_interior = max(0, end_interior - 1)
    else:
        spec = np.empty((0, 0), dtype=np.complex128)
        end_interior = 0
        n_interior = 0

    for b in range(n_surrogates):
        if null_method == "time_shuffle":
            surr = np.empty_like(c_mat)
            for k in range(n_active):
                surr[k] = c_mat[k, gen.permutation(n_samples)]
        else:
            spec_b = spec.copy()
            if n_interior > 0:
                phases = gen.uniform(0.0, 2.0 * math.pi, size=(n_active, n_interior))
                spec_b[:, 1:end_interior] *= np.exp(1j * phases)
            surr = np.fft.irfft(spec_b, n=n_samples, axis=-1)
            surr = surr - np.mean(surr, axis=-1, keepdims=True)
        log_f_b, _ = _compute_log_fluctuation_pooled(surr, bases)
        alpha_b, _, _, _ = _fit_log_log_ols(log10_w, log_f_b)
        surr_alphas[b] = alpha_b

    valid = surr_alphas[np.isfinite(surr_alphas)]
    n_valid = int(valid.size)
    s_mean = float(np.mean(valid)) if n_valid >= 1 else math.nan
    s_std = float(np.std(valid, ddof=1)) if n_valid >= 2 else math.nan
    z_val = (
        float((obs_alpha - s_mean) / s_std)
        if (n_valid >= 2 and s_std > 0.0 and math.isfinite(obs_alpha))
        else math.nan
    )
    p_val = float(_two_sided_ps_pvalue(obs_alpha, surr_alphas))
    return s_mean, s_std, z_val, p_val, n_valid


def detrended_fluctuation_analysis(
    data: Any,
    *,
    window_sizes: Sequence[int] | np.ndarray | None = None,
    min_window: int | None = None,
    max_window: int | None = None,
    n_windows: int = 12,
    order: int = 1,
    overlap: float = 0.5,
    null_method: str,
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> DFAResult:
    """Compute Detrended Fluctuation Analysis (DFA) scaling exponent ``alpha``.

    Integrates each zero-mean active trial into a cumulative profile, divides
    it into overlapping or non-overlapping segments of length ``n``, removes
    a polynomial trend of degree ``order`` via thin-QR orthonormal projection,
    and fits the OLS slope ``alpha`` of ``log10 F(n)`` versus ``log10 n``
    (Peng et al., 1994; Hardstone et al., 2012). On continuous signals,
    ``alpha ~ 0.5`` indicates uncorrelated white noise, ``~ 1.0`` pink
    (``1/f``) fluctuations, and ``~ 1.5`` Brownian motion.

    Note: apply DFA to amplitude envelopes (e.g. Hilbert envelopes of
    band-limited oscillations) to quantify oscillatory long-range temporal
    correlations (Hardstone et al., 2012), or directly to raw continuous
    traces. Higher detrending orders (``2`` or ``3``) remove linear or
    quadratic nonstationarities at the cost of a slightly larger minimum
    window length (``order + 2``). On 2-D inputs, pooled ``fluctuation`` and
    ``alpha`` weight active trials by raw amplitude, whereas
    ``per_trial_alpha`` scales each active trial independently. Segment
    extraction is forward-only (trailing ``n_samples % w`` samples are
    omitted when ``overlap=0.0`` or when the last step does not land at the
    endpoint).

    Setting ``n_surrogates > 0`` tests ``alpha`` against two-sided
    Phipson-Smyth Monte Carlo p-values (Phipson & Smyth, 2010):
    - ``"time_shuffle"``: independently permutes samples within each active
      trial, testing long-range temporal correlations against white noise.
    - ``"phase_randomization"``: Algorithm 1 Fourier phase-randomized
      surrogates (Theiler et al., 1992) preserving each trial's empirical
      power spectrum to test departures beyond stationary linear Gaussian
      autocorrelation.

    References:
        Peng, C.-K., Buldyrev, S. V., Havlin, S., Simons, M., Stanley, H. E.,
        & Goldberger, A. L. (1994). Mosaic organization of DNA nucleotides.
        Physical Review E, 49(2), 1685-1689.
        doi:10.1103/PhysRevE.49.1685

        Hardstone, R., Poil, S.-S., Schiavone, G., Jansen, R., Nikulin, V. V.,
        Mansvelder, H. D., & Linkenkaer-Hansen, K. (2012). Detrended
        Fluctuation Analysis: A Scale-Free View on Neuronal Oscillations.
        Frontiers in Physiology, 3, 450.
        doi:10.3389/fphys.2012.00450

        Theiler, J., Eubank, S., Longtin, A., Galdrikian, B., & Farmer, J. D.
        (1992). Testing for nonlinearity in time series: the method of
        surrogate data. Physica D: Nonlinear Phenomena, 58(1-4), 77-94.
        doi:10.1016/0167-2789(92)90102-S

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. Statistical Applications in Genetics and Molecular Biology,
        9(1). doi:10.2202/1544-6115.1585

    Args:
        data: Real numeric 1-D ``(n_samples,)`` or 2-D
            ``(n_trials, n_samples)`` time series.
        window_sizes: Optional strictly increasing sequence of integer window
            lengths in ``[order + 2, n_samples // 2]``. Mutually exclusive
            with ``min_window`` and ``max_window``.
        min_window: Optional minimum window length (default
            ``max(order + 2, 4)``).
        max_window: Optional maximum window length (default
            ``n_samples // 4``).
        n_windows: Number of log-spaced candidate windows when
            ``window_sizes`` is omitted (integer ``>= 2``).
        order: Polynomial detrending degree (``1``, ``2``, or ``3``).
        overlap: Fractional segment overlap in ``[0.0, 1.0)``.
        null_method: Required keyword-only surrogate scheme:
            ``"time_shuffle"`` or ``"phase_randomization"``.
        n_surrogates: Required keyword-only integer ``>= 0`` giving the
            number of surrogate draws.
        rng: Random seed, ``np.random.Generator``, or ``None``.
        signal_class: Optional modality tag (see ``SIGNAL_CLASSES``).

    Returns:
        :class:`DFAResult` supporting attribute access, mapping access, and
        ``.to_dict()``.

    Raises:
        TypeError: If ``data`` or ``window_sizes`` has an unsupported type,
            ``null_method`` or ``n_surrogates`` is omitted, or ``rng`` is
            invalid.
        ValueError: If ``data`` is boolean, complex, masked, empty,
            non-finite, wrongly shaped, or too short; if ``window_sizes``,
            ``min_window``, ``max_window``, ``n_windows``, ``order``,
            ``overlap``, ``null_method``, ``n_surrogates``, or
            ``signal_class`` is invalid.
    """
    func_name = "detrended_fluctuation_analysis"
    arr = _validate_data_1d_2d(data, func_name)
    arr_2d = arr[None, :] if arr.ndim == 1 else arr
    n_trials, n_samples = int(arr_2d.shape[0]), int(arr_2d.shape[1])

    if isinstance(order, (bool, np.bool_)) or not _is_exact_int(order) or int(order) not in _VALID_ORDERS:
        raise ValueError(f"{func_name}: order must be one of {_VALID_ORDERS}; got {order!r}.")
    order_int = int(order)

    if isinstance(overlap, (bool, np.bool_)):
        raise ValueError(f"{func_name}: overlap must be a real float in [0.0, 1.0), not bool.")
    overlap_f = _to_finite_float(overlap, "overlap", func_name)
    if overlap_f < 0.0 or overlap_f >= 1.0:
        raise ValueError(f"{func_name}: overlap must be in [0.0, 1.0); got {overlap_f}.")

    if not isinstance(null_method, str) or null_method not in _NULL_METHODS:
        raise ValueError(
            f"{func_name}: null_method must be one of {_NULL_METHODS}; got {null_method!r}."
        )
    if isinstance(n_surrogates, (bool, np.bool_)) or not _is_exact_int(n_surrogates):
        raise ValueError(
            f"{func_name}: n_surrogates must be an integer >= 0; got {n_surrogates!r}."
        )
    n_surr = int(n_surrogates)
    if n_surr < 0:
        raise ValueError(f"{func_name}: n_surrogates must be >= 0; got {n_surr}.")

    win_grid = _validate_window_grid(
        window_sizes, min_window, max_window, n_windows, order_int, n_samples, func_name
    )

    _check_signal_class(func_name, signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class

    gen, seed_entropy = recorded_rng(rng, func_name)

    c_mat, per_trial_unit, log10_scale, active_indices, flat_indices = _scale_active_trials(arr_2d)
    n_active = int(c_mat.shape[0])

    params: dict[str, Any] = {
        "order": order_int,
        "overlap": overlap_f,
        "n_windows": int(win_grid.size),
        "null_method": null_method,
        "n_surrogates": n_surr,
        "surrogate_scheme": null_method if n_surr > 0 else None,
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": checked_class,
    }
    diagnostics: dict[str, Any] = {
        "flat_trial_indices": flat_indices,
        "n_valid_windows": 0,
        "n_valid_surrogates": 0,
        "reason": None,
    }

    per_trial_alpha = np.full(n_trials, np.nan, dtype=np.float64)

    if n_active == 0:
        diagnostics["reason"] = "all_trials_flat"
        return DFAResult(
            alpha=math.nan,
            intercept=math.nan,
            r_squared=math.nan,
            window_sizes=win_grid,
            fluctuation=np.full(win_grid.size, np.nan, dtype=np.float64),
            n_segments_per_window=np.zeros(win_grid.size, dtype=np.int64),
            per_trial_alpha=per_trial_alpha,
            surrogate_mean=math.nan if n_surr > 0 else None,
            surrogate_std=math.nan if n_surr > 0 else None,
            z_score=math.nan if n_surr > 0 else None,
            p_value=math.nan if n_surr > 0 else None,
            n_trials=n_trials,
            n_active_trials=0,
            n_samples=n_samples,
            order=order_int,
            overlap=overlap_f,
            null_method=null_method,
            n_surrogates=n_surr,
            is_degenerate=True,
            seed_entropy=int(seed_entropy),
            params=params,
            diagnostics=diagnostics,
        )

    bases = _build_qr_bases(win_grid, order_int, overlap_f)
    log10_w = np.log10(win_grid.astype(np.float64))
    log10_f_scaled, n_segs = _compute_log_fluctuation_pooled(c_mat, bases)

    log10_f_abs = log10_f_scaled + log10_scale
    fluctuation = np.zeros(win_grid.size, dtype=np.float64)
    for i in range(win_grid.size):
        val = float(log10_f_abs[i])
        if not math.isfinite(val):
            fluctuation[i] = 0.0
        elif val >= _LOG10_FLOAT_MAX:
            fluctuation[i] = math.inf
        else:
            fluctuation[i] = 10.0 ** val

    # Fit in scaled log10 space to preserve full precision at extreme magnitudes
    # and match single-trial per_trial_alpha exactly.
    alpha, intercept_scaled, r2, n_valid_win = _fit_log_log_ols(log10_w, log10_f_scaled)
    intercept = intercept_scaled + log10_scale if math.isfinite(intercept_scaled) else math.nan
    diagnostics["n_valid_windows"] = n_valid_win

    for local_i, orig_i in enumerate(active_indices):
        lf_i, _ = _compute_log_fluctuation_pooled(per_trial_unit[local_i][None, :], bases)
        a_i, _, _, _ = _fit_log_log_ols(log10_w, lf_i)
        per_trial_alpha[orig_i] = a_i

    if n_valid_win < 2 or not math.isfinite(alpha):
        diagnostics["reason"] = "insufficient_positive_fluctuation_windows"
        return DFAResult(
            alpha=math.nan,
            intercept=math.nan,
            r_squared=math.nan,
            window_sizes=win_grid,
            fluctuation=fluctuation,
            n_segments_per_window=n_segs,
            per_trial_alpha=per_trial_alpha,
            surrogate_mean=math.nan if n_surr > 0 else None,
            surrogate_std=math.nan if n_surr > 0 else None,
            z_score=math.nan if n_surr > 0 else None,
            p_value=math.nan if n_surr > 0 else None,
            n_trials=n_trials,
            n_active_trials=n_active,
            n_samples=n_samples,
            order=order_int,
            overlap=overlap_f,
            null_method=null_method,
            n_surrogates=n_surr,
            is_degenerate=True,
            seed_entropy=int(seed_entropy),
            params=params,
            diagnostics=diagnostics,
        )

    surr_mean: float | None = None
    surr_std: float | None = None
    z_score: float | None = None
    p_value: float | None = None
    if n_surr > 0:
        surr_mean, surr_std, z_score, p_value, n_valid_surr = _run_dfa_surrogates(
            c_mat,
            bases,
            log10_w,
            alpha,
            null_method=null_method,
            n_surrogates=n_surr,
            gen=gen,
        )
        diagnostics["n_valid_surrogates"] = n_valid_surr

    return DFAResult(
        alpha=float(alpha),
        intercept=float(intercept),
        r_squared=float(r2),
        window_sizes=win_grid,
        fluctuation=fluctuation,
        n_segments_per_window=n_segs,
        per_trial_alpha=per_trial_alpha,
        surrogate_mean=surr_mean,
        surrogate_std=surr_std,
        z_score=z_score,
        p_value=p_value,
        n_trials=n_trials,
        n_active_trials=n_active,
        n_samples=n_samples,
        order=order_int,
        overlap=overlap_f,
        null_method=null_method,
        n_surrogates=n_surr,
        is_degenerate=False,
        seed_entropy=int(seed_entropy),
        params=params,
        diagnostics=diagnostics,
    )
