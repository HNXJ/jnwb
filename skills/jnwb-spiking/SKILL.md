---
name: jnwb-spiking
description: Spike extraction, PSTH binning, physiological latency estimation, causal
  smoothing, and unit response classification.
---

# `jnwb-spiking` — Spike Dynamics, PSTH & Latency Estimation

## 1. Trigger
Spike rasters, PSTHs, causal firing-rate smoothing, onset latencies, or unit response significance.

## 2. Routing
- `jnwb.raster_psth(st, onsets, win_ms, bin_ms=10.0, *, label="center")` → `(t_ms, rate_hz, sem_hz)`: Trial-averaged PSTH: bin centers (or right edges when `label="right"`) in ms, mean and SEM firing rate in Hz. The SEM is NaN for a single trial, and both rates are NaN with no onsets. A `win_ms` span that is not whole `bin_ms` bins raises `ValueError` naming the nearest valid windows.
- `jnwb.bin_spikes(spike_times, window_s=None, bin_size_ms=10.0, trial_starts=None, output="count", return_centers=False, *, window=None, label="center")`, `jnwb.fires_in_window(spike_times, onset_s, window_ms=...)`, `jnwb.rate_in_window(spike_times, onset_s, window_ms=...)` and `jnwb.fire_indicator(spike_times, onsets_s, window_ms=...)`: The half-open binning family. Every window is `[start, end)` under `label="center"` (or `(start, end]` under `label="right"`), so a spike on a boundary belongs to one bin and adjacent windows cannot both count it (`docs/common_mistakes.md` section 2). Use these rather than open-ended comparisons. `bin_spikes` requires `window_s` although the signature allows `None`: omitted, it raises `ValueError`. A `window_s` span that is not whole `bin_size_ms` bins raises `ValueError` naming the nearest valid windows.
- `jnwb.causal_exp_smooth(rate, bin_ms, tau_ms)`: Forward-only exponential kernel truncated at $5\tau$; no future leakage.
- `jnwb.causal_gaussian_smooth(rate, sigma_bins)`: Past-only Gaussian smoothing, kernel out to $4\sigma$ bins, returning the smoothed rate and the kernel's exact mean lag in bins, about $0.798\sigma$ for large $\sigma$. A step's half-rise falls at the kernel median, about $0.674\sigma$ bins, so the step's half-rise and the mean lag differ by about $0.12\sigma$ bins.
- `jnwb.gaussian_smooth_rate(rate, bin_ms, sigma_ms=20.0, axis=-1, nan_policy="propagate")`: Symmetric **acausal** Gaussian smoothing of a binned rate. It moves signal backwards in time, so never measure an onset latency on a smoothed trace: fit the unsmoothed rate. `nan_policy` is `"propagate"` (default; a non-finite bin spreads through the kernel), `"omit"` (normalized convolution over the finite bins; a near-gap estimate is the weighted mean of the bins that exist) or `"raise"` (refuses NaN and ±Inf).
- `jnwb.fit_exponential_onset(t_ms, rate, t0_bounds_ms=None, tau_bounds_ms=None)`: Grid search, then bounded nonlinear least squares, for onset latency $t_0$.
- `jnwb.onset_model(t, t0, tau, amplitude, baseline)`: The model `fit_exponential_onset` fits, defined in `docs/06_spikes_psth_and_onset_dynamics.md`. Use it to draw a fit, not to estimate one.
- `jnwb.compute_response_metrics(spike_times, epoch_onsets, baseline_window_s=..., response_window_s=...)`: Windows in **seconds** relative to each onset; a window whose start is at or after its stop raises `ValueError`. Returns `baseline_rate` and `response_rate` (spikes/s), `response_count`, `response_zscore` (the response rate against the across-trial baseline rate; NaN, not 0, when the baseline has no across-trial variance), the median first-spike `latency` in seconds (`None` without a response spike), `n_trials`, the per-trial `baseline_rates`, `response_rates`, `baseline_counts` and `response_counts` arrays in onset order, and the window lengths `baseline_duration_s` and `response_duration_s`. It computes no modulation index. `baseline_window` and `response_window` are older spellings of the same arguments.
- `jnwb.classify_response_significance(metrics, zscore_threshold=1.96, min_spike_count=5, alpha=0.05)`: Classifies the dict `compute_response_metrics` returns. `pvalue` is the two-sided conditional binomial test of the response and baseline spike counts summed over trials, exact for unequal window lengths and assuming Poisson firing within a trial. Bursting makes the p too small; the docstring of `classify_response_significance` states by how much. Significance needs both `|response_zscore| >= zscore_threshold` (the effect size) and `pvalue < alpha`. A dict without the per-trial counts and window lengths is `'undefined'` with a `UserWarning` and p NaN; a NaN count is `'undefined'` with p NaN. A NaN `response_zscore` (a baseline with no across-trial variance) is `'undefined'` and not significant, and `pvalue` still carries the counts test. A negative or fractional count, count arrays that are not 1-D or differ in shape, and a window length that is not positive and finite raise `ValueError`.
- `jnwb.phase_locking_index(unit_spike_times, lfp_phase, lfp_timestamps, n_bins=18)`: Spike-field phase locking index. `peak_to_mean_contrast` (alias `pli`) is a histogram contrast with a sample-count bias of about 1/sqrt(N) under noise: do not compare it across units or conditions with different spike counts; use `jnwb.pairwise_phase_consistency` on the spike phases. With no spike inside the LFP window, `n_spikes` is 0 and `pli`, `preferred_phase`, `rayleigh_z` and `rayleigh_pvalue` are NaN.
- `jnwb.fleiss_kappa(counts)` → `float`: Fleiss' kappa of an `(n_items, n_categories)` table of rater counts. For binary spike states the items are bins and the raters are units: `counts = np.column_stack([n_units - k, k])` with `k` the active units per bin. A constant table (every rating in one category) raises `ValueError`, never 0; so do unequal row sums, fewer than two raters and non-integer counts.
- `jnwb.spike_count_correlation(spike_times, window_s=..., *, bin_ms)` → `dict`: Mean pairwise Pearson r of per-unit spike counts in right-open `bin_ms` bins over `window_s` (seconds). `spike_times` is a list of per-unit arrays in seconds. `bin_ms` sets the timescale and has no default. The samples are time bins, not trials, so a rate change two units share raises r: it is not the trial-based noise correlation of Cohen and Kohn (2011). A unit whose counts never vary is left out and listed in `excluded_units`, never scored as r = 0; `mean_r` is NaN with fewer than two usable units. A window of fewer than 3 bins raises `ValueError`: with 2, every r is +1 or -1.
- `jnwb.noise_correlation(counts, condition_id, *, min_trials)` → `dict`: Trial-based noise correlation (Cohen and Kohn 2011): the Pearson r of each unit pair across trials, after each unit's counts are z-scored within its condition and the residuals are pooled. `counts` is `(n_units, n_trials)`, binned by the caller; `min_trials` has no default, and a condition with fewer trials raises `ValueError` naming it. A unit with zero SD in a condition is left out and listed in `excluded_units`, never scored as r = 0. Besides the `spike_count_correlation` keys it returns `n_trials_per_condition`, `conditions` and `geometric_mean_count`, uncorrected: divide it by the window length for a rate. r rises with firing rate and window at a fixed correlation (de la Rocha et al. 2007). It draws no random numbers, so it takes no `rng`.
- `jnwb.fano_factor(spike_times, onsets_s, window_s=..., *, summary)` → `dict`: Per unit, the across-trial variance (ddof=1) over the mean of the count of spikes whose time minus the onset lies in `[window_s[0], window_s[1])`, as in `bin_spikes`, then the `'mean'` or `'median'` over units (`summary` has no default). It is never the Fano factor of the population-summed count. A zero-mean unit is left out and listed in `excluded_units`; fewer than two onsets raises `ValueError`.
- `jnwb.network_burst_index(spike_times, window_s=..., *, bin_ms, threshold_hz, min_duration_ms)` → `dict`: The fraction of spikes inside network bursts, where a burst is a run of `bin_ms` bins whose population rate (Hz, summed over units) is at least `threshold_hz`, lasting at least `min_duration_ms`. All three set what a burst is and have no default. `bursts_s` holds each burst's right-open start and end in seconds; `burst_index` is NaN when the window holds no spike.

