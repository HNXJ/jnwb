# Objective 4 — Confirmatory Agentic Benchmark Results & Diagnostic Audit

- **Model:** `claude-sonnet-5-5` (resolved from `sonnet`, pinned across all 162 trials)
- **Design:** `18` tasks × `3` arms (`C0`, `C1`, `C2`) × `3` repetitions = `162` randomized, checkpointed trials (`0` isolation violations, `total_cost_usd = $11.50`, `budget_ceiling_usd = $200.00`, `budget_exhausted = false`)

## 1. Pre-Registered Confirmatory Findings

| Metric | `C0` (Standard NWB/SciPy/MNE) | `C1` (`jnwb==0.3.0` API + docs) | `C2` (`jnwb==0.3.0` + 14 skills) |
|---|---|---|---|
| Overall task-clustered accuracy (`n=18`) | `0.880` | `0.954` | `0.972` |
| `A_single_op` (`n=6`) | `0.917` | `0.861` | `0.917` |
| `B_composite` (`n=5`) | `0.800` | `1.000` | `1.000` |
| `C_refusal_null` (`n=4`) | `0.833` | `1.000` | `1.000` |
| `D_neutral` (`n=3`) | `1.000` | `1.000` | `1.000` |
| JSON artifact completion (`n=54` trials) | `96.3%` (`52/54`) | `98.1%` (`53/54`) | `100.0%` (`54/54`) |
| Mean cost / trial (USD) | `$0.034` | `$0.112` | `$0.067` |
| Mean wall-clock time / trial (s) | `10.84` | `14.08` | `12.61` |
| Mean turns / trial | `3.26` | `5.13` | `4.78` |
| Mean tool calls / trial | `2.26` | `4.13` | `3.78` |
| Total tokens (incl. cache) | `3,615,102` | `9,535,396` | `6,655,771` |

- **Primary accuracy contrasts (task-clustered paired sign-flip permutation, `10,000` flips, Holm–Bonferroni):**
  - `C2 - C0 = +0.093` (`95% CI [0.000, +0.222]`, `p_raw = 0.488`, `p_holm = 1.000`)
  - `C1 - C0 = +0.074` (`95% CI [-0.037, +0.222]`, `p_raw = 0.488`, `p_holm = 1.000`)
  - `C2 - C1 = +0.019` (`95% CI [0.000, +0.056]`, `p_raw = 1.000`, `p_holm = 1.000`)
  - **Interpretation:** At `n = 18` tasks with `claude-sonnet-5-5`, overall accuracy differences are **not statistically significant** due to ceiling or tied performance across `15/18` tasks.

## 2. Secondary Efficiency Contrasts & Post-Hoc Diagnostic Audit

- **Cost trade-off (Holm–Bonferroni adjusted):** `C1` was `+$0.078/trial` more expensive than `C0` (`p_holm = 0.0003`) due to searching `api.md`. Adding domain skill specifications (`C2`) reduced per-trial cost by `-$0.045/trial` (`-40.4%` vs `C1`, `95% CI [-$0.062, -$0.029]`, `p_holm = 0.0003`) while remaining `+$0.032/trial` above `C0` (`p_holm = 0.0003`).
- **Breakdown of all `15/162` non-1.0 trials:**
  1. `T04` onset oracle `NaN` (`9` trials; `3` per arm): `evoked_csd_sink` returned `earliest_onset_ms = NaN` in `oracles.json` (`sink_channel = 12` was recovered by all `9` trials, scoring `0.50` each).
  2. `T09` `C0` cluster-threshold mismatch (`3` trials; `C0` only): `C0` used an ad-hoc threshold that found `1` non-significant cluster (`p ≈ 0.51–0.52`), whereas `C1` and `C2` matched `jnwb.statistics.cluster_permutation_test` (`0` clusters, `p = 1.0`).
  3. Execution path failures (`3` trials; `C0 T14` ×2, `C1 T06` ×1, `C2` ×0): `cd /tmp` inside Bash caused scripts to write `result.json` to `/tmp` rather than the required `trial_dir/result.json` path.
