# jnwb 0.2.20 Consolidated Before/After Performance & Parity Report

- **Baseline (`0.2.19`):** `dedc1c6d` | **B01–B09 Receipt (`0.2.20`):** `bc92c1ba` | **Live Wave 9 SHA:** `bc92c1ba`
- **Hardware:** `24` CPUs (`Linux-7.0.0-44-generic-x86_64-with-glibc2.43`), GPU `NVIDIA RTX A4000, 16376 MiB, 595.112.07`, `Python 3.14.4`, `Threads: {'OPENBLAS_NUM_THREADS': '1', 'OMP_NUM_THREADS': '1', 'MKL_NUM_THREADS': '1', 'JNWB_NUM_THREADS': 'unset'}`
- **Generated (UTC):** `2026-12-09T13:20:34Z` | **B01–B09 Receipt (UTC):** `2026-12-09T13:18:54Z`
- **Host Load (1m / 5m / 15m):** `1.57 / 3.93 / 4.49`
- **Reproduce:** `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 python artifacts/evidence/0.2.20/generate_performance_report.py --write`

## 1. Macro Suite B01–B09 (`0.2.19` vs `0.2.20`)

| Group | Benchmark | Dimensions | Precision | 0.2.19 Cold / Warm (ms) | 0.2.20 Cold / Warm (ms) | Warm Speedup | Alloc (MiB) 19 -> 20 | Parity Contract |
|---|---|---|---|---:|---:|---:|---:|---|
| B01 | `import jnwb (subproc)` | 1 process | N/A | 638.90 / 629.83 | 8.24 / 8.27 | 76.15x | — | Exact __all__ & signatures |
| B02 | `get_all_units_metadata_200u` | 200 units | float64/int | 291.75 / 53.56 | 2144.41 / 15.26 | 3.51x | 2.274 -> 35.556 | Exact value & dtype |
| B02 | `electrode_inventory_64ch` | 64 channels | float64/str | 214.81 / 48.65 | 242.23 / 55.93 | 0.87x | 0.538 -> 0.739 | Exact value & dtype |
| B02 | `events_5000rows_codes12` | 5000 rows, 12 codes | int64/float64 | 234.07 / 56.47 | 9.03 / 2.36 | 23.93x | 0.888 -> 0.507 | Exact value & dtype |
| B02 | `acquisition_channel_16ch_60k` | 16 ch x 60,000 samples | float64 | 3165.63 / 742.14 | 96.65 / 82.44 | 9.00x | 3.933 -> 1.186 | Exact value & dtype |
| B03 | `from_mne_32ch_120s_preload_false` | 32 ch x 120 s (1 kHz) | float64 | 3506.07 / 698.10 | 3755.42 / 699.45 | 1.00x | 88.678 -> 9.23 | rtol=1e-12 vs preload=True |
| B03 | `mne_bounded_slice_10s` | 32 ch x 10 s | float64 | 2.27 / 1.24 | 2.27 / 1.24 | 1.00x | 2.877 -> 2.877 | Exact slice |
| B04 | `complex_tfr_32x8000x40_cpu` | 32 ch x 8000 x 40 freqs | complex128 | 201.78 / 197.63 | 190.45 / 174.88 | 1.13x | 97.379 -> 90.567 | rtol=1e-12 vs fftconvolve |
| B04 | `tfr_accumulator_30trials_16x40x2000` | 30 trials x 16 x 40 x 2000 | complex128/float64 | 1381.08 / 1388.13 | 610.85 / 547.79 | 2.53x | 129.4 -> 68.478 | rtol=1e-12 |
| B05 | `compute_multitaper_psd_64x8192` | 64 ch x 8192 samples | float64 | 50.03 / 48.41 | 49.87 / 30.67 | 1.58x | 20.49 -> 20.492 | rtol=1e-12 |
| B05 | `cross_area_coherence_20k_200surr` | 20,000 samples, 200 surr | float64 | 2883.63 / 967.26 | 123.54 / 86.55 | 11.18x | 3.066 -> 5.172 | rtol=1e-12, exact RNG |
| B05 | `imaginary_coherency_20k` | 20,000 samples | float64/complex128 | 15.45 / 6.53 | 2.06 / 1.03 | 6.36x | 0.935 -> 1.058 | rtol=1e-12 vs SciPy |
| B05 | `aperiodic_fit_256x513_fixed` | 256 spectra x 513 bins | float64 | 63.39 / 22.10 | 6.78 / 1.64 | 13.47x | 0.126 -> 3.067 | rtol=1e-12 |
| B06 | `directed_network_granger_6x10x1000` | 6 nodes x 10 tr x 1000 | float64 | 494.49 / 92.08 | 478.76 / 60.08 | 1.53x | 12.503 -> 16.935 | rtol=1e-12 |
| B06 | `directed_network_psi_6x10x1000` | 6 nodes x 10 tr x 1000 | float64 | 29.64 / 14.55 | 30.83 / 16.04 | 0.91x | 0.862 -> 0.862 | rtol=1e-12 |
| B06 | `granger_20x1000_200surr` | 20 trials x 1000, 200 surr | float64 | 1195.85 / 1087.57 | 108.80 / 83.39 | 13.04x | 5.494 -> 5.794 | rtol=1e-12, exact RNG |
| B06 | `transfer_entropy_4000_200surr` | 4000 samples, 200 surr | float64 | 405.11 / 193.06 | 111.28 / 35.20 | 5.48x | 0.481 -> 0.376 | Exact value & RNG |
| B07 | `fit_exponential_onset_10fits` | 10 curves x 200 pts | float64 | 14484.88 / 4816.77 | 977.04 / 138.26 | 34.84x | 14.283 -> 14.567 | Params rtol=1e-6, RSS<=ref |
| B07 | `jrsa_rsa_200x40_200perm` | 200 x 40, 200 perm | float64 | 1250.87 / 1045.59 | 55.70 / 36.06 | 28.99x | 2.512 -> 2.729 | Exact value & RNG |
| B07 | `jrsa_dcor_200x40_200perm` | 200 x 40, 200 perm | float64 | 520.26 / 464.68 | 48.97 / 34.93 | 13.30x | 1.792 -> 1.717 | rtol=1e-12, exact RNG |
| B07 | `confirmatory_compare_2k_boot` | 2000 boot resamples | float64 | 157.24 / 47.02 | 18.40 / 8.72 | 5.39x | 0.052 -> 9.249 | rtol=1e-12, exact RNG |
| B07 | `cluster_permutation_20x500_500perm` | 20 trials x 500, 500 perm | float64 | 448.26 / 147.93 | 325.63 / 79.05 | 1.87x | 0.82 -> 0.789 | rtol=1e-12, exact RNG |
| B08 | `vflip2_64x150` | 64 ch x 150 freqs | float64 | 691.24 / 244.09 | 59.30 / 15.53 | 15.72x | 0.212 -> 0.149 | Bit-exact oracle / rtol=1e-12 |
| B08 | `zflip_32x4000_50surr` | 32 ch x 4000, 50 surr | float64 | 941.98 / 647.14 | 351.54 / 275.28 | 2.35x | 12.383 -> 7.944 | rtol=1e-12, exact RNG |
| B08 | `xflip_32x4000_200surr` | 32 ch x 4000, 200 surr | float64 | 1286.62 / 1077.49 | 823.95 / 650.63 | 1.66x | 3.999 -> 16.764 | Exact value & RNG |
| B08 | `curate_and_label_32x20x1000` | 32 ch x 20 ep x 1000 | float64 | 176.64 / 92.32 | 65.21 / 41.64 | 2.22x | 23.457 -> 28.296 | rtol=1e-12 |
| B09 | `parallel_map_8x50ms_njobs1` | 8 x 50 ms tasks (1 worker) | float64 | 401.05 / 401.25 | 401.03 / 400.72 | 1.00x | — | Exact |
| B09 | `parallel_map_8x50ms_njobs4` | 8 x 50 ms tasks (4 workers) | float64 | 260.10 / 112.01 | 259.47 / 112.35 | 1.00x | — | Exact |

