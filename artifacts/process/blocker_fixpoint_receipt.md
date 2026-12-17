# Blocker fixpoint receipt, 0.3.3 release candidate

| Field | Value |
|---|---|
| commit | `65c73dba3ed195cf33568573f7b1a2d6af48484d` |
| new release-blocking problems found | 0 |
| finished after the pass | none |
| ruling | `AGENTS.md` section 11, condition 3: an independent blocker-focused pass finds no new release-blocking problem; `v0.3.2` (`ef5c89fb`), `v0.3.1` (`667b5d44`), and `v0.3.0@9a9e2833` + `p5.2` Stage 10 lock preserved |
| scope | `0.3.3` RC on `dev` at `65c73dba` (signal-agnostic PAC + Adriano B. L. Tort `ModIndex.m` port + Tort et al. 2010 replication & noisy human iEEG critique + `match_trials_by_covariates` / `stratify_trials_by_power` + universal array/experimental-design docs & skills + lazy-import RSS optimization at `0339dcae` + clean-tree `peak_memory.json` at `d45217da` + `numerical_changes.md` sync at `65c73dba`). `origin/main` remains untouched at `ef5c89fb`; `v0.3.3` remains untagged and unpublished pending Hamm's exact-SHA authorization. |

## Verification

Each row names the commit it ran against.

| Scope | Verified at | Verdict | New blockers |
|---|---|---|---|
| Independent Non-Writer Blocker-Focused Closure Review (`ba6468d6`, read-only) on `ef5c89fb..65c73dba` | `65c73dba` | `ACCEPT` | 0 |
| Full jnwb suite (`scripts/jnwb_suite.sh` with `JNWB_WORKERS=6`, `JNWB_FIGURE_FONT_DIR=/usr/share/fonts/truetype/liberation`, stamp written, retained log `/home/hamm/.cache/claude-tmp/jnwb_033_rc_suite_v2.log`): `12233 passed, 34 skipped, 2278 warnings, 0 failed, 36 subtests passed` (`835.75 s`) | `65c73dba` | PASS, rc 0 | 0 |
| `scripts/harness_gate.py`: `22 of 22` gates passed (`HELD 46, UNHELD 0`) | `65c73dba` | PASS, rc 0 | 0 |
| `scripts/docs_build.py` (strict MkDocs, `2.78 s`) | `65c73dba` | PASS, rc 0 | 0 |
| Calibration, memory, figure & vFLIP2 receipts (`curation_calibration_0.2.14` `FLAGGED: none`, `vflip2_separation_0.2.14` `T=22.8002`, `vflip2_recovery`, `vflip2_nuisance`, `pooled_laminar_contrast_0.2.18_raw.json` `verdict: pass`, `figure_registry.toml` 36 entries, `peak_memory.json` `293.4 MiB <= 505.875 MiB`, `working_tree_clean: true`) | `5cc00e23`..`d45217da` | PASS | 0 |

## Receipts and records bound to the candidate

- `artifacts/benchmarks/calibration/tort2010_replication_and_critique.md` & `tort2010_replication_raw.json`: Tort et al. (2010) synthetic replication and noisy human iEEG Condition 1 vs 2 power-confound critique (`n = 14` optimal matched pairs via `jnwb.stratify_trials_by_power`, 3.18x -> 1.25x).
- `artifacts/benchmarks/calibration/pooled_laminar_contrast_0.2.18_raw.json`, `curation_calibration_0.2.14_raw.json`, `vflip2_separation_0.2.14_raw.json`: regenerated at `0.3.3`.
- `artifacts/evidence/0.2.13/vflip2_recovery.json` & `vflip2_nuisance.json`: dependency hashes bound to `0.3.3`; negative results preserved (`recovery 29 of 100`, `null accepted 24 of 100`).
- `artifacts/benchmarks/performance/peak_memory.json`: `control_256mib` `293.4 MiB <= 505.875 MiB`, `compute_multitaper_psd_64x8192` `132.4 MiB`, `wpli_600000` `152.0 MiB` (`working_tree_clean: true`).
- `scripts/figures/figure_registry.toml`: 36 figures recorded under `0.3.3` with Liberation Sans.
- `CHANGELOG.md`, `artifacts/archive/changelog_archive.md`, & `docs/numerical_changes.md`: `[0.3.3]` entries assembled; `[0.2.20]` archived.

## Known and recorded, not blockers

| Item | Where recorded | Status |
|---|---|---|
| vFLIP2 recovery `29/100` against `>= 90` & null `24/100` against `<= 5` | `artifacts/evidence/0.2.13/vflip2_recovery.md`, `vflip2_nuisance.md` | Preserved negative result |
| Deferred `0.3.4` items (`30-06` `p5.2` Stage 10/13/15 owner holds; `33-01` `P-352` `fact_stack.md` `Wave 2-4` wording sign-off) | `artifacts/todo_stack.md` | `deferred-0.3.4` (`AUTONOMY: none`); no `0.3.3` claim rests on them |

## Commit

The receipt is committed after `65c73dba` and changes only `RECEIPT_ONLY` (`RECEIPT_MAY_FOLLOW`) paths (`artifacts/process/blocker_fixpoint_receipt.md`).
