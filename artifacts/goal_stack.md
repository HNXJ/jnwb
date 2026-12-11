# Goal stack (jnwb)

Updated 2026-12-10 per Hamm's `0.2.21` release authorization and Option A pre-`0.3.0` hardening sweep (`artifacts/rulings/2026-12-10.md`). Preserves `cross_area_coherence` `[FROZEN]` R4 (`artifacts/process/frozen_validated.json`, `115` primitives) and owner-only `main` / PyPI publication.

| Id | Goal | Closing check | Priority | Status |
|---|---|---|---|---|
| `G-1` | Close `0.2.x` consolidation (`0.2.21` released at `b1c07a0b`, `55` frozen-validated primitives, `0` unresolved `xfail`s, `P-171` retired, `249/249` exports classified) | `artifacts/evidence/0.2.21/release_receipt_0.2.21.md` (`release_gate.py --published` PASS, 0 skipped steps) | P0 | done |
| `G-2` | Integrate and release `0.3.0` (`vFLIP-GI` and `jnwb.rf`) while preserving `0.2.21` invariants (`115` frozen-validated primitives, GPU/Chromium qualified) and keeping `30-01..30-06` (*JNWB: Enabling Agentic Analysis of Neurodata Without Borders*) deferred to `0.4.0` | Qualified `0.3.0` RC passing `harness_gate.py` `22/22` (`HELD 46, UNHELD 0`), full suite, Python `3.12..3.15` CI, clean-clone `release_gate.py`, and independent closure critic `ACCEPT` | P0 | active |
