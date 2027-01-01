"""Time-frequency trial-averaged Morlet wavelet coherence, imaginary coherency, and wPLI.

Computes complex Morlet wavelet time-frequency representations via :func:`jnwb.complex_tfr`
on trial-aligned signal pairs ``(n_trials, n_times)`` and estimates time-frequency
magnitude-squared wavelet coherence (Lachaux et al., 2002; Torrence & Compo, 1998),
imaginary coherency (Nolte et al., 2004), and standard / debiased squared weighted
phase lag index (Vinck et al., 2011) with cone-of-influence exclusion and optional
trial-shuffle permutation significance testing (Maris, Schoffelen & Fries, 2007;
Phipson & Smyth, 2010; Benjamini & Hochberg, 1995).
"""

from __future__ import annotations

import warnings
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple, Union

import numpy as np

from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng
from .._units import _OMITTED, _check_signal_class
from ..permutation import _TIE_RTOL, _p_from_count
from ..statistics import fdr_correct
from ..tfr import complex_tfr
from ._bursts import _to_finite_float, _validate_freqs_hz, _validate_n_cycles
from ._coupling import _wpli_from_cross_spectra
from ._gp import _contains_bool_element

_SILENT_REL_FLOOR = 1e-24
_SILENT_ABS_FLOOR = 1e-300
_PHASE_ZERO_RTOL = 1e-15
_SURR_CHUNK_BYTES = 8 * 1024 * 1024


def _validate_wcoh_pair(
    x: Any,
    y: Any,
    fs: Any,
    freqs_hz: Any,
    n_cycles: Any,
    func_name: str,
) -> Tuple[np.ndarray, np.ndarray, float, np.ndarray, np.ndarray]:
    for name, val in (("x", x), ("y", y)):
        if _contains_bool_element(val):
            raise ValueError(f"{func_name}: {name} must be real numeric, not boolean.")
    try:
        rx = np.asarray(x)
        ry = np.asarray(y)
    except ValueError as exc:
        raise ValueError(f"{func_name}: x and y must be regular 2-D numeric arrays.") from exc
    for name, raw in (("x", rx), ("y", ry)):
        if raw.dtype == np.bool_ or np.iscomplexobj(raw) or not np.issubdtype(raw.dtype, np.number):
            raise ValueError(f"{func_name}: {name} must be real numeric; got dtype {raw.dtype}.")
        if raw.ndim != 2:
            raise ValueError(
                f"{func_name}: {name} must be 2-D (n_trials, n_times) for across-trial "
                f"wavelet coherence; got shape {raw.shape}."
            )
    if rx.shape != ry.shape:
        raise ValueError(
            f"{func_name}: x and y must have identical shapes; got {rx.shape} and {ry.shape}."
        )
    ax = np.asarray(rx, dtype=np.float64)
    ay = np.asarray(ry, dtype=np.float64)
    n_trials, n_times = ax.shape
    if n_trials < 2:
        raise ValueError(
            f"{func_name}: across-trial wavelet coherence is not identifiable from {n_trials} "
            "trial(s); require at least 2 trials so |W_x W_y*|^2 does not identically equal "
            "|W_x|^2 |W_y|^2."
        )
    if n_times < 4:
        raise ValueError(f"{func_name}: x and y must have at least 4 time samples; got {n_times}.")
    if not np.all(np.isfinite(ax)):
        raise ValueError(f"{func_name}: x contains non-finite values.")
    if not np.all(np.isfinite(ay)):
        raise ValueError(f"{func_name}: y contains non-finite values.")

    fs_val = _to_finite_float(fs, "fs", func_name)
    if fs_val <= 0.0:
        raise ValueError(f"{func_name}: fs must be > 0; got {fs!r}.")
    f_arr = _validate_freqs_hz(freqs_hz, fs_val, func_name)
    nc_arr = _validate_n_cycles(n_cycles, f_arr.size, func_name)
    return ax, ay, fs_val, f_arr, nc_arr


def _validate_wcoh_options(
    exclude_coi: Any,
    coi_sigma: Any,
    n_surrogates: Any,
    func_name: str,
) -> Tuple[bool, Optional[float], int]:
    if not isinstance(exclude_coi, (bool, np.bool_)):
        raise ValueError(f"{func_name}: exclude_coi must be a bool; got {exclude_coi!r}.")
    coi_sigma_val: Optional[float] = None
    if coi_sigma is not None:
        coi_sigma_val = _to_finite_float(coi_sigma, "coi_sigma", func_name)
        if coi_sigma_val <= 0.0:
            raise ValueError(f"{func_name}: coi_sigma must be > 0 or None; got {coi_sigma!r}.")
    if isinstance(n_surrogates, (bool, np.bool_)) or not isinstance(n_surrogates, (int, np.integer)):
        raise ValueError(
            f"{func_name}: n_surrogates must be a non-negative integer; got {n_surrogates!r}."
        )
    n_surr = int(n_surrogates)
    if n_surr < 0:
        raise ValueError(f"{func_name}: n_surrogates must be >= 0; got {n_surrogates!r}.")
    return bool(exclude_coi), coi_sigma_val, n_surr


