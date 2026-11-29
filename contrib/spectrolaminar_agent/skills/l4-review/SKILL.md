---
name: l4-review
description: Review Layer 4 estimates across saved spectrolaminar sessions (a folder like Four-Glo, or a list of sessions) — compare vFLIP versions, MUA/CSD L4, jnwb vFLIP2 and human L4, flag probes that need a human look, and write a short report. Use when asked to audit, compare or sanity-check L4 / laminar alignment.
---

# L4 review

Uses the `spectrolaminar` MCP tools. Read `CLAUDE.md` (data model) first.

1. `l4_table(folder)` → per-probe table and error statistics from cached results (seconds). If it lists
   `not_cached_yet` sessions, say how many and either run `l4_table(folder, refresh=True)` (about 1.5 min per
   new session) or suggest `python agent/refresh_l4.py` overnight.
2. For a hand-picked set of sessions use `compare_l4(names=...)` instead.
3. For each probe, mark it **needs review** when any of these hold:
   - notes contain `vFLIP failed`, `low vFLIP goodness` or `multiple`;
   - zig and zag split L4 differ by more than 2 channels;
   - lab vFLIP, MUA L4 and CSD L4 spread over more than 4 channels;
   - human L4 exists and differs from the vysha crossover by more than 2 channels;
   - more than 10% of the probe's channels were interpolated (`session_summary` → `probes[].interpolated_channels`).
4. For flagged probes run `jnwb_vflip2_crosscheck` (omega, motif quality) and `render_view` on the probe's `both_full` variant, and look at the PNG before judging.
5. Write the report to `agent/outputs/<time>_l4_review/report.md`:
   - one table: session, probe, area, vysha L4, native L4, zig/zag, MUA, CSD, jnwb vFLIP2 (omega, quality), human, flag reason;
   - agreement statistics from `compare_l4`;
   - a short list of probes that need a human L4 pick, highest priority first;
   - paths to the CSVs, PNGs and receipts used.
6. Do not export to the Google Sheet or edit sessions; the lab does that in the website.
