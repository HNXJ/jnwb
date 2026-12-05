"""Reusable, deterministic synthetic generators for test infrastructure and tutorials.

This module provides analytically known signals and geometries for testing and calibration
without empirical recording data. All generators accept an explicit RNG/seed and return
known mathematical ground-truth.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Tuple, Union

import numpy as np
import pandas as pd
from scipy import signal

from ..addressing import ProbeGeometry, probe_geometry
from .._rng import Default, RNGLike, resolve_rng, resolve_seed_alias
from .._units import require_positive_fs

#: Floor on the eigenvalues of a block correlation matrix that is not positive semi-definite,
#: before it is rebuilt and rescaled to a unit diagonal; a numerical guard, no external source.
_EIGENVALUE_FLOOR = 1e-10


@dataclass(frozen=True)
class SynthLaminarReceipt:
    """Ground-truth receipt for a synthesized laminar motif recording."""

    lfp: np.ndarray
    fs: float
    crossover_contact: float
    crossover_depth_um: float
    orientation: str
    probe_geometry: ProbeGeometry
    bad_channel_mask: np.ndarray
    pitch_um: float
    gamma_freq: float
    beta_freq: float


@dataclass(frozen=True)
class SynthVFlip2Receipt:
    """Ground-truth receipt for a probe from `synth_vflip2_crossover`.

    `low_weight` and `high_weight` are the per-contact band-power weights after clipping, so
    `high_weight` is 1 minus `low_weight` at every contact.
    """

    lfp: np.ndarray
    fs: float
    z0: int
    low_band_hz: Tuple[float, float]
    high_band_hz: Tuple[float, float]
    tau_s: float
    phi: float
    snr: float
    low_weight: np.ndarray
    high_weight: np.ndarray


def synth_white_noise(
    shape: Union[int, Sequence[int]],
    *,
    scale: float = 1.0,
    mean: float = 0.0,
    rng: Optional[Union[np.random.Generator, int]] = None,
) -> np.ndarray:
    """Generate uncorrelated Gaussian white noise with known scale and mean.

    Args:
        shape: Output array dimensions.
        scale: Standard deviation of the noise (must be non-negative).
        mean: Mean of the noise.
        rng: Optional NumPy Generator or integer seed.

    Returns:
        NumPy array of Gaussian white noise with the requested shape.

    Raises:
        ValueError: `scale` is negative or non-finite.
        TypeError: `rng` is not an int seed, `numpy.random.Generator`, or `None`.
    """
    scale = float(scale)
    if scale < 0 or not np.isfinite(scale):
        raise ValueError(f"scale must be non-negative and finite, got {scale}")
    gen = resolve_rng(rng, func_name="synth_white_noise")
    return gen.normal(loc=float(mean), scale=scale, size=shape)


def synth_ar_noise(
    n_samples: int,
    *,
    n_channels: int = 1,
    tau_s: Optional[float] = None,
    poles: Optional[Sequence[float]] = None,
    fs: float = 1000.0,
    sigma_innov: float = 1.0,
    rng: Optional[Union[np.random.Generator, int]] = None,
) -> np.ndarray:
    """Generate autoregressive AR(p) noise with controllable autocorrelation.

    Provides non-white noise preserving temporal persistence and 1/f spectral tilt
    without introducing cross-channel correlation.

    The filter starts from rest and discards the first ``max(200, 20 * p)`` samples as
    burn-in, which does not make the output stationary: when ``tau_s * fs`` is large compared
    with the burn-in, the first returned samples carry less than the stationary variance.

    Args:
        n_samples: Number of time samples to generate (must be strictly positive).
        n_channels: Number of independent channels (default 1).
        tau_s: Desired autocorrelation decay time constant in seconds for an AR(1) process:
            ``phi = exp(-1.0 / (fs * tau_s))``. Mutually exclusive with `poles`.
        poles: Explicit AR polynomial coefficients [phi_1, phi_2, ..., phi_p].
            Mutually exclusive with `tau_s`.
        fs: Sampling rate in Hz (default 1000.0).
        sigma_innov: Standard deviation of the white innovation process (default 1.0).
        rng: Optional NumPy Generator or integer seed.

    Returns:
        1D array of shape `(n_samples,)` if `n_channels == 1`, or 2D array of shape
        `(n_channels, n_samples)` if `n_channels > 1`.

    Raises:
        ValueError: `n_samples`, `n_channels`, `fs`, or `sigma_innov` is non-positive or
            non-finite, both `tau_s` and `poles` are given, `poles` is empty or unstable,
            or `tau_s` is non-positive or non-finite.
        TypeError: `rng` is not an int seed, `numpy.random.Generator`, or `None`.
    """
    if n_samples <= 0:
        raise ValueError(f"n_samples must be strictly positive, got {n_samples}")
    if n_channels <= 0:
        raise ValueError(f"n_channels must be strictly positive, got {n_channels}")
    require_positive_fs(fs, "synth_ar_noise")
    if sigma_innov <= 0 or not np.isfinite(sigma_innov):
        raise ValueError(f"sigma_innov must be strictly positive, got {sigma_innov}")

    if tau_s is not None and poles is not None:
        raise ValueError("Cannot specify both tau_s and poles; choose one.")

    if poles is not None:
        ar_coeffs = np.asarray(poles, dtype=float).ravel()
        if len(ar_coeffs) == 0:
            raise ValueError("poles sequence cannot be empty")
        # Check stability: roots of 1 - sum(phi_k * z^-k) must lie inside unit circle
        poly = np.concatenate([[1.0], -ar_coeffs])
        roots = np.roots(poly)
        if np.any(np.abs(roots) >= 1.0):
            raise ValueError(f"AR process is non-stationary: root magnitudes {np.abs(roots)}")
    elif tau_s is not None:
        tau_s = float(tau_s)
        if tau_s <= 0 or not np.isfinite(tau_s):
            raise ValueError(f"tau_s must be strictly positive, got {tau_s}")
        phi = float(np.exp(-1.0 / (fs * tau_s)))
        ar_coeffs = np.array([phi])
    else:
        # Default: AR(1) with 50 ms time constant
        phi = float(np.exp(-1.0 / (fs * 0.05)))
        ar_coeffs = np.array([phi])

    gen = resolve_rng(rng, func_name="synth_ar_noise")
    burn_in = max(200, len(ar_coeffs) * 20)
    total_samples = n_samples + burn_in

    white = gen.normal(loc=0.0, scale=sigma_innov, size=(n_channels, total_samples))
    a_poly = np.concatenate([[1.0], -ar_coeffs])
    b_poly = np.array([1.0])

    # Filter across samples
    filtered = signal.lfilter(b_poly, a_poly, white, axis=-1)
    out = filtered[:, burn_in:]

    if n_channels == 1:
        return out[0]
    return out


def synth_periodic_response(
    n_trials: int,
    n_samples: int,
    fs: float,
    *,
    freq_hz: float = 20.0,
    n_channels: int = 1,
    amplitude: float = 1.0,
    noise_std: float = 0.5,
    phase_jitter_rad: float = 0.0,
    rng: Optional[Union[np.random.Generator, int]] = None,
) -> np.ndarray:
    """Generate multi-trial shared periodic responses with controlled trial-to-trial jitter.

    Constructs common oscillatory drive across trials for evaluating null hypotheses and
    verifying false-positive rate control across conditions.

    Args:
        n_trials: Number of trials.
        n_samples: Number of samples per trial.
        fs: Sampling rate in Hz.
        freq_hz: Frequency of the shared periodic oscillation (Hz).
        n_channels: Number of channels per trial (default 1).
        amplitude: Amplitude of the oscillation.
        noise_std: Standard deviation of additive Gaussian noise.
        phase_jitter_rad: Standard deviation of trial-to-trial phase jitter in radians.
        rng: Optional NumPy Generator or integer seed.

    Returns:
        Array of shape `(n_trials, n_samples)` if `n_channels == 1`, or
        `(n_trials, n_channels, n_samples)` if `n_channels > 1`.

    Raises:
        ValueError: `n_trials`, `n_samples`, or `fs` is non-positive or non-finite, or
            `freq_hz` is outside `(0, fs / 2)`.
        TypeError: `rng` is not an int seed, `numpy.random.Generator`, or `None`.
    """
    if n_trials <= 0:
        raise ValueError(f"n_trials must be strictly positive, got {n_trials}")
    if n_samples <= 0:
        raise ValueError(f"n_samples must be strictly positive, got {n_samples}")
    require_positive_fs(fs, "synth_periodic_response")
    if not np.isfinite(freq_hz) or freq_hz <= 0 or freq_hz >= fs / 2.0:
        raise ValueError(f"freq_hz must be in (0, Nyquist); got {freq_hz}")

    gen = resolve_rng(rng, func_name="synth_periodic_response")
    t = np.arange(n_samples, dtype=float) / float(fs)

    jitters = (
        gen.normal(0.0, phase_jitter_rad, size=n_trials)
        if phase_jitter_rad > 0
        else np.zeros(n_trials)
    )

    if n_channels == 1:
        out = np.empty((n_trials, n_samples), dtype=float)
        for i in range(n_trials):
            osc = amplitude * np.cos(2.0 * np.pi * freq_hz * t + jitters[i])
            noise = gen.normal(0.0, noise_std, size=n_samples) if noise_std > 0 else 0.0
            out[i] = osc + noise
        return out
    else:
        out = np.empty((n_trials, n_channels, n_samples), dtype=float)
        for i in range(n_trials):
            osc = amplitude * np.cos(2.0 * np.pi * freq_hz * t + jitters[i])
            noise = (
                gen.normal(0.0, noise_std, size=(n_channels, n_samples))
                if noise_std > 0
                else 0.0
            )
            out[i] = osc[np.newaxis, :] + noise
        return out


def synth_correlation_blocks(
    block_sizes: Sequence[int],
    *,
    within_corr: float = 0.8,
    between_corr: float = 0.0,
    n_samples: int = 1000,
    rng: Optional[Union[np.random.Generator, int]] = None,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Generate multi-channel signals with known block-diagonal correlation structure.

    Designed for testing spatial boundary detection, xFLIP contact partitioning,
    and modular community clustering algorithms.

    Args:
        block_sizes: Sequence of positive integers indicating channel counts per contiguous block.
        within_corr: Pearson correlation coefficient between contacts within the same block.
        between_corr: Pearson correlation coefficient between contacts in different blocks.
        n_samples: Number of temporal observations per channel.
        rng: Optional NumPy Generator or integer seed.

    Returns:
        `(data, true_labels, true_corr)`:
        - `data`: `(n_channels, n_samples)` array of synthesized correlated time series.
        - `true_labels`: `(n_channels,)` integer array of block membership (0, 1, ...).
        - `true_corr`: `(n_channels, n_channels)` theoretical correlation matrix.

    Raises:
        ValueError: `block_sizes` is empty or contains a non-positive entry, `n_samples` is
            `<= 1`, or `within_corr` / `between_corr` is outside `[-1, 1]`.
        TypeError: `rng` is not an int seed, `numpy.random.Generator`, or `None`.
    """
    sizes = [int(s) for s in block_sizes]
    if len(sizes) == 0 or any(s <= 0 for s in sizes):
        raise ValueError(f"block_sizes must be non-empty positive integers, got {block_sizes}")
    if n_samples <= 1:
        raise ValueError(f"n_samples must be > 1, got {n_samples}")
    if not (-1.0 <= within_corr <= 1.0) or not (-1.0 <= between_corr <= 1.0):
        raise ValueError("Correlations must be in [-1, 1]")

    n_channels = sum(sizes)
    true_corr = np.full((n_channels, n_channels), between_corr, dtype=float)
    np.fill_diagonal(true_corr, 1.0)

    true_labels = np.empty(n_channels, dtype=int)
    offset = 0
    for block_id, sz in enumerate(sizes):
        idx = slice(offset, offset + sz)
        true_corr[idx, idx] = within_corr
        np.fill_diagonal(true_corr[idx, idx], 1.0)
        true_labels[idx] = block_id
        offset += sz

    # Verify positive semi-definiteness via eigenvalue thresholding
    eigenvals, eigenvecs = np.linalg.eigh(true_corr)
    if np.any(eigenvals < 0):
        # Clip negative eigenvalues to ensure numerical validity
        eigenvals = np.maximum(eigenvals, _EIGENVALUE_FLOOR)
        true_corr = eigenvecs @ np.diag(eigenvals) @ eigenvecs.T
        # Rescale diagonal to 1.0
        d_inv = 1.0 / np.sqrt(np.diag(true_corr))
        true_corr = true_corr * d_inv[:, None] * d_inv[None, :]

    # Cholesky factor
    L = np.linalg.cholesky(true_corr)
    gen = resolve_rng(rng, func_name="synth_correlation_blocks")
    z = gen.normal(0.0, 1.0, size=(n_channels, n_samples))
    data = L @ z

    return data, true_labels, true_corr


