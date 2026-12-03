# Release checklist, 0.2.18

A tracking artifact. The release is decided by `AGENTS.md` §11 and `scripts/release_gate.py`; this file
tracks them. Scope: `artifacts/process/release_plan.json` (0.2.18 row); item text and Checks:
`artifacts/todo_stack.md`; rulings: `artifacts/rulings/2026-12-02.md`, `artifacts/rulings/2026-12-03.md` and
`artifacts/rulings/standing.md`. The 0.2.17 checklist is `artifacts/archive/0.2.17/release_checklist.md`.
Update a row in the commit that changes it.

Current (2026-12-03): `origin/dev` is `55a09f98`; the remote holds `main`, `dev` and `gh-pages` only
(`git ls-remote`, 2026-12-03). The todo stack holds 18-02 (blocked: Hamm closes issue 46) and 18-03 (blocked:
the 0.2.18 `main` push). The open stack is empty. The block is PREE on the 0.2.18 closure, with no GDSS work
unless consolidation exposes a material defect (`artifacts/rulings/2026-12-03.md`, "0.2.18 closure").

## 1. RC target

| Field | Value |
|---|---|
| Target | A commit on `dev` that declares 0.2.18, at which A1 and A3 to A6 pass and the local half of A2 (suite stamp, skip classification) holds, every 0.2.18 item closed or carrying `release-step-0.2.18`, independently verified. Hamm authorizes that exact SHA for `main`; the CI half of A2 is read on that push, before the tag |
| Scope | The 0.2.18 row of `release_plan.json`: branch convergence (done: remote heads above; 18-01 closed at `3ceb0761`); issue 46 and pull request 47 (18-02); release-gate and dashboard currency (18-03); the wave-A decisions (ruled 2026-12-02; the 0.2.18 ones landed with their `artifacts/changelog.d/` fragments; the B4 renames, 17-130, are 0.2.19); the external inputs (the isi_cv commits are lost; R2 withdrawn; 15-11 redirected to the omission CSD and MUA layer 4: `artifacts/rulings/2026-12-02.md`) |
| Acceptance | `AGENTS.md` §11 (full text `artifacts/rulings/standing.md`); A1 to A6 below, each with a receipt at the SHA it names |
| Excluded | Every roadmap row marked `deferred-0.2.19` or later, including 18-06 (0.2.19), 18-14 and 18-15 (0.2.20); 15-11 ran and keeps its preregistered `does_not` verdict (`artifacts/rulings/2026-12-03.md`); Windows (dropped from CI 2026-11-28); JAX Metal (declared unverified, standing rule §11 condition 2) |
| Owner-gated | The version bump and CHANGELOG assembly (the release step, `AUTONOMY: none`); the `main` push, per SHA; tags; TestPyPI and PyPI; GitHub release; closing issue 46; deleting the withdrawn R2 Gmail draft; any external send; a scope change |

## 2. Required gates: all-or-nothing, receipts bind to the SHA they name

