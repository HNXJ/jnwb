# 0.2.21

Items run in the order listed. Items are deleted when done. `0.2.20` closure: `artifacts/rulings/2026-12-09.md`.

Scope (ruled 2026-12-10, `artifacts/rulings/2026-12-10.md`, plan audit `artifacts/evidence/0.2.21/plan_audit_0.2.21.md`): strengthen and consolidate the `0.2` series before `0.3.0` so all control stacks are flush clean at release, keeping `v0.3.0` deferred.

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Every code or contract fix writes a red-first test before implementation. Edits to `artifacts/process/frozen_validated.json` require non-writer verification and isolated-clone `scripts/mutation_harness.py` mutant-kill receipts.

Item fields: `Release`, `Role`, `AUTONOMY`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

### 21-02 OpenScope GLO Paper2Agent figures close-out

Release: release-step-0.2.21.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `artifacts/rulings/2026-12-10.md`, `artifacts/todo_stack.md`.
- 21-02: Paper2Agent-GLO external figures remain undelivered (`paper2agent-glo.md` superseded, G3 forbids adaptation); `related.json` links external scorecards. Check: Hamm rules close-out disposition so zero `0.2.x` carry-overs remain.

### 19-35 Eye-timed trial events close-out

Release: release-step-0.2.21.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `artifacts/rulings/2026-12-10.md`, `artifacts/todo_stack.md`.
- 19-35: `omission` JNWB-021/028 channel-convention spec never arrived; generic `jnwb.edges_near_events` already exists. Check: Hamm rules close-out as downstream-only.

### 19-36 Gaze-break onset close-out

Release: release-step-0.2.21.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `artifacts/rulings/2026-12-10.md`, `artifacts/todo_stack.md`.
- 19-36: `omission` JNWB-023 spec never arrived; generic `jnwb.gaze_departure_onsets` already exists. Check: Hamm rules close-out as downstream-only / covered.

### 19-37 Cross-validated functional clustering close-out

Release: release-step-0.2.21.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `artifacts/rulings/2026-12-10.md`, `artifacts/todo_stack.md`.
- 19-37: `omission` JNWB-031 clustering estimand spec never arrived. Check: Hamm rules close-out as undelivered / downstream-only.

### 21-07 `0.2.21` release qualification, evaluation, and decision packet

Release: release-step-0.2.21.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `jnwb/__init__.py`, `artifacts/process/release_checklist.md`, `artifacts/process/blocker_fixpoint_receipt.md`, `artifacts/process/release_plan.json`, `artifacts/evidence/0.2.21/evaluation_0.2.21.md`.
- 21-07: qualify `0.2.21` RC (refresh skip classification, `vflip2` boundary ratification, `assemble_changelog.py`, full suite `0` failed/`0` xfailed, `harness_gate.py` 22/22, `release_gate.py`, remote `dev` CI, independent non-writer critic `ACCEPT`, `0.2.21` vs `0.2.20` evaluation) and stop at owner release boundary. Check: clean-clone `release_gate.py` passes and decision packet ready.
