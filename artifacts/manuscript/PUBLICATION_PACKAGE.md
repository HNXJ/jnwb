# JNWB v0.3.0 Human-Facing Publication Package (`p1.0`)

**Title:** *JNWB: Enabling Agentic Analysis of Neurodata Without Borders*  
**Publication Package Version:** `p1.0` (subsequent revisions increment `p1.1`, `p1.2`, ... without cap until full freeze for submission)  
**Pinned Software Baseline:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`, `origin/main == refs/tags/v0.3.0`)  
**Frozen Manuscript Content Baseline:** `55286ff49279b8c585c43b99e0d6ec533d0cd369` (preserved untouched)  
**Human-Facing Review Location:** `/mnt/d/cowork/jnwb_publication_p1.0/`

---

## 1. Publication Deliverables

| Artifact | Path | Purpose |
|---|---|---|
| **Manuscript PDF** | `artifacts/manuscript/main.pdf` | 9-page compiled LaTeX manuscript (0 warnings, 0 overfull boxes) |
| **Manuscript Source** | `artifacts/manuscript/main.tex`, `main.md`, `references.bib` | Synchronized LaTeX, Markdown, and BibTeX sources |
| **Supplementary PDF** | `artifacts/manuscript/supplement.pdf` | Compiled Supplementary Information (`S1`–`S4`, 0 warnings, 0 overfull boxes) |
| **Supplementary Source** | `artifacts/manuscript/supplement.tex`, `supplement.md` | Full task catalogs, exact contrast tables, `T04` audit, separated Gemini estimands |
| **Figures 1–6** | `artifacts/manuscript/figures/we1..we4.*`, `fig5_*.*`, `fig6_*.*` | Rendered PDF/PNG figures for worked examples and Experiments 1–2 (clean layout, zero overlaps) |
| **Reproducibility Guide** | `artifacts/manuscript/REPRODUCIBILITY.md` | 8 frozen SHA-256 digests, figure provenance, offline reproduction commands |
| **Declarations** | `artifacts/manuscript/DECLARATIONS.md` | Authorship placeholder, code/data availability, transparency & AI disclosures |

---

## 2. Independent Verification & Collective-Learning Reconciliation

- **Stage 10 Manuscript Audit (`55286ff4`):** `artifacts/evidence/0.3.0/manuscript_stage10_researcher_review.md` (`VERDICT: ACCEPT`) alongside prior referee receipts (`manuscript_stage10_referee.md`, `manuscript_stage10_referee_v2.md`).
- **Publication Package `p1.0` Final Audit:** `artifacts/evidence/0.3.0/publication_p1_0_review.md` (superseding `publication_package_review.md`).
- **OCMA (`HNXJ/ocma`, integrated into `dev`):**
  - Integrated into `origin/dev` at `2b0f5f2010de0acdf8fb03072e89999d2c3a88df` (`191 passed`, `configs clean`, `artifacts_check.py VERDICT: ACCEPT`), and temporary branch `_temp_jnwb_030_findings` retired cleanly.
  - Evidence file: `evidence/ocma1_cross_project/JNWB_030_MODEL_CONDITIONED_EFFICIENCY_AND_RELIABILITY_2026-12-13.md`.
- **Jynx (`HNXJ/jynx`, preserved on `_temp_jnwb_030_findings`):**
  - Preserved remotely at `origin/_temp_jnwb_030_findings@f066a0cc003c2fbb8cc99fa73b2939a5d178e05c` (`secret_scan: PASS`; `dev` integration held pending Jynx's pre-existing `skills_aligned.py` 19 findings and host `uv` dependency in `verify.sh`, without bypassing `push_gate.py`).
  - Files: `knowledge/notes/jnwb_030_model_conditioned_efficiency_reliability_2026-12-13.md` and `knowledge/scrolls/portfolio_scrolls.jsonl` (`event_id: scroll-jnwb-20261213-exp2-model-conditioned-efficiency`).

---

## 3. Owner-Reserved Decisions (Held)

1. **Stage 10 Methodological Lock:** Confirm lock on the frozen Experiment 1 (`162` executions) and Experiment 2 (`216` executions) evidence base and manuscript framing.
2. **Stage 13 Authorship & Declarations:** Replace `HN` (`#001`) and finalize competing-interests/funding fields in `DECLARATIONS.md`, `main.tex`, `main.md`, `supplement.tex`, and `supplement.md`.
3. **Stage 15 Submission:** Authorize preprint/journal submission (no `main` or `v0.3.0` software release changes are required).
