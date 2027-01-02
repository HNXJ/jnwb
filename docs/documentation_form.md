# Documentation form

The contract every jnwb documentation page is measured against. It exists because a verbosity or
formatting judgment made page by page is a preference, and pages each edited to their own
preference are worse than pages left alone.

Every rule below is checkable by reading one page against it and getting the same answer twice.
A rule that needed taste was removed rather than softened, and the removals are recorded at the
end so nobody re-proposes them.

## What this contract governs

Five kinds of page, with different rules, because a tutorial and an API page fail differently.

| Kind | Pages | Authored where |
|---|---|---|
| Authored | `index`, `install`, `quickstart`, `recipes`, `agents`, `errors`, `common_mistakes`, `references`, `architecture`, `glossary`, `vis`, `reading_nwb`, `writing_nwb`, `coherence_and_tfr`, `laminar`, `mne`, `rf`, `repairing_nwb`, `execution`, and `02`–`10` (28 pages) | the Markdown page itself |
| Generated | `api.md`, `numerical_changes.md` | `scripts/generate_api_md.py`, `scripts/numerical_changes.py` |
| Included | the 9 `tutorials/*.md` | `examples/tutorials/*.py`, pulled in by a snippet include |
| Contract | this page | the Markdown page itself; F1 and F5 bind it like any other, and it has no length ceiling. It is kept off the published site and the nav |
| Redirect | `01_architecture_and_philosophy`, merged into `architecture` | the Markdown page itself: a title, a refresh to the new URL and a link to the new page, listed under `not_in_nav` in `mkdocs.yml` so the old URL keeps working |

The first three rows cover the published pages in the nav.

**Generated and included pages are governed through their source, never by editing the page.**
An edit to one of those eleven pages is discarded by the next build, silently. A change that
trims, retitles or reformats documentation edits the authored pages; if a generated or included
page violates a rule, the fix goes to the generator or the script it includes.

## Form

