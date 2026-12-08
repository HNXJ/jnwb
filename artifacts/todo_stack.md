# 0.2.20

Items run in the order listed. Items are deleted when done. 0.2.19's closure: `artifacts/rulings/2026-12-07.md`.

Scope (ruled 2026-12-07, `artifacts/rulings/2026-12-07.md`, R1–R10): architectural, `jnwb.mne` interoperability, package organization, and performance optimization release reconciling the 18 `release_plan.json` items. Wave 0 (rulings R1–R10, opening audit, stacks, `0.2.19` baseline receipt) closed at opening.

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Up to three concurrent lanes (interoperability, numerical performance, scientific validation); a public signature, estimand, or skill change follows Hamm's approved `R1–R10` rulings; edits to `artifacts/process/frozen_validated.json` functions require R4 parity + independent re-verification.

Item fields: `Release`, `Role`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

## Wave 1: organization and repository form

Wave 1 complete (`20-04`, `20-05`, `17-134..141`, `17-135..137`).

## Wave 2: first-class jnwb.mne

Wave 2 complete (`20-06`, `20-07`, `20-08`, `20-09`).

## Wave 3: performance optimization

Wave 3 complete (`20-10`, `20-11`, `20-12`, `20-13`, `20-14`).

## Wave 4: scientific capabilities and dashboard cards

### 18-14 Corrected CSD markers, measured one correction at a time

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-laminar. Blocked by: none.
Writes: `artifacts/evidence/0.2.20/csd_*.md`, `jnwb/laminar_curation.py`, `tests/test_laminar_curation.py`.
- 18-14: `evoked_csd_sink` has boundary differentiation, contact-dependent noise, and onset censoring (47/69 floor-bound). Check: producer script and receipt measure each correction alone against analytical oracles and 3 control families; Hamm rules the proposed method and migration policy before code.

### 18-15 CSD and MUAe layer-4 markers disagree

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-laminar. Blocked by: 18-14.
Writes: `artifacts/evidence/0.2.20/csd_muae_*.md`, `tests/test_laminar_curation.py`.
- 18-15: on 15-11 probes earliest CSD sink and MUAe onset sit 1400 um apart (95% CI 840–2000, n=13). Check: preregistered spec in `artifacts/evidence/0.2.20/`, planted displacement/noise/physiological offset controls in `tests/` pass, and receipt attributes the gap with CI, n, and provenance.

`17-156`, `16-12`, and `17-102` dead-blob pruning completed; undelivered external items (`19-35`, `19-36`, `19-37`, `21-02`) deferred to `0.2.21` per R8 (`artifacts/roadmap.md`).

## Wave 5: docs, review and release qualification

Wave 5a complete (`17-151`, `17-162`, `17-129`).

## Wave 6: verification efficiency and contract consolidation

Wave 6 complete (`20-16`, `20-17`).

## Wave 7: MNE-JNWB and JaxFNE interoperability

### 20-18 Fix P0 `jnwb.mne` bugs and deduplicate helpers

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-mne. Blocked by: none.
Writes: `jnwb/mne/*.py`, `jnwb/devour/_mne_impl.py`, `jnwb/_declarations.py`, `tests/test_mne_io.py`, `tests/test_mne_analysis.py`.
- 20-18: `from_nwb(kind="epochs")` drops codes, `to_nwb` double-counts `first_samp` on `annotations`, `laminar()` mis-scales uV/mV CSD and 3D epochs, and `loc[:3]` drops/mismatches m vs um. Check: all 4 P0 bugs fixed with regression tests, dead `ConversionReport` removed, and helpers unified.

### 20-19 `jnwb.mne` lazy streaming, round-trip, TFR converters, and wrappers

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-mne. Blocked by: 20-18.
Writes: `jnwb/mne/*.py`, `jnwb/devour/_mne_impl.py`, `docs/mne.md`, `skills/jnwb-mne/SKILL.md`, `tests/test_mne_*.py`.
- 20-19: `compute_tfr(streaming=True)` materializes raw/epochs, `_NWBBackedRaw` reopens HDF5 per read, `epochs.metadata`/`invalid_times`/TFR converters are absent, and `filter`/`rereference`/`decode`/`jrsa`/`compare` lack wrappers. Check: bounded-RAM streaming, round-trip, and new wrappers pass parity tests.

### 20-20 `jnwb.jaxfne` multi-trial validation, units, provenance, and MNE interop

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-nwb-io. Blocked by: 20-18.
Writes: `jnwb/jaxfne.py`, `tests/test_jaxfne.py`.
- 20-20: `jaxfne.py` validates only trial 0, hardcodes `RELATIVE_PROXY` / `1970-01-01`, hides `neuron_metadata` in `nwb.notes`, and drops `SimulationViewLike` lineage. Check: multi-trial invariants, explicit units/provenance, and `units` columns pass `tests/test_jaxfne.py`.

