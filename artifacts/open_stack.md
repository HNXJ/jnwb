# Open stack (jnwb, 2026-11-26)

`origin/dev` at `98a44923` (`git ls-remote`, 2026-11-29). Hosted CI ran green at `6554484b` on 2026-11-28 (runs `45893558383` and `45893563903`, read through the public API); automatic CI on `dev` is dropped (`artifacts/rulings/2026-11-28.md`), so no run is expected at `98a44923`. CI state per SHA in `artifacts/process/release_checklist.md` section 2. Hamm's consolidated ruling of 2026-11-22 (`artifacts/rulings/2026-11-22.md`) ruled every row of the ruling packet.

Open rows: four (2026-11-29); each names what blocks it and the step that unblocks it. `intervals-inmem` (opened 2026-11-24) moved to the todo stack as 17-165, required-0.2.17, on an independent critic's classification. A row leaves by being repaired, shown false, or moved into the todo stack (`AGENTS.md` §11); `git log -- artifacts/open_stack.md` holds earlier rows.

| Id | Open item | Evidence | Owner | Next step |
|---|---|---|---|---|
| 17-144-src | The three isi_cv SHAs for todo 17-144 are not found in any searched location (provenance UNKNOWN, not verified absent; searched and unread locations in `artifacts/evidence/0.2.17/17-144_provenance.md`) | `E:/cl-jnwb16e` missing; `0e06993c`, `9980f58d`, `5fa63dd3` absent from `D:/repos/jnwb` and from `origin` (`gh api` 422 / fetch couldn't find remote ref), 2026-11-12. 2026-11-18, reported by main-vwin and not re-run by main-jnwb: `git cat-file -e` in every clone and mirror on D: and E: and a read of all 96 `.bundle` files on F:, D: and E: found none of the three; not readable: 2 bundles under `D:/cowork/jaxfne/scratch` (0 refs) and 58 pytest-fixture bundles; not checked: `F:/warehouse` bare repos other than jaxfne's, and any copy outside D:, E: and F:. Later sweeps (2026-11-25 to 2026-11-26, `artifacts/evidence/0.2.17/17-144_provenance.md` sections 1 to 7) fetched 22 bundles, checked the stores and their alternate closure, and found no receipt file by name | Hamm / jaxfne-orchestrator | restore the clone or re-push the three commits so they can be picked onto `dev`. Blocked by: the last known location of the three commits is the jaxfne orchestrator's clone `E:/cl-jnwb16e` (the path was found missing on 2026-11-12, as this row's evidence records; the keeper is the jaxfne orchestrator session on vwin-pc, per `configs/ocma-jaxfne.json:6` in the `ocma` repository). Inferred, not verified: the objects are held nowhere else. The clone is absent from the E: mount and from every store searched here (`artifacts/evidence/0.2.17/17-144_provenance.md`). In this session, an SSH attempt to the macOS tailnet host timed out (2026-11-28), although `tailscale status` lists that host as active. This machine has no jchat profile or agent token. Unblock: Hamm posts the request (text in `scratchpad/_temp_17-144_request.md`; copy it to a durable path before use), and the orchestrator returns a bundle or pushes `_temp_isi_cv_recovery`. Ruled 2026-11-22 (A5, option 1) and 2026-11-25; nothing synthetic substitutes. The other route, a scope ruling that drops 17-144 from 0.2.17, is Hamm's decision |
| 12-21-est | Estimand for the planted-delay check (roadmap 12-21; 0.2.17 plan item) | Roadmap row 12-21: the planted delay has no jnwb estimator check; ruling 2026-11-25 keeps the row open. Ruled 2026-11-29 by Hamm, option 1: define the planted-delay estimand on the existing API; no new public delay function. The current check takes the phase slope with `scipy.signal.csd` and `np.polyfit` (`tests/test_jaxfne_ground_truth.py:246-278`). | agent (ruled 2026-11-29) | Define the estimand from the existing segmented estimator (`jnwb/connectivity/_psi.py`: `_welch_spectra`, `_coherency`), state it in the test, and replace the scipy check; red, then green. The row leaves when that test lands |
| 15-11-src | `vflip2` table on Andre Bastos's simulation code (roadmap 15-11) | The code is not in any repository here. Blocked by: delivery of the code from the Bastos lab; its tailnet hosts are offline (`tailscale status`, 2026-11-28: asbl-bastosi9 last seen 3 days ago, bastos-gpu 19 days). Deferred-0.2.17 | Hamm, with the Bastos lab | Unblock: Hamm obtains the code and names where it lives; the table then runs under `artifacts/evidence/0.2.13/vflip2_generator_design.md` |
| 16-12-rcpt | Dashboard real-data cards for isi_cv, WaveMAP and omission (roadmap 16-12) | The isi_cv receipt is in no jnwb ref. Blocked by: 17-144-src (the commits), and an independent recomputation without jnwb calls. Deferred-0.2.17 | Hamm; an independent recomputer | Unblock: after 17-144-src closes, recompute the receipts, then a reviewer checks them |

Closed 2026-11-28: `matrix-ci` by Hamm's ruling, option (c): the Python gate amended to the release-kind rule (minor: the floor and 3.15; major: every declared version). Record and superseded rule: `artifacts/rulings/2026-11-28.md`; fact R7 superseded.

