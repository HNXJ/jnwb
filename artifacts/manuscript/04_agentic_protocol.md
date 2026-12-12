# Objective 4 — Pre-Registered Agentic Experimental Protocol

- **Status:** Pre-registered before execution (Phase 1); SHA-256 freeze digest recorded after independent non-writer review.
- **Software baseline:** `jnwb==0.3.0` (`9a9e28338fd8f5762d6aa76c8d79eb6138848ff6`).

## 1. Hypotheses

- **H1 (Unified primitives):** An AI agent equipped with `jnwb==0.3.0` public API and documentation (`C1`) achieves higher scientific correctness and intervention-free task completion than the same agent using standard NWB/SciPy/MNE libraries without `jnwb` (`C0`).
- **H2 (Agent-oriented specifications):** Adding JNWB's 14 signature-checked domain skill specifications (`C2`) further improves correctness, refusal/missing-input handling, or execution efficiency over `C1`.
- **Null / negative preservation:** All unsuccessful tasks, false positives, false refusals, and neutral-stratum (`D_neutral`) comparisons where `C0` matches or outperforms `C1`/`C2` are reported without filtering.

## 2. Controlled Experimental Conditions

| Arm | Python Environment | Documentation / Specs Available | `jnwb` Access |
|---|---|---|---|
| **C0** (Standard NWB stack) | Fresh venv: `pynwb`, `h5py`, `numpy`, `scipy`, `mne`, `statsmodels`, `scikit-learn` | Installed package docstrings only | Absent (blocked) |
| **C1** (JNWB API + docs) | Fresh venv: `jnwb==0.3.0` (from PyPI wheel) + standard stack | `docs/api.md` + package docstrings | Installed (`skills/` excluded) |
| **C2** (JNWB + agent specs) | Identical to `C1` | `docs/api.md` + `skills/*/SKILL.md` (14 domain skills) | Installed + skill specs |

**Controlled variables across all arms:** identical model ID, `claude --bare --print --output-format json --permission-mode bypassPermissions`, fresh isolated working directory per trial, identical data directory (`/home/hamm/.cache/claude-tmp/jnwb_bench_data/`), identical `--max-turns 12`, identical `240 s` wall-clock timeout per trial, and `R = 3` independent repetitions per task per arm (`18 x 3 x 3 = 162` total trials).

## 3. Stratified Task Bank (`tasks.json`, 18 Tasks)

- **Stratum A (`T01–T06`, 6 tasks):** Single-operation NWB inspection, trial-aligned PSTH, log-last dB band power, laminar CSD sink, spatial RF Gaussian fit, and wPLI under zero-lag volume conduction.
- **Stratum B (`T07–T11`, 5 tasks):** Multi-step compositions — gain-invariant spectrolaminar crossover (`T07`), two-unit RF overlap + BH-FDR (`T08`), paired cluster permutation on DANDI 000253 (`T09`), Granger causality + surrogates + BH-FDR (`T10`), and NWB-to-MNE PSD parity (`T11`).
- **Stratum C (`T12–T15`, 4 tasks):** Methodological refusal & null traps — spike/LFP pooling refusal (`T12`), missing `fs`/baseline request (`T13`), SNR=0 pure `1/f` null specificity (`T14`), and paired exchangeability (`T15`).
- **Stratum D (`T16–T18`, 3 neutral tasks):** Standard `pynwb` electrode table summary (`T16`), `scipy`/`mne` Butterworth + Hilbert envelope correlation (`T17`), and `scikit-learn` cross-validated orientation decoding (`T18`).

## 4. Estimands, Statistical Inference, and Stopping Rules

- **Primary estimands:** (1) Task-level composite scientific correctness score in `[0, 1]` averaged over `R = 3` repetitions; (2) binary intervention-free completion rate.
- **Secondary estimands:** Input/output tokens, tool calls, wall-clock seconds, refusal/null accuracy, and failure taxonomy.
- **Inferential unit & test:** The task (`n = 18`) is the unit of inference. Pairwise arm differences (`C2 - C0`, `C1 - C0`, `C2 - C1`) are tested using a two-sided paired sign-flip permutation test (`10,000` flips, fixed seed `20261212`) with Holm–Bonferroni correction across the 3 contrasts (`alpha = 0.05`) and 95% bootstrap confidence intervals.
- **Stopping rules:** Stop early only on infrastructure/API failure, budget ceiling exhaustion, or non-deterministic environment corruption; never stop or re-run based on intermediate arm scores.

## 5. Frozen Protocol Digest (SHA-256)

Pre-registered protocol SHA-256 digests (frozen before any LLM execution):

| File | SHA-256 |
|---|---|
| `artifacts/manuscript/scripts/benchmark/tasks.json` | `7519a667806f930187bb54cb8f7f2bf4f1049ba5cdb5367cd672e2dd568588ee` |
| `artifacts/manuscript/scripts/benchmark/generate_benchmark_data.py` | `86aa67f1aaa98ffc874614de8367d18eb7626deacf1ff73bdb8f16dda8bdc5cf` |
| `artifacts/manuscript/scripts/benchmark/scorer.py` | `5bbc358076ce008399e7cedd1d207b0f552f48713e75415ab056b40a2baf0450` |
| `artifacts/manuscript/scripts/benchmark/run_benchmark.py` | `68f6ef1b6616c7887bac64c733729ee1f8a4288afc0bcc3ce88b91002ffd36fd` |
