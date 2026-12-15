"""Red-first regression tests for the v0.3.1 P0 correctness campaign."""

from __future__ import annotations

import warnings

import numpy as np
import pytest

import jnwb
from jnwb.artifact_detection import (
    bad_channels_from_correlation,
    channel_correlation_matrix,
)
from jnwb.artifact_repair import (
    detect_band_outliers,
    repair_band_artifacts,
    repair_lfp_trials,
)
from jnwb.laminar._vflip import vflip
from jnwb.laminar._vflip2 import _resolve_window_rows
from jnwb.laminar._vflip_gi import VFLIP_GI_OMEGA_CUT, vflip_gi
from jnwb.laminar_curation import (
    _decimated_for_correlation,
    _robust_z_std_fallback,
    curate_and_label,
    detect_bad_channels,
)
from jnwb.spectral._reference import current_source_density_1d, voltage_curvature_1d


def test_p0_1_dead_channel_minus_inf_does_not_nan_power_z_scores() -> None:
    """Dead channel (-inf log_power) with tied/zero-MAD good channels must not turn sd to NaN."""
    vals = np.array([-np.inf, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 20.0])
    z = _robust_z_std_fallback(vals)
    assert np.isnan(z[0])
    assert np.all(np.isfinite(z[1:]))
    assert z[-1] > 3.0

    # End-to-end detect_bad_channels: dead channel 0 + 100x noisy channel 15
    rng = np.random.default_rng(0)
    data = rng.normal(0.0, 1e-4, size=(16, 4000))
    data[0] = 0.0
    data[15] *= 100.0
    det = detect_bad_channels(data, fs=500.0)
    assert det["bad_mask"][0]
    assert det["bad_mask"][15]


def test_p0_2_decimated_for_correlation_stable_at_30khz() -> None:
    """High-rate (30 kHz, q=300) decimation must stay finite without IIR Chebyshev blow-up."""
    fs = 30000.0
    t = np.arange(int(fs * 2.0)) / fs
    sig = np.vstack([np.sin(2.0 * np.pi * 10.0 * t + 0.05 * i) for i in range(4)])
    dec = _decimated_for_correlation(sig, fs=fs, correlation_fs_hz=100.0)
    assert dec.ndim == 2 and dec.shape[0] == 4
    assert np.all(np.isfinite(dec))
    assert np.max(np.abs(dec)) < 2.0
    with pytest.raises(ValueError, match="correlation_fs_hz"):
        _decimated_for_correlation(sig, fs=fs, correlation_fs_hz=0.0)


def test_p0_3_artifact_detection_list_input_and_ndim_guards() -> None:
    """bad_channels_from_correlation accepts list-of-lists; channel_correlation_matrix validates ndim."""
    corr_list = [[1.0, 0.9, 0.1], [0.9, 1.0, 0.1], [0.1, 0.1, 1.0]]
    bad, summary, z = bad_channels_from_correlation(corr_list, z_thresh=1.5)
    assert bad.shape == (3,)
    assert np.isfinite(summary).all() and np.isfinite(z).all()

    with pytest.raises(ValueError, match="2-D"):
        channel_correlation_matrix(np.ones(100))
    with pytest.raises(ValueError, match="2-D"):
        channel_correlation_matrix(np.ones((2, 4, 100)))

    # Constant channel must not emit RuntimeWarning divide-by-zero
    arr = np.random.default_rng(1).normal(size=(4, 200))
    arr[0] = 0.0
    with warnings.catch_warnings(record=True) as rec:
        warnings.simplefilter("always", RuntimeWarning)
        mat = channel_correlation_matrix(arr)
    assert np.isnan(mat[0, 1])
    assert not any("invalid value" in str(w.message) for w in rec)


