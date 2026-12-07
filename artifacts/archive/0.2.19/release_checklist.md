# Release checklist, 0.2.19

A tracking artifact. The release is decided by `AGENTS.md` §11 and `scripts/release_gate.py`; this file
tracks them. Scope: the 0.2.19 row of `artifacts/process/release_plan.json`; item text and Checks:
`artifacts/todo_stack.md`; rulings: `artifacts/rulings/2026-12-04.md` and `artifacts/rulings/standing.md`;
owner decisions: `artifacts/process/wave_b_decisions_0.2.19.md`. The 0.2.18 checklist is
`artifacts/archive/0.2.18/release_checklist.md`. Update a row in the commit that changes it.

Current (2026-12-07): 0.2.19 released at `40612106efa98a6b08e86e503667b5e99a5aff42` (tag `v0.2.19` on `main`, `artifacts/rulings/2026-12-07.md`). RC5 (`4df2d51e` / receipt `40612106`) passed remote `dev` `workflow_dispatch` (`47758759630`), landed on `main` under Hamm's one-time exact-SHA JN-1 exception over `main@e514598a` (`47722977441`), passed `main` `CI/CD` (`47857345594`) and `dashboard` (`47857345254`, `gh-pages@d732907f`), passed pre-tag `release_gate.py` (rc `0`), and passed tag `v0.2.19` `CI/CD` (`47872051342`: TestPyPI, PyPI, GitHub Release) and `release_gate.py --published` (rc `0`, `RELEASE GATE VERIFIED`). `12-21` closed with `S13` qualified and rebound; `19-02` main-checkout fast-forward and 8-branch cleanup completed; `16-12` deferred to `0.2.20`. The four-clone audit stays deferred-non-blocking. The open stack is empty. Transitioned to demand-driven maintenance (`0.2.20` not opened).

## 1. RC target

| Field | Value |
|---|---|
| Target | The RC SHA is the `dev` commit that declares 0.2.19 and carries the closing block row, with every 0.2.19 item closed or carrying `release-step-0.2.19`. A1 to A4 and A6 evaluate it; the closure receipt follows in one commit naming it; Hamm authorizes that commit's exact SHA for `main` |
| Scope | The 0.2.19 row of `release_plan.json`: four waves (defects; speed, CI and form; new API; bridges), sized by W1 |
| Acceptance | `AGENTS.md` §11 (full text `artifacts/rulings/standing.md`); A1 to A6 below, each with a receipt at the SHA it names |
| Excluded | Every roadmap row marked `deferred-0.2.20` or later (18-14, 18-15, 19-35 to 19-37 among them); work W1 moves out; Windows (dropped from CI 2026-11-28); JAX Metal (declared unverified) |
| Owner-gated | 12-21's closure call; the main-checkout fast-forward (19-02); the version bump and CHANGELOG assembly (`AUTONOMY: none`); the `main` push, per SHA; tags; TestPyPI and PyPI; GitHub release; any external send; a scope change |

## 2. Required gates: all-or-nothing, receipts bind to the SHA they name

| # | Gate | Requirements (all) | State |
|---|---|---|---|
| A1 | The open stack holds no row | `artifacts/open_stack.md` empty; `tests/test_release_requires_an_empty_open_stack.py` | PASS (`190 passed` at `f3795fda`; open stack empty at `40612106`) |
| A2 | Suite green and skips classified at the RC; CI green on the `main` push | `jnwb_suite.sh` 0 failed at the RC SHA (stamp written); a `-rs` run whose every skip is in §3; every `CI/CD` run on the `main` push completed and succeeded, read before the tag | PASS (`jnwb_suite.sh` `11636 passed, 104 skipped, 31 xfailed` at `4df2d51e`; `main@40612106` `CI/CD` `47857345594` `success` across 3.12, 3.15, dependency floors 3.12.0, build) |
| A3 | Documentation low-verbosity and consistently formed | `harness_gate.py` 22 of 22; `docs_build.py` strict passes; docs-form tests pass; the §11 verbosity review | PASS (`harness_gate.py` `22/22`, `docs_build.py` PASS at `4df2d51e` and `40612106`) |
| A4 | Code low-complexity | `ruff check --select C901 jnwb/` passes at the `max-complexity` in `pyproject.toml` (40 now; 25 after 19-13) | PASS (`All checks passed!` at `4df2d51e`) |
| A5 | `scripts/release_gate.py` passes | before the `main` push: `check_release_readiness(root, head)` and `JNWB_SKIP_CI_CHECK=1 PYTHONPATH=<clone> python scripts/release_gate.py` in a clean clone; after CI on the `main` push and before the tag: the same run with no CI skip | PASS (`JNWB_SKIP_CI_CHECK=1` rc `0` before push; pre-tag no-skip rc `0` at `40612106`; `--published` rc `0`, `RELEASE GATE VERIFIED`) |
| A6 | Independent closure pass finds no new blocker | Neon (agy `gemini-4-neon-high`, read mode) on the RC SHA, each advertised scientific claim checked against the deferred rows; receipt `artifacts/process/blocker_fixpoint_receipt.md` changed in exactly one commit (`RECEIPT_MAY_FOLLOW`) | ACCEPT (`f3795fda`, `9f285234`, `3883404c`, `6a786070`, `4df2d51e`; receipt `40612106`) |

