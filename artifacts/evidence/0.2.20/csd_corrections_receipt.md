# 18-14 CSD Sink Corrections Diagnostic & Closure Receipt

- **Commit:** `f8a988250ab96c8816faeab3f23fee3cb78d3824` (`jnwb 0.2.20`)
- **Timestamp (UTC):** `2026-12-09T02:23:10Z`
- **Environment:** `Python 3.14.4`, `NumPy 2.5.5`
- **Parameters:** `N_CONTACTS=32`, `PITCH_UM=100.0`, `FS_HZ=1000.0`, `N_PROBES=50` per cell

## 1. Analytical Noiseless Oracles (`z0=12` interior, `z0=3` near-edge; tiny baseline jitter `1e-6`)

| Variant | `z0=12, t0=15` (pos / onset / z / phys mag) | `z0=12, t0=30` (pos / onset / z / phys mag) | `z0=3, t0=30` (pos / onset / z / phys mag) |
|---|---|---|---|
| `legacy_baseline` | 1200 um / 25.0 ms / 1.25e+05 / 1.92e+07 | 1200 um / 31.0 ms / 1.42e+05 / 2.19e+07 | 300 um / 31.0 ms / 1.42e+05 / 2.19e+07 |
| `C1_interior_only` | 1200 um / 25.0 ms / 1.23e+05 / 1.92e+07 | 1200 um / 31.0 ms / 1.40e+05 / 2.19e+07 | 300 um / 31.0 ms / 1.40e+05 / 2.19e+07 |
| `C2_per_contact_sd` | 1200 um / 25.0 ms / 1.18e+05 / 1.92e+07 | 1200 um / 31.0 ms / 1.34e+05 / 2.19e+07 | 300 um / 31.0 ms / 1.51e+05 / 2.19e+07 |
| `C3_onset_floor_10ms` | 1200 um / 16.0 ms / 1.25e+05 / 1.92e+07 | 1200 um / 31.0 ms / 1.42e+05 / 2.19e+07 | 300 um / 31.0 ms / 1.42e+05 / 2.19e+07 |
| `C1_C2_C3_default` | 1200 um / 16.0 ms / 1.18e+05 / 1.92e+07 | 1200 um / 31.0 ms / 1.34e+05 / 2.19e+07 | 300 um / 31.0 ms / 1.51e+05 / 2.19e+07 |

## 2. Control Family 1 — Global & Edge False Acceptance under `SNR=0` Null (`n=50`, `SeedSequence(18141)`)

