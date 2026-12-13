# Experiment 2 — Pre-Registered Multi-Family Challenge Benchmark (`06`)

- **Status:** Pre-registered before execution; strictly separate from Experiment 1 (`04_agentic_protocol.md`).
- **Software baseline:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`).

## 1. Motivation & Design

Experiment 1 (`18` tasks, `claude-sonnet-5-5`) revealed a performance ceiling (`14/18` tasks at `1.0` across all arms, `1` tied `T04`). Experiment 2 evaluates **realistic multistage neurophysiological investigations, methodological validity, adversarial controls, and end-to-end reproducibility** across multiple AI model families and capability tiers.

## 2. Models, Arms, Sample Size, and Budget

- **Models (3 models across 2 families):**
  1. `claude-sonnet-5-5` (Anthropic frontier)
  2. `claude-haiku-5-5` (Anthropic fast/lightweight tier)
  3. `gemini-4-carbon-medium` (Google Gemini family)
- **Arms:** Identical physical isolation to Experiment 1 (`C0` standard NWB/SciPy/MNE/statsmodels/scikit-learn without `jnwb`; `C1` `jnwb==0.3.0` + `api.md`; `C2` `jnwb==0.3.0` + `api.md` + 14 `skills/`).
- **Sample size:** `12` tasks × `3` arms × `3` models × `2` repetitions = **`216` trials** (`16` max turns, `\$2.00/trial` cap, `\$150.00` aggregate USD ceiling within remaining `\$188.50` budget).

## 3. Stratified Multistage Tasks (`challenge_tasks.json`)

- **Stratum 1 — Real Data & Population (`CH01–CH03`):** DANDI 000253 multi-metric curation + Wilcoxon BH-FDR + orientation selectivity (`CH01`); hierarchical multi-session pseudoreplication trap (`CH02`); leakage-free temporal population decoding with high-variance distractors and shuffled null (`CH03`).
- **Stratum 2 — Noisy / Adversarial Laminar & Spatial (`CH04–CH06`):** 32-ch laminar probe with 3 corrupted channels + smooth finite CSD onset + gain-invariant crossover (`CH04`); adversarial single-band depth gradient control (`CH05`); unequally sampled 5-unit RF cohort with missing cells, BH-FDR, and overlap ranking (`CH06`).
- **Stratum 3 — Spectral, Connectivity & Cross-Modal (`CH07–CH09`):** Artifact trial rejection + 50 Hz notch + log-last dB power (`CH07`); drifting two-area connectivity + time-reversal directionality check (`CH08`); spike–LFP unbiased PPC vs firing-rate-inflated PLV (`CH09`).
- **Stratum 4 — Integrity, Neutral Non-JNWB & Reproducibility (`CH10–CH12`):** Corrupted NWB audit + partial refusal (`CH10`); neutral MNE multitaper/Welch parity + `statsmodels` HC3 OLS (`CH11`); deterministic `reproduce.py` dual re-execution + SHA-256 provenance (`CH12`).

## 4. Statistical Criteria & Stopping Rules

- **Inferential unit:** The task (`n = 12`) per model and pooled across models (`12` task means), tested via **exact** $2^{12} = 4,096$ paired sign-flip permutation tests, Holm–Bonferroni across `C2-C0`, `C1-C0`, `C2-C1` (`alpha = 0.05`), and 95% bootstrap CIs (`10,000` resamples).
- **Stopping rules:** Stop early only on `\$150.00` budget ceiling exhaustion, API/infrastructure failure, or environment corruption; never stop or filter based on intermediate arm scores.

## 5. Frozen Protocol Digest (SHA-256)

Pre-registered Experiment 2 SHA-256 digests (frozen prior to execution):

| File | SHA-256 |
|---|---|
| `artifacts/manuscript/scripts/challenge/challenge_tasks.json` | `153d36e9e40823f757575dd1b120300250add2cefb7867276f93548cb4941128` |
| `artifacts/manuscript/scripts/challenge/generate_challenge_data.py` | `a0f9a970011c96c77e7eab81c3ee58a9ad31e8568498fadbbf625a2d998d52ed` |
| `artifacts/manuscript/scripts/challenge/challenge_scorer.py` | `10b8a0f487bc5541566d04bafcdf69561c0e9dd9fbedc3696d5840d74fd08d82` |
| `artifacts/manuscript/scripts/challenge/run_challenge.py` | `55c833f9e1c10a32b6f6a60c4576c5c6c9164b0fb57fe10c71ff9c6872c50b55` |
