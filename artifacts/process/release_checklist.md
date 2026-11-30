# Release checklist, 0.2.17 (path to the release candidate)

A tracking artifact. The release is decided by `AGENTS.md` §11 and `scripts/release_gate.py`; this
file tracks them and is the work plan toward the RC. Scope source: `artifacts/process/release_plan.json`;
item text and Checks: `artifacts/todo_stack.md`; rulings: `artifacts/rulings/2026-11-22.md`, `artifacts/rulings/2026-11-25.md`, `artifacts/rulings/2026-11-28.md`,
`artifacts/rulings/2026-11-29.md` and `artifacts/rulings/standing.md`. Update a row in the commit that changes it; the update log holds history.

Current (2026-11-30): the owner's ruling of 2026-11-30 releases 0.2.17 with the items deferred to 0.2.18 (`artifacts/rulings/2026-11-30.md`); the 62.5/100 score below is the 2026-11-26 value and is not recomputed here. S1 to S6 42.5 of 60 (S4 5 of 10: 17-099 closed by Hamm's ACCEPT; S5 7.5); gates A2, A3, A4 met at the SHAs their §2 cells name (as of 2026-11-26: A2 at `84a896cb`, hosted CI green, suite at `ad4e68c1`); A1 met at HEAD (2026-11-30); A5 and A6 not met until the release gate and the closure pass run at the RC SHA. Each §2 cell names its own SHA and date; the current state is in the "Pending verification" row. Open stack at 2026-11-30: empty. Its four rows (`17-144-src`, `15-11-src`, `16-12-rcpt`, `12-21-close`) left it by the ruling, each as `deferred-0.2.18`, not closed. `12-21-est` left in the repair after `da3f9be9`, and its estimand test landed at `bc0bf57a`. 100/100 is not reachable without owner or external action: 17-144 (deferred to 0.2.18; it was A1 and S6), 12-21, 15-11 and 16-12 (S6), Hamm's rulings on 17-101, 17-100 and 17-129 (S4 and S5), the R4 release step (A5), the tag and `main` (D3; all authorized by the ruling of 2026-11-30, not executed; no further approval needed), and the closure pass at the final SHA (A6). Owner decisions: section 9.

## 1. RC target

