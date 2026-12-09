---
name: jnwb-review
description: Review checks for jnwb. Lists artifact-specific checks for computation, tests, figures, docs, skills, statistics, and citations.
---

# jnwb-review — Review Checks

## 1. Trigger
Activate before reviewing, verifying, or approving any `jnwb` change (code, tests, figures, docs, skills, statistics, or citations). The domain skill supplies scientific rules; this skill supplies `jnwb` artifact checks.

## 2. Checks
Apply every row touched by the diff; mark untouched rows `N/A`.

| Artifact changed | `jnwb` checks |
|---|---|
| Computation or test | Units, dimensions, sign/orientation, limiting cases (`N=1`, zero, one bin); docstring equations match code term-for-term; log-last (`AGENTS.md` §4.2); `float32` and tolerances justified; new tests fail on planted defects; constants named with unit and source |
| Test module added or import changed | Wheel-leg import guard (`tests/test_test_imports_survive_the_wheel_leg.py`): `sys.path.append(str(ROOT_DIR))` before importing `scripts`/`tests` (never `insert(0, ...)`); verify in full suite |
| Helper unified or moved | Differential check over all real caller inputs and edge cases; planted-difference control fails; old public/test imports still resolve |
| Command/text parser or regex | Old vs new verdict table; seeded fuzz; 5 KB and 50 KB pathological timing bound; unread cases documented |
| Registry-hashed figure/code (`figure_registry.py` `CODE_FILES`) | Re-run `--write-registry` with checkout `PYTHONPATH`; diff changes only hashes; RNG draw sequences unchanged unless intended |
| Figure | Render both light and dark themes at final size; no clipping/overlap; axes/colorbars name quantity and unit; perceptual/zero-centered colormaps; true minus signs; values trace to computation |
| Docs or skill prose | Frozen identifiers, numbers, units, and citations byte-exact; every number recomputed from source; no propositions lost; `docs_form_gate.py` & `test_documentation_form.py` pass |
| Statistic reported | Names test, sidedness, `n`, multiple-comparison correction, CI level, exchangeability scheme, and `rng` |
| Citation | DOI shape and docstring agreement (`test_references_resolve.py`); primary source locator verified |

## 3. Reporting & Verification
Failed checks return `DEFECT` in `artifacts/skills/jnwb-fact-action` §4 format. Machine checks:

```bash
python -m pytest tests/test_figure_form.py tests/test_references_resolve.py tests/test_test_imports_survive_the_wheel_leg.py tests/test_figure_registry_current.py -q
python scripts/docs_form_gate.py
```
