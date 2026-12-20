# JNWB `p8.2@2babce77` — Bounded Publication-Qualification Audit & 60-Check Evidence Classification

- **Frozen Scientific Baseline:** `p8.2@2babce776fb4f71e4ebb050e78122c1103bbccea` (`dev`, pushed 2026-12-19; generating scripts committed at `35d0424f`).
- **Software Baseline & Provenance:** Released `jnwb==0.3.3` lives at `main@34239c27` (PyPI `jnwb`, Zenodo DOI `10.5281/zenodo.22949846`). The 40 live `p8.2` checks executed against the **`jnwb` `dev` tree at `35d0424f`** (which still reports `__version__ == "0.3.3"` but contains post-`main@34239c27` changes under `jnwb/`, including widening `SIGNAL_CLASSES` to accept `"generic"` used by `R4.5`–`R4.8`, `R4.10`, and `R5.9`). Relative to `p7.6@9ce229f2`, `p8.2@2babce77` touched zero files under `jnwb/`, `tests/`, or `artifacts/process/frozen_validated.json`.
- **Qualification Scope:** One bounded publication-qualification cycle against the existing owner-defined gate, reusing prior independent review evidence for unchanged `p7.6` / `p6.0` / `p5.2` content and independently auditing the new `p8.2` scientific contributions (`9ce229f2..2babce77`), with zero additional experiments and zero modifications to `p8.2@2babce77` scientific content.

---

## 1. Frozen `p8.2@2babce77` Digests & Reused Independent Review Evidence

### 1.1 Immutable Scientific-Content SHA-256 Digests (`p8.2@2babce77`)

| Artifact | SHA-256 Digest | Build / Parity Status |
|---|---|---|
| `artifacts/manuscript/main.tex` | `5110132e9c2fb075fba8a097b1f58ae73cf1c6e7ffb952a5645851d453b8e770` | 21 pp, `0` warnings, `0` overfull hboxes |
| `artifacts/manuscript/supplement.tex` | `39b938385f519ba5e6c021c3b042859df8a105e3b888fec159d5ebb27c11f6a5` | 16 pp, `0` warnings, `0` overfull hboxes |
| `artifacts/manuscript/supplement_p8_tables.tex` | `e4ac1c7206f556ff88b4c972516d12ee75562efb9a48db56c7dd7928dc99c041` | Auto-generated from `p8_0_replications.json` |
| `artifacts/manuscript/references.bib` | `b6fd35ae114ab53589a95e3076467e57477e6da85f836c711f7611907ddd3e18` | `0` BibTeX warnings |
| `artifacts/manuscript/results/p7_0_experiments.json` | `a5233f30113b6b1b65ee7647b6c590fdf53c08decb1e368739dde8287c4d2907` | `verify_p7_parity.py`: `24/24 PASS` |
| `artifacts/manuscript/results/p8_0_replications.json` | `b124a279ed03cf259514f702b762fc7fd5efe7e0137b21ebfd9081825a3def50` | `git_head=35d0424f`; `verify_p8_parity.py`: `71/71 PASS` |
| `artifacts/manuscript/main.pdf` | `db07c65aafd17b5940625d4fbfb815a00cae19356142fe046da2f1835fbebae1` | `0` Type 3 fonts |
| `artifacts/manuscript/supplement.pdf` | `abf7256a4537f08a0690e125f9052495d965a85c71c3112d9fa839184de121ff` | `0` Type 3 fonts |

