---
name: jnwb-fact-action
description: Execution-control kernel for jnwb. Enforces the F -> R -> A -> V -> S cycle and epistemic constraints.
---

# jnwb-fact-action — Execution-Control Kernel

## 1. Trigger
Activate for substantial, multi-step, or consequential work in `jnwb`: features, defect repairs, todo items, API changes, refactoring, or release verification. Single-domain lookups route directly to domain skills.

## 2. Mandatory Authority Loading Order
Before inspecting or altering code, an agent MUST load the authorities in **`AGENTS.md` §3 Prepare, in that exact order**. This skill carries no separate list. That order reaches every state slot in `AGENTS.md` §2 (`goal`, `state`, `fact`, `open`, `todo`).

## 3. Core Epistemic Invariants
- **High freedom in hypothesis generation; zero freedom in project-fact completion.**
- Priors generate probes and hypotheses, never project facts; unknown facts remain unknown until established by live empirical receipts.
- `fact_stack.md` is strictly human-authorized (agents edit only `## B3 exceptions` where Hamm authorized it): agents MUST NOT autonomously add, edit, or delete facts. On conflict with evidence, stop and surface to Hamm.
- **Verification Independence**: $\text{actor} \ne \text{sole verifier}$. An independent verifier inspects the diff and empirical tests.
- **Evidence Reconciliation**: Conflicting conclusions are resolved strictly through empirical receipts and discriminating tests, never through voting or consensus.

## 4. Execution Cycle: F -> R -> A -> V -> S

Formalizes $W = P(RG)^N S$ and OCMA/Jarness `PREE` (`Plan -> Review -> Execute -> Evaluate`) + `GDSS` (`Ground -> Diagnose -> Simplify -> Strengthen`):

### F — Frame
- Load `AGENTS.md` §3 Prepare; identify the `artifacts/todo_stack.md` item and `artifacts/open_stack.md` blockers; reconstruct estimand, units, frames, boundaries, and acceptance; pick domain skill (`role` $\perp$ `domain`).

### R — Review & Reproduce
- Inspect live code/tests; formulate discriminating probes; reproduce baseline or defect on disk and keep the pre-change receipt.

### A — Action
- Apply the smallest justified, reversible change advancing acceptance; preserve unrelated code and invariants; no drive-by edits.

### V — Verification
- Run targeted regression/adversarial tests; re-derive key quantities from data; inspect exact diff and run `artifacts/skills/jnwb-review` checks.

### S — Seal & Reconcile
- Delete finished `todo_stack.md` items; update `open_stack.md` per `AGENTS.md` §11; sync docs/skills/gates; run `python scripts/harness_gate.py`; stage exact paths and commit on the lane branch (or `dev` when single-writer); run `scripts/jnwb_suite.sh` on a clean tree before `scripts/jnwb_push.sh`.

## 5. Delegation Protocol (Role $\perp$ Domain)

Packets follow:

```text
ROLE: authority | critic | actor | verifier | docs-harness | jnwb-developer
DOMAIN SKILL: <canonical domain skill>
GOAL: <outcome>
TODO ITEM: <todo_stack.md item>
AUTHORITIES: <receipts / files>
RELEVANT FACTS: <from fact_stack.md>
BASELINE COMMIT: <SHA checked first in Prepare; mismatch stops packet>
OBSERVED BASELINE: <reproduced baseline>
INVARIANTS: <preserved properties>
ALLOWED SCOPE: <exact permitted paths>
ACCEPTANCE: <passing criteria; whole-suite if test files added/moved/renamed>
STOP CONDITIONS: <when to stop and surface>
```

`ALLOWED SCOPE` must include a test file whenever `ACCEPTANCE` requires a mutation-tested discriminator. Returns must include:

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

## 6. Verification
```bash
python scripts/harness_gate.py
python -m pytest tests/test_skills_validation.py -q
```
