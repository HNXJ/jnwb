# JNWB: A Python Toolbox for Reproducible and Agent-Assisted Electrophysiological Analysis

- **Author:** HN (`#001`; Stage 13 authorship hold preserved; software baseline `jnwb==0.3.0`, tag `v0.3.0`, commit `9a9e2833`, DOI `10.5281/zenodo.22949846`)
- **Revision:** `p5.2` (referee closure + coauthor polish + Tier 2 sensitivity checks)
- **Primary PDF:** `artifacts/manuscript/main.pdf`
- **Supplementary PDF:** `artifacts/manuscript/supplement.pdf`
- **Executable Companion Notebook:** `artifacts/manuscript/notebooks/jnwb_paper_dandi000253.ipynb`
- **Verified Code & Sensitivity Scripts:** `artifacts/manuscript/scripts/verify_p5_code_example.py`, `artifacts/manuscript/scripts/run_p5_2_sensitivity_checks.py`
- **Resolution Matrix:** `artifacts/manuscript/p5_1_resolution_matrix.md`
- **Figures (`figures/p5_1/`):**
  1. `fig1_architecture.{pdf,png}` — Workflow architecture & 5-layer contract boundaries (3 operational tiers)
  2. `fig2_dandi_workflow.{pdf,png}` — DANDI 000253 workflow, period-4 confound controls, $D_{\mathrm{arith}}$ vs.\ $D_{\mathrm{geom}}$ estimand sensitivity (`+0.505 dB`), and smoothing-dependent CSD localization
  3. `fig3_rf_connectivity.{pdf,png}` — Exact `rf1` 2D RF fit (`R² = 0.994, p = 0.0033`) + `rf_null` (`p = 0.807`), detrended wPLI (`0.759`), and directed Granger causality
  4. `fig4_vflip_gi_identifiability.{pdf,png}` — CLR maximal invariant ($H$), target discrepancy vs.\ finite-sample error, and exact-enumeration 126-multiset bootstrap 95% percentile intervals
  5. `fig5_agent_benchmarks.{pdf,png}` — Randomized Exp. 1 (`162` trials) and Exp. 2 (`216` trials) conformity, dual-LLM blinded adjudicated correctness, cost (`exact p_Holm = 0.00014`), latency, and `300 s` timeout rates
  6. `figS1_vflip_nulls_and_exp2_grid.{pdf,png}` — Supplement Fig S1: 5-estimator × 6-regime null FPRs and 12×9 Exp. 2 task-by-model conformity matrix
