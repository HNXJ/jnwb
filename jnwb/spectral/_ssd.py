"""Spatio-Spectral Decomposition (SSD) for narrowband oscillatory source extraction.

Implements Nikulin, Nolte & Curio (2011) generalized eigendecomposition maximizing
narrowband oscillatory signal power relative to flanking broadband noise bands,
paired with Haufe et al. (2014) forward activation patterns for spatial and laminar
interpretation.

References
----------
Nikulin, V. V., Nolte, G., & Curio, G. (2011). A novel method for reliable and fast
extraction of neuronal EEG/MEG oscillations on the basis of spatio-spectral
decomposition. NeuroImage, 55(4), 1528-1535.
https://doi.org/10.1016/j.neuroimage.2011.01.057

Haufe, S., Meinecke, F., Görgen, K., Dähne, S., Haynes, J.-D., Blankertz, B., &
Bießmann, F. (2014). On the interpretation of weight vectors of linear models in
multivariate neuroimaging. NeuroImage, 87, 96-110.
https://doi.org/10.1016/j.neuroimage.2013.10.067
"""

from __future__ import annotations

from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.linalg import eigh
from scipy.signal import butter, sosfiltfilt

from .._dictlike import DictAccessMixin
from .._units import _OMITTED, _check_signal_class
from ._bursts import _to_finite_float
from ._gp import _contains_bool_element

_MIN_N_TIMES = 16
_MIN_CHANNELS = 2
_MAX_FILTER_ORDER = 8
_DUST_EPS_FACTOR = 16.0
_EVAL_ZERO_REL = 1e-24


def _is_exact_int(val: Any) -> bool:
    return not isinstance(val, (bool, np.bool_)) and isinstance(val, (int, np.integer))


def _validate_band_pair(val: Any, label: str, func_name: str) -> tuple[float, float]:
    if isinstance(val, (str, bytes)) or not isinstance(val, Sequence) or len(val) != 2:
        raise ValueError(f"{func_name}: {label} must be a 2-tuple (f_low, f_high); got {val!r}.")
    lo = _to_finite_float(val[0], f"{label}[0]", func_name)
    hi = _to_finite_float(val[1], f"{label}[1]", func_name)
    return lo, hi


def _validate_ssd_data(data: Any, fs: Any, func_name: str) -> tuple[np.ndarray, float, bool]:
    if np.ma.isMaskedArray(data):
        raise ValueError(f"{func_name}: masked arrays are not supported for data.")
    if _contains_bool_element(data):
        raise ValueError(f"{func_name}: data must be real numeric, not boolean.")
    try:
        raw = np.asarray(data)
    except ValueError as exc:
        raise ValueError(f"{func_name}: data must be a regular 2-D or 3-D numeric array.") from exc
    if raw.dtype == np.bool_ or np.iscomplexobj(raw) or not np.issubdtype(raw.dtype, np.number):
        raise ValueError(f"{func_name}: data must be real numeric; got dtype {raw.dtype}.")
    if raw.ndim not in (2, 3):
        raise ValueError(
            f"{func_name}: data must be 2-D (n_channels, n_times) or 3-D (n_trials, n_channels, n_times); "
            f"got shape {raw.shape}."
        )
    arr = np.asarray(raw, dtype=np.float64)
    is_2d = raw.ndim == 2
    data_3d = arr[np.newaxis, :, :] if is_2d else arr
    n_trials, n_ch, n_times = data_3d.shape
    if n_trials < 1:
        raise ValueError(f"{func_name}: data must have at least 1 trial; got shape {arr.shape}.")
    if n_ch < _MIN_CHANNELS:
        raise ValueError(f"{func_name}: data must have at least {_MIN_CHANNELS} channels; got shape {arr.shape}.")
    if n_times < _MIN_N_TIMES:
        raise ValueError(f"{func_name}: data must have at least {_MIN_N_TIMES} time samples; got shape {arr.shape}.")
    if not np.all(np.isfinite(data_3d)):
        raise ValueError(f"{func_name}: data contains non-finite values.")

    fs_val = _to_finite_float(fs, "fs", func_name)
    if fs_val <= 0.0:
        raise ValueError(f"{func_name}: fs must be > 0; got {fs!r}.")
    return data_3d, fs_val, is_2d


