# Mutation Qualification Receipts — JNWB 0.3.2

## Wave 2 (12 modified `frozen_validated.json` functions)

- **Verified at:** `cdbfac39e0c7e2816d0853ee32320d841953bf0d`
- **Clone:** `/home/hamm/.cache/claude-tmp/_jnwb_mut_w2` (`git clone -q --shared`, clean `HEAD`, removed after run)
- **Command:** `PYTHONPATH=/home/hamm/.cache/claude-tmp/_jnwb_mut_w2 PATH="/home/hamm/.venvs/jnwb/bin:$PATH" python /home/hamm/.cache/claude-tmp/_jnwb_mut_w2/scripts/mutation_harness.py /home/hamm/.cache/claude-tmp/v032_w2_mut_cases.json --worktree /home/hamm/.cache/claude-tmp/_jnwb_mut_w2`
- **Exit code:** `0`

```text
tree: cdbfac39e0c7e2816d0853ee32320d841953bf0d
tracked modifications: none
declared: none
journal: UNKNOWN (no journal file). This says nothing about whether a mutant is live -- a harness that predates the journal leaves no record to be empty.
killed:            12
survived:          0
expected survivor: 0  (declared gaps, still open)
unexpected kill:   0  (declared gaps that closed)
rejected:          0  (never reached a verdict)
```

| Function | File | Semantic Mutation | Killing Test |
|---|---|---|---|
| `compute_psd` | `jnwb/spectral/_psd.py` | `psd = psd * 2.0` | `tests/test_estimator_values_are_pinned.py::TestComputePsdReturnsADensity::test_it_integrates_to_the_variance_of_the_signal` |
| `compute_multitaper_psd` | `jnwb/spectral/_psd.py` | `inv_norms = 2.0 / ...` | `tests/test_spectral.py::TestComputeMultitaperPsd::test_parseval_power_recovery_white_noise` |
| `notch_harmonics` | `jnwb/filtering.py` | `k * f0 * 0.5` | `tests/test_v031_w5_artifacts_and_diag.py::test_notch_harmonics_attenuates_harmonics_preserves_signal_and_masks_bad` |
| `cross_area_coherence` | `jnwb/spectral/_coupling.py` | `freq_bands = {}` | `tests/test_spectral.py::TestCrossAreaCoherence::test_identical_signals_have_high_coherence` |
| `partial_coherence` | `jnwb/spectral/_coupling.py` | `freq_bands = {}` | `tests/test_wave9_optimizations.py::test_partial_coherence_3x3_cofactor_matches_linalg_inv` |
| `coherence_bias_floor` | `jnwb/spectral/_coupling.py` | `if False:` on pairing check | `tests/test_coherence_pitfall_estimators.py::test_a_pairing_other_than_random_pairs_is_refused` |
| `directed_network` | `jnwb/connectivity/_network.py` | `pairs = []` | `tests/test_connectivity.py::test_directed_network_corrects_its_family_through_the_fdr_owner` |
| `pooled_laminar_contrast` | `jnwb/laminar/_pooled.py` | pass `"units"` instead of `null` | `tests/test_pooled_laminar_contrast.py::test_unequal_trials_within_unit_refused_under_trials_only` |
| `cross_modal_comparison` | `jnwb/statistics/_regression.py` | `tfr_avg = np.zeros_like(...)` | `tests/test_connectivity.py::TestCrossModalLagSearchPaysForItself::test_the_corrected_p_is_not_the_uncorrected_one` |
| `xflip` | `jnwb/laminar/_xflip.py` | `n_surrogates = 0` | `tests/test_xflip.py::TestXFlipContiguousPartitioning::test_two_block_exact_recovery` |
| `repair_band_artifacts` | `jnwb/artifact_repair.py` | `band_ranges = {}` | `tests/test_v031_w2_mask_and_leakage.py::test_repair_band_artifacts_groups_donor_mask_and_mask_action` |
| `vflip_aperiodic_gi` | `jnwb/laminar/_vflip_aperiodic.py` | `if n_good < 1000:` | `tests/test_vflip_aperiodic.py::test_vflip_aperiodic_gi_recovers_crossovers_bad_mask_and_neuropixels_from_lfp` |

### Wave 2 Review Fix Re-qualification (`repair_band_artifacts` at `e6e6587e`)

