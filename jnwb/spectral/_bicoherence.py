"""Bispectral and squared bicoherence analysis for quadratic phase coupling.

Implements the bispectrum, Kim & Powers (1979) Cauchy-Schwarz squared bicoherence
(and optional skewness-normalized bicoherence), biphase, and self-harmonic diagonal
``(f, f) -> 2f`` across 1-D or 2-D regularly sampled real signals, with optional
trial-level Fourier phase-randomized stationary linear Gaussian surrogates
(Theiler et al., 1992), Phipson-Smyth permutation p-values (Phipson & Smyth, 2010),
and Benjamini-Hochberg FDR adjustment (Benjamini & Hochberg, 1995).

References
----------
Kim, Y. C., & Powers, E. J. (1979). Digital bispectral analysis and its applications
to nonlinear wave interactions. IEEE Transactions on Plasma Science, 7(2), 120-131.
https://doi.org/10.1109/TPS.1979.4317207

Theiler, J., Eubank, S., Longtin, A., Galdrikian, B., & Farmer, J. D. (1992).
Testing for nonlinearity in time series: the method of surrogate data. Physica D:
Nonlinear Phenomena, 58(1-4), 77-94. https://doi.org/10.1016/0167-2789(92)90102-S

Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be zero:
calculating exact p-values when permutations are randomly drawn. Statistical
Applications in Genetics and Molecular Biology, 9(1).
https://doi.org/10.2202/1544-6115.1585

Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery rate: a
practical and powerful approach to multiple testing. Journal of the Royal Statistical
Society Series B, 57(1), 289-300. https://doi.org/10.1111/j.2517-6161.1995.tb02031.x
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.signal import get_window

from .._dictlike import DictAccessMixin
from .._rng import DEFAULT_SEED, RNGLike, recorded_rng, resolve_rng
from .._units import _OMITTED, _check_signal_class
from ..permutation import _p_from_count, _tie_width
from ..statistics import fdr_correct
from ._bursts import _to_finite_float
from ._gp import _contains_bool_element

_VALID_DETRENDS = ("constant", "linear", "none")
_VALID_NORMALIZATIONS = ("kim_powers", "skewness")
_MIN_NPERSEG = 6
_DUST_EPS_FACTOR = 16.0
_BIN_REL_FLOOR = (64.0 * np.finfo(np.float64).eps) ** 2
_BIN_ABS_FLOOR = 1e-300
_DENOM_REL_FLOOR = 1e-30
_DENOM_ABS_FLOOR = 1e-300
_BIPHASE_ZERO_RTOL = 1e-15
_PEAK_TIE_RTOL = 1e-12
_FREQ_TOL_REL = 1e-12
_CHUNK_ELEMS = 512 * 1024


def _is_exact_int(val: Any) -> bool:
    return not isinstance(val, (bool, np.bool_)) and isinstance(val, (int, np.integer))


def _validate_bicoherence_data(data: Any, fs: Any, func_name: str) -> tuple[np.ndarray, float, bool]:
    if np.ma.isMaskedArray(data):
        raise ValueError(f"{func_name}: masked arrays are not supported for data.")
    if _contains_bool_element(data):
        raise ValueError(f"{func_name}: data must be real numeric, not boolean.")
    try:
        raw = np.asarray(data)
    except ValueError as exc:
        raise ValueError(f"{func_name}: data must be a regular 1-D or 2-D numeric array.") from exc
    if raw.dtype == np.bool_ or np.iscomplexobj(raw) or not np.issubdtype(raw.dtype, np.number):
        raise ValueError(f"{func_name}: data must be real numeric; got dtype {raw.dtype}.")
    if raw.ndim not in (1, 2):
        raise ValueError(
            f"{func_name}: data must be 1-D (n_times,) or 2-D (n_trials, n_times); got shape {raw.shape}."
        )
    arr = np.asarray(raw, dtype=np.float64)
    if arr.size == 0 or arr.shape[-1] < _MIN_NPERSEG:
        raise ValueError(
            f"{func_name}: data must have at least {_MIN_NPERSEG} time samples; got shape {arr.shape}."
        )
    if raw.ndim == 2 and arr.shape[0] < 1:
        raise ValueError(f"{func_name}: data must have at least 1 trial; got shape {arr.shape}.")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{func_name}: data contains non-finite values.")

    fs_val = _to_finite_float(fs, "fs", func_name)
    if fs_val <= 0.0:
        raise ValueError(f"{func_name}: fs must be > 0; got {fs!r}.")

    is_1d = raw.ndim == 1
    data_2d = arr[np.newaxis, :] if is_1d else arr
    return data_2d, fs_val, is_1d


def _validate_segmentation(
    n_trials: int,
    n_times: int,
    fs_val: float,
    nperseg: Any,
    noverlap: Any,
    func_name: str,
) -> tuple[int, int, int]:
    if nperseg is None:
        target = int(fs_val) if fs_val >= _MIN_NPERSEG else n_times
        if n_trials >= 2:
            nperseg_val = min(n_times, max(_MIN_NPERSEG, target))
        else:
            if n_times < 2 * _MIN_NPERSEG:
                raise ValueError(
                    f"{func_name}: 1-D data requires at least {2 * _MIN_NPERSEG} samples when "
                    f"nperseg is None so at least 2 segments exist; got {n_times}."
                )
            nperseg_val = min(n_times // 2, max(_MIN_NPERSEG, target))
    else:
        if not _is_exact_int(nperseg):
            raise ValueError(f"{func_name}: nperseg must be an integer; got {nperseg!r}.")
        nperseg_val = int(nperseg)
        if nperseg_val < _MIN_NPERSEG or nperseg_val > n_times:
            raise ValueError(
                f"{func_name}: nperseg must lie in [{_MIN_NPERSEG}, {n_times}]; got {nperseg_val}."
            )

    if noverlap is None:
        noverlap_val = nperseg_val // 2 if n_times > nperseg_val else 0
    else:
        if not _is_exact_int(noverlap):
            raise ValueError(f"{func_name}: noverlap must be an integer; got {noverlap!r}.")
        noverlap_val = int(noverlap)
        if noverlap_val < 0 or noverlap_val >= nperseg_val:
            raise ValueError(
                f"{func_name}: noverlap must lie in [0, {nperseg_val - 1}]; got {noverlap_val}."
            )

    step = nperseg_val - noverlap_val
    n_seg_per_trial = 1 + (n_times - nperseg_val) // step
    n_segments = n_trials * n_seg_per_trial
    if n_segments < 2:
        raise ValueError(
            f"{func_name}: bicoherence is not identifiable from {n_segments} segment(s); "
            "require at least 2 segments so Cauchy-Schwarz bicoherence does not identically equal 1."
        )
    return nperseg_val, noverlap_val, n_segments


def _validate_n_surrogates(n_surrogates: Any, func_name: str) -> int:
    if not _is_exact_int(n_surrogates):
        raise ValueError(f"{func_name}: n_surrogates must be a non-negative integer; got {n_surrogates!r}.")
    n_surr_val = int(n_surrogates)
    if n_surr_val < 0:
        raise ValueError(f"{func_name}: n_surrogates must be >= 0; got {n_surr_val}.")
    return n_surr_val


def _validate_window_and_options(
    window: Any,
    nperseg_val: int,
    detrend: Any,
    f_max_hz: Any,
    fs_val: float,
    normalization: Any,
    alpha: Any,
    func_name: str,
) -> tuple[np.ndarray, str, float, str, float]:
    if not isinstance(window, str) or not window:
        raise ValueError(f"{func_name}: window must be a non-empty string; got {window!r}.")
    try:
        win = np.asarray(get_window(window, nperseg_val, fftbins=True), dtype=np.float64)
    except Exception as exc:
        raise ValueError(f"{func_name}: invalid window {window!r}: {exc}") from exc
    if win.shape != (nperseg_val,) or not np.all(np.isfinite(win)) or float(np.sum(win)) <= 0.0:
        raise ValueError(f"{func_name}: window {window!r} produced invalid or non-positive weights.")

    if not isinstance(detrend, str) or detrend not in _VALID_DETRENDS:
        raise ValueError(
            f"{func_name}: detrend must be one of {_VALID_DETRENDS}; got {detrend!r}."
        )

    nyquist = fs_val / 2.0
    if f_max_hz is None:
        f_max_val = nyquist
    else:
        f_max_val = _to_finite_float(f_max_hz, "f_max_hz", func_name)
        if f_max_val <= 0.0 or f_max_val > nyquist:
            raise ValueError(
                f"{func_name}: f_max_hz must lie in (0, fs / 2] = (0, {nyquist:g}]; got {f_max_hz!r}."
            )

    if not isinstance(normalization, str) or normalization not in _VALID_NORMALIZATIONS:
        raise ValueError(
            f"{func_name}: normalization must be one of {_VALID_NORMALIZATIONS}; got {normalization!r}."
        )

    alpha_val = _to_finite_float(alpha, "alpha", func_name)
    if not (0.0 < alpha_val < 1.0):
        raise ValueError(f"{func_name}: alpha must lie strictly in (0, 1); got {alpha!r}.")

    return win, detrend, f_max_val, normalization, alpha_val


def _build_principal_triangle(
    nperseg_val: int,
    fs_val: float,
    f_max_val: float,
    func_name: str,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    all_freqs = np.fft.rfftfreq(nperseg_val, d=1.0 / fs_val)
    freq_tol = _FREQ_TOL_REL * fs_val
    nyquist = fs_val / 2.0
    keep = all_freqs <= f_max_val + freq_tol
    freqs_hz = all_freqs[keep]
    n_f = freqs_hz.size

    i1 = np.arange(n_f)[:, np.newaxis]
    i2 = np.arange(n_f)[np.newaxis, :]
    i12 = i1 + i2
    in_bounds = (i2 >= 1) & (i2 <= i1) & (i12 < n_f)
    safe_i12 = np.where(in_bounds, i12, 0)
    sum_freq = freqs_hz[safe_i12]
    principal_mask = (
        in_bounds
        & (sum_freq < nyquist - freq_tol)
        & (sum_freq <= f_max_val + freq_tol)
    )
    tri_i1, tri_i2 = np.nonzero(principal_mask)
    if tri_i1.size < 1:
        raise ValueError(
            f"{func_name}: principal bifrequency triangle is empty for nperseg={nperseg_val}, "
            f"fs={fs_val:g} Hz, f_max_hz={f_max_val:g} Hz (need at least 2*df < min(f_max_hz, fs/2))."
        )
    tri_i12 = tri_i1 + tri_i2
    return freqs_hz, principal_mask, tri_i1, tri_i2, tri_i12


def _detrend_and_normalize_rows(
    rows: np.ndarray,
    detrend: str,
    t_centered: np.ndarray,
    t_norm_sq: float,
) -> tuple[np.ndarray | None, float, bool]:
    """Safely scale, detrend, and suppress flat/dust rows while preserving relative scales.

    Each row is first normalized by its own ``max(|row|)`` so extreme values near
    ``float64`` max never overflow during demeaning or OLS linear detrending, and
    so a high-amplitude constant/linear-ramp row cannot mask a low-amplitude
    oscillatory row as rounding dust.
    """
    n_rows, n_cols = rows.shape
    pre_max = np.max(np.abs(rows), axis=1)
    active = pre_max > 0.0
    if not np.any(active):
        return None, 0.0, True

    norm_rows = np.zeros((n_rows, n_cols), dtype=np.float64)
    norm_rows[active] = rows[active] / pre_max[active, np.newaxis]

    if detrend == "constant":
        norm_rows[active] -= np.mean(norm_rows[active], axis=1, keepdims=True)
    elif detrend == "linear":
        norm_rows[active] -= np.mean(norm_rows[active], axis=1, keepdims=True)
        slope = (norm_rows[active] @ t_centered) / t_norm_sq
        norm_rows[active] -= slope[:, np.newaxis] * t_centered[np.newaxis, :]

    post_max = np.max(np.abs(norm_rows), axis=1)
    dust_floor = _DUST_EPS_FACTOR * np.finfo(np.float64).eps
    if detrend != "none":
        keep = active & (post_max > dust_floor)
    else:
        keep = active & (post_max > 0.0)

    if not np.any(keep):
        return None, 0.0, True

    log_amp = np.full(n_rows, -np.inf, dtype=np.float64)
    log_amp[keep] = np.log(pre_max[keep]) + np.log(post_max[keep])
    max_log_amp = float(np.max(log_amp[keep]))

    out = np.zeros((n_rows, n_cols), dtype=np.float64)
    with np.errstate(under="ignore"):
        rel_scale = np.exp(log_amp[keep] - max_log_amp)
    out[keep] = (norm_rows[keep] / post_max[keep, np.newaxis]) * rel_scale[:, np.newaxis]
    return out, max_log_amp, False


def _slice_segments(data_2d: np.ndarray, nperseg_val: int, step: int) -> np.ndarray:
    n_trials, n_times = data_2d.shape
    n_seg_per_trial = 1 + (n_times - nperseg_val) // step
    starts = np.arange(n_seg_per_trial) * step
    idx = starts[:, np.newaxis] + np.arange(nperseg_val)[np.newaxis, :]
    return data_2d[:, idx].reshape(n_trials * n_seg_per_trial, nperseg_val)


def _compute_triangle_bispectrum(
    segs_norm: np.ndarray,
    win_norm: np.ndarray,
    tri_i1: np.ndarray,
    tri_i2: np.ndarray,
    tri_i12: np.ndarray,
    normalization: str,
    *,
    need_biphase: bool,
) -> tuple[np.ndarray, np.ndarray, np.ndarray | None]:
    X = np.fft.rfft(segs_norm * win_norm[np.newaxis, :], axis=-1)
    n_seg = X.shape[0]
    n_tri = tri_i1.size

    b_scaled = np.empty(n_tri, dtype=np.complex128)
    b2 = np.zeros(n_tri, dtype=np.float64)
    biphase = np.full(n_tri, np.nan, dtype=np.float64) if need_biphase else None

    bin_power = np.mean(X.real * X.real + X.imag * X.imag, axis=0)
    total_power = float(np.sum(bin_power))
    bin_floor = max(_BIN_ABS_FLOOR, _BIN_REL_FLOOR * total_power)

    chunk_size = max(1, _CHUNK_ELEMS // max(1, n_seg))
    denom_all = np.empty(n_tri, dtype=np.float64)
    num_all = np.empty(n_tri, dtype=np.float64)

    for start in range(0, n_tri, chunk_size):
        stop = min(start + chunk_size, n_tri)
        c1 = tri_i1[start:stop]
        c2 = tri_i2[start:stop]
        c12 = tri_i12[start:stop]

        x12 = X[:, c12]
        prod12 = X[:, c1] * X[:, c2]
        b_chunk = np.mean(prod12 * np.conj(x12), axis=0)
        b_scaled[start:stop] = b_chunk
        num_all[start:stop] = b_chunk.real * b_chunk.real + b_chunk.imag * b_chunk.imag

        if normalization == "kim_powers":
            p12 = np.mean(prod12.real * prod12.real + prod12.imag * prod12.imag, axis=0)
            p3 = np.mean(x12.real * x12.real + x12.imag * x12.imag, axis=0)
            denom_all[start:stop] = p12 * p3
        else:
            denom_all[start:stop] = bin_power[c1] * bin_power[c2] * bin_power[c12]

    max_denom = float(np.max(denom_all)) if denom_all.size else 0.0
    denom_floor = max(_DENOM_ABS_FLOOR, _DENOM_REL_FLOOR * max_denom)
    bins_active = (
        (bin_power[tri_i1] > bin_floor)
        & (bin_power[tri_i2] > bin_floor)
        & (bin_power[tri_i12] > bin_floor)
    )
    valid = bins_active & (denom_all > denom_floor)

    if np.any(valid):
        ratios = num_all[valid] / denom_all[valid]
        if normalization == "kim_powers":
            ratios = np.clip(ratios, 0.0, 1.0)
        b2[valid] = ratios
        if need_biphase and biphase is not None:
            abs_b = np.sqrt(num_all[valid])
            sig_phase = abs_b > _BIPHASE_ZERO_RTOL * np.sqrt(denom_all[valid])
            angles = np.full(abs_b.shape, np.nan, dtype=np.float64)
            if np.any(sig_phase):
                angles[sig_phase] = np.angle(b_scaled[valid][sig_phase])
            biphase[valid] = angles

    return b_scaled, b2, biphase


def _rescale_bispectrum_tri(b_scaled: np.ndarray, log_total_scale: float) -> np.ndarray:
    """Rescale triangle bispectrum to input units^3 without ``inf * 0.0`` NaN warnings."""
    out = np.zeros_like(b_scaled, dtype=np.complex128)
    abs_b = np.abs(b_scaled)
    pos = np.isfinite(abs_b) & (abs_b > 0.0)
    if np.any(pos):
        phase = b_scaled[pos] / abs_b[pos]
        with np.errstate(over="ignore", under="ignore"):
            mag = np.exp(np.log(abs_b[pos]) + 3.0 * log_total_scale)
            re_unit = phase.real
            im_unit = phase.imag
            re = np.zeros_like(mag)
            im = np.zeros_like(mag)
            nz_r = re_unit != 0.0
            nz_i = im_unit != 0.0
            if np.any(nz_r):
                re[nz_r] = mag[nz_r] * re_unit[nz_r]
            if np.any(nz_i):
                im[nz_i] = mag[nz_i] * im_unit[nz_i]
        packed = np.empty(re.shape, dtype=np.complex128)
        packed.real = re
        packed.imag = im
        out[pos] = packed
    return out


def _scatter_triangle(
    n_f: int,
    tri_i1: np.ndarray,
    tri_i2: np.ndarray,
    values: np.ndarray,
    *,
    is_complex: bool = False,
) -> np.ndarray:
    fill: Any = complex(np.nan, np.nan) if is_complex else np.nan
    dtype = np.complex128 if is_complex else np.float64
    mat = np.full((n_f, n_f), fill, dtype=dtype)
    mat[tri_i1, tri_i2] = values
    return mat


def _complex_matrix_to_json(mat: np.ndarray) -> dict[str, Any]:
    return {"real": np.real(mat).tolist(), "imag": np.imag(mat).tolist()}


@dataclass
class BicoherenceResult(DictAccessMixin):
    """Structured result of :func:`jnwb.bicoherence`.

    2-D maps are indexed as ``[i1, i2]`` corresponding to ``(freqs_hz[i1], freqs_hz[i2])``
    over the interior principal bifrequency triangle ``0 < f2 <= f1`` and
    ``f1 + f2 < fs / 2`` with ``f1 + f2 <= f_max_hz``; entries outside
    ``principal_mask`` are ``NaN``.
    """

    freqs_hz: np.ndarray
    principal_mask: np.ndarray
    bispectrum: np.ndarray
    bicoherence: np.ndarray
    biphase: np.ndarray
    self_harmonic_freqs_hz: np.ndarray
    self_harmonic_bicoherence: np.ndarray
    self_harmonic_biphase: np.ndarray
    max_bicoherence: float
    peak_freqs_hz: tuple[float, float]
    p_values: np.ndarray | None
    q_values: np.ndarray | None
    p_global: float | None
    surrogate_mean: np.ndarray | None
    surrogate_std: np.ndarray | None
    n_segments: int
    n_surrogates: int
    normalization: str
    seed_entropy: int | None
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "freqs_hz": np.asarray(self.freqs_hz, dtype=np.float64).tolist(),
            "principal_mask": np.asarray(self.principal_mask, dtype=bool).tolist(),
            "bispectrum": _complex_matrix_to_json(self.bispectrum),
            "bicoherence": np.asarray(self.bicoherence, dtype=np.float64).tolist(),
            "biphase": np.asarray(self.biphase, dtype=np.float64).tolist(),
            "self_harmonic_freqs_hz": np.asarray(self.self_harmonic_freqs_hz, dtype=np.float64).tolist(),
            "self_harmonic_bicoherence": np.asarray(self.self_harmonic_bicoherence, dtype=np.float64).tolist(),
            "self_harmonic_biphase": np.asarray(self.self_harmonic_biphase, dtype=np.float64).tolist(),
            "max_bicoherence": float(self.max_bicoherence),
            "peak_freqs_hz": [float(self.peak_freqs_hz[0]), float(self.peak_freqs_hz[1])],
            "p_values": None if self.p_values is None else np.asarray(self.p_values, dtype=np.float64).tolist(),
            "q_values": None if self.q_values is None else np.asarray(self.q_values, dtype=np.float64).tolist(),
            "p_global": None if self.p_global is None else float(self.p_global),
            "surrogate_mean": (
                None if self.surrogate_mean is None else np.asarray(self.surrogate_mean, dtype=np.float64).tolist()
            ),
            "surrogate_std": (
                None if self.surrogate_std is None else np.asarray(self.surrogate_std, dtype=np.float64).tolist()
            ),
            "n_segments": int(self.n_segments),
            "n_surrogates": int(self.n_surrogates),
            "normalization": str(self.normalization),
            "seed_entropy": None if self.seed_entropy is None else int(self.seed_entropy),
            "diagnostics": deepcopy(self.diagnostics),
        }


def bicoherence(
    data: Any,
    fs: float,
    *,
    nperseg: int | None = None,
    noverlap: int | None = None,
    window: str = "hann",
    detrend: str = "constant",
    f_max_hz: float | None = None,
    normalization: str = "kim_powers",
    n_surrogates: int,
    alpha: float = 0.05,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> BicoherenceResult:
    """Compute the bispectrum, squared bicoherence, and biphase for quadratic phase coupling.

    Segments a 1-D ``(n_times,)`` or 2-D ``(n_trials, n_times)`` real signal across
    ``K >= 2`` segments, evaluates the bispectrum
    :math:`B(f_1, f_2) = \\langle X(f_1) X(f_2) X^*(f_1 + f_2) \\rangle` over the interior
    principal bifrequency triangle ``0 < f2 <= f1``, ``f1 + f2 < fs / 2``, and
    ``f1 + f2 <= f_max_hz``, and normalizes it by either the Kim & Powers (1979)
    Cauchy-Schwarz bound (``"kim_powers"``, strictly in ``[0, 1]``) or the skewness
    normalization (``"skewness"``, which can exceed ``1`` under intermittent bursts).

    Because finite-segment squared bicoherence carries an :math:`O(1/K)` positive bias
    even for stationary Gaussian noise, set ``n_surrogates > 0`` to evaluate pointwise
    Phipson-Smyth p-values (Phipson & Smyth, 2010), Benjamini-Hochberg FDR q-values
    (Benjamini & Hochberg, 1995), and global max-statistic FWER ``p_global`` against
    trial-level Fourier phase-randomized surrogates (Theiler et al., 1992). Phase
    randomization is applied to each trial's full time series before segmentation so
    Welch overlap correlations and window leakage match the observed estimate.

    Args:
        data: 1-D ``(n_times,)`` or 2-D ``(n_trials, n_times)`` finite real numeric signal.
        fs: Sampling frequency in Hz (strictly positive finite scalar).
        nperseg: Segment length in samples (``>= 6`` and ``<= n_times``). Defaults to
            ``min(n_times, max(6, int(fs)))`` for 2-D inputs and
            ``min(n_times // 2, max(6, int(fs)))`` for 1-D inputs.
        noverlap: Overlap between consecutive segments in samples
            (``0 <= noverlap < nperseg``). Defaults to ``nperseg // 2`` when
            ``n_times > nperseg``, else ``0``.
        window: Window name passed to :func:`scipy.signal.get_window` (periodic
            ``fftbins=True``).
        detrend: Per-segment detrending (``"constant"``, ``"linear"``, or ``"none"``)
            applied safely after per-row scale normalization.
        f_max_hz: Upper frequency limit in Hz (``(0, fs / 2]``). Defaults to
            ``fs / 2``. The Nyquist bin itself is always excluded from ``f1 + f2``.
        normalization: Bicoherence normalization rule (``"kim_powers"`` or
            ``"skewness"``).
        n_surrogates: Required number of trial-level FT phase-randomized surrogates
            (``>= 0``). Set to ``0`` to skip surrogate testing.
        alpha: Reference significance level in ``(0, 1)`` recorded in
            ``diagnostics["alpha"]`` (not used to threshold ``p_values`` or ``q_values``).
        rng: Random generator or seed (``int``, ``np.random.Generator``, or ``None``)
            for reproducible surrogate generation. Validated without advancing a passed
            ``Generator`` when ``n_surrogates == 0``.
        signal_class: Optional signal class tag validated via
            :func:`jnwb._units._check_signal_class`.

    Returns:
        BicoherenceResult: Structured dataclass supporting attribute and mapping access
        and ``.to_dict()``. ``surrogate_std`` is the sample SD (``ddof=1``; ``NaN`` when
        ``n_surrogates < 2``).

    Raises:
        TypeError: If ``n_surrogates`` is omitted or ``rng`` has an unsupported type.
        ValueError: If inputs contain non-finite, boolean, complex, or masked values,
            if shapes or segmentation yield ``K < 2`` segments, or if any parameter lies
            outside its valid domain.

    Notes:
        - The DFT is scaled by ``1 / sum(window)`` so a unit cosine triplet
          ``cos(w1*t + phi1) + cos(w2*t + phi2) + cos((w1+w2)*t + phi1 + phi2 + psi0)``
          at exact bin centers produces ``|B(f1, f2)| = 1/8``, ``b2 = 1.0``, and
          ``biphase = -psi0`` (wrapped to ``(-pi, pi]``).
        - Diagonal entries ``(f, f) -> 2f`` (``self_harmonic_bicoherence``) detect
          nonsinusoidal second-harmonic waveform asymmetry (peaked/skewed near ``0`` or
          ``pi``, sawtooth-asymmetric near ``+-pi/2``) without requiring two distinct
          coupled oscillators.
        - Pooled cross-trial ``"kim_powers"`` weights trials by amplitude and is
          intentionally not invariant to unequal per-trial scales. Raw ``bispectrum``
          values saturate to ``inf``/``0`` outside roughly ``[1e-102, 1e102]`` input
          amplitude while ``bicoherence`` and ``biphase`` remain scale-invariant.
        - Trial-level plain FT phase randomization preserves each trial's exact
          amplitude spectrum and Welch overlap structure, but Gaussianizes marginals
          and uses no edge taper, so non-Gaussian stationary processes, drift/endpoint
          jumps, and stimulus-locked evoked responses can also reject the null. Any
          dropped trailing remainder samples (when ``n_times - nperseg`` is not
          divisible by ``nperseg - noverlap``) still participate in the trial-level FT.

    References:
        Kim, Y. C., & Powers, E. J. (1979). Digital bispectral analysis and its
        applications to nonlinear wave interactions. IEEE Transactions on Plasma
        Science, 7(2), 120-131. doi:10.1109/TPS.1979.4317207

        Theiler, J., Eubank, S., Longtin, A., Galdrikian, B., & Farmer, J. D. (1992).
        Testing for nonlinearity in time series: the method of surrogate data. Physica
        D: Nonlinear Phenomena, 58(1-4), 77-94. doi:10.1016/0167-2789(92)90102-S

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be zero:
        calculating exact p-values when permutations are randomly drawn. Statistical
        Applications in Genetics and Molecular Biology, 9(1).
        doi:10.2202/1544-6115.1585

        Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery rate: a
        practical and powerful approach to multiple testing. Journal of the Royal
        Statistical Society Series B, 57(1), 289-300.
        doi:10.1111/j.2517-6161.1995.tb02031.x
    """
    func_name = "bicoherence"
    n_surr_val = _validate_n_surrogates(n_surrogates, func_name)
    if n_surr_val > 0:
        rng_obj, entropy = recorded_rng(rng, func_name)
        seed_entropy: int | None = int(entropy)
    else:
        resolve_rng(rng, func_name=func_name)
        rng_obj = None
        seed_entropy = None

    _check_signal_class(func_name, signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    data_2d, fs_val, is_1d = _validate_bicoherence_data(data, fs, func_name)
    n_trials, n_times = data_2d.shape
    nperseg_val, noverlap_val, n_segments = _validate_segmentation(
        n_trials, n_times, fs_val, nperseg, noverlap, func_name
    )
    win, detrend_val, f_max_val, norm_val, alpha_val = _validate_window_and_options(
        window, nperseg_val, detrend, f_max_hz, fs_val, normalization, alpha, func_name
    )
    freqs_hz, principal_mask, tri_i1, tri_i2, tri_i12 = _build_principal_triangle(
        nperseg_val, fs_val, f_max_val, func_name
    )
    n_f = freqs_hz.size
    win_norm = win / float(np.sum(win))
    step = nperseg_val - noverlap_val
    t_seg = np.arange(nperseg_val, dtype=np.float64)
    t_seg_centered = t_seg - float(np.mean(t_seg))
    t_seg_norm_sq = float(np.dot(t_seg_centered, t_seg_centered))

    diag_indices = np.flatnonzero(np.diag(principal_mask))
    self_freqs = freqs_hz[diag_indices].copy()

    diagnostics: dict[str, Any] = {
        "input_ndim": 1 if is_1d else 2,
        "n_trials": int(n_trials),
        "n_times": int(n_times),
        "nperseg": int(nperseg_val),
        "noverlap": int(noverlap_val),
        "n_segments": int(n_segments),
        "n_principal_cells": int(tri_i1.size),
        "df_hz": float(fs_val / nperseg_val),
        "f_max_hz": float(f_max_val),
        "window": window,
        "detrend": detrend_val,
        "normalization": norm_val,
        "alpha": float(alpha_val),
        "signal_class": checked_class,
        "surrogate_seed_entropy": seed_entropy,
        "flat_signal": False,
        "expected_gaussian_bias_approx": float(1.0 / n_segments),
    }

    raw_segs = _slice_segments(data_2d, nperseg_val, step)
    segs_norm, max_log_seg_amp, flat_signal = _detrend_and_normalize_rows(
        raw_segs, detrend_val, t_seg_centered, t_seg_norm_sq
    )

    if flat_signal or segs_norm is None:
        diagnostics["flat_signal"] = True
        zero_b2 = np.zeros(tri_i1.size, dtype=np.float64)
        zero_bisp = np.zeros(tri_i1.size, dtype=np.complex128)
        nan_tri = np.full(tri_i1.size, np.nan, dtype=np.float64)
        b2_mat = _scatter_triangle(n_f, tri_i1, tri_i2, zero_b2)
        bisp_mat = _scatter_triangle(n_f, tri_i1, tri_i2, zero_bisp, is_complex=True)
        biph_mat = _scatter_triangle(n_f, tri_i1, tri_i2, nan_tri)
        nan_mat = _scatter_triangle(n_f, tri_i1, tri_i2, nan_tri) if n_surr_val > 0 else None
        return BicoherenceResult(
            freqs_hz=freqs_hz,
            principal_mask=principal_mask,
            bispectrum=bisp_mat,
            bicoherence=b2_mat,
            biphase=biph_mat,
            self_harmonic_freqs_hz=self_freqs,
            self_harmonic_bicoherence=b2_mat[diag_indices, diag_indices].copy(),
            self_harmonic_biphase=biph_mat[diag_indices, diag_indices].copy(),
            max_bicoherence=float("nan"),
            peak_freqs_hz=(float("nan"), float("nan")),
            p_values=None if nan_mat is None else nan_mat.copy(),
            q_values=None if nan_mat is None else nan_mat.copy(),
            p_global=None if n_surr_val == 0 else float("nan"),
            surrogate_mean=None if nan_mat is None else nan_mat.copy(),
            surrogate_std=None if nan_mat is None else nan_mat.copy(),
            n_segments=n_segments,
            n_surrogates=n_surr_val,
            normalization=norm_val,
            seed_entropy=seed_entropy,
            diagnostics=diagnostics,
        )

    b_scaled, b2_tri, biphase_tri = _compute_triangle_bispectrum(
        segs_norm,
        win_norm,
        tri_i1,
        tri_i2,
        tri_i12,
        norm_val,
        need_biphase=True,
    )
    assert biphase_tri is not None
    bisp_tri = _rescale_bispectrum_tri(b_scaled, max_log_seg_amp)

    b2_mat = _scatter_triangle(n_f, tri_i1, tri_i2, b2_tri)
    bisp_mat = _scatter_triangle(n_f, tri_i1, tri_i2, bisp_tri, is_complex=True)
    biph_mat = _scatter_triangle(n_f, tri_i1, tri_i2, biphase_tri)

    obs_max = float(np.max(b2_tri))
    if obs_max > 0.0:
        tied = np.flatnonzero(b2_tri >= obs_max - _PEAK_TIE_RTOL * obs_max)
        peak_idx = int(tied[int(np.argmax(np.abs(b_scaled[tied])))])
        peak_freqs = (float(freqs_hz[tri_i1[peak_idx]]), float(freqs_hz[tri_i2[peak_idx]]))
    else:
        peak_freqs = (float("nan"), float("nan"))

    p_values: np.ndarray | None = None
    q_values: np.ndarray | None = None
    p_global: float | None = None
    surrogate_mean: np.ndarray | None = None
    surrogate_std: np.ndarray | None = None

    if n_surr_val > 0:
        assert rng_obj is not None
        t_trial = np.arange(n_times, dtype=np.float64)
        t_trial_centered = t_trial - float(np.mean(t_trial))
        t_trial_norm_sq = float(np.dot(t_trial_centered, t_trial_centered))
        trials_norm, _, trials_flat = _detrend_and_normalize_rows(
            data_2d, detrend_val, t_trial_centered, t_trial_norm_sq
        )
        n_tri = tri_i1.size
        counts = np.zeros(n_tri, dtype=np.int64)
        global_count = 0
        mean_acc = np.zeros(n_tri, dtype=np.float64)
        m2_acc = np.zeros(n_tri, dtype=np.float64)
        obs_tol = _tie_width(b2_tri)
        global_tol = float(_tie_width(obs_max))

        if trials_flat or trials_norm is None:
            counts.fill(n_surr_val if obs_max == 0.0 else 0)
            global_count = n_surr_val if obs_max == 0.0 else 0
        else:
            trial_fft = np.fft.rfft(trials_norm, axis=-1)
            n_interior = (n_times - 1) // 2
            for s_idx in range(n_surr_val):
                surr_fft = trial_fft.copy()
                if n_interior > 0:
                    phases = rng_obj.uniform(0.0, 2.0 * np.pi, size=(n_trials, n_interior))
                    surr_fft[:, 1 : 1 + n_interior] *= np.exp(1j * phases)
                surr_2d = np.fft.irfft(surr_fft, n=n_times, axis=-1)
                surr_raw_segs = _slice_segments(surr_2d, nperseg_val, step)
                surr_segs_norm, _, surr_flat = _detrend_and_normalize_rows(
                    surr_raw_segs, detrend_val, t_seg_centered, t_seg_norm_sq
                )
                if surr_flat or surr_segs_norm is None:
                    surr_b2 = np.zeros(n_tri, dtype=np.float64)
                else:
                    _, surr_b2, _ = _compute_triangle_bispectrum(
                        surr_segs_norm,
                        win_norm,
                        tri_i1,
                        tri_i2,
                        tri_i12,
                        norm_val,
                        need_biphase=False,
                    )
                counts += surr_b2 >= b2_tri - obs_tol
                if float(np.max(surr_b2)) >= obs_max - global_tol:
                    global_count += 1
                delta = surr_b2 - mean_acc
                mean_acc += delta / float(s_idx + 1)
                delta2 = surr_b2 - mean_acc
                m2_acc += delta * delta2

        p_tri = np.array(
            [_p_from_count(int(c), n_surr_val, "greater") for c in counts],
            dtype=np.float64,
        )
        q_tri = np.asarray(fdr_correct(p_tri, method="bh"), dtype=np.float64)
        p_global = float(_p_from_count(global_count, n_surr_val, "greater"))
        std_tri = (
            np.sqrt(m2_acc / float(n_surr_val - 1))
            if n_surr_val > 1
            else np.full(n_tri, np.nan, dtype=np.float64)
        )

        p_values = _scatter_triangle(n_f, tri_i1, tri_i2, p_tri)
        q_values = _scatter_triangle(n_f, tri_i1, tri_i2, q_tri)
        surrogate_mean = _scatter_triangle(n_f, tri_i1, tri_i2, mean_acc)
        surrogate_std = _scatter_triangle(n_f, tri_i1, tri_i2, std_tri)

    return BicoherenceResult(
        freqs_hz=freqs_hz,
        principal_mask=principal_mask,
        bispectrum=bisp_mat,
        bicoherence=b2_mat,
        biphase=biph_mat,
        self_harmonic_freqs_hz=self_freqs,
        self_harmonic_bicoherence=b2_mat[diag_indices, diag_indices].copy(),
        self_harmonic_biphase=biph_mat[diag_indices, diag_indices].copy(),
        max_bicoherence=obs_max,
        peak_freqs_hz=peak_freqs,
        p_values=p_values,
        q_values=q_values,
        p_global=p_global,
        surrogate_mean=surrogate_mean,
        surrogate_std=surrogate_std,
        n_segments=n_segments,
        n_surrogates=n_surr_val,
        normalization=norm_val,
        seed_entropy=seed_entropy,
        diagnostics=diagnostics,
    )
