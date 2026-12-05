# Addressing & Metadata

Anatomical addressing (`electrode_inventory`, channel $\to$ area, depth $\to$ depth class), unit quality audits and the query ontology. The [your-own-file tutorial](tutorials/00_your_own_file.md) discovers layout and metadata, and [Laminar Depth](laminar.md) covers `vflip`, `curate_and_label` and `zflip`. Data roots and streaming reads are on [Reading NWB Data](reading_nwb.md).

---

## 1. Spatial & Laminar Addressing (`jnwb/addressing.py`)

`jnwb.addressing` translates raw hardware channel indices and microelectrode tip coordinates into anatomical area assignments and a geometric depth class.

### Peak Channel to Area Mapping (`map_peak_channel_to_area`)

```python
import jnwb

# Look up anatomical area for a unit based on its peak channel and electrodes table
area_name = jnwb.map_peak_channel_to_area(peak_channel_id=0, electrodes_df=electrodes_df)
```

A probe is named by its `group_name` column, else `group`, else `probe`, else `device` (each names probe hardware), and a location never names one, so a multi-area label on a table with none of them is refused. Every comma or slash in `location` separates areas, so a sub-label such as a layer belongs in its own column.

### Geometric Depth Class (`classify_layer_from_depth`)

Thresholds probe electrode depth ($z$-coordinate) into a geometric depth class, with explicit unit safety. The class is a cut on depth, not a cortical layer; the electrophysiological laminar identity is `jnwb.label_layers`. With `depth_axis` and `shallow_end` declared together, a unit's depth is its distance along that column from the shallow-end contact of its own probe, so a probe whose z grows toward pia is read from its own shallow end. Without a declaration z is read as depth from pia, which the NWB schema does not guarantee.

```python
# 'Superficial' for <= 1000 um, 'Deep' for > 1000 um, with explicit depth units
depth_class = jnwb.classify_layer_from_depth(peak_channel_id=0, electrodes_df=electrodes_df, depth_unit="um")
# Returns: 'Superficial', 'Deep', or 'Unknown' (unknown/incompatible units return 'Unknown')
```

### Enriching Units DataFrame (`enrich_units_dataframe`)

Attaches standardized `unit_id`, `area`, and `depth_class` columns directly to units tables:

```python
enriched_units = jnwb.enrich_units_dataframe(units_df, electrodes_df)
```

The join needs a `peak_channel_id` column on `units_df`. Without one, every row gets `area=None`, `group_name=None` and `depth_class='Unknown'`, and a `UserWarning` names the filled columns when `electrodes_df` has rows.

`jnwb.get_all_units_metadata` emits `depth_class` the same way, and `jnwb.unit_census_report` with `group_by=None` groups by it. None of these writes a `layer` column.

### Unit to Layer (`peak_channel_id` with `label_layers`)

A layer label belongs to a contact, and a unit's layer is the layer of its peak channel. Three
calls compose it: the probe geometry, the laminar profile fitted on the LFP, and a lookup of each
unit's `peak_channel_id` in the labels:

```python
# lfp: (n_channels, n_samples), rows in the order of electrodes_df; fs in Hz
geom = jnwb.probe_geometry(electrodes_df, units="um")
vflip_result = jnwb.vflip_from_lfp(lfp, fs, probe_geometry=geom)
layers = jnwb.label_layers(vflip_result, geom)   # {channel id: "superficial" | "input" | "deep" | "na"}

enriched_units = jnwb.enrich_units_dataframe(units_df, electrodes_df, depth_unit="um")
enriched_units["layer"] = enriched_units["peak_channel_id"].map(layers).fillna("na")
```

`depth_class` and `layer` are different columns and can disagree for one unit. Every unit is
`"na"` when the profile is rejected (`vflip_result.accepted` is `False`), and a unit whose peak
channel is not on the labelled shaft is `"na"` too.

### Probe Geometry Extraction (`probe_geometry`, `ProbeGeometry`)

