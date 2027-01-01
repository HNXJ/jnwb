"""Deferred ``import jnwb`` exports resolved through ``jnwb.__getattr__``."""

from __future__ import annotations

#: Submodules resolved on attribute access. The pynwb modules are here so that `jnwb.nwb_io` keeps
#: working (docs/reading_nwb.md); they load pynwb only when touched.
SUBMODULES = frozenset({
    "visual_qc", "viz", "io", "laminar", "laminar_curation", "vis", "addressing",
    "nwb_io", "nwb_inspect", "nwb_events", "nwb_integrity", "nwb_validate", "nwb_write",
    "compression", "devour", "jaxfne",
    "nwb", "signal", "spikes", "mne",
    "paths", "rsa", "tfr_accumulator", "continuous", "trajectory",
    "permutation", "artifact_repair", "tfr", "artifact_detection", "channel_qc", "filtering",
    "spectral", "connectivity", "spiking", "decoding", "statistics", "rf",
    "analyzers", "metadata", "unit_quality", "onset_fitting", "ontology", "execution",
})

#: The submodules in ``SUBMODULES`` whose third-party dependencies are an optional extra,
#: mapped to that extra's name in ``pyproject.toml``. Each raises ``ImportError`` naming
#: ``pip install jnwb[<extra>]`` when the extra is absent; this table lets a caller that walks
#: ``jnwb.__all__`` know which names may be unavailable without importing them.
OPTIONAL_SUBMODULES: dict[str, str] = {"vis": "vis", "mne": "mne"}