def test_p0_4_repair_lfp_trials_quantized_minority_and_unflagged_donor() -> None:
    """35% zero-MAD channels must not explode z to 1e15; flagged trials must not bias donor median."""
    rng = np.random.default_rng(2)
    # (a) 35% (7 of 20) channels quantized/flat with a single 1-LSB step; rest normal noise
    seg = rng.normal(0.0, 1.0, size=(12, 20, 100))
    seg[:, :7, :] = 0.0
    seg[0, :7, 10] = 1e-6  # single 1-LSB step on minority of channels
    _, frac_q, diag = repair_lfp_trials(seg, z_thresh=6.0)
    assert diag["synchrony_z_max"] < 1e6
    assert frac_q == 0.0

    # 45% (<50%) quantized channels + 2 normal outlier channels must not push median > z_thresh
    seg45 = rng.normal(0.0, 1.0, size=(12, 20, 100))
    seg45[:, :9, :] = 0.0
    seg45[0, :9, 10] = 1e-6
    seg45[0, 9:11, 10] = 10.0
    _, frac45, _ = repair_lfp_trials(seg45, z_thresh=6.0)
    assert frac45 == 0.0
    assert any("zero MAD" in w for w in diag["warnings"])

    # All-zero-MAD trial with an isolated synchronous spike must still flag (preserve _floored_robust_z)
    seg_all_flat = np.zeros((8, 6, 80))
    seg_all_flat[0, :, 30] = 1e3
    _, frac_flat, _ = repair_lfp_trials(seg_all_flat, z_thresh=6.0)
    assert frac_flat > 0.0

    # (b) 40% (4 of 10) trials carry a +500 spike at sample 20; clean trials have ~0.0 +/- 0.1
    clean = rng.normal(0.0, 0.1, size=(10, 8, 60))
    corrupted = clean.copy()
    corrupted[:4, :, 20] = 500.0
    repaired, frac, _ = repair_lfp_trials(corrupted, z_thresh=5.0, max_trial_fraction=0.6)
    assert frac > 0.0
    # Unflagged donor median (trials 4..9) is near 0; contaminated median over all 10 would be ~0.1-0.2+
    # Use asymmetric clean spread + 40% huge artifact so all-trial median shifts noticeably:
    expected_unflagged_med = np.median(corrupted[4:, :, 20], axis=0)
    all_trial_med = np.median(corrupted[:, :, 20], axis=0)
    assert not np.allclose(expected_unflagged_med, all_trial_med, atol=1e-3)
    np.testing.assert_allclose(repaired[0, :, 20], expected_unflagged_med, atol=1e-12)


def test_p0_5_band_outliers_and_repair_guards() -> None:
    """detect_band_outliers validates z_thresh; repair_band_artifacts resists 1 bad ch & excludes flagged donor."""
    trace = np.ones((8, 40))
    for bad_z in (np.nan, -1.0, 0.0, True):
        with pytest.raises((ValueError, TypeError)):
            detect_band_outliers(trace, z_thresh=bad_z)  # type: ignore[arg-type]

    rng = np.random.default_rng(3)
    power = rng.uniform(1.0, 2.0, size=(10, 6, 4, 30))
    freqs = np.array([5.0, 6.0, 10.0, 12.0])
    # Single noisy channel 0 has huge variance across all trials/times; should not poison median across channels
    power[:, 0, :, :] = rng.uniform(1.0, 5000.0, size=(10, 4, 30))
    # Trials 0..3 have a genuine localized burst at t=15 across ALL good channels
    power[:4, 1:, :2, 15] = 200.0
    repaired, frac = repair_band_artifacts(
        power, freqs_hz=freqs, band_ranges={"Theta": (4.0, 8.0)}, z_thresh=5.0
    )
    assert frac["Theta"] > 0.0
    # Donor at t=15 must exclude trials 0..3 (flagged), using trials 4..9
    expected_med = np.median(power[4:, :, :2, 15], axis=0)
    np.testing.assert_allclose(repaired[0, :, :2, 15], expected_med, atol=1e-12)

    # max_trial_fraction protects time-locked responses (e.g. 7/10 trials)
    power_locked = rng.uniform(1.0, 2.0, size=(10, 6, 2, 20))
    power_locked[:7, :, :, 10] = 50.0
    repaired_locked, frac_locked = repair_band_artifacts(
        power_locked,
        freqs_hz=np.array([5.0, 6.0]),
        band_ranges={"Theta": (4.0, 8.0)},
        z_thresh=5.0,
        max_trial_fraction=0.5,
    )
    assert frac_locked["Theta"] == 0.0
    np.testing.assert_allclose(repaired_locked, power_locked)


def test_p0_6_voltage_curvature_and_csd_refuse_nonfinite() -> None:
    """voltage_curvature_1d and current_source_density_1d must refuse NaN/Inf."""
    arr = np.ones((8, 50))
    arr[3, 10] = np.nan
    with pytest.raises(ValueError, match="non-finite|NaN|Inf"):
        voltage_curvature_1d(arr, pitch_um=100.0)
    with pytest.raises(ValueError, match="non-finite|NaN|Inf"):
        current_source_density_1d(arr, pitch_um=100.0, conductivity_s_per_m=0.3)


