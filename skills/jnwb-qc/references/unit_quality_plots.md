### Unit-quality plots

- `jnwb.visual_qc`: Submodule of unit-quality plots: waveforms, quality distributions, noise against signal, and quality compared across sessions (import `jnwb.visual_qc`).
- `jnwb.visual_qc.plot_unit_waveforms(unit_ids, waveforms_dict, max_units_per_page=12, figsize=(16, 10), *, channels=None, voltage_unit="μV")`: Paginated unit waveform figures (`List[Figure]`); requires explicit `voltage_unit` matching the waveforms.
- `jnwb.visual_qc.plot_unit_quality_distribution(units_df, session_ids=None, figsize=(14, 8), *, snr_threshold=1.0, quality_threshold=1.0, duration_unit="μs", rng=42)`: Multi-panel distribution of SNR, firing rate, waveform duration, and quality tiers.
- `jnwb.visual_qc.plot_noise_vs_signal(units_df, figsize=(12, 8), *, duration_unit="μs")`: Scatter/density plots comparing SNR, waveform duration, amplitude, and firing rate.
- `jnwb.visual_qc.compare_session_quality(sessions_comparison_df, figsize=(14, 6), *, snr_good=1.0, snr_fair=0.5, rate_good=50, rate_fair=25, rate_threshold=1.0)`: Cross-session unit-quality comparison figure.
