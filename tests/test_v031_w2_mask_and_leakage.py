"""Red-first tests for leakage-free repair and mask-aware referencing/CSD/laminar (Wave 2)."""
from __future__ import annotations

import numpy as np
import pytest


def test_repair_lfp_trials_prevents_cross_condition_and_cv_leakage_and_supports_mask() -> None:
    """groups= prevents condition leakage, donor_mask= prevents CV leakage, action='mask' writes NaN."""
    from jnwb.artifact_repair import repair_lfp_trials

    rng = np.random.default_rng(101)
    # 12 trials: 0..5 Condition A (~0), 6..11 Condition B (+50); artifact on trial 0 at sample 25
    seg = rng.normal(0.0, 0.2, size=(12, 8, 60))
    seg[6:, :, :] += 50.0
    seg[0, :, 25] = 500.0
    groups = np.array([0] * 6 + [1] * 6)

    rep_grouped, _, diag_g = repair_lfp_trials(seg, z_thresh=5.0, groups=groups)
    assert np.all(np.abs(rep_grouped[0, :, 25]) < 2.0)  # matches Condition A (~0), not +25/+50 leakage
    assert diag_g["action"] == "substitute"
    assert diag_g["repaired_mask"][0, 25]

    # CV donor_mask: trials 0..4 are train donors, trial 5 is held-out test
    seg_cv = rng.normal(0.0, 0.2, size=(10, 8, 60))
    seg_cv[0, :, 20] = 500.0
    seg_cv[8, :, 20] = 300.0  # held-out test trial also flagged
    donor_mask = np.array([True] * 6 + [False] * 4)

    rep_cv1, _, _ = repair_lfp_trials(seg_cv, z_thresh=5.0, donor_mask=donor_mask)
    seg_cv_perturbed = seg_cv.copy()
    seg_cv_perturbed[6:, :, 20] += 100.0  # perturb held-out trials only
    rep_cv2, _, _ = repair_lfp_trials(seg_cv_perturbed, z_thresh=5.0, donor_mask=donor_mask)
    np.testing.assert_array_equal(rep_cv1[:6], rep_cv2[:6])  # zero leakage from held-out into train
    np.testing.assert_array_equal(rep_cv1[8, :, 20], rep_cv2[8, :, 20])  # substituted from train donors only

    # Donor-mask boundary test: 10 trials, 5 donors (0..4); 1 donor flagged at sample 15 (0.2 <= 0.5),
    # while all 5 held-out trials (5..9) are perturbed at sample 15 (6/10 > 0.5 total).
    # Detection time-locked protection must use donors only, so donor trial 0 is still repaired.
    seg_bnd = rng.normal(0.0, 0.2, size=(10, 8, 40))
    seg_bnd[0, :, 15] = 500.0
    donor_half = np.array([True] * 5 + [False] * 5)
    rep_b1, _, _ = repair_lfp_trials(seg_bnd, z_thresh=5.0, donor_mask=donor_half, max_trial_fraction=0.5)
    seg_bnd_pert = seg_bnd.copy()
    seg_bnd_pert[5:, :, 15] = 400.0
    rep_b2, _, _ = repair_lfp_trials(seg_bnd_pert, z_thresh=5.0, donor_mask=donor_half, max_trial_fraction=0.5)
    np.testing.assert_array_equal(rep_b1[:5], rep_b2[:5])
    assert abs(float(np.median(rep_b2[0, :, 15]))) < 2.0

    # action='mask' writes NaN without fabricating cross-trial values
    rep_mask, frac_m, diag_m = repair_lfp_trials(seg_cv, z_thresh=5.0, action="mask")
    assert frac_m > 0.0
    assert diag_m["action"] == "mask"
    assert np.all(np.isnan(rep_mask[0, :, 20]))


