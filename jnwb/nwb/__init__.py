"""Logical NWB namespace facade (`jnwb.nwb`).

Lazily re-exports NWB inspection, reading, writing, validation, integrity, events,
addressing, metadata, compression, IO, path, and ingestion operations without
duplicating implementations or loading ``pynwb`` at import time.
"""
from __future__ import annotations

import importlib

_EXPORT_MODULES: dict[str, str] = {
    # nwb_io
    "ContainerTypeContradictionWarning": "nwb_io",
    "MissingRequiredNWBFieldError": "nwb_io",
    "SqueezedAttributeWarning": "nwb_io",
    "nwb_read_io": "nwb_io",
    "read_nwb": "nwb_io",
    # nwb_inspect
    "AcquisitionNotFoundError": "nwb_inspect",
    "AmbiguousAcquisitionError": "nwb_inspect",
    "AmbiguousLayoutError": "nwb_inspect",
    "ChannelIndexError": "nwb_inspect",
    "NWBInspectError": "nwb_inspect",
    "UnitNotFoundError": "nwb_inspect",
    "acquisition_channel": "nwb_inspect",
    "inspect": "nwb_inspect",
    "resolve_acquisition": "nwb_inspect",
    "unit_spike_times": "nwb_inspect",
    # nwb_events
    "AmbiguousIntervalTableError": "nwb_events",
    "ColumnNotFoundError": "nwb_events",
    "EventTable": "nwb_events",
    "IntervalTableNotFoundError": "nwb_events",
    "InvalidOnsetValueError": "nwb_events",
    "NWBEventError": "nwb_events",
    "edges_near_events": "nwb_events",
    "event_onsets": "nwb_events",
    "events": "nwb_events",
    "resolve_interval_table": "nwb_events",
    # nwb_integrity
    "RaggedIndexRepair": "nwb_integrity",
    "RaggedIndexReport": "nwb_integrity",
    "RaggedIndexRepairRefused": "nwb_integrity",
    "TableNotFoundError": "nwb_integrity",
    "WaveformBlockReport": "nwb_integrity",
    "check_ragged_indices": "nwb_integrity",
    "check_waveform_blocks": "nwb_integrity",
    "unit_waveforms": "nwb_integrity",
    "repair_ragged_index": "nwb_integrity",
    # nwb_validate
    "LAYERS": "nwb_validate",
    "NWBValidationReport": "nwb_validate",
    "ValidationLayer": "nwb_validate",
    "validate_nwb": "nwb_validate",
    # nwb_write
    "verify_nwb": "nwb_write",
    "transform_nwb": "nwb_write",
    "repair_nwb": "nwb_write",
    "normalize_series_unit": "nwb_write",
    "write_nwb": "nwb_write",
    "NWBMutationError": "nwb_write",
    "NWBVerificationError": "nwb_write",
    "AmbiguousMappingError": "nwb_write",
    "UnidentifiableRepairError": "nwb_write",
    "UndeclaredUnitError": "nwb_write",
    # compression & io & paths
    "compress_fp32": "compression",
    "stream_npz_array": "io",
    "nwb_fingerprint": "paths",
    # metadata
    "get_all_units_metadata": "metadata",
    "classify_unit_quality": "metadata",
    "unit_census_report": "metadata",
    "get_snr_analysis": "metadata",
    "electrode_inventory": "metadata",
    "filter_by_criteria": "metadata",
    "audit_units": "metadata",
    "audit_electrodes": "metadata",
    "assign_quality_tier": "metadata",
    "units_table": "metadata",
    # addressing
    "map_peak_channel_to_area": "addressing",
    "classify_layer_from_depth": "addressing",
    "enrich_units_dataframe": "addressing",
    "probe_geometry": "addressing",
    "ProbeGeometry": "addressing",
    # devour ingestion
    "from_arrays": "devour",
    "from_mat": "devour",
    "from_mne": "devour",
}

__all__ = list(_EXPORT_MODULES)


def __getattr__(name: str):
    if name in _EXPORT_MODULES:
        mod = importlib.import_module(f"..{_EXPORT_MODULES[name]}", __name__)
        val = getattr(mod, name)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(__all__)
