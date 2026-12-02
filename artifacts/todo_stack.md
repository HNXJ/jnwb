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

### 18-01 Content of the deleted branches

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: none. Blocked by: none (B1 ruled option 1, 2026-12-02).
Writes: `skills/jnwb/SKILL.md`.
- 18-01: the content of the eight `_temp_*` branches deleted 2026-12-02 (bundles in `/mnt/f/jnwb-branch-archive/2026-12-02/`) is on `dev` or dropped as this item listed: the precedence test through 17-166, the agent and review-skill lines and seven of the eight wording edits in the 18-01 commit of this wave. Left: the `skills/jnwb/SKILL.md:27` wording line from `_temp_docs-skills-cleanup` (438ce74e), Hamm's file. `git ls-remote --heads origin` listed `dev`, `gh-pages` and `main` on 2026-12-02. Check: that line is on `dev` as ruled, or ruled dropped.

### 18-02 Issue 46 and pull request 47

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: `jnwb-laminar`. Blocked by: none (A6, B2 and B4 ruled 2026-12-02; the ruling names both functions); posting R3 and R4 is Hamm's.
Writes: `jnwb/laminar/*.py`, `jnwb/__init__.py`, `tests/test_laminar_pooling.py`, `docs/agents.md` (Q1), `skills/jnwb-laminar/SKILL.md` routing rows, `artifacts/changelog.d/*.added.md`.
- 18-02: issue 46 (2026-11-29) asks whether `docs/agents.md` links the Bastos lab's MCP analysis agent (`vysha-exe/vFLIP-GLO`, branch `agent/analysis-mcp`), and whether two generic pieces enter jnwb: (a) resampling per-probe depth profiles onto a common grid relative to a crossover; (b) a pooled laminar contrast with within-probe shuffles and a per-probe sign test. Pull request 47 copies the agent under `contrib/` (13 files, +3026) and says not for merge: it imports the website pipeline and holds condition code (B1, B2). Check: issue 46 answered and closed; pull request 47 closed with a pointer to the answer; each admitted function has a synthetic-ground-truth test, an `api.md` entry and a routing row that `tests/test_skills_validation.py` binds.

### 18-03 Dashboard currency

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: none. Blocked by: the 0.2.18 `main` push (Hamm's).
Writes: `artifacts/process/release_plan.json`; `scripts/build_dashboard.py` if the build fails at the tip.
- 18-03: `dashboard.yml` was `disabled_manually` from after run 43462038160 (2026-11-13, 9252d0cd) until 2026-12-02, when Hamm's word re-enabled it and the manual run 46817660374 published `739f2302` (gh-pages b733e714; `data.json` names that commit). `build_dashboard.py --out <dir>` passed (rc 0, no `PYTHONPATH`) at this wave's tip after 17-170. Check: the dashboard run on the 0.2.18 `main` push succeeds at that commit.

### 17-172 Skill row for `assert_mergeable`

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: `jnwb-lfp-spectral`. Blocked by: Hamm, on fact S15 (gate 22): the routed export has no DOI method row, so the row needs `assert_mergeable` on `artifacts/evidence/0.2.14/routed_citation_exclusions.txt` or no route (B6 ruled 2026-12-02: one row; the row and the test change are written and wait on that word).
Writes: `skills/jnwb-lfp-spectral/references/spectra_and_tfr.md`.
- 17-172: `jnwb.assert_mergeable` is public (`docs/api.md:367`) and no skill routes to it. B6 was the last part of 17-161, which moved to 0.2.19; the row does not wait on it. Check: one row beside `TFRAccumulator` (merge check for two accumulator attribute dicts), bound by `tests/test_skills_validation.py`.
