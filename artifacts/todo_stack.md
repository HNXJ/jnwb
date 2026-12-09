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

Wave 10 skill condensation (`20-25`) complete (`artifacts/evidence/0.2.20/skill_condensation_receipt.md`).

### 20-26 Public documentation audit and improvement

Release: none.
Role: jnwb-developer. AUTONOMY: max. Skill: none. Blocked by: none.
Writes: `README.md`, `docs/install.md`, `docs/execution.md`, `docs/laminar.md`, `docs/mne.md`, `docs/reading_nwb.md`, `docs/writing_nwb.md`, `docs/documentation_form.md`, `examples/tutorials/03_mne_interop.py`.
- 20-26: audit and upgrade public docs (`install.md`, `execution.md`, `laminar.md`, `mne.md`, `reading_nwb.md`, `writing_nwb.md`, `documentation_form.md`) for MNE/JaxFNE interop, NWB streaming, GPU/JAX precision, CSD migration/negatives, and reproducible benchmarks. Check: `docs_form_gate.py`, `docs_build.py`, `test_documentation_form.py`, and `test_examples.py` PASS.

### 20-27 GDSS independent technical challenge

Release: none.
Role: jnwb-developer. AUTONOMY: max. Skill: none. Blocked by: 20-26.
Writes: `artifacts/evidence/0.2.20/gdss_challenge_receipt.md`, `jnwb/**/*.py`, `tests/*.py`.
- 20-27: run adversarial GDSS probes across math, numerical stability, nulls, CPU/GPU parity, API, memory, docs-code agreement, NWB/MNE/JaxFNE interop, and verification coverage; fix real defects red-first. Check: `gdss_challenge_receipt.md` complete and targeted tests PASS.

### 20-28 Independent Gemini Neon R1/R2 deep audit and resolution

Release: none.
Role: critic. AUTONOMY: max. Skill: none. Blocked by: 20-27.
Writes: `artifacts/evidence/0.2.20/neon_audit_r1.md`, `artifacts/evidence/0.2.20/neon_audit_response.md`, `artifacts/evidence/0.2.20/neon_audit_r2.md`, `jnwb/**/*.py`, `docs/laminar.md`, `docs/mne.md`, `docs/execution.md`, `skills/**/*.md`, `tests/*.py`.
- 20-28: run independent `gemini-4-neon-high` R1 referee audit, preserve verbatim report, respond/fix substantive defects, and run R2 reassessment for OCMA-1. Check: `neon_audit_r1.md`, `neon_audit_response.md`, and `neon_audit_r2.md` recorded with zero unresolved blockers/majors.

### 20-29 Final 0.2.20 RC requalification and OCMA transfer

Release: none.
Role: jnwb-developer. AUTONOMY: max. Skill: none. Blocked by: 20-28.
Writes: `artifacts/evidence/0.2.20/blocks.md`, `artifacts/process/blocker_fixpoint_receipt.md`, `artifacts/process/release_checklist.md`.
- 20-29: requalify final `dev` SHA via `jnwb_suite.sh`, `release_gate.py`, and remote `workflow.yml` CI, and transfer docs/skill/GDSS/Neon R1-R2 receipts to `HNXJ/ocma@dev`. Check: local suite, `release_gate.py`, remote CI, and OCMA gates PASS (`main`/tag/PyPI held).

### 20-15 Release qualification, remote CI, and publication

Release: release-step-0.2.20.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `jnwb/__init__.py`, `artifacts/process/release_checklist.md`, `artifacts/process/blocker_fixpoint_receipt.md`, `artifacts/process/release_plan.json`.
- 20-15: qualify `0.2.20` RC (version bump, `assemble_changelog.py`, A1–A6 gates, independent A6 critic `ACCEPT`, remote `workflow_dispatch` across `3.12`/`3.15`/floors/`mne==1.8`/pandas 3/wheel), then await Hamm's per-SHA `main`/tag/PyPI authorization. Check: `release_gate.py --published` rc 0 and 100/100 rubric met.
