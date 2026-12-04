# Release checklist, 0.2.18

A tracking artifact. The release is decided by `AGENTS.md` §11 and `scripts/release_gate.py`; this file
tracks them. Scope: the 0.2.18 row of `artifacts/process/release_plan.json`, which left the plan at `db85eac2`; item text and Checks:
`artifacts/todo_stack.md`; rulings: `artifacts/rulings/2026-12-02.md`, `artifacts/rulings/2026-12-03.md` and
`artifacts/rulings/standing.md`. The 0.2.17 checklist is `artifacts/archive/0.2.17/release_checklist.md`.
Update a row in the commit that changes it.

Current (2026-12-03): `main` and `dev` are `aac3114a`, the receipt commit for the RC `4e27afce`, pushed to `main` on Hamm's
per-SHA word ("Push aac3114a"); steps 4 and 5 ratified 2026-12-03 (`artifacts/rulings/2026-12-03.md`); `_temp_0218-rc` deleted
after `dev` held it. 0.2.18 released 2026-12-04 on Hamm's word: tag `v0.2.18` at `aac3114a`, step 10 done. 18-03 leaves with the 0.2.19 opening. The four older local clones (`_jnwb_b`, `_jnwb_plain`, `_jnwb_redclone2`, `_jnwb_temp_dev`) are kept until an audit of their unique commits and untracked files (Hamm 2026-12-04; not release-blocking). The open stack is empty. The block is PREE on the 0.2.18 closure, with no GDSS work
unless consolidation exposes a material defect (`artifacts/rulings/2026-12-03.md`, "0.2.18 closure").

## 1. RC target

| Field | Value |
|---|---|
| Target | The RC SHA is the commit that carries step 5's block row: a `dev` commit that declares 0.2.18, with every 0.2.18 item closed or carrying `release-step-0.2.18`. A1 to A4 and A6 evaluate the RC SHA. Step 7 records the closure receipt, with any todo-stack update `RECEIPT_MAY_FOLLOW` admits, in one follow-up commit naming the RC SHA; Hamm authorizes that receipt commit's exact SHA for `main`. The CI half of A2 and the full A5 run on that push, before the tag |
| Scope | The 0.2.18 row of `release_plan.json` (removed at `db85eac2`; git holds it): branch convergence (done: remote heads above; 18-01 closed at `3ceb0761`); issue 46 and pull request 47 (18-02); release-gate and dashboard currency (18-03); the wave-A decisions (ruled 2026-12-02; the 0.2.18 ones landed with their `artifacts/changelog.d/` fragments; the B4 renames, 17-130, are 0.2.19); the external inputs (the isi_cv commits are lost; R2 withdrawn; 15-11 redirected to the omission CSD and MUA layer 4: `artifacts/rulings/2026-12-02.md`) |
| Acceptance | `AGENTS.md` §11 (full text `artifacts/rulings/standing.md`); A1 to A6 below, each with a receipt at the SHA it names |
| Excluded | Every roadmap row marked `deferred-0.2.19` or later, including 18-06 (0.2.19), 18-14 and 18-15 (0.2.20); 15-11 ran and keeps its preregistered `does_not` verdict (`artifacts/rulings/2026-12-03.md`); Windows (dropped from CI 2026-11-28); JAX Metal (declared unverified, standing rule §11 condition 2) |
| Owner-gated | The version bump and CHANGELOG assembly (the release step, `AUTONOMY: none`); the `main` push, per SHA; tags; TestPyPI and PyPI; GitHub release; closing issue 46; deleting the withdrawn R2 Gmail draft; any external send; a scope change |

## 2. Required gates: all-or-nothing, receipts bind to the SHA they name

