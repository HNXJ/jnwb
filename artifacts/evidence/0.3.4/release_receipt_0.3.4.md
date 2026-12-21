# Release receipt: `jnwb 0.3.4`

| Field | Value |
|---|---|
| Version | `0.3.4` |
| Release date | `2026-12-21` (tagged `2026-12-20`) |
| Closure-reviewed candidate SHA (`dev`) | `02e51f26d685ccc73543d2769b6c8cca3b0c9be5` (`artifacts/process/blocker_fixpoint_receipt.md`, non-writer review `e4edb2b8`: `ACCEPT`, `0` new blockers) |
| Release SHA (`main`, `v0.3.4`) | `691c9b899df8bf37741adb530324ffa8dcf2dd8b` |
| Owner authorization | `2026-12-20` exact-SHA authorization at `691c9b899df8bf37741adb530324ffa8dcf2dd8b` + `2026-12-21` GitHub `pypi` environment deployment approval (`artifacts/rulings/2026-12-21.md`) |
| `main` `dashboard` CI run | [`50686195728`](https://github.com/HNXJ/jnwb/actions/runs/50686195728) — `success` (`gh-pages` `df2240bd6faf67366ad364daef1c3d6e4d956051`) |
| `main` `CI/CD` run | [`50686195750`](https://github.com/HNXJ/jnwb/actions/runs/50686195750) — `success` (`40m52s`; Python `3.12`, `3.15`, `3.12.0` floors, and build) |
| `v0.3.4` tag `CI/CD` run | [`50690593002`](https://github.com/HNXJ/jnwb/actions/runs/50690593002) — `success` (`Build & Validate Distribution`, `Publish to TestPyPI`, `Verify the TestPyPI upload`, `Publish to PyPI`, `Verify the PyPI upload`, `Create the GitHub Release`) |
| Scheduled `main` `CI/CD` run | [`50819707157`](https://github.com/HNXJ/jnwb/actions/runs/50819707157) — `success` (`2026-12-21T14:14:39Z`) |
| GitHub Release | <https://github.com/HNXJ/jnwb/releases/tag/v0.3.4> (`publishedAt: 2026-12-21T16:41:19Z`) |
| Wheel SHA-256 (TestPyPI == PyPI) | `jnwb-0.3.4-py3-none-any.whl`: `c7113584f1e2fe13b70bf3d997a67f20d456f5eb91c1e39ecb8d97c4ed7552b0` (`826418` bytes, `uploaded: 2026-12-21T16:39:47.565801Z`, `yanked: false`) |
| Source tarball SHA-256 (PyPI) | `jnwb-0.3.4.tar.gz`: `077633e8cc50964c29249843ae5472883b99986fd361b6e2c69a9f9fae978a39` (`817809` bytes, `uploaded: 2026-12-21T16:39:49.152735Z`, `yanked: false`) |
| Pre-promotion `release_gate.py` | `exit 0` (`12153 passed, 34 skipped, 2279 warnings, 0 failed, 36 subtests passed` in `567.50 s`; `22/22` harness gates; `0` survived mutation gaps; `twine check` passed; `9/9` tutorials passed against installed wheel; peak RSS `control_256mib` `293.3 MiB <= 505.875 MiB`; Step 0d/0e pre-tag/pre-`main` skips cleared by runs `50686195750` & `50690593002`) |
| Kaleido warning disposition | Local `vlix` lacks Chrome, so `tests/test_vis.py::test_exports_in_the_group_render_in_the_session_browser` emitted `PytestUnhandledThreadExceptionWarning` (`ChromeNotFoundError` in Kaleido v1 background thread). CI `ubuntu-latest` sets `JNWB_REQUIRE_BROWSER=1` with Chrome installed and passed. |
| Fresh-env PyPI install check | `PASS` (`/home/hamm/.cache/claude-tmp/venv_verify_pypi_034`, `pip check`: `No broken requirements found`, `smoke_installed.py --expected-version 0.3.4 --not-under /mnt/e/repos/_jnwb_w1`: `279 public exports resolved`) |
| Remote branches (`origin`) | `main` (`691c9b89...`), `dev` (reconciled records follow), `gh-pages` (`df2240bd...`); zero `_temp_*` branches |
| Post-release posture | `0.3.4` closed; `maintenance_only` with bounded, evidenced consumer-driven development; `30-06` (`p8.2` Stage 13/15 holds) remains `deferred-0.3.5` (`AUTONOMY: none`) |
