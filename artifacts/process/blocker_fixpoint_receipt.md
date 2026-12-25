# Blocker fixpoint receipt, 0.3.6 release candidate

| Field | Value |
|---|---|
| commit | `1a682ac3cb9b412838b003c16edf35def7781b48` |
| new release-blocking problems found | 0 |
| finished after the pass | none |
| ruling | `AGENTS.md` section 11, condition 3: an independent blocker-focused pass finds no new release-blocking problem; `v0.3.5` (`ee081318`), `v0.3.4` (`691c9b89`), `v0.3.3` (`34239c27`), `v0.3.2` (`ef5c89fb`), `v0.3.1` (`667b5d44`), and `v0.3.0@9a9e2833` + `p5.2` Stage 10 lock preserved |
| scope | `0.3.6` RC on `dev` at `1a682ac3` (optional module-level closure-free Numba CSR kernels `parallel=False` for `SpikeTrainsCSR.window_counts` and `bin_counts` at `7c09e3da`/`0ab434c0`/`46cc87e9`, bidirectional `jnwb.jaxfne` round-trip, raster/LFP targets, and multi-`alpha` AGSDR fitting aligned to `jaxfne >= 0.5.19` at `492f6d5f`/`0ab434c0`/`ae0cac75`/`cdf4b68a`, version bump & `[0.3.6]` `CHANGELOG.md` with `[0.3.1]` archived at `6c6ed97f`, closure blocker B1 and dashboard fixes integrated from PR #55 (`2787e0af`) at `f45ef11c` with `simview-` ID note and `0.3.5` roadmap closure, and all 6 version-bound/package-hashed receipts refreshed with zero numerical drift at `5198584d`/`28172df1`/`1a7ebf51`/`3064fe2d`/`f1c29491`/`1a682ac3`). `origin/main` remains untouched at `ee081318`; `v0.3.6` remains untagged and unpublished pending Hamm's exact-SHA authorization. |

## Verification

Each row names the commit it ran against.

| Scope | Verified at | Verdict | New blockers |
|---|---|---|---|
| Independent Non-Writer Blocker-Focused Closure Review (Claude Opus 5.6, read-only) on `ee081318..58c56513` | `58c56513` | `REJECT` (`B1`: noisy-baseline `K/(K-1)` unqualified at 0 Hz/Nyquist) | 1 (repaired at `f45ef11c`) |
| Independent Non-Writer Delta Blocker-Focused Closure Re-Review (Claude Opus 5.6, read-only) on `58c56513..1a682ac3` | `1a682ac3` | `ACCEPT` | 0 |
| Full jnwb suite (`scripts/jnwb_suite.sh`, `CUDA_VISIBLE_DEVICES=""`, `JNWB_WORKERS=4`, `JNWB_FIGURE_FONT_DIR=/usr/share/fonts/truetype/liberation`, shared `suite_lock.py`, stamp written, retained log `/home/hamm/.cache/claude-tmp/rc_036_suite_2.log`): `12023 passed, 94 skipped, 2227 warnings, 0 failed, 36 subtests passed` (`1149.74 s`) | `1a682ac3` | PASS, rc 0 | 0 |
| `scripts/harness_gate.py`: `22 of 22` gates passed (`HELD 46, UNHELD 0`) | `1a682ac3` | PASS, rc 0 | 0 |
| `scripts/docs_build.py` (strict MkDocs, `3.94 s`) | `f45ef11c` | PASS, rc 0 | 0 |
| Isolated-clone CSR mutation check (`scripts/mutation_harness.py` on `0ab434c0`): `killed: 4, survived: 0, rejected: 0` | `0ab434c0` | PASS | 0 |
| Receipt refresh battery (all 6 receipts refreshed for `0.3.6` / 122-file `jnwb/` digest `5295a99c…`, zero numerical drift) | `5198584d`..`1a682ac3` | PASS | 0 |

## Receipts and records bound to the candidate

- `artifacts/benchmarks/calibration/pooled_laminar_contrast_0.2.18_raw.json`: refreshed at `1a682ac3` (`declared_version: "0.3.6"`, `verdict: pass`, `4212 s`, `jnwb.sha256: 5295a99c…`, zero numerical drift).
- `artifacts/evidence/0.2.13/vflip2_recovery.json` & `vflip2_nuisance.json`: refreshed at `f1c29491` (`jnwb.sha256: 5295a99c…`, empty `.md` diffs, `md_sha256` unchanged; negative results preserved: `recovery 29 of 100`, `null accepted 24 of 100`).
- `artifacts/benchmarks/calibration/curation_calibration_0.2.14.{md,_raw.json}`: refreshed at `3064fe2d` (`declared_version: "0.3.6"`, `FLAGGED: none`, zero numerical drift).
- `artifacts/benchmarks/calibration/vflip2_separation_0.2.14.{md,_raw.json}`: refreshed at `28172df1` (`declared_version: "0.3.6"`, `T=22.8002`, zero numerical drift).
- `artifacts/benchmarks/performance/peak_memory.json`: refreshed at `1a7ebf51` (`control_256mib` `293.3 MiB <= 505.875 MiB`, `working_tree_clean: true`, `jnwb_version: "0.3.6"`).
- `scripts/figures/figure_registry.toml`: refreshed at `5198584d` (30 figures recorded under `0.3.6` with Liberation Sans, zero failures).
- `artifacts/benchmarks/performance/import_profile.txt` & `import_breakdown.json`: refreshed at `6c6ed97f` (cold `80 ms`, warm `10 ms`, `279` exports, `torch loaded: False`).
- `CHANGELOG.md` & `artifacts/archive/changelog_archive.md`: `[0.3.6]` entries assembled (including `simview-` ID note); `[0.3.1]` archived verbatim.

## Known and recorded, not blockers

| Item | Where recorded | Status |
|---|---|---|
| vFLIP2 recovery `29/100` against `>= 90` & null `24/100` against `<= 5` | `artifacts/evidence/0.2.13/vflip2_recovery.md`, `vflip2_nuisance.md` | Preserved negative result |
| Deferred `0.3.7` item (`30-06` `p8.2` Stage 13/15 owner holds) | `artifacts/todo_stack.md` | `deferred-0.3.7` (`AUTONOMY: none`); no `0.3.6` claim rests on it |
| Non-blocking note: PR #55 (`cowork/zen-cerf-g9aprk`) integrated in `f45ef11c` | remote branch / PR #55 | Ready to close PR and delete branch after `dev` push |

## Commit

The receipt is committed after `1a682ac3` and changes only `RECEIPT_ONLY` (`RECEIPT_MAY_FOLLOW`) paths (`artifacts/process/blocker_fixpoint_receipt.md`).
