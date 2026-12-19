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
