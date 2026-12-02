"""One coherency normalizer serves the PSI estimate and its leave-one-out null."""

import numpy as np
import pytest

from jnwb.connectivity import _psi


def _spectra(seed: int = 0, n_seg: int = 12, n_bins: int = 9):
    rng = np.random.default_rng(seed)
    fx = rng.standard_normal((n_seg, n_bins)) + 1j * rng.standard_normal((n_seg, n_bins))
    fy = 0.6 * fx + rng.standard_normal((n_seg, n_bins)) + 1j * rng.standard_normal((n_seg, n_bins))
    return fx, fy


def test_normalizer_is_cross_over_root_of_auto_spectra():
    fx, fy = _spectra()
    sxy = np.mean(fx * np.conj(fy), axis=0)
    sxx = np.mean(np.abs(fx) ** 2, axis=0)
    syy = np.mean(np.abs(fy) ** 2, axis=0)
    assert np.all(sxx * syy > 0)
    np.testing.assert_allclose(
        _psi._normalize_coherency(sxy, sxx, syy), sxy / np.sqrt(sxx * syy), rtol=1e-12
    )


def test_normalizer_returns_zero_where_an_auto_spectrum_is_zero():
    sxy = np.array([1 + 2j, 0j, 3 - 1j, 0j])
    sxx = np.array([1.0, 0.0, 4.0, 0.0])
    syy = np.array([4.0, 2.0, 0.0, 0.0])
    out = _psi._normalize_coherency(sxy, sxx, syy)
    assert out.dtype == sxy.dtype
    np.testing.assert_array_equal(out, np.array([(1 + 2j) / 2.0, 0j, 0j, 0j]))


@pytest.mark.parametrize("caller", ["coherency", "leave_one_out"])
def test_estimate_and_null_both_call_the_normalizer(monkeypatch, caller):
    fx, fy = _spectra()
    idx = np.arange(1, fx.shape[1])
    run = {
        "coherency": lambda: _psi._coherency(fx, fy),
        "leave_one_out": lambda: _psi._psi_leave_one_out(fx, fy, idx),
    }[caller]
    before = run()
    assert np.all(np.abs(before) > 0)
    original = _psi._normalize_coherency
    calls = []

    def scaled(sxy, sxx, syy):
        calls.append(1)
        return 2.0 * original(sxy, sxx, syy)

    monkeypatch.setattr(_psi, "_normalize_coherency", scaled)
    after = run()
    assert calls
    # coherency scales by 2; PSI is quadratic in coherency, so it scales by 4.
    np.testing.assert_allclose(after, (2.0 if caller == "coherency" else 4.0) * before, rtol=1e-12)
