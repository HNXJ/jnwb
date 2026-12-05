# 0.2.19 wave B: decision packet

Prepared 2026-12-04 at `dev` 5c27eb6a from the opening audit, `artifacts/evidence/0.2.19/audit_0.2.19.md`
(finding ids below are its ids). Answer through the ruling table: option 1 is the recommendation for every id.
Sections A to C are owner decisions; Section D is resolved by the agent and runs unless you overrule it. Each id
names the todo items it unblocks.

Ruled 2026-12-04: option 1 for every row, W1 to W34 (Hamm: "All option 1"; `artifacts/rulings/2026-12-04.md`); the blockers are discharged in the todo stack.

## A. Scope and new modules

| Id | Decision | Option 1 (recommended) | Other options | Unblocks |
|---|---|---|---|---|
| W1 | Cycle size. The todo stack holds 44 items, about 187 units (S=1, M=3, L=8; sizes in `release_plan.json`), against the 43 units of the plan row | All of it in 0.2.19, run in four waves (defects; speed, CI and form; new API; bridges), so each wave ends at a pushable `dev` | 2: 0.2.19 keeps defects, speed, CI, docs, skills, dashboard and the omission API (about 144); the ground-truth writer, the simulation bridge, devour, 17-130 and 17-161 move to 0.2.20, and 0.2.20's row to 0.2.21. 3: 0.2.19 keeps its 43 units; the audit opens 0.2.20 | the cut line between waves |
| W2 | `jnwb.devour` timing and packaging | Lazy submodule `jnwb.devour` in 0.2.19: `from_arrays` and `from_mat` on core dependencies, `from_mne` behind a new extra `devour = ["mne>=1.8"]`; each builds an `NWBFile` and persists through `jnwb.write_nwb`. The two Colab iEEG notebooks (MATLAB `.mat` with `srate`, MNE) set the `from_mat` and `from_mne` cases | 2: `from_arrays` only. 3: defer to 0.2.20 (the devour design and the critic's pick, made before this directive). 4: a sibling package `jnwb-devour` | 19-33, 19-34 |
| W3 | Devour modalities | ecephys and iEEG: `ElectricalSeries` in `acquisition` or `processing/ecephys`, events as `TimeIntervals`. Optical imaging deferred until jnwb reads ophys; fMRI declined with a pointer to BIDS (NWB has no fMRI type) | 2: add `RoiResponseSeries` from arrays in 0.2.19, with ophys inspection | 19-33, 19-34 |
| W4 | Devour signatures | `unit` required in V, mV or uV and never guessed; every channel needs a name and a location; `session_start_time` tz-aware; `layout` required when the array is square; MNE `Epochs` and `Evoked` refused, `BaseRaw` only; a `.nii` name raises with the BIDS pointer | 2: `unit` defaults to V | 19-33, 19-34 |
| W5 | Reserved errors | Activate `UndeclaredUnitError` and `AmbiguousMappingError` when devour raises them, editing facts D5, D7 and D9, `docs/errors.md`, `docs/writing_nwb.md` and the reserved-error scan (`scripts/fact_graph/effects.py`) in the same change | 2: devour raises `ValueError`; the two stay reserved | 19-33 |
| W6 | Devour declaration category | Declare the callables `convert to NWB`; the report category stays `write or create`; a test compares the two | 2: a new report category, a public change to `write_nwb` | 19-33 |
| W7 | Simulation bridge name | `jnwb.jaxfne`, the name in the directive: a lazy submodule holding `write_simulation_view_nwb(view, *, dst, ...)`, which takes any object with the `JnwbView` fields (a `typing.Protocol`), imports no jaxfne package and adds no extra, so the import boundary (B1, B2) holds; `JnwbTrials` is written as the `trials` table when the view carries one, and `Paradigm` is deferred. The cost: a public name tied to another project (audit jx-3; `artifacts/direction.md`, "Boundary"), where option 2's name is neutral | 2: the same function under a neutral home, `jnwb.write_simulation_view_nwb`. 3: no adapter; jaxfne keeps `pynwb_compat.write_nwb` | 19-32 |
| W8 | Ground-truth writer | `jnwb.testing.ground_truth`: `GroundTruthSpec`, `build_ground_truth_nwb(spec, *, rng)`, `write_ground_truth_nwb(spec, *, dst, rng, overwrite=False, verify=True)`; planted lag, rates, layers and phase locking for positive controls (omission's ask); out of `jnwb.__all__` | 2: public in `jnwb.__all__` | 19-31 |

## B. Public API from the audit and from omission

| Id | Decision | Option 1 (recommended) | Other options | Unblocks |
|---|---|---|---|---|
| W9 | Series unit in `inspect` (io-20, jx-2, a19c-05; omission JNWB-030) | `CONTINUOUS_KEYS` gains `unit`, `conversion` and `offset` from the stored attributes (one key, `unit`); `acquisition_channel` emits `UserWarning` on `RELATIVE_PROXY` | 2: keys only, no warning | 19-23 |
| W10 | `normalize_series_unit(src, *, dst, series_path, to_unit="volts", overwrite=False, verify=True)` | Add it; an unknown or missing stored unit raises `ValueError` in 19-23; 19-33 switches it to `UndeclaredUnitError` when W5 option 1 passes (a19c-06) | 2: no writer; docs show the pynwb edit | 19-23 |
| W11 | `unit_waveforms(nwb, unit_indices=None, *, table="units", check_index=True)` (io-19; omission JNWB-014) | Add it: `(n_channels, n_samples)` per unit, refusing a broken index through `check_ragged_indices` | 2: no symbol; a recipe | 19-22 |
| W12 | `units_table` (io-21; omission JNWB-027) | Accept any `NWBInput`; add the nullable `electrode_row` column and the `channel_col` and depth arguments forwarded to `enrich_units_dataframe` | 2: `NWBInput` only | 19-24 |
| W13 | Bin labels (A2; omission JNWB-024) | Keyword-only `label: Literal["center", "right"] = "center"` on `bin_spikes`, `raster_psth` and every public binning helper; `bin_spikes` is frozen, so it is re-verified (F1) | 2: `bin_spikes` only | 19-25 |
| W14 | `causal_band_envelope(x, fs, band_hz, *, smooth_ms, axis=-1, order=4)` in `jnwb.filtering` (A4; omission ask) | Add it: causal Butterworth band-pass, rectified amplitude, causal smoother over `smooth_ms`, which the caller passes (no literal default, fact B3); returns the amplitude envelope in the input's unit and the filter group delay in ms | 2: a recipe composing `bandpass_filter(zero_phase=False)` | 19-27 |
| W15 | Exchangeable nulls (A5; omission ask) | Public `circular_shift_trials`, `trial_block_permutation` and `matched_empty_time_null` in `jnwb.permutation`, each with `rng`; private copies route through them with RNG streams unchanged | 2: private only | 19-28 |
| W16 | Content fingerprint (omission JNWB-026; io-07) | `nwb_fingerprint(path, *, groups=None, include_attrs=True)`: streaming SHA-256 over the read HDF5 groups and attributes, so a copy keeps it and an edit changes it; `sha256_groups` gains `include_attrs` and streams | 2: a whole-file SHA-256 cached on inode, size and mtime | 19-21 |
| W17 | `compress_fp32` corpus paths (io-03, the critic's first pick) | A required caller argument `paths=` replaces the hardcoded `/processing/spike_train/...` constants; `drop_convolved` deprecated; print becomes logging | 2: keep the constants as a default | 19-20 |
| W18 | `jrsa` align contract (gm-01) | Deprecate the `align` modes and `_resample_axis`; mismatched shapes raise | 2: implement resampling for `align != "none"` | 19-29 |
| W19 | `jrsa` multi-band `phase_slope` (gm-07) | Refuse more than one band with a message naming `phase_slope_index`; refuse an empty band set | 2: report the omnibus z and its p | 19-29 |
| W20 | Literal defaults (gm-08, gm-14) and `jnwb.vis.__all__` (gm-20) | Deprecate the `4124` default of `viz` and the `530.0` ms default of `jnwb.vis.spiking` (callers pass them); drop the unused `vis` import | 2: keep both defaults; add the name to `__all__` | 19-29 |
| W32 | Band tables retired (A3; omission JNWB-029) | `TFRAnalyzer.BANDS` warns for one minor series and its 13 references move to `CANONICAL_BANDS`; `artifact_repair.DEFAULT_BANDS` keeps its warning and is removed once omission stops importing it, as ruling B7 of 2026-12-02 holds (`artifacts/rulings/2026-12-02.md`) | 2: remove `DEFAULT_BANDS` in 0.2.19 too, superseding B7. 3: keep `TFRAnalyzer.BANDS` | 19-26 |
| W33 | PSI FDR family (gm-05) | With a p covering both directions, `directed_network(method="psi")` runs FDR over the upper triangle (family N(N-1)/2) and mirrors q to both cells; the q-values change and the fragment carries `[results change]` | 2: write one direction only. 3: keep the N(N-1) family and document it | 19-04 |
| W34 | MCP event-code column (gm-10) | Drop the code-column guess in `jnwb/mcp_server/event_tools.py`; the caller names the column | 2: list the guess among the fact stack's documented guesses, an edit only you make (`artifacts/fact_stack.md`) | 19-04 |

## C. Skills, docs, examples, CI, plan items

| Id | Decision | Option 1 (recommended) | Other options | Unblocks |
|---|---|---|---|---|
| W21 | New skill `jnwb-nwb-io` (S8) | Write, transform, repair, integrity, validate, compress and devour rows move from `jnwb-nwb-data` to it, with one router row | 2: devour and writer rows stay in `jnwb-nwb-data` | 19-30, 19-33 |
| W22 | Skill size (S11) | Each `SKILL.md` near 550 words; a routing bullet is the call, its use and one pitfall; exception matrices move to docstrings or `docs/10_operation_specifications.md` | 2: 800 words. 3: no cap | 19-30 |
| W23 | Analyzer classes in skills (S9) | Routing rows for the analyzer classes, `confirmatory_compare` and the four `visual_qc` functions, superseding the ruling of 2026-09-29 (`artifacts/rulings/standing.md`, "Public API changes": no new routing rows for the analyzer classes or the unrouted exports) | 2: deprecate the analyzer wrappers instead. 3: reaffirm the 2026-09-29 ruling; no rows | 19-30 |
| W24 | Examples (ge-6, ge-4) | Keep `00_your_own_file`, one `01_end_to_end_analysis` (merging 03, 04, 05, 07, 08), `02_laminar`, `09_open_data`, `10_wavemap`, `unit_quality.ipynb`; delete `examples/quickstart_jnwb.py` (its figures move to `generate_figures.py`; `AGENTS.md` §0 and `docs/recipes.md` repointed) and notebook `01_spectral_and_inference`; tutorial `02_laminar` shows the rejection path | 2: keep the quickstart | 19-14 |
| W26 | CI shape (a19i-06, a19i-13, 17-133) | `test-pandas3` runs on dispatch and weekly, off `main` and tags; a `[dashboard]` extra; tiered CI: torch and jax on one leg each, GPU and omission declared local-only, the Dryad reference declared, each other skip on one leg or under a `JNWB_REQUIRE_*` switch | 2: tiered CI only | 19-09, 17-133 |
| W28 | 12-21 closure | Hamm restates the criteria: planted delay and direction recovered from the jaxfne field by the tests at `bc0bf57a` and `8ebc4487` | 2: close as unavailable and cut fact S13's claim | 12-21 |
| W29 | Frozen functions the speed and API items change (goal F1; a19c-09) | Admit `cross_area_coherence` (A6), `granger` (A8), `cluster_permutation_test` (A9, A13), `label_layers` (A9, gm-25; C901 30 against the cap of 25), `bin_spikes` (W13, A10) and `harmonic_analysis` and `band_power` (18-17 guards) for change, each re-verified by a reviewer that did not write it, bit-identical or `rtol=1e-12` on fixed seeds; gate 19 passes and `git diff artifacts/process/frozen_validated.json` lists each changed frozen function | 2: speed work skips frozen functions | 18-17, 19-12, 19-13, 19-25 |
| W30 | 17-163 skill rows | The 14 of 38 claim rows that cite `skills/` are repaired as the swarm proposed, inside 19-30's rewrite | 2: report only | 17-163, 19-30 |
| W31 | 19-06 skill wording (S1 to S6; S13 is a test edit and needs no ruling) | Skill lines are yours (precedent `artifacts/process/wave_a_decisions_0.2.18.md`, A2 and B1): rule the corrected example and claim lines as the audit states them, no routing row changed | 2: rule each line on the diff before merge. 3: report only, as 17-169 | 19-06 |

## D. Resolved by the agent

| Id | Resolution | Evidence |
|---|---|---|
| C1 | Not done: drop the 3.12 test leg (a19i-09), drop the explicit harness step (a19i-08), remove the README `artifacts/agents.md` link (S15); the audit tables omit the three | critic a19c-07, a19c-10, a19c-08; fact R6; goal 1 |
| C2 | Lab loaders stay in study code: the UM and HF `.mat` layout and its 1e-6 scale are not encoded in devour | facts B2, I2; devour design a19v-02 |
| C3 | jnwb imports no jaxfne package and adds no jaxfne extra; under W7 option 1 the only `jaxfne` string in `jnwb/` is the submodule's name | facts B1, B2; jaxfne design jx-3 |
| C4 | `_vflip2` keeps `np.fft.fft` or guards `columns.max() <= endnsample // 2` before `rfft` | a19c-11 |
| C5 | The jaxfne-side writer defects (proxy units, identifier, depth units; jaxfne design jx-4) go to the jaxfne session as a request; jnwb does not edit that repository | jaxfne output map, item 5 |
| C6 | omission's data repairs JNWB-017 to JNWB-020 are corpus work in the omission repository; JNWB-021 and 028 (eye-timed events), 023 (gaze-break onset) and 031 (cross-validated functional clustering) wait in the roadmap for omission's specs | fact B2; omission feedback items 2 and 3 |
| C7 | 18-17 absorbs A1 and gm-04 (one guard pass); 18-18 is docs finding a19d-08 | audit |
| C8 | 17-130's renames re-verify their frozen functions under the B4 ruling of 2026-12-02; no new ruling | `artifacts/process/wave_a_decisions_0.2.18.md`, B4 |
| C9 | README at most 60 lines: summary, install, one example, a links table; it keeps the `artifacts/agents.md` link and the sentences gates 8 and 13 read (a19d-03; was W25) | Hamm's directive, `artifacts/rulings/2026-12-04.md` ("reduce readme verbosity and keep it short"); precedent: C2 of `wave_a_decisions_0.2.18.md`, a README edit the agent resolved |
| C10 | Dashboard: eight tabs become six; cards for the test receipt (passed, skipped, failed, duration, commit), coverage when measured, skills and releases; public slugs replace roadmap ids (D4, D5, D9; was W27) | Hamm's directive, `artifacts/rulings/2026-12-04.md` (the dashboard "more covering"); no public API, boundary or scientific choice |
| C11 | `scripts/ci_pytest.py` deleted; the workflow calls pytest directly (a19i-12; was part of W26) | an internal wrapper of one pytest call; no public surface |
