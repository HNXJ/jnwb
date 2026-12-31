"""Tutorial 05: Signal-Agnostic Analysis on Plain NumPy Arrays (No NWB Required).

Every signal below is synthetic, generated in memory as plain NumPy arrays.
The same calls apply to LFP, EEG, MEG, spike-rate, or generic trial-by-sample arrays.

Run: python examples/tutorials/05_plain_arrays.py
"""

from __future__ import annotations

import numpy as np

import jnwb


def main() -> None:
    rng = np.random.default_rng(0)
    fs = 1000.0

    # 1. Power spectral density, aperiodic fit, and log-last decibel aggregation
    n_trials, n_samples = 24, 2000
    t = np.arange(n_samples) / fs
    theta_phase = 2.0 * np.pi * 6.0 * t
    # Realistic overlapping trial-by-trial power variability across conditions A and B
    scale_a = rng.lognormal(mean=0.0, sigma=0.35, size=(n_trials, 1))
    scale_b = rng.lognormal(mean=0.15, sigma=0.35, size=(n_trials, 1))
    signals_a = scale_a * (
        np.sin(theta_phase)[None, :]
        + (1.0 + 0.6 * np.cos(theta_phase))[None, :] * 0.4 * np.sin(2.0 * np.pi * 70.0 * t)[None, :]
    ) + 0.35 * rng.standard_normal((n_trials, n_samples))
    signals_b = scale_b * (
        np.sin(theta_phase)[None, :]
        + 0.4 * np.sin(2.0 * np.pi * 70.0 * t)[None, :]
    ) + 0.35 * rng.standard_normal((n_trials, n_samples))
    freqs, psd_a = jnwb.compute_psd(signals_a, fs=fs, axis=-1)
    pos = freqs > 0
    fit = jnwb.aperiodic_fit(freqs[pos], psd_a.mean(axis=0)[pos], freq_range_hz=(2.0, 120.0))
    db_change = jnwb.aggregate_to_db(psd_a, psd_a, aggregate_over=0, how="ratio_of_means")
    assert np.allclose(db_change, 0.0, atol=1e-12)
    print(f"PSD & aperiodic fit: exponent={fit.exponent:.2f}, R2={fit.r_squared:.3f}")

    # 2. Power-matched trial stratification and two-condition phase-amplitude coupling (PAC)
    # Use metric="euclidean", max_z_distance=0.50 with unpaired Mann-Whitney (tighten to <=0.25 for paired Wilcoxon).
    strat = jnwb.stratify_trials_by_power(
        signals_a,
        signals_b,
        fs=fs,
        bands_hz={"theta": (4.0, 8.0), "gamma": (50.0, 90.0)},
        max_z_distance=0.50,
        metric="euclidean",
    )
    pac_a = jnwb.phase_amplitude_coupling(
        signals_a[strat["indices_a"]],
        fs=fs,
        phase_band_hz=(4.0, 8.0),
        amp_band_hz=(50.0, 90.0),
        method="tort_mi",
        n_surrogates=40,
        rng=0,
    )
    pac_b = jnwb.phase_amplitude_coupling(
        signals_b[strat["indices_b"]],
        fs=fs,
        phase_band_hz=(4.0, 8.0),
        amp_band_hz=(50.0, 90.0),
        method="tort_mi",
        n_surrogates=40,
        rng=0,
    )
    assert strat["n_matched"] > 0 and np.isfinite(pac_a.value) and np.isfinite(pac_b.value)
    print(f"PAC (matched n={strat['n_matched']}): MI_A={pac_a.value:.4f} (p={pac_a.p_value:.4f}) vs MI_B={pac_b.value:.4f} (p={pac_b.p_value:.4f})")

    # 3. Gain-invariant laminar crossover on a (n_channels, n_freqs) array
    n_ch = 20
    f_lam = np.arange(1.0, 151.0, 1.0)
    depth = np.linspace(0.0, 1.0, n_ch)[:, None]
    base = 1.0 / (f_lam[None, :] ** 1.2)
    gamma_bump = (1.0 - depth) * np.exp(-0.5 * ((f_lam[None, :] - 70.0) / 15.0) ** 2)
    alpha_bump = depth * np.exp(-0.5 * ((f_lam[None, :] - 12.0) / 4.0) ** 2)
    gains = np.exp(rng.uniform(-0.8, 0.8, size=(n_ch, 1)))
    psd_lam = gains * (base + 1.5 * gamma_bump + 2.0 * alpha_bump)
    gi = jnwb.vflip_gi(psd_lam, f_lam, contact_spacing_um=100.0)
    print(f"Laminar vflip_gi: accepted={gi.accepted}, crossover={gi.crossover_channel}")

    # 4. Spatial receptive-field mapping directly from trial response arrays
    gx = np.linspace(-3.0, 3.0, 7)
    xx, yy = np.meshgrid(gx, gx)
    x = np.repeat(xx.ravel(), 3)
    y = np.repeat(yy.ravel(), 3)
    responses = (
        2.0
        + 12.0 * np.exp(-0.5 * (((x - 0.5) / 1.1) ** 2 + ((y + 0.5) / 0.9) ** 2))
        + rng.normal(0.0, 0.8, size=x.size)
    )
    rf = jnwb.map_rf_grid(
        responses,
        x,
        y,
        coord_unit="deg",
        signal_class="generic",
        baseline=None,
        n_permutations=49,
        rng=0,
    )
    assert rf.significant and rf.fit_converged
    print(f"Plain-array RF: center=({rf.center[0]:.2f}, {rf.center[1]:.2f}) deg, p={rf.p_value:.4f}")

    # 5. Exact nonparametric statistics and Benjamini-Hochberg FDR
    diffs = np.array([0.8, 1.1, 0.5, 1.4, 0.9, 1.2, 0.7, 1.0])
    _, p_exact, _ = jnwb.StatisticalAnalysis.exact_sign_flip(diffs)
    q_vals = jnwb.StatisticalAnalysis.fdr_correct(np.array([p_exact, 0.04, 0.25]))
    print(f"Exact sign-flip p={p_exact:.4f}, BH q-values={np.round(q_vals, 4).tolist()}")


if __name__ == "__main__":
    main()
