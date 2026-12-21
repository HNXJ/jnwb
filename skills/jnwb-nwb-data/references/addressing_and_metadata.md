### Addressing and metadata

- `jnwb.map_peak_channel_to_area(peak_channel_id, electrodes_df)`
- `jnwb.classify_layer_from_depth(peak_channel_id, electrodes_df)`
- `jnwb.probe_geometry(electrodes_table, *, probe_name=None, units="um", nominal_pitch=None, pitch_tolerance=0.1, strict_linear=False)`
- `jnwb.get_all_units_metadata(nwb_paths, filter_quality=False, allow_missing=None)`: also takes an open `NWBFile` (used as is, never closed here); `allow_missing=("session_description",)` opens files that lack it, and the waivers used are recorded in the frame's `attrs["jnwb_waived_requirements"]` keyed by input name.
- `jnwb.electrode_inventory(nwb_paths)`
- `jnwb.unit_census_report(units_df, group_by=None)`: Census of units; `group_by=None` groups by `session_id`, `area` and `depth_class`, does not read a `layer` column, and emits `UserWarning` when the frame has `layer` but no `depth_class` (which `enrich_units_dataframe` supplies). It aggregates `firing_rate`, `waveform_duration` and `snr` and counts `unit_id` (or `cluster_id`), so it takes a frame as `get_all_units_metadata` builds it; a frame without those columns raises `KeyError`.
- `jnwb.filter_by_criteria(df, criteria, *, unknown="ignore")`: Applies a criteria dict to any table. `unknown="ignore"` silently drops a criterion naming a column that is not there. Pass `unknown="raise"` when a typo must not widen the selection.
- Timestamps labeled seconds holding acquisition ticks go to `jnwb.derive_tick_clock(tick_segments, spike_times)` (`TickClock`; `seconds(ticks)` maps ticks to session seconds; offset at first spike).
- A stream that may have been held from a lower rate goes to `jnwb.effective_rate(data, fs)` (`EffectiveRate`: `repeat_fraction`, `repeat_runs`, `power_above_quarter`, `held` against fixed 0.25).
- Gaze onsets of departure from a baseline go to `jnwb.gaze_departure_onsets(gaze, fs, trial_starts, *, baseline_window_s, reference_trials, envelope_percentile=99.5, hold_s=0.025, walkback_fraction=0.5)`: one onset in seconds per trial (NaN if none); `baseline_window_s` is `(start_s, stop_s)` relative to trial start.
- Rising and falling edges of a `TimeSeries` nearest each event go to `jnwb.edges_near_events(path_or_nwb, series_path, events, *, threshold, window_s, include_state=False)`: a DataFrame with one row per event; `window_s` is `(before_s, after_s)`. Pass `include_state=True` to add analog line-level and mixed-polarity ambiguity diagnostics (`event_value`, `event_is_high`, `first_post_edge`, `polarity_ambiguous`).
- One row per unit with identity, probe, peak channel, area, depth class, nullable `electrode_row`, and `waveform_*` columns goes to `jnwb.units_table(nwb, *, channel_col=None, depth_unit=None, threshold=None, threshold_unit=None, depth_axis=None, shallow_end=None)`: accepts a path or open `NWBFile`, returns `(units, columns)`, raises `ValueError` if no units table exists.

Auditing a session's unit and electrode tables, and unit quality (measures, classes, tiers, SNR), are routed by `jnwb-qc`.
