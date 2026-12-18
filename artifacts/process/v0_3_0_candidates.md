# JNWB `0.4.0` Public API & Deprecation Removal Ledger (formerly `0.3.0` candidates)

> **Status:** Originally inventoried at `0.2.21` (**249** exports) and deferred past `0.3.0` to `0.4.0` (`30-01` in `artifacts/process/release_plan.json` / `artifacts/roadmap.md`). Updated with rows `250..260` for the 11 exports added in `0.3.0` and rows `261..279` for the 19 exports added in `0.3.1`–`0.3.3` (**279** total in `jnwb.__all__`).

Mechanical inventory of all **249** `0.2.21` public exports (plus **11** `0.3.0` and **19** `0.3.1`–`0.3.3` additions below = **279** total in `jnwb.__all__`), active `DeprecationWarning`/`FutureWarning` parameters, and legacy aliases slated for `0.4.0` cleanup.

## Summary Counts

- Total `jnwb.__all__` exports: **279** (100% classified below: 249 from `0.2.21` + 11 added in `0.3.0` + 12 added in `0.3.1` + 7 added in `0.3.3`)
- `canonical-keep`: **221**
- `has-param-deprecation` (keep symbol, remove deprecated parameters/warnings in `0.4.0`): **43**
- `submodule-keep`: **10**
- `optional-submodule`: **2**
- `analyzer-wrapper-review`: **3**

## Deprecated Parameters, Attributes & Metric Aliases (Remove in `0.4.0`)

| Surface | Deprecated Form | Canonical Replacement | Warning Type |
|---|---|---|---|
| `resolve_unit_alias` (spectral/TFR/filtering/laminar/spiking/onset) | `freqs`, `freq_range`, `bands`, `freq_bands`, `low_cut`, `high_cut`, `freq`, `contact_spacing`, `band_low`, `band_high`, `bin_size_ms`, `time_window`, `window`, `t0_bounds`, `tau_bounds`, `baseline_window`, `t0_grid_step`, `sampling_rate` | `freqs_hz`, `freq_range_hz`, `bands_hz`, `freq_bands_hz`, `low_cut_hz`, `high_cut_hz`, `freq_hz`, `contact_spacing_um`, `band_low_hz`, `band_high_hz`, `bin_ms`, `time_window_s`, `rows`, `t0_bounds_ms`, `tau_bounds_ms`, `baseline_window_ms`, `t0_grid_step_ms`, `fs` | `DeprecationWarning` |
| `resolve_seed_alias` (connectivity/permutation/zflip/jrsa) | `seed=`, `random_state=` | `rng=` | `DeprecationWarning` |
| Connectivity & coupling (`granger`, `granger_spectral`, `granger_nonparametric`, `granger_time_reversed`, `directed_network`, `phase_slope_index`, `transfer_entropy`, `imaginary_coherency`) | Omitted `signal_class=` | Explicit `signal_class='lfp'` or `'spikes'` | `FutureWarning` |
| Spiking window (`fano_factor`, etc.) | Positional `window_s` | Keyword `window_s=` | `FutureWarning` |
| `TFRAnalyzer.BANDS` (`jnwb/analyzers.py:42`) | `TFRAnalyzer.BANDS` | `jnwb.CANONICAL_BANDS` | `DeprecationWarning` |
| `jnwb.artifact_repair.DEFAULT_BANDS` (`jnwb/artifact_repair.py:401`) | `DEFAULT_BANDS` | `repair_band_artifacts(band_ranges_hz=None)` | `DeprecationWarning` |
| `jnwb.jrsa` (`jnwb/jrsa/__init__.py:451,690`) | `metric='transfer_entropy'` | `metric='transfer_entropy_histogram_nats'` | `DeprecationWarning` |
| `jnwb.compression.recompress_nwb` (`jnwb/compression.py:648,1061`) | Legacy `nwb_path`/output positional path modes | `paths=` in-place or `src=`/`dst=` | `DeprecationWarning` |
| `jnwb.spectral.compute_psd` (`jnwb/spectral/_common.py:97`) | Legacy frequency-axis kwargs | Canonical `fs=` / `freq_range_hz=` | `DeprecationWarning` |

## Complete `jnwb.__all__` Export Classification (279 / 279)