def _center_and_scale_trials(arr: np.ndarray) -> Tuple[np.ndarray, float, bool]:
    """Per-trial overflow-safe median centering and max-abs scaling to [-1, 1].

    Returns ``(scaled, silent_power_floor, is_flat)``. Subtracting a constant per
    trial is exact for admissibility-corrected Morlet wavelets while preventing
    catastrophic cancellation on large DC offsets and overflow at float64 extremes.
    """
    abs_max = float(np.max(np.abs(arr)))
    if not np.isfinite(abs_max) or abs_max <= 0.0:
        return np.zeros_like(arr, dtype=np.float64), _SILENT_ABS_FLOOR, True
    unit = arr / abs_max
    med = np.median(unit, axis=-1, keepdims=True)
    centered = unit - med
    scale = float(np.max(np.abs(centered)))
    if not np.isfinite(scale) or scale <= 0.0:
        return np.zeros_like(arr, dtype=np.float64), _SILENT_ABS_FLOOR, True
    scaled = centered / scale
    med_sq = float(np.median(scaled ** 2))
    energy_ref = med_sq if (np.isfinite(med_sq) and med_sq > 0.0) else 1.0
    p_floor = max(_SILENT_ABS_FLOOR, _SILENT_REL_FLOOR * energy_ref)
    return scaled, p_floor, False


