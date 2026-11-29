# Blocker fixpoint receipt, 0.2.17 candidate

| Field | Value |
|---|---|
| commit | `eda7817c157e6c92f0c18b9861b9672127596604` |
| new release-blocking problems found | 0 |
| ruling | `AGENTS.md` section 11 condition 3: an independent blocker-focused pass finds no new release-blocking problem; G-04 (2026-10-19): each advertised scientific claim is checked against the deferred rows |
| scope | One full pass at `88bbc699262c5b82b0a2ec755d5952513aa8ffab`, then a delta review of each later commit up to `3389a8ff`. Since `c9fbb286` the code changed: the Python policy gate (`scripts/gates/versions.py`), the CI matrix (`.github/workflows/workflow.yml`), the Python gate tests, and the pages `README.md`, `docs/install.md`, `docs/index.md`, `.github/CONTRIBUTING.md`. The rest is under `artifacts/`. The closure pass is not re-run over the code change; the delta reviews below cover it. The Windows-drop change (`959bd87e`) had four release-blocking defects in its CI gate and documentation, found by an independent review and fixed in `f619cb4e` before this commit; they are counted in the review row below, and none is open at `3389a8ff`. Bound at `eda7817c`: the range `98a44923..eda7817c` holds the 12-21 estimand (`bc0bf57a`), the 2026-11-29 ruling and the deferred imports of `nwb_io`, `nwb_inspect` and `nwb_events` (`94066119`), with the closure-pass repairs between them. The closure pass at `eda7817c` is the one this binding relies on; no code change follows it |

## Verification

