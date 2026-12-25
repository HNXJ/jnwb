# Architecture

jnwb is a Python toolbox for analyzing Neurodata Without Borders (NWB) datasets, built to be
called directly by researchers and composed by AI agents. This page covers the two entry paths,
the package boundary, the scientific invariants every operation keeps, and the module map.

## 1. Two entry paths

Researchers and agents reach the same operations by parallel paths, and both end in the same
verification:

```mermaid
graph LR
    NWB[NWB data] --> R[Researcher: Python calls]
    NWB --> A[AI agent: skills]
    R --> O[jnwb operations]
    A --> O
    O --> V[Verification]
```

A researcher never passes through the agent layer: the package is complete without it. A
researcher starts at the [Quickstart](quickstart.md); an agent starts at
[Analyzing with an Agent](agents.md).

## 2. Core and skills

The core is the operations, their documentation and the tests that verify them; `pip install
jnwb` installs the operations, and the documentation and tests live in the source repository.
Skills are a routing layer over the core.

```mermaid
graph LR
    D[Documentation] -->|defines inputs, units, axes, estimator, failure| O[Operation]
    C[Code] -->|implements| O
    T[Tests] -->|verify code against documentation| O
    S[Skills] -->|route a task to, compose, verify use of| O
```

Code, documentation and tests constrain each other, so none of the three changes alone. Skills
sit outside that relation and act on it. A skill names an operation and quotes its call
signature; the documentation defines it, and a test checks every quoted signature against the
code, so a skill carries no second copy of the operation's scientific interface.

## 3. Routing outcomes

Every task a skill receives ends in one of four outcomes:

```mermaid
flowchart LR
    Q[Task] --> S{Inference supported?}
    S -->|no| DC[Decline]
    S -->|yes| I{Inputs present?}
    I -->|no| RQ[Request the input]
    I -->|yes| X[Compose and execute the operations]
    X --> ID{Result identifiable?}
    ID -->|no| RF[Report the failure]
    ID -->|yes| RS[Return the verified result]
```

The skill decides how; the tested operation computes what. A failed estimate is never turned
into a plausible finite number or label, and an unsupported question is never turned into a
supported-looking answer. Declining is a correct outcome. The library's own refusals, and what
to pass instead, are listed on [Errors](errors.md).

`jnwb.preflight(question)` runs the checks before execution on a plan written as a
`jnwb.Question`, in the order drawn above, and returns a `Preflight` whose `outcome`, `reason`
and `missing` a script can score. The caller declares an unsupported inference
(`unsupported_inference`) or a non-identifiable result (`non_identifiable`); the required inputs
are `signals`, `signal_units`, `contrast` and `inference_unit`. Given an `input_path` that is an
existing file, every outcome except a decline names that file by `input_sha256` and `input_path`.

## 4. From NWB file to result

`jnwb.inspect` reports what a session holds. The loaders read the chosen series, events and
units; continuous data is cut into trials around the event onsets before an operation runs.
How jnwb reads the file itself is on [Reading NWB Data](reading_nwb.md).

```mermaid
graph LR
    F[NWB session] --> I[jnwb.inspect]
    F -->|jnwb.mne.from_nwb| M[MNE Raw / Epochs / Evoked]
    M -->|jnwb.mne.to_nwb| F
    M --> O
    I -->|reports| N[series, event and unit names]
    F --> A[jnwb.acquisition_channel]
    F --> E[jnwb.event_onsets]
    F --> U[jnwb.unit_spike_times]
    N -->|chosen by the caller| A
    N --> E
    N --> U
    A --> EP[jnwb.epoch_continuous]
    E --> EP
    E --> O[Operation]
    U --> O
    EP --> O
    O --> V[Verification]
```

## 5. What belongs in jnwb

jnwb owns generic, testable operations. Study-specific conditions, hypotheses and interpretation
stay in the project that uses jnwb. `jnwb` keeps two things apart:

1. **Generic Electrophysiology Operations (`jnwb/`)**: Signal processing, time-frequency representations, representational similarity analysis (JRSA), artifact detection/repair, spike extraction, onset latency modeling, directed connectivity, decoding, and statistical null hypothesis testing.
2. **Project-Specific Domain Extensions**: Task structures, custom condition codes, sequence slot timings, and project-specific unit classification taxonomies.

The dependency runs one way:

```mermaid
graph LR
    P[Project: conditions, hypotheses, findings] -->|imports| J[jnwb]
    J -->|imports| L[NumPy, SciPy, pandas, h5py, pynwb, hdmf, Matplotlib, scikit-learn, statsmodels, joblib]
```

Project-specific extensions and manuscript findings live in downstream project packages, which
import `jnwb`. jnwb imports nothing from them, a regression gate enforces it, and jnwb behaves
identically whether a project is installed or absent. An operation belongs in jnwb when all five
hold:

