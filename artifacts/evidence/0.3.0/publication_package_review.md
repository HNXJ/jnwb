VERDICT: ACCEPT

# JNWB 0.3.0 Publication Package & Collective-Learning Transfer Audit

**Auditor:** Independent non-writer subagent  
**Target workspace:** `/mnt/e/repos/_jnwb_w1` (`HEAD == 55286ff49279b8c585c43b99e0d6ec533d0cd369`, pinned `jnwb==0.3.0` / `9a9e2833`)  
**Transfer clones:** `/home/hamm/.cache/claude-tmp/_jynx_jnwb_030` (`_temp_jnwb_030_findings` at `f066a0cc`), `/home/hamm/.cache/claude-tmp/_ocma_jnwb_030` (`_temp_jnwb_030_findings` at `b7e339a2`)

---

## 1. Frozen Manuscript & Evidence Integrity

- `git -C /mnt/e/repos/_jnwb_w1 diff 55286ff4 -- jnwb/ tests/ artifacts/manuscript/main.tex artifacts/manuscript/main.md artifacts/manuscript/scripts/benchmark/ artifacts/manuscript/scripts/challenge/ artifacts/manuscript/results/` returned **empty** (exit code `0`).
- `git status --short` shows only `.gitignore` modified and the five new publication-package deliverables (`supplement.tex`, `supplement.md`, `REPRODUCIBILITY.md`, `DECLARATIONS.md`, `PUBLICATION_PACKAGE.md`) untracked.

## 2. Numerical Reconciliation & Protocol Digests

All figures, counts, contrasts, confidence intervals, and p-values in `supplement.tex`, `supplement.md`, `REPRODUCIBILITY.md`, `DECLARATIONS.md`, and `PUBLICATION_PACKAGE.md` reconcile exactly against the six frozen JSON receipts:

- **Worked examples (`worked_examples_summary.json`):** `WE1` (297 units, 125 trials, 100 valid orientations, Unit 3, 9,038 spikes, 71.52 Hz baseline vs. 78.80 Hz evoked peak, 0 clusters, $p = 1.0$), `WE2` (CSD sink ch. 12 at 75.0 ms, `vflip2` $11 \to 13$, `vflip_gi` $13 \to 13$ and `False`/`None` null), `WE3` (RF1 `(1.56, -1.02)` deg, $R^2=0.994$, $p=0.0033$; RF2 `(2.15, -0.49)` deg, overlap `0.959`; null $p=0.807$; MNE PSD `20.0 Hz`), and `WE4` (`wpli` mean `0.759`, peak `0.939` at `29.30 Hz`; Granger $X \to Y = 0.416$ nats, $p_{\text{raw}}=0.0099$, $p_{\text{FDR}}=0.0198$ vs. $Y \to X = 0.00018$ nats, $p_{\text{FDR}}=0.1188$) match.
- **Experiment 1 (`agentic_benchmark_analysis.json`, `confirmatory_audit.json`):** 18 tasks, 162 executions, `$11.50` actual spend, 0 isolation violations. Exact $2^{18}$ sign-flip contrasts (`C2 - C0` $+0.093$, `C1 - C0` $+0.074$, `C2 - C1` $+0.019$, all $p_{\text{Holm}} = 1.000$; USD cost contrasts `+$0.032`, `+$0.078`, `-$0.045`, all $p_{\text{Holm}} = 0.00014$), 15 non-1.0 executions (`9` `T04` `NaN`-onset oracle with `-0.0278`/arm shift and `0.000` contrast bias, `3` `T09` `C0` cluster-thresholding, `3` working-directory write errors), and `n = 17` sensitivity (`C0=0.902`, `C1=0.980`, `C2=1.000`, $p_{\text{Holm}}=1.000$) all match.
- **Experiment 2 (`challenge_benchmark_analysis.json`, `exploratory_exp2_diagnostics.json`):** 12 tasks, 216 executions, `$7.00` actual Anthropic spend (`$7.00274`), 0 isolation violations, `CH12` `18/18` reproducibility. Pooled accuracy (`C0=0.823`, `C1=0.832`, `C2=0.822`; `C2 - C0 = -0.1 pp`, 95% CI `[-6.6, +7.4] pp`, $p_{\text{Holm}}=1.000$), per-model exact $2^{12}$ contrasts, Anthropic USD cost contrasts (`claude-sonnet-5-5` `C2 - C1 = -$0.0275`, $p_{\text{Holm}}=0.0107$; `claude-haiku-5-5` `C2 - C1 = +$0.0023`, $p_{\text{Holm}}=0.0039$), and the 3 separated Gemini estimands (unconditional `0.670 / 0.667 / 0.625`, JSON completion `17/24` / `16/24` / `15/24`, timeouts `7/24` / `10/24` [incl. 2 JSON-before-timeout] / `9/24`, exploratory conditional `0.946 / 1.000 / 1.000`, tokens `6.51M / 17.40M / 15.90M`) all match.
- **Inventory (`inventory_030.json`):** 115 mutation-verified primitives, 46 declarative contracts, 46 typed scientific invariants match `supplement.{tex,md}` S4.
- **Frozen protocol SHA-256 digests (`REPRODUCIBILITY.md`):** All 8 digests match `challenge_benchmark_analysis.json`, `exploratory_exp2_diagnostics.json`, and live `sha256sum` output on disk.

