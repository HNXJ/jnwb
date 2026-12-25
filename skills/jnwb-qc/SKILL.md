---
name: jnwb-qc
description: Quality control of unit and electrode tables and of results -- unit-quality measures and classes, WaveMAP waveform clustering, PhysMAP multimodal unit graphs, table audits, unit-quality plots for inspection, and the record of what ran, on what inputs, with which parameters.
---

# `jnwb-qc` — Table Audits, Unit-Quality Plots & Result Records

## 1. Trigger
Measuring or classifying unit quality, assessing multichannel LFP channel quality (`assess_channel_quality`, `ChannelQualityReport`), checking a session's unit and electrode tables before analysis, or drawing unit-quality plots to inspect a sorting. Also covers recording and checking result provenance: the jnwb version, parameters, seed, and input paths. Reading the tables routes to `jnwb-nwb-data`; publication figures route to `jnwb-figures`.

## 2. Routing

- Unit-quality measures, classes, tiers, and diagnostic plots: [`references/unit_quality.md`](references/unit_quality.md)
- Waveform clustering (WaveMAP): [`references/waveform_clustering.md`](references/waveform_clustering.md)
- Multimodal unit graph (PhysMAP): [`references/multimodal_cell_types.md`](references/multimodal_cell_types.md)
- Channel QC, table audits, and provenance/result records (`assess_channel_quality`, `ChannelQualityReport`, `Result`, `Provenance`, `Lineage`, `ExecutionRecord`, `cache_*`): [`references/audits_and_records.md`](references/audits_and_records.md)

## 3. Invariants & Safeguards
1. **An audit counts; it does not certify**: state the caller-passed cut-offs wherever a count is reported.
2. **An absent or empty column is unaudited**: a summary returned as `{}` means no finite value of the column was audited (absent or all non-finite/empty). Report it as not audited, never as no problem found.
3. **What ran is observed, not claimed**: report `jnwb_version` and `jnwb_path` as executed; `version_claim_matches_execution=False` is reported as a failure, not corrected by hand.
4. **A record does not judge its contents**: `Result`, `Provenance`, and `Lineage` hold no verdict; a request to certify correctness or table validity from records or audit counts alone is declined.
5. **Sorter labels are an input, never ground truth**: quality measures never prove single-neuron identity, and a request to call a unit a single neuron from quality measures alone is declined. Unestimable metrics (`NaN`, `'Unknown'`) are reported as not estimable, except `classify_unit_quality`, which assigns `'Poor'` on measured `quality` or `snr` failure. State cut-offs with every class or flag.
6. **A waveform cluster is not a cell type**: WaveMAP groups waveforms on one dataset/resolution/seed; resample with `wavemap_resolution_sweep` before naming clusters, and decline cell-type or cross-dataset equivalence claims from shape alone. The same holds for a `physmap` cluster, which groups units by several measures.
7. **Outcomes**: execute when inputs and cut-offs are at hand; request missing `Result` fields (`provenance`, `lineage`), `fs`, or `resolution`; report unestimable metrics or version mismatches; decline single-neuron or cell-type claims from QC, WaveMAP or PhysMAP alone.

## 4. Minimal Workflow
```python
# Input: deterministic array.
import jnwb
import numpy as np
import pandas as pd

units = pd.DataFrame({
    "unit_id": [0, 1, 2],
    "spike_times": [np.array([0.1, 0.5]), np.array([]), np.array([0.2])],
    "quality": [1.0, 0.5, 2.0],
    "snr": [3.0, 0.8, 1.5],
})
cutoffs = {"quality_threshold": 1.0, "snr_threshold": 1.0}  # state them with every count
audit = jnwb.audit_units(units, **cutoffs)
question = jnwb.Question(hypothesis="units pass the stated cut-offs", signals=["spike_times"],
                         contrast="none", inference_unit="unit")
record = jnwb.Result(
    question=question,
    statistics={"good_count": audit["quality_distribution"]["good_count"]},
    provenance=jnwb.Provenance(software_version=jnwb.__version__, backend="numpy",
                               parameters=cutoffs),
    lineage=jnwb.Lineage(source_type="units_table", source_id="example", operation="audit_units"),
)
assert record.provenance.version_claim_matches_execution
```

## 5. Verification
- Check `audit["quality_distribution"]["good_count"] >= 0` and `record.provenance.version_claim_matches_execution`.
- Render any diagnostic figure at its final size and inspect it before reporting.

## 6. Documentation
- [`docs/02_paths_addressing_metadata.md`](../../docs/02_paths_addressing_metadata.md)
- [`docs/06_spikes_psth_and_onset_dynamics.md`](../../docs/06_spikes_psth_and_onset_dynamics.md)
- [`docs/09_decoding_and_visual_qc.md`](../../docs/09_decoding_and_visual_qc.md), including `examples/notebooks/unit_quality.ipynb`
- Tutorials under `examples/tutorials/` (`00_your_own_file.py`, `01_end_to_end_analysis.py`, `02_laminar.py`, `03_mne_interop.py`, `04_rf_mapping.py`, `09_open_data.py`, `10_wavemap.py`)
- [`docs/architecture.md`](../../docs/architecture.md)
- [`docs/api.md`](../../docs/api.md)