Cleared 2026-11-22 by Hamm's consolidated ruling (`artifacts/rulings/2026-11-22.md`): repaired `fact-zflip-cite` and `fact-cites-1121` (six fact rows re-cited, each line read at `7ecaf327`); moved to the todo stack `17-147-gate15` (17-147 scripts-2, option 2) and `17-147-hang` (17-154); `17-147-guard` closed on its bounded requirement, the other spellings a known limit in 17-147; moved to the roadmap `OCMA-5` (17-156, `deferred-0.2.20`). Repaired `17-152-over` (merge 7bc91d79 of 140c0766: `ci_gate.py` exits 3 on a completed red run and `jnwb_push.sh` overrides only that; `test_the_override_refuses_a_tip_with_no_run`, a pending run and a branch origin lacks each refuse with the variable set, all four new tests red on the old scripts; independent verification ACCEPT).

Cleared 2026-11-20: `vflip2-receipt` (`vflip2_separation_0.2.14` regenerated at 0.2.16 with all 400 draws and threshold 22.800214862368193 identical; hash-currency tests added in `tests/test_fusion_agreement.py` and `tests/test_calibration_hash_walker.py`).

Cleared 2026-11-09, the seven rows of the audit of 2026-11-08 at `5bfee7b0` (`artifacts/rulings/2026-11-09.md`): repaired P-217-03 (goal row 12) and P-217-05 (fact S15 narrowed); moved to the todo stack P-217-01 (17-145), P-217-02 and -06 (17-146), P-217-04 and -07 (17-148).

Cleared 2026-10-25, the 40 rows of the audit of ac8736ff (`git show e00e8664:artifacts/open_stack.md`):

- Moved to the todo stack as 17-09 to 17-56, section "Audit of 2026-10-25", one defect per item (O-1 to O-5, O-7 to O-16, O-19 to O-26, O-32 to O-36, O-38 to O-41).
- Folded into existing items, whose text now carries them: O-27 (12-05, 09-07, 12-06, 07-05, 11-07, 12-11, 16-18, 15-22 rewritten), O-28 (the Accept clauses of 11-07, 11-09, 11-03, 12-07), O-29 (15-20 and 12-05), O-37 (17-01).
- Repaired with its item: O-30 (16-10, the I3 scan, landed 2026-10-25).
- Repaired: O-6 (both handoff notes moved outside the repository, hashes checked, ruled 2026-10-25); O-31 (S9's row names its holder's scope, ruled 2026-10-25; non-finite inputs became todo 17-24, done 2026-10-31).
- Moved to the roadmap: O-17 (roadmap 17-07, into the todo stack when 0.2.15 opened, `b2a3e85a`).
- Shown false: the `waveform_index_dtype` refusal (the repair casts to uint8, so refusing values above 255 is correct); FM-16 (path misses inside dated rulings are records).

Opened and closed 2026-10-23: P-CI-1, CI red on `dev` at 18457f3a. Every test leg failed on `fig37_verify_written_nwb` (panel B counted pynwb's embedded schema datasets, whose number changes by release). Repaired in 2543f72f; the run on 93ab6a82 is green on every leg.

Verified closed, not open: the v0.2.14 tag re-cut (`refs/tags/v0.2.14` peels to 58a2b92e, which is `main`); the agent files point at `scripts/`.

Audit of 2026-11-02 (seven models at `7ca5b9a6`): no open row; its findings went to the todo stack as 17-83 to 17-105.

Swept 2026-11-06 at `3fb5f94b`: GitHub holds 0 open issues and 0 open pull requests (#35 to #40 closed); the remote holds `main`, `dev` and `gh-pages` only; CI/CD run 42290674337 is green; no row opens.

Moved 2026-11-06 by the release plan (ruled 2026-11-05, `artifacts/process/release_plan.json`;
`AGENTS.md` §11): P-216-25 to todo 17-128 (docstrings, constants) and roadmap 17-130 (names);
P-216-26 to todo 17-129; to the roadmap P-216-24 (17-131), -32 (17-132), -08 (17-133) and -15
to -22 (17-134 to 17-141). No row is open.

## Moved at 0.2.16 (audit of 2026-11-02, eight Haiku 5.5 auditors at `9fd2b4bd`)

Lenses: pending items (low), language and code style (medium), flags and confusions (high), flow (xhigh), debugging and jarness rules (max). Each row was re-checked by grep or by reading the cited lines; findings a todo item already holds (17-75, 17-77, 17-82) are not repeated, and the rejected ones are listed in the commit message of `9f4ee85b`.

Moved to the todo stack by the lane ruling of 2026-11-02: P-216-02 (17-112), -03 (17-111), -04 (17-113), -09 (17-114), -13 (17-115), -14 (17-116), -27 (17-107), -28 (17-108), -29 (17-109), -30 (into 17-83), -31 (17-110). Repaired in the todo stack: -10 (lanes by file set), -11 (Writes and Blocked by of 17-79, 17-85, 17-93), -12 (a lane is a linked worktree), -23 (the dead `Waits:` field, the 17-71 cite and the §5 pointer). Moved by the rulings of 2026-11-03: -34 (17-118), -39 (17-119), -41 (17-120); repaired: -42 (17-80, provenance).
