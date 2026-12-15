"""Red-first tests for JNWB v0.3.1 Wave 5: artifact removal, MNE continuous QC, and vFLIP-GI diagnostics."""
from __future__ import annotations

import numpy as np
import pytest

import jnwb


# ---------------------------------------------------------------------------
# 1. notch_harmonics
# ---------------------------------------------------------------------------

def test_notch_harmonics_attenuates_harmonics_preserves_signal_and_masks_bad() -> None:
    fs = 1000.0
    t = np.arange(0.0, 2.0, 1.0 / fs)
    sig_25 = 1.5 * np.sin(2.0 * np.pi * 25.0 * t)
    line = (
        1.0 * np.sin(2.0 * np.pi * 60.0 * t)
        + 0.8 * np.sin(2.0 * np.pi * 120.0 * t)
        + 0.6 * np.sin(2.0 * np.pi * 180.0 * t)
    )
    x = np.vstack([sig_25 + line, np.full_like(t, np.nan), 0.7 * sig_25 + line])
    bad_mask = np.array([False, True, False], dtype=bool)

    out = jnwb.notch_harmonics(
        x, fs, line_freq_hz=60.0, n_harmonics=3, q=30.0, bad_channel_mask=bad_mask
    )
    assert out.shape == x.shape
    assert np.all(np.isnan(out[1]))
    assert np.all(np.isfinite(out[0])) and np.all(np.isfinite(out[2]))

    freqs = np.fft.rfftfreq(t.size, d=1.0 / fs)
    psd_in = np.abs(np.fft.rfft(x[0])) ** 2
    psd_out = np.abs(np.fft.rfft(out[0])) ** 2
    for f0 in (60.0, 120.0, 180.0):
        idx = int(np.argmin(np.abs(freqs - f0)))
        assert psd_out[idx] < 0.01 * psd_in[idx]
    idx_25 = int(np.argmin(np.abs(freqs - 25.0)))
    assert np.isclose(psd_out[idx_25], psd_in[idx_25], rtol=0.1)


def test_notch_harmonics_validation() -> None:
    x = np.zeros((2, 1000))
    with pytest.raises(ValueError, match="Nyquist"):
        jnwb.notch_harmonics(x, 400.0, line_freq_hz=60.0, n_harmonics=4)  # 240 >= 200
    with pytest.raises(ValueError):
        jnwb.notch_harmonics(x, 1000.0, line_freq_hz=60.0, n_harmonics=0)
    with pytest.raises(ValueError):
        jnwb.notch_harmonics(x, -1000.0, line_freq_hz=60.0)
    bad_mask = np.array([False, True], dtype=bool)
    with pytest.raises(ValueError, match="axis"):
        jnwb.notch_harmonics(x, 1000.0, axis=2, bad_channel_mask=bad_mask)
    with pytest.raises(ValueError, match="axis"):
        jnwb.notch_harmonics(x, 1000.0, axis=1.0, bad_channel_mask=bad_mask)


# ---------------------------------------------------------------------------
# 2. detect_continuous_artifacts
# ---------------------------------------------------------------------------

def test_detect_continuous_artifacts_detects_burst_and_ignores_single_bad_channel() -> None:
    rng = np.random.default_rng(101)
    fs = 1000.0
    n_ch, n_t = 8, 4000
    data = rng.normal(0.0, 1.0, size=(n_ch, n_t))
    # Plant cross-channel transient burst at samples 1500..1530
    data[:, 1500:1530] += 30.0
    # Plant single-channel extreme spike at sample 2800 (should NOT trigger cross-channel median)
    data[0, 2800] += 500.0

    res = jnwb.detect_continuous_artifacts(data, fs, z_thresh=6.0, pad_ms=10.0, merge_gap_ms=20.0)
    assert set(res) >= {
        "sample_mask",
        "intervals",
        "intervals_s",
        "score",
        "n_bad_channels",
        "z_thresh",
        "fs",
        "flagged_fraction",
    }
    assert res["sample_mask"].shape == (n_t,)
    assert res["sample_mask"].dtype == bool
    assert np.all(res["sample_mask"][1500:1530])
    assert not res["sample_mask"][2800]
    assert len(res["intervals"]) == 1
    assert len(res["intervals_s"]) == 1
    assert res["n_bad_channels"] == 0

    # Bad channel containing NaN excluded cleanly via bad_channel_mask
    data_nan = data.copy()
    data_nan[1, :] = np.nan
    bad_mask = np.zeros(n_ch, dtype=bool)
    bad_mask[1] = True
    res_masked = jnwb.detect_continuous_artifacts(data_nan, fs, bad_channel_mask=bad_mask)
    assert res_masked["n_bad_channels"] == 1
    assert np.all(res_masked["sample_mask"][1500:1530])


