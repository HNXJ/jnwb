# Pre-0.3.0 Hardening Sweep Receipt (`dev`, Option A)

- **Baseline before sweep:** `dev@8c94a0f1` (`0.2.21` closure; `main` & tag `v0.2.21` untouched at `b1c07a0b7daa571b79fc5676d70c90e70ba24975`)
- **Version:** `__version__ == "0.2.21"` (`0.3.0` remains deferred in `artifacts/roadmap.md`)

## Wave Summary

| Wave | Commit (`dev`) | Scope | Observed verification |
|---|---|---|---|
| Wave 1 | `739291d4` | Secondary-clone bootstrap fix (`scripts/_bootstrap.py`, `scripts/release_gate.py`, `scripts/release/readiness.py`); CuPy `14.2.0` reduction tolerance (`tests/test_gpu_launch_overhead.py`); GPU & Chromium qualification | `test_import_provenance.py` (`15 passed, 1 skipped`); `jnwb-torch` (`1119 passed, 4 skipped`); `jaxfne` (`145 passed, 25 skipped`); `cupy 14.1.1` (`51 passed`); Chromium (`23 passed`); `harness_gate.py` `22/22` (`HELD 46, UNHELD 0`) |
| Wave 2 | `a92cc105` | Clean 12 internal scripts (`scripts/figures/_figs_*.py`, `measure_peak_memory.py`, `calibrate_vflip2_separation.py`, `vflip2_*.py`) + `examples/tutorials/09_open_data.py` to canonical kwargs (`*_hz`, `*_um`, `signal_class`, `rng=42`); regenerate bound receipts (`vflip2_separation_0.2.14`, `vflip2_recovery`, `vflip2_nuisance`, `peak_memory.json`, `figure_registry.toml`) | `101 passed, 0 failed` under `-W error::DeprecationWarning -W error::FutureWarning` (ignoring upstream pynwb `'manufacturer'` deprecation); `harness_gate.py` `22/22` (`HELD 46, UNHELD 0`) |
| Wave 3 | `bef57f8c`, `6bab1ec0` | Kill `60/60` semantic mutants across core primitives (`M30`–`M89`) in isolated clones (`0` survived, `0` rejected); expand `artifacts/process/frozen_validated.json` (`55 -> 115`); update `tests/test_build_dashboard.py` hand-count fixtures (`bandpass_filter`, `exact_sign_flip`, `classify_response_significance` now frozen-covered) | `test_frozen_validated.py` (`10 passed`); `test_build_dashboard.py` (`95 passed`); `harness_gate.py` `22/22` (Gate 19 PASS, `HELD 46, UNHELD 0`) |
| Wave 4 | this commit | Record Option A ruling (`artifacts/rulings/2026-12-10.md`), `goal_stack.md`, `blocks.md`, and this receipt; full-surface qualification | `ruff check --select C901 jnwb/` clean; `docs_build.py` PASS (`1.08s`); `jnwb-torch` (`599 passed`); `jaxfne` (`30 passed`); Chromium (`23 passed`); full `jnwb_suite.sh`, `harness_gate.py`, and non-writer critic run at this commit before `dev` push |