| # | Gate | Requirements (all) | State |
|---|---|---|---|
| A1 | The open stack holds no row | `artifacts/open_stack.md` empty; `tests/test_release_requires_an_empty_open_stack.py` | met at `55a09f98` |
| A2 | Suite green and skips classified at the RC; CI green on the `main` push | `jnwb_suite.sh` 0 failed at the RC SHA (stamp written); a `-rs` run at the RC SHA whose every skip is in §3, each required-coverage skip passing where §3 names; every `CI/CD` run on the `main` push completed and succeeded, read before the tag (`dev` runs no remote CI, ruled 2026-11-28) | suite at `55a09f98`: 11429 passed, 104 skipped, 36 xfailed, 0 failed (stamp written); skips: §3; RC run pending |
| A3 | Documentation low-verbosity and consistently formed | `harness_gate.py` 22 of 22; `docs_build.py` strict passes; docs-form tests pass; the §11 verbosity review | `harness_gate.py` 22 of 22 at `55a09f98`; the rest pending at the RC SHA |
| A4 | Code low-complexity | `ruff check --select C901 jnwb/` passes (`max-complexity = 40`, `pyproject.toml`) | pending at the RC SHA |
| A5 | `scripts/release_gate.py` passes | before the `main` push: `check_release_readiness(root, head)` (STEP 0a) and `JNWB_SKIP_CI_CHECK=1 PYTHONPATH=<clone> python scripts/release_gate.py` in a clean clone, STEP 0e recorded as skipped; after CI on the `main` push and before the tag: the same run with no CI skip. `PYTHONPATH` names the clone because `jnwb` otherwise imports from the editable install, which points at the main checkout | pending; STEP 0a fails on the closure receipt until step 7 |
| A6 | Independent closure pass finds no new blocker | Neon (agy `gemini-4-neon-high`, read mode; block roles, `artifacts/rulings/2026-12-02.md`) on the RC SHA, each advertised scientific claim checked against the deferred rows; receipt `artifacts/process/blocker_fixpoint_receipt.md` changed in exactly one commit, with only the todo stack beside it (`RECEIPT_MAY_FOLLOW`, `scripts/release_gate.py:1418`) | pending; the receipt names the 0.2.17 candidate `651206f6` |

## 3. Skipped tests against required coverage

Skip audit at `55a09f98` (local suite with `-rs`, 2026-12-03): 11428 passed, 105 skipped, 0 failed. The
stamped run at the same SHA had 104 skips; the extra one is inferred to be `tests/test_release_body_gate.py`, which
needs a GitHub remote that the audit clone lacked. A2 passes only when every required-coverage skip passes
where this table names.

| Class | n | Tests (reason) | Where it must pass | Status |
|---|---|---|---|---|
| Runs on CI, `test` job | 74 | `tests/test_generated_figures_are_maintained.py` (70; Liberation Sans absent locally; CI installs it and requires the comparison on the `figures: compared` leg, `workflow.yml:102-105,135-147,189`); `tests/test_docs_call_shapes.py`, `tests/test_skill_examples_execute.py`, `tests/test_vis.py` (4; no Chrome locally; `JNWB_REQUIRE_BROWSER: '1'`, `workflow.yml:191`) | PASSED lines in the `main` push log (`scripts/ci_pytest.py:32` runs `pytest -v`) | required |
| Runs on CI, `build` job | 2 | `tests/test_skills_are_findable_from_an_installed_copy.py`, `tests/test_distribution_manifest_inspection.py` (no `dist/` locally; the installed-wheel leg runs the suite after `python -m build`, `workflow.yml:388,459-461`, with `-q`) | the `build` job's 0-failed summary on the `main` push, and a local `python -m build` then `pytest -v` of the two at the RC SHA | required |
| CuPy CUDA, gate repaired | 2 | `test_device_denial_contract` (2): the tests count `cupy.asarray` calls but gated on `torch_cuda_available()`; the gate now asks `cupy_available()`, and both pass on this host's RTX A4000 (24 of 24 in the file; skipped with `CUDA_VISIBLE_DEVICES=` empty) | the RC suite on this host | met at the repair commit |
| CUDA through torch | 10 | `test_pca_device_parity` (4) and `test_zero_spread` (1) skip on `torch_cuda_available()`; `test_execution_switch` (3) on a fresh-process torch CUDA probe, two of them also need CuPy; `test_jrsa_gpu` (2) on `_torch_cuda_is_usable()`. D1 venv `~/.venvs/jnwb-torch`: torch 2.11.0+cu128, cupy-cuda12x 14.2.0, extras `test,docs,vis,wavemap,torch` (jnwb uninstalled; source from `PYTHONPATH`); at `17c29d0e` the four files holding this class, `test_device_denial_contract` and the three torch-absent files passed (307 passed, 3 jax skips); with `CUDA_VISIBLE_DEVICES=` empty all ten skip. torch 2.15.0 from PyPI ships CUDA 13 libraries, which CuPy for CUDA 12 cannot load (12 GPU-fallback failures), so the venv takes torch from the cu128 index | the D1 venv on this host at the RC SHA (standing rule §11 condition 2: CPU, parallel CPU and CUDA are exercised here). 0.2.17 had the same total of 105 skips, so it is inferred to have released with these skipped | required at the RC SHA; environment met at `17c29d0e` |
| Declared out of scope | 3 | `test_line_endings_survive_an_edit`, `test_paths`, `test_push_guard` (Windows only) | none in 0.2.18: Windows dropped 2026-11-28 | excluded (§1) |
| Skips on every leg | 11 | jax absent (3, `test_execution_switch`); torch absent (3: `test_nam`, `test_metadata`, `test_collection_order_stability`); Dryad vFLIP2 data (2, `test_vflip2_from_lfp`); omission not importable (1, `test_addressing`); one interpreter per leg (1, `test_api_md_member_types`); no `py` launcher (1, `test_release_recovery_gates`) | no leg runs them | roadmap 17-133 (deferred-0.2.19), whose ruling waits on this audit |
| Expected skips | 2 | `test_release_body_gate`: `gh release view v<version>` finds no release before the tag, so it skips at the RC SHA; `test_import_provenance:304`: it checks the copy on `sys.path` against ground truth and skips when no second copy has the same version from a different source | `test_release_body_gate`: `release_gate.py --published` STEP 0d after step 10; `test_import_provenance`: none while no such copy exists | expected |
| Vacuous by data | 2 | `test_prose_version_claims_are_live`: forward-note expiry (no forward version note exists) and unreleased records (`SOURCE_UNRELEASED_RECORDS`, empty since the version commit `42c53866`), so both parameter sets are empty | none | correct while the set is empty |

