---
name: jnwb-spiking
description: Spike extraction, PSTH binning, physiological latency estimation, causal
  smoothing, unit response classification, and receptive-field mapping.
---

# `jnwb-spiking` — Spike Dynamics, PSTH & Latency Estimation

## 1. Trigger
Spike rasters, PSTHs, causal firing-rate smoothing, onset latencies, or unit response significance.
Also applies to spatial receptive-field mapping (`jnwb.rf`).

## 2. Routing

Detailed parameter and error contracts live in [`references/spiking_and_onsets.md`](references/spiking_and_onsets.md).

- PSTH & half-open binning: `jnwb.raster_psth`, `jnwb.bin_spikes`, `jnwb.SpikeTrainsCSR`, `jnwb.fires_in_window`, `jnwb.rate_in_window`, `jnwb.fire_indicator`
- Smoothing & onset fitting: `jnwb.causal_exp_smooth`, `jnwb.causal_gaussian_smooth`, `jnwb.gaussian_smooth_rate`, `jnwb.fit_exponential_onset`, `jnwb.onset_model`
- Response metrics & significance: `jnwb.compute_response_metrics`, `jnwb.classify_response_significance`
- Receptive field mapping (`jnwb.rf`): `jnwb.map_rf_grid`, `jnwb.map_rf_spikes`, `jnwb.map_rf_continuous`, `jnwb.fit_rf_gaussian_2d`, `jnwb.rf_overlap`, `jnwb.RFMapResult`
- Phase locking, spike-field coupling, spike-triggered average, cross-correlogram, spike-train metric distance, population coupling, intrinsic timescale, correlation, Fano, mean-matched Fano, regularity & bursts, discrete-state HMM, point-process GLM, wrapper: `jnwb.phase_locking_index`, `jnwb.spike_field_coupling`, `jnwb.spike_triggered_average`, `jnwb.cross_correlogram`, `jnwb.spike_train_distance`, `jnwb.population_coupling`, `jnwb.intrinsic_timescale`, `jnwb.branching_ratio`, `jnwb.neuronal_avalanches`, `jnwb.detect_cell_assemblies`, `jnwb.fleiss_kappa`, `jnwb.spike_count_correlation`, `jnwb.noise_correlation`, `jnwb.fano_factor`, `jnwb.mean_matched_fano_factor`, `jnwb.network_burst_index`, `jnwb.spike_regularity_and_bursts`, `jnwb.poisson_hmm`, `jnwb.point_process_glm`, `jnwb.UnitAnalyzer()`

Note: `peak_to_mean_contrast` (alias `pli`) is a histogram contrast with a sample-count bias of about 1/sqrt(N) under noise; use `jnwb.pairwise_phase_consistency` on spike phases instead. With zero spikes, `n_spikes` is 0 and `pli`, `preferred_phase`, `rayleigh_z` and `rayleigh_pvalue` are NaN.

