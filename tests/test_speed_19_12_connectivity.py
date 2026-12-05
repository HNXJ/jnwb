"""Parity and edge-case tests for 19-12 Lane B connectivity optimizations."""
from __future__ import annotations

import inspect
import numpy as np
import pytest

import jnwb
from jnwb.connectivity import (
    bin_spikes,
    granger,
    granger_spectral,
    granger_time_reversed,
    phase_slope_index,
    spike_mutual_information,
    transfer_entropy,
)
from jnwb.connectivity import _granger as granger_mod
from jnwb.connectivity import _information as info_mod
from jnwb.connectivity import _psi as psi_mod


def test_granger_spectral_geweke_vectorized_parity():
    rng = np.random.default_rng(7)
    x = rng.standard_normal((8, 250))
    y = rng.standard_normal((8, 250))
    y[:, 1:] += 0.5 * x[:, :-1]

    res = granger_spectral(
        x, y, fs=500.0, order=2, n_freqs=64, n_surrogates=5,
        bands="canonical", signal_class="lfp", seed=11,
    )
    a, sigma, _ = granger_mod._fit_var_matrix(
        [granger_mod._detrend_trials(x, "zscore"), granger_mod._detrend_trials(y, "zscore")],
        2,
    )
    freqs = res.spectrum["freqs"]
    yx_ref, xy_ref = granger_mod._spectral_gc_from_var(a, sigma, freqs, 500.0)
    np.testing.assert_allclose(res.spectrum["gc_x_to_y"], xy_ref, rtol=1e-12, atol=1e-15)
    np.testing.assert_allclose(res.spectrum["gc_y_to_x"], yx_ref, rtol=1e-12, atol=1e-15)


def test_granger_with_conditioning_and_surrogates():
    rng = np.random.default_rng(19)
    z = rng.standard_normal((10, 200))
    x = 0.6 * z + rng.standard_normal((10, 200))
    y = 0.5 * z + rng.standard_normal((10, 200))
    y[:, 1:] += 0.4 * x[:, :-1]

    res = granger(
        x, y, order=2, Z=z, n_surrogates=8, signal_class="lfp", seed=3,
    )
    assert np.isfinite(res.x_to_y)
    assert np.isfinite(res.y_to_x)
    assert 0.0 < res.p_x_to_y <= 1.0
    assert 0.0 < res.p_net <= 1.0


def test_net_surrogate_p_skips_adf_and_ljung_box(monkeypatch):
    rng = np.random.default_rng(23)
    x = rng.standard_normal((6, 150))
    y = rng.standard_normal((6, 150))
    y[:, 1:] += 0.5 * x[:, :-1]

    def _forbid(*args, **kwargs):
        raise AssertionError("ADF/Ljung-Box must not run inside _net_surrogate_p")

    monkeypatch.setattr(granger_mod, "_series_diagnostics", _forbid)
    p = granger_mod._net_surrogate_p(
        x, y, order=2, n_surrogates=5,
        surrogate_rng=np.random.default_rng(0),
        detrend="zscore", signal_class="lfp",
    )
    assert 0.0 < p <= 1.0
    monkeypatch.undo()

    # Also verify granger_time_reversed matches
    res = granger_time_reversed(x, y, order=2, n_surrogates=5, signal_class="lfp", seed=0)
    assert np.isclose(p, res.diagnostics["p_net_forward"], rtol=1e-12, atol=1e-15)


def test_discrete_mi_vectorized_parity():
    rng = np.random.default_rng(31)
    x = rng.integers(0, 12, size=500)
    y = (x + rng.integers(0, 3, size=500)) % 10

    # Reference scalar double loop
    _, xi = np.unique(x, return_inverse=True)
    _, yi = np.unique(y, return_inverse=True)
    joint = np.zeros((xi.max() + 1, yi.max() + 1), dtype=float)
    np.add.at(joint, (xi, yi), 1.0)
    p_xy = joint / len(x)
    p_x = p_xy.sum(axis=1)
    p_y = p_xy.sum(axis=0)
    mi_ref = sum(
        p_xy[i, j] * np.log2(p_xy[i, j] / (p_x[i] * p_y[j]))
        for i in range(p_xy.shape[0])
        for j in range(p_xy.shape[1])
        if p_xy[i, j] > 0
    )
    mi_fast = info_mod._discrete_mi_from_labels(x, y)
    np.testing.assert_allclose(mi_fast, mi_ref, rtol=1e-14, atol=0.0)
    assert info_mod._discrete_mi_from_labels(np.array([]), np.array([])) == 0.0

    st1 = np.sort(rng.uniform(0.0, 5.0, size=300))
    st2 = np.sort(rng.uniform(0.0, 5.0, size=300))
    assert np.isfinite(spike_mutual_information(st1, st2, time_window_s=(0.0, 5.0), bin_size_ms=10.0))


