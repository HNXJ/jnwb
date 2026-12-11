# Receptive Field Mapping

`jnwb.rf` maps 2D spatial and spatiotemporal receptive fields (RFs) from discrete stimulus presentations (`(x, y)` coordinates, with optional stimulus `sizes`), tests spatial selectivity against a trial-label permutation null, fits a rotated 2D elliptical Gaussian, and quantifies RF overlap or stimulus alignment.

All RF functions are dataset-agnostic: extract stimulus onsets and coordinates from your NWB interval table (via `jnwb.events` / `jnwb.event_onsets`) or MNE events in your analysis script, then pass the arrays to `jnwb.rf`.

## Operations

| Function | Input | Key outputs |
|---|---|---|
| `map_rf_grid` | Per-trial scalar `(n_trials,)` or spatiotemporal `(n_trials, n_lags)` responses with `(x, y)` coordinates | `RFMapResult` (spatial grid, optional `spatiotemporal_map`, Gaussian fit, ANOVA F, permutation `p_value`) |
| `map_rf_spikes` | Single unit or multi-unit `SpikeTrainsCSR` + `onsets_s`, `(x, y)`, explicit `response_window_s` / `baseline_window_s` | `RFMapResult` (or `list[RFMapResult]`) in `spikes/s` |
| `map_rf_continuous` | Continuous 1D `(n_times,)` or 2D `(n_channels, n_times)` LFP/MUAe + `fs`, `onsets_s`, `(x, y)` | Per-channel `list[RFMapResult]` or `grand_average=True` |
| `fit_rf_gaussian_2d` | 2D map `(n_y, n_x)` or scattered `(x, y, z)` values | `center`, `sigma`, `angle_rad`, `amplitude`, `offset`, `r2`, `fitted_map`, `converged` |
| `rf_overlap` | Two `RFMapResult`s (or one `RFMapResult` and a `(x, y)` stimulus point) | `bhattacharyya_coefficient`, `mahalanobis_distance`, `euclidean_distance`, `within_n_sigma` |
| `jnwb.vis.plot_rf_map` | `RFMapResult` on a `PlotlyPublicationCanvas` | Heatmap or bubble plot with $1\sigma$/$n\sigma$ fitted ellipses and optional stimulus marker |

## Example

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
    rng=rng,
)
print(f"center={rf.center}, sigma={rf.sigma}, r2={rf.r2:.3f}, p={rf.p_value:.4f}")
```

## Visualization

With `pip install "jnwb[vis]"`:

```python
from jnwb import vis

canvas = vis.PlotlyPublicationCanvas(rows=1, cols=1)
vis.plot_rf_map(canvas, 0, 0, rf, stimulus_pos=(1.5, -0.5), title="Spatial RF")
```
