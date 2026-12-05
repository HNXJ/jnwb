# Statistical Inference & Nulls

Bootstrap intervals, label permutation under a named exchangeability scheme, FDR control, fire-probability tests and trial-cycle detection. The [End-to-End tutorial](tutorials/01_end_to_end_analysis.md) runs paired testing and FDR control.

---

## 1. The `StatisticalAnalysis` Engine (`jnwb.statistics`)

`jnwb.statistics.StatisticalAnalysis` provides a unified interface for parametric, non-parametric, and resampling-based inference.

### Local RNG Injection & Global RNG Isolation

Resampling functions that draw take `rng`, `exploratory_compare` among them; `exploratory_correlate`
takes none, and passing one raises `TypeError`. The global RNG state is never read or mutated.
The `StatisticalAnalysis` methods that take `rng` default to the seed `42`. The module-level functions differ; the values each function accepts are
listed in [Operation Specifications](10_operation_specifications.md#1-rng-convention).

```python
import numpy as np
from jnwb import StatisticalAnalysis as stats

custom_rng = np.random.default_rng(12345)

# Bootstrap Confidence Intervals
boot_res = stats.bootstrap_ci(
    data,
    statistic_func=np.mean,
    n_bootstrap=5000,
    ci=0.95,
    rng=custom_rng
)
print("Bootstrap 95% CI:", boot_res["bootstrap_ci"])
print("Bootstrap Std Error:", boot_res["bootstrap_std"])

# Two-Sample Permutation Test
perm_res = stats.permutation_test(
    group_a,
    group_b,
    n_permutations=5000,
    rng=custom_rng
)
print("Permutation p-value:", perm_res["pval"])
```

For structured time series, blocked trials, and event-free intervals, `jnwb.circular_shift_trials`, `jnwb.trial_block_permutation`, and `jnwb.matched_empty_time_null` construct exchangeable nulls with an explicit `rng`.

---

## 2. Group Comparisons & False Discovery Rate (FDR) Control

### Exploratory vs Confirmatory Comparisons

`StatisticalAnalysis.exploratory_compare` and `StatisticalAnalysis.exploratory_correlate` compute unadjusted parametric and non-parametric statistics for screening; their results carry `correction: "none"`:

```python
# `rng` defaults to 42 and seeds the bootstrap; this call does not pass it.
comparison = stats.exploratory_compare(
    group1,
    group2,
    paired=False,
    n_bootstrap=2000,
)
# Keys include 'parametric', 'non_parametric' and the bootstrap CI of the mean difference.
```

### Benjamini-Hochberg FDR Control (`fdr_correct`)

For confirmatory tests across channels, frequency bins or time lags:

```python
p_values = np.array([0.001, 0.004, 0.015, 0.048, 0.120])
q_values = stats.fdr_correct(p_values, method="bh")
```

### Exact Permutations & Combinatorial Attainable p-Value Floors

When analyzing paired session or unit differences where $N$ is small, asymptotic approximations fail and minimum attainable p-values are constrained by combinatorics:

```python
# Exact paired sign flip: full 2^N enumeration for N <= 20, Monte Carlo for N > 20
obs_mean, p_val, p_floor = jnwb.exact_sign_flip(paired_diffs, alternative="two-sided")

# Attainable minimal non-zero p-value floor for Mann-Whitney rank tests without ties
p_floor_mw = jnwb.mann_whitney_p_floor(n1=4, n2=6, alternative="two-sided")
# comb(10, 4) = 210 -> floor = 2 / 210 ~= 0.00952

# Exact Clopper-Pearson binomial confidence intervals via Beta quantiles
lo, hi = jnwb.clopper_pearson(k=7, n=10, alpha=0.05)
```


---

## 3. Standalone Rate Extraction & Paired Binary Fire Probability

```python
import jnwb

# Fast spike count windowing
spike_rate = jnwb.rate_in_window(spike_times, onset_s=10.5, window_ms=(0.0, 150.0))

# Binary fire indicator (True if >= 1 spike in window)
has_fired = jnwb.fires_in_window(spike_times, onset_s=10.5, window_ms=(0.0, 150.0))
fired_array = jnwb.fire_indicator(spike_times, onsets_array, window_ms=(0.0, 150.0))

# Paired fire probability test
fire_test = jnwb.paired_fire_prob_test(
    fires_target=fired_target,
    fires_null=fired_baseline,
    n_shuffles=2000,
    n_bootstrap=2000,
    rng=custom_rng
)
print("Odds Ratio:", fire_test["odds_ratio"])
print("Shuffle p-value:", fire_test["p_value_fire_shuffle"])
```

`fire_indicator` builds the per-trial indicator array for `paired_fire_prob_test`, and `assign_subblock_quartiles` partitions trials into quartiles within each block.

### Fast Paired & Unpaired Shuffle p-values

```python
# Paired shuffle test
diff, p_val = jnwb.shuffle_pvalue_paired(a, b, n_shuffles=5000, rng=custom_rng)

# Unpaired shuffle test
diff, p_val_unpaired = jnwb.shuffle_pvalue_unpaired(a, b, n_shuffles=5000, rng=custom_rng)
```

### Cluster-Based Permutation Testing (`cluster_permutation_test`)

For continuous time series, spectra, and time-frequency representations (TFRs), mass-univariate testing creates multiple testing problems. `jnwb.cluster_permutation_test` implements Maris & Oostenveld (2007) non-parametric cluster-based permutation testing with maximum-cluster FWER control and exact finite Monte Carlo p-values:

$$p = \frac{1 + k}{B + 1}$$

$k$ counts draws within $\max(\text{atol}, 100\,\epsilon\,|\text{observed}|)$ of the observed value or beyond; `atol` is 0 for `cluster_permutation_test` and $8\,\epsilon\,\sum|v|$ (centered for unpaired) in `shuffle_pvalue_paired` and `shuffle_pvalue_unpaired`. Statistics that cancel use a floor: $100\,\epsilon$ for xflip and each granger direction (a log variance ratio); times both directions' sum for net p; times the bin-pair count for phase_slope_index.

```python
# X, Y: (n_trials, n_freqs, n_times) or (n_trials, n_times)
# 1. Paired differences (sign-flip exchangeability)
res_paired = jnwb.cluster_permutation_test(
    X, Y,
    paired=True,
    threshold=2.5,        # Point-wise t-statistic threshold for cluster formation
    n_permutations=1000,  # Monte Carlo permutations
    tail="both",          # "both", "greater", or "less"
    rng=custom_rng
)

# 2. Independent groups with within-session exchangeability restriction
# (prevents false discoveries caused by session baseline differences)
res_grouped = jnwb.cluster_permutation_test(
    X, Y,
    paired=False,
    groups=(session_X, session_Y),
    scheme="within_group",
    threshold=2.5,
    n_permutations=1000,
    rng=custom_rng
)

print(f"Identified {len(res_grouped['clusters'])} clusters.")
for c in res_grouped["clusters"]:
    print(f"Cluster mass: {c['statistic']:.2f}, p-value: {c['p_value']:.4f}")
```

![Planted time-frequency difference and the significant cluster from the permutation test](assets/figures/fig16_cluster_permutation.png#only-light)
![Planted time-frequency difference and the significant cluster from the permutation test](assets/figures/fig16_cluster_permutation.dark.png#only-dark)

The figure is synthetic: 20 seeded trials per condition, with a 30 Hz burst in condition B from 200 to 400 ms. It maps the power difference, B minus A, from `jnwb.complex_tfr`; the outlined cluster is the only one that `jnwb.cluster_permutation_test` finds at p below 0.05 (p = 0.001 from 1000 permutations), and the other nine clusters have p above 0.5. The cluster spans 22 to 60 Hz and 186 to 422 ms, wider than the planted burst, because the burst's abrupt offset leaks across frequency: its extent is not a localization.

**What a significant cluster licenses.** The test controls the family-wise error rate over
the whole search, and the statement it supports is that the conditions differ *somewhere*
in the searched window. It does not license the cluster's own extent: its onset, its
offset, its peak and its width are not estimates with error bars, because the cluster was
defined by the same threshold that made it significant, and moving `threshold` moves all
four. Report the effect as present in the window, not as beginning at the cluster's first
sample.

---

## 4. Exchangeable Label Permutation Schemes (`jnwb.permutation`)

### The Grouped Exchangeability Invariant
When decoding stimulus conditions across sessions, recording blocks, or behavioral cycles, naive shuffling across the whole array violates exchangeability.

`jnwb.permute_labels` requires callers to explicitly specify the permutation `scheme`:

```python
import numpy as np
import jnwb

custom_rng = np.random.default_rng(12345)
labels = np.array(["A", "B", "A", "B", "A", "B"])
cycle_id = np.array([1, 1, 2, 2, 3, 3])

# Within-group exchangeability: shuffles labels ONLY within each cycle/block
null_labels = jnwb.permute_labels(
    labels,
    groups=cycle_id,
    scheme="within_group",
    rng=custom_rng,
)

# Pre-build permutation plan (within-group scheme only; returns draw manifest + seed)
plan = jnwb.build_permutation_plan(
    labels,
    cycle_id,
    n_permutations=1000,
    rng=42,
)
assert plan["scheme"] == "within_group"
assert plan["n_permutations"] == 1000
```

![Exchangeable Permutation Null Distribution](assets/figures/fig08_permutation_null.png#only-light)
![Exchangeable Permutation Null Distribution](assets/figures/fig08_permutation_null.dark.png#only-dark)

That figure is a sign-flip null on synthetic pairs: 2000 draws of `jnwb.permute_labels` grouped
by pair, marking the observed mean difference and the null's 95th percentile. Its p-value is
`jnwb.exact_sign_flip`'s one-sided Monte Carlo $(1 + \Sigma)/(N + 1)$. The exchangeability the
flips assume is what the plan above pins: a different grouping is a different null.

---

## 5. Trial Cycle Detection, Subblock Stratification & Cross-Modal Comparison

```python
import pandas as pd

epochs_df = pd.DataFrame({"start_time": np.linspace(0.0, 40.0, 20)})

# Detect temporal clusters from inter-trial gaps (returns cycle id per row)
cycle_labels = jnwb.detect_trial_cycles(epochs_df, gap_factor=10.0)

# Assign temporal quantile buckets 0..n_quantiles-1 by start_time order
quartiles = jnwb.assign_subblock_quartiles(epochs_df, n_quantiles=4)

y_true = np.linspace(0.0, 1.0, 6)
y_pred = y_true + 0.05 * np.random.default_rng(0).normal(size=6)
r2_ci = jnwb.shuffle_r2_ci(y_true, y_pred, groups=cycle_id, n_shuffle=200, rng=0)
assert "r2_observed" in r2_ci and "p_val" in r2_ci

# Cross-modal lag scan between aligned TFR and spike tensors. Both are reduced to a
# single series before the sweep, so TIME is the first axis: (n_times, n_trials).
tfr_data = np.random.default_rng(1).normal(size=(200, 4))
spike_data = np.random.default_rng(2).normal(size=(200, 4))
modal_res = jnwb.cross_modal_comparison(
    tfr_data, spike_data, lag_range_ms=(-100, 100), bin_ms=10.0, rng=0,
)
assert "correlation" in modal_res and "lag_ms" in modal_res
# rng seeds the circular-shift null behind lag_corrected_pvalue; without it that p moves
# from run to run, while lag_ms does not.
print(modal_res["lag_ms"], modal_res["lag_corrected_pvalue"])   # 100.0, 0.892
print(modal_res["warnings"])   # the lag window is wide for a 200-sample series
```

**The axis order, the sign of `lag_ms`, and which p-value to read.** A 2-D input is read as
`(n_times, n_trials)`. Passed transposed, a `(4, 200)` array becomes a four-sample series;
`lag_search_resolution_floor` and `warnings` report it.

`lag_ms` is in milliseconds and is negative when the TFR/LFP signal leads spikes, positive
when it lags them; `lfp_leads_spikes` carries the same fact so the convention need not be
remembered. Read `lag_corrected_pvalue`, not `correlation['parametric']['pval']`: the
latter is the p at the winning lag and pays nothing for having searched the others. On
white noise over 101 lags it falls below 0.05 in 99.5% of runs. The inputs here *are*
independent white noise, and the corrected p is 0.892: the right answer, from the right
field.

## 6. Effective sample size (`jnwb.effective_sample_size`)

For autocorrelated LFP (or other series) passed to `xflip` as `n_samples`,
`jnwb.effective_sample_size(x)` returns an effective independent-sample count. It averages
lag-$k$ autocorrelation over channels and sums from $k = 1$ until that mean first falls to
0 or below (lag-by-lag truncation). The count is $n / (1 + 2 \sum \rho_k)$,
clipped to $[2, n]$. On an AR(2) series the lag-1 mean can go non-positive while later lags
stay positive, so this rule overestimates relative to a pair-sum truncation. No published
paper is credited for the truncation choice.

## 7. Pooled laminar contrast (`jnwb.pooled_laminar_contrast`)

`jnwb.resample_to_crossover_grid` puts each probe's depth profile on a grid relative to its
crossover. `jnwb.pooled_laminar_contrast` tests a two-condition effect per depth bin. Probes
sharing a `unit_ids` value (default: one unit per probe) average into one unit effect, the
independent sample.

- Magnitude `T_d` (absolute one-sample t of unit effects), max-t p family-wise over bins with at
  least two units. `null="units"` flips each unit's whole profile: a population inference that
  assumes independent units with joint sign symmetry. `null="trials"` shuffles labels within each
  unit: it covers the sampled units only. Randomized condition assignment makes labels
  exchangeable by design; interleaving trials alone does not establish it, and the function
  cannot test it.
- Prevalence: exact sign test per bin over the units with a non-zero effect, Holm-adjusted
  across the bins with at least two units and one such effect. Given valid per-bin p values, Holm controls the family-wise error over depth in
  the strong sense.

Limits: max-t controls the family-wise error over depth in the weak sense under the global null.
In the strong sense it needs subset pivotality, which is not checked. The calibration
tests the global null and one partial alternative with independent bins; partial alternatives
with dependent bins are untested. With `n` units the smallest sign p is `2**(1 - n)`; with `m`
bins no bin passes Holm at 0.05 unless `n >= 1 + log2(20 m)`. Pooling on vFLIP2 crossovers
inherits its misalignment (planted recovery 29 of 100).

## References

The methods on this page are cited in [References](references.md).
