# JNWB: Enabling Agentic Analysis of Neurodata Without Borders

- **Status:** Canonical single publication plan for JNWB (ruled 2026-12-11, `artifacts/rulings/2026-12-11.md`; `0.3.0` baseline `9a9e28338fd8f5762d6aa76c8d79eb6138848ff6` released and publication programme active per `artifacts/rulings/2026-12-12.md`; mapped to `30-03`, `30-04`, `30-06` in `artifacts/todo_stack.md`).
- **Supersession:** Consolidates all prior publication tracks into **one publication**, superseding the earlier working title *From Recordings to Evidence: Validated Electrophysiological Analysis for Humans and AI Agents* (`artifacts/rulings/2026-12-09.md`) and the `0.2.19` dual-track JOSS/preprint fast-track notes (`artifacts/archive/0.2.19/joss_fast_track_2026-12-04.md`).
- **Boundaries:** Package qualification and release (`30-05`) and manuscript submission (`30-06`) remain separate owner-authorized gates; unpublished downstream empirical outcomes remain protected by the `B1`/`B2` empirical firewall.

## Manuscript objective

Present JNWB as a unified neurophysiological data analysis toolbox designed for human researchers and AI agents working with Neurodata Without Borders (NWB).

The central contribution is the organization of scientific analysis into a consistent, composable and verifiable computational framework. Individual analysis methods demonstrate the utility of this framework rather than define its novelty.

## Five principal contributions

1. **Unified analysis:** Consistent access to and analysis of neurophysiological recordings in NWB format.
2. **Agentic analysis:** Discoverable operations, explicit input–output contracts and structured results supporting autonomous scientific workflows.
3. **Scientific composition:** Integration of reusable methods across neuronal, population, spectral, spatial and laminar analyses.
4. **Scientific validation:** Numerical verification, statistical calibration, synthetic recovery and reproducible analysis.
5. **Research applications:** Worked examples demonstrating human-directed and agentic neurophysiological investigations.

## Manuscript structure

1. Introduction
2. Toolbox architecture
3. Worked examples
4. Scientific validation
5. Agentic analysis
6. Discussion
7. Code and data availability

## Writing and presentation requirements

- Follow the scientific register of the foundational NWB paper, DynaSim and the relevant methodological source publications.
- Use established neurophysiological and computational terminology.
- Use one term per concept consistently throughout the manuscript.
- Define new terminology only when existing terminology is insufficient.
- Prefer short, direct sentences and compact paragraphs.
- Connect scientific questions, mathematical definitions, executable code and results.
- Avoid promotional language, internal development jargon, unnecessary abstractions and repetitive qualifications.
- Keep implementation details subordinate to scientific utility.
- Use figures to communicate scientific workflows and results rather than enumerate software features.
- Distinguish demonstrated capabilities from intended applications.
- Substantiate agentic-analysis claims through representative workflows and explicit evaluation.

The manuscript should read as a computational neuroscience toolbox paper, not an AI systems paper or software development report.
