# Complete API Reference

All 395 core functions, classes, and constants exported in the top-level jnwb namespace.

> Generated from `jnwb.__all__`, `inspect.signature`, and runtime docstrings. Do not edit by hand — run `python scripts/generate_api_md.py --write`.

## Module: jnwb

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.CANONICAL_BANDS | constant | dict |
| jnwb.DB_AGGREGATIONS | constant | tuple |
| jnwb.DETECTION_TAILS | constant | tuple |
| jnwb.LAYERS | constant | tuple |
| jnwb.RELATIVE_POWER_MODELS | constant | tuple |
| jnwb.SKILLS_URL | constant | str |
| jnwb.devour | module | *Convert array, MATLAB, and MNE electrophysiology data to NWB via ``jnwb.write_nwb``.* |
| jnwb.io | module | *Streaming array slice reader for NPZ archives without full-file RAM allocation.* |
| jnwb.jaxfne | module | *Bidirectional bridge between duck-typed simulation views and validated NWB files.* |
| jnwb.mne | module | *First-class MNE-Python interoperability and direct ``jnwb`` analysis wrappers.* |
| jnwb.nwb | module | *Logical NWB namespace facade (`jnwb.nwb`).* |
| jnwb.paths | module | *Central path resolution for jnwb.* |
| jnwb.rf | module | *Dataset-agnostic spatial and spatiotemporal receptive field (RF) mapping.* |
| jnwb.signal | module | *Logical signal-processing namespace facade (`jnwb.signal`).* |
| jnwb.spikes | module | *Logical spiking namespace facade (`jnwb.spikes`).* |
| jnwb.vis | module | *jnwb.vis -- Publication-grade electrophysiology visualization engine in pure Plotly.* |
| jnwb.visual_qc | module | *Visual quality control and multi-session inspection.* |

## Module: jnwb.addressing

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.ProbeGeometry | class | *Extracted contact geometry and spatial properties for an electrode array.* |
| jnwb.classify_layer_from_depth | function | `(peak_channel_id: float, electrodes_df: pandas.DataFrame, *, depth_unit: str | None = None, threshold: float | None = None, threshold_unit: str | None = None, depth_axis: str | None = None, shallow_end: str | None = None) -> str`<br>*Classify a unit's geometric depth class from electrode z depth.* |
| jnwb.enrich_units_dataframe | function | `(units_df: pandas.DataFrame, electrodes_df: pandas.DataFrame | None, *, channel_col: str | None = None, depth_unit: str | None = None, threshold: float | None = None, threshold_unit: str | None = None, depth_axis: str | None = None, shallow_end: str | None = None, stable_threshold: float = 1.0, stable_labels: Collection[str] = ('good', 'sua', 'single', 'stable', 'clean')) -> pandas.DataFrame`<br>*Enrich units DataFrame with standardized area, depth class, and quality flags.* |
| jnwb.map_peak_channel_to_area | function | `(peak_channel_id: float, electrodes_df: pandas.DataFrame) -> str | None`<br>*Map peak channel ID to brain area location.* |
| jnwb.probe_geometry | function | `(electrodes_table: typing.Any, *, probe_name: str | None = None, units: str = 'um', nominal_pitch: float | None = None, pitch_tolerance: float = 0.1, strict_linear: bool = False, stagger_tolerance_um: float = 100.0) -> jnwb.addressing.ProbeGeometry`<br>*Extract contact geometry, linear ordering, and spacing from electrode coordinates.* |

## Module: jnwb.analyzers

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.PopulationAnalyzer | class | *Population-Level Statistics.* |
| jnwb.TFRAnalyzer | class | *Time-Frequency Representation Analysis.* |
| jnwb.UnitAnalyzer | class | *Single-Unit Spike Analysis.* |

