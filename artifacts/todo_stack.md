# 0.3.0

Items run in the order listed. Items are deleted when done. `0.2.21` closure: `artifacts/rulings/2026-12-10.md`. `0.3.0` opening: `artifacts/rulings/2026-12-11.md`.

Scope (ruled 2026-12-11, `artifacts/rulings/2026-12-11.md`): integrate and scientifically qualify `vFLIP-GI` and receptive-field mapping (`jnwb.rf` + `jnwb.vis.plot_rf_map`), qualify across Python `3.12..3.15`, and prepare `0.3.0` release closure (`30-01..30-06` deferred to `0.4.0` in `artifacts/roadmap.md`).

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Every code or contract fix writes a red-first test before implementation. Edits to `artifacts/process/frozen_validated.json` require non-writer verification and isolated-clone `scripts/mutation_harness.py` mutant-kill receipts.

Item fields: `Release`, `Role`, `AUTONOMY`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

### 30-00 `0.3.0` release qualification, publication, and closure

Release: release-step-0.3.0.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `jnwb/__init__.py`, `artifacts/process/release_checklist.md`, `artifacts/process/blocker_fixpoint_receipt.md`, `artifacts/process/release_plan.json`, `artifacts/evidence/0.3.0/release_receipt_0.3.0.md`.
- 30-00: `0.3.0` release qualification and owner-authorized publication at the exact qualified RC SHA (`artifacts/rulings/2026-12-11.md`). Check: `release_gate.py --published` exits `0` with zero skipped steps and `origin/main == origin/dev`.
