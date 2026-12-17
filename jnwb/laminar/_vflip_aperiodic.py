"""Aperiodic-aware gain-invariant spectrolaminar estimator (`vflip_aperiodic_gi`).

Unlike :func:`vflip_gi` (which applies centered log-ratio normalization and therefore
conflates a pure :math:`1/f` aperiodic slope gradient or single-band ramp with an
opposing spectrolaminar motif), ``vflip_aperiodic_gi`` removes a per-contact robust
(octave-weighted smooth asymmetric quantile-L1 + Tukey biweight) log-log aperiodic
baseline before testing for opposing low- and high-band periodic excesses via Berger's
Intersection-Union Test (IUT).

Invariance group:
    Exact-invariant to arbitrary positive contact-wise scalar gains :math:`g_i^2` AND
    arbitrary contact-wise power-law :math:`1/f^{\\delta_i}` tilts:
    :math:`P_i(f) \\mapsto g_i^2 f^{-\\delta_i} P_i(f)`.

References:
    Berger, R. L. (1982). Multiparameter hypothesis testing and acceptance sampling.
    Technometrics 24(4), 295-300 -- Intersection-Union Test (IUT) bounding composite-null
    Type I error at ``alpha`` via ``max(p_low, p_high)`` (assuming contacts are
    conditionally exchangeable given the aperiodic baseline).
    Koenker, R., & Bassett, G. (1978). Regression quantiles. Econometrica 46(1), 33-50
    -- asymmetric quantile-L1 warm start for per-contact aperiodic baseline subtraction.
    Beaton, A. E., & Tukey, J. W. (1974). The fitting of power series, meaning
    polynomials, illustrated on band-spectroscopic data. Technometrics 16(2), 147-185
    -- asymmetric Tukey biweight refit.
    Donoghue, T., et al. (2020). Parameterizing neural power spectra into periodic and
    aperiodic components. Nature Neuroscience. doi:10.1038/s41593-020-00744-x.
    Mendoza-Halliday, D., et al. (2024). A ubiquitous spectrolaminar motif of local field
    potential power across the primate cortex. Nature Neuroscience.
    doi:10.1038/s41593-023-01554-7.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

import numpy as np
from scipy import signal, stats

from .._dictlike import DictAccessMixin
from .._rng import RNGLike, surrogate_rng
from .._units import require_positive_fs
from ..spectral._reference import _require_channel_permutation
from ._vflip import _crossover_contact, _crossover_depth_z, _unit_range

_APERIODIC_ORIENTATIONS = ("auto", "superficial_to_deep", "deep_to_superficial")
_NULL_METHODS = ("permutation", "phase_randomization")


@dataclass(frozen=True)
class VFlipAperiodicResult(DictAccessMixin):
    """Result of :func:`vflip_aperiodic_gi` / :func:`vflip_aperiodic_gi_from_lfp`.

    Separates statistical motif detection (Berger IUT ``p_value`` on opposing
    periodic excesses above the per-contact robust aperiodic fit) from sub-contact
    crossover localization (``crossover_contact``) and reports the depth trend of
    the aperiodic exponent itself (``aperiodic_slope_rho``, ``aperiodic_slope_p``).
    ``crossover_contact``, ``low_peak_contact``, ``high_peak_contact``, ``low_profile``,
    ``high_profile``, and ``contrast_profile`` all share ``index_space``
    (``"shaft_rank"`` when ``probe_geometry`` is provided, else ``"channel"``);
    ``aperiodic_exponents``, ``aperiodic_offsets``, and ``bad_channel_mask`` remain
    in input channel order.
    """

    accepted: bool
    p_value: float
    p_low: float
    p_high: float
    low_depth_stat: float
    high_depth_stat: float
    orientation: Optional[str]
    crossover_contact: Optional[float]
    crossover_depth_um: Optional[float]
    low_peak_contact: Optional[int]
    high_peak_contact: Optional[int]
    low_profile: np.ndarray
    high_profile: np.ndarray
    contrast_profile: np.ndarray
    aperiodic_exponents: np.ndarray
    aperiodic_offsets: np.ndarray
    aperiodic_slope_rho: float
    aperiodic_slope_p: float
    low_band_hz: Tuple[float, float]
    high_band_hz: Tuple[float, float]
    fit_band_hz: Tuple[float, float]
    alpha: float
    n_permutations: int
    n_channels: int
    n_bad_channels: int
    bad_channel_mask: Optional[np.ndarray]
    rejection_reason: Optional[str]
    surrogate_seed_entropy: Optional[int] = None
    index_space: str = "channel"
    null_method: str = "permutation"
    invariance_group: str = "gain_and_powerlaw_tilt"
    observable: str = "aperiodic_excess_log_psd"
    method: str = "vflip_aperiodic_gi"

    def to_dict(self) -> Dict[str, Any]:
        """Convert result container to dictionary for serialization."""
        return {name: getattr(self, name) for name in self.__dataclass_fields__}


def _validate_band_pair(band: Any, name: str, caller: str) -> Tuple[float, float]:
    if isinstance(band, (str, bytes)) or not isinstance(band, (tuple, list, np.ndarray)) or len(band) != 2:
        raise ValueError(f"{caller}: {name} must be a 2-tuple (lo_hz, hi_hz), got {band!r}")
    lo, hi = float(band[0]), float(band[1])
    if not (np.isfinite(lo) and np.isfinite(hi)) or lo <= 0.0 or lo >= hi:
        raise ValueError(f"{caller}: {name} must satisfy 0 < lo < hi, got ({lo}, {hi})")
    return lo, hi


def _robust_log_line(
    neg_log_f: np.ndarray,
    log_p: np.ndarray,
    freq_weights: np.ndarray,
    quantile_tau: float,
    tukey_pos_c: float,
    max_iter: int,
    tol: float,
) -> Tuple[float, float]:
    """Scale-equivariant octave-weighted quantile-L1 + Tukey biweight fit of ``log_p = a + beta * (-log_f)``."""
    w_sum = float(np.sum(freq_weights))
    x_bar = float(np.sum(freq_weights * neg_log_f) / w_sum)
    x_c = neg_log_f - x_bar
    X_c = np.column_stack((np.ones_like(x_c), x_c))
    Xw0 = X_c * freq_weights[:, None]
    theta_ols = np.linalg.solve(Xw0.T @ X_c, Xw0.T @ log_p)
    # Orthogonalize against (1, -log f) so gains/tilts cancel identically before IRLS
    y0 = log_p - X_c @ theta_ols
    dtheta = np.zeros(2, dtype=np.float64)

    # Stage 1: smooth continuous asymmetric quantile-L1 warm start
    for _ in range(max_iter):
        resid = y0 - X_c @ dtheta
        med_r = float(np.median(resid))
        scale = float(np.median(np.abs(resid - med_r))) * 1.4826
        if scale <= 1e-12:
            theta_c = theta_ols + dtheta
            return float(theta_c[0] - theta_c[1] * x_bar), float(theta_c[1])
        delta = 0.05 * scale
        tau_eff = 0.5 + (quantile_tau - 0.5) * np.clip(resid / delta, -1.0, 1.0)
        w = freq_weights * tau_eff / np.maximum(np.abs(resid), delta)
        Xw = X_c * w[:, None]
        A = Xw.T @ X_c
        det = float(A[0, 0] * A[1, 1] - A[0, 1] * A[1, 0])
        if not np.isfinite(det) or abs(det) <= 1e-18:
            break
        dtheta_new = np.linalg.solve(A, Xw.T @ y0)
        if float(np.max(np.abs(dtheta_new - dtheta))) <= tol:
            dtheta = dtheta_new
            break
        dtheta = dtheta_new

    # Stage 2: asymmetric Tukey biweight refit with smooth 50%-breakdown negative-tail M-scale.
    # Consistency factor 1.065 accounts for Tukey c_neg=4.685 weighting (scale_lo=1.007*sigma) and the
    # +0.62*sigma positive clean-residual shift of the asymmetric (c_pos=1.5, c_neg=4.685) fixed point.
    c_pos = tukey_pos_c
    c_neg = 4.685
    tukey_neg_k = 1.065
    for _ in range(max_iter):
        resid = y0 - X_c @ dtheta
        med_s = float(np.median(resid))
        s_mad = float(np.median(np.abs(resid - med_s))) * 1.4826
        if s_mad <= 1e-12:
            break
        neg = np.maximum(-resid, 0.0)
        u_neg = np.minimum(neg / (c_neg * s_mad), 1.0)
        w_neg = (1.0 - u_neg * u_neg) ** 2
        denom = float(np.sum(w_neg * neg))
        scale_lo = tukey_neg_k * float(np.sum(w_neg * neg * neg)) / denom if denom > 1e-12 else 0.0
        scale = scale_lo if scale_lo > 1e-12 else s_mad
        if scale <= 1e-12:
            break
        u = np.abs(resid) / scale
        c_vec = np.where(resid > 0.0, c_pos, c_neg)
        ratio = np.minimum(u / c_vec, 1.0)
        w = freq_weights * (1.0 - ratio * ratio) ** 2
        if int(np.sum(w > 0.0)) < 4:
            break
        Xw = X_c * w[:, None]
        A = Xw.T @ X_c
        det = float(A[0, 0] * A[1, 1] - A[0, 1] * A[1, 0])
        if not np.isfinite(det) or abs(det) <= 1e-18:
            break
        dtheta_new = np.linalg.solve(A, Xw.T @ y0)
        if float(np.max(np.abs(dtheta_new - dtheta))) <= tol:
            dtheta = dtheta_new
            break
        dtheta = dtheta_new

    theta_c = theta_ols + dtheta
    return float(theta_c[0] - theta_c[1] * x_bar), float(theta_c[1])


def aperiodic_excess_psd(
    psd: np.ndarray,
    freqs_hz: np.ndarray,
    *,
    fit_band_hz: Tuple[float, float] = (4.0, 150.0),
    bad_channel_mask: Optional[np.ndarray] = None,
    quantile_tau: float = 0.30,
    tukey_pos_c: float = 1.5,
    max_iter: int = 50,
    tol: float = 1e-10,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Subtract per-contact octave-weighted quantile-L1 + Tukey biweight log-log aperiodic baseline.

    Exact-invariant to arbitrary contact-wise scalar gains :math:`g_i^2` and
    power-law :math:`1/f^{\\delta_i}` tilts :math:`P_i(f) \\mapsto g_i^2 f^{-\\delta_i} P_i(f)`.

    References:
        Donoghue et al. (2020), *Nature Neuroscience*, doi:10.1038/s41593-020-00744-x.

    Args:
        psd: ``(n_channels, n_freqs)`` power spectral density.
        freqs_hz: ``(n_freqs,)`` strictly increasing frequencies in Hz.
        fit_band_hz: Closed ``(lo_hz, hi_hz)`` band for aperiodic fitting.
        bad_channel_mask: Optional ``(n_channels,)`` boolean mask of bad contacts.
        quantile_tau: Stage 1 asymmetric quantile-L1 weight in ``(0, 1)`` (default ``0.30``).
        tukey_pos_c: Stage 2 positive-residual Tukey biweight cutoff ``> 0`` (default ``1.5``).
        max_iter: Maximum IRLS iterations.
        tol: Parameter convergence tolerance.

    Returns:
        Tuple ``(excess_log_psd, exponents, offsets)`` where ``excess_log_psd`` has
        shape ``(n_channels, n_freqs)`` (``NaN`` on bad rows or ``freqs_hz <= 0``),
        ``exponents`` has shape ``(n_channels,)`` (positive :math:`\\beta_i`), and
        ``offsets`` has shape ``(n_channels,)`` in ``log10`` units.

    Raises:
        ValueError: On invalid shapes, non-increasing frequencies, fewer than 4 bins in
            ``fit_band_hz``, non-finite or non-positive good PSD values, invalid
            ``quantile_tau`` or ``tukey_pos_c``, or all channels bad.
    """
    if isinstance(quantile_tau, (bool, np.bool_)) or not (0.0 < float(quantile_tau) < 1.0):
        raise ValueError(f"aperiodic_excess_psd: quantile_tau must be in (0, 1), got {quantile_tau!r}")
    if isinstance(tukey_pos_c, (bool, np.bool_)) or not (
        np.isfinite(tukey_pos_c) and float(tukey_pos_c) > 0.0
    ):
        raise ValueError(f"aperiodic_excess_psd: tukey_pos_c must be finite and > 0, got {tukey_pos_c!r}")
    psd_arr = np.asarray(psd, dtype=np.float64)
    freqs_arr = np.asarray(freqs_hz, dtype=np.float64)
    if psd_arr.ndim != 2:
        raise ValueError(f"aperiodic_excess_psd: psd must be 2-D, got shape {psd_arr.shape}")
    n_ch, n_f = psd_arr.shape
    if freqs_arr.ndim != 1 or freqs_arr.shape[0] != n_f or n_f < 4:
        raise ValueError(
            f"aperiodic_excess_psd: freqs_hz must be 1-D with length {n_f} (>= 4), got {freqs_arr.shape}"
        )
    if not np.all(np.isfinite(freqs_arr)) or not np.all(np.diff(freqs_arr) > 0):
        raise ValueError("aperiodic_excess_psd: freqs_hz must be finite and strictly increasing")
    lo, hi = _validate_band_pair(fit_band_hz, "fit_band_hz", "aperiodic_excess_psd")
    fit_mask = (freqs_arr >= lo) & (freqs_arr <= hi)
    if int(np.sum(fit_mask)) < 4:
        raise ValueError(
            f"aperiodic_excess_psd: fit_band_hz ({lo:g}, {hi:g}) Hz has only "
            f"{int(np.sum(fit_mask))} bins; at least 4 are required."
        )
    if bad_channel_mask is None:
        bad = np.all(np.isnan(psd_arr), axis=1)
    else:
        bad = np.asarray(bad_channel_mask, dtype=bool)
        if bad.shape != (n_ch,):
            raise ValueError(
                f"aperiodic_excess_psd: bad_channel_mask must have shape ({n_ch},), got {bad.shape}"
            )
    good = ~bad
    if not np.any(good):
        raise ValueError("aperiodic_excess_psd: all channels are marked bad or all-NaN")
    if not np.all(np.isfinite(psd_arr[good])) or np.any(psd_arr[good][:, freqs_arr > 0] <= 0.0):
        raise ValueError(
            "aperiodic_excess_psd: good channels must have finite, strictly positive PSD for freqs_hz > 0"
        )

    pos_f = freqs_arr > 0.0
    neg_log_f_all = np.where(pos_f, -np.log(np.maximum(freqs_arr, 1e-30)), np.nan)
    neg_log_f_fit = neg_log_f_all[fit_mask]
    # Octave-uniform quadrature weights (d(log f) = df / f) so dense high-f grids do not dominate
    f_fit = freqs_arr[fit_mask]
    edges_mid = np.empty(f_fit.size + 1, dtype=np.float64)
    edges_mid[1:-1] = 0.5 * (f_fit[:-1] + f_fit[1:])
    edges_mid[0] = max(1e-12, f_fit[0] - 0.5 * (f_fit[1] - f_fit[0]))
    edges_mid[-1] = f_fit[-1] + 0.5 * (f_fit[-1] - f_fit[-2])
    freq_weights = np.diff(edges_mid) / f_fit
    freq_weights = freq_weights / np.mean(freq_weights)

    excess = np.full((n_ch, n_f), np.nan, dtype=np.float64)
    exponents = np.full(n_ch, np.nan, dtype=np.float64)
    offsets = np.full(n_ch, np.nan, dtype=np.float64)
    ln10 = np.log(10.0)

    for ch in np.flatnonzero(good):
        log_p_fit = np.log(psd_arr[ch, fit_mask])
        a_nat, beta = _robust_log_line(
            neg_log_f_fit,
            log_p_fit,
            freq_weights,
            float(quantile_tau),
            float(tukey_pos_c),
            int(max_iter),
            float(tol),
        )
        exponents[ch] = beta
        offsets[ch] = a_nat / ln10
        excess[ch, pos_f] = np.log(psd_arr[ch, pos_f]) - (a_nat + beta * neg_log_f_all[pos_f])

    return excess, exponents, offsets