def test_repair_band_artifacts_groups_donor_mask_and_mask_action() -> None:
    """repair_band_artifacts supports groups=, donor_mask=, and action='mask'."""
    from jnwb.artifact_repair import repair_band_artifacts

    rng = np.random.default_rng(102)
    freqs = np.linspace(1.0, 100.0, 100)
    power = rng.uniform(0.5, 1.5, size=(12, 4, 100, 30))
    power[6:, :, :, :] += 100.0
    power[0, :, 40:60, 10] = 500.0
    groups = np.array([0] * 6 + [1] * 6)

    rep_g, _ = repair_band_artifacts(
        power, freqs, band_ranges_hz={"gamma": (40.0, 65.0)}, z_thresh=5.0, groups=groups
    )
    assert np.all(rep_g[0, :, 40:60, 10] < 5.0)

    donor_mask = np.array([True] * 6 + [False] * 6)
    p1, _ = repair_band_artifacts(
        power[:10], freqs, band_ranges_hz={"gamma": (40.0, 65.0)}, z_thresh=5.0, donor_mask=donor_mask[:10]
    )
    power_pert = power[:10].copy()
    power_pert[6:, :, 40:60, 10] += 50.0
    p2, _ = repair_band_artifacts(
        power_pert, freqs, band_ranges_hz={"gamma": (40.0, 65.0)}, z_thresh=5.0, donor_mask=donor_mask[:10]
    )
    np.testing.assert_array_equal(p1[:6], p2[:6])

    # Donor-mask boundary test for repair_band_artifacts (5 donors, 5 held-out all perturbed at t=10)
    p_bnd = power[:10].copy()
    p_bnd[:, :, :, :] = rng.uniform(0.5, 1.5, size=(10, 4, 100, 30))
    p_bnd[0, :, 40:60, 10] = 500.0
    donor_half = np.array([True] * 5 + [False] * 5)
    pb1, _ = repair_band_artifacts(
        p_bnd, freqs, band_ranges_hz={"gamma": (40.0, 65.0)}, z_thresh=5.0,
        donor_mask=donor_half, max_trial_fraction=0.5,
    )
    p_bnd_pert = p_bnd.copy()
    p_bnd_pert[5:, :, 40:60, 10] = 500.0
    pb2, _ = repair_band_artifacts(
        p_bnd_pert, freqs, band_ranges_hz={"gamma": (40.0, 65.0)}, z_thresh=5.0,
        donor_mask=donor_half, max_trial_fraction=0.5,
    )
    np.testing.assert_array_equal(pb1[:5], pb2[:5])
    assert np.all(pb2[0, :, 40:60, 10] < 5.0)

    p_mask, _ = repair_band_artifacts(
        power[:6], freqs, band_ranges_hz={"gamma": (40.0, 65.0)}, z_thresh=5.0, action="mask"
    )
    assert np.all(np.isnan(p_mask[0, :, 40:60, 10]))

    # Non-bool donor_mask (e.g. 0/1 ints or floats) must be rejected uniformly across repair_*
    from jnwb.artifact_repair import repair_lfp_trials
    seg_small = rng.normal(0.0, 0.2, size=(6, 4, 20))
    int_mask = np.array([1, 1, 1, 1, 0, 0])
    float_mask = np.array([1.0, 1.0, 1.0, 1.0, 0.0, 0.0])
    with pytest.raises(ValueError, match="donor_mask must be 1-D bool"):
        repair_lfp_trials(seg_small, donor_mask=int_mask)
    with pytest.raises(ValueError, match="donor_mask must be 1-D bool"):
        repair_lfp_trials(seg_small, donor_mask=float_mask)
    with pytest.raises(ValueError, match="donor_mask must be 1-D bool"):
        repair_band_artifacts(
            power[:6], freqs, band_ranges_hz={"gamma": (40.0, 65.0)}, donor_mask=int_mask
        )
    with pytest.raises(ValueError, match="donor_mask must be 1-D bool"):
        repair_band_artifacts(
            power[:6], freqs, band_ranges_hz={"gamma": (40.0, 65.0)}, donor_mask=float_mask
        )


