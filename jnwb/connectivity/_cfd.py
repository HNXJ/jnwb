"""Cross-Frequency Directionality (CFD) via Phase Slope Index on phase-amplitude pairs.

Computes the Phase Slope Index (Nolte et al., 2008) between a low-frequency signal
and the Hilbert amplitude envelope of a bandpass-filtered high-frequency oscillation
across the low-frequency phase band (Jiang et al., 2015).

References:
    Jiang, H., Bahramisharif, A., van Gerven, M. A. J., & Jensen, O. (2015).
    Measuring directionality between neuronal oscillations of different frequencies.
    *NeuroImage*, 118, 359-367. doi:10.1016/j.neuroimage.2015.05.004

    Nolte, G., Ziehe, A., Nikulin, V. V., Schlögl, A., Krämer, N., Brismar, T.,
    & Müller, K.-R. (2008). Robustly estimating the flow direction of information
    in complex physical systems. *Physical Review Letters*, 100(23), 234101.
    doi:10.1103/PhysRevLett.100.234101

    Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
    zero: calculating exact p-values when permutations are randomly drawn.
    *Statistical Applications in Genetics and Molecular Biology*, 9(1).
    doi:10.2202/1544-6115.1585
"""

from __future__ import annotations

import math
import warnings
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy import fft as sp_fft
from scipy.signal import hilbert, windows

from .._crossnobis import _contains_masked_element
from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._rsa_ceiling import _contains_bool_element, _is_dataframe_like
from .._spread import is_constant
from .._units import _OMITTED, _check_signal_class, require_positive_fs
from ..filtering import bandpass_filter
from ..permutation import _TIE_RTOL, _count_at_least_as_extreme, _p_from_count
from ._cca import _check_nonbool_int
from ._common import _MIN_TRIALS_FOR_TRIAL_PERMUTATION
from ._psi import (
    _MIN_TRIALS_FOR_TRIAL_JACKKNIFE,
    _bins_in_band,
    _coherency,
    _default_nperseg,
    _psi_from_spectra,
    _psi_leave_one_out,
    _psi_round_off,
    _welch_segments,
)

__all__ = [
    "CrossFrequencyDirectionalityResult",
    "cross_frequency_directionality",
]

_VALID_SURROGATE_METHODS = ("time_shift", "trial_shuffle")
_MIN_UNITS_FOR_JACKKNIFE = 3


