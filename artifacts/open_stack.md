# Open stack (jnwb, 2026-12-18)

Active cycle `v0.3.3` (`main@34239c27`, `2026-12-18`). Five owner-decision items remain below; actionable `0.3.4` cleanup work is queued in `artifacts/todo_stack.md`.

| Id | Open item | Evidence | Owner | Next step |
|---|---|---|---|---|
| P-361 | Update owner-owned `artifacts/goal_stack.md:3` frozen-primitive count from `115` to `124` | `artifacts/process/frozen_validated.json` holds `124` verified entries; `artifacts/goal_stack.md` is owner-owned (`AGENTS.md` §2) | Hamm | Authorize updating `115` -> `124` in `artifacts/goal_stack.md:3` |
| P-362 | Decide disposition of 6 unreferenced orphan figure pairs (`fig13`, `fig24`, `fig26`, `fig27`, `fig28`, `fig33`) | `docs/assets/figures/` and `scripts/figures/figure_registry.toml` carry 6 figure pairs referenced by no page in `docs/` | Hamm | Choose embed on `docs/` pages vs prune from `docs/assets/figures/` and `figure_registry.toml` |
| P-363 | Decide retention vs pruning of `artifacts/manuscript/archive/` (52 files, 535 KB) and 8 superseded `artifacts/evidence/0.3.0/p{1,3,4}_*.md` drafts | Owner-held under `G-3` / `30-06` (`jnwb==0.3.0` publication programme); unreferenced outside archive/drafts | Hamm | Confirm retention through submission vs pruning superseded drafts/archives |
| P-364 | Decide whether to compact/compress 8 MB of pinned JSON receipts (`vflip2_oracle.json` 6.60 MB, `curation_calibration_0.2.14_raw.json` 1.41 MB) | Both receipts are SHA-256-pinned by receipt currency/calibration tests; compacting requires refreshing pins | Hamm | Choose keep byte-identical pinned formatting vs compact/compress with refreshed pins |
| P-365 | Decide `0.3.x` (through `0.3.14`) vs `0.4.0` scope for `pyproject.toml:120` `[all]` extra and `jnwb.mne` wrappers for `0.3.3` PAC and trial stratification | `pyproject.toml:120` `[all]` currently bundles `gpu` and dev/test/docs extras; `jnwb.mne` lacks wrappers for `0.3.3` PAC and stratification helpers | Hamm | Assign `[all]` split and `jnwb.mne` PAC/stratification wrappers to a `0.3.x` target or `0.4.0` |
