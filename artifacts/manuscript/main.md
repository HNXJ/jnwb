# JNWB: A Python Toolbox for Reproducible and Agent-Assisted Electrophysiological Analysis

- **Author:** HN (`#001`; Stage 13 authorship hold preserved; software baseline `jnwb==0.3.0`, tag `v0.3.0`, commit `9a9e2833`)
- **Primary PDF:** `artifacts/manuscript/main.pdf`
- **Supplementary PDF:** `artifacts/manuscript/supplement.pdf`
- **Verified Executable Example:** `artifacts/manuscript/scripts/verify_p5_code_example.py`
- **Figures (`figures/p5/`):**
  1. `fig1_architecture.{pdf,png}` — `jnwb==0.3.0` architecture & contract enforcement model
  2. `fig2_dandi_workflow.{pdf,png}` — DANDI 000253 workflow, period-4 confound controls, log-last vs. mean-of-logs dB, and 80 um CSD sink
  3. `fig3_rf_connectivity.{pdf,png}` — 2D RF mapping (`rf1` `R² = 0.994, p = 0.0033`; separate uniform-rate negative control `rf_null p = 0.807`), detrended wPLI (`0.759`), and directed Granger causality
  4. `fig4_vflip_gi_identifiability.{pdf,png}` — `vFLIP-GI` gain-quotient equivalence witness (`32` contacts, crossover `z = 9`), estimand shift, and exact 126-multiset bootstrap undercoverage
  5. `fig5_agent_benchmarks.{pdf,png}` — Randomized Exp. 1 (`162` trials) and Exp. 2 (`216` trials) conformity, blinded adjudicated correctness, cost (`exact p_Holm = 0.00014`), latency, and `300 s` timeout rates
  6. `figS1_vflip_nulls_and_exp2_grid.{pdf,png}` — Supplement Fig S1: 5-lineage null FPRs and 12x9 Exp. 2 task-by-model conformity matrix