@dataclass
class CrossFrequencyDirectionalityResult(DictAccessMixin):
    """Structured result of :func:`cross_frequency_directionality`.

    Attributes:
        cfd: Phase Slope Index between ``signal_phase`` and the high-frequency
            amplitude envelope of ``signal_amp`` summed across adjacent bin pairs
            in ``phase_band_hz``. Positive values indicate low-frequency phase
            leads high-frequency amplitude; negative values indicate
            high-frequency amplitude leads low-frequency phase. ``NaN`` if
            degenerate.
        jackknife_se: Leave-one-out jackknife standard error (trial-level for
            ``n_trials >= 3``, segment-level below 3). ``NaN`` if degenerate,
            fewer than 3 jackknife units, or spread lies within the PSI
            round-off bound (emits ``RuntimeWarning``).
        jackknife_z: ``cfd / jackknife_se`` (``NaN`` if degenerate or
            ``jackknife_se`` is ``NaN``). Use ``jackknife_z`` for
            zero-lag-robust directional inference.
        p_value: Two-sided Phipson-Smyth surrogate p-value comparing ``|surr|``
            against ``|cfd|`` when ``n_surrogates > 0``, else ``None`` (``NaN``
            if degenerate). Tests global phase-amplitude coupling/independence
            (zero-lag PAC included), not non-zero lag asymmetry alone.
        surrogate_mean: Mean surrogate CFD when ``n_surrogates > 0``, else
            ``None``.
        surrogate_std: Sample SD (``ddof=1``) of surrogate CFD when
            ``n_surrogates >= 2``, ``NaN`` when ``n_surrogates == 1`` or
            degenerate, else ``None``.
        surrogate_z: ``(cfd - surrogate_mean) / surrogate_std`` when
            ``n_surrogates >= 2`` and ``surrogate_std > 0``, else ``None`` or
            ``NaN``.
        band_freqs_hz: Frequency bin centers inside ``phase_band_hz`` in Hz.
        coherency_imag: Imaginary coherency ``Im(C(f))`` across
            ``band_freqs_hz``.
        phase_slope_per_pair: Per-pair slope terms
            ``Im(conj(C(f)) * C(f + df))`` summing to ``cfd``.
        phase_band_hz: Validated ``(low_hz, high_hz)`` low-frequency phase band.
        amp_band_hz: Validated ``(low_hz, high_hz)`` high-frequency amplitude band.
        n_trials: Number of trials (``1`` for 1-D inputs).
        n_times: Original sample count per trial before edge trimming.
        n_segments: Total pooled Welch segments across trials.
        nperseg: Welch segment length in samples.
        n_surrogates: Number of surrogate draws executed.
        is_degenerate: ``True`` if input phase signal or trimmed amplitude
            envelope was constant.
        seed_entropy: Integer entropy reproducing surrogate draws via ``rng=``.
        params: Resolved call parameters including ``surrogate_scheme`` and
            ``surrogate_seed_entropy``.
        diagnostics: ``bandwidth_sufficient``, ``amp_bw_hz``, ``n_trimmed``,
            ``jackknife_unit``, ``degenerate_reason``, and ``scale_phase`` /
            ``scale_amp``.
    """

    cfd: float
    jackknife_se: float
    jackknife_z: float
    p_value: float | None
    surrogate_mean: float | None
    surrogate_std: float | None
    surrogate_z: float | None
    band_freqs_hz: np.ndarray
    coherency_imag: np.ndarray
    phase_slope_per_pair: np.ndarray
    phase_band_hz: tuple[float, float]
    amp_band_hz: tuple[float, float]
    n_trials: int
    n_times: int
    n_segments: int
    nperseg: int
    n_surrogates: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "cfd": float(self.cfd),
            "jackknife_se": float(self.jackknife_se),
            "jackknife_z": float(self.jackknife_z),
            "p_value": None if self.p_value is None else float(self.p_value),
            "surrogate_mean": None if self.surrogate_mean is None else float(self.surrogate_mean),
            "surrogate_std": None if self.surrogate_std is None else float(self.surrogate_std),
            "surrogate_z": None if self.surrogate_z is None else float(self.surrogate_z),
            "band_freqs_hz": self.band_freqs_hz.tolist(),
            "coherency_imag": self.coherency_imag.tolist(),
            "phase_slope_per_pair": self.phase_slope_per_pair.tolist(),
            "phase_band_hz": [float(self.phase_band_hz[0]), float(self.phase_band_hz[1])],
            "amp_band_hz": [float(self.amp_band_hz[0]), float(self.amp_band_hz[1])],
            "n_trials": int(self.n_trials),
            "n_times": int(self.n_times),
            "n_segments": int(self.n_segments),
            "nperseg": int(self.nperseg),
            "n_surrogates": int(self.n_surrogates),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": dict(self.params),
            "diagnostics": dict(self.diagnostics),
        }


def _validate_signal_1d_2d(obj: Any, name: str, func_name: str) -> tuple[np.ndarray, bool]:
    """Validate 1-D ``(n_times,)`` or 2-D ``(n_trials, n_times)`` finite real array."""
    if (
        isinstance(obj, (str, bytes, dict, set, frozenset))
        or _contains_masked_element(obj)
        or _is_dataframe_like(obj)
    ):
        raise ValueError(
            f"{func_name}: {name} must be a 1-D or 2-D real numeric array; got {type(obj).__name__}."
        )
    if _contains_bool_element(obj):
        raise ValueError(f"{func_name}: {name} must be real numeric, not boolean.")
    arr = np.asarray(obj)
    if arr.ndim not in (1, 2):
        raise ValueError(
            f"{func_name}: {name} must be 1-D (n_times,) or 2-D (n_trials, n_times); "
            f"got shape {arr.shape}."
        )
    if arr.dtype == np.bool_ or np.iscomplexobj(arr) or not np.issubdtype(arr.dtype, np.number):
        raise ValueError(f"{func_name}: {name} must be real numeric; got dtype {arr.dtype}.")
    out = np.asarray(arr, dtype=np.float64)
    was_1d = out.ndim == 1
    if was_1d:
        out = out[None, :]
    if out.shape[0] < 1 or out.shape[1] < 16:
        raise ValueError(
            f"{func_name}: {name} requires n_trials >= 1 and n_times >= 16; got shape {out.shape}."
        )
    if not np.all(np.isfinite(out)):
        raise ValueError(
            f"{func_name}: {name} contains {int(np.sum(~np.isfinite(out)))} non-finite value(s)."
        )
    return out, was_1d


