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
item 17-129, in `git show 0eb3651e:artifacts/todo_stack.md`.

Plan of 2026-12-02 (`artifacts/rulings/2026-12-02.md`, `artifacts/process/release_plan.json`), widened for
0.2.19 on 2026-12-04 (`artifacts/rulings/2026-12-04.md`): 0.2.19 is in the todo stack; 0.2.20 holds the
repository form, the OCMA cards and showcase files, the CSD marker studies and the last documentation pass.
Rulings for 0.2.20 are asked at its opening, after the evidence it needs exists.

## Laminar validation

Ground truth for the CSD and MUAe layer markers, after 18-06 documents the current CSD marker.

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|
| 18-14 | Corrected CSD markers, measured one correction at a time (validation) | 18-06's three behaviours. Analytical CSD oracles, end-contact controls, controls with baseline SD varying across contacts, and planted-onset controls; the effect of each of the three mechanisms (boundary differentiation, contact-dependent noise normalization, onset censoring) measured alone, interactions only after; the 47 of 69 (68.1%) floor-bound onsets justify studying censoring and do not choose the replacement estimator. Ruled 2026-12-03: an explicit corrected method with a migration policy, ruled before code; a 15-11 rerun on corrected markers is a separate analysis lineage. Check: a committed producer script and its receipt give, for the uncorrected method and for each correction applied alone, the error against the analytical oracles and on each of the three control families; a proposal in `artifacts/evidence/` names the method and the migration policy | 18-06 | deferred-0.2.20 |
| 18-15 | CSD and MUAe layer-4 markers disagree (validation) | On the 15-11 primary probes the earliest CSD sink and the earliest MUAe onset sit 1400 um apart (95% CI 840 to 2000, n 13); ruled 2026-12-03 for study independent of vFLIP2. The study separates systematic marker displacement, estimation uncertainty and physiological difference, and takes neither marker as ground truth. Check: a spec in `artifacts/evidence/` naming the estimand, controls and data, how it separates the three sources, committed before the run; its controls in `tests/` (a planted displacement, a planted noise level, a planted physiological offset, each applied to either marker) pass; the receipt reports the estimand with its CI, n and provenance, and attributes the gap to the three sources without fixing either marker as the reference | 18-14's oracles, so the CSD marker's own error is known | deferred-0.2.20 |

## Repository form

