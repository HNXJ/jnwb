# Directed Connectivity

## 1. Overview & Directed Invariants

`jnwb.connectivity` provides estimators for directed interaction between continuous or generic time series (`signal_class` in `'lfp'`, `'ieeg'`, `'eeg'`, `'meg'`, `'muae'`, `'generic'`) and spike-derived series (`signal_class="spikes"`): Granger and spectral Granger, Phase Slope Index (PSI), Transfer Entropy (TE), spike mutual information, and network topology. Distinct signal classes are never pooled. When comparing conditions with differing band power or SNR, match trials first with `stratify_trials_by_power` or `match_trials_by_covariates`.

The diagram below shows which estimators feed the network layer. Spike mutual information is the
one that does not: it is a pairwise quantity here and no edge carries it into the graph.

```mermaid
graph LR
    Sig[Multi-Channel Continuous / Spike Data] --> Granger[Granger / Spectral Granger]
    Sig --> PSI[Phase Slope Index]
    Sig --> TE[Transfer Entropy]
    Sig --> MI[Spike Mutual Information]
    Granger --> Net[Directed Network & Graph Topology]
    PSI --> Net
    TE --> Net
```

### Invariant: Statistical Predictability vs. Physical Causality
$$\text{Association} \neq \text{Directionality} \neq \text{Causality}$$
Granger causality, PSI, and TE establish statistical predictability / lag asymmetry in observed time series. `jnwb` distinguishes statistical directed metrics from perturbational physical causality.

---

## 2. Granger Causality & Spectral Granger (`jnwb.connectivity`)

Every directed estimator returns a `DirectedResult` with `x_to_y`, `y_to_x`, `net`, and optional `p_x_to_y` / `p_y_to_x` / `p_net` fields (not `statistic` / `pvalue`).

### Bivariate time-domain Granger (`granger`)

```python
import numpy as np
import jnwb

rng = np.random.default_rng(0)
X = rng.normal(size=500)
Y = np.zeros(500)
Y[1:] = 0.6 * X[:-1] + 0.2 * rng.normal(size=499)

result = jnwb.granger(
    X, Y,
    order="auto",
    signal_class="lfp",
    max_lag=20,
    criterion="bic",
    n_surrogates=200,
    rng=0,
)
print(f"X -> Y: {result.x_to_y:.4f} (p={result.p_x_to_y:.4f})")
print(f"Y -> X: {result.y_to_x:.4f} (p={result.p_y_to_x:.4f})")
print(f"Net: {result.net:.4f}")
```