Extracts contact spacing, linear ordering, orientation, and layout properties from NWB electrode tables or 3D coordinate arrays with explicit units:

```python
# Extract contact geometry with explicit units (default: 'um')
geom = jnwb.probe_geometry(electrodes_df, units="um", pitch_tolerance=0.1)

# Inspect geometry properties
print(f"Contacts: {geom.contact_positions.shape}")  # (n_channels, 3) in um
print(f"Nominal pitch: {geom.nominal_pitch:.1f} um")
print(f"Is linear: {geom.is_linear}, Is uniform: {geom.is_uniform}")
print(f"Linear ordering: {geom.linear_order}")
print(f"Shaft orientation unit vector: {geom.orientation}")
```

For multi-probe files, pass `probe_name=<name>` explicitly. Fails loudly on duplicate coordinates, NaNs, ambiguous multiple probes, or unsupported length units.

![Area and Depth-Class Addressing](assets/figures/fig01_addressing_laminar.png#only-light)
![Area and Depth-Class Addressing](assets/figures/fig01_addressing_laminar.dark.png#only-dark)

On a synthetic electrodes table, panel A of that figure is `jnwb.map_peak_channel_to_area`
partitioning 24 contacts of one probe
across V1, V2 and V3; panel B is `jnwb.classify_layer_from_depth` on the same contacts at
`threshold=1000` micrometers, classes keyed, threshold drawn. Both are spatial
assignments and neither carries a causal direction.

---

## 2. Unit Metadata, Quality Classification & Census Audits (`jnwb/metadata.py`)

### Multi-Session Metadata Extraction & Classification

```python
import jnwb

nwb_files = ["sub-01_ses-01.nwb", "sub-01_ses-02.nwb"]

# Extract all units across multiple sessions into a unified pandas DataFrame
units_df = jnwb.get_all_units_metadata(nwb_files, filter_quality=False)

# Attaches quality_class ('Good'|'Fair'|'Poor'|'Unknown'), is_valid, issue_flags.
# A missing or non-numeric metric makes the unit 'Unknown', unless a measured quality or snr below
# its cut-off makes it 'Poor'; the thresholds have no cited source.
classified_units = jnwb.classify_unit_quality(units_df)

# Generate a census summary grouped by brain area
census = jnwb.unit_census_report(classified_units, group_by=["area"])
print(census)
```

`classify_unit_quality` and `assign_quality_tier` label unit rows; `filter_by_criteria` selects subsets, `get_snr_analysis` summarizes SNR, and `audit_units` and `audit_electrodes` check table schemas.

### Per-Unit Join of One File (`units_table`)

```python
# One row per unit, in the units table's order: unit_id, group_name (probe), peak_channel_id,
# area, depth_class and each waveform_* column the units table carries.
units, columns = jnwb.units_table(nwb)

# columns maps each column to {"definition", "source", "units"}; its keys are units.columns.
print(columns["area"]["source"])
```

A unit's area comes from the electrode its `electrodes` region names, else from its peak channel.
Without an electrodes table, `area` is None on every row. A file with no units table raises `ValueError`.

### SNR Analysis, Quality Tiers & Inventory

```python
# Compute SNR statistics across units
snr_stats = jnwb.get_snr_analysis(classified_units, snr_threshold=1.0)
# -> {'pass_rate': 0.84, 'snr_mean': 4.25, 'snr_median': 3.90}

# Audit units
unit_audit = jnwb.audit_units(classified_units)

# Audit electrode tables and area coverage
elec_audit = jnwb.audit_electrodes(electrodes_df, units_df)

# Generate multi-session electrode inventory
inventory = jnwb.electrode_inventory(nwb_files)

# Quality tier ('mua' | 'stable' | 'unstable' | 'unknown') from per-unit Series, not scalars.
# Candidates follow `is_stable` of `enrich_units_dataframe`; 'mua' only for code 0 or label
# 'mua'; anything else is 'unknown'.
tier = jnwb.assign_quality_tier(
    quality=classified_units["quality"],
    trial_presence_fraction=classified_units["trial_presence_fraction"],
    snr=classified_units["snr"],
)
```

### Filtering Units by Criteria

```python
# Filter units by dictionary criteria (equality, range tuple, or set membership).
# Unknown keys are ignored by default; pass unknown="raise" to catch typos.
good_v1_units = jnwb.filter_by_criteria(
    classified_units,
    criteria={
        "area": "V1",
        "firing_rate": (0.5, 60.0),
        "snr": (2.5, 100.0),
        "trial_presence_fraction": (0.8, 1.0),
    }
)
```

---

## 3. Query & Event Ontology (`jnwb/ontology.py`)

These objects record *what was asked, of which data, under which alignment, and what was
concluded*. They hold no data-access code: nothing here opens an NWB file. They are the
labels you attach to an analysis so that a result carries its own question, provenance and
lineage rather than living in a filename.

- `Query`: Declarative query on units, sessions, and areas. Hashable, so it works as a cache key.
- `Dataset` & `AlignedDataset`: Encapsulation of electrophysiological data tensors with explicit alignments (`Alignment`).
- `EpochCollection`: Structured trial epoch definitions.
- `Question`, `Result`, `Interpretation`, `Figure`, `Provenance`, `Lineage`: Epistemic metadata classes for tracking analytical provenance.

```python
import pandas as pd
from jnwb import (Query, Dataset, Alignment, EpochCollection, Question, Result,
                  Interpretation, Figure, Provenance, Lineage)

# 1. What subset of data? (declarative; executes nothing)
q = Query(sessions=["ses-01", "ses-02"], areas=["V1", "PFC"])

# 2. The data that query selected, and where time zero is.
ds = Dataset(query=q, sessions=["ses-01"], units=units_df)
aligned = ds.with_alignment(Alignment(name="stimulus_onset",
                                      reference_event="stimulus_onset"))

# 3. The trials that survived filtering, still traceable to their source.
epochs = EpochCollection(aligned_dataset=aligned, condition="AAAB", phase=2,
                         correct_only=True, epochs_df=trials_df)
print(len(epochs), "epochs")

# 4. The question, the measured answer, and how it was produced.
question = Question(hypothesis="V1 responds to the deviant", signals=["spike_times"],
                    contrast="AAAB vs AAXB", inference_unit="unit")
result = Result(question=question,
                statistics={"p": 0.004, "n_units": 37},
                provenance=Provenance(software_version=jnwb.__version__,
                                      backend="numpy", random_seed=7),
                lineage=Lineage(source_type="EpochCollection", source_id="ses-01",
                                operation="compute_psth"))

# 5. The argument built on that evidence, and the figure that shows it.
interp = Interpretation(claim="deviant response present", confidence="moderate",
                        limitations=["single subject"])
fig = Figure(result=result, interpretation=interp, title="Fig 1")
```

**`Dataset` as a dict key.** `Dataset.__hash__` uses `query` and `sessions`, so datasets
over the same sessions collide; `==` compares every field, using `DataFrame.equals` for
`units`. Equality is therefore finer than the hash, which is what a dict requires.

**`to_dict()` and JSON.** Every object above except `Dataset` and `AlignedDataset` has
`to_dict()`, returning a plain nested `dict`. It converts nothing, so
`json.dumps(result.to_dict())` raises `TypeError` when `statistics` holds NumPy values,
which is the normal case in this package. Pass a hook:

```python
json.dumps(result.to_dict(), default=lambda o: o.tolist())
```

**Immutability.** All of these except `Figure` are `frozen` dataclasses. `frozen` prevents
rebinding an attribute, not mutation of the object it points at; `ds.sessions.append(...)`
succeeds. Treat the contained lists, dicts and frames as read-only.

**Removed.** `create_aligned_dataset`, `create_result` and `create_figure` forwarded to the
constructor of the same name and added nothing. They were never exported in `__all__`; they
warned as deprecated, and 0.2.14 removed all three. Call the dataclass, or `Dataset.with_alignment`, directly.
