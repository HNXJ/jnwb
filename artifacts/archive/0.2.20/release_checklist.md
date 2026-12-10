# Release checklist, 0.2.20

A tracking artifact. The release is decided by `AGENTS.md` §11 and `scripts/release_gate.py`; this file
tracks them. Scope: the `0.2.20` row of `artifacts/process/release_plan.json`; item text and Checks:
`artifacts/todo_stack.md`; rulings: `artifacts/rulings/2026-12-07.md` and `artifacts/rulings/standing.md`.
The `0.2.19` checklist is `artifacts/archive/0.2.19/release_checklist.md`. Update a row in the commit
that changes it.

Current (2026-12-09): `0.2.20` released at `4f3c0ec3c009e0c34b0468261c249a70553f227b` (tag `v0.2.20` on `main`, `artifacts/rulings/2026-12-09.md`). Wave 11 (`20-30..20-34`) resolved OXM `F1–F20`, `JNWB-033`, repo detox (`.claude/` untracked/gitignored), Gemini Neon R4 (`REVISE` `81/100` -> `R4-01..R4-15` fixed at `6808f58c` -> delta critic `ACCEPT`), and refreshed calibration/`vflip2` receipts. `4f3c0ec3` passed `dev` `workflow_dispatch` (`48388937229`), `main` `CI/CD` (`48404354643`) and `dashboard` (`48404354439`, `gh-pages@63ab3457`), tag `v0.2.20` `CI/CD` (`48412491495`: TestPyPI, PyPI, GitHub Release), `release_gate.py --published` (rc `0`, zero skipped steps, `11931 passed`, `RELEASE GATE VERIFIED`), and fresh-env PyPI install + `smoke_installed.py` (`0.2.20`). `open_stack.md` holds `0` open rows. Transitioned to demand-driven maintenance (`0.2.21` not initiated).

## 1. RC target

| Field | Value |
|---|---|
| Target | The RC1 SHA on `dev` declaring `0.2.20` and carrying the closing block row, with every `0.2.20` item closed or carrying `release-step-0.2.20`. A1 to A6 evaluate it; Hamm authorizes the exact SHA for `main`, tag `v0.2.20`, and PyPI |
| Scope | The `0.2.20` row of `release_plan.json`: Wave 1 (organization/repo form), Wave 2 (`jnwb.mne`), Wave 3 & 9 (performance CPU/CUDA/JAX), Wave 4 (`18-14` & `18-15` CSD/MUAe & cards), Wave 5 (docs & release), Wave 6–8 (efficiency, MNE/JaxFNE interop, scientific fixes & dedup) |
| Acceptance | `AGENTS.md` §11 (`artifacts/rulings/standing.md`), A1 to A6 below, and the 100-point `0.2.20` rubric |
| Excluded | Undelivered external items deferred per R8; Windows CI (dropped 2026-11-28); breaking `0.3.0` removals |
| Owner-gated | `main` push, tag `v0.2.20`, TestPyPI/PyPI publication, GitHub Release (`20-15`, `AUTONOMY: none`) |

## 2. Required gates

| # | Gate | Requirements | State |
|---|---|---|---|
| A1 | Open stack empty | `artifacts/open_stack.md` empty; `tests/test_release_requires_an_empty_open_stack.py` | PASS (`0` open rows) |
| A2 | Suite & CI green | `jnwb_suite.sh` 0 failed at RC SHA; remote `workflow_dispatch` on `dev` (`3.12`, `3.15`, floors incl. `mne==1.8`, pandas 3, installed wheel) and `main` `CI/CD` green | PASS (`jnwb_suite.sh` `11801 passed, 0 failed` at `955b7cf9`; `dev@4f3c0ec3` `workflow_dispatch` `48388937229` & `main@4f3c0ec3` `CI/CD` `48404354643` `success`) |
| A3 | Docs & form | `harness_gate.py` 22/22; `docs_build.py` strict passes; `tests/test_examples.py` passes | PASS |
| A4 | Code complexity | `ruff check --select C901 jnwb/` passes (`max-complexity = 25`) | PASS |
| A5 | `scripts/release_gate.py` | Clean-clone `release_gate.py` passes pre-tag and `--published` | PASS (`JNWB_SKIP_CI_CHECK=1` rc `0` `11930 passed` before push; `--published` rc `0` zero skipped steps `11931 passed`, `RELEASE GATE VERIFIED`) |
| A6 | Independent closure pass | Non-writer closure critic / Gemini Neon R3 & Wave 11 delta critic return `ACCEPT` (`artifacts/process/blocker_fixpoint_receipt.md`) | ACCEPT (Neon R3 `97/100`; Wave 11 delta critic `ACCEPT`) |
