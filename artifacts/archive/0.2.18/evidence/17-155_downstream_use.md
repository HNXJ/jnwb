# 17-155 downstream-use check

Facts only. The removal decision is the owner's.

- Date: 2026-12-02 (session date).
- jnwb SHA: `93b3c148ee81a9b2487df8cfb0f7c85d1299cd1f`. Clone `scratchpad/_jnwb_17-155`, detached HEAD; `git -C <clone> rev-parse HEAD` matched the packet baseline before any work; `git -C <clone> status --short` was empty.
- Item: `artifacts/todo_stack.md:101-106` (17-155). Ruling: `artifacts/rulings/2026-11-22.md:35` (row 17-96): removal in 0.2.18 "only after checking compatibility commitments and downstream use".
- `$S` below is `/home/hamm/.cache/claude-tmp/claude-1000/-home-hamm--claude-spares-spare-I8uutx/c36c5fa0-eaa3-4074-a935-4919ef7ae7c5/scratchpad`. Receipt files: `$S/all_repos.txt`, `$S/excluded_jnwb.txt`, `$S/search_repos.txt`, `$S/search_repos_head.tsv`, `$S/hits_names_lines.txt`, `$S/hits_nwbread_lines.txt`, `$S/code_hits_nonjnwb.txt`, `$S/hits_by_repo_name.tsv`.

## 1. Names and sites at 93b3c148

| Name | Site |
|---|---|
| `TFRAnalyzer.LEGACY_VIZ_BANDS` | `jnwb/analyzers.py:61` (warning), `:68` (`LEGACY_VIZ_BANDS = _LegacyVizBands()`) |
| `DEFAULT_BANDS` | module is `jnwb/artifact_repair.py`: `:53` (`__all__`), `:322-336` (module `__getattr__`, warning `:326`) |
| `nwb_read_io(mode=)` | `jnwb/nwb_io.py:326` (`mode` parameter), `:343-344` (docstring), `:354-363` (shim) |
| `MADELANE_VIOLET`, `_WHITE`, `_GRAY`, `_TEAL`, `_ORANGE` | `jnwb/visual_qc.py:23-29` (`_DEPRECATED_PALETTE`), served by `__getattr__` `:33-39`, `__all__` `:51` |
| `StatisticalAnalysis.ALPHA_FDR` | `jnwb/statistics/_analysis.py:94` (warning: "will be removed in the next version"), `:101` (`ALPHA_FDR = _AlphaFdr()`) |

The packet lists `ALPHA_FDR` for 0.2.18 removal. Its warning text does not name 0.2.18 (`_analysis.py:94`).

## 2. Commands run

Clone checks:

```
git -C <clone> rev-parse HEAD
git -C <clone> status --short
grep -rn -w -e LEGACY_VIZ_BANDS -e DEFAULT_BANDS -e MADELANE_VIOLET ... -e ALPHA_FDR jnwb/ tests/ scripts/
grep -rnw -E --exclude-dir=.git 'LEGACY_VIZ_BANDS|DEFAULT_BANDS|MADELANE_(VIOLET|WHITE|GRAY|TEAL|ORANGE)|ALPHA_FDR' docs examples skills README.md artifacts/skills
find . -name '*.ipynb' -not -path './.git/*'            # 2 files
grep -rlwE '<names>' --include='*.ipynb' .              # 0 files
grep -rnE --exclude-dir=.git 'nwb_read_io' docs examples skills README.md
grep -rnE 'mode=' jnwb/nwb_io.py
grep -rnE --exclude-dir=.git 'nwb_read_io\(' jnwb/
grep -rnE -i 'deprecat|removal|removed in|backward|compatib|minor version|two (minor|releases)|0\.2\.18' CHANGELOG.md docs/*.md .github/CONTRIBUTING.md
grep -n '^## ' CHANGELOG.md ; grep -rnw --exclude-dir=.git ALPHA_FDR .
grep -n "LEGACY_VIZ_BANDS\|DEFAULT_BANDS\|ALPHA_FDR\|MADELANE" jnwb/__init__.py       # 0 lines
grep -n "__all__" jnwb/visual_qc.py jnwb/artifact_repair.py                          # visual_qc.py:48, artifact_repair.py:51
```

Search (all searched repositories, read-only):

```
find /mnt/d/repos /mnt/e/repos /mnt/f /home/hamm/workspace/dev /home/hamm/workspace/main -maxdepth 3 -name .git -not -path '*/nwb-omission/*' | sed 's|/\.git$||' | sort   # $S/all_repos.txt, 431 lines
grep -i jnwb  $S/all_repos.txt > $S/excluded_jnwb.txt        # 85
grep -vi jnwb $S/all_repos.txt > $S/search_repos.txt         # 346
git -C <repo> rev-parse --verify -q HEAD   (per repo, NOHEAD if unresolved) > $S/search_repos_head.tsv   # 48 NOHEAD
xargs -a $S/search_repos.txt -d '\n' grep -rInwE --exclude-dir=.git '<four names>'  > $S/hits_names_lines.txt   # 1234 lines
xargs -a $S/search_repos.txt -d '\n' grep -rInwE --exclude-dir=.git 'nwb_read_io'  > $S/hits_nwbread_lines.txt # 183 lines
xargs -a $S/search_repos.txt -d '\n' grep -rInwE --exclude-dir=.git --include='*.py' --include='*.ipynb' --include='*.sh' --include='*.toml' --include='*.yml' --include='*.yaml' --include='*.cfg' --include='*.txt' --include='*.R' --include='*.m' '<four names>' | grep -v _cskills_vsk > $S/code_hits_nonjnwb.txt   # 700 lines
awk (per-repo count of each name, longest-prefix repo match) > $S/hits_by_repo_name.tsv   # 366 rows, 52 repos
```

Read-path and `__all__` checks (added 2026-12-02, review fix). Clone `$S/_jnwb_fix155` at HEAD `0bf5647d`; `git -C <clone> diff --stat 93b3c148 HEAD -- jnwb/` lists one file, `jnwb/nwb_inspect.py`. Receipts are `$S/_fix155_*`; `$S` as above.

