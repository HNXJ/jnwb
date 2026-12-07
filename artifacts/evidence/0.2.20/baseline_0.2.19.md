# jnwb 0.2.19 Baseline Performance Receipt (Wave 0)

- **Version:** `0.2.19` at `dedc1c6d5a10214e8a5d2ecdbcec1e1e8853662f`
- **Timestamp (UTC):** `2026-12-07T21:55:17Z`
- **Host / Python:** `Linux-7.0.0-44-generic-x86_64-with-glibc2.43` / `Python 3.14.4` (`24` CPUs, BLAS threads=1)

| Group | Benchmark | Cold (ms) | Warm Median (ms) | Peak Alloc (MiB) | VmHWM (MiB) |
|---|---|---:|---:|---:|---:|
| B01 | `import jnwb` (subproc) | 638.899 | 629.83 | — | 77.41043663024902 |
| B02 | `get_all_units_metadata_200u` | 291.755 | 53.561 | 2.274 | 394.988 |
| B02 | `electrode_inventory_64ch` | 214.807 | 48.650 | 0.538 | 394.988 |
| B02 | `events_5000rows_codes12` | 234.071 | 56.469 | 0.888 | 394.988 |
| B02 | `acquisition_channel_16ch_60k` | 3165.628 | 742.137 | 3.933 | 408.164 |
| B03 | `from_mne_32ch_120s_preload_false` | 3506.070 | 698.096 | 88.678 | 677.363 |
| B03 | `mne_bounded_slice_10s` | 2.271 | 1.240 | 2.877 | 677.363 |
| B04 | `complex_tfr_32x8000x40_cpu` | 201.780 | 197.632 | 97.379 | 833.531 |
| B04 | `tfr_accumulator_30trials_16x40x2000` | 1381.077 | 1388.135 | 129.400 | 833.531 |
| B05 | `compute_multitaper_psd_64x8192` | 50.034 | 48.408 | 20.490 | 833.531 |
| B05 | `cross_area_coherence_20k_200surr` | 2883.626 | 967.263 | 3.066 | 833.531 |
| B05 | `imaginary_coherency_20k` | 15.450 | 6.534 | 0.935 | 833.531 |
| B05 | `aperiodic_fit_256x513_fixed` | 63.388 | 22.104 | 0.126 | 833.531 |
| B06 | `directed_network_granger_6x10x1000` | 494.485 | 92.075 | 12.503 | 833.531 |
| B06 | `directed_network_psi_6x10x1000` | 29.637 | 14.555 | 0.862 | 833.531 |
| B06 | `granger_20x1000_200surr` | 1195.848 | 1087.565 | 5.494 | 833.531 |
| B06 | `transfer_entropy_4000_200surr` | 405.112 | 193.057 | 0.481 | 833.531 |
| B07 | `fit_exponential_onset_10fits` | 14484.880 | 4816.773 | 14.283 | 833.531 |
| B07 | `jrsa_rsa_200x40_200perm` | 1250.873 | 1045.587 | 2.512 | 833.531 |
| B07 | `jrsa_dcor_200x40_200perm` | 520.261 | 464.679 | 1.792 | 833.531 |
| B07 | `confirmatory_compare_2k_boot` | 157.235 | 47.019 | 0.052 | 833.531 |
| B07 | `cluster_permutation_20x500_500perm` | 448.256 | 147.928 | 0.820 | 833.531 |
| B08 | `vflip2_64x150` | 691.243 | 244.087 | 0.212 | 833.531 |
| B08 | `zflip_32x4000_50surr` | 941.977 | 647.140 | 12.383 | 833.531 |
| B08 | `xflip_32x4000_200surr` | 1286.621 | 1077.495 | 3.999 | 833.531 |
| B08 | `curate_and_label_32x20x1000` | 176.636 | 92.318 | 23.457 | 833.531 |
| B09 | `parallel_map_8x50ms_njobs1` | 401.045 | 401.253 | — | 833.531 |
| B09 | `parallel_map_8x50ms_njobs4` | 260.097 | 112.014 | — | 833.531 |

Full `0.2.19` suite wall clock at `dedc1c6d`: `442.44 s` (`-n 11`).
