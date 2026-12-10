# 0.2.21

Items run in the order listed. Items are deleted when done. `0.2.20` closure: `artifacts/rulings/2026-12-09.md`. `0.2.21` closure: `artifacts/rulings/2026-12-10.md`.

Scope (ruled 2026-12-10, `artifacts/rulings/2026-12-10.md`, plan audit `artifacts/evidence/0.2.21/plan_audit_0.2.21.md`): strengthen and consolidate the `0.2` series (`21-00..21-06`), release `0.2.21` at `b1c07a0b` (`21-07`), close external carry-overs (`21-02`, `19-35..37`), and transition `jnwb` to demand-driven maintenance prioritizing Omission publication support and evidenced consumer needs, keeping `v0.3.0` (`30-01..30-06` in `artifacts/roadmap.md`) deferred.

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Every code or contract fix writes a red-first test before implementation. Edits to `artifacts/process/frozen_validated.json` require non-writer verification and isolated-clone `scripts/mutation_harness.py` mutant-kill receipts.

Item fields: `Release`, `Role`, `AUTONOMY`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

### 21-07 `0.2.21` release qualification, publication, and closure

Release: release-step-0.2.21.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `jnwb/__init__.py`, `artifacts/process/release_checklist.md`, `artifacts/process/blocker_fixpoint_receipt.md`, `artifacts/process/release_plan.json`, `artifacts/evidence/0.2.21/release_receipt_0.2.21.md`.
- 21-07: `0.2.21` released 2026-12-10 at `b1c07a0b7daa571b79fc5676d70c90e70ba24975` (`artifacts/rulings/2026-12-10.md`): `main@b1c07a0b` `dashboard` (`48640114612`, `gh-pages@e8b4164b`) and `CI/CD` (`48640114733`) succeeded; tag `v0.2.21` `CI/CD` (`48646179291`) succeeded across TestPyPI, PyPI (byte-identical wheel/sdist SHA-256), and GitHub Release; `release_gate.py --published` rc `0` (`0` skipped steps, `11970 passed`) and fresh-env `pip check` + `smoke_installed.py` (`0.2.21`) passed. Check met; the item leaves with a future cycle opening.
