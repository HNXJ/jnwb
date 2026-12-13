## Independent Mathematical & Statistical Methods Referee Report (`p3.0`)

Audited `/mnt/e/repos/_jnwb_w1` across all three priorities by inspecting source code (`jnwb/laminar/_vflip_gi.py`), analysis/audit scripts (`investigate_vflip_gi_p3.py`, `audit_public_nwb_workflow_p3.py`, `score_blinded_adjudication.py`), JSON receipts, `main.{tex,md}`, `supplement.{tex,md}`, and `REPRODUCIBILITY.md`.

### 1. Priority 1: `vFLIP-GI` & 5-Lineage Comparison
- **Implementation (`jnwb/laminar/_vflip_gi.py`):** `gain_invariant_psd` (lines 241–256) subtracts the per-contact mean log-power over `DEFAULT_NORM_BAND_HZ = (5.0, 149.0)` Hz ($K = 145$ bins on a $1$~Hz grid) before exponentiating, matching Eq. (1) in `main.tex:81`.
- **Propositions 1–3 (`main.tex:85-95`, `main.md:28-30`, `vflip_gi_investigation_p3.json`):**
  - *Prop. 1:* Exact multiplicative gain invariance verified (`vflip_gi_max_rel_err = 5.4007e-15` -> `5.40e-15`); frequency-dependent impedance $Z_i(f) \propto f^{-\alpha_i}$ is not cancelled (`impedance_tilt` FPR `0.350`, `175/500`).
  - *Prop. 2:* Zero-sum constraint (`max_zero_sum_err = 4.85e-13`) and exact compositional leakage matrix $(1-\pi_L)u_i - \pi_H v_i$ on $B_L$, $-\pi_L u_i + (1-\pi_H)v_i$ on $B_H$, and $-\pi_L u_i - \pi_H v_i$ on $B_0$ verified to `4.496e-15` (`4.50e-15`). Exact $1/f^{\beta_i}$ pivot $f_* = \exp(\langle \log f \rangle_{\mathcal{F}_{\mathrm{norm}}}) = 61.3183$~Hz (`61.32 Hz`) verified to `7.550e-15` (`7.55e-15`).
  - *Prop. 3:* On `synth_vflip2_crossover` ($\mathrm{SNR}=4$, $32 \times 100~\mu$m, $n=200$), `vFLIP2` has `0.0`c signed median error (`2.0`c abs median) for both window search and full-probe fixed bands, whereas `vFLIP-GI` shifts by `+1.0`c (window search) and `+3.0`c (full-probe fixed bands), with `3.0`c abs median in both (`vflip_gi_investigation_p3.json:1604-1614`).
- **Stream A Calibration & Stream B Held-Out Evaluation (`supplement.tex` Table S2):**
  - Stream A (`n=500`): `ols_cut = 6.80`, `rob_cut = 0.0` (valid non-degenerate threshold because `<5%` of null probes pass the joint `opposing` gate `rho_l * rho_h < 0` with `p_l < 0.05` and `p_h < 0.05`).
  - All Stream B null FPRs ($n=500$) and $\mathrm{SNR}=4$ random-gain recovery/localization metrics ($n=200$) across all 5 lineages match `vflip_gi_investigation_p3.json` in `main.{tex,md}` and Table S2.

### 2. Priority 2: DANDI `000253` Statistics & Audit
- **Provenance & Clock (`audit_public_nwb_workflow_p3.py`, `public_nwb_workflow_audit_p3.json`):**
  - `examples/data/dandi000253_excerpt.nwb` (`7,999,167` B, `sha256: 049518a12119162181ace32bc26ca66d800e2fa53748a9cfe0e95dc8d0230aac`) verified against `dandi000253_excerpt.provenance.json`.
  - `derive_tick_clock` yields `1249.9987 Hz` (`1250.0 Hz`); cross-correlation on channel `1274` confirms `+6.4 ms`, `+6.4 ms`, `+8.8 ms` lags across `start`, `window`, `end` (within $\pm 10$~ms).
