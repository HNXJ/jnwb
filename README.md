<p align="center">
  <img src="https://raw.githubusercontent.com/HNXJ/jnwb/main/docs/assets/jnwb-logo.png" alt="jnwb" width="160">
</p>

[![PyPI](https://img.shields.io/pypi/v/jnwb?color=brightgreen)](https://pypi.org/project/jnwb/)
[![Docs](https://img.shields.io/readthedocs/jnwb)](https://jnwb.readthedocs.io/)
[![CI/CD](https://github.com/HNXJ/jnwb/actions/workflows/workflow.yml/badge.svg?branch=main)](https://github.com/HNXJ/jnwb/actions/workflows/workflow.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](https://github.com/HNXJ/jnwb/blob/main/LICENSE)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.22949846.svg)](https://doi.org/10.5281/zenodo.22949846)

# jnwb

`jnwb` is a dataset-agnostic Python toolbox for Neurodata Without Borders (NWB 2.0+) and MNE-Python (`jnwb.mne`) electrophysiology data. Scientific choices (units, signal class, aggregation order, RNG) are explicit arguments, and detectably invalid inputs are refused rather than silently coerced. Researchers call operations directly; AI agents compose them through [the agent entry page](https://github.com/HNXJ/jnwb/blob/main/artifacts/agents.md) and fourteen [skills](https://github.com/HNXJ/jnwb/tree/main/skills). Spike sorting belongs in SpikeInterface; source modeling belongs in MNE-Python.

Requires Python **3.12 or newer**. Tested in CI on 3.12 and 3.15 on Linux. This checkout is `0.3.6`.

## Install

```bash
pip install jnwb
pip install "jnwb[torch,jax,vis,wavemap,mne]"
```

## Quickstart

### NWB file

```python
import jnwb

info = jnwb.inspect("session.nwb")
table = jnwb.events("session.nwb", table="trials", code_column="stimulus")
onsets = jnwb.event_onsets("session.nwb", table="trials", code_column="stimulus", codes=["grating"])
lfp, fs_hz = jnwb.acquisition_channel("session.nwb", name="lfp", channel=0)
spikes = jnwb.unit_spike_times("session.nwb", unit_index=0)
```

### Plain arrays (no NWB required)

Spectral, PAC, connectivity, and statistical calls accept plain `(n_trials, n_times)` or 1-D NumPy arrays (EEG, iEEG, MEG, LFP, binned rates, or synthetic):

```python
import jnwb, numpy as np

t = np.arange(1000) / 1000.0
sig = np.sin(2 * np.pi * 20.0 * t) + 0.5 * np.random.default_rng(0).normal(size=t.size)
beta = jnwb.band_power(sig, fs=1000.0, freq_range_hz=(14.0, 30.0), normalize=False)
try:
    jnwb.band_power(sig, fs=-1000.0, freq_range_hz=(14.0, 30.0))  # invalid fs refused
except ValueError as err:
    print(f"beta={beta:.4f}; refused: {err}")
```

## Links

| Resource | Link |
| --- | --- |
| Docs & API | [jnwb.readthedocs.io](https://jnwb.readthedocs.io/) · [API](https://jnwb.readthedocs.io/en/latest/api/) · [MNE guide](https://jnwb.readthedocs.io/en/latest/mne/) |
| Contracts & safety | [Numerical changes](https://jnwb.readthedocs.io/en/latest/numerical_changes/) · [Common mistakes](https://jnwb.readthedocs.io/en/latest/common_mistakes/) · [Errors](https://jnwb.readthedocs.io/en/latest/errors/) |
| Agent skills | [skills/](https://github.com/HNXJ/jnwb/tree/main/skills) · [agents](https://github.com/HNXJ/jnwb/blob/main/artifacts/agents.md) |
| Project | [CHANGELOG.md](https://github.com/HNXJ/jnwb/blob/main/CHANGELOG.md) · [CONTRIBUTING.md](https://github.com/HNXJ/jnwb/blob/main/.github/CONTRIBUTING.md) (`dev` work; `main` releases) · [CITATION.cff](https://github.com/HNXJ/jnwb/blob/main/CITATION.cff) |

## How to Cite

```bibtex
@software{nejat2026jnwb,
  author  = {Nejat, Hamed},
  title   = {JNWB: A Python Toolbox for Reproducible and Agent-Assisted Electrophysiological Analysis},
  year    = {2026},
  doi     = {10.5281/zenodo.22949846},
  url     = {https://github.com/HNXJ/jnwb},
  license = {MIT}
}
```
