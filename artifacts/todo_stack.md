# 0.3.5

Items run in the order listed (`root -> leaves`, `backend -> midend -> frontend`). Items are deleted when done. `0.3.1` (`667b5d44`), `0.3.2` (`ef5c89fb`), `0.3.3` (`34239c27`), `0.3.4` (`691c9b89`, `2026-12-21`), and `0.3.5` (`ee081318`, `2026-12-23`) closed (provisional `0.3.x` ceiling `0.3.11`, not mandatory deliverables); `Posture: maintenance_only` with bounded, evidenced consumer-driven development (`artifacts/rulings/2026-12-21.md`, Wave 1 presentation pass in `artifacts/rulings/2026-12-23.md`; reconciled plan in `artifacts/process/roadmap_0.3.5-0.4.0.md`). Stage 13/15 metadata/submission decisions remain owner-held (`30-06`).

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Every code or contract fix writes a red-first test before implementation. Edits to `artifacts/process/frozen_validated.json` require non-writer verification and isolated-clone `scripts/mutation_harness.py` mutant-kill receipts.

Item fields: `Release`, `Role`, `AUTONOMY`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

### 30-06 Single manuscript and supplement assembly (owner-held)

Release: deferred-0.3.6.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: owner decisions on Stage 13 metadata and Stage 15 submission.
Writes: `artifacts/manuscript/main.md`, `artifacts/manuscript/main.tex`, `artifacts/manuscript/supplement.md`, `artifacts/manuscript/supplement.tex`.
- 30-06: Manuscript `p8.2` aligned to `jnwb==0.3.4` release candidate (`artifacts/manuscript/p8_2_qualification_audit.md`). Check: owner approves Stage 13 metadata (`artifacts/manuscript/p8_2_owner_metadata_decisions.md`) and venue/cover letter (`artifacts/manuscript/SUBMISSION_PACKAGE.md`), metadata is incorporated with scientific-content parity verified, and owner authorizes Stage 15 submission.