def test_mask_aware_referencing_csd_and_evoked_csd_sink() -> None:
    """CAR/CMR, bipolar, Laplacian, curvature, CSD, and evoked_csd_sink honor bad/interpolated masks."""
    import jnwb
    from jnwb.laminar_curation import evoked_csd_sink

    rng = np.random.default_rng(103)
    data = rng.normal(0.0, 1.0, size=(8, 100))
    bad = np.zeros(8, dtype=bool)
    bad[3] = True
    data[3, :] = 1e4  # extreme bad contact

    car = jnwb.common_average_reference(data, bad_channel_mask=bad)
    cmr = jnwb.common_median_reference(data, bad_channel_mask=bad)
    assert np.all(np.isnan(car[3])) and np.all(np.isnan(cmr[3]))
    assert np.max(np.abs(car[0])) < 10.0
    assert np.max(np.abs(cmr[0])) < 10.0

    # Tolerates NaN on explicitly masked bad contact, refuses NaN on good contact
    data_nan = data.copy()
    data_nan[3, :] = np.nan
    car_nan = jnwb.common_average_reference(data_nan, bad_channel_mask=bad)
    assert np.all(np.isfinite(car_nan[0]))
    with pytest.raises(ValueError):
        jnwb.common_average_reference(data_nan, bad_channel_mask=None)

    bip = jnwb.bipolar_reference(data_nan, bad_channel_mask=bad)
    assert np.all(np.isnan(bip[2])) and np.all(np.isnan(bip[3]))
    assert np.all(np.isfinite(bip[0])) and np.all(np.isfinite(bip[5]))

    lap = jnwb.laplacian_reference(data_nan, bad_channel_mask=bad)
    assert np.all(np.isnan(lap[2:5]))
    assert np.all(np.isfinite(lap[0])) and np.all(np.isfinite(lap[6]))

    curv = jnwb.voltage_curvature_1d(data_nan, pitch_um=100.0, bad_channel_mask=bad)
    assert np.all(np.isnan(curv[1:4]))
    assert np.all(np.isfinite(curv[0])) and np.all(np.isfinite(curv[5]))

    # evoked_csd_sink excludes interpolated contacts when interpolated_mask is passed
    erp = rng.normal(0.0, 1.0, size=(12, 200))
    times_ms = np.arange(200) - 50.0
    erp[5, 70:110] -= 20.0
    interp = np.zeros(12, dtype=bool)
    interp[5] = True
    res_interp = evoked_csd_sink(erp, times_ms, pitch_um=100.0, interpolated_mask=interp)
    assert res_interp["strongest_contact"] != 5

    # Unflagged single-channel outlier pulls CAR but leaves CMR unaffected
    clean_mat = rng.normal(0.0, 0.5, size=(6, 40))
    spiked_mat = clean_mat.copy()
    spiked_mat[0, :] += 1000.0
    car_spiked = jnwb.common_average_reference(spiked_mat)
    cmr_clean = jnwb.common_median_reference(clean_mat)
    cmr_spiked = jnwb.common_median_reference(spiked_mat)
    assert np.all(np.abs(car_spiked[1:] - clean_mat[1:]) > 50.0)
    assert np.max(np.abs(cmr_spiked[1:] - cmr_clean[1:])) < 1.0


