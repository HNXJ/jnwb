"""Tests for jnwb.testing.ground_truth and jx-5 / jx-7 fixes."""

from __future__ import annotations

import json
from types import SimpleNamespace

import numpy as np
import pynwb
import pytest
from scipy import signal

from jnwb import (
    map_peak_channel_to_layer,
    phase_locking_index,
    phase_slope_index,
    rate_in_window,
    read_nwb,
    verify_nwb,
)
from jnwb.testing import (
    GroundTruthSpec,
    build_canonical_tutorial_nwb,
    build_ground_truth_nwb,
    canonical_co_resident_options,
    write_ground_truth_nwb,
    write_synth_nwb,
)


def _extract_band_phase(lfp_1d: np.ndarray, fs_hz: float, freq_hz: float) -> np.ndarray:
    sos = signal.butter(4, [max(1.0, freq_hz - 4.0), min(fs_hz / 2.0 - 1.0, freq_hz + 4.0)],
                        btype="bandpass", fs=fs_hz, output="sos")
    filtered = signal.sosfiltfilt(sos, lfp_1d.astype(np.float64))
    return np.angle(signal.hilbert(filtered))


class TestGroundTruthRecovery:
    def test_recovers_lag_rate_layer_and_phase_locking(self, tmp_path):
        spec = GroundTruthSpec(
            fs_hz=1000.0,
            duration_s=20.0,
            n_channels=16,
            lag_s_per_channel=0.002,
            unit_rates_hz=(8.0, 12.0),
            unit_layers=("L2/3", "L5"),
            unit_kappa=(0.0, 2.5),
            unit_preferred_phase_rad=(0.0, 0.5),
            phase_freq_hz=20.0,
        )
        dst = tmp_path / "gt.nwb"
        gt = write_ground_truth_nwb(spec, dst=dst, rng=123)
        assert gt.path == dst
        assert verify_nwb(dst).ok is True

        nwb_check = read_nwb(dst)
        assert nwb_check.session_description.startswith("SYNTHETIC:")

        with pynwb.NWBHDF5IO(str(dst), "r") as io:
            nwb = io.read()
            assert nwb.session_description.startswith("SYNTHETIC:")
            notes = json.loads(nwb.notes)
            assert notes["synthetic"] is True
            assert notes["rng_entropy"] == 123

            lfp = np.asarray(nwb.acquisition["lfp"].data[:], dtype=np.float64)
            units_df = nwb.units.to_dataframe()
            electrodes_df = nwb.electrodes.to_dataframe()

        # 1. Lag recovery via phase_slope_index (avoid 20 Hz narrowband peak; use broadband 35-95 Hz)
        psi_pos = phase_slope_index(
            lfp[:, 0], lfp[:, 4], fs=spec.fs_hz, bands_hz=(35.0, 95.0), signal_class="lfp"
        )
        assert psi_pos.net > 0.0
        assert psi_pos.p_net < 0.05

        # 2. Rate recovery via rate_in_window
        for idx, planted_rate in enumerate(spec.unit_rates_hz):
            spikes = np.asarray(units_df.iloc[idx]["spike_times"], dtype=np.float64)
            est_rate = rate_in_window(spikes, 0.0, window_ms=(0.0, spec.duration_s * 1000.0))
            assert abs(est_rate - planted_rate) < 2.5

        # 3. Layer recovery via map_peak_channel_to_layer
        curation = SimpleNamespace(labels=electrodes_df["location"].to_numpy())
        mapped = map_peak_channel_to_layer(units_df, curation, list(electrodes_df.index))
        assert tuple(mapped) == spec.unit_layers

        # 4. Phase-locking recovery: kappa > 0 vs kappa = 0 null
        lfp_phase = _extract_band_phase(lfp[:, 0], spec.fs_hz, spec.phase_freq_hz)
        lfp_times = np.arange(lfp.shape[0], dtype=np.float64) / spec.fs_hz

        spikes_null = np.asarray(units_df.iloc[0]["spike_times"], dtype=np.float64)
        res_null = phase_locking_index(spikes_null, lfp_phase, lfp_times)
        assert res_null["rayleigh_pvalue"] > 0.05

        spikes_locked = np.asarray(units_df.iloc[1]["spike_times"], dtype=np.float64)
        res_locked = phase_locking_index(spikes_locked, lfp_phase, lfp_times)
        assert res_locked["rayleigh_pvalue"] < 0.001

    def test_negative_lag_reverses_psi_sign(self):
        spec = GroundTruthSpec(duration_s=10.0, lag_s_per_channel=-0.002)
        nwb, _ = build_ground_truth_nwb(spec, rng=7)
        lfp = np.asarray(nwb.acquisition["lfp"].data[:], dtype=np.float64)
        psi_neg = phase_slope_index(
            lfp[:, 0], lfp[:, 4], fs=spec.fs_hz, bands_hz=(35.0, 95.0), signal_class="lfp"
        )
        assert psi_neg.net < 0.0
        assert psi_neg.p_net < 0.05


