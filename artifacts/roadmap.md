# Roadmap

Work deferred past the cycles the todo stack holds, one row per item. An item moves into the
todo stack, with its full text, when its cycle opens; it is never in both files.

A row is `| id | theme | defect | waits | deferred-X.Y.Z |`: the item id, a short theme, the
defect in one line, the reason it waits (AGENTS.md section 11), and the cycle it is deferred to,
later than the declared version. `scripts/release_gate.py` STEP 0a refuses any row that breaks
this form, and `scripts/fact_gate.py` counts each row's id as a live item. Rows are grouped by theme;
within a theme they run in the order listed, dependencies first. A theme ending in `(validation)`
marks a validation, which the dashboard lists as not started.

The full text of each item carried here from the todo stack is in
`artifacts/archive/0.2.10/todo_stack_0.2.10.md`, the stack as it stood when this file opened.

## Laminar validation

Ground truth for vflip2, xflip's null and the curation path.

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|
| 12-21 | jnwb recovers a planted delay and a planted direction from a jaxfne field (validation) | The spectrum half landed (`tests/test_jaxfne_ground_truth.py`: `compute_psd` recovers the planted 10.0 Hz of jaxfne's protocol_c planar field, test commit 166d6c87; the field generator is jaxfne commit 21c99f96). The broadband test (`tests/test_jaxfne_ground_truth.py`) checks the planted direction through jnwb's `phase_slope_index`, `granger`, `granger_time_reversed`, `granger_spectral` and `granger_nonparametric`. The planted delay is checked through jnwb's segmented estimator (`jnwb/connectivity/_psi.py`: `_welch_spectra`, `_coherency`); the estimand test landed at `bc0bf57a`, reviewed ACCEPT. Ruled 2026-11-29 (Hamm, option 1): the estimand is defined on the existing API, with no new public delay function; `grep -n delay jnwb/__init__.py` still finds no delay symbol | The owner's closure call (the estimand test landed at `bc0bf57a`; open row 12-21-est left the stack in the repair after `da3f9be9`); the broadband field and its tests are at `8ebc4487`. Moved to 0.2.15 (ruled 2026-10-23: the spectrum test closes the item for 0.2.14); then 0.2.16 (ruled 2026-10-31), then 0.2.17 (ruled 2026-11-06). Requested from jaxfne 2026-11-09 (ruled that day). Owner ruling 2026-11-25: the broadband test data and tests at `8ebc4487` do not by themselves establish completion; close only when the original acceptance criteria are satisfied. Deferred to 0.2.18 by the owner's ruling of 2026-11-30 (`artifacts/rulings/2026-11-30.md`): not closed. | deferred-0.2.18 |

## Rulings, form and CI reach

The open rows of the 2026-11-02 audit (eight auditors at `9fd2b4bd`, per
the 2026-11-02 audit section of `artifacts/open_stack.md`), moved here by the release plan (ruled 2026-11-05) on
2026-11-06. Each row's full text: `git log -S '| P-216-NN |' -- artifacts/open_stack.md`, with the
number in the Theme cell.

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|
| 17-130 | Public parameter names (from P-216-25) | 17 time and frequency parameters lack unit suffixes; `window` has four meanings and the bin concept four names; `fs` beside `sampling_rate` | Hamm rules the public names (0.2.18 estimand and parameter decisions) | deferred-0.2.18 |
| 17-131 | `gaussian_smooth_rate` NaN handling (P-216-24) | no `nan_policy=` argument | Hamm rules the argument | deferred-0.2.18 |
| 17-132 | Estimand choices no ruling names (P-216-32) | response z uses `np.std` ddof 0 while Fano and CV use ddof 1 (`jnwb/spiking.py:191,980`); `detect_trial_cycles` median gap counts zero gaps (`statistics/_trials.py:33-34`); `laplacian_reference` keeps input row order, `bipolar_reference` depth order (`spectral/_reference.py:77-85` bipolar; `spectral/_reference.py:125-132,146-149` laplacian) | Hamm, one ruling each, then code | deferred-0.2.18 |
| 17-133 | Tests that skip on every CI leg (P-216-08) | the `validate` extra, torch and jax, the Dryad parity data, the Chromium theme test, omission, commit replay in a shallow checkout, GPU; `workflow.yml` installs `.[test,docs,vis,wavemap]` and sets `fetch-depth: 0` in its jobs (lines 116, 225, 309, 351). Check: each skip runs on one leg, fails under a `JNWB_REQUIRE_*` switch, or is declared, and closes on a PASSED line in a CI log | Hamm approves the tiered CI plan and rules torch, jax, GPU, omission and the Dryad reference | deferred-0.2.19 |
| 17-134 | Rule pairs that disagree (P-216-15) | eight pairs: baseline fast-forward or stop; who writes `dev`; who edits the todo and open stacks; two lane return formats; fragments or `CHANGELOG.md`; loop letters; one-test or five-test extension; defaults in skills | Hamm, one ruling per pair; the other file then points to it | deferred-0.2.21 |
| 17-135 | Release-acceptance cites by number (P-216-16) | `CONTRIBUTING.md:110`, `goal.md:22,25`, `release_gate.py:1544,1737,1881,2188` and the fixpoint receipt cite numbered conditions of `AGENTS.md` §11, whose text has no numbers; the numbered text is `standing.md:153-171`. Check: each "condition N" resolves where it points | the 0.2.21 cycle; `goal.md` is Hamm's | deferred-0.2.21 |
| 17-136 | Stale rows in Hamm's files (P-216-17) | `standing.md:20,21,23,136` (corpus on `D:`, remote branch set, current cycle, `preflight` arity); `goal.md:19` cites absent roadmap rows and keeps the closed 0.2.14 table; joins 17-77 | Hamm's word on his files | deferred-0.2.21 |
| 17-137 | Stack form against the jarness template (P-216-18) | `state.md` ignored while check in reads it; id forms; 19 goal rows against a cap of 10; `roadmap.md` a second deferred stack; root 11 files and 9 folders against 4 and 6; "lane" has three meanings; `artifacts_check.py --status` prints 0 for every jnwb stack (a jarness defect) | Hamm rules the project form; the jarness keeper fixes `--status` | deferred-0.2.21 |
| 17-138 | Tracked rules that depend on local files (P-216-19) | `scripts/jnwb_push.sh:32` runs CI helpers from `~/.claude/bin`; the mistake log is in auto memory; `memory.md:8` cites a log that is gone; verifications go to jchat. Same class as 17-101 | Hamm: vendor the helpers or name the dependency | deferred-0.2.21 |
| 17-139 | `AGENTS.md` rules against jarness (P-216-20) | §8 keeps originals where jarness deletes a superseded note; §9's rule on unverified text names no scope; dead lines: the `docs/` fallback, the `problem_stack.md` pointer, the repeated reset rule | Hamm scopes §8 and §9 | deferred-0.2.21 |
| 17-140 | One concept, two names (P-216-21) | reviewer and verifier; integrator and keeper; the retired "problem" slot in the fact-action skill; `artifacts/scratch/` against the ignored `artifacts/_temp/`; the check order (`CONTRIBUTING.md:59-66` gives pytest, harness gate, docs build; `:404-411` gives pytest, mkdocs strict, harness gate). Check: grep finds the other name only in history | the 0.2.21 cycle; the skill line is Hamm's | deferred-0.2.21 |
| 17-141 | Flow steps with no performer or check (P-216-22) | the Seal step's "verify the sync"; the `artifacts/`-only exemption from the full suite was narrowed by ruling 2026-11-29: a push after a suite run may change only `RECEIPT_ONLY` paths, which run the stack checks (`scripts/jnwb_push.sh:3-4,35,118`, `RECEIPT_ONLY`); the `state.md` and Writes checks landed in 17-117 | Hamm rules the Seal wording and whether the narrowed exemption stays | deferred-0.2.21 |

## Fact closure

Items that hold UNHELD facts; signature types before the scans and holder fixes.

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|

## Public API

Each needs Hamm's ruling before code.

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|

## NWB reading edges

Reader and integrity edge cases.

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|

## Consumers and docs

Use of jnwb from outside: a new dataset, a downstream agent, tutorial figures.

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|
| 17-151 | Public docs state the adopted direction (`artifacts/direction.md`) | `README.md`, `docs/index.md`, `docs/architecture.md`, `docs/agents.md` lack the AI-assisted and autonomous analysis direction; Check as in the todo stack at `7ecaf327` | ruled 2026-11-22 (Hamm, provisional; `artifacts/rulings/2026-11-22.md:13`): stays off the release-critical path unless evidence shows it blocks a mandatory gate; 17-99, 17-100 and 17-129 share its files | deferred-0.2.18 |
| 17-155 | Removal of the names deprecated for 0.2.18 | `TFRAnalyzer.LEGACY_VIZ_BANDS`, `DEFAULT_BANDS`, `nwb_read_io(mode=)` deprecated in 0.2.17 (17-96); five `MADELANE_*` names and `ALPHA_FDR` also warn of removal in 0.2.18 (`jnwb/visual_qc.py:23-29` for the `MADELANE_*` names, `jnwb/statistics/_analysis.py:94` for `ALPHA_FDR`; closure pass F3, 2026-11-23) | ruled 2026-11-22 for the three 17-96 names (`rulings/2026-11-22.md:35`): removal only after a check of compatibility commitments and downstream use; the five `MADELANE_*` names and `ALPHA_FDR` have no ruling on that condition | deferred-0.2.18 |
| 17-159 | One threshold refusal for both depth classifiers | `classify_layer_from_depth` refuses a NaN, Inf or negative `threshold` (507e4cfb); `enrich_units_dataframe` takes the same `threshold` and still gives 'Unknown' per unit for NaN (`addressing.py` calls `_depth_class_from_row` without `_refuse_bad_depth_arguments`) | refusing it there changes a public function's output and its `depth_unit` refusal; an estimand-parameter decision of the 0.2.18 cycle | deferred-0.2.18 |
| 17-160 | One home for the coherency normalization | `_psi_leave_one_out` (`jnwb/connectivity/_psi.py:109-113`) retypes `_coherency`'s `sxy / sqrt(sxx * syy)` with its zero guard on leave-one-out means; a shared normalizer over given means keeps one rule (found by the 17-94 survey verifier, 2026-11-23) | `_psi_leave_one_out` feeds the PSI null; a change reruns its tests and any receipt that hashes it | deferred-0.2.18 |
| 17-161 | Raises coverage past the public functions' own bodies | `tests/test_public_raises_documented.py` (17-128) checks the 163 functions in `jnwb.__all__` and their nested helpers; exceptions raised by called module helpers, 5 public-class methods (`ExecutionRecord.__post_init__`) and the 45 names exported by `jnwb.paths` and `jnwb.testing` outside `jnwb.__all__` (28 of them functions) are unchecked (verifier, 2026-11-23); `assert_mergeable` needs a skill row first | Hamm's skill row for `assert_mergeable` | deferred-0.2.18 |
| 17-162 | Documentation form findings of the 0.2.17 §11 review | `artifacts/evidence/0.2.17/r2_documentation_review.md` (none blocks): one sentence on 13 pages and one on 11 (tutorial template; one snippet); the Python and CI version sentence in `README.md:43`, `docs/install.md:9`, `docs/index.md:23`; numbered H1s of pages 02 to 10 against nav order 02, 06, 04, 05, 07, 08, 09, 03, and nav labels unlike H1s; "Analyze" group order and Tutorials after 15 Analyze pages; "X is not Y" forms; 40-word table cells in page 10; "cluster permutation" vs "cluster-based" | 17-99 and 17-100 share the files | deferred-0.2.18 |
| 17-163 | Claim accuracy findings deferred by the 0.2.17 critics | 38 rows classified deferred-0.2.18 in `artifacts/evidence/0.2.17/claim_swarm_findings.md` (each with its repair): docs, skill and fragment lines narrower or looser than the code where misuse is loud or immaterial | none; each row carries its repair | deferred-0.2.18 |
| 17-164 | Six NaN-guard sites listed as open defects | `tests/test_nan_passes_sign_guard_scan.py:45-58` allow-lists seven entries: six sites where NaN passes a sign guard, each refused later with an unnamed error and none returning output, and `_zflip` n_surrogates, refused in the same test (closure pass F5, probe) | refusing by name changes six error messages | deferred-0.2.18 |
| 17-156 | Four cardless-receipt OCMA card specs (was open row `OCMA-5`; moved here 2026-11-22) | four drafts under `artifacts/process/ocma_card_specs/`, each `STATUS: draft-awaiting-Hamm`, with their flags (release mismatch, claim class, `synth_laminar_motif` outside `jnwb.__all__`, SciPy parity wording, Welch crossings) | ruled 2026-11-22 (A4): drafts and open decisions kept; Hamm rules each before card code | deferred-0.2.20 |
| 17-102 | Showcase and calibration files nothing names | 17 of 24 `openscope_glo/scripts/` (a floor: basename matches only) and 8 of 23 `receipts/` (823 KB) named by no tracked file; `curation_calibration_0.2.13_raw.json` (49,820 lines) named by nothing | deferred to 0.2.20 (`artifacts/rulings/2026-11-22.md:33`): files and references kept | deferred-0.2.20 |
| 17-166 | Interval-table fallback written twice | The `("trials", "epochs", "invalid_times")` attribute fallback is written in `_interval_tables` (`jnwb/nwb_events.py`) and in the loop at `jnwb/nwb_inspect.py:1204-1210`, found by the 17-165 reviewer, 2026-11-24. Check: `grep -n '"invalid_times"' jnwb/*.py` returns one site, `nwb_inspect` imports the shared helper, and the 55 tests in `tests/test_nwb_events.py` and the inspect tests stay green. Writes: `jnwb/nwb_events.py`, `jnwb/nwb_inspect.py`. Role: jnwb-developer; lane: new `_temp_` lane from `dev`. | none; does not block 0.2.17 | deferred-0.2.18 |
| 17-167 | Non-blocking findings of the 22a2aa68 closure pass | `artifacts/evidence/0.2.17/closure_22a2aa68.md`, rows N1 to N4. N1: `README.md:22` says "label permutation requires an exchangeability scheme", but `cluster_permutation_test` defaults `scheme` (`jnwb/statistics/_cluster.py:130-131`); Hamm's wording or the one-clause repair closes it. N2 (self-tests of `jnwb/artifact_repair.py` and `jnwb/onset_fitting.py` removed in 8af1c58d; closure row N2 names `jnwb/visual_qc.py` in error, since `8af1c58d` removed no self-test there) and N3 (`jnwb.statistics` re-exports) are repaired by fragments `self-tests-0217.removed.md` and `statistics-namespace.breaking.md`; N4 is repaired: the float32 fragment names no `nwb_events.py`. Check: `grep -n "exchangeability" README.md` (N1). Writes: `README.md` (N1 only, Hamm's wording). | N1 waits on Hamm's wording decision | deferred-0.2.18 |
| 17-169 | Verbosity and repetition NITs of the 0.2.17 documentation delta review | Reviewer ACCEPT on 2026-11-28 for the 11 docs and skill files changed since `a3467084`, no blocking finding. NITs: the wrapped-lag-phase sign rule appears in `docs/architecture.md:154`, `docs/coherence_and_tfr.md:47-49` and `skills/jnwb-lfp-spectral/references/coupling.md:3` (cut the architecture cell to a pointer); the agreement threshold is named by constant in `docs/10_operation_specifications.md:131` and by the literal 22.8 in `skills/jnwb-laminar/references/motif_crossover_and_layers.md:31-34` (one form; move the clause out of the spec cell); `docs/05_artifact_detection_and_repair.md:92` is a negation (optional: "Call once per condition."); `docs/common_mistakes.md:144` holds three conditions and two parentheticals in one sentence (split it). The skill-file lines are Hamm's (D6): report only. Check: each named line reads as fixed by grep, and `docs_build.py` strict passes. | none | deferred-0.2.18 |
| 17-170 | `release_gate.py` imports its fragment list from the editable install | Found 2026-11-28 at `90c42013`: `unassembled_fragments` (`scripts/release_gate.py:2081`) imports `scripts.assemble_changelog` after `sys.path.append(REPO_ROOT)`, so the editable install's `/mnt/e/repos/jnwb` (`__editable__.jnwb-0.2.16.pth`) wins and `FRAGMENT_DIR` names the main tree. From a clone, STEP 0a raises `ValueError` at `relative_to`; the ruled workaround `PYTHONPATH=<tree>` (checklist A5) avoids it. A fix may not insert at `sys.path[0]`: the comment at `scripts/release_gate.py:54` records why. Check: from a clone with no `PYTHONPATH`, `scripts/release_gate.py` STEP 0a prints no traceback and lists the clone's `artifacts/changelog.d` fragments, as `git ls-tree` does. | none | deferred-0.2.18 |
| 17-171 | Laminar: the `18 of 100` figure | docs/10_operation_specifications.md:131, jnwb/laminar/_vflip2.py:288, jnwb/laminar_curation.py:421, skills/jnwb-laminar/references/motif_crossover_and_layers.md:31 and skills/jnwb-lfp-spectral/references/laminar_depth.md:5 state that `omega_cut` 6 accepts 18 of 100 noise-only probes. No receipt holds 18: the nuisance default cell (`artifacts/evidence/0.2.13/vflip2_nuisance.md`) and the 0.2.17 changelog state 24 of 100. Ruling 2026-10-19 item 15-19 and G-01 asked for 18. Ruling 2026-11-30 keeps the conflict open. | Owner decision: correct the five sites to 24 of 100, or ratify 18 with a receipt. | deferred-0.2.18 |

## Harness and gates

Gate reach before pruning; guards for the installed-wheel leg.

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|