def _validate_freq_band(
    band: Any,
    fs: float,
    name: str,
    func_name: str,
) -> tuple[float, float]:
    """Validate ``(low_hz, high_hz)`` strictly inside ``(0, fs / 2)``."""
    if isinstance(band, (str, bytes, dict, set, frozenset)):
        raise ValueError(f"{func_name}: {name} must be a 2-tuple (low_hz, high_hz).")
    if not hasattr(band, "__len__") or len(band) != 2:
        raise ValueError(f"{func_name}: {name} must be a 2-tuple (low_hz, high_hz).")
    lo_raw, hi_raw = band[0], band[1]
    if (
        isinstance(lo_raw, (bool, np.bool_))
        or isinstance(hi_raw, (bool, np.bool_))
        or not isinstance(lo_raw, (int, float, np.integer, np.floating))
        or not isinstance(hi_raw, (int, float, np.integer, np.floating))
    ):
        raise ValueError(f"{func_name}: {name} edges must be finite real numbers; got {band!r}.")
    lo, hi = float(lo_raw), float(hi_raw)
    if not (math.isfinite(lo) and math.isfinite(hi)):
        raise ValueError(f"{func_name}: {name} must contain finite frequencies; got {band!r}.")
    nyq = 0.5 * fs
    if lo <= 0.0 or lo >= hi or hi >= nyq:
        raise ValueError(
            f"{func_name}: {name} must satisfy 0 < low < high < fs/2 ({nyq} Hz); got {band!r}."
        )
    return lo, hi


def _center_and_scale_trials(arr: np.ndarray) -> tuple[np.ndarray, float, bool]:
    """Per-trial demean and global max-abs scale; overflow-safe and per-trial constant-safe."""
    if bool(np.all(is_constant(arr, axis=1))):
        return np.zeros_like(arr, dtype=np.float64), 0.0, True
    # Scale by global max-abs before subtracting trial means to avoid float64 overflow near 1e308.
    pre_scale = float(np.max(np.abs(arr)))
    if not math.isfinite(pre_scale) or pre_scale <= 0.0:
        return np.zeros_like(arr, dtype=np.float64), 0.0, True
    scaled_raw = arr / pre_scale
    centered = scaled_raw - np.mean(scaled_raw, axis=1, keepdims=True)
    max_c = float(np.max(np.abs(centered)))
    if not math.isfinite(max_c) or max_c <= 0.0:
        return np.zeros_like(arr, dtype=np.float64), 0.0, True
    return centered / max_c, pre_scale * max_c, False


def _windowed_rfft(trials: np.ndarray, nperseg: int, noverlap: int, win: np.ndarray) -> np.ndarray:
    """Segment ``(n_trials, n_times)`` without crossing trials and compute Hann rFFT."""
    segs = _welch_segments(trials, nperseg, noverlap)
    segs = segs - np.mean(segs, axis=1, keepdims=True)
    return sp_fft.rfft(segs * win[None, :], axis=1)


