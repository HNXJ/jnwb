"""Red-first tests for distinct aperiodic-aware vFLIP-GI lineage (Pillar C of Wave 2)."""
from __future__ import annotations

import numpy as np
import pytest


def test_aperiodic_excess_psd_exact_gain_and_powerlaw_invariance() -> None:
    """aperiodic_excess_psd is exact-invariant to contact-wise gain AND 1/f^delta_i tilt."""
    from jnwb.laminar import aperiodic_excess_psd, vflip_aperiodic_gi

    rng = np.random.default_rng(201)
    freqs = np.arange(1.0, 151.0, 1.0)
    n_ch = 24
    # Base 1/f^1.5 + dual-band Gaussian peaks
    base_psd = (freqs[None, :] ** -1.5) * np.exp(
        0.8 * np.exp(-0.5 * ((freqs[None, :] - 18.0) / 4.0) ** 2)
        * np.linspace(0.1, 1.0, n_ch)[:, None]
        + 0.8 * np.exp(-0.5 * ((freqs[None, :] - 80.0) / 15.0) ** 2)
        * np.linspace(1.0, 0.1, n_ch)[:, None]
    )
    ex1, _, _ = aperiodic_excess_psd(base_psd, freqs)

    gains = rng.uniform(0.1, 50.0, size=n_ch)
    deltas = rng.uniform(-1.5, 1.5, size=n_ch)
    transformed = (gains[:, None] ** 2) * (freqs[None, :] ** (-deltas[:, None])) * base_psd
    ex2, _, _ = aperiodic_excess_psd(transformed, freqs)

    np.testing.assert_allclose(ex1, ex2, atol=1e-11, rtol=1e-11)

    res1 = vflip_aperiodic_gi(base_psd, freqs, n_permutations=500, rng=12)
    res2 = vflip_aperiodic_gi(transformed, freqs, n_permutations=500, rng=12)
    assert res1.accepted and res2.accepted
    assert res1.orientation == res2.orientation == "superficial_to_deep"
    np.testing.assert_allclose(res1.crossover_contact, res2.crossover_contact, atol=1e-11)


def test_vflip_aperiodic_gi_rejects_1f_tilt_single_band_and_parallel_nulls() -> None:
    """Rejects pure 1/f exponent gradient, single-band ramps, and parallel bands."""
    from jnwb.laminar import vflip_aperiodic_gi

    freqs = np.arange(1.0, 151.0, 1.0)
    n_ch = 24
    rng = np.random.default_rng(202)
    noise = np.exp(rng.normal(0.0, 0.05, size=(n_ch, freqs.size)))

    # 1. Pure 1/f exponent depth gradient (no oscillations)
    exponents_true = np.linspace(1.0, 2.5, n_ch)
    psd_1f = (freqs[None, :] ** (-exponents_true[:, None])) * noise
    res_1f = vflip_aperiodic_gi(psd_1f, freqs, n_permutations=400, rng=1)
    assert not res_1f.accepted
    assert res_1f.aperiodic_slope_rho > 0.9

    # 2. Gamma-only depth ramp (superficial gamma excess, flat beta)
    psd_gamma = (freqs[None, :] ** -1.5) * np.exp(
        1.2 * np.exp(-0.5 * ((freqs[None, :] - 80.0) / 15.0) ** 2)
        * np.linspace(1.0, 0.0, n_ch)[:, None]
    ) * noise
    res_g = vflip_aperiodic_gi(psd_gamma, freqs, n_permutations=400, rng=2)
    assert not res_g.accepted

    # 3. Beta-only depth ramp (deep beta excess, flat gamma)
    psd_beta = (freqs[None, :] ** -1.5) * np.exp(
        1.2 * np.exp(-0.5 * ((freqs[None, :] - 18.0) / 4.0) ** 2)
        * np.linspace(0.0, 1.0, n_ch)[:, None]
    ) * noise
    res_b = vflip_aperiodic_gi(psd_beta, freqs, n_permutations=400, rng=3)
    assert not res_b.accepted

    # 4. Parallel bands (both beta and gamma increase together with depth)
    ramp = np.linspace(0.0, 1.0, n_ch)[:, None]
    psd_par = (freqs[None, :] ** -1.5) * np.exp(
        1.0 * np.exp(-0.5 * ((freqs[None, :] - 18.0) / 4.0) ** 2) * ramp
        + 1.0 * np.exp(-0.5 * ((freqs[None, :] - 80.0) / 15.0) ** 2) * ramp
    ) * noise
    res_p = vflip_aperiodic_gi(psd_par, freqs, n_permutations=400, rng=4)
    assert not res_p.accepted


