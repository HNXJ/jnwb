---
name: jnwb-mne
description: MNE-Python interoperability, bidirectional NWB conversion, and direct spectral, TFR, connectivity, laminar, and artifact wrappers.
---

# `jnwb-mne` — MNE-Python Interoperability

## 1. Trigger
Inspecting MNE `BaseRaw`, `BaseEpochs`, or `Evoked` objects, converting between NWB and MNE, or running `jnwb` operations directly on MNE objects (`mne` extra).

## 2. Routing

- `jnwb.mne.inspect(obj)`: Inspect MNE metadata without preloading bulk arrays.
- `jnwb.mne.get_data(obj, picks=None, start_s=None, stop_s=None, unit='V', exclude_bads=True, allow_unapplied_projs=False)`: Extract bounded, unit-scaled signals from MNE.
- `jnwb.mne.events(raw, stim_channel=None, regexp=None, event_id=None)`: Extract annotations or stim-channel events from `BaseRaw`.
- `jnwb.mne.epoch(raw, events_or_onsets, tmin_s=..., tmax_s=..., picks=None, baseline_s=None, event_id=None, reject=None, metadata=None, preload=True, allow_unapplied_projs=False)`: Slice `BaseRaw` into `mne.Epochs` around events or onsets.
- `jnwb.mne.from_nwb(path_or_nwb, name=None, kind='raw', picks=None, preload=False, table=None, tmin_s=None, tmax_s=None, code_column=None, codes=None, coord_units=None)`: Load NWB `ElectricalSeries` as lazy `BaseRaw`, `BaseEpochs`, or `Evoked`.
- `jnwb.mne.to_nwb(obj, dst=..., session_description=..., identifier=..., session_start_time=None, channels=None, picks=None, series_name='raw', container='acquisition', events=None, event_id=None, events_table='trials', overwrite=False, verify=True, allow_unapplied_projs=False, chunk_samples=16384)`: Convert `BaseRaw`, `BaseEpochs`, or `Evoked` to NWB.
- `jnwb.mne.to_mne_tfr(tfr, info, kind='power', times=None, freqs=None, events=None, event_id=None, comment=None, method='morlet')`: Convert `ComplexTFR` or `TFRAccumulator` to MNE `AverageTFRArray` or `EpochsTFRArray`.
- `jnwb.mne.from_mne_tfr(mne_tfr, picks=None, exclude_bads=True, allow_real_power=False)`: Convert MNE `BaseTFR` to `jnwb.ComplexTFR`.
- `jnwb.mne.compute_psd(obj, estimator='welch', picks=None, start_s=None, stop_s=None, unit='V', exclude_bads=True, allow_unapplied_projs=False)`: Compute Welch or multitaper PSD on MNE data.
- `jnwb.mne.compute_tfr(obj, freqs=..., picks=None, start_s=None, stop_s=None, unit='V', n_cycles=7.0, streaming=False, chunk_samples=16384, exclude_bads=True, allow_unapplied_projs=False)`: Compute Morlet TFR or streaming epoch accumulation on MNE data.
- `jnwb.mne.connectivity(obj, method=..., picks_a=..., picks_b=..., start_s=None, stop_s=None, unit='V', exclude_bads=True, allow_unapplied_projs=False)`: Compute coupling or directed connectivity between MNE channel picks.
- `jnwb.mne.laminar(obj, method=..., geometry=None, pitch_um=None, picks=None, start_s=None, stop_s=None, unit='V', exclude_bads=False, allow_unapplied_projs=False)`: Compute laminar crossover, CSD, or curation on MNE data.
- `jnwb.mne.geometry_from_mne(obj, picks=None, units='m', exclude_bads=False, strict_linear=True)`: Build a `ProbeGeometry` in micrometers from MNE 3D coordinates.
- `jnwb.mne.detect_artifacts(obj, scope='channels', picks=None, start_s=None, stop_s=None, unit='V', exclude_bads=False, allow_unapplied_projs=False)`: Detect bad channels or consensus bad trials on MNE data.
- `jnwb.mne.filter(obj, low_cut_hz=None, high_cut_hz=None, notch_hz=None, picks=None, start_s=None, stop_s=None, unit='V', exclude_bads=False, allow_unapplied_projs=False)`: Apply bandpass and/or notch filtering to MNE data.
- `jnwb.mne.rereference(obj, method='car', picks=None, start_s=None, stop_s=None, unit='V', exclude_bads=False, allow_unapplied_projs=False)`: Re-reference MNE signals via CAR, bipolar, or Laplacian.
- `jnwb.mne.decode(obj, labels=None, n_splits=5, mode='time_resolved', picks=None, start_s=None, stop_s=None, unit='V', exclude_bads=True, allow_unapplied_projs=False, rng=42)`: Decode trial labels from MNE `BaseEpochs` via linear SVM.
- `jnwb.mne.jrsa(obj_a, obj_b=None, picks_a=None, picks_b=None, start_s=None, stop_s=None, unit='V', exclude_bads=True, allow_unapplied_projs=False)`: Run `jnwb.jrsa` on one or two MNE objects.
- `jnwb.mne.compare(obj_a, obj_b, method='cluster', picks=None, start_s=None, stop_s=None, unit='V', exclude_bads=True, allow_unapplied_projs=False)`: Compare two MNE objects via cluster permutation or confirmatory tests.

