# JNWB 0.3.2 PREE+GDSS Block Receipts

Baseline: `dev@74edf3e64276d40a9a57695a024ae9b605de5524` (after `0.3.1` release `667b5d44` and OCMA tournament intake `973ff2bf`, `74edf3e6`).

## Preserved Pre-Execution GPU Receipt

- **Date:** 2026-12-16
- **Commit:** `74edf3e64276d40a9a57695a024ae9b605de5524`
- **Log:** `/home/hamm/.cache/claude-tmp/jnwb_v032_stacks_suite.log`
- **Observation:** `jnwb_suite.sh` reported 1 failure out of 12,120 tests: `TestWelchCsdGpuParity::test_welch_csd_gpu_short_segment_padding`, occurring under `2085 MiB` free VRAM while external processes held `13,889 MiB`. Isolated rerun passed (`1 passed in 1.60s`).
- **Action:** Preserved receipt; full qualification suite at 0.3.2 closure requires `nvidia-smi` free VRAM >= 3000 MiB.

## Wave Ledger

| Block | Scope | Primary Evidence | Non-Writer Review | Status |
|---|---|---|---|---|
| Phase 0 | WIP checkpoint `_temp_v032_wip` + evidence setup | `ls-remote` == `74edf3e6` | N/A | PASS |
| Wave 1 | Non-frozen correctness & resource bounds (`32-01`, `32-03`–`32-08`) | 1127+ targeted tests passed; `harness_gate.py` 22/22 (`HELD 46`); `measure_peak_memory.py` PASS (`293.7 MiB`) | Opus `REVISE` (W1-1, W1-2 fixed; W1-3, W1-4 fixed) | PASS |
| Wave 2 | Axis validation, C901<=20, vectorization, frozen re-qualification (`32-02`, `32-09`–`32-12`) | `frozen_validated.json` 12/12 + `repair_band_artifacts` (`e6e6587e`) mutation kills (0 survived); `ruff C901<=20` & `B007=0`; 348 + 341 targeted tests passed; `harness_gate.py` 22/22 (`HELD 46`) | Opus `REVISE` (W2-1..W2-4 fixed at `e6e6587e`; W2-5 `C901<=20` note & W2-6 noted; changelog/docs deferred to `32-16`) | PASS |
| Wave 3 | Cross-module dedup, figure caching, warning/B904 cleanup, docs/skills/changelog alignment (`32-13`–`32-16`) | `compute_population_trajectory` mutation kill (0 survived); 3-file figure suite 519.49s -> 207.72s (1691 passed, 0 skips); `B904=0`; `docs_build.py` & `harness_gate.py` 22/22 | Opus `REVISE` (W3-1..W3-7 fixed) | PASS |
| Phase 4 | Currency receipt refresh, closure gates, final Opus review, full suite | `tests/test_*receipt*.py`: 131 passed (`8c0d78cf`); 14 suite-closure failures fixed (`dbca886e`..`f7d52d4a`); `vflip2_oracle.json` & `artifacts/manuscript/` untouched; `harness_gate.py` 22/22 (`HELD 46`) | Opus `VERDICT: ACCEPT` (`f9f8b847`) | PASS |
