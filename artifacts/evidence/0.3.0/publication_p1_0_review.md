VERDICT: ACCEPT

# JNWB `0.3.0` Publication Package `p1.0` Final Audit

**Auditor:** Independent non-writer subagent  
**Target workspace:** `/mnt/e/repos/_jnwb_w1` (`HEAD == ce1b91dfe2f53a36f714dd1d16cc04ef9d16eeb4` + working-tree layout/package updates)  
**Pinned software baseline:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`, `origin/main == refs/tags/v0.3.0`)  
**Frozen manuscript content baseline:** `55286ff49279b8c585c43b99e0d6ec533d0cd369`

---

## 1. Frozen Content & Script Integrity

- **`55286ff4` freeze check:** `git -C /mnt/e/repos/_jnwb_w1 diff 55286ff4 -- jnwb/ tests/ artifacts/manuscript/main.tex artifacts/manuscript/main.md artifacts/manuscript/scripts/benchmark/ artifacts/manuscript/scripts/challenge/ artifacts/manuscript/results/` returned **empty** (exit code `0`).
- **Plot script layout-only diff (`ce1b91df`):**
  - `artifacts/manuscript/scripts/plot_benchmark_results.py`: changed only `figsize` (`(11.5, 3.6)` -> `(11.8, 3.8)`), wrapped `strata_labels` (`Single\nOp (n=6)`, `Refusal/\nNull (n=4)`), `axes[0].set_ylim(0.0, 1.18)`, and `axes[0].legend` (`loc="upper center", ncol=3, bbox_to_anchor=(0.5, 1.01)`).
  - `artifacts/manuscript/scripts/plot_challenge_results.py`: changed only `figsize` (`(12.2, 3.8)` -> `(12.4, 3.9)`), `axes[0].set_ylim(0.0, 1.18)`, `axes[0].legend` (`loc="upper center", ncol=3, bbox_to_anchor=(0.5, 1.01)`), `axes[1].set_ylim(0.0, 360.0)`, and `axes[1].legend` (`loc="upper center", ncol=4, bbox_to_anchor=(0.5, 1.01), columnspacing=0.8, handletextpad=0.35`).
  - **Zero** statistical, data-loading, or numerical computation changes.

## 2. Visual Inspection of Regenerated Figures

- **`artifacts/manuscript/figures/fig5_agentic_benchmark.png`:**
  - Panel A: Horizontal `C0`/`C1`/`C2` legend sits cleanly above the bars (`ylim=[0, 1.18]`) with zero bar overlap; wrapped x-axis labels are legible without collision.
  - Panel B & Panel C: Dual y-axes, cost labels (`$0.034`, `$0.112`, `$0.067`), and failure-category counts (`9`, `3`, `3`) are clear and unclipped.
- **`artifacts/manuscript/figures/fig6_challenge_benchmark.png`:**
  - Panel A: Horizontal `C0`/`C1`/`C2` legend sits cleanly above all bars (`ylim=[0, 1.18]`), zero overlap; wrapped x-labels are clear.
  - Panel B: 4-column horizontal legend (`--- 300 s cap`, `C0`, `C1`, `C2`) sits cleanly above the `300 s` dashed line (`ylim=[0, 360]`), zero overlap with the cap line or bars.
  - Panel C: 12x3 heatmap (`CH01`–`CH12`) and colorbar are legible with zero label overlap.

## 3. Package Consistency, Firewall, Reconciliation & Owner Holds

- **`p1.0` versioning & compiled PDFs:**
  - `PUBLICATION_PACKAGE.md` and `REPRODUCIBILITY.md` consistently specify `p1.0` (incrementing `p1.1`, `p1.2`, ... on revision), `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`), and frozen content baseline `55286ff49279b8c585c43b99e0d6ec533d0cd369`.
  - `main.pdf` (9 pages, compiled `Dec 12 23:30:48 2026`, after `fig5`/`fig6` regeneration at `23:30`) and `supplement.pdf` (4 pages, compiled `Dec 12 23:09:38 2026`) are present and current.
  - All 8 frozen protocol SHA-256 digests in `REPRODUCIBILITY.md` match live `sha256sum` output.
  - *Note:* `PUBLICATION_PACKAGE.md` lists `/mnt/d/cowork/jnwb_publication_p1.0/` as the human-facing review location; that directory is not yet populated on disk (pending post-audit copy).
- **Internal jargon & `B1`/`B2` empirical firewall:**
  - `grep` across `PUBLICATION_PACKAGE.md`, `REPRODUCIBILITY.md`, `DECLARATIONS.md`, `supplement.md`, and `supplement.tex`, and `pdftotext` scans of `main.pdf` and `supplement.pdf`, found **zero** internal harness jargon and **zero** `B1`/`B2` empirical firewall leaks (only the public DANDI 000253 excerpt and seeded synthetic data are referenced).
- **OCMA & Jynx reconciliation (`git ls-remote` verified):**
  - `git@github.com:HNXJ/ocma.git`: `refs/heads/dev` is `2b0f5f2010de0acdf8fb03072e89999d2c3a88df` and `refs/heads/_temp_jnwb_030_findings` is absent (deleted), matching `PUBLICATION_PACKAGE.md`.
  - `git@github.com:HNXJ/jynx.git`: `refs/heads/_temp_jnwb_030_findings` is `f066a0cc003c2fbb8cc99fa73b2939a5d178e05c`, matching `PUBLICATION_PACKAGE.md`.
- **Owner-held boundaries:**
  - `git ls-remote git@github.com:HNXJ/jnwb.git refs/heads/main refs/tags/v0.3.0` confirms `origin/main == refs/tags/v0.3.0 == 9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`.
  - Author placeholder `HN` (`#001`) and owner-held Stage 10, Stage 13, and Stage 15 decisions are preserved across `PUBLICATION_PACKAGE.md`, `DECLARATIONS.md`, `supplement.md`, and `supplement.tex`.
