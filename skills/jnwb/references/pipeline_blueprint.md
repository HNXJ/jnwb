# Rapid 7-Stage Analysis Pipeline Blueprint

Turnkey end-to-end workflow for NWB, MNE-Python, or plain-array analyses. Each stage states its entry skill, exit criterion, and handoff.

| Stage | Skill | Core Calls | Exit Criterion & Handoff |
|---:|---|---|---|
| 1. Preflight | `jnwb` | `jnwb.preflight(question, input_path=...)` (with `jnwb.Question`) | `outcome == "supported"` (stop on `"decline"`, `"request"`, or `"failure"`). |
| 2. Ingest & Inspect | `jnwb-nwb-data` / `jnwb-nwb-io` / `jnwb-mne` | `jnwb.inspect`, `jnwb.devour.from_arrays` / `from_mat` / `from_mne`, `jnwb.mne.get_data`, or plain `np.ndarray` | Known `fs`, units, layout, event table, and `signal_class` (one of `SIGNAL_CLASSES`). |
| 3. QC & Masking | `jnwb-qc` / `jnwb-lfp-spectral` | `assess_channel_quality`, `repair_lfp_trials(..., action="mask", groups=..., donor_mask=...)`, `repair_band_artifacts` | `bad_mask`, `usable_mask`, `interpolated_mask` recorded; **drop masked/non-finite trials** (e.g., `keep = np.all(np.isfinite(repaired), axis=(1, 2))`) before Stages 5–6 (`comodulogram`/`stratify_trials_by_power` refuse `NaN`). |
| 4. Synthetic Control | owning domain skill | Positive planted signal + null/confound control (e.g., zero-lag noise, single-band ramp, uniform rate) | Positive recovered; null/confound behaves as documented before scoring real data. |
| 5. Confound Stratification | `jnwb-lfp-spectral` / `jnwb-statistics` | `stratify_trials_by_power(..., metric="euclidean", max_z_distance=0.50)` (or `<= 0.25` for paired Wilcoxon), `match_trials_by_covariates` | Finite trials only; inspect `n_matched`, `smd_before`, `smd_after`; verify common support. |
| 6. Primary Estimator & Inference | `jnwb-lfp-spectral` / `jnwb-laminar` / `jnwb-connectivity` / `jnwb-spiking` / `jnwb-population` / `jnwb-statistics` | `comodulogram(..., amp_bw_hz=None, n_surrogates=200)`, `vflip_aperiodic_gi`, `granger_time_reversed`, `map_rf_grid`, `nested_cv_linear_svm`, `fdr_correct`, `exact_sign_flip` | Explicit null (`rng=`), effect size + CI, multiplicity correction (`q_values`). |
| 7. Figures & Provenance | `jnwb-figures` / `jnwb-landmark-viz` / `jnwb-qc` | `jnwb.ExecutionRecord`, `jnwb.Interpretation`, vector export (PDF/SVG/PNG) | Reproducible seed, version (`__version__`), masks, and figures saved together. |

Runnable reference: `examples/tutorials/06_integrated_qc_pac_connectivity.py`.
