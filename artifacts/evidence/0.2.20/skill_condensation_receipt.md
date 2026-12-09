# jnwb 0.2.20 Skill Condensation Receipt (`20-25`)

- **Baseline SHA:** `96beafdacaf8f8343f90a78b529175c1a328c329`
- **Jarness / OCMA Reference:** `jarness@d34c7d9`, `ocma@071e02b`
- **Scope:** All 17 skills (`14` shipped under `skills/`, `3` repo-only under `artifacts/skills/`).

## 1. Aggregate Before / After Footprint

| Metric | Before (`96beafda`) | After (`20-25`) | Delta |
|---|---:|---:|---:|
| Skill count (`shipped` / `repo-only`) | 17 (`14` / `3`) | 17 (`14` / `3`) | 0 |
| Total files | 60 | 59 | -1 |
| Always-loaded `SKILL.md` bytes | 67,410 | 57,024 | -10,386 (-15.4%) |
| Always-loaded `SKILL.md` words | 7,805 | 6,447 | -1,358 (-17.4%) |
| Always-loaded `SKILL.md` lines | 1,068 | 983 | -85 (-8.0%) |
| On-demand `references/*.md` bytes | 73,091 | 80,721 | +7,630 (+10.4%) |
| On-demand `references/*.md` words | 8,794 | 9,528 | +734 (+8.3%) |
| `agents/openai.yaml` bytes | 4,093 | 4,093 | 0 |
| Total bytes | 144,594 | 141,838 | -2,756 (-1.9%) |
| Total words | 17,032 | 16,408 | -624 (-3.7%) |
| `test_skills_validation.py` tests | 96 | 96 | 0 lost |

## 2. Changes & Defects Fixed

1. **`artifacts/skills/jnwb-fact-action/SKILL.md` (`3,888 B -> 2,487 B`):** Fixed incorrect `PREE+GDSS` expansion (`Plan, Reproduce, Execute, Evidence; Gate, Diff, Suite, Seal` -> canonical `PREE (Plan -> Review -> Execute -> Evaluate) + GDSS (Ground -> Diagnose -> Simplify -> Strengthen)` per `AGENTS.md` §3 and Jarness `rules/commands.md`); stripped duplicated Jarness authority/delegation boilerplate while preserving `TestEvidenceConflictProbes` invariants.
2. **`artifacts/skills/jnwb-review/SKILL.md` (`4,692 B -> 2,528 B`):** Stripped generic prose/style rules duplicated from Jarness while keeping every `jnwb` artifact verification check (wheel-leg import guard, figure registry hash, `docs_form_gate`, log-last §4.2, calibration/vflip2 provenance, citation/DOI check).
3. **`artifacts/skills/jnwb-sim-benchmark/SKILL.md` (`3,792 B -> 2,395 B`):** Tightened `SKILL.md` prose while keeping all 6 ground-truth invariants, minimal workflow, and `references/` intact.
4. **`skills/jnwb-mne/SKILL.md` (`6,657 B -> 2,400 B`):** Moved 19 full-parameter signature rows to on-demand `references/mne_api.md`; `SKILL.md` now holds a compact 5-row capability index, all 5 MNE safeguards, minimal workflow, verification, and doc links.
5. **`skills/jnwb-paradigm/SKILL.md` (`5,061 B -> 3,262 B`):** Moved verbose signature/field bullets to `references/paradigm_api.md`; kept capability index, 4 safeguards, workflow, verification, and doc links.
6. **`skills/jnwb-nwb-data/SKILL.md` (`4,316 B -> 2,844 B`):** Moved 5 inline utility routing rows (`derive_tick_clock`, `effective_rate`, `gaze_departure_onsets`, `edges_near_events`, `units_table`) to `references/addressing_and_metadata.md`.
7. **`skills/jnwb-qc/` (`6` reference files -> `3`):** Consolidated 5 small fragment files into `references/unit_quality.md` and `references/audits_and_records.md` (alongside `references/waveform_clustering.md`) and updated `SKILL.md` (`5,013 B -> 4,581 B`).
8. **Live Accuracy Sync:** Updated `skills/jnwb/references/execution_and_devices.md` to reflect `@jax.jit` (`complex_tfr`) with `default_matmul_precision("highest")` and `skills/jnwb-laminar/references/laminar_depth.md` to document `evoked_csd_sink` Option A defaults (`edge_policy="interior"`, `baseline_mode="per_contact"`, `onset_earliest_ms=10.0`), legacy flags, physical vs standardized strength, and `SNR=0` global false-acceptance caveat.

## 3. Verification

- `pytest tests/test_skills_validation.py tests/test_docs_form_gate.py tests/test_skill_examples_execute.py -q`: `203 passed, 1 skipped` (kaleido Chrome).
- `python scripts/harness_gate.py`: `ALL HARNESS GATES PASSED. 22 of 22 gates executed.`
