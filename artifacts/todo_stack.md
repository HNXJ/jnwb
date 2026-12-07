# 0.2.20

Items run in the order listed. Items are deleted when done. 0.2.19's closure: `artifacts/rulings/2026-12-07.md`.

Scope (ruled 2026-12-07, `artifacts/rulings/2026-12-07.md`, R1–R10): architectural, `jnwb.mne` interoperability, package organization, and performance optimization release reconciling the 18 `release_plan.json` items. Wave 0 (rulings R1–R10, opening audit, stacks, `0.2.19` baseline receipt) closed at opening.

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Up to three concurrent lanes (interoperability, numerical performance, scientific validation); a public signature, estimand, or skill change follows Hamm's approved `R1–R10` rulings; edits to `artifacts/process/frozen_validated.json` functions require R4 parity + independent re-verification.

Item fields: `Release`, `Role`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

## Wave 1: organization and repository form

### 20-04 Full lazy imports and pandas removal from permutation

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-statistics. Blocked by: none.
Writes: `jnwb/__init__.py`, `jnwb/_lazy_exports.py`, `jnwb/permutation.py`, `jnwb/jrsa/__init__.py`.
- 20-04: `import jnwb` takes 985 ms warm / 4,554 ms cold across 1,202 modules because `jnwb/__init__.py` eagerly imports 14 modules (`rsa`, `jrsa`, `permutation` -> `pandas`, `continuous`, `wavemap`, etc.). Check: `python scripts/benchmark_import.py` warm median < 100 ms, all 243 `__all__` exports preserved, and `tests/test_import_lazy.py` passes.

### 20-05 Logical namespace facades and legacy module folding

Release: required-0.2.20.
Role: jnwb-developer. Skill: per module. Blocked by: 20-04.
Writes: `jnwb/__init__.py`, `jnwb/_lazy_exports.py`, `jnwb/nwb/*.py`, `jnwb/signal/*.py`, `jnwb/spikes/*.py`, `jnwb/decoding/*.py`, `jnwb/spectral/*.py`, `jnwb/laminar/*.py`, `jnwb/statistics/*.py`, `jnwb/trajectory.py`.
- 20-05: 44 top-level modules fragment logical namespaces (`nwb_*`, `continuous`/`filtering`, `spiking`/`onset_fitting`, `tfr`, `laminar_curation`, `permutation`, `rsa`/`jrsa`, unexported `gpu_pca.py`). Check: backward-compatible lazy facades expose all 11 logical namespaces (R3), `gpu_pca.py` folds into `trajectory.py`, all 243 `0.2.19` exports remain intact, and `harness_gate.py` passes 22/22.

### 17-134 Rule pairs that disagree

Release: required-0.2.20.
Role: docs-harness. Skill: none. Blocked by: none.
Writes: `AGENTS.md`, `.github/CONTRIBUTING.md`, `artifacts/rulings/standing.md`, `skills/*/SKILL.md`.
- 17-134: eight rule pairs disagree across repository docs and skills (baseline ff vs stop, `dev` writer, stack editors, lane return format, changelog fragments, loop letters, 1 vs 5 tests, defaults in skills). Check: one canonical home per rule per R7 and `harness_gate.py` passes.

### 17-140 One concept, two names

Release: required-0.2.20.
Role: docs-harness. Skill: none. Blocked by: 17-134.
Writes: `AGENTS.md`, `.github/CONTRIBUTING.md`, `artifacts/agents/*.md`, `scripts/*.py`.
- 17-140: dual names (`reviewer`/`verifier`, `integrator`/`keeper`, `artifacts/scratch/` vs `artifacts/_temp/`, check order in `CONTRIBUTING.md:59-66` vs `:404-411`). Check: grep finds only `reviewer`, `keeper`, `artifacts/_temp/`, and one canonical check order outside historical archives.

### 17-139 AGENTS.md rules against jarness