def _aperiodic_null_stats(
    Ln: np.ndarray,
    Hn: np.ndarray,
    zn: np.ndarray,
    n_good: int,
    n_perm: int,
    null_method: str,
    gen: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray]:
    if null_method == "permutation":
        perms = np.argsort(gen.random((n_perm, n_good)), axis=1)
        zn_perm = zn[perms]
        return zn_perm @ Ln, zn_perm @ Hn
    fl = np.fft.rfft(Ln)
    fh = np.fft.rfft(Hn)
    n_pos = fl.size - 2 if n_good % 2 == 0 else fl.size - 1
    fl_surr = np.broadcast_to(fl, (n_perm, fl.size)).copy()
    fh_surr = np.broadcast_to(fh, (n_perm, fh.size)).copy()
    if n_pos > 0:
        ph_l = np.exp(1j * gen.uniform(0.0, 2.0 * np.pi, size=(n_perm, n_pos)))
        ph_h = np.exp(1j * gen.uniform(0.0, 2.0 * np.pi, size=(n_perm, n_pos)))
        fl_surr[:, 1 : 1 + n_pos] *= ph_l
        fh_surr[:, 1 : 1 + n_pos] *= ph_h
    sl = np.fft.irfft(fl_surr, n=n_good, axis=1)
    sh = np.fft.irfft(fh_surr, n=n_good, axis=1)
    return sl @ zn, sh @ zn


