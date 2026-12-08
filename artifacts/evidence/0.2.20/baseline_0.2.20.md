# jnwb 0.2.19 Baseline Performance Receipt

- **Version:** `0.2.19` at `b8c1f02696ebc2cbc7367961921b32136acb8a5e`
- **Timestamp (UTC):** `2026-12-08T20:09:52Z`
- **Host / Python:** `Linux-7.0.0-44-generic-x86_64-with-glibc2.43` / `Python 3.14.4` (`24` CPUs, BLAS threads=1)

| Group | Benchmark | Cold (ms) | Warm Median (ms) | Peak Alloc (MiB) | VmHWM (MiB) |
|---|---|---:|---:|---:|---:|
| B01 | `import jnwb` (subproc) | 8.749 | 8.458 | — | 77.41043663024902 |
| B02 | `get_all_units_metadata_200u` | 2215.346 | 16.006 | 35.554 | 396.684 |
| B02 | `electrode_inventory_64ch` | 258.617 | 67.479 | 0.738 | 397.535 |
| B02 | `events_5000rows_codes12` | 9.609 | 2.488 | 0.507 | 397.750 |
| B02 | `acquisition_channel_16ch_60k` | 106.164 | 92.110 | 1.186 | 402.668 |
| B03 | `from_mne_32ch_120s_preload_false` | 3896.728 | 747.190 | 9.230 | 567.203 |
| B03 | `mne_bounded_slice_10s` | 2.481 | 1.331 | 2.877 | 567.203 |
| B04 | `complex_tfr_32x8000x40_cpu` | 78.722 | 62.985 | 90.569 | 728.113 |
| B04 | `tfr_accumulator_30trials_16x40x2000` | 636.972 | 557.271 | 68.477 | 728.113 |
| B05 | `compute_multitaper_psd_64x8192` | 33.542 | 11.030 | 20.521 | 728.113 |
| B05 | `cross_area_coherence_20k_200surr` | 123.580 | 89.588 | 5.171 | 728.113 |
| B05 | `imaginary_coherency_20k` | 2.035 | 1.027 | 1.058 | 728.113 |
| B05 | `aperiodic_fit_256x513_fixed` | 6.262 | 1.487 | 3.067 | 728.113 |
| B06 | `directed_network_granger_6x10x1000` | 518.780 | 67.287 | 16.933 | 728.113 |
| B06 | `directed_network_psi_6x10x1000` | 33.099 | 16.160 | 0.862 | 728.113 |
| B06 | `granger_20x1000_200surr` | 109.700 | 84.788 | 5.794 | 728.113 |
| B06 | `transfer_entropy_4000_200surr` | 120.415 | 37.542 | 0.376 | 728.113 |
| B07 | `fit_exponential_onset_10fits` | 1026.622 | 138.816 | 14.566 | 728.113 |
| B07 | `jrsa_rsa_200x40_200perm` | 57.330 | 36.737 | 2.729 | 728.113 |
| B07 | `jrsa_dcor_200x40_200perm` | 48.960 | 35.482 | 1.718 | 728.113 |
| B07 | `confirmatory_compare_2k_boot` | 19.406 | 9.362 | 9.250 | 728.113 |
| B07 | `cluster_permutation_20x500_500perm` | 267.333 | 72.166 | 0.787 | 728.113 |
| B08 | `vflip2_64x150` | 60.492 | 17.315 | 0.149 | 728.113 |
| B08 | `zflip_32x4000_50surr` | 370.482 | 282.088 | 7.950 | 728.113 |
| B08 | `xflip_32x4000_200surr` | 448.825 | 266.494 | 16.786 | 728.113 |
| B08 | `curate_and_label_32x20x1000` | 68.070 | 42.432 | 28.288 | 728.113 |
| B09 | `parallel_map_8x50ms_njobs1` | 401.198 | 400.916 | — | 728.113 |
| B09 | `parallel_map_8x50ms_njobs4` | 260.507 | 112.450 | — | 728.113 |

Full `0.2.19` suite wall clock at `dedc1c6d`: `442.44 s` (`-n 11`).
