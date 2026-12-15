"""
jnwb.laminar_curation -- curation of a laminar LFP recording and layer labels from it.

Composable parts and one orchestrator:

- :func:`detect_bad_channels`: contacts whose broadband signal decorrelates from their
  neighbors or whose power is an outlier along the shaft.
- :func:`interpolate_channel_runs`: linear interpolation across short runs of bad contacts.
- :func:`evoked_csd_sink`: the evoked current-source-density sink along the shaft.
- :func:`fuse_laminar_anchors`: one anchor and a grade from the vFLIP2, vFLIP, spectral-motif,
  xFLIP and CSD estimates and from their stability across trial windows.
- :func:`curate_and_label`: the parts in order, returning a :class:`LaminarCurationResult`
  with a label for every contact: ``"superficial"``, ``"input"``, ``"deep"``, ``"WM"``
  (white matter), ``"outside_cortex"`` or ``"na"``.

Every width is in micrometers (um) and needs the contact pitch. The numeric defaults are
working values from 25 and 40 um laminar probes in macaque cortex, not values from the
literature; each is a parameter. Positions are measured from the first contact of the
channel order supplied, the frame of ``VFlipResult.crossover_depth_um``.

References:
    Mendoza-Halliday, D., et al. (2024). A ubiquitous spectrolaminar motif of local field
    potential power across the primate cortex. Nature Neuroscience.
    doi:10.1038/s41593-023-01554-7 -- the 10-19 Hz and 75-150 Hz bands of the spectral
    motif.
    Mitzdorf, U. (1985). Current source-density method and application in cat cerebral
    cortex: investigation of evoked potentials and EEG phenomena. Physiological Reviews
    65(1), 37-100. doi:10.1152/physrev.1985.65.1.37 -- the CSD as the negative second
    spatial derivative of the potential, a sink being a negative CSD.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy import signal
from scipy.ndimage import gaussian_filter1d

from ._bins import refuse_infinite
from ._dictlike import DictAccessMixin
from ._rng import DEFAULT_SEED, RNGLike, resolve_rng
from ._units import require_positive_fs
from .laminar import VFlip2Result, VFlipResult, XFlipResult, vflip, vflip2_from_lfp, xflip
from .spectral import voltage_curvature_1d

LABELS: Tuple[str, ...] = ("superficial", "input", "deep", "WM", "outside_cortex", "na")

#: Bands of the spectral motif (alpha-beta deep, gamma superficial), Hz; Mendoza-Halliday 2024.
MOTIF_BAND_LOW_HZ: Tuple[float, float] = (10.0, 19.0)
MOTIF_BAND_HIGH_HZ: Tuple[float, float] = (75.0, 150.0)

#: Default Welch segment length, samples, of every PSD here: at 500 Hz it resolves about
#: 1 Hz, finer than the 10-19 Hz motif band is wide. A working value.
WELCH_NPERSEG: int = 512

#: Default rate, Hz, the neighbor correlations are taken at: downsampling cuts cost
#: while preserving low-frequency LFP synchrony. A working value.
CORRELATION_FS_HZ: float = 100.0

#: Default band, Hz, of the power criterion of bad-contact detection: the motif bands'
#: span, so it needs ``fs`` above 300 Hz. A working value.
POWER_BAND_HZ: Tuple[float, float] = (1.0, 150.0)

#: Agreement threshold, contact spacings, between the vFLIP2 and vFLIP crossovers: the
#: 95th percentile of the ``|vFLIP2 - vFLIP|`` gap across 400 null (``snr=0``) draws with
#: both acceptance gates open; 117 draws define a gap. Calibrated, not chosen: see
#: ``artifacts/benchmarks/calibration/vflip2_separation_0.2.14.md``.
VFLIP2_VFLIP_AGREEMENT_T_CONTACTS: float = 22.80021486236819

#: Floor on a range before a profile is rescaled to [0, 1] by it; a numerical guard, no
#: external source.
_RANGE_FLOOR = 1e-30


def _robust_z_std_fallback(values: np.ndarray) -> np.ndarray:
    """Median/MAD z-score; the standard deviation stands in for a zero MAD."""
    values = np.asarray(values, dtype=float)
    finite = np.isfinite(values)
    if not np.any(finite):
        return np.full_like(values, np.nan)
    vals = values[finite]
    med = float(np.median(vals))
    magnitude = np.finfo(float).eps * float(np.max(np.abs(vals)))
    mad = float(np.median(np.abs(vals - med))) * 1.4826
    if mad > magnitude:
        scale = mad
    else:
        sd = float(np.std(vals))
        if sd <= magnitude:
            out = np.zeros_like(values)
            out[~finite] = np.nan
            return out
        scale = sd
    out = np.full_like(values, np.nan)
    out[finite] = (vals - med) / scale
    return out


def _runs(mask: np.ndarray) -> List[Tuple[int, int]]:
    """Half-open ``(start, stop)`` index runs where ``mask`` is True."""
    d = np.diff(np.r_[0, np.asarray(mask, dtype=int), 0])
    return list(zip(np.flatnonzero(d == 1).tolist(), np.flatnonzero(d == -1).tolist()))


def _check_pitch(pitch_um: float) -> float:
    pitch = float(pitch_um)
    if not np.isfinite(pitch) or pitch <= 0:
        raise ValueError(f"pitch_um must be positive and finite, got {pitch_um!r}")
    return pitch


def _check_channels_first(data: np.ndarray, name: str, ndim: Tuple[int, ...]) -> np.ndarray:
    arr = np.asarray(data, dtype=float)
    if arr.ndim not in ndim:
        raise ValueError(f"{name} must have {' or '.join(map(str, ndim))} dimensions "
                         f"(channels first), got {arr.ndim}")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} holds non-finite values; mark the contact bad or drop it first")
    return arr


def _local_neighbor_correlation(corr: np.ndarray, bad: np.ndarray, window: int) -> np.ndarray:
    """Median correlation of each contact with the good contacts within ``window`` of it.

    A pair whose correlation is undefined (a constant contact) is left out of the median, so a
    dead contact leaves its neighbours' values defined instead of making them NaN.
    """
    n = len(corr)
    out = np.full(n, np.nan)
    for i in range(n):
        lo, hi = max(0, i - window), min(n, i + window + 1)
        if hi - lo < 2 * window + 1:  # near an end: take the nearest 2*window+1 contacts
            lo, hi = (0, min(n, 2 * window + 1)) if lo == 0 else (max(0, n - 2 * window - 1), n)
        picks = corr[i, [m for m in range(lo, hi) if m != i and not bad[m]]]
        picks = picks[np.isfinite(picks)]
        out[i] = np.median(picks) if picks.size else np.nan
    return out


def _detect_bad_channels_core(
    data: np.ndarray,
    fs: float,
    *,
    neighbor_contacts: int = 2,
    min_neighbor_corr_z: float = -4.0,
    max_power_z: float = 5.0,
    power_band_hz: Tuple[float, float] = POWER_BAND_HZ,
    correlation_fs_hz: float = CORRELATION_FS_HZ,
    max_iterations: int = 4,
    nperseg: int = WELCH_NPERSEG,
    return_intermediates: bool = False,
) -> Any:
    """Core bad-channel detector, optionally returning Welch PSDs and decimated arrays."""
    arr = _check_channels_first(data, "data", (2, 3))
    fs = require_positive_fs(fs, "detect_bad_channels")
    lo_hz, hi_hz = float(power_band_hz[0]), float(power_band_hz[1])
    if not (0 <= lo_hz < hi_hz < fs / 2):
        raise ValueError(f"power_band_hz must satisfy 0 <= low < high < fs/2, got {power_band_hz!r}")
    if neighbor_contacts < 1 or max_iterations < 1:
        raise ValueError("neighbor_contacts and max_iterations must be at least 1")
    n = arr.shape[0]
    if n < 3:
        raise ValueError(f"need at least 3 contacts, got {n}")
    epochs = arr if arr.ndim == 3 else arr[:, None, :]
    freqs, epoch_psd = signal.welch(epochs, fs=fs, nperseg=min(int(nperseg), epochs.shape[-1]), axis=-1)
    psd = epoch_psd.mean(axis=1)
    sel = (freqs >= lo_hz) & (freqs <= hi_hz)
    if not sel.any():
        raise ValueError("no PSD bin falls in power_band_hz; lengthen the epochs or widen the band")
    reduced = _decimated_for_correlation(epochs, fs, correlation_fs_hz)
    # A dead contact is the input this detector exists for: its log power is -inf and its
    # correlation undefined, and both flag it below, so neither warns.
    with np.errstate(divide="ignore", invalid="ignore"):
        log_power = np.log10(psd[:, sel].mean(axis=1))
        corr = np.corrcoef(reduced.reshape(n, -1))
    bad = np.zeros(n, dtype=bool)
    local = np.full(n, np.nan)
    for _ in range(int(max_iterations)):
        local = _local_neighbor_correlation(corr, bad, int(neighbor_contacts))
        new = (_robust_z_std_fallback(local) < min_neighbor_corr_z) | (np.abs(_robust_z_std_fallback(log_power)) > max_power_z) \
            | ~np.isfinite(local)
        if np.array_equal(new, bad):
            break
        bad = new
    det = {"bad_mask": bad, "neighbor_correlation": local, "log_power": log_power}
    if return_intermediates:
        return det, freqs, epoch_psd, reduced
    return det


def detect_bad_channels(
    data: np.ndarray,
    fs: float,
    *,
    neighbor_contacts: int = 2,
    min_neighbor_corr_z: float = -4.0,
    max_power_z: float = 5.0,
    power_band_hz: Tuple[float, float] = POWER_BAND_HZ,
    correlation_fs_hz: float = CORRELATION_FS_HZ,
    max_iterations: int = 4,
    nperseg: int = WELCH_NPERSEG,
) -> Dict[str, Any]:
    """Flag contacts that decorrelate from their neighbors or have outlying power.

    A contact is bad when its robust z-score (median/MAD) of the median correlation with
    its good neighbors is below ``min_neighbor_corr_z``, when the robust z-score of its
    log10 mean power in ``power_band_hz`` exceeds ``max_power_z`` in magnitude, or when its
    neighbor correlation is undefined. The neighbor set excludes contacts already flagged,
    and the flag set is iterated until it stops changing or ``max_iterations`` is reached.

    Correlation is computed on the signal decimated to about ``correlation_fs_hz``
    (epochs concatenated); power is the mean Welch PSD over epochs, averaged on the
    linear scale before the logarithm.

    Args:
        data: ``(n_channels, n_samples)`` or ``(n_channels, n_epochs, n_samples)`` LFP,
            channels in shaft order. Every value finite.
        fs: Sampling rate in Hz.
        neighbor_contacts: Contacts on each side that form the neighborhood (a count of
            adjacent contacts, not a distance).
        min_neighbor_corr_z: Robust z below which the neighbor correlation flags a contact.
        max_power_z: Robust z above which the absolute log power flags a contact.
        power_band_hz: ``(low, high)`` band of the power criterion, Hz; ``high`` must be
            below ``fs / 2``.
        correlation_fs_hz: Target rate for the correlation, Hz; the target decimation
            ratio is ``max(1, round(fs / correlation_fs_hz))`` (applied via cascaded
            ``scipy.signal.decimate`` stages when > 8).
        max_iterations: Most refinement passes.
        nperseg: Welch segment length, samples; capped at the epoch length.

    Returns:
        Dict with ``bad_mask`` (``(n_channels,)`` bool), ``neighbor_correlation`` (the last
        pass, ``(n_channels,)``) and ``log_power`` (``(n_channels,)``, log10 of the mean
        PSD in the band, in the units of ``data`` squared per Hz; ``-inf`` for a contact with
        no power in the band).

    Raises:
        ValueError: On a non-finite input, an invalid band or fewer than 3 contacts.
    """
    return _detect_bad_channels_core(
        data,
        fs,
        neighbor_contacts=neighbor_contacts,
        min_neighbor_corr_z=min_neighbor_corr_z,
        max_power_z=max_power_z,
        power_band_hz=power_band_hz,
        correlation_fs_hz=correlation_fs_hz,
        max_iterations=max_iterations,
        nperseg=nperseg,
    )


_ORIGINAL_DETECT_BAD_CHANNELS = detect_bad_channels


def interpolate_channel_runs(
    data: np.ndarray,
    bad_mask: np.ndarray,
    *,
    max_run: int = 3,
    blocked_mask: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    """Linearly interpolate runs of at most ``max_run`` adjacent bad contacts.

    A run is interpolated between the contacts just outside it, which must exist, must not
    be bad and must not be in ``blocked_mask``. Any other bad run is left unchanged and
    reported in ``unresolved_mask``.

    Args:
        data: ``(n_channels, ...)`` array, channels first; any trailing shape.
        bad_mask: ``(n_channels,)`` bool, True for a bad contact.
        max_run: Longest run, in adjacent contacts, that is interpolated.
        blocked_mask: Optional ``(n_channels,)`` bool of contacts that may not serve as an
            interpolation end point (for example a zone judged unusable).

    Returns:
        Dict with ``data`` (a copy, float), ``interpolated_mask`` and ``unresolved_mask``
        (each ``(n_channels,)`` bool). A NaN ``data`` sample is missing: outside a bad run
        it is carried through unchanged. An infinite sample is refused.

    Raises:
        ValueError: If ``bad_mask`` or ``blocked_mask`` does not match ``data.shape[0]``.
    """
    arr = np.array(data, dtype=float, copy=True)
    refuse_infinite(arr, "interpolate_channel_runs", "data")
    n = arr.shape[0]
    bad = np.asarray(bad_mask, dtype=bool)
    block = np.zeros(n, dtype=bool) if blocked_mask is None else np.asarray(blocked_mask, dtype=bool)
    if bad.shape != (n,) or block.shape != (n,):
        raise ValueError(f"masks must have shape ({n},), got {bad.shape} and {block.shape}")
    if max_run < 1:
        raise ValueError("max_run must be at least 1")
    done = np.zeros(n, dtype=bool)
    unresolved = np.zeros(n, dtype=bool)
    for a, b in _runs(bad):
        if b - a <= max_run and a > 0 and b < n and not (bad[a - 1] or bad[b] or block[a - 1] or block[b]):
            w = ((np.arange(a, b) - (a - 1)) / (b - (a - 1))).reshape((-1,) + (1,) * (arr.ndim - 1))
            arr[a:b] = (1 - w) * arr[a - 1] + w * arr[b]
            done[a:b] = True
        else:
            unresolved[a:b] = True
    return {"data": arr, "interpolated_mask": done, "unresolved_mask": unresolved}


def _csd(
    erp: np.ndarray,
    times_ms: np.ndarray,
    usable: np.ndarray,
    sigma: float,
    pitch: float,
    *,
    edge_policy: str = "interior",
    baseline_mode: str = "per_contact",
    baseline_shrinkage: float = 0.0,
) -> Tuple[np.ndarray, np.ndarray, Any]:
    """Smoothed, baseline-subtracted CSD of the usable contacts, its indices and baseline SD.

    With ``edge_policy="interior"`` (default), end contacts of the usable subset are masked to
    ``NaN`` so repeated-end first differences cannot fabricate boundary sinks; ``"repeat"``
    restores the legacy end-contact padding. With ``baseline_mode="per_contact"`` (default),
    each contact's baseline SD (``ddof=1``) is returned as a 1D array; ``"pooled"`` returns
    the legacy scalar SD pooled across all valid contacts and baseline samples.
    The CSD is in the potential per contact spacing squared, the unit the z-scores are taken in.
    """
    if edge_policy not in ("interior", "repeat"):
        raise ValueError(f"edge_policy must be 'interior' or 'repeat', got {edge_policy!r}")
    if baseline_mode not in ("per_contact", "pooled"):
        raise ValueError(f"baseline_mode must be 'per_contact' or 'pooled', got {baseline_mode!r}")
    base = times_ms < 0
    v = erp - erp[:, base].mean(axis=1, keepdims=True)
    idx = np.flatnonzero(usable)
    scale = (pitch * 1e-6) ** 2
    if edge_policy == "repeat":
        vu = gaussian_filter1d(v[idx], sigma, axis=0) if sigma > 0 else v[idx]
        vp = np.vstack([vu[:1], vu, vu[-1:]])
        c = -voltage_curvature_1d(vp, pitch, axis=0) * scale
    else:
        c = np.full((len(idx), v.shape[1]), np.nan, dtype=float)
        if len(idx) >= 3:
            breaks = np.flatnonzero(np.diff(idx) > 1) + 1
            starts = np.concatenate(([0], breaks))
            stops = np.concatenate((breaks, [len(idx)]))
            for s, e_pos in zip(starts, stops):
                if e_pos - s >= 3:
                    run_v = gaussian_filter1d(v[idx[s:e_pos]], sigma, axis=0) if sigma > 0 else v[idx[s:e_pos]]
                    c[s + 1 : e_pos - 1] = -voltage_curvature_1d(run_v, pitch, axis=0) * scale
    valid = np.isfinite(c[:, 0])
    if baseline_mode == "pooled":
        return c, idx, float(c[valid][:, base].std()) if valid.any() else 0.0
    sd = np.full(len(idx), np.nan)
    if valid.any() and int(base.sum()) >= 2:
        sd[valid] = c[valid][:, base].std(axis=1, ddof=1)
        if baseline_shrinkage > 0.0:
            pooled_var = float(c[valid][:, base].var(ddof=1))
            sd[valid] = np.sqrt((1.0 - baseline_shrinkage) * (sd[valid] ** 2) + baseline_shrinkage * pooled_var)
        else:
            pooled_sd = float(c[valid][:, base].std(ddof=1))
            if pooled_sd > 0.0 and np.any((sd[valid] > 0.0) & (sd[valid] < 1e-3 * pooled_sd)):
                warnings.warn(
                    "evoked_csd_sink: one or more contacts have near-constant baseline CSD "
                    "(SD < 1e-3 * pooled_sd) under baseline_mode='per_contact'; consider "
                    "passing baseline_shrinkage in (0, 1] to prevent low-df z-score inflation.",
                    UserWarning,
                    stacklevel=3,
                )
    return c, idx, sd


def _validate_evoked_csd_inputs(
    erp: np.ndarray,
    times_ms: np.ndarray,
    pitch_um: float,
    usable_mask: Optional[np.ndarray],
    interpolated_mask: Optional[np.ndarray],
    baseline_shrinkage: float,
    fwer_correction: str,
) -> Tuple[np.ndarray, np.ndarray, float, np.ndarray]:
    """Validate inputs for :func:`evoked_csd_sink` and return normalized arrays."""
    if isinstance(baseline_shrinkage, (bool, np.bool_)) or not np.isfinite(baseline_shrinkage) or not (0.0 <= float(baseline_shrinkage) <= 1.0):
        raise ValueError(f"baseline_shrinkage must be finite in [0.0, 1.0], got {baseline_shrinkage!r}")
    if fwer_correction not in ("none", "bonferroni", "baseline_max"):
        raise ValueError(f"fwer_correction must be 'none', 'bonferroni', or 'baseline_max', got {fwer_correction!r}")
    pitch = _check_pitch(pitch_um)
    e = _check_channels_first(erp, "erp", (2,))
    t = np.asarray(times_ms, dtype=float)
    if t.shape != (e.shape[1],):
        raise ValueError(f"times_ms must have shape ({e.shape[1]},), got {t.shape}")
    if not (t < 0).any():
        raise ValueError("times_ms needs samples before 0 ms for the baseline")
    usable = np.ones(e.shape[0], dtype=bool) if usable_mask is None else np.asarray(usable_mask, dtype=bool)
    if usable.shape != (e.shape[0],):
        raise ValueError(f"usable_mask must have shape ({e.shape[0]},), got {usable.shape}")
    if interpolated_mask is not None:
        interp_arr = np.asarray(interpolated_mask, dtype=bool)
        if interp_arr.shape != (e.shape[0],):
            raise ValueError(
                f"interpolated_mask must have shape ({e.shape[0]},), got {interp_arr.shape}"
            )
        usable = usable & ~interp_arr
    return e, t, pitch, usable


def evoked_csd_sink(
    erp: np.ndarray,
    times_ms: np.ndarray,
    *,
    pitch_um: float,
    usable_mask: Optional[np.ndarray] = None,
    interpolated_mask: Optional[np.ndarray] = None,
    smooth_um: float = 50.0,
    sink_window_ms: Tuple[float, float] = (40.0, 150.0),
    min_sink_z: float = 3.0,
    onset_z: float = 3.0,
    onset_min_duration_ms: float = 5.0,
    onset_earliest_ms: float = 10.0,
    min_contacts: int = 8,
    edge_policy: str = "interior",
    baseline_mode: str = "per_contact",
    baseline_shrinkage: float = 0.0,
    fwer_correction: str = "none",
) -> Dict[str, Any]:
    """Locate the evoked current-source-density sink along the shaft.

    The baseline (``times_ms < 0``) is subtracted from every contact, the potential is
    smoothed along the shaft with a Gaussian of SD ``smooth_um``, and the CSD is the
    negative second difference (Mitzdorf 1985). Under ``edge_policy="interior"``, only
    contiguous usable contact runs enter differentiation so no difference spans a removed
    contact (run ends are left ``NaN``); under ``edge_policy="repeat"`` (legacy), the
    second difference spans gaps and repeats outer edges.

    By default (``edge_policy="interior"``, ``baseline_mode="per_contact"``,
    ``onset_earliest_ms=10.0``), edge contacts are excluded from second differentiation, each
    contact is standardized by its own baseline SD (``ddof=1``), and early onsets down to
    10 ms are admissible. For legacy 0.2.19 behavior pass ``edge_policy="repeat"``,
    ``baseline_mode="pooled"``, and ``onset_earliest_ms=25.0``.

    Standardized sink strength (``strongest_z``, baseline-SD units) is reported separately
    from physical CSD magnitude (``strongest_csd_magnitude`` and ``peak_csd_*``, in ERP units
    per m^2). Because ``min_sink_z`` is an unadjusted per-contact threshold, null (SNR=0)
    probes with noisy contacts frequently exceed ``min_sink_z=3.0`` globally across the shaft.
    ``erp`` must be aligned to the stimulus onset itself.

    Args:
        erp: ``(n_channels, n_times)`` trial-averaged potential, channels in shaft order.
        times_ms: ``(n_times,)`` times in ms relative to the stimulus, with samples before 0.
        pitch_um: Contact pitch, um.
        usable_mask: Optional ``(n_channels,)`` bool of contacts to use; default all.
        smooth_um: SD of the Gaussian smoothing along the shaft, um.
        sink_window_ms: ``(start, stop)`` window of the strongest-sink search, ms.
        min_sink_z: Smallest standardized z accepted as a strongest sink.
        onset_z: CSD threshold of the earliest-sink onset, in baseline SDs.
        onset_min_duration_ms: How long the CSD must stay below threshold, ms.
        onset_earliest_ms: Earliest admissible onset, ms (default 10.0).
        min_contacts: Fewest usable contacts the estimate needs.
        edge_policy: ``"interior"`` (default, masks shaft ends) or ``"repeat"`` (legacy).
        baseline_mode: ``"per_contact"`` (default) or ``"pooled"`` (legacy).
        baseline_shrinkage: Empirical-Bayes shrinkage weight in ``[0.0, 1.0]`` toward the
            pooled baseline variance when ``baseline_mode="per_contact"`` (default ``0.0``).
        fwer_correction: Shaft-wide multiplicity control for ``min_sink_z`` (note: ``onset_z``
            remains unadjusted): ``"none"`` (default, per-contact), ``"bonferroni"``
            (one-sided across valid contacts x sink-window samples), or ``"baseline_max"``
            (max of ``min_sink_z`` and shaft-wide two-sided baseline ``|z|`` maximum).

    Returns:
        Dict with standardized sink keys (``strongest_contact``, ``strongest_z``,
        ``strongest_position_um``, ``earliest_contact``, ``earliest_onset_ms``,
        ``earliest_position_um``), physical CSD magnitude keys
        (``strongest_csd_magnitude``, ``peak_csd_contact``, ``peak_csd_magnitude``,
        ``peak_csd_position_um``), and provenance keys (``edge_policy``, ``baseline_mode``,
        ``onset_earliest_ms``, ``baseline_shrinkage``, ``fwer_correction``,
        ``effective_min_sink_z``); NaN where undefined or when the baseline CSD is flat.

    Raises:
        ValueError: If shapes disagree, no sample precedes 0 ms, ``pitch_um`` is invalid,
            or ``edge_policy``, ``baseline_mode``, ``baseline_shrinkage``, or
            ``fwer_correction`` is unrecognized/out of bounds.

    References:
        Mitzdorf, U. (1985). Current source-density method and application in cat cerebral
        cortex: investigation of evoked potentials and EEG phenomena. Physiological Reviews
        65(1), 37-100. doi:10.1152/physrev.1985.65.1.37
    """
    e, t, pitch, usable = _validate_evoked_csd_inputs(
        erp=erp,
        times_ms=times_ms,
        pitch_um=pitch_um,
        usable_mask=usable_mask,
        interpolated_mask=interpolated_mask,
        baseline_shrinkage=baseline_shrinkage,
        fwer_correction=fwer_correction,
    )
    nan = float("nan")
    out = {
        "strongest_contact": nan, "strongest_z": nan, "strongest_position_um": nan,
        "earliest_contact": nan, "earliest_onset_ms": nan, "earliest_position_um": nan,
        "strongest_csd_magnitude": nan, "peak_csd_contact": nan,
        "peak_csd_magnitude": nan, "peak_csd_position_um": nan,
        "edge_policy": edge_policy, "baseline_mode": baseline_mode,
        "onset_earliest_ms": float(onset_earliest_ms),
        "baseline_shrinkage": float(baseline_shrinkage),
        "fwer_correction": fwer_correction,
        "effective_min_sink_z": float(min_sink_z),
    }
    if usable.sum() < int(min_contacts):
        return out
    c, idx, base = _csd(
        e, t, usable, float(smooth_um) / pitch, pitch,
        edge_policy=edge_policy, baseline_mode=baseline_mode,
        baseline_shrinkage=float(baseline_shrinkage),
    )
    sd_vec = np.full(len(idx), float(base)) if np.ndim(base) == 0 else np.asarray(base, dtype=float)
    valid_c = np.isfinite(c[:, 0])
    valid_sd = valid_c & np.isfinite(sd_vec) & (sd_vec > 0)
    if not np.any(valid_sd):
        return out  # a flat baseline CSD leaves every z-score undefined
    z = np.full_like(c, np.nan)
    z[valid_sd] = c[valid_sd] / sd_vec[valid_sd, None]
    win = (t >= sink_window_ms[0]) & (t < sink_window_ms[1])
    if not win.any():
        raise ValueError(f"sink_window_ms={sink_window_ms!r} contains no samples in times_ms")
    eff_min_sink_z = float(min_sink_z)
    if fwer_correction == "none":
        pass
    elif fwer_correction == "bonferroni":
        from scipy import stats as _sp_stats

        n_tests = int(np.sum(valid_sd)) * max(1, int(win.sum()))
        eff_min_sink_z = float(_sp_stats.norm.isf(_sp_stats.norm.sf(float(min_sink_z)) / max(1, n_tests)))
    elif fwer_correction == "baseline_max":
        max_base_sink_z = float(np.nanmax(np.abs(z[valid_sd][:, t < 0])))
        if np.isfinite(max_base_sink_z):
            eff_min_sink_z = max(eff_min_sink_z, max_base_sink_z)
    else:
        raise ValueError(f"Unsupported fwer_correction={fwer_correction!r}")
    out["effective_min_sink_z"] = eff_min_sink_z
    c_phys = c / ((pitch * 1e-6) ** 2)
    z_min = np.where(valid_sd, np.nanmin(np.where(valid_sd[:, None], z[:, win], np.inf), axis=1), np.inf)
    k = int(np.argmin(z_min))
    out["strongest_z"] = float(-z_min[k])
    if out["strongest_z"] >= eff_min_sink_z:
        out["strongest_contact"] = float(idx[k])
        out["strongest_position_um"] = float(idx[k]) * pitch
        out["strongest_csd_magnitude"] = float(-c_phys[k, win].min())
    c_win_min = np.where(valid_c, np.nanmin(np.where(valid_c[:, None], c_phys[:, win], np.inf), axis=1), np.inf)
    p = int(np.argmin(c_win_min))
    if np.isfinite(c_win_min[p]) and c_win_min[p] < 0.0:
        out["peak_csd_contact"] = float(idx[p])
        out["peak_csd_magnitude"] = float(-c_win_min[p])
        out["peak_csd_position_um"] = float(idx[p]) * pitch
    diffs = np.diff(t)
    if diffs.size == 0 or not np.all(np.isfinite(diffs)) or np.any(diffs <= 0.0):
        raise ValueError("times_ms must be strictly increasing with positive step")
    uniform_grid = bool(np.allclose(diffs, diffs[0], rtol=1e-6, atol=1e-12))
    post_earliest = t >= onset_earliest_ms
    below = np.zeros_like(z, dtype=bool)
    below[valid_sd] = (z[valid_sd] < -onset_z) & post_earliest[None, :]
    onset = np.full(len(idx), np.inf)
    if uniform_grid:
        dt = float(np.median(diffs))
        need = max(1, int(round(onset_min_duration_ms / dt)))
        for i in np.flatnonzero(valid_sd):
            hit = np.flatnonzero(np.convolve(below[i].astype(int), np.ones(need, dtype=int), "valid") == need)
            if len(hit):
                onset[i] = t[hit[0]]
    else:
        min_dur = float(onset_min_duration_ms)
        for i in np.flatnonzero(valid_sd):
            row = below[i]
            if not row.any():
                continue
            padded = np.concatenate(([False], row, [False]))
            starts_i = np.flatnonzero(~padded[:-1] & padded[1:])
            ends_i = np.flatnonzero(padded[:-1] & ~padded[1:]) - 1
            for rs, re_idx in zip(starts_i, ends_i):
                local_dt = (t[rs + 1] - t[rs]) if (rs + 1 < t.size) else (t[rs] - t[rs - 1])
                if min_dur <= 0.0 or (t[re_idx] - t[rs] + local_dt >= min_dur - 1e-12):
                    onset[i] = t[rs]
                    break
    if np.isfinite(onset).any():
        t_first = float(onset.min())
        first = np.flatnonzero(onset == t_first)
        tie_hi = max(float(sink_window_ms[1]), t_first)
        tie_mask = (t >= t_first) & (t <= tie_hi)
        if not tie_mask.any():
            tie_mask = post_earliest
        j = first[np.argmin(z[first][:, tie_mask].min(axis=1))]
        out["earliest_contact"] = float(idx[j])
        out["earliest_onset_ms"] = float(onset[j])
        out["earliest_position_um"] = float(idx[j]) * pitch
    return out


def _distance_to_anchor(value: Optional[float], anchor: float) -> float:
    """Absolute distance, um, from a landmark to the anchor; NaN when either is missing."""
    present = value is not None and bool(np.isfinite(value))
    return abs(float(value) - anchor) if present and np.isfinite(anchor) else float("nan")


def fuse_laminar_anchors(
    *,
    vflip_um: Optional[float] = None,
    vflip2_um: Optional[float] = None,
    motif_um: Optional[float] = None,
    xflip_um: Optional[float] = None,
    csd_um: Optional[float] = None,
    window_um: Optional[np.ndarray] = None,
    consistency_deep: float = float("nan"),
    consistency_superficial: float = float("nan"),
    stable_sd_um: float = 75.0,
    min_ok_windows: int = 3,
    consistency_a: float = 0.75,
    consistency_b: float = 0.60,
    contact_spacing_um: Optional[float] = None,
) -> Dict[str, Any]:
    """Choose the laminar anchor and grade it; report how the other estimates sit against it.

    The anchor is the vFLIP2 crossover when there is one, else the vFLIP crossover, else the
    spectral-motif crossing. This order is a preference, not a ranking by validation: an
    accepted vFLIP2 fit is a candidate crossover, and vFLIP2 recovers the planted crossover in
    29 of 100 probes (95% CI 0.20 to 0.39; target at least 90, missed). The vFLIP2 and vFLIP crossovers, the xFLIP boundary and the CSD
    sink are each reported as a distance to the anchor; the xFLIP boundary and the CSD sink
    never enter it. The grade rests on stability across trial windows and spectral
    consistency:

    - *stable*: at least ``min_ok_windows`` windows have an estimate and their SD is at most
      ``stable_sd_um``; the per-window estimates are ``window_um``.
    - *consistency*: the fraction of deep contacts with alpha-beta above gamma and of
      superficial contacts with gamma above alpha-beta; the lower of the two is compared
      with ``consistency_a`` and ``consistency_b``.
    - with a vFLIP or vFLIP2 anchor, ``"A"`` is stable with consistency at least ``consistency_a``
      and at least ``min_ok_windows`` windows; ``"B"`` is stable with consistency at least
      ``consistency_b``; ``"C"`` otherwise;
    - with only a motif anchor, ``"D"`` is stable with consistency at least
      ``consistency_a``, otherwise ``"F"``; with no anchor, ``"F"``.

    A and B carry a laminar claim. An accepted vFLIP2 fit is not by itself evidence of a
    crossover (``omega_cut`` 6 accepts 24 of 100 noise-only probes, 95% CI 0.16 to 0.34, at
    matched SNR 0; target at most 5, missed; ``artifacts/evidence/0.2.13/vflip2_recovery.md``
    and :func:`~jnwb.laminar.vflip2`), so with a vFLIP2 anchor that claim rests on the stability and
    consistency checks above. C and D are sensitivity checks: C because the anchor is
    unstable or inconsistent, D because neither vFLIP nor vFLIP2 gave an anchor and the motif
    crossing alone places it. F carries none.

    When both the vFLIP2 and the vFLIP crossovers are present, the two landmarks are
    compared against the calibrated agreement threshold
    ``VFLIP2_VFLIP_AGREEMENT_T_CONTACTS``. The agreement reads ``"agree"`` when the
    separation is at or below the threshold, ``"disagree"`` when it is above it, and
    ``"unresolved"`` when either landmark is absent or the gap is undefined (no
    ``contact_spacing_um``). A valid primary anchor is never rejected: while both
    landmarks are present, the grade is capped at ``"B"`` when agreement is
    ``"unresolved"`` or ``"disagree"`` (an ``"A"`` becomes a ``"B"``, every other grade
    is unchanged), so only ``"agree"`` carries a high-confidence consensus grade.
    With the secondary landmark absent the agreement reads ``"unresolved"`` and the
    grade is unchanged: there is no second landmark to disagree with, so
    ``curate_and_label``, which passes no vFLIP2 crossover, grades exactly as before.

    Args:
        vflip_um: vFLIP crossover position, um, NaN or None if rejected.
        vflip2_um: vFLIP2 crossover position, um from probe row 0:
            ``result.crossover_channel * contact_spacing`` of an accepted
            :class:`~jnwb.laminar.VFlip2Result` (its rows are 0-based); NaN or None otherwise.
            The caller checks ``result.accepted``; a float cannot carry it.
        motif_um: Spectral-motif crossing position, um, NaN or None.
        xflip_um: xFLIP boundary nearest the anchor, um, reported only.
        csd_um: CSD sink position, um, reported only.
        window_um: Per-window anchor estimates, um, NaN where a window gave none.
        consistency_deep: Fraction of deep contacts that are alpha-beta dominant.
        consistency_superficial: Fraction of superficial contacts that are gamma dominant.
        stable_sd_um: Largest window SD, um, that counts as stable.
        min_ok_windows: Fewest windows with an estimate.
        consistency_a: Consistency needed for grades A and D.
        consistency_b: Consistency needed for grade B.
        contact_spacing_um: Contact spacing, um, that the vFLIP2-vFLIP separation is read
            in; ``separation_contacts`` is ``abs(vflip2_um - vflip_um) / contact_spacing_um``.
            None (or a missing landmark) leaves it NaN. Must be finite and positive.

    Returns:
        Dict with ``anchor_um``, ``anchor_source`` (``"vflip2"``, ``"vflip"``, ``"motif"`` or
        ``None``), ``grade``, ``stable``, ``window_sd_um``, ``n_windows_ok``, ``consistency``,
        ``agreement`` (``"agree"`` when the crossover separation is at or below
        ``VFLIP2_VFLIP_AGREEMENT_T_CONTACTS``, ``"disagree"`` when it is above it,
        ``"unresolved"`` when a landmark is absent or the gap is undefined),
        ``separation_contacts`` (the crossover separation in contact
        spacings, NaN without ``contact_spacing_um`` or with a landmark missing)
        and ``distance_um`` (a dict with ``vflip``, ``vflip2``, ``xflip`` and ``csd``, NaN where
        an estimate or the anchor is missing; 0.0 for a vFLIP or vFLIP2 estimate that is the
        anchor).

    Raises:
        ValueError: If ``contact_spacing_um`` is given but is not finite and positive.
    """
    def fin(x: Optional[float]) -> bool:
        return x is not None and bool(np.isfinite(x))

    if contact_spacing_um is not None:
        spacing = float(contact_spacing_um)
        if not np.isfinite(spacing) or spacing <= 0:
            raise ValueError(
                f"contact_spacing_um must be positive and finite, got {contact_spacing_um!r}")
    else:
        spacing = None

    w = np.asarray([] if window_um is None else window_um, dtype=float)
    n_ok = int(np.isfinite(w).sum())
    sd = float(np.nanstd(w)) if n_ok >= 2 else float("nan")
    stable = n_ok >= min_ok_windows and np.isfinite(sd) and sd <= stable_sd_um
    parts = [c for c in (consistency_deep, consistency_superficial) if np.isfinite(c)]
    cmin = float(min(parts)) if parts else float("nan")
    if fin(vflip2_um) or fin(vflip_um):
        anchor, source = ((float(vflip2_um), "vflip2") if fin(vflip2_um)
                          else (float(vflip_um), "vflip"))
        grade = "A" if stable and cmin >= consistency_a else "B" if stable and cmin >= consistency_b else "C"
    elif fin(motif_um):
        anchor, source = float(motif_um), "motif"
        grade = "D" if stable and cmin >= consistency_a else "F"
    else:
        anchor, source, grade = float("nan"), None, "F"
    dist = {k: _distance_to_anchor(v, anchor)
            for k, v in (("vflip", vflip_um), ("vflip2", vflip2_um), ("xflip", xflip_um),
                         ("csd", csd_um))}
    both = fin(vflip2_um) and fin(vflip_um)
    agreement = "unresolved"
    if both and spacing is not None:
        separation = abs(float(vflip2_um) - float(vflip_um)) / spacing
    else:
        separation = float("nan")
    if both and np.isfinite(separation):
        agreement = ("agree" if separation <= VFLIP2_VFLIP_AGREEMENT_T_CONTACTS
                     else "disagree")
    if both and agreement in ("unresolved", "disagree") and grade == "A":
        grade = "B"
    return {"anchor_um": anchor, "anchor_source": source, "grade": grade, "stable": bool(stable),
            "window_sd_um": sd, "n_windows_ok": n_ok, "consistency": cmin,
            "agreement": agreement, "separation_contacts": separation, "distance_um": dist}


# ------------------------------------------------------------------- spectral profiles


def _decimated_for_correlation(x: np.ndarray, fs: float, correlation_fs_hz: float) -> np.ndarray:
    """``x`` decimated along its last axis to about ``correlation_fs_hz``; unchanged if already there."""
    if isinstance(correlation_fs_hz, (bool, np.bool_)) or not (
        np.isfinite(correlation_fs_hz) and float(correlation_fs_hz) > 0.0
    ):
        raise ValueError(
            f"correlation_fs_hz must be finite and positive, got {correlation_fs_hz!r}"
        )
    q = max(1, int(round(float(fs) / float(correlation_fs_hz))))
    if q <= 1:
        return x
    out = x
    rem = q
    while rem > 1:
        # Factor large ratios into <= 8 stages to avoid 8th-order IIR Chebyshev instability.
        step = rem
        if rem > 8:
            for d in (8, 6, 5, 4, 3, 2):
                if rem % d == 0:
                    step = d
                    break
            else:
                step = 8
        out = signal.decimate(out, step, axis=-1)
        rem = rem // step if rem % step == 0 else max(1, int(round(rem / step)))
    return out


def _band_profiles(psd: np.ndarray, freqs: np.ndarray, use: np.ndarray,
                   low: Tuple[float, float], high: Tuple[float, float]) -> Tuple[np.ndarray, np.ndarray]:
    """Per-band depth profiles rescaled to [0, 1] over the usable contacts; NaN elsewhere.

    Each frequency is first rescaled to [0, 1] across the usable contacts, so a band's
    profile depends only on the bins inside it.
    """
    out = []
    for a, b in (low, high):
        q = psd[:, (freqs >= a) & (freqs <= b)]
        rel = (q - q[use].min(axis=0)) / np.maximum(np.ptp(q[use], axis=0), _RANGE_FLOOR)
        p = rel.mean(axis=1)
        p = (p - p[use].min()) / max(float(np.ptp(p[use])), _RANGE_FLOOR)
        p[~use] = np.nan
        out.append(p)
    return out[0], out[1]


def _motif_crossings(lo: np.ndarray, hi: np.ndarray, use: np.ndarray, smooth_ch: float,
                     lobe_min_ch: int, lobe_min_amp: float) -> List[Tuple[float, bool]]:
    """Zeros of the smoothed ``hi - lo`` with a real lobe each side: ``(contact, sup_up)``.

    ``sup_up`` is True when the gamma (superficial) side is at the higher contact index.
    """
    idx = np.flatnonzero(use)
    if len(idx) < 2 * lobe_min_ch:
        return []
    d = gaussian_filter1d((hi - lo)[idx], smooth_ch)
    sgn = np.sign(d)
    lobes = sorted(_runs(sgn > 0) + _runs(sgn < 0))
    out: List[Tuple[float, bool]] = []
    for (a1, b1), (a2, b2) in zip(lobes[:-1], lobes[1:]):
        if b1 != a2:
            continue
        if not all((b - a) >= lobe_min_ch and np.max(np.abs(d[a:b])) >= lobe_min_amp
                   for a, b in ((a1, b1), (a2, b2))):
            continue
        k = b1 - 1
        frac = d[k] / (d[k] - d[k + 1])
        out.append((float(np.interp(k + frac, np.arange(len(idx)), idx)), bool(d[k] < 0)))
    return out


def _vflip_on(psd: np.ndarray, freqs: np.ndarray, use: np.ndarray, min_contacts: int
              ) -> Tuple[float, VFlipResult]:
    v = vflip(psd, freqs_hz=freqs, bad_channel_mask=~use, min_channels=int(min_contacts))
    ok = bool(v.accepted and v.crossover_contact is not None)
    return (float(v.crossover_contact) if ok else float("nan")), v


def _vflip2_unmet_bounds(fs: float, n_samples: int, pitch_um: float) -> List[str]:
    """The vFLIP2 bounds the data miss, as reasons; an empty list when vFLIP2 may run.

    These are the bounds `vflip2_from_lfp` and `vflip2` refuse on: ``fs`` of at least 300 Hz,
    so 150 Hz lies below Nyquist, and contact spacing of at most 200 um. Trials of at least
    ``fs`` samples keep its FFT padding at or above ``fs``.
    """
    reasons = []
    if fs / 2.0 < 150.0:
        reasons.append(f"fs {fs:g} Hz is below 300 Hz")
    if n_samples < fs:
        reasons.append(f"trials of {n_samples} samples are below fs = {fs:g} samples")
    if pitch_um > 200.0:
        reasons.append(f"contact spacing {pitch_um:g} um is above 200 um")
    return reasons


# ------------------------------------------------------------------- result and orchestrator


@dataclass(frozen=True)
class LaminarCurationResult(DictAccessMixin):
    """Result of :func:`curate_and_label`.

    Attributes:
        labels: ``(n_channels,)`` array of str from :data:`LABELS`, in the channel order given.
        grade: ``"A"``..``"D"`` or ``"F"`` from :func:`fuse_laminar_anchors`; every label is
            ``"na"`` for ``"F"``.
        anchor_um: Anchor position from the first contact, um; NaN when no estimate exists. A
            grade F with a motif crossing keeps that crossing here, but makes no claim on it.
        anchor_source: ``"vflip"``, ``"motif"`` or None; ``curate_and_label`` passes no vFLIP2 crossover.
        superficial_at_high_index: True when the superficial side is at the higher contact
            index; None when no anchor.
        pitch_um: Contact pitch used, um.
        bad_mask: Contacts :func:`detect_bad_channels` flagged.
        interpolated_mask: Bad contacts that were interpolated.
        unusable_mask: Contacts excluded from every estimate but the reported vFLIP2 fit, which
            has no contact mask and reads every contact: unresolved bad contacts, bad-dense zones
            and silent runs at either end of the shaft.
        window_anchor_um: ``(n_windows,)`` per-window anchor estimates, um.
        window_sd_um: SD of ``window_anchor_um`` over windows with an estimate.
        consistency_deep: Fraction of deep contacts that are alpha-beta dominant.
        consistency_superficial: Fraction of superficial contacts that are gamma dominant.
        n_crossings: Spectral-motif crossings found on the whole shaft. More than one means
            the shaft may sample more than one cortical sheet, which this function does not split.
        crossings_um: Positions of those crossings, um.
        vflip: The :class:`~jnwb.laminar.VFlipResult` on the pooled spectrum, or None when too
            few contacts were usable.
        xflip_distance_um, csd_distance_um: Distance of the xFLIP boundary and of the CSD
            strongest sink from the anchor, um; NaN when absent. Reported only. The xFLIP
            distance is NaN when ``xflip.accepted`` is False; ``xflip.rejection_reason``
            says why.
        csd: The :func:`evoked_csd_sink` result, or None without ``erp``.
        parameters: The arguments the call used, with ``fs``, ``rng`` (the seed, None, or
            ``"Generator"``) and ``xflip_surrogate_seed_entropy``, which passed to
            :func:`~jnwb.xflip` as ``rng`` reproduces its surrogates (None when none ran).
        xflip: The :class:`~jnwb.laminar.XFlipResult`, or None when it was not computed
            (``compute_xflip`` False, fewer than ``min_contacts`` usable or no anchor).
        vflip2: The :class:`~jnwb.laminar.VFlip2Result` of :func:`~jnwb.laminar.vflip2_from_lfp`,
            or None when its bounds were not met. Reported only; it never anchors. A rejected
            result is kept here so it can be read.
        vflip2_distance_um: Absolute distance, um, from the vFLIP2 crossover to ``anchor_um``, as
            ``distance_um`` of :func:`fuse_laminar_anchors`. NaN unless vFLIP2 is accepted (a
            rejected fit makes no crossover claim), and NaN when the anchor is missing. Reported only.
        vflip2_skipped: None when vFLIP2 ran, else the bounds it did not meet.
    """

    labels: np.ndarray
    grade: str
    anchor_um: float
    anchor_source: Optional[str]
    superficial_at_high_index: Optional[bool]
    pitch_um: float
    bad_mask: np.ndarray
    interpolated_mask: np.ndarray
    unusable_mask: np.ndarray
    window_anchor_um: np.ndarray
    window_sd_um: float
    consistency_deep: float
    consistency_superficial: float
    n_crossings: int
    crossings_um: Tuple[float, ...]
    vflip: Optional[VFlipResult]
    xflip_distance_um: float
    csd_distance_um: float
    csd: Optional[Dict[str, Any]]
    parameters: Dict[str, Any]
    xflip: Optional[XFlipResult] = None
    vflip2: Optional[VFlip2Result] = None
    vflip2_distance_um: float = float("nan")
    vflip2_skipped: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        """Convert the result to a dict; arrays are copied."""
        return {
            "labels": self.labels.copy(), "grade": self.grade, "anchor_um": float(self.anchor_um),
            "anchor_source": self.anchor_source,
            "superficial_at_high_index": self.superficial_at_high_index,
            "pitch_um": float(self.pitch_um), "bad_mask": self.bad_mask.copy(),
            "interpolated_mask": self.interpolated_mask.copy(),
            "unusable_mask": self.unusable_mask.copy(),
            "window_anchor_um": self.window_anchor_um.copy(), "window_sd_um": float(self.window_sd_um),
            "consistency_deep": float(self.consistency_deep),
            "consistency_superficial": float(self.consistency_superficial),
            "n_crossings": int(self.n_crossings), "crossings_um": tuple(self.crossings_um),
            "vflip": None if self.vflip is None else self.vflip.to_dict(),
            "xflip_distance_um": float(self.xflip_distance_um),
            "csd_distance_um": float(self.csd_distance_um),
            "csd": None if self.csd is None else dict(self.csd),
            "parameters": dict(self.parameters),
            "xflip": None if self.xflip is None else self.xflip.to_dict(),
            "vflip2": None if self.vflip2 is None else self.vflip2.to_dict(),
            "vflip2_distance_um": float(self.vflip2_distance_um),
            "vflip2_skipped": self.vflip2_skipped,
        }


def _strip_silent_ends(
    pooled: np.ndarray,
    freqs: np.ndarray,
    use: np.ndarray,
    unusable: np.ndarray,
    idx: np.ndarray,
    band_low_hz: Tuple[float, float],
    band_high_hz: Tuple[float, float],
    silent_threshold: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """Mark silent runs at both ends of the shaft as non-cortex (excluded from estimates)."""
    lo, hi = _band_profiles(pooled, freqs, use, band_low_hz, band_high_hz)
    silent = (np.nan_to_num(lo) < silent_threshold) & (np.nan_to_num(hi) < silent_threshold)
    stripped = np.zeros(len(idx), dtype=bool)
    for seq in (idx, idx[::-1]):
        for i in seq:
            if unusable[i]:
                continue
            if silent[i]:
                use[i] = False
                stripped[i] = True
            else:
                break
    return use, stripped


def _label_curated_contacts(
    idx: np.ndarray,
    n: int,
    pitch: float,
    anchor: float,
    sup_up: Optional[bool],
    use: np.ndarray,
    stripped: np.ndarray,
    lo: np.ndarray,
    hi: np.ndarray,
    reduced: np.ndarray,
    silent_threshold: float,
    granular_thickness_um: float,
    max_superficial_um: float,
    max_deep_um: float,
    edge_fraction: float,
    edge_jump_z: float,
    min_edge_contacts: int,
) -> Tuple[np.ndarray, float, float]:
    """Assign cortical layer and edge labels and compute band consistency fractions."""
    labels = np.full(n, "na", dtype=object)
    consist_d = consist_s = float("nan")
    if not (np.isfinite(anchor) and sup_up is not None):
        return labels, consist_d, consist_s

    deep_side = (idx < anchor) if sup_up else (idx > anchor)
    is_input = np.abs(idx - anchor) * pitch <= granular_thickness_um / 2.0
    cortex = use.copy()
    for i in (idx if sup_up else idx[::-1]):  # silent run from the deep end is white matter
        if not use[i]:
            continue
        if not deep_side[i]:
            break
        if lo[i] < silent_threshold and hi[i] < silent_threshold:
            cortex[i] = False
            labels[i] = "WM"
        else:
            break

    ci = np.flatnonzero(cortex)
    if len(ci) >= min_edge_contacts:
        r = np.corrcoef(reduced[ci])
        dd = np.full(n, np.nan)
        dd[ci[:-1]] = 1 - np.diag(r, 1)
        zj = _robust_z_std_fallback(dd)
        top = idx[::-1] if sup_up else idx
        outer = top[: max(1, int(edge_fraction * n))]
        jumps = [i for i in outer if np.isfinite(zj[i]) and zj[i] > edge_jump_z]
        if jumps:
            j = jumps[-1]
            edge = ((idx > j) if sup_up else (idx <= j)) & cortex
            cortex &= ~edge
            labels[edge] = "outside_cortex"

    dist = np.abs(idx - anchor) * pitch
    cortex &= ~((~deep_side) & (dist > max_superficial_um))
    cortex &= ~(deep_side & (dist > max_deep_um))
    labels[stripped & deep_side] = "WM"
    labels[stripped & ~deep_side] = "outside_cortex"
    labels[cortex & is_input] = "input"
    labels[cortex & ~is_input & ~deep_side] = "superficial"
    labels[cortex & ~is_input & deep_side] = "deep"
    delta = hi - lo
    if (labels == "deep").any():
        consist_d = float(np.nanmean(delta[labels == "deep"] < 0))
    if (labels == "superficial").any():
        consist_s = float(np.nanmean(delta[labels == "superficial"] > 0))
    return labels, consist_d, consist_s


def curate_and_label(
    lfp: np.ndarray,
    fs: float,
    *,
    pitch_um: float,
    erp: Optional[np.ndarray] = None,
    erp_times_ms: Optional[np.ndarray] = None,
    n_windows: int = 4,
    band_low_hz: Tuple[float, float] = MOTIF_BAND_LOW_HZ,
    band_high_hz: Tuple[float, float] = MOTIF_BAND_HIGH_HZ,
    granular_thickness_um: float = 400.0,
    max_superficial_um: float = 1200.0,
    max_deep_um: float = 1600.0,
    silent_threshold: float = 0.12,
    smooth_um: float = 50.0,
    min_lobe_um: float = 150.0,
    min_lobe_amplitude: float = 0.20,
    bad_zone_contacts: int = 6,
    bad_zone_fraction: float = 0.60,
    edge_fraction: float = 0.10,
    edge_jump_z: float = 6.0,
    stable_sd_um: float = 75.0,
    min_ok_windows: int = 3,
    consistency_a: float = 0.75,
    consistency_b: float = 0.60,
    compute_xflip: bool = True,
    xflip_n_surrogates: int = 50,
    xflip_n_blocks: Optional[int] = None,
    rng: RNGLike = DEFAULT_SEED,
    max_interpolate_run: int = 3,
    min_contacts: int = 8,
    min_edge_contacts: int = 11,
    nperseg: int = WELCH_NPERSEG,
    **bad_channel_kwargs: Any,
) -> LaminarCurationResult:
    """Curate a laminar LFP recording and label every contact by cortical compartment.

    Order: :func:`detect_bad_channels`; bad-dense zones of ``bad_zone_contacts`` contacts with
    at least ``bad_zone_fraction`` bad become unusable; short bad runs are interpolated
    (:func:`interpolate_channel_runs`), the rest are unusable; silent runs at either end of
    the shaft (both band profiles below ``silent_threshold``) become unusable. The spectral
    anchor is the vFLIP crossover of the pooled spectrum, else the spectral-motif crossing;
    the same estimates on ``n_windows`` consecutive blocks of epochs give the stability
    that :func:`fuse_laminar_anchors` grades. xFLIP and the evoked CSD
    (:func:`evoked_csd_sink`, with ``erp``) are reported as distances to the anchor and
    never move it. vFLIP2 (:func:`~jnwb.laminar.vflip2_from_lfp`) runs when ``fs`` is at least
    300 Hz, the trials are at least ``fs`` samples long and ``pitch_um`` is at most 200 um. Its
    result is reported in ``vflip2``, and its distance to the anchor in ``vflip2_distance_um``:
    absolute, as in :func:`fuse_laminar_anchors`, and NaN unless vFLIP2 is accepted, since a
    rejected fit makes no crossover claim. vFLIP2 never becomes the anchor, so the labels and the
    grade do not depend on it. Otherwise ``vflip2_skipped`` names the bound.

    Labels, from the anchor: contacts within ``granular_thickness_um / 2`` of it are
    ``"input"``; the rest on the gamma side are ``"superficial"`` and on the alpha-beta
    side ``"deep"``. A silent run at the deep end of the shaft is ``"WM"``, one at the
    superficial end ``"outside_cortex"``. A jump in neighbor decorrelation (robust z above ``edge_jump_z``) in the outer
    ``edge_fraction`` of the shaft at the superficial end marks ``"outside_cortex"`` from
    the jump outward. Contacts farther than ``max_superficial_um`` or ``max_deep_um`` from
    the anchor, and every unusable contact, are ``"na"``. Grade ``"F"`` sets every label to
    ``"na"``; labels are never imputed onto a fit that does not hold.

    One cortical sheet is assumed. A shaft whose spectral profile crosses more than once
    reports ``n_crossings`` and is not split: pass one contiguous range of contacts per
    sheet. The unit of inference is the probe, not the contact: contacts on one shaft are
    not independent. Trials within ``n_windows`` blocks are taken in the order given, so
    pass them in recording order for the windows to test stability across the session.

    Args:
        lfp: ``(n_channels, n_epochs, n_samples)`` LFP in the units the PSD is taken in,
            channels in shaft order (either direction), epochs in recording order.
        fs: Sampling rate, Hz.
        pitch_um: Contact pitch, um.
        erp: Optional ``(n_channels, n_times)`` trial-averaged potential for the CSD.
        erp_times_ms: Times of ``erp``, ms, relative to the stimulus; required with ``erp``.
        n_windows: Consecutive blocks of epochs used for stability.
        band_low_hz, band_high_hz: Alpha-beta and gamma bands of the motif profiles, Hz:
            the silent-end test, the motif crossing and the consistency fractions. The
            vFLIP anchor keeps the default bands of :func:`~jnwb.vflip`.
        granular_thickness_um: Width of the ``"input"`` zone, um, as in :func:`label_layers`.
        max_superficial_um, max_deep_um: Thickness prior: distance from the anchor beyond
            which a contact is ``"na"``, um.
        silent_threshold: Both rescaled band profiles below this marks a silent contact.
        smooth_um: Gaussian SD along the shaft for the motif profile, um.
        min_lobe_um, min_lobe_amplitude: Smallest extent (um) and peak height of each lobe
            either side of a motif crossing.
        bad_zone_contacts, bad_zone_fraction: Bad-dense zone rule, in adjacent contacts.
        edge_fraction, edge_jump_z: Outer fraction of the shaft searched for the cortical edge
            and the robust z of the decorrelation jump that marks it.
        stable_sd_um, min_ok_windows, consistency_a, consistency_b: See
            :func:`fuse_laminar_anchors`.
        compute_xflip: Compute the xFLIP boundary for the report; False skips it.
        xflip_n_surrogates: Phase surrogates of the xFLIP null.
        xflip_n_blocks: Block count passed to `xflip`; None (the default) lets xFLIP choose
            among 2 to 4 by its omnibus p.
        rng: Seed or generator of the xFLIP surrogates.
        max_interpolate_run: Longest run of bad contacts interpolated, as ``max_run`` of
            :func:`interpolate_channel_runs`.
        min_contacts: Fewest usable contacts for vFLIP (its ``min_channels``), xFLIP and the
            CSD (its ``min_contacts``).
        min_edge_contacts: Fewest cortex contacts the cortical-edge search needs; with fewer
            no edge is marked.
        nperseg: Welch segment length, samples, of every PSD here, including the power
            criterion of :func:`detect_bad_channels`; capped at the epoch length.
        **bad_channel_kwargs: Passed to :func:`detect_bad_channels`.

    Returns:
        A :class:`LaminarCurationResult`.

    Raises:
        TypeError: If ``rng`` is not an int, a ``numpy.random.Generator``, or ``None``.
        ValueError: On invalid shapes, non-finite data, ``pitch_um``, ``n_windows`` larger
            than the epoch count, ``erp`` without ``erp_times_ms``, or a band
            (``band_low_hz``, ``band_high_hz`` or the ``power_band_hz`` of
            :func:`detect_bad_channels`, default ``(1.0, 150.0)``) that does not end below
            ``fs / 2``; the message names the band. At ``fs`` of 300 Hz or less the default
            bands do not fit: pass bands that do.
        RuntimeError: If ``compute_xflip=True`` and the homogeneous null's Toeplitz
            correlation matrix fails Cholesky factorization.

    References:
        Mendoza-Halliday, D., et al. (2024). A ubiquitous spectrolaminar motif of local field
        potential power across the primate cortex. Nature Neuroscience.
        doi:10.1038/s41593-023-01554-7 -- the 10-19 Hz and 75-150 Hz bands of the motif.
        :func:`evoked_csd_sink` cites the CSD reference.
    """
    params = {k: v for k, v in locals().items()
              if k not in ("lfp", "erp", "erp_times_ms", "bad_channel_kwargs", "rng")}
    params["bad_channel_kwargs"] = dict(bad_channel_kwargs)
    params["rng"] = (int(rng) if isinstance(rng, (int, np.integer)) and not isinstance(rng, bool)
                     else None if rng is None else type(rng).__name__)
    params["xflip_surrogate_seed_entropy"] = None
    pitch = _check_pitch(pitch_um)
    x = _check_channels_first(lfp, "lfp", (3,))
    n, n_ep = x.shape[:2]
    if not (1 <= n_windows <= n_ep):
        raise ValueError(f"n_windows must be in [1, n_epochs={n_ep}], got {n_windows}")
    if erp is not None and erp_times_ms is None:
        raise ValueError("erp needs erp_times_ms")
    nyq = float(fs) / 2.0
    det_kwargs = {"nperseg": nperseg, **bad_channel_kwargs}
    bands = (("band_low_hz", band_low_hz), ("band_high_hz", band_high_hz),
             ("power_band_hz", det_kwargs.get("power_band_hz", POWER_BAND_HZ)))
    over = [f"{name}={tuple(b)!r}" for name, b in bands if nyq > 0 and not float(b[1]) < nyq]
    if over:
        raise ValueError(f"{', '.join(over)} must end below fs/2 = {nyq:g} Hz; pass bands that do "
                         f"(power_band_hz goes through bad_channel_kwargs)")
    gen = resolve_rng(rng, func_name="curate_and_label")
    ch = lambda um: um / pitch  # um -> contacts  # noqa: E731
    x = x - x.mean(axis=2, keepdims=True)
    idx = np.arange(n)
    nan = float("nan")

    # curation
    corr_fs = bad_channel_kwargs.get("correlation_fs_hz", CORRELATION_FS_HZ)
    if detect_bad_channels is _ORIGINAL_DETECT_BAD_CHANNELS:
        det, freqs, epoch_psd, reduced_3d = _detect_bad_channels_core(
            x, fs, return_intermediates=True, **det_kwargs
        )
    else:
        det = detect_bad_channels(x, fs, **det_kwargs)
        freqs = epoch_psd = reduced_3d = None
    bad = det["bad_mask"]
    kernel = np.ones(bad_zone_contacts, dtype=float)
    valid_win = np.convolve(np.ones(n, dtype=float), kernel, "same")
    dens = np.convolve(bad.astype(float), kernel, "same") / np.maximum(valid_win, 1.0)
    unusable = np.zeros(n, dtype=bool)
    for a, b in _runs(dens >= bad_zone_fraction):
        if b - a >= bad_zone_contacts:
            unusable[a:b] = True
    fixed = interpolate_channel_runs(x, bad & ~unusable, max_run=max_interpolate_run, blocked_mask=unusable)
    x = fixed["data"]
    interp = fixed["interpolated_mask"]
    unusable |= fixed["unresolved_mask"]
    if erp is not None:
        erp_c = interpolate_channel_runs(np.asarray(erp, dtype=float), interp, max_run=max_interpolate_run,
                                         blocked_mask=unusable)["data"]
    else:
        erp_c = None

    if epoch_psd is None:
        seg = min(int(nperseg), x.shape[-1])
        freqs, epoch_psd = signal.welch(x, fs=fs, nperseg=seg, axis=-1)
        reduced_3d = _decimated_for_correlation(x, fs, corr_fs)
    elif interp.any():
        seg = min(int(nperseg), x.shape[-1])
        epoch_psd = epoch_psd.copy()
        _, epoch_psd[interp] = signal.welch(x[interp], fs=fs, nperseg=seg, axis=-1)
        reduced_3d = reduced_3d.copy()
        reduced_3d[interp] = _decimated_for_correlation(x[interp], fs, corr_fs)
    pooled = epoch_psd.mean(axis=1)
    win_id = np.minimum((np.arange(n_ep) * n_windows) // n_ep, n_windows - 1)
    win_psd = [epoch_psd[:, win_id == k].mean(axis=1) for k in range(n_windows)]
    reduced = reduced_3d.reshape(n, -1)
    # The rows are every contact in the order given, so the crossover row is a contact index
    # in that order, as vFLIP's crossover is. Only the report reads it; the anchor does not.
    v2_reasons = _vflip2_unmet_bounds(float(fs), x.shape[2], pitch)
    use_idx = np.flatnonzero(~unusable)
    has_interior_unusable = bool(
        use_idx.size == 0 or np.any(unusable[use_idx[0] : use_idx[-1] + 1])
    )
    if has_interior_unusable:
        v2_reasons.append("unresolved interior unusable contacts")
    v2_skipped = "; ".join(v2_reasons) if v2_reasons else None
    v2 = None if v2_skipped else vflip2_from_lfp(x.transpose(0, 2, 1), float(fs), contact_spacing_um=pitch)

    smooth_ch, lobe_ch = ch(smooth_um), max(2, int(round(ch(min_lobe_um))))
    use = ~unusable
    labels = np.full(n, "na", dtype=object)
    empty = dict(labels=labels.astype(str), bad_mask=bad, interpolated_mask=interp, parameters=params)

    def finish(grade: str, **kw: Any) -> LaminarCurationResult:
        base = dict(grade=grade, anchor_um=nan, anchor_source=None, superficial_at_high_index=None,
                    pitch_um=pitch, unusable_mask=~use, window_anchor_um=np.full(n_windows, nan),
                    window_sd_um=nan, consistency_deep=nan, consistency_superficial=nan, n_crossings=0,
                    crossings_um=(), vflip=None, xflip_distance_um=nan, csd_distance_um=nan, csd=None,
                    vflip2=v2, vflip2_distance_um=nan, vflip2_skipped=v2_skipped)
        base.update(empty)
        base.update(kw)
        return LaminarCurationResult(**base)

    if use.sum() < 2 * lobe_ch:
        return finish("F")

    # silent runs at both ends are not cortex and enter no estimate
    use, stripped = _strip_silent_ends(
        pooled, freqs, use, unusable, idx, band_low_hz, band_high_hz, silent_threshold
    )
    if use.sum() < 2 * lobe_ch:
        return finish("F")
    lo, hi = _band_profiles(pooled, freqs, use, band_low_hz, band_high_hz)
    crossings = _motif_crossings(lo, hi, use, smooth_ch, lobe_ch, min_lobe_amplitude)

    c_v, v = _vflip_on(pooled, freqs, use, min_contacts)
    c_m, up_m = crossings[0] if crossings else (nan, None)
    have_v = np.isfinite(c_v) and v.high_peak_contact is not None
    sup_up = bool(v.high_peak_contact > v.low_peak_contact) if have_v else up_m
    anchor = c_v if np.isfinite(c_v) else c_m

    wv, wm = [], []
    for k in range(n_windows):
        wv.append(_vflip_on(win_psd[k], freqs, use, min_contacts)[0])
        lo_k, hi_k = _band_profiles(win_psd[k], freqs, use, band_low_hz, band_high_hz)
        ck = _motif_crossings(lo_k, hi_k, use, smooth_ch, lobe_ch, min_lobe_amplitude)
        wm.append(min((c for c, _ in ck), key=lambda c: abs(c - anchor)) if (ck and np.isfinite(anchor)) else nan)
    win = np.asarray(wv if np.isfinite(c_v) else wm, dtype=float)

    labels, consist_d, consist_s = _label_curated_contacts(
        idx, n, pitch, anchor, sup_up, use, stripped, lo, hi, reduced,
        silent_threshold, granular_thickness_um, max_superficial_um, max_deep_um,
        edge_fraction, edge_jump_z, min_edge_contacts,
    )

    xf, xr = nan, None
    if compute_xflip and use.sum() >= min_contacts and np.isfinite(anchor):
        xr = xflip(reduced[use], n_blocks=xflip_n_blocks, n_surrogates=int(xflip_n_surrogates), rng=gen)
        params["xflip_surrogate_seed_entropy"] = xr.surrogate_seed_entropy
        bounds = idx[use][np.flatnonzero(np.diff(xr.labels)) + 1]
        if xr.accepted and len(bounds):
            xf = float(bounds[np.argmin(np.abs(bounds - anchor))]) * pitch
    csd = None
    if erp_c is not None:
        csd = evoked_csd_sink(erp_c, np.asarray(erp_times_ms, dtype=float), pitch_um=pitch,
                              usable_mask=use, smooth_um=smooth_um, min_contacts=min_contacts)
    fused = fuse_laminar_anchors(
        vflip_um=c_v * pitch, motif_um=c_m * pitch, xflip_um=xf,
        csd_um=nan if csd is None else csd["strongest_position_um"],
        window_um=win * pitch, consistency_deep=consist_d, consistency_superficial=consist_s,
        stable_sd_um=stable_sd_um, min_ok_windows=min_ok_windows,
        consistency_a=consistency_a, consistency_b=consistency_b,
        contact_spacing_um=pitch)
    if fused["grade"] == "F":
        labels[:] = "na"
    # A rejected fit makes no crossover claim, so it has no distance.
    v2_row = v2.crossover_channel if v2 is not None and v2.accepted else None
    v2_dist = _distance_to_anchor(None if v2_row is None else v2_row * pitch, fused["anchor_um"])
    return finish(
        fused["grade"], labels=labels.astype(str), anchor_um=fused["anchor_um"],
        anchor_source=fused["anchor_source"], superficial_at_high_index=sup_up,
        window_anchor_um=win * pitch, window_sd_um=fused["window_sd_um"],
        consistency_deep=consist_d, consistency_superficial=consist_s, n_crossings=len(crossings),
        crossings_um=tuple(c * pitch for c, _ in crossings), vflip=v,
        xflip_distance_um=fused["distance_um"]["xflip"], csd_distance_um=fused["distance_um"]["csd"], csd=csd,
        xflip=xr, vflip2_distance_um=v2_dist)


def _electrode_key(value: Any, name: str) -> Optional[int]:
    """The integer electrode id of ``value``, or None for NaN. A value that is not one raises."""
    message = (f"map_peak_channel_to_layer: {name} holds {value!r}, which is not an integer "
               "electrode id")
    # An array-like has no single truth value, so it is refused before pd.isna() is tested on it.
    if np.ndim(value) != 0:
        raise ValueError(message)
    if pd.isna(value):
        return None
    # A bool or a string would pass float(): True as id 1, "1e1" as id 10.
    if isinstance(value, (bool, np.bool_, str, bytes)):
        raise ValueError(message)
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(message) from None
    if not (np.isfinite(number) and number.is_integer()):
        raise ValueError(message)
    return int(number)


def map_peak_channel_to_layer(units_df: pd.DataFrame, curation: LaminarCurationResult,
                              channel_ids: Sequence) -> np.ndarray:
    """One curated layer label per unit: the label of the unit's peak channel.

    ``curation.labels`` is positional, in the order the LFP rows were given to
    :func:`curate_and_label`, and the result stores no channel identifiers. ``channel_ids``
    gives the electrode id of each of those rows, so a unit's ``peak_channel_id`` is looked up
    in it and never read as a row position. An id that is absent from ``channel_ids`` or NaN
    gets ``"na"``.

    Args:
        units_df: Units table with a ``peak_channel_id`` column.
        curation: The :class:`LaminarCurationResult` of the LFP.
        channel_ids: Electrode id of each LFP row, in the order given to :func:`curate_and_label`.

    Returns:
        ``(n_units,)`` object array of str, in the row order of ``units_df``.

    Raises:
        ValueError: If ``units_df`` has no ``peak_channel_id`` column, ``channel_ids`` and
            ``curation.labels`` differ in length, an id is not an integer, or an id is listed twice.
    """
    if "peak_channel_id" not in units_df.columns:
        raise ValueError("map_peak_channel_to_layer: units_df has no 'peak_channel_id' column, so no "
                         "unit has a peak channel to place")
    labels = np.asarray(curation.labels)
    ids = list(channel_ids)
    if len(ids) != labels.shape[0]:
        raise ValueError(f"map_peak_channel_to_layer: channel_ids has {len(ids)} entries but "
                         f"curation.labels has {labels.shape[0]}; pass the electrode id of each LFP row, "
                         "in the order given to curate_and_label")
    position: Dict[int, int] = {}
    for pos, cid in enumerate(ids):
        key = _electrode_key(cid, "channel_ids")
        if key is None:
            raise ValueError("map_peak_channel_to_layer: channel_ids holds NaN, which is not an "
                             "electrode id")
        if key in position:
            raise ValueError(f"map_peak_channel_to_layer: channel id {key} appears twice in channel_ids")
        position[key] = pos
    out = np.full(len(units_df), "na", dtype=object)
    for i, peak in enumerate(units_df["peak_channel_id"].to_numpy()):
        key = _electrode_key(peak, "peak_channel_id")
        if key is not None and key in position:
            out[i] = str(labels[position[key]])
    return out
