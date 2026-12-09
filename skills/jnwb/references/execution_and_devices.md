### Device Execution Matrix

Operations accepting `device` take `'cuda'` or `'metal'` (if unavailable, they warn with `RuntimeWarning` and run on CPU).

| Operations | With `device='cuda'` |
|---|---|
| `complex_tfr`, `cross_area_coherence`, `PopulationAnalyzer.population_trajectory`, `spectral_tilt`, `harmonic_analysis`, `imaginary_coherency`, `wpli`, `granger`, `UnitAnalyzer.autocorrelogram`, `compute_population_trajectory` | Run on GPU when present (CuPy CUDA, PyTorch for trajectory, or JAX CUDA JIT fallback for `complex_tfr` at `complex64` or `jax_enable_x64` when CuPy is absent) and record `device` (`complex_tfr`), `params['device_used']` (`granger`), or `device_used` (others). `granger` falls back to CPU if any fit fails; `granger` with `ridge > 0` warns, runs on CPU, and records `params["device_used"] == "cpu"`. |
| `band_power`, `relative_power`, `rdm`, `vflip`, `vflip_from_lfp` (whose warning names `vflip`) | Warn and run on CPU even with a GPU present. |
| `jrsa` | Runs in NumPy on CPU regardless of `backend`/`device`; accelerator requests warn and record `execution['device'] == 'cpu'`. |

`'metal'` is implemented only in `complex_tfr(dtype=np.complex64)` via `@jax.jit` with `jax.default_matmul_precision("highest")` (untested on Metal hardware). `n_jobs` is accepted by the operations whose signature lists it (The default is 1 everywhere; deterministic `SeedSequence` per work item); raise `n_jobs > 1` only when serial runtime exceeds ~5 s.