def test_vflip_gi_mask_aware_and_mne_cmr() -> None:
    """vflip_gi handles dead/white-noise bad contacts via bad_channel_mask; MNE supports method='cmr'."""
    import jnwb
    from jnwb.testing import synth_vflip2_crossover

    rec = synth_vflip2_crossover(n_channels=18, z0=9, snr=5.0, rng=7)
    lfp = rec.lfp.copy()
    lfp[0, :] = 0.0  # dead edge contact (would crash gain_invariant_psd without mask)
    bad = np.zeros(18, dtype=bool)
    bad[0] = True
    res = jnwb.vflip_gi_from_lfp(lfp, rec.fs, contact_spacing_um=100.0, bad_channel_mask=bad)
    assert res.bad_channel_mask is not None and bool(res.bad_channel_mask[0])
    assert res.n_bad_channels == 1

    # Interior-gap test for vflip_gi: masking an interior contact preserves contiguous runs without bridging
    lfp_gap = rec.lfp.copy()
    lfp_gap[9, :] = 0.0
    bad_gap = np.zeros(18, dtype=bool)
    bad_gap[9] = True
    res_gap = jnwb.vflip_gi_from_lfp(lfp_gap, rec.fs, contact_spacing_um=100.0, bad_channel_mask=bad_gap)
    assert res_gap.bad_channel_mask is not None and bool(res_gap.bad_channel_mask[9])
    assert res_gap.n_bad_channels == 1
    if res_gap.proximal_channel is not None and res_gap.distal_channel is not None:
        assert not (res_gap.proximal_channel <= 9 <= res_gap.distal_channel)

    mne = pytest.importorskip("mne")
    info = mne.create_info(ch_names=[f"ch{i}" for i in range(8)], sfreq=500.0, ch_types="seeg")
    raw_arr = np.random.default_rng(8).normal(0.0, 1e-5, size=(8, 500))
    raw_arr[4:, :] = 10.0  # 4 of 8 contacts bad: ignoring bads would shift median to ~5.0
    raw = mne.io.RawArray(raw_arr, info, verbose=False)
    raw.info["bads"] = ["ch4", "ch5", "ch6", "ch7"]
    cmr_view = jnwb.mne.rereference(raw, method="cmr")
    assert np.max(np.abs(cmr_view.data[0])) < 1e-3


def test_bipolar_and_laplacian_mask_finite_bad_contact() -> None:
    """Finite bad contacts must be masked to NaN in bipolar/laplacian without affecting good neighbors."""
    import jnwb

    rng = np.random.default_rng(103)
    data = rng.normal(0.0, 1.0, size=(8, 40))
    data[3, :] = 1e4  # finite bad value, zero NaNs in input
    bad = np.array([False, False, False, True, False, False, False, False])

    bip = jnwb.bipolar_reference(data, bad_channel_mask=bad)
    assert np.all(np.isnan(bip[2])) and np.all(np.isnan(bip[3]))
    np.testing.assert_allclose(bip[0], data[1] - data[0])
    np.testing.assert_allclose(bip[1], data[2] - data[1])
    np.testing.assert_allclose(bip[4], data[5] - data[4])
    np.testing.assert_allclose(bip[5], data[6] - data[5])
    np.testing.assert_allclose(bip[6], data[7] - data[6])

    lap = jnwb.laplacian_reference(data, bad_channel_mask=bad)
    assert np.all(np.isnan(lap[2:5]))
    np.testing.assert_allclose(lap[1], data[1] - 0.5 * (data[0] + data[2]))
    np.testing.assert_allclose(lap[5], data[5] - 0.5 * (data[4] + data[6]))
    np.testing.assert_allclose(lap[6], data[6] - 0.5 * (data[5] + data[7]))


def test_repair_lfp_trials_groups_and_donor_mask_combined() -> None:
    """Combining groups= and donor_mask= enforces per-group donor-only detection and substitution."""
    from jnwb.artifact_repair import repair_lfp_trials

    rng = np.random.default_rng(104)
    seg = rng.normal(0.0, 0.2, size=(16, 6, 40))
    seg[8:, :, :] += 50.0
    seg[0, :, 15] = 500.0
    seg[8, :, 15] = 550.0
    groups = np.array([0] * 8 + [1] * 8)
    donor_mask = np.array([True] * 5 + [False] * 3 + [True] * 5 + [False] * 3)

    rep1, _, _ = repair_lfp_trials(
        seg, z_thresh=5.0, groups=groups, donor_mask=donor_mask, max_trial_fraction=0.4
    )
    seg_pert = seg.copy()
    seg_pert[5:8, :, 15] = 400.0
    seg_pert[13:16, :, 15] = 450.0
    rep2, _, _ = repair_lfp_trials(
        seg_pert, z_thresh=5.0, groups=groups, donor_mask=donor_mask, max_trial_fraction=0.4
    )
    np.testing.assert_array_equal(rep1[:5], rep2[:5])
    np.testing.assert_array_equal(rep1[8:13], rep2[8:13])
    assert abs(float(np.median(rep2[0, :, 15]))) < 2.0
    assert abs(float(np.median(rep2[8, :, 15])) - 50.0) < 2.0
