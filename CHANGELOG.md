# Changelog

All notable changes to `jnwb` will be documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Releases 0.2.13, 0.2.12, 0.2.11, 0.2.10, 0.2.9, 0.2.8, 0.2.7, 0.2.6.1, 0.2.6, 0.2.5, 0.2.4, 0.1.8 and 0.1.7 to 0.1.0 are archived, verbatim, in [artifacts/archive/changelog_archive.md](artifacts/archive/changelog_archive.md).

## [Unreleased]

## [0.2.21] - 2026-12-10

### Changed

- [results change: deterministic] `repair_lfp_trials` per-channel MAD & checks (`tests/test_artifact_repair.py`).
- [results change: deterministic] `SpikeTrainsCSR` refuses non-finite/corrupt inputs (`tests/test_connectivity.py`).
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

- `jnwb/addressing.py`: a location with one area field (`', V1'`) maps to that area, and one with none to None.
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
