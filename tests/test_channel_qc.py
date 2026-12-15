"""Red-first tests for jnwb.channel_qc (Pillar A of v0.3.1 Wave 2)."""
from __future__ import annotations

import numpy as np
import pytest


def test_assess_channel_quality_detects_all_six_criteria_without_contamination() -> None:
    """assess_channel_quality flags nonfinite, flatline, clipped, bridged, line_noise, and corr/power outliers."""
    from jnwb.channel_qc import ChannelQualityReport, assess_channel_quality

    rng = np.random.default_rng(11)
    n_ch, n_t, fs = 20, 4000, 1000.0
    t = np.arange(n_t) / fs
    shared = np.sin(2.0 * np.pi * 10.0 * t) * 50.0 + np.sin(2.0 * np.pi * 22.0 * t) * 20.0
    data = shared[None, :] + rng.normal(0.0, 5.0, size=(n_ch, n_t))

    # Plant 6 distinct bad-channel modes:
    data[0, 500] = np.nan                        # nonfinite
    data[1, :] = 3.0                             # flatline
    data[2, :] = np.clip(data[2] * 5.0, -50.0, 50.0)  # clipped at rails (50 / -50)
    data[2, :200] = 50.0
    data[2, 200:400] = -50.0
    data[4, :] = data[3, :].copy() + rng.normal(0.0, 1e-4, size=n_t)  # bridged pair (3, 4)
    data[6, :] += 500.0 * np.sin(2.0 * np.pi * 60.0 * t)  # 60 Hz line noise
    data[12, :] = rng.normal(0.0, 5.0, size=n_t)          # uncorrelated noise
    data[15, :] += rng.normal(0.0, 400.0, size=n_t)       # extreme power outlier

    known_bad = np.zeros(n_ch, dtype=bool)
    known_bad[18] = True

    rep = assess_channel_quality(
        data,
        fs,
        bad_channel_mask=known_bad,
        line_freq_hz=60.0,
    )
    assert isinstance(rep, ChannelQualityReport)
    assert rep.n_channels == n_ch
    assert rep.nonfinite_mask[0]
    assert rep.flatline_mask[1]
    assert rep.clipped_mask[2]
    assert rep.bridged_mask[3] and rep.bridged_mask[4]
    assert (3, 4) in rep.bridged_pairs
    assert rep.line_noise_mask[6]
    assert rep.neighbor_corr_mask[12]
    assert rep.power_outlier_mask[15]
    assert rep.known_bad_mask[18]
    for idx in (0, 1, 2, 3, 4, 6, 12, 15, 18):
        assert rep.bad_mask[idx]
        assert not rep.usable_mask[idx]
    # Clean interior contacts must remain usable and finite in z-scores
    for idx in (8, 9, 10, 11):
        assert rep.usable_mask[idx]
        assert np.isfinite(rep.neighbor_corr_z[idx])
        assert np.isfinite(rep.power_z[idx])
    d = rep.to_dict()
    assert d["n_bad"] == int(rep.bad_mask.sum())


def test_assess_channel_quality_3d_epochs_and_downstream_csd_protection() -> None:
    """3-D epoched QC + ProbeGeometry + mask propagation prevents a fabricated CSD sink."""
    import jnwb

    rng = np.random.default_rng(22)
    n_ch, n_ep, n_t, fs = 16, 8, 1000, 1000.0
    t = np.arange(n_t) / fs
    shared = np.sin(2.0 * np.pi * 12.0 * t) * 40.0
    ep = shared[None, None, :] + rng.normal(0.0, 2.0, size=(n_ch, n_ep, n_t))
    ep[7, :, :] = rng.normal(0.0, 500.0, size=(n_ep, n_t))  # bad interior contact 7

    rep = jnwb.assess_channel_quality(ep, fs)
    assert rep.bad_mask[7]
    assert rep.usable_mask[0] and rep.usable_mask[15]

    # Downstream: mask-aware CAR and CSD on a 2-D slice protect good contacts & mask affected CSD rows
    lfp_2d = ep[:, 0, :]
    car = jnwb.common_average_reference(lfp_2d, bad_channel_mask=rep.bad_mask)
    assert np.all(np.isnan(car[7]))
    assert np.all(np.isfinite(car[rep.usable_mask]))
    assert np.max(np.abs(car[0])) < 10.0  # bad contact 7 did not inject -500/16 into contact 0

    csd = jnwb.current_source_density_1d(
        lfp_2d, pitch_um=100.0, conductivity_s_per_m=0.3, bad_channel_mask=rep.bad_mask
    )
    # Interior contact 7 enters CSD rows 5 (6-1), 6 (7-1), 7 (8-1) -> all 3 must be NaN
    assert np.all(np.isnan(csd[5:8]))
    assert np.all(np.isfinite(csd[0]))
