# Execution, Acceleration, Benchmarks & Caching

## 1. Device routing and numerical precision

Operations accepting `device=` default to `'cpu'` (except `jrsa`, which defaults to `'auto'`) and accept `'cuda'` or `'metal'`. Device resolution runs once per public entry point. When a requested GPU backend is unavailable, fails at runtime, or has no GPU implementation for that operation or argument combination (`granger` with `ridge > 0`, `band_power`, `relative_power`, `rdm`, `vflip`, `vflip_from_lfp`, `jrsa`), `jnwb` computes on the CPU and emits a `RuntimeWarning` naming the function. Results record the device that produced them (`.device` on `ComplexTFR`, `device_used` on dictionary/dataclass outputs).

- **CUDA (`'cuda'`):** Uses CuPy (`gpu` extra) for `complex_tfr`, `cross_area_coherence`, `spectral_tilt`, `harmonic_analysis`, `imaginary_coherency`, `wpli`, `granger`, `UnitAnalyzer.autocorrelogram`, and `PopulationAnalyzer.population_trajectory`, and PyTorch (`torch` extra) for `compute_population_trajectory`. When CuPy is absent and JAX CUDA is installed, `complex_tfr` falls back to `@jax.jit` for `complex64` (or `complex128` when `jax_enable_x64` is enabled).
- **Metal (`'metal'`):** Implemented only in `complex_tfr(..., dtype=np.complex64)` via `@jax.jit` (untested on Apple Metal hardware); 64-bit requests warn and run on CPU so precision is never silently downgraded.
- **Precision contract:** CPU paths default to `float64`/`complex128` (`rtol=1e-12` against reference implementations). JAX GPU convolutions enforce `jax.default_matmul_precision("highest")` to avoid TF32 drift, achieving `rel_err < 1e-5` against CPU `complex128` in `complex_tfr`.
- **Parallel workers (`n_jobs`):** Independent tasks use `joblib` with per-item seeds spawned from `rng` before dispatch (`SeedSequence`), so `n_jobs` changes runtime and never numerical results. Raise `n_jobs > 1` only when serial work exceeds a few seconds.

## 2. Reproducible performance benchmarks

Measured on 24 CPUs (`Linux x86_64`, `Python 3.14.4`, `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1`) and `NVIDIA RTX A4000` (16 GiB):

| Workload | Dimensions | Precision | Cold / Warm (ms) | Parity contract |
|---|---|---|---:|---|
| `import jnwb` (subproc) | 1 process | N/A | 8.24 / 8.27 | Exact `__all__` & signatures |
| `events` | 5,000 rows, 12 codes | int64/float64 | 9.03 / 2.36 | Exact value & dtype |
| `acquisition_channel` | 16 ch x 60,000 samples | float64 | 96.65 / 82.44 | Exact value & dtype |
| `complex_tfr` (CPU) | 32 ch x 8,000 x 40 freqs | complex128 | 190.45 / 174.88 | `rtol=1e-12` vs `fftconvolve` |
| `complex_tfr` (CuPy CUDA) | 8 ch x 4,000 x 25 freqs | complex64 | 160.97 / 3.12 | `rel_err=3.42e-07` vs CPU |
| `complex_tfr` (JAX JIT GPU) | 8 ch x 4,000 x 25 freqs | complex64 | 97.14 / 4.91 | `rel_err=3.73e-07` vs CPU |
| `TFRAccumulator` | 30 trials x 16 x 40 x 2,000 | complex128/float64 | 610.85 / 547.79 | `rtol=1e-12`, 68.5 MiB peak |
| `compute_multitaper_psd` | 64 ch x 8,192 samples | float64 | 49.87 / 30.67 | `rtol=1e-12` |
| `phase_slope_index` | 16 trials x 1,000, 50 surr | float64/complex128 | 10.62 / 10.02 | `rtol=1e-12`, exact RNG |
| `nested_cv_linear_svm` | 50 bins x (80 x 32) | float64 | 5323.51 / 5268.20 | `rtol=1e-12` vs `GridSearchCV` |
| `vflip2` | 64 ch x 150 freqs | float64 | 59.30 / 15.53 | Bit-exact oracle / `rtol=1e-12` |

Cold GPU calls pay first-call CUDA kernel or XLA JIT compilation overhead; GPU acceleration is beneficial when repeated warm calls or large batches amortize transfer and compile cost.

### Compact multi-unit & I/O fast paths

- `jnwb.SpikeTrainsCSR` stores sorted per-unit spike times in read-only contiguous CSR arrays (`from_trains`, `from_nwb`) for vectorized `window_counts` and `bin_counts` (`uint16`/`int32` overflow-checked, 2.08x faster and 4.0x smaller than per-unit `bin_spikes` loops on 50 units × 40 trials × 50 bins). `bin_spikes(..., output="count", dtype=...)` also accepts compact integer dtypes with overflow checks.
- `jnwb.open_hdf5_array(path, dataset_path, *, mmap=True)` maps contiguous uncompressed HDF5 datasets via read-only `np.memmap` (1.57x faster on `16 x 49k` slice reads) with automatic `h5py` fallback.
- `jnwb.TFRAccumulator.write(..., m2_dtype="auto")` auto-selects `float64` when Volt-scale `M2` would underflow `float32`, and `TFRAccumulator.from_h5` restores saved accumulators.

## 3. Run records and the result cache

`jnwb.ExecutionRecord(device, n_jobs)` names what ran where: the device string the backend resolved and the worker count the parallel loop ran with. Both fields are required; `n_jobs < 1` raises `ValueError` and a non-string device raises `TypeError`.

### Keys

`jnwb.cache_key(name, inputs, params)` builds one hex key for one operation from its name, inputs, and parameters, mixed with the `jnwb` version. Arrays enter the hash as dtype, shape, and raw bytes, and mappings enter as canonical JSON with sorted keys. Types enter the key (tuple vs list, int vs str key, NumPy scalar vs Python number), and a version change invalidates every key.

### The store

`jnwb.cache_store(cache_dir, key, value)` saves one array, scalar, dict, list, or tuple under `key` in `cache_dir` as an `.npz` archive (`allow_pickle=False`) via atomic temp-file flush, sync, and rename. Values that would not round-trip identically (NumPy scalars, non-str dict keys, ints beyond int64, NUL-containing bytes/trailing-NUL strs, or path-escaping keys) raise `TypeError` or `ValueError` before writing.

### Loading and clearing

`jnwb.cache_load(cache_dir, key)` returns the stored value when the key and running `jnwb` version match, `None` on a miss or version mismatch, and raises on corrupt entries. `jnwb.cache_clear(cache_dir)` removes entries written by `cache_store` directly under `cache_dir` and returns the removal count.
