"""Irregular-Resampling Auto-Spectral Analysis (IRASA) for fractal/oscillatory separation.

Implements Wen & Liu (2016) nonparametric separation of the scale-free (``1/f^beta``)
fractal spectrum from narrowband oscillatory power using Welch Hann-windowed
periodograms (Welch, 1967) over reciprocal polyphase-resampled signal pairs.

References
----------
Wen, H., & Liu, Z. (2016). Separating fractal and oscillatory components in the power
spectrum of neurophysiological signal. Brain Topography, 29(1), 13-26.
https://doi.org/10.1007/s10548-015-0448-0

Welch, P. D. (1967). The use of fast Fourier transform for the estimation of power
spectra: a method based on time averaging over short, modified periodograms. IEEE
Transactions on Audio and Electroacoustics, 15(2), 70-73.
https://doi.org/10.1109/TAU.1967.1161901
"""

from __future__ import annotations

from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

import numpy as np
from scipy.signal import resample_poly, welch

from .._dictlike import DictAccessMixin
from .._spread import r_squared as _r_squared
from .._units import _OMITTED, _check_signal_class
from ._bursts import _to_finite_float
from ._gp import _contains_bool_element

_DEFAULT_HSET: tuple[float, ...] = tuple(round(1.1 + 0.05 * k, 2) for k in range(17))
_MIN_N_TIMES = 16
_MIN_NPERSEG = 8
_DUST_EPS_FACTOR = 16.0
_FREQ_TOL_REL = 1e-12


def _is_exact_int(val: Any) -> bool:
    return not isinstance(val, (bool, np.bool_)) and isinstance(val, (int, np.integer))


def _validate_irasa_data(data: Any, fs: Any, func_name: str) -> tuple[np.ndarray, float, bool]:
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
            f"{func_name}: data must be 1-D (n_times,) or 2-D (n_channels, n_times); got shape {raw.shape}."
        )
    arr = np.asarray(raw, dtype=np.float64)
    if raw.ndim == 2 and arr.shape[0] < 1:
        raise ValueError(f"{func_name}: data must have at least 1 channel; got shape {arr.shape}.")
    if arr.size == 0 or arr.shape[-1] < _MIN_N_TIMES:
        raise ValueError(
            f"{func_name}: data must have at least {_MIN_N_TIMES} time samples; got shape {arr.shape}."
        )
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{func_name}: data contains non-finite values.")

    fs_val = _to_finite_float(fs, "fs", func_name)
    if fs_val <= 0.0:
        raise ValueError(f"{func_name}: fs must be > 0; got {fs!r}.")

    is_1d = raw.ndim == 1
    data_2d = arr[np.newaxis, :] if is_1d else arr
    return data_2d, fs_val, is_1d


def _validate_hset(hset: Any, func_name: str) -> tuple[list[tuple[int, int]], np.ndarray]:
    if np.ma.isMaskedArray(hset):
        raise ValueError(f"{func_name}: masked arrays are not supported for hset.")
    if _contains_bool_element(hset):
        raise ValueError(f"{func_name}: hset must be real numeric, not boolean.")
    try:
        raw = np.asarray(hset)
    except ValueError as exc:
        raise ValueError(f"{func_name}: hset must be a 1-D non-empty numeric sequence.") from exc
    if raw.dtype == np.bool_ or np.iscomplexobj(raw) or not np.issubdtype(raw.dtype, np.number):
        raise ValueError(f"{func_name}: hset must be real numeric; got dtype {raw.dtype}.")
    arr = np.asarray(raw, dtype=np.float64)
    if arr.ndim != 1 or arr.size < 1:
        raise ValueError(f"{func_name}: hset must be a non-empty 1-D sequence; got shape {arr.shape}.")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{func_name}: hset contains non-finite values.")
    if np.any(arr <= 1.0):
        raise ValueError(f"{func_name}: all hset factors must be strictly > 1.0; got min {float(np.min(arr)):g}.")

    rationals: list[tuple[int, int]] = []
    seen: set[tuple[int, int]] = set()
    for val in arr:
        frac = Fraction(float(val)).limit_denominator(100)
        p, q = int(frac.numerator), int(frac.denominator)
        if p <= q or q < 1:
            raise ValueError(f"{func_name}: hset factor {val!r} reduced to invalid ratio {p}/{q} (need p > q >= 1).")
        if p > 1000:
            raise ValueError(f"{func_name}: hset factor {val!r} yields overly large numerator {p} (limit 1000).")
        if (p, q) in seen:
            raise ValueError(f"{func_name}: hset contains duplicate factor {val!r} (ratio {p}/{q}).")
        seen.add((p, q))
        rationals.append((p, q))
    h_resolved = np.array([p / q for p, q in rationals], dtype=np.float64)
    return rationals, h_resolved