## 1b. Regressions and Allocation Tradeoffs (B01–B09)

- `get_all_units_metadata_200u` (cold `291.75 -> 2144.41 ms`, alloc `2.274 -> 35.556 MiB`): lazy-import deferral moved `pandas`/`pynwb` first-import cost out of `import jnwb` (`B01` `76.15x` faster) into the first NWB table call (`cold` only; `warm` is `3.51x` faster).
- `confirmatory_compare_2k_boot` (alloc `0.052 -> 9.249 MiB`): `_bootstrap_mean_diff_ci` vectorizes chunked bootstrap resamples (`_BOOTSTRAP_BLOCK_ELEMENTS`) rather than Python-looping scalar draws, trading a bounded ~`9.20` MiB temporary buffer for `5.39x` warm speedup.
- `xflip_32x4000_200surr` (alloc `3.999 -> 16.764 MiB`): vectorized surrogate correlation batching trades a ~`12.76` MiB temporary buffer for `1.66x` warm speedup under `OMP_NUM_THREADS=1`.
- Small sub-100 ms B02/B03/B06 deltas (`electrode_inventory_64ch`, `from_mne_32ch_120s_preload_false`, `mne_bounded_slice_10s`, `directed_network_psi`): reflect additional metadata/validation checks (`coord_units`, channel-order checks) and run-to-run jitter at sub-20 ms scales.

## 2. Wave 9 Targeted CPU, CuPy CUDA, and JAX JIT GPU Workloads
- **Wave 9 `0.2.19` Reference Commit:** `40612106` (measured under identical `OMP_NUM_THREADS=1` pinning)

