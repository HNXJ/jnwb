# JNWB `p8.2` — Consolidated Stage 13 Owner Metadata & Submission Decision Packet

- **Frozen Scientific Baseline:** `p8.2` (`2babce77`, with minimal publication-facing `dev@35d0424f` vs. released `v0.3.3` provenance clarification preserving 100% scientific parity; `0` LaTeX/BibTeX warnings, `0` overfull hboxes, `0` Type 3 fonts; `24/24` p7 parity + `71/71` p8 parity PASS; `12,009 passed, 33 skipped, 0 failed`; `22/22` harness gates PASS).
- **Qualification & Submission Package:** `artifacts/manuscript/p8_2_qualification_audit.md`, `artifacts/manuscript/SUBMISSION_PACKAGE.md`, `artifacts/manuscript/cover_letter_draft.md`.
- **Status:** Scientific content is **FROZEN** and repository posture is **`maintenance_only`**. Zero author, personal, institutional, funding, or acknowledgement metadata has been inserted. Reply with your selections for **D1–D7** below to authorize metadata incorporation and submission-package build.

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

## D6. Disclosures & Blinding
1. **Competing Interests:**
   - **Option A (Recommended if applicable):** `"The author(s) declare no competing financial or non-financial interests."`
   - **Option B:** Custom disclosure: `[OWNER FILL]`
2. **AI-Assisted Development & Evaluation Disclosure:**
   - **Option A (Recommended):** Concise 2-sentence disclosure stating that AI coding assistants were used as development/verification aids under human direction and that all scientific claims, mathematical proofs, numerical receipts, and final text were verified and approved by the author(s), distinct from the evaluated LLM systems in Section 7.
   - **Option B:** Custom wording: `[OWNER FILL]`
3. **Blinding Policy:**
   - **Option A (Single-blind / open review — *eLife*, *PLOS Comput. Biol.*, *Frontiers*, *bioRxiv*):** Retain `https://github.com/HNXJ/jnwb` and Zenodo DOI `10.5281/zenodo.22949846` in Section 9.
   - **Option B (Strictly double-blind review):** Redact GitHub URL and Zenodo DOI in the review PDF (preserving them in camera-ready).

## D7. Target Venue, Preprint Track & Cover Letter Sign-Off (Stage 15 Held Until Authorized)
1. **Target Journal (ranked in `SUBMISSION_PACKAGE.md`):**
   - **Option 1 (Recommended):** *eLife* — Tools and Resources
   - **Option 2:** *PLOS Computational Biology* — Software
   - **Option 3:** *Frontiers in Neuroinformatics* — Methods
   - **Option 4:** *Journal of Neuroscience Methods*
2. **Preprint Track:**
   - **Option A (Recommended):** Post to *bioRxiv* (Neuroscience / Bioinformatics) prior to or simultaneous with journal submission.
   - **Option B:** Direct journal submission without preprint.
3. **Cover Letter (`artifacts/manuscript/cover_letter_draft.md`):**
   - Approve draft text and provide optional suggested/excluded reviewers: `[OWNER FILL]`
4. **Stage 15 Submission & Paper-Archive Zenodo DOI:** Remains **HELD** until explicit owner authorization.

---

## Post-Approval Parity Protocol (Executed Only After Owner Approval)
1. Insert approved metadata strictly into title/author/affiliation/front-matter/back-matter blocks of `main.tex` and `supplement.tex` (plus `DECLARATIONS.md` and `cover_letter_draft.md`).
2. Rebuild `main.pdf` and `supplement.pdf` (`0` LaTeX/BibTeX warnings, `0` overfull hboxes, `0` Type 3 fonts).
3. Verify exact scientific-content parity against frozen `p8.2` (`jnwb==0.3.4` RC baseline: `main.tex` SHA-256 `841bbcd04ee8ffcf0ecb0c8c140f62e1fcdab531598483288ceab567f7425abf`, `supplement.tex` `39b938385f519ba5e6c021c3b042859df8a105e3b888fec159d5ebb27c11f6a5`, `supplement_p8_tables.tex` `deda7bfe96e03800f8d929a5e25d883d200de3de15600ec35700aa4a03efb181`), confirming **zero edits** to Abstract scientific claims, Sections 1–9 scientific body, Equations 1–3, Propositions 1–3, Tables 1–5, Figures 1–6/S1, and Supplementary Notes S1–S7.
