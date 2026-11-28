# Blocker fixpoint receipt, 0.2.17 candidate

| Field | Value |
|---|---|
| commit | `c9fbb286ccbfccfc461119849c4dad6f5469c8fc` |
| new release-blocking problems found | 0 |
| ruling | `AGENTS.md` section 11 condition 3: an independent blocker-focused pass finds no new release-blocking problem; G-04 (2026-10-19): each advertised scientific claim is checked against the deferred rows |
| scope | One full pass at `88bbc699262c5b82b0a2ec755d5952513aa8ffab`, then a delta review of each later commit up to `c9fbb286`. Every change since `88bbc699` is under `artifacts/` (checked by `git diff --name-only`: no non-artifact path at `c9fbb286`); no code, test, script or docs file changed since `88bbc699`. The closure pass is not re-run at `c9fbb286`: STEP 0 reports the open blockers below |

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

## Stale statements found by the full pass

| Statement | Status |
|---|---|
| `artifacts/process/release_checklist.md` A5 row: "six todo items labelled deferred-0.2.17 ... 7 violations" | repaired at `ad4e68c1` |
| `artifacts/roadmap.md` row 12-21: delay and direction "wait for a broadband jaxfne field" | repaired at `ad4e68c1`; the row stays open for the delay estimand |
| `artifacts/open_stack.md` header: `dev` at `68995c90` | repaired at `ad4e68c1` |
| `README.md:50` and `jnwb/__init__.py:14` read 0.2.16 | open: the version bump is R4, owner only |
| `README.md:22` (roadmap 17-167, N1) | open: `deferred-0.2.18`, waits on Hamm's wording |

## Open at this commit

| Item | State |
|---|---|
| 17-144-src, the jaxfne isi_cv commits | UNKNOWN; blocks 0.2.17. Own content and reachable alternates of the 322 stores with an unresolvable alternate were checked: none holds the three SHAs; 125 alternate targets are absent here (17-144 evidence, section 7). No recovery route on this machine (no jchat identity; Hamm decides the channel, 2026-11-25); roadmap 16-12 depends on it |
| 13 changelog fragments in `artifacts/changelog.d/` | unassembled; assembly is the release step (`scripts/assemble_changelog.py`, R4) |
| Five open-stack rows: 17-144-src, 12-21-est, matrix-ci, 15-11-src, 16-12-rcpt | each names its blocker and unblock step in `artifacts/open_stack.md`; STEP 0a counts each as an open row, so the release gate cannot pass until they are closed. D7-skills closed by Hamm's ratification on 2026-11-28 (keep `12c9fa43`). matrix-ci: the minor-release matrix ruling (3.12 and 3.15) is not implemented, because the Python gate requires every classifier to be CI-tested; Hamm chooses among options a, b, c |
| Version | declared 0.2.16; the bump is R4, owner only |

## Receipts

| Check | Result |
|---|---|
| Harness gates | last recorded 22 of 22 at `6481d40d` (`_temp_harness_X.log`, outside the repository); the commits since then change artifacts only (`git diff --name-only 6481d40d c9fbb286`: no path outside `artifacts/`). The artifacts-only push runs `harness_gate.py` again at the pushed SHA |
| Full suite | 11145 passed, 163 skipped, 36 xfailed, 0 failed at `ad4e68c1` (`jnwb_suite.sh`; stamp equal to that commit) |
| Complexity gate (A4) | `ruff check --select C901 jnwb/`: all checks passed at `ad4e68c1` |
| Docs | `docs_build.py` strict: exit 0, no WARNING line, at `ad4e68c1` |
| CI on `dev` | `ad4e68c1`: runs 45727251686 and 45727243852 concluded success. `4dd60b8e`: runs 45736611170 and 45736607156 concluded success (read through the public API 2026-11-25) |
| STEP 0 | Run on a clean clone at `c9fbb286` (`step0_W.log`, outside the repository, 2026-11-28; `PYTHONPATH=<clone>`, the ruled workaround: without it the run raises `ValueError`, roadmap 17-170): exit 1 at 0a, with four findings. (1) Five open rows (17-144-src, 12-21-est, matrix-ci, 15-11-src, 16-12-rcpt; each a recorded blocker). (2) The receipt binding failed: the receipt named `e6ab1355` and four files outside the receipt and `todo_stack.md` changed since it; this commit names `c9fbb286`, and it is the only receipt change after that commit. (3) 13 changelog fragments are unassembled (R4). (4) `main` does not resolve in the clone, so its ancestry check is unknown. Steps 0b to 8 and the suite did not run |
