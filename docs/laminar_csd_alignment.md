# Laminar CSD & Cortical-Depth Alignment Edge Cases

This page documents three anatomical and statistical failure modes that break naive laminar alignment and depth-indexed cross-validation on linear probe recordings, along with the safeguards implemented in `jnwb.laminar` and `jnwb.laminar_curation`.

![Synthetic laminar signals: current source density, vFLIP band profiles, zFLIP wPLI and xFLIP contact correlation](assets/figures/fig25_laminar_csd_flips.png#only-light)
![Synthetic laminar signals: current source density, vFLIP band profiles, zFLIP wPLI and xFLIP contact correlation](assets/figures/fig25_laminar_csd_flips.dark.png#only-dark)

## 1. Agranular and Dysgranular Regions

Canonical laminar alignment assumes a distinct granular layer 4 (L4) marked by an early stimulus-evoked current sink and a superficial-gamma / deep-alpha-beta spectral crossover. Agranular and dysgranular cortical areas (for example, motor and parts of prefrontal cortex) lack or attenuate the classical L4 sink and may produce flat or weak depth profiles.

- **Use `fwer_correction="bonferroni"` or `"baseline_max"` in `evoked_csd_sink`:** the default unadjusted `min_sink_z=3.0` is a per-contact threshold that fires globally on `SNR=0` noise probes (see [Laminar Depth](laminar.md#7-evoked-current-source-density)).
- **Check `accepted` before reading any depth:** `vflip2`, `vflip_gi`, and `vflip_aperiodic_gi` return `accepted=False` when the PSD profile lacks a supported crossover. Never treat an unaccepted contact index as layer 4.
- **Keep standardized strength separate from physical magnitude:** report `strongest_z` (baseline SD units) alongside `strongest_csd_magnitude` (ERP units per m^2) so low-variance baseline regions do not masquerade as strong sinks.

## 2. Folded Sulci, Oblique Penetrations, and Contact Gaps

Linear probes crossing a folded sulcus or containing dead/bridged contacts break the assumption of a smooth, monotonic cortical-depth axis with uniform spacing.

- **Mask discontinuities with `edge_policy="interior"`:** in `evoked_csd_sink`, setting `usable_mask[k] = False` splits second differentiation into contiguous usable runs and marks contacts adjacent to the gap `NaN`. Legacy `edge_policy="repeat"` differentiates across gaps and injects spurious jump sinks.
- **Check shaft orientation explicitly:** `vflip2` reports its detected `orientation`, and `zflip` requires an explicit `orientation` (or `VFlip2Result`) so the sign of `tau_per_channel_s` (which is always in input row order) is combined with `orientation` to name `directionality` rather than silently mapping inverted penetrations to upright labels.
- **Do not bridge across sulcal boundaries:** treat separate cortical banks along one penetration as independent laminar segments before computing CSD, `vflip*`, or layer labels.

## 3. Spatial AR(1) Autocorrelation and Cross-Validation Leakage

Volume conduction and shared cortical microcircuitry induce strong depth-axis `AR(1)` spatial autocorrelation across adjacent contacts on a laminar probe. When individual contacts are split at random across training and test folds, neighboring contacts from the same probe leak smooth spatial variance between folds, inflating out-of-sample `R^2` and classification accuracy even when features and targets are statistically independent.

- **Use spatial-block or leave-one-probe-out grouped CV:** partition contacts into contiguous depth blocks (or hold out entire probes/sessions) using `GroupKFold` or `jnwb.decoding.nested_cv_linear_svm(..., groups=...)`.
- **Verify against a null control:** compare grouped CV against random-contact CV on the same contacts; a large positive gap between random and spatial-block CV indicates adjacent-contact leakage rather than generalizable encoding.
- **Align unit of inference with independence:** summarize population hypotheses at the session or probe level rather than treating neighboring contacts as independent samples.

## Regression Tests

All three failure modes are exercised by `tests/test_laminar_csd_cv.py`:

- flat agranular PSD refusal and FWER-corrected zero-signal rejection (`test_agranular_flat_profile_and_null_probes_are_rejected`),
- internal gap masking under `edge_policy="interior"` and inverted-orientation detection in `vflip2`/`zflip` (`test_folded_sulcus_gap_masking_and_inverted_orientation`),
- quantitative `AR(1)` leakage reduction from random-contact `KFold` to contiguous spatial-block `GroupKFold` (`test_ar1_spatial_autocorrelation_leakage_random_vs_block_cv`).
