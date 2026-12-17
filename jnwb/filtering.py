'''Digital filtering routines for continuous neural and physiological time series.

Provides Second-Order Sections (SOS) bandpass and notch filtering with explicit
distinction between zero-phase forward-backward filtering (acausal, zero phase distortion,
doubled effective filter order) and causal forward-only filtering (preserves filter delay).
'''
from __future__ import annotations

from typing import Optional, Tuple

import numpy as np
from scipy import signal

from ._units import Default, REQUIRED, require_positive_fs, resolve_unit_alias


def bandpass_filter(
    data: np.ndarray,
    fs: float,
    low_cut_hz: float = Default(REQUIRED),
    high_cut_hz: float = Default(REQUIRED),
    order: int = 4,
    zero_phase: bool = True,
    axis: int = -1,
    *,
    low_cut: float = Default(REQUIRED),
    high_cut: float = Default(REQUIRED),
) -> np.ndarray:
    '''Apply a Butterworth bandpass filter using Second-Order Sections (SOS).

    Args:
        data: Samples, any units, of any float-convertible dtype; filtered along `axis`. Must be
            finite.
        fs: Sampling rate in Hz; strictly positive.
        low_cut_hz: Lower band edge in Hz; strictly positive and below `high_cut_hz`.
        high_cut_hz: Upper band edge in Hz; below the Nyquist frequency `fs / 2`.
        order: Butterworth order; at least 1. Zero-phase filtering doubles the effective order.
        zero_phase: `True` for forward-backward filtering (acausal, no phase delay); `False` for
            causal forward-only filtering, which keeps the filter delay.
        axis: Axis of `data` along which to filter (the sample axis).
        low_cut: Deprecated alias for ``low_cut_hz`` (in Hz).
        high_cut: Deprecated alias for ``high_cut_hz`` (in Hz).

    Raises:
        TypeError: `low_cut_hz` (and `low_cut`) or `high_cut_hz` (and `high_cut`) is omitted.
        ValueError: `fs` is not finite and positive; `low_cut_hz` is not finite and positive;
            `high_cut_hz` is at or above the Nyquist frequency `fs / 2`; `low_cut_hz` is not below
            `high_cut_hz`; `order` is below 1; `data` holds NaN or Inf; or the signal along `axis` is too short for zero-phase
            filtering.

    References:
        Virtanen, P., et al. (2020). SciPy 1.0: fundamental algorithms for
        scientific computing in Python. Nat. Methods. doi:10.1038/s41592-019-0686-2
        -- the scipy.signal routines this runs through: Butterworth SOS design
        (butter) with zero-phase forward-backward (sosfiltfilt) or causal forward
        (sosfilt) application. The paper describes the library, not this filter.
    '''
    require_positive_fs(fs, "bandpass_filter")
    low_cut_hz = resolve_unit_alias(
        low_cut_hz,
        low_cut,
        canonical_name="low_cut_hz",
        alias_name="low_cut",
        func_name="bandpass_filter",
    )
    high_cut_hz = resolve_unit_alias(
        high_cut_hz,
        high_cut,
        canonical_name="high_cut_hz",
        alias_name="high_cut",
        func_name="bandpass_filter",
    )
    nyquist = fs / 2.0
    if isinstance(low_cut_hz, bool) or not np.isfinite(low_cut_hz):
        raise ValueError(f"low_cut_hz must be finite; got {low_cut_hz}.")
    if low_cut_hz <= 0:
        raise ValueError(f"low_cut_hz must be strictly positive; got {low_cut_hz}.")
    if isinstance(high_cut_hz, bool) or not np.isfinite(high_cut_hz):
        raise ValueError(f"bandpass_filter: high_cut_hz must be finite; got {high_cut_hz}.")
    if high_cut_hz >= nyquist:
        raise ValueError(f"high_cut_hz ({high_cut_hz} Hz) must be less than Nyquist frequency ({nyquist} Hz).")
    if low_cut_hz >= high_cut_hz:
        raise ValueError(f"low_cut_hz ({low_cut_hz}) must be strictly less than high_cut_hz ({high_cut_hz}).")
    if isinstance(order, bool) or not isinstance(order, (int, np.integer)) or order < 1:
        raise ValueError(f"Filter order must be a positive integer >= 1; got {order}.")

    arr = np.asarray(data, dtype=float)
    if not np.isfinite(arr).all():
        raise ValueError("Cannot filter data containing non-finite values (NaN or Inf). Repair or omit missing values prior to filtering.")

    sos = signal.butter(order, [low_cut_hz, high_cut_hz], btype="bandpass", fs=fs, output="sos")
    if zero_phase:
        try:
            return signal.sosfiltfilt(sos, arr, axis=axis)
        except ValueError as err:
            raise ValueError(
                f"Signal length along axis {axis} ({arr.shape[axis]}) is too short for zero-phase "
                f"bandpass filtering with order {order}: {err}"
            ) from err
    return signal.sosfilt(sos, arr, axis=axis)