- **Verified at:** `e6e6587ef9495e3fe134e140b891fee966a396cf`
- **Command:** `PYTHONPATH=/home/hamm/.cache/claude-tmp/_jnwb_mut_w2r PATH="/home/hamm/.venvs/jnwb/bin:$PATH" python /home/hamm/.cache/claude-tmp/_jnwb_mut_w2r/scripts/mutation_harness.py /home/hamm/.cache/claude-tmp/v032_w2_repair_mut.json --worktree /home/hamm/.cache/claude-tmp/_jnwb_mut_w2r`
- **Result:** `killed: 1, survived: 0, expected survivor: 0, unexpected kill: 0, rejected: 0` (exit `0`), mutating lazy `power[idx]` block slicing to `np.zeros_like(power[idx])`.

### Wave 2 Review Fix Re-qualification (`cross_modal_comparison` / `_build_lag_unit_matrix` at `e6e6587e`)

- **Verified at:** `e6e6587ef9495e3fe134e140b891fee966a396cf`
- **Command:** `PYTHONPATH=/home/hamm/.cache/claude-tmp/_jnwb_mut_w2cm PATH="/home/hamm/.venvs/jnwb/bin:$PATH" python /home/hamm/.cache/claude-tmp/_jnwb_mut_w2cm/scripts/mutation_harness.py /home/hamm/.cache/claude-tmp/v032_w2_cm_mut.json --worktree /home/hamm/.cache/claude-tmp/_jnwb_mut_w2cm`
- **Result:** `killed: 1, survived: 0, expected survivor: 0, unexpected kill: 0, rejected: 0` (exit `0`), mutating `if len(xs) < 3 or np.all(xs == xs[0]):` to `if len(xs) < 3:` (killed by `test_cross_modal_constant_tfr_window_not_inflated`).

## Wave 3 (`compute_population_trajectory` at `a2f75df9`)

- **Verified at:** `a2f75df9666ca63e49cd89f069c507cee6e013e0`
- **Command:** `PYTHONPATH=/home/hamm/.cache/claude-tmp/_jnwb_mut_w3t PATH="/home/hamm/.venvs/jnwb/bin:$PATH" python /home/hamm/.cache/claude-tmp/_jnwb_mut_w3t/scripts/mutation_harness.py /home/hamm/.cache/claude-tmp/v032_w3_traj_mut.json --worktree /home/hamm/.cache/claude-tmp/_jnwb_mut_w3t`
- **Result:** `killed: 1, survived: 0, expected survivor: 0, unexpected kill: 0, rejected: 0` (exit `0`), zeroing `proj_np` in `compute_population_trajectory` (killed by `tests/test_trajectory.py::test_a_population_with_variance_keeps_its_trajectory[float64]`).

### Wave 3 Review Fix (`cross_area_coherence` / `partial_coherence` via `_require_identifiable_segmentation` at `9356f85f`)

- **Verified at:** `9356f85fdd4f06142536d4fc248c4f819e2ba5da`
- **Command:** `PYTHONPATH=/home/hamm/.cache/claude-tmp/_jnwb_mut_w3c PATH="/home/hamm/.venvs/jnwb/bin:$PATH" python /home/hamm/.cache/claude-tmp/_jnwb_mut_w3c/scripts/mutation_harness.py /home/hamm/.cache/claude-tmp/v032_w3_coupling_mut.json --worktree /home/hamm/.cache/claude-tmp/_jnwb_mut_w3c`
- **Result:** `killed: 1, survived: 0, expected survivor: 0, unexpected kill: 0, rejected: 0` (exit `0`), mutating `max_nperseg = 0` in `_require_identifiable_segmentation` (killed by `tests/test_spectral.py::test_too_short_advice_gives_two_segments_with_an_explicit_noverlap`).

### Closure Fix (`compute_population_trajectory` `_svd_torch_gpu` rename at `dbca886e`)

- **Verified at:** `dbca886e1a3676ed27db18045304e49e4b951b8c`
- **Command:** `PYTHONPATH=/home/hamm/.cache/claude-tmp/_jnwb_mut_w4t PATH="/home/hamm/.venvs/jnwb/bin:$PATH" python /home/hamm/.cache/claude-tmp/_jnwb_mut_w4t/scripts/mutation_harness.py /home/hamm/.cache/claude-tmp/v032_w3_traj_mut.json --worktree /home/hamm/.cache/claude-tmp/_jnwb_mut_w4t`
- **Result:** `killed: 1, survived: 0, expected survivor: 0, unexpected kill: 0, rejected: 0` (exit `0`), zeroing `proj_np` in `compute_population_trajectory` (killed by `tests/test_trajectory.py::test_a_population_with_variance_keeps_its_trajectory[float64]`).
