# JNWB `p8.2` — Complete Submission Package

- **Manuscript Title:** *JNWB: A Python Toolbox for Reproducible and Agent-Assisted Electrophysiological Analysis*
- **Scientific Freeze Baseline:** `p8.2` (scientifically frozen at `2babce77`; publication-facing `dev@35d0424f` vs. released `v0.3.3` provenance clarification applied with 100% scientific parity).
- **Stage 13 / Stage 15 Status:** Author, institutional, funding, acknowledgement, and submission decisions remain **owner-held** (`artifacts/manuscript/p8_2_owner_metadata_decisions.md`).

---

## 1. Ranked Journal Shortlist

| Rank | Venue & Article Type | Fit & Rationale | Review & Blinding Model | Key Format / Policy Notes |
|---:|---|---|---|---|
| **1 (Recommended)** | ***eLife*** — *Tools and Resources* | Direct audience and structural match to *Pynapple* (Viejo et al., 2023, *eLife*). Values rigorous, open-source neuroscience toolboxes, transparent negative results, and public-data workflows. No arbitrary word/page limit. | Open peer review (Reviewed Preprint model; single-blind / public reviews). GitHub & Zenodo links retained. | Pairs directly with ***bioRxiv*** preprint submission; requires MIT/OSI license, Zenodo archive, CRediT, competing interests, and AI-use disclosure. |
| **2** | ***PLOS Computational Biology*** — *Software* | Established computational neuroscience software track; explicitly evaluates code quality, reproducibility, and worked examples on public data. | Single-blind (optional signed reviews). GitHub & Zenodo links retained. | Requires OSI-approved license (MIT), archived release (Zenodo DOI), executable example, and explicit Availability & Future Directions section. |
| **3** | ***Frontiers in Neuroinformatics*** — *Methods* | Same venue as *DynaSim* (Sherfey et al., 2018); strong alignment with neuroinformatics standards (NWB, DANDI, MNE) and reproducible pipelines. | Interactive open review (single-blind during initial review; reviewer names published upon acceptance). | Structured Methods format; open-access APC applies; requires Data Availability Statement and Conflict of Interest statement. |
| **4** | ***Journal of Neuroscience Methods*** | Broad electrophysiology and signal-processing readership (laminar CSD, PAC, spectral/connectivity methods). | Single-blind default; double-blind option available if desired. | If double-blind is chosen, redact `github.com/HNXJ/jnwb` and Zenodo DOI in the review PDF (retain in camera-ready). |
| **Preprint Track** | ***bioRxiv*** (*Neuroscience* / *Bioinformatics*) | Establishes immediate timestamped priority and satisfies *eLife*'s Reviewed Preprint entry path. | Public preprint (no peer review; screens for basic compliance). | Compatible with all four journals above; requires finalized Stage 13 author/affiliation/funding metadata. |

---

## 2. Venue-Specific Requirements Checklist

| Requirement | *eLife* (T&R) | *PLOS Comp. Biol.* | *Frontiers Neuroinf.* | *J. Neurosci. Methods* | Status in `p8.2` |
|---|---|---|---|---|---|
| Open-source license (MIT) | Required | Required | Required | Recommended | **Ready** (`LICENSE`, MIT) |
| Archived software DOI | Required | Required | Recommended | Recommended | **Ready** (`10.5281/zenodo.22949846`) |
| Public dataset provenance | Required | Required | Required | Required | **Ready** (DANDI:000253, CC-BY-4.0) |
| Executable worked example | Required | Required | Recommended | Recommended | **Ready** (Listing 1 + `jnwb_paper_dandi000253.ipynb`) |
| GitHub / Zenodo links visible | Yes (open) | Yes (single-blind) | Yes (open) | Optional (redact if double-blind) | **Ready** (Section 9) |
| CRediT author roles | Required | Required | Required | Required | **Stage 13 Owner Fill (D3)** |
| Competing interests | Required | Required | Required | Required | **Stage 13 Owner Fill (D6)** |
| AI-assisted development disclosure | Required | Required | Required | Required | **Stage 13 Owner Fill (D6)** |
| Cover letter | Required | Required | Optional | Required | **Draft Ready** (`cover_letter_draft.md`) |

---

## 3. Reproducibility Access Manifest

- **Released Software (PyPI & Zenodo):** Previous release `pip install jnwb==0.3.3` (`main@34239c27`, GitHub `https://github.com/HNXJ/jnwb`, Zenodo DOI `10.5281/zenodo.22949846`); submission-aligned candidate **`jnwb==0.3.4` RC** at `dev@55b1bf6c` (pending owner release authorization).
- **40 Live Cross-Domain Checks (`jnwb==0.3.4` RC `55b1bf6c`):** Executed cleanly with `signal_class="generic"` and automatic `comodulogram(..., amp_bw_hz=None)` sideband sizing:
  ```bash
  git clone https://github.com/HNXJ/jnwb.git && cd jnwb && git checkout 55b1bf6c
  python artifacts/manuscript/scripts/run_p8_replications.py
  python artifacts/manuscript/scripts/verify_p7_parity.py   # 24/24 PASS
  python artifacts/manuscript/scripts/verify_p8_parity.py   # 71/71 PASS
  ```
- **Public Neural Data:** DANDI:000253 Neuropixels excerpt at `examples/data/dandi000253_excerpt.nwb` (`7,999,167` B, SHA-256 `049518a12119162181ace32bc26ca66d800e2fa53748a9cfe0e95dc8d0230aac`, CC-BY-4.0).
- **Frozen `0.3.0` Agent Benchmark Archives:** 10 immutable protocol/scorer/orchestrator SHA-256 digests listed in `artifacts/manuscript/REPRODUCIBILITY.md` and `supplement.tex` Table S12.

---

## 4. Submission File Inventory

| File | Purpose | Notes |
|---|---|---|
| `artifacts/manuscript/main.pdf` | Main manuscript (21 pp) | `0` warnings, `0` overfull hboxes, `0` Type 3 fonts; blank `\author{}` pending Stage 13 |
| `artifacts/manuscript/supplement.pdf` | Supplementary Information (16 pp) | Notes S1–S7, Tables S1–S21; `0` warnings, `0` overfull hboxes, `0` Type 3 fonts |
| `artifacts/manuscript/main.tex`, `supplement.tex`, `supplement_p8_tables.tex`, `references.bib` | Complete LaTeX source & BibTeX | Ready for journal production upload |
| `artifacts/manuscript/figures/p7_0/*.pdf` | 8 publication vector figures | `fig1_architecture`, `fig_standard_workflows`, `fig2_dandi_workflow`, `fig3_vflip_progression`, `fig4_pac_and_rf`, `fig5_agent_benchmarks`, `fig6_replications_highlights`, `figS1_vflip_nulls_and_exp2_grid` |
| `artifacts/manuscript/cover_letter_draft.md` | Draft cover letter | `[OWNER FILL]` strictly on author/venue/reviewers |
| `artifacts/manuscript/p8_2_owner_metadata_decisions.md` | Consolidated Stage 13 Decision Packet | Single owner checklist (D1–D7) |
| `artifacts/manuscript/p8_2_qualification_audit.md` | Qualification audit & 60-check classification | Includes preserved failed/superseded checks ledger |
| `artifacts/manuscript/DECLARATIONS.md`, `REPRODUCIBILITY.md` | Provenance, SHA-256 digests & build commands | Updated for post-clarification `p8.2` |