def test_p0_7_curate_and_label_edge_bad_zone_and_unresolved_vflip2_skip() -> None:
    """6 consecutive bad edge contacts must be unusable; interior unresolved contacts skip vflip2."""
    rng = np.random.default_rng(4)
    fs = 500.0
    n_ch, n_ep, n_t = 24, 8, 500
    t = np.arange(n_t) / fs
    x = rng.normal(0.0, 1e-4, size=(n_ch, n_ep, n_t))
    # Shared smooth LFP on good contacts 6..23
    base = np.sin(2.0 * np.pi * 12.0 * t) * 1e-3
    for c in range(6, n_ch):
        x[c] += base[None, :] * (1.0 + 0.02 * c)
    # 6 consecutive dead/uncorrelated contacts at edge 0..5 -> bad zone!
    x[:6] = 0.0
    res = curate_and_label(x, fs=fs, pitch_um=100.0, rng=0)
    assert np.all(res.unusable_mask[:6]), f"edge bad zone escaped: {res.unusable_mask[:8]}"

    # Interior unresolved bad run (4 contacts > max_interpolate_run=2) must skip vflip2
    x2 = rng.normal(0.0, 1e-4, size=(n_ch, n_ep, n_t))
    for c in range(n_ch):
        x2[c] += base[None, :] * (1.0 + 0.02 * c)
    x2[10:14] = rng.normal(0.0, 5.0, size=(4, n_ep, n_t))
    res2 = curate_and_label(x2, fs=fs, pitch_um=100.0, max_interpolate_run=2, rng=0)
    assert np.any(res2.unusable_mask[10:14])
    assert res2.vflip2 is None
    assert res2.vflip2_skipped is not None


def test_p0_8_vflip_bad_edge_contact_not_selected_as_peak() -> None:
    """Masked bad edge contact 0 must not win peak argmax tie via edge clamping."""
    freqs = np.linspace(1.0, 150.0, 150)
    n_ch = 16
    psd = np.ones((n_ch, freqs.size))
    low = (freqs >= 8.0) & (freqs <= 30.0)
    high = (freqs >= 50.0) & (freqs <= 150.0)
    # Monotone upright motif across contacts 1..15: contact 1 has peak low power, 15 has peak high power
    for c in range(1, n_ch):
        psd[c, low] = 10.0 * (n_ch - c) / n_ch + 1.0
        psd[c, high] = 10.0 * c / n_ch + 1.0
    # Contact 0 is masked bad; legacy clamped contact 0 to copy of contact 1 and picked 0 via argmax tie
    bad = np.zeros(n_ch, dtype=bool)
    bad[0] = True
    res = vflip(psd, freqs_hz=freqs, bad_channel_mask=bad)
    assert res.low_peak_contact != 0
    assert res.high_peak_contact != 0


