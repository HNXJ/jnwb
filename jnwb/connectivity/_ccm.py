"""Convergent cross mapping (Sugihara et al., 2012) for nonlinear directionality.

Tests state-space cross-mapping skill between delay-embedded manifolds (Takens,
1981) of two regularly sampled 1-D or 2-D signals without assuming linear
separability. Uses the uniform ``jnwb.connectivity`` direction convention:
``x_to_y`` reports ``rho(X, X_hat | M_Y)`` (testing whether ``X`` is
directionally coupled to ``Y``) and ``y_to_x`` reports ``rho(Y, Y_hat | M_X)``
(testing whether ``Y`` is directionally coupled to ``X``).

References:
    Sugihara, G., May, R., Ye, H., Hsieh, C.-h., Deyle, E., Fogarty, M., &
    Munch, S. (2012). Detecting causality in complex ecosystems. *Science*,
    338(6106), 496-500. doi:10.1126/science.1227079

    Takens, F. (1981). Detecting strange attractors in turbulence. In *Dynamical
    Systems and Turbulence, Warwick 1980* (Lecture Notes in Mathematics, Vol.
    898, pp. 366-381). Springer. doi:10.1007/BFb0091924

    Theiler, J., Eubank, S., Longtin, A., Galdrikian, B., & Farmer, J. D.
    (1992). Testing for nonlinearity in time series: the method of surrogate
    data. *Physica D: Nonlinear Phenomena*, 58(1-4), 77-94.
    doi:10.1016/0167-2789(92)90102-S

    Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
    zero: calculating exact p-values when permutations are randomly drawn.
    *Statistical Applications in Genetics and Molecular Biology*, 9(1).
    doi:10.2202/1544-6115.1585
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.spatial import cKDTree

from .._crossnobis import _contains_masked_element
from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._rsa_ceiling import _contains_bool_element
from .._spread import is_constant
from .._trf import _is_pandas_like
from .._units import _OMITTED, _check_signal_class
from ..permutation import _count_at_least_as_extreme, _p_from_count
from ..spectral._rqa import _safe_scale_params
from ._cca import _check_nonbool_int

__all__ = [
    "CCMResult",
    "convergent_cross_mapping",
]

_VALID_NULL_METHODS = (
    "phase_randomization",
    "circular_shift",
    "trial_shuffle",
    "time_shuffle",
)
_DEFAULT_N_LIB_GRID = 5


@dataclass
class CCMResult(DictAccessMixin):
    """Structured result of :func:`convergent_cross_mapping`.

    Direction convention matches ``jnwb.connectivity``: ``x_to_y`` is
    ``rho(X, X_hat | M_Y)`` (whether the historical signature of ``X`` is
    recoverable from the shadow manifold ``M_Y`` of ``Y``, testing ``X -> Y``),
    and ``y_to_x`` is ``rho(Y, Y_hat | M_X)`` (testing ``Y -> X``).

    Attributes:
        x_to_y: Mean cross-mapping Pearson skill ``rho(X, X_hat | M_Y)`` at the
            largest library size ``L_max``.
        y_to_x: Mean cross-mapping Pearson skill ``rho(Y, Y_hat | M_X)`` at the
            largest library size ``L_max``.
        net: Directed asymmetry ``x_to_y - y_to_x`` at ``L_max``.
        convergence_x_to_y: Skill gain ``rho_x_to_y_curve[-1] -
            rho_x_to_y_curve[0]`` from ``L_min`` to ``L_max``.
        convergence_y_to_x: Skill gain ``rho_y_to_x_curve[-1] -
            rho_y_to_x_curve[0]`` from ``L_min`` to ``L_max``.
        net_convergence: Asymmetry ``convergence_x_to_y - convergence_y_to_x``.
        library_sizes: Strictly increasing integer library sizes ``(n_libs,)``.
        rho_x_to_y_curve: Mean cross-mapping skill curve for ``X -> Y``.
        rho_y_to_x_curve: Mean cross-mapping skill curve for ``Y -> X``.
        rho_x_to_y_std: Sample SD across library draws (``0.0`` when only ``1``
            finite draw exists, e.g., ``L == n_manifold_points`` or
            ``n_lib_samples == 1``).
        rho_y_to_x_std: Sample SD across library draws (``0.0`` when only ``1``
            finite draw exists, e.g., ``L == n_manifold_points`` or
            ``n_lib_samples == 1``).
        p_x_to_y: Right-tailed Phipson-Smyth surrogate p-value for ``x_to_y``,
            or ``None`` when ``n_surrogates == 0`` or skipped.
        p_y_to_x: Right-tailed Phipson-Smyth surrogate p-value for ``y_to_x``,
            or ``None``.
        p_convergence_x_to_y: Right-tailed Phipson-Smyth surrogate p-value for
            ``convergence_x_to_y``, or ``None``.
        p_convergence_y_to_x: Right-tailed Phipson-Smyth surrogate p-value for
            ``convergence_y_to_x``, or ``None``.
        z_x_to_y: Surrogate z-score for ``x_to_y``, or ``NaN``/``None``.
        z_y_to_x: Surrogate z-score for ``y_to_x``, or ``NaN``/``None``.
        surrogate_x_to_y_mean: Mean valid surrogate ``x_to_y`` skill, or
            ``None``.
        surrogate_x_to_y_std: Sample SD (``ddof=1``) of valid surrogate
            ``x_to_y`` skill, or ``NaN``/``None``.
        surrogate_y_to_x_mean: Mean valid surrogate ``y_to_x`` skill, or
            ``None``.
        surrogate_y_to_x_std: Sample SD (``ddof=1``) of valid surrogate
            ``y_to_x`` skill, or ``NaN``/``None``.
        embed_dim: Delay-embedding dimension ``E``.
        delay: Embedding lag step ``tau`` in samples.
        theiler_radius: Same-trial temporal exclusion radius in samples.
        n_trials: Trial count (``1`` for 1-D input).
        n_samples: Sample count per trial.
        n_manifold_points: Total embedded state count across trials.
        is_degenerate: ``True`` if either signal is constant.
        seed_entropy: Integer seed entropy reproducing library and surrogate
            draws.
        params: Provenance dictionary of resolved parameters.
        diagnostics: Valid surrogate counts, skip reasons, and scheme details.
    """

    x_to_y: float
    y_to_x: float
    net: float
    convergence_x_to_y: float
    convergence_y_to_x: float
    net_convergence: float
    library_sizes: np.ndarray
    rho_x_to_y_curve: np.ndarray
    rho_y_to_x_curve: np.ndarray
    rho_x_to_y_std: np.ndarray
    rho_y_to_x_std: np.ndarray
    p_x_to_y: float | None
    p_y_to_x: float | None
    p_convergence_x_to_y: float | None
    p_convergence_y_to_x: float | None
    z_x_to_y: float | None
    z_y_to_x: float | None
    surrogate_x_to_y_mean: float | None
    surrogate_x_to_y_std: float | None
    surrogate_y_to_x_mean: float | None
    surrogate_y_to_x_std: float | None
    embed_dim: int
    delay: int
    theiler_radius: int
    n_trials: int
    n_samples: int
    n_manifold_points: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize result fields into JSON-safe Python types."""
        return {
            "x_to_y": self.x_to_y,
            "y_to_x": self.y_to_x,
            "net": self.net,
            "convergence_x_to_y": self.convergence_x_to_y,
            "convergence_y_to_x": self.convergence_y_to_x,
            "net_convergence": self.net_convergence,
            "library_sizes": self.library_sizes.tolist(),
            "rho_x_to_y_curve": self.rho_x_to_y_curve.tolist(),
            "rho_y_to_x_curve": self.rho_y_to_x_curve.tolist(),
            "rho_x_to_y_std": self.rho_x_to_y_std.tolist(),
            "rho_y_to_x_std": self.rho_y_to_x_std.tolist(),
            "p_x_to_y": self.p_x_to_y,
            "p_y_to_x": self.p_y_to_x,
            "p_convergence_x_to_y": self.p_convergence_x_to_y,
            "p_convergence_y_to_x": self.p_convergence_y_to_x,
            "z_x_to_y": self.z_x_to_y,
            "z_y_to_x": self.z_y_to_x,
            "surrogate_x_to_y_mean": self.surrogate_x_to_y_mean,
            "surrogate_x_to_y_std": self.surrogate_x_to_y_std,
            "surrogate_y_to_x_mean": self.surrogate_y_to_x_mean,
            "surrogate_y_to_x_std": self.surrogate_y_to_x_std,
            "embed_dim": self.embed_dim,
            "delay": self.delay,
            "theiler_radius": self.theiler_radius,
            "n_trials": self.n_trials,
            "n_samples": self.n_samples,
            "n_manifold_points": self.n_manifold_points,
            "is_degenerate": self.is_degenerate,
            "seed_entropy": self.seed_entropy,
            "params": deepcopy(self.params),
            "diagnostics": deepcopy(self.diagnostics),
        }


