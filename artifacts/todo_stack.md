# 0.3.3

Items run in the order listed (`root -> leaves`, `backend -> midend -> frontend`). Items are deleted when done. `0.3.1` (`667b5d44`), `0.3.2` (`ef5c89fb`), and `0.3.3` (`34239c27`) closed (`0.3.x` horizon continues through at least `0.3.14`); `Posture: maintenance_only` pending owner Stage 13/15 metadata and submission decisions (`30-06`).

## How this stack is executed

`AGENTS.md` §3, §6, §12 and `artifacts/agents/jnwb-developer.md` govern. Every code or contract fix writes a red-first test before implementation. Edits to `artifacts/process/frozen_validated.json` require non-writer verification and isolated-clone `scripts/mutation_harness.py` mutant-kill receipts.

Item fields: `Release`, `Role`, `AUTONOMY`, `Skill`, `Blocked by`, `Writes`, then one bullet:
`ID: defect with numbers. Check: a predicate naming the file and the asserted value.`
At most eight lines per item.

### 30-06 Single manuscript and supplement assembly

Release: deferred-0.3.4.
Role: jnwb-developer. AUTONOMY: none. Skill: none. Blocked by: none.
Writes: `artifacts/manuscript/main.md`, `artifacts/manuscript/main.tex`, `artifacts/manuscript/supplement.md`, `artifacts/manuscript/supplement.tex`.
- 30-06: Manuscript `p8.2` (`2babce77`, qualified at `5e17e411`, provenance-clarified) is scientifically frozen (`artifacts/manuscript/p8_2_qualification_audit.md`). Check: owner approves Stage 13 metadata (`artifacts/manuscript/p8_2_owner_metadata_decisions.md`) and venue/cover letter (`artifacts/manuscript/SUBMISSION_PACKAGE.md`), metadata is incorporated with scientific-content parity verified, and owner authorizes Stage 15 submission.

### 34-01 Warn in comodulogram when amp_bw_hz fails sideband criterion

Release: deferred-0.3.4.
Role: jnwb-developer. AUTONOMY: mid. Skill: jnwb-lfp-spectral. Blocked by: none.
Writes: `jnwb/spectral/_pac.py`, `tests/test_pac.py`.
- 34-01: `comodulogram` defaults to `amp_bw_hz=10.0` (`_pac.py:751`) without warning when `amp_bw_hz < 2 * (max(phase_freqs_hz) + phase_bw_hz / 2)` (caught in `R3.9` audit). Check: `pytest tests/test_pac.py -k comodulogram_bandwidth_warning` passes on a red-first test asserting a `UserWarning` when `amp_bw_hz < 2 * p_hi` and silence when sufficient.
