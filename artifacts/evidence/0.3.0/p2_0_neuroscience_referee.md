# Final Referee Report: JNWB Publication Package `p2.0` (eLife / PLOS Computational Biology)

I have inspected the updated `p2.0` files (`main.tex`, `supplement.tex`, `REPRODUCIBILITY.md`, `scripts/run_public_nwb_workflow.py`, `results/public_nwb_workflow.json`) and all updated rendered figures (`figures/p2/fig1_public_nwb_workflow.png`, `fig2_vflip_gi_foundations.png`, `fig4_exp1_confirmatory.png`, `fig5_exp2_challenge.png`). All required revisions from the previous round have been substantively and accurately addressed:

1. **DANDI 000253 Decoding & Spectral Pipeline (`Section 2`, `Fig. 1C`, `run_public_nwb_workflow.py`):**
   - `run_public_nwb_workflow.py` now computes 5-fold stratified **balanced accuracy** (`0.980` vs. `0.508 ± 0.048` label-shuffled null, `p = 0.0099`) alongside the `75:25` orientation class counts (`45°: 75`, `135°: 25`), `0.75` majority-class baseline, and `0.990` raw accuracy. Fig. 1C, Section 2, `Supplement S1`, and `REPRODUCIBILITY.md` are all aligned and mathematically coherent.
   - Stage D now routes trial-wise Welch PSD estimation through `jnwb.spectral.compute_psd` (complementing `jnwb.mne.compute_psd` on `RawArray`).

2. **Figure Uncertainty & Presentation (`Fig. 2`, `Fig. 4`, `Fig. 5`):**
   - **Fig. 2A & 2C:** All bars now display `±95% Clopper–Pearson CI` error bars, Panel C annotates the `3.0`-contact median error (`med 3c`), and the caption matches (`Clopper--Pearson CI`).
   - **Fig. 4C:** The unexplained `*` on `T09 C0 Alt. Threshold` has been removed.
   - **Fig. 5B:** Wall-clock latency bars now display `±95% CI` error bars (`s, ±95% CI`).

3. **Table 1, Table 2 & Bibliography (`main.tex`):**
   - **Table 1:** Pynapple's contract column now accurately lists `time_support / units`.
   - **Table 2 (Layer 2):** Accurately reframed as `Static metadata / audit` (`Documents/audits spikes vs. lfp class`; `Not active runtime enforcement`), matching `jnwb/_declarations.py`.
   - **Bibliography:** `maris2007nonparametric` is now cited in Section 2 (`\citep{maris2007nonparametric}`).

4. **Minor Editorial Note (Optional, Non-Blocking):**
   - In the Abstract (`main.tex:19`), the DANDI 000253 decoding sentence still cites raw accuracy (`0.990` vs. `0.671` null) rather than the balanced accuracy (`0.980` vs. `0.508` null) now featured in Section 2 and Fig. 1C. Updating the Abstract to match Section 2 is recommended at copyediting, though the raw numbers are factually accurate as stated. *(Note: Subsequently updated in `main.tex:19` and `main.md:9` and verified by the concurrent Math & Stats referee.)*

**VERDICT: ACCEPT**
