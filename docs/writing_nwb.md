# Writing NWB

`jnwb.verify_nwb` re-reads one written NWB file and reports what it found. It is the
check every jnwb writer runs, public so a caller can re-run it.

```python
import jnwb

rep = jnwb.verify_nwb("out.nwb")
rep = jnwb.verify_nwb("out.nwb", against="src.nwb", report=writer_report)
```

![Standalone checks of a written copy, and the comparison of its recast copy against the source](assets/figures/fig37_verify_written_nwb.png#only-light)
![Standalone checks of a written copy, and the comparison of its recast copy against the source](assets/figures/fig37_verify_written_nwb.dark.png#only-dark)

Synthetic: a written copy of a synthetic session re-read by `jnwb.verify_nwb`: the four standalone checks on the copy (A), and the comparison of the recast copy against its source, with the byte-identical datasets beside the one declared `cast` (B).

Always, `verify_nwb` parses the file through pynwb, runs schema validation, and resolves
every link and object reference. With `against` and the writer's `report` it compares
content, not storage: each dataset the report's applied records do not name is
byte-identical over `n_check` rows (200000 by default), `file_create_date` is ignored,
object references are dereferenced and their targets compared, and scalars are read
whole. Any difference in a dataset the report does not name is reported as unexplained.
An applied record named `cast` declares its paths as dtype casts of the source.
`against` without `report` raises `ValueError`, since without the declared changes every
difference would be unexplained.

A failed check is `ok=False` in the returned `MutationReport`; writers turn it into an
error and leave the file for inspection.

## 1. Writing a caller-built file

`jnwb.write_nwb` writes a caller-built `NWBFile` to `dst` and reports the write. Its
signature is `write_nwb(nwbfile, *, dst, overwrite=False, verify=True)`, and it returns
a `MutationReport`.

| Refusal | Error | What is left behind |
|---|---|---|
| `nwbfile` is not a `NWBFile` | `TypeError` | nothing written |
| a required field left empty | `MissingRequiredNWBFieldError` | nothing written |
| `dst` exists and `overwrite=False` | `FileExistsError` | nothing written |
| the object fails schema validation before writing | `NWBMutationError` | nothing written |
| a post-write check fails with `verify=True` | `NWBVerificationError` | the file is left in place |

`NWBVerificationError` (above), `AmbiguousMappingError`, `UndeclaredUnitError`, and `UnidentifiableRepairError` subclass `NWBMutationError`:

| Subclass | Raised by | When |
|---|---|---|
| `AmbiguousMappingError` | `jnwb.devour.from_arrays`, `jnwb.devour.from_mat` | square `data` with `layout="auto"` or `None` |
| `UndeclaredUnitError` | `jnwb.devour.from_arrays`, `jnwb.devour.from_mat`, `jnwb.devour.from_mne`, `normalize_series_unit` | missing, unsupported, or non-volt unit |
| `UnidentifiableRepairError` | `repair_nwb` | named repair precondition fails or changes nothing |

## 2. Copying a file with declared changes

`jnwb.transform_nwb` copies a file with declared changes and reports the copy.
Signature: `transform_nwb(src, *, dst, keep=None, drop=None, cast=None, compression=None, overwrite=False, verify=True)`; it returns a `MutationReport`.

```python
rep = jnwb.transform_nwb("src.nwb", dst="out.nwb", drop=["units"],
                          cast={"acquisition/raw/data": "float32"})
rep = jnwb.transform_nwb("src.nwb", dst="zip.nwb",
                          cast={"acquisition/raw/data": "float32"},
                          compression={"filter": "gzip", "level": 1, "shuffle": True})
```

`keep` or `drop` (not both) names dataset or group paths; `cast` maps dataset paths
to floating-point dtypes, widening integer or boolean sources only; `compression` is `{"filter": "gzip", "level": 1, "shuffle": True}`
applied to the rewritten datasets, or `None` for the source's own storage. No argument
changes values other than a declared `cast`. The source is never modified.

| Refusal | Error | What is left behind |
|---|---|---|
| a path that opens nothing | `KeyError` | nothing written |
| a group in `cast` | `TypeError` | nothing written |
| `keep` and `drop` together, or a cast on a dropped path | `ValueError` | nothing written |
| an unknown compression filter, key or level | `ValueError` | nothing written |
| `dst` resolving to `src` | `ValueError` | nothing written |
| a cast naming an `*_index` dataset, a cast of an integer or boolean dataset to a narrower or non-floating dtype, or a cast of a float dataset to a non-floating dtype | `TypeError` | nothing written |
| dropping a dataset another kept object references or links to | `NWBMutationError` naming the referrer | nothing written |
| the copy failing schema validation | `NWBMutationError` | nothing written |

The `dst` refusal and the post-write refusal are those of `write_nwb` above.

## 3. Making read repairs persistent

`jnwb.repair_nwb` makes the read path's in-memory repairs persistent and reports the
repair. Signature: `repair_nwb(src, *, dst, repairs, overwrite=False, verify=True)`; it
returns a `MutationReport`. `repairs` names from `jnwb.REPAIRS`, the four repairs
the read path applies today.

```python
rep = jnwb.repair_nwb("src.nwb", dst="fixed.nwb", repairs=["units_colnames"])
```

| Repair | Identifiability precondition |
|---|---|
| `squeeze_scalar_attributes` | the schema declares the attribute a scalar |
| `units_colnames` | the data column exists in the units group and is absent from `colnames` |
| `vector_index_types` | the index is `waveform_mean_index` or `spike_amplitudes_index`, its name is its target's name plus `_index`, and the target exists |
| `waveform_index_dtype` | `waveform_mean_index` holds integral values from 0 to 255 |

Two preconditions are stricter than the read: `vector_index_types` needs the target the
name derives to exist, where the read only fixes the target link; `waveform_index_dtype`
needs integral values, where the read casts without asking. A persistent repair can
therefore refuse a file the read accepts.

| Refusal | Error | What is left behind |
|---|---|---|
| a name not in `REPAIRS` | `ValueError` | nothing written |
| a named repair whose precondition does not hold, or that would change nothing | `UnidentifiableRepairError` | nothing written |
| a missing `session_description` | `MissingRequiredNWBFieldError` | nothing written |

The `dst` refusal and the post-write refusal are those of `write_nwb` above.

A container-type contradiction is reported in the report's `issues`, never rewritten.

### NWB fp32 Compression (`compress_fp32`)

`jnwb.compress_fp32` casts the datasets named in `select=` to `float32` inside an NWB file and recompresses the datasets named in `paths=` in place at their source dtype, irreversibly (path I/O, not in-memory array quantization). Both `select=` and `paths=` are required; omitting either raises `TypeError` before writing; `select=[]` casts nothing and `paths=[]` recompresses none:

```python
# src and dst are filesystem paths to .nwb files; select names datasets to cast, paths names datasets to recompress in place
report = jnwb.compress_fp32(
    "raw_session.nwb", "compressed_session.nwb",
    select=["acquisition/probe_0_lfp/data"], paths=[], verify=True,
)
assert report["verification"]["ok"] is True
```

### Normalizing Series Units (`normalize_series_unit`)

`jnwb.normalize_series_unit(src, *, dst, series_path, to_unit="volts", overwrite=False, verify=True)` scales a continuous series and any finite nonzero `offset` from its declared voltage unit to `to_unit` in a new NWB file and verifies the result with `verify_nwb`. Missing or unsupported stored units raise `UndeclaredUnitError` before anything is written.

## 4. Converting arrays to NWB (`jnwb.devour.from_arrays`)

`jnwb.devour.from_arrays` converts a 2-D electrophysiology array, channel metadata, and optional event intervals into an `NWBFile` (`ElectricalSeries` in `volts` plus `TimeIntervals`) and writes it solely through `jnwb.write_nwb`.

- **Explicit unit and layout:** `unit` must be in `{"V", "mV", "uV", "volts", "millivolts", "microvolts"}` (`UndeclaredUnitError` otherwise); values are multiplied to Volts on write and stored in an `ElectricalSeries` with `unit="volts"`. Square arrays with `layout="auto"` or `None` raise `AmbiguousMappingError`.
- **Required metadata schemas:** `channels` must be a `pandas.DataFrame` or non-empty sequence of mappings (not plain strings), each carrying non-empty `name` and `location` (optional `x`/`y`/`z` coordinates, conventionally micrometers to match `probe_geometry`). Optional `events` must be a `DataFrame` or sequence of mappings with finite `start_time` (and optional `stop_time`, in seconds on the same clock as `starting_time_s`; extra columns become interval columns). `session_start_time` must be timezone-aware (`ValueError` otherwise). Note: `allow_missing` applies to `read_nwb`, `nwb_read_io`, `hdmf_build_repair_context`, and `get_all_units_metadata`, never to `devour` or `write_nwb`.
- **Adding spikes alongside LFP:** `devour.from_arrays` writes continuous voltage series and optional `events` (`TimeIntervals`) only. To include spike timestamps, construct an `NWBFile` via `pynwb` (calling `nwb.add_unit(spike_times=...)` in seconds) and persist it through `jnwb.write_nwb(nwb, dst, verify=True)`.
- **Scope:** extracellular electrophysiology and iEEG only. Vendor formats (EDF, BrainVision, SpikeGLX, Suite2p) should be converted with `neuroconv` and passed to `jnwb.write_nwb` (MATLAB `.mat` and MNE `BaseRaw` are covered in §6 below); 4D fMRI (`.nii`, `.nii.gz`) is declined with `NotImplementedError` pointing to BIDS.

## 5. Converting simulation views to NWB (`jnwb.jaxfne.write_simulation_view_nwb`)

`jnwb.jaxfne.write_simulation_view_nwb(view, *, dst, session_description="SYNTHETIC: simulation view", identifier=None, trials=None, session_start_time=None, overwrite=False, verify=True)` converts a duck-typed `SimulationViewLike` or `SimulationTrialsLike` object into an `NWBFile` and persists it solely through `jnwb.write_nwb`.

- **TimeSeries only:** continuous proxies (`lfp_proxy`, `csd_proxy`, `phi_e_proxy`) are written as `pynwb.TimeSeries` (never `ElectricalSeries`) with `unit=field_level`, raising `UndeclaredUnitError` when any proxy array is present without a non-empty `field_level`. Declared-unit multi-compartment fields (`V_d`, `I_ax_solved`, `I_ax_raw`, `I_ax_active`, `I_reset`, `q`) require explicit `metadata['<field>_unit']` (`UndeclaredUnitError` otherwise). `V_m` and `sources` use `metadata['V_m_unit']` / `metadata['sources_unit']` (or `source_contract['unit']`) and default to `"RELATIVE_PROXY"` when omitted (emitting a `UserWarning` for `V_m`).
- **Strict attribute validation & provenance:** unknown non-`None` view/trial attributes are refused with `ValueError` rather than silently dropped. Normalized `contact_depths`, representation, calibration, and simulation metadata are serialized as JSON in `nwb.notes`; `nwb.electrodes` is not created.
- **Spikes and trials:** `spike_times_s` is written to `nwb.units` as finite sorted `float64` seconds. When trials are supplied, per-trial arrays are concatenated in time, spike times are shifted by `i * dur_s - trial.t0_s`, and a `trials` interval table (`trial_id`, `condition_label`) is added.
- **Bidirectional read-back:** `jnwb.jaxfne.read_simulation_view_nwb(path_or_nwb)` restores acquisitions, `units/spike_times`, unit metadata columns, and JSON `notes` into an immutable `jnwb.jaxfne.SimulationView` (with read-only NumPy arrays). Pass those arrays directly into `compute_psd`, `complex_tfr`, `phase_amplitude_coupling`, `vflip_aperiodic_gi`, or `granger` (note: `jnwb.acquisition_channel` reads `ElectricalSeries`/`LFP`/`FilteredEphys` containers, not generic proxy `TimeSeries`). For operations declaring `signal_class`, pass `"lfp"` for field-proxy comparisons (`extract_lfp_target`/`score_lfp_fit`) and `"generic"` for abstract synthetic arrays (valid `SIGNAL_CLASSES`: `"spikes"`, `"lfp"`, `"ieeg"`, `"eeg"`, `"meg"`, `"muae"`, `"generic"`).
- **Raster, LFP, and multimodal Adaptive Genetic Stochastic Delta Rule (AGSDR) fitting (zero `jaxfne` import):** `jnwb.jaxfne` provides empirical target extractors (`extract_raster_target`, `extract_lfp_target`), discrepancy scorers (`score_raster_fit`, `score_lfp_fit`), a duck-typed simulator adapter (`make_jaxfne_simulator`), a bounded linear/log optimizer (`agsdr_optimize`), and multi-`alpha` sweep drivers (`fit_raster_agsdr`, `fit_lfp_agsdr`, `fit_multimodal_agsdr`) returning `AGSDRFitResult` with total-evaluation-matched random-search null baselines and recorded `rng` entropy. Spikes (`signal_class="spikes"`) and LFP (`signal_class="lfp"`) remain separate; `fit_multimodal_agsdr` combines only scalar weighted losses. Uncalibrated `RELATIVE_PROXY` fields refuse `allow_amplitude_loss=True` and are scored strictly on gain-invariant relative log-PSD shape (linear mean removed before log), band ratios, aperiodic slope, and optional z-scored waveform correlation. With `jaxfne >= 0.5.19` (which requires `jnwb>=0.3.5` on Python >=3.12), `make_jaxfne_simulator` keeps `Simulation.seed` and non-zero `runtime.seed` synchronized and resolves loaded `jaxfne.jnwb_view.to_jnwb(signals)` without importing `jaxfne` (pass `to_jnwb_fn=jaxfne.jnwb_view.to_jnwb` explicitly if `jnwb_view` is not yet loaded); `common_random_numbers=True` is exact on CPU, while GPU JAX runs are not guaranteed bit-identical.

## 6. Converting MATLAB MAT-files and MNE `BaseRaw` to NWB

- **`jnwb.devour.from_mat`:** loads one or more `.mat` files (v5/v7 via `scipy.io.loadmat` or HDF5 v7.3 via `h5py`, transposing 2-D v7.3 datasets back to MATLAB's `(rows, cols)` shape before passing to `_orient_data` — set `layout="channel_by_time"` or `"time_by_channel"` explicitly if shape is ambiguous or square), resolves flat or nested `data_key` paths (`"a/b"` or `"a.b"`), concatenates along time, and delegates to `jnwb.devour.from_arrays`. Both `.nii`/`.nii.gz` inputs and `dst` are declined with `NotImplementedError` naming `BIDS`.
- **`jnwb.devour.from_mne`:** converts an MNE `BaseRaw` instance (`BaseEpochs` and `Evoked` raise `TypeError`) in Volts (`layout="channel_by_time"`). Requires `mne` (`pip install jnwb[devour]`), volt-based channel types (`UndeclaredUnitError` otherwise, unless narrowed with `picks`), explicit channel location metadata, and a timezone-aware `session_start_time` (or `raw.info["meas_date"]`). Supports `(n_events, 3)` integer event arrays with optional `event_id` labels.
