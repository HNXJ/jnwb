# 0.2.18

Items are deleted when done, never ticked; git, `CHANGELOG.md` and the receipts hold history. 0.2.17
closed on 2026-12-02 (tag `v0.2.17`, `739f2302`; tag CI/CD run 46790150334 success, TestPyPI and PyPI
verified, `release_gate.py --published` rc 0 with STEP 0d checked). Items run in the order listed.

Plan (ruled 2026-12-02, `artifacts/rulings/2026-12-02.md`): the work the plan held for 0.2.18 to 0.2.21 divided
across 0.2.18, 0.2.19 and 0.2.20, a third each (43 units), in dependency order; `artifacts/process/release_plan.json` holds it
and the roadmap holds the 0.2.19 and 0.2.20 rows. Issue 46 and pull request 47 open the cycle; branch
convergence (`AGENTS.md` §13) outranks every item but a blocker. Every block runs PREE+GDSS (`AGENTS.md` §3).

Owner rulings asked at the opening, in one message: the `skills/jnwb/SKILL.md` wording line (18-01); issue 46 Q1, Q2
and the names of (a) and (b) (18-02); the dashboard workflow (18-03); vFLIP2 algorithm work or a narrowed
claim, and 24 or 18 (18-04, 17-171); D4 (17-101, 17-138), D5 (17-100); 17-131; 17-132 (three); 17-159;
17-161's skill row; 17-167's wording; the frozen-function changes of 17-132 and 17-155 (goal F1); the
17-130 names, so 18-02 uses them; the external requests for 17-144 and 15-11. Asked after evidence:
17-155's removal condition, after its downstream-use check.

## How this stack is executed

| Rule | Why |
|---|---|
| `AUTONOMY: max` unless an item says otherwise (`AGENTS.md` §12) | actor and critic sequence the work |
| One item per packet (`artifacts/agents/jnwb-developer.md`); a lane is one linked worktree (`scripts/verify_lane.py` refuses a clone) and one worker; up to three lanes at once; a lane's items run in the order listed | lanes share no file, so they merge without conflict |
| A public signature, an estimand or a skill line goes to Hamm before code, batched in one message per wave; Haiku implements a ruled signature and never chooses one | public API and skills are Hamm's |
| A packet reproduces its bullet first, writes the failing test, then the fix; a `reviewer` that did not write it verifies; the integrator commits, owns the stacks, `CHANGELOG.md` and `docs/api.md` | the actor is never the verifier |
| Wave barrier: `python scripts/harness_gate.py`, the full suite at the tip, push. `dev` runs no remote CI (ruled 2026-11-28); CI is read at the finalized candidate before PyPI (agenda 2026-11-29) | the local stamp is the `dev` gate |

Item fields: `Release`, `Role`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

