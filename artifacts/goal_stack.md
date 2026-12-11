# Goal stack (jnwb)

Updated 2026-12-10 per Hamm's `0.2.21` release authorization and Option A pre-`0.3.0` hardening sweep (`artifacts/rulings/2026-12-10.md`). Preserves `cross_area_coherence` `[FROZEN]` R4 (`artifacts/process/frozen_validated.json`, `115` primitives) and owner-only `main` / PyPI publication.

| Id | Goal | Closing check | Priority | Status |
|---|---|---|---|---|
| `G-1` | Close `0.2.x` consolidation (`0.2.21` released at `b1c07a0b`, `55` frozen-validated primitives, `0` unresolved `xfail`s, `P-171` retired, `249/249` exports classified) | `artifacts/evidence/0.2.21/release_receipt_0.2.21.md` (`release_gate.py --published` PASS, 0 skipped steps) | P0 | done |
| `G-2` | Demand-driven maintenance (post-hardening baseline: `115` frozen-validated primitives, GPU/Chromium qualified, `0` internal script deprecation warnings); prioritize Omission publication support and evidenced consumer needs; keep `0.3.0` (`30-01..30-06`) deferred until authorized | Consumer requests resolved with red-first tests, `artifacts/evidence/0.2.21/hardening_sweep_receipt.md`, and `harness_gate.py` `22/22` (`HELD 46, UNHELD 0`); no unrequested release campaign | P0 | active |
