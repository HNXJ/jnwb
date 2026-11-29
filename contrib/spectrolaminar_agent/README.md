# Spectrolaminar analysis agent (for discussion, not for merge)

This is a copy of the Bastos Lab analysis agent. It is an MCP server for Claude Code that runs on top of the lab's Spectrolaminar Analysis Tool (the vFLIP-GLO website) and uses jnwb. It is here so the code can be read next to jnwb; it is not proposed for merging.

**It does not run from this folder, and it breaks the jnwb boundary rules.** It imports the website pipeline (`Frontend/backend` in the vFLIP-GLO repo), so it breaks B1. It also contains GLO and omission condition handling and area names, so it breaks B2. The canonical copy lives in the vFLIP-GLO repo under `agent/`.

| File | Role |
|---|---|
| `mcp_server.py` | MCP server: L4 per probe from several vFLIP versions, MUA and CSD, compared with human picks; a jnwb vFLIP2 cross-check; a derived cache built from NWB files; event-aligned and pooled laminar contrasts |
| `conditions.py` | Reading NWB event tables, epochs, band power, bad-channel repair |
| `process_nwbs.py`, `refresh_l4.py` | Batch jobs: reduce NWB files to the derived cache; refresh the L4 table |
| `make_report.py`, `omission_report.py` | HTML and PDF reports built from the derived cache |
| `launch.py`, `mcp.json.example` | How Claude Code starts the server on Windows |
| `CLAUDE.md`, `skills/l4-review/` | Agent instructions and an L4 review skill |

jnwb functions it uses:
- `jnwb.laminar` vFLIP2, as an independent L4 check;
- `jnwb.statistics.cluster_permutation_test`, run within probes.

Two generic pieces could become jnwb functions, each with synthetic tests:
- resampling per-probe depth profiles onto a common grid relative to a crossover;
- a pooled laminar contrast with within-probe shuffles and a per-probe sign test.

Discussion: HNXJ/jnwb#46.
