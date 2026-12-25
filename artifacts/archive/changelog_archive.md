# Changelog archive: releases 0.3.1, 0.3.0, 0.2.21, 0.2.20, 0.2.19, 0.2.18, 0.2.17, 0.2.16, 0.2.15, 0.2.14, 0.2.13, 0.2.12, 0.2.11, 0.2.10, 0.2.9, 0.2.8, 0.2.7, 0.2.6.1, 0.2.6, 0.2.5, 0.2.4, 0.1.8 and 0.1.7 to 0.1.0

## [0.3.1] - 2026-12-15

### Added

- Support `method="vflip_gi"` in `jnwb.mne.laminar` (`jnwb/mne/_analysis.py`).
- Accept `VFlipGIResult` directly in `_resolve_window_rows` (`jnwb/laminar/_vflip2.py`).
- Guard `vflip_gi` against out-of-band zeros and narrow frequency axes (`jnwb/laminar/_vflip_gi.py`).
- Add `assess_channel_quality` and `ChannelQualityReport` for six-criterion LFP QC (`jnwb/channel_qc.py`).
- Add `common_average_reference` and `common_median_reference` with `bad_channel_mask` (`jnwb/spectral/_reference.py`).
- Add `aperiodic_excess_psd`, `vflip_aperiodic_gi`, `vflip_aperiodic_gi_from_lfp` (`jnwb/laminar/_vflip_aperiodic.py`).
- Add `groups`, `donor_mask`, and `action='mask'` to LFP and band artifact repair (`jnwb/artifact_repair.py`).
- Add `donor_mask` to `detect_band_outliers` (`jnwb/artifact_repair.py`).
- Add composition-contract fields to `Question` and `Provenance` (`jnwb/ontology.py`, `jnwb/_declarations.py`).
- Add `notch_harmonics` harmonic line-noise filter (`jnwb/filtering.py`).
- Add `detect_continuous_artifacts` transient detector (`jnwb/artifact_detection.py`).
- Add `diagnose_vflip_gi` and `VFlipGIDiagnosis` (`jnwb/laminar/_vflip_gi.py`).
- Add `mode`/`demean` to `bad_trials_single_channel` (`jnwb/artifact_detection.py`).
- Add `transform`/`axis`/`method` repair options (`jnwb/artifact_repair.py`).
- Add `scope='continuous'` to `detect_artifacts` (`jnwb/mne/_analysis.py`).
- `jnwb/laminar/_vflip_aperiodic.py`: opt-in `null_method="phase_randomization"` (`"permutation"` default).
- `jnwb/filtering.py`: `notch_harmonics` rejects float `axis` with `ValueError`.

### Changed

- [results change: deterministic] Exclude `info["bads"]` by default in MNE `rereference` & QC (`jnwb/mne/_analysis.py`).
- [results change: deterministic] Apply zero-MAD fallback to `<50%` minority channels (`jnwb/artifact_repair.py`).
- [results change: deterministic] Use unflagged donors & median/`max_trial_fraction` (`jnwb/artifact_repair.py`).
- [results change: deterministic] Fix `curate_and_label` edge zone & skip `vflip2` on gaps (`jnwb/laminar_curation.py`).
- [results change: deterministic] Exclude masked bad edges from `vflip` peak selection (`jnwb/laminar/_vflip.py`).
- Add `bad_channel_mask` to referencing, CSD, and `vflip_gi` (`jnwb/laminar/_vflip_gi.py`).
- Add `interpolated_mask` to `evoked_csd_sink` (`jnwb/laminar_curation.py`).
- Add `method='cmr'` and `'vflip_aperiodic_gi'` to MNE `rereference` and `laminar` (`jnwb/mne/_analysis.py`).

### Fixed

- Exclude `±inf` in `_robust_z_std_fallback` and cascade high-`fs` decimation (`jnwb/laminar_curation.py`).
- Validate `ndim` and `corr_arr` in correlation bad-channel helpers (`jnwb/artifact_detection.py`).
- Refuse non-finite inputs in `voltage_curvature_1d` (`jnwb/spectral/_reference.py`).

## [0.3.0] - 2026-12-11

### Added

- Add spatial/spatiotemporal receptive field mapping (`jnwb/rf.py`) and visualization (`jnwb/vis/rf.py`).
- Add gain-invariant `vflip_gi`, `vflip_gi_from_lfp`, and `gain_invariant_psd` (`jnwb/laminar/_vflip_gi.py`).
- Add `plot_rf_map` (`jnwb/vis/rf.py`) and module `__dir__` discovery helper (`jnwb/__init__.py`) (errata).

### Changed

- Add `axis_order`; square `rel_power` with `None` raises `ValueError` (`jnwb/vis/laminar.py`) (errata).

### Fixed

- Fix fresh-import submodule bindings (`jnwb/_lazy_exports.py`) (errata).

## [0.2.21] - 2026-12-10

### Changed

- [results change: deterministic] `repair_lfp_trials` per-channel MAD & checks (`jnwb/artifact_repair.py`).
- [results change: deterministic] `SpikeTrainsCSR` refuses non-finite/corrupt inputs (`jnwb/connectivity/_trials.py`).
- Validate `fit_exponential_onset` `baseline_window_ms` (`tests/test_onset_fitting.py`).
- Expand independently verified primitives from 26 to 55 functions (`tests/test_frozen_validated.py`).
- Classify all 249 exports (`docs/api.md`) and clean canonical deprecation warnings (`scripts/smoke_installed.py`).
- Sync stale docs and complexity inventory (`docs/common_mistakes.md`, `docs/recipes.md`, `docs/quickstart.md`).

### Fixed

- Stack 22 wide documentation figures to 4.2-inch mobile width with 0 unresolved xfails (`tests/test_figure_form.py`).
- Fix QC-verdict negation and clause-span checks (`tests/test_skill_decline_behaviour.py`).
- Replace open mutation gap with non-vacuous `band_power` positive control (`tests/test_mutation_harness_validity.py`).
- Fix `wpli` CUDA detrend (`tests/test_spectral_nonfabrication.py`) and `to_mne_tfr` `nave` (`tests/test_mne_io.py`).
- Fix `jnwb.mne.filter`/`compute_tfr` (`tests/test_mne_analysis.py`) and `open_hdf5_array` (`tests/test_paths.py`).
- Fix `evoked_csd_sink` onset (`tests/test_laminar_curation.py`) and `from_h5` `n` (`tests/test_tfr_accumulator.py`).

## [0.2.20] - 2026-12-09

### Added

- `jnwb/__init__.py`: defer submodule imports via lazy `__getattr__` while preserving all public exports.
- `jnwb/nwb/`, `jnwb/signal/`, `jnwb/spikes/`, `jnwb/decoding.py`: add backward-compatible logical namespace facades.
- `artifacts/benchmarks/performance/peak_memory.json`: lazy import moves RSS to `complex_tfr_16x4000_40freqs`.
- `artifacts/benchmarks/performance/peak_memory.json`: lazy import moves RSS to `compute_multitaper_psd_64x8192`.
- `artifacts/benchmarks/performance/peak_memory.json`: lazy import moves RSS to `bandpass_filter_64x60000`.
- `artifacts/benchmarks/performance/peak_memory.json`: lazy import moves RSS to `wpli_600000`.
- `artifacts/benchmarks/performance/peak_memory.json`: lazy import: `cluster_permutation_test_20x500_200perm`.
- `artifacts/benchmarks/performance/peak_memory.json`: lazy import moves RSS to `jrsa_200x40_200perm`.
- `jnwb/mne/__init__.py`: add 19-function MNE-Python interoperability API, bidirectional NWB-MNE I/O, and `[mne]` extra.
- `jnwb/_bins.py`, `jnwb/nwb_io.py`: add `SpikeTrainsCSR` CSR spike container and `open_hdf5_array` memmap fast path.
- `jnwb/tfr_accumulator.py`, `jnwb/mne/_analysis.py`: add `TFRAccumulator.from_h5`, `m2_dtype`, and HDF5 sink.
- `skills/jnwb-mne/SKILL.md`, `docs/mne.md`: add MNE interoperability guide, tutorial, and skill routing.
- `jnwb/jaxfne.py`: harden multi-trial, unit-aware AdEx2Comp/q, and trials metadata persistence in the NWB bridge.

### Changed

- `jnwb/tfr.py`, `jnwb/spectral/`, `jnwb/connectivity/`: vectorize CPU, CuPy CUDA, and JAX JIT TFR and coupling paths.
- `jnwb/decoding.py`, `jnwb/laminar/`, `jnwb/jrsa/`, `jnwb/nwb_inspect.py`: optimize CV, vFLIP2, JRSA nulls, and I/O.
- [results change: deterministic] `jnwb/laminar_curation.py`: `evoked_csd_sink` defaults to C1+C2+C3 with legacy flags.

### Fixed

- [results change: deterministic] `jnwb/spectral/_coupling.py`: detrend segments before `wpli` cross-spectra on CPU/GPU.
- [results change: deterministic] `jnwb/jrsa/_metrics.py`: select `_granger` VAR order via common-sample AIC; NaN TE.
- [results change: deterministic] `jnwb/artifact_repair.py`: replace fixed `_MAD_FLOOR` with scale-relative floor.
- `jnwb/connectivity/_network.py`, `jnwb/statistics/_cluster.py`: fix Granger, paired cluster variance, and TFR ITC.
- [results change: deterministic] `jnwb/statistics/_cluster.py`: `paired=True` + `groups` uses `scheme="block"`.
- `jnwb/laminar_curation.py`, `jnwb/permutation.py`: add CSD provenance/shrinkage/FWER and physical-time `min_gap_s`.
- `jnwb/paths.py`, `jnwb/mne/_convert.py`, `jnwb/artifact_repair.py`: add `exclude_groups`, thread-safe Raw, MAD guard.

## [0.2.19] - 2026-12-06

### Breaking

- `jnwb/compression.py`: `compress_fp32` requires `paths=`, deprecates `drop_convolved`, and logs instead of printing.

### Added

- `jnwb/connectivity/_trials.py`, `jnwb/viz.py`: add `label="right"` to `bin_spikes` and `raster_psth`.
- `jnwb/filtering.py`: add `causal_band_envelope` for causal bandpass-rectified-smoothed amplitude and group delay.
- `jnwb/permutation.py`: add `circular_shift_trials`, `trial_block_permutation`, and `matched_empty_time_null`.
- `jnwb/nwb_write.py`: add `normalize_series_unit` to scale declared voltage series units and `offset`.
- `jnwb/paths.py`: add `nwb_fingerprint`; `sha256_groups` streams chunks, hashes attrs, and dereferences refs.
- `jnwb/nwb_inspect.py`: `inspect` adds `unit`, `conversion`, `offset`; `acquisition_channel` warns on `RELATIVE_PROXY`.
- `jnwb/nwb_integrity.py`: add `unit_waveforms` returning `(n_channels, n_samples)` blocks per unit.

### Changed

- `jnwb/continuous.py`: `epoch_continuous` returns one dtype per call; complex padding keeps its imaginary part.
- `jnwb/jrsa/`, `jnwb/viz.py`, `jnwb/vis/spiking.py`: deprecate `align`, `x_span`, `win_ms`; tighten `phase_slope`.
- `jnwb/metadata.py`: `units_table` accepts paths, adds `electrode_row`, and forwards `channel_col` and depth args.

### Deprecated

- `jnwb/_units.py`: suffix public time/freq/pitch params (`_hz`, `_um`, `bin_ms`, `fs`, `rows`); deprecate old names.
- `jnwb/analyzers.py`: deprecate `TFRAnalyzer.BANDS` (removal in 0.3.0); use `jnwb.CANONICAL_BANDS` or `band_defs=`.

### Fixed

- `jnwb/addressing.py`: a location with one area field (`', V1'`) maps to that area, and one to none to None.
- `jnwb/nwb_events.py`: `edges_near_events` reads a `processing/<module>/<series>` path.
- `jnwb/continuous.py`: `gaze_departure_onsets` refuses non-increasing `trial_starts`; a string rate raises ValueError.
- `jnwb/paths.py`: `resolve_nwb_path` refuses a bare string of `suffixes` (TypeError) and an empty one (ValueError).
- [results change] `jnwb/connectivity/_network.py`: PSI FDR uses N(N-1)/2 pairs, not N(N-1) (deterministic).
- `jnwb/nwb_write.py`: `transform_nwb` compacts its copy, so dropped datasets no longer keep their bytes in dst.

## [0.2.18] - 2026-12-03

### Breaking

- Removed `TFRAnalyzer.LEGACY_VIZ_BANDS` and `StatisticalAnalysis.ALPHA_FDR` (`tests/test_deprecated_aliases.py`).
- Removed five unused `visual_qc.MADELANE_*` colors (`tests/test_deprecated_aliases.py`).
- `nwb_read_io(mode=)` removed: a mode raises TypeError before the file opens (`tests/test_deprecated_aliases.py`).

### Added

- `gaussian_smooth_rate` gains `nan_policy`: propagate (default), omit or raise (`tests/test_spiking.py`).
- `resample_to_crossover_grid` resamples depth profiles onto a crossover grid (`tests/test_pooled_laminar_contrast.py`).
- `pooled_laminar_contrast` pools a two-condition contrast across probes (`tests/test_pooled_laminar_contrast.py`).
- Both adapt the spectrolaminar analysis Vyshalini Rajendran contributed in pull request 47 (`jnwb/laminar/_pooled.py`).

### Changed

- `DEFAULT_BANDS` keeps its warning until no known consumer imports it (`tests/test_deprecated_aliases.py`).
- `jnwb/addressing.py`: `enrich_units_dataframe` refuses a NaN, Inf or negative `threshold` by name.
- `pyproject.toml` description and `README.md` say "agent-integrated", as the GitHub repository description does.
- `scripts/ci_inflight.py` vendors the in-flight CI count `jnwb_push.sh` reads; `JNWB_CI_API` overrides its API base.
- `README.md` gains an Agents section (skills, task outcomes, `SKILLS_URL`, MCP), a laminar row and a citation.
- [results change: deterministic] `response_zscore` uses baseline SD ddof=1 (`jnwb/spiking.py`).
- vFLIP2 docs state null 24/100 and recovery 29/100, both missed (`tests/test_vflip2_public_figures.py`).

### Fixed

- Six filter, PSD and TFR parameters refuse NaN or Inf by name (`tests/test_nan_passes_sign_guard_scan.py`).
- [results change: deterministic] `detect_trial_cycles` uses positive gaps only (`jnwb/statistics/_trials.py`).

## [0.2.17] - 2026-11-30
Scientific status: two acceptance criteria failed, and deferral does not change that. The vFLIP2
unconditional recovery is 29 of 100 against a target of at least 90, and the matched null acceptance is
24 of 100 against a target of at most 5 (`artifacts/evidence/0.2.13/vflip2_recovery.md` and
`vflip2_nuisance.md`). Both are misses. Items deferred to 0.2.18 by the owner's ruling of 2026-11-30
(`artifacts/rulings/2026-11-30.md`), not closed: 17-144 (isi_cv commits, external provenance), 15-11
(vFLIP2 on external simulation code), 16-12 (dashboard real-data cards), 12-21 (closure call),
17-100, 17-101 and 17-129.

### Breaking

- `jnwb/statistics/__init__.py`: incidental re-exports (`np`, `pd`, `log`, `parallel_map`) no longer resolve.

### Changed

- `jnwb/nwb_validate.py`: `validate_nwb(layers=[])` raises `ValueError` instead of reporting a clean file.
- `jnwb/nwb_events.py`: `edges_near_events` refuses a non-finite `threshold` by name.
- `jnwb/spectral/_reference.py`: `bipolar_reference` refuses one channel instead of returning zero rows.
- `jnwb/spectral/_psd.py`: `spectral_tilt` refuses a one-sample trace by name.
- `jnwb/tfr.py`: `morlet_wavelet` refuses a non-finite or negative `cutoff_sigma` by name.
- `jnwb/tfr.py`: `complex_tfr` refuses a negative `coi_sigma` by name.
- `jnwb/decoding.py`: `nested_cv_linear_svm` refuses `n_splits < 2` by name.
- `jnwb/spectral/_coupling.py`: the too-few-segments error advises an `nperseg` that gives two segments.
- `jnwb/addressing.py`: `classify_layer_from_depth` refuses a NaN or Inf `threshold`, which gave 'Unknown' per channel.
- `jnwb/filtering.py`: `bandpass_filter` and `notch_filter` refuse a NaN or Inf `fs` by name.
- `jnwb/filtering.py`: a non-numeric `fs` (None, list) in both filters raises `ValueError` instead of `TypeError`.
- `jnwb/filtering.py`: the `fs` error now reads `<function>: fs must be finite and strictly positive (Hz)`.
- `jnwb/continuous.py`: `epoch_continuous` refuses a NaN or Inf `fs` by name.
- `jnwb/_units.py`: `fs` errors in connectivity, laminar, tfr, wavemap, epoching and synth functions name the function.
- `jnwb/tfr.py`: `complex_tfr` refuses a NaN or Inf `fs` by name; `morlet_wavelet` caught it later.
- `jnwb/testing/synth.py`: `synth_laminar_motif` refuses a NaN or Inf `fs` by name.
- `jnwb/_units.py`: a non-numeric `fs` (None, a list, a string even if it spells a number) raises `ValueError`.
- `jnwb/testing/synth.py`: `synth_laminar_motif` names a non-positive `n_samples` in its message.
- `jnwb/__init__.py`: `import jnwb` no longer loads pynwb, hdmf, zarr or cupy, so a GPU install no longer loads CuPy.
- `jnwb/_lazy_exports.py`: `read_nwb` and the `nwb_io`, `nwb_inspect`, `nwb_events` functions load pynwb on first use.
- `jnwb/_lazy_exports.py`: this change leaves public names, signatures and annotations unchanged.
- `jnwb/nwb_events.py`: a file with only processing interval tables, read without `table=`, gets an error listing them.
- `jnwb/nwb_write.py`: `repair_nwb` refusal names the failed schema lookup for a catalog failure, not a missing spec.
- `jnwb/nwb_validate.py`: `validate_nwb` integrity layer checks all `electrodes` regions; out-of-table ones now fail.
- `jnwb/spectral/_coupling.py`: `partial_coherence`, `wpli`, `imaginary_coherency` share one 1-D refusal text.

### Deprecated

- `jnwb/statistics/_analysis.py`: `StatisticalAnalysis.ALPHA_FDR` warns on access; use `ALPHA`.
- `jnwb/analyzers.py`: `TFRAnalyzer.LEGACY_VIZ_BANDS` warns, same values; no replacement; removed in 0.2.18.
- `jnwb/artifact_repair.py`: `DEFAULT_BANDS` warns, same values; no replacement; removed in 0.2.18.
- `jnwb/artifact_repair.py`: `repair_band_artifacts(band_ranges=None)` uses the same bands, without warning.
- `jnwb/visual_qc.py`: five unused `MADELANE_*` colours warn, same values; no replacement; removed in 0.2.18.
- `jnwb/nwb_io.py`: `nwb_read_io(mode=)` warns when given; no replacement, omit it; removed in 0.2.18.
- `jnwb/nwb_io.py`: `nwb_read_io` default is now `mode=None` (was `"r"`); `mode=None` is accepted, not `ValueError`.
- `jnwb/nwb_io.py`: a `mode` other than `"r"` still raises `ValueError` before the file opens.

### Removed

- `jnwb/artifact_repair.py`, `jnwb/onset_fitting.py`: the `python -m` self-tests were removed; use the test suite.

### Fixed

- `jnwb/nwb_inspect.py`: a float32 NaN `conversion` or `offset` is skipped; before, every sample was NaN.
- `jnwb/nwb_events.py`: unwritten in-memory NWBFiles resolve trials, epochs and invalid_times.
- `jnwb/nwb_integrity.py`: `check_waveform_blocks` reads a zero-sample ragged block as `unknown`, not a numpy error.

## [0.2.16] - 2026-11-07

### Breaking

- `compare_conditions` drops the `n_significant` key; use `n_significant_uncorrected` (`jnwb/analyzers.py`).
- `compare_conditions` drops `fraction_significant`; use `fraction_significant_uncorrected` (`jnwb/analyzers.py`).
- `compare_conditions` returns a plain dict; `RenamedKeyDict` is removed (`jnwb/_dictlike.py`).
- `StatisticalAnalysis.clopper_pearson_ci` is removed; use `clopper_pearson` (`jnwb/statistics/_analysis.py`).
- `binary_occupancy_mutual_information` -> `spike_mutual_information(estimator="binary_occupancy")` (`_information.py`).
- `spike_count_mutual_information` -> `spike_mutual_information(estimator="spike_count")` (`_information.py`).
- `granger_causality`, deprecated since 0.1.7, is removed; use `granger` (`jnwb/connectivity/_granger.py`).

### Added

- `compare_criteria` takes a keyword-only `rng` for its bootstrap; a bare call is unchanged (`jnwb/analyzers.py`).
- The dashboard's OpenScope GLO tab lists related reproductions from `artifacts/showcases/related.json`.
- Dashboard Roadmap tab: releases to 0.2.22, then 0.3.0, from `artifacts/process/release_plan.json`.
- `jnwb/nwb_integrity.py`: `check_waveform_blocks(..., amplitude_scale=1.0)` declares the amplitude's scale.
- `TableNotFoundError(KeyError)`: the integrity checks' error for a file with no `table` (#39; `nwb_integrity.py`).
- `granger(..., device="cuda")` solves its fits on the GPU; `params['device_used']` (`_granger.py`).
- `jnwb/__init__.py`: `LAYERS` and `ValidationLayer` from `jnwb.nwb_validate` are public (hnxj/jnwb#40).
- `UnitAnalyzer.psth` takes `rng` for its bootstrap interval; a bare call is unchanged (`jnwb/analyzers.py`).
- `jnwb/connectivity/_granger.py`: `granger` and `granger_spectral` take a keyword-only `signal_class`.
- `jnwb/connectivity/_psi.py`: `phase_slope_index` takes a keyword-only `signal_class`.
- `jnwb/connectivity/_transfer_entropy.py`: `transfer_entropy` takes a keyword-only `signal_class`.
- `jnwb/connectivity/_network.py`: `directed_connectivity` and `directed_network` pass `signal_class` on.
- `tests/test_signal_class.py`: each of the four warns `FutureWarning` when `signal_class` is omitted.

### Changed

- `jnwb/connectivity/_granger.py`: `granger_time_reversed` takes a keyword-only `signal_class`; omitted, it warns once.
- [results change] `jnwb/analyzers.py`: `UnitAnalyzer.psth` counts `[pre, post)`, as `bin_spikes` (deterministic).

### Fixed

- [results change: deterministic] `jnwb/statistics/_regression.py`: `lag_corrected_pvalue` is NaN at n_permutations=0.
- `jnwb/spiking.py`: a missing `response_zscore` classifies 'undefined' with a UserWarning, not as z = 0.
- `jnwb/nwb_inspect.py`: `inspect` lists a processing module's `TimeIntervals` in `interval_tables`, with its `module`.
- `jnwb/nwb_events.py`: `events` and `event_onsets` read it as `table="processing/<module>/<name>"`.
- `jnwb/nwb_validate.py`: `versions["jnwb"]` is the running `jnwb.__version__`, not the installed version.
- `jnwb/nwb_validate.py`: the `read` layer counts the warnings `read_nwb` emits in `n_warnings`.
- `jnwb/metadata.py`: `electrode_inventory` gives the group's name in `group`, not the container's repr.
- `jnwb/metadata.py`: `unit_census_report` returns an empty report with the usual columns for a file with no units.
- `jnwb/connectivity/_network.py`: `directed_network` with no `signal_class` warns once at any `n_jobs`.
- [results change: deterministic] `jnwb/analyzers.py`: `quality_metrics` counts a spike an ulp past whole-second span.
- `jnwb/statistics/_analysis.py`: `n_bootstrap` and `n_permutations` below 1 raise `ValueError` by name.
- `jnwb/statistics/_firing.py`: `paired_fire_prob_test` raises `ValueError` for `n_shuffles` or `n_bootstrap` below 1.
- `jnwb/statistics/_tests.py`: shuffle p-values reject a bad `alternative` with fewer than two values.
- `jnwb/statistics/_regression.py`: `cross_modal_comparison` refuses a negative `n_permutations`.
- `jnwb/nwb_events.py`: `edges_near_events` thresholds physical values, not stored counts.
- [results change: deterministic] `jnwb/statistics/_firing.py`: `fires_in_window` and `rate_in_window` keep start edge.
- `jnwb/statistics/_tests.py`: `mann_whitney_p_floor` returns a float at n1 = n2 = 520 instead of `OverflowError`.
- `jnwb/spiking.py`: `phase_locking_index` raises `ValueError` naming the first non-finite `lfp_timestamps` entry.
- [results change: deterministic] `jnwb/analyzers.py`: `UnitAnalyzer.psth` bin-edge spike counts in starting bin.
- [results change: deterministic] `jnwb/analyzers.py`: `quality_metrics` keeps last window just under whole seconds.
- `jnwb/statistics/_trials.py`: `assign_subblock_quartiles` raises `ValueError` for `n_quantiles` < 1 and non-integers.

## [0.2.15] - 2026-10-31

### Breaking

- `jnwb/analyzers.py`, `jnwb/trajectory.py`: `psth`, `raster` and the trajectory builders require their window.
- `resolve_nwb_path` raises `FileNotFoundError` naming each probe; `suffixes=` sets the order (`jnwb/paths.py`).

### Added

- `jnwb/analyzers.py`, `jnwb/trajectory.py`: `label="right"` labels a bin (t - w, t] at t.
- `docs/common_mistakes.md` 13: distance-binned coherence normalization is the caller's; no function computes it.
- `jnwb.edges_near_events` (`jnwb/nwb_events.py`): nearest rising and falling edge to each event, with lags.
- `effective_rate`: exact-repeat fraction, repeat runs and power above rate/4 of a stream (`jnwb/continuous.py`).
- `gaze_departure_onsets`: per-trial gaze departure from a percentile envelope (`jnwb/continuous.py`).
- `sha256_groups`: a SHA-256 over the datasets under named HDF5 groups (`jnwb/paths.py`).
- `signal_class=` on `granger_causality`, `directed_network`, `imaginary_coherency`; omitted, warns (`jnwb/_units.py`).
- `units_table`: one row per unit with probe, area, depth class and waveform columns (`jnwb/metadata.py`).

### Changed

- `correlate_areas` reads band-power correlation, not synchrony (`tests/test_claim_vocabulary_prose.py`).
- DataFrame, metadata and gap-handling functions read NaN as missing and refuse inf (`tests/test_nonfinite_inputs.py`).
- NaN or inf in an array-math input raises `ValueError` naming the argument (`tests/test_nonfinite_inputs.py`).
- `nwb_read_io` refuses a mode other than `"r"` or a non-finite path at call, before `with` (`jnwb/nwb_io.py`).
- Each showcase replication card shows paper, library and methods verdicts (`scripts/build_dashboard.py`).

### Deprecated

- `jnwb/spiking.py`, `jnwb/statistics/_firing.py`: a positional window warns; pass it by keyword.

### Fixed

- `enrich_units_dataframe` warns a probe collision through its unread reasons (`jnwb/addressing.py`).
- `jnwb/addressing.py` resolves a peak channel through `units.electrodes` and `hardware_channel`, not `id`.

## [0.2.14] - 2026-10-27
### Added

- `curate_and_label` gains `xflip_n_blocks`, sent to `xflip` as `n_blocks` (tests/test_laminar_curation.py).
- `ExecutionRecord` and a four-function result cache (`jnwb/execution.py`).
- `cache_key`: a hex key over the operation name, inputs, parameters and jnwb version (`jnwb/execution.py`).
- `cache_store`: saves an array, scalar, dict, list or tuple as an `.npz` archive, atomically (`execution.py`).
- `cache_load`: the value under a key, or None on a miss or a stale entry (`jnwb/execution.py`).
- `cache_clear`: removes the entries `cache_store` wrote and returns their count (`jnwb/execution.py`).
- `docs/execution.md`: run records and the result cache, with signatures and staleness rules.
- `noise_correlation(counts, condition_id, *, min_trials)`: trial-based noise correlation (`jnwb/spiking.py`).
- `NWBMutationError`: the base error for a refused NWB mutation; it carries the report `issues` (`nwb_write.py`).
- `NWBVerificationError`: a written file failed its post-write `verify_nwb`; the file stays (`nwb_write.py`).
- `UnidentifiableRepairError`: a repair's identifiability precondition fails; nothing is written (`nwb_write.py`).
- `AmbiguousMappingError`, `UndeclaredUnitError`: reserved; no function raises them yet (`nwb_write.py`).
- `granger_nonparametric`: Welch and Wilson factorization, no VAR order (`jnwb/connectivity/_granger.py`).
- `granger_time_reversed`: the net direction's sign flip under time reversal (`jnwb/connectivity/_granger.py`).
- `partial_coherence`: coherence given one conditioning signal, circular-shift p (`jnwb/spectral/_coupling.py`).
- `coherence_bias_floor`: trial-pairing bias floor for coherence (`jnwb/spectral/_coupling.py`).
- `preflight(question, input_path=None)`: outcomes name the input by sha256 and path (`jnwb/ontology.py`).
- `repair_nwb`: writes the read path's in-memory repairs to a copy, refusing any it cannot identify (`nwb_write.py`).
- `transform_nwb`: copies an NWB file with declared keep, drop, cast and compression changes (`jnwb/nwb_write.py`).
- `screen_units_against_labels`: per-session held-out agreement with curator labels (`jnwb/unit_quality.py`).
- `verify_nwb`: re-reads one written NWB file and checks it (`jnwb/nwb_write.py`).
- `write_nwb`: writes a caller-built NWB file after schema validation (`jnwb/nwb_write.py`).

### Changed

- `UnitAnalyzer.autocorrelogram` refuses NaN or infinite spike times, naming the count (`analyzers.py`).
- `TFRAnalyzer.extract_band` refuses an empty `band_defs`; `None` keeps the default bands (`analyzers.py`).
- `artifact_detection` scores a zero-MAD outlier by the mean absolute deviation, not z 0 (`jnwb/artifact_detection.py`).
- `cache_key` separates tuples from lists, int dict keys from str keys, NumPy scalars from Python (`jnwb/execution.py`).
- `cache_store` refuses a NumPy scalar or a non-str dict key; a 0-d array stores instead (`jnwb/execution.py`).
- `cache_store` refuses an int beyond int64, bytes with a NUL byte, a str ending in NUL (`jnwb/execution.py`).
- `cache_load` returns a 0-d array stored as one, not a Python scalar (`jnwb/execution.py`).
- `cache_store` retries a rename another process briefly holds, then raises, leaving no temp file (`jnwb/execution.py`).
- `cluster_permutation_test` reports `scheme='global'` for `paired=True`, groups or not (`jnwb/statistics/_cluster.py`).
- `compress_fp32` refuses a `dst` that resolves to `src`; the source is never modified (`jnwb/compression.py`).
- `epoch_continuous` takes `start_s`, the time of sample 0; default `0.0` keeps current output (`jnwb/continuous.py`).
- Event `codes=` refuses bytes and bool values with TypeError; str and int codes are unchanged (`jnwb/nwb_events.py`).
- `permutation_test` results gain `scheme`, always `'global'` (`jnwb/statistics/_analysis.py`).
- `shuffle_r2_ci` gains `scheme`: `'within_group'` with `groups`, else `'global'` (`jnwb/statistics/_regression.py`).
- `cross_modal_comparison` gains `surrogate_scheme`, `'circular_shift'` when drawn (`jnwb/statistics/_regression.py`).
- `cross_area_coherence` gains `surrogate_scheme`, `'circular_shift'` (`jnwb/spectral/_coupling.py`).
- `cluster_permutation_test` results gain `scheme` and `surrogate_seed_entropy` (`jnwb/statistics/_cluster.py`).
- `paired_fire_prob_test` results gain `scheme`, always `'sign_flip'` (`jnwb/statistics/_firing.py`).
- `paired_fire_prob_test` results gain `surrogate_seed_entropy` (`jnwb/statistics/_firing.py`).
- `permutation_test` and `bootstrap_ci` results gain `surrogate_seed_entropy` (`jnwb/statistics/_analysis.py`).
- `compare_groups` results gain `surrogate_seed_entropy` (`jnwb/statistics/_analysis.py`).
- `shuffle_r2_ci` results gain `surrogate_seed_entropy` (`jnwb/statistics/_regression.py`).
- `partial_coherence` gains `surrogate_scheme`, `'circular_shift'` (`jnwb/spectral/_coupling.py`).
- `granger` records the `order='auto'` cap in `params['order_cap']`, warning when below `max_lag` (`_granger.py`).
- `granger` refuses `max_lag` below 1 with `ValueError` instead of running order 1 (`_granger.py`).
- [results change: deterministic] `jnwb/jrsa/_inference.py`: `jrsa` FDR excludes NaN p-values from m and other q.
- `classify_layer_from_depth` raises ValueError on unknown `depth_unit` or negative `threshold` (`jnwb/addressing.py`).
- `classify_layer_from_depth` takes a declared `depth_axis` and `shallow_end`, per probe (`jnwb/addressing.py`).
- `FilteredEphys` under `processing/` is read by its container or series name (`jnwb/nwb_inspect.py`).
- A lone `FilteredEphys` under `processing/` is also chosen when the name is omitted (`jnwb/nwb_inspect.py`).
- Behavior containers under `processing/` are read by bare and `module/container` name (`jnwb/nwb_inspect.py`).
- Types: `EyeTracking`, `PupilTracking`, `Position`, `CompassDirection`, `BehavioralTimeSeries` (`nwb_inspect.py`).
- An empty container is refused by name, as `holds no electrical series` or `holds no series` (`nwb_inspect.py`).
- An empty processing `LFP` or `FilteredEphys` is listed as available and refused by that name (`nwb_inspect.py`).
- An empty behavior container is refused by name and is not chosen when the name is omitted (`nwb_inspect.py`).
- A series with `timestamps` and no `rate` is refused by name: `has no constant sampling rate` (`nwb_inspect.py`).
- Processing `BehavioralEvents` and `BehavioralEpochs` are refused the same way (`nwb_inspect.py`).
- A `rate` that is not finite and positive (inf, nan, zero, negative) is refused by name (`nwb_inspect.py`).
- The message gives the rate: `not a finite positive rate` (`nwb_inspect.py`).
- A bare name shared by a container and a series raises `AmbiguousAcquisitionError` (`nwb_inspect.py`).
- Pass the qualified name, such as `behavior/Eye` or `ecephys/probe/Eye` (`jnwb/nwb_inspect.py`).
- Two containers of one name in different processing modules raise `AmbiguousAcquisitionError` (`nwb_inspect.py`).
- Both the bare name and an omitted name are refused, where one was picked silently before (`nwb_inspect.py`).
- Pass the module-qualified name, such as `probe0/LFP` (`nwb_inspect.py`).
- The unit warning from `acquisition_channel` names `channel_conversion` and the channel (`nwb_inspect.py`).
- The unit and `starting_time` warnings point at the caller's line, not at jnwb's own code (`nwb_inspect.py`).
- `stream_npz_array` raises `TypeError` for `None` on a 0-d array, where it returned the scalar (`jnwb/io.py`).
- `...` on a 0-d array still returns the 0-d array, as NumPy does (`jnwb/io.py`).
- The MCP signal reference names no reader for a rate that is not finite and positive (`nwb_tools.py`).
- It also names no reader for a `channel_conversion` on a type other than `ElectricalSeries` (`nwb_tools.py`).
- `access_hint` says why in both cases (`nwb_tools.py`).
- A container that wraps its series is labelled `wrapped` by `inspect`, not `direct` (`jnwb/nwb_inspect.py`).
- A `session_description` stored as a group raises `MissingRequiredNWBFieldError`, not `ValueError` (`jnwb/nwb_io.py`).
- A series with `timestamps` and no `rate` says it stores no constant rate, and why (`jnwb/nwb_inspect.py`).
- A unit-scale contradiction warning opens with its own first sentence, not the type one (`jnwb/nwb_inspect.py`).
- [results change] `jnwb/statistics/_analysis.py`: bootstrap interval bounds move up to 3e-16 relative (deterministic).
- `phase_locking_index` refuses a non-finite LFP phase at a spike's sample, naming the count (`spiking.py`).
- `phase_slope_index` refuses an `nperseg` above the trial length, as `compute_psd` does (`jnwb/connectivity/_psi.py`).
- Breaking for callers reading seconds: `UnitAnalyzer.psth` returns `bin_centers_ms` in ms (`analyzers.py`).
- `repair_lfp_trials` refuses NaN or Inf `segments`, naming the count (`artifact_repair.py`).
- `repair_lfp_trials` refuses fewer than `min_trials` trials instead of returning its input (`artifact_repair.py`).
- `repair_band_artifacts` refuses fewer than 5 trials instead of returning its input (`artifact_repair.py`).
- `compute_response_metrics` refuses non-finite spike times, naming the count; they were dropped (`spiking.py`).
- A channel id that is not a number, or an unreadable depth unit, warns once per call (`jnwb/addressing.py`).
- An electrode region with no length, or an undefined-type check that cannot run, now warns (`jnwb/nwb_inspect.py`).
- A stored unit that cannot be read warns that the volts check did not run (`jnwb/nwb_inspect.py`).
- A refused series says why its file could not be read: the exception class and text (`jnwb/nwb_inspect.py`).
- `AperiodicFitResult` gains `reason`, the exception behind a failed fit, also in `to_dict()` (`jnwb/spectral/_psd.py`).
- A singular covariance in a partial correlation warns that its pseudo-inverse was used (`jnwb/laminar/_xflip.py`).
- [results change: deterministic] `jnwb/statistics/_analysis.py`: `correlate` drops Inf pairs as NaN instead of NaN r.
- `compare_groups` warns with the count of non-finite values it drops from each group (`jnwb/statistics/_analysis.py`).
- `bootstrap_ci` warns with the count of non-finite values it drops (`jnwb/statistics/_analysis.py`).
- [results change: Generator] `jnwb/connectivity/_common.py`: surrogates at 7+ trials draw uniform derangements.
- `TFRAccumulator.merge` raises ValueError for accumulators of different shapes (`jnwb/tfr_accumulator.py`).
- `transform_nwb` with `compression=` alone no longer raises on a scalar `starting_time` (`jnwb/nwb_write.py`).
- `verify_nwb` with `against=` compares group and root attributes, not only dataset attributes (`jnwb/nwb_write.py`).
- `plot_unit_quality_distribution` gains keyword `rng` for its by-area jitter; default unchanged (`jnwb/visual_qc.py`).
- `repair_nwb`'s `waveform_index_dtype` skips a uint8 index that already carries its VectorIndex type (`nwb_write.py`).
- Release 0.2.7 moves to artifacts/archive/changelog_archive.md.

### Deprecated

- `UnitAnalyzer.psth` and `raster` warn when `window_ms` is omitted; required in 0.2.15 (`jnwb/analyzers.py`).
- Population trajectories warn when `time_window_ms` is omitted; required in 0.2.15 (`jnwb/trajectory.py`).

### Removed

- `gpu_pca` removed (breaking), deprecated in 0.2.13; use `compute_population_trajectory` (`jnwb/gpu_pca.py`).
- `create_aligned_dataset` removed (breaking), deprecated in 0.2.13; use `Dataset.with_alignment` (`jnwb/ontology.py`).
- `create_result` removed (breaking), deprecated in 0.2.13; use `Result` directly (`jnwb/ontology.py`).
- `create_figure` removed (breaking), deprecated in 0.2.13; use `Figure` directly (`jnwb/ontology.py`).

### Fixed

- A spectral Granger ratio with a zero denominator is NaN, not the 0 of no influence (`jnwb/connectivity/_granger.py`).

## [0.2.13] - 2026-10-20

### Added

- `docs/api.md` gains an Experimental section for `jnwb.bilinear` and `jnwb.nam`, with no stability promise.
- `build_permutation_plan(blocks=)` permutes one label per block among each group's blocks (`jnwb/permutation.py`).
- `exploratory_compare` and `confirmatory_compare` take `rng` for the bootstrap CI (`jnwb/statistics/_analysis.py`).
- Export `ContainerTypeContradictionWarning`, which `inspect` raises on a contradicted type (`jnwb/__init__.py`).
- `curate_and_label` reports vFLIP2 and its anchor distance; it never anchors (`jnwb/laminar_curation.py`).
- `effective_sample_size(x)`: effective sample count of autocorrelated data (`jnwb/statistics/_autocorrelation.py`).
- `fuse_laminar_anchors` reports `agreement` and `separation_contacts` (`jnwb/laminar_curation.py`).
- `jrsa(sliding=True)` runs every window in one call, with a family-wise `q` (`jnwb/jrsa/__init__.py`).
- MCP `get_event_codes_and_timings` takes `code_column=` (`jnwb/mcp_server/event_tools.py`).
- Add `synth_vflip2_crossover`, a planted vFLIP2 crossover generator (`jnwb/testing/synth.py`).
- `derive_tick_clock(tick_segments, spike_times)` and `TickClock`: acquisition ticks to seconds (`jnwb/continuous.py`).
- Add `XFlipResult.null_method` naming the surrogate null that ran (`jnwb/laminar/_xflip.py`).

### Changed

- `enrich_units_dataframe` takes `group_name` from the `group`/`probe`/`device` key column (`jnwb/addressing.py`).
- [results change] `jnwb/continuous.py`: window edges are containment bounds, not rounded to even (deterministic).
- [results change] jnwb/laminar_curation.py: `fuse_laminar_anchors` grades A as B with both landmarks (deterministic).
- `jrsa(window=w)` warns when w exceeds the axis, naming w and n; it still covers the axis (`jnwb/jrsa/_stages.py`).
- The warning for `standardize=True` with `normalize=True` now states the [0, 1] output (`jnwb/jrsa/_stages.py`).
- `plot_opposing_gradients` alpha/beta legend reads 8–30 Hz, the vFLIP low band (`jnwb/vis/laminar.py`).
- `plot_opposing_gradients` gains `gamma_band` and `alphabeta_band` in Hz (`jnwb/vis/laminar.py`).
- Two-sided permutation p is twice the smaller tail, capped at 1, for every metric (`jnwb/permutation.py`).
- `phase_slope_index` refuses a `noverlap` outside [0, nperseg) instead of clipping it (`jnwb/connectivity/_psi.py`).
- `docs/references.md` gains core texts and studies jnwb reproduces, each marked replicated or partially replicated.
- `plot_rsm_heatmap` defaults to the title "Representational Dissimilarity Matrix (RDM)" (`jnwb/vis/state_space.py`).
- Releases 0.2.6.1 and 0.2.6 move to artifacts/archive/changelog_0.1.0-0.2.9.md.

### Deprecated

- `gpu_pca` is deprecated in 0.2.13 and removed in 0.2.14; use `compute_population_trajectory` (`jnwb/gpu_pca.py`).
- `create_aligned_dataset`, `create_result` and `create_figure` will be removed in 0.2.14 (`jnwb/ontology.py`).

### Removed

- `jrsa(align_mode=...)` is removed, as announced in 0.2.11; passing it raises `TypeError` (`jnwb/jrsa/__init__.py`).
- jnwb/paths.py: the deprecated OMISSION_*_DIR environment variables and LEGACY_ENV_* constants; set JNWB_*_DIR.

### Fixed

- A fractional channel id such as 2.7 is refused, not truncated to channel 2 (`jnwb/addressing.py`).
- Multi-area labels are refused without a `group_name`, `group`, `probe` or `device` column (`jnwb/addressing.py`).
- A multi-area contact with no probe key is refused, not given the first listed area (`jnwb/addressing.py`).
- `enrich_units_dataframe` keeps text unit ids such as 'u1' instead of making them NaN (`jnwb/addressing.py`).
- `aperiodic_fit` gives a NaN `r_squared` for a spectrum flat to round-off (`jnwb/spectral/_psd.py`).
- `audit_electrodes` counts each contact's area by the addressing rule (`jnwb/metadata.py`).
- `detect_bad_channels` no longer flags a whole short probe for one dead contact (`jnwb/laminar_curation.py`).
- `cluster_permutation_test` refuses a NaN or infinite `threshold` (`jnwb/statistics/_cluster.py`).
- `coef_rows` keeps every fixed effect and drops every random-effect variance (`jnwb/statistics/_regression.py`).
- compress_fp32 repairs references under soft links; dangling ones are dropped with a warning (`jnwb/compression.py`).
- `compress_fp32` casts a hard-linked dataset once, and every hard-link name opens it (`jnwb/compression.py`).
- `evoked_csd_sink` returns NaN on a flat baseline instead of z-scoring by 1.0 (`jnwb/laminar_curation.py`).
- `paired_fire_prob_test` gives a NaN shuffle p for fewer than 2 trials, not 1.0 (`jnwb/statistics/_firing.py`).
- `flagged_to_intervals` returns `[]` for an empty input instead of raising `IndexError` (`jnwb/artifact_repair.py`).
- Deprecated `granger_causality` reports NaN, not 0.0, for a zero residual variance (`jnwb/connectivity/_granger.py`).
- `granger` refuses a NaN or infinite `ridge` (`jnwb/connectivity/_granger.py`).
- `inspect` warns on a `neurodata_type` no namespace defines; the read refusal says why (`jnwb/nwb_inspect.py`).
- `jrsa` refuses complex x1 or x2 instead of dropping the imaginary part (`jnwb/jrsa/_backends.py`).
- Sliding-window family-wise p counts +inf and -inf null draws and drops only NaN (`jnwb/jrsa/_inference.py`).
- `jrsa(window=w)` refuses w below 1 instead of analysing an empty window (`jnwb/jrsa/_stages.py`).
- `jrsa(window=w)` keeps exactly w samples; an odd width was one short and window=1 was empty (`jnwb/jrsa/_stages.py`).
- Paired metric helpers refuse unequal rows; procrustes also refuses unequal features (`jnwb/jrsa/_metrics.py`).
- `jrsa` permutation p leaves NaN draws out of n and refuses an all-NaN null (`jnwb/jrsa/_inference.py`).
- `jrsa` pearson and spearman t is +-inf at |r| = 1, not a large finite value (`jnwb/jrsa/_metrics.py`).
- `label_layers` refuses a non-finite `nominal_pitch`, which labelled every contact 'deep' (`jnwb/laminar/_labels.py`).
- `phase_locking_index` refuses non-increasing `lfp_timestamps` instead of dropping every spike (`jnwb/spiking.py`).
- `get_snr_analysis` and `get_all_units_metadata` refuse a NaN or infinite cut-off (`jnwb/metadata.py`).
- `compute_multitaper_psd` refuses a non-finite `fs` (`jnwb/spectral/_psd.py`).
- `plot_noise_vs_signal` raises a `ValueError` naming each absent column it needs (`jnwb/visual_qc.py`).
- NaN trial starts and epoch onsets are refused, not counted as zero spikes (`jnwb/_bins.py`).
- `/intervals/<table>/<column>` is refused under its full name, not read as table `<column>` (`jnwb/nwb_events.py`).
- `old_new_summary_table` counts units with a missing area or tier instead of dropping them (`jnwb/metadata.py`).
- `interpolate_intervals` no longer skips a one-sample interval at an array edge (`jnwb/artifact_repair.py`).
- `fit_exponential_onset` accepts a `min_amplitude` above the rise; start guesses are clipped (`jnwb/onset_fitting.py`).
- `epoch_continuous` refuses a bad `onset_unit` or `boundary_policy` even when `onsets` is empty (`jnwb/continuous.py`).
- `plot_opposing_gradients` ends its crossover line at a finite x when a trace holds NaN (`jnwb/vis/laminar.py`).
- `permute_labels` and `build_permutation_plan` refuse a NaN or None group id (`jnwb/permutation.py`).
- The 1-D CSD functions refuse a NaN or infinite `pitch_um` or `conductivity_s_per_m` (`jnwb/spectral/_reference.py`).
- `refractory_contamination` returns NaN with a reason for one or two spikes, not 0.0 (`jnwb/unit_quality.py`).
- The Monte Carlo two-sided `p_floor` of `exact_sign_flip` is 2 / (n_mc + 1) (`jnwb/statistics/_tests.py`).
- `compare_groups`, `compare_multiple_groups` and `bootstrap_ci` exclude Inf like NaN (`jnwb/statistics/_analysis.py`).
- `assign_subblock_quartiles` refuses a NaN start_time instead of the last quartile (`jnwb/statistics/_trials.py`).
- Surrogate p-values count only non-NaN draws; an all-NaN null is refused (`jnwb/connectivity/_common.py`).
- `synth_periodic_response` refuses a NaN `freq_hz` (`jnwb/testing/synth.py`).
- `transfer_entropy` refuses unknown `bias_correction` values (`jnwb/connectivity/_transfer_entropy.py`).
- Units column names stored as bytes read as the same names as str, not as duplicates (`jnwb/nwb_io.py`).
- `vflip2_from_lfp` refuses trials too short for 1 Hz bins and names the minimum length (`jnwb/laminar/_vflip2.py`).
- `vflip2_from_lfp` refuses `fs` below 300 Hz, where 150 Hz lies above Nyquist (`jnwb/laminar/_vflip2.py`).
- `vflip2` refuses `contact_spacing` above 200 um, where no window was searched (`jnwb/laminar/_vflip2.py`).
- `jnwb/vis/laminar.py`: `plot_csd` sets its colour range from finite values; an all-non-finite matrix raises.
- `jnwb/vis/state_space.py`: `plot_decoding_timecourse` labels cluster bars "cluster", not "p < 0.05".
- `jnwb/vis/laminar.py`: a depth marker outside the depth range now warns; nothing is drawn for it, as before.
- `jnwb/vis/hierarchy.py`: a fractional rank keeps its value in the tick label; rank 0.5 was labelled '0'.
- `jnwb/vis/hierarchy.py`: NaN points leave the fit with a warning; a CI missing its value is drawn from its bounds.
- `jnwb/vis/hierarchy.py`: the statistic note sits above the drawn data, including when every interval is negative.
- `jnwb/vis/laminar.py`: `plot_opposing_gradients` and `plot_csd` refuse data shaped unlike their depth or time axes.
- `jnwb/vis/laminar.py`: `plot_spectrolaminar_map` refuses a square `rel_power`, which does not state its layout.
- `jnwb/vis/spectral.py`: the modulation colour range ignores NaN; Granger and significance-mask shapes are checked.
- `jnwb/vis/laminar.py`: opposing-gradient intervals must hold one [lower, upper] pair per depth, or ValueError.
- `jnwb/vis/state_space.py`: an RSM matrix must match its condition labels; a mismatch raises ValueError.
- `jnwb/vis/sidecar.py`: a string `SOURCE ARTIFACTS` is one path, not one entry per character.
- `jnwb/vis/spectral.py`: a NaN cell in `sig_mask` raises ValueError; it was cast to True and marked.
- `jnwb/vis/spiking.py`: a time axis of the wrong length, or more conditions than default colours, raises ValueError.
- `jnwb/vis/sidecar.py`: an empty SOURCE ARTIFACTS entry, such as an empty string, raises ValueError.
- `jnwb/vis/spectral.py`: `plot_spectral_modulation_matrix` refuses a matrix not shaped (areas, bands).
- `check_waveform_blocks` gives a finite `best_dev` when one block row is NaN (`jnwb/nwb_integrity.py`).
- `xflip` refuses a NaN, infinite or non-integer `n_surrogates` (`jnwb/laminar/_xflip.py`).

## [0.2.12] - 2026-10-14

### Added

- A non-blocking CI job runs the suite on pandas 3; docs/install.md gives the install step for it.
- `causal_gaussian_smooth` returns a causal smooth and its kernel's mean lag in bins; tests/test_onset_fitting.py
- `fuse_laminar_anchors` takes `vflip2_um` and anchors on it before `vflip_um`; `jnwb/laminar_curation.py`.
- `fuse_laminar_anchors`'s `distance_um` gains `vflip` and `vflip2`; `tests/test_laminar_curation.py`.
- scripts/figures/generate_figures.py: figures of a cluster permutation test, spectral Granger and narrowband PSI trap
- The jnwb-laminar skill routes the laminar rows of jnwb-lfp-spectral; skills/jnwb-laminar/SKILL.md (pull request #31)
- `map_peak_channel_to_layer` gives each unit its peak channel's curated layer; tests/test_laminar_curation.py
- docs/references.md: 28 more routed methods cite their published source; each docstring cites the same DOI
- scripts/figures/generate_figures.py: figures of RDMs with a windowed jRSA trace, and bad channel and trial detection
- scripts/figures/generate_figures.py: figures of Welch and multitaper PSDs, zero-lag coherence and vFLIP profiles
- scripts/figures/generate_figures.py: figures of a smoothed rate step, causal against Gaussian, and spike phase locking
- The dashboard's OpenScope GLO tab: one card per work, its replications as rows; scripts/build_dashboard.py
- scripts/figures/generate_figures.py: fig21, the open-data PSTH by layer and 50 to 80 Hz power by depth
- `vflip2_from_lfp` runs `vflip2` on LFP with vFLIP2.m's raw and raw_cut PSD; tests/test_vflip2_from_lfp.py
- `jnwb/laminar/_vflip2.py`: `vflip2`, a port of vFLIP2.m (Major et al. 2025); omega matches MATLAB
- `xflip` takes `layer4_thickness_mm`, the layer 4 default for `min_block_size` (`jnwb/laminar/_xflip.py`).
- `xflip` takes `window=`, an accepted `VFlip2Result` or a row pair; it reports probe rows; tests/test_xflip_window.py
- `xflip`'s `contact_spacing` (um) adds `boundaries_um` from row 0; tests/test_xflip_window.py
- `xflip`'s `min_block_size` defaults to None: 2, or the layer 4 thickness in contacts; jnwb/laminar/_xflip.py
- `xflip` names a window outside the probe by its sorted rows; `tests/test_xflip_window.py`.
- `zflip` takes `window=` and an accepted `VFlip2Result` as `orientation`; `tests/test_zflip_window.py`.
- `zflip` refuses two different `VFlip2Result`s as `window` and `orientation`; `tests/test_zflip_window.py`.

### Changed

- docs/architecture.md drops its claim that no synthetic value enters the library.
- Gate 14 also reads CHANGELOG.md: no process terms, six kind headings, one named file per entry line.
- docs/install.md: the extras table lists `validate`, the NWB Inspector and DANDI layers of `jnwb.validate_nwb`
- docs/laminar.md: a `vflip2` section (bands, omega and its cut, rows, the LFP path, xflip and zflip hand-off).
- scripts/smoke_installed.py: STEP 7 runs it as CI does; actions SHA-pinned; peak memory has a threshold
- `gpu_pca` and `compute_population_trajectory` share one NumPy SVD fallback; jnwb/gpu_pca.py
- Private helpers that shared a name now state their rule; tests/test_helper_rule_names.py
- scripts/release_gate.py: index-hidden edits count; publication jobs refuse continue-on-error; 0e takes a concluded run
- scripts/release_gate.py: condition 6 refuses twine and reusable publication jobs; examples/, data/ never ship
- Releases 0.2.9, 0.2.8, 0.2.5, 0.2.4 and 0.1.8 to 0.1.0 move to artifacts/archive/changelog_0.1.0-0.2.9.md.
- `scripts/release_gate.py` step 8 checks that the tutorials import the built wheel.
- scripts/stack_parse.py: gates 15, 17 and STEP 0a share one stack reader; HTML and deep headings read.
- skills/jnwb-qc/SKILL.md moves routing rows to references/ pages.
- skills/jnwb-lfp-spectral/SKILL.md moves routing rows to references/ pages.
- skills/jnwb-nwb-data/SKILL.md moves routing rows to references/ pages.
- skills/jnwb-laminar/SKILL.md moves routing rows to references/ pages.
- jnwb/laminar/_vflip.py: `vflip` no longer calls its support score Omega, the name of vFLIP2's statistic
- [results change] jnwb/laminar/_xflip.py: `xflip` defaults to a homogeneous null; p-values move at a fixed int seed.
- [results change] jnwb/laminar_curation.py: `curate_and_label`'s xFLIP p-values follow that null at a fixed int seed.
- jnwb/laminar/_xflip.py: `surrogate_method='autocorr_preserving'` keeps the old independent-channel null.
- jnwb/laminar/_xflip.py: `n_samples` gives a matrix the homogeneous null; without it, a warning.

### Deprecated

- `StatisticalAnalysis.clopper_pearson_ci` warns; use `clopper_pearson`. tests/test_deprecated_aliases.py
- The two spike MI aliases warn; use `spike_mutual_information`. tests/test_deprecated_aliases.py

### Fixed

- jnwb/onset_fitting.py: causal_exp_smooth refuses non-positive bin_ms and non-1-D rate
- `check_waveform_blocks` takes `largest_row` over finite rows only; tests/test_nwb_integrity.py
- scripts/build_dashboard.py: figure, API and showcase links open their Read the Docs pages instead of a 404
- scripts/build_dashboard.py: the figure sources list docs pages as repository paths again, not Read the Docs URLs
- jnwb/spiking.py: gaussian_smooth_rate refuses a NaN or Inf sigma_ms or bin_ms by name
- jnwb/filtering.py: bandpass_filter, notch_filter and compute_multitaper_psd refuse Inf as well as NaN
- jnwb/onset_fitting.py, jnwb/laminar_curation.py: a 2-D rate and an array-like electrode id raise their own ValueError
- skills/jnwb-statistics/SKILL.md states Mann-Whitney's `statistic` as the first group's U.
- Under `value_unit="z"` a colorbar may say "z-score"; tests/test_vis_shared_rules.py

## [0.2.11] - 2026-10-11

### Added

- `jnwb.get_all_units_metadata` takes an open `NWBFile` as well as paths, and an `allow_missing=` waiver with `read_nwb`'s semantics for files missing a required field. The waivers a read used are recorded in the frame's `attrs["jnwb_waived_requirements"]`, keyed by input name; nothing is recorded when nothing was waived (GitHub issue #29).
- `jnwb.vis.plot_wavemap(result, waveforms)` draws a `WaveMAPResult`: the 2-d embedding colored by cluster beside each cluster's mean normalized waveform; `layout` and `height_mm` are keyword-only. Each cluster gets its own color, from the smallest palette that holds them all, up to 24. It refuses more clusters than that, an empty result, and labels, waveforms or an embedding of different lengths with `ValueError`. Tutorial 10 runs it on the DANDI 000253 excerpt, which now carries the source's mean waveforms; the source labels them volts, and the values read as microvolts.
- Four published unit measures, each in the form AllenInstitute `ecephys_spike_sorting` implements (at `919992748a53`): `jnwb.waveform_halfwidth`, `jnwb.repolarization_slope` and `jnwb.waveform_spread` from its waveform metrics (Jia et al. 2019), and `jnwb.amplitude_cutoff` from its quality metrics, after Hill et al. (2011). Each agrees with Allen's function on synthetic units to 1e-12 relative or better, Allen's time scaling and its exclusion of channel 0 from the spread included; jnwb takes the peak channel from the mean waveform where Allen takes it from the Kilosort template, and refuses a flat or NaN waveform where Allen returns NaN.
- `jnwb.check_waveform_blocks` reports, per unit, whether its index-sliced `waveform_mean` block is owned, unowned, or unknown against the stored `amplitude`, so blocks stored out of unit order are detected instead of read silently wrong. It repairs and reassigns nothing (GitHub issue #27).
- `jnwb.check_waveform_blocks` also reads the dense layout: a `waveform_mean` of shape `(units, samples, channels)` with no `waveform_mean_index`, in NWB schema order. Each unit gets the same owned, unowned or unknown verdict against its `amplitude`; ragged files give the same results as before.
- `wavemap_resolution_sweep` takes `metric=`, the UMAP input metric `wavemap` takes, default `"euclidean"`; the sweep built every graph with the euclidean metric, so a resolution chosen by the sweep did not apply to a `wavemap` call with another metric. Default calls are unchanged.
- `wavemap_resolution_sweep` returns `units`, the rows each run drew, and `umap_seed` and `louvain_seed` per run, so a sweep run with `rng=None` can be repeated; the scores are unchanged.
- `jnwb.wavemap`, `jnwb.wavemap_resolution_sweep`, `jnwb.align_waveforms`, `jnwb.normalize_waveforms` and `jnwb.WaveMAPResult`: WaveMAP (Lee et al. 2021, eLife 10:e67490) clustering of mean waveforms with Louvain on the UMAP nearest-neighbor graph, with the resolution in the published Markov-time convention (networkx is passed `1 / resolution`). The sweep reports the smallest cluster of each run, so the published rule for choosing the resolution can be applied. The two clustering functions need the new `wavemap` extra (umap-learn, networkx), which CI now installs.

### Changed

- Python 3.15 is supported: it joins the classifiers and the blocking CI matrix on Ubuntu, where h5py builds from source. The Windows 3.15 leg waits for an h5py CPython 3.15 wheel.
- `jrsa(align_mode=...)` is deprecated: it never had an effect, and passing it now emits a `DeprecationWarning`. It will be removed in 0.2.13; alignment is set by `align`. Results are unchanged.
- `phase_slope_index` reads a jackknife spread at or below `4 * n_seg * eps * n_pairs * sqrt(U - 1)`, with `U` the jackknife units (trials or segments), as rounding and reports `sd` and `z` as NaN and the lead p as None; before 0.2.10 the bound was `8 * n_seg * eps * n_pairs`, which left out the jackknife's `sqrt(U - 1)`. The bound is lower for 3 or 4 units, unchanged for 5, and higher from 6, so `sd`, `z` and p change only for a spread between the two bounds, at rounding level. The change shipped in 0.2.10 and its section did not list it.

### Fixed

- `StatisticalAnalysis.exploratory_compare` reads `pval` NaN for the Mann-Whitney test of two unpaired groups that share one constant value, on every supported scipy: scipy 1.17, the declared floor, returned 1.0 and 1.18 returns NaN. The statistic is unchanged.
- `normalize_waveforms` returns NaN for every row whose samples are all equal, as its docstring said; the mean subtraction left rounding residue that was scaled to a row of +-1, for 604 of 1001 constant 82-sample rows drawn from [-5, 5]. With `subtract_mean=False` only a row of zeros reads NaN, as before.
- `jnwb.inspect` no longer raises `TypeError` on an interval table holding a non-float column: a compound row, a string and any other scalar dtype are sampled as stored, while a float NaN still reads as `None`. A nonnumeric column used to make the whole file unreadable (GitHub issue #28).
- `plot_unit_waveforms(channels="peak")` draws the peak channel that `waveform_features` reports, the channel of largest maximum minus minimum. It drew the channel of largest absolute deflection, so on a template where the two rules differ, the drawn and the reported peak channel could differ. The reported features are unchanged.
- `PlotlyPublicationCanvas.save_and_seal` validates the argument object before anything renders, renders the SVG and PNG in one kaleido session and writes the argument sidecar last, so a failed export raises and seals nothing; files from an earlier call at the same paths are removed first, and each export must read as its format (PNG signature, `<svg`, `<html`). A browser shutdown that times out after both images are written emits a `RuntimeWarning` and keeps them.
- `plot_sorted_heatmap` refuses a `colorbar_title` that is blank or names `value_unit`, as `jnwb.vis.plot_csd` already does. Before, a title that named the unit doubled it on the colorbar, and a blank title was accepted. Pass the quantity alone, for example `colorbar_title="Rate"`; `None`, the default, still labels the colorbar with `value_unit` alone.
- `plot_sorted_heatmap` raises `ValueError` when `category_labels` is given, naming the argument. Before, the labels were accepted and never drawn. Pass `None`, the default, to draw as before.
- `visual_qc.plot_unit_quality_distribution` raises `ValueError`, naming the column, when its stability flag (`stable_plus`, else `is_stable`) holds a value that is not a boolean. It used to coerce with `astype(bool)`, so a text flag such as `"no"` drew every unit as Stable. Real booleans (numpy, Python or pandas `boolean`) plot as before. Numeric flags raise too, including 0.0/1.0 floats such as a flag column read from CSV with missing values; convert them with `.astype("boolean")` first.
- `apply_tight_auto_axis` floors the y lower limit at 0 only when every plotted value is non-negative. Before, a line with a minimum of -5 was drawn below the axes; the lower limit now sits one margin below the minimum. Non-negative data keeps the floor at 0.
- `apply_tight_auto_axis` accepts a line whose y data was set from a list with `set_ydata`; it raised `TypeError` before.
- `jnwb.vis.plot_csd` refuses a `colorbar_title` that names `value_unit` (the colorbar read "CSD (A/m³) (A/m³)"). Pass the quantity alone, for example `colorbar_title="CSD"`. A blank title, including `""`, now raises too; `None` still labels the colorbar with `value_unit` alone.
- `jnwb.vis.plot_csd` depth hover names `depth_unit` after the depth value.
- `jnwb.vis.plot_spectrolaminar_map` refuses `+inf` and `-inf` in `rel_power`, which were drawn as gaps. NaN is still drawn as a gap.
- `jnwb.vis.plot_spectrolaminar_map` raises a `ValueError` naming `rel_power` when it is empty; with the default `log_freq=True` numpy raised a reduction error.
- `jnwb.check_waveform_blocks` raises `ValueError` naming a unit mismatch when the median ratio of stored `amplitude` to largest block peak-to-peak is 1000 or more, or 1/1000 or less; it used to report every unit unowned in that case. A 2-D dense `waveform_mean` is still refused, now with a message that names the electrodes axis. Files whose units agree keep their results.

## [0.2.10] - 2026-10-07

### Breaking

- `directed_network` gives each pair its own child seed when `rng` (or `seed`) is an int, the estimators' default 0 included, drawn in pair order from `default_rng(rng)`; it passed the int to every pair unchanged, so every pair drew the same surrogate stream. Surrogate p-values from an int or default seed change. A `Generator` gives the same per-pair seeds as before, and `None` still lets each pair draw fresh entropy. The new `pair_seeds` key records the seed each pair ran with.
- `jrsa(window=...)` without `adim` now cuts the observations of `rsa`, `cka`, `rv`, `hsic`, `distance_correlation` and `procrustes` (axis 0, the axis `lag` and the null act on) instead of their features (the last axis). Results of such calls change. Pass `adim=-1` to window the features as before; the paired metrics are unchanged.
- `spike_count_correlation` raises `ValueError` for a window of fewer than 3 bins, naming the bin count and the minimum of 3. With 2 bins every pairwise Pearson r is +1 or -1, so `mean_r` measured nothing; there is no old behaviour to keep, so widen `window_s` or narrow `bin_ms` to reach 3 bins.
- **`compute_population_trajectory`'s `explained_variance` (breaking).** Deprecated in 0.2.7, it was one float, the fraction of variance the kept components explain together, `np.nansum(explained_variance_ratio)`. It is now an array `(n_components,)`, each component's variance `S**2 / (n_samples - 1)`: the values of `explained_variance_per_component`, scikit-learn's `explained_variance_`, as in `PopulationAnalyzer.population_trajectory`. Reading it no longer warns, and the result is a plain `dict`. For the old value read `np.nansum(res['explained_variance_ratio'])`.

### Added

- `aperiodic_fit(..., robust=True)`, keyword-only and False by default: FOOOF's robust aperiodic fit (`FOOOF._robust_ap_fit`). After the first fit it refits only the bins whose residual above that fit, clipped at 0, is at or below its 0.025th percentile, so a peak inside `freq_range` biases `exponent` less (a 10 Hz peak on a 1/f^2 spectrum gives 2.16 by default and 2.02 with it). It detects and subtracts no peak; `r_squared` is over the kept bins, and fewer than 4 kept bins reject the fit. The default fit is unchanged.
- `directed_network(..., conditional=True)` conditions each Granger pair on every other node through `Z` (Geweke 1984), so an indirect path or a common driver among the recorded nodes no longer shows as a direct edge. Only `method='granger'` conditions; PSI, transfer entropy and spectral Granger stay pairwise and raise `ValueError` for `conditional=True`. The result records `conditional`.
- `curate_and_label` takes `max_interpolate_run`, `min_contacts`, `min_edge_contacts` and `nperseg`, and `detect_bad_channels` takes `nperseg`; each default is the value used before, so default results are unchanged. `LaminarCurationResult.xflip` holds the `XFlipResult`, `xflip_distance_um` is NaN when that fit is rejected, and `parameters` records `fs`, `rng` and `xflip_surrogate_seed_entropy`. A band that does not end below `fs / 2` is refused by name, so `fs` of 300 Hz or less needs narrower bands.
- `jnwb.laminar_curation`: `curate_and_label(lfp, fs, *, pitch_um, ...)` curates a laminar LFP recording and labels every contact `"superficial"`, `"input"`, `"deep"`, `"WM"`, `"outside_cortex"` or `"na"`, returning a `LaminarCurationResult` with a grade (`"A"` to `"D"`, `"F"`) from the stability of the anchor across blocks of epochs and from spectral consistency. Its parts are public: `detect_bad_channels`, `interpolate_channel_runs`, `evoked_csd_sink` and `fuse_laminar_anchors`. Every width is in micrometers and every threshold is a parameter; the defaults are working values from 25 and 40 um probes, not published values. xFLIP and the evoked CSD are reported as distances to the anchor and never move it, a shaft with more than one spectral crossing is reported and not split, and grade `"F"` labels every contact `"na"`.
- `jnwb.paths.layer_masks_path(subdir=...)`: the folder under the outputs directory that holds `layer_masks.json`. The default, `publication_visual_review/area_layer_tfr`, is the path it always returned.
- `check_ragged_indices(path, *, table="units", probe_starts=None, probe_column=None)`: read-only check of every `<column>_index` of an NWB table against the HDMF `VectorIndex` rules, returning a `RaggedIndexReport` of `RaggedIndexCheck` rows with the flags `monotonic`, `nonnegative`, `ends_at_data_len` (an empty index over empty data passes), `length_fits` and `offset_bug` (the multi-probe defect in which later probes' indices are offset by the first index element instead of the running total), plus ragged columns missing from `colnames`.
- `repair_ragged_index(path, column, *, ..., dry_run=True, output_path=None, in_place=False, backup_path=None)`: corrects one index only when the old index equals that defect's formula and the corrected index fits the dtype, raising `RaggedIndexRepairRefused` otherwise. A dry run by default; to write, `output_path` creates a new file, or `in_place=True` with `backup_path` replaces the input. Either way the index is written to a copy that is re-read and checked before an atomic `os.replace`, `written` is True only after that check, and any failure leaves the input byte-identical.
- A docs page, "Repairing NWB files", on ragged-index defects, schema consistency and the validation stack, and an errors-page section listing every message of the two functions.
- `validate_nwb(path, *, layers=None, dandi_ignore=("DANDI.NO_DANDISET_FOUND",), max_messages=50)`: validates one NWB file in six layers (`read`, `pynwb_schema`, `pynwb_core`, `integrity`, `nwbinspector`, `dandi`) and returns an `NWBValidationReport` whose `ok`, `complete` and `dandi_ready` say whether any layer failed, any was skipped, and whether the `read`, both `pynwb` and the `dandi` layers ran and passed. `pynwb_core` validates against the core namespace of the installed pynwb, so a file is checked against the newest schema that release knows. The NWB Inspector and DANDI layers need the `validate` extra and are reported skipped, never passed, without it. Both layers were exercised with nwbinspector 0.7.2 and dandi 0.81.0 only; the older releases the extra allows are untested.

### Changed

- `jnwb.bilinear.BilinearLogisticRegression` fits one model for two classes, and `predict_proba` returns its own probability, sigmoid(D). It was the softmax of two mirrored one-vs-rest models, about sigmoid(2 D) and overconfident: on held-out simulated trials its 0.8 to 0.9 bin predicted 0.85 where 0.65 was observed, and the count-weighted gap between predicted and observed frequency falls from 0.085-0.19 to 0.02-0.09 across ten simulated populations. Two-class labels and decision values are unchanged (the mirrored models are negations of each other; they agreed to 1e-13 on six simulations), and `n_parameters()` counts the one model, half its old value. Strong regularisation or class weights can still leave the probabilities less calibrated, as the docstring says. With three or more classes nothing changes.
- `StatisticalAnalysis.bootstrap_ci` draws its resamples in blocks and, for the default `np.mean`, takes their means in one call: 8.9 times faster at 200 values and 10,000 resamples. The random stream is unchanged: a seed or `Generator` gives the same resamples, the same result and the same final `Generator` state as before.
- `cross_area_coherence(rng=<Generator>)` draws one child seed from the `Generator`, runs the surrogate shifts on it and records it in `surrogate_seed_entropy`, which was `None`; passing it back as `rng` reproduces the p-values. For a `Generator` input the p-values therefore change, and the caller's stream advances by 1 draw instead of `n_surrogates`. An `int` seed, `None` and the default are unchanged.
- `StatisticalAnalysis.confirmatory_compare` returns `correction: "bh"`, the Benjamini-Hochberg step that produced `q_parametric` and `q_nonparametric`; it returned `"none"` beside those q-values. The `pval` keys stay raw, and the `exploratory_*` results keep `correction: "none"`.
- `directed_network(fdr=True)` warns when no pair returned a p-value (PSI with `jackknife=False`, TE with `n_surrogates=0`) and records `fdr_requested_but_no_pair_has_a_p_value` in `warnings`; the all-NaN `q_matrix` came back silently.
- `jrsa(..., metric='phase_slope')` no longer warns "pass 3 or more trials" on every call. The metric ravels its input to one series, so a caller had no trials to add; `phase_slope_index` called directly still warns. No value changes.
- `fano_factor`, `compute_response_metrics`, `raster_psth`, `UnitAnalyzer.psth` and `UnitAnalyzer.raster` select a spike by its time minus the onset, as `bin_spikes` does, instead of comparing it with the onset added to each window edge. The two round differently for a spike within an ulp of an edge: with onset 0.03 s, a spike at 0.3 s is exactly 0.27 s after it and is now counted in a window starting at 0.27 s, where 0.03 + 0.27 rounded above 0.3. Counts, and a `compute_response_metrics` latency, change only for such edge spikes. `UnitAnalyzer.raster` now also accepts spike times and onsets as lists, which it refused with a `TypeError` before.
- `PopulationAnalyzer.population_trajectory` on centred data with exactly zero total variance returns NaN `components` and a NaN `projection`, as it already returned NaN variances. It returned the identity matrix, which the decomposition of all-zero data yields and no property of the data determines, and a zero projection on it. Centring a constant can leave rounding residue (a constant 0.1 does), which counts as variance. `compute_population_trajectory` likewise returns a NaN `trajectory` when the z-scored data have exactly zero total variance, as for a population of constant units; it returned zeros. Results for data with variance are unchanged.
- `phase_slope_index(nperseg=None)` shortens the default segment from `n_times // 4` until the trials hold at least 20 Welch segments, down to 16 samples. One 2000-sample trial now gets `nperseg` 190 (20 segments) instead of 500 (7), so its values, z and p change; records whose default already left 20 segments, such as 10 trials of 400 samples, are unchanged. Under zero-lag mixing the lead p over 5 to 100 Hz rejects at 0.057 (4000 pairs); a 5-sample lead is detected in every pair, against 0.59 before.
- `phase_slope_index` jackknife leaves out one trial when there are three or more trials, as Nolte et al. leave out one epoch, and one Welch segment below that, now with a `RuntimeWarning`; `params['jackknife_unit']` records which. With three or more trials `sd`, `z` and the lead p change, and the t test has one degree of freedom fewer than the trials. Under zero-lag mixing over 5 to 100 Hz the lead p rejects at 0.040 to 0.059 on 3 to 30 trials (2000 pairs), against 0.059 to 0.068 leaving out segments.
- `UnitAnalyzer.quality_metrics` counts a refractory violation by the rule of `refractory_contamination`: an inter-spike interval within 1 ns of `refractory_ms` counts as equal to it, where it was a violation. Spikes at 0, 0.002 + 5e-10, 1 and 1.002 - 5e-10 s at `refractory_ms=2` gave `refr_violations_pct` 33.3 and now give 0. Only intervals within 1 ns of the period change. The docstring now states that the Fano factor's 1-s windows are the whole seconds from the first spike, so spikes after the last whole second are not counted.
- `vflip`, `vflip_from_lfp` and `label_layers` raise `ValueError` when the declared `depth_axis` is not monotone along the shaft, as the lateral column of a staggered shaft is not. Only the two end contacts were compared, so on a staggered shaft with an even number of contacts the lateral column was accepted as depth.
- `xflip(rng=<Generator>)` draws one child seed from the `Generator`, runs the surrogates on it and records it in `surrogate_seed_entropy`, which was `None`; passing it back as `rng` reproduces the p-values. For a `Generator` input the p-values therefore change, and the caller's stream advances by 1 draw instead of the surrogates' draws. An `int` seed, `None` and the default are unchanged.
- `zflip` draws surrogates for the adjacent pairs a constant or linear-in-time contact does not touch, so those pairs can be identifiable and report a delay. One such contact used to skip the surrogates for the whole shaft and left every pair unidentifiable. `accepted`, `p_value` and `mean_wpli` are unchanged: the recording is still rejected, because the pairs touching the flat contact have no wPLI. `surrogate_seed_entropy` is now recorded for such a recording.
- `zflip(rng=<Generator>)` draws one child seed from the `Generator`, runs the surrogates on it and records it in `surrogate_seed_entropy`, which was `None`; passing it back as `rng` reproduces the p-values. For a `Generator` input the p-values therefore change, and the caller's stream advances by 1 draw instead of the surrogates' draws. An `int` seed, `None` and the default are unchanged.
- `zflip` flags a contact as linear in time when the rms of its second difference is at most 4 eps of its largest magnitude. The rule was the rms residual of a fitted line at most 1000 eps, which a ramp built by cumulative summation exceeded at 1e5 samples (about 3400 eps), so such a contact was measured and could give a delay. The new rule flags every ramp measured (largest 1.0 eps, up to 1e5 samples; 2.2 eps with 1-ulp noise per sample) and keeps a unit-SD signal on a larger offset than before: white noise to about 2.8e15 rather than about 4.5e12.
- `parse_probe_areas` keeps a slash followed by one lowercase letter in the label before it when that label ends in a digit and a lowercase letter, the sublayer alternation of `VISp6a/b`: `"VISp6a/b"` gives `('VISp6a/b',)`, where it gave the areas `('VISp6a', 'b')`, so `map_peak_channel_to_area` reports such a location as one area. The rule reads the characters only; `"VISp6a/bc"` still splits.
- A Laminar Depth page calls `vflip`, `label_layers`, `xflip` and `zflip` once each on synthetic data, and states how `vflip` differs from the published FLIP and vFLIP whose name it shares; the `vflip` docstring states it too.

### Removed

- `jnwb.artifact_repair.REWARD_WINDOW_MS`, a module constant outside `jnwb.__all__` that no function read: `repair_lfp_trials` takes the window as `exclude_window_ms` (or `reward_window_ms`), which defaults to `None`. Pass `exclude_window_ms=(4000.0, 4300.0)` for the window it held.
- **A `relative_power` baseline with fewer dimensions than `power` (breaking).** Deprecated in 0.2.7, such a baseline other than a scalar was broadcast along `power`'s trailing axes with a `FutureWarning`, so a `(n_freqs,)` baseline against `(n_freqs, n_times)` power divided along time. It raises `ValueError`, as in `aggregate_to_db` and `TFRAccumulator.add_trial`; pass `baseline[:, None]` for a per-frequency baseline.
- **`spectral_tilt`'s key `exponent` (breaking).** Deprecated in 0.2.7, it returned the signed log-log slope, the opposite sign of `aperiodic_fit`'s `exponent`. Reading it raises `KeyError`; read `slope`, negative for a 1/f decay.

### Fixed

- `cross_area_coherence` returns NaN for the coherence spectrum, every band coherence and p-value, and the peak, when either trace is constant. Mean removal left rounding residue that the ratio turned into a coherence: about 0.05 per band on the CPU and 0.0 on CUDA, each with a p-value.
- A linearly detrended trial or `jrsa` row that is a straight line is now exactly zero, so `granger` reports it as a degenerate residual variance (NaN) and `jrsa` with `standardize=True` returns NaN, where both read the fit's round-off (1e-15 to 1e-11) as signal. The bound is `4 * n * eps * max|x|` per slice. `transfer_entropy` p-values count a surrogate as a tie within the round-off of the four entropies each value cancels (`4 * n_cells * eps * max(1, sum of entropies)`), where the net p used `100 * eps * (|TE_xy| + |TE_yx|)`.
- `JRSAResult.save` writes every field in every format; nothing it wrote before is removed. `fmt="csv"` adds the arrays (`value`, `statistic`, `effect`, `p`, `q`, `df`, `ci`, `null_distribution`, `aligned_x1`, `aligned_x2`): a 0-d array as a `field,value` row, a 1-D array as one `name[:]` row, a larger array as a `name.shape` row followed by one `name[i]` row per index of its leading axes; it also adds a `jnwb_csv_format,2` row, and writes tuple, list and dict cells (`axes`, `labels`, `parameters`, `execution`) as JSON instead of Python text. `fmt="npz"` adds `metric`, `axes`, `aligned_axes`, `labels`, `parameters` and `execution`, with its `seed`, as one JSON string under `fields_json`, and stores a `value` that is a NumPy scalar. `fmt="json"` writes NumPy integer scalars as numbers instead of strings.
- `JRSAResult.plot` centres its diverging colormap on 0 (symmetric `vmin` and `vmax`) when a 2-D value has both signs, and passes `vmin` and `vmax` given by the caller to the image.
- `nested_cv_linear_svm` refuses more than two classes in `labels` by name; scikit-learn raised an error naming `multi_class`, an argument it does not take, after every fold had been fitted.
- `layer_masks_path` refuses an empty, absolute or `..`-containing `subdir`; the last two resolved outside the outputs directory.
- A renamed result key written with `d |= {old: value}` writes the current key with a `DeprecationWarning`, as `update` does, and `pop` of a renamed key whose current key is gone returns the default or raises `KeyError` for the key asked for.
- The CPU fallback warning for `device="cuda"` gives the library-conflict advice only for a library that failed to load; another `OSError`, such as a `PermissionError`, is reported without it.
- `causal_exp_smooth` raises `ValueError` naming `tau_ms` when it is not finite and positive. `tau_ms=0` returned an all-NaN trace with a `RuntimeWarning`.
- `build_permutation_plan` with `groups=None` raises a `TypeError` that names `groups`, where it raised `'NoneType' object is not iterable`.
- `UnitAnalyzer.psth` refuses a reversed or empty `window_ms` with a message saying which; a reversed window read "Use , or a bin width that divides the span". The refusal of a window that is not a whole number of bins prints windows with every digit they need, so a refused window at 3e12 ms and its suggested replacements no longer print alike.
- `jnwb.nam.train_nam` leaves torch's global random state as it found it; it seeded it with `seed`. The trained model is unchanged for the same `seed`.
- `fit_exponential_onset` refuses a constant `rate` by name. Every onset time fits a flat trace equally well, and it returned the upper `t0` bound, an amplitude of 1e-6 and `r2` NaN as a fit. It also names `t_ms` and `rate` when they are not 1-D of one length, where SciPy and NumPy raised about `f0` or broadcasting.
- `PopulationAnalyzer.population_trajectory` refuses an `X` that is not 2-D by name; a 1-D `X` raised NumPy's `LinAlgError`. Its device warnings name `PopulationAnalyzer.population_trajectory` rather than `population_trajectory`.
- `UnitAnalyzer.psth` and `build_time_resolved_matrix` refuse a `bin_size_ms` of 0, below 0 or not finite by name; 0 raised `ZeroDivisionError`.
- `compute_population_trajectory` reports `device_used` (`'cpu'`) for an area with no units, as it does for every other result.
- When PyTorch or CuPy fails to load its libraries, a `device='cuda'` request warns with the loader's error and names the likely cause, a CUDA library another package loaded first in the process (a DLL conflict on Windows). It said no usable CUDA device was found.
- `StatisticalAnalysis.permutation_test` returns `pval` NaN and `significant` False when the pooled samples are not finite once centred on their mean, as when their sum overflows. `x = [1e308, 1.7e308, 1e308]` against `y = [-1e308, -1.7e308, -1.5e308]` returned `significant` True at the p floor, `1 / (n_permutations + 1)` (0.005 at 199 permutations, about 0.0002 at the default 5000), beside a NaN `observed_difference`.
- The one-test note in `multiple_comparison` of `StatisticalAnalysis.correlate` names `method=`, the argument `correlate` takes; it said `test=`.
- `compute_psd` and `compute_multitaper_psd` return an exactly zero PSD for a trace constant along the time axis, where mean removal left rounding residue (about 1e-33 to 1e-23). Every other trace's PSD is unchanged to the bit.
- `RenamedKeyDict.setdefault` on a key that is changing now emits the `FutureWarning` that `get` and `[]` emit, and `whole_bin_count` with an infinite window bound raises `ValueError` where it raised `OverflowError`.
- `setdefault` on a result dict with a renamed key reads the current key: `setdefault('old', 99)` on a dict holding `new` returns the value of `new` with the `DeprecationWarning` that reading `old` gives, and inserts nothing. It returned 99 and inserted a key `old` beside `new`.
- Writes to a result dict with a renamed key follow the old name to the current key, with the `DeprecationWarning` that reading the old name gives: `d['old'] = v` and `d.update({'old': v})` set `new`, where they inserted a key `old` beside it, and `d.pop('old')` removes and returns `new`, where it raised `KeyError`.
- `repair_ragged_index` claims a new `output_path` exclusively before moving the verified copy onto it, so a file created there after the existence check is refused instead of overwritten; a dry run with `in_place=True` no longer needs or checks `backup_path`.
- `jrsa(metric='cka')` and `metric='rv'` return NaN for a constant pattern, where rounding residue gave about 1e-33.
- `rdm` refuses a constant condition under the correlation distance whatever its value and names it; a constant row of 0.1 gave finite distances where 0.3 raised. `jrsa(metric='rsa')` returns NaN there.
- `jrsa(align=...)` raises for an unrecognized value when the lengths already agree; it ran unchecked. An interpolating `align` raises `ImportError` without SciPy instead of downsampling under the requested label.
- `binary_occupancy_mutual_information` and `spike_count_mutual_information` name themselves in their errors, which named `spike_mutual_information`.
- A hand-built `ComplexTFR` raises `ValueError` for a `device` other than `'cpu'`, `'cuda'` or `'metal'`; any string was accepted as the record of what computed `z`. `complex_tfr` always set a valid one.
- `aggregate_to_db(how="mean_of_ratios")` refuses `TFRAccumulator` trial-mean power at any depth of list or tuple nesting and inside a memoryview held in a list, such as `[[P[0]], [P[1]]]`; it looked one level deep.
- `vflip` reports `support_score` as the logarithm of its support metric without a floor, and `-inf` when the metric is zero. It was `log(max(1e-12, metric))`, so every metric below `1e-12` read as -27.63, and a caller `min_support_score` at or below that accepted a fit with no support. The default threshold, 3.75, rejected those fits before and after.
- A z-scored slice that holds inf or -inf and is not constant is NaN throughout at the z-score step, wherever an inf reaches it (visibly `jrsa(standardize=True)`): `[1, inf, 2]` gave `[-inf, nan, -inf]`, its NaN standard deviation having been replaced by 1.
- `compress_fp32` and `jnwb.compression.convert` refuse a regular `timestamps` array beside a `starting_time` that has no `rate` attribute with a `ValueError` naming both, before anything is written. They raised a `TypeError` from arithmetic on the missing rate and left a temporary file in the output directory. An irregular array beside such a `starting_time` still converts.
- `compress_fp32` finds a `timestamps` array under every hard-link name. An array whose first name was another hard link was not listed in `timestamps_kept_linked`, and `select=` cast it; it is now kept at its source dtype, listed, and refused in `select=`.
- `compress_fp32(select=...)` refuses an irregular `timestamps` array that a cast would leave reading differently under another name: one with a second hard link, one named through a soft link, or one that a top-level soft link opens, directly or through a group, when another link also opens it. The selected name was cast to float32 while the other name kept the float64 sample times. Selecting the target of a soft link elsewhere in the file still casts it, both names then read the same float32 values, and the result lists it in `cast_paths` only, where it was also listed in `timestamps_kept_linked`.
- `get_all_units_metadata(filter_quality=True)` on a file whose units table has no `quality` column emits the `RuntimeWarning` given for a `quality` column with no usable value and excludes that file's units. It raised `KeyError`, which the default `on_read_error="skip"` logged as a failed read, so a call on that file alone raised `RuntimeError`.
- `unit_census_report` with the default grouping warns when the frame lacks `session_id`, `area` or `depth_class` and groups by the remaining default columns, as an explicit `group_by` already warned; it dropped them silently. A frame with `layer` and no `depth_class` keeps its one warning.
- `enrich_units_dataframe` warns when `units_df` has no `peak_channel_id` beside a non-empty electrodes table and it fills `area`, `depth_class` or `group_name` on every row (None, or `'Unknown'` for `depth_class`); it filled them silently.

## [0.2.9] - 2026-10-05

### Breaking

- `classify_unit_quality` raises `ValueError` for empty `thresholds`, which passed every unit as `'Good'`, and for a NaN or infinite threshold, which passed or failed every unit alike; a `None`, boolean or non-numeric threshold raises `TypeError` naming it. Any real number is still a threshold, including a 0-d array, a `Fraction` and a `Decimal`, compared at its exact value as 0.2.8 compared a `Fraction` or `Decimal`. A JAX array cut-off of `classify_unit_quality` or `assign_quality_tier` is now compared at its exact value too, where 0.2.8 compared in JAX's float32 and rounded each unit's value to float32, so a value within float32 rounding of the cut-off can change verdict. A cut-off too large for a float, such as `Fraction(10**400)`, raises `ValueError` naming it, as an infinite one does.
- `audit_units`, `assign_quality_tier` and `enrich_units_dataframe` (and `get_all_units_metadata` through it) raise `ValueError` for a NaN or infinite cut-off (`quality_threshold`, `snr_threshold`, `presence_threshold`, `stable_threshold`) and for an empty `stable_labels`, which counted every unit, none, or no label silently; a `None` or boolean cut-off raises `TypeError`.
- `classify_unit_quality`, `audit_units`, `get_snr_analysis` and `enrich_units_dataframe` raise `ValueError` naming a column that occurs more than once in the units table when they read it: a threshold column; `spike_times`, `quality`, `snr` or `firing_rate` in `audit_units`; `snr`, and `session_id` with `detail=True`, in `get_snr_analysis`; `unit_id`, `quality`, `snr`, `firing_rate` and `waveform_duration`, `cluster_id` when there is no `unit_id`, and `peak_channel_id` when electrodes are given, in `enrich_units_dataframe`. 0.2.8 raised an unnamed `TypeError`, `AttributeError` or `ValueError` for each of these, except a repeated `spike_times`, for which `audit_units` counted the repeated column labels instead of the units. A repeated column the function does not read is left alone.
- `assign_quality_tier` raises `ValueError` for a numpy masked array of presence or SNR with a masked entry, which 0.2.8 read as passing; pass `values.filled(np.nan)` to read it as missing. It also raises `ValueError` when a presence or SNR Series carries labels `quality` lacks and `quality` has pandas' default `RangeIndex(0, n)`, which pandas gives a filter followed by `reset_index`, `head()` and `iloc[:k]` alike; those labels may be positions rather than unit labels, so aligning could pair the wrong units. Pass presence and SNR selected the same way as `quality`. The frame `get_all_units_metadata` returns has this index, so a `head()` of it against full-table presence now raises. Named unit labels still align as in 0.2.8.
- `jnwb.metadata.compare_old_new_criteria` raises `ValueError` naming the column for a class that is not `True`, `False`, 1 or 0, such as the strings `"False"` and `"no"`, which counted as included. It also raises `ValueError` when `new_df` has a column named `old_screened` or `transition`, which its output overwrote silently, as when comparing a frame it returned.
- `plot_unit_waveforms` raises `ValueError` naming the unit for a numpy masked array with a masked entry, whose masked samples were averaged into the template; pass `waveform.filled(np.nan)` to leave them out.
- `jnwb.metadata.compare_old_new_criteria` requires `new_key` and `old_key`; their defaults named one downstream corpus's columns. It raises `ValueError` when a key occurs twice in either frame, where the merge duplicated the unit with conflicting transitions.
- `plot_unit_waveforms` raises `KeyError` for a unit with no waveform instead of drawing an empty panel, and `ValueError` for a 2-D array with `channels=None`, whose rows may be spikes or channels: pass `channels="peak"` or `"all"` for a `(n_channels, n_samples)` template, or reshape single-channel spikes to `(n_spikes, 1, n_samples)`.
- `assign_quality_tier` raises `ValueError` for a scalar `trial_presence_fraction` or `snr`, which used to be broadcast to every unit; pass one value per unit.

### Added

- `jnwb.inspect` reports each column's stored NWB `description` under a new `description` key
  in every column record of `interval_tables`, `electrodes` and `units`, from a path and from an
  in-memory `NWBFile` alike. A description stored empty reads `""`; a column that stores none,
  such as `id`, reads `None`. No existing key changes.
- The unit-quality plots of `jnwb.visual_qc` take keyword-only display arguments, each defaulting to the value drawn before: `plot_unit_quality_distribution(..., snr_threshold=, quality_threshold=, duration_unit=)`, `plot_noise_vs_signal(..., duration_unit=)`, `plot_unit_waveforms(..., voltage_unit=)` and `compare_session_quality(..., snr_good=, snr_fair=, rate_good=, rate_fair=, rate_threshold=)`. The guide lines and colour cut-offs have no published source; pass the thresholds your screen used. The unit arguments label the axes of values drawn as given (microseconds and microvolts by default), so pass the unit of your data.
- Unit quality measures in `jnwb.unit_quality`, each for one sorted unit:
  `waveform_features(waveform, fs)` gives the peak channel, amplitude, duration (ms, from the
  larger extremum to the opposite one after it), peak-trough ratio and polarity of a mean waveform `(n_channels, n_samples)`;
  `waveform_snr(spike_waveforms)` the amplitude over twice the residual standard deviation;
  `presence_ratio(spike_times, blocks)` the fraction of caller-given blocks holding a spike;
  `isi_cv(spike_times)` the coefficient of variation of the inter-spike intervals, with the
  unbiased (`ddof=1`) standard deviation; and
  `refractory_contamination(spike_times, *, duration_s, refractory_ms, censored_ms)` the
  fraction of contaminating spikes by the estimate of Hill et al. (2011), the refractory and
  censored periods required. Each cites its published definition in `docs/references.md`. `waveform_flatness` and
  `spatial_derivative_sharpness` have no published source and take a required `threshold`.
  Undefined input is NaN or raises `ValueError` naming the reason, never 0.

### Changed

- `jnwb.granger` and `jnwb.granger_causality` raise `ImportError` when `statsmodels`, a
  declared dependency, cannot be imported, where their diagnostics read
  `stationarity_not_tested` and the result was returned. The stationarity p-value is still NaN,
  with that warning, when the Dickey-Fuller fit cannot run on the series (`LinAlgError`,
  `ValueError`, or `FloatingPointError` under a caller's `np.errstate(all="raise")`, from the
  fit); any other error from the fit now propagates instead of reading as NaN.
- `UnitAnalyzer.quality_metrics` gives no single-unit verdict on undefined input, and
  `is_good_single_unit` is now a Python `bool` or `None`, where it was a NumPy or Python bool.
  A train of 0 or 1 spikes read `refr_violations_pct` 0.0 and `is_good_single_unit` True; the
  rate is now NaN. The Fano factor is NaN with fewer than two whole 1-s windows, where one
  window read 0.0. `is_good_single_unit` is `None` when either value is NaN; a NaN Fano factor
  used to pass. The 2 ms refractory period and the 5 % and Fano-2 cut-offs are the keyword
  arguments `refractory_ms`, `max_violation_pct` and `max_fano`, with those values as
  defaults; they are conventions with no cited source, and a cut-off that is not finite and
  positive raises `ValueError` naming it.
- `UnitAnalyzer.quality_metrics` computes its Fano factor by the rule of `jnwb.fano_factor`,
  the unbiased (`ddof=1`) variance over the mean, where it used the population variance
  (`ddof=0`). Over `n` windows the value grows by `n / (n - 1)`: at two windows with counts 1
  and 9 it goes from 16/5 to 32/5. A verdict near `max_fano` can change from good to not good.
- `UnitAnalyzer.quality_metrics` computes `cv_isi` by the rule of `jnwb.isi_cv`, the unbiased
  (`ddof=1`) standard deviation of the inter-spike intervals over their mean, where it used
  `ddof=0`. For `n` intervals the value is `sqrt(n / (n - 1))` times what 0.2.8 reported:
  `sqrt(2)` larger at two intervals. No other key changes.
- `assign_quality_tier` reads a single-unit candidate by the `is_stable` rule of `enrich_units_dataframe`, through the same code, with new keyword-only `stable_threshold=` (default 1.0) and `stable_labels=` (default `("good", "sua", "single", "stable", "clean")`), and gives `'mua'` only to a unit declared so, as code 0 or the label `'mua'`. Tiers that change on valid input: quality 2 and the labels `'good'` and `'sua'` go from `'unstable'` to `'stable'` or `'unstable'` by presence and SNR; quality 0.5 and -1 and every other label, such as `'noise'` and `'unsorted'`, go from `'unstable'` to `'unknown'`; the label `'mua'` goes from `'unstable'` to `'mua'`. A boolean, date or duration quality is no quality code and reads `'unknown'`, where `False` read `'mua'` and `True` a single unit.

### Fixed

- An infinite quality is no quality code: `assign_quality_tier` gives it `'unknown'` and `enrich_units_dataframe` an `is_stable` of `<NA>` (no `is_stable` column when no quality is usable), where `assign_quality_tier` gave `'unstable'` for both +inf and -inf and `enrich_units_dataframe` gave `True` for +inf and `False` for -inf.
- `jnwb.metadata.compare_old_new_criteria` gives transition `'unknown'` to a unit whose old class is missing, where it read as not screened and gave `'gained'`; a unit with no old row is still not screened. A caller column named `_old_class` no longer collides with the function's working column.
- The docstrings of `audit_units` and `plot_unit_waveforms` state that a NaN in the audit is written by `json.dumps` as non-strict JSON, and that each sample of a waveform template averages only the spikes not NaN there, so its amplitude and peak channel can shift where spikes drop out.
- A torch tensor cut-off raises `TypeError` naming the cut-off, and an integer too large for a float `ValueError`, where each raised an unnamed `TypeError` or `OverflowError`.
- `audit_units` names a unit with no single `unit_id` column by its index label, as "the unit at index label 11", where the message read "unit 11" as though it were the unit id.
- `compare_session_quality` marks a session whose `snr_mean` or `snr_good_rate` is NaN as "unknown" instead of colouring it red as failing, and labels the pass-rate axis with `rate_threshold` instead of a fixed "SNR > 1.0". Its legend names each guide line's value instead of "Good threshold" and "50% target".
- An infinite SNR, presence, firing rate or quality is undefined input, as a NaN is: `classify_unit_quality` flags it `'<metric> undefined'` and classes the unit `'Unknown'`, where +inf passed as `'Good'` and -inf failed; `assign_quality_tier` reads an infinite presence or SNR as missing, so a candidate is `'unstable'`, where +inf made it `'stable'`; `audit_units` and `get_snr_analysis` leave it out of every statistic and count, where it entered `good_count`, `pass_count` and the mean beside a NaN standard deviation; and `get_all_units_metadata(filter_quality=True)` excludes an infinite quality, which passed the filter.
- `classify_unit_quality` no longer passes a unit it cannot judge as `Good`: a missing or non-numeric value (NaN, `None`, a label such as `'mua'`) is flagged `'<metric> undefined'`, a threshold whose column is absent flags `'<metric> absent'`, and such a unit is the new class `'Unknown'` with `is_valid=False`, unless a measured `quality` or `snr` failure makes it `'Poor'`. Under the default thresholds a frame without a `firing_rate` column is now `'Unknown'` throughout.
- `assign_quality_tier` returns `'unknown'` for a missing quality where it returned `'unstable'`, reads a nullable `Int64` or `Float64` quality holding `pd.NA`, and aligns a `trial_presence_fraction` or `snr` Series to `quality` by unit label, raising `ValueError` for a missing or repeated label, or an array of another length, where an unmatched unit read `'unstable'`; labels `quality` lacks are ignored, as in 0.2.8, unless `quality` has the default index `0..n-1`.
- `audit_units` takes keyword-only `quality_threshold=`, `snr_threshold=` (default 1.0) and `stable_labels=` (default `("good",)`) in place of a hard-coded 1.0 and label `'good'`, reports the standard deviation of a single value as NaN rather than 0.0, and names the unit whose `spike_times` entry is not a sequence.
- `enrich_units_dataframe` takes keyword-only `stable_threshold=` and `stable_labels=`, and `get_all_units_metadata` passes both through. A bare string for `stable_labels` raises `TypeError` in every function that takes it. The defaults of these, of `classify_unit_quality`, `get_snr_analysis`, `get_all_units_metadata` and `assign_quality_tier` are documented as conventions with no cited source.
- `jnwb.metadata.compare_old_new_criteria` reports a missing new class as transition `'unknown'` instead of `'gained'`, `'unchanged_excluded'` or an exception.
- `plot_unit_waveforms` takes keyword-only `channels=` (`"peak"` or `"all"`) for `(n_channels, n_samples)` templates and `(n_spikes, n_channels, n_samples)` spikes, which it drew as a channel mean that shrank the peak by the channel count. Spikes are averaged with NaN samples ignored; the peak channel is the one with the largest absolute deflection, all-NaN channels ignored; an empty drawn template or one with no finite sample (all NaN or infinite), or such a channel under `channels="all"`, raises `ValueError` naming the unit.

## [0.2.8] - 2026-10-03

### Added

- `jnwb.compute_psd` takes keyword-only `nperseg=`, the Welch segment length, from 2 to the
  length along `axis`; a longer segment raises `ValueError` where SciPy would shorten it without
  saying so. The default stays `min(n_times, int(fs))`, now floored at 2 samples: below 2 Hz it
  was 0 or 1.
- `jnwb.fleiss_kappa(counts)`: Fleiss' kappa over an `(n_items, n_categories)` table of rater
  counts (Fleiss 1971). A table with every rating in one category is refused, never returned as 0.
- `jnwb.spike_count_correlation(spike_times, window_s, *, bin_ms)`: mean pairwise Pearson r of
  spike counts across the time bins of one window (Cohen and Kohn 2011). A rate change two units
  share raises it, so it is not the trial-based noise correlation. Units whose counts do not vary are excluded and
  listed in `excluded_units`, never scored as r = 0. `bin_ms` has no default.
- `jnwb.fano_factor(spike_times, onsets_s, window_s, *, summary)`: across-trial variance
  (ddof=1) over mean of each unit's window count, summarised by `summary='mean'` or `'median'`
  (Churchland et al. 2010). Units with a zero mean count are excluded and listed.
- `jnwb.network_burst_index(spike_times, window_s, *, bin_ms, threshold_hz, min_duration_ms)`:
  the fraction of spikes inside network bursts found from the pooled population rate (Wagenaar
  et al. 2006). None of the three burst parameters has a default.

### Changed

- Changelog entries are one fragment per change under `changelog.d/`, assembled into
  `CHANGELOG.md` at release by `scripts/assemble_changelog.py`.
- `scripts/release_gate.py` checks `artifacts/state.md` first and runs the test suite last, after
  the build, the installed-package smoke test and the tutorials; `vis` is now an extra the release
  environment must have.
- A `v*` tag push whose commit already passed a `dev` push run skips the test matrix and the
  floors leg, naming that run; the build, the TestPyPI upload and its verification still run.

### Fixed

- `jnwb.vflip_from_lfp` accepts `nperseg` from 6, the shortest segment that gives the 4
  frequency bins `vflip` needs, to `n_times`, and says so when the value came from the
  default. At `fs` below 1 Hz the default was 0 and the error named an argument the caller
  had not passed; a segment of 1 to 5 samples was refused later by a message about `freqs`.
- `jnwb.fit_exponential_onset` called without `t0_bounds_ms` on a trace that ends at or
  before 0 ms names the default lower bound of 0 ms in its error and how to override it.
  The docstring now states that default. Fitted values are unchanged.
- `jnwb.band_power` and `jnwb.harmonic_analysis` raise `ValueError` for a 1-sample trace or
  baseline. They returned a power of 0.0, which reads as a measured absence of power;
  `compute_psd` already refused this input.
- `jnwb.testing.synth_laminar_motif` raises `ValueError` naming `fs` when `fs` leaves the
  gamma or beta peak no pass band (130 Hz or less under the default `gamma_freq`), in place
  of an error from the SciPy filter design.
- `jnwb.cross_modal_comparison` raises `ValueError` for a `bin_ms` that is not positive and
  finite. `bin_ms=0` raised `ZeroDivisionError`.
- `jnwb.directed_network` gives the same Granger results whatever the BLAS thread count and
  `n_jobs`. Its residual sums used a threaded BLAS dot product above about ten thousand samples,
  so results moved by up to 1.8e-9 relative between serial and parallel calls. Against the
  previous serial result the largest change is 1.3e-11 absolute. The same sums serve
  `jnwb.granger` and the Ljung-Box p-value of `jnwb.granger_causality`, which move by as little.

## [0.2.7] - 2026-09-29

### Added

- `jnwb.vflip`, `jnwb.vflip_from_lfp` and `jnwb.label_layers` take keyword-only
  `depth_axis=` (`"x"`, `"y"` or `"z"`, the geometry column that is depth) and `shallow_end=`
  (`"min"` or `"max"`, the end of that column nearest the surface), declared together.
  `"x"`, `"y"` and `"z"` are columns 0, 1 and 2 of `contact_positions`, so `"z"` is `rel_z`
  for a table without `x`/`y`/`z`. With a declaration the fit runs from the shallow contact:
  `crossover_contact`, `low_peak_contact`, `high_peak_contact`, `profile`, the `orientation`
  argument and result, and `crossover_depth_um` are all in that order, so the same probe
  gives one fit, one depth and one labelling whatever order the electrode table lists it in.
  `VFlipResult` records `depth_anchor` (`"shallowest"`, or `"row_order"` without a
  declaration) with the `depth_axis` and `shallow_end` it used. Without a declaration nothing
  changes: depth runs from the first contact of `linear_order`, which follows the table's
  rows. An unknown axis or end, only one of the two, a declaration without a
  `probe_geometry`, an axis whose values at the two end contacts are within 1e-6 um of each
  other, or a `label_layers` declaration that differs from the one the fit was made with
  raises `ValueError`. `ProbeGeometry` is unchanged.
- A declared fit whose motif resolves as `"deep_to_superficial"`, which puts the deep layers
  at the declared shallow end, is rejected with `rejection_reason="declaration_contradicted"`;
  `label_layers` then labels every channel `'na'`. The reason is checked after every other
  acceptance test, so a fit without support reports `"insufficient_support"` and an
  `orientation` argument the peaks disagree with reports `"orientation_mismatch"`. A
  declaration passed with `orientation="deep_to_superficial"` raises `ValueError` before any
  fitting, in `vflip` and `vflip_from_lfp`. Undeclared fits are unaffected.
- `jnwb.preflight(question)` and `jnwb.Preflight`: check a planned analysis before it runs.
  The result's `outcome` is one of `"supported"`, `"request"`, `"failure"` and `"decline"`,
  with a `reason` and, for a request, the `missing` inputs; `to_dict()` is JSON-ready. Checked
  in order: a stated `unsupported_inference` declines; an empty `signals`, `signal_units`,
  `contrast` or `inference_unit`, a blank signal name (named as `signals[<index>]`), or a
  signal without a unit (absent, blank or `None`), requests; a stated `non_identifiable` reports
  a failure; anything else is supported. A unit in `signal_units` that is neither a string nor
  `None` raises `TypeError`.
- `jnwb.Question` gains optional fields, all empty by default so existing constructions are
  unchanged: `signal_units`, `data`, `paradigm`, `axes`, `conditions`, `required_skills`,
  `verification_plan`, `unsupported_inference` and `non_identifiable`. `to_dict()` includes them.
- `TFRAccumulator.add_trial` takes a keyword-only `baseline=`, the trial's own baseline power,
  and `TFRAccumulator.mean_of_ratios()` returns the mean over trials of each trial's power
  ratio, so `to_db(acc.mean_of_ratios())` streams `aggregate_to_db(how="mean_of_ratios")`
  without holding the trials. With a `valid` mask the stacked equivalent sets the invalid cells
  to NaN and passes `nan_policy="omit"`. Either every trial carries a baseline or none does;
  `merge` pools the ratio sums and `write` stores them as `sum_ratio`. `aggregate_to_db` still
  refuses `how="mean_of_ratios"` on `power()`.
- `nested_cv_linear_svm` takes keyword-only `groups=` (one id per trial) to hold out whole
  groups. Outer and inner folds become `StratifiedGroupKFold` over the groups in an order drawn
  from `rng`, `n_splits` is clipped to the minority-class count and the group count, and
  `cv_scheme` is `"nested_stratified_group"`. The inner search falls back to `C=1.0` when an
  inner training split would hold one class. Fewer than two groups returns status
  `"insufficient_groups_for_cv"`; a missing id, NaN or infinity in a float array of ids, ids
  that cannot be compared, and
  an outer training fold with a single class raise `ValueError`. A call without `groups`
  returns the same numbers as before.
- `XFlipResult.surrogate_seed_entropy` records the entropy the surrogate generator was built
  from: the seed for an int `rng`, the fresh OS entropy drawn for `rng=None`. Passing it back as
  `rng` reproduces `p_values`. It is `None` for a caller's `Generator` and when no surrogates
  ran. `to_dict()` includes it. An int seed draws the same stream as before.
- `ZFlipResult.surrogate_seed_entropy`, on the same rule as `XFlipResult`'s: passing it back as
  `rng` reproduces `p_value`; `None` for a caller's `Generator` and when no surrogates ran.
  `to_dict()` includes it. An int seed draws the same stream as before.
- `nested_cv_linear_svm` returns `seed`, the int its folds, group order and `SVC` were seeded
  with: `rng` itself for an int, the int drawn for a `Generator` or `None`. Passing it back as
  `rng` reproduces the folds and scores. It is `None` for a status other than `"success"`.
- `compute_population_trajectory` returns `explained_variance_ratio` (each component's share of
  the total) and `explained_variance_per_component` (each component's variance,
  `S**2 / (n_samples - 1)` of the z-scored data), both `(n_components,)` as scikit-learn's
  `PCA` defines `explained_variance_ratio_` and `explained_variance_`, and NaN where a
  component could not be estimated.
- `compute_response_metrics` returns the per-trial `baseline_rates`, `response_rates`,
  `baseline_counts` and `response_counts` (integers), in onset order and zero when there are no
  spikes, and the window lengths `baseline_duration_s` and `response_duration_s`. No key is
  removed.
- `VFlipResult.crossover_z_um`: the crossover's z coordinate in the probe geometry's own frame
  (um), interpolated along the shaft. `None` without a `probe_geometry`, when z does not vary
  along the shaft, or when the fit is rejected. `to_dict()` includes it.

### Changed

- **`transfer_entropy` p-values change (breaking).** The surrogate test compares plug-in TE,
  for the data and for every surrogate, whatever `bias_correction` is; Miller-Madow applies
  only to the reported `x_to_y`, `y_to_x`, `net` and `bias_corrected_*`, whose values do not
  change. A surrogate removes the zero-lag X-Y dependence and occupies more joint cells, so a
  correction applied to both made two noisy copies of one white source test significant in
  0.11 of cases at 4 bins and 0.37 at 8 bins (n = 2000). Under that null the p now rejects at
  0.025 to 0.06 for a nominal 0.05 (4 bins, n = 500 to 8000; about 0.06 near n = 4000 to 8000,
  decaying at larger n) and is conservative at large state
  spaces. `diagnostics['surrogates']['p_statistic']` is `"plug_in"`. Migration: none needed to
  run; a p computed before this release under the default `bias_correction="mm"` on correlated
  inputs is not comparable, so recompute it. The p now equals the one given by
  `bias_correction=None`.
- **`phase_slope_index` p-values change (breaking).** `p_net`, `p_x_to_y` and `p_y_to_x` are
  the jackknife t test of a non-zero PSI whenever `jackknife=True`, with or without
  `n_surrogates`; they were the surrogate p whenever `n_surrogates > 0`. A shifted or re-paired
  Y removes all X-Y dependence, so the surrogate p tests coupling, not a lead: under a zero-lag
  common source it rejected in 0.00 to 0.46 of cases depending on segment length and band. It
  is now `diagnostics['p_coupling_surrogate']` (per band, still `per_band[name]['p_surrogate']`).
  With `jackknife=False` the three p fields are None. The lead p rejects a zero-lag common source
  at 0.06 to 0.08 for a nominal 0.05. `diagnostics['p_source']` is `"jackknife_z"` or None.
  Migration: read `diagnostics['p_coupling_surrogate']` where the surrogate p was meant, and
  keep `jackknife=True` for a lead p; `directed_network(method="psi")` then corrects the
  jackknife p.
- `classify_response_significance` reports the conditional binomial `pvalue` when
  `response_zscore` is NaN, a baseline with no across-trial variance; it returned NaN. The test
  needs no baseline variance: 40 trials of 3 response spikes over a silent baseline give
  p = 7e-45 at the default windows. `confidence` stays `'undefined'` and `is_significant` False, because the
  effect-size cutoff cannot be evaluated. Malformed counts or window lengths now raise
  `ValueError` in that case too, where the NaN z-score returned before they were checked. The
  docstring states the bursting limit: with no effect, 5 Hz firing in bursts of four spikes over
  200 trials puts about 30% of units below p = 0.05.
- **`jrsa` row metrics need a named `null=` to form a permutation null (breaking).** For `rsa`,
  `cka`, `rv`, `hsic`, `distance_correlation` and `procrustes`, `null=None` with `stats=True`
  and `permutations > 0` raises `ValueError`; in 0.2.6.1 it warned and permuted the rows as
  exchangeable. `rsa` is the default metric, so a bare `jrsa(x1, x2)` raises. Name
  `null="iid"` for exchangeable conditions, which gives the 0.2.6.1 numbers, and
  `null="circular_shift"` when axis 0 is time. The guidance no longer offers `"block"` for these
  metrics: at `block_len=20` it rejected `cka` for 0.30 of independent AR(1) pairs.
- **`jrsa(metric="transfer_entropy_histogram_nats")` refuses several rows (breaking).** It
  flattened the input, which made the last sample of each row the past of the first sample of
  the next, so every join between rows counted as a time transition. It raises `ValueError` for
  an input with more than one row; pass one series per call, or use `jnwb.transfer_entropy` for
  `(n_trials, n_times)`.
- **`jrsa(metric="granger_ssr_ftest")` and `jrsa(metric="phase_slope")` refuse several rows
  (breaking).** Both flattened the input into one series, so each join between rows entered as
  a time step, and the value depended on the order of the rows. Both raise `ValueError` for
  more than one row; a 1-D or `(1, n)` input gives the value it gave before. For trials use
  `jnwb.granger` or `jnwb.phase_slope_index`, which take `(n_trials, n_times)`.
- **`jrsa(nan_policy="omit")` drops the observation of a row metric.** For the six metrics
  above it dropped the last-axis column holding the NaN, which removed a feature from every
  observation; it now drops the row of axis 0. Values change wherever such an input held a NaN.
- **The core dependency floors are raised to the lowest releases the test suite passes on
  (breaking for older environments).** The previous floors were installable but untested, and
  on Python 3.12 they failed: they could not be installed together (`pynwb 2.0.0` requires
  `pandas<2`), `joblib 1.1` hangs `n_jobs` loops, `scipy` before 1.17 raises on constant groups
  in `compare_multiple_groups` where 1.17 returns NaN, `enrich_units_dataframe` disagreed with
  `map_peak_channel_to_area` on a float32 or float16 identifier column under NumPy 1.x
  promotion, and `pynwb` before 3.1 cannot read files that use `ElectrodesTable`. Those
  releases then set the rest: `scipy 1.17` needs `numpy>=1.26.4`, and `statsmodels` before
  0.14.5 does not import against it; `pandas`, `h5py`, `matplotlib` and `scikit-learn` below
  the new floors do not import under NumPy 2; `pynwb 3.1` needs `hdmf>=4.1`. New floors:

  | Package | Was | Now |
  |---|---|---|
  | numpy | 1.26.0 | 2.0.0 |
  | scipy | 1.11.2 | 1.17.0 |
  | pandas | 2.1.1 | 2.2.2 |
  | h5py | 3.10.0 | 3.11.0 |
  | pynwb | 2.0.0 | 3.1.0 |
  | hdmf | 3.1.0 | 4.1.0 |
  | matplotlib | 3.7.3 | 3.8.4 |
  | scikit-learn | 1.3.1 | 1.4.2 |
  | statsmodels | 0.14.0 | 0.14.5 |
  | joblib | 1.1.0 | 1.2.0 |

  A CI job now installs these floors on Python 3.12 and runs the suite, so a floor that stops
  holding fails the build.
- **`map_peak_channel_to_area`, `classify_layer_from_depth` and `enrich_units_dataframe` search
  only the first identifier column present (breaking).** The order is `channel_id`, then `id`,
  then `electrode_id`. A channel missing from `channel_id` was looked up in `id`, which can
  number channels differently, and returned another channel's area and depth; it now resolves
  to `None` and its depth class to `"Unknown"`. Where the two columns do number the same
  channels, fill the gaps before the call to keep the old result:
  `electrodes_df["channel_id"] = electrodes_df["channel_id"].fillna(electrodes_df["id"])`.
- **`aggregate_to_db` refuses a `baseline` that is neither a scalar nor of `power`'s number of
  dimensions (breaking).** numpy aligned a shorter baseline with the trailing axes, so a
  per-frequency `(n_freqs,)` baseline against `(n_freqs, n_times)` power divided along time,
  silently whenever the two counts were equal. It raises `ValueError`; pass `baseline[:, None]`.
  `TFRAccumulator.add_trial(baseline=)` refuses the same shapes.
- **`aggregate_to_db` raises `ValueError` on a zero baseline (breaking).** It returned +inf dB
  there with the divide warning suppressed, where `relative_power` raised on the same input.
  Exclude those units, or set their power to NaN and pass `nan_policy="omit"`: under `"omit"` a
  zero where power is NaN is omitted with its cell and not refused.
  `TFRAccumulator.add_trial(baseline=)` raises on a zero baseline at a cell `valid` marks; a
  zero at an invalid cell never enters the sums, so `to_db(acc.mean_of_ratios())` still equals
  `aggregate_to_db(nan_policy="omit")` over the stacked trials with invalid power set to NaN.
- **`aggregate_to_db` and `TFRAccumulator.add_trial(baseline=)` raise `ValueError` on an
  infinite baseline and on a ratio that overflows (breaking).** An infinite baseline gave a
  ratio of 0, and -inf dB, where `relative_power` raised on the same input; it now raises at
  every cell where a zero baseline would, and is ignored where a zero would be (a cell `valid`
  excludes, or NaN power under `nan_policy="omit"`). A NaN baseline keeps its meaning. A
  baseline small enough that the ratio overflows -- finite power over it, or the mean of such
  ratios, past the float64 range -- returned +inf dB with only a `RuntimeWarning`; it raises in
  both, and in `relative_power`. Under `"ratio_of_means"` a summed baseline that overflows gave
  0 (-inf dB) and a summed finite power that overflows gave +inf; each raises, naming the sum
  that overflowed, in `aggregate_to_db` and `relative_power`. An infinite power under
  `nan_policy="propagate"` still gives +inf dB. Values are otherwise unchanged.
- **`network_topology` raises `TypeError` on a complex matrix (breaking).** It cast to float,
  keeping the real part with only a `ComplexWarning`, so a purely imaginary coupling counted as
  no edge. Pass `np.abs(matrix)` to threshold the magnitude. `network_connectivity` already takes
  the magnitude first and is unchanged.
- **`VFlipResult.crossover_depth_um` is always shaft rank times contact spacing (breaking).**
  When the geometry's z varied along the shaft it was the absolute z, which carries the
  table's origin and direction, while `label_layers(depth_range_um=)` compares against rank
  times pitch; on a shaft whose z falls with depth the two ran in opposite directions. It now
  is `crossover_contact` times the spacing, from the first contact of `linear_order`, whose
  direction follows the table's row order. Callers whose z varied along the shaft and who read
  it as absolute z read `crossover_z_um` instead. With a `probe_geometry`, `vflip` and
  `vflip_from_lfp` raise `ValueError` when `contact_spacing` disagrees with the geometry's
  `nominal_pitch`, which `label_layers` measures depth with: `contact_spacing=50` on a 100 um
  geometry gave a depth that selected half the contacts through `depth_range_um`.
- **`classify_response_significance` tests the response against its baseline (breaking).**
  `pvalue` is the two-sided conditional binomial test of two Poisson counts: with `K_r`
  response and `K_b` baseline spikes summed over trials, `K_r` is Binomial(`K_r + K_b`,
  `d_r / (d_r + d_b)`) under equal rates, where `d_r` and `d_b` are the window lengths
  (`scipy.stats.binomtest`). It is exact for windows of different lengths, assumes Poisson
  firing within a trial, and falls as trials accumulate. It was a normal p derived from
  `response_zscore`, an effect size whose p did not depend on the trial count. Significance now
  needs `p < alpha` (new keyword-only `alpha=0.05`, strict) as well as
  `|response_zscore| >= zscore_threshold`, so a unit with few trials that passed the z cutoff
  alone can be classified 'none'. A dict without the per-trial counts and window lengths, such
  as one built by hand from summary values, is 'undefined' with a `UserWarning` and a NaN
  `pvalue`; pass the dict `compute_response_metrics` returns. A NaN count is 'undefined';
  count arrays that are not 1-D or differ in shape, a negative or fractional count, and a
  window length that is not positive and finite raise `ValueError`.
- `jrsa`: a nonzero `lag` compares only the overlapping samples, x1[t] with x2[t - lag],
  dropping |lag| samples, instead of rolling x2 circularly, which paired each series' end with
  its start (on a trended series the realigning lag gave r well below 1). The null and bootstrap
  run on the shortened series; `execution['n_overlap']` records the samples used; |lag| >= n
  raises. Values at a nonzero lag change.
- **`jnwb.vis` laminar plots require `depth_unit=` (breaking).** `plot_spectrolaminar_map`,
  `plot_opposing_gradients` and `plot_csd` take a keyword-only `depth_unit` (`'mm'`, `'um'` or
  `'relative'`) with no default, label the depth axis from it, and raise `ValueError` for any
  other value. They used to infer the unit from the largest depth, so a 0 to 1.55 mm probe was
  labelled relative depth. Callers add `depth_unit=` to each call.
- **`jnwb.vis.plot_csd` requires `value_unit=` (breaking).** The colorbar read "CSD (mV/mm²)"
  by default, but `current_source_density_1d` returns A/m³ and `voltage_curvature_1d` returns
  V/m², so a default call mislabelled either input. `value_unit` is keyword-only with no
  default; the colorbar reads `value_unit` alone, or `"<colorbar_title> (<value_unit>)"` when
  `colorbar_title` names the quantity, and the hover text carries the unit. An empty or blank
  unit raises `ValueError`. `title` now defaults to None (no panel title) instead of "Current
  Source Density (CSD)", which was wrong for a curvature input. Callers add `value_unit=`, for
  example `"A/m³"` or `"V/m²"`, and pass `title=` to keep a panel title.
- **`jnwb.vis.plot_sorted_heatmap` requires `value_unit=` (breaking).** The colorbar read
  "Rate (Δz)" by default whatever `rate_matrix` held. `value_unit` is keyword-only with no
  default and follows `plot_csd`: the colorbar reads `value_unit`, or
  `"<colorbar_title> (<value_unit>)"`; the hover text carries the unit; an empty or blank unit
  raises `ValueError`. `colorbar_title` now defaults to None and names only the quantity.
  Callers add `value_unit=` (for example `"spikes/s"` or `"z"`) and replace a full label such
  as `colorbar_title="Rate (z)"` with `colorbar_title="Rate", value_unit="z"`.
- **`jnwb.vis.plot_hierarchy_regression` requires `y_label=` (breaking).** The y axis read
  "Prevalence (%)" by default, and the hover appended "%" to every value, although `values`
  may be onset latency. `y_label` is now keyword-only with no default, an empty or blank label
  raises `ValueError`, and the hover shows the value without a unit. `y_label` moved behind
  `title`, `marker_color` and `fit_line_color`: a call that passed it positionally, as the
  thirteenth argument, passes it by keyword instead. Callers add `y_label=`, for example
  `"Prevalence (%)"` or `"Onset latency (ms)"`.
- **`jnwb.vis.plot_spectrolaminar_map` refuses values outside [0, 1] (breaking).** The colour
  scale is fixed to [0, 1], so a larger or negative value was clipped to the end of the scale
  without a word; `jnwb.relative_power` returns an unbounded ratio to baseline, or dB. A finite
  value of `rel_power` below 0 or above 1 now raises `ValueError`; non-finite values are still
  drawn as gaps. Callers pass fractions in [0, 1], for example power normalised across
  contacts per frequency.
- **`compress_fp32` and `jnwb.compression.convert` require `select=` (breaking).** `select=` is
  keyword-only with no default in both; a call that omits it, or passes `select=None`, raises
  `TypeError` before anything is written. The anchored LFP/MUAE preset and its `FutureWarning`
  are removed. Callers name the floating-point datasets to cast, or pass `select=[]` to cast
  nothing, which is also the route for a file whose LFP is stored as integers. A refused
  `select=` no longer leaves the destination's new parent directory behind.
- **`jnwb.compression.verify_roundtrip` requires `cast=` (breaking).** `cast=` is keyword-only
  with no default and names the datasets to check, normally `stats["cast_paths"]`. Without it
  the function checked the LFP/MUAE preset, reporting arrays a `select=` call never cast.
- **`jnwb.compression.verify_roundtrip` requires `collapsed=` (breaking).** `collapsed=` is
  keyword-only with no default, normally `stats["timestamps_collapsed"]`. Without it the
  function checked two hardcoded groups and reported `ok=True` with the collapsed timestamps
  never checked. A `cast=` path absent from the destination is now a failed check; it was
  skipped. Direct callers pass `collapsed=` by keyword; `compress_fp32` is unchanged.
- **`TFRAnalyzer.compare_conditions` counts only locations with a p-value (breaking).**
  `n_tests` and the denominator of `fraction_significant_uncorrected` now use the family the FDR
  correction already used, so a location constant in both conditions no longer counts as a test
  that could not pass. With no such location the fraction is NaN; it was 0.0.
- **`PopulationAnalyzer.population_trajectory` returns `n_components` components (breaking).**
  A requested component beyond `min(n_time_bins, n_units)` is a NaN column of `projection`, a
  NaN row of `components` and NaN variances, as in `compute_population_trajectory`; the arrays
  were shorter than `n_components`.
- **`PopulationAnalyzer.population_trajectory` has no variances without variance (breaking).**
  With no total variance `explained_variance` and `explained_variance_ratio` are NaN; both were
  zeros. `explained_variance_ratio` is now `S**2 / sum(S**2)`, as in
  `compute_population_trajectory`, which can change its last digit.
- **The sdist no longer ships `AGENTS.md` or the `jnwb-fact-action` skill.** Both describe how
  the jnwb repository itself is changed rather than how jnwb is used. The sdist carries the nine
  analysis skills under `skills/`; `jnwb.SKILLS_URL` names them for an installed copy. The wheel
  is unchanged.
- **`xflip` partitions by a new objective (cuts can change on existing data).** The
  contiguous search maximises the sum over blocks of S²/P, a block's within-block
  correlation sum squared over its pair count: the block-constant least-squares fit. It
  replaces the sum of each within-block correlation minus the probe-wide mean, which favoured
  blocks of equal size: beside an uncorrelated background it cut toward the middle of the
  probe, and the surrogate test could still accept that cut (3 of 10 seeds with 16 contacts
  and a block of 6). Squaring discards sign, so a block of negative mean correlation scores as
  a positive one. The calibration record is regenerated: power on every alternative is
  unchanged at 1.000, and the smooth-gradient null accepts 1 of 30 seeds (0.033) where it
  accepted none, below `alpha=0.05`.
- **`xflip(n_blocks=None)` chooses the block count by the smallest surrogate p, and its p
  accounts for the choice (the count and p can change on existing data).** Each count from 2
  to `min(4, n_channels // min_block_size)` is partitioned and tested against the same
  surrogates, the count with the smallest p is reported, and the omnibus p repeats that
  choice on every surrogate. It took the count with the highest contrast and reported that
  count's p as though it had been fixed in advance, so the p was too small: at 200
  surrogates, 0.105 of AR(1) null seeds and 0.074 of white-noise seeds had p at or below
  0.05. The calibration record now carries these null rows over 1000 seeds and 200
  surrogates on both `contiguous` paths: with the choice repeated, AR(1) 0.060 and 0.054
  against 0.054 and 0.061 at a fixed count of 2, and white noise 0.030 and 0.046 against
  0.040 and 0.048. Ties at the smallest p go to the count whose contrast lies the most
  surrogate standard deviations above the surrogate mean, then to the smallest count. When a
  count's partition beats every surrogate, every count sits at the floor and the
  standardised contrast decides; the omnibus p does not depend on the tie-break. The
  per-boundary p-values are the chosen count's own. On 16 to 18 contacts at a within-block
  correlation of 0.8, the true count of blocks of 4, 6 or 8 is recovered in 10 of 10 seeds at
  a shared background correlation up to 0.3; at 0.5, three blocks of 6 are cut into four and
  rejected. A call costs about one fixed-count call at each candidate count. Calls with an
  integer `n_blocks` return the same values as before.
- `xflip` accepts only an int, a Generator or None; bool, SeedSequence, bit generators, lists and
  RandomState now raise TypeError (a float already did).
- **`zflip` accepts only an int, a Generator or None as `rng` (breaking).** A bool, SeedSequence,
  bit generator, list or RandomState now raises `TypeError` (a float already did). An int, a
  Generator and None draw the same streams as before.
- **`zflip` reports no delay without surrogates (behaviour change).** A pair's delay is
  identifiable only against its own surrogate null, so with `n_surrogates=0`, or with a
  constant or linear-in-time contact, which skips the surrogates, every entry of
  `adjacent_identifiable` is False, `adjacent_delays_s` and `tau_per_channel_s` are NaN,
  `delay_identifiable` is False and `directionality` is `"unidentifiable"`. `rejection_reason`
  says surrogates are needed to establish a delay. Before, `n_surrogates=0` still reported a
  delay while `accepted` was False; pass `n_surrogates` to obtain one.
- **`jrsa` accepts only an int, a Generator or None as `rng` (breaking).** A bool, SeedSequence,
  bit generator, list or RandomState now raises `TypeError`, under every spelling of the
  argument. An int, a Generator and None draw the same streams as before.
- **`cross_modal_comparison` accepts only an int, a Generator or None as `rng` (breaking).** A
  bool, SeedSequence, bit generator, list or RandomState now raises `TypeError` when the lag
  sweep draws its null. An int, a Generator and None draw the same streams as before.
- **`shuffle_r2_ci` accepts only an int, a Generator or None as `rng` (breaking).** A bool,
  SeedSequence, bit generator, list or RandomState now raises `TypeError`. An int, a Generator
  and None draw the same streams as before.
- **The `jnwb.testing.synth` builders accept only an int, a Generator or None as `rng`
  (breaking).** `synth_white_noise`, `synth_ar_noise`, `synth_periodic_response`,
  `synth_correlation_blocks`, `synth_phase_gradient`, `synth_unequal_groups` and
  `synth_laminar_motif` raise `TypeError` for a bool, SeedSequence, bit generator, list or
  RandomState. An int, a Generator and None give the same data as before.
- **`jnwb.testing.build_canonical_tutorial_nwb(seed=)` and `build_synth_nwb` with
  `SynthNWBBuildOptions(seed=)` accept only an int, a Generator or None as `seed`
  (breaking).** A bool, SeedSequence, bit generator, list or RandomState now raises
  `TypeError`. An int and a Generator build the same file as before.
- `permute_labels`, `shuffle_pvalue_paired`, `shuffle_pvalue_unpaired` and
  `paired_fire_prob_test` accept an int seed or None as `rng` as well as a Generator. An int
  seed draws the stream `np.random.default_rng(seed)` draws, and a Generator is advanced as
  before. `rng` is still required. A float, bool, SeedSequence or list raises `TypeError`
  where the last three raised `AttributeError`.
- **`shuffle_pvalue_paired` and `shuffle_pvalue_unpaired` refuse a legacy
  `np.random.RandomState` (breaking).** They called its `choice` and `shuffle` methods, so it
  ran; it now raises `TypeError`. Pass `np.random.default_rng(seed)` or the int seed.
- `build_permutation_plan` accepts a Generator or None as `rng` as well as an int. Either gives
  one int base seed, drawn from the Generator or from a fresh `default_rng()`, which the plan
  returns as `seed`; passing it back as `rng` reproduces the manifest. An int is the base
  seed as before. `rng` is still required.
- `xflip`'s contiguous partition search scores every split point of a block count as one array.
  On a given objective the cuts are identical to a scalar loop's. The search is 3 to 29 times faster from 32 to
  256 channels; a whole `xflip` call on 32 channels is about 1.3 times faster, because the
  surrogates and their correlation matrices dominate it.
- `unit_census_report`: the warning for a default call on a frame with a `layer` column and no
  `depth_class` is a `UserWarning`, not a `FutureWarning`. It says the census is not split by
  depth, that `layer` is not read, and that `enrich_units_dataframe` supplies `depth_class`.
- `granger(order="auto")` scores every candidate order on one sample, trimmed by the largest
  candidate, with the maximum-likelihood residual variance `RSS / N` (Lütkepohl 2005, section
  4.3). It used to divide by `N - k` and fit each order to its own sample, so candidates were
  compared on different data. Selected orders, and the values computed at them, can change;
  `granger_spectral(order="auto")` and `directed_connectivity`/`directed_network` with
  `method="granger"` select through the same path. A fixed `order` is unaffected.
- `transfer_entropy` numbers joint states through one integer key per row instead of a
  row-wise `np.unique`: 7 to 15 times faster on 4 to 12 trials, with identical values,
  p-values and surrogate statistics.
- `TFRAnalyzer.compare_conditions` reports a corrected count beside the uncorrected one. One
  t-test per location counts about 5% of locations on null data (796 of 16000 in a seeded
  run). `n_significant_uncorrected` and `fraction_significant_uncorrected` hold those values;
  `n_significant_fdr` counts locations whose Benjamini-Hochberg adjusted p-value, in the new
  `q_values` array from `fdr_correct` over the locations with a finite p, is below 0.05 (0 in
  the same run). `summary` names both counts.
- `PopulationAnalyzer.pie_chart_data` raises `ValueError` when a `criteria` key names a column
  the table does not have. The filter was skipped, so the counts covered every unit. It filters
  through `filter_by_criteria`; the counts for present columns are unchanged.
- `PopulationAnalyzer.network_connectivity` computes the graph through `network_topology` and
  so raises `ValueError` as it does, for a matrix that is not square 2-D, a NaN or Inf off the
  diagonal (it read as no edge) or a threshold that is not finite. Values for a valid matrix,
  complex ones included, are unchanged.
- `raster_psth` finds each trial's spikes by binary search on the sorted train instead of
  masking the whole train per onset: 0.44 s to 0.05 s at 200,000 spikes and 2,000 onsets, with
  byte-identical output under NumPy 2. Spike times are compared in float64; NumPy 1.x compared
  a float32 train in float32, so a spike within float32 rounding of a window edge can move.
- `enrich_units_dataframe` resolves and classifies each peak channel once, from one pass over the
  electrode table, instead of comparing against the whole table three times per unit: 4.5 s to
  0.13 s at 4,000 units and 1,536 electrodes, with identical output.
- `cluster_permutation_test` sums each cluster from one sort of the suprathreshold points
  instead of masking the whole map once per cluster, and a permutation draw builds no masks:
  20.0 s to 2.6 s on a 200 by 200 map with about 10,000 clusters and 20 permutations. Cluster
  statistics, p-values and `max_null_stats` are bitwise identical.

### Deprecated

- The meaning of `compute_population_trajectory`'s `explained_variance`. It is still one
  fraction for all kept components together, `np.nansum(explained_variance_ratio)`, and reading
  it emits a `FutureWarning`: in the next release the key carries each component's variance, as
  in scikit-learn and `PopulationAnalyzer.population_trajectory`. Read
  `explained_variance_ratio` or `explained_variance_per_component` instead. A copy made through
  `dict(...)`, iteration or JSON keeps the old value without a warning.
- `TFRAnalyzer.compare_conditions` keys `n_significant` and `fraction_significant`. They still
  read, as the uncorrected values, with a `DeprecationWarning`, and are no longer listed among
  the result's keys. They are removed in the next release.
- `spectral_tilt`'s key `exponent`. The log-log slope is now under `slope`, negative for a 1/f
  decay; `exponent` still reads the same value with a `DeprecationWarning` and is removed in the
  next release, so that `exponent` means the positive decay rate `aperiodic_fit` reports, which
  is `-slope`. `exponent` is no longer listed among the result's keys, so a copy made through
  `dict(...)`, iteration or JSON carries `slope` only.
- A `relative_power` baseline with fewer dimensions than `power`, other than a scalar. numpy
  aligns it with the trailing axes, so a `(n_freqs,)` baseline against `(n_freqs, n_times)` power
  divided along time. It is still broadcast, with a `FutureWarning`, and raises `ValueError` in
  the next release, as `aggregate_to_db` and `TFRAccumulator.add_trial` already do. Pass
  `baseline[:, None]` for a per-frequency baseline.

### Removed

- **The `layer` column of `enrich_units_dataframe` and `get_all_units_metadata` (breaking).**
  Deprecated in 0.2.6, it was an exact copy of `depth_class`; read `depth_class` instead. Code
  that reads `layer` from their output now raises `KeyError`. The `FutureWarning` about it is
  gone, and a `layer` column already on the input is returned unchanged, where the electrode
  path used to overwrite it with the depth class.
- **`JRSAResult.p[0]` and `JRSAResult.q[0]` on a single-lag result (breaking).** `p` and `q`
  are plain 0-d arrays like `value`, so `[0]` raises `IndexError` where it returned the scalar
  with a `FutureWarning`. Use `float(result.p)` or `result.p[()]`.
- **The refractory keys of `UnitAnalyzer.autocorrelogram` (breaking).** Deprecated in 0.2.6,
  `refractory_period_violation`, `is_single_unit`, `refr_count` and `baseline_count` are no
  longer returned, and the `FutureWarning` about them is gone; reading one raises `KeyError`.
  The result holds `acg`, `lag_times_ms` and `device_used`. The single-unit check is
  `UnitAnalyzer.quality_metrics`.

### Fixed

- Permutation and surrogate p-values count a null draw that reproduces the observed statistic
  as reaching it when the two agree to within 100 machine epsilons of the observed value, the
  width `scipy.stats.permutation_test` uses. A draw that swaps tied values sums the same terms
  in another order and can land an ulp short of the observed value; a bare comparison skipped
  it, so p came out too small. **p-values change on tied or repeated input**, and rise:
  `jrsa` with ties in `x1` (0.006 to 0.013 where the exact p is 0.05), `shuffle_r2_ci` with
  tied scores, `cross_modal_comparison` with periodic spikes, `cluster_permutation_test` when
  a row of X equals a row of Y, `granger`, `granger_spectral` and `phase_slope_index` when one
  signal's trials are identical, and `xflip` at a fixed `n_blocks`. Under `n_blocks=None`,
  `xflip` ranks every draw against the others with the same width before comparing the
  integer counts, which re-ranks the surrogates too, so a tied p can move either way (on
  ulp-tied draws over two counts, 0.892 fell to 0.838); it stays a valid p over the S + 1
  exchangeable draws. `transfer_entropy`,
  the band surrogates of `cross_area_coherence`, `zflip`, `paired_fire_prob_test`,
  `shuffle_pvalue_paired`,
  `shuffle_pvalue_unpaired`, `exact_sign_flip` and `StatisticalAnalysis.permutation_test` use
  the same rule; the mean-difference tests keep their existing width, which is wider. A
  statistic that cancels takes an absolute floor on the width: 100 eps for the `xflip`
  contrast; 100 eps for each `granger` and `granger_spectral` direction and band, whose value
  `log(var_r / var_f)` rounds at the scale of the variance ratio rather than its own, and
  100 eps times `max(1, |x_to_y|) + max(1, |y_to_x|)` for the `granger` net p; 100 eps times
  both directions' sum for the `transfer_entropy` net p; and 100 eps times the bin-pair count
  for `phase_slope_index`. With identical target trials and no coupling, `granger` gave
  p_x_to_y 0.0198 where the exact p is 1.0. One repeated X trial against Y trials that pair
  x + h with x - h makes every PSI zero in exact arithmetic; its p rose from 0.085 to 1.0,
  the exact p. Untied continuous input counts the same draws as before.
- `phase_slope_index` reports `z` and `sd` as NaN, the jackknife p as None and
  `ok_for_interpretation=False`, with a `RuntimeWarning`, when the leave-one-segment-out
  replicates agree to rounding. Identical segments (a periodic signal) with Y equal to X gave
  sd 8e-32, z -7.8e13, p 0.0 and `ok_for_interpretation=True`. The width is
  `8 * eps * n_segments * (n_bins - 1)`, twice the rounding bound of a replicate whose
  coherencies have magnitude at most 1.
- `zflip` reports a pair with a constant contact as not identifiable, with NaN
  `adjacent_delays_s` and `adjacent_linearity_r2`. The constant contact's spectrum is
  rounding residue whose phase can be linear in frequency, and such a pair was marked
  identifiable with a finite delay (R^2 0.997 and 0.11 s on a noiseless wave).
- `zflip` requires each adjacent pair's wPLI to be at least `min_wpli` for that pair's delay to
  be identifiable, so `accepted` now also depends on each pair's coupling, not only on
  `mean_wpli`. A weakly coupled pair with a linear phase entered the depth fit, and a
  well-coupled mean accepted the result; `rejection_reason` names such pairs.
- `zflip` takes `min_band_power_fraction=0.01`: a contact carrying less than that fraction of
  its power inside `freq_range`, read from the detrended segment spectra the phase slope
  uses, makes both of its adjacent pairs unidentifiable, and `rejection_reason` names it. A
  contact carrying only an out-of-band sinusoid passed the pair wPLI gate through window
  leakage (pair wPLI 0.16 to 0.31) and was accepted with a delay 10 to 13 times the true
  one. For the default band, a sinusoid from about 9.5 Hz up to the lower edge, and from the
  upper edge to about 38 Hz, i.e. within the main lobe of an edge bin, can carry 0.01 to 0.7
  of its power in the band and still pass.
- `zflip`'s delay, wPLI and surrogate null now come from an STFT whose segments are linearly
  detrended. Shared slow power leaked into the band through the window and biased the delay
  upward (a shared 2 Hz component at 30 SD by 12%, a 1 Hz one at 100 SD by 34%; now 1.3% and
  1.2%). Shared slow power also lowered the observed wPLI and, once each contact's phases
  were randomised, inflated the surrogate null, which could suppress significance (p 0.76,
  now 0.02, for a weak wave in noise with a shared 2 Hz component at 30 SD). Delays, wPLI
  values and p-values change for every input: by a small amount, unless it carries a DC
  offset, drift or slow power. Broadband background independent at each contact is not
  removed and can still bias the delay (about +7% for a 1/f^2 background three times the
  wave).
- `zflip` refuses a contact that is a straight line in time to within round-off as it
  refuses a constant one, and `rejection_reason` names it. The per-segment detrend reduced
  such a ramp to round-off residue, which passed the gates and was accepted with a delay five
  to six times the true one. A ramp built by cumulative summation leaves round-off that grows
  with its length; from about 32000 samples it can exceed the width and is measured rather
  than refused.
- `zflip` requires each adjacent pair's wPLI to be significant against its own
  phase-randomised surrogate null at `alpha` for that pair's delay to be identifiable. The
  pair nulls come from the surrogates the mean is already tested against, so no further
  random draws are made and `p_value` is unchanged. A contact carrying a signal independent
  of the others, such as a contact outside cortex or on a broken channel, can fit a linear
  phase (R^2 0.7 from 5 in-band bins) and reach pair wPLI 0.15, while the coupled pairs carry
  the mean past its test; on a 5-contact wave with one end contact replaced by independent
  noise, 7 in 100 recordings were accepted with a delay 3.2 to 5.3 times the true one, now 1
  in 100. Each pair is tested at `alpha` without a multiplicity correction. A record of 256
  samples is no longer accepted at the default band: its 3 in-band bins let about 10% of
  independent-phase surrogates tie a pair wPLI of 1.0, so no pair passes.
- `zflip` treats a delay gradient within round-off of zero as no gradient: identical contacts
  gave phase residue near 1e-21 s per contact, `delay_identifiable=True` and a direction.
- `zflip`'s `rejection_reason` says the phase-frequency gate failed only when a pair failed
  its linearity or unambiguous-interval check, and names a failed depth fit (cumulative delay
  not linear in contact index, or a zero gradient) on its own. It reported the phase gate for
  any non-identifiable delay, including one refused only for weak coupling.
- `granger`, `granger_spectral`, `phase_slope_index`, `transfer_entropy` and
  `cross_modal_comparison` given a `Generator` draw one child seed from it, run their
  surrogates on `default_rng(child)` and record the child as `surrogate_seed_entropy`, so
  passing it back as `rng` reproduces the p-values. The Generator was used in place and
  `surrogate_seed_entropy` was `None`, so the result alone could not reproduce p. The p-values
  for a given Generator change; an `int` seed or `None` draws what it drew before.
- `cross_modal_comparison` reports `surrogate_seed_entropy`, the seed of the circular-shift
  null behind `lag_corrected_pvalue`, and `None` when no lag sweep ran. With the default
  `rng=None` the seed was drawn and not reported.
- `jrsa` raises `ValueError` for an `adim` other than the default that does not name the axis
  its permutation null, `bootstrap` and `lag` act on (the last axis for the paired metrics,
  axis 0 for rsa, cka, rv, hsic, distance_correlation and procrustes). Those act on that axis
  whatever `adim` names, so `adim=0` with pearson returned the value and p of `adim=-1`. Without
  any of the three, every `adim` runs as before.
- `jrsa` reads a NumPy integer `adim`, alone or in a tuple, as that axis. `np.int64(0)` failed an
  `int` check and ran as `adim=-1`, so `window=(0, 5)` windowed the last axis instead of axis 0.
  An `adim` that is not an integer, a string, or a tuple or list of them, including
  `None`, a float and a bool, raises `TypeError`; it was read as `adim=-1`.
- `jrsa`'s docstring and the jrsa page state that at the default `adim=-1` the six axis-0
  metrics window the features while `lag` and the null act on the observations, and that
  `adim=0` windows the observations.
- `select_optimal_lag`, which `granger_causality(order='auto')` uses, scores every order on one
  sample, the targets left after trimming the largest candidate order, as `granger` does. Each
  order was scored on its own `n - p` targets; on 60-sample pairs that selected another order
  than the common-sample criteria in 53 of 200 cases.
- `UnitAnalyzer.quality_metrics` sorts the spike times first. Unsorted, a backward step was a
  negative interval counted as a refractory violation, and the first and last entries were read
  as the recording's span: a shuffled 500-spike train read 51% violations where the sorted one
  read 1%. A train that is not 1-D or holds a NaN or an infinity raises `ValueError`: a NaN read
  as a good single unit, an infinity raised `OverflowError` and a 2-D array was pooled into one
  train.
- `UnitAnalyzer.psth` counts a spike on either edge of `[pre, post]`. Subtracting the onset
  rounded it just outside the outer bin edges and the histogram dropped it: with a spike on each
  edge of 405 trials 0.7 s apart, 114 were lost at the left edge and 147 at the right. It now bins as
  `jnwb.viz.raster_psth` does, clipping each selected spike's relative time to the outer edges,
  with its right edge still inclusive. With no onsets it returns NaN rates where it raised.

- `jrsa` raises `ValueError` for a `reduction` key that names no axis of `adim`, and the
  message lists the axes that exist. The key was skipped, so the unreduced value came back while
  `parameters['reduction']` recorded the request: with `adim=(-3, -2)` the keys are `"axis_-3"`
  and `"axis_-2"`, and `{"axis_0": "mean"}` or `{0: "mean"}` reduced nothing.
- `jrsa`'s `mutual_information`, `granger_ssr_ftest`, `transfer_entropy_histogram_nats` and
  `phase_slope` estimators raise `ValueError` when the two inputs differ in shape. They paired
  the flattened samples by truncating the second input to the length of the first and returned
  a number. `jrsa` already refused the mismatch at its entry; matched inputs give the same values.
- `jrsa`: a `reduction` over axis 0 of `rsa`, `cka`, `rv`, `hsic`, `distance_correlation` or
  `procrustes` removes that axis, so the next axis becomes the observations. It kept the axis
  at length 1, which left one observation: averaging the trials of a `(trials, conditions,
  units)` input returned NaN for `cka` (0.69 on `x.mean(0)`) and raised for `rsa`. The value now
  equals the metric of `x.mean(0)`; `lag`, the null and `window` act on the reduced input, and
  a `window` on the removed axis raises `ValueError`. The paired metrics are unchanged.
- `raster_psth` counts every spike its window selects. The selection is in seconds and the
  binning in ms, and the conversion could round a selected spike just past an outer edge:
  onset 2.0 s and a spike at 1.9 s gave -100.00000000000009 ms against a first edge of -100, and
  the spike was dropped. Only such spikes move, into the first or last bin.
- `TFRAccumulator`: assigning `M2`, `sum_z`, `sum_unit_z` or `sum_ratio` casts to float64 or
  complex128, as assigning `mean` already did, so a summary read back from `write`'s
  float32/complex64 datasets keeps accumulating at double precision. `add_trial` casts an
  integer `z` to complex128 before any state changes; it raised after the running mean had
  taken the trial.
- `TFRAccumulator`: assigning `n` stores an int64 copy of non-negative whole counts within
  int64, and raises `ValueError` for anything else.
  - `write` stores `n` as int32, and `merge` of two reloaded accumulators multiplied the counts
    in int32, which overflows from 46341 trials per cell and returned a wrong `M2` without an
    error.
  - Refused: a fraction (2.7 was stored as 2), NaN or inf, a negative count, a boolean (True was
    stored as 1), an unsigned value above the int64 maximum (`np.uint64(2**64 - 1)` wrapped to
    -1), and a larger integer or float, which raised `OverflowError` or wrapped. An object array
    is accepted only when every element is a non-negative Python int within int64; any other
    object array is refused (a float element such as 2.5 was cast to 2).
  - A whole float such as 3.0 is stored as the int64 3, and a non-negative integer is unchanged.
  - An int64 array was stored as the caller's own array, so writing to that array afterwards
    changed the accumulator's counts.
- `XFlipResult.boundaries` and `block_bounds` hold Python ints. They held NumPy int64 from the
  contiguous search, so `json.dumps` of `to_dict()` failed on them and on the `boundary_drops`
  keys.
- `jrsa`: a NumPy integer or 0-d array `lag` is one lag; it raised `TypeError`.
- `jrsa`: `lag` now shifts the observation axis (axis 0) for `rsa`, `cka`, `rv`,
  `hsic`, `distance_correlation` and `procrustes`. It used to roll the feature axis, which these
  metrics are invariant to, so every lag returned the lag-0 value. The lag axis of the paired metrics is unchanged.
- `cross_area_coherence`: when the CUDA path fails part-way through the surrogate null, the CPU
  fallback reuses the shifts already drawn, so p equals a CPU run under the same seed and a
  caller's generator advances once. Before, the fallback drew new shifts from the advanced
  generator.
- `jnwb.compression.verify_roundtrip` (and so `compress_fp32(verify=True)`) requires each cast
  dataset to equal `source.astype(float32)` exactly. It accepted any destination within an
  absolute 1e-3, so a zeroed destination passed at volt scale and a correct cast near 5e4, where
  the float32 spacing is 3.9e-3, failed.
- `jnwb.compression.verify_roundtrip` fails a cast dataset that is not float32 in the
  destination, whose shape differs from the source's, or that is absent from the source. It fails
  a collapsed timestamps group without `starting_time` in the destination or `timestamps` in the
  source; it skipped that group and could return `ok=True` with its timestamps never checked.
- `jrsa`: an input with no values left, from a zero-length axis under any `nan_policy` or from
  `nan_policy="omit"` dropping every sample because one condition is NaN throughout, raises
  `ValueError` naming the metric, and under `omit` that condition, for every metric. `hsic`,
  `mutual_information` and
  `transfer_entropy_histogram_nats` returned 0.0 computed from zero samples, six metrics
  returned NaN and five raised unrelated errors.
- `nested_cv_linear_svm(rng=None)` draws one seed from a fresh `numpy.random.default_rng()` for
  its folds, group order and `SVC`. It passed `None` to scikit-learn, which read and advanced
  NumPy's global `RandomState`. An int `rng` gives the same folds as before. A global
  `np.random.seed` no longer makes `rng=None` reproducible; pass an int.
- `compute_response_metrics` raises `ValueError` when either window's start is at or after its
  stop. A reversed window returned a negative spike count with a positive rate.
- `raster_psth` accepts a list of spike times; it raised an unrelated `TypeError`.
- MCP `prepare_signal_reference` returns the series' `conversion`, `offset`,
  `channel_conversion`, `unit`, `rate_hz`, `starting_time` or `timestamps_path`, `n_channels`,
  `layout`, `layout_basis` and `reader`, and its `access_hint` gives the physical-value formula and
  the sample times. Its hint told the caller to slice the stored `data` directly, which skips the
  scaling and the start time, and read the channel axis from which dimension was longer.
  `layout` is `"unknown"` unless the electrode region or the schema decides it. `reader` names
  `jnwb.acquisition_channel` only when the layout is known, the series has a finite constant
  rate, any `channel_conversion` has one factor per channel, and `jnwb.resolve_acquisition`
  accepts the series' path as its name; otherwise it is `None`. A file the resolver cannot open,
  such as HDF5 that is not NWB, still returns the reference, with no reader.
- `jnwb.bilinear`: the documentation no longer calls two-class `predict_proba` calibrated. It is
  sigmoid(D_1 - D_0) of two mirrored one-vs-rest scores, about sigmoid(2 D_1), and overconfident
  on held-out trials.
- Documentation figures 1, 3, 5, 7 and 10: no legend is drawn over data. A legend without a box
  had nothing between its text and the bars or traces under it on the transparent background, and
  figure 5's boxed legend hid the top of the cone-of-influence contour. Figure 10 shades the
  samples `repair_lfp_trials` replaced, not the injected window.

## [0.2.6.1] - 2026-09-25

### Changed

- **`transfer_entropy(estimator="symbolic")` raises `ValueError` (breaking).** Its surrogate
  null is not calibrated under zero-lag mixing: on two noisy copies of one white source with no
  directed coupling it rejected at 0.05 in both directions in 19 of 20 replicates (quantile: 1
  and 3). Use `estimator="quantile"`. `symbolic_order` stays in the signature, unused;
  `params["symbolic_order"]` is removed.
- **`jrsa` paired metrics use a circular-shift null by default; their p-values change.** For
  `pearson`, `spearman`, `kendall`, `cosine`, `mutual_information`, `granger_ssr_ftest`,
  `transfer_entropy_histogram_nats` and `phase_slope`, the permutation null shifts x2 along the
  last axis, the same shift for every row. It used to shuffle single samples as if independent:
  on two independent AR(1) series with coefficient 0.9 it rejected at p ≤ 0.05 for 0.505 of
  pairs, against about 0.05 now (0.04 to 0.06 over 600 to 1000 pairs). The new `null=` takes `'circular_shift'`, `'block'` (with the
  required `block_len=`) or `'iid'`, which reproduces 0.2.6 seed for seed.
  `result.execution['null']` records the scheme that ran. The null and `lag` act on the last
  axis whatever `adim` names, so put time last.
- **`jrsa` refuses `bootstrap > 0` on a paired metric unless `null='iid'` is named (breaking).**
  Single-sample resampling undercovers on autocorrelated data: the 95% pearson interval covered
  0 for 0.475 of independent AR(1) pairs with coefficient 0.9. With `null='iid'` the interval
  equals 0.2.6.
- **`granger`, `granger_spectral`, `phase_slope_index` and `transfer_entropy` circularly shift
  each trial below 7 trials (it was below 3).** With 3 to 6 trials the trial re-pairing null had
  too few distinct values: on independent noise, P(p ≤ 0.05) was 0.25 to 0.33 at 3 trials and
  0.14 to 0.21 at 4, and is 0.02 to 0.10 at 3 to 6 now. p-values change for 3 to 6 trials;
  1 to 2 and 7 or more are unchanged. `params["surrogate_scheme"]` records the scheme.
- `docs/common_mistakes.md` no longer calls `nested_cv_linear_svm`'s accuracy unbiased or
  leak-free: its folds are drawn over rows, so it is an upper bound on block-held-out accuracy.
- The phase slope index is described as the summed imaginary part of adjacent-bin coherency
  products, which tests neither linear phase nor a delay; Granger is described as temporal-lag
  prediction, in `docs/references.md` and in the `granger` and `granger_causality` docstrings.
  `zflip` and `docs/02` state delay and velocity as an apparent phase delay, NaN unless its
  identifiability gate passes.
- `fit_exponential_onset`'s `bound_status` is documented as checking only t0 against
  `t0_bounds_ms`; a fit to noise can read `None`, so read `r2` and `tau` too.
- A new logo and favicon.

### Deprecated

- **`jrsa` row metrics warn when a null is formed without `null=`.** For `rsa`, `cka`, `rv`,
  `hsic`, `distance_correlation` and `procrustes` the default (an i.i.d. permutation of axis-0
  rows) is unchanged, so numbers are unchanged, and now emits a `UserWarning`. When axis 0 is
  time that permutation is invalid: `cka` and `rv` rejected every independent AR(1) pair.
  From 0.2.7 `null=` must be named for these metrics; naming any scheme silences the warning.

### Fixed

- **The directed estimators honour `rng`.** In `granger`, `granger_spectral`,
  `phase_slope_index` and `transfer_entropy`, `rng=None` silently meant seed 0 and was recorded
  as `seed=None`; it now draws fresh entropy. A `numpy.random.Generator` is accepted (it raised
  `TypeError`), and a float seed raises `TypeError` (2.7 ran as seed 2). The entropy used is
  `params["surrogate_seed_entropy"]`; passing it back as `rng` reproduces p. An int seed gives
  identical numbers.
- **`directed_network` does not depend on `n_jobs` with a `Generator`.** It draws one seed per
  pair before any worker starts, and raises on contradictory `rng=` and `seed=`.

## [0.2.6] - 2026-09-24

### Added

- **`inspect` reports each continuous series' `starting_time`, and `acquisition_channel` warns
  when it is not 0.** Sample 0 of an `acquisition_channel` array is at the series'
  `starting_time`, while interval-table onsets are session times; nothing reported the offset,
  so on a series starting at 5 s the documented `acquisition_channel` → `event_onsets` →
  `epoch_continuous` path epoched 5 s away from every event and measured -0.0001 mV for a
  1 mV evoked deflection. Every continuous entry, from a path or an in-memory file, gains
  `starting_time` in seconds (`None` for a series stored with timestamps).
  `acquisition_channel` raises `UserWarning` naming the shift when it is non-zero; its return
  is unchanged. Tutorials 00, 04 and 08 and the NWB-data skill subtract it from the onsets
  before epoching.
- **`CITATION.cff`.** Citation metadata for GitHub's "Cite this repository" and for archiving
  each GitHub Release on Zenodo.
- **`compress_fp32` and `convert` take `select=`, the datasets to cast.** A keyword-only list of
  dataset paths cast to float32, irreversibly (`select=["acquisition/probe_0_lfp/data"]`). A
  missing path, a group, a dataset that is not floating-point, a scalar dataset, a regular
  `timestamps` array (replaced by `starting_time` and `rate`), and `spike_train` or
  `convolved_spike_train` (always rewritten at their source dtype) are refused before anything
  is written; naming any of the last three used to report a float32 cast of a dataset that was
  never cast or is absent from the output. Each path is checked under the name of the dataset it
  opens, so `a//b`, `a/./b` and `a/b/` meet the same refusals as `a/b` and are cast once under
  that name, and a hard or soft link to a refused dataset is refused like the dataset. The
  result gains `cast_paths`, and verification checks exactly those datasets.
- **`correlate` and `exploratory_correlate` take `method=`.** Keyword-only: `"both"` (the
  default, the same values as before), `"pearson"` or `"spearman"`. Naming one computes only that
  correlation and returns only its keys, so `n_tests` counts what was performed. An unknown
  method raises `ValueError`.
- **`compare_groups`, `compare_multiple_groups`, `exploratory_compare` and `exploratory_multi`
  take `test=`.** Keyword-only: `"both"` (the default), `"parametric"` or `"nonparametric"`.
  Naming one runs only that test and returns only its keys. An unknown name raises `ValueError`.
- **`jnwb.vis`, a Plotly figure engine, as the optional `vis` extra.** Install it with
  `pip install jnwb[vis]`, which adds `plotly>=6.1.1` and `kaleido>=1.0.0`; kaleido writes the
  SVG and PNG that `PlotlyPublicationCanvas.save_and_seal` exports alongside the HTML. The core
  dependencies are unchanged. Without the extra, `import jnwb` and every other export work,
  and accessing `jnwb.vis` raises `ImportError` naming `pip install jnwb[vis]`.
  `from jnwb import *` needs the extra, because `vis` is in `jnwb.__all__`.
- **An open-data tutorial on a real public recording.** `examples/tutorials/09_open_data.py`
  and the "Open Data" page read a 7.8 MB excerpt of DANDI 000253 v0.240503.0152 (CC-BY-4.0,
  doi:10.48324/dandi.000253/0.240503.0152), committed under `examples/data/` and kept out of
  the wheel. The tutorial derives the LFP clock from the file -- the timestamps are clock ticks,
  giving 1249.9987 Hz, with sample 0 placed within 10 ms -- then computes a PSTH by cortical
  layer and band power by depth. `scripts/build_open_data_excerpt.py` rebuilds the excerpt
  from the published assets after checking their SHA-256.
- **Exploratory results say they are uncorrected.** `StatisticalAnalysis.exploratory_compare`,
  `exploratory_multi` and `exploratory_correlate` results carry `correction: "none"`. Their
  p-values and `significant_*` flags were already raw; the key states it in the result itself. Corrected values stay on `confirmatory_compare`.
- **A read can waive a missing `session_description`, reachable from `import jnwb`.**
  `jnwb.read_nwb(path, allow_missing=("session_description",))` opens a file that
  `MissingRequiredNWBFieldError` refuses by default; the field reads `""`, and
  `nwbfile.jnwb_waived_requirements` is `("session_description",)` only when the waiver was
  used. A file that has the field reads `()` whatever `allow_missing` says. `jnwb.nwb_read_io`
  takes the same `allow_missing` and keeps the file open for reading data. It is a reader: any
  `mode` other than `"r"` raises `ValueError` before the file is opened, where `"w"` used to
  truncate it and `"a"` and `"r+"` opened it for writing. Write with `pynwb.NWBHDF5IO`.
  `jnwb.SqueezedAttributeWarning` is exported so a repaired read can be caught by name.
  `docs/errors.md` tabulates what a read returns for each on-disk state of the field.

### Changed

- **One execution switch.** `device='metal'` runs `complex_tfr` (with `dtype=np.complex64`)
  through JAX on Apple GPUs; it is implemented and has not been run on Metal hardware. Every
  other function warns and computes on the CPU, as do 64-bit requests on Metal.
  `band_power` and `relative_power` no longer have GPU paths: `device='cuda'` or `'metal'`
  warns and computes on the CPU, because their bare return values have nowhere to record the
  device. `spectral_tilt`, `harmonic_analysis`, `imaginary_coherency`, `wpli`,
  `granger_causality`, `UnitAnalyzer.autocorrelogram` and `compute_population_trajectory`
  now return `device_used`. `granger_causality` recomputes on the CPU if any fit falls back,
  where it used to mix GPU and CPU fits. `jrsa(backend='cupy'|'jax'|'torch')` and `n_jobs>1`
  without joblib now warn instead of falling back silently.
- **`PopulationAnalyzer.population_trajectory` makes each component's largest loading
  positive**, so CPU and CUDA agree; LAPACK and cuSOLVER used to choose each component's sign
  independently, so a CUDA component and its projection could have the opposite sign to the
  CPU one. Component and projection signs may flip compared with 0.2.5.
- **`wpli` and `imaginary_coherency` return NaN when either channel is constant**, all-zero
  included: `wpli`, `wpli_debiased_sq` and every `wpli_spectrum` entry, and `icoh_mean`,
  `icoh_abs_mean` and `coh_mag_mean`. In 0.2.5 `imaginary_coherency` returned 0.0 for an all-zero
  channel and a rounding-residue value for other constants (0.14 at 0.3). `wpli` returned
  0 for an all-zero channel and 0.14 to 0.18 for any other constant, from the rounding residue
  its STFT keeps because it does not detrend. The constancy test is exact: one sample one ulp
  away makes a channel non-constant. `zflip` applies the same rule to its adjacent wPLI: a
  constant contact makes both of its pairs NaN, so `mean_wpli` is NaN rather than an average
  over zeros, and the surrogate test is skipped (`p_value` NaN, with the contact named in
  `rejection_reason`).
- **The `stored_dtype_note` written by `compress_fp32` names the source dtype that was cast**
  (`cast from int16 to float32`). It used to say `float64` whatever the source was.
- **The geometric depth class is `depth_class`.** `enrich_units_dataframe` and
  `get_all_units_metadata` write it ('Deep' / 'Superficial' / 'Unknown', a threshold on
  electrode depth) to a new column `depth_class`; laminar identity from spectra remains
  `label_layers`. `unit_census_report` with `group_by=None` groups by
  `['session_id', 'area', 'depth_class']`, so the census carries `depth_class` where it carried
  `layer`. Given a frame with `layer` and no `depth_class`, it does not read `layer`; it drops
  the depth split and emits a `FutureWarning` naming both columns.
- **The `phase_slope_index` jackknife runs in time linear in the number of segments.** It was
  quadratic. `value` and the spectra are unchanged; `sd`, `z` and the p-values agree with the
  previous implementation to 1e-11 relative. At 50 000 samples with `nperseg=256` a call takes
  12 ms instead of 800 ms.
- **`stream_npz_array` seeks inside an uncompressed archive.** A slice of an `np.savez` entry
  skips the elements before it instead of reading them, so time no longer grows with the
  slice's position (0.5 ms against 82 ms for the last 1000 of 1.6e7 float64). Output is
  byte-identical, and compressed archives are unchanged. A slice that skips part of a stored
  entry no longer verifies its CRC-32; read the whole array to verify the file. CPython 3.12.0
  keeps reading the skipped elements: its `zipfile` ends a stored entry early after a seek into
  the read buffer, which failed valid archives as corrupt. A check of `zipfile` on first use
  picks the path.
- **`stream_npz_array` indexes as NumPy does.** An integer index removes its axis:
  `slice_tuple=(slice(1, 4), 2)` on shape `(5, 6, 7)` returns shape `(3, 7)`, where it returned
  `(3, 1, 7)`, which broadcast silently against NumPy's result; with `-1` in place of `2` it
  returned `(3, 0, 7)`, an empty array. Code that relied on the kept
  axis must index with a length-1 slice (`slice(k, k + 1)`) instead. Too many indices and a
  non-integer scalar index raise `IndexError`, as in NumPy, where they raised `ValueError`; a
  zero-dimensional array reads with `slice_tuple=()`. Ellipsis, `None`, booleans, arrays and a
  list, which NumPy reads as other kinds of index, raise `TypeError`; a boolean used to be read
  as an integer and a list as a tuple.
- **`imaginary_coherency` is signed like `phase_slope_index`: positive means `x` leads `y`.**
  The cross-spectrum is now `E[X conj(Y)]`, the conjugate of what `scipy.signal.csd` returns,
  on both devices. `icoh_mean` changes sign on every input; `icoh_abs_mean`, `coh_mag_mean` and
  `n_freqs` are unchanged. With `x` leading `y` by 5 ms, `icoh_mean` was -0.6255 while the phase
  slope index was +1.7767. Code that read a negative `icoh_mean` as `x` leading must flip its
  test.
- **`aggregate_to_db(how="mean_of_ratios")` refuses `TFRAccumulator.power()` output.** The
  accumulator has already averaged over trials, so a ratio of its output is a ratio of means
  whatever `how` names; the call used to return that under the other name. It now raises
  `ValueError` naming the per-trial route. `how="ratio_of_means"` on accumulator output, and
  `mean_of_ratios` on per-trial power, are unchanged. The refusal covers `power()`, `mean`, any
  array sharing memory with the mean buffer (every view, including one reached through
  `memoryview` or `as_strided`), NumPy function results over them and `tolist()`; values are
  unchanged. A copy NumPy makes without dispatch (`np.array`, assignment into another array)
  and a read back from `write()` carry no mark and are not refused.
- **`jrsa` raises `ValueError` for an unrecognised `reduction` op or `alternative`.** Both
  used to be accepted and echoed back as if applied, among them `reduction={'a': 'Mean'}`
  and `alternative='GREATER'`. The error names the valid set, and an unrecognised
  `alternative` is refused before anything is computed, with or without a permutation null.
  The alignment step raises the same way for an unrecognised `align`, but `jrsa` requires `x1`
  and `x2` to have the same shape, so no alignment runs and `jrsa(..., align='bogus')` is
  still accepted.
- **`jrsa(alternative=)` sets the tail of the parametric p.** With `permutations=0` or
  `stats=False`, `p` is the metric's own two-sided p, and `alternative='greater'` or `'less'`
  was echoed in `parameters` without changing it. The one-sided p is now the two-sided p
  halved when `value` lies on the requested side and `1 - p/2` otherwise: for a Pearson r of
  -0.949, `'greater'` gives 1.0 where it gave 5.2e-61. `granger_ssr_ftest`, whose parametric
  p is an upper-tail F-test, raises `ValueError` for a one-sided alternative without a
  permutation null.
- **`enrich_units_dataframe` adds `is_stable` only when a `quality` column holds a usable
  value.** A frame without one, or with only NaN, None, blank entries or the text of a missing
  value (any string `pandas.read_csv` reads as missing by default, such as `"nan"`, `"n/a"`,
  `"#N/A"` or `"-1.#IND"`, or `"NaT"`), used to receive
  `is_stable=False` on every unit, a label with no data behind it. The column is now absent in
  that case; the unit quality plot already treats it as optional, and
  `get_all_units_metadata(filter_quality=True)` excludes every unit of such a file with a
  `RuntimeWarning` instead of passing them through.
- **`is_stable` is a nullable boolean: `<NA>` where a unit's own quality is missing.**
  `enrich_units_dataframe` and `get_all_units_metadata` write it with pandas' `"boolean"` dtype.
  A unit whose `quality` is NaN, None, blank or the text of a missing value, or is not a number
  in a numeric column, used to read `False`, unstable, when other units had usable values; it
  reads `<NA>`. `filter_quality=True` still excludes it. `plot_unit_quality_distribution` counts
  it in neither stability bar and gives the number of unknown units in the panel title. Code
  that negates the column (`~df["is_stable"]`) now keeps `<NA>` where it kept `True`; use
  `df["is_stable"].eq(False)` to select units known to be unstable.
- **`JRSAResult.p` and `q` are 0-d for a single-lag result, like `value`.** They were shape
  `(1,)`, so `float(res.p)` raised `TypeError` under NumPy >= 2. A multi-lag result gives
  `(n_lags,)`, matching `value`, where it used to give `(n_lags, 1)`.
- **`jrsa(sliding=True)` raises `NotImplementedError`.** It was accepted and ignored: value and
  p were identical to `sliding=False`, with no warning, while the jRSA page presented it as
  sliding-window analysis. The error names the alternative, one call per
  `window=(start, stop)`, and the page shows that loop.
- **`jrsa(metric='transfer_entropy_histogram_nats')` refuses `k`.** The metric declared a `k`
  option and never read it: `k=1`, `2` and `5` all returned the one-sample-history answer
  (0.040111 on one input). It now raises `TypeError` like any unknown option; the estimator
  conditions on one past sample of each series. `jnwb.transfer_entropy` takes history lengths.
  Every other metric-specific option `jrsa` accepts with more than one legal value changes the
  result.
- **INTENTIONAL BREAK: `zflip` requires `orientation`.** `directionality` named a direction in
  depth from row order alone, and nothing required row 0 to be superficial: a tip-first
  electrode table of a wave running superficial to deep was reported as `deep_to_superficial`
  and accepted. `orientation='superficial_to_deep'` (row 0 is the most superficial contact) or
  `'deep_to_superficial'` (row 0 is the deepest) is now a keyword with no default; a call
  without it raises `TypeError` and any other value raises `ValueError`. Code that passed
  superficial-first rows adds `orientation='superficial_to_deep'` and gets the numbers it got
  before. `tau_per_channel_s` stays in row order (positive when the lower-index contact leads),
  and `ZFlipResult.orientation` records the order stated.

### Fixed

- **`compress_fp32` keeps shared timestamps, and a failed verification raises.** pynwb writes a
  series' shared `timestamps` as a soft link to another series' array. When that array was
  regular, the conversion replaced it with `starting_time` and `rate` and deleted it, leaving
  the link dangling and the output unreadable by pynwb (`ConstructError`); the only signal was
  `verification["ok"] == False` in the returned dict. A regular `timestamps` array that any
  other hard or soft link opens is now kept as it is, listed in `timestamps_kept_linked`, and
  refused by `select=` like any regular timestamps array. With `verify=True` a failed check
  raises `RuntimeError` naming each failed check, and the written file is left in place for
  inspection, so `ok` is True in every returned result.
- **`acquisition_channel` applies `channel_conversion`.** An `ElectricalSeries` may store a
  per-channel factor, and the NWB specification computes the physical value as
  `data * conversion * channel_conversion[ch] + offset`. The factor was ignored, so a file
  storing `channel_conversion=[1, 2, 0.5]` returned the same voltage on all three channels where
  pynwb returns 1e-4, 2e-4 and 5e-5 V. A `channel_conversion` whose length is not the channel
  count raises `ValueError`.
- **A PSTH window must be whole bins.** `raster_psth` built a last bin that ran past
  `win_ms[1]` when the span was not a multiple of `bin_ms`, and divided its partial count by the
  full `bin_ms`: a steady 1000 Hz train read 500 Hz in the last bin of `win_ms=(-200, 505)` at
  10 ms. Such a window now raises `ValueError` naming the nearest valid windows
  (`win_ms=(-200, 500)` or `(-200, 510)`); every valid call returns what it did.
  `jnwb.vis.plot_multi_condition_raster_psth` had the same last bin and refuses the same way,
  and its default window is `(-250, 530)` where it was `(-250, 531)`, whose last bin held 1 ms.
  `UnitAnalyzer.psth` stretched such a window into bins that were not `bin_size_ms` wide and
  divided each by `bin_size_ms`; it refuses the window as well.
- **A `bin_spikes` window must be whole bins.** `bin_spikes` made `round(span / bin)` bins.
  Rounded up, the last bin ran past the window end and `output="rate"` divided its partial
  count by the full width: a steady 1000 Hz train read 600 Hz in the last bin of
  `window_s=(0, 0.306)` at 10 ms. Rounded down, spikes between the last edge and the window end
  were dropped: `(0, 0.305)` counted 300 of 305. Such a window now raises `ValueError` naming
  the nearest valid windows (`window_s=(0, 0.3)` or `(0, 0.31)`); every valid call returns what
  it did. `spike_mutual_information` and its two aliases refuse the same windows under
  `time_window_s`, and now bin both trains through `bin_spikes`: their own histogram closed the
  last bin on the right, so a spike exactly on the window end was counted.
  `build_time_resolved_matrix` (and `compute_population_trajectory` through it) stretched such a
  window into bins not `bin_size_ms` wide; it refuses the window as well. The whole-bin check
  scales its floating-point tolerance with the window's endpoints, so an absolute window hours
  into a recording is not refused for rounding.
- **`UnitAnalyzer.autocorrelogram` bins are `bin_size_ms` wide and centred on their lags.**
  They were `2 * max_lag / (2n + 1)` wide, 0.99 ms at the default 1 ms, and `lag_times_ms`
  labelled each bin one bin below where it sat: a train firing every 5 ms peaked at the label
  4 ms. Bins are now centred on multiples of `bin_size_ms`, the histogram spans
  `±(n + 1/2) * bin_size_ms`, and `lag_times_ms` is `bin_size_ms * (1, ..., n)`, the centres;
  the same train peaks at 5 ms. `n`, the whole bins in `max_lag_ms`, no longer loses one to
  rounding (9 ms at 0.1 ms made 89 bins). Its refractory test is withdrawn (Deprecated, below).
- **`build_time_resolved_matrix` bins are right-open.** Its last bin was closed on the right, so
  a spike exactly on `time_window_ms[1]` was counted there; `bin_spikes` and every other spike
  binner exclude it. It now bins through the same rule as `bin_spikes`.
- **A result with no estimate is NaN, not a number.** These calls returned ordinary-looking
  values where the data held no estimate:
  - `phase_slope_index` with no band wide enough for a slope returned `net` 0.0. `net`,
    `x_to_y` and `y_to_x` are now NaN, with `diagnostics['ok_for_interpretation']` False. When
    some bands have a slope, `net` still sums those.
  - `phase_locking_index` with no spike in the LFP window returned `pli` 0.0,
    `preferred_phase` 0.0, `rayleigh_z` 0.0 and `rayleigh_pvalue` 1.0. All four, and
    `peak_to_mean_contrast`, are now NaN, with `n_spikes` 0.
  - `compare_groups` and `exploratory_compare` rewrote an undefined test as `statistic` 0.0 and
    `pval` 1.0: an empty group, one value per group, or two identical constant groups. The test
    now reports NaN, its `df` is float NaN rather than a count such as 18 for an empty group,
    and its `significant_*` flag is False; a defined test keeps its integer `df`. A paired
    Wilcoxon test whose every difference is zero reported scipy's statistic 0.0 and p 1.0; it
    is NaN. An effect size with a zero or undefined SD is NaN rather than 0.0, and a one-value
    group against a larger one gets its Cohen's d instead of 0.0. `confirmatory_compare` gives
    a NaN `pval` a NaN q-value; the other test's q is unchanged. Zero spread is tested by exact
    equality: the computed SD of a constant 0.3 is about 1e-17, so two constant 0.3 groups kept
    `statistic` 0.0 and `pval` 1.0, and constant groups at 0.3 and 0.7 read t -2.2e16 and d
    -9.7e15. Constant groups at one value now read NaN, and at different values t -inf or
    +inf, `pval` 0.0 and d NaN, whatever the finite values; a paired difference that is one
    non-zero constant reads the same way, with d_z NaN. A group constant at inf or -inf, such
    as a silent channel in decibels, has no test and reads NaN.
  - `compare_multiple_groups` and `exploratory_multi` did the same for the ANOVA and
    Kruskal-Wallis tests, and reported `eta_squared` 0.0 for data with no variance. Both tests
    now report NaN with `significant_*` False, and an ANOVA with no estimate reports
    `df_between` and `df_within` as float NaN (`group_sizes` keeps the counts). `eta_squared` is
    NaN for data with no variance or with an empty group; with one observation per group and
    unequal values every deviation lies between groups, so `eta_squared` is 1.0 while the ANOVA
    itself is NaN. Both cases are decided by exact equality on finite data: constant groups at
    0.1 of sizes 3 and 4 reported `eta_squared` 2.29, and constant groups at distinct values
    1.0000000000000004.
  - `correlate` and `exploratory_correlate` already reported a NaN correlation for a constant
    input but kept `df` at `n - 2`; that block's `df` is now float NaN. A defined correlation
    keeps its integer `df`.
  - `shuffle_r2_ci` with a single-class label or a constant score returned `r2_observed` 0.0
    and `p_val` 1.0. Every field but `n_shuffle` is now NaN. Constancy is tested by exact
    equality, so a constant 0.3, whose `np.std` is 5.6e-17 rather than 0, is caught as a
    constant 0.5 is.
  - `cluster_permutation_test` reads a point's zero standard error from its data, compared
    exactly. The computed spread of a constant 0.3 is rounding residue, so a paired difference
    of 0.3 at every observation read t 1.8e16 where a constant non-zero difference is NaN, and
    two groups of 7 and 12 equal to 0.3 read t 3.3, enough to form a cluster at the default
    threshold, where equal constant groups read 0.0.
- **Standardisation takes a constant to 0.** The computed std of a constant 0.3 is rounding
  residue rather than 0, and dividing the centred values, the same residue, by it turned the
  constant into a column of ones. A constant column in `gpu_pca` and a unit with an unchanging
  rate in `compute_population_trajectory` each took a whole principal component; a constant
  row under `jrsa(standardize=True)`, a constant trial under `detrend='zscore'` (the `granger`
  and `granger_spectral` default) and a constant signal in the deprecated `granger_causality`
  entered the analysis as ones. Each is now exactly 0, on CPU and CUDA alike, whatever the
  constant's value. `compute_response_metrics` with the same baseline count in every trial
  read `response_zscore` about 1e15 in size (-2.1e15 for 7 spikes in 0.15 s over 20 trials)
  where no across-trial variance gives NaN; it is NaN. Constant model residuals read a
  Ljung-Box p of 0.0 and the warning `residual_autocorrelation_ljung_box_p<0.05`; the test is
  now not run, with `residual_whiteness_not_tested`.
- **`acquisition_channel` reads series wrapped in behavior containers.** An `EyeTracking`,
  `PupilTracking`, `BehavioralTimeSeries`, `Position` or `CompassDirection` container in
  `/acquisition` raised `AcquisitionNotFoundError` ("has no readable data array"), and its bare
  series name was not found, although `inspect` reported the series, its path and its rate. Only
  `LFP` was unwrapped. These containers now unwrap the way `LFP` does: by container name, bare
  series name or `container/series`, and a container holding several series raises
  `AmbiguousAcquisitionError`. A `FilteredEphys` container in `/acquisition`, which raised the same
  way when named by its container, is unwrapped too. `inspect` on an `NWBFile` with no file
  behind it unwrapped only `LFP`, so it reported these containers with no series, shape or
  layout, and left those in processing modules out, where `inspect` of the file reported them;
  both forms now report them alike. A series whose type carries no electrode
  region (every `TimeSeries` subtype except `ElectricalSeries` and `SpikeEventSeries`) has
  nothing to decide which axis holds channels, so its layout follows the NWB schema's time-first
  rule rather than a guess from which side is longer, in `acquisition_channel` and in
  `inspect`'s `layout`. An `ExternalLink` in `compress_fp32(select=)` that points into another
  file is refused: it opens a dataset there, and resolving it by name cast this file's dataset at
  the same path. One that points back into the source file is cast as an alias of its target.
- **`stream_npz_array` returns what NumPy returns for edge indices.** `slice_tuple=(-1,)`
  returned an empty array; it returns the last element. A negative step on an outer axis, with
  the fastest axis read whole, raised "Internal streaming error"; it returns the slice. An entry
  shorter than its header declared returned uninitialized memory; it raises `ValueError`. An
  out-of-range integer index returned an empty array; it raises `IndexError`.
- **`jrsa` converts its inputs by type.** It took `.data` from any input carrying one: a
  `scipy.sparse` matrix became its stored non-zeros (CKA 0.011 against 0.801, RSA NaN, no
  error), a CuPy array or a torch CUDA tensor raised, and a masked array lost its mask. Sparse,
  CuPy and torch inputs on any device now convert to dense host values, and a masked array
  with a masked element raises `TypeError`.
- **Skill routing rows and docstrings state what the call does.** Every routing row in
  `skills/` was checked by calling the function. Among the corrections: `compute_response_metrics`
  computes no peak rate or modulation index (also corrected on the spike-analysis page);
  `compute_psd` needs `axis=-1` for the input `vflip` expects; `spectral_tilt` and
  `aperiodic_fit` report `exponent` with opposite signs; `granger_causality` is deprecated;
  `resample_onsets` repeats onsets when there are too few; `apply_tight_auto_axis` floors the y
  axis at 0. The `event_onsets`, `save_and_seal`, `repair_lfp_trials` and `aperiodic_fit`
  docstrings no longer overclaim.
- **`unit_census_report` warns when `group_by` names a column the frame lacks.** The column
  was dropped silently, so the census was grouped by fewer columns than the call named. It is
  still dropped, now with a `UserWarning` naming it.
- **A fixed Granger order must be an integer >= 1.** `granger`, `granger_spectral` and
  `granger_causality` raise `ValueError` on `order=0`, a fraction, a bool or NaN. `order=0`
  used to fit a model with no history and return zero causality in both directions, which read
  as no coupling; `2.5` was truncated to `2` and `True` read as `1`. An integral float such as
  `3.0` is still accepted.
- **A `session_description` stored as a soft or external link to a valid dataset is read
  through** instead of raising `MissingRequiredNWBFieldError`, matching pynwb.
- **An atlas layer label is one location.** `parse_probe_areas` and
  `map_peak_channel_to_area` read every `/` as a boundary between two areas, so the label
  `VISpm2/3` became the areas `VISpm2` and `3`, and a unit on that electrode was reported in
  `VISpm2`. A slash followed by a field that does not start with a letter now continues the
  label before it; `V1/V2` still names two areas.
- **A series inside a container can be read by name.** On an `LFP` container holding several
  series, `acquisition_channel` told the caller to name the series and then raised
  `AcquisitionNotFoundError` for that name. A series name now resolves, bare or as
  `container/series`. A bare name that two containers hold raises
  `AmbiguousAcquisitionError` listing the qualified names; in processing modules it used to
  return whichever module came first.
- **Documentation figures and captions match what they draw.** Panel B of the decoding
  figure drew a curve manufactured from the AUC value and labelled it a ROC curve; it now
  shows the out-of-fold AUC and F1 the decoder returns. The spectral caption names the
  1/f-squared background the generator builds, and the quickstart caption names all six
  panels. The jRSA page no longer advertises a GPU path: `jrsa` computes on the CPU. Five
  figures that no longer matched their generator are regenerated, and a test now fails any
  figure that `docs/generate_figures.py` would draw differently. Every figure caption says its
  data are synthetic.
- **The `jnwb.vis` PSTH ribbon is named for what it is.** `plot_multi_condition_raster_psth`
  documented bootstrap CIs and draws mean ± 1.96 SEM across trials, clipped at 0 Hz; the
  package docstring claimed Clopper-Pearson error bars nothing computes. Both now say that
  every other interval is an input. A new page, "Plotly Figures", documents `jnwb.vis`.
- **One glossary.** A "Glossary" page defines operation and workflow, session and recording,
  contact and channel, electrode and electrodes table, and trial and epoch; every page uses
  those terms, and the documentation examples name a whole NWB file `session.nwb`.
- **Every cited method names the result jnwb implements.** `docs/references.md` is one table per
  topic, each row giving the source, the result implemented and the functions that implement
  it; a test holds the page and the docstrings to each other in both directions, and every DOI
  was resolved on 2026-09-23. Docstrings state where jnwb departs from a reference: `aperiodic_fit` without peak removal, the Morlet
  cone-of-influence default, the phase-slope jackknife unit, equal-weight multitaper averaging,
  NaN distance correlation for a constant input, and that `vflip` is not the published vFLIP.
  The Mitra and Pesaran citation is removed from `compute_multitaper_psd`.
- **Documentation states what it can support.** The fitted onset is described as moving with
  `tau_ms` on a graded rise rather than as the true takeoff time; the architecture page says the
  wheel installs the operations while documentation and tests live in the repository; the GPU
  line of the router skill names every function that computes on or records the device.
- **Figures follow the page's palette scheme.** Every documentation figure is drawn twice on a
  transparent background, for the light and the dark scheme, and each page shows the one that
  matches; the dark scheme's surfaces no longer paint the light scheme dark. The permutation
  figure's title names the paired sign-flip null it draws. The agent page lists all ten skills.
- **The architecture page draws its structure.** Four diagrams replace two tables and add two
  views: what defines, implements, verifies and routes to an operation; the four outcomes
  of a task as a decision; the path from an NWB session to a verified result; and the
  one-way dependency from a project to jnwb.
- **The fitted onset is not described as independent of smoothing.** The spike-analysis
  page, the `causal_exp_smooth` docstring and the spiking skill scope that property to a
  step response; on a graded rise the fitted `t0` moves with `tau_ms`, so onsets are
  compared only between traces smoothed with the same `tau_ms`.
- **`visual_qc.plot_unit_quality_distribution` labels each stability bar by its own class.**
  The labels followed the bar order of `value_counts()`, which sorts by count: 7 stable and 3
  unstable units plotted as 7 unstable and 3 stable, and 5 stable units as 5 unstable. Both
  classes are now always drawn, an absent one as zero. A units table without one of
  `firing_rate`, `snr`, `waveform_duration` or `quality` raised `AttributeError`; that panel is
  now left empty and titled as absent.
- **The transfer-entropy formula on the directed-connectivity page matches the code.** It
  conditioned the target's past on `l` and the source's past on `k`; `transfer_entropy` uses
  `k` for the target history and `l` for the source history, so a reader who set them from the
  page fitted a different model.
- **`compute_population_trajectory`, `PopulationAnalyzer.population_trajectory` and `gpu_pca`
  agree between CPU and CUDA when loadings tie.** The sign pin took the largest-magnitude
  loading by `argmax`, so among loadings tied in magnitude rounding chose the pivot, and the
  two devices round differently: with two z-scored features every loading ties, and `gpu_pca`
  pinned opposite signs on 32 of 200 matrices while a two-unit trajectory differed by 8.5 in
  one component on 4 of 60 sessions. Loadings within `sqrt(eps)` of the largest now count as
  tied and the lowest-index one is the pivot, on both devices.
- **The `jrsa` docstring, the jRSA page and the population skill state the direction of each
  directed metric.** `granger_ssr_ftest` and `transfer_entropy_histogram_nats` measure x2 -> x1,
  the reverse of `granger(X, Y).x_to_y`, while `phase_slope` is positive when x1 leads x2. No
  public text said so. The numbers are unchanged.
- **A shuffle that reproduces the observed split counts as at least as extreme.**
  `StatisticalAnalysis.permutation_test`, `shuffle_pvalue_unpaired` and
  `shuffle_pvalue_paired` recomputed the observed statistic in shuffled order, which can land
  an ulp below it and fail the `>=` count, so p came out too small: for 3 v 3 separated groups,
  whose exact two-sided p is 0.1, `permutation_test` gave p < 0.05 in 16 of 200 seeds, and one
  set of five positive paired differences gave `shuffle_pvalue_paired` its floor, 0.0002, where
  the exact p is 0.0625. Each comparison now allows the largest rounding difference two
  evaluations of the statistic can have, 8 eps times the sum of the absolute values. The two
  unpaired tests take that sum over the pooled values centred on their mean, because a
  difference of means ignores a common offset: the raw sum turned distinct splits into ties
  and gave p 1.0 against 0.487 at an offset of 1e10 times the spread.
- **`exact_sign_flip` gives the same p in any units.** It counted a null mean within an
  absolute 1e-12 of the observed one as a tie, so differences of order 1e-12, ordinary band
  powers in V^2/Hz, made every flip a tie: one set of twelve differences gave p 0.0049 in
  uV^2/Hz and 1.0 in V^2/Hz. The tie width is now the rounding bound above, which scales with
  the differences.
- **`TFRAccumulator` reports no estimate where no trial was valid.** `power()`, `mean`,
  `evoked()` and `itc()` returned 0.0 in cells whose count is zero, such as the samples
  `coi_mask` excludes in every trial, where `var()` and `sem()` already returned NaN. They are
  now NaN there too, matching `np.nanmean` over the masked per-trial power. Cells with at least
  one valid trial are unchanged. `mean` returns a copy, so `acc.mean[...] = x` no longer writes
  through. Its setter stores what it is given, so a reload may set `mean` before or after `n`,
  and `add_trial` and `merge` start a cell with no valid trial from zero, so `acc.mean =
  acc.mean` leaves those cells fillable.
- **A flat trace has no spectrum, at any level.** Welch removes each segment's mean, and for a
  constant such as 0.3 that leaves rounding residue rather than zero, which the `> 0` power
  guards read as a spectrum: `spectral_tilt` fitted an exponent, `harmonic_analysis` reported a
  fundamental, `band_power` against a flat 0.3 baseline returned 561 dB instead of raising, and
  `imaginary_coherency` against a flat channel gave `icoh_abs_mean` 0.17. A constant trace is
  now treated as the all-zero trace its detrended spectrum is, so these return what an all-zero
  trace returns: NaN tilt and fundamental, band power 0.0, a raise for the baseline, and NaN
  coherency, as for any constant channel.

### Deprecated

- **Calling `compress_fp32` or `convert` without `select=`.** It still casts the anchored LFP/MUAE
  preset and writes the same bytes, but emits `FutureWarning`; `select=` becomes required in
  0.2.7.
- **Indexing a 0-d `JRSAResult.p` or `q` with `[0]`.** It still returns the scalar in 0.2.6
  and emits `FutureWarning`; 0.2.7 removes it and `[0]` raises `IndexError`. Use
  `float(res.p)` or `res.p[()]`.
- **The `layer` column of `enrich_units_dataframe` and `get_all_units_metadata`.** It is an
  exact copy of `depth_class` and is removed in 0.2.7. A call that writes it emits
  `FutureWarning` (`get_all_units_metadata` once per call); pandas cannot warn when a column is
  read, so the warning fires at the call whether or not `layer` is used. Read `depth_class`.
- **The refractory test of `UnitAnalyzer.autocorrelogram`.** It was inverted: it took the
  Poisson upper tail of the count in one bin near 6 ms against the mean of the bins near 11 to
  15 ms, so an over-filled refractory bin read `is_single_unit=True` and a clean dip read
  `False`. A train in which every spike has a partner 6 ms later read as a single unit; a train
  with a 10 ms dead time did not. `refractory_period_violation`, `refr_count` and
  `baseline_count` are now `NaN` and `is_single_unit` is `None`, each call emits
  `FutureWarning`, and the keys are removed in 0.2.7. `acg`, `lag_times_ms` and `device_used`
  are unchanged. The single-unit check is `UnitAnalyzer.quality_metrics`, from inter-spike
  intervals under 2 ms.

## [0.2.5] - 2026-09-19

### Added

- **`jnwb.SKILLS_URL`, so an installed copy can say where the skills are.** The skills are
  not in the wheel and are not importable, which is the 2026-09-16 ruling and not an
  accident: a skill is read by a harness pointed at a directory, `site-packages` is the
  worst place to put something that has to be pointed at, nothing in `jnwb/` reads one, and
  a copy under `jnwb/` would be the second skill tree harness gate 2 forbids. What was
  missing was a way to find them from a `pip install`. The constant names the skills tree
  for the tag matching the installed version -- not a branch -- so an agent holding only
  the package finds the routing rows written against the API it is holding.
  `tests/test_skills_are_findable_from_an_installed_copy.py` holds the pointer to the
  version (read from the source, so a literal that happens to match today does not pass),
  to the repository the documentation names, and to the example printed in
  `docs/agents.md`; it also keeps a second skill tree from appearing and checks the graft
  against a real sdist whenever one of the current version is present, which is every CI
  run of the installed-wheel leg. Eight discriminating mutations all fail the suite.

### Removed

- **`pytest-cov`, `docs/requirements.txt`, and 625 lines of script nothing called.**
  `pytest-cov` was declared in the `test` extra and pulled onto all four CI cells on every
  push; there is no `addopts`, no `--cov` and no coverage configuration anywhere, so it was
  installed and never invoked. `pytest-xdist` was in the same position and stays, because
  the new installed-wheel leg passes `-n auto`. `docs/requirements.txt` held a
  byte-identical copy of the `[docs]` extra and was installed alongside it by
  `.readthedocs.yaml`; nothing compared the two, and `fail_on_warning: true` makes a drift
  a failed publish rather than a warning, so the extra is now the only source.
  `scripts/build_unified_review.py` (464 lines) and `scripts/reconcile_review_probes.py`
  (161) had no reference anywhere in the repository, and the root-freeze allowlist still
  exempted `jnwb-unified-rev.md`, the output of the first of them -- an artifact the
  changelog records as having been removed from the root. Both scripts and the exemption
  are gone. `tests/test_every_declaration_has_a_caller.py` records, per declared test
  dependency, the token that proves something invokes it, refuses a new declaration with
  no recorded caller, refuses a row for a package the extra no longer has, and refuses a
  script in `scripts/` that nothing else in the repository mentions. Nine discriminating
  mutations all fail the suite.
- **`CLAUDE.md`, so the repository rules file is the only repository-level instruction file.** The file
  held 215 bytes and no operative rule: it pointed at the repository rules file and said not to keep a
  second rule set there. The repository rules file pointed back, claiming `CLAUDE.md` "carries phase and
  policy" -- a statement about a file that carried a pointer. Two files describing each
  other is a fork waiting to happen, so the one operative instruction, single authority,
  is now stated in the repository rules file itself and the file is gone from tracked state. It is
  git-ignored rather than forbidden, and stays on the root-freeze allowlist, so a
  contributor's own copy neither lands in the repository nor trips a gate.
  `tests/test_single_agent_instruction_file.py` holds all of that: no tracked root
  instruction file besides the repository rules file (`CLAUDE.md`, `GEMINI.md`, `COPILOT.md`,
  `.cursorrules`, `.windsurfrules`), the ignore rule resolves, and no live surface cites
  the deleted file as a source of rules.
- **`add_tool`, and with it the MCP server's ability to write code into its own
  install.** The tool took Python source from a caller and appended it to
  `jnwb/mcp_server/custom_tools.py`, resolved as `Path(__file__).parent`, which on an
  ordinary install is `site-packages`. Validation was `ast.parse` plus "contains a
  function definition", so module-level statements in the submitted source were written
  verbatim and would run on import; the entire boundary was `ALLOW_DYNAMIC_TOOLS=1`. It
  also never worked: nothing imports `custom_tools`, so the tool it registered did not
  load at any restart and its "Please restart the MCP server" message was false every
  time. It was documented nowhere -- `docs/agents.md` described three tools and said "all
  of them ingest" while `mcp.list_tools()` returned four and `jnwb.mcp_server.__all__`
  carried five entries. A code-writing primitive that no surface claims, cannot function,
  and is one import away from executing caller-supplied source is removed rather than
  documented: `meta_tools.py` and `custom_tools.py` are gone, and the five tests that
  exercised the tool went with them.

### Fixed

- **The five declared return shapes are now checked by calling the function.**
  A wrong return shape in a docstring is invisible from inside: the array is whatever shape
  the code makes it, every test of that array passes, and only a reader building the next
  step from the documentation is misled. `tests/test_declared_return_shapes.py` checks the
  three that can be constructed (`bin_spikes`, `detect_band_outliers`, and
  `laplacian_reference` in the axis module) with dimensions chosen mutually distinct, so a
  transposed return fails rather than coincides. `build_time_resolved_matrix` and
  `compute_population_trajectory` take a live NWB session and are not constructible in the
  suite; the module asserts that they still declare a shape and still take a session, so the
  gap is stated rather than implied by their absence, and a sixth function that starts
  declaring a return shape fails until it is covered or named. Five discriminating
  mutations, all killed.

- **A skill routed one estimator and the default call computed the other.**
  `skills/jnwb-connectivity/SKILL.md` routed `cross_modal_comparison` as a best-lag
  correlation, showed `bin_ms=None` in the routing signature, and told the reader to "Read
  `lag_corrected_pvalue`, not the parametric p". Called exactly as routed it returns five
  keys and `lag_corrected_pvalue` is not among them: the frequency/trial-reduced series are
  plain 1-D arrays of unknown bin width, so `lag_range_ms` cannot be converted to a sample
  shift and a single zero-lag correlation is computed instead, with `n_permutations` and
  `rng` accepted and unused. An agent following the skill reached for an absent key, having
  been told in the same sentence not to trust the one that was present. The function's own
  docstring and its `interpretation` field were already explicit that `bin_ms` selects
  between two estimators -- the disagreement was between two faces, not inside the code --
  so the skill row was rewritten to describe both and
  `tests/test_cross_modal_comparison_faces_agree.py` pins the behaviour each face has to
  describe. Reverting the row to its exact previous wording fails two of the new tests; a
  third earlier version of one of them did not, because it looked for `bin_ms` in the whole
  row, where the leading signature always carries it.

- **The axis specification declared the convention two of ten functions use.**
  `docs/10_operation_specifications.md` section 5 gave one blanket order for continuous
  signals, `(n_times, n_channels)`. Of the ten exported functions taking a 2-D continuous
  signal, eight are channel-major -- `bipolar_reference`, `laplacian_reference`,
  `channel_correlation_matrix`, `current_source_density_1d`, `voltage_curvature_1d`,
  `vflip_from_lfp`, `xflip`, `zflip`, the spatial, re-reference and depth family -- and only
  `compute_psd`, whose `axis` argument selects the order explicitly, and `epoch_continuous`
  follow the declared one. The line is consulted exactly when a function's own docstring is
  silent, and a transposed continuous signal is not a loud failure: `laplacian_reference` on
  a probe with many channels returns an array of the expected shape holding a spatial
  derivative taken across time, raising nothing and warning nothing.
  `tests/test_axis_convention_matches_the_specification.py` pins the convention by executing
  the functions rather than by reading their docstrings, since a docstring is one more face;
  two further tests fail if a function changes sides without the exception list changing
  with it. Seven of eight discriminating mutations are killed; the survivor is the
  majority-count backstop, which by construction only fires on a wholesale shift and leaves
  a single function flipping to the exception list pinned beside it. An earlier harness
  reported six kills it had not made: it passed bare test names as pytest selectors, every
  test in the module is a method on a class, so nothing was collected and the non-zero exit
  was read as a failure. The corrected harness runs every selector against the clean tree
  first and refuses to report a verdict for one that does not name a passing test.

- **Two exported functions computing one estimand answered 0.75 and 0.0.**
  `majority_baseline(labels)` and `fold_majority_baseline(y_train, y_test)` both document
  the accuracy of predicting the majority class, so handed one label set as both folds they
  compute the same quantity. On eight labels of which six were NaN the first returned 0.75
  and the second 0.0. `np.unique` collects NaNs into a single group, so `majority_baseline`
  counted "missing" as a class and scored the absence itself, while `fold_majority_baseline`
  selected that same NaN as the majority class and then tested it with `y_test == nan`,
  false everywhere. Both now refuse a non-finite label, naming how many of how many are
  missing: neither answer was right, and accuracy of predicting the majority class is
  undefined when some labels name no class. Inexact dtypes only, so string and object labels
  reach `np.unique` exactly as before, and the empty-label NaN that 05-36 chose is unchanged.
  `nested_cv_linear_svm` is not affected and never was -- scikit-learn rejects a NaN `y`
  before a baseline is computed, which the new tests record rather than change. Seven
  discriminating mutations, all killed.

- **Eighteen estimators whose returned numbers no test constrained.** 22 mutations, each
  preserving shape, keys and dtype and changing a returned number, were run against the
  whole suite; 18 survived all 2679 tests. Among them: `compute_psd` returning a spectrum
  instead of a density, `spectral_tilt` fitting its frequency axis in log2, the Laplacian
  kernel rescaled, spike mutual information reported in nats, network density dividing by
  n^2, all three Granger statistics in log2, the Miller-Madow correction added in the wrong
  unit, Cohen's d halved, eta-squared dropping its group-size weight, the bootstrap's alpha
  left unhalved, `coef_rows` reading its upper bound into `ci_lo`, the response p-value
  turned one-sided, the smoothing kernel's ms-to-bin conversion halved, the PSTH's rate off
  by the ms-to-s factor, the pooled MAD multiplied by 1.4826, and trial repair substituting
  a mean where the median is specified. `tests/test_estimator_values_are_pinned.py` pins
  each to an oracle independent of the code under test -- closed forms where one exists
  (v_i = i^2 gives a discrete Laplacian of exactly -1; groups 1..5 against 3..7 give
  d = -2/sqrt(2.5); four trials at 0/1/3/4 give a pooled MAD of exactly 1.5), analytic
  identities where none does (Parseval, MI(x, x) = H(x), the normal survival function,
  Geweke's decomposition tying spectral Granger to the time-domain value), and, for two,
  a quantity the same call already computes by a path the mutation does not touch. All 18
  mutants are killed by the test written for them, with the unmutated control passing and
  every source digest identical before and after.
- **Three generators wrote a different file on each half of the CI matrix.** `write_text`
  without `newline=` emits `os.linesep`, so `scripts/generate_api_md.py`,
  `scripts/benchmark_import.py` and `scripts/calibrate_vflip.py` produced CRLF on Windows
  and LF on Linux for six tracked files. With `core.autocrlf` false and no `.gitattributes`
  those bytes are the blob, so regenerating on the other platform rewrote every line.
  `check_api_md_is_generated` compares `read_text` output, which normalises endings, so the
  drift gate stayed green either way. The five write sites now pin `newline="\n"` and the
  six files are converted, content byte-identical;
  `tests/test_generated_files_are_byte_stable.py` reads bytes throughout, because a check
  written with `read_text` cannot see this class of defect at all. It reads them from the
  index rather than from disk: the Windows CI runners leave `core.autocrlf` at its Windows
  default of true and rewrite LF to CRLF on checkout, so a working tree's endings are a
  property of the checkout and not of the repository. What has to agree across the matrix
  is what is stored.
- **A wall clock read once under contention could fail an unrelated test.**
  `test_the_probe_agrees_with_an_independent_wall_clock` timed two fresh imports once each
  against a 1.6x threshold, and failed once in 22 full-suite runs under `pytest -n auto` on
  24 cores. In a mutation sweep that reads as a kill charged to whatever was mutated. It
  now retries: the instrumentation defect it exists for costs 3.33x on every repetition and
  still fails all three attempts, while one unlucky sample no longer fails at all.


- **Three gaps on a pipeline that can upload to PyPI.** The workflow declared no
  `permissions` floor, so every job inherited the repository default while two of them ask
  for `id-token: write`; `permissions: {contents: read}` is now set at the top and only the
  two publish jobs raise it. It declared no `concurrency`, so two pushes in quick
  succession ran overlapping publish-capable pipelines; runs are now grouped per ref, and
  cancellation is disabled for tags and releases, because cancelling a run mid-upload is
  the failure the grouping exists to prevent rather than a cost worth paying for a shorter
  queue. And both publish steps used `pypa/gh-action-pypi-publish@release/v1`, a mutable
  branch on a step that mints an OIDC token for this project; both are pinned to
  `dc37677b2e1c63e2034f94d8a5b11f265b73ba33`, the commit `v1.14.2` tags, with the version
  in a comment beside it so the pin can be read and updated. `workflow_dispatch` defaulted
  to `testpypi`, so pressing Run workflow without reading the form published; the default
  is now `none`, and the test checks the trigger condition as well as the default, since a
  default that no job reads would prove nothing.

  The publication ordering in `artifacts/fact_stack.md` -- validate on `main`, tag, GitHub
  Release, production PyPI -- is untouched, and the tests that hold it still pass. Ten
  discriminating mutations, one per change plus the ways each could be half-made, all fail
  the suite.

### Fixed

- **Five docstrings described code other than the code under them.**
  `scripts/harness_gate.py` listed twelve gates while its runner printed thirteen, and its
  entry for gate 2 still read "Protected path safety" long after that check became
  skill-tree uniqueness. `scripts/mkdocs_version_hook.py` cited `>=3.12,<3.13` while
  `pyproject.toml` requires `>=3.12` and gate 8 fails the build on any `<` in that
  specifier -- the comment named the exact upper pin the harness exists to forbid.
  `jnwb/connectivity.py` claimed explicit `N - p` divisors while `_residual_variance`
  returned `RSS / N` and ignored the `n_params` argument it took; the maximum-likelihood
  convention is deliberate, so the line is corrected and the dead parameter removed from
  the signature and both call sites. `jnwb/artifact_detection.py` named its second and
  third returns a correlation summary and an amplitude when both are robust z-scores, so a
  reader took element seven for an amplitude in the signal's own unit -- measured, 332.40
  against a true max |amplitude| of 54.21; the pages and the tests already called them
  `corr_z` and `amp_z`, and only the docstring did not. `jnwb/tfr_accumulator.py` described
  float64/complex128 accumulation, which is accurate, and said nothing about `write`
  halving every dtype on the way to disk, so a summary that has been through HDF5 carries
  single-precision sufficient statistics and merges to that tolerance rather than
  float64's.

  `tests/test_module_docstrings_match_their_code.py` checks each claim against the thing it
  is a claim about: the runner's own numbered gate list and the function each number calls,
  the value `tomllib` reads from `pyproject.toml`, the parsed body of `_residual_variance`,
  the names in the return statement, the dtypes in the `write` and `__init__` calls. It also
  sweeps every module in `jnwb/` for a `Returns (...)` line promising a different count than
  the code returns, which is the part of such a claim that can be checked without knowing
  what the function means. Eleven of fourteen discriminating mutations fail the suite; the
  three that survive are leaf assertions inside a test -- a comparison tautologised, a
  measured premise, a sweep floor -- which only a duplicate of themselves could catch.
  Seven gate entries were reworded to name their own check, because "Repository root
  freeze" and "Documentation completeness" share no identifying word with
  `check_root_allowlist` and `check_public_symbols_documented`, and a check that cannot
  tell those apart passed the gate 2 entry on the word "tree".

  One correction and one repair to work committed an hour earlier. The report's
  `tfr_accumulator` claim does not reproduce as stated: line 1 promises accumulation, and
  accumulation really is float64/complex128; what was undocumented was the persistence
  downcast, which is a defect of the same kind and is now written down. Separately,
  `test_every_allowlisted_file_either_exists_or_is_deliberately_ignored`, added with the
  gate repairs, asked whether an allowlisted root file exists. It passed here on a
  `.coverage` left over from before `pytest-cov` was removed and failed on all four CI
  cells, which check out clean. It now asks whether the entry names a tracked file, which
  is what the allowlist is claiming; a working tree's untracked residue is not that.

### Fixed

- **Nothing resolved what the repository rules file and the two stacks point at, beyond the paths one
  test already swept.** A registry goes stale silently: the file that points at other
  files can name something that is gone without ever erroring.
  `tests/test_pointer_documents_resolve.py` adds the four sweeps that were missing --
  every `§N` cross-reference in the repository rules file names a section it defines, the section
  numbers run contiguously from zero so a reference cannot survive the deletion of what
  it pointed at, every file named without a directory matches a tracked file, and every
  path the fact stack cites resolves. It also mechanizes the repository rules file section 2 rule
  that the todo stack holds only work not yet done, which is what the completed-work
  table that had accumulated there broke. Each sweep is a function over text rather than
  a loop inside a test, so every one is driven twice: over the live document, where it
  must find nothing, and over a document built to carry the defect, where it must find
  it. Ten discriminating mutations all fail the suite.

  Two corrections. The item's evidence -- `grep -rn "todo_stack" scripts/ tests/`
  returning one hit, and the repository rules file pointing at a deleted item -- is superseded: four
  test modules reference the stack today, `test_agents_md_recipes.py` already resolves
  every directory-prefixed path the repository rules file cites and already asserts the specific dead
  pointer is gone, and the section the item names does not exist in the document, which
  now runs `## 0.` to `## 10.` with no subsections under 4. Second, the item asked for
  every path in both stacks to resolve. Not done for the todo stack, and the check would
  be wrong: the stack is a record of findings as well as a plan, and eight of the paths
  it cites are files a finding caused to be deleted -- `docs/requirements.txt`, removed
  one item earlier, is named in the note recording that removal. Resolving them would
  mean deleting the evidence. The fact stack, which carries no such record, is swept in
  full.

### Fixed

- **Nine of the thirteen preflight gates passed the tree they exist to reject.** Each
  was a presence or substring check standing in for behaviour, and each was confirmed by
  building the tree and watching it pass before anything was changed. Gate 11 asked for
  an `__init__.py`, but since PEP 420 a directory holding `.py` files and no `__init__.py`
  imports as a namespace package -- `importlib.util.find_spec` resolves it with
  `origin is None` -- so the shape that produced JNWB-002, 88 of 190 importing files
  taking the wrong copy of a user project, reproduced green; it now tests importability
  and skips `.venv`-class directories, whose other packages are not this tree's problem.
  Gate 13 accepted a README stating the three NWB entry points are REMOVED, nine tutorials
  whose entire body is `raise SystemExit`, and a nav line commented out of `mkdocs.yml`:
  it now requires a call rather than a mention, parses each tutorial and rejects a
  module-level raise or a missing `main()`, and reads the nav through `yaml.safe_load`
  instead of matching the file as text. Gate 7 passed a `pyproject.toml` carrying
  `version = "0.0.1"` whose `attr` binding sat inside a comment, because the binding was
  searched for anywhere in the file and the declared version was never compared to
  anything; it now loads the file with `tomllib` and compares. Gate 8 guarded all three of
  its blocks with `if <file>.exists():` and no `else`, so an empty directory passed the
  Python-policy gate; a missing file is now a violation. Gate 3's drive-letter allowlist
  covered `C:` and `D:` only, which exempted exactly the paths in use on the machine that
  runs it -- a test pinned to `E:/analysis/derived/session.nwb` passed -- and now matches
  any drive. Gate 2 checked one hardcoded path, so a duplicate skill tree at `jnwb/skills/`
  or `docs/skills/` passed; it now finds every `SKILL.md` in the tree and requires it to be
  under `skills/`. Gates 5 and 10 and `tests/test_docs_links.py` all globbed `docs/*.md`
  non-recursively and so read none of the nine live pages under `docs/tutorials/`,
  reproduced by planting a `jnwb==0.0.9` pin there and watching the version gate pass.
  Gate 4 allowlisted three one-off audit directories that outlived the audit.
  `tests/test_gates_reject_the_trees_they_passed.py` rebuilds one adversarial tree per
  repaired gate and asserts both directions, since a gate that rejects everything is as
  useless as one that rejects nothing; fourteen discriminating mutations, one per repair,
  all fail the suite. `check_protected_paths` shipped with no caller and pointed at another
  repository's paths, and is removed.

  Four corrections to the report that prompted this. Gate 4 carried three stale entries,
  not four. Gate 5's two other defects -- credit from the generated `docs/api.md`, and
  substring matching crediting `events` to a page that only says `event_onsets` -- were
  already repaired by the 05-41 work, which excludes the generated reference and matches
  whole words; the non-recursive glob was all that remained, so the gate was widened rather
  than retired. Gate 8's PASS line was said to claim agreement over a classifier set
  including 3.13 while CI omits it, but the line names the two sets separately
  (`classifiers [...], CI covering [...]`) and claims nothing about 3.13 being tested.
  Of the four checks said to ship without ever running, three --
  `validate_receipt_provenance`, `check_logarithm_last_rule` and `check_modality_isolation`
  -- are exercised by `tests/test_harness_adversarial_gates.py`; only
  `check_protected_paths` was dead.

### Changed

- **Nine dependency floors named releases that cannot be installed on any interpreter
  this package supports.** `requires-python` moved to `>=3.12` while the floors stayed
  where an older support window had left them, and nothing ever resolves a floor in
  practice, so no install tried. `scipy>=1.8.0` was the plainest contradiction: that
  release declares `requires_python '>=3.8,<3.11'`, which excludes the interpreter
  `pyproject.toml` requires, and it also predates `scipy.stats.false_discovery_control`,
  which `jnwb/statistics.py` and `jnwb/connectivity.py` call. The other eight ship no
  cp312 or pure-python wheel at all -- `numpy 1.22.0` ships cp38 through cp310, `pyyaml
  6.0` stops at cp311. Each floor is now the oldest final release carrying a wheel a 3.12
  can use, read off the index rather than chosen: numpy 1.22.0 -> 1.26.0, scipy 1.8.0 ->
  1.11.2, pandas 1.4.0 -> 2.1.1, h5py 3.6.0 -> 3.10.0, matplotlib 3.5.0 -> 3.7.3,
  scikit-learn 1.0.0 -> 1.3.1, statsmodels 0.13.0 -> 0.14.0, torch 1.12.0 -> 2.2.0 and
  pyyaml 6.0 -> 6.0.1. Resolved versions do not move: every environment in use already
  sat years above these floors, which is why the contradiction went unseen.
- **The release gate checks every declared floor against the index before it builds
  anything.** STEP 0c reads all 23 floors from `pyproject.toml` and derives the
  interpreter tag from `requires-python` rather than writing `cp312` down, so the check
  cannot outlive the support window whose movement produced this drift. `>=` is read as a
  lower bound, so the release checked is the oldest one *satisfying* the floor:
  `pytest-xdist>=3.0` resolves to 3.0.2, and there is no 3.0 -- an earlier draft asked the
  index for the literal floor string and reported the 404 as a missing release, which is a
  fact about URL spelling. An unreachable index reads as unverified, not as clear, with
  one named override (`JNWB_SKIP_INDEX_CHECK=1`).
  `tests/test_dependency_floors_are_installable.py` drives the pure functions with stubbed
  metadata so the same answers hold offline, records the oldest cp312 release of each
  pinned package so lowering a floor fails in the suite rather than at release time, and
  asserts the check is actually called from `main()` before the build step.
- **Two thirds of the public API was reachable from no routing row.** 81 of 155 exported
  symbols were mentioned by no skill, and the gap was not a long tail: the whole laminar
  depth subsystem (`vflip`, `vflip_from_lfp`, `xflip`, `label_layers`,
  `current_source_density_1d`, `voltage_curvature_1d`, `aperiodic_fit`),
  `cluster_permutation_test`, the spike mutual-information family, `cross_modal_comparison`
  and the half-open bin family that exists to prevent the double count
  `docs/common_mistakes.md` section 2 describes. A probe for "assign cortical layers" or
  "compute CSD" matched no trigger in the tree. 44 rows were added across six skills, each
  signature read off `inspect.signature` rather than retyped, and the root router gained a
  laminar delegation line. 111 symbols now carry a row; the remaining 44 are exceptions,
  `jnwb.ontology` types, result containers, analyzer facades, constants, the `io` alias and
  one undocumented internal -- each excluded by category, with the category's claim
  asserted.
- **The repository rules file §8 now requires a public API change to update the routing rows in the same
  commit.** The section required `CHANGELOG.md` and a deprecation path and said nothing
  about the 65 rows in `skills/` that hardcode signatures. That single gap produced every
  defect in the routing matrices.
- **The routing check did not see dotted rows at all.** Its pattern was `` `jnwb\.(\w+)\(``,
  which does not match `jnwb.StatisticalAnalysis.exploratory_compare(...)`, so the four
  `StatisticalAnalysis` rows were never checked -- found by writing one with the arguments
  in the wrong order and the wrong default and watching the suite pass. It resolves dotted
  attributes now and asserts it matched at least 65 rows.
- **The test that existed to catch those rows checked only that the names exist.**
  `test_skill_routing_parameter_names_match_runtime` asserted `pname in sig.parameters`
  and nothing else, so the swapped `paired_fire_prob_test` row passed it: all four names
  it gave are real parameters. Its regex could not span a nested parenthesis either, so it
  silently skipped the 7 rows carrying a tuple default -- `assign_outer_folds`, `zflip`,
  `wpli`, `imaginary_coherency`, `spectral_tilt`, `apply_tight_auto_axis` and
  `save_figure_suite` -- and a row that is not matched is not checked.
  It now walks balanced parentheses, matches positional arguments against their position
  in the signature, rejects a keyword-only parameter passed positionally, requires every
  parameter that has no default to appear, and compares each stated default to the live
  one. It asserts it matched at least 61 rows, so a regex that stops matching fails rather
  than passing quietly. Two notations are honoured rather than flagged: `rng=...` says
  "pass something here" and states nothing about a default, and
  `scheme="within_group"|"global"` states admissible values, which is routing
  information. Seven discriminators kill, one per corrected row.
- **The documentation site stopped addressing contributors.** About a sixth of the
  published words were rules for changing `jnwb`, on the user navigation.
  `docs/10_extending_jnwb_and_verification.md` was 117 words whose own first sentence
  called it a pointer; three of its four commands are the checks `CONTRIBUTING.md` lists,
  its MCP line points at `agents.md`, and its domain-package paragraph is the boundary
  invariant in `docs/01`. It had drifted inside that loop, saying "gates 1-12" where the
  runner prints 13. It is deleted. `docs/11_extending_and_development.md` sections 1-8 --
  what belongs in the library, naming and typing rules, the probe classes a test must
  cover, the root allowlist, the development flow -- move into `CONTRIBUTING.md`, which
  had been saying those rules lived in `docs/11` while `docs/11` said the mechanics lived
  in `CONTRIBUTING.md`.
  Section 9 is not contributor material and did not move there. 9.1 fixes the RNG, device,
  failure-state, shape and unit conventions every public function holds to, and 9.2 is the
  per-operation table: for several estimators the only statement anywhere of what the
  result type carries and what happens when a fit cannot be supported. Both are now
  `docs/10_operation_specifications.md`, a page of its own on the nav, moved as bytes with
  their heading levels rebased.
  `api.md` was listed twice, as "Public API" and as "Full Surface Contract"; the second
  group held nothing else and is gone. `docs/01` cited the test file that enforces the
  boundary invariant and `PLACEHOLDER-DUMMY`, an internal scaffolding marker; `install.md`
  cited a gate number in `scripts/harness_gate.py` and the test file that verifies deferred
  imports. All four name files that ship in neither the wheel nor the sdist.
- **The xFLIP calibration record can be regenerated, and now is.**
  `xflip_calibration_0.2.3.md` was produced under 0.2.3 with no generator, so its numbers
  could not be reproduced or rechecked, and two changes had already invalidated them:
  0.2.4 made `xflip` reject a zero-variance channel rather than report its correlation as
  0, and 05-07 found the smooth-gradient drop gate was skipped on the `contiguous=False`
  path, so the null rates were conditional on a setting the document did not name. It is
  replaced by `scripts/calibrate_xflip.py`, `xflip_calibration_0.2.5.md` and a raw JSON
  bound to a SHA-256 over `xflip` and every module-level function in `jnwb.laminar` it can
  reach. Changing any of them without rerunning the generator now fails
  `tests/test_xflip_calibration_receipt.py` -- verified against both `xflip` itself and
  `_compute_contrast`, a helper it reaches but never names, which is the case that
  defeated the vFLIP record when its hash covered one function.
  Most cells reproduce. Two moved and are read rather than only reported: `ar_noise` is
  0.067 against the old 0.033, above the nominal alpha, though 2 of 30 sits inside the
  binomial interval for a true 0.05; and `smooth_spatial_gradient` has median, min and max
  omnibus p all at the 1/201 floor, so every gradient is maximally significant under the
  permutation test and the 0.000 acceptance rate is produced entirely by the
  boundary-drop gate. A reader seeing only the rate would conclude the opposite of what
  05-07 established. The record also records the operating point the old one left
  unstated -- surrogate count, minimum block size, alpha, samples per channel -- and what
  it does not cover. Regenerating it twice produced identical numbers.
- **Four null-rate assertions say what they enforce.** `fpr = accepted / 15` with
  `assert fpr <= 0.05` is satisfied only by zero acceptances, since one is 0.067, and the
  AR test's 0.07 admits exactly one. Written as rates they look like bounds with slack;
  they are exact counts, and relaxing 0.05 to 0.06 would change nothing. They are counts
  now, with the rate they stand in for measured at 30 seeds in the record. No outcome
  changes and no mutation separates the two spellings: this is a statement repair.
- **`tests/test_docs_smoke.py` was green throughout.** Its ten tests hand-transcribe the
  documented workflows rather than reading the pages, so six documented calls could raise
  `TypeError` while it passed -- the same second-copy pattern 0.2.5 removed from
  `tests/test_readme_smoke.py`. It is left alone here and carried to the independent pass
  as a known unknown; nothing has measured whether it holds failure classes the new
  parse and execute checks do not.
- **A comparison against a package that is not installed now says so.**
  `test_area_resolution_is_identical_with_and_without_omission_importable` runs jnwb in
  two subprocesses, one with `omission` blocked, and asserts they agree. The blocked arm
  proves its own block took effect; nothing proved the *unblocked* arm could import what
  it was comparing against. Where `omission` is absent, as here, both arms ran identical
  code and the test passed by comparing jnwb to itself. It now skips explicitly when
  `omission` is not importable. Deleting it was rejected: the comparison is real wherever
  the dependency exists, and a skip converts a false pass into declared non-execution
  rather than removing the coverage.
- **One of two byte-identical `__all__` completeness tests is gone.**
  `tests/test_api_surface.py::test_public_exports_resolve` and
  `tests/test_jnwb_frozen_boundary.py::test_jnwb_all_symbols_resolve` evaluated the same
  expression under the same assertion, so no mutation could separate them. The
  frozen-boundary copy is kept, because its comment records why `__all__` completeness
  belongs to the 0.2.x freeze contract.
- **`TestParallelMap` was not spending its time squaring integers, and it keeps its
  `n_jobs=32`.** The class costs 14.9-15.2 s over three runs, close to the 18.45 s
  reported, but not for the stated reason, and the waste it was reported to contain is
  not there. `parallel_map` dispatches
  `n_chunks = min(len(items), workers * chunks_per_worker)` chunks (`_parallel.py:103`),
  which is 2 for the 2 items in `test_more_workers_than_items` whatever `n_jobs` says,
  and loky spawns a worker per task, so `n_jobs=32` never started 32 interpreters.
  Measured back to back under the same load, 32 against 4 is 7.47 s against 6.66 s per
  isolated run -- 0.81 s of executor construction, not 28 avoided interpreter starts.
  An earlier 3.49 s figure for that test came from `--durations` taken while two
  unrelated jobs were running on the same machine. 0.81 s does not pay for losing an
  incidental case -- 32 also exceeds this machine's 24 CPUs, which 4 does not -- so the
  test is unchanged. The remaining 7.5-7.8 s is `test_chunking_covers_every_item_exactly_once`,
  which buys boundary coverage at, below and above `n_jobs` and is what the class is for.
- **Five copies of the dict-access shim became one `jnwb._dictlike.DictAccessMixin`.**
  The five classes above now declare the mixin instead of each carrying the pair, so the
  fix above landed once rather than five times. Read access only: these are records of a
  computation, not mappings to build, so there is no `__setitem__` and no iteration, and
  each class keeps its own `to_dict()`.
- **`_with_nwb` has one definition.** It was byte-identical in `jnwb/nwb_events.py` and
  `jnwb/nwb_inspect.py`, annotated with two aliases -- `NWBInput` and `InspectInput` --
  that spell the same type, over a `PathLike` that was also written out twice. All three
  names now live in `jnwb.nwb_io`, which both modules already imported `nwb_read_io`
  from. `jnwb.nwb_inspect.InspectInput` remains as an alias of `NWBInput`. The two
  module-local `PathLike` aliases are gone; `jnwb.nwb_io.PathLike` is the same type, and
  no importer of either copy exists anywhere in this repository or the workspace.
- **`channel_correlation_matrix` and `trial_correlation_matrix` share their body.** Both
  were `np.corrcoef(np.asarray(x, dtype=float))`; both now call one private
  `_pearson_rows`. Both public names are kept, because the difference between them is
  what a row means, not what is computed.
- **`tfr_dir`, `meta_dir` and `conndb_dir` share their body.** Three copies of the same
  six lines, differing only in which three constants they named, now pass those three
  constants to one `_configured_dir`. Each keeps its own docstring naming its own
  variables. Merging them exposed a gap: the documented order
  `override > $JNWB_*_DIR > $OMISSION_*_DIR (deprecated)` was tested for `nwb_dir`, which
  has its own body, but never for these three -- a mutation making the deprecated
  variable win passed the whole suite. It is tested now, for all three.
- **The `statistics.py` forwarders say which way they point.** `clopper_pearson`,
  `clopper_pearson_ci`, `mann_whitney_p_floor` and `exact_sign_flip` forward from
  `StatisticalAnalysis` to the module-level implementation; `fdr_correct` runs the other
  way, module to class. The direction could not be inferred from either side and is now
  stated in each summary. No delegation was redirected: changing one would move results
  for callers of the other spelling.
- **`CANONICAL_VFLIP_BANDS` is now the source of the bands, not a third copy of them.**
  The constant had no references, and deleting it would have been the wrong direction:
  the same two intervals were written out as literal defaults in `vflip` and
  `vflip_from_lfp`, so one fact was maintained in three places. The defaults now read
  from the constant. **No value changes** -- (8.0, 30.0) and (50.0, 150.0) either way --
  and the vFLIP calibration was rerun to prove it: the record's `estimator_sha256` moves
  because `vflip`'s source did, and every other field in
  `vflip_calibration_0.2.4_raw.json` is identical across 30 seeds, every null and
  alternative family, and every sweep.
- **`jrsa` no longer defaults to every core, which was making it slower.** It was the
  only public function in the package overriding `n_jobs`'s documented default of 1, and
  the override cost more than it bought: measured one call per interpreter on a 40x6
  input with the documented default of 1000 permutations, `jrsa(x1, x2)` ran 10x to 24x
  *slower* with `n_jobs=-1` than serial. The cause is not joblib. Starting 24 workers for
  a callable that closes over nothing takes 0.77 s; doing it for a callable the workers
  must import this package to unpickle takes 4.47 s, because each worker pays
  `import jnwb` -- 1.79 s in a fresh interpreter -- first. Every parallel call site in
  this library passes such a callable, so no small input can repay it, and the break-even
  is roughly five seconds of serial work rather than the one second `_parallel.py`
  claimed. A 400x60 input with 10000 permutations is past it: 10.8 s serial against 5.6 s
  on all cores. The default is now 1 everywhere, `jrsa` included; pass `n_jobs=-1` to opt
  in. **No number changes** -- `n_jobs` is a speed knob, and the statistic and p-value are
  bit-identical between the old default and the new one on identical input and `rng`.
  Benchmarks that call twice in one process will not reproduce the old cost, because the
  second call reuses the pool and takes about 0.04 s.
- **Gate 5 no longer counts the generated reference.** It searched every `docs/*.md`,
  `docs/api.md` included. Since `api.md` is generated from `jnwb.__all__`, the gate
  asserted that every export appears in a file guaranteed to contain every export: it
  could not fail, and it did not, while twelve symbols were documented nowhere a reader
  would look. It now excludes `api.md` and matches whole words, so a page that documents
  `AlignedDataset` is no longer credited with documenting `Dataset`.
- **`inspect` answers with one schema, whichever way it is called.** `inspect(path)` was
  an h5py walk and `inspect(nwb)` a pynwb walk, written independently, and for the same
  file they disagreed: the file form carried `data_path` and `layout` and the object form
  did not; an interval table had four columns from the file (`codes`, `id`, `start_time`,
  `stop_time`) and three from the object, because `to_dataframe()` makes `id` the index;
  and `codes` was dtype `object` from one and `str` from the other. An `NWBFile` that was
  read from a file is now described by that file, so passing an open handle -- the
  documented way to avoid reopening -- gives the same dict as passing the path. An
  `NWBFile` with no file behind it is described from its arrays in the same schema, and
  now includes its `trials`, `epochs` and `invalid_times` tables, which are not in
  `nwb.intervals` until the file has been written and read back. Every entry carries
  every key in `jnwb.nwb_inspect.CONTINUOUS_KEYS`, `None` where the value is unknown,
  rather than a key set that varied with the file's contents.
- **A continuous container holding several series is a question, not an answer.** An
  `LFP` container wrapping `lfp_alpha` (1000 Hz) and `lfp_beta` (500 Hz) now reports
  `series: ["lfp_alpha", "lfp_beta"]` with `rate_hz`, `data_path`, `data_shape`,
  `data_dtype` and `layout` all `None`, and `acquisition_channel(name="LFP")` raises
  `AmbiguousAcquisitionError` naming both. Name either series to read it. Containers
  wrapping exactly one series are unchanged.
- **A name that means two different objects is refused.** A series called `shared` in
  both `/acquisition` and a processing module resolved to the acquisition one, decided by
  the order of two `if` statements and documented nowhere. `resolve_acquisition` and
  `acquisition_channel` now raise `AmbiguousAcquisitionError` naming both locations.
- **`rng` is the one spelling for the random-number argument.** One concept was spelled
  four ways across the public API: `rng` (8 functions), `seed` (7), `random_state` (3) and
  `random_seed` (1). `granger`, `granger_spectral`, `phase_slope_index`,
  `transfer_entropy`, `zflip`, `cross_modal_comparison`, `build_permutation_plan`,
  `shuffle_r2_ci`, `resample_onsets` and `jrsa` now take `rng`. The old spelling remains
  as a keyword-only alias and still works; the canonical parameter keeps its original
  position, so positional callers are unaffected, and its original default, so no
  number moves. Passing two spellings with different values raises
  `ValueError: Conflicting values`, the same refusal `band_power(fs=, sampling_rate=)`
  already used -- `jrsa` previously spelled this refusal `TypeError`, and was the only
  place that did. `rng` is canonical rather than `seed` because the argument now accepts
  a `Generator`, which `seed` would misname.
- **`build_permutation_plan` refuses a `Generator` explicitly.** It is the one exception:
  its product is a manifest of integer per-draw seeds, `rng + i`, which a `Generator`
  cannot name and fresh entropy would make unreproducible. It now says so instead of
  failing on `seed + i` inside the loop.
- **`rng=None` now means fresh entropy, and the default seed is in the signature.**
  `exact_sign_flip`, `compare_groups`, `bootstrap_ci`, `permutation_test` and
  `_bootstrap_mean_diff_ci` declared `rng: Optional[Generator] = None` and then ran
  `np.random.default_rng(42)` when the caller omitted it; `cluster_permutation_test` used
  `default_rng(0)`. `None` reads as "fresh randomness", so two calls a caller believed
  were independent shared a null distribution and agreed exactly. The seed each function
  was already using is now its signature default -- 42, and 0 for
  `cluster_permutation_test`, whose different value is preserved because unifying it would
  change published cluster p-values. **Omitting `rng` produces exactly the numbers it
  produced before**; passing `rng=None` explicitly now draws fresh entropy, as it does
  everywhere else in NumPy.
- **`rng` accepts an int seed as well as a `Generator`.** These functions used to raise
  `TypeError` for `rng=42` while seeding themselves with 42 whenever the argument was
  omitted, and the module-level `exact_sign_flip` already accepted
  `int | Generator | None`, so siblings disagreed about the same argument. A value that
  names no stream -- a `str`, a `float`, a `bool` -- still raises, now naming the caller.

### Added

- **The release gate asks the package index whether this version already exists.** It
  compared the declared version to the changelog entry the same tree wrote, which agree by
  construction; nothing compared either against what is actually served. A build from this
  tree today produces a wheel calling itself 0.2.4 while PyPI already serves a 0.2.4 whose
  contents differ, with 1009 non-empty lines of shipped work sitting under
  `## [Unreleased]`. STEP 0b now refuses to build a version the index already has, and
  says how many pending entries prove the two would differ. An unreachable index is
  reported as unverified rather than clear -- otherwise the gate passes most easily when
  the network is down -- and `JNWB_SKIP_INDEX_CHECK=1` is the one named way to build
  offline, which still does not excuse a collision the gate already knows about. Six
  discriminators kill, including commenting out the call, which an earlier version of the
  wiring check read as a call because it searched text rather than the syntax tree.
- **The MCP tool table is checked against the live registry.** Four tests in
  `tests/test_mcp_server.py` compare the documented table, the prose count and
  `jnwb.mcp_server.__all__` against `mcp.list_tools()`, and assert that no module in the
  server package writes into the installed package directory. Three sources had given
  three different counts because each restated a number instead of asking the server.
  Five discriminators kill, including putting a write-capable module back.
- **`tests/test_import_provenance.py` asserts which `jnwb` the suite is testing.** A green
  suite says nothing about this checkout unless the package it imported came from this
  checkout. Three checks: the interpreter running pytest imports the expected package
  directory, no second importable copy shadows it on `sys.path`, and every example, probed
  from its own directory through its real prologue, resolves to the same one.
  `JNWB_EXPECTED_PACKAGE_ROOT` names a different root when a built wheel or an installed
  copy is deliberately under test, so the check narrows rather than disappears. A standing
  rule to check `jnwb.__file__` in every probe did not prevent this failure, which makes it
  a harness defect rather than an operator lapse; it is asserted now instead of remembered.
- **`tests/test_skill_claims_match_the_router.py` re-runs the numbers a skill prints.** No
  routing row for a phase-lag measure may use immunity or robustness language unnegated,
  and the two quantitative caveats are verified by execution, not by matching prose: the
  narrowband PSI collapse and the `tau*ln 2` group delay are both measured in the test, and
  the skill's stated millisecond shifts are checked against that measurement.
- **`tests/test_skill_symbol_coverage.py` holds the whole of `jnwb.__all__` against the
  skill tree.** Every public callable must be reachable as a *call* in a routing row --
  prose naming a function teaches nothing about how to invoke it, and an earlier draft of
  this check passed after the `vflip` row was deleted, because the word survived in a
  neighbouring sentence. Everything else must appear in a categorised exclusion list whose
  category is itself asserted: exceptions are `Exception` subclasses, ontology types come
  from `jnwb.ontology`, each excluded container is verified against the live return
  annotation of the operation credited with producing it, constants are not callable, and
  the one excluded internal is excluded only while it has no docstring. Stale entries fail:
  a name the package no longer exports, or one a skill has since started routing. Six
  discriminators kill, including deleting the laminar router line -- which is checked
  against whichever skill actually routes `label_layers`, not against a fixed name.
- **`tests/test_agents_md_recipes.py` executes every fenced block in the repository rules file and
  resolves every repository path it cites**, with the working directory outside the
  checkout so a block reaching for a relative path fails there. It also checks that no
  pointer names a todo item the stack does not hold, that §8 carries the skills rule, and
  that the repository rules file and the statistics skill call the same comparison entry point -- which
  a signature check cannot see, because both are valid calls. Six discriminators kill.
- **`tests/test_skill_routing_behaviour.py` runs what a signature cannot express.** Two of
  the corrected rows are not signature defects: one named a result key `repair_lfp_trials`
  does not return, the other described a two-trace estimator as working across channel
  pairs. Both are checked by calling the library, along with the behaviour that makes the
  argument order worth correcting -- the swapped `paired_fire_prob_test` call returns the
  negated effect rather than raising.
- **`tests/test_docs_interpretation_statements.py` checks each statement against the code
  it describes.** A test that only greps for the sentence keeps passing when the sentence
  goes stale, so the unit is read off the result, the sign convention off the docstring,
  the absence of `groups` off the signature, and the cross-modal numbers off a re-run of
  the documented call. Eight discriminators kill. One survived first: deleting the transfer
  entropy unit left the page passing because the mutual-information paragraph below also
  says bits, so that check is per section now.
- **`tests/test_docs_user_navigation.py` holds the shape rather than the episode.** Every
  nav entry resolves, no page is listed twice, no page exists off the nav, no page on the
  nav names a test file, a gate script or the scaffolding marker, and the specification
  page still carries every operation and convention the split was supposed to preserve.
  Five discriminators kill.
- **`tests/test_docs_runnable_prerequisites.py` holds the statement and the fact it
  asserts together.** One test sweeps every `python examples/` instruction in `docs/` and
  requires the prerequisite within the text that follows it; another reads
  `pyproject.toml` and `MANIFEST.in` and fails if `examples/` starts shipping, which would
  make the note wrong in the other direction. The first was written per page and a
  discriminator survived it: `quickstart.md` carries two instructions, so deleting one
  note left the other's text in the file and the check still passed. It is per instruction
  now, and all four discriminators kill.
- **`tests/test_examples_quickstart.py` runs the script that nothing ran.**
  The repository rules file names `examples/quickstart_jnwb.py` the smallest end-to-end script and
  `docs/quickstart.md` calls it the authoritative smoke test; no test executed it, so it
  stayed broken across a release. `main()` is called with its module-level `OUT` redirected
  at a temporary directory, because the figure it writes is tracked and its bytes vary by
  matplotlib version. One test asserts the permutation panel reaches its `except` branch
  rather than its histogram, so the branch is never silently untested.
  `tests/test_readme_smoke.py` executed the arrays quickstart throughout and could not
  catch what it printed: execution says nothing raised, not that the number means
  anything. The block now states the onset it injects, and the test reads the fit back and
  holds it to that truth, to an R^2 floor, and to finishing in the interior of its bounds.
- **The quickstart script says which `jnwb` it imported.** Run the way both pages instruct,
  `python examples/quickstart_jnwb.py` puts `examples/` on `sys.path` and not the
  repository root, so `import jnwb` resolves to whatever is installed. Measuring this item
  hit exactly that: the script ran to exit 0 against jnwb 0.1.8 from site-packages while
  sitting in a 0.2.4 checkout, rendering six panels that all said CORRECT about a different
  library, and the first reading reported the defect as not reproducing. One printed line
  makes the substitution visible.
- **`tests/test_docs_call_shapes.py` checks the documentation against the signatures that
  ship.** Executing the blocks would not have caught the six defects above: 88 of the 113
  `python` blocks are fragments over variables their page never defines, so they are not
  runnable, and an execute-everything test skips exactly the pages where the drift is.
  These parse the blocks instead and check every keyword and positional count against
  `inspect.signature`, across 152 documented calls on 29 pages, fragments included. Four
  discriminators kill, one per check.
  It also asserts that every `python` block parses rather than skipping the ones that do
  not. That check exists because writing this repair put a paragraph of prose inside a
  fence: the block stopped being Python, the sweep skipped it, and everything still
  reported green while the page a reader copies from was broken.
  The 12 blocks that bind every name they use, name no data file and carry no MkDocs
  include directive are executed with the working directory outside the checkout. The
  suite otherwise runs from the repository root with `pythonpath = ["."]`, so a block
  reaching for a relative path finds the checkout and passes for a reason a reader
  installing from PyPI does not have.

- **`Provenance` records the jnwb that ran, not the one the caller names.**
  `software_version` is a required caller argument and nothing derived it, so a record
  could name a version that never executed and, the dataclass being frozen, keep it
  faithfully. There was also no path, and a version cannot identify an implementation on
  its own: an editable install of a development tree and a release in `site-packages`
  report theirs the same way and are routinely different code. `jnwb_version` and
  `jnwb_path` are read from the executing package and are `init=False`, so a caller
  cannot pass them -- caller metadata supplements the observed identity and cannot
  override it. `software_version` stays, as the caller's own claim; when the two
  disagree, `version_claim_matches_execution` is False and the disagreement is in the
  record rather than behind it. Both new fields appear in `to_dict()`.

- **`docs/errors.md`: every refusal, what produced it, and the argument that resolves
  it.** Twelve exported error classes and the two NWB resolvers appeared on no
  hand-written page -- only in `docs/api.md`, which is generated from `jnwb.__all__` and
  so contains every export by construction. Nine of the twelve are the resolvers and the
  errors they raise, which is everything a reader meets on their first unfamiliar file.
  The page quotes the real messages, and a test asserts each quoted fragment is still a
  literal in `jnwb/*.py`, so it cannot drift into describing errors the code no longer
  produces. Linked from the index and the mkdocs nav.
- **`jnwb.DETECTION_TAILS` is explained** in `docs/05_artifact_detection_and_repair.md`,
  where the one-sided/two-sided choice it names is already discussed.
- **`nested_cv_linear_svm(..., rng=42)`.** The signature was `(X, labels, n_splits)` with
  `random_state=42` hardcoded at four sites, so partition sensitivity could not be
  assessed: there was no way to ask whether a decoding accuracy survived a different
  split of the same trials. An `int` is handed to scikit-learn unchanged, so the default
  reproduces the previous folds exactly.
- **`jnwb.AmbiguousLayoutError`.** Raised by `acquisition_channel` when the channel axis
  of a 2-D series cannot be determined, and reported by `inspect` as
  `layout: "ambiguous"`. A subclass of `NWBInspectError`, like the other inspection
  errors.

### Removed

- **Two `jrsa` helpers nothing reached.** `_confidence_interval`, an analytic normal
  approximation superseded by the percentile bootstrap that is the live path, and
  `_chunk_tensor` (see above). Both private.

### Deprecated

- **`jnwb.ontology.create_aligned_dataset`, `create_result` and `create_figure`.** Each
  forwards its arguments to the constructor of the same name and adds nothing:
  `create_result(q, s, p, l) == Result(q, s, p, l)` for every input, and
  `create_aligned_dataset` additionally duplicates `Dataset.with_alignment`. They were
  never in `ontology.__all__` or `jnwb.__all__`. Calling one now raises a
  `DeprecationWarning` naming the replacement; they will be removed in a future release.
  Call the dataclass directly. The other eleven ontology exports are retained.

### Fixed

- **`MANIFEST.in`'s comment described an outcome its mechanism does not produce.** It said
  that without the graft "the sdist ships a library whose README tells an agent to read
  AGENTS.md, and no AGENTS.md". `packages.find` is `include = ["jnwb*"]`, so installing
  that sdist writes `jnwb/` into site-packages and discards `skills/` and `AGENTS.md`:
  installing the built 0.2.4 sdist into a clean 3.12 environment yields `jnwb/` and
  `jnwb-0.2.4.dist-info/` and nothing else, with no `SKILL.md` or `AGENTS.md` anywhere in
  the environment. Only someone who unpacks the tarball by hand receives them, and 11 of
  the skills' 12 repository-relative links point into `docs/`, which the sdist prunes. The
  comment now says that, and says why it is the intended outcome rather than an oversight.
- **CI never ran the test suite against the distribution it built.** The four matrix legs
  run `pytest tests/` from the repository root, where `pythonpath = ["."]` and
  `tests/__init__.py` both put the source tree ahead of site-packages: they test the
  checkout, which merely also has the package installed. Only the smoke step touched the
  wheel. The build job now runs the whole suite against the installed wheel from outside
  the repository, with `pythonpath` cleared and pytest's rootdir insertion suppressed by
  importlib import mode, and `JNWB_EXPECTED_PACKAGE_ROOT` pointed at the clean
  environment so `tests/test_import_provenance.py` fails the leg rather than letting a
  silent fallback to the checkout pass. The test tooling is read out of
  `pyproject.toml`'s extras rather than listed again in the workflow. Record: 2499
  passed, 48 skipped against an installed wheel in a clean 3.12 environment; the extra
  skips are the GPU-gated tests, which have no CuPy there.
- **Running it that way found three defects that made the claim impossible, not merely
  untested.** Five test modules prepended the repository root to `sys.path` so they could
  import `scripts.*`, which also put the checkout's `jnwb/` first and re-shadowed whatever
  package was under test; they now append, since `scripts/` exists only in a checkout and
  nothing else can supply it. Two `test_skills_validation` tests opened
  `skills/jnwb-fact-action/SKILL.md` relative to the current directory, so they passed
  only because pytest happened to be run from the root. And
  `test_the_deprecation_is_announced_in_the_changelog` located `CHANGELOG.md` as
  `jnwb.__file__/../..`, which is the repository only when the import came from the
  checkout. All three now derive their paths from the test file.
- **The examples' checkout guard had already falsified CI's "Run tutorials against the
  installed wheel" step.** The guard added with the import-provenance repair prefers the
  checkout an example ships in, which is right for `python examples/tutorials/03_spiking.py`
  and wrong for a step that runs those same files out of `$GITHUB_WORKSPACE`: it found the
  sibling package and sent the step back to the source tree, under a step name saying
  otherwise. All ten examples now stand the guard aside when
  `JNWB_EXPECTED_PACKAGE_ROOT` is set -- the name the harness already uses for "this run
  is qualifying a different copy" -- and the tutorial step sets it.
  `tests/test_the_suite_can_qualify_an_installed_copy.py` holds the shape of all of it:
  no test module may prepend the root, no test may open a repository file through the
  working directory, every example's guard condition must name the variable (read from
  the syntax tree, because the comment above it names it too), and the new CI leg must
  keep each of its clauses. Eleven discriminating mutations all fail the suite.
- **The anti-pollution check could not see anything a wheel carries at its top level.**
  It searched entry names for the substrings `/tests/` and `/scripts/`. A wheel entry has
  no leading distribution directory, so `"/tests/" in "tests/__init__.py"` is False: a
  wheel shipping the entire test suite and `scripts/` passed. The sdist was checked only
  by the accident of its layout, whose entries are `jnwb-0.2.5/tests/...`. Confirmed by
  building both archive shapes and running the old loop over them -- the wheel was
  accepted, the sdist rejected. Matching is now on path components, split on both
  separators, so the same rule reads a wheel, an sdist and an archive written with
  backslashes. The same change removes the reverse error: `artifacts` no longer rejects a
  module legitimately named `lfp_artifacts.py`, because the forbidden names are
  directories. `omission` and `_unused` stay substring rules, since they are pollution
  markers that must not survive inside a file name either.
- **The forbidden list and `MANIFEST.in` disagreed about what must not ship.** The gate
  never rejected `site/` or `_build/`, both of which the sdist prunes, and `.lab` caught
  the directory that exists, `.lab_bundle_build`, only as a substring -- which component
  matching would have silently dropped. The list now covers every `prune` target plus
  build, cache and checkout directories, and a test derives the prune targets from
  `MANIFEST.in` so adding one without teaching the gate fails in the suite.
- **CI carried its own copy of the same defective list.** Repairing the gate alone would
  have left the published pipeline shipping wheels with the suite inside them. The
  workflow step now calls `scripts.release_gate.forbidden_entries` instead of restating
  the rule, and `tests/test_distribution_manifest_inspection.py` extracts that step's
  Python out of the YAML and runs it against a constructed `dist/`, so a syntax error or
  a bad import in the snippet fails in the suite rather than on a release branch.
  Records: the real built wheel (54 entries) and sdist (103 entries) are clean under the
  repaired rule, and nine discriminating mutations all fail the suite.
- **A test asserted a warning that only a machine with a GPU can produce, and CI had been
  red for 48 consecutive runs, since 2026-09-16, because of it.**
  `test_requesting_cuda_says_it_will_not_be_used_and_records_cpu` waited for "computes in
  NumPy", the message `jrsa` emits when `resolve_device` returns `cuda` and `jrsa` then
  declines to use it. On a machine with no usable CUDA device -- every CI runner --
  `resolve_device` refuses first with a different message and `jrsa`'s branch is never
  reached, so the regex matched nothing and the test failed on all three legs while
  passing on a workstation with a GPU. The claim under test holds in both environments;
  each is now held to its own message rather than to a weakened alternation.
- **`test_jrsa_cupy_gpu_execution` carried the same defect one step removed.** Its guard
  skipped when `import cupy` failed, but CuPy installs without a GPU, and on such a
  machine the test ran and failed for exactly the reason above. It skips on the absence
  of a usable device now, not on the absence of a package. Verified by simulating a
  GPU-less machine: both tests fail before the repair and pass after it.
- **Every example, run the way its own documentation says to run it, imported the wrong
  package.** Measured from `examples/` and `examples/tutorials/`: `import jnwb` resolved to
  an installed `jnwb` in `site-packages`, not to the checkout the file sits in. Python puts
  the script's directory on `sys.path`, never the repository root. That is how a `0.1.8`
  install rendered the six-panel quickstart figure from inside a `0.2.4` checkout with
  every panel still labelled CORRECT, and how a defect under investigation appeared not to
  reproduce. All ten scripts now prefer the checkout they belong to, and only when they are
  in one -- a copy downloaded next to a pip-installed `jnwb` finds no sibling package and
  is unaffected.
- **A skill claimed a safeguard the router denies.** `jnwb-lfp-spectral` described
  `imaginary_coherency` as "volume-conduction-robust" while the router's own invariant 8
  and the repository rules file section 5 both say these measures reduce sensitivity to zero-phase-lag
  coupling and establish no immunity -- and the adjacent `wpli` row already said it
  correctly. The row now matches. `jnwb-connectivity` told the reader to verify PSI sign on
  a driver without saying over what band: a 20 Hz sine delayed by 10 ms gives
  `net = -2.1e-05` over `(19.0, 21.0)` and `net = +6.3e-03` over `(15.0, 30.0)` -- the
  narrow band reports nothing, with the wrong sign, because at one frequency a delay and a
  phase offset are the same thing. `jnwb-spiking` mandated `causal_exp_smooth` for latency
  without stating that the filter delays the latency: the step response reaches half
  amplitude at `tau*ln 2`, measured at +17 ms for `tau_ms=25` and +34 ms for `tau_ms=50`.
- **The repository rules file said "each call below runs as written" and none of them did.** Section 10
  bound a generator and then called eight functions on names no block defined --
  `spike_times`, `lfp`, `x`, `g1`. One call was wrong even given its inputs:
  `aggregate_to_db(beta_raw, baseline_raw, how="mean_of_ratios", aggregate_over=0)`
  raises `AxisError: axis 0 is out of bounds for array of dimension 0`, because
  `band_power` returns a float and there is no axis to aggregate over. That is the
  canonical demonstration of the rule this repository states most often -- take the
  logarithm last -- and it did not run. The recipe builds per-trial powers now, and the
  whole block executes. Two calls used deprecated aliases (`seed=`, `t0_bounds=`) and use
  the live names. Section 4.3 pointed at a todo item that does not exist. Section 10 used
  `exploratory_compare` while the statistics skill routed to `compare_groups`: both exist,
  their returned keys differ, and an agent reading one and calling the other reads keys
  that are not there. The skill routes to `exploratory_compare`, which its own workflow
  and invariants now name too.
- **Nine routing rows taught a signature the library does not have.** A skill's routing
  matrix is what an agent calls from, and these were hardcoded with nothing keeping them
  true. `paired_fire_prob_test(fires_null, fires_target, n_bootstrap=1000, rng=...)` had
  the first two arguments the wrong way round, omitted the required `n_shuffles` and
  invented a default for `n_bootstrap`; supply the missing argument and keep the order and
  the call succeeds with `risk_difference` negated and `odds_ratio` inverted, measured
  here as +0.55 against -0.55 on the same data. `epoch_continuous(data, onsets, win_s,
  fs)` passes two keyword-only parameters positionally. `nested_cv_linear_svm(...,
  n_splits=5)` gives a default to a required argument. `band_power(..., normalize=False)`
  states the opposite of the live default, which is `True` and raises without a baseline.
  `cross_area_coherence` was described as working "across channel pairs"; a 2-D array is
  refused by design. `repair_lfp_trials`'s guard was to be read from `frac_flagged`, which
  is not a key it returns -- `info.get('frac_flagged', 0)` skips the check and reports
  nothing. Three more were found by the strengthened test: `granger(X, Y, order,
  n_surrogates, seed)` names the deprecated keyword-only alias rather than `rng`;
  `fit_exponential_onset(t_ms, rate, t0_bounds, tau_bounds)` names the keyword-only
  aliases in the positional slots of `t0_bounds_ms` and `tau_bounds_ms`; and
  `aggregate_to_db(power, baseline, how="mean_of_ratios", aggregate_over=0)` gives a
  default to a keyword-only argument that deliberately has none, and states the wrong
  default for the other.
- **Five pages printed an estimate and stopped.** Each now says what the number does not
  support, next to where it is produced, and each statement is taken from the
  implementation rather than from the page. `docs/02` framed `zflip`'s delay gradient as
  "propagation latency" and printed `apparent_velocity_m_s` with no note that an apparent
  phase velocity is not a conduction velocity -- two sources with a fixed offset, a
  travelling field wave and volume conduction from one distant generator all produce the
  same gradient -- and that `directionality` is a direction in depth, not of influence.
  `docs/07` printed a cluster p with nothing about what a significant cluster licenses:
  the conditions differ somewhere in the window, and the cluster's onset, offset, peak and
  width are not estimates, because the threshold that made it significant defined its
  edges. `docs/04` handed over a CSD map in A/m^3 with no sign convention, which is the
  interpretation: negative is a sink, inward current, the signature of excitatory input,
  and reading it the other way inverts every conclusion about which depth receives input.
  `docs/08` printed transfer entropy and two mutual informations with no log base; all
  three are in bits, and `transfer_entropy` returns `unit='bits'` rather than leaving it
  to be inferred. `docs/09` called its decoders leakage-resistant directly above
  `nested_cv_linear_svm(X, labels, n_splits=5)`, which takes no `groups` argument at all:
  the protection is `assign_outer_folds` further down, and the page now says so.
- **`docs/07`'s cross-modal example correlated four points while presenting 200.** It
  passed `(4, 200)` and called it `channels x time`; the reduction reads a 2-D array as
  `(n_times, n_trials)`, so the call swept three lags over a four-sample series,
  `lag_search_resolution_floor` came back 0.75 and `warnings` said so, and the page read
  neither. It is time-major now, seeds the circular-shift null behind
  `lag_corrected_pvalue` -- without `rng` that p moves between runs, which the example was
  quoting as though it did not -- and states the sign of `lag_ms`.
- **Four README links were dead on the page the README is rendered on.**
  `readme = "README.md"` makes the file the PyPI long description, and PyPI renders it
  verbatim without rewriting relative links, so `[CONTRIBUTING.md](CONTRIBUTING.md)`
  resolved against pypi.org. One was worse than dead: `artifacts/` is pruned from the
  sdist, so `artifacts/todo_stack.md` is not in the archive the page describes either, and
  the line now says so. All four are absolute to `blob/main`, checked against the long
  description extracted from a built sdist's `PKG-INFO` rather than against the file they
  came from. `tests/test_readme_smoke.py` resolves each `blob/main` target against the
  checkout, so an absolute link cannot be wrong in the other direction.
  `examples/quickstart_jnwb.py` also pointed at an `omission/` example project for "real
  results computed from real recordings". It is not in this repository and never was.
- **Ten pages gave a runnable instruction that a `pip install` reader cannot follow.**
  `examples/` is not a package, so `packages.find include = ["jnwb*"]` leaves it out of
  the wheel, and `MANIFEST.in` grafts `skills` and `AGENTS.md` but not `examples`, so it
  is out of the sdist too -- built here, 56 wheel entries and 105 sdist entries, no path
  matching "example" in either. `python examples/tutorials/NN_*.py` was nonetheless the
  only runnable line on all nine tutorial pages, and `quickstart.md` gave it twice, while
  `install.md` led with `pip install jnwb` and offered a clone as a development
  alternative. Each instruction now states the prerequisite where it stands, because a
  reader arriving from a search engine lands on the tutorial page and not on the index,
  and `install.md` says what each artifact carries. `docs/agents.md` already did this for
  `AGENTS.md` and `skills/`.
- **`docs/assets/jnwb_quickstart.png` was a copy of the quickstart figure from 2026-09-05
  and the only rendering a documentation reader sees.** It showed a permutation panel the
  library has since refused to compute -- the script wrote no figure at all, having exited
  1 -- so the page illustrated a version of jnwb that no longer exists. Regenerating one
  copy and not the other is the same second-copy failure in its usual form, so the two are
  now held to byte identity by a test.
- **The script both README and `docs/quickstart.md` call executable exited 1 without
  writing a figure.** 0.2.x tightened `permute_labels` to refuse a design with one label
  per group, and that is exactly the design `examples/quickstart_jnwb.py`'s permutation
  panel builds on purpose, to show that such a null cannot move. The panel raised at the
  fourth of six panels, so nothing was rendered and `examples/figures/jnwb_quickstart.png`
  was the output of an older library. The refusal is now caught and drawn: it states the
  same lesson more strongly than a histogram of a point mass did, and the global null,
  which does move and would look significant, is still plotted beside it.
- **The README's arrays quickstart printed an onset it had not recovered.**
  `Onset t0: 180.0 ms (R2=0.00, None)` was fitted to `rng.uniform(0.0, 10.0, 300)` over
  four events -- homogeneous noise containing no onset at any latency. An R^2 of 0.00 is
  the fit reporting that it explains none of the variance, so 180.0 ms was whatever the
  optimiser landed on, printed on the front page as a result. The example now injects a
  real onset at 60 ms in three lines and recovers 59.6 ms at R^2 = 0.99. It also prints
  `bound_status or 'interior'`: `None` is not a missing value, it is the fit finishing
  inside `t0_bounds`, which is the good case, and it was displayed as though it were a
  status.
- **Six documented calls raised `TypeError` on the first line a reader would copy, and
  two of them were inverted rather than renamed.**
  `repair_lfp_trials(window_ms=(-100, 500))` was commented "Active evaluation interval".
  The live parameter is `exclude_window_ms`, and it means the opposite: samples inside it
  are never flagged for repair. A reader who fixed only the name would have suppressed
  repair over exactly the window they meant to analyse, so the example now uses it for
  what it is for -- protecting an interval whose deflection is signal.
  `bad_trials_single_channel(r_thresh=0.2)` was commented "Minimum acceptable correlation
  with template". The live parameter is `corr_z_thresh`, default 5.0, a robust-z outlier
  threshold on a trial's median correlation to the *other trials*; there is no template,
  and 0.2 as a z threshold would flag nearly everything.
  `docs/06` taught a two-step composition backwards: `classify_response_significance`
  consumes the dict `compute_response_metrics` returns, and the page passed it that
  function's inputs instead, then printed two result keys the function does not return.
  `alpha=0.01` becomes `zscore_threshold=2.58`, the two-sided 99% cutoff, so the example
  keeps its meaning. `docs/09` called `assign_outer_folds` with a label vector and
  `n_splits`/`groups` when it takes a trial table, and `build_representation_ladder` with
  labels and feature names when it takes a `(n_trials, n_space, n_time)` raster and no
  labels at all; the flow diagram above them, which routed the ladder out of training,
  is corrected too. `docs/11` section 9.2 documented `ZFlipResult.phase_gradient` and
  `.wpli_profile`, neither of which is a field of the result, in the only documentation
  those estimators had.

- **A grid-invariance test that could only measure determinism.**
  `test_frequency_grid_resolution_invariance` asserted that the crossover estimate moved
  by less than 0.05 channels between 0.5, 1.0 and 2.0 Hz grids. Its PSD came from a helper
  whose `noise_level` is a constant additive floor, not a random draw, so the spectrum was
  deterministic and the measured spread was exactly 0.0000. The bound could not fail, and
  it is not a grid-invariance bound: under multiplicative lognormal jitter of only 0.1 the
  spread is 0.17 to 0.37, and the same assertion fails. The helper takes a `jitter_sigma`
  now; the deterministic test is kept under a name that says what it measures, and a
  second test measures invariance on a spectrum where the estimate actually moves. Over
  40 seeds at sigma 0.25 every seed is accepted on every grid and the per-seed spread runs
  0.0696 to 0.5603, median 0.2381, so what is asserted is the decision plus a bound with
  headroom over the measured maximum, with a lower guard so the test cannot silently
  degenerate back into the deterministic one. Both discriminators kill: the old 0.05 bound
  fails at 0.5603 on noisy input, and switching the jitter off trips the guard.

- **A mock that could not be reached, in the test named for it.**
  `test_rejected_fit_returns_unavailable_parameters_never_zeros` checked both failure
  modes of `aperiodic_fit` in one body: it installed a failing `np.polyfit` for the
  fixed-mode half and never undid it, then installed a failing `optimize.curve_fit` for
  the knee half. The knee branch calls `np.polyfit` (`spectral.py:1201`) before
  `optimize.curve_fit` (`:1206`) inside one `try`, so it raised on the leaked patch and
  the `curve_fit` mock was never reached. Measured, not read: replacing that mock with
  one that *succeeds* -- which should have flipped `accepted` to True and broken four
  assertions -- left the test passing. The knee `except` branch was still exercised, by
  the wrong failure; what went untested was the one the test is named for. It is now two
  tests, each patching only what it injects, and the knee half counts its own mock's
  invocations, so a mock that stops being reached fails instead of passing silently.
  Both discriminators kill: reintroducing the leaked patch, and making the mock succeed.

- **A 9.537 GiB fixture bought three shape assertions.**
  `tests/test_analyzers_coverage.py` allocated `randn(128, 200, 500, 100)` -- 9.537 GiB of
  float64 -- plus 1.144 GiB and 0.358 GiB more, to assert that trailing dimensions survive
  a mean. Only the frequency axis is load-bearing: `extract_band` selects bins by comparing
  `freqs` against the band bounds, and every other axis reaches the tests as a number in a
  shape assertion. The frequency axes and their `linspace` coordinates are unchanged, so
  the same bins fall in each band; the trailing axes are now 2 to 5. The file runs in
  6.92 s against 131.93 s, with the same 25 test ids, the same 5 subtests, and the same
  outcomes.
  Preservation was measured rather than assumed: six mutations of `jnwb/analyzers.py` were
  run against the whole file at both fixture sizes, including two expected to survive,
  because a profile made only of kills cannot detect a shrink that loses a failure class it
  never had. The same four mutants are killed and the same two survive. One profile is not
  identical but a strict superset: ignoring `freq_axis` additionally fails
  `test_extract_band_bounds` at the smaller size, because taking a band's bin indices along
  a length-2 axis raises instead of silently returning a wrongly-shaped array. No failure
  class was lost.
  The saving at suite level is smaller than the file-level one and smaller than the audit
  projected. Two full-suite runs before the change took 502.66 s and 502.87 s and two after
  took 473.30 s and 479.18 s, so about 27 s is recovered, near 5%, not the 27% the item
  claimed. The item's arithmetic was consistent with its own measurements -- 105 s of a
  383 s suite -- but the fixture costs about 27 s inside the suite against 125 s standalone:
  allocating 9.537 GiB from a fresh process pays the operating system for pages it has to
  zero, while the same allocation inside a long run reuses a heap that has already grown.
  The change stands on removing 11.04 GiB of allocation and 125 s from anyone running that
  file alone; the suite-level headline does not.
- **A test rewrote a tracked module and leaked an environment variable process-wide.**
  Both reproduced. `tests/test_mcp_server.py` set `ALLOW_DYNAMIC_TOOLS=1` in `os.environ`
  at import: measured in a fresh interpreter, importing it took the variable from unset to
  `"1"` for every test that ran afterwards. And `test_add_tool_success_and_cleanup`
  appended to `jnwb/mcp_server/custom_tools.py`, a tracked file, with a `finally` as its
  only protection. A `finally` survives a failing assertion but not a kill or a timeout:
  interrupted between the write and the restore, a run left
  `M jnwb/mcp_server/custom_tools.py`, 101 bytes to 211. `pytest-xdist` is declared, so
  two workers would also race on that one file. The restore was byte-exact only by luck --
  `read_text` plus `write_text` round-trips through universal newlines, so it held because
  that file is CRLF and would have rewritten all four line endings had it been LF.
  The tracked write is now gone rather than guarded: `add_tool` resolves its target from
  `Path(__file__).parent` at call time, so the test points the module at a temporary
  directory and exercises the same code -- duplicate check and decorator insertion
  included -- with nothing tracked in reach. The variable is set per test with
  `patch.dict` and restored, including back to absent, which is the case that was actually
  in play.
- **`add_tool`'s security gate had no test.** Forcing `ALLOW_DYNAMIC_TOOLS=1` at import
  made the refusal branch unreachable for the whole file, so the one check standing
  between a prompt and executable code written into the installed package was never
  exercised. It is now, and it also asserts that a refused registration writes nothing.
  Both leaks are asserted as contracts rather than assumed: one measures the variable in
  a child interpreter, so it holds wherever an assignment is placed, and one compares the
  tracked module's bytes against a digest captured at import. Reintroducing either defect
  fails the matching contract.
- **The vFLIP calibration record certified one function of the estimator.**
  `estimator_sha256` hashed `inspect.getsource(vflip)`, while `vflip` delegates its band
  normalization to `_unit_range`. Recentring that helper on its own mean -- a
  line-count-preserving change that moved the median signed bias off-centre from +0.053
  to -0.123 contacts -- left the record reading "current" and
  `tests/test_vflip_calibration_receipt.py` passing 4 of 4. The hash now covers `vflip`
  and every module-level function in `jnwb.laminar` it can reach, resolved from the call
  graph rather than listed, so a helper added later is covered without anyone remembering
  to extend a list. The reachable set is recomputed in the test and compared against the
  set the generator hashes, so the record cannot quietly narrow again. Both mutations --
  the helper and `vflip`'s own source -- now fail the record test; the helper mutation
  previously survived it. Two of the three helpers the item named, `_from_lfp` and
  `_device`, are not module-level functions in `jnwb/laminar.py`; the closure is `vflip`
  and `_unit_range`. The record was regenerated rather than edited: of 12924 leaf values
  in the raw JSON, exactly one changed, the hash, which confirms the estimator is
  unchanged and the calibration is fully seeded.
- **Seven tests asserted less than their names claimed.** Each claim was reproduced
  before anything was changed, and each repair was then mutation-checked against the
  defect its name describes; all seven mutants were killed.
  `test_readme_quickstart_blocks_execute` held a hand-copied transcription and never
  opened `README.md` -- the module-level `README` constant was unused in the body -- so
  the two had already drifted, the README passing `t0_bounds=(0.0, 200.0)` where the copy
  asserted `(0.0, 250.0)`. It now executes the README's own fenced blocks, so there is no
  second copy to drift. `test_readme_python_version_matches_policy` asserted that the
  literals `"3.12"` and `"3.14"` appear somewhere in the README, which survives any change
  to `requires-python` or to the CI matrix; it now reads `pyproject.toml` and
  `.github/workflows/workflow.yml` and compares them against what the README states.
  `test_no_routed_module_probes_with_a_bare_cupy_import` searched only for
  `torch.cuda.is_available()`, so the bare cupy import named in its own docstring was the
  one case it could not report; it now checks both libraries by import across the routed
  modules, allowing `*_gpu` implementations, which run only after a caller has resolved.
  Three `rdm_similarity` tests compared the dispatcher against the same SciPy function it
  dispatches to; the coefficients are now computed from each estimator's definition.
  `test_the_documented_centre_shrinkage_is_the_measured_one` allowed a slope anywhere in
  `[0.60, 0.95]`, 3.8 times the estimator's measured spread and wide enough to admit the
  0.95 that the test's own docstring says must be reported; measured over five disjoint
  nine-seed sets the slope runs 0.7557 to 0.8487, and the band is now `[0.70, 0.90]`.
  `test_recovers_known_onset_within_tolerance` allowed +/-60 ms on a 50 ms onset, so a fit
  reporting 0 ms passed a test named for recovery; the error at this seed is 3.57 ms and
  the bound is now 8 ms.
- **xFLIP's surrogate significance test was gated by one test.** Removing the decision
  entirely -- `is_sig` unconditionally true whenever surrogates ran -- left three of the
  four false-positive-rate tests and all nine `TestXFlipGradientGateOnBothPaths` tests
  passing, because the contrast and boundary-drop gates reject those nulls without it.
  Only the AR-noise case noticed, and only as a rate. On correlated noise the other gates
  open and the surrogate test is the sole reason for rejection on 14 of 25 seeds, with
  omnibus p running to 0.56, so acceptance is now asserted to imply significance there,
  with a non-vacuity guard on how many such seeds occur.
- **Four estimators had no test that could tell them from a constant.** Each of the
  audit's nine candidates was run as a mutation against the whole suite before anything
  was changed, because "nothing catches this" is a claim about the suite, not about one
  file. Four mutations survived all 2391 tests: `imaginary_coherency` returning 0.0 for
  both `icoh_mean` and `icoh_abs_mean`, `paired_fire_prob_test` pinned to p = 0.0001,
  `confirmatory_compare` confirming everything, and `bipolar_reference` with its sign
  flipped. `imaginary_coherency` now has a positive control checked against an oracle
  that recomputes Im(coherency) from segment, detrend, window and rFFT, reusing no jnwb
  helper and no scipy spectral estimator; the two p-values are calibrated across 20 null
  draws in each direction, since one seed showing a large p-value is a draw rather than a
  property; and the referencing sign is pinned to an exact expected array. Separately,
  `tests/test_gpu_pca.py` compared the implementation against a line-for-line copy of its
  own `_svd_numpy` branch and compared with `abs(corr)`, which is sign-invariant, so
  `pin_component_signs` was uncovered too; it now checks against an eigendecomposition of
  the scatter matrix, asserts the documented sign convention directly, and exercises the
  CUDA fallback's control flow without a GPU. **No estimator changed.** All ten repairs
  are verified by mutation, including the reverse of each constant, so a test asserting
  "not significant" also rejects "always significant".
- **Four of the audit's nine claims did not reproduce and no code was changed for them.**
  Mutating both shuffle p-values to `1/(n+1)`, `shuffle_r2_ci.p_val` to 0.001,
  `fdr_correct` to return its input, and `laplacian_reference` to skip its un-permute all
  failed the existing suite. The catching tests are
  `test_api_consistency.py::TestAlternativeAndAlpha::test_case_and_whitespace_are_folded_not_ignored`,
  `test_independent_audit_semantics.py::TestMonteCarloPValueConvention::test_shuffle_r2_ci_uses_one_plus_k_over_b_plus_one`,
  `test_jrsa_correctness.py::TestMultipleCorrectionFallback::test_multiple_correction_bh_matches_fdr_correct`
  and `test_spectral.py::TestLaplacianReference::test_channel_order_un_permutes_back_to_input_positions`.
- **Four tests asserted things that could not be false.** `test_docs_nwb_workflow.py`
  asserted a token was absent from `re.findall` output, which returns match substrings
  that can never contain a longer string -- and the pattern had no `re.MULTILINE`, so the
  list was empty regardless. `test_representative_workflow.py`, whose own docstring calls
  it "the load-bearing assertion", blocked `omission` with a meta-path finder defining
  `find_module`, dropped from the protocol in 3.12: on 3.14.3 a `find_module` blocker
  imports the blocked module anyway, while a `find_spec` blocker raises. With the blocker
  made live, the workflow still runs without `omission`, so the claim was true and simply
  untested. `test_jnwb_frozen_boundary.py` iterates `AUTHORIZED_EXCEPTIONS`, which is
  `set()`; the loop is correct and stays, and the detector it depends on is now exercised
  directly, so the first exception added is checked by code known to work. Three tests in
  `test_jnwb_core.py` kept their assertions behind `if 'error' not in result:`: replacing
  all 14 public `StatisticalAnalysis` callables with a stub returning `{'error': ...}`
  left 23 of 26 tests passing. Each repair is verified by a mutation that reintroduces the
  condition it names, and the two pattern-driven tests additionally fail when their
  pattern stops matching, rather than going quietly blind a second time.
- **Dict-style access on the result dataclasses now fails the way a dict fails.**
  `DirectedResult`, `VFlipResult`, `XFlipResult`, `ZFlipResult` and `AperiodicFitResult`
  each carried a copied `__getitem__`/`get` pair, introduced "so callers written against
  the older dict-returning functions in this module keep working". It did not keep them
  working. `__getitem__` was `return getattr(self, key)`, so a missing key raised
  `AttributeError` and a migrated call site's `except KeyError` did not catch it; and
  with no `__contains__` defined, `"method" in result` fell back to the integer index
  protocol and raised `TypeError: attribute name must be string, not 'int'`. The
  behaviour was only ever tested for keys that were present, which is how five copies of
  a broken promise survived. A miss now raises `KeyError`, a non-string key is a miss
  rather than a `TypeError`, and `in` answers. **Every key that resolved before resolves
  to the same value**; only the behaviour on a key that does not resolve changed.

- **`jrsa` recorded a `batch_size` it never used.** The parameter was accepted,
  documented as "Chunk size for large arrays", and copied into the result's
  `parameters` -- and nothing chunked. `_chunk_tensor`, the module's only chunking
  helper, had no callers: across `batch_size` None, 1, 4, 32 and 10000 the value, p-value
  and interval are identical, and the helper is entered zero times. A result could
  therefore carry `batch_size=32` in its provenance for a run that made one pass. This is
  the defect already fixed here for `device` and `backend`, and the same rule applies --
  `parameters` carries the request, `execution` carries what ran -- so
  `execution['batch_size']` is now recorded, and is always None because jrsa does not
  chunk. The helper is deleted rather than left where it reads as an implementation.
  **No number changes.**
- **`jrsa`'s confidence interval does not follow `alpha`, and now says so.** `alpha`
  sets the significance threshold for the multiple-comparison correction; it never
  reaches `_bootstrap`, which takes a fixed 2.5/97.5 percentile interval. `alpha=0.5`
  and `alpha=0.01` return the same interval. The docstrings for `alpha` and `ci` state
  the fixed 95% level; the interval itself is unchanged, and a test pins it so that
  changing the level has to be deliberate.
- **`classify_layer_from_depth` still called `jnwb.laminar` forthcoming.** It has
  shipped: the module imports and `vflip`, `VFlipResult`, `xflip` and `XFlipResult` are
  all exported. A reader following the cross-reference was told the thing they were being
  sent to did not exist yet. The qualifier is removed and `docs/api.md`, which is
  generated from the docstrings, is regenerated.
- **The import benchmark was timing an import it had slowed down 3.3x, and its record
  was five releases stale.** `scripts/benchmark_import.py` started `tracemalloc` before
  its timer, so the import it measured ran with allocation tracing on. Seven interleaved
  fresh-process repetitions: 7724 ms traced against 2317 ms clean. Moving the
  `tracemalloc.start()` below the timed region is not the fix -- the allocations have
  already happened by then and the peak comes back 0.0 MB -- so timing and memory are now
  measured by separate probes in separate processes. The regenerated record reports
  2151 ms warm where the old one reported 6244 ms, and 10460 ms cold where it reported
  39342 ms. Nothing gated the record, unlike the vFLIP one, so
  `artifacts/benchmarks/import_profile.txt` still announced "jnwb 0.1.6 (111 public
  symbols)" at 0.2.4 with 155, and `import_breakdown.json` was older still at 0.1.5 --
  while itself recording an importtime tree of 1898 ms against its own 6859 ms warm
  median, the same contradiction visible inside one file. The regenerated pair is 2348 ms
  and 2151 ms: two measurement methods that now agree within 9%. `tests/test_import_profile_receipt.py` now fails when
  either record names a different version than `jnwb.__version__`, when the timing probe
  instruments the import, and when the probe's own number disagrees with an independent
  wall-clock import. `--write` regenerates both records, so the gate is satisfiable by
  the command the repository rules file documents. The superseded `vflip_calibration_0.2.2.md` and
  `vflip_calibration_raw.json`, which described the pre-density-normalized support score
  and carried no estimator hash, are deleted.
- **`docs/install.md` claimed the deferred imports keep `import jnwb` fast.** They do not.
  `import jnwb` takes about 1.9 s, and about 1.8 s of that is `scipy`, `pandas` and `pynwb`,
  which the eagerly imported surface needs. What the deferrals buy is keeping
  `scikit-learn`, `statsmodels`, `matplotlib` and `joblib` out of the import, which nothing
  guarded until now -- the existing extras test only covers packages declared as extras, and
  these are not. `tests/test_import_lazy.py` now pins the eager third-party surface, so a
  newly added eager heavy dependency fails a test instead of reaching a release. The install
  page says what the import costs and where the time goes.
- **`xflip` re-summed the same diagonal slice inside its dynamic-programming loop.**
  `_optimal_contiguous_partition` answered the off-diagonal half of `W(u, v)` from a 2-D
  prefix sum in constant time, then computed the diagonal half as
  `np.sum(np.diag(corr)[u:v])` on every call. `np.diag` returns a view, so nothing was
  copied, but the call, the slice and the reduction together cost 4.82 of the 5.56
  microseconds an `interval_w` call took -- 87% of it -- and the DP makes about 93000 of
  them at 256 channels, once for the observed matrix and once per surrogate. Prefix-
  summing the diagonal once makes `xflip` 3.6x to 3.9x faster on the partition step at
  128 channels and above, and 3.3x end to end at 128 channels with the default 200
  surrogates: 10.63 s to 3.22 s. `block_bounds`, `boundaries`, `labels`, `modularity`
  and every p-value are unchanged. The change is not bit-identical in the DP's internal
  values -- a difference of two running totals rounds differently from a pairwise
  reduction, by up to 4e-15 here -- but those values cannot reach the answer: for a
  fixed `(k, j)` every candidate partition tiles `[0, j)`, so the per-block diagonal
  terms sum to the same constant in every candidate and cancel out of the comparison,
  and the returned modularity is computed separately from the labels.
- **Two CUDA paths were slower than their CPU siblings, one by 23x, because they
  launched one kernel per element.** `UnitAnalyzer._acg_vectorized` had two GPU branches
  and neither was usable at scale: below 30000 spikes it built the full `N x N`
  difference matrix, which at 29999 spikes -- just under the threshold the code treated
  as safe -- asks for 6.71 GiB of device memory for one autocorrelogram; at or above
  30000 it chunked by 1000 and then looped in Python *inside* the chunk, so 35000 spikes
  meant 35001 uploads of a loop-invariant `bin_edges`, 35000 `cupy.histogram` launches
  and 70000 forced device-to-host synchronisations. `_welch_csd_gpu` appended one device
  array per Welch segment, 127 of them for a 16384-sample trace at `nperseg=256`. The
  cost was the launches, not the host/device transfers: at 35000 spikes the launches are
  76% of the accounted time and the transfers 24%. One `_acg_histogram` now serves both
  devices and histograms once per chunk rather than once per spike, with the chunk width
  taken from the widest window actually present; one strided index builds every Welch
  segment at once; and because `harmonic_analysis`, `spectral_tilt` and `band_power` all
  call the Welch helper as `_welch_csd_gpu(trace, trace, ...)` and keep only `pxx`, a
  `y is x` short circuit stops it computing its own second half and discarding it.
  Paired on an RTX A4000, `T_cuda / T_cpu` for the autocorrelogram goes from 23.302 to
  0.060 at 35000 spikes, and the Welch helper from 1.493 to 0.100 at `nperseg=256`.
  Every output is unchanged bit for bit: the autocorrelogram counts match the previous
  implementation on both devices, and 112 of 112 Welch arrays across 28 input cases are
  identical. The three entry points remain slower on CUDA below roughly 22500 samples,
  where the fixed transfer-and-plan cost is most of the call; that crossover is now
  documented in each `device:` parameter rather than papered over by routing on input
  length, which would make the answer depend on trace length. Record:
  `artifacts/benchmarks/gpu_launch_overhead_0.2.5.md`.
- **With a GPU present, two `device='cuda'` requests were denied in silence.**
  `jnwb/_backend.py` covered two denial reasons -- no usable device, and a device that
  failed part-way through -- and missed the third: a device that exists but which this
  code path cannot use. `vflip` assigned the resolver's answer to `_` and `laminar.py`
  contains no cupy or torch call anywhere, so the request could never be honoured;
  `fit_var_bivariate` gated its GPU branch on `... == CUDA and ridge <= 0`, after
  resolving. Measured on an RTX A4000 by counting `cupy.asarray`: both reached the GPU
  zero times and warned zero times. The caller *without* a GPU was warned and the caller
  *with* one was not, so the better the hardware the quieter the denial. A new
  `jnwb._backend.warn_no_gpu_path` names that third reason, `rdm`'s existing inline
  warning now goes through it, and every `device='cuda'` call either reaches the GPU or
  says why not. Two further defects found while reproducing: `select_optimal_lag`
  re-resolved the device inside its lag loop, so one call with `max_lag=6` emitted six
  identical warnings (`granger_causality(order='auto')` reaches it up to `2*max_lag + 2`
  times), and every one of those warnings named `fit_var_bivariate`, which is not
  exported. Public entry points now resolve once and announce under their own name;
  `fit_var_bivariate` and `select_optimal_lag` take a `context` argument for it.

- **`device=` changed the numbers `gpu_pca` and `compute_population_trajectory`
  returned.** The repository rules file invariant 6 says the device never changes a number; on a live
  RTX A4000 both broke it. `gpu_pca` cast to float32 inside its CUDA branch while
  `_svd_numpy` stayed in float64, and neither function pinned an SVD sign, so
  `gpu_pca(X(4000, 60), n_components=3)` disagreed across devices by
  `max|cpu - cuda| = 8.005` on the returned projections. Align the signs by hand and the
  residue was 6.5e-04, the float32 part. `compute_population_trajectory` was float64 on
  both devices already -- it uses `torch.as_tensor`, not a cast -- and differed only by
  sign, which showed as `max_rel = 2.0`, a trajectory reflected through the origin.
  The working dtype is now chosen before the device branch, by numpy's own linalg
  promotion rule, so both branches see one array; float16 input consequently works
  instead of being rejected on CPU and silently computed in float32 on CUDA. A new
  `jnwb.gpu_pca.pin_component_signs` forces each component's largest-magnitude loading
  positive -- the `sklearn.utils.extmath.svd_flip` convention -- and both functions apply
  it to whichever branch ran. Measured after: 3.1e-12 and 6.5e-13, with no post-hoc
  alignment. `explained_variance_ratio` is unchanged, being sign-invariant. Component
  signs may now differ from previous releases; the subspace, the variance and everything
  reconstructed from the pair are identical. The CUDA path remains the faster of the two
  in float64 (24.2 ms against 29.8 ms on an A4000).

- **Tutorial 00 broke on the two most common foreign-file shapes.** It is the page for a
  file you know nothing about, and it read `acquisition["rate_hz"]` unguarded while
  iterating `info["acquisitions"]` alone. A file storing `timestamps` instead of a
  constant rate printed `None Hz` and then died at section 4 with an uncaught
  `AcquisitionNotFoundError: Series 'lfp' has no constant sampling rate`. A file whose LFP
  lives in a processing module -- where an `LFP` container usually lives -- printed no
  continuous line at all, silently skipped the alignment, and still claimed "Layout
  discovered and aligned without assuming a schema"; the string `processing_continuous`
  did not appear in the script. It now reads both lists, says in words what each absent
  value means, catches an `NWBInspectError` from a series it cannot read, and closes by
  reporting what actually happened. On a processing-module file it recovers the injected
  23.0 Hz it previously never looked for.

- **`epoch_continuous` turned a non-finite onset into an in-bounds extraction of
  nothing.** `np.round(nan * fs).astype(np.int64)` is `INT64_MIN`, and `idx + n_pre` then
  overflowed to a large *positive* start with a large *negative* end. The bounds test
  `0 <= start and end <= n_samples` is true of that pair, so the window took the
  in-bounds branch and `arr[start:end]` returned an empty slice: one epoch of shape
  `(0,)`, reported as a clean extraction, beside a `time_axis_s` of 800 samples. Mixed
  with one valid onset it reached `np.stack` and raised `ValueError: all input arrays
  must have the same shape` -- a numpy error naming neither the onset nor the argument.
  A non-finite onset now raises `InvalidOnsetValueError` naming its index, which is the
  refusal `events` and `event_onsets` already gave for the same value.
- **Onsets on a different clock from the data returned a confident all-NaN array.**
  `start_time` is seconds in the NWB specification and milliseconds in plenty of the
  toolboxes that write these files. Onsets of 1000-5000 against a 1.0 s recording gave
  `epoch_continuous` shape `(5, 800)`, correct dtype, correct time axis, every value NaN,
  and no warning; the mean is NaN, the spectrum peaks at 0 Hz and the figure is blank.
  Under `boundary_policy="nan"`, a warning is now issued when most epochs fall entirely
  outside `[0, n_samples)`, naming both spans and the likely unit. A single stray event
  does not warn, and an epoch overhanging either edge of the recording is ordinary and
  still silent. `time_unit` on an `EventTable` remains a label: the interval table
  carries no extent to check it against, so the check lives where the onsets meet the
  continuous data.
- **A sampling rate was read from one series and reported beside another's samples.**
  `_find_series_leaf` walked a container's whole subtree with `visititems` and took the
  first `data` leaf and the first `rate` leaf **independently**. On an `LFP` container
  holding `lfp_alpha` at 1000 Hz and `lfp_beta` at 500 Hz, `inspect(path)` reported
  `rate_hz: 500.0` beside `data_path: .../lfp_alpha/data` and `data_shape: [100, 4]` --
  `lfp_beta`'s rate against `lfp_alpha`'s array. `inspect(nwb)` said 1000 Hz and
  `acquisition_channel` returned `lfp_alpha` at 1000 Hz: three answers for one object.
  A rate that belongs to different samples is not a visible error; it shifts every
  frequency by the ratio of the two rates. `data` and `rate` now always come from the
  same group, and a container holding several series yields several members rather than
  one blend of them.
- **`acquisition_channel` returned a transposed recording as a channel trace.** The
  channel axis of a 2-D series was decided by `shape[0] >= shape[1]` -- whichever side is
  longer -- and `acquisition_channel` did not consult even that: it always sliced
  `data[:, channel]` and bounds-checked `shape[1]`. On a channel-major `(64, 1000)`
  `ElectricalSeries` with 64 electrodes, `channel=0` returned the 64 samples `data[:, 0]`
  -- one instant across all channels -- as a 1000 Hz trace; `channel=999` returned
  another such slice instead of raising; and `channel=1000` raised `Channel index 1000
  out of range for series 'es' with 1000 channels` for a file with 64 of them. pynwb
  itself warns on write that such data "is oriented incorrectly", so this is an
  orientation real files are in. The axis is now read from the series' own electrode
  region -- not from the longer side, and not from the whole electrode table, since a
  series may cover a subset of a 384-channel probe -- at all three sites that report
  `layout` and in `acquisition_channel` itself. Where the electrode count settles nothing
  (neither dimension matches it, or the array is square so both do) `layout` is
  `"ambiguous"` and reading a channel raises `AmbiguousLayoutError` rather than return a
  plausible-looking array with the wrong meaning. Time-by-channel files are unaffected,
  and now hold by the electrode count rather than by being taller than wide.
- **jnwb could not read a single-column table that plain pynwb reads.** The smallest
  units table a lab writes has one column, so on disk
  `colnames = array(['spike_times'])`. jnwb's builder repair scalarizes any length-1
  array attribute -- it exists for `description = array(['probe desc'])` -- which turned
  that into the string `'spike_times'`, and the next `list(...)` spelled it out one
  character per column: `ConstructError ... 'colnames': array(['s','p','i','k','e','_',
  't','i','m','e','s','spike_times'])`. Every entry point failed on a file pynwb reads
  without complaint: `inspect`, `events`, `unit_spike_times`, `acquisition_channel`,
  `get_all_units_metadata` and `electrode_inventory`. `colnames` is specified as a
  sequence, so it is excluded from the scalarization, and the `list(...)` is guarded as
  well. This affects **any** single-column `DynamicTable`, not only `units` -- a
  one-column table in a processing module failed identically, and the units-specific
  guard could not have saved it.
- **`decoding` refused valid label sets and reported a false status for others.**
  `np.bincount(labels.astype(int))` counts every integer below the maximum as a class,
  including absent ones, and refuses anything that is not a contiguous non-negative
  integer. One separable 40-trial dataset, 20 per class, relabelled: `{0, 1}` gave
  accuracy 0.846; `{1, 2}` and `{0, 2}` gave `status="insufficient_trials_for_cv"` with
  every metric NaN; `{-1, 1}` raised `'list' argument must have no negative elements`;
  `{'a', 'b'}` raised `invalid literal for int()`. `nested_cv_linear_svm`,
  `majority_baseline` and `fold_majority_baseline` now count with `np.unique`, so any
  two-class label set of adequate size decodes and every metric is identical across
  relabellings. A new `status="insufficient_classes_for_cv"` covers a single-class input,
  which is not a claim about trial counts. Contiguous 0-based integer labels produce
  byte-identical results.
- **`f1` and `auc` depended on what the classes were called.** Both were left to
  scikit-learn's `pos_label=1` default, so `{0, 1}` scored f1 = 0.857143 and the same
  trials as `{1, 2}` scored 0.842105. `{0, 2}` and `{'a', 'b'}` raised
  `pos_label=1 is not a valid label`, and a bare `except ValueError` turned that into a
  NaN AUC for a computable value. The positive class is now `classes[1]`, the second in
  sorted order, which is the class `decision_function` scores toward.
- **The two-step partition pipeline could not consume its own output.**
  `assign_outer_folds` accepts string group ids and reports `outer_fold_status="valid"`;
  `build_inner_validation_partitions` then raised
  `invalid literal for int() with base 10: 'c2'` on that frame. Group ids are opaque
  labels and are no longer cast to `int`. Fold indices and trial ids, which are genuinely
  positional, still are.
- **`Dataset` could not be used as the dict key its own docstring advertises.** The
  dataclass-generated `__eq__` compared the field tuples, which evaluates
  `units_a == units_b` to a DataFrame and then takes its truth value, raising
  `ValueError: The truth value of a DataFrame is ambiguous`. A dict consults `__eq__` on
  every hash collision -- including between a key and an equal copy of it -- so
  `d[dataset] = x` raised for the one use the custom `__hash__` exists to enable.
  `Dataset` and `EpochCollection` now compare their DataFrame fields with
  `DataFrame.equals`. Equality stays finer than `Dataset.__hash__`, which is the
  direction the hash/eq contract requires.
- **`Result` claimed to be serializable without qualification.** `statistics` is
  `Dict[str, Any]` and in this package normally holds NumPy values, for which
  `json.dumps(result.to_dict())` raises `TypeError: Object of type ndarray is not JSON
  serializable`. The contract now states the condition and the `default=` escape hatch.
  `to_dict()` still converts nothing, so no value is coerced or rounded on export.
- **`ontology` documented an immutability it does not have.** `frozen=True` prevents
  rebinding an attribute, not mutation of the list, dict or DataFrame it points at:
  `dataset.sessions.append(...)` succeeds. The module docstring now says so. The unused
  `hashlib`, `json`, `numpy`, `pathlib.Path` and `logging` imports, which advertised
  content-hashing and serialization the module never implemented, are removed.
- **`python -m jnwb.mcp_server` did not start the MCP server.** The launch command in
  `docs/10_extending_jnwb_and_verification.md` failed with "'jnwb.mcp_server' is a package and
  cannot be directly executed", including against the published wheel with the `mcp` extra
  installed, because the `if __name__ == "__main__"` guard sat in `__init__.py`, which a package
  never satisfies. A `__main__.py` now runs the server and the unreachable guard is gone. The
  entrypoint test previously asserted only that a FastMCP object exists; it now runs the
  documented command.
- **`events` nulled an absent code column in silence.** On a file whose interval table has no
  `codes` column -- the usual case for a file from another lab -- `jnwb.events(path)` returned
  `code_column=None, codes=()` with no warning, and `jnwb.events(path, code_column="condition")`
  for a column that does not exist returned the same thing rather than failing, while
  `event_onsets` with that argument raised. The two now agree: a column named by the caller must
  exist, and the default name being absent warns and names the columns that do.
- **Documentation for getting a file in, rather than only for analysing one.** `docs/agents.md`
  states what `pip install jnwb` does and does not deliver to an agent, documents the three MCP
  tools with a client configuration, and lists the nine skills.
  `examples/tutorials/00_your_own_file.py` discovers a layout instead of asserting a fixture's
  values. Common mistakes gains section 9 on assuming a schema. README and quickstart show
  `code_column=`. The sdist now ships `skills/` and `AGENTS.md`.

## [0.2.4] - 2026-09-16

### Added

- Weighted Phase Lag Index (`wpli`, returning a dict) in `jnwb.spectral`:
  Phase-synchronization metric evaluating segment-resolved imaginary cross-spectra, reducing sensitivity to zero-phase-lag coupling without claiming volume-conduction immunity; reports both standard and debiased squared wPLI.
- Laminar phase gradient analysis (`zflip`, `ZFlipResult`) in `jnwb.laminar`:
  Cross-channel phase-gradient analysis and apparent velocity estimation with phase-frequency linearity verification ($R^2 \ge \text{min\_linearity\_r2}$) and per-channel Fourier phase-randomised surrogate testing.
- Standalone representational dissimilarity matrices (`rdm`, `rdm_similarity`) in `jnwb.rsa`:
  Generates condensed or square symmetric RDMs across conditions or time points with any `scipy.spatial.distance.pdist` metric (e.g. correlation, cosine, euclidean, cityblock); evaluates inter-RDM similarity via rank or linear correlation.
- Comprehensive 8-part synthetic NWB tutorial suite:
  Completely independent, zero-relative-import executable tutorials covering NWB inspection, addressing/metadata, spiking PSTH/latency, continuous LFP/Welch PSD/TFR/wPLI, dual exploratory and permutation statistics, laminar CSD/vFLIP/zFLIP, population ensembles/JRSA/decoding, and end-to-end composite pipelines.

### Changed

- Renamed and unified tutorial structure to match canonical 8-part progression.
- Updated Gate 13 preflight assertions to guarantee exact snippet synchronization for all 8 tutorials.

### Fixed

- **`vflip` located the crossover near the centre of the sampled contacts rather than
  where the motif reverses.** Power was z-scored per frequency across contacts, which
  forces every column to zero mean, so both band depth profiles carried zero spatial mean
  and their difference summed to zero identically. The zero crossing of a zero-sum profile
  sits near the centre of the array whatever the truth is, and for a profile linear in
  contact index it is pinned to the midpoint exactly. On a known motif at SNR 100, true
  crossovers of 5.5 / 7.5 / 11.5 / 15.5 / 18.5 contacts were returned with bias
  +3.98 / +2.17 / -0.01 / -1.92 / -4.75, a slope of about 0.31 estimated contacts per true
  contact; the shift matched the removed spatial mean to within 0.5 contacts. The reported
  crossover therefore depended on where the probe sat relative to the motif, which is the
  quantity being measured. The defect was invisible to the previous calibration, which
  placed every synthetic crossover at the shaft midpoint -- the one location where the bias
  vanishes -- and to `test_known_crossover_recovery_multiple_depths`, whose compact
  symmetric bumps also have zero spatial mean.

  Power is now expressed as min-max relative power per frequency across contacts, and each
  band depth profile is rescaled to [0, 1] before the two are differenced to locate the
  crossover. The relative power fraction `P(c, f) / sum_k P(k, f)` was implemented and
  measured first: being simplex-constrained it fixes each column's sum, so the difference
  again sums to zero and the bias is unchanged (+3.81 / +2.25 / +0.11 / -1.79 / -4.43).
  Any normalization constraining a column's mean or sum carries the defect. Shaft-wide
  median |c* - c_true| at SNR 100 falls from 2.28 to 0.99 contacts, and the old estimator's
  residual does not fall with SNR because it is bias rather than noise.
- **`vflip`'s support score had a frequency-grid-dependent null**, so a fixed threshold
  meant different false-positive rates at different recording lengths and `nperseg`. Under
  the null a Euclidean norm over the whole grid grows as `sqrt(n_freqs)` while a band mean
  over `n` bins has null scale `1/sqrt(n)`; the score combined one of the former with two of
  the latter, giving a null that fell as `n_freqs^(-1/2)` and a null median that shifted by
  `-0.5 * ln(n_freqs)`. That law reproduced the measured shift across a 126 -> 1001 bin
  sweep to within 0.27, exactly at the largest grid. The spectral distance is now an RMS
  across bins and the band-derived terms are returned to unit null scale, so every factor is
  grid-free. The calibration now measures a null false-positive rate varying by 0.000 and a
  recovery rate of 1.000 across the (length, nperseg) sweep.
- **`vflip`'s acceptance was not false-positive controlled.** At the old default threshold
  of 6.0 the estimator accepted white noise in 0.37 of trials, AR background in 0.43 and
  parallel bands in 0.30, against 0.47 recovery for a true motif at SNR 1 -- a rank AUC of
  0.568, with no threshold separating the two distributions. The estimator is recalibrated
  end to end by `scripts/calibrate_vflip.py` over crossover location, channel count, pitch,
  frequency-grid density, orientation, missing contacts and SNR, against the existing null
  families. AUC is now 1.000 over 120 null and 810 recoverable-alternative trials. The
  default `min_support_score` changes from 6.0 to **3.75**, selected at maximum margin
  inside the band of thresholds satisfying a criterion declared before the calibration ran:
  pooled null false-positive rate <= 0.05, recovery >= 0.80, median |c* - c_true| <= 1.5
  contacts among accepted trials in the central half of the shaft, and null false-positive
  rate varying by <= 0.05 across frequency grids. At 3.75 the measured values are FPR 0.000,
  TPR 0.999, median error 1.41 contacts and grid spread 0.000. Threshold 6.0 was not
  preserved for compatibility: it belonged to a different score.

  Recovery requires a clearly resolved motif: acceptance is 0.000 at SNR <= 2, 0.367 at
  SNR 5 and 1.000 from SNR 10, and median crossover error falls from 1.59 contacts at SNR 10
  to 0.95 at SNR 50. At 5000 samples neither the old nor the repaired estimator localizes
  the crossover to better than about 6 contacts at SNR 4, which is an information limit of
  the recording rather than a property of the normalization.

- **`vflip`'s crossover is still shrunk toward the centre of the shaft, and the receipt now says
  so.** The 0.2.3 defect was a zero-sum profile that pinned the crossing to the centre
  regardless of SNR. What remains is attenuation that recedes as noise falls. Regressing
  estimate on truth over crossovers at 20-80% of a 24-contact shaft, now computed by the
  calibration itself: slope 0.703 at SNR 20, 0.804 at SNR 100, 0.864 at SNR 1000, against 1.0
  for an unbiased locator. At SNR 20 the mean signed error runs from +2.40 contacts at 20% of
  the shaft to -1.87 at 80%. The previous receipt could not have shown this: its crossover table
  reported only median |c* - c_true|, which stayed between 1.04 and 1.81 at every depth because
  it cannot see a bias that changes sign. Cause: at SNR 20, 35 of 51 gamma-band bins and 7 of 12
  beta-band bins carry no laminar source, so the per-trial min-max range is estimated from noisy
  extremes and each profile is compressed toward its interior. No correction factor is applied;
  the shrinkage is reported in the calibration, documented on `VFlipResult.crossover_contact`,
  and pinned by a test in both directions. Treat a crossover near either end of the shaft as a
  bound, not a point estimate.
- **`phase_locking_index` folded the recording onto itself.** It called `np.interp(spike_times,
  lfp_timestamps, lfp_phase, period=2*np.pi)`, but `np.interp`'s `period` is the period of the x
  coordinates, not of `fp`, so spike times and LFP timestamps were wrapped modulo 6.2832 SECONDS
  and each spike took the phase of an unrelated moment. A unit locked to phase 0 with 2 ms
  jitter, true resultant length 0.995, reported `pli` 0.80 over 6 s, 0.31 over 60 s and 0.10
  over 600 s. Phase is now interpolated through its unit vector, giving 0.804 / 0.808 / 0.803
  and a `rayleigh_z` of 473.9 against an analytic 474.0. The Rayleigh p-value is also clamped
  below: the series expansion goes negative at large z, and a negative p passes every `p <
  alpha` test.
- **`compute_response_metrics` differenced raw spike counts over unequal windows.** The defaults
  are 0.200 s of baseline against 0.150 s of response, so a unit firing at a constant rate
  scored a response it did not have, growing as the square root of the rate: z = -0.47 at 20 Hz,
  -1.04 at 100 Hz, -1.91 at 500 Hz. `classify_response_significance` takes abs(z), so a fast
  enough non-responsive unit is certified as responding. Rates are now z-scored instead of
  counts, which is exactly a no-op when the windows are equal. A baseline with no across-trial
  variance also left `response_zscore` at its initialised 0.0, reading as no response for the
  strongest possible evidence -- a unit driven at 133 Hz from a silent baseline returned z =
  +0.00, confidence none. It now returns NaN with confidence undefined.
- **`jrsa` permuted the feature axis for whole-representation metrics.** `cka`, `rv`, `hsic`,
  `distance_correlation`, `procrustes` and `rsa` reshape to (n_observations, n_features) and
  ignore `axis`, and all are invariant to a permutation of features, so the null collapsed to a
  point mass and p was exactly 1.0 whatever the data said. The permutation axis is now taken
  from the metric. Measured false-positive rate over 200 independent datasets: 0.060, 0.045,
  0.055, 0.050, 0.050 and 0.050 against a nominal 0.05, with a linearly related pair still
  detected at p <= 0.006.
- **`_adf_pvalue` compared a Dickey-Fuller t-statistic to the normal distribution.** The DF null
  is shifted well to the left (5% critical value near -2.86 with a constant, not -1.645), so it
  certified 48.4% of pure random walks as stationary at n = 200 and 46.0% at n = 2000, while its
  docstring called itself conservative. `stationarity_ok` and `ok_for_interpretation` on Granger
  results were therefore near coin flips on exactly the series a user needs warned about. It now
  defers to `statsmodels` MacKinnon p-values for the same regression: 0.049 at n = 200 and 0.049
  at n = 2000, with 100/100 stationary AR(1) series still rejecting the unit root.
- **`cross_modal_comparison` reported the selected lag's uncorrected p-value.** On independent
  white noise over 101 lags it called 99.5% of runs significant. It also built its lag set as a
  symmetric sweep of +-min(|lo|, |hi|), so (0, 500) searched nothing and (100, 500) searched
  +-100 ms. The lag set is now exactly what was documented, and the result carries
  `lag_corrected_pvalue` from a circular-shift max-statistic null (measured FPR 0.043). Because
  a shift relands a peak inside the window about n_lags / n_samples of the time,
  `lag_search_resolution_floor` reports that ratio and `warnings` flags it above 0.05.
- **`transfer_entropy` was blind to a collapsed discretization.** A collapse yields FEWER joint
  states, so `samples_per_joint_state` rises and the undersampling check stays quiet. With spike
  counts averaging 0.05-0.1 per bin, every quantile edge lands on 0 and the series maps to one
  symbol: on data where X drives Y at lag 1 it returned TE = 0.0000 bits, p = 1.0,
  `ok_for_interpretation` True and no warnings. It now reports `n_realized_states_x` and
  `n_realized_states_y`, and warns when the discretization collapses.
- **`permute_labels` with `scheme=within_group` returned a vacuous null for nested designs.**
  When each group carries one condition there is nothing to permute: 1000 of 1000 draws came
  back identical, and `build_permutation_plan` emitted a 500-row manifest carrying one distinct
  digest while reporting `group_composition_preserved: True`. It now raises with the reason and
  the alternatives, and the plan reports `n_permutable_groups` and `n_distinct_draws`.
- **`repair_lfp_trials` substituted away time-locked evoked responses.** The detector is cross-
  channel synchrony, and an evoked response is synchronous by construction, so it was flagged
  like an artifact and replaced by the cross-trial median of itself. The trial average survived
  while single-trial variability did not: the correlation between true single-trial amplitude
  and the repaired peak fell from 0.9996 to 0.4607. A new `max_trial_fraction` (default 0.5)
  never substitutes a sample flagged on more than half the trials, which is where the
  substitution becomes self-defeating. A rare artifact on 3 of 40 trials is still fully
  repaired.
- **`_rv` was not centred, although `_cka` beside it is.** Any two representations sharing an
  offset therefore looked identical: two independent Gaussian samples shifted by +50 returned RV
  = 1.0000, now 0.178.
- **`xflip` treated a skipped surrogate test as a passed one.** With `n_surrogates=0` it set
  significance True and returned `accepted=True` alongside p = NaN. Pure noise was accepted in
  119 of 120 seeds, and the test would have rejected 113 of them. Acceptance now requires the
  test to run, matching `zflip`'s documented contract.
- **The top multitaper bin was half-size at odd `n_fft`.** One-sided scaling excluded the last
  bin unconditionally, but an rfft grid only has a Nyquist bin when `n_fft` is even. Integrated
  power against the variance went from 0.9111 to 0.9999 at n = 101.
- **`imaginary_coherency`'s denominator guard was unit-dependent.** The product of two PSDs
  scales as the fourth power of amplitude, so an absolute 1e-30 clip collapsed the estimate for
  recordings stored in smaller units: `icoh_mean` held at -0.5144 to a scale of 1e-6, then fell
  to -0.000142 at 1e-8 and to zero below. The floor is now relative, and the estimate is
  identical across sixty decades of amplitude.
- **`confirmatory_compare` told callers to re-correct `q_parametric` across hypotheses,** which
  compounds two BH passes. It now points at the raw p-values. `jrsa` reports a shape mismatch as
  a contract error naming both shapes rather than a raw broadcast failure, and the release
  gate's own smoke test is repaired: it asserted `hasattr(wpli_res, 'wpli')` on a dict, which is
  always False, and used a key name, `wpli_debiased`, that does not exist.
- **`jrsa` accepted a seed it never used.** It spells its seed `random_state`, while
  `connectivity`, `laminar`, `statistics` and `permutation` all spell it `seed`; and it forwards
  unrecognised keywords to the metric, every one of which ends in `**kwargs`. `jrsa(...,
  seed=0)` was therefore accepted in silence with `random_state` still None, so the permutation
  test was entropy-seeded and the result was not reproducible: four identical calls on one
  dataset returned p = 0.2736, 0.3333, 0.2637, 0.2935, against 0.2189 four times with
  `random_state=0`. The same hole swallowed misspelled and misdirected metric options, which
  then returned a default-parameter answer. `seed` is now an alias for `random_state`, passing
  both is refused, and a keyword the chosen metric does not declare raises a TypeError naming
  the options it does accept.
- Strengthened scientific boundary assertions: replaced all absolute volume-conduction immunity claims with precise zero-phase-lag sensitivity reduction statements.
- Upgraded release gate smoke suite to test 0.2.4 additions (`wpli`, `zflip`, `rdm`).
- Gate 6 (dataset independence) now scans every durable user-facing surface recursively:
  `docs/**/*.md`, `examples/**/*.py`, `examples/**/*.ipynb`, and root documents (`README.md`,
  `CONTRIBUTING.md`, `AGENTS.md`, `CLAUDE.md`). Previously `README.md`, `CONTRIBUTING.md`,
  `examples/quickstart_jnwb.py`, `examples/notebooks/*.ipynb`, and non-numbered example modules
  were unscanned. `CHANGELOG.md` remains exempt as a historical record, now via a named
  `DATASET_SCAN_EXEMPT` entry carrying its reason rather than a silent omission.
- Corrected the Gate 6 docstring, which described a narrower surface (`docs/*.md`,
  non-recursive, `examples/` unmentioned) than the code actually scanned. An independent RC
  audit read the docstring rather than the globs and reported a coverage gap that did not exist;
  a regression test now asserts the docstring names the surfaces it scans.
- Release gate STEP 0 checks that the required release/test tooling declared by the `[test,docs]`
  extras is present in the active environment before qualification begins, exiting with the exact
  provisioning command when it is not. This is a presence check on the named distributions, not a
  proof that every dependency constraint is satisfied; `pip check` in STEP 6 remains the
  authoritative installed-distribution consistency check. Motivation: an interpreter lacking the
  declared docs tooling does not fail loudly, it silently measures something else -- an audit run
  on such an interpreter recorded `1 failed, 1021 passed` where the strict-MkDocs test could not
  import MkDocs.
- README no longer presents `pip install jnwb==0.2.4rc1` as currently available. The unpublished
  release candidate is labelled as such, with the executable source-install path given and the
  post-publication command retained (preserving version synchronisation for Gate 10).
- Removed the one-off `jnwb-unified-rev.md` external-review dossier from the repository root.
- **Canonical tutorial NWB built an out-of-bounds electrode region.**
  `build_canonical_tutorial_nwb` assigned its two units to the hardcoded electrode rows `[10]`
  and `[18]`, valid only while `n_channels > 18`. At `n_channels=12` the second unit referenced a
  nonexistent row: newer HDMF rejects the dangling `DynamicTableRegion` at write time, while
  older HDMF accepted it and raised only on read, so CI failed on every matrix leg while stale
  local environments passed. Unit contacts are now derived from `TUTORIAL_UNIT_DEPTH_FRACTIONS`
  (a unit sits at a physical depth on the shaft, so its row scales with the contact count),
  reproducing the historical `(10, 18)` exactly at the default 24 channels and staying in range
  for any supported length. `_validate_electrode_indices` enforces
  `0 <= index < len(electrodes)` at construction with the offending values named, on every
  dependency version, and the chosen contacts are reported in the ground-truth dictionary.
  Nothing is truncated, padded, duplicated, or invented: an unrepresentable request raises.
- The tutorial laminar crossover contact is now an explicit constant with a guard.
  `crossover_true` was hardcoded at 10.5 while `synth_laminar_motif` requires
  `c_crossover <= n_channels - 1`, so any `n_channels <= 10` failed deep inside the motif
  generator with a message about `c_crossover` rather than about the caller's argument.
  `build_canonical_tutorial_nwb` now rejects such a shaft up front, naming the constraint. The
  crossover is ground truth the tutorials assert against, so it is not scaled to fit.
- **CRITICAL: cross-spectral ratio estimators reported perfect coupling for independent
  signals.** `cross_area_coherence` used `nperseg = min(N, 4096)`, which puts every input up
  to ~8192 samples into a *single* Welch segment. With one segment
  `|X Y*|^2 = |X|^2 |Y|^2` holds exactly, so magnitude-squared coherence is 1.0 at every
  frequency for any two signals. Two independent Gaussian traces of 4096 samples -- about 4 s
  of LFP at 1 kHz -- returned `band_coherence = 1.0` with no warning, and the surrogate test
  could not catch it because the surrogates saturate at 1.0 as well. This is an algebraic
  non-identifiability, not an estimation error.
  The same defect was then found in two sibling estimators that divide a cross-spectrum by the
  auto-spectra: `imaginary_coherency` (`coh_mag_mean = 1.0` for N <= 1024) and `wpli`
  (`wpli = 1.0` for N <= 256 under its default `nperseg = min(N, 256)`).
  All three now derive `nperseg` as `N // 8` (capped at each function's previous ceiling) and
  refuse any segmentation yielding fewer than `MIN_IDENTIFIABLE_SEGMENTS = 2` segments. Two is
  the mathematical boundary, not a quality recommendation: the null expectation of coherence
  is still about `1/K`, so K = 2 carries a null mean near 0.5. The new default was chosen by
  comparing candidate segment lengths on independent and known-coupled synthetic signals for N
  from 1024 to 60000; `N // 8` separated coupled from null better than `N // 4` at every length
  tested, and no fixed length serves both short and long traces. Null coherence was measured
  rather than assumed: `E[C]` tracks `1/K` to within 1-6 %, the excess growing with K because
  50 %-overlapped segments are correlated. `wpli_debiased_sq` was verified to remain
  approximately unbiased under the null (|mean| < 0.02 across K), which plain wPLI is not.
  `cross_area_coherence` gains `nperseg` and `noverlap` parameters and reports `nperseg`,
  `noverlap` and `n_segments_used`, since K is required to interpret any coherence it returns.
  Surrogates are verified to use the same segmentation as the observed statistic.
  Plain PSD estimators are deliberately NOT gated: a one-segment periodogram is noisy but not
  degenerate.
- `zflip` shared the single-segment degeneracy, and it disabled one of zflip's own gates.
  Its default `nperseg = min(N, 256)` gave one STFT segment at `N <= 256`, where adjacent
  wPLI saturates at exactly 1.0 for any input -- so the documented `min_wpli` acceptance
  gate passed unconditionally, and a gate that always passes is not a gate. The default is
  now `min(max(N // 2, 8), 256)` and a segmentation yielding fewer than two segments is
  refused. `N // 2` rather than the coherence family's `N // 8`: zflip fits a phase slope
  inside a narrow band and needs at least 3 frequency bins there, so segment length cannot
  be traded for segment count. This preserves the historical 256-sample segment for every
  `N >= 512`, and a real travelling wave is now detected at `N = 256`, where the saturated
  statistic previously caused rejection.
- Corrected the `zflip` docstring claim that the delay bound `|tau| < 1 / (2 df)` prevents
  phase-wrap aliasing. The bound is applied to the *estimated* delay, and a true delay
  beyond the interval aliases to a smaller value that satisfies it, so the check cannot by
  itself detect wrapping. The surrogate test is what rejects such cases, so `accepted`
  rather than `delay_identifiable` is the field to trust for large true delays.
- **INTENTIONAL BREAK (0.2.4):** `wpli` and `imaginary_coherency` raise `ValueError` for
  traces of unequal length. Both took `n = min(len(x), len(y))` and silently discarded the
  tail of the longer trace, so the two signals no longer described the same interval and
  nothing in the result said so. Truncation changes which samples are compared, which is the
  caller's decision. Found during the 0.2.4-04 independent numerical audit.
- Corrected stale `nperseg` defaults in the `wpli` and `imaginary_coherency` docstrings, which
  the segmentation repair had invalidated. A test now asserts the documented default matches
  the implementation, since this drift was introduced by a repair and not caught by any gate.
- **INTENTIONAL BREAK (0.2.4):** `cross_area_coherence` raises `ValueError` when its two
  traces have different lengths. It previously logged a warning and returned a dict of zeros:
  `peak_coherence_value` was `0.0`, which is exactly what a genuine measurement of no coupling
  looks like, no key marked the result as absent, and the log line is invisible unless the
  caller configured logging. Coherence is defined only between paired samples, so unequal
  lengths are malformed input rather than a zero-coupling result; truncating or padding to a
  common length is the caller's decision. The pre-release candidate is the correct boundary for
  removing this behaviour.
- `cross_area_coherence` rejects 2-D input with a `ValueError` naming the argument and its
  shape. A 2-D array was previously indexed as if it were 1-D, making `nperseg` the channel
  count and taking `argmax` over the flattened array; every shape tested failed, but with an
  `IndexError` or `TypeError` from inside the estimator that named neither the argument nor
  the contract.
- Release verification now exercises the tutorials against the **installed wheel** (0.2.4-03).
  The distribution job previously imported the installed package and ran four inline workflows;
  the tutorials -- the only end-to-end consumers of the public API -- ran solely from the
  checkout with the repository on `PYTHONPATH`. That configuration cannot detect a subpackage
  omitted from the wheel or an import that only resolves from the source tree. CI and the local
  release gate (new STEP 8) now run all eight tutorials on the clean-venv interpreter with
  `PYTHONPATH` stripped and the working directory outside the repository, and
  `tests/test_workflow_release_policy.py` fails if either check is removed or reordered before
  installation.
- The release gate no longer hardcodes the expected version. `jnwb_source_version()` parses
  `__version__` from the source tree and the isolated smoke test compares the installed wheel
  against it, removing a hand-maintained literal of the same drift class the documentation
  gates exist to prevent.
- **wPLI and zFLIP depended on the amplitude units of the input.** An absolute `1e-12`
  cutoff on the imaginary cross-spectrum was applied after STFT scaling. For a coupled pair at
  amplitude `1e-6`, `wpli` returned `0.0`; at `1e-4` to `1e-3`, the range of volt-scaled LFP,
  `wpli_debiased_sq` returned `0.0`; and `zflip` rejected a real travelling wave at `1e-6`.
  The cutoff is now relative to each cross-spectral magnitude (`spectral.ZERO_LAG_RTOL`), and
  `wpli`'s CPU path, its CuPy path and both `zflip` loops share one implementation. Results are
  identical from amplitude `1e-9` to `1e3`.
- **INTENTIONAL BREAK (0.2.4):** `wpli` and `imaginary_coherency` raise `ValueError` for empty
  input, NaN or Inf samples, or a `freq_range` containing no frequency bin. Each previously
  returned `0.0`, indistinguishable from "no coupling". Identical signals still report `0.0`,
  where every imaginary term is exactly zero.
- **`wpli(device='cuda')` never ran on a GPU.** `cupy.divide` rejects `where=`; the error was
  caught and logged, and CPU results were returned. It now executes on CUDA and matches the CPU
  to 1e-15. `wpli` and `imaginary_coherency` resolve the device through `_backend`, reject
  unrecognised device names, and emit a `RuntimeWarning` on fallback instead of a log message.
  See `artifacts/benchmarks/cuda_parity_0.2.4.md`.
- **INTENTIONAL BREAK (0.2.4): `zflip` inference and identifiability.**
  - A delay is identifiable only when every adjacent contact pair is, as the docstring stated.
    The code required about half, and summed every pair's delay into the spatial fit: one
    incoherent contact biased a 12-contact estimate by 16%, and on 3 contacts a delay of
    -9.0 ms was accepted for a true +1.0 ms.
  - `n_surrogates=0` skips the test and now gives `accepted=False`. It previously accepted
    with `p_value=NaN`.
  - `ValueError` for `alpha` outside (0, 1), a negative or non-integer `n_surrogates`,
    `min_linearity_r2` or `min_wpli` outside [0, 1], a malformed `freq_range`, or non-finite
    input. NaN input was previously processed.
  - A result rejected for too few frequency bins reports `mean_wpli` and `adjacent_wpli` as
    NaN rather than `0.0`.
  - Default `nperseg` is `min(max(N // 2, 8), 256)`, unchanged for `N >= 512`; a segmentation
    giving one segment raises. With one segment adjacent wPLI is 1.0 for any input, which made
    `min_wpli` inert for `N <= 256`.
  - The docstring states what the delay measures: the slope of the averaged cross-spectral
    phase, a group delay, which zero-lag mixing pulls toward 0 (equal-power mixing halves it).
    Both statements are tested against constructed signals.
- **INTENTIONAL BREAK (0.2.4): `rdm` and `rdm_similarity`.**
  - `rdm` raises `ValueError` when the metric is undefined for a condition pair (correlation
    distance of a zero-variance row, cosine distance of a zero-norm row). Such distances were
    set to `0`, declaring the condition identical to every other.
  - `jrsa(metric="rsa")` returns NaN in that case again. Delegating to `rdm` in 0.2.4rc1 had
    made it return a finite similarity, where its earlier `pdist` + `spearmanr` implementation
    returned NaN; `tests/test_rsa_oracle.py` compares against that implementation.
  - `rdm_similarity` raises for a non-symmetric matrix, a nonzero diagonal, or a condensed
    length that is not `N(N-1)/2` (including empty input, which returned `0.0`). A zero RDM
    under `'cosine'` returns NaN rather than `0.0`. The docstring notes that its p-value treats
    RDM cells as independent and is not a test of RDM relatedness.
  - `rdm(device=...)` validates the name and warns that there is no GPU implementation; any
    string was previously accepted and ignored. `'manhattan'` is no longer listed as a metric
    (`pdist` does not accept it; use `'cityblock'`).
- **vFLIP calibration receipt described an earlier estimator.** The 0.2.2 receipt predates the
  support-score density normalization and the crossover polarity rule, and no generator was
  kept. `scripts/calibrate_vflip.py` regenerates `artifacts/benchmarks/vflip_calibration_0.2.4.md`
  from the shipped estimator, recording a hash of the `vflip` source that
  `tests/test_vflip_calibration_receipt.py` checks.
- The harness test for hardcoded symbol counts had matched nothing since it was written: the
  `\b` word boundaries in its pattern were stored as backspace characters. Two docstrings in
  `jnwb/rsa.py` had the same corruption (`\rho`, `\tau`, `\frac`).
- **INTENTIONAL BREAK (0.2.4): undefined results no longer come back as numbers.**
  - `spectral_tilt`, `harmonic_analysis` and `band_power` raise `ValueError` for empty, NaN or
    Inf input; they returned 0.0 or NaN powers. A trace with no positive power in range gives
    NaN `exponent`, `offset` and `fit_quality`, and NaN `fundamental_freq` and `harmonic_ratio`,
    instead of 0.0; a constant trace had reported a fundamental at the first bin. All three
    resolve `device` through `_backend`, reject unrecognised names and warn on fallback.
  - `band_power` raises when the baseline has no power in `freq_range`; it returned the linear
    power in place of a dB value. The baseline gets its own Welch grid; a baseline shorter
    than 4096 samples and of a different length from the trace raised `IndexError`.
  - `harmonic_ratio` is P(fundamental) / (P(fundamental) + sum of P(orders 2..N)). Order 1 is
    the fundamental itself and was summed into the harmonics, capping the ratio at 0.5.
  - `laplacian_reference` raises for a single channel, which returned zeros.
  - `rate_in_window` and `fires_in_window` raise for a window of non-positive width (0 Hz and
    `False`), non-finite bounds or spike times, and unsorted spike times, which were miscounted.
  - `shuffle_pvalue_paired` and `shuffle_pvalue_unpaired` raise for NaN or Inf values, which gave
    the minimum p-value 1/(n_shuffles+1), and for `n_shuffles` < 1. The paired test raises for
    unequal lengths instead of truncating to the shorter. Fewer than two observations return
    `(nan, nan)` instead of `(0.0, 1.0)`.
  - `raster_psth` returns NaN mean and SEM for zero onsets (zeros) and validates `win_ms` and
    `bin_ms`.
  - `network_topology` raises for a non-square matrix or a NaN or Inf off-diagonal entry, which
    counted as no edge.
  - `xflip` rejects input containing a zero-variance channel and reports its correlations as NaN.
    They were set to 0, which the partition search reads as a block boundary.
- **Results depended on the amplitude units of the input** (absolute `1e-12` offsets and cutoffs).
  - `jrsa` with `metric` `cka`, `rv`, `distance_correlation` or `cosine`: CKA of the same data was
    0.72, 0.08 at `1e-3` scale and 1e-13 at `1e-6`. These metrics are now scale invariant and
    NaN for a constant or zero input (previously 0.0). `standardize` and `normalize`
    preprocessing no longer add an offset.
  - `vflip` and `vflip_from_lfp`: a motif accepted at unit scale was rejected at `1e-6`, the scale
    of LFP in volts. The PSD is rescaled to its maximum before the per-frequency
    standardization floor. Regenerating `artifacts/benchmarks/vflip_calibration_0.2.4.md`
    reproduced every calibration outcome exactly; only the estimator hash changed.
  - `detect_band_outliers`, and so `repair_band_artifacts`, flagged nothing at `1e-12` power scale;
    the degenerate-scale test is now relative to the data, and non-2-D or non-finite input
    raises. The robust z-scores of `bad_trials_single_channel` and
    `bad_channels_from_correlation` use the same relative test.
- **`jrsa` on CUDA did not match the CPU.** `pearson` returned 0.0 for a constant vector (CPU: NaN)
  and -0.007 for a true -0.27 at `1e-7` scale; `spearman` broke ties by position (-0.072 against
  -0.088 on tied data). The GPU paths now compute the CPU definitions.

## [0.1.7] - 2026-09-11

### Fixed

- Monte Carlo p-values use `(b+1)/(B+1)` in `permutation_test`, `shuffle_r2_ci`, and
  jRSA `_p_from_null`; GPU jRSA permutations are seeded from the caller's `Generator`.
- `compare_groups(paired=True)` raises `ValueError` on unequal lengths instead of falling
  back to an independent test.
- `cross_modal_comparison` validates `(freq, time, trials)` / `(time, trials)` layout.
- `spike_mutual_information` bin grid matches `bin_spikes`.
- `granger(order="auto")` IC matches `select_optimal_lag`.
- `granger_spectral` computes per-band surrogate p-values.
- `band_power(normalize=True)` requires a baseline.
- `transfer_entropy(estimator="symbolic")` reports embedded `n_times`.

### Changed

- jRSA metrics renamed to exact estimands: `granger_ssr_ftest`,
  `transfer_entropy_histogram_nats` (legacy names raise with migration hint).
- `granger_causality` deprecated; canonical estimator is `granger` → `DirectedResult`.
- Sdist excludes `tests/` and `scripts/` via `MANIFEST.in`; release/CI forbidden-manifest
  checks enforce the same policy.

### Fixed (final independent audit)

- `granger` VAR order guard accepts `n_obs > n_params` (not `n_obs > n_params + 1`).
- `fit_var_bivariate` / deprecated `granger_causality` raise on undersampled series.
- `UnitAnalyzer.psth` bin grid matches `bin_spikes` (`round` convention).
- `compare_groups(paired=True)` requires at least two pairs.
- `spike_mutual_information` raises on empty spike trains.
- `band_power` raises when the requested band has no Welch bins.
- jRSA CuPy bootstrap CIs seeded from the caller `Generator`.
- Docs: `band_power` examples, `JRSAResult` fields, AGENTS recipe, MCP pointer.

### Closure (second audit RG)

- `jrsa(align='dtw')` raises when `dtw-python` is absent; no silent downsample fallback.
- `jnwb-lfp-spectral` skill routes `band_power`, `aggregate_to_db`, and core filters.
- Removed promotion/subject-ID residue from generic `jnwb/` docstrings and examples.

## [0.1.6] - 2026-09-10

### Changed

- **`import jnwb` defers heavy submodules.** Ontology, statistics, metadata, decoding,
  onset-fitting, analyzer, viz, and `visual_qc` exports resolve through `__getattr__` and
  `jnwb._lazy_exports` so scipy.stats, sklearn, matplotlib, and pynwb are not pulled in
  until a deferred symbol is accessed.
- **`scripts/benchmark_import.py` measures the workspace tree.** Subprocess probes now set
  `PYTHONPATH` to the repository root so an installed site-packages copy cannot mask the
  tree under development. The script reports warm median/mean/stdev, and `--profile` writes
  `artifacts/benchmarks/import_breakdown.json` with importtime attribution.
- **HDMF builder repairs are scoped to jnwb-owned NWB reads** (`jnwb.nwb_io.read_nwb`,
  `nwb_read_io`). `import jnwb` no longer replaces `BuildManager.construct` for the whole
  interpreter. All jnwb package read paths route through the read boundary.
- **Missing `session_description` fails loudly** with `MissingRequiredNWBFieldError` instead
  of inserting a synthetic value.

## [0.1.5] - 2026-09-10

Closes the open GitHub issues: citations, GPU and parallel execution, notebooks, the import
benchmark, and an HSIC defect found while checking one of them.

### Fixed

- **HSIC accepted only 2-D inputs.** `_hsic` flattened `x1` but never `x2`, so `jrsa` with
  1-D, 3-D, or mixed-rank inputs raised `ValueError: XA must be a 2-dimensional array` from
  `cdist`. Both sides are now reshaped to `(n_samples, n_features)`.

### Added

- **`complex_tfr(device='cuda')`** convolves with `cupyx.scipy.signal.fftconvolve`, falls
  back to CPU with a `RuntimeWarning`, and records the device it used on `ComplexTFR.device`.
  64 channels x 10k samples x 40 frequencies: 1.27 s CPU, 0.61 s on an RTX A4000.
- **`directed_network(n_jobs=)`** runs node pairs through `_parallel.parallel_map`. Six
  nodes at `n_jobs=8`: transfer entropy 103.4 s -> 19.6 s, Granger 6.44 s -> 5.28 s. Results
  are identical for any `n_jobs`.
- **`docs/references.md`** — published sources per method with DOIs resolved on Crossref,
  linked from the docs nav. The docstrings of the implementing functions cite the same
  entries.
- **`examples/notebooks/01_spectral_and_inference.ipynb`** on synthetic data, executed in CI
  by `tests/test_notebooks.py` (9.7 s). Needs the `test` extra, which gained `nbclient`,
  `nbformat` and `ipykernel`.
- **`scripts/benchmark_import.py`** measures cold (empty bytecode cache) and warm
  fresh-process imports and rewrites `artifacts/benchmarks/import_profile.txt`: 50445 ms
  cold, 9115 ms warm, 111 public symbols on Python 3.14.3.
- `docs/01_architecture_and_philosophy.md` gained an NWB/PyNWB/HDMF section, and
  `docs/install.md` a GPU and parallel execution section.

## [0.1.4] - 2026-09-10

Closes the boundary defects a review found in 0.1.3: executable code that gave one
project's names meaning, and a gate that passed it.

### Breaking

- **`cross_area_coherence` requires `freq_bands`.** `None` meant `CANONICAL_BANDS`, so the
  band taxonomy behind every band p-value was chosen for the caller. Pass
  `freq_bands='canonical'` to keep 0.1.3 numbers, or a `{name: (fmin, fmax)}` dict.
  `phase_slope_index` already worked this way.
- **MCP `get_event_codes_and_timings` no longer prefers a table named
  `omission_glo_passive`.** With no `event_group_path` it reads `trials`, else the file's
  only interval table, else returns `AmbiguousPath` listing the tables. An explicit path
  that does not exist returns `PathNotFound`; it used to return the first table instead.

### Added

- **Gate 12 (Project Identifiers).** Parses `jnwb/` and fails on any code string or
  identifier containing a project name. Docstrings and comments are skipped. The
  deprecated `OMISSION_*_DIR` variables are the only allowed names. Gates 1 and 6 both
  passed the MCP default above.

### Changed

- `import jnwb` logs a warning when it cannot install its hdmf `BuildManager` repair; the
  failure was silent. The patch is unchanged and still replaces `BuildManager.construct`
  process-wide on import.
- Removed `docs/12_interactive_analyses.md`, which presented one project's analysis and
  results as jnwb documentation.
- Removed project references from two strings in `jnwb/` that Gate 12 flagged.
- `artifacts/context.md` and `docs/memory.md` are folded into `AGENTS.md`, which opens with
  a map of the repository. Four `memory.md` recipes had wrong signatures.

## [0.1.3] - 2026-09-09

Fixes the blocker that made 0.1.1 uninstallable, corrects three defects in
`cross_area_coherence`, renames a path constant that misled every consumer, and removes
a class of silent GPU and import failures. 0.1.2 was never released.

### Breaking

- **`jnwb.paths.REPO_ROOT` is renamed `PACKAGE_ROOT`.** It resolves from `paths.py`'s own
  location, so in a consuming project it named the *jnwb* checkout, not the caller's
  repository, and the path was well-formed enough that nothing failed. One project had 41
  live files building inputs and outputs from it. `REPO_ROOT` still resolves and warns;
  it is removed in 0.2.0. `describe()` reports both keys for this release. To get your own
  root, anchor to your own file.
- **`cross_area_coherence` returns different p-values.** The surrogate draws changed, and
  long signals now draw 50 surrogates instead of 10. Receipts quoting a p-value from this
  function will not reproduce. Pass `n_surrogates=10` for the previous cost.
- **`gpu_pca(device="cuda")` on a machine without CUDA** now computes in float64 NumPy
  rather than float32 torch-on-CPU, and warns. Previously "cpu" meant two different
  precisions depending on which device string you passed.
- **An unrecognised `device` string raises `ValueError`** instead of falling through to
  the CPU unannounced.

### Fixed

- **`requires-python` upper pin (JNWB-001).** 0.1.1 declared `>=3.12, <3.13`, so
  `pip install jnwb==0.1.1` failed on every current interpreter and silently resolved
  users to 0.1.0 -- older code than they asked for. jnwb is a pure-Python `py3-none-any`
  wheel with no ABI reason for a ceiling. Declared support is now `>=3.12` with no upper
  bound, classifiers cover 3.12/3.13/3.14, and CI tests the floor and the newest declared
  version.
- **`cross_area_coherence` surrogate null was unseedable (JNWB-003).** The generator was a
  hardcoded `default_rng(42)` with no parameter, so every caller received the same 50
  surrogates and no seed could be recorded. Adds `rng=`, and returns
  `surrogate_seed_entropy` (`None` when the caller supplied the generator).
- **`cross_area_coherence` could mix estimators inside one null (JNWB-004).** The GPU path
  sat inside the surrogate loop behind a per-iteration `except Exception`, so an
  intermittent failure produced a null assembled from two estimators with nothing logged.
  The device is resolved once; a failure discards partial work and recomputes the observed
  value and the whole null on CPU. The result reports `device_used`.
- **Surrogate count depended on input length (JNWB-005).** `n_surr` dropped from 50 to 10
  above 50,000 samples, making the smallest attainable p-value 1/11 = 0.0909 rather than
  1/51 = 0.0196. At 1 kHz that is 50 s of data, so a caller testing at alpha = 0.05 could
  not reject on a long recording and the return value said nothing. Adds `n_surrogates`
  and returns `n_surrogates_used` and `p_value_floor`.
- **Docstring named the wrong surrogate (JNWB-006).** A circular shift was described as
  phase randomization. Those are different null hypotheses.
- **`jnwb.paths.get_path()` was documented but never existed.** The example now calls
  `nwb_dir()`.

### Added

- **`n_jobs` on `cluster_permutation_test` and `cross_area_coherence`.** Results are
  identical for any `n_jobs`: each iteration is seeded from the caller's generator before
  the loop starts, so worker count cannot change a number. Default is 1 everywhere except
  `jrsa`, which keeps `-1`. Work is dispatched in chunks -- one task per iteration measured
  0.03x, i.e. slower than serial, because process startup dwarfed a 1 ms permutation.
  Chunked: 4.51x on 2000 permutations, 3.08x on 1000 surrogates.
- **Import-shadowing gate.** The editable install writes a `.pth` holding the repository
  root, so any top-level package beside `jnwb/` is importable ahead of a consumer's own
  package of that name, from any working directory (JNWB-002: 88 of 190 importing files in
  one project loaded the wrong copy, disagreeing on an anatomical label, with no error).
  A gate now rejects unowned root packages, and `docs/install.md` documents the hazard and
  the `editable_mode=strict` install.
- **Harness tool definitions are tracked** under `artifacts/agents/`. They were in a
  gitignored `.claude/agents/`, so a fresh clone got none of them. A root `.claude/` now
  fails the gate.
- **New logo** in the README, docs site, and favicon.

### Changed

- **Gate numbering is canonical.** "Gate 9" named two different gates, and "Gate 2",
  "Gate 3" and "Gate 6" were each used twice, so a gate report citing a number was
  ambiguous. Numbers are now the position in `run_full_preflight()`, checked by a test.
- **`check_python_target_consistency` is now `check_python_floor_consistency`.** The old
  gate asserted "3.12 is the sole targeted version" -- the policy that produced JNWB-001 --
  and accepted the upper pin that broke the release. It now asserts that declared support,
  classifiers and CI agree, and rejects any upper bound.
- **One GPU probe.** Fifteen call sites across seven modules each carried their own, some
  treating a bare `import cupy` as proof of a device. CuPy imports fine with no driver, so
  those sites disagreed about the same machine. `jnwb/_backend.py` decides once, and warns
  whenever a requested accelerator cannot be delivered.
- **Sphinx removed.** It built the same markdown a second way and was never published;
  Read the Docs builds mkdocs. `mkdocs build --strict` remains the gate. Removes
  `docs/conf.py`, `docs/_static/`, and three documentation dependencies.
- **One `AGENTS.md`.** The root file and `artifacts/AGENTS.md` were near-duplicates that
  had drifted apart. The root file is jnwb-scoped and carries a tool inventory.
- **Skill counts removed.** `skills/jnwb/SKILL.md` claimed 101 exports against a live 111
  and 446+ tests against 527, and advertised `n_jobs` on functions that lacked it. Counts
  are replaced by the commands that check them, enforced by a test.
- **Thinner repository root.** The root allowlist is split into tracked-source and
  ephemeral directories, and no longer permits `omission` -- the one entry that
  contradicted the import-shadowing gate.

## [0.1.1] - 2026-09-07

### Added
- **Power & Logarithmic Decibel Aggregation**:
  - `aggregate_to_db`: Core statistical primitive to compute arithmetic mean raw power across trials/channels before logarithmic transformation ($10 \log_{10} \mathbb{E}[P]$), guarding against Jensen's inequality bias. Callers must name the estimand (`how="mean_of_ratios"` or `"ratio_of_means"`); geometric-mean aggregation is rejected because it is mean-of-decibels.
- **Landmark electrophysiology primitives**:
  - `compute_multitaper_psd`: DPSS multitaper PSD (Thomson 1982) with one-sided scaling that preserves Parseval variance.
  - `pairwise_phase_consistency`: Vinck et al. (2010) unbiased phase-synchronization estimator, independent of spike count.
  - `gaussian_smooth_rate`: Acausal Gaussian PSTH smoothing, distinct from causal exponential smoothing.
  - `voltage_curvature_1d` / `current_source_density_1d`: Discrete second spatial derivative in V/m², and physical 1D CSD in A/m³ with required conductivity (S/m).
  - `cluster_permutation_test`: Maris & Oostenveld (2007) cluster FWER control with paired sign-flip, independent label shuffle, and within-group exchangeability.
  - SOS Butterworth `bandpass_filter` and IIR `notch_filter` with explicit zero-phase vs causal modes.
- **Documentation & Figures**:
  - 10 deterministic executable scientific figures (`docs/assets/figures/`) generated directly by `docs/generate_figures.py` using public jnwb APIs.
  - `docs/common_mistakes.md`: Guide to common electrophysiology pitfalls (Jensen's inequality, right-open bins, exchangeability, CV leakage, channel ID vs. index, causality vs. predictability, PSI bandwidth, causal filter delay).

### Changed
- **Boundary Semantics**:
  - `fires_in_window` and `rate_in_window` in `jnwb/statistics.py`: Enforced strict right-open intervals $[t_0, t_1)$ using left-side binary searches at both boundaries, preventing double-counting across contiguous time bins.
  - `compute_response_metrics` in `jnwb/spiking.py`: Enforced strict right-open intervals $[t_0, t_1)$ for baseline and response windows.
  - `bin_spikes` in `jnwb/connectivity.py`: Explicit right-open binning semantics $B_k = [t_0 + k\Delta, t_0 + (k+1)\Delta)$ with exact centers $c_k = t_0 + (k + 1/2)\Delta$.
- **Path Resolution & Packaging**:
  - `jnwb/paths.py`: Repaired `outputs_dir()` to avoid resolving into `site-packages` when installed, prioritizing explicit overrides and `JNWB_OUTPUTS_DIR` environment variable with clean local fallback.
  - `pyproject.toml`: Conformed license metadata to PEP 621 table specification (`license = { text = "MIT" }`).
- **Public return keys**:
  - `paired_fire_prob_test` reports the paired control rate as `p_fire_baseline` (replacing the dataset-specific `p_fire_pre_omission_baseline`).

### Fixed
- **Addressing & Indexing**:
  - `jnwb/addressing.py`: Repaired channel ID vs. DataFrame integer row index conflation in `_resolve_electrode_row` and multi-area probe partitioning.
- **Numerical Safety**:
  - `jnwb/spectral.py`: Repaired `spectral_tilt` numerical stability, guarding against flat/zero PSDs and non-positive powers.
- **Cluster permutation**:
  - `cluster_permutation_test` reported each observed cluster twice (copy-paste duplicate append). Tests now assert unique cluster masks.
- **Release verification**:
  - CI no longer hardcodes a stale public-export count (was 101; live surface is 111).
  - Local `scripts/release_gate.py` now uses a venv without `--system-site-packages` and installs the wheel with declared dependencies.
  - `scripts/harness_gate.py` puts the repository root on `sys.path` before importing `jnwb`, so documentation completeness is checked against the candidate rather than a leftover site-packages install.

## [0.1.0] - 2026-09-01

### Added
- **Core Signal & Spectral Primitives**:
  - `complex_tfr`: Complex Morlet wavelet transform with discrete $L_1$ amplitude normalization and Cone of Influence (COI) boundary validity masking.
  - `ComplexTFR`: Dataclass container providing `z`, `power`, `phase`, `amplitude`, `freqs`, `times`, and `coi_mask`.
  - `compute_psd`, `band_power`, `spectral_tilt`, `cross_area_coherence`, `imaginary_coherency`.
  - `phase_locking_value`, `bipolar_reference`, `laplacian_reference`.
- **Streaming & Accumulation**:
  - `TFRAccumulator`: Welford running variance, mean power, Inter-Trial Coherence (ITC), evoked power, and induced power.
  - `assert_mergeable`: Schema verification for merging streaming TFR datasets.
- **Spiking & Onset Dynamics**:
  - `raster_psth`, `compute_response_metrics`, `phase_locking_index`, `cross_correlation`.
  - `causal_exp_smooth`: Causal single-pole exponential filter with tau compensation.
  - `fit_exponential_onset`: Single-unit onset latency estimator with `bound_status` censoring detection.
- **Resampling Statistics & Hypothesis Testing**:
  - `StatisticalAnalysis`: `bootstrap_ci`, `paired_fire_prob_test`, `confirmatory_compare`.
  - `exploratory_compare`: Clean dual reporting of parametric and nonparametric metrics.
  - `permute_labels`: Label permutation with `'global'` and `'within_group'` support.
  - `fdr_correct`, `bonferroni_correct`.
- **Directed Connectivity & Information Theory**:
  - `granger`: Time-domain bivariate Granger causality with permutation surrogates.
  - `phase_slope_index`: Phase Slope Index with analytical standard error.
  - `transfer_entropy`: Bivariate Transfer Entropy with lag embedding.
- **Decoding & Population Dynamics**:
  - `nested_cv_linear_svm`: Nested cross-validated linear SVM classifier.
  - `compute_population_trajectory`, `time_resolved_trajectory`.
- **Artifact Detection & Repair**:
  - `channel_correlation_matrix`, `detect_flat_or_noisy_channels`, `detect_extreme_events`.
  - `repair_lfp_trials`: Outlier thresholding and cross-channel linear interpolation repair.
- **Anatomical Addressing & Ontology**:
  - `map_peak_channel_to_area`, `classify_layer_from_depth`, `enrich_units_dataframe`.
- **Publication Graphics**:
  - `setup_vector_graphics`, `apply_tight_auto_axis`, `save_figure_suite`.
- **Packaging & CI**:
  - PEP 621 `pyproject.toml` with SPDX MIT license.
  - ReadTheDocs configuration (`.readthedocs.yaml`, `docs/conf.py`).
  - GitHub Actions CI workflow supporting Python 3.10 through 3.14.
  - Deterministic release gate (`scripts/release_gate.py`).

## [0.1.8] - 2026-09-11

### Added

- Synthetic structurally representative NWB test fixtures (`jnwb.testing.nwb_fixtures`):
  Deterministic multi-channel ecephys generators supporting co-resident task and mapping
  interval tables, non-code interval columns, custom electrode locations, and processing-module
  packaging styles (`processing_lfp_options()`, `task_only_options()`, `dual_probe_options()`).
- `jnwb.inspect`: Non-destructive inspection of acquisitions, electrodes, units, interval tables,
  and processing-module continuous series with column sample inspection, without guessing default
  event tables.
- Canonical events and onsets workflow: `jnwb.events` and `jnwb.event_onsets` providing explicit
  table selection, non-code interval table extraction, code-based filtering, and seconds/samples conversion.
- Processing-module continuous series discovery: Automatic resolution of LFP series located in
  processing modules (e.g. `processing/ecephys/LFP`) across `inspect`, `resolve_acquisition`, and
  `acquisition_channel`.
- `epoch_continuous`: Generic continuous event epoching primitive with explicit time-to-sample mapping
  via IEEE 754 round-half-to-even (banker's rounding), window bounds (`win_s`), onset units (`"seconds"` or `"samples"`),
  boundary policies (`"nan"`, `"error"`, `"drop"`), and optional event-identity preservation via `return_indices`.
- `ChannelIndexError`: Specific exception raised on continuous channel indexing bounds violations.
- Executable tutorial series: Four tested notebooks and documentation tutorials covering NWB discovery,
  event alignment and PSTH calculation, continuous LFP spectral power with decibel aggregation, and
  Granger directionality.
- Onboarding and harness alignment: Gate 13 pre-flight verification ensuring NWB onboarding terminology,
  workflows, and APIs remain synchronized across README, MkDocs, and task skills.

### Fixed

- Calibrated continuous-channel access: `acquisition_channel` applies physical scaling
  ($x_{\mathrm{physical}} = \mathrm{conversion} \cdot x_{\mathrm{stored}} + \mathrm{offset}$) exactly once,
  preserving physical units inherited from `series.unit` (e.g. Volts).
- 1D continuous array support: `acquisition_channel` gracefully accesses 1D series `(n_samples,)`
  at `channel=0`, raising `ChannelIndexError` for non-zero channel indices.
- Code-agnostic event extraction: `events` and `event_onsets` extract all intervals when `codes=None`
  without requiring a default `"codes"` column.

