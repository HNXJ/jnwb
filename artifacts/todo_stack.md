# 0.3.2

Items run in the order listed (`root -> leaves`, `backend -> midend -> frontend`). Items are deleted when done. `0.3.1` closed 2026-12-16 at `667b5d44` (`artifacts/evidence/0.3.1/release_receipt_0.3.1.md`); `G-3` (`30-06`, pinned to `jnwb==0.3.0`) remains active.

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Every code or contract fix writes a red-first test before implementation. Edits to `artifacts/process/frozen_validated.json` require non-writer verification and isolated-clone `scripts/mutation_harness.py` mutant-kill receipts.

Item fields: `Release`, `Role`, `AUTONOMY`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

### 32-16 Documentation, numerical-changes, and skill alignment

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: max. Skill: jnwb-laminar. Blocked by: none.
Writes: `jnwb/laminar/_vflip_gi.py`, `artifacts/changelog.d/v032_docs.changed.md`, `docs/numerical_changes.md`, `docs/laminar.md`, `docs/10_operation_specifications.md`, `docs/common_mistakes.md`, `skills/jnwb-laminar/references/laminar_depth.md`, `skills/jnwb-lfp-spectral/references/power_and_decibels.md`, `skills/jnwb-lfp-spectral/references/artifacts.md`, `skills/jnwb-mne/references/mne_api.md`, `skills/jnwb-connectivity/SKILL.md`.
- 32-16: Add `w_max` guard comment & `[Unreleased]`/`numerical_changes.md` note; remove `0x5A7E01` & `"receipt"` leaks; fix `diagnose_vflip_gi` `0.3.0` claim, `rows=res` omission, `lfp-spectral` invariant numbering & `reward_window_ms`; condense `mne_api.md` & tiny refs (P-344, P-353, P-354, P-357–P-360). Check: `python scripts/harness_gate.py`, `python scripts/docs_build.py`, `pytest tests/test_skills_validation.py -q`.

### 30-06 Single manuscript and supplement assembly

Release: deferred-0.3.2.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `artifacts/manuscript/main.md`, `artifacts/manuscript/main.tex`, `artifacts/manuscript/supplement.md`, `artifacts/manuscript/supplement.tex`.
- 30-06: Publication package `p5.2` (`artifacts/rulings/2026-12-13.md`, `archive/p5.1/`) and targeted verification (`p5_2_targeted_verifier.md`) verified `ACCEPT` (PDFs built locally, gitignored). Check: Hamm authorizes Stage 10 lock, Stage 13 authorship, and Stage 15 submission.
