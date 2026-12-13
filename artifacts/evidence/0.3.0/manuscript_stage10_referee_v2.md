# Stage 10 Independent Scientific Referee Re-Audit (v2)

- **Date:** 2026-12-13
- **Referee:** Independent non-writer `research` subagent (`75ea85f0-385a-4783-ac08-74bcbd7ed0e3`)
- **Targets:** `artifacts/manuscript/main.tex`, `artifacts/manuscript/main.md`, `artifacts/manuscript/07_challenge_results.md`, and primary JSON receipts (`confirmatory_audit.json`, `agentic_benchmark_analysis.json`, `challenge_benchmark_results.json`, `challenge_benchmark_analysis.json`)
- **Verdict:** **`ACCEPT`** (`0 [BLOCKER]`, `0 [MAJOR]`, `0 [MINOR]`)

## Verified Criteria

1. **Numerical parity:** All reported Experiment 1 and Experiment 2 counts, accuracy means, exact $2^{18}$ and $2^{12}$ sign-flip p-values, Holm–Bonferroni adjustments, bootstrap CIs, timeouts, costs, token totals, and `CH12` reproducibility counts (`18/18`) match the primary JSON receipts verbatim.
2. **Strict separation:** Experiment 1 (`162` trials, `18` tasks) and Experiment 2 (`216` trials, `12` tasks) are reported as two distinct pre-registered studies with separate tables and figures and zero trial pooling.
3. **Frozen protocol integrity:** All 8 SHA-256 digests (`4` in `scripts/benchmark/`, `4` in `scripts/challenge/`) remain identical to their pre-registration records.
4. **Honest reporting & hygiene:** Null accuracy contrasts (`p_holm = 1.000`), Haiku `C2` cost overhead (`p_holm = 0.0039`), and Gemini `300 s` timeout increases are reported transparently; zero internal harness vocabulary; zero `B1`/`B2` firewall leaks; author placeholder preserved as `HN` (`#001`).
