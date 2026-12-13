# Experiment 1 — Independent Statistical & Oracle Audit (`05b`)

- **Script:** `artifacts/manuscript/scripts/audit_confirmatory_benchmark.py`
- **Receipt:** `artifacts/manuscript/results/confirmatory_audit.json`
- **Frozen Protocol Integrity:** All 4 Experiment 1 SHA-256 digests (`tasks.json`, `generate_benchmark_data.py`, `scorer.py`, `run_benchmark.py`) verified unchanged.

## 1. `T04` Undefined-Onset Oracle & Scoring Semantics

- **Root cause:** In `synth_laminar.nwb` (`seed=20261212`), `evoked_csd_sink` recovered `strongest_contact = 12` (`strongest_z = 5.10`), while single-sample temporal white noise (`SD = 2.5`) amplified by the second spatial derivative interrupted the required `5 ms` contiguous run below `z = -3.0` (`jnwb/laminar_curation.py:525-533`), yielding `earliest_onset_ms = NaN`.
- **Scoring symmetry:** `abs(x - NaN) <= 15.0` evaluated `False` identically across all `9/9` `T04` trials (`0.50` in every arm: `C0`, `C1`, `C2`), shifting each arm's overall mean by `-0.50 / 18 = -0.0278` with **`0.000` bias** on paired arm contrasts.
- **Post-hoc sensitivity excluding `T04` (`n = 17` tasks):** `C0 = 0.902`, `C1 = 0.980`, `C2 = 1.000`; exact $2^{17}$ paired sign-flip contrasts remain non-significant (`C2 - C0 = +0.098`, `p_exact = 0.500`, `p_holm = 1.000`).

## 2. Independent Verification of Task Weighting, Bootstrap CIs, Exact $2^{18}$ Sign-Flips, and Holm Correction

- **Weighting:** Primary means weight all `18` tasks equally (`1/18`: `C0 = 0.880`, `C1 = 0.954`, `C2 = 0.972`); stratum-equal sensitivity (`1/4` per stratum) gives `C0 = 0.888`, `C1 = 0.965`, `C2 = 0.979`.
- **Exact $2^{18} = 262,144$ enumeration & `statsmodels` Holm verification:**

| Metric & Contrast | Mean Diff | Reported MC `p` | Exact $2^{18}$ `p` | Independent 95% Bootstrap CI | `statsmodels` Holm (on MC) | Exact Holm |
|---|---|---|---|---|---|---|
| Accuracy `C2 - C0` | `+0.093` | `0.488` | `0.500` (`2` nonzero tasks) | `[0.000, +0.222]` | `1.000` | `1.000` |
| Accuracy `C1 - C0` | `+0.074` | `0.488` | `0.500` (`3` nonzero tasks) | `[-0.037, +0.222]` | `1.000` | `1.000` |
| Accuracy `C2 - C1` | `+0.019` | `1.000` | `1.000` (`1` nonzero task) | `[0.000, +0.056]` | `1.000` | `1.000` |
| Cost `C2 - C0` (`$`) | `+$0.032` | `0.00030` | `0.00012` | `[+$0.017, +$0.051]` | `0.00030` | `0.00014` |
| Cost `C1 - C0` (`$`) | `+$0.078` | `0.00010` | `0.000046` | `[+$0.056, +$0.099]` | `0.00030` | `0.00014` |
| Cost `C2 - C1` (`$`) | `-$0.045` | `0.00010` | `0.000053` | `[-$0.062, -$0.029]` | `0.00030` | `0.00014` |