## Wave 8: scientific correctness and architecture deduplication

### 20-21 Scientific and mathematical defect fixes across core modules

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb. Blocked by: none.
Writes: `jnwb/connectivity/*.py`, `jnwb/spectral/*.py`, `jnwb/artifact_repair.py`, `jnwb/artifact_detection.py`, `jnwb/statistics/*.py`, `jnwb/jrsa/*.py`, `jnwb/spiking.py`, `jnwb/decoding.py`, `jnwb/filtering.py`, `jnwb/analyzers.py`, `tests/test_*.py`.
- 20-21: `directed_network` `n_jobs`/order, `repair_lfp_trials` absolute MAD floor, `partial_coherence` `K=2`/out-of-band crash, `wpli` DC leakage, paired cluster `t` cancellation/scheme, `jrsa` TE `0.0`/AIC, and small-`n` Rayleigh `p=0` fail controls. Check: red-first tests pass for all fixes.

### 20-22 Architecture deduplication and shared internal helpers

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb. Blocked by: 20-21.
Writes: `jnwb/_lazy_exports.py`, `jnwb/nwb/__init__.py`, `jnwb/signal/__init__.py`, `jnwb/spikes/__init__.py`, `jnwb/jrsa/_metrics.py`, `jnwb/spectral/_coupling.py`, `jnwb/connectivity/_common.py`, `jnwb/laminar/*.py`, `jnwb/trajectory.py`, `tests/test_*.py`.
- 20-22: 7 lazy-facade `__getattr__` copies, 6 Welch paths, identical `_cka`/`_rv`, duplicate derangement/MAD/window helpers, and redundant `U` in `_svd_numpy` inflate maintenance. Check: shared helpers preserve `243+` exports, `C901`, and `rtol=1e-12` parity.

## Wave 9: profile-driven CPU, GPU, and JAX optimization

### 20-23 Profile-driven CPU optimizations and batched coupling paths

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-lfp-spectral. Blocked by: 20-22.
Writes: `jnwb/decoding.py`, `jnwb/laminar/_vflip2.py`, `jnwb/spectral/_coupling.py`, `jnwb/connectivity/*.py`, `jnwb/jrsa/_inference.py`, `jnwb/artifact_repair.py`, `jnwb/_bins.py`, `jnwb/spiking.py`, `tests/test_*.py`.
- 20-23: `nested_cv_linear_svm` (38.9 s/50 bins), `vflip2` (1.16 s), `imaginary_coherency` (4-FFT), `partial_coherence`, `psi`, `jrsa` `cka`/`rv`/`hsic` nulls, `_onset_counts`, and `phase_locking_index` dominate CPU profiles. Check: >=2x-10x speedups at `rtol=1e-12` parity.

### 20-24 GPU/JAX batched TFR convolution and refreshed `0.2.20` baseline

Release: required-0.2.20.
Role: jnwb-developer. Skill: jnwb-lfp-spectral. Blocked by: 20-23.
Writes: `jnwb/tfr.py`, `jnwb/_backend.py`, `artifacts/evidence/0.2.20/baseline_0.2.20.json`, `artifacts/evidence/0.2.20/baseline_0.2.20.md`, `tests/test_complex_tfr.py`, `tests/test_execution_switch.py`.
- 20-24: `_convolve_jax` lacks `@jax.jit` (644 ms cold / 26.8 ms vs 6.45 ms), `_convolve_gpu` loops 25 FFTs, and CPU `c64` computes in `c128`. Check: jitted/batched GPU/JAX + native CPU `c64` pass `rtol=1e-12`/`1e-5` and refresh `baseline_0.2.20`.

### 20-15 Release qualification, remote CI, and publication

Release: release-step-0.2.20.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: 18-15, 20-24.
Writes: `jnwb/__init__.py`, `artifacts/process/release_checklist.md`, `artifacts/process/blocker_fixpoint_receipt.md`, `artifacts/process/release_plan.json`.
- 20-15: qualify `0.2.20` RC (version bump, `assemble_changelog.py`, A1–A6 gates, independent A6 critic `ACCEPT`, remote `workflow_dispatch` across `3.12`/`3.15`/floors/`mne==1.8`/pandas 3/wheel), then await Hamm's per-SHA `main`/tag/PyPI authorization. Check: `release_gate.py --published` rc 0 and 100/100 rubric met.
