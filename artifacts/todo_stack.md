# 0.3.0

Items run in the order listed. Items are deleted when done. `0.3.0` release closed 2026-12-12 at `9a9e2833` (`artifacts/evidence/0.3.0/release_receipt_0.3.0.md`); `G-3` publication programme (*JNWB: A Python Toolbox for Reproducible and Agent-Assisted Electrophysiological Analysis*) active (`artifacts/rulings/2026-12-12.md`, `artifacts/rulings/2026-12-13.md`).

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Every code or contract fix writes a red-first test before implementation. Edits to `artifacts/process/frozen_validated.json` require non-writer verification and isolated-clone `scripts/mutation_harness.py` mutant-kill receipts.

Item fields: `Release`, `Role`, `AUTONOMY`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

### 30-06 Single manuscript and supplement assembly

Release: deferred-0.4.0.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `artifacts/manuscript/main.md`, `artifacts/manuscript/main.tex`, `artifacts/manuscript/supplement.md`, `artifacts/manuscript/supplement.tex`.
- 30-06: Publication package `p5.2` (`artifacts/rulings/2026-12-13.md`, `archive/p5.1/`) and targeted verification (`p5_2_targeted_verifier.md`) verified `ACCEPT` (PDFs built locally, gitignored). Check: Hamm authorizes Stage 10 lock, Stage 13 authorship, and Stage 15 submission.
