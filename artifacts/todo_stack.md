# 0.2.17

Items below marked `deferred-0.2.18` are deferred by the owner's ruling of 2026-11-30 (`artifacts/rulings/2026-11-30.md`); their text is kept, and they are not closed.

Work order, roles, gates and owner questions toward the release candidate: `artifacts/process/release_checklist.md` (sections 4 and 9). The items below hold the defects and Checks; the checklist never restates a Check.


Items are deleted when done, never ticked; git, `CHANGELOG.md` and the receipts hold history. 0.2.16
closed on 2026-11-08 (tag `v0.2.16`, `0aa220ba`; tag CI/CD run 42513450995 success, TestPyPI and PyPI
verified, GitHub release body checked by `release_gate.py` STEP 0d). Items run fastest first.

Thinning and matching from the 2026-11-02 audits, each named by SHA: seven models at `7ca5b9a6` (17-83 to 17-105) and eight auditors at `9fd2b4bd` (P-216 rows, 17-128, 17-129). Lanes form at 0.2.16's close; 17-79 (which rewrote `_xflip.py`
and `_zflip.py`) landed at e6baac97. Each item applies the jarness standards: `match-cleanup` for
removals, `match-code-style` for code, `match-writing-style` for prose, `match-visual-style` for figures.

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

### 17-144 The jaxfne isi_cv commits

Release: deferred-0.2.18.
Owner ruling 2026-11-30 (`artifacts/rulings/2026-11-30.md`): deferred, not closed; the blocker stands. Role: jnwb-developer. Skill: none. Blocked by: 17-144 (its open row `17-144-src` left the stack 2026-11-30, deferred to 0.2.18). Provenance UNKNOWN, not verified absent (2026-11-25): absent in this machine's clones and bundle tips, in the Windows user tree (13 repositories readable), and on `main-vmac` (its checked scope); origin has none. Sweep of 2026-11-25 (read-only; `/mnt/c/Windows`, the user Temp and Packages folders, the Recycle Bin and System Volume Information on each drive (Recycle Bins: no git store; System Volume Information: existence only), `/mnt/h,i,k` below depth 6, every jaxfne-named directory under `/mnt`): 340 valid repositories under Temp and Packages, 106 valid under jaxfne-named directories (the worker's count; the independent re-scan did not reproduce it, see the 17-144 evidence, section 5), and no git store holding the three SHAs. Bundles: 22 fetched to a scratch repository, none holds them; `jaxfne.bundle` (109 heads) fetches its `dev` head only: object `4d049f8c` is missing from its history although it claims a complete history, its other 108 heads were unverified until the object-level check of 2026-11-25 (evidence section 7: the pack holds 41,903 objects, none of the three). Full record: `artifacts/evidence/0.2.17/17-144_provenance.md`. `E:/cl-jnwb16e` is absent from every `/mnt` drive.
Writes: `artifacts/benchmarks/realdata/isi_cv_recompute.py`, `artifacts/benchmarks/realdata/isi_cv_recompute_receipt.json`, `artifacts/benchmarks/realdata/build_isi_cv_fixture.py`, `tests/fixtures/isi_cv_realdata_subsample.json`, `tests/test_isi_cv_realdata.py`.
- 17-144: three 16-12 commits on `E:/cl-jnwb16e` (0e06993c, 9980f58d, 5fa63dd3) for jaxfne-orchestrator.
  Observed 2026-11-12: path missing; SHAs absent from this clone and `origin`. Check: each on `dev` in that
  order, suite passes, jaxfne-orchestrator told.

### 15-11 vFLIP2 table on Andre Bastos's simulation code

Release: deferred-0.2.18.

