---
name: jnwb-mne
description: MNE-Python interoperability, bidirectional NWB conversion, and direct spectral, TFR, connectivity, laminar, and artifact wrappers.
---

# `jnwb-mne` — MNE-Python Interoperability

## 1. Trigger
Inspecting MNE `BaseRaw`, `BaseEpochs`, or `Evoked` objects, converting between NWB and MNE, or running `jnwb` operations directly on MNE objects (`mne` extra).

## 2. Routing

Full parameter signatures live in [`references/mne_api.md`](references/mne_api.md).

| Capability | `jnwb.mne` operations |
|---|---|
| Inspection, extraction & epoching | `inspect`, `get_data`, `events`, `epoch` |
| Bidirectional NWB & TFR conversion | `from_nwb`, `to_nwb`, `to_mne_tfr`, `from_mne_tfr` |
| Spectral, TFR, PAC & connectivity | `compute_psd`, `compute_tfr`, `connectivity`, `phase_amplitude_coupling`, `comodulogram`, `stratify_trials_by_power` |
| Laminar, geometry & preprocessing | `laminar`, `geometry_from_mne`, `detect_artifacts`, `filter`, `rereference` |
| Population & statistical tests | `decode`, `jrsa`, `compare` |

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