def test_psi_welch_segments_empty_bands_and_signature():
    rng = np.random.default_rng(41)
    a = rng.standard_normal((4, 103))
    segs = psi_mod._welch_segments(a, nperseg=20, noverlap=7)
    # Reference loop
    ref = []
    for tr in range(a.shape[0]):
        for start in range(0, a.shape[1] - 20 + 1, 13):
            ref.append(a[tr, start : start + 20])
    np.testing.assert_array_equal(segs, np.asarray(ref, dtype=float))

    with pytest.raises(ValueError, match="no segments"):
        psi_mod._welch_segments(a, nperseg=200, noverlap=10)

    x = rng.standard_normal((4, 200))
    y = rng.standard_normal((4, 200))
    with pytest.raises(ValueError, match="bands dict must not be empty"):
        phase_slope_index(x, y, fs=200.0, bands={}, signal_class="lfp")

    assert "weights" not in inspect.signature(jnwb.phase_slope_index).parameters
    assert "weights" not in inspect.signature(psi_mod._psi_from_spectra).parameters


def test_transfer_entropy_surrogates_and_mm_none():
    rng = np.random.default_rng(53)
    x = rng.standard_normal((8, 250))
    y = rng.standard_normal((8, 250))
    y[:, 2:] += 0.6 * x[:, :-2]

    for bc in ("mm", None):
        res = transfer_entropy(
            x, y, k=2, l=2, delay=2, bins=4,
            bias_correction=bc, n_surrogates=10, signal_class="lfp", seed=5,
        )
        assert np.isfinite(res.x_to_y)
        assert np.isfinite(res.y_to_x)
        assert 0.0 < res.p_x_to_y <= 1.0
        assert 0.0 < res.p_net <= 1.0


def test_bin_spikes_trial_starts_right_open_boundaries():
    # Include ulp-sensitive onset 0.03 with spike at 0.30 (exact diff 0.27 < 0.30,
    # whereas 0.03 + 0.27 > 0.30 in float64) and exact right-open boundary spikes.
    trial_starts = np.array([0.03, 1.0, 2.0])
    spikes = np.array([
        0.02999999999999999,  # before onset 0.03
        0.03,                 # exact left edge -> bin 0
        0.30,                 # 0.30 - 0.03 = 0.27 -> bin 27
        0.32999999999999996,  # just before 0.33 -> bin 29 (last bin)
        0.33,                 # 0.33 - 0.03 = 0.30 -> excluded (right-open)
        1.0,                  # exact left edge of trial 1 -> bin 0
        1.155,                # interior -> bin 15
        1.30,                 # exact right edge of trial 1 -> excluded
        2.055,                # bin 5 of trial 2
    ])
    counts = bin_spikes(
        spikes, window_s=(0.0, 0.3), bin_size_ms=10.0, trial_starts=trial_starts
    )
    assert counts.shape == (3, 30)
    assert counts[0, 0] == 1.0
    assert counts[0, 27] == 1.0
    assert counts[0, -1] == 1.0
    assert counts[0].sum() == 3.0
    assert counts[1, 0] == 1.0
    assert counts[1, 15] == 1.0
    assert counts[1].sum() == 2.0
    assert counts[2, 5] == 1.0
    assert counts[2].sum() == 1.0

    rates, centers = bin_spikes(
        spikes, window_s=(0.0, 0.3), bin_size_ms=10.0,
        trial_starts=trial_starts, output="rate", return_centers=True,
    )
    np.testing.assert_allclose(rates, counts / 0.01, rtol=1e-14)
    assert centers.shape == (30,)
