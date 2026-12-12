# Objective 2 — JNWB 0.3.0 Toolbox Architecture Characterization

*Grounded in `artifacts/manuscript/results/inventory_030.json` (`jnwb==0.3.0`, SHA `9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`).*

## 1. Architectural Overview

`jnwb==0.3.0` comprises **117 Python modules** organized across **42 top-level logical submodules** and **260 lazy-loaded public exports** (`jnwb.__all__`), backed by **115 mutation-verified primitives**, **46 declared operation contracts** (`jnwb._declarations.DECLARATIONS`), **46 typed scientific invariants**, and **14 signature-checked domain skill specifications** (`skills/`).

The architecture separates three concerns:

1. **Data Representation & Addressing (`nwb`, `nwb_io`, `nwb_inspect`, `nwb_validate`, `nwb_write`, `paths`, `mne`, `devour`):**
   - Lazy, bounded-memory access to NWB files (`read_nwb`, `inspect_nwb`, `nwb_fingerprint`) and bidirectional interoperability with MNE-Python (`jnwb.mne`) and biophysical circuit models (`jnwb.jaxfne`).
   - NWB and MNE are treated as **data representations**, while numerical estimators operate on shared array-level implementations.
2. **Composable Scientific Operators:**
   - **Neuronal & Population (`spiking`, `spikes`, `analyzers`, `unit_quality`, `trajectory`, `rsa`, `decoding`):** Trial-aligned spike extraction, firing-rate / PSTH estimation, autocorrelograms, population trajectories, representational similarity analysis (`jrsa`), and cross-validated decoding.
   - **LFP, Spectral & Laminar (`signal`, `continuous`, `filtering`, `tfr`, `tfr_accumulator`, `spectral`, `laminar`, `laminar_curation`, `onset_fitting`):** Filtering, Morlet/Welch TFR, log-last dB aggregation (`aggregate_to_db`), current source density (CSD), and spectrolaminar depth estimation (`vflip`, `vflip2`, and gain-invariant `vflip_gi`).
   - **Spatial & Connectivity (`rf`, `connectivity`):** 2D spatial receptive-field mapping (`map_rf_grid`, `fit_rf_gaussian`, `rf_overlap`) with bootstrap uncertainty and null controls, plus phase-lagged and directed coupling (`wpli`, `granger`, `spike_field_coherence`).
   - **Statistics, QC & Visualization (`statistics`, `permutation`, `artifact_detection`, `artifact_repair`, `vis`, `viz`, `visual_qc`):** Cluster-based permutation tests (`cluster_permutation_test`), FDR correction (`fdr_correct`), circular statistics, and publication-ready plotting (`plot_rf_map`, etc.).
   - **Execution Backend (`execution`, `_backend`, `_parallel`):** CPU (NumPy/SciPy) and optional GPU (JAX) dispatch with deterministic parity checks.

## 2. Declarative Operation Contracts and Refusal Semantics

Each core analysis primitive $y = f_\theta(x)$ is associated with an inspectable contract $\mathcal{C}_f = (D_f, P_f, Q_f, V_f)$:

- **$D_f$ (Input–output semantics):** Explicitly declared in `jnwb._declarations.DECLARATIONS` (`input_class`, `estimator`, `estimand`, `unit`, `base`). Crucially, `input_class` distinguishes `"spikes"` from `"lfp"` and never pools them into a generic signal class.
- **$P_f$ (Preconditions & refusal semantics):** Explicit input validation (e.g., rejecting non-finite arrays, missing sampling rates, invalid baseline windows, or mismatched coordinate grids by raising descriptive errors rather than silently substituting defaults).
- **$Q_f$ (Postconditions & invariants):** Enforced scientific invariants including log-last spectral averaging (`aggregate_to_db`), explicit null distributions and seeded `rng` for permutation/surrogate tests, common-sample model-order selection in Granger causality, and CPU/GPU numerical parity.
- **$V_f$ (Verification scope):** Automated unit, regression, and synthetic-recovery suites alongside 115 frozen-validated primitives with recorded mutant-killing tests.

## 3. Agent-Oriented Specifications

Beyond Python docstrings and API documentation (`docs/api.md`), JNWB ships **14 domain skill specifications** (`skills/<domain>/SKILL.md`), covering NWB inspection (`jnwb-nwb-data`, `jnwb-nwb-io`), spiking (`jnwb-spiking`), population analysis (`jnwb-population`), LFP/spectral (`jnwb-lfp-spectral`), laminar analysis (`jnwb-laminar`), connectivity (`jnwb-connectivity`), statistics (`jnwb-statistics`), MNE interop (`jnwb-mne`), QC (`jnwb-qc`), figures (`jnwb-figures`, `jnwb-landmark-viz`), paradigm handling (`jnwb-paradigm`), and top-level routing (`jnwb`). Every documented function signature in `skills/` is programmatically verified against `inspect.signature` in the test suite.