## Module: jnwb.artifact_detection

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.bad_channels_from_correlation | function | `(corr: np.ndarray, z_thresh: float = 5.0) -> Tuple[np.ndarray, np.ndarray, np.ndarray]`<br>*corr: (n_ch, n_ch). Returns (bad_mask, summary_per_channel, z_per_channel).* |
| jnwb.bad_trials_single_channel | function | `(trial_waveforms: np.ndarray, corr_z_thresh: float = 5.0, amp_z_thresh: float = 5.0, *, mode: str = 'correlation', demean: bool = False) -> Tuple[np.ndarray, np.ndarray, np.ndarray]`<br>*trial_waveforms: (n_trials, n_times), single GOOD channel.* |
| jnwb.channel_correlation_matrix | function | `(data_ch_by_time: np.ndarray) -> np.ndarray`<br>*data_ch_by_time: (n_channels, n_samples). Returns (n_channels, n_channels) Pearson corr.* |
| jnwb.consensus_bad_trials | function | `(per_channel_flags: np.ndarray, min_frac_channels: float = 0.5) -> Tuple[np.ndarray, np.ndarray]`<br>*per_channel_flags: (n_good_channels, n_trials) bool. A trial is excluded only if flagged on at least `min_frac_channels` of the good channels independently -- the cross-channel- consensus requirement (real artifacts are shared events, not one channel's quirk).* |
| jnwb.detect_continuous_artifacts | function | `(data: np.ndarray, fs: float, *, bad_channel_mask: Optional[np.ndarray] = None, z_thresh: float = 6.0, pad_ms: float = 40.0, merge_gap_ms: float = 100.0, use_derivative: bool = False) -> Dict[str, Any]`<br>*Detect cross-channel transient artifacts on continuous ``(n_channels, n_samples)`` LFP.* |
| jnwb.trial_correlation_matrix | function | `(trial_waveforms: np.ndarray) -> np.ndarray`<br>*trial_waveforms: (n_trials, n_times), single channel. Returns (n_trials, n_trials) corr.* |

## Module: jnwb.artifact_repair

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.detect_band_outliers | function | `(band_trace, z_thresh = 6.0, sided = 'upper', *, donor_mask = None, transform: str = 'linear')`<br>*Flag (trial, time) cells whose power departs from the cross-trial trend.* |
| jnwb.repair_band_artifacts | function | `(power, freqs_hz = <required>, band_ranges_hz = None, z_thresh = 6.0, sided = 'upper', max_trial_fraction = None, *, freqs = <required>, band_ranges = None, groups = None, donor_mask = None, action = 'substitute', transform: str = 'linear')`<br>*Per-band, cross-trial-median substitution of sparse single-trial TFR power spikes.* |
| jnwb.repair_lfp_trials | function | `(segments, times_ms = None, z_thresh = 6.0, exclude_window_ms = None, reward_window_ms = None, min_trials = 5, max_trial_fraction = 0.5, *, groups = None, donor_mask = None, action = 'substitute')`<br>*Cross-channel-synchrony detection + cross-trial-median substitution.* |

## Module: jnwb.channel_qc

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.ChannelQualityReport | class | *Per-channel quality metrics, criterion flags, and composite masks.* |
| jnwb.assess_channel_quality | function | `(data: np.ndarray, fs: float, *, probe_geometry: Any = None, channel_order: Optional[np.ndarray] = None, bad_channel_mask: Optional[np.ndarray] = None, line_freq_hz: Optional[float] = None, flatline_run_s: float = 0.5, clip_fraction_thresh: float = 0.01, bridged_corr_thresh: float = 0.995, bridged_diff_ratio: float = 0.05, line_noise_ratio_thresh: float = 10.0, neighbor_contacts: int = 2, min_neighbor_corr_z: float = -3.5, max_power_z: float = 3.5, power_band_hz: Optional[Tuple[float, float]] = None, correlation_fs_hz: float = 250.0, nperseg: Optional[int] = None) -> ChannelQualityReport`<br>*Assess multichannel LFP quality across six ordered physical and statistical criteria.* |

## Module: jnwb.compression

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.compress_fp32 | function | `(src: str | Path, dst: str | Path | None = None, *, drop_convolved: bool | None = None, verify: bool = True, n_check: int = 200000, overwrite: bool = False, select: list[str], paths: Sequence[str]) -> dict`<br>*Compress one NWB file: cast ``select=`` to float32, recompress ``paths=``, compact.* |

## Module: jnwb.connectivity

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.AmplitudeEnvelopeCorrelationResult | class | *Structured result of :func:`amplitude_envelope_correlation`.* |
| jnwb.CCAResult | class | *Result of :func:`canonical_correlation`.* |
| jnwb.CCMResult | class | *Structured result of :func:`convergent_cross_mapping`.* |
| jnwb.CommunicationSubspaceResult | class | *Result of :func:`communication_subspace`.* |
| jnwb.CrossFrequencyDirectionalityResult | class | *Structured result of :func:`cross_frequency_directionality`.* |
| jnwb.DirectedResult | class | *Uniform return type for every directed connectivity estimator.* |
| jnwb.GaussianCopulaMIResult | class | *Structured result of :func:`gaussian_copula_mi`.* |
| jnwb.KuramotoMetastabilityResult | class | *Structured result of :func:`kuramoto_metastability`.* |
| jnwb.MultisetCCAResult | class | *Structured result of :func:`multiset_cca`.* |
| jnwb.PDCResult | class | *Result of :func:`partial_directed_coherence`.* |
| jnwb.PIDResult | class | *Structured result of :func:`partial_information_decomposition`.* |
| jnwb.amplitude_envelope_correlation | function | `(data: Any, *, fs: float, band_hz: tuple[float, float], orthogonalize: bool = True, envelope_transform: str = 'linear', filter_order: int = 4, edge_trim_s: float = 0.0, n_surrogates: int, surrogate_method: str = 'auto', min_shift_s: float | None = None, fdr_alpha: float = 0.05, rng: RNGLike = 42, signal_class: Any = _OMITTED) -> AmplitudeEnvelopeCorrelationResult`<br>*Compute raw and orthogonalized amplitude-envelope correlation (Hipp et al., 2012).* |
| jnwb.as_trials | function | `(X, time_axis: int = -1, name: str = 'X', allow_ragged: bool = True) -> np.ndarray`<br>*Normalize any supported signal container to a ``(n_trials, n_times)`` float array.* |
| jnwb.bin_spikes | function | `(spike_times, window_s: Optional[Tuple[float, float]] = None, bin_ms: float = 10.0, trial_starts: Optional[Sequence[float]] = None, output: str = 'count', return_centers: bool = False, *, window: Optional[Tuple[float, float]] = None, bin_size_ms: Any = 10.0, label: Literal['center', 'right'] = 'center', dtype: Any = None)`<br>*Bridge spike data into the ``(n_trials, n_bins)`` contract used by every estimator.* |
| jnwb.canonical_correlation | function | `(X: np.ndarray, Y: np.ndarray, *, n_components: Optional[int] = None, ridge_x: Optional[float] = None, ridge_y: Optional[float] = None, ridge_grid: Optional[Sequence[float]] = None, n_folds: int = 5, groups: Optional[np.ndarray] = None, standardize: bool = False, n_surrogates: int, surrogate_method: str = 'circular_shift', rng: RNGLike = 42, signal_class: Union[str, Tuple[str, str]] = _OMITTED) -> CCAResult`<br>*Estimate symmetric shared linear subspaces via regularized CV-CCA.* |
| jnwb.communication_subspace | function | `(X: np.ndarray, Y: np.ndarray, *, max_rank: Optional[int] = None, n_folds: int = 5, ridge_grid: Optional[Sequence[float]] = None, groups: Optional[np.ndarray] = None, n_surrogates: int, surrogate_method: str = 'circular_shift', rng: RNGLike = 42, signal_class: Union[str, Tuple[str, str]] = _OMITTED) -> CommunicationSubspaceResult`<br>*Estimate a low-dimensional predictive communication subspace from ``X`` to ``Y``.* |
| jnwb.convergent_cross_mapping | function | `(x: Any, y: Any, *, embed_dim: int = 3, delay: int = 1, library_sizes: Sequence[int] | np.ndarray | None = None, n_lib_samples: int = 20, theiler_radius: int | None = None, null_method: str, n_surrogates: int, rng: RNGLike = 42, signal_class: Any = _OMITTED) -> CCMResult`<br>*Estimate nonlinear directional coupling via Convergent Cross Mapping (CCM).* |
| jnwb.cross_frequency_directionality | function | `(signal_phase: Any, fs: float, phase_band_hz: tuple[float, float], amp_band_hz: tuple[float, float], *, signal_amp: Any = None, nperseg: int | None = None, noverlap: int | None = None, filter_order: int = 4, edge_trim_samples: int = 0, n_surrogates: int, surrogate_method: str = 'time_shift', rng: RNGLike = 42, signal_class: Any = _OMITTED) -> CrossFrequencyDirectionalityResult`<br>*Estimate Cross-Frequency Directionality (Jiang et al., 2015).* |
| jnwb.directed_connectivity | function | `(X, Y, method: str = 'granger', **kwargs) -> DirectedResult`<br>*One entry point for every estimator in ``DIRECTED_METHODS``.* |
| jnwb.directed_network | function | `(signals, method: str = 'granger', labels: Optional[Sequence[str]] = None, fdr: bool = True, fdr_method: str = 'bh', n_jobs: int = 1, *, conditional: bool = False, signal_class: str = _OMITTED, **kwargs) -> Dict[str, Any]`<br>*All-pairs directed connectivity over N nodes.* |
| jnwb.gaussian_copula_mi | function | `(x: Any, y: Any, *, z: Any = None, y_type: str = 'continuous', bias_correct: bool = True, n_surrogates: int, surrogate_method: str = 'row_shuffle', groups: Any = None, rng: RNGLike = 42, signal_class: Any = _OMITTED) -> GaussianCopulaMIResult`<br>*Compute multivariate Gaussian-Copula Mutual Information (Ince et al., 2017).* |
| jnwb.granger | function | `(X, Y, order: Union[int, str] = 'auto', max_lag: int = 20, criterion: str = 'bic', Z = None, ridge: float = 0.0, detrend: Optional[str] = 'zscore', n_surrogates: int = 0, rng: RNGLike = 0, time_axis: int = -1, *, signal_class: Union[str, Tuple[str, str]] = _OMITTED, seed: Any = 0, device: str = 'cpu') -> DirectedResult`<br>*Bivariate or conditional Granger causality between two arbitrary signals.* |
| jnwb.granger_nonparametric | function | `(X, Y, *, fs: float, bands_hz = <required>, n_freqs: int = 256, n_surrogates: int = 0, rng: RNGLike = 0, detrend: Optional[str] = 'zscore', time_axis: int = -1, signal_class: Union[str, Tuple[str, str]] = _OMITTED, seed: Any = 0, bands: Any = <required>) -> DirectedResult`<br>*Frequency-resolved Granger causality by spectral factorization, with no fitted model.* |
| jnwb.granger_spectral | function | `(X, Y, fs: float, order: Union[int, str] = 'auto', max_lag: int = 20, criterion: str = 'bic', n_freqs: int = 256, bands_hz: Union[str, Dict[str, Tuple[float, float]], Tuple[float, float], None] = None, ridge: float = 0.0, detrend: Optional[str] = 'zscore', n_surrogates: int = 0, rng: RNGLike = 0, time_axis: int = -1, *, signal_class: Union[str, Tuple[str, str]] = _OMITTED, seed: Any = 0, bands: Any = None) -> DirectedResult`<br>*Frequency-resolved Granger causality (Geweke, 1982) — directionality per band.* |
| jnwb.granger_time_reversed | function | `(X, Y, *, order: int, n_surrogates: int = 0, rng: RNGLike = 0, detrend: Optional[str] = 'zscore', time_axis: int = -1, signal_class: Union[str, Tuple[str, str]] = _OMITTED, seed: Any = 0) -> DirectedResult`<br>*Time-reversed Granger control: a directed claim needs the net flow to change sign under reversal.* |
| jnwb.kuramoto_metastability | function | `(data: Any, *, fs: float | None = None, band_hz: tuple[float, float] | None = None, input_type: str = 'signal', groups: Any | None = None, filter_order: int = 4, edge_trim_s: float = 0.0, null_method: str, n_surrogates: int, rng: RNGLike = 42, signal_class: str | None = _OMITTED) -> KuramotoMetastabilityResult`<br>*Compute Kuramoto synchrony, metastability, and optional chimera index.* |
| jnwb.multiset_cca | function | `(views: Sequence[np.ndarray] | np.ndarray, *, n_components: int | None = None, ridge: float | None = None, ridge_grid: Sequence[float] | None = None, n_folds: int = 5, groups: np.ndarray | None = None, standardize: bool = False, n_surrogates: int, surrogate_method: str = 'circular_shift', rng: RNGLike = 42, signal_class: Any = _OMITTED) -> MultisetCCAResult`<br>*Estimate shared linear dimensions across ``M >= 2`` views via MAXVAR GCCA.* |
| jnwb.network_topology | function | `(adjacency_matrix: np.ndarray, threshold: float = 0.3) -> Dict[str, Union[float, int, List[int]]]`<br>*Compute network graph metrics from a correlation or Granger causality matrix.* |
| jnwb.partial_directed_coherence | function | `(data: Any, *, fs: float, order: Union[int, str] = 'auto', max_order: int = 10, criterion: str = 'bic', n_freqs: int = 256, bands_hz: Optional[Dict[str, Tuple[float, float]]] = None, normalization: str = 'generalized', ridge: float = 0.0, detrend: bool = True, n_surrogates: int, surrogate_method: str = 'circular_shift', rng: RNGLike = 42, signal_class: Any = _OMITTED) -> PDCResult`<br>*Compute multivariate Partial Directed Coherence (PDC/gPDC) and DTF/gDTF.* |
| jnwb.partial_information_decomposition | function | `(x1: Any, x2: Any, y: Any, *, y_type: str = 'continuous', bias_correct: bool = True, n_surrogates: int, surrogate_method: str = 'row_shuffle', groups: Any = None, rng: RNGLike = 42, signal_class: Any = _OMITTED) -> PIDResult`<br>*Compute Gaussian-Copula Minimum Mutual Information PID (MMI-PID).* |
| jnwb.phase_slope_index | function | `(X, Y, fs: float, bands_hz: Union[str, Dict[str, Tuple[float, float]], Tuple[float, float], None] = None, nperseg: Optional[int] = None, noverlap: Optional[int] = None, window: str = 'hann', detrend: Optional[str] = 'demean', jackknife: bool = True, n_surrogates: int = 0, rng: RNGLike = 0, time_axis: int = -1, *, signal_class: Union[str, Tuple[str, str]] = _OMITTED, seed: Any = 0, bands: Any = None) -> DirectedResult`<br>*Phase Slope Index (Nolte et al., 2008) — which signal leads in phase.* |
| jnwb.spike_mutual_information | function | `(spike_times1: np.ndarray, spike_times2: np.ndarray, time_window_s: Optional[Tuple[float, float]] = None, bin_ms: float = 10.0, estimator: str = 'binary_occupancy', *, time_window: Optional[Tuple[float, float]] = None, bin_size_ms: Any = 10.0) -> float`<br>*Compute Shannon Mutual Information (MI) between two binned spike trains.* |
| jnwb.transfer_entropy | function | `(X, Y, k: int = 1, l: int = 1, delay: int = 1, estimator: str = 'quantile', bins: int = 4, symbolic_order: int = 3, bias_correction: Optional[str] = 'mm', n_surrogates: int = 200, rng: RNGLike = 0, detrend: Optional[str] = None, time_axis: int = -1, *, signal_class: Union[str, Tuple[str, str]] = _OMITTED, seed: Any = 0) -> DirectedResult`<br>*Transfer entropy — model-free, nonlinear, directed predictive information, in bits.* |

## Module: jnwb.continuous

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.EffectiveRate | class | *Evidence on the rate a stream was sampled at, returned by `effective_rate`.* |
| jnwb.TickClock | class | *Map from timestamp ticks to seconds on a spike clock, built by `derive_tick_clock`.* |
| jnwb.derive_tick_clock | function | `(tick_segments: Sequence[np.ndarray], spike_times) -> TickClock`<br>*Derive the map from acquisition ticks to spike-clock seconds from one recording.* |
| jnwb.effective_rate | function | `(data: np.ndarray | Sequence[float], fs: float = <required>, *, rate: Any = <required>) -> EffectiveRate`<br>*Measure whether a stream repeats samples as if it were held from a lower rate.* |
| jnwb.epoch_continuous | function | `(data: np.ndarray, onsets: np.ndarray | Sequence[float], *, win_s: tuple[float, float], fs: float, start_s: float = 0.0, onset_unit: OnsetUnit = 'seconds', boundary_policy: BoundaryPolicy = 'nan', return_indices: bool = False) -> tuple[np.ndarray, np.ndarray] | tuple[np.ndarray, np.ndarray, np.ndarray]`<br>*Extract fixed-duration epochs from a continuous signal aligned to event onsets.* |
| jnwb.gaze_departure_onsets | function | `(gaze: np.ndarray | Sequence[float], fs: float = <required>, trial_starts: np.ndarray | Sequence[float] = <required>, *, baseline_window_s: tuple[float, float], reference_trials: np.ndarray | Sequence[int], envelope_percentile: float = 99.5, hold_s: float = 0.025, walkback_fraction: float = 0.5, rate: Any = <required>) -> np.ndarray`<br>*Find, per trial, the time the gaze leaves its baseline position.* |

## Module: jnwb.decoding

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.ActivationPatternsResult | class | *Result of :func:`decoder_activation_patterns`.* |
| jnwb.CCGPResult | class | *Structured result of :func:`jnwb.ccgp`.* |
| jnwb.FisherInformationResult | class | *Structured result of :func:`fisher_information`.* |
| jnwb.TRFResult | class | *Structured result of :func:`temporal_response_function`.* |
| jnwb.TemporalGeneralizationResult | class | *Result of :func:`temporal_generalization`.* |
| jnwb.assign_outer_folds | function | `(trials: pd.DataFrame, *, analysis_cols: tuple = ('session', 'analysis', 'slot_key'), group_col: str = 'cycle') -> pd.DataFrame`<br>*Assign deterministic leave-one-group-out outer folds without touching features.* |
| jnwb.build_inner_validation_partitions | function | `(outer_trials: pd.DataFrame, *, analysis_cols: tuple = ('session', 'analysis', 'slot_key')) -> pd.DataFrame`<br>*Build nested inner train/validation partitions from outer-training groups.* |
| jnwb.build_representation_ladder | function | `(raster: np.ndarray, *, modality: str = 'SPK', spatial_axis_metadata: Union[Mapping[str, object], None] = None) -> Dict[str, object]`<br>*Return R0/R1/R2 representation contracts without fitting a model.* |
| jnwb.ccgp | function | `(X: Any, dichotomy: Any, conditions: Any, *, null_method: str, n_surrogates: int, ridge: float = 1.0, standardize: bool = True, rng: RNGLike = 42, signal_class: Any = _OMITTED) -> CCGPResult`<br>*Compute Cross-Condition Generalization Performance (CCGP) and Parallelism Score.* |
| jnwb.decoder_activation_patterns | function | `(X: np.ndarray, weights: np.ndarray, *, standardize: bool = False, rcond: float = 1e-12, n_bootstrap: int = 0, ci_level: float = 0.95, groups: Union[np.ndarray, None] = None, rng: RNGLike = 42, signal_class: str = _OMITTED) -> ActivationPatternsResult`<br>*Transform linear backward decoder weights into interpretable forward activation patterns.* |
| jnwb.fisher_information | function | `(X: Any, labels: Any, *, delta_s: float = 1.0, shrinkage: str | float = 'none', subset_sizes: Any = None, n_subsets: int = 20, n_permutations: int, ci_level: float = 0.95, rng: RNGLike = 42, signal_class: Any = _OMITTED) -> FisherInformationResult`<br>*Estimate bias-corrected linear Fisher information between two conditions.* |
| jnwb.fold_majority_baseline | function | `(y_train: np.ndarray, y_test: np.ndarray) -> float`<br>*Accuracy of predicting the training-fold majority class on the held-out fold.* |
| jnwb.majority_baseline | function | `(labels: np.ndarray) -> float`<br>*Accuracy of always predicting the most frequent class in ``labels``.* |
| jnwb.nested_cv_linear_svm | function | `(X: np.ndarray, labels: np.ndarray, n_splits: int, rng: RNGLike = 42, *, groups: Union[np.ndarray, None] = None) -> Dict[str, Union[float, np.ndarray, dict, str]]`<br>*Outer stratified CV; inner GridSearchCV for C. No synthetic metrics.* |
| jnwb.temporal_generalization | function | `(X: np.ndarray, labels: np.ndarray, *, n_splits: int = 5, groups: _TGMOpt[np.ndarray] = None, ridge_grid: _TGMOpt[_TGMSeq[float]] = None, standardize: bool = True, scoring: str = 'balanced_accuracy', n_surrogates: int, permutation_scheme: _TGMOpt[str] = None, rng: RNGLike = 42, signal_class: str = _OMITTED) -> TemporalGeneralizationResult`<br>*Compute cross-temporal population decoding generalization (King & Dehaene, 2014).* |
| jnwb.temporal_response_function | function | `(stimulus: Any, response: Any, *, fs: float, lag_window_s: tuple[float, float] = (0.0, 0.25), direction: str = 'forward', alphas: Sequence[float] | np.ndarray | None = None, n_folds: int = 5, groups: Any = None, standardize: bool = True, null_method: str, n_surrogates: int, rng: RNGLike = 42, signal_class: Any = _OMITTED) -> TRFResult`<br>*Fit a cross-validated ridge Multivariate Temporal Response Function (mTRF).* |

## Module: jnwb.execution

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.ExecutionRecord | class | *What ran where, recorded by the caller.* |
| jnwb.cache_clear | function | `(cache_dir: str | Path) -> int`<br>*Remove the entries ``cache_store`` wrote directly under ``cache_dir``; return the count.* |
| jnwb.cache_key | function | `(name: str, inputs: Any, params: dict) -> str`<br>*A hex key from the operation name, the inputs, the parameters and the version.* |
| jnwb.cache_load | function | `(cache_dir: str | Path, key: str) -> Any`<br>*The value stored under ``key`` in ``cache_dir``, or None on a miss.* |
| jnwb.cache_store | function | `(cache_dir: str | Path, key: str, value: Any) -> Path`<br>*Save ``value`` under ``key`` in ``cache_dir`` and return the file path.* |

## Module: jnwb.filtering

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.bandpass_filter | function | `(data: np.ndarray, fs: float, low_cut_hz: float = <required>, high_cut_hz: float = <required>, order: int = 4, zero_phase: bool = True, axis: int = -1, *, low_cut: float = <required>, high_cut: float = <required>) -> np.ndarray`<br>*Apply a Butterworth bandpass filter using Second-Order Sections (SOS).* |
| jnwb.causal_band_envelope | function | `(x: np.ndarray, fs: float, band_hz: Tuple[float, float], *, smooth_ms: float, axis: int = -1, order: int = 4) -> Tuple[np.ndarray, float]`<br>*Compute a strictly causal bandpass-rectified-smoothed amplitude envelope and its group delay.* |
| jnwb.notch_filter | function | `(data: np.ndarray, fs: float, freq_hz: float = 60.0, q: float = 30.0, zero_phase: bool = True, axis: int = -1, *, freq: float = 60.0) -> np.ndarray`<br>*Apply an IIR notch filter using Second-Order Sections (SOS) conversion.* |
| jnwb.notch_harmonics | function | `(data: np.ndarray, fs: float, line_freq_hz: float = 60.0, n_harmonics: Optional[int] = None, q: float = 30.0, zero_phase: bool = True, axis: int = -1, *, bad_channel_mask: Optional[np.ndarray] = None) -> np.ndarray`<br>*Apply sequential IIR notch filters at a line frequency and its harmonics.* |

## Module: jnwb.io

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.stream_npz_array | function | `(file_path: Union[str, Path], key: str, slice_tuple: Union[slice, int, Tuple[Union[slice, int], ...]] = (slice(None, None, None),)) -> np.ndarray`<br>*Stream a memory-bounded slice from an uncompressed or compressed NPZ archive.* |

## Module: jnwb.jrsa

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.JRSAResult | class | *Container returned by jrsa().* |
| jnwb.jrsa | function | `(x1, x2 = None, adim = -1, labels = None, align = 'none', reduction = None, metric = 'rsa', lag = 0, window = None, sliding = False, step = None, normalize = False, standardize = False, detrend = False, nan_policy = 'omit', stats = True, permutations = 1000, bootstrap = 0, correction = 'fdr_bh', alpha = 0.05, alternative = 'two-sided', null = None, block_len = None, backend = 'auto', device = 'auto', n_jobs = 1, batch_size = None, rng: RNGLike = None, return_type = 'result', return_null = False, return_input = False, verbose = False, **kwargs) -> JRSAResult`<br>*Unified representational similarity / cross-area analysis.* |

## Module: jnwb.laminar

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.KernelCSDResult | class | *Result of :func:`kernel_csd` (1-D kCSD; Potworowski et al., 2012).* |
| jnwb.PooledLaminarContrastResult | class | *Per-bin results of :func:`pooled_laminar_contrast`.* |
| jnwb.VFlip2Result | class | *The best channel window vFLIP2 found, and whether its omega clears the cut.* |
| jnwb.VFlipAperiodicResult | class | *Result of :func:`vflip_aperiodic_gi` / :func:`vflip_aperiodic_gi_from_lfp`.* |
| jnwb.VFlipGIDiagnosis | class | *Diagnostic summary accompanying a :func:`vflip_gi` run.* |
| jnwb.VFlipGIResult | class | *Best channel window found by vFLIP-GI, and whether its omega clears ``omega_cut``.* |
| jnwb.VFlipResult | class | *Container for Vectorized Frequency-based Laminar Identity Profile (vFLIP) results.* |
| jnwb.XFlipResult | class | *Container for Cross-Channel Laminar Correlation Profile (xFLIP) results.* |
| jnwb.ZFlipResult | class | *Container for zFLIP Cortical Depth Phase-Gradient & Delay Estimation results.* |
| jnwb.aperiodic_excess_psd | function | `(psd: np.ndarray, freqs_hz: np.ndarray, *, fit_band_hz: Tuple[float, float] = (4.0, 150.0), bad_channel_mask: Optional[np.ndarray] = None, quantile_tau: float = 0.3, tukey_pos_c: float = 1.5, max_iter: int = 50, tol: float = 1e-10) -> Tuple[np.ndarray, np.ndarray, np.ndarray]`<br>*Subtract per-contact octave-weighted quantile-L1 + Tukey biweight log-log aperiodic baseline.* |
| jnwb.diagnose_vflip_gi | function | `(psd: np.ndarray, freqs_hz: np.ndarray, *, contact_spacing_um: float, orientation: str = 'both', layer4_thickness_mm: Optional[float] = None, omega_cut: Union[float, str] = 'geometry', norm_band_hz: Optional[Tuple[float, float]] = None, bad_channel_mask: Optional[np.ndarray] = None, compare_vflip2: bool = False) -> VFlipGIDiagnosis`<br>*Run :func:`vflip_gi` unmodified with heuristic domain, 1/f-tilt, and single-band checks.* |
| jnwb.gain_invariant_psd | function | `(psd: np.ndarray, freqs_hz: np.ndarray, *, norm_band_hz: Optional[Tuple[float, float]] = None, bad_channel_mask: Optional[np.ndarray] = None) -> np.ndarray`<br>*Normalize each contact's PSD by its geometric mean over ``norm_band_hz``.* |
| jnwb.kernel_csd | function | `(potentials: Any, positions_um: Any, *, conductivity_s_per_m: float, source_radius_um: float = 500.0, basis_width_um: Optional[float] = None, n_basis: int = 300, eval_positions_um: Optional[Any] = None, reg_lambda: Optional[float] = None, lambda_grid: Optional[Any] = None, bad_channel_mask: Optional[Any] = None, signal_class: Any = _OMITTED) -> KernelCSDResult`<br>*Estimate 1-D Kernel Current Source Density (Potworowski et al., 2012).* |
| jnwb.label_layers | function | `(vflip_result: VFlipResult, probe_geometry: Any, *, granular_thickness_um: float = 400.0, bad_channel_mask: Optional[np.ndarray] = None, depth_range_um: Optional[Tuple[float, float]] = None, contact_range: Optional[Tuple[float, float]] = None, depth_axis: Optional[str] = None, shallow_end: Optional[str] = None) -> Dict[Any, str]`<br>*Assign cortical layer labels (superficial, input, deep) to probe contacts.* |
| jnwb.pooled_laminar_contrast | function | `(a: Sequence[Any], b: Sequence[Any], probe_ids: Sequence[Any], n_shuffles: int, rng: RNGLike, unit_ids: Optional[Sequence[Any]] = None, null: str = 'units') -> PooledLaminarContrastResult`<br>*Pool a two-condition laminar contrast across probes, with per-bin tests.* |
| jnwb.resample_to_crossover_grid | function | `(profiles: Sequence[Any], depths_um: Sequence[Any], crossover_um: Any, grid_um: Any) -> Tuple[np.ndarray, np.ndarray]`<br>*Resample each probe's depth profile onto a grid relative to its crossover.* |
| jnwb.vflip | function | `(psd: np.ndarray, freqs_hz: np.ndarray = <required>, *, band_low_hz: Tuple[float, float] = (8.0, 30.0), band_high_hz: Tuple[float, float] = (50.0, 150.0), contact_spacing_um: Optional[float] = None, probe_geometry: Optional[Any] = None, orientation: str = 'auto', min_support_score: float = 3.75, bad_channel_mask: Optional[np.ndarray] = None, min_channels: int = 8, min_peak_distance: int = 2, device: str = 'cpu', depth_axis: Optional[str] = None, shallow_end: Optional[str] = None, freqs: np.ndarray = <required>, band_low: Tuple[float, float] = (8.0, 30.0), band_high: Tuple[float, float] = (50.0, 150.0), contact_spacing: Optional[float] = None) -> VFlipResult`<br>*Vectorized Frequency-based Laminar Identity Profile (vFLIP).* |
| jnwb.vflip2 | function | `(psd: np.ndarray, freqs_hz: np.ndarray = <required>, *, contact_spacing_um: float = <required>, orientation: str = 'both', layer4_thickness_mm: Optional[float] = None, omega_cut: float = 6.0, freqs: np.ndarray = <required>, contact_spacing: float = <required>) -> VFlip2Result`<br>*vFLIP2, the spectrolaminar estimator of Major et al. (2025), ported from vFLIP2.m.* |
| jnwb.vflip2_from_lfp | function | `(lfp, fs: float, *, contact_spacing_um: float = <required>, orientation: str = 'both', layer4_thickness_mm: Optional[float] = None, omega_cut: float = 6.0, contact_spacing: float = <required>) -> VFlip2Result`<br>*vFLIP2 on LFP: vFLIP2.m's Hanning-window PSD, then :func:`vflip2` on it.* |
| jnwb.vflip_aperiodic_gi | function | `(psd: np.ndarray, freqs_hz: np.ndarray, *, contact_spacing_um: Optional[float] = None, probe_geometry: Any = None, bad_channel_mask: Optional[np.ndarray] = None, low_band_hz: Tuple[float, float] = (8.0, 30.0), high_band_hz: Tuple[float, float] = (50.0, 150.0), fit_band_hz: Tuple[float, float] = (4.0, 150.0), orientation: str = 'auto', alpha: float = 0.05, n_permutations: int, null_method: str = 'permutation', rng: RNGLike = 42) -> VFlipAperiodicResult`<br>*Detect and localize spectrolaminar motifs using aperiodic-excess log-PSD and Berger IUT.* |
| jnwb.vflip_aperiodic_gi_from_lfp | function | `(lfp: np.ndarray, fs: float, *, contact_spacing_um: Optional[float] = None, probe_geometry: Any = None, bad_channel_mask: Optional[np.ndarray] = None, low_band_hz: Tuple[float, float] = (8.0, 30.0), high_band_hz: Tuple[float, float] = (50.0, 150.0), fit_band_hz: Tuple[float, float] = (4.0, 150.0), orientation: str = 'auto', alpha: float = 0.05, n_permutations: int, null_method: str = 'permutation', nperseg: Optional[int] = None, rng: RNGLike = 42) -> VFlipAperiodicResult`<br>*Compute Welch PSD on good contacts and run :func:`vflip_aperiodic_gi`.* |
| jnwb.vflip_from_lfp | function | `(lfp: np.ndarray, fs: float, *, nperseg: Optional[int] = None, noverlap: Optional[int] = None, window: str = 'hann', detrend: Union[str, bool] = 'constant', scaling: str = 'density', band_low_hz: Tuple[float, float] = (8.0, 30.0), band_high_hz: Tuple[float, float] = (50.0, 150.0), contact_spacing_um: Optional[float] = None, probe_geometry: Optional[Any] = None, orientation: str = 'auto', min_support_score: float = 3.75, bad_channel_mask: Optional[np.ndarray] = None, min_channels: int = 8, min_peak_distance: int = 2, device: str = 'cpu', depth_axis: Optional[str] = None, shallow_end: Optional[str] = None, band_low: Tuple[float, float] = (8.0, 30.0), band_high: Tuple[float, float] = (50.0, 150.0), contact_spacing: Optional[float] = None) -> VFlipResult`<br>*Vectorized Frequency-based Laminar Identity Profile from raw LFP time series.* |
| jnwb.vflip_gi | function | `(psd: np.ndarray, freqs_hz: np.ndarray, *, contact_spacing_um: float, orientation: str = 'both', layer4_thickness_mm: Optional[float] = None, omega_cut: Union[float, str] = 'geometry', norm_band_hz: Optional[Tuple[float, float]] = None, bad_channel_mask: Optional[np.ndarray] = None) -> VFlipGIResult`<br>*Gain-invariant vFLIP (vFLIP-GI) on a precomputed PSD matrix.* |
| jnwb.vflip_gi_from_lfp | function | `(lfp, fs: float, *, contact_spacing_um: float, orientation: str = 'both', layer4_thickness_mm: Optional[float] = None, omega_cut: Union[float, str] = 'geometry', norm_band_hz: Optional[Tuple[float, float]] = None, bad_channel_mask: Optional[np.ndarray] = None) -> VFlipGIResult`<br>*Gain-invariant vFLIP (vFLIP-GI) from LFP time series.* |
| jnwb.xflip | function | `(data: np.ndarray, *, method: str = 'pearson', contiguous: bool = True, n_blocks: Optional[int] = 2, min_block_size: Optional[int] = None, n_surrogates: int = 200, surrogate_method: str = 'auto', alpha: float = 0.05, min_contrast: float = 0.05, min_boundary_drop: float = 0.05, channel_axis: int = 0, is_corr_matrix: Optional[bool] = None, n_samples: Optional[int] = None, rng: Optional[Union[np.random.Generator, int]] = None, rows: Optional[Union[VFlip2Result, Tuple[int, int]]] = None, contact_spacing_um: Optional[float] = None, layer4_thickness_mm: Optional[float] = None, window: Optional[Union[VFlip2Result, Tuple[int, int]]] = None, contact_spacing: Optional[float] = None) -> XFlipResult`<br>*Cross-Channel Laminar Correlation Profile (xFLIP).* |
| jnwb.zflip | function | `(lfp_matrix: np.ndarray, fs: float, *, orientation: Union[str, VFlip2Result], rows: Union[VFlip2Result, Tuple[int, int], None] = None, freq_range_hz: Tuple[float, float] = (15.0, 35.0), pitch_um: Optional[float] = None, nperseg: Optional[int] = None, noverlap: Optional[int] = None, min_linearity_r2: float = 0.7, min_wpli: float = 0.15, min_band_power_fraction: float = 0.01, n_surrogates: int = 50, alpha: float = 0.05, rng: RNGLike = 0, seed: Any = 0, window: Union[VFlip2Result, Tuple[int, int], None] = None, freq_range: Tuple[float, float] = (15.0, 35.0)) -> ZFlipResult`<br>*Estimate depth phase gradients, and an apparent phase delay and velocity only where phase is linear in frequency.* |

## Module: jnwb.laminar_curation

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.LaminarCurationResult | class | *Result of :func:`curate_and_label`.* |
| jnwb.curate_and_label | function | `(lfp: np.ndarray, fs: float, *, pitch_um: float, erp: Optional[np.ndarray] = None, erp_times_ms: Optional[np.ndarray] = None, n_windows: int = 4, band_low_hz: Tuple[float, float] = (10.0, 19.0), band_high_hz: Tuple[float, float] = (75.0, 150.0), granular_thickness_um: float = 400.0, max_superficial_um: float = 1200.0, max_deep_um: float = 1600.0, silent_threshold: float = 0.12, smooth_um: float = 50.0, min_lobe_um: float = 150.0, min_lobe_amplitude: float = 0.2, bad_zone_contacts: int = 6, bad_zone_fraction: float = 0.6, edge_fraction: float = 0.1, edge_jump_z: float = 6.0, stable_sd_um: float = 75.0, min_ok_windows: int = 3, consistency_a: float = 0.75, consistency_b: float = 0.6, compute_xflip: bool = True, xflip_n_surrogates: int = 50, xflip_n_blocks: Optional[int] = None, rng: RNGLike = 42, max_interpolate_run: int = 3, min_contacts: int = 8, min_edge_contacts: int = 11, nperseg: int = 512, **bad_channel_kwargs: Any) -> LaminarCurationResult`<br>*Curate a laminar LFP recording and label every contact by cortical compartment.* |
| jnwb.detect_bad_channels | function | `(data: np.ndarray, fs: float, *, neighbor_contacts: int = 2, min_neighbor_corr_z: float = -4.0, max_power_z: float = 5.0, power_band_hz: Tuple[float, float] = (1.0, 150.0), correlation_fs_hz: float = 100.0, max_iterations: int = 4, nperseg: int = 512) -> Dict[str, Any]`<br>*Flag contacts that decorrelate from their neighbors or have outlying power.* |
| jnwb.evoked_csd_sink | function | `(erp: np.ndarray, times_ms: np.ndarray, *, pitch_um: float, usable_mask: Optional[np.ndarray] = None, interpolated_mask: Optional[np.ndarray] = None, smooth_um: float = 50.0, sink_window_ms: Tuple[float, float] = (40.0, 150.0), min_sink_z: float = 3.0, onset_z: float = 3.0, onset_min_duration_ms: float = 5.0, onset_earliest_ms: float = 10.0, min_contacts: int = 8, edge_policy: str = 'interior', baseline_mode: str = 'per_contact', baseline_shrinkage: float = 0.0, fwer_correction: str = 'none') -> Dict[str, Any]`<br>*Locate the evoked current-source-density sink along the shaft.* |
| jnwb.fuse_laminar_anchors | function | `(*, vflip_um: Optional[float] = None, vflip2_um: Optional[float] = None, motif_um: Optional[float] = None, xflip_um: Optional[float] = None, csd_um: Optional[float] = None, window_um: Optional[np.ndarray] = None, consistency_deep: float = nan, consistency_superficial: float = nan, stable_sd_um: float = 75.0, min_ok_windows: int = 3, consistency_a: float = 0.75, consistency_b: float = 0.6, contact_spacing_um: Optional[float] = None) -> Dict[str, Any]`<br>*Choose the laminar anchor and grade it; report how the other estimates sit against it.* |
| jnwb.interpolate_channel_runs | function | `(data: np.ndarray, bad_mask: np.ndarray, *, max_run: int = 3, blocked_mask: Optional[np.ndarray] = None) -> Dict[str, Any]`<br>*Linearly interpolate runs of at most ``max_run`` adjacent bad contacts.* |
| jnwb.map_peak_channel_to_layer | function | `(units_df: pd.DataFrame, curation: LaminarCurationResult, channel_ids: Sequence) -> np.ndarray`<br>*One curated layer label per unit: the label of the unit's peak channel.* |

## Module: jnwb.metadata

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.assign_quality_tier | function | `(quality: pandas.Series, trial_presence_fraction: pandas.Series, snr: pandas.Series, presence_threshold: float = 0.98, snr_threshold: float = 0.5, *, stable_threshold: float = 1.0, stable_labels: Collection[str] = ('good', 'sua', 'single', 'stable', 'clean')) -> pandas.Series`<br>*Tier units 'mua' / 'stable' / 'unstable' / 'unknown' from quality, presence and SNR.* |
| jnwb.audit_electrodes | function | `(elec_df: pandas.DataFrame | str | pathlib.Path | pynwb.file.NWBFile, units_df: pandas.DataFrame | None = None) -> Dict`<br>*Audit electrode configuration and unit-to-electrode mapping coverage.* |
| jnwb.audit_units | function | `(units_df: pandas.DataFrame, *, quality_threshold: float = 1.0, snr_threshold: float = 1.0, stable_labels: Collection[str] = ('good',)) -> Dict`<br>*Audit unit quality and completeness: spike-time coverage, and quality/SNR/firing-rate summary statistics.* |
| jnwb.classify_unit_quality | function | `(units_df: pandas.DataFrame, thresholds: Dict[str, float] | None = None) -> pandas.DataFrame`<br>*Classify units by quality based on metrics.* |
| jnwb.electrode_inventory | function | `(nwb_paths: str | pathlib.Path | List[str | pathlib.Path], on_read_error: Literal['skip', 'raise'] = 'skip') -> pandas.DataFrame`<br>*Build inventory of electrodes, mapping to units and areas.* |
| jnwb.filter_by_criteria | function | `(df: pandas.DataFrame, criteria: Dict, *, unknown: Literal['ignore', 'raise'] = 'ignore') -> pandas.DataFrame`<br>*Apply a criteria dict to a DataFrame (units, electrodes, or any other table).* |
| jnwb.get_all_units_metadata | function | `(nwb_paths: str | pathlib.Path | pynwb.file.NWBFile | List[str | pathlib.Path | pynwb.file.NWBFile], filter_quality: bool = False, quality_threshold: float = 1.0, on_read_error: Literal['skip', 'raise'] = 'skip', *, stable_threshold: float = 1.0, stable_labels: Collection[str] = ('good', 'sua', 'single', 'stable', 'clean'), allow_missing: Sequence[str] | str | None = None) -> pandas.DataFrame`<br>*Extract all units and metadata from one or more NWB files.* |
| jnwb.get_snr_analysis | function | `(units_df: pandas.DataFrame, snr_threshold: float = 1.0, detail: bool = False) -> Dict`<br>*Analyze SNR distribution and quality.* |
| jnwb.unit_census_report | function | `(units_df: pandas.DataFrame, group_by: List[str] | None = None) -> pandas.DataFrame`<br>*Generate a census/summary report of units grouped by session, area and depth class.* |
| jnwb.units_table | function | `(nwb: str | Path | NWBFile, *, channel_col: str | None = None, depth_unit: str | None = None, threshold: float | None = None, threshold_unit: str | None = None, depth_axis: str | None = None, shallow_end: str | None = None) -> Tuple[pandas.DataFrame, Dict[str, Dict[str, str]]]`<br>*One row per unit of an NWB file: identity, probe, peak channel, electrode row, area, depth class and the waveform features the units table carries.* |

## Module: jnwb.nwb_events

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.AmbiguousIntervalTableError | class | *Several interval tables are present and ``table`` was not specified.* |
| jnwb.ColumnNotFoundError | class | *A required interval-table column is missing.* |
| jnwb.EventTable | class | *Structured event rows from one NWB interval table.* |
| jnwb.IntervalTableNotFoundError | class | *The requested interval table does not exist.* |
| jnwb.InvalidOnsetValueError | class | *A selected row has a missing or non-finite onset timestamp.* |
| jnwb.NWBEventError | class | *Base class for event/onset extraction errors.* |
| jnwb.edges_near_events | function | `(path_or_nwb: NWBInput, series_path: str, events: Sequence[float] | np.ndarray, *, threshold: float, window_s: tuple[float, float], include_state: bool = False) -> pd.DataFrame`<br>*Return the rising and falling edge nearest each event of a TimeSeries.* |
| jnwb.event_onsets | function | `(path_or_nwb: NWBInput, *, table: str | None = None, codes: CodeSequence | None = None, code_column: str | None = 'codes', onset_column: str = 'start_time') -> np.ndarray`<br>*Return onset timestamps (seconds) for rows matching ``codes``.* |
| jnwb.events | function | `(path_or_nwb: NWBInput, *, table: str | None = None, code_column: str | None = 'codes', onset_column: str = 'start_time') -> EventTable`<br>*Read event codes and onset timestamps from one interval table.* |
| jnwb.resolve_interval_table | function | `(path_or_nwb: NWBInput, table: str | None = None) -> str`<br>*Resolve an interval table name using jnwb addressing rules.* |

## Module: jnwb.nwb_inspect

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.AcquisitionNotFoundError | class | *The requested acquisition does not exist.* |
| jnwb.AmbiguousAcquisitionError | class | *Several acquisitions are present and ``name`` was not specified.* |
| jnwb.AmbiguousLayoutError | class | *The channel axis of a 2-D continuous series cannot be determined.* |
| jnwb.ChannelIndexError | class | *The requested channel index is out of range for the continuous series.* |
| jnwb.NWBInspectError | class | *Base for every error raised while addressing an NWB file's contents.* |
| jnwb.UnitNotFoundError | class | *The requested units-table row does not exist.* |
| jnwb.acquisition_channel | function | `(path_or_nwb: NWBInput, name: str | None = None, channel: int = 0) -> tuple[np.ndarray, float]`<br>*Return one continuous acquisition channel and its sampling rate in Hz.* |
| jnwb.inspect | function | `(path_or_nwb: NWBInput) -> dict[str, Any]`<br>*Return structured metadata about an NWB file or in-memory NWB object.* |
| jnwb.resolve_acquisition | function | `(path_or_nwb: NWBInput, name: str | None = None) -> str`<br>*Resolve an acquisition or processing continuous series name.* |
| jnwb.unit_spike_times | function | `(path_or_nwb: NWBInput, unit_index: int = 0) -> np.ndarray`<br>*Return spike times (seconds) for one units-table row.* |

## Module: jnwb.nwb_integrity

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.RaggedIndexRepair | class | *Outcome of ``repair_ragged_index``. ``written`` is False for a dry run and True only after the written index was re-read, checked and moved into place; ``output_path`` is the file that holds it (``None`` for a dry run).* |
| jnwb.RaggedIndexRepairRefused | class | *``repair_ragged_index`` found a condition under which it must not write.* |
| jnwb.RaggedIndexReport | class | *All ragged columns of one table. ``unlisted_ragged_columns`` are datasets that have a ``<name>_index`` partner but are absent from the table's ``colnames`` attribute, which makes pynwb hide them. ``ok`` is every column ``ok`` and no unlisted column.* |
| jnwb.TableNotFoundError | class | *The file has no table group at the requested path, e.g. an NWB without ``/units``.* |
| jnwb.WaveformBlockReport | class | *Every unit's waveform block of one table. ``ok`` is every unit ``"owned"``: an ``"unknown"`` is explicit uncertainty, not a pass. ``rtol``/``atol`` echo the tolerances the verdicts were computed with, and ``amplitude_scale`` the factor applied to each stored amplitude.* |
| jnwb.check_ragged_indices | function | `(path: str | Path, *, table: str = 'units', probe_starts: Sequence[int] | None = None, probe_column: str | None = None) -> RaggedIndexReport`<br>*Check every ``<column>_index`` of one table of an NWB file, without writing.* |
| jnwb.check_waveform_blocks | function | `(path: str | Path, *, table: str = 'units', rtol: float, atol: float = 0.0, amplitude_scale: float = 1.0) -> WaveformBlockReport`<br>*Check every unit's ``waveform_mean`` block against its stored ``amplitude``.* |
| jnwb.repair_ragged_index | function | `(path: str | Path, column: str, *, table: str = 'units', probe_starts: Sequence[int] | None = None, probe_column: str | None = None, dry_run: bool = True, output_path: str | Path | None = None, in_place: bool = False, backup_path: str | Path | None = None, block_sizes: Sequence[int] | None = None, verify_amplitudes_rtol: float | None = None, verify_amplitudes_atol: float = 0.0, verify_amplitudes_scale: float = 1.0) -> RaggedIndexRepair`<br>*Correct one ragged index carrying the multi-probe offset defect or from explicit ``block_sizes``.* |
| jnwb.unit_waveforms | function | `(nwb: str | Path | NWBFile, unit_indices: Sequence[int] | None = None, *, table: str = 'units', check_index: bool = True) -> list[np.ndarray]`<br>*Read per-unit ``waveform_mean`` blocks as ``(n_channels, n_samples)`` arrays.* |

## Module: jnwb.nwb_io

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.ContainerTypeContradictionWarning | class | *A container's declared ``neurodata_type`` disagrees with what the file stores under it.* |
| jnwb.MissingRequiredNWBFieldError | class | *A required NWB field is absent from the on-disk builder tree.* |
| jnwb.SqueezedAttributeWarning | class | *A length-1 array attribute was collapsed to a scalar while reading a malformed file.* |
| jnwb.nwb_read_io | function | `(path: Any, allow_missing: Union[Sequence[str], str, None] = None, **kwargs: Any) -> ContextManager[NWBHDF5IO]`<br>*Open an NWB file for reading, with jnwb's builder repairs applied.* |
| jnwb.open_hdf5_array | function | `(path: PathLike, dataset_path: str, *, mmap: bool = True) -> Iterator[HDF5ArrayView]`<br>*Open an HDF5 dataset read-only, using ``np.memmap`` when contiguous and uncompressed.* |
| jnwb.read_nwb | function | `(path: Any, allow_missing: Union[Sequence[str], str, None] = None, **kwargs: Any) -> Any`<br>*Read an NWB file through jnwb's scoped HDMF builder repairs.* |

## Module: jnwb.nwb_validate

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.NWBValidationReport | class | *All layers of one file, plus the versions that produced them.* |
| jnwb.ValidationLayer | class | *Outcome of one layer. ``messages`` holds at most ``max_messages`` strings; the counts are complete. ``n_warnings`` counts findings that do not fail the layer. ``detail`` states why a layer was skipped, or what it ran.* |
| jnwb.validate_nwb | function | `(path: str | Path, *, layers: Sequence[str] | None = None, dandi_ignore: Sequence[str] = ('DANDI.NO_DANDISET_FOUND',), max_messages: int = 50, max_plausible_volts: float | None = None) -> NWBValidationReport`<br>*Validate one NWB file and report every layer. Read-only; nothing is written.* |

## Module: jnwb.nwb_write

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.AmbiguousMappingError | class | *Two plausible mappings for one conversion; the operation refuses to pick one.* |
| jnwb.NWBMutationError | class | *Base error for refused NWB mutation operations; carries the report ``issues``.* |
| jnwb.NWBVerificationError | class | *A written file failed its post-write ``verify_nwb`` check; ``dst`` is left in place.* |
| jnwb.UndeclaredUnitError | class | *A stored unit string is absent or outside the unit table; a unit is never guessed.* |
| jnwb.UnidentifiableRepairError | class | *A named repair's identifiability precondition does not hold; nothing is written.* |
| jnwb.normalize_series_unit | function | `(src: str | Path, *, dst: str | Path, series_path: str, to_unit: str = 'volts', overwrite: bool = False, verify: bool = True) -> MutationReport`<br>*Copy an NWB file with one voltage series converted to ``to_unit``.* |
| jnwb.repair_nwb | function | `(src: str | Path, *, dst: str | Path, repairs, overwrite: bool = False, verify: bool = True) -> MutationReport`<br>*Make the read path's in-memory repairs persistent and report the repair.* |
| jnwb.transform_nwb | function | `(src: str | Path, *, dst: str | Path, keep = None, drop = None, cast = None, compression = None, overwrite: bool = False, verify: bool = True) -> MutationReport`<br>*Copy a file with declared changes and report the copy.* |
| jnwb.verify_nwb | function | `(dst: str | Path, *, against: str | Path | None = None, report: MutationReport | None = None, n_check: int = 200000) -> MutationReport`<br>*Re-read one written NWB file and check it, with or without its source.* |
| jnwb.write_nwb | function | `(nwbfile: NWBFile, *, dst: str | Path, overwrite: bool = False, verify: bool = True) -> MutationReport`<br>*Write a caller-built ``NWBFile`` to ``dst`` and report the write.* |

## Module: jnwb.onset_fitting

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.causal_exp_smooth | function | `(rate: np.ndarray, bin_ms: float, tau_ms: float = 30.0) -> np.ndarray`<br>*Causal (forward-only) exponential-kernel smoothing of an already-binned rate trace.* |
| jnwb.causal_gaussian_smooth | function | `(rate: np.ndarray, sigma_bins: float) -> tuple[np.ndarray, float]`<br>*Causal (past-only) Gaussian smoothing of an already-binned rate trace, with its mean lag.* |
| jnwb.fit_exponential_onset | function | `(t_ms: np.ndarray, rate: np.ndarray, t0_bounds_ms: tuple[float | None, float | None] | None = None, tau_bounds_ms: tuple[float, float] | None = None, baseline_window_ms: tuple[float, float] | None = None, min_amplitude: float = 0.0, t0_grid_step_ms: float | None = None, *, t0_bounds: tuple[float | None, float | None] | None = None, tau_bounds: tuple[float, float] | None = None, baseline_window: tuple[float, float] | None = None, t0_grid_step: float | None = None) -> dict`<br>*Grid-search-over-t0, then bounded nonlinear least-squares fit of ``onset_model``.* |
| jnwb.onset_model | function | `(t: np.ndarray, t0: float, tau: float, amplitude: float, baseline: float) -> np.ndarray`<br>*rate(t) = baseline for t < t0, baseline + amplitude*(1-exp(-(t-t0)/tau)) for t >= t0.* |

## Module: jnwb.ontology

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.AlignedDataset | class | *Dataset with explicit Alignment.* |
| jnwb.Alignment | class | *Reference frame for time-series data.* |
| jnwb.Dataset | class | *Aggregated query result: immutable collection of data.* |
| jnwb.EpochCollection | class | *Filtered set of trials: immutable.* |
| jnwb.Figure | class | *Visualization: rendering of Result + Interpretation.* |
| jnwb.Interpretation | class | *Meaning and claims: what does the result mean?* |
| jnwb.Lineage | class | *Artifact dependencies: where did this come from?* |
| jnwb.Preflight | class | *The outcome of checking a planned analysis before it runs.* |
| jnwb.Provenance | class | *Execution context and metadata.* |
| jnwb.Query | class | *Data selection rules: what subset of data?* |
| jnwb.Question | class | *Scientific hypothesis: what are we asking?* |
| jnwb.Result | class | *Analysis output: statistics, provenance, lineage.* |
| jnwb.preflight | function | `(question: jnwb.ontology.Question, input_path: str | os.PathLike | None = None) -> jnwb.ontology.Preflight`<br>*Check a planned analysis before it runs and return one of the four outcomes.* |

## Module: jnwb.paths

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.nwb_fingerprint | function | `(path: str | os.PathLike, *, groups: Iterable[str] | None = None, exclude_groups: Iterable[str] | None = None, include_attrs: bool = True, include_root_attrs: bool | None = None, chunk_bytes: int = 8388608) -> str`<br>*Content-addressed SHA-256 fingerprint of an NWB/HDF5 file.* |

## Module: jnwb.permutation

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.build_permutation_plan | function | `(labels: Iterable[object], groups: Iterable[object], *, n_permutations: int, rng: RNGLike = <required>, seed: Any = <required>, blocks: Optional[Iterable[object]] = None) -> dict`<br>*Create an explicit within-group null plan (a manifest of digested draws); no model fitting occurs.* |
| jnwb.circular_shift_trials | function | `(data: np.ndarray, *, rng: RNGLike = <required>, min_shift: int = 0, max_shift: Optional[int] = None, axis: int = -1) -> np.ndarray`<br>*Circularly shift each slice independently along ``axis`` by a uniform integer shift.* |
| jnwb.matched_empty_time_null | function | `(event_times: np.ndarray, recording_span: Tuple[float, float], *, exclude_windows: Optional[Sequence[Tuple[float, float]]] = None, n_events: Optional[int] = None, min_gap_s: float = 0.0, rng: RNGLike = <required>) -> np.ndarray`<br>*Draw sorted uniform timestamps from the admissible subset of ``recording_span``.* |
| jnwb.permute_labels | function | `(y, *, groups = None, scheme: str, rng: RNGLike)`<br>*Permute labels under an explicitly named exchangeability scheme.* |
| jnwb.trial_block_permutation | function | `(labels: Iterable[object], blocks: Iterable[object], *, groups: Optional[Iterable[object]] = None, rng: RNGLike = <required>) -> np.ndarray`<br>*Permute intact blocks of labels while preserving block and group structure.* |

## Module: jnwb.physmap

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.PhysMAPResult | class | *What `physmap` returns.* |
| jnwb.modality_weights | function | `(modalities, *, n_neighbors: int = 20, eps: float = 0.0001) -> np.ndarray`<br>*Per-unit weight of each modality (Hao et al. 2021, STAR Methods).* |
| jnwb.physmap | function | `(modalities, *, resolution: float, n_neighbors: int = 20, knn_range: int = 200, embedding: bool = True, rng: RNGLike = 42) -> PhysMAPResult`<br>*Cluster units on the weighted-nearest-neighbor graph of several measures (PhysMAP).* |
| jnwb.prepare_modality | function | `(x, *, n_components: Optional[int] = None, scale: bool = True) -> np.ndarray`<br>*Z-score each feature of one modality and project onto its principal components.* |

## Module: jnwb.rf

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.RFMapResult | class | *Result of spatial or spatiotemporal receptive-field mapping.* |
| jnwb.fit_rf_gaussian_2d | function | `(rf_map: np.ndarray, grid_x: np.ndarray, grid_y: np.ndarray, *, weights: Optional[np.ndarray] = None, polarity: str = 'auto') -> Dict[str, Any]`<br>*Fit a 2D rotated elliptical Gaussian receptive field with Gauss-Newton uncertainty.* |
| jnwb.map_rf_continuous | function | `(signal: np.ndarray, fs: float, onsets_s: np.ndarray, x: np.ndarray, y: np.ndarray, *, response_window_s: Tuple[float, float], baseline_window_s: Optional[Tuple[float, float]], coord_unit: str, signal_class: str, n_permutations: int, summary: str = 'mean', start_s: float = 0.0, boundary_policy: str = 'error', sizes: Optional[np.ndarray] = None, groups: Optional[np.ndarray] = None, fit_gaussian: bool = True, polarity: str = 'auto', alpha: float = 0.05, rng: RNGLike = 42, grand_average: bool = False, coord_tol: Optional[float] = None, n_bootstrap: int = 0, fdr_correction: Optional[str] = 'bh') -> Union[RFMapResult, List[RFMapResult]]`<br>*Map spatial receptive fields from continuous LFP or MUAe time series.* |
| jnwb.map_rf_grid | function | `(responses: np.ndarray, x: np.ndarray, y: np.ndarray, *, coord_unit: str, signal_class: str, n_permutations: int, baseline: Optional[np.ndarray], sizes: Optional[np.ndarray] = None, groups: Optional[np.ndarray] = None, fit_gaussian: bool = True, polarity: str = 'auto', alpha: float = 0.05, rng: RNGLike = 42, coord_tol: Optional[float] = None, n_bootstrap: int = 0, response_unit: Optional[str] = None) -> RFMapResult`<br>*Estimate a 2D spatial (or spatiotemporal) receptive field from per-trial responses.* |
| jnwb.map_rf_spikes | function | `(spike_times: Union[np.ndarray, Sequence[float], Sequence[np.ndarray], SpikeTrainsCSR], onsets_s: np.ndarray, x: np.ndarray, y: np.ndarray, *, response_window_s: Tuple[float, float], baseline_window_s: Optional[Tuple[float, float]], coord_unit: str, n_permutations: int, sizes: Optional[np.ndarray] = None, groups: Optional[np.ndarray] = None, fit_gaussian: bool = True, polarity: str = 'auto', alpha: float = 0.05, rng: RNGLike = 42, coord_tol: Optional[float] = None, n_bootstrap: int = 0, fdr_correction: Optional[str] = 'bh') -> Union[RFMapResult, List[RFMapResult]]`<br>*Map spatial receptive fields from spike times and stimulus onsets (in seconds).* |
| jnwb.rf_overlap | function | `(rf_a: Union[RFMapResult, Mapping[str, Any]], rf_b: Union[RFMapResult, Mapping[str, Any], Tuple[float, float], np.ndarray], *, metric: str = 'bhattacharyya', n_sigma: float = 2.0) -> Dict[str, Any]`<br>*Compute analytical overlap or normalized distance between two RFs or an RF and a point.* |

## Module: jnwb.rsa

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.CKAResult | class | *Structured result of :func:`centered_kernel_alignment`.* |
| jnwb.CrossnobisRDMResult | class | *Result of :func:`crossnobis_rdm`.* |
| jnwb.RSANoiseCeilingResult | class | *Result of :func:`rsa_noise_ceiling`.* |
| jnwb.centered_kernel_alignment | function | `(X: _RSAAny, Y: _RSAAny, *, kernel: str = 'linear', rbf_sigma_scale: float = 1.0, unbiased: bool = True, groups: _RSAAny = None, jackknife: bool = False, null_method: str, n_surrogates: int, rng: _CKARNGLike = 42, signal_class: _RSAAny = _OMITTED) -> CKAResult`<br>*Compute linear or RBF Centered Kernel Alignment (CKA) with debiasing and nulls.* |
| jnwb.crossnobis_rdm | function | `(X: _RSAAny, conditions: _RSAAny, partitions: _RSAAny, *, shrinkage: _RSAAny = 'ledoit_wolf', normalize_by_features: bool = True) -> CrossnobisRDMResult`<br>*Compute an unbiased cross-validated Mahalanobis (crossnobis) RDM.* |
| jnwb.rdm | function | `(X: np.ndarray, metric: str = 'correlation', condensed: bool = True, device: str = 'cpu') -> np.ndarray`<br>*Compute a Representational Dissimilarity Matrix (RDM) from feature vectors.* |
| jnwb.rdm_similarity | function | `(rdm1: np.ndarray, rdm2: np.ndarray, metric: str = 'spearman') -> Tuple[float, float]`<br>*Compute second-order representational similarity between two RDMs.* |
| jnwb.rsa_noise_ceiling | function | `(rdms: _RSAAny, *, metric: str = 'spearman') -> RSANoiseCeilingResult`<br>*Estimate lower and upper RSA noise-ceiling bounds across subjects, sessions, or splits.* |

## Module: jnwb.spectral

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.AperiodicFitResult | class | *Container for 1/f aperiodic spectral parameter estimates.* |
| jnwb.BicoherenceResult | class | *Structured result of :func:`jnwb.bicoherence`.* |
| jnwb.CycleByCycleResult | class | *Result of :func:`cycle_by_cycle` (Cole & Voytek, 2019).* |
| jnwb.DFAResult | class | *Structured result of :func:`detrended_fluctuation_analysis`.* |
| jnwb.GeneralizedPhaseResult | class | *Result of :func:`generalized_phase`.* |
| jnwb.IRASAResult | class | *Structured result of :func:`jnwb.irasa`.* |
| jnwb.ITPCResult | class | *Structured result of :func:`inter_trial_phase_coherence`.* |
| jnwb.LZComplexityResult | class | *Structured result of :func:`lempel_ziv_complexity`.* |
| jnwb.MultiscaleEntropyResult | class | *Structured result of :func:`multiscale_entropy`.* |
| jnwb.OscillatoryBurstsResult | class | *Result of :func:`oscillatory_bursts`.* |
| jnwb.PACResult | class | *Result container returned by :func:`phase_amplitude_coupling`.* |
| jnwb.PermutationEntropyResult | class | *Structured result of :func:`permutation_entropy`.* |
| jnwb.RecurrenceQuantificationResult | class | *Structured result of :func:`recurrence_quantification`.* |
| jnwb.SSDResult | class | *Structured result of :func:`jnwb.ssd`.* |
| jnwb.WaveletCoherenceResult | class | *Result of :func:`wavelet_coherence`.* |
| jnwb.aggregate_to_db | function | `(power, baseline, *, how: str, aggregate_over = None, nan_policy: str = 'propagate')`<br>*Form a power ratio, aggregate on the RATIO scale, and take ``10*log10`` exactly once.* |
| jnwb.aperiodic_fit | function | `(freqs_hz: numpy.ndarray = <required>, psd: numpy.ndarray = <required>, freq_range_hz: Tuple[float, float] = <required>, mode: str = 'fixed', *, robust: bool = False, freqs: numpy.ndarray = <required>, freq_range: Tuple[float, float] = <required>) -> jnwb.spectral.AperiodicFitResult | List[typing.Any]`<br>*Fit aperiodic 1/f spectral parameters directly to an existing power spectrum.* |
| jnwb.band_power | function | `(lfp_trace: numpy.ndarray, fs: float | None = None, sampling_rate: float | None = None, freq_range_hz: Tuple[float, float] = (1.0, 90.0), normalize: bool = True, baseline: numpy.ndarray | None = None, device: str = 'cpu', *, freq_range: Tuple[float, float] = (1.0, 90.0)) -> float`<br>*Mean power spectral density over a frequency band.* |
| jnwb.bicoherence | function | `(data: Any, fs: float, *, nperseg: int | None = None, noverlap: int | None = None, window: str = 'hann', detrend: str = 'constant', f_max_hz: float | None = None, normalization: str = 'kim_powers', n_surrogates: int, alpha: float = 0.05, rng: RNGLike = 42, signal_class: Any = _OMITTED) -> BicoherenceResult`<br>*Compute the bispectrum, squared bicoherence, and biphase for quadratic phase coupling.* |
| jnwb.bipolar_reference | function | `(channel_data: numpy.ndarray, channel_order: numpy.ndarray | None = None, *, bad_channel_mask: numpy.ndarray | None = None) -> numpy.ndarray`<br>*Bipolar (adjacent-channel difference) re-reference along a probe's depth order.* |
| jnwb.coherence_bias_floor | function | `(signals, *, fs: float, freq_bands_hz = <required>, freq_bands = <required>, pairing: str = 'random_pairs', n_draws: int = 200, rng: int | numpy.random._generator.Generator | None = 0, nperseg: int | None = None, noverlap: int | None = None) -> Dict`<br>*The coherence that randomly paired epochs produce: the bias floor of a finite epoch count.* |
| jnwb.common_average_reference | function | `(channel_data: numpy.ndarray, *, bad_channel_mask: numpy.ndarray | None = None, mask_bad_output: bool = True) -> numpy.ndarray`<br>*Common Average Reference (CAR) excluding masked bad contacts.* |
| jnwb.common_median_reference | function | `(channel_data: numpy.ndarray, *, bad_channel_mask: numpy.ndarray | None = None, mask_bad_output: bool = True) -> numpy.ndarray`<br>*Common Median Reference (CMR) excluding masked bad contacts.* |
| jnwb.comodulogram | function | `(signal_phase: np.ndarray, fs: float, phase_freqs_hz: Sequence[float], amp_freqs_hz: Sequence[float], *, signal_amp: Optional[np.ndarray] = None, phase_bw_hz: float = 4.0, amp_bw_hz: Optional[float] = None, method: str = 'tort_mi', n_bins: int = 18, filter_order: int = 4, n_surrogates: int = 0, surrogate_method: str = 'time_shift', min_shift_s: Optional[float] = None, edge_trim_samples: int = 0, per_trial: bool = False, rng: RNGLike = 42) -> Dict[str, Any]`<br>*Compute a 2-D phase-amplitude comodulogram across frequency pairs.* |
| jnwb.compute_multitaper_psd | function | `(data: numpy.ndarray, fs: float, nw: float = 3.0, k_tapers: int | None = None, axis: int = -1) -> Tuple[numpy.ndarray, numpy.ndarray]`<br>*Compute power spectral density via the Discrete Prolate Spheroidal Sequences (DPSS) multitaper method.* |
| jnwb.compute_psd | function | `(lfp_data: numpy.ndarray, fs: float, axis: int = 0, *, nperseg: int | None = None)`<br>*Welch power spectral density of a plain LFP array.* |
| jnwb.cross_area_coherence | function | `(lfp_area1: numpy.ndarray, lfp_area2: numpy.ndarray, fs: float | None = None, sampling_rate: float | None = None, freq_bands_hz: Dict[str, Tuple[float, float]] | str | None = None, device: str = 'cpu', rng: int | numpy.random._generator.Generator | None = 42, n_surrogates: int = 50, n_jobs: int = 1, nperseg: int | None = None, noverlap: int | None = None, *, freq_bands: Dict[str, Tuple[float, float]] | str | None = None) -> Dict`<br>*Compute frequency-resolved coherence between two LFP signals.* |
| jnwb.current_source_density_1d | function | `(lfp_matrix: numpy.ndarray, pitch_um: float, conductivity_s_per_m: float, axis: int = 0, *, bad_channel_mask: numpy.ndarray | None = None) -> numpy.ndarray`<br>*Compute physical 1D Current Source Density (CSD) along a laminar electrode array.* |
| jnwb.cycle_by_cycle | function | `(data: Any, fs: float, f_range_hz: Tuple[float, float], *, lowpass_hz: Optional[float] = None, filter_order: int = 4, center_extrema: str = 'peak', amp_fraction_threshold: float = 0.0, amp_consistency_threshold: float = 0.5, period_consistency_threshold: float = 0.5, monotonicity_threshold: float = 0.8, min_n_cycles: int = 3, signal_class: Any = _OMITTED) -> CycleByCycleResult`<br>*Time-domain cycle-by-cycle waveform shape and burst analysis (Cole & Voytek, 2019).* |
| jnwb.detrended_fluctuation_analysis | function | `(data: Any, *, window_sizes: Sequence[int] | np.ndarray | None = None, min_window: int | None = None, max_window: int | None = None, n_windows: int = 12, order: int = 1, overlap: float = 0.5, null_method: str, n_surrogates: int, rng: RNGLike = 42, signal_class: Any = _OMITTED) -> DFAResult`<br>*Compute Detrended Fluctuation Analysis (DFA) scaling exponent ``alpha``.* |
| jnwb.generalized_phase | function | `(data: np.ndarray, fs: float, *, freq_range_hz: Optional[Tuple[float, float]] = (5.0, 40.0), filter_order: int = 4, neg_freq_window_factor: float = 3.0, channel_positions: Optional[np.ndarray] = None, pitch_um: Optional[float] = None, position_unit: str = 'um', edge_trim_samples: int = 0, n_surrogates: int, rng: RNGLike = 42, signal_class: str = _OMITTED) -> GeneralizedPhaseResult`<br>*Compute wideband generalized phase and spatial traveling-wave phase gradients.* |
| jnwb.harmonic_analysis | function | `(lfp_trace: numpy.ndarray, fs: float | None = None, sampling_rate: float | None = None, freq_range_hz: Tuple[float, float] = (1.0, 90.0), harmonic_orders: int = 3, device: str = 'cpu', *, freq_range: Tuple[float, float] = (1.0, 90.0)) -> Dict`<br>*Decompose LFP trace into fundamental and harmonic components.* |
| jnwb.imaginary_coherency | function | `(x: numpy.ndarray, y: numpy.ndarray, fs: float | None = None, sampling_rate: float | None = None, freq_range_hz: Tuple[float, float] = (1.0, 90.0), nperseg: int | None = None, noverlap: int | None = None, device: str = 'cpu', *, signal_class: str | Tuple[str, str] = _OMITTED, freq_range: Tuple[float, float] = (1.0, 90.0)) -> Dict[str, float]`<br>*Imaginary part of coherency (Nolte et al. 2004) between two continuous signals.* |
| jnwb.inter_trial_phase_coherence | function | `(data: Any, fs: float, freqs_hz: Any, *, n_cycles: float | np.ndarray = 6.0, null_method: str, n_surrogates: int, rng: RNGLike = 42, edge_trim_s: float = 0.0, exclude_coi: bool = True, coi_sigma: float | None = None, signal_class: Any = _OMITTED) -> ITPCResult`<br>*Compute time-frequency Inter-Trial Phase Coherence and evoked/induced power.* |
| jnwb.irasa | function | `(data: Any, fs: float, *, freq_range_hz: tuple[float, float] | None = None, hset: Any = (1.1, 1.15, 1.2, 1.25, 1.3, 1.35, 1.4, 1.45, 1.5, 1.55, 1.6, 1.65, 1.7, 1.75, 1.8, 1.85, 1.9), nperseg: int | None = None, noverlap: int | None = None, fit_aperiodic: bool = True, signal_class: Any = _OMITTED) -> IRASAResult`<br>*Separate scale-free fractal and oscillatory power spectra via IRASA.* |
| jnwb.laplacian_reference | function | `(channel_data: numpy.ndarray, channel_order: numpy.ndarray | None = None, *, bad_channel_mask: numpy.ndarray | None = None) -> numpy.ndarray`<br>*1D nearest-neighbor Laplacian re-reference along a probe's depth order.* |
| jnwb.lempel_ziv_complexity | function | `(data: Any, *, binarize: str = 'median', multichannel: bool = False, null_method: str, n_surrogates: int, rng: RNGLike = 42, signal_class: Any = _OMITTED) -> LZComplexityResult`<br>*Compute Kaspar-Schuster normalized Lempel-Ziv complexity (LZ76).* |
| jnwb.match_trials_by_covariates | function | `(covariates_a: np.ndarray, covariates_b: np.ndarray, *, max_distance: float = 0.5, standardize: bool = True, metric: str = 'chebyshev') -> Dict[str, Any]`<br>*Match trials 1-to-1 across two conditions within a covariate caliper.* |
| jnwb.mean_vector_length | function | `(phase: np.ndarray, amplitude: np.ndarray, *, lag_samples: int = 0) -> Dict[str, float]`<br>*Compute Canolty et al. (2006) mean vector length from phase and amplitude.* |
| jnwb.modulation_index | function | `(phase: np.ndarray, amplitude: np.ndarray, *, n_bins: int = 18, per_trial: bool = False) -> Dict[str, Any]`<br>*Compute Tort et al. (2010) Kullback-Leibler modulation index from phase and amplitude.* |
| jnwb.multiscale_entropy | function | `(data: Any, *, scales: int | Sequence[int] = 10, m: int = 2, r: float = 0.2, r_mode: str = 'fixed', composite: bool = True, n_surrogates: int, rng: RNGLike = 42, signal_class: Any = _OMITTED) -> MultiscaleEntropyResult`<br>*Compute Multiscale Sample Entropy (MSE) or Refined Composite MSE (RCMSE).* |
| jnwb.oscillatory_bursts | function | `(data: np.ndarray, fs: float, freqs_hz: Any, *, n_cycles: Union[float, np.ndarray] = 7.0, threshold_medians: float = 6.0, min_cycles: float = 1.0, exclude_coi: bool = True, coi_sigma: Optional[float] = None, n_surrogates: int, rng: RNGLike = 42, signal_class: str = _OMITTED) -> OscillatoryBurstsResult`<br>*Detect single-trial transient oscillatory bursts on a Morlet TFR (Shin et al., 2017; Lundqvist et al., 2016).* |
| jnwb.partial_coherence | function | `(X, Y, Z, *, fs: float, freq_bands_hz = <required>, freq_bands = <required>, nperseg: int | None = None, noverlap: int | None = None, n_surrogates: int = 50, rng: int | numpy.random._generator.Generator | None = 42, n_jobs: int = 1) -> Dict`<br>*Partial coherence of X and Y given one conditioning signal Z (Dahlhaus, 2000).* |
| jnwb.permutation_entropy | function | `(data: Any, *, order: int = 3, delay: int = 1, weighted: bool = False, null_method: str, n_surrogates: int, rng: RNGLike = 42, signal_class: Any = _OMITTED) -> PermutationEntropyResult`<br>*Compute ordinal Permutation Entropy and Jensen-Shannon complexity.* |
| jnwb.phase_amplitude_coupling | function | `(signal_phase: np.ndarray, fs: float, phase_band_hz: Tuple[float, float], amp_band_hz: Tuple[float, float], *, signal_amp: Optional[np.ndarray] = None, method: str = 'tort_mi', n_bins: int = 18, filter_order: int = 4, n_surrogates: int = 200, surrogate_method: str = 'time_shift', min_shift_s: Optional[float] = None, edge_trim_samples: int = 0, lags_s: Optional[Sequence[float]] = None, per_trial: bool = False, rng: RNGLike = 42) -> PACResult`<br>*Compute phase-amplitude coupling between a phase band and an amplitude band.* |
| jnwb.recurrence_quantification | function | `(data: Any, *, embed_dim: int = 3, delay: int = 1, threshold: float | None = None, target_rr: float | None = None, metric: str = 'euclidean', min_line: int = 2, theiler_radius: int = 1, null_method: str, n_surrogates: int, rng: RNGLike = 42, signal_class: Any = _OMITTED) -> RecurrenceQuantificationResult`<br>*Compute delay-embedded Recurrence Quantification Analysis (RQA).* |
| jnwb.relative_power | function | `(power: numpy.ndarray, baseline: numpy.ndarray, *, model: str = 'mean_of_ratios', axis: int | Tuple[int, ...] | None = None, device: str = 'cpu') -> numpy.ndarray`<br>*Compute relative power of a signal against baseline under an explicit mathematical estimand.* |
| jnwb.spectral_tilt | function | `(lfp_trace: numpy.ndarray, fs: float | None = None, sampling_rate: float | None = None, freq_range_hz: Tuple[float, float] = (1.0, 100.0), device: str = 'cpu', *, freq_range: Tuple[float, float] = (1.0, 100.0)) -> Dict`<br>*Fit 1/f spectral tilt via linear regression of log10 power versus log10 frequency.* |
| jnwb.ssd | function | `(data: Any, fs: float, signal_band_hz: tuple[float, float], *, noise_band_hz: tuple[float, float] | None = None, noise_gap_hz: float = 1.0, filter_order: int = 2, n_components: int | None = None, rank_tol: float = 1e-06, reg: float = 0.0, edge_trim_samples: int = 0, signal_class: Any = _OMITTED) -> SSDResult`<br>*Extract narrowband oscillatory components via Spatio-Spectral Decomposition.* |
| jnwb.stratify_trials_by_power | function | `(signals_a: np.ndarray, signals_b: np.ndarray, *, fs: float, bands_hz: Union[Mapping[str, Tuple[float, float]], Tuple[float, float]], max_z_distance: float = 0.5, log_power: bool = True, metric: str = 'chebyshev') -> Dict[str, Any]`<br>*Match trials 1-to-1 across two conditions by joint band power.* |
| jnwb.to_db | function | `(ratio)`<br>*``10*log10(ratio)`` with divide and invalid warnings silenced — average power, divide by baseline, then take the logarithm exactly once.* |
| jnwb.voltage_curvature_1d | function | `(lfp_matrix: numpy.ndarray, pitch_um: float, axis: int = 0, *, bad_channel_mask: numpy.ndarray | None = None) -> numpy.ndarray`<br>*Compute the discrete second spatial derivative of extracellular potential along a laminar probe.* |
| jnwb.wavelet_coherence | function | `(x: np.ndarray, y: np.ndarray, fs: float, freqs_hz: Any, *, n_cycles: Union[float, np.ndarray] = 5.0, exclude_coi: bool = True, coi_sigma: Optional[float] = None, n_surrogates: int, rng: RNGLike = 42, signal_class: Union[str, Tuple[str, str]] = _OMITTED) -> WaveletCoherenceResult`<br>*Compute time-frequency across-trial Morlet wavelet coherence, imaginary coherency, and wPLI.* |
| jnwb.wpli | function | `(x: numpy.ndarray, y: numpy.ndarray, fs: float | None = None, sampling_rate: float | None = None, freq_range_hz: Tuple[float, float] = (1.0, 90.0), nperseg: int | None = None, noverlap: int | None = None, device: str = 'cpu', *, freq_range: Tuple[float, float] = (1.0, 90.0), detrend: str | bool | None = 'constant') -> Dict[str, typing.Any]`<br>*Weighted Phase Lag Index (wPLI) between two continuous signals.* |

## Module: jnwb.spiking

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.AvalancheResult | class | *Structured result of :func:`neuronal_avalanches`.* |
| jnwb.BranchingRatioResult | class | *Structured result of :func:`branching_ratio`.* |
| jnwb.CellAssembliesResult | class | *Result of :func:`detect_cell_assemblies` (Lopes-dos-Santos et al., 2013).* |
| jnwb.CrossCorrelogramResult | class | *Result of :func:`cross_correlogram`.* |
| jnwb.IntrinsicTimescaleResult | class | *Result of :func:`intrinsic_timescale` (Murray et al., 2014).* |
| jnwb.MeanMatchedFanoResult | class | *Structured result of :func:`mean_matched_fano_factor`.* |
| jnwb.PointProcessGLMResult | class | *Result of :func:`point_process_glm`.* |
| jnwb.PoissonHMMResult | class | *Result of :func:`poisson_hmm`.* |
| jnwb.PopulationCouplingResult | class | *Result of :func:`population_coupling` (Okun et al., 2015).* |
| jnwb.SpikeFieldCouplingResult | class | *Result of :func:`spike_field_coupling`.* |
| jnwb.SpikeRegularityResult | class | *Structured result of :func:`spike_regularity_and_bursts`.* |
| jnwb.SpikeTrainDistanceResult | class | *Result of :func:`spike_train_distance`.* |
| jnwb.SpikeTrainsCSR | class | *Read-only Compressed Sparse Row (CSR) multi-unit spike-train container.* |
| jnwb.SpikeTriggeredAverageResult | class | *Result of :func:`spike_triggered_average`.* |
| jnwb.branching_ratio | function | `(activity: typing.Any, *, bin_ms: float, min_lag_bins: int = 1, max_lag_bins: int | None = None, fit_model: str = 'exponential', n_bootstrap: int = 0, ci_level: float = 0.95, null_method: str, n_surrogates: int, rng: int | numpy.random._generator.Generator | None = 42, signal_class: typing.Any = _OMITTED) -> jnwb.spiking.BranchingRatioResult`<br>*Estimate the subsampling-invariant branching ratio via multistep regression.* |
| jnwb.classify_response_significance | function | `(metrics: Dict[str, float], zscore_threshold: float = 1.96, min_spike_count: int = 5, *, alpha: float = 0.05) -> Dict[str, bool | float]`<br>*Classify a unit's response against its baseline from `compute_response_metrics` output.* |
| jnwb.compute_response_metrics | function | `(spike_times: numpy.ndarray, epoch_onsets: numpy.ndarray, baseline_window_s: Tuple[float, float] | None = None, response_window_s: Tuple[float, float] | None = None, z_score: bool = True, *, baseline_window: Tuple[float, float] | None = None, response_window: Tuple[float, float] | None = None) -> Dict[str, typing.Any]`<br>*Compute firing rate and spike count metrics for stimulus responses.* |
| jnwb.cross_correlogram | function | `(source_spikes: typing.Any, target_spikes: typing.Any, *, bin_ms: float, max_lag_ms: float = 50.0, jitter_ms: float | None = 25.0, normalization: str = 'geometric_mean', n_surrogates: int, alpha: float = 0.05, rng: int | numpy.random._generator.Generator | None = 42) -> jnwb.spiking.CrossCorrelogramResult`<br>*Compute a jitter-corrected spike-train cross-correlogram (Amarasingham et al., 2012).* |
| jnwb.detect_cell_assemblies | function | `(activity: typing.Any, *, null_method: str, n_surrogates: int, alpha: float = 0.05, rotation: str = 'ica', n_assemblies: int | None = None, max_iter: int = 500, tol: float = 1e-06, rng: int | numpy.random._generator.Generator | None = 42, signal_class: typing.Any = _OMITTED) -> jnwb.spiking.CellAssembliesResult`<br>*Detect co-active neural cell assemblies via RMT-PCA and FastICA.* |
| jnwb.fano_factor | function | `(spike_times, onsets_s, *_positional, window_s: Tuple[float, float] = _REQUIRED, summary: str) -> Dict[str, typing.Any]`<br>*Fano factor per unit across trials, summarised over units (Churchland et al. 2010).* |
| jnwb.fleiss_kappa | function | `(counts: numpy.ndarray) -> float`<br>*Fleiss' kappa: chance-corrected agreement of many raters on nominal categories (Fleiss 1971).* |
| jnwb.gaussian_smooth_rate | function | `(rate: numpy.ndarray, bin_ms: float, sigma_ms: float = 20.0, axis: int = -1, nan_policy: str = 'propagate') -> numpy.ndarray`<br>*Apply symmetrical, acausal Gaussian smoothing to a binned firing rate trace.* |
| jnwb.intrinsic_timescale | function | `(activity: typing.Any, *, bin_ms: float, max_lag_ms: float | None = None, min_lag_ms: float | None = None, tau_bounds_ms: Tuple[float, float] | None = None, n_bootstrap: int = 0, ci_level: float = 0.95, rng: int | numpy.random._generator.Generator | None = 42, signal_class: typing.Any = _OMITTED) -> jnwb.spiking.IntrinsicTimescaleResult`<br>*Estimate neural intrinsic timescale via exponential autocorrelation decay.* |
| jnwb.mean_matched_fano_factor | function | `(counts: typing.Any, *, n_resamples: int, n_bins: int | None, bin_width: float | None = None, rng: int | numpy.random._generator.Generator | None = 42, weighted: bool = True, ci_level: float = 0.95, min_matched_points: int = 5, eps: float = 0.01, signal_class: typing.Any = _OMITTED) -> jnwb.spiking.MeanMatchedFanoResult`<br>*Compute time-resolved mean-matched Fano factor (Churchland et al., 2010).* |
| jnwb.network_burst_index | function | `(spike_times, *_positional, window_s: Tuple[float, float] = _REQUIRED, bin_ms: float, threshold_hz: float, min_duration_ms: float) -> Dict[str, typing.Any]`<br>*Fraction of spikes inside network bursts found from the population rate (Wagenaar et al. 2006).* |
| jnwb.neuronal_avalanches | function | `(activity: typing.Any, *, threshold: float = 0.0, size_min: float | None = None, size_max: float | None = None, duration_min: int | None = None, duration_max: int | None = None, min_avalanches: int = 10, null_method: str, n_surrogates: int, rng: int | numpy.random._generator.Generator | None = 42, signal_class: typing.Any = _OMITTED) -> jnwb.spiking.AvalancheResult`<br>*Extract neuronal avalanches and test power-law, Vuong LLR, and crackling scaling.* |
| jnwb.noise_correlation | function | `(counts, condition_id, *, min_trials: int) -> Dict[str, typing.Any]`<br>*Trial-based noise correlation: Pearson r of within-condition residual counts (Cohen and Kohn 2011).* |
| jnwb.pairwise_phase_consistency | function | `(phases: numpy.ndarray, axis: int = -1) -> float | numpy.ndarray`<br>*Compute the Pairwise Phase Consistency (PPC) across angular samples (Vinck et al., 2010).* |
| jnwb.phase_locking_index | function | `(unit_spike_times: numpy.ndarray, lfp_phase: numpy.ndarray, lfp_timestamps: numpy.ndarray, n_bins: int = 18) -> Dict[str, float | numpy.ndarray]`<br>*Compute circular phase distribution and Rayleigh non-uniformity test of spikes relative to LFP phase.* |
| jnwb.point_process_glm | function | `(y: numpy.ndarray, X: numpy.ndarray, *, bin_s: float, feature_groups: collections.abc.Mapping | None = None, ridge_grid: float | collections.abc.Sequence | None = None, n_folds: int = 5, groups: numpy.ndarray | None = None, standardize: bool = True, max_iter: int = 200, tol: float = 1e-08, rng: int | numpy.random._generator.Generator | None = 42, signal_class: typing.Any = _OMITTED) -> jnwb.spiking.PointProcessGLMResult`<br>*Fit a regularized log-link Poisson point-process GLM with nested deviance partitioning.* |
| jnwb.poisson_hmm | function | `(spike_counts: numpy.ndarray, *, bin_s: float, n_states: int, max_iter: int = 100, tol: float = 1e-06, n_restarts: int = 5, n_folds: int = 0, rng: int | numpy.random._generator.Generator | None = 42, signal_class: str = _OMITTED) -> jnwb.spiking.PoissonHMMResult`<br>*Fit a discrete-state multivariate Poisson Hidden Markov Model to binned spike counts.* |
| jnwb.population_coupling | function | `(activity: typing.Any, *, bin_ms: float, sigma_ms: float | None = 12.0, max_lag_ms: float = 0.0, n_surrogates: int, surrogate_method: str = 'circular_shift', rng: int | numpy.random._generator.Generator | None = 42) -> jnwb.spiking.PopulationCouplingResult`<br>*Compute single-neuron population coupling via leave-one-out stPR.* |
| jnwb.spike_count_correlation | function | `(spike_times, *_positional, window_s: Tuple[float, float] = _REQUIRED, bin_ms: float) -> Dict[str, typing.Any]`<br>*Mean pairwise Pearson correlation of binned spike counts (Cohen and Kohn 2011).* |
| jnwb.spike_field_coupling | function | `(spike_times: numpy.ndarray | Sequence[numpy.ndarray], field: numpy.ndarray, fs: float, freqs_hz: Sequence[float], *, t0_s: float = 0.0, n_cycles: float | Sequence[float] = 5.0, exclude_coi: bool = True, coi_sigma: float | None = None, n_surrogates: int, surrogate_method: str = 'circular_shift', rng: int | numpy.random._generator.Generator | None = 42) -> jnwb.spiking.SpikeFieldCouplingResult`<br>*Compute frequency-resolved spike-field phase coupling (PPC0, PPC1, PPC2, PLV).* |
| jnwb.spike_regularity_and_bursts | function | `(spike_times: typing.Any, *, refractory_ms: float = 5.0, surprise_threshold: float = 3.0, min_burst_spikes: int = 3, duration_s: float | None = None, signal_class: typing.Any = _OMITTED) -> jnwb.spiking.SpikeRegularityResult`<br>*Compute rate-invariant firing regularity (CV2, Lv, LvR) and Poisson-surprise bursts.* |
| jnwb.spike_train_distance | function | `(trains: typing.Any, other: typing.Any = None, *, method: str, q_hz: typing.Any = None, tau_s: typing.Any = None) -> jnwb.spiking.SpikeTrainDistanceResult`<br>*Compute exact Victor-Purpura or van Rossum spike-train metric distances.* |
| jnwb.spike_triggered_average | function | `(spike_times: numpy.ndarray | typing.Any, field: numpy.ndarray, fs: float, *, win_ms: Tuple[float, float], t0_s: float = 0.0, baseline_ms: Tuple[float, float] | None = None, detrend: str | None = None, n_surrogates: int, surrogate_method: str = 'circular_shift', alpha: float = 0.05, rng: int | numpy.random._generator.Generator | None = 42) -> jnwb.spiking.SpikeTriggeredAverageResult`<br>*Compute time-domain spike-triggered average (STA) of a continuous signal.* |

## Module: jnwb.statistics

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.StatisticalAnalysis | class | *Dual statistical testing with honest multiple-comparison handling.* |
| jnwb.assign_subblock_quartiles | function | `(epochs_df: pd.DataFrame, n_quantiles: int = 4) -> np.ndarray`<br>*Assign each row a temporal quantile bucket 0..n_quantiles-1 by its own start_time order.* |
| jnwb.clopper_pearson | function | `(k: int, n: int, alpha: float = 0.05) -> Tuple[float, float]`<br>*Exact (Clopper-Pearson) binomial confidence interval via the Beta-quantile form.* |
| jnwb.cluster_permutation_test | function | `(X: np.ndarray, Y: np.ndarray, *, paired: bool = False, groups: Optional[Union[np.ndarray, Tuple[np.ndarray, np.ndarray]]] = None, scheme: Optional[str] = None, threshold: float = 2.0, cluster_alpha: Optional[float] = None, adjacency: Optional[Any] = None, n_permutations: int = 1000, tail: str = 'both', rng: RNGLike = 0, n_jobs: int = 1) -> Dict[str, Any]`<br>*Non-parametric cluster-based permutation test for multidimensional signals (Maris & Oostenveld, 2007).* |
| jnwb.cross_modal_comparison | function | `(tfr_data: np.ndarray, spike_data: np.ndarray, lag_range_ms: Tuple[int, int] = (-500, 500), bin_ms: Optional[float] = None, n_permutations: int = 1000, rng: RNGLike = None, *, seed: Any = None) -> Dict`<br>*Trial-averaged correlation between a TFR-derived signal and a spike-count signal.* |
| jnwb.detect_trial_cycles | function | `(epochs_df: pd.DataFrame, gap_factor: float = 10.0) -> np.ndarray`<br>*Detect temporal cluster ("cycle") boundaries in a trial table via a gap threshold.* |
| jnwb.effective_sample_size | function | `(x: np.ndarray) -> float`<br>*Effective number of independent samples in autocorrelated data.* |
| jnwb.exact_sign_flip | function | `(diffs: Union[Sequence[float], np.ndarray], alternative: str = 'two-sided', n_mc: int = 10000, rng: RNGLike = 42) -> Tuple[float, float, float]`<br>*Exact paired sign-flip permutation test for paired sample differences.* |
| jnwb.fdr_correct | function | `(p_values: Union[Sequence[float], np.ndarray], method: str = 'bh') -> np.ndarray`<br>*Benjamini-Hochberg (or compatible) FDR across a hypothesis family.* |
| jnwb.fire_indicator | function | `(spike_times: np.ndarray, onsets_s: np.ndarray, *_positional, window_ms = _REQUIRED) -> np.ndarray`<br>*Vectorized boolean fire indicator, one entry per onset, constant window.* |
| jnwb.fires_in_window | function | `(spike_times: np.ndarray, onset_s: float, *_positional, window_ms = _REQUIRED) -> bool`<br>*True iff >=1 spike has ``spike - onset_s`` in ``[window_ms[0]/1000, window_ms[1]/1000)``.* |
| jnwb.mann_whitney_p_floor | function | `(n1: int, n2: int, alternative: str = 'two-sided') -> float`<br>*Attainable minimal non-zero p-value floor for a Mann-Whitney U test without ties.* |
| jnwb.paired_fire_prob_test | function | `(fires_target: np.ndarray, fires_null: np.ndarray, n_shuffles: int, n_bootstrap: int, rng: RNGLike) -> Dict`<br>*Paired binary test: P(fire &#124; target window) vs P(fire &#124; paired baseline window).* |
| jnwb.rate_in_window | function | `(spike_times: np.ndarray, onset_s: float, *_positional, window_ms: Tuple[float, float] = _REQUIRED) -> float`<br>*Firing rate (Hz) of spikes with ``spike - onset_s`` in ``[window_ms[0]/1000, window_ms[1]/1000)``.* |
| jnwb.shuffle_pvalue_paired | function | `(a: np.ndarray, b: np.ndarray, n_shuffles: int, rng: RNGLike, alternative: str = 'two-sided') -> Tuple[float, float]`<br>*Shuffle-controlled p-value for ``mean(a - b)`` via paired sign-flips.* |
| jnwb.shuffle_pvalue_unpaired | function | `(a: np.ndarray, b: np.ndarray, n_shuffles: int, rng: RNGLike, alternative: str = 'two-sided') -> Tuple[float, float]`<br>*Shuffle-controlled p-value for ``mean(a) - mean(b)`` via label-shuffling.* |
| jnwb.shuffle_r2_ci | function | `(y_true: np.ndarray, y_score: np.ndarray, groups: Optional[np.ndarray] = None, n_shuffle: int = 200, rng: RNGLike = 42, *, random_state: Any = 42) -> Dict[str, float]`<br>*R^2 (squared Pearson correlation) between a continuous score and a 0/1 label, with a shuffle-null 95% CI.* |

## Module: jnwb.tfr

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.ComplexTFR | class | *Container for complex Time-Frequency Representation outputs.* |
| jnwb.complex_tfr | function | `(data: np.ndarray, fs: float, freqs_hz: np.ndarray = <required>, n_cycles: Union[float, np.ndarray] = 5.0, time_axis: int = -1, normalization: str = 'amplitude', dtype: np.dtype = <class 'numpy.complex128'>, coi_sigma: Optional[float] = None, device: str = 'cpu', *, freqs: np.ndarray = <required>) -> ComplexTFR`<br>*Compute complex Time-Frequency Representation via Morlet wavelet convolution.* |
| jnwb.morlet_wavelet | function | `(f0_hz: float = <required>, fs: float = <required>, n_cycles: float = 5.0, normalization: str = 'amplitude', cutoff_sigma: float = 4.0, *, f0: float = <required>) -> Tuple[np.ndarray, np.ndarray]`<br>*Generate a discrete complex Morlet wavelet kernel.* |

## Module: jnwb.tfr_accumulator

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.TFRAccumulator | class | *Poolable sufficient statistics for complex TFR. Accumulate in float64/complex128.* |
| jnwb.assert_mergeable | function | `(attrs_a: Dict, attrs_b: Dict) -> None`<br>*Verify two accumulator attribute dicts share matching provenance metadata.* |

## Module: jnwb.trajectory

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.CrossValidatedPCAResult | class | *Result of :func:`cross_validated_pca`.* |
| jnwb.DMDResult | class | *Structured result of :func:`dynamic_mode_decomposition`.* |
| jnwb.DPCAResult | class | *Result of :func:`dpca`.* |
| jnwb.FactorAnalysisResult | class | *Result of :func:`factor_analysis`.* |
| jnwb.GEDResult | class | *Structured result of :func:`jnwb.ged`.* |
| jnwb.GPFAResult | class | *Structured result of :func:`gpfa`.* |
| jnwb.IntrinsicDimensionalityResult | class | *Structured result of :func:`intrinsic_dimensionality`.* |
| jnwb.JPCAResult | class | *Result of :func:`jpca`.* |
| jnwb.SubspaceAlignmentResult | class | *Result of :func:`subspace_alignment`.* |
| jnwb.TCAResult | class | *Structured result of :func:`tensor_component_analysis`.* |
| jnwb.TrajectoryTanglingResult | class | *Result of :func:`trajectory_tangling`.* |
| jnwb.build_time_resolved_matrix | function | `(session, area: str, epochs_df: pandas.DataFrame, time_window_ms: Tuple[float, float], bin_ms: float = 20.0, quality: str | None = None, *, bin_size_ms: typing.Any = 20.0, label: Literal['center', 'right'] = 'center') -> Tuple[numpy.ndarray, List[int], numpy.ndarray]`<br>*Build a trial-by-trial time-resolved population spike count matrix.* |
| jnwb.compute_population_trajectory | function | `(session, area: str, epochs_df: pandas.DataFrame, time_window_ms: Tuple[float, float], bin_ms: float = 20.0, n_components: int = 3, quality: str | None = None, device: str = 'cpu', *, bin_size_ms: typing.Any = 20.0, label: Literal['center', 'right'] = 'center') -> Dict[str, numpy.ndarray | List[int] | float | str]`<br>*Compute population trajectory using standardized correlation PCA (SVD). Supports GPU SVD acceleration via PyTorch if device='cuda' and CUDA is available.* |
| jnwb.cross_validated_pca | function | `(x1: typing.Any, x2: typing.Any, *, n_components: int | None = None, center: bool = True, symmetrize: bool = True, fit_range: Tuple[int, int] | None = None, signal_class: typing.Any = _OMITTED) -> jnwb.trajectory.CrossValidatedPCAResult`<br>*Estimate the cross-validated shared-variance eigenspectrum across independent repeats.* |
| jnwb.dpca | function | `(X: numpy.ndarray, *, n_components: int = 3, marginalizations: Mapping[str, Sequence[Tuple[int, ...]]] | None = None, regularization: float = 0.0001, n_surrogates: int, rng: int | numpy.random._generator.Generator | None = 42, signal_class: str = _OMITTED) -> jnwb.trajectory.DPCAResult`<br>*Demixed principal component analysis decomposing variance by experimental factors.* |
| jnwb.dynamic_mode_decomposition | function | `(data: typing.Any, dt_s: float, *, rank: int | float | None = None, n_delays: int = 1, exact: bool = True, center: bool = False, n_folds: int = 0, null_method: str, n_surrogates: int, rng: int | numpy.random._generator.Generator | None = 42, signal_class: typing.Any = _OMITTED) -> jnwb.trajectory.DMDResult`<br>*Compute exact or projected Dynamic Mode Decomposition (DMD).* |
| jnwb.factor_analysis | function | `(X: numpy.ndarray, *, n_factors: int | collections.abc.Sequence, n_folds: int = 5, groups: numpy.ndarray | None = None, max_iter: int = 200, tol: float = 1e-06, min_private_var: float = 1e-06, rng: int | numpy.random._generator.Generator | None = 42, signal_class: typing.Any = _OMITTED) -> jnwb.trajectory.FactorAnalysisResult`<br>*Decompose population covariance into shared latent factors and private noise via EM.* |
| jnwb.ged | function | `(signal: typing.Any, reference: typing.Any, *, n_components: int | None = None, rank_tol: float = 1e-06, reg: float = 0.0, center: bool = True, n_surrogates: int, rng: int | numpy.random._generator.Generator | None = 42, signal_class: typing.Any = _OMITTED) -> jnwb.trajectory.GEDResult`<br>*Compute Generalized Eigendecomposition (GED) contrasting two neural datasets.* |
| jnwb.gpfa | function | `(spike_counts: typing.Any, *, bin_s: float, n_components: int | Sequence[int] = 3, sqrt_transform: bool = True, n_folds: int = 0, max_iter: int = 100, tol: float = 1e-06, min_var_frac: float = 0.01, max_tau_s: float = 10.0, init_tau_s: float | None = None, rng: int | numpy.random._generator.Generator | None = 42, signal_class: typing.Any = _OMITTED) -> jnwb.trajectory.GPFAResult`<br>*Fit Gaussian-Process Factor Analysis (GPFA) to single-trial neural activity.* |
| jnwb.intrinsic_dimensionality | function | `(X: typing.Any, *, k: int | Sequence[int] = 10, discard_fraction: float = 0.1, standardize: bool = False, n_bootstrap: int = 0, ci_level: float = 0.95, subsample_fraction: float = 0.8, rng: int | numpy.random._generator.Generator | None = 42, signal_class: typing.Any = _OMITTED) -> jnwb.trajectory.IntrinsicDimensionalityResult`<br>*Estimate nonlinear intrinsic manifold dimensionality vs linear participation ratio.* |
| jnwb.jpca | function | `(trajectories: numpy.ndarray, *, dt_s: float, n_components: int = 6, subtract_cross_condition_mean: bool = True, n_surrogates: int, surrogate_method: str = 'tme', rng: int | numpy.random._generator.Generator | None = 42, signal_class: str = _OMITTED) -> jnwb.trajectory.JPCAResult`<br>*Fit jPCA rotational dynamics with a covariance-matched tensor surrogate null.* |
| jnwb.subspace_alignment | function | `(A: numpy.ndarray, B: numpy.ndarray, *, n_dims: int | None = None, input_mode: str = 'data', n_surrogates: int, rng: int | numpy.random._generator.Generator | None = 42, signal_class: typing.Any = _OMITTED) -> jnwb.trajectory.SubspaceAlignmentResult`<br>*Measure geometric alignment and orthogonality between two neural subspaces.* |
| jnwb.tensor_component_analysis | function | `(data: typing.Any, *, n_components: int, nonnegative: bool = False, n_restarts: int = 3, max_iter: int = 200, tol: float = 1e-06, ridge: float = 1e-08, cv_fraction: float = 0.0, rng: int | numpy.random._generator.Generator | None = 42, signal_class: typing.Any = _OMITTED) -> jnwb.trajectory.TCAResult`<br>*Decompose a 3-D neural tensor via CP-ALS or Nonnegative CP-HALS (TCA).* |
| jnwb.trajectory_tangling | function | `(trajectories: typing.Any, *, dt_s: float, eps_fraction: float = 0.1, derivative: str = 'central', scope: str = 'pooled', n_components: int | None = None, signal_class: typing.Any = _OMITTED) -> jnwb.trajectory.TrajectoryTanglingResult`<br>*Compute neural population trajectory tangling (Russo et al., 2018).* |

## Module: jnwb.unit_quality

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.amplitude_cutoff | function | `(amplitudes, *, num_histogram_bins: int = 500, histogram_smoothing_value: float = 3.0) -> float`<br>*Fraction of a unit's spikes missing below the detection threshold, from its amplitudes.* |
| jnwb.isi_cv | function | `(spike_times) -> float`<br>*Coefficient of variation of the inter-spike intervals (Shinomoto et al. 2009, eq. 1).* |
| jnwb.presence_ratio | function | `(spike_times, blocks) -> float`<br>*Fraction of caller-given blocks that hold at least one spike (Siegle et al. 2021).* |
| jnwb.refractory_contamination | function | `(spike_times, *, duration_s: float, refractory_ms: float, censored_ms: float) -> Dict[str, Any]`<br>*Fraction of a unit's spikes that come from a contaminating source (Hill et al. 2011).* |
| jnwb.repolarization_slope | function | `(waveform, fs: float, *, upsampling_factor: float = 2.4390243902439024, window_samples: int = 20) -> float`<br>*Slope of the return towards baseline after the largest deflection (Jia et al. 2019).* |
| jnwb.screen_units_against_labels | function | `(metrics, labels, session_id, *, metric_columns, classifier, min_units, rng) -> dict`<br>*Held-out agreement, per session, between a linear-SVM screen and caller labels.* |
| jnwb.spatial_derivative_sharpness | function | `(waveform, channel_positions, *, threshold: float) -> Dict[str, Any]`<br>*How sharply amplitude falls from the peak channel to its nearest channels.* |
| jnwb.waveform_features | function | `(waveform, fs: float) -> Dict[str, Any]`<br>*Peak channel, amplitude, trough-to-peak duration, peak-trough ratio and polarity.* |
| jnwb.waveform_flatness | function | `(waveform, *, threshold: float) -> Dict[str, Any]`<br>*Whether a mean waveform is flat: its peak-channel amplitude is below `threshold`.* |
| jnwb.waveform_halfwidth | function | `(waveform, fs: float, *, upsampling_factor: float = 2.4390243902439024) -> float`<br>*Width of the largest deflection at half its height, in ms (Jia et al. 2019).* |
| jnwb.waveform_snr | function | `(spike_waveforms) -> float`<br>*Signal-to-noise ratio of one unit on one channel (Siegle et al. 2021, Methods).* |
| jnwb.waveform_spread | function | `(waveform, *, site_spacing_um: float, threshold: float = 0.12, site_range: int = 16, site_step: int = 2, outlier_z: float = 1.5) -> float`<br>*Extent along the probe of the channels that carry the unit, in micrometers (Jia et al. 2019).* |

## Module: jnwb.viz

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.apply_tight_auto_axis | function | `(ax, x_span: Tuple[float, float] | None = None, y_margin: float = 0.12)`<br>*Pin the x-axis to ``x_span`` and fit the y-axis to the plotted lines.* |
| jnwb.raster_psth | function | `(st, onsets, win_ms, bin_ms: float = 10.0, *, label: Literal['center', 'right'] = 'center')`<br>*Trial-averaged PSTH (mean + SEM firing rate per bin) for a raw spike-time array against an explicit onset array -- raw arrays in, no session/unit_id lookup. Distinct from :func:`jnwb.spiking.compute_response_metrics`'s single-response-window-scalar contract: this returns the full time-binned PSTH curve.* |
| jnwb.resample_onsets | function | `(onsets: numpy.ndarray, target_n: int = 100, rng: int | numpy.random._generator.Generator | None = 42, *, random_state: typing.Any = 42) -> numpy.ndarray`<br>*Resample a trial-onset array to exactly ``target_n`` onsets (with replacement if there are fewer than ``target_n`` available), for a consistent raster trial count across units with different trial counts.* |
| jnwb.save_figure_suite | function | `(figures: List[matplotlib.figure.Figure], output_dir: str | pathlib.Path, basename: str, dpi: int = 300, formats: Sequence[str] = ('png', 'pdf')) -> None`<br>*Save a suite of figures to disk with consistent naming.* |
| jnwb.setup_vector_graphics | function | `()`<br>*Enforce editable vector SVG font rendering in Adobe Illustrator / Inkscape.* |

## Module: jnwb.wavemap

| Symbol | Type | Signature / Description |
|---|---|---|
| jnwb.WaveMAPResult | class | *What `wavemap` returns.* |
| jnwb.align_waveforms | function | `(waveforms, fs: float, *, pre_s: float = 0.0004, post_s: float = 0.0012) -> Tuple[np.ndarray, np.ndarray]`<br>*Cut each mean waveform to the window ``[trough - pre_s, trough + post_s)``.* |
| jnwb.normalize_waveforms | function | `(waveforms, *, subtract_mean: bool = True) -> np.ndarray`<br>*Scale each row so its largest absolute value is 1, after removing its mean.* |
| jnwb.wavemap | function | `(waveforms, *, resolution: float, n_neighbors: int = 20, min_dist: float = 0.1, metric: str = 'euclidean', embedding: bool = True, rng: RNGLike = 42) -> WaveMAPResult`<br>*Cluster normalized mean waveforms on their UMAP graph with Louvain (Lee et al. 2021).* |
| jnwb.wavemap_resolution_sweep | function | `(waveforms, resolutions: Sequence[float], *, n_runs: int = 25, fraction: float = 0.8, n_neighbors: int = 20, metric: str = 'euclidean', rng: RNGLike = 42) -> Dict[str, np.ndarray]`<br>*Modularity and cluster count across resolutions, over random subsets of units.* |

## Experimental

Outside `jnwb.__all__`, imported by name, with no stability promise: a release may change or remove them without a deprecation.

| Symbol | Type | Description |
|---|---|---|
| `jnwb.bilinear` | module | *Optional/experimental: bilinear (rank-K) logistic regression for 2D neural decoding.* |
| `jnwb.nam` | module | *Optional/experimental: Neural Additive Model (NAM) for (N x T) decoding.* |