Owner ruling 2026-11-30 (`artifacts/rulings/2026-11-30.md`): deferred, not closed. Not closed: the code is external.
Role: jnwb-developer. Skill: none. Blocked by: 15-11 (its open row `15-11-src` left the stack 2026-11-30, deferred to 0.2.18). The code is not in any repository here; its delivery is the Bastos lab's. The generator half landed in 1dbcedbf (`artifacts/evidence/0.2.13/vflip2_recovery.md`: recovery 29 of 100, matched null 24 of 100); the same table has not run on his code, under the contract in `artifacts/evidence/0.2.13/vflip2_generator_design.md`.
Writes: `artifacts/evidence/0.2.13/*vflip2*` (the Bastos table's receipts), after 15-11 closes (deferred to 0.2.18).
Check: a committed vFLIP2 table on Bastos's simulation code exists under `artifacts/evidence/0.2.13/`, produced by the contract in `vflip2_generator_design.md`, with its producer and input hashes recorded.

### 16-12 Dashboard real-data cards for isi_cv, WaveMAP and omission

Release: deferred-0.2.18.

Owner ruling 2026-11-30 (`artifacts/rulings/2026-11-30.md`): deferred, not closed. Not closed: blocked by 17-144.
Role: jnwb-developer. Skill: none. Blocked by: 17-144 (open row `17-144-src` left the stack 2026-11-30, deferred to 0.2.18); its own row `16-12-rcpt` left it the same day. The omission and WaveMAP receipts record jnwb calls (`jnwb_version`, `jnwb_wavemap_commit`); the `isi_cv` receipt is in no jnwb ref: object 9b52c5e7 (branch `claude/site-overview-326890`) is reached only by `refs/r4/heads/claude/site-overview-326890` in `/mnt/d/tmp/_temp_clone_audit/isi_scratch.git` and `/mnt/f/migrate/D/tmp/_temp_clone_audit/isi_scratch.git`; no ref, reflog or stash in `/mnt/e/repos/jnwb` or `/mnt/d/repos/jnwb` reaches it (evidence section 7).
Writes: `artifacts/benchmarks/realdata/*.json` (receipts for isi_cv, WaveMAP and omission, computed without jnwb calls, after the 17-144 blocker closes (deferred to 0.2.18)).
Check: each of isi_cv, WaveMAP and omission has a committed receipt with no `jnwb_version` or `jnwb_wavemap_commit` field, and a reviewer ACCEPT is recorded.

### 17-100 Docs and examples thinning

Release: deferred-0.2.18.

Owner ruling 2026-11-30 (`artifacts/rulings/2026-11-30.md`): deferred, not closed.
Role: docs-harness. Skill: none. Blocked by: Hamm's ruling D5 (release checklist section 9) on the three parts below; shared `docs/references.md`, `README.md` with 17-129.
Writes: `docs/01_architecture_and_philosophy.md`, `docs/02_paths_addressing_metadata.md`, `docs/03_representational_similarity_jrsa.md`, `docs/04_spectral_analysis_and_tfr.md`, `docs/05_artifact_detection_and_repair.md`, `docs/06_spikes_psth_and_onset_dynamics.md`, `docs/07_statistical_inference_and_nulls.md`, `docs/08_directed_connectivity_and_information.md`, `docs/09_decoding_and_visual_qc.md`, `docs/10_operation_specifications.md`, `docs/agents.md`, `docs/architecture.md`, `docs/coherence_and_tfr.md`, `docs/common_mistakes.md`, `docs/documentation_form.md`, `docs/errors.md`, `docs/execution.md`, `docs/glossary.md`, `docs/index.md`, `docs/install.md`, `docs/laminar.md`, `docs/quickstart.md`, `docs/reading_nwb.md`, `docs/recipes.md`, `docs/references.md`, `docs/repairing_nwb.md`, `docs/unit_quality_example.md`, `docs/vis.md`, `docs/writing_nwb.md`, `docs/assets/**`, `README.md`, `examples/**/*.py`, `mkdocs.yml`.
- 17-100: landed 2026-11-21 (merge 63b1874c): `docs/assets/jnwb_vis_sorted_heatmap.png`, the check log cut from `references.md`. 2026-11-23 (merge 6a7baf41, verifier ACCEPT on ac2c02ee): fig14 and fig18 have one home, `common_mistakes.md`; pages 06 and 08 link to it. Left, each kept for a reason the verifier confirmed: the redirect stub `docs/01_architecture_and_philosophy.md` serves a published URL (readthedocs latest and stable return 200); the 10-line `sys.path` guard in 12 example scripts is required inline by `tests/test_the_suite_can_qualify_an_installed_copy.py:347-366`; figure ids skip fig22 and fig23 (the ids are file keys in `figure_registry.toml`, AWAITING keys and committed PNGs). "labelled" stays (Q5: no conversion). Check: `docs_build.py` strict passes and each listed grep returns its one form.

### 17-101 Tracked rules that depend on untracked local files

Release: deferred-0.2.18.

Owner ruling 2026-11-30 (`artifacts/rulings/2026-11-30.md`): deferred, not closed.
Role: jnwb-developer. Skill: none. Blocked by: Hamm's word on the lock-helper dependency (the roadmap row for local-file dependencies in `artifacts/roadmap.md` does not name `suite_lock.py`; vendor the helper or name the dependency) and on the wording of the 2026-09-22 ruling (`artifacts/rulings/standing.md:20`).
Writes: `artifacts/memory.md`, `artifacts/rulings/standing.md`.
- 17-101: merge 22eca3d2 (lane `7ef15176`, verifier ACCEPT): rules cite `artifacts/agents/` roles, each tier bound to one; five live "scratchpad" concept uses reworded; `parity44.py` marked not retained. Left, live non-record hits: `standing.md:20` (corpus-access ruling) says "the scratchpad", no path. `memory.md:7` (same class as roadmap 17-138, which cites `memory.md:8`) cited `C:/Users/nejath/.claude/bin/suite_lock.py` until `d84577ea` removed the path (not yet ruled; checklist D4). Check: `git grep -lE 'scratchpad|C:/Users/nejath'` over tracked rules returns only records.

### 17-129 Prose against the writing style

Release: deferred-0.2.18.

Owner ruling 2026-11-30 (`artifacts/rulings/2026-11-30.md`): deferred, not closed.
Role: docs-harness. Skill: none. Blocked by: Hamm's word for `skills/` and `AGENTS.md` (D6, release checklist section 9). Ruled 2026-11-22 (Q5): American English for new prose; no repository-wide conversion.
Writes: `.github/CONTRIBUTING.md`, `README.md`, `docs/quickstart.md`.
- 17-129: from P-216-26. Landed 2026-11-23 (merge 0621da87, verifier ACCEPT on 368df360): `CONTRIBUTING.md`, `README.md`, `docs/quickstart.md` hold no sentence over 40 words by `tests/test_prose_sentence_length.py` (code span = one word; 16 to 0 in CONTRIBUTING); the `:39` repeat has one home. Left: sentences over 40 words in 8 of 12 skills and `AGENTS.md` (:105), Hamm's files; `docs/agents.md:82-94` repeats `skills/jnwb/SKILL.md:13-25`. Check: no sentence over 40 words in the listed files, by grep; prose added in this cycle uses American spelling.

### 17-172 The release gate imports another checkout's code

Release: deferred-0.2.18.

Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: `scripts/release_gate.py`, `scripts/bump_version.py`, `scripts/build_dashboard.py`, `tests/test_release_gate_imports.py`.
- 17-172: `scripts/release_gate.py:53-54` and `:2087-2088` append the checkout root to `sys.path` (`:54`: never insert(0), for pytest's `pythonpath`), so an editable install of another checkout comes first. On 2026-12-01 the gate, run in a clone at `739f2302` under a venv whose `__editable__.jnwb-0.2.16.pth` names `/mnt/e/repos/jnwb`, raised ValueError at `:2091` in step 0a; a probe with the gate's `sys.path` order resolved `jnwb` and `scripts.assemble_changelog` to `/mnt/e/repos/jnwb`. With `PYTHONPATH=<clone>` every step but 0d (no release before the tag) passed. Where no call raises, the gate would read the other tree (inferred); `bump_version.py:25` and `build_dashboard.py:77` append the same way. Check: `tests/test_release_gate_imports.py` puts a decoy `scripts` package first on `sys.path` and asserts `unassembled_fragments(copy)` is not None and reads `<copy>/artifacts/changelog.d`.
