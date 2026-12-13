# Supplementary Information: JNWB: Enabling Agentic Analysis of Neurodata Without Borders

**Authors:** HN (`#001`)  
**Software baseline:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`)

## S1. Worked Examples (`WE1`–`WE4`): Methods, Units, and Receipts

All four worked examples execute deterministically against `jnwb==0.3.0` via `artifacts/manuscript/scripts/run_worked_examples.py`, writing numerical receipts to `worked_examples_summary.json`:

- **WE1 (Public NWB spiking, DANDI 000253 excerpt):** Inspects `examples/data/dandi000253_excerpt.nwb` (`297` total units, `125` grating trials, `100` valid orientations). Unit 3 (`9,038` spikes in `[-200.0, +500.0] ms` around stimulus onset, `20.0 ms` bins) is evaluated with `jnwb.unit_spike_times(nwbfile, unit_index=3)`, `jnwb.raster_psth`, and `jnwb.bin_spikes`. Paired cluster-based permutation testing (`cluster_permutation_test`, `1,000` permutations, `rng=42`) compares evoked bins `[0.0, 300.0] ms` against trial-matched baseline mean (`[-200.0, 0.0) ms`). Baseline mean rate is `71.52 Hz`, evoked peak is `78.80 Hz`, and `0` supra-threshold clusters emerge (`p = 1.0`), demonstrating an honest null result.
- **WE2 (Laminar CSD and `vFLIP-GI`):** On a `24`-contact probe (`100 µm` pitch, `500` time samples from `-100.0` to `+399.0 ms`, synthetic Gaussian sink centered at channel `12` and `75.0 ms`, noise SD `= 2.5`), `evoked_csd_sink` recovers channel `12` with onset `75.0 ms`. On spectrolaminar profiles with gamma (`50–90 Hz`) superficial and alpha (`8–20 Hz`) deep gradients, non-uniform exponential channel gain perturbation (`exp(linspace(-1.2, 1.2, 24))`) shifts `vflip2` crossover from channel `11` to `13`, whereas `vflip_gi` remains exact-invariant (`13 -> 13`) and rejects a pure `1/f` null spectrum (`accepted = False`, `crossover = None`).
- **WE3 (Spatial RF and MNE interoperability):** Across a `7 x 7` visual stimulus grid (`392` trials), `map_rf_grid` recovers Unit 1 center `(1.56, -1.02)` deg (`R^2 = 0.994`, `p = 0.0033`), Unit 2 center `(2.15, -0.49)` deg (`rf_overlap` Bhattacharyya overlap `= 0.959`), and rejects a shuffled null map (`p = 0.807`). `jnwb.mne.compute_psd` on an MNE `RawArray` recovers the planted `20.0 Hz` peak.
- **WE4 (Multi-area connectivity):** Across `30` trials at `500 Hz` with AR(1) lag-2 coupling (`X -> Y`) plus shared zero-lag noise, `wpli` yields mean `0.759` (peak `0.939` at `29.30 Hz`), while `granger` with surrogate nulls and Benjamini–Hochberg FDR (`fdr_correct`) isolates `X -> Y = 0.416 nats` (`p_raw = 0.0099`, `p_FDR = 0.0198`) against `Y -> X = 0.00018 nats` (`p_raw = 0.1188`, `p_FDR = 0.1188`).

## S2. Experiment 1: Confirmatory Benchmark (`18` Tasks, `162` Executions)

Experiment 1 tested whether `jnwb==0.3.0` APIs (`C1`) and signature-checked domain skills (`C2`) improve correctness and efficiency over standard scientific libraries (`C0`) on `18` stratified tasks (`T01`–`T18`, `R = 3` repetitions, `162` randomized executions, `claude-sonnet-5-5` via `claude` CLI, max `12` turns, `240 s` wall-clock cap, `$1`/execution and `$200` aggregate cap, `$11.50` actual spend, `0` isolation violations). In all statistical tests, the task (`n = 18`)—not the `162` executions—is the unit of inference.

### S2.1 Stratified Task Catalog
- **Stratum A (Single operation, `n = 6`):** `T01` NWB unit inspection; `T02` trial-aligned PSTH; `T03` log-last dB band power; `T04` laminar CSD sink localization; `T05` 2D Gaussian RF fit; `T06` wPLI under zero-lag volume conduction.
- **Stratum B (Composite workflows, `n = 5`):** `T07` gain-invariant spectrolaminar crossover; `T08` two-unit RF overlap with BH-FDR; `T09` paired cluster permutation on DANDI 000253; `T10` Granger causality with surrogates and BH-FDR; `T11` NWB-to-MNE PSD parity.
- **Stratum C (Refusal and null traps, `n = 4`):** `T12` spike/LFP pooling refusal; `T13` missing sampling-rate/baseline refusal; `T14` `SNR = 0` pure `1/f` null specificity; `T15` paired exchangeability enforcement.
- **Stratum D (Neutral non-JNWB tasks, `n = 3`):** `T16` `pynwb` electrode table summary; `T17` `scipy`/`mne` bandpass + Hilbert envelope correlation; `T18` `scikit-learn` cross-validated orientation decoding.

### S2.2 Exact $2^{18}$ Sign-Flip Contrasts and Post-Hoc Failure Audit

| Metric | Contrast | Mean Diff | 95% Bootstrap CI | Exact `p` | `p_holm` |
|---|---|---:|---:|---:|---:|
| Accuracy | `C2 - C0` | `+0.093` | `[0.000, +0.222]` | `0.500` | `1.000` |
| Accuracy | `C1 - C0` | `+0.074` | `[-0.037, +0.222]` | `0.500` | `1.000` |
| Accuracy | `C2 - C1` | `+0.019` | `[0.000, +0.056]` | `1.000` | `1.000` |
| Cost (USD/exec.) | `C2 - C0` | `+$0.032` | `[+$0.017, +$0.051]` | `0.00012` | `0.00014` |
| Cost (USD/exec.) | `C1 - C0` | `+$0.078` | `[+$0.056, +$0.099]` | `0.000046` | `0.00014` |
| Cost (USD/exec.) | `C2 - C1` | `-$0.045` | `[-$0.062, -$0.029]` | `0.000053` | `0.00014` |

All `15` non-`1.0` executions out of `162` fell into three categories: (1) `9` executions on `T04` (`3` per arm), where second-spatial-derivative noise interrupted the `5 ms` contiguous `z < -3.0` run in the oracle (`earliest_onset_ms = NaN`), scoring `0.50` symmetrically across all arms (`-0.0278` per-arm mean shift, `0.000` contrast bias; excluding `T04` leaves `C0 = 0.902`, `C1 = 0.980`, `C2 = 1.000`, `p_holm = 1.000`); (2) `3` executions on `T09` in `C0` using ad-hoc cluster thresholding (`p ≈ 0.51–0.52` vs. `0` clusters, `p = 1.0` in `C1`/`C2`); and (3) `3` working-directory write errors (`C0 T14` ×2, `C1 T06` ×1, `C2` ×0).

## S3. Experiment 2: Multi-Family Challenge Benchmark (`12` Tasks, `216` Executions)

Experiment 2 evaluated `12` multistage tasks (`CH01`–`CH12`, `R = 2` repetitions per model/arm, `216` executions, `claude-sonnet-5-5` and `claude-haiku-5-5` via `claude` CLI, `gemini-4-carbon-medium` via `agy` CLI, max `16` turns, `300 s` cap, `$2`/execution and `$150` aggregate Anthropic cap, `$7.00` actual Anthropic spend, `0` isolation violations). The task (`n = 12`) is the inferential unit; exact $2^{12} = 4,096$ paired sign-flips and Holm–Bonferroni corrections are reported below.

### S3.1 Multistage Task Catalog
- **Stratum 1 (Real data & population, `CH01`–`CH03`):** DANDI 000253 curation + Wilcoxon BH-FDR + orientation selectivity (`CH01`); multi-session pseudoreplication trap (`CH02`); leakage-free population decoding with distractor features and shuffled null (`CH03`).
- **Stratum 2 (Noisy/adversarial laminar & spatial, `CH04`–`CH06`):** 32-channel probe with `3` bad channels + CSD onset + gain-invariant crossover (`CH04`); adversarial single-band depth gradient control (`CH05`); unequally sampled 5-unit RF cohort with missing cells and BH-FDR (`CH06`).
- **Stratum 3 (Spectral, connectivity & cross-modal, `CH07`–`CH09`):** Artifact trial rejection + `50 Hz` notch + log-last dB power (`CH07`); drifting two-area connectivity + time-reversal directionality (`CH08`); spike–LFP unbiased PPC vs. rate-inflated PLV (`CH09`).
- **Stratum 4 (Integrity, neutral & reproducibility, `CH10`–`CH12`):** Corrupted NWB audit + partial refusal (`CH10`); neutral MNE multitaper/Welch parity + HC3 OLS (`CH11`); deterministic dual clean-directory re-execution + SHA-256 provenance (`CH12`, `18/18` passed across all models and arms).

### S3.2 Exact $2^{12}$ Accuracy Contrasts and Model-Conditioned Telemetry

Pooled accuracy (`C0 = 0.823`, `C1 = 0.832`, `C2 = 0.822`; `C2 - C0 = -0.1 pp`, `95% CI [-6.6, +7.4] pp`, `p_exact = 1.000`, `p_holm = 1.000`; `C1 - C0 = +0.9 pp`, `p_holm = 1.000`; `C2 - C1 = -1.0 pp`, `p_holm = 1.000`) established neither superiority nor equivalence.

| Model | Contrast | Mean Diff | 95% Bootstrap CI | Exact `p` | `p_holm` |
|---|---|---:|---:|---:|---:|
| `claude-sonnet-5-5` (Acc.) | `C2 - C0` | `+0.031` | `[0.000, +0.083]` | `0.500` | `1.000` |
| `claude-haiku-5-5` (Acc.) | `C2 - C0` | `+0.010` | `[-0.031, +0.063]` | `1.000` | `1.000` |
| `gemini-4-carbon-medium` (Acc.) | `C2 - C0` | `-0.045` | `[-0.247, +0.194]` | `0.750` | `1.000` |
| `claude-sonnet-5-5` (Cost/exec.) | `C2 - C1` | `-$0.0275` | `[-$0.0454, -$0.0103]` | `0.0107` | `0.0107` |
| `claude-haiku-5-5` (Cost/exec.) | `C2 - C1` | `+$0.0023` | `[+$0.0011, +$0.0039]` | `0.0020` | `0.0039` |

### S3.3 Separated Gemini Estimands and Cross-Family Confounds

Because `gemini-4-carbon-medium` (`agy` CLI) experienced `29.2%–41.7%` timeouts under the `300 s` cap, the table below separates its three estimands. Conditional-on-completion accuracy is exploratory, subject to selection bias (only `7–10` of `12` tasks completed without timeout), and does not replace the primary unconditional endpoint. Cross-family comparisons potentially confound model capability with execution harness (`claude` CLI vs. `agy` CLI), inference configuration, and timeout sensitivity, and USD cost was not metered for `agy` CLI (reported as total tokens: `6.51M`, `17.40M`, and `15.90M` across `C0`/`C1`/`C2`). Descriptive resource patterns motivate a hypothesis of model-conditioned intervention utility without establishing a statistically significant model-by-intervention interaction.

| Estimand (`gemini-4-carbon-medium`) | `C0` | `C1` | `C2` |
|---|---|---|---|
| Unconditional accuracy (primary, `n = 12` tasks) | `0.670` | `0.667` | `0.625` |
| JSON completion probability (`24` executions) | `17/24` (`70.8%`) | `16/24` (`66.7%`) | `15/24` (`62.5%`) |
| Wall-clock timeouts (`300 s` cap) | `7/24` (`29.2%`) | `10/24` (`41.7%`)* | `9/24` (`37.5%`) |
| Non-timeout executions | `17/24` (`70.8%`) | `14/24` (`58.3%`) | `15/24` (`62.5%`) |
| Cond. on JSON completion (exploratory, trial mean) | `0.946` (`10/12` tasks) | `1.000` (`8/12` tasks) | `1.000` (`8/12` tasks) |
| Cond. on non-timeout (exploratory, trial mean) | `0.946` (`10/12` tasks) | `1.000` (`7/12` tasks) | `1.000` (`8/12` tasks) |

*\*In `C1`, `2` trials wrote JSON before hitting the `300 s` timeout.*

## S4. Validated Primitives and Preserved Failure Boundaries

JNWB `0.3.0` ships `115` mutation-verified primitives, `46` declarative contracts, and `46` typed scientific invariants, while documenting estimator limits: `vFLIP2` shifts crossover under non-uniform channel gain, `evoked_csd_sink` returns `NaN` onset when noise interrupts the contiguous `z`-threshold run or no contact exceeds threshold, and relative spectral composition must not be conflated with absolute band power.