| Criterion | Holds when |
|---|---|
| Generic | independent of any single dataset's structure |
| Dataset-independent | names no study, session or condition |
| Scientifically stable | its definition does not move with a hypothesis |
| Explicitly parameterized | every scientific choice is an explicit caller input |
| Independently testable | verifiable without the study that motivated it |

A question that existing operations answer in composition gets a composition, and new code is
written only for a missing generic capability.

## 6. Scientific invariants

### Signal class independence
* **Physical Classes**: Spikes (SUA/MUA), Multi-unit activity envelopes (MUAe), Local Field Potentials (LFP), and behavioral covariates are distinct observables.
* **No Modality Pooling**: Signals of distinct modalities are never pooled; spikes and LFP are never pooled.

### Estimand disambiguation
Each estimator computes one estimand:
$$\text{Prevalence} \neq \text{Magnitude} \neq \text{Information} \neq \text{Mechanism}$$
* **Prevalence**: Fraction of responsive or selective units/channels in a population.
* **Magnitude**: Absolute or normalized effect size (e.g., $\Delta\text{Hz}$, $\Delta\text{dB}$, SNR).
* **Information**: Decodability or mutual information in state space.
* **Mechanism**: Circuit-level causal drivers.

### Causal and directional verbs
$$\text{Association} \neq \text{Directionality} \neq \text{Causality}$$
* Linear correlation and mutual information establish non-directional association.
* Granger causality, phase slope index, and transfer entropy establish statistical temporal predictability.
* Perturbational manipulations (optogenetics, pharmacology, lesions) establish physical causality. A weaker result is never described with a stronger causal verb.

A coupling estimate supports one of four claims, weakest first, and is reported in the words of
its own row:

| Claim | What it states | What jnwb estimates it with | What it does not license |
|---|---|---|---|
| Magnitude | how strongly two signals are coupled, without a sign | correlation, mutual information, `cross_area_coherence`, `wpli` | a direction: unsigned coupling does not determine which signal leads |
| Direction | which signal leads, as a lag asymmetry | `granger`, `phase_slope_index`, `transfer_entropy`, `imaginary_coherency` (sign convention in [Coherence and TFR](coherence_and_tfr.md)) | a delay in seconds, or that one site drives another |
| Delay | a time offset in seconds, and with contact spacing an apparent velocity | `zflip`, only when the phase is linear and unwrapped across the fitted band and each identifiability criterion passes; `NaN` otherwise | a conduction velocity: two sources with a fixed phase offset, a traveling wave or volume conduction give the same gradient |
| Inference | a physical cause, or an effect across a population | none for a cause, which takes a perturbation; a population effect takes its declared unit of inference and a valid null, below | a cause from any row above |

[Laminar Depth](laminar.md) states the delay criteria for `zflip`,
and [Directed Connectivity](08_directed_connectivity_and_information.md) the direction estimators.

### Mathematical and analysis-specific conventions
* `jnwb` provides generic mathematical transforms (e.g. `to_db(ratio) = 10 * log10(ratio)`, `compute_psd`, `band_power`).
* The logarithm comes last: `aggregate_to_db` owns the ratio-aggregate-log sequence and makes the caller name the estimand (`how="mean_of_ratios"` or `"ratio_of_means"`).

### Unit of inference and hierarchical structure
* Statistical tests and degrees of freedom must declare their exact inferential unit: unit, channel, trial, or session/subject.
* When trials nest within sessions or subjects, exchangeability schemes (`within_group` permutations, grouped CV) must respect that structure; hierarchical or cluster-bootstrap analyses are the project's choice when the inferential unit is above the trial.

### Valid nulls and synthetic signals
* A null finding ($p \ge \alpha$) is a valid observation; parameters, frequency bands and windows are never retrofitted to reach significance.
* Synthetic signals exist for verification, in `jnwb.testing`, and are never presented as measurements.

## 7. Module Map

Every public symbol and its signature live in [Public API](api.md).

