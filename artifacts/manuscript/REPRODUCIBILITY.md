# Reproducibility Guide (`p3.0`)

**Manuscript:** *JNWB: Enabling Agentic Analysis of Neurodata Without Borders*  
**Publication package version:** `p3.0` (preserves `p1.0` in `archive/p1.0/` and `p2.0` in `archive/p2.0/`)  
**Pinned software release:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`, PyPI `jnwb==0.3.0`)  
**Reference environment:** Python 3.14.4 (`x86_64` Linux) with `jnwb==0.3.0`, `pynwb`, `mne>=1.8`, `numpy`, `scipy`, `statsmodels`, `scikit-learn`, `matplotlib`, `pdflatex`, and `bibtex`.

---

## 1. Public Data & Frozen Protocol Digests (SHA-256)

- **Public DANDI 000253 excerpt (`examples/data/dandi000253_excerpt.nwb`):** `7,999,167` bytes, `sha256: 049518a12119162181ace32bc26ca66d800e2fa53748a9cfe0e95dc8d0230aac` (verified live against `dandi000253_excerpt.provenance.json`). Built from DANDI `000253` v0.240503.0152 (`doi:10.48324/dandi.000253/0.240503.0152`, CC-BY-4.0) from:
  - `sub-649323_ses-1232959154_ogen.nwb` (`sha256: 60f71391702854963d95ccb164a1d1a8724d1a385f29667e6dd1d2aa6ac00db1`)
  - `sub-649323_ses-1232959154_probe-1_ecephys.nwb` (`sha256: 5727ccb88e6665b87cdacb8a0db0d1da0f9447268e832243d392cc104b934bd5`)
- **Eight frozen benchmark protocol files (`frozen_sha256_verified: true`):** identical to `p2.0` (`tasks.json`, `generate_benchmark_data.py`, `scorer.py`, `run_benchmark.py`, `challenge_tasks.json`, `generate_challenge_data.py`, `challenge_scorer.py`, `run_challenge.py`).

---

## 2. `p3.0` Figure Provenance (`artifacts/manuscript/figures/p3/`)

| Figure | Files | Generating Script | Data / Receipt Source |
|---|---|---|---|
| **Fig. 1** | `figures/p3/fig1_public_nwb_workflow.*` | `run_public_nwb_workflow.py` + `audit_public_nwb_workflow_p3.py` + `build_p3_figures.py` | `dandi000253_excerpt.nwb`, `public_nwb_workflow.json`, `public_nwb_workflow_audit_p3.json` |
| **Fig. 2** | `figures/p3/fig2_vflip_gi_lineage_comparison.*` | `investigate_vflip_gi_p3.py` + `build_p3_figures.py` | `results/vflip_gi_investigation_p3.json` |
| **Fig. 3** | `figures/p3/fig3_rf_connectivity_controls.*` | `run_worked_examples.py` + `build_p3_figures.py` | `results/worked_examples_summary.json` |
| **Fig. 4** | `figures/p3/fig4_exp1_confirmatory_audit.*` | `score_blinded_adjudication.py` + `build_p3_figures.py` | `agentic_benchmark_results.json`, `blinded_adjudication_p3.json`, `benchmark_methodological_audit_p2.json` |
| **Fig. 5** | `figures/p3/fig5_exp2_challenge_audit.*` | `score_blinded_adjudication.py` + `build_p3_figures.py` | `challenge_benchmark_results.json`, `blinded_adjudication_p3.json`, `benchmark_methodological_audit_p2.json` |

---

## 3. Offline Deterministic Reproduction (Zero LLM Cost)

```bash
python artifacts/manuscript/scripts/run_public_nwb_workflow.py
python artifacts/manuscript/scripts/audit_public_nwb_workflow_p3.py
python artifacts/manuscript/scripts/investigate_vflip_gi_p3.py
python artifacts/manuscript/scripts/prepare_blinded_adjudication.py
python artifacts/manuscript/scripts/score_blinded_adjudication.py
python artifacts/manuscript/scripts/build_p3_figures.py
pdflatex main.tex && bibtex main && pdflatex main.tex && pdflatex main.tex
pdflatex supplement.tex && pdflatex supplement.tex
```
