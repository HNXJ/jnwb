# JNWB Consolidated Roadmap & Execution Plan (`0.3.5` to `0.4.0`)

Reconciled `2026-12-21` under `artifacts/rulings/2026-12-21.md` (`R1`–`R9` closed/ruled with amendments 1–9), updated `2026-12-29` under `artifacts/rulings/2026-12-25.md`. Posture remains **`maintenance_only`** with bounded, evidenced consumer-driven development (**no release until `2026-12-31`**). Version ceilings (`0.3.11` provisional) and intermediate releases are **provisional planning constraints, not mandatory deliverables**; no release opens automatically and no broad implementation is initiated by this document.

## 1. Live Baseline (`2026-12-29`)

- **Released software:** `jnwb==0.3.6` (`main` == tag `v0.3.6` == `645f9683b5b3e60c5de05ec612c7e3ecd1a1b1fd`, PyPI wheel SHA-256 `18a59b61e7b59e400ede772a64f8f70d50fb471a8d2df1177a49edc7b050b1dc`, `gh-pages` `45d40d88`, `artifacts/evidence/0.3.6/release_receipt_0.3.6.md`). Prior release: `jnwb==0.3.5` (`ee081318`, `2026-12-23`, `artifacts/evidence/0.3.5/release_receipt_0.3.5.md`).
- **Development tip (`dev`):** `2530461c` (`SpikeTrainsCSR` Numba galloping & uniform-bin optimization, `jnwb.physmap`, `jnwb.statistics._mde`, `unit_census_receipt`/`verify_unit_census_receipt`, `docs/laminar_csd_alignment.md`; `jnwb.__version__` stays `0.3.6` under the `2026-12-31` release hold).
- **Canonical clone & venv:** `/mnt/e/repos/jnwb` synced on `dev`; `~/.venvs/jnwb` editable install serves `0.3.6`.
- **Frozen manuscript (`G-3`, `30-06`):** **`p8.2`** (scientifically frozen at `2babce77`, `0.3.4` provenance aligned at `ca5fb899`, `verify_p7_parity.py` `24/24`, `verify_p8_parity.py` `71/71`, `20` historical receipts preserved verbatim). Stage 13 (authorship/declarations) and Stage 15 (submission) remain owner-held (`AUTONOMY: none`).
- **Consumers checked live (`2026-12-25`):**
  - `omission` (`/mnt/e/repos/omission`): `context/state/JNWB_REQUESTS.md`, `jnwb_ext/`.
  - `HumanIeeg-jnwb` (`HNXJ/HumanIeeg-jnwb`, `dev`): Phase D–F active; `P-1`–`P-3` remain clinical lab metadata owned by HumanIeeg.
  - `jaxfne` (`HNXJ/jaxfne`, `main` `v0.5.19`): `jnwb_inventory.md` gap list is stale — all 6 listed gaps are shipped in `jnwb 0.3.6`.

## 2. Drift & Contradictions Disposition (`D1`–`D9`)

