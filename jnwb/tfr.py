"""Time-Frequency Representation (TFR) module for jnwb.

Provides the canonical, minimal complex Morlet wavelet transform primitive
(`complex_tfr`), exact discrete wavelet normalization, Cone of Influence (COI)
boundary masking, and direct compatibility with `TFRAccumulator`.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import functools
import multiprocessing
import os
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


def _zero_center_kernels(
    kernels: list[np.ndarray], n_fft: int, c_dtype: np.dtype
) -> np.ndarray:
    """Zero-center each odd-length kernel at index 0 in a ``(n_kernels, n_fft)`` array."""
    w_centered = np.zeros((len(kernels), n_fft), dtype=c_dtype)
    for fi, w in enumerate(kernels):
        w_flat = np.asarray(w, dtype=c_dtype).ravel()
        k_half = (w_flat.size - 1) // 2
        w_centered[fi, :k_half + 1] = w_flat[k_half:]
        if k_half > 0:
            w_centered[fi, n_fft - k_half:] = w_flat[:k_half]
    return w_centered


def _convolve_gpu(arr, kernels, time_dim, out_shape, dtype):
    """Run every kernel's convolution on the GPU; return a NumPy array shaped like the CPU path."""
    import cupy as cp

    time_dim = time_dim % arr.ndim
    c_dtype = np.complex64 if np.dtype(dtype) == np.complex64 else np.complex128
    r_dtype = np.float32 if c_dtype == np.complex64 else np.float64
    arr_moved = arr if time_dim == arr.ndim - 1 else np.moveaxis(arr, time_dim, -1)
    arr_moved = np.asarray(arr_moved, dtype=r_dtype)
    n_times = arr_moved.shape[-1]
    n_rows = max(1, int(np.prod(arr_moved.shape[:-1])))
    max_k = max(w.size for w in kernels)
    n_fft = sp_fft.next_fast_len(n_times + max_k - 1)
    w_centered = _zero_center_kernels(kernels, n_fft, c_dtype)

    x_gpu = cp.asarray(arr_moved)
    w_gpu = cp.asarray(w_centered)
    x_fft = cp.fft.fft(x_gpu, n=n_fft, axis=-1)
    w_fft = cp.fft.fft(w_gpu, axis=-1)
    freq_tile = max(
        1,
        min(len(kernels), (256 * 1024 * 1024) // max(1, n_rows * n_fft * np.dtype(c_dtype).itemsize)),
    )
    z_moved = cp.empty((*arr_moved.shape[:-1], len(kernels), n_times), dtype=dtype)
    for b0 in range(0, len(kernels), freq_tile):
        b1 = min(b0 + freq_tile, len(kernels))
        full = cp.fft.ifft(x_fft[..., None, :] * w_fft[b0:b1], axis=-1)
        z_moved[..., b0:b1, :] = full[..., :n_times].astype(dtype, copy=False)
    if time_dim == arr.ndim - 1:
        return cp.asnumpy(z_moved)
    z_gpu = cp.moveaxis(z_moved, (-2, -1), (time_dim, time_dim + 1))
    return cp.asnumpy(z_gpu)


@functools.lru_cache(maxsize=32)
def _get_jax_convolve_fn(n_times: int, n_fft: int, freq_tile: int):
    """Return a JIT-compiled JAX batched FFT convolution function for static shapes."""
    import jax
    import jax.numpy as jnp

    @jax.jit
    def _jit_convolve(x_dev, w_dev):
        with jax.default_matmul_precision("highest"):
            x_fft = jnp.fft.fft(x_dev, n=n_fft, axis=-1)
            w_fft = jnp.fft.fft(w_dev, axis=-1)
            n_freqs = w_dev.shape[0]
            if freq_tile >= n_freqs:
                return jnp.fft.ifft(x_fft[..., None, :] * w_fft, axis=-1)[..., :n_times]
            chunks = [
                jnp.fft.ifft(
                    x_fft[..., None, :] * w_fft[b0:min(b0 + freq_tile, n_freqs)],
                    axis=-1,
                )[..., :n_times]
                for b0 in range(0, n_freqs, freq_tile)
            ]
            return jnp.concatenate(chunks, axis=-2)

    return _jit_convolve


def _convolve_jax(arr, kernels, time_dim, out_shape, dtype, jax_device):
    """Run every kernel's convolution through JAX on ``jax_device`` using batched JIT FFTs."""
    import jax

    time_dim = time_dim % arr.ndim
    use_f64 = np.dtype(dtype) == np.complex128 and bool(jax.config.jax_enable_x64)
    r_dtype = np.float64 if use_f64 else np.float32
    c_dtype = np.complex128 if use_f64 else np.complex64
    moved = arr if time_dim == arr.ndim - 1 else np.moveaxis(arr, time_dim, -1)
    moved = np.asarray(moved, dtype=r_dtype)
    n_times = moved.shape[-1]
    n_rows = max(1, int(np.prod(moved.shape[:-1])))
    max_k = max(w.size for w in kernels)
    n_fft = sp_fft.next_fast_len(n_times + max_k - 1)
    w_centered = _zero_center_kernels(kernels, n_fft, c_dtype)
    freq_tile = max(
        1,
        min(len(kernels), (256 * 1024 * 1024) // max(1, n_rows * n_fft * np.dtype(c_dtype).itemsize)),
    )

    x_dev = jax.device_put(moved, jax_device)
    w_dev = jax.device_put(w_centered, jax_device)
    z_dev = _get_jax_convolve_fn(n_times, n_fft, freq_tile)(x_dev, w_dev)
    z_moved = np.asarray(z_dev).astype(dtype, copy=False)
    if time_dim == arr.ndim - 1:
        return z_moved
    return np.ascontiguousarray(np.moveaxis(z_moved, (-2, -1), (time_dim, time_dim + 1)))


def _convolve_cpu_bucket(
    arr_2d: np.ndarray,
    kernels: list[np.ndarray],
    idx_list: list[int],
    n_fft: int,
    z_2d: np.ndarray,
    n_threads: int,
) -> None:
    """Convolve one frequency bucket over all channels into ``z_2d``."""
    n_rows, n_times = arr_2d.shape
    arr_fft = sp_fft.fft(
        arr_2d, n=n_fft, axis=-1, workers=n_threads if n_rows >= 8 else 1
    )
    w_centered = _zero_center_kernels([kernels[fi] for fi in idx_list], n_fft, np.complex128)
    w_fft_real = np.ascontiguousarray(sp_fft.fft(w_centered, axis=-1).real)

    freq_tile = min(len(idx_list), 4)
    is_contig = idx_list == list(range(idx_list[0], idx_list[-1] + 1))

    def _run_rows(r0: int, r1: int) -> None:
        prod = np.empty((freq_tile, n_fft), dtype=np.complex128)
        for b0 in range(0, len(idx_list), freq_tile):
            b1 = min(b0 + freq_tile, len(idx_list))
            nb = b1 - b0
            w_tile = w_fft_real[b0:b1]
            target_sel: slice | list[int] = (
                slice(idx_list[b0], idx_list[b1 - 1] + 1) if is_contig else idx_list[b0:b1]
            )
            for r in range(r0, r1):
                np.multiply(arr_fft[r], w_tile, out=prod[:nb])
                full = sp_fft.ifft(prod[:nb], axis=-1, overwrite_x=True)
                z_2d[r, target_sel, :] = full[:, :n_times]

    if n_threads > 1 and n_rows >= 8:
        slab = max(1, (n_rows + n_threads - 1) // n_threads)
        slabs = [(r0, min(r0 + slab, n_rows)) for r0 in range(0, n_rows, slab)]
        with ThreadPoolExecutor(max_workers=len(slabs)) as pool:
            list(pool.map(lambda ab: _run_rows(ab[0], ab[1]), slabs))
    else:
        _run_rows(0, n_rows)


def _convolve_cpu(
    arr: np.ndarray,
    kernels: list[np.ndarray],
    time_dim: int,
    n_times: int,
    dtype: np.dtype,
) -> np.ndarray:
    """Run CPU Morlet convolution with bucketed zero-centered FFTs and minimal scratch."""
    time_dim = time_dim % arr.ndim
    arr_moved = arr if time_dim == arr.ndim - 1 else np.moveaxis(arr, time_dim, -1)
    arr_2d = np.ascontiguousarray(arr_moved, dtype=np.float64).reshape(-1, n_times)
    n_rows = arr_2d.shape[0]
    n_freqs = len(kernels)
    z_2d = np.empty((n_rows, n_freqs, n_times), dtype=dtype)

    from jnwb._parallel import cpu_thread_cap

    n_threads = (
        cpu_thread_cap(4)
        if (n_rows >= 8 and n_rows * n_freqs >= 128)
        else 1
    )

    req_lens = [sp_fft.next_fast_len(n_times + w.size - 1) for w in kernels]
    min_len, max_len = min(req_lens), max(req_lens)
    if n_freqs <= 3 or max_len <= int(1.1 * min_len):
        buckets = [list(range(n_freqs))]
    else:
        order = sorted(range(n_freqs), key=req_lens.__getitem__)
        mid = n_freqs // 2
        buckets = [sorted(b) for b in (order[:mid], order[mid:]) if b]

    for idx_list in buckets:
        n_fft = max(req_lens[i] for i in idx_list)
        _convolve_cpu_bucket(arr_2d, kernels, idx_list, n_fft, z_2d, n_threads)

    z_moved = z_2d.reshape((*arr_moved.shape[:-1], n_freqs, n_times))
    if time_dim == arr.ndim - 1:
        return z_moved
    return np.ascontiguousarray(np.moveaxis(z_moved, (-2, -1), (time_dim, time_dim + 1)))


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
        device: 'cpu' (default), 'cuda' or 'metal'. 'cuda' convolves with CuPy (or falls
            back to ``@jax.jit`` on CUDA when CuPy is absent and ``dtype=np.complex64`` or
            ``jax_enable_x64`` is enabled) and returns NumPy arrays. 'metal' convolves through
            JAX on Apple's GPU, and only for ``dtype=np.complex64``, since Metal has no 64-bit
            floating point; it is implemented and has not been run on Metal hardware. Without a
            usable device, with 'metal' and a 64-bit dtype, or if the device run fails, the
            whole transform runs on CPU with a RuntimeWarning; `result.device` records which ran.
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

    req_norm = str(device).strip().lower() if device is not None else CPU
    use_jax_cuda = False
    if req_norm in (CUDA, "gpu") and not _backend.cupy_available() and _backend.jax_cuda_available():
        import jax

        if np.dtype(dtype) == np.complex64 or bool(jax.config.jax_enable_x64):
            use_jax_cuda = True

    if use_jax_cuda:
        device_used = CUDA
    else:
        device_used = resolve_device(
            device, context="complex_tfr", prefer="cupy",
            supports=(CPU, CUDA, METAL), working_dtype=dtype,
        )
    z_out = None
    if device_used in (CUDA, METAL):
        try:
            if device_used == CUDA:
                if use_jax_cuda:
                    z_out = _convolve_jax(arr, kernels, time_dim, out_shape, dtype, _backend.jax_cuda_device())
                else:
                    z_out = _convolve_gpu(arr, kernels, time_dim, out_shape, dtype)
            else:
                z_out = _convolve_jax(arr, kernels, time_dim, out_shape, dtype, _backend.jax_metal_device())
        except Exception as exc:
            warn_device_fallback("complex_tfr", exc)
            device_used = CPU
    if z_out is None:
        z_out = _convolve_cpu(arr, kernels, time_dim, n_times, dtype)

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
