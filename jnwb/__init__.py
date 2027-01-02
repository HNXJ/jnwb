"""
jnwb: dataset-agnostic NWB electrophysiology analysis library.

Provides composable operations for NWB addressing, spikes, LFP, spectral
analysis, statistics, population analysis, decoding, connectivity, laminar
CSD, filtering, QC/artifact handling, and visualization. Experiment-specific
condition codes and hypotheses belong in downstream project code, not here.

    >>> import jnwb
    >>> result = jnwb.jrsa(x1, x2, metric='rsa', stats=True, null='iid')
    >>> jnwb.paths.describe()
"""

__version__ = '0.3.6'
__release_date__ = '2026-12-24'
__author__ = 'Hamed Nejat'
__status__ = 'Beta'

#: Where the agent skills live. They are not in the wheel and are not importable: a skill
#: is read by an agent that is pointed at a directory, and `site-packages` is the worst
#: place to put something that has to be pointed at. Copying the tree under `jnwb/` would
#: also create a second copy of the skills, free to drift from the first. The sdist carries them
#: at its root, which reaches whoever unpacks the tarball and nobody who runs
#: `pip install`, so this pointer is what an installed copy can offer. It names the tag
#: matching this version, not a branch, so the skills found are the ones written against
#: this API.
SKILLS_URL = f'https://github.com/HNXJ/jnwb/tree/v{__version__}/skills'

import importlib
import sys
import types
from pathlib import Path

from ._lazy_exports import EXPORT_MODULES, SUBMODULES

# All public submodules and symbols resolve lazily through __getattr__ below so
# `import jnwb` stays light (tests/test_import_lazy.py).

