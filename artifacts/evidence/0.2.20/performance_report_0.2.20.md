# jnwb 0.2.20 Consolidated Before/After Performance & Parity Report

- **Baseline (`0.2.19`):** `dedc1c6d` | **Candidate (`0.2.20`):** `b8c1f026`
- **Hardware:** `24` CPUs (`Linux-7.0.0-44-generic-x86_64-with-glibc2.43`), GPU `NVIDIA RTX A4000, 16376 MiB, 595.112.07`, `Python 3.14.4`, `OPENBLAS/OMP/MKL_NUM_THREADS=1`
- **Generated (UTC):** `2026-12-08T21:51:25Z` | **B01–B09 Receipt (UTC):** `2026-12-08T20:09:52Z`
- **Host Load (1m / 5m / 15m):** `87.23 / 85.92 / 73.08`
- **Contention Note:** Section 1 compares the uncontended `baseline_0.2.19.json` vs `baseline_0.2.20.json` (`2026-12-08T20:09:52Z`) receipts, whereas Section 2 ran live under recorded host CPU contention (`1m load 87.23 > 24` CPUs); for uncontended Wave 9 reference timings on this same host, see `artifacts/evidence/0.2.20/blocks.md` Wave 9 row.
- **Reproduce:** `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 python artifacts/evidence/0.2.20/generate_performance_report.py --write`

## 1. Macro Suite B01–B09 (`0.2.19` vs `0.2.20`)

