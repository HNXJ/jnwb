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
