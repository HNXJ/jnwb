"""Tests for jnwb.spectral.cycle_by_cycle (Cole & Voytek, 2019)."""

from __future__ import annotations

import json

import numpy as np
import pytest

import jnwb
from jnwb.spectral import CycleByCycleResult, cycle_by_cycle


class _FakeDF:
    columns = ()
    iloc = None

    def to_numpy(self):
        return np.zeros((2, 32))


def _sawtooth_wave(t: np.ndarray, freq_hz: float, width: float) -> np.ndarray:
    """Continuous periodic triangle/sawtooth in [-1, 1] with rising fraction = width."""
    phase = (t * freq_hz) % 1.0
    return np.where(phase < width, -1.0 + 2.0 * (phase / width), 1.0 - 2.0 * ((phase - width) / (1.0 - width)))


class TestAnalyticalWaveformOracles:
    def test_pure_sinusoid_exact_symmetry_period_amplitude_and_burst(self):
        fs = 1000.0
        t = np.arange(0, 2000) / fs
        f0 = 10.0
        amp = 2.5
        sig = amp * np.cos(2.0 * np.pi * f0 * t)
        res = cycle_by_cycle(sig, fs, (6.0, 14.0), signal_class="lfp")
        assert isinstance(res, CycleByCycleResult)
        assert res.n_cycles >= 16
        assert res.n_burst_cycles >= 14
        assert res.burst_fraction > 0.8
        assert res.mean_period_ms == pytest.approx(100.0, abs=0.5)
        assert res.mean_amp == pytest.approx(2.0 * amp, rel=1e-3)
        assert res.mean_rise_decay_symmetry == pytest.approx(0.5, abs=0.01)
        assert res.mean_peak_trough_symmetry == pytest.approx(0.5, abs=0.005)
        assert res.mean_monotonicity == pytest.approx(1.0, abs=1e-12)
        assert np.allclose(res.amp_consistency[res.is_burst], 1.0, atol=1e-3)
        assert np.allclose(res.period_consistency[res.is_burst], 1.0, atol=1e-3)

    def test_sharp_peak_second_harmonic_exact_analytical_oracle(self):
        # Strictly unimodal sharp-peak wave: y(theta) = cos(theta) + c * cos(2 * theta), c=0.24 < 0.25
        # Peak = 1.24 at theta=0, unique trough = -0.76 at theta=pi -> mid = 0.24
        # 2c cos^2(theta) + cos(theta) - 2c = 0 -> cos(theta) = (-1 + sqrt(1 + 16 c^2)) / (4c)
        c = 0.24
        cos_th = (-1.0 + np.sqrt(1.0 + 16.0 * c * c)) / (4.0 * c)
        expected_pts = float(np.arccos(cos_th) / np.pi)
        assert expected_pts == pytest.approx(0.3683, abs=1e-3)

        fs = 2000.0
        t = np.arange(0, 4000) / fs
        f0 = 10.0
        sig = np.cos(2.0 * np.pi * f0 * t) + c * np.cos(4.0 * np.pi * f0 * t)

        r_sharp_peak = cycle_by_cycle(sig, fs, (6.0, 14.0), signal_class="lfp")
        assert r_sharp_peak.n_burst_cycles >= 14
        assert r_sharp_peak.mean_peak_trough_symmetry == pytest.approx(expected_pts, abs=0.005)
        assert r_sharp_peak.mean_rise_decay_symmetry == pytest.approx(0.5, abs=0.01)
        assert r_sharp_peak.mean_monotonicity == pytest.approx(1.0, abs=1e-12)

        # Negating flips sharp peak into sharp trough: peak_trough_symmetry -> 1 - expected_pts
        r_sharp_trough = cycle_by_cycle(-sig, fs, (6.0, 14.0), signal_class="lfp")
        assert r_sharp_trough.n_burst_cycles >= 14
        assert r_sharp_trough.mean_peak_trough_symmetry == pytest.approx(
            1.0 - expected_pts, abs=0.005
        )

    @pytest.mark.parametrize("width", [0.25, 0.75])
    def test_asymmetric_sawtooth_rise_decay_and_time_reversal(self, width: float):
        fs = 2000.0
        t = np.arange(0, 4000) / fs
        f0 = 10.0
        sig = _sawtooth_wave(t, f0, width)
        res = cycle_by_cycle(sig, fs, (6.0, 14.0), signal_class="generic")
        assert res.n_burst_cycles >= 14
        assert res.mean_rise_decay_symmetry == pytest.approx(width, abs=0.015)
        assert res.mean_peak_trough_symmetry == pytest.approx(0.5, abs=0.01)

        # Exact time reversal maps rise_decay_symmetry -> 1 - rds while keeping pts invariant
        res_rev = cycle_by_cycle(sig[::-1].copy(), fs, (6.0, 14.0), signal_class="generic")
        assert res_rev.mean_rise_decay_symmetry == pytest.approx(
            1.0 - res.mean_rise_decay_symmetry, abs=0.01
        )
        assert res_rev.mean_peak_trough_symmetry == pytest.approx(
            res.mean_peak_trough_symmetry, abs=0.01
        )

    def test_center_extrema_trough_preserves_physical_symmetry_meaning(self):
        fs = 2000.0
        t = np.arange(0, 4000) / fs
        sig = np.cos(2.0 * np.pi * 10.0 * t) + 0.24 * np.cos(4.0 * np.pi * 10.0 * t)
        r_peak = cycle_by_cycle(sig, fs, (6.0, 14.0), center_extrema="peak", signal_class="lfp")
        r_trough = cycle_by_cycle(
            sig, fs, (6.0, 14.0), center_extrema="trough", signal_class="lfp"
        )
        assert r_trough.mean_peak_trough_symmetry == pytest.approx(
            r_peak.mean_peak_trough_symmetry, abs=0.01
        )
        assert r_trough.mean_rise_decay_symmetry == pytest.approx(
            r_peak.mean_rise_decay_symmetry, abs=0.01
        )
        assert r_trough.mean_period_ms == pytest.approx(r_peak.mean_period_ms, abs=0.5)

        saw = _sawtooth_wave(t, 10.0, 0.25)
        s_peak = cycle_by_cycle(saw, fs, (6.0, 14.0), center_extrema="peak", signal_class="generic")
        s_trough = cycle_by_cycle(
            saw, fs, (6.0, 14.0), center_extrema="trough", signal_class="generic"
        )
        assert s_peak.mean_rise_decay_symmetry == pytest.approx(0.25, abs=0.015)
        assert s_trough.mean_rise_decay_symmetry == pytest.approx(0.25, abs=0.015)


