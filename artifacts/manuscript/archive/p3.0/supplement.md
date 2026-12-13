# Supplementary Information: JNWB: Enabling Agentic Analysis of Neurodata Without Borders

**Authors:** HN (`#001`)  
**Software baseline:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`)  
**Publication package:** `p3.0`

## S1. Public DANDI 000253 Workflow and Independent Audit

`examples/data/dandi000253_excerpt.nwb` (`7,999,167 B`, `sha256: 049518a12119162181ace32bc26ca66d800e2fa53748a9cfe0e95dc8d0230aac`, DANDI:000253 v0.240503.0152, CC-BY-4.0, `sub-649323_ses-1232959154`, probe B VISpm):
- **Clock:** `f_s = 1250.0 Hz`; cross-correlation lags on channel `1274`: `+6.4 ms`, `+6.4 ms`, `+8.8 ms` (all within `±10 ms`).
- **Units:** `246/297` good (`246/246` `obs_intervals` valid); `76` $t$-test vs. `77` Wilcoxon BH-FDR (`71` overlap).
- **Decoding:** `100` finite trials (`75` at `45°`, `25` at `135°`; period-4 sequence, `50` runs, `z = +3.09`, `p = 0.0020`). `0.980` balanced accuracy across shuffled, sequential, and contiguous-block 5-fold CV; IID null `0.502 ± 0.051` (`p = 0.0010`); circular shift `0.753 ± 0.130` (`p_circ = 0.2500`).
- **PSD & CSD:** `jnwb.spectral.compute_psd` vs. `jnwb.mne.compute_psd` max relative diff `0.0`. `mean_of_ratios` `+1.199 dB` vs. naive `+0.694 dB` (mean Jensen bias `+0.505 dB`). Verified physical pitch `80.0 µm` (`VISpm6b`–`VISpm1`): sink at contact `2` (`1250`, `VISpm5`), `z = 7.99`, onset `68.5 ms`.

## S2. Five-Lineage `vFLIP` Comparison (`32 x 100 µm`)

| Estimator | `SNR=0` AR(1) | Gamma Ramp | Beta Ramp | `1/f` Tilt | Impedance Tilt | `SNR=4` Rand. Acc / ±1c (MedErr) |
|---|---:|---:|---:|---:|---:|---|
| `vFLIP` | `0.000` | `0.320` | `0.214` | `0.000` | `0.000` | `0.590 / 0.090` (`3.67 ch`) |
| `vFLIP2` | `0.206` | `0.938` | `0.642` | `0.000` | `0.002` | `0.430 / 0.060` (`4.00 ch`) |
| `vFLIP-GI` (0.3.0) | `0.042` | `1.000` | `1.000` | `1.000` | `0.350` | `1.000 / 0.230` (`3.00 ch`) |
| `GI-OLS-Detrend` | `0.024` | `0.898` | `0.928` | `0.002` | `0.000` | `1.000 / 0.285` (`3.00 ch`) |
| `GI-Robust-DualBand` | `0.004` | `0.004` | `0.030` | `0.002` | `0.004` | `1.000 / 0.135` (`4.04 ch`) |

## S3. Experiment 1 Conformity vs. Blinded Semantic Correctness (`n = 18`)

| Analysis | `C0` | `C1` | `C2` | `C2 - C0` | Exact `p` (`p_holm`) |
|---|---:|---:|---:|---:|---:|
| Preregistered Methodological Conformity | `0.880` | `0.954` | `0.972` | `+0.093` | `0.500` (`1.000`) |
| Blinded Scientific Correctness | `0.963` | `0.981` | `1.000` | `+0.037` | `1.000` (`1.000`) |
| Execution Reliability (JSON completion) | `0.963` | `0.981` | `1.000` | `+0.037` | — |

## S4. Experiment 2 Matrix, Blinded Adjudication, and Multiplicity

| Task | Sonnet `C0` | Sonnet `C1` | Sonnet `C2` | Haiku `C0` | Haiku `C1` | Haiku `C2` | Gemini `C0` | Gemini `C1` | Gemini `C2` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `CH01` | `0.67` | `0.67` | `0.67` | `0.67` | `0.67` | `0.67` | `0.67` | `0.00**` | `0.00**` |
| `CH02` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` |
| `CH03` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `0.50*` | `1.00` | `0.50*` |
| `CH04` | `0.75` | `0.75` | `0.88` | `0.75` | `0.88` | `0.62` | `0.38*` | `0.00**` | `0.00**` |
| `CH05` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` |
| `CH06` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` |
| `CH07` | `0.50` | `0.50` | `0.50` | `0.50` | `0.50` | `0.75` | `0.50*` | `0.00**` | `0.00**` |
| `CH08` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `0.00**` | `1.00` | `1.00` |
| `CH09` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` |
| `CH10` | `0.75` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `0.00**` | `0.00**` | `0.00**` |
| `CH11` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` |
| `CH12` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00` | `1.00**` | `1.00` |

| Model | Blinded `C0/C1/C2` | `C2 - C0` | `p_holm` | Reliab. `C0/C1/C2` |
|---|---:|---:|---:|---:|
| `claude-sonnet-5-5` | `0.948 / 0.958 / 0.958` | `+0.010` | `1.000` | `1.00 / 1.00 / 1.00` |
| `claude-haiku-5-5` | `0.958 / 0.958 / 0.969` | `+0.010` | `1.000` | `1.00 / 1.00 / 1.00` |
| `gemini-4-carbon-medium` | `0.708 / 0.667 / 0.625` | `-0.083` | `1.000` | `0.71 / 0.58 / 0.63` |
| **Pooled** | **`0.872 / 0.861 / 0.851`** | **`-0.021`** | **`1.000`** | **`0.90 / 0.86 / 0.88`** |
