# Decoding & Unit-Quality Plots

## 1. Population Decoding & Nested Cross-Validation (`jnwb.decoding`)

`jnwb.decoding` provides a linear support vector machine (SVM) decoder with nested cross-validation, cross-temporal population generalization (`temporal_generalization`), majority baselines, and separate fold-partitioning functions that hold out whole groups against temporal autocorrelation leakage.

The diagram below has three entry points and no edge between them, which is the separation this
page turns on: the partitioning chain on the trial table never reaches `nested_cv_linear_svm`.

```mermaid
graph LR
    Trials[Trial table: trial_id, session, analysis, slot_key, cycle] --> Outer[assign_outer_folds: leave-one-group-out]
    Outer --> Inner[build_inner_validation_partitions]
    Inner --> Apply[Caller indexes its own X and labels by trial_id, and fits its own estimator]
    Feats[X: n_samples x n_features, with labels: n_samples] --> Train[nested_cv_linear_svm: stratified folds, over rows or over groups]
    Feats --> Base[majority_baseline / fold_majority_baseline]
    Raster[Raster: n_trials x n_space x n_time] --> Ladder[build_representation_ladder: R0/R1/R2 contracts]
```

### Nested CV Linear SVM Decoding (`nested_cv_linear_svm`)

```python
import jnwb

# X: (n_samples, n_features) feature matrix
# labels: (n_samples,) integer condition labels
decode_res = jnwb.nested_cv_linear_svm(X, labels, n_splits=5)

print("CV Accuracy:", decode_res["accuracy"])
print("Majority Baseline:", decode_res["majority_baseline_accuracy"])
print("F1 Score:", decode_res["f1"])
print("ROC-AUC:", decode_res["auc"])
```

**Without `groups` this call does not hold out groups**: its folds are drawn over rows. When
rows are trials from the same block, cycle or session, neighboring trials share slow drift and
a fold boundary inside a block leaks it, so the accuracy is above what the same decoder would
reach on a held-out block. Pass one group id per trial to hold out whole groups:

```python
# block_id: (n_samples,) block, cycle or session of each trial
grouped_res = jnwb.nested_cv_linear_svm(X, labels, n_splits=5, groups=block_id)
```

| | `groups=None` | `groups=block_id` |
|---|---|---|
| Outer folds | `StratifiedKFold` over rows | `StratifiedGroupKFold` over the groups in an order drawn from `rng`: each group in one test fold, class balance kept as far as the groups allow |
| Inner search for C | `StratifiedKFold` over training rows | `StratifiedGroupKFold` over training groups; `C=1.0` when fewer than two training groups remain or an inner training split would hold one class |
| `n_splits` clipped to | minority-class count | minority-class count and group count |
| `cv_scheme` | `"nested_stratified"` | `"nested_stratified_group"` |

`majority_baseline` and `fold_majority_baseline` compute the chance floor, and `build_representation_ladder` builds nested feature sets.

A grouped call raises when an outer training fold holds a single class, which a class present
in only one group always causes. Read either accuracy against `majority_baseline_accuracy`,
which is returned for that purpose and is not 0.5 unless the classes are balanced.

`assign_outer_folds` and `build_inner_validation_partitions` below compute leave-one-group-out
partitions within strata, and **no jnwb call applies them.** The decoder declares no
parameter that takes a partition table, and it returns metrics rather than a fitted
estimator. Applying them means fitting your own estimator over the trial ids they list.

