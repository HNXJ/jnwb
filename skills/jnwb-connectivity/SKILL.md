---
name: jnwb-connectivity
description: Directed connectivity, bivariate Granger causality, phase slope index
  (PSI), transfer entropy, partial information decomposition (PID), and graph measures.
---

# `jnwb-connectivity` — Directed Connectivity & Functional Coupling

## 1. Trigger
Directional coupling, lag asymmetry, Granger causality, phase slope index or transfer entropy across regions or channels.

## 2. Routing

Detailed parameter and diagnostic contracts live in [`references/directed_and_coupling.md`](references/directed_and_coupling.md).

- Time-domain/spectral/nonparametric/time-reversed Granger, multivariate PDC/DTF, PSI, transfer entropy, wrappers, `jnwb.partial_directed_coherence`, `jnwb.communication_subspace`, `jnwb.canonical_correlation`, `jnwb.multiset_cca`, `jnwb.gaussian_copula_mi`, `jnwb.partial_information_decomposition`, `jnwb.cross_frequency_directionality`, `jnwb.amplitude_envelope_correlation`, `jnwb.convergent_cross_mapping`, `jnwb.kuramoto_metastability`, `jnwb.spike_mutual_information`, `jnwb.partial_coherence`, `jnwb.coherence_bias_floor`: see [`references/directed_and_coupling.md`](references/directed_and_coupling.md).
- `jnwb.cross_modal_comparison(tfr_data, spike_data, lag_range_ms=(-500, 500), bin_ms=None, n_permutations=1000, rng=None)`: Cross-modal correlation between `(n_times, n_trials)` series. **`bin_ms` selects which of two estimators runs, and the default is not the lag search.** With `bin_ms=None`, returns zero-lag correlation (`lag_ms=0.0`, there is no `lag_corrected_pvalue` key). With `bin_ms`, sweeps `lag_range_ms` (lag is negative when the LFP leads spikes); you read `lag_corrected_pvalue`, and `surrogate_seed_entropy` reproduces the null.

## 3. Invariants & Safeguards
1. **Epistemic language**: Granger, PSI, and transfer entropy give predictive directionality ([`docs/references.md`](../../docs/references.md#directed-connectivity)); never use causal verbs (it does not identify a driver).
2. **Stationarity**: demean and detrend inputs before time-domain Granger.
3. **Surrogate nulls**: `granger`, `granger_spectral`, `phase_slope_index`, and `transfer_entropy` permute trials at >=7 trials and circularly shift below that (`params['surrogate_scheme']`).
4. **Coupling vs direction vs delay**: Unsigned coupling magnitude ([wPLI](../../docs/references.md#coherence-and-phase)) does not determine propagation direction. Direction needs signed phase/slope; delay ($d\phi/df = -2\pi\Delta\tau$) and velocity ($v = \Delta z/\Delta\tau$) require verified linear phase and identifiability criteria.
5. **Volume conduction**: **No volume-conduction immunity** in [`skills/jnwb/SKILL.md`](../jnwb/SKILL.md) §4 binds every operation here.
6. **Filtering**: band-pass filtering distorts VAR lag selection (`order="auto"` moves to the `max_lag` ceiling); no tested band-pass filter recovers a `granger_spectral` band value, so read `per_band` of `granger_spectral` instead.
7. **Estimator**: `granger` and `granger_spectral` fit parametric VAR, and `granger_nonparametric` computes Welch + Wilson spectral factorization; the nonparametric multitaper estimate of Bastos et al. (2020) and Vezoli et al. (2021) is not implemented, so decline to match their values.
8. **Distance**: normalize coherence graphs by mean off-pair coherence at the same contact separation before thresholding ([Pitfalls](../../docs/references.md#pitfalls)).
9. **Signal-agnostic arrays & SNR-asymmetry control**: directed estimators accept any regularly sampled `(n_trials, n_times)` or `(n_times,)` array with any of the 7 `SIGNAL_CLASSES` (`"spikes"`, `"lfp"`, `"ieeg"`, `"eeg"`, `"meg"`, `"muae"`, `"generic"`). Before comparing conditions with differing band power or SNR, match trials with `jnwb.stratify_trials_by_power` or `jnwb.match_trials_by_covariates` and run `jnwb.granger_time_reversed` to guard against SNR-driven direction reversal.
10. **Gaussian-copula MI (`gaussian_copula_mi`)**: Measures monotonic (linear or nonlinear) statistical dependence in bits with Wishart digamma bias correction; keep `bias_correct=True` when comparing blocks of unequal dimensionality or sample size. When conditioning on a confounder `z`, inspect `interaction_information_bits = I(X; Y) - I(X; Y | Z)` (positive = redundancy, negative = joint-only co-information) alongside the residual-permutation `p_value`. Near-deterministic monotonic relationships return `inf` (`diagnostics["near_deterministic"]=True`).
11. **Partial information decomposition (`partial_information_decomposition`)**: Gaussian-copula MMI-PID (Barrett, 2015) satisfies exact additivity (`total_mi == redundancy + unique_1 + unique_2 + synergy`) without silent clamping on bias-corrected finite-sample atoms (check `*_uncorrected` alongside). Captures linear-covariance complementary coding rather than symmetric quadratic XOR. Surrogate p-values (`p_total`, `p_redundancy`, `p_unique_1`, `p_unique_2`, `p_synergy`, `p_net_synergy`) test the global target-independence null `H0: (X1, X2) perp Y` (uncorrected across atoms), not a conditional zero-complementary-information null.
12. **Convergent cross mapping (`convergent_cross_mapping`)**: Direction follows the library convention (`x_to_y = rho(X, X_hat | M_Y)` tests `X -> Y`, not `M_X` predicting `Y`). Inspect both full-library skill and convergence gain (`convergence_x_to_y`, `convergence_y_to_x`) alongside `null_method` surrogates; choose `"phase_randomization"` or `"circular_shift"` for continuous 1-D series and `"trial_shuffle"` for exchangeable multi-trial recordings.
13. **Kuramoto synchrony and metastability (`kuramoto_metastability`)**: Instantaneous phase coherence across channels is sensitive to zero-lag volume conduction on monopolar recordings; prefer bipolar or CSD referencing and pair synchrony claims with lag-specific measures. `p_synchrony` is one-sided (`greater`) while `p_metastability` and `p_chimera` are two-sided and uncorrected across metrics.

## 4. Minimal Workflow
```python
# Input: stochastic synthetic.
import jnwb
import numpy as np

rng = np.random.default_rng(42)
T = 500
X = rng.normal(size=T)
Y = np.zeros(T)
Y[1:] = 0.5 * X[:-1] + 0.5 * rng.normal(size=T-1)

res = jnwb.granger(X, Y, order=2, n_surrogates=50, rng=42)
assert res.x_to_y >= 0.0
```

## 5. Verification
- Synthetic unidirectional AR simulations yield $F_{X \to Y} > F_{Y \to X}$.
- PSI is positive for the driver and negative for the receiver **over a band wide enough to hold several frequency bins**, on broadband input rather than a sinusoid. On 2000 samples at 1 kHz with a 10 ms delay, a 20 Hz sine over `(18.0, 24.0)` gives `net = nan` because the band holds one 5.26 Hz bin (`nperseg` of 190 when unset). Broadband noise over `(15.0, 30.0)` gives `net ≈ 0.64`. When no band has a slope, `net`, `x_to_y` and `y_to_x` are NaN. `docs/common_mistakes.md` section 7 illustrates this example.

## 6. Documentation
- [`docs/08_directed_connectivity_and_information.md`](../../docs/08_directed_connectivity_and_information.md)
