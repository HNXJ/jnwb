# 0.2.19

Items run in the order listed. Items are deleted when done. 0.2.18's closure: `artifacts/rulings/2026-12-04.md`.

Scope (ruled 2026-12-04, `artifacts/rulings/2026-12-04.md`, "0.2.19 enrichment"): the 0.2.19 plan row, widened
by the opening audit (`artifacts/evidence/0.2.19/audit_0.2.19.md`; finding ids below are its ids) and by the
omission and jaxfne inputs it records. Hamm ruled option 1 for every row of
`artifacts/process/wave_b_decisions_0.2.19.md` (W1 to W34) on 2026-12-04; items carry those options. The cycle runs in four waves, each ending at a pushed `dev`:
defects; speed, CI and form; new API; bridges.

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Added for this cycle: up to three
lanes, a lane's items in the order listed; a public signature, an estimand or a skill line goes to Hamm before
code (goal F2), batched per wave; a change to a function in `artifacts/process/frozen_validated.json` is admitted by W29
(or B4 for 17-130) and needs an independent re-verification (goal F1); a wave ends with `harness_gate.py`, the full
suite at the tip and a push.

Item fields: `Release`, `Role`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

## Wave 0: owner

### 19-38 Release publication and dashboard currency

Release: release-step-0.2.19.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: Hamm's per-SHA authorization for `main` push, tag `v0.2.19`, and PyPI publication.
Writes: `artifacts/process/release_checklist.md`.
- 19-38: the released `0.2.19` row left `release_plan.json` (`f3795fda`); `main@40612106` `CI/CD` `47857345594` and `dashboard` `47857345254` (`gh-pages@d732907f`; `data.json` names `40612106`) succeeded; `0.2.19` released 2026-12-07 (tag `v0.2.19` at `40612106`; tag `CI/CD` `47872051342` `success` across TestPyPI, PyPI, GitHub Release; `release_gate.py --published` rc `0`). Check met; the item leaves with a future cycle opening.

## Wave 2: speed, CI and form

## Wave 3: new API

## Wave 4: bridges
