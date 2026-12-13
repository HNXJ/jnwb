# Adversarial Claude Opus 5.5 (`--effort high`) Re-Verification Receipt — JNWB `p4.1`

**Model:** `claude-opus-5-5` (`--effort high`, `--permission-mode plan`, `--disallowedTools Edit,Write,NotebookEdit`)  
**Date:** 2026-12-13  
**Wall time / Cost:** `144.66 s` / `$1.35` (`GIT: unchanged`)  

VERDICT: ACCEPT

Every fix on your list matches its source data on the working tree (HEAD `8cff6a88` plus the uncommitted p4.1 changes). Three small issues remain. None changes a conclusion, so per AGENTS.md §11 they belong in the todo stack, not a re-review.

**RESULT**

| Item | Status | What I checked against |
|---|---|---|
| Table S4 latency and cost p-values | Fixed | `supplement.tex:187-190` matches `benchmark_methodological_audit_p2.json:1505-1612`. Sonnet latency C2−C1 is 0.87109/0.87109/1.0, Haiku latency is 0.00732/0.02197/0.03662, and both cost rows match too. |
| B2 (adjudication manifest) | Fixed | `sha256sum` of all 9 files equals every entry in `manifest_sha256.json`. `rater_configs.json` holds the Rater 1 metadata. |
| M1 (rater disclosure) | Fixed | `main.tex:138` matches `adjudication_summary_p4_1.json`: 77.6%, κ 0.5629, MAE 0.0945, per-stratum 71.4/91.7/75.0, valid counts 26/12, 24/22, 12/9. The "~92% unaudited" figure holds: jq finds 147 + 153 = 300 outputs scored 1.0 (and 12 + 37 = 49 below 1.0, which matches stratum A), so 276/300 = 92.0% were not audited. The Sonnet same-family caveat is in `main.tex:138` and `DECLARATIONS.md:25`. |
| M3 (ablation framing) | Fixed | `main.tex:94` matches the script (`vflip_gi_identifiability_p4_1.py:285-293`): ar1 0.85, bands 15–35/65–85, M = 60 draws for each of 16 z0 values. The JSON gives 3.0 → 2.0 contacts, white noise with unequal bands 2.5, white noise with equal bands 2.0. The generator's φ = exp(−1/(1000·0.03)) ≈ 0.967 (`jnwb/testing/synth.py`, default `tau_s=0.03`, `fs=1000`). |
| M4 (two-seed stability) | Fixed | `"54/64"`, 0.84375 and max cell difference 1 are in the JSON. The text says results are evaluated against Seed A. |
| M7 (band search disclosure) | Fixed | `main.tex:84` comes directly after the equation `eq:vflip_gi` and discloses the 4–70 / 40–150 Hz adaptive search. |
| Min4 (host paths) | Fixed | No `/home/hamm` or `/mnt/` path remains in the p4.1 scripts, REPRODUCIBILITY, DECLARATIONS, the .tex files or the adjudication folder. The only hit is the forbidden-token list in `prepare_blinded_adjudication_p4_1.py:27`, which is meant to be there. |
| Min6, Unit 249, lag-1 | Fixed | `main.tex:69` has the sink window `(20, 200)` against the default `(40, 150)`, and the contact 7 peak at σ = 0. Lines 58/65 give p ≤ 0.001 with the 1/1001 floor. Line 64 has the lag-3 caveat. |
| Figures and supplement layout | Fixed | The rendered Fig 4B reads "B. Exp. 1 Cost (C2 vs. C1 p_Holm=0.00014)", and 0.00014 traces to `agentic_benchmark_results.json`. The figure PDFs and `main.pdf`/`supplement.pdf` are newer than their sources. The S3 heading renders on the same page as Table 6. |

**OPEN** (none blocks acceptance)
1. Rater 1 same-family overlap (`gemini-4-carbon-medium` in Exp. 2) and inherited-model qualifier — subsequently added to `main.tex` and `DECLARATIONS.md`.
2. Supplement table `Table S*` numbering — subsequently added `\renewcommand{\thetable}{S\arabic{table}}` to `supplement.tex`.