def _validate_signal_pair(x: Any, y: Any, func_name: str) -> tuple[np.ndarray, np.ndarray]:
    """Validate matching 1-D or 2-D real finite numeric arrays."""
    out: list[np.ndarray] = []
    for name, raw in (("x", x), ("y", y)):
        if (
            isinstance(raw, (str, bytes, dict, set, frozenset))
            or _contains_masked_element(raw)
            or _is_pandas_like(raw)
            or _contains_bool_element(raw)
        ):
            raise ValueError(
                f"{func_name}: {name} must be a 1-D or 2-D real numeric array; "
                f"got {type(raw).__name__}."
            )
        arr = np.asarray(raw)
        if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
            raise ValueError(f"{func_name}: {name} must be real numeric; got dtype {arr.dtype}.")
        if arr.ndim not in (1, 2):
            raise ValueError(
                f"{func_name}: {name} must be 1-D (n_samples,) or 2-D (n_trials, n_samples); "
                f"got shape {arr.shape}."
            )
        f64 = np.asarray(arr, dtype=np.float64)
        if not np.all(np.isfinite(f64)):
            n_bad = int(np.sum(~np.isfinite(f64)))
            raise ValueError(f"{func_name}: {name} contains {n_bad} non-finite value(s).")
        out.append(f64)
    if out[0].shape != out[1].shape:
        raise ValueError(
            f"{func_name}: x and y must have identical shapes; got {out[0].shape} and {out[1].shape}."
        )
    x_2d = out[0][np.newaxis, :].copy() if out[0].ndim == 1 else out[0].copy()
    y_2d = out[1][np.newaxis, :].copy() if out[1].ndim == 1 else out[1].copy()
    return x_2d, y_2d


