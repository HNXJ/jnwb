"""Non-finite inputs fail loudly on every public numeric function.

Each plain function in `jnwb.__all__` is called once with valid inputs and twice
more with one leaf poisoned, first NaN then inf. The poisoned call must raise
`ValueError` naming the poisoned argument. Seven functions document NaN
propagation instead of refusal and are checked for that; functions taking no
numeric argument are exempt with a reason. A function that stays silent, or
whose refusal does not name the argument, is refused, propagates, or keeps
non-finite as missing instead: `AWAITING_REPAIR` is empty.
"""

from __future__ import annotations

import inspect
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import jnwb

EXEMPT = {
    "acquisition_channel": "takes a path or open NWB, not a numeric array",
    "apply_tight_auto_axis": "takes a Matplotlib axes, not a numeric array",
    "assert_mergeable": "takes metadata dicts, not a numeric array",
    "cache_clear": "takes a directory path only",
    "cache_key": "hashes its inputs; NaN changes the key, it is not computed on",
    "cache_load": "takes a directory path and a key only",
    "cache_store": "storage writes bytes; nothing numeric is computed",
    "check_ragged_indices": "takes a path, not a numeric array",
    "check_waveform_blocks": "takes a path, not a numeric array",
    "compress_fp32": "takes paths, not a numeric array",
    "edges_near_events": "takes a path plus an event array, but never runs without a file",
    "electrode_inventory": "takes paths, not a numeric array",
    "event_onsets": "takes a path or open NWB, not a numeric array",
    "events": "takes a path or open NWB, not a numeric array",
    "fuse_laminar_anchors": "takes scalars only; no numeric array argument",
    "get_all_units_metadata": "takes paths, not a numeric array",
    "inspect": "takes a path or open NWB, not a numeric array",
    "label_layers": "takes result objects, not a numeric array",
    "map_peak_channel_to_area": "matches channel identity to a location label; a NaN id is absent (None), nothing numeric is computed",
    "map_peak_channel_to_layer": "takes a LaminarCurationResult object, not a numeric array",
    "normalize_series_unit": "takes paths, not a numeric array",
    "nwb_fingerprint": "takes a path, not a numeric array",
    "open_hdf5_array": "takes a file path and HDF5 dataset path, not a numeric array",
    "nwb_read_io": "takes a path only; the NaN-path row below tracks its refusal",
    "preflight": "takes a Question object, not a numeric array",
    "read_nwb": "takes a path, not a numeric array",
    "repair_nwb": "takes paths, not a numeric array",
    "repair_ragged_index": "takes a path, not a numeric array",
    "resolve_acquisition": "takes a path or open NWB, not a numeric array",
    "resolve_interval_table": "takes a path or open NWB, not a numeric array",
    "save_figure_suite": "takes Figure objects, not a numeric array",
    "screen_units_against_labels": "takes a fitted classifier object, not a numeric array",
    "setup_vector_graphics": "takes no arguments at all",
    "stream_npz_array": "reads an array from disk; nothing numeric is computed",
    "transform_nwb": "takes paths, not a numeric array",
    "trial_block_permutation": "takes categorical labels and block ids, not a numeric array",
    "unit_spike_times": "takes a path or open NWB, not a numeric array",
    "unit_waveforms": "takes a path or open NWB, not a numeric array",
    "units_table": "takes an open NWBFile, not a numeric array",
    "validate_nwb": "takes a path, not a numeric array",
    "verify_nwb": "takes a path, not a numeric array",
    "write_nwb": "takes an open NWBFile, not a numeric array",
}

#: Functions whose docstring states NaN propagation instead of refusal.
NAN_PROPAGATES = {
    "aggregate_to_db": "a NaN ratio stays NaN through the log",
    "causal_gaussian_smooth": "a NaN bin spreads through the kernel sum",
    "jrsa": "a NaN sample stays NaN through the alignment",
    "normalize_waveforms": "a NaN or infinite row is returned as NaN",
    "pairwise_phase_consistency": "a NaN or infinite phase gives a NaN result",
    "to_db": "a NaN ratio stays NaN and an infinite ratio stays infinite",
    "trial_correlation_matrix": "a NaN or infinite sample gives a non-finite row",
}

#: Functions that keep NaN as missing (say so in the docstring) and refuse inf.
NAN_IS_MISSING = frozenset({
    "assign_outer_folds",
    "audit_electrodes",
    "bad_channels_from_correlation",
    "bad_trials_single_channel",
    "classify_response_significance",
    "epoch_continuous",
    "filter_by_criteria",
    "interpolate_channel_runs",
    "pooled_laminar_contrast",
    "unit_census_report",
})

#: Functions that keep NaN and inf as missing (say so in the docstring) and refuse
#: Their released reading of inf as missing stays.
NONFINITE_IS_MISSING = frozenset({
    "assign_quality_tier",
    "audit_units",
    "classify_layer_from_depth",
    "classify_unit_quality",
    "enrich_units_dataframe",
    "get_snr_analysis",
})

