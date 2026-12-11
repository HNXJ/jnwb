# Blocker fixpoint receipt, 0.3.0 release candidate

| Field | Value |
|---|---|
| commit | `e4bb04d8c68218b6a935ba308d71404a3494b007` |
| new release-blocking problems found | 0 |
| finished after the pass | none |
| ruling | `AGENTS.md` section 11, condition 3: an independent blocker-focused pass finds no new release-blocking problem; G-04 (2026-10-19): each advertised scientific claim is checked against the deferred rows; `artifacts/rulings/2026-12-11.md` (`0.3.0` opening for `vFLIP-GI` and `jnwb.rf`; `30-01..30-06` deferred to `0.4.0` under the single publication plan *JNWB: Enabling Agentic Analysis of Neurodata Without Borders*) |
| scope | `0.3.0` RC on `dev` integrating gain-invariant spectrolaminar analysis (`vFLIP-GI` from `origin/_temp_vflip_gi@e6b7da42`) and receptive-field mapping (`jnwb.rf` + `jnwb.vis.plot_rf_map`) through `e4bb04d8`. `origin/main` remains untouched at `b1c07a0b`; `v0.3.0` remains untagged and unpublished. `30-00` (`release-step-0.3.0`, `AUTONOMY: none`) awaits Hamm's per-SHA `main` push / tag / PyPI authorization. |

## Verification

Each row names the commit it ran against.

| Scope | Verified at | Verdict | New blockers |
|---|---|---|---|
| Independent Non-Writer Closure Critic (`0.3.0 Release Closure Critic` `3579a6aa`, `research` subagent) | `e4bb04d8` | ACCEPT (`100/100`) | 0 |
| Full jnwb suite (`scripts/jnwb_suite.sh`, stamp written, retained log `/home/hamm/.cache/claude-tmp/jnwb_030_suite.log`): `11959 passed, 106 skipped, 0 xfailed, 36 subtests passed, 0 failed` (`265.58 s`) | `e4bb04d8` | PASS, rc 0 | 0 |
| `scripts/harness_gate.py`: `22 of 22` gates passed (`HELD 46, UNHELD 0`) | `e4bb04d8` | PASS, rc 0 | 0 |
| `scripts/docs_build.py` (strict MkDocs, `1.15 s`) & `ruff check --select C901 jnwb/` | `d0f246aa` | PASS, rc 0 | 0 |
| Calibration & receipt currency (`vflip_gi_calibration_raw.json` `n_cal=500, n_eval=500`, `pooled_laminar_contrast_0.2.18_raw.json` `verdict: pass (2570 s)`, `vflip2_separation_0.2.14` `T=22.8002`, `curation_calibration_0.2.14` `FLAGGED: none`, `vflip2_recovery`, `vflip2_nuisance`) | `d0f246aa` | PASS | 0 |

## Receipts and records bound to the candidate

- `artifacts/benchmarks/calibration/vflip_gi_calibration.md` & `vflip_gi_calibration_raw.json`: disjoint `SeedSequence` geometry-conditioned calibration (`20` geometries, `FPR 0.036–0.076`), single-band & $1/f$ segregation nulls, planted motif recovery (`med_abs_err=3.0` contacts).
- `jnwb/rf.py`, `jnwb/vis/rf.py`, `examples/tutorials/04_rf_mapping.py`, `docs/rf.md`, `docs/assets/figures/fig38_rf_map.png`: `jnwb.rf` max-T spatiotemporal FWER, scale-invariant permutation, Gauss-Newton covariance SEs, BH/BY FDR, `epoch_continuous` delegation, `percentile_interval(..., 0.95)` bootstrap CIs.
- `artifacts/process/frozen_validated.json`, `jnwb/laminar/_vflip.py`, `jnwb/laminar/_vflip2.py`, `jnwb/jrsa/__init__.py`: `115` frozen-validated primitives preserved untouched (`git diff --stat 4fb983d2..e4bb04d8` empty).
- `artifacts/process/public_surface.json`: `260` public symbols across `61` modules.
- `artifacts/benchmarks/performance/peak_memory.json`: `control_256mib` `293.6 MiB <= 505.875 MiB`.
- `artifacts/process/publication_plan.md`: canonical single publication plan (*JNWB: Enabling Agentic Analysis of Neurodata Without Borders*).
- `artifacts/evidence/0.3.0/blocks.md`: Wave A+B, Wave C, and Wave C2 PREE+GDSS block receipts.

## Known and recorded, not blockers

| Item | Where recorded | Status |
|---|---|---|
| vFLIP2 recovery `29/100` against `>= 90` & null `24/100` against `<= 5` | `docs/laminar.md`; `tests/test_vflip2_public_figures.py` | Failed acceptance, stated as a miss |
| `vflip_gi` single-band & $1/f$ segregation + `crossover_channel != layer 4` | `docs/laminar.md`; `artifacts/benchmarks/calibration/vflip_gi_calibration.md` | Documented scientific limitation |
| `evoked_csd_sink` global `SNR=0` false-accept at unadjusted `min_sink_z=3.0` | `docs/common_mistakes.md`; `artifacts/evidence/0.2.20/csd_corrections_receipt.md` | Preserved negative result |
| Deferred `0.4.0` items (`30-01..30-06`, single publication *JNWB: Enabling Agentic Analysis of Neurodata Without Borders*) | `artifacts/roadmap.md`; `artifacts/process/release_plan.json`; `artifacts/process/publication_plan.md` | `deferred-0.4.0`; no `0.3.0` claim rests on them |

## Commit

The receipt is committed after `e4bb04d8` and changes only `RECEIPT_ONLY` (`RECEIPT_MAY_FOLLOW`) paths (`artifacts/process/blocker_fixpoint_receipt.md`).