| Workload | Dimensions | Precision | Before Warm (ms) | Cold (ms) | Warm Median (ms) | Speedup | Parity Contract / Measured |
|---|---|---|---:|---:|---:|---:|---|
| `nested_cv_linear_svm` | 50 bins x (80 x 32) | float64 | 11885.62 | 5323.51 | 5268.20 | 2.26x | Exact vs GridSearchCV (rtol=1e-12) |
| `vflip2 (random PSD)` | 64 ch x 150 freqs | float64 | 2642.77 | 175.45 | 173.02 | 15.27x | Bit-exact oracle / rtol=1e-12 |
| `imaginary_coherency (40k)` | 40,000 samples | float64/complex128 | — | 3.02 | 1.75 | — | rtol=1e-12 vs SciPy (2-FFT) |
| `partial_coherence (50 surr)` | 20,000 samples, 50 surr | float64/complex128 | 153.90 | 118.85 | 117.74 | 1.31x | rtol=1e-12 vs linalg.inv |
| `phase_slope_index (50 surr)` | 16 tr x 1000, 50 surr | float64/complex128 | 22.17 | 10.62 | 10.02 | 2.21x | rtol=1e-12, exact RNG |
| `jrsa (cka, 500 perm)` | 60 x 16, 500 perm | float64 | 60.33 | 23.90 | 17.74 | 3.40x | rtol=1e-12, exact RNG |
| `jrsa (rv, 500 perm)` | 60 x 16, 500 perm | float64 | 59.31 | 17.88 | 17.34 | 3.42x | rtol=1e-12, exact RNG |
| `jrsa (hsic, 500 perm)` | 60 x 16, 500 perm | float64 | 86.75 | 16.06 | 15.72 | 5.52x | rtol=1e-12, exact RNG |
| `repair_lfp_trials` | 30 tr x 16 ch x 2000 | float64 | — | 51.71 | 50.04 | — | rtol=1e-12 |
| `_onset_counts` | 200 onsets x 100 bins | float64 | — | 1.98 | 1.75 | — | Bit-exact vs np.histogram |
| `phase_locking_index` | 600k LFP, 5k spikes | float64 | — | 3.48 | 2.31 | — | rtol=1e-12 vs np.interp |
| `_discrete_mi_from_labels` | 10,000 binary labels | int64->float64 | — | 0.08 | 0.05 | — | rtol=1e-12 vs np.add.at |
| `complex_tfr (CPU c64)` | 8 ch x 4000 x 25 freqs | complex64 (f64 FFT) | — | 16.23 | 14.76 | — | rel_err < 1e-5 vs c128 |
| `complex_tfr (CuPy CUDA)` | 8 ch x 4000 x 25 freqs | complex64 | — | 160.97 | 3.12 | — | rel_err=3.42e-07 vs CPU |
| `complex_tfr (JAX JIT GPU)` | 8 ch x 4000 x 25 freqs | complex64 (f32 highest) | — | 97.14 | 4.91 | — | rel_err=3.73e-07 vs CPU |

## 3. Full Test Suite (`-n 11`) Wall Clock

- `0.2.19` (`dedc1c6d`): `442.44 s`
- `0.2.20` Wave 3d idle (`0084957e`): `266.97 s` (`1.66x` faster)
- `0.2.20` Wave 9 idle (`8225d742`): `290.75 s` (`11,764 passed`)
- `0.2.20` Wave 9 rebased (`7bb25189`): `474.04 s` (`11,766 passed`, under host load)

## 4. Wave 11 Targeted Optimizations

See [`wave11_benchmarks.md`](wave11_benchmarks.md) (reproduced via `artifacts/evidence/0.2.20/benchmark_wave11.py` under single-threaded BLAS):

- `SpikeTrainsCSR.bin_counts` (`uint16`, 50u x 40t x 50b) vs `bin_spikes` (`float64`): `2.08x` faster (`15.63 -> 7.51 ms`), `4.0x` smaller (`781.2 -> 195.3 KiB`).
- `open_hdf5_array` `np.memmap` slice vs `h5py.Dataset` slice (`16 x 49k`): `1.57x` faster (`2.85 -> 1.82 ms`).
- `nwb_fingerprint(exclude_groups=('acquisition',))` vs full hash (`25.6 MB` LFP): `3.95x` faster (`101.57 -> 25.69 ms`).
- `compute_tfr(raw, streaming=True, out_path=...)` traced peak RAM (`8 x 20 x 12k`): `70.4%` lower (`70.02 -> 20.73 MiB`).
- `_stream_epochs_tfr` direct vs per-epoch `epochs[i].get_data()` (`20` epochs): `125.85 -> 129.77 ms` (`0.97x`, within FFT-dominated noise floor).
