# Analyzing with an Agent

`jnwb` separates into a scientific core (`operations + documentation + verification`) and an
AI-native routing layer (`core + skills`). Every skill task ends in one of four outcomes:
compose and execute, request a missing input, report a non-identifiable failure, or decline
an unsupported inference. This page says what reaches your machine from `pip install jnwb`,
what does not, and how to supply the rest. [Architecture](architecture.md) diagrams both
entry paths and the routing outcomes.

## What the installed package gives you

| Surface | Ships in the wheel | What it covers |
|---|---|---|
| The library | yes | Every symbol in `jnwb.__all__`, with docstrings |
| MCP server | yes (needs the `mcp` extra) | File inspection only: three tools, listed below |
| Skills | **no** | The routing and scientific safeguards |

An agent given only the installed package can discover the API from docstrings and
[the public API page](api.md). What it will not discover is the part that stops it producing
confident nonsense: averaging decibels, shuffling across a nested design, calling a lag
asymmetry a cause. Those live in the skills and in
[Common mistakes](common_mistakes.md).

## The MCP server

All three tools only read: the server reads NWB files and returns what it found. It writes nothing, and it has no tool that registers another tool. The table below is the whole surface, checked against the server's live registry: a tool without a row here fails that check.

Install the extra and run the module:

```bash
pip install "jnwb[mcp]"
python -m jnwb.mcp_server
```

| Tool | Signature | Returns |
|---|---|---|
| `inspect_nwb` | `(file_path)` | Structure and metadata: acquisitions, units, electrodes, every interval table with columns and sample values |
| `get_event_codes_and_timings` | `(file_path, event_group_path=None, code_column=None)` | Event and trial codes with their timestamps |
| `prepare_signal_reference` | `(file_path, dataset_path)` | A dataset's shape, scaling, timing and layout, and the jnwb call that reads it in physical units, without loading it |

Wire it into an MCP-speaking client the usual way:

```json
{
  "mcpServers": {
    "jnwb": {
      "command": "python",
      "args": ["-m", "jnwb.mcp_server"]
    }
  }
}
```

There is no analysis tool, by design: the analysis is a Python call, and the agent writes it.
MCP gets the agent to the point where it knows what the file contains: which table, which
column, which acquisition, what sampling rate. The code it writes next is then addressed
to the real layout instead of an assumed one.

## The skills

