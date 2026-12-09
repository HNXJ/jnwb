# 0.2.20

Items run in the order listed. Items are deleted when done. 0.2.19's closure: `artifacts/rulings/2026-12-07.md`.

Scope (ruled 2026-12-07, `artifacts/rulings/2026-12-07.md`, R1–R10): architectural, `jnwb.mne` interoperability, package organization, and performance optimization release reconciling the 18 `release_plan.json` items. Wave 0 (rulings R1–R10, opening audit, stacks, `0.2.19` baseline receipt) closed at opening.

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Up to three concurrent lanes (interoperability, numerical performance, scientific validation); a public signature, estimand, or skill change follows Hamm's approved `R1–R10` rulings; edits to `artifacts/process/frozen_validated.json` functions require R4 parity + independent re-verification.

Item fields: `Release`, `Role`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

## Wave 1: organization and repository form

Wave 1 complete (`20-04`, `20-05`, `17-134..141`, `17-135..137`).

## Wave 2: first-class jnwb.mne

Wave 2 complete (`20-06`, `20-07`, `20-08`, `20-09`).

## Wave 3: performance optimization

Wave 3 complete (`20-10`, `20-11`, `20-12`, `20-13`, `20-14`).

## Wave 4: scientific capabilities and dashboard cards

Wave 4 complete (`18-14`, `18-15`, `17-156`, `16-12`, `17-102`; `19-35..37` and `21-02` deferred to `0.2.21` per R8, `artifacts/roadmap.md`).

## Wave 5: docs, review and release qualification

Wave 5a complete (`17-151`, `17-162`, `17-129`).

## Wave 6: verification efficiency and contract consolidation

Wave 6 complete (`20-16`, `20-17`).

## Wave 7: MNE-JNWB and JaxFNE interoperability

Wave 7 complete (`20-18`, `20-19`, `20-20`).

## Wave 8: scientific correctness and architecture deduplication

Wave 8 complete (`20-21`, `20-22`).

## Wave 9: profile-driven CPU, GPU, and JAX optimization