def notch_filter(
    data: np.ndarray,
    fs: float,
    freq_hz: float = Default(60.0),
    q: float = 30.0,
    zero_phase: bool = True,
    axis: int = -1,
    *,
    freq: float = Default(60.0),
) -> np.ndarray:
    '''Apply an IIR notch filter using Second-Order Sections (SOS) conversion.

    Args:
        data: Samples, any units, of any float-convertible dtype; filtered along `axis`. Must be
            finite.
        fs: Sampling rate in Hz; strictly positive.
        freq_hz: Notch centre frequency in Hz; strictly positive and below the Nyquist frequency
            `fs / 2`.
        q: Quality factor, dimensionless: `freq_hz` divided by the -3 dB bandwidth in Hz; strictly
            positive.
        zero_phase: `True` for forward-backward filtering (acausal, no phase delay); `False` for
            causal forward-only filtering, which keeps the filter delay.
        axis: Axis of `data` along which to filter (the sample axis).
        freq: Deprecated alias for ``freq_hz`` (in Hz).

    Raises:
        ValueError: `fs` is not finite and positive; `freq_hz` is not finite and positive; `freq_hz` is
            at or above the Nyquist frequency `fs / 2`; `q` is not finite and positive; `data` holds
            NaN or Inf; or the
            signal along `axis` is too short for zero-phase filtering.

    References:
        Virtanen, P., et al. (2020). SciPy 1.0: fundamental algorithms for
        scientific computing in Python. Nat. Methods. doi:10.1038/s41592-019-0686-2
        -- the scipy.signal routines this runs through: notch design (iirnotch),
        transfer-function to SOS conversion (tf2sos), and zero-phase (sosfiltfilt)
        or causal (sosfilt) application. The paper describes the library, not this filter.
    '''
    require_positive_fs(fs, "notch_filter")
    freq_hz = resolve_unit_alias(
        freq_hz,
        freq,
        canonical_name="freq_hz",
        alias_name="freq",
        func_name="notch_filter",
    )
    nyquist = fs / 2.0
    if not np.isfinite(freq_hz):
        raise ValueError(f"freq_hz must be finite; got {freq_hz}.")
    if not np.isfinite(q):
        raise ValueError(f"q must be finite; got {q}.")
    if freq_hz <= 0:
        raise ValueError(f"Notch center frequency must be strictly positive; got {freq_hz}.")
    if freq_hz >= nyquist:
        raise ValueError(f"Notch frequency ({freq_hz} Hz) must be less than Nyquist frequency ({nyquist} Hz).")
    if q <= 0:
        raise ValueError(f"Quality factor q must be strictly positive; got {q}.")

    arr = np.asarray(data, dtype=float)
    if not np.isfinite(arr).all():
        raise ValueError("Cannot filter data containing non-finite values (NaN or Inf). Repair or omit missing values prior to filtering.")

    b, a = signal.iirnotch(freq_hz, q, fs=fs)
    sos = signal.tf2sos(b, a)
    if zero_phase:
        try:
            return signal.sosfiltfilt(sos, arr, axis=axis)
        except ValueError as err:
            raise ValueError(
                f"Signal length along axis {axis} ({arr.shape[axis]}) is too short for zero-phase "
                f"notch filtering: {err}"
            ) from err
    return signal.sosfilt(sos, arr, axis=axis)


