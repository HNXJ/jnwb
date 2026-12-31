# MNE-Python Interoperability

The `jnwb.mne` namespace connects MNE-Python (`BaseRaw`, `BaseEpochs`, `Evoked`) to `jnwb` without duplicating the underlying algorithms. It requires the optional `mne` extra:

```bash
pip install "jnwb[mne]"
```

If `mne` is absent, `import jnwb` succeeds and accessing `jnwb.mne` raises `ImportError`. See the [MNE Interoperability tutorial](tutorials/03_mne_interop.md) for a runnable script.

## 1. Inspection, Events & Extraction (`jnwb.mne`)

The entry points below read metadata, events, and bounded voltage arrays from MNE objects without preloading bulk data during inspection.

| Operation | Signature | Role |
|---|---|---|
| `inspect` | `(obj)` | Return metadata (`kind`, `sfreq_hz`, `first_samp`, `ch_names`, `bads`, `has_unapplied_projs`, `n_times`) without preloading |
| `events` | `(raw, stim_channel=None, regexp=None, event_id=None)` | Extract annotations or stim-channel events from `BaseRaw` |
| `epoch` | `(raw, events_or_onsets, tmin_s=..., tmax_s=..., picks=None, baseline_s=None, event_id=None, reject=None, metadata=None, preload=True, allow_unapplied_projs=False)` | Slice `BaseRaw` into `mne.Epochs` |
| `get_data` | `(obj, picks=None, start_s=None, stop_s=None, unit='V', exclude_bads=True, allow_unapplied_projs=False)` | Return bounded, unit-scaled arrays (`'V'`, `'mV'`, or `'uV'`) |

## 2. Bidirectional NWB Conversion (`jnwb.mne`)

`from_nwb` and `to_nwb` convert continuous `ElectricalSeries` and epochs between NWB 2.0+ files and MNE objects while preserving sample-time alignment (`first_samp`) and channel metadata.

### Reading NWB into MNE (`from_nwb`)

```python
raw = jnwb.mne.from_nwb(
    "session.nwb",
    name="lfp",
    kind="raw",
    preload=False,
)
```

`from_nwb(path_or_nwb, name=None, kind='raw', picks=None, preload=False, table=None, tmin_s=None, tmax_s=None, code_column=None, codes=None, coord_units=None)` returns a lazy `BaseRaw` when `preload=False`, or `BaseEpochs` / `Evoked` when `kind` requests epoched or averaged data. It restores `raw.first_samp` from the NWB `starting_time` (`int(round(starting_time * sfreq_hz))`).

### Writing MNE to NWB (`to_nwb`)

```python
report = jnwb.mne.to_nwb(
    raw,
    dst="session.nwb",
    channels=[{"name": "ch0", "location": "V1"}, {"name": "ch1", "location": "V1"}],
    session_description="MNE conversion",
    identifier="mne-01",
)
```

`to_nwb(obj, dst=..., session_description=..., identifier=..., session_start_time=None, channels=None, picks=None, series_name='raw', container='acquisition', events=None, event_id=None, events_table='trials', overwrite=False, verify=True, allow_unapplied_projs=False, chunk_samples=16384)` streams data through `write_nwb`, records `starting_time = raw.first_samp / sfreq_hz`, and returns a `MutationReport`.

## 3. Direct Analysis Wrappers (`jnwb.mne`)

Each wrapper extracts bounded voltage data via `get_data` and delegates to the canonical `jnwb` operation.

