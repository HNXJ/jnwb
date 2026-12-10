# 0.2.21

Items run in the order listed. Items are deleted when done. `0.2.20` closure: `artifacts/rulings/2026-12-09.md`.

Scope (ruled 2026-12-10, `artifacts/rulings/2026-12-10.md`, plan audit `artifacts/evidence/0.2.21/plan_audit_0.2.21.md`): strengthen and consolidate the `0.2` series before `0.3.0` so all control stacks are flush clean at release, keeping `v0.3.0` deferred.

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Every code or contract fix writes a red-first test before implementation. Edits to `artifacts/process/frozen_validated.json` require non-writer verification and isolated-clone `scripts/mutation_harness.py` mutant-kill receipts.

Item fields: `Release`, `Role`, `AUTONOMY`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

### 21-01 Non-vacuous `frozen_validated.json` expansion

Release: required-0.2.21.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb. Blocked by: none.
Writes: `artifacts/process/frozen_validated.json`, `artifacts/evidence/0.2.21/mutation_kills_21_01.md`, `tests/*.py`.
- 21-01: settled `0.2.16–0.2.20` Tier 1 and Tier 2 scientific primitives (`wpli`, `evoked_csd_sink`, `phase_slope_index`, `transfer_entropy`, `partial_coherence`, `directed_network`, `pooled_laminar_contrast`, `resample_to_crossover_grid`, `granger_spectral`, `granger_nonparametric`, `granger_time_reversed`, `jrsa`, `complex_tfr`, `morlet_wavelet`, `TFRAccumulator.add_trial`, `aperiodic_fit`, `compute_multitaper_psd`, `nested_cv_linear_svm`, `repair_lfp_trials`, `circular_shift_trials`, `trial_block_permutation`, `matched_empty_time_null`, `causal_band_envelope`, `compute_response_metrics`, `fit_exponential_onset`, `SpikeTrainsCSR`, `open_hdf5_array`, `nwb_fingerprint`, `jnwb.mne.to_nwb`) lack `frozen_validated.json` hashes and mutant-kill receipts. Check: `harness_gate.py` Gate 19 passes and `artifacts/evidence/0.2.21/mutation_kills_21_01.md` records >=1 killed semantic mutant per added entry.

### 21-03 Public API audit, `0.3.0` removal ledger, warning hygiene, and doc sync

Release: required-0.2.21.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb. Blocked by: none.
Writes: `artifacts/process/v0_3_0_candidates.md`, `scripts/smoke_installed.py`, `examples/tutorials/*.py`, `scripts/figures/*.py`, `docs/common_mistakes.md`, `docs/mne.md`, `docs/03_representational_similarity_jrsa.md`, `docs/04_spectral_analysis_and_tfr.md`, `docs/05_artifact_detection_and_repair.md`, `docs/08_directed_connectivity_and_information.md`, `docs/coherence_and_tfr.md`, `docs/quickstart.md`, `docs/recipes.md`, `skills/**/*.md`, `artifacts/benchmarks/performance/complexity_inventory.md`, `tests/*.py`.
- 21-03: 249 exports carry active deprecation/future warnings and 15 unwarned legacy aliases without a canonical `0.3.0` ledger; `smoke_installed.py` and canonical tests emit `~56k` warnings; `docs/common_mistakes.md:490` (`metric="transfer_entropy"`), `docs/mne.md:61-62`, `complexity_inventory.md`, and `skills/` have drift. Check: `artifacts/process/v0_3_0_candidates.md` passes 100% mechanical completeness check, `smoke_installed.py` runs under `-W error::DeprecationWarning -W error::FutureWarning`, canonical test warnings are 0 outside deprecation-coverage tests, and broken docs pass.

### 21-04 Zero unresolved `xfail`s and `P-171` closure

