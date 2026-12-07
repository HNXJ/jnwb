# Blocker fixpoint receipt, 0.2.19 release candidate

| Field | Value |
|---|---|
| commit | `6a786070bf114a29b90e3700c029ac6311f99ba3` |
| new release-blocking problems found | 0 |
| ruling | `AGENTS.md` section 11, condition 3: an independent blocker-focused pass finds no new release-blocking problem; G-04 (2026-10-19): each advertised scientific claim is checked against the deferred rows |
| scope | RC4 `6a786070` on `dev` (`f3795fda` RC1 -> `9f285234` RC2 -> `3883404c` RC3 -> `f25bd9a7` RC3 receipt -> `6a786070` RC4 repairing `CI/CD` `47738784844` `Build & Validate Distribution` Gate 22: `scripts/fact_graph/effects.py` reads `OPTIONAL_SUBMODULES` from `package._lazy_exports` so `jnwb.vis` is skipped when `plotly` is absent, plus `test_harness_gate_fact_predicates_runs_without_plotly`). `CI/CD` `47738784844` passed all 4 test legs (`3.12`, `3.15`, `dependency floors 3.12.0`, `pandas 3`). `origin/main` remains untouched at `e514598a`; `v0.2.19` remains untagged and unpublished. `19-38` (`release-step-0.2.19`) waits on Hamm's per-SHA `main` push / tag / PyPI authorization. |

## Verification

Each row names the commit it ran against.

| Scope | Verified at | Verdict | New blockers |
|---|---|---|---|
| A6 Independent Closure Critic (`research` non-writer) on `f3795fda` (RC1), `9f285234` (RC2), `3883404c` (RC3), and `6a786070` (RC4 `fact_graph/effects.py` + no-plotly Gate 22 test) | `f3795fda`, `9f285234`, `3883404c`, `6a786070` | ACCEPT | 0 |
| Full jnwb suite (`scripts/jnwb_suite.sh`, stamp written, retained log `scratch/suite_0219_rc4.log`): `11636 passed, 104 skipped, 31 xfailed, 36 subtests passed, 0 failed` (`416.86s` pytest) | `6a786070` | PASS, rc 0 | 0 |
| `-rs` skip-classification run (retained log `scratch/suite_0219_rc_rs.log`): `11762 passed, 104 skipped, 31 xfailed, 0 failed` (`411.14s`). Every skip is accounted for: `70` figure font (`Liberation Sans`), `4` Chrome/kaleido, `2` `build` job, `10` torch CUDA (row below), `3` Windows-only, `3` `jax` absent, `3` `torch` absent, `1` optional `mne` (`devour` extra; stubbed and absent-`mne` tests pass), `2` Dryad vFLIP2 reference, `1` sibling `omission`, `1` cross-interpreter, `1` Windows `py` launcher, `2` expected pre-tag (`test_release_body_gate`, `test_import_provenance`), `1` vacuous `SOURCE_UNRELEASED_RECORDS` | `f3795fda` | PASS | 0 |
| Torch CUDA class in `~/.venvs/jnwb-torch`: `309 passed, 3 skipped` (`jax` absent) | `f3795fda` | PASS, rc 0 | 0 |
| `scripts/harness_gate.py`: `22 of 22` gates passed (`HELD 46, UNHELD 0`) | `6a786070` | PASS, rc 0 | 0 |
| `scripts/docs_build.py` (strict MkDocs, `1.07s`) & `scripts/docs_form_gate.py` (`12 of 12` at `f3795fda`; doc-form in `jnwb_suite.sh` at `6a786070`) | `6a786070` | PASS, rc 0 | 0 |
| `ruff check --select C901 jnwb/`: clean (`<= 25`); `tests/test_release_requires_an_empty_open_stack.py`: `190 passed` | `6a786070` / `f3795fda` | PASS, rc 0 | 0 |
| `python -m build` (`jnwb-0.2.19` sdist + wheel), `twine check dist/*`, and `tests/test_skills_are_findable_from_an_installed_copy.py` + `tests/test_distribution_manifest_inspection.py`: `35 passed` (`dist/` removed afterward) | `f3795fda` | PASS | 0 |
| `workflow_checks.py` (`python -S`), `wavemap` (`umap 0.5.7` fallback), and `test_harness_gate_fact_predicates_runs_without_plotly` | `9f285234` / `3883404c` / `6a786070` | PASS | 0 |

## Receipts and records bound to the candidate

- `artifacts/benchmarks/calibration/pooled_laminar_contrast_0.2.18_raw.json` (`f1cf6157`): `verdict: pass (2331 s)`.
- `artifacts/benchmarks/performance/peak_memory.json` (`c6f80e8d`): every operation peaked at or below `505.875 MiB`.
- `artifacts/benchmarks/calibration/vflip2_separation_0.2.14_raw.json`, `curation_calibration_0.2.14_raw.json`, `scripts/figures/figure_registry.toml` (`a828539a`): `T=22.8002`, `FLAGGED: none`, `35` registry entries at `0.2.19`.
- `artifacts/evidence/0.2.13/vflip2_recovery.json` and `vflip2_nuisance.json` (`3883404c`): detection `100/100`, recovery `29/100`, null `24/100` (payloads unchanged; provenance digests refreshed for `0.2.19` RC3).

## Known and recorded, not blockers

| Item | Where recorded | Status |
|---|---|---|
| vFLIP2 recovery 29 of 100 against at least 90, missed | `docs/laminar.md`; `tests/test_vflip2_public_figures.py` | Failed acceptance, stated as a miss |
| Matched null 24 of 100 against at most 5, missed | same | Failed acceptance, stated as a miss |
| `16-12` dashboard real-data cards (deferred to `0.2.20`) | `artifacts/roadmap.md`; `artifacts/rulings/2026-12-06.md` | `deferred-0.2.20`; no `0.2.19` claim rests on it |
| `S13` validated two-site delay scope (`12-21` closed) | `artifacts/fact_stack.md`; `artifacts/rulings/2026-12-06.md` | Restricted to tested planted-delay estimand and conditions; no new public delay API |

## Commit

The receipt is committed after `6a786070` and changes only this file: the permitted receipt-only commit (`RECEIPT_MAY_FOLLOW`).
