# JNWB: Enabling Agentic Analysis of Neurodata Without Borders

**Authors:** HN (`#001`)  
**Software baseline:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`)

## Abstract

Neurodata Without Borders (NWB) provides a standardized container for neurophysiological recordings, yet data standardization alone does not specify valid statistical estimators, unit conventions, or safe multi-step analysis compositions. As AI agents increasingly construct and execute computational neuroscience workflows, silent semantic errors—such as pooling spikes with continuous field potentials, averaging decibel-transformed power before linear averaging, or ignoring paired exchangeability—pose growing risks to scientific reliability. Here we present JNWB (`0.3.0`), an open-source Python toolbox that integrates NWB-native data access, MNE-Python interoperability, and validated electrophysiological operators across neuronal, population, spectral, spatial, and laminar analyses. JNWB pairs 260 lazy-loaded public functions with 46 declarative input–output contracts, 46 typed scientific invariants, 115 mutation-verified numerical primitives, and 14 signature-checked domain skill specifications. Across four reproducible worked examples—public DANDI 000253 spiking, gain-invariant spectrolaminar depth estimation (`vFLIP-GI`), spatial receptive-field mapping with MNE spectral parity, and multi-area connectivity under shared zero-lag noise—JNWB recovers planted biophysical structure while rejecting null controls. In a pre-registered, three-condition agentic evaluation (`162` trials across `18` electrophysiology tasks using `claude-sonnet-5-5`), overall accuracy differences between standard NWB/SciPy/MNE libraries (`C0`: `0.880`), JNWB API and documentation (`C1`: `0.954`), and JNWB with domain skill specifications (`C2`: `0.972`) were not statistically significant (`p_holm = 1.0` due to ceiling or tied performance on 15/18 tasks), while `C1` and `C2` eliminated all composite and null-control failures (`1.000` vs. `0.800`/`0.833`) and `C2` achieved `100%` artifact completion at `40.4%` lower cost than `C1` (`$0.067` vs. `$0.112`/trial, `p_holm = 0.0003`).

## 1. Introduction

Standardized neurophysiology formats such as Neurodata Without Borders (NWB) (`teeters2015nwb`, `rubel2022nwb`) unite spike trains, local field potentials (LFP), stimulus tables, and electrode geometry in portable HDF5/Zarr containers. However, format standardization does not enforce analytical validity. Complementary toolboxes—including DynaSim (`sherfey2018dynasim`) for neural modeling, MNE-Python (`gramfort2013mne`) for MEG/EEG/iEEG, SpikeInterface (`buccino2020spikeinterface`) for spike sorting, Pynapple (`viejo2023pynapple`) for time-series manipulation, and FieldTrip (`oostenveld2011fieldtrip`) for nonparametric testing—each cover distinct workflow stages. Recent evaluations of AI agents on scientific coding (`tian2024scicode`, `chen2024scienceagentbench`) show that autonomous agents frequently introduce silent unit, aggregation, or statistical-control errors when composing multi-step domain pipelines. JNWB (`0.3.0`) addresses this gap through three contributions: (1) a representation-neutral, contract-governed electrophysiology toolbox; (2) reproducible worked examples with explicit positive and null controls; and (3) an empirical three-condition evaluation of agentic NWB analysis.

## 2. Toolbox architecture

JNWB (`0.3.0`) comprises `117` Python modules across `42` submodules and `260` lazy-loaded public exports, backed by `115` mutation-verified primitives, `46` declarative operation contracts, `46` typed scientific invariants, and `14` signature-checked domain skill specifications. NWB and MNE (`Raw`/`Epochs`/`Evoked`) are treated as data representations, while numerical estimators operate on shared array implementations. Each core operation $y = f_\theta(x)$ carries an inspectable contract $\mathcal{C}_f = (D_f, P_f, Q_f, V_f)$ specifying input–output semantics (`spikes` vs. `lfp` separation), preconditions and refusal behavior, postconditions (log-last dB aggregation via `aggregate_to_db`, seeded explicit nulls, common-sample Granger order selection), and verification scope.

## 3. Worked examples

Four executable workflows (`WE1`–`WE4`, Figures 1–4) demonstrate progressive NWB analysis on public DANDI 000253 data (`297` units, `125` grating trials) and seeded synthetic recordings:
- **WE1 (Public NWB spiking):** Unit 3 (`9,038` spikes in window) yields baseline `71.52 Hz`, evoked peak `78.80 Hz`, and `0` supra-threshold clusters (`p = 1.0`) under paired cluster permutation—an honest null result.
- **WE2 (Laminar CSD & `vFLIP-GI`):** Recovers planted sink at channel `12` (`75.0 ms` onset). Under non-uniform channel gain perturbation, `vFLIP2` shifts crossover (`11 -> 13`), whereas `vFLIP-GI` is exact-invariant (`13 -> 13`) and rejects a pure `1/f` null (`accepted = False`).
- **WE3 (Spatial RF & MNE interop):** Recovers Unit 1 center `(1.56, -1.02)` deg (`R^2 = 0.994`, `p = 0.0033`), Unit 2 center `(2.15, -0.49)` deg (`Bhattacharyya overlap = 0.959`), rejects a null map (`p = 0.807`), and matches `jnwb.mne.compute_psd` (`20.0 Hz` peak).
- **WE4 (Multi-area connectivity):** Under zero-lag shared noise, `wpli` recovers `mean = 0.759` (peak `0.939` at `29.30 Hz`), while `granger` isolates `X -> Y = 0.416 nats` (`p_FDR = 0.0198`) vs. `Y -> X = 0.00018 nats` (`p_FDR = 0.1188`).

## 4. Scientific validation

Every core estimator is paired with analytical oracles, synthetic ground-truth recovery, null controls, and `115` mutation-verified primitives, while preserving documented failure boundaries (including `vFLIP2` gain sensitivity and CSD onset/edge caveats).

## 5. Agentic analysis

Using the pre-registered protocol (`18` stratified tasks × `3` arms × `3` reps = `162` trials on `claude-sonnet-5-5`, `0` isolation violations, `$11.50` total spend; Figure 5), overall task-clustered accuracy was `0.880` (`C0`), `0.954` (`C1`), and `0.972` (`C2`). Primary paired sign-flip permutation contrasts (`10,000` flips, Holm–Bonferroni) were not statistically significant (`C2 - C0 = +0.093`, `95% CI [0.000, +0.222]`, `p_holm = 1.0`). By stratum, `C1` and `C2` achieved `1.000` on both `B_composite` and `C_refusal_null` (vs. `0.800` and `0.833` for `C0`), and `D_neutral` reached `1.000` across all arms. Post-hoc audit of all `15` non-`1.0` trials showed `9` stemmed from an undefined (`NaN`) onset in the `T04` oracle (all arms recovered `sink_channel = 12`), `3` from `C0` ad-hoc cluster thresholding on `T09`, and `3` from working-directory write errors (`C0` ×2, `C1` ×1; `C2` `100%` completion). `C2` reduced per-trial cost by `40.4%` relative to `C1` (`$0.067` vs. `$0.112`, `p_holm = 0.0003`), though both remained above `C0` (`$0.034`, `p_holm = 0.0003`).

## 6. Discussion

JNWB complements MNE-Python, SpikeInterface, and Pynapple by unifying NWB/MNE analysis with executable scientific contracts. The benchmark distinguishes scientific correctness, execution reliability, estimator consistency, and API-discovery cost: frontier models achieve high baseline accuracy on self-contained tasks, yet domain skill specifications eliminate execution failures and substantially reduce documentation-search overhead ($-40.4\%$ per-trial cost).

## 7. Code and data availability

All analyses are pinned to `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`), with public DANDI 000253 data and reproducible scripts in the repository.
