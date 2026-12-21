# jnwb roadmap 0.3.5 to 0.4.0

Proposed 2026-12-20 for Hamm's review; R5 and R6 ruled the same day (`artifacts/rulings/2026-12-20.md`), the
other rulings open. It authorizes nothing else: Hamm decides each release, tag, `main` push and PyPI
publication. This file holds each release's theme, scope, gates and dependencies. Item text and checks stay in
`artifacts/todo_stack.md` (open cycle) and `artifacts/roadmap.md` (deferred rows), named here by id; goals stay in
`artifacts/goal_stack.md`; problems in `artifacts/open_stack.md`. An item enters a cycle only by the ruling that opens
it (goal 9).

Read at: jnwb `dev` = `main` = tag `v0.3.4` = `691c9b89` (lightweight tag); PyPI `jnwb` 0.3.3 (2026-12-17); remote
branches `main`, `dev`, `gh-pages` only (every `_temp_*` branch, the 0.3.0 ones included, is gone); 0 open PRs, 0 open
issues. Consumers: omission `dev` `16fb9e2`; jaxfne-research `dev` `cbf72fc` (pins `jaxfne==0.5.17`); jaxfne `dev`
`fba5bb01` (roadmap 0.5.18 to 0.5.25).

## Drift and contradictions found at read time

Evidence as of 2026-12-20. Once git or the stacks change, they take precedence over this table.

