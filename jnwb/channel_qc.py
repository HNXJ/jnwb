"""Unified multichannel LFP channel quality assessment (`jnwb.channel_qc`).

Evaluates multichannel recordings `(n_channels, n_samples)` or epoched
`(n_channels, n_epochs, n_samples)` across six ordered criteria:

1. Non-finite samples (`nonfinite`)
2. Flatline / stuck-sample contacts (`flatline`)
3. Rail clipping / saturation (`clipped`)
4. Bridged / shorted contact pairs (`bridged`)
5. Narrowband line noise (`line_noise`, when ``line_freq_hz`` is provided)
6. Leave-bad-out robust neighbor correlation and band power outliers
   (`neighbor_corr`, `power_outlier`)

References:
    Bigdely-Shamlo, N., et al. (2015). The PREP pipeline: standardized
    preprocessing for large-scale EEG analysis. Front. Neuroinform.
    doi:10.3389/fninf.2015.00016 -- multichannel bad-channel screening criteria.
    Leys, C., et al. (2013). Detecting outliers: do not use standard deviation
    around the mean, use absolute deviation around the median. J. Exp. Soc.
    Psychol. doi:10.1016/j.jesp.2013.03.013 -- median/MAD robust z-score.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple
import warnings

import numpy as np
from scipy import signal

from ._dictlike import DictAccessMixin
from ._layout import require_channel_major
from ._units import require_positive_fs
from .spectral._reference import _require_channel_permutation


@dataclass(frozen=True)
class ChannelQualityReport(DictAccessMixin):
    """Per-channel quality metrics, criterion flags, and composite masks.

    Attributes:
        bad_mask: ``(n_channels,)`` boolean mask, ``True`` for any flagged or
            known-bad contact.
        usable_mask: ``(n_channels,)`` boolean mask, ``~bad_mask``.
        known_bad_mask: ``(n_channels,)`` boolean mask of caller-supplied bads.
        nonfinite_mask: ``(n_channels,)`` boolean mask of contacts with NaN/Inf.
        flatline_mask: ``(n_channels,)`` boolean mask of flat/stuck contacts.
        clipped_mask: ``(n_channels,)`` boolean mask of rail-clipped contacts.
        bridged_mask: ``(n_channels,)`` boolean mask of shorted/bridged contacts.
        line_noise_mask: ``(n_channels,)`` boolean mask of line-noise outliers.
        neighbor_corr_mask: ``(n_channels,)`` boolean mask of low neighbor-corr contacts.
        power_outlier_mask: ``(n_channels,)`` boolean mask of log-power outliers.
        neighbor_correlation: ``(n_channels,)`` mean correlation with usable neighbors.
        neighbor_corr_z: ``(n_channels,)`` leave-bad-out robust z of neighbor correlation.
        log_power: ``(n_channels,)`` log10 mean PSD in ``power_band_hz``.
        power_z: ``(n_channels,)`` leave-bad-out robust z of ``log_power``.
        line_noise_ratio: ``(n_channels,)`` line-to-flanking PSD ratio (NaN if unchecked).
        clip_fraction: ``(n_channels,)`` fraction of samples in clipped rail runs.
        flatline_fraction: ``(n_channels,)`` fraction of samples in constant runs.
        bridged_pairs: Tuple of ``(i, j)`` index pairs flagged as bridged.
        reasons: Per-channel tuple of triggered criterion names.
        n_channels: Total number of channels.
        n_bad: Count of channels with ``bad_mask == True``.
        fs: Sampling rate in Hz.
        line_freq_hz: Line frequency in Hz if checked, else ``None``.
    """

    bad_mask: np.ndarray
    usable_mask: np.ndarray
    known_bad_mask: np.ndarray
    nonfinite_mask: np.ndarray
    flatline_mask: np.ndarray
    clipped_mask: np.ndarray
    bridged_mask: np.ndarray
    line_noise_mask: np.ndarray
    neighbor_corr_mask: np.ndarray
    power_outlier_mask: np.ndarray
    neighbor_correlation: np.ndarray
    neighbor_corr_z: np.ndarray
    log_power: np.ndarray
    power_z: np.ndarray
    line_noise_ratio: np.ndarray
    clip_fraction: np.ndarray
    flatline_fraction: np.ndarray
    bridged_pairs: Tuple[Tuple[int, int], ...]
    reasons: Tuple[Tuple[str, ...], ...]
    n_channels: int
    n_bad: int
    fs: float
    line_freq_hz: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert report to a dictionary."""
        return {name: getattr(self, name) for name in self.__dataclass_fields__}