def synth_phase_gradient(
    n_channels: int,
    n_samples: int,
    fs: float,
    *,
    f0: float = 25.0,
    delay_per_channel_s: float = 0.002,
    noise_std: float = 0.2,
    rng: Optional[Union[np.random.Generator, int]] = None,
) -> np.ndarray:
    """Generate linear array signals with a known traveling-wave phase gradient.

    Yields a constant spatial delay ``tau_c = c * delay_per_channel_s`` across ordered contacts,
    producing an analytical phase slope ``d(Delta phi) / df = -2 * pi * Delta tau`` for calibrating
    zFLIP and Phase Slope Index (PSI) directionality.

    Args:
        n_channels: Number of ordered channels along the array.
        n_samples: Number of time samples.
        fs: Sampling frequency in Hz.
        f0: Center oscillation frequency in Hz.
        delay_per_channel_s: Latency increment per contact in seconds.
        noise_std: Standard deviation of additive white noise.
        rng: Optional NumPy Generator or integer seed.

    Returns:
        Array of shape `(n_channels, n_samples)`.

    Raises:
        ValueError: `n_channels`, `n_samples`, or `fs` is non-positive or non-finite.
        TypeError: `rng` is not an int seed, `numpy.random.Generator`, or `None`.
    """
    if n_channels <= 0:
        raise ValueError(f"n_channels must be strictly positive, got {n_channels}")
    if n_samples <= 0:
        raise ValueError(f"n_samples must be strictly positive, got {n_samples}")
    require_positive_fs(fs, "synth_phase_gradient")

    gen = resolve_rng(rng, func_name="synth_phase_gradient")
    t = np.arange(n_samples, dtype=float) / float(fs)
    data = np.empty((n_channels, n_samples), dtype=float)

    for c in range(n_channels):
        tau = c * float(delay_per_channel_s)
        sig = np.sin(2.0 * np.pi * f0 * (t - tau))
        noise = gen.normal(0.0, noise_std, size=n_samples) if noise_std > 0 else 0.0
        data[c] = sig + noise

    return data