| # | Finding | Disposition (`2026-12-21`) |
|---|---|---|
| D1 | `0.3.4` tagged but waiting on PyPI approval | **Resolved (`R1`):** `jnwb==0.3.4` live on PyPI & GitHub Release; `50690593002` `success` (`artifacts/evidence/0.3.4/release_receipt_0.3.4.md`). |
| D2 | Missing `0.3.2`–`0.3.4` rulings & release receipts | **Resolved (`2026-12-21`):** Backfilled factual receipts in `artifacts/evidence/0.3.{2,3,4}/` and `artifacts/rulings/2026-12-21.md` without inventing historical quotes. |
| D3 | `0.3.x` horizon discrepancy (`0.3.11` vs `0.3.14`) | **Resolved (`R3`):** Provisional ceiling `0.3.11` (`artifacts/rulings/2026-12-14.md` §4 & `2026-12-21.md`); planning constraint only. |
| D4 | Stack headers pointed at `0.3.4` active cycle | **Resolved (`2026-12-21`):** `roadmap.md`, `todo_stack.md`, and `open_stack.md` reconciled to `v0.3.4` released + `maintenance_only` (`# 0.3.4` kept until `0.3.5` opens). |
| D5 | Canonical clone `/mnt/e/repos/jnwb` read-only at `96beafda` | **Resolved (`2026-12-20`, `R6`):** Writable, synced to `dev`. |
| D6 | `~/.venvs/jnwb` editable install stale (`0.2.16` dist-info) | **Resolved (`2026-12-20`, `R5`):** Reports `0.3.4`, `pip check` clean. Consumer-side pinning remains Omission's own task. |
| D7 | Filed consumer requests (`JNWB-0xx`) vs `jnwb` `0.3.4` | **Revalidated below (§3):** Split into active library dependencies, historical/shipped checks, consumer-only data ops, and conditional estimators. |
| D8 | Omission calls deprecated `signal_class` / `DEFAULT_BANDS` APIs | **Active `0.4.0` migration gate (`R8`):** Consumer migration tests required before `0.4.0` qualification. |
| D9 | Omission references removed `paths.REPO_ROOT` alias in 11 `.py` files | **Active `0.4.0` migration gate (`R8`):** Audit & migrate Omission references before taking `0.4.0`. |

## 3. Three-Consumer Revalidation Matrix (`2026-12-21`)

| Consumer | Item / Request | Classification | Live Evidence & Disposition |
|---|---|---|---|
| **Omission** | `JNWB-014` (`waveform_mean` order / corrupt `waveform_mean_index`) | **Active — data integrity** | `check_waveform_blocks` detects & refuses; repair of identifiable block order / corrupt index still open → **`0.3.5`**. |
| **Omission** | `JNWB-030` (LFP `unit` vs stored scale mismatch) | **Active — data integrity** | Refuse/flag contradictory `unit` vs stored scale without inventing physical calibration → **`0.3.5`**. |
| **Omission** | `JNWB-021` (`intervals/reward_1_detected` pairing ambiguity) | **Active — data integrity** | Report edge-pairing ambiguity without silently resolving polarity → **`0.3.5`**. |
| **Omission** | `SpikeTrainsCSR` windowing & binning + `JNWB-033` (GPU logistic / Granger) | **Active — performance** | Evaluated in §4 below (`15.5×`/`24.6×` prototype speedups in `_omission_jnwb_eval/jnwb_ext/spike_counts.py`) → **`0.3.6`**. |
| **Omission** | `D8` (`signal_class`, `DEFAULT_BANDS`, `TFRAnalyzer.BANDS`) & `D9` (`paths.REPO_ROOT`) | **Active — `0.4.0` compat** | Measured `2026-12-25` in `/mnt/e/repos/omission`: `21` `DEFAULT_BANDS`, `0` `TFRAnalyzer.BANDS`, `42` `paths.REPO_ROOT`, `99` connectivity call sites → mandatory migration test gate before **`0.4.0`**. |
| **Omission** | `JNWB-020`, `-022`, `-023`, `-024`, `-025`, `-026`, `-027`, `-035` | **Historical / shipped on `0.3.4`** | Present in `jnwb==0.3.4` (`resolve_nwb_path`, `effective_rate`, `gaze_departure_onsets`, `label="right"`, photodiode, `nwb_fingerprint`, `units_table`, PAC). Consumer coverage verification only; no new `jnwb` code unless a gap is filed. |
| **Omission** | `JNWB-017`, `-018`, `-019`, `-032` | **Consumer data ops (non-release)** | Modify Omission's NWB files via public `repair_nwb`/`verify_nwb`; run outside the `jnwb` release train. |
| **Omission** | `JNWB-034` (PPC1), `-037` (intrinsic timescale), `-038` (RRR), `-031` (functional clustering), `-036` (microsaccades) | **Conditional analytical expansion** | Gated on confirmed active manuscript/analysis demand; **not** built speculatively (§5). |
| **HumanIeeg** | `jnwb.audit_electrodes(path)` `Path` handling | **Active — minor API coherence** | `jnwb_0220_integration_receipt.md` showed `TypeError` when given a `Path` (unlike `electrode_inventory(path)`). Verify `jnwb/metadata.py:1124` and accept `Path \| NWBFile \| DataFrame` coherently → **`0.3.5`**. |
| **HumanIeeg** | `P-1` (`UM1412`/`HF1412`), `P-2` (uV→V amp gain), `P-3` (`UM1403` coords) | **Consumer metadata (not `jnwb`)** | Clinical lab records owned by HumanIeeg; `jnwb` must refuse unconfirmed calibration rather than guess. |
| **HumanIeeg** | `jnwb==0.2.20` → `0.3.4` integration receipt | **Historical (verified `0.2.20`)** | Re-run existing HumanIeeg integration smoke test against `0.3.4` when HumanIeeg next updates (no `jnwb` blocker). |
| **JaxFNE** | `pyproject.toml:67` `jnwb` floor bump | **Active — consumer pin** | Currently `jnwb>=0.3.3`; `todo_stack.md:30` explicitly waits to bump to `>=0.3.4` now that PyPI `0.3.4` is live. |
| **JaxFNE** | `task-jnwb-caminos` (CAMINOS NWB excerpt fixture test) | **Active — interop test** | Open in `jaxfne` `origin/dev:artifacts/todo_stack.md:125` (moved to `jnwb` `tests/`) → **`0.3.6`**. |
| **JaxFNE** | `jnwb.jaxfne` bridge test vs `jaxfne 0.5.18+` | **Active — compat check** | Validate thin bridge against released `jaxfne 0.5.18`/`0.5.19` wheel → **`0.3.6`**. |