def _validate_causal_envelope_args(
    x: np.ndarray,
    fs: float,
    band_hz: Tuple[float, float],
    smooth_ms: float,
    axis: int,
    order: int,
) -> tuple[np.ndarray, float, float, int]:
    """Validate and normalize inputs for `causal_band_envelope`."""
    require_positive_fs(fs, "causal_band_envelope")
    if isinstance(band_hz, (str, bytes)) or not hasattr(band_hz, "__len__"):
        raise TypeError("band_hz must be a 2-element sequence (low_hz, high_hz).")
    if len(band_hz) != 2:
        raise ValueError(f"band_hz must have length 2; got {len(band_hz)}.")
    low_raw, high_raw = band_hz
    if isinstance(low_raw, bool) or isinstance(high_raw, bool):
        raise TypeError("band_hz entries must be real numbers, not bool.")
    low_hz, high_hz = float(low_raw), float(high_raw)
    nyquist = float(fs) / 2.0
    if not (np.isfinite(low_hz) and np.isfinite(high_hz)):
        raise ValueError(f"band_hz entries must be finite; got {band_hz}.")
    if not (0.0 < low_hz < high_hz < nyquist):
        raise ValueError(
            f"band_hz must satisfy 0 < low_hz < high_hz < fs / 2 ({nyquist}); got {band_hz}."
        )
    if isinstance(smooth_ms, bool):
        raise TypeError("smooth_ms must be a positive finite number, not bool.")
    if not isinstance(smooth_ms, (int, float, np.integer, np.floating)):
        raise TypeError(f"smooth_ms must be a real number; got {type(smooth_ms).__name__}.")
    smooth_val = float(smooth_ms)
    if not np.isfinite(smooth_val) or smooth_val <= 0.0:
        raise ValueError(f"smooth_ms must be finite and strictly positive; got {smooth_ms}.")
    if isinstance(order, bool) or not isinstance(order, (int, np.integer)):
        raise TypeError(f"order must be an integer >= 1; got {order!r}.")
    if order < 1:
        raise ValueError(f"order must be >= 1; got {order}.")
    if isinstance(axis, bool) or not isinstance(axis, (int, np.integer)):
        raise TypeError(f"axis must be an integer; got {axis!r}.")
    arr = np.asarray(x, dtype=float)
    if arr.ndim < 1:
        raise ValueError("x must be at least 1-dimensional.")
    if axis < -arr.ndim or axis >= arr.ndim:
        raise ValueError(f"axis {axis} is out of bounds for array of dimension {arr.ndim}.")
    norm_axis = int(axis) % arr.ndim
    if arr.shape[norm_axis] == 0:
        raise ValueError(f"x must be non-empty along axis {axis}.")
    if not np.isfinite(arr).all():
        raise ValueError("x must contain only finite values (no NaN or Inf).")
    return arr, low_hz, high_hz, norm_axis