`order` is `"auto"` or a fixed integer >= 1. `granger` and `granger_spectral` raise
`ValueError` on `0`, a fraction or a bool rather than fitting a model with no history, which
would read as no coupling. `device="cuda"` runs `granger`'s fits on the GPU
([install](install.md#gpu-and-parallel-execution)).

`granger_time_reversed(X, Y, order=...)` fits `granger` on the forward trials and on the trials
reversed in time, at the same fixed integer order; an "auto" order raises. The net direction
decides: `diagnostics['sign_flip']` is True when it changes sign under reversal. Without a sign
flip the directed claim is declined, with the warning `no_sign_flip_on_time_reversal` and
`ok_for_interpretation` set to False (Winkler et al., 2016). With `n_surrogates > 0` the surrogate
p-values of both nets are reported and do not enter the decision. The verdict is predictive, as the
rest of `granger` is.

### Spectral Granger (`granger_spectral`)

Frequency-resolved Granger with optional band summaries in `per_band`:

```python
spectral_res = jnwb.granger_spectral(
    X, Y,
    fs=1000.0,
    signal_class="lfp",
    bands_hz=jnwb.CANONICAL_BANDS,
    n_freqs=256,
    n_surrogates=100,
    rng=0,
)
assert spectral_res.spectrum is not None
print("Beta-band summary:", spectral_res.per_band.get("beta"))
```

`granger_spectral` is parametric. `granger_nonparametric(X, Y, fs=..., bands_hz=...)` factorizes the Welch
cross-spectrum by Wilson's (1972) iteration and fits no VAR, so it takes no `order`; a factorization
that does not converge raises. It is not the multitaper estimate of
[Vezoli et al. (2021)](references.md#pitfalls), so its values are not directly comparable with
published multitaper values. The
[pitfalls of coupling and direction](common_mistakes.md#interpretational-pitfalls-of-coupling-and-direction)
are stated once there.

![Spectral Granger causality in both directions for a simulated pair](assets/figures/fig17_spectral_granger.png#only-light)
![Spectral Granger causality in both directions for a simulated pair](assets/figures/fig17_spectral_granger.dark.png#only-dark)

The figure is synthetic: X is an AR(2) process resonating at 22 Hz, and Y carries X at an 8 ms lag with gain 0.8 plus noise. In the 14–30 Hz band, `jnwb.granger_spectral` gives a mean of 3.128 for X to Y and 0.002 for Y to X, with no diagnostic warning.

---

## 3. Phase Slope Index (`jnwb.connectivity`)

### Phase slope index (`phase_slope_index`)

PSI estimates lag asymmetry from the slope of cross-spectral phase across frequency bins. Positive `net` (and `x_to_y` for PSI) indicates X leads Y under the PSI convention.

```python
x_long = rng.normal(size=4000)
y_long = np.zeros(4000)
y_long[5:] = 0.6 * x_long[:-5] + rng.normal(size=3995)   # X leads Y by 5 samples

psi_res = jnwb.phase_slope_index(
    x_long, y_long,
    fs=1000.0,
    signal_class="lfp",
    bands_hz={"beta": (14.0, 30.0), "gamma": (32.0, 80.0)},
    nperseg=250,          # 4 Hz resolution, 31 segments
    jackknife=True,
    n_surrogates=200,
    rng=0,
)
print("PSI X -> Y:", psi_res.x_to_y, "lead p:", psi_res.p_net)
print("coupling p:", psi_res.diagnostics["p_coupling_surrogate"])
print("Band summaries:", psi_res.per_band)
```

`p_net`, equal to `p_x_to_y` and `p_y_to_x`, is the jackknife t test of a lead;
`p_coupling_surrogate` tests coupling, zero lag included. The jackknife leaves out one trial, or
with fewer than three trials one segment and warns. Under a zero-lag
[common source](common_mistakes.md#interpretational-pitfalls-of-coupling-and-direction) the lead p
rejects at 0.04 to 0.06 for a nominal 0.05, and 0.06 to 0.08 leaving out segments; the
surrogate p, up to 0.46. The default `nperseg` leaves at least 20 segments when the record allows it, and never goes below 16 samples (a single trial under about 160 samples has fewer than 20 and warns). Below 7 trials the surrogate circularly shifts each trial of the second series; from 7 trials it pairs each trial with another, and `params['surrogate_scheme']` records which ran.

![Directed Connectivity and Phase Slope Index](assets/figures/fig09_directed_connectivity.png#only-light)
![Directed Connectivity and Phase Slope Index](assets/figures/fig09_directed_connectivity.dark.png#only-dark)

Panel A is `jnwb.granger` at order 15 on a synthetic pair with a known lead; panel B is
`jnwb.phase_slope_index` on the same pair.

The figure of the phase slope index over a one-bin band is in [Common Mistakes, section 7](common_mistakes.md#7-misinterpreting-phase-slope-index-on-narrowband-signals).

---

## 4. Transfer Entropy (`jnwb.connectivity`)

### Transfer entropy (`transfer_entropy`)

Information-theoretic directed coupling with explicit discretization strategy:

$$T_{X \to Y} = H(Y_t | Y_{t-1:t-k}) - H(Y_t | Y_{t-1:t-k}, X_{t-u:t-u-l+1})$$

`k` is the target history, `l` the source history and $u$ is `delay`, as in Schreiber (2000), eq. 4.

```python
te_res = jnwb.transfer_entropy(
    X, Y,
    k=1, l=1, delay=1,
    signal_class="lfp",
    estimator="quantile",   # quantile | uniform | discrete
    bins=4,
    n_surrogates=200,
    rng=0,
)
print(f"TE X -> Y: {te_res.x_to_y:.4f} (p={te_res.p_x_to_y})")
print("units:", te_res.unit)   # bits
```

TE is reported in **bits** (the estimator uses $\log_2$), and the result carries
`unit='bits'` rather than leaving the base to be inferred. A TE of 0.05 bits is not
0.05 nats and not a percentage. The quantity is a reduction in uncertainty about $Y_t$
given $X$'s past: directed predictability, not a mechanism, and its magnitude depends on
the discretization (`estimator`, `bins`) as well as on the coupling.

`estimator="symbolic"` (ordinal patterns) raises `ValueError`. Its surrogate null is not
calibrated under zero-lag mixing: two noisy copies of one white source, with no directed
coupling, test significant in both directions. Use `"quantile"`.

`"quantile"` is safe under zero-lag mixing only for a white common source: a colored one gives
X's past information about Y's present beyond Y's noisy past, and TE, like Granger, rejects. The
surrogate p compares plug-in values; `bias_correction` changes only the estimate. At 4 bins and
`k = l = 1` a white common source is rejected at 0.025 to 0.06 for a nominal 0.05 (n = 500 to
8000). The p is conservative at large state spaces: at 8 bins or `k = l = 2`, none of 1000 pairs
rejected.

---

## 5. Spike Mutual Information (`jnwb.connectivity`)

### Spike mutual information (`spike_mutual_information`)

```python
spike_times1 = np.array([0.01, 0.05, 0.12, 0.2])
spike_times2 = np.array([0.02, 0.06, 0.15, 0.25])

# Binary occupancy MI (default) or spike-count MI via estimator=
mi_bin = jnwb.spike_mutual_information(
    spike_times1, spike_times2,
    time_window_s=(0.0, 0.5),
    bin_ms=10.0,
    estimator="binary_occupancy",
)

mi_count = jnwb.spike_mutual_information(
    spike_times1, spike_times2,
    time_window_s=(0.0, 0.5),
    bin_ms=10.0,
    estimator="spike_count",
)
```

Both mutual informations are in **bits**, from the same $\log_2$ convention. MI is
symmetric, so neither value carries a direction however the arguments are ordered, and
both are bounded above by the entropy of the coarser variable: with 10 ms bins over a
0.5 s window, binary occupancy MI cannot exceed 1 bit per bin.

---

## 6. All-to-All Directed Networks & Graph Topology

### Pairwise and network-level coupling

`directed_connectivity` is **pairwise** (two signals), and `as_trials` reshapes continuous traces into trial segments. `directed_network` takes a mapping of channel labels to signals and returns matrices plus per-pair `DirectedResult` objects.

```python
signals = {"A": X, "B": Y, "C": rng.normal(size=500)}

pair = jnwb.directed_connectivity(X, Y, method="granger", order=2, n_surrogates=50, rng=0)

network = jnwb.directed_network(
    signals,
    signal_class="lfp",
    method="granger",
    order=2,
    fdr=True,
    n_surrogates=200,
    rng=0,
)
print("Labels:", network["labels"])
print("Directed matrix shape:", network["matrix"].shape)   # M[i, j]: influence of i on j
```

Over 6 ordered pairs a lone true edge has a Benjamini-Hochberg q of at least
`6 / (n_surrogates + 1)`, so it needs 120 surrogates to reach 0.05. Each pair's seed is in
`pair_seeds`.

Each edge is fitted on its pair alone. A common driver (Z drives X and, later, Y) or an indirect
path (X drives Z, Z drives Y) therefore appears as a direct X -> Y edge;
`granger(..., Z=...)`, or `directed_network(..., conditional=True)` for Granger, conditions on
the other signals and removes it:

```python
z = rng.normal(size=2000)
x_drv, y_drv = np.zeros(2000), np.zeros(2000)
x_drv[1:] = 0.6 * z[:-1] + rng.normal(size=1999)
y_drv[3:] = 0.6 * z[:-3] + rng.normal(size=1997)

pairwise = jnwb.granger(x_drv, y_drv, order="auto", max_lag=20, signal_class="lfp")
given_z = jnwb.granger(x_drv, y_drv, order="auto", max_lag=20, Z=z, signal_class="lfp")
print(f"X -> Y p: {pairwise.p_x_to_y:.2g} alone, {given_z.p_x_to_y:.2g} given Z")
```

### Graph topology metrics (`network_topology`)

Threshold the significance mask, not the raw matrix. Granger values are non-negative, so a
threshold of 0 on `network["matrix"]` keeps every edge and gives density 1.

```python
significant = (network["q_matrix"] < 0.05).astype(float)
topo = jnwb.network_topology(significant, threshold=0.5)
print("In-degrees:", topo["in_degrees"])
print("Out-degrees:", topo["out_degrees"])
print("Density:", topo["density"])
```

### Partial directed coherence & directed transfer function (`partial_directed_coherence`)

`partial_directed_coherence(data, *, fs, n_surrogates, ...)` fits a joint $K$-channel MVAR($p$)
model to `(n_channels, n_times)` or `(n_trials, n_channels, n_times)` series
([Lütkepohl, 2005](references.md#directed-connectivity)) and returns a `PDCResult` holding
squared Partial Directed Coherence (`pdc[src, tgt, f]`, isolating direct frequency-specific
influence while conditioning on all other recorded channels;
[Baccalá & Sameshima, 2001](references.md#directed-connectivity);
[Baccalá, Takahashi & Sameshima, 2007](references.md#directed-connectivity)) and squared Directed
Transfer Function (`dtf[src, tgt, f]`, capturing total direct plus indirect cascade flow;
[Kamiński & Blinowska, 1991](references.md#directed-connectivity)), with optional band averages,
companion-matrix stability diagnostics, and circular-shift or trial-shuffle BH-FDR surrogate tests.
Use `normalization="generalized"` (default) whenever channels differ in amplitude scale, and pass
broadband signals rather than pre-bandpassed traces.

### Communication subspace (`communication_subspace`)

`communication_subspace(X, Y, *, n_surrogates, ...)` estimates the predictive dimensionality from
a source population `X` `(n_obs, n_source)` to a target population `Y` `(n_obs, n_target)` via
cross-validated ridge reduced-rank regression ([Semedo et al., 2019](references.md#directed-connectivity)),
returning a `CommunicationSubspaceResult`. Centering and ridge selection run inside each training
fold; pass `groups=` to hold out whole trials or blocks. `optimal_rank` applies the 1-SE rule
(returning `0` when the mean baseline lies within 1 SEM of peak $R^2$). The estimate measures
shared predictive variance, not monosynaptic or causal connectivity.

### Canonical correlation (`canonical_correlation`)

`canonical_correlation(X, Y, *, n_surrogates, ...)` estimates symmetric shared linear subspaces
between two populations `X` `(n_obs, n_x)` and `Y` `(n_obs, n_y)` via scale-invariant thin-SVD
ridge-regularized cross-validated CCA ([Hotelling, 1936](references.md#directed-connectivity);
[Vinod, 1976](references.md#directed-connectivity); [Hardoon et al., 2004](references.md#directed-connectivity);
[Semedo et al., 2020](references.md#directed-connectivity)), returning a `CCAResult`. Centering,
optional standardization, and relative ridge selection run strictly inside each training fold;
held-out correlations preserve training-fold sign, `x_basis`/`y_basis` are orthonormal in
canonical order for composition with `subspace_alignment`, and `p_values` are uncorrected
one-sided (`greater`) global-null tests ($H_0: \Sigma_{XY}=0$). CCA is undirected and measures
linear co-variation, not causal interaction.

### Multiset canonical correlation (`multiset_cca`)

`multiset_cca(views, *, n_components=None, ridge=None, ridge_grid=None, n_folds=5, groups=None, standardize=False, n_surrogates, surrogate_method="circular_shift", rng=42, signal_class=...)` generalizes `canonical_correlation` to `M >= 2` simultaneous populations or recording sites via regularized MAXVAR Generalized CCA ([Kettenring, 1971](references.md#directed-connectivity); [Vinod, 1976](references.md#directed-connectivity); [Hardoon et al., 2004](references.md#directed-connectivity)), returning a `MultisetCCAResult`. Preprocessing and relative ridge selection run strictly inside each training fold. It reports held-out mean off-diagonal `cv_correlations`, the full `cv_pairwise_correlations` matrix identifying which subsets of views share each mode, MAXVAR `eigenvalues` and `normalized_shared_variance`, orthonormal `view_bases`, forward feature-to-consensus `view_loadings`, and optional global independence-null Phipson-Smyth `p_values` (not sequential residual nulls), BH-FDR `q_values`, and max-statistic FWER `p_global`.

### Gaussian-copula mutual information (`gaussian_copula_mi`)

`gaussian_copula_mi(x, y, *, z=None, y_type="continuous", bias_correct=True, n_surrogates, surrogate_method="row_shuffle", groups=None, rng=42, signal_class=...)` estimates multivariate mutual information `I(X; Y)` and conditional mutual information `I(X; Y | Z)` in bits via rank-based Gaussian copula normalization and Wishart digamma bias subtraction ([Ince et al., 2017](references.md#information-measures)), returning a `GaussianCopulaMIResult`. It supports continuous-continuous and continuous-discrete (`y_type="discrete"`) pairings, invariant to strictly increasing marginal transforms. When `z` is provided, it also reports `unconditional_mi_bits` and `interaction_information_bits = I(X; Y) - I(X; Y | Z)` (positive redundancy, negative joint-only co-information), with Freedman-Lane residual-permutation Phipson-Smyth p-values (re-projected onto `col(Z)^perp` for continuous `y`).

### Partial information decomposition (`partial_information_decomposition`)

`partial_information_decomposition(x1, x2, y, *, y_type="continuous", bias_correct=True, n_surrogates, surrogate_method="row_shuffle", groups=None, rng=42, signal_class=...)` decomposes joint Gaussian-copula mutual information `I(X1, X2; Y)` in bits into `redundancy`, `unique_1`, `unique_2`, and `synergy` atoms using Minimum Mutual Information PID ([Barrett, 2015](references.md#information-measures); [Ince et al., 2017](references.md#information-measures)), returning a `PIDResult`. Exact additive identities hold (`total_mi == redundancy + unique_1 + unique_2 + synergy`, `co_information == redundancy - synergy == -net_synergy`), with plug-in uncorrected atoms reported beside bias-corrected estimates (never clamped on finite null samples). It captures linear-covariance complementary coding rather than symmetric quadratic XOR. Setting `n_surrogates > 0` tests the global target-independence null `H0: (X1, X2) perp Y` (uncorrected across atoms), not a conditional zero-complementary-information null.

### Cross-frequency directionality (`cross_frequency_directionality`)

`cross_frequency_directionality(signal_phase, fs, phase_band_hz, amp_band_hz, *, signal_amp=None, nperseg=None, noverlap=None, filter_order=4, edge_trim_samples=0, n_surrogates, surrogate_method="time_shift", rng=42, signal_class=...)` computes the Phase Slope Index between a low-frequency phase-bearing signal and the Hilbert amplitude envelope of a bandpass-filtered high-frequency oscillation across `phase_band_hz` ([Jiang et al., 2015](references.md#directed-connectivity); [Nolte et al., 2008](references.md#directed-connectivity)), returning a `CrossFrequencyDirectionalityResult`. Positive `cfd` indicates low-frequency phase leads high-frequency amplitude; negative indicates amplitude leads phase. Zero-lag coupling yields `cfd` near `0`. Use `jackknife_z` for zero-lag-robust directional inference; two-sided Phipson-Smyth `p_value` tests global coupling (including zero-lag PAC). Warns when `amp_band_hz` is narrower than `2 * phase_band_hz[1]`.

### Orthogonalized amplitude-envelope correlation (`amplitude_envelope_correlation`)

`amplitude_envelope_correlation(data, *, fs, band_hz, orthogonalize=True, envelope_transform="linear", filter_order=4, edge_trim_s=0.0, n_surrogates, surrogate_method="auto", min_shift_s=None, fdr_alpha=0.05, rng=42, signal_class=...)` computes pairwise raw and power-orthogonalized band-limited amplitude-envelope correlations across 2-D `(n_channels, n_samples)` or 3-D `(n_trials, n_channels, n_samples)` arrays ([Hipp et al., 2012](references.md#coherence-and-phase)), returning an `AmplitudeEnvelopeCorrelationResult`. Pairwise orthogonalization removes instantaneous zero-lag components before correlating linear or log envelopes (`"log"` matches Hipp et al.'s log-power transform), reporting `zero_lag_leakage = raw_aec - orth_aec` (which also includes attenuation of genuine lagged coupling). Optional `trial_shuffle` or `circular_shift` surrogates return two-sided Phipson-Smyth `p_values`, BH-FDR `q_values`/`significant`, and max-statistic FWER `p_global`.

### Convergent cross mapping (`convergent_cross_mapping`)

`convergent_cross_mapping(x, y, *, embed_dim=3, delay=1, library_sizes=None, n_lib_samples=20, theiler_radius=None, null_method, n_surrogates, rng=42, signal_class=...)` tests nonlinear directional coupling between shadow manifolds reconstructed within each trial ([Sugihara et al., 2012](references.md#directed-connectivity); [Takens, 1981](references.md#directed-connectivity)), returning a `CCMResult`. Following the library direction convention, `x_to_y` reports $\rho(X, \hat{X} \mid M_Y)$ (testing $X \to Y$) and `y_to_x` reports $\rho(Y, \hat{Y} \mid M_X)$ (testing $Y \to X$), paired with convergence gains `rho(L_max) - rho(L_min)` and cached-weight Phipson-Smyth surrogates (`"phase_randomization"`, `"circular_shift"`, `"trial_shuffle"`, or `"time_shuffle"`).

### Kuramoto synchrony and metastability (`kuramoto_metastability`)

`kuramoto_metastability(data, *, fs=None, band_hz=None, input_type="signal", groups=None, filter_order=4, edge_trim_s=0.0, null_method, n_surrogates, rng=42, signal_class=...)` computes the complex Kuramoto order parameter across channels or oscillators ([Kuramoto, 1984](references.md#coherence-and-phase)), order-parameter magnitude and temporal metastability (`ddof=0`; [Cabral et al., 2011](references.md#coherence-and-phase)), and optional community metastability and chimera index when `groups` defines at least two multi-channel communities ([Shanahan, 2010](references.md#coherence-and-phase)). It returns a `KuramotoMetastabilityResult` with uncorrected Phipson-Smyth surrogate p-values (`"circular_shift"`, `"trial_shuffle"`, or `"phase_randomization"`). Instantaneous phase coherence is sensitive to zero-lag volume conduction; prefer bipolar or CSD referencing and pair with lag-specific measures.

## References

The methods on this page are cited in [References](references.md).
