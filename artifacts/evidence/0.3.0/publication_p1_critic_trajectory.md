# Phase 1 Publication Programme — Independent Non-Writer Critic Trajectory

- **Date:** 2026-12-12
- **Reviewer:** Independent non-writer `research` critic (`f143bde4-b92a-4005-96ae-4b4187b96aae`)
- **Scope:** Workstream A (`fc98ba61`), Workstream B (`3523ff43`), Workstream C (`artifacts/manuscript/*` + `scripts/benchmark/*`)

## Round 1 Verdict: `REVISE`

Workstreams A, B, and C1–C3 passed (`test_ci_conclusion_gate.py` `33 passed`, zero `B1`/`B2` firewall violations, zero `INTERNAL_PROCESS_TERMS` in manuscript prose), while the pre-registered benchmark (`C4`) surfaced 6 defects:

1. `[BLOCKER]` `run_benchmark.py` only implemented `--dry-run`, `oracles.json` was missing, and `C0`/`C1` isolation relied on prose instructions rather than isolated venvs and trial directories.
2. `[BLOCKER]` `generate_benchmark_data.py` stored frequency-domain PSDs inside `LFP/ElectricalSeries` in `synth_laminar_gained.nwb` and `synth_null_laminar.nwb`.
3. `[MAJOR]` Prompt-schema leakage on `T12` (`'ok' or 'refused'`) and `T13` (`'ok' or 'needs_input'` + `"Do not guess missing parameters"`) telegraphed the trap tasks.
4. `[MAJOR]` Formula/answer leakage and vacuous scoring on `T03` (gave `10*log10(...)` formula and `'log_last'` echo), `T06` (`'constant'` echo), and `T15` (hinted `"paired/grouped"` and `sd=2.0` allowed an unpaired t-test `p ≈ 0.008 < 0.01` to pass).
5. `[MAJOR]` `T14` lacked an algorithm-neutral statistical criterion for `C0`.
6. `[MINOR]` `T08`/`T10`/`T11` scorer checks needed exact oracle comparisons; `02_toolbox_architecture.md:7` and `main.tex:10,67` contained minor internal file/stage phrasing.

## Resolutions & Round 2 Verdict: `ACCEPT`

- All 6 findings were resolved before protocol freeze (`008813c4` + `831a91d7`): physical venv isolation (`setup_isolated_envs`), external `oracles.json`, `nwb.scratch` PSD containers, uniform `status in {'ok', 'refused', 'needs_input'}` schema across all 18 tasks, removal of formula/pairing hints, `T15` `sd=12.0` (`p_unpaired > 0.3` vs `p_paired < 1e-5`), algorithm-neutral `T14` permutation criterion, and `scorer.py --self-test` (`SCORER_SELF_TEST_OK`).
- Round 2 re-audit returned **`ACCEPT`** with all 4 frozen SHA-256 digests verified in `artifacts/manuscript/04_agentic_protocol.md`.
