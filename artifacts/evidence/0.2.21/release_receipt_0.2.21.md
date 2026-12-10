# Release receipt: `jnwb 0.2.21`

| Field | Value |
|---|---|
| Version | `0.2.21` |
| Release date | `2026-12-10` |
| Release SHA (`main` & `v0.2.21`) | `b1c07a0b7daa571b79fc5676d70c90e70ba24975` |
| Owner authorization | `2026-12-10` exact-SHA authorization at `b1c07a0b7daa571b79fc5676d70c90e70ba24975` (`artifacts/rulings/2026-12-10.md`) |
| `main` `dashboard` CI run | [`48640114612`](https://github.com/HNXJ/jnwb/actions/runs/48640114612) — `success` (`build`, `publish`; `gh-pages` `e8b4164b`) |
| `main` `CI/CD` run | [`48640114733`](https://github.com/HNXJ/jnwb/actions/runs/48640114733) — `success` (`Python 3.12`, `Python 3.15`, `dependency floors 3.12.0`, `Build & Validate Distribution`) |
| `v0.2.21` tag `CI/CD` run | [`48646179291`](https://github.com/HNXJ/jnwb/actions/runs/48646179291) — `success` (`Build & Validate Distribution`, `Publish to TestPyPI`, `Verify the TestPyPI upload`, `Publish to PyPI`, `Verify the PyPI upload`, `Create the GitHub Release`) |
| GitHub Release | <https://github.com/HNXJ/jnwb/releases/tag/v0.2.21> (`publishedAt: 2026-12-10T21:32:25Z`) |
| Wheel SHA-256 (TestPyPI == PyPI) | `jnwb-0.2.21-py3-none-any.whl`: `15e177cd643d461c594e8b76f21cd0ebcaafb64e2bf88863ef0578ea0109ffb7` |
| Source tarball SHA-256 (TestPyPI == PyPI) | `jnwb-0.2.21.tar.gz`: `f837b9f31a073cb58c163c4b3e161fa63f257acfd2dce1eb9afc44c9a2ee9aa4` |
| `release_gate.py --published` | `PASS` (`0` skipped steps, `11970 passed, 103 skipped, 0 failed, 0 xfailed, 36 subtests passed` in `493.97 s`; peak RSS `control_256mib` `293.6 MiB <= 505.875 MiB`) |
| Fresh-env PyPI install check | `PASS` (`/tmp/jnwb_0221_fresh`, `pip check` clean, `smoke_installed.py --expected-version 0.2.21`, `249` exports resolved outside repo) |
| Post-release posture | Demand-driven maintenance prioritizing Omission publication support and evidenced consumer needs; `0.3.0` (`30-01..30-06`) deferred |