| Variant | Noise | Homoscedastic `strongest` | Homoscedastic `earliest` | 5x edge `strongest` (global) | 5x edge `earliest` (global) | 5x edge `strongest` on edge (`0,1,30,31`) |
|---|---|---|---|---|---|---|
| `legacy_baseline` | white | 50/50 (1.00, [0.93, 1.00]) | 0/50 (0.00, [0.00, 0.07]) | 50/50 (1.00, [0.93, 1.00]) | 0/50 (0.00, [0.00, 0.07]) | 42/50 (0.84, [0.71, 0.93]) |
| `C1_interior_only` | white | 48/50 (0.96, [0.86, 1.00]) | 0/50 (0.00, [0.00, 0.07]) | 50/50 (1.00, [0.93, 1.00]) | 0/50 (0.00, [0.00, 0.07]) | 42/50 (0.84, [0.71, 0.93]) |
| `C2_per_contact_sd` | white | 50/50 (1.00, [0.93, 1.00]) | 0/50 (0.00, [0.00, 0.07]) | 50/50 (1.00, [0.93, 1.00]) | 0/50 (0.00, [0.00, 0.07]) | 4/50 (0.08, [0.02, 0.19]) |
| `C3_onset_floor_10ms` | white | 50/50 (1.00, [0.93, 1.00]) | 0/50 (0.00, [0.00, 0.07]) | 50/50 (1.00, [0.93, 1.00]) | 0/50 (0.00, [0.00, 0.07]) | 42/50 (0.84, [0.71, 0.93]) |
| `C1_C2_C3_default` | white | 50/50 (1.00, [0.93, 1.00]) | 0/50 (0.00, [0.00, 0.07]) | 50/50 (1.00, [0.93, 1.00]) | 0/50 (0.00, [0.00, 0.07]) | 3/50 (0.06, [0.01, 0.17]) |
| `legacy_baseline` | 40Hz_LP | 27/50 (0.54, [0.39, 0.68]) | 40/50 (0.80, [0.66, 0.90]) | 50/50 (1.00, [0.93, 1.00]) | 50/50 (1.00, [0.93, 1.00]) | 31/50 (0.62, [0.47, 0.75]) |
| `C1_interior_only` | 40Hz_LP | 25/50 (0.50, [0.36, 0.64]) | 38/50 (0.76, [0.62, 0.87]) | 50/50 (1.00, [0.93, 1.00]) | 50/50 (1.00, [0.93, 1.00]) | 30/50 (0.60, [0.45, 0.74]) |
| `C2_per_contact_sd` | 40Hz_LP | 49/50 (0.98, [0.89, 1.00]) | 50/50 (1.00, [0.93, 1.00]) | 49/50 (0.98, [0.89, 1.00]) | 50/50 (1.00, [0.93, 1.00]) | 2/50 (0.04, [0.00, 0.14]) |
| `C3_onset_floor_10ms` | 40Hz_LP | 27/50 (0.54, [0.39, 0.68]) | 40/50 (0.80, [0.66, 0.90]) | 50/50 (1.00, [0.93, 1.00]) | 50/50 (1.00, [0.93, 1.00]) | 31/50 (0.62, [0.47, 0.75]) |
| `C1_C2_C3_default` | 40Hz_LP | 49/50 (0.98, [0.89, 1.00]) | 50/50 (1.00, [0.93, 1.00]) | 49/50 (0.98, [0.89, 1.00]) | 50/50 (1.00, [0.93, 1.00]) | 0/50 (0.00, [0.00, 0.07]) |

*Preserved negative result:* Because `min_sink_z=3.0` and `onset_z=3.0` are unadjusted per-contact thresholds across 30–32 contacts and 110+ samples, global `SNR=0` false acceptance remains near `1.00` (`50/50`) for `strongest_contact` and high for `earliest_contact` (especially under temporally autocorrelated 40 Hz noise). `C1+C2+C3` eliminates the `5x` edge-noise bias (`42/50 -> 2-3/50`) without claiming shaft-wide FWER control.

## 3. Control Family 2 — Boundary Ramp + 5x Edge Noise + Planted Interior Sink (`z0=14`, `t0=35 ms`, `n=50`, `SeedSequence(18142)`)

| Variant | Recovery `<= 100 um` | False edge strongest (`0,1,30,31`) | Median `|z_hat - z0|` (um) |
|---|---|---|---|
| `legacy_baseline` | 0/50 (0.00, [0.00, 0.07]) | 29/50 (0.58, [0.43, 0.72]) | 1300.0 |
| `C1_interior_only` | 0/50 (0.00, [0.00, 0.07]) | 29/50 (0.58, [0.43, 0.72]) | 1300.0 |
| `C2_per_contact_sd` | 42/50 (0.84, [0.71, 0.93]) | 1/50 (0.02, [0.00, 0.11]) | 50.0 |
| `C3_onset_floor_10ms` | 0/50 (0.00, [0.00, 0.07]) | 29/50 (0.58, [0.43, 0.72]) | 1300.0 |
| `C1_C2_C3_default` | 42/50 (0.84, [0.71, 0.93]) | 1/50 (0.02, [0.00, 0.11]) | 50.0 |

### Magnitude-vs-SNR Separation Control (quiet sink at `z=10`, larger noisier sink at `z=20`)

- `strongest_contact` (highest standardized z): `10` (`strongest_z=14.78`, `strongest_csd_magnitude=2.47e+07`)
- `peak_csd_contact` (largest absolute physical CSD): `20` (`peak_csd_magnitude=5.43e+08`)