def _evaluate_aperiodic_orientation(
    orientation: str,
    r_low: float,
    r_high: float,
    r_low_perm: np.ndarray,
    r_high_perm: np.ndarray,
    n_perm: int,
) -> tuple[Optional[str], float, float, float, Optional[str]]:
    eps_tie = 1e-12
    if orientation == "auto":
        p_low = float((1 + np.sum(np.abs(r_low_perm) >= abs(r_low) - eps_tie)) / (n_perm + 1))
        p_high = float((1 + np.sum(np.abs(r_high_perm) >= abs(r_high) - eps_tie)) / (n_perm + 1))
        if r_low > 0.0 and r_high < 0.0:
            return "superficial_to_deep", p_low, p_high, max(p_low, p_high), None
        if r_low < 0.0 and r_high > 0.0:
            return "deep_to_superficial", p_low, p_high, max(p_low, p_high), None
        return None, p_low, p_high, 1.0, "non_opposing_gradients"
    if orientation == "superficial_to_deep":
        p_low = float((1 + np.sum(r_low_perm >= r_low - eps_tie)) / (n_perm + 1))
        p_high = float((1 + np.sum(r_high_perm <= r_high + eps_tie)) / (n_perm + 1))
        if r_low > 0.0 and r_high < 0.0:
            return "superficial_to_deep", p_low, p_high, max(p_low, p_high), None
        return None, p_low, p_high, 1.0, "orientation_mismatch"
    p_low = float((1 + np.sum(r_low_perm <= r_low + eps_tie)) / (n_perm + 1))
    p_high = float((1 + np.sum(r_high_perm >= r_high - eps_tie)) / (n_perm + 1))
    if r_low < 0.0 and r_high > 0.0:
        return "deep_to_superficial", p_low, p_high, max(p_low, p_high), None
    return None, p_low, p_high, 1.0, "orientation_mismatch"