def _validate_segmentation_and_band(
    n_times: int,
    fs_val: float,
    rationals: list[tuple[int, int]],
    nperseg: Any,
    noverlap: Any,
    freq_range_hz: Any,
    fit_aperiodic: Any,
    func_name: str,
) -> tuple[int, int, float, float, np.ndarray, np.ndarray, bool, int, float]:
    if not isinstance(fit_aperiodic, (bool, np.bool_)):
        raise ValueError(f"{func_name}: fit_aperiodic must be a bool; got {fit_aperiodic!r}.")  # noqa: TRY004
    fit_flag = bool(fit_aperiodic)

    h_max = max(p / q for p, q in rationals)
    nyquist_eff = fs_val / (2.0 * h_max)
    min_down_len = min((n_times * q + p - 1) // p for p, q in rationals)
    if min_down_len < _MIN_NPERSEG:
        raise ValueError(
            f"{func_name}: shortest downsampled trace has {min_down_len} samples for max(h_resolved)={h_max:g}; "
            f"require at least {_MIN_NPERSEG} samples (increase signal length or lower max(hset))."
        )

    if nperseg is None:
        target = int(fs_val) if fs_val >= _MIN_NPERSEG else min_down_len
        nperseg_val = min(min_down_len, max(_MIN_NPERSEG, target))
    else:
        if not _is_exact_int(nperseg):
            raise ValueError(f"{func_name}: nperseg must be an integer; got {nperseg!r}.")
        nperseg_val = int(nperseg)
        if nperseg_val < _MIN_NPERSEG or nperseg_val > min_down_len:
            raise ValueError(
                f"{func_name}: nperseg must lie in [{_MIN_NPERSEG}, {min_down_len}] "
                f"(the shortest downsampled length across hset); got {nperseg_val}."
            )

    if noverlap is None:
        noverlap_val = nperseg_val // 2
    else:
        if not _is_exact_int(noverlap):
            raise ValueError(f"{func_name}: noverlap must be an integer; got {noverlap!r}.")
        noverlap_val = int(noverlap)
        if noverlap_val < 0 or noverlap_val >= nperseg_val:
            raise ValueError(
                f"{func_name}: noverlap must lie in [0, {nperseg_val - 1}]; got {noverlap_val}."
            )

    df = fs_val / float(nperseg_val)
    freq_tol = _FREQ_TOL_REL * fs_val
    if freq_range_hz is None:
        f_lo, f_hi = df, nyquist_eff
        if f_hi <= f_lo - freq_tol:
            raise ValueError(
                f"{func_name}: effective Nyquist fs / (2 * max(h_resolved)) = {nyquist_eff:g} Hz is below "
                f"the lowest positive bin df = {df:g} Hz; increase nperseg or lower max(hset)."
            )
    else:
        if isinstance(freq_range_hz, (str, bytes)) or not isinstance(freq_range_hz, Sequence) or len(freq_range_hz) != 2:
            raise ValueError(f"{func_name}: freq_range_hz must be a 2-tuple (f_low, f_high); got {freq_range_hz!r}.")
        f_lo = _to_finite_float(freq_range_hz[0], "freq_range_hz[0]", func_name)
        f_hi = _to_finite_float(freq_range_hz[1], "freq_range_hz[1]", func_name)
        if f_lo <= 0.0 or f_hi <= f_lo:
            raise ValueError(
                f"{func_name}: freq_range_hz must satisfy 0 < f_low < f_high; got ({f_lo:g}, {f_hi:g})."
            )
        if f_hi > nyquist_eff + freq_tol:
            raise ValueError(
                f"{func_name}: freq_range_hz upper edge {f_hi:g} Hz exceeds alias-free limit "
                f"fs / (2 * max(h_resolved)) = {nyquist_eff:g} Hz."
            )

    all_freqs = np.fft.rfftfreq(nperseg_val, d=1.0 / fs_val)
    freq_mask = (all_freqs > 0.0) & (all_freqs >= f_lo - freq_tol) & (all_freqs <= f_hi + freq_tol)
    freqs_hz = all_freqs[freq_mask]
    if freqs_hz.size < 1:
        raise ValueError(
            f"{func_name}: no Welch frequency bins fall inside [{f_lo:g}, {f_hi:g}] Hz for nperseg={nperseg_val}."
        )
    return nperseg_val, noverlap_val, f_lo, f_hi, freq_mask, freqs_hz, fit_flag, min_down_len, nyquist_eff


def _normalize_rows(data_2d: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Scale each row by its own peak before centering to avoid overflow and dust."""
    n_ch, n_times = data_2d.shape
    pre_max = np.max(np.abs(data_2d), axis=1)
    flat_mask = pre_max == 0.0
    norm_rows = np.zeros((n_ch, n_times), dtype=np.float64)
    log_scale_sq = np.full(n_ch, np.nan, dtype=np.float64)

    non_zero = ~flat_mask
    if np.any(non_zero):
        scaled = data_2d[non_zero] / pre_max[non_zero, np.newaxis]
        scaled -= np.mean(scaled, axis=1, keepdims=True)
        post_max = np.max(np.abs(scaled), axis=1)
        dust_floor = _DUST_EPS_FACTOR * np.finfo(np.float64).eps
        nz_idx = np.flatnonzero(non_zero)
        for local_i, global_i in enumerate(nz_idx):
            pm = float(post_max[local_i])
            if pm <= dust_floor:
                flat_mask[global_i] = True
            else:
                norm_rows[global_i] = scaled[local_i] / pm
                log_scale_sq[global_i] = 2.0 * (float(np.log(pre_max[global_i])) + float(np.log(pm)))
    return norm_rows, log_scale_sq, flat_mask


def _rescale_signed_power(arr_norm: np.ndarray, log_scale_sq: np.ndarray) -> np.ndarray:
    """Rescale normalized power spectra back to input units^2/Hz without ``0 * inf`` NaNs."""
    out = np.zeros_like(arr_norm, dtype=np.float64)
    for row_i in range(arr_norm.shape[0]):
        lss = float(log_scale_sq[row_i])
        if not np.isfinite(lss):
            continue
        row = arr_norm[row_i]
        bad = ~np.isfinite(row)
        if np.any(bad):
            out[row_i, bad] = np.nan
        nz = np.isfinite(row) & (row != 0.0)
        if np.any(nz):
            vals = row[nz]
            signs = np.sign(vals)
            with np.errstate(over="ignore", under="ignore"):
                mags = np.exp(np.log(np.abs(vals)) + lss)
            out[row_i, nz] = signs * mags
    return out


def _fit_loglog_aperiodic(
    freqs_hz: np.ndarray,
    psd_fractal_norm: np.ndarray,
    log_scale_sq: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    n_ch = psd_fractal_norm.shape[0]
    exponents = np.full(n_ch, np.nan, dtype=np.float64)
    offsets = np.full(n_ch, np.nan, dtype=np.float64)
    r2s = np.full(n_ch, np.nan, dtype=np.float64)
    ln_f_all = np.log(freqs_hz)
    inv_ln10 = 1.0 / float(np.log(10.0))

    for row_i in range(n_ch):
        lss = float(log_scale_sq[row_i])
        if not np.isfinite(lss):
            continue
        row = psd_fractal_norm[row_i]
        valid = np.isfinite(row) & (row > 0.0)
        if int(np.count_nonzero(valid)) < 2:
            continue
        x = ln_f_all[valid]
        x_span = float(np.max(x) - np.min(x))
        if x_span <= 0.0:
            continue
        y = np.log(row[valid])
        x_mean = float(np.mean(x))
        y_mean = float(np.mean(y))
        dx = x - x_mean
        denom = float(np.dot(dx, dx))
        if denom <= 0.0:
            continue
        slope = float(np.dot(dx, y - y_mean) / denom)
        intercept_norm = y_mean - slope * x_mean
        y_hat = intercept_norm + slope * x
        ss_res = float(np.sum((y - y_hat) ** 2))
        ss_tot = float(np.sum((y - y_mean) ** 2))
        exponents[row_i] = -slope
        offsets[row_i] = (intercept_norm + lss) * inv_ln10
        r2s[row_i] = float(_r_squared(ss_res, ss_tot))
    return exponents, offsets, r2s


@dataclass
class IRASAResult(DictAccessMixin):
    """Structured result of :func:`jnwb.irasa`.

    Spectral arrays have shape ``(n_freqs,)`` for 1-D inputs and
    ``(n_channels, n_freqs)`` for 2-D inputs, in ``(input units)^2 / Hz``.
    ``aperiodic_exponent`` is positive for ``1/f^beta`` decay (matching
    :func:`jnwb.aperiodic_fit`).
    """

    freqs_hz: np.ndarray
    mixed: np.ndarray
    fractal: np.ndarray
    oscillatory: np.ndarray
    aperiodic_exponent: float | np.ndarray | None
    aperiodic_offset: float | np.ndarray | None
    aperiodic_r2: float | np.ndarray | None
    hset: np.ndarray
    flat_mask: np.ndarray
    n_channels: int
    n_freqs: int
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        def _scalar_or_list(val: float | np.ndarray | None) -> float | list[float] | None:
            if val is None:
                return None
            if np.ndim(val) == 0:
                return float(val)
            return np.asarray(val, dtype=np.float64).tolist()

        return {
            "freqs_hz": np.asarray(self.freqs_hz, dtype=np.float64).tolist(),
            "mixed": np.asarray(self.mixed, dtype=np.float64).tolist(),
            "fractal": np.asarray(self.fractal, dtype=np.float64).tolist(),
            "oscillatory": np.asarray(self.oscillatory, dtype=np.float64).tolist(),
            "aperiodic_exponent": _scalar_or_list(self.aperiodic_exponent),
            "aperiodic_offset": _scalar_or_list(self.aperiodic_offset),
            "aperiodic_r2": _scalar_or_list(self.aperiodic_r2),
            "hset": np.asarray(self.hset, dtype=np.float64).tolist(),
            "flat_mask": np.asarray(self.flat_mask, dtype=bool).tolist(),
            "n_channels": int(self.n_channels),
            "n_freqs": int(self.n_freqs),
            "params": deepcopy(self.params),
        }


def irasa(
    data: Any,
    fs: float,
    *,
    freq_range_hz: tuple[float, float] | None = None,
    hset: Any = _DEFAULT_HSET,
    nperseg: int | None = None,
    noverlap: int | None = None,
    fit_aperiodic: bool = True,
    signal_class: Any = _OMITTED,
) -> IRASAResult:
    """Separate scale-free fractal and oscillatory power spectra via IRASA.

    Implements Irregular-Resampling Auto-Spectral Analysis (Wen & Liu, 2016) by
    computing Welch Hann-windowed power spectral densities (Welch, 1967) of the
    original signal (``mixed``) and of reciprocal polyphase-resampled pairs
    ``(h, 1/h)`` for each factor ``h > 1`` in ``hset``. Taking the median across
    ``h`` of the geometric mean ``sqrt(S_h(f) * S_{1/h}(f))`` isolates the
    scale-free ``fractal`` component without parametric peak assumptions; subtracting
    it from ``mixed`` yields the residual ``oscillatory`` spectrum.

    Args:
        data: 1-D ``(n_times,)`` or 2-D channel-major ``(n_channels, n_times)``
            finite real numeric signal (``n_times >= 16``).
        fs: Sampling frequency in Hz (strictly positive finite scalar).
        freq_range_hz: Optional ``(f_low, f_high)`` in Hz with
            ``0 < f_low < f_high <= fs / (2 * max(hset))``. Defaults to
            ``(fs / nperseg, fs / (2 * max(hset)))``.
        hset: 1-D sequence of distinct resampling factors strictly greater than
            ``1.0``. Each factor is approximated by a reduced rational ``p/q`` with
            denominator limit 100. Defaults to ``1.10, 1.15, ..., 1.90``.
        nperseg: Welch segment length in samples (``8 <= nperseg <= min_down_len``
            where ``min_down_len`` is the shortest downsampled trace across ``hset``).
            Defaults to ``min(min_down_len, max(8, int(fs)))``.
        noverlap: Welch segment overlap in samples (``0 <= noverlap < nperseg``).
            Defaults to ``nperseg // 2``.
        fit_aperiodic: If ``True``, fit an OLS log-log line to ``fractal`` over the
            returned frequencies, reporting positive ``aperiodic_exponent``
            (``-slope``), ``aperiodic_offset``, and ``aperiodic_r2``.
        signal_class: Optional signal class tag validated via
            :func:`jnwb._units._check_signal_class`.

    Returns:
        IRASAResult: Structured dataclass supporting attribute and mapping access
        and ``.to_dict()``.

    Raises:
        ValueError: If inputs contain non-finite, boolean, complex, or masked
            values, if ``freq_range_hz`` exceeds the alias-free limit
            ``fs / (2 * max(hset))``, if ``nperseg`` exceeds the shortest
            downsampled length, or if any parameter is invalid.

    Notes:
        - ``mixed == fractal + oscillatory`` holds up to floating-point rounding.
          In finite samples, ``oscillatory`` can take small negative values where
          the resampled geometric-mean median slightly exceeds ``mixed``.
        - Constant/flat rows are flagged in ``flat_mask``, return exact ``0.0``
          spectra, and yield ``NaN`` aperiodic fit values.
        - Raw power arrays saturate to ``inf``/``0`` outside roughly
          ``[1e-154, 1e154]`` input amplitude while ``aperiodic_exponent``,
          ``aperiodic_offset``, and ``aperiodic_r2`` remain exact in log space.
        - Uses ``scipy.signal.resample_poly(..., padtype="line")`` with
          ``scipy.signal.welch(window="hann", scaling="density", detrend="constant", nfft=nperseg)``
          (returning power spectral density in ``(input units)^2 / Hz`` without FFT
          zero-padding) and restricts frequencies to ``<= fs / (2 * max(h_resolved))``.
          With a single or very small ``hset``, the FIR anti-aliasing filter rolls off
          by roughly 3 dB near ``fs / (2 * max(h_resolved))``; the default 17-factor
          ``hset`` keeps the median well inside its passband.

    References:
        Wen, H., & Liu, Z. (2016). Separating fractal and oscillatory components in
        the power spectrum of neurophysiological signal. Brain Topography, 29(1),
        13-26. doi:10.1007/s10548-015-0448-0

        Welch, P. D. (1967). The use of fast Fourier transform for the estimation of
        power spectra: a method based on time averaging over short, modified
        periodograms. IEEE Transactions on Audio and Electroacoustics, 15(2), 70-73.
        doi:10.1109/TAU.1967.1161901
    """
    func_name = "irasa"
    _check_signal_class(func_name, signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    data_2d, fs_val, is_1d = _validate_irasa_data(data, fs, func_name)
    rationals, h_resolved = _validate_hset(hset, func_name)
    n_ch, n_times = data_2d.shape
    (
        nperseg_val,
        noverlap_val,
        f_lo,
        f_hi,
        freq_mask,
        freqs_hz,
        fit_flag,
        min_down_len,
        nyquist_eff,
    ) = _validate_segmentation_and_band(
        n_times, fs_val, rationals, nperseg, noverlap, freq_range_hz, fit_aperiodic, func_name
    )

    norm_rows, log_scale_sq, flat_mask = _normalize_rows(data_2d)
    n_freqs = freqs_hz.size
    mixed_norm = np.zeros((n_ch, n_freqs), dtype=np.float64)
    fractal_norm = np.zeros((n_ch, n_freqs), dtype=np.float64)
    osc_norm = np.zeros((n_ch, n_freqs), dtype=np.float64)

    active_idx = np.flatnonzero(~flat_mask)
    if active_idx.size > 0:
        active_rows = norm_rows[active_idx]
        _, psd_mix = welch(
            active_rows,
            fs=fs_val,
            window="hann",
            nperseg=nperseg_val,
            noverlap=noverlap_val,
            nfft=nperseg_val,
            detrend="constant",
            scaling="density",
            axis=-1,
        )
        psd_mix = psd_mix[:, freq_mask]

        geo_stack = np.empty((len(rationals), active_idx.size, n_freqs), dtype=np.float64)
        for h_i, (p, q) in enumerate(rationals):
            y_up = resample_poly(active_rows, up=p, down=q, axis=-1, padtype="line")
            y_down = resample_poly(active_rows, up=q, down=p, axis=-1, padtype="line")
            _, s_up = welch(
                y_up,
                fs=fs_val,
                window="hann",
                nperseg=nperseg_val,
                noverlap=noverlap_val,
                nfft=nperseg_val,
                detrend="constant",
                scaling="density",
                axis=-1,
            )
            _, s_down = welch(
                y_down,
                fs=fs_val,
                window="hann",
                nperseg=nperseg_val,
                noverlap=noverlap_val,
                nfft=nperseg_val,
                detrend="constant",
                scaling="density",
                axis=-1,
            )
            geo_stack[h_i] = np.sqrt(np.maximum(s_up[:, freq_mask], 0.0)) * np.sqrt(
                np.maximum(s_down[:, freq_mask], 0.0)
            )

        psd_frac = np.median(geo_stack, axis=0)
        psd_osc = psd_mix - psd_frac
        mixed_norm[active_idx] = psd_mix
        fractal_norm[active_idx] = psd_frac
        osc_norm[active_idx] = psd_osc

    mixed_out = _rescale_signed_power(mixed_norm, log_scale_sq)
    fractal_out = _rescale_signed_power(fractal_norm, log_scale_sq)
    osc_out = _rescale_signed_power(osc_norm, log_scale_sq)

    aperiodic_exponent: float | np.ndarray | None = None
    aperiodic_offset: float | np.ndarray | None = None
    aperiodic_r2: float | np.ndarray | None = None
    if fit_flag:
        exp_arr, off_arr, r2_arr = _fit_loglog_aperiodic(freqs_hz, fractal_norm, log_scale_sq)
        if is_1d:
            aperiodic_exponent = float(exp_arr[0])
            aperiodic_offset = float(off_arr[0])
            aperiodic_r2 = float(r2_arr[0])
        else:
            aperiodic_exponent = exp_arr
            aperiodic_offset = off_arr
            aperiodic_r2 = r2_arr

    params: dict[str, Any] = {
        "fs": float(fs_val),
        "freq_range_hz": [float(f_lo), float(f_hi)],
        "nyquist_eff_hz": float(nyquist_eff),
        "nperseg": int(nperseg_val),
        "noverlap": int(noverlap_val),
        "min_down_len": int(min_down_len),
        "hset_rationals": [[int(p), int(q)] for p, q in rationals],
        "fit_aperiodic": fit_flag,
        "signal_class": checked_class,
        "input_ndim": 1 if is_1d else 2,
    }

    if is_1d:
        mixed_out = mixed_out[0]
        fractal_out = fractal_out[0]
        osc_out = osc_out[0]

    return IRASAResult(
        freqs_hz=freqs_hz,
        mixed=mixed_out,
        fractal=fractal_out,
        oscillatory=osc_out,
        aperiodic_exponent=aperiodic_exponent,
        aperiodic_offset=aperiodic_offset,
        aperiodic_r2=aperiodic_r2,
        hset=h_resolved,
        flat_mask=flat_mask,
        n_channels=int(n_ch),
        n_freqs=int(n_freqs),
        params=params,
    )
