---
name: jnwb-nwb-io
description: NWB writing, transformation, repair, integrity checks, validation, compression,
  and fingerprinting.
---

# `jnwb-nwb-io` — NWB Writing, Repair & Validation

## 1. Trigger
Writing, transforming, repairing, checking integrity, validating, compressing, or fingerprinting NWB files.

## 2. Routing

Detailed parameter contracts live in [`references/io_and_validation.md`](references/io_and_validation.md).

- Write a caller-built `NWBFile` to `dst` and verify: `jnwb.write_nwb`
- Convert a 2-D ecephys array, channel table, and optional events to NWB: `jnwb.devour.from_arrays`
- Convert a duck-typed simulation view or trial collection to NWB: `jnwb.jaxfne.write_simulation_view_nwb`
- Read back a simulation-view NWB file as an immutable `SimulationView`: `jnwb.jaxfne.read_simulation_view_nwb`
- Extract empirical raster/LFP targets and score simulation views: `jnwb.jaxfne.extract_raster_target`, `jnwb.jaxfne.score_raster_fit`, `jnwb.jaxfne.extract_lfp_target`, `jnwb.jaxfne.score_lfp_fit`
- Run duck-typed multi-`alpha` AGSDR fitting for raster, LFP, or multimodal targets: `jnwb.jaxfne.make_jaxfne_simulator`, `jnwb.jaxfne.agsdr_optimize`, `jnwb.jaxfne.fit_raster_agsdr`, `jnwb.jaxfne.fit_lfp_agsdr`, `jnwb.jaxfne.fit_multimodal_agsdr`
- Convert one or more MATLAB `.mat` files (v5/v7 or HDF5 v7.3) to NWB: `jnwb.devour.from_mat`
- Convert an MNE `BaseRaw` recording to NWB: `jnwb.devour.from_mne`
- Copy `src` to `dst` with `keep`/`drop`/`cast`/`compression`: `jnwb.transform_nwb`
- Persist read-path structural repairs to a copy: `jnwb.repair_nwb`
- Scale a continuous series and `offset` to `to_unit`: `jnwb.normalize_series_unit`
- Re-read and verify a written NWB file (optionally against `against`): `jnwb.verify_nwb`
- Check `<column>_index` integrity (monotonic, bounds, multi-probe offset): `jnwb.check_ragged_indices`
- Repair a detected ragged-index defect in dry-run or copy/backup mode: `jnwb.repair_ragged_index`
- Check `waveform_mean` ownership against stored `amplitude`: `jnwb.check_waveform_blocks`
- Run six-layer NWB/DANDI validation: `jnwb.validate_nwb`
- Cast `select=` float datasets to fp32 and recompress `paths=`: `jnwb.compress_fp32`
- Streaming SHA-256 content fingerprint over HDF5 groups/attrs: `jnwb.nwb_fingerprint`

## 3. Invariants & Safeguards
1. **No silent overwrite:** `write_nwb`, `transform_nwb`, `repair_nwb`, `normalize_series_unit`, and `compress_fp32` refuse an existing `dst` unless `overwrite=True`.
2. **Irreversible cast:** `compress_fp32` casts `select=` datasets to float32 irreversibly; verify with `verify=True` before deleting sources.
3. **Repair preconditions:** `repair_nwb` and `repair_ragged_index` refuse when preconditions do not hold rather than writing a no-op copy.
4. **Simulator interop (`jaxfne >= 0.5.19`):** `make_jaxfne_simulator` keeps `Simulation.seed` and non-zero `runtime.seed` synchronized and resolves loaded `jaxfne.jnwb_view.to_jnwb` (passing `to_jnwb_fn=` explicitly if `jnwb_view` is not yet imported); `common_random_numbers=True` is exact on CPU, not guaranteed bit-identical on GPU.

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
    src = pathlib.Path(tmpdir) / "src.nwb"
    dst = pathlib.Path(tmpdir) / "out.nwb"
    nwbfile = pynwb.NWBFile(
        session_description="synthetic io",
        identifier="synth-io-01",
        session_start_time=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
    )
    nwbfile.add_acquisition(
        pynwb.TimeSeries(name="lfp", data=np.zeros((200, 2)), unit="V", rate=1000.0)
    )
    with pynwb.NWBHDF5IO(src, "w") as io:
        io.write(nwbfile)
    report = jnwb.transform_nwb(src, dst=dst, cast={"/acquisition/lfp/data": "float32"}, verify=True)
    fp = jnwb.nwb_fingerprint(dst)
```

## 5. Verification
- `report.ok` is `True` and `len(fp) == 64`.

## 6. Documentation
- [`docs/writing_nwb.md`](../../docs/writing_nwb.md)
- [`docs/repairing_nwb.md`](../../docs/repairing_nwb.md)
