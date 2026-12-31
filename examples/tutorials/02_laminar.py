"""Tutorial 02: Laminar Electrophysiology — CSD, vFLIP2 Rejection Path, zFLIP, xFLIP.

Every signal here is synthetic, generated below.

Run: python examples/tutorials/02_laminar.py
"""

from __future__ import annotations

import numpy as np

import jnwb


def main() -> None:
    rng = np.random.default_rng(42)
    fs = 1000.0
    n_channels = 16
    n_samples = 2000
    times = np.arange(n_samples) / fs

    # 1. Synthetic laminar LFP in Volts (~100 uV amplitude) with traveling phase gradient
    lfp = np.zeros((n_channels, n_samples))
    for ch in range(n_channels):
        lfp[ch] = 1e-4 * (np.sin(2.0 * np.pi * 20.0 * times - ch * 0.15) + 0.2 * rng.normal(size=n_samples))

    # 2. 1D Current Source Density (CSD; input in Volts -> output in A/m^3)
    csd = jnwb.current_source_density_1d(lfp, pitch_um=100.0, conductivity_s_per_m=0.3)
    assert csd.shape == (n_channels - 2, n_samples)
    print(f"Computed 1D CSD: {csd.shape[0]} depth sites across {csd.shape[1]} samples")

    # 3. vFLIP2 and aperiodic-aware vFLIP-Aperiodic-GI rejection paths on unstratified white noise
    noise_lfp = 1e-4 * rng.normal(size=(n_channels, n_samples))
    vflip2_res = jnwb.vflip2_from_lfp(noise_lfp, fs=fs, contact_spacing_um=100.0)
    assert not vflip2_res.accepted, "unstratified white noise must be rejected by vFLIP2"
    print(f"vFLIP2 rejection path: accepted={vflip2_res.accepted}, omega={vflip2_res.omega}, omega_cut={vflip2_res.omega_cut}")
    ap_res = jnwb.vflip_aperiodic_gi_from_lfp(
        noise_lfp, fs=fs, contact_spacing_um=100.0, null_method="phase_randomization", n_permutations=199, rng=0,
    )
    assert not ap_res.accepted, "unstratified white noise must be rejected by vflip_aperiodic_gi"
    print(f"vFLIP-Aperiodic-GI rejection path: accepted={ap_res.accepted}, p={ap_res.p_value:.3f}")

    # 4. zFLIP inter-contact phase gradient and apparent phase velocity
    zflip_res = jnwb.zflip(
        lfp, fs=fs, orientation="superficial_to_deep", pitch_um=100.0,
        freq_range_hz=(15.0, 25.0), n_surrogates=20, rng=42,
    )
    assert isinstance(zflip_res, jnwb.ZFlipResult)
    print(f"zFLIP: identifiable={zflip_res.delay_identifiable}, velocity={zflip_res.apparent_velocity_m_s}")

    # 5. xFLIP correlation blocks
    n_per_block = 8
    blocks = np.empty((2 * n_per_block, n_samples))
    for b in range(2):
        source = rng.normal(size=n_samples)
        rows = slice(b * n_per_block, (b + 1) * n_per_block)
        blocks[rows] = 0.8 * source + 0.6 * rng.normal(size=(n_per_block, n_samples))

    xflip_res = jnwb.xflip(blocks, n_blocks=2, min_block_size=3, n_surrogates=200, rng=0)
    assert isinstance(xflip_res, jnwb.XFlipResult)
    assert xflip_res.accepted, xflip_res.rejection_reason
    assert xflip_res.boundaries == (n_per_block,)
    print(f"xFLIP: accepted={xflip_res.accepted}, boundaries={xflip_res.boundaries}")


if __name__ == "__main__":
    main()
