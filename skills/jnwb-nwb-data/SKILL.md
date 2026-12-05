---
name: jnwb-nwb-data
description: NWB inspection, event/onset extraction, path addressing, anatomical mapping,
  and metadata census.
---

# `jnwb-nwb-data` — NWB Data, Addressing & Metadata

## 1. Trigger
Inspecting NWB files, extracting event onsets, resolving paths, mapping electrode channels to
areas/layers, or running metadata censuses.

## 2. Routing

The "Per-file discovery and events" routing rows live in [`references/per_file_discovery_and_events.md`](references/per_file_discovery_and_events.md).

The "Repository path roots" routing rows live in [`references/repository_path_roots.md`](references/repository_path_roots.md).

The "Addressing and metadata" routing rows live in [`references/addressing_and_metadata.md`](references/addressing_and_metadata.md).

- Timestamps labelled seconds holding acquisition ticks go to `jnwb.derive_tick_clock(tick_segments, spike_times)` (`TickClock`; `seconds(ticks)` maps ticks to session seconds; offset at first spike).
- A stream that may have been held from a lower rate goes to `jnwb.effective_rate(data, fs)` (`EffectiveRate`: `repeat_fraction`, `repeat_runs`, `power_above_quarter`, `held` against fixed 0.25).
- Gaze onsets of departure from a baseline go to `jnwb.gaze_departure_onsets(gaze, fs, trial_starts, *, baseline_window_s, reference_trials, envelope_percentile=99.5, hold_s=0.025, walkback_fraction=0.5)`: one onset in seconds per trial (NaN if none); `baseline_window_s` is `(start_s, stop_s)` relative to trial start.
- Rising and falling edges of a `TimeSeries` nearest each event go to `jnwb.edges_near_events(path_or_nwb, series_path, events, *, threshold, window_s)`: a DataFrame with one row per event; `window_s` is `(before_s, after_s)`.
- One row per unit with identity, probe, peak channel, area, depth class, nullable `electrode_row`, and `waveform_*` columns goes to `jnwb.units_table(nwb, *, channel_col=None, depth_unit=None, threshold=None, threshold_unit=None, depth_axis=None, shallow_end=None)`: accepts a path or open `NWBFile`, returns `(units, columns)`, raises `ValueError` if no units table exists.

## 3. Invariants & Safeguards
1. **Discovery before selection:** call `inspect` to see interval table names and code columns;
   pass `table=` explicitly when more than one task-like table exists.
2. **Addressing:** `map_peak_channel_to_area` reads only anatomical columns and returns `None`
   when the table has none. It does **not** fall back to `group_name`, the probe/shank label,
   which would report a label such as `'probeA'` as the brain area, indistinguishable from a
   real one.

## 4. Minimal Workflow
```python
# Input: self-contained synthetic NWB file.
import datetime
import pathlib
import tempfile
import numpy as np
import pynwb
import jnwb

with tempfile.TemporaryDirectory() as tmpdir:
    path = pathlib.Path(tmpdir) / "session.nwb"
    nwbfile = pynwb.NWBFile(
        session_description="synthetic",
        identifier="synth-01",
        session_start_time=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
    )
    trials = nwbfile.create_time_intervals("test_synth_task", description="synthetic trials")
    trials.add_column(name="codes", description="trial code")
    trials.add_interval(start_time=0.5, stop_time=1.0, codes="test-synth-1")
    nwbfile.add_unit(spike_times=np.array([0.1, 0.4, 0.8]))
    nwbfile.add_acquisition(
        pynwb.TimeSeries(name="probe_0_lfp", data=np.zeros((2000, 2)), unit="V", rate=1000.0)
    )
    with pynwb.NWBHDF5IO(path, "w") as io:
        io.write(nwbfile)

    info = jnwb.inspect(path)
    table = info["interval_tables"][0]["name"]
    onsets = jnwb.event_onsets(path, table=table, codes=["test-synth-1"], code_column="codes")
    spikes = jnwb.unit_spike_times(path, unit_index=0)
    lfp, fs_hz = jnwb.acquisition_channel(path, name="probe_0_lfp", channel=0)
```

## 5. Verification
- Round-trip check: `info["units"]["n_rows"] == 1` and `len(onsets) == 1`.
- Signal check: `fs_hz == 1000.0` and `lfp.ndim == 1`.

## 6. Documentation
- [Tutorial: Your Own File](../../docs/tutorials/00_your_own_file.md)
- [Tutorial: End-to-End Analysis](../../docs/tutorials/01_end_to_end_analysis.md)
- [`docs/reading_nwb.md`](../../docs/reading_nwb.md)
- [`docs/02_paths_addressing_metadata.md`](../../docs/02_paths_addressing_metadata.md)
