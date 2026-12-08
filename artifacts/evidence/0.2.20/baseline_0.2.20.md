# jnwb 0.2.19 Baseline Performance Receipt

- **Version:** `0.2.19` at `4e76c60f0e875a5153e6dfbf1f655eec8620e75d`
- **Timestamp (UTC):** `2026-12-08T06:22:15Z`
- **Host / Python:** `Linux-7.0.0-44-generic-x86_64-with-glibc2.43` / `Python 3.14.4` (`24` CPUs, BLAS threads=1)

| Group | Benchmark | Cold (ms) | Warm Median (ms) | Peak Alloc (MiB) | VmHWM (MiB) |
|---|---|---:|---:|---:|---:|
| B01 | `import jnwb` (subproc) | 14.826 | 14.322 | — | 77.41043663024902 |
| B02 | `get_all_units_metadata_200u` | 3758.622 | 27.826 | 35.538 | 395.770 |
| B02 | `electrode_inventory_64ch` | 452.626 | 101.599 | 0.737 | 396.633 |
| B02 | `events_5000rows_codes12` | 15.691 | 4.576 | 0.507 | 396.832 |
| B02 | `acquisition_channel_16ch_60k` | 159.713 | 138.943 | 1.186 | 401.746 |
| B03 | `from_mne_32ch_120s_preload_false` | 6867.009 | 1217.961 | 9.196 | 567.367 |
| B03 | `mne_bounded_slice_10s` | 3.679 | 2.261 | 2.877 | 567.367 |
| B04 | `complex_tfr_32x8000x40_cpu` | 122.921 | 91.188 | 90.565 | 664.629 |
| B04 | `tfr_accumulator_30trials_16x40x2000` | 878.259 | 783.130 | 68.477 | 664.629 |
| B05 | `compute_multitaper_psd_64x8192` | 47.204 | 19.218 | 20.521 | 664.629 |
| B05 | `cross_area_coherence_20k_200surr` | 209.964 | 147.226 | 5.169 | 664.629 |
| B05 | `imaginary_coherency_20k` | 31.368 | 11.793 | 0.951 | 664.629 |
| B05 | `aperiodic_fit_256x513_fixed` | 10.580 | 2.764 | 3.067 | 664.629 |
| B06 | `directed_network_granger_6x10x1000` | 766.976 | 75.644 | 16.925 | 664.629 |
| B06 | `directed_network_psi_6x10x1000` | 54.972 | 27.957 | 0.862 | 664.629 |
| B06 | `granger_20x1000_200surr` | 185.080 | 138.636 | 5.794 | 664.629 |
| B06 | `transfer_entropy_4000_200surr` | 187.619 | 63.108 | 0.376 | 664.629 |
| B07 | `fit_exponential_onset_10fits` | 1712.785 | 236.561 | 14.563 | 664.629 |
| B07 | `jrsa_rsa_200x40_200perm` | 87.192 | 54.182 | 2.722 | 664.629 |
| B07 | `jrsa_dcor_200x40_200perm` | 80.108 | 55.493 | 1.717 | 664.629 |
| B07 | `confirmatory_compare_2k_boot` | 29.980 | 14.015 | 9.250 | 664.629 |
| B07 | `cluster_permutation_20x500_500perm` | 433.568 | 132.153 | 0.787 | 664.629 |
| B08 | `vflip2_64x150` | 181.203 | 63.466 | 0.213 | 664.629 |
| B08 | `zflip_32x4000_50surr` | 593.403 | 451.188 | 7.946 | 664.629 |
| B08 | `xflip_32x4000_200surr` | 716.064 | 426.193 | 16.786 | 664.629 |
| B08 | `curate_and_label_32x20x1000` | 126.135 | 70.739 | 28.288 | 664.629 |
| B09 | `parallel_map_8x50ms_njobs1` | 400.649 | 400.656 | — | 664.629 |
| B09 | `parallel_map_8x50ms_njobs4` | 367.124 | 112.472 | — | 664.629 |

Full `0.2.19` suite wall clock at `dedc1c6d`: `442.44 s` (`-n 11`).
Measured `0.2.20` suite wall clock at `4e76c60f`: `408.71 s` (`-n 11`).
