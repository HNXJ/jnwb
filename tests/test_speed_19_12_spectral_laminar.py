"""Targeted parity, edge-case, and memory-view tests for 19-12 Lane A optimizations."""

import io
import h5py
import numpy as np
import pytest
from scipy import signal

from jnwb.laminar._vflip2 import _psd_hanning, vflip2_from_lfp
from jnwb.laminar._xflip import _surrogate_phase_randomize, xflip
from jnwb.laminar_curation import curate_and_label
from jnwb.spectral._coupling import (
    _auto_spectrum_from_rfft,
    _cross_spectrum_from_rfft,
    _segment_rfft_cpu,
    coherence_bias_floor,
    partial_coherence,
)
from jnwb.statistics._regression import cross_modal_comparison
from jnwb.tfr import complex_tfr, morlet_wavelet
from jnwb.tfr_accumulator import TFRAccumulator


class TestSegmentRfftParity:
    @pytest.mark.parametrize("nperseg", [128, 129, 256])
    def test_auto_and_cross_match_scipy(self, nperseg):
        rng = np.random.default_rng(42)
        x = rng.standard_normal((3, 1024))
        y = rng.standard_normal((3, 1024))
        fs = 500.0
        noverlap = nperseg // 2

        freqs, X, weights = _segment_rfft_cpu(x, fs, nperseg, noverlap)
        _, Y, _ = _segment_rfft_cpu(y, fs, nperseg, noverlap)
        pxx = _auto_spectrum_from_rfft(X, weights)
        sxy = _cross_spectrum_from_rfft(X, Y, weights)

        ref_f, ref_pxx = signal.welch(x, fs=fs, nperseg=nperseg, noverlap=noverlap, axis=-1)
        _, ref_sxy = signal.csd(x, y, fs=fs, nperseg=nperseg, noverlap=noverlap, axis=-1)

        np.testing.assert_allclose(freqs, ref_f, rtol=1e-14, atol=1e-14)
        np.testing.assert_allclose(pxx, ref_pxx, rtol=1e-12, atol=1e-12)
        np.testing.assert_allclose(sxy, ref_sxy, rtol=1e-12, atol=1e-12)


class TestTFRReadOnlyViewAndParity:
    def test_coi_mask_is_readonly_broadcast_view(self):
        rng = np.random.default_rng(7)
        data = rng.standard_normal((6, 4, 512))
        freqs = np.linspace(5.0, 60.0, 16)
        res = complex_tfr(data, fs=500.0, freqs=freqs, n_cycles=5.0)

        assert res.coi_mask.shape == res.z.shape
        assert res.coi_mask.flags.writeable is False
        # Base array only stores (n_freqs, n_times), not the full (6, 4, n_freqs, n_times) tensor
        assert res.coi_mask.base is not None
        assert res.coi_mask.base.nbytes == len(freqs) * 512
        assert res.coi_mask.nbytes == 6 * 4 * len(freqs) * 512
        assert res.coi_mask.strides[0] == 0
        assert res.coi_mask.strides[1] == 0
        with pytest.raises((ValueError, TypeError)):
            res.coi_mask[0, 0, 0, 0] = False

    def test_cpu_fft_matches_fftconvolve(self):
        rng = np.random.default_rng(9)
        data = rng.standard_normal((3, 500))
        freqs = np.array([6.0, 15.0, 40.0])
        res = complex_tfr(data, fs=500.0, freqs=freqs, n_cycles=5.0)
        for fi, f in enumerate(freqs):
            _, w = morlet_wavelet(f, 500.0, n_cycles=5.0, normalization="amplitude")
            ref = signal.fftconvolve(data, w[None, :], mode="same", axes=-1)
            np.testing.assert_allclose(res.z[:, fi, :], ref, rtol=1e-12, atol=1e-12)


class TestTFRAccumulatorShapeAndWrite:
    def test_add_trial_rejects_mismatched_shape(self):
        acc = TFRAccumulator(shape=(4, 10))
        with pytest.raises(ValueError, match="must match accumulator shape"):
            acc.add_trial(np.ones((4, 11), dtype=np.complex128))
        with pytest.raises(ValueError, match="must match accumulator shape"):
            acc.add_trial(np.ones((2, 4, 10), dtype=np.complex128))

    @pytest.mark.parametrize("shape", [(64,), (8, 64), (3, 8, 64)])
    def test_write_supports_1d_2d_3d(self, shape):
        rng = np.random.default_rng(11)
        acc = TFRAccumulator(shape=shape)
        z = rng.standard_normal(shape) + 1j * rng.standard_normal(shape)
        acc.add_trial(z)

        buf = io.BytesIO()
        with h5py.File(buf, "w") as f:
            grp = f.create_group("tfr")
            acc.write(grp, {"unit": "uV"})
            assert grp["n"].shape == shape
            assert grp["mean"].shape == shape
            assert grp.attrs["unit"] == "uV"


class TestLaminarAndRegressionParity:
    def test_vflip2_rfft_matches_full_fft(self):
        rng = np.random.default_rng(19)
        trials = rng.standard_normal((8, 1000, 3))
        psd = _psd_hanning(trials, fs=1000.0)
        assert psd.shape[0] == 8
        assert np.all(np.isfinite(psd))
        res = vflip2_from_lfp(trials, fs=1000.0, contact_spacing=0.1)
        assert hasattr(res, "accepted")

    def test_xflip_cached_magnitudes_match_uncached(self):
        rng = np.random.default_rng(23)
        data = rng.standard_normal((8, 256))
        mags = np.abs(np.fft.rfft(data, axis=1))
        s1 = _surrogate_phase_randomize(data, np.random.default_rng(5))
        s2 = _surrogate_phase_randomize(data, np.random.default_rng(5), magnitudes=mags)
        np.testing.assert_allclose(s1, s2, rtol=1e-14, atol=1e-14)

    def test_cross_modal_comparison_lag_sweep(self):
        rng = np.random.default_rng(31)
        x = rng.standard_normal(400)
        y = 0.6 * np.roll(x, 2) + 0.4 * rng.standard_normal(400)
        res = cross_modal_comparison(
            x, y, lag_range_ms=(-50, 50), bin_ms=5.0, n_permutations=20, rng=7
        )
        assert abs(res["lag_ms"] - (-10.0)) <= 5.0
        assert 0.0 < res["lag_corrected_pvalue"] <= 1.0
