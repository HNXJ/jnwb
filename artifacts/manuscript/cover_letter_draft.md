# Draft Cover Letter (`p8.2` — Stage 13/15 Owner Sign-Off Required)

**Date:** `[OWNER FILL]`  
**To:** Editors, `[VENUE — Recommended: eLife (Tools and Resources)]`  
**From:** `[OWNER FILL — Corresponding Author Name, Affiliation, Email]`  
**Subject:** Submission of Tools and Resources Manuscript: *JNWB: A Python Toolbox for Reproducible and Agent-Assisted Electrophysiological Analysis*

---

Dear Editors,

We submit our manuscript, ***"JNWB: A Python Toolbox for Reproducible and Agent-Assisted Electrophysiological Analysis,"*** for consideration as a `[ARTICLE TYPE — Recommended: Tools and Resources article]` in `[VENUE — Recommended: eLife]`.

Neurodata Without Borders (NWB) standardizes neurophysiological data storage, yet container schemas do not enforce physical units, estimand consistency, or safe multi-step composition across analysis pipelines. We present **JNWB** (`jnwb==0.3.3`), an open-source (MIT-licensed), signal-agnostic Python toolbox that operates uniformly across NWB 2.0+ files, MNE-Python objects, and plain NumPy arrays. JNWB pairs 279 lazy-loaded operations and 124 body-hash-pinned core primitives with a five-layer scientific contract taxonomy separating development-time checks, runtime precondition guards, and human-owned statistical assumptions.

Rather than advertising uniformly favorable benchmarks, the manuscript pairs executable neurophysiological workflows with explicit failure-boundary analyses and negative results:

1. **Public Neuropixels workflow (DANDI:000253):** Demonstrates why forcing explicit decibel estimands (`aggregate_to_db`) matters—arithmetic-mean ratios ($D_{\mathrm{arith}} = +0.20\text{ dB}$, CI spanning $0$) mask a significant gamma decrease detected by null-unbiased $D_{\mathrm{rom}}$ ($-0.75\text{ dB}$)—while diagnosing an exact period-4 stimulus-schedule confound in the public excerpt.
2. **Spectrolaminar identifiability:** Derives observational-equivalence limits under unknown contact gains and compares four shipped vFLIP estimators across paired 24-channel uniform- and random-gain evaluations, exposing both `vFLIP2`'s silent mislocalization under gain heterogeneity and `vFLIP-Aperiodic-GI`'s requirement for phase-randomization nulls on smooth spatial profiles.
3. **Phase-amplitude coupling (PAC) power confounds:** Proves a population Rician-envelope mechanism for noise- and power-driven Modulation Index inflation, shows that per-trial surrogate-$z$ normalization does not remove this confound ($97\%$ Type I error), and quantifies the bias--sample-size trade-off between caliper-restricted trial power matching and $\log(\mathrm{MI})$ OLS regression.
4. **Cross-domain validation compendium & pre-specified agent benchmarks:** Documents a 60-item cross-domain validation and replication compendium across six core method families (40 executed live on `dev@35d0424f` reporting `0.3.3` and 20 linked to frozen versioned receipts) alongside a 378-trial pre-specified agent benchmark (`jnwb==0.3.0`) that finds inconclusive pooled accuracy contrasts ($p_{\mathrm{Holm}} = 1.000$) and model-conditioned cost/timeout trade-offs.

All code, public-data excerpts (CC-BY-4.0 DANDI:000253), figure-generation scripts, numerical receipts, and frozen benchmark protocols are openly archived (`https://github.com/HNXJ/jnwb`; software DOI `10.5281/zenodo.22949846`). This manuscript has not been published elsewhere and is not under consideration by another journal `[OWNER FILL: confirm preprint status if posted to bioRxiv]`. All authors have approved the manuscript and agree with its submission.

**Suggested Reviewers (optional):** `[OWNER FILL]`  
**Excluded Reviewers (optional):** `[OWNER FILL]`

Sincerely,

`[OWNER FILL — Corresponding Author Name]`  
`[OWNER FILL — Title, Department, Institution]`  
`[OWNER FILL — Email / ORCID]`
