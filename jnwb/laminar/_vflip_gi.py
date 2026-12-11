"""vFLIP-GI: gain-invariant spectrolaminar crossover from relative spectral composition."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Optional, Tuple

import numpy as np

from .._dictlike import DictAccessMixin
from .._units import Default, REQUIRED, require_positive_fs, resolve_unit_alias
from ._vflip2 import (
    LAYER4_THICKNESS_MM,
    _FREQ_GRID_RTOL,
    _HIGH_BAND_HZ,
    _LOW_BAND_HZ,
    _ORIENTATIONS,
    _freqbands_idx,
    _goodness,
    _matlab_round,
    _movmean5,
    _psd_hanning,
    _window_peaks_and_cross,
)

#: Default normalization band in Hz: strict interior (4, 150) Hz, matching the union of
#: vFLIP2's low (4, 70) and high (40, 150) search bands while excluding DC (0 Hz).
DEFAULT_NORM_BAND_HZ: Tuple[float, float] = (float(_LOW_BAND_HZ[0]), float(_HIGH_BAND_HZ[1]))

#: Calibrated 4-parameter geometry-conditioned null model coefficients fitted strictly on
#: ``cal_seed=0`` synthetic probes (``artifacts/benchmarks/calibration/vflip_gi_calibration.md``):
#: ``b0 + b1*log(spacing_um) + b2*log(1 + n_windows) + b3/minrange + delta``.
_OMEGA_CUT_BETA: Tuple[float, float, float, float] = (
    -4.074680096636907,
    2.3221268081222903,
    0.2046801945346621,
    -4.821825257274946,
)
_OMEGA_CUT_DELTA: float = 0.26793655007968886
_OMEGA_CUT_FLOOR: float = 4.0

#: Reference omega acceptance threshold for vFLIP-GI at canonical (100 um, 32 contacts).
#: When ``omega_cut=None`` (default), :func:`vflip_gi` and :func:`vflip_gi_from_lfp` use
#: :func:`vflip_gi_omega_cut` for the probe's actual spacing and active channel count.
VFLIP_GI_OMEGA_CUT: float = 7.29


def vflip_gi_omega_cut(
    contact_spacing_um: float,
    n_channels: int,
    *,
    layer4_thickness_mm: Optional[float] = None,
) -> float:
    """Geometry-conditioned 95th-percentile null threshold for :func:`vflip_gi`.

    Computes the calibrated acceptance threshold :math:`\\omega_{\\mathrm{crit}}(\\Delta z, N)`
    from the probe's contact spacing, active contact count, and exact window-search count
    (:math:`N_{\\mathrm{windows}}`). Fitted on ``cal_seed=0`` synthetic null probes and
    verified on ``eval_seed=10000`` across 31 grid and intermediate geometries (all held-out
    null false-positive rates <= 0.045; ``artifacts/benchmarks/calibration/vflip_gi_calibration.md``).

    Args:
        contact_spacing_um: Inter-contact spacing in micrometers (``0 < spacing <= 200``).
        n_channels: Number of active contacts along the shaft (``>= 2``).
        layer4_thickness_mm: Minimum window span in mm (default ``LAYER4_THICKNESS_MM``).

    Returns:
        Calibrated finite threshold rounded up to 2 decimal places (floored at ``4.0``).
    """
    if isinstance(contact_spacing_um, bool) or not (
        isinstance(contact_spacing_um, (int, float, np.integer, np.floating))
        and np.isfinite(contact_spacing_um)
        and float(contact_spacing_um) > 0.0
    ):
        raise ValueError(f"contact_spacing_um must be finite and positive, got {contact_spacing_um!r}")
    sp = float(contact_spacing_um)
    if sp > 200.0:
        raise ValueError(f"vflip_gi_omega_cut: contact_spacing_um must be at most 200 um, got {sp}")
    if isinstance(n_channels, bool) or not isinstance(n_channels, (int, np.integer)) or int(n_channels) < 2:
        raise ValueError(f"n_channels must be an integer >= 2, got {n_channels!r}")
    n_ch = int(n_channels)
    layer4 = LAYER4_THICKNESS_MM if layer4_thickness_mm is None else float(layer4_thickness_mm)
    if not (np.isfinite(layer4) and layer4 > 0.0):
        raise ValueError(f"layer4_thickness_mm must be finite and positive, got {layer4}")

    intdist = sp / 1000.0
    step = _matlab_round(0.1 / intdist)
    minrange = int(math.ceil(layer4 / intdist))
    if step <= 0 or n_ch < minrange + 1:
        return _OMEGA_CUT_FLOOR
    n_windows = 0
    for proximal in range(1, n_ch - minrange + 2, step):
        n_windows += len(range(proximal + minrange, n_ch + 1, step))
    if n_windows <= 0:
        return _OMEGA_CUT_FLOOR
    b0, b1, b2, b3 = _OMEGA_CUT_BETA
    raw = b0 + b1 * math.log(sp) + b2 * math.log(1.0 + n_windows) + b3 / float(minrange) + _OMEGA_CUT_DELTA
    return float(max(_OMEGA_CUT_FLOOR, math.ceil(raw * 100.0) / 100.0))


@dataclass(frozen=True)
class VFlipGIResult(DictAccessMixin):
    """Best channel window found by vFLIP-GI, and whether its omega clears ``omega_cut``.

    vFLIP-GI measures **relative spectral composition across cortical depth**, whereas
    conventional :func:`vflip2` measures **relative spectral power across cortical depth**.
    Per-contact geometric-mean normalization makes the estimator exact-invariant to arbitrary
    positive, frequency-independent contact gains :math:`g_i` (:math:`g_i^2 P_i(f)`), while
    necessarily discarding genuine broadband biological amplitude differences alongside
    instrumental gain differences.

    Channel indices are 0-based rows of the input PSD. Every window field except
    ``accepted``, ``omega_cut``, ``norm_band_hz``, ``observable``, and ``method`` is
    ``None`` when no window passed peak, crossover, and arrangement checks.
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
    omega_cut_mode: str = "geometry_calibrated"
    observable: str = "relative_spectral_composition"
    method: str = "vflip_gi"

    def to_dict(self) -> dict[str, Any]:
        """Convert result container to dictionary for serialization."""
        return {name: getattr(self, name) for name in self.__dataclass_fields__}


