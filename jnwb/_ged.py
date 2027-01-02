"""Generalized Eigendecomposition (GED) for neural contrast enhancement.

Implements two-matrix generalized eigendecomposition maximizing the Rayleigh
quotient between a signal covariance matrix ``C_S`` and a reference covariance
matrix ``C_R`` (Cohen, 2022), paired with Haufe et al. (2014) forward activation
patterns and optional trial-label permutation nulls via parallel sufficient
statistics (Phipson & Smyth, 2010).

References
----------
Cohen, M. X. (2022). A tutorial on generalized eigendecomposition for denoising,
contrast enhancement, and dimension reduction in multichannel electrophysiology.
NeuroImage, 247, 118809.
https://doi.org/10.1016/j.neuroimage.2021.118809

Haufe, S., Meinecke, F., Görgen, K., Dähne, S., Haynes, J.-D., Blankertz, B., &
Bießmann, F. (2014). On the interpretation of weight vectors of linear models in
multivariate neuroimaging. NeuroImage, 87, 96-110.
https://doi.org/10.1016/j.neuroimage.2013.10.067

Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be zero:
calculating exact p-values when permutations are randomly drawn. Statistical
Applications in Genetics and Molecular Biology, 9(1), Article 39.
https://doi.org/10.2202/1544-6115.1585
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.linalg import eigh

from ._dictlike import DictAccessMixin
from ._rng import recorded_rng
from ._units import _OMITTED, _check_signal_class
from .permutation import _p_from_count, _tie_width
from .spectral._bursts import _to_finite_float
from .spectral._gp import _contains_bool_element

_MIN_CHANNELS = 2
_MIN_POOLED_SAMPLES = 2
_DUST_EPS_FACTOR = 16.0
_EVAL_ZERO_REL = 1e-24


def _is_exact_int(val: Any) -> bool:
    return not isinstance(val, (bool, np.bool_)) and isinstance(val, (int, np.integer))


def _validate_strict_bool(val: Any, name: str, func_name: str) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, np.bool_):
        raise ValueError(f"{func_name}: {name} must be a Python bool, not numpy.bool_.")  # noqa: TRY004
    raise ValueError(f"{func_name}: {name} must be a bool; got {type(val).__name__}.")


def _validate_ged_array(arr_in: Any, label: str, func_name: str) -> tuple[np.ndarray, bool]:
    if isinstance(arr_in, (str, bytes, dict, set, frozenset)) or np.ma.isMaskedArray(arr_in):
        raise ValueError(f"{func_name}: {label} must be a regular 2-D or 3-D real numeric array.")
    if _contains_bool_element(arr_in):
        raise ValueError(f"{func_name}: {label} must be real numeric, not boolean.")
    try:
        raw = np.asarray(arr_in)
    except ValueError as exc:
        raise ValueError(f"{func_name}: {label} must be a regular 2-D or 3-D numeric array.") from exc
    if raw.dtype == np.bool_ or np.iscomplexobj(raw) or not np.issubdtype(raw.dtype, np.number):
        raise ValueError(f"{func_name}: {label} must be real numeric; got dtype {raw.dtype}.")
    if raw.ndim not in (2, 3):
        raise ValueError(
            f"{func_name}: {label} must be 2-D (n_channels, n_samples) or "
            f"3-D (n_trials, n_channels, n_times); got shape {raw.shape}."
        )
    arr = np.asarray(raw, dtype=np.float64)
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{func_name}: {label} contains non-finite values.")
    is_2d = raw.ndim == 2
    arr_3d = arr[np.newaxis, :, :] if is_2d else arr
    n_trials, n_ch, n_times = arr_3d.shape
    if n_trials < 1 or n_times < 1:
        raise ValueError(f"{func_name}: {label} must be non-empty; got shape {raw.shape}.")
    if n_ch < _MIN_CHANNELS:
        raise ValueError(
            f"{func_name}: {label} must have at least {_MIN_CHANNELS} channels; got shape {raw.shape}."
        )
    if n_trials * n_times < _MIN_POOLED_SAMPLES:
        raise ValueError(
            f"{func_name}: {label} must contain at least {_MIN_POOLED_SAMPLES} pooled samples; "
            f"got shape {raw.shape}."
        )
    return arr_3d, is_2d


def _center_unit_channels(arr_3d: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Safely remove per-channel condition mean at per-channel max-abs scale.

    Returns ``(unit_centered, log_ac, active_mask)`` where ``unit_centered`` has
    entries in ``[-1, 1]`` for active channels and ``0.0`` for constant/dust channels.
    """
    n_trials, n_ch, n_times = arr_3d.shape
    ch_flat = arr_3d.transpose(1, 0, 2).reshape(n_ch, n_trials * n_times)
    pre_max = np.max(np.abs(ch_flat), axis=1)
    active = pre_max > 0.0
    unit = np.zeros_like(ch_flat, dtype=np.float64)
    log_ac = np.full(n_ch, -np.inf, dtype=np.float64)
    if np.any(active):
        scaled = ch_flat[active] / pre_max[active, np.newaxis]
        scaled -= np.mean(scaled, axis=1, keepdims=True)
        post_max = np.max(np.abs(scaled), axis=1)
        dust_floor = _DUST_EPS_FACTOR * np.finfo(np.float64).eps
        keep_local = post_max > dust_floor
        if np.any(keep_local):
            active_idx = np.flatnonzero(active)[keep_local]
            log_ac[active_idx] = np.log(pre_max[active_idx]) + np.log(post_max[keep_local])
            unit[active_idx] = scaled[keep_local] / post_max[keep_local, np.newaxis]
    keep = np.isfinite(log_ac)
    out = unit.reshape(n_ch, n_trials, n_times).transpose(1, 0, 2).copy()
    return out, log_ac, keep


