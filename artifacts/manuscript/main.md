# JNWB: Enabling Agentic Analysis of Neurodata Without Borders

**Author:** `HN` (`#001`)  
**Software baseline:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`, tag `v0.3.0`)  
**Publication package:** `p4.1` (preserves `p1.0`–`p4.0` in `archive/`)

## Key Scientific & Methodological Summaries (`p4.1`)

1. **Public DANDI `000253` Workflow & Confound Controls (`audit_dandi_p4_1.py` -> `dandi_audit_p4_1.json`):**
   - Verified `device.sampling_rate = 30,000.0` Hz, `lfp_sampling_rate = 1250.0` Hz, `24.0` ticks/sample, and `derive_tick_clock` `1249.9987` Hz.
   - **Dual schedule controls (`B1`):** `full_table_mod4` (`finite_idx % 4`) yields `0.500` (`19/6, 19/6, 19/6, 18/7`), whereas `grating_ordinal_mod4` (`ord % 4`) yields `1.000` (`25/0, 25/0, 25/0, 0/25`, exact `(45, 45, 45, 135) x 25` periodicity). Orientation and grating-ordinal sequence position are 100% collinear and cannot be independently disentangled in this excerpt.
   - **Stimulus-locked controls:** Prestimulus (`0.607` shuf, `0.627` seq; may reflect prior-trial offset since `135°` always follows `45°`), evoked (`0.980`), increment (`0.980`), matched `prev_ori == 45°` (`0.580` pre vs. `0.980` evoked), and 1,000-perm swap null (`p <= 0.001`, $1/1001$ floor).
   - **Independent MNE Welch comparison (`M9`):** `jnwb.spectral.compute_psd` vs. `mne.time_frequency.psd_array_welch` (MNE 1.13.2, matched Hann/`256`/`128`/`remove_dc=True`) yields `0.0` Hz grid diff and `9.40e-16` max relative diff (`3.40e-16` median).
   - **CSD pitch & smoothing grid:** Uncorrected (`fwer_correction="none"`) `z = 7.99` at `80 µm` (`VISpm5`, onset `68.5 ms`) vs. `5.73` at `40 µm` is purely halving contact-space $\sigma$ (`1.25 -> 0.625` contacts); full 6-point grid $\sigma \in \{0, 0.5, 0.625, 1.0, 1.25, 1.5\}$ gives `z = {7.457, 7.230, 7.992, 7.240, 5.734, 4.877}`.

2. **`vFLIP-GI` Identifiability, Ablation & Exact Bootstrap (`vflip_gi_identifiability_p4_1.py` -> `vflip_gi_identifiability_p4_1.json`):**
   - **Unified Proposition 1–2 witness (`B_L=[10, 30]`, `B_H=[60, 90]`, `F_norm=[5, 149]`):** `Q^(2) = g^2 Q^(1)` has zero high-band gradient (`8.88e-16` spread) with `+u_i` residual drift on `B_0` and `+2u_i` on `B_L`, yielding identical `vflip_gi` outputs (`0.0` $\omega$ diff at `12.6423`, `goodness = 0.9992`, `crossover = 9`).
   - **Population estimand $T_{\mathrm{GI}}(\mathbb{E}[P])$ & 2x2 ablation:** 2-seed `M=100` MC convergence `54/64 = 84.4%` exact (max diff `1`c). Relative to planted mixing-weight crossover $z_0$, `vflip_gi` shifts `0.0` to `+2.0`c signed and **`2.5–3.0`c absolute**; 2x2 ablation at `SNR=4` reduces absolute shift from `3.0`c (`AR(1) + Unequal`) to `2.0`c (`AR(1)/White + Equal`).
   - **Exact 126-multiset bootstrap & disjoint abstention:** Nominal-95% CIs **undercover** even $T_{\mathrm{GI}}(\mathbb{E}[P])$ (`84.5% [78.7%, 89.2%]`) and $z_0$ (`53.5% [46.3%, 60.6%]`). Disjoint kept-vs-abstained (`boot_sd <= q50`, `52.0%` cov): `0.654` vs. `0.635` ($p_{\mathrm{Fisher}} = 0.883$) against $T_{\mathrm{GI}}(\mathbb{E}[P])$, and `0.163` (`4.0`c med) vs. `0.281` (`2.5`c med, $p_{\mathrm{Fisher}} = 0.060$) against $z_0$ — no material improvement.

3. **Three-Construct Benchmark Evaluation & Dual-Rater Blinded Adjudication (`adjudication_p4_1/`):**
   - Complete 85-item package (`49` non-`1.0`, `24` stratified `1.0`, `12` planted wrong controls), zero leaks, SHA-256 manifest, rubric/prompt, and two independent raters (Gemini Rater 1 + isolated `claude-sonnet-5-5` Rater 2): $\kappa = 0.563$ (`77.6%` binary agreement, `MAE = 0.094`), planted-error detection `12/12` (R1) and `9/12` (R2), originally-`1.0` audit `24/24` (R1) and `22/24` (R2).
   - Exp. 1 (`n=18`, `162` execs): preregistered conformity `0.880 / 0.954 / 0.972`, consensus `0.954 / 0.981 / 1.000` ($n_{\mathrm{nz}}=2$, min achievable two-sided exact $p = 0.500$, $p_{\mathrm{Holm}} = 1.000$).
   - Exp. 2 (`n=12`, `216` execs): preregistered pooled conformity `0.823 / 0.832 / 0.822`, consensus `0.812 / 0.825 / 0.818` ($p = 0.844$, $p_{\mathrm{Holm}} = 1.000$).

   - **Closure verification (`verify_p4_1_closure_checks.py` -> `p4_1_closure_checks.json`):** Exact 126-multiset weights sum to `3125/3125` (`0.0` weight error, `3.55e-15` mean diff vs. brute-force $5^5$ tuples); rater-specific and `min`/`mean`/`max` sensitivity all yield `p_Holm = 1.000`; `276/300` (`92.0%`) unaudited `1.0` outputs carry `[1.0%, 27.0%]` Rater-2 flag uncertainty (`ADJ41-009`, `ADJ41-042`).

4. **Owner-Held Boundaries:** Stage 10 (methodological lock), Stage 13 (authorship), and Stage 15 (submission) remain held for Hamm.