Release: required-0.2.20.
Role: docs-harness. Skill: none. Blocked by: 17-134, 17-140.
Writes: `AGENTS.md`.
- 17-139: `AGENTS.md` §8/§9 conflict with jarness on superseded notes and unverified text scope, plus dead `docs/` fallback, `problem_stack.md` pointer, and repeated reset rule. Check: `AGENTS.md` aligns with R7 and `harness_gate.py` passes.

### 17-141 Flow steps with no performer or check

Release: required-0.2.20.
Role: docs-harness. Skill: none. Blocked by: 17-134.
Writes: `AGENTS.md`, `scripts/jnwb_push.sh`.
- 17-141: Seal step wording ("verify the sync") and narrowed `RECEIPT_ONLY` exemption in `scripts/jnwb_push.sh` lack explicit performer/check alignment. Check: `AGENTS.md` §3/§6 match `scripts/jnwb_push.sh` and `tests/test_jnwb_push.py` passes.

### 17-135 Release-acceptance cites by number

Release: required-0.2.20.
Role: docs-harness. Skill: none. Blocked by: none.
Writes: `.github/CONTRIBUTING.md`, `artifacts/goal.md`, `scripts/release_gate.py`, `artifacts/process/blocker_fixpoint_receipt.md`.
- 17-135: files cite numbered conditions of `AGENTS.md` §11 whose text has no numbers (`standing.md:154-172` holds the numbered list). Check: every "condition N" citation resolves to `standing.md` or named clause.

### 17-136 Stale rows in owner files

Release: required-0.2.20.
Role: human. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `artifacts/rulings/standing.md`, `artifacts/goal.md`.
- 17-136: `standing.md:20,25,138` and `goal.md:19` carry stale corpus/cycle/`07-21`/`07-22`/closed `0.2.14` rows. Check: stale owner rows updated or archived per Hamm's R7 approval and `harness_gate.py` passes.

### 17-137 Stack form against the jarness template

Release: required-0.2.20.
Role: docs-harness. Skill: none. Blocked by: 17-134.
Writes: `AGENTS.md`, `artifacts/goal.md`, `artifacts/roadmap.md`.
- 17-137: `state.md` ignored while check-in reads it, 19 goal rows vs cap 10, `roadmap.md` second deferred stack, root file/dir counts, and 3 meanings of "lane". Check: reconciled per R7 without adding gates (`F4`).

## Wave 2: first-class jnwb.mne

### 20-06 Fix devour.from_mne bugs and provenance

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-nwb-io. Blocked by: none.
Writes: `jnwb/devour/_mne.py`, `jnwb/devour/_arrays.py`, `tests/test_devour_mat_mne.py`.
- 20-06: `jnwb/devour/_mne.py` shifts events by `raw.first_samp`, writes `event_code` instead of `codes`, breaks on type-string/bool `picks`, drops `ch_types`/`bads`/`coord_frame`/`annotations`/`projs`, forces 2x RAM copy, and emits inaccurate `MutationReport`. Check: all 10 interop contracts pass in `tests/test_devour_mat_mne.py` with `JNWB_REQUIRE_MNE=1` while `from_arrays`/`from_mat` remain usable without `mne`.

### 20-07 jnwb.mne core I/O and bidirectional NWB-MNE conversion

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-nwb-io. Blocked by: 20-05, 20-06.
Writes: `jnwb/mne/*.py`, `jnwb/_lazy_exports.py`, `jnwb/__init__.py`, `jnwb/_declarations.py`, `tests/test_mne_io.py`.
- 20-07: `jnwb` lacks `jnwb.mne` (`inspect`, `get_data`, `events`, `epoch`, `from_nwb`, `to_nwb`) and support for `BaseEpochs`/`Evoked`/lazy `BaseRaw`. Check: bidirectional round-trips preserve SI units, `first_samp` (R6), `bads`, `annotations`, `projs` refusal, spikes excluded (`S16`), and bounded-memory extraction.

### 20-08 jnwb.mne direct analysis wrappers over shared core