One cycle, so the rules settle in one pass: 17-134 and 17-140 first, then 17-139 and 17-141, then the rest.

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|
| 17-134 | Rule pairs that disagree (P-216-15) | eight pairs: baseline fast-forward or stop; who writes `dev`; who edits the todo and open stacks; two lane return formats; fragments or `CHANGELOG.md`; loop letters; one-test or five-test extension; defaults in skills | Hamm, one ruling per pair, at the 0.2.20 opening; the other file then points to it | deferred-0.2.20 |
| 17-140 | One concept, two names (P-216-21) | reviewer and verifier; integrator and keeper (the fact-action skill's retired "problem" slot is 19-30's, S14); `artifacts/scratch/` against the ignored `artifacts/_temp/`; the check order (`CONTRIBUTING.md:59-66` gives pytest, harness gate, docs build; `:404-411` gives pytest, mkdocs strict, harness gate). Check: grep finds the other name only in history | after 17-134; the skill line is Hamm's | deferred-0.2.20 |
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
| 16-12 | Dashboard real-data cards for `isi_cv`, WaveMAP and `omission` | `isi_cv_recompute_receipt.json` is preserved as current-version equivalence (`0e06993c`/`9980f58d`/`5fa63dd3` historical provenance remains lost); canonical WaveMAP receipts (`wm_receipt.json`, `wmqc_receipt.json`, `wmpos_receipt.json`) live in `omission`; no real-data card builder or `omission` receipt of record is designated in `jnwb`, and the prior `todo_stack.md` check contradicted `cad3f5b6` vs `4ea5b17e`. Check: resolve per-card evidence-class specs prospectively (current-version equivalence vs cross-repository pinned reference), add card rendering and tests in `scripts/build_dashboard.py` and `tests/test_build_dashboard.py` | deferred 2026-12-06 (`artifacts/rulings/2026-12-06.md`, R2) alongside `17-156` OCMA card specs | deferred-0.2.20 |
| 17-102 | Showcase and calibration files nothing names | 17 of 24 `openscope_glo/scripts/` (a floor: basename matches only; the folder holds 23 `.py` files and a README) and 8 of 23 `receipts/` (823 KB) named by no tracked file; `curation_calibration_0.2.13_raw.json` (49,820 lines) named by nothing | after 17-156; deferred to 0.2.20 (`artifacts/rulings/2026-11-22.md:33`): files and references kept; the Paper2Agent-GLO figures from the Bastos lab land with it | deferred-0.2.20 |
| 17-151 | Public docs state the adopted direction (`artifacts/direction.md`) | `README.md`, `docs/index.md`, `docs/architecture.md`, `docs/agents.md` lack the AI-assisted and autonomous analysis direction; Check as in the todo stack at `7ecaf327`; `_temp_consolidated-pending` (bundle in `<branch-archive>/2026-12-02/`) holds a one-sentence README definition (4d92ab8f, Hamm 2026-11-15) | ruled 2026-11-22 (Hamm, provisional; `artifacts/rulings/2026-11-22.md:13`): off the release-critical path | deferred-0.2.20 |
| 17-162 | Documentation form findings of the 0.2.17 §11 review | `artifacts/evidence/0.2.17/r2_documentation_review.md` (none blocks): one sentence on 13 pages and one on 11 (tutorial template; one snippet); the Python and CI version sentence in `README.md:43`, `docs/install.md:9`, `docs/index.md:23`; "X is not Y" forms; 40-word table cells in page 10; "cluster permutation" vs "cluster-based" (the H1 prefixes and nav order are 19-17's) | after 17-151 and 17-163, which share the files | deferred-0.2.20 |
| 17-129 | Prose against the writing style | From P-216-26; landed 2026-11-23 (merge 0621da87, verifier ACCEPT on 368df360): `CONTRIBUTING.md`, `README.md`, `docs/quickstart.md` hold no sentence over 40 words by `tests/test_prose_sentence_length.py`. Left: sentences over 40 words in 8 of 12 skills and `AGENTS.md`, Hamm's files. Check: no sentence over 40 words in the listed files, by grep; prose added in this cycle uses American spelling | Hamm's ruling D6 (release checklist section 9), at the 0.2.20 opening; runs last, after every documentation and skill edit of 0.2.18 to 0.2.20 | deferred-0.2.20 |

## Public API

Each needs Hamm's ruling before code.

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|
| 19-35 | Eye-timed trial events (omission JNWB-021, JNWB-028) | Trial times are event-code times only; the reward pulse lags code 40 by 2 to 130 ms per session, so reward-edge pairing is ambiguous; omission asks for fixation acquisition, break onset and reward pulse beside the code times (`artifacts/evidence/0.2.19/audit_0.2.19.md`, omission input 1e). Check: a ruled spec names the event columns and their source channel; a test recovers planted pulse lags | omission's spec of the channel conventions (fact B2: no corpus convention in jnwb), then Hamm names the API | deferred-0.2.20 |
| 19-36 | Gaze-break onset (omission JNWB-023) | omission's candidate `scripts/gz_gaze_break.py` has no library form; `gaze_departure_onsets` covers departure only | omission's spec and the 0.2.19 repair of `gaze_departure_onsets` (19-03, io-12), then Hamm names the API | deferred-0.2.20 |
| 19-37 | Cross-validated functional clustering (omission JNWB-031) | omission cites Jamali et al. (eLife RP102702); jnwb has WaveMAP clustering of waveforms and no cross-validated clustering of response profiles | omission's estimand spec, then Hamm names the API | deferred-0.2.20 |