class TestBurstDetectionLowpassAndDrift:
    def test_transient_burst_localized_amidst_noise_and_min_n_cycles(self):
        rng = np.random.default_rng(17)
        fs = 1000.0
        n = 4000
        t = np.arange(n) / fs
        sig = 0.08 * rng.standard_normal(n)
        # Plant clean 10 Hz burst from 1.5 s to 2.5 s (10 cycles)
        env = np.where((t >= 1.5) & (t <= 2.5), 1.0, 0.0)
        sig += 3.0 * env * np.cos(2.0 * np.pi * 10.0 * t)

        res = cycle_by_cycle(
            sig,
            fs,
            (7.0, 13.0),
            lowpass_hz=40.0,
            amp_fraction_threshold=0.5,
            min_n_cycles=3,
            signal_class="lfp",
        )
        assert res.n_burst_cycles >= 6
        burst_centers = res.time_center_ms[res.is_burst]
        assert np.all((burst_centers >= 1450.0) & (burst_centers <= 2550.0))

        # Requiring more contiguous cycles than exist yields zero bursts
        res_strict = cycle_by_cycle(
            sig,
            fs,
            (7.0, 13.0),
            lowpass_hz=40.0,
            amp_fraction_threshold=0.5,
            min_n_cycles=25,
            signal_class="lfp",
        )
        assert res_strict.n_burst_cycles == 0
        assert res_strict.burst_fraction == 0.0
        assert np.isnan(res_strict.mean_period_ms)

    def test_lowpass_suppresses_high_freq_ripple_while_preserving_asymmetry(self):
        fs = 1000.0
        t = np.arange(0, 3000) / fs
        clean = np.cos(2.0 * np.pi * 10.0 * t) + 0.24 * np.cos(4.0 * np.pi * 10.0 * t)
        noisy = clean + 0.15 * np.sin(2.0 * np.pi * 180.0 * t)
        r_raw = cycle_by_cycle(noisy, fs, (6.0, 14.0), signal_class="lfp")
        r_lp = cycle_by_cycle(noisy, fs, (6.0, 14.0), lowpass_hz=60.0, signal_class="lfp")
        assert r_lp.n_burst_cycles > r_raw.n_burst_cycles
        assert r_lp.mean_monotonicity > 0.95
        assert r_lp.mean_peak_trough_symmetry == pytest.approx(0.3683, abs=0.015)

    def test_slow_baseline_drift_robustness(self):
        fs = 1000.0
        t = np.arange(0, 3000) / fs
        osc = np.cos(2.0 * np.pi * 10.0 * t) + 0.24 * np.cos(4.0 * np.pi * 10.0 * t)
        drift = 2.5 * np.sin(2.0 * np.pi * 0.25 * t) + 10.0
        res = cycle_by_cycle(osc + drift, fs, (6.0, 14.0), signal_class="lfp")
        # Half-amplitude flank crossing still recovers sharp-peak asymmetry despite slow drift > osc amp
        assert res.n_cycles >= 20
        assert float(np.nanmedian(res.peak_trough_symmetry)) == pytest.approx(0.3683, abs=0.025)