def vflip_aperiodic_gi(
    psd: np.ndarray,
    freqs_hz: np.ndarray,
    *,
    contact_spacing_um: Optional[float] = None,
    probe_geometry: Any = None,
    bad_channel_mask: Optional[np.ndarray] = None,
    low_band_hz: Tuple[float, float] = (8.0, 30.0),
    high_band_hz: Tuple[float, float] = (50.0, 150.0),
    fit_band_hz: Tuple[float, float] = (4.0, 150.0),
    orientation: str = "auto",
    alpha: float = 0.05,
    n_permutations: int,
    null_method: str = "permutation",
    rng: RNGLike = 42,
) -> VFlipAperiodicResult:
    """Detect and localize spectrolaminar motifs using aperiodic-excess log-PSD and Berger IUT.

    The depth-permutation Berger IUT assumes contacts are conditionally exchangeable
    given the per-contact aperiodic baseline; unmodeled spatially smooth random band
    fluctuations without a true laminar motif can yield anti-conservative p-values.

    References:
        Donoghue et al. (2020), *Nature Neuroscience*, doi:10.1038/s41593-020-00744-x.
        Mendoza-Halliday et al. (2024), *Nature Neuroscience*, doi:10.1038/s41593-023-01554-7.

    Args:
        psd: ``(n_channels, n_freqs)`` power spectral density along the shaft.
        freqs_hz: ``(n_freqs,)`` strictly increasing frequencies in Hz.
        contact_spacing_um: Optional positive inter-contact spacing in micrometers.
        probe_geometry: Optional ``ProbeGeometry`` providing ``linear_order`` and ``nominal_pitch``.
        bad_channel_mask: Optional ``(n_channels,)`` boolean mask of bad contacts.
        low_band_hz: Low-frequency periodic band in Hz (default ``(8.0, 30.0)``).
        high_band_hz: High-frequency periodic band in Hz (default ``(50.0, 150.0)``).
        fit_band_hz: Frequency band for robust aperiodic fitting (default ``(4.0, 150.0)``).
        orientation: ``"auto"`` (default), ``"superficial_to_deep"``, or ``"deep_to_superficial"``.
        alpha: Family-wise significance level for Berger's IUT (default ``0.05``).
        n_permutations: Number of surrogates/permutations for marginal p-values.
        null_method: ``"permutation"`` (default, i.i.d. depth permutation) or
            ``"phase_randomization"`` (Fourier phase randomization preserving per-band
            spatial autocorrelation).
        rng: Explicit seed or ``numpy.random.Generator`` (default ``42``).

    Returns:
        :class:`VFlipAperiodicResult`.

    Raises:
        ValueError: On invalid inputs, bands, orientation, ``alpha``, or ``n_permutations``.
        TypeError: If ``rng`` is invalid.
    """
    if orientation not in _APERIODIC_ORIENTATIONS:
        raise ValueError(
            f"vflip_aperiodic_gi: orientation must be one of {_APERIODIC_ORIENTATIONS}, got {orientation!r}"
        )
    if null_method not in _NULL_METHODS:
        raise ValueError(
            f"vflip_aperiodic_gi: null_method must be one of {_NULL_METHODS}, got {null_method!r}"
        )
    if isinstance(alpha, (bool, np.bool_)) or not (0.0 < float(alpha) < 1.0):
        raise ValueError(f"vflip_aperiodic_gi: alpha must be in (0, 1), got {alpha!r}")
    if isinstance(n_permutations, (bool, np.bool_)) or int(n_permutations) < 19:
        raise ValueError(
            f"vflip_aperiodic_gi: n_permutations must be >= 19, got {n_permutations!r}"
        )
    if contact_spacing_um is not None:
        if isinstance(contact_spacing_um, (bool, np.bool_)) or not (
            np.isfinite(contact_spacing_um) and float(contact_spacing_um) > 0.0
        ):
            raise ValueError(
                f"vflip_aperiodic_gi: contact_spacing_um must be finite and positive, got {contact_spacing_um!r}"
            )
    lo_b = _validate_band_pair(low_band_hz, "low_band_hz", "vflip_aperiodic_gi")
    hi_b = _validate_band_pair(high_band_hz, "high_band_hz", "vflip_aperiodic_gi")
    fit_b = _validate_band_pair(fit_band_hz, "fit_band_hz", "vflip_aperiodic_gi")

    excess, exponents, offsets = aperiodic_excess_psd(
        psd, freqs_hz, fit_band_hz=fit_b, bad_channel_mask=bad_channel_mask
    )
    freqs_arr = np.asarray(freqs_hz, dtype=np.float64)
    n_ch = excess.shape[0]
    if freqs_arr.size > 0 and max(lo_b[1], hi_b[1], fit_b[1]) > float(freqs_arr[-1]) + 1e-9:
        raise ValueError(
            f"vflip_aperiodic_gi: band upper edge ({max(lo_b[1], hi_b[1], fit_b[1]):g} Hz) "
            f"exceeds maximum frequency in freqs_hz ({float(freqs_arr[-1]):g} Hz)."
        )
    bad = np.all(np.isnan(excess), axis=1) if bad_channel_mask is None else np.asarray(bad_channel_mask, dtype=bool)

    low_mask = (freqs_arr >= lo_b[0]) & (freqs_arr <= lo_b[1])
    high_mask = (freqs_arr >= hi_b[0]) & (freqs_arr <= hi_b[1])
    if int(np.sum(low_mask)) < 1 or int(np.sum(high_mask)) < 1:
        raise ValueError(
            "vflip_aperiodic_gi: low_band_hz and high_band_hz must each contain >= 1 bin in freqs_hz."
        )

    order = (
        _require_channel_permutation(probe_geometry.linear_order, n_ch, "vflip_aperiodic_gi")
        if probe_geometry is not None
        else np.arange(n_ch, dtype=int)
    )
    eff_spacing = (
        float(contact_spacing_um)
        if contact_spacing_um is not None
        else (float(probe_geometry.nominal_pitch) if probe_geometry is not None else None)
    )

    low_prof = np.full(n_ch, np.nan, dtype=np.float64)
    high_prof = np.full(n_ch, np.nan, dtype=np.float64)
    good_pairs = [(rank, int(c)) for rank, c in enumerate(order) if not bad[int(c)]]
    good_ranks = np.asarray([rank for rank, _ in good_pairs], dtype=np.float64)
    good_idx = np.asarray([c for _, c in good_pairs], dtype=int)
    for c in good_idx:
        low_prof[c] = float(np.mean(excess[c, low_mask]))
        high_prof[c] = float(np.mean(excess[c, high_mask]))

    idx_space = "shaft_rank" if probe_geometry is not None else "channel"
    n_good = int(good_idx.size)
    n_bad = int(np.sum(bad))
    if n_good < 6:
        return VFlipAperiodicResult(
            accepted=False,
            p_value=1.0,
            p_low=1.0,
            p_high=1.0,
            low_depth_stat=0.0,
            high_depth_stat=0.0,
            orientation=None,
            crossover_contact=None,
            crossover_depth_um=None,
            low_peak_contact=None,
            high_peak_contact=None,
            low_profile=low_prof[order],
            high_profile=high_prof[order],
            contrast_profile=np.full(n_ch, np.nan, dtype=np.float64),
            aperiodic_exponents=exponents,
            aperiodic_offsets=offsets,
            aperiodic_slope_rho=float("nan"),
            aperiodic_slope_p=float("nan"),
            low_band_hz=lo_b,
            high_band_hz=hi_b,
            fit_band_hz=fit_b,
            alpha=float(alpha),
            n_permutations=int(n_permutations),
            n_channels=n_ch,
            n_bad_channels=n_bad,
            bad_channel_mask=bad.copy() if bad_channel_mask is not None else None,
            rejection_reason="insufficient_channels",
            surrogate_seed_entropy=None,
            index_space=idx_space,
            null_method=null_method,
        )

    L = low_prof[good_idx]
    H = high_prof[good_idx]
    z = good_ranks
    zc = z - np.mean(z)
    zn = zc / np.linalg.norm(zc)

    Lc = L - np.mean(L)
    Hc = H - np.mean(H)
    l_norm = float(np.linalg.norm(Lc))
    h_norm = float(np.linalg.norm(Hc))
    Ln = Lc / l_norm if l_norm > 0.0 else np.zeros_like(Lc)
    Hn = Hc / h_norm if h_norm > 0.0 else np.zeros_like(Hc)

    r_low = float(Ln @ zn)
    r_high = float(Hn @ zn)

    n_perm = int(n_permutations)
    gen, seed_entropy = surrogate_rng(rng, "vflip_aperiodic_gi")
    r_low_perm, r_high_perm = _aperiodic_null_stats(
        Ln, Hn, zn, n_good, n_perm, null_method, gen
    )
    resolved_orient, p_low, p_high, p_val, rej = _evaluate_aperiodic_orientation(
        orientation, r_low, r_high, r_low_perm, r_high_perm, n_perm
    )

    accepted = bool(resolved_orient is not None and p_val <= float(alpha))
    if not accepted and rej is None:
        rej = "insufficient_evidence"

    # Decoupled localization via [0, 1] range normalization & steepest zero-crossing
    L_u = _unit_range(L)
    H_u = _unit_range(H)
    if resolved_orient == "deep_to_superficial":
        contrast_good = L_u - H_u
    else:
        contrast_good = H_u - L_u
    contrast_ordered = np.full(n_ch, np.nan, dtype=np.float64)
    contrast_ordered[good_ranks.astype(int)] = contrast_good

    low_pk_good = int(np.argmax(L))
    high_pk_good = int(np.argmax(H))
    low_pk_rank = int(good_ranks[low_pk_good])
    high_pk_rank = int(good_ranks[high_pk_good])

    cross_abs: Optional[float] = None
    cross_depth: Optional[float] = None
    if accepted:
        c_sup = min(low_pk_rank, high_pk_rank)
        c_deep = max(low_pk_rank, high_pk_rank)
        cross_rank = _crossover_contact(contrast_ordered, c_sup, c_deep)
        peaks_inverted = (
            (resolved_orient == "superficial_to_deep" and high_pk_rank >= low_pk_rank)
            or (resolved_orient == "deep_to_superficial" and low_pk_rank >= high_pk_rank)
        )
        if cross_rank is None and peaks_inverted:
            cross_rank = _crossover_contact(contrast_ordered, 0, n_ch - 1)
        if cross_rank is not None:
            cross_abs = float(cross_rank)
            cross_depth, _ = _crossover_depth_z(
                cross_abs,
                eff_spacing,
                probe_geometry,
                order if probe_geometry is not None else None,
                n_ch,
            )

    exp_good = exponents[good_idx]
    if float(np.ptp(exp_good)) <= 1e-12:
        ap_rho, ap_p = 0.0, 1.0
    else:
        sp = stats.spearmanr(z, exp_good)
        ap_rho = float(sp.statistic)
        ap_p = float(sp.pvalue)

    return VFlipAperiodicResult(
        accepted=accepted,
        p_value=float(p_val),
        p_low=float(p_low),
        p_high=float(p_high),
        low_depth_stat=float(r_low),
        high_depth_stat=float(r_high),
        orientation=resolved_orient if accepted else None,
        crossover_contact=cross_abs,
        crossover_depth_um=cross_depth,
        low_peak_contact=low_pk_rank,
        high_peak_contact=high_pk_rank,
        low_profile=low_prof[order],
        high_profile=high_prof[order],
        contrast_profile=contrast_ordered,
        aperiodic_exponents=exponents,
        aperiodic_offsets=offsets,
        aperiodic_slope_rho=ap_rho,
        aperiodic_slope_p=ap_p,
        low_band_hz=lo_b,
        high_band_hz=hi_b,
        fit_band_hz=fit_b,
        alpha=float(alpha),
        n_permutations=n_perm,
        n_channels=n_ch,
        n_bad_channels=n_bad,
        bad_channel_mask=bad.copy() if bad_channel_mask is not None else None,
        rejection_reason=rej,
        surrogate_seed_entropy=seed_entropy,
        index_space=idx_space,
        null_method=null_method,
    )


