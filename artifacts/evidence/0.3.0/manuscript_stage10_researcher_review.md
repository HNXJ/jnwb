VERDICT: ACCEPT

# Stage 10 Researcher-Facing Audit: JNWB 0.3.0 Manuscript

**Scope:** `/mnt/e/repos/_jnwb_w1` (`artifacts/manuscript/main.tex`, `main.md`, `scripts/exploratory_exp2_diagnostics.py`, `results/exploratory_exp2_diagnostics.json`, `main.pdf`).  
**Fix verified:** `artifacts/manuscript/main.tex:37` and `artifacts/manuscript/main.md:27` now call `jnwb.unit_spike_times(nwbfile, unit_index=3)`, matching `jnwb/nwb_inspect.py:884` (`def unit_spike_times(path_or_nwb: NWBInput, unit_index: int = 0) -> np.ndarray:`). `artifacts/manuscript/main.pdf` (`475K`) is rebuilt.

---

## 1. Researcher-Facing Requirements (8/8 PASS)

| Req | Status | Evidence (`path:line`) |
|---|---|---|
| **(a) 4 contributions + calibrated positioning** | PASS | `main.tex:17,23-29`, `main.md:8,14-18`: "verified neuroscience computational substrate with experimentally characterized agent-facing capabilities"; 4 enumerated contributions (toolbox, reproducible workflows, agent-oriented interfaces, controlled evaluation); no universal accuracy gain claimed. |
| **(b) Exact statistical wording** | PASS | `main.tex:17,140,142,180`, `main.md:8,56,58,67`: "established neither superiority nor equivalence" for Exp 2 pooled accuracy (`C2 - C0 = -0.1 pp`, `95% CI [-6.6, +7.4] pp`, `p_holm = 1.000`); "motivate a hypothesis of model-conditioned intervention utility, without establishing a statistically significant model-by-intervention interaction". |
| **(c) Researcher value & snippet signatures (Secs. 2–4)** | PASS | `main.tex:32-42,65-103`, `main.md:22-44`: scientific questions, physical units, and null controls lead cleanly. All 6 snippet signatures verified against `jnwb/`: `inspect(path_or_nwb)` (`nwb_inspect.py:1615`), `unit_spike_times(path_or_nwb, unit_index)` (`nwb_inspect.py:884`), `raster_psth(st, onsets, win_ms, bin_ms, *, label)` (`viz.py:146`), `cluster_permutation_test(X, Y, *, paired, ..., rng, ...)` (`statistics/_cluster.py:433`), `evoked_csd_sink(erp, times_ms, *, pitch_um, ...)` (`laminar_curation.py:368`), `vflip_gi(psd, freqs_hz, *, contact_spacing_um, ...)` (`laminar/_vflip_gi.py:328`). |
| **(d) Distinct Exp 1 vs Exp 2 & reproducibility details** | PASS | `main.tex:106,109,140`, `main.md:48,52,56`: non-overlapping task distributions, must not be pooled; `C0`/`C1`/`C2` arms, JSON schema (`{ok, refused, needs_input}`), randomized order, isolated dirs (`0` violations), `claude` vs `agy` CLI, turn/timeout/budget caps (`12`/`240 s`/`$1`/`$200`; `16`/`300 s`/`$2`/`$150`). |
| **(e) Explicit unit of inference** | PASS | `main.tex:106,109,140`, `main.md:48,52,56`: explicitly states task—not individual execution—is the unit of inference (`n = 18` rather than `162`; `n = 12` across `216` executions). |
| **(f) 3 separated Gemini estimands + confounds** | PASS | `main.tex:144-149`, `main.md:60-63`: (1) unconditional primary (`0.670, 0.667, 0.625`, `p_holm = 1.000`), (2) completion (`70.8%, 66.7%, 62.5%`) & timeouts (`29.2%, 41.7%, 37.5%`, noting `2` trials with JSON before timeout leaving `14/24` non-timeout), (3) descriptive conditional accuracy (`0.946, 1.000, 1.000`) flagged for selection bias; explicit model/harness (`claude` vs `agy`)/config/timeout confound statement. |
| **(g) Comparable USD cost restricted to Anthropic** | PASS | `main.tex:17,142,163,169`, `main.md:8,58`: USD cost restricted to Anthropic (`-21.4%` Sonnet, `+42.4%` Haiku from unrounded telemetry); Gemini USD cost unmeasured (`6.51M`, `17.40M`, `15.90M` total tokens only). |
| **(h) Negative results & caveats preserved** | PASS | `main.tex:68-69,89,109,147`, `main.md:37-38,44,52,62`: WE1 null (`p = 1.0`), `vFLIP2` gain sensitivity, CSD `NaN` onset caveat, `T04` `NaN` onset audit (`9` trials, `-0.0278` shift, `0.000` contrast bias), `T09` `C0` failures (`3`), and Gemini timeouts preserved visibly. |

---

## 2. Numerical Reconciliation