| # | Gate | Requirements (all) | State |
|---|---|---|---|
| A1 | The open stack holds no row | `artifacts/open_stack.md` empty; `tests/test_release_requires_an_empty_open_stack.py` | met at `55a09f98` |
| A2 | Suite green and skips classified at the RC; CI green on the `main` push | `jnwb_suite.sh` 0 failed at the RC SHA (stamp written); a `-rs` run at the RC SHA whose every skip is in §3, each required-coverage skip passing where §3 names; every `CI/CD` run on the `main` push completed and succeeded, with PASSED lines for the CI class of §3, read before the tag (`dev` runs no remote CI, ruled 2026-11-28) | suite at `55a09f98`: 11429 passed, 104 skipped, 36 xfailed, 0 failed (stamp written); skips: §3; RC run pending |
| A3 | Documentation low-verbosity and consistently formed | `harness_gate.py` 22 of 22; `docs_build.py` strict passes; docs-form tests pass; the §11 verbosity review | `harness_gate.py` 22 of 22 at `55a09f98`; the rest pending at the RC SHA |
| A4 | Code low-complexity | `ruff check --select C901 jnwb/` passes (`max-complexity = 40`, `pyproject.toml`) | pending at the RC SHA |
| A5 | `scripts/release_gate.py` passes, STEP 0a (`check_release_readiness`) included | `PYTHONPATH=<clone> python scripts/release_gate.py` in a clean clone (without it, `jnwb` imports from the editable install, which points at the main checkout) | pending; before the release step, STEP 0a fails on the closure receipt and the unassembled changelog fragments |
| A6 | Independent closure pass finds no new blocker | Neon (agy `gemini-4-neon-high`, read mode; block roles, `artifacts/rulings/2026-12-02.md`) on the RC SHA, each advertised scientific claim checked against the deferred rows; receipt `artifacts/process/blocker_fixpoint_receipt.md` changed in exactly one commit, with only the todo stack beside it (`RECEIPT_MAY_FOLLOW`, `scripts/release_gate.py:1418`) | pending; the receipt names the 0.2.17 candidate `651206f6` |

## 3. Skipped tests against required coverage

Skip audit at `55a09f98` (local suite with `-rs`, 2026-12-03): 11428 passed, 105 skipped, 0 failed. The
stamped run at the same SHA had 104 skips; the extra one is inferred to be `tests/test_release_body_gate.py`, which
needs a GitHub remote that the audit clone lacked. A2 passes only when every required-coverage skip passes
where this table names.

