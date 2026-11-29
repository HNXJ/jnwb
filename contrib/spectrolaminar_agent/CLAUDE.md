# vFLIP-GLO: Spectrolaminar Analysis Tool and analysis agent

Bastos Lab tool for finding cortical Layer 4 (L4) and laminar structure in Neuropixels-style NWB recordings.
`README.md` is the full reference for the website, local processor and deployment. This file covers
**data analysis with Claude Code** through the `spectrolaminar` MCP server (`agent/mcp_server.py`, registered in `.mcp.json`).

## Data model (read before analysing)

- **NWB files** (100–220 GB) stay on lab computers. Only `nwb_inspect` / `nwb_trial_table` open them, read-only.
- **Session packages** are what the website saves to S3 (`sessions/<name>/`): `manifest.json` (probes, areas,
  variants, human L4 picks, plot settings), `bundles/pN_{both,zig,zag}.npz` (bad-channel-repaired per-trial LFP,
  1 ms before to 500 ms after trial onset at 1 kHz, plus the PSD), and `mua/pN.npz` (MUA trial mean and SD only).
  The agent downloads a package once into `agent/cache/sessions/` (~150–210 MB, about a minute each, in parallel).
  It re-reads each manifest from S3 once per server start (so human L4 stays current) and re-downloads arrays only
  when a session was re-processed.
- **L4 results are cached** in `agent/cache/l4/`, keyed on the package's `data_saved_at`, the vFLIP module and a hash
  of the pipeline code, so they recompute only when one of those changes. `python agent/refresh_l4.py` fills the cache
  for all sessions (run it overnight or on a schedule) and writes `agent/cache/l4_table.csv`.
- **All trials are pooled.** Packages hold no condition labels (local vs. global oddball, omission, etc.), and
  reopened MUA is summary statistics, not real trials. Do not claim condition effects or run per-trial MUA statistics
  from packages. For conditions, read the NWB trial table (`nwb_trial_table`, e.g. `passive_glo`).
- **Channel numbers** are 1-based native channels (depth order) unless a field says `row`. Probe indices are the
  manifest's `index`. Subsets: `both`, `zig` (odd channels), `zag` (even channels).
- **vFLIP versions:** `vysha` (vysha-edited, default), `vysha3` (impedance QC plus block vFLIP), `original` (upstream vFLIP2).
  `jnwb_vflip2_crosscheck` adds jnwb's port of the published vFLIP2 (Major et al. 2025) as an independent check.
- Human L4 lives in `manifest.human_l4_by_probe`, keyed by NWB probe name. Many probes have none yet.

## Tools (MCP server `spectrolaminar`)

| Tool | Use it to |
|---|---|
| `list_sessions(folder?)` | See packages and lab folders (Four-Glo, Omission, …) |
| `session_summary(name)` | Probes, areas, trial count, repaired channels, human L4, variant keys |
| `l4_table(folder?, refresh?)` | **Start here for cross-session L4 questions.** Lab-wide table of every probe from cached results, in seconds; lists sessions not cached yet |
| `laminar_l4(name, vflip_module?)` | All automatic L4 estimates per probe vs. human (same numbers as the Google Sheet audit) |
| `compare_l4(names? / folder?)` | Cross-session L4 agreement table and error statistics vs. human |
| `laminar_profiles(name, probe_index, subset, bands)` | Low/high band relative-power depth profiles, crossovers, peaks |
| `jnwb_vflip2_crosscheck(name, probe_index)` | Omega, goodness, motif quality from published vFLIP2; compare with lab vFLIP |
| `render_view(name, variant_key, plot_params?)` | Website figure as PNG (Read the path to look at it) |
| `nwb_inspect(path)`, `nwb_trial_table(path, table)` | Read-only NWB structure and trial/condition tables |
| `nwb_conditions(path)` | Trials per condition, omitted slots, probe areas, website epoch count: check group sizes first |
| `check_package_alignment(path, package, probe_index)` | Confirm an NWB and a package share trials and channel order before combining them |
| `condition_contrast(path, probe_index, preset / group_a+group_b, signal, package?)` | Event-aligned MUAe/LFP depth x time maps for two event groups, A-B, cluster permutation test; L4-relative depth and layer summary with `package` |

