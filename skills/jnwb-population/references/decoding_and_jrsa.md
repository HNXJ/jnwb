### Decoding and cross-validation
- `jnwb.nested_cv_linear_svm(X, labels, n_splits, rng=42, *, groups=None)`: Nested cross-validated linear SVM with inner regularization tuning (`n_splits` has no default). Without `groups`, outer folds stratify over rows (upper bound when trials share blocks/cycles). Pass `groups` to use `StratifiedGroupKFold` (`n_splits` clipped to minority-class and group counts; `<2` groups returns `"insufficient_groups_for_cv"`; single-class outer folds raise). Returns `accuracy`, `fold_accuracies`, `f1`, `auc`, `best_params`, `majority_baseline_accuracy`, and `seed`.
- `jnwb.assign_outer_folds(trials, *, analysis_cols=("session", "analysis", "slot_key"), group_col="cycle")`: Leave-one-group-out outer folds within each `analysis_cols` stratum (`trial_id` required); returns a copy with `outer_fold`, `outer_group`, and `outer_fold_status` (strata with `<2` groups get `outer_fold=-1`, `"insufficient_groups"`).
- `jnwb.build_inner_validation_partitions(outer_trials, *, analysis_cols=("session", "analysis", "slot_key"))`: Inner train/validation partitions from outer-training groups only.
- `jnwb.majority_baseline(labels)` and `jnwb.fold_majority_baseline(y_train, y_test)`: Whole-set and held-out-fold majority-class baselines.

### Features and trajectories
- `jnwb.build_representation_ladder(raster, *, modality="SPK", spatial_axis_metadata=None)`: `X_rate`, `X_vec`, `X_structured`, and `contract` from `(n_trials, n_space, n_time)`. `modality="LFP"` requires `spatial_axis_metadata`.
- `jnwb.build_time_resolved_matrix(session, area, epochs_df, time_window_ms=..., bin_ms=20.0, *, label="center")` → `(X, unit_ids, bin_centers_ms)`: Spike counts `(n_trials, n_units, n_bins)` (`label="right"` uses `(t - w, t]`); non-integer bin span raises `ValueError`.
- `jnwb.compute_population_trajectory(session, area, epochs_df, time_window_ms=..., bin_ms=20.0, n_components=3, quality=None, device="cpu", *, label="center")`: Correlation PCA over time bins returning `trajectory`, `explained_variance_ratio`, `explained_variance_per_component` (`explained_variance` aliases it), `unit_ids`, and `bin_centers`.
- Class-based population helper (`population_psth`, `compare_conditions`, `population_trajectory`, `compare_criteria`, `network_connectivity`): `jnwb.PopulationAnalyzer()`. Note: `PopulationAnalyzer.population_trajectory` runs **unstandardized covariance PCA** and is not a substitute for `compute_population_trajectory` (correlation PCA).
- `jnwb.jpca(trajectories, *, dt_s, n_components=6, subtract_cross_condition_mean=True, n_surrogates, surrogate_method="tme", rng=42, signal_class=...)`: Exact skew-symmetric rotational dynamics (`m_skew`, ordered counter-clockwise `projections`, `oscillation_freqs_hz`) paired with a Kronecker covariance-matched Gaussian tensor surrogate null (`surrogate_method="tme"`, returning `JPCAResult`) to reject smooth non-rotational dynamics.
- `jnwb.dpca(X, *, n_components=3, marginalizations=None, regularization=1e-4, n_surrogates, rng=42, signal_class=...)`: Demixed PCA over `(n_neurons, *factor_dims)` returning `DPCAResult` with orthogonal ANOVA marginalization shares, orthonormal `encoders`, `decoders`, `demixing_scores`, and optional per-neuron cell-permutation `p_values`.
- `jnwb.factor_analysis(X, *, n_factors, n_folds=5, groups=None, max_iter=200, tol=1e-6, min_private_var=1e-6, rng=42, signal_class=...)` → `FactorAnalysisResult`: Woodbury EM Gaussian Factor Analysis separating shared low-rank covariance from per-feature private noise (`shared_basis`, `shared_variance_fraction`, `effective_shared_dim`, and optional K-fold or grouped-CV dimensionality selection).
- `jnwb.subspace_alignment(A, B, *, n_dims=None, input_mode="data", n_surrogates, rng=42, signal_class=...)` → `SubspaceAlignmentResult`: Exact Björck-Golub principal angles, Grassmann distance, Elsayed alignment index, and upper/lower-tail random-subspace null p-values (`p_value_aligned`, `p_value_orthogonal`).

### Representational similarity
- `jnwb.rdm(X, metric="correlation", condensed=True)`: Representational dissimilarity matrix.
- `jnwb.rdm_similarity(rdm1, rdm2, metric="spearman")` → `(statistic, p_value)`: Parametric p treats RDM cells as independent; use condition-label permutation for inference.
- `jnwb.jrsa(x1, x2, metric="rsa", stats=True, null="iid"|"circular_shift", block_len=None)`: Joint RSA with permutation nulls (result type `JRSAResult`). `granger_ssr_ftest` and `transfer_entropy_histogram_nats` measure `x2 -> x1`; `phase_slope` is positive when `x1` leads `x2`. `sliding=True` windows along the null axis (or features with `adim=-1`) and reports raw `p` and max-stat `q`.

| `null` | Resamples `x2` along permuted axis (last for paired, axis 0 for axis-0 metrics) by | Use |
|---|---|---|
| `None` | `'circular_shift'` for paired metrics; raises `ValueError` for `rsa`, `cka`, `rv`, `hsic`, `distance_correlation`, `procrustes` | Name `'iid'` for exchangeable conditions or `'circular_shift'` for time |
| `'circular_shift'` | Rotating permuted axis per row, preserving autocorrelation | Time axis |
| `'block'` | Permuting `block_len` blocks | Time axis for paired metrics only |
| `'iid'` | Permuting single samples | Exchangeable conditions only |
