# 0.2.19

Items run in the order listed. Items are deleted when done. 0.2.18's closure: `artifacts/rulings/2026-12-04.md`.

Scope (ruled 2026-12-04, `artifacts/rulings/2026-12-04.md`, "0.2.19 enrichment"): the 0.2.19 plan row, widened
by the opening audit (`artifacts/evidence/0.2.19/audit_0.2.19.md`; finding ids below are its ids) and by the
omission and jaxfne inputs it records. Owner decisions are asked in one packet,
`artifacts/process/wave_b_decisions_0.2.19.md` (W1 to W34; W25 and W27 became the agent's C9 and C10); an item
that needs one names it under `Blocked by`. The cycle runs in four waves, each ending at a pushed `dev`:
defects; speed, CI and form; new API; bridges.

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Added for this cycle: up to three
lanes, a lane's items in the order listed; a public signature, an estimand or a skill line goes to Hamm before
code (goal F2), batched per wave; a change to a function in `artifacts/process/frozen_validated.json` needs W29
(or B4 for 17-130) and an independent re-verification (goal F1); a wave ends with `harness_gate.py`, the full
suite at the tip and a push.

Item fields: `Release`, `Role`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

## Wave 0: owner

### 19-01 Wave-B rulings

Release: deferred-0.2.19.
Role: human ruling. AUTONOMY: none. Skill: none. Blocked by: Hamm's answer to the packet.
Writes: `artifacts/rulings/2026-12-04.md` or a later dated file; `artifacts/process/wave_b_decisions_0.2.19.md`.
- 19-01: W1 to W34 of `artifacts/process/wave_b_decisions_0.2.19.md` (W25 and W27 resolved there as C9 and C10) await rulings; W1 (cycle size, about 187 units against the 43 of the plan row) decides which waves stay in 0.2.19. Check: a dated rulings file records each W id; the packet's header says ruled.

### 12-21 jnwb recovers a planted delay and a planted direction from a jaxfne field

Release: deferred-0.2.19.
Role: human ruling. AUTONOMY: none. Skill: `jnwb-connectivity`. Blocked by: W28.
Writes: `artifacts/rulings/2026-12-*.md`; `artifacts/fact_stack.md` (S13) only on Hamm's word.
- 12-21: the spectrum half landed (test commit 166d6c87); the broadband direction test (`tests/test_jaxfne_ground_truth.py`) checks `phase_slope_index`, `granger`, `granger_time_reversed`, `granger_spectral` and `granger_nonparametric`; the delay estimand test landed at `bc0bf57a` (reviewed ACCEPT), on the existing API (ruled 2026-11-29). Owner ruling 2026-11-25: the data and tests at `8ebc4487` do not by themselves establish completion. Fact S13 is held by this item. Check: Hamm's closure call against restated criteria is recorded, and S13 is held or cut accordingly.

### 19-02 Main checkout behind `dev`

Release: deferred-0.2.19.
Role: human ruling. AUTONOMY: none. Skill: none. Blocked by: a shell that can write `<main-checkout>/.git` (the agent sandbox gets `ORIG_HEAD.lock: Permission denied`).
Writes: none in the repository.
- 19-02: the main checkout is at `ad611ea3`, an ancestor of `origin/dev` with no unique commits and a clean tree (a19c-13, io-15); six stale local branches there are each held in a verified bundle (`artifacts/archive/0.2.18/release_checklist.md`, §5); the four older clones (`_jnwb_b`, `_jnwb_plain`, `_jnwb_redclone2`, `_jnwb_temp_dev`) stay until their unique commits and untracked files are audited (`artifacts/rulings/2026-12-04.md`; not release-blocking). Check: in `<main-checkout>`, `git merge --ff-only origin/dev` leaves `HEAD` equal to `origin/dev` and `git branch` lists only `main` and `dev`; the clone audit is recorded before any clone is removed.

## Wave 1: defects

### 19-03 I/O defects

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-nwb-data`. Blocked by: none.
Writes: `jnwb/nwb_write.py`, `jnwb/nwb_events.py`, `jnwb/addressing.py`, `jnwb/continuous.py`, `jnwb/_backend.py`, `jnwb/paths.py`, `jnwb/nwb_inspect.py`, their tests.
- 19-03: io-01 `transform_nwb` drops datasets without compacting the file; io-04 `_series_at` raises KeyError on a `processing/<module>/<series>` path; io-05 `_area_from_row` returns `''` for `', V1'`; io-11 three dtypes for one call in `continuous.py`; io-12 `effective_rate` and `gaze_departure_onsets` skip `require_positive_fs` and accept unsorted `trial_starts`; io-13 a module-global failure dict in `_backend.py`; io-16 and io-22 the `InspectInput` alias and `resolve_nwb_path` suffix guards. Check: one red-first test per finding in `tests/`, each green after; `dst/src < 0.6` on the io-01 drop probe.

### 19-04 Analysis and module defects

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: per module. Blocked by: none for the findings other than gm-05 (W33) and gm-10 (W34).
Writes: `jnwb/vis/laminar.py`, `jnwb/decoding.py`, `jnwb/connectivity/_network.py`, `jnwb/connectivity/_transfer_entropy.py`, `jnwb/execution.py`, `jnwb/onset_fitting.py`, `jnwb/unit_quality.py`, `jnwb/visual_qc.py`, `jnwb/ontology.py`, `jnwb/mcp_server/*.py`, `artifacts/changelog.d/*.md` (W33), their tests; `artifacts/fact_stack.md` only by Hamm (W34 option 2).
- 19-04: gm-02 CI ribbon fills to zero (`fill` not `tonextx`); gm-03 `nested_cv_linear_svm` accepts NaN labels; gm-05 PSI FDR runs over both triangles of a symmetric p (family N(N-1) instead of N(N-1)/2); gm-06 transfer-entropy history `max(k, delay+l-1)`, `bins>=2`, `n_surrogates>=0`; gm-10 the MCP import names no extra, and a code column is guessed; gm-11 a failed cache write leaves a `.tmp`; gm-13 `onset_model` accepts `tau=0`; gm-16 zero `site_amplitudes` divide; gm-17 one jitter stream reused per area; gm-18 `to_dict` drops two fields. Check: one red-first test per finding in `tests/test_vis.py`, `tests/test_decoding.py`, `tests/test_connectivity.py`, `tests/test_estimator_values_are_pinned.py`, `tests/test_mcp_server.py`, `tests/test_execution_api.py`, `tests/test_onset_fitting.py`, `tests/test_unit_quality.py`, `tests/test_visual_qc.py` or `tests/test_ontology.py`, each named in the commit message; `python -m pytest` on those files `-q` passes.

### 18-17 Non-finite parameters past 17-164

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-lfp-spectral`. Blocked by: W29 for `harmonic_analysis` and `band_power`.
Writes: `jnwb/filtering.py`, `jnwb/spectral/_psd.py`, `jnwb/spectral/_decibels.py`, `jnwb/tfr.py`, `jnwb/statistics/*.py`, `jnwb/spiking.py`, `artifacts/process/frozen_validated.json`, their tests.
- 18-17: the 0.2.18 closure pass (Neon at `de328b1c`) found siblings 17-164 left unguarded: `bandpass_filter(high_cut, order)` pass a NaN to `scipy.signal.butter`; `harmonic_analysis` and `spectral_tilt` accept an infinite `freq_range` bound; `complex_tfr(freqs=[10, nan])` raises naming `f0`. The audit adds A1 (more sites in `_psd.py:201,350`, `tfr.py:281-289`) and gm-04 (`unit_spike_times`, empty `lfp_timestamps`, `lfp_phase` shape). Check: each site raises ValueError naming its parameter, one parametrized test per site.

### 19-05 Tooling defects

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: `scripts/fact_graph/*.py`, `scripts/calibrate_curation.py`, `scripts/jnwb_push.sh`, `scripts/version_surfaces.py`, `scripts/reconstruct_state.py`, `scripts/benchmark_import.py`, `scripts/ci_inflight.py`, `scripts/gates/docs.py`, `scripts/figures/figure_registry.py`, `scripts/figures/figure_registry.toml`, `.claude/settings.json`, `.github/CONTRIBUTING.md`, their tests.
- 19-05: f1 `effects.py` pairs defaults left-aligned; f2 an absolute hook path in `.claude/settings.json:9`; f3 `calibrate_curation.py:490` KeyError on a refused row; f4 three tag regexes; f5 the push wrapper's two-dot diff and missing fetch; f6 two changelog categories only in CONTRIBUTING; f7 and a19i-11 `reconstruct_state.py` queries the GitHub API; f8 `benchmark_import.py` ignores `JNWB_EXPECTED_PACKAGE_ROOT`; f9 asserts as input checks; f15 the registry plural; a19i-10 `scripts/gates/docs.py:343` imports from `tests/`. Check: one red-first test per finding in `tests/test_fact_gate.py` (f1, f9), `tests/test_harness_adversarial_gates.py` (f2, a19i-10), `tests/test_curation_calibration_receipt.py` (f3), `tests/test_jnwb_push.py` (f4, f5), `tests/test_changelog_fragments.py` (f6), `tests/test_state_reconstruction.py` (f7, a19i-11), `tests/test_import_profile_receipt.py` (f8), `tests/test_ci_inflight.py` (f9), `tests/test_figure_registry_current.py` (f15); `python -m pytest` on those files `-q` passes; `grep -rn "from tests\|import tests" scripts/` empty.

### 19-06 Skill examples that fail

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: per skill. Blocked by: W31 for S1 to S6 (skill wording; no routing row changes); S13 is a test edit and runs now.
Writes: `skills/jnwb-nwb-data/SKILL.md`, `skills/jnwb-paradigm/SKILL.md`, `skills/jnwb-lfp-spectral/SKILL.md`, `skills/jnwb-statistics/SKILL.md`, `skills/jnwb-landmark-viz/SKILL.md`, `skills/jnwb-laminar/SKILL.md`, `skills/jnwb-laminar/references/motif_crossover_and_layers.md`, `skills/jnwb-lfp-spectral/references/laminar_depth.md`, `skills/jnwb-qc/SKILL.md`, `scripts/docs_form_gate.py`, `tests/test_skills_validation.py`, `tests/test_skill_examples_execute.py`.
- 19-06: S1 two minimal workflows cite repository-only files; S2 the TFR example is shorter than its COI, so every listed frequency is NaN; S3 the empty-paired claim is wrong (it raises); S4 a phantom `make_subplots` call; S5 epochs miss the `starting_time` subtraction; S6 `label_layers` listed for xflip and zflip; S13 the `openai.yaml` frontmatter is never compared. Check: each example block executes in `tests/test_skill_examples_execute.py` with finite output; `grep -rn make_subplots skills/` empty; a planted `openai.yaml` diff fails the frontmatter test.

### 19-07 Documentation accuracy

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: `docs/references.md`, `docs/install.md`, `docs/laminar.md`, `docs/07_statistical_inference_and_nulls.md`, `docs/06_spikes_psth_and_onset_dynamics.md`, `docs/recipes.md`, `docs/tutorials/09_open_data.md`, `scripts/generate_api_md.py`, `scripts/gates/vocabulary.py`, `scripts/docs_form_gate.py`, `examples/tutorials/09_open_data.py`, `examples/notebooks/unit_quality.ipynb`, `tests/test_changelog_fragments.py`, `tests/test_api_md_member_types.py`, `tests/test_docs_form_gate.py`.
- 19-07: a19d-02 gate 14 misses `[results change: ...]` variants; a19d-04 `docs/references.md:50,189` says jnwb "does not implement" nonparametric Granger, which it does (Welch cross-spectrum); a19d-05 stale 0.2.16 import timings; a19d-07 "ruled 2026" in two public pages; a19d-13 three exports missing from page 06; a19d-15 quoted annotations in `docs/api.md`; ge-5 `docs/recipes.md` calls a removed name and skips the COI mask; ge-8 a stale "splits" comment; ge-10 notebook spelling outside the form gate. Check: each red-first where a gate or test reads it; `grep -c "does not implement" docs/references.md` 0; `docs_build.py` strict passes.

### 18-18 Holm (1979) cited but absent from the references page

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: `docs/references.md`.
- 18-18: `docs/07_statistical_inference_and_nulls.md:289-291` and `jnwb/laminar/_pooled.py:218` cite Holm (1979); `docs/references.md` "Statistics" lacks it (Neon at `de328b1c`; audit a19d-08). Check: the entry, with a Crossref-verified DOI, is in `docs/references.md` and `docs_build.py` strict passes.

### 18-06 `evoked_csd_sink`: shaft ends, pooled baseline and onset floor documented

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-laminar`. Blocked by: none (ruled 2026-12-03).
Writes: `jnwb/laminar_curation.py` (docstrings only), `docs/common_mistakes.md`, `tests/test_laminar_curation*.py`.
- 18-06: on the 15-11 corpus receipt the earliest sink's onset equals the 25 ms floor in 47 of 69 probes and sits within two contacts of a shaft end in 14 of 69; `_csd` repeats end contacts (an end contact's CSD is a first difference) and z-scores against one SD pooled over contacts and times. Ruled 2026-12-03: document, pin, change no output; correction is 18-14. Check: the docstring and `docs/common_mistakes.md` state the three behaviours and their assumptions; tests pin exact outputs on a linear ramp at `smooth_um=0`, a contact-varying baseline SD and a sink starting before `onset_earliest_ms`; `git diff` shows `evoked_csd_sink` and `_csd` unchanged outside docstrings.

## Wave 2: speed, CI and form

### 19-08 Suite and test speed

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: `scripts/jnwb_suite.sh`, `tests/test_fact_gate.py`, `tests/test_notebooks.py`, `tests/test_generated_figures_are_maintained.py`.
- 19-08: a19i-01 and a19c-14 the suite runs `-n 12` with unpinned BLAS threads (host limit 11, BLAS 1); a19i-02 three docs-form files run twice; a19i-03 `test_fact_gate.py` rebuilds the fact graph per test; a19i-04 each notebook executes once per test; a19i-05 the figure fixture starts the generator on a mismatched minor. Check: `grep -c "n 12" scripts/jnwb_suite.sh` 0 and `grep -c OPENBLAS_NUM_THREADS=1 scripts/jnwb_suite.sh` 1; the full run's pass count falls by the three files' collected count (`python -m pytest --collect-only -q` on them); the byte-identity test of `tests/test_fact_gate.py` starts one builder subprocess; `unit_quality.ipynb` starts one kernel in `python -m pytest tests/test_notebooks.py -q`; on a mismatched minor `python -m pytest tests/test_generated_figures_are_maintained.py -k committed_figure` starts no generator; `--durations=3` before and after in the commit message.

### 19-09 CI and CD simplification

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: none. Blocked by: W26 for the pandas-3 trigger and the extras.
Writes: `.github/workflows/workflow.yml`, `.github/workflows/dashboard.yml`, `.github/actions/figure-font/*`, `pyproject.toml`, `scripts/ci_pytest.py`, `scripts/workflow_checks.py`, the workflow tests.
- 19-09: a19i-06 the non-blocking `test-pandas3` leg runs on `main` and tags; a19i-07 the Liberation Sans download repeats in four jobs; a19i-12 `scripts/ci_pytest.py` wraps one pytest call (deleted, C11); a19i-13 ad-hoc `pip install` lines; a19i-17 a tag-only checkout runs on every push; a19i-18 no pip cache on four jobs; a19i-19 three heredocs in the workflow. The 3.12 leg and the explicit harness step stay (C1). Check: the `test-pandas3` job's `if:` names only `workflow_dispatch` and `schedule`; `grep -rc liberation-fonts-ttf .github/workflows` 0 outside the action; `grep -rc ci_pytest .github scripts tests` 0; no workflow `pip install` line names a package outside `.[...]`; the checkout step of `qualified` carries `startsWith(github.ref, 'refs/tags/')`; test-floors, test-pandas3, build and the dashboard job set `cache: pip`; `grep -c "<<'PY'" .github/workflows/workflow.yml` 0; the publication order test passes.

### 17-133 Tests that skip on every CI leg

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: none. Blocked by: W26; 19-09 (same workflow file).
Writes: `.github/workflows/workflow.yml`, `tests/conftest.py`, the skipping tests, `artifacts/process/release_checklist.md` §3.
- 17-133: 11 skips run on no leg at the 0.2.18 tip (jax 3, torch 3, Dryad 2, omission 1, one interpreter per leg 1, `py` launcher 1; `artifacts/archive/0.2.18/release_checklist.md` §3); `workflow.yml` installs `.[test,docs,vis,wavemap]`. Check: each skip runs on one leg, fails under a `JNWB_REQUIRE_*` switch, or is declared, and closes on a PASSED line in a CI log or a declaration row.

### 19-10 Scripts simplification

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: none. Blocked by: 19-05 (same scripts).
Writes: `scripts/release_gate.py`, `scripts/release/*.py`, `scripts/_bootstrap.py`, `scripts/harness_gate.py`, `scripts/learning_gate.py`, `scripts/fact_gate.py`, `scripts/build_fact_graph.py`, `scripts/figures/*.py`, the tests that import them.
- 19-10: a19i-14 `release_gate.py` is 2466 lines; a19i-15 two gates compute the same mapping twice per run; a19i-16 and f12 the path-guard block is copied into 24 scripts and `_git` is defined repeatedly; f10 a stale path literal and the `PLANNED_SKILLS` checks; f11 per-gate wrapper boilerplate; f13 `generate_figures.py` (2719 lines) patches `default_rng` globally. Refactor rule: the touched tests pass before and after. Check: `wc -l scripts/release_gate.py` under 300; `grep -l _SCRIPTS_INIT scripts/*.py` names one file; `harness_gate.py` 22 of 22.

### 19-11 I/O speed

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-nwb-data`. Blocked by: 19-03 (same files).
Writes: `jnwb/nwb_write.py`, `jnwb/nwb_integrity.py`, `jnwb/addressing.py`, `jnwb/nwb_inspect.py`, `jnwb/nwb_events.py`, `jnwb/__init__.py`, `jnwb/_lazy_exports.py`, their tests.
- 19-11: io-02 `_rewrite_dataset` reads a dataset whole and hashes each path up to three times; io-08 one h5py read per unit for `waveform_mean`; io-09 per-row lookups disable the O(1) map; io-10 `to_dataframe()` to read five rows; io-17 four unused imports and eager submodules in `jnwb/__init__.py`. Check: outputs byte-identical on the module tests; a spy shows one `_sha256` per path per operation; `python scripts/benchmark_import.py --runs 5` cold import no slower, recorded.

### 19-12 Analysis speed

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: per module. Blocked by: W29 (frozen `cross_area_coherence`, `granger`, `cluster_permutation_test`, `bin_spikes`).
Writes: `jnwb/spectral/_coupling.py`, `jnwb/tfr.py`, `jnwb/connectivity/_granger.py`, `jnwb/connectivity/_psi.py`, `jnwb/connectivity/_information.py`, `jnwb/connectivity/_trials.py`, `jnwb/connectivity/_transfer_entropy.py`, `jnwb/statistics/*.py`, `jnwb/permutation.py`, `jnwb/trajectory.py`, `jnwb/spiking.py`, `jnwb/rsa.py`, `jnwb/tfr_accumulator.py`, `jnwb/laminar_curation.py`, `jnwb/laminar/*.py`, `jnwb/jrsa/_metrics.py`, `jnwb/wavemap.py`, `jnwb/decoding.py`, `artifacts/process/frozen_validated.json`, tests.
- 19-12: A6 coherence surrogates recompute segment FFTs per pair and draw; A7 the CPU TFR runs one `fftconvolve` per frequency; A8 two Geweke implementations and an invariant restricted VAR refit per surrogate; A10, A11, A13, A14, gm-09, gm-12, gm-15, gm-22 loops the audit lists. `_vflip2` keeps parity (C4). Check: per function, outputs bit-identical or `rtol=1e-12` on fixed seeds; timings before and after in the commit message; gate 19 passes and `git diff artifacts/process/frozen_validated.json` lists each changed frozen function.

### 19-13 Complexity and duplication

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: none. Blocked by: 19-12 (same modules); W29 for `cluster_permutation_test` and `label_layers`.
Writes: `jnwb/_nwb_common.py`, `jnwb/nwb_io.py`, `jnwb/nwb_write.py`, `jnwb/statistics/_cluster.py`, `jnwb/artifact_detection.py`, `jnwb/unit_quality.py`, `jnwb/jrsa/*.py`, `jnwb/io.py`, `jnwb/connectivity/__init__.py`, `jnwb/trajectory.py`, `jnwb/addressing.py`, `jnwb/laminar/_labels.py`, `jnwb/nwb_validate.py`, `jnwb/laminar_curation.py`, `jnwb/tfr.py`, `jnwb/continuous.py`, `jnwb/compression.py`, `jnwb/nwb_integrity.py`, `jnwb/nwb_inspect.py`, `jnwb/testing/synth.py`, `jnwb/__init__.py`, `artifacts/process/frozen_validated.json`, `pyproject.toml`, tests.
- 19-13: io-14 two copies of `_version` and the repair constant; io-18, A9, gm-16, gm-24, gm-25 and jx-8 functions over C901 10, worst `cluster_permutation_test` 39; A12 one robust-z block twice; gm-14 trajectory reimplements the `_bins` helpers; gm-19 dead CuPy branches in `jrsa`; gm-23 unused imports. Refactor rule: module tests green before and after, one function per commit. Check: `ruff check --select C901 jnwb/` passes at `max-complexity = 25` in `pyproject.toml`; `grep -n "def _version" jnwb/` names one file.

### 19-14 Examples consolidated

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: none. Blocked by: W24; 19-09 and 19-10 (workflow and release-gate edits).
Writes: `examples/**`, `tests/test_examples.py`, `tests/test_tutorials.py`, `tests/test_examples_quickstart.py`, `tests/test_notebooks.py`, `docs/tutorials/*.md`, `docs/recipes.md`, `skills/jnwb-nwb-data/SKILL.md`, `scripts/figures/generate_figures.py`, `.github/workflows/workflow.yml`, `scripts/release_gate.py`, `tests/test_agents_md_recipes.py`, `tests/test_agents_md.py`, `AGENTS.md` §0 row.
- 19-14: ge-1 the example tests prepend the checkout to `sys.path`, so the installed-copy leg tests the checkout; ge-2 notebook `01_spectral_and_inference` duplicates the tutorials; ge-3 and ge-6 tutorials 03, 04, 05, 07 and 08 repeat one pipeline; ge-4 and a19d-14 tutorial 06 passes `seed=`; ge-7 three test files run the examples; ge-9 two CLI branches unrun; ge-11, ge-12, a19c-04. Check: one `tests/test_examples.py` runs every example once and asserts `jnwb.__file__` under `JNWB_EXPECTED_PACKAGE_ROOT` when set; `rg "seed=" examples/` empty.

### 19-15 README at most 60 lines

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: none. Blocked by: none (resolved as C9).
Writes: `README.md`, `tests/test_prose_sentence_length.py`.
- 19-15: `README.md` is 233 lines (a19d-03), and `tests/test_prose_sentence_length.py:34` needs at least 20 sentences on it; that floor stays for `CONTRIBUTING.md` and `docs/quickstart.md`, and `README.md` gets its own non-vacuity floor. Check: `wc -l README.md` at most 60; it keeps the `artifacts/agents.md` link (C1) and every sentence gates 8 and 13 read; `harness_gate.py` 22 of 22; a non-writer reviewer ACCEPT (public text).

### 19-16 Numerical changes page and results-change tags

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: none. Blocked by: 19-07 (gate 14 regex).
Writes: `artifacts/changelog.d/*.md`, `artifacts/archive/changelog_0.1.0-0.2.9.md`, `docs/numerical_changes.md`, `mkdocs.yml`, `scripts/numerical_changes.py`, `tests/test_changelog_fragments.py`, tests.
- 19-16: a19d-01 the 0.2.14 to 0.2.18 entries carry 2 `[results change` tags against more numeric changes; a19d-09 no page answers "what changed numerically since X" (omission's docs ask). Check: the audited count of tags is in `CHANGELOG.md` and the commit message; `docs/numerical_changes.md` is generated from the tags, newest first, and a test fails when it drifts from `CHANGELOG.md`.

### 19-17 Documentation structure

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: none. Blocked by: 19-07, 19-16 (same pages).
Writes: `docs/0*.md`, `docs/10_operation_specifications.md`, `docs/tutorials/*.md`, `docs/index.md`, `docs/architecture.md`, `docs/laminar.md`, `docs/writing_nwb.md`, `docs/common_mistakes.md`, `docs/errors.md`, `docs/unit_quality_example.md`, `docs/agents.md`, `mkdocs.yml`, `scripts/docs_form_gate.py`, `tests/test_docs*.py`.
- 19-17: a19d-06 the architecture map lists symbols `docs/api.md` already holds; a19d-10 pages of 1400 to 2000 words hold other pages' topics; a19d-11 numeric H1 prefixes against nav labels; a19d-12 `unit_quality_example.md` is a stub; S12 the router table of `skills/jnwb/SKILL.md` is copied into `docs/agents.md` (the copy in `docs/agents.md` follows the skill; no skill line changes). Check: `grep -c "^# [0-9][0-9]\." docs/*.md` 0; a sync test fails on a planted edit to one router copy; `docs_build.py` strict passes.

### 17-169 Verbosity and repetition NITs of the 0.2.17 documentation delta review

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: none. Blocked by: 19-17 (same pages).
Writes: `docs/architecture.md`, `docs/10_operation_specifications.md`, `docs/05_artifact_detection_and_repair.md`, `docs/common_mistakes.md`.
- 17-169: the wrapped-lag-phase sign rule is in three files (`docs/architecture.md:154` becomes a pointer); the agreement threshold is a constant in `docs/10_operation_specifications.md:131` and the literal 22.8 in a laminar skill reference; `docs/05_artifact_detection_and_repair.md:92` is a negation; `docs/common_mistakes.md:144` holds three conditions in one sentence. Skill lines: report only (D6). Check: each named line reads as fixed by grep, and `docs_build.py` strict passes.

### 19-18 Dashboard integrity

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: `scripts/build_dashboard.py`, `scripts/dashboard/*`, `scripts/check_dashboard_build.py`, `tests/fixtures/dashboard_data.json`, `tests/test_dashboard*.py`.
- 19-18: D1 the import KPIs render no numbers; D2 calibration cards read superseded receipts; D3 the baseline chart has no provenance; D4 internal roadmap ids reach the public page; D6 raw markdown links in two tables; D7 `verify_validations` is never called; D8 three sections missing from the schema's `required`; D12 a plural. Check: the dashboard tests pass with a red-first test per finding; `PROCESS_IDENTIFIER` and `INTERNAL_PROCESS_TERMS` find nothing in the built `data.json` user text; `build_dashboard.py` rc 0.

### 19-19 Dashboard redesign

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: none. Blocked by: 19-18 (same files); 19-08 (the test receipt it shows); shape resolved as C10.
Writes: `scripts/build_dashboard.py`, `scripts/dashboard/*`, `docs/_theme_override.css`, `scripts/jnwb_suite.sh`, `artifacts/benchmarks/performance/*`, tests.
- 19-19: D5 no test, coverage, skills or release cards; D9 two palettes, no focus rings, eight tabs; D10 a verdict literal in code and repeated file reads; D11 `app.js` is 1709 lines of `var`. Check: Playwright route tests pass with zero console errors and a visible focus ring; the six tabs render each card at 375 px and desktop width with no overlap (`match-visual-style` measurement); `wc -l scripts/dashboard/app.js` drops.

### 16-12 Dashboard real-data cards for isi_cv, WaveMAP and omission

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: none. Blocked by: 19-18 (same builder).
Writes: `artifacts/benchmarks/realdata/*`, `scripts/isi_cv_realdata_receipt.py`, `scripts/build_dashboard.py`, `tests/test_build_dashboard.py`.
- 16-12: the omission and WaveMAP receipts record jnwb calls (`jnwb_version`, `jnwb_wavemap_commit`); the isi_cv receipt is rebuilt on the 22 omission NWB files (`artifacts/benchmarks/realdata/isi_cv_recompute_receipt.json`). Check: each of the isi_cv, WaveMAP and omission receipts is committed with a non-empty `jnwb_version`, and the WaveMAP receipt with a non-empty `jnwb_wavemap_commit`; a test in `tests/test_build_dashboard.py` asserts the built page renders the three real-data cards; a reviewer ACCEPT is recorded.

## Wave 3: new API

### 17-130 Public parameter names

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: per skill. Blocked by: none (B4 ruled 2026-12-02); its frozen functions re-verify under B4.
Writes: `jnwb/**/*.py` signatures with deprecation shims, `skills/*/SKILL.md` routing rows, `artifacts/changelog.d/*.md`, `tests/test_parameter_names.py`.
- 17-130: 14 time and frequency names lack unit suffixes (36 uses), `fs` against `sampling_rate`, `window` with four meanings, bin width under two names (B4 inventory at ece566c4). Ruled scheme: `_s`, `_ms`, `_hz`, `_um` suffixes; `fs`; `bin_ms`; `window_s`; `rows`; each old name warns for one minor series. Check: a test scans `inspect.signature` of `jnwb.__all__` against the scheme; each old name warns and maps; the skill rows match (`tests/test_skills_validation.py`).

### 19-20 `compress_fp32` takes caller paths

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-nwb-data`. Blocked by: W17.
Writes: `jnwb/compression.py`, tests, `docs/repairing_nwb.md`, `skills/jnwb-nwb-data/SKILL.md`, `artifacts/changelog.d/*.md`.
- 19-20: io-03 `jnwb/compression.py:97-107` hardcodes corpus paths under `/processing/spike_train/` (fact B2) and `:692-705` raises KeyError on a standard file with another `/processing` module. Check: `compress_fp32(verify=True)` on an NWB with `/processing/ecephys/LFP` succeeds with no stdout; `grep -n spike_train jnwb/compression.py` empty; the deprecated argument warns.

### 19-21 Content fingerprint

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-nwb-data`. Blocked by: W16.
Writes: `jnwb/paths.py`, `jnwb/__init__.py`, tests, skill row.
- 19-21: omission JNWB-026: a plain copy of 22 NWB files marked omission's corpus stale (size and mtime key) and cost 1319 sidecar re-stamps; io-07 `sha256_groups` reads whole arrays, ignores attributes and accepts a bare string. Check: a copy keeps the fingerprint, an attribute edit and a value edit change it; the chunked digest equals the whole-array digest; peak memory on a 1 GB dataset stays under four chunk sizes.

### 19-22 `unit_waveforms`

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-qc`. Blocked by: W11.
Writes: `jnwb/nwb_integrity.py` or `jnwb/metadata.py`, tests, skill row.
- 19-22: io-19, omission JNWB-014: `waveform_mean` blocks out of unit order and a corrupt `waveform_mean_index` make omission read HDF5 directly (422 lines). Check: blocks equal a direct HDF5 read on a ragged fixture; a broken index raises naming `check_ragged_indices`.

### 19-23 Series unit chain

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-nwb-data`. Blocked by: W9, W10. `normalize_series_unit` raises `ValueError` until 19-33 activates `UndeclaredUnitError` (W5), which then switches it.
Writes: `jnwb/nwb_inspect.py`, `jnwb/nwb_write.py`, `jnwb/_declarations.py`, `jnwb/_lazy_exports.py`, tests, skill rows.
- 19-23: io-20, jx-2, a19c-05, omission JNWB-030: LFP is volts on two sessions and uV on a third at the same stored magnitude, and `inspect` reports no unit, conversion or offset. Check: `inspect()` returns `unit`, `conversion`, `offset` from the stored attributes (`grep -c stored_unit jnwb/nwb_inspect.py` 0); `normalize_series_unit` round-trips uV to volts with values times 1e-6; `RELATIVE_PROXY` warns.

### 19-24 `units_table` reads paths and electrode rows

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-qc`. Blocked by: W12.
Writes: `jnwb/metadata.py`, tests, skill row.
- 19-24: io-21, omission JNWB-027: `units_table` takes only an open file and drops the electrodes row, so omission rebuilds the table in three files; the peak-channel label trap (probe offset plus hardware channel) is library work. Check: `units_table(Path)` works; `electrode_row` matches the electrodes table on a two-probe fixture.

### 19-25 Bin labels

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-spiking`. Blocked by: W13, W29.
Writes: `jnwb/connectivity/_trials.py`, `jnwb/viz.py`, `jnwb/_bins.py`, binning helpers, tests, `artifacts/process/frozen_validated.json`.
- 19-25: A2, omission JNWB-024: bins are labelled at centres, so onset timing leads by half a bin; `viz.py:128-129` mislabels. Check: `label="right"` shifts labels by `bin_ms/2` exactly and leaves counts unchanged; the default output is bit-identical; `bin_spikes` re-verified (gate 19).

### 19-26 Extra band tables retired

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-lfp-spectral`. Blocked by: W32.
Writes: `jnwb/analyzers.py`, `jnwb/artifact_repair.py`, `tests/test_deprecations_0_2_17.py`, tests, `artifacts/changelog.d/*.md`.
- 19-26: A3, omission JNWB-029: `TFRAnalyzer.BANDS` (13 references) and `artifact_repair.DEFAULT_BANDS` duplicate `CANONICAL_BANDS`; ruling B7 of 2026-12-02 keeps `DEFAULT_BANDS` while omission imports it. Check: references move to `CANONICAL_BANDS`; each name warns or is removed as W32 rules, tested in `tests/test_deprecations_0_2_17.py`.

### 19-27 `causal_band_envelope`

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-lfp-spectral`. Blocked by: W14.
Writes: `jnwb/filtering.py`, tests, skill row.
- 19-27: A4, omission ask: `band_power` is acausal Welch; omission keeps a 219-line causal filter. Check: the envelope at sample t is unchanged when samples after t are changed; the reported group delay matches a planted step's measured delay within one sample.

### 19-28 Exchangeable nulls

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-statistics`. Blocked by: W15.
Writes: `jnwb/permutation.py`, private copies, tests, skill rows.
- 19-28: A5, omission ask: circular shift within trial, trial-block and matched-empty-time nulls exist only as private copies (omission keeps 226 lines). Check: each null preserves its declared invariant on a fixture (within-trial autocorrelation; block membership; empty-time match); two rng values differ, one rng reproduces; private callers' streams unchanged.

### 19-29 Small API decisions

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-statistics`. Blocked by: W18, W19, W20.
Writes: `jnwb/jrsa/*.py`, `jnwb/viz.py`, `jnwb/vis/*.py`, tests.
- 19-29: gm-01 `jrsa` documents `align` modes that refuse every mismatched shape; gm-07 multi-band `phase_slope` reports a statistic and a p from different bands; gm-08 and gm-14 literal defaults `4124` and `530.0` ms; gm-20 an unused import in `jnwb.vis`; bugs that need no ruling: gm-08 `viz` fails on list onsets, takes `target_n < 1` and has a mutable `formats` default, gm-14 `jnwb.vis.spiking` parses hex colours only. Check: each ruled behaviour and each bug has a red-first test in `tests/test_jrsa.py`, `tests/test_viz.py` or `tests/test_vis.py`; `python -m pytest tests/test_jrsa.py tests/test_viz.py tests/test_vis.py tests/test_api_surface.py -q` passes.

### 17-161 Raises coverage past the public functions' own bodies

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: none. Blocked by: 17-130 (same docstrings).
Writes: `tests/test_public_raises_documented.py`, docstrings in `jnwb/**/*.py`.
- 17-161: extended to called helpers, public-class methods and the `jnwb.paths`/`jnwb.testing` exports, the raises check fails with 162 rows (`artifacts/evidence/0.2.18/17-161_walk.md`); ruled B11 option 1: remove the walk's limits except argument guards, then add each reachable raise to its Raises section and table each unreachable one with its reason. Check: the extended test passes, and fails on each planted case B11 names.

### 19-30 Skills restructure

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: per skill. Blocked by: W21, W22, W23, W30; 19-06; wave-3 items whose rows it routes.
Writes: `skills/*/SKILL.md`, `skills/*/references/*.md`, `skills/jnwb-nwb-io/agents/openai.yaml`, `artifacts/skills/jnwb-fact-action/SKILL.md`, `artifacts/agents/*.md`, `docs/agents.md`, `docs/10_operation_specifications.md`, `tests/test_skills_validation.py`.
- 19-30: S7 laminar rows sit in `jnwb-lfp-spectral`; S8 writer rows sit in a reading skill; S9 analyzer classes, `confirmatory_compare` and four `visual_qc` functions have no row; S10 provenance rows in the router; S11 routing bullets of up to 10 lines; S14 and f14 retired terms and history in the fact-action skill and role files. Check: `test_skill_routing_signatures_match_runtime` passes; `grep -rln xflip skills/` names only `jnwb-laminar`; each `SKILL.md` within the W22 cap by `wc -w`.

## Wave 4: bridges

### 17-163 Claim accuracy findings deferred by the 0.2.17 critics

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: per skill. Blocked by: 17-130; W30 and 19-30 for the skill rows.
Writes: `docs/0*.md`, `docs/repairing_nwb.md`, `docs/laminar.md`, `docs/common_mistakes.md`, `docs/architecture.md`, `docs/coherence_and_tfr.md`, `skills/*/SKILL.md`, `skills/*/references/*.md`, `artifacts/evidence/0.2.17/claim_swarm_findings.md` (status column).
- 17-163: 38 rows in `artifacts/evidence/0.2.17/claim_swarm_findings.md`, each with its repair; rows 21, 30, 34, 64 and 68 repeat 0.2.18 items and rows 58, 59 and 64 target assembled fragments: prune them first. Check: each remaining row is repaired or marked with its reason, and `docs_build.py` strict passes.

### 19-31 Ground-truth NWB writer

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-connectivity`. Blocked by: W8.
Writes: `jnwb/testing/ground_truth.py`, `jnwb/testing/synth.py`, `jnwb/testing/nwb_fixtures.py`, tests, docs.
- 19-31: omission's positive controls (planted lag, rates, layer, phase locking) are built by hand in its tests; jx-5 the synthetic writers bypass `jnwb.write_nwb` and take `seed`; jx-7 unitless output is written as `ElectricalSeries`. Check: tests recover the planted lag (`phase_slope_index`), rate (`rate_in_window`), layer (`map_peak_channel_to_layer`) and kappa > 0 against kappa = 0 (`phase_locking_index`); two rng values differ; unitless series are `TimeSeries` with unit `RELATIVE_PROXY`; `verify_nwb(path).ok`.

### 19-32 Simulation view to NWB

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-nwb-data`. Blocked by: W7; 19-31 (provenance conventions).
Writes: the module W7 names, `jnwb/_declarations.py`, `jnwb/_lazy_exports.py`, tests, skill row.
- 19-32: jaxfne's `to_jnwb` returns a read-only view (spikes, `V_m`, proxies, contact depths 0 to 1, neuron metadata) and its own writer bypasses `jnwb.write_nwb`; proxies are `RELATIVE_PROXY` and uncalibrated; `to_jnwb_trials` returns `JnwbTrials`, written as the `trials` table when the view carries one; `Paradigm` is deferred (W7). Check: a duck-typed view writes an NWB that `verify_nwb` accepts, proxies as `TimeSeries`, spikes in `Units` as float64 s, no electrode geometry invented; a view with trials writes a `trials` table that `jnwb.events` reads; a subprocess with `sys.modules["jaxfne"] = None` passes; `grep -rn jaxfne jnwb/` names no import.

### 19-33 `jnwb.devour` core: arrays to NWB

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-nwb-data`. Blocked by: W2 to W6; W21.
Writes: `jnwb/devour/*.py`, `jnwb/_lazy_exports.py`, `jnwb/_declarations.py`, `jnwb/nwb_write.py` (and `normalize_series_unit`'s error, W10), `scripts/fact_graph/effects.py`, `docs/errors.md`, `docs/writing_nwb.md`, `artifacts/fact_stack.md` (D5, D7, D9 on W5), tests, docs, skill rows.
- 19-33: no jnwb path takes arrays from another format into NWB; the iEEG notebooks load MATLAB `.mat` with `srate` and MNE. `from_arrays(data, *, fs_hz, unit, channels, ...)` builds the file and persists through `write_nwb`. Check (devour design tests 1, 2, 3, 6, 8): uV input round-trips as volts times 1e-6 through `verify_nwb` and `validate_nwb`; events round-trip through `jnwb.events`; each W4 refusal writes nothing; the report's category is declared; `test_import_lazy.py` passes.

### 19-34 `jnwb.devour` readers: MATLAB and MNE

Release: deferred-0.2.19.
Role: jnwb-developer. Skill: `jnwb-nwb-data`. Blocked by: 19-33; W2 to W4.
Writes: `jnwb/devour/*.py`, `pyproject.toml` (extra `devour`), tests, docs.
- 19-34: `from_mat(paths, *, data_key, fs_hz, unit, channels, ...)` for v5 and v7.3 files and `from_mne(raw, ...)` for `BaseRaw`. Check (devour design tests 4, 5, 7): `savemat` v5 and h5py v7.3 fixtures equal `from_arrays` bitwise with the column-major transpose checked; an MNE `RawArray` in volts round-trips at `rtol=1e-12`, `Epochs` refused; with `sys.modules["mne"] = None` the core imports and `from_mne` raises naming the extra.
