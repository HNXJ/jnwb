# Release receipt: `jnwb 0.3.5`

| Field | Value |
|---|---|
| Version | `0.3.5` |
| Release date | `2026-12-23` (tagged `2026-12-21`) |
| Closure-reviewed candidate SHA (`dev`) | `1fdc6eb364422fd11fce22ad1036dfee1de33d95` (`artifacts/process/blocker_fixpoint_receipt.md`, non-writer review `5a14b326`: `ACCEPT`, `0` new blockers) |
| Release SHA (`main`, `v0.3.5`) | `ee081318dfd1745f1a0e858be7c8f098eb38fc21` |
| Owner authorization | `2026-12-21` exact-SHA authorization at `ee081318dfd1745f1a0e858be7c8f098eb38fc21` + GitHub `pypi` environment deployment approval |
| `main` `dashboard` CI run | [`50955249145`](https://github.com/HNXJ/jnwb/actions/runs/50955249145) — `success` (`gh-pages` `eec925f9cd154e0a23a6142b505be8de7dbcec32`) |
| `main` `CI/CD` run | [`50955249197`](https://github.com/HNXJ/jnwb/actions/runs/50955249197) — `success` (`33m50s`; Python `3.12`, `3.15`, `3.12.0` floors, and build) |
| `v0.3.5` tag `CI/CD` run | [`50960566982`](https://github.com/HNXJ/jnwb/actions/runs/50960566982) — `success` (`Build & Validate Distribution`, `Publish to TestPyPI`, `Verify the TestPyPI upload`, `Publish to PyPI`, `Verify the PyPI upload`, `Create the GitHub Release`) |
| GitHub Release | <https://github.com/HNXJ/jnwb/releases/tag/v0.3.5> (`publishedAt: 2026-12-23T01:25:03Z`) |
| Wheel SHA-256 (TestPyPI == PyPI) | `jnwb-0.3.5-py3-none-any.whl`: `dbe03c6ce01471f855e50c4ef49271f389049bfca2e398fe58514403358080a7` (`uploaded: 2026-12-23T01:23:02.228661Z`) |
| Source tarball SHA-256 (PyPI) | `jnwb-0.3.5.tar.gz`: `a313c5f2148b2da74fd9042233e4d53cfe735153afc3c8f6a38bd41be0d4f2fd` (`uploaded: 2026-12-23T01:23:03.599857Z`) |
| Pre-promotion `release_gate.py` | `exit 0` (`12170 passed, 34 skipped, 2201 warnings, 0 failed, 36 subtests passed` in `536.23 s`; `22/22` harness gates; `0` survived mutation gaps; `twine check` passed; `9/9` tutorials passed against installed wheel; peak RSS `control_256mib` `293.4 MiB <= 505.875 MiB`; Step 0d/0e pre-tag/pre-`main` skips cleared by runs `50955249197` & `50960566982`) |
| Fresh-env PyPI install check | `PASS` (`/home/hamm/.cache/claude-tmp/venv_verify_pypi_035`, Python 3.14, `pip check`: `No broken requirements found.`, `smoke_installed.py --expected-version 0.3.5 --not-under /mnt/e/repos/_jnwb_w1`: `279 public exports resolved`) |
| Manuscript parity | `verify_p7_parity.py` `24/24 PASSED`, `verify_p8_parity.py` `71/71 PASSED` (`artifacts/manuscript/` untouched) |
| Remote branches (`origin`) | `main` (`ee081318...`), `dev` (`ee081318...`), `gh-pages` (`eec925f9...`); tag `v0.3.5` (`08999517...`); zero `_temp_*` branches |
| Post-release posture | `0.3.5` closed; `maintenance_only` with bounded, evidenced consumer-driven development; `30-06` (`p8.2` Stage 13/15 holds) remains `deferred-0.3.6` (`AUTONOMY: none`) |