def test_detect_continuous_artifacts_derivative_and_errors() -> None:
    rng = np.random.default_rng(102)
    fs = 1000.0
    data = rng.normal(0.0, 0.5, size=(6, 2000))
    # Step jump across channels at sample 1000
    data[:, 1000:] += 8.0
    res = jnwb.detect_continuous_artifacts(data, fs, use_derivative=True, z_thresh=6.0)
    assert res["sample_mask"][999] or res["sample_mask"][1000]

    bad = data.copy()
    bad[0, 10] = np.nan
    with pytest.raises(ValueError):
        jnwb.detect_continuous_artifacts(bad, fs)


# ---------------------------------------------------------------------------
# 3. bad_trials_single_channel (mode="amplitude_rms", demean=True)
# ---------------------------------------------------------------------------

def test_bad_trials_single_channel_modes_and_demean() -> None:
    rng = np.random.default_rng(202)
    fs = 500.0
    t = np.arange(0, 1.0, 1.0 / fs)
    n_trials = 30
    phases = rng.uniform(0.0, 2.0 * np.pi, size=n_trials)
    # Random-phase 10 Hz oscillations (spontaneous/induced) + planted outlier trial 5
    trials = np.sin(2.0 * np.pi * 10.0 * t[None, :] + phases[:, None]) + rng.normal(0.0, 0.1, size=(n_trials, t.size))
    trials[5, 100:120] += 25.0

    # Default path unchanged
    flag_def, cz_def, az_def = jnwb.bad_trials_single_channel(trials)
    assert flag_def[5]

    # Phase-invariant amplitude_rms mode catches trial 5 without rejecting random-phase trials
    flag_rms, score_rms, amp_rms = jnwb.bad_trials_single_channel(trials, mode="amplitude_rms")
    assert flag_rms[5]
    assert int(np.sum(flag_rms)) == 1
    assert score_rms.shape == (n_trials,) and amp_rms.shape == (n_trials,)

    # demean=True removes per-trial DC offsets
    trials_dc = rng.normal(0.0, 0.2, size=(20, 200))
    trials_dc[0] += 100.0  # pure DC shift, normal AC amplitude
    flag_nodemean, _, _ = jnwb.bad_trials_single_channel(trials_dc, demean=False)
    flag_demean, _, _ = jnwb.bad_trials_single_channel(trials_dc, demean=True)
    assert flag_nodemean[0]
    assert not flag_demean[0]


# ---------------------------------------------------------------------------
# 4. interpolate_intervals (axis, method, overlapping/unsorted intervals)
# ---------------------------------------------------------------------------

def test_interpolate_intervals_axis_merge_and_mask() -> None:
    # Default (T, C) with unsorted overlapping intervals [(12, 16), (10, 14)] -> merged (10, 16)
    t_len, n_ch = 30, 3
    seg_tc = np.repeat(np.arange(t_len, dtype=float)[:, None], n_ch, axis=1)
    seg_tc[10:16, :] = 999.0  # corrupted span
    out_tc = jnwb.artifact_repair.interpolate_intervals(seg_tc, [(12, 16), (10, 14)])
    assert np.allclose(out_tc[:, 0], np.arange(t_len, dtype=float), atol=1e-12)

    # JNWB-standard (C, T) via axis=-1
    seg_ct = seg_tc.T.copy()
    out_ct = jnwb.artifact_repair.interpolate_intervals(seg_ct, [(12, 16), (10, 14)], axis=-1)
    assert out_ct.shape == seg_ct.shape
    assert np.allclose(out_ct[0, :], np.arange(t_len, dtype=float), atol=1e-12)

    # method="mask" sets flagged intervals to NaN, including whole-segment spans
    masked = jnwb.artifact_repair.interpolate_intervals(seg_ct, [(10, 14)], axis=-1, method="mask")
    assert np.all(np.isnan(masked[:, 10:14]))
    assert np.all(np.isfinite(masked[:, :10]))
    full_masked = jnwb.artifact_repair.interpolate_intervals(seg_ct, [(0, t_len)], axis=-1, method="mask")
    assert np.all(np.isnan(full_masked))