def _resolve_norm_band(
    freqs: np.ndarray,
    norm_band_hz: Optional[Tuple[float, float]],
) -> Tuple[np.ndarray, Tuple[float, float]]:
    """Build boolean mask and canonical (lo, hi) tuple for geometric-mean normalization."""
    if norm_band_hz is None:
        lo, hi = DEFAULT_NORM_BAND_HZ
        mask = (freqs > lo) & (freqs < hi)
        if int(np.sum(mask)) < 2:
            raise ValueError(
                f"gain_invariant_psd: default norm_band_hz ({lo:g}, {hi:g}) Hz (strict interior) "
                f"contains only {int(np.sum(mask))} bins; pass an explicit norm_band_hz with >= 2 bins."
            )
        return mask, (lo, hi)

    if len(norm_band_hz) != 2:
        raise ValueError(f"norm_band_hz must be a 2-tuple (lo_hz, hi_hz), got {norm_band_hz!r}")
    lo, hi = float(norm_band_hz[0]), float(norm_band_hz[1])
    if not (np.isfinite(lo) and np.isfinite(hi)) or lo <= 0.0 or lo >= hi:
        raise ValueError(
            f"norm_band_hz must have finite 0 < lo < hi, got ({lo}, {hi})"
        )
    mask = (freqs >= lo) & (freqs <= hi)
    if int(np.sum(mask)) < 2:
        raise ValueError(
            f"gain_invariant_psd: norm_band_hz ({lo:g}, {hi:g}) Hz contains only "
            f"{int(np.sum(mask))} bins; at least 2 bins are required."
        )
    return mask, (lo, hi)


