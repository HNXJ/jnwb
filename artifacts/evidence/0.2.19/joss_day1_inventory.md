# JOSS and Preprint Day 1 Inventory (`0.2.19`, `dev@947187b4`)

Recorded: 2026-12-05 (Wave 1 complete on `dev` at `947187b4b7e4c2bde6a871e3bb28388e69179597`; latest PyPI/GitHub release `v0.2.18` at `aac3114a`).

## 1. Public Development History and Eligibility (`https://joss.readthedocs.io/en/latest/`)

### Observed repository and release timeline
- **Repository**: `HNXJ/jnwb` (`visibility: PUBLIC`, `isPrivate: false`, `license: MIT`, `createdAt: 2026-03-19T21:48:15Z`).
- **Commit history**: 3,590 commits on `dev` (`HEAD` at `947187b4`); earliest commit `2026-03-07T18:06:48-06:00`; first `jnwb/` address-layer commit `fd14e8ee` (`2026-06-12`); package renamed to `jnwb` at `8cdb11c0` (`2026-06-24`).
- **Pull requests & issues**: earliest PR #1 (`2026-04-01T23:56:44Z`); earliest issue #4 (`2026-07-21T00:17:10Z`).
- **Releases**: first release `v0.1.0` tagged and published `2026-09-02T12:05:36Z` (PyPI `0.1.0` uploaded `2026-09-02T12:11:51Z`); 24 tags through `v0.2.18` (`2026-12-03`).
- **Archival DOI & citation**: `CITATION.cff` (1.2.0, MIT) and `README.md` cite `10.5281/zenodo.22949846` (`HTTP/2 302` verified 2026-12-05 -> `https://zenodo.org/doi/10.5281/zenodo.22949846`).
- **Owner statement (Hamm, 2026-12-05)**: repository was public before the first release (`v0.1.0`, `2026-09-02`); exact private-to-public transition date is not exposed by the GitHub REST API.

### JOSS eligibility check (2026-12-05)
| Requirement | Status | Evidence / Gap |
|---|---|---|
| OSI license & plain-text `LICENSE` | Met | `LICENSE` (MIT), `CITATION.cff`, `pyproject.toml` |
| Public repo, cloneable, public issue tracker | Met | `HNXJ/jnwb` (`PUBLIC`), issues & PRs active |
| Clear research application, docs & test suite | Met | 39 nav pages (`docs_build.py` strict PASS), 11,570 passed tests (`947187b4`), Zenodo DOI |
| >= 6 months public iterative development history | Risk / date-dependent | From `v0.1.0` (`2026-09-02`): 3 mo 3 d (6 mo on `2027-03-02`); from `jnwb/` creation (`2026-06-12`): 5 mo 23 d (6 mo on `2026-12-12`); from `createdAt` (`2026-03-19`): 8 mo 16 d. Preprint (bioRxiv/arXiv) has no 6-month gate |
| `paper.md` (750–1,750 words) + `paper.bib` | Missing | Zero `*paper*`, `*joss*`, `*manuscript*`, `.bib`, `.tex` files currently in `jnwb` |
| Mandatory explicit AI usage disclosure | Required | Must name tools/models, where used (code/docs/paper), and human verification methods |

## 2. Classification of 103 Skips and 36 Xfails at `dev@947187b4`

Baseline ledger: `artifacts/archive/0.2.18/release_checklist.md` §3 (`55a09f98`, 104 skips) plus diff `aac3114a..947187b4` (no new Linux skips added; `test_release_body_gate` now passes because `v0.2.18` is published, yielding 103 skips) and live `pytest -rx` run (`task-752`, 36 `strict=True` xfails).

### 103 Skipped Tests
| Class | n | Scope & Reason | Where Verified / Status | Affects Advertised Capability? |
|---|---|---|---|---|
| CI `test` job | 74 | 70 figure pixel comparisons (Liberation Sans absent locally); 4 browser/kaleido exports (Chrome absent locally) | Pass in CI `test` leg (`figures: compared`, `JNWB_REQUIRE_BROWSER=1`) | No (CI-verified) |
| CI `build` job | 2 | Installed-wheel checks (`test_skills_are_findable_from_an_installed_copy.py`, `test_distribution_manifest_inspection.py`) | Pass in CI `build` leg | No (CI-verified) |
| Torch CUDA | 10 | GPU parity (`test_pca_device_parity` 4, `test_zero_spread` 1, `test_execution_switch` 3, `test_jrsa_gpu` 2) | Pass locally in `~/.venvs/jnwb-torch` (CUDA 12 + PyTorch cu128) | No (GPU-verified locally) |
| Windows-only | 3 | `test_line_endings_survive_an_edit`, `test_paths`, `test_push_guard` | Out of scope (Windows CI dropped 2026-11-28) | No |
| Skips on every CI leg | 11 | 3 jax (`test_execution_switch`), 3 torch (`test_nam`, `test_metadata`, `test_collection_order_stability`), 2 Dryad vFLIP2 (`test_vflip2_from_lfp`), 1 omission-not-importable (`test_addressing`), 1 interpreter-only (`test_api_md_member_types`), 1 `py` launcher (`test_release_recovery_gates`) | Tracked for closure in `0.2.19` Wave 2 (`17-133`) | Tracked (`17-133` resolves or declares each) |
| Expected environment skip | 1 | `test_import_provenance:304` (only one installed `jnwb` copy on `sys.path`) | Expected | No |
| Empty-set parameterization | 2 | `test_prose_version_claims_are_live` (forward notes & `SOURCE_UNRELEASED_RECORDS` empty) | Expected when empty | No |

### 36 Strict Xfails (`task-752`)
| File / Test | n | Reason | Affects Scientific Capability? |
|---|---|---|---|
| `tests/test_figure_form.py::test_the_smallest_text_is_legible_at_the_mobile_width[...]` | 33 | 7.2 in / 8 pt docs figures render smallest text at 5.3 px at 343 px mobile width | No (docs layout threshold only) |
| `tests/test_skill_decline_behaviour.py::test_the_qc_verdict_check_known_misses[...]` | 3 | Known word-pattern limit of the QC verdict prose heuristic | No (prose heuristic boundary only) |

## 3. Existing Publication Assets in `jnwb`
- **Documentation**: 39 nav pages (`docs_build.py` strict PASS, `docs_form_gate.py` 12/12 PASS), live at `https://jnwb.readthedocs.io/`.
- **Skills**: 12 shipped skills under `skills/`, verified executable by `tests/test_skill_examples_execute.py` (`19-06`).
- **Validation & calibration evidence**: `artifacts/process/frozen_validated.json`, `artifacts/evidence/0.2.13/` (`vflip2_recovery`, `vflip2_nuisance`), `artifacts/benchmarks/`, and public dashboard (`gh-pages`).
