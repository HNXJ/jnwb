# Final Independent Methods-Paper Review: JNWB p5.0 Manuscript Package

**Scope verified:**
- `artifacts/manuscript/main.tex` (lines 1–287) and `supplement.tex` (lines 1–224)
- `artifacts/manuscript/references.bib` (lines 1–144)
- `artifacts/manuscript/scripts/verify_p5_code_example.py` (executed)
- Rendered pages (`main-01.png`, `main-02.png`, `main-04.png`, `main-06.png`, `main-09.png`, `supp-1.png`–`supp-4.png`)
- Figures in `artifacts/manuscript/figures/p5/*.png` (`fig1`–`fig5`, `figS1`)

---

### Holistic Evaluation

1. **Purpose:** Clear and immediate. The title, abstract (opening with *"Neurodata Without Borders (NWB) standardizes how neurophysiological recordings are stored..."*), and Introduction cleanly distinguish container portability from analytical semantics, positioning `jnwb==0.3.0` alongside PyNWB/HDMF, Pynapple, MNE-Python, SpikeInterface, FieldTrip, and DynaSim (Table 1).
2. **Usability:** Verified. The code excerpt in `main.tex:139-178` is clean (no unused imports) and points to `artifacts/manuscript/scripts/verify_p5_code_example.py` (`main.tex:137`), which executes end-to-end on `examples/data/dandi000253_excerpt.nwb` and reproduces the exact reported values (`good_units=246`, `fdr_modulated=76`, `top_unit=249`, `top_cluster_p=0.000999`, `fs_lfp_hz=1249.9987`, `pitch_um=80.0`, `jensen_diff_db=+0.505021`, `csd_contact=2`, `z=7.9923`, `onset_ms=68.4685`).
3. **Scientific depth:** Rigorous and well-motivated. Eq. (1), Physical Intuition (§4.1), Propositions 1–2 ($\mathcal{G}$-invariance, $Q^{(1)}/Q^{(2)}$ observational equivalence at $8.88 \times 10^{-16}$, zero-sum leakage, $1/f$ pivot $f_* = 61.32\text{ Hz}$), the $z^*_{\mathrm{pop,GI}} := T_{\mathrm{GI}}(\mathbb{E}[P])$ estimand-shift decomposition, the $2 \times 2$ ablation, and the exact 126-multiset bootstrap undercoverage + disjoint abstention analysis are mathematically sound and clearly interpreted.
4. **Integrity:** All 6+1 required clarifications and cross-references are preserved and accurate:
   - RF positive `rf1` ($p=0.0033$) vs. separate negative-control `rf_null` ($p=0.807$) (`main.tex:201, 206`).
   - Jensen log mean-ratio vs. mean log-ratio estimand (`+0.505 dB` mean, `+0.610 dB` max; `main.tex:185, 198`).
   - `[1.0%, 27.0%]` audit-sample CI caveat (`2/24` Rater 2, `0/24` Rater 1 `[0.0%, 14.2%]`, untested extrapolation to 276 unaudited `1.0` items; `main.tex:266`, `supplement.tex:151`).
   - Consistent `"blinded adjudicated correctness"` phrasing across text, tables, and Figure 5.
   - `jnwb==0.3.0` (`v0.3.0`, `9a9e2833`) vs. `artifacts/manuscript/` provenance separation (`main.tex:282`, `supplement.tex:34`).
   - `np.interp` `0.4375`-contact bootstrap quantile convention (`main.tex:244`, `supplement.tex:127`).
   - Stage 13 HN `#001` hold (`main.tex:53`, `supplement.tex:27`).
   - Supplement cross-references verified (`Table~S8` in `main.tex:263` matches `supp-4.png`).
5. **Flow & Visuals:** Reads naturally alongside Pynapple and DynaSim, free of host paths and free of `p2.0`–`p4.1` revision-history narration/tags. Figure 1 (`fig1_architecture.png`) aligns with Table 2's 5-layer taxonomy, and Figure 5C (`fig5_agent_benchmarks.png`, `main-09.png`) staggers `29%TO`, `42%TO`, and `38%TO` cleanly with zero overlap.

VERDICT: ACCEPT
