---
name: jnwb-lfp-spectral
description: Signal-agnostic filtering, Morlet wavelet complex TFR, streaming accumulation,
  generalized phase, traveling-wave PGD, single-trial oscillatory bursts, cycle-by-cycle
  waveform shape analysis, bispectrum/bicoherence, IRASA fractal/oscillatory separation,
  spatio-spectral decomposition (SSD), inter-trial phase coherence (ITPC), multiscale sample entropy (MSE/RCMSE), detrended fluctuation analysis (DFA), Lempel-Ziv complexity (LZ76/LZc/LZs), recurrence quantification analysis (RQA), permutation entropy (PE/C_JS), wavelet coherence, coherence, phase-amplitude
  coupling (PAC), comodulograms, and artifact repair.
---

# `jnwb-lfp-spectral` — LFP, Spectral Analysis & TFR Accumulation

## 1. Trigger
Continuous or trial-aligned spectra, complex time-frequency representations (TFR), wideband generalized phase and spatial traveling-wave phase gradients, single-trial transient oscillatory burst detection, multi-trial accumulation, cross-area coherence, phase-amplitude coupling (PAC), comodulograms, or artifact detection and repair on any regularly sampled signal (EEG, MEG, LFP, binned/smoothed firing rates, or synthetic series).

## 2. Routing

The "Spectra and TFR" routing rows live in [`references/spectra_and_tfr.md`](references/spectra_and_tfr.md).

The "Power and decibels" routing rows live in [`references/power_and_decibels.md`](references/power_and_decibels.md).

The "Filtering and referencing" routing rows live in [`references/filtering_and_referencing.md`](references/filtering_and_referencing.md).

The "Coupling" routing rows live in [`references/coupling.md`](references/coupling.md).

The "Artifacts" routing rows live in [`references/artifacts.md`](references/artifacts.md).

