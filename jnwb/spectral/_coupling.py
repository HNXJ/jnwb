"""Coupling between two signals: coherence with a surrogate null, imaginary coherency and wPLI."""

import logging
from typing import Any, Dict, Optional, Tuple, Union
import numpy as np
from scipy import fft as sp_fft, signal
from .._backend import CUDA, resolve_device, warn_device_fallback
from .._parallel import parallel_map
from .._rng import DEFAULT_SEED, Default, RNGLike, recorded_rng
from .._units import REQUIRED, _OMITTED, _check_signal_class, resolve_unit_alias
from ..permutation import _count_at_least_as_extreme, random_derangement
from .._spread import is_constant as _is_constant
from ._common import _require_band_bins, CANONICAL_BANDS, _resolve_fs
from ._psd import _welch_csd_gpu

log = logging.getLogger(__package__)


def _require_equal_lengths(x: np.ndarray, y: np.ndarray, func_name: str) -> None:
    """Reject unpaired traces instead of truncating to the shorter one.

    INTENTIONAL BREAK (0.2.4). These estimators took ``n = min(len(x), len(y))`` and
    silently discarded the tail of the longer trace. Truncation is a scientific decision
    -- it changes which samples are compared and, for a mismatch, means the two traces
    no longer describe the same interval -- so it belongs to the caller.
    """
    if len(x) != len(y):
        raise ValueError(
            f"{func_name}: x and y must have the same length, got {len(x)} and {len(y)}. "
            "These are paired time series; truncating to the shorter one silently "
            "changes which samples are compared, so it is the caller's decision."
        )


def _require_1d_traces(func_name: str, **traces) -> None:
    """Every named trace is 1-D: `.ravel()` joined a 2-D array's channels end to end, and
    `imaginary_coherency(np.stack([x, y]), np.stack([y, x]), fs=1000.)` estimated across the joins."""
    for name, trace in traces.items():
        arr = np.asarray(trace)
        if arr.ndim != 1:
            raise ValueError(
                f"{func_name} {name} must be a 1-D time series, got shape {arr.shape}. Each "
                "argument is one recording; to work channel-by-channel, call it per channel. "
                "A 2-D array is refused, not flattened: flattening joins the channels end "
                "to end and estimates across the joins."
            )


def _require_1d_pair(x, y, func_name: str) -> None:
    _require_1d_traces(func_name, x=x, y=y)


def _require_finite_nonempty_pair(x: np.ndarray, y: np.ndarray, func_name: str) -> None:
    """Reject paired traces from which no cross-spectrum can be estimated.

    An empty pair used to return 0.0, and a NaN sample made every wPLI term NaN, which the
    zero-denominator guard then reported as 0.0. Both read as "no coupling".
    """
    if len(x) == 0:
        raise ValueError(f"{func_name}: x and y are empty; there is nothing to estimate.")
    if not (np.all(np.isfinite(x)) and np.all(np.isfinite(y))):
        raise ValueError(
            f"{func_name}: x and y must be finite. A NaN or Inf sample propagates into "
            "every segment that contains it; remove or repair those samples first."
        )


#: Imaginary cross-spectral terms below this fraction of their cross-spectral magnitude are
#: treated as exactly zero-lag (a phase within 1e-10 rad of 0 or pi). The cutoff is
#: relative so wPLI does not depend on the units of the input: the absolute 1e-12 it
#: replaces zeroed every term of volt-scaled LFP and reported wPLI = 0 for coupled signals.
ZERO_LAG_RTOL = 1e-10


def _wpli_from_cross_spectra(Sxy, xp=np):
    """Per-frequency wPLI and debiased squared wPLI from segment cross-spectra.

    ``Sxy`` has shape ``(n_freqs, n_segments)``; ``xp`` is ``numpy`` or ``cupy``. A
    frequency with no non-zero-lag term (every imaginary part zero) reports 0 for both,
    the zero-lag convention; the debiased estimate also reports 0 when fewer than two
    terms are non-zero, where it is undefined.
    """
    imag = xp.imag(Sxy)
    imag = xp.where(xp.abs(imag) <= ZERO_LAG_RTOL * xp.abs(Sxy), 0.0, imag)
    sum_imag = xp.sum(imag, axis=1)
    sum_abs = xp.sum(xp.abs(imag), axis=1)
    sum_sq = xp.sum(imag ** 2, axis=1)

    has_lag = sum_abs > 0
    wpli_f = xp.where(has_lag, xp.abs(sum_imag) / xp.where(has_lag, sum_abs, 1.0), 0.0)

    num_deb = sum_imag ** 2 - sum_sq
    den_deb = sum_abs ** 2 - sum_sq
    has_pairs = den_deb > ZERO_LAG_RTOL * sum_abs ** 2
    deb_f = xp.where(has_pairs, num_deb / xp.where(has_pairs, den_deb, 1.0), 0.0)
    return wpli_f, deb_f


def _require_identifiable_segmentation(
    n_samples: int,
    nperseg: int,
    noverlap: int,
    func_name: str,
    quantity: str,
    *,
    min_segments: Optional[int] = None,
) -> int:
    """Reject a segmentation that cannot identify a cross-spectral ratio.

    Shared by every estimator that divides a cross-spectrum by the auto-spectra
    (`cross_area_coherence`, `imaginary_coherency`, `wpli`, `partial_coherence`). With a single
    segment the numerator and denominator are built from the same one spectral realization, so
    the ratio collapses to its maximum by algebra. For 3-channel ``partial_coherence``, at
    least 3 segments are needed so the 3x3 cross-spectral matrix has full rank.
    """
    if min_segments is None:
        min_segments = MIN_IDENTIFIABLE_SEGMENTS
    n_segments = welch_segment_count(n_samples, nperseg, noverlap)
    if n_segments < min_segments:
        if min_segments > MIN_IDENTIFIABLE_SEGMENTS:
            raise ValueError(
                f"{func_name}: {quantity} requires at least {min_segments} Welch "
                f"segments for full rank, got {n_segments} ({n_samples} samples, "
                f"nperseg={nperseg}, noverlap={noverlap}). Supply a smaller nperseg, "
                "a smaller noverlap, or a longer recording."
            )
        raise ValueError(
            f"{func_name}: {quantity} is not identifiable from {n_segments} Welch "
            f"segment(s) ({n_samples} samples, nperseg={nperseg}, noverlap={noverlap}). "
            "A single segment makes the cross-spectrum an exact function of the "
            "auto-spectra, so the ratio saturates regardless of real coupling. Supply a "
            "smaller nperseg, a smaller noverlap, or a longer recording."
        )
    return n_segments


#: Fewest Welch segments from which magnitude-squared coherence is identifiable.
#: With K = 1 the single cross-spectral estimate satisfies |X Y*|^2 = |X|^2 |Y|^2
#: exactly, so the ratio is 1.0 at every frequency for any pair of signals. This is an
#: algebraic identity, not an estimation error, and no amount of surrogate testing
#: recovers from it: the surrogates saturate at 1.0 too. K = 2 is the mathematical
#: boundary. It is NOT a statement about how many segments good science needs -- the
#: null coherence still has expectation ~1/K, so K = 2 carries a null mean near 0.5.
MIN_IDENTIFIABLE_SEGMENTS = 2

#: Floor on the default segment length, so tiny inputs do not derive nperseg = 0.
MIN_COHERENCE_NPERSEG = 8


def welch_segment_count(n_samples: int, nperseg: int, noverlap: int) -> int:
    """Number of Welch segments scipy will average, given the segmentation.

    Mirrors the segment loop in :func:`scipy.signal.welch`: segments start every
    ``nperseg - noverlap`` samples and only whole segments are used.
    """
    if nperseg <= 0 or noverlap >= nperseg or n_samples < nperseg:
        return 0
    return 1 + (int(n_samples) - int(nperseg)) // (int(nperseg) - int(noverlap))


#: A cross-spectral matrix whose smallest eigenvalue, after scaling to unit diagonal, is at
#: or below this fraction of its largest is singular. Exact collinearity gives about 1e-16;
#: a conditioning signal with tiny but real power in a band gives a correlation near 1 only
#: where the signals are linearly dependent, so it does not reach this cutoff.
PARTIAL_SINGULAR_RTOL = 1e-12


