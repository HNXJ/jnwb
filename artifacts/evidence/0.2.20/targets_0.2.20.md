# Wave 3 Frozen Numeric Targets (0.2.20)

Derived from the `0.2.19` Linux baseline receipt (`artifacts/evidence/0.2.20/baseline_0.2.19.json`, `dev@dedc1c6d`, Python 3.14.4, BLAS threads=1) and `artifacts/benchmarks/performance/import_breakdown.json`.

| ID | Benchmark | `0.2.19` Baseline | `0.2.20` Target | Parity Tolerance |
|---|---|---|---|---|
| `B01` | `import jnwb` (subproc / `benchmark_import`) | `629.83 ms` subproc (`984.63 ms` warm, `4553.74 ms` cold, `1202` mods) | Warm **< 100 ms** (`>=6x`) | Exact `__all__` & signatures |
| `B02` | `acquisition_channel_16ch_60k` | `742.14 ms` warm | **< 350 ms** (`>=2x`) | Exact value & dtype |
| `B02` | `get_all_units_metadata_200u` | `53.56 ms` / `2.27 MiB` | **< 25 ms** & `>=40%` alloc cut | Exact value & dtype |
| `B02` | `events_5000rows_codes12` | `56.47 ms` warm | **< 25 ms** (`>=2x`) | Exact value & dtype |
| `B03` | `from_mne_32ch_120s_preload_false` | `698.10 ms` / `88.68 MiB` | **< 45 MiB** (`>=40%` alloc cut) | `rtol=1e-12` vs `preload=True` |
| `B04` | `complex_tfr_32x8000x40_cpu` | `197.63 ms` warm | **<= 150 ms** (CUDA H2D `<= 2`, D2H `== 1`) | `rtol=1e-12` CPU, `1e-11` CUDA f64, `1e-5` f32 |
| `B04` | `tfr_accumulator_30trials_16x40x2000` | `1388.14 ms` / `129.40 MiB` | **< 700 ms** (`>=2x`) & **< 78 MiB** | `rtol=1e-12` |
| `B05` | `compute_multitaper_psd_64x8192` | `48.41 ms` warm | **< 34 ms** (`>=30%`) | `rtol=1e-12` |
| `B05` | `cross_area_coherence_20k_200surr` | `967.26 ms` warm | **< 450 ms** (`>=2x`) | `rtol=1e-12`, exact RNG stream |
| `B05` | `aperiodic_fit_256x513_fixed` | `22.10 ms` warm | **< 5 ms** (`>=4x`) | `rtol=1e-12` |
| `B06` | `granger_20x1000_200surr` | `1087.57 ms` warm | **< 500 ms** (`>=2x`) | `rtol=1e-12`, exact RNG stream |
| `B06` | `transfer_entropy_4000_200surr` | `193.06 ms` warm | **< 95 ms** (`>=2x`) | Exact value & RNG stream |
| `B06` | `directed_network_granger_6x10x1000` | `92.08 ms` warm | **< 50 ms** | `rtol=1e-12` |
| `B07` | `fit_exponential_onset_10fits` | `4816.77 ms` warm | **< 1500 ms** (`>=3x`) | Params `rtol=1e-6`, RSS `<= ref + 1e-12` |
| `B07` | `jrsa_rsa_200x40_200perm` | `1045.59 ms` warm | **< 300 ms** (`>=3x`) | Exact value & RNG stream |
| `B07` | `jrsa_dcor_200x40_200perm` | `464.68 ms` warm | **< 200 ms** (`>=2x`) | `rtol=1e-12`, exact RNG stream |
| `B07` | `confirmatory_compare_2k_boot` | `47.02 ms` warm | **< 20 ms** (`>=2x`) | `rtol=1e-12`, exact RNG stream |
| `B07` | `cluster_permutation_20x500_500perm` | `147.93 ms` warm | **< 75 ms** (`>=2x`) | `rtol=1e-12`, exact RNG stream |
| `B08` | `vflip2_64x150` | `244.09 ms` warm | **< 120 ms** (`>=2x`) | `rtol=1e-12` |
| `B08` | `zflip_32x4000_50surr` | `647.14 ms` warm | **< 320 ms** (`>=2x`) | `rtol=1e-12`, exact RNG stream |
| `B08` | `xflip_32x4000_200surr` | `1077.50 ms` warm | **< 540 ms** (`>=2x`) | Exact value & RNG stream |
| `B08` | `curate_and_label_32x20x1000` | `92.32 ms` warm | **< 65 ms** | `rtol=1e-12` |
| `B09` | `jnwb_suite.sh` (`-n 11`) | `442.44 s` at `dedc1c6d` | **< 300 s** on idle host | `0 failed`, all 22 gates PASS |