## 3. Invariants & Safeguards
1. **Cone of influence**: check `coi_mask` at edge time points; edge coefficients are contaminated by boundary zero-padding.
2. **Logarithm last**: average raw power across trials, divide by baseline, then take $10 \cdot \log_{10}$ once, at the reporting step. Never average decibels.
3. **Artifact substitution**: `repair_lfp_trials` substitutes the cross-trial median. `info` has no `frac_flagged` key: that value is the second return, and `info.get('frac_flagged', 0)` skips the check silently. The reported value is `max_fraction_trials_flagged_at_a_sample`, guarded by the `max_trial_fraction` argument (default 0.5). A sample flagged on more than that fraction of trials is treated as time-locked signal and never substituted, because past half the median is drawn mostly from flagged trials.
4. **Band edges**: `jnwb.CANONICAL_BANDS` is theta (4.0, 8.0), alpha (8.0, 14.0), beta (14.0, 30.0), low_gamma (30.0, 50.0) and high_gamma (50.0, 80.0) Hz. The band masks keep a bin when `lo <= f <= hi`, so both edges are inclusive, and a grid bin exactly at a shared edge (8 Hz, when the grid has one) counts in both adjacent bands.
5. **Phase-amplitude coupling (PAC) & power stratification**: `modulation_index`, `mean_vector_length`, `phase_amplitude_coupling`, and `comodulogram` are signal-agnostic on any regularly sampled 1-D or 2-D continuous series (EEG, iEEG, MEG, LFP, binned/smoothed firing rates, or synthetic series; never pool distinct signal classes). Before comparing conditions whose phase- or amplitude-band power differs, match trials with `stratify_trials_by_power` or `match_trials_by_covariates`; also verify `phase_resultant_length`, `bandwidth_sufficient` (`amp_band_hz` width $\ge 2 f_{p,\max}$), nonsinusoidal harmonics, `edge_trim_samples`, explicit `"time_shift"` vs `"trial_shuffle"` nulls, and BH-FDR `q_values` on comodulograms.
6. **Generalized phase & spatial traveling waves**: `generalized_phase` reports apparent phase speed (never axonal conduction velocity), which is physically meaningful only during coherent high-`pgd` epochs and requires unaliased contact spacing ($|\mathbf{k}\cdot\Delta\mathbf{r}| < \pi$, or $|\mathbf{k}|\Delta x < \pi/\sqrt{2}$ along 2-D lattice diagonals). Trim filter/Hilbert edges with `edge_trim_samples`, inspect `diagnostics["n_flat_traces"]` and `diagnostics["max_abs_dphi_rad"]`, and note that on 3-channel 1-D shafts reflection preserves PGD (`p_value >= 1/3`).
7. **Single-trial oscillatory bursts (`oscillatory_bursts`)**: Never treat `n_bursts > 0` alone as evidence of non-stationary bursting; pass `n_surrogates > 0` to evaluate `p_occupancy` and `p_rate` (see `docs/references.md` for stationary Gaussian crossing rates, FT phase-randomization null limits, and component departures). Keep `exclude_coi=True`, inspect `diagnostics["valid_duration_per_freq_s"]` across wide bands, and report `duration_ms` as wavelet-convolved supra-threshold duration.
8. **Time-frequency wavelet coherence (`wavelet_coherence`)**: Compare `coherence` against `imag_coherency`, `wpli_debiased_sq`, and `surrogate_coherence_mean` to separate trial-by-trial lagged coupling from zero-lag mixing, finite-trial bias, and shared stimulus-locked ERPs. Report global max-statistic FWER (`p_global_coherence`, `p_global_wpli`) alongside BH-FDR (`q_coherence`, `q_wpli`), and never infer lead/lag direction from unsigned `wpli` (see `docs/references.md`).
9. **Cycle-by-cycle waveform analysis (`cycle_by_cycle`)**: Pass explicit `f_range_hz` strictly inside `(0, fs / 2)` and, when high-frequency noise contaminates raw extrema, pass `lowpass_hz` strictly above `f_range_hz[1]` (wide enough to retain 2nd/3rd harmonics). Strong departures of `rise_decay_symmetry` or `peak_trough_symmetry` from `0.5` indicate nonsinusoidal waveform harmonics that can generate spurious PAC without distinct coupled oscillators; note that `is_burst` uses deterministic consistency thresholds rather than a surrogate null test.
10. **Bispectrum and bicoherence (`bicoherence`)**: Always pass explicit `n_surrogates > 0` for inference because finite-segment squared bicoherence carries an `O(1/K)` positive bias even on stationary Gaussian noise. Surrogates randomize phases at the trial level prior to Welch segmentation to preserve overlap correlations; however, plain FT randomization Gaussianizes marginals and uses no taper, so non-Gaussian stationary noise, drift/endpoint jumps, and stimulus-locked ERPs can also reject. Inspect the self-harmonic diagonal `(f, f) -> 2f` (`self_harmonic_bicoherence`, `self_harmonic_biphase`) to separate single-oscillator harmonic asymmetry from cross-frequency quadratic phase coupling.
11. **IRASA fractal/oscillatory separation (`irasa`)**: Keep output frequencies strictly at or below `fs / (2 * max(hset))` to prevent downsampling aliasing. `aperiodic_exponent` is positive (opposite sign to `spectral_tilt`'s `slope`), and finite-sample `oscillatory` residuals can be slightly negative. Note that IRASA assumes an approximately scale-free fractal background and can leak broad spectral knees or very wide peaks into `fractal` (see `docs/references.md`).
12. **Spatio-spectral decomposition (`ssd`)**: Interpret forward `patterns` (not backward `filters`) for spatial or laminar localization. The nominal noise bandwidth-ratio approximation holds for wide explicit `noise_band_hz` on flat spectra; cascaded `sosfiltfilt` attenuates narrow default flanks and `1/f` backgrounds weight the lower flank more heavily. Use `edge_trim_samples` on short trials to discard filter-edge transients, and pass `reg > 0` when sample counts are small relative to channel count (note `reg > 0` raises `effective_rank` of `C_n_reg`; see `docs/references.md`).
13. **Inter-trial phase coherence (`inter_trial_phase_coherence`)**: Compare `itpc_unbiased_sq` (not raw `itpc`, whose positive finite-trial bias scales as `1/sqrt(K)`; `itpc^2` scales as `1/K`) when conditions differ in trial count. Keep `exclude_coi=True` and use `edge_trim_s` when edge transients contaminate the window. Read `evoked_power` and `induced_power` in linear `(input units)^2` before any log transform; `total_power = evoked_power + induced_power`. Note that `"circular_shift"` rotates strictly within each frequency's valid COI window and switches to `rayleigh_z` when any trial cell is silent (`k_draw` may vary), while `"phase_randomize"` applies a uniform scalar phase offset per trial (not Fourier FFT phase randomization).
14. **Multiscale sample entropy (`multiscale_entropy`)**: Distinguish `r_mode="fixed"` (Costa et al., 2002; retains coarse-grained variance shrinkage across scales, so white noise falls with scale) from `r_mode="per_scale"` (re-standardizes SD at each scale so curves reflect correlation structure independent of variance loss). Prefer `composite=True` (RCMSE) on short trials to pool matches across all `tau` offsets and reduce undefined scales. Always pass explicit `n_surrogates > 0` for FT phase-randomized surrogates before interpreting entropy as nonlinear complexity beyond the linear Gaussian power spectrum (note plain FT randomization Gaussianizes marginals, uses no taper, and randomizes trials independently).
15. **Detrended fluctuation analysis (`detrended_fluctuation_analysis`)**: Always inspect `r_squared` before interpreting `alpha` as a scale-free exponent (`~0.5` white noise, `~1.0` pink `1/f`, `~1.5` Brownian motion). Use `order=2` or `3` when slow linear or quadratic trends contaminate continuous traces (`min_window >= order + 2`). Apply DFA to band-limited amplitude envelopes when quantifying oscillatory long-range temporal correlations (Hardstone et al., 2012). Always pass explicit `null_method` (`"time_shuffle"` to test LRTC against white noise; `"phase_randomization"` for FT surrogates preserving the empirical power spectrum) and `n_surrogates > 0`.
16. **Lempel-Ziv complexity (`lempel_ziv_complexity`)**: Choose `binarize="median"` for continuous waveforms or `"hilbert_median"` for amplitude-envelope complexity (constant envelopes map to all zeros). Set `multichannel=True` for sample-interleaved multichannel `LZc` (`multichannel=False` computes single-channel `LZs`; Schartner et al., 2015). Always pass explicit `null_method` (`"time_shuffle"` destroys temporal and cross-channel structure; `"phase_randomization"` preserves per-channel power spectra and, in multichannel mode, linear cross-channel coherence via shared phases) and `n_surrogates > 0`.
17. **Recurrence quantification analysis (`recurrence_quantification`)**: Choose either fixed `threshold` or quantile `target_rr` (`None` uses `0.05` when both are omitted); under fixed `threshold`, surrogates reuse each trial's original distance scaling. Keep `theiler_radius` large enough to exclude tangential autocorrelation along the main diagonal before interpreting `determinism`, `laminarity`, or `trapping_time`, and pass explicit `null_method` (`"time_shuffle"` or `"phase_randomization"`) and `n_surrogates > 0`.
18. **Permutation entropy (`permutation_entropy`)**: Keep `order` in `[2, 7]` so `order! << n_vectors` avoids undersampled ordinal histograms; inspect `tie_fraction` on quantized or low-resolution signals (ties break by order of appearance). Pair `entropy` (`H`) with Jensen-Shannon `statistical_complexity` (`C_JS`) to separate randomness (`H ~ 1, C_JS ~ 0`) from structured dynamics, use `weighted=True` when amplitude variance carries signal, and pass explicit `null_method` and `n_surrogates > 0`.

## 4. Minimal Workflow
```python
# Input: stochastic synthetic.
import jnwb
import numpy as np

fs = 1000.0
freqs = np.linspace(10.0, 60.0, 6)
acc = jnwb.TFRAccumulator(shape=(4, len(freqs), 2000))

rng = np.random.default_rng(42)
for _ in range(5):
    trial = rng.normal(size=(4, 2000))
    tfr = jnwb.complex_tfr(trial, fs=fs, freqs_hz=freqs)
    acc.add_trial(tfr.z, valid=tfr.coi_mask)

power = acc.power()
itc = acc.itc()
```

## 5. Verification
- Morlet $L_1$ normalization: a unit cosine at $f_0$ yields peak $|z| = 1.0$.
- `TFRAccumulator.power()` matches the offline batch computation.

## 6. Documentation
- [`docs/04_spectral_analysis_and_tfr.md`](../../docs/04_spectral_analysis_and_tfr.md)
- [`docs/coherence_and_tfr.md`](../../docs/coherence_and_tfr.md)
- [`docs/05_artifact_detection_and_repair.md`](../../docs/05_artifact_detection_and_repair.md)
