---
name: jnwb
description: Top-level router and scientific safeguard kernel for jnwb NWB electrophysiology analysis.
---

# jnwb — Router and Scientific Safeguards

## 1. Trigger
Electrophysiology analysis in general: NWB processing, spike dynamics, time-frequency analysis, laminar depth, statistics, decoding, artifact rejection, directed connectivity and figures.

## 2. Routing

| Task | Skill |
|---|---|
| NWB inspection, event onsets, paths, metadata, electrode addressing, census, MCP (`jnwb.nwb`) | `jnwb-nwb-data` |
| NWB writing, conversion (`jnwb.devour`, `jnwb.jaxfne`), transform, repair, integrity, validation, compression | `jnwb-nwb-io` |
| Experiment structure, interval tables, events, epochs, cycles, condition metadata | `jnwb-paradigm` |
| Spike trains, binning, raster/PSTH, onset latency, response tests, RF mapping, locking, smoothing (`jnwb.spikes`, `jnwb.rf`) | `jnwb-spiking` |
| Filtering, CAR/CMR referencing, band power, Morlet TFR, accumulation, coherence, phase-amplitude coupling (PAC), comodulograms, power/covariate trial stratification (`stratify_trials_by_power`, `match_trials_by_covariates`), artifact detection/repair on signal-agnostic continuous series (EEG, MEG, LFP, binned firing rates, or synthetic series; `jnwb.signal`) | `jnwb-lfp-spectral` |
| Laminar depth: vFLIP, vFLIP2, vFLIP-GI, vFLIP-Aperiodic-GI, xFLIP, zFLIP, CSD, layer labels, curation, probe geometry | `jnwb-laminar` (and `jnwb-nwb-data` for electrodes) |
| Bootstrap, permutations, FDR, RNG, covariate trial matching (`match_trials_by_covariates`) | `jnwb-statistics` |
| Linear SVM decoding, trajectories, jRSA, population geometry | `jnwb-population` |
| Directed coupling (Granger, PSI, transfer entropy) | `jnwb-connectivity` |
| Matplotlib figures, equal-trial rasters, vector export | `jnwb-figures` |
| Quality control: channel QC (`assess_channel_quality`), unit metrics/classes, WaveMAP, PhysMAP, table audits, visual QC, result records | `jnwb-qc` |
| Plotly multi-panel figures, SVG/PNG/HTML export, sidecar (`vis` extra) | `jnwb-landmark-viz` |
| MNE-Python inspection, bidirectional NWB conversion, direct analysis (`mne` extra) | `jnwb-mne` |

Multi-skill tasks use the matching row below in run order:

| Multi-skill task | Skills, in order |
|---|---|
| Plotting supplied arrays | `jnwb-figures`, `jnwb-qc` |
| Band comparison between conditions | `jnwb-nwb-data`, `jnwb-paradigm`, `jnwb-lfp-spectral`, `jnwb-statistics`, `jnwb-figures`, `jnwb-qc` |
| PAC or directed connectivity between conditions (arrays or NWB) | `jnwb-lfp-spectral`, `jnwb-connectivity`, `jnwb-statistics`, `jnwb-qc` |

Before routing, check the plan:

- `jnwb.preflight(question, input_path=None)`: Plan check taking a `jnwb.Question` and returning a `jnwb.Preflight`; outcome is `"decline"` on `unsupported_inference`, `"request"` on empty `signals`/`signal_units`/`contrast`/`inference_unit`, `"failure"` on `non_identifiable`, else `"supported"`. `input_path` must be an existing file. Data selection uses `jnwb.Query`; post-run claims bind to `jnwb.Interpretation`.
- Rapid 7-stage end-to-end blueprint (preflight → ingest → QC/masking → synthetic control → confound stratification → stats/FDR → figures/`ExecutionRecord`): [`references/pipeline_blueprint.md`](references/pipeline_blueprint.md).
- Remote skills pointer matching this package version: `jnwb.SKILLS_URL`.

## 3. Execution
Device routing (`cuda`, `metal`, CPU fallbacks, `granger` `ridge > 0` CPU fallback) and `n_jobs` rules live in [`references/execution_and_devices.md`](references/execution_and_devices.md). Execution provenance (`ExecutionRecord`) and caching (`cache_*`) live in `jnwb-qc`.

## 4. Invariants & Safeguards
1. **Signal classes**: spikes (SUA/MUA) and LFP are distinct observables; never pool across them.
2. **Association $\ne$ directionality $\ne$ causality**: Granger/PSI measure temporal-lag asymmetry, not anatomical or physical causality.
3. **Logarithm last**: average raw power across trials, divide by baseline, then apply $10\log_{10}$ once.
4. **Boundaries and leakage**: mask edges with `coi_mask`; use `causal_exp_smooth` to prevent future leakage; isolate repair donors with `groups=` and `donor_mask=` (prefer `action="mask"`); propagate `bad_channel_mask` and `interpolated_mask` downstream.
5. **RNG**: pass an explicit `numpy.random.Generator`; never call `np.random.seed()`.
6. **Dataset-agnostic**: experiment codes and layouts stay in user scripts, never in `jnwb`.
7. **Coupling vs direction vs delay**: defined in [`skills/jnwb-connectivity/SKILL.md`](../jnwb-connectivity/SKILL.md) §3.
8. **No volume-conduction immunity**: `wpli` and `imaginary_coherency` reduce zero-phase-lag sensitivity only.

## 5. Minimal Workflow
```python
# Input: deterministic array.
import jnwb
import numpy as np

fs = 1000.0
t_s = np.arange(500) / fs
data = np.sin(2 * np.pi * 10.0 * t_s)  # a 10 Hz sine, 0.5 s at 1 kHz
freqs = np.array([10.0, 20.0, 40.0])
tfr = jnwb.complex_tfr(data, fs=fs, freqs_hz=freqs)
```

## 6. Verification
`jnwb.__all__` is the public surface; save this as `check_all.py` and run `python check_all.py` rather than quoting counts.

```python
# Input: deterministic array.
from importlib.util import find_spec
import jnwb

optional = {name for name, pkg in (("vis", "plotly"), ("mne", "mne")) if not find_spec(pkg)}
missing = [n for n in jnwb.__all__ if n not in optional and not hasattr(jnwb, n)]
assert not missing, missing
```

## 7. Documentation
- [`docs/api.md`](../../docs/api.md): every public symbol.
- [`docs/recipes.md`](../../docs/recipes.md): runnable calls on plain arrays (no NWB file required).
- [`docs/agents.md`](../../docs/agents.md#starting-from-your-own-arrays-no-nwb-file): starting from your own arrays without an NWB file.
- [`docs/common_mistakes.md`](../../docs/common_mistakes.md): the failure modes jnwb guards against.
- [`docs/errors.md`](../../docs/errors.md): every refusal and what to pass instead.
- [`docs/tutorials/00_your_own_file.md`](../../docs/tutorials/00_your_own_file.md): discovering a file's layout instead of assuming one.
