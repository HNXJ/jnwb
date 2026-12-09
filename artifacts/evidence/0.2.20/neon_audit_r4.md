# Gemini Neon Deep Audit — Round 4 Reassessment (`41fc2a9a`)

- **Model:** `gemini-4-neon-high` (`agy` CLI `--mode plan`)
- **Target commit:** `41fc2a9aff47a9a352fb63b58d63708b8836053a` (`/mnt/e/repos/_jnwb_w1`, `dev`)
- **Duration (ms):** ``
- **Token telemetry:** `{'input_tokens': 474079, 'output_tokens': 61303, 'thinking_tokens': 43522, 'cache_read_tokens': 5655457, 'total_tokens': 535382}`
- **Conversation ID:** `c9a6c261-1027-4b70-a71f-b2259cbc752f`

---

# Independent Scientific Software Referee Audit — `HNXJ/jnwb 0.2.20` (Round 4, Wave 11)

- **Target commit:** `41fc2a9aff47a9a352fb63b58d63708b8836053a` (`dev`, `/mnt/e/repos/_jnwb_w1`) vs R3 baseline `8a802dd49cbc6a6c5e051f694c888ce4b56217de` (`69` files, `+1818 / -277`).
- **Consumer baseline reviewed:** `/mnt/d/cowork/REVIEW_main-oxm-of-jnwb-0220.md` (`F1–F20`, `JNWB-033`, repo detox).
- **Read-only execution scope `[observed]`:** No files were modified. Read-only checks run via `~/.venvs/jnwb/bin/python` (`PYTHONDONTWRITEBYTECODE=1`):
  - `scripts/harness_gate.py`: `21/22 PASS`, `1 FAIL` (Gate 20: untracked `artifacts/state.md` still records `8a802dd4`).
  - `scripts/docs_form_gate.py`: `12/12 PASS`.
  - `ruff check --no-cache --select C901 jnwb/`: `PASS` (`0` violations).
  - `ruff check --no-cache --select F401,F841,F811` on Wave 11 files: `7` violations (`jnwb/mne/_convert.py:24`, `jnwb/onset_fitting.py:264`, `scripts/workflow_checks.py:14`, `tests/test_paths.py:288,347,376,439`).
  - `pytest -p no:cacheprovider -q` on all 12 Wave 11 modified test files + `tests/test_skills_validation.py`: `1603 passed, 1 skipped` (`104.18 s`).
- **Concurrent working-tree note `[observed]`:** While inspecting `/mnt/e/repos/_jnwb_w1`, uncommitted edits appeared in 4 files (`artifacts/fact_stack.md`, `jnwb/permutation.py`, `jnwb/statistics/_cluster.py`, `tests/test_statistics.py`) addressing `R4-01` and `R4-02` in the live tree. All line citations and verdicts below are anchored strictly to committed `41fc2a9a` (`git show 41fc2a9a:...`), with the live uncommitted state noted where relevant.

---

## 1. Verdict

**`REVISE`**

`[derived]` Wave 11 delivers substantial scientific and performance upgrades across `F1–F20` and `JNWB-033`, with `0 [BLOCKER]` defects. However, commit `41fc2a9a` carries **`6 [MAJOR]`** and **`9 [MINOR]`** defects—including an excluded-window violation in `matched_empty_time_null` (`R4-01`), a docs/skill-contradicting `ValueError` on `cluster_permutation_test(..., threshold=None, cluster_alpha=...)` (`R4-02`), author-updated `frozen_validated.json` hashes with stale `verified_at` SHAs (`R4-03`), silently ignored `dtype` on `bin_spikes(..., output="rate")` (`R4-04`), unbacked peak-RAM/loop-free claims and input-validation gaps in `SpikeTrainsCSR` (`R4-05`), and double-fitting / unhandled `ImportError` in `jrsa` Granger metadata (`R4-06`)—requiring revision before `0.2.20` RC requalification (`20-34`).

---

## 2. Weighted Score Breakdown (`R1 -> R2 -> R3 -> R4` out of `100`)

