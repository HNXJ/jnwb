---
name: jnwb-statistics
description: Statistical hypothesis testing, parametric/nonparametric dual reporting,
  FDR (Benjamini-Hochberg), label permutations, and exact confidence intervals.
---

# `jnwb-statistics` — Statistical Inference, Permutations & Nulls

## 1. Trigger
Comparing neural responses across conditions, label permutations, Benjamini-Hochberg FDR, bootstrap confidence intervals, or Clopper-Pearson binomial bounds.

## 2. Routing

Detailed parameter, edge-case, and p-floor contracts live in [`references/statistics_and_nulls.md`](references/statistics_and_nulls.md).

- Two-group, correlation, and FDR tests: `jnwb.StatisticalAnalysis.exploratory_compare`, `jnwb.StatisticalAnalysis.exploratory_correlate`, `jnwb.StatisticalAnalysis.confirmatory_compare`, `jnwb.StatisticalAnalysis.fdr_correct`, `jnwb.effective_sample_size`
- Permutations & nulls: `jnwb.permute_labels`, `jnwb.circular_shift_trials`, `jnwb.trial_block_permutation`, `jnwb.matched_empty_time_null`, `jnwb.build_permutation_plan`, `jnwb.cluster_permutation_test`
- Binomial, firing-probability, sign-flip, and shuffle tests: `jnwb.StatisticalAnalysis.clopper_pearson`, `jnwb.clopper_pearson`, `jnwb.paired_fire_prob_test` (**Target first.**), `jnwb.exact_sign_flip`, `jnwb.mann_whitney_p_floor`, `jnwb.shuffle_pvalue_paired`, `jnwb.shuffle_pvalue_unpaired`, `jnwb.shuffle_r2_ci`
- Confound-controlled trial matching (any trial-feature-sample design): `jnwb.match_trials_by_covariates`, `jnwb.stratify_trials_by_power` (see `jnwb-lfp-spectral` `references/coupling.md`)

## 3. Invariants & Safeguards
1. **Exchangeability**: for nested/grouped trials, use `scheme="within_group"` with explicit `groups`.
2. **Exploratory vs confirmatory**: `exploratory_*` report raw p-values (`correction: "none"`), where the test it cannot support reads `statistic` and `pval` NaN, and its `significant_*` flag is False. By default it performs two tests; specify `test=`/`method=` for a single pre-registered primary test, or use `confirmatory_compare` / `fdr_correct()`.
3. **Explicit RNG**: pass `numpy.random.Generator`; never mutate global seed state. For cluster tests, the cluster's onset, offset, peak and width are not estimates. A single-class label or a constant score has no $R^2$.

## 4. Minimal Workflow
```python
# Input: stochastic synthetic.
import jnwb
import numpy as np

rng = np.random.default_rng(42)
g1 = rng.normal(1.0, 1.0, 25)
g2 = rng.normal(0.0, 1.0, 25)

res = jnwb.StatisticalAnalysis.exploratory_compare(g1, g2)
p_raw = res["parametric"]["pval"]
q_vals = jnwb.StatisticalAnalysis.fdr_correct([p_raw, 0.03, 0.005])
```

## 5. Verification
- `StatisticalAnalysis.fdr_correct` matches `scipy.stats.false_discovery_control`.
- `permute_labels` preserves within-group label marginals.
- A reported p names its test, sidedness, n and correction, and a reported effect carries its interval.

## 6. Documentation
- [`docs/07_statistical_inference_and_nulls.md`](../../docs/07_statistical_inference_and_nulls.md)