| Group | Benchmark | Dimensions | Precision | 0.2.19 Cold / Warm (ms) | 0.2.20 Cold / Warm (ms) | Warm Speedup | Alloc (MiB) 19 -> 20 | Parity Contract |
|---|---|---|---|---:|---:|---:|---:|---|
| B01 | `import jnwb (subproc)` | 1 process | N/A | 638.90 / 629.83 | 8.75 / 8.46 | 74.47x | — | Exact __all__ & signatures |
| B02 | `get_all_units_metadata_200u` | 200 units | float64/int | 291.75 / 53.56 | 2215.35 / 16.01 | 3.35x | 2.274 -> 35.554 | Exact value & dtype |
| B02 | `electrode_inventory_64ch` | 64 channels | float64/str | 214.81 / 48.65 | 258.62 / 67.48 | 0.72x | 0.538 -> 0.738 | Exact value & dtype |
| B02 | `events_5000rows_codes12` | 5000 rows, 12 codes | int64/float64 | 234.07 / 56.47 | 9.61 / 2.49 | 22.70x | 0.888 -> 0.507 | Exact value & dtype |
| B02 | `acquisition_channel_16ch_60k` | 16 ch x 60,000 samples | float64 | 3165.63 / 742.14 | 106.16 / 92.11 | 8.06x | 3.933 -> 1.186 | Exact value & dtype |
| B03 | `from_mne_32ch_120s_preload_false` | 32 ch x 120 s (1 kHz) | float64 | 3506.07 / 698.10 | 3896.73 / 747.19 | 0.93x | 88.678 -> 9.23 | rtol=1e-12 vs preload=True |
| B03 | `mne_bounded_slice_10s` | 32 ch x 10 s | float64 | 2.27 / 1.24 | 2.48 / 1.33 | 0.93x | 2.877 -> 2.877 | Exact slice |
| B04 | `complex_tfr_32x8000x40_cpu` | 32 ch x 8000 x 40 freqs | complex128 | 201.78 / 197.63 | 78.72 / 62.98 | 3.14x | 97.379 -> 90.569 | rtol=1e-12 vs fftconvolve |
| B04 | `tfr_accumulator_30trials_16x40x2000` | 30 trials x 16 x 40 x 2000 | complex128/float64 | 1381.08 / 1388.13 | 636.97 / 557.27 | 2.49x | 129.4 -> 68.477 | rtol=1e-12 |
| B05 | `compute_multitaper_psd_64x8192` | 64 ch x 8192 samples | float64 | 50.03 / 48.41 | 33.54 / 11.03 | 4.39x | 20.49 -> 20.521 | rtol=1e-12 |
| B05 | `cross_area_coherence_20k_200surr` | 20,000 samples, 200 surr | float64 | 2883.63 / 967.26 | 123.58 / 89.59 | 10.80x | 3.066 -> 5.171 | rtol=1e-12, exact RNG |
| B05 | `imaginary_coherency_20k` | 20,000 samples | float64/complex128 | 15.45 / 6.53 | 2.04 / 1.03 | 6.36x | 0.935 -> 1.058 | rtol=1e-12 vs SciPy |
| B05 | `aperiodic_fit_256x513_fixed` | 256 spectra x 513 bins | float64 | 63.39 / 22.10 | 6.26 / 1.49 | 14.86x | 0.126 -> 3.067 | rtol=1e-12 |
| B06 | `directed_network_granger_6x10x1000` | 6 nodes x 10 tr x 1000 | float64 | 494.49 / 92.08 | 518.78 / 67.29 | 1.37x | 12.503 -> 16.933 | rtol=1e-12 |
| B06 | `directed_network_psi_6x10x1000` | 6 nodes x 10 tr x 1000 | float64 | 29.64 / 14.55 | 33.10 / 16.16 | 0.90x | 0.862 -> 0.862 | rtol=1e-12 |
| B06 | `granger_20x1000_200surr` | 20 trials x 1000, 200 surr | float64 | 1195.85 / 1087.57 | 109.70 / 84.79 | 12.83x | 5.494 -> 5.794 | rtol=1e-12, exact RNG |
| B06 | `transfer_entropy_4000_200surr` | 4000 samples, 200 surr | float64 | 405.11 / 193.06 | 120.42 / 37.54 | 5.14x | 0.481 -> 0.376 | Exact value & RNG |
| B07 | `fit_exponential_onset_10fits` | 10 curves x 200 pts | float64 | 14484.88 / 4816.77 | 1026.62 / 138.82 | 34.70x | 14.283 -> 14.566 | Params rtol=1e-6, RSS<=ref |
| B07 | `jrsa_rsa_200x40_200perm` | 200 x 40, 200 perm | float64 | 1250.87 / 1045.59 | 57.33 / 36.74 | 28.46x | 2.512 -> 2.729 | Exact value & RNG |
| B07 | `jrsa_dcor_200x40_200perm` | 200 x 40, 200 perm | float64 | 520.26 / 464.68 | 48.96 / 35.48 | 13.10x | 1.792 -> 1.718 | rtol=1e-12, exact RNG |
| B07 | `confirmatory_compare_2k_boot` | 2000 boot resamples | float64 | 157.24 / 47.02 | 19.41 / 9.36 | 5.02x | 0.052 -> 9.25 | rtol=1e-12, exact RNG |
| B07 | `cluster_permutation_20x500_500perm` | 20 trials x 500, 500 perm | float64 | 448.26 / 147.93 | 267.33 / 72.17 | 2.05x | 0.82 -> 0.787 | rtol=1e-12, exact RNG |
| B08 | `vflip2_64x150` | 64 ch x 150 freqs | float64 | 691.24 / 244.09 | 60.49 / 17.32 | 14.10x | 0.212 -> 0.149 | Bit-exact oracle / rtol=1e-12 |
| B08 | `zflip_32x4000_50surr` | 32 ch x 4000, 50 surr | float64 | 941.98 / 647.14 | 370.48 / 282.09 | 2.29x | 12.383 -> 7.95 | rtol=1e-12, exact RNG |
| B08 | `xflip_32x4000_200surr` | 32 ch x 4000, 200 surr | float64 | 1286.62 / 1077.49 | 448.82 / 266.49 | 4.04x | 3.999 -> 16.786 | Exact value & RNG |
| B08 | `curate_and_label_32x20x1000` | 32 ch x 20 ep x 1000 | float64 | 176.64 / 92.32 | 68.07 / 42.43 | 2.18x | 23.457 -> 28.288 | rtol=1e-12 |
| B09 | `parallel_map_8x50ms_njobs1` | 8 x 50 ms tasks (1 worker) | float64 | 401.05 / 401.25 | 401.20 / 400.92 | 1.00x | — | Exact |
| B09 | `parallel_map_8x50ms_njobs4` | 8 x 50 ms tasks (4 workers) | float64 | 260.10 / 112.01 | 260.51 / 112.45 | 1.00x | — | Exact |