| `nwb_extract_session(path)` | Reduce an NWB once to `agent/cache/derived/<session>/`: L4 per probe from the website pipeline run on the NWB, orientation, repaired channels, labelled 5 ms MUAe epochs for every p1-p4 event. The NWB can then be deleted |
| `derived_sessions()` | What is in the derived cache (per-probe L4, website vFLIP peaks, orientation, LFP features) |
| `derived_backfill_landmarks(session?)` | Add website vFLIP landmarks + per-channel labels to sessions from their stored spectrum |

Each probe in `meta.json` carries `vflip_landmarks` (the website vFLIP's crossover, alpha/beta and gamma peak
channels, regression window, omega, goodness, bands), `audit_L4` (all crossovers, MUA/CSD L4, final decision)
and `superficial_is_low_channel` from the vFLIP peaks; `probe<i>_channel_labels.csv` labels every channel (area,
depth re L4, superficial / L4 / deep, repaired, landmark flags).
| `pooled_condition_contrast(preset / groups, sessions?, area_contains?)` | Cross-session contrast on a common depth grid re each probe's L4; within-probe shuffles + per-probe sign test |

Batch: `python agent/process_nwbs.py FILE.nwb ... [--delete-after]` fills the derived cache.

### Condition analyses (NWB)

- Event tables (`omission_glo_passive`, `passive_glo`) have one row per event. `condition_name` is the trial's
  sequence group (AAAB, BBBA, RRRR, and omission variants with X: AXAB, AAXB, AAAX, ...); `event_label` p1..p4,
  with `_omitted` on the missing slot. Stimuli last ~517 ms and slots start every ~1033 ms, so omitted slots fall
  outside the packages' p1 window: condition and omission questions need the NWB.
- Presets: `omission_vs_standard` (stimulus absent vs. present: a sanity check, dominated by the evoked response)
  and `omission_predictable_vs_random` (both stimulus-free: the expectation contrast). Omission groups are small
  (roughly 1-8 events per condition per session); say so, and pool across sessions before claiming an effect.
- Dual-area probes (`location` "Y, Z") put area Y on channels 1-64 and Z on 65-128; the layer summary uses only
  the half that contains the L4 estimate.
- Epochs use the website's photodiode offset (18 samples, 25 for C31) and its bad-channel list when `package` is given.

Every tool writes its output and a `receipt.json` (git SHA, parameters, UTC time) to `agent/outputs/<time>_<tool>/`.
Quote those paths when reporting results.

## How to work

- Start with `list_sessions`, then `session_summary`. Download only the sessions a question needs.
- Report numbers with their method and units (channel vs. µm, which vFLIP version, which subset).
- Flag uncertainty: low goodness, "multiple" crossovers, vFLIP failed, many interpolated channels,
  disagreement between methods larger than about 2 channels.
- Look at the figure (`render_view`) before concluding a probe has a clean or failed motif.
- Never write to S3, the Google Sheet, or NWB files from an analysis request. Saving and sheet export stay in the website.
- New analyses go in `agent/` as new MCP tools (keep each a thin wrapper over `Frontend/backend` or `jnwb` code)
  rather than one-off scripts, so the whole lab gets them.

## Environment

- The agent env is `agent/pyproject.toml` (Python 3.12, `uv sync --project agent`). It includes `jnwb`
  (Hamed Nejat's NWB analysis library: spectral, laminar, spiking, connectivity, statistics; see its docs).
- `.mcp.json` starts the server through `agent/launch.py` with uv's base Python 3.12 plus the packages in
  `agent/.venv`, because Windows Application Control can block the venv's own `python.exe`. If `uv sync` itself is
  blocked, install with `uv pip install --python 3.12 --target agent/.deps -r agent/requirements.txt` instead.
- The server takes ~10 s to start (it imports the scientific stack up front to avoid a Windows import deadlock).
  If Claude Code reports the `spectrolaminar` server timed out, start Claude Code with `MCP_TIMEOUT=60000`.
- S3 read access comes from `Frontend/backend/secrets/lightsail.env` (storage keys only). Set
  `SPECTRO_AGENT_NO_S3=1` to work from the local cache only.
