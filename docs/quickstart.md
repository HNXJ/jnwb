# Quickstart

A tour of jnwb on NWB 2.0+ electrophysiology. Every operation takes arrays or NWB structures and assumes no particular experiment.

## NWB file workflow (start here)

For a new session, use the [Tutorials](tutorials/01_end_to_end_analysis.md) sequence:

0. [Your own NWB file](tutorials/00_your_own_file.md): discover the layout of a file you did not write.
1. [End-to-End Analysis](tutorials/01_end_to_end_analysis.md): `inspect`, `events` / `event_onsets`, `edges_near_events`, spiking PSTH, LFP spectral power, wPLI, and paired inference.
2. [Laminar Analysis](tutorials/02_laminar.md): CSD, `vflip2_from_lfp`, `zflip`, and `xflip`.
3. [MNE Interoperability](tutorials/03_mne_interop.md): `jnwb.mne.inspect`, `to_nwb`, lazy `from_nwb`, and direct wrappers.
4. [Receptive Field Mapping](tutorials/04_rf_mapping.md): `map_rf_grid`, `map_rf_spikes`, `map_rf_continuous`, `fit_rf_gaussian_2d`, and `rf_overlap`.
5. [Plain NumPy Arrays](tutorials/05_plain_arrays.md): spectral, PAC, connectivity, and stats workflows without an NWB file.
6. [Integrated QC, PAC & Connectivity](tutorials/06_integrated_qc_pac_connectivity.md): end-to-end QC, confound stratification, PAC, and connectivity.
7. [Open Data](tutorials/09_open_data.md) and [WaveMAP](tutorials/10_wavemap.md): real DANDI 000253 excerpt workflows.

