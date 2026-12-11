# vFLIP-GI Synthetic Calibration & Nuisance Receipt

- Declared version: `0.2.21`, seed `0`, `n_null=200`, `n_planted=100`.
- Calibrated 100 um 95th-percentile threshold: `7.0863` (rounded up to `7.09`; module constant `7.09`).

## 1. Null FPR (`snr=0`) Across Contact Spacings

| Spacing (um) | vFLIP2 FPR (@6.0) | vFLIP-GI FPR (@6.0) | vFLIP-GI FPR (@cal) | vFLIP-GI p95 (uncond) |
|---|---|---|---|---|
| 25 | 0.000 | 0.000 | 0.000 | None |
| 50 | 0.010 | 0.010 | 0.000 | 4.948 |
| 100 | 0.220 | 0.295 | 0.050 | 7.086 |
| 150 | 0.290 | 0.410 | 0.185 | 7.847 |
| 200 | 0.330 | 0.380 | 0.225 | 8.132 |

## 2. Broadband 4x Voltage Ramp Null (`snr=0`, 100 um)

- vFLIP2 (@6.0): FPR `0.000`
- vFLIP-GI (@7.09): FPR `0.050`

## 3. Planted Motif Recovery (`100 um`, `|z_hat - z_0| <= 1` contact)

| SNR | Gain Mode | vFLIP2 Accept | vFLIP2 Recov@1c | vFLIP-GI Accept | vFLIP-GI Recov@1c |
|---|---|---|---|---|---|
| 1 | uniform | 1.00 | 0.32 | 1.00 | 0.32 |
| 1 | checker | 0.89 | 0.32 | 1.00 | 0.23 |
| 1 | random | 0.39 | 0.02 | 1.00 | 0.21 |
| 2 | uniform | 1.00 | 0.38 | 1.00 | 0.23 |
| 2 | checker | 0.95 | 0.39 | 1.00 | 0.18 |
| 2 | random | 0.44 | 0.08 | 1.00 | 0.25 |
| 4 | uniform | 1.00 | 0.28 | 1.00 | 0.24 |
| 4 | checker | 0.94 | 0.32 | 1.00 | 0.21 |
| 4 | random | 0.49 | 0.19 | 1.00 | 0.22 |
| 8 | uniform | 1.00 | 0.33 | 1.00 | 0.19 |
| 8 | checker | 0.99 | 0.32 | 1.00 | 0.22 |
| 8 | random | 0.48 | 0.08 | 1.00 | 0.16 |

## 4. Inverted Orientation Check (`snr=4`, uniform gain, 100 um)

- vFLIP2: accept `1.00`, recov@1c `0.36`, orient acc `1.0`
- vFLIP-GI: accept `1.00`, recov@1c `0.21`, orient acc `1.0`
