# JNWB `p8.2` — Owner Metadata & Publication Closure Decision Packet (Stage 13 / Stage 15)

- **Frozen Scientific Baseline:** `p8.2@2babce776fb4f71e4ebb050e78122c1103bbccea` (`dev`; generating scripts at `35d0424f`; `0` LaTeX/BibTeX warnings, `0` overfull hboxes, `0` Type 3 fonts; `24/24` p7 parity + `71/71` p8 parity PASS; `12,009 passed, 33 skipped, 0 failed`; `22/22` harness gates PASS).
- **Independent Review & Qualification Evidence:**
  - Unchanged content (`p5.2` `96/100 ACCEPT`, `p6.0@13190f2e` 4/4 reviewers `98/98/99/99`, `p7.6@9ce229f2` Sonnet 5.5 `93/100 ACCEPT` & Opus 5.5 `96/100 ACCEPT`).
  - New `p8.2` 60-item compendium: Sonnet 5.5 `93/100 ACCEPT` (`p8.1`), Opus 5.5 `95/100 ACCEPT` (`p8.2`), plus bounded publication-qualification audit in `artifacts/manuscript/p8_2_qualification_audit.md`.
- **Status:** Scientific content is **FROZEN** at `p8.2@2babce77`. Zero author, personal, institutional, funding, or acknowledgement metadata has been inserted. Reply with your selections below to authorize metadata incorporation and publication-package rebuild.

---

## D1. Authorship & Ordering
- **Author list (exact names & order):** `[OWNER FILL — pre-submission placeholder remains HN until supplied]`
- **Corresponding author & email:** `[OWNER FILL]`
- **ORCID iDs (optional):** `[OWNER FILL]`

## D2. Institutional Affiliations
- **Affiliation(s) per author** (Department, Institution, City, State/Country): `[OWNER FILL]`

## D3. CRediT Author Contributions
Select applicable CRediT roles per author (standard 14-role taxonomy):
- Conceptualization · Methodology · Software · Validation · Formal analysis · Investigation · Data Curation · Writing – Original Draft · Writing – Review & Editing · Visualization · Supervision · Project administration · Funding acquisition
- **Owner specification:** `[OWNER FILL]`

## D4. Funding Sources & Grant Numbers
- **Option A:** Explicit funding statement (agency, grant number(s), recipient): `[OWNER FILL]`
- **Option B:** `"The author(s) received no external funding for this work."`

## D5. Acknowledgements
- **Already credited in scientific text:** Allen Institute OpenScope / DANDI:000253 (`CC-BY-4.0`) and Adriano B. L. Tort (`ModIndex.m` port).
- **Additional acknowledgements** (colleagues, advisors, lab members, compute resources, or `"None"`): `[OWNER FILL]`

## D6. Disclosures, Blinding & Submission Target
1. **Competing Interests:**
   - **Option A (Recommended if applicable):** `"The author(s) declare no competing financial or non-financial interests."`
   - **Option B:** Custom disclosure: `[OWNER FILL]`
2. **AI-Assisted Development & Evaluation Disclosure** (for journal editorial compliance):
   - **Option A (Recommended):** Concise 2-sentence disclosure stating that AI coding assistants were used as development/verification aids under human direction and that all scientific claims, mathematical proofs, numerical receipts, and final text were verified and approved by the author(s), distinct from the evaluated LLM systems in Section 7.
   - **Option B:** Custom wording: `[OWNER FILL]`
3. **Target Venue & Blinding Policy:**
   - **Option A (Single-blind / open review — e.g., *eLife*, *Nature Methods*, *bioRxiv*):** Retain `https://github.com/HNXJ/jnwb` and Zenodo DOI `10.5281/zenodo.22949846` in Section 9.
   - **Option B (Strictly double-blind review):** Redact `https://github.com/HNXJ/jnwb` and `10.5281/zenodo.22949846` in the review PDF (preserving them in the camera-ready build).
4. **Stage 15 Paper-Archive Zenodo DOI & Submission:**
   - Remains **HELD** until explicit owner authorization.

---

## Post-Approval Parity Protocol (Executed Only After Owner Approval)
1. Insert approved metadata strictly into title/author/affiliation/front-matter/back-matter blocks of `main.tex` and `supplement.tex` (and `DECLARATIONS.md`).
2. Rebuild `main.pdf` and `supplement.pdf` (`0` LaTeX/BibTeX warnings, `0` overfull hboxes, `0` Type 3 fonts).
3. Verify exact scientific-content parity against frozen `p8.2@2babce77` (`git diff 2babce77 -- artifacts/manuscript/main.tex artifacts/manuscript/supplement.tex` confirms **zero edits** to Abstract, Sections 1–9 scientific body, Equations 1–3, Propositions 1–3, Tables 1–5, Figures 1–6/S1, and Supplementary Notes S1–S7).