def _leave_bad_out_robust_z(values: np.ndarray, exclude_mask: np.ndarray) -> np.ndarray:
    """Robust median/MAD z-score calibrated on ``~exclude_mask & finite`` values."""
    vals = np.asarray(values, dtype=float)
    finite = np.isfinite(vals)
    ref_mask = finite & (~np.asarray(exclude_mask, dtype=bool))
    if not np.any(ref_mask):
        ref_mask = finite
    if not np.any(ref_mask):
        return np.full_like(vals, np.nan)
    ref = vals[ref_mask]
    med = float(np.median(ref))
    magnitude = np.finfo(float).eps * max(1.0, float(np.max(np.abs(ref))))
    mad = float(np.median(np.abs(ref - med))) * 1.4826
    if mad > magnitude:
        scale = mad
    else:
        sd = float(np.std(ref))
        if sd <= magnitude:
            out = np.zeros_like(vals)
            out[~finite] = np.nan
            return out
        scale = sd
    out = np.full_like(vals, np.nan)
    out[finite] = (vals[finite] - med) / scale
    return out


def _constant_run_fraction(trace: np.ndarray, min_run_samples: int) -> float:
    """Fraction of samples in constant runs of length >= ``min_run_samples``."""
    n = trace.shape[0]
    if n < 2 or float(np.ptp(trace)) == 0.0:
        return 1.0
    if min_run_samples <= 1:
        return 0.0
    same = trace[1:] == trace[:-1]
    padded = np.r_[False, same, False]
    starts = np.flatnonzero(~padded[:-1] & padded[1:])
    stops = np.flatnonzero(padded[:-1] & ~padded[1:]) + 1
    lengths = stops - starts
    flagged_samples = int(lengths[lengths >= min_run_samples].sum())
    return float(flagged_samples / n)


def _rail_clip_fraction(trace: np.ndarray, min_run_samples: int = 3) -> float:
    """Fraction of samples in consecutive runs at the trace's min or max rail."""
    n = trace.shape[0]
    if n < min_run_samples:
        return 0.0
    lo, hi = float(np.min(trace)), float(np.max(trace))
    if lo == hi:
        return 0.0
    at_rail = (trace == lo) | (trace == hi)
    padded = np.r_[False, at_rail, False]
    starts = np.flatnonzero(~padded[:-1] & padded[1:])
    stops = np.flatnonzero(padded[:-1] & ~padded[1:])
    lengths = stops - starts
    return float(lengths[lengths >= min_run_samples].sum() / n)


def _decimate_for_corr(traces: np.ndarray, fs: float, target_fs: float) -> np.ndarray:
    """Cascade IIR decimation down to ``target_fs`` when ``fs > target_fs``."""
    q = max(1, int(round(fs / target_fs)))
    if q <= 1 or traces.shape[-1] <= 27:
        return traces
    cur = traces
    rem = q
    while rem > 1:
        step = 8 if rem > 8 else rem
        if rem > 8:
            for cand in range(8, 1, -1):
                if rem % cand == 0:
                    step = cand
                    break
        if cur.shape[-1] <= max(27, 3 * step):
            break
        cur = signal.decimate(cur, step, axis=-1, ftype="iir", zero_phase=True)
        rem //= step
    return cur