def _validate_library_sizes(
    library_sizes: Any,
    *,
    embed_dim: int,
    theiler: int,
    n_total: int,
    func_name: str,
) -> np.ndarray:
    """Resolve and validate strictly increasing library sizes."""
    if library_sizes is None:
        l_min = min(max((embed_dim + 1) + 2 * theiler + 1, n_total // 5), n_total - 1)
        sizes = np.unique(np.linspace(l_min, n_total, _DEFAULT_N_LIB_GRID).round().astype(np.int64))
        if sizes.size < 2:
            sizes = np.array([max(embed_dim + 2, n_total - 1), n_total], dtype=np.int64)
        return sizes

    if (
        isinstance(library_sizes, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(library_sizes)
        or _is_pandas_like(library_sizes)
        or _contains_bool_element(library_sizes)
        or not isinstance(library_sizes, (Sequence, np.ndarray))
    ):
        raise ValueError(
            f"{func_name}: library_sizes must be a 1-D sequence of integers; "
            f"got {type(library_sizes).__name__}."
        )
    raw = np.asarray(library_sizes)
    if raw.ndim != 1 or raw.dtype == np.bool_ or not np.issubdtype(raw.dtype, np.integer):
        raise ValueError(
            f"{func_name}: library_sizes must be a 1-D integer sequence; "
            f"got shape {raw.shape} and dtype {raw.dtype}."
        )
    if raw.size < 2:
        raise ValueError(f"{func_name}: library_sizes must contain at least 2 distinct sizes.")
    min_allowed = embed_dim + 2
    lo_val, hi_val = int(raw.min()), int(raw.max())
    if lo_val < min_allowed or hi_val > n_total:
        raise ValueError(
            f"{func_name}: library_sizes values must lie in [{min_allowed}, {n_total}]; "
            f"got [{lo_val}, {hi_val}]."
        )
    uniq = np.unique(raw.astype(np.int64))
    if uniq.size < 2:
        raise ValueError(f"{func_name}: library_sizes must contain at least 2 distinct sizes.")
    return uniq


def _validate_ccm_inputs(
    x: Any,
    y: Any,
    *,
    embed_dim: Any,
    delay: Any,
    library_sizes: Any,
    n_lib_samples: Any,
    theiler_radius: Any,
    null_method: Any,
    n_surrogates: Any,
    func_name: str,
) -> dict[str, Any]:
    """Validate inputs and hyperparameters for :func:`convergent_cross_mapping`."""
    x_2d, y_2d = _validate_signal_pair(x, y, func_name)
    n_trials, n_samples = int(x_2d.shape[0]), int(x_2d.shape[1])

    e_dim = _check_nonbool_int(embed_dim, "embed_dim", 2, func_name)
    tau = _check_nonbool_int(delay, "delay", 1, func_name)
    n_lib = _check_nonbool_int(n_lib_samples, "n_lib_samples", 1, func_name)
    if theiler_radius is None:
        theiler = tau * (e_dim - 1)
    else:
        theiler = _check_nonbool_int(theiler_radius, "theiler_radius", 0, func_name)

    if not isinstance(null_method, str) or null_method not in _VALID_NULL_METHODS:
        raise ValueError(
            f"{func_name}: null_method must be one of {_VALID_NULL_METHODS}; got {null_method!r}."
        )
    if null_method == "trial_shuffle" and n_trials < 2:
        raise ValueError(
            f"{func_name}: null_method='trial_shuffle' requires 2-D input with n_trials >= 2."
        )
    n_surr = _check_nonbool_int(n_surrogates, "n_surrogates", 0, func_name)

    offset = (e_dim - 1) * tau
    n_per_trial = n_samples - offset
    if n_per_trial < 1:
        raise ValueError(
            f"{func_name}: n_samples={n_samples} is too short for embed_dim={e_dim}, delay={tau} "
            f"(need >= {offset + 1})."
        )
    n_total = n_trials * n_per_trial
    min_total = (e_dim + 1) + 2 * theiler + 2
    if n_total < min_total:
        raise ValueError(
            f"{func_name}: total embedded states ({n_total}) must be >= {min_total} "
            f"for embed_dim={e_dim}, theiler_radius={theiler}."
        )

    lib_arr = _validate_library_sizes(
        library_sizes, embed_dim=e_dim, theiler=theiler, n_total=n_total, func_name=func_name
    )
    return {
        "x_2d": x_2d,
        "y_2d": y_2d,
        "n_trials": n_trials,
        "n_samples": n_samples,
        "n_per_trial": n_per_trial,
        "offset": offset,
        "n_total": n_total,
        "embed_dim": e_dim,
        "delay": tau,
        "theiler_radius": theiler,
        "library_sizes": lib_arr,
        "n_lib_samples": n_lib,
        "null_method": null_method,
        "n_surrogates": n_surr,
    }


def _delay_embed_2d(sig_2d: np.ndarray, embed_dim: int, delay: int) -> np.ndarray:
    """Backward delay-embed each trial independently into ``(n_total, embed_dim)``."""
    n_trials, n_samples = sig_2d.shape
    offset = (embed_dim - 1) * delay
    n_per_trial = n_samples - offset
    cols = [
        sig_2d[:, offset - d * delay : n_samples - d * delay]
        for d in range(embed_dim)
    ]
    return np.stack(cols, axis=-1).reshape(n_trials * n_per_trial, embed_dim)


def _safe_pearson_r(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Centered, scale-invariant Pearson correlation returning ``NaN`` when undefined."""
    if y_true.size < 3 or bool(is_constant(y_true)) or bool(is_constant(y_pred)):
        return math.nan
    xc = y_true - float(np.mean(y_true))
    yc = y_pred - float(np.mean(y_pred))
    sx = float(np.max(np.abs(xc)))
    sy = float(np.max(np.abs(yc)))
    if sx == 0.0 or sy == 0.0:
        return math.nan
    ux = xc / sx
    uy = yc / sy
    denom = math.sqrt(float(np.dot(ux, ux)) * float(np.dot(uy, uy)))
    if denom <= 0.0 or not math.isfinite(denom):
        return math.nan
    return float(np.clip(float(np.dot(ux, uy)) / denom, -1.0, 1.0))


def _build_simplex_weights(
    manifold: np.ndarray,
    trial_ids: np.ndarray,
    time_ids: np.ndarray,
    lib_idx: np.ndarray,
    *,
    embed_dim: int,
    theiler: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute vectorized Theiler-excluded simplex weights for one library subset."""
    n_nb = embed_dim + 1
    lib_size = int(lib_idx.size)
    k_query = min(lib_size, n_nb + 2 * theiler + 1)

    tree = cKDTree(manifold[lib_idx])
    dists, rel_idx = tree.query(manifold, k=k_query)
    if k_query == 1:
        dists = dists[:, np.newaxis]
        rel_idx = rel_idx[:, np.newaxis]
    cand_idx = lib_idx[rel_idx]

    same_trial = trial_ids[cand_idx] == trial_ids[:, np.newaxis]
    within_theiler = np.abs(time_ids[cand_idx] - time_ids[:, np.newaxis]) <= theiler
    valid = ~(same_trial & within_theiler)

    # Pick the first n_nb valid neighbors per query row while preserving distance order.
    cum_valid = np.cumsum(valid, axis=1)
    keep = valid & (cum_valid <= n_nb)
    has_enough = np.sum(keep, axis=1) == n_nb
    valid_q = np.flatnonzero(has_enough)
    if valid_q.size == 0:
        return (
            np.empty(0, dtype=np.int64),
            np.empty((0, n_nb), dtype=np.int64),
            np.empty((0, n_nb), dtype=np.float64),
        )

    keep_sub = keep[valid_q]
    sel_idx = cand_idx[valid_q][keep_sub].reshape(valid_q.size, n_nb)
    sel_d = dists[valid_q][keep_sub].reshape(valid_q.size, n_nb)

    d1 = sel_d[:, 0:1]
    zero_first = (d1[:, 0] == 0.0)
    weights = np.empty_like(sel_d)
    if np.any(zero_first):
        z_mask = sel_d[zero_first] == 0.0
        z_cnt = np.sum(z_mask, axis=1, keepdims=True)
        weights[zero_first] = z_mask / z_cnt
    if np.any(~zero_first):
        pos = ~zero_first
        u = np.exp(-sel_d[pos] / d1[pos])
        weights[pos] = u / np.sum(u, axis=1, keepdims=True)
    return valid_q, sel_idx, weights


def _eval_simplex_weights(
    target_flat: np.ndarray,
    weight_pack: tuple[np.ndarray, np.ndarray, np.ndarray],
) -> float:
    """Evaluate Pearson skill using cached simplex weights on ``target_flat``."""
    valid_q, sel_idx, weights = weight_pack
    if valid_q.size < 3:
        return math.nan
    pred = np.sum(weights * target_flat[sel_idx], axis=1)
    return _safe_pearson_r(target_flat[valid_q], pred)


def _eval_library_curve(
    manifold: np.ndarray,
    target_flat: np.ndarray,
    trial_ids: np.ndarray,
    time_ids: np.ndarray,
    lib_sizes: np.ndarray,
    lib_draws: list[list[np.ndarray]],
    *,
    embed_dim: int,
    theiler: int,
) -> tuple[
    np.ndarray,
    np.ndarray,
    list[tuple[np.ndarray, np.ndarray, np.ndarray]],
    list[tuple[np.ndarray, np.ndarray, np.ndarray]],
]:
    """Evaluate mean/SD skill curve and return cached endpoint simplex weights."""
    n_libs = int(lib_sizes.size)
    curve = np.full(n_libs, np.nan, dtype=np.float64)
    stds = np.full(n_libs, np.nan, dtype=np.float64)
    cache_min: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    cache_max: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []

    for i in range(n_libs):
        vals = []
        for lib_idx in lib_draws[i]:
            wp = _build_simplex_weights(
                manifold, trial_ids, time_ids, lib_idx, embed_dim=embed_dim, theiler=theiler
            )
            vals.append(_eval_simplex_weights(target_flat, wp))
            if i == 0:
                cache_min.append(wp)
            if i == n_libs - 1:
                cache_max.append(wp)
        arr = np.asarray(vals, dtype=np.float64)
        fin = arr[np.isfinite(arr)]
        if fin.size > 0:
            curve[i] = float(np.mean(fin))
            stds[i] = 0.0 if fin.size == 1 else float(np.std(fin, ddof=1))
    return curve, stds, cache_min, cache_max


def _phase_randomize_2d(sig_2d: np.ndarray, gen: np.random.Generator) -> np.ndarray:
    """Theiler et al. (1992) per-trial Fourier phase randomization."""
    n_trials, n_samples = sig_2d.shape
    spec = np.fft.rfft(sig_2d, axis=1)
    n_rfft = int(spec.shape[1])
    hi = n_rfft - 1 if (n_samples % 2 == 0) else n_rfft
    if hi > 1:
        phases = gen.uniform(0.0, 2.0 * math.pi, size=(n_trials, hi - 1))
        spec[:, 1:hi] = spec[:, 1:hi] * np.exp(1j * phases)
    return np.fft.irfft(spec, n=n_samples, axis=1)


def _draw_surrogate_2d(
    sig_2d: np.ndarray, null_method: str, gen: np.random.Generator
) -> np.ndarray:
    """Generate one surrogate copy preserving trial shape."""
    n_trials, n_samples = sig_2d.shape
    if null_method == "phase_randomization":
        return _phase_randomize_2d(sig_2d, gen)
    if null_method == "circular_shift":
        out = np.empty_like(sig_2d)
        shifts = gen.integers(1, n_samples, size=n_trials)
        for r in range(n_trials):
            out[r] = np.roll(sig_2d[r], int(shifts[r]))
        return out
    if null_method == "trial_shuffle":
        return sig_2d[gen.permutation(n_trials)]
    out = np.empty_like(sig_2d)
    for r in range(n_trials):
        out[r] = sig_2d[r, gen.permutation(n_samples)]
    return out


def _score_cached_mean(
    target_flat: np.ndarray,
    packs: list[tuple[np.ndarray, np.ndarray, np.ndarray]],
) -> float:
    vals = [_eval_simplex_weights(target_flat, wp) for wp in packs]
    arr = np.asarray(vals, dtype=np.float64)
    fin = arr[np.isfinite(arr)]
    return float(np.mean(fin)) if fin.size > 0 else math.nan


def _summarize_null_right(
    obs: float, draws: np.ndarray
) -> tuple[float | None, float | None, float | None, float | None, int]:
    """Return right-tailed ``(p_val, z_val, mean, std, n_valid)``."""
    fin = draws[np.isfinite(draws)]
    n_valid = int(fin.size)
    if n_valid == 0 or not math.isfinite(obs):
        return None, None, None, None, n_valid
    mu = float(np.mean(fin))
    if n_valid >= 2 and not is_constant(fin):
        sd = float(np.std(fin, ddof=1))
        z_val = float((obs - mu) / sd) if sd > 0.0 else math.nan
    else:
        sd = math.nan
        z_val = math.nan
    cnt = _count_at_least_as_extreme(fin, obs, "greater")
    p_val = float(_p_from_count(cnt, n_valid, "greater"))
    return p_val, z_val, mu, sd, n_valid


def _run_ccm_surrogates(
    *,
    x_s: np.ndarray,
    y_s: np.ndarray,
    offset: int,
    null_method: str,
    n_surr: int,
    xy_min_packs: list[tuple[np.ndarray, np.ndarray, np.ndarray]],
    xy_max_packs: list[tuple[np.ndarray, np.ndarray, np.ndarray]],
    yx_min_packs: list[tuple[np.ndarray, np.ndarray, np.ndarray]],
    yx_max_packs: list[tuple[np.ndarray, np.ndarray, np.ndarray]],
    obs_xy: float,
    obs_yx: float,
    obs_cxy: float,
    obs_cyx: float,
    gen: np.random.Generator,
) -> dict[str, Any]:
    """Run exact cached-weight surrogates for both directions and convergence."""
    empty = {
        "p_x_to_y": None,
        "p_y_to_x": None,
        "p_convergence_x_to_y": None,
        "p_convergence_y_to_x": None,
        "z_x_to_y": None,
        "z_y_to_x": None,
        "surrogate_x_to_y_mean": None,
        "surrogate_x_to_y_std": None,
        "surrogate_y_to_x_mean": None,
        "surrogate_y_to_x_std": None,
        "n_valid_surrogates_xy": 0,
        "n_valid_surrogates_yx": 0,
    }
    if n_surr <= 0 or (not math.isfinite(obs_xy) and not math.isfinite(obs_yx)):
        return empty

    s_xy = np.full(n_surr, np.nan, dtype=np.float64)
    s_yx = np.full(n_surr, np.nan, dtype=np.float64)
    s_cxy = np.full(n_surr, np.nan, dtype=np.float64)
    s_cyx = np.full(n_surr, np.nan, dtype=np.float64)

    for b in range(n_surr):
        xs_flat = _draw_surrogate_2d(x_s, null_method, gen)[:, offset:].ravel()
        ys_flat = _draw_surrogate_2d(y_s, null_method, gen)[:, offset:].ravel()
        xy_lo = _score_cached_mean(xs_flat, xy_min_packs)
        xy_hi = _score_cached_mean(xs_flat, xy_max_packs)
        yx_lo = _score_cached_mean(ys_flat, yx_min_packs)
        yx_hi = _score_cached_mean(ys_flat, yx_max_packs)
        s_xy[b] = xy_hi
        s_yx[b] = yx_hi
        s_cxy[b] = xy_hi - xy_lo
        s_cyx[b] = yx_hi - yx_lo

    p_xy, z_xy, mu_xy, sd_xy, n_xy = _summarize_null_right(obs_xy, s_xy)
    p_yx, z_yx, mu_yx, sd_yx, n_yx = _summarize_null_right(obs_yx, s_yx)
    p_cxy, _, _, _, _ = _summarize_null_right(obs_cxy, s_cxy)
    p_cyx, _, _, _, _ = _summarize_null_right(obs_cyx, s_cyx)
    return {
        "p_x_to_y": p_xy,
        "p_y_to_x": p_yx,
        "p_convergence_x_to_y": p_cxy,
        "p_convergence_y_to_x": p_cyx,
        "z_x_to_y": z_xy,
        "z_y_to_x": z_yx,
        "surrogate_x_to_y_mean": mu_xy,
        "surrogate_x_to_y_std": sd_xy,
        "surrogate_y_to_x_mean": mu_yx,
        "surrogate_y_to_x_std": sd_yx,
        "n_valid_surrogates_xy": n_xy,
        "n_valid_surrogates_yx": n_yx,
    }


def _degenerate_ccm_result(
    cfg: dict[str, Any], *, seed_entropy: int, checked_class: str | None
) -> dict[str, Any]:
    lib_sizes = cfg["library_sizes"]
    n_libs = int(lib_sizes.size)
    return {
        "x_to_y": math.nan,
        "y_to_x": math.nan,
        "net": math.nan,
        "convergence_x_to_y": math.nan,
        "convergence_y_to_x": math.nan,
        "net_convergence": math.nan,
        "library_sizes": lib_sizes,
        "rho_x_to_y_curve": np.full(n_libs, np.nan, dtype=np.float64),
        "rho_y_to_x_curve": np.full(n_libs, np.nan, dtype=np.float64),
        "rho_x_to_y_std": np.full(n_libs, np.nan, dtype=np.float64),
        "rho_y_to_x_std": np.full(n_libs, np.nan, dtype=np.float64),
        "p_x_to_y": None,
        "p_y_to_x": None,
        "p_convergence_x_to_y": None,
        "p_convergence_y_to_x": None,
        "z_x_to_y": None,
        "z_y_to_x": None,
        "surrogate_x_to_y_mean": None,
        "surrogate_x_to_y_std": None,
        "surrogate_y_to_x_mean": None,
        "surrogate_y_to_x_std": None,
        "embed_dim": int(cfg["embed_dim"]),
        "delay": int(cfg["delay"]),
        "theiler_radius": int(cfg["theiler_radius"]),
        "n_trials": int(cfg["n_trials"]),
        "n_samples": int(cfg["n_samples"]),
        "n_manifold_points": int(cfg["n_total"]),
        "is_degenerate": True,
        "seed_entropy": int(seed_entropy),
        "params": {
            "embed_dim": int(cfg["embed_dim"]),
            "delay": int(cfg["delay"]),
            "library_sizes": lib_sizes.tolist(),
            "n_lib_samples": int(cfg["n_lib_samples"]),
            "theiler_radius": int(cfg["theiler_radius"]),
            "null_method": str(cfg["null_method"]),
            "n_surrogates": int(cfg["n_surrogates"]),
            "surrogate_scheme": str(cfg["null_method"]),
            "signal_class": checked_class,
        },
        "diagnostics": {
            "reason": "constant_signal",
            "n_valid_surrogates_xy": 0,
            "n_valid_surrogates_yx": 0,
            "cached_manifold_surrogates": False,
        },
    }


def _compute_ccm(
    cfg: dict[str, Any],
    *,
    gen: np.random.Generator,
    seed_entropy: int,
    checked_class: str | None,
) -> dict[str, Any]:
    """Run simplex CCM curves and cached-weight surrogate inference."""
    x_pack = _safe_scale_params(cfg["x_2d"].ravel())
    y_pack = _safe_scale_params(cfg["y_2d"].ravel())
    if x_pack is None or y_pack is None:
        return _degenerate_ccm_result(cfg, seed_entropy=seed_entropy, checked_class=checked_class)

    n_trials = int(cfg["n_trials"])
    n_samples = int(cfg["n_samples"])
    n_per_trial = int(cfg["n_per_trial"])
    offset = int(cfg["offset"])
    n_total = int(cfg["n_total"])
    e_dim = int(cfg["embed_dim"])
    tau = int(cfg["delay"])
    theiler = int(cfg["theiler_radius"])
    lib_sizes = cfg["library_sizes"]
    n_lib_samples = int(cfg["n_lib_samples"])

    x_s = x_pack[0].reshape(n_trials, n_samples)
    y_s = y_pack[0].reshape(n_trials, n_samples)
    mx = _delay_embed_2d(x_s, e_dim, tau)
    my = _delay_embed_2d(y_s, e_dim, tau)
    x_target = x_s[:, offset:].ravel()
    y_target = y_s[:, offset:].ravel()

    trial_ids = np.repeat(np.arange(n_trials, dtype=np.int64), n_per_trial)
    time_ids = np.tile(np.arange(n_per_trial, dtype=np.int64), n_trials)
    all_idx = np.arange(n_total, dtype=np.int64)

    lib_draws: list[list[np.ndarray]] = []
    for lib_l in lib_sizes:
        li = int(lib_l)
        if li == n_total:
            lib_draws.append([all_idx])
        else:
            lib_draws.append(
                [gen.choice(n_total, size=li, replace=False) for _ in range(n_lib_samples)]
            )

    c_xy, s_xy, xy_min_p, xy_max_p = _eval_library_curve(
        my, x_target, trial_ids, time_ids, lib_sizes, lib_draws, embed_dim=e_dim, theiler=theiler
    )
    c_yx, s_yx, yx_min_p, yx_max_p = _eval_library_curve(
        mx, y_target, trial_ids, time_ids, lib_sizes, lib_draws, embed_dim=e_dim, theiler=theiler
    )

    x_to_y = float(c_xy[-1])
    y_to_x = float(c_yx[-1])
    net = float(x_to_y - y_to_x) if (math.isfinite(x_to_y) and math.isfinite(y_to_x)) else math.nan
    conv_xy = float(c_xy[-1] - c_xy[0]) if (math.isfinite(c_xy[-1]) and math.isfinite(c_xy[0])) else math.nan
    conv_yx = float(c_yx[-1] - c_yx[0]) if (math.isfinite(c_yx[-1]) and math.isfinite(c_yx[0])) else math.nan
    net_conv = float(conv_xy - conv_yx) if (math.isfinite(conv_xy) and math.isfinite(conv_yx)) else math.nan

    surr = _run_ccm_surrogates(
        x_s=x_s,
        y_s=y_s,
        offset=offset,
        null_method=str(cfg["null_method"]),
        n_surr=int(cfg["n_surrogates"]),
        xy_min_packs=xy_min_p,
        xy_max_packs=xy_max_p,
        yx_min_packs=yx_min_p,
        yx_max_packs=yx_max_p,
        obs_xy=x_to_y,
        obs_yx=y_to_x,
        obs_cxy=conv_xy,
        obs_cyx=conv_yx,
        gen=gen,
    )

    return {
        "x_to_y": x_to_y,
        "y_to_x": y_to_x,
        "net": net,
        "convergence_x_to_y": conv_xy,
        "convergence_y_to_x": conv_yx,
        "net_convergence": net_conv,
        "library_sizes": lib_sizes,
        "rho_x_to_y_curve": c_xy,
        "rho_y_to_x_curve": c_yx,
        "rho_x_to_y_std": s_xy,
        "rho_y_to_x_std": s_yx,
        "p_x_to_y": surr["p_x_to_y"],
        "p_y_to_x": surr["p_y_to_x"],
        "p_convergence_x_to_y": surr["p_convergence_x_to_y"],
        "p_convergence_y_to_x": surr["p_convergence_y_to_x"],
        "z_x_to_y": surr["z_x_to_y"],
        "z_y_to_x": surr["z_y_to_x"],
        "surrogate_x_to_y_mean": surr["surrogate_x_to_y_mean"],
        "surrogate_x_to_y_std": surr["surrogate_x_to_y_std"],
        "surrogate_y_to_x_mean": surr["surrogate_y_to_x_mean"],
        "surrogate_y_to_x_std": surr["surrogate_y_to_x_std"],
        "embed_dim": e_dim,
        "delay": tau,
        "theiler_radius": theiler,
        "n_trials": n_trials,
        "n_samples": n_samples,
        "n_manifold_points": n_total,
        "is_degenerate": False,
        "seed_entropy": int(seed_entropy),
        "params": {
            "embed_dim": e_dim,
            "delay": tau,
            "library_sizes": lib_sizes.tolist(),
            "n_lib_samples": n_lib_samples,
            "theiler_radius": theiler,
            "null_method": str(cfg["null_method"]),
            "n_surrogates": int(cfg["n_surrogates"]),
            "surrogate_scheme": str(cfg["null_method"]),
            "signal_class": checked_class,
        },
        "diagnostics": {
            "reason": None,
            "n_valid_surrogates_xy": int(surr["n_valid_surrogates_xy"]),
            "n_valid_surrogates_yx": int(surr["n_valid_surrogates_yx"]),
            "cached_manifold_surrogates": bool(int(cfg["n_surrogates"]) > 0),
        },
    }


def convergent_cross_mapping(
    x: Any,
    y: Any,
    *,
    embed_dim: int = 3,
    delay: int = 1,
    library_sizes: Sequence[int] | np.ndarray | None = None,
    n_lib_samples: int = 20,
    theiler_radius: int | None = None,
    null_method: str,
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> CCMResult:
    """Estimate nonlinear directional coupling via Convergent Cross Mapping (CCM).

    Reconstructs delay-coordinate shadow manifolds ``M_X`` and ``M_Y`` (Takens,
    1981) within each trial (never straddling trial boundaries) and evaluates
    simplex-weighted nearest-neighbor cross-mapping skill across increasing
    library sizes (Sugihara et al., 2012). Follows the ``jnwb.connectivity``
    direction convention: ``x_to_y = rho(X, X_hat | M_Y)`` tests ``X -> Y``,
    and ``y_to_x = rho(Y, Y_hat | M_X)`` tests ``Y -> X``.

    Departures from Sugihara et al. (2012): library subsets are drawn uniformly
    without replacement across pooled valid embedded states rather than
    contiguous time windows; the default Theiler window is
    ``delay * (embed_dim - 1)`` (``theiler_radius=0`` still applies
    leave-one-out self-exclusion of the query point itself); and surrogate
    nulls reuse the cached simplex weights of ``M_Y`` (against surrogates of
    ``X``) and ``M_X`` (against surrogates of ``Y``), which is mathematically
    identical to recomputing cross-mapping while avoiding repeated k-d tree
    builds. Note that strong generalized synchrony or shared unobserved
    confounders can inflate both directions and convergence, and the four
    returned surrogate p-values (``p_x_to_y``, ``p_y_to_x``,
    ``p_convergence_x_to_y``, ``p_convergence_y_to_x``) are uncorrected across
    those four tests.

    Args:
        x: Real finite 1-D ``(n_samples,)`` or 2-D ``(n_trials, n_samples)``
            time series.
        y: Real finite array with identical shape to ``x``.
        embed_dim: Delay-embedding dimension ``E >= 2``.
        delay: Embedding lag step ``tau >= 1`` in samples.
        library_sizes: Optional 1-D integer sequence of library sizes in
            ``[embed_dim + 2, n_manifold_points]`` (sorted and deduplicated;
            at least ``2`` distinct values). ``None`` selects up to ``5`` evenly
            spaced sizes ending at ``n_manifold_points``.
        n_lib_samples: Number of without-replacement library draws per size
            ``L < n_manifold_points`` (``>= 1``).
        theiler_radius: Same-trial temporal exclusion radius in samples
            (``>= 0``). ``None`` uses ``delay * (embed_dim - 1)``.
        null_method: Required keyword-only surrogate scheme:
            ``"phase_randomization"`` (Theiler et al., 1992),
            ``"circular_shift"``, ``"trial_shuffle"`` (requires
            ``n_trials >= 2``), or ``"time_shuffle"``.
        n_surrogates: Required keyword-only non-negative integer number of
            surrogate draws (``0`` skips).
        rng: Random seed, ``np.random.Generator``, or ``None``.
        signal_class: Optional modality tag (one class or matching 2-tuple;
            see ``SIGNAL_CLASSES``).

    Returns:
        :class:`CCMResult` supporting attribute access, mapping access, and
        ``.to_dict()``.

    Raises:
        TypeError: If ``null_method`` or ``n_surrogates`` is omitted, or
            ``rng`` is invalid.
        ValueError: If ``x``/``y`` are non-numeric, boolean, complex, masked,
            pandas objects, non-finite, wrong rank, shape-mismatched, or too
            short; or if any hyperparameter or ``signal_class`` is invalid.

    References:
        Sugihara, G., May, R., Ye, H., Hsieh, C.-h., Deyle, E., Fogarty, M.,
        & Munch, S. (2012). Detecting causality in complex ecosystems. Science,
        338(6106), 496-500. doi:10.1126/science.1227079

        Takens, F. (1981). Detecting strange attractors in turbulence. In
        Dynamical Systems and Turbulence, Warwick 1980 (Lecture Notes in
        Mathematics, Vol. 898, pp. 366-381). Springer. doi:10.1007/BFb0091924

        Theiler, J., Eubank, S., Longtin, A., Galdrikian, B., & Farmer, J. D.
        (1992). Testing for nonlinearity in time series: the method of
        surrogate data. Physica D: Nonlinear Phenomena, 58(1-4), 77-94.
        doi:10.1016/0167-2789(92)90102-S

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. Statistical Applications in Genetics and Molecular Biology,
        9(1). doi:10.2202/1544-6115.1585
    """
    func_name = "convergent_cross_mapping"
    _check_signal_class(func_name, signal_class, 2)
    checked_class = None if signal_class is _OMITTED else signal_class
    cfg = _validate_ccm_inputs(
        x,
        y,
        embed_dim=embed_dim,
        delay=delay,
        library_sizes=library_sizes,
        n_lib_samples=n_lib_samples,
        theiler_radius=theiler_radius,
        null_method=null_method,
        n_surrogates=n_surrogates,
        func_name=func_name,
    )
    gen, seed_entropy = recorded_rng(rng, func_name)
    out = _compute_ccm(cfg, gen=gen, seed_entropy=seed_entropy, checked_class=checked_class)
    out["params"]["surrogate_seed_entropy"] = int(seed_entropy)
    return CCMResult(**out)
