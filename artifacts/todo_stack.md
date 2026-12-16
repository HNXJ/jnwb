# 0.3.2

Items run in the order listed (`root -> leaves`, `backend -> midend -> frontend`). Items are deleted when done. `0.3.1` closed 2026-12-16 at `667b5d44` (`artifacts/evidence/0.3.1/release_receipt_0.3.1.md`); `G-3` (`30-06`, pinned to `jnwb==0.3.0`) remains active.

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Every code or contract fix writes a red-first test before implementation. Edits to `artifacts/process/frozen_validated.json` require non-writer verification and isolated-clone `scripts/mutation_harness.py` mutant-kill receipts.

Item fields: `Release`, `Role`, `AUTONOMY`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

### 32-01 Type-hint resolution and missing typing imports

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb. Blocked by: none.
Writes: `jnwb/_bins.py`, `jnwb/artifact_repair.py`, `jnwb/channel_qc.py`, `jnwb/jrsa/_metrics.py`, `jnwb/nwb_integrity.py`, `tests/test_type_hints.py`.
- 32-01: Missing `Any`/`Sequence`/`Tuple` imports (`F821`) and `TYPE_CHECKING`-only `NWBFile` at `nwb_integrity.py:865` raise `NameError` in `typing.get_type_hints()` (P-303, P-304). Check: `tests/test_type_hints.py` resolves `get_type_hints()` across `jnwb` and `ruff check --select F821 jnwb/` returns 0.

### 32-02 Axis validation, single-SOS notch fast path, and PSD copy guard

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb-lfp-spectral. Blocked by: none.
Writes: `jnwb/filtering.py`, `jnwb/spectral/_psd.py`, `artifacts/process/frozen_validated.json`, `tests/test_v032_axis_and_psd.py`.
- 32-02: `notch_harmonics(bad_channel_mask=None, axis=1.0)` raises `TypeError` and copies per harmonic; `compute_psd`/`compute_multitaper_psd` accept `bool`/`float` `axis` and `compute_psd` copies when no row is constant (P-301, P-302, P-326, P-329; frozen). Check: `tests/test_v032_axis_and_psd.py` + `mutation_harness.py` (`0` survived).

### 32-03 Compression memory bounds, temp-file cleanup, and return annotation

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb-nwb-io. Blocked by: none.
Writes: `jnwb/compression.py`, `tests/test_compression.py`.
- 32-03: `_collapse_regular_timestamps` loads full `timestamps` (`compression.py:749`), `_convert` leaks `*.bloated.tmp.nwb` on exception (`:800`), `_cast_selected_datasets` allocates 1M-row float64 diffs (`:692`), `_structural_copy` annotates `-> None` (`:578`) (P-305–P-308). Check: `pytest tests/test_compression.py -q` passes bounded-RAM & failure-cleanup tests.

### 32-04 Physical scaling finiteness and MNE channel_conversion validation

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb-mne. Blocked by: none.
Writes: `jnwb/_nwb_common.py`, `jnwb/nwb_inspect.py`, `jnwb/mne/_convert.py`, `tests/test_nwb_inspect.py`, `tests/test_mne_io.py`.
- 32-04: `_to_physical`, `_try_acquisition_channel_h5py`, and `mne.from_nwb` accept `±Inf` scaling/offset or mismatched `channel_conversion` sizes (`nwb_inspect.py:991,1210`, `mne/_convert.py:571`) (P-313, P-316). Check: `pytest tests/test_nwb_inspect.py tests/test_mne_io.py -q` passes `ValueError` tests.

### 32-05 Input boundary validation and NWB helper complexity reduction

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb-nwb-data. Blocked by: 32-04.
Writes: `jnwb/mcp_server/event_tools.py`, `jnwb/jaxfne.py`, `jnwb/nwb_io.py`, `jnwb/nwb_events.py`, `jnwb/nwb_inspect.py`, `tests/test_mcp_server.py`, `tests/test_jaxfne.py`.
- 32-05: `get_event_codes_and_timings` blocks `/processing/` tables and emits `NaN` JSON; `jaxfne` accepts non-finite `t0_s`/`None` `dt_ms`; `_with_nwb` raises `TypeError` on `NaN` path; `C901 > 20` in `nwb_events`/`nwb_inspect` (P-317, P-318, P-321, P-342). Check: `ruff C901 <= 20` + `pytest tests/test_mcp_server.py tests/test_jaxfne.py -q`.