def _resolve_order(
    n_channels: int,
    probe_geometry: Any,
    channel_order: Optional[np.ndarray],
) -> np.ndarray:
    """Resolve 1-D depth permutation of length ``n_channels``."""
    if probe_geometry is not None:
        order = np.asarray(probe_geometry.linear_order, dtype=int)
        if order.shape[0] != n_channels:
            raise ValueError(
                f"assess_channel_quality: probe_geometry has {order.shape[0]} contacts, "
                f"expected {n_channels}."
            )
        return _require_channel_permutation(order, n_channels, "assess_channel_quality")
    if channel_order is not None:
        return _require_channel_permutation(channel_order, n_channels, "assess_channel_quality")
    return np.arange(n_channels, dtype=int)


def _validate_qc_inputs(
    data: np.ndarray,
    fs: float,
    probe_geometry: Any,
    channel_order: Optional[np.ndarray],
    bad_channel_mask: Optional[np.ndarray],
    line_freq_hz: Optional[float],
    flatline_run_s: float,
    clip_fraction_thresh: float,
    bridged_corr_thresh: float,
    bridged_diff_ratio: float,
    line_noise_ratio_thresh: float,
    neighbor_contacts: int,
    min_neighbor_corr_z: float,
    max_power_z: float,
    power_band_hz: Optional[Tuple[float, float]],
    correlation_fs_hz: float,
) -> Tuple[float, np.ndarray, int, Optional[float], float, float, np.ndarray, np.ndarray]:
    """Validate inputs and thresholds for :func:`assess_channel_quality`."""
    fs_val = require_positive_fs(fs, "assess_channel_quality")
    arr = np.asarray(data, dtype=float)
    if arr.ndim not in (2, 3):
        raise ValueError(
            f"assess_channel_quality: data must be 2-D (C, T) or 3-D (C, E, T), got shape {arr.shape}."
        )
    require_channel_major(arr, 0, "assess_channel_quality", argument="data")
    n_ch = arr.shape[0]
    if n_ch < 3:
        raise ValueError(f"assess_channel_quality requires at least 3 channels, got {n_ch}.")
    if arr.shape[-1] < 4:
        raise ValueError(
            f"assess_channel_quality requires at least 4 time samples, got {arr.shape[-1]}."
        )
    if isinstance(neighbor_contacts, bool) or int(neighbor_contacts) < 1:
        raise ValueError(
            f"assess_channel_quality: neighbor_contacts must be >= 1, got {neighbor_contacts!r}."
        )
    n_nbr = int(neighbor_contacts)
    _check_positive_finite_qc_scalars(
        correlation_fs_hz=correlation_fs_hz,
        flatline_run_s=flatline_run_s,
        clip_fraction_thresh=clip_fraction_thresh,
        bridged_diff_ratio=bridged_diff_ratio,
        line_noise_ratio_thresh=line_noise_ratio_thresh,
        max_power_z=max_power_z,
    )
    if isinstance(bridged_corr_thresh, bool) or not (np.isfinite(bridged_corr_thresh) and 0.0 < bridged_corr_thresh <= 1.0):
        raise ValueError(
            f"assess_channel_quality: bridged_corr_thresh must be finite in (0, 1], got {bridged_corr_thresh!r}."
        )
    if isinstance(min_neighbor_corr_z, bool) or not np.isfinite(min_neighbor_corr_z):
        raise ValueError(
            f"assess_channel_quality: min_neighbor_corr_z must be finite, got {min_neighbor_corr_z!r}."
        )
    lf: Optional[float] = None
    if line_freq_hz is not None:
        lf = float(line_freq_hz)
        if not np.isfinite(lf) or lf <= 0.0 or lf >= 0.5 * fs_val:
            raise ValueError(
                f"assess_channel_quality: line_freq_hz must be in (0, fs/2), got {line_freq_hz!r} for fs={fs_val}."
            )
    if power_band_hz is None:
        p_lo, p_hi = min(50.0, 0.2 * fs_val), min(150.0, 0.45 * fs_val)
    else:
        p_lo, p_hi = float(power_band_hz[0]), float(power_band_hz[1])
        if not (np.isfinite(p_lo) and np.isfinite(p_hi)) or p_lo <= 0.0 or p_lo >= p_hi or p_hi >= 0.5 * fs_val:
            raise ValueError(
                f"assess_channel_quality: power_band_hz must satisfy 0 < lo < hi < fs/2, got {power_band_hz!r}."
            )
    if bad_channel_mask is None:
        known_bad = np.zeros(n_ch, dtype=bool)
    else:
        known_bad = np.asarray(bad_channel_mask, dtype=bool)
        if known_bad.shape != (n_ch,):
            raise ValueError(
                f"assess_channel_quality: bad_channel_mask must have shape ({n_ch},), got {known_bad.shape}."
            )
    order = _resolve_order(n_ch, probe_geometry, channel_order)
    return fs_val, arr, n_nbr, lf, p_lo, p_hi, known_bad, order


