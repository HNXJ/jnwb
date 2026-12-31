"""Phase-amplitude cross-frequency coupling (Tort et al. 2010; Canolty et al. 2006).

The modulation index and per-trial ``MeanAmp`` / ``modulation_depth`` routines are
ported and extended from Adriano B. L. Tort's ``ModIndex.m`` (Center for BioDynamics,
Boston University, 2008; Tort et al., PNAS 2008; Tort et al., J. Neurophysiol. 2010).
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np
from scipy import signal

from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._units import require_positive_fs
from ..filtering import bandpass_filter
from ..permutation import _count_at_least_as_extreme, random_derangement

PAC_METHODS = ("tort_mi", "canolty_mvl", "heights_ratio")
PAC_SURROGATE_METHODS = ("time_shift", "trial_shuffle")


@dataclass
class PACResult:
    """Result container returned by :func:`phase_amplitude_coupling`."""

    method: str
    value: float
    z_score: float
    p_value: float
    preferred_phase_rad: float
    mi: float
    mvl: float
    mvl_normalized: float
    heights_ratio: float
    modulation_depth: float
    amplitude_distribution: np.ndarray
    mean_amplitude_per_bin: np.ndarray
    bin_edges_rad: np.ndarray
    surrogate_mean: float
    surrogate_std: float
    surrogate_method: str
    n_surrogates: int
    phase_band_hz: Tuple[float, float]
    amp_band_hz: Tuple[float, float]
    lags_s: Optional[np.ndarray] = None
    lag_profile: Optional[np.ndarray] = None
    diagnostics: Dict[str, Any] = field(default_factory=dict)


def _validate_phase_amp_arrays(
    phase: Any,
    amplitude: Any,
    func_name: str,
) -> Tuple[np.ndarray, np.ndarray]:
    """Validate paired phase and non-negative amplitude arrays."""
    p_arr = np.asarray(phase, dtype=float)
    a_arr = np.asarray(amplitude, dtype=float)
    if p_arr.ndim == 0 or a_arr.ndim == 0:
        raise ValueError(f"{func_name}: phase and amplitude must be at least 1-D arrays.")
    if p_arr.shape != a_arr.shape:
        raise ValueError(
            f"{func_name}: phase and amplitude must have the same shape; "
            f"got {p_arr.shape} and {a_arr.shape}."
        )
    if p_arr.size == 0:
        raise ValueError(f"{func_name}: phase and amplitude must be non-empty.")
    if not np.all(np.isfinite(p_arr)):
        raise ValueError(f"{func_name}: phase contains non-finite values (NaN or Inf).")
    if not np.all(np.isfinite(a_arr)):
        raise ValueError(f"{func_name}: amplitude contains non-finite values (NaN or Inf).")
    if np.any(a_arr < 0.0):
        raise ValueError(f"{func_name}: amplitude must be non-negative.")
    return p_arr, a_arr


def _validate_band_hz(
    band: Tuple[float, float],
    fs: float,
    name: str,
    func_name: str,
) -> Tuple[float, float]:
    """Validate a (low_hz, high_hz) band against Nyquist."""
    if isinstance(band, (str, bytes)) or len(band) != 2:
        raise ValueError(f"{func_name}: {name} must be a 2-tuple (low_hz, high_hz).")
    lo = float(band[0])
    hi = float(band[1])
    if not (np.isfinite(lo) and np.isfinite(hi)):
        raise ValueError(f"{func_name}: {name} must contain finite frequencies; got {band}.")
    if lo <= 0.0 or lo >= hi or hi >= fs / 2.0:
        raise ValueError(
            f"{func_name}: {name} must satisfy 0 < low < high < fs/2 ({fs / 2.0} Hz); got {band}."
        )
    return lo, hi


def _validate_signal_pair(
    signal_phase: Any,
    signal_amp: Any,
    func_name: str,
) -> Tuple[np.ndarray, np.ndarray, bool]:
    """Validate 1-D or 2-D continuous signal inputs."""
    p_arr = np.asarray(signal_phase, dtype=float)
    if p_arr.ndim not in (1, 2):
        raise ValueError(
            f"{func_name}: signal_phase must be 1-D (n_times,) or 2-D (n_trials, n_times); "
            f"got shape {p_arr.shape}."
        )
    if p_arr.size == 0 or p_arr.shape[-1] == 0:
        raise ValueError(f"{func_name}: signal_phase must be non-empty.")
    if not np.all(np.isfinite(p_arr)):
        raise ValueError(f"{func_name}: signal_phase contains non-finite values (NaN or Inf).")

    if signal_amp is None:
        return p_arr, p_arr, False

    a_arr = np.asarray(signal_amp, dtype=float)
    if a_arr.shape != p_arr.shape:
        raise ValueError(
            f"{func_name}: signal_amp must have the same shape as signal_phase "
            f"{p_arr.shape}; got {a_arr.shape}."
        )
    if not np.all(np.isfinite(a_arr)):
        raise ValueError(f"{func_name}: signal_amp contains non-finite values (NaN or Inf).")
    return p_arr, a_arr, True


def _mi_from_mean_amp(
    mean_amp: np.ndarray,
    bin_centers: np.ndarray,
    n_bins: int,
) -> Tuple[float, float, float, float, np.ndarray]:
    """Compute MI, heights ratio, modulation depth, preferred phase, and P(j) from mean_amp."""
    total_amp = float(np.sum(mean_amp))
    if not np.all(np.isfinite(mean_amp)) or total_amp <= 0.0:
        nan_vec = np.full(n_bins, np.nan, dtype=float)
        return float("nan"), float("nan"), float("nan"), float("nan"), nan_vec

    p_dist = mean_amp / total_amp
    nz = p_dist > 0.0
    entropy = -float(np.sum(p_dist[nz] * np.log(p_dist[nz])))
    mi_val = max(0.0, (float(np.log(n_bins)) - entropy) / float(np.log(n_bins)))
    h_max = float(np.max(mean_amp))
    h_min = float(np.min(mean_amp))
    hr_val = (h_max - h_min) / h_max if h_max > 0.0 else float("nan")
    mod_depth = (h_max - h_min) / h_min if h_min > 0.0 else float("nan")
    pref_phase = float(bin_centers[int(np.argmax(mean_amp))])
    return float(mi_val), float(hr_val), float(mod_depth), pref_phase, p_dist


def _mi_from_bin_idx(
    bin_idx: np.ndarray,
    amp_flat: np.ndarray,
    bin_counts: np.ndarray,
    bin_centers: np.ndarray,
    n_bins: int,
) -> Tuple[float, float, float, float, np.ndarray, np.ndarray]:
    """Compute MI, heights ratio, modulation depth, preferred phase, P(j), and mean_amp."""
    if np.any(bin_counts == 0):
        nan_vec = np.full(n_bins, np.nan, dtype=float)
        return float("nan"), float("nan"), float("nan"), float("nan"), nan_vec, nan_vec.copy()

    bin_sums = np.bincount(bin_idx, weights=amp_flat, minlength=n_bins)
    mean_amp = bin_sums / bin_counts
    mi_val, hr_val, mod_depth, pref_phase, p_dist = _mi_from_mean_amp(
        mean_amp, bin_centers, n_bins
    )
    return mi_val, hr_val, mod_depth, pref_phase, p_dist, mean_amp


def modulation_index(
    phase: np.ndarray,
    amplitude: np.ndarray,
    *,
    n_bins: int = 18,
    per_trial: bool = False,
) -> Dict[str, Any]:
    """Compute Tort et al. (2010) Kullback-Leibler modulation index from phase and amplitude.

    Ported and extended from Adriano B. L. Tort's ``ModIndex.m`` (CBD, Boston
    University, 2008; Tort et al., 2008, 2010). Bins ``amplitude`` by ``phase``
    (wrapped to ``[0, 2*pi)``) into ``n_bins`` equal intervals, normalizes the
    mean-amplitude profile ``P(j)``, and computes ``MI = D_KL(P, U) / log(n_bins)``,
    the heights ratio ``(h_max - h_min) / h_max``, and the modulation depth
    ``(h_max - h_min) / h_min``.

    Args:
        phase: Phase time series in radians (finite, non-empty).
        amplitude: Non-negative amplitude envelope matching ``phase.shape``.
        n_bins: Number of equal phase bins spanning ``[0, 2*pi)`` (at least 2).
        per_trial: If ``True`` on 2-D ``(n_trials, n_times)`` input, compute the
            mean amplitude per phase bin within each trial and average across trials
            before computing ``MI`` and ``modulation_depth`` (matching Tort's
            multi-trial ``ModIndex.m``). Default ``False`` pools samples across trials.

    Returns:
        Dict with ``mi``, ``heights_ratio``, ``modulation_depth``,
        ``preferred_phase_rad``, ``amplitude_distribution``,
        ``mean_amplitude_per_bin``, ``bin_edges_rad``, and ``bin_counts``.
        Sets ``mi`` and ``heights_ratio`` to ``NaN`` when any phase bin is empty
        or total amplitude is zero, and ``modulation_depth`` to ``NaN`` when the
        minimum bin mean is zero.

    Raises:
        ValueError: If ``phase`` or ``amplitude`` is non-finite, empty, mismatched
            in shape, ``amplitude`` has negative entries, ``n_bins < 2``, or
            ``per_trial`` is not a boolean or is ``True`` on non-2-D input.

    References:
        Tort, A. B. L., Komorowski, R., Eichenbaum, H., & Kopell, N. (2010).
        Measuring phase-amplitude coupling between neuronal oscillations of
        different frequencies. J. Neurophysiol. 104(2), 1195-1210.
        doi:10.1152/jn.00106.2010
    """
    p_arr, a_arr = _validate_phase_amp_arrays(phase, amplitude, "modulation_index")
    if isinstance(n_bins, bool) or not isinstance(n_bins, (int, np.integer)) or int(n_bins) < 2:
        raise ValueError(f"modulation_index: n_bins must be an integer >= 2; got {n_bins}.")
    if not isinstance(per_trial, bool):
        raise ValueError(f"modulation_index: per_trial must be a bool; got {per_trial!r}.")
    nb = int(n_bins)

    bin_edges = np.linspace(0.0, 2.0 * np.pi, nb + 1)
    bin_centers = 0.5 * (bin_edges[:-1] + bin_edges[1:])

    if per_trial:
        if p_arr.ndim != 2:
            raise ValueError(
                f"modulation_index: per_trial=True requires 2-D (n_trials, n_times) arrays; "
                f"got shape {p_arr.shape}."
            )
        n_trials = p_arr.shape[0]
        trial_means = np.full((n_trials, nb), np.nan, dtype=float)
        bin_counts = np.zeros(nb, dtype=np.intp)
        any_empty = False
        for t_idx in range(n_trials):
            w_t = np.mod(p_arr[t_idx], 2.0 * np.pi)
            idx_t = np.clip(np.floor(w_t / (2.0 * np.pi) * nb).astype(np.intp), 0, nb - 1)
            cnt_t = np.bincount(idx_t, minlength=nb)
            bin_counts += cnt_t
            if np.any(cnt_t == 0):
                any_empty = True
            else:
                trial_means[t_idx] = np.bincount(idx_t, weights=a_arr[t_idx], minlength=nb) / cnt_t
        if any_empty:
            nan_vec = np.full(nb, np.nan, dtype=float)
            mi_val, hr_val, mod_depth, pref_phase, p_dist, mean_amp = (
                float("nan"), float("nan"), float("nan"), float("nan"), nan_vec, nan_vec.copy()
            )
        else:
            mean_amp = np.mean(trial_means, axis=0)
            mi_val, hr_val, mod_depth, pref_phase, p_dist = _mi_from_mean_amp(
                mean_amp, bin_centers, nb
            )
    else:
        wrapped = np.mod(p_arr.ravel(), 2.0 * np.pi)
        amp_flat = a_arr.ravel()
        bin_idx = np.clip(np.floor(wrapped / (2.0 * np.pi) * nb).astype(np.intp), 0, nb - 1)
        bin_counts = np.bincount(bin_idx, minlength=nb)
        mi_val, hr_val, mod_depth, pref_phase, p_dist, mean_amp = _mi_from_bin_idx(
            bin_idx, amp_flat, bin_counts, bin_centers, nb
        )

    return {
        "mi": mi_val,
        "heights_ratio": hr_val,
        "modulation_depth": mod_depth,
        "preferred_phase_rad": pref_phase,
        "amplitude_distribution": p_dist,
        "mean_amplitude_per_bin": mean_amp,
        "bin_edges_rad": bin_edges,
        "bin_counts": bin_counts,
    }


def _slice_for_lag(
    phase: np.ndarray,
    amplitude: np.ndarray,
    lag_samples: int,
) -> Tuple[np.ndarray, np.ndarray]:
    """Align ``amplitude(t + lag_samples)`` with ``phase(t)`` along axis -1."""
    if lag_samples == 0:
        return phase, amplitude
    if lag_samples > 0:
        return phase[..., :-lag_samples], amplitude[..., lag_samples:]
    k = -lag_samples
    return phase[..., k:], amplitude[..., :-k]


def mean_vector_length(
    phase: np.ndarray,
    amplitude: np.ndarray,
    *,
    lag_samples: int = 0,
) -> Dict[str, float]:
    """Compute Canolty et al. (2006) mean vector length from phase and amplitude.

    Forms the composite analytic signal ``z(t) = A(t + lag) * exp(i * phi(t))``
    and returns the raw mean vector magnitude ``|mean(z)|`` as well as the
    amplitude-normalized magnitude ``|mean(z)| / mean(A)``.

    Args:
        phase: Phase time series in radians (finite, non-empty).
        amplitude: Non-negative amplitude envelope matching ``phase.shape``.
        lag_samples: Integer sample shift applied to ``amplitude`` relative to
            ``phase`` along the last axis.

    Returns:
        Dict with ``mvl``, ``mvl_normalized``, ``preferred_phase_rad``,
        ``phase_resultant_length``, ``mean_vector_real``, and ``mean_vector_imag``.

    Raises:
        ValueError: If ``phase`` or ``amplitude`` is non-finite, empty, mismatched
            in shape, ``amplitude`` has negative entries, or ``lag_samples`` is
            not an integer with ``|lag_samples| < n_samples``.

    References:
        Canolty, R. T., Edwards, E., Dalal, S. S., Soltani, M., Nagarajan, S. S.,
        Kirsch, H. E., Berger, M. S., Barbaro, N. M., & Knight, R. T. (2006).
        High gamma power is phase-locked to theta oscillations in human neocortex.
        Science 313(5793), 1626-1628. doi:10.1126/science.1128115
    """
    p_arr, a_arr = _validate_phase_amp_arrays(phase, amplitude, "mean_vector_length")
    if isinstance(lag_samples, bool) or not isinstance(lag_samples, (int, np.integer)):
        raise ValueError(f"mean_vector_length: lag_samples must be an integer; got {lag_samples}.")
    lag = int(lag_samples)
    n_time = p_arr.shape[-1]
    if abs(lag) >= n_time:
        raise ValueError(
            f"mean_vector_length: |lag_samples| ({abs(lag)}) must be < n_samples ({n_time})."
        )

    p_sl, a_sl = _slice_for_lag(p_arr, a_arr, lag)
    exp_p = np.exp(1j * p_sl)
    phase_r = float(abs(np.mean(exp_p)))
    z = a_sl * exp_p
    mean_z = complex(np.mean(z))
    mvl_raw = float(abs(mean_z))
    mean_amp = float(np.mean(a_sl))
    if mean_amp <= 0.0:
        mvl_norm = float("nan")
        pref = float("nan")
    else:
        mvl_norm = float(mvl_raw / mean_amp)
        pref = float(np.angle(mean_z) % (2.0 * np.pi))

    return {
        "mvl": mvl_raw,
        "mvl_normalized": mvl_norm,
        "preferred_phase_rad": pref,
        "phase_resultant_length": phase_r,
        "mean_vector_real": float(mean_z.real),
        "mean_vector_imag": float(mean_z.imag),
    }


def _demean_traces(sig: np.ndarray) -> np.ndarray:
    """Subtract per-trace mean and zero strictly constant rows to prevent DC filter ripple."""
    centered = sig - np.mean(sig, axis=-1, keepdims=True)
    is_const = np.all(sig == sig[..., :1], axis=-1, keepdims=True)
    if np.any(is_const):
        centered = np.where(is_const, 0.0, centered)
    return centered


def _extract_phase_and_amp(
    sig_p: np.ndarray,
    sig_a: np.ndarray,
    fs: float,
    phase_band_hz: Tuple[float, float],
    amp_band_hz: Tuple[float, float],
    filter_order: int,
    edge_trim_samples: int,
) -> Tuple[np.ndarray, np.ndarray]:
    """Band-pass filter and Hilbert-extract phase and amplitude envelope."""
    sig_p_c = _demean_traces(sig_p)
    sig_a_c = sig_p_c if sig_a is sig_p else _demean_traces(sig_a)
    x_p = bandpass_filter(
        sig_p_c, fs, low_cut_hz=phase_band_hz[0], high_cut_hz=phase_band_hz[1],
        order=filter_order, zero_phase=True, axis=-1,
    )
    x_a = bandpass_filter(
        sig_a_c, fs, low_cut_hz=amp_band_hz[0], high_cut_hz=amp_band_hz[1],
        order=filter_order, zero_phase=True, axis=-1,
    )
    phi = np.angle(signal.hilbert(x_p, axis=-1))
    amp = np.abs(signal.hilbert(x_a, axis=-1))
    if edge_trim_samples > 0:
        phi = phi[..., edge_trim_samples:-edge_trim_samples]
        amp = amp[..., edge_trim_samples:-edge_trim_samples]
    return phi, amp


def _resolve_surrogate_method(
    surrogate_method: str,
    n_trials: Optional[int],
    func_name: str,
) -> str:
    """Validate explicit surrogate null scheme against input dimensionality."""
    if surrogate_method not in PAC_SURROGATE_METHODS:
        raise ValueError(
            f"{func_name}: surrogate_method must be one of {PAC_SURROGATE_METHODS}; "
            f"got {surrogate_method!r}."
        )
    if surrogate_method == "trial_shuffle" and (n_trials is None or n_trials < 2):
        raise ValueError(
            f"{func_name}: surrogate_method='trial_shuffle' requires 2-D input with at least 2 trials."
        )
    return surrogate_method


def _pac_statistic(
    phi: np.ndarray,
    amp: np.ndarray,
    method: str,
    n_bins: int,
    *,
    per_trial: bool = False,
) -> Tuple[float, Dict[str, Any], Dict[str, float]]:
    """Compute primary PAC statistic plus MI and MVL summaries."""
    mi_res = modulation_index(phi, amp, n_bins=n_bins, per_trial=per_trial)
    mvl_res = mean_vector_length(phi, amp)
    if method == "tort_mi":
        val = mi_res["mi"]
    elif method == "canolty_mvl":
        val = mvl_res["mvl_normalized"]
    elif method == "heights_ratio":
        val = mi_res["heights_ratio"]
    else:
        raise ValueError(f"Unknown PAC method: {method!r}")
    return float(val), mi_res, mvl_res


def _run_surrogates(
    phi: np.ndarray,
    amp: np.ndarray,
    *,
    method: str,
    n_bins: int,
    n_surrogates: int,
    surrogate_method: str,
    min_shift_samples: int,
    rng: np.random.Generator,
    per_trial: bool = False,
) -> np.ndarray:
    """Generate null PAC values by circular time shift or trial shuffling."""
    n_time = phi.shape[-1]
    surr = np.empty(n_surrogates, dtype=float)

    if method in ("tort_mi", "heights_ratio"):
        if per_trial:
            for b in range(n_surrogates):
                if surrogate_method == "time_shift":
                    shift = int(rng.integers(min_shift_samples, n_time - min_shift_samples + 1))
                    a_s = np.roll(amp, shift, axis=-1)
                else:
                    perm = random_derangement(amp.shape[0], rng=rng)
                    a_s = amp[perm]
                res_b = modulation_index(phi, a_s, n_bins=n_bins, per_trial=True)
                surr[b] = res_b["mi"] if method == "tort_mi" else res_b["heights_ratio"]
            return surr
        wrapped = np.mod(phi.ravel(), 2.0 * np.pi)
        bin_idx = np.clip(np.floor(wrapped / (2.0 * np.pi) * n_bins).astype(np.intp), 0, n_bins - 1)
        bin_counts = np.bincount(bin_idx, minlength=n_bins)
        if np.any(bin_counts == 0):
            surr.fill(float("nan"))
            return surr
        log_n = float(np.log(n_bins))
        for b in range(n_surrogates):
            if surrogate_method == "time_shift":
                shift = int(rng.integers(min_shift_samples, n_time - min_shift_samples + 1))
                a_s = np.roll(amp, shift, axis=-1).ravel()
            else:
                perm = random_derangement(amp.shape[0], rng=rng)
                a_s = amp[perm].ravel()
            mean_amp = np.bincount(bin_idx, weights=a_s, minlength=n_bins) / bin_counts
            tot = float(np.sum(mean_amp))
            if tot <= 0.0:
                surr[b] = float("nan")
            elif method == "tort_mi":
                p_dist = mean_amp / tot
                nz = p_dist > 0.0
                ent = -float(np.sum(p_dist[nz] * np.log(p_dist[nz])))
                surr[b] = max(0.0, (log_n - ent) / log_n)
            else:
                h_max = float(np.max(mean_amp))
                h_min = float(np.min(mean_amp))
                surr[b] = (h_max - h_min) / h_max if h_max > 0.0 else float("nan")
        return surr

    exp_phi = np.exp(1j * phi)
    mean_amp_const = float(np.mean(amp))
    if mean_amp_const <= 0.0:
        surr.fill(float("nan"))
        return surr
    for b in range(n_surrogates):
        if surrogate_method == "time_shift":
            shift = int(rng.integers(min_shift_samples, n_time - min_shift_samples + 1))
            a_s = np.roll(amp, shift, axis=-1)
        else:
            perm = random_derangement(amp.shape[0], rng=rng)
            a_s = amp[perm]
        surr[b] = float(abs(np.mean(a_s * exp_phi)) / mean_amp_const)
    return surr


def _score_surrogates(
    observed: float,
    surrogates: np.ndarray,
) -> Tuple[float, float, float, float]:
    """Compute z-score and Phipson-Smyth upper-tail p-value."""
    if surrogates.size == 0 or not np.isfinite(observed):
        return float("nan"), float("nan"), float("nan"), float("nan")
    finite = surrogates[np.isfinite(surrogates)]
    if finite.size == 0:
        return float("nan"), float("nan"), float("nan"), float("nan")
    mu = float(np.mean(finite))
    sd = float(np.std(finite, ddof=1)) if finite.size > 1 else float("nan")
    z_score = float((observed - mu) / sd) if (np.isfinite(sd) and sd > 0.0) else float("nan")
    count_ge = _count_at_least_as_extreme(finite, observed, alternative="greater")
    p_value = float((1 + count_ge) / (finite.size + 1))
    return z_score, p_value, mu, sd


def phase_amplitude_coupling(
    signal_phase: np.ndarray,
    fs: float,
    phase_band_hz: Tuple[float, float],
    amp_band_hz: Tuple[float, float],
    *,
    signal_amp: Optional[np.ndarray] = None,
    method: str = "tort_mi",
    n_bins: int = 18,
    filter_order: int = 4,
    n_surrogates: int = 200,
    surrogate_method: str = "time_shift",
    min_shift_s: Optional[float] = None,
    edge_trim_samples: int = 0,
    lags_s: Optional[Sequence[float]] = None,
    per_trial: bool = False,
    rng: RNGLike = DEFAULT_SEED,
) -> PACResult:
    """Compute phase-amplitude coupling between a phase band and an amplitude band.

    Band-pass filters ``signal_phase`` at ``phase_band_hz`` and ``signal_amp``
    (defaulting to ``signal_phase``) at ``amp_band_hz``, extracts instantaneous
    phase and amplitude via the Hilbert transform, and quantifies coupling using
    Tort et al. (2010) modulation index, Canolty et al. (2006) normalized mean
    vector length, or the heights ratio, with surrogate z-score and
    Phipson-Smyth permutation p-value.

    Args:
        signal_phase: Signal-agnostic 1-D ``(n_times,)`` or 2-D ``(n_trials, n_times)``
            finite regularly sampled series (e.g., EEG, MEG, LFP, binned/smoothed
            firing rates, or synthetic data).
        fs: Sampling rate in Hz; strictly positive.
        phase_band_hz: ``(low_hz, high_hz)`` phase-modulating band.
        amp_band_hz: ``(low_hz, high_hz)`` amplitude-modulated band.
        signal_amp: Optional finite series matching ``signal_phase.shape`` for cross-site PAC.
        method: ``"tort_mi"``, ``"canolty_mvl"``, or ``"heights_ratio"``.
        n_bins: Number of phase bins in ``[0, 2*pi)`` for Tort MI and heights ratio.
        filter_order: Butterworth filter order passed to zero-phase ``bandpass_filter``.
        n_surrogates: Number of surrogate draws (0 skips surrogate testing).
        surrogate_method: ``"time_shift"`` (circularly shifts amplitude within each
            trace to test temporal phase-amplitude alignment) or ``"trial_shuffle"``
            (permutes amplitude across exchangeable trials to test trial-specific
            coupling beyond shared event-locked transients; requires 2-D input with
            at least 2 trials).
        min_shift_s: Minimum circular shift in seconds for ``"time_shift"`` surrogates.
        edge_trim_samples: Number of samples trimmed from each end after filtering.
        lags_s: Optional sequence of time lags in seconds for lag-profile evaluation.
        per_trial: If ``True`` on 2-D ``(n_trials, n_times)`` input, compute per-trial
            mean amplitude per phase bin and average across trials before computing
            ``MI`` and ``modulation_depth`` (matching Tort's ``ModIndex.m``).
        rng: Random seed or ``Generator`` for surrogate reproducibility.

    Returns:
        :class:`PACResult` containing observed coupling metrics, surrogate statistics,
        amplitude distribution, optional lag profile, and diagnostics.

    Raises:
        TypeError: If an argument has an incompatible type (such as non-integer
            counts or invalid ``rng``/filter specification).
        ValueError: If inputs are non-finite, empty, mismatched in shape, have
            invalid sampling rate, band edges, ``method``, ``surrogate_method``,
            ``n_bins``, ``filter_order``, ``n_surrogates``, ``edge_trim_samples``,
            ``min_shift_s``, or ``lags_s``.

    References:
        Tort, A. B. L., Komorowski, R., Eichenbaum, H., & Kopell, N. (2010).
        Measuring phase-amplitude coupling between neuronal oscillations of
        different frequencies. J. Neurophysiol. 104(2), 1195-1210.
        doi:10.1152/jn.00106.2010

        Canolty, R. T., Edwards, E., Dalal, S. S., Soltani, M., Nagarajan, S. S.,
        Kirsch, H. E., Berger, M. S., Barbaro, N. M., & Knight, R. T. (2006).
        High gamma power is phase-locked to theta oscillations in human neocortex.
        Science 313(5793), 1626-1628. doi:10.1126/science.1128115

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
        zero: calculating exact p-values when permutations are randomly drawn.
        Stat. Appl. Genet. Mol. Biol. 9(1). doi:10.2202/1544-6115.1585
    """
    require_positive_fs(fs, "phase_amplitude_coupling")
    sig_p, sig_a, is_cross = _validate_signal_pair(
        signal_phase, signal_amp, "phase_amplitude_coupling"
    )
    p_band = _validate_band_hz(phase_band_hz, fs, "phase_band_hz", "phase_amplitude_coupling")
    a_band = _validate_band_hz(amp_band_hz, fs, "amp_band_hz", "phase_amplitude_coupling")
    if method not in PAC_METHODS:
        raise ValueError(
            f"phase_amplitude_coupling: method must be one of {PAC_METHODS}; got {method!r}."
        )
    if isinstance(n_bins, bool) or not isinstance(n_bins, (int, np.integer)) or int(n_bins) < 2:
        raise ValueError(f"phase_amplitude_coupling: n_bins must be >= 2; got {n_bins}.")
    if isinstance(filter_order, bool) or not isinstance(filter_order, (int, np.integer)) or int(filter_order) < 1:
        raise ValueError(f"phase_amplitude_coupling: filter_order must be an integer >= 1; got {filter_order}.")
    if (
        isinstance(n_surrogates, bool)
        or not isinstance(n_surrogates, (int, np.integer))
        or int(n_surrogates) < 0
    ):
        raise ValueError(
            f"phase_amplitude_coupling: n_surrogates must be >= 0; got {n_surrogates}."
        )
    if (
        isinstance(edge_trim_samples, bool)
        or not isinstance(edge_trim_samples, (int, np.integer))
        or int(edge_trim_samples) < 0
    ):
        raise ValueError(
            f"phase_amplitude_coupling: edge_trim_samples must be >= 0; got {edge_trim_samples}."
        )
    trim = int(edge_trim_samples)
    if 2 * trim >= sig_p.shape[-1]:
        raise ValueError(
            f"phase_amplitude_coupling: edge_trim_samples ({trim}) leaves no samples "
            f"for length {sig_p.shape[-1]}."
        )

    n_trials = sig_p.shape[0] if sig_p.ndim == 2 else None
    resolved_surr = _resolve_surrogate_method(surrogate_method, n_trials, "phase_amplitude_coupling")
    n_surr = int(n_surrogates)
    if resolved_surr == "time_shift" and n_surr > 0 and (sig_p.shape[-1] - 2 * trim) < 2:
        raise ValueError(
            "phase_amplitude_coupling: at least 2 post-trim samples are required for time_shift surrogates."
        )

    gen, seed_entropy = recorded_rng(rng, "phase_amplitude_coupling")
    phi, amp = _extract_phase_and_amp(
        sig_p, sig_a, float(fs), p_band, a_band, int(filter_order), trim
    )
    n_time = phi.shape[-1]
    if min_shift_s is not None:
        ms = float(min_shift_s)
        if not np.isfinite(ms) or ms < 0.0:
            raise ValueError(
                f"phase_amplitude_coupling: min_shift_s must be finite and >= 0; got {min_shift_s}."
            )
        min_shift_samples = max(1, int(round(ms * fs)))
    else:
        min_shift_samples = max(1, int(round(fs / p_band[0])))
    if resolved_surr == "time_shift" and min_shift_samples >= max(2, n_time // 2):
        min_shift_samples = max(1, n_time // 4)

    obs_val, mi_res, mvl_res = _pac_statistic(
        phi, amp, method, int(n_bins), per_trial=per_trial
    )

    if n_surr > 0:
        surr_vals = _run_surrogates(
            phi, amp,
            method=method,
            n_bins=int(n_bins),
            n_surrogates=n_surr,
            surrogate_method=resolved_surr,
            min_shift_samples=min_shift_samples,
            rng=gen,
            per_trial=per_trial,
        )
        z_score, p_value, surr_mean, surr_std = _score_surrogates(obs_val, surr_vals)
    else:
        z_score = float("nan")
        p_value = float("nan")
        surr_mean = float("nan")
        surr_std = float("nan")

    lags_arr: Optional[np.ndarray] = None
    lag_prof: Optional[np.ndarray] = None
    if lags_s is not None:
        lags_arr = np.asarray(lags_s, dtype=float)
        if lags_arr.ndim != 1 or lags_arr.size == 0 or not np.all(np.isfinite(lags_arr)):
            raise ValueError(
                "phase_amplitude_coupling: lags_s must be a non-empty 1-D finite sequence."
            )
        lag_prof = np.empty(lags_arr.size, dtype=float)
        for idx, tau in enumerate(lags_arr):
            ls = int(round(float(tau) * fs))
            if abs(ls) >= n_time:
                lag_prof[idx] = float("nan")
                continue
            p_sl, a_sl = _slice_for_lag(phi, amp, ls)
            val_lag, _, _ = _pac_statistic(p_sl, a_sl, method, int(n_bins))
            lag_prof[idx] = val_lag

    pref_phase = (
        mvl_res["preferred_phase_rad"]
        if method == "canolty_mvl"
        else mi_res["preferred_phase_rad"]
    )
    n_total_samples = int(phi.size)
    n_phase_cycles = float((n_total_samples / fs) * 0.5 * (p_band[0] + p_band[1]))
    amp_bw = a_band[1] - a_band[0]
    diagnostics = {
        "n_samples": int(n_time),
        "n_trials": int(n_trials) if n_trials is not None else 1,
        "is_cross_signal": is_cross,
        "n_phase_cycles": n_phase_cycles,
        "bandwidth_sufficient": bool(amp_bw >= 2.0 * p_band[1]),
        "phase_resultant_length": mvl_res["phase_resultant_length"],
        "min_shift_samples": int(min_shift_samples),
        "empty_bins": int(np.sum(mi_res["bin_counts"] == 0)),
        "surrogate_scheme": resolved_surr,
        "surrogate_seed_entropy": seed_entropy,
    }

    return PACResult(
        method=method,
        value=obs_val,
        z_score=z_score,
        p_value=p_value,
        preferred_phase_rad=pref_phase,
        mi=mi_res["mi"],
        mvl=mvl_res["mvl"],
        mvl_normalized=mvl_res["mvl_normalized"],
        heights_ratio=mi_res["heights_ratio"],
        modulation_depth=mi_res["modulation_depth"],
        amplitude_distribution=mi_res["amplitude_distribution"],
        mean_amplitude_per_bin=mi_res["mean_amplitude_per_bin"],
        bin_edges_rad=mi_res["bin_edges_rad"],
        surrogate_mean=surr_mean,
        surrogate_std=surr_std,
        surrogate_method=resolved_surr,
        n_surrogates=n_surr,
        phase_band_hz=p_band,
        amp_band_hz=a_band,
        lags_s=lags_arr,
        lag_profile=lag_prof,
        diagnostics=diagnostics,
    )


def _resolve_comodulogram_amp_bw(
    amp_bw_hz: Optional[float],
    pf: np.ndarray,
    af: np.ndarray,
    pbw: float,
    fs: float,
) -> Tuple[float, str, float, bool]:
    """Resolve explicit or auto AM sideband bandwidth and warn if narrower than required."""
    min_req_abw = 2.0 * (float(np.max(pf)) + 0.5 * pbw)
    if amp_bw_hz is None:
        abw = max(10.0, min_req_abw)
        mode = "auto"
        max_valid_abw = 2.0 * min(float(np.min(af)), 0.5 * fs - float(np.max(af)))
        if max_valid_abw > 0.0 and abw >= max_valid_abw:
            abw_clamped = 0.99 * max_valid_abw
            if abw_clamped < min_req_abw:
                warnings.warn(
                    f"comodulogram: auto amp_bw_hz={abw:g} Hz exceeds valid (0, fs/2) margin for "
                    f"amp_freqs_hz; clamping to {abw_clamped:g} Hz (< required {min_req_abw:g} Hz). "
                    "High-frequency PAC sidebands may be attenuated.",
                    UserWarning,
                    stacklevel=3,
                )
            else:
                warnings.warn(
                    f"comodulogram: auto amp_bw_hz={abw:g} Hz (10 Hz default floor) exceeds valid "
                    f"(0, fs/2) margin for amp_freqs_hz; clamping to {abw_clamped:g} Hz "
                    f"(>= required {min_req_abw:g} Hz; sideband bandwidth remains sufficient).",
                    UserWarning,
                    stacklevel=3,
                )
            abw = abw_clamped
    else:
        if isinstance(amp_bw_hz, (bool, np.bool_)):
            raise ValueError(f"comodulogram: amp_bw_hz must be finite and > 0; got {amp_bw_hz!r}.")
        abw = float(amp_bw_hz)
        if not np.isfinite(abw) or abw <= 0.0:
            raise ValueError(f"comodulogram: amp_bw_hz must be finite and > 0; got {amp_bw_hz}.")
        mode = "explicit"
    sufficient = bool(abw >= min_req_abw)
    if not sufficient and mode == "explicit":
        warnings.warn(
            f"comodulogram: amp_bw_hz={abw:g} Hz is narrower than the minimum sideband bandwidth "
            f"{min_req_abw:g} Hz (= 2 * (max(phase_freqs_hz) + 0.5 * phase_bw_hz)); high-frequency "
            "PAC sidebands will be attenuated. Pass amp_bw_hz=None for automatic sizing.",
            UserWarning,
            stacklevel=3,
        )
    return abw, mode, min_req_abw, sufficient


def comodulogram(
    signal_phase: np.ndarray,
    fs: float,
    phase_freqs_hz: Sequence[float],
    amp_freqs_hz: Sequence[float],
    *,
    signal_amp: Optional[np.ndarray] = None,
    phase_bw_hz: float = 4.0,
    amp_bw_hz: Optional[float] = None,
    method: str = "tort_mi",
    n_bins: int = 18,
    filter_order: int = 4,
    n_surrogates: int = 0,
    surrogate_method: str = "time_shift",
    min_shift_s: Optional[float] = None,
    edge_trim_samples: int = 0,
    per_trial: bool = False,
    rng: RNGLike = DEFAULT_SEED,
) -> Dict[str, Any]:
    """Compute a 2-D phase-amplitude comodulogram across frequency pairs.

    Filters and Hilbert-transforms each phase center frequency once and each
    amplitude center frequency once, then scores every ``(amp_freq, phase_freq)``
    pair with :func:`modulation_index` or :func:`mean_vector_length`.

    Args:
        signal_phase: Signal-agnostic 1-D ``(n_times,)`` or 2-D ``(n_trials, n_times)``
            finite regularly sampled series (e.g., EEG, MEG, LFP, binned/smoothed
            firing rates, or synthetic data).
        fs: Sampling rate in Hz; strictly positive.
        phase_freqs_hz: 1-D sequence of phase center frequencies in Hz.
        amp_freqs_hz: 1-D sequence of amplitude center frequencies in Hz.
        signal_amp: Optional finite series matching ``signal_phase.shape`` for cross-site PAC.
        phase_bw_hz: Full bandwidth around each phase frequency in Hz; strictly positive.
        amp_bw_hz: Full bandwidth around each amplitude frequency in Hz; strictly positive.
            When ``None`` (default), automatically sized as
            ``max(10.0, 2.0 * (max(phase_freqs_hz) + 0.5 * phase_bw_hz))`` so AM sidebands
            pass unclipped across the grid. Passing an explicit value narrower than that
            minimum preserves the requested filter bandwidth and emits a ``UserWarning``.
        method: ``"tort_mi"``, ``"canolty_mvl"``, or ``"heights_ratio"``.
        n_bins: Number of phase bins in ``[0, 2*pi)``.
        filter_order: Butterworth filter order passed to zero-phase ``bandpass_filter``.
        n_surrogates: Surrogate draws per pair (0 skips surrogate testing).
        surrogate_method: ``"time_shift"`` or ``"trial_shuffle"`` (requires 2-D input
            with at least 2 trials).
        min_shift_s: Minimum circular shift in seconds for ``"time_shift"`` surrogates.
        edge_trim_samples: Number of samples trimmed from each end after filtering.
        rng: Random seed or ``Generator`` for surrogate reproducibility.

    Returns:
        Dict with ``matrix``, ``z_scores``, ``p_values`` (pointwise), ``q_values``
        (Benjamini-Hochberg FDR across the grid), ``preferred_phase_rad`` (all shaped
        ``(n_amp, n_phase)``), ``phase_freqs_hz``, ``amp_freqs_hz``, ``method``,
        ``n_surrogates``, ``surrogate_method``, ``surrogate_scheme``, and ``diagnostics``.

    Raises:
        TypeError: If an argument has an incompatible type (such as non-integer
            counts or invalid ``rng``/filter specification).
        ValueError: If inputs are non-finite, empty, mismatched in shape, or any
            frequency band or parameter is invalid.

    References:
        Tort, A. B. L., Komorowski, R., Eichenbaum, H., & Kopell, N. (2010).
        Measuring phase-amplitude coupling between neuronal oscillations of
        different frequencies. J. Neurophysiol. 104(2), 1195-1210.
        doi:10.1152/jn.00106.2010

        Canolty, R. T., Edwards, E., Dalal, S. S., Soltani, M., Nagarajan, S. S.,
        Kirsch, H. E., Berger, M. S., Barbaro, N. M., & Knight, R. T. (2006).
        High gamma power is phase-locked to theta oscillations in human neocortex.
        Science 313(5793), 1626-1628. doi:10.1126/science.1128115

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
        zero: calculating exact p-values when permutations are randomly drawn.
        Stat. Appl. Genet. Mol. Biol. 9(1). doi:10.2202/1544-6115.1585

        Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery rate:
        a practical and powerful approach to multiple testing. J. R. Stat. Soc. B
        57(1), 289-300. doi:10.1111/j.2517-6161.1995.tb02031.x
    """
    require_positive_fs(fs, "comodulogram")
    sig_p, sig_a, is_cross = _validate_signal_pair(signal_phase, signal_amp, "comodulogram")
    pf = np.asarray(phase_freqs_hz, dtype=float)
    af = np.asarray(amp_freqs_hz, dtype=float)
    if pf.ndim != 1 or pf.size == 0 or not np.all(np.isfinite(pf)):
        raise ValueError("comodulogram: phase_freqs_hz must be a non-empty 1-D finite sequence.")
    if af.ndim != 1 or af.size == 0 or not np.all(np.isfinite(af)):
        raise ValueError("comodulogram: amp_freqs_hz must be a non-empty 1-D finite sequence.")
    pbw = float(phase_bw_hz)
    if not np.isfinite(pbw) or pbw <= 0.0:
        raise ValueError(f"comodulogram: phase_bw_hz must be finite and > 0; got {phase_bw_hz}.")
    abw, amp_bw_mode, min_req_abw, bw_sufficient = _resolve_comodulogram_amp_bw(
        amp_bw_hz, pf, af, pbw, fs
    )
    if method not in PAC_METHODS:
        raise ValueError(f"comodulogram: method must be one of {PAC_METHODS}; got {method!r}.")
    if isinstance(n_bins, bool) or not isinstance(n_bins, (int, np.integer)) or int(n_bins) < 2:
        raise ValueError(f"comodulogram: n_bins must be >= 2; got {n_bins}.")
    if isinstance(filter_order, bool) or not isinstance(filter_order, (int, np.integer)) or int(filter_order) < 1:
        raise ValueError(f"comodulogram: filter_order must be an integer >= 1; got {filter_order}.")
    if (
        isinstance(n_surrogates, bool)
        or not isinstance(n_surrogates, (int, np.integer))
        or int(n_surrogates) < 0
    ):
        raise ValueError(f"comodulogram: n_surrogates must be >= 0; got {n_surrogates}.")
    if (
        isinstance(edge_trim_samples, bool)
        or not isinstance(edge_trim_samples, (int, np.integer))
        or int(edge_trim_samples) < 0
    ):
        raise ValueError(
            f"comodulogram: edge_trim_samples must be >= 0; got {edge_trim_samples}."
        )
    trim = int(edge_trim_samples)
    if 2 * trim >= sig_p.shape[-1]:
        raise ValueError(
            f"comodulogram: edge_trim_samples ({trim}) leaves no samples for length {sig_p.shape[-1]}."
        )

    n_trials = sig_p.shape[0] if sig_p.ndim == 2 else None
    resolved_surr = _resolve_surrogate_method(surrogate_method, n_trials, "comodulogram")
    n_surr = int(n_surrogates)
    if resolved_surr == "time_shift" and n_surr > 0 and (sig_p.shape[-1] - 2 * trim) < 2:
        raise ValueError(
            "comodulogram: at least 2 post-trim samples are required for time_shift surrogates."
        )
    gen, seed_entropy = recorded_rng(rng, "comodulogram")

    phase_bands = [
        _validate_band_hz((float(f) - 0.5 * pbw, float(f) + 0.5 * pbw), fs, "phase_freqs_hz", "comodulogram")
        for f in pf
    ]
    amp_bands = [
        _validate_band_hz((float(f) - 0.5 * abw, float(f) + 0.5 * abw), fs, "amp_freqs_hz", "comodulogram")
        for f in af
    ]

    sig_p_c = _demean_traces(sig_p)
    sig_a_c = sig_p_c if sig_a is sig_p else _demean_traces(sig_a)

    phis = []
    for lo, hi in phase_bands:
        xp = bandpass_filter(sig_p_c, fs, low_cut_hz=lo, high_cut_hz=hi, order=int(filter_order), zero_phase=True, axis=-1)
        phi = np.angle(signal.hilbert(xp, axis=-1))
        phis.append(phi[..., trim:-trim] if trim > 0 else phi)

    amps = []
    for lo, hi in amp_bands:
        xa = bandpass_filter(sig_a_c, fs, low_cut_hz=lo, high_cut_hz=hi, order=int(filter_order), zero_phase=True, axis=-1)
        amp = np.abs(signal.hilbert(xa, axis=-1))
        amps.append(amp[..., trim:-trim] if trim > 0 else amp)

    n_a, n_p = len(amps), len(phis)
    matrix = np.full((n_a, n_p), np.nan, dtype=float)
    z_scores = np.full((n_a, n_p), np.nan, dtype=float)
    p_values = np.full((n_a, n_p), np.nan, dtype=float)
    pref_phases = np.full((n_a, n_p), np.nan, dtype=float)

    n_time = phis[0].shape[-1]
    if min_shift_s is not None:
        ms = float(min_shift_s)
        if not np.isfinite(ms) or ms < 0.0:
            raise ValueError(f"comodulogram: min_shift_s must be finite and >= 0; got {min_shift_s}.")
        base_min_shift = max(1, int(round(ms * fs)))
    else:
        base_min_shift = None

    for i_a, amp in enumerate(amps):
        for i_p, phi in enumerate(phis):
            val, mi_res, mvl_res = _pac_statistic(
                phi, amp, method, int(n_bins), per_trial=bool(per_trial)
            )
            matrix[i_a, i_p] = val
            pref_phases[i_a, i_p] = (
                mvl_res["preferred_phase_rad"]
                if method == "canolty_mvl"
                else mi_res["preferred_phase_rad"]
            )
            if n_surr > 0:
                ms_samples = (
                    base_min_shift
                    if base_min_shift is not None
                    else max(1, int(round(fs / phase_bands[i_p][0])))
                )
                if resolved_surr == "time_shift" and ms_samples >= max(2, n_time // 2):
                    ms_samples = max(1, n_time // 4)
                surr = _run_surrogates(
                    phi, amp,
                    method=method,
                    n_bins=int(n_bins),
                    n_surrogates=n_surr,
                    surrogate_method=resolved_surr,
                    min_shift_samples=ms_samples,
                    rng=gen,
                    per_trial=bool(per_trial),
                )
                z_s, p_s, _, _ = _score_surrogates(val, surr)
                z_scores[i_a, i_p] = z_s
                p_values[i_a, i_p] = p_s

    q_values = np.full((n_a, n_p), np.nan, dtype=float)
    if n_surr > 0:
        finite_mask = np.isfinite(p_values)
        if np.any(finite_mask):
            from ..statistics import fdr_correct
            q_values[finite_mask] = fdr_correct(p_values[finite_mask], method="bh")

    return {
        "matrix": matrix,
        "z_scores": z_scores,
        "p_values": p_values,
        "q_values": q_values,
        "preferred_phase_rad": pref_phases,
        "phase_freqs_hz": pf.copy(),
        "amp_freqs_hz": af.copy(),
        "method": method,
        "n_surrogates": n_surr,
        "surrogate_method": resolved_surr,
        "surrogate_scheme": resolved_surr,
        "diagnostics": {
            "n_samples": int(n_time),
            "n_trials": int(n_trials) if n_trials is not None else 1,
            "is_cross_signal": is_cross,
            "p_value_multiplicity": "pointwise",
            "q_value_multiplicity": "bh_fdr_across_grid",
            "surrogate_scheme": resolved_surr,
            "surrogate_seed_entropy": seed_entropy,
            "per_trial": bool(per_trial),
            "amp_bw_hz": float(abw),
            "amp_bw_mode": amp_bw_mode,
            "min_required_amp_bw_hz": float(min_req_abw),
            "bandwidth_sufficient": bw_sufficient,
        },
    }
