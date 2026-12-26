# 0.3.6

Items run in the order listed (`root -> leaves`, `backend -> midend -> frontend`). Items are deleted when done. `0.3.1` (`667b5d44`), `0.3.2` (`ef5c89fb`), `0.3.3` (`34239c27`), `0.3.4` (`691c9b89`, `2026-12-21`), `0.3.5` (`ee081318`, `2026-12-23`), and `0.3.6` (`645f9683`, `2026-12-25`) closed (provisional `0.3.x` ceiling `0.3.11`, not mandatory deliverables); maintenance and discovery mode on `dev` with no release until `2026-12-31` (`artifacts/rulings/2026-12-25.md`). Stage 13/15 metadata/submission decisions remain owner-held (`30-06`).

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Every code or contract fix writes a red-first test before implementation. Edits to `artifacts/process/frozen_validated.json` require non-writer verification and isolated-clone `scripts/mutation_harness.py` mutant-kill receipts.

Item fields: `Release`, `Role`, `AUTONOMY`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

### 30-06 Single manuscript and supplement assembly (owner-held)

Release: deferred-0.3.7.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: owner decisions on Stage 13 metadata and Stage 15 submission.
Writes: `artifacts/manuscript/main.md`, `artifacts/manuscript/main.tex`, `artifacts/manuscript/supplement.md`, `artifacts/manuscript/supplement.tex`.
- 30-06: Manuscript `p8.2` aligned to `jnwb==0.3.4` release candidate (`artifacts/manuscript/p8_2_qualification_audit.md`). Check: owner approves Stage 13 metadata (`artifacts/manuscript/p8_2_owner_metadata_decisions.md`) and venue/cover letter (`artifacts/manuscript/SUBMISSION_PACKAGE.md`), metadata is incorporated with scientific-content parity verified, and owner authorizes Stage 15 submission.

### 36-06 vFLIP2 recovery receipt and safeguard 6 misstate the oracle's origin

Release: deferred-0.3.7.
Role: jnwb-developer. AUTONOMY: max. Skill: none. Blocked by: none.
Writes: `scripts/vflip2_recovery.py`, `artifacts/skills/jnwb-sim-benchmark/SKILL.md`, `artifacts/evidence/0.2.13/vflip2_recovery.json`, `artifacts/evidence/0.2.13/vflip2_nuisance.json`.
- 36-06: the recovery receipt does not say the oracle was loaded with `--oracle-file`, and safeguard 6 of `artifacts/skills/jnwb-sim-benchmark/SKILL.md` says that command must reproduce the frozen oracle while it only loads it. Check: `artifacts/evidence/0.2.13/vflip2_recovery.json` `provenance` names the oracle source and safeguard 6 states that the command loads it.

### 37-01 Laminar CSD and cortical-depth alignment docs and spatial-CV guard tests

Release: deferred-0.3.7.
Role: jnwb-developer. AUTONOMY: max. Skill: none. Blocked by: none.
Writes: `docs/`, `tests/`.
- 37-01: edge cases for laminar CSD/depth alignment in agranular/dysgranular regions, folded sulci, and AR(1) spatial-block CV leakage lack dedicated regression tests and concise reference docs. Check: doc page and red-first pytest suite pass covering all three edge cases.

### 37-02 Deterministic multi-stage unit/session census provenance summary

Release: deferred-0.3.7.
Role: jnwb-developer. AUTONOMY: max. Skill: none. Blocked by: none.
Writes: `jnwb/`, `tests/`.
- 37-02: separate screening scripts can emit divergent raw -> valid-contact -> quality-screened counts without a single machine-readable receipt. Check: helper emits one canonical JSON census receipt with stage-by-stage exclusion totals and passes roundtrip tests.

### 37-03 Session-stratified MDE and power-bound utility for null contrasts

Release: deferred-0.3.7.
Role: jnwb-developer. AUTONOMY: max. Skill: none. Blocked by: none.
Writes: `jnwb/`, `tests/`.
- 37-03: null contrasts need reproducible analytical/bootstrap minimum-detectable-effect (MDE) bounds at declared power (e.g., 80%). Check: utility returns verified MDE bounds on planted positive and null fixtures and passes pytest.