### 32-06 NWB read/write memory bounds, handle reuse, and float64 waveform ptp

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb-nwb-io. Blocked by: 32-05.
Writes: `jnwb/nwb_events.py`, `jnwb/nwb_integrity.py`, `jnwb/nwb_write.py`, `tests/test_nwb_events.py`, `tests/test_nwb_integrity.py`, `tests/test_nwb_write.py`.
- 32-06: `_series_samples` ignores `t_bounds` when `rate is None`; `event_onsets` reads unused `stop_time`; `_unit_waveforms_h5` reads all `*_index`; `_check_unit_waveform_block` overflows `int16` `ptp`; `transform_nwb`/`normalize_series_unit` reopen `src_path` (P-312, P-314, P-315, P-319, P-320). Check: `pytest tests/test_nwb_events.py tests/test_nwb_integrity.py tests/test_nwb_write.py -q`.

### 32-07 Streaming execution cache key and parallel worker threadpoolctl lookup

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb. Blocked by: none.
Writes: `jnwb/execution.py`, `jnwb/_parallel.py`, `tests/test_execution.py`, `tests/test_execution_switch.py`.
- 32-07: `execution._canonical` serializes full arrays via `.tobytes().hex()` (>2x RAM); `parallel_map._run_chunk` calls `find_spec("threadpoolctl")` per chunk (P-309, P-310). Check: `pytest tests/test_execution.py tests/test_execution_switch.py -q` passes streaming-SHA memory test.

### 32-08 TFRAccumulator bounded-memory chunking and float32 range checks

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb-lfp-spectral. Blocked by: none.
Writes: `jnwb/tfr_accumulator.py`, `tests/test_tfr_accumulator.py`.
- 32-08: `_add_trial_chunked` allocates 4 full-tensor slice lists with `baseline` (~4x RAM); `write()` copies all positive `M2`/`_mean` entries and materializes `_n` unnecessarily (P-323, P-324). Check: `pytest tests/test_tfr_accumulator.py -q` and `python scripts/measure_peak_memory.py` PASS.

### 32-09 Artifact repair slicing, QC neighbor-corr subsetting, and vectorization

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb-qc. Blocked by: none.
Writes: `jnwb/artifact_repair.py`, `jnwb/channel_qc.py`, `jnwb/artifact_detection.py`, `artifacts/process/frozen_validated.json`, `tests/test_channel_qc.py`.
- 32-09: `repair_band_artifacts` (`C901=21`, frozen) copies `power[idx]` per `(band, block)`; `_compute_neighbor_corr` correlates bad/flat channels; `_detect_flatline_and_clipped`/`_offdiag_median_z` loop per row (P-325, P-327, P-328, P-342). Check: `ruff C901 <= 20`, `pytest tests/test_channel_qc.py tests/test_artifact_repair.py -q`, `mutation_harness.py` (`0` survived).

### 32-10 Spectral coupling stacking, helper delegation, and complexity reduction

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb-lfp-spectral. Blocked by: none.
Writes: `jnwb/spectral/_coupling.py`, `artifacts/process/frozen_validated.json`, `tests/test_coherence_pitfall_estimators.py`.
- 32-10: `partial_coherence` loops over `null_spectra` per band; `cross_area_coherence` (`C901=23`) and `coherence_bias_floor` inline-duplicate `_resolve_segment_params`/`_require_identifiable_segmentation` (P-330, P-331, P-342; frozen). Check: `ruff C901 <= 20`, `pytest tests/test_wave9_optimizations.py tests/test_coherence_pitfall_estimators.py -q`, `mutation_harness.py` (`0` survived).

### 32-11 Statistics edge guards, NaN safety, and sweep vectorization

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb-statistics. Blocked by: none.
Writes: `jnwb/statistics/_analysis.py`, `jnwb/statistics/_regression.py`, `jnwb/analyzers.py`, `artifacts/process/frozen_validated.json`, `tests/test_statistics.py`.
- 32-11: `bootstrap_ci` crashes on empty/`n<2` input (must raise explicit `ValueError`); `cross_modal_comparison` (`C901=23`, frozen) runs nested 101k-call loop; `permutation_test`/`_bootstrap_mean_diff_ci` copy/loop redundantly; `compare_conditions` `mean_diff` hits `NaN` (P-334, P-335, P-337–P-339, P-342). Check: `pytest tests/test_statistics.py -q` + `mutation_harness.py` (`0` survived).

### 32-12 Connectivity/laminar vectorization, caching, and C901/B007 cleanup

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb-laminar. Blocked by: none.
Writes: `jnwb/connectivity/_granger.py`, `jnwb/connectivity/_network.py`, `jnwb/laminar/_pooled.py`, `jnwb/laminar/_vflip_aperiodic.py`, `jnwb/laminar/_vflip.py`, `jnwb/laminar/_xflip.py`, `artifacts/process/frozen_validated.json`, `tests/test_v032_conn_laminar_perf.py`.
- 32-12: `_welch_cross_spectrum` loops per trial; `_relative_power` loops `np.interp`; `_xflip._compute_contrast` recomputes `triu_indices`; `C901 > 20` in `directed_network`, `pooled_laminar_contrast`, `vflip_aperiodic_gi`, `xflip`; `B007` in `_pooled.py`/`_xflip.py` (P-336, P-340–P-343; frozen). Check: `ruff C901 <= 20` & `B007 == 0`, parity tests + `mutation_harness.py` (`0` survived).

