# Blocker fixpoint receipt, 0.3.5 release candidate

| Field | Value |
|---|---|
| commit | `1fdc6eb364422fd11fce22ad1036dfee1de33d95` |
| new release-blocking problems found | 0 |
| finished after the pass | none |
| ruling | `AGENTS.md` section 11, condition 3: an independent blocker-focused pass finds no new release-blocking problem; `v0.3.4` (`691c9b89`), `v0.3.3` (`34239c27`), `v0.3.2` (`ef5c89fb`), `v0.3.1` (`667b5d44`), and `v0.3.0@9a9e2833` + `p5.2` Stage 10 lock preserved |
| scope | `0.3.5` RC on `dev` at `1fdc6eb3` (records reconciliation & `0.3.2`–`0.3.4` backfill at `4c036207`, `audit_electrodes` path/`NWBFile` acceptance and empty `units_df` guard, `edges_near_events(..., include_state=False)` polarity-ambiguity diagnostics, `validate_nwb(..., max_plausible_volts=None)` `ElectricalSeries` unit-scale check, `repair_ragged_index(..., block_sizes=None, verify_amplitudes_rtol=None, ...)` guarded repair at `58b243e8`, transitive `Raises:` and `NWBFile` typing cleanup at `6467b7bb`, version bump & `[0.3.5]` `CHANGELOG.md` with `[0.3.0]` archived at `b57efb63`, all version-bound & package-hashed receipts refreshed with zero numerical drift at `331ef2a6`/`f1e30d6c`/`1fdc6eb3`, `figure_registry.toml` 30 entries at `c01a83f9`, and clean-tree `peak_memory.json` at `3a61379a`). `origin/main` remains untouched at `691c9b89`; `v0.3.5` remains untagged and unpublished pending Hamm's exact-SHA authorization. |

## Verification

Each row names the commit it ran against.

| Scope | Verified at | Verdict | New blockers |
|---|---|---|---|
| Independent Non-Writer Blocker-Focused Closure Review (`5a14b326`, read-only) on `691c9b89..3a61379a` and delta reaffirmation on `3a61379a..1fdc6eb3` | `1fdc6eb3` | `ACCEPT` | 0 |
| Full jnwb suite (`scripts/jnwb_suite.sh` with `JNWB_WORKERS=6`, `JNWB_FIGURE_FONT_DIR=/usr/share/fonts/truetype/liberation`, shared `suite_lock.py` lease, stamp written, retained log `/home/hamm/.cache/claude-tmp/rc_035_cand_suite_2.log`): `12041 passed, 34 skipped, 2264 warnings, 0 failed, 36 subtests passed` (`514.57 s`) | `1fdc6eb3` | PASS, rc 0 | 0 |
| `scripts/harness_gate.py`: `22 of 22` gates passed (`HELD 46, UNHELD 0`) | `b57efb63` | PASS, rc 0 | 0 |
| `scripts/docs_build.py` (strict MkDocs, `1.37 s`) | `b57efb63` | PASS, rc 0 | 0 |
| Calibration, fusion, memory, figure & vFLIP2 receipts (`111/111` calibration/receipt tests passed after `f1e30d6c`; `50/50` figure registry tests passed at `c01a83f9`; `19/19` `test_fusion_agreement.py` passed at `1fdc6eb3`; zero numerical drift across all refreshed receipts; `figure_registry.toml` 30 entries at `0.3.5`; `peak_memory.json` `293.4 MiB <= 505.875 MiB`, `working_tree_clean: true`) | `331ef2a6`..`1fdc6eb3` | PASS | 0 |

## Receipts and records bound to the candidate

- `artifacts/benchmarks/calibration/pooled_laminar_contrast_0.2.18_raw.json`: refreshed at `f1e30d6c` (`declared_version: "0.3.5"`, `verdict: pass`, `2379 s`, `jnwb.sha256: 92f556fb…`, zero numerical drift).
- `artifacts/evidence/0.2.13/vflip2_recovery.json` & `vflip2_nuisance.json`: refreshed at `331ef2a6` (`jnwb.sha256: 92f556fb…`, zero numerical drift; negative results preserved: `recovery 29 of 100`, `null accepted 24 of 100`).
- `artifacts/benchmarks/calibration/curation_calibration_0.2.14.{md,_raw.json}`: refreshed at `331ef2a6` (`declared_version: "0.3.5"`, `FLAGGED: none`, zero numerical drift).
- `artifacts/benchmarks/calibration/vflip2_separation_0.2.14.{md,_raw.json}`: refreshed at `1fdc6eb3` (`declared_version: "0.3.5"`, `T=22.8002`, zero numerical drift).
- `artifacts/benchmarks/performance/peak_memory.json`: `control_256mib` `293.4 MiB <= 505.875 MiB`, `compute_multitaper_psd_64x8192` `128.5 MiB`, `wpli_600000` `152.0 MiB` (`working_tree_clean: true`, `jnwb_version: "0.3.5"`).
- `scripts/figures/figure_registry.toml`: 30 figures recorded under `0.3.5` with Liberation Sans (zero figure/pixel diffs).
- `CHANGELOG.md` & `artifacts/archive/changelog_archive.md`: `[0.3.5]` entries assembled; `[0.3.0]` archived verbatim.
- `artifacts/evidence/0.3.{2,3,4}/release_receipt_*.md` & `artifacts/rulings/2026-12-21.md`: backfilled factual records and `R1`–`R9` rulings.

## Known and recorded, not blockers

| Item | Where recorded | Status |
|---|---|---|
| vFLIP2 recovery `29/100` against `>= 90` & null `24/100` against `<= 5` | `artifacts/evidence/0.2.13/vflip2_recovery.md`, `vflip2_nuisance.md` | Preserved negative result |
| Deferred `0.3.6` item (`30-06` `p8.2` Stage 13/15 owner holds) | `artifacts/todo_stack.md` | `deferred-0.3.6` (`AUTONOMY: none`); no `0.3.5` claim rests on it |

## Commit

The receipt is committed after `1fdc6eb3` and changes only `RECEIPT_ONLY` (`RECEIPT_MAY_FOLLOW`) paths (`artifacts/process/blocker_fixpoint_receipt.md`).
