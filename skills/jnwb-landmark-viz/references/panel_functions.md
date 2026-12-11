### Panel functions
Each takes `canvas`, `row`, and `col` first; required arguments are listed, and the signature carries the rest.
- `jnwb.vis.laminar.plot_spectrolaminar_map(canvas, row, col, rel_power, freqs, depths, *, depth_unit, axis_order=None)`: relative power by frequency and depth.
- `jnwb.vis.laminar.plot_opposing_gradients(canvas, row, col, gamma_power, alphabeta_power, depths, *, depth_unit)`: gamma and alpha-beta profiles against depth.
- `jnwb.vis.laminar.plot_csd(canvas, row, col, csd_matrix, time_ms, depths, *, value_unit, depth_unit)`: current source density.
- `jnwb.vis.spiking.plot_multi_condition_raster_psth(canvas, row_raster, col_raster, row_psth, col_psth, st, onsets)`: one raster and one PSTH panel over conditions.
- `jnwb.vis.spiking.plot_sorted_heatmap(canvas, row, col, rate_matrix, time_ms, *, value_unit)`: sorted population responses.
- `jnwb.vis.state_space.plot_decoding_timecourse(canvas, row, col, time_ms, accuracy)`: decoding accuracy over time.
- `jnwb.vis.state_space.plot_rsm_heatmap(canvas, row, col, rsm_matrix, condition_labels)`: representational dissimilarity matrix (RDM).
- `jnwb.vis.spectral.plot_spectral_modulation_matrix(canvas, row, col, delta_db_matrix, areas, bands)`: ΔdB by area and band.
- `jnwb.vis.rf.plot_rf_map(canvas, row, col, result, *, mode="auto", show_fit=True, n_sigma=2.0, stimulus_pos=None)`: spatial receptive-field map with fitted Gaussian ellipses.
- `jnwb.vis.spectral.plot_granger_spectra(canvas, row, col, freqs, gc_ff, gc_fb)`: directed spectra.
- `jnwb.vis.hierarchy.plot_hierarchy_regression(canvas, row, col, hierarchy_ranks, values, ci_low, ci_high, area_labels, *, y_label)`: values against hierarchy rank.
- `jnwb.vis.wavemap.plot_wavemap(result, waveforms, *, layout, height_mm)`: two-panel canvas with `jnwb.wavemap` embedding by cluster beside each cluster's mean normalized waveform.
- `jnwb.vis.sidecar.serialize_argument_sidecar(output_path, argument_data)`: writes the argument sidecar for a figure built without `save_and_seal`.

### Rendering and export
The canvas holds one `plotly.graph_objects.Figure` and places each panel at explicit paper-domain axes. The raster in `plot_multi_condition_raster_psth` uses `go.Scattergl`; no panel draws a continuous LFP trace. `save_and_seal` writes SVG with editable `<text>` (via `kaleido`), PNG at `png_dpi`, interactive HTML (CDN plotly.js), and `_argument.json`.

### Layout
Panels occupy disjoint paper-domain rectangles. `add_panel_tags` and `get_colorbar_config` place tags and colorbars at pixel offsets (`offset_x_px`, `offset_y_px`).
