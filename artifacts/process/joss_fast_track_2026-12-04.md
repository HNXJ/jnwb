# jnwb publication fast track — 2026-12-04

Owner request: prepare the preprint and JOSS submission in the upcoming days. Proposed execution packet; no release or submission authorization.

Baseline: dev 610634dd6992dc955932a5ba5a3d5da31f771cd6. The current todo stack is 0.2.19; 0.2.18 closure is recorded in artifacts/rulings/2026-12-04.md. README already describes dataset-independent NWB operations and agent-facing skills and links a Zenodo DOI. Reuse these assets; verify their exact release correspondence.

Message: NWB-native, composable electrophysiology analysis with explicit statistical and signal contracts, usable directly or through domain skills.

| Candidate claim | Starting evidence | Closing check |
|---|---|---|
| NWB-to-analysis composition | README, docs/api.md, skills/jnwb/SKILL.md | Clean installed-release workflow on accessible pinned NWB data |
| Statistical and signal integrity | AGENTS.md, frozen_validated.json under artifacts/process, existing calibration and replication receipts | Claim-to-test mapping; units, exchangeability, nulls, uncertainty and known limits checked |
| Laminar and spike-field workflows | README, existing docs and replication dashboard | Representative reproducible examples with pinned inputs and outputs |
| Research use | Omission and OCMA cases | Cite actual executed workflows, data/version and receipts; no unverified adoption or counts |
| Agent-ready interfaces | artifacts/agents.md and shipped skills | Demonstrate supported calls and failure/refusal behavior; no autonomous discovery claim |

Compare Elephant, Neo, MNE-Python, SpikeInterface and PyNWB at specific supported workflow level; cite primary sources. Keep study-specific hypotheses outside jnwb.

## Execution: next 3–7 days (target, not acceptance promise)

1. Day 1: inventory existing manuscripts, bibliography, figures, release receipts, documentation, replication cards and research uses. Verify public iterative history and current official JOSS eligibility, AI policy, required sections and preprint overlap policy (https://joss.readthedocs.io/en/latest/). Record dated sources; public history remains UNKNOWN until checked. Identify the earliest eligible submission and any owner decisions.
2. Days 1–2: reuse existing manuscript material; map each claim to exact source, version, receipt and limitation. Draft separate preprint and JOSS outlines; reconcile with existing manuscript paths rather than creating parallel drafts. JOSS paper: concise summary, need, field comparison, design, research impact, AI disclosure and other sections required by current policy. No unsupported novelty, numbers or authorship.
3. Days 2–3: pin the smallest suitable published release; independently install and run a short representative example and relevant tests. Check license, contribution/support instructions, citation metadata, archival DOI, CI and docs. Repair only submission-blocking gaps; retain current release obligations and frozen scientific criteria.
4. Days 3–5: complete manuscript drafts and bibliography; build/render with venue-supported tooling; independent non-writer review of claims, citations, figures, reproducibility and eligibility. Human author verifies AI-assisted work and handles editorial communication according to current policy.
5. Days 5–7: present owner-ready preprint and JOSS submission packets with exact release SHA, artifacts, remaining blockers and review receipts. Submit only on explicit owner authorization and passing venue/project gates. No forced stagger between repositories; submit independently when ready.

Integration: keeper reconciles this proposal into the existing publication plan and canonical todo stack, deduplicates existing tasks and records the next closing check. Do not merge this draft PR until repository documentation/state gates and independent review pass; delete its temporary branch after integration. No source, frozen evidence, goal/fact or release changes in this packet.

Status: planning only. Runtime gates, independent review, public-history eligibility and current venue-policy verification pending. Jarness main ref observed 1d4ab76d905434db8eed761a8ac673c5d154eaea.