def synth_unequal_groups(
    n_trials_1: int,
    n_trials_2: int,
    n_features: int,
    *,
    effect_size: float = 0.0,
    noise_std: float = 1.0,
    rng: Optional[Union[np.random.Generator, int]] = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """Generate two sample groups with unequal sizes for statistical comparison tests.

    Group 1 has mean 0; Group 2 has mean ``effect_size * noise_std``.

    Args:
        n_trials_1: Sample count for group 1 (must be >= 1).
        n_trials_2: Sample count for group 2 (must be >= 1).
        n_features: Number of features / observations per trial.
        effect_size: Cohen's d style mean displacement in units of noise_std.
        noise_std: Standard deviation of observation noise.
        rng: Optional NumPy Generator or integer seed.

    Returns:
        `(group1, group2)` with shapes `(n_trials_1, n_features)` and `(n_trials_2, n_features)`.

    Raises:
        ValueError: `n_trials_1`, `n_trials_2`, or `n_features` is non-positive.
        TypeError: `rng` is not an int seed, `numpy.random.Generator`, or `None`.
    """
    if n_trials_1 <= 0 or n_trials_2 <= 0:
        raise ValueError("Sample sizes must be strictly positive")
    if n_features <= 0:
        raise ValueError("n_features must be strictly positive")

    gen = resolve_rng(rng, func_name="synth_unequal_groups")
    g1 = gen.normal(0.0, noise_std, size=(n_trials_1, n_features))
    g2 = gen.normal(float(effect_size) * noise_std, noise_std, size=(n_trials_2, n_features))
    return g1, g2


def _validate_laminar_motif_params(
    n_channels: int,
    n_samples: int,
    fs: float,
    c_crossover: float,
    orientation: str,
    gamma_freq: float,
    beta_freq: float,
) -> tuple[float, float, float, float]:
    if n_channels < 4:
        raise ValueError(f"n_channels must be at least 4; got {n_channels}")
    if n_samples <= 0:
        raise ValueError(f"n_samples must be strictly positive, got {n_samples}")
    require_positive_fs(fs, "synth_laminar_motif")
    if not (0 <= c_crossover <= n_channels - 1):
        raise ValueError(f"c_crossover ({c_crossover}) must lie within [0, {n_channels - 1}]")
    if orientation not in ("superficial_to_deep", "deep_to_superficial"):
        raise ValueError(f"Unknown orientation '{orientation}'")

    g_low = max(2.0, gamma_freq - 15.0)
    g_high = min(fs / 2.0 - 5.0, gamma_freq + 15.0)
    b_low = max(2.0, beta_freq - 5.0)
    b_high = min(fs / 2.0 - 5.0, beta_freq + 5.0)
    for label, low, high in (("gamma", g_low, g_high), ("beta", b_low, b_high)):
        if not low < high:
            raise ValueError(
                f"synth_laminar_motif: fs={fs} Hz leaves the {label} peak no pass band: it "
                f"starts at {low} Hz and is capped at fs/2 - 5 = {fs / 2.0 - 5.0} Hz. "
                f"Raise fs above {2.0 * (low + 5.0)} Hz or lower {label}_freq."
            )
    return g_low, g_high, b_low, b_high


def _laminar_band_weights(
    ch: int,
    n_channels: int,
    c_crossover: float,
    orientation: str,
) -> tuple[float, float]:
    if ch <= c_crossover:
        first = 1.0 - (ch / max(c_crossover, 1.0)) * 0.5
        second = (ch / max(c_crossover, 1.0)) * 0.5
    else:
        first = 0.5 * (1.0 - (ch - c_crossover) / max(n_channels - 1 - c_crossover, 1.0))
        second = 0.5 + 0.5 * (ch - c_crossover) / max(n_channels - 1 - c_crossover, 1.0)
    return (first, second) if orientation == "superficial_to_deep" else (second, first)


def synth_laminar_motif(
    n_channels: int = 24,
    n_samples: int = 5000,
    fs: float = 1000.0,
    *,
    c_crossover: float = 12.0,
    orientation: str = "superficial_to_deep",
    pitch_um: float = 50.0,
    gamma_freq: float = 75.0,
    beta_freq: float = 18.0,
    snr: float = 4.0,
    bad_channels: Optional[Sequence[int]] = None,
    rng: Optional[Union[np.random.Generator, int]] = None,
) -> SynthLaminarReceipt:
    """Generate a multi-channel LFP recording with an analytically known spectrolaminar motif.

    Constructs superficial gamma dominance, deep alpha/beta dominance, an exact zero-crossing
    crossover contact, physical linear geometry, and optional damaged/disconnected contacts.

    Args:
        n_channels: Number of contacts along the shaft (default 24).
        n_samples: Number of time samples (default 5000).
        fs: Sampling rate in Hz (default 1000.0). Each peak's pass band is capped at
            ``fs/2 - 5`` Hz; an ``fs`` that leaves either band empty raises ``ValueError``
            (130 Hz or less under the default ``gamma_freq``).
        c_crossover: True continuous crossover contact coordinate (default 12.0).
        orientation: Probe orientation ('superficial_to_deep' or 'deep_to_superficial').
        pitch_um: Contact spacing in micrometers (default 50.0 um).
        gamma_freq: Frequency of the supragranular gamma peak (Hz).
        beta_freq: Frequency of the infragranular alpha/beta peak (Hz).
        snr: Signal-to-noise ratio multiplier for laminar spectral peaks over background.
        bad_channels: Optional sequence of channel indices to render dead/disconnected.
        rng: Optional NumPy Generator or integer seed.

    Returns:
        SynthLaminarReceipt containing LFP array, geometry, and analytical ground-truth.

    Raises:
        ValueError: A dimension, `fs`, `c_crossover`, `orientation`, or band limit is invalid.
        TypeError: `rng` is not an int seed, `numpy.random.Generator`, or `None`, or a
            frequency bound is not a real number.
    """
    g_low, g_high, b_low, b_high = _validate_laminar_motif_params(
        n_channels, n_samples, fs, c_crossover, orientation, gamma_freq, beta_freq
    )

    gen = resolve_rng(rng, func_name="synth_laminar_motif")

    # 1. Background 1/f-like noise across all contacts
    lfp = synth_ar_noise(n_samples, n_channels=n_channels, tau_s=0.03, fs=fs, sigma_innov=1.0, rng=gen)

    # 2. Spatially graded laminar oscillations
    sos_gamma = signal.butter(4, [g_low, g_high], btype="bandpass", fs=fs, output="sos")
    sos_beta = signal.butter(4, [b_low, b_high], btype="bandpass", fs=fs, output="sos")

    src_gamma = signal.sosfiltfilt(sos_gamma, gen.normal(0.0, 1.0, size=(n_channels, n_samples)), axis=-1)
    src_beta = signal.sosfiltfilt(sos_beta, gen.normal(0.0, 1.0, size=(n_channels, n_samples)), axis=-1)

    for ch in range(n_channels):
        gw, bw = _laminar_band_weights(ch, n_channels, c_crossover, orientation)
        lfp[ch] += snr * (gw * src_gamma[ch] + bw * src_beta[ch])

    # 3. Bad channels injection
    bad_mask = np.zeros(n_channels, dtype=bool)
    if bad_channels is not None:
        for b_ch in bad_channels:
            if 0 <= b_ch < n_channels:
                bad_mask[b_ch] = True
                lfp[b_ch] = 0.0  # Flat dead channel

    # 4. Probe geometry
    contacts = np.arange(n_channels, dtype=float)
    z_coords = contacts * float(pitch_um)
    df_geom = pd.DataFrame({
        "x": np.zeros(n_channels),
        "y": np.zeros(n_channels),
        "z": z_coords,
        "channel_id": [f"ch_{i}" for i in range(n_channels)],
    })
    geom = probe_geometry(df_geom, units="um", nominal_pitch=float(pitch_um))

    true_depth_um = float(c_crossover * pitch_um)

    return SynthLaminarReceipt(
        lfp=lfp,
        fs=float(fs),
        crossover_contact=float(c_crossover),
        crossover_depth_um=true_depth_um,
        orientation=orientation,
        probe_geometry=geom,
        bad_channel_mask=bad_mask,
        pitch_um=float(pitch_um),
        gamma_freq=float(gamma_freq),
        beta_freq=float(beta_freq),
    )


#: Planted band edges of `synth_vflip2_crossover`: 18 +/- 5 Hz and 75 +/- 15 Hz.
VFLIP2_LOW_BAND_HZ = (13.0, 23.0)
VFLIP2_HIGH_BAND_HZ = (60.0, 90.0)


def synth_vflip2_crossover(
    n_channels: int = 32,
    n_samples: int = 5000,
    fs: float = 1000.0,
    *,
    z0: int,
    snr: float = 4.0,
    tau_s: float = 0.03,
    background: bool = True,
    rng: Optional[Union[np.random.Generator, int]] = None,
) -> SynthVFlip2Receipt:
    """Generate a probe whose band-power crossover is the one vFLIP2 normalizes and averages.

    Unlike `synth_laminar_motif`, the planted crossover is in band power. Contact `c` has
    low-band (18 +/- 5 Hz) weight ``w_L = 0.5 + (c - z0) / (n_channels - 1)``, clipped to
    [0.05, 0.95], and high-band (75 +/- 15 Hz) weight ``w_H = 1 - w_L``. The background is AR(1)
    with time constant `tau_s`, stationary variance 1, independent across contacts.

    Draw order from one generator: the background (the stationary first sample, then the
    innovations), the low-band source, the high-band source. A probe with `snr=0` or
    `background=False` makes the same draws, so it shares the probe's sources or background.

    Args:
        n_channels: Number of contacts (default 32).
        n_samples: Number of time samples (default 5000).
        fs: Sampling rate in Hz (default 1000.0).
        z0: Contact index where the two band weights are equal. Keyword-only and required.
        snr: Ratio of the planted signal's total variance to the background's, per contact
            (default 4.0). Zero gives the background alone.
        tau_s: Background AR(1) time constant in seconds (default 0.03).
        background: False omits the background; the draws are still made.
        rng: Optional NumPy Generator or integer seed.

    Returns:
        SynthVFlip2Receipt with the probe and its ground truth.

    Raises:
        ValueError: `n_channels < 4`, `n_samples < 64`, `fs` is invalid or puts the high
            band at or above Nyquist, `z0` is out of range, `snr < 0` or non-finite, or
            `tau_s <= 0` or non-finite.
        TypeError: `z0` is not an integer contact index, or `rng` is not an int seed,
            `numpy.random.Generator`, or `None`.
    """
    if n_channels < 4:
        raise ValueError(f"n_channels must be at least 4; got {n_channels}")
    if n_samples < 64:
        raise ValueError(f"n_samples must be at least 64 for the zero-phase filter; got {n_samples}")
    require_positive_fs(fs, "synth_vflip2_crossover")
    if VFLIP2_HIGH_BAND_HZ[1] >= fs / 2.0:
        raise ValueError(
            f"fs={fs} Hz puts the high band {VFLIP2_HIGH_BAND_HZ} at or above Nyquist")
    if not isinstance(z0, (int, np.integer)) or isinstance(z0, bool):
        raise TypeError(f"z0 must be an int contact index, not a bool or a float, got {z0!r}")
    if not 0 <= z0 <= n_channels - 1:
        raise ValueError(f"z0 must be a contact index in [0, {n_channels - 1}], got {z0}")
    if snr < 0 or not np.isfinite(snr):
        raise ValueError(f"snr must be non-negative and finite, got {snr}")
    if tau_s <= 0 or not np.isfinite(tau_s):
        raise ValueError(f"tau_s must be strictly positive, got {tau_s}")

    gen = resolve_rng(rng, func_name="synth_vflip2_crossover")
    phi = float(np.exp(-1.0 / (fs * tau_s)))
    innovation_sd = float(np.sqrt(1.0 - phi * phi))

    # 1. Background: stationary first sample (variance 1), then innovations of s.d. sqrt(1 - phi^2).
    first = gen.normal(0.0, 1.0, size=n_channels)
    innovations = gen.normal(0.0, innovation_sd, size=(n_channels, n_samples - 1))
    drive = np.concatenate([first[:, None], innovations], axis=1)
    background_lfp = signal.lfilter([1.0], [1.0, -phi], drive, axis=-1)
    if not background:
        background_lfp = np.zeros_like(background_lfp)

    # 2. and 3. Band-passed sources, each rescaled to unit sample variance.
    sos_low = signal.butter(4, VFLIP2_LOW_BAND_HZ, btype="bandpass", fs=fs, output="sos")
    sos_high = signal.butter(4, VFLIP2_HIGH_BAND_HZ, btype="bandpass", fs=fs, output="sos")
    src_low = signal.sosfiltfilt(sos_low, gen.normal(0.0, 1.0, size=(n_channels, n_samples)), axis=-1)
    src_high = signal.sosfiltfilt(sos_high, gen.normal(0.0, 1.0, size=(n_channels, n_samples)), axis=-1)
    src_low = src_low / src_low.std(axis=-1, keepdims=True)
    src_high = src_high / src_high.std(axis=-1, keepdims=True)

    contacts = np.arange(n_channels, dtype=float)
    low_weight = np.clip(0.5 + (contacts - z0) / (n_channels - 1), 0.05, 0.95)
    high_weight = 1.0 - low_weight
    planted = np.sqrt(snr) * (np.sqrt(low_weight)[:, None] * src_low
                              + np.sqrt(high_weight)[:, None] * src_high)

    return SynthVFlip2Receipt(
        lfp=background_lfp + planted,
        fs=float(fs),
        z0=int(z0),
        low_band_hz=VFLIP2_LOW_BAND_HZ,
        high_band_hz=VFLIP2_HIGH_BAND_HZ,
        tau_s=float(tau_s),
        phi=phi,
        snr=float(snr),
        low_weight=low_weight,
        high_weight=high_weight,
    )


#: Depths of the two tutorial units as a fraction of the probe shaft. A unit sits at a physical
#: depth on the shaft, so its contact scales with the contact count rather than being a fixed
#: row number. These fractions reproduce the historical contacts (10, 18) exactly at the default
#: 24 channels, while remaining in range for any supported shaft length.
TUTORIAL_UNIT_DEPTH_FRACTIONS = (10.0 / 24.0, 18.0 / 24.0)

#: Contact index of the analytically known spectrolaminar crossover in the tutorial probe. Fixed,
#: not scaled: it is ground truth the tutorials assert against.
TUTORIAL_CROSSOVER_CONTACT = 10.5


def _validate_electrode_indices(indices: Sequence[int], n_rows: int, label: str) -> None:
    """Enforce the region invariant: every index must address an existing electrode row.

    A ``DynamicTableRegion`` is a foreign key into the electrode table. An index at or beyond
    the table length is a dangling reference, and newer HDMF rejects it at write time
    (``IndexError: DynamicTableRegion values [...] are out of bounds``) where older versions
    silently accepted it and failed later, on read. Validating here fails at the point the
    mistake is made, with the offending values named, on every dependency version.
    """
    out_of_range = [int(i) for i in indices if not (0 <= int(i) < n_rows)]
    if out_of_range:
        raise ValueError(
            f"{label}: electrode indices {out_of_range} are out of bounds for an electrode "
            f"table of length {n_rows}. Every DynamicTableRegion index must satisfy "
            f"0 <= index < {n_rows}."
        )


def _tutorial_unit_contacts(n_channels: int) -> Tuple[int, ...]:
    """Contacts for the two tutorial units, scaled to the shaft and validated.

    Returns distinct, in-range contacts. Truncation to the floor keeps every result strictly
    below ``n_channels`` (each fraction is < 1), so a short shaft yields valid contacts rather
    than a clamped or invented mapping.
    """
    if n_channels < 2:
        raise ValueError(
            f"n_channels must be at least 2 to place two distinct units; got {n_channels}")
    contacts = tuple(int(f * n_channels) for f in TUTORIAL_UNIT_DEPTH_FRACTIONS)
    if len(set(contacts)) != len(contacts):
        raise ValueError(
            f"n_channels={n_channels} is too small to place the tutorial units on distinct "
            f"contacts; computed {contacts}.")
    _validate_electrode_indices(contacts, n_channels, "tutorial unit contacts")
    return contacts


def _add_tutorial_lfp(
    nwb: Any,
    lfp: np.ndarray,
    fs: float,
    lfp_amplitude_v: Optional[float],
) -> None:
    import pynwb

    ecephys_module = nwb.create_processing_module(name="ecephys", description="LFP processing")
    lfp_data = lfp.T.astype(np.float32)
    if lfp_amplitude_v is None:
        ts = pynwb.TimeSeries(
            name="lfp",
            data=lfp_data,
            unit="RELATIVE_PROXY",
            rate=float(fs),
            starting_time=0.0,
        )
        ecephys_module.add(ts)
        return
    amp = float(lfp_amplitude_v)
    if not np.isfinite(amp) or amp <= 0.0:
        raise ValueError(f"lfp_amplitude_v must be finite and > 0, got {lfp_amplitude_v!r}")
    if lfp_data.shape[1] != len(nwb.electrodes):
        raise ValueError(
            f"LFP column count {lfp_data.shape[1]} does not match the electrode table length "
            f"{len(nwb.electrodes)}; each ElectricalSeries column must correspond to exactly "
            "one electrode row."
        )
    lfp_region_indices = list(range(lfp_data.shape[1]))
    _validate_electrode_indices(lfp_region_indices, len(nwb.electrodes), "LFP electrode region")
    region = nwb.create_electrode_table_region(
        region=lfp_region_indices,
        description="All probe electrodes",
    )
    es = pynwb.ecephys.ElectricalSeries(
        name="lfp",
        data=(lfp_data * amp).astype(np.float32),
        electrodes=region,
        rate=float(fs),
        starting_time=0.0,
    )
    lfp_container = pynwb.ecephys.LFP(name="LFP")
    lfp_container.add_electrical_series(es)
    ecephys_module.add(lfp_container)


def _add_tutorial_trials_and_units(
    nwb: Any,
    n_channels: int,
    duration_s: float,
    n_trials: int,
    gen: np.random.Generator,
) -> Tuple[np.ndarray, Tuple[int, ...]]:
    import pynwb

    trial_duration = duration_s / (n_trials + 1)
    onsets = np.array([i * trial_duration + 0.2 for i in range(n_trials)])
    trials = pynwb.epoch.TimeIntervals(name="trials", description="Task trials")
    trials.add_column(name="condition", description="Condition label")
    trials.add_column(name="condition_code", description="Numeric condition code")
    trials.add_column(name="correct", description="Correctness flag")
    for i, onset in enumerate(onsets):
        cond = "A" if (i % 2 == 0) else "B"
        trials.add_row(
            start_time=float(onset),
            stop_time=float(onset + trial_duration * 0.8),
            condition=cond,
            condition_code=float(1 if cond == "A" else 2),
            correct=1.0,
        )
    nwb.add_time_intervals(trials)

    unit0_spikes: list[float] = []
    unit1_spikes: list[float] = []
    t_curr = 0.0
    while t_curr < duration_s:
        t_curr += gen.exponential(1.0 / 5.0)
        if t_curr < duration_s:
            unit1_spikes.append(t_curr)
    t_curr = 0.0
    while t_curr < duration_s:
        t_curr += gen.exponential(1.0 / 2.0)
        if t_curr < duration_s:
            unit0_spikes.append(t_curr)
    for i, onset in enumerate(onsets):
        if i % 2 == 0:
            for _ in range(gen.integers(3, 8)):
                unit0_spikes.append(float(onset + 0.050 + gen.normal(0.0, 0.005)))
    unit0_spikes.sort()
    unit1_spikes.sort()

    unit0_contact, unit1_contact = _tutorial_unit_contacts(n_channels)
    _validate_electrode_indices(
        (unit0_contact, unit1_contact), len(nwb.electrodes), "tutorial unit electrodes"
    )
    nwb.add_unit(spike_times=np.array(unit0_spikes, dtype=float), electrodes=[unit0_contact])
    nwb.add_unit(spike_times=np.array(unit1_spikes, dtype=float), electrodes=[unit1_contact])
    return onsets, (unit0_contact, unit1_contact)


def build_canonical_tutorial_nwb(
    output_path: Optional[Union[str, Path]] = None,
    *,
    n_channels: int = 24,
    pitch_um: float = 50.0,
    fs: float = 1000.0,
    duration_s: float = 10.0,
    n_trials: int = 20,
    rng: RNGLike = Default(42),
    seed: Any = Default(42),
    lfp_amplitude_v: Optional[float] = None,
) -> Tuple[Any, Dict[str, Any]]:
    """Build a self-contained synthetic NWB file for executable tutorials.

    Assembles:
    - 24-contact linear probe geometry with laminar coordinates
    - Multi-channel LFP exhibiting an analytically known spectrolaminar crossover
    - Unit spike trains with known PSTH latency and causal exponential onset
    - Trial interval table with condition codes and behavioral markers

    Args:
        output_path: Optional file path to write the synthetic NWB file to disk.
        n_channels: Contact count for the probe shaft.
        pitch_um: Inter-contact spacing in micrometers.
        fs: Sampling frequency in Hz.
        duration_s: Total recording duration in seconds.
        n_trials: Number of task trials.
        rng: An int seed, a NumPy Generator, or None for fresh OS entropy.
        seed: Deprecated alias for ``rng``.
        lfp_amplitude_v: Optional volts scale; when None, writes a unitless ``TimeSeries``
            with ``unit="RELATIVE_PROXY"``. When provided, writes an ``ElectricalSeries``.

    Returns:
        `(nwbfile, ground_truth)`: The PyNWB NWBFile instance and ground-truth parameters dictionary.

    Raises:
        ValueError: `n_channels`, `n_samples`, `fs`, `duration_s`, `n_trials`, `lfp_amplitude_v`,
            a band/rate parameter, or conflicting `rng`/`seed` is invalid.
        TypeError: `rng` or `seed` is not an int seed, `numpy.random.Generator`, or `None`, or a
            frequency bound is not a real number.
        MissingRequiredNWBFieldError: If a required NWB field is missing on write.
        FileExistsError: If `output_path` cannot be overwritten.
        FileNotFoundError: If `output_path` cannot be found during post-write verification.
        NWBMutationError: If the built NWBFile fails schema validation.
        NWBVerificationError: If post-write verification fails.
    """
    import pynwb
    from datetime import datetime
    from dateutil.tz import tzutc
    from ..nwb_write import write_nwb

    rng_name = "seed" if not isinstance(seed, Default) else "rng"
    rng = resolve_seed_alias(rng, seed, alias_name="seed", func_name="build_canonical_tutorial_nwb")
    gen = resolve_rng(rng, func_name="build_canonical_tutorial_nwb", name=rng_name)
    n_samples = int(duration_s * fs)

    crossover_true = TUTORIAL_CROSSOVER_CONTACT
    if n_channels <= crossover_true:
        raise ValueError(
            f"n_channels={n_channels} cannot represent the tutorial laminar crossover at contact "
            f"{crossover_true}: the shaft addresses contacts [0, {n_channels - 1}]. Use "
            f"n_channels >= {int(crossover_true) + 2}, or build a probe without the crossover "
            "ground truth."
        )

    id_tag = int(rng) if isinstance(rng, (int, np.integer)) and not isinstance(rng, bool) else "custom"
    nwb = pynwb.NWBFile(
        session_description="Canonical synthetic tutorial recording",
        identifier=f"synth-tutorial-{id_tag}",
        session_start_time=datetime(2026, 1, 1, 12, 0, 0, tzinfo=tzutc()),
    )

    device = nwb.create_device(name="tutorial_probe_device")
    eg = nwb.create_electrode_group(
        name="linear_shank",
        description="24-channel linear probe",
        location="cortex",
        device=device,
    )
    for ch in range(n_channels):
        nwb.add_electrode(
            x=0.0,
            y=0.0,
            z=float(ch * pitch_um),
            imp=1.0,
            location="cortex",
            filtering="none",
            group=eg,
        )

    laminar_res = synth_laminar_motif(
        n_channels=n_channels,
        n_samples=n_samples,
        fs=fs,
        c_crossover=crossover_true,
        pitch_um=pitch_um,
        rng=gen,
    )
    _add_tutorial_lfp(nwb, laminar_res.lfp, fs, lfp_amplitude_v)
    onsets, unit_contacts = _add_tutorial_trials_and_units(nwb, n_channels, duration_s, n_trials, gen)

    if output_path is not None:
        write_nwb(nwb, dst=output_path, overwrite=True, verify=True)

    ground_truth = {
        "n_channels": n_channels,
        "pitch_um": pitch_um,
        "fs": fs,
        "duration_s": duration_s,
        "crossover_contact": crossover_true,
        "crossover_depth_um": crossover_true * pitch_um,
        "n_trials": n_trials,
        "trial_onsets": onsets,
        "unit0_latency_s": 0.050,
        "unit_contacts": unit_contacts,
    }

    return nwb, ground_truth
