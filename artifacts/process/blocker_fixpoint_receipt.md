# Blocker fixpoint receipt, 0.3.2 release candidate

| Field | Value |
|---|---|
| commit | `a49f65b03c95381d4c832d33867a10e4dec84356` |
| new release-blocking problems found | 0 |
| finished after the pass | none |
| ruling | `AGENTS.md` section 11, condition 3: an independent blocker-focused pass finds no new release-blocking problem; `v0.3.1` (`b3b67c72`) and `v0.3.0@9a9e2833` + `p5.2` Stage 10 lock preserved |
| scope | `0.3.2` RC on `dev` at `a49f65b0` (`32-01`–`32-16` implementation closure, Batch A version/calibration/recovery receipts at `76e5b826`, Batch B clean-tree `pooled_laminar_contrast_0.2.18_raw.json` at `df1b5f42`, clean-tree `peak_memory.json` at `a49f65b0`). `origin/main` remains untouched at `b3b67c72`; `v0.3.2` remains untagged and unpublished pending Hamm's exact-SHA authorization for `a49f65b0`/head. |

## Verification

Each row names the commit it ran against.

| Scope | Verified at | Verdict | New blockers |
|---|---|---|---|
| Independent Non-Writer RC Closure Review (`claude-alt` Opus, read-only) on `f9f8b847..a49f65b0` (`186 passed, 1 skipped` in 144.6 s on 10 receipt/version test files) | `a49f65b0` | `ACCEPT` | 0 |
| Full jnwb suite (`scripts/jnwb_suite.sh` with `JNWB_WORKERS=8`, `JNWB_FIGURE_FONT_DIR=/usr/share/fonts/truetype/liberation`, stamp written, retained log `/home/hamm/.cache/claude-tmp/jnwb_v032_rc_suite.log`): `12172 passed, 34 skipped, 2296 warnings, 0 failed, 36 subtests passed` (`558.59 s`) | `a49f65b0` | PASS, rc 0 | 0 |
| `scripts/harness_gate.py`: `22 of 22` gates passed (`HELD 46, UNHELD 0`) | `a49f65b0` | PASS, rc 0 | 0 |
| `scripts/docs_build.py` (strict MkDocs, `1.48 s`) | `a49f65b0` | PASS, rc 0 | 0 |
| Calibration, memory & vFLIP2 receipts (`curation_calibration_0.2.14` `FLAGGED: none`, `vflip2_separation_0.2.14` `T=22.8002`, `vflip2_recovery`, `vflip2_nuisance`, `pooled_laminar_contrast_0.2.18_raw.json` `verdict: pass`, `peak_memory.json` `293.0 MiB <= 505.875 MiB`, `working_tree_clean: true`) | `76e5b826`..`a49f65b0` | PASS | 0 |

## Receipts and records bound to the candidate

- `artifacts/process/frozen_validated.json`: verified primitives matching `Gate 19` (`compute_population_trajectory` re-pinned `7986b2a0` at `dbca886e` with mutation killed in `artifacts/evidence/0.3.2/mutation_kills_0.3.2.md`).
- `artifacts/benchmarks/calibration/pooled_laminar_contrast_0.2.18_raw.json`, `curation_calibration_0.2.14_raw.json`, `vflip2_separation_0.2.14_raw.json`: regenerated at `0.3.2` (`jnwb` hash `08b03403`).
- `artifacts/evidence/0.2.13/vflip2_recovery.json` & `vflip2_nuisance.json`: dependency hashes bound to `0.3.2`; negative results preserved (`recovery 29 of 100`, `null accepted 24 of 100`).
- `artifacts/benchmarks/performance/peak_memory.json`: `control_256mib` `293.0 MiB <= 505.875 MiB` (`working_tree_clean: true`).
- `CHANGELOG.md` & `docs/numerical_changes.md`: `[0.3.2]` entries and deterministic result changes (`0.2.19` archived in `artifacts/archive/changelog_archive.md`).

## Known and recorded, not blockers

| Item | Where recorded | Status |
|---|---|---|
| vFLIP2 recovery `29/100` against `>= 90` & null `24/100` against `<= 5` | `artifacts/evidence/0.2.13/vflip2_recovery.md`, `vflip2_nuisance.md` | Preserved negative result |
| Deferred `0.3.3` items (`30-06` `p5.2` Stage 10/13/15 owner holds; `33-01` `P-352` `fact_stack.md` `Wave 2-4` wording sign-off) | `artifacts/todo_stack.md` | `deferred-0.3.3` (`AUTONOMY: none`); no `0.3.2` claim rests on them |
| 3 non-blocking notes from Opus RC review (`CHANGELOG.md:7` omits `0.2.19` in archive header list; `UnitAnalyzer.psth` `<2` `bootstrap_ci` not separately listed in `CHANGELOG.md`; `scripts/vflip2_physiology_receipt.py:149,151` retains `contact_spacing=` for pinned hash `bd7de2d3`) | Opus RC review `a49f65b0` | Non-blocking per `AGENTS.md` §11 |

## Commit

The receipt is committed after `a49f65b0` and changes only `RECEIPT_ONLY` (`RECEIPT_MAY_FOLLOW`) paths (`artifacts/process/blocker_fixpoint_receipt.md`).
