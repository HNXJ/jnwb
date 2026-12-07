# Opening Audit, 0.2.20

Audited `jnwb@dev@dedc1c6d` (`v0.2.19` released at `main@40612106`) on 2026-12-07 across three read-only passes: MNE/`devour` bridge, public API/module/scope reconciliation, and performance/hot-path baselines.

## 1. MNE / `devour` Bridge (`jnwb/devour/_mne.py`)

Only one MNE function exists (`jnwb.devour.from_mne`, 270 LOC, one-way `BaseRaw -> NWB`). Zero `NWB -> MNE`, zero `BaseEpochs`/`Evoked`, zero direct MNE analysis. Observed deficiencies:
- `first_samp` alignment bug: `_mne.py:151,254-270` leaves `starting_time_s=0.0` while dividing event samples by `fs_hz`, shifting events on non-zero-`first_samp` or cropped FIF recordings.
- Event schema mismatch: `_mne.py:152-154` writes `event_code`, whereas `jnwb.events()` defaults `code_column="codes"` (`jnwb/nwb_events.py:256`).
- `picks` / channels / bads: custom `_resolve_picks_indices` (`_mne.py:51-79`) fails on type strings (`"eeg"`, `"seeg"`, `"data"`), bool masks, and allows duplicates; `ch_types` and `info["bads"]` are silently dropped.
- Units & geometry: `_mne.py:24,82-109,257` hardcodes `unit="V"` for 7 volt types without checking FIFF scaling, rejects `(0,0,0)`, writes tuple text into `location`, drops `coord_frame` and `dig`/montage, and fabricates `device="recording_device"` / `group_name="probe"` (`_arrays.py:141-147`).
- Annotations & referencing: `raw.annotations`, `custom_ref_applied`, and `projs` (active/inactive) are silently ignored.
- Lazy loading & provenance: `_mne.py:252` + `_arrays.py:343` force 2x full-recording RAM copy ignoring `preload=False`; `MutationReport` reports `category="write or create"`, `source_type="NWBFile"`, and drops `raw.filenames`, `mne.__version__`, `first_samp`, and loss manifest.
- CI blind spot: `.github/workflows/workflow.yml:157,256,294` never installs `[devour]` or sets `JNWB_REQUIRE_MNE=1`.

## 2. Public Surface, Scope & Simplification

- `jnwb/`: 103 `.py` (48,524 LOC), 44 non-private top-level modules, 243 `__all__` exports, 26 `[FROZEN]` functions, 13 shipped skills.
- Import latency (`artifacts/benchmarks/performance/import_breakdown.json`): `import jnwb` takes `985 ms` warm / `4,554 ms` cold (`77.4 MiB`, `1,202` modules) due to 14 eager imports in `jnwb/__init__.py` (`rsa`, `jrsa`, `permutation` -> `pandas`, `continuous`, `wavemap`, etc.).
- `release_plan.json` carries 18 `0.2.20` items matching `artifacts/roadmap.md` 1:1. Five stale waits (`18-06`, `19-03`, `17-163`, `17-77`, `19-30`) are cleaned at opening; 4 items are externally blocked (`19-35..37` on `omission`, `17-102` GLO figures on Bastos lab).
- `tests/`: 301 `.py` (117,928 LOC, `442.44 s` at `dedc1c6d`), including 118 process/governance test files (45,719 LOC) and 8 cycle/audit-stamped test files.
- `artifacts/benchmarks/performance/complexity_inventory.md` had 3 drifted statements (`band_power` CUDA, `LinearSVC`, BLAS pinning).

## 3. Performance Hot Paths

- P0: `jnwb/__init__.py` eager imports; `metadata.py` `to_dataframe().copy()` on ragged columns; `nwb_inspect.py` `acquisition_channel` 1-ch full reads; `nwb_events.py` Python row loop & full-channel `edges_near_events`; `devour._mne` forced `get_data()`; `tfr.py:188-226` `_convolve_gpu` (26 H2D / 25 D2H) & `_convolve_jax` unpadded prime FFTs; `tfr_accumulator.py` per-trial temporaries.
- P1: `cross_area_coherence` (`[FROZEN]`, 51x redundant `lfp_area1` FFTs); uncached `dpss`; `aperiodic_fit` Python `polyfit` loop; `imaginary_coherency` (`[FROZEN]`, 3x FFTs); `_welch_csd_gpu` index gather; `directed_network` `(N-1)x` node recomputation; `granger` (`[FROZEN]`, FWL-QR surrogates in helpers); `psi` trial-perm FFT recompute; `transfer_entropy` `np.unique` vs `bincount`; `onset_fitting` 3-param LSQ vs 1D VarPro; `jrsa` recomputing `pdist` per permutation; `vflip2` double SVD; `zflip`/`xflip` dropped `rfft` magnitude cache; `laminar_curation` duplicate Welch/decimate; `_backend.py` uncached device probes; `_parallel.py` lacking `prefer="threads"` and worker BLAS pinning.

## 4. Owner Rulings (`artifacts/rulings/2026-12-07.md`)

Hamm approved `R1–R10` Option 1 (`"approve all suggesteds ;"`), opening `0.2.20` Waves 0–5 with numeric optimization targets frozen after the Wave 0 `0.2.19` baseline receipt (`baseline_0.2.19.json`).
