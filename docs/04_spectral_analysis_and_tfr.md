# Spectra & Decibels

Single-channel power spectra, band power, decibel formation, spectral tilt, referencing, CSD, and filtering. Cross-channel coherence and Morlet TFRs live on [Coherence & TFR](coherence_and_tfr.md); the [End-to-End tutorial](tutorials/01_end_to_end_analysis.md) runs spectra, band power, and decibels.

---

## 1. Canonical Frequency Bands & Spectral Decomposition (`jnwb.spectral`)

### Canonical Frequency Bands (`CANONICAL_BANDS`)

One band table, shared across modules:

```python
import numpy as np
import jnwb

bands = jnwb.CANONICAL_BANDS
# Default:
# - theta: (4.0, 8.0) Hz
# - alpha: (8.0, 14.0) Hz
# - beta: (14.0, 30.0) Hz
# - low_gamma: (30.0, 50.0) Hz
# - high_gamma: (50.0, 80.0) Hz

# Seeded synthetic inputs shared by the examples on this page
rng = np.random.default_rng(0)
t = np.arange(2000) / 1000.0
lfp_trace = np.sin(2 * np.pi * 20.0 * t) + 0.5 * rng.normal(size=t.size)
baseline = rng.uniform(1.0, 2.0, size=(4, 10))
power = baseline * rng.uniform(1.2, 2.5, size=(4, 10))
lfp_multichannel = rng.normal(size=(6, 2000))
lfp_probe = 1e-4 * lfp_multichannel  # Volts, ordered along probe depth
```

### Power Spectral Density (`compute_psd`, `compute_multitaper_psd`) & Band Power (`band_power`)

```python
# Compute Welch PSD (returns frequencies and psd arrays)
freqs, psd = jnwb.compute_psd(lfp_trace, fs=1000.0)

# Compute DPSS multitaper PSD with explicit energy normalization
# nw: time-half-bandwidth product; k_tapers defaults to int(2*nw - 1)
freqs_mt, psd_mt = jnwb.compute_multitaper_psd(lfp_trace, fs=1000.0, nw=3.0, k_tapers=5)

# Extract the scalar mean PSD over a frequency range (e.g. beta: 14-30 Hz)
beta_power_val = jnwb.band_power(
    lfp_trace, fs=1000.0, freq_range_hz=(14.0, 30.0), normalize=False,
)
```

`band_power` returns `mean(PSD[mask])`, a spectral **density**, in input-units^2/Hz. It is
independent of the bandwidth, so bands of different widths are comparable to each other as
densities but are *not* band powers: on white noise a 2 Hz band and a 30 Hz band return
nearly the same number. If you want power in the band, integrate the PSD yourself:

```python
freqs, psd = jnwb.compute_psd(lfp_trace, fs=1000.0)
mask = (freqs >= 14.0) & (freqs <= 30.0)
beta_power_integrated = np.trapezoid(psd[mask], freqs[mask])  # input-units^2
```

With `normalize=True` the result is in dB: `10 * log10` of a ratio of two densities over the
same band, so the per-Hz factor cancels inside the ratio.