def test_vflip_aperiodic_gi_recovers_crossovers_bad_mask_and_neuropixels_from_lfp() -> None:
    """Recovers genuine motif across Neuropixels (N=128, 20 um), masked contacts, and LFP."""
    from jnwb.laminar import vflip_aperiodic_gi, vflip_aperiodic_gi_from_lfp
    from jnwb.testing import synth_vflip2_crossover

    freqs = np.arange(1.0, 151.0, 1.0)
    n_ch = 128  # Neuropixels scale (beyond vflip_gi's 64-ch table clamp)
    depth = np.linspace(0.0, 1.0, n_ch)
    z_cross = 0.35
    low_prof = np.clip((depth - z_cross) / (1.0 - z_cross), 0.0, 1.0)[:, None]
    high_prof = np.clip((z_cross - depth) / z_cross, 0.0, 1.0)[:, None]
    psd_npx = (freqs[None, :] ** -1.5) * np.exp(
        1.2 * np.exp(-0.5 * ((freqs[None, :] - 18.0) / 4.0) ** 2) * low_prof
        + 1.2 * np.exp(-0.5 * ((freqs[None, :] - 80.0) / 15.0) ** 2) * high_prof
    )
    bad = np.zeros(n_ch, dtype=bool)
    bad[10] = True
    psd_npx[10, :] = np.nan

    res = vflip_aperiodic_gi(
        psd_npx, freqs, contact_spacing_um=20.0, bad_channel_mask=bad, n_permutations=400, rng=5
    )
    assert res.accepted
    assert res.orientation == "superficial_to_deep"
    assert abs(res.crossover_contact - z_cross * (n_ch - 1)) < 5.0
    assert res.n_bad_channels == 1

    rec = synth_vflip2_crossover(n_channels=24, z0=12, snr=6.0, rng=9)
    res_lfp = vflip_aperiodic_gi_from_lfp(
        rec.lfp, rec.fs, contact_spacing_um=100.0, n_permutations=400, rng=9
    )
    assert res_lfp.accepted
    assert res_lfp.crossover_contact is not None
    assert res_lfp.surrogate_seed_entropy is not None

    few_bad = np.ones(n_ch, dtype=bool)
    few_bad[:5] = False
    res_few = vflip_aperiodic_gi(
        psd_npx, freqs, contact_spacing_um=20.0, bad_channel_mask=few_bad, n_permutations=40, rng=5
    )
    assert not res_few.accepted
    assert res_few.rejection_reason == "insufficient_channels"