- **Unit Selection & Decoding:**
  - `246/297` good units, `246/246` `obs_intervals` covered, `76` paired $t$-test vs. `77` Wilcoxon BH-FDR (`71` overlap); Unit `249` (`1` cluster, `p = 0.0010`) vs. Unit `3` (`0` clusters, `p = 1.0`).
  - `100` finite-orientation trials (`75` at $45^\circ$, `25` at $135^\circ$): leakage-free `StandardScaler` + `LogisticRegression` achieves `0.980` balanced accuracy (`0.990` raw) across shuffled 5-fold, sequential stratified, contiguous 5-block CV (all 5 folds contain both classes), and `class_weight="balanced"`, and `0.960` on `79` strict-QC units.
  - IID null: `0.502 ± 0.051` (`p = 0.0010`, $1{,}000$ shuffles) and `0.508 ± 0.048` (`p = 0.0099`, $100$ shuffles in Fig. 1C).
  - Wald–Wolfowitz runs test: `50` observed vs. `38.5` expected runs, `z = +3.0928` (`+3.09`), `p = 0.00198` (`0.0020`), lag-1 `r = -0.3288` (`-0.329`), explaining why `24/99` circular shifts align identically (`p_circ = 0.2500`).
- **Spectral Parity & CSD Geometry:**
  - `jnwb.spectral.compute_psd` vs. `jnwb.mne.compute_psd`: `0.0` max relative difference.
  - Gamma ($30$–$80$~Hz) dB: `mean_of_ratios` `+1.199 dB`, `ratio_of_means` `+0.670 dB`, naive `+0.694 dB`, mean Jensen bias `+0.505 dB`.
  - Verified physical vertical pitch `80.0 um` (`VISpm6b`–`VISpm1`, row `0` deepest): `evoked_csd_sink` localizes contact `2` (`1250`, `VISpm5`, onset `68.5 ms`) with `z = 7.99` (vs. `z = 5.73` at `40.0 um`).

### 3. Priority 3: Blinded Adjudication & Benchmark Statistics
- **Exact Sign-Flip & Holm Corrections (`score_blinded_adjudication.py`, `blinded_adjudication_p3.json`, `confirmatory_audit.json`, `benchmark_methodological_audit_p2.json`):**
  - Exact two-sided $2^{18}$ (`262,144`) and $2^{12}$ (`4,096`) sign-flip implementations verified (`score_blinded_adjudication.py:28-46`).
  - `12/12` calibration controls scored `1.0`; `61` adjudicated items (`20` `valid_alternative_implementation`, `14` `minor_indexing_convention`, `13` `genuine_methodological_error`, `5` `complete_valid_control`, `9` `oracle_defect`).
  - Exp 1 ($n=18$): Conformity `0.880 / 0.954 / 0.972` (`p_holm = 1.000`, $n_{\mathrm{nz}}=2$, min attainable $p=0.500$) vs. Blinded Scientific Correctness `0.963 / 0.981 / 1.000` (`p_holm = 1.000`); cost `C2 vs C1` `$0.067` vs. `$0.112` (`exact_p_holm = 0.000137` -> `0.00014`).
  - Exp 2 ($n=12$): Pooled conformity `0.823 / 0.832 / 0.822` (`C2 - C0 = -0.1 pp`, `p_holm = 1.000`) vs. Blinded Scientific Correctness `0.872 / 0.861 / 0.851` (`C2 - C0 = -2.1 pp`, 95% CI `[-10.4, +6.3] pp`, `p_holm = 1.000`); resource multiplicity (`p_holm_3`, `p_holm_12`, `p_holm_18`) and `12 x 9` matrix in Table S4 match `benchmark_methodological_audit_p2.json` (including Gemini `C1` `CH12` `1.00**` where 2 trials timed out after writing valid output).
  - Cross-document consistency verified across `main.{tex,md}`, `supplement.{tex,md}`, and `REPRODUCIBILITY.md`.

**VERDICT: ACCEPT**