## 2. Wave 9 Targeted CPU, CuPy CUDA, and JAX JIT GPU Workloads

| Workload | Dimensions | Precision | Before Warm (ms) | Cold (ms) | Warm Median (ms) | Speedup | Parity Contract / Measured |
|---|---|---|---:|---:|---:|---:|---|
| `nested_cv_linear_svm` | 50 bins x (80 x 32) | float64 | 38900.00 | 41466.86 | 40444.32 | 0.96x | Exact vs GridSearchCV (rtol=1e-12) |
| `vflip2 (random PSD)` | 64 ch x 150 freqs | float64 | 1162.00 | 1423.70 | 1546.78 | 0.75x | Bit-exact oracle / rtol=1e-12 |
| `imaginary_coherency (40k)` | 40,000 samples | float64/complex128 | — | 19.04 | 17.34 | — | rtol=1e-12 vs SciPy (2-FFT) |
| `partial_coherence (50 surr)` | 20,000 samples, 50 surr | float64/complex128 | 318.00 | 1018.35 | 802.23 | 0.40x | rtol=1e-12 vs linalg.inv |
| `phase_slope_index (50 surr)` | 16 tr x 1000, 50 surr | float64/complex128 | 289.60 | 35.22 | 40.89 | 7.08x | rtol=1e-12, exact RNG |
| `jrsa (cka, 500 perm)` | 60 x 16, 500 perm | float64 | 194.00 | 123.64 | 111.70 | 1.74x | rtol=1e-12, exact RNG |
| `jrsa (rv, 500 perm)` | 60 x 16, 500 perm | float64 | 189.00 | 158.37 | 123.53 | 1.53x | rtol=1e-12, exact RNG |
| `jrsa (hsic, 500 perm)` | 60 x 16, 500 perm | float64 | 237.00 | 119.71 | 142.63 | 1.66x | rtol=1e-12, exact RNG |
| `repair_lfp_trials` | 30 tr x 16 ch x 2000 | float64 | — | 403.63 | 309.39 | — | rtol=1e-12 |
| `_onset_counts` | 200 onsets x 100 bins | float64 | — | 7.88 | 13.64 | — | Bit-exact vs np.histogram |
| `phase_locking_index` | 600k LFP, 5k spikes | float64 | — | 16.03 | 12.56 | — | rtol=1e-12 vs np.interp |
| `_discrete_mi_from_labels` | 10,000 binary labels | int64->float64 | — | 0.10 | 0.08 | — | rtol=1e-12 vs np.add.at |
| `complex_tfr (CPU c64)` | 8 ch x 4000 x 25 freqs | complex64 (f64 FFT) | — | 86.52 | 54.86 | — | rel_err < 1e-5 vs c128 |
| `complex_tfr (CuPy CUDA)` | 8 ch x 4000 x 25 freqs | complex64 | — | 257.68 | 8.60 | — | rel_err=3.42e-07 vs CPU |
| `complex_tfr (JAX JIT GPU)` | 8 ch x 4000 x 25 freqs | complex64 (f32 highest) | — | 516.35 | 6.00 | — | rel_err=3.73e-07 vs CPU |

## 3. Full Test Suite (`-n 11`) Wall Clock

- `0.2.19` (`dedc1c6d`): `442.44 s`
- `0.2.20` Wave 3d idle (`0084957e`): `266.97 s` (`1.66x` faster)
- `0.2.20` Wave 9 idle (`8225d742`): `290.75 s` (`11,764 passed`)
- `0.2.20` Wave 9 rebased (`7bb25189`): `474.04 s` (`11,766 passed`, under host load)