## 4. Control Family 3 — Early-Onset Floor Censoring vs Residual Onset Bias (`z0=14`, `n=50` per `t0`, `SeedSequence(18143)`)

| Variant | `t0` (ms) | Floor-bound rate | Residual bias all `med (IQR)` (ms) | Uncensored bias `med (IQR)` (ms) |
|---|---:|---|---|---|
| `legacy_baseline` | 15 | 13/50 (0.26, [0.15, 0.40]) | +12.0 [+10.0, +14.0] | +13.0 [+12.0, +16.5] (n=27) |
| `legacy_baseline` | 20 | 2/50 (0.04, [0.00, 0.14]) | +9.0 [+7.0, +11.0] | +9.0 [+7.8, +11.0] (n=36) |
| `legacy_baseline` | 35 | 0/50 (0.00, [0.00, 0.07]) | +10.0 [+8.0, +12.5] | +10.0 [+8.0, +12.5] (n=39) |
| `C1_interior_only` | 15 | 13/50 (0.26, [0.15, 0.40]) | +12.0 [+10.0, +14.0] | +13.0 [+12.0, +16.5] (n=27) |
| `C1_interior_only` | 20 | 1/50 (0.02, [0.00, 0.11]) | +9.5 [+7.2, +11.8] | +10.0 [+8.0, +12.0] (n=37) |
| `C1_interior_only` | 35 | 0/50 (0.00, [0.00, 0.07]) | +10.0 [+8.0, +13.0] | +10.0 [+8.0, +13.0] (n=37) |
| `C2_per_contact_sd` | 15 | 15/50 (0.30, [0.18, 0.45]) | +12.0 [+10.0, +14.0] | +13.0 [+12.0, +21.0] (n=21) |
| `C2_per_contact_sd` | 20 | 1/50 (0.02, [0.00, 0.11]) | +9.0 [+7.0, +12.0] | +9.5 [+7.2, +12.0] (n=34) |
| `C2_per_contact_sd` | 35 | 0/50 (0.00, [0.00, 0.07]) | +9.5 [+7.2, +11.8] | +9.5 [+7.2, +11.8] (n=38) |
| `C3_onset_floor_10ms` | 15 | 0/50 (0.00, [0.00, 0.07]) | +11.0 [+8.2, +13.0] | +11.0 [+8.2, +13.0] (n=42) |
| `C3_onset_floor_10ms` | 20 | 0/50 (0.00, [0.00, 0.07]) | +9.0 [+7.0, +11.0] | +9.0 [+7.0, +11.0] (n=38) |
| `C3_onset_floor_10ms` | 35 | 0/50 (0.00, [0.00, 0.07]) | +10.0 [+8.0, +12.5] | +10.0 [+8.0, +12.5] (n=39) |
| `C1_C2_C3_default` | 15 | 0/50 (0.00, [0.00, 0.07]) | +10.0 [+8.0, +12.0] | +10.0 [+8.0, +12.0] (n=38) |
| `C1_C2_C3_default` | 20 | 0/50 (0.00, [0.00, 0.07]) | +9.0 [+7.0, +12.0] | +9.0 [+7.0, +12.0] (n=35) |
| `C1_C2_C3_default` | 35 | 0/50 (0.00, [0.00, 0.07]) | +9.5 [+7.2, +11.8] | +9.5 [+7.2, +11.8] (n=38) |

## 5. Adopted Method & Migration Policy (Option A, Ruled 2026-12-08)

1. **Default (`C1+C2+C3`)**: `edge_policy='interior'`, `baseline_mode='per_contact'`, `onset_earliest_ms=10.0`.
2. **Explicit legacy reproduction**: pass `edge_policy='repeat'`, `baseline_mode='pooled'`, `onset_earliest_ms=25.0`.
3. **Output separation**: `strongest_z` / `strongest_csd_magnitude` report standardized peak and its physical CSD; `peak_csd_contact` / `peak_csd_magnitude` / `peak_csd_position_um` report the largest physical CSD sink independent of per-contact baseline SD.
4. **Deterministic change**: documented in `CHANGELOG.md` under `[results change: deterministic]`.