### 18-01 Content of the deleted branches

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: none. Blocked by: none; the `skills/jnwb/SKILL.md` line is Hamm's (D6).
Writes: `artifacts/agents/jnwb-developer.md`, `artifacts/agents/verifier.md`, `artifacts/skills/jnwb-review/SKILL.md`, `README.md`, `artifacts/skills/jnwb-fact-action/SKILL.md`, `docs/agents.md`, `docs/execution.md`, `docs/reading_nwb.md`, `skills/jnwb/SKILL.md`.
- 18-01: on 2026-12-02 the remote held eight `_temp_*` branches; all eight were deleted that day after thin bundles to `/mnt/f/jnwb-branch-archive/2026-12-02/` (`git bundle verify` rc 0 each; prerequisite: each branch's merge base with `dev`), on Hamm's branch-debt order of 2026-12-01. Four held nothing `dev` lacks (`_temp_orph`, `_temp_17-104-fact-graph-split`, `_temp_17-158-kernel-port`, `_temp_ocma_jn2`). Four did: `_temp_rc-integration` (tip 5b0d2402: one precedence test, which lands through 17-166); `_temp_mainjnwb_handoff` (b82e19df: 12 lines of agent and review-skill text; the handoff notes and checklist snapshot drop); `_temp_docs-skills-cleanup` (438ce74e: eight one-line wording edits); `_temp_consolidated-pending` (d1f7330f: the OCMA-8 record, pilot not executed, stays in its bundle; its README sentence goes to 17-151; its C901 step drops, `dev` runs C901 on one leg, e6106d13). Check: each named piece is on `dev` (fetched from its bundle, reviewed) or ruled dropped, and `git ls-remote --heads origin` lists `dev`, `gh-pages` and `main` only.

### 18-02 Issue 46 and pull request 47

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: `jnwb-laminar`. Blocked by: Hamm's answers to issue 46 and the names of (a) and (b) (goal F2: a new public symbol enters only by a ruling that names it); the wave-A ruling on parameter names.
Writes: `jnwb/laminar/*.py`, `jnwb/__init__.py`, `tests/test_laminar_pooling.py`, `docs/agents.md` (Q1), `skills/jnwb-laminar/SKILL.md` routing rows, `artifacts/changelog.d/*.added.md`.
- 18-02: issue 46 (2026-11-29) asks whether `docs/agents.md` links the Bastos lab's MCP analysis agent (`vysha-exe/vFLIP-GLO`, branch `agent/analysis-mcp`), and whether two generic pieces enter jnwb: (a) resampling per-probe depth profiles onto a common grid relative to a crossover; (b) a pooled laminar contrast with within-probe shuffles and a per-probe sign test. Pull request 47 copies the agent under `contrib/` (13 files, +3026) and says not for merge: it imports the website pipeline and holds condition code (B1, B2). Check: issue 46 answered and closed; pull request 47 closed with a pointer to the answer; each admitted function has a synthetic-ground-truth test, an `api.md` entry and a routing row that `tests/test_skills_validation.py` binds.

### 17-170 The release tooling imports another checkout's code

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: `scripts/release_gate.py`, `scripts/bump_version.py`, `scripts/build_dashboard.py`, `tests/test_release_gate_imports.py`.
- 17-170 (17-172 folded in, 2026-12-02): `scripts/release_gate.py:53-54` and `:2087-2088` append the checkout root to `sys.path` (`:54`: never insert(0), for pytest's `pythonpath`), so an editable install of another checkout wins. Found 2026-11-28 at `90c42013` and again 2026-12-01 at `739f2302`: under a venv whose `__editable__.jnwb-0.2.16.pth` names `/mnt/e/repos/jnwb`, STEP 0a in a clone raised ValueError at `:2091` (`relative_to`); `PYTHONPATH=<clone>` (checklist A5) avoids it. `bump_version.py:25` and `build_dashboard.py:77` append the same way. Check: `tests/test_release_gate_imports.py` puts a decoy `scripts` package first on `sys.path` and asserts `unassembled_fragments(copy)` reads `<copy>/artifacts/changelog.d`; from a clone with no `PYTHONPATH`, STEP 0a prints no traceback.

### 18-03 Dashboard currency

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: none. Blocked by: Hamm re-enables `.github/workflows/dashboard.yml` on GitHub or rules the dashboard retired; 17-170 (`build_dashboard.py:77`).
Writes: `artifacts/process/release_plan.json`; `scripts/build_dashboard.py` if the build fails at the tip.
- 18-03: `dashboard.yml` is `disabled_manually` (`gh workflow list`, 2026-12-02); its last run, 43462038160 on 2026-11-13 at 9252d0cd, is what the dashboard serves, so the page predates 0.2.17 and this plan. Check: `python scripts/build_dashboard.py --out <dir>` passes at the tip, and the dashboard run on the 0.2.18 `main` push succeeds at that commit.

### 17-171 vFLIP2: the `18 of 100` figure

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: `jnwb-laminar`. Blocked by: Hamm: correct the five sites to 24 of 100, or keep 18 with a current receipt; the two skill lines are Hamm's.
Writes: `docs/10_operation_specifications.md`, `jnwb/laminar/_vflip2.py`, `jnwb/laminar_curation.py`, `skills/jnwb-laminar/references/motif_crossover_and_layers.md`, `skills/jnwb-lfp-spectral/references/laminar_depth.md`.
- 17-171: those five files (`docs/10_operation_specifications.md:131`, `_vflip2.py:288`, `laminar_curation.py:421`, `motif_crossover_and_layers.md:31`, `laminar_depth.md:5`) state that `omega_cut` 6 accepts 18 of 100 noise-only probes. 18 is the 0.2.12 receipt (`artifacts/evidence/0.2.12/vflip2_simulation.md:21`, null 100, accepted 18); the 0.2.13 nuisance default cell (`artifacts/evidence/0.2.13/vflip2_nuisance.md`) and the 0.2.17 changelog state 24 of 100. Ruling 2026-10-19 (15-19, G-01) asked for 18; ruling 2026-11-30 keeps the conflict open. Check: the five sites state one figure, and the receipt they cite computes it at the current code.

### 18-04 vFLIP2 acceptance and its receipts

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: `jnwb-laminar`. Blocked by: Hamm: algorithm work or a permanently narrowed claim; 17-171.
Writes: `docs/10_operation_specifications.md`, `docs/laminar.md`, `scripts/vflip2_*.py` and their receipts `artifacts/evidence/0.2.13/vflip2_*`, `tests/test_calibration_hash_walker.py`.
- 18-04: vFLIP2 misses its acceptance, recovery 29 of 100 against at least 90 and null 24 of 100 against at most 5 (`artifacts/rulings/2026-11-30.md`, "Not deferral; not validation"). Open in that ruling: the nuisance receipt's "Planted recovery 32 of 100" against recovery 29 of 100, and the rng-default sentence of `docs/10_operation_specifications.md`. Open in `artifacts/rulings/2026-11-29.md`: `tests/test_calibration_hash_walker.py:46` globs only `scripts/calibrate_*.py`, so the nuisance and recovery receipts get no currency check there. Check: the ruling recorded; each public vFLIP2 sentence states the measured rates or the narrowed claim; one label per count in the nuisance receipt; a test fails when a vFLIP2 receipt's producer changes and the receipt does not.

### 17-166 Interval-table fallback written twice

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: `jnwb/nwb_events.py`, `jnwb/nwb_inspect.py`, `tests/test_nwb_events_inmem.py`.
- 17-166: the `("trials", "epochs", "invalid_times")` attribute fallback is written in `_interval_tables` (`jnwb/nwb_events.py`) and in the loop at `jnwb/nwb_inspect.py:1204-1210` (found by the 17-165 reviewer, 2026-11-24). `_temp_rc-integration` (bundle in `/mnt/f/jnwb-branch-archive/2026-12-02/`) holds the same dedupe and one test `dev` lacks, an intervals entry named `trials` against the trials table (`test_an_intervals_entry_named_trials_wins_as_on_disk`). Check: `grep -n '"invalid_times"' jnwb/*.py` returns one site, `nwb_inspect` imports the shared helper, the precedence test lands, and the tests in `tests/test_nwb_events.py` and the inspect tests stay green.

### 17-160 One home for the coherency normalization

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: `jnwb/connectivity/_psi.py`, `tests/test_psi_normalizer.py`.
- 17-160: `_psi_leave_one_out` (`jnwb/connectivity/_psi.py:109-113`) retypes `_coherency`'s `sxy / sqrt(sxx * syy)` with its zero guard on leave-one-out means (found by the 17-94 survey verifier, 2026-11-23); it feeds the PSI null. Check: one normalizer over given means serves both, the PSI tests pass unchanged, and every receipt that hashes `_psi.py` is regenerated or shown unaffected.

### 17-164 Six NaN-guard sites listed as open defects

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: `jnwb/filtering.py`, `jnwb/spectral/_psd.py`, `jnwb/tfr.py`, `tests/test_nan_passes_sign_guard_scan.py`.
- 17-164: `tests/test_nan_passes_sign_guard_scan.py:45-58` allow-lists seven entries: six sites where NaN passes a sign guard (`bandpass_filter` low_cut; `notch_filter` freq and q; `_psd` nw; `tfr` n_cycles and coi_sigma), each refused later with an unnamed error and none returning output, and `_zflip` n_surrogates, refused in the same test (closure pass F5). Check: each of the six refuses NaN by parameter name, and the allow-list holds only `_zflip`.

### 17-161 Raises coverage past the public functions' own bodies

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: none. Blocked by: Hamm's skill row for `assert_mergeable`.
Writes: `tests/test_public_raises_documented.py`.
- 17-161: `tests/test_public_raises_documented.py` (17-128) checks the 163 functions in `jnwb.__all__` and their nested helpers; exceptions raised by called module helpers, 5 public-class methods (`ExecutionRecord.__post_init__`) and the 45 names `jnwb.paths` and `jnwb.testing` export outside `jnwb.__all__` (28 of them functions) are unchecked (verifier, 2026-11-23). Check: the test covers those three sets, and a planted undocumented raise in a called helper fails it.

### 17-159 One threshold refusal for both depth classifiers

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: none. Blocked by: Hamm (it changes a public function's output).
Writes: `jnwb/addressing.py`, `tests/test_addressing.py`, `artifacts/changelog.d/*.changed.md`.
- 17-159: `classify_layer_from_depth` refuses a NaN, Inf or negative `threshold` (507e4cfb); `enrich_units_dataframe` takes the same `threshold` and still gives 'Unknown' per unit for NaN (`addressing.py` calls `_depth_class_from_row` without `_refuse_bad_depth_arguments`). Check: as ruled, `enrich_units_dataframe` refuses the same values by name, with its `depth_unit` refusal unchanged, and a changelog fragment says so.

### 17-131 `gaussian_smooth_rate` NaN handling

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: none. Blocked by: Hamm rules the argument.
Writes: `jnwb/spiking.py`, `tests/test_spiking.py`, `artifacts/changelog.d/*.added.md`.
- 17-131: `gaussian_smooth_rate` (`jnwb/spiking.py`) has no `nan_policy=` argument (P-216-24). Check: the ruled argument exists, each value has a test on a planted NaN, and the skill routing row matches `inspect.signature`.

### 17-132 Estimand choices no ruling names

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: none. Blocked by: Hamm, one ruling each; goal F1 for the frozen `bipolar_reference` and `laplacian_reference`.
Writes: `jnwb/spiking.py`, `jnwb/statistics/_trials.py`, `jnwb/spectral/_reference.py`, `tests/test_estimand_choices.py`, `artifacts/process/frozen_validated.json`.
- 17-132: response z uses `np.std` ddof 0 while Fano and CV use ddof 1 (`jnwb/spiking.py:191,980`); `detect_trial_cycles` median gap counts zero gaps (`statistics/_trials.py:33-34`); `laplacian_reference` keeps input row order, `bipolar_reference` depth order (`spectral/_reference.py:77-85` bipolar; `:125-132,146-149` laplacian) (P-216-32). Check: each ruled choice is named in the docstring and pinned by a test; a changed frozen body has a new independent verification with a killing test (gate 19).

### 17-155 Removal of the names deprecated for 0.2.18

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: none. Blocked by: a compatibility and downstream-use check first (ruling 2026-11-22, `rulings/2026-11-22.md:35`); then Hamm's removal condition for `MADELANE_*` and `ALPHA_FDR`; goal F1 for the frozen `nwb_read_io`.
Writes: `jnwb/analyzers.py`, `jnwb/artifact_repair.py`, `jnwb/nwb_io.py`, `jnwb/visual_qc.py`, `jnwb/statistics/_analysis.py`, `tests/test_deprecations_0_2_17.py`, `artifacts/changelog.d/*.breaking.md`, `artifacts/process/frozen_validated.json`.
- 17-155: `TFRAnalyzer.LEGACY_VIZ_BANDS`, `DEFAULT_BANDS` and `nwb_read_io(mode=)` were deprecated in 0.2.17 (17-96); five `MADELANE_*` names (`jnwb/visual_qc.py:23-29`) and `ALPHA_FDR` (`jnwb/statistics/_analysis.py:94`) also warn of removal in 0.2.18 (closure pass F3, 2026-11-23). Check: the downstream-use record names each consumer searched and the hits; each removed name raises AttributeError or TypeError with a test; a `.breaking.md` fragment lists them; `nwb_read_io` has a new independent verification (gate 19).

### 17-167 Non-blocking findings of the 22a2aa68 closure pass

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: none. Blocked by: Hamm's wording of `README.md:22`.
Writes: `README.md`.
- 17-167: N1 of `artifacts/evidence/0.2.17/closure_22a2aa68.md`: `README.md:22` says "label permutation requires an exchangeability scheme", but `cluster_permutation_test` defaults `scheme` (`jnwb/statistics/_cluster.py:130-131`). N2 to N4 are repaired (the `CHANGELOG.md` 0.2.17 entries). Check: `grep -n "exchangeability" README.md` returns the ruled sentence.

### 17-100 Docs and examples thinning

Release: deferred-0.2.18.
Role: docs-harness. Skill: none. Blocked by: Hamm's ruling D5 (release checklist section 9) on the three parts below.
Writes: `docs/01_architecture_and_philosophy.md`, `docs/02_paths_addressing_metadata.md`, `docs/03_representational_similarity_jrsa.md`, `docs/04_spectral_analysis_and_tfr.md`, `docs/05_artifact_detection_and_repair.md`, `docs/06_spikes_psth_and_onset_dynamics.md`, `docs/07_statistical_inference_and_nulls.md`, `docs/08_directed_connectivity_and_information.md`, `docs/09_decoding_and_visual_qc.md`, `docs/10_operation_specifications.md`, `docs/agents.md`, `docs/architecture.md`, `docs/coherence_and_tfr.md`, `docs/common_mistakes.md`, `docs/documentation_form.md`, `docs/errors.md`, `docs/execution.md`, `docs/glossary.md`, `docs/index.md`, `docs/install.md`, `docs/laminar.md`, `docs/quickstart.md`, `docs/reading_nwb.md`, `docs/recipes.md`, `docs/references.md`, `docs/repairing_nwb.md`, `docs/unit_quality_example.md`, `docs/vis.md`, `docs/writing_nwb.md`, `docs/assets/**`, `README.md`, `examples/**/*.py`, `mkdocs.yml`.
- 17-100: landed 2026-11-21 (merge 63b1874c) and 2026-11-23 (merge 6a7baf41, verifier ACCEPT on ac2c02ee). Left, each kept for a reason the verifier confirmed: the redirect stub `docs/01_architecture_and_philosophy.md` serves a published URL (readthedocs latest and stable return 200); the 10-line `sys.path` guard in 12 example scripts is required inline by `tests/test_the_suite_can_qualify_an_installed_copy.py:347-366`; figure ids skip fig22 and fig23 (file keys in `figure_registry.toml`); "labelled" stays (Q5). Check: D5 recorded, and `docs_build.py` strict passes after any ruled change.

### 17-101 Tracked rules that depend on untracked local files

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: none. Blocked by: Hamm's word on the lock-helper dependency and on the wording of the 2026-09-22 ruling (`artifacts/rulings/standing.md:20`), D4.
Writes: `artifacts/memory.md`, `artifacts/rulings/standing.md`.
- 17-101: merge 22eca3d2 (lane `7ef15176`, verifier ACCEPT) reworded five live "scratchpad" uses. Left: `standing.md:20` (corpus-access ruling) says "the scratchpad", no path; `memory.md:7` cited `C:/Users/nejath/.claude/bin/suite_lock.py` until `d84577ea` removed the path (not ruled). Check: `git grep -lE 'scratchpad|C:/Users/nejath'` over tracked rules returns only records.

### 17-138 Tracked rules that depend on local files (P-216-19)

Release: deferred-0.2.18.
Role: jnwb-developer. Skill: none. Blocked by: Hamm: vendor the helpers or name the dependency (D4, with 17-101).
Writes: `scripts/jnwb_push.sh`, `artifacts/memory.md`.
- 17-138: `scripts/jnwb_push.sh:32` runs CI helpers from `~/.claude/bin`; the mistake log is in auto memory; `memory.md:8` cites a log that is gone; verifications go to jchat. Check: a fresh clone on a machine without `~/.claude` runs `jnwb_push.sh` to its gate check, or the dependency is named in `CONTRIBUTING.md`.
