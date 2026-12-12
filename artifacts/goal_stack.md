# Goal stack (jnwb)

Updated 2026-12-12 per Hamm's `0.3.0` Wave D release closure and transition to the canonical publication programme (`artifacts/rulings/2026-12-12.md`). Preserves `cross_area_coherence` `[FROZEN]` R4 (`artifacts/process/frozen_validated.json`, `115` primitives) and owner-only `main` / PyPI / manuscript submission.

| Id | Goal | Closing check | Priority | Status |
|---|---|---|---|---|
| `G-1` | Close `0.2.x` consolidation (`0.2.21` released at `b1c07a0b`, `55` frozen-validated primitives, `0` unresolved `xfail`s, `P-171` retired, `249/249` exports classified) | `artifacts/evidence/0.2.21/release_receipt_0.2.21.md` (`release_gate.py --published` PASS, 0 skipped steps) | P0 | done |
| `G-2` | Integrate and release `0.3.0` (`vFLIP-GI` and `jnwb.rf`) while preserving `0.2.21` invariants (`115` frozen-validated primitives, GPU/Chromium qualified) | `artifacts/evidence/0.3.0/release_receipt_0.3.0.md` (`9a9e2833`, TestPyPI/PyPI SHA-256 parity, `release_gate.py --published` `12,088` passed) | P0 | done |
| `G-3` | Execute **JNWB — Scientific Publication Programme** (*JNWB: Enabling Agentic Analysis of Neurodata Without Borders*, pinned to `jnwb==0.3.0` at `9a9e2833`) | Worked examples, pre-registered 3-condition agentic evaluation (`C0`/`C1`/`C2`), and Stage 1–10 manuscript package passing independent non-writer review (Stage 10 lock and Stage 15 submission owner-held) | P0 | active |