| Criterion | R1 | R2 | R3 | R4 (`41fc2a9a`) | Delta (R3→R4) | Evidence-Backed Rationale |
|---|---:|---:|---:|---:|---:|---|
| Scientific & mathematical rigor (`/25`) | 17 | 22 | 24 | **21** | -3 | `[observed]` Strong additions: paired block sign-flip exchangeability (`F5`), common-sample Granger AIC refit (`F10`), CSD shrinkage/FWER/non-uniform onset duration (`F2, F9, F14, F20`), `wpli(detrend=...)` (`F3`), TE low-N warning (`F16`). Deductions: `-2` (`R4-01`: `matched_empty_time_null` fallback can emit excluded points at `41fc2a9a`), `-1` (`R4-02`: `threshold=None, cluster_alpha=...` raises at `41fc2a9a`), `-1` (`R4-11`/`R4-13`/`R4-14`: unadjusted `onset_z` under `fwer_correction`, zero-MAD `|z|<=1` artifact blinding, small 2-D adjacency ambiguity). |
| MNE, NWB & JaxFNE interoperability and metadata integrity (`/20`) | 10 | 15 | 19 | **17** | -2 | `[observed]` Solid `compute_tfr(out_path=...)` HDF5 sink (`F1`), `_ThreadSafeH5Pool` + `__deepcopy__` (`F8`), `nwb_fingerprint` `exclude_groups`/open-handle/root-attrs/`RegionReference` (`F4`), `open_hdf5_array` (`F18`), `SpikeTrainsCSR.from_nwb` (`F17`). Deductions: `-1` (`R4-05`: `SpikeTrainsCSR.__init__` lacks 1-D/sorted checks and `unit_spikes(-1)` returns empty), `-1` (`R4-07`/`R4-08`/`R4-09`/`R4-12`: `_ThreadSafeH5Pool` init race, `open_hdf5_array` 0-D/external/`mmap` lifetime, `compute_tfr` `Evoked` silent ignore of `out_path`, `nwb_fingerprint` `include_root_attrs=True` ignored under `include_attrs=False`). |
| Numerical stability, CPU/GPU parity & performance evidence (`/15`) | 9 | 12 | 15 | **12** | -3 | `[observed]` `TFRAccumulator.write(m2_dtype="auto")` prevents Volt-scale `M2` underflow (`F7`); CuPy linear detrend matches SciPy (`F3`); `benchmark_wave11.py` runs under `OMP_NUM_THREADS=1`. Deductions: `-1` (`R4-04`: `bin_spikes(output="rate", dtype=np.float32)` silently ignores `dtype`), `-1` (`R4-05`/`R4-06`: `SpikeTrainsCSR.bin_counts` allocates `int64` -> `10 B/bin` peak; `jrsa` Granger refits twice), `-1` (`R4-09`/`R4-10`: `performance_report_0.2.20.md` omits `0.97x` `_stream_epochs_tfr` row from `wave11_benchmarks.md`; `from_h5` fails on 0-D). |
| Documentation quality & docs–implementation agreement (`/15`) | 9 | 13 | 14 | **12** | -2 | `[observed]` `docs_form_gate.py` `12/12 PASS`; `docs/api.md`, `docs/mne.md`, `docs/laminar.md`, `docs/reading_nwb.md`, `docs/execution.md`, `docs/numerical_changes.md`, and `CHANGELOG.md` updated. Deductions: `-1` (`R4-02`: `docs/common_mistakes.md:483` documents `threshold=None`, which fails at `41fc2a9a`), `-1` (`R4-04`/`R4-05`/`R4-11`/`R4-15`: `wpli` and `bin_spikes` docstrings omit new kwargs, `evoked_csd_sink` docstring omits `* int(win.sum())`, `docs/api.md:28` exposes private `jnwb._bins`). |
| Skills & progressive context retrieval quality (`/10`) | 7 | 9 | 10 | **8** | -2 | `[observed]` `test_skills_validation.py` passes and routes `SpikeTrainsCSR`/`open_hdf5_array`. Deductions: `-1` (`R4-02`: `skills/jnwb-statistics/references/statistics_and_nulls.md:12` advertises `threshold=None`), `-1` (`R4-05`/`R4-15`: `skills/jnwb-spiking/references/spiking_and_onsets.md:4` falsely claims `"without Python-per-unit loops"`; `skills/jnwb-lfp-spectral/references/coupling.md:4` omits `detrend="constant"` and keeps deprecated `freq_range=`). |
| Verification, null controls & release integrity (`/15`) | 12 | 12 | 15 | **11** | -4 | `[observed]` `1603 passed, 1 skipped` on Wave 11 + skill tests; `ruff C901` clean; strong FWER and `SNR=0` null tests. Deductions: `-2` (`R4-03`: `frozen_validated.json` self-updated in author commit with stale `verified_at` SHAs and missing mutant-killers), `-1` (test blind spots for `R4-01`, `R4-02`, `R4-04`, `R4-06`, `R4-07`), `-1` (`R4-15`: detox regressions in `tests/test_paths.py`, `jnwb/onset_fitting.py:264`, `jnwb/mne/_convert.py:24`, `scripts/workflow_checks.py:14`, stale `fact_stack.md:196`, Gate 20 stale `state.md`). |
| **Total (`/100`)** | **64** | **83** | **97** | **81** | **-16** | **`REVISE`** (`0 [BLOCKER]`, `6 [MAJOR]`, `9 [MINOR]`). |

---

## 3. Finding-by-Finding Audit of `F1–F20`, `JNWB-033`, and Repo Detox

