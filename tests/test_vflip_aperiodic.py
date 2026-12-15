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
