# Roadmap

Work deferred past the cycles the todo stack holds, one table row per item. An item moves into the
todo stack, with its full text, when its cycle opens; it is never in both files.

A row is `| id | theme | defect | waits | deferred-X.Y.Z |`: the item id, a short theme, the
defect in one line, the reason it waits (AGENTS.md section 11), and the cycle it is deferred to,
later than the declared version. `scripts/release_gate.py` STEP 0a refuses any row that breaks
this form, and `scripts/fact_gate.py` counts each row's id as a live item. Rows are grouped by theme;
within a theme they run in the order listed, dependencies first. A theme ending in `(validation)`
marks a validation, which the dashboard lists as not started.

Cycle `0.2.21` closed 2026-12-10 (`artifacts/rulings/2026-12-10.md`). Cycle `0.3.0` closed 2026-12-12 (`artifacts/evidence/0.3.0/release_receipt_0.3.0.md`, `9a9e2833`). Cycles `0.3.1` (`667b5d44`, `2026-12-16`), `0.3.2` (`ef5c89fb`, `2026-12-17`), `0.3.3` (`34239c27`, `2026-12-17`), `0.3.4` (`691c9b89`, `2026-12-21`, `artifacts/evidence/0.3.4/release_receipt_0.3.4.md`), `0.3.5` (`ee081318`, `2026-12-23`, `artifacts/evidence/0.3.5/release_receipt_0.3.5.md`), and `0.3.6` (`645f9683`, `2026-12-25`, `artifacts/evidence/0.3.6/release_receipt_0.3.6.md`) closed; provisional `0.3.x` ceiling is `0.3.11` (`artifacts/rulings/2026-12-14.md`, `artifacts/rulings/2026-12-21.md`; planning constraint, not mandatory deliverables). No release until `2026-12-31` (`artifacts/rulings/2026-12-25.md`). Publication items `30-03` (completed `b7e159d0`) and `30-04` (completed `39ce36c8`/`1867d3b7`) are closed; `30-06` remains in `artifacts/todo_stack.md` for the `p8.2` manuscript (`0.3.4`-aligned; `20` historical receipts preserved verbatim, Stage 13/15 owner-held); nonessential `0.4.0` feature and breaking-API work remains deferred here.

The reconciled release sequence `0.3.5` to `0.4.0` (three-consumer revalidation, spike-CSR evaluation, migration gates; ruled `2026-12-21` in `artifacts/rulings/2026-12-21.md`) is `artifacts/process/roadmap_0.3.5-0.4.0.md`.

## 0.4.0: Nonessential feature and API cleanup (deferred)

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|
| 30-01 | 0.4.0 API cleanup and deprecation retirement | Execute the breaking-change and deprecation-removal ledger (`artifacts/process/v0_3_0_candidates.md`, finalized in `21-03`, plus `DEFAULT_BANDS`, `TFRAnalyzer.trial_average(epochs=)`, `vis/spiking.py(win_ms=None)`, and `viz.py(x_span=None)`) around canonical namespaces (`nwb`, `mne`, `signal`, `spikes`, `spectral`, `laminar`, `connectivity`, `statistics`, `decoding`, `vis`, `jaxfne`). Check: retired aliases removed, `docs/api.md` and `skills/` synchronized, and `smoke_installed.py` passes with zero deprecation noise | `0.4.0` opening ruling | deferred-0.4.0 |
| 30-02 | Declarative scientific contract formalization | Align `jnwb/_declarations.py`, `artifacts/fact_stack.md`, `scripts/fact_gate.py`, and `artifacts/process/frozen_validated.json` statically under `C_f = (D_f, P_f, Q_f, V_f)` with zero new runtime wrapper layers on public functions, separating statically/runtime-enforceable conditions from scientific judgment. Check: every public analysis primitive declares `D_f`/`P_f`/`Q_f`/`V_f`, composition checks pass, and zero runtime wrappers are added | `30-01` and `0.4.0` opening | deferred-0.4.0 |
| 30-09 | Declarative contract runtime-parity validation (validation) | Validate post-0.4.0 breaking API cleanup and declarative contracts across all exported primitives without new runtime wrappers. Check: composition and boundary checks pass across all canonical namespaces | `30-01` and `30-02` | deferred-0.4.0 |
| 30-05 | 0.4.0 package qualification and PyPI release | Independently qualify and publish `jnwb 0.4.0` as a standalone software release gate separate from manuscript submission. Check: `release_gate.py --published` exits `0` with zero skipped steps and byte-identical TestPyPI/PyPI artifacts | `30-01`, `30-02`, `30-09`, and Hamm package release authorization | deferred-0.4.0 |
| 34-05 | Split `pyproject.toml` `[all]` extra into user vs dev/GPU extras | `pyproject.toml:120` `[all]` bundles `gpu` and dev/test/docs extras together; split into clean user-facing `[all]` vs `[dev]`/`[gpu]` at `0.4.0` per `artifacts/rulings/2026-12-18.md`. Check: `pyproject.toml` extras cleanly separate runtime and dev/GPU dependencies and `release_gate.py` floor checks pass | `0.4.0` opening ruling | deferred-0.4.0 |
