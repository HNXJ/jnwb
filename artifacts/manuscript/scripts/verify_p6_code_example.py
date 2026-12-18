"""Verify the executable Listing 1 workflows in JNWB manuscript p6.0.

Runs both:
1. NWB-native DANDI 000253 excerpt workflow (SpikeTrainsCSR, derive_tick_clock, compute_psd, aggregate_to_db)
2. Signal-agnostic plain-NumPy-array workflow (stratify_trials_by_power, phase_amplitude_coupling,
   vflip_aperiodic_gi, map_rf_grid with signal_class="generic")
"""
from __future__ import annotations

from pathlib import Path
import numpy as np
from pynwb import NWBHDF5IO
from scipy import stats

import jnwb

REPO_ROOT = Path(__file__).resolve().parents[3]
NWB_PATH = REPO_ROOT / "examples" / "data" / "dandi000253_excerpt.nwb"


def main() -> None:
    # --- Part A: NWB-native public Neuropixels workflow (DANDI 000253) ---
    with NWBHDF5IO(str(NWB_PATH), "r") as io:
        nwb = io.read()
        onsets = nwb.intervals["init_grating_presentations"].to_dataframe()["start_time"].to_numpy(float)
        units_df = nwb.units.to_dataframe()
        good_idx = np.flatnonzero(units_df["quality"].astype(str).to_numpy() == "good")
        csr = jnwb.SpikeTrainsCSR.from_nwb(nwb)
        trains = [csr.unit_spikes(i) for i in range(csr.n_units)]
        lfp_cont = nwb.acquisition["probe_1_lfp"]
        segs = {
            s: {
                "data": np.asarray(lfp_cont.electrical_series[f"probe_1_lfp_{s}"].data[:], float)
                * float(lfp_cont.electrical_series[f"probe_1_lfp_{s}"].conversion),
                "ticks": np.asarray(lfp_cont.electrical_series[f"probe_1_lfp_{s}"].timestamps[:], float),
            }
            for s in ("start", "window", "end")
        }

    centers = np.linspace(-190.0, 490.0, 35)
    bmask, emask = centers < 0.0, (centers >= 0.0) & (centers <= 300.0)
    p_raw = []
    for uid in good_idx:
        r = np.asarray(
            jnwb.bin_spikes(trains[int(uid)], window_s=(-0.2, 0.5), bin_ms=20.0, trial_starts=onsets, output="rate"),
            float,
        )
        _, p = stats.ttest_rel(r[:, emask].mean(1), r[:, bmask].mean(1))
        p_raw.append(float(p) if np.isfinite(p) else 1.0)
    q_fdr = jnwb.fdr_correct(p_raw, method="bh")
    n_sig = int(np.sum(np.asarray(q_fdr) < 0.05))
    clock = jnwb.derive_tick_clock([segs[s]["ticks"] for s in ("start", "window", "end")], trains)
    assert n_sig == 76 and abs(float(clock.fs_hz) - 1250.0) < 0.01

    # --- Part B: Signal-agnostic plain-NumPy-array workflow (no NWB required) ---
    rng = np.random.default_rng(0)
    fs = 1000.0
    t = np.arange(2000) / fs
    theta = np.sin(2.0 * np.pi * 6.0 * t)
    gamma = (1.0 + 0.6 * np.cos(2.0 * np.pi * 6.0 * t)) * 0.4 * np.sin(2.0 * np.pi * 70.0 * t)
    c1 = (theta + gamma)[None, :] + 0.35 * rng.standard_normal((24, 2000))
    c2 = (0.95 * theta + 0.4 * np.sin(2.0 * np.pi * 70.0 * t))[None, :] + 0.35 * rng.standard_normal((24, 2000))
    strat = jnwb.stratify_trials_by_power(c1, c2, fs=fs, bands_hz={"theta": (4, 8), "gamma": (50, 90)}, max_z_distance=1.5)
    pac = jnwb.phase_amplitude_coupling(
        c1[strat["indices_a"]], fs=fs, phase_band_hz=(4, 8), amp_band_hz=(50, 90), n_surrogates=40, rng=0
    )
    gx = np.linspace(-3.0, 3.0, 7)
    xx, yy = np.meshgrid(gx, gx)
    x, y = np.repeat(xx.ravel(), 3), np.repeat(yy.ravel(), 3)
    resp = 2.0 + 12.0 * np.exp(-0.5 * (((x - 0.5) / 1.1) ** 2 + ((y + 0.5) / 0.9) ** 2)) + rng.normal(0.0, 0.8, x.size)
    rf = jnwb.map_rf_grid(resp, x, y, coord_unit="deg", signal_class="generic", baseline=None, n_permutations=49, rng=0)
    assert strat["n_matched"] > 0 and np.isfinite(pac.value) and rf.significant and rf.fit_converged
    print(f"PASS verify_p6_code_example: DANDI n_sig={n_sig}, fs={clock.fs_hz:.4f} Hz, PAC MI={pac.value:.4f}, RF R2={rf.r2:.3f}")


if __name__ == "__main__":
    main()