## 3. Invariants & Safeguards
1. **Causal Filter Geometry**: Never use acausal Gaussian smoothing when estimating response latency. `causal_exp_smooth` strictly operates on past bins ($t \le t_0$).
1b. **The filter delay belongs to a threshold crossing**: `causal_exp_smooth` leaks nothing from the future, but it holds the smoothed trace below the level the raw trace has already reached. Subtract the filter delay only from a latency read as a threshold crossing on the smoothed trace. `jnwb.fit_exponential_onset`, which is the operation this skill routes onsets to, is not a threshold crossing: it fits $t_0$ as the takeoff parameter of `onset_model`, so no filter delay is subtracted from its $t_0$. Sweep `tau_ms` to tell the two readouts apart: on a 1 ms unit step at $t_0 = 100$ ms the half-amplitude crossing lands $+6$ ms late at `tau_ms=10`, $+17$ ms at `tau_ms=25`, $+34$ ms at `tau_ms=50` and $+68$ ms at `tau_ms=100`, tracking the filter at about $\tau\ln 2$, while the fitted $t_0$ on that step holds a $\tau$-invariant $-0.9$ ms that follows `bin_ms` instead. That invariance belongs to the step response: on a graded rise the smoothed trace no longer has the model's shape, and the fitted $t_0$ moves with `tau_ms` by an amount that depends on the rise as well as the filter, so no fixed correction removes it. Hold `tau_ms` fixed across every condition and band being compared, for either readout; a latency difference between two traces smoothed at different `tau_ms` is a difference between the filters. `docs/common_mistakes.md` section 8 gives the 10% and centroid delays.
2. **Onset Bound Checking**: Inspect `fit['bound_status']`. If $t_0$ reaches bounds (`'lower'` or `'upper'`), mark as censored/boundary-constrained; do not report as interior physiological onset.
3. **Time Base Units**: `st` and `onsets` are in seconds; `win_ms`, `bin_ms`, and `tau_ms` are in milliseconds.

## 4. Minimal Workflow
```python
# Input: stochastic synthetic.
import jnwb
import numpy as np

rng = np.random.default_rng(42)
spikes = np.sort(rng.uniform(0.0, 10.0, 100))
events = np.array([1.0, 3.0, 5.0, 7.0])

time_bins, rate_hz, sem_hz = jnwb.raster_psth(spikes, events, win_ms=(-100.0, 400.0), bin_ms=10.0)
smooth_hz = jnwb.causal_exp_smooth(rate_hz, bin_ms=10.0, tau_ms=25.0)
fit = jnwb.fit_exponential_onset(time_bins, smooth_hz, t0_bounds_ms=(0.0, 200.0))
```

## 5. Verification
- Synthetic step and ramp signals recover the true $t_0$ within grid tolerance.
- The `causal_exp_smooth` impulse response is exactly zero for $t < 0$.

## 6. Documentation
- [`docs/06_spikes_psth_and_onset_dynamics.md`](../../docs/06_spikes_psth_and_onset_dynamics.md)