Wave 9 complete (`20-23`, `20-24`; `_convolve_cpu` intentionally kept `float64`/`complex128` to preserve `test_probe10`'s `< 1e-5` precision contract).

## Wave 10: documentation, skill condensation, GDSS & Neon audit

Wave 10 skill condensation (`20-25`), public docs (`20-26`), GDSS challenge (`20-27`), Gemini Neon R1–R3 deep audit (`20-28`), and `dev` RC requalification (`20-29`) complete (`artifacts/evidence/0.2.20/skill_condensation_receipt.md`, `gdss_challenge_receipt.md`, `neon_audit_r1.md`..`r3.md`).

## Wave 11: consumer audit `F1–F20`, `JNWB-033`, and repository detox (ruled 2026-12-09)

### 20-30 Repository-wide detox and `.claude/` ignore
Release: 0.2.20.
Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: `.gitignore`, `.claude/settings.json`, `AGENTS.md`, `tests/test_harness_adversarial_gates.py`, `jnwb/**`, `scripts/**`.
- 20-30: untrack and gitignore `.claude/` (superseding 2026-10-31), ignore local scratch/caches, and remove evidenced unreferenced debris and dead code after grep/read checks. Check: `git ls-files .claude/` empty and `harness_gate.py` 22/22 PASS.

### 20-31 Scientific correctness, exchangeability, and numerical stability (`F2–F3, F5–F6, F9–F11, F13–F16, F19–F20`)
Release: 0.2.20.
Role: jnwb-developer. Skill: jnwb-statistics. Blocked by: 20-30.
Writes: `jnwb/statistics/_cluster.py`, `jnwb/laminar_curation.py`, `jnwb/spectral/_coupling.py`, `jnwb/connectivity/_granger.py`, `jnwb/jrsa/_metrics.py`, `jnwb/jrsa/__init__.py`, `jnwb/artifact_repair.py`, `jnwb/permutation.py`, `artifacts/process/frozen_validated.json`, `tests/test_*.py`.
- 20-31: resolve `F2`, `F3`, `F5`, `F6`, `F9–F11`, `F13–F16`, `F19–F20` with red-first tests and null/parity controls, refreshing `[FROZEN]` entries after independent verification. Check: targeted suites PASS and `harness_gate.py` 22/22 PASS.

### 20-32 Bounded-memory execution, provenance scaling, and `JNWB-033` (`F1, F4, F7–F8, F12, F17–F18`)
Release: 0.2.20.
Role: jnwb-developer. Skill: jnwb-spiking. Blocked by: 20-31.
Writes: `jnwb/mne/_analysis.py`, `jnwb/mne/_convert.py`, `jnwb/tfr_accumulator.py`, `jnwb/paths.py`, `jnwb/_bins.py`, `jnwb/connectivity/_trials.py`, `jnwb/nwb_io.py`, `jnwb/nwb/__init__.py`, `jnwb/spikes/__init__.py`, `jnwb/__init__.py`, `jnwb/_lazy_exports.py`, `jnwb/_precision.py`, `artifacts/process/frozen_validated.json`, `artifacts/process/public_surface.json`, `artifacts/evidence/0.2.6/computational_order.md`, `tests/test_*.py`.
- 20-32: implement HDF5 `compute_tfr` sink (`F1`), batch epochs slicing (`F12`), thread-safe `_NWBBackedRaw` (`F8`), `TFRAccumulator` `m2_dtype`/`from_h5` (`F7`), `nwb_fingerprint` `exclude_groups`/root-attrs/`RegionReference` (`F4`), `SpikeTrainsCSR` + compact `bin_spikes(..., dtype=)` (`F17`), and `open_hdf5_array` `np.memmap` fast path (`F18`). Check: red-first, parity, and memory/speedup tests PASS.

### 20-33 Benchmarks, docs, skills, changelog, and OXM coordination
Release: 0.2.20.
Role: jnwb-developer. Skill: jnwb-mne. Blocked by: 20-32.
Writes: `docs/mne.md`, `docs/laminar.md`, `docs/reading_nwb.md`, `docs/execution.md`, `docs/common_mistakes.md`, `skills/jnwb-mne/SKILL.md`, `skills/jnwb-laminar/references/laminar_depth.md`, `skills/jnwb-statistics/references/statistics_and_nulls.md`, `skills/jnwb-spiking/SKILL.md`, `skills/jnwb-nwb-io/SKILL.md`, `artifacts/evidence/0.2.20/performance_report_0.2.20.md`.
- 20-33: record Wave 11 before/after benchmarks, update `docs/api.md`/user docs/skills/CHANGELOG (including deterministic changes), and deliver consumer handoff to `main-oxm`. Check: `docs_form_gate.py` 12/12, `docs_build.py` strict, and skill tests PASS.

### 20-34 Independent GDSS/Neon audit and `0.2.20` RC requalification
Release: 0.2.20.
Role: critic. Skill: none. Blocked by: 20-33.
Writes: `artifacts/evidence/0.2.20/**`, `artifacts/process/release_checklist.md`, `artifacts/process/blocker_fixpoint_receipt.md`, `artifacts/todo_stack.md`.
- 20-34: run independent critic + Neon audit, full `jnwb_suite.sh`, `ruff C901`, `harness_gate.py`, clean-clone `release_gate.py`, push `dev` via `jnwb_push.sh`, and qualify remote `dev` CI. Check: `0` failed locally and all remote `dev` CI legs green.

### 20-15 Release qualification, remote CI, and publication

Release: release-step-0.2.20.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: 20-34.
Writes: `jnwb/__init__.py`, `artifacts/process/release_checklist.md`, `artifacts/process/blocker_fixpoint_receipt.md`, `artifacts/process/release_plan.json`.
- 20-15: qualify `0.2.20` RC (version bump, `assemble_changelog.py`, A1–A6 gates, independent A6 critic `ACCEPT`, remote `workflow_dispatch` across `3.12`/`3.15`/floors/`mne==1.8`/pandas 3/wheel), then await Hamm's per-SHA `main`/tag/PyPI authorization. Check: `release_gate.py --published` rc 0 and 100/100 rubric met.
