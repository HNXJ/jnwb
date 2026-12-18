# 0.3.3

Items run in the order listed (`root -> leaves`, `backend -> midend -> frontend`). Items are deleted when done. `0.3.1` (`667b5d44`), `0.3.2` (`ef5c89fb`), and `0.3.3` (`34239c27`) closed (`0.3.x` horizon continues through at least `0.3.14`); `G-3` (`30-06`, pinned to `jnwb==0.3.0`) remains active.

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Every code or contract fix writes a red-first test before implementation. Edits to `artifacts/process/frozen_validated.json` require non-writer verification and isolated-clone `scripts/mutation_harness.py` mutant-kill receipts.

Item fields: `Release`, `Role`, `AUTONOMY`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

### 30-06 Single manuscript and supplement assembly

Release: deferred-0.3.4.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `artifacts/manuscript/main.md`, `artifacts/manuscript/main.tex`, `artifacts/manuscript/supplement.md`, `artifacts/manuscript/supplement.tex`.
- 30-06: Publication package `p5.2` (`artifacts/rulings/2026-12-13.md`, `archive/p5.1/`) and targeted verification (`p5_2_targeted_verifier.md`) verified `ACCEPT` (PDFs built locally, gitignored). Check: Hamm authorizes Stage 10 lock, Stage 13 authorship, and Stage 15 submission.

### 33-01 Replace internal "Wave 2-4" wording in fact_stack.md B3 rationale (P-352)

Release: deferred-0.3.4.
Role: human ruling. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `artifacts/fact_stack.md`.
- 33-01: `artifacts/fact_stack.md:206-207` `B3 exceptions` rationale for `null_method="permutation"` cites internal `"Wave 2-4"` phrase instead of scientific power rationale (`0.87-1.00` vs `0.36-0.81`). Check: Hamm signs off replacing `"Wave 2-4"` wording at `artifacts/fact_stack.md:206-207`.

### 34-01 Consolidate version-pinned and tiny domain test files

Release: deferred-0.3.4.
Role: jnwb-developer. AUTONOMY: max. Skill: none. Blocked by: none.
Writes: `tests/test_v031_*.py`, `tests/test_v032_*.py`, `tests/test_wave9_*.py`, `tests/test_*.py`.
- 34-01: Consolidate 6 version/wave-pinned test files (`test_v031_*`, `test_v032_*`, `test_wave9_*`) and 15 tiny (<80 LOC) domain test files into parent domain test modules. Check: merged files removed, parent domain tests pass, and total test count does not drop.