def test_p0_9_mne_exclude_bads_defaults_and_vflip_gi_dispatch() -> None:
    """MNE wrappers exclude info['bads'] by default and support vflip_gi."""
    mne = pytest.importorskip("mne")
    rng = np.random.default_rng(5)
    n_ch, n_t, fs = 16, 1000, 500.0
    data = rng.normal(0.0, 1e-5, size=(n_ch, n_t))
    data[5] = 1e-1  # huge bad contact 5
    info = mne.create_info(ch_names=[f"ch{i}" for i in range(n_ch)], sfreq=fs, ch_types="seeg")
    raw = mne.io.RawArray(data, info, verbose=False)
    raw.info["bads"] = ["ch5"]

    # CAR excludes bad by default -> ch0 not corrupted by -1e-1 / 16
    car_clean = jnwb.mne.rereference(raw, method="car")
    assert np.max(np.abs(car_clean.data[0])) < 1e-3
    # Explicit legacy exclude_bads=False still injects bad channel into ch0
    car_legacy = jnwb.mne.rereference(raw, method="car", exclude_bads=False)
    assert np.max(np.abs(car_legacy.data[0])) > 1e-3

    # Bipolar / Laplacian refuse interior bad gap by default when bads excluded
    with pytest.raises(ValueError, match="interior bad channels"):
        jnwb.mne.rereference(raw, method="bipolar")
    with pytest.raises(ValueError, match="interior bad channels"):
        jnwb.mne.rereference(raw, method="laplacian")

    # Trial artifact detection excludes bad channel by default
    ep_t = np.linspace(0.0, 0.4, 200)
    shared = np.sin(2.0 * np.pi * 10.0 * ep_t) * 1e-4
    ep_data = rng.normal(0.0, 1e-6, size=(10, n_ch, 200)) + shared[None, None, :]
    ep_data[0, 5, 50] = 10.0  # artifact ONLY on bad channel ch5
    ep_data[0, 6, 50] = 10.0  # artifact ONLY on bad channel ch6
    epochs = mne.EpochsArray(ep_data, info, verbose=False)
    epochs.info["bads"] = ["ch5", "ch6"]
    flags_default, _ = jnwb.mne.detect_artifacts(epochs, scope="trials", min_frac_channels=0.1)
    assert not flags_default[0]  # ch5, ch6 excluded
    flags_legacy, _ = jnwb.mne.detect_artifacts(
        epochs, scope="trials", exclude_bads=False, min_frac_channels=0.1
    )
    assert flags_legacy[0]  # legacy includes bads -> triggers consensus

    # laminar(method='vflip') forwards info['bads'] when exclude_bads=False
    res_vf = jnwb.mne.laminar(raw, method="vflip", exclude_bads=False)
    assert res_vf.n_channels == n_ch
    assert res_vf.bad_channel_mask is not None
    assert bool(res_vf.bad_channel_mask[5])
    assert res_vf.n_missing == 1

    # laminar(method='vflip_gi') works on clean raw
    raw_clean = mne.io.RawArray(rng.normal(0.0, 1e-5, size=(n_ch, n_t)), info, verbose=False)
    res_gi = jnwb.mne.laminar(raw_clean, method="vflip_gi", pitch_um=100.0)
    assert hasattr(res_gi, "omega_cut_source")


def test_p0_10_vflip_gi_oob_zeros_narrow_freqs_and_window_interop() -> None:
    """Out-of-band zeros must not silently NaN omega; narrow freqs raise; VFlipGIResult interop works."""
    from jnwb.testing import synth_vflip2_crossover

    rec = synth_vflip2_crossover(n_channels=16, z0=8, snr=4.0, rng=7)
    # Build Welch-like PSD over 0..150 Hz with zeros at 0..4 Hz
    freqs = np.arange(0.0, 151.0, 1.0)
    from scipy.signal import welch

    _, psd_raw = welch(rec.lfp, fs=rec.fs, nperseg=int(rec.fs), axis=1)
    # Match frequency axis cleanly
    f_w, psd_w = welch(rec.lfp, fs=rec.fs, nperseg=int(rec.fs), axis=1)
    sel = (f_w >= 0.0) & (f_w <= 150.0)
    f_sub = f_w[sel]
    p_sub = psd_w[:, sel].copy()
    p_pos = p_sub.copy()
    # Baseline with positive low bins
    res_pos = vflip_gi(p_pos, freqs_hz=f_sub, contact_spacing_um=100.0)
    # Now zero out DC..4 Hz (outside norm_band_hz=(5.0, 149.0))
    p_zero_oob = p_sub.copy()
    p_zero_oob[:, f_sub < 5.0] = 0.0
    res_oob = vflip_gi(p_zero_oob, freqs_hz=f_sub, contact_spacing_um=100.0)
    assert res_oob.omega is not None and np.isfinite(res_oob.omega)
    assert res_pos.accepted

    # Impossible freqs_hz raises ValueError (< 20 high-band bins)
    with pytest.raises(ValueError, match="band"):
        vflip_gi(p_sub[:, f_sub <= 55.0], freqs_hz=f_sub[f_sub <= 55.0], contact_spacing_um=100.0)

    # _resolve_window_rows accepts VFlipGIResult directly and enforces accepted guard
    if res_pos.accepted:
        r0, r1 = _resolve_window_rows(res_pos, n_rows=16)
        assert 0 <= r0 < r1 < 16
    rejected = vflip_gi(p_pos, freqs_hz=f_sub, contact_spacing_um=100.0, omega_cut=1e6)
    assert not rejected.accepted
    with pytest.raises(ValueError, match="rejected"):
        _resolve_window_rows(rejected, n_rows=16)
