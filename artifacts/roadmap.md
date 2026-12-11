# Roadmap

Work deferred past the cycles the todo stack holds, one table row per item. An item moves into the
todo stack, with its full text, when its cycle opens; it is never in both files.

A row is `| id | theme | defect | waits | deferred-X.Y.Z |`: the item id, a short theme, the
defect in one line, the reason it waits (AGENTS.md section 11), and the cycle it is deferred to,
later than the declared version. `scripts/release_gate.py` STEP 0a refuses any row that breaks
this form, and `scripts/fact_gate.py` counts each row's id as a live item. Rows are grouped by theme;
within a theme they run in the order listed, dependencies first. A theme ending in `(validation)`
marks a validation, which the dashboard lists as not started.

Cycle `0.2.21` closed 2026-12-10 (`artifacts/rulings/2026-12-10.md`). Cycle `0.3.0` opened 2026-12-11 (`artifacts/rulings/2026-12-11.md`) for `vFLIP-GI` and `jnwb.rf` integration; *JNWB: Enabling Agentic Analysis of Neurodata Without Borders* (`30-01..30-06`, single publication plan in `artifacts/process/publication_plan.md`) is deferred to `0.4.0`.

## 0.4.0: JNWB: Enabling Agentic Analysis of Neurodata Without Borders (single publication)

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|
| 30-01 | 0.4.0 API cleanup and deprecation retirement | Execute the breaking-change and deprecation-removal ledger finalized in `21-03` around canonical namespaces (`nwb`, `mne`, `signal`, `spikes`, `spectral`, `laminar`, `connectivity`, `statistics`, `decoding`, `vis`, `jaxfne`). Check: retired aliases removed, `docs/api.md` and `skills/` synchronized, and `smoke_installed.py` passes with zero deprecation noise | `0.3.0` release and `0.4.0` opening ruling | deferred-0.4.0 |
| 30-02 | Declarative scientific contract formalization | Align `jnwb/_declarations.py`, `artifacts/fact_stack.md`, `scripts/fact_gate.py`, and `artifacts/process/frozen_validated.json` statically under `C_f = (D_f, P_f, Q_f, V_f)` with zero new runtime wrapper layers on public functions, separating statically/runtime-enforceable conditions from scientific judgment. Check: every public analysis primitive declares `D_f`/`P_f`/`Q_f`/`V_f`, composition checks pass, and zero runtime wrappers are added | `30-01` | deferred-0.4.0 |
| 30-03 | Worked examples and scientific validation portfolio (validation) | Publication requires worked examples across neuronal, population, spectral, spatial, and laminar analyses plus numerical verification, statistical calibration, synthetic and JaxFNE biophysical ground-truth recovery, and public-dataset replications establishing estimator accuracy, identifiability, and failure boundaries. Check: all worked examples, replication suites, and biophysical adversarial suites reproduce quantitatively with controls and uncertainty | `30-02` and `0.4.0` opening | deferred-0.4.0 |
| 30-04 | Agentic analysis evaluation (validation) | Publication requires substantiating agentic-analysis claims through representative workflows and matched-budget evaluation across `A0`, `A0+`, `A1`, `A2`, and `A3` (plus within-library contract-enforcement ablation where causal contract claims are made), reporting completion, correct refusal, false acceptance, false refusal, reproducibility, and cost. Check: pre-registered evaluation executed and full results including failures archived | `30-02` and `0.4.0` opening | deferred-0.4.0 |
| 30-05 | 0.4.0 package qualification and PyPI release | Independently qualify and publish `jnwb 0.4.0` as a standalone software release gate separate from manuscript submission. Check: `release_gate.py --published` exits `0` with zero skipped steps and byte-identical TestPyPI/PyPI artifacts | `30-01` to `30-04` and Hamm package release authorization | deferred-0.4.0 |
| 30-06 | Single manuscript and supplement submission | Assemble the single computational neuroscience toolbox manuscript (*JNWB: Enabling Agentic Analysis of Neurodata Without Borders*, `artifacts/process/publication_plan.md`, 7 sections: Introduction, Toolbox architecture, Worked examples, Scientific validation, Agentic analysis, Discussion, Code and data availability) pinning the published `v0.4.0` SHA/wheel and reproducible figure scripts under a separate submission gate. Check: manuscript, supplements, and reproducibility bundle pass independent audit and owner submission authorization | `30-05` and Hamm manuscript submission authorization | deferred-0.4.0 |