## 3. Invariants & Safeguards
1. **Sample-time parity**: `to_nwb` preserves `raw.first_samp` as `starting_time_s = raw.first_samp / fs_hz`; `from_nwb` restores `first_samp` from `starting_time`.
2. **Unapplied projectors refused**: `get_data`, `epoch`, `to_nwb`, and all analysis wrappers refuse inactive SSP projectors unless `allow_unapplied_projs=True`.
3. **SI Volts and channel types**: non-volt channels (`stim`, `mag`, `grad`) are refused with `UndeclaredUnitError` unless `picks` narrows to voltage channels.
4. **Spikes never pooled**: `from_nwb` reads continuous `ElectricalSeries` only and never reads or pools `units` spike tables.
5. **Explicit laminar geometry**: `jnwb.mne.laminar` for `zflip`, `csd`, and `curate` refuses missing `geometry` or `pitch_um` instead of guessing spacing.

## 4. Minimal workflow
```python
# Input: stochastic synthetic.
import datetime
import pathlib
import tempfile
import mne
import numpy as np
import jnwb

fs = 500.0
info = mne.create_info(["ch0", "ch1"], sfreq=fs, ch_types="seeg")
info.set_meas_date(datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc))
raw = mne.io.RawArray(np.random.default_rng(0).normal(scale=1e-4, size=(2, 1000)), info)
with tempfile.TemporaryDirectory() as tmpdir:
    dst = pathlib.Path(tmpdir) / "mne_demo.nwb"
    report = jnwb.mne.to_nwb(
        raw,
        dst=dst,
        channels=[{"name": "ch0", "location": "V1"}, {"name": "ch1", "location": "V1"}],
        session_description="synthetic mne demo",
        identifier="mne-demo-01",
    )
    assert report.ok
    freqs, psd = jnwb.mne.compute_psd(raw)
    assert psd.shape == (2, freqs.size)
```

## 5. Verification
Check `report.ok`, confirm `insp = jnwb.mne.inspect(raw)` matches `first_samp`, `sfreq_hz`, and `ch_names`, and check `np.allclose` against NWB-extracted arrays when round-tripping.

## 6. Documentation
- [`docs/mne.md`](../../docs/mne.md): MNE-Python interoperability guide, conversion, and safeguards.
- [`examples/tutorials/03_mne_interop.py`](../../examples/tutorials/03_mne_interop.py): executable synthetic MNE-NWB tutorial.
- [`docs/api.md`](../../docs/api.md): public module summary and exports.
- [`docs/architecture.md`](../../docs/architecture.md): module map and optional extras.
- [`docs/errors.md`](../../docs/errors.md): unit and layout refusals.