def _segment_rfft_cpu(
    x: np.ndarray, fs: float, nperseg: int, noverlap: int
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per-segment rfft matching SciPy's periodic Hann window and constant detrend."""
    arr = np.asarray(x, dtype=np.float64)
    step = nperseg - noverlap
    segs = np.lib.stride_tricks.sliding_window_view(arr, nperseg, axis=-1)[..., ::step, :]
    win = signal.get_window("hann", nperseg)
    buf = (segs - segs.mean(axis=-1, keepdims=True)) * win
    X = sp_fft.rfft(buf, axis=-1, overwrite_x=True)
    scale = 1.0 / (fs * float(np.sum(win ** 2)))
    weights = np.full(nperseg // 2 + 1, 2.0 * scale, dtype=np.float64)
    weights[0] = scale
    if nperseg % 2 == 0:
        weights[-1] = scale
    freqs = np.fft.rfftfreq(nperseg, 1.0 / fs)
    return freqs, X, weights


def _auto_spectrum_from_rfft(X: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """Welch auto-spectrum from segment rfft array ``(..., n_seg, n_freqs)``."""
    return np.mean(X.real ** 2 + X.imag ** 2, axis=-2) * weights


def _cross_spectrum_from_rfft(
    X: np.ndarray, Y: np.ndarray, weights: np.ndarray
) -> np.ndarray:
    """Welch cross-spectrum ``conj(X) * Y`` from segment rfft arrays."""
    return np.mean(np.conj(X) * Y, axis=-2) * weights


def _csd_spectra_cpu(x, y, fs, nperseg, noverlap):
    """Welch PSDs of ``x`` and ``y`` and their cross-spectrum, on the grid of ``signal.coherence``.

    Accepts a 1-D trace or an ``(n_trials, n_times)`` array; the average runs over the last
    axis, so each row is one trial's Welch estimate.
    """
    freqs, X, weights = _segment_rfft_cpu(x, fs, nperseg, noverlap)
    _, Y, _ = _segment_rfft_cpu(y, fs, nperseg, noverlap)
    pxx = _auto_spectrum_from_rfft(X, weights)
    pyy = _auto_spectrum_from_rfft(Y, weights)
    sxy = _cross_spectrum_from_rfft(X, Y, weights)
    return freqs, pxx, pyy, sxy


def _partial_coherence_from_matrix(
    matrix: np.ndarray,
    freqs: np.ndarray,
    check_mask: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Invert scaled cross-spectral matrix ``matrix`` of shape ``(n_freqs, n, n)``."""
    n = matrix.shape[1]
    diag = np.real(np.diagonal(matrix, axis1=1, axis2=2))
    usable = np.all(diag > 0, axis=1)
    scale = np.sqrt(np.where(diag > 0, diag, 1.0))
    with np.errstate(divide="ignore", invalid="ignore"):
        unit = matrix / (scale[:, :, None] * scale[:, None, :])
    unit = np.where(usable[:, None, None], unit, np.eye(n, dtype=complex)[None, :, :])
    eig = np.linalg.eigvalsh(unit)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = eig[:, 0] / eig[:, -1]
    singular = ~usable | ~(ratio > PARTIAL_SINGULAR_RTOL)
    checked_singular = singular if check_mask is None else (singular & check_mask)
    if np.any(checked_singular):
        k = int(np.argmax(checked_singular))
        r_val = 0.0 if not usable[k] else ratio[k]
        raise ValueError(
            f"partial coherence is undefined at {freqs[k]:.6g} Hz: the cross-spectral matrix of "
            f"the {n} channels is singular there (smallest/largest eigenvalue of the unit-diagonal "
            f"matrix {r_val:.3g}, cutoff {PARTIAL_SINGULAR_RTOL:g}). A conditioning signal that "
            "is a linear combination of the others, or fewer Welch segments than channels, "
            "makes it singular. Supply a longer recording, a smaller nperseg, or drop the "
            "dependent signal."
        )
    out = np.full(matrix.shape[0], np.nan, dtype=float)
    good = ~singular
    if np.any(good):
        if n == 3:
            u_good = unit[good]
            u01 = u_good[:, 0, 1]
            u02 = u_good[:, 0, 2]
            u12 = u_good[:, 1, 2]
            u21 = u_good[:, 2, 1]
            c00 = 1.0 - (u12.real ** 2 + u12.imag ** 2)
            c11 = 1.0 - (u02.real ** 2 + u02.imag ** 2)
            num = u01 - u02 * u21
            out[good] = (num.real ** 2 + num.imag ** 2) / (c00 * c11)
        else:
            inverse = np.linalg.inv(unit[good])
            out[good] = np.abs(inverse[:, 0, 1]) ** 2 / (
                np.real(inverse[:, 0, 0]) * np.real(inverse[:, 1, 1])
            )
    return out


def _random_derangement(n: int, rng: np.random.Generator) -> np.ndarray:
    """A uniform random derangement of ``range(n)``: no index maps to itself."""
    return random_derangement(n, rng)


def _resolve_segment_params(
    n_samples: int,
    nperseg: Optional[int],
    noverlap: Optional[int],
    *,
    default_max: int,
) -> Tuple[int, int]:
    """Resolve and validate ``nperseg`` and ``noverlap`` for segmented spectral estimators."""
    if nperseg is None:
        nperseg = min(max(n_samples // 8, MIN_COHERENCE_NPERSEG), default_max)
    nperseg = int(nperseg)
    if nperseg < 2:
        raise ValueError(f"nperseg must be >= 2, got {nperseg}")
    if noverlap is None:
        noverlap = nperseg // 2
    noverlap = int(noverlap)
    if not (0 <= noverlap < nperseg):
        raise ValueError(
            f"noverlap must satisfy 0 <= noverlap < nperseg, got noverlap={noverlap} "
            f"with nperseg={nperseg}"
        )
    return nperseg, noverlap


def _pooled_coherence(pxx, pyy, sxy) -> np.ndarray:
    """Coherence of trials pooled: ``|mean S_xy|^2 / (mean P_xx * mean P_yy)`` over trials.

    Each row is one trial's Welch estimate on the same segment grid, so this is the ratio over
    every segment of every trial, with the trials weighted equally.
    """
    mean_xy = np.mean(sxy, axis=0)
    denominator = np.mean(pxx, axis=0) * np.mean(pyy, axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.abs(mean_xy) ** 2 / denominator


def cross_area_coherence(
    lfp_area1: np.ndarray,
    lfp_area2: np.ndarray,
    fs: Optional[float] = None,
    sampling_rate: Optional[float] = None,
    freq_bands_hz: Union[Dict[str, Tuple[float, float]], str, None] = Default(None),
    device: str = 'cpu',
    rng: RNGLike = DEFAULT_SEED,
    n_surrogates: int = 50,
    n_jobs: int = 1,
    nperseg: Optional[int] = None,
    noverlap: Optional[int] = None,
    *,
    freq_bands: Union[Dict[str, Tuple[float, float]], str, None] = Default(None),
) -> Dict:
    """
    Compute frequency-resolved coherence between two LFP signals.

    Coherence quantifies phase synchronization between areas across frequencies.
    High coherence = strong coupling; low coherence = weak coupling.

    The per-band significance test compares the observed band-mean coherence against a
    null built by **circularly shifting** ``lfp_area2`` by a random offset. The shift
    preserves each signal's autocorrelation and amplitude spectrum and destroys only the
    *relative* alignment of the two series, which is the quantity under test. Earlier
    docs called this phase randomization; that is a different null hypothesis.

    Raises:
        TypeError: If ``rng`` is not an int, a ``numpy.random.Generator``, or ``None``.
        ValueError: if the segmentation yields fewer than
            ``MIN_IDENTIFIABLE_SEGMENTS`` (2) Welch segments. With one segment the
            cross-spectrum is the exact geometric mean of the auto-spectra, so
            coherence is 1.0 everywhere by algebra and the estimator is
            non-identifiable. Surrogate testing does not rescue this: the surrogates
            saturate at 1.0 as well.

    Args:
        lfp_area1: Time series from area 1
        lfp_area2: Time series from area 2
        fs: Sampling frequency in Hz (canonical).
        sampling_rate: Supported alias for `fs` in Hz.
        freq_bands_hz: Required. A {'band_name': (freq_min, freq_max)} dict, or
                   'canonical' for CANONICAL_BANDS (theta 4-8, alpha 8-14, beta 14-30,
                   low_gamma 30-50, high_gamma 50-80). The bands decide every
                   band_coherence and p-value, so the caller names them.
        device: 'cpu' or 'cuda' (GPU acceleration via CuPy). Resolved **once**, before
                any coherence is computed; see `device_used` in the returned dict.
        rng: Randomness for the surrogate shifts: an ``int`` seed, a
             ``numpy.random.Generator``, or ``None`` for fresh OS entropy. Defaults to
             ``DEFAULT_SEED`` (42), the seed this function has always used, so
             ``inspect.signature`` and ``help()`` report the stream a bare call draws.
             INTENTIONAL BREAK (0.2.6): the default was spelled ``None`` and resolved to
             ``SeedSequence(42)`` in the body. A bare call is unchanged --
             ``default_rng(42)`` and ``default_rng(SeedSequence(42))`` are the same
             stream -- but an explicit ``rng=None`` now means what it means everywhere
             else in this package and in NumPy: fresh entropy per call, where it
             previously returned seed 42's surrogates. A ``Generator`` gives up one
             draw, a child seed the surrogates run on and ``surrogate_seed_entropy``
             records. INTENTIONAL BREAK (0.2.10): a ``Generator`` was drawn from in
             place and recorded ``None``, so the result alone could not reproduce its
             p-values; the same ``Generator`` state now gives different shifts.
        n_surrogates: Number of circular-shift surrogates per band (default 50).
                      Sets the resolution of the test: with the (count + 1) / (n + 1)
                      estimator the smallest attainable p-value is
                      ``1 / (n_surrogates + 1)``, so 1/51 = 0.0196 at the default. To
                      reject at a smaller alpha, raise this; the cost is linear.
        n_jobs: CPU workers for the surrogate spectra. Default 1 (serial); -1 uses every
                core. Results are identical for any n_jobs. Worth raising only when the
                surrogates take more than about a second in total, since the process
                pool costs a few seconds to start.
        nperseg: Welch segment length in samples. Default ``min(max(N // 8, 8), 4096)``,
                 which yields ``1 + (N - nperseg) // (nperseg - noverlap)`` segments: 14 or 15
                 for 1024 <= N <= 32768.
                 INTENTIONAL BREAK (0.2.4): the previous default ``min(N, 4096)`` put
                 every input up to ~8192 samples into a single segment, where
                 magnitude-squared coherence is identically 1.0 for ANY two signals --
                 independent Gaussian traces reported perfect coherence. The default was
                 re-chosen by comparing candidate segment lengths on independent and
                 known-coupled synthetic signals across N from 1024 to 60000; ``N // 8``
                 separated coupled from null better than ``N // 4`` at every length
                 tested, and a fixed length cannot serve short and long traces at once.
                 Frequency resolution is ``fs / nperseg``, so a band narrower than that
                 resolves to no bins and is omitted from the band outputs.
        noverlap: Samples of overlap between segments. Default ``nperseg // 2``. Must
                  satisfy ``0 <= noverlap < nperseg``.
        freq_bands: Deprecated alias for ``freq_bands_hz`` (in Hz).

    Returns:
        Dict with:
        - coherence_spectrum: Coherence at each frequency
        - frequencies: Frequency bins
        - band_coherence: {band_name: mean_coherence, ...}
        - band_significance: {band_name: p_value, ...}. Every band is tested against
          the SAME set of surrogate signals, so these p-values are dependent by
          construction. Use a max-statistic or cluster correction across bands; a
          correction assuming independence is invalid here.
        - peak_coherence_freq: Frequency with highest coherence (Hz)
        - peak_coherence_value: Coherence at that frequency
        - nperseg, noverlap: the segmentation actually used
        - n_segments_used: Welch segments averaged, K. The null expectation of
          coherence is approximately 1/K (measured 1.00-1.06 x 1/K at 50% overlap,
          the excess growing with K because overlapping segments are correlated), so
          K is required to interpret any coherence value this function returns.
        - device_used: 'cpu' or 'cuda' -- the estimator that produced *every* value
          here, observed and surrogate alike
        - n_surrogates_used: Surrogates actually drawn per band
        - p_value_floor: Smallest p-value this call could return,
          1 / (n_surrogates_used + 1). A p-value at the floor means "not resolvable
          with this many surrogates".
        - surrogate_seed_entropy: The entropy the surrogate generator was built from --
          42 for a bare call, the seed you passed for an int `rng`, the fresh OS
          entropy actually drawn for `rng=None`, and the child seed drawn from a
          `Generator`. Passing it back as `rng` reproduces the surrogates.

        ``surrogate_scheme`` is ``'circular_shift'``.

        When either trace is constant (every sample equal, all-zero included),
        `coherence_spectrum`, every `band_coherence` and `band_significance` entry and
        `peak_coherence_value` are NaN, and `peak_coherence_freq` is NaN: coherence with a
        channel that does not vary is undefined. The test is exact equality; a trace that
        varies only at rounding level is estimated, and its value is set by that residue.

    Example:
        >>> coh = cross_area_coherence(v1_lfp, pfc_lfp, fs=1000.0, freq_bands_hz='canonical')
        >>> print(f"Alpha coherence: {coh['band_coherence']['alpha']:.3f}")
        >>> print(f"p >= {coh['p_value_floor']:.4f} by construction")

    References:
        Welch, P. D. (1967). The use of fast Fourier transform for the estimation of power
        spectra. IEEE Trans. Audio Electroacoust. doi:10.1109/TAU.1967.1161901
        -- the spectrum as the average of windowed periodograms over overlapping segments.
    """
    fs = _resolve_fs(fs, sampling_rate, "cross_area_coherence")
    freq_bands = resolve_unit_alias(
        freq_bands_hz,
        freq_bands,
        canonical_name="freq_bands_hz",
        alias_name="freq_bands",
        func_name="cross_area_coherence",
    )
    # INTENTIONAL BREAK (0.1.4). None used to mean CANONICAL_BANDS, so the band
    # taxonomy -- which decides every band_coherence and p-value -- was chosen for the
    # caller. The caller now names it, as phase_slope_index already requires.
    if freq_bands is None:
        raise ValueError(
            "cross_area_coherence needs freq_bands: a {name: (fmin, fmax)} dict, or "
            "'canonical' for CANONICAL_BANDS"
        )
    if isinstance(freq_bands, str):
        if freq_bands != "canonical":
            raise ValueError(f"freq_bands string must be 'canonical'; got {freq_bands!r}")
        freq_bands = dict(CANONICAL_BANDS)

    if n_surrogates < 1:
        raise ValueError(f"n_surrogates must be >= 1, got {n_surrogates}")

    # INTENTIONAL BREAK (0.1.3). This function used to drop the surrogate count from 50
    # to 10 whenever len(lfp) > 50000, making the p-value floor a function of input
    # length: 1/51 = 0.0196 for short signals, 1/11 = 0.0909 for long ones. At 1 kHz
    # that threshold is 50 s of data, so a caller testing at alpha = 0.05 could not
    # reject on a long recording, and the return value said nothing. The count is now
    # uniform and the floor it implies is reported. Pass n_surrogates=10 for the old
    # cost.
    # The seed is in the signature, not here: `inspect.signature` reports the stream a
    # bare call draws. It is resolved after the device (below), so an invalid device leaves
    # a caller's Generator untouched.

    result = {
        'coherence_spectrum': np.array([]),
        'frequencies': np.array([]),
        'band_coherence': {},
        'band_significance': {},
        'peak_coherence_freq': 0.0,
        'peak_coherence_value': 0.0,
        'device_used': 'cpu',
        'nperseg': None,
        'noverlap': None,
        'n_segments_used': 0,
        'n_surrogates_used': int(n_surrogates),
        'p_value_floor': 1.0 / (int(n_surrogates) + 1),
        'surrogate_seed_entropy': None,
        'surrogate_scheme': 'circular_shift',
    }

    lfp_area1 = np.asarray(lfp_area1)
    lfp_area2 = np.asarray(lfp_area2)
    for name, trace in (("lfp_area1", lfp_area1), ("lfp_area2", lfp_area2)):
        if trace.ndim != 1:
            raise ValueError(
                f"{name} must be a 1-D time series, got shape {trace.shape}. This function "
                "compares two traces; to work channel-by-channel, call it per channel pair. "
                "A 2-D array was previously accepted and then indexed as if it were 1-D, "
                "which set nperseg to the channel count and took argmax over the flattened "
                "array."
            )
    # Non-finite input made every band coherence NaN and every surrogate comparison
    # False, so `band_significance` came out at its floor, 1/(n_surrogates+1), for every
    # band at once -- maximal significance from a statistic that does not exist. `wpli`
    # and `imaginary_coherency` already refuse the same input.
    _require_finite_nonempty_pair(lfp_area1, lfp_area2, "cross_area_coherence")
    if len(lfp_area1) != len(lfp_area2):
        # INTENTIONAL BREAK (0.2.4). This logged a warning and returned a dict of zeros,
        # which is indistinguishable from a measured coherence of zero: peak_coherence_
        # value was 0.0, no key marked the result as absent, and the log line is invisible
        # unless the caller configured logging. Coherence is defined only for paired
        # samples, so unequal lengths are malformed input, not a zero-coupling result.
        raise ValueError(
            f"lfp_area1 and lfp_area2 must have the same length, got "
            f"{len(lfp_area1)} and {len(lfp_area2)}. Coherence is defined only between "
            "paired samples; truncating or padding to a common length is the caller's "
            "decision, not this function's."
        )

    n_samples = int(len(lfp_area1))
    if nperseg is None:
        nperseg = min(max(n_samples // 8, MIN_COHERENCE_NPERSEG), 4096)
    nperseg = int(nperseg)
    if nperseg < 2:
        raise ValueError(f"nperseg must be >= 2, got {nperseg}")
    if noverlap is None:
        noverlap = nperseg // 2
    noverlap = int(noverlap)
    if not (0 <= noverlap < nperseg):
        raise ValueError(
            f"noverlap must satisfy 0 <= noverlap < nperseg, got noverlap={noverlap} "
            f"with nperseg={nperseg}"
        )

    n_segments = welch_segment_count(n_samples, nperseg, noverlap)
    if n_segments < MIN_IDENTIFIABLE_SEGMENTS:
        raise ValueError(
            f"coherence is not identifiable from {n_segments} Welch segment(s): "
            f"{n_samples} samples with nperseg={nperseg}, noverlap={noverlap}. "
            "With a single segment the cross-spectrum is the exact geometric mean of "
            "the auto-spectra, so magnitude-squared coherence is identically 1.0 at "
            "every frequency for ANY two signals, coupled or independent. Supply a "
            f"smaller nperseg (<= {max(2, (n_samples + noverlap) // 2)} keeps at least "
            f"{MIN_IDENTIFIABLE_SEGMENTS} segments here), a smaller noverlap, or a "
            "longer recording."
        )
    result['nperseg'] = nperseg
    result['noverlap'] = noverlap
    result['n_segments_used'] = n_segments

    def _coherence_cpu(x: np.ndarray, y: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        return signal.coherence(x, y, fs=fs, nperseg=nperseg, noverlap=noverlap)

    def _coherence_gpu(x: np.ndarray, y: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        frequencies, psd_x, psd_y, csd_xy = _welch_csd_gpu(x, y, fs, nperseg, noverlap)
        denom = psd_x * psd_y
        coherency = np.zeros_like(csd_xy, dtype=float)
        nonzero = denom > 0
        coherency[nonzero] = np.abs(csd_xy[nonzero]) ** 2 / denom[nonzero]
        return frequencies, coherency

    def _compute_all(estimator) -> Dict:
        """Observed statistic and the entire null, from ONE estimator.

        This used to say the two paths differ -- that scipy detrends each segment and
        uses a periodic Hann window "while `_welch_csd_gpu` uses a symmetric `hanning`
        and no detrend". That has not been true since the CUDA path was rewritten to
        match scipy: it builds the same periodic Hann and detrends by default, and
        measured on an RTX A4000 the two agree to 1.7e-16 relative on `psd_x` and
        3.6e-16 on the cross spectrum.

        The rule stands for the reason that does not depend on that: a null and the
        observed statistic it calibrates must come from the same estimator, because any
        difference between them is read as signal. Passing one estimator through, rather
        than choosing per call, is what makes that structural instead of incidental.
        """
        out = {'band_coherence': {}, 'band_significance': {}}
        frequencies, coherency = estimator(lfp_area1, lfp_area2)
        out['frequencies'] = frequencies
        out['coherence_spectrum'] = coherency

        peak_idx = int(np.argmax(coherency))
        out['peak_coherence_freq'] = float(frequencies[peak_idx])
        out['peak_coherence_value'] = float(coherency[peak_idx])

        # One surrogate spectrum per shift, computed once and reused across bands.
        #
        # This preserves the null's cross-band dependence structure. The old code built
        # the generator inside the band loop, so every band drew the identical shift
        # sequence and the surrogate *signals* were already shared; it just recomputed
        # each spectrum from scratch per band, spending n_surrogates x n_bands estimator
        # calls on n_surrogates distinct spectra.
        #
        # Sharing surrogates across bands is what makes a max-statistic or cluster
        # correction valid. The per-band p-values are therefore dependent, which the
        # docstring states, since a Bonferroni over them would be invalid.
        surrogate_spectra = parallel_map(
            lambda shift: estimator(lfp_area1, np.roll(lfp_area2, int(shift)))[1],
            list(shifts),
            n_jobs=1 if device_requested_cuda else n_jobs,
        )

        for band_name, (fmin, fmax) in freq_bands.items():
            mask = (frequencies >= fmin) & (frequencies <= fmax)
            if not np.any(mask):
                continue
            mean_coh_val = float(np.mean(coherency[mask]))
            out['band_coherence'][band_name] = mean_coh_val

            surrogate_cohs = np.array([
                float(np.mean(spectrum[mask])) if len(spectrum) > 0 else 0.0
                for spectrum in surrogate_spectra
            ])
            k = _count_at_least_as_extreme(surrogate_cohs, mean_coh_val, "greater")
            p_val = (k + 1) / (int(n_surrogates) + 1)
            out['band_significance'][band_name] = float(p_val)

        return out

    # Resolve the device ONCE. The GPU path used to be attempted inside the surrogate
    # loop behind a per-iteration `except Exception`, so an intermittent failure (OOM
    # under memory pressure) silently produced a null mixing two estimators, with
    # nothing logged and nothing in the result. A GPU failure now discards the partial
    # work and recomputes everything, observed value included, on the CPU, so the
    # returned values share one estimator, named in `device_used`.
    device_used = resolve_device(device, context='cross_area_coherence', prefer='cupy')
    rng, result['surrogate_seed_entropy'] = recorded_rng(rng, "cross_area_coherence")

    # The shifts are drawn once, after the device resolves (an invalid device leaves a
    # caller's generator untouched) and before any device attempt. Drawn inside
    # `_compute_all`, a CUDA failure part-way through the null left `rng` advanced, so the
    # CPU recompute drew different shifts and p differed from a CPU run under the same seed.
    low_val, high_val = 1, len(lfp_area2) - 1
    shifts = (
        rng.integers(low_val, high_val, size=int(n_surrogates))
        if low_val < high_val
        else np.zeros(int(n_surrogates), dtype=int)
    )
    if _is_constant(lfp_area1) or _is_constant(lfp_area2):
        # Mean removal leaves rounding residue in a constant trace's segments, and the
        # ratio turned it into a coherence (about 0.05 on the CPU, 0.0 on CUDA).
        frequencies = np.fft.rfftfreq(nperseg, 1.0 / fs)
        result.update(
            frequencies=frequencies,
            coherence_spectrum=np.full(len(frequencies), np.nan),
            peak_coherence_freq=float('nan'),
            peak_coherence_value=float('nan'),
        )
        for band_name, (fmin, fmax) in freq_bands.items():
            if np.any((frequencies >= fmin) & (frequencies <= fmax)):
                result['band_coherence'][band_name] = float('nan')
                result['band_significance'][band_name] = float('nan')
        result['device_used'] = device_used
        return result

    # CPU workers are pointless once the estimator is on the GPU: each process would
    # build its own CUDA context, competing for the same device.
    device_requested_cuda = device_used == CUDA
    if device_used == CUDA:
        try:
            computed = _compute_all(_coherence_gpu)
        except Exception as exc:
            warn_device_fallback('cross_area_coherence', exc)
            log.warning("GPU coherence failed: %s. Falling back to CPU wholesale.", exc)
            device_used = 'cpu'
            computed = _cross_area_coherence_cpu_dispatch(lfp_area1, lfp_area2, fs, nperseg, noverlap, shifts, freq_bands, n_surrogates, n_jobs, _compute_all, _coherence_cpu)
    else:
        computed = _cross_area_coherence_cpu_dispatch(lfp_area1, lfp_area2, fs, nperseg, noverlap, shifts, freq_bands, n_surrogates, n_jobs, _compute_all, _coherence_cpu)

    result.update(computed)
    result['device_used'] = device_used
    return result


def partial_coherence(
    X,
    Y,
    Z,
    *,
    fs: float,
    freq_bands_hz=Default(REQUIRED),
    freq_bands=Default(REQUIRED),
    nperseg: Optional[int] = None,
    noverlap: Optional[int] = None,
    n_surrogates: int = 50,
    rng: RNGLike = DEFAULT_SEED,
    n_jobs: int = 1,
) -> Dict:
    """
    Partial coherence of X and Y given one conditioning signal Z (Dahlhaus, 2000).

    The estimand is ``|G_xy|^2 / (G_xx G_yy)`` per frequency, with ``G = S^-1`` and ``S`` the 3 x 3
    Welch cross-spectral matrix of X, Y and Z on the same segments. It is the magnitude-squared
    coherence of X and Y with the linear contribution of Z removed, dimensionless in [0, 1]. The
    spectrum is ``coherence_spectrum``, and ``band_coherence`` is its band mean. ``unconditioned_band_coherence``
    is the ordinary coherence of X and Y on the same segments, so a caller sees what conditioning removed.

    The null shifts Y alone, circularly, by one offset per surrogate, with X and Z held fixed. That
    destroys the X-Y alignment and keeps Z. ``band_significance`` is ``(count + 1) / (n_surrogates + 1)``,
    with ``count`` the shifts whose band mean reaches the observed one. The bands share the shifts, so their
    p-values are dependent. Each conditioning signal costs one degree of freedom, so the partial value has a
    larger null bias than the ordinary coherence over the same segments: test it against
    ``band_significance``, not against ``unconditioned_band_coherence``.

    Args:
        X, Y: 1-D time series of equal length
        Z: 1-D conditioning signal of the same length
        fs: sampling rate in Hz
        freq_bands_hz: required. A ``{name: (fmin, fmax)}`` dict, or ``'canonical'``, as in
            :func:`cross_area_coherence`.
        freq_bands: Deprecated alias for ``freq_bands_hz`` (in Hz).
        nperseg, noverlap: Welch segment length and overlap, with the defaults of
            :func:`cross_area_coherence`
        n_surrogates: circular-shift surrogates per band (default 50); the smallest attainable p is
            ``1 / (n_surrogates + 1)``
        rng: randomness of the shifts, as in :func:`cross_area_coherence`
        n_jobs: CPU workers for the surrogate spectra; results do not depend on it

    Raises:
        TypeError: If ``freq_bands_hz`` (and its alias ``freq_bands``) is omitted, or ``rng``
            is not an int, a ``numpy.random.Generator``, or ``None``.
        ValueError: X, Y or Z not 1-D; unequal lengths; empty or non-finite input; ``freq_bands`` None;
            ``n_surrogates < 1``; ``nperseg`` or ``noverlap`` out of range; fewer than three Welch segments;
            or a cross-spectral matrix singular at some frequency, the message naming that frequency.
            A constant X, Y or Z gives NaN values, as a constant trace does for :func:`cross_area_coherence`.

    Random draws: the shifts come from the generator built from ``rng``, drawn once and reused for every
    band. ``surrogate_seed_entropy`` reproduces them.

    Returns:
        Dict with ``coherence_spectrum``, ``frequencies``, ``band_coherence``, ``band_significance``,
        ``peak_coherence_freq``, ``peak_coherence_value``, ``nperseg``, ``noverlap``, ``n_segments_used``,
        ``device_used`` (``'cpu'``), ``n_surrogates_used``, ``p_value_floor``, ``surrogate_seed_entropy``,
        ``surrogate_scheme`` (``'circular_shift'``),
        ``conditioned_on`` (``{'n_signals': 1}``) and ``unconditioned_band_coherence``. The spectral and
        band keys hold the partial values.

    References:
        Dahlhaus, R. (2000). Graphical interaction models for multivariate time series. Metrika 51,
        157-172. doi:10.1007/s001840000055 -- the partial coherence from the inverse of the cross-spectral
        matrix.
    """
    fs = _resolve_fs(fs, None, "partial_coherence")
    freq_bands = resolve_unit_alias(
        freq_bands_hz,
        freq_bands,
        canonical_name="freq_bands_hz",
        alias_name="freq_bands",
        func_name="partial_coherence",
    )
    if freq_bands is None:
        raise ValueError(
            "partial_coherence needs freq_bands: a {name: (fmin, fmax)} dict, or "
            "'canonical' for CANONICAL_BANDS"
        )
    if isinstance(freq_bands, str):
        if freq_bands != "canonical":
            raise ValueError(f"freq_bands string must be 'canonical'; got {freq_bands!r}")
        freq_bands = dict(CANONICAL_BANDS)
    if n_surrogates < 1:
        raise ValueError(f"n_surrogates must be >= 1, got {n_surrogates}")

    x, y, z = np.asarray(X), np.asarray(Y), np.asarray(Z)
    _require_1d_traces("partial_coherence", X=x, Y=y, Z=z)
    _require_finite_nonempty_pair(x, y, "partial_coherence")
    _require_finite_nonempty_pair(x, z, "partial_coherence")
    _require_equal_lengths(x, y, "partial_coherence")
    _require_equal_lengths(x, z, "partial_coherence")

    n_samples = int(len(x))
    nperseg, noverlap = _resolve_segment_params(n_samples, nperseg, noverlap, default_max=4096)
    n_segments = _require_identifiable_segmentation(
        n_samples, nperseg, noverlap, "partial_coherence", "the 3-channel cross-spectral matrix",
        min_segments=3,
    )
    rng, seed_entropy = recorded_rng(rng, "partial_coherence")

    frequencies = np.fft.rfftfreq(nperseg, 1.0 / fs)
    if _is_constant(x) or _is_constant(y) or _is_constant(z):
        undefined = {
            name: float('nan') for name, (fmin, fmax) in freq_bands.items()
            if np.any((frequencies >= fmin) & (frequencies <= fmax))
        }
        return {
            'coherence_spectrum': np.full(len(frequencies), np.nan),
            'frequencies': frequencies,
            'band_coherence': dict(undefined),
            'band_significance': dict(undefined),
            'peak_coherence_freq': float('nan'),
            'peak_coherence_value': float('nan'),
            'nperseg': nperseg,
            'noverlap': noverlap,
            'n_segments_used': n_segments,
            'device_used': 'cpu',
            'n_surrogates_used': int(n_surrogates),
            'p_value_floor': 1.0 / (int(n_surrogates) + 1),
            'surrogate_seed_entropy': seed_entropy,
            'surrogate_scheme': 'circular_shift',
            'conditioned_on': {'n_signals': 1},
            'unconditioned_band_coherence': dict(undefined),
        }

    freqs, X_seg, weights = _segment_rfft_cpu(x, fs, nperseg, noverlap)
    _, Z_seg, _ = _segment_rfft_cpu(z, fs, nperseg, noverlap)
    inv_nseg_w = weights / X_seg.shape[-2]
    X_conj = np.conj(X_seg)
    S_xx = _auto_spectrum_from_rfft(X_seg, weights)
    S_zz = _auto_spectrum_from_rfft(Z_seg, weights)
    S_xz = np.einsum("sf,sf->f", X_conj, Z_seg) * inv_nseg_w
    S_xz_conj = np.conj(S_xz)
    win = signal.get_window("hann", nperseg)
    step = nperseg - noverlap
    y_arr = np.asarray(y, dtype=np.float64)
    n_freqs = len(freqs)
    masks = {
        name: (freqs >= fmin) & (freqs <= fmax)
        for name, (fmin, fmax) in freq_bands.items()
    }
    masks = {name: mask for name, mask in masks.items() if np.any(mask)}
    in_band_mask = np.logical_or.reduce(list(masks.values())) if masks else None
    seg_buf_shape = (n_segments, nperseg)
    shared_buf = np.empty(seg_buf_shape, dtype=np.float64)

    def _partial_from_y(y_trace: np.ndarray, seg_buf: Optional[np.ndarray] = None):
        y_segs = np.lib.stride_tricks.sliding_window_view(y_trace, nperseg)[::step]
        buf = seg_buf if seg_buf is not None else np.empty(seg_buf_shape, dtype=np.float64)
        np.subtract(y_segs, y_segs.mean(axis=-1, keepdims=True), out=buf)
        buf *= win
        Y_seg = sp_fft.rfft(buf, axis=-1, overwrite_x=True)
        S_yy = np.sum(Y_seg.real ** 2 + Y_seg.imag ** 2, axis=-2) * inv_nseg_w
        S_xy = np.einsum("sf,sf->f", X_conj, Y_seg) * inv_nseg_w
        S_yz = np.einsum("sf,sf->f", np.conj(Y_seg), Z_seg) * inv_nseg_w
        matrix = np.empty((n_freqs, 3, 3), dtype=complex)
        matrix[:, 0, 0] = S_xx
        matrix[:, 1, 1] = S_yy
        matrix[:, 2, 2] = S_zz
        matrix[:, 0, 1] = S_xy
        matrix[:, 1, 0] = np.conj(S_xy)
        matrix[:, 0, 2] = S_xz
        matrix[:, 2, 0] = S_xz_conj
        matrix[:, 1, 2] = S_yz
        matrix[:, 2, 1] = np.conj(S_yz)
        return _partial_coherence_from_matrix(matrix, freqs, check_mask=in_band_mask), S_yy, S_xy

    frequencies = freqs
    spectrum, S_yy_obs, S_xy_obs = _partial_from_y(y_arr, shared_buf)
    denom_obs = S_xx * S_yy_obs
    unconditioned_spectrum = np.zeros(n_freqs, dtype=float)
    nz_obs = denom_obs > 0
    unconditioned_spectrum[nz_obs] = np.abs(S_xy_obs[nz_obs]) ** 2 / denom_obs[nz_obs]
    observed = {name: float(np.mean(spectrum[mask])) for name, mask in masks.items()}
    unconditioned = {name: float(np.mean(unconditioned_spectrum[mask])) for name, mask in masks.items()}

    low_val, high_val = 1, len(y_arr) - 1
    shifts = (
        rng.integers(low_val, high_val, size=int(n_surrogates))
        if low_val < high_val
        else np.zeros(int(n_surrogates), dtype=int)
    )
    buf_for_worker = shared_buf if n_jobs == 1 else None
    null_spectra = parallel_map(
        lambda shift: _partial_from_y(np.roll(y_arr, int(shift)), buf_for_worker)[0],
        list(shifts),
        n_jobs=n_jobs,
    )
    significance = {}
    for name, mask in masks.items():
        null_band = np.array([float(np.mean(s[mask])) for s in null_spectra])
        k = _count_at_least_as_extreme(null_band, observed[name], "greater")
        significance[name] = float((k + 1) / (int(n_surrogates) + 1))

    finite_spec = np.isfinite(spectrum)
    if np.any(finite_spec):
        peak_idx = int(np.nanargmax(spectrum))
        peak_freq = float(frequencies[peak_idx])
        peak_val = float(spectrum[peak_idx])
    else:
        peak_freq = float('nan')
        peak_val = float('nan')
    return {
        'coherence_spectrum': spectrum,
        'frequencies': frequencies,
        'band_coherence': observed,
        'band_significance': significance,
        'peak_coherence_freq': peak_freq,
        'peak_coherence_value': peak_val,
        'nperseg': nperseg,
        'noverlap': noverlap,
        'n_segments_used': n_segments,
        'device_used': 'cpu',
        'n_surrogates_used': int(n_surrogates),
        'p_value_floor': 1.0 / (int(n_surrogates) + 1),
        'surrogate_seed_entropy': seed_entropy,
        'surrogate_scheme': 'circular_shift',
        'conditioned_on': {'n_signals': 1},
        'unconditioned_band_coherence': unconditioned,
    }


def coherence_bias_floor(
    signals,
    *,
    fs: float,
    freq_bands_hz=Default(REQUIRED),
    freq_bands=Default(REQUIRED),
    pairing: str = "random_pairs",
    n_draws: int = 200,
    rng: RNGLike = Default(0),
    nperseg: Optional[int] = None,
    noverlap: Optional[int] = None,
) -> Dict:
    """
    The coherence that randomly paired epochs produce: the bias floor of a finite epoch count.

    ``signals`` is ``(n_sites, n_epochs, n_times)``. For each unordered pair of sites (a, b) and each
    draw, a uniform derangement pi of the epochs pairs epoch i of site a with epoch pi(i) of site b, so no
    epoch meets its own partner. The coherence of a pair is the pooled estimate of
    :func:`cross_area_coherence`, over every paired epoch and segment, averaged over each band.
    ``pair_means`` holds each pair's mean over the draws. ``floor_per_band`` holds, per band, the maximum of
    those means over the site pairs.

    The estimand is the coherence an uncoupled pair reaches by bias alone at this epoch count, a
    dimensionless magnitude in [0, 1]. The floor estimates that bias. An aligned coherence above it is not a
    significance test: with few site pairs the maximum sits near the null mean, so a threshold needs the
    maximum over many site pairs. The floor is for coherence; no Granger floor is built here.

    Args:
        signals: finite samples, shaped ``(n_sites, n_epochs, n_times)``
        fs: sampling rate in Hz
        freq_bands_hz: required. A ``{name: (fmin, fmax)}`` dict, or ``'canonical'``.
        freq_bands: Deprecated alias for ``freq_bands_hz`` (in Hz).
        pairing: ``'random_pairs'``, the only scheme built; any other value is refused
        n_draws: derangements per site pair (default 200)
        rng: randomness of the derangements; ``Default(0)`` draws the stream of seed 0
        nperseg, noverlap: Welch segmentation, with the defaults of :func:`cross_area_coherence`

    Raises:
        TypeError: If ``freq_bands_hz`` (and its alias ``freq_bands``) is omitted, or ``rng``
            is not an int, a ``numpy.random.Generator``, or ``None``.
        ValueError: ``signals`` not 3-D; fewer than 2 sites; fewer than 2 epochs; non-finite samples;
            ``freq_bands`` None; ``pairing`` other than ``'random_pairs'``; ``n_draws < 1``; ``nperseg`` or
            ``noverlap`` out of range; or fewer than 2 segments over all epochs. A band with no grid point is
            omitted from ``floor_per_band``.

    Random draws: derangements come from one generator built from ``rng``, in site-pair order, then draw
    order. ``surrogate_seed_entropy`` reproduces the floor. ``exchangeability_scheme`` names the scheme.

    Returns:
        Dict with ``floor_per_band``, ``pair_means`` (keys ``"(a, b)"``), ``n_draws``, ``pairing``,
        ``max_over_pairs`` (True), ``surrogate_seed_entropy``, ``fs``, ``freq_bands``, ``n_segments_used``
        (epochs times segments) and ``exchangeability_scheme`` (``"random_epoch_pairing_max_over_site_pairs"``).

    References:
        Maris, E., Schoffelen, J.-M., & Fries, P. (2007). Nonparametric statistical testing of coherence
        differences. J. Neurosci. Methods 163, 161-175. doi:10.1016/j.jneumeth.2007.02.011 -- the coherence
        of trials paired across epochs as a null for the bias of the observed coherence.
    """
    fs = _resolve_fs(fs, None, "coherence_bias_floor")
    freq_bands = resolve_unit_alias(
        freq_bands_hz,
        freq_bands,
        canonical_name="freq_bands_hz",
        alias_name="freq_bands",
        func_name="coherence_bias_floor",
    )
    if isinstance(rng, Default):
        rng = rng.value
    if freq_bands is None:
        raise ValueError(
            "coherence_bias_floor needs freq_bands: a {name: (fmin, fmax)} dict, or "
            "'canonical' for CANONICAL_BANDS"
        )
    if isinstance(freq_bands, str):
        if freq_bands != "canonical":
            raise ValueError(f"freq_bands string must be 'canonical'; got {freq_bands!r}")
        freq_bands = dict(CANONICAL_BANDS)
    if pairing != "random_pairs":
        raise ValueError(f"pairing must be 'random_pairs', the only scheme built; got {pairing!r}")
    if int(n_draws) < 1:
        raise ValueError(f"n_draws must be >= 1, got {n_draws}")

    arr = np.asarray(signals, dtype=float)
    if arr.ndim != 3:
        raise ValueError(
            "coherence_bias_floor needs signals shaped (n_sites, n_epochs, n_times); "
            f"got shape {arr.shape}"
        )
    n_sites, n_epochs, n_times = arr.shape
    if n_sites < 2:
        raise ValueError(f"coherence_bias_floor needs at least 2 sites; got {n_sites}")
    if n_epochs < 2:
        raise ValueError(f"coherence_bias_floor needs at least 2 epochs to pair; got {n_epochs}")
    if not np.all(np.isfinite(arr)):
        raise ValueError("coherence_bias_floor: signals must be finite; repair NaN or Inf samples first.")

    if nperseg is None:
        nperseg = min(max(n_times // 8, MIN_COHERENCE_NPERSEG), 4096)
    nperseg = int(nperseg)
    if nperseg < 2:
        raise ValueError(f"nperseg must be >= 2, got {nperseg}")
    if noverlap is None:
        noverlap = nperseg // 2
    noverlap = int(noverlap)
    if not (0 <= noverlap < nperseg):
        raise ValueError(
            f"noverlap must satisfy 0 <= noverlap < nperseg, got noverlap={noverlap} "
            f"with nperseg={nperseg}"
        )
    n_segments = welch_segment_count(n_times, nperseg, noverlap)
    if n_epochs * n_segments < MIN_IDENTIFIABLE_SEGMENTS:
        raise ValueError(
            f"coherence is not identifiable from {n_epochs * n_segments} Welch segment(s): "
            f"{n_epochs} epochs of {n_times} samples with nperseg={nperseg}, noverlap={noverlap}. "
            "Supply a smaller nperseg or a longer record."
        )
    rng, seed_entropy = recorded_rng(rng, "coherence_bias_floor")

    draws = int(n_draws)
    frequencies, X_all, weights = _segment_rfft_cpu(arr, fs, nperseg, noverlap)
    P_site = np.mean(_auto_spectrum_from_rfft(X_all, weights), axis=1)
    n_seg = X_all.shape[2]
    epoch_idx = np.arange(n_epochs)
    masks = {
        name: (frequencies >= fmin) & (frequencies <= fmax)
        for name, (fmin, fmax) in freq_bands.items()
    }
    masks = {name: mask for name, mask in masks.items() if np.any(mask)}
    pairs = [(a, b) for a in range(n_sites) for b in range(a + 1, n_sites)]
    pair_means = {}
    for a, b in pairs:
        denom = P_site[a] * P_site[b]
        coherence = np.empty((draws, nperseg // 2 + 1))
        if n_epochs <= 128:
            C_ab = np.einsum("isf,jsf->ijf", np.conj(X_all[a]), X_all[b]) * (weights / n_seg)
            for d in range(draws):
                perm = _random_derangement(n_epochs, rng)
                mean_xy = np.mean(C_ab[epoch_idx, perm], axis=0)
                with np.errstate(divide="ignore", invalid="ignore"):
                    coherence[d] = np.abs(mean_xy) ** 2 / denom
        else:
            X_a_conj = np.conj(X_all[a])
            for d in range(draws):
                perm = _random_derangement(n_epochs, rng)
                mean_xy = np.mean(X_a_conj * X_all[b][perm], axis=(0, 1)) * weights
                with np.errstate(divide="ignore", invalid="ignore"):
                    coherence[d] = np.abs(mean_xy) ** 2 / denom
        pair_means[(a, b)] = {name: float(np.mean(coherence[:, mask])) for name, mask in masks.items()}
    floor_per_band = {
        name: float(np.max([pair_means[pair][name] for pair in pairs])) for name in masks
    }
    return {
        'floor_per_band': floor_per_band,
        'pair_means': {str(pair): pair_means[pair] for pair in pairs},
        'n_draws': draws,
        'pairing': pairing,
        'max_over_pairs': True,
        'surrogate_seed_entropy': seed_entropy,
        'fs': float(fs),
        'freq_bands': {name: tuple(bounds) for name, bounds in freq_bands.items()},
        'n_segments_used': n_epochs * n_segments,
        'exchangeability_scheme': 'random_epoch_pairing_max_over_site_pairs',
    }


def imaginary_coherency(
    x: np.ndarray,
    y: np.ndarray,
    fs: Optional[float] = None,
    sampling_rate: Optional[float] = None,
    freq_range_hz: Tuple[float, float] = Default((1.0, 90.0)),
    nperseg: Optional[int] = None,
    noverlap: Optional[int] = None,
    device: str = 'cpu',
    *,
    signal_class: Union[str, Tuple[str, str]] = _OMITTED,
    freq_range: Tuple[float, float] = Default((1.0, 90.0)),
) -> Dict[str, float]:
    """
    Imaginary part of coherency (Nolte et al. 2004) between two continuous signals.

    Volume conduction and shared-reference artifacts mix into both channels at
    zero lag, which drives the REAL part of coherency without any true circuit
    interaction. The imaginary part reduces sensitivity to zero-lag mixing by
    construction (a purely zero-lag-mixed pair has Im(Cxy) = 0 at every
    frequency; an estimate from finite data is 0 only in expectation), so it is the preferred estimator when the contribution of
    zero-lag volume conduction must be reduced.
    Callers are responsible for re-referencing (see ``bipolar_reference`` /
    ``laplacian_reference``) before calling this; imaginary coherency controls
    for zero-lag mixing but does not substitute for reducing it upstream.

    Args:
        x, y: 1D time series of equal length, same sampling rate, already
            re-referenced (bipolar or Laplacian) to reduce shared-reference mixing.
        fs: Sampling frequency in Hz (canonical).
        sampling_rate: Supported alias for `fs` in Hz.
        freq_range_hz: (min_freq, max_freq) in Hz to average coherency over.
        nperseg: Welch/CSD segment length; defaults to ``min(max(N // 8, 8), 1024)``,
            which keeps at least 2 segments so the ratio is identifiable.
        noverlap: defaults to nperseg // 2.
        device: 'cpu' or 'cuda' (CuPy). A GPU failure warns and recomputes on the CPU;
            ``device_used`` records which ran.
        signal_class: ``'spikes'`` or ``'lfp'`` for both traces, or a pair ``(class_1, class_2)``.
            A pair of different classes is refused, since spikes and LFP are never pooled.
            Omitted, the call warns ``FutureWarning``. It changes no number.
        freq_range: Deprecated alias for ``freq_range_hz`` (in Hz).

    Returns:
        dict with:
          - ``icoh_mean``: signed mean of Im(Cxy(f)) across the band (can partially
            cancel across frequencies -- the standard Nolte et al. quantity).
          - ``icoh_abs_mean``: mean of |Im(Cxy(f))| across the band (never cancels;
            use when only coupling strength, not sign, is of interest).
          - ``coh_mag_mean``: mean magnitude-squared coherence across the band, for
            comparison -- large gap between this and icoh indicates the raw
            coherence is dominated by zero-lag (volume-conduction-like) mixing.
          - ``n_freqs``: number of frequency bins averaged.
          - ``device_used``: 'cpu' or 'cuda', the device that computed the spectra.

        When `x` or `y` is constant, all-zero included, ``icoh_mean``, ``icoh_abs_mean``
        and ``coh_mag_mean`` are NaN: coherency with a channel that does not vary is
        undefined.

    Raises:
        ValueError: If `x` and `y` are empty, differ in length, contain NaN or Inf,
            yield fewer than 2 Welch segments, or `freq_range` selects no frequency bin.

    On synthetic data, a common zero-lag-mixed source drives coh_mag_mean up while
    icoh_mean stays near zero; a genuinely lagged shared source drives both up.

    Sign convention: the cross-spectrum is ``S_xy = E[X conj(Y)]``, the conjugate of what
    :func:`scipy.signal.csd` returns, so when `x` leads `y` the imaginary part is positive
    wherever the lag's phase is below pi. :func:`jnwb.phase_slope_index` follows the same
    convention: positive means `x` leads for both.

    References:
        Nolte, G., et al. (2004). Identifying true brain interaction from EEG data using the
        imaginary part of coherency. Clin. Neurophysiol. doi:10.1016/j.clinph.2004.04.029
        -- the imaginary part of coherency, which non-interacting sources mixed at zero lag
        leave at zero.
        Welch, P. D. (1967). The use of fast Fourier transform for the estimation of power
        spectra. IEEE Trans. Audio Electroacoust. doi:10.1109/TAU.1967.1161901
        -- the spectrum as the average of windowed periodograms over overlapping segments.
    """
    _check_signal_class("imaginary_coherency", signal_class, 2)
    fs = _resolve_fs(fs, sampling_rate, "imaginary_coherency")
    freq_range = resolve_unit_alias(
        freq_range_hz,
        freq_range,
        canonical_name="freq_range_hz",
        alias_name="freq_range",
        func_name="imaginary_coherency",
    )
    _require_1d_pair(x, y, "imaginary_coherency")
    x = np.asarray(x, dtype=float).ravel()
    y = np.asarray(y, dtype=float).ravel()
    _require_equal_lengths(x, y, "imaginary_coherency")
    _require_finite_nonempty_pair(x, y, "imaginary_coherency")
    flat = _is_constant(x) or _is_constant(y)
    n = len(x)

    if nperseg is None:
        nperseg = min(max(n // 8, MIN_COHERENCE_NPERSEG), 1024)
    if noverlap is None:
        noverlap = nperseg // 2
    _require_identifiable_segmentation(n, nperseg, noverlap, "imaginary_coherency", "coh_mag_mean")

    device = resolve_device(device, context="imaginary_coherency", prefer="cupy", stacklevel=3)
    if device == 'cuda':
        try:
            freqs, pxx, pyy, sxy = _welch_csd_gpu(x, y, fs, nperseg, noverlap)
        except Exception as e:
            warn_device_fallback("imaginary_coherency", e)
            device = 'cpu'
    if device != 'cuda':
        freqs, pxx, pyy, sxy = _csd_spectra_cpu(x, y, fs, nperseg, noverlap)
    # Both branches return scipy's orientation, E[conj(X) Y]. Its conjugate, E[X conj(Y)],
    # has a positive imaginary part when `x` leads -- the sign `phase_slope_index` reports.
    # Conjugation negates the imaginary part exactly and leaves every magnitude untouched.
    sxy = np.conj(sxy)

    mask = (freqs >= freq_range[0]) & (freqs <= freq_range[1])
    _require_band_bins(freqs, mask, freq_range, "imaginary_coherency")

    # Coherency is scale-invariant, so its guard must be too. An absolute floor of 1e-30 on
    # pxx*pyy is a statement about units: the product of two PSDs scales as the fourth power
    # of the signal amplitude, so a recording stored in a smaller unit walks into the clip
    # and the estimate collapses. Measured on a genuinely coherent pair, |icoh_mean| held at
    # 0.5144 down to a scale of 1e-6 and then fell to 0.000142 at 1e-8 and to zero below
    # that -- a fabricated zero produced by the choice of unit alone. A floor relative to
    # the band's own largest product scales with the data and leaves the ratio untouched.
    prod = pxx[mask] * pyy[mask]
    prod_scale = float(np.max(prod)) if prod.size else 0.0
    floor = np.finfo(float).tiny if prod_scale <= 0.0 else prod_scale * 1e-24
    denom = np.sqrt(np.clip(prod, floor, None))
    coherency = sxy[mask] / denom
    im_part = np.imag(coherency)
    coh_mag = np.abs(coherency) ** 2
    if flat:
        im_part = coh_mag = np.full(int(np.sum(mask)), np.nan)

    return {
        "icoh_mean": float(np.mean(im_part)),
        "icoh_abs_mean": float(np.mean(np.abs(im_part))),
        "coh_mag_mean": float(np.mean(coh_mag)),
        "n_freqs": int(np.sum(mask)),
        "device_used": device,
    }


def wpli(
    x: np.ndarray,
    y: np.ndarray,
    fs: Optional[float] = None,
    sampling_rate: Optional[float] = None,
    freq_range_hz: Tuple[float, float] = Default((1.0, 90.0)),
    nperseg: Optional[int] = None,
    noverlap: Optional[int] = None,
    device: str = "cpu",
    *,
    freq_range: Tuple[float, float] = Default((1.0, 90.0)),
    detrend: Optional[Union[str, bool]] = "constant",
) -> Dict[str, Any]:
    r"""Weighted Phase Lag Index (wPLI) between two continuous signals.

    wPLI (Vinck et al., 2011) evaluates the consistency of non-zero-phase-lag coupling
    between two signals by weighting phase leads and lags by the magnitude of the
    imaginary cross-spectrum across segments:

    .. math::
        \text{wPLI}(f) = \frac{|\sum_k \text{Im}(S_{xy, k}(f))|}{\sum_k |\text{Im}(S_{xy, k}(f))|}

    By weighting solely by the imaginary component of the cross-spectral density,
    wPLI reduces sensitivity specifically to zero-phase-lag coupling (such as
    instantaneous volume conduction or shared-reference contamination). It does not
    confer immunity to volume conduction, non-zero-lag common inputs, source mixing,
    or reference-induced phase structure.

    wPLI magnitude is strictly unsigned (:math:`\ge 0`) and measures coupling
    consistency, not directional propagation. To infer lead/lag directionality or
    delay, see :func:`jnwb.phase_slope_index` or :func:`jnwb.zflip`.

    Args:
        x, y: 1D time series of equal length.
        fs: Sampling frequency in Hz (canonical).
        sampling_rate: Supported alias for `fs` in Hz.
        freq_range_hz: `(min_freq, max_freq)` in Hz to average wPLI over.
        nperseg: Welch segment length; defaults to ``min(max(N // 8, 8), 256)``, which
            keeps at least 2 segments so the ratio is identifiable.
        noverlap: Welch segment overlap; defaults to `nperseg // 2`.
        device: `'cpu'` or `'cuda'` (CuPy). A CUDA failure recomputes on CPU and emits a
            RuntimeWarning.
        detrend: Per-segment detrending mode before computing cross-spectra: ``'constant'``
            (default), ``'linear'``, or ``None``/``False`` for no detrending.
        freq_range: Deprecated alias for ``freq_range_hz`` (in Hz).

    Returns:
        Dict with:
        - ``wpli``: Float average of standard wPLI across `freq_range`.
        - ``wpli_debiased_sq``: Float average of debiased squared wPLI across `freq_range`.
        - ``freqs``: 1D array of frequency bins.
        - ``wpli_spectrum``: 1D array of standard wPLI across all frequencies.
        - ``n_segments``: Number of Welch segments evaluated.
        - ``n_freqs``: Number of frequency bins within `freq_range`.
        - ``device_used``: `'cpu'` or `'cuda'`, the device that computed the spectra.

        A frequency whose segment cross-spectra are all exactly zero-lag reports 0. The
        estimate does not depend on the amplitude units of `x` and `y`. When `x` or `y` is
        constant, all-zero included, ``wpli``, ``wpli_debiased_sq`` and every entry of
        ``wpli_spectrum`` are NaN: phase lag with a channel that does not vary is undefined.
        Constant means every sample equal. A channel that varies only at rounding level, one
        ulp from constant, is estimated from that residue, and the CPU and CUDA paths can
        return different values for it: device parity is undefined below working precision.

    Raises:
        ValueError: If `x` and `y` are empty, differ in length, contain NaN or Inf,
            yield fewer than 2 Welch segments, or `freq_range` selects no frequency bin.

    References:
        Vinck, M., et al. (2011). An improved index of phase-synchronization for
        electrophysiological data in the presence of volume-conduction, noise and
        sample-size bias. NeuroImage. doi:10.1016/j.neuroimage.2011.01.055 -- the weighted
        phase lag index above and the debiased estimator of squared wPLI. An imaginary part
        no larger than 1e-10 times its cross-spectrum's magnitude counts as zero lag.
    """
    fs = _resolve_fs(fs, sampling_rate, "wpli")
    freq_range = resolve_unit_alias(
        freq_range_hz,
        freq_range,
        canonical_name="freq_range_hz",
        alias_name="freq_range",
        func_name="wpli",
    )
    if not isinstance(freq_range, (tuple, list, np.ndarray)) or np.ndim(freq_range) != 1 or len(freq_range) != 2:
        raise ValueError(f"wpli: freq_range must be a (low, high) pair; got {freq_range!r}.")
    if any(
        isinstance(b, (bool, np.bool_))
        or not isinstance(b, (int, float, np.number))
        or not np.isfinite(b)
        for b in freq_range
    ):
        raise ValueError(f"wpli: freq_range bounds must be finite; got {freq_range!r}.")
    if detrend not in ("constant", "linear", None, False):
        raise ValueError(
            f"wpli: detrend must be 'constant', 'linear', None, or False; got {detrend!r}."
        )
    detrend_arg = False if detrend in (None, False) else detrend
    _require_1d_pair(x, y, "wpli")
    x = np.asarray(x, dtype=float).ravel()
    y = np.asarray(y, dtype=float).ravel()
    _require_equal_lengths(x, y, "wpli")
    _require_finite_nonempty_pair(x, y, "wpli")
    flat = _is_constant(x) or _is_constant(y)
    n = len(x)
    nperseg, noverlap = _resolve_segment_params(n, nperseg, noverlap, default_max=256)
    _require_identifiable_segmentation(n, nperseg, noverlap, "wpli", "wpli")

    device = resolve_device(device, context="wpli", prefer="cupy", stacklevel=3)
    if device == "cuda":
        try:
            import cupy as cp
            from scipy import fft as sp_fft

            x_g = cp.asarray(x, dtype=cp.float64)
            y_g = cp.asarray(y, dtype=cp.float64)
            n_segments = welch_segment_count(n, nperseg, noverlap)
            starts = cp.arange(n_segments) * (nperseg - noverlap)
            index = starts[:, None] + cp.arange(nperseg)[None, :]
            # Periodic Hann with constant (per-segment mean) detrending, matching scipy.signal.stft.
            window = 0.5 - 0.5 * cp.cos(2.0 * cp.pi * cp.arange(nperseg) / nperseg)
            x_seg = x_g[index]
            y_seg = y_g[index]
            if detrend_arg is False:
                pass
            elif detrend_arg == "constant":
                x_seg = x_seg - cp.mean(x_seg, axis=-1, keepdims=True)
                y_seg = y_seg - cp.mean(y_seg, axis=-1, keepdims=True)
            elif detrend_arg == "linear":
                t_seg = cp.linspace(-1.0, 1.0, nperseg, dtype=cp.float64)
                t_seg = t_seg / cp.sqrt(cp.sum(t_seg ** 2))
                x_seg = x_seg - cp.mean(x_seg, axis=-1, keepdims=True)
                y_seg = y_seg - cp.mean(y_seg, axis=-1, keepdims=True)
                x_seg = x_seg - (x_seg @ t_seg)[:, None] * t_seg[None, :]
                y_seg = y_seg - (y_seg @ t_seg)[:, None] * t_seg[None, :]
            else:
                raise ValueError(f"Unsupported detrend={detrend!r}")
            X_fft = cp.fft.rfft(x_seg * window, axis=-1)  # (n_seg, n_freqs)
            Y_fft = cp.fft.rfft(y_seg * window, axis=-1)
            w_f, w_deb_sq_f = _wpli_from_cross_spectra((cp.conj(X_fft) * Y_fft).T, xp=cp)
            # The CPU grid, so both devices select the same bins at a band edge.
            freqs = sp_fft.rfftfreq(nperseg, 1.0 / fs)
            w_f = w_f.get()
            w_deb_sq_f = w_deb_sq_f.get()
        except Exception as e:
            warn_device_fallback("wpli", e)
            device = "cpu"

    if device != "cuda":
        # CPU STFT with configurable per-segment detrending (default 'constant').
        freqs, _, Zx = signal.stft(
            x, fs=fs, nperseg=nperseg, noverlap=noverlap, detrend=detrend_arg,
            boundary=None, padded=False,
        )
        _, _, Zy = signal.stft(
            y, fs=fs, nperseg=nperseg, noverlap=noverlap, detrend=detrend_arg,
            boundary=None, padded=False,
        )
        w_f, w_deb_sq_f = _wpli_from_cross_spectra(np.conj(Zx) * Zy)  # (n_freqs, n_segments)
        n_segments = Zx.shape[1]
    if flat:
        # A constant trace keeps rounding residue in the bins above DC, and wPLI,
        # being scale-free, would turn that residue into a value.
        w_f = np.full(len(freqs), np.nan)
        w_deb_sq_f = np.full(len(freqs), np.nan)

    mask = (freqs >= freq_range[0]) & (freqs <= freq_range[1])
    _require_band_bins(freqs, mask, freq_range, "wpli")
    wpli_val = float(np.mean(w_f[mask]))
    wpli_deb_sq_val = float(np.mean(w_deb_sq_f[mask]))

    return {
        "wpli": wpli_val,
        "wpli_debiased_sq": wpli_deb_sq_val,
        "freqs": freqs,
        "wpli_spectrum": w_f,
        "n_segments": n_segments,
        "n_freqs": int(np.sum(mask)),
        "device_used": device,
    }


_ORIGINAL_SCIPY_COHERENCE = signal.coherence


def _cross_area_coherence_cpu_dispatch(
    lfp_area1: np.ndarray,
    lfp_area2: np.ndarray,
    fs: float,
    nperseg: int,
    noverlap: int,
    shifts: np.ndarray,
    freq_bands: Dict[str, Tuple[float, float]],
    n_surrogates: int,
    n_jobs: int,
    compute_all_fn,
    coh_cpu_fn,
) -> Dict[str, Any]:
    if signal.coherence is _ORIGINAL_SCIPY_COHERENCE:
        return _cross_area_coherence_cpu_batch(
            lfp_area1, lfp_area2, fs, nperseg, noverlap, shifts, freq_bands, n_surrogates, n_jobs
        )
    return compute_all_fn(coh_cpu_fn)


def _cross_area_coherence_cpu_batch(
    lfp_area1: np.ndarray,
    lfp_area2: np.ndarray,
    fs: float,
    nperseg: int,
    noverlap: int,
    shifts: np.ndarray,
    freq_bands: Dict[str, Tuple[float, float]],
    n_surrogates: int,
    n_jobs: int,
) -> Dict[str, Any]:
    """Compute observed and circular-shift surrogate coherence reusing area-1 segment FFTs."""
    win = signal.get_window("hann", nperseg)
    step = nperseg - noverlap
    x_arr = np.asarray(lfp_area1, dtype=np.float64)
    y_arr = np.asarray(lfp_area2, dtype=np.float64)

    x_segs = np.lib.stride_tricks.sliding_window_view(x_arr, nperseg)[::step]
    x_buf = (x_segs - x_segs.mean(axis=-1, keepdims=True)) * win
    X = sp_fft.rfft(x_buf, axis=-1, overwrite_x=True)
    X_conj = np.conj(X)
    pxx_sum = np.sum(X.real * X.real + X.imag * X.imag, axis=-2)
    frequencies = np.fft.rfftfreq(nperseg, 1.0 / fs)

    def _coh_against_x(trace: np.ndarray, seg_buf: np.ndarray) -> np.ndarray:
        y_segs = np.lib.stride_tricks.sliding_window_view(trace, nperseg)[::step]
        np.subtract(y_segs, y_segs.mean(axis=-1, keepdims=True), out=seg_buf)
        seg_buf *= win
        Y = sp_fft.rfft(seg_buf, axis=-1, overwrite_x=True)
        pyy_sum = np.sum(Y.real * Y.real + Y.imag * Y.imag, axis=-2)
        sxy_sum = np.einsum("sf,sf->f", X_conj, Y)
        denom = pxx_sum * pyy_sum
        coh = np.zeros_like(denom)
        nz = denom > 0
        coh[nz] = (sxy_sum[nz].real ** 2 + sxy_sum[nz].imag ** 2) / denom[nz]
        return coh

    seg_buf = np.empty_like(x_buf)
    coherency = _coh_against_x(y_arr, seg_buf)

    out: Dict[str, Any] = {
        "frequencies": frequencies,
        "coherence_spectrum": coherency,
        "band_coherence": {},
        "band_significance": {},
    }
    peak_idx = int(np.argmax(coherency))
    out["peak_coherence_freq"] = float(frequencies[peak_idx])
    out["peak_coherence_value"] = float(coherency[peak_idx])

    def _run_shift(shift_val: int) -> np.ndarray:
        buf = seg_buf if n_jobs == 1 else np.empty_like(x_buf)
        return _coh_against_x(np.roll(y_arr, int(shift_val)), buf)

    surrogate_list = parallel_map(_run_shift, list(shifts), n_jobs=n_jobs)
    surrogate_matrix = (
        np.vstack(surrogate_list)
        if surrogate_list
        else np.empty((0, len(frequencies)), dtype=np.float64)
    )

    for band_name, (fmin, fmax) in freq_bands.items():
        mask = (frequencies >= fmin) & (frequencies <= fmax)
        if not np.any(mask):
            continue
        mean_coh_val = float(np.mean(coherency[mask]))
        out["band_coherence"][band_name] = mean_coh_val
        surrogate_cohs = np.mean(surrogate_matrix[:, mask], axis=1)
        k = _count_at_least_as_extreme(surrogate_cohs, mean_coh_val, "greater")
        out["band_significance"][band_name] = float((k + 1) / (int(n_surrogates) + 1))

    return out
