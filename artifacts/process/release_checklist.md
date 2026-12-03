# Release checklist, 0.2.18

A tracking artifact. The release is decided by `AGENTS.md` §11 and `scripts/release_gate.py`; this file
tracks them. Scope: `artifacts/process/release_plan.json` (0.2.18 row); item text and Checks:
`artifacts/todo_stack.md`; rulings: `artifacts/rulings/2026-12-02.md`, `artifacts/rulings/2026-12-03.md` and
`artifacts/rulings/standing.md`. The 0.2.17 checklist is `artifacts/archive/0.2.17/release_checklist.md`.
Update a row in the commit that changes it.

Current (2026-12-03): `origin/dev` is `55a09f98`; the remote holds `main`, `dev` and `gh-pages` only
(`git ls-remote`, 2026-12-03). The todo stack holds 18-02 (blocked: Hamm closes issue 46) and 18-03 (blocked:
the 0.2.18 `main` push). The open stack is empty. The 0.2.18 block is PREE with no GDSS cycle unless
consolidation exposes a material defect (`artifacts/rulings/2026-12-03.md`).

## 1. RC target

| Field | Value |
|---|---|
| Target | An untagged commit on `dev` at which A1 to A6 pass and every 0.2.18 item is closed or ruled out, independently verified. Hamm authorizes that exact SHA for `main` |
| Scope | The 0.2.18 row of `release_plan.json`: branch convergence (done: remote heads above; 18-01 closed at `3ceb0761`); issue 46 and pull request 47 (18-02); release-gate and dashboard currency (18-03); the wave-A decisions (ruled 2026-12-02; the 0.2.18 ones landed with their `artifacts/changelog.d/` fragments; the B4 renames, 17-130, are 0.2.19); the external inputs (the isi_cv commits are lost, R2 withdrawn, 15-11 moved to the roadmap: `artifacts/rulings/2026-12-02.md`) |
| Acceptance | `AGENTS.md` §11 (full text `artifacts/rulings/standing.md`); A1 to A6 below, each with a receipt at the RC SHA |
| Excluded | Every roadmap row marked `deferred-0.2.19` or later, including 18-06 (0.2.19), 18-14 and 18-15 (0.2.20); 15-11 keeps its preregistered `does_not` verdict (`artifacts/rulings/2026-12-03.md`); Windows (dropped from CI 2026-11-28); GPU paths, which CI cannot run (tiered CI is 0.2.19) |
| Owner-gated | Version bump and CHANGELOG assembly (the release step, `AUTONOMY: none`); the `main` push, per SHA; tags; TestPyPI and PyPI; GitHub release; closing issue 46; external sends (the R2 draft); a scope change |

## 2. Required gates: all-or-nothing, receipts bind to the SHA they name

| # | Gate | Requirements (all) | State |
|---|---|---|---|
| A1 | The open stack holds no row | `artifacts/open_stack.md` empty; `tests/test_release_requires_an_empty_open_stack.py` | met at `55a09f98` |
| A2 | Suite green at the tip; skips classified; CI green at the finalized candidate | `jnwb_suite.sh` 0 failed at the RC SHA; every skipped test classified in §3 with no required-coverage skip unresolved; every `CI/CD` run on the `main` push completed and succeeded (`dev` runs no remote CI, ruled 2026-11-28) | suite at `55a09f98`: 11429 passed, 104 skipped, 36 xfailed, 0 failed (stamp written); skips: §3; RC run pending |
| A3 | Documentation low-verbosity and consistently formed | `harness_gate.py` 22 of 22; `docs_build.py` strict passes; docs-form tests pass; the §11 verbosity review | `harness_gate.py` 22 of 22 at `55a09f98`; the rest pending at the RC SHA |
| A4 | Code low-complexity | `ruff check --select C901 jnwb/` passes (`max-complexity = 40`, `pyproject.toml`) | pending at the RC SHA |
| A5 | `scripts/release_gate.py` STEP 0 passes | `PYTHONPATH=<tree> python scripts/release_gate.py` in a clean clone (an editable install shadows the tree otherwise) | pending; mid-cycle it fails on the closure receipt, the changelog assembly and the state file, which the release step and A6 close |
| A6 | Independent closure pass finds no new blocker | a `reviewer` and `jnwb-critic-sonnet` on the RC SHA, each advertised scientific claim checked against the deferred rows; receipt `artifacts/process/blocker_fixpoint_receipt.md` changed in exactly one commit | pending; the receipt still names the 0.2.17 candidate `651206f6` |

## 3. Skipped tests against required coverage

Skip audit at `55a09f98` (local suite with `-rs`, 2026-12-03): 11428 passed, 105 skipped, 0 failed. The
stamped run at the same SHA had 104; the extra skip is `tests/test_release_body_gate.py`, which needs a
GitHub remote that the audit clone lacked (inferred). A skip is a test that did not run. A2 counts as passing only
when every required-coverage skip passes somewhere named here.

