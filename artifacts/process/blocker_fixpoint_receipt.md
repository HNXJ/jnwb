# Blocker fixpoint receipt, 0.3.4 release candidate

| Field | Value |
|---|---|
| commit | `02e51f26d685ccc73543d2769b6c8cca3b0c9be5` |
| new release-blocking problems found | 0 |
| finished after the pass | none |
| ruling | `AGENTS.md` section 11, condition 3: an independent blocker-focused pass finds no new release-blocking problem; `v0.3.3` (`34239c27`), `v0.3.2` (`ef5c89fb`), `v0.3.1` (`667b5d44`), and `v0.3.0@9a9e2833` + `p5.2` Stage 10 lock preserved |
| scope | `0.3.4` RC on `dev` at `02e51f26` (auto `comodulogram(amp_bw_hz=None)` sideband sizing with Nyquist clamp and accurate 10 Hz floor-clamp warning at `edb98241`, MNE `stratify_trials_by_power` channel-name alignment, `require_positive_fs` / `resolve_n_jobs` / `signal_class` guards, 21 missing public symbols routed into `skills/`, tutorial `06_integrated_qc_pac_connectivity`, `p8.2` live provenance alignment at `ca5fb899`, all 9 calibration/vFLIP2 receipts refreshed with zero numerical drift, `figure_registry.toml` 30 entries at `dbcf74d4`, and clean-tree `peak_memory.json` at `02e51f26`). `origin/main` remains untouched at `34239c27`; `v0.3.4` remains untagged and unpublished pending Hamm's exact-SHA authorization. |

## Verification

Each row names the commit it ran against.

| Scope | Verified at | Verdict | New blockers |
|---|---|---|---|
| Independent Non-Writer Blocker-Focused Closure Review (`e4edb2b8`, read-only) on `34239c27..02e51f26` | `02e51f26` | `ACCEPT` | 0 |
| Full jnwb suite (`scripts/jnwb_suite.sh` with `JNWB_WORKERS=6`, `JNWB_FIGURE_FONT_DIR=/usr/share/fonts/truetype/liberation`, shared `suite_lock.py` lease, stamp written, retained log `/home/hamm/.cache/claude-tmp/rc_034_cand_suite.log`): `12024 passed, 34 skipped, 2181 warnings, 0 failed, 36 subtests passed` (`531.63 s`) | `02e51f26` | PASS, rc 0 | 0 |
| `scripts/harness_gate.py`: `22 of 22` gates passed (`HELD 46, UNHELD 0`) | `02e51f26` | PASS, rc 0 | 0 |
| `scripts/docs_build.py` (strict MkDocs, `1.31 s`) | `02e51f26` | PASS, rc 0 | 0 |
| Manuscript parity (`verify_p7_parity.py`: `24/24 PASSED`, `verify_p8_parity.py`: `71/71 PASSED`) | `02e51f26` | PASS, rc 0 | 0 |
| Calibration, memory, figure & vFLIP2 receipts (94/94 receipt tests passed after `6c0ca862`; zero numerical drift across all 9 receipts; `figure_registry.toml` 30 entries at `0.3.4`; `peak_memory.json` `293.3 MiB <= 505.875 MiB`, `working_tree_clean: true`) | `228ec10b`..`02e51f26` | PASS | 0 |

## Receipts and records bound to the candidate

- `artifacts/manuscript/results/p8_0_replications.json`: `R3.9` rerun under `0.3.4` (`55b1bf6c`) with `amp_bw_hz=None` (`MI=0.0664` vs `0.0658`, `q=0.0149` identical, `bandwidth_sufficient=True`); 20 frozen historical receipts preserved verbatim (`0.3.0@9a9e2833`, `post-0.3.2`, `0.3.3@34239c27`).
- `artifacts/benchmarks/calibration/pooled_laminar_contrast_0.2.18_raw.json`: refreshed at `073c86a9` (`verdict: pass`, `2349 s`, `jnwb.sha256: 7fb8306e…`, zero numerical drift).
- `artifacts/evidence/0.2.13/vflip2_recovery.json` & `vflip2_nuisance.json`: refreshed at `073c86a9` (`jnwb.sha256: 7fb8306e…`, zero numerical drift; negative results preserved: `recovery 29 of 100`, `null accepted 24 of 100`).
- 6 closure-hashed calibration receipts (`curation_calibration_0.2.14`, `vflip2_separation_0.2.14`, `vflip_aperiodic_calibration`, `vflip_calibration_0.2.4`, `vflip_gi_calibration`, `vflip_aperiodic_mechanisms`): refreshed at `228ec10b` (unaffected by `edb98241`, all 94/94 receipt tests passing).
- `artifacts/benchmarks/performance/peak_memory.json`: `control_256mib` `293.3 MiB <= 505.875 MiB`, `compute_multitaper_psd_64x8192` `129.2 MiB`, `wpli_600000` `152.2 MiB` (`working_tree_clean: true`).
- `scripts/figures/figure_registry.toml`: 30 figures recorded under `0.3.4` with Liberation Sans.
- `CHANGELOG.md`, `artifacts/archive/changelog_archive.md`, & `docs/numerical_changes.md`: `[0.3.4]` entries assembled; `[0.2.21]` archived.

## Known and recorded, not blockers

| Item | Where recorded | Status |
|---|---|---|
| vFLIP2 recovery `29/100` against `>= 90` & null `24/100` against `<= 5` | `artifacts/evidence/0.2.13/vflip2_recovery.md`, `vflip2_nuisance.md` | Preserved negative result |
| Deferred `0.3.5` item (`30-06` `p5.2`/`p8.2` Stage 13/15 owner holds) | `artifacts/todo_stack.md` | `deferred-0.3.5` (`AUTONOMY: none`); no `0.3.4` claim rests on it |

## Commit

The receipt is committed after `02e51f26` and changes only `RECEIPT_ONLY` (`RECEIPT_MAY_FOLLOW`) paths (`artifacts/process/blocker_fixpoint_receipt.md`).
