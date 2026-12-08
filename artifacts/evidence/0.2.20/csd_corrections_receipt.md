# 18-14 CSD Sink Corrections Diagnostic Receipt

- **Baseline commit:** `a44686f1f13ef74f82a32849cb8129d46d576ffe` (`jnwb 0.2.19`)
- **Timestamp (UTC):** `2026-12-08T06:57:05Z`
- **Environment:** `Python 3.14.4`, `NumPy 2.5.5`
- **Parameters:** `N_CONTACTS=32`, `PITCH_UM=100.0`, `FS_HZ=1000.0`, `N_PROBES=50` per cell

## 1. Analytical Noiseless Oracles (`z0=12` interior, `z0=3` near-edge; tiny baseline jitter `1e-6`)

| Variant | `z0=12, t0=15` (pos um / onset ms) | `z0=12, t0=30` (pos um / onset ms) | `z0=3, t0=30` (pos um / onset ms) |
|---|---|---|---|
| `baseline` | 1200 / 25.0 | 1200 / 31.0 | 300 / 31.0 |
| `C1_interior_only` | 1200 / 25.0 | 1200 / 31.0 | 300 / 31.0 |
| `C2_per_contact_sd` | 1200 / 25.0 | 1200 / 31.0 | 300 / 31.0 |
| `C3_onset_floor_10ms` | 1200 / 16.0 | 1200 / 31.0 | 300 / 31.0 |
| `C1_C2_C3_combined` | 1200 / 16.0 | 1200 / 31.0 | 300 / 31.0 |

## 2. Control Family 1 — Null Probes (`snr=0`, `n=50`, `SeedSequence(18141)`)

| Variant | Homoscedastic false-accept (strongest) | 5x edge-noise false-accept (strongest) | 5x edge-noise false-accept on edge (`0,1,30,31`) |
|---|---|---|---|
| `baseline` | 50/50 (1.00, [0.93, 1.00]) | 50/50 (1.00, [0.93, 1.00]) | 42/50 (0.84, [0.71, 0.93]) |
| `C1_interior_only` | 49/50 (0.98, [0.89, 1.00]) | 50/50 (1.00, [0.93, 1.00]) | 42/50 (0.84, [0.71, 0.93]) |
| `C2_per_contact_sd` | 50/50 (1.00, [0.93, 1.00]) | 50/50 (1.00, [0.93, 1.00]) | 4/50 (0.08, [0.02, 0.19]) |
| `C3_onset_floor_10ms` | 50/50 (1.00, [0.93, 1.00]) | 50/50 (1.00, [0.93, 1.00]) | 42/50 (0.84, [0.71, 0.93]) |
| `C1_C2_C3_combined` | 50/50 (1.00, [0.93, 1.00]) | 50/50 (1.00, [0.93, 1.00]) | 3/50 (0.06, [0.01, 0.17]) |

## 3. Control Family 2 — Boundary Linear Ramp + 5x Edge Noise + Planted Interior Sink (`z0=14`, `t0=35 ms`, `n=50`, `SeedSequence(18142)`)

| Variant | Recovery `<= 100 um` | False edge strongest (`0,1,30,31`) | Median `|z_hat - z0|` (um) |
|---|---|---|---|
| `baseline` | 0/50 (0.00, [0.00, 0.07]) | 29/50 (0.58, [0.43, 0.72]) | 1300.0 |
| `C1_interior_only` | 0/50 (0.00, [0.00, 0.07]) | 29/50 (0.58, [0.43, 0.72]) | 1300.0 |
| `C2_per_contact_sd` | 42/50 (0.84, [0.71, 0.93]) | 1/50 (0.02, [0.00, 0.11]) | 50.0 |
| `C3_onset_floor_10ms` | 0/50 (0.00, [0.00, 0.07]) | 29/50 (0.58, [0.43, 0.72]) | 1300.0 |
| `C1_C2_C3_combined` | 42/50 (0.84, [0.71, 0.93]) | 1/50 (0.02, [0.00, 0.11]) | 50.0 |

## 4. Control Family 3 — Early-Onset Interior Sink (`z0=14`, `n=50` per `t0`, `SeedSequence(18143)`)

| Variant | `t0=15 ms` floor-bound | `t0=15 ms` med onset (ms) | `t0=20 ms` floor-bound | `t0=20 ms` med onset (ms) | `t0=35 ms` med onset (ms) |
|---|---|---|---|---|---|
| `baseline` | 13/50 (0.26, [0.15, 0.40]) | 27.0 | 2/50 (0.04, [0.00, 0.14]) | 29.0 | 45.0 |
| `C1_interior_only` | 13/50 (0.26, [0.15, 0.40]) | 27.0 | 1/50 (0.02, [0.00, 0.11]) | 29.5 | 45.0 |
| `C2_per_contact_sd` | 15/50 (0.30, [0.18, 0.45]) | 27.0 | 1/50 (0.02, [0.00, 0.11]) | 29.0 | 44.5 |
| `C3_onset_floor_10ms` | 0/50 (0.00, [0.00, 0.07]) | 26.0 | 0/50 (0.00, [0.00, 0.07]) | 29.0 | 45.0 |
| `C1_C2_C3_combined` | 0/50 (0.00, [0.00, 0.07]) | 25.0 | 0/50 (0.00, [0.00, 0.07]) | 29.0 | 44.5 |

## 5. Proposed Method & Migration Policy (for Hamm's Ruling before Code)

1. **Recommended method (`C1_C2_C3_combined`)**:
   - **C1 (interior-only second difference)**: mask edge contacts `0` and `n_usable - 1` (`np.nan` in CSD) so repeated-end first differences cannot fabricate boundary sinks.
   - **C2 (per-contact baseline SD)**: normalize each contact by its own baseline SD (`ddof=1`, guarded against zero/non-finite SD) instead of a pooled SD across contacts.
   - **C3 (`onset_earliest_ms=10.0` default)**: lower the onset search floor from `25.0 ms` to `10.0 ms` (still excluding stimulus artifact around `0 ms`) so early `15–20 ms` laminar sinks are not clamped.
2. **Recommended migration policy**:
   - Expose keyword options (`edge_mode='interior'`, `baseline_norm='per_contact'`, `onset_earliest_ms=10.0`) or bump the defaults cleanly with a `[results change: deterministic]` `CHANGELOG.md` entry in `0.2.20` (no silent behavior change; update `docs/common_mistakes.md` & `docs/10_operation_specifications.md` and `tests/test_laminar_curation.py`).
   - Alternative conservative migration: keep `0.2.19` defaults in `0.2.20` with a deprecation warning pointing to the corrected options until `0.3.0`.