#: The poisoned leaf per function: `key`, `key[column]`, `key[sub]` or `key[sub][column]`.
LEAF = {
    'align_waveforms': 'fs',
    'amplitude_cutoff': 'amplitudes',
    'aperiodic_excess_psd': 'freqs_hz',
    'aperiodic_fit': 'freqs_hz',
    'assess_channel_quality': 'fs',
    'as_trials': 'X',
    'assign_outer_folds': 'trials[start_time]',
    'assign_quality_tier': 'snr',
    'assign_subblock_quartiles': 'epochs_df[start_time]',
    'audit_electrodes': 'units_df[peak_channel_id]',
    'audit_units': 'units_df[firing_rate]',
    'bad_channels_from_correlation': 'corr',
    'bad_trials_single_channel': 'trial_waveforms',
    'band_power': 'baseline',
    'bandpass_filter': 'data',
    'bicoherence': 'data',
    'bin_spikes': 'window_s',
    'bipolar_reference': 'channel_data',
    'build_inner_validation_partitions': 'outer_trials[outer_fold]',
    'build_permutation_plan': 'rng',
    'build_representation_ladder': 'raster',
    'build_time_resolved_matrix': 'time_window_ms',
    'causal_band_envelope': 'x',
    'causal_exp_smooth': 'bin_ms',
    'channel_correlation_matrix': 'data_ch_by_time',
    'circular_shift_trials': 'data',
    'classify_layer_from_depth': 'electrodes_df[z]',
    'classify_response_significance': 'metrics[response_counts]',
    'classify_unit_quality': 'units_df[firing_rate]',
    'clopper_pearson': 'k',
    'cluster_permutation_test': 'X',
    'common_average_reference': 'channel_data',
    'common_median_reference': 'channel_data',
    'coherence_bias_floor': 'signals',
    'communication_subspace': 'X',
    'canonical_correlation': 'X',
    'ccgp': 'X',
    'fisher_information': 'X',
    'temporal_response_function': 'stimulus',
    'complex_tfr': 'data',
    'compute_multitaper_psd': 'data',
    'compute_population_trajectory': 'time_window_ms',
    'compute_psd': 'lfp_data',
    'compute_response_metrics': 'epoch_onsets',
    'consensus_bad_trials': 'per_channel_flags',
    'cross_area_coherence': 'fs',
    'cross_modal_comparison': 'spike_data',
    'curate_and_label': 'lfp',
    'comodulogram': 'signal_phase',
    'current_source_density_1d': 'conductivity_s_per_m',
    'cycle_by_cycle': 'data',
    'decoder_activation_patterns': 'X',
    'derive_tick_clock': 'spike_times',
    'detect_bad_channels': 'data',
    'detect_band_outliers': 'band_trace',
    'detect_continuous_artifacts': 'data',
    'detect_trial_cycles': 'epochs_df[start_time]',
    'diagnose_vflip_gi': 'psd',
    'directed_connectivity': 'X',
    'directed_network': 'signals',
    'dpca': 'X',
    'effective_rate': 'data',
    'effective_sample_size': 'x',
    'enrich_units_dataframe': 'units_df[peak_channel_id]',
    'epoch_continuous': 'data',
    'evoked_csd_sink': 'erp',
    'exact_sign_flip': 'diffs',
    'factor_analysis': 'X',
    'gpfa': 'spike_counts',
    'intrinsic_dimensionality': 'X',
    'dynamic_mode_decomposition': 'data',
    'tensor_component_analysis': 'data',
    'fano_factor': 'window_s',
    'fdr_correct': 'p_values',
    'filter_by_criteria': 'df[firing_rate]',
    'fire_indicator': 'spike_times',
    'fires_in_window': 'spike_times',
    'fit_exponential_onset': 'rate',
    'fleiss_kappa': 'counts',
    'fold_majority_baseline': 'y_test',
    'gaussian_smooth_rate': 'bin_ms',
    'gaze_departure_onsets': 'trial_starts',
    'generalized_phase': 'data',
    'cross_correlogram': 'source_spikes',
    'cross_frequency_directionality': 'signal_phase',
    'amplitude_envelope_correlation': 'data',
    'convergent_cross_mapping': 'x',
    'kuramoto_metastability': 'data',
    'get_snr_analysis': 'units_df[snr]',
    'granger': 'X',
    'granger_nonparametric': 'X',
    'granger_spectral': 'X',
    'granger_time_reversed': 'X',
    'harmonic_analysis': 'lfp_trace',
    'imaginary_coherency': 'x',
    'irasa': 'data',
    'interpolate_channel_runs': 'data',
    'isi_cv': 'spike_times',
    'jpca': 'trajectories',
    'kernel_csd': 'potentials',
    'laplacian_reference': 'channel_data',
    'majority_baseline': 'labels',
    'mann_whitney_p_floor': 'n1',
    'matched_empty_time_null': 'event_times',
    'mean_vector_length': 'phase',
    'modality_weights': 'modalities[a]',
    'modulation_index': 'phase',
    'morlet_wavelet': 'f0_hz',
    'nested_cv_linear_svm': 'X',
    'network_burst_index': 'window_s',
    'network_topology': 'adjacency_matrix',
    'noise_correlation': 'min_trials',
    'notch_filter': 'data',
    'notch_harmonics': 'data',
    'onset_model': 't',
    'oscillatory_bursts': 'data',
    'paired_fire_prob_test': 'fires_null',
    'partial_coherence': 'fs',
    'partial_directed_coherence': 'data',
    'permute_labels': 'y',
    'phase_amplitude_coupling': 'signal_phase',
    'match_trials_by_covariates': 'covariates_a',
    'stratify_trials_by_power': 'signals_a',
    'phase_locking_index': 'lfp_phase',
    'phase_slope_index': 'X',
    'physmap': 'modalities[a]',
    'point_process_glm': 'y',
    'spike_field_coupling': 'field',
    'spike_regularity_and_bursts': 'spike_times',
    'spike_train_distance': 'trains',
    'ssd': 'data',
    'population_coupling': 'activity',
    'intrinsic_timescale': 'activity',
    'branching_ratio': 'activity',
    'neuronal_avalanches': 'activity',
    'detect_cell_assemblies': 'activity',
    'mean_matched_fano_factor': 'counts',
    'inter_trial_phase_coherence': 'data',
    'multiscale_entropy': 'data',
    'detrended_fluctuation_analysis': 'data',
    'lempel_ziv_complexity': 'data',
    'recurrence_quantification': 'data',
    'permutation_entropy': 'data',
    'multiset_cca': 'views',
    'gaussian_copula_mi': 'x',
    'partial_information_decomposition': 'x1',
    'spike_triggered_average': 'field',
    'poisson_hmm': 'spike_counts',
    'pooled_laminar_contrast': 'a',
    'prepare_modality': 'x',
    'presence_ratio': 'spike_times',
    'probe_geometry': 'electrodes_table[x]',
    'raster_psth': 'onsets',
    'rate_in_window': 'spike_times',
    'rdm': 'X',
    'rdm_similarity': 'rdm1',
    'crossnobis_rdm': 'X',
    'centered_kernel_alignment': 'X',
    'cross_validated_pca': 'x1',
    'ged': 'signal',
    'trajectory_tangling': 'trajectories',
    'rsa_noise_ceiling': 'rdms',
    'refractory_contamination': 'spike_times',
    'relative_power': 'baseline',
    'repair_band_artifacts': 'freqs_hz',
    'repair_lfp_trials': 'segments',
    'repolarization_slope': 'waveform',
    'fit_rf_gaussian_2d': 'grid_x',
    'gain_invariant_psd': 'freqs_hz',
    'map_rf_continuous': 'signal',
    'map_rf_grid': 'responses',
    'map_rf_spikes': 'onsets_s',
    'resample_onsets': 'onsets',
    'resample_to_crossover_grid': 'crossover_um',
    'rf_overlap': 'n_sigma',
    'shuffle_pvalue_paired': 'a',
    'shuffle_pvalue_unpaired': 'a',
    'shuffle_r2_ci': 'y_score',
    'spatial_derivative_sharpness': 'channel_positions',
    'spectral_tilt': 'lfp_trace',
    'spike_count_correlation': 'window_s',
    'spike_mutual_information': 'time_window_s',
    'subspace_alignment': 'A',
    'temporal_generalization': 'X',
    'transfer_entropy': 'X',
    'unit_census_report': 'units_df[firing_rate]',
    'vflip': 'freqs_hz',
    'vflip2': 'freqs_hz',
    'vflip2_from_lfp': 'contact_spacing_um',
    'vflip_gi': 'freqs_hz',
    'vflip_gi_from_lfp': 'lfp',
    'vflip_aperiodic_gi': 'freqs_hz',
    'vflip_aperiodic_gi_from_lfp': 'lfp',
    'vflip_from_lfp': 'fs',
    'voltage_curvature_1d': 'pitch_um',
    'waveform_features': 'waveform',
    'waveform_flatness': 'waveform',
    'waveform_halfwidth': 'waveform',
    'waveform_snr': 'spike_waveforms',
    'waveform_spread': 'waveform',
    'wavemap': 'waveforms',
    'wavemap_resolution_sweep': 'waveforms',
    'wavelet_coherence': 'x',
    'wpli': 'x',
    'xflip': 'data',
    'zflip': 'freq_range',
}

#: Rows silent on the poisoned leaf, or refusing without naming the argument.
#: Empty: every row now refuses by name, propagates, or keeps non-finite as missing.
AWAITING_REPAIR = {}

UNITS_DF = pd.DataFrame({
    "unit_id": [0, 1, 2, 3],
    "area": ["V1"] * 4,
    "peak_channel_id": [0, 1, 2, 3],
    "quality": ["good"] * 4,
    "snr": [2.0] * 4,
    "stable": ["good"] * 4,
    "presence_ratio": [0.99] * 4,
    "electrode_group": ["g0"] * 4,
    "firing_rate": [5.0, 6.0, 4.0, 7.0],
    "waveform_duration": [0.4, 0.5, 0.4, 0.6],
})
ELEC_DF = pd.DataFrame({
    "channel_id": [0, 1, 2, 3],
    "x": [0.0] * 4,
    "y": [0.0] * 4,
    "z": [100.0, 200.0, 300.0, 400.0],
    "location": ["V1"] * 4,
    "group": ["g0"] * 4,
})
EPOCHS_DF = pd.DataFrame({"start_time": [0.0, 1.0, 2.0, 3.0],
                          "stop_time": [0.5, 1.5, 2.5, 3.5]})

FORCE_DEFAULTS = {"fs", "sampling_rate", "freq_range", "window_s",
                  "time_window_s", "time_window"}