| Wrapper | Signature | Delegates to |
|---|---|---|
| `compute_psd` | `(obj, estimator='welch', picks=None, start_s=None, stop_s=None, unit='V', exclude_bads=True, allow_unapplied_projs=False)` | `jnwb.compute_psd` or `jnwb.compute_multitaper_psd` |
| `compute_tfr` | `(obj, freqs=..., picks=None, start_s=None, stop_s=None, unit='V', n_cycles=7.0, streaming=False, chunk_samples=16384, out_path=None, exclude_bads=True, allow_unapplied_projs=False)` | `jnwb.complex_tfr` (`n_cycles=5.0` default in core vs. `7.0` here), `jnwb.TFRAccumulator`, or HDF5 sink |
| `connectivity` | `(obj, method=..., picks_a=..., picks_b=..., start_s=None, stop_s=None, unit='V', exclude_bads=True, allow_unapplied_projs=False)` | `jnwb.cross_area_coherence`, `wpli`, `imaginary_coherency`, `partial_coherence`, `granger`, `granger_spectral`, `granger_nonparametric`, `granger_time_reversed`, `phase_slope_index`, or `transfer_entropy` |
| `laminar` | `(obj, method=..., geometry=None, pitch_um=None, picks=None, start_s=None, stop_s=None, unit='V', exclude_bads=False, allow_unapplied_projs=False)` | `jnwb.vflip_from_lfp`, `jnwb.vflip2_from_lfp`, `jnwb.vflip_gi_from_lfp`, `jnwb.vflip_aperiodic_gi_from_lfp`, `jnwb.xflip`, `jnwb.zflip`, `jnwb.current_source_density_1d`, or `jnwb.curate_and_label` |
| `geometry_from_mne` | `(obj, picks=None, units='m', exclude_bads=False, strict_linear=True)` | `jnwb.probe_geometry` |
| `detect_artifacts` | `(obj, scope='channels', picks=None, start_s=None, stop_s=None, unit='V', exclude_bads=None, allow_unapplied_projs=False)` | `jnwb.bad_channels_from_correlation` (`exclude_bads=False` default), `consensus_bad_trials` (`exclude_bads=True` default), or `detect_continuous_artifacts` (`scope='continuous'`, `exclude_bads=True` default, attaches `mne.Annotations`; `intervals`/`intervals_s` are relative to cropped `start_s`, while `annotations` onsets are in full-recording time) |
| `filter` | `(obj, low_cut_hz=None, high_cut_hz=None, notch_hz=None, picks=None, start_s=None, stop_s=None, unit='V', exclude_bads=False, allow_unapplied_projs=False)` | `jnwb.bandpass_filter` and `jnwb.notch_filter` |
| `rereference` | `(obj, method='car', picks=None, start_s=None, stop_s=None, unit='V', exclude_bads=True, allow_unapplied_projs=False)` | `jnwb.common_average_reference`, `jnwb.common_median_reference`, `jnwb.bipolar_reference`, or `jnwb.laplacian_reference` (excludes `info["bads"]` by default) |
| `decode` | `(obj, labels=None, n_splits=5, mode='time_resolved', picks=None, start_s=None, stop_s=None, unit='V', exclude_bads=True, allow_unapplied_projs=False, rng=42)` | `jnwb.nested_cv_linear_svm` |
| `jrsa` | `(obj_a, obj_b=None, picks_a=None, picks_b=None, start_s=None, stop_s=None, unit='V', exclude_bads=True, allow_unapplied_projs=False)` | `jnwb.jrsa` |
| `compare` | `(obj_a, obj_b, method='cluster', geometry=None, picks=None, start_s=None, stop_s=None, unit='V', exclude_bads=True, allow_unapplied_projs=False)` | `jnwb.cluster_permutation_test` or `confirmatory_compare` |
| `phase_amplitude_coupling` | `(obj, phase_band_hz=..., amp_band_hz=..., picks_phase=None, picks_amp=None, start_s=None, stop_s=None, unit='V', exclude_bads=True, allow_unapplied_projs=False, **kwargs)` | `jnwb.phase_amplitude_coupling` (`**kwargs` forwarded) |
| `comodulogram` | `(obj, phase_freqs_hz=..., amp_freqs_hz=..., picks_phase=None, picks_amp=None, start_s=None, stop_s=None, unit='V', exclude_bads=True, allow_unapplied_projs=False, **kwargs)` | `jnwb.comodulogram` (`**kwargs` forwarded) |
| `stratify_trials_by_power` | `(epochs_a, epochs_b, bands_hz=..., picks=None, start_s=None, stop_s=None, unit='V', exclude_bads=True, allow_unapplied_projs=False, **kwargs)` | `jnwb.stratify_trials_by_power` (`**kwargs` forwarded) |
| `to_mne_tfr` | `(tfr, info, kind='power', times=None, freqs=None, events=None, event_id=None, comment=None, method='morlet')` | `mne.time_frequency.AverageTFRArray` or `EpochsTFRArray` |
| `from_mne_tfr` | `(mne_tfr, picks=None, exclude_bads=True, allow_real_power=False)` | `jnwb.ComplexTFR` |

## 4. Safeguards & Refusals

`jnwb.mne` enforces the same failure semantics as the rest of `jnwb` (see [Errors](errors.md) and [Public API](api.md)).

| Condition | Behavior | Override |
|---|---|---|
| Inactive SSP projectors | Refuses with `ValueError` in `get_data`, `epoch`, `to_nwb`, and analysis wrappers | Pass `allow_unapplied_projs=True` or call `obj.apply_proj()` |
| Non-volt channels (`stim`, `mag`, `grad`) | Refuses with `UndeclaredUnitError` | Narrow `picks` to voltage channels (`eeg`, `seeg`, `ecog`, `dbs`) |
| Spiking `units` table | Ignored by `from_nwb`; spikes and LFP are never pooled | Read spikes separately via `jnwb.unit_spike_times` |
| Missing laminar geometry | `laminar` for `zflip`, `csd`, or `curate` refuses missing `geometry` or `pitch_um`; multi-channel `compare(method='cluster')` refuses missing `geometry` | Pass explicit probe geometry (or `picks=` a single channel for `compare`) |

## 5. Metadata, Units & Streaming

| Dimension | Contract in `jnwb.mne` |
|---|---|
| Lazy NWB reads | `from_nwb(..., preload=False)` uses thread-local HDF5 handles on demand without preloading, and supports `copy.deepcopy` while open |
| Streaming TFR & writes | `compute_tfr(..., streaming=True, chunk_samples=16384, out_path=...)` bounds output RAM on `BaseRaw` by streaming directly to HDF5 (`out_path=None` bounds FFT work memory only); `to_nwb(..., chunk_samples=16384)` streams through `DataChunkIterator` |
| TFR interchange | `to_mne_tfr` exports `AverageTFRArray`/`EpochsTFRArray`; `from_mne_tfr` imports `BaseTFR` (`allow_real_power=False` refuses real-only power by default, sets `coi_mask` all-False and `normalization='unknown'`) |
| Units & channels | `get_data(..., unit='V'|'mV'|'uV')` scales from MNE SI Volts; channel names, ordering, types, bads, and coordinates (`coord_units`) are preserved |
| Time & provenance | `first_samp` maps to/from NWB `starting_time`; annotations and `epochs.metadata` round-trip; `jnwb.devour.from_mne` delegates to `to_nwb` |
