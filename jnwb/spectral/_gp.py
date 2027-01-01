"""Wideband generalized phase and spatial phase-gradient traveling-wave analysis.

Implements wideband generalized phase with negative-instantaneous-frequency
cubic Hermite (PCHIP) interpolation (Davis et al., 2020) and spatial
phase-gradient directionality (PGD), propagation direction, apparent phase
speed, and spatial-shuffle null testing (Rubino, Robbins & Hatsopoulos, 2006).
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.signal import hilbert

from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._units import _OMITTED, _check_signal_class
from ..filtering import bandpass_filter
from ..permutation import _count_at_least_as_extreme, _p_from_count

_TINY = float(np.finfo(np.float64).tiny)
_TWO_PI = 2.0 * np.pi


def _contains_bool_element(obj: Any) -> bool:
    if isinstance(obj, (bool, np.bool_)):
        return True
    if isinstance(obj, np.ndarray):
        if obj.dtype == np.bool_:
            return True
        if obj.dtype == object:
            return any(_contains_bool_element(x) for x in obj.ravel().tolist())
        return False
    if isinstance(obj, (list, tuple)):
        return any(_contains_bool_element(x) for x in obj)
    return False


@dataclass
class GeneralizedPhaseResult(DictAccessMixin):
    """Result of :func:`generalized_phase`.

    Attributes:
        phase: Generalized instantaneous phase in ``[-pi, pi]`` matching the
            input shape ``(n_times,)``, ``(n_channels, n_times)``, or
            ``(n_trials, n_channels, n_times)``.
        amplitude: Instantaneous analytic envelope amplitude in input units,
            same shape as ``phase``.
        inst_freq_hz: Instantaneous frequency in Hz derived from consecutive
            generalized phase differences (last time sample repeats the
            preceding step), same shape as ``phase``.
        neg_freq_mask: Boolean mask marking time samples whose unwrapped phase
            was interpolated or boundary-extrapolated across negative-frequency
            epochs, same shape as ``phase``.
        pgd: Phase gradient directionality in ``[0, 1]`` at each time point
            when spatial positions are provided with sufficient channels,
            shape ``(n_times,)`` or ``(n_trials, n_times)``, else ``None``.
        mean_pgd: Mean ``pgd`` across valid non-trimmed time samples (and
            trials), or ``None`` when spatial wave metrics are unavailable.
        direction: Unit propagation direction vector ``-mean(grad) / ||mean(grad)||``
            pointing along wave travel (``NaN`` where gradient norm vanishes),
            shape ``(n_times, D)`` or ``(n_trials, n_times, D)``, else ``None``.
        speed: Apparent phase speed ``2 * pi * f_mean / ||mean(grad)||`` in
            ``position_unit / s``, where ``f_mean`` is the cross-channel mean
            instantaneous frequency across active (non-flat) channels (``NaN``
            where ``f_mean <= 0`` or gradient norm vanishes), shape
            ``(n_times,)`` or ``(n_trials, n_times)``, else ``None``.
            Physically interpretable only during coherent-wave epochs (high
            ``pgd``); near-zero ``||mean(grad)||`` at low ``pgd`` inflates
            apparent speed.
        median_speed: Median finite apparent phase speed over valid
            non-trimmed samples, or ``None``.
        p_value: One-sided (``"greater"``) Phipson-Smyth spatial-shuffle
            surrogate p-value for ``mean_pgd`` when ``n_surrogates > 0``, else
            ``None``.
        surrogate_pgd_mean: Mean surrogate ``mean_pgd`` when
            ``n_surrogates > 0``, else ``None``.
        surrogate_pgd_std: Sample SD (``ddof=1``; ``NaN`` when ``n_valid < 2``)
            of surrogate ``mean_pgd`` when ``n_surrogates > 0``, else ``None``.
        seed_entropy: Integer entropy reproducing spatial-shuffle surrogates
            when passed back as ``rng=``.
        n_channels: Number of channels (``1`` for 1-D inputs).
        n_times: Number of time samples.
        fs: Sampling frequency in Hz.
        params: Provenance dictionary of resolved parameters.
        diagnostics: Provenance and quality diagnostics: ``neg_freq_fraction``,
            ``residual_neg_freq_fraction``, ``n_edge_extrapolated_samples``,
            ``n_uninterpolated_traces``, ``n_flat_traces``, ``spatial_mode``,
            ``spatial_dim``, ``n_gradient_sites``, ``max_abs_dphi_rad``, and
            ``n_valid_surrogates``.
    """

    phase: np.ndarray
    amplitude: np.ndarray
    inst_freq_hz: np.ndarray
    neg_freq_mask: np.ndarray
    pgd: Optional[np.ndarray]
    mean_pgd: Optional[float]
    direction: Optional[np.ndarray]
    speed: Optional[np.ndarray]
    median_speed: Optional[float]
    p_value: Optional[float]
    surrogate_pgd_mean: Optional[float]
    surrogate_pgd_std: Optional[float]
    seed_entropy: int
    n_channels: int
    n_times: int
    fs: float
    params: Dict[str, Any] = field(default_factory=dict)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "phase": self.phase.tolist(),
            "amplitude": self.amplitude.tolist(),
            "inst_freq_hz": self.inst_freq_hz.tolist(),
            "neg_freq_mask": self.neg_freq_mask.tolist(),
            "pgd": None if self.pgd is None else self.pgd.tolist(),
            "mean_pgd": None if self.mean_pgd is None else float(self.mean_pgd),
            "direction": None if self.direction is None else self.direction.tolist(),
            "speed": None if self.speed is None else self.speed.tolist(),
            "median_speed": None if self.median_speed is None else float(self.median_speed),
            "p_value": None if self.p_value is None else float(self.p_value),
            "surrogate_pgd_mean": (
                None if self.surrogate_pgd_mean is None else float(self.surrogate_pgd_mean)
            ),
            "surrogate_pgd_std": (
                None if self.surrogate_pgd_std is None else float(self.surrogate_pgd_std)
            ),
            "seed_entropy": int(self.seed_entropy),
            "n_channels": int(self.n_channels),
            "n_times": int(self.n_times),
            "fs": float(self.fs),
            "params": deepcopy(self.params),
            "diagnostics": deepcopy(self.diagnostics),
        }


def _validate_gp_data(data: Any, func_name: str) -> Tuple[np.ndarray, int]:
    raw = np.asarray(data)
    if raw.dtype == np.bool_ or np.iscomplexobj(raw):
        raise ValueError(
            f"{func_name}: data must be a real numeric array; got dtype {raw.dtype}."
        )
    if not np.issubdtype(raw.dtype, np.number):
        raise ValueError(f"{func_name}: data must be numeric; got dtype {raw.dtype}.")
    arr = np.asarray(raw, dtype=np.float64)
    if arr.ndim not in (1, 2, 3):
        raise ValueError(
            f"{func_name}: data must be 1-D (n_times,), 2-D (n_channels, n_times), "
            f"or 3-D (n_trials, n_channels, n_times); got shape {arr.shape}."
        )
    if arr.size == 0 or arr.shape[-1] < 4:
        raise ValueError(
            f"{func_name}: data needs at least 4 time samples; got shape {arr.shape}."
        )
    if not np.all(np.isfinite(arr)):
        raise ValueError(
            f"{func_name}: data contains {int(np.sum(~np.isfinite(arr)))} non-finite value(s)."
        )
    orig_ndim = arr.ndim
    if orig_ndim == 1:
        arr = arr[None, None, :]
    elif orig_ndim == 2:
        arr = arr[None, :, :]
    return arr, orig_ndim


def _validate_gp_scalar_options(
    fs: Any,
    freq_range_hz: Optional[Tuple[float, float]],
    filter_order: Any,
    neg_freq_window_factor: Any,
    edge_trim_samples: Any,
    n_surrogates: Any,
    n_times: int,
    func_name: str,
) -> Tuple[float, Optional[Tuple[float, float]], int, float, int, int]:
    if (
        isinstance(fs, (bool, np.bool_))
        or not isinstance(fs, (int, float, np.integer, np.floating))
        or not np.isfinite(float(fs))
        or float(fs) <= 0.0
    ):
        raise ValueError(f"{func_name}: fs must be a finite scalar > 0; got {fs!r}.")
    fs_val = float(fs)

    if (
        isinstance(filter_order, (bool, np.bool_))
        or not isinstance(filter_order, (int, np.integer))
        or int(filter_order) < 1
    ):
        raise ValueError(
            f"{func_name}: filter_order must be an integer >= 1; got {filter_order!r}."
        )
    order_int = int(filter_order)

    band: Optional[Tuple[float, float]] = None
    if freq_range_hz is not None:
        if _contains_bool_element(freq_range_hz):
            raise ValueError(
                f"{func_name}: freq_range_hz must be a (low_hz, high_hz) numeric pair, not bool."
            )
        band_arr = np.asarray(freq_range_hz)
        if np.iscomplexobj(band_arr) or not np.issubdtype(band_arr.dtype, np.number):
            raise ValueError(
                f"{func_name}: freq_range_hz must be a (low_hz, high_hz) numeric pair."
            )
        b = np.asarray(band_arr, dtype=np.float64)
        if b.shape != (2,) or not np.all(np.isfinite(b)):
            raise ValueError(
                f"{func_name}: freq_range_hz must be two finite floats; got {freq_range_hz!r}."
            )
        lo, hi = float(b[0]), float(b[1])
        if not (0.0 < lo < hi < 0.5 * fs_val):
            raise ValueError(
                f"{func_name}: freq_range_hz ({lo}, {hi}) must satisfy 0 < lo < hi < fs/2 "
                f"({0.5 * fs_val})."
            )
        min_len = 3 * (2 * order_int + 1) + 1
        if n_times < min_len:
            raise ValueError(
                f"{func_name}: data length ({n_times}) is too short for zero-phase bandpass "
                f"filtering with filter_order={order_int} (needs >= {min_len} samples, or pass "
                "freq_range_hz=None)."
            )
        band = (lo, hi)

    if (
        isinstance(neg_freq_window_factor, (bool, np.bool_))
        or not isinstance(neg_freq_window_factor, (int, float, np.integer, np.floating))
        or not np.isfinite(float(neg_freq_window_factor))
        or float(neg_freq_window_factor) < 1.0
    ):
        raise ValueError(
            f"{func_name}: neg_freq_window_factor must be a finite scalar >= 1.0; "
            f"got {neg_freq_window_factor!r}."
        )
    win_fac = float(neg_freq_window_factor)

    if (
        isinstance(edge_trim_samples, (bool, np.bool_))
        or not isinstance(edge_trim_samples, (int, np.integer))
        or int(edge_trim_samples) < 0
    ):
        raise ValueError(
            f"{func_name}: edge_trim_samples must be an integer >= 0; got {edge_trim_samples!r}."
        )
    trim = int(edge_trim_samples)
    if 2 * trim >= n_times:
        raise ValueError(
            f"{func_name}: 2 * edge_trim_samples ({2 * trim}) must be < n_times ({n_times})."
        )

    if (
        isinstance(n_surrogates, (bool, np.bool_))
        or not isinstance(n_surrogates, (int, np.integer))
        or int(n_surrogates) < 0
    ):
        raise ValueError(
            f"{func_name}: n_surrogates must be an integer >= 0; got {n_surrogates!r}."
        )
    return fs_val, band, order_int, win_fac, trim, int(n_surrogates)


def _validate_gp_positions(
    channel_positions: Optional[np.ndarray],
    pitch_um: Optional[float],
    position_unit: str,
    n_channels: int,
    orig_ndim: int,
    n_surr: int,
    func_name: str,
) -> Tuple[Optional[np.ndarray], str]:
    if channel_positions is not None and pitch_um is not None:
        raise ValueError(
            f"{func_name}: pass either channel_positions or pitch_um, not both."
        )
    if channel_positions is None and pitch_um is None:
        if n_surr > 0:
            raise ValueError(
                f"{func_name}: n_surrogates > 0 requires channel_positions or pitch_um "
                "for spatial-shuffle traveling-wave testing."
            )
        return None, position_unit

    if orig_ndim == 1:
        raise ValueError(
            f"{func_name}: channel_positions/pitch_um require 2-D or 3-D multi-channel data."
        )

    if pitch_um is not None:
        if (
            isinstance(pitch_um, (bool, np.bool_))
            or not isinstance(pitch_um, (int, float, np.integer, np.floating))
            or not np.isfinite(float(pitch_um))
            or float(pitch_um) <= 0.0
        ):
            raise ValueError(
                f"{func_name}: pitch_um must be a finite scalar > 0; got {pitch_um!r}."
            )
        pos = (np.arange(n_channels, dtype=np.float64) * float(pitch_um))[:, None]
        unit = "um"
    else:
        if not isinstance(position_unit, str) or not position_unit.strip():
            raise ValueError(f"{func_name}: position_unit must be a non-empty string.")
        if _contains_bool_element(channel_positions):
            raise ValueError(
                f"{func_name}: channel_positions must be a real numeric array, not bool."
            )
        raw = np.asarray(channel_positions)
        if np.iscomplexobj(raw) or not np.issubdtype(raw.dtype, np.number):
            raise ValueError(
                f"{func_name}: channel_positions must be a real numeric array."
            )
        pos = np.asarray(raw, dtype=np.float64)
        if pos.ndim == 1:
            pos = pos[:, None]
        elif pos.ndim != 2 or pos.shape[1] < 1:
            raise ValueError(
                f"{func_name}: channel_positions must be 1-D (n_channels,) or 2-D "
                f"(n_channels, D); got shape {pos.shape}."
            )
        if pos.shape[0] != n_channels:
            raise ValueError(
                f"{func_name}: channel_positions has {pos.shape[0]} rows but data has "
                f"{n_channels} channels."
            )
        if not np.all(np.isfinite(pos)):
            raise ValueError(
                f"{func_name}: channel_positions contains non-finite values."
            )
        unit = position_unit

    dim = int(pos.shape[1])
    min_ch = dim + 2
    if n_channels < min_ch:
        raise ValueError(
            f"{func_name}: spatial phase-gradient estimation in {dim}-D requires at least "
            f"{min_ch} channels (got {n_channels}) so PGD is well-defined and non-trivial."
        )
    return pos, unit


def _interpolate_trace_gp(
    z_trace: np.ndarray,
    fs: float,
    win_fac: float,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, bool, int]:
    """Compute generalized phase, instantaneous frequency, and mask for one unit-scaled analytic trace."""
    n_t = z_trace.size
    amp = np.abs(z_trace)
    if float(np.max(amp)) <= 1e-12:
        zeros = np.zeros(n_t, dtype=np.float64)
        return zeros, zeros.copy(), np.zeros(n_t, dtype=bool), False, 0

    raw_phase = np.angle(z_trace)
    theta_raw = np.unwrap(raw_phase)
    dtheta_raw = np.diff(theta_raw)
    neg_steps = dtheta_raw < 0.0

    masked = np.zeros(n_t, dtype=bool)
    if np.any(neg_steps):
        padded = np.concatenate(([False], neg_steps, [False]))
        starts = np.flatnonzero(padded[1:] & ~padded[:-1])
        ends = np.flatnonzero(~padded[1:] & padded[:-1])
        for s, e in zip(starts.tolist(), ends.tolist()):
            dur = e - s
            span_end = min(n_t, s + 1 + int(np.ceil(win_fac * dur)))
            # Extend forward while right anchor remains below left anchor so PCHIP anchors stay monotone.
            while span_end < n_t and theta_raw[span_end] < theta_raw[s]:
                span_end += 1
            masked[s + 1 : span_end] = True

    uninterpolated = False
    n_edge_extrap = 0
    theta_gp = theta_raw.copy()
    if np.any(masked):
        keep = ~masked
        keep_idx = np.flatnonzero(keep)
        if keep_idx.size >= 2:
            t_idx = np.arange(n_t, dtype=np.float64)
            first_k = int(keep_idx[0])
            last_k = int(keep_idx[-1])
            interior_mask = masked.copy()
            interior_mask[:first_k] = False
            interior_mask[last_k + 1 :] = False
            if np.any(interior_mask):
                interp = PchipInterpolator(
                    t_idx[keep_idx], theta_raw[keep_idx], extrapolate=False
                )
                theta_gp[interior_mask] = interp(t_idx[interior_mask])

            # Non-negative linear extrapolation past boundary anchors avoids unbounded cubic reversal.
            pos_diffs = dtheta_raw[dtheta_raw >= 0.0]
            fallback_slope = float(np.median(pos_diffs)) if pos_diffs.size > 0 else 0.0
            if last_k < n_t - 1:
                right_idx = np.arange(last_k + 1, n_t, dtype=np.float64)
                prev_k = int(keep_idx[-2])
                slope_r = (theta_raw[last_k] - theta_raw[prev_k]) / float(last_k - prev_k)
                slope_r = max(0.0, slope_r) if slope_r > 0.0 else max(0.0, fallback_slope)
                theta_gp[last_k + 1 :] = theta_raw[last_k] + slope_r * (right_idx - float(last_k))
                n_edge_extrap += int(right_idx.size)
            if first_k > 0:
                left_idx = np.arange(0, first_k, dtype=np.float64)
                next_k = int(keep_idx[1])
                slope_l = (theta_raw[next_k] - theta_raw[first_k]) / float(next_k - first_k)
                slope_l = max(0.0, slope_l) if slope_l > 0.0 else max(0.0, fallback_slope)
                theta_gp[:first_k] = theta_raw[first_k] - slope_l * (float(first_k) - left_idx)
                n_edge_extrap += int(left_idx.size)
        else:
            masked[:] = False
            uninterpolated = True

    phase_gp = np.arctan2(np.sin(theta_gp), np.cos(theta_gp))
    dtheta_gp = np.diff(theta_gp)
    inst_freq = np.empty(n_t, dtype=np.float64)
    inst_freq[:-1] = (fs / _TWO_PI) * dtheta_gp
    inst_freq[-1] = inst_freq[-2]
    return phase_gp, inst_freq, masked, uninterpolated, n_edge_extrap


def _build_spatial_operator(
    pos: np.ndarray,
    func_name: str,
) -> Dict[str, Any]:
    """Precompute overflow-free scale-invariant 1-D or D-D local gradient operators."""
    n_ch, dim = pos.shape
    pos_abs = float(np.max(np.abs(pos)))
    if pos_abs <= _TINY:
        raise ValueError(f"{func_name}: channel_positions has zero spatial span.")
    pos_pre = pos / pos_abs  # bounded in [-1, 1]; prevents overflow at 1e308

    if dim == 1:
        order = np.argsort(pos_pre[:, 0], kind="mergesort")
        z_pre = pos_pre[order, 0]
        span_pre = float(z_pre[-1] - z_pre[0])
        if span_pre <= 1e-12:
            raise ValueError(f"{func_name}: channel_positions has zero spatial span.")
        dz_unit = np.diff(z_pre) / span_pre
        if np.any(dz_unit <= 1e-10):
            raise ValueError(
                f"{func_name}: channel_positions contains duplicate or coincident 1-D coordinates."
            )
        return {
            "mode": "1d",
            "dim": 1,
            "order": order,
            "pos_abs": pos_abs,
            "span_pre": span_pre,
            "dz_unit": dz_unit,
            "n_sites": n_ch - 1,
        }

    center_pre = np.mean(pos_pre, axis=0)
    pos_c = pos_pre - center_pre[None, :]
    scale_pre = float(np.max(np.abs(pos_c)))
    if scale_pre <= 1e-12:
        raise ValueError(f"{func_name}: channel_positions has zero spatial span.")
    pos_u = pos_c / scale_pre
    diff = pos_u[:, None, :] - pos_u[None, :, :]
    dist = np.linalg.norm(diff, axis=2)
    np.fill_diagonal(dist, np.inf)
    if float(np.min(dist)) <= 1e-10:
        raise ValueError(
            f"{func_name}: channel_positions contains duplicate or coincident coordinates."
        )

    k_base = min(n_ch - 1, max(dim + 2, 2 * dim))
    site_ops: List[Tuple[int, np.ndarray, np.ndarray]] = []
    for i in range(n_ch):
        d_i = dist[i]
        d_sorted = np.sort(d_i)
        d_thresh = d_sorted[k_base - 1] * 1.0001
        nbrs = np.flatnonzero(d_i <= d_thresh)
        dr = pos_u[nbrs] - pos_u[i][None, :]
        w = 1.0 / np.maximum(d_i[nbrs], 1e-12)
        A = dr * w[:, None]
        _, s_vals, _ = np.linalg.svd(A, full_matrices=False)
        if s_vals.size < dim or s_vals[-1] <= 1e-10 * s_vals[0]:
            continue
        P_i = np.linalg.pinv(A, rcond=1e-10) * w[None, :]
        site_ops.append((i, nbrs, P_i))

    if len(site_ops) < 2:
        raise ValueError(
            f"{func_name}: channel_positions is rank-deficient in {dim}-D "
            f"(only {len(site_ops)} full-rank local site(s); need >= 2)."
        )
    return {
        "mode": "nd",
        "dim": dim,
        "pos_abs": pos_abs,
        "span_pre": scale_pre,
        "site_ops": site_ops,
        "n_sites": len(site_ops),
    }


def _compute_gradients_and_pgd(
    phase_3d: np.ndarray,
    flat_3d: np.ndarray,
    op: Dict[str, Any],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """Shared gradient + PGD computation masking any site touching a flat channel.

    Returns ``(pgd, mean_g_u, norm_mean_u, max_abs_dphi)`` where ``mean_g_u`` has
    shape ``(M, D, T)`` in unit-scaled coordinates (rad / (pos_abs * span_pre)).
    """
    n_trials, _, n_t = phase_3d.shape
    dim = int(op["dim"])

    if op["mode"] == "1d":
        order = op["order"]
        dz_u = op["dz_unit"]
        ph = phase_3d[:, order, :]
        fl = flat_3d[:, order]  # (M, C)
        valid_site = ~(fl[:, 1:] | fl[:, :-1])  # (M, C-1)
        diff = ph[:, 1:, :] - ph[:, :-1, :]
        dphi = np.arctan2(np.sin(diff), np.cos(diff))
        # Mask sites touching flat channels
        dphi_m = np.where(valid_site[:, :, None], dphi, 0.0)
        max_abs_dphi = float(np.max(np.abs(dphi_m))) if np.any(valid_site) else 0.0
        g_u = dphi_m / dz_u[None, :, None]  # (M, S, T)
        site_cnt = np.sum(valid_site, axis=1, dtype=np.float64)[:, None]  # (M, 1)
        has_sites = site_cnt >= 1.0
        denom_cnt = np.where(has_sites, site_cnt, 1.0)
        mean_g_1d = np.sum(g_u, axis=1) / denom_cnt
        mean_norm_u = np.sum(np.abs(g_u), axis=1) / denom_cnt
        norm_mean_u = np.abs(mean_g_1d)
        mean_g_u = mean_g_1d[:, None, :]  # (M, 1, T)
        max_dphi_t = np.max(np.abs(dphi_m), axis=1)  # (M, T)
    else:
        site_ops = op["site_ops"]
        n_sites = len(site_ops)
        grads_u = np.zeros((n_trials, n_sites, dim, n_t), dtype=np.float64)
        valid_site = np.zeros((n_trials, n_sites), dtype=bool)
        max_dphi_t = np.zeros((n_trials, n_t), dtype=np.float64)
        max_abs_dphi = 0.0
        for s_idx, (i, nbrs, P_i) in enumerate(site_ops):
            vs = (~flat_3d[:, i]) & (~np.any(flat_3d[:, nbrs], axis=1))
            valid_site[:, s_idx] = vs
            if not np.any(vs):
                continue
            diff = phase_3d[:, nbrs, :] - phase_3d[:, i : i + 1, :]
            dphi = np.arctan2(np.sin(diff), np.cos(diff))
            dphi_m = np.where(vs[:, None, None], dphi, 0.0)
            max_abs_dphi = max(max_abs_dphi, float(np.max(np.abs(dphi_m))))
            max_dphi_t = np.maximum(max_dphi_t, np.max(np.abs(dphi_m), axis=1))
            grads_u[:, s_idx, :, :] = np.einsum("dk,mkt->mdt", P_i, dphi_m)
        site_cnt = np.sum(valid_site, axis=1, dtype=np.float64)[:, None]  # (M, 1)
        has_sites = site_cnt >= 1.0
        denom_cnt = np.where(has_sites, site_cnt, 1.0)
        mean_g_u = np.sum(grads_u, axis=1) / denom_cnt[:, :, None]  # (M, D, T)
        site_norms_u = np.linalg.norm(grads_u, axis=2)  # (M, S, T)
        mean_norm_u = np.sum(site_norms_u, axis=1) / denom_cnt  # (M, T)
        norm_mean_u = np.linalg.norm(mean_g_u, axis=1)  # (M, T)

    active_grad = has_sites & (mean_norm_u > 1e-12) & (max_dphi_t > 1e-11)
    pgd = np.where(active_grad, norm_mean_u / np.where(active_grad, mean_norm_u, 1.0), 0.0)
    pgd = np.clip(pgd, 0.0, 1.0)
    norm_mean_u = np.where(active_grad, norm_mean_u, 0.0)
    return pgd, mean_g_u, norm_mean_u, max_abs_dphi


def _compute_wave_metrics_from_phase(
    phase_3d: np.ndarray,
    inst_freq_3d: np.ndarray,
    flat_3d: np.ndarray,
    op: Dict[str, Any],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """Compute PGD, unit propagation direction, and apparent phase speed from (M, C, T) phase."""
    n_trials, _, n_t = phase_3d.shape
    dim = int(op["dim"])
    pgd, mean_g_u, norm_mean_u, max_abs_dphi = _compute_gradients_and_pgd(
        phase_3d, flat_3d, op
    )

    direction = np.full((n_trials, n_t, dim), np.nan, dtype=np.float64)
    valid_dir = norm_mean_u > 1e-12
    if np.any(valid_dir):
        mg_mtd = np.transpose(mean_g_u, (0, 2, 1))
        direction[valid_dir] = -mg_mtd[valid_dir] / norm_mean_u[valid_dir, None]

    # Cross-channel mean instantaneous frequency over active (non-flat) channels only
    act_ch = (~flat_3d).astype(np.float64)  # (M, C)
    act_cnt = np.sum(act_ch, axis=1, keepdims=True)  # (M, 1)
    f_sum = np.sum(np.where(flat_3d[:, :, None], 0.0, inst_freq_3d), axis=1)
    f_mean = np.where(act_cnt > 0.0, f_sum / np.where(act_cnt > 0.0, act_cnt, 1.0), np.nan)

    # Scale-free validity check on norm_mean_u; multiply by pos_abs * span_pre in physical speed
    valid_spd = np.isfinite(f_mean) & (f_mean > 0.0) & (norm_mean_u > 1e-12)
    speed = np.full((n_trials, n_t), np.nan, dtype=np.float64)
    if np.any(valid_spd):
        pos_abs = float(op["pos_abs"])
        span_pre = float(op["span_pre"])
        with np.errstate(over="ignore", invalid="ignore"):
            spd_val = ((_TWO_PI * f_mean[valid_spd]) / norm_mean_u[valid_spd]) * span_pre * pos_abs
        speed[valid_spd] = np.where(np.isfinite(spd_val), spd_val, np.nan)
    return pgd, direction, speed, max_abs_dphi


def _process_single_trace(
    trace: np.ndarray,
    fs: float,
    band: Optional[Tuple[float, float]],
    order_int: int,
    win_fac: float,
    func_name: str,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, bool, bool, int]:
    """Per-trace scale-normalized filter + Hilbert + PCHIP generalized phase."""
    n_t = trace.size
    abs_max = float(np.max(np.abs(trace)))
    if abs_max <= _TINY:
        z = np.zeros(n_t, dtype=np.float64)
        return z, z.copy(), z.copy(), np.zeros(n_t, dtype=bool), True, False, 0

    t_unit = trace / abs_max
    mu_u = float(np.mean(t_unit))
    c_u = t_unit - mu_u
    c_max = float(np.max(np.abs(c_u)))
    sd_u = c_max * float(np.std(c_u / c_max, ddof=1)) if c_max > _TINY else 0.0
    if np.ptp(t_unit) == 0.0 or sd_u <= 1e-12 * max(abs(mu_u), _TINY):
        z = np.zeros(n_t, dtype=np.float64)
        return z, z.copy(), z.copy(), np.zeros(n_t, dtype=bool), True, False, 0

    if band is not None:
        filtered = bandpass_filter(
            t_unit,
            fs=fs,
            low_cut_hz=band[0],
            high_cut_hz=band[1],
            order=order_int,
            zero_phase=True,
            axis=-1,
        )
        if not np.all(np.isfinite(filtered)):
            raise ValueError(
                f"{func_name}: bandpass filtering produced non-finite output; "
                "check freq_range_hz and filter_order."
            )
    else:
        filtered = t_unit

    if float(np.max(np.abs(filtered))) <= 1e-12:
        z = np.zeros(n_t, dtype=np.float64)
        return z, z.copy(), z.copy(), np.zeros(n_t, dtype=bool), True, False, 0

    analytic = hilbert(filtered, axis=-1)
    with np.errstate(over="ignore"):
        amp = np.abs(analytic) * abs_max
    ph, fr, mk, unint, n_extrap = _interpolate_trace_gp(analytic, fs, win_fac)
    return ph, amp, fr, mk, False, unint, n_extrap


def generalized_phase(
    data: np.ndarray,
    fs: float,
    *,
    freq_range_hz: Optional[Tuple[float, float]] = (5.0, 40.0),
    filter_order: int = 4,
    neg_freq_window_factor: float = 3.0,
    channel_positions: Optional[np.ndarray] = None,
    pitch_um: Optional[float] = None,
    position_unit: str = "um",
    edge_trim_samples: int = 0,
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: str = _OMITTED,
) -> GeneralizedPhaseResult:
    """Compute wideband generalized phase and spatial traveling-wave phase gradients.

    Extracts the wideband analytic signal per trace via zero-phase Butterworth
    bandpass filtering (optional, ``freq_range_hz=(5.0, 40.0)`` by default) and
    exact-length Hilbert transform, detects negative-instantaneous-frequency
    epochs, and applies shape-preserving cubic Hermite (PCHIP) interpolation
    across interior negative-frequency epochs (with non-negative linear
    boundary extrapolation if a negative epoch touches a temporal edge) to
    yield generalized phase in ``[-pi, pi]`` and instantaneous frequency
    (Davis et al., 2020).

    When ``channel_positions`` or ``pitch_um`` is provided on multi-channel
    arrays with at least ``D + 2`` channels (at least 3 channels on a 1-D
    shaft, or 4 non-collinear channels on a 2-D grid), computes local circular
    spatial phase gradients, Phase Gradient Directionality (``pgd`` in ``[0, 1]``;
    Rubino, Robbins & Hatsopoulos, 2006), unit propagation ``direction``
    (``-mean(grad) / ||mean(grad)||``), and apparent phase ``speed``
    (``2 * pi * f_mean / ||mean(grad)||`` in ``position_unit / s``, where
    ``f_mean`` is the mean instantaneous frequency across active non-flat
    channels). Circular phase differences require unaliased spatial sampling
    ``|k . dr| < pi`` between neighboring contacts (on a 2-D square lattice,
    diagonal corner/edge neighbors tighten this to ``|k| * dx < pi / sqrt(2)``).
    Apparent phase speed is physically interpretable only during coherent-wave
    epochs (high ``pgd``); near-zero ``||mean(grad)||`` at low ``pgd`` inflates
    apparent speed. Setting ``n_surrogates > 0`` tests ``mean_pgd`` against a
    spatial-shuffle null that applies the same random channel permutation across
    all trials (preserving cross-trial dependence, per-channel spectra, and
    temporal waveforms while removing spatial topography) using one-sided
    (``"greater"``) Phipson-Smyth p-values. On a 3-channel 1-D shaft, channel
    reversal preserves ``pgd``, so the minimum attainable exact ``p_value`` for
    a planar wave is ``1/3``.

    Args:
        data: Real numeric array of shape ``(n_times,)``,
            ``(n_channels, n_times)``, or ``(n_trials, n_channels, n_times)``.
        fs: Sampling frequency in Hz (strictly positive finite scalar).
        freq_range_hz: Wideband bandpass cutoff ``(low_hz, high_hz)`` with
            ``0 < low_hz < high_hz < fs / 2``, or ``None`` to skip filtering
            when ``data`` is already wideband-filtered. Defaults to ``(5.0, 40.0)``.
        filter_order: Butterworth order for zero-phase ``bandpass_filter``
            (integer >= 1, default ``4``).
        neg_freq_window_factor: Multiplier (>= 1.0, default ``3.0``) expanding
            each negative-frequency epoch forward for PCHIP phase interpolation
            (extended further when needed so right anchor >= left anchor).
        channel_positions: Optional 1-D ``(n_channels,)`` or 2-D
            ``(n_channels, D)`` spatial coordinates of channels. Mutually
            exclusive with ``pitch_um``.
        pitch_um: Optional uniform 1-D inter-contact spacing in micrometers
            (strictly positive scalar). Mutually exclusive with
            ``channel_positions``.
        position_unit: Physical unit string of ``channel_positions`` (default
            ``"um"``; ignored and fixed to ``"um"`` when ``pitch_um`` is used).
        edge_trim_samples: Number of samples excluded from both temporal edges
            when computing ``mean_pgd``, ``median_speed``, and surrogate
            statistics (integer >= 0, ``2 * edge_trim_samples < n_times``).
        n_surrogates: Number of spatial-shuffle surrogates (``0`` skips
            surrogate testing; required keyword argument).
        rng: Random seed (``int``), ``numpy.random.Generator``, or ``None``
            for fresh OS entropy. Reproducible via ``result.seed_entropy``.
        signal_class: Signal modality class (one of ``SIGNAL_CLASSES``).

    Returns:
        :class:`GeneralizedPhaseResult` containing ``phase``, ``amplitude``,
        ``inst_freq_hz``, ``neg_freq_mask``, and optional spatial traveling-wave
        metrics (``pgd``, ``mean_pgd``, ``direction``, ``speed``,
        ``median_speed``, ``p_value``).

    Raises:
        ValueError: On invalid shapes, non-numeric/boolean/complex/non-finite
            ``data``, invalid ``fs``/``freq_range_hz``/``filter_order``/
            ``neg_freq_window_factor``/``edge_trim_samples``/``n_surrogates``/
            ``pitch_um``/``position_unit``/``signal_class``, traces too short
            for zero-phase filtering at ``filter_order``, non-finite filter
            output, passing both ``channel_positions`` and ``pitch_um``,
            invalid/non-numeric/boolean/complex/non-finite/mismatched
            ``channel_positions``, requesting ``n_surrogates > 0`` without
            spatial positions, fewer than ``D + 2`` channels for spatial
            gradients, or zero-span/duplicate/rank-deficient spatial coordinates.
        TypeError: On invalid ``rng`` type or omitted ``n_surrogates``.

    References:
        Davis, Z. W., Muller, L., Martinez-Trujillo, J., Sejnowski, T., &
        Reynolds, J. H. (2020). Spontaneous travelling cortical waves gate
        perception in behaving primates. *Nature*, 587(7834), 432-436.
        doi:10.1038/s41586-020-2802-y

        Rubino, D., Robbins, K. A., & Hatsopoulos, N. G. (2006). Propagating
        waves mediate information transfer in the motor cortex. *Nature
        Neuroscience*, 9(12), 1549-1557. doi:10.1038/nn1802

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. *Statistical Applications in Genetics and Molecular Biology*,
        9(1). doi:10.2202/1544-6115.1585
    """
    func_name = "generalized_phase"
    _check_signal_class(func_name, signal_class, 1)

    arr_3d, orig_ndim = _validate_gp_data(data, func_name)
    n_trials, n_channels, n_times = arr_3d.shape
    fs_val, band, order_int, win_fac, trim, n_surr = _validate_gp_scalar_options(
        fs,
        freq_range_hz,
        filter_order,
        neg_freq_window_factor,
        edge_trim_samples,
        n_surrogates,
        n_times,
        func_name,
    )
    pos, unit_used = _validate_gp_positions(
        channel_positions, pitch_um, position_unit, n_channels, orig_ndim, n_surr, func_name
    )
    op = None if pos is None else _build_spatial_operator(pos, func_name)

    gen, seed_entropy = recorded_rng(rng, func_name)

    phase_3d = np.empty_like(arr_3d)
    amp_3d = np.empty_like(arr_3d)
    freq_3d = np.empty_like(arr_3d)
    mask_3d = np.zeros(arr_3d.shape, dtype=bool)
    flat_3d = np.zeros((n_trials, n_channels), dtype=bool)
    n_uninterp = 0
    n_edge_extrap = 0

    for m in range(n_trials):
        for c in range(n_channels):
            ph, am, fr, mk, is_flat, unint, n_ex = _process_single_trace(
                arr_3d[m, c], fs_val, band, order_int, win_fac, func_name
            )
            phase_3d[m, c] = ph
            amp_3d[m, c] = am
            freq_3d[m, c] = fr
            mask_3d[m, c] = mk
            flat_3d[m, c] = is_flat
            if unint:
                n_uninterp += 1
            n_edge_extrap += n_ex

    sl = slice(trim, n_times - trim) if trim > 0 else slice(None)

    pgd_out: Optional[np.ndarray] = None
    mean_pgd: Optional[float] = None
    dir_out: Optional[np.ndarray] = None
    speed_out: Optional[np.ndarray] = None
    median_speed: Optional[float] = None
    p_value: Optional[float] = None
    surr_mean: Optional[float] = None
    surr_std: Optional[float] = None
    n_valid_surr: Optional[int] = None
    max_abs_dphi: Optional[float] = None

    if op is not None:
        pgd_3d, dir_3d, speed_3d, max_abs_dphi = _compute_wave_metrics_from_phase(
            phase_3d, freq_3d, flat_3d, op
        )
        pgd_valid = pgd_3d[:, sl]
        mean_pgd = float(np.mean(pgd_valid))
        spd_valid = speed_3d[:, sl]
        fin_spd = spd_valid[np.isfinite(spd_valid)]
        median_speed = float(np.median(fin_spd)) if fin_spd.size > 0 else float("nan")

        if n_surr > 0:
            surr_means = np.empty(n_surr, dtype=np.float64)
            for b in range(n_surr):
                perm = gen.permutation(n_channels)
                pgd_b, _, _, _ = _compute_gradients_and_pgd(
                    phase_3d[:, perm, :], flat_3d[:, perm], op
                )
                surr_means[b] = float(np.mean(pgd_b[:, sl]))
            fin_s = surr_means[np.isfinite(surr_means)]
            n_valid_surr = int(fin_s.size)
            if fin_s.size > 0 and np.isfinite(mean_pgd):
                n_ge = _count_at_least_as_extreme(fin_s, mean_pgd, "greater")
                p_value = float(_p_from_count(n_ge, int(fin_s.size), "greater"))
                surr_mean = float(np.mean(fin_s))
                surr_std = float(np.std(fin_s, ddof=1)) if fin_s.size > 1 else float("nan")
            else:
                p_value = float("nan")
                surr_mean = float("nan")
                surr_std = float("nan")

        if orig_ndim == 2:
            pgd_out = pgd_3d[0]
            dir_out = dir_3d[0]
            speed_out = speed_3d[0]
        else:
            pgd_out = pgd_3d
            dir_out = dir_3d
            speed_out = speed_3d

    if orig_ndim == 1:
        phase_out = phase_3d[0, 0]
        amp_out = amp_3d[0, 0]
        freq_out = freq_3d[0, 0]
        mask_out = mask_3d[0, 0]
    elif orig_ndim == 2:
        phase_out = phase_3d[0]
        amp_out = amp_3d[0]
        freq_out = freq_3d[0]
        mask_out = mask_3d[0]
    else:
        phase_out = phase_3d
        amp_out = amp_3d
        freq_out = freq_3d
        mask_out = mask_3d

    active_freq = freq_3d[~flat_3d]
    residual_neg_frac = (
        float(np.mean(active_freq < -1e-12)) if active_freq.size > 0 else 0.0
    )

    diagnostics: Dict[str, Any] = {
        "neg_freq_fraction": float(np.mean(mask_3d)),
        "residual_neg_freq_fraction": residual_neg_frac,
        "n_edge_extrapolated_samples": int(n_edge_extrap),
        "n_uninterpolated_traces": int(n_uninterp),
        "n_flat_traces": int(np.sum(flat_3d)),
        "spatial_mode": None if op is None else str(op["mode"]),
        "spatial_dim": None if op is None else int(op["dim"]),
        "n_gradient_sites": None if op is None else int(op["n_sites"]),
        "max_abs_dphi_rad": max_abs_dphi,
        "n_valid_surrogates": n_valid_surr,
    }
    params: Dict[str, Any] = {
        "fs": fs_val,
        "freq_range_hz": None if band is None else [band[0], band[1]],
        "filter_order": order_int,
        "neg_freq_window_factor": win_fac,
        "position_unit": None if op is None else unit_used,
        "edge_trim_samples": trim,
        "n_surrogates": n_surr,
        "surrogate_scheme": None if n_surr == 0 else "spatial_shuffle",
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": None if signal_class is _OMITTED else signal_class,
    }
    return GeneralizedPhaseResult(
        phase=phase_out,
        amplitude=amp_out,
        inst_freq_hz=freq_out,
        neg_freq_mask=mask_out,
        pgd=pgd_out,
        mean_pgd=mean_pgd,
        direction=dir_out,
        speed=speed_out,
        median_speed=median_speed,
        p_value=p_value,
        surrogate_pgd_mean=surr_mean,
        surrogate_pgd_std=surr_std,
        seed_entropy=int(seed_entropy),
        n_channels=n_channels,
        n_times=n_times,
        fs=fs_val,
        params=params,
        diagnostics=diagnostics,
    )