## 4. Execution plan

Each agent step starts from the then-current `dev` tip and Neon reviews it. Steps 4 and 5 merge without a
suite run; the full suite runs once, at the RC SHA in step 6, and `scripts/jnwb_push.sh` pushes that stamp.
Step 7's receipt-only commit pushes on the same stamp.

| Order | Step | Owner | Blocked by | Next action |
|---|---|---|---|---|
| 1 | 18-02: close issue 46 | Hamm | none | done: closed 2026-12-04T00:34Z with Hamm's approved comment; 18-02 deleted from the todo stack and the plan before the RC SHA |
| 2 | D1: torch CUDA coverage | Hamm | none | ruled: option 1 (§6) |
| 3 | Authorize the in-repo release step: version 0.2.18, CHANGELOG assembly | Hamm | none | authorized 2026-12-03; steps 4 and 5, run before issue 46 closed, ratified (`artifacts/rulings/2026-12-03.md`, "Release step and R2 draft", "Ratification of steps 4 and 5"); the `main` push stays step 8, per SHA |
| 4 | Version commit: `scripts/bump_version.py` (it also runs `scripts/benchmark_import.py --write`), `scripts/assemble_changelog.py`, the 0.2.18 entry removed from `SOURCE_UNRELEASED_RECORDS` (`tests/test_prose_version_claims_are_live.py:114`), 18-03 relabelled `release-step-0.2.18` | agent | 3 | done in `42c53866` on `_temp_0218-rc`, held (ruling "Release step and R2 draft"); gate 14 then required the 0.2.13 archive move, `9b4e25fd` |
| 5 | Release records on the clean tree after step 4: `python scripts/measure_peak_memory.py --write`, `scripts/calibrate_vflip2_separation.py` (its raw receipt's `declared_version`, `tests/test_fusion_agreement.py:140-143`), `scripts/calibrate_pooled_laminar_contrast.py --write` (`declared_version`, `tests/test_pooled_laminar_calibration_receipt.py:51`), the curation calibration and the figure registry `jnwb_version` at 0.2.18; the vFLIP2 recovery and nuisance receipts' package digest (`vflip2_recovery.py --write --oracle-file <frozen oracle>`, `vflip2_nuisance.py --write`); the released row out of `release_plan.json`; then the block row in `artifacts/evidence/0.2.18/blocks.md` (`AGENTS.md` §3) | agent | 1, 4 | records done on `_temp_0218-rc` (`b2534c62`, `266b30ef`, `06f2114b`); the RC suite at `92d29cb6` failed 12 tests with 30 errors on the stale vFLIP2 digests and the 0.2.18 plan row, both repaired in `db85eac2` (payloads unchanged; recovery 29 of 100, null 24 of 100); Neon's A6 blocker at `de328b1c` (an overclaiming CHANGELOG line) repaired in the next commit; `scripts/bump_version.py` with the RC date if it is after 2026-12-03; the commit carrying the block row is the RC SHA |
| 6 | A1 to A4 at the RC SHA | agent | 5 | `jnwb_suite.sh` (stamp); a `-rs` run diffed against §3; the torch class in the D1 venv (§6); the two `build`-job tests locally; harness gate, strict docs build, docs-form tests, the §11 verbosity review, ruff C901 |
| 7 | A6 closure pass and receipt; A5 before the push | agent | 6 | receipt in one commit; `check_release_readiness(root, head)`; `release_gate.py` with `JNWB_SKIP_CI_CHECK=1` in a clean clone |
| 8 | `main` push of the receipt commit | Hamm | 7 | authorize the exact SHA |
| 9 | CI, dashboard and A5 on the `main` push | agent | 8 | every `CI/CD` run success; PASSED lines for the `test`-job class of §3; dashboard run (18-03); `release_gate.py` with no CI skip; done at `aac3114a`: CI/CD run 47253833511 success on every test leg and the build (installed wheel 11439 passed, 0 failed), publish jobs skipped; the figure comparison 75 passed on the 3.12, 3.15 and pandas-3 legs; dashboard run 47253833507 success, gh-pages `682d74ae` from `aac3114a`; `release_gate.py` rc 0, 0 FAIL, only STEP 0d skipped (no v0.2.18 release before the tag) |
| 10 | Tag, TestPyPI, PyPI, GitHub release | Hamm | 9 | the tag workflow; then `release_gate.py --published`; done 2026-12-04: tag `v0.2.18` at `aac3114a`, tag CI/CD run 47381929325 success on every job (TestPyPI and PyPI published and verified, GitHub release created); `release_gate.py --published` rc 0, "RELEASE GATE VERIFIED", STEP 0d PASS; a clean PyPI install passed `pip check` |
| 11 | Delete the withdrawn R2 Gmail draft (P1) | Hamm | none | done 2026-12-03 |

Stop and report when a gate fails for a reason no step covers, two repair attempts fail, a surprising number
appears, or only owner-blocked steps remain.

## 5. Risks

| Item | Evidence | Status |
|---|---|---|
| Six stale local branches in the main checkout `/mnt/e/repos/jnwb` (`_temp_17-103-contributing`, `_temp_17-104-fact-graph-split`, `_temp_17-143-tag-push`, `_temp_17-157-ruff-c901`, `_temp_17-158-kernel-port`, `_temp_docs-skills-cleanup`) whose tips `dev` lacks | each tip is in a verified bundle: `/mnt/f/jnwb-branch-archive/2026-12-02/`, `/mnt/f/warehouse/jnwb_branch_archive/superseded_2026-11-23.bundle`, `/mnt/f/jnwb-branch-archive/2026-12-03/_temp_17-157-ruff-c901.bundle` | delete from a shell that can write that `.git`; the agent sandbox cannot |
| The main checkout's `dev` is `ad611ea3`, 247 commits behind `origin/dev` and an ancestor of it | `git merge-base --is-ancestor`; `git status --short` empty (2026-12-03) | stale; no unique commits and a clean working tree |
| C901 margin | max 39 at `de328b1c` (`cluster_permutation_test`) | a function at 41 fails A4 |
| 17-154 suite stall | two stalls in about five runs on 2026-11-18/19, none since the faulthandler flag | a recurrence reopens 17-154 |
| `pandas3` CI leg is non-blocking | `.github/workflows/workflow.yml` | failures are read and recorded in the closure receipt |

## 6. Owner decisions

| Id | Decision | Ruling | Applies at |
|---|---|---|---|
| D1 | The 10 torch CUDA tests of §3 | Option 1 (`artifacts/rulings/2026-12-03.md`, D1): they run in `~/.venvs/jnwb-torch` (8.0 GB; torch from `https://download.pytorch.org/whl/cu128`) at the RC SHA | step 6 |