## 3. Invariants & Safeguards
1. **Causal Filter Geometry**: Never use acausal Gaussian smoothing when estimating latency, and never measure an onset latency on a smoothed trace produced by an acausal filter (`gaussian_smooth_rate` leaks future spikes backward). `causal_exp_smooth` operates strictly on past bins ($t \le t_0$).
1b. **Filter delay belongs to threshold crossings**: Subtract the filter delay only from a latency read as a threshold crossing on the smoothed trace. `jnwb.fit_exponential_onset` is not a threshold crossing, so no filter delay is subtracted from its $t_0$. On a 1 ms unit step at $t_0=100$ ms, half-amplitude crossing delays scale with `tau_ms` (`tau_ms=10` +6 ms, `tau_ms=25` +16 ms, `tau_ms=50` +33 ms, `tau_ms=100` +68 ms), whereas fitted $t_0$ holds a $\tau$-invariant $-0.9$ ms bias tracking `bin_ms`. Hold `tau_ms` fixed across compared conditions (`docs/common_mistakes.md` §8).
2. **Onset Bound Checking**: Check `fit['bound_status']`; mark `'lower'` or `'upper'` as censored, not interior physiological onset.
3. **Time Base Units**: `st` and `onsets` are in seconds; `win_ms`, `bin_ms`, and `tau_ms` are in milliseconds.
4. **Receptive-field mapping (`jnwb.rf`)**: Permutation `p_value` tests spatial selectivity only (`df_within == 0` yields `NaN`); `rf_overlap` requires converged fits (`fit_converged=True`), and callers should pass an explicit `rng`.
5. **Cross-correlograms (`cross_correlogram`)**: Positive lag $\tau = t_{\text{target}} - t_{\text{source}} > 0$ means source precedes target (`asymmetry_index` is positive when source leads target for excitatory excess and inverts sign for inhibitory excess). Keep `jitter_ms > bin_ms` to remove co-modulation much slower than `jitter_ms`; note that interval jitter destroys sub-`jitter_ms` refractoriness and bursting, `p_global_*` are one-sided while `global_*_band` use `alpha/2` per tail, and a sharp peak indicates millisecond-scale functional coupling (putative synaptic or common-input drive), not proof of a monosynaptic connection.
6. **Spike-triggered averaging (`spike_triggered_average`)**: Negative lags precede the spike and positive lags follow it; edge spikes whose full `win_ms` falls outside the recording are dropped rather than zero-padded (inspect `n_spikes_used` vs `n_spikes_excluded_edge`). On multi-trial event-locked data, pass `surrogate_method="trial_shuffle"` to keep shared stimulus-locked ERPs and PSTHs inside `surrogate_mean`, and report `p_global` alongside BH-FDR `q_values` (see `docs/references.md`).
7. **Population coupling (`population_coupling`)**: Pass non-negative binned counts or rates of shape `(n_units, n_bins)` or `(n_trials, n_units, n_bins)` with explicit `bin_ms` and `n_surrogates`. On multi-trial event-locked recordings, use `surrogate_method="trial_shuffle"` so shared stimulus-locked PSTHs stay inside `surrogate_mean` and `excess_coupling` isolates trial-to-trial co-fluctuation. Population coupling reflects statistical co-fluctuation with local network activity, not proof of direct synaptic connectivity.
8. **Intrinsic timescales (`intrinsic_timescale`)**: Pass multi-trial `(n_trials, n_bins)` or `(n_trials, n_units, n_bins)` activity to remove non-stationary stimulus-locked PSTHs or ERPs via across-trial mean subtraction; inspect `converged`, `r2`, and `bound_status` (`"lower"`/`"upper"` indicates censoring). When comparing `tau_ms` against `tau_integrated_ms`, account for the `~0.5 * lags_ms[0]` white-noise bridge (larger when `min_lag_ms > bin_ms`), right-truncation at `max_lag_ms` or first `NaN`, and inflation from positive slow offset `B > 0`. Use `min_lag_ms` to exclude short-lag refractory or filter-ringing artifacts.
9. **Cell assemblies (`detect_cell_assemblies`)**: Declare `null_method` explicitly (`"marchenko_pastur"` for unsmoothed i.i.d.-bin counts; `"circular_shift"` with `n_surrogates >= ceil(1 / alpha) - 1` whenever temporal smoothing, slow drift, or autocorrelation is present). On multi-trial event-locked recordings, per-`(unit, trial)` circular shifts disrupt shared stimulus-locked evoked PSTHs/ERPs, so subtract trial-mean evoked responses or restrict to baseline/ongoing epochs to isolate trial-to-trial co-fluctuations. Zero-diagonal activations `R_k(t)` vanish when only one neuron fires; detected assemblies reflect statistical co-fluctuation, not proof of direct synaptic connectivity.
10. **Mean-matched Fano factor (`mean_matched_fano_factor`)**: Use when comparing trial-to-trial variability across time bins whose firing rates shift (e.g., stimulus onset quenching); inspect `matched_mean_count` (must stay flat across bins), `matched_fraction`, and `is_degenerate` (`diagnostics["reason"]`). All-zero bins yield `NaN`, never `0` or `1`. Pass `n_resamples` explicitly and keep `counts` non-negative.
11. **Regularity & Poisson-surprise bursts (`spike_regularity_and_bursts`)**: Under firing-rate nonstationarity, global `cv` inflates; prefer local consecutive-ISI `cv2`, `lv`, or refractory-revised `lvr` (use `lvr` over `lv` at high firing rates where absolute refractoriness depresses `lv`). Pass per-trial sequences of 1-D arrays so ISI pairs never bridge trial boundaries, and pass `duration_s` explicitly when silence precedes the first or follows the last spike so burst rates use the true observation duration. Note that `surprise` uses a base-10 Erlang-`(n - 1)` waiting-time tail (`surprise_threshold=3.0` is `p <= 1e-3`).
12. **Branching ratio (`branching_ratio`)**: Compare `branching_ratio` (`m_hat`) against `m_naive` (`r_1`) to diagnose spatial-subsampling attenuation, inspect `fit_r2` and `bound_status` (`"lower"`/`"upper"` indicates boundary censoring), and choose `fit_model="exponential_offset"` when slow trial-level baseline drift adds an offset to `mr_slopes`. Only `null_method="time_shuffle"` is accepted (testing identifiable `fit_energy` because `m` is unidentified under `b = 0`), because linear phase randomization preserves circular autocovariance identically (leaving linear OLS slopes invariant up to `O(k/T)` endpoint wrap); single-trial bootstrap uses non-concatenated circular blocks.
13. **Neuronal avalanches (`neuronal_avalanches`)**: Never claim criticality from a power-law exponent alone. Inspect Vuong likelihood-ratio tests (`size_llr_exp`, `size_llr_lognormal`, `duration_llr_exp`, `duration_llr_lognormal`) and crackling-noise scaling (`scaling_exponent_fit` vs `scaling_exponent_pred`, `scaling_gap`, `scaling_r2`) alongside `branching_ratio` and `branching_parameter_naive`.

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
- Synthetic `onset_model` rises recover $t_0$ within the bound in `tests/test_onset_fitting.py`; on a noiseless 1 ms unit step the fitted $t_0$ holds a $\tau$-invariant negative bias (~$-1$ ms, tracking `-bin_ms`).
- `causal_exp_smooth` impulse response is zero for $t < 0$.

## 6. Documentation
- [`docs/06_spikes_psth_and_onset_dynamics.md`](../../docs/06_spikes_psth_and_onset_dynamics.md)
- [`docs/rf.md`](../../docs/rf.md)
