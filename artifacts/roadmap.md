# Roadmap

Work deferred past the cycles the todo stack holds, one table row per item. An item moves into the
todo stack, with its full text, when its cycle opens; it is never in both files.

A row is `| id | theme | defect | waits | deferred-X.Y.Z |`: the item id, a short theme, the
defect in one line, the reason it waits (AGENTS.md section 11), and the cycle it is deferred to,
later than the declared version. `scripts/release_gate.py` STEP 0a refuses any row that breaks
this form, and `scripts/fact_gate.py` counts each row's id as a live item. Rows are grouped by theme;
within a theme they run in the order listed, dependencies first. A theme ending in `(validation)`
marks a validation, which the dashboard lists as not started.

Cycle `0.2.21` opened 2026-12-10 (`artifacts/rulings/2026-12-10.md`); all `0.2.21` rows moved into `artifacts/todo_stack.md`. `0.3.0` remains deferred, with its eventual purpose defined as scientific interface maturation (`artifacts/rulings/2026-12-11.md`).

## 0.3.0: From Recordings to Evidence (bioRxiv / arXiv publication)

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|
| 30-01 | 0.3.0 API cleanup and deprecation retirement | Execute the breaking-change and deprecation-removal ledger finalized in `21-03` around canonical namespaces (`nwb`, `mne`, `signal`, `spikes`, `spectral`, `laminar`, `connectivity`, `statistics`, `decoding`, `vis`, `jaxfne`). Check: retired aliases removed, `docs/api.md` and `skills/` synchronized, and `smoke_installed.py` passes with zero deprecation noise | `0.2.21` flush release and `0.3.0` opening ruling | deferred-0.3.0 |
| 30-02 | Declarative scientific contract formalization | Align `jnwb/_declarations.py`, `artifacts/fact_stack.md`, `scripts/fact_gate.py`, and `artifacts/process/frozen_validated.json` statically under `C_f = (D_f, P_f, Q_f, V_f)` with zero new runtime wrapper layers on public functions, separating statically/runtime-enforceable conditions from scientific judgment. Check: every public analysis primitive declares `D_f`/`P_f`/`Q_f`/`V_f`, composition checks pass, and zero runtime wrappers are added | `30-01` | deferred-0.3.0 |
| 30-03 | Deep experimental replications and biophysical ground truth (validation) | Publication requires 4 to 6 deep laminar and multi-area experimental replications on public datasets plus synthetic and JaxFNE biophysical ground-truth and adversarial validation portfolios establishing estimator accuracy, identifiability, and failure boundaries. Check: all replication and biophysical adversarial suites reproduce quantitatively with controls and uncertainty | `30-02` and `0.3.0` opening | deferred-0.3.0 |
| 30-04 | Controlled agentic scientific reliability benchmark (validation) | Publication requires matched-budget library-independent electrophysiology tasks across `A0`, `A0+`, `A1`, `A2`, and `A3` (plus within-library contract-enforcement ablation where causal contract claims are made), reporting correct completion, correct refusal, false acceptance, false refusal, reproducibility, and cost. Check: pre-registered benchmark executed and full results including failures archived | `30-02` and `0.3.0` opening | deferred-0.3.0 |
| 30-05 | 0.3.0 package qualification and PyPI release | Independently qualify and publish `jnwb 0.3.0` as a standalone software release gate separate from manuscript submission. Check: `release_gate.py --published` exits `0` with zero skipped steps and byte-identical TestPyPI/PyPI artifacts | `30-01` to `30-04` and Hamm package release authorization | deferred-0.3.0 |
| 30-06 | bioRxiv and arXiv manuscript and supplement submission | Assemble the venue-neutral preprint (*From Recordings to Evidence: Validated Electrophysiological Analysis for Humans and AI Agents*, ~8 main figures and supplements) pinning the published `v0.3.0` SHA/wheel and reproducible figure scripts under a separate submission gate. Check: manuscript, supplements, and reproducibility bundle pass independent audit and owner submission authorization | `30-05` and Hamm manuscript submission authorization | deferred-0.3.0 |