Release: required-0.2.20.
Role: jnwb-developer. Skill: per skill. Blocked by: 20-07.
Writes: `jnwb/mne/*.py`, `jnwb/_declarations.py`, `tests/test_mne_analysis.py`.
- 20-08: `jnwb.mne` needs `compute_psd`, `compute_tfr`, `connectivity`, `laminar`, and `detect_artifacts` delegating to shared `jnwb` numerical engines with zero duplicated algorithms. Check: `jnwb.mne` outputs match NWB-extracted array paths within `rtol=1e-12` and satisfy `D1`/`I1`/`I4`/`S16`.

### 20-09 Optional mne extra, CI qualification, and jnwb-mne skill

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb. Blocked by: 20-08.
Writes: `pyproject.toml`, `.github/workflows/workflow.yml`, `tests/test_optional_vis_extra.py`, `skills/jnwb-mne/SKILL.md`, `skills/jnwb/SKILL.md`.
- 20-09: `[mne]` optional extra is absent, `OPTIONAL_SUBMODULES` lacks `"mne": "mne"`, CI skips real-MNE tests, and `skills/jnwb-mne` does not exist yet (R2, R10). Check: `smoke_installed.py` passes without `mne`, `JNWB_REQUIRE_MNE=1` runs on CI, and `tests/test_skills_validation.py` passes.

## Wave 3: performance optimization

### 20-10 P0 NWB I/O and continuous memory optimizations

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-nwb-data. Blocked by: 20-04.
Writes: `jnwb/metadata.py`, `jnwb/nwb_inspect.py`, `jnwb/nwb_events.py`, `jnwb/nwb_io.py`, `jnwb/continuous.py`, `tests/test_nwb_*.py`.
- 20-10: `metadata.py` materializes ragged `spike_times`, `acquisition_channel` reads 1 ch at a time, `_extract_onsets` loops in Python, `edges_near_events` loads full channels, `epoch_continuous` doubles RAM. Check: measured against `baseline_0.2.19.json` (`B02`) with exact value/dtype parity and `>=2x` I/O speedup / `>=40%` peak RAM cut.

### 20-11 P0 TFR CPU/CUDA/JAX and TFRAccumulator optimizations

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-lfp-spectral. Blocked by: 20-04.
Writes: `jnwb/tfr.py`, `jnwb/tfr_accumulator.py`, `tests/test_tfr.py`, `tests/test_execution_switch.py`.
- 20-11: `_convolve_gpu` runs 26 H2D / 25 D2H transfers, `_convolve_jax` uses unpadded prime FFTs without `highest` matmul precision (R5), and `TFRAccumulator.add_trial` allocates ~10 temporaries per trial. Check: CUDA `h2d_count <= 2`, `d2h_count == 1`, `>=2x` speedup, `rtol=1e-12` CPU / `1e-11` CUDA f64 / `1e-5` f32.

### 20-12 P1 Spectral and connectivity shared-FFT and surrogate optimizations

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-connectivity. Blocked by: 20-04.
Writes: `jnwb/spectral/*.py`, `jnwb/connectivity/*.py`, `artifacts/process/frozen_validated.json`, `tests/test_spectral.py`, `tests/test_connectivity.py`.
- 20-12: `cross_area_coherence` (`[FROZEN]`, R4) recomputes `lfp_area1` FFTs 51x, `dpss` is uncached, `aperiodic_fit` loops `polyfit`, `directed_network` recomputes per-node work `(N-1)x`, `granger`/`psi`/`transfer_entropy` recompute FFTs and sorts per surrogate. Check: `>=30%` repeated spectral cut, `>=2x` coherence/connectivity speedup, `rtol=1e-12`, RNG invariance, Gate 19 re-verified.

### 20-13 P1 Stats, JRSA, onset, laminar, and parallel optimizations