| # | Rule | How it is checked |
|---|---|---|
| F1 | Headings stop at `###`. | count headings of four or more `#` outside fenced code — must be zero |
| F2 | Three or more comparable facts of the same kind go in a table. | a detector for one shape, below; review for every other shape |
| F3 | An enumeration that makes no ordering claim is a list, not a paragraph. | review |
| F4 | A paragraph carries reasoning. A paragraph that only enumerates violates F2 or F3. | review |
| F5 | One surface form per concept, taken from the vocabulary list. | machine-checked against the [vocabulary list](#vocabulary) below |
| F6 | Every figure is referenced by the prose next to it, and no page carries a figure that repeats what its adjacent table already says. | review |
| F7 | No page states a fact that a gate or a test does not enforce and no command in the page demonstrates. | review |
| F8 | No term from the [slop lexicon](#slop-lexicon) appears in prose. | machine-checked against the lexicon below, across `docs/`, `README.md`, `skills/` and the tutorial scripts |
| F9 | No page but `references.md` names a path under the evidence or benchmarks folders of `artifacts/`; validation detail goes on the dashboard. | machine-checked across `docs/` |
| F10 | Concept pages number their H2 headings and leave H3 unnumbered. | machine-checked: `concept headings`, over the eighteen concept pages of the Length table |
| F11 | An H2 on a concept page names a module (`jnwb.x`) or a class, never a function; a function is named in an H3. | machine-checked: `module headings`, over the same pages |
| F12 | No data row appears in two tables of one page; a row that several tables need is kept in the table whose subject owns it. | machine-checked: `repeated table rows`, over every authored page |
| F13 | A page under `docs/` that cites a source ends with a `## References` section; a page that cites none has none. | machine-checked: `references`, over every page under `docs/` except `references.md`, the list itself, and the generated `api.md`, whose entries cite in the docstrings it is built from. A source is cited by a DOI, a link to an entry of `references.md`, or an author-year form such as `Lee et al. (2021)`; a bare link to `references.md` is a pointer, not a citation |
| F14 | Prose writes `micrometers`; `um`, `µm` and `$\mu$m` as a unit in prose fail. Code spans, code blocks, identifiers such as `depth_um` and figure files are not prose. | machine-checked: `micrometers`, over every page under `docs/` |

**F7 and a rewrite.** A rewrite never leaves a fact that was present before absent after, so that
rule outranks F7. F7 binds the facts a change adds: a new fact is enforced by a gate or a test,
demonstrated by a command in the page, or left out. A true fact already on a page stays when
nothing enforces it, because deleting it to satisfy a form rule loses information.

`scripts/docs_form_gate.py` runs F1, F5, F8, F9, F10, F11, F12, F13, F14, the navigation rules N1, N2, N3 and N5, figure rule
G2, and the F2 detector, and prints one PASS or FAIL line for each. The rows whose column reads
review are checked by a reader: F3, F4, F6, F7, N4 and G3.

The F2 detector reports a paragraph in which three or more inline-code names each open a clause
with the same kind of verb, such as three functions each followed by "returns". It reads
paragraphs only and counts only code-span subjects, so F2 stays a review item for facts with
plain-English subjects, for a list of facts, and for facts spread across paragraphs.

`common_mistakes.md` carries its comparable facts in tables, which is what the rule asks for.

## Vocabulary

F5's list. One concept per row: the surface forms to use, and the ones that are superseded.
English inflects, so a row accepts several forms of the same word — what it forbids is the
other spelling of it.

Every term below is backticked, and that is load-bearing rather than decorative. The check
reads prose with code spans stripped, so backticking lets this page name a superseded form
without reporting itself as a page that uses one.

| Concept | Use | Not |
|---|---|---|
| A recording defect, and its repair | `artifact`, `artifacts` | `artefact`, `artefacts` |
| Scaling to a common range | `normalize`, `normalizes`, `normalized`, `normalizing`, `normalization` | `normalise`, `normalises`, `normalised`, `normalising`, `normalisation` |
| Examining data | `analyze`, `analyzing`, `analyzed` | `analyse`, `analysing`, `analysed` |
| Adjacency in space or time | `neighboring`, `neighbor`, `neighbors` | `neighbouring`, `neighbour`, `neighbours` |
| Respecting a stated setting | `honor`, `honors`, `honored` | `honour`, `honours`, `honoured` |
| Bringing a value into memory | `materialize`, `materializes`, `materializing`, `materialized` | `materialise`, `materialises`, `materialising`, `materialised` |
| A rendered color | `color`, `colors` | `colour`, `colours` |
| Metric distance | `meters`, `micrometers` | `metres`, `micrometres` |
| Observable conduct | `behavioral` | `behavioural` |
| Fitting a model | `modeling`, `modeled` | `modelling`, `modelled` |
| Alignment on a midpoint | `centered`, `centering` | `centred`, `centring` |
| Propagation across space | `traveling` | `travelling` |
| A call made on the evidence | `judgment` | `judgement` |
| Terms of permitted use | `license`, `licenses` | `licence`, `licences` |
| A cortical layer | `layer`, `layers` | `lamina`, `laminae` |
| Spikes per second | `firing rate`, `firing rates` | `spike rate`, `spike rates` |
| The time-frequency object | `TFR`, `time-frequency representation`, `time-frequency representations` | `time-frequency decomposition` |
| An exported function | `operation`, `operations` | `primitive`, `primitives` |

**What is deliberately not on this list.** Three kinds of near-synonym were measured across
the corpus and left alone, because collapsing them would destroy a distinction rather than
enforce a convention.

| Left alone | Why |
|---|---|
| `channel`, `contact`, `electrode` | Three different things: the data axis, the physical thing on the probe shaft, and the NWB table row. A page that says `contact` where it means `channel` is wrong, but no rename fixes that |
| `trial`, `epoch` | A trial is a row of an interval table; an epoch is the window cut around one. `epoch_continuous` turns the first into the second |
| `unit`, `units`, `electrodes`, `acquisition`, `trials` | NWB's own nomenclature, fixed upstream. Adopted, not renamed |

The pairs that name two things -- operation and workflow, session and recording, contact and
channel, electrode and electrodes table -- are defined once on the [Glossary](glossary.md).
Terms measured and found to be one concept under two spellings are on the first table. Terms
measured and found to be two concepts — `shank` against `probe`, `region` against `area`,
`site` against `channel` — are not, because every occurrence of each was the right word.

## Slop lexicon

F8's list. Each term is matched as a whole word, in any case, in prose with code spans stripped,
so the terms are backticked here for the same reason as the vocabulary. A term on this list says
nothing a plain word would not, or claims a quality instead of stating the fact that would show it.

| Kind | Terms |
|---|---|
| Inflated verbs | `delve`, `delves`, `delving`, `leverage`, `leverages`, `leveraged`, `leveraging`, `unlock`, `unlocks`, `empower`, `empowers`, `embark`, `embarks`, `showcase`, `showcases`, `showcasing`, `unleash`, `unleashes`, `supercharge`, `revolutionize`, `revolutionizes`, `streamline`, `streamlines` |
| Claimed qualities | `seamless`, `seamlessly`, `effortless`, `effortlessly`, `cutting-edge`, `state-of-the-art`, `groundbreaking`, `game-changer`, `game-changing`, `unparalleled`, `holistic`, `meticulous`, `meticulously`, `intricate`, `vibrant`, `bustling`, `pivotal`, `crucial` |
| Figurative nouns | `tapestry`, `realm`, `testament`, `synergy`, `synergies` |
| Filler connectives | `furthermore`, `moreover`, `notably`, `essentially`, `fundamentally`, `arguably`, `truly` |
| Filler phrases | `it is worth noting`, `it's worth noting`, `plays a crucial role`, `in today's`, `dive into`, `deep dive`, `needless to say`, `rest assured` |

Measured and left off: `robust`, which names a statistic (a robust z-score) on the pages that use
it; `powerful`, which appears only inside a cited title, and a title is quoted, never edited;
`comprehensive`, whose one use is a code comment in an example.

## Length

A ceiling is a review trigger, not a gate. Shorter is not the acceptance condition; shorter while
lossless is. A page over its ceiling justifies the excess in one sentence or is cut.

| Kind | Ceiling | Why this number |
|---|---|---|
| Landing (`index.md`) | 400 words | it routes a reader; it does not teach one |
| Task (`install`, `quickstart`, `recipes`, `errors`, `common_mistakes`, `agents`) | 900 words | `quickstart` at 874 and `recipes` at 431 sit under it |
| Concept (`02`–`09`, `architecture`, `reading_nwb`, `writing_nwb`, `repairing_nwb`, `coherence_and_tfr`, `laminar`, `mne`, `rf`, `execution`, `vis`) | 1200 words | 6 of 18 sit under 1200 |
| Reference (`api.md`, `numerical_changes.md`, `references.md`, `10_operation_specifications.md`, `glossary`) | none | length is a function of the API's size, and trimming it removes facts |
| Included (`tutorials/*`) | none | the page is a wrapper; the script it includes is the content |
| Contract (this page) | none | it is a reference for the other rows |
| Redirect (`01_architecture_and_philosophy`) | none | it holds a title and one sentence |

Fifteen pages sit over their ceiling, and each owes the one sentence the rule asks for:

| Page | Words | Why the excess stands |
|---|---|---|
| `common_mistakes` | 4400 | fifteen failure modes, each with a wrong form, a correct form and the reason, the symptom-to-section index, the nine-row table of coupling and direction pitfalls, and the §15 two-condition PAC stratification and filtering recipe; cutting one removes a failure mode rather than words; the causal-step and narrowband-PSI figures and their captions add 154 words |
| `02_paths_addressing_metadata` | 1380 | three subsystems — addressing, unit metadata, the query ontology — and the unit-to-layer composition adds a worked example of three calls |
| `03_representational_similarity_jrsa` | 1751 | the metric list, the direction table, the permutation nulls with their measured rejection rates and the window recipe each state a way to read a number wrongly, the standalone RDM section says its p is not a relatedness test, `crossnobis_rdm` adds 89 words, `rsa_noise_ceiling` adds 96 words, `centered_kernel_alignment` adds 76 words, and the save paragraph says what each file format holds; the RDM and jRSA-trace figure and its caption add 75 words |
| `04_spectral_analysis_and_tfr` | 2844 | the decibel section states two estimands, the rejected third and the negative-input guard; each is a separate way to get a wrong number; `generalized_phase` adds 89 words, `oscillatory_bursts` adds 142 words, `wavelet_coherence` adds 82 words, `cycle_by_cycle` adds 76 words, `bicoherence` adds 110 words, `irasa` adds 77 words, `ssd` adds 79 words, `inter_trial_phase_coherence` adds 126 words, `multiscale_entropy` adds 113 words, `detrended_fluctuation_analysis` adds 127 words, `lempel_ziv_complexity` adds 94 words, `recurrence_quantification` adds 76 words, `permutation_entropy` adds 100 words, and the spectra figure and its caption add words |
| `05_artifact_detection_and_repair` | 1374 | artifact detection, trial-repair substitution, consensus bad trials, channel QC, and the robust-z summary table |
| `06_spikes_psth_and_onset_dynamics` | 3831 | PSTH and response tests, phase locking, onset fitting, trajectories (`jpca`, `dpca`, `factor_analysis`, `gpfa`, `intrinsic_dimensionality`, `dynamic_mode_decomposition`, `tensor_component_analysis`, `subspace_alignment`, `cross_validated_pca`, `trajectory_tangling`, `poisson_hmm`, `point_process_glm`, `spike_field_coupling`, `cross_correlogram`, `spike_triggered_average`, `spike_train_distance`, `population_coupling`, `intrinsic_timescale`, `branching_ratio`, `neuronal_avalanches`, `detect_cell_assemblies`, `mean_matched_fano_factor`, and `spike_regularity_and_bursts` add 1797 words), unit quality measures, WaveMAP and PhysMAP share a page, and the page sat at 1199 words before the unit quality table; the phase-locking figure and its caption add 87 words, and the PhysMAP section with its example adds 285 |
| `07_statistical_inference_and_nulls` | 1703 | the cluster-permutation figure and its caption add 114 words; the section's limit on what a significant cluster licenses applies to the cluster the figure outlines; §6 on `effective_sample_size` (lag-by-lag truncation and AR(2) overestimate) adds 95 words; §7 on the pooled laminar contrast (its nulls, exchangeability and limits, which `laminar` points to) adds 244 words |
| `08_directed_connectivity_and_information` | 2457 | the spectral Granger figure and its caption add 72 words, showing one directional estimate on a synthetic pair, `partial_directed_coherence` adds 112 words, `communication_subspace` adds 86 words, `canonical_correlation` adds 93 words, `multiset_cca` adds 98 words, `gaussian_copula_mi` adds 96 words, `partial_information_decomposition` adds 113 words, `cross_frequency_directionality` adds 94 words, `amplitude_envelope_correlation` adds 92 words, `convergent_cross_mapping` adds 79 words, and `kuramoto_metastability` adds 89 words |
| `09_decoding_and_visual_qc` | 2052 | combines population decoding (`temporal_generalization` adds 115 words, `decoder_activation_patterns` adds 81 words, `ged` adds 115 words, `ccgp` adds 83 words, `fisher_information` adds 80 words, `temporal_response_function` adds 91 words), unit-quality plots, vector graphics standards, and the merged unit-quality notebook example with its waveform figure |
| `laminar` | 3503 | holds vFLIP, vFLIP2, vFLIP-GI, `vflip_aperiodic_gi` (with `n_permutations`/`null_method` rules and reconciliation table), xFLIP, `curate_and_label`, `zflip`, the variant decision table, and §7 evoked CSD (including 1-D `kernel_csd`, adding 138 words) |
| `repairing_nwb` | 1260 | documents ragged-index repair, waveform-block checks, `unit_waveforms`, `validate_nwb`, and their refusal/error tables |
| `writing_nwb` | 1793 | documents NWB container writing, `write_nwb`, `transform_nwb`, `repair_nwb`, `verify_nwb`, `devour` schemas/spike recipe, `jaxfne` proxy read-back contract, and round-trip provenance checks |
| `architecture` | 1923 | two pages merged: the module map is a reference table linking to the API, and the prose states the boundary, the invariants and the claim table once each |
| `errors` | 2329 | nineteen error classes, each with its verbatim message, the table of what a read returns for each on-disk state of `session_description`, the sixteen ragged-index check and repair messages, and the table of the two write errors, the repair refusal, and the active mutation error subclasses. The messages are pinned to the source, so they are not paraphrasable |
| `agents` | 1005 | adds the plain-array (no NWB) workflow alongside MCP server setup, the skill routing table, and the wheel-only checklist |

## Navigation

| # | Rule | How it is checked |
|---|---|---|
| N1 | Group depth is two. | parse `mkdocs.yml` |
| N2 | No group holds a single page. | parse `mkdocs.yml` |
| N3 | Every page is reachable in two clicks. | follows from N1 given every page is in a group; a top-level page outside a group fails |
| N4 | A top-level group is named for the question a reader arrives with, not for the material it contains. | review |
| N5 | Every nav target resolves to a file on disk. | parse `mkdocs.yml` against the tree |

N1, N2, N3 and N5 hold today; N4 is review-only.

The groups follow how a reader arrives, in that order. The agent reader and the design reader
share a group, because each has one page and N2 forbids a group of one:

| Group | The reader arriving at it |
|---|---|
| Start | new: install it and get one result out, on a synthetic signal or on their own file |
| Tutorials | wants a runnable script for a whole analysis |
| Load and prepare | has raw files, tables, or artifacts to ingest, clean, or record |
| Analyze | has clean signals or spikes and a scientific question to compute |
| Use with an agent | runs jnwb through an agent, builds one, or asks why jnwb is shaped this way |
| Fix a problem | it raised, or the number looks wrong |
| Look up | knows the name: what exactly does this function take |

## Figures

The site has two palette schemes, `slate` and `default`, each with a toggle, keyed on
`prefers-color-scheme`.

| # | Rule | How it is checked |
|---|---|---|
| G1 | No figure encodes its own background color. | every corner pixel of every figure is transparent, machine-checked |
| G2 | A figure is legible under both palette schemes. | each figure has a light and a dark variant, shown with `#only-light` and `#only-dark`; a fixed color outside a generator's per-theme table reads on both backgrounds, machine-checked |
| G3 | No figure is adapted from Paper2Agent. Its license forbids derivative figures. | review; the constraint is recorded in `artifacts/direction.md` |
| G4 | No documentation figure requires a library the `docs` extra does not declare. | build the docs in a clean environment |

**Format is not a rule.** The pages that carry raster PNGs keep them.
An inline-SVG requirement was proposed and removed: it would have forbidden what those pages do,
which is the signal that a rule is wrong rather than the pages. New figures that carry structure
are inline SVG because it scales and stays searchable, and that is a reason, not a rule.

G4 exists because plotly and kaleido are installed on the development machine and declared only
in the optional `vis` extra, not in `docs`. A page that rendered through them would build here and
fail in a docs-only environment, and nothing would say why. Ruled 2026-09-19: documentation
figures render without them.

## Rules that were proposed and removed

Kept here so they are not re-proposed as improvements.

| Proposed | Why it was removed |
|---|---|
| A global word ceiling across all pages | fails the reference pages for being long, which is what a reference is |
| "Prefer active voice" | not checkable twice with the same answer |
| "Every page opens with a summary paragraph" | would add words to the fifteen pages already over their ceiling |
| "Figures are inline SVG, never raster" | forbids what those pages do today, which is the signal that the rule is wrong rather than the pages |
