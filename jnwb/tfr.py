"""Time-Frequency Representation (TFR) module for jnwb.

Provides the canonical, minimal complex Morlet wavelet transform primitive
(`complex_tfr`), exact discrete wavelet normalization, Cone of Influence (COI)
boundary masking, and direct compatibility with `TFRAccumulator`.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from typing import Optional, Tuple, Union

import numpy as np
from scipy import fft as sp_fft

from . import _backend
from ._backend import CPU, CUDA, METAL, resolve_device, warn_device_fallback
from ._units import Default, REQUIRED, require_positive_fs, resolve_unit_alias


@dataclass(frozen=True)
class ComplexTFR:
    """Container for complex Time-Frequency Representation outputs.

    Attributes:
        z: Complex wavelet coefficients tensor of shape (..., n_freqs, n_times).
        freqs: 1D array of frequency coordinates in Hz.
        times: 1D array of relative time coordinates in seconds.
        coi_mask: Boolean array matching or broadcastable to `z`, where True indicates
            samples no part of whose kernel support fell outside the signal. By default the
            region is the kernel half-width itself, `ceil(cutoff_sigma * sigma_t * fs)`, so
            a True sample is one that `mode="same"` zero-padding could not reach. Take any
            average *after* masking.

            This used to be built from an independent `coi_sigma` (2.0) while the kernel
            was truncated at `cutoff_sigma` (4.0), so samples between 2 and 4 sigma of the
            edge convolved against zero-padding and were still marked valid: on a unit
            cosine over a 1000-unit DC offset the largest response inside the mask was 28.6
            at `n_cycles=3`. An explicitly passed `coi_sigma` still sets the region, and
            warns when it is narrower than the kernel.
        fs: Sampling rate in Hz.
        n_cycles: 1D array of wavelet cycles per frequency bin.
        normalization: Normalization scheme applied ('amplitude' or 'energy').
        device: 'cpu', 'cuda' or 'metal', whichever computed `z`; any other value raises
            ValueError.
    """

    z: np.ndarray
    freqs: np.ndarray
    times: np.ndarray
    coi_mask: np.ndarray
    fs: float
    n_cycles: np.ndarray
    normalization: str
    device: str = CPU

    def __post_init__(self) -> None:
        """Validate ``device`` against supported backends.

        Raises:
            ValueError: If ``device`` is not a string or not one of ``'cpu'``, ``'cuda'``,
                or ``'metal'``.
        """
        # `device` records what computed `z`; any string was accepted, so a hand-built
        # container could carry a device no path of this package has.
        if not isinstance(self.device, str) or self.device not in (CPU, CUDA, METAL):
            raise ValueError(
                f"ComplexTFR.device must be one of {(CPU, CUDA, METAL)}; got {self.device!r}."
            )

    @property
    def power(self) -> np.ndarray:
        """Instantaneous power (|z|^2)."""
        return np.abs(self.z) ** 2

    @property
    def phase(self) -> np.ndarray:
        """Instantaneous phase in radians (-pi, pi]."""
        return np.angle(self.z)

    @property
    def amplitude(self) -> np.ndarray:
        """Instantaneous amplitude magnitude (|z|)."""
        return np.abs(self.z)

    @property
    def shape(self) -> Tuple[int, ...]:
        return self.z.shape

    @property
    def dtype(self) -> np.dtype:
        return self.z.dtype


def morlet_wavelet(
    f0_hz: float = Default(REQUIRED),
    fs: float = Default(REQUIRED),
    n_cycles: float = 5.0,
    normalization: str = "amplitude",
    cutoff_sigma: float = 4.0,
    *,
    f0: float = Default(REQUIRED),
) -> Tuple[np.ndarray, np.ndarray]:
    """Generate a discrete complex Morlet wavelet kernel.

    Args:
        f0_hz: Center frequency in Hz (must be > 0 and < fs / 2).
        fs: Sampling rate in Hz (must be > 0).
        n_cycles: Number of wavelet cycles (must be > 0).
        normalization: 'amplitude' (scaled by 2/sum(gauss) such that a unit cosine 1.0 * cos(2*pi*f0_hz*t)
            yields |z| = 1.0 at f0_hz to within 3e-4 at n_cycles 3, 5 and 7, measured at fs
            1000 Hz over f0_hz of 5 to 150 Hz; the error grows below 3 cycles, to about 0.6 at
            n_cycles 1) or 'energy' (L2-normalized such that sum(|w|^2) = 1.0).
        cutoff_sigma: Kernel truncation half-width in units of sigma_t (default 4.0).
        f0: Deprecated alias for ``f0_hz`` (in Hz).

    Returns:
        (t, w): Time vector in seconds centered at 0, and complex wavelet kernel w.

    Notes:
        The kernel carries the Morlet admissibility correction, so ``sum(w) == 0`` to
        floating-point precision at every ``n_cycles`` and the transform has no response
        at DC. Without it the truncated kernel had ``|sum(w)| = 1.21`` at ``n_cycles=1``,
        and a constant offset entered the transform as oscillatory amplitude: a unit
        cosine on a 1000-unit offset reported a peak ``|z|`` of 1214 instead of 1.

    References:
        Torrence, C., & Compo, G. P. (1998). A practical guide to wavelet analysis. Bull.
        Am. Meteorol. Soc. doi:10.1175/1520-0477(1998)079<0061:APGTWA>2.0.CO;2
        -- the Morlet wavelet, a plane wave under a Gaussian (section 3b, eq. 1), with
        ``sigma_t = n_cycles / (2 pi f0)``. ``normalization='energy'`` is the paper's
        unit-energy normalization (section 3c, eq. 6); the default ``'amplitude'`` is
        this function's own, chosen so a unit cosine reads as amplitude 1.

    Raises:
        TypeError: If required arguments (``f0_hz`` or ``fs``) are omitted.
        ValueError: `f0_hz` or `fs` is not finite, or `f0_hz` is not positive, or `f0_hz` is at or above
            `fs / 2`; `fs` is not positive; `n_cycles` is not finite or not positive; `cutoff_sigma`
            is not finite or is negative; or `normalization` is neither `'amplitude'` nor
            `'energy'`.
    """
    if isinstance(fs, Default):
        raise TypeError("morlet_wavelet requires fs.")
    f0 = resolve_unit_alias(
        f0_hz,
        f0,
        canonical_name="f0_hz",
        alias_name="f0",
        func_name="morlet_wavelet",
    )
    if not np.isfinite(f0):
        raise ValueError(f"f0_hz must be finite, got {f0}")
    if f0 <= 0:
        raise ValueError(f"f0_hz must be positive, got {f0}")
    require_positive_fs(fs, "morlet_wavelet")
    if f0 >= fs / 2.0:
        raise ValueError(f"f0_hz ({f0} Hz) must be below Nyquist limit ({fs / 2.0} Hz)")
    if not np.isfinite(n_cycles):
        raise ValueError(f"n_cycles must be finite, got {n_cycles}")
    if n_cycles <= 0:
        raise ValueError(f"n_cycles must be positive, got {n_cycles}")
    if not np.isfinite(cutoff_sigma):
        raise ValueError(f"cutoff_sigma must be finite, got {cutoff_sigma}")
    if cutoff_sigma < 0:
        raise ValueError(f"cutoff_sigma must be non-negative, got {cutoff_sigma}")

    sigma_t = n_cycles / (2.0 * np.pi * f0)
    K = int(np.ceil(cutoff_sigma * sigma_t * fs))
    t = np.arange(-K, K + 1, dtype=np.float64) / fs
    gauss = np.exp(- (t ** 2) / (2.0 * sigma_t ** 2))
    oscillation = np.exp(1j * 2.0 * np.pi * f0 * t)
    # Admissibility (DC) correction: subtract the Gaussian-weighted mean of the complex
    # exponential so the discrete, truncated kernel integrates to zero.
    oscillation = oscillation - (np.sum(gauss * oscillation) / np.sum(gauss))
    raw = gauss * oscillation

    if normalization == "amplitude":
        norm_factor = 2.0 / np.sum(gauss)
    elif normalization == "energy":
        norm_factor = 1.0 / np.sqrt(np.sum(np.abs(raw) ** 2))
    else:
        raise ValueError(f"Unknown normalization: '{normalization}'. Expected 'amplitude' or 'energy'.")

    return t, raw * norm_factor


def _convolve_gpu(arr, kernels, time_dim, out_shape, dtype):
    """Run every kernel's convolution on the GPU; return a NumPy array shaped like the CPU path."""
    import cupy as cp
    from cupyx.scipy.signal import fftconvolve

    x = cp.asarray(arr)
    z = np.empty(out_shape, dtype=dtype)
    for fi, w in enumerate(kernels):
        sl = [slice(None)] * len(out_shape)
        sl[time_dim] = fi
        z[tuple(sl)] = cp.asnumpy(fftconvolve(x, cp.asarray(w), mode="same", axes=time_dim)).astype(dtype)
    return z