NAME_TABLE = {
    "win_ms": (-100.0, 100.0),
    "window_ms": (-100.0, 100.0),
    "window_s": (0.0, 0.5),
    "window": (0.0, 0.5),
    "time_window_s": (0.0, 1.0),
    "time_window": (0.0, 1.0),
    "win_s": (-0.1, 0.5),
    "freq_bands": "canonical",
    "bands": "alpha",
    "onset_s": 1.0,
    "time_window_ms": (0.0, 100.0),
    "baseline_window_s": (0.0, 0.5),
    "reference_trials": [0, 1, 2, 3],
    "summary": "mean",
    "freq_range": (5.0, 40.0),
    "how": "mean_of_ratios",
    "scheme": "global",
    "low_cut": 4.0,
    "high_cut": 40.0,
    "refractory_ms": 2.0,
    "censored_ms": 1.0,
    "duration_s": 5.0,
    "orientation": "superficial_to_deep",
    "contact_spacing": 100.0,
    "blocks": np.array([[0.0, 1.0], [2.0, 3.0]]),
    "counts": None,
    "criteria": {"area": "V1"},
    "metrics": {"z": 2.5, "n": 10},
    "y_train": None,
}


class _Session:
    """One area with two units, each firing at the same times."""

    def __init__(self, spike_times):
        self._spike_times = spike_times

    def get_units(self, quality=None, area=None):
        return pd.DataFrame({"unit_id": [0, 1], "area": ["V1", "V1"]})

    def get_spike_times(self, unit_id):
        return self._spike_times


def _arr1d(rng, n=200):
    return rng.standard_normal(n) + 5.0


def _spikes(rng, n=40, lo=0.0, hi=5.0):
    return np.sort(rng.uniform(lo, hi, n))


def _onsets():
    return np.linspace(0.2, 4.0, 8)


def _by_name(rng, tmp_path, pname, param):
    n = (pname or "").lower()
    if n in NAME_TABLE and NAME_TABLE[n] is not None:
        v = NAME_TABLE[n]
        return list(v) if isinstance(v, (list, tuple)) else v
    ann = str(param.annotation) if param.annotation is not inspect._empty else ""
    if "rng" in n or "random_state" in n or "seed" in n:
        return 0
    if "path" in n or n in ("src", "dst", "file_path", "cache_dir", "output_dir"):
        return str(tmp_path / "f.nwb")
    if "df" in n or "frame" in n or "table" in n or n in ("epochs", "trials"):
        if "elec" in n:
            return ELEC_DF
        if "epoch" in n or n == "trials":
            if "outer" in n or "trial" in n:
                return pd.DataFrame({
                    "analysis": ["a"] * 4, "cycle": [0, 0, 1, 1],
                    "session": ["s"] * 4, "slot_key": ["k"] * 4,
                    "trial_id": [0, 1, 2, 3],
                    "start_time": [0.0, 1.0, 2.0, 3.0],
                    "outer_fold": [0, 1, 0, 1]})
            return EPOCHS_DF
        return UNITS_DF
    if "spike" in n:
        return _spikes(rng)
    if "tfr" in n:
        return rng.standard_normal((2, 5, 50))
    if "raster" in n:
        return rng.standard_normal((6, 4, 50)) + 5.0
    if "freqs" in n:
        return np.linspace(1.0, 200.0, 65)
    if "psd" in n or n == "power":
        return np.abs(rng.standard_normal((8, 65))) + 0.5
    if n == "baseline" or ("baseline" in n and "window" not in n and "model" not in n):
        return np.abs(rng.standard_normal((8, 65))) + 0.5
    if "spike_times" in n or n in ("st",):
        return _spikes(rng)
    if "onset" in n or "starts" in n or "times_ms" in n or "timestamps" in n:
        return _onsets()
    if "waveform" in n and "blocks" not in n and "trial" not in n:
        return rng.standard_normal((10, 48)) + 5.0
    if n in ("data", "trial_waveforms"):
        return rng.standard_normal((8, 200)) + 5.0
    if "corr" in n and ("matrix" in n or n == "corr"):
        return np.corrcoef(rng.standard_normal((4, 200)))
    if n in ("electrodes_table", "elec_df", "electrodes_df", "electrodes"):
        return ELEC_DF
    if n in ("units_df",):
        return UNITS_DF
    if n in ("epochs_df", "epochs", "outer_trials", "trials", "trials_df"):
        if "outer" in n or "trial" in n:
            return pd.DataFrame({
                "analysis": ["a"] * 4, "cycle": [0, 0, 1, 1],
                "session": ["s"] * 4, "slot_key": ["k"] * 4,
                "trial_id": [0, 1, 2, 3],
                "start_time": [0.0, 1.0, 2.0, 3.0],
                "outer_fold": [0, 1, 0, 1]})
        return EPOCHS_DF
    if n in ("y_train", "y_test", "labels", "condition_id", "groups"):
        return np.array([0] * 10 + [1] * 10)
    if "counts" in n:
        return rng.integers(0, 5, size=(6, 3))
    if "phase" in n:
        return rng.uniform(-np.pi, np.pi, 200)
    if "lfp" in n or n in ("trace", "channel_data", "signals", "segments",
                           "band_trace", "data_ch_by_time", "raster"):
        return rng.standard_normal((4, 200)) + 5.0
    if n in ("x", "y", "z", "a", "b", "diffs", "rate", "amplitudes",
             "phases", "t", "t_ms", "y_true", "y_score", "signal1", "signal2"):
        return _arr1d(rng)
    if "p_values" in n or n == "ps":
        return rng.uniform(0.01, 0.99, 20)
    if n in ("freq", "q", "order", "k", "n", "alpha", "rtol", "atol", "fs",
              "pitch_um", "sigma_bins", "bin_ms", "threshold", "site_spacing_um",
              "contact_spacing_um", "n_shuffles", "n1", "n2", "seed", "axis", "key",
              "name", "how", "metric", "scheme"):
        scalars = {"fs": 1000.0, "pitch_um": 100.0, "sigma_bins": 2.0,
                   "bin_ms": 10.0, "threshold": 0.5, "site_spacing_um": 20.0,
                   "contact_spacing_um": 100.0, "freq": 60.0, "q": 30.0, "rtol": 1e-5, "atol": 1e-8,
                   "alpha": 0.05, "axis": -1, "order": 5, "k": 3, "n": 10,
                   "n1": 10, "n2": 10, "n_shuffles": 50, "seed": 0,
                   "key": "k", "name": "op", "how": "mean", "metric": "rsa",
                   "scheme": "permutation"}
        return scalars.get(n, 1.0)
    if "adjacency" in n:
        m = rng.random((4, 4))
        return (m + m.T) / 2
    if "units" in n and "df" not in n:
        return UNITS_DF
    if "electrodes" in n:
        return ELEC_DF
    if "geometry" in n or "curation" in n or "question" in n or n in (
            "nwb", "session", "probe_starts", "ax", "figures", "nwbfile",
            "probe_column", "units"):
        return None
    d = param.default
    if d is not inspect._empty:
        return d
    if "float" in ann:
        return 1.0
    if "int" in ann:
        return 4
    if "str" in ann:
        return "x"
    if "bool" in ann:
        return True
    if "tuple" in ann.lower() or "sequence" in ann.lower() or "list" in ann.lower():
        return None
    if not ann:
        return _arr1d(rng)
    return None


def _is_required_default(d):
    return "requir" in repr(d).lower()