## 3. Firewall, Holds, Jargon & Statistical Wording

- **Internal jargon:** `grep` across all five publication-package files found zero internal harness jargon (`jarness`, `pree`, `gdss`, `todo_stack`, `open_stack`, `fact_stack`, `harness_gate`, `release_gate`, `fact-action`, `jchat`, `keeper`, `vlix`, `vmac`).
- **B1/B2 empirical firewall:** Explicitly preserved in `DECLARATIONS.md` (§2, §5) and `REPRODUCIBILITY.md` (§3); only the public DANDI 000253 excerpt and seeded synthetic datasets are used.
- **Author placeholder & owner holds:** `HN` (`#001`) preserved across `supplement.tex`, `supplement.md`, `DECLARATIONS.md`, and `PUBLICATION_PACKAGE.md`; Stage 10 (methodological lock), Stage 13 (authorship/declarations), and Stage 15 (submission) are explicitly marked owner-held.
- **Calibrated statistical wording:** Uses "neither superiority nor equivalence", "hypothesis of model-conditioned intervention utility" (without claiming a significant interaction), separates the 3 Gemini estimands with selection-bias flags, and restricts USD cost reporting to metered Anthropic CLI runs.

## 4. Jynx & OCMA Collective-Learning Transfers

- **`HNXJ/jynx` (`f066a0cc`):**
  - `knowledge/notes/jnwb_030_model_conditioned_efficiency_reliability_2026-12-13.md`: Accurately retains Exp. 1 and Exp. 2 scopes, null primary contrasts (`p_holm=1.000`), Sonnet (`-40.4%` Exp. 1, `-21.4%` Exp. 2) vs. Haiku (`+42.4%` cost, `+46.4%` latency) efficiency trade-offs, separated Gemini estimands, cross-family harness/timeout confounds, and `T04`/`T09`/`CH12` receipts.
  - `knowledge/scrolls/portfolio_scrolls.jsonl`: Last line parses as valid JSON (`event_id: scroll-jnwb-20261213-exp2-model-conditioned-efficiency`), with `"gemini_usd": null`, `"visibility": "public"`, and accurate Anthropic USD totals (`11.5`, `7.0`, `18.5`).
- **`HNXJ/ocma` (`b7e339a2`):**
  - `evidence/ocma1_cross_project/JNWB_030_MODEL_CONDITIONED_EFFICIENCY_AND_RELIABILITY_2026-12-13.md`: Accurately retains non-pooled study scopes, 8 frozen protocol digests, Stage 10/13/15 owner holds, model-conditioned telemetry, 3-estimand Gemini separation, confounds, and OCMA methodological implications.
