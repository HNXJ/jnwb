"""vFLIP-GI: gain-invariant spectrolaminar crossover from relative spectral composition."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Optional, Tuple, Union

import numpy as np

from .._dictlike import DictAccessMixin
from .._units import require_positive_fs
from ._vflip2 import (
    _FREQ_GRID_RTOL,
    _HIGH_BAND_HZ,
    _LOW_BAND_HZ,
    _MIN_HIGH_BAND_BINS,
    _MIN_LOW_BAND_BINS,
    _ORIENTATIONS,
    LAYER4_THICKNESS_MM,
    _freqbands_idx,
    _goodness,
    _matlab_round,
    _movmean5,
    _psd_hanning,
    _window_peaks_and_cross,
)

#: Default normalization band in Hz: closed interval ``(5.0, 149.0)`` Hz, matching the
#: strict interior of vFLIP2's low (4, 70) and high (40, 150) search bands on a 1 Hz grid.
DEFAULT_NORM_BAND_HZ: Tuple[float, float] = (5.0, 149.0)

#: Reference calibrated omega acceptance threshold for vFLIP-GI on a 32-contact shaft at
#: 100 um contact spacing (disjoint calibration stream).
#: Default calls use :func:`_vflip_gi_omega_cut` conditioned on ``(n_active_channels, contact_spacing_um)``.
VFLIP_GI_OMEGA_CUT: float = 7.06

_GEOMETRY_N_CHANNELS: Tuple[int, ...] = (16, 24, 32, 64)
_GEOMETRY_SPACINGS_UM: Tuple[float, ...] = (25.0, 50.0, 100.0, 150.0, 200.0)

#: Geometry-conditioned 95th-percentile null thresholds indexed by ``(n_channels, contact_spacing_um)``.
#: Calibrated on a disjoint null stream.
_VFLIP_GI_GEOMETRY_CUTS: dict[Tuple[int, float], float] = {
    (16, 25.0): 6.00,
    (16, 50.0): 6.00,
    (16, 100.0): 5.76,
    (16, 150.0): 7.08,
    (16, 200.0): 7.36,
    (24, 25.0): 6.00,
    (24, 50.0): 6.00,
    (24, 100.0): 6.84,
    (24, 150.0): 7.66,
    (24, 200.0): 7.81,
    (32, 25.0): 6.00,
    (32, 50.0): 5.27,
    (32, 100.0): 7.06,
    (32, 150.0): 7.63,
    (32, 200.0): 8.01,
    (64, 25.0): 3.52,
    (64, 50.0): 5.87,
    (64, 100.0): 7.31,
    (64, 150.0): 7.93,
    (64, 200.0): 8.31,
}


def _vflip_gi_omega_cut(n_channels: int, contact_spacing_um: float) -> Tuple[float, str]:
    """Bilinearly interpolate geometry-conditioned omega cut in ``(log(n_channels), spacing)``."""
    ch = int(n_channels)
    sp = float(contact_spacing_um)
    if (ch, sp) in _VFLIP_GI_GEOMETRY_CUTS:
        return float(_VFLIP_GI_GEOMETRY_CUTS[(ch, sp)]), "exact"

    clamped = (
        ch < _GEOMETRY_N_CHANNELS[0]
        or ch > _GEOMETRY_N_CHANNELS[-1]
        or sp < _GEOMETRY_SPACINGS_UM[0]
        or sp > _GEOMETRY_SPACINGS_UM[-1]
    )
    ch_c = min(max(ch, _GEOMETRY_N_CHANNELS[0]), _GEOMETRY_N_CHANNELS[-1])
    sp_c = min(max(sp, _GEOMETRY_SPACINGS_UM[0]), _GEOMETRY_SPACINGS_UM[-1])

    # Locate bracketing channel counts
    ch_lo = max(c for c in _GEOMETRY_N_CHANNELS if c <= ch_c)
    ch_hi = min(c for c in _GEOMETRY_N_CHANNELS if c >= ch_c)
    sp_lo = max(s for s in _GEOMETRY_SPACINGS_UM if s <= sp_c)
    sp_hi = min(s for s in _GEOMETRY_SPACINGS_UM if s >= sp_c)

    t_ch = (
        0.0 if ch_hi == ch_lo
        else (math.log(ch_c) - math.log(ch_lo)) / (math.log(ch_hi) - math.log(ch_lo))
    )
    t_sp = 0.0 if sp_hi == sp_lo else (sp_c - sp_lo) / (sp_hi - sp_lo)

    c00 = _VFLIP_GI_GEOMETRY_CUTS[(ch_lo, sp_lo)]
    c01 = _VFLIP_GI_GEOMETRY_CUTS[(ch_lo, sp_hi)]
    c10 = _VFLIP_GI_GEOMETRY_CUTS[(ch_hi, sp_lo)]
    c11 = _VFLIP_GI_GEOMETRY_CUTS[(ch_hi, sp_hi)]
    cut = (
        (1.0 - t_ch) * (1.0 - t_sp) * c00
        + (1.0 - t_ch) * t_sp * c01
        + t_ch * (1.0 - t_sp) * c10
        + t_ch * t_sp * c11
    )
    return float(cut), ("clamped" if clamped else "interpolated")


@dataclass(frozen=True)
class VFlipGIResult(DictAccessMixin):
    """Best channel window found by vFLIP-GI, and whether its omega clears ``omega_cut``.

    vFLIP-GI measures **relative spectral composition across cortical depth**, whereas
    conventional :func:`vflip2` measures **relative spectral power across cortical depth**.
    Per-contact geometric-mean normalization makes the estimator exact-invariant to arbitrary
    positive, frequency-independent contact gains :math:`g_i` (:math:`g_i^2 P_i(f)`), while
    necessarily discarding genuine broadband biological amplitude differences alongside
    instrumental gain differences. Furthermore, the zero-sum log constraint means any
    single-band depth gradient or :math:`1/f` aperiodic slope gradient manufactures an
    opposing gradient in the complementary band.

    Channel indices are 0-based rows of the input PSD. Every window field except
    ``accepted``, ``omega_cut``, ``omega_cut_source``, ``norm_band_hz``, ``observable``,
    and ``method`` is ``None`` when no window passed peak, crossover, and arrangement checks.
    For downstream ``xflip``/``zflip``, pass ``rows=(res.proximal_channel, res.distal_channel)``.
    """

    accepted: bool
    omega: Optional[float]
    goodness: Optional[float]
    orientation: Optional[str]
    low_band_hz: Optional[Tuple[float, float]]
    high_band_hz: Optional[Tuple[float, float]]
    proximal_channel: Optional[int]
    distal_channel: Optional[int]
    low_peak_channel: Optional[int]
    high_peak_channel: Optional[int]
    crossover_channel: Optional[int]
    omega_cut: float
    norm_band_hz: Tuple[float, float]
    observable: str = "relative_spectral_composition"
    method: str = "vflip_gi"
    omega_cut_source: str = "geometry"
    bad_channel_mask: Optional[np.ndarray] = None
    n_bad_channels: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Convert result container to dictionary for serialization."""
        return {name: getattr(self, name) for name in self.__dataclass_fields__}


