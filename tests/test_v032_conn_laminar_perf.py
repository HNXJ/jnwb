"""Tests for 32-12: connectivity/laminar vectorization, caching, and complexity parity."""
from __future__ import annotations

import numpy as np
from scipy import signal

from jnwb.connectivity._granger import _welch_cross_spectrum, welch_segment_count
from jnwb.laminar._vflip import _relative_power
from jnwb.laminar._xflip import _compute_contrast


def test_welch_cross_spectrum_vectorized_matches_per_trial_reference():
    rng = np.random.default_rng(11)
    x = rng.standard_normal((12, 600))
    y = 0.5 * np.roll(x, 3, axis=1) + rng.standard_normal((12, 600))
    fs, nperseg, noverlap = 500.0, 128, 64
    freqs, S, n_seg = _welch_cross_spectrum(x, y, fs, nperseg, noverlap)

    acc = np.zeros((len(freqs), 2, 2), dtype=complex)
    for tr in range(x.shape[0]):
        _, pxx = signal.welch(x[tr], fs=fs, nperseg=nperseg, noverlap=noverlap)
        _, pyy = signal.welch(y[tr], fs=fs, nperseg=nperseg, noverlap=noverlap)
        _, pxy = signal.csd(x[tr], y[tr], fs=fs, nperseg=nperseg, noverlap=noverlap)
        acc[:, 0, 0] += pxx
        acc[:, 1, 1] += pyy
        acc[:, 0, 1] += np.conj(pxy)
        acc[:, 1, 0] += pxy
    weight = np.full(len(freqs), 0.5)
    weight[0] = 1.0
    weight[-1] = 1.0
    ref = fs * weight[:, None, None] * (acc / x.shape[0])
    np.testing.assert_allclose(S, ref, rtol=1e-12, atol=1e-12)
    assert n_seg == x.shape[0] * welch_segment_count(x.shape[1], nperseg, noverlap)


def test_relative_power_vectorized_interp_matches_per_freq_np_interp():
    rng = np.random.default_rng(12)
    n_ch, n_freqs = 16, 40
    psd = np.abs(rng.standard_normal((n_ch, n_freqs))) + 0.5
    bad = np.zeros(n_ch, dtype=bool)
    bad[[0, 4, 5, 15]] = True
    out = _relative_power(psd, bad, int(bad.sum()), n_ch, n_freqs)

    ref = psd.copy()
    valid = np.where(~bad)[0]
    for f_idx in range(n_freqs):
        ref[:, f_idx] = np.interp(np.arange(n_ch), valid, ref[valid, f_idx])
    ref = ref / float(np.max(np.abs(ref)))
    col_min = np.min(ref, axis=0, keepdims=True)
    col_span = np.max(ref, axis=0, keepdims=True) - col_min
    ref = np.where(col_span > 0, (ref - col_min) / np.where(col_span > 0, col_span, 1.0), 0.0)
    np.testing.assert_allclose(out, ref, rtol=1e-12, atol=1e-12)


def test_compute_contrast_constant_vs_block():
    rng = np.random.default_rng(13)
    a = rng.standard_normal((10, 50))
    corr = np.corrcoef(a)
    labels = np.array([0] * 5 + [1] * 5)
    q = _compute_contrast(corr, labels)
    assert np.isfinite(q) and -2.0 <= q <= 2.0


def test_cross_modal_constant_tfr_window_not_inflated():
    from jnwb.statistics._regression import _build_lag_unit_matrix, _max_abs_r_batch

    x = np.full(12, 0.1, dtype=float)
    x_mat, y_starts, y_stops, valid_lag = _build_lag_unit_matrix(x, [-1, 0, 1], len(x))
    assert not np.any(valid_lag)
    y_batch = np.ones((2, len(x)), dtype=float)
    res = _max_abs_r_batch(x_mat, y_starts, y_stops, valid_lag, y_batch)
    np.testing.assert_array_equal(res, 0.0)
