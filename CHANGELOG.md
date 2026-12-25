# Changelog

All notable changes to `jnwb` will be documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Releases 0.3.1, 0.3.0, 0.2.21, 0.2.20, 0.2.19, 0.2.18, 0.2.17, 0.2.16, 0.2.15, 0.2.14, 0.2.13, 0.2.12, 0.2.11, 0.2.10, 0.2.9, 0.2.8, 0.2.7, 0.2.6.1, 0.2.6, 0.2.5, 0.2.4, 0.1.8 and 0.1.7 to 0.1.0 are archived, verbatim, in [artifacts/archive/changelog_archive.md](artifacts/archive/changelog_archive.md).

## [Unreleased]

### Added

- Add PhysMAP: `physmap`, `modality_weights`, `prepare_modality`, `PhysMAPResult` (`jnwb/physmap.py`).

## [0.3.6] - 2026-12-24

### Added

- Added `jnwb.jaxfne` read-back, raster/LFP targets, and multi-alpha AGSDR fitting (`jnwb/_jaxfne_fit.py`).

### Changed

- Warn that `aggregate_to_db(how="mean_of_ratios")` reads high with noisy baselines (`jnwb/spectral/_decibels.py`).
- Accelerated `SpikeTrainsCSR.window_counts` and `bin_counts` with optional Numba CSR kernels (`jnwb/spiking.py`).
- Include `t0_s` and `n_steps` in simulation-view notes, changing auto `simview-` IDs (`jnwb/jaxfne.py`).

## [0.3.5] - 2026-12-21

### Added

- Accept NWB path or open `NWBFile` in `audit_electrodes` and guard empty `units_df` (`jnwb/metadata.py`).
- Add `include_state=False` polarity-ambiguity diagnostics to `edges_near_events` (`jnwb/nwb_events.py`).
- Add `max_plausible_volts` `ElectricalSeries` unit-scale check to `validate_nwb` (`jnwb/nwb_validate.py`).
- Add `block_sizes` & `verify_amplitudes_rtol` guarded repair to `repair_ragged_index` (`jnwb/nwb_integrity.py`).

## [0.3.4] - 2026-12-20

### Added

- Route all 279 exports in `skills/` with coverage test and add pipeline blueprint (`tests/test_skills_validation.py`).
- Add integrated tutorial `examples/tutorials/06_integrated_qc_pac_connectivity.py` and matching docs page.

### Changed

- [results change: deterministic] Auto-size `comodulogram` `amp_bw_hz=None` (clamps+warns; `jnwb/spectral/_pac.py`).
- Widen `SIGNAL_CLASSES` (2->7 since v0.3.3) and name both mixed classes (`jnwb/_units.py`).

### Fixed

- Reject bool/`np.bool_` in `require_positive_fs` and bool/float in `resolve_n_jobs` (`jnwb/_units.py`, `_parallel.py`).
- Export `jax_cuda_device` and `jax_cuda_available` in `jnwb/_backend.py`.
- Check `ch_names` order and identity in `jnwb.mne.stratify_trials_by_power` (`jnwb/mne/_analysis.py`).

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