def _degenerate_result(
    reason: str,
    phase_band: tuple[float, float],
    amp_band: tuple[float, float],
    n_trials: int,
    n_times: int,
    nperseg: int,
    n_surr: int,
    seed_entropy: int,
    params: dict[str, Any],
    diagnostics: dict[str, Any],
) -> CrossFrequencyDirectionalityResult:
    diagnostics["degenerate_reason"] = reason
    return CrossFrequencyDirectionalityResult(
        cfd=float("nan"),
        jackknife_se=float("nan"),
        jackknife_z=float("nan"),
        p_value=float("nan") if n_surr > 0 else None,
        surrogate_mean=float("nan") if n_surr > 0 else None,
        surrogate_std=float("nan") if n_surr > 0 else None,
        surrogate_z=float("nan") if n_surr > 0 else None,
        band_freqs_hz=np.empty(0, dtype=np.float64),
        coherency_imag=np.empty(0, dtype=np.float64),
        phase_slope_per_pair=np.empty(0, dtype=np.float64),
        phase_band_hz=phase_band,
        amp_band_hz=amp_band,
        n_trials=n_trials,
        n_times=n_times,
        n_segments=0,
        nperseg=nperseg,
        n_surrogates=n_surr,
        is_degenerate=True,
        seed_entropy=int(seed_entropy),
        params=params,
        diagnostics=diagnostics,
    )


def _run_cfd_surrogates(
    fx: np.ndarray,
    fy_band: np.ndarray,
    env_trim: np.ndarray,
    idx: np.ndarray,
    *,
    n_trials: int,
    n_trimmed: int,
    nperseg: int,
    noverlap: int,
    win: np.ndarray,
    n_surr: int,
    surrogate_method: str,
    cfd_obs: float,
    gen: np.random.Generator,
) -> tuple[float, float, float, float]:
    """Run ``time_shift`` or ``trial_shuffle`` surrogates and return two-sided p-value."""
    surr = np.empty(n_surr, dtype=np.float64)
    if surrogate_method == "time_shift":
        for b in range(n_surr):
            shifted = np.empty_like(env_trim)
            for m in range(n_trials):
                shift = int(gen.integers(0, n_trimmed))
                shifted[m] = np.roll(env_trim[m], shift)
            fy_s = _windowed_rfft(shifted, nperseg, noverlap, win)
            surr[b] = _psi_from_spectra(fx, fy_s, idx)
    else:
        fx_band = fx[:, idx]
        n_seg = int(fx_band.shape[0])
        per_trial = n_seg // n_trials
        fy_3d = fy_band.reshape(n_trials, per_trial, -1)
        idx_local = np.arange(idx.size, dtype=np.int64)
        for b in range(n_surr):
            perm = gen.permutation(n_trials)
            fy_p = fy_3d[perm].reshape(n_seg, -1)
            surr[b] = _psi_from_spectra(fx_band, fy_p, idx_local)

    tie_atol = _TIE_RTOL * max(int(idx.size - 1), 1)
    count_ge = _count_at_least_as_extreme(np.abs(surr), abs(cfd_obs), "greater", atol=tie_atol)
    p_val = float(_p_from_count(count_ge, n_surr, "greater"))
    s_mean = float(np.mean(surr))
    s_std = float(np.std(surr, ddof=1)) if n_surr >= 2 else float("nan")
    s_z = (
        float((cfd_obs - s_mean) / s_std)
        if (n_surr >= 2 and math.isfinite(s_std) and s_std > 0.0)
        else float("nan")
    )
    return p_val, s_mean, s_std, s_z