# ---------------------------------------------------------------------------
# 5. detect_band_outliers & repair_band_artifacts (transform="log10")
# ---------------------------------------------------------------------------

def test_band_outliers_and_repair_log10_transform() -> None:
    rng = np.random.default_rng(303)
    n_trials, n_ch, n_freqs, n_times = 24, 3, 6, 40
    freqs = np.linspace(55.0, 80.0, n_freqs)
    # Multiplicative log-normal baseline + evoked gamma burst centered at t=20 (heteroscedastic)
    t_env = 1.0 + 4.0 * np.exp(-0.5 * ((np.arange(n_times) - 20.0) / 3.0) ** 2)
    log_pow = rng.normal(0.0, 0.12, size=(n_trials, n_ch, n_freqs, n_times))
    power = (10.0 ** log_pow) * t_env[None, None, None, :]
    # Plant a 100x multiplicative power spike at trial 3, t=5
    power[3, :, :, 5] *= 100.0

    # Default linear unchanged
    trace = power.mean(axis=(1, 2))
    f_lin, s_lin = jnwb.detect_band_outliers(trace)
    f_lin_explicit, s_lin_explicit = jnwb.detect_band_outliers(trace, transform="linear")
    assert np.array_equal(f_lin, f_lin_explicit) and s_lin == s_lin_explicit

    # log10 detects trial 3 t=5 cleanly without false-clipping normal evoked peak trials
    f_log, _ = jnwb.detect_band_outliers(trace, z_thresh=5.0, transform="log10")
    assert f_log[3, 5]
    assert int(np.sum(f_log)) == 1

    rep, frac = jnwb.repair_band_artifacts(
        power, freqs_hz=freqs, band_ranges_hz={"gamma": (55.0, 80.0)}, z_thresh=5.0, transform="log10"
    )
    assert rep.shape == power.shape
    assert np.isclose(frac["gamma"], 1.0 / (n_trials * n_times))
    assert np.allclose(rep[:, :, :, 20], power[:, :, :, 20])
    assert rep[3, 0, 0, 5] < power[3, 0, 0, 5] * 0.2

    # Non-positive refused under log10
    bad_trace = trace.copy()
    bad_trace[0, 0] = 0.0
    with pytest.raises(ValueError, match="strictly positive"):
        jnwb.detect_band_outliers(bad_trace, transform="log10")


# ---------------------------------------------------------------------------
# 6. jnwb.mne.detect_artifacts(scope="continuous")
# ---------------------------------------------------------------------------

def test_mne_detect_artifacts_scope_continuous() -> None:
    mne = pytest.importorskip("mne")
    rng = np.random.default_rng(404)
    fs = 1000.0
    data = rng.normal(0.0, 1e-5, size=(6, 3000))
    data[:, 1200:1220] += 3e-4  # cross-channel burst
    data[0, :] = np.nan  # known bad channel
    info = mne.create_info(ch_names=[f"ch{i}" for i in range(6)], sfreq=fs, ch_types="seeg")
    raw = mne.io.RawArray(data.copy(), info, verbose="ERROR")
    raw.info["bads"] = ["ch0"]

    res = jnwb.mne.detect_artifacts(raw, scope="continuous", z_thresh=6.0)
    assert "intervals" in res and "intervals_s" in res and "sample_mask" in res
    assert isinstance(res["annotations"], mne.Annotations)
    assert len(res["annotations"]) == 1
    assert res["annotations"].description[0] == "BAD_artifact"
    # Input Raw was not mutated
    assert len(raw.annotations) == 0

    # Cropped view (start_s > 0) shifts annotation onsets by view.times_s[0]
    res_crop = jnwb.mne.detect_artifacts(raw, scope="continuous", start_s=1.0, z_thresh=6.0)
    assert len(res_crop["annotations"]) == 1
    assert 1.15 <= float(res_crop["annotations"].onset[0]) <= 1.25


