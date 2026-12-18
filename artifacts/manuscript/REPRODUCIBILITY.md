# Reproducibility (`p6.0`)

## 1. Software & Environment
- **Software & Environment:** Python `>=3.11`; `pip install jnwb==0.3.3` (plus `pynwb scipy matplotlib scikit-learn` for the worked examples and figure generation).
- **DANDI 000253 Excerpt:** `examples/data/dandi000253_excerpt.nwb` (`7,999,167` B, SHA-256 `049518a12119162181ace32bc26ca66d800e2fa53748a9cfe0e95dc8d0230aac`, CC-BY-4.0).
- **Frozen Agent Benchmark Baseline:** `jnwb==0.3.0` (`v0.3.0`, `9a9e2833`).

## 2. Executable Worked Example (`Listing 1`) & Calibration Receipts
```bash
python artifacts/manuscript/scripts/verify_p6_code_example.py
```
Expected verified output:
- `DANDI n_sig=76, fs=1249.9987 Hz, PAC MI=0.0265, RF R2=0.965`
- `vFLIP-Aperiodic-GI` calibration receipt: `artifacts/benchmarks/calibration/vflip_aperiodic_calibration_raw.json`
- Tort et al. (2010) replication & noisy-iEEG confound receipt: `artifacts/benchmarks/calibration/tort2010_replication_raw.json`

## 3. Publication Figures & LaTeX Build
```bash
python artifacts/manuscript/scripts/build_p6_0_figures.py
cd artifacts/manuscript && pdflatex main.tex && bibtex main && pdflatex main.tex && pdflatex main.tex
cd artifacts/manuscript && pdflatex supplement.tex && pdflatex supplement.tex
```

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