def causal_band_envelope(
    x: np.ndarray,
    fs: float,
    band_hz: Tuple[float, float],
    *,
    smooth_ms: float,
    axis: int = -1,
    order: int = 4,
) -> Tuple[np.ndarray, float]:
    '''Compute a strictly causal bandpass-rectified-smoothed amplitude envelope and its group delay.

    Applies a causal Butterworth SOS bandpass filter, full-wave rectification (`abs`), and a
    left-edge-padded causal moving-average FIR smoother of duration `smooth_ms`.

    Args:
        x: Input signal array (`ndim >= 1`), any units, finite, non-empty along `axis`.
        fs: Sampling rate in Hz; strictly positive and finite.
        band_hz: `(low_hz, high_hz)` passband edges in Hz with `0 < low_hz < high_hz < fs / 2`.
        smooth_ms: Required keyword-only causal boxcar smoothing window duration in milliseconds;
            finite and strictly positive.
        axis: Sample axis of `x` (default `-1`).
        order: Butterworth filter order; integer `>= 1` (default `4`).

    Returns:
        `(envelope, group_delay_ms)`: `envelope` has the same shape and amplitude units as `x`;
        `group_delay_ms` is the combined bandpass (at band centre frequency) and moving-average
        group delay in milliseconds.

    Raises:
        TypeError: `smooth_ms` is missing or bool/non-numeric; `band_hz` is not a 2-element
            sequence or has bool entries; `order` or `axis` is bool or non-integer.
        ValueError: `fs` is not finite and positive; `band_hz` does not have length 2 or violates
            `0 < low_hz < high_hz < fs / 2`; `smooth_ms` is not finite and positive; `order < 1`;
            `x` has `ndim < 1`, is empty along `axis`, or contains NaN/Inf; or `axis` is out of
            bounds.

    References:
        Virtanen, P., et al. (2020). SciPy 1.0: fundamental algorithms for
        scientific computing in Python. Nat. Methods. doi:10.1038/s41592-019-0686-2
        -- Butterworth SOS design (`butter`), causal IIR/FIR filtering (`sosfilt`, `lfilter`),
        and section group delay (`group_delay`).
    '''
    arr, low_hz, high_hz, norm_axis = _validate_causal_envelope_args(
        x, fs, band_hz, smooth_ms, axis, order
    )
    fs_val = float(fs)
    sos = signal.butter(int(order), [low_hz, high_hz], btype="bandpass", fs=fs_val, output="sos")
    bp = signal.sosfilt(sos, arr, axis=norm_axis)
    rect = np.abs(bp)

    m = max(1, int(round(float(smooth_ms) * fs_val / 1000.0)))
    if m > 1:
        rect_last = np.moveaxis(rect, norm_axis, -1)
        pad = np.repeat(rect_last[..., :1], m - 1, axis=-1)
        padded = np.concatenate([pad, rect_last], axis=-1)
        b_ma = np.full(m, 1.0 / m, dtype=float)
        smoothed_last = signal.lfilter(b_ma, [1.0], padded, axis=-1)[..., m - 1:]
        envelope = np.moveaxis(smoothed_last, -1, norm_axis)
    else:
        envelope = rect

    f_center = 0.5 * (low_hz + high_hz)
    sos_delay_samples = sum(
        float(signal.group_delay((sec[:3], sec[3:]), w=[f_center], fs=fs_val)[1][0])
        for sec in sos
    )
    ma_delay_samples = (m - 1) / 2.0
    group_delay_ms = float((sos_delay_samples + ma_delay_samples) * 1000.0 / fs_val)
    return envelope, group_delay_ms


def _resolve_notch_harmonics_count(
    f0: float, nyquist: float, n_harmonics: Optional[int]
) -> int:
    if n_harmonics is None:
        k_max = int(np.floor((nyquist - 1e-9) / f0))
        if k_max < 1:
            raise ValueError(f"No harmonics of {f0} Hz lie strictly below Nyquist ({nyquist} Hz).")
        return k_max
    if isinstance(n_harmonics, (bool, np.bool_)) or not isinstance(n_harmonics, (int, np.integer)):
        raise TypeError(f"n_harmonics must be an integer or None; got {type(n_harmonics).__name__}")
    k_max = int(n_harmonics)
    if k_max < 1:
        raise ValueError(f"n_harmonics must be >= 1; got {k_max}")
    if k_max * f0 >= nyquist:
        raise ValueError(
            f"Harmonic {k_max} * {f0} = {k_max * f0} Hz reaches or exceeds Nyquist ({nyquist} Hz)."
        )
    return k_max