Release: required-0.2.21.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb. Blocked by: 21-03.
Writes: `scripts/figures/*.py`, `docs/assets/figures/*.png`, `docs/_theme_override.css`, `tests/test_figure_form.py`, `tests/test_skill_decline_behaviour.py`, `scripts/mutation_harness.py`, `scripts/release/readiness.py`, `tests/test_mutation_harness_validity.py`.
- 21-04: 31 strict `xfail`s (`28` mobile-width figure embeds, `3` QC-verdict regex limits) and 1 recorded mutation gap (`P-171`) remain open. Check: full `pytest tests/` reports `0 xfailed, 0 failed` with `MIN_TEXT_PX==9.0`, `MOBILE_WIDTH_PX==343`, and all positive/negative tests unweakened; `known_gaps()` returns `()` and `release_gate.py` STEP 2a passes with `>=1` positive-control kill.

### 21-06 Control-stack and archive flush

Release: required-0.2.21.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb. Blocked by: 21-01, 21-03, 21-04.
Writes: `artifacts/archive/**/*`, `artifacts/open_stack.md`, `artifacts/process/release_checklist.md`, `artifacts/evidence/0.2.21/blocks.md`.
- 21-06: `artifacts/process/` holds superseded `0.2.17–0.2.19` packets (`ruling_packet_2026-11-22.md`, `wave_a_decisions_0.2.18.md`, `external_requests_0.2.18.md`, `wave_b_decisions_0.2.19.md`, `joss_fast_track_2026-12-04.md`) and `artifacts/open_stack.md` retains 2026-10/11 closed prose. Check: superseded packets moved via `git mv` with `artifacts/archive/INDEX.md`, `open_stack.md` flushed to empty table + archive link, proposed `goal_stack.md` update drafted for Hamm, and `harness_gate.py` 22/22 passes.

### 21-02 OpenScope GLO Paper2Agent figures close-out

Release: release-step-0.2.21.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `artifacts/rulings/2026-12-10.md`, `artifacts/todo_stack.md`.
- 21-02: Paper2Agent-GLO external figures remain undelivered (`paper2agent-glo.md` superseded, G3 forbids adaptation); `related.json` links external scorecards. Check: Hamm rules close-out disposition so zero `0.2.x` carry-overs remain.

### 19-35 Eye-timed trial events close-out

Release: release-step-0.2.21.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `artifacts/rulings/2026-12-10.md`, `artifacts/todo_stack.md`.
- 19-35: `omission` JNWB-021/028 channel-convention spec never arrived; generic `jnwb.edges_near_events` already exists. Check: Hamm rules close-out as downstream-only.

### 19-36 Gaze-break onset close-out

Release: release-step-0.2.21.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `artifacts/rulings/2026-12-10.md`, `artifacts/todo_stack.md`.
- 19-36: `omission` JNWB-023 spec never arrived; generic `jnwb.gaze_departure_onsets` already exists. Check: Hamm rules close-out as downstream-only / covered.

### 19-37 Cross-validated functional clustering close-out

Release: release-step-0.2.21.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `artifacts/rulings/2026-12-10.md`, `artifacts/todo_stack.md`.
- 19-37: `omission` JNWB-031 clustering estimand spec never arrived. Check: Hamm rules close-out as undelivered / downstream-only.

### 21-07 `0.2.21` release qualification, evaluation, and decision packet

Release: release-step-0.2.21.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: 21-06.
Writes: `jnwb/__init__.py`, `artifacts/process/release_checklist.md`, `artifacts/process/blocker_fixpoint_receipt.md`, `artifacts/process/release_plan.json`, `artifacts/evidence/0.2.21/evaluation_0.2.21.md`.
- 21-07: qualify `0.2.21` RC (refresh skip classification, `vflip2` boundary ratification, `assemble_changelog.py`, full suite `0` failed/`0` xfailed, `harness_gate.py` 22/22, `release_gate.py`, remote `dev` CI, independent non-writer critic `ACCEPT`, `0.2.21` vs `0.2.20` evaluation) and stop at owner release boundary. Check: clean-clone `release_gate.py` passes and decision packet ready.