def _resolve_norm_band(
    freqs: np.ndarray,
    norm_band_hz: Optional[Tuple[float, float]],
) -> Tuple[np.ndarray, Tuple[float, float]]:
    """Build closed-interval boolean mask and canonical ``(lo, hi)`` tuple."""
    if norm_band_hz is None:
        lo, hi = DEFAULT_NORM_BAND_HZ
    else:
        if isinstance(norm_band_hz, (str, bytes)) or not isinstance(
            norm_band_hz, (tuple, list, np.ndarray)
        ):
            raise ValueError(
                f"norm_band_hz must be a 2-tuple (lo_hz, hi_hz), got {norm_band_hz!r}"
            )
        if len(norm_band_hz) != 2:
            raise ValueError(
                f"norm_band_hz must be a 2-tuple (lo_hz, hi_hz), got {norm_band_hz!r}"
            )
        b0, b1 = norm_band_hz[0], norm_band_hz[1]
        if isinstance(b0, (bool, np.bool_)) or isinstance(b1, (bool, np.bool_)):
            raise ValueError(
                f"norm_band_hz bounds must be real numbers, not bool, got {norm_band_hz!r}"
            )
        lo, hi = float(b0), float(b1)
        if not (np.isfinite(lo) and np.isfinite(hi)) or lo <= 0.0 or lo >= hi:
            raise ValueError(f"norm_band_hz must have finite 0 < lo < hi, got ({lo}, {hi})")

    mask = (freqs >= lo) & (freqs <= hi)
    if int(np.sum(mask)) < 2:
        raise ValueError(
            f"gain_invariant_psd: norm_band_hz ({lo:g}, {hi:g}) Hz contains only "
            f"{int(np.sum(mask))} bins on freqs_hz; at least 2 bins are required."
        )
    return mask, (lo, hi)


def _validate_bad_mask_1d(
    bad_channel_mask: Optional[np.ndarray],
    n_channels: int,
    caller: str,
) -> Optional[np.ndarray]:
    """Validate optional ``(n_channels,)`` boolean ``bad_channel_mask``."""
    if bad_channel_mask is None:
        return None
    mask = np.asarray(bad_channel_mask, dtype=bool)
    if mask.ndim != 1 or mask.shape[0] != n_channels:
        raise ValueError(
            f"{caller}: bad_channel_mask must be 1-D bool of length {n_channels}, got {mask.shape}"
        )
    if np.all(mask):
        raise ValueError(f"{caller}: all channels are masked bad")
    return mask


def _contiguous_good_runs(startrow: int, endrow: int, bad_mask: Optional[np.ndarray]) -> list[Tuple[int, int]]:
    """Return 1-based inclusive ``(run_start, run_end)`` intervals of non-bad rows."""
    if bad_mask is None:
        return [(startrow, endrow)]
    good = ~bad_mask[startrow - 1:endrow]
    d = np.diff(np.r_[0, good.astype(int), 0])
    starts = np.flatnonzero(d == 1)
    stops = np.flatnonzero(d == -1)
    return [(startrow + int(s), startrow + int(e) - 1) for s, e in zip(starts, stops)]


