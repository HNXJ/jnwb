# Release receipt: `jnwb 0.3.6`

| Field | Value |
|---|---|
| Version | `0.3.6` |
| Release date | `2026-12-25` (package `__release_date__ = '2026-12-24'`, tagged `2026-12-25`) |
| Closure-reviewed candidate SHA (`dev`) | `1a682ac3cb9b412838b003c16edf35def7781b48` (`artifacts/process/blocker_fixpoint_receipt.md`, non-writer review: `ACCEPT`, `0` new blockers) |
| Release SHA (`main`, `dev`, `v0.3.6`) | `645f9683b5b3e60c5de05ec612c7e3ecd1a1b1fd` |
| Annotated tag `v0.3.6` | `0452c6c75525158d76f6f50c7df1f9507017bd66` (`-> 645f9683b5b3e60c5de05ec612c7e3ecd1a1b1fd`) |
| Owner authorization | `2026-12-25` exact-SHA authorization at `645f9683b5b3e60c5de05ec612c7e3ecd1a1b1fd` + GitHub `pypi` environment deployment approval |
| `main` `dashboard` CI run | [`51813743509`](https://github.com/HNXJ/jnwb/actions/runs/51813743509) — `success` (`2026-12-25T16:21:33Z`–`16:24:13Z`; `gh-pages` `45d40d88c55d80d06d6ba17ec57561069c70fda8`) |
| `main` `CI/CD` run | [`51813743563`](https://github.com/HNXJ/jnwb/actions/runs/51813743563) — `success` (`2026-12-25T16:21:33Z`–`17:10:05Z`; Python `3.12`, `3.15`, `3.12.0` floors, and build) |
| `v0.3.6` tag `CI/CD` run | [`51819768324`](https://github.com/HNXJ/jnwb/actions/runs/51819768324) — `success` (`2026-12-25T17:10:37Z`–`17:42:06Z`; `Build & Validate Distribution`, `Publish to TestPyPI`, `Verify the TestPyPI upload`, `Publish to PyPI`, `Verify the PyPI upload`, `Create the GitHub Release`) |
| GitHub Release | <https://github.com/HNXJ/jnwb/releases/tag/v0.3.6> (`publishedAt: 2026-12-25T17:42:04Z`, `isDraft: false`, `isPrerelease: false`) |
| Wheel SHA-256 (TestPyPI == PyPI) | `jnwb-0.3.6-py3-none-any.whl`: `18a59b61e7b59e400ede772a64f8f70d50fb471a8d2df1177a49edc7b050b1dc` (TestPyPI `17:26:37.362612Z`, PyPI `17:40:17.738460Z`) |
| Source tarball SHA-256 (TestPyPI == PyPI) | `jnwb-0.3.6.tar.gz`: `b3915ab333cacb8e9a296d6978be60699a096af0d0aac913a4bf1d21f61406f7` (TestPyPI `17:26:39.184854Z`, PyPI `17:40:19.312354Z`) |
| Pre-promotion `release_gate.py` | `exit 0` (`12152 passed, 94 skipped, 2159 warnings, 0 failed, 36 subtests passed` in `1205.91s`; `22/22` harness gates; `0` survived mutation gaps; `twine check` passed; `9/9` tutorials passed against installed wheel; peak RSS `control_256mib` `293.4 MiB <= 505.875 MiB`; Step 0d/0e pre-tag/pre-`main` skips cleared by runs `51813743563` & `51819768324`) |
| Fresh-env PyPI install check | `PASS` (`/home/hamm/.cache/claude-tmp/venv_verify_pypi_036`, Python `3.14.4`, `pip check`: `No broken requirements found.`, `smoke_installed.py --expected-version 0.3.6 --not-under /mnt/e/repos/_jnwb_w1`: `279 public exports resolved or name their extra`, `omission` absent) |
| PR & branch cleanup | Draft PR #55 closed (all 7 non-receipt files verified empty-diff vs `645f9683`, integrated in `f45ef11c`; stale `vflip2` receipts recomputed in `f1c29491`); remote branch `cowork/zen-cerf-g9aprk` deleted |
| Remote branches (`origin`) | `main` (`645f9683b5b3e60c5de05ec612c7e3ecd1a1b1fd`), `dev` (`645f9683b5b3e60c5de05ec612c7e3ecd1a1b1fd`), `gh-pages` (`45d40d88c55d80d06d6ba17ec57561069c70fda8`); tag `v0.3.6` (`0452c6c75525158d76f6f50c7df1f9507017bd66`) |
| Post-release posture | `0.3.6` closed; `maintenance_only` with bounded, evidenced consumer-driven development; Stage 13/15 (`30-06`, `p8.2` manuscript metadata & submission) remains `deferred-0.3.7` (`AUTONOMY: none`) |