def _validate_ssd_params(
    n_trials: int,
    n_ch: int,
    n_times: int,
    fs_val: float,
    signal_band_hz: Any,
    noise_band_hz: Any,
    noise_gap_hz: Any,
    filter_order: Any,
    n_components: Any,
    rank_tol: Any,
    reg: Any,
    edge_trim_samples: Any,
    func_name: str,
) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float], int, int | None, float, float, int]:
    nyquist = fs_val / 2.0
    f_lo, f_hi = _validate_band_pair(signal_band_hz, "signal_band_hz", func_name)
    if not (0.0 < f_lo < f_hi < nyquist):
        raise ValueError(
            f"{func_name}: signal_band_hz must satisfy 0 < f_low < f_high < fs / 2 = {nyquist:g}; "
            f"got ({f_lo:g}, {f_hi:g})."
        )

    gap = _to_finite_float(noise_gap_hz, "noise_gap_hz", func_name)
    if gap < 0.0:
        raise ValueError(f"{func_name}: noise_gap_hz must be >= 0; got {noise_gap_hz!r}.")
    stop_lo = f_lo - gap
    stop_hi = f_hi + gap
    if not (stop_lo > 0.0 and stop_hi < nyquist):
        raise ValueError(
            f"{func_name}: noise stop band (signal_band_hz expanded by noise_gap_hz={gap:g} Hz) "
            f"({stop_lo:g}, {stop_hi:g}) must lie strictly inside (0, {nyquist:g})."
        )

    if noise_band_hz is None:
        flank_w = max(2.0, 0.5 * (f_hi - f_lo))
        n_lo = max(0.5 * stop_lo, stop_lo - flank_w)
        n_hi = min(stop_hi + 0.5 * (nyquist - stop_hi), stop_hi + flank_w)
        if not (0.0 < n_lo < stop_lo and stop_hi < n_hi < nyquist):
            raise ValueError(
                f"{func_name}: default noise_band_hz ({n_lo:g}, {n_hi:g}) collapsed onto the stop band "
                f"({stop_lo:g}, {stop_hi:g}) or Nyquist boundary (0, {nyquist:g}); pass explicit noise_band_hz."
            )
    else:
        n_lo, n_hi = _validate_band_pair(noise_band_hz, "noise_band_hz", func_name)
        if not (0.0 < n_lo < stop_lo and stop_hi < n_hi < nyquist):
            raise ValueError(
                f"{func_name}: noise_band_hz ({n_lo:g}, {n_hi:g}) must strictly enclose the stop band "
                f"({stop_lo:g}, {stop_hi:g}) inside (0, {nyquist:g})."
            )

    if not _is_exact_int(filter_order):
        raise ValueError(f"{func_name}: filter_order must be an integer; got {filter_order!r}.")
    order_val = int(filter_order)
    if order_val < 1 or order_val > _MAX_FILTER_ORDER:
        raise ValueError(f"{func_name}: filter_order must lie in [1, {_MAX_FILTER_ORDER}]; got {order_val}.")

    n_comp_val: int | None = None
    if n_components is not None:
        if not _is_exact_int(n_components):
            raise ValueError(f"{func_name}: n_components must be an integer; got {n_components!r}.")
        n_comp_val = int(n_components)
        if n_comp_val < 1 or n_comp_val > n_ch:
            raise ValueError(f"{func_name}: n_components must lie in [1, {n_ch}]; got {n_comp_val}.")

    tol_val = _to_finite_float(rank_tol, "rank_tol", func_name)
    if not (0.0 < tol_val < 1.0):
        raise ValueError(f"{func_name}: rank_tol must lie strictly in (0, 1); got {rank_tol!r}.")

    reg_val = _to_finite_float(reg, "reg", func_name)
    if not (0.0 <= reg_val <= 1.0):
        raise ValueError(f"{func_name}: reg must lie in [0, 1]; got {reg!r}.")

    if not _is_exact_int(edge_trim_samples):
        raise ValueError(f"{func_name}: edge_trim_samples must be an integer; got {edge_trim_samples!r}.")
    trim_val = int(edge_trim_samples)
    if trim_val < 0:
        raise ValueError(f"{func_name}: edge_trim_samples must be >= 0; got {trim_val}.")
    n_eval = n_times - 2 * trim_val
    if n_eval < 2:
        raise ValueError(
            f"{func_name}: edge_trim_samples={trim_val} leaves {n_eval} sample(s) per trial; require >= 2."
        )

    return (f_lo, f_hi), (n_lo, n_hi), (stop_lo, stop_hi), order_val, n_comp_val, tol_val, reg_val, trim_val