| Item | Status at `41fc2a9a` | Verified Evidence (`path:line`) & Remaining Gaps |
|---|---|---|
| **F1** | `PARTIALLY_FIXED` | `[observed]` Bounded-RAM HDF5 sink added in [jnwb/mne/_analysis.py:150-199](file:///mnt/e/repos/_jnwb_w1/jnwb/mne/_analysis.py#L150-L199) (`70.4%` lower traced peak RAM, `rtol=1e-11` parity at [tests/test_mne_analysis.py:312-344](file:///mnt/e/repos/_jnwb_w1/tests/test_mne_analysis.py#L312-L344)). Gap: `R4-09` (`Evoked` silently ignores `out_path`; non-atomic overwrite). |
| **F2** | `VERIFIED_FIXED` | `[observed]` 6 provenance keys added to `evoked_csd_sink` including early returns ([jnwb/laminar_curation.py:467-471](file:///mnt/e/repos/_jnwb_w1/jnwb/laminar_curation.py#L467-L471)). Minor migration note: `R4-11`. |
| **F3** | `PARTIALLY_FIXED` | `[observed]` `wpli(..., detrend="constant"|"linear"|None|False)` implemented with matching CPU/CuPy paths ([jnwb/spectral/_coupling.py:1218,1297-1301,1327-1357](file:///mnt/e/repos/_jnwb_w1/jnwb/spectral/_coupling.py#L1218)) and tested ([tests/test_spectral.py:1939-1954](file:///mnt/e/repos/_jnwb_w1/tests/test_spectral.py#L1939-L1954)). Gap: `R4-15` (docstring and skill not updated). |
| **F4** | `PARTIALLY_FIXED` | `[observed]` `exclude_groups`, open `h5py.File`, `include_root_attrs`, `RegionReference` hyperslab/point hashing, and vlen-string inline loop added ([jnwb/paths.py:317-335,402-422,433-465,556-645](file:///mnt/e/repos/_jnwb_w1/jnwb/paths.py#L317-L335); `3.95x` faster). Minor gaps: `R4-12`. |
| **F5** | `VERIFIED_FIXED` | `[observed]` `paired=True` + `groups` defaults to `scheme="block"` with group-level sign flips and warns on explicit `scheme="global"` ([jnwb/statistics/_cluster.py:158-162,355-398](file:///mnt/e/repos/_jnwb_w1/jnwb/statistics/_cluster.py#L158-L162)); hierarchical null FWER verified ([tests/test_statistics.py:1825-1855](file:///mnt/e/repos/_jnwb_w1/tests/test_statistics.py#L1825-L1855)). Minor shape guard: `R4-13`. |
| **F6** | `VERIFIED_FIXED` | `[observed]` `_granger_surrogate_fast` now receives and passes `tgt` in all 3 fallback sites ([jnwb/connectivity/_granger.py:535,556,568,581,875,878](file:///mnt/e/repos/_jnwb_w1/jnwb/connectivity/_granger.py#L535)). |
| **F7** | `PARTIALLY_FIXED` | `[observed]` `TFRAccumulator.write(..., m2_dtype="auto")` auto-promotes `M2` to `float64` on Volt-scale underflow, warns on explicit `"float32"`, and adds `from_h5()` ([jnwb/tfr_accumulator.py:817-890](file:///mnt/e/repos/_jnwb_w1/jnwb/tfr_accumulator.py#L817-L890)). Minor 0-D bug: `R4-10`. |
| **F8** | `PARTIALLY_FIXED` | `[observed]` `_ThreadSafeH5Pool` + `__deepcopy__` added ([jnwb/mne/_convert.py:136-210](file:///mnt/e/repos/_jnwb_w1/jnwb/mne/_convert.py#L136-L210); [tests/test_mne_io.py:363-398](file:///mnt/e/repos/_jnwb_w1/tests/test_mne_io.py#L363-L398)). Minor init race: `R4-07`. |
| **F9** | `VERIFIED_FIXED` | `[observed]` Non-uniform `times_ms` path checks physical elapsed duration `t[re_idx] - t[rs] >= min_dur - 1e-12` ([jnwb/laminar_curation.py:518-542](file:///mnt/e/repos/_jnwb_w1/jnwb/laminar_curation.py#L518-L542)). |
| **F10** | `PARTIALLY_FIXED` | `[observed]` `_granger_fit_common` refits lags `1..max_lag` on exact `data[max_lag - lag:]`, drops warning suppression, and logs `best_lag`/`df_num` ([jnwb/jrsa/_metrics.py:300-341](file:///mnt/e/repos/_jnwb_w1/jnwb/jrsa/_metrics.py#L300-L341)). **Major gap:** `R4-06`. |
| **F11** | `PARTIALLY_FIXED` | `[observed]` Majority-zero-MAD guard warns and prevents `~1e15` 1-LSB z-explosion ([jnwb/artifact_repair.py:301-317](file:///mnt/e/repos/_jnwb_w1/jnwb/artifact_repair.py#L301-L317)). Minor gaps: `R4-14`. |
| **F12** | `PARTIALLY_FIXED` | `[observed]` `_stream_epochs_tfr` slices `obj._data` directly (`preload=True`) or iterates `for ep_full in obj:` (`preload=False`) ([jnwb/mne/_analysis.py:101-116](file:///mnt/e/repos/_jnwb_w1/jnwb/mne/_analysis.py#L101-L116)). Benchmark reporting gap: `R4-09`. |
| **F13** | `PARTIALLY_FIXED` | `[observed]` `adjacency=` supports structuring elements and sparse/dense 2-D graphs ([jnwb/statistics/_cluster.py:47-88](file:///mnt/e/repos/_jnwb_w1/jnwb/statistics/_cluster.py#L47-L88)). Minor small-2D ambiguity: `R4-13`. |
| **F14** | `VERIFIED_FIXED` | `[observed]` `baseline_shrinkage` toward pooled variance + low-SD `UserWarning` added ([jnwb/laminar_curation.py:352-364](file:///mnt/e/repos/_jnwb_w1/jnwb/laminar_curation.py#L352-L364)). Minor pooled-mode echo: `R4-11`. |
| **F15** | `DEFECTIVE` | `[observed]` Physical-time feasibility bounds added, but `_sample_in_admissible_range` at `41fc2a9a` returns `clip(lo_b, starts[0], ends[-1])` when `tot <= 0.0`, emitting excluded timestamps (**`R4-01`**). |
| **F16** | `VERIFIED_FIXED` | `[observed]` `_transfer_entropy` emits `UserWarning` when `len(xt) < int(bins) ** 3` ([jnwb/jrsa/_metrics.py:411-418](file:///mnt/e/repos/_jnwb_w1/jnwb/jrsa/_metrics.py#L411-L418)). |
| **F17 / JNWB-033** | `PARTIALLY_FIXED` | `[observed]` `SpikeTrainsCSR` + `bin_spikes(..., dtype=)` implemented (`2.08x` faster, bit-exact). **Major gaps:** `R4-04` (`output="rate"` ignores `dtype`) and `R4-05` (`int64` peak allocation, Python per-unit loop vs skill claim, `__init__` validation, `unit_spikes(-1)`, `jnwb._bins` in `docs/api.md`). |
| **F18** | `PARTIALLY_FIXED` | `[observed]` `open_hdf5_array` implements read-only contiguous `np.memmap` (`1.57x` faster) + automatic `h5py` fallback ([jnwb/nwb_io.py:412-481](file:///mnt/e/repos/_jnwb_w1/jnwb/nwb_io.py#L412-L481)). Minor gaps: `R4-08`. |
| **F19** | `DEFECTIVE` | `[observed]` `cluster_alpha` computes exact `stats.t.isf(p_tail, df)` when `threshold` is omitted, but rejects `threshold=None` as documented in docs and skills (**`R4-02`**). |
| **F20** | `PARTIALLY_FIXED` | `[observed]` `fwer_correction` (`"bonferroni"`, `"baseline_max"`) suppresses `SNR=0` false accepts on `strongest_contact` ([jnwb/laminar_curation.py:491-500](file:///mnt/e/repos/_jnwb_w1/jnwb/laminar_curation.py#L491-L500)). Minor gaps: `R4-11`. |
| **Repo Detox** | `PARTIALLY_FIXED` | `[observed]` `.claude/settings.json` untracked (`git ls-files .claude/` empty), `.claude/` & scratch globs gitignored ([.gitignore:33-36,50](file:///mnt/e/repos/_jnwb_w1/.gitignore#L33-L36)), `AGENTS.md:83` updated, redundant `scripts/` local imports removed. Regressions: `R4-15`. |

---

## 4. Detailed Findings (`0 [BLOCKER]`, `6 [MAJOR]`, `9 [MINOR]`)

### `[MAJOR]` Findings

- **`R4-01 [MAJOR]` — `matched_empty_time_null` fallback emits points inside `exclude_windows` (`F15`)**
  - **Location:** [jnwb/permutation.py:653-662](file:///mnt/e/repos/_jnwb_w1/jnwb/permutation.py#L653-L662) (commit `41fc2a9a`).
  - **Evidence:** `[observed]`/`[derived]` When `_sample_with_physical_gap` enters the sequential/Gibbs fallback and `[lo_b, hi_b]` intersects admissible intervals only at boundary point(s) (`tot == 0.0`), line 661 executes `return float(np.clip(lo_b, starts[0], ends[-1]))`. Counterexample: admissible intervals `[0.0, 0.7]`, `[1.5, 1.51]`, `[2.0, 2.7]` with `k = 4`, `min_gap = 0.6` give `earliest = [0.0, 0.6, 1.5, 2.1]`, `latest = [0.7, 1.5, 2.1, 2.7]`. Sampling `out[0] = 0.5` sets `lo_1 = 1.1`, `hi_1 = 1.5` (`tot = 0.0`), and line 661 returns `1.1`, strictly inside excluded window `(0.7, 1.5)`.
  - **Fix:** Project `tot <= 0.0` onto an admissible point within `[lo_b, hi_b]` (e.g., midpoint-clipped to `[starts, ends]` as seen in the concurrent uncommitted working-tree diff) and add a regression test that forces the fallback branch (`k >= 4` tight multi-window fixture) and asserts both `np.all(np.diff(out) >= min_gap)` and admissibility of every point.

- **`R4-02 [MAJOR]` — `cluster_permutation_test(..., threshold=None, cluster_alpha=...)` raises `ValueError` contrary to docs and skills (`F19`)**
  - **Location:** [jnwb/statistics/_cluster.py:301-318](file:///mnt/e/repos/_jnwb_w1/jnwb/statistics/_cluster.py#L301-L318) (commit `41fc2a9a`); [docs/common_mistakes.md:483](file:///mnt/e/repos/_jnwb_w1/docs/common_mistakes.md#L483); [skills/jnwb-statistics/references/statistics_and_nulls.md:12](file:///mnt/e/repos/_jnwb_w1/skills/jnwb-statistics/references/statistics_and_nulls.md#L12).
  - **Evidence:** `[observed]` Both `docs/common_mistakes.md:483` and `skills/jnwb-statistics/references/statistics_and_nulls.md:12` instruct callers to pass `threshold=None` to calibrate from `cluster_alpha`. At `41fc2a9a`, `_resolve_cluster_threshold` checks `if not isinstance(threshold, Default): raise ValueError(...)`, which rejects `threshold=None` (`isinstance(None, Default)` is `False`). Also, `threshold=None, cluster_alpha=None` hits `float(None)` (`TypeError` instead of `ValueError`). *(An uncommitted working-tree edit addresses both; commit and test it.)*

- **`R4-03 [MAJOR]` — `artifacts/process/frozen_validated.json` self-updated in author commit with stale `verified_at` SHAs**
  - **Location:** [artifacts/process/frozen_validated.json:167-175,217-225,278-294](file:///mnt/e/repos/_jnwb_w1/artifacts/process/frozen_validated.json#L167-L175); [scripts/gates/frozen.py:117-121](file:///mnt/e/repos/_jnwb_w1/scripts/gates/frozen.py#L117-L121); [AGENTS.md:14](file:///mnt/e/repos/_jnwb_w1/AGENTS.md#L14).
  - **Evidence:** `[observed]` Commit `41fc2a9a` modified `granger`, `cluster_permutation_test`, and `bin_spikes` and rewrote their `sha256` digests in the same commit while leaving `verified_at` at old historical commits (`a61b1d39`, `ab171c0d`, `e100f490`) whose ASTs do not match the new digests, and without adding mutant-killing tests for the new branches (`scheme="block"`, `cluster_alpha`, `adjacency`, `dtype=`). Because `AGENTS.md:14` states `"a review may skip an entry whose hash matches"`, updating hashes without independent verification and current `verified_at` SHAs defeats Gate 19's provenance contract.
  - **Fix:** After repairing `R4-02` and `R4-04`, independently re-verify all 3 functions, record the new `verified_at` commit SHA, and add killing tests covering the new branches to `killed_by`.

- **`R4-04 [MAJOR]` — `bin_spikes(..., output="rate", dtype=...)` silently ignores non-integer `dtype` (`F17`)**
  - **Location:** [jnwb/connectivity/_trials.py:168-192,250-254](file:///mnt/e/repos/_jnwb_w1/jnwb/connectivity/_trials.py#L250-L254); [jnwb/_precision.py:96](file:///mnt/e/repos/_jnwb_w1/jnwb/_precision.py#L96); [tests/test_precision_switch.py:593-596](file:///mnt/e/repos/_jnwb_w1/tests/test_precision_switch.py#L593-L596).
  - **Evidence:** `[observed]` Lines 250–254 reject integer `dtype` when `output == "rate"`, then compute `out = counts / bin_sec if output == "rate" else _cast_spike_counts(...)`. Requesting `bin_spikes(..., output="rate", dtype=np.float32)` passes validation and silently returns `float64`, violating the `BY_REQUEST` contract in `jnwb/_precision.py:96` (`test_precision_switch.py:593-596` only exercised default `output="count"`). `dtype` is also absent from `bin_spikes`'s docstring (`:168-192`).
  - **Fix:** Cast `(counts / bin_sec).astype(dt, copy=False)` when `output == "rate"` and `dtype is not None` (or refuse `dtype` for `"rate"` explicitly), document `dtype` in `Args:`, and test `output="rate", dtype=np.float32`.

- **`R4-05 [MAJOR]` — `SpikeTrainsCSR` peak-memory overclaim, false loop-free skill claim, missing `__init__` guards, and private module exposure (`F17` / `JNWB-033`)**
  - **Location:** [jnwb/_bins.py:297-319,386-391,411-419](file:///mnt/e/repos/_jnwb_w1/jnwb/_bins.py#L297-L319); [skills/jnwb-spiking/references/spiking_and_onsets.md:4](file:///mnt/e/repos/_jnwb_w1/skills/jnwb-spiking/references/spiking_and_onsets.md#L4); [docs/execution.md:34](file:///mnt/e/repos/_jnwb_w1/docs/execution.md#L34); [docs/api.md:28](file:///mnt/e/repos/_jnwb_w1/docs/api.md#L28).
  - **Evidence:** `[observed]`
    1. `bin_counts` (`:411-419`) allocates the full `(n_units, n_onsets, n_bins)` array in `np.int64` (`8 B/bin`) and only casts to `uint16` (`2 B/bin`) at return (`10 B/bin` peak = `1.25x` larger than `float64`, vs the `4.0x smaller` array-size claim; same `int64` preallocation in `window_counts` at `:386`).
    2. `skills/jnwb-spiking/references/spiking_and_onsets.md:4` claims `"without Python-per-unit loops"`, contradicting `for u_i in range(self.n_units):` at `jnwb/_bins.py:387,412`.
    3. `__init__` (`:297-305`) does not validate `st.ndim == 1`, finiteness, or per-unit sortedness even though `bin_counts` passes `is_sorted=True` to `np.searchsorted`; `unit_spikes(-1)` (`:319`) evaluates `self.spike_times[indptr[-1]:indptr[0]]`, silently returning an empty slice instead of the last unit or `IndexError`.
    4. `docs/api.md:28` exposes `## Module: jnwb._bins`, the only private module heading in the entire API reference.
  - **Fix:** Allocate `out` directly in `dt` with per-unit overflow checks before writing each slice; normalize or reject negative `unit_index`; enforce `st.ndim == 1`, finiteness, and sortedness (or add `_trusted=True` for internal `from_trains`); re-export/relocate `SpikeTrainsCSR` under a public module (e.g., `jnwb.spiking` or `jnwb.spikes`); and fix the skill description to state accurately that per-unit sorting and per-trial Python loops are eliminated.

- **`R4-06 [MAJOR]` — `jrsa(..., metric="granger_ssr_ftest")` breaks optional-`statsmodels` fallback and runs Granger OLS twice (`F10`)**
  - **Location:** [jnwb/jrsa/__init__.py:537-551](file:///mnt/e/repos/_jnwb_w1/jnwb/jrsa/__init__.py#L537-L551); [jnwb/jrsa/_metrics.py:332-344](file:///mnt/e/repos/_jnwb_w1/jnwb/jrsa/_metrics.py#L332-L344).
  - **Evidence:** `[observed]` `_granger` (`_metrics.py:342-344`) catches `ImportError` when `statsmodels` is absent, warns, and returns `NaN`. In `jrsa()` (`__init__.py:549`), `_granger_fit_common(a_g_1d, b_g_1d, max_l)` is invoked a second time **outside** any `try/except ImportError`, crashing when `statsmodels` is missing and doubling the full `max_lag`-loop OLS cost on every single-lag `granger_ssr_ftest` call.
  - **Fix:** Return/cache `best_lag` from the single `_granger` evaluation (or guard `__init__.py:549` against `ImportError` and avoid recomputing the OLS sweep).

---

### `[MINOR]` Findings

- **`R4-07 [MINOR]` — `_ThreadSafeH5Pool` lazy initialization race on first concurrent read (`F8`)**
  - **Location:** [jnwb/mne/_convert.py:165-170,186-195](file:///mnt/e/repos/_jnwb_w1/jnwb/mne/_convert.py#L165-L170); [tests/test_mne_io.py:388-390](file:///mnt/e/repos/_jnwb_w1/tests/test_mne_io.py#L388-L390).
  - **Evidence:** `[observed]` `_get_extra_h5f` does an unlocked check-then-set on `extra["_h5pool"]`. If multiple threads call `get_data()` before any main-thread read (masked in `test_mne_io.py:388` by `ref = backed.get_data()` prior to `ThreadPoolExecutor`), competing pools can be created and orphaned from `_close_extra_h5fs()`. Initialize `_ThreadSafeH5Pool` in `_NWBBackedRaw.__init__` (or under a lock).

- **`R4-08 [MINOR]` — `open_hdf5_array` edge cases: 0-D scalar crash, external HDF5 storage, and unclosed `mmap` lifetime (`F18`)**
  - **Location:** [jnwb/nwb_io.py:451-472](file:///mnt/e/repos/_jnwb_w1/jnwb/nwb_io.py#L451-L472).
  - **Evidence:** `[observed]`/`[derived]` (1) A 0-D contiguous scalar dataset (`shape == ()`, `ds.size == 1`) enters `np.memmap(..., shape=())`, which raises `ValueError`; guard `ds.ndim > 0`. (2) Contiguous external-file datasets (`ds.external` non-empty) are not excluded (`not getattr(ds, "external", None)`). (3) `finally: del mm` (`:472`) does not close `mm._mmap`, leaving the OS mapping open while the caller's `view` variable stays in scope.

- **`R4-09 [MINOR]` — `compute_tfr(out_path=...)` silently ignored on `Evoked`, non-atomic overwrite, and omitted `0.97x` epochs benchmark row (`F1`, `F12`)**
  - **Location:** [jnwb/mne/_analysis.py:153-199,270-308](file:///mnt/e/repos/_jnwb_w1/jnwb/mne/_analysis.py#L153-L199); [artifacts/evidence/0.2.20/wave11_benchmarks.md:11](file:///mnt/e/repos/_jnwb_w1/artifacts/evidence/0.2.20/wave11_benchmarks.md#L11); [artifacts/evidence/0.2.20/performance_report_0.2.20.md:77-84](file:///mnt/e/repos/_jnwb_w1/artifacts/evidence/0.2.20/performance_report_0.2.20.md#L77-L84).
  - **Evidence:** `[observed]` (1) `compute_tfr(evoked, freqs, streaming=True, out_path=...)` falls through to in-memory `ComplexTFR` without raising or writing `out_path`. (2) `h5py.File(dest, "w")` overwrites existing files directly without temp-file atomic rename and omits `ch_names`/`unit` provenance attrs. (3) `wave11_benchmarks.md:11` records `_stream_epochs_tfr` at `125.85 -> 129.77 ms` (`0.97x faster`), and `performance_report_0.2.20.md:77-84` silently omits that 5th row instead of explaining the FFT-dominated noise floor / wrapper overhead.

- **`R4-10 [MINOR]` — `TFRAccumulator.from_h5` fails on 0-D scalar datasets; redundant `dt_mean` logic (`F7`)**
  - **Location:** [jnwb/tfr_accumulator.py:827,860,881-889](file:///mnt/e/repos/_jnwb_w1/jnwb/tfr_accumulator.py#L860-L889).
  - **Evidence:** `[observed]` `write()` supports 0-D `shape == ()` (`:827`), whereas `from_h5()` slices `h5group["n"][:]` (raises `TypeError` on 0-D HDF5 datasets; use `[()]`). Line 860's ternary `dt_mean = np.float64 if (... and dt_m2 is np.float64) else dt_m2` simplifies identically to `dt_mean = dt_m2`.

- **`R4-11 [MINOR]` — `evoked_csd_sink` FWER scope, docstring precision, and return-dict migration note (`F2`, `F14`, `F20`)**
  - **Location:** [jnwb/laminar_curation.py:347-354,423-426,467-471,491-500,521-548](file:///mnt/e/repos/_jnwb_w1/jnwb/laminar_curation.py#L423-L426); [CHANGELOG.md:44](file:///mnt/e/repos/_jnwb_w1/CHANGELOG.md#L44).
  - **Evidence:** `[observed]` (1) `fwer_correction` adjusts `eff_min_sink_z` (`strongest_contact`) but leaves `onset_z` (`earliest_contact`/`earliest_onset_ms`) unadjusted, allowing finite `earliest_onset_ms` when `strongest_contact` is rejected as `NaN` under `SNR=0` nulls. (2) Docstring `:424-426` says `"one-sided across valid contacts"` (omitting `* int(win.sum())` used at `:494`) and `"baseline sink maximum"` (while `:497` uses two-sided `np.abs(z)`). (3) `baseline_mode="pooled"` with `baseline_shrinkage > 0` silently ignores shrinkage while echoing it in `out`. (4) Adding string values (`edge_policy`, `baseline_mode`, `fwer_correction`) to `out` broke `all(np.isnan(v) for v in out.values())` in 5 tests (`tests/test_laminar_curation.py:178,243,253,610,650`) and should be called out in `CHANGELOG.md`.

- **`R4-12 [MINOR]` — `nwb_fingerprint` `include_root_attrs` gating, empty `exclude_groups`, and type hints (`F4`)**
  - **Location:** [jnwb/paths.py:442-445,478-485,557-593](file:///mnt/e/repos/_jnwb_w1/jnwb/paths.py#L442-L445); [docs/api.md:155](file:///mnt/e/repos/_jnwb_w1/docs/api.md#L155).
  - **Evidence:** `[observed]` (1) `_hash_hdf5_nodes` checks `if include_attrs and include_root_attrs:`, silently ignoring explicit `include_attrs=False, include_root_attrs=True` contrary to `nwb_fingerprint`'s docstring (`:592`). (2) `exclude_groups=("",)` or `("/",)` normalizes to `"/"` and silently excludes nothing (should raise `ValueError`). (3) Signatures of `nwb_fingerprint` and `sha256_groups` still annotate `path: str | os.PathLike` rather than allowing `h5py.File`.

- **`R4-13 [MINOR]` — `cluster_permutation_test` dense-graph ambiguity on small 2-D shapes and `paired=True` `groups` rank check (`F5`, `F13`)**
  - **Location:** [jnwb/statistics/_cluster.py:60-67,380-389](file:///mnt/e/repos/_jnwb_w1/jnwb/statistics/_cluster.py#L60-L67).
  - **Evidence:** `[observed]` (1) For 2-D trailing shapes with `n_feat <= 3` (e.g., `(1, 3)`), a dense `(3, 3)` graph adjacency matches `len(trailing_shape) == 2 and all(d <= 3 for d in arr.shape)` and is misclassified as a `ndimage` `"structure"`. (2) Under `paired=True`, `groups` checks only `groups_arr.shape[0] != n_obs` without `groups_arr.ndim == 1`, so a 2-D `(n_obs, k)` array or 2-tuple when `n_obs == 2` fails later in `block_flips[block_codes]`.

- **`R4-14 [MINOR]` — `repair_lfp_trials` redundant MAD pass and zero-MAD saturation blinding (`F11`)**
  - **Location:** [jnwb/artifact_repair.py:299-317](file:///mnt/e/repos/_jnwb_w1/jnwb/artifact_repair.py#L299-L317).
  - **Evidence:** `[observed]` Lines 301–302 recompute `diff_seg` and `np.median(np.abs(diff_seg))` after `_floored_robust_z` just computed them. Also, scaling affected channels by `max_abs_ch` forces `|z| <= 1.0`, so any trial with `>= 50%` zero-MAD channels has `synchrony <= 1.0 < z_thresh`, suppressing detection even for large simultaneous rail artifacts (document this behavior alongside the warning).

- **`R4-15 [MINOR]` — Incomplete repo detox, stale docstrings/skills, and line-pointer drift**
  - **Location:** [tests/test_paths.py:288,347,376,439](file:///mnt/e/repos/_jnwb_w1/tests/test_paths.py#L288-L439); [jnwb/onset_fitting.py:264](file:///mnt/e/repos/_jnwb_w1/jnwb/onset_fitting.py#L264); [jnwb/mne/_convert.py:24](file:///mnt/e/repos/_jnwb_w1/jnwb/mne/_convert.py#L24); [scripts/workflow_checks.py:14](file:///mnt/e/repos/_jnwb_w1/scripts/workflow_checks.py#L14); [jnwb/spectral/_coupling.py:1218,1239-1250](file:///mnt/e/repos/_jnwb_w1/jnwb/spectral/_coupling.py#L1218); [skills/jnwb-lfp-spectral/references/coupling.md:4](file:///mnt/e/repos/_jnwb_w1/skills/jnwb-lfp-spectral/references/coupling.md#L4); [artifacts/fact_stack.md:196](file:///mnt/e/repos/_jnwb_w1/artifacts/fact_stack.md#L196).
  - **Evidence:** `[observed]`
    - Wave 11 introduced 2 unused (`F401`) and 2 duplicate (`F811`) `import numpy as np` lines in `tests/test_paths.py:288,347,376,439`.
    - Deleting `amp0` left `baseline0` unused (`F841`) in `jnwb/onset_fitting.py:264`; `CHANNEL_BY_TIME` (`jnwb/mne/_convert.py:24`) and `import os` (`scripts/workflow_checks.py:14`) remain unused (`F401`).
    - `wpli(..., detrend="constant")` is missing from `wpli`'s `Args:` docstring and `skills/jnwb-lfp-spectral/references/coupling.md:4` (which still uses deprecated `freq_range=`).
    - `artifacts/fact_stack.md:196` secondary line refs `:66, :96-99` for `jnwb/statistics/_cluster.py` drifted onto `_parse_adjacency` / `_labelled_maps`.
    - `artifacts/state.md` needs regeneration (`scripts/reconstruct_state.py`) to clear Gate 20 (`21/22` -> `22/22`) and `blocker_fixpoint_receipt.md` / `release_checklist.md` require rebinding to the post-revision RC SHA in `20-34`.

---

## 5. Required Changes for `ACCEPT` (Round 5)

1. Commit the `R4-01` (`jnwb/permutation.py`) and `R4-02` (`jnwb/statistics/_cluster.py`) fixes with targeted regression tests (`matched_empty_time_null` fallback branch; `threshold=None, cluster_alpha=...`).
2. Fix `R4-04` (`bin_spikes(output="rate", dtype=...)`), `R4-05` (`SpikeTrainsCSR` direct-dtype preallocation, `__init__` validation, `unit_spikes(-1)`, public module home, accurate skill wording), and `R4-06` (`jrsa` single-pass Granger fit + `ImportError` guard).
3. Resolve `R4-03` by independently re-verifying `granger`, `cluster_permutation_test`, and `bin_spikes` after those edits, updating `verified_at` to the verified commit SHA, and adding mutant-killing tests for the new branches to `killed_by`.
4. Clean up `R4-07`–`R4-15` (especially `_ThreadSafeH5Pool` init race, `open_hdf5_array` 0-D/`ds.external`/`mmap` close, `compute_tfr` `Evoked` guard, `TFRAccumulator.from_h5` `[()]`, `wpli` docstring/skill, `ruff F401/F841/F811` detox regressions, `fact_stack.md:196`, and `performance_report_0.2.20.md` Row 5 transparency).
Background `pytest` run (`task-70`) completed with exit code `0`: `1603 passed, 1 skipped` (`104.18 s`), matching the result already reported in the Round 4 referee audit above. Verdict (`REVISE`, `81/100`) and findings (`R4-01`–`R4-15`) are unchanged.