class TestMultiTrialEdgeCasesAndValidation:
    def test_2d_multi_trial_parity_and_flat_trial_handling(self):
        fs = 1000.0
        t = np.arange(0, 1500) / fs
        x1 = np.cos(2.0 * np.pi * 10.0 * t)
        x2 = np.full_like(x1, 0.3)  # non-dyadic constant trial
        x3 = 2.0 * np.cos(2.0 * np.pi * 12.0 * t)
        res = cycle_by_cycle(np.vstack([x1, x2, x3]), fs, (6.0, 16.0), signal_class="lfp")
        assert res.n_trials == 3
        assert res.n_times == 1500
        assert np.all(res.trial_index != 1)
        assert np.any(res.trial_index == 0)
        assert np.any(res.trial_index == 2)

        r0 = cycle_by_cycle(x1, fs, (6.0, 16.0), signal_class="lfp")
        mask0 = res.trial_index == 0
        assert np.allclose(res.period_ms[mask0], r0.period_ms)
        assert np.allclose(res.volt_amp[mask0], r0.volt_amp)

        # All-flat 2-D input -> 0 cycles, NaN summaries
        flat = cycle_by_cycle(np.full((2, 200), 0.3), fs, (6.0, 16.0), signal_class="generic")
        assert flat.n_cycles == 0
        assert flat.n_burst_cycles == 0
        assert flat.burst_fraction == 0.0
        assert np.isnan(flat.mean_period_ms)
        assert json.loads(json.dumps(flat.to_dict()))["n_cycles"] == 0

    @pytest.mark.parametrize("scale", [1e-200, 1e200])
    def test_extreme_scale_and_dc_offset_invariance(self, scale: float):
        fs = 1000.0
        t = np.arange(0, 1500) / fs
        sig = np.cos(2.0 * np.pi * 10.0 * t) + 0.24 * np.cos(4.0 * np.pi * 10.0 * t)
        r_ref = cycle_by_cycle(sig, fs, (6.0, 14.0), signal_class="generic")
        r_s = cycle_by_cycle(sig * scale, fs, (6.0, 14.0), signal_class="generic")
        assert r_s.n_cycles == r_ref.n_cycles
        assert r_s.n_burst_cycles == r_ref.n_burst_cycles
        assert np.allclose(r_s.rise_decay_symmetry, r_ref.rise_decay_symmetry, rtol=1e-12)
        assert np.allclose(r_s.peak_trough_symmetry, r_ref.peak_trough_symmetry, rtol=1e-12)
        assert np.allclose(r_s.volt_amp, r_ref.volt_amp * scale, rtol=1e-12)

        # Large DC offset invariance
        r_dc = cycle_by_cycle(sig + 1e4, fs, (6.0, 14.0), signal_class="generic")
        assert r_dc.n_cycles == r_ref.n_cycles
        assert np.allclose(r_dc.rise_decay_symmetry, r_ref.rise_decay_symmetry, rtol=1e-9)
        assert np.allclose(r_dc.peak_trough_symmetry, r_ref.peak_trough_symmetry, rtol=1e-9)

        # Actual +-1.5e308 signal keeps dimensionless features exact even when raw volt_amp overflows
        sig_cos = np.cos(2.0 * np.pi * 10.0 * t)
        r_cos_ref = cycle_by_cycle(sig_cos, fs, (6.0, 14.0), signal_class="generic")
        r_big = cycle_by_cycle(sig_cos * 1.5e308, fs, (6.0, 14.0), signal_class="generic")
        assert r_big.n_cycles == r_cos_ref.n_cycles
        assert r_big.n_burst_cycles == r_cos_ref.n_burst_cycles
        assert np.allclose(r_big.rise_decay_symmetry, r_cos_ref.rise_decay_symmetry, rtol=1e-12)
        assert np.allclose(r_big.peak_trough_symmetry, r_cos_ref.peak_trough_symmetry, rtol=1e-12)
        assert np.allclose(r_big.monotonicity, r_cos_ref.monotonicity, rtol=1e-12)
        assert np.allclose(
            r_big.amp_consistency[r_big.is_burst], r_cos_ref.amp_consistency[r_cos_ref.is_burst]
        )

    def test_mixed_scale_2d_trials_no_underflow_and_flank_amp_consistency(self):
        fs = 1000.0
        t = np.arange(0, 1500) / fs
        base = np.cos(2.0 * np.pi * 10.0 * t) + 0.24 * np.cos(4.0 * np.pi * 10.0 * t)
        # Trial 0 at 1e200 and trial 1 at 1e-200 (> 400 decades apart): neither underflows
        mixed = np.vstack([base * 1e200, base * 1e-200])
        res = cycle_by_cycle(mixed, fs, (6.0, 14.0), signal_class="generic")
        m0 = res.trial_index == 0
        m1 = res.trial_index == 1
        assert int(np.sum(m0)) >= 12
        assert int(np.sum(m1)) == int(np.sum(m0))
        assert np.allclose(res.rise_decay_symmetry[m0], res.rise_decay_symmetry[m1], rtol=1e-12)
        assert np.allclose(res.peak_trough_symmetry[m0], res.peak_trough_symmetry[m1], rtol=1e-12)
        assert np.allclose(res.monotonicity[m0], res.monotonicity[m1], rtol=1e-12)
        # Quiet trial cycles rank strictly below loud trial cycles in amp_fraction
        assert float(np.max(res.amp_fraction[m1])) < float(np.min(res.amp_fraction[m0]))
        # Edge cycles of each trial have NaN amp_consistency and period_consistency
        idx0 = np.flatnonzero(m0)
        idx1 = np.flatnonzero(m1)
        assert np.isnan(res.amp_consistency[idx0[0]]) and np.isnan(res.amp_consistency[idx0[-1]])
        assert np.isnan(res.amp_consistency[idx1[0]]) and np.isnan(res.amp_consistency[idx1[-1]])
        assert np.isnan(res.period_consistency[idx0[0]]) and np.isnan(
            res.period_consistency[idx1[-1]]
        )

        # Flank-level amp_consistency rejects mismatched rise/decay step strictly below cycle-level ratio:
        # At t=0.5s peak (+1), prev trough is -1 (rise=2.0) and next trough is -3 (decay=4.0):
        # flank-level ratio = 2.0 / 4.0 = 0.50 (vs cycle-level 2.0 / 3.0 = 0.667).
        stepped = np.cos(2.0 * np.pi * 10.0 * t) + np.where(t >= 0.5, -2.0, 0.0)
        r_step = cycle_by_cycle(stepped, fs, (6.0, 14.0), signal_class="generic")
        mid_cycles = np.flatnonzero((r_step.time_start_ms < 500.0) & (r_step.time_end_ms > 500.0))
        assert mid_cycles.size >= 1
        assert float(np.min(r_step.amp_consistency[mid_cycles])) == pytest.approx(0.5, abs=0.02)

    def test_ramp_dust_suppression_short_cycles_lowpass_volt_and_unstable_filter(self):
        fs = 1000.0
        # 1-ULP dust on a constant yields 0 cycles; Nyquist & 450 Hz out-of-band waves yield 0 bursts
        dust = np.full(1000, 0.3, dtype=np.float64)
        dust[500] = np.nextafter(0.3, 1.0)
        assert cycle_by_cycle(dust, fs, (6.0, 14.0), signal_class="generic").n_cycles == 0

        nyq_alt = np.where(np.arange(1000) % 2 == 0, 1.0, -1.0)
        assert cycle_by_cycle(nyq_alt, fs, (6.0, 14.0), signal_class="generic").n_burst_cycles == 0

        t_oob = np.arange(0, 1000) / fs
        oob = np.cos(2.0 * np.pi * 450.0 * t_oob)
        assert cycle_by_cycle(oob, fs, (6.0, 14.0), signal_class="generic").n_burst_cycles == 0

        # Pure monotonic linear ramp produces 0 bursts and NaN peak_trough_symmetry (inverted flanks)
        ramp = np.linspace(0.0, 1.0, 1000)
        r_ramp = cycle_by_cycle(ramp, fs, (6.0, 14.0), signal_class="generic")
        assert r_ramp.n_burst_cycles == 0
        assert np.all(np.isnan(r_ramp.peak_trough_symmetry))

        # Short trace with only 1-2 complete cycles -> edge NaNs, 0 bursts cleanly
        t_short = np.arange(0, 260) / fs
        r_short = cycle_by_cycle(
            np.cos(2.0 * np.pi * 10.0 * t_short), fs, (6.0, 14.0), signal_class="lfp"
        )
        assert 1 <= r_short.n_cycles <= 2
        assert r_short.n_burst_cycles == 0
        assert np.all(np.isnan(r_short.amp_consistency))

        # volt_peak and volt_trough under lowpass_hz and center_extrema='trough'
        t = np.arange(0, 1500) / fs
        sig = 3.0 * np.cos(2.0 * np.pi * 10.0 * t)
        r_tr = cycle_by_cycle(
            sig, fs, (6.0, 14.0), lowpass_hz=60.0, center_extrema="trough", signal_class="lfp"
        )
        assert float(np.mean(r_tr.volt_peak[r_tr.is_burst])) == pytest.approx(3.0, rel=0.02)
        assert float(np.mean(r_tr.volt_trough[r_tr.is_burst])) == pytest.approx(-3.0, rel=0.02)

        # Numerically unstable ultra-low SOS bandpass raises ValueError cleanly
        with pytest.raises(ValueError, match=r"non-finite|not stable"):
            cycle_by_cycle(
                sig,
                fs=1000.0,
                f_range_hz=(1e-12, 2e-12),
                filter_order=12,
                signal_class="generic",
            )

    def test_dict_access_and_json_serialization(self):
        fs = 1000.0
        t = np.arange(0, 1000) / fs
        sig = np.cos(2.0 * np.pi * 10.0 * t)
        res = cycle_by_cycle(sig, fs, (6.0, 14.0), signal_class="lfp")
        assert res["n_cycles"] == res.n_cycles
        assert res.params["f_range_hz"] == [6.0, 14.0]
        assert res.params["signal_class"] == "lfp"
        payload = json.dumps(res.to_dict())
        assert '"center_extrema": "peak"' in payload
        assert hasattr(jnwb, "cycle_by_cycle")
        assert hasattr(jnwb, "CycleByCycleResult")

    @pytest.mark.parametrize(
        "bad_data",
        [
            "bad",
            {"a": [1, 2]},
            _FakeDF(),
            np.ma.masked_array(np.ones(100), mask=[True] + [False] * 99),
            np.ones(100, dtype=bool),
            np.ones(100, dtype=np.complex128),
            np.zeros((2, 2, 100)),
            np.zeros(10),
            np.array([1.0] * 99 + [np.nan]),
            np.array([1.0] * 99 + [np.inf]),
        ],
    )
    def test_invalid_data_rejected(self, bad_data):
        with pytest.raises(ValueError):
            cycle_by_cycle(bad_data, 1000.0, (6.0, 14.0), signal_class="generic")

    def test_invalid_parameters_rejected(self):
        x = np.cos(2.0 * np.pi * 10.0 * np.arange(1000) / 1000.0)
        with pytest.raises(ValueError):
            cycle_by_cycle(x, 0.0, (6.0, 14.0), signal_class="lfp")
        with pytest.raises(ValueError):
            cycle_by_cycle(x, 1e-308, (1e-310, 2e-310), signal_class="lfp")
        with pytest.raises(ValueError):
            cycle_by_cycle(x, 1000.0, {6.0, 14.0}, signal_class="lfp")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            cycle_by_cycle(x, True, (6.0, 14.0), signal_class="lfp")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            cycle_by_cycle(x, 1000.0, (14.0, 6.0), signal_class="lfp")
        with pytest.raises(ValueError):
            cycle_by_cycle(x, 1000.0, (6.0, 500.0), signal_class="lfp")
        with pytest.raises(ValueError):
            cycle_by_cycle(x, 1000.0, (6.0, 14.0), lowpass_hz=12.0, signal_class="lfp")
        with pytest.raises(ValueError):
            cycle_by_cycle(x, 1000.0, (6.0, 14.0), lowpass_hz=500.0, signal_class="lfp")
        with pytest.raises(ValueError):
            cycle_by_cycle(x, 1000.0, (6.0, 14.0), filter_order=0, signal_class="lfp")
        with pytest.raises(ValueError):
            cycle_by_cycle(x, 1000.0, (6.0, 14.0), filter_order=15, signal_class="lfp")
        with pytest.raises(ValueError):
            cycle_by_cycle(x[:20], 1000.0, (6.0, 14.0), filter_order=4, signal_class="lfp")
        with pytest.raises(ValueError):
            cycle_by_cycle(x, 1000.0, (6.0, 14.0), center_extrema="bogus", signal_class="lfp")
        with pytest.raises(ValueError):
            cycle_by_cycle(x, 1000.0, (6.0, 14.0), amp_fraction_threshold=1.5, signal_class="lfp")
        with pytest.raises(ValueError):
            cycle_by_cycle(
                x, 1000.0, (6.0, 14.0), amp_consistency_threshold=-0.1, signal_class="lfp"
            )
        with pytest.raises(ValueError):
            cycle_by_cycle(
                x, 1000.0, (6.0, 14.0), period_consistency_threshold=1.2, signal_class="lfp"
            )
        with pytest.raises(ValueError):
            cycle_by_cycle(x, 1000.0, (6.0, 14.0), monotonicity_threshold=1.1, signal_class="lfp")
        with pytest.raises(ValueError):
            cycle_by_cycle(x, 1000.0, (6.0, 14.0), min_n_cycles=0, signal_class="lfp")
        with pytest.raises(ValueError):
            cycle_by_cycle(x, 1000.0, (6.0, 14.0), signal_class="bogus")
