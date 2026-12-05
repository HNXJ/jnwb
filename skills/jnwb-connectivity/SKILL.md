---
name: jnwb-connectivity
description: Directed connectivity, bivariate Granger causality, phase slope index
  (PSI), transfer entropy, and graph measures.
---

# `jnwb-connectivity` — Directed Connectivity & Functional Coupling

## 1. Trigger
Directional coupling, lag asymmetry, Granger causality, phase slope index or transfer entropy across regions or channels.

## 2. Routing

Detailed parameter and diagnostic contracts live in [`references/directed_and_coupling.md`](references/directed_and_coupling.md).

- Time-domain/spectral/nonparametric/time-reversed Granger: `jnwb.granger`, `jnwb.granger_spectral`, `jnwb.granger_nonparametric`, `jnwb.granger_time_reversed`
- Phase slope index & transfer entropy: `jnwb.phase_slope_index`, `jnwb.transfer_entropy`
- Unified/network/topology wrappers: `jnwb.directed_connectivity`, `jnwb.directed_network`, `jnwb.network_topology`
- Spike & cross-modal association: `jnwb.spike_mutual_information`, `jnwb.cross_modal_comparison`
- Partial coherence & bias floor: `jnwb.partial_coherence`, `jnwb.coherence_bias_floor`

## 3. Invariants & Safeguards
1. **Epistemic language**: Granger, PSI, and transfer entropy give predictive directionality ([`docs/references.md`](../../docs/references.md#directed-connectivity)); never use causal verbs.
2. **Stationarity**: demean and detrend inputs before time-domain Granger.
3. **Surrogate nulls**: `granger`, `granger_spectral`, `phase_slope_index`, and `transfer_entropy` permute trials at >=7 trials and circularly shift below that (`params['surrogate_scheme']`).
4. **Coupling vs direction vs delay**: Unsigned coupling magnitude ([wPLI](../../docs/references.md#coherence-and-phase)) does not determine propagation direction. Direction needs signed phase/slope; delay ($d\phi/df = -2\pi\Delta\tau$) and velocity ($v = \Delta z/\Delta\tau$) require verified linear phase and identifiability criteria.
5. **Volume conduction**: **No volume-conduction immunity** in [`skills/jnwb/SKILL.md`](../jnwb/SKILL.md) §4 binds every operation here.
6. **Filtering**: band-pass filtering distorts VAR lag selection; read `per_band` of `granger_spectral` instead.
7. **Estimator**: `granger` and `granger_spectral` fit parametric VAR; the nonparametric multitaper estimate of Bastos et al. (2020) and Vezoli et al. (2021) is not implemented, so decline to match their values.
8. **Distance**: normalize coherence graphs by mean off-pair coherence at the same contact separation before thresholding ([Pitfalls](../../docs/references.md#pitfalls)).

## 4. Minimal Workflow
```python
# Input: stochastic synthetic.
import jnwb
import numpy as np

rng = np.random.default_rng(42)
T = 500
X = rng.normal(size=T)
Y = np.zeros(T)
Y[1:] = 0.5 * X[:-1] + 0.5 * rng.normal(size=T-1)

res = jnwb.granger(X, Y, order=2, n_surrogates=50, rng=42)
assert res.x_to_y >= 0.0
```

## 5. Verification
- Synthetic unidirectional AR simulations yield $F_{X \to Y} > F_{Y \to X}$.
- PSI requires broadband input across >=2 frequency bins (`docs/common_mistakes.md` §7); a single sinusoid yields `net = nan`.

## 6. Documentation
- [`docs/08_directed_connectivity_and_information.md`](../../docs/08_directed_connectivity_and_information.md)
