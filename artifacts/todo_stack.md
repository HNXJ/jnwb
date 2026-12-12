# 0.3.0

Items run in the order listed. Items are deleted when done. `0.3.0` release closed 2026-12-12 at `9a9e2833` (`artifacts/evidence/0.3.0/release_receipt_0.3.0.md`); `G-3` publication programme (*JNWB: Enabling Agentic Analysis of Neurodata Without Borders*) opened (`artifacts/rulings/2026-12-12.md`).

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Every code or contract fix writes a red-first test before implementation. Edits to `artifacts/process/frozen_validated.json` require non-writer verification and isolated-clone `scripts/mutation_harness.py` mutant-kill receipts.

Item fields: `Release`, `Role`, `AUTONOMY`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

### 30-08 Repair CI workflow-selection defect in `scripts/release/ci_status.py`

Release: deferred-0.4.0.
Role: jnwb-developer. AUTONOMY: max. Skill: none. Blocked by: none.
Writes: `scripts/release/ci_status.py`, `scripts/release_gate.py`, `tests/test_ci_conclusion_gate.py`.
- 30-08: `select_run_for_commit` picked `dashboard` run `48900237695` over `CI/CD` run `48900237694` on `main` at `9a9e2833`. Check: `pytest tests/test_ci_conclusion_gate.py -q` passes and `check_ci_conclusion("9a9e28338fd8f5762d6aa76c8d79eb6138848ff6")` returns `CI_VERIFIED` on run `48900237694`.

### 30-07 Scientific positioning and `0.3.0` toolbox characterization

Release: deferred-0.4.0.
Role: jnwb-developer. AUTONOMY: max. Skill: none. Blocked by: none.
Writes: `artifacts/manuscript/01_literature_positioning.md`, `artifacts/manuscript/02_toolbox_architecture.md`, `artifacts/manuscript/references.bib`, `artifacts/manuscript/results/inventory_030.json`.
- 30-07: Literature gap synthesis (NWB, DynaSim, MNE, SpikeInterface, Pynapple, Elephant, FieldTrip, agentic science) and `jnwb==0.3.0` architectural inventory needed for the manuscript. Check: `artifacts/manuscript/results/inventory_030.json` and cited `.md`/`.bib` files pass independent review.

### 30-03 Worked examples and scientific validation portfolio

Release: deferred-0.4.0.
Role: jnwb-developer. AUTONOMY: max. Skill: none. Blocked by: `30-07`.
Writes: `artifacts/manuscript/03_worked_examples.md`, `artifacts/manuscript/scripts/run_worked_examples.py`, `artifacts/manuscript/results/worked_examples_summary.json`.
- 30-03: Executable worked examples WE1–WE4 (DANDI 000253 spiking, laminar CSD/vFLIP-GI, spatial RF + MNE interop, multi-area wPLI/Granger with nulls) needed on `jnwb==0.3.0`. Check: `run_worked_examples.py` exits `0` and `worked_examples_summary.json` matches figure receipts.

### 30-04 Pre-registered agentic analysis evaluation (`C0`/`C1`/`C2`)

Release: deferred-0.4.0.
Role: jnwb-developer. AUTONOMY: max. Skill: none. Blocked by: `30-07`.
Writes: `artifacts/manuscript/04_agentic_protocol.md`, `artifacts/manuscript/scripts/benchmark/tasks.json`, `artifacts/manuscript/scripts/benchmark/scorer.py`, `artifacts/manuscript/results/agentic_benchmark_results.json`.
- 30-04: Pre-registered 3-condition evaluation (`C0` standard NWB libs, `C1` `jnwb` API+docs, `C2` `jnwb`+skills) with frozen tasks, deterministic scorer, and non-writer assessment. Check: protocol SHA-256 frozen before execution and `agentic_benchmark_results.json` archives all runs.

### 30-06 Single manuscript and supplement assembly

Release: deferred-0.4.0.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: `30-03`, `30-04`.
Writes: `artifacts/manuscript/main.md`, `artifacts/manuscript/main.tex`, `artifacts/manuscript/main.pdf`.
- 30-06: Assemble the 7-section computational neuroscience toolbox manuscript pinned to `jnwb==0.3.0` (`9a9e2833`) through Stage 10 review, keeping Stage 10 lock and Stage 15 submission owner-held. Check: `pdflatex` compiles `main.pdf` cleanly and independent review accepts.
