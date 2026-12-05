# jnwb publication fast track — 2026-12-04

Owner request: prepare the preprint and JOSS submission in the upcoming days. Proposed execution packet; no release or submission authorization.

Baseline: dev `947187b4b7e4c2bde6a871e3bb28388e69179597` (PR #51 opened at `610634dd`, reconciled onto Wave 1 completion `947187b4`; non-release-blocking, `0.2.19` cycle scope unchanged). The current todo stack is `0.2.19`; `0.2.18` closure is recorded in `artifacts/rulings/2026-12-04.md`. `README.md` already describes dataset-independent NWB operations and agent-facing skills and links a Zenodo DOI (`10.5281/zenodo.22949846`). Reuse these assets; verify their exact release correspondence. Day 1 inventory: `artifacts/evidence/0.2.19/joss_day1_inventory.md`.

Message: NWB-native, composable electrophysiology analysis with explicit statistical and signal contracts, usable directly or through domain skills.

| Candidate claim | Starting evidence | Closing check |
|---|---|---|
| NWB-to-analysis composition | `README.md`, `docs/api.md`, `skills/jnwb/SKILL.md` | Clean installed-release workflow on accessible pinned NWB data |
| Statistical and signal integrity | `AGENTS.md`, `artifacts/process/frozen_validated.json`, existing calibration and replication receipts | Claim-to-test mapping; units, exchangeability, nulls, uncertainty and known limits checked |
| Laminar and spike-field workflows | `README.md`, existing docs and replication dashboard | Representative reproducible examples with pinned inputs and outputs |
| Research use | Omission and OCMA cases | Cite actual executed workflows, data/version and receipts; no unverified adoption or counts |
| Agent-ready interfaces | `artifacts/agents.md` and shipped skills | Demonstrate supported calls and failure/refusal behavior; no autonomous discovery claim |

Compare Elephant, Neo, MNE-Python, SpikeInterface and PyNWB at specific supported workflow level; cite primary sources. Keep study-specific hypotheses outside `jnwb`.

## Execution: next 3–7 days (target, not acceptance promise)

1. Day 1: inventory existing manuscripts, bibliography, figures, release receipts, documentation, replication cards and research uses. Verify public iterative history and current official JOSS eligibility, AI policy, required sections and preprint overlap policy (`https://joss.readthedocs.io/en/latest/`). Record dated sources in `artifacts/evidence/0.2.19/joss_day1_inventory.md`. Identify the earliest eligible submission and any owner decisions.
2. Days 1–2: reuse existing manuscript material; map each claim to exact source, version, receipt and limitation. Draft separate preprint and JOSS outlines; reconcile with existing manuscript paths rather than creating parallel drafts. JOSS paper: concise summary, need, field comparison, design, research impact, AI disclosure and other sections required by current policy. No unsupported novelty, numbers or authorship.
3. Days 2–3: pin the smallest suitable published release; independently install and run a short representative example and relevant tests. Check license, contribution/support instructions, citation metadata, archival DOI, CI and docs. Repair only submission-blocking gaps; retain current release obligations and frozen scientific criteria.
4. Days 3–5: complete manuscript drafts and bibliography; build/render with venue-supported tooling; independent non-writer review of claims, citations, figures, reproducibility and eligibility. Human author verifies AI-assisted work and handles editorial communication according to current policy.
5. Days 5–7: present owner-ready preprint and JOSS submission packets with exact release SHA, artifacts, remaining blockers and review receipts. Submit only on explicit owner authorization and passing venue/project gates. No forced stagger between repositories; submit independently when ready.

Status: reconciled onto `dev@947187b4` (PR #51 closed); Day 1 inventory and skip/xfail classification recorded in `artifacts/evidence/0.2.19/joss_day1_inventory.md`; public-history eligibility and manuscript drafting proceed concurrently with Wave 2.
