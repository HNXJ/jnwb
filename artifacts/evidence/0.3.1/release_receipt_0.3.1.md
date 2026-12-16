# Release receipt: `jnwb 0.3.1`

| Field | Value |
|---|---|
| Version | `0.3.1` |
| Release date | `2026-12-16` |
| Authorized RC SHA (`dev`) | `7c31823df286dcb6a7899ecc43ca2738eebeca93` |
| Release SHA (`main`, `v0.3.1`, PR `#52` merge; empty tree diff vs `7c31823d`) | `667b5d44b2cc4aed84153de6012842d13ebade44` |
| Owner authorization | `2026-12-16` exact-SHA authorization at `7c31823df286dcb6a7899ecc43ca2738eebeca93` and PR `dev -> main` recovery (`artifacts/rulings/2026-12-16.md`) |
| `main` `dashboard` CI run | [`49842405696`](https://github.com/HNXJ/jnwb/actions/runs/49842405696) — `success` (`gh-pages` `b56ea1c13eab0972465558ed21c47a4b02ed1637`) |
| `main` `CI/CD` run | [`49842405874`](https://github.com/HNXJ/jnwb/actions/runs/49842405874) — `success` |
| `v0.3.1` tag `CI/CD` run | [`49850574282`](https://github.com/HNXJ/jnwb/actions/runs/49850574282) — `success` (`Build & Validate Distribution`, `Publish to TestPyPI`, `Verify the TestPyPI upload`, `Publish to PyPI`, `Verify the PyPI upload`, `Create the GitHub Release`) |
| GitHub Release | <https://github.com/HNXJ/jnwb/releases/tag/v0.3.1> (`publishedAt: 2026-12-16T17:15:42Z`) |
| Wheel SHA-256 (TestPyPI == PyPI) | `jnwb-0.3.1-py3-none-any.whl`: `a53bc89b1db451e436c9050812d2d83e9041a07723d20ee695895219431091a5` |
| Source tarball SHA-256 (TestPyPI == PyPI) | `jnwb-0.3.1.tar.gz`: `7d5d646820a472b8ddb2666cf774fa40b47fb95bfa0cec4e4664b71d049103b2` |
| `release_gate.py --published` | `PASS` (0 skipped steps; `12247 passed, 35 skipped, 0 failed, 36 subtests passed` in `1282.03 s`; peak RSS `control_256mib` `293.5 MiB <= 505.875 MiB`; `STEP 0a..0e` & `STEP 1` verified at `667b5d44`) |
| Fresh-env PyPI install check | `PASS` (`/home/hamm/.cache/claude-tmp/jnwb_031_fresh`, `pip check` clean, `smoke_installed.py --expected-version 0.3.1`, `272` public exports, `vflip_aperiodic_gi_from_lfp` `permutation`/`phase_randomization`, `assess_channel_quality`, `notch_harmonics`, `diagnose_vflip_gi` verified) |
| Remote branches (`origin`) | `main` (`667b5d44...`), `dev` (this closure commit), `gh-pages` (`b56ea1c1...`); zero `_temp_*` branches |
| Post-release posture | `0.3.1` closed; `30-06` (`p5.2` manuscript Stage 13/15 holds) remains `deferred-0.3.2` (`AUTONOMY: none`) |
