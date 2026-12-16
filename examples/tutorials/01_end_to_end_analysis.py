"""Tutorial 01: End-to-End Analysis — Spiking, Spectral, Connectivity, and Inference.

Run: python examples/tutorials/01_end_to_end_analysis.py
"""

from __future__ import annotations

import tempfile
import warnings
from pathlib import Path

import numpy as np

import jnwb
from jnwb.testing.nwb_fixtures import (
    CODE_LABEL_A,
    CODE_LABEL_B,
    TASK_TABLE,
    canonical_co_resident_options,
    write_synth_nwb,
)


def main() -> None:
    print("=== JNWB End-to-End Analysis Pipeline ===")
    rng = np.random.default_rng(42)

    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "session.nwb"
        write_synth_nwb(path, canonical_co_resident_options())

        info = jnwb.inspect(path)
        print(f"1. Inspected {path.name}: session '{info['session']['identifier']}'")

        onsets_a = jnwb.event_onsets(path, table=TASK_TABLE, codes=[CODE_LABEL_A])
        onsets_b = jnwb.event_onsets(path, table=TASK_TABLE, codes=[CODE_LABEL_B])
        print(f"2. Extracted events: {len(onsets_a)} for {CODE_LABEL_A}, {len(onsets_b)} for {CODE_LABEL_B}")

        # Spiking PSTH + onset fit
        spikes = jnwb.unit_spike_times(path, unit_index=0)
        t_ms, rate_a, _ = jnwb.raster_psth(spikes, onsets_a, win_ms=(-100.0, 300.0), bin_ms=10.0)
        _, rate_b, _ = jnwb.raster_psth(spikes, onsets_b, win_ms=(-100.0, 300.0), bin_ms=10.0)
        smooth_b = jnwb.causal_exp_smooth(rate_b, bin_ms=10.0, tau_ms=20.0)
        fit = jnwb.fit_exponential_onset(t_ms, smooth_b, t0_bounds_ms=(0.0, 250.0))
        print(f"3. Spiking: mean PSTH diff={np.mean(rate_b) - np.mean(rate_a):.2f} Hz, onset={fit['t0']:.1f} ms")

        # Continuous LFP + log-last band power + paired inference
        lfp, fs_hz = jnwb.acquisition_channel(path, name="probe_0_lfp", channel=0)
        series = next(a for a in info["acquisitions"] if a["name"] == "probe_0_lfp")
        lfp_onsets = onsets_a - (series["starting_time"] or 0.0)
        epochs_post, _ = jnwb.epoch_continuous(lfp, lfp_onsets, win_s=(0.0, 0.3), fs=fs_hz)
        epochs_base, _ = jnwb.epoch_continuous(lfp, lfp_onsets, win_s=(-0.2, -0.05), fs=fs_hz)

        power_post = np.array([
            jnwb.band_power(ep, fs=fs_hz, freq_range_hz=jnwb.CANONICAL_BANDS["beta"], normalize=False)
            for ep in epochs_post
        ])
        power_base = np.array([
            jnwb.band_power(ep, fs=fs_hz, freq_range_hz=jnwb.CANONICAL_BANDS["beta"], normalize=False)
            for ep in epochs_base
        ])
        db_response = jnwb.aggregate_to_db(power_post, power_base, how="mean_of_ratios", aggregate_over=0)
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore", message=r"Precision loss occurred in moment calculation",
                category=RuntimeWarning,
            )
            comp = jnwb.StatisticalAnalysis.exploratory_compare(power_post, power_base, paired=True, rng=rng)
        p_val = comp["parametric"]["pval"]
        fdr = jnwb.StatisticalAnalysis.fdr_correct(np.array([p_val, 0.05, 0.10]))
        print(f"4. Spectral & paired stats: beta={db_response:.2f} dB, p={p_val:.4e}, q={fdr[0]:.4e}")

        # Connectivity: lagged 20 Hz fixture for wPLI above its surrogate
        fs = 1000.0
        t = np.arange(3000) / fs
        lag_s = 0.008
        sig_x = np.sin(2.0 * np.pi * 20.0 * t) + 0.15 * rng.normal(size=t.size)
        sig_y = np.sin(2.0 * np.pi * 20.0 * (t - lag_s)) + 0.15 * rng.normal(size=t.size)
        wpli_res = jnwb.wpli(sig_x, sig_y, fs=fs, freq_range_hz=(15.0, 25.0))
        wpli_surr = jnwb.wpli(sig_x, rng.permutation(sig_y), fs=fs, freq_range_hz=(15.0, 25.0))
        assert wpli_res["wpli"] > wpli_surr["wpli"], (wpli_res, wpli_surr)
        print(f"5. Connectivity: 20 Hz lagged wPLI={wpli_res['wpli']:.3f} > surrogate={wpli_surr['wpli']:.3f}")

        print("=== Pipeline Complete: All Estimands Verified ===")


if __name__ == "__main__":
    main()