def _joint_scale(
    sig_3d: np.ndarray,
    ref_3d: np.ndarray,
    center: bool,
) -> tuple[np.ndarray, np.ndarray, float, bool]:
    """Scale ``signal`` and ``reference`` jointly with a single ``max_log_ac``."""
    if center:
        u_s, log_s, keep_s = _center_unit_channels(sig_3d)
        u_r, log_r, keep_r = _center_unit_channels(ref_3d)
        if not np.any(keep_s) or not np.any(keep_r):
            return (
                np.zeros_like(sig_3d, dtype=np.float64),
                np.zeros_like(ref_3d, dtype=np.float64),
                0.0,
                True,
            )
        max_log_ac = float(max(np.max(log_s[keep_s]), np.max(log_r[keep_r])))
        n_ch = sig_3d.shape[1]
        out_s = np.zeros_like(u_s, dtype=np.float64)
        out_r = np.zeros_like(u_r, dtype=np.float64)
        with np.errstate(under="ignore"):
            scale_s = np.zeros(n_ch, dtype=np.float64)
            scale_s[keep_s] = np.exp(log_s[keep_s] - max_log_ac)
            scale_r = np.zeros(n_ch, dtype=np.float64)
            scale_r[keep_r] = np.exp(log_r[keep_r] - max_log_ac)
        out_s = u_s * scale_s[np.newaxis, :, np.newaxis]
        out_r = u_r * scale_r[np.newaxis, :, np.newaxis]
        return out_s, out_r, max_log_ac, False

    max_s = float(np.max(np.abs(sig_3d)))
    max_r = float(np.max(np.abs(ref_3d)))
    if max_s <= 0.0 or max_r <= 0.0:
        return (
            np.zeros_like(sig_3d, dtype=np.float64),
            np.zeros_like(ref_3d, dtype=np.float64),
            0.0,
            True,
        )
    log_s_val = float(np.log(max_s))
    log_r_val = float(np.log(max_r))
    max_log_ac = max(log_s_val, log_r_val)
    with np.errstate(under="ignore"):
        rel_s = float(np.exp(log_s_val - max_log_ac))
        rel_r = float(np.exp(log_r_val - max_log_ac))
    out_s = (sig_3d / max_s) * rel_s
    out_r = (ref_3d / max_r) * rel_r
    return out_s, out_r, max_log_ac, False


def _rescale_array_log(arr: np.ndarray, log_factor: float) -> np.ndarray:
    """Multiply finite entries by ``exp(log_factor)`` without ``0 * inf`` NaN warnings."""
    out = np.zeros_like(arr, dtype=np.float64)
    bad = ~np.isfinite(arr)
    if np.any(bad):
        out[bad] = np.nan
    nz = np.isfinite(arr) & (arr != 0.0)
    if np.any(nz):
        vals = arr[nz]
        signs = np.sign(vals)
        with np.errstate(over="ignore", under="ignore"):
            mags = np.exp(np.log(np.abs(vals)) + log_factor)
        out[nz] = signs * mags
    return out


