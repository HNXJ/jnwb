# jnwb 0.2.19 Baseline Performance Receipt

- **Version:** `0.2.19` at `f199664aad88c03d3280b59c9de4dc23e5e66237`
- **Timestamp (UTC):** `2026-12-08T06:43:54Z`
- **Host / Python:** `Linux-7.0.0-44-generic-x86_64-with-glibc2.43` / `Python 3.14.4` (`24` CPUs, BLAS threads=1)

| Group | Benchmark | Cold (ms) | Warm Median (ms) | Peak Alloc (MiB) | VmHWM (MiB) |
|---|---|---:|---:|---:|---:|
| B01 | `import jnwb` (subproc) | 7.638 | 7.753 | — | 77.41043663024902 |
| B02 | `get_all_units_metadata_200u` | 1956.199 | 14.043 | 35.541 | 395.816 |
| B02 | `electrode_inventory_64ch` | 219.909 | 48.960 | 0.738 | 396.664 |
| B02 | `events_5000rows_codes12` | 7.963 | 2.080 | 0.507 | 396.867 |
| B02 | `acquisition_channel_16ch_60k` | 82.892 | 69.664 | 1.186 | 401.789 |
| B03 | `from_mne_32ch_120s_preload_false` | 3452.859 | 632.980 | 9.196 | 567.402 |
| B03 | `mne_bounded_slice_10s` | 2.160 | 1.184 | 2.877 | 567.402 |
| B04 | `complex_tfr_32x8000x40_cpu` | 69.169 | 65.811 | 90.565 | 665.805 |
| B04 | `tfr_accumulator_30trials_16x40x2000` | 576.688 | 511.606 | 68.477 | 665.805 |
| B05 | `compute_multitaper_psd_64x8192` | 31.143 | 10.625 | 20.521 | 665.805 |
| B05 | `cross_area_coherence_20k_200surr` | 120.020 | 83.400 | 5.171 | 665.805 |
| B05 | `imaginary_coherency_20k` | 15.170 | 6.018 | 0.952 | 665.805 |
| B05 | `aperiodic_fit_256x513_fixed` | 5.634 | 1.458 | 3.067 | 665.805 |
| B06 | `directed_network_granger_6x10x1000` | 420.187 | 46.864 | 16.923 | 665.805 |
| B06 | `directed_network_psi_6x10x1000` | 30.628 | 15.018 | 0.862 | 665.805 |
| B06 | `granger_20x1000_200surr` | 98.981 | 76.541 | 5.794 | 665.805 |
| B06 | `transfer_entropy_4000_200surr` | 98.732 | 32.406 | 0.376 | 665.805 |
| B07 | `fit_exponential_onset_10fits` | 899.978 | 123.297 | 14.565 | 665.805 |
| B07 | `jrsa_rsa_200x40_200perm` | 50.233 | 32.596 | 2.722 | 665.805 |
| B07 | `jrsa_dcor_200x40_200perm` | 47.082 | 32.998 | 1.718 | 665.805 |
| B07 | `confirmatory_compare_2k_boot` | 16.579 | 7.776 | 9.249 | 665.805 |
| B07 | `cluster_permutation_20x500_500perm` | 238.942 | 64.960 | 0.787 | 665.805 |
| B08 | `vflip2_64x150` | 97.524 | 32.469 | 0.213 | 665.805 |
| B08 | `zflip_32x4000_50surr` | 314.015 | 243.089 | 7.943 | 665.805 |
| B08 | `xflip_32x4000_200surr` | 408.579 | 257.477 | 16.785 | 665.805 |
| B08 | `curate_and_label_32x20x1000` | 70.170 | 40.449 | 28.288 | 665.805 |
| B09 | `parallel_map_8x50ms_njobs1` | 401.241 | 401.275 | — | 665.805 |
| B09 | `parallel_map_8x50ms_njobs4` | 251.151 | 112.960 | — | 665.805 |

Full `0.2.19` suite wall clock at `dedc1c6d`: `442.44 s` (`-n 11`).
Measured `0.2.20` suite wall clock at `0084957e`: `266.97 s` (`-n 11`).
