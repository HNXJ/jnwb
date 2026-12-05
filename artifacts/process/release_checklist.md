# Release checklist, 0.2.19

A tracking artifact. The release is decided by `AGENTS.md` §11 and `scripts/release_gate.py`; this file
tracks them. Scope: the 0.2.19 row of `artifacts/process/release_plan.json`; item text and Checks:
`artifacts/todo_stack.md`; rulings: `artifacts/rulings/2026-12-04.md` and `artifacts/rulings/standing.md`;
owner decisions: `artifacts/process/wave_b_decisions_0.2.19.md`. The 0.2.18 checklist is
`artifacts/archive/0.2.18/release_checklist.md`. Update a row in the commit that changes it.

Current (2026-12-04): 0.2.18 released (tag `v0.2.18` at `aac3114a`); `main` is `aac3114a`. 0.2.19 opened
widened by Hamm's directive and the opening audit (`artifacts/evidence/0.2.19/audit_0.2.19.md`). Wave-B
decisions W1 to W34 are asked (W25 and W27 resolved as C9 and C10); wave 1 needs W29 for two frozen functions
in 18-17, W31 for 19-06, and W33 and W34 for two findings of 19-04. The four-clone audit is in 19-02. The open
stack is empty.

## 1. RC target

| Field | Value |
|---|---|
| Target | The RC SHA is the `dev` commit that declares 0.2.19 and carries the closing block row, with every 0.2.19 item closed or carrying `release-step-0.2.19`. A1 to A4 and A6 evaluate it; the closure receipt follows in one commit naming it; Hamm authorizes that commit's exact SHA for `main` |
| Scope | The 0.2.19 row of `release_plan.json`: four waves (defects; speed, CI and form; new API; bridges), sized by W1 |
| Acceptance | `AGENTS.md` §11 (full text `artifacts/rulings/standing.md`); A1 to A6 below, each with a receipt at the SHA it names |
| Excluded | Every roadmap row marked `deferred-0.2.20` or later (18-14, 18-15, 19-35 to 19-37 among them); work W1 moves out; Windows (dropped from CI 2026-11-28); JAX Metal (declared unverified) |
| Owner-gated | The wave-B rulings (19-01); 12-21's closure call; the main-checkout fast-forward (19-02); the version bump and CHANGELOG assembly (`AUTONOMY: none`); the `main` push, per SHA; tags; TestPyPI and PyPI; GitHub release; any external send; a scope change |

## 2. Required gates: all-or-nothing, receipts bind to the SHA they name

| # | Gate | Requirements (all) | State |
|---|---|---|---|
| A1 | The open stack holds no row | `artifacts/open_stack.md` empty; `tests/test_release_requires_an_empty_open_stack.py` | pending at the RC SHA |
| A2 | Suite green and skips classified at the RC; CI green on the `main` push | `jnwb_suite.sh` 0 failed at the RC SHA (stamp written); a `-rs` run whose every skip is in §3; every `CI/CD` run on the `main` push completed and succeeded, read before the tag | pending |
| A3 | Documentation low-verbosity and consistently formed | `harness_gate.py` 22 of 22; `docs_build.py` strict passes; docs-form tests pass; the §11 verbosity review | pending |
| A4 | Code low-complexity | `ruff check --select C901 jnwb/` passes at the `max-complexity` in `pyproject.toml` (40 now; 25 after 19-13) | pending |
| A5 | `scripts/release_gate.py` passes | before the `main` push: `check_release_readiness(root, head)` and `JNWB_SKIP_CI_CHECK=1 PYTHONPATH=<clone> python scripts/release_gate.py` in a clean clone; after CI on the `main` push and before the tag: the same run with no CI skip | pending |
| A6 | Independent closure pass finds no new blocker | Neon (agy `gemini-4-neon-high`, read mode) on the RC SHA, each advertised scientific claim checked against the deferred rows; receipt `artifacts/process/blocker_fixpoint_receipt.md` changed in exactly one commit (`RECEIPT_MAY_FOLLOW`) | pending; the receipt names the 0.2.18 candidate |

## 3. Skipped tests against required coverage

Baseline: the 0.2.18 classification at `55a09f98` (`artifacts/archive/0.2.18/release_checklist.md` §3: 105
skips in eight classes). 17-133 changes the "skips on every leg" class; the table is redone at the RC SHA from a
`-rs` run, and A2 passes only when every required-coverage skip passes where it names.

## 4. Execution plan

| Order | Step | Owner | Blocked by | Next action |
|---|---|---|---|---|
| 1 | Wave-B rulings (19-01), the 12-21 call and the main-checkout fast-forward (19-02) | Hamm | none | answer `artifacts/process/wave_b_decisions_0.2.19.md`; run 19-02 in Hamm's shell |
| 2 | Wave 1: 19-03 to 18-06 | agent | none (W29 for two sites of 18-17; W31 for 19-06; W33 and W34 for two findings of 19-04) | PREE+GDSS blocks, up to three lanes; full suite and push at the wave end |
| 3 | Wave 2: 19-08 to 16-12 | agent | 2; W24, W26, W29 | as step 2 |
| 4 | Wave 3: 17-130 to 17-163 | agent | 3; W9 to W23, W29, W30, W32 | as step 2 |
| 5 | Wave 4: 19-31 to 19-34 | agent | 4; W2 to W8, W21 | as step 2 |
| 6 | Version commit, release records, RC | agent | 5; Hamm authorizes the release step | as 0.2.18 steps 4 and 5 |
| 7 | A1 to A6 at the RC; receipt; A5 | agent | 6 | as 0.2.18 steps 6 and 7 |
| 8 | `main` push, CI, tag, publication | Hamm | 7 | per SHA; `release_gate.py --published` after the tag |

Stop and report when a gate fails for a reason no step covers, two repair attempts fail, a surprising number
appears, or only owner-blocked steps remain.

## 5. Risks

| Item | Evidence | Status |
|---|---|---|
| The cycle is about four times its plan row | `release_plan.json` note; W1 | W1 rules it; each wave ends at a pushed `dev`, so a cut after any wave leaves no half-done item |
| The main checkout `<main-checkout>` lags `origin/dev` and holds six stale local branches | `ORIG_HEAD.lock: Permission denied` from the agent sandbox (2026-12-04); bundles in `<branch-archive>` | 19-02, Hamm's shell |
| Frozen functions changed by speed and API items | W29; gate 19 | each re-verified before merge |
| C901 margin | max 39 (`cluster_permutation_test`) against 40 | 19-13 lowers both |
| `pandas3` CI leg is non-blocking | `.github/workflows/workflow.yml` | failures are read and recorded in the closure receipt; W26 moves its trigger |
