# Reproducibility Guide (`p4.1`)

**Manuscript:** *JNWB: Enabling Agentic Analysis of Neurodata Without Borders*  
**Publication package version:** `p4.1` (preserves `p1.0`–`p4.0` in `archive/`)  
**Pinned software release:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`, PyPI `jnwb==0.3.0`)  

## Offline Deterministic Reproduction (Zero LLM Cost)

Run from the repository root:

```bash
python artifacts/manuscript/scripts/run_public_nwb_workflow.py
python artifacts/manuscript/scripts/audit_public_nwb_workflow_p3.py
python artifacts/manuscript/scripts/audit_dandi_p4_1.py
python artifacts/manuscript/scripts/investigate_vflip_gi_p3.py
python artifacts/manuscript/scripts/vflip_gi_identifiability_p4_1.py
python artifacts/manuscript/scripts/prepare_blinded_adjudication_p4_1.py
python artifacts/manuscript/scripts/score_adjudication_p4_1.py
python artifacts/manuscript/scripts/build_p4_1_figures.py
cd artifacts/manuscript
pdflatex main.tex && bibtex main && pdflatex main.tex && pdflatex main.tex
pdflatex supplement.tex && pdflatex supplement.tex
```

All `p4.1` scripts use repository-relative paths (`pathlib.Path(__file__).resolve().parents[3]`) and bundled data/oracles (`examples/data/dandi000253_excerpt.nwb`, `artifacts/manuscript/results/adjudication_p4_1/oracles_exp{1,2}.json`). Re-running `score_adjudication_p4_1.py` reproduces all dual-rater agreement ($\kappa = 0.563$), planted-control detection, and exploratory consensus statistics directly from the archived verdicts in `artifacts/manuscript/results/adjudication_p4_1/`.