### 1.2 Reused Independent Review Evidence for Unchanged Content
- **`p5.2` (scientific closure):** Independent referee `96/100 ACCEPT`; Stage 10 methodological lock recorded.
- **`p6.0@13190f2e`:** 4/4 independent reviewers `>97/100` (`98`, `98`, `99`, `99`; `p6_0_four_reviewer_panel.md`).
- **`p7.6@9ce229f2` (all sections outside Section 6 / Note S7):** Independently accepted by Claude Sonnet 5.5 High (`93/100 ACCEPT`, `agy`) and Claude Opus 5.5 (`96/100 ACCEPT`, `claude` CLI; `p7_0_claude_review_panel.md`).
- **`p8.1` / `p8.2@2babce77` (new 60-item compendium):** Independently accepted by Claude Sonnet 5.5 (`93/100 ACCEPT` on `p8.1`) and Claude Opus 5.5 (`95/100 ACCEPT` on `p8.2`).
- **Repository qualification at `2babce77`:** `harness_gate.py` `22/22 PASS`, `docs_build.py` PASS (`1.14s`), `jnwb_suite.sh` `12,009 passed, 33 skipped, 0 failed` (`394.41s`).

---

## 2. Independent Technical Audit of New `p8.2` Scientific Contributions

### 2.1 `R3.9` (`comodulogram`) Parameter-Selection Provenance
- **Traceable lineage (`p8.0 -> p8.1 -> p8.2`):**
  1. **`p8.0` (FAIL / mis-specified):** `T = 8 s`, `phi_cm` with `0.04 rad/sample` drift, `n_surrogates = 40`, default `amp_bw_hz = 10.0`. Result: `peak_cell = [2, 0]` (missed target `[1, 1]`), `peak_q_fdr = 0.220` (not significant), yet hardcoded summary falsely claimed recovery. Caught by both Sonnet and Opus.
  2. **`p8.1` (narrow-band leakage pass):** `T = 12 s`, pure periodic `phi_cm = 2*pi*7*t`, `n_surrogates = 200`, still using default `amp_bw_hz = 10.0`. Result: `peak_cell = [1, 1]`, `MI = 0.0003`, `q = 0.0224`. Caught by Opus: `amp_bw_hz = 10.0` at `65 Hz` passes only `60–70 Hz`, attenuating the `7 Hz` AM sidebands at `58 Hz` and `72 Hz` by filter roll-off (violating `amp_bw >= 2 * p_band[1]`—twice the upper phase-band edge—checked in `jnwb/spectral/_pac.py:709`), so `p8.1` passed on filter leakage.
  3. **`p8.2` (physically valid positive oracle):** `amp_bw_hz = 26.0` (passing the `7 Hz` target row's `2 * 9 Hz = 18 Hz` upper-edge criterion; note the `12 Hz` non-target row with default `4 Hz` phase bandwidth has upper edge `14 Hz`, needing `28 Hz` under `:709`) plus `0.04 rad/sample` phase drift (breaking exact periodicity so circular time-shift surrogates remain valid, matching `R3.7` and `main.tex:294`). Result: `peak_cell = [1, 1]`, `MI = 0.0658` (200× higher than leakage), `q = 0.0149 < 0.05`.
- **Provenance verdict:** The `p8.2` parameters (`amp_bw_hz = 26.0`, `0.04 rad/sample` drift) are **post-hoc corrections** to a buggy initial test harness, grounded in **first-principles signal-processing requirements** (AM sideband bandwidth `>= 2 * p_band[1]` for the target band and non-periodic phase for circular-shift surrogates), NOT retrospective tuning to inflate a marginal effect.
- **Shipped `jnwb==0.3.3` usability boundary (preserved untouched):** `jnwb.comodulogram` (`jnwb/spectral/_pac.py:743`, default `amp_bw_hz = 10.0` at `:751`) does not emit a bandwidth warning when `amp_bw_hz < 2 * p_band[1]` (unlike `jnwb.pac`, which records `diagnostics["bandwidth_sufficient"]` at `_pac.py:709`). Because `jnwb==0.3.3` is frozen, this is documented honestly here as a deferred post-freeze software improvement rather than silently patched.

### 2.2 `R1.8` (`aggregate_to_db`) Theoretical Assumptions & API-Invocation Audit
- **Traceable lineage (`p8.0`/`p8.1` -> `p8.2`):**
  1. **`p8.0`/`p8.1` (theoretical violation):** Drew `p_ev, p_bs ~ Exp(1)` (`n = 60`, `200` draws). Because `E[1/P] = +∞` for `Exp(1)`, the population arithmetic-mean ratio `D_arith` has no finite population value (`+∞`), violating the finite-moment condition stated before Equation 1 (`main.tex:195`). The reported `+7.38 dB` was a finite-sample heavy-tail artifact.
  2. **`p8.2` (valid finite-moment null):** Draws `p_ev, p_bs ~ Gamma(shape=4.0, scale=0.25)` (`E[P] = 1`, `E[1/P] = 4/3 < ∞`), which satisfies Eq. 1's finite-moment assumption and yields an exact closed-form Jensen bias `10 log10(4/3) = +1.2494 dB`. Observed (`200` draws, `n = 60`): `D_arith = +1.220 dB`, `D_rom = -0.0016 dB`, `D_geom = -0.0006 dB`.
- **API-invocation transparency:** In `run_p8_replications.py:164–166`, `D_rom` invokes `jnwb.aggregate_to_db(p_ev, p_bs, how="ratio_of_means", aggregate_over=0)` (`jnwb/spectral/_decibels.py:54`). `D_arith` (algebraically identical to `how="mean_of_ratios"` in `DB_AGGREGATIONS` at `_decibels.py:45`) and `D_geom` (deliberately excluded from `aggregate_to_db` per `_decibels.py:80–82` because averaging decibels is the Jensen defect) are evaluated via direct NumPy formulas in the script.

### 2.3 Distinction Between Live Validation and Historical Receipts
- **Exact execution split:** **40/60** items execute live on the **`jnwb` `dev` tree at `35d0424f`** (reporting `__version__ == "0.3.3"`, post-`main@34239c27` release; runtime `2.86 s`); **20/60** items link directly to frozen historical receipts:
  - `p7_0_experiments.json` (`dev` reporting `0.3.3`): **12** items (`R1.1, R1.7, R2.1–R2.6, R2.10, R3.6–R3.8` — `R1.1` is standalone; `R4.2` and `R5.10` jointly reference `p7_0_experiments.json` + prior receipts, counted below).
  - `dandi_confound_p4_1.json` (`jnwb==0.3.0` / `0.3.1`): **2** items (`R1.2, R2.9`) + **1** joint with `p7_0_experiments.json` (`R5.10`).
  - `vflip_gi_identifiability_p4_1.json` (`jnwb==0.3.0`): **1** item (`R2.7`).
  - `tort2010_replication_raw.json` (post-`0.3.2` dev tree): **1** item (`R3.1`).
  - `worked_examples_summary.json` (`jnwb==0.3.3`): **1** item (`R5.8`) + **1** joint with `p7_0_experiments.json` (`R4.2`).
  - `agentic_benchmark_results.json` / `challenge_benchmark_results.json` (`jnwb==0.3.0`): **1** item (`R6.10`).
  - **Total historical receipts:** `12 + 2 + 1 + 1 + 1 + 1 + 1 + 1 = 20` (exact; `40 + 20 = 60`).
- **Independence from main-text case studies:** **41/60** items are standalone checks not reported in the three deep-dive case studies (40 live + `R1.1`); **19/60** items summarize or cross-reference the deep-dive case studies, worked examples, or the `0.3.0` agent benchmark (`R1.2, R1.7, R2.1–R2.7, R2.9–R2.10, R3.1, R3.6–R3.8, R4.2, R5.8, R5.10, R6.10`).
- **Empirical vs. synthetic/analytical data:** **5/60** items use real neural data (all from public DANDI 000253 `VISpm` Neuropixels excerpt: `R1.2, R1.7, R2.9, R2.10, R5.10`); **54/60** use analytical or synthetic signals/counts; **1/60** (`R6.10`) is the 378-trial software/agent benchmark.

---

## 3. Complete 60-Check Evidence-Type Classification (`R1.1`–`R6.10`)

### 3.1 Summary Cross-Tabulation (Exact Sum = 60)

| Primary Evidence Type | Live (`0.3.3`) | Historical Receipt | Total | Standalone | Case-Study Overlap |
|---|---:|---:|---:|---:|---:|
| Analytical / Closed-Form Oracle | 5 | 1 | **6** | 6 | 0 |
| Synthetic Parameter Recovery | 11 | 4 | **15** | 11 | 4 |
| Stochastic Null Calibration | 6 | 1 | **7** | 6 | 1 |
| Confound & Failure-Boundary Control | 13 | 8 | **21** | 13 | 8 |
| Public Empirical Data (DANDI 000253) | 0 | 5 | **5** | 0 | 5 |
| Algebraic Identity / Contract Guard | 5 | 0 | **5** | 5 | 0 |
| Historical Software Benchmark | 0 | 1 | **1** | 0 | 1 |
| **Total** | **40** | **20** | **60** | **41** | **19** |

### 3.2 Item-by-Item Classification (`R1.1`–`R6.10`)

| ID | Title | Primary Evidence Type | Execution Mode (Source / Version) | Independence | Revision Status |
|---|---|---|---|---|---|
| `R1.1` | Analytical AR(1) Welch PSD | Analytical / Closed-Form Oracle | Historical (`p7_0_experiments.json`, `0.3.3`) | Standalone | Original `p8.0` |
| `R1.2` | MNE-Python Welch parity (DANDI LFP) | Public Empirical Data (DANDI 000253) | Historical (`dandi_confound_p4_1.json`, `0.3.0`) | Case-Study Overlap | Original `p8.0` |
| `R1.3` | Multitaper variance reduction (AR(1)) | Synthetic Parameter Recovery | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R1.4` | Morlet wavelet energy norm & peak recovery | Analytical / Closed-Form Oracle | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R1.5` | Aperiodic 1/f exponent recovery | Analytical / Closed-Form Oracle | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R1.6` | Knee-spectrum vs fixed-mode bias | Confound & Failure-Boundary Control | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R1.7` | Decibel estimand divergence (DANDI LFP) | Public Empirical Data (DANDI 000253) | Historical (`p7_0_experiments.json`, `0.3.3`) | Case-Study Overlap | Original `p8.0` |
| `R1.8` | Null bias of dB estimands (`Gamma(4,0.25)`) | Stochastic Null Calibration | Live (`jnwb==0.3.3`) | Standalone | Superseded/Corrected (`p8.2`) |
| `R1.9` | Zero-phase vs causal pre-onset leakage | Confound & Failure-Boundary Control | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R1.10` | Line-noise 60/120 Hz notch attenuation | Synthetic Parameter Recovery | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R2.1` | Uniform-gain planted crossover (0.2–0.8) | Synthetic Parameter Recovery | Historical (`p7_0_experiments.json`, `0.3.3`) | Case-Study Overlap | Original `p8.0` |
| `R2.2` | White-noise & AR(1) paired 24-ch null | Stochastic Null Calibration | Historical (`p7_0_experiments.json`, `0.3.3`) | Case-Study Overlap | Original `p8.0` |
| `R2.3` | Gain+1/f tilt CLR leakage (Lemma 2) | Confound & Failure-Boundary Control | Historical (`p7_0_experiments.json`, `0.3.3`) | Case-Study Overlap | Original `p8.0` |
| `R2.4` | Single-band ramp falsification | Confound & Failure-Boundary Control | Historical (`p7_0_experiments.json`, `0.3.3`) | Case-Study Overlap | Original `p8.0` |
| `R2.5` | Smooth profile exchangeability boundary | Confound & Failure-Boundary Control | Historical (`p7_0_experiments.json`, `0.3.3`) | Case-Study Overlap | Original `p8.0` |
| `R2.6` | Paired contact-gain SD sweep (`0–0.6`) | Confound & Failure-Boundary Control | Historical (`p7_0_experiments.json`, `0.3.3`) | Case-Study Overlap | Original `p8.0` |
| `R2.7` | vFLIP-GI 126-multiset bootstrap coverage | Confound & Failure-Boundary Control | Historical (`vflip_gi_identifiability_p4_1.json`, `0.3.0`) | Case-Study Overlap | Original `p8.0` |
| `R2.8` | Synthetic 1D Gaussian dipole CSD recovery | Analytical / Closed-Form Oracle | Live (`jnwb==0.3.3`) | Standalone | Superseded/Corrected (`p8.1–p8.2`) |
| `R2.9` | DANDI 000253 VISpm CSD smoothing | Public Empirical Data (DANDI 000253) | Historical (`dandi_confound_p4_1.json`, `0.3.0`) | Case-Study Overlap | Original `p8.0` |
| `R2.10` | DANDI 000253 VISpm 10-ch LFP vFLIP | Public Empirical Data (DANDI 000253) | Historical (`p7_0_experiments.json`, `0.3.3`) | Case-Study Overlap | Original `p8.0` |
| `R3.1` | Tort (2010) Fig. 8 coupling sweep | Synthetic Parameter Recovery | Historical (`tort2010_replication_raw.json`, post-`0.3.2`) | Case-Study Overlap | Original `p8.0` |
| `R3.2` | Tort (2010) Fig. 10 bimodal PAC vs MVL | Confound & Failure-Boundary Control | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R3.3` | Nonuniform phase-occupancy MVL confound | Confound & Failure-Boundary Control | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R3.4` | Nonsinusoidal sawtooth harmonic PAC | Confound & Failure-Boundary Control | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R3.5` | Shared evoked-transient spurious PAC | Confound & Failure-Boundary Control | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R3.6` | 100-seed low-SNR Rician sweep (Prop. 1) | Confound & Failure-Boundary Control | Historical (`p7_0_experiments.json`, `0.3.3`) | Case-Study Overlap | Original `p8.0` |
| `R3.7` | 2-cond PAC confound: default, caliper & OLS | Confound & Failure-Boundary Control | Historical (`p7_0_experiments.json`, `0.3.3`) | Case-Study Overlap | Original `p8.0` |
| `R3.8` | Non-saturated PAC power curve | Synthetic Parameter Recovery | Historical (`p7_0_experiments.json`, `0.3.3`) | Case-Study Overlap | Original `p8.0` |
| `R3.9` | 2D comodulogram localization & BH-FDR | Synthetic Parameter Recovery | Live (`jnwb==0.3.3`) | Standalone | Superseded/Corrected (`p8.1–p8.2`) |
| `R3.10` | PPC sample-size bias invariance vs PLV | Stochastic Null Calibration | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R4.1` | Imaginary coherency zero-lag immunity | Confound & Failure-Boundary Control | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R4.2` | wPLI lagged VAR(2) vs zero-lag noise | Confound & Failure-Boundary Control | Historical (`worked_examples_summary.json` / `p7_0`, `0.3.3`) | Case-Study Overlap | Original `p8.0` |
| `R4.3` | Coherence derangement bias floor vs N | Stochastic Null Calibration | Live (`jnwb==0.3.3`) | Standalone | Superseded/Corrected (`p8.1`) |
| `R4.4` | Bipolar re-referencing removes common-ref | Confound & Failure-Boundary Control | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R4.5` | Parametric VAR(2) Granger & AIC order | Synthetic Parameter Recovery | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R4.6` | Conditional Granger suppresses driver Z | Confound & Failure-Boundary Control | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R4.7` | Nonparametric spectral Granger | Synthetic Parameter Recovery | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R4.8` | Time-reversed Granger rejects mix | Confound & Failure-Boundary Control | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R4.9` | Phase Slope Index directionality symmetry | Algebraic Identity / Contract Guard | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R4.10` | Nonlinear Transfer Entropy vs linear GC | Synthetic Parameter Recovery | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R5.1` | Causal vs acausal PSTH onset-leakage | Confound & Failure-Boundary Control | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R5.2` | Stimulus-onset Fano factor quenching | Synthetic Parameter Recovery | Live (`jnwb==0.3.3`) | Standalone | Superseded/Corrected (`p8.1`) |
| `R5.3` | Firing-rate dependence of noise corr. | Confound & Failure-Boundary Control | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R5.4` | ISI CV across regular, Poisson, bursty | Synthetic Parameter Recovery | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R5.5` | Refractory-period contamination recovery | Synthetic Parameter Recovery | Live (`jnwb==0.3.3`) | Standalone | Superseded/Corrected (`p8.2`) |
| `R5.6` | Orthogonal-rotation invariance (CKA/dCor) | Algebraic Identity / Contract Guard | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R5.7` | Nested CV unbiasedness on p>>n null | Stochastic Null Calibration | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R5.8` | Synthetic 2D Gaussian RF recovery vs null | Synthetic Parameter Recovery | Historical (`worked_examples_summary.json`, `0.3.3`) | Case-Study Overlap | Superseded/Corrected (`p8.1`) |
| `R5.9` | RF recovery under 20% missing grid cells | Confound & Failure-Boundary Control | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R5.10` | DANDI 000253 Neuropixels grating/period-4 | Public Empirical Data (DANDI 000253) | Historical (`p7_0` / `dandi_confound_p4_1.json`, `0.3.0/0.3.3`) | Case-Study Overlap | Original `p8.0` |
| `R6.1` | Cluster-permutation FWER on AR(1) null | Stochastic Null Calibration | Live (`jnwb==0.3.3`) | Standalone | Superseded/Corrected (`p8.1`) |
| `R6.2` | BH vs BY FDR monotonicity & conservatism | Synthetic Parameter Recovery | Live (`jnwb==0.3.3`) | Standalone | Superseded/Corrected (`p8.1`) |
| `R6.3` | Exact 2^N sign-flip enumeration (N=10) | Analytical / Closed-Form Oracle | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R6.4` | Conditional Poisson unequal exposures | Stochastic Null Calibration | Live (`jnwb==0.3.3`) | Standalone | Superseded/Corrected (`p8.1`) |
| `R6.5` | Clopper-Pearson exact coverage vs Wald | Analytical / Closed-Form Oracle | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R6.6` | MAD-robust bad-channel screening | Synthetic Parameter Recovery | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R6.7` | Non-pooling refusal & mask propagation | Algebraic Identity / Contract Guard | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R6.8` | Pre-logged dB refusal & devour round-trip | Algebraic Identity / Contract Guard | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R6.9` | Deterministic seeded RNG reproducibility | Algebraic Identity / Contract Guard | Live (`jnwb==0.3.3`) | Standalone | Original `p8.0` |
| `R6.10` | 378-trial pre-specified agent benchmark | Historical Software Benchmark | Historical (`agentic_benchmark` / `challenge_benchmark`, `0.3.0`) | Case-Study Overlap | Original `p8.0` |

---

## 4. Preserved Failed & Superseded Checks Ledger (`p8.0 -> p8.1 -> p8.2`)

Every failed, mis-specified, or superseded check discovered during independent review of `p8.0` and `p8.1` is preserved permanently below rather than silently overwritten:

| Check | Revision | Observed Failure / Defect | Root Cause | Resolution in `p8.1`/`p8.2` |
|---|---|---|---|---|
| `R3.9` | `p8.0` | `peak_cell=[2,0]` (missed `[1,1]`), `q=0.220` | Default `amp_bw_hz=10.0` attenuated 7 Hz sidebands; short `T=8s`, `n_surrogates=40`; hardcoded summary | Caught by Sonnet & Opus; superseded in `p8.1` |
| `R3.9` | `p8.1` | `peak_cell=[1,1]`, `MI=0.0003`, `q=0.0224` | Passed on filter leakage under default `amp_bw_hz=10.0` + exact periodic carrier | Fixed in `p8.2` (`amp_bw_hz=26.0`, `0.04` drift -> `MI=0.0658`, `q=0.0149`) |
| `R2.8` | `p8.0` | Reported `"Exact sink contact 6 (true 7)"` | `current_source_density_1d` returns interior contacts `1..N-2` (+1 index offset) | Fixed +1 offset in `p8.1` (`contact 7`, interior `idx 6`) |
| `R2.8` | `p8.1` | Reported `rel. err = 0.00e+00` as analytical | Compared against identical 3-point stencil, not continuous `-sigma*phi''(7)` | Fixed in `p8.2` (reports both `0.00e+00` stencil & `6.0%` continuous truncation) |
| `R1.8` | `p8.0–p8.1` | `Exp(1)` null gave `D_arith = +7.38 dB` | `E[1/P] = +∞` violated finite-moment hypothesis before Eq. 1 | Fixed in `p8.2` (`Gamma(4,0.25)`, finite `E[1/P]=4/3`, `+1.22 dB` vs `+1.25 dB` theory) |
| `R5.2` | `p8.0` | `FF: 2.67 -> 0.00` | Deterministic 4 spikes/trial post-onset had zero variance by construction | Fixed in `p8.1` (stochastic `Binomial(8, 0.5)` -> `3.00 -> 0.50`) |
| `R5.5` | `p8.0–p8.1` | `"planted 10% recovered as 12.6%"` | Adding 10% extra spikes gives true contaminated fraction `0.10/1.10 = 9.09%` | Fixed in `p8.2` (`"planted 9.1% estimated as 12.6%"`) |
| `R5.8` | `p8.0` | `"uniform null rejected (p=0.807)"` | Inverted null-hypothesis phrasing (`p=0.807` fails to reject null) | Fixed in `p8.1` (`"null unit not significant (p=0.807)"`) |
| `R4.3` | `p8.0` | `N=25 (0.002) > N=50 (0.002)` | 3-decimal rounding created apparent tie | Fixed in `p8.1` (4 decimals: `0.0077 > 0.0025 > 0.0016`) |
| `R6.1`, `R6.4` | `p8.0` | Point estimates only (`0.067`, `0.000`) | Small-sample uncertainty omitted; conservative `0/200` not labeled | Fixed in `p8.1` (Clopper-Pearson 95% CIs added) |
| `R6.2` | `p8.0` | `"BH rejects 10"` without checking identity | Did not assert that the 10 rejections were the 10 planted signals | Fixed in `p8.1` (`10/10 planted, 0 null` asserted) |

---

## 5. Independent Read-Only Qualification Verdict

- **Claude Sonnet 5.5 (`claude` CLI, `--permission-mode plan`, 2026-12-19):** **`QUALIFIED_TO_FREEZE`** — confirmed R3.9/R1.8 provenance, exact 40/20 live/historical split, exact 60-row Section 3 arithmetic (`41` standalone / `19` overlap across 7 evidence types), and current-state ledger values; flagged the `11 -> 12` text typo and two line-number citations (all fixed above).
- **Claude Opus 5.5 (`claude` CLI, `--permission-mode plan`, 2026-12-19):** Flagged one provenance precision blocker (`dev@35d0424f` reports `__version__ == "0.3.3"` but includes post-`main@34239c27` changes under `jnwb/` such as `signal_class="generic"`, so reproducing `run_p8_replications.py` requires `dev@35d0424f` rather than PyPI `jnwb==0.3.3`), plus the `11 -> 12` count, `_decibels.py:45` citation, and `_pac.py:709` upper-edge nuance — and confirmed: *"Once that is fixed, along with the 11->12 count and the two citations, p8.2 meets the gate for freezing and moving to Stage 13."*
- **Disposition:** All four items are resolved in this document and in `DECLARATIONS.md`, `PUBLICATION_PACKAGE.md`, `REPRODUCIBILITY.md`, and `p8_2_owner_metadata_decisions.md` without modifying `p8.2@2babce77` scientific content. **Scientific content is hereby FROZEN at `p8.2@2babce77`, and the manuscript transitions cleanly to Stage 13 owner metadata decisions.**
