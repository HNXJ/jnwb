# Release checklist, 0.2.21

A tracking artifact. The release is decided by `AGENTS.md` §11 and `scripts/release_gate.py`; this file
tracks them. Scope: the `0.2.21` row of `artifacts/process/release_plan.json`; item text and Checks:
`artifacts/todo_stack.md`; rulings: `artifacts/rulings/2026-12-10.md` and `artifacts/rulings/standing.md`.
The `0.2.20` checklist is `artifacts/archive/0.2.20/release_checklist.md`. Update a row in the commit
that changes it.

Current (2026-12-10): `0.2.21` opened on `dev` (`artifacts/rulings/2026-12-10.md`) to close every remaining `0.2.x` obligation, repair pre-freeze defects (`21-00`), expand `frozen_validated.json` with non-vacuous mutation kills (`21-01`), audit `249` exports and eliminate canonical warning noise (`21-03`), resolve all `31` strict `xfail`s + `P-171` (`21-04`), and flush/archive `0.2.x` process records (`21-06`). `v0.3.0` remains deferred.

## 1. RC target

| Field | Value |
|---|---|
| Target | The RC SHA on `dev` declaring `0.2.21` and carrying the closing block row, with every `0.2.21` item closed or carrying `release-step-0.2.21`. A1 to A6 evaluate it; Hamm authorizes the exact SHA for `main`, tag `v0.2.21`, and PyPI |
| Scope | The `0.2.21` row of `release_plan.json`: `21-00` (defect fixes), `21-01` (frozen-validated expansion), `21-03` (API audit + `0.3.0` ledger + warning/doc hygiene), `21-04` (zero unresolved xfails + `P-171`), `21-06` (archive/control-stack flush), `21-02`/`19-35..37`/`21-07` (owner close-out & release) |
| Acceptance | `AGENTS.md` §11 (`artifacts/rulings/standing.md`) and A1 to A6 below |
| Excluded | `0.3.0` items (`30-01..30-06` in `artifacts/roadmap.md`); breaking `0.3.0` removals; Windows CI (dropped 2026-11-28) |
| Owner-gated | `21-02`/`19-35..37` close-out disposition, `goal_stack.md` update, `0.2.21` version bump/`main` push/tag `v0.2.21`/PyPI/GitHub Release (`21-07`, `AUTONOMY: none`) |

## 2. Required gates

| # | Gate | Requirements | State |
|---|---|---|---|
| A1 | Open stack empty | `artifacts/open_stack.md` empty; `tests/test_release_requires_an_empty_open_stack.py` | PASS (`0` open rows) |
| A2 | Suite & CI green | `jnwb_suite.sh` `0` failed, `0` xfailed at RC SHA; remote `workflow_dispatch` on `dev` (`3.12`, `3.15`, floors, pandas 3, installed wheel) and `main` `CI/CD` green | PASS (`f0f2ff61`/`b1c07a0b` suite `0` failed; `dev` CI `48614215140`, `main` CI `48640114733`, tag CI `48646179291` all green) |
| A3 | Docs & form | `harness_gate.py` 22/22; `docs_build.py` strict passes; `tests/test_examples.py` passes | PASS (`22/22`, strict MkDocs PASS) |
| A4 | Code complexity | `ruff check --select C901 jnwb/` passes (`max-complexity = 25`) | PASS (`All checks passed!`) |
| A5 | `scripts/release_gate.py` | Clean-clone `release_gate.py` passes pre-tag and `--published` | PASS (`--published` `11970 passed, 0 failed, 0 xfailed`, 0 skipped steps) |
| A6 | Independent closure pass | Non-writer closure critic returns `ACCEPT`; receipt `artifacts/process/blocker_fixpoint_receipt.md` updated for `0.2.21` RC | PASS (`ACCEPT` at `caebaf5c` & `f0f2ff61`; `b1c07a0b` released) |
