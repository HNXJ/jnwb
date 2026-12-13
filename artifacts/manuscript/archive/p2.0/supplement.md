# Supplementary Information: JNWB: Enabling Agentic Analysis of Neurodata Without Borders

**Authors:** HN (`#001`)  
**Software baseline:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`)  
**Publication package:** `p2.0`

## S1. Integrated Public DANDI 000253 Workflow Details

All real-data analyses execute deterministically via `run_public_nwb_workflow.py` against `dandi000253_excerpt.nwb` (DANDI:000253 v0.240503.0152, CC-BY-4.0, session `sub-649323_ses-1232959154`, probe B VISpm): `297` total units, `246` curated `good` units, `125` grating trials (`100` finite-orientation trials across `2` stimulus classes, `75:25` split; 5-fold balanced decoding accuracy `0.980` vs. `0.508 ± 0.048` null, `p = 0.0099`; raw accuracy `0.990`), and `10` VISpm LFP contacts (`f_s = 1250.0 Hz` via `derive_tick_clock`, `40 µm` effective spacing). Across `125` epochs (`30–80 Hz` Welch PSD), `aggregate_to_db(..., how="mean_of_ratios")` yields `+0.34` to `+1.88 dB` gamma power change across contacts, whereas naive trial-averaged decibels (`mean(10 log10(P/B))`) underestimate every contact by `0.32–0.61 dB` (mean Jensen bias `+0.505 dB`; max `+0.610 dB` on contact `0`).

## S2. `vFLIP-GI` Held-Out Calibration and Localization Trade-Offs

| Geometry | `vFLIP2` FPR | `GI` (@7.06) | `GI` (geom.) | Gain Mode (`SNR=4`) | `vFLIP2` Acc / ±1c | `GI` Acc / ±1c | `GI` MedErr |
|---|---:|---:|---:|---|---:|---:|---:|
| `16 x 100 µm` | `0.046` | `0.014` | `0.062` | Uniform | `1.00 / 0.29` | `1.00 / 0.20` | `3.0 ch` |
| `24 x 100 µm` | `0.092` | `0.030` | `0.036` | Checkerboard | `0.98 / 0.34` | `1.00 / 0.18` | `3.0 ch` |
| `32 x 100 µm` | `0.194` | `0.042` | `0.042` | Random | `0.41 / 0.12` | `1.00 / 0.24` | `3.0 ch` |
| `64 x 100 µm` | `0.416` | `0.146` | `0.076` | Broadband null (`n=500`) | `vFLIP2`: `0.000` | `GI`: `0.006` | — |
| `64 x 200 µm` | `0.672` | `0.498` | `0.052` | `1/f` tilt null (`n=500`) | `vFLIP2`: `0.000` | `GI`: `1.000` | — |

## S3. Experiment 1 Methodological Audit (`18` Tasks, `162` Executions)

All `18` tasks (`T01`–`T18`, `claude-sonnet-5-5`, `claude` CLI, `12` turns, `240 s`, `$11.50` spend) were audited in `benchmark_methodological_audit_p2.json`. Fourteen tasks scored `1.000` in every arm and `T04` tied at `0.500`, leaving `n_nz = 2` nonzero task differences for `C2 - C0` (min attainable `p = 0.500`), `n_nz = 3` for `C1 - C0` (min `p = 0.250`), and `n_nz = 1` for `C2 - C1` (min `p = 1.000`). All `9` `T04` executions recovered `sink_channel = 12` (scoring `0.500` because oracle `earliest_onset_ms = NaN` fails IEEE-754 `abs(x - NaN) <= 15.0`). All `3` `C0` `T09` executions returned `1` non-significant cluster (`p = 0.522, 0.522, 0.507`), retaining the null identically to `C1`/`C2` (`0` clusters, `p = 1.0`).

| Analysis | `C0` | `C1` | `C2` | `C2 - C0` | Exact `p` (`p_holm`) |
|---|---:|---:|---:|---:|---:|
| Frozen primary (Acc.) | `0.880` | `0.954` | `0.972` | `+0.093` | `0.500` (`1.000`) |
| Suppl. `T04`-corrected | `0.907` | `0.981` | `1.000` | `+0.093` | `0.500` (—) |
| Suppl. `T04`+`T09` null-retained | `0.963` | `0.981` | `1.000` | `+0.037` | `1.000` (—) |

## S4. Experiment 2 Full `12 x 9` Matrix, Rubric Audit, and Multiplicity Sensitivity

Across all `37` non-timeout partial-score executions, `38` dimension failures occurred: `CH01` `selectivity_unit` (`14`), `CH04` `gain_invariance` (`11`) and `csd_onset` (`1`), `CH07` `log_last_accuracy` (`11`), and `CH10` `integrity_enumeration` (`1`).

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

| Model | Metric | Contrast | `p_exact` | `p_holm,3` | `p_holm,12` | `p_holm,18` |
|---|---|---|---:|---:|---:|---:|
| `claude-sonnet-5-5` | Cost (USD) | `C2 - C1` | `0.0107` | `0.0107` | `0.0645` | `0.1289` |
| `claude-sonnet-5-5` | Cost (USD) | `C1 - C0` | `0.0005` | `0.0015` | `0.0059` | `0.0088` |
| `claude-haiku-5-5` | Cost (USD) | `C2 - C1` | `0.0020` | `0.0039` | `0.0195` | `0.0313` |
| `claude-haiku-5-5` | Latency (s) | `C2 - C1` | `0.0024` | `0.0073` | `0.0220` | `0.0366` |
| `gemini-4-carbon-medium` | Latency (s) | `C2 - C0` | `0.0273` | `0.0820` | — | `0.3008` |