def test_vflip_aperiodic_gi_noisy_invariance_permuted_order_interior_gap_and_nyquist() -> None:
    """Covers noisy gain+tilt invariance (<1e-9), permuted linear_order, interior gaps, and Nyquist refusal."""
    from jnwb import ProbeGeometry
    from jnwb.laminar import aperiodic_excess_psd, vflip_aperiodic_gi, vflip_aperiodic_gi_from_lfp

    rng = np.random.default_rng(305)
    freqs = np.arange(1.0, 151.0, 1.0)
    n_ch = 24
    depth = np.linspace(0.0, 1.0, n_ch)
    z_cross = 0.45
    low_prof = np.clip((depth - z_cross) / (1.0 - z_cross), 0.0, 1.0)[:, None]
    high_prof = np.clip((z_cross - depth) / z_cross, 0.0, 1.0)[:, None]
    noise = np.exp(rng.normal(0.0, 0.12, size=(n_ch, freqs.size)))
    psd = (freqs[None, :] ** -1.5) * np.exp(
        0.9 * np.exp(-0.5 * ((freqs[None, :] - 18.0) / 4.0) ** 2) * low_prof
        + 0.9 * np.exp(-0.5 * ((freqs[None, :] - 80.0) / 15.0) ** 2) * high_prof
    ) * noise

    # 1. Exact gain + tilt invariance on noisy PSD (< 1e-9)
    gains = rng.uniform(0.2, 10.0, size=n_ch)
    deltas = rng.uniform(-1.0, 1.0, size=n_ch)
    psd_t = (gains[:, None] ** 2) * (freqs[None, :] ** (-deltas[:, None])) * psd
    ex1, _, _ = aperiodic_excess_psd(psd, freqs)
    ex2, _, _ = aperiodic_excess_psd(psd_t, freqs)
    np.testing.assert_allclose(ex1, ex2, atol=1e-9, rtol=1e-9)
    r1 = vflip_aperiodic_gi(psd, freqs, contact_spacing_um=100.0, n_permutations=400, rng=19)
    r2 = vflip_aperiodic_gi(psd_t, freqs, contact_spacing_um=100.0, n_permutations=400, rng=19)
    assert r1.accepted and r2.accepted
    assert abs(r1.crossover_contact - r2.crossover_contact) < 1e-9
    assert abs(r1.p_value - r2.p_value) < 1e-12

    # 2. Permuted ProbeGeometry.linear_order recovers identical shaft crossover & depth
    perm = rng.permutation(n_ch)
    inv_perm = np.argsort(perm)
    positions_ordered = np.column_stack((np.zeros(n_ch), np.zeros(n_ch), np.arange(n_ch) * 100.0))
    geom_perm = ProbeGeometry(
        contact_positions=positions_ordered[inv_perm],
        channel_ids=np.arange(n_ch),
        nominal_pitch=100.0,
        pitch_tolerance=0.25,
        is_linear=True,
        is_uniform=True,
        linear_order=inv_perm,
        orientation=np.array([0.0, 0.0, 1.0]),
        probe_name="perm_test",
    )
    r_perm = vflip_aperiodic_gi(
        psd[perm],
        freqs,
        probe_geometry=geom_perm,
        n_permutations=400,
        rng=19,
    )
    assert r_perm.accepted
    assert r_perm.index_space == "shaft_rank"
    assert r1.index_space == "channel"
    assert r_perm.low_peak_contact == r1.low_peak_contact
    assert r_perm.high_peak_contact == r1.high_peak_contact
    np.testing.assert_allclose(r_perm.contrast_profile, r1.contrast_profile, atol=1e-9)
    np.testing.assert_allclose(r_perm.crossover_contact, r1.crossover_contact, atol=1e-9)
    np.testing.assert_allclose(r_perm.crossover_depth_um, r1.crossover_depth_um, atol=1e-9)

    # 3. Interior masked gap: masking the entire transition zone yields None (no gap bridging),
    # while masking away from the crossover (contact 5) preserves recovery without bridging.
    bad_gap = np.zeros(n_ch, dtype=bool)
    bad_gap[9:15] = True
    r_gap = vflip_aperiodic_gi(psd, freqs, contact_spacing_um=100.0, bad_channel_mask=bad_gap, n_permutations=400, rng=19)
    assert r_gap.n_bad_channels == int(bad_gap.sum())
    assert np.all(np.isnan(r_gap.contrast_profile[9:15]))
    assert r_gap.crossover_contact is None

    bad_away = np.zeros(n_ch, dtype=bool)
    bad_away[5] = True
    r_away = vflip_aperiodic_gi(psd, freqs, contact_spacing_um=100.0, bad_channel_mask=bad_away, n_permutations=400, rng=19)
    assert r_away.accepted
    assert np.isnan(r_away.contrast_profile[5])
    assert r_away.crossover_contact is not None
    assert abs(r_away.crossover_contact - r1.crossover_contact) < 1.5

    # 4. Deep spectral notch (e.g. 60 Hz line-noise notch) does not inflate Stage-2 noise scale
    psd_notch = psd.copy()
    psd_notch[:, 58:62] *= np.exp(-3.0)
    r_notch = vflip_aperiodic_gi(psd_notch, freqs, contact_spacing_um=100.0, n_permutations=400, rng=19)
    assert r_notch.accepted
    assert r_notch.crossover_contact is not None
    assert abs(r_notch.crossover_contact - r1.crossover_contact) < 1.5

    # 5. Nyquist / fs < 300 Hz refusal
    with pytest.raises(ValueError, match="Nyquist"):
        vflip_aperiodic_gi_from_lfp(rng.normal(size=(12, 1000)), fs=250.0, n_permutations=99, rng=1)
    with pytest.raises(ValueError, match="exceeds maximum frequency"):
        vflip_aperiodic_gi(psd[:, :120], freqs[:120], n_permutations=99, rng=1)