def _convolve_jax(arr, kernels, time_dim, out_shape, dtype, jax_device):
    """Run every kernel's convolution through JAX on ``jax_device``, in 32 bits.

    The Metal path. ``mode="same"`` is written out: a full linear convolution by FFT of
    length ``n_times + len(w) - 1``, cropped to the ``n_times`` samples centred on the
    input, which is the crop :func:`scipy.signal.fftconvolve` applies. Every kernel has odd
    length ``2K + 1``, so the crop starts at ``K``.
    """
    import jax
    import jax.numpy as jnp

    moved = np.moveaxis(np.asarray(arr, dtype=np.float32), time_dim, -1)
    n_times = moved.shape[-1]
    x = jax.device_put(moved, jax_device)
    z = np.empty(out_shape, dtype=dtype)
    for fi, w in enumerate(kernels):
        w_flat = np.asarray(w, dtype=np.complex64).ravel()
        n_full = n_times + w_flat.size - 1
        start = (w_flat.size - 1) // 2
        spectrum = jnp.fft.fft(x, n=n_full) * jnp.fft.fft(jax.device_put(w_flat, jax_device), n=n_full)
        full = np.asarray(jnp.fft.ifft(spectrum))
        sl = [slice(None)] * len(out_shape)
        sl[time_dim] = fi
        z[tuple(sl)] = np.moveaxis(full[..., start:start + n_times], -1, time_dim).astype(dtype)
    return z


