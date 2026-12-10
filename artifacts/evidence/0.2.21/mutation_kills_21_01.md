# Wave 2 (`21-01`) Isolated-Clone Mutation Kill Receipts

Baseline commit: `6244e7e0b04b1faa3cf0dd98196cbd4914db3c3d`
Tool: `scripts/mutation_harness.py` (isolated clone; `0` survived, `0` rejected, `29/29` killed).

| ID | File | Qualname | Semantic Mutation | Killing Test | Status |
|---|---|---|---|---|---|
| M01 | `jnwb/spectral/_coupling.py` | `wpli` | Force `detrend_arg = "constant"` | `tests/test_spectral.py::TestPairedTraceContract::test_wpli_detrend_parameter_controls_dc_leakage_and_legacy_parity` | KILLED |
| M02 | `jnwb/laminar_curation.py` | `evoked_csd_sink` | Bypass `onset_min_duration_ms` check | `tests/test_laminar_curation.py::test_evoked_csd_sink_provenance_nonuniform_dt_shrinkage_and_fwer` | KILLED |
| M03 | `jnwb/connectivity/_psi.py` | `phase_slope_index` | Negate `total` band PSI sum | `tests/test_connectivity.py::TestPsiInferenceIsNotOverstated::test_the_returned_spectrum_carries_the_same_sign_as_net` | KILLED |
| M04 | `jnwb/connectivity/_transfer_entropy.py` | `transfer_entropy` | Disable `bias_correction` validation | `tests/test_connectivity.py::TestTransferEntropy::test_an_unknown_bias_correction_is_refused_and_names_the_accepted_values` | KILLED |
| M05 | `jnwb/spectral/_coupling.py` | `partial_coherence` | Zero out `S_xz` conditioning | `tests/test_wave9_optimizations.py::test_partial_coherence_3x3_cofactor_matches_linalg_inv` | KILLED |
| M06 | `jnwb/connectivity/_network.py` | `directed_network` | Assign raw `p_matrix` to `q_matrix` | `tests/test_connectivity.py::test_directed_network_corrects_its_family_through_the_fdr_owner` | KILLED |
| M07 | `jnwb/laminar/_pooled.py` | `pooled_laminar_contrast` | Skip `null == "trials"` trial-count check | `tests/test_pooled_laminar_contrast.py::test_unequal_trials_within_unit_refused_under_trials_only` | KILLED |
| M08 | `jnwb/laminar/_pooled.py` | `resample_to_crossover_grid` | Extrapolate outside probe support | `tests/test_pooled_laminar_contrast.py::test_resample_matches_np_interp_and_masks_outside_support` | KILLED |
| M09 | `jnwb/connectivity/_granger.py` | `_geweke_gc` (`granger_spectral`) | Swap `(gc_y_to_x, gc_x_to_y)` | `tests/test_estimator_values_are_pinned.py::TestSpectralGrangerIntegratesToTheTimeDomainValue::test_the_frequency_average_matches_granger` | KILLED |
| M10 | `jnwb/connectivity/_granger.py` | `granger_nonparametric` | Swap `(gc_y_to_x, gc_x_to_y)` | `tests/test_connectivity.py::TestNonparametricSpectrum::test_the_x_to_y_spectrum_stays_within_its_pinned_gap_of_the_parametric_at_the_true_order` | KILLED |
| M11 | `jnwb/connectivity/_granger.py` | `granger_time_reversed` | Invert `sign_flip` inequality (`> 0`) | `tests/test_connectivity.py::TestTimeReversedControl::test_the_forward_flows_are_the_granger_flows_and_the_flip_is_the_sign_of_the_product` | KILLED |
| M12 | `jnwb/jrsa/__init__.py` | `jrsa` | Bypass `correction='max_statistic'` guard | `tests/test_jrsa_sliding.py::test_each_sliding_refusal_names_its_argument[override8-sliding=True takes correction='max_statistic']` | KILLED |
| M13 | `jnwb/tfr.py` | `complex_tfr` | Zero centered Morlet kernel half | `tests/test_complex_tfr.py::TestComplexTFRProbes::test_probe01_sinusoid_frequency_localization` | KILLED |
| M14 | `jnwb/tfr.py` | `morlet_wavelet` | Omit admissibility DC correction | `tests/test_complex_tfr.py::TestMorletAdmissibilityAndDtype::test_the_kernel_integrates_to_zero_at_every_n_cycles[1.0]` | KILLED |
| M15 | `jnwb/tfr_accumulator.py` | `TFRAccumulator.add_trial` | Bypass mixed baseline-trial refusal | `tests/test_tfr_accumulator.py::TestPerTrialRatios::test_trials_must_agree_on_carrying_a_baseline` | KILLED |
| M16 | `jnwb/spectral/_psd.py` | `aperiodic_fit` | Negate 1/f exponent `chi` | `tests/test_spectral.py::TestSpectralSlabAndBatchParity::test_aperiodic_fit_fixed_batch_parity_and_flat_nan` | KILLED |
| M17 | `jnwb/spectral/_psd.py` | `compute_multitaper_psd` | Drop `1/(fs * taper_energy)` scaling | `tests/test_spectral.py::TestComputeMultitaperPsd::test_parseval_power_recovery_white_noise` | KILLED |
| M18 | `jnwb/decoding.py` | `nested_cv_linear_svm` | Force `grouped = False` | `tests/test_decoding_nested_cv_pins.py::test_grouped_return_dict_is_pinned` | KILLED |
| M19 | `jnwb/artifact_repair.py` | `repair_lfp_trials` | Disable synchrony `flagged` mask | `tests/test_artifact_repair.py::test_repair_lfp_trials_quantized_per_channel_and_param_validation` | KILLED |
| M20 | `jnwb/filtering.py` | `causal_band_envelope` | Replace `sosfilt` with acausal `sosfiltfilt` | `tests/test_filtering.py::TestCausalBandEnvelope::test_strict_causality_bit_identical_prefix` | KILLED |
| M21 | `jnwb/permutation.py` | `matched_empty_time_null` | Bypass `min_gap_s >= 0` check | `tests/test_permutation.py::TestMatchedEmptyTimeNull::test_validation_errors` | KILLED |
| M22 | `jnwb/onset_fitting.py` | `fit_exponential_onset` | Bypass `b_lo >= b_hi` check | `tests/test_onset_fitting.py::test_fit_exponential_onset_validates_baseline_window_ms` | KILLED |
| M23 | `jnwb/spiking.py` | `SpikeTrainsCSR.window_counts` | Bypass `s0 >= s1` refusal | `tests/test_connectivity.py::TestGranger::test_spike_trains_csr_refuses_corrupt_inputs_and_missing_units` | KILLED |
| M24 | `jnwb/paths.py` | `nwb_fingerprint` | Ignore `exclude_groups` (`set()`) | `tests/test_paths.py::TestNwbFingerprint::test_exclude_groups_open_handle_root_attrs_and_region_ref` | KILLED |
| M25 | `jnwb/permutation.py` | `_circular_shift_trials` (`circular_shift_trials`) | Skip `np.roll` (return unshifted) | `tests/test_permutation.py::TestCircularShiftTrials::test_preserves_within_trial_circular_autocorrelation_and_honors_shift_bounds` | KILLED |
| M26 | `jnwb/permutation.py` | `trial_block_permutation` | Ignore `groups` and permute globally | `tests/test_permutation.py::TestTrialBlockPermutation::test_preserves_block_membership_and_within_group_counts` | KILLED |
| M27 | `jnwb/spiking.py` | `compute_response_metrics` | Bypass non-finite window refusal | `tests/test_spiking.py::test_compute_response_metrics_rejects_nonfinite_windows` | KILLED |
| M28 | `jnwb/nwb_io.py` | `open_hdf5_array` | Disable `np.memmap` fast path | `tests/test_paths.py::test_open_hdf5_array_memmap_and_compressed_fallback` | KILLED |
| M29 | `jnwb/devour/_mne_impl.py` | `_to_nwb_impl` (`jnwb.mne.to_nwb`) | Zero out Raw `series_data` | `tests/test_mne_io.py::test_bidirectional_raw_epochs_evoked_and_lazy_from_nwb` | KILLED |