EXPORT_MODULES: dict[str, str] = {
    # paths
    "nwb_fingerprint": "paths",
    # io
    "stream_npz_array": "io",
    # nwb reading, inspection and events (pynwb): deferred so `import jnwb` does not load pynwb,
    # zarr or cupy
    "ContainerTypeContradictionWarning": "nwb_io",
    "MissingRequiredNWBFieldError": "nwb_io",
    "SqueezedAttributeWarning": "nwb_io",
    "nwb_read_io": "nwb_io",
    "open_hdf5_array": "nwb_io",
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
    "temporal_generalization": "decoding",
    "TemporalGeneralizationResult": "decoding",
    "decoder_activation_patterns": "decoding",
    "ActivationPatternsResult": "decoding",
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
    "normalize_series_unit": "nwb_write",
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
    # compression
    "compress_fp32": "compression",
    # nwb integrity and validation
    "RaggedIndexRepair": "nwb_integrity",
    "RaggedIndexReport": "nwb_integrity",
    "RaggedIndexRepairRefused": "nwb_integrity",
    "TableNotFoundError": "nwb_integrity",
    "WaveformBlockReport": "nwb_integrity",
    "check_ragged_indices": "nwb_integrity",
    "check_waveform_blocks": "nwb_integrity",
    "unit_waveforms": "nwb_integrity",
    "repair_ragged_index": "nwb_integrity",
    "LAYERS": "nwb_validate",
    "NWBValidationReport": "nwb_validate",
    "ValidationLayer": "nwb_validate",
    "validate_nwb": "nwb_validate",
    # laminar and laminar_curation
    "vflip": "laminar",
    "vflip_from_lfp": "laminar",
    "label_layers": "laminar",
    "VFlipResult": "laminar",
    "vflip2": "laminar",
    "vflip2_from_lfp": "laminar",
    "VFlip2Result": "laminar",
    "gain_invariant_psd": "laminar",
    "vflip_gi": "laminar",
    "vflip_gi_from_lfp": "laminar",
    "diagnose_vflip_gi": "laminar",
    "VFlipGIDiagnosis": "laminar",
    "VFlipGIResult": "laminar",
    "aperiodic_excess_psd": "laminar",
    "vflip_aperiodic_gi": "laminar",
    "vflip_aperiodic_gi_from_lfp": "laminar",
    "VFlipAperiodicResult": "laminar",
    "xflip": "laminar",
    "XFlipResult": "laminar",
    "zflip": "laminar",
    "ZFlipResult": "laminar",
    "pooled_laminar_contrast": "laminar",
    "PooledLaminarContrastResult": "laminar",
    "resample_to_crossover_grid": "laminar",
    "curate_and_label": "laminar_curation",
    "detect_bad_channels": "laminar_curation",
    "evoked_csd_sink": "laminar_curation",
    "fuse_laminar_anchors": "laminar_curation",
    "interpolate_channel_runs": "laminar_curation",
    "LaminarCurationResult": "laminar_curation",
    "map_peak_channel_to_layer": "laminar_curation",
    # addressing
    "map_peak_channel_to_area": "addressing",
    "classify_layer_from_depth": "addressing",
    "enrich_units_dataframe": "addressing",
    "probe_geometry": "addressing",
    "ProbeGeometry": "addressing",
    # jrsa & rsa
    "jrsa": "jrsa",
    "JRSAResult": "jrsa",
    "rdm": "rsa",
    "rdm_similarity": "rsa",
    # wavemap
    "WaveMAPResult": "wavemap",
    "align_waveforms": "wavemap",
    "normalize_waveforms": "wavemap",
    "wavemap": "wavemap",
    "wavemap_resolution_sweep": "wavemap",
    # physmap
    "PhysMAPResult": "physmap",
    "modality_weights": "physmap",
    "physmap": "physmap",
    "prepare_modality": "physmap",
    # tfr_accumulator
    "TFRAccumulator": "tfr_accumulator",
    "assert_mergeable": "tfr_accumulator",
    # continuous
    "EffectiveRate": "continuous",
    "TickClock": "continuous",
    "derive_tick_clock": "continuous",
    "effective_rate": "continuous",
    "epoch_continuous": "continuous",
    "gaze_departure_onsets": "continuous",
    # trajectory
    "build_time_resolved_matrix": "trajectory",
    "compute_population_trajectory": "trajectory",
    "jpca": "trajectory",
    "JPCAResult": "trajectory",
    "dpca": "trajectory",
    "DPCAResult": "trajectory",
    "factor_analysis": "trajectory",
    "FactorAnalysisResult": "trajectory",
    "subspace_alignment": "trajectory",
    "SubspaceAlignmentResult": "trajectory",
    # permutation
    "permute_labels": "permutation",
    "build_permutation_plan": "permutation",
    "circular_shift_trials": "permutation",
    "trial_block_permutation": "permutation",
    "matched_empty_time_null": "permutation",
    # artifact_repair
    "repair_lfp_trials": "artifact_repair",
    "repair_band_artifacts": "artifact_repair",
    "detect_band_outliers": "artifact_repair",
    "DETECTION_TAILS": "artifact_repair",
    # tfr
    "complex_tfr": "tfr",
    "morlet_wavelet": "tfr",
    "ComplexTFR": "tfr",
    # artifact_detection
    "channel_correlation_matrix": "artifact_detection",
    "bad_channels_from_correlation": "artifact_detection",
    "trial_correlation_matrix": "artifact_detection",
    "bad_trials_single_channel": "artifact_detection",
    "consensus_bad_trials": "artifact_detection",
    "detect_continuous_artifacts": "artifact_detection",
    # filtering
    "bandpass_filter": "filtering",
    "causal_band_envelope": "filtering",
    "notch_filter": "filtering",
    "notch_harmonics": "filtering",
    # spectral
    "to_db": "spectral",
    "aggregate_to_db": "spectral",
    "DB_AGGREGATIONS": "spectral",
    "harmonic_analysis": "spectral",
    "cross_area_coherence": "spectral",
    "partial_coherence": "spectral",
    "coherence_bias_floor": "spectral",
    "spectral_tilt": "spectral",
    "AperiodicFitResult": "spectral",
    "aperiodic_fit": "spectral",
    "band_power": "spectral",
    "relative_power": "spectral",
    "RELATIVE_POWER_MODELS": "spectral",
    "imaginary_coherency": "spectral",
    "wpli": "spectral",
    "PACResult": "spectral",
    "modulation_index": "spectral",
    "mean_vector_length": "spectral",
    "phase_amplitude_coupling": "spectral",
    "match_trials_by_covariates": "spectral",
    "stratify_trials_by_power": "spectral",
    "comodulogram": "spectral",
    "GeneralizedPhaseResult": "spectral",
    "generalized_phase": "spectral",
    "OscillatoryBurstsResult": "spectral",
    "oscillatory_bursts": "spectral",
    "WaveletCoherenceResult": "spectral",
    "wavelet_coherence": "spectral",
    "bipolar_reference": "spectral",
    "laplacian_reference": "spectral",
    "common_average_reference": "spectral",
    "common_median_reference": "spectral",
    # channel_qc
    "ChannelQualityReport": "channel_qc",
    "assess_channel_quality": "channel_qc",
    "CANONICAL_BANDS": "spectral",
    "compute_psd": "spectral",
    "compute_multitaper_psd": "spectral",
    "voltage_curvature_1d": "spectral",
    "current_source_density_1d": "spectral",
    # connectivity
    "spike_mutual_information": "connectivity",
    "network_topology": "connectivity",
    "DirectedResult": "connectivity",
    "as_trials": "connectivity",
    "bin_spikes": "connectivity",
    "granger": "connectivity",
    "granger_spectral": "connectivity",
    "granger_nonparametric": "connectivity",
    "granger_time_reversed": "connectivity",
    "phase_slope_index": "connectivity",
    "transfer_entropy": "connectivity",
    "directed_connectivity": "connectivity",
    "directed_network": "connectivity",
    "communication_subspace": "connectivity",
    "CommunicationSubspaceResult": "connectivity",
    "canonical_correlation": "connectivity",
    "CCAResult": "connectivity",
    # spiking
    "SpikeTrainsCSR": "spiking",
    "compute_response_metrics": "spiking",
    "classify_response_significance": "spiking",
    "phase_locking_index": "spiking",
    "pairwise_phase_consistency": "spiking",
    "gaussian_smooth_rate": "spiking",
    "fleiss_kappa": "spiking",
    "spike_count_correlation": "spiking",
    "noise_correlation": "spiking",
    "fano_factor": "spiking",
    "network_burst_index": "spiking",
    "poisson_hmm": "spiking",
    "PoissonHMMResult": "spiking",
    "point_process_glm": "spiking",
    "PointProcessGLMResult": "spiking",
    "spike_field_coupling": "spiking",
    "SpikeFieldCouplingResult": "spiking",
    "cross_correlogram": "spiking",
    "CrossCorrelogramResult": "spiking",
    "spike_triggered_average": "spiking",
    "SpikeTriggeredAverageResult": "spiking",
    # rf
    "RFMapResult": "rf",
    "fit_rf_gaussian_2d": "rf",
    "map_rf_grid": "rf",
    "map_rf_spikes": "rf",
    "map_rf_continuous": "rf",
    "rf_overlap": "rf",
}


def make_lazy_getattr(
    export_modules: dict[str, str],
    module_name: str,
    module_globals: dict[str, object],
    *,
    package: str | None = None,
    prefix: str = "..",
):
    """Build a ``__getattr__`` resolver for lazy facade re-exports."""
    import importlib

    pkg = package or module_name

    def _lazy_getattr(name: str):
        if name in export_modules:
            import sys

            mod_name = export_modules[name]
            mod = importlib.import_module(f"{prefix}{mod_name}", pkg)
            val = getattr(mod, name)
            module_globals[name] = val
            # Importing .wavemap or .jrsa binds jnwb.<mod_name> to the submodule in
            # jnwb.__dict__; restore the exported callable so jnwb.wavemap / jnwb.jrsa
            # are not shadowed when a facade is accessed first.
            top = sys.modules.get("jnwb")
            if top is not None and mod_name in EXPORT_MODULES and top.__dict__.get(mod_name) is mod:
                top.__dict__[mod_name] = getattr(mod, mod_name)
            return val
        raise AttributeError(f"module {module_name!r} has no attribute {name!r}")

    return _lazy_getattr
