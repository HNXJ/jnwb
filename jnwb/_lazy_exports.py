"""Deferred ``import jnwb`` exports resolved through ``jnwb.__getattr__``."""

from __future__ import annotations

#: Submodules resolved on attribute access. The pynwb modules are here so that `jnwb.nwb_io` keeps
#: working (docs/reading_nwb.md); they load pynwb only when touched.
SUBMODULES = frozenset({"visual_qc", "io", "laminar", "vis", "nwb_io", "nwb_inspect", "nwb_events"})

#: The submodules in ``SUBMODULES`` whose third-party dependencies are an optional extra,
#: mapped to that extra's name in ``pyproject.toml``. Each raises ``ImportError`` naming
#: ``pip install jnwb[<extra>]`` when the extra is absent; this table lets a caller that walks
#: ``jnwb.__all__`` know which names may be unavailable without importing them.
OPTIONAL_SUBMODULES: dict[str, str] = {"vis": "vis"}

EXPORT_MODULES: dict[str, str] = {
    # io
    "stream_npz_array": "io",
    # nwb reading, inspection and events (pynwb): deferred so `import jnwb` does not load pynwb,
    # zarr or cupy
    "ContainerTypeContradictionWarning": "nwb_io",
    "MissingRequiredNWBFieldError": "nwb_io",
    "SqueezedAttributeWarning": "nwb_io",
    "nwb_read_io": "nwb_io",
    "read_nwb": "nwb_io",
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
    # ontology
    "Query": "ontology",
    "Dataset": "ontology",
    "AlignedDataset": "ontology",
    "Alignment": "ontology",
    "EpochCollection": "ontology",
    "Question": "ontology",
    "Preflight": "ontology",
    "preflight": "ontology",
    "Result": "ontology",
    "Interpretation": "ontology",
    "Figure": "ontology",
    "Provenance": "ontology",
    "Lineage": "ontology",
    # statistics
    "StatisticalAnalysis": "statistics",
    "clopper_pearson": "statistics",
    "exact_sign_flip": "statistics",
    "mann_whitney_p_floor": "statistics",
    "fdr_correct": "statistics",
    "fires_in_window": "statistics",
    "fire_indicator": "statistics",
    "paired_fire_prob_test": "statistics",
    "rate_in_window": "statistics",
    "shuffle_pvalue_paired": "statistics",
    "shuffle_pvalue_unpaired": "statistics",
    "cluster_permutation_test": "statistics",
    "detect_trial_cycles": "statistics",
    "assign_subblock_quartiles": "statistics",
    "shuffle_r2_ci": "statistics",
    "cross_modal_comparison": "statistics",
    "effective_sample_size": "statistics",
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
    # unit quality measures
    "waveform_features": "unit_quality",
    "waveform_halfwidth": "unit_quality",
    "repolarization_slope": "unit_quality",
    "waveform_spread": "unit_quality",
    "amplitude_cutoff": "unit_quality",
    "waveform_snr": "unit_quality",
    "waveform_flatness": "unit_quality",
    "spatial_derivative_sharpness": "unit_quality",
    "presence_ratio": "unit_quality",
    "isi_cv": "unit_quality",
    "refractory_contamination": "unit_quality",
    "screen_units_against_labels": "unit_quality",
    # decoding
    "majority_baseline": "decoding",
    "fold_majority_baseline": "decoding",
    "nested_cv_linear_svm": "decoding",
    "assign_outer_folds": "decoding",
    "build_inner_validation_partitions": "decoding",
    "build_representation_ladder": "decoding",
    # onset fitting
    "causal_exp_smooth": "onset_fitting",
    "causal_gaussian_smooth": "onset_fitting",
    "fit_exponential_onset": "onset_fitting",
    "onset_model": "onset_fitting",
    # analyzers
    "TFRAnalyzer": "analyzers",
    "UnitAnalyzer": "analyzers",
    "PopulationAnalyzer": "analyzers",
    # nwb mutation output verification
    "verify_nwb": "nwb_write",
    # nwb mutation transforms and repairs
    "transform_nwb": "nwb_write",
    "repair_nwb": "nwb_write",
    # the repair vocabulary `repair_nwb` takes: reachable as `jnwb.REPAIRS`, held out of `__all__`
    "REPAIRS": "nwb_write",
    # nwb mutation writer and error hierarchy
    "write_nwb": "nwb_write",
    "NWBMutationError": "nwb_write",
    "NWBVerificationError": "nwb_write",
    "AmbiguousMappingError": "nwb_write",
    "UnidentifiableRepairError": "nwb_write",
    "UndeclaredUnitError": "nwb_write",
    # viz (matplotlib)
    "setup_vector_graphics": "viz",
    "apply_tight_auto_axis": "viz",
    "save_figure_suite": "viz",
    "resample_onsets": "viz",
    "raster_psth": "viz",
    # execution records and result cache
    "ExecutionRecord": "execution",
    "cache_key": "execution",
    "cache_store": "execution",
    "cache_load": "execution",
    "cache_clear": "execution",
}
