# Independent Mathematical & Identifiability Referee Receipt — JNWB `p4.0`

**Reviewer subagent:** `research` (`Mathematical & Identifiability Referee (p4.0)`, `5f72b6f0-8547-420c-abe0-00442d8a417c`)  
**Date:** 2026-12-13  

## Re-Verification Report — JNWB `p4.0` (`/mnt/e/repos/_jnwb_w1`)

All findings from the previous report have been verified as resolved:
1. `main.tex:98` and `main.md:20` now report `0.110--0.165` (`0.110–0.165`) for `Oracle-GI` random-gain $\pm 1$-contact accuracy, matching `vflip_gi_identifiability_p4.json`.
2. `main.tex:98` and `main.md:20` now state `retaining \hat{\sigma}_{\mathrm{boot}} \le \tau_{q50}`, matching `vflip_gi_identifiability_p4.py:298`.
3. `main.tex:74,98,107` and `supplement.tex:108` cleanly address the companion edits (`five null regimes`, `fig:synth_controls` citation, `CH12` `1.00**` timeout parenthetical, `p2.0` reference removed).
4. `git status --short` confirms `jnwb/`, `tests/`, and frozen benchmark JSONs remain unmodified.

VERDICT: ACCEPT
