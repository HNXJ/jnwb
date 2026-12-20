"""Tests for jnwb.mne direct analysis wrappers and rtol=1e-12 parity with core."""

from __future__ import annotations

import datetime
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import jnwb

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))

from tests.conftest import require_optional  # noqa: E402
from jnwb.nwb_write import UndeclaredUnitError  # noqa: E402


def test_mne_analysis_wrappers_match_core_engines_rtol_1e_12():
    mne = require_optional("mne", "JNWB_REQUIRE_MNE")
    fs_hz = 500.0
    n_ch, n_times = 8, 2000
    rng = np.random.default_rng(21)
    data = rng.normal(scale=1e-4, size=(n_ch, n_times))
    info = mne.create_info([f"ch{i}" for i in range(n_ch)], sfreq=fs_hz, ch_types="seeg")
    info.set_meas_date(datetime.datetime(2026, 6, 1, tzinfo=datetime.timezone.utc))
    raw = mne.io.RawArray(data, info, verbose=False)

    # 1. PSD (welch + multitaper)
    f_mne, p_mne = jnwb.mne.compute_psd(raw, estimator="welch")
    f_core, p_core = jnwb.compute_psd(data, fs=fs_hz, axis=-1)
    np.testing.assert_allclose(f_mne, f_core, rtol=1e-12)
    np.testing.assert_allclose(p_mne, p_core, rtol=1e-12)

    fm_mne, pm_mne = jnwb.mne.compute_psd(raw, estimator="multitaper")
    fm_core, pm_core = jnwb.compute_multitaper_psd(data, fs=fs_hz, axis=-1)
    np.testing.assert_allclose(fm_mne, fm_core, rtol=1e-12)
    np.testing.assert_allclose(pm_mne, pm_core, rtol=1e-12)

    # 2. TFR (direct + streaming TFRAccumulator)
    freqs = np.array([10.0, 20.0, 40.0])
    tfr_mne = jnwb.mne.compute_tfr(raw, freqs, n_cycles=5.0)
    tfr_core = jnwb.complex_tfr(data, fs=fs_hz, freqs=freqs, n_cycles=5.0)
    np.testing.assert_allclose(tfr_mne.z, tfr_core.z, rtol=1e-12)

    ev = np.array([[250, 0, 1], [750, 0, 1], [1250, 0, 1]], dtype=np.int64)
    epochs = jnwb.mne.epoch(raw, ev, tmin_s=-0.1, tmax_s=0.3)
    acc = jnwb.mne.compute_tfr(epochs, freqs, n_cycles=5.0, streaming=True)
    assert isinstance(acc, jnwb.TFRAccumulator)
    assert acc.power().shape == (n_ch, freqs.size, len(epochs.times))

    # 3. Connectivity (single-channel & multi-channel with UserWarning)
    w_mne = jnwb.mne.connectivity(raw, method="wpli", picks_a="ch0", picks_b="ch1")
    w_core = jnwb.wpli(data[0], data[1], fs=fs_hz)
    assert w_mne["wpli"] == pytest.approx(w_core["wpli"], rel=1e-12)
    with pytest.warns(UserWarning, match="averaging 2 channels"):
        w_multi = jnwb.mne.connectivity(raw, method="wpli", picks_a=["ch0", "ch1"], picks_b=["ch2", "ch3"])
    w_multi_core = jnwb.wpli(data[:2].mean(axis=0), data[2:4].mean(axis=0), fs=fs_hz)
    assert w_multi["wpli"] == pytest.approx(w_multi_core["wpli"], rel=1e-12)

    # 4. Laminar (explicit geometry / pitch_um required where needed)
    with pytest.raises(ValueError, match="geometry or pitch_um"):
        jnwb.mne.laminar(raw, method="csd")
    geom = jnwb.probe_geometry(pd.DataFrame({"x": 0.0, "y": 0.0, "z": np.arange(n_ch) * 100.0}), units="um", nominal_pitch=100.0)
    csd_mne = jnwb.mne.laminar(raw, method="csd", geometry=geom, conductivity_s_per_m=0.3)
    csd_core = jnwb.current_source_density_1d(data, pitch_um=100.0, conductivity_s_per_m=0.3)
    np.testing.assert_allclose(csd_mne, csd_core, rtol=1e-12)

    # 5. Artifact detection (channels & trials)
    bad_ch_mask, _, _ = jnwb.mne.detect_artifacts(raw, scope="channels")
    assert bad_ch_mask.shape == (n_ch,)
    bad_tr_mask, _ = jnwb.mne.detect_artifacts(epochs, scope="trials")
    assert bad_tr_mask.shape == (len(epochs),)


