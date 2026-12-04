# 0.2.18

Items are deleted when done, never ticked; git, `CHANGELOG.md` and the receipts hold history. 0.2.17
closed on 2026-12-02 (tag `v0.2.17`, `739f2302`; tag CI/CD run 46790150334 success, TestPyPI and PyPI
verified, `release_gate.py --published` rc 0 with STEP 0d checked). Items run in the order listed.

Plan (ruled 2026-12-02, `artifacts/rulings/2026-12-02.md`): the work the plan held for 0.2.18 to 0.2.21 divided
across 0.2.18, 0.2.19 and 0.2.20, a third each (43 units), in dependency order; `artifacts/process/release_plan.json` holds it
and the roadmap holds the 0.2.19 and 0.2.20 rows. Issue 46 and pull request 47 open the cycle; branch
convergence (`AGENTS.md` §13) outranks every item but a blocker. Every block runs PREE+GDSS (`AGENTS.md` §3).

Owner rulings asked at the opening, in one message: `artifacts/process/wave_a_decisions_0.2.18.md` (A1 to A6
scientific, B1 to B11 owner-reserved, C1 to C5 resolved by the agent); drafts of the external requests and
the issue 46 answer: `artifacts/process/external_requests_0.2.18.md`. The dashboard (B3) was re-enabled on
Hamm's word of 2026-12-02. B7 (17-155) was rewritten and B11 (17-161) added after their evidence runs on 2026-12-02.
Ruled 2026-12-02 (`artifacts/rulings/2026-12-02.md`, "Wave-A rulings"): every id as recommended, B8 option 2,
with two A6 documentation conditions; sends R1 to R4 stay Hamm's. Order: A1, A2; A3, A4, A5; B5, B6, B8, B9, B1, B7; B4, A6, B2.

## How this stack is executed

| Rule | Why |
|---|---|
| `AUTONOMY: max` unless an item says otherwise (`AGENTS.md` §12) | actor and critic sequence the work |
| One item per packet (`artifacts/agents/jnwb-developer.md`); a lane is one linked worktree (`scripts/verify_lane.py` refuses a clone) and one worker; up to three lanes at once; a lane's items run in the order listed | lanes share no file, so they merge without conflict |
| A public signature, an estimand or a skill line goes to Hamm before code, batched in one message per wave; Haiku implements a ruled signature and never chooses one | public API and skills are Hamm's |
| A packet reproduces its bullet first, writes the failing test, then the fix; a `reviewer` that did not write it verifies; the integrator commits, owns the stacks, `CHANGELOG.md` and `docs/api.md` | the actor is never the verifier |
| Wave barrier: `python scripts/harness_gate.py`, the full suite at the tip, push. `dev` runs no remote CI (ruled 2026-11-28); CI is read at the finalized candidate before PyPI (agenda 2026-11-29) | the local stamp is the `dev` gate |

Item fields: `Release`, `Role`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

### 18-03 Dashboard currency

Release: release-step-0.2.18.
Role: jnwb-developer. Skill: none. Blocked by: the 0.2.18 tag (Hamm's, checklist step 10).
Writes: `artifacts/process/release_plan.json`; `scripts/build_dashboard.py` if the build fails at the tip.
- 18-03: the released 0.2.18 row left `release_plan.json` (`db85eac2`); the dashboard run on the 0.2.18 `main` push, 47253833507, succeeded at `aac3114a` (gh-pages `682d74ae`; `data.json` names `aac3114a`). Check met; 0.2.18 released 2026-12-04 (tag `v0.2.18`, `aac3114a`; tag CI/CD run 47381929325 success; `release_gate.py --published` rc 0); the item leaves with the 0.2.19 opening.