class TestGroundTruthRNGAndProxyHonesty:
    def test_rng_reproducibility_and_independence(self):
        spec = GroundTruthSpec(duration_s=2.0)
        nwb_a, gt_a = build_ground_truth_nwb(spec, rng=11)
        nwb_b, gt_b = build_ground_truth_nwb(spec, rng=11)
        nwb_c, _ = build_ground_truth_nwb(spec, rng=22)

        assert gt_a.rng_entropy == gt_b.rng_entropy == 11
        np.testing.assert_array_equal(nwb_a.acquisition["lfp"].data[:], nwb_b.acquisition["lfp"].data[:])
        assert not np.array_equal(nwb_a.acquisition["lfp"].data[:], nwb_c.acquisition["lfp"].data[:])

        for u in range(len(nwb_a.units)):
            np.testing.assert_array_equal(
                nwb_a.units["spike_times"][u], nwb_b.units["spike_times"][u]
            )

        # Fresh entropy reproduces via recorded rng_entropy
        nwb_none, gt_none = build_ground_truth_nwb(spec, rng=None)
        nwb_replay, _ = build_ground_truth_nwb(spec, rng=gt_none.rng_entropy)
        np.testing.assert_array_equal(
            nwb_none.acquisition["lfp"].data[:], nwb_replay.acquisition["lfp"].data[:]
        )

    def test_proxy_honesty_timeseries_vs_electrical_series(self, tmp_path):
        unitless_spec = GroundTruthSpec(duration_s=2.0)
        nwb_proxy, gt_proxy = build_ground_truth_nwb(unitless_spec, rng=5)
        series_proxy = nwb_proxy.acquisition["lfp"]
        assert type(series_proxy) is pynwb.TimeSeries
        assert series_proxy.unit == "RELATIVE_PROXY"
        assert gt_proxy.series_type == "TimeSeries"

        volts_spec = GroundTruthSpec(duration_s=2.0, lfp_amplitude_v=1e-4)
        nwb_volts, gt_volts = build_ground_truth_nwb(volts_spec, rng=5)
        series_volts = nwb_volts.acquisition["lfp"]
        assert type(series_volts) is pynwb.ecephys.ElectricalSeries
        assert series_volts.unit == "volts"
        assert gt_volts.series_type == "ElectricalSeries"

        volts_path = tmp_path / "gt_volts.nwb"
        write_ground_truth_nwb(volts_spec, dst=volts_path, rng=5)
        assert verify_nwb(volts_path).ok is True

    def test_all_synth_writers_pass_verify_nwb(self, tmp_path):
        gt_path = tmp_path / "gt.nwb"
        synth_path = tmp_path / "synth.nwb"
        tut_path = tmp_path / "tut.nwb"

        write_ground_truth_nwb(GroundTruthSpec(duration_s=2.0), dst=gt_path, rng=42)
        write_synth_nwb(synth_path, canonical_co_resident_options(rng=42))
        build_canonical_tutorial_nwb(tut_path, n_channels=12, duration_s=2.0, n_trials=4, rng=42)

        assert verify_nwb(gt_path).ok is True
        assert verify_nwb(synth_path).ok is True
        assert verify_nwb(tut_path).ok is True

    def test_spec_validation_errors(self):
        with pytest.raises(ValueError, match="SYNTHETIC:"):
            GroundTruthSpec(session_description="missing prefix")
        with pytest.raises(ValueError, match="equal length"):
            GroundTruthSpec(unit_rates_hz=(5.0,), unit_layers=("L2/3", "L5"))
        with pytest.raises(ValueError, match="n_channels"):
            GroundTruthSpec(n_channels=1)
        with pytest.raises(TypeError, match="n_channels"):
            GroundTruthSpec(n_channels=True)
