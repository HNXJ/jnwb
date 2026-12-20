# Reproducibility (`p8.2` — Frozen at `2babce77`)

## 1. Software & Environment
- **Software & Environment:** Python `>=3.12`; `jnwb` `dev@35d0424f` (reporting `__version__=="0.3.3"`, post-`main@34239c27` release with `signal_class="generic"`; released `jnwb==0.3.3` is on PyPI at `main@34239c27`) plus `pynwb scipy matplotlib scikit-learn` for the worked examples, replication battery, and figure generation.
- **DANDI 000253 Excerpt:** `examples/data/dandi000253_excerpt.nwb` (`7,999,167` B, SHA-256 `049518a12119162181ace32bc26ca66d800e2fa53748a9cfe0e95dc8d0230aac`, CC-BY-4.0).
- **Frozen Agent Benchmark Baseline:** `jnwb==0.3.0` (`v0.3.0`, `9a9e2833`).

## 2. Unified `p7`/`p8` Experiments, 60-Item Compendium & Parity Verification
```bash
python artifacts/manuscript/scripts/run_p7_experiments.py
python artifacts/manuscript/scripts/run_p8_replications.py
python artifacts/manuscript/scripts/generate_p8_supp_tables.py
python artifacts/manuscript/scripts/verify_p7_parity.py
python artifacts/manuscript/scripts/verify_p8_parity.py
```
Expected verified output:
- `PARITY CHECKS: 24/24 PASSED (SHA-256 a5233f30113b6b1b...)`
- `P8 PARITY CHECKS: 71/71 PASSED (SHA-256 b124a279ed03cf25...)` (`git_head=35d0424f`, the commit containing all four generating scripts prior to receipt commit `2babce77`).
- Calibration receipts: `artifacts/benchmarks/calibration/vflip_aperiodic_calibration_raw.json`, `artifacts/benchmarks/calibration/tort2010_replication_raw.json`.

## 3. Publication Figures & LaTeX Build
```bash
python artifacts/manuscript/scripts/build_p7_0_figures.py
cd artifacts/manuscript && pdflatex main.tex && bibtex main && pdflatex main.tex && pdflatex main.tex
cd artifacts/manuscript && pdflatex supplement.tex && pdflatex supplement.tex
```
Expected verified output: `main.pdf` (21 pp) and `supplement.pdf` (16 pp) with `0` LaTeX/BibTeX warnings, `0` overfull hboxes, and `0` Type 3 fonts.

## 4. Immutable Benchmark Protocol & Orchestrator SHA-256 Digests (`jnwb==0.3.0`)
- `benchmark/tasks.json` (`831a91d7`): `7519a667806f930187bb54cb8f7f2bf4f1049ba5cdb5367cd672e2dd568588ee`
- `benchmark/generate_benchmark_data.py` (`008813c4`): `86aa67f1aaa98ffc874614de8367d18eb7626deacf1ff73bdb8f16dda8bdc5cf`
- `benchmark/scorer.py` (`008813c4`): `5bbc358076ce008399e7cedd1d207b0f552f48713e75415ab056b40a2baf0450`
- `benchmark/run_benchmark.py` (`008813c4`): `68f6ef1b6616c7887bac64c733729ee1f8a4288afc0bcc3ce88b91002ffd36fd`
- `challenge/challenge_tasks.json` (`10018a28`): `153d36e9e40823f757575dd1b120300250add2cefb7867276f93548cb4941128`
- `challenge/generate_challenge_data.py` (`10018a28`): `a0f9a970011c96c77e7eab81c3ee58a9ad31e8568498fadbbf625a2d998d52ed`
- `challenge/challenge_scorer.py` (`10018a28`): `10b8a0f487bc5541566d04bafcdf69561c0e9dd9fbedc3696d5840d74fd08d82`
- `challenge/run_challenge.py` (`10018a28`): `55c833f9e1c10a32b6f6a60c4576c5c6c9164b0fb57fe10c71ff9c6872c50b55`
- `benchmark/phase2_orchestrator.py` (`39ce36c8`): `95f37a3e5013ce08a34af4d22d8073a979cf600a48787954da21f5cfff516973`
- `challenge/challenge_orchestrator.py` (`1867d3b7`): `619576152d5caec402026f8131e6f6fe53f71a04fb18feaada2b64d86810a02c`
