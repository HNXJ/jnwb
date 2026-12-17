# Changelog

All notable changes to `jnwb` will be documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Releases 0.2.18, 0.2.17, 0.2.16, 0.2.15, 0.2.14, 0.2.13, 0.2.12, 0.2.11, 0.2.10, 0.2.9, 0.2.8, 0.2.7, 0.2.6.1, 0.2.6, 0.2.5, 0.2.4, 0.1.8 and 0.1.7 to 0.1.0 are archived, verbatim, in [artifacts/archive/changelog_archive.md](artifacts/archive/changelog_archive.md).

## [Unreleased]

## [0.3.3] - 2026-12-17

### Added

- Added phase-amplitude coupling (modulation_index, mean_vector_length, comodulogram) in jnwb/spectral/_pac.py.
- [added] `match_trials_by_covariates` and `stratify_trials_by_power` in `jnwb/spectral/_stratify.py`

## [0.3.2] - 2026-12-16

### Changed

- Stream array digests in `cache_key` (`jnwb/execution.py`); existing array caches recompute.
- [results change: deterministic] Compute `mean_diff` in `float64` in `compare_conditions` (`jnwb/analyzers.py`).
- Vectorize lag sweep, Welch cross-spectra, and interp (`jnwb/statistics/_regression.py`).
- Reduce `TFRAccumulator` buffers and repair copies (`jnwb/tfr_accumulator.py`, `jnwb/artifact_repair.py`).
- Align docs, skills, and tutorials (`docs/laminar.md`, `skills/`, `examples/tutorials/`).

### Fixed

- Resolve `F821` names and `B904` chains (`jnwb/unit_quality.py`, `jnwb/wavemap.py`, `jnwb/_bins.py`).
- [results change: deterministic] Refuse bad `axis`/`q` and `<2` `bootstrap_ci` (`jnwb/filtering.py`).
- Clean temp files and bound reads (`jnwb/compression.py`, `jnwb/nwb_inspect.py`, `jnwb/nwb_io.py`).
- Validate `t0_s`/`dt_ms`, events, and conversions (`jnwb/jaxfne.py`, `jnwb/mcp_server/event_tools.py`).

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

