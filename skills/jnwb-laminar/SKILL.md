---
name: jnwb-laminar
description: Laminar alignment of linear-probe LFP by the spectrolaminar motif. Tests each probe for the alpha-beta and gamma relative-power motif, aligns grand averages on each probe's crossover with superficial up, and aligns the stimulus-evoked CSD on that crossover.
---

# `jnwb-laminar` — laminar alignment by the spectrolaminar motif

## 1. Trigger
Laminar alignment of linear-probe LFP by the spectrolaminar motif (Mendoza-Halliday et al. 2024; Major et al. 2025 for vFLIP2; jnwb's `vflip_gi` and `vflip_aperiodic_gi` extensions), xFLIP, zFLIP, and stimulus-evoked CSD.

## 2. Routing

- Motif, crossover, and layers: [`references/motif_crossover_and_layers.md`](references/motif_crossover_and_layers.md)
- Step-by-step aligned workflow: [`references/workflow_step_by_step.md`](references/workflow_step_by_step.md)
- vFLIP2, xFLIP, zFLIP, CSD, and pooling: [`references/laminar_depth.md`](references/laminar_depth.md)

## 3. Invariants & Safeguards
1. **`support_score` is not vFLIP2's omega.** `VFlipResult.support_score` is jnwb's own score, not vFLIP2 omega; vFLIP2 tiers never apply to it. State which estimator placed every anchor.
2. **Parity artifact.** Odd contact separation pairs opposite-parity channels; report single-parity CSDs and odd/even ERP amplitude ratios beside all-channel CSDs.
3. **Refusals.** `vflip` returns `accepted=False`, `crossover_contact=None` below threshold; `label_layers` labels every channel `'na'` on rejected fits. Neither fills in missing values.
4. **No silent selection.** Report every strategy's result for every probe; never extrapolate depth beyond an entry's own channels.
5. **Crossover != layer 4.** Calling a crossover layer 4 is an inference tested by step 6's earliest-sink check.
6. **Align to stimulus, not code.** Measure any code-to-stimulus delay before epoching.
7. **`vflip_gi` composition caveats.** `vflip_gi` measures relative spectral composition, not raw power gradients, and produces `1.000` false acceptance on single-band ramps and $1/f$ tilts; inspect `diagnose_vflip_gi` heuristic flags (`vflip2` rejects tilt 0/500 but accepts 63–93% of single-band ramps in 32-contact, 100 um synthetic sweeps and is gain-sensitive; an unset flag does not clear a fit), and remember a crossover is not layer 4.
8. **`vflip_aperiodic_gi` operating limits.** Held-out false acceptance (`0.125` on smooth random profiles) and `index_space` ordering are documented in [`references/laminar_depth.md`](references/laminar_depth.md); edge localization bias and conditional sensitivity are documented in [`docs/laminar.md`](../../docs/laminar.md). Pass `bad_channel_mask` rather than interpolating gaps.
9. **1-D Kernel CSD (`kernel_csd`).** Declare `conductivity_s_per_m` explicitly and report `source_radius_um`, `basis_width_um`, `selected_lambda`, and `cv_r2` alongside the CSD estimate. Negative values denote inward current sinks (matching `current_source_density_1d`). Pass `bad_channel_mask` to exclude broken contacts instead of interpolating; baseline-subtract ERPs beforehand (finite `source_radius_um` turns DC offsets into edge CSD), note that `reg_lambda` scales with `lambda_max(K) ~ source_radius_um^2`, and treat `eval_positions_um` outside good contacts as prior-dominated extrapolation.

## 4. Minimal Workflow
```python
# Input: stochastic synthetic.
import jnwb
import numpy as np

fs, n_ch, pitch_um = 1000.0, 24, 100.0
rng = np.random.default_rng(0)
depth = np.linspace(0.0, 1.0, n_ch)[:, None]  # row 0 superficial
alpha_beta = jnwb.bandpass_filter(rng.normal(size=(n_ch, 20000)), fs, 10.0, 19.0)
gamma = jnwb.bandpass_filter(rng.normal(size=(n_ch, 20000)), fs, 75.0, 150.0)
lfp = 4.0 * depth * alpha_beta + (1.0 - depth) * gamma + 0.05 * rng.normal(size=(n_ch, 20000))

# Step 4: each channel subset is a probe of its own, odd and even at twice the pitch.
crossover_um = {}
for name, first in (("all", None), ("odd", 0), ("even", 1)):
    rows, spacing = (slice(None), pitch_um) if first is None else (slice(first, None, 2), 2 * pitch_um)
    freqs, psd = jnwb.compute_psd(lfp[rows], fs, axis=-1)
    fit = jnwb.vflip(psd, freqs, contact_spacing_um=spacing, orientation="superficial_to_deep")
    assert fit.accepted
    crossover_um[name] = fit.crossover_depth_um + (first or 0) * pitch_um  # on the full-probe frame
assert max(abs(v - crossover_um["all"]) for v in crossover_um.values()) < 2 * pitch_um

# Step 6: CSD at a separation of n contacts, the three-point stencil on every n-th channel.
n, sigma_s_per_m = 3, 0.3  # sigma is illustrative: state and report the value used
erp = rng.normal(size=(n_ch, 300))
csd = np.full_like(erp, np.nan)
for r in range(n):
    csd[r + n::n][: len(erp[r::n]) - 2] = jnwb.current_source_density_1d(
        erp[r::n], pitch_um=n * pitch_um, conductivity_s_per_m=sigma_s_per_m)
```

## 5. Verification
- Odd/even crossovers lie within one subset spacing of the full-probe crossover (report larger disagreements, never average).
- Interleaved CSD equals $-\sigma\,(V_{j-n} - 2V_j + V_{j+n})/h^2$ ($h = n \times \text{pitch}$) on rows `n` to `n_ch - n - 1`, and is NaN on the outer `n` rows.
- Scaling odd channels zigzags the all-channel CSD at odd `n`, while single-parity CSDs only scale.

## 6. Documentation
- [`docs/laminar.md`](../../docs/laminar.md)
- [`docs/10_operation_specifications.md`](../../docs/10_operation_specifications.md)
- [`docs/references.md`](../../docs/references.md)
