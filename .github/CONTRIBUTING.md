# Contributing to jnwb

Everything you need to make a change and get it merged: the mechanics first, then the
rules a change is held to. The working rules for agents and the repository map live in
[`AGENTS.md`](../AGENTS.md). The contracts a *caller* can rely on -- randomness, devices,
shapes, units, and what each operation does when it cannot support a fit -- are
documentation, in
[`docs/10_operation_specifications.md`](../docs/10_operation_specifications.md).

## Setup

Python 3.12 or newer. `pyproject.toml` declares the supported versions. The CI matrix runs on Ubuntu
only (ruling 2026-11-28). A minor release's CI runs the floor, 3.12, and 3.15: two legs, plus a
non-blocking pandas 3 leg on 3.13. A major release runs every declared version. So a change must work across the whole declared range, not only at its ends.

```bash
git clone https://github.com/HNXJ/jnwb.git     # with a GitHub SSH key: git@github.com:HNXJ/jnwb.git
cd jnwb
python -m venv .venv
.venv/Scripts/activate        # Windows;  source .venv/bin/activate  elsewhere
pip install -e ".[test,docs,vis,wavemap,mne]"
```

These are the extras CI installs for the suite; collection imports `jnwb.vis`, which needs
Plotly from `vis`, and `tests/test_wavemap.py` clusters with umap-learn and networkx from
`wavemap`. Optional extras: `mcp` (the MCP server), `torch` and `gpu` (CuPy) for the
accelerated paths, `all` for everything. kaleido 1.x renders the SVG and PNG exports in a
Chrome it does not bundle: install one with `kaleido_get_chrome` (or `kaleido.get_chrome_sync()`
in Python), or point `BROWSER_PATH` at an existing Chrome or Chromium. The GPU paths fall back
to CPU with a warning when their dependency is absent, so you can work on most of the library
without them.

Verify the install:

```bash
python -m pytest tests/ -q
```

CI runs on Ubuntu. A minor release tests the floor and the newest declared version, and a major
release tests every declared version, so a version the package claims is a version CI runs at
a major release. On a Windows development host, pytest's temporary directory must sit outside the repo, passed as
an explicit `--basetemp` argument; on the checkout's drive the tests that clone the tree
hardlink it, across drives they copy. Do not set it through the `PYTEST_ADDOPTS` environment
variable: that value reaches every pytest the harness spawns as a subprocess, including the
mutation-harness runs, and breaks them. A test that needs an optional extra skips when the extra is absent and names
it; `release_gate.py` refuses to run without every extra the suite uses, so no such skip
reaches a release.

## Branches

