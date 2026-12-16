# JNWB 0.3.2 Benchmarks (Measured Before / After)

All measurements run in `/mnt/e/repos/_jnwb_w1` with `/home/hamm/.venvs/jnwb/bin/python`.

| Packet | Workload | Before | After | Delta |
|---|---|---|---|---|
| `32-03` | `compress_fp32` wide cast (`5000 x 500`) + regular `timestamps` collapse (`n=4096`) | 2,500,000 elems/slice; full `timestamps[:]` read; `*.bloated.tmp.nwb` leaked on error | <=1,000,000 elems/slice; chunked `1<<20` reads; `0` leaked tmp files | -60% max cast slice; 0 full `timestamps[:]` reads |
| `32-06` | `transform_nwb` / `normalize_series_unit` `src_path` opens; `_series_samples(t_bounds)` (`n=2001`) | 5 / 3 `src_path` opens; 2001 samples read; full `wmi[()]` read | 1 `src_path` open; <300 samples sliced; per-index `wmi[i]` read | -67% to -80% file opens; bounded slice reads |
| `32-07` | `cache_key` 24 MiB array (`3000 x 1000` float64); `parallel_map` `find_spec` | 72+ MiB (`tobytes().hex()`); 4 `find_spec` calls / 4 chunks | <4 MiB (`tracemalloc` asserted); <=1 cached `find_spec` call | >-94% temp RAM; 1x `find_spec` |
| `32-08` | `TFRAccumulator` chunked `baseline` + `write()` (`_n_uniform`); `measure_peak_memory.py` | 4 full-tensor slice lists; `self.n` materialized in `write()` | 0 slice lists (1 reusable `ratio_buf`); `acc._n` stays `None`; `measure_peak_memory.py` PASS (`293.7 MiB <= 505.875 MiB`) | O(1 slice) temp buffers; `0` `_n` materialization |
| `32-02` | `notch_harmonics` (`16 x 10000`, `4` harmonics) & `compute_psd` (`500 x 4`) | `arr.copy()` + `k_max` `isfinite`/filter passes; unconditional `np.where` copy | Single `isfinite` + single-SOS `sosfilt` (`zero_phase=False`, 0.0 diff); `0` `np.where` calls when non-constant | 0 extra copies; exact numerical parity |
| `32-09` | `repair_band_artifacts` (`16x8x20x100`), `assess_channel_quality`, `bad_channels_from_correlation` (`64x2000`) | 15.14ms, `C901=21`, per-band `power[idx]` copies; 678.5ms QC | 14.09ms, `C901<=20`, once-per-block slices; 675.0ms QC; exact parity (`331861.645125`, `-0.207335`) | `C901 <= 20`; exact numerical parity |
| `32-10` | `cross_area_coherence`, `partial_coherence`, `coherence_bias_floor` (`n=8000`, `50` surr) | `C901=23`; per-band list comp over `null_spectra` | `C901<=20`; vectorized `null_mat[:, mask]`; exact parity (`0.32046795`, `0.30860737`, `0.01242671`) | `C901 <= 20`; -44 lines; exact parity |
| `32-11` | `cross_modal_comparison` (`n=2000`, 101 lags, 200 perms); `permutation_test`; `_bootstrap_mean_diff_ci` | 374.41ms (`C901=23`); 39.37ms; 36.99ms | 20.14ms (`C901<=20`); 32.39ms; 14.35ms; exact parity (`lag=130.0`, `p=0.437811`) | 18.6x / 1.2x / 2.6x faster; `C901 <= 20` |
| `32-12` | `granger_nonparametric` (`16x1000`); `_relative_power` (`16x150`); `directed_network`; `xflip` | 1088.04ms; 0.67ms; `C901>20` (4 fns); `B007=2` | 805.90ms; 0.14ms; `C901<=20` (all `jnwb/`); `B007=0`; exact parity | 1.35x / 4.8x faster; `C901<=20`; `B007=0` |
