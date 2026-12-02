# Blocker fixpoint receipt, 0.2.17 release candidate

| Field | Value |
|---|---|
| commit | `651206f697f967deb2e8d4ad5b9126dd1fd12fb7` |
| new release-blocking problems found | 0 |
| ruling | `AGENTS.md` section 11, condition 3: an independent blocker-focused pass finds no new release-blocking problem; G-04 (2026-10-19): each advertised scientific claim is checked against the deferred rows |
| scope | The candidate is `651206f6` (main): `8aa718c7`, the receipt commit `ee1ea12f`, and the test-fixture fix `8004a2e5` merged by pull request 48 (tree `337ec3a2`, identical at `8004a2e5` and `651206f6`). The owner's ruling of 2026-11-30 (`artifacts/rulings/2026-11-30.md`) releases 0.2.17 and defers 17-144, 15-11, 16-12, 12-21, 17-100, 17-101 and 17-129 to 0.2.18, not closed. The two vFLIP2 misses (recovery 29 of 100 against at least 90; null 24 of 100 against at most 5) stay stated as misses. Owner-held items recorded in roadmap row 17-171 (the 18-of-100 conflict), the nuisance label collision (32 vs 29) and the docs/10 rng-default sentence are not blockers here. |

## Verification

Each row names the commit it ran against. Later rows are deltas on the commit before them.

| Scope | Verified at | Verdict | New blockers |
|---|---|---|---|
| Full closure pass (reviewer and `jnwb-critic-sonnet`, independent) on the candidate after the release repairs at `a7e7cb29`: the vFLIP2 receipts, the version surfaces (`bump_version.py`), the calibration receipts, the curation receipt hash, the pointer repairs, and the 18-of-100 roadmap row. Repaired in `e794ee2b`, `7f91aa6f`, `e3f9c7e4` | `a7e7cb29` | BLOCKERS, repaired | 13 (repaired) |
| Closure pass, reviewer and `jnwb-critic-sonnet`, independent: the threshold sync, the vFLIP2 receipt regeneration, the curation receipt, the platform note and the laminar sentence | `e3f9c7e4` | CLEAN | 0 |
| Neon independent review, REVISE on the checklist's D3 and R4 wording and two current-state lines; repaired in `24770273`, `314ea56b`, `b98cdd2b`, `20cf0ce2`, `8aa718c7` | `8aa718c7` | ACCEPT | 0 |
| Closure delta, reviewer: the release checklist's dependency cells and the item 17-144 length repair | `8aa718c7` | CLEAN | 0 |
| Full jnwb suite (`scripts/jnwb_suite.sh`, stamp written): 11273 passed, 105 skipped, 36 xfailed, 36 subtests passed, 0 failed | `8aa718c7` | PASS, rc 0 | 0 |
| `scripts/harness_gate.py`: 22 of 22 gates executed, every gate passes | `8aa718c7` | PASS, rc 0 | 0 |
| `scripts/docs_build.py` (strict MkDocs) | `8aa718c7` | PASS, rc 0 | 0 |
| CI at `ee1ea12f` (run 46570553714): failure; every failed job failed only `test_present_lock_runs_the_pytest_command_through_it` (bytecode left the fixture tree dirty, so no push stamp). Repaired in `8004a2e5`: the fixture repo ignores `__pycache__/` | `ee1ea12f` | BLOCKER, repaired | 1 (repaired) |
| Closure delta, reviewer, independent: `8aa718c7..651206f6` changes only this receipt and `tests/test_jnwb_suite_lock.py`; the fixture ignore hides only `__pycache__`, and the untracked-file no-stamp test still guards the stamp condition. The receipt still named `8aa718c7`, so the release gate's binding (step 0a) refused `651206f6`; re-recording the receipt in a receipt-only commit is the gate's expected follow-up | `651206f6` | CLEAN | 0 |
| Full jnwb suite (`scripts/jnwb_suite.sh`, stamp written): 11273 passed, 105 skipped, 36 xfailed, 36 subtests passed, 0 failed. Run at `8004a2e5`, whose tree `651206f6` carries unchanged; the checks that read the commit graph (harness gate, CI) ran at `651206f6` itself, rows below | `8004a2e5` | PASS, rc 0 | 0 |
| CI dispatched with `target=none` (run 46724637278): every test leg and the build succeeded | `8004a2e5` | PASS | 0 |
| `scripts/harness_gate.py`: 22 of 22 gates executed, every gate passes | `651206f6` | PASS, rc 0 | 0 |
| `scripts/docs_build.py` (strict MkDocs) | `651206f6` | PASS, rc 0 | 0 |
| CI on the `main` push (run 46737226395): every test leg and the build succeeded; publish jobs skipped | `651206f6` | PASS | 0 |

## Receipts and records bound to the candidate

- `artifacts/evidence/0.2.13/vflip2_recovery.json` and `vflip2_nuisance.json`: payloads identical to the committed records. Provenance changed only in the `jnwb` tree hash and the nuisance `recovery_sha256`. The frozen oracle `vflip2_oracle.json` is unchanged; its recomputation on this platform differs in float leaves only (max absolute 2.1e-15), recorded in `artifacts/evidence/0.2.17/vflip2_platform_note.md`.
- `artifacts/benchmarks/calibration/curation_calibration_0.2.14_raw.json` and `vflip2_separation_0.2.14_raw.json`: regenerated at 0.2.17. Only float rounding and the recorded environment moved; verdicts and flags are unchanged.
- `artifacts/benchmarks/performance/peak_memory.json` (commit `c36ebd51`, clean tree, PASS against the 505.875 MiB threshold): the platform changed from Windows to Linux.
- `artifacts/benchmarks/performance/import_profile.txt` and `import_breakdown.json`: regenerated at 0.2.17 on this platform.

## Known and recorded, not blockers

| Item | Where recorded | Status |
|---|---|---|
| vFLIP2 recovery 29 of 100 against at least 90, missed | `CHANGELOG.md` 0.2.17 "Scientific status"; `docs/laminar.md` | Failed acceptance, stated as a miss |
| Matched null 24 of 100 against at most 5, missed | same | Failed acceptance, stated as a miss |
| 18-of-100 conflict (five sites; no receipt holds 18) | `artifacts/roadmap.md` row 17-171 | Owner decision, deferred to 0.2.18 |
| Nuisance label collision (32 vs 29) | `artifacts/rulings/2026-11-30.md` | Owner-held, deferred to 0.2.18 |
| docs/10 rng-default sentence | `artifacts/rulings/2026-11-30.md` | Owner-held, deferred to 0.2.18 |
| 17-144, 15-11, 16-12, 12-21, 17-100, 17-101, 17-129 | `artifacts/todo_stack.md` (six) and `artifacts/roadmap.md` (12-21), `Release: deferred-0.2.18.` | Deferred, not closed |
| `artifacts/evidence/0.2.13/xflip_nuisance.json` estimator hash predates later xflip edits; nothing reads it | this receipt (found by the closure pass at `e3f9c7e4`) | Historical record, not a release claim |
| `artifacts/benchmarks/calibration/curation_calibration_0.2.13_raw.json` hash is stale | `artifacts/roadmap.md` row 17-102 | Historical, superseded by the 0.2.14 file |

## Commit

The receipt is committed after `651206f6` and changes only this file. That is the permitted receipt-only commit: between `651206f6` and the receipt commit no code, test or other artifact changes.