| Scope | Verified at | Verdict | New blockers |
|---|---|---|---|
| Full closure pass: advertised claims in README, `docs/` and the changelog checked against the deferred rows (15-11, 12-21, 16-12); stack consistency; changelog entries spot-checked against the code. Not run: float32 NaN conversion, ragged empty block, repair catalog refusal, electrodes-region integrity, processing-table hint, 1-D refusal text | `88bbc699` | CLEAN | 0 |
| Delta review, independent reviewer: open-stack header, A5 row and 12-21 status reconciled | `ad4e68c1` | CLEAN | 0 |
| Delta review: update-log row recording the gate receipts | `d784399` | ACCEPT | 0 |
| Delta review: 17-166 and 17-167 moved from the todo stack to the roadmap as `deferred-0.2.18`; the gate was not changed | `dcfd839` | ACCEPT | 0 |
| Delta review: roadmap wording restored after the move | `4dd60b8e` | ACCEPT | 0 |
| Delta review: 17-144 provenance record (section 7), the 16-12 wording and the store-count corrections: `3b475620`, `8a2d45eb`, `345f139`, `7605b3b3`, `18eb8af9` (artifacts only). Earlier versions were rejected for wording and fixed; the final versions were accepted | `18eb8af9` | ACCEPT | 0 |
| Delta review, independent reviewer (a fresh pass on the uncommitted set, then a delta on its three findings): reopened 17-100, 17-101 and 17-129 (todo sections restored from `d84577ea^`); 17-168 roadmap row removed; 17-99 closed on Hamm's ACCEPT and its plan items entry removed; rulings file `2026-11-25.md`; checklist and open-stack reconciled. First pass REVISE: one major (17-101 text still cited a `memory.md:7` path removed by `d84577ea`), two minor (D4 row; a rulings-file pointer to a non-existent checklist section). All three fixed; delta ACCEPT | `aa5c1083` | ACCEPT after REVISE | 0 release-blocking |
| Delta reviews, agy Neon (read-only), three rounds on the uncommitted set of this commit: 6, 3 and 2 findings. Each finding was checked against the file text before it was applied. The two final wording edits (the A5 cell and the Target cite) were checked by the dispatcher against their cited lines and were not re-reviewed | `6481d40d` | REJECT rounds, fixed; last two edits not re-reviewed | 0 release-blocking |
| Delta review, independent reviewer: artifact commits after `6481d40d`: `1b493596` (REVISE: a dangling section pointer and dropped receipts, both fixed), then `6d831d05` (ACCEPT; checklist A2 and A5 rows, sections 4, 5, 7 and 8, roadmap 17-169, the 17-144 provenance scan, the open-stack header). The last full suite is at `6554484b`: 11149 passed, 159 skipped, 36 xfailed, 0 failed, rc 0 | `6d831d05` | ACCEPT after REVISE | 0 release-blocking |
| Delta review, independent reviewer, read-only: `9ff04759` (receipt only); `90c42013` (D7 ratified; `artifacts/rulings/2026-11-28.md`; open-stack row `matrix-ci`; checklist D7 cells); `8c5212fd` (checklist A1, A5 and blocker cells; roadmap 17-170); `c9fbb286` (status line 8 and the roadmap 17-170 sentence, the two findings of the first pass, fixed). Checked: artifact-only scope; the binding rule (`release_gate.py`, `receipt_commit_violation`); the constants and the matrix conflict in `scripts/gates/versions.py`, `.github/workflows/workflow.yml:94`, `pyproject.toml:17,23-26`; the five open rows; `scripts/release_gate.py:54` and `:2081`. The reviewer could not read `step0_W.log` (outside the repository), so the STEP 0 findings rest on the dispatcher's run | `c9fbb286` | ACCEPT after REVISE | 0 release-blocking |
| Independent review, read-only, of the Windows drop (`959bd87e`): REJECT. Four release-blocking defects: (a) gate 15 fails, the CONTRIBUTING wrap put a line break inside "so a change must work"; (b) gate 8 ignored an `include` entry with no `python-version`, so a Windows or macOS include passed; (c) gate 8 did not read the test job's `runs-on`, so `runs-on: windows-latest` passed; (d) no test covered a 3.15 that exists only on another runner. Each was reproduced with a probe on a copy | `959bd87e` | REJECT, fixed in `f619cb4e` | 4 (all fixed) |
| Delta review, independent reviewer, read-only, `959bd87e..4ba00985` (`f619cb4e` fixes; `4ba00985` artifacts): ACCEPT. Probes A, B, C and the macOS include are refused with `PYTHON_CI_OS` or `PYTHON_CI_LEG_UNREAD`; `runs-on: windows-latest` is refused; the 3.15-only-on-Windows mutation (on the Ubuntu runner check) fails the new test (1 failed, 11 passed). Gate 15 passes on the committed CONTRIBUTING. Goal row 12 and `release_plan.json` match Hamm's rulings | `4ba00985` | ACCEPT | 0 |
| Closure pass (`AGENTS.md` section 11, condition 3) over `98a44923..da3f9be9`: the open stack, roadmap row 12-21 and the checklist stated current state that was false (`rc_closure_da3f9be9`) | `da3f9be9` | BLOCKERS | 4 (repaired by `71665772`) |
| Independent code review of the import guard test (`rep_code_71665772`): the added subset assertion blocks a vacuous pass on an empty eager set | `71665772` | ACCEPT | 0 |
| Closure pass (`rep_closure_71665772`): SHA-bound checklist lines, the 12-21 cell and the open-row count | `71665772` | BLOCKERS | 4 (repaired by `278d6930`) |
| Closure pass (`rep2_closure_278d6930`): four current-state defects in `release_checklist.md`, one non-blocking stale citation | `278d6930` | BLOCKERS | 4 (repaired by `3154a769`) |
| Closure pass (`rep3_closure_3154a769`) | `3154a769` | BLOCKERS | 1 (repaired by `058d7361`) |
| Closure pass (`rep4_closure_058d7361`): three false or stale present-tense claims, one ambiguous provenance label | `058d7361` | BLOCKERS | 3 (repaired by `d4a9a8b9`) |
| Closure pass (`rep5_closure_d4a9a8b9`), full files | `d4a9a8b9` | CLEAN | 0 |
| Closure pass (`rep6b_closure_eda7817c`), full files, read only; the delta from `d4a9a8b9` | `eda7817c` | CLEAN | 0 |
| A closure run at `eda7817c` (`rep6`) stopped on a wrong header and gave no verdict; not counted | `eda7817c` | none | none |

## Stale statements found by the full pass

| Statement | Status |
|---|---|
| `artifacts/process/release_checklist.md` A5 row: "six todo items labelled deferred-0.2.17 ... 7 violations" | repaired at `ad4e68c1` |
| `artifacts/roadmap.md` row 12-21: delay and direction "wait for a broadband jaxfne field" | repaired at `ad4e68c1`; the row stays open for the delay estimand |
| `artifacts/open_stack.md` header: `dev` at `68995c90` | repaired at `ad4e68c1` |
| `README.md:50` and `jnwb/__init__.py:14` read 0.2.16 | open: the version bump is R4, owner only |
| `README.md:22` (roadmap 17-167, N1) | open: `deferred-0.2.18`, waits on Hamm's wording |
| `artifacts/rulings/2026-11-28.md`, option (c) section: "Open: the goal row 12 wording (Hamm's to edit)" | replaced at `3389a8ff` by a pointer to Hamm's ruling (2); goal row 12 itself is replaced at `4ba00985` |

## Open at this commit