def _validate_psd_and_freqs(
    psd: Any,
    freqs_hz: Any,
    *,
    require_uniform: bool,
    caller: str,
    bad_mask: Optional[np.ndarray] = None,
) -> Tuple[np.ndarray, np.ndarray, int, int]:
    """Validate PSD and frequency grid; return ``(psd_arr, freqs_arr, startrow, endrow)``."""
    psd_arr = np.asarray(psd, dtype=np.float64)
    freqs_arr = np.asarray(freqs_hz, dtype=np.float64)
    if psd_arr.ndim != 2:
        raise ValueError(
            f"{caller}: psd must be 2-D (n_channels, n_freqs), got shape {psd_arr.shape}"
        )
    if freqs_arr.ndim != 1 or freqs_arr.size != psd_arr.shape[1] or freqs_arr.size < 2:
        raise ValueError(
            f"{caller}: freqs_hz must be 1-D with {psd_arr.shape[1]} entries, got {freqs_arr.shape}"
        )
    if not np.all(np.isfinite(freqs_arr)):
        raise ValueError(f"{caller}: freqs_hz must be finite")
    diffs = np.diff(freqs_arr)
    if not np.all(diffs > 0):
        raise ValueError(f"{caller}: freqs_hz must be strictly increasing")
    if require_uniform:
        binsize = float(freqs_arr[1] - freqs_arr[0])
        if not np.allclose(diffs, binsize, rtol=_FREQ_GRID_RTOL, atol=0.0):
            raise ValueError(f"{caller}: freqs_hz must be uniformly spaced and increasing")

    if bad_mask is None:
        present = np.flatnonzero(~np.all(np.isnan(psd_arr), axis=1))
        if present.size == 0:
            raise ValueError(f"{caller}: psd has no non-NaN rows")
        startrow, endrow = int(present[0]) + 1, int(present[-1]) + 1
        if present.size != endrow - startrow + 1:
            raise ValueError(f"{caller}: psd has a NaN row between its first and last non-NaN rows")
        body = psd_arr[startrow - 1:endrow]
    else:
        good = ~bad_mask
        present = np.flatnonzero(good & ~np.all(np.isnan(psd_arr), axis=1))
        if present.size == 0:
            raise ValueError(f"{caller}: psd has no non-NaN good rows")
        startrow, endrow = int(present[0]) + 1, int(present[-1]) + 1
        body = psd_arr[good]

    if not np.all(np.isfinite(body)):
        raise ValueError(f"{caller}: psd rows must be finite")
    if np.any(body < 0):
        raise ValueError(f"{caller}: psd rows must be non-negative")
    return psd_arr, freqs_arr, startrow, endrow


