# Blocker fixpoint receipt, 0.2.21 release candidate

| Field | Value |
|---|---|
| commit | `f0f2ff61fe00c2cac609ae28246d0e0a875e3aba` |
| new release-blocking problems found | 0 |
| finished after the pass | none |
| ruling | `AGENTS.md` section 11, condition 3: an independent blocker-focused pass finds no new release-blocking problem; G-04 (2026-10-19): each advertised scientific claim is checked against the deferred rows; `artifacts/rulings/2026-12-10.md` (`0.2.21` opening and `0.3.0` deferral) |
| scope | `0.2.21` strengthening and consolidation RC on `dev` (`21-00`, `21-01`, `21-03`, `21-04`, `21-06`, and `21-07` RC preparation through `f0f2ff61`). `origin/main` remains untouched at `4f3c0ec3`; `v0.2.21` remains untagged and unpublished. `21-02`, `19-35`, `19-36`, `19-37`, and `21-07` (`release-step-0.2.21`, `AUTONOMY: none`) await Hamm's per-SHA `main` push / tag / PyPI authorization. |

## Verification

Each row names the commit it ran against.

| Scope | Verified at | Verdict | New blockers |
|---|---|---|---|
| Independent Non-Writer Closure Critic (`0.2.21 Closure Critic` at `caebaf5c`, `0.2.21 Final Delta Closure Critic` at `f0f2ff61`, `research` subagents) | `f0f2ff61` | ACCEPT | 0 |
| Full jnwb suite (`scripts/jnwb_suite.sh`, stamp written, retained log `/home/hamm/.cache/claude-tmp/suite_w5_rc3.log`): `11840 passed, 104 skipped, 0 xfailed, 36 subtests passed, 0 failed` (`281.90 s`) | `f0f2ff61` | PASS, rc 0 | 0 |
| `scripts/harness_gate.py`: `22 of 22` gates passed (`HELD 46, UNHELD 0`) | `f0f2ff61` | PASS, rc 0 | 0 |
| `scripts/docs_build.py` (strict MkDocs, `1.11 s`) & `ruff check --select C901 jnwb/` | `caebaf5c` | PASS, rc 0 | 0 |
| Calibration & receipt currency (`pooled_laminar_contrast_0.2.18_raw.json` `verdict: pass (2091 s)`, `vflip2_separation_0.2.14`, `curation_calibration_0.2.14` `FLAGGED: none`, `vflip2_recovery`, `vflip2_nuisance`) | `caebaf5c` | PASS | 0 |

## Receipts and records bound to the candidate

- `artifacts/evidence/0.2.21/plan_audit_0.2.21.md`: pre-execution critical audit and 9 pre-freeze scientific/contract fixes (`6244e7e0`).
- `artifacts/evidence/0.2.21/mutation_kills_21_01.md` & `artifacts/process/frozen_validated.json`: `29/29` isolated-clone semantic mutant kills (`0` survived); frozen-validated coverage expanded `26 -> 55` primitives (`97a39aaf`).
- `artifacts/process/v0_3_0_candidates.md`: `249/249` `jnwb.__all__` exports classified; `scripts/smoke_installed.py` and 15 non-deprecation test modules clean under `-W error::DeprecationWarning -W error::FutureWarning` (`be3a59bc`).
- `tests/test_figure_form.py`, `tests/test_skill_decline_behaviour.py`, `scripts/mutation_harness.py`: `22` stacked `4.2 in` figures, `3` QC-verdict regex fixes, `P-171` retired (`known_gaps=()`), non-vacuous `band_power` positive control (`2d7605ce`).
- `artifacts/archive/INDEX.md` & `artifacts/archive/0.2.20/open_stack_closed_history.md`: `open_stack.md` flushed (`0` open rows), `todo_stack.md` holds only `release-step-0.2.21` items (`8c87e4ac`).
- `artifacts/benchmarks/performance/peak_memory.json`: `control_256mib` `293.5 MiB`; all 7 operations `<= 505.875 MiB` (`caebaf5c`).
- `artifacts/evidence/0.2.21/evaluation_0.2.21.md` & `blocks.md`: `0.2.21` vs `0.2.20` evaluation and PREE+GDSS block receipts.

## Known and recorded, not blockers

| Item | Where recorded | Status |
|---|---|---|
| vFLIP2 recovery `29/100` against `>= 90` & null `24/100` against `<= 5` | `docs/laminar.md`; `tests/test_vflip2_public_figures.py` | Failed acceptance, stated as a miss |
| `evoked_csd_sink` global `SNR=0` false-accept at unadjusted `min_sink_z=3.0` | `docs/common_mistakes.md`; `artifacts/evidence/0.2.20/csd_corrections_receipt.md` | Preserved negative result |
| Deferred `0.3.0` items (`30-01..30-06`) | `artifacts/roadmap.md`; `artifacts/process/release_plan.json` | `deferred-0.3.0`; no `0.2.21` claim rests on them |

## Commit

The receipt is committed after `f0f2ff61` and changes only `RECEIPT_ONLY` (`RECEIPT_MAY_FOLLOW`) paths (`artifacts/process/blocker_fixpoint_receipt.md`).