All reported numbers in `main.tex` and `main.md` reconcile with the six JSON receipts:
- **`inventory_030.json`:** `117` modules (`n_py_files`), `42` submodules (`n_top_level_submodules`), `260` exports (`n_public_exports`), `46` contracts (`n_declarations`), `46` invariants (`n_typed_facts`), `115` mutation-verified primitives (`n_frozen_validated`), `14` skills (`n_shipped_skills`).
- **`worked_examples_summary.json`:** WE1 (`297` units, `125` trials, unit `3`, `9,038` spikes, `71.52` Hz, `78.80` Hz, `0` clusters, `p = 1.0`), WE2 (sink ch `12`, `75.0` ms, `vflip2` `11 -> 13`, `vflip_gi` `13 -> 13`, `vflip_gi_null_accepted = false`), WE3 (`(1.56, -1.02)` deg, `R^2 = 0.994`, `p = 0.0033`, `(2.15, -0.49)` deg, overlap `0.959`, null `p = 0.807`, MNE `20.0` Hz), WE4 (`wpli` mean `0.759`, peak `0.939` at `29.30` Hz, Granger `0.416` nats `p_FDR = 0.0198` vs `0.00018` nats `p_FDR = 0.1188`).
- **`agentic_benchmark_analysis.json` & `confirmatory_audit.json` (Exp 1):** `$11.50` (`11.5020684`), `0` isolation violations; accuracy `0.880 / 0.954 / 0.972`; exact contrasts `C2 - C0 = +0.093` `[0.000, +0.222]` `p_exact = 0.500` `p_holm = 1.000`, `C1 - C0 = +0.074` `p_exact = 0.500` `p_holm = 1.000`, `C2 - C1 = +0.019` `p_exact = 1.000` `p_holm = 1.000`; strata `B_composite` (`0.800 / 1.000 / 1.000`), `C_refusal_null` (`0.833 / 1.000 / 1.000`), `D_neutral` (`1.000`); `15` failures (`9` `T04`, `3` `T09`, `3` missing JSON); cost `$0.034 / $0.112 / $0.067` (`-40.4278%` -> `40.4%`, `exact_p_value = 5.34e-5` -> `0.000053`, `exact_p_holm = 0.000137` -> `0.00014`); time `10.84 / 14.08 / 12.61` s; tool calls `2.26 / 4.13 / 3.78`; tokens `3,615,102 / 9,535,396 / 6,655,771`.
- **`challenge_benchmark_analysis.json` & `exploratory_exp2_diagnostics.json` (Exp 2):** `$7.00` (`7.00274016`), `0` isolation violations; pooled `0.823 / 0.832 / 0.822` (`C2 - C0 = -0.001157` -> `-0.1 pp`, `95% CI [-6.6, +7.4] pp`, `p_holm = 1.000`); Sonnet `0.889 / 0.910 / 0.920`, `$1.08 / $3.08 / $2.42` (`-21.4348%` -> `-21.4%`, `p_holm = 0.01074` -> `0.0107`), `16.0 / 23.0 / 20.1` s (`-12.3623%` -> `-12.4%`); Haiku `0.910 / 0.920 / 0.920`, `$0.11 / $0.13 / $0.19` (`$0.188 vs $0.132`, `+42.3740%` -> `+42.4%`, `p_holm = 0.003906` -> `0.0039`), turns `7.42 vs 5.67`, `20.7 / 18.8 / 27.5` s (`+46.4245%` -> `+46.4%`), tokens `+40.5609%` -> `+40.6%`; Gemini unconditional `0.670 / 0.667 / 0.625`, completion `70.8 / 66.7 / 62.5%`, timeouts `7 / 10 / 9` (`29.2 / 41.7 / 37.5%`), conditional `trial_mean_accuracy` `0.946 / 1.000 / 1.000`, `203.6 / 242.8 / 251.8` s, tokens `6.51M / 17.40M / 15.90M`; pooled completion `90.3 / 88.9 / 87.5%`; `CH12` `18/18` (`100%`).

---

## 3. Firewall, Jargon, Author Placeholder, & Frozen Integrity

- **B1/B2 empirical firewall & internal jargon:** 0 hits in `main.tex` and `main.md` (no Omission data/findings, no internal harness/process terms).
- **Author placeholder:** `HN` (`#001`) preserved in `main.tex:10` and `main.md:3`, pinned to `jnwb==0.3.0` (`9a9e2833`).
- **Frozen protocol SHA-256 & raw JSONs:** `git diff 2c7126c1 -- artifacts/manuscript/results/agentic_benchmark_results.json artifacts/manuscript/results/challenge_benchmark_results.json artifacts/manuscript/scripts/benchmark/ artifacts/manuscript/scripts/challenge/` returned empty (`DIFF_EMPTY_OK`). All 8 frozen protocol SHA-256 digests (`tasks.json`, `generate_benchmark_data.py`, `scorer.py`, `run_benchmark.py`, `challenge_tasks.json`, `generate_challenge_data.py`, `challenge_scorer.py`, `run_challenge.py`) verified `match=True` against `challenge_benchmark_analysis.json` and `exploratory_exp2_diagnostics.json`.