def _solve_ged_pair(
    cs: np.ndarray,
    cr: np.ndarray,
    rank_tol: float,
    reg: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, int, bool]:
    """Solve ``C_S W = C_R_reg W diag(evals)`` with rank-reduced whitening.

    Returns ``(evals_desc, W_full, cr_reg, eff_rank, is_degenerate)``.
    """
    n_ch = cs.shape[0]
    cs_sym = 0.5 * (cs + cs.T)
    cr_sym = 0.5 * (cr + cr.T)
    if reg > 0.0:
        scale_tr = float(np.trace(cr_sym)) / float(n_ch)
        cr_reg = (1.0 - reg) * cr_sym + reg * scale_tr * np.eye(n_ch, dtype=np.float64)
    else:
        cr_reg = cr_sym

    if not (np.all(np.isfinite(cs_sym)) and np.all(np.isfinite(cr_reg))):
        return np.empty(0, dtype=np.float64), np.empty((n_ch, 0), dtype=np.float64), cr_reg, 0, True

    evals_r, evecs_r = eigh(cr_reg)
    max_ev_r = float(np.max(evals_r)) if evals_r.size else 0.0
    max_diag_s = float(np.max(np.diag(cs_sym))) if cs_sym.size else 0.0
    if max_ev_r <= _EVAL_ZERO_REL * max(1.0, max_diag_s) or max_diag_s <= _EVAL_ZERO_REL * max(1.0, max_ev_r):
        return np.empty(0, dtype=np.float64), np.empty((n_ch, 0), dtype=np.float64), cr_reg, 0, True

    keep_r = evals_r > rank_tol * max_ev_r
    eff_rank = int(np.count_nonzero(keep_r))
    if eff_rank < 1:
        return np.empty(0, dtype=np.float64), np.empty((n_ch, 0), dtype=np.float64), cr_reg, 0, True

    M = evecs_r[:, keep_r] / np.sqrt(evals_r[keep_r])[np.newaxis, :]
    S_red = M.T @ cs_sym @ M
    S_red = 0.5 * (S_red + S_red.T)
    if not np.all(np.isfinite(S_red)):
        return np.empty(0, dtype=np.float64), np.empty((n_ch, 0), dtype=np.float64), cr_reg, 0, True

    evals_s, vecs_s = eigh(S_red)
    order_desc = np.argsort(evals_s)[::-1]
    evals_s = np.maximum(evals_s[order_desc], 0.0)
    vecs_s = vecs_s[:, order_desc]
    if evals_s.size == 0 or float(evals_s[0]) <= _EVAL_ZERO_REL:
        return np.empty(0, dtype=np.float64), np.empty((n_ch, 0), dtype=np.float64), cr_reg, 0, True
    W_full = M @ vecs_s
    if not (np.all(np.isfinite(evals_s)) and np.all(np.isfinite(W_full))):
        return np.empty(0, dtype=np.float64), np.empty((n_ch, 0), dtype=np.float64), cr_reg, 0, True
    return evals_s, W_full, cr_reg, eff_rank, False


def _empty_ged_result(
    n_ch: int,
    n_trials_s: int,
    n_times_s: int,
    n_trials_r: int,
    n_times_r: int,
    is_2d: bool,
    seed_entropy: int,
    params: dict[str, Any],
) -> GEDResult:
    src_s_shape = (0, n_times_s) if is_2d else (n_trials_s, 0, n_times_s)
    src_r_shape = (0, n_times_r) if is_2d else (n_trials_r, 0, n_times_r)
    return GEDResult(
        filters=np.empty((n_ch, 0), dtype=np.float64),
        patterns=np.empty((n_ch, 0), dtype=np.float64),
        eigenvalues=np.empty(0, dtype=np.float64),
        csp_eigenvalues=np.empty(0, dtype=np.float64),
        variance_explained=np.empty(0, dtype=np.float64),
        sources_signal=np.empty(src_s_shape, dtype=np.float64),
        sources_reference=np.empty(src_r_shape, dtype=np.float64),
        p_values=None,
        surrogate_max_eigenvalue_mean=float("nan"),
        surrogate_max_eigenvalue_std=float("nan"),
        effective_rank=0,
        n_channels=int(n_ch),
        n_components=0,
        is_degenerate=True,
        seed_entropy=int(seed_entropy),
        params=params,
    )