def _validate_cfd_params(
    fs: float,
    phase_band_hz: Any,
    amp_band_hz: Any,
    filter_order: int,
    edge_trim_samples: int,
    n_surrogates: int,
    surrogate_method: str,
    nperseg: int | None,
    noverlap: int | None,
    n_trials: int,
    n_times: int,
    func_name: str,
) -> tuple[float, tuple[float, float], tuple[float, float], int, int, int, int, int, int]:
    """Validate scalar CFD hyperparameters and derive ``(n_trimmed, nperseg, noverlap)``."""
    require_positive_fs(fs, func_name)
    fs_f = float(fs)
    phase_band = _validate_freq_band(phase_band_hz, fs_f, "phase_band_hz", func_name)
    amp_band = _validate_freq_band(amp_band_hz, fs_f, "amp_band_hz", func_name)
    if amp_band[0] <= phase_band[0]:
        raise ValueError(
            f"{func_name}: amp_band_hz low edge ({amp_band[0]} Hz) must exceed "
            f"phase_band_hz low edge ({phase_band[0]} Hz)."
        )
    f_ord = _check_nonbool_int(filter_order, "filter_order", 1, func_name)
    trim = _check_nonbool_int(edge_trim_samples, "edge_trim_samples", 0, func_name)
    n_surr = _check_nonbool_int(n_surrogates, "n_surrogates", 0, func_name)
    if not isinstance(surrogate_method, str) or surrogate_method not in _VALID_SURROGATE_METHODS:
        raise ValueError(
            f"{func_name}: surrogate_method must be one of {_VALID_SURROGATE_METHODS}; "
            f"got {surrogate_method!r}."
        )
    if surrogate_method == "trial_shuffle" and n_trials < 2:
        raise ValueError(
            f"{func_name}: surrogate_method='trial_shuffle' requires n_trials >= 2; "
            f"got {n_trials}."
        )
    n_trimmed = n_times - 2 * trim
    if n_trimmed < 16:
        raise ValueError(
            f"{func_name}: trimming {trim} samples per side leaves {n_trimmed} samples; "
            "need >= 16."
        )
    if nperseg is None:
        nperseg_i = _default_nperseg(n_trials, n_trimmed)
    else:
        nperseg_i = _check_nonbool_int(nperseg, "nperseg", 16, func_name)
        if nperseg_i > n_trimmed:
            raise ValueError(
                f"{func_name}: nperseg ({nperseg_i}) exceeds trimmed length ({n_trimmed})."
            )
    if noverlap is None:
        noverlap_i = nperseg_i // 2
    else:
        noverlap_i = _check_nonbool_int(noverlap, "noverlap", 0, func_name)
        if noverlap_i >= nperseg_i:
            raise ValueError(
                f"{func_name}: noverlap ({noverlap_i}) must be strictly less than "
                f"nperseg ({nperseg_i})."
            )
    return fs_f, phase_band, amp_band, f_ord, trim, n_surr, n_trimmed, nperseg_i, noverlap_i