def _normalize_dc_and_scale(data_3d: np.ndarray) -> tuple[np.ndarray, float, bool]:
    """Safely remove per-(trial, channel) DC and scale globally by peak AC amplitude."""
    n_trials, n_ch, n_times = data_3d.shape
    rows = data_3d.reshape(n_trials * n_ch, n_times)
    pre_max = np.max(np.abs(rows), axis=1)
    active = pre_max > 0.0
    if not np.any(active):
        return np.zeros_like(data_3d, dtype=np.float64), 0.0, True

    centered = np.zeros_like(rows, dtype=np.float64)
    centered[active] = rows[active] / pre_max[active, np.newaxis]
    centered[active] -= np.mean(centered[active], axis=1, keepdims=True)
    post_max = np.max(np.abs(centered), axis=1)
    dust_floor = _DUST_EPS_FACTOR * np.finfo(np.float64).eps
    keep = active & (post_max > dust_floor)
    if not np.any(keep):
        return np.zeros_like(data_3d, dtype=np.float64), 0.0, True

    log_ac = np.full(rows.shape[0], -np.inf, dtype=np.float64)
    log_ac[keep] = np.log(pre_max[keep]) + np.log(post_max[keep])
    max_log_ac = float(np.max(log_ac[keep]))

    out = np.zeros_like(rows, dtype=np.float64)
    with np.errstate(under="ignore"):
        rel_scale = np.exp(log_ac[keep] - max_log_ac)
    out[keep] = (centered[keep] / post_max[keep, np.newaxis]) * rel_scale[:, np.newaxis]
    return out.reshape(n_trials, n_ch, n_times), max_log_ac, False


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


def _empty_ssd_result(
    n_ch: int,
    n_trials: int,
    n_eval: int,
    is_2d: bool,
    params: dict[str, Any],
) -> SSDResult:
    src_shape = (0, n_eval) if is_2d else (n_trials, 0, n_eval)
    return SSDResult(
        filters=np.empty((n_ch, 0), dtype=np.float64),
        patterns=np.empty((n_ch, 0), dtype=np.float64),
        eigenvalues=np.empty(0, dtype=np.float64),
        sources=np.empty(src_shape, dtype=np.float64),
        broadband_sources=np.empty(src_shape, dtype=np.float64),
        effective_rank=0,
        n_channels=int(n_ch),
        n_components=0,
        is_degenerate=True,
        params=params,
    )


@dataclass
class SSDResult(DictAccessMixin):
    """Structured result of :func:`jnwb.ssd`.

    Attributes:
        filters: Backward spatial filters of shape ``(n_channels, k)`` in
            ``1 / (input units)``, satisfying ``W^T C_n W = I_k`` and
            ``W^T C_s W = diag(eigenvalues)`` (up to regularization when ``reg > 0``).
        patterns: Haufe forward activation patterns of shape ``(n_channels, k)``
            in ``input units`` (use these, not ``filters``, for spatial or laminar
            source localization).
        eigenvalues: Descending generalized eigenvalues of shape ``(k,)``
            (narrowband signal-to-flanking-noise variance ratios).
        sources: Filtered narrowband component time series ``W^T X_s`` of shape
            ``(k, n_eval)`` (2-D input) or ``(n_trials, k, n_eval)`` (3-D input).
            Because ``W^T C_n_reg W = I_k``, centered ``sources[j]`` has variance
            ``eigenvalues[j]`` (in flanking-noise variance units when ``reg == 0``).
        broadband_sources: Unfiltered (DC-removed) component projections
            ``W^T X_bb``, same shape as ``sources`` (scaled in flanking-noise SD
            units when ``reg == 0``; ``W^T C_n_reg W = I_k`` when ``reg > 0``).
        effective_rank: Retained rank of the regularized noise covariance matrix
            ``C_n_reg`` after ``rank_tol`` (adding ``reg > 0`` lifts zero-variance
            or CAR null modes into the retained subspace).
        n_channels: Input channel count.
        n_components: Number of returned components ``k``.
        is_degenerate: ``True`` if the signal or noise covariance vanished or lost rank.
        params: Run parameters and resolved frequency bands.
    """

    filters: np.ndarray
    patterns: np.ndarray
    eigenvalues: np.ndarray
    sources: np.ndarray
    broadband_sources: np.ndarray
    effective_rank: int
    n_channels: int
    n_components: int
    is_degenerate: bool
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "filters": np.asarray(self.filters, dtype=np.float64).tolist(),
            "patterns": np.asarray(self.patterns, dtype=np.float64).tolist(),
            "eigenvalues": np.asarray(self.eigenvalues, dtype=np.float64).tolist(),
            "sources": np.asarray(self.sources, dtype=np.float64).tolist(),
            "broadband_sources": np.asarray(self.broadband_sources, dtype=np.float64).tolist(),
            "effective_rank": int(self.effective_rank),
            "n_channels": int(self.n_channels),
            "n_components": int(self.n_components),
            "is_degenerate": bool(self.is_degenerate),
            "params": deepcopy(self.params),
        }