| # | Symbol | Module | Classification | `0.3.0` Disposition |
|---|---|---|---|---|
| 1 | `jrsa` | `jrsa` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 2 | `JRSAResult` | `jrsa` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 3 | `rdm` | `rsa` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 4 | `rdm_similarity` | `rsa` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 5 | `Query` | `ontology` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 6 | `Dataset` | `ontology` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 7 | `AlignedDataset` | `ontology` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 8 | `Alignment` | `ontology` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 9 | `EpochCollection` | `ontology` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 10 | `Question` | `ontology` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 11 | `Preflight` | `ontology` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 12 | `preflight` | `ontology` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 13 | `Result` | `ontology` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 14 | `Interpretation` | `ontology` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 15 | `Figure` | `ontology` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 16 | `Provenance` | `ontology` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 17 | `Lineage` | `ontology` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 18 | `paths` | `jnwb.paths` | `submodule-keep` | Keep submodule namespace |
| 19 | `nwb_fingerprint` | `paths` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 20 | `io` | `jnwb.io` | `submodule-keep` | Keep submodule namespace |
| 21 | `stream_npz_array` | `io` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 22 | `TFRAccumulator` | `tfr_accumulator` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 23 | `assert_mergeable` | `tfr_accumulator` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 24 | `compress_fp32` | `compression` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 25 | `devour` | `jnwb.devour` | `submodule-keep` | Keep submodule namespace |
| 26 | `jaxfne` | `jnwb.jaxfne` | `submodule-keep` | Keep submodule namespace |
| 27 | `inspect` | `nwb_inspect` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 28 | `unit_spike_times` | `nwb_inspect` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 29 | `acquisition_channel` | `nwb_inspect` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 30 | `resolve_acquisition` | `nwb_inspect` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 31 | `NWBInspectError` | `nwb_inspect` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 32 | `AmbiguousAcquisitionError` | `nwb_inspect` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 33 | `AmbiguousLayoutError` | `nwb_inspect` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 34 | `AcquisitionNotFoundError` | `nwb_inspect` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 35 | `ChannelIndexError` | `nwb_inspect` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 36 | `UnitNotFoundError` | `nwb_inspect` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 37 | `MissingRequiredNWBFieldError` | `nwb_io` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 38 | `read_nwb` | `nwb_io` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 39 | `nwb_read_io` | `nwb_io` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 40 | `SqueezedAttributeWarning` | `nwb_io` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 41 | `ContainerTypeContradictionWarning` | `nwb_io` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 42 | `events` | `nwb_events` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 43 | `event_onsets` | `nwb_events` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 44 | `edges_near_events` | `nwb_events` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 45 | `EventTable` | `nwb_events` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 46 | `resolve_interval_table` | `nwb_events` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 47 | `NWBEventError` | `nwb_events` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 48 | `AmbiguousIntervalTableError` | `nwb_events` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 49 | `IntervalTableNotFoundError` | `nwb_events` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 50 | `ColumnNotFoundError` | `nwb_events` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 51 | `InvalidOnsetValueError` | `nwb_events` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 52 | `check_ragged_indices` | `nwb_integrity` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 53 | `check_waveform_blocks` | `nwb_integrity` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 54 | `unit_waveforms` | `nwb_integrity` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 55 | `repair_ragged_index` | `nwb_integrity` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 56 | `RaggedIndexReport` | `nwb_integrity` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 57 | `RaggedIndexRepair` | `nwb_integrity` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 58 | `RaggedIndexRepairRefused` | `nwb_integrity` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 59 | `TableNotFoundError` | `nwb_integrity` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 60 | `WaveformBlockReport` | `nwb_integrity` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 61 | `validate_nwb` | `nwb_validate` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 62 | `NWBValidationReport` | `nwb_validate` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 63 | `LAYERS` | `nwb_validate` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 64 | `ValidationLayer` | `nwb_validate` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 65 | `verify_nwb` | `nwb_write` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 66 | `write_nwb` | `nwb_write` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 67 | `transform_nwb` | `nwb_write` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 68 | `repair_nwb` | `nwb_write` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 69 | `normalize_series_unit` | `nwb_write` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 70 | `NWBMutationError` | `nwb_write` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 71 | `NWBVerificationError` | `nwb_write` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 72 | `AmbiguousMappingError` | `nwb_write` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 73 | `UnidentifiableRepairError` | `nwb_write` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 74 | `UndeclaredUnitError` | `nwb_write` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 75 | `epoch_continuous` | `continuous` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 76 | `TickClock` | `continuous` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 77 | `derive_tick_clock` | `continuous` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 78 | `EffectiveRate` | `continuous` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 79 | `effective_rate` | `continuous` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 80 | `gaze_departure_onsets` | `continuous` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 81 | `map_peak_channel_to_area` | `addressing` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 82 | `classify_layer_from_depth` | `addressing` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 83 | `enrich_units_dataframe` | `addressing` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 84 | `probe_geometry` | `addressing` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 85 | `ProbeGeometry` | `addressing` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 86 | `vflip` | `laminar` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 87 | `vflip_from_lfp` | `laminar` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 88 | `label_layers` | `laminar` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 89 | `VFlipResult` | `laminar` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 90 | `vflip2` | `laminar` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 91 | `vflip2_from_lfp` | `laminar` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 92 | `VFlip2Result` | `laminar` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 93 | `pooled_laminar_contrast` | `laminar` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 94 | `PooledLaminarContrastResult` | `laminar` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 95 | `resample_to_crossover_grid` | `laminar` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 96 | `xflip` | `laminar` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 97 | `XFlipResult` | `laminar` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 98 | `zflip` | `laminar` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 99 | `ZFlipResult` | `laminar` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 100 | `curate_and_label` | `laminar_curation` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 101 | `detect_bad_channels` | `laminar_curation` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 102 | `evoked_csd_sink` | `laminar_curation` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 103 | `fuse_laminar_anchors` | `laminar_curation` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 104 | `interpolate_channel_runs` | `laminar_curation` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 105 | `LaminarCurationResult` | `laminar_curation` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 106 | `map_peak_channel_to_layer` | `laminar_curation` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 107 | `TFRAnalyzer` | `analyzers` | `analyzer-wrapper-review` | Review analyzer wrapper vs functional API in 0.3.0 (TFRAnalyzer.BANDS deprecated -> remove in 0.3.0) |
| 108 | `UnitAnalyzer` | `analyzers` | `analyzer-wrapper-review` | Review analyzer wrapper vs functional API in 0.3.0 (TFRAnalyzer.BANDS deprecated -> remove in 0.3.0) |
| 109 | `PopulationAnalyzer` | `analyzers` | `analyzer-wrapper-review` | Review analyzer wrapper vs functional API in 0.3.0 (TFRAnalyzer.BANDS deprecated -> remove in 0.3.0) |
| 110 | `StatisticalAnalysis` | `statistics` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 111 | `clopper_pearson` | `statistics` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 112 | `exact_sign_flip` | `statistics` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 113 | `mann_whitney_p_floor` | `statistics` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 114 | `fdr_correct` | `statistics` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 115 | `fires_in_window` | `statistics` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 116 | `fire_indicator` | `statistics` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 117 | `paired_fire_prob_test` | `statistics` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 118 | `rate_in_window` | `statistics` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 119 | `shuffle_pvalue_paired` | `statistics` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 120 | `shuffle_pvalue_unpaired` | `statistics` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 121 | `cluster_permutation_test` | `statistics` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 122 | `detect_trial_cycles` | `statistics` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 123 | `assign_subblock_quartiles` | `statistics` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 124 | `shuffle_r2_ci` | `statistics` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 125 | `cross_modal_comparison` | `statistics` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 126 | `effective_sample_size` | `statistics` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 127 | `visual_qc` | `jnwb.visual_qc` | `submodule-keep` | Keep submodule namespace |
| 128 | `build_time_resolved_matrix` | `trajectory` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 129 | `compute_population_trajectory` | `trajectory` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 130 | `permute_labels` | `permutation` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 131 | `build_permutation_plan` | `permutation` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 132 | `circular_shift_trials` | `permutation` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 133 | `trial_block_permutation` | `permutation` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 134 | `matched_empty_time_null` | `permutation` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 135 | `repair_lfp_trials` | `artifact_repair` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 136 | `repair_band_artifacts` | `artifact_repair` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 137 | `detect_band_outliers` | `artifact_repair` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 138 | `DETECTION_TAILS` | `artifact_repair` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 139 | `channel_correlation_matrix` | `artifact_detection` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 140 | `bad_channels_from_correlation` | `artifact_detection` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 141 | `trial_correlation_matrix` | `artifact_detection` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 142 | `bad_trials_single_channel` | `artifact_detection` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 143 | `consensus_bad_trials` | `artifact_detection` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 144 | `causal_exp_smooth` | `onset_fitting` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 145 | `causal_gaussian_smooth` | `onset_fitting` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 146 | `fit_exponential_onset` | `onset_fitting` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 147 | `onset_model` | `onset_fitting` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 148 | `get_all_units_metadata` | `metadata` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 149 | `classify_unit_quality` | `metadata` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 150 | `unit_census_report` | `metadata` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 151 | `get_snr_analysis` | `metadata` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 152 | `electrode_inventory` | `metadata` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 153 | `filter_by_criteria` | `metadata` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 154 | `audit_units` | `metadata` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 155 | `audit_electrodes` | `metadata` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 156 | `assign_quality_tier` | `metadata` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 157 | `units_table` | `metadata` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 158 | `waveform_features` | `unit_quality` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 159 | `waveform_halfwidth` | `unit_quality` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 160 | `repolarization_slope` | `unit_quality` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 161 | `waveform_spread` | `unit_quality` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 162 | `amplitude_cutoff` | `unit_quality` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 163 | `waveform_snr` | `unit_quality` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 164 | `waveform_flatness` | `unit_quality` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 165 | `spatial_derivative_sharpness` | `unit_quality` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 166 | `presence_ratio` | `unit_quality` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 167 | `isi_cv` | `unit_quality` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 168 | `refractory_contamination` | `unit_quality` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 169 | `screen_units_against_labels` | `unit_quality` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 170 | `WaveMAPResult` | `wavemap` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 171 | `align_waveforms` | `wavemap` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 172 | `normalize_waveforms` | `wavemap` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 173 | `wavemap` | `wavemap` | `submodule-keep` | Keep submodule namespace |
| 174 | `wavemap_resolution_sweep` | `wavemap` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 175 | `bandpass_filter` | `filtering` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 176 | `causal_band_envelope` | `filtering` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 177 | `notch_filter` | `filtering` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 178 | `to_db` | `spectral` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 179 | `aggregate_to_db` | `spectral` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 180 | `DB_AGGREGATIONS` | `spectral` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 181 | `harmonic_analysis` | `spectral` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 182 | `cross_area_coherence` | `spectral` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 183 | `partial_coherence` | `spectral` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 184 | `coherence_bias_floor` | `spectral` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 185 | `spectral_tilt` | `spectral` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 186 | `AperiodicFitResult` | `spectral` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 187 | `aperiodic_fit` | `spectral` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 188 | `band_power` | `spectral` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 189 | `relative_power` | `spectral` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 190 | `RELATIVE_POWER_MODELS` | `spectral` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 191 | `imaginary_coherency` | `spectral` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 192 | `wpli` | `spectral` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 193 | `bipolar_reference` | `spectral` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 194 | `laplacian_reference` | `spectral` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 195 | `CANONICAL_BANDS` | `spectral` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 196 | `compute_psd` | `spectral` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 197 | `compute_multitaper_psd` | `spectral` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 198 | `voltage_curvature_1d` | `spectral` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 199 | `current_source_density_1d` | `spectral` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 200 | `complex_tfr` | `tfr` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 201 | `morlet_wavelet` | `tfr` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 202 | `ComplexTFR` | `tfr` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 203 | `spike_mutual_information` | `connectivity` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 204 | `network_topology` | `connectivity` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 205 | `DirectedResult` | `connectivity` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 206 | `as_trials` | `connectivity` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 207 | `bin_spikes` | `connectivity` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 208 | `SpikeTrainsCSR` | `spiking` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 209 | `granger` | `connectivity` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 210 | `granger_spectral` | `connectivity` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 211 | `granger_nonparametric` | `connectivity` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 212 | `granger_time_reversed` | `connectivity` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 213 | `phase_slope_index` | `connectivity` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 214 | `transfer_entropy` | `connectivity` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 215 | `directed_connectivity` | `connectivity` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 216 | `directed_network` | `connectivity` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 217 | `majority_baseline` | `decoding` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 218 | `fold_majority_baseline` | `decoding` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 219 | `nested_cv_linear_svm` | `decoding` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 220 | `assign_outer_folds` | `decoding` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 221 | `build_inner_validation_partitions` | `decoding` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 222 | `build_representation_ladder` | `decoding` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 223 | `open_hdf5_array` | `nwb_io` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 224 | `compute_response_metrics` | `spiking` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 225 | `classify_response_significance` | `spiking` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 226 | `phase_locking_index` | `spiking` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 227 | `pairwise_phase_consistency` | `spiking` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 228 | `gaussian_smooth_rate` | `spiking` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 229 | `fleiss_kappa` | `spiking` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 230 | `spike_count_correlation` | `spiking` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 231 | `noise_correlation` | `spiking` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 232 | `fano_factor` | `spiking` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 233 | `network_burst_index` | `spiking` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 234 | `ExecutionRecord` | `execution` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 235 | `cache_key` | `execution` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 236 | `cache_store` | `execution` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 237 | `cache_load` | `execution` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 238 | `cache_clear` | `execution` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 239 | `setup_vector_graphics` | `viz` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 240 | `apply_tight_auto_axis` | `viz` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 241 | `save_figure_suite` | `viz` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 242 | `resample_onsets` | `viz` | `has-param-deprecation` | Keep symbol; remove deprecated kwargs (`seed`, unitless window/freq aliases, omitted `signal_class`, positional `window_s`) in 0.3.0 |
| 243 | `raster_psth` | `viz` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 244 | `vis` | `jnwb.vis` | `optional-submodule` | Keep optional (`pip install jnwb[vis]`); no warning when unimported |
| 245 | `mne` | `jnwb.mne` | `optional-submodule` | Keep optional (`pip install jnwb[mne]`); no warning when unimported |
| 246 | `nwb` | `jnwb.nwb` | `submodule-keep` | Keep submodule namespace |
| 247 | `signal` | `jnwb.signal` | `submodule-keep` | Keep submodule namespace |
| 248 | `spikes` | `jnwb.spikes` | `submodule-keep` | Keep submodule namespace |
| 249 | `SKILLS_URL` | `jnwb` | `canonical-keep` | Keep canonical export in 0.3.0 |
| 250 | `RFMapResult` | `rf` | `canonical-keep` | Added in 0.3.0; keep canonical export |
| 251 | `VFlipGIResult` | `laminar` | `canonical-keep` | Added in 0.3.0; keep canonical export |
| 252 | `fit_rf_gaussian_2d` | `rf` | `canonical-keep` | Added in 0.3.0; keep canonical export |
| 253 | `gain_invariant_psd` | `laminar` | `canonical-keep` | Added in 0.3.0; keep canonical export |
| 254 | `map_rf_continuous` | `rf` | `canonical-keep` | Added in 0.3.0; keep canonical export |
| 255 | `map_rf_grid` | `rf` | `canonical-keep` | Added in 0.3.0; keep canonical export |
| 256 | `map_rf_spikes` | `rf` | `canonical-keep` | Added in 0.3.0; keep canonical export |
| 257 | `rf` | `jnwb.rf` | `submodule-keep` | Added in 0.3.0; keep submodule namespace |
| 258 | `rf_overlap` | `rf` | `canonical-keep` | Added in 0.3.0; keep canonical export |
| 259 | `vflip_gi` | `laminar` | `canonical-keep` | Added in 0.3.0; keep canonical export |
| 260 | `vflip_gi_from_lfp` | `laminar` | `canonical-keep` | Added in 0.3.0; keep canonical export |
| 261 | `ChannelQualityReport` | `channel_qc` | `canonical-keep` | Added in 0.3.1; keep canonical export |
| 262 | `VFlipAperiodicResult` | `laminar` | `canonical-keep` | Added in 0.3.1; keep canonical export |
| 263 | `VFlipGIDiagnosis` | `laminar` | `canonical-keep` | Added in 0.3.1; keep canonical export |
| 264 | `aperiodic_excess_psd` | `laminar` | `canonical-keep` | Added in 0.3.1; keep canonical export |
| 265 | `assess_channel_quality` | `channel_qc` | `canonical-keep` | Added in 0.3.1; keep canonical export |
| 266 | `common_average_reference` | `spectral` | `canonical-keep` | Added in 0.3.1; keep canonical export |
| 267 | `common_median_reference` | `spectral` | `canonical-keep` | Added in 0.3.1; keep canonical export |
| 268 | `detect_continuous_artifacts` | `artifact_detection` | `canonical-keep` | Added in 0.3.1; keep canonical export |
| 269 | `diagnose_vflip_gi` | `laminar` | `canonical-keep` | Added in 0.3.1; keep canonical export |
| 270 | `notch_harmonics` | `filtering` | `canonical-keep` | Added in 0.3.1; keep canonical export |
| 271 | `vflip_aperiodic_gi` | `laminar` | `canonical-keep` | Added in 0.3.1; keep canonical export |
| 272 | `vflip_aperiodic_gi_from_lfp` | `laminar` | `canonical-keep` | Added in 0.3.1; keep canonical export |
| 273 | `PACResult` | `spectral` | `canonical-keep` | Added in 0.3.3; keep canonical export |
| 274 | `comodulogram` | `spectral` | `canonical-keep` | Added in 0.3.3; keep canonical export |
| 275 | `match_trials_by_covariates` | `spectral` | `canonical-keep` | Added in 0.3.3; keep canonical export |
| 276 | `mean_vector_length` | `spectral` | `canonical-keep` | Added in 0.3.3; keep canonical export |
| 277 | `modulation_index` | `spectral` | `canonical-keep` | Added in 0.3.3; keep canonical export |
| 278 | `phase_amplitude_coupling` | `spectral` | `canonical-keep` | Added in 0.3.3; keep canonical export |
| 279 | `stratify_trials_by_power` | `spectral` | `canonical-keep` | Added in 0.3.3; keep canonical export |