def cross_frequency_directionality(
    signal_phase: Any,
    fs: float,
    phase_band_hz: tuple[float, float],
    amp_band_hz: tuple[float, float],
    *,
    signal_amp: Any = None,
    nperseg: int | None = None,
    noverlap: int | None = None,
    filter_order: int = 4,
    edge_trim_samples: int = 0,
    n_surrogates: int,
    surrogate_method: str = "time_shift",
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> CrossFrequencyDirectionalityResult:
    """Estimate Cross-Frequency Directionality (Jiang et al., 2015).

    Computes the Phase Slope Index (Nolte et al., 2008) between the low-frequency
    phase-bearing signal ``signal_phase`` and the Hilbert amplitude envelope of
    ``signal_amp`` bandpass-filtered into ``amp_band_hz``, evaluated across
    frequency bins in ``phase_band_hz``.

    Sign convention:
    - ``cfd > 0``: low-frequency phase leads high-frequency amplitude envelope.
    - ``cfd < 0``: high-frequency amplitude envelope leads low-frequency phase.
    - Zero-lag non-directional PAC yields ``cfd`` near ``0``.

    Args:
        signal_phase: 1-D ``(n_times,)`` or 2-D ``(n_trials, n_times)`` finite
            real numeric series carrying the low-frequency rhythm.
        fs: Strictly positive finite sampling rate in Hz.
        phase_band_hz: ``(low_hz, high_hz)`` band for phase slope evaluation,
            strictly inside ``(0, fs / 2)``.
        amp_band_hz: ``(low_hz, high_hz)`` band whose Hilbert amplitude envelope
            is extracted, strictly inside ``(0, fs / 2)`` with low edge above
            ``phase_band_hz[0]``. Narrower than ``2 * phase_band_hz[1]`` emits
            a ``UserWarning`` because amplitude sidebands may be clipped.
        signal_amp: Optional matching-shape series from which the high-frequency
            amplitude envelope is extracted; defaults to ``signal_phase`` for
            within-site CFD.
        nperseg: Optional Welch segment length in samples (``>= 16`` and
            ``<= n_times - 2 * edge_trim_samples``). Defaults to
            ``jnwb.connectivity._psi._default_nperseg``.
        noverlap: Optional segment overlap in samples (``0 <= noverlap < nperseg``).
            Defaults to ``nperseg // 2``.
        filter_order: Butterworth SOS bandpass order (``>= 1``) applied zero-phase.
        edge_trim_samples: Samples trimmed from each edge after envelope
            extraction (``>= 0``).
        n_surrogates: Required integer ``>= 0`` specifying surrogate draws for
            two-sided Phipson-Smyth inference.
        surrogate_method: ``"time_shift"`` (default; circularly shifts each trial's
            envelope) or ``"trial_shuffle"`` (permutes envelope trials; requires
            ``n_trials >= 2``).
        rng: Random seed, ``np.random.Generator``, or ``None`` validated via
            :func:`jnwb._rng.recorded_rng`.
        signal_class: Signal class identifier (e.g., ``'lfp'``, ``'ieeg'``,
            ``'generic'``) or pair tuple when ``signal_amp`` is provided.

    Returns:
        :class:`CrossFrequencyDirectionalityResult` supporting attribute and
        mapping access and ``.to_dict()``.

    Raises:
        TypeError: If ``n_surrogates`` is omitted or ``rng`` is invalid.
        ValueError: On invalid shapes/dtypes/non-finite/masked/DataFrame inputs,
            mismatched shapes, invalid ``fs`` or frequency bands, invalid
            hyperparameters, ``trial_shuffle`` with ``n_trials < 2``, or fewer
            than 2 FFT bins inside ``phase_band_hz``.

    Notes:
        - This estimator measures directed phase-amplitude lag asymmetry, not
          causal intervention. It is not immune to asymmetric SNR or
          non-sinusoidal waveforms; match band power with
          :func:`jnwb.spectral.stratify_trials_by_power` when comparing
          conditions.
        - ``p_value`` tests global phase-amplitude coupling/independence
          (including zero-lag PAC), not non-zero lag asymmetry alone; use
          ``jackknife_z`` for zero-lag-robust directional inference.
        - Zero-phase ``sosfiltfilt`` filtering requires sufficient trial length
          (e.g., ``> 27`` samples for default ``filter_order=4``).

    References:
        Jiang, H., Bahramisharif, A., van Gerven, M. A. J., & Jensen, O. (2015).
        Measuring directionality between neuronal oscillations of different
        frequencies. NeuroImage, 118, 359-367.
        doi:10.1016/j.neuroimage.2015.05.004

        Nolte, G., Ziehe, A., Nikulin, V. V., Schlögl, A., Krämer, N., Brismar,
        T., & Müller, K.-R. (2008). Robustly estimating the flow direction of
        information in complex physical systems. Physical Review Letters,
        100(23), 234101. doi:10.1103/PhysRevLett.100.234101

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. Statistical Applications in Genetics and Molecular Biology,
        9(1). doi:10.2202/1544-6115.1585
    """
    func_name = "cross_frequency_directionality"
    n_sig_inputs = 1 if signal_amp is None else 2
    _check_signal_class(func_name, signal_class, n_sig_inputs)
    checked_class = None if signal_class is _OMITTED else signal_class

    sig_p, was_1d = _validate_signal_1d_2d(signal_phase, "signal_phase", func_name)
    if signal_amp is None:
        sig_a = sig_p
        same_site = True
    else:
        sig_a, _ = _validate_signal_1d_2d(signal_amp, "signal_amp", func_name)
        if sig_a.shape != sig_p.shape:
            raise ValueError(
                f"{func_name}: signal_amp shape {sig_a.shape} does not match "
                f"signal_phase shape {sig_p.shape}."
            )
        same_site = False
    n_trials, n_times = int(sig_p.shape[0]), int(sig_p.shape[1])

    fs_f, phase_band, amp_band, f_ord, trim, n_surr, n_trimmed, nperseg_i, noverlap_i = (
        _validate_cfd_params(
            fs,
            phase_band_hz,
            amp_band_hz,
            filter_order,
            edge_trim_samples,
            n_surrogates,
            surrogate_method,
            nperseg,
            noverlap,
            n_trials,
            n_times,
            func_name,
        )
    )
    gen, seed_entropy = recorded_rng(rng, func_name)

    amp_bw_hz = amp_band[1] - amp_band[0]
    min_recommended_bw = 2.0 * phase_band[1]
    bw_ok = bool(amp_bw_hz >= min_recommended_bw)
    if not bw_ok:
        warnings.warn(
            f"{func_name}: amp_band_hz width ({amp_bw_hz:.3g} Hz) is narrower than "
            f"2 * phase_band_hz[1] ({min_recommended_bw:.3g} Hz); amplitude sidebands "
            "may be clipped.",
            UserWarning,
            stacklevel=2,
        )
    if amp_band[0] < phase_band[1]:
        warnings.warn(
            f"{func_name}: amp_band_hz ({amp_band}) overlaps phase_band_hz ({phase_band}); "
            "envelope and phase signals share frequencies.",
            UserWarning,
            stacklevel=2,
        )
    if (
        n_surr > 0
        and surrogate_method == "trial_shuffle"
        and n_trials < _MIN_TRIALS_FOR_TRIAL_PERMUTATION
    ):
        warnings.warn(
            f"{func_name}: surrogate_method='trial_shuffle' with only {n_trials} trials "
            f"(< {_MIN_TRIALS_FOR_TRIAL_PERMUTATION}) has limited distinct permutations "
            f"({math.factorial(n_trials)}); consider surrogate_method='time_shift'.",
            RuntimeWarning,
            stacklevel=2,
        )

    jackknife_unit = "trial" if n_trials >= _MIN_TRIALS_FOR_TRIAL_JACKKNIFE else "segment"
    params: dict[str, Any] = {
        "phase_band_hz": [phase_band[0], phase_band[1]],
        "amp_band_hz": [amp_band[0], amp_band[1]],
        "nperseg": nperseg_i,
        "noverlap": noverlap_i,
        "filter_order": f_ord,
        "edge_trim_samples": trim,
        "n_surrogates": n_surr,
        "surrogate_method": surrogate_method,
        "surrogate_scheme": surrogate_method if n_surr > 0 else "none",
        "surrogate_seed_entropy": int(seed_entropy),
        "same_site": same_site,
        "was_1d": was_1d,
        "signal_class": checked_class,
    }
    diagnostics: dict[str, Any] = {
        "bandwidth_sufficient": bw_ok,
        "amp_bw_hz": float(amp_bw_hz),
        "n_trimmed": n_trimmed,
        "jackknife_unit": jackknife_unit,
        "jackknife_degenerate": False,
        "p_value_null": "coupling_independence" if n_surr > 0 else None,
        "degenerate_reason": None,
        "scale_phase": 0.0,
        "scale_amp": 0.0,
    }

    sig_p_sc, scale_p, const_p = _center_and_scale_trials(sig_p)
    sig_a_sc, scale_a, const_a = _center_and_scale_trials(sig_a)
    diagnostics["scale_phase"] = scale_p
    diagnostics["scale_amp"] = scale_a
    if const_p or const_a:
        reason = "constant_phase_signal" if const_p else "constant_amp_signal"
        return _degenerate_result(
            reason, phase_band, amp_band, n_trials, n_times, nperseg_i,
            n_surr, seed_entropy, params, diagnostics,
        )

    # Extract high-frequency amplitude envelope on scale-normalized signal_amp.
    filtered_amp = bandpass_filter(
        sig_a_sc, fs_f, amp_band[0], amp_band[1], order=f_ord, zero_phase=True, axis=-1
    )
    env = np.abs(hilbert(filtered_amp, axis=-1))
    if trim > 0:
        sig_p_trim = sig_p_sc[:, trim:-trim]
        env_trim = env[:, trim:-trim]
    else:
        sig_p_trim = sig_p_sc
        env_trim = env

    const_p_trim = bool(np.all(is_constant(sig_p_trim, axis=1)))
    const_a_trim = bool(np.all(is_constant(env_trim, axis=1)))
    if const_p_trim or const_a_trim:
        reason = (
            "constant_trimmed_phase_signal"
            if const_p_trim
            else "constant_amp_envelope"
        )
        return _degenerate_result(
            reason, phase_band, amp_band, n_trials, n_times, nperseg_i,
            n_surr, seed_entropy, params, diagnostics,
        )

    sig_p_trim = sig_p_trim - np.mean(sig_p_trim, axis=1, keepdims=True)
    env_trim = env_trim - np.mean(env_trim, axis=1, keepdims=True)

    win = windows.hann(nperseg_i, sym=False)
    freqs = sp_fft.rfftfreq(nperseg_i, d=1.0 / fs_f)
    idx = _bins_in_band(freqs, phase_band[0], phase_band[1])
    if idx.size < 2:
        raise ValueError(
            f"{func_name}: phase_band_hz {phase_band} contains only {idx.size} FFT bin(s) "
            f"at nperseg={nperseg_i}, fs={fs_f} Hz (df={fs_f / nperseg_i:.3g} Hz); "
            "need >= 2 bins (increase nperseg or widen phase_band_hz)."
        )

    fx = _windowed_rfft(sig_p_trim, nperseg_i, noverlap_i, win)
    fy = _windowed_rfft(env_trim, nperseg_i, noverlap_i, win)
    n_seg = int(fx.shape[0])

    coh_band = _coherency(fx, fy)[idx]
    pair_slopes = np.imag(np.conj(coh_band[:-1]) * coh_band[1:])
    cfd_obs = float(np.sum(pair_slopes))

    # Leave-one-out jackknife reusing jnwb.connectivity._psi helpers.
    n_units = n_trials if n_trials >= _MIN_TRIALS_FOR_TRIAL_JACKKNIFE else n_seg
    if n_units >= _MIN_UNITS_FOR_JACKKNIFE:
        jk_vals = _psi_leave_one_out(
            fx, fy, idx, n_units=n_trials if n_trials >= _MIN_TRIALS_FOR_TRIAL_JACKKNIFE else None
        )
        jk_var = float(n_units - 1) * float(np.var(jk_vals, ddof=0))
        jk_se_raw = math.sqrt(max(jk_var, 0.0))
        round_off_floor = _psi_round_off(n_seg, int(idx.size - 1), n_units)
        if not math.isfinite(jk_se_raw) or jk_se_raw <= round_off_floor:
            warnings.warn(
                f"{func_name}: jackknife standard error ({jk_se_raw:.3e}) lies within "
                f"floating-point round-off ({round_off_floor:.3e}); returning NaN for "
                "jackknife_se and jackknife_z.",
                RuntimeWarning,
                stacklevel=2,
            )
            diagnostics["jackknife_degenerate"] = True
            jk_se = float("nan")
            jk_z = float("nan")
        else:
            jk_se = jk_se_raw
            jk_z = float(cfd_obs / jk_se)
    else:
        diagnostics["jackknife_degenerate"] = True
        jk_se = float("nan")
        jk_z = float("nan")

    p_value: float | None = None
    surr_mean: float | None = None
    surr_std: float | None = None
    surr_z: float | None = None
    if n_surr > 0:
        p_value, surr_mean, surr_std, surr_z = _run_cfd_surrogates(
            fx,
            fy[:, idx],
            env_trim,
            idx,
            n_trials=n_trials,
            n_trimmed=n_trimmed,
            nperseg=nperseg_i,
            noverlap=noverlap_i,
            win=win,
            n_surr=n_surr,
            surrogate_method=surrogate_method,
            cfd_obs=cfd_obs,
            gen=gen,
        )

    return CrossFrequencyDirectionalityResult(
        cfd=cfd_obs,
        jackknife_se=jk_se,
        jackknife_z=jk_z,
        p_value=p_value,
        surrogate_mean=surr_mean,
        surrogate_std=surr_std,
        surrogate_z=surr_z,
        band_freqs_hz=freqs[idx].astype(np.float64),
        coherency_imag=np.imag(coh_band).astype(np.float64),
        phase_slope_per_pair=pair_slopes.astype(np.float64),
        phase_band_hz=phase_band,
        amp_band_hz=amp_band,
        n_trials=n_trials,
        n_times=n_times,
        n_segments=n_seg,
        nperseg=nperseg_i,
        n_surrogates=n_surr,
        is_degenerate=False,
        seed_entropy=int(seed_entropy),
        params=params,
        diagnostics=diagnostics,
    )