def test_laminar_unit_guard_3d_epochs_bads_linear_order_and_geometry_from_mne():
    mne = require_optional("mne", "JNWB_REQUIRE_MNE")
    fs_hz = 500.0
    n_ch, n_times = 10, 2500
    rng = np.random.default_rng(77)
    data = rng.normal(scale=1e-4, size=(n_ch, n_times))
    info = mne.create_info([f"ch{i}" for i in range(n_ch)], sfreq=fs_hz, ch_types="seeg")
    info.set_meas_date(datetime.datetime(2026, 6, 1, tzinfo=datetime.timezone.utc))
    with info._unlock():
        for i in range(n_ch):
            info["chs"][i]["loc"][:3] = [0.0, 0.0, 0.0001 * i]
    raw = mne.io.RawArray(data, info, verbose=False)

    # 1. CSD refuses non-Volt units
    for bad_unit in ("uV", "mV"):
        with pytest.raises(UndeclaredUnitError):
            jnwb.mne.laminar(raw, method="csd", pitch_um=100.0, unit=bad_unit, conductivity_s_per_m=0.3)

    # 2. 3D epochs: CSD uses axis=1; vflip2 transposes (1, 2, 0); 2D-only methods refuse 3D
    ev = np.array([[500, 0, 1], [1500, 0, 1]], dtype=np.int64)
    epochs = jnwb.mne.epoch(raw, ev, tmin_s=0.0, tmax_s=1.2)
    csd_ep = jnwb.mne.laminar(epochs, method="csd", pitch_um=100.0, conductivity_s_per_m=0.3)
    csd_ep_core = jnwb.current_source_density_1d(
        epochs.get_data(), pitch_um=100.0, conductivity_s_per_m=0.3, axis=1
    )
    assert csd_ep.shape == (len(epochs), n_ch - 2, len(epochs.times))
    np.testing.assert_allclose(csd_ep, csd_ep_core, rtol=1e-12)

    geom = jnwb.mne.geometry_from_mne(raw)
    assert geom.nominal_pitch == pytest.approx(100.0)
    vf2_ep = jnwb.mne.laminar(epochs, method="vflip2", geometry=geom)
    vf2_core = jnwb.vflip2_from_lfp(
        np.transpose(epochs.get_data(), (1, 2, 0)), fs=fs_hz, contact_spacing_um=100.0
    )
    assert vf2_ep.accepted == vf2_core.accepted
    assert vf2_ep.omega == vf2_core.omega

    for m2d in ("vflip", "xflip", "zflip"):
        with pytest.raises(ValueError, match="2-D"):
            extra = {"orientation": "superficial_to_deep"} if m2d == "zflip" else {}
            jnwb.mne.laminar(epochs, method=m2d, pitch_um=100.0, **extra)

    with pytest.raises(ValueError, match="3-D"):
        jnwb.mne.laminar(raw, method="curate", pitch_um=100.0)

    cur_ep = jnwb.mne.laminar(epochs, method="curate", geometry=geom, n_windows=2)
    ep_ordered = np.transpose(epochs.get_data()[:, np.asarray(geom.linear_order), :], (1, 0, 2))
    cur_core = jnwb.curate_and_label(ep_ordered, fs=fs_hz, pitch_um=100.0, n_windows=2)
    assert cur_ep.anchor_um == cur_core.anchor_um
    np.testing.assert_array_equal(cur_ep.labels, cur_core.labels)

    # 3. Default exclude_bads=False preserves interior bad contact; exclude_bads=True refuses gap
    raw_bad = raw.copy()
    raw_bad.info["bads"] = ["ch3"]
    csd_all = jnwb.mne.laminar(raw_bad, method="csd", pitch_um=100.0, conductivity_s_per_m=0.3)
    assert csd_all.shape == (n_ch - 2, n_times)
    with pytest.raises(ValueError, match="interior bad channels"):
        jnwb.mne.laminar(raw_bad, method="csd", pitch_um=100.0, exclude_bads=True, conductivity_s_per_m=0.3)

    # 4. geometry.linear_order applied to CSD
    rev_coords = pd.DataFrame({"x": 0.0, "y": 0.0, "z": np.arange(n_ch)[::-1] * 100.0})
    rev_geom = jnwb.probe_geometry(rev_coords, units="um", nominal_pitch=100.0)
    csd_rev = jnwb.mne.laminar(raw, method="csd", geometry=rev_geom, conductivity_s_per_m=0.3)
    csd_rev_core = jnwb.current_source_density_1d(
        data[np.asarray(rev_geom.linear_order)], pitch_um=100.0, conductivity_s_per_m=0.3
    )
    np.testing.assert_allclose(csd_rev, csd_rev_core, rtol=1e-12)

    # 5. geometry_from_mne refuses zero/missing coordinates
    info_zero = mne.create_info(["a", "b", "c"], sfreq=fs_hz, ch_types="seeg")
    raw_zero = mne.io.RawArray(np.zeros((3, 100)), info_zero, verbose=False)
    with pytest.raises(ValueError):
        jnwb.mne.geometry_from_mne(raw_zero)


