# JNWB: A Python Toolbox for Reproducible and Agent-Assisted Electrophysiological Analysis

- **Author:** HN (`#001`; Stage 13 authorship hold preserved; software baseline `jnwb==0.3.0`, tag `v0.3.0`, commit `9a9e2833`)
- **Revision:** `p5.1` (targeted scientific referee correction over `p5.0@39501e0f`, resolving M1–M7 and S1–S10)
- **Primary PDF:** `artifacts/manuscript/main.pdf`
- **Supplementary PDF:** `artifacts/manuscript/supplement.pdf`
- **Verified Executable Example:** `artifacts/manuscript/scripts/verify_p5_code_example.py`
- **Resolution Matrix:** `artifacts/manuscript/p5_1_resolution_matrix.md`
- **Figures (`figures/p5_1/`):**
  1. `fig1_architecture.{pdf,png}` — Workflow architecture & 5-layer contract boundaries (3 tiers)
  2. `fig2_dandi_workflow.{pdf,png}` — DANDI 000253 workflow, period-4 confound controls, $D_{\mathrm{arith}}$ vs.\ $D_{\mathrm{geom}}$ estimand sensitivity (`+0.505 dB`), and smoothing-dependent CSD localization
  3. `fig3_rf_connectivity.{pdf,png}` — Exact `rf1` 2D RF fit (`R² = 0.994, p = 0.0033`) + `rf_null` (`p = 0.807`), detrended wPLI (`0.759`), and directed Granger causality
  4. `fig4_vflip_gi_identifiability.{pdf,png}` — CLR maximal invariant ($H$), target discrepancy vs.\ finite-sample error, and exact-enumeration 126-multiset bootstrap 95% percentile intervals
  5. `fig5_agent_benchmarks.{pdf,png}` — Randomized Exp. 1 (`162` trials) and Exp. 2 (`216` trials) conformity, blinded adjudicated correctness, cost (`exact p_Holm = 0.00014`), latency, and `300 s` timeout rates
  6. `figS1_vflip_nulls_and_exp2_grid.{pdf,png}` — Supplement Fig S1: 5-lineage null FPRs and 12x9 Exp. 2 task-by-model conformity matrix