```
xargs -a $S/search_repos.txt -d '\n' grep -rInwE --exclude-dir=.git 'read_nwb' > $S/_fix155_hits_readnwb_lines.txt   # 1350 lines
grep -c '/_cskills_vsk' $S/_fix155_hits_readnwb_lines.txt                                   # 194 (the two jnwb copies)
grep -v '/_cskills_vsk' $S/_fix155_hits_readnwb_lines.txt > $S/_fix155_readnwb_consumers.txt  # 1156 consumer lines
grep -c 'mode' $S/_fix155_readnwb_consumers.txt                                             # 147 lines contain "mode"
grep 'mode' $S/_fix155_readnwb_consumers.txt | cut -d: -f1 | sort -u | wc -l                # 49 files
grep 'mode' $S/_fix155_readnwb_consumers.txt | grep -c '\.lab/bundle\.json:'                # 147 (all in artifacts/.lab/bundle.json)
grep -oE 'read_nwb\([^)]{0,200}' $S/_fix155_readnwb_consumers.txt | grep -cE 'mode\s*='     # 0 read_nwb calls with mode=
cut -d: -f1 $S/_fix155_readnwb_consumers.txt | grep -cE '\.py$'                             # 568
cut -d: -f1 $S/_fix155_readnwb_consumers.txt | grep -cE '\.md$'                             # 343
cut -d: -f1 $S/_fix155_readnwb_consumers.txt | grep -cE '\.json$'                           # 245
grep -rnE --exclude-dir=.git 'read_nwb\(.*mode *=' /mnt/d/repos/_cskills_vsk /mnt/d/repos/_cskills_vsk_mut | wc -l   # 0 (the two jnwb copies)
grep -E '^[^:]+\.py:' $S/_fix155_readnwb_consumers.txt | grep -c 'read_nwb('                # 159 .py call lines
grep -E '^[^:]+\.py:' $S/_fix155_readnwb_consumers.txt | grep 'read_nwb(' | grep -vc ')'   # 0 calls that continue on another line
grep -E '^[^:]+\.py:' $S/_fix155_readnwb_consumers.txt | grep -c 'mode'                     # 0 .py lines with mode
grep -rnE --exclude-dir=.git 'read_nwb\(' $S/_jnwb_fix155/docs $S/_jnwb_fix155/examples $S/_jnwb_fix155/skills $S/_jnwb_fix155/README.md | wc -l   # 5
grep -rnE --exclude-dir=.git 'read_nwb\(' $S/_jnwb_fix155/docs $S/_jnwb_fix155/examples $S/_jnwb_fix155/skills $S/_jnwb_fix155/README.md | grep -c mode   # 0
xargs -a $S/search_repos.txt -d '\n' grep -rInwE --exclude-dir=.git 'nwb_read_io' > $S/_fix155_hits_nwbread_all_lines.txt   # 183 lines
grep -v '/_cskills_vsk' $S/_fix155_hits_nwbread_all_lines.txt | grep -c mode                # 7
grep -v '/_cskills_vsk' $S/_fix155_hits_nwbread_all_lines.txt | grep -cE "mode=['\"]r['\"]|mode *= *'r'|only"   # 7 (saved: $S/_fix155_nwbread_mode_r_text.txt)
cut -d: -f1 $S/_fix155_nwbread_mode_r_text.txt | sort -u | wc -l                            # 7 distinct paths
xargs -a $S/search_repos.txt -d '\n' grep -rInE --exclude-dir=.git 'nwb_read_io\(' > $S/_fix155_hits_nwbreadio_call_lines.txt   # 72 lines
grep -c '/_cskills_vsk/' $S/_fix155_hits_nwbreadio_call_lines.txt                           # 36 (_cskills_vsk)
grep -c '/_cskills_vsk_mut/' $S/_fix155_hits_nwbreadio_call_lines.txt                       # 36 (_cskills_vsk_mut)
grep -vc '/_cskills_vsk' $S/_fix155_hits_nwbreadio_call_lines.txt                           # 0 outside the copies
grep -rnE 'nwb_read_io\(.*mode *=' /mnt/d/repos/_cskills_vsk/tests /mnt/d/repos/_cskills_vsk_mut/tests | wc -l   # 2 (one per copy)
grep -rnE 'nwb_read_io\(.*mode *=' $S/_jnwb_fix155/tests | wc -l                            # 2 (lines 209, 247)
grep -rnE 'read_nwb\(.*mode *=' $S/_jnwb_fix155/tests | wc -l                               # 0
grep -rnE '(nwb_read_io|read_nwb)\(.*mode *=' $S/_jnwb_fix155/jnwb | wc -l                  # 1 (message text, nwb_io.py:356)
xargs -a $S/search_repos.txt -d '\n' grep -rInE --exclude-dir=.git --include='*.py' 'nwb.*mode *=' | grep -vc '/_cskills_vsk'   # 0
grep -nwE "'(read_nwb|nwb_read_io|TFRAnalyzer|StatisticalAnalysis|visual_qc)'" $S/_jnwb_fix155/jnwb/__init__.py | wc -l   # 5 (lines 300, 301, 370, 373, 392)
grep -nwE 'DEFAULT_BANDS|MADELANE_VIOLET|MADELANE_WHITE|MADELANE_GRAY|MADELANE_TEAL|MADELANE_ORANGE|LEGACY_VIZ_BANDS|ALPHA_FDR' $S/_jnwb_fix155/jnwb/__init__.py $S/_jnwb_fix155/jnwb/_lazy_exports.py | wc -l   # 0
grep -cE "'artifact_repair'" $S/_jnwb_fix155/jnwb/__init__.py                              # 0
grep -nwE 'nwb_read_io|TFRAnalyzer|StatisticalAnalysis' $S/_jnwb_fix155/jnwb/_lazy_exports.py   # 23, 60, 114
grep -nE '^## ' $S/_jnwb_fix155/docs/api.md | awk -F: '$1>=400'                            # 403, 413 (Experimental, last ## heading)
grep -cw DEFAULT_BANDS $S/_jnwb_fix155/docs/api.md                                          # 0
/home/hamm/.venvs/jnwb/bin/python -u $S/_fix155_probe.py                                    # read_nwb forwarding probe, section 5
```

Remote check: `git -C /mnt/d/repos/_cskills_vsk remote -v` and `_cskills_vsk_mut`: origin `D:/repos/_wt/jnwb/cskills`.

## 3. Search scope

- 431 repositories found at depth 3 in the listed roots, `nwb-omission` excluded (none found under it).
- 85 excluded by name containing `jnwb` (`$S/excluded_jnwb.txt`).
- 346 searched (`$S/search_repos.txt`), each with its HEAD SHA in `$S/search_repos_head.tsv` (section 9).
- Two searched repositories, `_cskills_vsk` and `_cskills_vsk_mut`, carry a `jnwb/` package and have origin `D:/repos/_wt/jnwb/cskills`. They are jnwb copies under other names. Their hits are in the tables and excluded from consumer totals.
- 48 searched repositories have no resolvable HEAD (broken worktrees or unborn). Their working trees were searched.
- Not searched: other hosts, GitHub, PyPI installs, and any checkout outside the listed roots.

## 4. jnwb itself at 93b3c148 (packet item 2)

- `docs/`, `examples/`, `skills/`, `README.md`: no hit for the four names. `examples/` and `README.md`: no `nwb_read_io` hit.
- Notebooks: 2 `*.ipynb` files, 0 hits for the four names, 0 hits for `nwb_read_io`.
- `nwb_read_io` in docs and skills, all without `mode`: `docs/errors.md:203`, `docs/reading_nwb.md:23`, `docs/architecture.md:183`, `skills/jnwb-nwb-data/references/per_file_discovery_and_events.md:15,19`.
- `docs/api.md:227` lists the `nwb_read_io` signature with `mode: Union[str, None] = None`. This is a public-API listing, not a call.
- `jnwb/` call sites of `nwb_read_io(` without `mode=`: `nwb_io.py:335` (docstring), `:403`, `:418`; `metadata.py:249`, `:722`; `mcp_server/event_tools.py:89`; `nwb_inspect.py:1277`.
- `read_nwb` is defined at `nwb_io.py:382-384` as `(path, allow_missing=None, **kwargs)`. Its body (`:403`) calls `nwb_read_io(path, allow_missing=allow_missing, **kwargs)`, so `read_nwb(path, mode=...)` reaches the `mode` shim at `:354-358`. Probe (section 5): it returns with one `DeprecationWarning`; `mode='a'` raises `ValueError`.
- Clone HEAD `0bf5647d` moves `nwb_inspect.py:1277` (listed above) to `:1280`; no other `jnwb/` file differs from `93b3c148`.
- Package uses of the four names outside the shims in section 1: none. `artifact_repair.py:53` and `visual_qc.py:51` are `__all__` entries.
- Test references (listed, excluded per the packet): `tests/test_deprecations_0_2_17.py`, `tests/test_tfr_extract_band_regressions.py:138-155`, `tests/test_audit_2026_11_08_stats.py:63-64`, `tests/test_no_unreferenced_symbols.py:43` (comment).

## 5. Consumers outside jnwb