Release: required-0.2.20.
Role: jnwb-developer. Skill: per skill. Blocked by: 20-04.
Writes: `jnwb/onset_fitting.py`, `jnwb/jrsa/*.py`, `jnwb/statistics/*.py`, `jnwb/laminar/*.py`, `jnwb/laminar_curation.py`, `jnwb/_backend.py`, `jnwb/_parallel.py`, `artifacts/process/frozen_validated.json`, `tests/test_laminar*.py`.
- 20-13: `onset_fitting` uses 3-param finite-diff LSQ, `jrsa` recomputes `pdist` per perm, `vflip2` runs double SVD, `zflip`/`xflip` drop `rfft` cache, `laminar_curation` duplicates Welch/decimate, `_backend` re-probes devices, `_parallel` lacks `prefer="threads"` and worker BLAS pinning. Check: `>=2x` speedups, `rtol=1e-12`, RNG invariance, Gate 19 re-verified.

### 20-14 P2 Test suite runtime reduction and consolidation

Release: required-0.2.20.
Role: jnwb-developer. Skill: none. Blocked by: 20-04, 20-10, 20-11, 20-12, 20-13.
Writes: `tests/test_*.py`, `artifacts/evidence/0.2.20/baseline_0.2.20.json`.
- 20-14: 8 cycle/audit-stamped test files fragment domain suites and subprocess tests pay ~1 s import overhead (`442.44 s` baseline at `dedc1c6d`). Check: fold cycle-stamped tests into domain suites, keep 100% coverage/gates, and record `jnwb_suite.sh` wall time < 300 s.

## Wave 4: scientific capabilities and dashboard cards

### 18-14 Corrected CSD markers, measured one correction at a time

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-laminar. Blocked by: none.
Writes: `artifacts/evidence/0.2.20/csd_*.md`, `jnwb/laminar_curation.py`, `tests/test_laminar_curation.py`.
- 18-14: `evoked_csd_sink` has boundary differentiation, contact-dependent noise, and onset censoring (47/69 floor-bound). Check: producer script and receipt measure each correction alone against analytical oracles and 3 control families; Hamm rules the proposed method and migration policy before code.

### 18-15 CSD and MUAe layer-4 markers disagree

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-laminar. Blocked by: 18-14.
Writes: `artifacts/evidence/0.2.20/csd_muae_*.md`, `tests/test_laminar_curation.py`.
- 18-15: on 15-11 probes earliest CSD sink and MUAe onset sit 1400 um apart (95% CI 840–2000, n=13). Check: preregistered spec in `artifacts/evidence/0.2.20/`, planted displacement/noise/physiological offset controls in `tests/` pass, and receipt attributes the gap with CI, n, and provenance.

### 17-156 Four cardless-receipt OCMA card specs

Release: required-0.2.20.
Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: `artifacts/process/ocma_card_specs/*.md`, `scripts/build_dashboard.py`, `tests/test_build_dashboard.py`.
- 17-156: four draft OCMA card specs under `artifacts/process/ocma_card_specs/` remain `draft-awaiting-Hamm` since `2026-11-12`. Check: specs ruled per R9, cards built with explicit evidence classes, and `tests/test_build_dashboard.py` passes.

### 16-12 Dashboard real-data cards for isi_cv, WaveMAP and omission

Release: required-0.2.20.
Role: jnwb-developer. Skill: none. Blocked by: 17-156.
Writes: `scripts/build_dashboard.py`, `tests/test_build_dashboard.py`.
- 16-12: `isi_cv` current-version equivalence preserved (historical provenance lost); WaveMAP receipts live in `omission`. Check: per-card evidence classes explicitly tagged per R9 (`isi_cv` equivalence card shipped; external `omission` WaveMAP deferred unless pinned ref exists), `tests/test_build_dashboard.py` passes.

### 17-102 Showcase and calibration files nothing names

Release: required-0.2.20.
Role: jnwb-developer. Skill: none. Blocked by: 17-156.
Writes: `artifacts/benchmarks/calibration/*.json`, `artifacts/showcases/openscope_glo/*.md`, `scripts/build_dashboard.py`.
- 17-102: 17/24 `openscope_glo/scripts/`, 8/23 `receipts/` (823 KB), and `curation_calibration_0.2.13_raw.json` (1.1 MB) are unreferenced. Check: provably dead calibration blobs pruned per R8 and Paper2Agent-GLO figures integrated if delivered before Wave 4 freeze (else deferred to `0.2.21`).

