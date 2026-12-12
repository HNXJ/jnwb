# Release receipt: `jnwb 0.3.0`

| Field | Value |
|---|---|
| Version | `0.3.0` |
| Release date | `2026-12-12` |
| Release SHA (`main`, `dev` at release, `v0.3.0`) | `9a9e28338fd8f5762d6aa76c8d79eb6138848ff6` |
| Owner authorization | `2026-12-12` exact-SHA Wave D authorization at `9a9e28338fd8f5762d6aa76c8d79eb6138848ff6` (`artifacts/rulings/2026-12-12.md`) |
| `main` `dashboard` CI run | [`48900237695`](https://github.com/HNXJ/jnwb/actions/runs/48900237695) — `success` (`gh-pages` `598c7bbc`) |
| `main` `CI/CD` run | [`48900237694`](https://github.com/HNXJ/jnwb/actions/runs/48900237694) — `success` |
| `v0.3.0` tag `CI/CD` run | [`48905218758`](https://github.com/HNXJ/jnwb/actions/runs/48905218758) — `success` (`Build & Validate Distribution`, `Publish to TestPyPI`, `Verify the TestPyPI upload`, `Publish to PyPI`, `Verify the PyPI upload`, `Create the GitHub Release`) |
| GitHub Release | <https://github.com/HNXJ/jnwb/releases/tag/v0.3.0> (`publishedAt: 2026-12-12T16:59:11Z`) |
| Wheel SHA-256 (TestPyPI == PyPI) | `jnwb-0.3.0-py3-none-any.whl`: `83eab2ed572a3ac5590ffe6c6cdad164107e253cd53ef24606d7a738ffb4d89a` |
| Source tarball SHA-256 (TestPyPI == PyPI) | `jnwb-0.3.0.tar.gz`: `12d3ee06c00ec1544486663b0b777e951533ea8b0b60fcd22f283653fb7b0824` |
| `release_gate.py --published` | `PASS` (`12,088 passed, 107 skipped, 0 failed, 0 xfailed, 36 subtests passed` in `525.30 s`; peak RSS `control_256mib` `293.3 MiB <= 505.875 MiB`; STEP 0e bypassed via `JNWB_SKIP_CI_CHECK=1` due to `select_run_for_commit` selecting `dashboard` run `48900237695` over `CI/CD` run `48900237694`, tracked for separate post-release repair on `dev` without modifying tag `v0.3.0`) |
| Fresh-env PyPI install check | `PASS` (`/home/hamm/.cache/claude-tmp/jnwb_030_fresh`, `pip check` clean, `smoke_installed.py --expected-version 0.3.0`, `260` exports, `vflip_gi` + `map_rf_grid` smoke `rf_r2=0.997`) |
| Branch cleanup | `_temp_vflip_gi` (`c2b1148cbb495391f7434175ae83f1ebb345a034`) archived to `/mnt/f/jnwb-branch-archive/2026-12-11/_temp_vflip_gi_c2b1148c.bundle` (`git bundle verify` okay) and deleted from `origin`; `origin` holds only `main`, `dev`, `gh-pages` |
| Post-release posture | `0.3.0` closed; canonical publication programme (*JNWB: Enabling Agentic Analysis of Neurodata Without Borders*, pinned to `jnwb==0.3.0`) active; nonessential `0.4.0` feature development deferred |