def test_compute_tfr_streaming_raw_and_epochs_and_times_preserved():
    mne = require_optional("mne", "JNWB_REQUIRE_MNE")
    fs_hz = 500.0
    n_ch, n_times = 4, 3000
    rng = np.random.default_rng(31)
    data = rng.normal(scale=1e-4, size=(n_ch, n_times))
    info = mne.create_info([f"ch{i}" for i in range(n_ch)], sfreq=fs_hz, ch_types="seeg")
    raw = mne.io.RawArray(data, info, first_samp=250, verbose=False)
    freqs = np.array([15.0, 30.0])

    direct = jnwb.mne.compute_tfr(raw, freqs, start_s=0.6, stop_s=5.6, n_cycles=5.0)
    streamed = jnwb.mne.compute_tfr(
        raw, freqs, start_s=0.6, stop_s=5.6, n_cycles=5.0, streaming=True, chunk_samples=800
    )
    np.testing.assert_allclose(direct.times, raw.times[300:2800], rtol=1e-12)
    np.testing.assert_allclose(streamed.times, direct.times, rtol=1e-12)
    np.testing.assert_allclose(streamed.z, direct.z, rtol=1e-11, atol=1e-14)
    np.testing.assert_array_equal(streamed.coi_mask, direct.coi_mask)