### 19-35 Eye-timed trial events

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-paradigm. Blocked by: none.
Writes: `jnwb/nwb_events.py`, `docs/reading_nwb.md`, `skills/jnwb-paradigm/SKILL.md`, `tests/test_nwb_events.py`.
- 19-35: reward pulse lags code 40 by 2–130 ms per session (`omission` JNWB-021/028). Check: if `omission` channel-convention spec satisfies `B2` and Hamm rules API before Wave 4 freeze, implement and recover planted pulse lags; else defer to `0.2.21` (R8).

### 19-36 Gaze-break onset

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-paradigm. Blocked by: none.
Writes: `jnwb/nwb_events.py`, `docs/reading_nwb.md`, `skills/jnwb-paradigm/SKILL.md`, `tests/test_nwb_events.py`.
- 19-36: `omission` candidate `scripts/gz_gaze_break.py` has no library form (`gaze_departure_onsets` repaired in `0.2.19`). Check: if `omission` spec arrives and Hamm rules API before Wave 4 freeze, ship generic estimator and tests; else defer to `0.2.21` (R8).

### 19-37 Cross-validated functional clustering

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-population. Blocked by: none.
Writes: `jnwb/decoding.py`, `docs/population.md`, `skills/jnwb-population/SKILL.md`, `tests/test_decoding.py`.
- 19-37: `omission` JNWB-031 asks for cross-validated functional clustering of response profiles. Check: if `omission` estimand spec arrives and Hamm rules API before Wave 4 freeze, ship generic estimator and tests; else defer to `0.2.21` (R8).

## Wave 5: docs, review and release qualification

### 17-151 Public docs state the adopted direction

Release: required-0.2.20.
Role: docs-harness. Skill: none. Blocked by: 20-05, 20-09.
Writes: `README.md`, `docs/index.md`, `docs/architecture.md`, `docs/agents.md`.
- 17-151: `README.md`, `docs/index.md`, `docs/architecture.md`, `docs/agents.md` lack the adopted AI-assisted direction and NWB+MNE architecture. Check: updated docs match `artifacts/direction.md` and `docs_build.py` passes.

### 17-162 Documentation form and MNE guide consolidation

Release: required-0.2.20.
Role: docs-harness. Skill: none. Blocked by: 17-151.
Writes: `docs/mne.md`, `docs/coherence_and_tfr.md`, `examples/*.py`, `mkdocs.yml`, `tests/test_examples.py`.
- 17-162: 0.2.17 §11 review findings (`r2_documentation_review.md`), split numbered/unnumbered doc pages, dual spectral pages, plus new `jnwb.mne` guide and executable tutorial. Check: `docs_build.py` strict passes and `tests/test_examples.py` passes.

### 17-129 Prose against the writing style

Release: required-0.2.20.
Role: docs-harness. Skill: none. Blocked by: 17-162.
Writes: `skills/*/SKILL.md`, `AGENTS.md`, `docs/quickstart.md`.
- 17-129: sentences over 40 words remain in 8 of 12 skills and `AGENTS.md` (runs last). Check: zero sentences over 40 words in listed files, American spelling, and `harness_gate.py` passes 22/22.

### 20-15 Release qualification, remote CI, and publication

Release: release-step-0.2.20.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: 20-14, 17-129, 18-15, 16-12, 17-102, 17-136.
Writes: `jnwb/__init__.py`, `artifacts/process/release_checklist.md`, `artifacts/process/blocker_fixpoint_receipt.md`, `artifacts/process/release_plan.json`.
- 20-15: qualify `0.2.20` RC (version bump, `assemble_changelog.py`, A1–A6 gates, independent A6 critic `ACCEPT`, remote `workflow_dispatch` across `3.12`/`3.15`/floors/`mne==1.8`/pandas 3/wheel), then await Hamm's per-SHA `main`/tag/PyPI authorization. Check: `release_gate.py --published` rc 0 and 100/100 rubric met.