def _trial_perm_pvalues(
    sig_norm: np.ndarray,
    ref_norm: np.ndarray,
    evals_k: np.ndarray,
    rank_tol: float,
    reg: float,
    center: bool,
    n_surrogates: int,
    gen: np.random.Generator,
) -> tuple[np.ndarray, float, float]:
    """Trial-label permutation max-eigenvalue null via parallel sufficient statistics.

    Uses direct subset indexing (never subtracting from pooled sums) and Chan/Welford
    parallel scatter combination for ``center=True`` to prevent catastrophic
    cancellation under extreme SNR contrasts or large per-trial DC offsets.
    """
    n_trials_s, n_ch, n_times_s = sig_norm.shape
    n_trials_r, _, n_times_r = ref_norm.shape
    n_total = n_trials_s + n_trials_r

    n_per_trial = np.empty(n_total, dtype=np.float64)
    mu_per_trial = np.empty((n_total, n_ch), dtype=np.float64)
    sc_per_trial = np.empty((n_total, n_ch, n_ch), dtype=np.float64)

    for idx in range(n_trials_s):
        x = sig_norm[idx]
        n_t = float(n_times_s)
        n_per_trial[idx] = n_t
        if center:
            mu_t = np.mean(x, axis=1)
            xc = x - mu_t[:, np.newaxis]
            mu_per_trial[idx] = mu_t
            sc_per_trial[idx] = xc @ xc.T
        else:
            mu_per_trial[idx] = 0.0
            sc_per_trial[idx] = x @ x.T
    for idx in range(n_trials_r):
        j = n_trials_s + idx
        x = ref_norm[idx]
        n_t = float(n_times_r)
        n_per_trial[j] = n_t
        if center:
            mu_t = np.mean(x, axis=1)
            xc = x - mu_t[:, np.newaxis]
            mu_per_trial[j] = mu_t
            sc_per_trial[j] = xc @ xc.T
        else:
            mu_per_trial[j] = 0.0
            sc_per_trial[j] = x @ x.T

    def _subset_cov(indices: np.ndarray) -> np.ndarray:
        nt = n_per_trial[indices]
        n_sum = float(np.sum(nt))
        sc_sum = np.sum(sc_per_trial[indices], axis=0)
        if not center:
            return sc_sum / n_sum
        mus = mu_per_trial[indices]
        mu_grp = (nt @ mus) / n_sum
        dm = mus - mu_grp[np.newaxis, :]
        between = (dm * nt[:, np.newaxis]).T @ dm
        return (sc_sum + between) / (n_sum - 1.0)

    null_max = np.zeros(n_surrogates, dtype=np.float64)
    for draw in range(n_surrogates):
        perm = gen.permutation(n_total)
        idx_s = perm[:n_trials_s]
        idx_r = perm[n_trials_s:]
        cs_p = _subset_cov(idx_s)
        cr_p = _subset_cov(idx_r)
        ev_p, _, _, _, is_deg_p = _solve_ged_pair(cs_p, cr_p, rank_tol, reg)
        if not is_deg_p and ev_p.size:
            null_max[draw] = float(ev_p[0])
        else:
            # Conservative degeneracy handling: vanished reference covariance -> +inf.
            max_diag_s = float(np.max(np.diag(cs_p))) if cs_p.size else 0.0
            max_diag_r = float(np.max(np.diag(cr_p))) if cr_p.size else 0.0
            if reg == 0.0 and max_diag_r <= _EVAL_ZERO_REL * max(1.0, max_diag_s) and max_diag_s > _EVAL_ZERO_REL:
                null_max[draw] = float("inf")
            else:
                null_max[draw] = 0.0

    p_vals = np.empty(evals_k.size, dtype=np.float64)
    for col in range(evals_k.size):
        obs = float(evals_k[col])
        tol = _tie_width(obs)
        ge_count = int(np.count_nonzero(null_max >= obs - tol))
        p_vals[col] = _p_from_count(ge_count, n_surrogates, "greater")

    finite_null = null_max[np.isfinite(null_max)]
    mean_max = float(np.mean(null_max)) if np.all(np.isfinite(null_max)) else float("inf")
    std_max = (
        float(np.std(finite_null, ddof=1))
        if (np.all(np.isfinite(null_max)) and n_surrogates >= 2)
        else float("nan")
    )
    return p_vals, mean_max, std_max


