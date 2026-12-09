---
name: jnwb-fact-action
description: Execution-control kernel for jnwb. Enforces F -> R -> A -> V -> S and jnwb epistemic constraints.
---

# jnwb-fact-action — Execution-Control Kernel

## 1. Trigger
Activate for multi-step or consequential `jnwb` work: features, defect repairs, todo items, API changes, refactoring, or release qualification. Single-domain lookups route directly to domain skills.

## 2. Authority & Epistemic Invariants
- Load authorities in the exact `AGENTS.md` §3 Prepare order (`verify_lane.py --baseline`, `AGENTS.md`, `direction.md`, `goal.md`, `fact_stack.md`, `state.md`, `open_stack.md`, `todo_stack.md`, skills, evidence).
- `fact_stack.md` is owner-owned (agents edit only `## B3 exceptions` where authorized): agents MUST NOT autonomously add, edit, or delete facts. On conflict with live evidence, stop and surface to Hamm.
- **Verification independence**: `actor != sole verifier`. Conflicting conclusions are resolved strictly through empirical receipts and discriminating tests, never through voting or consensus.

## 3. Execution Cycle: `F -> R -> A -> V -> S`
Aligns with `AGENTS.md` §3 (`W = P(RG)^N S`) and OCMA/Jarness `PREE` (`Plan -> Review -> Execute -> Evaluate`) + `GDSS` (`Ground -> Diagnose -> Simplify -> Strengthen`):

1. **F — Frame:** Identify `todo_stack.md` item and `open_stack.md` blockers; reconstruct estimand, units, frames, boundaries, and acceptance; pick domain skill (`role` perpendicular to `domain`).
2. **R — Review & Reproduce:** Inspect live code/tests; formulate discriminating probes; reproduce baseline or defect on disk.
3. **A — Action:** Apply the smallest justified, reversible change preserving invariants; no drive-by edits.
4. **V — Verification:** Run targeted regression/adversarial tests; re-derive key quantities; inspect exact diff and run `artifacts/skills/jnwb-review`.
5. **S — Seal & Reconcile:** Delete done `todo_stack.md` items; update `open_stack.md` per `AGENTS.md` §11; sync docs/skills/gates; run `harness_gate.py`; commit exact paths; run `scripts/jnwb_suite.sh` on a clean tree before `scripts/jnwb_push.sh`.

## 4. Delegation & Return Contract
Packets follow Jarness `rules/worker-tier.md` with `ROLE` (`authority | critic | actor | verifier | docs-harness | jnwb-developer`), `DOMAIN SKILL`, `BASELINE COMMIT`, `ALLOWED SCOPE` (including a test file when mutation-testing is required), and `STOP CONDITIONS`.

Returns use:

```text
RESULT: PASS | DEFECT | BLOCKED
CLAIMS:
  - statement: <claim>
    class: observed | derived | inferred | assumed | unknown
    evidence: <command + output receipt>
SMALLEST ACTION: <justified action>
VERIFICATION: <independent verification commands and receipts>
UNRESOLVED: <open issues or conflicts>
```

## 5. Verification
```bash
python scripts/harness_gate.py
python -m pytest tests/test_skills_validation.py -q
```