def _check_positive_finite_qc_scalars(**scalars: float) -> None:
    """Validate that scalar QC thresholds are non-bool, finite, and strictly positive."""
    for name, val in scalars.items():
        if isinstance(val, bool) or not (np.isfinite(val) and val > 0.0):
            raise ValueError(
                f"assess_channel_quality: {name} must be finite and > 0, got {val!r}."
            )


def _detect_flatline_and_clipped(
    flat_2d: np.ndarray,
    nonfinite: np.ndarray,
    fs_val: float,
    flatline_run_s: float,
    clip_fraction_thresh: float,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Detect flatline/stuck-sample and rail-clipped channels."""
    n_ch = flat_2d.shape[0]
    min_run = max(2, int(round(float(flatline_run_s) * fs_val)))
    flatline_frac = np.zeros(n_ch, dtype=float)
    flatline = np.zeros(n_ch, dtype=bool)
    clip_frac = np.zeros(n_ch, dtype=float)
    clipped = np.zeros(n_ch, dtype=bool)
    finite_idx = np.flatnonzero(~nonfinite)
    if finite_idx.size == 0:
        return flatline_frac, flatline, clip_frac, clipped
    is_zero_ptp = np.ptp(flat_2d[finite_idx], axis=1) == 0.0
    for pos, c in enumerate(finite_idx):
        if is_zero_ptp[pos]:
            flatline_frac[c] = _constant_run_fraction(flat_2d[c], min_run)
            flatline[c] = True
            continue
        frac = _constant_run_fraction(flat_2d[c], min_run)
        flatline_frac[c] = frac
        if frac >= 0.5:
            flatline[c] = True
            continue
        cf = _rail_clip_fraction(flat_2d[c], min_run_samples=3)
        clip_frac[c] = cf
        if cf >= clip_fraction_thresh:
            clipped[c] = True
    return flatline_frac, flatline, clip_frac, clipped


def _detect_bridged_pairs(
    flat_2d: np.ndarray,
    exclude: np.ndarray,
    bridged_corr_thresh: float,
    bridged_diff_ratio: float,
) -> Tuple[np.ndarray, List[Tuple[int, int]]]:
    """Detect bridged / shorted channel pairs among non-excluded channels."""
    n_ch = flat_2d.shape[0]
    bridged = np.zeros(n_ch, dtype=bool)
    bridged_pairs: List[Tuple[int, int]] = []
    cand = np.flatnonzero(~exclude)
    if cand.size < 2:
        return bridged, bridged_pairs
    sub = flat_2d[cand]
    sds = np.std(sub, axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        cmat = np.corrcoef(sub)
    for ii in range(cand.size):
        for jj in range(ii + 1, cand.size):
            if cmat[ii, jj] < bridged_corr_thresh:
                continue
            max_sd = max(float(sds[ii]), float(sds[jj]))
            diff_sd = float(np.std(sub[ii] - sub[jj]))
            if max_sd > 0.0 and (diff_sd / max_sd) <= bridged_diff_ratio:
                ci, cj = int(cand[ii]), int(cand[jj])
                bridged[ci] = True
                bridged[cj] = True
                bridged_pairs.append((ci, cj))
    return bridged, bridged_pairs


def _compute_qc_psd_metrics(
    arr: np.ndarray,
    psd_cand: np.ndarray,
    fs_val: float,
    nperseg: Optional[int],
    p_lo: float,
    p_hi: float,
    lf: Optional[float],
    line_noise_ratio_thresh: float,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, Optional[float]]:
    """Compute Welch band log-power and line-noise ratio metrics."""
    n_ch = arr.shape[0]
    nseg = max(4, int(min(arr.shape[-1], 512 if nperseg is None else int(nperseg))))
    line_ratio = np.full(n_ch, np.nan, dtype=float)
    line_mask = np.zeros(n_ch, dtype=bool)
    log_power = np.full(n_ch, np.nan, dtype=float)
    reported_lf = lf
    if psd_cand.size == 0:
        return log_power, line_ratio, line_mask, reported_lf

    freqs_w, pxx = signal.welch(arr[psd_cand], fs=fs_val, nperseg=nseg, axis=-1)
    if pxx.ndim == 3:
        pxx = np.mean(pxx, axis=1)
    band_sel = (freqs_w >= p_lo) & (freqs_w <= p_hi)
    if np.any(band_sel):
        mean_p = np.mean(pxx[:, band_sel], axis=1)
        for idx_k, ch_psd in enumerate(psd_cand):
            log_power[ch_psd] = float(np.log10(mean_p[idx_k])) if mean_p[idx_k] > 0.0 else -np.inf
    if lf is not None:
        in_line = (freqs_w >= max(0.0, lf - 1.5)) & (freqs_w <= min(0.5 * fs_val, lf + 1.5))
        flank = (
            ((freqs_w >= max(0.0, lf - 8.0)) & (freqs_w <= max(0.0, lf - 3.0)))
            | ((freqs_w >= min(0.5 * fs_val, lf + 3.0)) & (freqs_w <= min(0.5 * fs_val, lf + 8.0)))
        )
        if np.any(in_line) and np.any(flank):
            for idx_k, ch_idx in enumerate(psd_cand):
                bg = float(np.median(pxx[idx_k, flank]))
                pk = float(np.max(pxx[idx_k, in_line]))
                ratio = pk / bg if bg > 0.0 else (np.inf if pk > 0.0 else 1.0)
                line_ratio[ch_idx] = ratio
                if ratio >= line_noise_ratio_thresh:
                    line_mask[ch_idx] = True
        else:
            warnings.warn(
                f"assess_channel_quality: Welch resolution (df={fs_val / nseg:.2f} Hz) is too coarse "
                f"to resolve flanking bands around line_freq_hz={lf:g} Hz; skipping line-noise check.",
                RuntimeWarning,
                stacklevel=3,
            )
            reported_lf = None
    return log_power, line_ratio, line_mask, reported_lf


def _compute_neighbor_corr(
    arr: np.ndarray,
    fs_val: float,
    correlation_fs_hz: float,
    order: np.ndarray,
    n_nbr: int,
    corr_cand: np.ndarray,
    exclude_nbr: np.ndarray,
) -> np.ndarray:
    """Compute median Pearson correlation to non-excluded neighboring contacts."""
    n_ch = arr.shape[0]
    nbr_corr = np.full(n_ch, np.nan, dtype=float)
    if not np.any(corr_cand):
        return nbr_corr
    keep_idx = np.flatnonzero(corr_cand | ~exclude_nbr)
    if keep_idx.size < 2:
        return nbr_corr
    dec = _decimate_for_corr(arr[keep_idx], fs_val, correlation_fs_hz).reshape(keep_idx.size, -1)
    with np.errstate(divide="ignore", invalid="ignore"):
        sub_cmat = np.corrcoef(dec)
    local_idx = np.full(n_ch, -1, dtype=int)
    local_idx[keep_idx] = np.arange(keep_idx.size)
    inv_pos = np.empty(n_ch, dtype=int)
    inv_pos[order] = np.arange(n_ch)
    for ch_idx in np.flatnonzero(corr_cand):
        pos = inv_pos[ch_idx]
        lo_p = max(0, pos - n_nbr)
        hi_p = min(n_ch, pos + n_nbr + 1)
        nbr_local = [
            local_idx[int(order[p])]
            for p in range(lo_p, hi_p)
            if p != pos and not exclude_nbr[int(order[p])]
        ]
        if nbr_local:
            vals = sub_cmat[local_idx[ch_idx], nbr_local]
            vals = vals[np.isfinite(vals)]
            if vals.size > 0:
                nbr_corr[ch_idx] = float(np.median(vals))
    return nbr_corr


def _build_qc_reasons(
    n_ch: int,
    masks: Sequence[Tuple[str, np.ndarray]],
) -> Tuple[Tuple[str, ...], ...]:
    """Assemble ordered per-channel failure reason tuples from boolean criterion masks."""
    reasons: List[Tuple[str, ...]] = []
    for c in range(n_ch):
        reasons.append(tuple(name for name, mask in masks if mask[c]))
    return tuple(reasons)


def assess_channel_quality(
    data: np.ndarray,
    fs: float,
    *,
    probe_geometry: Any = None,
    channel_order: Optional[np.ndarray] = None,
    bad_channel_mask: Optional[np.ndarray] = None,
    line_freq_hz: Optional[float] = None,
    flatline_run_s: float = 0.5,
    clip_fraction_thresh: float = 0.01,
    bridged_corr_thresh: float = 0.995,
    bridged_diff_ratio: float = 0.05,
    line_noise_ratio_thresh: float = 10.0,
    neighbor_contacts: int = 2,
    min_neighbor_corr_z: float = -3.5,
    max_power_z: float = 3.5,
    power_band_hz: Optional[Tuple[float, float]] = None,
    correlation_fs_hz: float = 250.0,
    nperseg: Optional[int] = None,
) -> ChannelQualityReport:
    """Assess multichannel LFP quality across six ordered physical and statistical criteria.

    Args:
        data: LFP array of shape ``(n_channels, n_samples)`` or
            ``(n_channels, n_epochs, n_samples)``, with at least 3 channels.
        fs: Sampling rate in Hz (strictly positive finite).
        probe_geometry: Optional ``ProbeGeometry`` providing ``linear_order``.
        channel_order: Optional 1-D integer permutation giving shaft depth order.
        bad_channel_mask: Optional ``(n_channels,)`` boolean mask of known bad contacts.
        line_freq_hz: Optional mains line frequency in Hz (e.g., ``50.0`` or ``60.0``).
            Must satisfy ``0 < line_freq_hz < fs / 2`` when provided.
        flatline_run_s: Minimum constant-run duration in seconds to flag flatline contacts.
        clip_fraction_thresh: Minimum fraction of rail-clipped samples to flag clipping.
        bridged_corr_thresh: Minimum pairwise Pearson correlation to flag bridged contacts.
        bridged_diff_ratio: Maximum normalized difference SD ``std(x_i - x_j) / max(sd_i, sd_j)``
            to flag bridged contacts.
        line_noise_ratio_thresh: Minimum line-to-flanking PSD ratio to flag line noise.
        neighbor_contacts: Number of adjacent contacts on each side in shaft order.
        min_neighbor_corr_z: Leave-bad-out robust z-score below which neighbor correlation flags.
        max_power_z: Leave-bad-out robust ``|z|`` above which log band power flags.
        power_band_hz: Optional ``(low_hz, high_hz)`` band for power outlier detection.
            Defaults to ``(min(50.0, 0.2 * fs), min(150.0, 0.45 * fs))``.
        correlation_fs_hz: Target sampling rate in Hz for neighbor correlation.
        nperseg: Optional Welch segment length in samples.

    Returns:
        :class:`ChannelQualityReport` containing composite ``bad_mask``, ``usable_mask``,
        per-criterion masks, metrics, and per-channel ``reasons``.

    Raises:
        ValueError: On invalid array shape, fewer than 3 channels, invalid ``fs``, invalid
            ``line_freq_hz`` or ``power_band_hz``, invalid ``bad_channel_mask`` shape, or
            non-positive thresholds.

    References:
        Bigdely-Shamlo et al. (2015), *Front. Neuroinform.*, doi:10.3389/fninf.2015.00016.
        Leys et al. (2013), *J. Exp. Soc. Psychol.*, doi:10.1016/j.jesp.2013.03.013.
    """
    fs_val, arr, n_nbr, lf, p_lo, p_hi, known_bad, order = _validate_qc_inputs(
        data=data,
        fs=fs,
        probe_geometry=probe_geometry,
        channel_order=channel_order,
        bad_channel_mask=bad_channel_mask,
        line_freq_hz=line_freq_hz,
        flatline_run_s=flatline_run_s,
        clip_fraction_thresh=clip_fraction_thresh,
        bridged_corr_thresh=bridged_corr_thresh,
        bridged_diff_ratio=bridged_diff_ratio,
        line_noise_ratio_thresh=line_noise_ratio_thresh,
        neighbor_contacts=neighbor_contacts,
        min_neighbor_corr_z=min_neighbor_corr_z,
        max_power_z=max_power_z,
        power_band_hz=power_band_hz,
        correlation_fs_hz=correlation_fs_hz,
    )
    n_ch = arr.shape[0]
    flat_2d = arr.reshape(n_ch, -1)

    # 1. Non-finite
    nonfinite = ~np.all(np.isfinite(flat_2d), axis=1)

    # 2–3. Flatline / stuck-sample and rail clipping
    flatline_frac, flatline, clip_frac, clipped = _detect_flatline_and_clipped(
        flat_2d, nonfinite, fs_val, flatline_run_s, clip_fraction_thresh
    )

    # 4. Bridged / shorted pairs
    bridged, bridged_pairs = _detect_bridged_pairs(
        flat_2d, nonfinite | flatline | clipped, bridged_corr_thresh, bridged_diff_ratio
    )

    # 5. Welch PSD for line noise and band power
    log_power, line_ratio, line_mask, reported_lf = _compute_qc_psd_metrics(
        arr, np.flatnonzero(~(nonfinite | flatline)), fs_val, nperseg, p_lo, p_hi, lf, line_noise_ratio_thresh
    )
    ref_exclude = known_bad | nonfinite | flatline | clipped | bridged | line_mask
    power_z = _leave_bad_out_robust_z(log_power, ref_exclude)
    power_mask = np.isfinite(power_z) & (np.abs(power_z) > max_power_z)

    # 6. Neighbor correlation on decimated traces (excluding all previously flagged bad contacts)
    exclude_nbr = ref_exclude | power_mask
    nbr_corr = _compute_neighbor_corr(
        arr, fs_val, correlation_fs_hz, order, n_nbr, ~(nonfinite | flatline), exclude_nbr
    )
    nbr_z = _leave_bad_out_robust_z(nbr_corr, exclude_nbr)
    nbr_mask = np.isfinite(nbr_z) & (nbr_z < min_neighbor_corr_z)

    bad_mask = exclude_nbr | nbr_mask
    usable_mask = ~bad_mask
    reasons = _build_qc_reasons(
        n_ch,
        (
            ("known_bad", known_bad),
            ("nonfinite", nonfinite),
            ("flatline", flatline),
            ("clipped", clipped),
            ("bridged", bridged),
            ("line_noise", line_mask),
            ("neighbor_corr", nbr_mask),
            ("power_outlier", power_mask),
        ),
    )

    return ChannelQualityReport(
        bad_mask=bad_mask,
        usable_mask=usable_mask,
        known_bad_mask=known_bad,
        nonfinite_mask=nonfinite,
        flatline_mask=flatline,
        clipped_mask=clipped,
        bridged_mask=bridged,
        line_noise_mask=line_mask,
        neighbor_corr_mask=nbr_mask,
        power_outlier_mask=power_mask,
        neighbor_correlation=nbr_corr,
        neighbor_corr_z=nbr_z,
        log_power=log_power,
        power_z=power_z,
        line_noise_ratio=line_ratio,
        clip_fraction=clip_frac,
        flatline_fraction=flatline_frac,
        bridged_pairs=tuple(bridged_pairs),
        reasons=tuple(reasons),
        n_channels=n_ch,
        n_bad=int(bad_mask.sum()),
        fs=fs_val,
        line_freq_hz=reported_lf,
    )