@dataclass
class GEDResult(DictAccessMixin):
    """Structured result of :func:`jnwb.ged`.

    Attributes:
        filters: Backward spatial filters ``W`` of shape ``(n_channels, k)`` in
            ``1 / (input units)``, satisfying ``W^T C_R_reg W = I_k`` and
            ``W^T C_S W = diag(eigenvalues)``.
        patterns: Haufe forward activation patterns
            ``A = C_S W diag(1 / eigenvalues)`` of shape ``(n_channels, k)`` in
            ``input units`` (interpret these, not ``filters``, for spatial or
            laminar source localization).
        eigenvalues: Descending generalized eigenvalues of shape ``(k,)``
            (signal-to-reference variance ratios, or second-moment ratios when
            ``center=False``).
        csp_eigenvalues: Common Spatial Patterns normalized ratios
            ``eigenvalues / (1 + eigenvalues)`` in ``[0, 1]`` (saturating to
            ``1.0`` in ``float64`` above ``~1e16``).
        variance_explained: Share of total generalized eigenvalue sum carried by
            each returned component, ``eigenvalues / sum(all_eigenvalues)``.
        sources_signal: Projected signal time series ``W^T X_S_centered`` when
            ``center=True`` (or ``W^T X_S`` when ``center=False``) of shape
            ``(k, n_times_s)`` (2-D) or ``(n_trials_s, k, n_times_s)`` (3-D).
            ``sources_signal[j]`` has ``ddof=1`` variance ``eigenvalues[j]``
            when ``center=True`` (uncentered mean square when ``center=False``).
        sources_reference: Projected reference time series ``W^T X_R_centered``
            when ``center=True`` (or ``W^T X_R`` when ``center=False``) of shape
            ``(k, n_times_r)`` (2-D) or ``(n_trials_r, k, n_times_r)`` (3-D).
            ``sources_reference[j]`` has unit ``ddof=1`` variance only when
            ``reg == 0`` and ``center=True`` (unit uncentered mean square when
            ``reg == 0`` and ``center=False``; else ``W^T C_R_reg W = I_k``).
        p_values: One-sided (``"greater"``) Phipson-Smyth max-eigenvalue FWER
            permutation p-values of shape ``(k,)`` when ``n_surrogates > 0``,
            else ``None``.
        surrogate_max_eigenvalue_mean: Mean of the null max-eigenvalue
            distribution when ``n_surrogates > 0``, else ``NaN``.
        surrogate_max_eigenvalue_std: Sample SD (``ddof=1``) of the null
            max-eigenvalue distribution when ``n_surrogates >= 2``, else ``NaN``.
        effective_rank: Retained rank of the regularized reference covariance
            matrix ``C_R_reg`` after ``rank_tol`` (``reg > 0`` lifts zero-variance
            or CAR null modes into the retained subspace).
        n_channels: Input channel count.
        n_components: Number of returned components ``k``.
        is_degenerate: ``True`` if either covariance vanished below numerical
            precision or lost rank.
        seed_entropy: Integer entropy reproducing permutations via ``rng=``.
        params: Run parameters including ``surrogate_seed_entropy``.
    """

    filters: np.ndarray
    patterns: np.ndarray
    eigenvalues: np.ndarray
    csp_eigenvalues: np.ndarray
    variance_explained: np.ndarray
    sources_signal: np.ndarray
    sources_reference: np.ndarray
    p_values: np.ndarray | None
    surrogate_max_eigenvalue_mean: float
    surrogate_max_eigenvalue_std: float
    effective_rank: int
    n_channels: int
    n_components: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "filters": np.asarray(self.filters, dtype=np.float64).tolist(),
            "patterns": np.asarray(self.patterns, dtype=np.float64).tolist(),
            "eigenvalues": np.asarray(self.eigenvalues, dtype=np.float64).tolist(),
            "csp_eigenvalues": np.asarray(self.csp_eigenvalues, dtype=np.float64).tolist(),
            "variance_explained": np.asarray(self.variance_explained, dtype=np.float64).tolist(),
            "sources_signal": np.asarray(self.sources_signal, dtype=np.float64).tolist(),
            "sources_reference": np.asarray(self.sources_reference, dtype=np.float64).tolist(),
            "p_values": None if self.p_values is None else np.asarray(self.p_values, dtype=np.float64).tolist(),
            "surrogate_max_eigenvalue_mean": float(self.surrogate_max_eigenvalue_mean),
            "surrogate_max_eigenvalue_std": float(self.surrogate_max_eigenvalue_std),
            "effective_rank": int(self.effective_rank),
            "n_channels": int(self.n_channels),
            "n_components": int(self.n_components),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": deepcopy(self.params),
        }