def _gain_invariant_psd_validated(
    psd_arr: np.ndarray,
    startrow: int,
    endrow: int,
    norm_mask: np.ndarray,
    bad_mask: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Compute geometric-mean normalized PSD on already-validated arrays."""
    if bad_mask is None:
        rows = np.arange(startrow - 1, endrow)
    else:
        rows = np.flatnonzero(~bad_mask)
    body = psd_arr[rows]
    zero_in_band = np.any(body[:, norm_mask] <= 0.0, axis=1)
    if np.any(zero_in_band):
        bad_rows = [int(rows[idx]) for idx in np.flatnonzero(zero_in_band)]
        raise ValueError(
            f"gain_invariant_psd: zero power inside norm_band_hz on row(s) {bad_rows}; "
            "geometric-mean normalization requires strictly positive power in the band."
        )

    log_norm = np.log(body[:, norm_mask])
    mean_log = np.mean(log_norm, axis=1, keepdims=True)
    out_body = np.zeros_like(body, dtype=np.float64)
    pos = body > 0.0
    with np.errstate(over="ignore"):
        out_body[pos] = np.exp(
            np.log(body[pos]) - np.broadcast_to(mean_log, body.shape)[pos]
        )
    if not np.all(np.isfinite(out_body)):
        raise ValueError(
            "gain_invariant_psd: overflow in exponential normalization outside norm_band_hz"
        )

    out = np.full_like(psd_arr, np.nan, dtype=np.float64)
    out[rows] = out_body
    return out


def gain_invariant_psd(
    psd: np.ndarray,
    freqs_hz: np.ndarray,
    *,
    norm_band_hz: Optional[Tuple[float, float]] = None,
    bad_channel_mask: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Normalize each contact's PSD by its geometric mean over ``norm_band_hz``.

    Computes

    .. math::

        P_i^{\\mathrm{GI}}(f) = \\frac{P_i(f)}{\\exp\\left(\\langle \\log P_i(f') \\rangle_{f'}\\right)}

    in log-space so that arbitrary positive, frequency-independent contact gains :math:`g_i`
    (:math:`P_i(f) \\mapsto g_i^2 P_i(f)`) cancel to machine precision before exponentiation.
    Because :math:`\\sum_{f' \\in \\mathcal{F}_{\\mathrm{norm}}} \\log P_i^{\\mathrm{GI}}(f') = 0`
    per contact, any single-band depth gradient or :math:`1/f` slope tilt induces an opposing
    gradient in the complementary frequency band.

    Args:
        psd: 2-D power spectral density array of shape ``(n_channels, n_freqs)``.
            Leading/trailing all-NaN rows are preserved as NaN; active rows must be
            finite, non-negative, and strictly positive across ``norm_band_hz``.
        freqs_hz: 1-D strictly increasing frequency grid in Hz.
        norm_band_hz: Optional closed ``(lo_hz, hi_hz)`` normalization band in Hz
            (``0 < lo < hi``). Defaults to ``DEFAULT_NORM_BAND_HZ`` (``(5.0, 149.0)`` Hz).

    Returns:
        2-D ``float64`` array of shape ``(n_channels, n_freqs)`` containing
        :math:`P_i^{\\mathrm{GI}}(f)` (with leading/trailing all-NaN rows preserved).

    Raises:
        TypeError: If ``freqs_hz`` is omitted.
        ValueError: If array shapes, frequencies, or ``norm_band_hz`` are invalid, if any
            active or edge-partial row is non-finite or negative, if ``norm_band_hz`` has
            zero power, or if out-of-band normalization overflows float64.

    References:
        Major et al. (2025), *Nature Neuroscience*, ``doi:10.1038/s41593-025-02168-x``;
        Mendoza-Halliday et al. (2024), *Nature Neuroscience*, ``doi:10.1038/s41593-023-01554-7``;
        Aitchison, J. (1986), *The Statistical Analysis of Compositional Data*.
        (``vFLIP-GI`` is a JNWB-original extension with no external peer-reviewed source.)
    """
    psd_arr = np.asarray(psd, dtype=np.float64)
    bad_mask = _validate_bad_mask_1d(bad_channel_mask, psd_arr.shape[0], "gain_invariant_psd") if psd_arr.ndim == 2 else None
    psd_arr, freqs_arr, startrow, endrow = _validate_psd_and_freqs(
        psd_arr, freqs_hz, require_uniform=False, caller="gain_invariant_psd", bad_mask=bad_mask
    )
    norm_mask, _ = _resolve_norm_band(freqs_arr, norm_band_hz)
    return _gain_invariant_psd_validated(psd_arr, startrow, endrow, norm_mask, bad_mask=bad_mask)


def _resolve_omega_cut(
    omega_cut: Union[float, str],
    n_active_channels: int,
    contact_spacing_um: float,
) -> Tuple[float, str]:
    """Resolve explicit numeric ``omega_cut`` or geometry-conditioned calibrated cut."""
    if isinstance(omega_cut, str):
        if omega_cut != "geometry":
            raise ValueError(
                f"omega_cut string must be 'geometry', got {omega_cut!r}"
            )
        return _vflip_gi_omega_cut(n_active_channels, contact_spacing_um)
    if isinstance(omega_cut, (bool, np.bool_)):
        raise ValueError(f"omega_cut must be a finite real number or 'geometry', got {omega_cut!r}")
    cut = float(omega_cut)
    if not np.isfinite(cut):
        raise ValueError(f"omega_cut must be finite, got {omega_cut}")
    return cut, "fixed"


def vflip_gi(
    psd: np.ndarray,
    freqs_hz: np.ndarray,
    *,
    contact_spacing_um: float,
    orientation: str = "both",
    layer4_thickness_mm: Optional[float] = None,
    omega_cut: Union[float, str] = "geometry",
    norm_band_hz: Optional[Tuple[float, float]] = None,
    bad_channel_mask: Optional[np.ndarray] = None,
) -> VFlipGIResult:
    """Gain-invariant vFLIP (vFLIP-GI) on a precomputed PSD matrix.

    Applies within-contact geometric-mean normalization (:func:`gain_invariant_psd`)
    to strip arbitrary positive scalar contact gains :math:`g_i^2`, then runs vFLIP2's
    frequency-wise across-contact normalization, adaptive band selection, quadratic
    regression goodness, and :math:`\\omega` window search.

    Scientific scope and limitations:
        1. **Relative spectral composition vs relative spectral power:** vFLIP-GI tests
           whether *spectral shape* varies across depth, whereas :func:`vflip2` tests
           whether *relative band power* varies across depth. Because normalized log power
           sums to zero per contact, a single-band biological gradient (e.g., gamma-only)
           or a pure :math:`1/f` tilt manufactures an opposing gradient in the complementary
           band; inspect :func:`diagnose_vflip_gi` heuristic flags (:func:`vflip2` rejects
           pure tilt 0/500 but accepts 63-93% of single-band ramps in 32-contact, 100 um
           synthetic sweeps and is gain-sensitive; an unset flag does not clear a fit).
        2. **Crossover localization and anatomical landmarks:** In synthetic planted-motif
           benchmarks at 100 um spacing, ``vflip_gi`` recovers the planted crossover within
           1 contact on 18-26% of probes (median absolute error ~3 contacts = 300 um),
           with systematic shift when low and high bands have unequal bandwidths. Thus
           ``crossover_channel`` can diverge from :func:`vflip2` and anatomical Layer 4
           by hundreds of micrometers to millimeter scale; treat it as a spectral-composition
           landmark requiring independent CSD or histological confirmation.
        3. **Bin-width sensitivity:** Inherited from ``vflip2``, ``omega`` includes
           ``log(n_low * n_high * df^2)`` and uses 5-bin ``movmean`` smoothing.
        4. **Interop:** Pass ``res`` directly or ``rows=(res.proximal_channel, res.distal_channel)``
           to :func:`xflip` or :func:`zflip`.

    Args:
        psd: ``(n_channels, n_freqs)`` power spectral density ordered along the shaft.
            Leading/trailing all-NaN rows are excluded; active rows must be finite,
            non-negative, and strictly positive across ``norm_band_hz``.
        freqs_hz: ``(n_freqs,)`` uniformly spaced increasing frequencies in Hz.
        contact_spacing_um: Inter-contact spacing in micrometers (``0 < spacing <= 200``).
        orientation: ``"both"`` (default), ``"upright"``, or ``"inverted"``.
        layer4_thickness_mm: Minimum window span in mm (default ``LAYER4_THICKNESS_MM``).
        omega_cut: Finite numeric threshold or ``"geometry"`` (default, uses
            ``(n_active_channels, contact_spacing_um)`` calibration table;
            ``jnwb.laminar.VFLIP_GI_OMEGA_CUT`` is the 32-contact, 100 um reference).
        norm_band_hz: Optional closed ``(lo_hz, hi_hz)`` normalization band passed to
            :func:`gain_invariant_psd` (default ``(5.0, 149.0)`` Hz).

    Returns:
        :class:`VFlipGIResult`.

    Raises:
        TypeError: If ``freqs_hz`` or ``contact_spacing_um`` is omitted or wrongly typed.
        ValueError: If inputs are non-finite, negative, out of range, or invalid.

    References:
        Major et al. (2025), *Nature Neuroscience*, ``doi:10.1038/s41593-025-02168-x``;
        Mendoza-Halliday et al. (2024), *Nature Neuroscience*, ``doi:10.1038/s41593-023-01554-7``;
        Aitchison, J. (1986), *The Statistical Analysis of Compositional Data*.
        (``vFLIP-GI`` is a JNWB-original extension with no external peer-reviewed source.)
    """
    psd_raw = np.asarray(psd, dtype=np.float64)
    bad_mask = _validate_bad_mask_1d(bad_channel_mask, psd_raw.shape[0], "vflip_gi") if psd_raw.ndim == 2 else None
    psd_arr, freqs_arr, startrow, endrow = _validate_psd_and_freqs(
        psd_raw, freqs_hz, require_uniform=True, caller="vflip_gi", bad_mask=bad_mask
    )
    if isinstance(contact_spacing_um, (bool, np.bool_)) or not (
        np.isfinite(contact_spacing_um) and contact_spacing_um > 0
    ):
        raise ValueError(f"contact_spacing_um must be finite and positive, got {contact_spacing_um}")
    if contact_spacing_um > 200:
        raise ValueError(
            f"vflip_gi: contact_spacing_um must be at most 200 um, got {contact_spacing_um}"
        )
    if layer4_thickness_mm is None:
        layer4 = LAYER4_THICKNESS_MM
    else:
        if isinstance(layer4_thickness_mm, (bool, np.bool_)):
            raise ValueError(
                f"layer4_thickness_mm must be a positive real number, got {layer4_thickness_mm!r}"
            )
        layer4 = float(layer4_thickness_mm)
    if not (np.isfinite(layer4) and layer4 > 0):
        raise ValueError(f"layer4_thickness_mm must be finite and positive, got {layer4}")
    if orientation not in _ORIENTATIONS:
        raise ValueError(f"orientation must be one of {sorted(_ORIENTATIONS)}, got {orientation!r}")

    n_active = (endrow - startrow + 1) if bad_mask is None else int(np.sum(~bad_mask[startrow - 1:endrow]))
    cut_val, cut_source = _resolve_omega_cut(omega_cut, n_active, float(contact_spacing_um))
    norm_mask, norm_band_used = _resolve_norm_band(freqs_arr, norm_band_hz)
    psd_gi = _gain_invariant_psd_validated(psd_arr, startrow, endrow, norm_mask, bad_mask=bad_mask)

    binsize = float(freqs_arr[1] - freqs_arr[0])
    intdist = float(contact_spacing_um) / 1000.0
    step = _matlab_round(0.1 / intdist)
    minrange = int(math.ceil(layer4 / intdist))
    want = _ORIENTATIONS[orientation]

    best_omega, best = -np.inf, None
    low_mask = (freqs_arr > _LOW_BAND_HZ[0]) & (freqs_arr < _LOW_BAND_HZ[1])
    high_mask = (freqs_arr > _HIGH_BAND_HZ[0]) & (freqs_arr < _HIGH_BAND_HZ[1])
    if int(np.sum(low_mask)) < _MIN_LOW_BAND_BINS or int(np.sum(high_mask)) < _MIN_HIGH_BAND_BINS:
        raise ValueError(
            f"vflip_gi: freqs_hz ({freqs_arr[0]:g}..{freqs_arr[-1]:g} Hz) lacks enough bins in "
            f"low {_LOW_BAND_HZ} or high {_HIGH_BAND_HZ} search bands."
        )
    good_runs = _contiguous_good_runs(startrow, endrow, bad_mask)
    for run_start, run_end in good_runs:
        proximals = range(run_start, run_end - minrange + 2, step) if step > 0 else range(0)
        for proximal in proximals:
            running_max = np.maximum.accumulate(psd_gi[proximal - 1:run_end], axis=0)
            for distal in range(proximal + minrange, run_end + 1, step):
                window = psd_gi[proximal - 1:distal]
                w_max = running_max[distal - proximal]
                half = (distal - proximal) // 2
                if half == 0:
                    s1 = s2 = np.full(freqs_arr.size, np.nan)
                else:
                    # Zero-max windows leave w_max == 0; np.where returns 0.0 instead of NaN while errstate suppresses 0/0 warnings.
                    with np.errstate(divide="ignore", invalid="ignore"):
                        r1 = np.where(w_max > 0.0, window[:half].mean(axis=0) / w_max, 0.0)
                        r2 = np.where(w_max > 0.0, window[-half:].mean(axis=0) / w_max, 0.0)
                        s1 = _movmean5(r1)
                        s2 = _movmean5(r2)
                deep_idx, sup_idx, orient = _freqbands_idx(freqs_arr, s1, s2, low_mask, high_mask)
                if deep_idx.size == 0 or sup_idx.size == 0:
                    continue
                with np.errstate(divide="ignore", invalid="ignore"):
                    lowband = (window[:, deep_idx] / w_max[deep_idx]).mean(axis=1)
                    highband = (window[:, sup_idx] / w_max[sup_idx]).mean(axis=1)
                geom = _window_peaks_and_cross(
                    lowband, highband, proximal, distal, run_start, run_end, half, minrange, orient
                )
                if geom is None:
                    continue
                low_peak, high_peak, cross = geom
                ps_dist = float(np.sqrt(np.sum((s1 - s2) ** 2)))
                band_dist = float(np.sqrt(np.sum((lowband - highband) ** 2)))
                goodness = _goodness(lowband, highband)
                if (want == -1 and goodness > 0) or (want == 1 and goodness < 0):
                    goodness = 0.0
                ch_span = abs(proximal - distal) * (intdist / 0.1)
                f_span = deep_idx.size * sup_idx.size * binsize ** 2
                with np.errstate(divide="ignore", invalid="ignore"):
                    omega = float(np.log(ps_dist * band_dist * abs(goodness) * ch_span * f_span))
                if omega != 0 and omega > best_omega:
                    best_omega = omega
                    best = (
                        goodness, freqs_arr[deep_idx[0]], freqs_arr[deep_idx[-1]],
                        freqs_arr[sup_idx[0]], freqs_arr[sup_idx[-1]], proximal, distal,
                        low_peak, high_peak, int(cross), omega, orient,
                    )

    n_bad = int(np.sum(bad_mask)) if bad_mask is not None else 0
    if best is None:
        return VFlipGIResult(
            accepted=False,
            omega=None,
            goodness=None,
            orientation=None,
            low_band_hz=None,
            high_band_hz=None,
            proximal_channel=None,
            distal_channel=None,
            low_peak_channel=None,
            high_peak_channel=None,
            crossover_channel=None,
            omega_cut=float(cut_val),
            norm_band_hz=norm_band_used,
            omega_cut_source=cut_source,
            bad_channel_mask=bad_mask,
            n_bad_channels=n_bad,
        )

    goodness, lo0, lo1, hi0, hi1, proximal, distal, low_peak, high_peak, cross, omega, orient = best
    return VFlipGIResult(
        accepted=bool(omega > cut_val),
        omega=float(omega),
        goodness=float(goodness),
        orientation="upright" if orient == 1 else "inverted",
        low_band_hz=(float(lo0), float(lo1)),
        high_band_hz=(float(hi0), float(hi1)),
        proximal_channel=proximal - 1,
        distal_channel=distal - 1,
        low_peak_channel=low_peak - 1,
        high_peak_channel=high_peak - 1,
        crossover_channel=cross - 1,
        omega_cut=float(cut_val),
        norm_band_hz=norm_band_used,
        omega_cut_source=cut_source,
        bad_channel_mask=bad_mask,
        n_bad_channels=n_bad,
    )


def vflip_gi_from_lfp(
    lfp,
    fs: float,
    *,
    contact_spacing_um: float,
    orientation: str = "both",
    layer4_thickness_mm: Optional[float] = None,
    omega_cut: Union[float, str] = "geometry",
    norm_band_hz: Optional[Tuple[float, float]] = None,
    bad_channel_mask: Optional[np.ndarray] = None,
) -> VFlipGIResult:
    """Gain-invariant vFLIP (vFLIP-GI) from LFP time series.

    Computes the Hanning-window PSD matching :func:`vflip2_from_lfp`, then calls
    :func:`vflip_gi`. Exact-invariant to per-contact multiplicative scalar gains
    :math:`g_i > 0` applied to ``lfp`` rows. See :func:`vflip_gi` for composition
    vs power semantics, single-band gradient caveats, and anatomical landmark limits.

    Args:
        lfp: ``(n_channels, n_samples)`` continuous voltage, ``(n_channels, n_samples, n_trials)``,
            or a list of ``(n_channels, n_samples_k)`` trials.
        fs: Sampling rate in Hz (finite, at least 300 Hz; integer for continuous input).
        contact_spacing_um: Inter-contact spacing in micrometers (``0 < spacing <= 200``).
        orientation: ``"both"`` (default), ``"upright"``, or ``"inverted"``.
        layer4_thickness_mm: Minimum window span in mm (default ``LAYER4_THICKNESS_MM``).
        omega_cut: Finite numeric threshold or ``"geometry"`` (default).
        norm_band_hz: Optional closed ``(lo_hz, hi_hz)`` normalization band.

    Returns:
        :class:`VFlipGIResult`.

    Raises:
        TypeError: If ``contact_spacing_um`` is omitted or wrongly typed.
        ValueError: If ``lfp`` is non-finite or wrongly shaped, ``fs < 300``, or
            parameters fail validation.

    References:
        Major et al. (2025), *Nature Neuroscience*, ``doi:10.1038/s41593-025-02168-x``
        (vFLIP-GI extends vFLIP2 with per-contact compositional log-ratio normalization).
    """
    if isinstance(fs, (bool, np.bool_)) or not isinstance(fs, (int, float, np.integer, np.floating)):
        raise ValueError(f"fs must be a real number, got {fs!r}")
    fs = require_positive_fs(fs, "vflip_gi_from_lfp")
    if fs / 2 < _HIGH_BAND_HZ[1]:
        raise ValueError(
            f"vflip_gi_from_lfp: fs must be at least 300 Hz, so that the Nyquist frequency fs / 2 "
            f"reaches the 150 Hz band edge; got fs={fs:g}"
        )
    bad_mask: Optional[np.ndarray] = None
    if isinstance(lfp, (list, tuple)):
        trials = [np.asarray(t, dtype=float) for t in lfp]
        if not trials or any(t.ndim != 2 for t in trials):
            raise ValueError("a list lfp must hold one or more (n_channels, n_samples) trials")
        if len({t.shape[0] for t in trials}) != 1 or min(t.shape[1] for t in trials) < 1:
            raise ValueError("every trial must have the same channel count and a sample")
        n_ch = trials[0].shape[0]
        bad_mask = _validate_bad_mask_1d(bad_channel_mask, n_ch, "vflip_gi_from_lfp")
        good_sel = slice(None) if bad_mask is None else ~bad_mask
        for t in trials:
            if not np.all(np.isfinite(t[good_sel])):
                raise ValueError("vflip_gi_from_lfp: lfp must be finite")
        trials_good = trials if bad_mask is None else [t[good_sel] for t in trials]
    else:
        lfp_arr = np.asarray(lfp, dtype=float)
        if lfp_arr.ndim == 3:
            if min(lfp_arr.shape) < 1:
                raise ValueError(f"lfp has an empty axis, shape {lfp_arr.shape}")
            n_ch = lfp_arr.shape[0]
            bad_mask = _validate_bad_mask_1d(bad_channel_mask, n_ch, "vflip_gi_from_lfp")
            good_sel = slice(None) if bad_mask is None else ~bad_mask
            if not np.all(np.isfinite(lfp_arr[good_sel])):
                raise ValueError("vflip_gi_from_lfp: lfp must be finite")
            trials_good = lfp_arr[good_sel]
        elif lfp_arr.ndim == 2:
            if not fs.is_integer():
                raise ValueError(
                    f"continuous lfp needs an integer fs, got {fs}: vflip_gi_from_lfp cuts it "
                    "into trials of fs samples"
                )
            per_trial = int(fs)
            n_trials = lfp_arr.shape[1] // per_trial
            if lfp_arr.shape[0] < 1 or n_trials < 1:
                raise ValueError(
                    f"continuous lfp needs at least one {per_trial}-sample trial, got shape "
                    f"{lfp_arr.shape}"
                )
            n_ch = lfp_arr.shape[0]
            bad_mask = _validate_bad_mask_1d(bad_channel_mask, n_ch, "vflip_gi_from_lfp")
            good_sel = slice(None) if bad_mask is None else ~bad_mask
            if not np.all(np.isfinite(lfp_arr[good_sel])):
                raise ValueError("vflip_gi_from_lfp: lfp must be finite")
            lfp_sub = lfp_arr[good_sel]
            trials_good = lfp_sub[:, :n_trials * per_trial].reshape(
                lfp_sub.shape[0], n_trials, per_trial
            )
            trials_good = trials_good.transpose(0, 2, 1)
        else:
            raise ValueError(
                "lfp must be (n_channels, n_samples) or (n_channels, n_samples, n_trials), "
                f"got shape {lfp_arr.shape}"
            )
    try:
        psd_good = _psd_hanning(trials_good, fs)
    except ValueError as exc:
        msg = str(exc)
        if msg.startswith("vflip2_from_lfp:"):
            msg = "vflip_gi_from_lfp:" + msg[len("vflip2_from_lfp:"):]
        raise ValueError(msg) from exc
    if bad_mask is None:
        psd = psd_good
    else:
        psd = np.full((n_ch, psd_good.shape[1]), np.nan, dtype=np.float64)
        psd[~bad_mask] = psd_good
    freqs = np.arange(1, psd.shape[1] + 1, dtype=float)
    return vflip_gi(
        psd,
        freqs,
        contact_spacing_um=contact_spacing_um,
        orientation=orientation,
        layer4_thickness_mm=layer4_thickness_mm,
        omega_cut=omega_cut,
        norm_band_hz=norm_band_hz,
        bad_channel_mask=bad_mask,
    )


@dataclass
class VFlipGIDiagnosis(DictAccessMixin):
    """Diagnostic summary accompanying a :func:`vflip_gi` run."""

    result: VFlipGIResult
    in_calibration_domain: bool
    domain_warnings: Tuple[str, ...]
    aperiodic_tilt_flag: bool
    aperiodic_exponent_range: float
    aperiodic_excess_result: Optional[Any]
    single_band_flag: bool
    low_band_r: float
    high_band_r: float
    vflip2_concordant: Optional[bool]
    notes: Tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        """Convert diagnosis container to dictionary for serialization."""
        return {name: getattr(self, name) for name in self.__dataclass_fields__}


def diagnose_vflip_gi(
    psd: np.ndarray,
    freqs_hz: np.ndarray,
    *,
    contact_spacing_um: float,
    orientation: str = "both",
    layer4_thickness_mm: Optional[float] = None,
    omega_cut: Union[float, str] = "geometry",
    norm_band_hz: Optional[Tuple[float, float]] = None,
    bad_channel_mask: Optional[np.ndarray] = None,
    compare_vflip2: bool = False,
) -> VFlipGIDiagnosis:
    """Run :func:`vflip_gi` unmodified with heuristic domain, 1/f-tilt, and single-band checks.

    Reports calibration-domain bounds (``[16, 64]`` channels, ``[25, 200]`` um spacing,
    ``1.0`` Hz grid, ``<= 150`` Hz ceiling), heuristic aperiodic-excess gradient flags
    (``exponent_range >= 0.3`` without opposing ``|r| >= 0.3`` bands; single-band ``|r| >= 0.5``
    with weak complementary band ``|r| < 0.3``), and optional ``vflip2`` concordance
    (within 2 contacts). These diagnostic thresholds are heuristic indicators, not
    independently calibrated classifiers.

    Args:
        psd: ``(n_channels, n_freqs)`` positive power spectral density on good contacts.
        freqs_hz: Uniform 1-D frequency grid in Hz.
        contact_spacing_um: Inter-contact spacing in micrometers (``0 < spacing <= 200``).
        orientation: ``"both"`` (default), ``"upright"``, or ``"inverted"``.
        layer4_thickness_mm: Minimum window span in mm (default ``LAYER4_THICKNESS_MM``).
        omega_cut: Finite numeric threshold or ``"geometry"`` (default).
        norm_band_hz: Optional closed ``(lo_hz, hi_hz)`` normalization band.
        bad_channel_mask: Optional 1-D boolean mask of bad contacts.
        compare_vflip2: When ``True``, also run :func:`vflip2` to report concordance.

    Returns:
        :class:`VFlipGIDiagnosis`.

    Raises:
        TypeError: If ``contact_spacing_um`` or another required argument has a wrong type.
        ValueError: Propagated from :func:`vflip_gi` or :func:`aperiodic_excess_psd` on
            invalid inputs.

    References:
        Major, A. J., et al. (2025). A. J. Major et al. reply. *Nature Neuroscience* 29(2),
        284-286. doi:10.1038/s41593-025-02168-x -- vFLIP2 and its gain-invariant
        ``vflip_gi`` extension whose domain and confounds this diagnostic summarizes.
    """
    from scipy.stats import spearmanr
    from ._vflip2 import vflip2
    from ._vflip_aperiodic import aperiodic_excess_psd

    res = vflip_gi(
        psd,
        freqs_hz,
        contact_spacing_um=contact_spacing_um,
        orientation=orientation,
        layer4_thickness_mm=layer4_thickness_mm,
        omega_cut=omega_cut,
        norm_band_hz=norm_band_hz,
        bad_channel_mask=bad_channel_mask,
    )
    freqs = np.asarray(freqs_hz, dtype=float)
    n_ch = int(np.asarray(psd).shape[0])
    n_active = n_ch - int(res.n_bad_channels)
    sp = float(contact_spacing_um)
    df = float(freqs[1] - freqs[0]) if freqs.size >= 2 else float("nan")

    domain_warnings: list[str] = []
    in_domain = True
    if n_active < 16 or n_active > 64:
        in_domain = False
        domain_warnings.append(
            f"n_active_channels={n_active} is outside calibrated [16, 64] channel range"
        )
    if sp < 25.0 or sp > 200.0:
        in_domain = False
        domain_warnings.append(
            f"contact_spacing_um={sp:g} is outside calibrated [25, 200] um range"
        )
    if not (np.isfinite(df) and abs(df - 1.0) <= 0.1):
        in_domain = False
        domain_warnings.append(
            f"frequency spacing df={df:g} Hz differs from calibrated 1.0 Hz grid"
        )
    if freqs.size == 0 or freqs[-1] > 150.0:
        in_domain = False
        domain_warnings.append(
            f"frequency ceiling {float(freqs[-1]) if freqs.size else 0.0:g} Hz exceeds calibrated 150 Hz range"
        )
    if 56 <= n_active <= 64 and 45.0 <= sp <= 110.0:
        domain_warnings.append(
            "near (64, 50)/(64, 100) um boundary where held-out null FPR reached 0.076 (CI [0.054, 0.103])"
        )

    excess_res: Optional[Any] = None
    exponent_range = float("nan")
    low_r = float("nan")
    high_r = float("nan")
    tilt_flag = False
    single_band_flag = False
    notes: list[str] = []

    try:
        excess_res = aperiodic_excess_psd(psd, freqs, bad_channel_mask=bad_channel_mask)
        excess_log, exponents, _ = excess_res
        good_mask = np.ones(n_ch, dtype=bool) if res.bad_channel_mask is None else ~res.bad_channel_mask
        good_exp = exponents[good_mask]
        exponent_range = float(np.ptp(good_exp)) if good_exp.size else 0.0

        low_sel = (freqs >= 8.0) & (freqs <= 30.0)
        high_sel = (freqs >= 50.0) & (freqs <= 150.0)
        if np.any(low_sel) and np.any(high_sel) and int(np.sum(good_mask)) >= 4:
            depth = np.arange(int(np.sum(good_mask)), dtype=float)
            low_prof = np.mean(excess_log[good_mask][:, low_sel], axis=1)
            high_prof = np.mean(excess_log[good_mask][:, high_sel], axis=1)
            low_r = float(spearmanr(depth, low_prof).statistic) if np.ptp(low_prof) > 1e-10 else 0.0
            high_r = float(spearmanr(depth, high_prof).statistic) if np.ptp(high_prof) > 1e-10 else 0.0
            if not np.isfinite(low_r):
                low_r = 0.0
            if not np.isfinite(high_r):
                high_r = 0.0
            opposing_excess = (low_r * high_r < 0.0) and (abs(low_r) >= 0.3) and (abs(high_r) >= 0.3)
            if res.accepted and not opposing_excess and exponent_range >= 0.3:
                tilt_flag = True
                notes.append(
                    f"accepted vflip_gi motif without opposing aperiodic-excess gradients "
                    f"(exponent_range={exponent_range:.2f}, low_r={low_r:.2f}, high_r={high_r:.2f})"
                )
            if res.accepted and ((abs(low_r) >= 0.5) != (abs(high_r) >= 0.5) or (
                max(abs(low_r), abs(high_r)) >= 0.5 and min(abs(low_r), abs(high_r)) < 0.3
            )):
                single_band_flag = True
                notes.append(
                    f"dominant single-band excess gradient (low_r={low_r:.2f}, high_r={high_r:.2f})"
                )
    except ValueError as exc:
        notes.append(f"aperiodic diagnostic skipped: {exc}")

    concordant: Optional[bool] = None
    if compare_vflip2:
        if res.n_bad_channels > 0:
            notes.append("vflip2 comparison skipped: bad_channel_mask present")
        else:
            try:
                v2 = vflip2(
                    psd,
                    freqs,
                    contact_spacing_um=contact_spacing_um,
                    orientation=orientation,
                    layer4_thickness_mm=layer4_thickness_mm,
                )
                concordant = bool(v2.accepted == res.accepted and (
                    not res.accepted or abs(int(v2.crossover_channel) - int(res.crossover_channel)) <= 2
                ))
            except ValueError as exc:
                notes.append(f"vflip2 comparison skipped: {exc}")

    return VFlipGIDiagnosis(
        result=res,
        in_calibration_domain=in_domain,
        domain_warnings=tuple(domain_warnings),
        aperiodic_tilt_flag=tilt_flag,
        aperiodic_exponent_range=exponent_range,
        aperiodic_excess_result=excess_res,
        single_band_flag=single_band_flag,
        low_band_r=low_r,
        high_band_r=high_r,
        vflip2_concordant=concordant,
        notes=tuple(notes),
    )