`dev` is where work lands. `main` holds releases and moves by merging `dev` into it with a
merge commit, not a fast-forward (step 3 of [Releasing](#releasing)).

Branch from `dev`, and open the pull request against `dev`. Push directly to `dev` only for
work you have run the full checks on. Never force-push either branch.

## Before you push

Three checks, in this order. All three run in CI, so running them locally only saves you a
round trip.

```bash
python -m pytest tests/ -q
python scripts/harness_gate.py
python scripts/docs_build.py
```

- **The suite**: run `python -m pytest tests/ -q` before pushing; all tests should pass on your
  interpreter. Run it on 3.12 as well if your
  change touches anything version-sensitive. It needs pytest-xdist, from the `test` extra:
  `pyproject.toml` passes `--dist=loadgroup`, so `-p no:xdist` is a usage error.
- **`harness_gate.py`**: 22 repository gates. They check the project boundary, skill-tree
  uniqueness, machine-local paths in tests, the root allowlist, public symbols documented, and
  forbidden study tokens on the Gate 6 scan surface. They check package/`pyproject.toml` version
  agreement, the Python floor and its agreement across classifiers, the CI matrix,
  `.readthedocs.yaml`, `README.md` and `docs/install.md`, `docs/api.md` against `__all__` and the
  generator, and docs versions derived from `__version__`. They check for an unowned importable
  package at the root, project identifiers in code, NWB onboarding alignment, repository-process
  vocabulary in `docs/`, and stack identifiers in `jnwb/`, `docs/` and the files its pages include.
  They check stack form and the process records. With no mapping table, `AGENTS.md` and
  `.github/CONTRIBUTING.md` keep every obligation clause of the newest `v*` tag HEAD descends
  from, verbatim or reworded with half its words and all its obligation words; with no such tag,
  the gate fails. They check line-ending consistency, stack pointers that resolve, the
  `docs/api.md` Type column and parameter kinds against the runtime object, and frozen-validated
  functions against their verified bodies. They check the HEAD recorded in `artifacts/state.md`
  against the live one when that generated file is present. Gate 20 only reads it; regenerate with
  `python scripts/reconstruct_state.py`. They check the computational contract of
  `scripts/computational_contract_gate.py` and the typed facts of `scripts/fact_gate.py`. Each fact
  is HELD, VIOLATED or UNHELD on the fact graph `scripts/build_fact_graph.py` generates, and
  VIOLATED fails. `artifacts/fact_graph.json` is that graph written out, and is never committed.
  The gates fail on structure, not behavior.

**Frozen-validated functions.** `artifacts/process/frozen_validated.json` lists functions whose body
was verified by someone other than its author and had a mutant killed by the tests it names.
Each entry records the SHA-256 of the function's syntax tree without docstrings or comments,
so rewording a docstring or reformatting leaves it frozen and any change to the code does not.
Gate 19 fails when a frozen body changes. Such a change either carries a new independent
verification and kill, recording the new hash and commit, or removes the entry. A function is
admitted only with that verification, a kill, and no open todo entry naming it; reviews may
skip an entry whose hash still matches.
- **`python scripts/docs_build.py`** — strict MkDocs via the same interpreter as pytest.
  Read the Docs sets `fail_on_warning`, so a warning here is a failed publish.

A fourth check exists and is **not** part of this sequence:

```bash
python scripts/release_gate.py
```

- **`release_gate.py`**: first refuses the release while `artifacts/state.md` is present and
  records another HEAD, or the working tree has an uncommitted
  change. It refuses while the open stack holds a row, a todo item is still required for this
  cycle, or the closure receipt is missing or nonzero (`artifacts/rulings/standing.md` §11, condition 3). It refuses
  while the committed `artifacts/benchmarks/performance/peak_memory.json` names a version other
  than the one the tree declares. It refuses while an operation in that record grew more than 20%
  and at least 5 MiB over the previous release, unless the declared version's `CHANGELOG.md`
  section names it (`peak_memory_growth_violations` in `scripts/release_gate.py`).
  It then runs every check that takes minutes, and the suite last, so a failure costs minutes
  rather than a full run. It runs the harness gate, builds the wheel, installs it in a clean venv,
  smoke-tests the installed package and runs the tutorials against it. These checks catch packaging
  mistakes (a module missing from the wheel, a broken extra) that the suite cannot see. Last it
  runs the suite in parallel and prints its wall time and ten slowest tests. It also prints the
  peak memory of a fixed set of operations with `scripts/measure_peak_memory.py`, which writes
  nothing and fails above `PEAK_THRESHOLD_MIB`, the 0.2.7 peak plus 25%. An operation's peak is
  its peak resident size above its resident size before it. The value is exact on Linux, where
  the peak is reset first. On Windows it is labeled exact or an upper bound, since
  its peak cannot be reset; the script's docstring tables each platform. It also resolves the **CI conclusion for the exact
  commit you are qualifying** and refuses to pass when CI is not green. It judges each matrix
  leg, not the aggregate, because a job with `needs:` reports `skipped` rather than `failure` when its
  dependency fails. Run it before tagging, not before pushing. It needs network access to
  build an environment and an authenticated `gh` to read the pipeline. No CI job executes
  it: the workflow imports `forbidden_entries` from it to check the built artifacts and never
  calls its `main`. The script's module docstring lists every step in the order it runs, and
  `tests/test_module_docstrings_match_their_code.py` holds that list to the steps.

  If `gh` is unavailable, unauthenticated, or the commit has no finished run, the CI step
  reports *unresolved* and the gate stops. That is deliberate: the alternative passes hardest
  exactly when the release is least verifiable. `JNWB_SKIP_CI_CHECK=1` proceeds anyway and
  says loudly in the log that the tag carries no CI evidence.

Stage exact paths. `git add .` sweeps in build output and scratch files.

## What goes in a change

- **Smallest change that reaches the acceptance you defined.** No drive-by edits.
- **A test for every fix.** A corrected bug gets a regression test that fails without the
  fix — see [Testing rule](#testing-rule) below for the probe classes expected.
- **Docs and skills in lockstep.** Changing a public symbol means updating `docs/` and
  `skills/` in the same commit.
- **A changelog fragment** for anything a user would notice: one file,
  `artifacts/changelog.d/<name>.<category>.md`, holding `- ` bullets in the form of `CHANGELOG.md`, with
  `<category>` one of `breaking`, `added`, `changed`, `deprecated`, `removed` or `fixed`.
  Two changes then touch two files and merge without conflict.
  Breaking changes say what breaks and how to keep the old behaviour.
- **A citation** for a published method, in the docstring and in `docs/references.md`,
  with a DOI you resolved rather than one you recalled.

## Extension rule

A new function, class, or constant belongs in `jnwb` **only when it is generic across neuroscience/NWB datasets** and has a clear mathematical or data-processing meaning independent of a particular experiment.

```
                          [ Generic Mathematical / Signal / NWB Primitive ]
                                                  │
                         Is it dataset-agnostic and experiment-independent?
                                          ┌───────┴───────┐
                                         YES              NO
                                          │               │
                                   ┌──────▼──────┐ ┌──────▼──────────────┐
                                   │ Add to jnwb │ │ Keep in downstream  │
                                   │    core     │ │ project / analysis  │
                                   └─────────────┘ └─────────────────────┘
```

- **In Core (`jnwb/`)**: Generic Morlet wavelets, PSD estimation, spike-LFP phase locking, temporal alignment, FDR multiple testing, linear SVM decoding, causal smoothing, NWB file inspection and channel addressing.
- **Outside Core**: Experiment-specific condition identifiers (e.g. task sequence codes, stimulus condition names), task timing protocols, custom area grouping rules, study-specific publication figures, biological hypothesis interpretations, and ad-hoc analysis notebooks.

## Code rules and quality standards

All code in `jnwb` must satisfy the following implementation standards:

1. **Small Composable Primitives**: Functions perform one well-defined operation. Complex workflows are composed from modular primitives rather than monolithic scripts.
2. **Explicit Dimensions, Units & Coordinates**: Always specify physical units (e.g. `fs: float` in Hz, time in seconds, frequencies in Hz). Never confuse array indices with physical coordinate values.
3. **Stable Terminology**: Use standardized parameter names across modules (`fs` or `sampling_rate`, `time_window`, `freq_range`, `alpha`, `rng`).
4. **Typed Public Signatures**: Type-annotate public function arguments and return types.
5. **Deterministic Behavior & Explicit RNG**: Functions requiring stochasticity (permutation, bootstrap, cross-validation) accept `rng: RNGLike` (`jnwb._rng`, an `int` seed, a `np.random.Generator`, or `None`) and resolve it through `resolve_rng`. **The default in the signature is the seed the function will use**: `DEFAULT_SEED` (42), or the literal that function has always used, or no default where the caller must choose. So `inspect.signature` and `help()` report the stream a bare call draws. Wrap it in `_rng.Default(...)` when the parameter carries a deprecated alias and "not supplied" must stay distinguishable from an explicit `None`. `None` means fresh OS entropy, and a body must never resolve it to a fixed seed: five functions declared `rng=None` and then ran `np.random.default_rng(42)`, so two calls a caller believed were independent shared one null and agreed exactly. `jnwb/_rng.py` records that repair (05-35). Default to `None` only where fresh entropy per call is the intended contract. `tests/test_rng_control.py` holds the live signatures against this paragraph, so the two cannot drift apart. **Never mutate global state** (`np.random.seed()`).
6. **No Hidden Filesystem Assumptions**: Never hardcode relative paths, machine-specific drive letters, or external network dependencies in library functions.
7. **No Silent Numerical Clipping / Censoring**: Never silently clamp, filter, or discard invalid values unless explicitly requested by a parameter.
8. **Explicit Boundary / Failure States**: When a fit hits parameter bounds or optimization fails, return explicit status flags (e.g. `bound_status: "lower" | "upper" | None`) rather than masking errors as valid interior solutions.
9. **Cost-Justified Vectorization & Streaming**: Vectorize NumPy/SciPy operations where profiling shows a bottleneck; use streaming accumulators (`TFRAccumulator`) for memory-intensive multi-trial arrays.
10. **Behavior-Preservation Optimization**: Never refactor or optimize code without existing behavioral tests passing before and after.
11. **Computational Order From a Measurement or a Reference**: Record an operation's order from its runtime measured across input sizes or from its published reference, never from the shape of its loops. A reading of the loops was wrong on six operations, in both directions.

## Public API rule

The top-level `jnwb` namespace is intentionally curated.

$$\text{New Public Symbol} \iff \text{Implementation} + \text{Tests} + \text{Documentation} + \text{Skill Routing}$$

- **Internal vs. Public**: Helper functions, intermediate utilities, and implementation details must remain private (prefixed with `_`) and un-exported in `__all__`.
- **No Inventions**: Never document or export unverified symbols.
- **Intake**: A downstream agent reads `jnwb.preflight(question, input_path)` as data: `outcome`, `reason`, `missing`, and the input file's `input_sha256` and `input_path`.
- **Breaking Changes**: Breaking changes to public signatures require an explicit deprecation cycle with informative `DeprecationWarning` or `FutureWarning` notices before removal.

## Testing rule

Every module must be protected by deterministic test coverage in `tests/`. Tests must include diagnostic probes covering:

- **Identity**: Identity inputs yield expected mathematical identities ($X = X$, correlation of identical signals = 1).
- **Sign**: Inversions, negative latencies, or anti-correlations yield correct signs.
- **Scale**: Linear scaling of input signals propagates mathematically through operators.
- **Shape**: Correct multi-dimensional output array shapes across single-trial, multi-trial, single-channel, and multi-channel configurations.
- **Boundary**: Edge cases, zero inputs, single-element arrays, Nyquist boundaries, and parameter bounds.
- **State Isolation**: Guarantee that function execution leaves global RNG, global matplotlib state, and filesystem state untouched.
- **Composition**: Output of upstream primitives safely feeds into downstream analyzers.
- **Numerical Stability**: Safeguards against divide-by-zero, NaN propagation, ill-conditioned matrices, and float precision overflow.
- **Regression Tests**: Every corrected bug or edge case must be accompanied by an adversarial regression test.

### Mutation runs go through the harness

A mutation run — editing the tree to check that a test can fail, then restoring it — must use
`scripts/mutation_harness.py`. Do not hand-roll one.

The harness derives its state directory from the worktree being operated on, refuses to touch a
path outside that worktree, and admits one session per worktree under an OS-level lock. A worktree isolates the repository and **not** the session's scratch directory, so two
lanes writing a file called `mutate.py` into the shared scratch directory collide. This was measured three
times across two batches, once between a live mutation harness and another lane's harness
pointing at a third worktree.

The danger is not the lost file, it is the **restore**. A write-restore harness reads its own
script to know what to put back. If that script is replaced between mutate and restore, the
restore targets a tree the session does not own and leaves a live mutant in a tree nobody is
looking at. Every collision so far was benign and visible, caught by hash. The same race with a
restore in flight would not be.

The harness also refuses to report a kill it has not earned. It proves each selector collects
and passes on the pristine tree first. It verifies every restore by sha256 per mutant rather than
once at the end. It requires the specific node id to appear as `FAILED` rather than accepting
that the run merely went red. A selector naming a bare test method where the test is a class
method collects nothing and exits non-zero, which is indistinguishable from a kill. That
produced six false kills in 0.2.5 and hid a real gap behind them.

## Documentation rule

- **Truth Precedence**: Code and direct empirical receipts define implemented behavior. Documentation must describe actual behavior without claiming stronger scientific capabilities than what is implemented and verified.
- **Form**: every page follows [`docs/documentation_form.md`](../docs/documentation_form.md), the
  contract for tables, vocabulary, length, navigation and figures. It is kept off the
  published site.
- **Dashboard**: `scripts/build_dashboard.py` builds the site from committed records, and
  `.github/workflows/dashboard.yml` publishes it from `main` to the `gh-pages` branch once its checks pass; a `dev` push does not publish. The workflow runs the build in one job without the token and hands the site to a publish job, which holds the token and runs no repository code.
- **Warning-Free Builds**: The documentation must compile with zero warnings:
  ```bash
  python scripts/docs_build.py
  ```

## Skill rule

A skill routes an agent to jnwb's public operations and constrains how it composes them. The
operation's code, documentation and tests define what it computes; the skill names it and says
when to use it (`artifacts/direction.md`: code implements, docs explain, skills route, tests
verify).

### When a skill is created

Only when all three hold, per `artifacts/fact_stack.md` ("Skill creation is capability-gated"):

1. a coherent **public** capability surface exists for it to route to;
2. that surface has enough routing complexity to benefit from a specialist;
3. no existing skill can carry it more simply.

A skill whose main behaviour would be declining, or writing code no public API provides, is not
created. The API, its documentation and its tests land first, or in the same change as the skill.
Extending an existing skill is the default.

### What a skill contains

`skills/<name>/SKILL.md`, with frontmatter `name: <name>` and a one-sentence `description`, then:

| Section | Holds |
|---|---|
| Trigger | The requests that should load this skill |
| Routing | One row per operation: `jnwb.fn(args)` and when to use it |
| Invariants & Safeguards | The scientific constraints composition must respect, each stated once |
| Minimal workflow | One runnable example on synthetic data |
| Verification | How an agent checks its result |
| Documentation | Links to the `docs/` pages that define the operations |

Each section is a numbered `## ` heading, in this order. The router, `skills/jnwb/SKILL.md`, has
the same sections with one more, Execution, after Routing; its Routing rows name skills rather
than operations, and its Execution section states the device and worker rules every skill shares.

`skills/<name>/agents/openai.yaml` carries `interface.display_name` (equal to `<name>`),
`interface.description`, and `policy.allow_implicit_invocation: true`.

Every task a skill handles ends in one of four outcomes: compose and execute, request missing
information, report non-identifiability or failure, or decline an unsupported inference. A skill
that cannot decline is incomplete.

### What a skill leaves out

- Mathematics and estimator definitions: link the `docs/` page instead.
- Implementation internals (pool mechanics, accumulator algorithms, solver details).
- Counts of exports, tests or files.
- Study-specific condition codes, session labels or area vocabularies (Gate 6).

State a default only where it changes how the operation must be called, and give it a row in
`tests/test_skill_default_claims_match_signatures.py`; an unregistered mention fails the suite.

### What checks it

`tests/test_skills_validation.py`, `tests/test_skill_default_claims_match_signatures.py` and
harness Gate 2 check, on every run:

- the skill directory is in `CANONICAL_SKILLS`, and `skills/` is the only skill tree;
- each domain skill has the sections above in order, and the router has its own form;
- frontmatter and `openai.yaml` match the shape above;
- every routed `jnwb.` symbol is in `jnwb.__all__` and every routing row's arguments bind to
  `inspect.signature` of the live function;
- every default stated in prose equals the signature default;
- every linked `docs/` path exists, and no hardcoded counts appear.

A public API change updates the routing rows in the same commit (`AGENTS.md` §8); the signature
check fails the suite otherwise. Adding a skill also adds its row to the router
(`skills/jnwb/SKILL.md`) and to the skill table in `docs/agents.md`.

## Repository root freeze and `artifacts/` policy

To maintain a clean, distributable repository structure, the repository root is **strictly frozen** to files and directories required for packaging, build, CI, documentation, tests, source, canonical skills, and core repository metadata:

$$\boxed{\text{New root entry requires demonstrated root necessity}}$$

Otherwise, files must be placed under `artifacts/`, `docs/`, `skills/`, `scripts/`, `tests/`, or the appropriate package directory.

### Repository Hierarchy
```text
jnwb/
├── jnwb/          # scientific implementation
├── tests/         # mechanical correctness & regression gates
├── docs/          # scientific + developer documentation
├── skills/        # reusable task procedures
├── scripts/       # deterministic repository tooling
├── artifacts/     # non-root work products, benchmarks, todo stack
└── root           # frozen package/repository control surface
```

### Permitted Root Entries (Allowlist)
- **Source & Tests**: `jnwb/`, `tests/`, `examples/`, `docs/`, `skills/`, `scripts/`
- **Configuration & Metadata**: `pyproject.toml`, `README.md`, `CHANGELOG.md`, `LICENSE`, `.gitignore`, `mkdocs.yml`, `.readthedocs.yaml`, and the repository's policy files

The authoritative list is `ALLOWED_ROOT_DIRS` / `ALLOWED_ROOT_FILES` in `scripts/gates/boundary.py`, enforced by Gate 4 (`check_root_allowlist`).
- **CI / VCS**: `.git/`, `.github/`
- **Repository Artifact Container**: `artifacts/`

### `artifacts/` Policy
The `artifacts/` directory is the canonical location for non-package, repository-associated artifacts that should not occupy root:

```text
artifacts/
├── todo_stack.md    # Remaining work, grouped by the version that carries it
├── agents/          # Role definitions, parameterized by delegation packets
├── archive/         # Closed cycles, kept only while a file reads or cites them
├── benchmarks/      # Performance profiles, timing benchmarks, scalability receipts
├── changelog.d/     # Changelog fragments, assembled into CHANGELOG.md at release
├── evidence/        # Per-version working evidence
├── process/         # How concurrent agents share the repository, defect classes
├── rulings/         # Hamm's rulings by date
├── showcases/       # Worked examples on public data
├── skills/          # Repository-only skills
└── _temp/           # Disposable developer scripts, temporary test data (gitignored)
```

- **Rule**: Temporary scripts, test data, and ad-hoc exports must be placed in `artifacts/_temp/` or ignored via `.gitignore`, never committed to root.

## Core scientific invariants

Every contributor adheres to these scientific invariants:

1. **Signal Class Independence**: SUA/SPK, MUA, and LFP represent physically distinct observables. Never pool spikes and LFP.
2. **Estimand Disambiguation**: Distinguish between prevalence, magnitude, decodable information, and biophysical mechanism.
3. **Causal & Directional Verbs**: $\text{Association} \ne \text{Directionality} \ne \text{Causality}$. Metrics like Granger causality or phase slope index measure temporal predictive asymmetry, not physical perturbation causality.
4. **Logarithm Last**: Every decibel output aggregates on the power-ratio scale and takes `10*log10` once, last (fact S2 of `artifacts/fact_stack.md`; `aggregate_to_db` enforces it). Averaging decibels is never an option of a decibel output. A mean-of-decibels quantity, if one is ever needed, is a separately named function.
5. **Unit of Inference**: Always declare whether statistical degrees of freedom reside at the unit, channel, trial, or session level.
6. **Valid Nulls**: A valid null is an empirical finding. Never alter test windows or parameters to artificially force statistical significance.
7. **No Synthetic Science**: Never present synthetic or dummy data as real electrophysiological observations.
8. **Scientific Vocabulary & Methodological Distinctions**: Prefer direct, compact, quantitative scientific terminology (`result`, `test`, `analysis`, `table`, `figure`, `method`, `limit`, `condition`) over process jargon. Preserve critical distinctions:
   - response magnitude does not imply temporal precision;
   - detecting an effect does not by itself establish precise timing or an admissible latency;
   - distinguish measurement precision, latency, estimator disagreement, and boundary censoring;
   - descriptive lower-level percentages do not substitute for hypothesis tests at the declared higher-level inferential unit;
   - association or directionality metrics do not establish physical causality.

## Standard development flow

```
1. Inspect       Audit baseline state, locate input receipts, establish acceptance criteria.
       │
2. Define        Formulate exact mathematical semantics and parameter constraints.
       │
3. Implement     Implement the smallest sufficient change in jnwb/.
       │
4. Probe         Write diagnostic & adversarial tests in tests/ (identity, boundary, stability).
       │
5. Test Full     Run pytest tests/ ensuring zero regressions.
       │
6. Reconcile     Update docs/ and skills/ (see "What goes in a change").
       │
7. Harness Gate  Execute python scripts/harness_gate.py.
       │
8. mkdocs strict Verify warning-free documentation compilation via python scripts/docs_build.py.
       │
9. Seal & Push   Verify git status, stage exact paths, push to dev via scripts/jnwb_push.sh, delete the finished
                 item from artifacts/todo_stack.md.
```

---

## Where the work is queued

[`artifacts/todo_stack.md`](../artifacts/todo_stack.md) holds the remaining work, grouped by
the version that will carry it, most consequential first. It holds only what is not yet
done — a finished item is deleted, because git and the changelog already record it. If you
finish something, delete it from the stack in the same commit.

Bullet edits go through `scripts/stack_edit.py`: `delete`, `replace`, `insert-after` and `sub`
(one substring inside a bullet). A bullet is addressed by a delimited prefix of its first line
that must match exactly one bullet; `--section` narrows the match to one heading. The script
preserves the file's line endings, refuses an edit whose result no longer parses as bullets, and
replaces the file only after every check passes. `--dry-run` prints the diff; new text comes from
a UTF-8 file. Whole `###` items, field lines and table rows are out of its reach and are edited
by hand.

## Releasing

Maintainers only, and only from a clean `dev` with the three pre-push checks green and
`release_gate.py` green as well — tagging is the point at which it stops being optional.

1. Move the version with `python scripts/bump_version.py X.Y.Z --date YYYY-MM-DD`
   (`--dry-run` prints the changes). It rewrites `jnwb/__init__.py` (`__version__` and
   `__release_date__`), the checkout version in `README.md`, the `SKILLS_URL` example in
   `docs/agents.md` and the import profile, from the list in `scripts/version_surfaces.py`, and
   refuses a version that does not parse or is lower than the current one. Write the
   `CHANGELOG.md` entry with `python scripts/assemble_changelog.py --version X.Y.Z --date
   YYYY-MM-DD`, which inserts the section below `[Unreleased]` and deletes the fragments it used
   (`--dry-run` prints the section only), and commit. Then, on that clean tree, run
   `python scripts/measure_peak_memory.py --write` and commit
   `artifacts/benchmarks/performance/peak_memory.json`. All of this lands before the closure pass, whose
   receipt then covers the record; `release_gate.py` refuses a record that names another
   version.
2. Commit to `dev`, push, and trigger CI via manual `workflow_dispatch` (`gh workflow run workflow.yml --ref dev -f target=none`; automatic CI runs on `main` and release tags, not `dev` pushes), then wait for CI to pass on that exact commit. `release_gate.py`
   now checks this rather than trusting you to: it resolves the run whose head SHA is the
   commit under qualification and requires every unconditional job to have concluded
   `success`.
3. Run `git fetch origin main`, then merge `dev` into `main` with a merge commit and push it.
   `main` carries the merge commit of every release, so it is ahead of `dev` until `dev` takes
   those commits in. `release_gate.py` reads the commit being released: when it is a merge onto `main`,
   its first parent (the old `main`) must be an ancestor of its second (`dev`); otherwise
   `origin/main`, else `main`, must be an ancestor of it. The gate does not fetch.
   Measured 2026-09-21 — `main` was 7 such commits ahead of `dev` and `dev` 42
   ahead of `main`, with no content on `main` that `dev` lacked and no conflict.
   The `dev` ruleset's deletion rule has no bypass, so no merge can delete `dev`; the
   delete-merged-branch setting still deletes a merged feature branch's head.
4. Tag `vX.Y.Z` and push the tag. The tag push runs CI (test + build); when a `main` push run
   of the same commit passed, the test matrix and the floors leg skip their steps and name that
   run, and the build still runs in full. Then the `publish-testpypi` job uploads to TestPyPI.
   The `verify-testpypi` job downloads only the `jnwb==X.Y.Z` wheel from TestPyPI and installs
   that file into a fresh environment with every dependency from PyPI. It runs `pip check` and
   `scripts/smoke_installed.py` against it from outside the checkout. For a final version, it
   runs `scripts/release_body.py` so notes the body check refuses stop the run before PyPI.
5. In the same run, for a final version only, `publish-pypi` needs `verify-testpypi`: it
   downloads this run's distribution artifact and requires each file's sha256 to equal the one
   TestPyPI records for it. It uploads those files to production PyPI via trusted publishing
   in the `pypi` environment, whose approval rule applies. Then `verify-pypi` downloads the
   `jnwb==X.Y.Z` wheel from PyPI, requires its sha256 to equal this run's build artifact, and
   runs `pip check` and `scripts/smoke_installed.py`. After it, `github-release` writes the
   notes with `scripts/release_body.py` (a fenced `pip install jnwb==X.Y.Z`, the supported
   Python range and the version's `CHANGELOG.md` section), fails if
   `check_release_body_claims` reports a violation, and otherwise runs `gh release create`.
   Creating the Release needs no browser; approving the `pypi` environment's deployment
   remains a reviewer step. No other event publishes to PyPI.
6. Verify the result from PyPI in a fresh venv, rather than trusting the workflow's green
   tick. PyPI versions are immutable: a bad upload can never be replaced, only superseded.

**TestPyPI:** every `v*` tag push runs the `publish-testpypi` job, an `rc` tag
(`vX.Y.ZrcN`) as well as a final one; an `rc`, alpha, beta or dev tag stops there.
`workflow_dispatch` with target `testpypi` is also
available for maintainers; it uploads but does not verify, since no tag names the version.

The build job, `verify-testpypi`, `verify-pypi` and `release_gate.py` STEP 7 run the same
`scripts/smoke_installed.py`.

## Reporting a problem

Open an issue with the jnwb version, the interpreter, the platform, and the smallest script
that reproduces it. If it involves an NWB file, say what is unusual about the file — jnwb
carries repairs for malformed ones, and which repair applies matters.
