# Reproducibility (`p5.2`)

## 1. Software & Environment
- **Software & Environment:** Python `>=3.12`; `pip install jnwb==0.3.0` (plus `pynwb scipy matplotlib scikit-learn jupyter` for the notebook and sensitivity checks)
- **DANDI 000253 Excerpt:** `examples/data/dandi000253_excerpt.nwb` (`7,999,167` B, SHA-256 `049518a12119162181ace32bc26ca66d800e2fa53748a9cfe0e95dc8d0230aac`, CC-BY-4.0)

> **Checkout Note:** Scripts under `artifacts/manuscript/scripts/` insert the repository root on `sys.path`; run them from tag `v0.3.0` (`9a9e2833`) or with `jnwb/` unchanged (verified identical to `v0.3.0` at `p5.2`).

## 2. Executable Worked Example, Sensitivity Checks & Companion Notebook (`jnwb==0.3.0`)
```bash
python artifacts/manuscript/scripts/verify_p5_code_example.py
python artifacts/manuscript/scripts/run_p5_2_sensitivity_checks.py
jupyter nbconvert --to notebook --execute --inplace artifacts/manuscript/notebooks/jnwb_paper_dandi000253.ipynb
```
Expected verified output on `examples/data/dandi000253_excerpt.nwb` (`n = 125` presentation rows):
- `good_units=246 fdr_modulated=76 top_unit=249` (NWB unit `id=471`)
- `top_cluster_p=0.000999`
- `fs_lfp_hz=1249.9987 pitch_um=80.0 estimand_diff_db=+0.505021`
- `csd_contact=2 z=7.9923 onset_ms=68.4685` (`smooth_um=50.0`; shifts from `contact=7` at `smooth_um=0.0`)

## 3. Publication Figures & LaTeX Build
`artifacts/manuscript/figures/` is git-ignored in favor of reproducible generation via `build_p5_1_figures.py`, while the exact submitted figures are preserved inside `jnwb_p5.2_submission_bundle.zip`.
```bash
python artifacts/manuscript/scripts/build_p5_1_figures.py
cd artifacts/manuscript && pdflatex main.tex && bibtex main && pdflatex main.tex && pdflatex main.tex
cd artifacts/manuscript && pdflatex supplement.tex && pdflatex supplement.tex
# Verify Table S1..S12 labels and citations match between main.pdf and supplement.pdf
pdftotext supplement.pdf - | grep -oE "Table S[0-9]+:" | sort -uV
pdftotext main.pdf - | grep -oE "Table[s]? S[0-9]+([--–][0-9]+| and S[0-9]+)?" | sort -u
```

## 4. Immutable Benchmark Protocol & Orchestrator SHA-256 Digests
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