def test_filter_rereference_decode_jrsa_and_compare_wrappers():
    mne = require_optional("mne", "JNWB_REQUIRE_MNE")
    fs_hz = 500.0
    n_ch, n_times = 4, 2000
    rng = np.random.default_rng(91)
    data = rng.normal(scale=1e-4, size=(n_ch, n_times))
    info = mne.create_info([f"ch{i}" for i in range(n_ch)], sfreq=fs_hz, ch_types="seeg")
    raw = mne.io.RawArray(data, info, verbose=False)

    # filter
    filt_view = jnwb.mne.filter(raw, low_cut_hz=10.0, high_cut_hz=80.0, notch_hz=60.0)
    bp_core = jnwb.bandpass_filter(data, fs_hz, low_cut_hz=10.0, high_cut_hz=80.0, axis=-1)
    nt_core = jnwb.notch_filter(bp_core, fs_hz, freq_hz=60.0, axis=-1)
    np.testing.assert_allclose(filt_view.data, nt_core, rtol=1e-12)

    filt_kw = jnwb.mne.filter(
        raw, low_cut_hz=10.0, high_cut_hz=80.0, notch_hz=60.0, order=4, q=30.0
    )
    bp_kw = jnwb.bandpass_filter(data, fs_hz, low_cut_hz=10.0, high_cut_hz=80.0, order=4, axis=-1)
    nt_kw = jnwb.notch_filter(bp_kw, fs_hz, freq_hz=60.0, q=30.0, axis=-1)
    np.testing.assert_allclose(filt_kw.data, nt_kw, rtol=1e-12)

    with pytest.raises(ValueError, match="freqs"):
        jnwb.mne.compute_tfr(raw, freqs=np.array([np.nan, 20.0]), n_cycles=5.0, streaming=True, chunk_samples=500)

    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("error", FutureWarning)
        _ = jnwb.mne.connectivity(raw, method="wpli", picks_a=["ch0"], picks_b=["ch1"])

    # rereference
    car_view = jnwb.mne.rereference(raw, method="car")
    np.testing.assert_allclose(car_view.data, data - data.mean(axis=0, keepdims=True), rtol=1e-12)
    bip_view = jnwb.mne.rereference(raw, method="bipolar")
    assert bip_view.ch_names == ("ch1-ch0", "ch2-ch1", "ch3-ch2")
    np.testing.assert_allclose(bip_view.data, jnwb.bipolar_reference(data), rtol=1e-12)
    lap_view = jnwb.mne.rereference(raw, method="laplacian")
    np.testing.assert_allclose(lap_view.data, jnwb.laplacian_reference(data), rtol=1e-12)

    # decode, jrsa, compare on epochs
    ev = np.array([[100 + 150 * i, 0, (i % 2) + 1] for i in range(12)], dtype=np.int64)
    epochs = jnwb.mne.epoch(raw, ev, tmin_s=0.0, tmax_s=0.1)
    dec_flat = jnwb.mne.decode(epochs, mode="flat", n_splits=3, rng=42)
    assert "accuracy" in dec_flat
    dec_tr = jnwb.mne.decode(epochs, mode="time_resolved", n_splits=3, rng=42)
    assert dec_tr["accuracy"].shape == (len(epochs.times),)

    jrsa_res = jnwb.mne.jrsa(epochs, picks_a=["ch0", "ch1"], picks_b=["ch2", "ch3"], stats=False)
    assert hasattr(jrsa_res, "value")

    with pytest.raises(ValueError, match="1-D continuous"):
        jnwb.mne.connectivity(epochs, method="wpli", picks_a=["ch0"], picks_b=["ch1"])

    with pytest.raises(ValueError, match="BaseEpochs"):
        jnwb.mne.compare(raw, raw, method="cluster")
    with pytest.raises(ValueError, match="BaseEpochs"):
        jnwb.mne.compare(raw, raw, method="confirmatory", hypothesis="raw vs raw")

    with pytest.raises(ValueError, match="geometry"):
        jnwb.mne.compare(epochs["1"], epochs["2"], method="cluster", n_permutations=20, rng=7)
    cmp_1ch = jnwb.mne.compare(
        epochs["1"], epochs["2"], method="cluster", picks="ch0", n_permutations=20, rng=7
    )
    assert cmp_1ch["stat_map"].shape == (len(epochs.times),)
    geom_4 = jnwb.probe_geometry(
        pd.DataFrame({"x": 0.0, "y": 0.0, "z": np.arange(n_ch)[::-1] * 100.0}),
        units="um",
        nominal_pitch=100.0,
    )
    cmp_geom = jnwb.mne.compare(
        epochs["1"], epochs["2"], method="cluster", geometry=geom_4, n_permutations=20, rng=7
    )
    order = np.asarray(geom_4.linear_order, dtype=int)
    cmp_core = jnwb.cluster_permutation_test(
        epochs["1"].get_data()[:, order, :],
        epochs["2"].get_data()[:, order, :],
        n_permutations=20,
        rng=7,
    )
    np.testing.assert_allclose(cmp_geom["stat_map"], cmp_core["stat_map"], rtol=1e-12)
    assert len(cmp_geom["clusters"]) == len(cmp_core["clusters"])
    for c_g, c_c in zip(cmp_geom["clusters"], cmp_core["clusters"]):
        assert c_g["statistic"] == pytest.approx(c_c["statistic"], rel=1e-12)
        assert c_g["p_value"] == pytest.approx(c_c["p_value"], rel=1e-12)
        np.testing.assert_array_equal(c_g["mask"], c_c["mask"])
    conf_res = jnwb.mne.compare(
        epochs["1"],
        epochs["2"],
        method="confirmatory",
        hypothesis="cond1 vs cond2",
        n_bootstrap=50,
        rng=7,
    )
    assert conf_res["n1"] == len(epochs["1"]) and conf_res["n2"] == len(epochs["2"])
    assert "mean1" in conf_res