![Welch and multitaper PSDs with the canonical bands shaded](assets/figures/fig11_spectra_canonical_bands.png#only-light)
![Welch and multitaper PSDs with the canonical bands shaded](assets/figures/fig11_spectra_canonical_bands.dark.png#only-dark)

Synthetic. `jnwb.compute_psd` (Welch) and `jnwb.compute_multitaper_psd` (DPSS) estimate the spectrum of one seeded signal: a random-walk background with one rhythm in each of the alpha, beta and low gamma bands. Alternate `jnwb.CANONICAL_BANDS` are shaded, so every band edge is visible. Both estimates place the same three peaks.

### Decibel Formation (`aggregate_to_db`, `to_db`, `DB_AGGREGATIONS`)

Take the logarithm **last**. Form the per-unit ratio `P / P0`, aggregate the *ratios*, and
convert once. Averaging decibels is a Jensen error, `mean(log x) != log(mean x)`, and it
biases every unit by its own noisiness, so a noisier channel is pulled toward a different
answer than a quiet one measuring the same effect.

`to_db(ratio)` is the bare conversion and cannot enforce anything: by the time a caller holds
decibels, the mistake is already available. `aggregate_to_db` is the enforcing form: it owns
the whole ratio-aggregate-log sequence, so the correct order is the only order reachable
through it.

```python
# power, baseline: (n_units, n_trials), ratio-scale and non-negative
db = jnwb.aggregate_to_db(power, baseline, how="mean_of_ratios", aggregate_over=1)

# Element-wise conversion, no aggregation -- still logs exactly once
db_per_trial = jnwb.aggregate_to_db(power, baseline, how="mean_of_ratios")
```

**`how` has no default, on purpose.** The two members of `DB_AGGREGATIONS` are different
estimands, not implementation details:

| `how` | Estimand | Weighting |
|---|---|---|
| `"mean_of_ratios"` | mean of each unit's own ratio | every unit counts equally |
| `"ratio_of_means"` | summed power over summed baseline | each unit weighted by its baseline power |

They coincide when the baseline is constant across the aggregated axis, and in general differ. In general
`sum_c P_c / sum_c P0_c = sum_c w_c (P_c / P0_c)` with `w_c = P0_c / sum_j P0_j`, so
`"ratio_of_means"` is a baseline-weighted version of the very same per-unit ratios. A silent
default would pick one of these for you.

**`"mean_of_ratios"` reads high when the baselines are noisy.** Dividing by a noisy estimate
inflates the average ratio, because `E[1/b] > 1/E[b]`. For Gaussian noise and a baseline averaged
over `K` independent, equal-variance spectral estimates (trials x tapers), and independent of the
signal interval, the expected ratio is multiplied by `K / (K - 1)`: +3 dB at `K = 2`, +0.5 dB at
`K = 10`, and no finite value at `K = 1` (one trial, one taper). At 0 Hz and Nyquist the estimates
are real, so the factor is `K / (K - 2)`, with no finite value up to `K = 2`. Multitaper bins within
the half-bandwidth of 0 Hz or Nyquist, or on a steep spectrum, break these conditions and read higher
still: +4 dB at 1 Hz, not +1 dB, for one trial of a random walk with 5 tapers and `nw=3`. Aggregating
over more units does not remove it. Average each unit's baseline over enough trials and tapers before
forming the ratio, or use `"ratio_of_means"`.

**Geometric mean is deliberately rejected** rather than offered as a third option, because
`10*log10(geomean(r))` is *identically* `mean(10*log10(r))`: the same number as
mean-of-decibels under another name. Passing `how="geomean"` raises and says so.

**Negative input raises.** Ratio-scale power is non-negative by definition, whereas decibel
arrays routinely carry negative values, so handing decibels to this function usually fails
loudly instead of returning a plausible wrong number. Treat that as a guard, not a proof: an
all-positive decibel array is indistinguishable from power by inspection, so the contract still
stands. Pass power and baseline, never decibels.

`nan_policy="omit"` aggregates over non-NaN entries only. Artifact repair legitimately leaves
NaNs behind, so this is a real choice, but never a silent one.

### Direct Relative Power (`relative_power`)

`relative_power` forms the ratio against baseline under a named model:

```python
# Linear mean of ratios: E[P / B] (equal unit weighting)
rel_linear = jnwb.relative_power(power, baseline, model="mean_of_ratios", axis=0)

# Linear ratio of means: E[P] / E[B] (baseline-power-weighted average)
rel_weighted = jnwb.relative_power(power, baseline, model="ratio_of_means", axis=0)

# Decibels without spatial/trial aggregation: 10 * log10(P / B)
rel_db = jnwb.relative_power(power, baseline, model="log_ratio")
```

The model names are in `jnwb.RELATIVE_POWER_MODELS`. The returned estimand is the requested
one; nothing converts silently between linear and decibel.

`baseline` is a scalar or has `power`'s number of dimensions; a per-frequency baseline against
`(n_freqs, n_times)` power is `baseline[:, None]`. A baseline with fewer dimensions raises
`ValueError`, as in `aggregate_to_db`.

![Power Ratio Aggregation and Log-Last Rule](assets/figures/fig06_aggregate_to_db.png#only-light)
![Power Ratio Aggregation and Log-Last Rule](assets/figures/fig06_aggregate_to_db.dark.png#only-dark)

Panel A of that figure is synthetic per-unit power ratios on the ratio scale. Panel B puts the two
`jnwb.aggregate_to_db` contracts beside the mean of per-unit decibels, which is the Jensen error
the log-last rule forbids, and prints all three in dB so the gap is a number rather than a claim.

### Spectral Tilt, Harmonic Analysis & Referencing

```python
# Log-log slope of the spectrum from a time series (negative for 1/f; see below)
tilt_res = jnwb.spectral_tilt(lfp_trace, fs=1000.0, freq_range_hz=(1.0, 100.0))
slope = tilt_res["slope"]

# Direct aperiodic fit on pre-computed spectrum (fixed or knee mode)
# freqs: (n_freqs,) in Hz, strictly positive; psd: (..., n_freqs) in (U_in)^2/Hz
keep = freqs > 0  # the 0 Hz bin from compute_psd is refused
fit_res = jnwb.aperiodic_fit(freqs[keep], psd[..., keep], freq_range_hz=(2.0, 40.0), mode="fixed")
# Returns jnwb.AperiodicFitResult with offset, exponent (positive for 1/f decay), knee, r_squared, accepted

# Harmonic distortion analysis
harmonics = jnwb.harmonic_analysis(lfp_trace, fs=1000.0, harmonic_orders=3)

# Spatial referencing schemes
bipolar_data = jnwb.bipolar_reference(lfp_multichannel)
laplacian_data = jnwb.laplacian_reference(lfp_multichannel)

# Causal band-limited amplitude envelope and filter group delay (ms)
envelope, delay_ms = jnwb.causal_band_envelope(lfp_trace, fs=1000.0, band_hz=(8.0, 14.0), smooth_ms=50.0)

# 1D Voltage Curvature (d2V/dz2 in V/m^2) and Current Source Density (CSD in A/m^3)
# lfp_probe: (n_channels, n_times) in Volts, ordered along probe depth
curv = jnwb.voltage_curvature_1d(lfp_probe, pitch_um=100.0, axis=0)
# CSD requires explicit extracellular conductivity (e.g. 0.3 S/m for cortex)
csd = jnwb.current_source_density_1d(lfp_probe, pitch_um=100.0, conductivity_s_per_m=0.3, axis=0)
```

**The CSD sign is the interpretation.** Output is in $\text{A}/\text{m}^3$, and the sign
convention is fixed: *negative* is a current **sink**, inward transmembrane current, the
signature of excitatory synaptic input; *positive* is a current **source**, the outward
return current. Reading the map with the opposite sign inverts every conclusion about
which depth receives input, so check the convention before comparing against a figure
from elsewhere. The opposite convention is also in common use. A sink at a given depth
is evidence of current entering there, not of which structure supplied it.

![Power Spectral Density and Aperiodic Tilt](assets/figures/fig04_psd_spectral_tilt.png#only-light)
![Power Spectral Density and Aperiodic Tilt](assets/figures/fig04_psd_spectral_tilt.dark.png#only-dark)

Panel A of that figure is a synthetic trace built as a random-walk background, whose spectrum
falls as 1/f squared, plus a 10 Hz rhythm, and panel B is `jnwb.aperiodic_fit` recovering the
log-log slope, near -2, from the `jnwb.compute_psd` spectrum drawn under it, over 15-90 Hz
because the fit removes no peaks; `robust=True` lessens a peak's bias without removing it.

**Two signs for one spectrum.** The aperiodic exponent is positive, as in FOOOF: slope =
-exponent. `aperiodic_fit` returns that exponent, near +2 for this trace. `spectral_tilt`
returns the slope, near -2, under the key `slope`.

### Wideband Generalized Phase & Traveling Waves (`generalized_phase`)

`generalized_phase(data, fs, *, freq_range_hz=(5.0, 40.0), channel_positions=None, pitch_um=None, n_surrogates, ...)` computes wideband generalized phase in `[-pi, pi]`, amplitude, and instantaneous frequency via PCHIP interpolation over negative-frequency epochs, returning a `GeneralizedPhaseResult`. When `channel_positions` or `pitch_um` is supplied on at least `D + 2` channels, it also estimates circular spatial phase gradients (requiring unaliased spacing `|k . dr| < pi`), Phase Gradient Directionality (`pgd`), unit propagation `direction`, apparent phase `speed` (interpretable during high-`pgd` wave epochs), and one-sided (`"greater"`) spatial-shuffle `p_value` over non-trimmed samples (`edge_trim_samples`).

### Single-Trial Oscillatory Burst Detection (`oscillatory_bursts`)

`oscillatory_bursts(data, fs, freqs_hz, *, n_cycles=7.0, threshold_medians=6.0, min_cycles=1.0, exclude_coi=True, n_surrogates, ...)` normalizes `complex_tfr` Morlet power per frequency by its pooled cone-of-influence-valid median, extracts 8-connected supra-threshold 2-D regions lasting at least `min_cycles` cycles at their peak frequency, and returns an `OscillatoryBurstsResult` with per-event bounding-box timings, durations, frequency spans, `burst_rate_hz` (over union COI-valid duration; inspect `diagnostics["valid_duration_per_freq_s"]` across wide bands), `burst_occupancy`, and scalar `burst_time_occupancy`. Under well-resolved Morlet quadrature, stationary Gaussian noise crosses `k` times its median with probability $2^{-k}$ (`1.56%` at `k = 6`); set `n_surrogates > 0` to test occupancy and rate against PSD-matched plain Fourier phase-randomized surrogates (`p_occupancy`, `p_rate`), noting that FT randomization tests stationary linear Gaussianity (non-Gaussian stationary marginals, unwindowed drift/endpoint jumps, and stimulus-locked evoked responses can also reject). Measured durations reflect the wavelet-convolved envelope above threshold, and constant-amplitude tonic oscillations evaluated inside COI produce zero bursts.

### Time-Frequency Wavelet Coherence (`wavelet_coherence`)

`wavelet_coherence(x, y, fs, freqs_hz, *, n_cycles=5.0, exclude_coi=True, n_surrogates, signal_class=...)` computes across-trial Morlet wavelet coherence (`coherence`), signed imaginary coherency (`imag_coherency`, positive when `x` leads `y`), unsigned `wpli` and `wpli_debiased_sq`, and `phase_diff` on aligned 2-D `(n_trials, n_times)` pairs (`n_trials >= 2`), returning a `WaveletCoherenceResult`. Setting `n_surrogates > 0` permutes trial pairings of `y` to preserve per-trial spectra and shared stimulus-locked ERPs (`surrogate_coherence_mean`), reporting pointwise BH-FDR maps (`q_coherence`, `q_wpli`) and global max-statistic FWER p-values (`p_global_coherence`, `p_global_wpli`) for trial-by-trial induced coupling.

### Cycle-by-Cycle Waveform Analysis (`cycle_by_cycle`)

`cycle_by_cycle(data, fs, f_range_hz, *, lowpass_hz=None, filter_order=4, center_extrema="peak", ..., signal_class=...)` segments 1-D or 2-D signals into time-domain oscillation cycles by bracketing extrema with a zero-phase narrowband filter and localizing peaks, troughs, and half-amplitude flank crossings on the demeaned broadband (or optionally low-passed) waveform, returning a `CycleByCycleResult` with per-cycle `period_ms`, `volt_amp`, `rise_decay_symmetry`, `peak_trough_symmetry`, `monotonicity`, consistency-based `is_burst` flags, and burst-cycle means. Strong departures from `0.5` symmetry diagnose nonsinusoidal harmonics that can confound narrowband PAC.

### Bispectral & Bicoherence Analysis (`bicoherence`)

`bicoherence(data, fs, *, nperseg=None, noverlap=None, window="hann", detrend="constant", f_max_hz=None, normalization="kim_powers", n_surrogates, alpha=0.05, rng=42, signal_class=...)` evaluates the bispectrum, squared bicoherence (`"kim_powers"` Cauchy-Schwarz in `[0, 1]` or `"skewness"`), biphase, and self-harmonic diagonal `(f, f) -> 2f` across the interior principal triangle `0 < f2 <= f1`, `f1 + f2 < fs / 2`, `f1 + f2 <= f_max_hz`, returning a `BicoherenceResult`. Finite-segment squared bicoherence carries an `O(1/K)` positive bias on stationary Gaussian noise; pass `n_surrogates > 0` for trial-level Fourier phase-randomized surrogates (preserving Welch overlap correlation) with pointwise Phipson-Smyth `p_values`, BH-FDR `q_values`, and global max-statistic FWER `p_global`. Diagonal peaks at `(f, f)` flag nonsinusoidal second-harmonic waveform asymmetry.

### Irregular-Resampling Auto-Spectral Analysis (`irasa`)

`irasa(data, fs, *, freq_range_hz=None, hset=(1.10..1.90), nperseg=None, noverlap=None, fit_aperiodic=True, signal_class=...)` separates scale-free fractal (`1/f^beta`) power from narrowband oscillatory peaks nonparametrically by taking the median geometric mean of Welch Hann-windowed spectra across reciprocal polyphase-resampled `(h, 1/h)` pairs, returning an `IRASAResult` with `mixed`, `fractal`, `oscillatory = mixed - fractal`, and optional log-log OLS `aperiodic_exponent` (positive for `1/f^beta` decay), `aperiodic_offset`, and `aperiodic_r2`. Frequencies are restricted to `<= fs / (2 * max(hset))` to prevent resampling aliasing.

### Spatio-Spectral Decomposition (`ssd`)

`ssd(data, fs, signal_band_hz, *, noise_band_hz=None, noise_gap_hz=1.0, filter_order=2, n_components=None, rank_tol=1e-6, reg=0.0, edge_trim_samples=0, signal_class=...)` solves the rank-reduced generalized eigenvalue problem maximizing narrowband power in `signal_band_hz` relative to flanking broadband noise, returning an `SSDResult` with backward `filters`, Haufe forward activation `patterns`, descending SNR `eigenvalues`, and projected `sources` (`Var(sources[j]) == eigenvalues[j]`, scaled in flanking-noise SD units when `reg == 0`; `W^T C_n_reg W = I_k` when `reg > 0`). Use `patterns` (not `filters`) for spatial or laminar depth localization.

### Inter-Trial Phase Coherence (`inter_trial_phase_coherence`)

`inter_trial_phase_coherence(data, fs, freqs_hz, *, n_cycles=6.0, null_method, n_surrogates, rng=42, edge_trim_s=0.0, exclude_coi=True, coi_sigma=None, signal_class=...)` computes time-frequency phase locking and linear power decomposition across trial-aligned 2-D `(n_trials, n_times)` or 3-D `(n_trials, n_channels, n_times)` signals via `complex_tfr`, returning an `ITPCResult`. It reports raw `itpc`, trial-count-unbiased squared coherence `(K * itpc^2 - 1) / (K - 1)`, the finite-sample Zar/Berens Rayleigh approximation `rayleigh_p`, and linear `total_power = evoked_power + induced_power` (`evoked_fraction` in `[0, 1]`). Silent or constant-DC trials are excluded from `n_trials_effective` rather than assigned phase `0`. Setting `n_surrogates > 0` runs `"circular_shift"` (within each frequency's valid COI window) or `"phase_randomize"` (per-trial uniform scalar phase offset, not Fourier FFT phase randomization) with Phipson-Smyth `p_values`, BH-FDR `q_values` (assuming independence/PRDS across correlated Morlet bins), and max-statistic FWER `p_global`.

### Multiscale Sample Entropy (`multiscale_entropy`)

`multiscale_entropy(data, *, scales=10, m=2, r=0.2, r_mode="fixed", composite=True, n_surrogates, rng=42, signal_class=...)` computes coarse-grained Sample Entropy (MSE; `composite=False`) or Refined Composite MSE (RCMSE; `composite=True`, pooling match counts across all `tau` offsets) on 1-D `(n_samples,)` or 2-D `(n_trials, n_samples)` signals (normalizing trials independently and pooling match counts with no cross-trial pairs), returning a `MultiscaleEntropyResult` with `entropy`, `match_counts_m`, `match_counts_m1` (`0 <= A <= B` guaranteed), `complexity_index`, and `mse_slope`. Choose `r_mode="fixed"` to retain coarse-grained variance shrinkage across scales or `r_mode="per_scale"` to re-standardize at every scale. Pass `n_surrogates > 0` for Algorithm 1 FT phase-randomized surrogates testing complexity beyond the empirical amplitude spectrum (`p_values`, BH-FDR `q_values` assuming independence/PRDS across correlated scales, and matched-domain `p_complexity`).

### Detrended Fluctuation Analysis (`detrended_fluctuation_analysis`)

`detrended_fluctuation_analysis(data, *, window_sizes=None, min_window=None, max_window=None, n_windows=12, order=1, overlap=0.5, null_method, n_surrogates, rng=42, signal_class=...)` computes the pooled DFA scaling exponent `alpha` (OLS slope of `log10 F(n)` versus `log10 n`) on 1-D `(n_samples,)` or 2-D `(n_trials, n_samples)` continuous traces or band-limited amplitude envelopes using thin-QR polynomial detrending (`order` in `{1, 2, 3}`), returning a `DFAResult` with `alpha`, `r_squared`, `window_sizes`, `fluctuation`, `n_segments_per_window`, and `per_trial_alpha`. Typical values are `~0.5` (white noise), `~1.0` (pink `1/f`), and `~1.5` (Brownian motion). Higher `order` removes linear or quadratic drift (`min_window >= order + 2`). Pooled `alpha` weights active trials by raw amplitude (`per_trial_alpha` is scale-invariant); segments are forward-only (trailing remainders dropped). Set `n_surrogates > 0` with `null_method="time_shuffle"` (tests LRTC against white noise) or `"phase_randomization"` (FT surrogates preserving the empirical power spectrum).

### Lempel-Ziv Complexity (`lempel_ziv_complexity`)

`lempel_ziv_complexity(data, *, binarize="median", multichannel=False, null_method, n_surrogates, rng=42, signal_class=...)` computes exact exhaustive LZ76 phrase counts normalized by `n / log2(n)`, returning an `LZComplexityResult` with `lzc`, `raw_count`, `per_trial_lzc`, `per_trial_raw_count`, and `sequence_length`. Choose `binarize="median"` on continuous traces or `"hilbert_median"` on demeaned analytic amplitude envelopes; set `multichannel=True` on `(n_channels, n_samples)` or `(n_trials, n_channels, n_samples)` arrays for sample-interleaved multichannel `LZc` (`multichannel=False` computes single-channel `LZs`). Set `n_surrogates > 0` with `null_method="time_shuffle"` (breaks temporal and cross-channel structure) or `"phase_randomization"` (uses shared phases across channels within each multichannel trial to preserve per-channel power spectra and cross-channel linear coherence).

### Recurrence Quantification Analysis (`recurrence_quantification`)

`recurrence_quantification(data, *, embed_dim=3, delay=1, threshold=None, target_rr=None, metric="euclidean", min_line=2, theiler_radius=1, null_method, n_surrogates, rng=42, signal_class=...)` builds delay-embedded symmetric recurrence plots over off-Theiler pairs (`|i - j| >= theiler_radius`) and returns a `RecurrenceQuantificationResult` with `recurrence_rate`, `determinism`, `laminarity`, `trapping_time`, `mean_diagonal_length`, `max_diagonal_length`, `diagonal_entropy`, and `max_vertical_length`. Pass either fixed `threshold` or quantile `target_rr` (default `0.05` when both are omitted). Set `n_surrogates > 0` with `null_method="time_shuffle"` or `"phase_randomization"`; under fixed `threshold`, surrogates reuse each trial's original distance scaling.

### Permutation Entropy (`permutation_entropy`)

`permutation_entropy(data, *, order=3, delay=1, weighted=False, null_method, n_surrogates, rng=42, signal_class=...)` encodes ordinal patterns of length `order` (`2..7`) via vectorized Lehmer ranking with stable order-of-appearance tie breaking (which biases `H` downward on flat or quantized series) and returns a `PermutationEntropyResult` with normalized `entropy` (`H`), `raw_entropy` (nats), Jensen-Shannon `statistical_complexity` (`C_JS = Q_J * H`, averaged across active trials as `mean(Q_J_t * H_t)`), `js_divergence` (`Q_J`), `pattern_probs`, and `tie_fraction`. Set `weighted=True` to weight patterns by local embedded vector variance evaluated on unit-scaled traces. Set `n_surrogates > 0` with `null_method="time_shuffle"` or `"phase_randomization"` for two-sided Phipson-Smyth surrogate tests on both `H` and `C_JS`.

## 2. Digital Filtering (`jnwb.filtering`)

Zero-phase (`zero_phase=True`, acausal forward-backward) and causal (`zero_phase=False`) filtering via Second-Order Sections (SOS):

```python
# Zero-phase Butterworth bandpass filter (14-30 Hz beta band)
beta_lfp = jnwb.bandpass_filter(lfp_trace, fs=1000.0, low_cut_hz=14.0, high_cut_hz=30.0, order=4, zero_phase=True)

# 60 Hz line-noise notch filter
clean_lfp = jnwb.notch_filter(lfp_trace, fs=1000.0, freq_hz=60.0, q=30.0, zero_phase=True)
```

The methods on this page are cited in [References](references.md).
