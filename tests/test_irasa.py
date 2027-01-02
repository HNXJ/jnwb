"""Tests for jnwb.irasa and IRASAResult (Wen & Liu, 2016)."""

from __future__ import annotations

import json
import warnings

import numpy as np
import pytest

import jnwb
from jnwb import IRASAResult, irasa


def _sim_power_law(n_times: int, fs: float, beta: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    white = rng.normal(size=n_times)
    spec = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n_times, d=1.0 / fs)
    scale = np.zeros_like(freqs)
    pos = freqs > 0.0
    scale[pos] = freqs[pos] ** (-beta / 2.0)
    out = np.fft.irfft(spec * scale, n=n_times)
    return out / np.std(out)


class TestAnalyticalOracles:
    @pytest.mark.parametrize("beta", [0.0, 1.0, 2.0])
    def test_pure_power_law_recovers_exponent_and_flat_oscillatory(self, beta: float) -> None:
        fs = 500.0
        n_times = 16000
        x = _sim_power_law(n_times, fs=fs, beta=beta, seed=100 + int(beta * 10))
        res = irasa(x, fs=fs, freq_range_hz=(2.0, 100.0), nperseg=1000, signal_class="generic")

        assert isinstance(res, IRASAResult)
        assert abs(res.aperiodic_exponent - beta) < 0.15
        if beta >= 1.0:
            assert res.aperiodic_r2 > 0.95
        np.testing.assert_allclose(res.mixed, res.fractal + res.oscillatory, rtol=1e-12, atol=1e-15)
        rel_osc = float(np.median(np.abs(res.oscillatory)) / np.median(res.mixed))
        assert rel_osc < 0.25

    def test_fractal_plus_narrowband_peaks_separated_cleanly(self) -> None:
        fs = 500.0
        n_times = 16000
        t = np.arange(n_times, dtype=np.float64) / fs
        pink = _sim_power_law(n_times, fs=fs, beta=1.0, seed=42)
        osc = 0.8 * np.cos(2.0 * np.pi * 20.0 * t + 0.3) + 0.6 * np.cos(2.0 * np.pi * 45.0 * t + 1.1)
        x = pink + osc

        res_pure = irasa(pink, fs=fs, freq_range_hz=(2.0, 100.0), nperseg=1000, signal_class="generic")
        res = irasa(x, fs=fs, freq_range_hz=(2.0, 100.0), nperseg=1000, signal_class="generic")

        # Exact additive identity.
        np.testing.assert_allclose(res.mixed, res.fractal + res.oscillatory, rtol=1e-12, atol=1e-15)
        # Exponent stays close to planted beta=1.0 despite strong peaks at 20 and 45 Hz.
        assert abs(res.aperiodic_exponent - 1.0) < 0.15
        assert abs(res.aperiodic_exponent - res_pure.aperiodic_exponent) < 0.15

        # Oscillatory spectrum peaks at 20 and 45 Hz and stays near zero off-peak.
        i20 = int(np.argmin(np.abs(res.freqs_hz - 20.0)))
        i45 = int(np.argmin(np.abs(res.freqs_hz - 45.0)))
        off = (np.abs(res.freqs_hz - 20.0) > 4.0) & (np.abs(res.freqs_hz - 45.0) > 4.0)
        assert res.oscillatory[i20] > 10.0 * float(np.median(np.abs(res.oscillatory[off])))
        assert res.oscillatory[i45] > 10.0 * float(np.median(np.abs(res.oscillatory[off])))

    def test_pure_sinusoid_isolates_oscillatory_component(self) -> None:
        fs = 256.0
        n_times = 4096
        t = np.arange(n_times, dtype=np.float64) / fs
        x = np.cos(2.0 * np.pi * 24.0 * t)
        res = irasa(x, fs=fs, freq_range_hz=(2.0, 60.0), nperseg=512, signal_class="generic")
        i24 = int(np.argmin(np.abs(res.freqs_hz - 24.0)))
        assert res.oscillatory[i24] > 0.9 * res.mixed[i24]
        assert res.fractal[i24] < 0.1 * res.mixed[i24]


