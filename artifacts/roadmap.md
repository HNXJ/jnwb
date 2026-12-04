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
`artifacts/archive/0.2.10/todo_stack_0.2.10.md`, the stack as it stood when this file opened, or, for
items 17-144, 15-11, 16-12 and 17-129, in `git show 0eb3651e:artifacts/todo_stack.md`.

Plan of 2026-12-02 (`artifacts/rulings/2026-12-02.md`, `artifacts/process/release_plan.json`): 0.2.19 holds
the public surface, the claim repairs, CI reach and the external validations; 0.2.20 holds the repository
form, the OCMA cards and showcase files, and the last documentation pass. Rulings for 0.2.19 are asked at
its opening and those for 0.2.20 at its opening, each after the evidence it needs exists.

## Laminar validation

Ground truth for vflip2, xflip's null and the curation path. The external inputs are requested at the
0.2.18 opening; an input not delivered by the 0.2.19 closure pass is ruled closed-unavailable there, and
any public claim resting on it is cut (AGENTS.md section 11).

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|
| 12-21 | jnwb recovers a planted delay and a planted direction from a jaxfne field (validation) | The spectrum half landed (`tests/test_jaxfne_ground_truth.py`: `compute_psd` recovers the planted 10.0 Hz of jaxfne's protocol_c planar field, test commit 166d6c87; the field generator is jaxfne commit 21c99f96). The broadband test (`tests/test_jaxfne_ground_truth.py`) checks the planted direction through jnwb's `phase_slope_index`, `granger`, `granger_time_reversed`, `granger_spectral` and `granger_nonparametric`. The planted delay is checked through jnwb's segmented estimator (`jnwb/connectivity/_psi.py`: `_welch_spectra`, `_coherency`); the estimand test landed at `bc0bf57a`, reviewed ACCEPT. Ruled 2026-11-29 (Hamm, option 1): the estimand is defined on the existing API, with no new public delay function; `grep -n delay jnwb/__init__.py` still finds no delay symbol. Fact S13 is held by this item, so the cycle that holds it must close it | The owner's closure call against the original acceptance criteria (owner ruling 2026-11-25: the broadband data and tests at `8ebc4487` do not by themselves establish completion), which the 0.2.19 opening asks him to restate. Moved from 0.2.14 to 0.2.15, 0.2.16, 0.2.17 and 0.2.18 by ruling; to 0.2.19 by the plan of 2026-12-02 | deferred-0.2.19 |
| 16-12 | Dashboard real-data cards for isi_cv, WaveMAP and omission (validation) | The omission and WaveMAP receipts record jnwb calls (`jnwb_version`, `jnwb_wavemap_commit`). The isi_cv receipt is rebuilt on the 22 omission NWB files (`artifacts/benchmarks/realdata/isi_cv_recompute_receipt.json`, producer `scripts/isi_cv_realdata_receipt.py`). The lost commits that 17-144 tracked closed on 2026-12-02 (`artifacts/rulings/2026-12-02.md`; `artifacts/evidence/0.2.17/17-144_provenance.md`, section 8). Check: each of isi_cv, WaveMAP and omission has a committed receipt with no `jnwb_version` or `jnwb_wavemap_commit` field, and a reviewer ACCEPT is recorded | deferred from 0.2.17 by ruling 2026-11-30, then to 0.2.19 by the plan of 2026-12-02 | deferred-0.2.19 |
| 18-06 | `evoked_csd_sink`: shaft ends, pooled baseline and onset floor documented (validation) | On the 15-11 corpus receipt (`artifacts/benchmarks/realdata/vflip2_physiology_receipt.json`, c8b0ec14) the earliest sink's onset equals the 25 ms floor in 47 of 69 probes and its position is within two contacts of a shaft end in 14 of 69; the two references sit 1400 um apart on the primary probes. `_csd` (`jnwb/laminar_curation.py`) repeats the end contacts, so an end contact's CSD is a first difference, and z-scores every contact against one baseline SD pooled over contacts and times; an onset equal to `onset_earliest_ms` is left-censored. Ruled 2026-12-03: document, pin, change no output; correction is 18-14. Check: the docstring and `docs/common_mistakes.md` state the three behaviours and the assumptions they carry (zero potential gradient beyond each end; spatially uniform baseline variance; an onset at the floor is a bound); regression tests pin exact current outputs on three synthetic probes: a linear potential ramp at `smooth_um=0` (zero interior curvature, so any end sink comes from the first difference; the reflect-mode smoothing curves the ramp near the ends otherwise), a baseline whose SD differs across contacts, and a sink that starts before `onset_earliest_ms`; `git diff <opening SHA>..HEAD` shows `evoked_csd_sink` and `_csd` unchanged outside docstrings | Cycle order (release plan) | deferred-0.2.19 |
| 18-14 | Corrected CSD markers, measured one correction at a time (validation) | 18-06's three behaviours. Analytical CSD oracles, end-contact controls, controls with baseline SD varying across contacts, and planted-onset controls; the effect of each of the three mechanisms (boundary differentiation, contact-dependent noise normalization, onset censoring) measured alone, interactions only after; the 47 of 69 (68.1%) floor-bound onsets justify studying censoring and do not choose the replacement estimator. Ruled 2026-12-03: an explicit corrected method with a migration policy, ruled before code; a 15-11 rerun on corrected markers is a separate analysis lineage. Check: a committed producer script and its receipt give, for the uncorrected method and for each correction applied alone, the error against the analytical oracles and on each of the three control families; a proposal in `artifacts/evidence/` names the method and the migration policy | 18-06 | deferred-0.2.20 |
| 18-15 | CSD and MUAe layer-4 markers disagree (validation) | On the 15-11 primary probes the earliest CSD sink and the earliest MUAe onset sit 1400 um apart (95% CI 840 to 2000, n 13); ruled 2026-12-03 for study independent of vFLIP2. The study separates systematic marker displacement, estimation uncertainty and physiological difference, and takes neither marker as ground truth. Check: a spec in `artifacts/evidence/` naming the estimand, controls and data, how it separates the three sources, committed before the run; its controls in `tests/` (a planted displacement, a planted noise level, a planted physiological offset, each applied to either marker) pass; the receipt reports the estimand with its CI, n and provenance, and attributes the gap to the three sources without fixing either marker as the reference | 18-14's oracles, so the CSD marker's own error is known | deferred-0.2.20 |

## Public surface and claims

The open rows of the 2026-11-02 audit (eight auditors at `9fd2b4bd`), moved here by the release plan
(ruled 2026-11-05) on 2026-11-06, and the claim findings of the 0.2.17 critics. Each 2026-11-02 row's full
text: `git log -S '| P-216-NN |' -- artifacts/open_stack.md`, with the number in the Theme cell.

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|
| 17-130 | Public parameter names (from P-216-25) | 17 time and frequency parameters lack unit suffixes; `window` has four meanings and the bin concept four names; `fs` beside `sampling_rate`. Frozen functions among them need a new independent verification (goal F1, gate 19) | Hamm rules the names at the 0.2.18 opening, so 18-02 uses them; the code, with a deprecation path, runs in 0.2.19 | deferred-0.2.19 |
| 17-161 | Raises coverage past the public functions' own bodies | Extended to called helpers, public-class methods and the `jnwb.paths`/`jnwb.testing` exports, the raises check fails with 162 rows (`artifacts/evidence/0.2.18/17-161_walk.md`, test as `17-161_walk.patch`); the walk has six recorded limits. Ruled B11 option 1: remove the limits except argument guards, then add each reachable raise to its Raises section and table each unreachable one with its reason | after 17-130, whose renames rewrite the same docstrings (B11 ruled 2026-12-02) | deferred-0.2.19 |
| 17-163 | Claim accuracy findings deferred by the 0.2.17 critics | 38 rows classified for 0.2.18 in `artifacts/evidence/0.2.17/claim_swarm_findings.md` (each with its repair): docs, skill and fragment lines narrower or looser than the code where misuse is loud or immaterial. Rows 21, 30, 34, 64 and 68 repeat 0.2.18 items (17-132, 17-167, 17-164, 17-159) and rows 58, 59 and 64 target fragments assembled at 0.2.17; prune them first | after 17-130's renames; 14 of the 38 rows cite `skills/`, which Hamm rules at the 0.2.19 opening | deferred-0.2.19 |
| 17-169 | Verbosity and repetition NITs of the 0.2.17 documentation delta review | Reviewer ACCEPT on 2026-11-28 for the 11 docs and skill files changed since `a3467084`. NITs: the wrapped-lag-phase sign rule appears in `docs/architecture.md:154`, `docs/coherence_and_tfr.md:47-49` and `skills/jnwb-lfp-spectral/references/coupling.md:3` (cut the architecture cell to a pointer); the agreement threshold is named by constant in `docs/10_operation_specifications.md:131` and by the literal 22.8 in `skills/jnwb-laminar/references/motif_crossover_and_layers.md:31-34`; `docs/05_artifact_detection_and_repair.md:92` is a negation; `docs/common_mistakes.md:144` holds three conditions and two parentheticals in one sentence. The skill-file lines are Hamm's (D6): report only. Check: each named line reads as fixed by grep, and `docs_build.py` strict passes | after 17-171 and 18-04, which rewrite `docs/10_operation_specifications.md:131` | deferred-0.2.19 |
| 18-17 | Non-finite parameters past 17-164 | The 0.2.18 closure pass (Neon at `de328b1c`) found sibling parameters 17-164 left unguarded: `bandpass_filter(high_cut, order)` pass a NaN to `scipy.signal.butter`, which raises without naming it; `harmonic_analysis` and `spectral_tilt` accept an infinite `freq_range` bound and return a number; `complex_tfr(freqs=[10, nan])` raises naming `f0`. Check: each raises ValueError naming its parameter, with a test per site | Cycle order (release plan) | deferred-0.2.19 |
| 18-18 | Holm (1979) cited but absent from the references page | `docs/07_statistical_inference_and_nulls.md:289-291` and `jnwb/laminar/_pooled.py:218` cite Holm (1979); `docs/references.md` "Statistics" lacks it (Neon at `de328b1c`). Check: the entry is in `docs/references.md` and `docs_build.py` strict passes | Cycle order (release plan) | deferred-0.2.19 |
| 17-133 | Tests that skip on every CI leg (P-216-08) | the `validate` extra, torch and jax, the Dryad parity data, the Chromium theme test, omission, commit replay in a shallow checkout, GPU; `workflow.yml` installs `.[test,docs,vis,wavemap]` and sets `fetch-depth: 0` in its jobs (lines 116, 225, 309, 351). Check: each skip runs on one leg, fails under a `JNWB_REQUIRE_*` switch, or is declared, and closes on a PASSED line in a CI log | Hamm approves the tiered CI plan and rules torch, jax, GPU, omission and the Dryad reference at the 0.2.19 opening, after a skip audit of the 0.2.18 tip | deferred-0.2.19 |

## Repository form

One cycle, so the rules settle in one pass: 17-134 and 17-140 first, then 17-139 and 17-141, then the rest.

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|
| 17-134 | Rule pairs that disagree (P-216-15) | eight pairs: baseline fast-forward or stop; who writes `dev`; who edits the todo and open stacks; two lane return formats; fragments or `CHANGELOG.md`; loop letters; one-test or five-test extension; defaults in skills | Hamm, one ruling per pair, at the 0.2.20 opening; the other file then points to it | deferred-0.2.20 |
| 17-140 | One concept, two names (P-216-21) | reviewer and verifier; integrator and keeper; the retired "problem" slot in the fact-action skill; `artifacts/scratch/` against the ignored `artifacts/_temp/`; the check order (`CONTRIBUTING.md:59-66` gives pytest, harness gate, docs build; `:404-411` gives pytest, mkdocs strict, harness gate). Check: grep finds the other name only in history | after 17-134; the skill line is Hamm's | deferred-0.2.20 |
| 17-139 | `AGENTS.md` rules against jarness (P-216-20) | §8 keeps originals where jarness deletes a superseded note; §9's rule on unverified text names no scope; dead lines: the `docs/` fallback, the `problem_stack.md` pointer, the repeated reset rule | after 17-134 and 17-140; Hamm scopes §8 and §9 | deferred-0.2.20 |
| 17-141 | Flow steps with no performer or check (P-216-22) | the Seal step's "verify the sync"; the `artifacts/`-only exemption from the full suite was narrowed by ruling 2026-11-29: a push after a suite run may change only `RECEIPT_ONLY` paths, which run the stack checks (`scripts/jnwb_push.sh:3-4,35,118`, `RECEIPT_ONLY`); the `state.md` and Writes checks landed in 17-117 | after 17-134 (who writes `dev`); Hamm rules the Seal wording and whether the narrowed exemption stays | deferred-0.2.20 |
| 17-135 | Release-acceptance cites by number (P-216-16) | `CONTRIBUTING.md:110`, `goal.md:22,25`, `release_gate.py:1544,1737,1881,2188` and the fixpoint receipt cite numbered conditions of `AGENTS.md` §11, whose text has no numbers; the numbered text is `standing.md:154-172`. Check: each "condition N" resolves where it points | `goal.md` is Hamm's; with 17-136 | deferred-0.2.20 |
| 17-136 | Stale rows in Hamm's files (P-216-17) | `standing.md:20,25,138` (corpus on `D:`, current cycle, `preflight` arity); `goal.md:19` cites absent roadmap rows and keeps the closed 0.2.14 table; joins 17-77 | Hamm's word on his files | deferred-0.2.20 |
| 17-137 | Stack form against the jarness template (P-216-18) | `state.md` ignored while check in reads it; id forms; 19 goal rows against a cap of 10; `roadmap.md` a second deferred stack; root 11 files and 9 folders against 4 and 6; "lane" has three meanings; `artifacts_check.py --status` prints 0 for every jnwb stack (a jarness defect) | Hamm rules the project form; the jarness keeper fixes `--status` | deferred-0.2.20 |

## Consumers and docs

Use of jnwb from outside: a new dataset, a downstream agent, tutorial figures. The documentation items
run last, after every cycle item that rewrites their files; 17-129 runs after them.

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|
| 17-156 | Four cardless-receipt OCMA card specs (was open row `OCMA-5`; moved here 2026-11-22) | four drafts under `artifacts/process/ocma_card_specs/`, each `STATUS: draft-awaiting-Hamm`, with their flags (release mismatch, claim class, `synth_laminar_motif` outside `jnwb.__all__`, SciPy parity wording, Welch crossings) | ruled 2026-11-22 (A4): drafts and open decisions kept; Hamm rules each before card code, at the 0.2.20 opening | deferred-0.2.20 |
| 17-102 | Showcase and calibration files nothing names | 17 of 24 `openscope_glo/scripts/` (a floor: basename matches only; the folder holds 23 `.py` files and a README) and 8 of 23 `receipts/` (823 KB) named by no tracked file; `curation_calibration_0.2.13_raw.json` (49,820 lines) named by nothing | after 17-156; deferred to 0.2.20 (`artifacts/rulings/2026-11-22.md:33`): files and references kept; the Paper2Agent-GLO figures from the Bastos lab land with it | deferred-0.2.20 |
| 17-151 | Public docs state the adopted direction (`artifacts/direction.md`) | `README.md`, `docs/index.md`, `docs/architecture.md`, `docs/agents.md` lack the AI-assisted and autonomous analysis direction; Check as in the todo stack at `7ecaf327`; `_temp_consolidated-pending` (bundle in `/mnt/f/jnwb-branch-archive/2026-12-02/`) holds a one-sentence README definition (4d92ab8f, Hamm 2026-11-15) | ruled 2026-11-22 (Hamm, provisional; `artifacts/rulings/2026-11-22.md:13`): off the release-critical path; after 18-02 (`docs/agents.md`) | deferred-0.2.20 |
| 17-162 | Documentation form findings of the 0.2.17 §11 review | `artifacts/evidence/0.2.17/r2_documentation_review.md` (none blocks): one sentence on 13 pages and one on 11 (tutorial template; one snippet); the Python and CI version sentence in `README.md:43`, `docs/install.md:9`, `docs/index.md:23`; numbered H1s of pages 02 to 10 against nav order 02, 06, 04, 05, 07, 08, 09, 03, and nav labels unlike H1s; "Analyze" group order and Tutorials after 15 Analyze pages; "X is not Y" forms; 40-word table cells in page 10; "cluster permutation" vs "cluster-based" | after 17-100, 17-151 and 17-163, which share the files | deferred-0.2.20 |
| 17-129 | Prose against the writing style | From P-216-26; landed 2026-11-23 (merge 0621da87, verifier ACCEPT on 368df360): `CONTRIBUTING.md`, `README.md`, `docs/quickstart.md` hold no sentence over 40 words by `tests/test_prose_sentence_length.py`. Left: sentences over 40 words in 8 of 12 skills and `AGENTS.md`, Hamm's files; `docs/agents.md:82-94` repeats `skills/jnwb/SKILL.md:13-25`. Check: no sentence over 40 words in the listed files, by grep; prose added in this cycle uses American spelling | Hamm's ruling D6 (release checklist section 9), at the 0.2.20 opening; runs last, after every documentation and skill edit of 0.2.18 to 0.2.20 | deferred-0.2.20 |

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

## Harness and gates

Gate reach before pruning; guards for the installed-wheel leg.

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|
