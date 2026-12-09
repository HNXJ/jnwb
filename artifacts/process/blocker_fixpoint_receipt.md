# Blocker fixpoint receipt, 0.2.20 release candidate

| Field | Value |
|---|---|
| commit | `955b7cf9e64b95e07990f6864de167b758f85f44` |
| new release-blocking problems found | 0 |
| finished after the pass | 20-30, 20-31, 20-32, 20-33, 20-34 |
| ruling | `AGENTS.md` section 11, condition 3: an independent blocker-focused pass finds no new release-blocking problem; G-04 (2026-10-19): each advertised scientific claim is checked against the deferred rows; `artifacts/rulings/2026-12-07.md` (R1–R10), `artifacts/rulings/2026-12-08.md` (`18-14` Option A), and `artifacts/rulings/2026-12-09.md` (unfreeze + Wave 11 `F1–F20`/`JNWB-033`/detox) |
| scope | `0.2.20` qualified candidate on `dev` (Waves 0–10 through `f405f80b`, plus Wave 11 `41fc2a9a` `F1–F20`/`JNWB-033`/detox -> `6808f58c` Neon R4 `R4-01..R4-15` fixes -> `fad80c5e` -> `59ec8329` -> `37c60182` -> `955b7cf9` contract/receipt sync). `origin/main` remains untouched at `40612106`; `v0.2.20` remains untagged and unpublished. `20-15` (`release-step-0.2.20`) awaits Hamm's per-SHA `main` push / tag / PyPI authorization. |

## Verification

Each row names the commit it ran against.

| Scope | Verified at | Verdict | New blockers |
|---|---|---|---|
| Independent Gemini Neon Deep Audit (`gemini-4-neon-high`, read mode): R1 `64/100` (`63f38fc1`) -> R2 `83/100` (`62d7e7d5`) -> R3 `97/100` (`43b08705`); Wave 11 R4 `81/100` (`41fc2a9a`) -> `R4-01..R4-15` fixed (`6808f58c`) -> Delta Critic `ACCEPT` | `6808f58c` | ACCEPT | 0 |
| Full jnwb suite (`scripts/jnwb_suite.sh`, stamp written, retained log `/home/hamm/.cache/claude-tmp/jnwb_suite_rc2_pass.log`): `11801 passed, 103 skipped, 31 xfailed, 36 subtests passed, 0 failed` (`263.32 s`) | `955b7cf9` | PASS, rc 0 | 0 |
| `scripts/harness_gate.py`: `22 of 22` gates passed (`HELD 46, UNHELD 0`) | `955b7cf9` | PASS, rc 0 | 0 |
| `scripts/docs_build.py` (strict MkDocs, `1.03 s`) & `docs_form_gate.py` (`12 of 12`) | `955b7cf9` | PASS, rc 0 | 0 |
| `ruff check --select C901 jnwb/`: clean (`<= 25`) | `955b7cf9` | PASS, rc 0 | 0 |
| Calibration & receipt currency (`curation_calibration_0.2.14`, `vflip2_recovery`, `vflip2_nuisance`, `test_calibration_hash_walker.py`, `test_vflip2_receipt_currency.py`) | `955b7cf9` | PASS | 0 |

## Receipts and records bound to the candidate

- `artifacts/evidence/0.2.20/neon_audit_r1.md`, `neon_audit_response.md`, `neon_audit_r2.md`, `neon_audit_r2_response.md`, `neon_audit_r3.md`: `64/100` (`MAJOR REVISION`, `F01–F13`) -> `83/100` (`MINOR REVISION`, `R2-01..R2-06`) -> `97/100` (`ACCEPT`, `0` blockers, `0` majors; `R3-01..R3-03` polished in `71022fc7`).
- `artifacts/evidence/0.2.20/skill_condensation_receipt.md`: 17 skills condensed (`SKILL.md` `67,410 -> 58,194 B`, `-13.7%`; `60 -> 59` files; `test_skills_validation.py` `96/96`).
- `artifacts/evidence/0.2.20/gdss_challenge_receipt.md`: 9-dimension technical challenge (`SNR=0` null `edge=0/40`, `global=40/40`; CuPy CUDA `rel_err=2.78e-07`; `247` exports).
- `artifacts/evidence/0.2.20/wave9_before_0.2.19.json`, `baseline_0.2.20.{json,md}`, `performance_report_0.2.20.{json,md}` (`bc92c1ba`, `OMP_NUM_THREADS=1`): `import 76.15x`, `onset fit 34.84x`, `jrsa_rsa 28.99x`, `vflip2 15.72x`, `granger 13.04x`, `coherence 11.18x`, CuPy `3.12 ms` (`rel_err=3.42e-07`), JAX `4.91 ms` (`rel_err=3.73e-07`).
- `artifacts/benchmarks/calibration/pooled_laminar_contrast_0.2.18_raw.json`: `verdict: pass (1258 s)`.
- `artifacts/benchmarks/performance/peak_memory.json`: `control_256mib` `293.3 MiB`; all operations `<= 505.875 MiB`.
- `artifacts/evidence/0.2.13/vflip2_recovery.json` and `vflip2_nuisance.json` (`d1a5b7cf`): detection `100/100`, recovery `29/100`, null `24/100`.
- `artifacts/evidence/0.2.20/csd_corrections_receipt.md`: `18-14` Option A (`C1+C2+C3`) Family 2 recovery `0/50 -> 42/50` (`med err 50.0 um`), Family 3 `t0=15 ms` floor-bound `13/50 -> 0/50`, global `SNR=0` false-accept preserved.
- `artifacts/evidence/0.2.20/csd_muae_attribution_receipt.md`: `18-15` on `69` probes / `21` sessions / `3` subjects (primary edge `4/13 -> 0/13`, floor `11/13 -> 3/13`, preserved negative `D_cm = 1640.0 um`).

## Known and recorded, not blockers

| Item | Where recorded | Status |
|---|---|---|
| vFLIP2 recovery `29/100` against `>= 90` & null `24/100` against `<= 5` | `docs/laminar.md`; `tests/test_vflip2_public_figures.py` | Failed acceptance, stated as a miss |
| `evoked_csd_sink` global `SNR=0` false-accept at unadjusted `min_sink_z=3.0` | `docs/common_mistakes.md`; `artifacts/evidence/0.2.20/csd_corrections_receipt.md` | Preserved negative result |
| `15-11` / `18-15` residual CSD-vs-MUAe `D_cm = 1640.0 um` divergence | `artifacts/evidence/0.2.20/csd_muae_attribution_receipt.md` | Preserved negative result |
| Deferred `0.2.21` items (`19-35..37`, `21-01`, `21-02`) | `artifacts/roadmap.md`; `artifacts/process/release_plan.json` | `deferred-0.2.21`; no `0.2.20` claim rests on them |

- `artifacts/evidence/0.2.20/neon_audit_r4.md` & `wave11_benchmarks.md`: Wave 11 `F1–F20`, `JNWB-033`, and `.claude/` detox (`SpikeTrainsCSR.bin_counts` `2.08x`/`4.0x`, `open_hdf5_array` `1.57x`, `nwb_fingerprint` `3.95x`, `compute_tfr(out_path=...)` `70.4%` lower peak RAM).
- `artifacts/process/blocker_fixpoint_receipt.md`

## Commit

The receipt is committed after `955b7cf9` and changes only `RECEIPT_ONLY` paths (`artifacts/process/blocker_fixpoint_receipt.md` and `artifacts/todo_stack.md`).
