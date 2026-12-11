"""Tutorial 04: Spatial and Spatiotemporal Receptive Field Mapping.

Every signal and NWB table here is synthetic, generated below.

Run: python examples/tutorials/04_rf_mapping.py
"""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pynwb

import jnwb


def main() -> None:
    rng = np.random.default_rng(7)
    gx = np.linspace(-4.0, 4.0, 9)
    gy = np.linspace(-4.0, 4.0, 9)
    xx, yy = np.meshgrid(gx, gy)
    x = np.repeat(xx.ravel(), 4)
    y = np.repeat(yy.ravel(), 4)
    onsets = np.arange(x.size, dtype=float) * 0.5 + 1.0

    # 1. Build a synthetic NWBFile with stimulus coordinates in nwb.trials
    nwb = pynwb.NWBFile(
        session_description="Synthetic RF mapping tutorial",
        identifier="tutorial-rf-04",
        session_start_time=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    nwb.add_trial_column(name="stim_x", description="horizontal coordinate (deg)")
    nwb.add_trial_column(name="stim_y", description="vertical coordinate (deg)")
    for i, t0 in enumerate(onsets):
        nwb.add_trial(
            start_time=float(t0),
            stop_time=float(t0 + 0.2),
            stim_x=float(x[i]),
            stim_y=float(y[i]),
        )

    rate = 5.0 + 35.0 * np.exp(-0.5 * (((x - 1.0) / 1.4) ** 2 + ((y + 0.8) / 0.9) ** 2))
    spikes = [
        rng.uniform(t0, t0 + 0.2, size=rng.poisson(rate[i] * 0.2))
        for i, t0 in enumerate(onsets)
    ]
    nwb.add_unit(id=1, spike_times=np.sort(np.concatenate(spikes)))

    # 2. Extract trial coordinates via pynwb and spike trains via SpikeTrainsCSR
    trials_df = nwb.trials.to_dataframe()
    csr = jnwb.SpikeTrainsCSR.from_nwb(nwb)
    res_list = jnwb.map_rf_spikes(
        csr,
        trials_df["start_time"].to_numpy(),
        trials_df["stim_x"].to_numpy(),
        trials_df["stim_y"].to_numpy(),
        response_window_s=(0.0, 0.2),
        baseline_window_s=(-0.15, 0.0),
        coord_unit="deg",
        n_permutations=99,
        rng=7,
    )
    rf = res_list[0]
    assert rf.significant and rf.fit_converged
    print(
        f"Spikes RF: unit={rf.unit_id}, center=({rf.center[0]:.2f}±{rf.center_se[0]:.2f}, "
        f"{rf.center[1]:.2f}±{rf.center_se[1]:.2f}) deg, R2={rf.r2:.3f}, p={rf.p_value:.4f}"
    )

    # 3. Analytical overlap against a probe stimulus coordinate
    ov = jnwb.rf_overlap(rf, (1.5, -0.5), metric="mahalanobis", n_sigma=2.0)
    print(f"Stimulus overlap: mahal={ov['mahalanobis_distance']:.2f}, within_2sigma={ov['within_n_sigma']}")


if __name__ == "__main__":
    main()