The skills live in [`skills/`](https://github.com/HNXJ/jnwb/tree/main/skills) in the
repository, and in the sdist. Each is a `SKILL.md` with a description and routing rules,
alongside an `agents/openai.yaml` manifest. To use them, clone the repository or unpack the
sdist and point your agent at that directory.

`pip install jnwb` does not deliver them, from the wheel or the sdist: the build installs
`jnwb/` and discards everything beside it. An installed copy therefore carries a pointer
rather than the files. `jnwb.SKILLS_URL` names the skills tree for the tag matching
the installed version, so an agent that has only the package can find the skills written
against the API it is holding:

```python
import jnwb

jnwb.SKILLS_URL  # 'https://github.com/HNXJ/jnwb/tree/v0.3.4/skills'
```

The sdist leaves out `docs/`, so a skill's repository-relative links resolve
only in a checkout.

The entry point is the router skill, `jnwb`. Its routing table, copied here, sends each task to
the skill that covers it:

| Task | Skill |
|---|---|
| NWB inspection, event onsets, paths, metadata, electrode addressing, census, MCP (`jnwb.nwb`) | `jnwb-nwb-data` |
| NWB writing, conversion (`jnwb.devour`, `jnwb.jaxfne`), transform, repair, integrity, validation, compression | `jnwb-nwb-io` |
| Experiment structure, interval tables, events, epochs, cycles, condition metadata | `jnwb-paradigm` |
| Spike trains, binning, raster/PSTH, onset latency, response tests, RF mapping, locking, smoothing (`jnwb.spikes`, `jnwb.rf`) | `jnwb-spiking` |
| Filtering, CAR/CMR referencing, band power, Morlet TFR, accumulation, coherence, phase-amplitude coupling (PAC), comodulograms, power/covariate trial stratification (`stratify_trials_by_power`, `match_trials_by_covariates`), artifact detection/repair on signal-agnostic continuous series (EEG, MEG, LFP, binned firing rates, or synthetic series; `jnwb.signal`) | `jnwb-lfp-spectral` |
| Laminar depth: vFLIP, vFLIP2, vFLIP-GI, vFLIP-Aperiodic-GI, xFLIP, zFLIP, CSD, layer labels, curation, probe geometry | `jnwb-laminar` (and `jnwb-nwb-data` for electrodes) |
| Bootstrap, permutations, FDR, RNG, covariate trial matching (`match_trials_by_covariates`) | `jnwb-statistics` |
| Linear SVM decoding, trajectories, jRSA, population geometry | `jnwb-population` |
| Directed coupling (Granger, PSI, transfer entropy) | `jnwb-connectivity` |
| Matplotlib figures, equal-trial rasters, vector export | `jnwb-figures` |
| Quality control: channel QC (`assess_channel_quality`), unit metrics/classes, WaveMAP, table audits, visual QC, result records | `jnwb-qc` |
| Plotly multi-panel figures, SVG/PNG/HTML export, sidecar (`vis` extra) | `jnwb-landmark-viz` |
| MNE-Python inspection, bidirectional NWB conversion, direct analysis (`mne` extra) | `jnwb-mne` |

The scientific safeguards, worth reading even if you never install a skill, are section 4 of
the [router skill](https://github.com/HNXJ/jnwb/blob/main/skills/jnwb/SKILL.md).

## Starting from your own arrays (no NWB file)

Any researcher or agent with regularly sampled `(n_trials, n_times)` or `(n_trials, n_channels, n_times)` arrays (EEG, iEEG, MEG, LFP, binned firing rates, or synthetic data) and an experimental design (`conditions`, `groups`/`blocks`, `fs_hz`) can run the full analysis and validation loop directly:

1. Declare the question and check feasibility (`jnwb.preflight`).
2. Verify positive and negative synthetic controls before scoring empirical data.
3. Control power/covariate confounds across conditions (`jnwb.stratify_trials_by_power`, `jnwb.match_trials_by_covariates`).
4. Run appropriate nulls (`surrogate_method="trial_shuffle"`, `jnwb.granger_time_reversed`, `jnwb.coherence_bias_floor`, `jnwb.permute_labels(..., scheme="within_group")`) and BH-FDR (`q_values` / `jnwb.StatisticalAnalysis.fdr_correct`).

## Without any of that

An agent with only the installed package and this documentation site needs these
instructions:

1. For an NWB file, start from [`00_your_own_file.py`](tutorials/00_your_own_file.md), which
   discovers a layout instead of assuming one; for plain arrays without an NWB file, see
   [Starting from your own arrays](#starting-from-your-own-arrays-no-nwb-file) and
   [Recipes](recipes.md).
2. Read [Common mistakes](common_mistakes.md) before writing analysis code, not after a
   result looks surprising.
3. Treat every jnwb refusal as the instruction it is. `AmbiguousIntervalTableError` names
   the tables, `ColumnNotFoundError` names the columns, and an unknown keyword argument names
   the options the function accepts. The fix is always to pass the missing argument, never to
   fall back to a default.

## Extending JNWB (contributors)

To add an estimator, runtime contract, or documentation page, follow the checklist in
[CONTRIBUTING.md](https://github.com/HNXJ/jnwb/blob/main/.github/CONTRIBUTING.md): declare
the public symbol in `jnwb/__init__.py`, add positive/negative/null tests, route the symbol
in its owning skill under `skills/` (verified automatically by `tests/test_skills_validation.py`),
add a fragment under `artifacts/changelog.d/`, and run the test suite and docs build.
