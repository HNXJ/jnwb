# Release checklist, 0.3.0 (CLOSED)

A tracking artifact. The release is decided by `AGENTS.md` §11 and `scripts/release_gate.py`; this file
tracks them. Scope: `0.3.0` (`vFLIP-GI` and `jnwb.rf` integration); rulings: `artifacts/rulings/2026-12-11.md`,
`artifacts/rulings/2026-12-12.md`, and `artifacts/rulings/standing.md`.
The `0.2.21` checklist is `artifacts/archive/0.2.21/release_checklist.md`.

Current (2026-12-12): `0.3.0` CLOSED and published at `9a9e28338fd8f5762d6aa76c8d79eb6138848ff6` (`artifacts/evidence/0.3.0/release_receipt_0.3.0.md`). `origin/main == origin/dev == refs/tags/v0.3.0` at release; `_temp_vflip_gi` archived and deleted. Publication programme (*JNWB: A Python Toolbox for Reproducible and Agent-Assisted Electrophysiological Analysis*) active on `jnwb==0.3.0` baseline; nonessential `0.4.0` feature development deferred.

## 1. RC target

| Field | Value |
|---|---|
| Target | `9a9e28338fd8f5762d6aa76c8d79eb6138848ff6` (`v0.3.0`, `origin/main` at release) |
| Scope | `vFLIP-GI` and receptive-field mapping (`jnwb.rf` + `jnwb.vis.plot_rf_map`) integration and scientific qualification across Python `3.12..3.15` |
| Acceptance | `AGENTS.md` §11 (`artifacts/rulings/standing.md`) and A1 to A6 below |
| Excluded | Nonessential `0.4.0` feature development; breaking API removals (`30-01`) |
| Owner-gated | `0.3.0` Wave D release authorization (`9a9e2833`), Stage 10 manuscript methodological lock, Stage 15 manuscript submission |

## 2. Required gates

| # | Gate | Requirements | State |
|---|---|---|---|
| A1 | Open stack empty | `artifacts/open_stack.md` empty; `tests/test_release_requires_an_empty_open_stack.py` | PASS (`0` open rows) |
| A2 | Suite & CI green | `jnwb_suite.sh` `0` failed, `0` xfailed at RC SHA; remote `CI/CD` on `main` and tag `v0.3.0` green | PASS (`9a9e2833` `main` `CI/CD` `48900237694`, `dashboard` `48900237695`, tag `v0.3.0` `48905218758` all green) |
| A3 | Docs & form | `harness_gate.py` 22/22; `docs_build.py` strict passes; `tests/test_examples.py` passes | PASS (`22/22`, strict MkDocs PASS) |
| A4 | Code complexity | `ruff check --select C901 jnwb/` passes (`max-complexity = 25`) | PASS (`All checks passed!`) |
| A5 | `scripts/release_gate.py` | Clean-clone `release_gate.py --published` passes | PASS (`12,088 passed, 107 skipped, 0 failed, 0 xfailed, 36 subtests passed`; `JNWB_SKIP_CI_CHECK=1` for STEP 0e due to `select_run_for_commit` defect, subsequently repaired at `3523ff43`) |
| A6 | Independent closure pass | Non-writer closure critic returns `ACCEPT`; receipt `artifacts/evidence/0.3.0/release_receipt_0.3.0.md` committed | PASS (`ACCEPT` at `9a9e2833`) |
