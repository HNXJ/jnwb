"""Tests for 32-02: axis validation, notch_harmonics fast path, and compute_psd copy guard."""
from __future__ import annotations

import numpy as np
import pytest
from scipy import signal

import jnwb


class TestAxisValidationV032:
    """Reject bool/float/non-int and out-of-range axes with ValueError."""

    @pytest.mark.parametrize("bad_axis", [True, False, 1.0, 0.0, "1", 5, -3])
    def test_notch_harmonics_rejects_invalid_axis_without_mask(self, bad_axis):
        data = np.random.default_rng(0).standard_normal((3, 500))
        with pytest.raises(ValueError, match="axis"):
            jnwb.notch_harmonics(data, 1000.0, line_freq_hz=60.0, axis=bad_axis)

    @pytest.mark.parametrize("bad_axis", [True, False, 1.0, 0.0, "0", 2, -3])
    def test_compute_psd_rejects_invalid_axis(self, bad_axis):
        data = np.random.default_rng(0).standard_normal((100, 3))
        with pytest.raises(ValueError, match="axis"):
            jnwb.compute_psd(data, 100.0, axis=bad_axis)

    @pytest.mark.parametrize("bad_axis", [True, False, 1.0, -1.0, "1", 2, -3])
    def test_compute_multitaper_psd_rejects_invalid_axis(self, bad_axis):
        data = np.random.default_rng(0).standard_normal((3, 100))
        with pytest.raises(ValueError, match="axis"):
            jnwb.compute_multitaper_psd(data, 100.0, axis=bad_axis)


class TestNotchHarmonicsAndPsdParityV032:
    """Exact numerical parity with sequential SOS oracle and copy-free compute_psd."""

    @pytest.mark.parametrize("zero_phase", [True, False])
    def test_notch_harmonics_matches_scipy_sos_oracle_and_attenuates_harmonics(self, zero_phase):
        rng = np.random.default_rng(7)
        fs = 1000.0
        t = np.arange(2000) / fs
        sig = (
            rng.standard_normal((4, 2000))
            + 3.0 * np.sin(2 * np.pi * 60.0 * t)
            + 1.5 * np.sin(2 * np.pi * 120.0 * t)
        )
        out = jnwb.notch_harmonics(
            sig, fs, line_freq_hz=60.0, n_harmonics=3, q=30.0, zero_phase=zero_phase, axis=-1
        )
        ref = sig.astype(float, copy=True)
        for k in range(1, 4):
            sos = signal.tf2sos(*signal.iirnotch(k * 60.0, 30.0, fs=fs))
            ref = signal.sosfiltfilt(sos, ref, axis=-1) if zero_phase else signal.sosfilt(sos, ref, axis=-1)
        np.testing.assert_allclose(out, ref, rtol=1e-12, atol=1e-12)

        # Verify line harmonics attenuated
        f, p_in = jnwb.compute_psd(sig[0], fs, nperseg=1000)
        _, p_out = jnwb.compute_psd(out[0], fs, nperseg=1000)
        for f_line in (60.0, 120.0):
            idx = int(np.argmin(np.abs(f - f_line)))
            assert p_out[idx] < p_in[idx] * 0.01

    def test_compute_psd_skips_where_copy_when_no_constant_trace(self, monkeypatch):
        from jnwb.spectral import _psd

        data = np.random.default_rng(1).standard_normal((500, 4))
        where_calls = 0
        orig_where = np.where

        def _count_where(*args, **kwargs):
            nonlocal where_calls
            where_calls += 1
            return orig_where(*args, **kwargs)

        monkeypatch.setattr(_psd.np, "where", _count_where)
        f1, p1 = jnwb.compute_psd(data, 500.0, axis=0)
        assert where_calls == 0

        data[:, 2] = 3.0
        f2, p2 = jnwb.compute_psd(data, 500.0, axis=0)
        assert where_calls == 1
        assert np.all(p2[:, 2] == 0.0)
        np.testing.assert_array_equal(f1, f2)
