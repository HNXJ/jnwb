# JNWB Manuscript `p7.0`–`p7.2` — Independent Claude 5.5 (High) Peer Review Panel

Read-only peer reviews conducted via `agy --mode plan --add-dir /mnt/e/repos/_jnwb_w1 --print` (`read_file` only; zero code execution or edits; blank author/affiliation/acknowledgement fields held per Stage 13).

## Score Trajectory (`100 = "flawless; publish now"`)

| Version | Claude Sonnet 5.5 (High) | Claude Opus 5.5 (High) | Key Milestone |
|---|---:|---:|---|
| `p6.0@13190f2e` | **61/100** (MAJOR REVISION) | **62/100** (MAJOR REVISION) | Baseline audit exposing PAC/laminar/receipt gaps |
| `p7.0` (Round 1) | **56/100** (MAJOR REVISION) | **54/100** (MAJOR REVISION) | Exposed `.crossover_contact` script bug & stale Fig 2D |
| `p7.1` (Round 2) | **78/100** (MINOR / borderline major) | **71/100** (MAJOR REVISION) | Fixed `run_p7_experiments.py` & Fig 2D; exposed text/JSON drift & missing PAC/gain comparators |
| `p7.2` (Round 3) | **81/100** (MINOR REVISION) | **76/100** (borderline MAJOR REVISION) | Zero/near-zero numerical parity errors; all math verified clean |
| `p7.3` (Round 4) | **87/100** (MINOR REVISION) | **79/100** (MINOR REVISION) | PAC power curve, per-trial $z$ reconciliation, exact-paired gain-SD sweep |
| `p7.4` (Round 5) | **82/100** (MINOR REVISION) | **85/100** (MINOR REVISION) | Shipped Chebyshev `0.5` default evaluated, non-saturated PAC power curve ($\Delta\chi \in \{0.05, 0.10, 0.20, -0.10\}$), Fig 3C 95% CIs; 100% digit-for-digit parity (`a5233f30...`) |
| `p7.5` (Round 6) | **88/100** (MINOR REVISION; *"mid-90s"* after wording fixes) | Quota-interrupted (*"JSON matches main text on every value"*) | Added Subsection 2.1 Reference Research Workflows (9-step dual-gate closed-loop protocol), Fig 2 (`fig_standard_workflows`), Fig 2C overlap fix, Listing 1 finite-orientation filter |
| **`p7.6` (Round 7, FINAL)** | **93/100 (ACCEPT)** (`agy`) | **96/100 (ACCEPT)** (`claude` CLI fallback; `agy` Opus quota-exhausted) | **100% planar `fig_standard_workflows` (zero edge crossings + colored swatches), Fig 2C spacing polish, Supplement Note S1 version provenance, all `p7.5` wording fixes verified clean** |

## `p7.2` Category Breakdown (`p7_0_experiments.json` SHA-256 `041516fe84ae0f93...`)

| Category | Max | Sonnet 5.5 High | Opus 5.5 High |
|---|---:|---:|---:|
| Neuroscience Relevance | 20 | 16 | 15 |
| Math & Stats | 25 | 21 | 20 |
| Experiments & Controls | 20 | 16 | 15 |
| Claim–Evidence Parity | 15 | 13 | 11 |
| Reproducibility & Usability | 10 | 8 | 8 |
| Writing & Visuals | 10 | 7 | 7 |
| **Total** | **100** | **81/100** | **76/100** |

## Convergent Remaining Gaps Identified by Both Reviewers