def _row_normalized_wpli(sxy_rows: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Scale each row of ``(n_cells, n_trials)`` cross-spectra before ``_wpli_from_cross_spectra``."""
    row_max = np.max(np.abs(sxy_rows), axis=1, keepdims=True)
    safe = np.where(row_max > 0.0, row_max, 1.0)
    return _wpli_from_cross_spectra(sxy_rows / safe, np)


def _compute_observed_maps(
    wx: np.ndarray,
    wy: np.ndarray,
    coi_mask: np.ndarray,
    px_floor: float,
    py_floor: float,
) -> Dict[str, Any]:
    """Compute time-frequency coherence, imaginary coherency, phase diff, and wPLI."""
    n_trials, n_freqs, n_times = wx.shape
    pxx = np.mean(wx.real ** 2 + wx.imag ** 2, axis=0)
    pyy = np.mean(wy.real ** 2 + wy.imag ** 2, axis=0)
    valid_mask = coi_mask & np.isfinite(pxx) & np.isfinite(pyy) & (pxx > px_floor) & (pyy > py_floor)

    coherence = np.full((n_freqs, n_times), np.nan, dtype=np.float64)
    imag_coherency = np.full((n_freqs, n_times), np.nan, dtype=np.float64)
    wpli = np.full((n_freqs, n_times), np.nan, dtype=np.float64)
    wpli_deb = np.full((n_freqs, n_times), np.nan, dtype=np.float64)
    phase_diff = np.full((n_freqs, n_times), np.nan, dtype=np.float64)

    valid_idx = np.flatnonzero(valid_mask)
    n_valid = int(valid_idx.size)
    if n_valid == 0:
        return {
            "coherence": coherence,
            "imag_coherency": imag_coherency,
            "wpli": wpli,
            "wpli_debiased_sq": wpli_deb,
            "phase_diff": phase_diff,
            "valid_mask": valid_mask,
            "pxx": pxx,
            "pyy": pyy,
            "valid_idx": valid_idx,
        }

    # Normalize each valid (f, t) row by sqrt(P_xx) and sqrt(P_yy) so C_xy = mean(wx * conj(wy))
    # directly with zero possibility of P_xx * P_yy underflow/overflow; positive scalar row scaling
    # leaves _row_normalized_wpli and phase_diff invariant.
    wx_v = np.ascontiguousarray(np.moveaxis(wx, 0, -1).reshape(n_freqs * n_times, n_trials)[valid_idx])
    wy_v = np.ascontiguousarray(np.moveaxis(wy, 0, -1).reshape(n_freqs * n_times, n_trials)[valid_idx])
    wx_v = wx_v / np.sqrt(pxx.ravel()[valid_idx])[:, None]
    wy_v = wy_v / np.sqrt(pyy.ravel()[valid_idx])[:, None]

    coh_v = np.empty(n_valid, dtype=np.float64)
    icoh_v = np.empty(n_valid, dtype=np.float64)
    wpli_v = np.empty(n_valid, dtype=np.float64)
    deb_v = np.empty(n_valid, dtype=np.float64)
    ph_v = np.full(n_valid, np.nan, dtype=np.float64)

    chunk = max(1, _SURR_CHUNK_BYTES // max(1, n_trials * 16))
    for start in range(0, n_valid, chunk):
        stop = min(start + chunk, n_valid)
        sxy_c = wx_v[start:stop] * np.conj(wy_v[start:stop])
        cxy_mean = np.mean(sxy_c, axis=1)
        mag_sq = cxy_mean.real ** 2 + cxy_mean.imag ** 2
        coh_v[start:stop] = np.clip(mag_sq, 0.0, 1.0)
        icoh_v[start:stop] = np.clip(cxy_mean.imag, -1.0, 1.0)
        nonzero_mean = np.sqrt(mag_sq) > _PHASE_ZERO_RTOL
        if np.any(nonzero_mean):
            ph_v[start:stop][nonzero_mean] = np.angle(cxy_mean[nonzero_mean])
        w_c, d_c = _row_normalized_wpli(sxy_c)
        wpli_v[start:stop] = w_c
        deb_v[start:stop] = d_c

    coherence.ravel()[valid_idx] = coh_v
    imag_coherency.ravel()[valid_idx] = icoh_v
    wpli.ravel()[valid_idx] = wpli_v
    wpli_deb.ravel()[valid_idx] = deb_v
    phase_diff.ravel()[valid_idx] = ph_v

    return {
        "coherence": coherence,
        "imag_coherency": imag_coherency,
        "wpli": wpli,
        "wpli_debiased_sq": wpli_deb,
        "phase_diff": phase_diff,
        "valid_mask": valid_mask,
        "pxx": pxx,
        "pyy": pyy,
        "valid_idx": valid_idx,
        "wx_v": wx_v,
        "wy_v": wy_v,
        "coh_v": coh_v,
        "deb_v": deb_v,
    }


def _run_trial_shuffle_surrogates(
    wx_v: np.ndarray,
    wy_v: np.ndarray,
    obs_coh_v: np.ndarray,
    obs_deb_v: np.ndarray,
    valid_idx: np.ndarray,
    shape_ft: Tuple[int, int],
    n_surr: int,
    gen: np.random.Generator,
) -> Dict[str, Any]:
    """Trial-shuffle surrogates preserving per-trial spectra and stimulus-locked ERPs."""
    n_valid, n_trials = wx_v.shape
    coh_counts = np.zeros(n_valid, dtype=np.int64)
    deb_counts = np.zeros(n_valid, dtype=np.int64)
    surr_coh_sum = np.zeros(n_valid, dtype=np.float64)
    surr_deb_sum = np.zeros(n_valid, dtype=np.float64)

    coh_tol = _TIE_RTOL * np.abs(obs_coh_v)
    deb_tol = _TIE_RTOL * np.abs(obs_deb_v)
    obs_max_coh = float(np.nanmax(obs_coh_v))
    obs_max_deb = float(np.nanmax(obs_deb_v))
    max_coh_tol = _TIE_RTOL * abs(obs_max_coh)
    max_deb_tol = _TIE_RTOL * abs(obs_max_deb)
    global_coh_count = 0
    global_deb_count = 0

    chunk = max(1, _SURR_CHUNK_BYTES // max(1, n_trials * 16))
    wy_v_conj = np.conj(wy_v)

    for _ in range(n_surr):
        perm = gen.permutation(n_trials)
        b_max_coh = -np.inf
        b_max_deb = -np.inf
        for start in range(0, n_valid, chunk):
            stop = min(start + chunk, n_valid)
            sxy_b = wx_v[start:stop] * wy_v_conj[start:stop][:, perm]
            cxy_mean_b = np.mean(sxy_b, axis=1)
            coh_b = np.clip(cxy_mean_b.real ** 2 + cxy_mean_b.imag ** 2, 0.0, 1.0)
            _, deb_b = _row_normalized_wpli(sxy_b)

            coh_counts[start:stop] += (coh_b >= obs_coh_v[start:stop] - coh_tol[start:stop])
            deb_counts[start:stop] += (deb_b >= obs_deb_v[start:stop] - deb_tol[start:stop])
            surr_coh_sum[start:stop] += coh_b
            surr_deb_sum[start:stop] += deb_b

            cmax = float(np.max(coh_b))
            dmax = float(np.max(deb_b))
            if cmax > b_max_coh:
                b_max_coh = cmax
            if dmax > b_max_deb:
                b_max_deb = dmax

        if b_max_coh >= obs_max_coh - max_coh_tol:
            global_coh_count += 1
        if b_max_deb >= obs_max_deb - max_deb_tol:
            global_deb_count += 1

    p_coh_v = (1.0 + coh_counts) / float(n_surr + 1)
    p_deb_v = (1.0 + deb_counts) / float(n_surr + 1)
    q_coh_v = np.asarray(fdr_correct(p_coh_v, method="bh"), dtype=np.float64)
    q_deb_v = np.asarray(fdr_correct(p_deb_v, method="bh"), dtype=np.float64)

    p_coherence = np.full(shape_ft, np.nan, dtype=np.float64)
    q_coherence = np.full(shape_ft, np.nan, dtype=np.float64)
    p_wpli = np.full(shape_ft, np.nan, dtype=np.float64)
    q_wpli = np.full(shape_ft, np.nan, dtype=np.float64)
    surr_coh_mean = np.full(shape_ft, np.nan, dtype=np.float64)
    surr_deb_mean = np.full(shape_ft, np.nan, dtype=np.float64)

    p_coherence.ravel()[valid_idx] = p_coh_v
    q_coherence.ravel()[valid_idx] = q_coh_v
    p_wpli.ravel()[valid_idx] = p_deb_v
    q_wpli.ravel()[valid_idx] = q_deb_v
    surr_coh_mean.ravel()[valid_idx] = surr_coh_sum / float(n_surr)
    surr_deb_mean.ravel()[valid_idx] = surr_deb_sum / float(n_surr)

    return {
        "p_coherence": p_coherence,
        "q_coherence": q_coherence,
        "p_wpli": p_wpli,
        "q_wpli": q_wpli,
        "p_global_coherence": float(_p_from_count(global_coh_count, n_surr, "greater")),
        "p_global_wpli": float(_p_from_count(global_deb_count, n_surr, "greater")),
        "surrogate_coherence_mean": surr_coh_mean,
        "surrogate_wpli_debiased_sq_mean": surr_deb_mean,
    }


@dataclass
class WaveletCoherenceResult(DictAccessMixin):
    """Result of :func:`wavelet_coherence`.

    Supports both attribute access (``res.coherence``) and dictionary-style
    access (``res["coherence"]``).

    Attributes:
        freqs_hz: 1-D frequency grid in Hz, shape ``(n_freqs,)``.
        times_s: 1-D relative time grid in seconds, shape ``(n_times,)``.
        coherence: Magnitude-squared across-trial wavelet coherence
            ``|mean(S_xy)|^2 / (P_xx P_yy)`` in ``[0, 1]``, shape
            ``(n_freqs, n_times)`` (``NaN`` outside ``valid_mask``).
        imag_coherency: Signed imaginary part of complex wavelet coherency
            ``Im(mean(S_xy)) / sqrt(P_xx P_yy)`` in ``[-1, 1]`` (positive when
            ``x`` leads ``y`` by phase in ``(0, pi)``), shape ``(n_freqs, n_times)``.
        wpli: Time-frequency weighted phase lag index across trials in ``[0, 1]``,
            shape ``(n_freqs, n_times)``. Unsigned (carries no lead/lag sign).
        wpli_debiased_sq: Time-frequency debiased squared wPLI across trials
            (Vinck et al., 2011; can take small negative values under the null),
            shape ``(n_freqs, n_times)``.
        phase_diff: Circular mean cross-spectral phase difference
            ``angle(mean(S_xy))`` in ``(-pi, pi]`` (positive when ``x`` leads
            ``y``; ``NaN`` when invalid or ``|mean(S_xy)|`` vanishes), shape
            ``(n_freqs, n_times)``.
        coi_mask: Boolean cone-of-influence mask, shape ``(n_freqs, n_times)``.
            ``True`` inside the valid region (all ``True`` when
            ``exclude_coi=False``).
        valid_mask: Boolean mask of ``(f, t)`` cells inside ``coi_mask`` with
            non-silent auto-power in both ``x`` and ``y``, shape
            ``(n_freqs, n_times)``.
        p_coherence: Pointwise one-sided (``greater``) trial-shuffle
            Phipson-Smyth p-values for ``coherence`` (``NaN`` outside
            ``valid_mask`` or when ``n_surrogates == 0``), shape
            ``(n_freqs, n_times)``.
        q_coherence: Benjamini-Hochberg FDR-adjusted p-values across all valid
            ``(f, t)`` cells for ``coherence``, shape ``(n_freqs, n_times)``.
        p_wpli: Pointwise one-sided (``greater``) trial-shuffle Phipson-Smyth
            p-values for ``wpli_debiased_sq``, shape ``(n_freqs, n_times)``.
        q_wpli: Benjamini-Hochberg FDR-adjusted p-values across all valid
            ``(f, t)`` cells for ``wpli_debiased_sq``, shape
            ``(n_freqs, n_times)``.
        p_global_coherence: Global max-statistic FWER one-sided p-value for
            ``max(coherence[valid_mask])`` across trial-shuffle surrogates.
        p_global_wpli: Global max-statistic FWER one-sided p-value for
            ``max(wpli_debiased_sq[valid_mask])`` across trial-shuffle surrogates.
        surrogate_coherence_mean: Mean trial-shuffle surrogate coherence at each
            ``(f, t)`` cell (captures both finite-trial bias and any shared
            stimulus-locked evoked coherence), shape ``(n_freqs, n_times)``.
        surrogate_wpli_debiased_sq_mean: Mean trial-shuffle surrogate debiased
            squared wPLI at each ``(f, t)`` cell, shape ``(n_freqs, n_times)``.
        n_trials: Number of aligned trials ``K``.
        n_surrogates: Number of trial-shuffle surrogates evaluated.
        n_usable_freqs: Count of frequency bins with at least one valid cell.
        n_usable_ft_cells: Total count of valid ``(f, t)`` cells.
        flat_signal: ``True`` if either ``x`` or ``y`` has zero within-trial
            variation on every trial.
        all_coi_masked: ``True`` if ``exclude_coi=True`` masked every sample at
            every requested frequency.
        seed_entropy: Integer seed entropy that reproduces the surrogate draws
            via ``rng=result.seed_entropy``.
        params: Recorded call parameters.
    """

    freqs_hz: np.ndarray
    times_s: np.ndarray
    coherence: np.ndarray
    imag_coherency: np.ndarray
    wpli: np.ndarray
    wpli_debiased_sq: np.ndarray
    phase_diff: np.ndarray
    coi_mask: np.ndarray
    valid_mask: np.ndarray
    p_coherence: np.ndarray
    q_coherence: np.ndarray
    p_wpli: np.ndarray
    q_wpli: np.ndarray
    p_global_coherence: float
    p_global_wpli: float
    surrogate_coherence_mean: np.ndarray
    surrogate_wpli_debiased_sq_mean: np.ndarray
    n_trials: int
    n_surrogates: int
    n_usable_freqs: int
    n_usable_ft_cells: int
    flat_signal: bool
    all_coi_masked: bool
    seed_entropy: int
    params: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize all fields to JSON-friendly Python builtins."""
        return {
            "freqs_hz": self.freqs_hz.tolist(),
            "times_s": self.times_s.tolist(),
            "coherence": self.coherence.tolist(),
            "imag_coherency": self.imag_coherency.tolist(),
            "wpli": self.wpli.tolist(),
            "wpli_debiased_sq": self.wpli_debiased_sq.tolist(),
            "phase_diff": self.phase_diff.tolist(),
            "coi_mask": self.coi_mask.tolist(),
            "valid_mask": self.valid_mask.tolist(),
            "p_coherence": self.p_coherence.tolist(),
            "q_coherence": self.q_coherence.tolist(),
            "p_wpli": self.p_wpli.tolist(),
            "q_wpli": self.q_wpli.tolist(),
            "p_global_coherence": float(self.p_global_coherence),
            "p_global_wpli": float(self.p_global_wpli),
            "surrogate_coherence_mean": self.surrogate_coherence_mean.tolist(),
            "surrogate_wpli_debiased_sq_mean": self.surrogate_wpli_debiased_sq_mean.tolist(),
            "n_trials": int(self.n_trials),
            "n_surrogates": int(self.n_surrogates),
            "n_usable_freqs": int(self.n_usable_freqs),
            "n_usable_ft_cells": int(self.n_usable_ft_cells),
            "flat_signal": bool(self.flat_signal),
            "all_coi_masked": bool(self.all_coi_masked),
            "seed_entropy": self.seed_entropy,
            "params": deepcopy(self.params),
        }


def wavelet_coherence(
    x: np.ndarray,
    y: np.ndarray,
    fs: float,
    freqs_hz: Any,
    *,
    n_cycles: Union[float, np.ndarray] = 5.0,
    exclude_coi: bool = True,
    coi_sigma: Optional[float] = None,
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Union[str, Tuple[str, str]] = _OMITTED,
) -> WaveletCoherenceResult:
    r"""Compute time-frequency across-trial Morlet wavelet coherence, imaginary coherency, and wPLI.

    Computes complex Morlet time-frequency representations :math:`W_x(k, f, t)`
    and :math:`W_y(k, f, t)` for trial-aligned continuous signals ``x`` and ``y``
    of shape ``(n_trials, n_times)`` via :func:`jnwb.complex_tfr`, forms the
    trial-wise cross-wavelet spectrum :math:`S_{xy}(k, f, t) = W_x(k, f, t)\overline{W_y(k, f, t)}`,
    and averages across trials at each ``(f, t)`` point without additional
    time-scale smoothing (Lachaux et al., 2002):

    .. math::
        C_{xy}(f, t) = \frac{\frac{1}{K}\sum_{k=1}^K S_{xy}(k, f, t)}
                            {\sqrt{\left(\frac{1}{K}\sum_{k=1}^K |W_x(k, f, t)|^2\right)
                                   \left(\frac{1}{K}\sum_{k=1}^K |W_y(k, f, t)|^2\right)}}

    Reporting four complementary time-frequency quantities:

    - ``coherence`` (:math:`|C_{xy}(f, t)|^2 \in [0, 1]`): magnitude-squared
      wavelet coherence (sensitive to both lagged and zero-lag coupling, and
      carrying a finite-trial null expectation near :math:`1/K` for independent
      Gaussian trials).
    - ``imag_coherency`` (:math:`\mathrm{Im}\,C_{xy}(f, t) \in [-1, 1]`):
      imaginary coherency (Nolte et al., 2004), which has zero expectation under
      instantaneous zero-lag mixing; positive when ``x`` leads ``y`` by wrapped
      phase in :math:`(0, \pi)` (matching :func:`jnwb.imaginary_coherency` and
      :func:`jnwb.phase_slope_index`).
    - ``wpli`` and ``wpli_debiased_sq``: standard and debiased squared weighted
      phase lag index across trials (Vinck et al., 2011), reducing sensitivity
      to zero-lag volume conduction; unsigned (do not infer lead/lag direction
      from ``wpli``). Neither ``imag_coherency`` nor ``wpli`` confers immunity
      to non-zero-lag common input, source mixing, filter delay, or
      reference-induced phase structure; re-reference upstream where needed.
    - ``phase_diff``: circular mean cross-spectral phase difference
      :math:`\arg(\bar{S}_{xy}(f, t)) \in [-\pi, \pi]`.

    **Statistical null and evoked-response qualification:** When
    ``n_surrogates > 0``, trial indices of ``y`` are uniformly permuted relative
    to ``x`` (adapting the trial-permutation framework of Maris, Schoffelen &
    Fries, 2007 to a single-condition independence null). Trial shuffling
    preserves both each channel's exact single-trial power spectrum and any
    deterministic stimulus-locked evoked response (ERP), so
    ``surrogate_coherence_mean`` estimates the combined finite-trial bias and
    evoked-coherence baseline while ``p_coherence``, ``p_wpli``,
    ``p_global_coherence``, and ``p_global_wpli`` test specifically for
    trial-by-trial induced co-fluctuation above that null. To remove
    phase-locked evoked components from the raw coupling maps themselves,
    subtract the across-trial mean ERP before calling this function. Adjacent
    Morlet ``(f, t)`` bins are strongly positively correlated: ``q_coherence``
    and ``q_wpli`` apply Benjamini-Hochberg FDR (which assumes independence or
    PRDS across bins, not arbitrary dependence), whereas ``p_global_coherence``
    and ``p_global_wpli`` provide exact finite-sample family-wise error control
    (max-statistic FWER) for the global null across the entire time-frequency
    plane regardless of bin correlation. Uniform permutations with replacement
    sample from :math:`K!` distinct pairings (including the identity), so very
    small trial counts (e.g. ``K = 2``) have coarse null granularity and cannot
    reach small p-values.

    **Scope vs single-trial wavelet coherence:** This function computes
    *across-trial* wavelet coherence (Lachaux et al., 2002) using
    :func:`jnwb.complex_tfr` (amplitude normalization and full-kernel-support
    COI by default; see Torrence & Compo, 1998 in ``docs/references.md``) and
    requires 2-D ``(n_trials, n_times)`` arrays with ``n_trials >= 2``;
    single-trial time- and scale-smoothed wavelet coherence is a distinct
    estimator not implemented here.

    Args:
        x: 2-D real numeric array of shape ``(n_trials, n_times)`` with
            ``n_trials >= 2`` and ``n_times >= 4``.
        y: 2-D real numeric array matching ``x.shape``.
        fs: Sampling rate in Hz (strictly positive finite scalar).
        freqs_hz: Strictly increasing 1-D array of center frequencies in Hz,
            all strictly inside ``(0, fs / 2)``.
        n_cycles: Positive scalar or 1-D array matching ``freqs_hz`` specifying
            Morlet wavelet cycles per frequency (default ``5.0``).
        exclude_coi: Mask samples outside :func:`jnwb.complex_tfr`'s cone of
            influence as ``NaN`` (default ``True``).
        coi_sigma: Optional COI half-width multiplier forwarded to
            :func:`jnwb.complex_tfr` (default ``None``, exact kernel support).
        n_surrogates: Number of trial-shuffle surrogates (``0`` skips surrogate
            testing; required keyword).
        rng: Random seed (``int``), ``numpy.random.Generator``, or ``None`` for
            fresh OS entropy. Reproducible via ``result.seed_entropy``.
        signal_class: Signal class label (e.g. ``"lfp"``, ``"eeg"``, ``"meg"``,
            ``"ieeg"``, ``"muae"``, ``"spikes"``, ``"generic"``) or a matching
            2-tuple ``(class_x, class_y)``. Mixed classes raise ``ValueError``.

    Returns:
        :class:`WaveletCoherenceResult` with time-frequency coupling maps,
        masks, optional trial-shuffle p/q maps, global max-statistic FWER
        p-values, and surrogate baseline maps.

    Raises:
        ValueError: On non-numeric/boolean/complex/non-finite inputs, non-2-D
            or mismatched shapes, ``n_trials < 2``, ``n_times < 4``, invalid
            ``fs``/``freqs_hz``/``n_cycles``/``exclude_coi``/``coi_sigma``/
            ``n_surrogates``, or invalid/mixed ``signal_class``.
        TypeError: On omitted ``n_surrogates`` or invalid ``rng`` type.
        IndexError: Propagated from :func:`jnwb.complex_tfr` on invalid
            time-axis indexing.

    References:
        Lachaux, J.-P., Lutz, A., Rudrauf, D., Cosmelli, D., Le Van Quyen, M.,
        Martinerie, J., & Varela, F. (2002). Estimating the time-course of
        coherence between single-trial brain signals: an introduction to wavelet
        coherence. *Neurophysiologie Clinique / Clinical Neurophysiology*,
        32(3), 157-174. doi:10.1016/S0987-7053(02)00301-5

        Torrence, C., & Compo, G. P. (1998). A practical guide to wavelet
        analysis. *Bulletin of the American Meteorological Society*, 79(1),
        61-78. doi:10.1175/1520-0477(1998)079<0061:APGTWA>2.0.CO;2

        Nolte, G., Bai, O., Wheaton, L., Mari, Z., Vorbach, S., & Hallett, M.
        (2004). Identifying true brain interaction from EEG data using the
        imaginary part of coherency. *Clinical Neurophysiology*, 115(10),
        2292-2307. doi:10.1016/j.clinph.2004.04.029

        Vinck, M., Oostenveld, R., van Wingerden, M., Battaglia, F., &
        Pennartz, C. M. A. (2011). An improved index of phase-synchronization
        for electrophysiological data in the presence of volume-conduction,
        noise and sample-size bias. *NeuroImage*, 55(4), 1548-1565.
        doi:10.1016/j.neuroimage.2011.01.055

        Maris, E., Schoffelen, J.-M., & Fries, P. (2007). Nonparametric
        statistical testing of coherence differences. *Journal of Neuroscience
        Methods*, 163(1), 161-175. doi:10.1016/j.jneumeth.2007.02.011

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
        zero: calculating exact p-values when permutations are randomly drawn.
        *Statistical Applications in Genetics and Molecular Biology*, 9(1).
        doi:10.2202/1544-6115.1585

        Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery
        rate: a practical and powerful approach to multiple testing. *Journal of
        the Royal Statistical Society: Series B*, 57(1), 289-300.
        doi:10.1111/j.2517-6161.1995.tb02031.x
    """
    func_name = "wavelet_coherence"
    _check_signal_class(func_name, signal_class, 2)
    ax, ay, fs_val, f_arr, nc_arr = _validate_wcoh_pair(x, y, fs, freqs_hz, n_cycles, func_name)
    excl_coi, coi_sigma_val, n_surr = _validate_wcoh_options(
        exclude_coi, coi_sigma, n_surrogates, func_name
    )
    gen, entropy = recorded_rng(rng, func_name)

    n_trials, n_times = ax.shape
    n_freqs = int(f_arr.size)
    shape_ft = (n_freqs, n_times)
    times_s = np.arange(n_times, dtype=np.float64) / fs_val

    x_scaled, px_floor, x_flat = _center_and_scale_trials(ax)
    y_scaled, py_floor, y_flat = _center_and_scale_trials(ay)
    flat_signal = x_flat or y_flat

    tfr_x = complex_tfr(
        x_scaled,
        fs_val,
        freqs_hz=f_arr,
        n_cycles=nc_arr,
        time_axis=-1,
        normalization="amplitude",
        coi_sigma=coi_sigma_val,
    )
    coi_raw = np.asarray(tfr_x.coi_mask[0], dtype=bool)
    coi_mask = coi_raw if excl_coi else np.ones(shape_ft, dtype=bool)
    all_coi_masked = bool(excl_coi and not np.any(coi_raw))

    params: Dict[str, Any] = {
        "fs": fs_val,
        "n_freqs": n_freqs,
        "n_cycles": deepcopy(nc_arr.tolist()),
        "exclude_coi": excl_coi,
        "coi_sigma": coi_sigma_val,
        "n_surrogates": n_surr,
        "surrogate_scheme": None if n_surr == 0 else "trial_shuffle",
        "surrogate_seed_entropy": int(entropy),
        "signal_class": None if signal_class is _OMITTED else signal_class,
    }

    nan_map = lambda: np.full(shape_ft, np.nan, dtype=np.float64)

    if flat_signal or all_coi_masked:
        return WaveletCoherenceResult(
            freqs_hz=f_arr.copy(),
            times_s=times_s,
            coherence=nan_map(),
            imag_coherency=nan_map(),
            wpli=nan_map(),
            wpli_debiased_sq=nan_map(),
            phase_diff=nan_map(),
            coi_mask=coi_mask,
            valid_mask=np.zeros(shape_ft, dtype=bool),
            p_coherence=nan_map(),
            q_coherence=nan_map(),
            p_wpli=nan_map(),
            q_wpli=nan_map(),
            p_global_coherence=float("nan"),
            p_global_wpli=float("nan"),
            surrogate_coherence_mean=nan_map(),
            surrogate_wpli_debiased_sq_mean=nan_map(),
            n_trials=n_trials,
            n_surrogates=n_surr,
            n_usable_freqs=0,
            n_usable_ft_cells=0,
            flat_signal=flat_signal,
            all_coi_masked=all_coi_masked,
            seed_entropy=int(entropy),
            params=params,
        )

    # Suppress duplicate coi_sigma RuntimeWarning already emitted on tfr_x.
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*coi_sigma.*", category=RuntimeWarning)
        tfr_y = complex_tfr(
            y_scaled,
            fs_val,
            freqs_hz=f_arr,
            n_cycles=nc_arr,
            time_axis=-1,
            normalization="amplitude",
            coi_sigma=coi_sigma_val,
        )

    obs = _compute_observed_maps(tfr_x.z, tfr_y.z, coi_mask, px_floor, py_floor)
    valid_mask = obs["valid_mask"]
    valid_idx = obs["valid_idx"]
    n_usable_ft = int(valid_idx.size)
    n_usable_freqs = int(np.sum(np.any(valid_mask, axis=1)))

    if n_surr > 0 and n_usable_ft > 0:
        surr = _run_trial_shuffle_surrogates(
            wx_v=obs["wx_v"],
            wy_v=obs["wy_v"],
            obs_coh_v=obs["coh_v"],
            obs_deb_v=obs["deb_v"],
            valid_idx=valid_idx,
            shape_ft=shape_ft,
            n_surr=n_surr,
            gen=gen,
        )
    else:
        surr = {
            "p_coherence": nan_map(),
            "q_coherence": nan_map(),
            "p_wpli": nan_map(),
            "q_wpli": nan_map(),
            "p_global_coherence": float("nan"),
            "p_global_wpli": float("nan"),
            "surrogate_coherence_mean": nan_map(),
            "surrogate_wpli_debiased_sq_mean": nan_map(),
        }

    return WaveletCoherenceResult(
        freqs_hz=f_arr.copy(),
        times_s=times_s,
        coherence=obs["coherence"],
        imag_coherency=obs["imag_coherency"],
        wpli=obs["wpli"],
        wpli_debiased_sq=obs["wpli_debiased_sq"],
        phase_diff=obs["phase_diff"],
        coi_mask=coi_mask,
        valid_mask=valid_mask,
        p_coherence=surr["p_coherence"],
        q_coherence=surr["q_coherence"],
        p_wpli=surr["p_wpli"],
        q_wpli=surr["q_wpli"],
        p_global_coherence=surr["p_global_coherence"],
        p_global_wpli=surr["p_global_wpli"],
        surrogate_coherence_mean=surr["surrogate_coherence_mean"],
        surrogate_wpli_debiased_sq_mean=surr["surrogate_wpli_debiased_sq_mean"],
        n_trials=n_trials,
        n_surrogates=n_surr,
        n_usable_freqs=n_usable_freqs,
        n_usable_ft_cells=n_usable_ft,
        flat_signal=False,
        all_coi_masked=False,
        seed_entropy=int(entropy),
        params=params,
    )
