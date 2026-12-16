# Numerical changes

Release-by-release index of changes that alter numerical outputs, generated from the `[results change]` entries in `CHANGELOG.md` and `artifacts/archive/changelog_archive.md`.

| Version | Symbol or file | Numerical change | Seed kind |
|---|---|---|---|
| `0.3.2` | `compare_conditions` (`jnwb/analyzers.py`) | compute `mean_diff` in `float64` instead of `float32` (`jnwb/analyzers.py`) | `deterministic` |
| `0.3.2` | `bootstrap_ci` (`jnwb/statistics/_analysis.py`) | refuse `< 2` finite samples with `ValueError` (`jnwb/statistics/_analysis.py`) | `deterministic` |
| `0.3.2` | `notch_harmonics`, `compute_psd`, `compute_multitaper_psd` | refuse `bool`/float `axis` and `bool` `q` (`jnwb/filtering.py`, `jnwb/spectral/_psd.py`) | `deterministic` |
| `0.3.1` | `info["bads"]` (`jnwb/mne/_analysis.py`) | Exclude `info["bads"]` by default in MNE `rereference` & QC (`jnwb/mne/_analysis.py`) | `deterministic` |
| `0.3.1` | `<50%` (`jnwb/artifact_repair.py`) | Apply zero-MAD fallback to `<50%` minority channels (`jnwb/artifact_repair.py`) | `deterministic` |
| `0.3.1` | `max_trial_fraction` (`jnwb/artifact_repair.py`) | Use unflagged donors & median/`max_trial_fraction` (`jnwb/artifact_repair.py`) | `deterministic` |
| `0.3.1` | `curate_and_label` (`jnwb/laminar_curation.py`) | Fix `curate_and_label` edge zone & skip `vflip2` on gaps (`jnwb/laminar_curation.py`) | `deterministic` |
| `0.3.1` | `vflip` (`jnwb/laminar/_vflip.py`) | Exclude masked bad edges from `vflip` peak selection (`jnwb/laminar/_vflip.py`) | `deterministic` |
| `0.2.21` | `repair_lfp_trials` (`jnwb/artifact_repair.py`) | `repair_lfp_trials` per-channel MAD & checks (`jnwb/artifact_repair.py`) | `deterministic` |
| `0.2.21` | `SpikeTrainsCSR` (`jnwb/connectivity/_trials.py`) | `SpikeTrainsCSR` refuses non-finite/corrupt inputs (`jnwb/connectivity/_trials.py`) | `deterministic` |
| `0.2.20` | `evoked_csd_sink` (`jnwb/laminar_curation.py`) | `evoked_csd_sink` defaults to C1+C2+C3 with legacy flags | `deterministic` |
| `0.2.20` | `wpli` (`jnwb/spectral/_coupling.py`) | detrend segments before `wpli` cross-spectra on CPU/GPU | `deterministic` |
| `0.2.20` | `_granger` (`jnwb/jrsa/_metrics.py`) | select `_granger` VAR order via common-sample AIC; NaN TE | `deterministic` |
| `0.2.20` | `_MAD_FLOOR` (`jnwb/artifact_repair.py`) | replace fixed `_MAD_FLOOR` with scale-relative floor | `deterministic` |
| `0.2.20` | `paired=True` (`jnwb/statistics/_cluster.py`) | `paired=True` + `groups` uses `scheme="block"` | `deterministic` |
| `0.2.19` | `jnwb/connectivity/_network.py` | PSI FDR uses N(N-1)/2 pairs, not N(N-1) | `deterministic` |
| `0.2.18` | `response_zscore` (`jnwb/spiking.py`) | `response_zscore` uses baseline SD ddof=1 (`jnwb/spiking.py`) | `deterministic` |
| `0.2.18` | `detect_trial_cycles` (`jnwb/statistics/_trials.py`) | `detect_trial_cycles` uses positive gaps only (`jnwb/statistics/_trials.py`) | `deterministic` |
| `0.2.16` | `UnitAnalyzer.psth` (`jnwb/analyzers.py`) | `UnitAnalyzer.psth` counts `[pre, post)`, as `bin_spikes` | `deterministic` |
| `0.2.16` | `lag_corrected_pvalue` (`jnwb/statistics/_regression.py`) | `lag_corrected_pvalue` is NaN at n_permutations=0 | `deterministic` |
| `0.2.16` | `quality_metrics` (`jnwb/analyzers.py`) | `quality_metrics` counts a spike an ulp past whole-second span | `deterministic` |
| `0.2.16` | `fires_in_window` (`jnwb/statistics/_firing.py`) | `fires_in_window` and `rate_in_window` keep start edge | `deterministic` |
| `0.2.16` | `UnitAnalyzer.psth` (`jnwb/analyzers.py`) | `UnitAnalyzer.psth` bin-edge spike counts in starting bin | `deterministic` |
| `0.2.16` | `quality_metrics` (`jnwb/analyzers.py`) | `quality_metrics` keeps last window just under whole seconds | `deterministic` |
| `0.2.14` | `jrsa` (`jnwb/jrsa/_inference.py`) | `jrsa` FDR excludes NaN p-values from m and other q | `deterministic` |
| `0.2.14` | `jnwb/statistics/_analysis.py` | bootstrap interval bounds move up to 3e-16 relative | `deterministic` |
| `0.2.14` | `correlate` (`jnwb/statistics/_analysis.py`) | `correlate` drops Inf pairs as NaN instead of NaN r | `deterministic` |
| `0.2.14` | `jnwb/connectivity/_common.py` | surrogates at 7+ trials draw uniform derangements | `Generator` |
| `0.2.13` | `jnwb/continuous.py` | window edges are containment bounds, not rounded to even | `deterministic` |
| `0.2.13` | `fuse_laminar_anchors` | jnwb/laminar_curation.py: `fuse_laminar_anchors` grades A as B with both landmarks | `deterministic` |
| `0.2.12` | `xflip` | jnwb/laminar/_xflip.py: `xflip` defaults to a homogeneous null; p-values move at a fixed int seed | `unspecified` |
| `0.2.12` | `curate_and_label` | jnwb/laminar_curation.py: `curate_and_label`'s xFLIP p-values follow that null at a fixed int seed | `unspecified` |