def test_compute_tfr_streaming_out_path_and_epochs_batch_parity(tmp_path):
    """F1 & F12: BaseRaw streaming=True with out_path writes bounded-RAM HDF5, and Epochs streaming avoids per-epoch copy."""
    import tracemalloc
    import h5py

    mne = require_optional("mne", "JNWB_REQUIRE_MNE")
    rng = np.random.default_rng(71)
    n_ch, n_times = 4, 2400
    info = mne.create_info([f"ch{i}" for i in range(n_ch)], sfreq=500.0, ch_types="seeg")
    raw = mne.io.RawArray(rng.normal(scale=1e-4, size=(n_ch, n_times)), info, verbose=False)
    freqs = np.array([10.0, 20.0, 35.0])

    ref = jnwb.mne.compute_tfr(raw, freqs, n_cycles=5.0)
    h5_out = tmp_path / "raw_tfr.h5"
    tracemalloc.start()
    try:
        ret_path = jnwb.mne.compute_tfr(
            raw, freqs, n_cycles=5.0, streaming=True, chunk_samples=600, out_path=h5_out
        )
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert ret_path == h5_out
    assert h5_out.is_file()
    with h5py.File(h5_out, "r") as f:
        np.testing.assert_allclose(f["z"][:], ref.z, rtol=1e-11, atol=1e-12)
        np.testing.assert_allclose(f["freqs"][:], ref.freqs, rtol=1e-12)
        np.testing.assert_allclose(f["times"][:], ref.times, rtol=1e-12)
        np.testing.assert_array_equal(f["coi_mask"][:], ref.coi_mask)
    assert peak < 20 * 1024 * 1024

    with pytest.raises(ValueError, match="out_path"):
        jnwb.mne.compute_tfr(raw, freqs, streaming=False, out_path=h5_out)

    # F12: preload=False and preload=True Epochs streaming parity
    ev = np.array([[200, 0, 1], [600, 0, 1], [1000, 0, 1], [1400, 0, 1]], dtype=np.int64)
    ep_pre = jnwb.mne.epoch(raw, ev, tmin_s=0.0, tmax_s=0.2, preload=True)
    ep_lazy = jnwb.mne.epoch(raw, ev, tmin_s=0.0, tmax_s=0.2, preload=False)
    acc_pre = jnwb.mne.compute_tfr(ep_pre, freqs, n_cycles=5.0, streaming=True)
    acc_lazy = jnwb.mne.compute_tfr(ep_lazy, freqs, n_cycles=5.0, streaming=True)
    np.testing.assert_allclose(acc_pre.power(), acc_lazy.power(), rtol=1e-12)


