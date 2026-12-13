# Manuscript Declarations (`p4.1`)

**Manuscript:** *JNWB: Enabling Agentic Analysis of Neurodata Without Borders*  
**Pinned software release:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`)

---

## 1. Authorship and Contributorship
- **Author identifier:** `HN` (`#001`).
- **Owner-held finalization:** Full author names, affiliations, ORCID identifiers, CRediT roles, and corresponding-author contact details remain reserved for owner sign-off prior to submission.

## 2. Code and Data Availability
- **Software:** `jnwb==0.3.0` is published on PyPI (`pip install jnwb==0.3.0`) and archived under tag `v0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`) in `https://github.com/HNXJ/jnwb`.
- **Experimental data:** All real-data analyses in Section 2 (`run_public_nwb_workflow.py`, `audit_public_nwb_workflow_p3.py`, `audit_dandi_p4_1.py`), `WE1`, and benchmark tasks `T09`/`CH01` use the public CC-BY-4.0 DANDI Archive dataset `000253` v0.240503.0152 (`doi:10.48324/dandi.000253/0.240503.0152`) bundled at `examples/data/dandi000253_excerpt.nwb`. All remaining analyses use seeded synthetic generators or the disjoint `vflip_gi_calibration_raw.json` calibration stream.
- **Benchmark & adjudication artifacts:** Frozen task banks, bundled oracles (`artifacts/manuscript/results/adjudication_p4_1/oracles_exp1.json`, `oracles_exp2.json`), raw/analysis outputs, and full `p4.1` dual-rater blinded adjudication artifacts (`packet.json`, `key.json`, `rubric_and_prompt.md`, `rater_configs.json`, `verdicts_rater1_gemini.json`, `verdicts_rater2_sonnet.json`, `adjudication_summary_p4_1.json`, `manifest_sha256.json`) are preserved in `artifacts/manuscript/`.

## 3. Pre-Registration, Developer Authorship, and Statistical Transparency
- Experiment 1 (`18` tasks, `162` executions) and Experiment 2 (`12` tasks, `216` executions) were pre-registered and frozen by SHA-256 digest prior to execution and analyzed strictly separately on their task-level units of inference (`n = 18` and `n = 12`).
- Both task banks were authored by the toolbox developers. Benchmark limitations—including the Exp. 1 sign-flip attainability floor ($n_{\mathrm{nz}} = 2$, minimum achievable two-sided exact $p = 0.500$), discrete bootstrap intervals, `T04` `NaN` oracle, `T09` alternative-threshold penalty, Exp. 2 non-timeout rubric sensitivity, 18-contrast Holm multiplicity sensitivity, and model-by-harness confounding (`claude` vs. `agy`)—are disclosed explicitly.
- Exploratory dual-rater blinded adjudication is separated from preregistered primary endpoints. Oracle reference values were visible to both blinded raters (`Gemini` Rater 1 and isolated `claude-sonnet-5-5` Rater 2) so alternative valid implementations could be checked for numerical equivalence; arm, model, and frozen score were stripped (`zero_forbidden_token_leaks = true`).
- Exploratory conditional-on-completion Gemini accuracy is flagged as selection-biased and does not replace the primary unconditional endpoint.

## 4. AI and Computational Tooling Disclosure
- **Evaluated AI systems:** `claude-sonnet-5-5` (`claude` CLI) in Experiment 1 and Experiment 2; `claude-haiku-5-5` (`claude` CLI) and `gemini-4-carbon-medium` (`agy` CLI) in Experiment 2.
- **Blinded adjudication raters (`p4.1`):** Google Gemini (`gemini-4-pro-preview`, inherited host session model in a read-only environment) and Anthropic `claude-sonnet-5-5` (`Rater 2`, isolated `claude` CLI `--effort medium --permission-mode plan` in a directory containing only `rubric_and_prompt.md` and `packet.json`). Neither rater is cross-family-independent for its own model family (`gemini-4-pro-preview` vs. Exp. 2 `gemini-4-carbon-medium`; `claude-sonnet-5-5` vs. Exp. 1/2 `claude-sonnet-5-5`).
- **Manuscript preparation:** AI coding and auditing assistants were used under human direction for benchmark orchestration, offline numerical verification, LaTeX typesetting, and independent referee auditing; all scientific claims, methodological lock, authorship, and submission decisions remain human-held.

## 5. Competing Interests, Funding, and Ethics
- **Competing interests:** `[Owner to confirm/finalize prior to submission: expected none declared beyond open-source maintenance of jnwb]`.
- **Funding:** `[Owner to insert funding acknowledgments prior to submission]`.
- **Ethics & data boundary:** No new human or animal experiments were conducted for this study, and no unpublished private empirical datasets were used.