def vflip_aperiodic_gi_from_lfp(
    lfp: np.ndarray,
    fs: float,
    *,
    contact_spacing_um: Optional[float] = None,
    probe_geometry: Any = None,
    bad_channel_mask: Optional[np.ndarray] = None,
    low_band_hz: Tuple[float, float] = (8.0, 30.0),
    high_band_hz: Tuple[float, float] = (50.0, 150.0),
    fit_band_hz: Tuple[float, float] = (4.0, 150.0),
    orientation: str = "auto",
    alpha: float = 0.05,
    n_permutations: int,
    null_method: str = "permutation",
    nperseg: Optional[int] = None,
    rng: RNGLike = 42,
) -> VFlipAperiodicResult:
    """Compute Welch PSD on good contacts and run :func:`vflip_aperiodic_gi`.

    References:
        Donoghue et al. (2020), *Nature Neuroscience*, doi:10.1038/s41593-020-00744-x.
        Mendoza-Halliday et al. (2024), *Nature Neuroscience*, doi:10.1038/s41593-023-01554-7.

    Args:
        lfp: ``(n_channels, n_samples)`` or ``(n_channels, n_samples, n_trials)`` LFP.
        fs: Sampling rate in Hz (strictly positive finite).
        contact_spacing_um: Optional positive inter-contact spacing in micrometers.
        probe_geometry: Optional ``ProbeGeometry``.
        bad_channel_mask: Optional ``(n_channels,)`` boolean mask of bad contacts.
        low_band_hz: Low-frequency periodic band in Hz.
        high_band_hz: High-frequency periodic band in Hz.
        fit_band_hz: Aperiodic fitting band in Hz.
        orientation: ``"auto"``, ``"superficial_to_deep"``, or ``"deep_to_superficial"``.
        alpha: Significance level for Berger's IUT.
        n_permutations: Number of surrogates/permutations.
        null_method: ``"permutation"`` (default) or ``"phase_randomization"``.
        nperseg: Optional Welch segment length in samples.
        rng: Explicit seed or ``numpy.random.Generator``.

    Returns:
        :class:`VFlipAperiodicResult`.

    Raises:
        ValueError: On invalid LFP shape, non-finite good samples, or invalid parameters.
        TypeError: If ``rng`` is invalid.
    """
    fs_val = require_positive_fs(fs, "vflip_aperiodic_gi_from_lfp")
    lo_b = _validate_band_pair(low_band_hz, "low_band_hz", "vflip_aperiodic_gi_from_lfp")
    hi_b = _validate_band_pair(high_band_hz, "high_band_hz", "vflip_aperiodic_gi_from_lfp")
    fit_b = _validate_band_pair(fit_band_hz, "fit_band_hz", "vflip_aperiodic_gi_from_lfp")
    max_band_hz = max(lo_b[1], hi_b[1], fit_b[1])
    if max_band_hz > 0.5 * fs_val + 1e-9:
        raise ValueError(
            f"vflip_aperiodic_gi_from_lfp: band upper edge ({max_band_hz:g} Hz) "
            f"exceeds Nyquist ({0.5 * fs_val:g} Hz) for fs={fs_val:g} Hz."
        )
    arr = np.asarray(lfp, dtype=np.float64)
    if arr.ndim not in (2, 3):
        raise ValueError(
            f"vflip_aperiodic_gi_from_lfp: lfp must be 2-D or 3-D, got shape {arr.shape}"
        )
    n_ch = arr.shape[0]
    if bad_channel_mask is None:
        bad = np.zeros(n_ch, dtype=bool)
    else:
        bad = np.asarray(bad_channel_mask, dtype=bool)
        if bad.shape != (n_ch,):
            raise ValueError(
                f"vflip_aperiodic_gi_from_lfp: bad_channel_mask must have shape ({n_ch},), got {bad.shape}"
            )
    good = ~bad
    if not np.any(good):
        raise ValueError("vflip_aperiodic_gi_from_lfp: all channels are marked bad")
    if not np.all(np.isfinite(arr[good])):
        raise ValueError("vflip_aperiodic_gi_from_lfp: good channels contain NaN or Inf")

    n_samp = arr.shape[1]
    nseg = int(min(n_samp, int(round(fs_val)) if nperseg is None else int(nperseg)))
    nseg = max(8, nseg)
    freqs_w, pxx_good = signal.welch(arr[good], fs=fs_val, nperseg=nseg, axis=1)
    if pxx_good.ndim == 3:
        pxx_good = np.mean(pxx_good, axis=2)

    psd = np.full((n_ch, freqs_w.size), np.nan, dtype=np.float64)
    psd[good] = pxx_good
    return vflip_aperiodic_gi(
        psd,
        freqs_w,
        contact_spacing_um=contact_spacing_um,
        probe_geometry=probe_geometry,
        bad_channel_mask=bad if bad_channel_mask is not None else None,
        low_band_hz=low_band_hz,
        high_band_hz=high_band_hz,
        fit_band_hz=fit_band_hz,
        orientation=orientation,
        alpha=alpha,
        n_permutations=n_permutations,
        null_method=null_method,
        rng=rng,
    )
