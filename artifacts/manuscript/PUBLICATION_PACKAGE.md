# JNWB v0.3.0 Human-Facing Publication Package (`p2.0`)

**Title:** *JNWB: Enabling Agentic Analysis of Neurodata Without Borders*  
**Publication Package Version:** `p2.0` (successor to archived `p1.0` preserved verbatim in `artifacts/manuscript/archive/p1.0/` and `/mnt/d/cowork/jnwb_publication_p1.0/`)  
**Pinned Software Baseline:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`, `origin/main == refs/tags/v0.3.0`)  
**Human-Facing Review Location:** `/mnt/d/cowork/jnwb_publication_p2.0/`

---

## 1. Publication Deliverables (`p2.0`)

| Artifact | Path | Purpose |
|---|---|---|
| **Manuscript PDF** | `artifacts/manuscript/main.pdf` | Compiled LaTeX manuscript (`0` warnings, `0` overfull boxes) |
| **Manuscript Source** | `artifacts/manuscript/main.tex`, `main.md`, `references.bib` | Synchronized LaTeX, Markdown, and BibTeX sources |
| **Supplementary PDF** | `artifacts/manuscript/supplement.pdf` | Compiled Supplementary Information (`S1`–`S4`, `0` warnings, `0` overfull boxes) |
| **Supplementary Source** | `artifacts/manuscript/supplement.tex`, `supplement.md` | DANDI 000253 details, 20-geometry `vFLIP-GI` table, `T04`/`T09` & `12×9` Exp. 2 audits, 18-contrast Holm table |
| **Figures 1–5 (`p2.0`)** | `artifacts/manuscript/figures/p2/fig1..fig5.*` | Integrated DANDI 000253 workflow, `vFLIP-GI` math/calibration, synthetic controls, Exp. 1 & Exp. 2 (`12×9` heatmap) |
| **Reproducibility Guide** | `artifacts/manuscript/REPRODUCIBILITY.md` | DANDI 000253 asset SHA-256s, 8 frozen protocol digests, offline reproduction commands |
| **Declarations** | `artifacts/manuscript/DECLARATIONS.md` | Authorship placeholder, data/code availability, developer-authorship & AI disclosures |

---

## 2. Independent Substantive Referee Reviews & Reconciled Transfers

- **Math & Statistical Scientific Referee (`p2.0`):** `artifacts/evidence/0.3.0/p2_0_math_stats_referee.md`
- **Computational Neuroscience Toolbox Referee (`p2.0`):** `artifacts/evidence/0.3.0/p2_0_neuroscience_referee.md`
- **OCMA (`HNXJ/ocma`):** Integrated on `origin/dev@2b0f5f2010de0acdf8fb03072e89999d2c3a88df` (`191 passed`, `_temp_jnwb_030_findings` retired).
- **Jynx (`HNXJ/jynx`):** Preserved on `origin/_temp_jnwb_030_findings@f066a0cc003c2fbb8cc99fa73b2939a5d178e05c`.

---

## 3. Owner-Reserved Decisions (Held)

1. **Stage 10 Methodological Lock:** Confirm lock on the `p2.0` manuscript, DANDI 000253 workflow, and audited Experiment 1 & Experiment 2 evidence base.
2. **Stage 13 Authorship & Declarations:** Replace `HN` (`#001`) and finalize affiliations, competing interests, and funding in `DECLARATIONS.md`, `main.tex`, `main.md`, `supplement.tex`, and `supplement.md`.
3. **Stage 15 Submission:** Authorize preprint/journal submission (no `v0.3.0` software release or `main` changes required).
