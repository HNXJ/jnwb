# 18-15 CSD vs MUAe Layer-4 Marker Attribution Receipt

- **Commit:** `0de11ce1e8cd4f445ce033e80fa133c17f92fccd` (`jnwb 0.2.19`)
- **Timestamp (UTC):** `2026-12-09T01:22:56Z`
- **Preregistered spec:** `artifacts/evidence/0.2.20/csd_muae_attribution_spec.md`
- **Data source:** `/mnt/f/nwb-omission` (`69` valid probes across `21` sessions, `3` subjects)
- **Environment:** `Python 3.14.4`, `NumPy 2.5.5`, `SeedSequence(20261208)`, `n_boot=10000`

## Stratum: `primary` (`19` probes)

| Variant | `n` (sess / subj) | `D_cm` (um) | `95% CI` (um) | Signed med (um) | IQR (um) | Edge CSD | Floor-bound CSD |
|---|---:|---:|---|---:|---|---|---|
| `legacy_15_11` | 13 (10 / 1) | 1400.0 | [840.0, 2000.0] | -360.0 | [440.0, 2160.0] | 4/13 | 11/13 |
| `C1_interior_only` | 13 (10 / 1) | 840.0 | [360.0, 2000.0] | +360.0 | [360.0, 2000.0] | 0/13 | 9/13 |
| `C2_per_contact_sd` | 13 (10 / 1) | 1400.0 | [560.0, 3240.0] | +840.0 | [840.0, 3240.0] | 2/13 | 10/13 |
| `C3_onset_floor_10ms` | 13 (10 / 1) | 800.0 | [360.0, 2000.0] | +360.0 | [360.0, 2000.0] | 2/13 | 11/13 |
| `C1_C2_C3_vs_muae25` | 13 (10 / 1) | 1680.0 | [360.0, 3240.0] | +840.0 | [640.0, 3240.0] | 0/13 | 3/13 |
| `C1_C2_C3_vs_muae10` | 13 (10 / 1) | 1640.0 | [360.0, 3240.0] | +840.0 | [640.0, 3240.0] | 0/13 | 3/13 |
| `peak_csd_vs_muae_peak` | 19 (11 / 2) | 1280.0 | [600.0, 1640.0] | -80.0 | [520.0, 3080.0] | — | — |

## Stratum: `multi_area` (`23` probes)

| Variant | `n` (sess / subj) | `D_cm` (um) | `95% CI` (um) | Signed med (um) | IQR (um) | Edge CSD | Floor-bound CSD |
|---|---:|---:|---|---:|---|---|---|
| `legacy_15_11` | 22 (12 / 3) | 1340.0 | [400.0, 1920.0] | -80.0 | [160.0, 2610.0] | 1/22 | 19/22 |
| `C1_interior_only` | 22 (12 / 3) | 1300.0 | [400.0, 1920.0] | -80.0 | [160.0, 2610.0] | 0/22 | 19/22 |
| `C2_per_contact_sd` | 22 (12 / 3) | 1300.0 | [360.0, 2440.0] | -1100.0 | [270.0, 2800.0] | 2/22 | 17/22 |
| `C3_onset_floor_10ms` | 22 (12 / 3) | 1220.0 | [480.0, 2020.0] | -380.0 | [420.0, 2590.0] | 1/22 | 15/22 |
| `C1_C2_C3_vs_muae25` | 22 (12 / 3) | 1700.0 | [1000.0, 3120.0] | -1100.0 | [710.0, 3540.0] | 0/22 | 8/22 |
| `C1_C2_C3_vs_muae10` | 22 (12 / 3) | 1640.0 | [960.0, 2920.0] | -600.0 | [350.0, 2960.0] | 0/22 | 8/22 |
| `peak_csd_vs_muae_peak` | 23 (12 / 3) | 1440.0 | [680.0, 2040.0] | +120.0 | [620.0, 2140.0] | — | — |

## Stratum: `frontal` (`27` probes)

| Variant | `n` (sess / subj) | `D_cm` (um) | `95% CI` (um) | Signed med (um) | IQR (um) | Edge CSD | Floor-bound CSD |
|---|---:|---:|---|---:|---|---|---|
| `legacy_15_11` | 25 (17 / 2) | 800.0 | [650.0, 1475.0] | -575.0 | [425.0, 1875.0] | 6/25 | 13/25 |
| `C1_interior_only` | 25 (17 / 2) | 775.0 | [662.5, 1275.0] | -575.0 | [520.0, 1675.0] | 0/25 | 14/25 |
| `C2_per_contact_sd` | 25 (17 / 2) | 725.0 | [225.0, 1600.0] | -125.0 | [225.0, 1875.0] | 2/25 | 6/25 |
| `C3_onset_floor_10ms` | 25 (17 / 2) | 800.0 | [597.5, 1450.0] | -225.0 | [425.0, 1875.0] | 6/25 | 8/25 |
| `C1_C2_C3_vs_muae25` | 25 (17 / 2) | 800.0 | [275.0, 1552.5] | -150.0 | [225.0, 1875.0] | 0/25 | 3/25 |
| `C1_C2_C3_vs_muae10` | 25 (17 / 2) | 800.0 | [275.0, 1552.5] | -150.0 | [225.0, 1875.0] | 0/25 | 3/25 |
| `peak_csd_vs_muae_peak` | 27 (17 / 2) | 640.0 | [300.0, 942.5] | +25.0 | [250.0, 1080.0] | — | — |


## Attribution Summary, Preserved Negative Result & Provenance

- **Artifact elimination:** Applying `C1+C2+C3` eliminates edge-contact CSD picks (`4/13 -> 0/13` primary, `1/22 -> 0/22` multi-area, `6/25 -> 0/25` frontal) and reduces floor-bound CSD onsets (`11/13 -> 3/13` primary, `19/22 -> 8/22` multi-area, `13/25 -> 3/25` frontal).
- **Preserved negative result:** Even with `C1+C2+C3` and matched `[10, 150] ms` MUAe onset, `D_cm` remains `1640.0 um` (`95% CI [360.0, 3240.0]`, `signed_median +840.0 um`) in `primary` (`1640.0 um` multi-area, `800.0 um` frontal), and peak-amplitude localization (`peak_csd_vs_muae_peak`) gives `1280.0 um` (`95% CI [600.0, 1640.0]`). Boundary artifacts and onset censoring do not explain the macro-scale `> 1200 um` spatial divergence between earliest/peak CSD sink and MUAe onset on these real probes.
- **Producer SHA-256:** `f874fe906c06ffb0633c1e894821dbbbdfef5da84072610090a3c3054a2a31cb`
- **`evoked_csd_sink` SHA-256:** `b7dd87301b47a12b1173d300dface6608942c44e8b263350fd314d6499e21dcd`