- `DEFAULT_BANDS`, code: `scripts/extract_condition_tfr_maps.py` in each omission-family checkout (50 checkouts, section 10). In `/mnt/e/repos/omission` (HEAD `081f3642ba985ea3ab1d30bd2d2b4d083190ade7`): line 123 `from jnwb.artifact_repair import repair_band_artifacts, DEFAULT_BANDS`; uses at lines 233, 303, 308, 309, 312, 313.
- `MADELANE_*`, code: 0 imports from jnwb in any non-jnwb checkout. The omission family defines the five names locally in `jnwb_ext/viz.py:47-51` and uses them at lines such as `:1329` and `:1340`. These are local definitions, not uses of `jnwb.visual_qc`.
- `LEGACY_VIZ_BANDS`, code: 0 hits. Text only: 3 lines per omission-family checkout, e.g. `/mnt/e/repos/omission/artifacts/fact_stack.md:87`.
- `ALPHA_FDR`: 0 hits outside the two jnwb copies.
- `nwb_read_io`, call sites outside jnwb copies: 0. All 72 `nwb_read_io(` call-site lines in the 346 searched repositories lie in `_cskills_vsk` (36) and `_cskills_vsk_mut` (36); the jnwb clone is not among the 346 (section 2). `nwb_read_io(... mode=` call sites outside jnwb copies: 0.
- `read_nwb`, call sites outside jnwb copies: 1156 lines (section 2). 147 of them contain `mode`; all 147 sit in `artifacts/.lab/bundle.json` files (embedded document text, 49 files), and none is a call. `read_nwb(... mode=` call sites: 0 (159 `.py` call lines, none with `mode`).
- Forwarding, observed: `$S/_fix155_probe.py` run with `/home/hamm/.venvs/jnwb/bin/python` on clone `0bf5647d` and a minimal NWB file written to `$S`. `read_nwb(path)` returns `NWBFile`, no warning. `read_nwb(path, mode='r')` returns `NWBFile` with one `DeprecationWarning` ("nwb_read_io(mode=) is deprecated and will be removed in 0.2.18"). `read_nwb(path, mode='a')` raises `ValueError` ("nwb_read_io is a reader and mode is 'a'"). The path is live; no consumer found uses it.
- `nwb_read_io`, text: 7 lines in 7 checkout paths describe `nwb_read_io` as accepting only `mode='r'` (`$S/_fix155_nwbread_mode_r_text.txt`; count in section 2), e.g. `/home/hamm/workspace/main/jynx/artifacts/archive/solmind-2026-11-14/jnwb.md:116`. Text, not a call.

## 6. Name to hits (counts from section 10 and `$S/hits_names_lines.txt`)

| Name | Code hits outside jnwb | Text hits outside jnwb | jnwb copies (excluded) | Package hits, non-shim |
|---|---|---|---|---|
| `TFRAnalyzer.LEGACY_VIZ_BANDS` | 0 | 150 (50 checkouts x 3) | 40 | 0 |
| `DEFAULT_BANDS` | 350 (`scripts/extract_condition_tfr_maps.py`, 7 x 50) | 250 (5 x 50) | 32 | 0 |
| `MADELANE_*` (5 names) | 350 (local definitions in `jnwb_ext/viz.py`, 7 x 50; 0 imports from jnwb) | 0 | 24 | 0 |
| `ALPHA_FDR` | 0 | 0 | 38 | 0 |
| `nwb_read_io(mode=)`, reached by `read_nwb(..., mode=)` through `**kwargs` | 0 `nwb_read_io(... mode=` and 0 `read_nwb(... mode=` call sites (1156 consumer `read_nwb` lines, section 2) | 7 (jynx text, section 5) | 2 `nwb_read_io(... mode=` test calls in total, one per copy (`tests/test_deprecations_0_2_17.py`); 0 `read_nwb(... mode=` | 0 call sites; 1 message-text line (`nwb_io.py:356`) |

Counts are per name: total hits in `$S/hits_names_lines.txt` = 1234 lines (section 10 totals).

## 7. Compatibility commitments

- `CHANGELOG.md:11` `## [0.2.17] - 2026-11-30`, `### Deprecated` at `:53`:
  - `:55` `StatisticalAnalysis.ALPHA_FDR` warns on access; use `ALPHA`. No removal version stated.
  - `:56` `TFRAnalyzer.LEGACY_VIZ_BANDS` warns, same values; no replacement; removed in 0.2.18.
  - `:57` `DEFAULT_BANDS` warns, same values; no replacement; removed in 0.2.18.
  - `:59` five unused `MADELANE_*` colours warn, same values; no replacement; removed in 0.2.18.
  - `:60` `nwb_read_io(mode=)` warns when given; no replacement, omit it; removed in 0.2.18.
- `.github/CONTRIBUTING.md:203`: "**Breaking Changes**: Breaking changes to public signatures require an explicit deprecation cycle with informative `DeprecationWarning` or `FutureWarning` notices before removal."
- `docs/api.md:415` (under `## Experimental`, the last `## ` heading at `:413`): "Outside `jnwb.__all__`, imported by name, with no stability promise: a release may change or remove them without a deprecation." That section's rows cover only `jnwb.bilinear` (`:419`) and `jnwb.nam` (`:420`). `DEFAULT_BANDS` appears 0 times in `docs/api.md`.
- Reachable through `jnwb.__all__` (`jnwb/__init__.py:256-535`):
  - `nwb_read_io` (`:301`; `_lazy_exports.py:23`), with its keyword `mode` (`nwb_io.py:326`). `read_nwb` (`:300`) forwards `mode` (section 4).
  - `TFRAnalyzer` (`:370`; `_lazy_exports.py:114`): `LEGACY_VIZ_BANDS` is a class attribute (`analyzers.py:68`).
  - `StatisticalAnalysis` (`:373`; `_lazy_exports.py:60`): `ALPHA_FDR` is a class attribute (`statistics/_analysis.py:101`).
  - `visual_qc` (`:392`): the five `MADELANE_*` names are module attributes served by `__getattr__` (`visual_qc.py:33-39`) and listed in that module's `__all__` (`visual_qc.py:51`). They are not in `jnwb.__all__` themselves.