| Class | n | Tests (reason) | Where it must pass | Status |
|---|---|---|---|---|
| Runs on CI | 74 | 70 figure-comparison tests (Liberation Sans absent locally; `workflow.yml:135-147` installs it); 4 kaleido tests (no Chrome locally; the CI runner has Chrome, `workflow.yml:190`) | CI on the `main` push: a PASSED line in the log, not only a green job | required; read at step 5 |
| Declared out of scope | 15 | 12 CUDA or GPU (`test_device_denial_contract`, `test_pca_device_parity`, `test_zero_spread`, `test_execution_switch`, `test_jrsa_gpu`); 3 Windows only (`test_line_endings_survive_an_edit`, `test_paths`, `test_push_guard`) | none in 0.2.18: GPU paths are declared unverified, Windows dropped 2026-11-28 | excluded (§1) |
| Skips on every leg | 13 | jax absent (3, `test_execution_switch`); torch absent (3: `test_nam`, `test_metadata`, `test_collection_order_stability`); Dryad vFLIP2 data (2, `test_vflip2_from_lfp`); omission not importable (1, `test_addressing`); no sdist or `dist/` (2: `test_skills_are_findable_from_an_installed_copy`, `test_distribution_manifest_inspection`); one interpreter per leg (1, `test_api_md_member_types`); no Windows `py` launcher (1, `test_release_recovery_gates`) | no leg runs them | roadmap 17-133 (deferred-0.2.19), whose ruling waits on this audit; none guards a 0.2.18 item |
| Environment-held | 2 | `test_release_body_gate` (GitHub remote; passed in the stamped run); `test_import_provenance` (needs a second installed copy of another source) | the stamped suite; the release gate (A5) | met at `55a09f98` for the first; the second checks the identifier on the one copy present |
| Vacuous by data | 1 | `test_prose_version_claims_are_live`, forward-note expiry: no forward version note exists, so the parameter set is empty | none | correct while the set is empty |

The RC suite reruns with `-rs`. A skip at the RC SHA that this table does not list blocks A2 until it is classified.

## 4. Execution plan

Each step: the baseline is the then-current `dev` tip; a verifier that did not write the change; full suite at
the merge tip; push through `scripts/jnwb_push.sh`. The expensive RC suite runs once, after every merge for the
candidate has landed.

| Order | Step | Owner | Blocked by | Next action |
|---|---|---|---|---|
| 1 | 18-02: close issue 46 | Hamm | none | after the close, the agent deletes 18-02 from the todo stack and the plan |
| 2 | R1: refresh peak-memory and import receipts | agent | none | `scripts/measure_peak_memory.py`; `scripts/benchmark_import.py --write` |
| 3 | RC SHA fixed; A1 to A4 at it | agent | 1, 2 | full suite, harness gate, strict docs build, docs-form tests, ruff C901, skip diff against §3 |
| 4 | R3: closure pass and receipt (A6), then STEP 0 (A5) | agent | 3 | receipt in one commit; `check_release_readiness(root, head)` |
| 5 | `main` push of the RC SHA | Hamm | 4 | authorize the exact SHA |
| 6 | 18-03: dashboard run on the `main` push | agent | 5 | read the run; delete 18-03 |
| 7 | Release step: version, `scripts/assemble_changelog.py`, tag, TestPyPI, PyPI | Hamm | 5 | refresh the records the bump makes stale (figure registry `jnwb_version`, curation calibration, the released row of `release_plan.json`) |

Stop and report when a gate fails for a reason no step covers, two repair attempts fail, a surprising number
appears, or only owner-blocked steps remain.

## 5. Risks

| Item | Evidence | Status |
|---|---|---|
| Six stale local branches in the main checkout `/mnt/e/repos/jnwb` (`_temp_17-103-contributing`, `_temp_17-104-fact-graph-split`, `_temp_17-143-tag-push`, `_temp_17-157-ruff-c901`, `_temp_17-158-kernel-port`, `_temp_docs-skills-cleanup`), each one commit or two not on `dev` | each head is in a verified bundle: `/mnt/f/jnwb-branch-archive/2026-12-02/`, `/mnt/f/warehouse/jnwb_branch_archive/superseded_2026-11-23.bundle`, `/mnt/f/jnwb-branch-archive/2026-12-03/_temp_17-157-ruff-c901.bundle` | delete from a shell that can write that `.git`; the agent sandbox cannot |
| The main checkout's `dev` is `ad611ea3`, 247 commits behind `origin/dev` and an ancestor of it | `git merge-base --is-ancestor`, 2026-12-03 | stale only; it holds no unique work |
| C901 margin | max 39 at `a3467084`, not re-measured since | a function at 41 fails A4 |
| 17-154 suite stall | two stalls in about five runs on 2026-11-18/19, none since the faulthandler flag | a recurrence reopens 17-154 |
| `pandas3` CI leg is non-blocking | `.github/workflows/workflow.yml` | failures read and recorded, not waived |
