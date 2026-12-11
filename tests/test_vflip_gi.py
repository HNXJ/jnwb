"""Tests for vFLIP-GI (gain-invariant spectrolaminar estimator)."""

from __future__ import annotations

import pickle

import numpy as np
import pytest

import jnwb
from jnwb.laminar import (
    VFLIP_GI_OMEGA_CUT,
    VFlipGIResult,
    gain_invariant_psd,
    vflip2_from_lfp,
    vflip_gi,
    vflip_gi_from_lfp,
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

    res = vflip_gi(psd, freqs, contact_spacing_um=100.0, omega_cut=VFLIP_GI_OMEGA_CUT)
    assert isinstance(res, VFlipGIResult)
    assert res["method"] == "vflip_gi"
    d = res.to_dict()
    assert d["omega_cut"] == pytest.approx(VFLIP_GI_OMEGA_CUT)
    assert d["observable"] == "relative_spectral_composition"


def test_top_level_exports_and_vflip2_untouched():
    assert jnwb.vflip_gi is vflip_gi
    assert jnwb.vflip_gi_from_lfp is vflip_gi_from_lfp
    assert jnwb.gain_invariant_psd is gain_invariant_psd
    assert jnwb.VFlipGIResult is VFlipGIResult
    # Conventional vflip2 remains untouched
    rec = synth_vflip2_crossover(32, 5000, 1000.0, z0=15, snr=4.0, rng=0)
    r2 = vflip2_from_lfp(rec.lfp, 1000.0, contact_spacing_um=100.0)
    assert r2.accepted and r2.orientation == "upright"


def test_vflip_gi_norm_band_none_matches_explicit_default():
    rec = synth_vflip2_crossover(32, 5000, 1000.0, z0=15, snr=4.0, rng=1)
    freqs = np.arange(1.0, 151.0)
    rng = np.random.default_rng(10)
    psd = rng.uniform(0.5, 5.0, size=(32, 150))
    # Inject a subtle motif
    psd[:16, 10:25] *= 2.0
    psd[16:, 60:90] *= 2.0
    res_none = vflip_gi(psd, freqs, contact_spacing_um=100.0, norm_band_hz=None)
    res_exp = vflip_gi(psd, freqs, contact_spacing_um=100.0, norm_band_hz=res_none.norm_band_hz)
    assert res_exp.norm_band_hz == res_none.norm_band_hz
    assert res_exp.omega == pytest.approx(res_none.omega, rel=1e-12, abs=0.0)
    assert res_exp.crossover_channel == res_none.crossover_channel
    gi_none = gain_invariant_psd(psd, freqs, norm_band_hz=None)
    gi_exp = gain_invariant_psd(psd, freqs, norm_band_hz=res_none.norm_band_hz)
    np.testing.assert_allclose(gi_exp, gi_none, rtol=1e-12, atol=0.0)
    del rec


def test_vflip_gi_refuses_partial_nan_edge_row_and_nonfinite_edge_lfp():
    freqs = np.arange(1.0, 151.0)
    psd = np.ones((16, 150), dtype=float)
    psd[0, 0] = np.nan  # partial NaN row at edge must fail, not be wiped
    with pytest.raises(ValueError, match="psd"):
        gain_invariant_psd(psd, freqs)

    rec = synth_vflip2_crossover(16, 3000, 1000.0, z0=8, snr=4.0, rng=2)
    bad_nan = rec.lfp.copy()
    bad_nan[0, 5] = np.nan
    with pytest.raises(ValueError, match="lfp"):
        vflip_gi_from_lfp(bad_nan, 1000.0, contact_spacing_um=100.0)

    bad_inf = rec.lfp.copy()
    bad_inf[-1, 5] = np.inf
    with pytest.raises(ValueError, match="lfp"):
        vflip_gi_from_lfp(bad_inf, 1000.0, contact_spacing_um=100.0)


def test_gain_invariant_psd_refuses_exp_overflow():
    freqs = np.arange(1.0, 151.0)
    psd = np.ones((8, 150), dtype=float)
    psd[2, :4] = 1e308
    psd[2, 4:] = 1e-100
    with pytest.raises(ValueError, match="overflow"):
        gain_invariant_psd(psd, freqs)


def test_vflip_gi_refuses_bool_params_and_bad_norm_band():
    freqs = np.arange(1.0, 151.0)
    psd = np.ones((16, 150), dtype=float)
    with pytest.raises(ValueError, match="layer4_thickness_mm"):
        vflip_gi(psd, freqs, contact_spacing_um=100.0, layer4_thickness_mm=True)
    with pytest.raises(ValueError, match="omega_cut"):
        vflip_gi(psd, freqs, contact_spacing_um=100.0, omega_cut=True)
    with pytest.raises(ValueError, match="norm_band_hz"):
        gain_invariant_psd(psd, freqs, norm_band_hz=50)
    with pytest.raises(ValueError, match="norm_band_hz"):
        gain_invariant_psd(psd, freqs, norm_band_hz=(True, 100.0))

    short_lfp = np.ones((16, 100, 2), dtype=float)
    with pytest.raises(ValueError, match="vflip_gi_from_lfp"):
        vflip_gi_from_lfp(short_lfp, 1000.0, contact_spacing_um=100.0)


def test_vflip_gi_geometry_conditioned_omega_cut():
    freqs = np.arange(1.0, 151.0)
    psd_32 = np.ones((32, 150), dtype=float)
    psd_16 = np.ones((16, 150), dtype=float)
    r_32_100 = vflip_gi(psd_32, freqs, contact_spacing_um=100.0)
    r_32_150 = vflip_gi(psd_32, freqs, contact_spacing_um=150.0)
    r_16_100 = vflip_gi(psd_16, freqs, contact_spacing_um=100.0)
    assert r_32_150.omega_cut > r_32_100.omega_cut
    assert r_32_100.omega_cut != r_16_100.omega_cut
    assert r_32_100.omega_cut_source in ("exact", "interpolated", "clamped")


def test_vflip_gi_single_band_and_1f_tilt_segregation():
    """Single-band depth ramps and 1/f slope tilts induce opposing normalized profiles."""
    freqs = np.arange(1.0, 151.0)
    # Gamma-only depth ramp (60-150 Hz) with flat alpha-beta
    base = 1.0 / (freqs ** 1.0)
    psd_gamma = np.tile(base, (32, 1))
    ramp = np.linspace(1.0, 4.0, 32)[:, None]
    gamma_mask = freqs >= 60.0
    psd_gamma[:, gamma_mask] *= ramp
    res_gi_gamma = vflip_gi(psd_gamma, freqs, contact_spacing_um=100.0)
    assert res_gi_gamma.accepted is True

    # Pure 1/f^chi(i) aperiodic tilt gradient
    chi = np.linspace(0.5, 2.0, 32)[:, None]
    psd_tilt = freqs[None, :] ** (-chi)
    res_gi_tilt = vflip_gi(psd_tilt, freqs, contact_spacing_um=100.0)
    assert res_gi_tilt.accepted is True


def test_vflip_gi_from_lfp_3d_list_orientation_and_pickle():
    rec = synth_vflip2_crossover(32, 5000, 1000.0, z0=15, snr=4.0, rng=5)
    trials_3d = rec.lfp.reshape(32, 5, 1000).transpose(0, 2, 1)
    trials_list = [trials_3d[:, :, k] for k in range(5)]
    r_3d = vflip_gi_from_lfp(trials_3d, 1000.0, contact_spacing_um=100.0)
    r_list = vflip_gi_from_lfp(trials_list, 1000.0, contact_spacing_um=100.0)
    assert r_3d.crossover_channel == r_list.crossover_channel
    np.testing.assert_allclose(r_3d.omega, r_list.omega, rtol=1e-12, atol=0.0)

    r_inv_only = vflip_gi_from_lfp(
        trials_3d, 1000.0, contact_spacing_um=100.0, orientation="inverted"
    )
    assert r_inv_only.accepted is False

    # Short probe (< minrange) returns accepted=False
    r_short = vflip_gi(np.ones((4, 150)), np.arange(1.0, 151.0), contact_spacing_um=100.0)
    assert r_short.accepted is False
    assert r_short.omega is None

    roundtrip = pickle.loads(pickle.dumps(r_3d))
    assert roundtrip == r_3d


def test_vflip_gi_calibration_receipt_matches_estimator_shas():
    import importlib.util
    import json
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[1]
    raw_path = root / "artifacts" / "benchmarks" / "calibration" / "vflip_gi_calibration_raw.json"
    script_path = root / "scripts" / "calibrate_vflip_gi.py"
    spec = importlib.util.spec_from_file_location("calibrate_vflip_gi", script_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    raw = json.loads(raw_path.read_text(encoding="utf-8"))
    assert raw["estimator_sha256"] == mod.estimator_shas()