def notch_harmonics(
    data: np.ndarray,
    fs: float,
    line_freq_hz: float = 60.0,
    n_harmonics: Optional[int] = None,
    q: float = 30.0,
    zero_phase: bool = True,
    axis: int = -1,
    *,
    bad_channel_mask: Optional[np.ndarray] = None,
) -> np.ndarray:
    '''Apply sequential IIR notch filters at a line frequency and its harmonics.

    Args:
        data: Samples, any units, of any float-convertible dtype; filtered along ``axis``.
        fs: Sampling rate in Hz; strictly positive.
        line_freq_hz: Fundamental line-noise frequency in Hz (default ``60.0``), strictly
            positive and below Nyquist ``fs / 2``.
        n_harmonics: Number of harmonics ``1..n_harmonics`` to notch. ``None`` (default)
            selects all harmonics strictly below Nyquist.
        q: Quality factor for each notch (dimensionless, strictly positive, default ``30.0``).
        zero_phase: ``True`` for acausal forward-backward filtering, ``False`` for causal.
        axis: Sample axis of ``data`` (default ``-1``).
        bad_channel_mask: Optional 1-D boolean mask for 2-D ``data`` flagging bad channels
            along the non-sample axis; bad channels are skipped and returned as ``NaN``.

    Returns:
        Filtered array matching ``data`` shape.

    Raises:
        TypeError: If ``n_harmonics`` is boolean or non-integer.
        ValueError: If ``fs``, ``line_freq_hz``, ``q``, or ``n_harmonics`` is invalid, if
            any requested harmonic reaches or exceeds Nyquist, if ``bad_channel_mask`` is
            invalid or leaves zero good channels, or if good data contains NaN or Inf.

    References:
        Virtanen, P., et al. (2020). SciPy 1.0: fundamental algorithms for
        scientific computing in Python. Nat. Methods. doi:10.1038/s41592-019-0686-2
        -- delegates each harmonic stage to :func:`notch_filter`.
    '''
    require_positive_fs(fs, "notch_harmonics")
    fs_val = float(fs)
    nyquist = fs_val / 2.0
    if isinstance(line_freq_hz, (bool, np.bool_)) or not np.isfinite(line_freq_hz) or float(line_freq_hz) <= 0.0:
        raise ValueError(f"line_freq_hz must be finite and strictly positive; got {line_freq_hz!r}")
    f0 = float(line_freq_hz)
    if f0 >= nyquist:
        raise ValueError(f"line_freq_hz ({f0} Hz) must be less than Nyquist frequency ({nyquist} Hz).")

    k_max = _resolve_notch_harmonics_count(f0, nyquist, n_harmonics)

    if isinstance(q, (bool, np.bool_)) or not np.isfinite(q) or float(q) <= 0.0:
        raise ValueError(f"Quality factor q must be finite and strictly positive; got {q}.")
    q_val = float(q)

    arr = np.asarray(data, dtype=float)
    if isinstance(axis, (bool, np.bool_)) or not isinstance(axis, (int, np.integer)):
        raise ValueError(f"axis must be an integer; got {axis!r}")
    axis_int = int(axis)
    if not -arr.ndim <= axis_int < arr.ndim:
        raise ValueError(f"axis {axis_int} is out of range for data of shape {arr.shape}")

    if bad_channel_mask is None:
        norm_axis = axis_int
        work = arr
    else:
        if arr.ndim != 2:
            raise ValueError(f"bad_channel_mask requires 2-D data, got shape {arr.shape}")
        norm_axis = axis_int % 2
        ch_axis = 1 - norm_axis
        bad = np.asarray(bad_channel_mask, dtype=bool)
        if bad.ndim != 1 or bad.shape[0] != arr.shape[ch_axis]:
            raise ValueError(
                f"bad_channel_mask must be 1-D with length {arr.shape[ch_axis]}, got shape {bad.shape}"
            )
        if np.all(bad):
            raise ValueError("notch_harmonics: bad_channel_mask leaves zero good channels")
        good_idx = ~bad
        work = arr[good_idx, :] if ch_axis == 0 else arr[:, good_idx]

    if not np.isfinite(work).all():
        raise ValueError(
            "Cannot filter data containing non-finite values (NaN or Inf). "
            "Repair or omit missing values prior to filtering."
        )

    sos_list = [
        signal.tf2sos(*signal.iirnotch(k * f0, q_val, fs=fs_val))
        for k in range(1, k_max + 1)
    ]
    if zero_phase:
        for sos in sos_list:
            try:
                work = signal.sosfiltfilt(sos, work, axis=norm_axis)
            except ValueError as err:
                raise ValueError(
                    f"Signal length along axis {axis_int} ({work.shape[norm_axis]}) is too short "
                    f"for zero-phase notch filtering: {err}"
                ) from err
    else:
        work = signal.sosfilt(np.vstack(sos_list), work, axis=norm_axis)

    if bad_channel_mask is None:
        return work

    out = np.full(arr.shape, np.nan, dtype=float)
    if ch_axis == 0:
        out[good_idx, :] = work
    else:
        out[:, good_idx] = work
    return out
