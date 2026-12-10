# 0.2.21 block receipts

One row per PREE or GDSS block (`AGENTS.md` §3). Committed before the suite run that admits the block's push.

| Block | Formation | Focus | Baseline -> result | Verified delta | Evidence | Failures and blockers | Stack changes | Next |
|---|---|---|---|---|---|---|---|---|
| 2026-12-10 Wave 0+1 (`21-00`) | PREE+GDSS; 3 read-only plan/code auditors + red-first direct execution + non-writer critic (`ACCEPT`) | Open `0.2.21` strengthened plan (`plan_audit_0.2.21.md`) and repair all 9 confirmed pre-freeze scientific/numerical/contract defects (`21-00`) + library/lint bugs red-first | `f598185d` -> this row's commit | Red-first confirmed on all 9 defects -> fixed & verified (`672 passed, 1 skipped` across 9 modified test files; `test_changelog_fragments.py` `21/21`; `test_build_dashboard.py` + `test_release_requires_an_empty_open_stack.py` `285/285`; `ruff C901,B028,B023,B007` clean; `harness_gate.py` `22/22`, `HELD 46, UNHELD 0`; `docs_build.py` PASS; critic `ACCEPT`) | `artifacts/rulings/2026-12-10.md`; `artifacts/evidence/0.2.21/plan_audit_0.2.21.md`; `artifacts/archive/0.2.20/release_checklist.md`; `artifacts/changelog.d/*.md`; `jnwb/**`; `tests/**` | None | `0.2.21` opened (`todo_stack.md`, `roadmap.md`, `release_plan.json`, `2026-12-10.md`); `21-00` closed | Wave 2 (`21-01` `frozen_validated.json` + isolated-clone mutation kills) |
