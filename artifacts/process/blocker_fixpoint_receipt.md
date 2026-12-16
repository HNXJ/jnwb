# Blocker fixpoint receipt, 0.3.1 release candidate

| Field | Value |
|---|---|
| commit | `05a73314b577171f704f65561184405c176e7599` |
| new release-blocking problems found | 0 |
| finished after the pass | none |
| ruling | `AGENTS.md` section 11, condition 3: an independent blocker-focused pass finds no new release-blocking problem; `artifacts/rulings/2026-12-14.md` (`v0.3.1` reopening for P0 correctness, `jnwb.channel_qc`, `vflip_aperiodic_gi`, artifact/diagnostic primitives, docs/skills alignment; `v0.3.0@9a9e2833` and `p5.2` Stage 10 lock preserved) |
| scope | `0.3.1` RC on `dev` through `05a73314` (`fig10_artifact_repair` PNGs regenerated after `main` CI run `49797940762` caught `0.0242%` drift from Wave 1 `repair_lfp_trials`). `origin/main` sits at `21e33846` (red run `49797940762`); `v0.3.0` tag/PyPI/GitHub Release remain untouched; `v0.3.1` remains untagged and unpublished pending Hamm's exact-SHA authorization for `05a73314`/head. |

## Verification

Each row names the commit it ran against.

| Scope | Verified at | Verdict | New blockers |
|---|---|---|---|
| Independent Non-Writer RC Closure Review (`claude-alt` Opus, read-only) + delta verification (`15d7aa32`..`05a73314`) | `b2293950` -> `05a73314` | `ACCEPT`, `B3_SIGN_OFF: APPROVED` | 0 |
| Full jnwb suite (`scripts/jnwb_suite.sh` with `JNWB_FIGURE_FONT_DIR=/usr/share/fonts/truetype/liberation`, stamp written, retained log `/home/hamm/.cache/claude-tmp/jnwb_v031_suite.log`): `12119 passed, 34 skipped, 0 failed, 36 subtests passed` (`344.04 s`) + `JNWB_REQUIRE_FIGURE_COMPARISON=1` (`1691 passed, 0 failed`) | `05a73314` | PASS, rc 0 | 0 |
| `scripts/harness_gate.py`: `22 of 22` gates passed (`HELD 46, UNHELD 0`) | `05a73314` | PASS, rc 0 | 0 |
| `scripts/docs_build.py` (strict MkDocs, `1.22 s`) | `0c00eb41` | PASS, rc 0 | 0 |
| Isolated-clone `scripts/mutation_harness.py` (`artifacts/evidence/0.3.1/mutation_kills_0.3.1.md`): `17` killed, `0` survived, `0` rejected; `test_frozen_validated.py` (`10 passed`) | `19f50311` / `3e39d1ef` | PASS, rc 0 | 0 |
| Calibration, memory & vFLIP2 receipts (`vflip_aperiodic_calibration` `sha=63efb0a59e443556` including unseen `0x5A7E01` `phase_randomization`, `pooled_laminar_contrast_0.2.18_raw.json` `verdict: pass`, `curation_calibration_0.2.14` `FLAGGED: none`, `vflip2_separation_0.2.14` `T=22.8002`, `vflip2_recovery`, `vflip2_nuisance`, `vflip_aperiodic_mechanisms`, `peak_memory.json` `293.6 MiB <= 505.875 MiB`) | `19f50311`..`46c9a117` | PASS | 0 |

## Receipts and records bound to the candidate

- `artifacts/benchmarks/calibration/vflip_aperiodic_calibration.md` & `_raw.json`: default `null_method="permutation"` (`0.000–0.030` primary nulls, `0.150` / `0.125` held-out `smooth_random_profiles`, `0.870–1.000` TPR) and opt-in `null_method="phase_randomization"` (unseen `SeedSequence(0x5A7E01)`, `0.035` `smooth_random_profiles` FPR, `0.360–0.810` TPR).
- `artifacts/evidence/0.3.1/blocks.md` & `mutation_kills_0.3.1.md`: Wave 6 block receipt and `17/17` isolated-clone mutant kills.
- `artifacts/process/frozen_validated.json`: `124` verified primitives matching `Gate 19`.
- `artifacts/benchmarks/performance/peak_memory.json`: `control_256mib` `293.6 MiB <= 505.875 MiB`.
- `CHANGELOG.md` & `docs/numerical_changes.md`: `[0.3.1]` entries and deterministic result changes.

## Known and recorded, not blockers

| Item | Where recorded | Status |
|---|---|---|
| `vflip_aperiodic_gi` `null_method="permutation"` `0.125` held-out `smooth_random_profiles` FPR & edge localization bias | `docs/laminar.md`; `artifacts/benchmarks/calibration/vflip_aperiodic_calibration.md` | Documented scientific limitation; opt-in `phase_randomization` reduces FPR to `0.035` with lower TPR (`0.360–0.810`) |
| vFLIP2 recovery `29/100` against `>= 90` & null `24/100` against `<= 5` | `docs/laminar.md`; `tests/test_vflip2_public_figures.py` | Preserved negative result |
| `vflip_gi` single-band & $1/f$ segregation + `crossover_channel != layer 4` | `docs/laminar.md`; `artifacts/benchmarks/calibration/vflip_gi_calibration.md` | Preserved negative result |
| `evoked_csd_sink` global `SNR=0` false-accept at unadjusted `min_sink_z=3.0` | `docs/common_mistakes.md`; `artifacts/evidence/0.2.20/csd_corrections_receipt.md` | Preserved negative result |
| Deferred `0.3.2` item (`30-06`, `p5.2` manuscript Stage 13/15 owner holds) | `artifacts/todo_stack.md` | `deferred-0.3.2`; no `0.3.1` claim rests on it |
| 4 non-blocking minor notes from Opus RC closure review at `b2293950` (B3 wording, `notch_harmonics` no-mask `TypeError` vs `ValueError` on float `axis`, untagged `vflip_gi` zero-column guard, unpushed `dev` resolved at push) | Opus RC review `b2293950` | Non-blocking per `AGENTS.md` §11; queued for next maintenance if needed |

## Commit

The receipt is committed after `05a73314` and changes only `RECEIPT_ONLY` (`RECEIPT_MAY_FOLLOW`) paths (`artifacts/process/blocker_fixpoint_receipt.md`).