Run locally: `python examples/tutorials/00_your_own_file.py` (add your own file path as an argument), then `01_end_to_end_analysis.py`, `02_laminar.py`, `03_mne_interop.py`, `04_rf_mapping.py`, `05_plain_arrays.py`, `06_integrated_qc_pac_connectivity.py`, `09_open_data.py`, and `10_wavemap.py`. `examples/` ships in neither the wheel nor the sdist, so these need a [clone](install.md#source-checkout), not `pip install jnwb`.

## Install & Import

Install jnwb as on [Installation](install.md).

```python
import jnwb
import numpy as np
```

## Which operation should I use?

| Goal | Primary entry points | Method | Output type |
|------|---------------------|------------------------|-------------|
| **Trial QC & cleaning** | `jnwb.repair_lfp_trials`, `jnwb.bad_channels_from_correlation` | artifact repair + detection | `tuple`, masks |
| **Spectral dynamics** | `jnwb.complex_tfr`, `jnwb.compute_multitaper_psd` | TFR + PSD | `ComplexTFR`, arrays |
| **Directed interaction** | `jnwb.phase_slope_index`, `jnwb.granger` | PSI, Granger | `DirectedResult` |
| **Spiking & latencies** | `jnwb.raster_psth`, `jnwb.fit_exponential_onset` | PSTH + onset fit | arrays, `dict` |
| **Hypothesis testing** | `jnwb.paired_fire_prob_test`, `jnwb.permute_labels` | paired test + permutation | `dict`, array |
| **Representational geometry** | `jnwb.jrsa` | jRSA | `JRSAResult` |
| **MNE interoperability** | `jnwb.mne.from_nwb`, `jnwb.mne.to_nwb` | NWB ↔ MNE conversion | MNE object, `MutationReport` |

---

## Executable quickstart figure (6-panel figure)

`scripts/figures/generate_figures.py --quickstart` renders the 6-panel figure below.

![jnwb Quickstart Figure](assets/jnwb_quickstart.png#only-light)
![jnwb Quickstart Figure](assets/jnwb_quickstart.dark.png#only-dark)

Each panel is one operation on synthetic data: artifact repair (`repair_lfp_trials`), band
power (`band_power`), onset fitting (`causal_exp_smooth`, `fit_exponential_onset`), permutation
(`permute_labels`), Granger (`granger`) and decoding (`nested_cv_linear_svm`). The figure is
committed output from a run of the command below; if a panel disagrees with the script's output
on your machine, the script is authoritative.

```bash
python scripts/figures/generate_figures.py --quickstart
```

---

## Step-by-step tour

The steps below are a separate walkthrough, not the panels of the 6-panel quickstart figure.

### 1. Artifact Detection & Repair

Detect and interpolate high-amplitude transients across multichannel LFP arrays, leaving unaffected channels and neighboring time windows intact:

```python
rng = np.random.default_rng(0)
n_trials, n_ch, n_t = 40, 8, 600
t = np.arange(n_t)
seg = rng.normal(0, 1, (n_trials, n_ch, n_t))
seg += 2.0 * np.sin(2 * np.pi * 10 * t / 1000.0)

# Inject synchronous transient artifact on specific trials
for trial_idx in [7, 19, 31]:
    seg[trial_idx, :, 300:330] += 40.0

repaired, frac, diag = jnwb.repair_lfp_trials(seg, times_ms=t, z_thresh=6.0)
print(f"Repaired fraction: {frac:.1%}")
```

### 2. Time-Frequency Dynamics (Complex Morlet TFR)

Extract phase and power from one trial, `repaired[0]`, using Morlet wavelets:

```python
freqs = np.linspace(6.0, 45.0, 30)
tfr = jnwb.complex_tfr(repaired[0], fs=1000.0, freqs_hz=freqs, n_cycles=5.0)

print(f"TFR shape (channels, freqs, time): {tfr.shape}")
print(f"Mean raw power: {tfr.power.mean():.4f}")
```

### 3. Directed Interaction (Phase Slope Index)

Phase slope index between two time series. `p_x_to_y` tests a lead; the surrogate p tests coupling only (`params['surrogate_scheme']` records the scheme; see [Directed Connectivity](08_directed_connectivity_and_information.md) for trial-count rules):

```python
sig_a = rng.normal(size=1000)
sig_b = np.roll(sig_a, 5) + 0.5 * rng.normal(size=1000)

psi = jnwb.phase_slope_index(sig_a, sig_b, fs=1000.0, bands_hz=(8.0, 30.0),
                             nperseg=100, n_surrogates=50, rng=0, signal_class="lfp")   # 19 segments, 3 bins in band
print(f"PSI X->Y: {psi.x_to_y:.4f}, lead p: {psi.p_x_to_y:.2g}")
print(f"coupling p: {psi.diagnostics['p_coupling_surrogate']:.4f}")
```

### 4. Spiking PSTH & Onset Dynamics

Calculate a PSTH with its standard error and fit a parametric latency model:

```python
onset_rng = np.random.default_rng(7)
event_onsets = np.arange(1.0, 41.0, 1.0)
# Plant a 10 Hz baseline plus an exponential onset at t0=50 ms (tau=35 ms, +60 Hz)
bg = onset_rng.uniform(0.0, 41.5, 415)
t_ev = np.linspace(0.05, 0.4, 3500)
lam = 60.0 * (1.0 - np.exp(-(t_ev - 0.05) / 0.035))
evoked = np.concatenate([
    o + onset_rng.choice(t_ev, size=onset_rng.poisson(lam.mean() * 0.35),
                         p=lam / lam.sum(), replace=True)
    for o in event_onsets
])
spk_times = np.sort(np.concatenate([bg, evoked]))

time_bins, rate, sem = jnwb.raster_psth(spk_times, event_onsets, win_ms=(-100.0, 400.0), bin_ms=10.0)
onset_fit = jnwb.fit_exponential_onset(time_bins, rate, t0_bounds_ms=(0.0, 250.0))
print(f"t0: {onset_fit['t0']:.2f} ms, tau: {onset_fit['tau']:.1f} ms, "
      f"R2: {onset_fit['r2']:.3f}, bound_status: {onset_fit['bound_status']}")
```

Inspect `r2` and `tau` alongside `bound_status`: `bound_status` checks only whether $t_0$ lies inside `t0_bounds_ms`. On pure noise without an evoked response, `r2` stays near 0 and `tau` typically hits a bound.

### 5. Non-Parametric Statistical Testing

Compare paired binary outcomes per trial. The p-value comes from a sign-flip shuffle of each trial's pair, and the risk-difference interval from a paired bootstrap:

```python
fires_cond_a = np.array([True, True, False, True, False, True, True, False])
fires_cond_b = np.array([False, False, False, True, False, False, False, False])

stat_res = jnwb.paired_fire_prob_test(
    fires_cond_a, fires_cond_b, n_shuffles=500, n_bootstrap=500, rng=rng
)
print(
    f"Risk difference: {stat_res['risk_difference']:.3f}, "
    f"p-value: {stat_res['p_value_fire_shuffle']:.4f}"
)
```

### 6. Joint Representational Similarity (jRSA)

Compare multi-condition activity patterns across modalities, areas, or models:

```python
# Activity tensor: (conditions, channels, time)
X = rng.normal(size=(6, 16, 50))
Y = X + 0.3 * rng.normal(size=(6, 16, 50))

jrsa_res = jnwb.jrsa(X, Y, metric="rsa", stats=True, permutations=100, null="iid", rng=0)
print(f"jRSA alignment: {jrsa_res.value:.4f}, p-value: {float(jrsa_res.p):.4f}")
```
