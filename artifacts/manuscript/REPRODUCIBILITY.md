# Reproducibility Guide

**Manuscript:** *JNWB: Enabling Agentic Analysis of Neurodata Without Borders*  
**Publication package version:** `p1.0` (subsequent revisions increment `p1.1`, `p1.2`, ... until full freeze for submission)  
**Pinned software release:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`)  
**Frozen manuscript content baseline:** `55286ff49279b8c585c43b99e0d6ec533d0cd369`  
**Reference environment:** Python 3.14.4 (`x86_64` Linux) with `jnwb==0.3.0`, `pynwb`, `mne>=1.8`, `numpy`, `scipy`, `statsmodels`, `scikit-learn`, `matplotlib`, `pdflatex`, and `bibtex`.

---

## 1. Frozen Protocol Digests (SHA-256)

All eight benchmark protocol files were frozen before LLM execution and remain unchanged (`frozen_sha256_verified: true`):

| Study | File | SHA-256 |
|---|---|---|
| Exp. 1 | `artifacts/manuscript/scripts/benchmark/tasks.json` | `7519a667806f930187bb54cb8f7f2bf4f1049ba5cdb5367cd672e2dd568588ee` |
| Exp. 1 | `artifacts/manuscript/scripts/benchmark/generate_benchmark_data.py` | `86aa67f1aaa98ffc874614de8367d18eb7626deacf1ff73bdb8f16dda8bdc5cf` |
| Exp. 1 | `artifacts/manuscript/scripts/benchmark/scorer.py` | `5bbc358076ce008399e7cedd1d207b0f552f48713e75415ab056b40a2baf0450` |
| Exp. 1 | `artifacts/manuscript/scripts/benchmark/run_benchmark.py` | `68f6ef1b6616c7887bac64c733729ee1f8a4288afc0bcc3ce88b91002ffd36fd` |
| Exp. 2 | `artifacts/manuscript/scripts/challenge/challenge_tasks.json` | `153d36e9e40823f757575dd1b120300250add2cefb7867276f93548cb4941128` |
| Exp. 2 | `artifacts/manuscript/scripts/challenge/generate_challenge_data.py` | `a0f9a970011c96c77e7eab81c3ee58a9ad31e8568498fadbbf625a2d998d52ed` |
| Exp. 2 | `artifacts/manuscript/scripts/challenge/challenge_scorer.py` | `10b8a0f487bc5541566d04bafcdf69561c0e9dd9fbedc3696d5840d74fd08d82` |
| Exp. 2 | `artifacts/manuscript/scripts/challenge/run_challenge.py` | `55c833f9e1c10a32b6f6a60c4576c5c6c9164b0fb57fe10c71ff9c6872c50b55` |

Verify offline:
```bash
sha256sum \
  artifacts/manuscript/scripts/benchmark/tasks.json \
  artifacts/manuscript/scripts/benchmark/generate_benchmark_data.py \
  artifacts/manuscript/scripts/benchmark/scorer.py \
  artifacts/manuscript/scripts/benchmark/run_benchmark.py \
  artifacts/manuscript/scripts/challenge/challenge_tasks.json \
  artifacts/manuscript/scripts/challenge/generate_challenge_data.py \
  artifacts/manuscript/scripts/challenge/challenge_scorer.py \
  artifacts/manuscript/scripts/challenge/run_challenge.py
```

---

## 2. Figure Provenance and Visual Verification

All six figures were visually inspected in rendered PNG form before assembly:

| Figure | Files (`.pdf` / `.png`) | Generating Script | Data / Receipt Source | Visual Inspection Note |
|---|---|---|---|---|
| **Fig. 1 (`WE1`)** | `figures/we1_dandi_spiking.*` | `scripts/run_worked_examples.py` | `examples/data/dandi000253_excerpt.nwb`, `results/worked_examples_summary.json` | Clean axes, units, raster, and SEM ribbon; no clipping or overlap. |
| **Fig. 2 (`WE2`)** | `figures/we2_laminar_vflip_gi.*` | `scripts/run_worked_examples.py` | Seeded synthetic (`rng=7`), `results/worked_examples_summary.json` | Clear CSD sink, gain-invariant crossover overlay, and `None` null bar. |
| **Fig. 3 (`WE3`)** | `figures/we3_rf_mne_interop.*` | `scripts/run_worked_examples.py` | Seeded synthetic RF + MNE `RawArray`, `results/worked_examples_summary.json` | Colorbars, fit crosses, and `20.0 Hz` MNE PSD peak legible without overlap. |
| **Fig. 4 (`WE4`)** | `figures/we4_connectivity_nulls.*` | `scripts/run_worked_examples.py` | Seeded AR(1) lag-2 + common noise, `results/worked_examples_summary.json` | Clear wPLI curve and `0.416` vs `0.000` Granger bars. |
| **Fig. 5 (`Exp 1`)** | `figures/fig5_agentic_benchmark.*` | `scripts/plot_benchmark_results.py` | `results/agentic_benchmark_analysis.json`, `results/confirmatory_audit.json` | Clean top horizontal legend and wrapped x-axis labels; zero overlap or clipping. |
| **Fig. 6 (`Exp 2`)** | `figures/fig6_challenge_benchmark.*` | `scripts/plot_challenge_results.py` | `results/challenge_benchmark_analysis.json` | Clean top legends above bars and `300 s` cap line; heatmap and colorbar clear. |

---

## 3. Offline Deterministic Reproduction (Zero LLM Cost)

All quantitative tables, worked examples, statistical audits, figures, and PDFs reproduce offline from committed scripts, receipts, and `examples/data/dandi000253_excerpt.nwb` (public DANDI 000253 excerpt):

```bash
# 1. Verify toolbox inventory & worked examples
python artifacts/manuscript/scripts/inventory_030.py
python artifacts/manuscript/scripts/run_worked_examples.py

# 2. Verify Experiment 1 exact 2^18 sign-flips, Holm correction, and T04 audit
python artifacts/manuscript/scripts/audit_confirmatory_benchmark.py

# 3. Verify Experiment 2 3-estimand Gemini diagnostics & unrounded resource deltas
python artifacts/manuscript/scripts/exploratory_exp2_diagnostics.py

# 4. Regenerate Figures 5 and 6 from frozen JSON results
python artifacts/manuscript/scripts/plot_benchmark_results.py
python artifacts/manuscript/scripts/plot_challenge_results.py

# 5. Compile manuscript and supplement PDFs
pdflatex main.tex && bibtex main && pdflatex main.tex && pdflatex main.tex
pdflatex supplement.tex && pdflatex supplement.tex
```

Live LLM re-execution (`scripts/benchmark/phase2_orchestrator.py` and `scripts/challenge/challenge_orchestrator.py`) is distinct from offline verification: it requires live `claude` and `agy` CLI access and incurs API token/USD cost.