#: `__version__` is a literal, so two copies carry the same string whether or not they carry
#: the same code. That is how an installed `0.2.5` whose `read_nwb` accepts no `allow_missing`
#: was taken for this one: the string matched and the behaviour did not. `__package_id__` is
#: computed rather than declared -- sha256 over this package's own `.py` sources, keyed by
#: their paths relative to the package root -- and the root comes from `__file__`, so a copy
#: can only ever fingerprint itself. An installed jnwb hashes the files in `site-packages`
#: however many checkouts sit next to it.
#:
#: Sources are hashed as raw bytes, so a copy rewritten to CRLF reports a different id. That
#: is the intended direction: this answers "is this the same copy", and it is allowed to say
#: no to two copies that merely behave alike, never yes to two that differ.
#:
#: Resolved on first access through `__getattr__` below, which keeps it off the import path
#: and out of the import-time budget `test_import_profile_receipt.py` pins.
def _compute_package_id() -> str:
    import hashlib

    package_dir = Path(__file__).resolve().parent
    sources = sorted(
        path for path in package_dir.rglob("*.py") if "__pycache__" not in path.parts
    )
    if not sources:
        # An empty scan hashes to one constant for every copy, so it would report agreement
        # between copies precisely when it had measured neither. Refuse instead.
        raise RuntimeError(
            f"no Python sources under {package_dir}, so this copy of jnwb cannot be "
            f"fingerprinted; __file__ is the only identifier available here"
        )
    digest = hashlib.sha256()
    for path in sources:
        digest.update(path.relative_to(package_dir).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def __getattr__(name: str):
    if name == "__package_id__":
        value = _compute_package_id()
        globals()[name] = value
        return value
    if name in SUBMODULES:
        module = importlib.import_module(f".{name}", __name__)
        globals()[name] = module
        return module
    if name in EXPORT_MODULES:
        mod_name = EXPORT_MODULES[name]
        module = importlib.import_module(f".{mod_name}", __name__)
        value = getattr(module, name)
        globals()[name] = value
        # Importing .jrsa, .physmap or .wavemap binds jnwb.<mod_name> to the submodule in
        # globals(); rebind the exported function so those names stay callable functions.
        if mod_name in EXPORT_MODULES and mod_name != name:
            globals()[mod_name] = getattr(module, mod_name)
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class _JnwbModule(types.ModuleType):
    """Keep top-level callable exports (`jrsa`, `physmap`, `wavemap`) bound as functions."""

    def __setattr__(self, name: str, value) -> None:
        if name in ("jrsa", "physmap", "wavemap") and isinstance(value, types.ModuleType):
            fn = getattr(value, name, None)
            if callable(fn):
                value = fn
        super().__setattr__(name, value)


_self_mod = sys.modules.get(__name__)
if _self_mod is not None and not isinstance(_self_mod, _JnwbModule):
    _self_mod.__class__ = _JnwbModule
del _self_mod

# Export main classes and functions
__all__ = [
    # JRSA & RSA
    'jrsa',
    'JRSAResult',
    'rdm',
    'rdm_similarity',
    'crossnobis_rdm',
    'CrossnobisRDMResult',
    'rsa_noise_ceiling',
    'RSANoiseCeilingResult',
    'centered_kernel_alignment',
    'CKAResult',

    # Core ontology objects (immutable, stable)
    'Query',
    'Dataset',
    'AlignedDataset',
    'Alignment',
    'EpochCollection',
    'Question',
    'Preflight',
    'preflight',
    'Result',
    'Interpretation',
    'Figure',
    'Provenance',
    'Lineage',

    # Path resolution
    'paths',
    'nwb_fingerprint',

    # I/O and streaming
    'io',
    'stream_npz_array',

    # TFR accumulation / compression
    'TFRAccumulator',
    'assert_mergeable',
    'compress_fp32',
    'devour',
    'jaxfne',
    'inspect',
    'unit_spike_times',
    'acquisition_channel',
    'resolve_acquisition',
    'NWBInspectError',
    'AmbiguousAcquisitionError',
    'AmbiguousLayoutError',
    'AcquisitionNotFoundError',
    'ChannelIndexError',
    'UnitNotFoundError',
    'MissingRequiredNWBFieldError',
    'read_nwb',
    'nwb_read_io',
    'SqueezedAttributeWarning',
    'ContainerTypeContradictionWarning',
    'events',
    'event_onsets',
    'edges_near_events',
    'EventTable',
    'resolve_interval_table',
    'NWBEventError',
    'AmbiguousIntervalTableError',
    'IntervalTableNotFoundError',
    'ColumnNotFoundError',
    'InvalidOnsetValueError',
    'check_ragged_indices',
    'check_waveform_blocks',
    'unit_waveforms',
    'repair_ragged_index',
    'RaggedIndexReport',
    'RaggedIndexRepair',
    'RaggedIndexRepairRefused',
    'TableNotFoundError',
    'WaveformBlockReport',
    'validate_nwb',
    'NWBValidationReport',
    'LAYERS',
    'ValidationLayer',
    'verify_nwb',
    'write_nwb',
    'transform_nwb',
    'repair_nwb',
    'normalize_series_unit',
    'NWBMutationError',
    'NWBVerificationError',
    'AmbiguousMappingError',
    'UnidentifiableRepairError',
    'UndeclaredUnitError',
    'epoch_continuous',
    'TickClock',
    'derive_tick_clock',
    'EffectiveRate',
    'effective_rate',
    'gaze_departure_onsets',

    # Addressing
    'map_peak_channel_to_area',
    'classify_layer_from_depth',
    'enrich_units_dataframe',
    'probe_geometry',
    'ProbeGeometry',

    # Laminar
    'vflip',
    'vflip_from_lfp',
    'label_layers',
    'VFlipResult',
    'vflip2',
    'vflip2_from_lfp',
    'VFlip2Result',
    'gain_invariant_psd',
    'vflip_gi',
    'vflip_gi_from_lfp',
    'diagnose_vflip_gi',
    'VFlipGIDiagnosis',
    'VFlipGIResult',
    'aperiodic_excess_psd',
    'vflip_aperiodic_gi',
    'vflip_aperiodic_gi_from_lfp',
    'VFlipAperiodicResult',
    'pooled_laminar_contrast',
    'PooledLaminarContrastResult',
    'kernel_csd',
    'KernelCSDResult',
    'resample_to_crossover_grid',
    'xflip',
    'XFlipResult',
    'zflip',
    'ZFlipResult',
    'curate_and_label',
    'detect_bad_channels',
    'evoked_csd_sink',
    'fuse_laminar_anchors',
    'interpolate_channel_runs',
    'LaminarCurationResult',
    'map_peak_channel_to_layer',

    # Analyzers
    'TFRAnalyzer',
    'UnitAnalyzer',
    'PopulationAnalyzer',
    'StatisticalAnalysis',
    'clopper_pearson',
    'exact_sign_flip',
    'mann_whitney_p_floor',
    'fdr_correct',
    'fires_in_window',
    'fire_indicator',
    'paired_fire_prob_test',
    'rate_in_window',
    'shuffle_pvalue_paired',
    'shuffle_pvalue_unpaired',
    'cluster_permutation_test',
    'detect_trial_cycles',
    'assign_subblock_quartiles',
    'shuffle_r2_ci',
    'cross_modal_comparison',
    'effective_sample_size',

    # Visual QC
    'visual_qc',

    # Trajectory
    'build_time_resolved_matrix',
    'compute_population_trajectory',
    'jpca',
    'JPCAResult',
    'dpca',
    'DPCAResult',
    'factor_analysis',
    'FactorAnalysisResult',
    'FisherInformationResult',
    'gpfa',
    'GPFAResult',
    'intrinsic_dimensionality',
    'IntrinsicDimensionalityResult',
    'dynamic_mode_decomposition',
    'TCAResult',
    'tensor_component_analysis',
    'DMDResult',
    'subspace_alignment',
    'SubspaceAlignmentResult',
    'cross_validated_pca',
    'CrossValidatedPCAResult',
    'trajectory_tangling',
    'TrajectoryTanglingResult',
    'ged',
    'GEDResult',

    # Permutation / null construction
    'permute_labels',
    'build_permutation_plan',
    'circular_shift_trials',
    'trial_block_permutation',
    'matched_empty_time_null',

    # Artifact detection/repair
    'repair_lfp_trials',
    'repair_band_artifacts',
    'detect_band_outliers',
    'DETECTION_TAILS',
    'channel_correlation_matrix',
    'bad_channels_from_correlation',
    'trial_correlation_matrix',
    'bad_trials_single_channel',
    'consensus_bad_trials',
    'detect_continuous_artifacts',

    # Onset-latency fitting
    'causal_exp_smooth',
    'causal_gaussian_smooth',
    'fit_exponential_onset',
    'onset_model',

    # Unit/electrode metadata, QC, census
    'get_all_units_metadata',
    'classify_unit_quality',
    'unit_census_report',
    'get_snr_analysis',
    'electrode_inventory',
    'filter_by_criteria',
    'audit_units',
    'audit_electrodes',
    'assign_quality_tier',
    'units_table',

    # Unit quality measures
    'waveform_features',
    'waveform_halfwidth',
    'repolarization_slope',
    'waveform_spread',
    'amplitude_cutoff',
    'waveform_snr',
    'waveform_flatness',
    'spatial_derivative_sharpness',
    'presence_ratio',
    'isi_cv',
    'refractory_contamination',
    'screen_units_against_labels',

    # Waveform clustering (WaveMAP; UMAP and Louvain need the wavemap extra)
    'WaveMAPResult',
    'align_waveforms',
    'amplitude_envelope_correlation',
    'normalize_waveforms',
    'wavemap',
    'wavemap_resolution_sweep',

    # Multimodal cell-type graph (PhysMAP; the graph and Louvain need the wavemap extra)
    'PhysMAPResult',
    'modality_weights',
    'physmap',
    'prepare_modality',

    # Digital filtering
    'bandpass_filter',
    'causal_band_envelope',
    'notch_filter',
    'notch_harmonics',

    # Spectral analysis
    'to_db',
    'aggregate_to_db',
    'DB_AGGREGATIONS',
    'harmonic_analysis',
    'cross_area_coherence',
    'partial_coherence',
    'coherence_bias_floor',
    'spectral_tilt',
    'AperiodicFitResult',
    'aperiodic_fit',
    'band_power',
    'relative_power',
    'RELATIVE_POWER_MODELS',
    'imaginary_coherency',
    'wpli',
    'PACResult',
    'modulation_index',
    'mean_vector_length',
    'phase_amplitude_coupling',
    'match_trials_by_covariates',
    'stratify_trials_by_power',
    'comodulogram',
    'GeneralizedPhaseResult',
    'generalized_phase',
    'OscillatoryBurstsResult',
    'oscillatory_bursts',
    'WaveletCoherenceResult',
    'wavelet_coherence',
    'CycleByCycleResult',
    'cycle_by_cycle',
    'BicoherenceResult',
    'bicoherence',
    'IRASAResult',
    'irasa',
    'SSDResult',
    'ssd',
    'ITPCResult',
    'inter_trial_phase_coherence',
    'MultiscaleEntropyResult',
    'multiscale_entropy',
    'DFAResult',
    'detrended_fluctuation_analysis',
    'LZComplexityResult',
    'lempel_ziv_complexity',
    'RecurrenceQuantificationResult',
    'recurrence_quantification',
    'PermutationEntropyResult',
    'permutation_entropy',
    'bipolar_reference',
    'laplacian_reference',
    'common_average_reference',
    'common_median_reference',
    'ChannelQualityReport',
    'assess_channel_quality',
    'CANONICAL_BANDS',
    'compute_psd',
    'compute_multitaper_psd',
    'voltage_curvature_1d',
    'current_source_density_1d',
    'complex_tfr',
    'morlet_wavelet',
    'ComplexTFR',

    # Functional connectivity
    'spike_mutual_information',
    'network_topology',
    'DirectedResult',
    'as_trials',
    'bin_spikes',
    'SpikeTrainsCSR',
    'granger',
    'granger_spectral',
    'granger_nonparametric',
    'granger_time_reversed',
    'phase_slope_index',
    'transfer_entropy',
    'directed_connectivity',
    'directed_network',
    'communication_subspace',
    'CommunicationSubspaceResult',
    'canonical_correlation',
    'CCAResult',
    'multiset_cca',
    'MultisetCCAResult',
    'gaussian_copula_mi',
    'GaussianCopulaMIResult',
    'partial_information_decomposition',
    'PIDResult',
    'cross_frequency_directionality',
    'CrossFrequencyDirectionalityResult',
    'partial_directed_coherence',
    'PDCResult',
    'convergent_cross_mapping',
    'CCMResult',
    'kuramoto_metastability',
    'KuramotoMetastabilityResult',

    # Population decoding
    'majority_baseline',
    'fold_majority_baseline',
    'nested_cv_linear_svm',
    'assign_outer_folds',
    'build_inner_validation_partitions',
    'build_representation_ladder',
    'temporal_generalization',
    'TemporalGeneralizationResult',
    'temporal_response_function',
    'TRFResult',
    'decoder_activation_patterns',
    'ActivationPatternsResult',
    'AmplitudeEnvelopeCorrelationResult',
    'ccgp',
    'CCGPResult',

    # Spiking response metrics
    'open_hdf5_array',
    'compute_response_metrics',
    'classify_response_significance',
    'phase_locking_index',
    'pairwise_phase_consistency',
    'gaussian_smooth_rate',
    'fleiss_kappa',
    'spike_count_correlation',
    'noise_correlation',
    'fano_factor',
    'network_burst_index',
    'poisson_hmm',
    'PoissonHMMResult',
    'point_process_glm',
    'PointProcessGLMResult',
    'spike_field_coupling',
    'SpikeFieldCouplingResult',
    'cross_correlogram',
    'CrossCorrelogramResult',
    'spike_triggered_average',
    'SpikeTriggeredAverageResult',
    'spike_train_distance',
    'SpikeTrainDistanceResult',
    'population_coupling',
    'PopulationCouplingResult',
    'intrinsic_timescale',
    'IntrinsicTimescaleResult',
    'branching_ratio',
    'BranchingRatioResult',
    'neuronal_avalanches',
    'AvalancheResult',
    'detect_cell_assemblies',
    'CellAssembliesResult',
    'mean_matched_fano_factor',
    'MeanMatchedFanoResult',
    'spike_regularity_and_bursts',
    'SpikeRegularityResult',

    # Receptive field mapping
    'rf',
    'RFMapResult',
    'fit_rf_gaussian_2d',
    'fisher_information',
    'map_rf_grid',
    'map_rf_spikes',
    'map_rf_continuous',
    'rf_overlap',

    # Execution records and result cache
    'ExecutionRecord',
    'cache_key',
    'cache_store',
    'cache_load',
    'cache_clear',

    # Plotting utilities (matplotlib legacy and pure Plotly engine)
    'setup_vector_graphics',
    'apply_tight_auto_axis',
    'save_figure_suite',
    'resample_onsets',
    'raster_psth',
    'vis',
    'mne',

    # Logical namespace facades
    'nwb',
    'signal',
    'spikes',

    # Where to find the agent skills, which ship in the sdist and not in the wheel
    'SKILLS_URL',
]


def __dir__() -> list[str]:
    # `__package_id__` is resolved lazily, so it is absent from `globals()` until something
    # asks for it. Naming it here makes it discoverable before that first access.
    return sorted(set(globals()) | set(__all__) | {'__package_id__'})
