# Reproducibility (`p5.1`)

## 1. Executable Worked Example (`jnwb==0.3.0`)
```bash
python artifacts/manuscript/scripts/verify_p5_code_example.py
```
Expected verified output on `examples/data/dandi000253_excerpt.nwb`:
- `good_units=246 fdr_modulated=76 top_unit=249`
- `top_cluster_p=0.000999`
- `fs_lfp_hz=1249.9987 pitch_um=80.0 jensen_diff_db=+0.505021`
- `csd_contact=2 z=7.9923 onset_ms=68.4685`

## 2. Publication Figures (`figures/p5_1/`)
```bash
python artifacts/manuscript/scripts/build_p5_1_figures.py
```
Generates `fig1_architecture.{pdf,png}`, `fig2_dandi_workflow.{pdf,png}`, `fig3_rf_connectivity.{pdf,png}`, `fig4_vflip_gi_identifiability.{pdf,png}`, `fig5_agent_benchmarks.{pdf,png}`, and `figS1_vflip_nulls_and_exp2_grid.{pdf,png}` directly from `jnwb==0.3.0` and the frozen JSON results in `artifacts/manuscript/results/`.

## 3. Manuscript & Supplement Compilation
Compile `artifacts/manuscript/main.tex` and `artifacts/manuscript/supplement.tex` using `pdflatex` + `bibtex` (two `pdflatex` passes after `bibtex`).
