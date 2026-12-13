# Reproducibility Guide (`p2.0`)

**Manuscript:** *JNWB: Enabling Agentic Analysis of Neurodata Without Borders*  
**Publication package version:** `p2.0` (successor to archived `p1.0` in `artifacts/manuscript/archive/p1.0/` and `/mnt/d/cowork/jnwb_publication_p1.0/`)  
**Pinned software release:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`, PyPI `jnwb==0.3.0`)  
**Reference environment:** Python 3.14.4 (`x86_64` Linux) with `jnwb==0.3.0`, `pynwb`, `mne>=1.8`, `numpy`, `scipy`, `statsmodels`, `scikit-learn`, `matplotlib`, `pdflatex`, and `bibtex`.

---

## 1. Public Data & Frozen Protocol Digests (SHA-256)

- **Public DANDI 000253 excerpt (`examples/data/dandi000253_excerpt.nwb`):** Built from DANDI `000253` v0.240503.0152 (`doi:10.48324/dandi.000253/0.240503.0152`, CC-BY-4.0) via `scripts/build_open_data_excerpt.py` from published assets:
  - `sub-649323_ses-1232959154_ogen.nwb` (`sha256: 60f71391702854963d95ccb164a1d1a8724d1a385f29667e6dd1d2aa6ac00db1`)
  - `sub-649323_ses-1232959154_probe-1_ecephys.nwb` (`sha256: 5727ccb88e6665b87cdacb8a0db0d1da0f9447268e832243d392cc104b934bd5`)
- **Eight frozen benchmark protocol files (`frozen_sha256_verified: true`):**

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

---

## 2. `p2.0` Figure Provenance (`artifacts/manuscript/figures/p2/`)

All 5 figures were visually inspected in rendered PNG form after final generation:

| Figure | Files | Generating Script | Data / Receipt Source |
|---|---|---|---|
| **Fig. 1** | `figures/p2/fig1_public_nwb_workflow.*` | `scripts/run_public_nwb_workflow.py` + `scripts/build_p2_figures.py` | `examples/data/dandi000253_excerpt.nwb`, `results/public_nwb_workflow.json` (balanced decoding acc. `0.980` vs. `0.508` null, `75:25` split) |
| **Fig. 2** | `figures/p2/fig2_vflip_gi_foundations.*` | `scripts/build_p2_figures.py` | `artifacts/benchmarks/calibration/vflip_gi_calibration_raw.json` |
| **Fig. 3** | `figures/p2/fig3_rf_connectivity_controls.*` | `scripts/run_worked_examples.py` + `scripts/build_p2_figures.py` | `results/worked_examples_summary.json` |
| **Fig. 4** | `figures/p2/fig4_exp1_confirmatory.*` | `scripts/build_p2_figures.py` | `results/agentic_benchmark_results.json`, `agentic_benchmark_analysis.json`, `benchmark_methodological_audit_p2.json` |
| **Fig. 5** | `figures/p2/fig5_exp2_challenge.*` | `scripts/build_p2_figures.py` | `results/challenge_benchmark_results.json`, `challenge_benchmark_analysis.json`, `exploratory_exp2_diagnostics.json`, `benchmark_methodological_audit_p2.json` |

---

## 3. Offline Deterministic Reproduction (Zero LLM Cost)

```bash
python artifacts/manuscript/scripts/run_public_nwb_workflow.py
python artifacts/manuscript/scripts/run_worked_examples.py
python artifacts/manuscript/scripts/audit_confirmatory_benchmark.py
python artifacts/manuscript/scripts/exploratory_exp2_diagnostics.py
python artifacts/manuscript/scripts/audit_benchmarks_p2.py
python artifacts/manuscript/scripts/build_p2_figures.py
pdflatex main.tex && bibtex main && pdflatex main.tex && pdflatex main.tex
pdflatex supplement.tex && pdflatex supplement.tex
```

Live LLM re-execution (`scripts/benchmark/phase2_orchestrator.py` and `scripts/challenge/challenge_orchestrator.py`) is separate from offline verification and incurs API cost.