# ---------------------------------------------------------------------------
# 7. diagnose_vflip_gi & VFlipGIDiagnosis
# ---------------------------------------------------------------------------

def test_diagnose_vflip_gi_domain_tilt_and_single_band() -> None:
    freqs = np.arange(1.0, 151.0, 1.0)
    # 1. Out-of-domain Neuropixels geometry (96 ch, 20 um)
    rng = np.random.default_rng(505)
    psd_np = rng.uniform(1.0, 2.0, size=(96, freqs.size))
    diag_np = jnwb.diagnose_vflip_gi(psd_np, freqs, contact_spacing_um=20.0)
    assert isinstance(diag_np, jnwb.VFlipGIDiagnosis)
    direct_np = jnwb.vflip_gi(psd_np, freqs, contact_spacing_um=20.0)
    assert diag_np.result.accepted == direct_np.accepted
    assert diag_np.result.omega == direct_np.omega
    assert not diag_np.in_calibration_domain
    assert len(diag_np.domain_warnings) >= 1

    # 2. Pure 1/f exponent ramp null -> aperiodic_tilt_flag=True
    n_ch = 24
    exponents = np.linspace(1.0, 2.5, n_ch)
    psd_tilt = (freqs[None, :] ** (-exponents[:, None]))
    diag_tilt = jnwb.diagnose_vflip_gi(psd_tilt, freqs, contact_spacing_um=100.0)
    assert diag_tilt.aperiodic_tilt_flag

    # 3. Single-band gamma-only ramp null -> single_band_flag=True
    psd_gamma = np.tile(freqs ** (-1.5), (n_ch, 1))
    gamma_mask = (freqs >= 55.0) & (freqs <= 90.0)
    psd_gamma[:, gamma_mask] *= np.linspace(1.0, 4.0, n_ch)[:, None]
    diag_gamma = jnwb.diagnose_vflip_gi(psd_gamma, freqs, contact_spacing_um=100.0, compare_vflip2=True)
    assert diag_gamma.single_band_flag
    assert diag_gamma.vflip2_concordant is not None

    bad_mask = np.zeros(n_ch, dtype=bool)
    bad_mask[0] = True
    diag_masked = jnwb.diagnose_vflip_gi(
        psd_gamma, freqs, contact_spacing_um=100.0, bad_channel_mask=bad_mask, compare_vflip2=True
    )
    assert diag_masked.vflip2_concordant is None
    assert any("bad_channel_mask present" in n for n in diag_masked.notes)

    # 4. In-domain true planted crossover -> in_calibration_domain=True, flags False, concordant=True
    from jnwb.testing import synth_vflip2_crossover
    rec_true = synth_vflip2_crossover(32, 5000, 1000.0, z0=15, snr=4.0, rng=0)
    lfp_true = rec_true.lfp
    n_tr = lfp_true.shape[1] // 1000
    trials_true = lfp_true[:, : n_tr * 1000].reshape(32, n_tr, 1000)
    win = np.hanning(1000)[None, None, :]
    spec = np.fft.rfft(trials_true * win, axis=2)[:, :, 1:151]
    psd_true = np.mean(np.abs(spec) ** 2, axis=1)
    diag_true = jnwb.diagnose_vflip_gi(psd_true, freqs, contact_spacing_um=100.0, compare_vflip2=True)
    assert diag_true.in_calibration_domain
    assert not diag_true.domain_warnings
    assert not diag_true.aperiodic_tilt_flag
    assert not diag_true.single_band_flag
    assert diag_true.vflip2_concordant is True