def ged(
    signal: Any,
    reference: Any,
    *,
    n_components: int | None = None,
    rank_tol: float = 1e-6,
    reg: float = 0.0,
    center: bool = True,
    n_surrogates: int,
    rng: Any = 42,
    signal_class: Any = _OMITTED,
) -> GEDResult:
    """Compute Generalized Eigendecomposition (GED) contrasting two neural datasets.

    Solves the rank-reduced generalized eigenvalue problem
    ``C_S W = C_R_reg W diag(eigenvalues)`` maximizing the Rayleigh quotient
    between the ``signal`` covariance ``C_S`` and the regularized ``reference``
    covariance ``C_R_reg`` (Cohen, 2022), paired with Haufe et al. (2014)
    forward activation patterns ``A = C_S W diag(1 / eigenvalues)`` and optional
    trial-label permutation testing via parallel sufficient statistics
    (Phipson & Smyth, 2010).

    Args:
        signal: 2-D ``(n_channels, n_samples)`` or 3-D
            ``(n_trials_s, n_channels, n_times_s)`` finite real numeric array
            (``n_channels >= 2``, pooled samples ``>= 2``).
        reference: Matching-ndim array with the same ``n_channels``; trial count
            and time length may differ from ``signal``.
        n_components: Optional maximum number of components to return
            (``1 <= n_components <= n_channels``; capped at ``effective_rank``).
        rank_tol: Relative eigenvalue threshold in ``(0, 1)`` for rank-reduced
            whitening of ``C_R_reg`` (handles CAR and duplicate channels).
        reg: Diagonal shrinkage weight in ``[0, 1]`` blending ``C_R`` toward
            ``(trace(C_R) / n_channels) * I``.
        center: Exact Python ``bool``. If ``True``, subtract per-channel
            condition means (covariance contrast, invariant to condition DC
            offsets). If ``False``, use uncentered second-moment matrices
            (captures mean shifts plus covariance changes).
        n_surrogates: Number of trial-label permutations (``0`` skips testing).
            Requires 3-D inputs with ``n_trials_s >= 2`` and ``n_trials_r >= 2``.
        rng: Random seed, ``np.random.Generator``, or ``None`` validated via
            :func:`jnwb._rng.recorded_rng`.
        signal_class: Optional signal class tag validated via
            :func:`jnwb._units._check_signal_class`.

    Returns:
        GEDResult: Structured dataclass supporting attribute and mapping access
        and ``.to_dict()``.

    Raises:
        TypeError: If ``rng`` is not an ``int``, ``Generator``, or ``None``.
        ValueError: On invalid shapes, mismatched ``ndim`` or channel counts,
            boolean/complex/masked/non-finite inputs, invalid hyperparameters,
            or ``n_surrogates > 0`` on 2-D or undersized 3-D inputs.

    Notes:
        - Interpret ``patterns`` (not ``filters``) for spatial or laminar depth
          localization because backward filters combine signal amplification with
          reference-noise suppression (Haufe et al., 2014).
        - ``sources_signal`` and ``sources_reference`` are projected by ``W``
          on condition-centered data when ``center=True`` (or raw scaled data
          when ``center=False``), satisfying ``W^T C_R_reg W = I_k`` and
          ``W^T C_S W = diag(eigenvalues)``. ``sources_signal[j]`` has
          ``ddof=1`` variance ``eigenvalues[j]`` when ``center=True``
          (uncentered mean square when ``center=False``); ``sources_reference[j]``
          has unit variance/mean-square only when ``reg == 0``.
        - When ``n_surrogates > 0``, parallel sufficient statistics are
          algebraically identical to concatenating permuted trials. Under
          ``center=True``, per-condition centering makes the trial-label
          permutation null asymptotically (not strictly finite-sample)
          exchangeable when trial counts are unbalanced with nonzero
          trial-to-trial mean variance; unequal trial durations
          (``n_times_s != n_times_r``) also weight each trial by its own sample
          count and introduce finite-sample dispersion mismatch.
        - All-zero, all-constant, or sub-floor inputs (relative variance
          ``<= 1e-24``) return ``is_degenerate=True`` with empty component
          arrays. Raw ``filters`` and ``patterns`` saturate outside roughly
          ``float64`` exponent bounds while ``eigenvalues`` and projections
          remain exact across ``1e-200 .. +-1.5e308``.

    References:
        Cohen, M. X. (2022). A tutorial on generalized eigendecomposition for
        denoising, contrast enhancement, and dimension reduction in multichannel
        electrophysiology. NeuroImage, 247, 118809.
        doi:10.1016/j.neuroimage.2021.118809

        Haufe, S., Meinecke, F., Görgen, K., Dähne, S., Haynes, J.-D., Blankertz,
        B., & Bießmann, F. (2014). On the interpretation of weight vectors of
        linear models in multivariate neuroimaging. NeuroImage, 87, 96-110.
        doi:10.1016/j.neuroimage.2013.10.067

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
        zero: calculating exact p-values when permutations are randomly drawn.
        Statistical Applications in Genetics and Molecular Biology, 9(1).
        doi:10.2202/1544-6115.1585
    """
    func_name = "ged"
    _check_signal_class(func_name, signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    gen, seed_entropy = recorded_rng(rng, func_name)

    sig_3d, is_2d_s = _validate_ged_array(signal, "signal", func_name)
    ref_3d, is_2d_r = _validate_ged_array(reference, "reference", func_name)
    if is_2d_s != is_2d_r:
        raise ValueError(
            f"{func_name}: signal and reference must have matching ndim; "
            f"got {2 if is_2d_s else 3} and {2 if is_2d_r else 3}."
        )
    is_2d = is_2d_s
    n_trials_s, n_ch, n_times_s = sig_3d.shape
    n_trials_r, n_ch_r, n_times_r = ref_3d.shape
    if n_ch != n_ch_r:
        raise ValueError(
            f"{func_name}: signal and reference must have matching n_channels; got {n_ch} and {n_ch_r}."
        )

    center_flag = _validate_strict_bool(center, "center", func_name)

    n_comp_req: int | None = None
    if n_components is not None:
        if not _is_exact_int(n_components):
            raise ValueError(f"{func_name}: n_components must be an integer; got {n_components!r}.")
        n_comp_req = int(n_components)
        if n_comp_req < 1 or n_comp_req > n_ch:
            raise ValueError(f"{func_name}: n_components must lie in [1, {n_ch}]; got {n_comp_req}.")

    tol_val = _to_finite_float(rank_tol, "rank_tol", func_name)
    if not (0.0 < tol_val < 1.0):
        raise ValueError(f"{func_name}: rank_tol must lie strictly in (0, 1); got {rank_tol!r}.")

    reg_val = _to_finite_float(reg, "reg", func_name)
    if not (0.0 <= reg_val <= 1.0):
        raise ValueError(f"{func_name}: reg must lie in [0, 1]; got {reg!r}.")

    if not _is_exact_int(n_surrogates):
        raise ValueError(f"{func_name}: n_surrogates must be an integer; got {n_surrogates!r}.")
    n_surr = int(n_surrogates)
    if n_surr < 0:
        raise ValueError(f"{func_name}: n_surrogates must be >= 0; got {n_surr}.")
    if n_surr > 0 and (is_2d or n_trials_s < 2 or n_trials_r < 2):
        raise ValueError(
            f"{func_name}: n_surrogates > 0 requires 3-D inputs with at least 2 trials in both "
            f"signal and reference; got is_2d={is_2d}, n_trials_s={n_trials_s}, n_trials_r={n_trials_r}."
        )

    params: dict[str, Any] = {
        "n_components_requested": None if n_comp_req is None else int(n_comp_req),
        "rank_tol": float(tol_val),
        "reg": float(reg_val),
        "center": bool(center_flag),
        "n_surrogates": int(n_surr),
        "exchangeability_scheme": "trial_label",
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": checked_class,
        "input_ndim": 2 if is_2d else 3,
        "n_trials_signal": int(n_trials_s),
        "n_trials_reference": int(n_trials_r),
        "n_times_signal": int(n_times_s),
        "n_times_reference": int(n_times_r),
    }

    sig_norm, ref_norm, max_log_ac, is_flat = _joint_scale(sig_3d, ref_3d, center_flag)
    if is_flat:
        return _empty_ged_result(
            n_ch, n_trials_s, n_times_s, n_trials_r, n_times_r, is_2d, seed_entropy, params
        )

    xs_2d = sig_norm.transpose(1, 0, 2).reshape(n_ch, -1)
    xr_2d = ref_norm.transpose(1, 0, 2).reshape(n_ch, -1)
    dof_s = float(xs_2d.shape[1] - 1) if center_flag else float(xs_2d.shape[1])
    dof_r = float(xr_2d.shape[1] - 1) if center_flag else float(xr_2d.shape[1])
    cs = (xs_2d @ xs_2d.T) / dof_s
    cr = (xr_2d @ xr_2d.T) / dof_r

    evals_all, W_all, _, eff_rank, is_deg = _solve_ged_pair(cs, cr, tol_val, reg_val)
    if is_deg:
        return _empty_ged_result(
            n_ch, n_trials_s, n_times_s, n_trials_r, n_times_r, is_2d, seed_entropy, params
        )

    k = eff_rank if n_comp_req is None else min(n_comp_req, eff_rank)
    evals_k = evals_all[:k].copy()
    W_norm = W_all[:, :k].copy()
    cs_sym = 0.5 * (cs + cs.T)

    A_raw = cs_sym @ W_norm
    A_norm = np.zeros_like(A_raw, dtype=np.float64)
    ev_floor = max(float(np.finfo(np.float64).tiny), 1e-12 * float(evals_k[0]))
    for col in range(k):
        if evals_k[col] > ev_floor:
            A_norm[:, col] = A_raw[:, col] / evals_k[col]
    if not (np.all(np.isfinite(W_norm)) and np.all(np.isfinite(A_norm))):
        return _empty_ged_result(
            n_ch, n_trials_s, n_times_s, n_trials_r, n_times_r, is_2d, seed_entropy, params
        )

    # Deterministic sign convention anchored to largest-magnitude forward pattern entry.
    for col in range(k):
        ref_vec = A_norm[:, col] if np.any(A_norm[:, col] != 0.0) else W_norm[:, col]
        anchor = int(np.argmax(np.abs(ref_vec)))
        if ref_vec[anchor] < 0.0:
            W_norm[:, col] = -W_norm[:, col]
            A_norm[:, col] = -A_norm[:, col]

    csp_evals = evals_k / (1.0 + evals_k)
    if float(evals_all[0]) > 0.0:
        scaled_ev = evals_all / float(evals_all[0])
        var_exp = scaled_ev[:k] / float(np.sum(scaled_ev))
    else:
        var_exp = np.zeros(k, dtype=np.float64)

    src_s_3d = np.einsum("ck,tcn->tkn", W_norm, sig_norm)
    src_r_3d = np.einsum("ck,tcn->tkn", W_norm, ref_norm)
    src_s_out = src_s_3d[0] if is_2d else src_s_3d
    src_r_out = src_r_3d[0] if is_2d else src_r_3d

    filters_out = _rescale_array_log(W_norm, -max_log_ac)
    patterns_out = _rescale_array_log(A_norm, max_log_ac)

    if n_surr > 0:
        p_vals, null_mean, null_std = _trial_perm_pvalues(
            sig_norm, ref_norm, evals_k, tol_val, reg_val, center_flag, n_surr, gen
        )
    else:
        p_vals = None
        null_mean = float("nan")
        null_std = float("nan")

    return GEDResult(
        filters=filters_out,
        patterns=patterns_out,
        eigenvalues=evals_k,
        csp_eigenvalues=csp_evals,
        variance_explained=var_exp,
        sources_signal=src_s_out,
        sources_reference=src_r_out,
        p_values=p_vals,
        surrogate_max_eigenvalue_mean=null_mean,
        surrogate_max_eigenvalue_std=null_std,
        effective_rank=int(eff_rank),
        n_channels=int(n_ch),
        n_components=int(k),
        is_degenerate=False,
        seed_entropy=int(seed_entropy),
        params=params,
    )