def ssd(
    data: Any,
    fs: float,
    signal_band_hz: tuple[float, float],
    *,
    noise_band_hz: tuple[float, float] | None = None,
    noise_gap_hz: float = 1.0,
    filter_order: int = 2,
    n_components: int | None = None,
    rank_tol: float = 1e-6,
    reg: float = 0.0,
    edge_trim_samples: int = 0,
    signal_class: Any = _OMITTED,
) -> SSDResult:
    """Extract narrowband oscillatory components via Spatio-Spectral Decomposition.

    Implements SSD (Nikulin, Nolte & Curio, 2011) by solving the rank-reduced
    generalized eigenvalue problem maximizing variance in ``signal_band_hz`` relative
    to flanking broadband variance in ``noise_band_hz`` excluding the expanded stop
    band ``(f_low - noise_gap_hz, f_high + noise_gap_hz)``. Returns spatial filters
    ``W``, Haufe forward activation patterns ``A = C_s W diag(1 / eigenvalues)``
    (Haufe et al., 2014), SNR eigenvalues, and projected source time series.

    Args:
        data: 2-D channel-major ``(n_channels, n_times)`` or 3-D
            ``(n_trials, n_channels, n_times)`` finite real numeric array
            (``n_channels >= 2``, ``n_times >= 16``).
        fs: Sampling frequency in Hz (strictly positive finite scalar).
        signal_band_hz: Target narrowband frequency pair ``(f_low, f_high)`` in Hz
            strictly inside ``(0, fs / 2)``.
        noise_band_hz: Optional outer flanking band ``(n_low, n_high)`` in Hz strictly
            enclosing the expanded stop band inside ``(0, fs / 2)``. Defaults to
            flanking bands of width ``max(2.0, 0.5 * (f_high - f_low))`` clipped inside
            ``(0, fs / 2)``.
        noise_gap_hz: Guard gap in Hz subtracted below ``f_low`` and added above
            ``f_high`` to form the bandstop notch inside the noise signal.
        filter_order: Butterworth SOS filter order (``1 <= filter_order <= 8``).
            Applied forward-backward with :func:`scipy.signal.sosfiltfilt`.
        n_components: Optional maximum number of components to return
            (``1 <= n_components <= n_channels``; capped at ``effective_rank``).
        rank_tol: Relative eigenvalue threshold in ``(0, 1)`` for whitening the noise
            covariance matrix (handles CAR and duplicate-channel rank deficiency).
        reg: Diagonal shrinkage weight in ``[0, 1]`` blending ``C_n`` toward
            ``(trace(C_n) / n_channels) * I``.
        edge_trim_samples: Number of samples trimmed from each end after filtering
            before estimating covariances and returning sources.
        signal_class: Optional signal class tag validated via
            :func:`jnwb._units._check_signal_class`.

    Returns:
        SSDResult: Structured dataclass supporting attribute and mapping access and
        ``.to_dict()``.

    Raises:
        ValueError: If inputs contain non-finite, boolean, complex, or masked values,
            if shapes or frequency bands are invalid, if the trace is too short for
            ``sosfiltfilt`` padding, or if filtering produces non-finite values.

    Notes:
        - Interpret ``patterns`` (not ``filters``) for spatial or laminar depth
          localization because backward filters combine target gain with noise
          suppression (Haufe et al., 2014).
        - ``sources`` and ``broadband_sources`` are projected by ``W`` (scaled in
          flanking-noise SD units when ``reg == 0``, with centered
          ``Var(sources[j]) == eigenvalues[j]``; when ``reg > 0``,
          ``W^T C_n_reg W = I_k``), and are invariant to global input scaling across
          ``1e-200 .. +-1.5e308``. Raw ``filters`` and ``patterns`` saturate outside
          roughly ``float64`` exponent bounds while ``eigenvalues`` and ``sources``
          remain exact.
        - The nominal bandwidth-ratio null approximation holds for wide explicit
          ``noise_band_hz`` on flat spectra; cascaded zero-phase ``sosfiltfilt``
          attenuates narrow default flanks, and ``1/f`` backgrounds weight the
          lower flank more heavily.
        - All-zero, all-constant, or sub-floor out-of-band inputs return
          ``is_degenerate=True`` with empty component arrays rather than raising.

    References:
        Nikulin, V. V., Nolte, G., & Curio, G. (2011). A novel method for reliable
        and fast extraction of neuronal EEG/MEG oscillations on the basis of
        spatio-spectral decomposition. NeuroImage, 55(4), 1528-1535.
        doi:10.1016/j.neuroimage.2011.01.057

        Haufe, S., Meinecke, F., Görgen, K., Dähne, S., Haynes, J.-D., Blankertz, B.,
        & Bießmann, F. (2014). On the interpretation of weight vectors of linear
        models in multivariate neuroimaging. NeuroImage, 87, 96-110.
        doi:10.1016/j.neuroimage.2013.10.067
    """
    func_name = "ssd"
    _check_signal_class(func_name, signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    data_3d, fs_val, is_2d = _validate_ssd_data(data, fs, func_name)
    n_trials, n_ch, n_times = data_3d.shape
    sig_band, noise_band, stop_band, order_val, n_comp_req, tol_val, reg_val, trim_val = _validate_ssd_params(
        n_trials,
        n_ch,
        n_times,
        fs_val,
        signal_band_hz,
        noise_band_hz,
        noise_gap_hz,
        filter_order,
        n_components,
        rank_tol,
        reg,
        edge_trim_samples,
        func_name,
    )
    n_eval = n_times - 2 * trim_val
    params: dict[str, Any] = {
        "fs": float(fs_val),
        "signal_band_hz": [float(sig_band[0]), float(sig_band[1])],
        "noise_band_hz": [float(noise_band[0]), float(noise_band[1])],
        "stop_band_hz": [float(stop_band[0]), float(stop_band[1])],
        "noise_gap_hz": float(noise_gap_hz),
        "filter_order": int(order_val),
        "n_components_requested": None if n_comp_req is None else int(n_comp_req),
        "rank_tol": float(tol_val),
        "reg": float(reg_val),
        "edge_trim_samples": int(trim_val),
        "signal_class": checked_class,
        "input_ndim": 2 if is_2d else 3,
    }

    X_norm, max_log_ac, is_flat = _normalize_dc_and_scale(data_3d)
    if is_flat:
        return _empty_ssd_result(n_ch, n_trials, n_eval, is_2d, params)

    sos_sig = butter(order_val, list(sig_band), btype="bandpass", fs=fs_val, output="sos")
    sos_nbp = butter(order_val, list(noise_band), btype="bandpass", fs=fs_val, output="sos")
    sos_nbs = butter(order_val, list(stop_band), btype="bandstop", fs=fs_val, output="sos")
    try:
        X_s = sosfiltfilt(sos_sig, X_norm, axis=-1)
        X_n = sosfiltfilt(sos_nbs, sosfiltfilt(sos_nbp, X_norm, axis=-1), axis=-1)
    except ValueError as exc:
        raise ValueError(
            f"{func_name}: trace length {n_times} is too short for Butterworth SOS filter padding "
            f"(order={order_val}): {exc}"
        ) from exc

    if not (np.all(np.isfinite(X_s)) and np.all(np.isfinite(X_n))):
        raise ValueError(
            f"{func_name}: Butterworth SOS filter produced non-finite values; lower filter_order or widen bands."
        )

    if trim_val > 0:
        X_s = X_s[:, :, trim_val : n_times - trim_val]
        X_n = X_n[:, :, trim_val : n_times - trim_val]
        X_bb = X_norm[:, :, trim_val : n_times - trim_val]
    else:
        X_bb = X_norm

    Xs_2d = X_s.transpose(1, 0, 2).reshape(n_ch, -1).copy()
    Xn_2d = X_n.transpose(1, 0, 2).reshape(n_ch, -1).copy()
    Xs_2d -= np.mean(Xs_2d, axis=1, keepdims=True)
    Xn_2d -= np.mean(Xn_2d, axis=1, keepdims=True)
    dof = float(Xs_2d.shape[1] - 1)
    Cs = (Xs_2d @ Xs_2d.T) / dof
    Cn = (Xn_2d @ Xn_2d.T) / dof
    Cs = 0.5 * (Cs + Cs.T)
    Cn = 0.5 * (Cn + Cn.T)

    if reg_val > 0.0:
        scale_tr = float(np.trace(Cn)) / float(n_ch)
        Cn_reg = (1.0 - reg_val) * Cn + reg_val * scale_tr * np.eye(n_ch, dtype=np.float64)
    else:
        Cn_reg = Cn

    evals_n, evecs_n = eigh(Cn_reg)
    max_ev_n = float(np.max(evals_n)) if evals_n.size else 0.0
    max_diag_s = float(np.max(np.diag(Cs))) if Cs.size else 0.0
    if max_ev_n <= _EVAL_ZERO_REL * max(1.0, max_diag_s) or max_diag_s <= _EVAL_ZERO_REL * max(1.0, max_ev_n):
        return _empty_ssd_result(n_ch, n_trials, n_eval, is_2d, params)

    keep_n = evals_n > tol_val * max_ev_n
    eff_rank = int(np.count_nonzero(keep_n))
    if eff_rank < 1:
        return _empty_ssd_result(n_ch, n_trials, n_eval, is_2d, params)

    M = evecs_n[:, keep_n] / np.sqrt(evals_n[keep_n])[np.newaxis, :]
    S_red = M.T @ Cs @ M
    S_red = 0.5 * (S_red + S_red.T)
    if not np.all(np.isfinite(S_red)):
        return _empty_ssd_result(n_ch, n_trials, n_eval, is_2d, params)
    evals_s, vecs_s = eigh(S_red)
    order_desc = np.argsort(evals_s)[::-1]
    evals_s = np.maximum(evals_s[order_desc], 0.0)
    vecs_s = vecs_s[:, order_desc]

    k = eff_rank if n_comp_req is None else min(n_comp_req, eff_rank)
    evals_k = evals_s[:k].copy()
    W_norm = M @ vecs_s[:, :k]

    A_raw = Cs @ W_norm
    A_norm = np.zeros_like(A_raw, dtype=np.float64)
    ev_floor = max(float(np.finfo(np.float64).tiny), 1e-12 * float(evals_k[0]))
    for col in range(k):
        if evals_k[col] > ev_floor:
            A_norm[:, col] = A_raw[:, col] / evals_k[col]
    if not (np.all(np.isfinite(W_norm)) and np.all(np.isfinite(A_norm))):
        return _empty_ssd_result(n_ch, n_trials, n_eval, is_2d, params)

    # Deterministic sign convention anchored to largest-magnitude forward pattern entry.
    for col in range(k):
        ref_vec = A_norm[:, col] if np.any(A_norm[:, col] != 0.0) else W_norm[:, col]
        anchor = int(np.argmax(np.abs(ref_vec)))
        if ref_vec[anchor] < 0.0:
            W_norm[:, col] = -W_norm[:, col]
            A_norm[:, col] = -A_norm[:, col]

    sources_3d = np.einsum("ck,tcn->tkn", W_norm, X_s)
    bb_3d = np.einsum("ck,tcn->tkn", W_norm, X_bb)
    if is_2d:
        sources_out = sources_3d[0]
        bb_out = bb_3d[0]
    else:
        sources_out = sources_3d
        bb_out = bb_3d

    filters_out = _rescale_array_log(W_norm, -max_log_ac)
    patterns_out = _rescale_array_log(A_norm, max_log_ac)

    return SSDResult(
        filters=filters_out,
        patterns=patterns_out,
        eigenvalues=evals_k,
        sources=sources_out,
        broadband_sources=bb_out,
        effective_rank=eff_rank,
        n_channels=int(n_ch),
        n_components=int(k),
        is_degenerate=False,
        params=params,
    )