![Nested Cross-Validated Population Decoding](assets/figures/fig07_population_decoding.png#only-light)
![Nested Cross-Validated Population Decoding](assets/figures/fig07_population_decoding.dark.png#only-dark)

Panel A of that figure is the per-fold accuracy drawn against `majority_baseline_accuracy`,
which is the comparison the paragraph above asks for. Panel B is `jnwb.nested_cv_linear_svm`'s out-of-fold AUC against its chance of 0.5, and its F1. Both
are row-wise folds on synthetic data, so the number is the upper bound described above, not a
grouped result.

### Temporal generalization (`temporal_generalization`)

`temporal_generalization(X, labels, *, n_surrogates, ...)` computes the cross-temporal
generalization matrix `matrix[t_train, t_test]` on `(n_trials, n_features, n_times)` arrays
([King & Dehaene, 2014](references.md#representational-analysis)), returning a
`TemporalGeneralizationResult`. A class-balanced, scale-invariant ridge classifier is fitted
strictly inside each outer fold at every `t_train` and applied with `t_train` standardization
statistics across every held-out `t_test`. With `n_surrogates > 0`, one-sided (`"greater"`)
Phipson-Smyth p-values and BH-FDR q-values (`p_diagonal`/`q_diagonal`, `p_matrix`/`q_matrix`)
test above-chance decoding (below-chance reversals give `p` near `1.0`). Pass `groups=` for
`StratifiedGroupKFold` and default `"within_group"` permutations (requires `>= 2` classes in at
least one group; opting into `permutation_scheme="global"` with `groups=` breaks group exchangeability).

### Forward activation patterns (`decoder_activation_patterns`)

`decoder_activation_patterns(X, weights, *, standardize=False, n_bootstrap=0, groups=None, ...)`
transforms backward linear decoder weights $W$ into forward activation patterns
$A = \Sigma_X W \Sigma_{\hat{S}}^{-1}$ ([Haufe et al., 2014](references.md#representational-analysis))
via thin SVD in $O(NPK)$ time without forming $\Sigma_X$, returning an
`ActivationPatternsResult` with `patterns`, dimensionless `correlation_patterns`,
`weight_to_pattern_cosine` (suppressor-rotation diagnostic), rank/condition diagnostics, and
optional fixed-weight trial or cluster bootstrap intervals (`pattern_sem`, `pattern_ci_low`,
`pattern_ci_high`, quantifying covariance-transformation uncertainty conditional on `W`, not
decoder-refitting variance). Pass `standardize=True` when `weights` were fitted on z-scored
features.

### Generalized eigendecomposition (`ged`)

`ged(signal, reference, *, n_components=None, rank_tol=1e-6, reg=0.0, center=True, n_surrogates, rng=42, signal_class=...)`
contrasts two matching-channel 2-D `(n_channels, n_samples)` or 3-D `(n_trials, n_channels, n_times)`
arrays by solving $C_S W = C_{R,\mathrm{reg}} W \operatorname{diag}(\lambda)$ ([Cohen, 2022](references.md#representational-analysis)),
returning a `GEDResult` with backward `filters`, Haufe forward activation `patterns`
([Haufe et al., 2014](references.md#representational-analysis)), SNR `eigenvalues`,
`csp_eigenvalues = eigenvalues / (1 + eigenvalues)`, `variance_explained`, and `W`-projected
`sources_signal` and `sources_reference` (unit reference variance only when `reg == 0`;
`reg > 0` raises `effective_rank` of `C_R_reg`). Set `center=False` to include condition mean shifts;
pass `n_surrogates > 0` on 3-D inputs for trial-label permutation max-eigenvalue FWER `p_values`
(asymptotically exchangeable under per-condition `center=True` centering). Use `patterns` (not
`filters`) for spatial or laminar localization.

### Cross-condition generalization performance (`ccgp`)

`ccgp(X, dichotomy, conditions, *, null_method, n_surrogates, ridge=1.0, standardize=True, rng=42, signal_class=...)`
measures abstract factorized geometry on 2-D `(n_trials, n_features)` arrays
([Bernardi et al., 2020](references.md#representational-analysis)), returning a `CCGPResult` with
leave-one-condition-pair-out `ccgp_score` (and `split_accuracies`), exact `m_0!`-bijection
`parallelism_score` (for balanced `m_0 == m_1 <= 6`), and stratified CV `full_decoding_accuracy`.
High `full_decoding_accuracy` paired with chance `ccgp_score` and low or negative
`parallelism_score` indicates nonlinear context-specific coding rather than abstraction. Select
`null_method="geometric"` (isotropic norm-matched centroid randomization preserving noise) or
`"trial_label"` (trial permutation) with explicit `n_surrogates`.

### Bias-corrected linear Fisher information (`fisher_information`)

`fisher_information(X, labels, *, delta_s=1.0, shrinkage="none", subset_sizes=None, n_subsets=20, n_permutations, ci_level=0.95, rng=42, signal_class=...)`
estimates exact two-sample bias-corrected linear Fisher information and analytical confidence
intervals ([Kanitscheider et al., 2015](references.md#representational-analysis)) alongside an
independent-noise shuffled comparator (`fisher_info_shuffled`, `correlation_ratio`),
differential-correlation noise-mode geometry ([Moreno-Bote et al., 2014](references.md#representational-analysis)),
optional correlation-standardized Ledoit-Wolf shrinkage (`shrinkage="ledoit_wolf"` for high `p`),
subpopulation scaling curves (`subset_sizes`), and trial-label permutation p-values, returning a
`FisherInformationResult`. Only unregularized `shrinkage="none"` (or `0.0`, `n_trials >= p_active + 4`) is
bias-corrected with analytical SE/CI.

### Temporal response functions (`temporal_response_function`)

`temporal_response_function(stimulus, response, *, fs, lag_window_s=(0.0, 0.25), direction="forward", alphas=None, n_folds=5, groups=None, standardize=True, null_method, n_surrogates, rng=42, signal_class=...)`
fits cross-validated ridge Multivariate Temporal Response Functions using valid-slice lag
matrices (no zero-padding bias and no cross-trial wrapping) and thin-SVD ridge regularization
([Crosse et al., 2016](references.md#representational-analysis);
[Theunissen et al., 2001](references.md#representational-analysis);
[Holdgraf et al., 2017](references.md#representational-analysis)). Set `direction="forward"`
for encoding (`response` from `stimulus`) or `"backward"` for decoding (`stimulus` from
`response`). Pass `null_method="trial_shuffle"` (on 3-D trials) or `"circular_shift"` with
explicit `n_surrogates > 0` for Phipson-Smyth surrogate testing and Benjamini-Hochberg
`output_q_values` evaluated at fixed `best_alpha`.

### Baselines & Fold Partitions

```python
# Unconditioned majority class baseline
base_acc = jnwb.majority_baseline(labels)

# Fold-aware majority baseline
fold_acc = jnwb.fold_majority_baseline(y_train, y_test)

# Assign outer folds by holding out whole groups. This takes a trial TABLE, not a
# label vector: `trials` needs trial_id, the analysis_cols that identify an
# independent stratum, and the group column that folds hold out whole. Folds are
# assigned separately within each stratum, and a stratum with fewer than two groups
# is marked "insufficient_groups" rather than given an invented split.
outer_folds = jnwb.assign_outer_folds(trials, group_col="cycle")

# Nested inner train/validation partitions, long format: one row per
# (stratum, outer_fold, inner_fold, trial_id), with `inner_role` one of
# "inner_train", "inner_validation", "insufficient_training_groups". The outer test
# group is never used in an inner partition.
inner_splits = jnwb.build_inner_validation_partitions(outer_folds)

# Applying them is the caller's job: select the trial ids for one inner fold, then index
# your own X and labels with them and fit your own estimator.
one_fold = inner_splits[(inner_splits["outer_fold"] == 0) & (inner_splits["inner_fold"] == 0)]
train_ids = one_fold.loc[one_fold["inner_role"] == "inner_train", "trial_id"].to_numpy()
val_ids = one_fold.loc[one_fold["inner_role"] == "inner_validation", "trial_id"].to_numpy()

# R0/R1/R2 representation contracts from a (n_trials, n_space, n_time) raster.
# This fits no model and takes no labels: it reports what each representation
# preserves. R0 collapses time, R1 vectorizes without discarding samples, R2 keeps
# the tensor and records the space-axis topology constraint. LFP requires
# spatial_axis_metadata; SPK units are unordered without a preregistered order.
ladder_res = jnwb.build_representation_ladder(raster, modality="SPK")
```

---

## 2. Unit-Quality Plots (`jnwb.visual_qc`)

`jnwb.visual_qc` draws multi-panel figures for inspecting spike sorting, waveform stability, and noise distributions.

### Unit Waveform Pagination & Noise Diagnostics

All three take a units or comparison **DataFrame**, not raw signals, and none of them
groups for you.

```python
import jnwb

# Six panels: firing rate, SNR, waveform duration, quality, quality by area, stability.
# `session_ids` filters rows; there is no `group_by` parameter.
fig_dist = jnwb.visual_qc.plot_unit_quality_distribution(units_df, session_ids=[1, 2])

# 2x2 noise vs. signal diagnostic panel, from the same units table --
# not from LFP segments or spike trains.
fig_noise = jnwb.visual_qc.plot_noise_vs_signal(units_df)

# Multi-session QC comparison bars: one row per session, with columns session_id,
# snr_mean and total_units, and optionally snr_good_rate (a fraction, 0 to 1).
fig_comp = jnwb.visual_qc.compare_session_quality(sessions_comparison_df)
```

### Unit Quality Example

Measure the quality of five synthetic units on an eight-contact probe, draw their waveforms down
the probe, and see the four outcomes the unit-quality measures route to: a measure executed, a
missing input requested, a result reported as not estimable, and a single-neuron claim declined.

Run the executable notebook:

```bash
jupyter lab examples/notebooks/unit_quality.ipynb
```

`examples/` ships in neither the wheel nor the sdist, so this line needs a [clone](install.md#source-checkout), not `pip install jnwb`.

| Step | Calls | Reports |
|---|---|---|
| Waveform measures | `waveform_features`, `waveform_snr`, `waveform_flatness`, `spatial_derivative_sharpness` | Amplitude in uV, duration in ms, SNR, and two flags against cut-offs the notebook states |
| Spike-train measures | `presence_ratio`, `isi_cv`, `refractory_contamination` | Presence over 60 s blocks, interval variation, violations and contamination for a stated refractory period |
| Waveforms down the probe | `visual_qc.plot_unit_waveforms` | Every contact of each unit, with the voltage unit written on the axis |
| Outcomes | the calls above | One input requested, three results reported as NaN, one claim declined |

![Mean waveforms of five made-up units down an eight-contact probe, and presence ratio against refractory contamination per unit](assets/figures/fig30_unit_quality_waveforms.png#only-light)
![Mean waveforms of five made-up units down an eight-contact probe, and presence ratio against refractory contamination per unit](assets/figures/fig30_unit_quality_waveforms.dark.png#only-dark)

Synthetic: five made-up units generated for this figure, not the notebook's units. Unit 2 stops firing after 240 s, unit 3 carries extra spikes from another source, and unit 4 is flat. A is drawn from `jnwb.waveform_features`; B and C from `jnwb.presence_ratio` and `jnwb.refractory_contamination`.

Every unit and spike train is generated in the notebook from a seeded generator, so each number
describes the made-up units alone. A measure reads one unit and keeps or rejects none; the
measures are defined in [Spikes & Onset Dynamics](06_spikes_psth_and_onset_dynamics.md).

`jnwb.screen_units_against_labels` (top-level, not in `jnwb.visual_qc`) reports held-out agreement per session. `ci_low` and `ci_high` bound the fraction of held-out units whose predicted label equals the curator's label, not balanced accuracy. Agreement does not show a single neuron.

---

## 3. Publication Vector Graphics Standards (`jnwb.viz`)

### The Editable Vector Text Standard (`setup_vector_graphics`)

Standard matplotlib exports frequently convert text into non-editable paths. `jnwb.setup_vector_graphics` configures matplotlib rcParams for full text editability in Adobe Illustrator and Inkscape:

```python
import jnwb

# Call once at the start of a script or notebook
jnwb.setup_vector_graphics()
# Sets exactly three rcParams:
# - svg.fonttype    = 'none'  (preserves text as true SVG text elements)
# - font.sans-serif = ['Arial', 'Helvetica', 'DejaVu Sans']
# - font.family     = 'sans-serif'
```

**SVG only.** It does not touch `pdf.fonttype` or `ps.fonttype`, so PDF and EPS exports
still embed text as Type-3 paths. Set those yourself when the target is PDF:

```python
import matplotlib.pyplot as plt

plt.rcParams["pdf.fonttype"] = 42
plt.rcParams["ps.fonttype"] = 42
```

### Tight Auto-Axis Bounding (`apply_tight_auto_axis`)

Pins the x-axis to `x_span` and fits the y-axis to the plotted lines with a margin. The y lower
limit is floored at 0 only when no plotted value is negative, so signed data such as z-scores or
LFP keeps its negative values in view.

```python
import matplotlib.pyplot as plt

fig, ax = plt.subplots()
ax.plot([0, 1, 2], [10, 20, 15])

# x-axis pinned to (0, 2); y-axis fitted to the line with a 10% margin
jnwb.apply_tight_auto_axis(ax, x_span=(0, 2), y_margin=0.10)
```

### Multi-Format Figure Suite Saving (`save_figure_suite`)

Saves each figure in each requested format (SVG for layout, PDF for vector review, PNG for slide presentations), one file per figure and format, at `dpi` (default 300) for the raster formats:

```python
jnwb.save_figure_suite(
    figures=[fig],
    output_dir="outputs/figures",
    basename="fig01_overview",
    formats=["png", "pdf", "svg"],
    dpi=300
)
# Automatically writes:
# - outputs/figures/fig01_overview_page1.png
# - outputs/figures/fig01_overview_page1.pdf
# - outputs/figures/fig01_overview_page1.svg
```

## References

The methods on this page are cited in [References](references.md).
