# Experiment 2 — Multi-Family Challenge Benchmark Results (`07`)

- **Receipt:** `artifacts/manuscript/results/challenge_benchmark_results.json`, `artifacts/manuscript/results/challenge_benchmark_analysis.json`
- **Design:** `12` multistage tasks × `3` arms (`C0`, `C1`, `C2`) × `3` models (`claude-sonnet-5-5`, `claude-haiku-5-5`, `gemini-4-carbon-medium`) × `2` repetitions = `216` randomized, checkpointed trials (`$7.00` total Anthropic spend / `$150.00` cap, `0` isolation violations, all 8 frozen SHA-256 digests unchanged).

## 1. Per-Model & Pooled Accuracy, Reliability, and Resource Usage

| Model | Arm | Accuracy | JSON Completion | Timeouts (`300 s`) | Total Cost (`USD`) | Mean Time (`s`) | Mean Turns |
|---|---|---|---|---|---|---|---|
| `claude-sonnet-5-5` | `C0` | `0.889` | `100.0%` | `0/24` | `$1.08` | `15.98` | `3.54` |
| `claude-sonnet-5-5` | `C1` | `0.910` | `100.0%` | `0/24` | `$3.08` | `22.96` | `5.17` |
| `claude-sonnet-5-5` | `C2` | `0.920` | `100.0%` | `0/24` | `$2.42` | `20.12` | `6.21` |
| `claude-haiku-5-5` | `C0` | `0.910` | `100.0%` | `0/24` | `$0.11` | `20.68` | `4.58` |
| `claude-haiku-5-5` | `C1` | `0.920` | `100.0%` | `0/24` | `$0.13` | `18.76` | `5.67` |
| `claude-haiku-5-5` | `C2` | `0.920` | `100.0%` | `0/24` | `$0.19` | `27.48` | `7.42` |
| `gemini-4-carbon-medium` | `C0` | `0.670` | `70.8%` | `7/24` | `—` (`tokens`) | `203.55` | `0.71` |
| `gemini-4-carbon-medium` | `C1` | `0.667` | `66.7%` | `10/24` | `—` (`tokens`) | `242.78` | `0.58` |
| `gemini-4-carbon-medium` | `C2` | `0.625` | `62.5%` | `9/24` | `—` (`tokens`) | `251.81` | `0.62` |
| **Pooled (`n=12` tasks)** | **`C0 / C1 / C2`** | **`0.823 / 0.832 / 0.822`** | `90.3 / 88.9 / 87.5%` | `7 / 10 / 9` (`of 72`) | — | — | — |

- **Exact $2^{12} = 4{,}096$ paired sign-flip contrasts (`Holm–Bonferroni`):**
  - Pooled: `C2 - C0 = -0.001` (`95% CI [-0.066, +0.074]`, `p_exact = 1.000`, `p_holm = 1.000`); `C1 - C0 = +0.009` (`p_exact = 0.875`, `p_holm = 1.000`); `C2 - C1 = -0.010` (`p_exact = 0.750`, `p_holm = 1.000`).
  - Per-model accuracy contrasts were likewise non-significant (`claude-sonnet-5-5` `C2 - C0 = +0.031`, `p_exact = 0.500`, `p_holm = 1.000`; `claude-haiku-5-5` `+0.010`, `p_exact = 1.000`; `gemini-4-carbon-medium` `-0.045`, `p_exact = 0.750`, `p_holm = 1.000`).
- **Model-dependent efficiency & negative results:**
  - On `claude-sonnet-5-5`, `C2` reduced per-trial cost by `21.4%` vs `C1` (`-$0.0275/trial`, `p_holm = 0.0107`), while remaining above `C0` (`+$0.0559/trial`, `p_holm = 0.0078`).
  - On `claude-haiku-5-5`, `C2` increased turns (`7.42` vs `5.67`) and cost (`+$0.0023/trial` vs `C1`, `p_holm = 0.0039`).
  - On `gemini-4-carbon-medium`, adding `api.md` and `skills/` increased wall-clock latency (`242.8–251.8 s` vs `203.6 s`) and `300 s` timeouts (`9–10/24` vs `7/24`).
- **Reproducibility (`CH12`):** `18/18` (`100%`) passed dual clean-directory re-execution and SHA-256 provenance checks across all 3 models and all 3 arms. Non-timeout partial scores clustered on `CH01`, `CH04`, and `CH07` across all arms.
