"""Tests for vFLIP-GI (gain-invariant spectrolaminar estimator)."""

from __future__ import annotations

import numpy as np
import pytest

import jnwb
from jnwb.laminar import (
    VFLIP_GI_OMEGA_CUT,
    VFlipGIResult,
    gain_invariant_psd,
    vflip2,
    vflip2_from_lfp,
    vflip_gi,
    vflip_gi_from_lfp,
    vflip_gi_omega_cut,
)
from jnwb.testing import synth_vflip2_crossover


def test_gain_invariant_psd_exact_multiplicative_invariance():
    rng = np.random.default_rng(123)
    freqs = np.arange(1.0, 151.0)
    psd = rng.uniform(0.1, 10.0, size=(32, 150))

    base = gain_invariant_psd(psd, freqs)

    for gains in (
        rng.uniform(0.01, 100.0, size=32),
        np.where(np.arange(32) % 2 == 0, 1.0, 1.5),
        10.0 ** rng.uniform(-40.0, 40.0, size=32),
    ):
        scaled = gain_invariant_psd((gains ** 2)[:, None] * psd, freqs)
        np.testing.assert_allclose(scaled, base, rtol=1e-12, atol=0.0)


def test_gain_invariant_psd_preserves_leading_trailing_nan_and_refuses_zero_in_band():
    rng = np.random.default_rng(7)
    freqs = np.arange(1.0, 151.0)
    psd = rng.uniform(0.5, 5.0, size=(12, 150))
    psd[0, :] = np.nan
    psd[-1, :] = np.nan
    out = gain_invariant_psd(psd, freqs)
    assert np.all(np.isnan(out[0]))
    assert np.all(np.isnan(out[-1]))
    assert np.all(np.isfinite(out[1:-1]))

    # Zero inside default norm_band_hz (4, 150) Hz must raise, never silently floor
    bad = psd.copy()
    bad[3, 19] = 0.0  # 20 Hz
    with pytest.raises(ValueError, match="zero power inside norm_band_hz"):
        gain_invariant_psd(bad, freqs)

    # Interior NaN row must raise
    bad_nan = psd.copy()
    bad_nan[5, :] = np.nan
    with pytest.raises(ValueError, match="NaN row between"):
        gain_invariant_psd(bad_nan, freqs)


def test_vflip_gi_exact_invariance_on_psd_and_lfp():
    rec = synth_vflip2_crossover(32, 5000, 1000.0, z0=15, snr=4.0, rng=0)
    rng = np.random.default_rng(42)
    gains = np.exp(rng.uniform(-3.0, 3.0, size=32))

    res_raw = vflip_gi_from_lfp(rec.lfp, 1000.0, contact_spacing_um=100.0)
    res_scaled = vflip_gi_from_lfp(gains[:, None] * rec.lfp, 1000.0, contact_spacing_um=100.0)

    assert res_raw.accepted is True
    assert res_raw.observable == "relative_spectral_composition"
    assert res_raw.method == "vflip_gi"
    assert res_scaled.accepted == res_raw.accepted
    assert res_scaled.orientation == res_raw.orientation
    assert res_scaled.crossover_channel == res_raw.crossover_channel
    assert res_scaled.proximal_channel == res_raw.proximal_channel
    assert res_scaled.distal_channel == res_raw.distal_channel
    assert res_scaled.low_peak_channel == res_raw.low_peak_channel
    assert res_scaled.high_peak_channel == res_raw.high_peak_channel
    assert res_scaled.low_band_hz == res_raw.low_band_hz
    assert res_scaled.high_band_hz == res_raw.high_band_hz
    np.testing.assert_allclose(res_scaled.omega, res_raw.omega, rtol=1e-12, atol=0.0)
    np.testing.assert_allclose(res_scaled.goodness, res_raw.goodness, rtol=1e-12, atol=0.0)


def test_vflip_gi_rejects_pure_broadband_amplitude_gradient():
    """A pure scalar gain gradient across depth with identical spectral shape has no motif."""
    freqs = np.arange(1.0, 151.0)
    base_spec = 1.0 / (freqs ** 1.5)
    gains = np.linspace(0.5, 4.0, 32)
    psd = (gains ** 2)[:, None] * base_spec[None, :]

    res_gi = vflip_gi(psd, freqs, contact_spacing_um=100.0)
    assert res_gi.accepted is False
    assert res_gi.crossover_channel is None
    assert res_gi.omega is None