## 3. Skipped tests against required coverage

Baseline: the 0.2.18 classification at `55a09f98` (`artifacts/archive/0.2.18/release_checklist.md` §3: 105
skips in eight classes). `17-133` resolves or declares every skip in the "skips on every leg" class;
the table is re-verified at the RC SHA from a `-rs` run, and A2 passes only when every required-coverage
skip passes where it names.

| Skip class (11 every-leg skips) | n | Tests | Resolution (`17-133`) |
|---|---|---|---|
| JAX CPU / Metal-on-CPU path | 3 | `tests/test_execution_switch.py` (`jax_cpu_as_metal`) | Runs on CI `ubuntu-latest` Python `3.12` leg (`JNWB_REQUIRE_JAX=1`; fails if `jax` is unimportable) |
| PyTorch optional tests | 3 | `tests/test_nam.py`, `tests/test_metadata.py`, `tests/test_collection_order_stability.py` | Runs on CI `ubuntu-latest` Python `3.12` leg (`JNWB_REQUIRE_TORCH=1`; fails if `torch` is unimportable) |
| Dryad vFLIP2 reference | 2 | `tests/test_vflip2_from_lfp.py` | Declared external-data reference (Dryad archive not shipped in repo; verified locally) |
| Sibling `omission` comparison | 1 | `tests/test_addressing.py:603` | Declared local-only (sibling repo `omission` excluded by one-way boundary B1/B2) |
| Cross-interpreter type check | 1 | `tests/test_api_md_member_types.py:490` | Declared multi-interpreter check (`test` matrix runs `test_api_md_member_types.py` on both `3.12` and `3.15`) |
| Python `py` launcher floor check | 1 | `tests/test_release_recovery_gates.py:117` | Declared Windows/launcher check (Windows CI dropped 2026-11-28; `test-floors` runs `3.12.0` directly) |

## 4. Execution plan

| Order | Step | Owner | Blocked by | Next action |
|---|---|---|---|---|
| 1 | R1–R4 rulings (`12-21` closed/`S13` qualified, `16-12` deferred to `0.2.20`, `19-02` synced, `0.2.19` RC GO) | Hamm | none | done (`artifacts/rulings/2026-12-06.md`) |
| 2 | Waves 1–4 (`19-03`..`19-34`) | agent | none | done and pushed to `origin/dev@fe8ee8ab` |
| 3 | Version commit (`0.2.19`), `CHANGELOG.md`, release records, RC | agent | 1, 2 | done (`8764b57a`..`4c9a56b3`, RC commit at this row) |
| 4 | A1 to A6 at RC–RC5; receipt; A5; remote dev CI | agent | 3 | done: `4df2d51e` / `40612106` passed A1–A6, `release_gate.py` (`JNWB_SKIP_CI_CHECK=1`), and remote `dev` `workflow_dispatch` (`47758759630` `success`) |
| 5 | `main` push, CI, tag `v0.2.19`, TestPyPI/PyPI, GitHub Release | Hamm | 4 | done 2026-12-07: `main@40612106` `CI/CD` `47857345594` `success`, `dashboard` `47857345254` `success` (`gh-pages@d732907f`), pre-tag `release_gate.py` rc `0`, tag `v0.2.19` `CI/CD` `47872051342` `success` (TestPyPI, PyPI, GitHub Release), `release_gate.py --published` rc `0`, fresh PyPI venv `pip check` + `smoke_installed.py` `0.2.19` PASS |

Stop and report when a gate fails for a reason no step covers, two repair attempts fail, a surprising number
appears, or only owner-blocked steps remain.

## 5. Risks

| Item | Evidence | Status |
|---|---|---|
| The cycle is about four times its plan row | `release_plan.json` note; W1 | W1 ruled 2026-12-04 (all four waves); each wave ends at a pushed `dev`, so a cut after any wave leaves no half-done item |
| The main checkout `<main-checkout>` lags `origin/dev` and holds six stale local branches | `ORIG_HEAD.lock: Permission denied` from the agent sandbox (2026-12-04); bundles in `<branch-archive>` | 19-02, Hamm's shell |
| Frozen functions changed by speed and API items | W29; gate 19 | each re-verified before merge |
| C901 margin | max 39 (`cluster_permutation_test`) against 40 | 19-13 lowers both |
| `pandas3` CI leg is non-blocking | `.github/workflows/workflow.yml` | failures are read and recorded in the closure receipt; W26 (ruled) moves its trigger |