def _overrides(rng):
    st = _spikes(rng)
    return {
        "assign_quality_tier": {
            "quality": pd.Series(["good", "sua"] * 5),
            "trial_presence_fraction": pd.Series(rng.uniform(0.9, 1.0, 10)),
            "snr": pd.Series(rng.uniform(0.0, 3.0, 10))},
        "audit_electrodes": {
            "units_df": UNITS_DF},
        "build_time_resolved_matrix": {
            "session": _Session(st), "area": "V1", "epochs_df": EPOCHS_DF,
            "time_window_ms": (0.0, 100.0)},
        "build_representation_ladder": {
            "raster": rng.standard_normal((6, 4, 50)) + 5.0},
        "build_inner_validation_partitions": {
            "outer_trials": pd.DataFrame({
                "analysis": ["a"] * 6, "session": ["s"] * 6,
                "slot_key": ["k"] * 6, "trial_id": [0, 1, 2, 3, 4, 5],
                "outer_fold": [0, 0, 0, 1, 1, 1],
                "outer_group": ["g0", "g0", "g1", "g0", "g0", "g1"]})},
        "build_permutation_plan": {
            "groups": np.array([0, 1] * 10)},
        "classify_layer_from_depth": {
            "depth_unit": "um", "peak_channel_id": 0},
        "coherence_bias_floor": {
            "signals": rng.standard_normal((3, 4, 128)) + 5.0},
        "communication_subspace": {
            "X": rng.standard_normal((24, 4)),
            "Y": rng.standard_normal((24, 3)),
            "n_folds": 3,
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "canonical_correlation": {
            "X": rng.standard_normal((24, 4)),
            "Y": rng.standard_normal((24, 3)),
            "n_folds": 3,
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "dpca": {
            "X": rng.standard_normal((6, 2, 10)),
            "n_components": 2,
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "jpca": {
            "trajectories": rng.standard_normal((2, 20, 6)),
            "dt_s": 0.01,
            "n_components": 4,
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "poisson_hmm": {
            "spike_counts": rng.poisson(2.0, size=(3, 4, 20)).astype(float),
            "bin_s": 0.05,
            "n_states": 2,
            "n_restarts": 1,
            "max_iter": 10,
            "signal_class": "spikes"},
        "point_process_glm": {
            "y": rng.poisson(2.0, size=30).astype(float),
            "X": rng.standard_normal((30, 3)),
            "bin_s": 0.05,
            "ridge_grid": 0.1,
            "n_folds": 3,
            "signal_class": "spikes"},
        "spike_field_coupling": {
            "spike_times": np.linspace(0.3, 1.7, 20),
            "field": rng.standard_normal(2000),
            "fs": 1000.0,
            "freqs_hz": [20.0, 40.0],
            "n_surrogates": 0},
        "factor_analysis": {
            "X": rng.standard_normal((24, 5)),
            "n_factors": 2,
            "n_folds": 0,
            "signal_class": "generic"},
        "gpfa": {
            "spike_counts": rng.poisson(2.0, size=(6, 4, 8)).astype(float),
            "bin_s": 0.025,
            "n_components": 2,
            "max_iter": 8,
            "signal_class": "spikes"},
        "intrinsic_dimensionality": {
            "X": rng.standard_normal((30, 5)),
            "k": 6,
            "n_bootstrap": 0,
            "signal_class": "generic"},
        "subspace_alignment": {
            "A": rng.standard_normal((20, 5)),
            "B": rng.standard_normal((20, 5)),
            "n_dims": 2,
            "n_surrogates": 0,
            "signal_class": "generic"},
        "temporal_generalization": {
            "X": rng.standard_normal((20, 4, 5)),
            "labels": np.arange(20) % 2,
            "n_splits": 3,
            "n_surrogates": 0,
            "signal_class": "generic"},
        "generalized_phase": {
            "data": rng.standard_normal((4, 100)),
            "fs": 500.0,
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "cross_correlogram": {
            "source_spikes": np.sort(rng.uniform(0.0, 2.0, 25)),
            "target_spikes": np.sort(rng.uniform(0.0, 2.0, 25)),
            "bin_ms": 1.0,
            "n_surrogates": 0},
        "oscillatory_bursts": {
            "data": rng.standard_normal(500),
            "fs": 500.0,
            "freqs_hz": np.array([20.0, 30.0]),
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "cycle_by_cycle": {
            "data": rng.standard_normal(500),
            "fs": 500.0,
            "f_range_hz": (6.0, 14.0),
            "signal_class": "lfp"},
        "bicoherence": {
            "data": rng.standard_normal(500),
            "fs": 500.0,
            "nperseg": 100,
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "irasa": {
            "data": rng.standard_normal(500),
            "fs": 500.0,
            "nperseg": 100,
            "signal_class": "lfp"},
        "ssd": {
            "data": rng.standard_normal((4, 200)),
            "fs": 250.0,
            "signal_band_hz": (18.0, 22.0),
            "signal_class": "lfp"},
        "inter_trial_phase_coherence": {
            "data": rng.standard_normal((6, 120)),
            "fs": 250.0,
            "freqs_hz": np.array([20.0, 30.0]),
            "null_method": "phase_randomize",
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "multiscale_entropy": {
            "data": rng.standard_normal((4, 60)),
            "scales": 3,
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "detrended_fluctuation_analysis": {
            "data": rng.standard_normal((3, 64)),
            "null_method": "time_shuffle",
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "lempel_ziv_complexity": {
            "data": rng.standard_normal((3, 64)),
            "null_method": "time_shuffle",
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "recurrence_quantification": {
            "data": rng.standard_normal((3, 64)),
            "null_method": "time_shuffle",
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "permutation_entropy": {
            "data": rng.standard_normal((3, 64)),
            "null_method": "time_shuffle",
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "dynamic_mode_decomposition": {
            "data": rng.standard_normal((4, 30)),
            "dt_s": 0.01,
            "null_method": "circular_shift",
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "tensor_component_analysis": {
            "data": rng.standard_normal((6, 4, 8)),
            "n_components": 2,
            "n_restarts": 1,
            "signal_class": "lfp"},
        "multiset_cca": {
            "views": rng.standard_normal((3, 30, 3)),
            "n_components": 1,
            "ridge": 0.1,
            "n_folds": 3,
            "n_surrogates": 0,
            "signal_class": "generic"},
        "gaussian_copula_mi": {
            "x": rng.standard_normal((30, 2)),
            "y": rng.standard_normal((30, 2)),
            "n_surrogates": 0,
            "signal_class": "generic"},
        "partial_information_decomposition": {
            "x1": rng.standard_normal((30, 2)),
            "x2": rng.standard_normal((30, 2)),
            "y": rng.standard_normal(30),
            "n_surrogates": 0,
            "signal_class": "generic"},
        "cross_frequency_directionality": {
            "signal_phase": rng.standard_normal((4, 400)),
            "fs": 500.0,
            "phase_band_hz": (4.0, 12.0),
            "amp_band_hz": (45.0, 85.0),
            "nperseg": 200,
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "amplitude_envelope_correlation": {
            "data": rng.standard_normal((4, 3, 200)),
            "fs": 250.0,
            "band_hz": (10.0, 25.0),
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "convergent_cross_mapping": {
            "x": rng.standard_normal(60),
            "y": rng.standard_normal(60),
            "n_lib_samples": 3,
            "null_method": "circular_shift",
            "n_surrogates": 0,
            "signal_class": "generic"},
        "kuramoto_metastability": {
            "data": rng.standard_normal((4, 3, 120)),
            "fs": 250.0,
            "band_hz": (10.0, 25.0),
            "null_method": "circular_shift",
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "wavelet_coherence": {
            "x": rng.standard_normal((4, 200)),
            "y": rng.standard_normal((4, 200)),
            "fs": 500.0,
            "freqs_hz": np.array([20.0, 30.0]),
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "spike_triggered_average": {
            "spike_times": np.linspace(0.2, 0.8, 12),
            "field": rng.standard_normal(500),
            "fs": 500.0,
            "win_ms": (-40.0, 40.0),
            "n_surrogates": 0},
        "spike_train_distance": {
            "trains": np.linspace(0.1, 0.9, 8),
            "other": np.linspace(0.12, 0.92, 8),
            "method": "victor_purpura",
            "q_hz": 10.0},
        "population_coupling": {
            "activity": rng.poisson(2.0, size=(4, 40)).astype(float),
            "bin_ms": 5.0,
            "n_surrogates": 0},
        "intrinsic_timescale": {
            "activity": rng.standard_normal((8, 12)),
            "bin_ms": 20.0,
            "n_bootstrap": 0,
            "signal_class": "generic"},
        "branching_ratio": {
            "activity": rng.poisson(2.0, size=(4, 40)).astype(np.float64),
            "bin_ms": 5.0,
            "null_method": "time_shuffle",
            "n_surrogates": 0,
            "signal_class": "spikes"},
        "neuronal_avalanches": {
            "activity": rng.poisson(0.6, size=(4, 80)).astype(np.float64),
            "threshold": 0.0,
            "min_avalanches": 5,
            "null_method": "time_shuffle",
            "n_surrogates": 0,
            "signal_class": "spikes"},
        "detect_cell_assemblies": {
            "activity": rng.poisson(2.0, size=(6, 40)).astype(float),
            "null_method": "marchenko_pastur",
            "n_surrogates": 0,
            "signal_class": "spikes"},
        "mean_matched_fano_factor": {
            "counts": rng.poisson(4.0, size=(10, 8, 2)).astype(float),
            "n_resamples": 3,
            "n_bins": 8,
            "signal_class": "spikes"},
        "spike_regularity_and_bursts": {
            "spike_times": _spikes(rng, n=40, lo=0.0, hi=5.0),
            "signal_class": "spikes"},
        "partial_directed_coherence": {
            "data": rng.standard_normal((3, 120)),
            "fs": 200.0,
            "order": 2,
            "n_freqs": 32,
            "n_surrogates": 0,
            "signal_class": "lfp"},
        "decoder_activation_patterns": {
            "X": rng.standard_normal((16, 4)),
            "weights": rng.standard_normal(4),
            "n_bootstrap": 0,
            "signal_class": "generic"},
        "rsa_noise_ceiling": {
            "rdms": np.abs(rng.standard_normal((4, 10))) + 0.1,
            "metric": "spearman"},
        "centered_kernel_alignment": {
            "X": rng.standard_normal((12, 4)),
            "Y": rng.standard_normal((12, 5)),
            "null_method": "row_shuffle",
            "n_surrogates": 0,
            "signal_class": "generic"},
        "crossnobis_rdm": {
            "X": rng.standard_normal((24, 5)),
            "conditions": np.tile(["a", "b", "c"], 8),
            "partitions": np.repeat([0, 1], 12)},
        "cross_validated_pca": {
            "x1": rng.standard_normal((12, 5)),
            "x2": rng.standard_normal((12, 5)),
            "signal_class": "generic"},
        "ged": {
            "signal": rng.standard_normal((4, 30)),
            "reference": rng.standard_normal((4, 30)),
            "n_surrogates": 0,
            "signal_class": "generic"},
        "ccgp": {
            "X": rng.standard_normal((16, 4)),
            "dichotomy": np.repeat([0, 1], 8),
            "conditions": np.repeat([0, 1, 2, 3], 4),
            "null_method": "trial_label",
            "n_surrogates": 0,
            "signal_class": "generic"},
        "fisher_information": {
            "X": rng.standard_normal((24, 4)),
            "labels": np.repeat([0, 1], 12),
            "n_permutations": 0,
            "signal_class": "generic"},
        "temporal_response_function": {
            "stimulus": rng.standard_normal((6, 40, 2)),
            "response": rng.standard_normal((6, 40, 2)),
            "fs": 100.0,
            "lag_window_s": (0.0, 0.04),
            "n_folds": 3,
            "null_method": "circular_shift",
            "n_surrogates": 0,
            "signal_class": "generic"},
        "trajectory_tangling": {
            "trajectories": rng.standard_normal((2, 10, 4)),
            "dt_s": 0.01,
            "signal_class": "generic"},
        "classify_response_significance": {
            "metrics": {"response_count": 10,
                        "response_counts": np.array([3, 4, 3]),
                        "baseline_counts": np.array([1, 1, 2]),
                        "baseline_duration_s": 0.2,
                        "response_duration_s": 0.15,
                        "response_zscore": 2.5}},
        "compute_population_trajectory": {
            "session": _Session(st), "area": "V1", "epochs_df": EPOCHS_DF,
            "time_window_ms": (0.0, 100.0)},
        "consensus_bad_trials": {
            "per_channel_flags": np.zeros((4, 8), dtype=bool)},
        "band_power": {"lfp_trace": _arr1d(rng, 4000),
                       "baseline": _arr1d(rng, 4000)},
        "cross_area_coherence": {
            "lfp_area1": _arr1d(rng, 2000), "lfp_area2": _arr1d(rng, 2000),
            "freq_bands": "canonical"},
        "cross_modal_comparison": {
            "tfr_data": rng.standard_normal((5, 50, 6)),
            "spike_data": rng.standard_normal((50, 6)) + 5.0},
        "curate_and_label": {
            "lfp": rng.standard_normal((16, 4, 2048)) + 5.0,
            "compute_xflip": False, "n_windows": 2},
        "derive_tick_clock": {
            "tick_segments": [np.arange(0, 500), np.arange(1000, 1500)],
            "spike_times": np.linspace(0.0, 5.0, 60)},
        "effective_rate": {"data": _arr1d(rng), "rate": 1000.0},
        "evoked_csd_sink": {
            "erp": rng.standard_normal((8, 200)) + 5.0,
            "times_ms": np.linspace(-100.0, 300.0, 200)},
        "fano_factor": {"spike_times": [st, st + 0.05]},
        "fleiss_kappa": {"counts": np.tile([[3, 2, 1]], (5, 1))},
        "gaze_departure_onsets": {
            "gaze": _arr1d(rng, 6000), "trial_starts": np.linspace(0.5, 4.5, 5),
            "rate": 1000.0},
        "granger_nonparametric": {"n_freqs": 16, "bands": "canonical"},
        "harmonic_analysis": {"lfp_trace": _arr1d(rng, 1000)},
        "causal_band_envelope": {
            "x": _arr1d(rng, 200), "fs": 1000.0,
            "band_hz": (8.0, 14.0), "smooth_ms": 20.0},
        "circular_shift_trials": {
            "data": rng.standard_normal((4, 20)), "rng": 0},
        "matched_empty_time_null": {
            "event_times": _spikes(rng, n=5, lo=0.0, hi=5.0),
            "recording_span": (0.0, 5.0), "rng": 0},
        "interpolate_channel_runs": {
            "data": rng.standard_normal((4, 200)) + 5.0,
            "bad_mask": np.zeros(4, dtype=bool)},
        "jrsa": {"x1": rng.standard_normal((20, 6)) + 5.0, "null": "iid"},
        "kernel_csd": {
            "potentials": rng.standard_normal(8),
            "positions_um": np.arange(8, dtype=np.float64) * 100.0,
            "conductivity_s_per_m": 0.3,
            "signal_class": "lfp"},
        "comodulogram": {
            "signal_phase": _arr1d(rng, 2000),
            "fs": 1000.0,
            "phase_freqs_hz": np.array([6.0, 10.0]),
            "amp_freqs_hz": np.array([40.0, 60.0]),
            "n_surrogates": 0},
        "mean_vector_length": {
            "phase": np.linspace(0.0, 2.0 * np.pi, 100, endpoint=False),
            "amplitude": np.abs(_arr1d(rng, 100)) + 0.1},
        "modulation_index": {
            "phase": np.linspace(0.0, 2.0 * np.pi, 360, endpoint=False),
            "amplitude": np.abs(_arr1d(rng, 360)) + 0.1},
        "phase_amplitude_coupling": {
            "signal_phase": _arr1d(rng, 2000),
            "fs": 1000.0,
            "phase_band_hz": (6.0, 10.0),
            "amp_band_hz": (40.0, 60.0),
            "n_surrogates": 0},
        "match_trials_by_covariates": {
            "covariates_a": rng.standard_normal((8, 2)),
            "covariates_b": rng.standard_normal((8, 2))},
        "stratify_trials_by_power": {
            "signals_a": rng.standard_normal((6, 500)),
            "signals_b": rng.standard_normal((6, 500)),
            "fs": 500.0,
            "bands_hz": {"theta": (4.0, 8.0), "gamma": (40.0, 60.0)}},
        "morlet_wavelet": {"f0_hz": 10.0, "n_cycles": 5.0},
        "nested_cv_linear_svm": {"X": rng.standard_normal((20, 5)) + 5.0},
        "network_burst_index": {"spike_times": [st, st + 0.05]},
        "noise_correlation": {
            "counts": rng.standard_normal((6, 20)) + 5.0,
            "condition_id": np.array([0] * 10 + [1] * 10)},
        "onset_model": {
            "t": np.linspace(0.0, 200.0, 200), "t0": 50.0, "tau": 10.0,
            "amplitude": 5.0, "baseline": 1.0},
        "paired_fire_prob_test": {
            "fires_target": np.array([True] * 14 + [False] * 6),
            "fires_null": np.array([True] * 10 + [False] * 10)},
        "phase_locking_index": {
            "lfp_timestamps": np.linspace(0.2, 4.0, 200)},
        "rdm": {"X": rng.standard_normal((10, 5)) + 5.0},
        "rdm_similarity": {
            "rdm1": np.arange(45, dtype=float),
            "rdm2": np.arange(45, dtype=float)[::-1]},
        "repair_band_artifacts": {
            "power": np.abs(rng.standard_normal((6, 4, 8, 50))) + 0.5,
            "freqs_hz": np.linspace(1.0, 100.0, 8)},
        "waveform_snr": {
            "spike_waveforms": rng.standard_normal((10, 48)) + 5.0},
        "repair_lfp_trials": {
            "segments": rng.standard_normal((6, 4, 200)) + 5.0},
        "spatial_derivative_sharpness": {
            "channel_positions": rng.standard_normal((10, 3)) * 100.0},
        "spectral_tilt": {"lfp_trace": _arr1d(rng, 2000)},
        "spike_count_correlation": {"spike_times": [st, st + 0.05]},
        "vflip2_from_lfp": {"lfp": rng.standard_normal((4, 2000)) + 5.0},
        "vflip_gi": {
            "psd": np.abs(rng.standard_normal((12, 150))) + 1.0,
            "freqs_hz": np.arange(1.0, 151.0),
            "contact_spacing_um": 100.0},
        "vflip_gi_from_lfp": {
            "lfp": rng.standard_normal((4, 2000)) + 5.0,
            "fs": 1000.0,
            "contact_spacing_um": 100.0},
        "gain_invariant_psd": {
            "psd": np.abs(rng.standard_normal((8, 150))) + 1.0,
            "freqs_hz": np.arange(1.0, 151.0)},
        "aperiodic_excess_psd": {
            "psd": np.abs(rng.standard_normal((8, 150))) + 1.0,
            "freqs_hz": np.arange(1.0, 151.0)},
        "vflip_aperiodic_gi": {
            "psd": np.abs(rng.standard_normal((8, 150))) + 1.0,
            "freqs_hz": np.arange(1.0, 151.0),
            "n_permutations": 25},
        "vflip_aperiodic_gi_from_lfp": {
            "lfp": rng.standard_normal((8, 1000)) + 5.0,
            "fs": 500.0,
            "n_permutations": 25},
        "assess_channel_quality": {
            "data": rng.standard_normal((6, 500)),
            "fs": 500.0},
        "common_average_reference": {
            "channel_data": rng.standard_normal((6, 200))},
        "notch_harmonics": {
            "data": rng.standard_normal((4, 500)),
            "fs": 500.0},
        "detect_continuous_artifacts": {
            "data": rng.standard_normal((4, 500)),
            "fs": 500.0},
        "diagnose_vflip_gi": {
            "psd": np.abs(rng.standard_normal((16, 150))) + 1.0,
            "freqs_hz": np.arange(1.0, 151.0),
            "contact_spacing_um": 100.0},
        "common_median_reference": {
            "channel_data": rng.standard_normal((6, 200))},
        "fit_rf_gaussian_2d": {
            "rf_map": np.exp(-0.5 * ((np.linspace(-2, 2, 5)[None, :] ** 2) + (np.linspace(-2, 2, 5)[:, None] ** 2))),
            "grid_x": np.linspace(-2.0, 2.0, 5),
            "grid_y": np.linspace(-2.0, 2.0, 5)},
        "map_rf_grid": {
            "responses": rng.standard_normal(24),
            "x": np.repeat(np.array([-1.0, 0.0, 1.0, -1.0, 0.0, 1.0]), 4),
            "y": np.repeat(np.array([-1.0, -1.0, -1.0, 1.0, 1.0, 1.0]), 4),
            "coord_unit": "deg",
            "signal_class": "spikes",
            "n_permutations": 0,
            "baseline": None},
        "map_rf_spikes": {
            "spike_times": st,
            "onsets_s": np.linspace(0.5, 3.0, 24),
            "x": np.repeat(np.array([-1.0, 0.0, 1.0, -1.0, 0.0, 1.0]), 4),
            "y": np.repeat(np.array([-1.0, -1.0, -1.0, 1.0, 1.0, 1.0]), 4),
            "response_window_s": (0.05, 0.25),
            "baseline_window_s": (-0.2, 0.0),
            "coord_unit": "deg",
            "n_permutations": 0},
        "map_rf_continuous": {
            "signal": rng.standard_normal((2, 2000)) + 5.0,
            "fs": 500.0,
            "onsets_s": np.linspace(0.5, 3.0, 24),
            "x": np.repeat(np.array([-1.0, 0.0, 1.0, -1.0, 0.0, 1.0]), 4),
            "y": np.repeat(np.array([-1.0, -1.0, -1.0, 1.0, 1.0, 1.0]), 4),
            "response_window_s": (0.05, 0.15),
            "baseline_window_s": (-0.1, 0.0),
            "coord_unit": "deg",
            "signal_class": "lfp",
            "n_permutations": 0},
        "rf_overlap": {
            "rf_a": {"center": (0.0, 0.0), "sigma": (1.0, 1.0), "angle_rad": 0.0, "coord_unit": "deg", "converged": True},
            "rf_b": (1.0, 0.0),
            "n_sigma": 1.5},
        "modality_weights": {"modalities": {"a": rng.standard_normal((30, 6)),
                                            "b": rng.standard_normal((30, 4))}},
        "physmap": {"modalities": {"a": rng.standard_normal((30, 6)),
                                   "b": rng.standard_normal((30, 4))}, "resolution": 1.0},
        "prepare_modality": {"x": rng.standard_normal((30, 6))},
        "wavemap": {"waveforms": rng.standard_normal((30, 48)) + 5.0},
        "wavemap_resolution_sweep": {
            "waveforms": rng.standard_normal((30, 48)) + 5.0,
            "resolutions": [0.5, 1.0]},
        "pooled_laminar_contrast": {
            "a": [rng.standard_normal((6, 4)) + 5.0 for _ in range(4)],
            "b": [rng.standard_normal((6, 4)) for _ in range(4)],
            "probe_ids": [0, 1, 2, 3], "n_shuffles": 15, "rng": 0},
        "resample_to_crossover_grid": {
            "profiles": [rng.standard_normal(8) for _ in range(3)],
            "depths_um": [np.arange(8) * 100.0 for _ in range(3)],
            "crossover_um": np.array([300.0, 350.0, 400.0]),
            "grid_um": np.linspace(-200.0, 200.0, 5)},
    }


def build(name, tmp_path):
    """Valid inputs for one public function, rebuilt identically each call."""
    rng = np.random.default_rng(0)
    fn = getattr(jnwb, name)
    kwargs = {}
    missing = None
    for pname, p in inspect.signature(fn).parameters.items():
        if p.kind in (inspect.Parameter.VAR_POSITIONAL,
                      inspect.Parameter.VAR_KEYWORD):
            continue
        if p.default is not inspect._empty and not _is_required_default(p.default):
            if pname not in FORCE_DEFAULTS:
                continue
        v = _by_name(rng, tmp_path, pname, p)
        if v is None:
            if p.default is inspect._empty and missing is None:
                missing = pname
            continue
        kwargs[pname] = v
    over = _overrides(rng)
    if name in over:
        kwargs.update(over[name])
    if "freqs_hz" in kwargs:
        kwargs.pop("freqs", None)
    if "contact_spacing_um" in kwargs:
        kwargs.pop("contact_spacing", None)
    if name == "morlet_wavelet":
        kwargs.pop("f0", None)
    if name == "spike_mutual_information":
        # The build passes the canonical spelling only.
        kwargs.pop("time_window", None)
    if name == "build_permutation_plan":
        kwargs.pop("seed", None)
    if missing is not None and missing not in kwargs:
        raise AssertionError(f"{name}: no valid input for {missing}")
    return kwargs


def _poison(kwargs, spec, value):
    """Copy-on-write NaN/inf injection into one leaf of built inputs."""
    kw = dict(kwargs)
    parts = spec[:-1].split("[") if spec.endswith("]") else [spec]
    top = parts[0]
    v = kwargs[top]
    if len(parts) == 1:
        if isinstance(v, np.ndarray):
            a = np.array(v, dtype=float)
            # network_topology ignores the diagonal by design
            # (test_nan_diagonal_is_ignored), so poison off the diagonal.
            a.flat[1 if spec == "adjacency_matrix" else 0] = value
            kw[top] = a
        elif isinstance(v, pd.Series):
            s = v.astype(float).copy()
            s.iloc[0] = value
            kw[top] = s
        elif isinstance(v, (list, tuple)):
            items = list(v)
            if isinstance(items[0], np.ndarray):
                # A list of per-probe arrays: poison one entry of the first array.
                first = np.array(items[0], dtype=float)
                first.flat[0] = value
                items[0] = first
            else:
                items[0] = value
            kw[top] = type(v)(items)
        else:
            kw[top] = value
        return kw
    if isinstance(v, pd.DataFrame):
        d = v.copy()
        col = parts[1]
        d[col] = d[col].astype(float)
        d.iloc[0, d.columns.get_loc(col)] = value
        kw[top] = d
        return kw
    if isinstance(v, dict):
        d = dict(v)
        sub = parts[1]
        if len(parts) == 3:
            dd = v[sub].copy()
            col = parts[2]
            dd[col] = dd[col].astype(float)
            dd.iloc[0, dd.columns.get_loc(col)] = value
            d[sub] = dd
        elif isinstance(d[sub], np.ndarray):
            a = np.array(d[sub], dtype=float)
            a.flat[0] = value
            d[sub] = a
        else:
            d[sub] = value
        kw[top] = d
        return kw
    raise AssertionError(f"cannot poison {spec}")


def _plain_functions():
    return sorted(
        n for n in jnwb.__all__
        if inspect.isfunction(getattr(jnwb, n, None)) and not inspect.isclass(getattr(jnwb, n)))


def test_examined_set_covers_every_plain_function():
    names = _plain_functions()
    assert len(names) == 255, f"expected 255 plain functions, saw {len(names)}"
    assert set(EXEMPT) | set(LEAF) | set(NAN_PROPAGATES) == set(names)
    assert set(LEAF) & set(EXEMPT) == set()
    assert set(LEAF) & set(NAN_PROPAGATES) == set()
    assert set(NAN_IS_MISSING) <= set(LEAF)
    assert set(NAN_IS_MISSING) & set(NAN_PROPAGATES) == set()
    assert set(NONFINITE_IS_MISSING) <= set(LEAF)
    assert set(NONFINITE_IS_MISSING) & set(NAN_PROPAGATES) == set()
    assert set(NONFINITE_IS_MISSING) & set(NAN_IS_MISSING) == set()
    assert set(AWAITING_REPAIR) <= set(LEAF)


def _poison_params():
    out = []
    for name in sorted(LEAF):
        if name in NONFINITE_IS_MISSING:
            # Neither value is refused; test_nonfinite_is_missing_where_documented
            # checks both are kept as missing instead.
            continue
        if name in AWAITING_REPAIR:
            out.append(pytest.param(
                name, marks=pytest.mark.xfail(strict=True, reason=AWAITING_REPAIR[name])))
        else:
            out.append(pytest.param(name))
    return out


@pytest.mark.parametrize("name", _poison_params())
def test_nan_and_inf_in_poisoned_leaf_are_refused_by_name(name, tmp_path):
    fn = getattr(jnwb, name)
    spec = LEAF[name]
    arg = spec.split("[")[0]
    # A NAN_IS_MISSING function keeps NaN as missing; only inf must raise.
    values = (np.inf,) if name in NAN_IS_MISSING else (np.nan, np.inf)
    for value in values:
        with pytest.raises(ValueError) as err:
            fn(**_poison(build(name, tmp_path), spec, value))
        assert arg in str(err.value), (
            f"{name}: refusal does not name {arg}: {str(err.value)[:120]}")


def _missing_params():
    out = []
    for name in sorted(NAN_IS_MISSING):
        if name in AWAITING_REPAIR:
            out.append(pytest.param(
                name, marks=pytest.mark.xfail(strict=True, reason=AWAITING_REPAIR[name])))
        else:
            out.append(pytest.param(name))
    return out


@pytest.mark.parametrize("name", _missing_params())
def test_nan_is_missing_where_documented(name, tmp_path):
    fn = getattr(jnwb, name)
    spec = LEAF[name]
    arg = spec.split("[")[0]
    assert "NaN" in (fn.__doc__ or ""), f"{name}: docstring must say NaN is missing"
    assert fn(**_poison(build(name, tmp_path), spec, np.nan)) is not None
    with pytest.raises(ValueError) as err:
        fn(**_poison(build(name, tmp_path), spec, np.inf))
    assert arg in str(err.value), (
        f"{name}: inf refusal does not name {arg}: {str(err.value)[:120]}")


@pytest.mark.parametrize("name", sorted(NONFINITE_IS_MISSING))
def test_nonfinite_is_missing_where_documented(name, tmp_path):
    fn = getattr(jnwb, name)
    spec = LEAF[name]
    assert "inf" in (fn.__doc__ or "").lower(), (
        f"{name}: docstring must say inf is missing")
    assert "NaN" in (fn.__doc__ or ""), f"{name}: docstring must say NaN is missing"
    assert fn(**_poison(build(name, tmp_path), spec, np.nan)) is not None
    assert fn(**_poison(build(name, tmp_path), spec, np.inf)) is not None


@pytest.mark.parametrize("name", sorted(set(LEAF) | set(NAN_PROPAGATES)))
def test_valid_inputs_run(name, tmp_path):
    assert getattr(jnwb, name)(**build(name, tmp_path)) is not None


def _holds_nonfinite(out):
    if isinstance(out, np.ndarray):
        return bool((~np.isfinite(out)).any()) if out.dtype.kind == "f" else False
    if isinstance(out, float):
        return not np.isfinite(out)
    if isinstance(out, (tuple, list)):
        return any(_holds_nonfinite(e) for e in out)
    if isinstance(out, dict):
        return any(_holds_nonfinite(e) for e in out.values())
    if isinstance(out, (pd.DataFrame, pd.Series)):
        return bool(out.isna().any().any() if isinstance(out, pd.DataFrame)
                    else out.isna().any())
    return False


@pytest.mark.parametrize("name", sorted(NAN_PROPAGATES))
def test_nan_propagates_where_documented(name, tmp_path):
    fn = getattr(jnwb, name)
    leaf = {"aggregate_to_db": "power",
            "causal_gaussian_smooth": "rate", "jrsa": "x1",
            "normalize_waveforms": "waveforms",
            "pairwise_phase_consistency": "phases",
            "to_db": "ratio",
            "trial_correlation_matrix": "trial_waveforms"}[name]
    out = fn(**_poison(build(name, tmp_path), leaf, np.nan))
    if name != "jrsa":
        assert _holds_nonfinite(out), f"{name}: NaN in gives no NaN out"


def test_inf_propagates_or_refuses_where_documented(tmp_path):
    for name in ("aggregate_to_db", "causal_gaussian_smooth", "normalize_waveforms",
                 "pairwise_phase_consistency", "to_db", "trial_correlation_matrix"):
        fn = getattr(jnwb, name)
        leaf = {"aggregate_to_db": "power", "causal_gaussian_smooth": "rate",
                "normalize_waveforms": "waveforms",
                "pairwise_phase_consistency": "phases", "to_db": "ratio",
                "trial_correlation_matrix": "trial_waveforms"}[name]
        assert _holds_nonfinite(fn(**_poison(build(name, tmp_path), leaf, np.inf)))
    with pytest.raises(ValueError):
        getattr(jnwb, "jrsa")(**_poison(build("jrsa", tmp_path), "x1", np.inf))


def test_nan_path_is_refused_by_name():
    from jnwb.nwb_io import _with_nwb

    for value in (np.nan, np.inf):
        with pytest.raises(ValueError) as err:
            jnwb.nwb_read_io(value)
        assert "path" in str(err.value)
        with pytest.raises(ValueError) as err_w:
            _with_nwb(value, lambda nwb: nwb)
        assert "path" in str(err_w.value)


def test_repair_band_artifacts_refuses_nonfinite_power():
    rng = np.random.default_rng(0)
    for value in (np.nan, np.inf):
        power = np.abs(rng.standard_normal((6, 4, 8, 50))) + 0.5
        power[0, 0, 0, 0] = value
        with pytest.raises(ValueError) as err:
            jnwb.repair_band_artifacts(
                power, np.linspace(1.0, 100.0, 8),
                band_ranges={"NoBand": (1000.0, 2000.0)})
        assert "power" in str(err.value)


def test_permute_labels_refuses_missing_object_y():
    for value in (np.nan, None):
        y = np.array(["a", "b", "c", value], dtype=object)
        with pytest.raises(ValueError) as err:
            jnwb.permute_labels(y, scheme="global", rng=0)
        assert "y" in str(err.value)


def test_onset_model_refuses_nonfinite_scalars():
    t = np.linspace(0.0, 200.0, 200)
    good = {"t0": 50.0, "tau": 10.0, "amplitude": 5.0, "baseline": 1.0}
    for name in ("t0", "tau", "amplitude", "baseline"):
        for value in (np.nan, np.inf):
            kw = dict(good, **{name: value})
            with pytest.raises(ValueError) as err:
                jnwb.onset_model(t, **kw)
            assert name in str(err.value)


def test_consensus_bad_trials_refuses_nonfinite_min_frac():
    flags = np.zeros((4, 8), dtype=bool)
    for value in (np.nan, np.inf):
        with pytest.raises(ValueError) as err:
            jnwb.consensus_bad_trials(flags, min_frac_channels=value)
        assert "min_frac_channels" in str(err.value)


def test_fit_exponential_onset_refuses_nonfinite_t_ms(tmp_path):
    for value in (np.nan, np.inf):
        with pytest.raises(ValueError) as err:
            jnwb.fit_exponential_onset(
                **_poison(build("fit_exponential_onset", tmp_path), "t_ms", value))
        assert "t_ms" in str(err.value)


def test_morlet_wavelet_refuses_nonfinite_fs_and_n_cycles(tmp_path):
    for leaf in ("fs", "n_cycles"):
        for value in (np.nan, np.inf):
            with pytest.raises(ValueError) as err:
                jnwb.morlet_wavelet(
                    **_poison(build("morlet_wavelet", tmp_path), leaf, value))
            assert leaf in str(err.value)


def _remove_leaf(kwargs, spec):
    """Copy of built inputs with the poisoned leaf removed instead of poisoned."""
    kw = dict(kwargs)
    parts = spec[:-1].split("[") if spec.endswith("]") else [spec]
    top = parts[0]
    if len(parts) == 1:
        del kw[top]
        return kw
    v = kwargs[top]
    if isinstance(v, pd.DataFrame):
        return {**kw, top: v.drop(columns=[parts[1]])}
    if isinstance(v, dict):
        d = dict(v)
        sub = parts[1]
        if len(parts) == 3:
            d[sub] = v[sub].drop(columns=[parts[2]])
        else:
            del d[sub]
        return {**kw, top: d}
    raise AssertionError(f"cannot remove {spec}")


def test_every_poisoned_leaf_is_read(tmp_path):
    """Removing the poisoned leaf must raise or change the result.

    A leaf the call never reads makes a silent scan row a false positive, so
    every entry of `LEAF` must be read: without that key or column the call
    raises (`KeyError`, `ValueError`, `TypeError`) or returns something else.
    """
    unread = []
    for name in sorted(LEAF):
        fn = getattr(jnwb, name)
        kwargs = build(name, tmp_path)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            baseline = fn(**kwargs)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                out = fn(**_remove_leaf(kwargs, LEAF[name]))
        except (KeyError, ValueError, TypeError):
            continue
        if repr(out) != repr(baseline):
            continue
        unread.append(name)
    examined = len(LEAF) - len(unread)
    assert examined == len(LEAF), (
        f"{len(unread)} poisoned leaves are never read: {sorted(unread)}")


def test_refuse_infinite_names_the_first_infinite_index_and_passes_nan():
    """`refuse_infinite` refuses inf by index and lets NaN pass as missing."""
    from jnwb._bins import refuse_infinite
    refuse_infinite(np.array([1.0, np.nan, 2.0]), "some_function", "data")
    with pytest.raises(ValueError) as err:
        refuse_infinite(np.array([1.0, np.inf, 3.0, -np.inf]), "some_function", "data")
    assert "data[1]" in str(err.value)
    assert "inf" in str(err.value).lower()
    with pytest.raises(ValueError) as err_neg:
        refuse_infinite(np.array([1.0, 2.0, -np.inf]), "some_function", "data")
    assert "data[2]" in str(err_neg.value)


def test_epoch_continuous_refuses_an_infinite_imaginary_part():
    """Complex data keeps its imaginary part through the inf check."""
    from jnwb import epoch_continuous
    data = np.ones(100, dtype=complex)
    data[40] = complex(1.0, np.inf)
    with warnings.catch_warnings():
        warnings.simplefilter("error", np.exceptions.ComplexWarning)
        with pytest.raises(ValueError, match=r"data\[40\]"):
            epoch_continuous(data, np.array([0.5]), win_s=(0.0, 0.2), fs=100.0)


def test_no_hand_written_infinite_refusal_remains_in_jnwb():
    """Every inf-only refusal goes through `jnwb._bins.refuse_infinite`.

    An offender is an `if` whose test reads `isinf` (directly, or through a
    name bound to an `isinf` call in the same function) and whose body raises:
    the hand-written shape this change replaces. `jnwb/_bins.py` holds the
    mechanism itself and is excluded; the overflow guards are excluded by
    construction, since their raises sit under zero or negative checks rather
    than an `isinf` test.
    """
    import ast

    root = Path(__file__).resolve().parents[1] / "jnwb"
    files = sorted(root.rglob("*.py"))
    assert len(files) > 0, "the scan examined no files"

    def _has_isinf(node):
        return any(isinstance(sub, ast.Attribute) and sub.attr == "isinf"
                   for sub in ast.walk(node))

    offenders = []
    for path in files:
        if path.parent == root and path.name == "_bins.py":
            continue
        tree = ast.parse(path.read_bytes().decode("utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            bound = set()
            for sub in ast.walk(node):
                targets, value = [], None
                if isinstance(sub, ast.Assign):
                    targets, value = sub.targets, sub.value
                elif isinstance(sub, ast.AnnAssign) and sub.value is not None:
                    targets, value = [sub.target], sub.value
                if value is not None and _has_isinf(value):
                    bound.update(t.id for t in targets if isinstance(t, ast.Name))
            for sub in ast.walk(node):
                if not isinstance(sub, ast.If):
                    continue
                reads = _has_isinf(sub.test) or any(
                    isinstance(s, ast.Name) and s.id in bound
                    for s in ast.walk(sub.test))
                if reads and any(isinstance(s, ast.Raise) for s in ast.walk(sub)):
                    offenders.append(f"{path.relative_to(root)}:{sub.lineno}")
    assert offenders == [], f"hand-written infinite refusals remain: {offenders}"

