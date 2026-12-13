# Manuscript Declarations

**Manuscript:** *JNWB: Enabling Agentic Analysis of Neurodata Without Borders*  
**Pinned software release:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`)

---

## 1. Authorship and Contributorship
- **Author identifier:** `HN` (`#001`).
- **Owner-held finalization:** Full author names, affiliations, ORCID identifiers, CRediT roles, and corresponding-author contact details remain reserved for owner finalization at Stage 13/15.

## 2. Code and Data Availability
- **Software:** `jnwb==0.3.0` is published on PyPI (`pip install jnwb==0.3.0`) and archived under tag `v0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`) in `https://github.com/HNXJ/jnwb`.
- **Experimental data:** Worked example `WE1` and benchmark tasks `T09`/`CH01` use the public DANDI Archive dataset `000253` excerpt bundled at `examples/data/dandi000253_excerpt.nwb`. All remaining worked examples and benchmark datasets are deterministically generated from seeded synthetic scripts (`run_worked_examples.py`, `generate_benchmark_data.py`, `generate_challenge_data.py`).
- **Benchmark artifacts:** Frozen task banks, scorers, analysis outputs, and exploratory diagnostic receipts are preserved in `artifacts/manuscript/`.

## 3. Pre-Registration and Statistical Reporting Transparency
- Experiment~1 (`18` tasks, `162` executions) and Experiment~2 (`12` tasks, `216` executions) were pre-registered and frozen by SHA-256 digest before execution (`04_agentic_protocol.md`, `06_challenge_protocol.md`), and were analyzed strictly separately on their respective task-level units of inference (`n = 18` and `n = 12`).
- Primary accuracy endpoints use unconditional task-clustered means, exact paired sign-flip tests, task-clustered bootstrap confidence intervals, and Holm--Bonferroni multiplicity correction.
- Post-hoc audits (`T04` undefined-onset `NaN` oracle in Experiment~1) and exploratory diagnostics (conditional-on-completion Gemini accuracy in Experiment~2) are explicitly labeled as post-hoc/exploratory and do not alter or replace the frozen primary endpoints.
- All null primary contrasts, timeouts, path/execution failures, and estimator caveats (`vFLIP2` gain sensitivity, CSD onset `NaN` boundary) are reported without selective omission.

## 4. AI and Computational Tooling Disclosure
- **Evaluated AI systems:** `claude-sonnet-5-5` (`claude` CLI) in Experiment~1 and Experiment~2; `claude-haiku-5-5` (`claude` CLI) and `gemini-4-carbon-medium` (`agy` CLI) in Experiment~2.
- **Manuscript preparation:** AI coding and auditing assistants were used under human direction for benchmark orchestration, offline numerical verification, LaTeX typesetting, and independent consistency auditing; all scientific claims, methodological lock, authorship, and submission decisions remain human-held.

## 5. Competing Interests, Funding, and Ethics
- **Competing interests:** `[Owner to confirm/finalize at Stage 13/15: expected none declared beyond open-source maintenance of jnwb]`.
- **Funding:** `[Owner to insert funding acknowledgments at Stage 13/15]`.
- **Ethics & data boundary:** No new human or animal experiments were conducted for this study, and no unpublished private empirical datasets were used.
