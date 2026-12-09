# Blocker fixpoint receipt, 0.2.20 release candidate

| Field | Value |
|---|---|
| commit | `7032dc38a0d488936718565584b45c7455505bb1` |
| new release-blocking problems found | 0 |
| ruling | `AGENTS.md` section 11, condition 3: an independent blocker-focused pass finds no new release-blocking problem; G-04 (2026-10-19): each advertised scientific claim is checked against the deferred rows; `artifacts/rulings/2026-12-07.md` (R1–R10) and `artifacts/rulings/2026-12-08.md` (`18-14` Option A) |
| scope | `0.2.20` RC on `dev` (`e1bd91a9` `18-14`/`18-15`/`push_guard` -> `1cb4368b` RC1 -> `47ac3ea2` docs/changelog -> `57441cab` `release_plan`/docs/`vflip2` receipts -> `4ffc704c` curation/`vflip2_separation` -> `f8a98825` `pooled_laminar_contrast` -> `89ee5644` `vflip2_physiology`/`csd_*` -> `7032dc38` `peak_memory.json`). `origin/main` remains untouched at `40612106`; `v0.2.20` remains untagged and unpublished. `20-15` (`release-step-0.2.20`) awaits Hamm's per-SHA `main` push / tag / PyPI authorization. |

## Verification

Each row names the commit it ran against.

| Scope | Verified at | Verdict | New blockers |
|---|---|---|---|
| A6 Independent Closure Critic (`7c37ca7f`, `research` non-writer) | `7032dc38` | ACCEPT | 0 |
| Full jnwb suite (`scripts/jnwb_suite.sh`, stamp written, retained log `/home/hamm/.cache/claude-tmp/jnwb_0220_rc_suite.log`): `11771 passed, 103 skipped, 31 xfailed, 36 subtests passed, 0 failed` (`272.07 s`) | `7032dc38` | PASS, rc 0 | 0 |
| `scripts/harness_gate.py`: `22 of 22` gates passed (`HELD 46, UNHELD 0`) | `7032dc38` | PASS, rc 0 | 0 |
| `scripts/docs_build.py` (strict MkDocs, `1.13 s`) & `docs_form` tests (`test_docs_form_gate.py`, `test_documentation_form.py`) | `7032dc38` | PASS, rc 0 | 0 |
| `ruff check --select C901 jnwb/`: clean (`<= 25`) | `7032dc38` | PASS, rc 0 | 0 |
| Receipt & calibration currency (`test_curation_calibration_receipt.py`, `test_fusion_agreement.py`, `test_pooled_laminar_calibration_receipt.py`, `test_vflip2_receipt_currency.py`, `test_build_dashboard.py`, `test_prose_version_claims_are_live.py`, `test_vflip2_physiology_receipt.py`, `test_calibration_hash_walker.py`): `224 passed, 1 skipped` | `7032dc38` | PASS | 0 |
| `tests/test_push_guard.py`: `231 passed, 1 skipped` (`CD_CHAIN_1_MB` `0.33 s` total for 3 calls idle) | `e1bd91a9` / `7032dc38` | PASS | 0 |

## Receipts and records bound to the candidate

- `artifacts/benchmarks/calibration/pooled_laminar_contrast_0.2.18_raw.json` (`f8a98825`): `verdict: pass (1258 s)`.
- `artifacts/benchmarks/performance/peak_memory.json` (`7032dc38`, `working_tree_clean: true`): `control_256mib` `293.3 MiB`; all operations `110.5–221.6 MiB <= 505.875 MiB`.
- `artifacts/benchmarks/calibration/vflip2_separation_0.2.14_raw.json`, `curation_calibration_0.2.14_raw.json`, `scripts/figures/figure_registry.toml`: `T=22.8002`, `FLAGGED: none` (`2784` trials), `35` registry entries at `0.2.20`.
- `artifacts/evidence/0.2.13/vflip2_recovery.json` and `vflip2_nuisance.json` (`57441cab`): detection `100/100`, recovery `29/100`, null `24/100` (refreshed at `0.2.20` digest `97175fae...`).
- `artifacts/evidence/0.2.20/csd_corrections_receipt.md` (`89ee5644`): `18-14` Option A (`C1+C2+C3`) Family 2 recovery `0/50 -> 42/50` (`med err 50.0 um`), Family 3 `t0=15 ms` floor-bound `13/50 -> 0/50`, global `SNR=0` false-accept preserved.
- `artifacts/evidence/0.2.20/csd_muae_attribution_receipt.md` (`89ee5644`): `18-15` on `69` probes / `21` sessions / `3` subjects (primary edge `4/13 -> 0/13`, floor `11/13 -> 3/13`, preserved negative `D_cm = 1640.0 um`).
- `artifacts/evidence/0.2.20/performance_report_0.2.20.md` (`1cb4368b`): uncontended `B01–B09` (`import 74.47x`, `onset fit 34.70x`, `jrsa_rsa 28.46x`, `vflip2 14.10x`, `granger 12.83x`, `coherence 10.80x`) and Wave 9 (`SVM 7.65x`, `PSI 29.77x`, `JRSA 11.0–15.3x`, CuPy `2.60 ms` `rel_err=3.42e-07`, JAX `3.05 ms` `rel_err=3.73e-07`).

## Known and recorded, not blockers

| Item | Where recorded | Status |
|---|---|---|
| vFLIP2 recovery `29/100` against `>= 90` & null `24/100` against `<= 5` | `docs/laminar.md`; `tests/test_vflip2_public_figures.py` | Failed acceptance, stated as a miss |
| `evoked_csd_sink` global `SNR=0` false-accept at unadjusted `min_sink_z=3.0` | `docs/common_mistakes.md`; `artifacts/evidence/0.2.20/csd_corrections_receipt.md` | Preserved negative result |
| `15-11` / `18-15` residual CSD-vs-MUAe `D_cm = 1640.0 um` divergence | `artifacts/evidence/0.2.20/csd_muae_attribution_receipt.md` | Preserved negative result |
| Deferred `0.2.21` items (`19-35..37`, `21-01`, `21-02`) | `artifacts/roadmap.md`; `artifacts/process/release_plan.json` | `deferred-0.2.21`; no `0.2.20` claim rests on them |

## Commit

The receipt is committed after `7032dc38` and changes only this file: the permitted receipt-only commit (`RECEIPT_MAY_FOLLOW`).