1. **PAC power analysis & surrogate-$z$ reconciliation (Major):** Both reviewers note that Exp A currently evaluates only Type I error (false positives) without a true-coupling-difference ($\Delta\chi > 0$) power curve comparing `stratify_trials_by_power` (which discards 52–65% of trials), per-trial surrogate-$z$, and OLS $\log(\mathrm{MI})$ regression; both also ask to reconcile pooled `unmatched_z_ratio = 1.05` against per-trial `type1_error_unmatched_z_mw = 97%` (two different $z$ statistics) and to headline paired Wilcoxon alongside Mann–Whitney, report caliper `1.00`, and disclose the shipped default (`max_z_distance=0.5`, Chebyshev).
2. **Paired random-gain dose-response & `ap_phase` reporting (Major):** Uniform and random-gain planted arms used different base noise draws; both reviewers request paired base probes across a gain-SD sweep ($\sigma_g$) plus reporting `ap_phase` random-gain TPR/$\pm 2\text{c}$ and plotting random-gain localization.
3. **Structural ceiling on Neuroscience Relevance (15–16/20):** Both reviewers note that real empirical data remain a single DANDI 000253 session with a partial-depth 10-channel LFP probe lacking histological ground truth, capping Neuroscience Relevance at ~15–16/20 unless a second public dataset with ground-truth laminar/PAC data is added.
4. **Targeted visual & minor fixes:** Fig 2C label occlusion, Fig 3C clipped `(Uniform)` title, range typo `1.35–2.31c` -> `1.27–2.31c`, Table S7 `Proposition 1–2` -> `Lemma 1–2`, Welch effective-DOF derivation (`5.2%` vs `5.61%`), and swap-statistic wording.


---

## p8.0 -> p8.1 -> p8.2 Cross-Domain 60-Item Validation & Replication Compendium (2026-12-19)

**Scope:** Added a 6 x 10 = 60 cross-domain validation and replication compendium across 6 core method families (40 live under `jnwb==0.3.3` + 20 linked to frozen versioned receipts `0.3.0`--`0.3.3`, including 5 public-data checks on DANDI 000253), main-text highlights (`Section 6`, `Table tab:rep60`, `fig6_replications_highlights.{pdf,png}`), and machine-generated Supplementary Note S7 (`Tables S16--S21`, `R1.1--R6.10`) archived in `artifacts/manuscript/results/p8_0_replications.json` (`git_head=35d0424f`, SHA-256 `b124a279ed03cf25...`). Zero author/personal/institutional metadata; zero internal harness vocabulary.

| Revision | Reviewer (Model & Mode) | Verdict | Score | Key Verification / Fixes |
|---|---|---|---:|---|
| `p8.0` | Claude Sonnet 5.5 (`claude` CLI, `--permission-mode plan`) | MINOR_REVISION | 86/100 | Flagged R3.9 peak mismatch, 40/20 live/frozen provenance split, R5.8 wording, Abstract "four"->"five", R5.2 deterministic Fano=0.00, Clopper-Pearson wording, R4.3 rounding |
| `p8.0` | Claude Opus 5.5 (`claude` CLI, `--permission-mode plan`) | MINOR_REVISION | 84/100 | Independently flagged R3.9, R2.8 interior-contact +1 offset, 40/20 split, R5.2 Fano, Clopper-Pearson, R6.1/R6.4 CIs, R6.2 planted-signal check |
| `p8.1` | Claude Sonnet 5.5 (`claude` CLI, `--permission-mode plan`) | **ACCEPT** | **93/100** | Confirmed all 13 fixes (`24/24` p7 parity, `71/71` p8 parity, 0 warnings / 0 overfull hboxes) |
| `p8.1` | Claude Opus 5.5 (`claude` CLI, `--permission-mode plan`) | MINOR_REVISION | 91/100 | Confirmed all 13 fixes; flagged R3.9 `amp_bw_hz=26.0` sideband width, R2.8 stencil vs continuous truncation, R1.8 finite-moment Gamma(4,0.25), R5.5 9.1% planted fraction, Fig 6F label alignment, two-commit `git_head` provenance |
| `p8.2` | Claude Opus 5.5 (`claude` CLI, `--permission-mode plan`) | **ACCEPT** | **95/100** | Confirmed all 7 fixes (`R3.9` MI `0.0658`, `q=0.0149`; `R1.8` `+1.22 dB` vs `+1.25 dB` theory; `R2.8` `0.00e+00` stencil / `6.0%` continuous; `git_head=35d0424f`; `71/71` parity PASS) |