| Class | n | Tests (reason) | Where it must pass | Status |
|---|---|---|---|---|
| Runs on CI | 76 | `tests/test_generated_figures_are_maintained.py` (70; Liberation Sans absent locally; CI installs it and requires the comparison, `workflow.yml:135-147,189`); `tests/test_docs_call_shapes.py`, `tests/test_skill_examples_execute.py`, `tests/test_vis.py` (4; no Chrome locally; `JNWB_REQUIRE_BROWSER: '1'`, `workflow.yml:191`); `tests/test_skills_are_findable_from_an_installed_copy.py`, `tests/test_distribution_manifest_inspection.py` (2; no `dist/` locally; the `build` job's installed-wheel leg runs the suite after `python -m build`, `workflow.yml:388,459-461`) | PASSED lines in the CI log of the `main` push | required |
| Local CUDA through torch | 12 | `test_device_denial_contract` (2), `test_pca_device_parity` (4), `test_zero_spread` (1), `test_execution_switch` (3), `test_jrsa_gpu` (2): `torch_cuda_available()` is false because no venv on this host has torch | a torch and CUDA environment on this host at the RC SHA (standing rule §11 condition 2: CPU, parallel CPU and CUDA are exercised here). 0.2.17 released with the same 12 skipped | required; blocked on D1 |
| Declared out of scope | 3 | `test_line_endings_survive_an_edit`, `test_paths`, `test_push_guard` (Windows only) | none in 0.2.18: Windows dropped 2026-11-28 | excluded (§1) |
| Skips on every leg | 11 | jax absent (3, `test_execution_switch`); torch absent (3: `test_nam`, `test_metadata`, `test_collection_order_stability`); Dryad vFLIP2 data (2, `test_vflip2_from_lfp`); omission not importable (1, `test_addressing`); one interpreter per leg (1, `test_api_md_member_types`); no `py` launcher (1, `test_release_recovery_gates`) | no leg runs them | roadmap 17-133 (deferred-0.2.19), whose ruling waits on this audit |
| Environment-held | 2 | `test_release_body_gate` (needs a GitHub remote; inferred to pass in the stamped run); `test_import_provenance:304` (it checked the copy on `sys.path` against ground truth and skipped because no second copy has the same version from a different source) | `test_release_body_gate`: the RC suite in a clone whose origin is GitHub; release-body verification after publication is STEP 0d | pending at the RC SHA |
| Vacuous by data | 1 | `test_prose_version_claims_are_live`, forward-note expiry: no forward version note exists, so the parameter set is empty | none | correct while the set is empty |

## 4. Execution plan

Each agent step: the baseline is the then-current `dev` tip; Neon reviews; full suite at the merge tip; push
through `scripts/jnwb_push.sh`. The expensive RC suite runs once, after every merge for the candidate has landed.

| Order | Step | Owner | Blocked by | Next action |
|---|---|---|---|---|
| 1 | 18-02: close issue 46 | Hamm | none | the agent then deletes 18-02 from the todo stack and the plan |
| 2 | Delete the withdrawn R2 Gmail draft | Hamm | none | none for the agent |
| 3 | D1: torch CUDA coverage | Hamm | none | rule §6 D1 |
| 4 | Authorize the in-repo release step: version 0.2.18, CHANGELOG assembly | Hamm | 1 | rule it as the ruling of 2026-11-30 did for 0.2.17 |
| 5 | Release records: `scripts/bump_version.py`, `scripts/assemble_changelog.py`, `python scripts/measure_peak_memory.py --write`, `python scripts/benchmark_import.py --write`, the figure registry `jnwb_version` and the curation calibration at 0.2.18; 18-03 relabelled `release-step-0.2.18` | agent | 4 | one commit, Neon review; its merge tip is the RC SHA |
| 6 | A1 to A4 at the RC SHA | agent | 3, 5 | `jnwb_suite.sh` (stamp), a `-rs` run diffed against §3, the CUDA class per D1, harness gate, strict docs build, docs-form tests, ruff C901 |
| 7 | A6 closure pass and receipt, then A5 | agent | 6 | receipt in one commit; `check_release_readiness(root, head)`; then `release_gate.py` in a clean clone |
| 8 | `main` push of the receipt commit | Hamm | 7 | authorize the exact SHA |
| 9 | CI and dashboard on the `main` push | agent | 8 | every `CI/CD` run success, PASSED lines for the CI class of §3; dashboard run (18-03) |
| 10 | Tag, TestPyPI, PyPI, GitHub release | Hamm | 9 | the tag workflow; then `release_gate.py --published` |

Stop and report when a gate fails for a reason no step covers, two repair attempts fail, a surprising number
appears, or only owner-blocked steps remain.

## 5. Risks

| Item | Evidence | Status |
|---|---|---|
| Six stale local branches in the main checkout `/mnt/e/repos/jnwb` (`_temp_17-103-contributing`, `_temp_17-104-fact-graph-split`, `_temp_17-143-tag-push`, `_temp_17-157-ruff-c901`, `_temp_17-158-kernel-port`, `_temp_docs-skills-cleanup`) whose tips `dev` lacks | each tip is in a verified bundle: `/mnt/f/jnwb-branch-archive/2026-12-02/`, `/mnt/f/warehouse/jnwb_branch_archive/superseded_2026-11-23.bundle`, `/mnt/f/jnwb-branch-archive/2026-12-03/_temp_17-157-ruff-c901.bundle` | delete from a shell that can write that `.git`; the agent sandbox cannot |
| The main checkout's `dev` is `ad611ea3`, 247 commits behind `origin/dev` and an ancestor of it | `git merge-base --is-ancestor`, 2026-12-03 | stale; it holds no unique work |
| C901 margin | max 39 at `a3467084`, not re-measured since | a function at 41 fails A4 |
| 17-154 suite stall | two stalls in about five runs on 2026-11-18/19, none since the faulthandler flag | a recurrence reopens 17-154 |
| `pandas3` CI leg is non-blocking | `.github/workflows/workflow.yml` | failures read and recorded, not waived |

## 6. Owner decisions

| Id | Decision | Options (first recommended) | Blocks |
|---|---|---|---|
| D1 | The 12 torch CUDA tests of §3 | 1: the agent installs `torch` from PyPI (CUDA 12 build, about 2.5 GB) into a separate venv on this host and runs them at the RC SHA; 2: declare torch CUDA paths unverified for 0.2.18, as 0.2.17 shipped them, with a roadmap row | step 6 |
