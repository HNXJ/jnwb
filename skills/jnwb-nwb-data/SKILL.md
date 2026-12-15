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

- Per-file discovery, events, clocks, and `units_table`: [`references/per_file_discovery_and_events.md`](references/per_file_discovery_and_events.md)
- Repository path roots: [`references/repository_path_roots.md`](references/repository_path_roots.md)
- Addressing, metadata, gaze/edge timing, and `units_table`: [`references/addressing_and_metadata.md`](references/addressing_and_metadata.md)
- Contiguous read-only HDF5 dataset view (`np.memmap` fast path): `jnwb.open_hdf5_array`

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