| Module | Core Responsibility |
|--------|---------------------|
| [`paths`](api.md#module-jnwbpaths) | Data root discovery & volume remap management |
| [`nwb`](api.md) | Logical NWB namespace facade (inspection, I/O, validation, events, metadata, addressing) |
| [`signal`](api.md) | Logical signal-processing namespace facade (continuous, filtering, artifacts, referencing) |
| [`spikes`](api.md) | Logical spiking namespace facade (spike metrics, onset fitting, unit quality, WaveMAP, PhysMAP) |
| [`nwb_inspect`](api.md#module-jnwbnwb_inspect) | NWB file discovery: acquisitions, units, electrodes and interval tables |
| [`nwb_integrity`](api.md#module-jnwbnwb_integrity) | Read-only ragged-index and waveform-block checks of an NWB table and one guarded index repair |
| [`nwb_validate`](api.md#module-jnwbnwb_validate) | Layered NWB validation: read, pynwb schema (cached and installed core), integrity, NWB Inspector, DANDI |
| [`nwb_write`](api.md#module-jnwbnwb_write) | Writing, transforming, repairing and verifying one NWB file, each reporting a `MutationReport` |
| [`devour`](api.md) | Conversion of extracellular electrophysiology and iEEG arrays to NWB through `write_nwb` |
| [`jaxfne`](api.md) | Conversion of duck-typed simulation views and trials to NWB `TimeSeries` and `units` through `write_nwb` |
| [`nwb_events`](api.md#module-jnwbnwb_events) | Event codes and onsets from a named interval table |
| [`nwb_io`](api.md#module-jnwbnwb_io) | NWB reads with scoped builder repairs; a missing required field is refused unless named in `allow_missing` |
| [`continuous`](api.md#module-jnwbcontinuous) | Epoching a continuous signal around event onsets |
| [`io`](api.md#module-jnwbio) | Slices of NPZ arrays read without loading the whole archive |
| [`addressing`](api.md#module-jnwbaddressing) | Spatial channel-to-area addressing and a geometric depth class |
| [`metadata`](api.md#module-jnwbmetadata) | Unit quality classification, census, & SNR auditing |
| [`unit_quality`](api.md#module-jnwbunit_quality) | Waveform and spike-train quality measures of one sorted unit |
| [`wavemap`](api.md#module-jnwbwavemap) | WaveMAP: Louvain clustering of normalized mean waveforms on the UMAP graph (`wavemap` extra) |
| [`physmap`](api.md#module-jnwbphysmap) | PhysMAP: weighted-nearest-neighbor graph over several measures of each unit (`wavemap` extra for the graph) |
| [`filtering`](api.md#module-jnwbfiltering) | Zero-phase & causal Butterworth bandpass and notch SOS filters |
| [`ontology`](api.md#module-jnwbontology) | Structured query objects and event referencing |
| [`jrsa`](api.md#module-jnwbjrsa) | Representational Similarity Analysis (RDMs, metrics) |
| [`rsa`](api.md#module-jnwbrsa) | Representational dissimilarity matrices and their comparison |
| [`spectral`](api.md#module-jnwbspectral) | Welch and multitaper PSD, decibels, coherence, PAC, comodulograms, trial stratification, CAR/CMR referencing, CSD, and aperiodic fit |
| [`tfr`](api.md#module-jnwbtfr) | Complex Morlet time-frequency representation |
| [`laminar`](api.md#module-jnwblaminar) | Depth profiles along a probe shaft from spectra, correlation blocks and phase gradients, and layer labels from an accepted profile |
| [`laminar_curation`](api.md#module-jnwblaminar_curation) | Bad contacts, interpolation, evoked CSD sink and graded layer labels for a laminar LFP recording |
| [`tfr_accumulator`](api.md#module-jnwbtfr_accumulator) | Streaming trial-wise TFR accumulation |
| [`compression`](api.md#module-jnwbcompression) | NWB on-disk fp32 conversion (`compress_fp32` path I/O) |
| [`analyzers`](api.md#module-jnwbanalyzers) | High-level session analyzers |
| [`connectivity`](api.md#module-jnwbconnectivity) | Directed connectivity, Granger, PSI, Transfer Entropy, MI |
| [`artifact_detection`](api.md#module-jnwbartifact_detection) | Channel and trial correlation matrix artifact detection |
| [`artifact_repair`](api.md#module-jnwbartifact_repair) | Cross-channel synchrony & cross-trial median repair |
| [`channel_qc`](api.md#module-jnwbchannel_qc) | Multichannel LFP quality assessment across flatline, clipping, bridging, line noise, neighbor correlation, and band power |
| [`spiking`](api.md#module-jnwbspiking) | Spike metrics, significance testing, phase locking & PPC |
| [`rf`](api.md#module-jnwbrf) | Spatial and spatiotemporal receptive-field mapping, 2D Gaussian fitting & overlap ([Receptive Field Mapping](rf.md)) |
| [`onset_fitting`](api.md#module-jnwbonset_fitting) | Causal exponential smoothing & bounded onset latency fitting |
| [`trajectory`](api.md#module-jnwbtrajectory) | State-space neural population trajectories |
| [`statistics`](api.md#module-jnwbstatistics) | Bootstrap CIs, permutation nulls, paired fire tests, cluster tests, FDR |
| [`permutation`](api.md#module-jnwbpermutation) | Grouped (`within_group`) and global label permutation |
| [`decoding`](api.md#module-jnwbdecoding) | Nested cross-validated linear SVM population decoding |
| [`visual_qc`](api.md) | Multi-panel unit waveform and session QC figures |
| [`viz`](api.md#module-jnwbviz) | Publication vector graphics standards & multi-panel saving |
| [`vis`](api.md) | Plotly figures; needs the optional `vis` extra ([Plotly Figures](vis.md)) |
| [`mne`](api.md) | MNE-Python interoperability and direct analysis wrappers; needs the optional `mne` extra |
| [`execution`](api.md#module-jnwbexecution) | Caller-held records of what ran where, and a filesystem result cache ([Execution](execution.md)) |