class TestInvariantsAndEdgeCases:
    def test_2d_multichannel_and_mixed_scale_parity(self) -> None:
        fs = 256.0
        n_times = 4096
        c0 = _sim_power_law(n_times, fs=fs, beta=1.0, seed=1)
        c1 = _sim_power_law(n_times, fs=fs, beta=2.0, seed=2)
        c2 = np.full(n_times, 0.3, dtype=np.float64)
        stacked = np.vstack([c0 * 1e200, c1 * 1e-200, c2])

        r_2d = irasa(stacked, fs=fs, freq_range_hz=(2.0, 60.0), nperseg=512, signal_class="generic")
        r_0 = irasa(c0, fs=fs, freq_range_hz=(2.0, 60.0), nperseg=512, signal_class="generic")
        r_1 = irasa(c1, fs=fs, freq_range_hz=(2.0, 60.0), nperseg=512, signal_class="generic")

        assert r_2d.mixed.shape == (3, r_2d.n_freqs)
        assert list(r_2d.flat_mask) == [False, False, True]
        assert np.isclose(r_2d.aperiodic_exponent[0], r_0.aperiodic_exponent, rtol=1e-12)
        assert np.isclose(r_2d.aperiodic_exponent[1], r_1.aperiodic_exponent, rtol=1e-12)
        assert np.isnan(r_2d.aperiodic_exponent[2])
        assert np.isnan(r_2d.aperiodic_offset[2])
        assert np.isnan(r_2d.aperiodic_r2[2])
        assert np.all(r_2d.mixed[2] == 0.0)
        assert np.all(r_2d.fractal[2] == 0.0)
        assert np.all(r_2d.oscillatory[2] == 0.0)

    @pytest.mark.parametrize("scale", [1e-200, 1e200, 1.5e308, -1.5e308])
    def test_extreme_scale_safety_without_warnings(self, scale: float) -> None:
        fs = 256.0
        n_times = 4096
        base = _sim_power_law(n_times, fs=fs, beta=1.0, seed=7)
        base = base / np.max(np.abs(base))
        ref = irasa(base, fs=fs, freq_range_hz=(2.0, 60.0), nperseg=512, signal_class="generic")

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            scaled = irasa(base * scale, fs=fs, freq_range_hz=(2.0, 60.0), nperseg=512, signal_class="generic")
        runtime = [w for w in caught if issubclass(w.category, RuntimeWarning)]
        assert not runtime, f"unexpected RuntimeWarning at scale={scale}: {[str(w.message) for w in runtime]}"

        assert np.isclose(scaled.aperiodic_exponent, ref.aperiodic_exponent, rtol=1e-11, atol=1e-12)
        assert np.isclose(scaled.aperiodic_r2, ref.aperiodic_r2, rtol=1e-11, atol=1e-12)
        expected_offset = ref.aperiodic_offset + 2.0 * np.log10(abs(scale))
        assert np.isclose(scaled.aperiodic_offset, expected_offset, rtol=1e-10, atol=1e-10)
        assert not np.any(np.isnan(scaled.mixed))
        assert not np.any(np.isnan(scaled.fractal))
        assert not np.any(np.isnan(scaled.oscillatory))

    @pytest.mark.parametrize("arr", [np.zeros(256), np.full(256, 0.3)])
    def test_flat_and_constant_traces(self, arr: np.ndarray) -> None:
        res = irasa(arr, fs=128.0, nperseg=64, signal_class="generic")
        assert bool(res.flat_mask[0]) is True
        assert np.all(res.mixed == 0.0)
        assert np.all(res.fractal == 0.0)
        assert np.all(res.oscillatory == 0.0)
        assert np.isnan(res.aperiodic_exponent)
        assert np.isnan(res.aperiodic_offset)
        assert np.isnan(res.aperiodic_r2)

    def test_fit_aperiodic_false_custom_hset_mapping_and_json_roundtrip(self) -> None:
        x = _sim_power_law(2048, fs=256.0, beta=1.2, seed=9)
        res = irasa(
            x,
            fs=256.0,
            hset=(1.2, 1.4, 1.6),
            nperseg=256,
            noverlap=128,
            fit_aperiodic=False,
            signal_class="generic",
        )
        assert res.aperiodic_exponent is None
        assert res.aperiodic_offset is None
        assert res.aperiodic_r2 is None
        assert res["n_freqs"] == res.freqs_hz.size
        decoded = json.loads(json.dumps(res.to_dict()))
        assert decoded["n_channels"] == 1
        assert decoded["aperiodic_exponent"] is None
        assert jnwb.irasa is irasa
        assert jnwb.IRASAResult is IRASAResult

    def test_single_bin_boundary_welch_parity_and_fit_json_roundtrip(self) -> None:
        from scipy.signal import resample_poly, welch

        fs = 256.0
        n_times = 1024
        x = _sim_power_law(n_times, fs=fs, beta=1.3, seed=21)
        # Single-frequency bin with fit_aperiodic=True returns NaN fit scalars without warning.
        r_one = irasa(x, fs=fs, nperseg=256, freq_range_hz=(9.5, 10.5), fit_aperiodic=True, signal_class="generic")
        assert r_one.n_freqs == 1
        assert np.isnan(r_one.aperiodic_exponent)
        assert np.isnan(r_one.aperiodic_offset)
        assert np.isnan(r_one.aperiodic_r2)

        # 2-D single-bin check.
        r_one_2d = irasa(
            np.vstack([x, x]), fs=fs, nperseg=256, freq_range_hz=(9.5, 10.5), fit_aperiodic=True, signal_class="generic"
        )
        assert np.all(np.isnan(r_one_2d.aperiodic_exponent))

        # Exact min_down_len parity with scipy.signal.resample_poly and nperseg == min_down_len.
        r_full = irasa(x, fs=fs, hset=(1.3, 1.7), nperseg=None, signal_class="generic")
        for p, q in r_full.params["hset_rationals"]:
            actual_len = resample_poly(np.zeros(n_times), q, p).shape[-1]
            assert actual_len >= r_full.params["min_down_len"]
        min_expected = min(resample_poly(np.zeros(n_times), q, p).shape[-1] for p, q in r_full.params["hset_rationals"])
        assert r_full.params["min_down_len"] == min_expected

        # Exact mixed PSD parity against scipy.signal.welch and boundary acceptance at nyquist_eff.
        nyq_eff = fs / (2.0 * 1.5)
        r_bnd = irasa(x, fs=fs, hset=(1.5,), nperseg=256, freq_range_hz=(1.0, nyq_eff), signal_class="generic")
        f_w, p_w = welch(x - np.mean(x), fs=fs, window="hann", nperseg=256, noverlap=128, nfft=256, detrend="constant", scaling="density")
        keep = (f_w >= 1.0 - 1e-12 * fs) & (f_w <= nyq_eff + 1e-12 * fs) & (f_w > 0.0)
        np.testing.assert_allclose(r_bnd.mixed, p_w[keep], rtol=1e-12, atol=1e-15)
        encoded = json.loads(json.dumps(r_bnd.to_dict()))
        assert np.isfinite(encoded["aperiodic_exponent"])
        assert np.isfinite(encoded["aperiodic_offset"])

        # Just above nyquist_eff must raise.
        with pytest.raises(ValueError, match="alias-free"):
            irasa(x, fs=fs, hset=(1.5,), nperseg=256, freq_range_hz=(1.0, nyq_eff + 1.0), signal_class="generic")


