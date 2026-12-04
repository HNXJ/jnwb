# Blocker fixpoint receipt, 0.2.18 release candidate

| Field | Value |
|---|---|
| commit | `4e27afce4e313f7a7cacc82207bbf00b863cb5b9` |
| new release-blocking problems found | 0 |
| ruling | `AGENTS.md` section 11, condition 3: an independent blocker-focused pass finds no new release-blocking problem; G-04 (2026-10-19): each advertised scientific claim is checked against the deferred rows |
| scope | The candidate is `4e27afce` on `_temp_0218-rc` (from `origin/dev` `f5a1a29f`): release steps 3 to 5 (`42c53866` to `9b4e25fd`), ratified by Hamm on 2026-12-03 after they ran before issue 46 closed (`artifacts/rulings/2026-12-03.md`); 18-02 deleted after issue 46 closed (`93177318`); the repairs of the first two candidates (`db85eac2`, `2c6d5d33`, `4e27afce`). The two vFLIP2 misses (recovery 29 of 100 against at least 90; null 24 of 100 against at most 5) stay stated as misses. 18-03 (`release-step-0.2.18`) waits on the `main` push. |

## Verification

Each row names the commit it ran against. Later rows are deltas on the commit before them.

| Scope | Verified at | Verdict | New blockers |
|---|---|---|---|
| Full jnwb suite (`scripts/jnwb_suite.sh`): 12 failed, 30 errors (the vFLIP2 receipts bound the package digest from before the version commit; `build_dashboard.py` refused the released 0.2.18 row of `release_plan.json`). Repaired in `db85eac2`: digests regenerated with the frozen oracle kept, payloads identical; the row left the plan | `92d29cb6` | BLOCKERS, repaired | 2 (repaired) |
| Neon (agy `gemini-4-neon-high`, read mode) A6 closure pass: twelve advertised claims checked against the deferred rows, eleven PASS; REJECT on `CHANGELOG.md:38`, which said every NaN or Inf parameter of `filtering.py`, `_psd.py` and `tfr.py` is refused by name, while 17-164 guarded six (`bandpass_filter(high_cut=nan)` passes every guard). 2 minor, 3 nit. Repaired in `2c6d5d33`: the line says six; the unguarded siblings are roadmap 18-17 and the missing Holm (1979) reference 18-18, both `deferred-0.2.19` | `de328b1c` | BLOCKER, repaired | 1 (repaired) |
| Full jnwb suite (`scripts/jnwb_suite.sh`, stamp written): 11429 passed, 104 skipped, 36 xfailed, 0 failed | `de328b1c` | PASS, rc 0 | 0 |
| Neon delta re-review of the repair: blocker repaired and the line true against `bc23495c`; deferrals hide no claim (section 11); 1 nit (the Waits cell of 18-17 and 18-18), applied in `4e27afce` | `2c6d5d33` | ACCEPT | 0 |
| Full jnwb suite (`scripts/jnwb_suite.sh`, stamp written): 11429 passed, 104 skipped, 36 xfailed, 36 subtests passed, 0 failed | `4e27afce` | PASS, rc 0 | 0 |
| `-rs` run: 11429 passed, 104 skipped, 36 xfailed, 0 failed. Every skip is in checklist section 3: 74 run on the CI `test` job (70 figure font, 4 Chrome), 2 on the `build` job, 10 torch CUDA (row below), 3 Windows only, 11 skip on every leg, 2 expected (`test_release_body_gate`, `test_import_provenance`), 2 vacuous by data. The second vacuous skip is new at the version commit `42c53866`: `SOURCE_UNRELEASED_RECORDS` is empty once 0.2.18 is declared. The two CuPy tests pass on this host. A first `-rs` run failed 5 `tests/test_jnwb_suite_lock.py` tests because its launcher left the venv off `PATH`; the file passes with it (5 passed) and fails without it (5 failed) | `4e27afce` | PASS | 0 |
| Torch CUDA class in `~/.venvs/jnwb-torch` (torch 2.11.0+cu128, decision D1): 307 passed, 3 skipped (jax absent) | `4e27afce` | PASS, rc 0 | 0 |
| `scripts/harness_gate.py`: 22 of 22 gates executed, every gate passes | `4e27afce` | PASS, rc 0 | 0 |
| `scripts/docs_build.py` (strict MkDocs) | `4e27afce` | PASS, rc 0 | 0 |
| `ruff check --select C901 jnwb/`: passes, maximum 39 (`cluster_permutation_test`) against 40 | `4e27afce` | PASS, rc 0 | 0 |
| `python -m build`: jnwb-0.2.18 sdist and wheel; `twine check` PASSED on both; `tests/test_skills_are_findable_from_an_installed_copy.py` and `tests/test_distribution_manifest_inspection.py` on them: 35 passed | `4e27afce` | PASS | 0 |

## Receipts and records bound to the candidate

- `artifacts/evidence/0.2.13/vflip2_recovery.json` and `vflip2_nuisance.json` (`db85eac2`): payloads identical to the committed records; only the `jnwb` package digest (`d8bd1433`) and the nuisance `recovery_sha256` changed. The frozen oracle `vflip2_oracle.json` is unchanged.
- `artifacts/benchmarks/calibration/pooled_laminar_contrast_0.2.18_raw.json` (`b2534c62`), `artifacts/benchmarks/performance/peak_memory.json` (`266b30ef`), `curation_calibration_0.2.14_raw.json`, `vflip2_separation_0.2.14_raw.json` and the figure registry (`06f2114b`): recorded at 0.2.18; verdicts and counts unchanged.

## Known and recorded, not blockers

| Item | Where recorded | Status |
|---|---|---|
| vFLIP2 recovery 29 of 100 against at least 90, missed | `docs/laminar.md`; `tests/test_vflip2_public_figures.py` | Failed acceptance, stated as a miss |
| Matched null 24 of 100 against at most 5, missed | same | Failed acceptance, stated as a miss |
| Non-finite parameters 17-164 left unguarded | `artifacts/roadmap.md` row 18-17 | `deferred-0.2.19`; no public claim rests on it |
| Holm (1979) cited, absent from `docs/references.md` | `artifacts/roadmap.md` row 18-18 | `deferred-0.2.19` |
| The 0.2.19 plan items | `artifacts/process/release_plan.json` | Deferred, not claimed |

## Commit

The receipt is committed after `4e27afce` and changes only this file: the permitted receipt-only commit.
