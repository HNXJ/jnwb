# Objective 1 — Scientific Positioning and Literature Gap Analysis

## 1. Foundational Context

Neurodata Without Borders (NWB; Teeters et al., 2015, *Neuron*; Rübel et al., 2022, *eLife*) solved a foundational data-representation problem in systems neurophysiology: it provides a hierarchical, self-describing HDF5/Zarr schema uniting spike trains, local field potentials (LFP), behavioral time series, stimulus tables, electrode geometry, and experimental metadata within a single portable container. Data standardization, however, does not specify how recordings should be analyzed, which statistical assumptions govern an estimator, or how an analysis pipeline should be composed without semantic errors.

In computational neuroscience, mature toolboxes address complementary slices of this workflow:

- **DynaSim** (Sherfey et al., 2018, *Frontiers in Neuroinformatics*) demonstrated how a declarative, modular specification separates model structure from numerical execution and batch parameter exploration in neural simulation.
- **MNE-Python** (Gramfort et al., 2013, *Frontiers in Neuroscience*) provides a comprehensive, well-tested ecosystem for MEG/EEG and intracranial time-series, spectral, time-frequency, and cluster-permutation analysis.
- **SpikeInterface** (Buccino et al., 2020, *eLife*) unifies extracellular spike sorting, curation, and quality metrics across sorters and recording formats.
- **Pynapple** (Viejo et al., 2023, *eLife*) provides lightweight, object-oriented time-series (`Ts`, `Tsd`, `TsGroup`, `IntervalSet`) primitives and NWB loaders for behavioral and spiking neurophysiology.
- **FieldTrip** (Oostenveld et al., 2011, *Computational Intelligence and Neuroscience*) established canonical nonparametric cluster-based permutation and spectral-connectivity workflows for electrophysiological data.

Meanwhile, recent evaluations of AI agents on scientific coding and data-driven discovery — including **SciCode** (Tian et al., 2024, `arXiv:2407.13168`) and **ScienceAgentBench** (Chen et al., 2024, `arXiv:2410.05080`) — show that general-purpose language agents frequently fail on multi-step domain workflows due to silent unit mismatches, invalid statistical controls, missing boundary checks, and misapplied APIs.

## 2. Comparative Landscape

| Dimension | PyNWB / HDMF | Pynapple | MNE-Python | SpikeInterface | FieldTrip | **JNWB (0.3.0)** |
|---|---|---|---|---|---|---|
| Primary role | Schema & I/O | Time-series & tuning | MEG/EEG/iEEG analysis | Spike sorting & QC | M/EEG & LFP analysis | **Unified NWB analysis & agentic contracts** |
| Native NWB integration | Native schema | Loader (`NWBFile`) | External / converter | Extractors | External / converter | **First-class NWB addressing + `jnwb.mne` bridge** |
| Laminar CSD & spectrolaminar | — | — | Limited | Probe geometry | CSD / LFP | **CSD, vFLIP, vFLIP2, gain-invariant vFLIP-GI** |
| Spikes + LFP + RF + RSA | — | Spikes & tuning | Continuous / epochs | Spikes only | Continuous / trials | **Unified cross-modality operators (with spike/LFP separation)** |
| Explicit operation contracts | Schema types | Time-support rules | MNE Info / units | Recording/Sorting | `cfg` structs | **Typed `(D_f, P_f, Q_f, V_f)` declarations & refusal semantics** |
| Agent-oriented specs | — | — | — | — | — | **14 signature-checked domain skill specs** |

## 3. Methodological Gap (Without Overstatement)

JNWB does **not** replace SpikeInterface for spike sorting, MNE-Python for source-space MEG/EEG inverse modeling, or PyNWB for schema authoring. Its specific methodological gap is the integration of four requirements that remain fragmented across existing tools:

1. **Representation-neutral electrophysiology across NWB and MNE:** Analyzing NWB recordings and MNE `Raw`/`Epochs`/`Evoked` objects through shared numerical implementations, preserving electrode geometry, trial metadata, and unit conventions without forced intermediate file rewrites.
2. **Executable scientific safeguards:** Enforcing domain invariants at the operation boundary — e.g., prohibiting spike/LFP pooling, requiring log-last aggregation (`aggregate_to_db`), requiring explicit null models and seeded `rng` for permutation/surrogate tests, and maintaining a strict boundary between dataset-agnostic library primitives and study-specific conventions.
3. **Verifiable numerical & statistical calibration:** Pairing core estimators with analytical oracles, synthetic ground-truth recovery, negative/null controls, and mutation-tested primitives (`115` frozen-validated functions in `0.3.0`).
4. **Agent-ready discoverability:** Exposing 260 public exports alongside 14 signature-verified domain skill specifications so both human researchers and AI agents can discover valid compositions, detect missing inputs, and refuse unsupported inferences.

## 4. Open Empirical Question for Objective 4

Whether unifying these primitives and adding agent-oriented operation specifications measurably improves scientific correctness, statistical validity, reproducibility, and execution efficiency for AI agents — relative to agents using established NWB/SciPy/MNE libraries directly — is treated as an **empirical hypothesis** to be tested in Objective 4 (`C0` vs. `C1` vs. `C2`), not assumed a priori.
