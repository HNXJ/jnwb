<p align="center">
  <img src="https://raw.githubusercontent.com/HNXJ/jnwb/main/docs/assets/jnwb-logo.png" alt="jnwb" width="160">
</p>

[![PyPI](https://img.shields.io/pypi/v/jnwb?color=brightgreen)](https://pypi.org/project/jnwb/)
[![Docs](https://img.shields.io/readthedocs/jnwb)](https://jnwb.readthedocs.io/en/latest/)
[![CI/CD](https://github.com/HNXJ/jnwb/actions/workflows/workflow.yml/badge.svg?branch=main)](https://github.com/HNXJ/jnwb/actions/workflows/workflow.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](https://github.com/HNXJ/jnwb/blob/main/LICENSE)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.22949846.svg)](https://doi.org/10.5281/zenodo.22949846)

# jnwb

`jnwb` is a dataset-agnostic Python toolbox for analyzing Neurodata Without Borders (NWB 2.0+) and MNE-Python (`jnwb.mne`) electrophysiology data. Researchers call its operations directly, and AI agents compose the same core operations through [the agent entry page](https://github.com/HNXJ/jnwb/blob/main/artifacts/agents.md) and fourteen [skills](https://github.com/HNXJ/jnwb/tree/main/skills).

Requires Python **3.12 or newer**. Tested in CI on 3.12 and 3.15 on Linux. This checkout is `0.3.3`.

## Install

```bash
pip install jnwb
pip install "jnwb[torch,jax,vis,wavemap,mne]"
```

## Quickstart

```python
import jnwb

info = jnwb.inspect("session.nwb")
table = jnwb.events("session.nwb", table="trials", code_column="stimulus")
onsets = jnwb.event_onsets("session.nwb", table="trials", code_column="stimulus", codes=["grating"])
lfp, fs_hz = jnwb.acquisition_channel("session.nwb", name="lfp", channel=0)
spikes = jnwb.unit_spike_times("session.nwb", unit_index=0)
```

### Plain arrays (no NWB file required)

Every spectral, PAC, connectivity, laminar, and statistical operation also accepts plain NumPy arrays (`(n_times,)`, `(n_trials, n_times)`, or `(n_trials, n_channels, n_times)`) from EEG, iEEG, MEG, LFP, binned firing rates, or synthetic data:

```python
import numpy as np
import jnwb

# Power-matched PAC and time-reversed Granger across two experimental conditions
strat = jnwb.stratify_trials_by_power(
    cond1_trials, cond2_trials, fs=1000.0, bands_hz={"theta": (4.0, 10.0), "gamma": (45.0, 85.0)}
)
pac1 = jnwb.phase_amplitude_coupling(cond1_trials[strat["indices_a"]], fs=1000.0, phase_band_hz=(4.0, 10.0), amp_band_hz=(45.0, 85.0), surrogate_method="trial_shuffle", rng=42)
gc = jnwb.granger_time_reversed(x_trials, y_trials, order=4, signal_class="lfp", n_surrogates=200, rng=42)
```

## Links

| Resource | Link |
| --- | --- |
| Documentation | [jnwb.readthedocs.io](https://jnwb.readthedocs.io/) |
| Public API | [API](https://jnwb.readthedocs.io/en/latest/api/) |
| MNE interoperability | [MNE-Python guide](https://jnwb.readthedocs.io/en/latest/mne/) |
| Numerical changes | [Numerical changes](https://jnwb.readthedocs.io/en/latest/numerical_changes/) |
| Common mistakes | [Common mistakes](https://jnwb.readthedocs.io/en/latest/common_mistakes/) |
| Agent skills | [skills/](https://github.com/HNXJ/jnwb/tree/main/skills) and [agents](https://github.com/HNXJ/jnwb/blob/main/artifacts/agents.md) |
| Changelog | [CHANGELOG.md](https://github.com/HNXJ/jnwb/blob/main/CHANGELOG.md) |
| Contributing | [CONTRIBUTING.md](https://github.com/HNXJ/jnwb/blob/main/.github/CONTRIBUTING.md) (`dev` receives work; `main` holds releases) |
| Citation | DOI [10.5281/zenodo.22949846](https://doi.org/10.5281/zenodo.22949846) and [CITATION.cff](https://github.com/HNXJ/jnwb/blob/main/CITATION.cff) |
| License | MIT ([LICENSE](https://github.com/HNXJ/jnwb/blob/main/LICENSE)) |
