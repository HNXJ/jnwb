### Filtering and referencing
- `jnwb.bandpass_filter(data, fs, low_cut_hz, high_cut_hz)`: Zero-phase Butterworth bandpass.
- `jnwb.causal_band_envelope(x, fs, band_hz, *, smooth_ms, axis=-1, order=4)`: Causal Butterworth bandpass, rectified amplitude, and causal moving-average smoother; returns `(envelope, group_delay_ms)`.
- `jnwb.notch_filter(data, fs, freq_hz=60.0, q=30.0)`: IIR notch for line noise.
- `jnwb.bipolar_reference(channel_data, channel_order=None, *, bad_channel_mask=None)`: Local differential referencing for spatial artifact reduction; masks pairs touching `bad_channel_mask` to `NaN`.
- `jnwb.laplacian_reference(channel_data, channel_order=None, *, bad_channel_mask=None)`: 1-D nearest-neighbor Laplacian along the probe's depth order; masks affected stencils to `NaN` when `bad_channel_mask` is given. Pass `channel_order` unless the array is already in depth order, or the reference is spatially meaningless.
- `jnwb.common_average_reference(channel_data, *, bad_channel_mask=None, mask_bad_output=True)` and `jnwb.common_median_reference(channel_data, *, bad_channel_mask=None, mask_bad_output=True)`: Common average and common median referencing excluding `bad_channel_mask` from the reference estimate.
