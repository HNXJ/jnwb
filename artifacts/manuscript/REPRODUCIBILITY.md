# Reproducibility Guide (`p4.0`)

**Manuscript:** *JNWB: Enabling Agentic Analysis of Neurodata Without Borders*  
**Publication package version:** `p4.0` (preserves `p1.0`, `p2.0`, and `p3.0` in `archive/`)  
**Pinned software release:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`, PyPI `jnwb==0.3.0`)  

## Offline Deterministic Reproduction (Zero LLM Cost)

```bash
python artifacts/manuscript/scripts/run_public_nwb_workflow.py
python artifacts/manuscript/scripts/audit_public_nwb_workflow_p3.py
python artifacts/manuscript/scripts/audit_dandi_confound_p4.py
python artifacts/manuscript/scripts/investigate_vflip_gi_p3.py
python artifacts/manuscript/scripts/vflip_gi_identifiability_p4.py
python artifacts/manuscript/scripts/prepare_blinded_adjudication.py
python artifacts/manuscript/scripts/score_blinded_adjudication.py
python artifacts/manuscript/scripts/qualify_blinded_adjudication_p4.py
python artifacts/manuscript/scripts/build_p4_figures.py
pdflatex main.tex && bibtex main && pdflatex main.tex && pdflatex main.tex
pdflatex supplement.tex && pdflatex supplement.tex
```
