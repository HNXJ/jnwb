# Receptive Field Mapping

`jnwb.rf` maps 2D spatial and spatiotemporal receptive fields (RFs) from discrete stimulus presentations (`(x, y)` coordinates, with optional stimulus `sizes`), tests spatial selectivity against a trial-label permutation null, fits a rotated 2D elliptical Gaussian with Gauss-Newton standard errors, and quantifies RF overlap or stimulus alignment.

All RF functions are dataset-agnostic: read stimulus onsets and `(x, y)` coordinates from your NWB interval table (e.g., `nwb.trials.to_dataframe()`) together with `jnwb.SpikeTrainsCSR.from_nwb(nwb)` or `jnwb.acquisition_channel(...)`, or from MNE events, then pass the arrays to `jnwb.rf`.

![Spatial RF map and fitted 2D Gaussian](assets/figures/fig38_rf_map.png#only-light)
![Spatial RF map and fitted 2D Gaussian](assets/figures/fig38_rf_map.dark.png#only-dark)

*Synthetic data: 2D spatial receptive-field map with fitted 1σ (dotted) and 2σ (solid) elliptical Gaussian contours (A) and fitted 2D Gaussian surface (B).*

## 1. Operations

| Function | Input | Key outputs |
|---|---|---|
| `map_rf_grid` | Per-trial scalar `(n_trials,)` or spatiotemporal `(n_trials, n_lags)` responses with `(x, y)` coordinates | `RFMapResult` (spatial grid, optional `spatiotemporal_map`, max-T `lag_p_values`, Gaussian fit + SEs, permutation `p_value`) |
| `map_rf_spikes` | Single unit or multi-unit `SpikeTrainsCSR` + `onsets_s`, `(x, y)`, non-overlapping `response_window_s` / `baseline_window_s` | `RFMapResult` (or `list[RFMapResult]` with BH/BY `q_value`) in `spikes/s` |
| `map_rf_continuous` | Continuous 1D `(n_times,)` or 2D `(n_channels, n_times)` LFP/MUAe + `fs`, `onsets_s`, `(x, y)`, `start_s` | Per-channel `list[RFMapResult]` (with BH/BY `q_value`) or `grand_average=True` |
| `fit_rf_gaussian_2d` | 2D map `(n_y, n_x)` or scattered `(x, y, z)` values (`>= 7` non-collinear points) | `center`, `sigma`, `angle_rad`, `amplitude`, `offset`, `r2`, `center_se`, `sigma_se`, `param_cov`, `bound_status`, `converged` |
| `rf_overlap` | Two converged `RFMapResult`s (or one `RFMapResult` and a `(x, y)` point) | `bhattacharyya_coefficient` (RF-RF) or `normalized_density` (point), `mahalanobis_distance`, `euclidean_distance`, `within_n_sigma` |
| `jnwb.vis.plot_rf_map` | `RFMapResult` on a `PlotlyPublicationCanvas` | Heatmap or bubble plot with $1\sigma$/$n\sigma$ fitted ellipses, `value_unit` colorbar, and optional `stimulus_pos` |

## 2. Mathematical & Statistical Contracts

- **Gaussian model:** $g(x, y) = \text{offset} + \text{amplitude} \cdot \exp\left(-\frac{1}{2}\left[(x'/\sigma_x)^2 + (y'/\sigma_y)^2\right]\right)$, canonicalized with $\sigma_x \ge \sigma_y$ and $\theta \in [0, \pi)$. Unconverged fits return `NaN` parameters and `converged=False`.
- **Uncertainty:** `fit_rf_gaussian_2d` computes the Gauss-Newton SVD covariance `param_cov` (`dof = n - 7`) and parameter standard errors (`center_se`, `sigma_se`, `angle_se`, `amplitude_se`, `offset_se`); `map_rf_*` also supports optional trial-level stratified bootstrap CIs (`n_bootstrap > 0`).
- **Scale-invariant ANOVA & 2D max-T:** Responses are standardized by $\sqrt{SS_{\text{tot}}}$ before permutation so Volt-scale ($10^{-9}\text{ V}^2$) LFP power behaves identically to firing rates. For 2D `(n_trials, n_lags)` inputs, lags are ranked by $\eta^2 = SS_{\text{between}}/SS_{\text{tot}}$ and evaluated under Westfall-Young max-T permutation across all lags simultaneously.
- **Multiple comparisons:** Multi-unit `map_rf_spikes` and multi-channel `map_rf_continuous` apply Benjamini-Hochberg FDR (`fdr_correction="bh"`) across units/channels by default, storing `q_value` alongside raw `p_value`.
- **Multi-size stimuli:** When `sizes` is supplied, spatial permutations are stratified by `size` so pure size tuning without spatial selectivity does not inflate spatial `p_value`.
- **Limitations:** `response_window_s` and `baseline_window_s` must not overlap; non-linear continuous summaries (`rms`, `abs_mean`, `power`) are sensitive to DC offsets unless high-pass filtered; single-presentation grids (`n_trials == n_cond`) have `df_within == 0` and yield `p_value = nan`.

## 3. Example

```python
import numpy as np
import jnwb

rng = np.random.default_rng(7)
gx = np.linspace(-4.0, 4.0, 9)
gy = np.linspace(-4.0, 4.0, 9)
xx, yy = np.meshgrid(gx, gy)
x = np.repeat(xx.ravel(), 5)
y = np.repeat(yy.ravel(), 5)

# Synthetic planted 2D Gaussian RF centered at (1.0, -1.0) deg
signal = 5.0 + 25.0 * np.exp(-0.5 * (((x - 1.0) / 1.5) ** 2 + ((y + 1.0) / 1.0) ** 2))
responses = signal + rng.normal(0.0, 2.0, size=x.size)

rf = jnwb.map_rf_grid(
    responses,
    x,
    y,
    coord_unit="deg",
    signal_class="spikes",
    n_permutations=200,
    baseline=None,
    rng=7,
)
print(f"center={rf.center}, se={rf.center_se}, r2={rf.r2:.3f}, p={rf.p_value:.4f}")
```

See [examples/tutorials/04_rf_mapping.py](https://github.com/HNXJ/jnwb/blob/main/examples/tutorials/04_rf_mapping.py) for the complete NWB `trials` + `SpikeTrainsCSR.from_nwb` workflow.

## 4. Visualization

With `pip install "jnwb[vis]"`:

```python
from jnwb import vis

canvas = vis.PlotlyPublicationCanvas(rows=1, cols=1)
vis.plot_rf_map(canvas, 0, 0, rf, stimulus_pos=(1.5, -0.5), title="Spatial RF")
```