### 32-13 Cross-module deduplication and spectral/__init__.py import cleanup

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb. Blocked by: none.
Writes: `jnwb/testing/nwb_fixtures.py`, `jnwb/testing/ground_truth.py`, `jnwb/testing/synth.py`, `jnwb/devour/_mne.py`, `jnwb/trajectory.py`, `jnwb/analyzers.py`, `jnwb/spectral/__init__.py`, `jnwb/vis/canvas.py`, `jnwb/visual_qc.py`.
- 32-13: Deduplicate electrode-table setup in `testing/`, `_import_mne()` in `devour/`, SVD dispatch in `trajectory.py`/`analyzers.py`, `PlotlyPublicationCanvas` panel helpers, `visual_qc._with_unit`; remove 15+ unused eager imports in `spectral/__init__.py` (P-311, P-322, P-332, P-333, P-350). Check: `pytest tests/test_vis.py tests/test_trajectory.py tests/test_import_lazy.py -q` (+ `mutation_harness.py` if `compute_population_trajectory` edited).

### 32-14 Figure test runtime optimization and Liberation Sans auto-detection

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb-figures. Blocked by: none.
Writes: `scripts/jnwb_suite.sh`, `tests/test_figure_form.py`, `scripts/figures/_figs_spikes.py`, `tests/test_generated_figures_are_maintained.py`, `tests/test_figure_registry_current.py`.
- 32-14: `jnwb_suite.sh` skips 72 figure checks without `JNWB_FIGURE_FONT_DIR`; `_renderer` redraws ~12x/figure; `fig16` runs 1000-perm TFR per theme across 3 files; 36 figures render 3x per suite (P-345–P-348). Check: `bash scripts/jnwb_suite.sh` runs all 77 figure comparisons and cuts figure-test wall time measurably.

### 32-15 Suite, tutorial, and lint warning cleanup

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb. Blocked by: 32-14.
Writes: `tests/test_figure_form.py`, `scripts/figures/_figs_quickstart.py`, `scripts/figures/_figs_connectivity.py`, `scripts/figures/_figs_qc_io.py`, `scripts/vflip2_physiology_receipt.py`, `examples/tutorials/01_end_to_end_analysis.py`, `examples/tutorials/10_wavemap.py`, `jnwb/unit_quality.py`, `jnwb/wavemap.py`.
- 32-15: Deprecated kwargs in `test_figure_form`/`_figs_quickstart`/`vflip2_physiology_receipt`/`_figs_qc_io`, unguarded 1-trial PSI warning in `_figs_connectivity`, cancellation `RuntimeWarning` in `01_end_to_end_analysis`, 3 warnings in `10_wavemap`, and 2 `B904` chains (P-343, P-349, P-355, P-356). Check: `ruff B904 == 0` and `-W error::DeprecationWarning` passes on cleaned tutorials/scripts.

### 32-16 Documentation, numerical-changes, and skill alignment

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb-laminar. Blocked by: 32-02, 32-12.
Writes: `jnwb/laminar/_vflip_gi.py`, `artifacts/changelog.d/v032_docs.changed.md`, `docs/numerical_changes.md`, `docs/laminar.md`, `docs/10_operation_specifications.md`, `docs/common_mistakes.md`, `skills/jnwb-laminar/references/laminar_depth.md`, `skills/jnwb-lfp-spectral/references/power_and_decibels.md`, `skills/jnwb-lfp-spectral/references/artifacts.md`, `skills/jnwb-mne/references/mne_api.md`, `skills/jnwb-connectivity/SKILL.md`.
- 32-16: Add `w_max` guard comment & `[Unreleased]`/`numerical_changes.md` note; remove `0x5A7E01` & `"receipt"` leaks; fix `diagnose_vflip_gi` `0.3.0` claim, `rows=res` omission, `lfp-spectral` invariant numbering & `reward_window_ms`; condense `mne_api.md` & tiny refs (P-344, P-353, P-354, P-357–P-360). Check: `python scripts/harness_gate.py`, `python scripts/docs_build.py`, `pytest tests/test_skills_validation.py -q`.

### 30-06 Single manuscript and supplement assembly

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `artifacts/manuscript/main.md`, `artifacts/manuscript/main.tex`, `artifacts/manuscript/supplement.md`, `artifacts/manuscript/supplement.tex`.
- 30-06: Publication package `p5.2` (`artifacts/rulings/2026-12-13.md`, `archive/p5.1/`) and targeted verification (`p5_2_targeted_verifier.md`) verified `ACCEPT` (PDFs built locally, gitignored). Check: Hamm authorizes Stage 10 lock, Stage 13 authorship, and Stage 15 submission.