| Item | State |
|---|---|
| 17-144-src, the jaxfne isi_cv commits | UNKNOWN; blocks 0.2.17. Own content and reachable alternates of the 322 stores with an unresolvable alternate were checked: none holds the three SHAs; 125 alternate targets are absent here (17-144 evidence, section 7). No recovery route on this machine (no jchat identity; Hamm decides the channel, 2026-11-25); roadmap 16-12 depends on it |
| 14 fragments in `artifacts/changelog.d/` at HEAD (`README.md` excluded) | unassembled; assembly is the release step (`scripts/assemble_changelog.py`, R4) |
| Three open-stack rows: 17-144-src, 15-11-src, 16-12-rcpt | each names its blocker and unblock step in `artifacts/open_stack.md`; STEP 0a counts each as an open row, so the release gate cannot pass until they are closed. `12-21-est` left the stack in the repair after `da3f9be9` (its estimand test is at `bc0bf57a`); roadmap row 12-21 stays open for the owner's closure call. matrix-ci is closed (2026-11-28): the minor-release gate is amended (option c), the Windows leg is dropped, and the test matrix is Ubuntu only on 3.12 and 3.15 |
| Version | declared 0.2.16; the bump is R4, owner only |
| `artifacts/process/release_plan.json`, 0.2.19 | the two Windows 3.15 items are removed by Hamm's ruling (3), `4ba00985` |

## Receipts

| Check | Result |
|---|---|
| Harness gates | 22 of 22 at `eda7817c` (cl-fix, log `hg_eda`: "ALL HARNESS GATES PASSED"; the log holds no exit status). Earlier, at `3389a8ff`, rc 0 (`scripts/harness_gate.py` in the scratch clone, after `scripts/reconstruct_state.py`; the state file is generated and not committed). Also 22 of 22 at `4ba00985` before the one-line rulings fix |
| Targeted tests | At `eda7817c`, seven files (`test_learning_gate`, `test_every_gate_runs`, `test_shipped_code_names_no_process_ids`, `test_stack_item_length`, `test_release_requires_an_empty_open_stack`, `test_import_lazy`, `test_jaxfne_ground_truth`): 284 passed, 1 failed. The failure, `test_the_live_stack_and_roadmap_read_clean_at_head`, names the stale receipt commit `3389a8ff`; this binding repairs it, and the rerun at the receipt commit is in the push record. Earlier, at `3389a8ff`: `tests/test_learning_gate.py` and `tests/test_every_gate_runs.py`, 63 passed and 1 failed, the failure being gate 20's stale generated state file; after regeneration, 22 of 22. The earlier run of the goal-, plan- and rule-file tests at the working tree of `4ba00985`: 667 passed. The reviewer's run at `4ba00985`: 507 passed, 1 failed on the same stale state file |
| Full suite at `959bd87e` | 11159 passed, 158 skipped, 36 xfailed, 2 failed (pytest summary; the background command's exit code 0 is from its pipe through `tail`, not from pytest; log outside the repository, 517.62 s). The two failures are `tests/test_every_gate_runs.py::test_the_live_repository_passes_every_gate` and `tests/test_learning_gate.py::test_the_live_tree_holds_no_forbidden_phrase_and_no_mapping_drop`, both on the obligation clause, fixed at `f619cb4e`. No stamp was written |
| Full suite at the push SHA | run on the commit after this receipt, which the push requires (`.git/jnwb_suite_ok` must equal HEAD); its result is in the push record |
| Complexity gate (A4) | `ruff check --select C901 jnwb/`: all checks passed at `eda7817c` (cl-fix, `ruff_eda`). Earlier, at `ad4e68c1` (not re-run for the Windows drop: no `jnwb/` file changed) |
| Docs | `docs_build.py` strict at `eda7817c`: built without a failure line (cl-fix, `db_eda`: "Documentation built in 1.82 seconds"; one MkDocs 2 advisory notice; the log holds no exit status); `scripts/docs_form_gate.py`: 12 of 12 at `eda7817c` (`dfg_eda`). Earlier, at `ad4e68c1`: exit 0, no WARNING line (not re-run for the pages edits; the pages are `README.md`, `docs/install.md`, `docs/index.md`, `.github/CONTRIBUTING.md`, which the gate tests read) |
| CI on `dev` | `.github/workflows/workflow.yml` does not run on `dev` (`artifacts/rulings/2026-11-28.md`): `dev` is gated by the local suite stamp. `.github/workflows/dashboard.yml` still runs on `dev` pushes; Hamm's choice on it is pending (same ruling). History: runs 46198121385 (push) and 46198125428 (pull request) at `9ff04759` concluded success, read through the public API 2026-11-28 |
| STEP 0 | At `eda7817c` (cl-fix, `PYTHONPATH` set to that clone): 0a fails with five error lines (`rg_eda_rerun.log`; the exit status 1 was read in the shell, the log holds none): three open rows (`17-144-src`, `15-11-src`, `16-12-rcpt`); the receipt naming `3389a8ff` with 19 files changed since; 14 fragments unassembled; neither `origin/main` nor `main` resolving in that clone; and the generic requirements line, which restates the four. At the receipt commit, in the integration clone where `origin/main` resolves: the result is in the push record |