def test_vflip_gi_orientation_symmetry_and_gain_robustness():
    rec = synth_vflip2_crossover(32, 20000, 1000.0, z0=12, snr=12.0, rng=9)
    checker = np.where(np.arange(32) % 2 == 0, 1.0, 2.5)
    lfp_pert = checker[:, None] * rec.lfp

    res_clean = vflip_gi_from_lfp(rec.lfp, 1000.0, contact_spacing_um=100.0)
    res_upright = vflip_gi_from_lfp(lfp_pert, 1000.0, contact_spacing_um=100.0)
    res_flipped = vflip_gi_from_lfp(lfp_pert[::-1], 1000.0, contact_spacing_um=100.0)

    assert res_upright.accepted and res_upright.orientation == "upright"
    assert res_flipped.accepted and res_flipped.orientation == "inverted"
    assert res_upright.crossover_channel == res_clean.crossover_channel
    assert res_upright.proximal_channel < res_upright.crossover_channel < res_upright.distal_channel
    assert res_flipped.crossover_channel == 31 - res_upright.crossover_channel
    np.testing.assert_allclose(res_flipped.omega, res_upright.omega, rtol=1e-12, atol=0.0)


def test_vflip_gi_result_serialization_and_validation():
    freqs = np.arange(1.0, 151.0)
    psd = np.ones((16, 150), dtype=float)
    with pytest.raises(ValueError, match="contact_spacing_um"):
        vflip_gi(psd, freqs, contact_spacing_um=250.0)
    with pytest.raises(ValueError, match="omega_cut"):
        vflip_gi(psd, freqs, contact_spacing_um=100.0, omega_cut=np.nan)
    with pytest.raises(ValueError, match="orientation"):
        vflip_gi(psd, freqs, contact_spacing_um=100.0, orientation="sideways")

    res = vflip_gi(psd, freqs, contact_spacing_um=100.0)
    assert isinstance(res, VFlipGIResult)
    assert res["method"] == "vflip_gi"
    d = res.to_dict()
    assert d["omega_cut"] == pytest.approx(vflip_gi_omega_cut(100.0, 16))
    assert d["omega_cut_mode"] == "geometry_calibrated"
    assert d["observable"] == "relative_spectral_composition"

    res_fixed = vflip_gi(psd, freqs, contact_spacing_um=100.0, omega_cut=6.5)
    assert res_fixed.omega_cut == pytest.approx(6.5)
    assert res_fixed.omega_cut_mode == "fixed"


def test_vflip_gi_omega_cut_monotonicity_and_validation():
    c_100_32 = vflip_gi_omega_cut(100.0, 32)
    assert c_100_32 == pytest.approx(VFLIP_GI_OMEGA_CUT)
    assert vflip_gi_omega_cut(100.0, 64) > c_100_32
    assert vflip_gi_omega_cut(200.0, 32) > c_100_32
    assert vflip_gi_omega_cut(50.0, 32) < c_100_32
    assert vflip_gi_omega_cut(75.0, 40) > vflip_gi_omega_cut(50.0, 40)

    with pytest.raises(ValueError, match="contact_spacing_um"):
        vflip_gi_omega_cut(250.0, 32)
    with pytest.raises(ValueError, match="n_channels"):
        vflip_gi_omega_cut(100.0, 1)


def test_vflip_gi_single_band_closure_and_norm_band_sensitivity():
    """Log-spectral closure induces opposing-band contrast from a single-band gradient."""
    freqs = np.arange(1.0, 151.0)
    base = 1.0 / (freqs ** 1.2)
    # Superficial gamma enhancement only (channels 0..15 have 4x gamma power; 8-30 Hz unchanged)
    psd = np.tile(base, (32, 1))
    gamma_mask = (freqs >= 55.0) & (freqs <= 120.0)
    weights = np.linspace(4.0, 1.0, 32)
    psd[:, gamma_mask] *= weights[:, None]

    res = vflip_gi(psd, freqs, contact_spacing_um=100.0)
    assert res.accepted is True
    assert res.orientation == "upright"

    res_narrow = vflip_gi(psd, freqs, contact_spacing_um=100.0, norm_band_hz=(8.0, 140.0))
    assert res_narrow.accepted is True
    assert res_narrow.orientation == "upright"


def test_top_level_exports_and_vflip2_untouched():
    assert jnwb.vflip_gi is vflip_gi
    assert jnwb.vflip_gi_from_lfp is vflip_gi_from_lfp
    assert jnwb.vflip_gi_omega_cut is vflip_gi_omega_cut
    assert jnwb.gain_invariant_psd is gain_invariant_psd
    assert jnwb.VFlipGIResult is VFlipGIResult
    # Conventional vflip2 remains untouched
    rec = synth_vflip2_crossover(32, 5000, 1000.0, z0=15, snr=4.0, rng=0)
    r2 = vflip2_from_lfp(rec.lfp, 1000.0, contact_spacing_um=100.0)
    assert r2.accepted and r2.orientation == "upright"