def _validate_psd_and_freqs(
    psd: Any,
    freqs_hz: Any,
    *,
    require_uniform: bool,
    caller: str,
) -> Tuple[np.ndarray, np.ndarray, int, int]:
    """Validate PSD and frequency grid; return (psd_arr, freqs_arr, startrow_1based, endrow_1based)."""
    psd_arr = np.asarray(psd, dtype=np.float64)
    freqs_arr = np.asarray(freqs_hz, dtype=np.float64)
    if psd_arr.ndim != 2:
        raise ValueError(f"{caller}: psd must be 2-D (n_channels, n_freqs), got shape {psd_arr.shape}")
    if freqs_arr.ndim != 1 or freqs_arr.size != psd_arr.shape[1] or freqs_arr.size < 2:
        raise ValueError(
            f"{caller}: freqs must be 1-D with {psd_arr.shape[1]} entries, got shape {freqs_arr.shape}"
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

    present = np.flatnonzero(~np.isnan(psd_arr[:, 0]))
    if present.size == 0:
        raise ValueError(f"{caller}: psd has no row that is not NaN at the first frequency")
    startrow, endrow = int(present[0]) + 1, int(present[-1]) + 1
    if present.size != endrow - startrow + 1:
        raise ValueError(f"{caller}: psd has a NaN row between its first and last non-NaN rows")
    body = psd_arr[startrow - 1:endrow]
    if not np.all(np.isfinite(body)) or np.any(body < 0):
        raise ValueError(f"{caller}: psd rows must be finite and non-negative")
    return psd_arr, freqs_arr, startrow, endrow


def gain_invariant_psd(
    psd: np.ndarray,
    freqs_hz: np.ndarray = Default(REQUIRED),
    *,
    norm_band_hz: Optional[Tuple[float, float]] = None,
    freqs: np.ndarray = Default(REQUIRED),
) -> np.ndarray:
    """Normalize each contact's PSD by its geometric mean over ``norm_band_hz``.

    Computes

    .. math::

        P_i^{\\mathrm{GI}}(f) = \\frac{P_i(f)}{\\exp\\left(\\langle \\log P_i(f') \\rangle_{f'}\\right)}

    in log-space so that arbitrary positive, frequency-independent contact gains :math:`g_i`
    (:math:`P_i(f) \\mapsto g_i^2 P_i(f)`) cancel to machine precision before exponentiation.

    Args:
        psd: 2-D power spectral density array of shape ``(n_channels, n_freqs)``.
            Leading/trailing all-NaN rows are preserved as NaN; active rows must be
            finite, non-negative, and strictly positive across ``norm_band_hz``.
        freqs_hz: 1-D strictly increasing frequency grid in Hz.
            (``freqs`` is a deprecated keyword-only alias.)
        norm_band_hz: Optional ``(lo_hz, hi_hz)`` normalization band in Hz (inclusive when
            explicitly provided, ``0 < lo < hi``). Defaults to ``(4.0, 150.0)`` Hz
            evaluated on the strict interior ``(4.0 < f < 150.0)`` to match vFLIP2's
            analysis bands while excluding DC.

    Returns:
        2-D ``float64`` array of shape ``(n_channels, n_freqs)`` containing
        :math:`P_i^{\\mathrm{GI}}(f)` (with leading/trailing NaN rows preserved).

    Raises:
        ValueError: If array shapes, frequencies, or ``norm_band_hz`` are invalid, if any
            interior row is NaN, or if any active row has zero power inside ``norm_band_hz``
            (never silently floored, because an additive floor breaks multiplicative gain invariance).
    """
    freqs_hz = resolve_unit_alias(
        freqs_hz, freqs, canonical_name="freqs_hz", alias_name="freqs", func_name="gain_invariant_psd"
    )
    psd_arr, freqs_arr, startrow, endrow = _validate_psd_and_freqs(
        psd, freqs_hz, require_uniform=False, caller="gain_invariant_psd"
    )
    norm_mask, _ = _resolve_norm_band(freqs_arr, norm_band_hz)

    body = psd_arr[startrow - 1:endrow]
    zero_in_band = np.any(body[:, norm_mask] <= 0.0, axis=1)
    if np.any(zero_in_band):
        bad_rows = [int(startrow - 1 + idx) for idx in np.flatnonzero(zero_in_band)]
        raise ValueError(
            f"gain_invariant_psd: zero power inside norm_band_hz on row(s) {bad_rows}; "
            "geometric-mean normalization requires strictly positive power in the normalization band."
        )

    log_norm = np.log(body[:, norm_mask])
    mean_log = np.mean(log_norm, axis=1, keepdims=True)
    out_body = np.zeros_like(body, dtype=np.float64)
    pos = body > 0.0
    out_body[pos] = np.exp(np.log(body[pos]) - np.broadcast_to(mean_log, body.shape)[pos])

    out = np.full_like(psd_arr, np.nan, dtype=np.float64)
    out[startrow - 1:endrow] = out_body
    return out


def vflip_gi(
    psd: np.ndarray,
    freqs_hz: np.ndarray = Default(REQUIRED),
    *,
    contact_spacing_um: float = Default(REQUIRED),
    orientation: str = "both",
    layer4_thickness_mm: Optional[float] = None,
    omega_cut: Optional[float] = None,
    norm_band_hz: Optional[Tuple[float, float]] = None,
    freqs: np.ndarray = Default(REQUIRED),
    contact_spacing: float = Default(REQUIRED),
) -> VFlipGIResult:
    """Gain-invariant vFLIP (vFLIP-GI) on a precomputed PSD matrix.

    Applies within-contact geometric-mean normalization (:func:`gain_invariant_psd`)
    to strip arbitrary positive scalar contact gains :math:`g_i^2`, then runs vFLIP2's
    frequency-wise across-contact normalization, adaptive band selection, quadratic
    regression goodness, and :math:`\\omega` window search.

    vFLIP-GI measures **relative spectral composition across cortical depth**, whereas
    conventional :func:`vflip2` measures **relative spectral power across cortical depth**.
    Keep conventional :func:`vflip2` as the reference when broadband biological amplitude
    differences across depth are part of the scientific estimand. Because log-spectral
    centering imposes a closure constraint (:math:`\\sum_f q_i(f) = 0`), a single-band
    biological gradient (e.g. superficial gamma enhancement alone) also induces relative
    contrast in the opposing band; vFLIP-GI therefore tests for a spectral-composition
    crossover rather than independent opposing absolute-power gradients.

    Args:
        psd: ``(n_channels, n_freqs)`` power spectral density ordered along the shaft.
            Leading/trailing all-NaN rows are excluded; active rows must be finite,
            non-negative, and strictly positive across ``norm_band_hz``.
        freqs_hz: ``(n_freqs,)`` uniformly spaced increasing frequencies in Hz.
            (``freqs`` is a deprecated keyword-only alias.)
        contact_spacing_um: Inter-contact spacing in micrometers (``0 < spacing <= 200``).
            (``contact_spacing`` is a deprecated keyword-only alias.)
        orientation: ``"both"`` (default), ``"upright"``, or ``"inverted"``.
        layer4_thickness_mm: Minimum window span in mm (default ``LAYER4_THICKNESS_MM``).
        omega_cut: Optional finite acceptance threshold on ``omega``. When ``None`` (default),
            uses :func:`vflip_gi_omega_cut` for the probe's ``contact_spacing_um`` and
            active contact count (controlling held-out synthetic null FPR <= 0.045 across
            geometries).
        norm_band_hz: Optional ``(lo_hz, hi_hz)`` normalization band passed to
            :func:`gain_invariant_psd`.

    Returns:
        :class:`VFlipGIResult`.
    """
    freqs_hz = resolve_unit_alias(
        freqs_hz, freqs, canonical_name="freqs_hz", alias_name="freqs", func_name="vflip_gi"
    )
    contact_spacing_um = resolve_unit_alias(
        contact_spacing_um, contact_spacing,
        canonical_name="contact_spacing_um", alias_name="contact_spacing", func_name="vflip_gi",
    )
    psd_arr, freqs_arr, startrow, endrow = _validate_psd_and_freqs(
        psd, freqs_hz, require_uniform=True, caller="vflip_gi"
    )
    if isinstance(contact_spacing_um, bool) or not (
        np.isfinite(contact_spacing_um) and contact_spacing_um > 0
    ):
        raise ValueError(f"contact_spacing_um must be finite and positive, got {contact_spacing_um}")
    if contact_spacing_um > 200:
        raise ValueError(f"vflip_gi: contact_spacing_um must be at most 200 um, got {contact_spacing_um}")
    layer4 = LAYER4_THICKNESS_MM if layer4_thickness_mm is None else float(layer4_thickness_mm)
    if not (np.isfinite(layer4) and layer4 > 0):
        raise ValueError(f"layer4_thickness_mm must be finite and positive, got {layer4}")
    if omega_cut is None:
        eff_omega_cut = vflip_gi_omega_cut(
            float(contact_spacing_um),
            endrow - startrow + 1,
            layer4_thickness_mm=layer4,
        )
        omega_cut_mode = "geometry_calibrated"
    else:
        if isinstance(omega_cut, bool) or not np.isfinite(omega_cut):
            raise ValueError(f"omega_cut must be finite or None, got {omega_cut}")
        eff_omega_cut = float(omega_cut)
        omega_cut_mode = "fixed"
    if orientation not in _ORIENTATIONS:
        raise ValueError(f"orientation must be one of {sorted(_ORIENTATIONS)}, got {orientation!r}")

    _, norm_band_used = _resolve_norm_band(freqs_arr, norm_band_hz)
    psd_gi = gain_invariant_psd(psd_arr, freqs_hz=freqs_arr, norm_band_hz=norm_band_hz)

    binsize = float(freqs_arr[1] - freqs_arr[0])
    intdist = float(contact_spacing_um) / 1000.0
    step = _matlab_round(0.1 / intdist)
    minrange = int(math.ceil(layer4 / intdist))
    want = _ORIENTATIONS[orientation]

    best_omega, best = -np.inf, None
    low_mask = (freqs_arr > _LOW_BAND_HZ[0]) & (freqs_arr < _LOW_BAND_HZ[1])
    high_mask = (freqs_arr > _HIGH_BAND_HZ[0]) & (freqs_arr < _HIGH_BAND_HZ[1])
    proximals = range(startrow, endrow - minrange + 2, step) if step > 0 else range(0)

    for proximal in proximals:
        running_max = np.maximum.accumulate(psd_gi[proximal - 1:endrow], axis=0)
        for distal in range(proximal + minrange, endrow + 1, step):
            window = psd_gi[proximal - 1:distal]
            w_max = running_max[distal - proximal]
            half = (distal - proximal) // 2
            if half == 0:
                s1 = s2 = np.full(freqs_arr.size, np.nan)
            else:
                with np.errstate(divide="ignore", invalid="ignore"):
                    s1 = _movmean5(window[:half].mean(axis=0) / w_max)
                    s2 = _movmean5(window[-half:].mean(axis=0) / w_max)
            deep_idx, sup_idx, orient = _freqbands_idx(freqs_arr, s1, s2, low_mask, high_mask)
            if deep_idx.size == 0 or sup_idx.size == 0:
                continue
            with np.errstate(divide="ignore", invalid="ignore"):
                lowband = (window[:, deep_idx] / w_max[deep_idx]).mean(axis=1)
                highband = (window[:, sup_idx] / w_max[sup_idx]).mean(axis=1)
            geom = _window_peaks_and_cross(
                lowband, highband, proximal, distal, startrow, endrow, half, minrange, orient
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
            omega_cut=float(eff_omega_cut),
            norm_band_hz=norm_band_used,
            omega_cut_mode=omega_cut_mode,
        )

    goodness, lo0, lo1, hi0, hi1, proximal, distal, low_peak, high_peak, cross, omega, orient = best
    return VFlipGIResult(
        accepted=bool(omega > eff_omega_cut),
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
        omega_cut=float(eff_omega_cut),
        norm_band_hz=norm_band_used,
        omega_cut_mode=omega_cut_mode,
    )


def vflip_gi_from_lfp(
    lfp,
    fs: float,
    *,
    contact_spacing_um: float = Default(REQUIRED),
    orientation: str = "both",
    layer4_thickness_mm: Optional[float] = None,
    omega_cut: Optional[float] = None,
    norm_band_hz: Optional[Tuple[float, float]] = None,
    contact_spacing: float = Default(REQUIRED),
) -> VFlipGIResult:
    """Gain-invariant vFLIP (vFLIP-GI) from LFP time series.

    Computes the Hanning-window PSD matching :func:`vflip2_from_lfp`, then calls
    :func:`vflip_gi`. Exact-invariant to per-contact multiplicative scalar gains
    :math:`g_i > 0` applied to ``lfp`` rows.

    Args:
        lfp: ``(n_channels, n_samples)`` continuous voltage, ``(n_channels, n_samples, n_trials)``,
            or a list of ``(n_channels, n_samples_k)`` trials.
        fs: Sampling rate in Hz (finite, at least 300 Hz; integer for continuous input).
        contact_spacing_um, orientation, layer4_thickness_mm, omega_cut, norm_band_hz:
            Passed to :func:`vflip_gi`.

    Returns:
        :class:`VFlipGIResult`.
    """
    contact_spacing_um = resolve_unit_alias(
        contact_spacing_um, contact_spacing,
        canonical_name="contact_spacing_um", alias_name="contact_spacing",
        func_name="vflip_gi_from_lfp",
    )
    if isinstance(fs, bool) or not isinstance(fs, (int, float, np.integer, np.floating)):
        raise ValueError(f"fs must be a real number, got {fs!r}")
    fs = require_positive_fs(fs, "vflip_gi_from_lfp")
    if fs / 2 < _HIGH_BAND_HZ[1]:
        raise ValueError(
            f"vflip_gi_from_lfp: fs must be at least 300 Hz, so that the Nyquist frequency fs / 2 "
            f"reaches the 150 Hz band edge; got fs={fs:g}"
        )
    if isinstance(lfp, (list, tuple)):
        trials = [np.asarray(t, dtype=float) for t in lfp]
        if not trials or any(t.ndim != 2 for t in trials):
            raise ValueError("a list lfp must hold one or more (n_channels, n_samples) trials")
        if len({t.shape[0] for t in trials}) != 1 or min(t.shape[1] for t in trials) < 1:
            raise ValueError("every trial must have the same channel count and a sample")
    else:
        lfp = np.asarray(lfp, dtype=float)
        if lfp.ndim == 3:
            if min(lfp.shape) < 1:
                raise ValueError(f"lfp has an empty axis, shape {lfp.shape}")
            trials = lfp
        elif lfp.ndim == 2:
            if not fs.is_integer():
                raise ValueError(
                    f"continuous lfp needs an integer fs, got {fs}: vflip_gi_from_lfp cuts it "
                    "into trials of fs samples"
                )
            per_trial = int(fs)
            n_trials = lfp.shape[1] // per_trial
            if lfp.shape[0] < 1 or n_trials < 1:
                raise ValueError(
                    f"continuous lfp needs at least one {per_trial}-sample trial, got shape "
                    f"{lfp.shape}"
                )
            trials = lfp[:, :n_trials * per_trial].reshape(lfp.shape[0], n_trials, per_trial)
            trials = trials.transpose(0, 2, 1)
        else:
            raise ValueError(
                "lfp must be (n_channels, n_samples) or (n_channels, n_samples, n_trials), "
                f"got shape {lfp.shape}"
            )
    psd = _psd_hanning(trials, fs)
    freqs = np.arange(1, psd.shape[1] + 1, dtype=float)
    return vflip_gi(
        psd,
        freqs,
        contact_spacing_um=contact_spacing_um,
        orientation=orientation,
        layer4_thickness_mm=layer4_thickness_mm,
        omega_cut=omega_cut,
        norm_band_hz=norm_band_hz,
    )
