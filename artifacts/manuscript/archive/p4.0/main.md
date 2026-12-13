# JNWB: Enabling Agentic Analysis of Neurodata Without Borders

**Authors:** HN (`#001`)  
**Software baseline:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`)  
**Publication package:** `p4.0` (preserves `p1.0`, `p2.0`, and `p3.0` in `archive/`)

## Abstract & Overview

JNWB (`0.3.0`) pairs NWB-native data access and continuous-signal MNE-Python interoperability with mathematically characterized electrophysiological operators and inspectable operation contracts (Table 1).

## 2. Public-NWB Workflow, Confound Controls & CSD Geometry (DANDI 000253)

- **Metadata Clock & Units (`audit_dandi_confound_p4.py`):** `dandi000253_excerpt.nwb` (`7,999,167 B`, `sha256: 049518a1...`). Source metadata declares `device.sampling_rate = 30,000.0 Hz`, `lfp_sampling_rate = 1250.0 Hz`, and `lfp_timestamp_step = 24.0` ticks (`30,000 / 24 = 1250.0 Hz`); `derive_tick_clock` yields `1249.9987 Hz` with `+6.4, +6.4, +8.8 ms` spike–LFP lags (`<= 10 ms`). `246/246` good units have valid `obs_intervals` (`76` paired $t$-test vs. `77` Wilcoxon BH-FDR, `71` overlap).
- **Period-4 Confound Controls:** `schedule_only_mod4_bal_acc = 0.500`; prestimulus `[-200, 0) ms` gets `0.607` (shuffled) / `0.627` (sequential) vs. `0.980` for both evoked `[0, 300] ms` and baseline-subtracted increment (`evoked - pre`); matched-history (`prev_ori == 45°`, `n = 75`) gets `0.580` prestimulus vs. `0.980` evoked; sequence-preserving within-trial swap null (`1,000` perms) gives $\Delta = +0.373$ vs. `+0.008 ± 0.089` (`p = 0.0010`). Because `135° -> 135° = 0`, grating orientation cannot be separated from oddball-context modulation in this excerpt.
- **CSD $z$-Score Mechanism:** Verified `80.0 µm` physical pitch (`VISpm6b`–`VISpm1`, row `0` deepest) localizes contact `2` (`VISpm5`, `z = 7.99`, `68.5 ms`). `smooth_um = 0` yields identical `z = 7.457` at `40` and `80 µm` (magnitude scales `4x`), and matching $\sigma = \texttt{smooth\_um}/\texttt{pitch\_um} = 1.25$ contacts (`smooth_um = 100` at `80 µm`) reproduces `z = 5.734` (`0.0` diff), proving `5.73 -> 7.99` is purely the halving of $\sigma$ (`1.25 -> 0.625` contacts).

## 3. Mathematical Identifiability & Uncertainty Limits of `vFLIP-GI`

- **Observational Equivalence (`vflip_gi_identifiability_p4.py`):** Under $\mathcal{G} = \mathbb{R}_{>0}^N$, two-band motif $Q^{(1)}$ and single-band ramp $Q^{(2)} = g_i^2 Q^{(1)}$ (`q2_high_band_log_spread = 1.78e-15`) yield identical `vflip_gi` outputs (`omega = 12.6913`, diff `1.78e-15`, `crossover_channel = 8`).
- **Oracle Decomposition & Abstention:** Against planted $z_0$, `vFLIP-GI` achieves `0.205–0.260` $\pm 1$c (`3.0`c median) and known-band `Oracle-GI` achieves `0.110–0.165` (`3.27–3.61`c median). Against its own population estimand $z^*_{\mathrm{pop,GI}}$ (shifted `+1.0` to `+2.0`c), `vFLIP-GI` achieves `0.585–0.690` (`1.0`c median). Trial-level 95% bootstrap CIs cover $z^*_{\mathrm{pop,GI}}$ at `82.5%` vs. $z_0$ at `47.0%`, and retaining $\hat{\sigma}_{\mathrm{boot}} \le \tau_{q50}$ (`53.0%` coverage) improves conditional accuracy vs. $z^*_{\mathrm{pop,GI}}$ (`0.690 -> 0.717`) without reducing risk vs. $z_0$ (`0.795 -> 0.811`).

## 4. Contract Boundaries & 5. Three-Construct Benchmark Evaluation

- **Three Constructs (`qualify_blinded_adjudication_p4.py`):** Zero leaked forbidden tokens (`12/12` controls `1.0`, residual indirect de-blinding caveat declared). Exp. 1: Oracle Conformity `0.880/0.954/0.972` vs. Blinded Correctness `0.963/0.981/1.000` ($p_{\mathrm{Holm}} = 1.000$). Exp. 2 pooled: Oracle Conformity `0.823/0.832/0.822` vs. Blinded Correctness `0.872/0.861/0.851` ($C_2 - C_0 = -2.1\text{ pp}$, $p_{\mathrm{Holm}} = 1.000$) vs. Execution Reliability `0.903/0.861/0.875`.
