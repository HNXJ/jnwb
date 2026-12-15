---
name: jnwb-landmark-viz
description: Multi-panel Plotly publication figures through jnwb.vis, with SVG, PNG and HTML
  export and an argument sidecar. Needs the vis extra.
---

# `jnwb-landmark-viz` — Plotly Publication Figures (`jnwb.vis`)

## 1. Trigger
Multi-panel publication figures in Plotly: spectrolaminar maps, laminar gradients and CSD, multi-condition rasters and PSTHs, sorted population heatmaps, decoding timecourses, RSM heatmaps, spectral modulation, Granger spectra, and hierarchy regressions. Figures export as SVG, PNG and HTML with an argument sidecar (`_argument.json`), and need the optional `vis` extra.

## 2. Routing

Panel signatures, rendering, and layout details live in [`references/panel_functions.md`](references/panel_functions.md).

| Figure | `jnwb.vis` module |
|---|---|
| Canvas, panel layout, export and sidecar | `canvas` (`PlotlyPublicationCanvas`, `save_and_seal`), `sidecar` |
| Spectrolaminar map, opposing laminar gradients, CSD | `laminar` |
| Multi-condition raster/PSTH, sorted population heatmap | `spiking` |
| Decoding timecourse, RSM heatmap | `state_space` |
| Spectral modulation matrix, Granger spectra | `spectral` |
| Hierarchy regression | `hierarchy` |
| WaveMAP embedding and cluster means | `wavemap` |
| Spatial receptive-field maps and Gaussian contours | `rf` |
| Publication theme and axis configuration | `theme` |

## 3. Invariants & Safeguards
- **Confidence intervals & error bars**: summary curves carry translucent `fill='tonexty'` CIs; categorical points/prevalences use `error_y` with Clopper-Pearson intervals.
- **Units**: declare axis units (`Time (ms)`, `Depth (μm)`, `Frequency (Hz)`, `Firing Rate (spikes/s)`, `Spectral Modulation (ΔdB)`); pass required `depth_unit` (`'mm'`, `'um'`, `'relative'`), `value_unit`, and `y_label`. `plot_spectrolaminar_map` requires `[0, 1]` fractions (`relative_power` is a ratio, not `[0, 1]`).
- **Markers & baselines**: No depth is drawn unless the caller passes one (pass recording-computed crossover depths explicitly); draw decoder chance lines at `majority_baseline` / `majority_baseline_accuracy` (`chance_level`), not $1/K$.
- **Significance**: mark Benjamini-Hochberg FDR ($q_{\text{BH}} \le 0.05$) and cluster permutation bars.

## 4. Minimal Workflow

```python
# Input: deterministic array.
import numpy as np
import jnwb.vis as jviz

channel_depths_mm = np.linspace(0.0, 3.1, 32)
gamma_profile = np.linspace(0.2, 0.8, 32)
alphabeta_profile = gamma_profile[::-1]
gamma_ci = np.column_stack([gamma_profile - 0.05, gamma_profile + 0.05])
alphabeta_ci = np.column_stack([alphabeta_profile - 0.05, alphabeta_profile + 0.05])
rel_power_matrix = np.outer(np.linspace(1.0, 0.5, 150), gamma_profile)
crossover_depth = channel_depths_mm[np.argmin(np.abs(gamma_profile - alphabeta_profile))]

canvas = jviz.PlotlyPublicationCanvas(
    layout="2col", height_mm=140, rows=1, cols=2, col_width_ratios=[1.2, 1.0], tags=[["A", "B"]]
)
jviz.laminar.plot_spectrolaminar_map(
    canvas=canvas, row=0, col=0, rel_power=rel_power_matrix,
    freqs=np.arange(1, 151), depths=channel_depths_mm,
    crossover_depth=crossover_depth, cmap="Magma", depth_unit="mm",
)
jviz.laminar.plot_opposing_gradients(
    canvas=canvas, row=0, col=1, gamma_power=gamma_profile, alphabeta_power=alphabeta_profile,
    depths=channel_depths_mm, crossover_depth=crossover_depth,
    ci_gamma=gamma_ci, ci_alphabeta=alphabeta_ci, depth_unit="mm",
)
canvas.save_and_seal(
    output_dir="outputs/figures",
    basename="fig_spectrolaminar",
    argument_object={
        "QUESTION": "<question>", "DATA": "<dataset>", "ESTIMAND": "<estimand>",
        "INFERENCE UNIT": "<unit>", "RESULT": "<result>", "LICENSED CLAIM": "<claim>",
        "BARRED CLAIM": "<barred>", "SOURCE ARTIFACTS": ["<artifact>"]
    }
)
```

## 5. Verification
- `save_and_seal` writes `.svg` (with `<text>` elements), `.png`, `.html`, and `_argument.json`.
- Inspect the PNG at `layout` width for overlapping labels or clipped text.
- Every summary curve has a confidence interval.

## 6. Documentation
- [`docs/vis.md`](../../docs/vis.md)
