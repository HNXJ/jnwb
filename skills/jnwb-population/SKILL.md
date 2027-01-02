---
name: jnwb-population
description: Population decoding, nested CV linear SVM, temporal generalization, cross-condition
  generalization performance (CCGP), neural trajectories, tensor component analysis (TCA), generalized eigendecomposition
  (GED), joint representational similarity analysis (jRSA), and subspace geometry.
---

# `jnwb-population` — Population Decoding, Trajectories & jRSA

## 1. Trigger
Population decoders (linear SVM, temporal generalization, cross-condition generalization performance / CCGP abstraction geometry), cross-validated representational geometry, state-space trajectories, generalized eigendecomposition (GED), or joint RSA (jRSA).

## 2. Routing

Detailed parameter, CV, and `jrsa` null-scheme contracts live in [`references/decoding_and_jrsa.md`](references/decoding_and_jrsa.md).

- Nested CV linear SVM, temporal generalization, temporal response functions, forward activation patterns & fold partitions: `jnwb.nested_cv_linear_svm`, `jnwb.temporal_generalization`, `jnwb.temporal_response_function`, `jnwb.decoder_activation_patterns`, `jnwb.ccgp`, `jnwb.fisher_information`, `jnwb.assign_outer_folds`, `jnwb.build_inner_validation_partitions`, `jnwb.majority_baseline`, `jnwb.fold_majority_baseline`
- Feature ladder & trajectories: `jnwb.build_representation_ladder`, `jnwb.build_time_resolved_matrix`, `jnwb.compute_population_trajectory(session, area, epochs_df, time_window_ms=..., bin_ms=20.0, n_components=3, quality=None, device="cpu", *, label="center")`, `jnwb.jpca`, `jnwb.dpca`, `jnwb.factor_analysis`, `jnwb.gpfa`, `jnwb.intrinsic_dimensionality`, `jnwb.dynamic_mode_decomposition`, `jnwb.tensor_component_analysis`, `jnwb.subspace_alignment`, `jnwb.cross_validated_pca`, `jnwb.trajectory_tangling`, `jnwb.ged`, `jnwb.PopulationAnalyzer()`
- Representational similarity: `jnwb.rdm`, `jnwb.rdm_similarity`, `jnwb.crossnobis_rdm`, `jnwb.rsa_noise_ceiling`, `jnwb.centered_kernel_alignment`, `jnwb.jrsa`

