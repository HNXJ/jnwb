# JNWB: Enabling Agentic Analysis of Neurodata Without Borders

**Authors:** HN (`#001`)  
**Software baseline:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`)  
**Stage:** Stage 2 Skeleton (Title, Abstract, Section Structure, Claim-to-Evidence Table)

## Abstract

Neurodata Without Borders (NWB) provides a standardized container for neurophysiological recordings, but data standardization alone does not specify valid statistical estimators, unit conventions, or safe multi-step analysis compositions. As AI agents increasingly construct and execute computational neuroscience workflows, silent semantic errors—such as pooling spikes with continuous field potentials, averaging decibel-transformed power before linear averaging, or ignoring paired exchangeability—pose growing risks to scientific reliability. Here we introduce JNWB (`0.3.0`), an open-source Python toolbox that integrates NWB-native data access, MNE-Python interoperability, and validated electrophysiological operators across neuronal, population, spectral, spatial, and laminar analyses. JNWB pairs 260 lazy-loaded public functions with 46 declarative input–output contracts, 46 typed scientific invariants, 115 mutation-verified numerical primitives, and 14 signature-checked domain skill specifications. Through four reproducible worked examples—spanning public DANDI 000253 spiking, gain-invariant spectrolaminar depth estimation (`vFLIP-GI`), spatial receptive-field mapping with MNE spectral parity, and multi-area connectivity under shared zero-lag noise—and a pre-registered three-condition agentic evaluation (`C0` standard NWB libraries, `C1` JNWB API and documentation, `C2` JNWB with domain skill specifications), we examine how structured scientific contracts affect analytical correctness, refusal fidelity, and execution cost.

## Section Outline (Canonical 7-Section Structure)

1. **Introduction** — Standardization gap beyond NWB (`teeters2015nwb`, `rubel2022nwb`), lessons from DynaSim (`sherfey2018dynasim`), MNE-Python (`gramfort2013mne`), SpikeInterface (`buccino2020spikeinterface`), Pynapple (`viejo2023pynapple`), and FieldTrip (`oostenveld2011fieldtrip`), and empirical failure modes of scientific AI agents (`tian2024scicode`, `chen2024scienceagentbench`).
2. **Toolbox architecture** — Representation-neutral electrophysiology (`NWB` + `jnwb.mne`), composable domain operators, declarative operation contracts $\mathcal{C}_f = (D_f, P_f, Q_f, V_f)$ with explicit refusal semantics, and 14 signature-checked domain skill specifications (`02_toolbox_architecture.md`).
3. **Worked examples** — Four progressive, executable workflows (`WE1`–`WE4`, `03_worked_examples.md`, `figures/we1_*.pdf`–`we4_*.pdf`) covering public DANDI 000253 spiking, laminar CSD and gain-invariant `vFLIP-GI`, spatial RF mapping with MNE parity, and multi-area wPLI/Granger causality with null controls.
4. **Scientific validation** — Synthetic ground-truth recovery, analytical oracles, gain-perturbation and SNR=0 null controls, 115 mutation-verified primitives, and explicitly preserved failure boundaries.
5. **Agentic analysis** — Pre-registered 3-condition evaluation (`C0`/`C1`/`C2`, 18 stratified tasks including neutral tasks and refusal/missing-input/null traps, `04_agentic_protocol.md`). *(Results populated in Phase 2 upon benchmark completion.)*
6. **Discussion** — Scope, complementary role alongside MNE/SpikeInterface/Pynapple, preserved negative results, and limitations.
7. **Code and data availability** — Pinned `jnwb==0.3.0` PyPI release (`9a9e2833`), public DANDI 000253 excerpt, and reproducible manuscript scripts.

## Claim-to-Evidence Table

| Claim ID | Manuscript Claim | Primary Evidence Artifact | Status |
|---|---|---|---|
| `CLM-01` | `jnwb==0.3.0` integrates 260 exports, 46 declared contracts, 46 typed invariants, 115 mutation-verified primitives, and 14 signature-checked skills | `results/inventory_030.json`, `02_toolbox_architecture.md` | Verified |
| `CLM-02` | Public DANDI 000253 trial-aligned PSTH + paired cluster permutation test executes reproducibly and reports honest null (`0` clusters, `p = 1.0`) | `results/worked_examples_summary.json` (`we1`), `figures/we1_dandi_spiking.pdf` | Verified |
| `CLM-03` | `vFLIP-GI` is exact-invariant to non-uniform channel gains (`13 -> 13`, whereas `vflip2` shifts `11 -> 13`) and rejects `1/f` null (`accepted = False`) | `results/worked_examples_summary.json` (`we2`), `figures/we2_laminar_vflip_gi.pdf` | Verified |
| `CLM-04` | Spatial RF mapping recovers planted centers (`R^2 = 0.994`), quantifies overlap (`0.959`), rejects nulls (`p = 0.807`), and matches `jnwb.mne.compute_psd` (`20.0 Hz`) | `results/worked_examples_summary.json` (`we3`), `figures/we3_rf_mne_interop.pdf` | Verified |
| `CLM-05` | Multi-area `wpli` (`mean = 0.759`) and `granger` (`X -> Y = 0.416`, `p_FDR = 0.0198` vs. `Y -> X = 0.00018`, `p_FDR = 0.1188`) isolate directed lag under shared zero-lag noise | `results/worked_examples_summary.json` (`we4`), `figures/we4_connectivity_nulls.pdf` | Verified |
| `CLM-06` | Controlled 3-condition agentic evaluation (`C0`/`C1`/`C2`) quantifies scientific correctness, refusal fidelity, and cost | `04_agentic_protocol.md`, `results/agentic_benchmark_results.json` | Pre-registered (Phase 2) |
