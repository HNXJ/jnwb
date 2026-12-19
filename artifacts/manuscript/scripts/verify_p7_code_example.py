#!/usr/bin/env python3
"""Execute Listing 1 of JNWB manuscript p7.0 verbatim."""
import numpy as np
from pynwb import NWBHDF5IO
import jnwb

# A. NWB-native Neuropixels access (DANDI 000253 excerpt)
with NWBHDF5IO("examples/data/dandi000253_excerpt.nwb", "r") as io:
    nwb = io.read()
    df = nwb.intervals["init_grating_presentations"].to_dataframe()
    onsets = df.loc[np.isfinite(df["orientation"]), "start_time"].to_numpy(float)
    csr = jnwb.SpikeTrainsCSR.from_nwb(nwb)
    rates = jnwb.bin_spikes(csr.unit_spikes(0), window_s=(-0.2, 0.5), bin_ms=20.0,
                            trial_starts=onsets, output="rate")

# B. Signal-agnostic plain-array workflow (LFP, iEEG, EEG, MEG, or generic arrays)
rng = np.random.default_rng(0)
c1, c2 = rng.normal(size=(20, 2000)), rng.normal(scale=1.1, size=(20, 2000))
gx, gy = np.meshgrid(np.linspace(-2, 2, 5), np.linspace(-2, 2, 5))
x, y = gx.ravel(), gy.ravel()
resp = np.exp(-0.5 * ((x - 0.5)**2 + (y + 0.5)**2)) + rng.normal(scale=0.05, size=x.size)

strat = jnwb.stratify_trials_by_power(c1, c2, fs=1000.0,
                                      bands_hz={"theta": (4, 8), "gamma": (50, 90)})
pac = jnwb.phase_amplitude_coupling(c1[strat["indices_a"]], fs=1000.0,
                                    phase_band_hz=(4, 8), amp_band_hz=(50, 90), rng=0)
rf = jnwb.map_rf_grid(resp, x, y, coord_unit="deg", signal_class="generic",
                      baseline=None, n_permutations=49, rng=0)

print(f"LISTING_1_OK rates={rates.shape} n_matched={len(strat['indices_a'])} pac_mi={pac.value:.4f} rf_r2={rf.r2:.3f}")