| # | Finding | Evidence | Disposition |
|---|---|---|---|
| D1 | 0.3.4 is tagged and on `main`, but not on PyPI: CI/CD run `50690593002` on `v0.3.4` passed every job through "Verify the TestPyPI upload"; "Publish to PyPI" is waiting on the `pypi` environment approval | `gh run view 50690593002`; `pending_deployments` | R1 |
| D2 | No ruling file records the 0.3.2, 0.3.3 or 0.3.4 release authorization, and only 0.3.1 has a release receipt (`artifacts/evidence/0.3.1/release_receipt_0.3.1.md`); `artifacts/evidence/0.3.3/` and `0.3.4/` do not exist | `ls artifacts/rulings artifacts/evidence` | 0.3.5 records item (R1 supplies the 0.3.4 text) |
| D3 | The 0.3.x horizon disagrees: `artifacts/rulings/2026-12-14.md` §4 says "`v0.3.1`–`v0.3.11` provisional"; the `artifacts/roadmap.md` header says "up to at least `0.3.14` before `0.4.0` opens", with no ruling cited | both files | R3 |
| D4 | `artifacts/open_stack.md` and the todo header still say the active cycle is `v0.3.4`, and the `30-06` item is marked `deferred-0.3.5`; posture is `maintenance_only` (ruling 2026-12-14 §3: "demand-driven maintenance") | both files | Cycle 0.3.5 opens by R2/R4 |
| D5 | The canonical clone (`AGENTS.md` §13, host facts) `/mnt/e/repos/jnwb` is read-only (`dr-xr-xr-x`, 2026-12-08) at `96beafda`, 246 commits behind `dev`, and cannot fetch (`.git/FETCH_HEAD` not writable) | `ls -ld`, `git rev-list --count` | Resolved 2026-12-20 (R6): writable, tracks `dev` |
| D6 | omission runs jnwb editable from that frozen tree: `~/.venvs/jnwb` has `jnwb-0.2.16.dist-info` (`direct_url.json` `file:///mnt/e/repos/jnwb`) while the tree's `__version__` is `0.2.20`, at a pre-`v0.2.20` commit. Omission's last recorded target is 0.2.16 (Hamm 2026-11-15, "not qualified yet") | dist-info; omission `artifacts/decision_log.md:732` | Resolved 2026-12-20 (R5): editable install reports 0.3.4, `pip check` clean. Open on omission's side: pinning frozen figures to their recorded jnwb version, and omission's identity and results-change gates for reruns on 0.3.4 |
| D7 | omission's open library requests that jnwb `dev` does not yet cover: JNWB-014 partly (`check_waveform_blocks`, `jnwb/nwb_integrity.py`, detects and refuses blocks it cannot attribute; no repair of block order or of a corrupt `waveform_mean_index`), -029 (extra band tables; removal is `30-01`, 0.4.0), -033 (CSR spike container shipped in 0.2.20; batched GPU logistic and Granger kernels not), -021/-028 (reward edge pairing; eye-timed fixation acquisition), -030 (LFP `unit` vs stored scale), -031 (cross-validated functional clustering), -034 (PPC1), -036 (microsaccades), -037 (intrinsic timescale), -038 (reduced-rank regression); data repairs -017, -018, -019, -032. Present on `dev` (omission's status lines say "filed" or "closed on dev, coverage untested"): -022 `effective_rate`, -023 `gaze_departure_onsets`, -024 `label="right"`, -025 photodiode events, -026 `nwb_fingerprint`, -027 `units_table`, -035 PAC (0.3.3) | omission `context/state/JNWB_REQUESTS.md`; `git grep` on jnwb `dev` (a name match; whether each covers omission's use is untested) | 0.3.6 to 0.3.8; R7 |
| D8 | omission calls APIs the 0.4.0 removal ledger (`artifacts/process/v0_3_0_candidates.md`) retires: 13 `granger(`/`directed_network(` call lines with no `signal_class` on the line, and 7 `DEFAULT_BANDS`/`TFRAnalyzer.BANDS` lines in `scripts/extract_condition_tfr_maps.py`. Line-level counts; multi-line calls can hide an argument | `git grep` on omission `dev` | 0.4.0 dependency: omission migrates these call sites before it takes 0.4.0 (R5 floor; call sites unaudited) |
| D9 | omission references the removed `paths.REPO_ROOT` alias in 11 `.py` files, some only in comments. The alias is absent from both the former frozen tree and `dev`, so any live use fails today; whether any use is live is UNKNOWN | `git grep -lE "paths\.REPO_ROOT\|from jnwb(\.paths)? import .*REPO_ROOT" -- '*.py'` on omission; `git grep REPO_ROOT jnwb/` on both jnwb trees | Omission-side; reported, no jnwb change |
| D10 | jaxfne-research has no direct jnwb dependency. It reaches jnwb through jaxfne (the `jnwb` extra, floor `>=0.2.19`, and `jaxfne.jnwb_view`). jaxfne's roadmap asks for a floor of `>=0.2.20` (its R5) and plans a bridge test against jnwb 0.3.x and a 0.4.0 candidate (its 0.5.22) | jaxfne `roadmap_0.5.18-0.5.25.md` D11 and 0.5.22; jaxfne-research `pyproject.toml` | 0.3.9 and the 0.4.0 candidate |

## Gates every release shares

- Local, at the candidate SHA: `bash scripts/jnwb_suite.sh <dir> <log>` 0 failed (stamp at HEAD, through
  `suite_lock.py`); `python scripts/harness_gate.py` every gate passing; `python scripts/release_gate.py` PASS with 0
  skipped steps; `python scripts/docs_build.py`; the import and peak-memory baselines (goal 8).
- Review: an independent blocker-focused closure pass recorded in `artifacts/process/blocker_fixpoint_receipt.md`
  (`AGENTS.md` §11); for shipped scientific or API behaviour, a non-writer review with a mutant shown killed, and
  `frozen_validated.json` entries only with isolated-clone `mutation_harness.py` receipts (goal 10, F1).
- Hosted CI: `workflow.yml` on `main` and the release tag only (no run on `dev`); TestPyPI and PyPI artifacts
  byte-identical.
- Records: a release receipt under `artifacts/evidence/<version>/` and a dated ruling file naming the exact SHA.
- Reserved to Hamm for every release: the `main` push (per SHA), the tag, the PyPI publish (the `pypi` environment
  approval), any new public symbol (F2: by a ruling that names it), any `[results change]`, goal, fact or acceptance
  change, and Stage 13/15 of the manuscript.

## Releases

Dates are earliest targets inferred from the 0.3.1 to 0.3.4 cadence (0.3.1 on PyPI 2026-12-16 to the 0.3.4 tag on 2026-12-20). They are not
commitments: each release opens only by ruling, a missing dependency moves it, and a release does not open
before the previous one is published or withdrawn, so a slip moves every later date by the same amount.

| Release | Earliest | Theme | Scope | Acceptance beyond the shared gates | Depends on | Owner-reserved beyond the default |
|---|---|---|---|---|---|---|
| **0.3.4** (tagged) | on R1 | PAC auto-sizing and input validation (shipped content) | as tagged at `691c9b89`; no change | PyPI SHA-256 equal to TestPyPI; release receipt written | R1 | approve the waiting `pypi` deployment, or withdraw |
| **0.3.5** | 2026-12-22 | Records and consumer handoff (no code change) | 0.3.2 to 0.3.4 rulings and receipts (D2); horizon reconciled (D3); stacks moved to the 0.3.5 cycle (D4); a consumer migration note listing every `[results change]` marker and API removal from 0.2.16 through 0.3.4, addressed to omission's identity gates; `30-06` stays owner-held | `release_gate.py` STEP 0a reads the new cycle; each claim in the note cites a CHANGELOG line | R2, R3 | none beyond default (a records-only release may also be left unpublished: R4) |
| **0.3.6** | 2026-12-29 | Data integrity for consumer files | JNWB-014 gap only (repair, where intent is identifiable, of out-of-order `waveform_mean` blocks and a corrupt `waveform_mean_index`, beyond what `check_waveform_blocks` already detects and refuses), JNWB-030 (refuse or flag an LFP whose declared `unit` contradicts its stored scale; never pick a unit), JNWB-021 (reward edge pairing ambiguity reported, not resolved) | Red-first test per row on synthetic NWB fixtures plus the omission files named in each request; goal 4 (no invented metadata) and goal 5 (ambiguity detected, never resolved) hold; refusal tests | Hamm approves any new public symbol (F2) | F2 names; any `[results change]` |
| **0.3.7** | 2027-01-05 | Spike-field and timescale estimators | JNWB-034 PPC1 (across-trial pairs; as an option on `pairwise_phase_consistency` if the ruling prefers no new symbol), JNWB-037 intrinsic timescale (spike-count autocorrelation fit, published reference for condition 2 of `standing.md` §11) | Each estimator: published-reference recovery test with a stated tolerance, a null control, `rng` explicit, skill routing row; mutant killed; omission's PPC1 tolerance (`rtol 1e-10`, its todo `task-suite-vlix`) reproduced | R7 | F2 names |
| **0.3.8** | 2027-01-12 | Population and oculomotor estimators | JNWB-038 reduced-rank regression (rank by cross-validation), JNWB-031 cross-validated functional clustering (Jamali et al. eLife RP102702 method), JNWB-036 microsaccades (Engbert–Kliegl) | As 0.3.7; RRR rank-recovery on planted low-rank data; clustering stability under a shuffle null; microsaccade detection on the 1 kHz eye stream only after `effective_rate` passes | R7; JNWB-022 already landed | F2 names |
| **0.3.9** | 2027-01-19 | Consumer compatibility and performance | `jnwb.jaxfne` bridge test against the jaxfne 0.5.18/0.5.19 wheels (D10); the rest of JNWB-033 (batched GPU logistic and Granger kernels behind `device=`, CPU/GPU numbers within a stated tolerance, goal 11); `0.3.x` closure audit listing every deprecation 0.4.0 removes | jaxfne consumer test passes against the jnwb wheel; GPU receipts on vlix via `suite_lock.py --vram-gb`; peak-memory growth within goal 8 | jaxfne 0.5.18 published (its R1) | a GPU default change |
| **0.4.0rc1** (TestPyPI only) | 2027-01-26 | Breaking cleanup candidate for consumers | `30-01` (deprecation removals), `34-05` (`[all]` extra split), `30-02` (declarative contracts, no runtime wrappers) | `smoke_installed.py` with 0 deprecation warnings; omission and jaxfne bridge tests run against the rc wheel and report | R8 opens 0.4.0; D8 call sites migrated or omission pinned `<0.4` | the pre-release upload |
| **0.4.0** | 2027-02-02 | Qualified breaking release | `30-09` (runtime-parity validation), `30-05` (package qualification) | `release_gate.py --published` 0 skipped steps; all declared interpreters in CI (major-release matrix, goal 6) | 0.4.0rc1 consumer reports clean | the release |

The manuscript track (`G-3`, `30-06`) runs beside these releases and is not tied to a version: Stage 13 metadata and
Stage 15 submission stay owner-held, and the frozen `p6.0@13190f2e` scientific content stays unchanged (ruling
2026-12-18 item 10). A release that would change a number the manuscript reports needs R9 first.

The NWB data repairs JNWB-017, -018, -019 and -032 change omission's files, not the package. They run as data
operations through the public `repair_nwb`/`verify_nwb` API with a receipt per file, outside the release train, and
only on the rulings omission records (JNWB-017 approved 2026-10-09; the others open there).

## Rulings needed (ranked)

1. **R1** 0.3.4: approve the waiting `pypi` deployment of run `50690593002` at `691c9b89` (recommended; every
   earlier job passed), or withdraw the tag. Either way, record the 0.3.4 authorization in a ruling file.
2. **R2** Posture: keep `maintenance_only`, and count consumer requests with a filed JNWB-0xx entry as "demand" under
   the 2026-12-14 ruling (recommended), or treat this file only as a plan.
3. **R3** The 0.3.x horizon: up to `0.3.11` (ruling 2026-12-14; recommended, and this plan needs only `0.3.9`) or
   `0.3.14` (`artifacts/roadmap.md` header). The roadmap and todo headers are corrected after R3.
4. **R4** Records-only releases: publish 0.3.5 to PyPI, or keep it on `dev` and ship it with 0.3.6 (recommended, as
   it changes no installed byte).
5. **R5** Ruled 2026-12-20 (`artifacts/rulings/2026-12-20.md`, "jnwb >= latest"; mapping to R5 is the recording
   agent's): consumers take the latest jnwb as a floor. Done the same day: `~/.venvs/jnwb` imports 0.3.4 with
   matching metadata.
6. **R6** Ruled 2026-12-20 (same file, stale records updated on sight; mapping to R6 is the recording agent's).
   Done the same day:
   `/mnt/e/repos/jnwb` is writable again and tracks `dev`.
7. **R7** New public symbols (F2), in consumer priority order: PPC1 (option or symbol), intrinsic timescale,
   reduced-rank regression, functional clustering, microsaccade detector; and which of them omission's manuscript
   needs before submission (whichever it needs moves first).
8. **R8** Open 0.4.0: after 0.3.9 (recommended) or earlier; and whether 0.4.0rc1 is published to TestPyPI for
   consumer tests.
9. **R9** Whether any 0.3.x `[results change]` may touch a function behind a number in the frozen manuscript
   `p6.0`, or such changes wait until after submission.
