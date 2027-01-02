# Spikes & Onset Dynamics

PSTHs, response metrics, spike-LFP phase locking, causal smoothing, onset fitting and population trajectories. The [End-to-End tutorial](tutorials/01_end_to_end_analysis.md) runs the PSTH, smoothing and onset fit.

---

## 1. Spike Analysis, Response Metrics & Phase Locking (`jnwb.spiking`, `jnwb.viz`)

### Raster & PSTH Construction (`raster_psth`)

```python
import jnwb

# st: sorted spike times in seconds (float array)
# onsets: trial onset timestamps in seconds (float array)
# win_ms: (start_ms, end_ms) window relative to onset
# bin_ms: bin width in milliseconds
# Returns: (bin_centers_ms, mean_rate_hz, sem_rate_hz)
time_bins_ms, rate_hz, sem_hz = jnwb.raster_psth(
    st=spike_times_s,
    onsets=trial_onsets_s,
    win_ms=(-200.0, 600.0),
    bin_ms=10.0
)
```

![Spike Raster and PSTH](assets/figures/fig02_raster_psth.png#only-light)
![Spike Raster and PSTH](assets/figures/fig02_raster_psth.dark.png#only-dark)

Panel A of that figure is a synthetic raster over 30 trials; panel B is `jnwb.raster_psth` on the
same spikes, mean rate ±1 SEM. Both share one time axis, so what the binning discards is read off
the pair; bins are right-open, so a spike on a bin edge falls in the later bin.

### Response Metrics & Significance Classification

```python
# Returns baseline_rate, response_rate, response_count, response_zscore, latency,
# n_trials, the per-trial rates and counts of each window, and the window lengths.
# The windows are in SECONDS, as their names say; raster_psth(win_ms=) above is in
# milliseconds, and both take a float 2-tuple, so the suffix is the only guard
# against a factor of 1000.
metrics = jnwb.compute_response_metrics(
    spike_times=spike_times_s,
    epoch_onsets=trial_onsets_s,
    baseline_window_s=(-0.2, 0.0),
    response_window_s=(0.0, 0.4),
)

# pvalue is the two-sided conditional binomial test on the spike counts summed
# over trials: exact for unequal windows, it assumes Poisson firing within a
# trial and falls as trials accumulate. Bursting makes it too small, by the
# amount help(jnwb.classify_response_significance) states. A significant response needs both
# |response_zscore| >= zscore_threshold (the effect size) and pvalue < alpha.
sig_result = jnwb.classify_response_significance(metrics, zscore_threshold=2.58, alpha=0.01)
print("Significant:", sig_result["is_significant"])
print("Binomial p-value:", sig_result["pvalue"])
# "undefined" means the baseline had no across-trial variance: the z-score is
# NaN and no classification was made. pvalue still reports the counts test.
print("Confidence:", sig_result["confidence"])
```

`compute_response_metrics` builds the trial firing-rate and z-score dictionary that `classify_response_significance` tests.

### Spike-LFP Phase Locking (`phase_locking_index`)

Computes circular phase distribution, Rayleigh circular non-uniformity test, and descriptive peak-to-mean histogram contrast of spike occurrences relative to an LFP phase time series. Key `'pli'` is maintained strictly as a backwards-compatibility alias for `'peak_to_mean_contrast'`:

```python
pli_result = jnwb.phase_locking_index(
    unit_spike_times=spike_times_s,
    lfp_phase=lfp_instantaneous_phase,
    lfp_timestamps=lfp_times_s,
    n_bins=18
)
print("Peak-to-mean contrast:", pli_result["peak_to_mean_contrast"])
print("Preferred Phase (rad):", pli_result["preferred_phase"])
print("Rayleigh z:", pli_result["rayleigh_z"], "p-value:", pli_result["rayleigh_pvalue"])
```

### Pairwise Phase Consistency (`pairwise_phase_consistency`)
Unlike heuristic histogram contrast or PLV/PLI, which has positive sample-size bias ($\mathbb{E}[\text{PLV}] \sim 1/\sqrt{N}$ under noise), Vinck et al. (2010)'s Pairwise Phase Consistency (PPC) is an asymptotically unbiased estimator of squared phase synchronization and is the **recommended estimator** for population and across-unit comparisons:

$$\text{PPC} = \frac{2}{N(N-1)} \sum_{j=1}^{N-1} \sum_{k=j+1}^N \cos(\theta_j - \theta_k)$$

```python
# phases: 1D array of spike phase angles in radians
ppc_val = jnwb.pairwise_phase_consistency(spike_phases_rad)
```

![Phase-locked and uniform-phase spike histograms on polar axes](assets/figures/fig15_spike_phase_locking.png#only-light)
![Phase-locked and uniform-phase spike histograms on polar axes](assets/figures/fig15_spike_phase_locking.dark.png#only-dark)

Panel A is synthetic: 400 seeded spikes drawn from a von Mises phase preference centered at 0.79 rad against a 10 Hz LFP. `preferred_phase` reports the center of the fullest 20° bin, 0.87 rad; the Rayleigh z is 207.8 and PPC of 0.518 (`jnwb.phase_locking_index`, `jnwb.pairwise_phase_consistency`). Panel B, a uniform-phase control of the same count, has a PPC of −0.001 and a Rayleigh z of 0.8; bars count spikes per 20° bin.

---

## 2. Smoothing: Causal vs. Acausal Profiles (`jnwb.onset_fitting`, `jnwb.spiking`)

### Symmetrical Acausal Smoothing (`gaussian_smooth_rate`)
For display PSTHs, firing rate profiles, and latent trajectories where temporal centering without phase delay is desired:

```python
# Symmetrical Gaussian smoothing (sigma_ms kernel standard deviation)
smooth_psth = jnwb.gaussian_smooth_rate(rate_hz, bin_ms=10.0, sigma_ms=20.0)
```

### The Causal Smoothing Invariant (`causal_exp_smooth`)
To determine response onset latency accurately, smoothing must be strictly **causal (forward-only)**. Centered (Gaussian or acausal boxcar) filters propagate future post-stimulus spikes backward in time, artificially shifting the apparent onset earlier than physical reality.

```python
# Causal forward-only exponential smoothing
smoothed_rate = jnwb.causal_exp_smooth(rate_hz, bin_ms=5.0, tau_ms=30.0)
```

The figure of a rate step smoothed both ways is in [Common Mistakes, section 8](common_mistakes.md#8-ignoring-causal-filter-group-delay-in-onset-latency).

### Mathematical Latency Properties & Hazards
A causal filter introduces an inherent, deterministic time delay:
1. **Impulse Response Centroid (Mean Delay)**:
   $$\bar{t} = \int_0^\infty t \cdot \frac{1}{\tau} e^{-t/\tau} dt \approx \tau_{\text{ms}}$$
2. **Step Response 50% Amplitude Rise Delay**:
   $$t_{50\%} = \tau_{\text{ms}} \cdot \ln(2) \approx 0.693 \cdot \tau_{\text{ms}}$$
3. **Step Response 10% Amplitude Rise Delay**:
   $$t_{10\%} = \tau_{\text{ms}} \cdot \ln\left(\frac{1}{0.9}\right) \approx 0.105 \cdot \tau_{\text{ms}}$$

$$t_{\text{observed}} = t_{\text{signal}} + t_{\text{estimator}}(\tau, \Delta t)$$

> **Hazard Warning**: Compare onsets only between traces smoothed with the same `tau_ms`. The delays above belong to a latency read as a threshold crossing on the smoothed trace, and only such a latency is corrected by them. A fitted $t_0$ is not a crossing: on a step response it is independent of $\tau$, and on a graded rise it moves with $\tau$ by an amount that depends on the rise, so no fixed correction applies. A difference between traces smoothed at different $\tau$, or between bandpass envelopes with different rise kinetics, is a difference between the filters.

---

## 3. Causality-Bounded Exponential Onset Fitting (`jnwb.onset_fitting`)

`jnwb.fit_exponential_onset` fits a parameterized rise model (`jnwb.onset_model`) to estimate the takeoff time $t_0$ of the trace it is given:

$$y(t) = \begin{cases} \text{baseline}, & t < t_0 \\ \text{baseline} + \text{amplitude} \cdot \left(1 - e^{-(t - t_0)/\tau}\right), & t \ge t_0 \end{cases}$$

```python
import jnwb

# t_ms: (n_times,) array of millisecond timestamps
# rate: (n_times,) PSTH firing rate in Hz
fit = jnwb.fit_exponential_onset(
    t_ms,
    rate,
    t0_bounds_ms=(0.0, 400.0),          # Physical causality boundaries
    baseline_window_ms=(-100.0, 0.0)    # Pre-stimulus baseline interval
)

print(f"Onset t0: {fit['t0']:.2f} ms")
print(f"Time constant tau: {fit['tau']:.2f} ms")
print(f"Amplitude: {fit['amplitude']:.2f} Hz")
print(f"Goodness-of-fit R2: {fit['r2']:.4f}")
print(f"Optimizer Bound Status: {fit['bound_status']}")
```

![Causal Exponential Smoothing and Onset Latency Fit](assets/figures/fig03_onset_fitting.png#only-light)
![Causal Exponential Smoothing and Onset Latency Fit](assets/figures/fig03_onset_fitting.dark.png#only-dark)

That figure draws one `jnwb.fit_exponential_onset` result over the causally smoothed synthetic rate it
was fitted to, with the recovered $t_0$ beside the ground-truth $t_0$ the signal was built from.

### Boundary Status & Censoring Flags (`bound_status`)
When an onset lies outside the search interval (e.g. pre-stimulus noise or unconstrained drift), nonlinear least squares pins $t_0$ against the outer bounds while reporting `converged: True`. `bound_status` reports whether $t_0$ sits at an end of `t0_bounds_ms`. It checks $t_0$ alone: `tau`, `amplitude` and the quality of the fit do not enter it.

| `bound_status` Value | Interpretation | Inferential Action |
|----------------------|----------------|--------------------|
| `None` | $t_0$ is inside `t0_bounds_ms` | Read `r2` and `tau` before reporting $t_0$: a fit to a flat noise PSTH usually reads `None`, with `tau` at an end of `tau_bounds_ms` and `r2` near 0 |
| `"lower"` | Pinned at lower boundary ($t_0 \approx t_0^{\text{lo}}$) | Flagged as censored; pre-stimulus noise |
| `"upper"` | Pinned at upper boundary ($t_0 \approx t_0^{\text{hi}}$) | Flagged as censored; non-responsive or late excursion |

---

## 4. Population State-Space Trajectories (`jnwb.trajectory`)

`jnwb.trajectory` projects multi-unit population activity across time into low-dimensional latent state spaces:

```python
import jnwb

# `compute_population_trajectory` builds the same matrix via `build_time_resolved_matrix`,
# z-scores each unit across trials and time bins, and takes the top `n_components` via SVD.

# Assemble the time-resolved population tensor: (n_trials, n_units, n_bins)
X, unit_ids, bin_centers = jnwb.build_time_resolved_matrix(
    session, area="V1", epochs_df=trials_df, time_window_ms=(-1000, 2000),
)

# Low-dimensional population trajectory, from the same three inputs.
# Returns a dict: trajectory (n_trials, n_components, n_bins), explained_variance_ratio
# and explained_variance_per_component (each (n_components,), as in scikit-learn's PCA),
# unit_ids, bin_centers.
trajectory_res = jnwb.compute_population_trajectory(
    session, area="V1", epochs_df=trials_df, time_window_ms=(-1000, 2000), n_components=3,
)
```

### Rotational population dynamics (`jpca`)

`jpca(trajectories, *, dt_s, n_surrogates, ...)` fits the exact least-squares skew-symmetric
dynamical matrix $M_{\text{skew}}$ to `(n_conditions, n_times, n_neurons)` trajectories
([Churchland et al., 2012](references.md#representational-analysis)) and tests $R^2_{\text{skew}}$
against a separable covariance-matched Gaussian tensor surrogate null preserving condition, time,
and neuron marginal covariances ([Elsayed & Cunningham, 2017](references.md#representational-analysis)),
returning a `JPCAResult`. Midpoint finite differences eliminate first-order Euler shrinkage bias on
pure rotations, and smooth non-rotational dynamics are rejected by the covariance-matched null.

### Demixed principal component analysis (`dpca`)

`dpca(X, *, n_surrogates, ...)` partitions centered `(n_neurons, *factor_dims)` activity into
orthogonal ANOVA marginalizations and solves regularized reduced-rank encoder-decoder projections
per marginalization ([Kobak et al., 2016](references.md#representational-analysis)), returning a
`DPCAResult` with per-component `demixing_scores` and optional per-neuron cell-permutation
`p_values`.

### Shared-vs-private factor analysis & subspace alignment (`factor_analysis`, `subspace_alignment`)

`factor_analysis(X, *, n_factors, ...)` separates shared low-rank population covariance from
per-feature private noise via Woodbury EM ([Rubin & Thayer, 1982](references.md#representational-analysis);
[Yu et al., 2009](references.md#representational-analysis)), returning a `FactorAnalysisResult` with
orthonormalized `shared_basis`, `shared_variance_fraction`, `effective_shared_dim`, and optional CV
dimensionality selection. `subspace_alignment(A, B, *, n_surrogates, ...)` computes exact principal
angles ([Björck & Golub, 1973](references.md#representational-analysis)) and covariance-weighted
alignment indices with random-subspace alignment and orthogonality p-values
([Elsayed et al., 2016](references.md#representational-analysis)), returning a
`SubspaceAlignmentResult`.

### Gaussian-process factor analysis (`gpfa`)

`gpfa(spike_counts, *, bin_s, n_components=3, sqrt_transform=True, n_folds=0, max_iter=100, tol=1e-6, min_var_frac=0.01, max_tau_s=10.0, init_tau_s=None, rng=42, signal_class=...)`
extracts smooth single-trial latent trajectories and per-dimension temporal timescales from
`(n_trials, n_neurons, n_bins)` or `(n_neurons, n_bins)` activity via whitened Woodbury EM,
analytical L-BFGS-B timescale optimization, SVD orthonormalization, and optional trial-level
K-fold cross-validation ([Yu et al., 2009](references.md#representational-analysis)), returning a
`GPFAResult`. Variance-stabilizing `sqrt_transform=True` requires non-negative counts; pass a
sequence of candidate `n_components` with `n_folds >= 2` to select dimensionality on held-out
trials without leakage.

### Intrinsic manifold dimensionality (`intrinsic_dimensionality`)

`intrinsic_dimensionality(X, *, k=10, discard_fraction=0.1, standardize=False, n_bootstrap=0, ci_level=0.95, subsample_fraction=0.8, rng=42, signal_class=...)`
estimates nonlinear intrinsic dimensionality on 2-D `(n_samples, n_features)` population-state
matrices via scale-free TwoNN ([Facco et al., 2017](references.md#representational-analysis)) and
multi-scale Levina-Bickel MLE with MacKay-Ghahramani harmonic aggregation, contrasted against the
linear SVD `participation_ratio` and `nonlinearity_ratio = participation_ratio / twonn_dim`,
returning an `IntrinsicDimensionalityResult` with optional unscaled without-replacement subsample
intervals (`twonn_ci`, `mle_ci`, reflecting subsample variability rather than calibrated full-sample
CIs). Exact duplicate rows are removed before nearest-neighbor queries; `participation_ratio` uses
all `n_samples`.

### Dynamic Mode Decomposition (`dynamic_mode_decomposition`)

`dynamic_mode_decomposition(data, dt_s, *, rank=None, n_delays=1, exact=True, center=False, n_folds=0, null_method, n_surrogates, rng=42, signal_class=...)`
extracts coupled spatio-temporal oscillatory modes, discrete eigenvalues, frequencies (Hz),
growth rates (`1/s`), and damping timescales (s) from 2-D `(n_channels, n_times)` or 3-D
`(n_trials, n_channels, n_times)` recordings ([Schmid, 2010](references.md#representational-analysis))
with per-trial Hankel time-delay embedding ([Brunton et al., 2016](references.md#representational-analysis))
that never straddles trial boundaries, returning a `DMDResult`. Use `n_folds >= 2` on 3-D inputs
for leak-free held-out trial 1-step observable `cv_r2`, and pass `n_surrogates > 0` with explicit
`null_method="circular_shift"` (tests cross-channel coupling; endpoint-wrap jumps on non-periodic
finite traces can lower surrogate 1-step `R^2` by `O(1 / n_times)` on autocorrelated channels) or
`"time_shuffle"` (tests temporal transitions).

### Tensor Component Analysis (`tensor_component_analysis`)

`tensor_component_analysis(data, *, n_components, nonnegative=False, n_restarts=3, max_iter=200, tol=1e-6, ridge=1e-8, cv_fraction=0.0, rng=42, signal_class=...)`
decomposes 3-D `(n_trials, n_features, n_times)` tensors via unconstrained CP-ALS
([Kolda & Bader, 2009](references.md#representational-analysis)) or nonnegative CP-HALS,
following [Williams et al. (2018)](references.md#representational-analysis), returning a `TCAResult`
with unit-norm `trial_factors`, `feature_factors`, and `time_factors`, descending `weights`,
`r_squared`, `explained_energy`, and Hungarian-matched multi-restart signed `restart_similarities`.
Pass `cv_fraction` in `(0.0, 0.5)` for leak-free single-restart speckled masked-entry `cv_r2` to
select `n_components`.

### Cross-validated shared-variance PCA (`cross_validated_pca`)

`cross_validated_pca(x1, x2, *, n_components=None, center=True, symmetrize=True, fit_range=None, ...)`
estimates the cross-validated shared-variance eigenspectrum across two independent repeat matrices
`(n_stimuli, n_features)` ([Stringer et al., 2019](references.md#representational-analysis)),
returning a `CrossValidatedPCAResult` with `shared_variance`, `total_variance`,
`shared_variance_ratio`, `signal_variance_fraction`, `participation_ratio`,
`raw_participation_ratio`, and log-log `power_law_exponent` / `power_law_r2`. Repeat halves must
be statistically independent; restrict `fit_range` to high-SNR ranks above the noise floor to avoid
positive-only survivorship bias in the power-law slope.

### Neural trajectory tangling (`trajectory_tangling`)

`trajectory_tangling(trajectories, *, dt_s, eps_fraction=0.1, derivative="central", scope="pooled", n_components=None, ...)`
measures how closely population trajectories obey smooth autonomous dynamics
([Russo et al., 2018](references.md#representational-analysis)), computing
$Q(c, t) = \max_{(c', t')} \lVert\dot{x}(c, t) - \dot{x}(c', t')\rVert_2^2 / (\lVert x(c, t) - x(c', t')\rVert_2^2 + \varepsilon)$
in $\mathrm{s}^{-2}$ and returning a `TrajectoryTanglingResult` with per-state `tangling`,
`argmax_condition`, `argmax_time`, `median_tangling`, `p90_tangling`, and `max_tangling`. Under
`scope="within_condition"`, `eps_value` and optional PCA stay pooled across conditions (call per
condition for independent scaling); match smoothing, `dt_s`, `n_components`, and `eps_fraction`
when comparing populations.

### Discrete-state population dynamics (`poisson_hmm`)

`poisson_hmm(spike_counts, *, bin_s, n_states, ...)` fits a multivariate Poisson Hidden Markov
Model to `(n_trials, n_units, n_bins)` spike counts via log-space Baum-Welch EM and Viterbi MAP
decoding ([Rabiner, 1989](references.md#spiking-population-measures);
[Escola et al., 2011](references.md#spiking-population-measures)), returning a `PoissonHMMResult`
with rate-sorted states (`rates_hz`), `transition_matrix`, `viterbi_states`, `aic`/`bic`, and
optional held-out trial `cv_log_likelihood`.

### Point-process GLM & deviance partitioning (`point_process_glm`)

`point_process_glm(y, X, *, bin_s, ...)` fits an L2-regularized log-link Poisson GLM by damped
Newton-IRLS ([Truccolo et al., 2005](references.md#spiking-population-measures);
[Pillow et al., 2008](references.md#spiking-population-measures)), returning a
`PointProcessGLMResult` with inside-fold ridge selection, K-fold or grouped CV deviance explained
(`cv_deviance_explained`), out-of-fold `cv_bits_per_spike`, and drop-one unique/marginal
deviance partitioning across `feature_groups`.

### Frequency-resolved spike-field coupling (`spike_field_coupling`)

`spike_field_coupling(spike_times, field, fs, freqs_hz, *, n_surrogates, ...)` extracts
Morlet wavelet phases (`complex_tfr`) with automatic cone-of-influence edge exclusion and
computes pooled `ppc0` ([Vinck et al., 2010](references.md#coherence-and-phase)), history- and
rate-unbiased cross-trial `ppc1` and `ppc2` ([Vinck et al., 2012](references.md#coherence-and-phase)),
PLV, preferred phase, Rayleigh statistics, and circular-shift (total locking) or trial-shuffle
(induced locking) surrogate p-values with BH-FDR `q_values`, returning a
`SpikeFieldCouplingResult`.

### Jitter-corrected spike cross-correlogram (`cross_correlogram`)

`cross_correlogram(source_spikes, target_spikes, *, bin_ms, max_lag_ms, jitter_ms, n_surrogates, ...)`
counts spike-pair lags $\tau = t_{\text{target}} - t_{\text{source}}$ across symmetric half-open bins, subtracts
the exact analytical disjoint-interval uniform jitter expectation ([Amarasingham et al., 2012](references.md#spiking-population-measures)),
and normalizes by geometric-mean spike count ([Smith & Kohn, 2008](references.md#spiking-population-measures),
without a finite-trial overlap taper), source rate (Hz), or raw counts, returning a `CrossCorrelogramResult`.
Setting `n_surrogates > 0` adds pointwise one-sided Phipson-Smyth p-values with BH-FDR `q_excitatory`/`q_inhibitory`,
one-sided global max/min-statistic FWER p-values, and two-sided (`alpha/2` per tail) simultaneous acceptance
bands ([Fujisawa et al., 2008](references.md#spiking-population-measures)). Interval jitter tests the conditional
independent-given-interval-counts null (it destroys sub-`jitter_ms` refractoriness and bursting), and a sharp
peak reflects millisecond-scale functional coupling (putative synaptic or common-input drive), not proof of a
monosynaptic connection on its own.

### Spike-triggered continuous averaging (`spike_triggered_average`)

`spike_triggered_average(spike_times, field, fs, *, win_ms, baseline_ms=None, detrend=None, n_surrogates, surrogate_method="circular_shift", ...)`
linearly interpolates continuous-time snippets of 1-D or 2-D `field` around interior spikes across `win_ms`
without zero-padding edges ([Fries et al., 2001](references.md#spiking-population-measures);
[Schwartz et al., 2006](references.md#spiking-population-measures)), returning a `SpikeTriggeredAverageResult`
with `sta`, `sta_sem`, `peak_lag_ms`, `peak_value`, and `peak_to_trough`. Setting `n_surrogates > 0` adds
pointwise two-sided Phipson-Smyth p-values with BH-FDR `q_values`, an exchangeable global max-deviation FWER
`p_global`, and two-sided (`alpha/2` per tail) simultaneous envelopes (`global_upper_band`, `global_lower_band`);
use `surrogate_method="trial_shuffle"` on multi-trial recordings to preserve shared stimulus-locked ERPs and
PSTHs in the null.

### Spike-train metric distances (`spike_train_distance`)

`spike_train_distance(trains, other=None, *, method, q_hz=None, tau_s=None)` computes
exact Victor-Purpura edit distance (`q_hz >= 0` in $\mathrm{s}^{-1}$,
[Victor & Purpura, 1997](references.md#spiking-population-measures)) or exact continuous-time van Rossum
$L^2$ distance (`tau_s > 0` in $\mathrm{s}$, using the original $1/\tau$ normalization,
[van Rossum, 2001](references.md#spiking-population-measures)) on a spike-train pair or a collection of
`M >= 2` trains across one or multiple temporal scales, returning a `SpikeTrainDistanceResult` with
`distance`, symmetric `distance_matrix`, and `condensed` upper-triangle distances.

### Single-neuron population coupling (`population_coupling`)

`population_coupling(activity, *, bin_ms, sigma_ms=12.0, max_lag_ms=0.0, n_surrogates, surrogate_method="circular_shift", rng=42)`
computes the leave-one-out spike-triggered mean-subtracted population firing rate (`stPR`, in
leave-one-out population Hz) on non-negative `(n_units, n_bins)` or `(n_trials, n_units, n_bins)`
binned activity ([Okun et al., 2015](references.md#spiking-population-measures)), returning a
`PopulationCouplingResult` with rate-invariant zero-lag `coupling`, lag-resolved `stpr`,
`peak_lag_ms`, and leave-one-out Pearson `correlation`. Setting `n_surrogates > 0` adds
fixed-population circular-shift (total coupling) or trial-shuffle (noise co-fluctuation above shared
PSTHs) surrogates with `excess_coupling`, exchangeable two-sided and upper-tail Phipson-Smyth
p-values, and BH-FDR `q_values`.

### Intrinsic neural timescales (`intrinsic_timescale`)

`intrinsic_timescale(activity, *, bin_ms, max_lag_ms=None, min_lag_ms=None, tau_bounds_ms=None, n_bootstrap=0, ci_level=0.95, rng=42, signal_class=...)`
fits the exponential autocorrelation decay $R(k\Delta) = A\exp(-k\Delta/\tau) + B$ ($A \ge 0$) to
across-trial `(n_trials, n_bins)` / `(n_trials, n_units, n_bins)` or continuous `(n_bins,)` binned
activity ([Murray et al., 2014](references.md#spiking-population-measures)), returning an
`IntrinsicTimescaleResult` with `tau_ms`, `r2`, `bound_status`, non-parametric `tau_integrated_ms`,
per-unit curves, and optional trial-bootstrap percentile intervals. Across-trial mean subtraction
removes shared stimulus-locked PSTHs or ERPs before estimating temporal memory.

### Branching ratio (`branching_ratio`)

`branching_ratio(activity, *, bin_ms, min_lag_bins=1, max_lag_bins=None, fit_model="exponential", n_bootstrap=0, ci_level=0.95, null_method, n_surrogates, rng=42, signal_class=...)`
estimates the subsampling-invariant branching ratio $m$ and implied timescale
$\tau = -\Delta t / \ln(m)$ from pooled within-trial multistep regression slopes $r_k$
([Wilting & Priesemann, 2018](references.md#spiking-population-measures)), returning a
`BranchingRatioResult` alongside biased lag-1 `m_naive`, `fit_r2`, `fit_energy`, optional trial or
circular-block bootstrap CIs (`m_ci`, `tau_ms_ci`), and `"time_shuffle"` Phipson-Smyth surrogate
statistics on `fit_energy` (identifiable under `b = 0`). Use `fit_model="exponential_offset"` when
slow trial-level baseline drift adds an offset to $r_k$.

### Neuronal avalanches (`neuronal_avalanches`)

`neuronal_avalanches(activity, *, threshold=0.0, size_min=None, size_max=None, duration_min=None, duration_max=None, min_avalanches=10, null_method, n_surrogates, rng=42, signal_class=...)`
extracts non-straddling contiguous supra-threshold epochs and the naive empirical branching
parameter ([Beggs & Plenz, 2003](references.md#spiking-population-measures)), fits exact
bounded or unbounded power-law tails with KS `xmin` selection
([Clauset, Shalizi & Newman, 2009](references.md#spiking-population-measures)), compares against
exponential and truncated lognormal alternatives via [Vuong (1989)](references.md#spiking-population-measures)
likelihood-ratio tests, evaluates the crackling-noise scaling relation
([Friedman et al., 2012](references.md#spiking-population-measures)), and runs optional
within-trial `"time_shuffle"` Phipson-Smyth surrogates on mean size and duration, returning an
`AvalancheResult`. Do not infer criticality from a power-law exponent alone.

### Cell assembly detection (`detect_cell_assemblies`)

`detect_cell_assemblies(activity, *, null_method, n_surrogates, alpha=0.05, rotation="ica", n_assemblies=None, rng=42, signal_class=...)`
identifies co-active neural ensembles on `(n_units, n_bins)` or `(n_trials, n_units, n_bins)` binned
activity ([Lopes-dos-Santos, Ribeiro & Tort, 2013](references.md#spiking-population-measures)) by
thresholding correlation-matrix eigenvalues against either the analytical
[Marchenko & Pastur (1967)](references.md#spiking-population-measures) bound or an
autocorrelation-preserving circular-shift max-eigenvalue null, extracting disjoint or overlapping
unit-norm `patterns` via symmetric FastICA ([Hyvärinen, 1999](references.md#spiking-population-measures)),
and projecting time-resolved zero-diagonal `activations` $R_k(t) = z(t)^\top(w_k w_k^\top - \mathrm{diag}(w_k^2))z(t)$
into a `CellAssembliesResult`.

---

## 5. Unit Quality Measures (`jnwb.unit_quality`)

Each function measures one sorted unit and keeps or rejects none. Sources are in
[References](references.md#unit-quality).

| Function | Input | Returns |
|---|---|---|
| `waveform_features(waveform, fs)` | mean waveform `(n_channels, n_samples)`, `fs` in Hz | `peak_channel`, `amplitude`, `trough_to_peak_ms`, `peak_trough_ratio`, `polarity` |
| `waveform_snr(spike_waveforms)` | waveforms `(n_spikes, n_samples)` on one channel | mean amplitude over twice the residual SD |
| `waveform_flatness(waveform, *, threshold)` | mean waveform | `amplitude`, `is_flat` |
| `spatial_derivative_sharpness(waveform, channel_positions, *, threshold)` | mean waveform, channel positions | `sharpness` per length unit, `is_sharp` |
| `presence_ratio(spike_times, blocks)` | spikes (s), `[start, stop)` blocks (s) | fraction of blocks with a spike |
| `isi_cv(spike_times)` | spikes (s) | interval SD over mean |
| `refractory_contamination(spike_times, *, duration_s, refractory_ms, censored_ms)` | spikes (s) | contaminating fraction, violations, reason |
| `waveform_halfwidth(waveform, fs)` | mean waveform, `fs` in Hz | half-amplitude duration in ms on peak channel |
| `repolarization_slope(waveform, fs)` | mean waveform, `fs` in Hz | linear slope after trough on peak channel |
| `waveform_spread(waveform, *, site_spacing_um)` | mean waveform, `site_spacing_um` | spatial spread across channels above threshold |
| `amplitude_cutoff(amplitudes)` | spike amplitudes `(n_spikes,)` | estimated fraction of missed spikes |
| `screen_units_against_labels(features, labels, ...)` | unit features, quality labels | held-out balanced accuracy and Cohen's kappa |

Additional population spiking measures in `jnwb.spiking` include `fleiss_kappa`, `spike_count_correlation`, `noise_correlation`, `fano_factor`, `mean_matched_fano_factor`, and `network_burst_index` (documented in [API Reference](api.md#module-jnwbspiking)).

`mean_matched_fano_factor(counts, *, n_resamples, n_bins, bin_width=None, rng=42, weighted=True, ci_level=0.95, min_matched_points=5, eps=0.01, signal_class=...)` computes time-resolved raw and mean-matched Fano factors (Churchland et al., 2010) on 3-D `(n_units, n_trials, n_times)`, 4-D `(n_conditions, n_units, n_trials, n_times)`, or sequences of 3-D condition arrays with unequal trial counts (pass `n_bins=int` with `bin_width=None`, or `n_bins=None` with `bin_width=float`). At each time bin it fits a zero-intercept variance-on-mean slope (weighted by $1 / (\mu + \varepsilon)^2$ when `weighted=True`), subsamples `(condition, unit)` points to share the greatest common mean-count distribution across all time bins, and reports Rubin-style combined confidence intervals alongside `matched_mean_count`, `common_histogram`, and overlap diagnostics. All-zero bins return `NaN`, never `0` or `1`.

`spike_regularity_and_bursts(spike_times, *, refractory_ms=5.0, surprise_threshold=3.0, min_burst_spikes=3, duration_s=None, signal_class=...)` evaluates global unbiased ISI `cv` alongside local consecutive-ISI metrics that suppress firing-rate nonstationarity: `cv2` ([Holt et al., 1996](references.md#spiking-population-measures)), `lv` ([Shinomoto et al., 2003](references.md#spiking-population-measures)), and refractory-revised `lvr` ([Shinomoto et al., 2009](references.md#unit-quality), eq. 4; `refractory_ms=0.0` recovers `lvr == lv`). Pairs never bridge across separate trials. Single-unit Poisson-surprise burst detection ([Legendy & Salcman, 1985](references.md#spiking-population-measures)) uses greedy forward extension and head trimming on a **base-10** logarithmic scale with the exact conditional Erlang-`(n - 1)` waiting-time tail `-log10 P(Pois(lambda * dt) >= n - 1)`, returning non-overlapping burst dicts and summary rates in a `SpikeRegularityResult`.

`trough_to_peak_ms` runs from the larger extremum to the opposite one after it, so it is never
negative. The flatness and sharpness thresholds have no default and no published value.
Undefined input is NaN or a `ValueError` naming the reason, never 0.

## 6. Waveform Clustering with WaveMAP (`jnwb.wavemap`)

WaveMAP (Lee et al. 2021) clusters units by mean-waveform shape: Louvain on UMAP's
nearest-neighbor graph of normalized waveforms. The embedding is for display only. Sources are
in [References](references.md#waveform-clustering); the clustering needs the `wavemap` extra.

| Function | Input | Returns |
|---|---|---|
| `align_waveforms(waveforms, fs, *, pre_s=0.0004, post_s=0.0012)` | `(n_units, n_samples)`, one channel each | `(aligned, valid)`; NaN where the window leaves the samples |
| `normalize_waveforms(waveforms, *, subtract_mean=True)` | `(n_units, n_samples)` | each row minus its mean, over its largest absolute value |
| `wavemap(waveforms, *, resolution, ...)` | aligned, normalized, finite rows | `WaveMAPResult` |
| `wavemap_resolution_sweep(waveforms, resolutions, ...)` | as `wavemap` | `modularity`, `n_clusters`, `min_cluster_size` per resolution and run; `units`, `umap_seed`, `louvain_seed` per run |

`resolution` is the paper's Markov time (Lambiotte et al. 2008): larger gives fewer clusters.
networkx takes the reciprocal, so `wavemap` passes `1 / resolution`; `python-louvain` agrees
with the paper only at 1. There is no default: apply the paper's rule (largest modularity with
every cluster above 20 units) to the sweep. Fine clusters can change with the seed, so compare
labels across `rng` values before naming one. Waveforms filtered differently separate by
pipeline (Lee et al. 2023), so cluster such datasets apart.

## 7. Several measures at once with PhysMAP (`jnwb.physmap`)

PhysMAP (Lee et al. 2026) applies weighted-nearest-neighbor analysis (Hao et al. 2021) to
units measured in several ways, such as waveform shape, interval distribution and
autocorrelogram. Each unit gets one weight per measure, from how well its neighbors in that
measure predict it compared with its neighbors in the others. Sources are in
[References](references.md#multimodal-unit-graphs); the graph needs the `wavemap` extra.

| Function | Input | Returns |
|---|---|---|
| `prepare_modality(x, *, n_components=None, scale=True)` | `(n_units, n_features)`, finite | principal-component scores of the scaled features |
| `modality_weights(modalities, ...)` | name to `(n_units, n_features)`, two or more | `(n_units, n_modalities)`, rows summing to 1 |
| `physmap(modalities, *, resolution, ...)` | as `modality_weights` | `PhysMAPResult`: labels, weights, graph, neighbors, embedding |

Three synthetic groups follow, of which each measure separates only one from the other two:

```python
import numpy as np

import jnwb

gen = np.random.default_rng(0)
truth = np.repeat([0, 1, 2], 50)
u, v = np.eye(8)[0] * 4, np.eye(8)[1] * 4
shape = np.where((truth == 0)[:, None], u, v) + 0.5 * gen.standard_normal((150, 8))
timing = np.where((truth == 2)[:, None], v, u) + 0.5 * gen.standard_normal((150, 8))

result = jnwb.physmap({"shape": shape, "timing": timing}, resolution=1.0, embedding=False, rng=0)
assert result.n_clusters == 3
assert np.allclose(result.weights.sum(axis=1), 1.0)
```

The bandwidth of each unit's kernel is the mean distance to the 20 units of lowest non-zero
Jaccard similarity of neighbor sets. Each measure holds two dense `(n_units, n_units)`
arrays, its distances and their order. Clustering is Louvain in the resolution convention of `wavemap`: larger
gives fewer clusters. A cluster is a group of units with similar measures, not a proven cell
type.

## References

- Vinck et al. (2010)
- Amarasingham et al. (2012)
- Fujisawa et al. (2008)
- Smith & Kohn (2008)
- Victor & Purpura (1997)
- van Rossum (2001)
- Shinomoto et al. (2003)
- Shinomoto et al. (2009)
- Holt et al. (1996)
- Legendy & Salcman (1985)
- Lee et al. (2021)
- Lambiotte et al. (2008)
- Lee et al. (2023)
- Hao et al. (2021)
- Lee et al. (2026)
