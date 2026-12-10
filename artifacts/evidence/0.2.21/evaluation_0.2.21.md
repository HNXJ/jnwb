# JNWB `0.2.21` vs `0.2.20` Evaluation Report

Baseline: `0.2.20` (`main@4f3c0ec3`, `dev@f598185d`)
Target: `0.2.21` RC on `dev` (`2026-12-10`)

## 1. Measured Improvements

| Dimension | `0.2.20` (`f598185d`) | `0.2.21` RC | Verification Evidence |
|---|---|---|---|
| Pre-freeze scientific/contract defects (`21-00`) | 9 unfixed defects (`wpli` CUDA detrend, `to_mne_tfr` `nave`, `jnwb.mne.filter`/`compute_tfr`, `open_hdf5_array` attr coercion, `TFRAccumulator.from_h5` `n`, `repair_lfp_trials` per-channel MAD, `SpikeTrainsCSR` contracts, `fit_exponential_onset` `baseline_window_ms`, `evoked_csd_sink` `local_dt` & `tie_mask`) | 9/9 fixed red-first (`0` open) | `tests/test_spectral_nonfabrication.py`, `test_mne_io.py`, `test_mne_analysis.py`, `test_paths.py`, `test_tfr_accumulator.py`, `test_artifact_repair.py`, `test_connectivity.py`, `test_onset_fitting.py`, `test_laminar_curation.py`; calibrated `curation_calibration_0.2.14` + `vflip2` receipts |
| Independently verified primitives (`frozen_validated.json`) | `26` functions | **`55`** functions (`+29`) | `29/29` isolated-clone semantic mutant kills (`0` survived, `0` rejected) in `artifacts/evidence/0.2.21/mutation_kills_21_01.md`; Gate 19 PASS |
| Public API & `0.3.0` removal ledger | Unaudited (`249` exports) | **`249/249`** exports classified | `artifacts/process/v0_3_0_candidates.md` (`192` canonical-keep, `43` has-param-deprecation, `9` submodule-keep, `2` optional-submodule, `3` analyzer-wrapper-review) |
| Installed smoke & canonical warnings | Deprecated kwargs in `smoke_installed.py`, docs, skills, and tests | `smoke_installed.py` **0** deprecation/future warnings under `-W error`; 408 canonical test kwargs cleaned | `scripts/smoke_installed.py` under `-W error::DeprecationWarning -W error::FutureWarning`; `test_examples`/`test_docs_smoke`/`test_skills_validation`/`test_agents_md_recipes`/`test_release_recovery_gates` (`144/144`) |
| Strict `xfail`s | `31` (`28` mobile-width figures, `3` QC-verdict regex) | **`0` xfailed** (zero test weakening) | `test_figure_form.py` (`1521/1521`, `MIN_TEXT_PX=9.0`, `MOBILE_WIDTH_PX=343`); `test_skill_decline_behaviour.py` (`82/82`) |
| Mutation gap `P-171` | `1` recorded gap (`P-171`) | **Retired** (`known_gaps() == ()`), non-vacuous STEP 2a `positive_controls` | `scripts/mutation_harness.py --known-gaps` (`killed: 1, survived: 0, rejected: 0`); `test_mutation_harness_validity.py` (`88/88`) |
| Process/archive hygiene | 5 superseded `0.2.17–0.2.19` packets in `artifacts/process/`; 2026-10/11 closed prose in `open_stack.md` | Moved via `git mv` to `artifacts/archive/`; `artifacts/archive/INDEX.md`; clean `open_stack.md`; `proposed_goal_stack_update.md` drafted | `harness_gate.py` `22/22` (`HELD 46, UNHELD 0`); `test_release_requires_an_empty_open_stack.py` |

## 2. Preserved Negative Results & Remaining Limitations

- **`vflip2` empirical recovery (`29/100`) and null (`24/100`):** Preserved as documented empirical misses (`docs/laminar.md`, `tests/test_vflip2_public_figures.py`, `artifacts/evidence/0.2.13/vflip2_recovery.json`).
- **`evoked_csd_sink` global `SNR=0` false acceptance at unadjusted `min_sink_z=3.0`:** Preserved (`docs/common_mistakes.md`).
- **Conditional test skips (`102 skipped`):** Preserved for optional extras (`cuda`/`cupy`, `jax`, `mne`, `vis`), remote/network fixtures, and platform-specific branches.
- **Owner close-out items (`21-02`, `19-35..19-37`):** Consolidated in `artifacts/todo_stack.md` with `AUTONOMY: none` for Hamm's release-boundary close-out ruling.
- **`0.3.0` scope (`30-01..30-06`):** Deferred in `artifacts/roadmap.md` and `artifacts/process/release_plan.json`.

## 3. Execution Cost & Verification Summary

- Executed across 5 PREE+GDSS waves (`21-00`, `21-01`, `21-03`, `21-04`, `21-06`/`21-07`) with independent non-writer critic reviews at every wave boundary (`VERDICT: ACCEPT`).
- Zero regressions, zero weakened gates, and zero unverified claims.
