---
name: jnwb-sim-benchmark
description: Synthetic ground-truth generators with planted structure, and the recovery run that tests a method against a planted vFLIP2 crossover. Route here to check that a method recovers what was planted.
---

# `jnwb-sim-benchmark` — synthetic ground truth and recovery runs

## 1. Trigger
Checking whether a method recovers planted synthetic structure (band-power crossover, laminar motif, block correlation, traveling-wave phase gradient, or group difference), or building the synthetic NWB file for tutorials. Recording analysis routes to domain skills.

## 2. Routing
- Synthetic generators: [`references/synthetic_generators.md`](references/synthetic_generators.md)
- Recovery runs and calibration receipts: [`references/recovery_runs.md`](references/recovery_runs.md)

## 3. Invariants & Safeguards
1. **Planted ground truth:** Generators return exact planted values (`SynthVFlip2Receipt`, `SynthLaminarReceipt`, or generating arrays). Score methods against planted values, never against their own outputs.
2. **Reproducibility:** Pass an explicit `int` or `numpy.random.Generator` to `rng`; `None` draws OS entropy.
3. **Draw order preservation:** `synth_vflip2_crossover` draws background, low-band, then high-band sources in fixed order even when `snr=0` or `background=False`, enabling paired comparisons.
4. **Report full generator context:** State generator name, `snr`, probe count, and `rng` seed alongside any recovery count; a single fit does not establish recovery.
5. **Explicit refusals:** `synth_vflip2_crossover` raises on `< 4` contacts, `< 64` samples, Nyquist violations for 60–90 Hz, invalid/bool/float `z0`, `snr < 0`, or `tau_s <= 0`. Report refusals rather than substituting probes.
6. **Frozen oracle:** `scripts/vflip2_recovery.py --oracle-file artifacts/evidence/0.2.13/vflip2_oracle.json --write` loads the frozen oracle from disk rather than rebuilding it (`provenance.oracle_source = "loaded (--oracle-file)"`); use `--verify` to independently rederive every frozen depth from its stored PSD.

## 4. Minimal Workflow
```python
# Input: stochastic synthetic.
import numpy as np
import jnwb
import jnwb.testing

rng = np.random.default_rng(7)
probe = jnwb.testing.synth_vflip2_crossover(32, 5000, 1000.0, z0=12, snr=4.0, rng=rng)
fit = jnwb.vflip2_from_lfp(probe.lfp, probe.fs, contact_spacing_um=100.0)
print(fit.accepted, fit.crossover_channel, probe.z0)
```

## 5. Verification
- Public generators are tested by `tests/test_testing_synth.py`, `tests/test_vflip2_recovery.py`, `tests/test_vflip2.py`, and `tests/test_laminar_curation.py`.
- Calibration receipts are hash-verified against live implementation code (`references/recovery_runs.md`).

## 6. Documentation
- [`docs/laminar.md`](../../../docs/laminar.md)
- [`docs/references.md`](../../../docs/references.md)