## 4. Spike Windowing / Binning & `JNWB-033` Upstream Transfer Evaluation

- **Live `jnwb` baseline (`jnwb/spiking.py:1217-1420`):** `SpikeTrainsCSR` already provides the immutable contiguous `(spike_times, indptr, unit_ids)` container, `from_nwb`, `window_counts`, and `bin_counts` with strict validation (`refuse_nonfinite_times`, `check_bin_label`, `whole_bin_count`, integer overflow checks). However, `window_counts` (lines `1368-1378`) and `bin_counts` (lines `1407-1419`) still loop in pure Python per unit calling `onset_window` / `onset_locked_counts`.
- **Omission prototype (`_omission_jnwb_eval/jnwb_ext/spike_counts.py:1-176`):** Implements flat-CSR binary-search windowing (`window_counts_csr`) and uniform/non-uniform binning (`bin_counts_csr`) with an optional `@njit(parallel=True, cache=True)` fast path and pure-NumPy fallback (measured `15.5×` windowing and `24.6×` binning speedups on empirical workloads).
- **Recommended upstream transfer (`0.3.6`, no new public symbol required):**
  1. **Accelerate `SpikeTrainsCSR.window_counts` and `bin_counts` in place** with a vectorized/Numba optional kernel (strictly preserving `jnwb`'s half-open/closed edge semantics, `label="center"|"right"`, `dtype` overflow refusal, and deterministic CPU parity against the pure-NumPy reference).
  2. **Keep Numba optional** (zero new required core dependency); measure speedup and RSS on representative `464`-unit × `351`-trial synthetic workloads.
  3. **Evaluate the remaining `JNWB-033` GPU kernels** (batched damped-Newton L2 logistic decoder and Schur-complement Granger) *separately*: promote only if benchmarked CPU bottlenecks justify the maintenance cost behind existing `device=` dispatch with CPU/GPU parity receipts.

## 5. Consolidated Provisional Release Sequence & Execution Plan

*Provisional planning constraints only (ceiling `0.3.11`, not mandatory deliverables). Every release requires clean local `jnwb_suite.sh`, `harness_gate.py` (`22/22`), `docs_build.py`, `release_gate.py`, non-writer blocker-focused closure review, green `main` CI, TestPyPI/PyPI parity, and Hamm's per-SHA authorization.*

| Provisional Release | Scope & Exact Dependencies | Closing Tests & Evidence | Expected Scientific Value | Owner-Held Decisions |
|---|---|---|---|---|
| **`0.3.5`** *(records + data integrity)* | **Shipped (`ee081318`, `2026-12-23`, `artifacts/evidence/0.3.5/release_receipt_0.3.5.md`).** Folded records backfill + `JNWB-014` identifiable repair gap + `JNWB-030` LFP `unit`-vs-scale refusal/flag + `JNWB-021` reward-edge ambiguity report + `audit_electrodes(path)` coherence (`jnwb/metadata.py:1124`). | Red-first synthetic NWB fixtures + refusal tests; `release_gate.py` `exit 0`; TestPyPI == PyPI SHA-256 parity. | Eliminates silent data-integrity and unit-scale misinterpretation risks across Omission and HumanIeeg without inventing metadata. | Closed. |
| **`0.3.6`** *(performance + JaxFNE interop)* | **Shipped (`645f9683`, `2026-12-25`, `artifacts/evidence/0.3.6/release_receipt_0.3.6.md`).** `SpikeTrainsCSR` fast-path (`window_counts`/`bin_counts`, optional Numba, pure-NumPy fallback) + bidirectional `jnwb.jaxfne` AGSDR fitting interop aligned to `jaxfne>=0.5.19` + `task-jnwb-caminos` fixture test. Follow-up `dev` optimization (`ac207464`, `d9c90f11`) added single-search galloping + `O(1)` uniform-bin indexing (`2.27×` / `1.52×` single-thread speedup, `0`-diff parity). | Exact parity tests vs pure-NumPy reference, benchmark receipt, CAMINOS + `jaxfne` bridge tests green; `release_gate.py` `exit 0`; TestPyPI == PyPI SHA-256 parity. | Captures verified empirical spike-counting speedups cleanly behind existing contracts; hardens simulation–analysis interop. | Closed (`2026-12-31` release hold for subsequent `dev` commits). |
| **`0.3.7`–`0.3.8`** *(conditional consumer-gated estimators)* | **Only on confirmed active consumer demand:** `JNWB-034` PPC1 (coherent option `kind="ppc0"|"ppc1"` on `pairwise_phase_consistency`), `JNWB-037` intrinsic timescale, `JNWB-038` RRR, `JNWB-031` cross-validated functional clustering, `JNWB-036` Engbert–Kliegl microsaccades. No speculative implementation. | Per estimator: published-reference recovery test with stated tolerance, valid null control, explicit `rng`, skill routing row, mutant killed (`mutation_harness.py`), and non-writer review. | Extends reusable neuroscience primitives only where active manuscripts/analyses require them, using coherent mathematical contracts. | Confirm active demand order; approve public API names/signatures (`F2`) per cycle; `main`/tag/PyPI release. |
| **`0.4.0rc1` → `0.4.0`** *(breaking cleanup + contracts)* | `30-01` (deprecation removals), `34-05` (`[all]` extra split), `30-02` (static declarative contracts `C_f=(D_f,P_f,Q_f,V_f)`, zero runtime wrappers), `30-09` (runtime parity), `30-05` (qualification). Depends on: `0.3.x` closure + **Omission `D8`/`D9` migration tests** (`signal_class`, `DEFAULT_BANDS`, `paths.REPO_ROOT`). | `smoke_installed.py` with `0` deprecation warnings; Omission/HumanIeeg/JaxFNE migration test suite against `0.4.0rc1` TestPyPI wheel; `release_gate.py --published` `0` skipped; full declared Python matrix (`3.12`–`3.15`). | Retires accumulated deprecated aliases, enforces clean extras separation, and formalizes static mathematical contracts without breaking active consumers. | Open `0.4.0`; authorize TestPyPI `0.4.0rc1` and final `0.4.0` release. |

*Manuscript track (`G-3`, `30-06`):* Runs independently; `p8.2` scientific freeze (`2babce77`), historical receipts, and `jnwb==0.3.4` reference environment remain preserved. Any future defect that alters a number reported in `p8.2` is escalated to Hamm rather than silently patched or suppressed (`R9`).

## 6. Consumer Migration Summary (`0.2.16` → `0.3.4`)

For Omission's identity gates when running on `jnwb==0.3.4` (cited from `CHANGELOG.md` and `artifacts/archive/changelog_archive.md`):

- **`0.3.4`:** `[results change: deterministic]` Auto-size `comodulogram` `amp_bw_hz=None` (clamps+warns; `jnwb/spectral/_pac.py`); `SIGNAL_CLASSES` widened (`2->7`); `require_positive_fs` / `resolve_n_jobs` reject bools/non-int floats; `stratify_trials_by_power` checks `ch_names`.
- **`0.3.3`:** `[results change: deterministic]` `mean_diff` computed in `float64` in `compare_conditions` (`jnwb/analyzers.py`); added PAC (`Tort MI`, `ModIndex.m` port, `Canolty MVL`) and trial-matching helpers.
- **`0.3.2`:** `[results change: deterministic]` Refuse bad `axis`/`q` and `<2` `bootstrap_ci` (`jnwb/filtering.py`); performance optimizations with parity.
- **`0.3.1`:** `[results change: deterministic]` Exclude `info["bads"]` by default in MNE `rereference`/QC (`exclude_bads=False` preserves legacy); `repair_lfp_trials` zero-MAD fallback for `<50%` minority channels & unflagged donors; `curate_and_label` edge-zone & `vflip2` gap guards; `vflip` excludes masked bad edges.
- **`0.2.17`–`0.2.21` (archived):** `repair_lfp_trials` per-channel MAD & checks; `SpikeTrainsCSR` non-finite/corrupt refusal; `evoked_csd_sink` default C1+C2+C3; `wpli` segment detrending; `_granger` AIC VAR order; `paired=True`+`groups` block scheme; PSI FDR pair count `N(N-1)/2`; `response_zscore` `ddof=1`; `detect_trial_cycles` positive gaps; `compare_conditions` plain dict (removed `RenamedKeyDict`); removed `TFRAnalyzer.LEGACY_VIZ_BANDS`, `StatisticalAnalysis.ALPHA_FDR`, `StatisticalAnalysis.clopper_pearson_ci`, `granger_causality`, `MADELANE_*`, `nwb_read_io(mode=)`.

## 7. Rulings Status (`R1`–`R9`)

| Ruling | Status | Summary |
|---|---|---|
| **R1** | Closed (`2026-12-21`) | `v0.3.4` (`691c9b89`) approved, published to PyPI, and verified (`artifacts/evidence/0.3.4/release_receipt_0.3.4.md`). |
| **R2** | Ruled (`2026-12-21`) | `maintenance_only` with bounded, evidenced consumer-driven development. |
| **R3** | Ruled (`2026-12-21`) | Provisional `0.3.x` ceiling `0.3.11` (planning constraint, not mandatory deliverables). |
| **R4** | Ruled (`2026-12-21`) | Consolidate records reconciliation + data-integrity repairs into proposed `0.3.5`. |
| **R5** | Ruled (`2026-12-20`) | Consumers floor at `jnwb >= latest` (`~/.venvs/jnwb` at `0.3.4`). |
| **R6** | Ruled (`2026-12-20`) | Stale records updated on sight (`/mnt/e/repos/jnwb` writable on `dev`). |
| **R7** | Ruled (`2026-12-21`) | Correctness/integrity/performance first; coherent mathematical contracts (not arbitrary symbol caps); conditional estimators gated on active need. |
| **R8** | Ruled (`2026-12-21`) | `0.4.0` requires `0.3.x` closure + consumer migration tests (`signal_class`, `DEFAULT_BANDS`, `paths.REPO_ROOT`); `0.4.0rc1` TestPyPI first. |
| **R9** | Ruled (`2026-12-21`) | Preserve `p8.2`, historical receipts, and `0.3.4` reference environment; do not suppress correctness fixes; escalate manuscript-impacting defects. |