- Not reachable through `jnwb.__all__`: `DEFAULT_BANDS`. It is a module attribute of `jnwb.artifact_repair` (in that module's `__all__`, `artifact_repair.py:53`; served by `__getattr__`, `:322-336`). `'artifact_repair'` is not an `__all__` entry (0 quoted matches in `jnwb/__init__.py`), and `__init__.py:177-182` imports four names from the module, not `DEFAULT_BANDS`. It is reachable only as `jnwb.artifact_repair.DEFAULT_BANDS` (derived: the package binds the submodule when `__init__` imports from it).
- The removal names occur 0 times in `jnwb/__init__.py` and `jnwb/_lazy_exports.py` (section 2).
- `docs/`: no deprecation-period text for these five names. `docs/02_paths_addressing_metadata.md:304` records an earlier, different removal (0.2.14) and is not about these names.
- Rulings: `artifacts/rulings/2026-11-22.md:35` (row 17-96, quoted in the header); `artifacts/rulings/2026-11-09.md:12` (P-217-06, stats-3, `ALPHA_FDR`, "Deprecate, then remove").
- `artifacts/process/wave_a_decisions_0.2.18.md:172` (B7) and `artifacts/todo_stack.md:104-106`: the 17-155 removal condition is asked after this check.

## 8. Open

- No recommendation (owner's decision).
- Not established: consumers outside the reachable local checkouts (other hosts, GitHub, PyPI users).
- `read_nwb(... mode=)` has no test in jnwb (`grep -rnE 'read_nwb\(.*mode *=' <clone>/tests | wc -l` → 0, section 2); the jnwb tests exercise only `nwb_read_io(mode=)` (2 calls).
- `$S` receipts are in the scratch folder; they are not committed.

## 9. Repositories searched (346)

Columns: index, HEAD (first 12 hex digits; `NOHEAD` = no resolvable HEAD), path. Full HEAD SHAs are in `$S/search_repos_head.tsv`.

| # | HEAD | repository |
|---|---|---|
| 1 | 024d4e13ca31 | /home/hamm/workspace/dev/jarness |
| 2 | 71958ab17b38 | /home/hamm/workspace/dev/jomission-lansa |
| 3 | 50ab2b19ef0a | /home/hamm/workspace/dev/jomission-lansa-pree |
| 4 | aa868ca33e12 | /home/hamm/workspace/dev/lansa-lane-A |
| 5 | aa868ca33e12 | /home/hamm/workspace/dev/lansa-lane-A1b |
| 6 | 8bdcbfd2dfed | /home/hamm/workspace/dev/lansa-lane-A2 |
| 7 | aa868ca33e12 | /home/hamm/workspace/dev/lansa-lane-B |
| 8 | aa868ca33e12 | /home/hamm/workspace/dev/lansa-lane-C |
| 9 | 29ee113d1897 | /home/hamm/workspace/dev/thesis |
| 10 | 0c3e52bfb3e0 | /home/hamm/workspace/main/hnxj.github.io |
| 11 | 831946e90afc | /home/hamm/workspace/main/jarness |
| 12 | 7956042547c9 | /home/hamm/workspace/main/jchat |
| 13 | 3447853b9481 | /home/hamm/workspace/main/jynx |
| 14 | 4fb3deba1eab | /home/hamm/workspace/main/ocma |
| 15 | 39ac1e9c6e6f | /mnt/d/repos/_audit/hnxj.github.io |
| 16 | 3d96c4008577 | /mnt/d/repos/_audit/muniverse |
| 17 | ee020fa382a0 | /mnt/d/repos/_audit/ocma |
| 18 | 7a71657725aa | /mnt/d/repos/_cskills_vsk |
| 19 | 73e5dd1dd30b | /mnt/d/repos/_cskills_vsk_mut |
| 20 | 2e01a0d7eb19 | /mnt/d/repos/_hnxj.github.io_a |
| 21 | 55af266e18f1 | /mnt/d/repos/_hnxj.github.io_b |
| 22 | 012639757f76 | /mnt/d/repos/_hnxj.github.io_base |
| 23 | 3b7f5c506099 | /mnt/d/repos/_hnxj.github.io_head |
| 24 | 437e6582f2c1 | /mnt/d/repos/_hnxj.github.io_o38s_review7 |
| 25 | 55af266e18f1 | /mnt/d/repos/_hnxj.github.io_site |
| 26 | 3c11afa4bc84 | /mnt/d/repos/_hnxj.github.io_site_o38s |
| 27 | 4d614664594e | /mnt/d/repos/_hnxj.github.io_site_o38s_build |
| 28 | d21047ca0a47 | /mnt/d/repos/jarness |
| 29 | 00fa8a212d26 | /mnt/d/repos/_jarness_base_2 |
| 30 | afe600dd0ee6 | /mnt/d/repos/_jarness_clone |
| 31 | da7d0a4270c7 | /mnt/d/repos/_jarness_da7 |
| 32 | 4dca85d840e8 | /mnt/d/repos/jarness_main |
| 33 | 8af302fc5876 | /mnt/d/repos/_jarness_main_8af302f |
| 34 | 5b1c54cb4fdd | /mnt/d/repos/_jarness_probe_clone4 |
| 35 | ad24f099971e | /mnt/d/repos/_jarness_temp_jarness_ad24 |
| 36 | 4fa02bb865ec | /mnt/d/repos/_jarness_temp_jarness_g726 |
| 37 | 4726c13161e0 | /mnt/d/repos/_jarness_temp_jarness_w |
| 38 | e0160dfc6435 | /mnt/d/repos/jaxfne |
| 39 | 59521ff3c757 | /mnt/d/repos/_jaxfne_atlas_59521ff3 |
| 40 | e0160dfc6435 | /mnt/d/repos/_jaxfne_atlas_e0160dfc |
| 41 | 342279db791a | /mnt/d/repos/_jaxfne_base_dev |
| 42 | NOHEAD | /mnt/d/repos/_jaxfne_bd37s |
| 43 | 9aefdf6716b3 | /mnt/d/repos/_jaxfne_c_9aefdf67 |
| 44 | a918229a49d9 | /mnt/d/repos/_jaxfne_c_a918229a |
| 45 | c387064d2b32 | /mnt/d/repos/_jaxfne_c_c387064d |
| 46 | c387064d2b32 | /mnt/d/repos/_jaxfne_clone_2 |
| 47 | 022da7a0aab3 | /mnt/d/repos/_jaxfne_eph_fix |
| 48 | e85dcbf1918a | /mnt/d/repos/_jaxfne_integ_dev |
| 49 | 351f6048c2f8 | /mnt/d/repos/_jaxfne_jaxfne_4fc1f7d2d1614383b19899e54259865e |
| 50 | 8ffd54ae83a0 | /mnt/d/repos/_jaxfne_jaxfne-fixation |
| 51 | 65f148d2ae48 | /mnt/d/repos/_jaxfne_jx_eph_gate |
| 52 | 98d5863cfd8f | /mnt/d/repos/_jaxfne_jx_eph_gate2 |
| 53 | 6b7acd62097f | /mnt/d/repos/_jaxfne_jx_p057_gate |
| 54 | 0f1f0d227819 | /mnt/d/repos/_jaxfne_jx_p062auto_gate |
| 55 | 06f9bf2630f2 | /mnt/d/repos/_jaxfne_jx_p062_gate |
| 56 | 022da7a0aab3 | /mnt/d/repos/_jaxfne_jx_t86_gate |
| 57 | 98d42ce48f74 | /mnt/d/repos/_jaxfne_ms_repo |
| 58 | 31ca6c39b67b | /mnt/d/repos/_jaxfne_p066_head |
| 59 | 7acd53614615 | /mnt/d/repos/_jaxfne_p066_head2 |
| 60 | f603132d2221 | /mnt/d/repos/_jaxfne_rc_suite |
| 61 | c0a9021b43da | /mnt/d/repos/_jaxfne_suite_onum |
| 62 | 22adb6829bc9 | /mnt/d/repos/_jaxfne_temp_base_clone |
| 63 | 3c7e497e66cf | /mnt/d/repos/_jaxfne_temp_jx_full |
| 64 | 32a81d8669f9 | /mnt/d/repos/_jaxfne_temp_jx_full2 |
| 65 | 3c7e497e66cf | /mnt/d/repos/_jaxfne_temp_jx_review |
| 66 | NOHEAD | /mnt/d/repos/_jaxfne_temp_onum |
| 67 | NOHEAD | /mnt/d/repos/_jaxfne_temp_rc0510 |
| 68 | c387064d2b32 | /mnt/d/repos/_jaxfne_temp_t93 |
| 69 | 9aefdf6716b3 | /mnt/d/repos/_jaxfne_temp_today_review |
| 70 | NOHEAD | /mnt/d/repos/_jaxfne_wt_adex_v058 |
| 71 | NOHEAD | /mnt/d/repos/_jaxfne_wt_adex_v059 |
| 72 | NOHEAD | /mnt/d/repos/_jaxfne_wt_bisect |
| 73 | NOHEAD | /mnt/d/repos/_jaxfne_wt_ens |
| 74 | NOHEAD | /mnt/d/repos/_jaxfne_wt_event |
| 75 | NOHEAD | /mnt/d/repos/_jaxfne_wt_izh |
| 76 | NOHEAD | /mnt/d/repos/_jaxfne_wt_jaxley |
| 77 | NOHEAD | /mnt/d/repos/_jaxfne_wt_scored |
| 78 | 228936e37033 | /mnt/d/repos/jomission |
| 79 | d1b5d27a073e | /mnt/d/repos/_jomission_base47 |
| 80 | 21b269779c86 | /mnt/d/repos/_jomission_clone |
| 81 | 50ab2b19ef0a | /mnt/d/repos/_jomission_clone_2 |
| 82 | ed7599a96a9b | /mnt/d/repos/_jomission_combined |
| 83 | 020a68cf5bdd | /mnt/d/repos/_jomission_open43 |
| 84 | 02cfc1fb92b3 | /mnt/d/repos/_jomission_open47 |
| 85 | 4c99e05602c1 | /mnt/d/repos/_jomission_temp_e1b_clone |
| 86 | fe31f094f493 | /mnt/d/repos/_jomission_temp_o51_pdfbuild |
| 87 | 13d9a57c785b | /mnt/d/repos/_jomission_temp_o51_pdfbuild/clone_b |
| 88 | 4e507c7be377 | /mnt/d/repos/_jomission_temp_o51_pdfbuild/clone_c |
| 89 | e91e7a66bde2 | /mnt/d/repos/jynx |
| 90 | 5cf65ac9096d | /mnt/d/repos/_jynx_clone_5cf65ac9096dbc203f24f578a435814611c12582 |
| 91 | 7ee39ffdbd67 | /mnt/d/repos/_jynx_from_c_k72 |
| 92 | 7ee39ffdbd67 | /mnt/d/repos/_jynx_from_c_k73 |
| 93 | 04b5d2b3dd0a | /mnt/d/repos/_jynx_from_c_k74 |
| 94 | 04b5d2b3dd0a | /mnt/d/repos/_jynx_from_c_k75 |
| 95 | 465e24034c44 | /mnt/d/repos/_jynx_from_c_k77 |
| 96 | d139cdbace62 | /mnt/d/repos/_jynx_jynx_handoff |
| 97 | 40d394beb7da | /mnt/d/repos/_jynx_jynx_seal |
| 98 | d67279e3e161 | /mnt/d/repos/_jynx_k65a |
| 99 | 7ee39ffdbd67 | /mnt/d/repos/_jynx_k72 |
| 100 | 7ee39ffdbd67 | /mnt/d/repos/_jynx_k73 |
| 101 | 04b5d2b3dd0a | /mnt/d/repos/_jynx_k74 |
| 102 | 04b5d2b3dd0a | /mnt/d/repos/_jynx_k75 |
| 103 | 465e24034c44 | /mnt/d/repos/_jynx_k77 |
| 104 | a1173b450283 | /mnt/d/repos/_mllm-public_temp_mllm_public |
| 105 | 12b87013d700 | /mnt/d/repos/_ocma_clone |
| 106 | 651826755958 | /mnt/d/repos/_ocma_temp_ocma_dev6518 |
| 107 | NOHEAD | /mnt/d/repos/_omission_om_read |
| 108 | 93a815720f5e | /mnt/d/repos/_omission_review_t0_clone |
| 109 | 93a815720f5e | /mnt/d/repos/_omission_review_t2_clone |
| 110 | b5eebb42359f | /mnt/d/repos/_omission_tick2 |
| 111 | a048aec0e734 | /mnt/d/repos/paradigms |
| 112 | 5c3372a55ad9 | /mnt/d/repos/_paradigms_monkeylogic-center |
| 113 | 24a95963f13a | /mnt/d/repos/_pytest_base |
| 114 | NOHEAD | /mnt/d/repos/_pytest_both |
| 115 | NOHEAD | /mnt/d/repos/_pytest_branch |
| 116 | aa26a605ad91 | /mnt/d/repos/_pytest_clone |
| 117 | NOHEAD | /mnt/d/repos/_pytest_d |
| 118 | NOHEAD | /mnt/d/repos/_pytest_d_2 |
| 119 | NOHEAD | /mnt/d/repos/_pytest_d_3 |
| 120 | NOHEAD | /mnt/d/repos/_pytest_d_4 |
| 121 | 360512de8207 | /mnt/d/repos/_pytest_eolrepo |
| 122 | NOHEAD | /mnt/d/repos/_pytest_gg_d6m6ejfa |
| 123 | NOHEAD | /mnt/d/repos/_pytest_gg_xsxn76i7 |
| 124 | NOHEAD | /mnt/d/repos/_pytest_gg_zfoeah5m |
| 125 | NOHEAD | /mnt/d/repos/_pytest_main |
| 126 | NOHEAD | /mnt/d/repos/_pytest_main_2 |
| 127 | 409b1898d15a | /mnt/d/repos/_pytest_mid |
| 128 | NOHEAD | /mnt/d/repos/_pytest_plain |
| 129 | 7b27045eb9a1 | /mnt/d/repos/_pytest_t30 |
| 130 | 7b27045eb9a1 | /mnt/d/repos/_pytest_t30b |
| 131 | NOHEAD | /mnt/d/repos/_pytest_tag |
| 132 | c030a154ab25 | /mnt/d/repos/_pytest_test_a_compliant_tree_passes0 |
| 133 | 15bdac0fc9b9 | /mnt/d/repos/_pytest_test_a_contained_heading_after0 |
| 134 | 3c73f60eb9cb | /mnt/d/repos/_pytest_test_a_contained_heading_after1 |
| 135 | 229242aa2ddf | /mnt/d/repos/_pytest_test_a_contained_heading_after2 |
| 136 | 0fd4b1b69d83 | /mnt/d/repos/_pytest_test_a_contained_heading_after3 |
| 137 | adc85c978223 | /mnt/d/repos/_pytest_test_a_contained_heading_after4 |
| 138 | d5547c7cf485 | /mnt/d/repos/_pytest_test_a_deferred_bullet_that_na0 |
| 139 | 793840162f42 | /mnt/d/repos/_pytest_test_a_deferred_bullet_that_na1 |
| 140 | 0e240398ab62 | /mnt/d/repos/_pytest_test_a_deferred_bullet_that_na2 |
| 141 | b94764d062cb | /mnt/d/repos/_pytest_test_a_deferred_item_with_a_no0 |
| 142 | 016dce24e147 | /mnt/d/repos/_pytest_test_a_deferred_item_with_a_no1 |
| 143 | 9b467b33d509 | /mnt/d/repos/_pytest_test_a_deferred_item_with_a_no2 |
| 144 | c33eeb4e0713 | /mnt/d/repos/_pytest_test_a_deferred_item_with_a_no3 |
| 145 | ad97a6fde027 | /mnt/d/repos/_pytest_test_a_deferred_item_with_a_no4 |
| 146 | faa069f073ad | /mnt/d/repos/_pytest_test_a_deferred_item_with_a_no5 |
| 147 | NOHEAD | /mnt/d/repos/_pytest_test_a_forbidden_phrase_in_a_t0 |
| 148 | 0bc37ecd68cb | /mnt/d/repos/_pytest_test_a_fragment_left_in_change0 |
| 149 | 357306f8c09f | /mnt/d/repos/_pytest_test_a_fragment_left_in_change1 |
| 150 | 948ab16ac394 | /mnt/d/repos/_pytest_test_a_fragment_left_in_change2 |
| 151 | 337560270608 | /mnt/d/repos/_pytest_test_a_listed_structure_sectio0 |
| 152 | 4518f9a1604b | /mnt/d/repos/_pytest_test_a_missing_open_stack_fail0 |
| 153 | d598b2c066d5 | /mnt/d/repos/_pytest_test_a_missing_receipt_fails0 |
| 154 | c6d283e00c2f | /mnt/d/repos/_pytest_test_an_item_deferred_to_any_c0 |
| 155 | 5ad5d84e6918 | /mnt/d/repos/_pytest_test_an_item_deferred_to_any_c1 |
| 156 | 00988a59e542 | /mnt/d/repos/_pytest_test_an_item_id_of_any_digit_w0 |
| 157 | 84092eb8e009 | /mnt/d/repos/_pytest_test_an_item_id_of_any_digit_w1 |
| 158 | c482e09ba7c1 | /mnt/d/repos/_pytest_test_an_item_id_of_any_digit_w2 |
| 159 | 629375289624 | /mnt/d/repos/_pytest_test_an_item_id_of_any_digit_w3 |
| 160 | 37eda159f1e4 | /mnt/d/repos/_pytest_test_an_item_id_of_any_digit_w4 |
| 161 | a9bb160ac505 | /mnt/d/repos/_pytest_test_an_item_shaped_heading_fa0 |
| 162 | 25854d62bc77 | /mnt/d/repos/_pytest_test_an_item_shaped_heading_fa1 |
| 163 | 6d0c765f38f6 | /mnt/d/repos/_pytest_test_an_item_stating_two_relea0 |
| 164 | ef3f946637d0 | /mnt/d/repos/_pytest_test_an_item_still_required_th0 |
| 165 | 64b967fa7668 | /mnt/d/repos/_pytest_test_an_item_whose_id_cannot_b0 |
| 166 | b3ed4fbc72ab | /mnt/d/repos/_pytest_test_an_item_whose_id_cannot_b1 |
| 167 | abb9213cc9d7 | /mnt/d/repos/_pytest_test_an_item_whose_id_cannot_b2 |
| 168 | 3bd81d6399a2 | /mnt/d/repos/_pytest_test_an_item_whose_id_cannot_b3 |
| 169 | 8914a5dcc9c0 | /mnt/d/repos/_pytest_test_an_item_whose_id_cannot_b4 |
| 170 | a06e348f9802 | /mnt/d/repos/_pytest_test_an_item_with_no_release_f0 |
| 171 | 0a7d9b83b88d | /mnt/d/repos/_pytest_test_an_open_row_committed_at_0 |
| 172 | b4484a6fe91d | /mnt/d/repos/_pytest_test_an_open_stack_with_no_ope0 |
| 173 | f38a0fa1f5e9 | /mnt/d/repos/_pytest_test_an_uncommitted_change_any0 |
| 174 | 1572a768a769 | /mnt/d/repos/_pytest_test_an_uncommitted_change_any1 |
| 175 | d5ce76114727 | /mnt/d/repos/_pytest_test_an_uncommitted_change_any2 |
| 176 | 8d4e00ec6410 | /mnt/d/repos/_pytest_test_an_uncommitted_change_to_0 |
| 177 | 7947230d4dce | /mnt/d/repos/_pytest_test_an_uncommitted_change_to_1 |
| 178 | 45d9cb1e7767 | /mnt/d/repos/_pytest_test_an_uncommitted_change_to_2 |
| 179 | 596fdc29eb9a | /mnt/d/repos/_pytest_test_an_uncommitted_edit_canno0 |
| 180 | 27a7928ada3a | /mnt/d/repos/_pytest_test_any_table_data_row_fails_0 |
| 181 | a331c58a7a9e | /mnt/d/repos/_pytest_test_any_table_data_row_fails_1 |
| 182 | 38c25e788fcd | /mnt/d/repos/_pytest_test_any_table_data_row_fails_2 |
| 183 | a98855a606cc | /mnt/d/repos/_pytest_test_any_table_data_row_fails_3 |
| 184 | b08d07cfa472 | /mnt/d/repos/_pytest_test_any_table_data_row_fails_4 |
| 185 | 523fd972c38b | /mnt/d/repos/_pytest_test_any_table_data_row_fails_5 |
| 186 | 9a02e23e0b0e | /mnt/d/repos/_pytest_test_any_table_row_fails_whate0 |
| 187 | 33a8c4efdb28 | /mnt/d/repos/_pytest_test_any_table_row_fails_whate1 |
| 188 | f5b1aa3944dd | /mnt/d/repos/_pytest_test_any_table_row_fails_whate2 |
| 189 | f5d80e498ade | /mnt/d/repos/_pytest_test_any_table_row_fails_whate3 |
| 190 | 2d014011e72c | /mnt/d/repos/_pytest_test_any_table_row_fails_whate4 |
| 191 | 144983445aa6 | /mnt/d/repos/_pytest_test_any_table_row_fails_whate5 |
| 192 | 16973e04d5ae | /mnt/d/repos/_pytest_test_any_table_row_fails_whate6 |
| 193 | ece219c55b17 | /mnt/d/repos/_pytest_test_a_parent_does_not_inherit0 |
| 194 | 3c696dd1bf6c | /mnt/d/repos/_pytest_test_a_release_field_before_th0 |
| 195 | 7ca75bcc31ca | /mnt/d/repos/_pytest_test_a_release_step_for_any_ot0 |
| 196 | c44cb79cadf6 | /mnt/d/repos/_pytest_test_a_release_step_for_any_ot1 |
| 197 | 6f352d18d66f | /mnt/d/repos/_pytest_test_a_release_step_for_any_ot2 |
| 198 | e8665fd6a573 | /mnt/d/repos/_pytest_test_a_release_step_for_any_ot3 |
| 199 | be566f1c1d20 | /mnt/d/repos/_pytest_test_a_release_step_for_any_ot4 |
| 200 | 20e48efa1136 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_0 |
| 201 | 25e9589c304d | /mnt/d/repos/_pytest_test_a_required_bullet_inside_1 |
| 202 | 3b299e2f7713 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_10 |
| 203 | 6f8ebe8316a9 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_11 |
| 204 | baeb58ddbadd | /mnt/d/repos/_pytest_test_a_required_bullet_inside_12 |
| 205 | 047494198315 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_13 |
| 206 | 8ff9471ce47f | /mnt/d/repos/_pytest_test_a_required_bullet_inside_14 |
| 207 | 8763f625ace6 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_15 |
| 208 | 38a4c50a3393 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_16 |
| 209 | ae463c73aa1c | /mnt/d/repos/_pytest_test_a_required_bullet_inside_17 |
| 210 | dcbb4193ddee | /mnt/d/repos/_pytest_test_a_required_bullet_inside_18 |
| 211 | 8379bca4e524 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_19 |
| 212 | 73a0c733faa7 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_2 |
| 213 | 67ce4aef010c | /mnt/d/repos/_pytest_test_a_required_bullet_inside_20 |
| 214 | 4919b6c49be4 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_21 |
| 215 | f62b6ff3c374 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_22 |
| 216 | f3a307439e32 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_23 |
| 217 | 8e8e0a1c9a1a | /mnt/d/repos/_pytest_test_a_required_bullet_inside_24 |
| 218 | 1cdb74f2b103 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_25 |
| 219 | 3fa186698c66 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_26 |
| 220 | ba604b438713 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_27 |
| 221 | b83b8e4982d5 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_28 |
| 222 | 5579b594f10b | /mnt/d/repos/_pytest_test_a_required_bullet_inside_29 |
| 223 | bdc8b4fadae1 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_3 |
| 224 | c142d100a408 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_30 |
| 225 | a7b8d9cdc745 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_4 |
| 226 | d766768ab67d | /mnt/d/repos/_pytest_test_a_required_bullet_inside_5 |
| 227 | c6249367cb48 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_6 |
| 228 | 93dd2a831ad1 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_7 |
| 229 | 3167892f1b70 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_8 |
| 230 | 0409ebcc7d40 | /mnt/d/repos/_pytest_test_a_required_bullet_inside_9 |
| 231 | a143fc80de98 | /mnt/d/repos/_pytest_test_a_required_bullet_outside0 |
| 232 | 5aef329a2306 | /mnt/d/repos/_pytest_test_a_required_item_beside_a_0 |
| 233 | c49c20211f66 | /mnt/d/repos/_pytest_test_a_required_item_is_seen_a0 |
| 234 | e3af3e738dae | /mnt/d/repos/_pytest_test_a_required_item_is_seen_a1 |
| 235 | d29251476282 | /mnt/d/repos/_pytest_test_a_required_item_is_seen_a2 |
| 236 | 272fa90c3883 | /mnt/d/repos/_pytest_test_a_required_item_is_seen_a3 |
| 237 | 17ac99aab4a7 | /mnt/d/repos/_pytest_test_a_required_item_is_seen_a4 |
| 238 | b5c4232d39b7 | /mnt/d/repos/_pytest_test_a_required_item_message_n0 |
| 239 | cc6454b5a077 | /mnt/d/repos/_pytest_test_a_row_extended_after_the_0 |
| 240 | dabe826092b0 | /mnt/d/repos/_pytest_test_a_row_extended_after_the_0_2 |
| 241 | 376c75a48fc3 | /mnt/d/repos/_pytest_test_a_section_at_item_depth_t0 |
| 242 | 5ed76cf3a2dc | /mnt/d/repos/_pytest_test_foreign_receipt_needs_ver0 |
| 243 | 1d39f9329ee2 | /mnt/d/repos/_pytest_test_headings_that_are_not_ite0 |
| 244 | a89fbdcb6f4c | /mnt/d/repos/_pytest_test_prose_and_a_bare_header_p0 |
| 245 | c3d5ce45e96b | /mnt/d/repos/_pytest_test_prose_and_a_bare_header_p1 |
| 246 | d3314cb6de27 | /mnt/d/repos/_pytest_test_prose_and_a_bare_header_p2 |
| 247 | b7c72e9eff7a | /mnt/d/repos/_pytest_test_public_status_needs_commi0 |
| 248 | c0f047d8d3f7 | /mnt/d/repos/_pytest_test_stage1_mixed_revisions_ar0 |
| 249 | 89769eda47a0 | /mnt/d/repos/_pytest_test_stage1_pass_needs_every_r0 |
| 250 | 1450d04bd694 | /mnt/d/repos/_pytest_test_the_recording_commit_befo0 |
| 251 | c2084c318c64 | /mnt/d/repos/_pytest_test_the_recording_commit_befo0_2 |
| 252 | 4ddeb6acc2d5 | /mnt/d/repos/_pytest_test_this_cycles_release_step_0 |
| 253 | 215c1e0cb528 | /mnt/d/repos/_pytest_tmp4m1vml1h |
| 254 | 50ad3dd49433 | /mnt/d/repos/_pytest_tmpn3xefl6o |
| 255 | NOHEAD | /mnt/d/repos/_pytest_tmpracqazn0 |
| 256 | NOHEAD | /mnt/d/repos/_pytest_wt |
| 257 | NOHEAD | /mnt/d/repos/_pytest_wt_2 |
| 258 | NOHEAD | /mnt/d/repos/_work/ocma |
| 259 | NOHEAD | /mnt/d/repos/_work/_temp_ci_policy_jynx |
| 260 | NOHEAD | /mnt/d/repos/_work/_temp_handoff_ubuntu_20261124 |
| 261 | 7c4c0dd1dc60 | /mnt/e/repos/_bastos2015_clone |
| 262 | ad2521e5397f | /mnt/e/repos/jaxfne |
| 263 | 777bc488b2e6 | /mnt/e/repos/_jaxfne_clone |
| 264 | a1173b450283 | /mnt/e/repos/_mllm-public_temp_mllm_public |
| 265 | a13a923108fa | /mnt/e/repos/ocma |
| 266 | 5f4c2af55ba3 | /mnt/e/repos/_ocma_ocma_r82green |
| 267 | 96c1f9250f97 | /mnt/e/repos/_ocma_ocma_t37green |
| 268 | 2fd1c85044dd | /mnt/e/repos/_ocma_poster4 |
| 269 | 1330735df77b | /mnt/e/repos/_ocma_poster5 |
| 270 | b4cb1d347094 | /mnt/e/repos/_ocma_poster6 |
| 271 | f352c84bbd48 | /mnt/e/repos/_ocma_poster_d1 |
| 272 | bc5881efd585 | /mnt/e/repos/_ocma_temp_ocma_onboard_2 |
| 273 | 80a283c2dbd5 | /mnt/e/repos/_ocma_temp_ocma_onboard_80a283c |
| 274 | 1fa975436974 | /mnt/e/repos/_ocma_temp_ocma_push_1fa9754 |
| 275 | 50fde75ad463 | /mnt/e/repos/_ocma_temp_ocma_resume_50fde75 |
| 276 | NOHEAD | /mnt/e/repos/_ocma_temp_t37red |
| 277 | 70b1e52a51e9 | /mnt/e/repos/_ocma_wk_a5sweep |
| 278 | 202bc84280a4 | /mnt/e/repos/_ocma_wk_captions |
| 279 | 2ab9c1cff383 | /mnt/e/repos/_ocma_wk_claims |
| 280 | 60231e9f16d0 | /mnt/e/repos/_ocma_wk_doclinks |
| 281 | cbbcba86bd84 | /mnt/e/repos/_ocma_wk_doctests |
| 282 | 394649656fd4 | /mnt/e/repos/_ocma_wk_parity |
| 283 | 83043af9e639 | /mnt/e/repos/_ocma_wk_plansreadme |
| 284 | 081f3642ba98 | /mnt/e/repos/omission |
| 285 | 4a57d8f49129 | /mnt/e/repos/_omission_a6_titles |
| 286 | 505329cc3369 | /mnt/e/repos/_omission_base_clone |
| 287 | e22b90ac7a3b | /mnt/e/repos/_omission_base_clone_2 |
| 288 | 9db501d5f50f | /mnt/e/repos/_omission_c5_clone |
| 289 | 76231737236d | /mnt/e/repos/_omission_checkin_1115_wG_clone |
| 290 | ae70723aa30d | /mnt/e/repos/_omission_checkin_1115_wG_rf |
| 291 | 11ac14fefbfe | /mnt/e/repos/_omission_checkin_1115_wR_cl |
| 292 | d44c32933436 | /mnt/e/repos/_omission_checkin_1115_wX2_red |
| 293 | d4d1138cbf0d | /mnt/e/repos/_omission_c_v |
| 294 | bb87b3728947 | /mnt/e/repos/_omission_gate_bb87b |
| 295 | ccfa9a29912b | /mnt/e/repos/_omission_gate_tip |
| 296 | 6a2e0961e6e5 | /mnt/e/repos/_omission_gt_a |
| 297 | e34dae55c0ed | /mnt/e/repos/_omission_gt_b |
| 298 | 9a2dd78f090c | /mnt/e/repos/_omission_gt_c |
| 299 | 86d3a7467a54 | /mnt/e/repos/_omission_gzip_gate |
| 300 | cde73d78eb20 | /mnt/e/repos/_omission_lane_a |
| 301 | cde73d78eb20 | /mnt/e/repos/_omission_lane_b |
| 302 | cde73d78eb20 | /mnt/e/repos/_omission_lane_c |
| 303 | ac061433b1e9 | /mnt/e/repos/_omission_lane_trjfig |
| 304 | f957f247f2f2 | /mnt/e/repos/_omission_mswbase |
| 305 | 6a5edce44418 | /mnt/e/repos/_omission_p2_clone |
| 306 | a077bea59034 | /mnt/e/repos/_omission_poster2_w1 |
| 307 | a077bea59034 | /mnt/e/repos/_omission_poster2_w2 |
| 308 | a077bea59034 | /mnt/e/repos/_omission_poster2_w3 |
| 309 | 93bb434639c3 | /mnt/e/repos/_omission_poster3 |
| 310 | 05a0fcaf0806 | /mnt/e/repos/_omission_r1_w1 |
| 311 | d07ac0d6878a | /mnt/e/repos/_omission_r1_w2 |
| 312 | 7a6a245388b8 | /mnt/e/repos/_omission_red |
| 313 | d6605792f571 | /mnt/e/repos/_omission_red_clone |
| 314 | f9d69155658e | /mnt/e/repos/_omission_redclone |
| 315 | ef780d902721 | /mnt/e/repos/_omission_regen |
| 316 | 15decb1c086b | /mnt/e/repos/_omission_rv_clone |
| 317 | 82837afe660b | /mnt/e/repos/_omission_s31_clone |
| 318 | 0ffe956b046d | /mnt/e/repos/_omission_s40_clone |
| 319 | 898c935e0560 | /mnt/e/repos/_omission_scratch_731e0f41_20261022 |
| 320 | 6ea2ead585b4 | /mnt/e/repos/_omission_stacks_clone_1112 |
| 321 | 277832b91549 | /mnt/e/repos/_omission_suite_277832b9 |
| 322 | e7815936a5ed | /mnt/e/repos/_paradigms_clone |
| 323 | 9aba387d59bd | /mnt/e/repos/_pytest_clone |
| 324 | NOHEAD | /mnt/e/repos/_wt/ocma-3repo |
| 325 | NOHEAD | /mnt/e/repos/_wt/ocma-a1 |
| 326 | NOHEAD | /mnt/e/repos/_wt/ocma-advisor |
| 327 | NOHEAD | /mnt/e/repos/_wt/ocma-align |
| 328 | NOHEAD | /mnt/e/repos/_wt/ocma-b |
| 329 | NOHEAD | /mnt/e/repos/_wt/ocma-consol |
| 330 | NOHEAD | /mnt/e/repos/_wt/ocma-discrepancy |
| 331 | NOHEAD | /mnt/e/repos/_wt/ocma-figmatrix |
| 332 | NOHEAD | /mnt/e/repos/_wt/ocma-r4bak |
| 333 | NOHEAD | /mnt/e/repos/_wt/ocma-scope |
| 334 | NOHEAD | /mnt/e/repos/_wt/ocma-short |
| 335 | NOHEAD | /mnt/e/repos/_wt/ocma-solmind |
| 336 | NOHEAD | /mnt/e/repos/_wt/ocma-t32 |
| 337 | NOHEAD | /mnt/e/repos/_wt/ocma-t38 |
| 338 | NOHEAD | /mnt/e/repos/_wt/ocma-visual |
| 339 | ee8c06e47921 | /mnt/f/repos/_jax-fem_clone |
| 340 | ee8c06e47921 | /mnt/f/repos/_jax-fem_clone_2 |
| 341 | 6975a8c10330 | /mnt/f/repos/_jaxfne_cl-f7 |
| 342 | 6975a8c10330 | /mnt/f/repos/_jaxfne_gate_6975a8c1 |
| 343 | 07a90e70bf73 | /mnt/f/repos/_jaxfne_src |
| 344 | 7c067e220a94 | /mnt/f/repos/_jaxfne_src_2 |
| 345 | 83f57eb40ce2 | /mnt/f/repos/_jomission_clone |
| 346 | bb847e9f86d5 | /mnt/f/repos/_Matdelane_parked_20260906 |

## 10. Hits per repository

Counts are lines per name in each checkout (`$S/hits_by_repo_name.tsv`, from `$S/hits_names_lines.txt`). 52 checkouts have at least one hit. Totals across all 346 searched: LEGACY_VIZ_BANDS 190, DEFAULT_BANDS 632, MADELANE_* 374, ALPHA_FDR 38; sum 1234 = line count of `$S/hits_names_lines.txt`. Of these, `_cskills_vsk*` (jnwb copies) hold 40, 32, 24 and 38 respectively; the remaining 50 omission-family checkouts hold 150, 600, 350 and 0.

| repository | HEAD | LEGACY_VIZ_BANDS | DEFAULT_BANDS | ALPHA_FDR | MADELANE_* (5 names) | role |
|---|---|---|---|---|---|---|
| /mnt/d/repos/_cskills_vsk | 7a71657725aa | 20 | 16 | 19 | 12 | jnwb worktree copy (origin D:/repos/_wt/jnwb/cskills); excluded as jnwb clone |
| /mnt/d/repos/_cskills_vsk_mut | 73e5dd1dd30b | 20 | 16 | 19 | 12 | jnwb worktree copy (origin D:/repos/_wt/jnwb/cskills); excluded as jnwb clone |
| /mnt/d/repos/_omission_tick2 | b5eebb42359f | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_ocma_poster4 | 2fd1c85044dd | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_ocma_poster5 | 1330735df77b | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_ocma_poster6 | b4cb1d347094 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_ocma_poster_d1 | f352c84bbd48 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_ocma_wk_a5sweep | 70b1e52a51e9 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_ocma_wk_captions | 202bc84280a4 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_ocma_wk_claims | 2ab9c1cff383 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_ocma_wk_doclinks | 60231e9f16d0 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_ocma_wk_doctests | cbbcba86bd84 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_ocma_wk_parity | 394649656fd4 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_ocma_wk_plansreadme | 83043af9e639 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_a6_titles | 4a57d8f49129 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_base_clone | 505329cc3369 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_base_clone_2 | e22b90ac7a3b | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_c5_clone | 9db501d5f50f | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_c_v | d4d1138cbf0d | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_checkin_1115_wG_clone | 76231737236d | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_checkin_1115_wG_rf | ae70723aa30d | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_checkin_1115_wR_cl | 11ac14fefbfe | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_checkin_1115_wX2_red | d44c32933436 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_gate_bb87b | bb87b3728947 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_gate_tip | ccfa9a29912b | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_gt_a | 6a2e0961e6e5 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_gt_b | e34dae55c0ed | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_gt_c | 9a2dd78f090c | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_gzip_gate | 86d3a7467a54 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_lane_a | cde73d78eb20 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_lane_b | cde73d78eb20 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_lane_c | cde73d78eb20 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_lane_trjfig | ac061433b1e9 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_mswbase | f957f247f2f2 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_p2_clone | 6a5edce44418 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_poster2_w1 | a077bea59034 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_poster2_w2 | a077bea59034 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_poster2_w3 | a077bea59034 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_poster3 | 93bb434639c3 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_r1_w1 | 05a0fcaf0806 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_r1_w2 | d07ac0d6878a | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_red | 7a6a245388b8 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_red_clone | d6605792f571 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_redclone | f9d69155658e | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_regen | ef780d902721 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_rv_clone | 15decb1c086b | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_s31_clone | 82837afe660b | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_s40_clone | 0ffe956b046d | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_stacks_clone_1112 | 6ea2ead585b4 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_omission_suite_277832b9 | 277832b91549 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/_pytest_clone | 9aba387d59bd | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
| /mnt/e/repos/omission | 081f3642ba98 | 3 | 12 | 0 | 7 | omission-family copy; code use in scripts/extract_condition_tfr_maps.py, MADELANE_* defined in jnwb_ext/viz.py |