def test_mne_pac_comodulogram_and_stratify_parity_and_guards():
    mne = pytest.importorskip("mne")
    rng = np.random.default_rng(7)
    fs = 500.0
    n_trials, n_times = 12, 1000
    t = np.arange(n_times) / fs
    theta = np.sin(2.0 * np.pi * 6.0 * t)
    gamma = (1.0 + 0.6 * np.cos(2.0 * np.pi * 6.0 * t)) * 0.4 * np.sin(2.0 * np.pi * 70.0 * t)
    ch0 = (theta + gamma)[None, :] + 0.2 * rng.standard_normal((n_trials, n_times))
    ch1 = 0.8 * theta[None, :] + 0.3 * rng.standard_normal((n_trials, n_times))
    data_a = np.stack([ch0, ch1], axis=1) * 1e-4
    data_b = np.stack([ch0 * 0.95, ch1], axis=1) * 1e-4

    info = mne.create_info(["e0", "e1"], sfreq=fs, ch_types="seeg")
    ep_a = mne.EpochsArray(data_a, info, verbose="ERROR")
    ep_b = mne.EpochsArray(data_b, info, verbose="ERROR")
    raw = mne.io.RawArray(data_a[0], info, verbose="ERROR")

    pac_mne = jnwb.mne.phase_amplitude_coupling(
        ep_a, phase_band_hz=(4.0, 8.0), amp_band_hz=(50.0, 90.0), picks_phase=["e0"], n_surrogates=20, rng=0
    )
    pac_core = jnwb.phase_amplitude_coupling(
        data_a[:, 0, :], fs=fs, phase_band_hz=(4.0, 8.0), amp_band_hz=(50.0, 90.0), n_surrogates=20, rng=0
    )
    assert np.isclose(pac_mne.value, pac_core.value, rtol=1e-12)
    assert np.isclose(pac_mne.p_value, pac_core.p_value, rtol=1e-12)

    pac_cross = jnwb.mne.phase_amplitude_coupling(
        raw, phase_band_hz=(4.0, 8.0), amp_band_hz=(50.0, 90.0), picks_phase=["e0"], picks_amp=["e1"], n_surrogates=0
    )
    assert np.isfinite(pac_cross.value)

    com_mne = jnwb.mne.comodulogram(
        ep_a, phase_freqs_hz=[6.0, 10.0], amp_freqs_hz=[60.0, 80.0], picks_phase=["e0"], n_surrogates=0
    )
    com_core = jnwb.comodulogram(
        data_a[:, 0, :], fs=fs, phase_freqs_hz=[6.0, 10.0], amp_freqs_hz=[60.0, 80.0], n_surrogates=0
    )
    np.testing.assert_allclose(com_mne["matrix"], com_core["matrix"], rtol=1e-12)

    strat_mne = jnwb.mne.stratify_trials_by_power(
        ep_a, ep_b, bands_hz={"theta": (4.0, 8.0), "gamma": (50.0, 90.0)}, max_z_distance=1.5
    )
    strat_core = jnwb.stratify_trials_by_power(
        data_a, data_b, fs=fs, bands_hz={"theta": (4.0, 8.0), "gamma": (50.0, 90.0)}, max_z_distance=1.5
    )
    assert strat_mne["n_matched"] == strat_core["n_matched"] > 0
    np.testing.assert_array_equal(strat_mne["indices_a"], strat_core["indices_a"])

    with pytest.raises(ValueError, match="BaseEpochs"):
        jnwb.mne.stratify_trials_by_power(raw, ep_b, bands_hz={"theta": (4.0, 8.0)})

    info_rev = mne.create_info(ch_names=["e1", "e0"], sfreq=fs, ch_types="eeg")
    ep_rev = mne.EpochsArray(data_b, info_rev, verbose="ERROR")
    with pytest.raises(ValueError, match="channel names"):
        jnwb.mne.stratify_trials_by_power(ep_a, ep_rev, bands_hz={"theta": (4.0, 8.0)})
