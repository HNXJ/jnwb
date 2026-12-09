# jnwb 0.2.20 Baseline Performance Receipt

- **Version:** `0.2.20` at `bc92c1ba806b7c2fb411b93bec2488fb953bd707`
- **Timestamp (UTC):** `2026-12-09T13:18:54Z`
- **Host / Python:** `Linux-7.0.0-44-generic-x86_64-with-glibc2.43` / `Python 3.14.4` (`24` CPUs, BLAS threads=1)

| Group | Benchmark | Cold (ms) | Warm Median (ms) | Peak Alloc (MiB) | VmHWM (MiB) |
|---|---|---:|---:|---:|---:|
| B01 | `import jnwb` (subproc) | 8.24 | 8.271 | — | 0.5973443984985352 |
| B02 | `get_all_units_metadata_200u` | 2144.412 | 15.257 | 35.556 | 397.148 |
| B02 | `electrode_inventory_64ch` | 242.228 | 55.926 | 0.739 | 397.902 |
| B02 | `events_5000rows_codes12` | 9.030 | 2.360 | 0.507 | 398.117 |
| B02 | `acquisition_channel_16ch_60k` | 96.648 | 82.439 | 1.186 | 403.035 |
| B03 | `from_mne_32ch_120s_preload_false` | 3755.423 | 699.449 | 9.230 | 568.148 |
| B03 | `mne_bounded_slice_10s` | 2.265 | 1.244 | 2.877 | 568.148 |
| B04 | `complex_tfr_32x8000x40_cpu` | 190.453 | 174.881 | 90.567 | 723.645 |
| B04 | `tfr_accumulator_30trials_16x40x2000` | 610.852 | 547.789 | 68.478 | 723.645 |
| B05 | `compute_multitaper_psd_64x8192` | 49.868 | 30.668 | 20.492 | 723.645 |
| B05 | `cross_area_coherence_20k_200surr` | 123.544 | 86.545 | 5.172 | 723.645 |
| B05 | `imaginary_coherency_20k` | 2.063 | 1.028 | 1.058 | 723.645 |
| B05 | `aperiodic_fit_256x513_fixed` | 6.784 | 1.641 | 3.067 | 723.645 |
| B06 | `directed_network_granger_6x10x1000` | 478.765 | 60.075 | 16.935 | 723.645 |
| B06 | `directed_network_psi_6x10x1000` | 30.834 | 16.039 | 0.862 | 723.645 |
| B06 | `granger_20x1000_200surr` | 108.803 | 83.394 | 5.794 | 723.645 |
| B06 | `transfer_entropy_4000_200surr` | 111.283 | 35.205 | 0.376 | 723.645 |
| B07 | `fit_exponential_onset_10fits` | 977.038 | 138.265 | 14.567 | 723.645 |
| B07 | `jrsa_rsa_200x40_200perm` | 55.700 | 36.062 | 2.729 | 723.645 |
| B07 | `jrsa_dcor_200x40_200perm` | 48.973 | 34.930 | 1.717 | 723.645 |
| B07 | `confirmatory_compare_2k_boot` | 18.398 | 8.721 | 9.249 | 723.645 |
| B07 | `cluster_permutation_20x500_500perm` | 325.627 | 79.050 | 0.789 | 723.645 |
| B08 | `vflip2_64x150` | 59.296 | 15.529 | 0.149 | 723.645 |
| B08 | `zflip_32x4000_50surr` | 351.543 | 275.278 | 7.944 | 723.645 |
| B08 | `xflip_32x4000_200surr` | 823.948 | 650.632 | 16.764 | 723.645 |
| B08 | `curate_and_label_32x20x1000` | 65.206 | 41.640 | 28.296 | 723.645 |
| B09 | `parallel_map_8x50ms_njobs1` | 401.032 | 400.720 | — | 723.645 |
| B09 | `parallel_map_8x50ms_njobs4` | 259.471 | 112.353 | — | 723.645 |

Full `0.2.19` suite wall clock at `dedc1c6d`: `442.44 s` (`-n 11`).