## 3. Invariants & Safeguards
1. **No CV leakage**: centering, scaling, and hyperparameter tuning happen inside the training fold; decoding across groups needs each class in at least two groups.
2. **Majority baseline**: compare accuracy against `majority_baseline_accuracy`, `fold_majority_baseline`, or `majority_baseline`, never $1/K$ on imbalanced classes.
3. **jRSA alignment**: align condition/trial axes before computing RDMs; name `null` explicitly for axis-0 metrics.
4. **Decoder weight interpretation (`decoder_activation_patterns`)**: Never interpret raw backward linear weights as feature activation maps when features are correlated; transform weights with `decoder_activation_patterns` (matching `standardize=True` if weights were fitted on z-scored features), inspect `weight_to_pattern_cosine` and `condition_number`, and note that fixed-weight `n_bootstrap > 0` captures covariance-estimation uncertainty conditional on `W` rather than decoder refitting variance (see `docs/references.md`).
5. **RSA noise ceilings (`rsa_noise_ceiling`) & crossnobis (`crossnobis_rdm`)**: Supply independent replicates/partitions (distinct subjects, sessions, recording blocks, or disjoint trial splits) so shared noise does not bias crossnobis distances upward or inflate `rsa_noise_ceiling` bounds; negative crossnobis entries are valid sampling fluctuations around zero; report both ceiling bounds alongside `lower_sem`/`upper_sem`, and note that under `"spearman"` and `"kendall"` ($\tau_b$, closed-form rank-average rather than iterative $\tau_a$), heavily tied categorical models can exceed `upper_bound` (see `docs/references.md`).
6. **Generalized eigendecomposition (`ged`)**: Interpret forward `patterns` (not backward `filters`) for spatial or laminar localization; pass `center=False` only when condition mean shifts are part of the contrast; pass `n_surrogates > 0` on 3-D trial arrays for max-eigenvalue FWER permutation testing (note `reg > 0` raises `effective_rank` of `C_R_reg`; see `docs/references.md`).
7. **Abstraction geometry (`ccgp`)**: Contrast `ccgp_score` and `parallelism_score` against `full_decoding_accuracy`: high in-distribution decoding with chance CCGP and low/negative PS indicates nonlinear context-specific coding rather than abstract factorized structure. Choose `null_method` explicitly (`"geometric"` tests parallel alignment above random centroid directions preserving noise; `"trial_label"` tests trial-label exchangeability; see `docs/references.md`).
8. **Dynamic mode decomposition (`dynamic_mode_decomposition`)**: Use Hankel time-delay embedding (`n_delays > 1`) for standing waves or low channel counts where a single real snapshot cannot represent a conjugate oscillatory pair. On 3-D multi-trial recordings, evaluate held-out `cv_r2` (`n_folds >= 2`) rather than in-sample `r2`, and choose `null_method` explicitly (`"circular_shift"` breaks cross-channel coupling while preserving autocorrelation, requiring `n_channels >= 2` — note endpoint-wrap jumps on non-periodic finite traces lower surrogate 1-step `R^2` by `O(1/n_times)` and can inflate false positives on uncoupled autocorrelated channels; `"time_shuffle"` preserves instantaneous spatial covariance while destroying temporal transitions).
9. **Tensor component analysis (`tensor_component_analysis`)**: Always run multiple restarts (`n_restarts >= 3`) and inspect `mean_similarity` (Hungarian-matched eq. 4 score; Williams et al., 2018) before interpreting individual factors — low similarity flags non-unique or over-parameterized rank choices. Pair `r_squared` with speckled masked-entry `cv_r2` (`cv_fraction` in `(0.0, 0.5)`) to select `n_components`. Set `nonnegative=True` for nonnegative rate/power/envelope tensors.
10. **Temporal response functions (`temporal_response_function`)**: Use `direction="forward"` to estimate stimulus-to-response encoding kernels and `direction="backward"` to reconstruct stimulus from neural responses. Keep `standardize=True` when predictors span differing physical units or scales. Pass `groups` when trials share recording blocks, choose `null_method="trial_shuffle"` (3-D trials) or `"circular_shift"` with explicit `n_surrogates > 0`, and note surrogates evaluate held-out `cv_r` at fixed selected `best_alpha`.
11. **Centered kernel alignment (`centered_kernel_alignment`)**: Prefer `unbiased=True` (HSIC-1) when feature counts are large relative to `n_samples`, comparing against `cka_biased` to diagnose finite-sample upward bias. Pass `groups` when rows share blocks or sessions so surrogates and `jackknife=True` preserve block dependence, and choose `kernel="rbf"` to detect nonlinear representational alignment.

## 4. Minimal Workflow
```python
# Input: stochastic synthetic.
import jnwb
import numpy as np

rng = np.random.default_rng(42)
X = rng.normal(size=(60, 20))  # 60 trials, 20 units
labels = np.array([0] * 30 + [1] * 30)

res = jnwb.nested_cv_linear_svm(X, labels, n_splits=3)
assert res["accuracy"] >= 0.0
```

## 5. Verification
- `nested_cv_linear_svm` recovers known synthetic separability.
- For `pearson`, `spearman`, and `kendall`, the permutation null on independent inputs has mean near 0; `cka`, `rv`, `hsic`, `distance_correlation`, and `procrustes` are non-negative.

## 6. Documentation
- [`docs/03_representational_similarity_jrsa.md`](../../docs/03_representational_similarity_jrsa.md)
- [`docs/09_decoding_and_visual_qc.md`](../../docs/09_decoding_and_visual_qc.md)
