# 18-15: CSD vs MUAe Layer-4 Marker Disagreement Attribution (Preregistered Spec)

Fixed before running the attribution script on `/mnt/f/nwb-omission`.

## 1. Question & Estimands

On the `15-11` laminar probes (`artifacts/benchmarks/realdata/vflip2_physiology_receipt.json`, where legacy `D_cm = 1400.0 um`, `95% CI [840.0, 2000.0]`, `n=13`, `signed_median = -360.0 um`), how much of the disagreement between the earliest evoked CSD sink (`x_c`) and earliest evoked MUAe onset (`x_m`) is attributable to:

1. `C1` (`edge_policy="interior"` vs `"repeat"`),
2. `C2` (`baseline_mode="per_contact"` vs `"pooled"`),
3. `C3` (`onset_earliest_ms=10.0` vs `25.0`),
4. Matched MUAe onset floor (`[10.0, 150.0]` ms vs `[25.0, 150.0]` ms), and
5. Onset-based vs peak-amplitude localization (`strongest_position_um` / `peak_csd_position_um` vs peak MUAe z)?

Estimands (computed over probes where both compared positions are finite):

- `D_cm = median_p |x_c - x_m|` (um)
- `signed_median = median_p (x_c - x_m)` (um)
- `abs_iqr_um = [Q25, Q75]` (um)
- `ci95_um`: `10,000`-draw session-cluster percentile bootstrap (`SeedSequence(20261208)`)
- `n_probes`, `n_sessions`, `n_subjects`, per-subject breakdown
- `edge_fraction`: fraction of defined `x_c` landing on edge contacts `0` or `n_contacts - 1`
- `csd_floor_fraction`: fraction of defined CSD onsets equal to `onset_earliest_ms`

## 2. Variants

1. `legacy_15_11`: `edge_policy="repeat"`, `baseline_mode="pooled"`, `onset_earliest_ms=25.0` vs `muae_onset([25, 150] ms)`
2. `C1_interior_only`: `edge_policy="interior"`, `baseline_mode="pooled"`, `onset_earliest_ms=25.0` vs `muae_onset([25, 150] ms)`
3. `C2_per_contact_sd`: `edge_policy="repeat"`, `baseline_mode="per_contact"`, `onset_earliest_ms=25.0` vs `muae_onset([25, 150] ms)`
4. `C3_onset_floor_10ms`: `edge_policy="repeat"`, `baseline_mode="pooled"`, `onset_earliest_ms=10.0` vs `muae_onset([25, 150] ms)`
5. `C1_C2_C3_vs_muae25`: `evoked_csd_sink` default (`C1+C2+C3`, `10.0 ms`) vs `muae_onset([25, 150] ms)`
6. `C1_C2_C3_vs_muae10`: `evoked_csd_sink` default (`C1+C2+C3`, `10.0 ms`) vs `muae_onset([10, 150] ms)`
7. `peak_csd_vs_muae_peak`: `peak_csd_position_um` (and `strongest_position_um`) vs peak MUAe z position in `[10, 150] ms`

## 3. Strata & Negative-Result Rule

- Strata follow `15-11`: `primary` (`DP`, `MT`, `TEO`, `V3`, `V4`), with `multi_area` and `frontal` reported apart.
- If `D_cm` remains above `200 um` (`AGREE_UM`) after `C1+C2+C3` and matched `[10, 150] ms` MUAe, preserve the residual disagreement as a negative result (genuine physiological/spatial divergence between L4 synaptic sink and MUAe onset).
