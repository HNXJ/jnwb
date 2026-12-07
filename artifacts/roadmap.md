# Roadmap

Work deferred past the cycles the todo stack holds, one row per item. An item moves into the
todo stack, with its full text, when its cycle opens; it is never in both files.

A row is `| id | theme | defect | waits | deferred-X.Y.Z |`: the item id, a short theme, the
defect in one line, the reason it waits (AGENTS.md section 11), and the cycle it is deferred to,
later than the declared version. `scripts/release_gate.py` STEP 0a refuses any row that breaks
this form, and `scripts/fact_gate.py` counts each row's id as a live item. Rows are grouped by theme;
within a theme they run in the order listed, dependencies first. A theme ending in `(validation)`
marks a validation, which the dashboard lists as not started.

Cycle `0.2.20` opened 2026-12-07 (`artifacts/rulings/2026-12-07.md`, R1); all 18 `0.2.20` rows previously
listed here moved into `artifacts/todo_stack.md`.

## Surface validation

| ID | Theme | Defect | Waits | Release |
|---|---|---|---|---|
| 21-01 | Frozen-validated expansion across settled 0.2.16 to 0.2.20 functions (validation) | Functions added or optimized from 0.2.16 to 0.2.20 are not yet hashed in `artifacts/process/frozen_validated.json` with killing tests. Check: every settled public scientific primitive from 0.2.16 to 0.2.20 carries an independent verification entry and killing test passing Gate 19 | 0.2.20 completion | deferred-0.2.21 |
