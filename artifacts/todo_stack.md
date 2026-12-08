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

`17-156`, `16-12`, and `17-102` dead-blob pruning completed; undelivered external items (`19-35`, `19-36`, `19-37`, `21-02`) deferred to `0.2.21` per R8 (`artifacts/roadmap.md`).

## Wave 5: docs, review and release qualification

### 17-151 Public docs state the adopted direction

Release: required-0.2.20.
Role: docs-harness. Skill: none. Blocked by: none.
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
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: 17-129, 18-15.
Writes: `jnwb/__init__.py`, `artifacts/process/release_checklist.md`, `artifacts/process/blocker_fixpoint_receipt.md`, `artifacts/process/release_plan.json`.
- 20-15: qualify `0.2.20` RC (version bump, `assemble_changelog.py`, A1–A6 gates, independent A6 critic `ACCEPT`, remote `workflow_dispatch` across `3.12`/`3.15`/floors/`mne==1.8`/pandas 3/wheel), then await Hamm's per-SHA `main`/tag/PyPI authorization. Check: `release_gate.py --published` rc 0 and 100/100 rubric met.