| Field | Value |
|---|---|
| Target | `0.2.17rc1`: an untagged commit on `dev` at which gates A1 to A6 pass (A2 is the local suite stamp at the tip, since `dev` runs no remote CI, ruled 2026-11-28; CI is read at the finalized candidate before PyPI), and every 0.2.17 scope item is closed or ruled out of scope, independently verified (Q2, ruled 2026-11-22). A tag (`v0.2.17rc1` publishes to TestPyPI only, `.github/workflows/workflow.yml:508,588-605,625`), a `main` merge and publication are Hamm's (D3) |
| Scope | The 0.2.17 row left `release_plan.json` at `c36ebd51`; the scope is the ruling of 2026-11-30 (`artifacts/rulings/2026-11-30.md`), with the seven items it moved to 0.2.18 listed under Excluded. The cycle-required items no scope line names: 17-147, 17-150, 17-153, 17-154, 17-157, 17-158 (in the plan's `items` since Q3, 2026-11-22; 17-147, 17-150, 17-153, 17-154, 17-157, 17-158 closed) |
| Acceptance | `AGENTS.md` §11 (full text `artifacts/rulings/standing.md`); gates A1 to A6 below, each with a receipt at the RC SHA |
| Excluded | Everything in `artifacts/roadmap.md` marked `deferred-0.2.18` or later (including 17-102, 17-151, 17-155, 17-156 moved there 2026-11-22; the seven items `15-11`, `16-12`, `12-21`, `17-144`, `17-100`, `17-101` and `17-129` were deferred to 0.2.18 by the ruling of 2026-11-30, not closed: `12-21` in `artifacts/roadmap.md`, the other six in `artifacts/todo_stack.md`); Windows, dropped from CI 2026-11-28 (goal 12 as amended by Hamm's ruling); GPU paths, which CI cannot run (declared unverified, goal 11; tiered CI is 0.2.19) |
| Owner-gated, never by an agent | version bump and CHANGELOG assembly (the release step, `AUTONOMY: none`), any push to `main`, any tag, TestPyPI or PyPI publication, GitHub release, a scope change (goal 9) |

## 2. Required gates: all-or-nothing, receipts bind to the SHA they name

| # | Gate | Pts | Requirements (all) | State |
|---|---|---|---|---|
| A1 | The open stack holds no row | 10 | `artifacts/open_stack.md` empty; `tests/test_release_requires_an_empty_open_stack.py` | met at HEAD: `artifacts/open_stack.md` is empty at 2026-11-30; its four rows left it by the ruling (`17-144-src`, `15-11-src`, `16-12-rcpt`, `12-21-close`), deferred to 0.2.18 and not closed |
| A2 | Suite green at the tip; CI green at the finalized candidate | 10 | `jnwb_suite.sh` 0 failed at the tip SHA; every `CI/CD` run at the finalized candidate (the SHA going to PyPI) completed and succeeded. `dev` runs no remote CI (ruled 2026-11-28) | met at `6554484b`: `jnwb_suite.sh` 11149 passed, 159 skipped, 36 xfailed, 0 failed, rc 0 in 527 s at `6554484b` (stamp equal to that HEAD; the run log is kept outside the repository); hosted CI at `6554484b`: push run `45893558383` and pull-request run `45893563903` completed success (public API, 2026-11-28). The suite at `ad4e68c1` (11145 passed) and CI at `84a896cb` are history. Re-run at the RC SHA. Earlier CI red and repairs (`c53c78fe`, `8d5fb637`, `68995c90`): section 8 |
| A3 | Documentation low-verbosity and consistently formed | 5 | `harness_gate.py` 22 of 22; `docs_build.py` strict passes; docs-form tests pass; the §11 verbosity review | met at `84a896cb` (re-run 2026-11-26): `harness_gate.py` 22 of 22; `docs_build.py` strict rc 0, no WARNING line (one MkDocs 2 advisory notice); `docs_form_gate.py` 12 of 12 and 104 docs and skill tests passed at `84a896cb` (re-run 2026-11-26; 124 docs tests had passed at `ad611ea3`, before `12c9fa43`). The R2 review PASS (8 non-blocking findings to roadmap 17-162, `artifacts/evidence/0.2.17/r2_documentation_review.md`) is at `a3467084`; re-run at the RC SHA |
| A4 | Code low-complexity | 5 | no function above 40 by ruff C901 (`max-complexity = 40`, `pyproject.toml`) over `jnwb/` (ruled 2026-11-22; McCabe, not a maintainability measure; distinct from the AST counter) | met at `84a896cb` (re-run 2026-11-26; at that re-run `jnwb/` had last changed at `ad611ea3`): `ruff check --select C901 jnwb/` (ruff 0.16.10) "All checks passed"; the largest-function margin (39 at `a3467084`) was not re-measured; the same step runs on the ubuntu 3.12 CI leg (`workflow.yml:175-182`, 17-157) |
| A5 | `scripts/release_gate.py` STEP 0 passes | 5 | `PYTHONPATH=<tree> python scripts/release_gate.py` (the editable install `__editable__.jnwb-0.2.16.pth` shadows the tree otherwise, and a clone then fails with `ValueError`; ruled workaround; roadmap 17-170) | STEP 0 has not run at the RC SHA. The STEP 0 row of `artifacts/process/blocker_fixpoint_receipt.md` records one completed run, at `eda7817c` (exit 1 at 0a for the open rows), and not at the RC SHA. Local `main` does not resolve in the clone; `origin/main` is `0aa220ba` |
| A6 | Independent closure pass finds no new blocker | 5 | a `reviewer` run on the RC tip, each advertised scientific claim checked against the deferred rows; receipt `artifacts/process/blocker_fixpoint_receipt.md` at that SHA | partial: the full closure pass at `88bbc699` is CLEAN; delta reviews through `4ba00985` are in the receipt; the pass at the final RC SHA (task R3) is not run |

## 3. Environments and coverage

| Environment | What runs | Gate |
|---|---|---|
| CI `test` | Ubuntu only. Minor release: Python 3.12 and 3.15 (ruling 2026-11-28; a major release runs every declared version); full history checked out (`fetch-depth: 0`, `8d5fb637`) | A2, required |
| CI `test-floors` | dependency floors, Python 3.12.0, Ubuntu 24.04 | A2, required |
| CI `test-pandas3` | pandas 3, Python 3.13, Ubuntu | non-blocking leg; failures are read, not waived silently |
| CI `build` | harness gate on a full clone, sdist and wheel, the installed-wheel test leg | A2, A3 |
| Tag runs (owner) | TestPyPI upload and verify; PyPI only for a final tag; GitHub release | release step only |
| Local Windows host | `bash scripts/jnwb_suite.sh <dir> <log> <basetemp>` (`-n 12`, `faulthandler_timeout=900`, through the machine suite lock, basetemp outside the repo); CUDA tests run here only | A2 stamp, GPU evidence |
| Local release check | `PYTHONPATH=<tree> python scripts/release_gate.py`; `python scripts/docs_build.py` | A3, A5 |

Declared not run in CI: GPU tests (no device), `tests/test_complexity_ceiling.py` (skips on legs without ruff; runs on ubuntu 3.12 since 17-157), the live-tree gate-15 test only where no tag is reachable.

## 4. Execution plan (dependency order; up to three lanes at once, reviewers included)

Every task: a linked worktree from the then-current `dev` tip (the baseline, a full SHA in the packet;
`scripts/verify_lane.py --baseline <sha>`), the item's Check from `artifacts/todo_stack.md` as acceptance, a
verifier that did not write it (a second, `jnwb-critic-sonnet`, for public-API or scientific changes),
then merge, full suite at the merge tip, push through `scripts/jnwb_push.sh` (dev: local suite stamp at HEAD, no remote CI, ruled 2026-11-28; main: CI read at the pushed SHA).
A closing condition is always: Check met, verifier ACCEPT, merged, suite green at the merge SHA, and CI green at the merge SHA where the branch is `main`.

| Order | Task | Item (row) | Role | Blocked by | Next action |
|---|---|---|---|---|---|
| 0 | Suite at the merged tip, push (`dev`: local stamp, no remote CI) | integration | integrator | none | `6554484b` was pushed (artifacts only, 2026-11-28; `origin/dev` is `91522c5b` as of 2026-11-29, see "Pending verification"); CI runs `45893558383` (push) and `45893563903` (pull_request) completed success, read through the public API 2026-11-28; if a later tip is red: logs, diagnose, repair, normal gates, no override |
| 6 | Tracked rules cite tracked roles | 17-101 (S4) | integrator | D4 | merged 22eca3d2; one live hit left (`standing.md:20`), owner-gated |
| 12 | Docs thinning remainder | 17-100 (S4) | `docs-harness` | D5 | fig14/fig18 merged `6a7baf41`; three parts kept, Check narrowing is Hamm's |
| 16 | One home per invariant | 17-99 (S4) | `jnwb-developer` | none (D2 ruled 2026-11-25) | D2 applied 2026-11-25 (S16); the spikes-and-LFP part is covered by a lexical sentence check (limits in 17-099); the four-outcomes and Python-matrix duplicates are checked under the owner's review-based equivalence decision of 2026-11-25 (residuals in 17-099 §4, explicitly non-exhaustive); closed |
| 17 | Prose against the writing style | 17-129 (S5) | `docs-harness` | D6 | Writes files merged `0621da87`; left: `skills/` and `AGENTS.md` sentences (Hamm's files), `docs/agents.md` routing-table copy |
| 18 | External ground truth | 17-144, 15-11, 12-21, 16-12 (S6) | human input | D1; 12-21 closure call (owner); 15-11 and 16-12 (external) | deferred to 0.2.18 by the ruling of 2026-11-30, not closed; D1 (2026-11-25 ruling: keep blocking) is superseded for 0.2.17 by that ruling; no agent step on 17-144 until the orchestrator replies; 15-11 waits on the Bastos code; 12-21 on its closure call (the estimand landed at `bc0bf57a`); 16-12 on the 17-144 receipts and external recomputations |
| 19 | In-repo vflip2 verification (OCMA-PREE v1, owner ruling 2026-11-29) | in-repo vflip2 part, `artifacts/rulings/2026-11-29.md` | verifier (not the writer) | none | Run `tests/test_vflip2*.py`, `tests/test_vflip_calibration_receipt.py`, `tests/test_fusion_agreement.py` and `tests/test_calibration_hash_walker.py` at the RC SHA; check the currency of the vflip2 receipts; Hamm to rule on the open questions in the 2026-11-29 ruling (`vflip2_nuisance.json` read by no test: refuted by `tests/test_vflip2_receipt_currency.py:39`; the hash walker globs only `scripts/calibrate_*.py`) |
| D7 | Ratify or revert `12c9fa43`'s skill edits (§9) | 0.2.17 | Hamm | none (ratified 2026-11-28) | done; R3 no longer waits on it |
| R1 | Refresh peak memory and import receipts | release | `jnwb-actor-haiku` | 0, 16 (6, 12, 17 and 18 are deferred to 0.2.18 by the ruling of 2026-11-30) | `scripts/measure_peak_memory.py`, `scripts/benchmark_import.py --write` |
| R3 | Closure pass and receipt | A6, A5 | `reviewer` + `jnwb-critic-sonnet` | everything above the ruling of 2026-11-30 does not defer | `blocker_fixpoint_receipt.md` at the RC SHA; then A5 |
| R4 | Release step | release | Hamm | R3, D3 | version, `scripts/assemble_changelog.py`, push to `main`, tag, TestPyPI and PyPI publication: authorized by the ruling of 2026-11-30 (`artifacts/rulings/2026-11-30.md`), not yet executed; the ruling says no further approval is needed for this path, and the step runs after the full release gate passes; with the bump, refresh the records it makes stale (as at 0.2.16 `cb781455`, `16233114`): figure registry `jnwb_version`, the curation calibration at the declared version, the released row of `release_plan.json`, the changelog archive, R1 |

Stop and report when: a gate fails for a reason no task above covers; two repair attempts fail; a
surprising number appears; a task needs a reserved action (section 1) or a ruling not in the rulings files;
or only tasks blocked on section 9 remain.

## 5. Status

| Class | Items |
|---|---|
| Verified closed (receipts in the update log) | 17-165 (required-0.2.17; reviewer ACCEPT at `cbd6a198`; suite 11105 passed and CI pass at `ad611ea3`), 17-79, 17-94, 17-95, 17-96, 17-97, 17-98, 17-103, 17-104, 17-127, 17-128, 17-142, 17-147, 17-150 (verifier ACCEPT on `7340b8bf`; merges `b83bc468`, `507e4cfb`), 17-153 (suite 11147 passed at `d918bf46`), 17-154 (update log 2026-11-22; receipts in section 8), 17-157, 17-158, 17-099 (owner decision ACCEPT 2026-11-25, review-based equivalence; §4 of the 17-099 evidence is the recorded, explicitly non-exhaustive residual list; final review ACCEPT at `0b1bd026`; suite 11145 passed at `a36bc4fb`); open rows cleared 2026-11-22 (fact cites, gate 15, push override, guard, hang moved, OCMA-5 moved) |
| Landed, item still open | 17-100 (three exceptions recorded as kept in the 2026-11-25 recommendations table, not a ruling; the Check narrowing is Hamm's), 17-101 (`memory.md` path removed at `d84577ea`; one live hit remains at `standing.md:20`; roadmap 17-138 covers local-file dependencies, not the helper by name), 17-129 (Writes files merged `0621da87`; `skills/`, `AGENTS.md` and the `docs/agents.md:82-94` copy remain, D6) |
| In a lane | none |
| Pending verification | the final candidate SHA: full suite, CI on the pushed tip (main only; dev has no remote CI, ruled 2026-11-28), A3 and A4 re-run, release-gate STEP 0, closure pass (A6). Results for the candidate are recorded in the blocker receipt (`artifacts/process/blocker_fixpoint_receipt.md`: its commit field and its Verification and Receipts tables), not in this row. The closure-reviewed tip is `da3f9be9`, a rulings commit on top of `94066119` (the commit the 2026-11-29 ruling names for push). Its jnwb, scripts, .github and pyproject.toml match `94066119`; its tests/ differ (65 insertions, 11 deletions in 3 files). Commits `bc0bf57a`, `3ae3ce5c` and `155478fd` are not ancestors of `94066119`; the ruling's Neon ACCEPT names only `bc0bf57a`. The repairs are the commits after `da3f9be9` on `_temp_rc-repairs`. `origin/dev` is `91522c5b` (`git ls-remote`, 2026-11-29; no hosted run at that SHA). Dated re-run at `84a896cb` (2026-11-26): `harness_gate.py` 22 of 22, `docs_build.py` strict rc 0, `docs_form_gate.py` 12 of 12, 104 docs and skill tests passed, `ruff check --select C901 jnwb/` clean; the last suite run is at `6554484b` (11149 passed, 159 skipped, 36 xfailed, 0 failed); the 2026-11-29 ruling records a pass at `91522c5b` (11,224 passed); its log is outside the repository and no in-repo receipt names it |
| Blocked on owner | D1 (17-144, whose open row left the stack 2026-11-30: UNKNOWN, not verified absent; Hamm sends the request, no jchat route here); D4, D5, D6 (Check or acceptance of 17-101, 17-100, 17-129; not ruled); S6 external inputs (15-11, 16-12; 12-21's closure is the owner's call); D3 (R4: authorized 2026-11-30, not executed; runs after the gate, with no further approval needed) |
| Unknown (suite stall only) | PR and push runs at `68995c90` (`45083354762`, `45083350199`) completed success, read through the public API 2026-11-28; suite stall cause (none since the dump flag; a stall in the controller or between tests would fire no dump, inferred) |

## 6. Weighted progress (60): diagnostic, not a gate (Q3, ruled 2026-11-22)

An item counts as closed only when its todo heading and its id in the plan's `items` list are gone, its
change is merged on `dev` with the suite green, and an independent reviewer accepted it. Denominators follow
the plan's `items` list; 17-102 left it on 2026-11-22 (Q3), so S4 counts four items. 17-099 closed by Hamm's ACCEPT on 2026-11-25 (`88bbc699`; its `items` entry removed at `aa5c1083`): S4 moves from 2.5 to 5 points. 17-100, 17-101 and 17-129 are not counted closed: no Hamm decision confirms their Check changes.

| # | Plan scope row | Pts | Items | Closed | Earned |
|---|---|---|---|---|---|
| S1 | The largest functions split below a stated complexity | 10 | ~~17-79~~ | 1 of 1 | 10 |
| S2 | One home per helper in jnwb, scripts and tests; dead code and unused constants removed | 10 | ~~17-94~~, ~~17-95~~, ~~17-96~~, ~~17-142~~ | 4 of 4 | 10 |
| S3 | Tests named by subject, not by the event that produced them | 10 | ~~17-97~~, ~~17-98~~ | 2 of 2 | 10 |
| S4 | Docs and examples thinned; one home per invariant | 10 | ~~17-99~~, 17-100, 17-101, ~~17-103~~ | 2 of 4 | 5 |
| S5 | Code and prose matched to the style standards; the fact graph build made faster | 10 | ~~17-104~~, ~~17-127~~, ~~17-128~~, 17-129 | 3 of 4 | 7.5 |
| S6 | Validations on external ground truth | 10 | 17-144, 15-11, 12-21, 16-12 | 0 of 4 | 0 |

## 7. Closure receipts awaiting the update log

| Item | Receipt |
|---|---|
| none | none |

## 8. Known failures, waivers and risks

| Item | Evidence | Scope | Status |
|---|---|---|---|
| CI red on `dev` at `6d831d05` (2026-11-28): push run `46192086834`, pull-request run `46192091600`; nine test legs failed (job conclusions read through the public API; the failure logs were not readable, so the failing tests are not recorded here) | runs `46192086834`, `46192091600` | all test legs | none: the predicate failed by design at that SHA; the candidate's run is recorded in the blocker receipt |
| CI red at `c53c78fe`: gate 15 found no `v*` tag in shallow test checkouts | runs 45066157361, 45066162229 | all test legs | repaired `8d5fb637`, guard test added |
| 17-154 suite stall (faulthandler dump flag) | full runs `c53c78fe` (11092 passed, 877.75 s), `8d5fb637` (11093 passed, 880.29 s), `68995c90` (11093 passed, 836.00 s); 0 failed, 0 `Timeout (`, 0 `Thread 0x`; update log 2026-11-22 | full suite | closed 2026-11-22 on verifier ACCEPT; two stalls in about five runs on 2026-11-18/19 make clean runs weak evidence against a rare stall; a recurrence reopens 17-154 |
| CI red at `8d5fb637`: explicit `git clone --local` dies on a failed cross-drive hardlink | run 45073612887 | Windows legs | repaired `68995c90`; CI green at `c52d64cb` (update log) |
| Notebook kernel lost a port race in the wheel leg | push run 45083350199 attempt 1, `ZMQError: Address already in use`; the pull-request run at the same SHA passed | `tests/test_notebooks.py`, any leg | repaired: POSIX on `ipc` (merge `7ccd4001`), Windows bind retry (merge `f2dd4b7a`, collision observed, WSL and Windows 11 passed) |
| C901 margin 1 | `ruff check --select C901 jnwb/`: max 39 at `a3467084` (not re-measured at `84a896cb`); enforced on the ubuntu 3.12 leg since 17-157 (merge 84c34d56); the policy test checks the leg condition by substring, so an `\|\|` condition would pass | A4 | watch; a function at 41 turns that leg red |
| Gate 15 matches clauses by word overlap: a deleted clause passes when another keeps its obligation word | verifier, merge `3f6f7e86` | gate 15 | repaired, merge `952cb357` (17-147 D1; the old rule as a mutant fails a test) |
| Installed jnwb 0.2.11 shadows the tree for `release_gate.py` run as a script | `ImportError: _declarations` | local A5 runs | ruled workaround `PYTHONPATH` |
| `pandas3` leg is non-blocking | `workflow.yml` | CI | failures read and recorded, not waived |
| Superseded unmerged lanes | `_temp_17-103-contributing`, `_temp_17-143-tag-push` on `origin` (items closed by other commits) | none | archived to `F:/warehouse/jnwb_branch_archive/superseded_2026-11-23.bundle` (verified), deleted from `origin` 2026-11-23 |
| Uncommitted work in `D:/repos/_wt/jnwb/17-104` | 3 tracked files modified, branch merged | 17-104 | read before any reuse; never discarded without a look |

## 9. Owner decisions

Q1 to Q6 ruled 2026-11-22 (`artifacts/rulings/2026-11-22.md`, "RC owner questions and goal mode"):
S6 stays in scope; the RC is an untagged verified `dev` SHA; the plan is reconciled and the score is
diagnostic; 17-99 waits on Hamm's fact wording; American English for new prose only; 17-104's
imports and CRLF parts dropped. Decision policy: interrupt only when an owner-reserved decision
blocks the critical path.

| Id | Pending owner decision | Blocks | Raised when |
|---|---|---|---|
| D1 | S6 inputs (17-144 commits from jaxfne; Bastos lab simulation) and who sends the requests | 0.2.18 (deferred 2026-11-30); the 0.2.17 S6 and R3 inputs no longer gate the release | Ruled 2026-11-25: 17-144 keeps blocking for 0.2.17 (superseded for 0.2.17 by the ruling of 2026-11-30); request the three commits from the orchestrator; Hamm sends the request (no jchat route here). Open: the returned commits and the Bastos code; 12-21's estimand landed at `bc0bf57a`, and its closure is the owner's call |
| D2 | The spikes-and-LFP fact-row wording for 17-99 | none | Ruled 2026-11-25: approve the S16 approach (`d84577ea` added S16); 17-099 closed by Hamm's ACCEPT (`88bbc699`); no decision pending |
| D3 | Tag, `main` merge and publication of the verified RC | R4 | R3 passes; authorized by the ruling of 2026-11-30, not executed |
| D4 | 17-101 remainder: the lock-helper dependency (roadmap 17-138 covers local-file dependencies and does not name `suite_lock.py`; vendor the helper or name the dependency; the path at `memory.md:7` was removed at `d84577ea`, not yet ruled); rewording "the scratchpad" in the corpus-access ruling (`standing.md:20`) | 17-101, S4 | Not ruled. The table "Owner rulings — D1, D2, D4, D5, D6" (2026-11-25) is labelled recommendations for confirmation; `d84577ea` treated it as rulings (its `12c9fa43` log row repeats this); reopened at `aa5c1083` |
| D5 | 17-100 Check: accept three parts as kept (the stub serving a published readthedocs URL; the inline `sys.path` guard an installed-copy test requires; the fig22/fig23 id gap), or rule a change (a redirect plugin or dashboard redirect; moving the guard by changing that test and the docs gate; renumbering figure files) | 17-100, S4 | Not ruled (same table as D4); the Check stays as written until ruled |
| D6 | 17-129 remainder: rewrite the sentences over 40 words in 8 of 12 `skills/` files and `AGENTS.md` (:105) and resolve the `docs/agents.md:82-94` copy, or narrow the Check to the Writes files | 17-129, S5 | Not ruled (same table as D4); Writes files done (merge `0621da87`); the Check stays as written until ruled |
| D7 | Six skill-line corrections an independent critic classified required-0.2.17 (findings 4, 5, 17, 23, 25, 29 of `artifacts/evidence/0.2.17/claim_swarm_findings.md`): each makes a skill line agree with the code; on `_temp_claims-skills` at `73e5dd1d`, verifier ACCEPT (each new pin red on the old line); merged at `12c9fa43` (nine files under `skills/` and `tests/`), reviewer ACCEPT; ratified by Hamm on 2026-11-28, keep `12c9fa43` (`artifacts/rulings/2026-11-28.md`) | none | ratified |

Recorded for review, not blocking: 17-153's check tests the first `path:line` cite of each B3 exception
row; a continuation cite after `;` (reason code, not the default) is exempt. The independent verifier read
all 11 continuation cites the strict form fails; each points at reason code and none is stale.

## Update log

The update log moved to `artifacts/archive/0.2.17/release_checklist_log.md` (2026-11-29).