class TestInvalidInputs:
    def test_invalid_inputs_raise(self) -> None:
        valid = np.random.default_rng(0).normal(size=512)
        with pytest.raises(ValueError, match="boolean"):
            irasa(np.zeros(512, dtype=bool), fs=256.0, signal_class="generic")
        with pytest.raises(ValueError, match="real numeric"):
            irasa(valid + 1j * valid, fs=256.0, signal_class="generic")
        with pytest.raises(ValueError, match="masked"):
            irasa(np.ma.array(valid), fs=256.0, signal_class="generic")
        bad_nan = valid.copy()
        bad_nan[3] = np.nan
        with pytest.raises(ValueError, match="non-finite"):
            irasa(bad_nan, fs=256.0, signal_class="generic")
        with pytest.raises(ValueError, match="1-D.*2-D"):
            irasa(np.zeros((2, 2, 64)), fs=256.0, signal_class="generic")
        with pytest.raises(ValueError, match="at least 16"):
            irasa(np.zeros(15), fs=256.0, signal_class="generic")
        with pytest.raises(ValueError, match="fs"):
            irasa(valid, fs=0.0, signal_class="generic")
        with pytest.raises(ValueError, match="strictly > 1.0"):
            irasa(valid, fs=256.0, hset=(1.0, 1.5), signal_class="generic")
        with pytest.raises(ValueError, match="non-empty"):
            irasa(valid, fs=256.0, hset=(), signal_class="generic")
        with pytest.raises(ValueError, match="duplicate"):
            irasa(valid, fs=256.0, hset=(1.5, 1.5), signal_class="generic")
        with pytest.raises(ValueError, match="boolean"):
            irasa(valid, fs=256.0, hset=(True, 1.5), signal_class="generic")
        with pytest.raises(ValueError, match="non-finite"):
            irasa(valid, fs=256.0, hset=(np.nan, 1.5), signal_class="generic")
        with pytest.raises(ValueError, match="alias-free"):
            irasa(valid, fs=256.0, hset=(1.2, 2.0), freq_range_hz=(2.0, 100.0), signal_class="generic")
        with pytest.raises(ValueError, match="nperseg"):
            irasa(valid, fs=256.0, hset=(2.0,), nperseg=400, signal_class="generic")
        with pytest.raises(ValueError, match="noverlap"):
            irasa(valid, fs=256.0, nperseg=64, noverlap=64, signal_class="generic")
        with pytest.raises(ValueError, match="fit_aperiodic"):
            irasa(valid, fs=256.0, fit_aperiodic=1, signal_class="generic")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="at least 1 channel"):
            irasa(np.zeros((0, 100)), fs=256.0, signal_class="generic")
        with pytest.raises(ValueError, match="masked"):
            irasa(valid, fs=256.0, hset=np.ma.array([1.2, 1.5]), signal_class="generic")
        with pytest.raises(ValueError, match="invalid ratio"):
            irasa(valid, fs=256.0, hset=(1.001,), signal_class="generic")
        with pytest.raises(ValueError, match="duplicate"):
            irasa(valid, fs=256.0, hset=(1.5, 1.501), signal_class="generic")
        with pytest.raises(ValueError, match="overly large numerator"):
            irasa(np.zeros(20000), fs=256.0, hset=(1500.0,), signal_class="generic")
        with pytest.raises(ValueError, match="2-tuple"):
            irasa(valid, fs=256.0, freq_range_hz={10.0: 20.0, 30.0: 40.0}, signal_class="generic")
        with pytest.raises(ValueError, match="2-tuple"):
            irasa(valid, fs=256.0, freq_range_hz={10.0, 20.0}, signal_class="generic")
        with pytest.raises(ValueError):
            irasa(valid, fs=256.0, signal_class="not_a_class")