def _validate_tfr_inputs(
    data: np.ndarray,
    fs: float,
    freqs: np.ndarray,
    n_cycles: Union[float, np.ndarray],
    time_axis: int,
    dtype: np.dtype,
    coi_sigma: Optional[float],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    """Validate and normalize inputs for :func:`complex_tfr`."""
    arr = np.asarray(data)
    if not np.issubdtype(arr.dtype, np.number):
        raise TypeError(f"data must be numeric, got dtype {arr.dtype}")
    if not np.all(np.isfinite(arr)):
        raise ValueError("data contains NaN or Inf values")
    require_positive_fs(fs, "complex_tfr")
    if coi_sigma is not None and not np.isfinite(coi_sigma):
        raise ValueError(f"complex_tfr: coi_sigma must be finite, got {coi_sigma}")
    if coi_sigma is not None and coi_sigma < 0:
        raise ValueError(f"complex_tfr: coi_sigma must be non-negative, got {coi_sigma}")
    if not np.issubdtype(np.dtype(dtype), np.complexfloating):
        raise ValueError(
            f"complex_tfr: dtype must be a complex dtype (np.complex128 or np.complex64), "
            f"got {np.dtype(dtype)}. A real dtype silently discarded the imaginary part, so "
            "`.phase` and `.power` described the real part of the transform while the result "
            "still reported a valid normalization and device."
        )

    freqs_arr = np.asarray(freqs, dtype=np.float64)
    if freqs_arr.ndim != 1 or len(freqs_arr) == 0:
        raise ValueError(f"freqs must be a non-empty 1D array, got shape {freqs_arr.shape}")
    if not np.all(np.isfinite(freqs_arr)):
        raise ValueError("complex_tfr: freqs must contain only finite values")
    if np.any(freqs_arr <= 0):
        raise ValueError("All frequencies in freqs must be strictly positive")
    if len(freqs_arr) > 1 and np.any(np.diff(freqs_arr) <= 0):
        raise ValueError("freqs must be strictly monotonically increasing")
    if np.any(freqs_arr >= fs / 2.0):
        raise ValueError(f"All freqs must be strictly below Nyquist ({fs / 2.0} Hz)")

    n_freqs = len(freqs_arr)
    if np.isscalar(n_cycles):
        if not np.isfinite(n_cycles):
            raise ValueError(f"n_cycles must be finite, got {n_cycles}")
        if n_cycles <= 0:
            raise ValueError(f"n_cycles must be positive, got {n_cycles}")
        cycles_arr = np.full(n_freqs, float(n_cycles), dtype=np.float64)
    else:
        cycles_arr = np.asarray(n_cycles, dtype=np.float64)
        if cycles_arr.shape != freqs_arr.shape:
            raise ValueError(f"n_cycles shape {cycles_arr.shape} must match freqs shape {freqs_arr.shape}")
        if not np.all(np.isfinite(cycles_arr)):
            raise ValueError("All elements in n_cycles must be finite")
        if np.any(cycles_arr <= 0):
            raise ValueError("All elements in n_cycles must be strictly positive")

    time_dim = arr.ndim + time_axis if time_axis < 0 else time_axis
    if time_dim < 0 or time_dim >= arr.ndim:
        raise IndexError(f"time_axis {time_axis} out of bounds for array with ndim {arr.ndim}")

    return arr, freqs_arr, cycles_arr, time_dim


def _build_coi_mask(
    freqs_arr: np.ndarray,
    cycles_arr: np.ndarray,
    kernels: list[np.ndarray],
    n_times: int,
    coi_sigma: Optional[float],
    fs: float,
    prefix_shape: Tuple[int, ...],
    suffix_shape: Tuple[int, ...],
    out_shape: Tuple[int, ...],
) -> np.ndarray:
    """Build the cone-of-influence mask broadcast to ``out_shape``."""
    n_freqs = len(freqs_arr)
    coi_mask = np.ones((n_freqs, n_times), dtype=bool)
    narrower_than_kernel = []
    for fi in range(n_freqs):
        nc = cycles_arr[fi]
        sigma_t = nc / (2.0 * np.pi * freqs_arr[fi])
        # The kernel is `2 * K + 1` long, so `K` is exactly how far zero-padding reaches
        # under `mode="same"`. Measuring it from the kernel keeps the mask true to whatever
        # `cutoff_sigma` the kernel was built with, instead of re-deriving it from a
        # multiplier that was free to disagree.
        k_kernel = (kernels[fi].size - 1) // 2
        if coi_sigma is None:
            k_coi = k_kernel
        else:
            k_coi = int(np.ceil(coi_sigma * sigma_t * fs))
            if k_coi < k_kernel:
                narrower_than_kernel.append(float(freqs_arr[fi]))
        if k_coi > 0:
            coi_mask[fi, :min(k_coi, n_times)] = False
            coi_mask[fi, max(0, n_times - k_coi):] = False

    if narrower_than_kernel:
        warnings.warn(
            f"complex_tfr: coi_sigma={coi_sigma} is narrower than the kernel half-width at "
            f"{len(narrower_than_kernel)} frequency/frequencies (e.g. "
            f"{narrower_than_kernel[0]:g} Hz), so coi_mask marks samples as valid that "
            "convolved against zero-padding. Pass coi_sigma=None to derive it from the "
            "kernel.",
            RuntimeWarning,
            stacklevel=3,
        )

    # Read-only broadcast view matching z_out without materializing repeated axes
    return np.broadcast_to(
        coi_mask.reshape((1,) * len(prefix_shape) + (n_freqs, n_times) + (1,) * len(suffix_shape)),
        out_shape,
    )


def complex_tfr(
    data: np.ndarray,
    fs: float,
    freqs_hz: np.ndarray = Default(REQUIRED),
    n_cycles: Union[float, np.ndarray] = 5.0,
    time_axis: int = -1,
    normalization: str = "amplitude",
    dtype: np.dtype = np.complex128,
    coi_sigma: Optional[float] = None,
    device: str = "cpu",
    *,
    freqs: np.ndarray = Default(REQUIRED),
) -> ComplexTFR:
    """Compute complex Time-Frequency Representation via Morlet wavelet convolution.

    Args:
        data: Real-valued input signal array of arbitrary dimensionality (..., T).
        fs: Sampling rate in Hz (must be > 0).
        freqs_hz: 1D array of frequency coordinates in Hz (strictly positive and increasing).
        n_cycles: Number of wavelet cycles. Can be a scalar float or a 1D array matching `len(freqs_hz)`.
        time_axis: Axis along which time is sampled (default -1).
        normalization: 'amplitude' (default, unit cosine -> peak |z| = 1.0) or 'energy' (L2 unit energy).
        dtype: Output complex dtype (np.complex128 or np.complex64).
        coi_sigma: Multiplier on sigma_t defining the Cone of Influence. `None` (default)
            derives it from the kernel support, so the mask excludes exactly the samples
            that `mode="same"` zero-padding reached. A float sets the region explicitly and
            warns if it is narrower than the kernel half-width, because the mask then marks
            contaminated samples as valid.
        device: 'cpu' (default), 'cuda' or 'metal'. 'cuda' convolves with CuPy and
            returns NumPy arrays. 'metal' convolves through JAX on Apple's GPU, and only
            for ``dtype=np.complex64``, since Metal has no 64-bit floating point; it is
            implemented and has not been run on Metal hardware. Without a usable device,
            with 'metal' and a 64-bit dtype, or if the device run fails, the whole
            transform runs on CPU with a RuntimeWarning; `result.device` records which ran.
        freqs: Deprecated alias for ``freqs_hz`` (in Hz).

    Returns:
        ComplexTFR containing complex coefficients tensor `z`, `freqs`, `times`, and `coi_mask`.

    References:
        Torrence, C., & Compo, G. P. (1998). A practical guide to wavelet analysis. Bull.
        Am. Meteorol. Soc. doi:10.1175/1520-0477(1998)079<0061:APGTWA>2.0.CO;2
        -- the Morlet transform (section 3b) and the cone of influence (section 3g). The
        paper draws the cone at the e-folding time sqrt(2) s of the Morlet wavelet
        (Table 1), which is ``coi_sigma=np.sqrt(2)`` here. The default masks every sample
        the kernel's zero padding reaches, 4 sigma_t by default, which is wider.

    Raises:
        TypeError: `data` is not numeric.
        ValueError: `data` holds NaN or Inf; `fs` is not positive; `coi_sigma` is not finite or is
            negative; `dtype` is not complex; `freqs_hz` is not a non-empty 1-D array, holds a
            non-positive value, is not strictly increasing, or reaches `fs / 2`; `n_cycles` is not
            finite or not positive, or is an array whose shape differs from `freqs_hz` or holds a
            non-finite or non-positive value.
        IndexError: `time_axis` is out of bounds for `data`.
    """
    freqs = resolve_unit_alias(
        freqs_hz,
        freqs,
        canonical_name="freqs_hz",
        alias_name="freqs",
        func_name="complex_tfr",
    )
    arr, freqs_arr, cycles_arr, time_dim = _validate_tfr_inputs(
        data, fs, freqs, n_cycles, time_axis, dtype, coi_sigma
    )
    n_freqs = len(freqs_arr)
    n_times = arr.shape[time_dim]
    times = np.arange(n_times, dtype=np.float64) / fs

    # Pre-allocate output tensor: insert frequency axis immediately before time axis
    prefix_shape = arr.shape[:time_dim]
    suffix_shape = arr.shape[time_dim + 1:]
    out_shape = prefix_shape + (n_freqs, n_times) + suffix_shape

    # One kernel per frequency, shaped to broadcast against `arr` along time_dim
    w_shape = [1] * arr.ndim
    w_shape[time_dim] = -1
    kernels = [
        morlet_wavelet(freqs_arr[fi], fs, n_cycles=cycles_arr[fi], normalization=normalization)[1].reshape(w_shape)
        for fi in range(n_freqs)
    ]

    device_used = resolve_device(
        device, context="complex_tfr", prefer="cupy",
        supports=(CPU, CUDA, METAL), working_dtype=dtype,
    )
    z_out = None
    if device_used in (CUDA, METAL):
        try:
            if device_used == CUDA:
                z_out = _convolve_gpu(arr, kernels, time_dim, out_shape, dtype)
            else:
                z_out = _convolve_jax(arr, kernels, time_dim, out_shape, dtype, _backend.jax_metal_device())
        except Exception as exc:
            warn_device_fallback("complex_tfr", exc)
            device_used = CPU
    if z_out is None:
        z_out = np.zeros(out_shape, dtype=dtype)
        max_kernel_len = max(w.size for w in kernels)
        n_fft = sp_fft.next_fast_len(n_times + max_kernel_len - 1)
        arr_fft = sp_fft.fft(arr, n=n_fft, axis=time_dim)
        sl_crop = [slice(None)] * arr.ndim
        for fi, w in enumerate(kernels):
            w_fft = sp_fft.fft(w, n=n_fft, axis=time_dim)
            full = sp_fft.ifft(arr_fft * w_fft, axis=time_dim)
            start = (w.size - 1) // 2
            sl_crop[time_dim] = slice(start, start + n_times)
            # the frequency axis sits at time_dim in the output; time moves one to the right
            sl = [slice(None)] * len(out_shape)
            sl[time_dim] = fi
            z_out[tuple(sl)] = full[tuple(sl_crop)].astype(dtype)

    coi_broadcast = _build_coi_mask(
        freqs_arr, cycles_arr, kernels, n_times, coi_sigma, fs,
        prefix_shape, suffix_shape, out_shape,
    )

    return ComplexTFR(
        z=z_out,
        freqs=freqs_arr,
        times=times,
        coi_mask=coi_broadcast,
        fs=float(fs),
        n_cycles=cycles_arr,
        normalization=normalization,
        device=device_used,
    )
