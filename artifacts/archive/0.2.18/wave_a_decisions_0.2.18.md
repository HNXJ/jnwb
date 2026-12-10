# 0.2.18 wave A: decision packet

Prepared 2026-12-01 at `dev` ece566c4. All evidence was read at that commit. Answer through the ruling
table. Each recommendation is option 1 except B8 (option 2); B3 is ruled. Section C is resolved by the agent and runs
unless you overrule it.

Revised 2026-12-02 at 9efd73c9 after an outside review: A1, A3 and A5 tests, the A6 contract, B7
eligibility and the B8 recommendation. Option numbers are unchanged. Revised again 2026-12-02 at
0a32d669 after a second outside review: the ruling table, the A6 sign-flip assumptions and the frozen
A6 thresholds.

**Ruled 2026-12-02** (`artifacts/rulings/2026-12-02.md`, "Wave-A rulings"): every id as recommended, B8
option 2, B3 as ruled. A6 adds the global-null and exchangeability statements below. Sends stay Hamm's.

## Ruling table

Answer "all as recommended", or name the ids you change. The sections below hold the evidence.

| Id | Pick | What the pick does | Other options |
|---|---|---|---|
| A1 | 1 | vFLIP2 sentences state recovery 29/100 and null 24/100 and call a fit a candidate; code and anchor order unchanged; validation waits for 15-11 | 2 algorithm work; 3 also demote vFLIP2 below vFLIP |
| A2 | 1 | the five sites state 24/100 (matched null, 95% CI 0.16 to 0.34); rules your two G-01 skill lines | 2 state both 18 and 24; 3 keep 18 |
| A3 | 1 | response z uses ddof 1 (z shrinks by sqrt((n-1)/n)); `.changed.md` | 2 keep ddof 0, documented |
| A4 | 1 | `detect_trial_cycles` takes the median over positive gaps; duplicated rows no longer split cycles | 2 refuse duplicates; 3 document |
| A5 | 1 | `gaussian_smooth_rate` gains `nan_policy`: `"propagate"` (default, output unchanged), `"omit"` (normalized convolution), `"raise"`; rules its routing row | 2 `"omit"` by linear interpolation; 3 no argument |
| A6 | 1 | admit (a) `resample_to_crossover_grid` and (b) `pooled_laminar_contrast` under the contract below; the thresholds below are fixed by this ruling | 2 admit (a) only; 3 neither |
| B1 | 1 | the shorter D6 line in `skills/jnwb/SKILL.md:27` | 2 drop it |
| B2 | 1 | no link to `vFLIP-GLO` while it is not public; issue 46 and PR 47 closed with drafts R3 and R4, which you post or approve | 2 link now with a caveat |
| B3 | ruled | dashboard re-enabled 2026-12-02 | |
| B4 | 1 | unit-suffixed names, `fs`, `bin_ms`, `window_s`, `rows`; old names warn for one minor series; rename table in 0.2.19 | 2 suffixes only; 3 no renames |
| B5 | 1 | `enrich_units_dataframe` refuses a NaN, Inf or negative `threshold` | 2 keep 'Unknown' |
| B6 | 1 | one routing row for `assert_mergeable` | 2 no row |
| B7 | 1 | remove `LEGACY_VIZ_BANDS`, `MADELANE_*`, `nwb_read_io(mode=)`, `ALPHA_FDR` (all warned in 0.2.17); keep `DEFAULT_BANDS`, which omission imports | 2 remove all; 3 hold all to 0.2.19 |
| B8 | 2 | vendor `ci_inflight.py` into `scripts/`; the in-flight check runs on every host | 1 skip when absent (weakens the gate); 3 document the dependency |
| B9 | 1 | keep the D5 redirect stub, `sys.path` guard and figure-id gap | 2 change them |
| B10 | 1 | send R1 (jaxfne) and R2 (Bastos) from `external_requests_0.2.18.md`; you send them | 2 hold |
| B11 | 1 | widen the raises walk, then triage its rows; 17-161 moves to 0.2.19 after 17-130 | 2 same in 0.2.18; 3 keep the current check |

## A. Scientific decisions (Hamm)

### A1. vFLIP2: algorithm work or a narrowed claim (18-04; blocks 17-171's wording, 18-02 (a))

- **Question.** vFLIP2 misses its acceptance criteria (ruling 2026-11-30):
  - recovery 29 of 100 (95% CI 0.20 to 0.39), target at least 90;
  - null acceptance 24 of 100 (0.16 to 0.34), target at most 5;
  - source: `artifacts/evidence/0.2.13/vflip2_recovery.md`, measures 3 and 6.
- **Facts the choice rests on.**
  - Detection is 100 of 100.
  - Window selection contains z0 in 100 of 100.
  - Localization against the oracle's own bands is 53 of 100.
  - On the 0.5 Hz grid, recovery is 63 of 100.
  - `omega_cut` 6 is kept for parity with vFLIP2.m (ruling 2026-10-19, 15-19).
  - `fuse_laminar_anchors` still ranks vFLIP2 first among anchors (`docs/10_operation_specifications.md:131`).
- **Recommendation: 1, a narrowed claim in 0.2.18.**
  - Every public vFLIP2 sentence states the measured rates and calls an accepted fit a candidate crossover.
  - The acceptance targets are recorded as missed, not pending.
  - The code is unchanged. The anchor order is unchanged, but its docstring states that the order is a
    preference, not a ranking by validation, and that a vFLIP2 anchor has recovery 29 of 100.
  - Validation waits for 15-11 (Bastos's code) under the existing contract, inside the 0.2.19
    external-evidence cutoff.
  - Why: the misses are measured, not provisional. Algorithm work would end the vFLIP2.m parity that
    justifies `omega_cut` 6, and a new test tuned on the same generator would be selection on the test
    data.
- **Alternatives.**
  - 2, algorithm work in 0.2.18: a per-probe surrogate null replaces the fixed `omega_cut`. The effort is
    more than a day, success is unknown, parity ends, and it needs a fresh generator seed set for testing.
  - 3, narrow and demote: option 1, plus vFLIP2 moves below vFLIP in the `fuse_laminar_anchors` order.
    This changes public output, and vFLIP has no comparable recovery receipt.
- **Acceptance test.**
  - Each sentence in `docs/`, `jnwb/` docstrings and `skills/` that matches `vFLIP2|vflip2` and states a
    rate quotes a figure that the receipt it cites computes at the tip.
  - `grep -rn "validated" ` finds no vFLIP2 hit.
  - The 18-04 hash-walker test fails when `scripts/vflip2_*.py` changes and its receipt does not.
- **Dependents.** 17-171 (A2), 18-04, 18-02 (a), 15-11.

### A2. Which noise-only figure the five sites state (17-171)

- **Question.** Five sites state "`omega_cut` 6 accepts 18 of 100 noise-only probes":
  - `docs/10_operation_specifications.md:131`, `jnwb/laminar/_vflip2.py:288`, `jnwb/laminar_curation.py:421`;
  - `skills/jnwb-laminar/references/motif_crossover_and_layers.md:31`;
  - `skills/jnwb-lfp-spectral/references/laminar_depth.md:5`.
- **Measured today.**
  - `python scripts/vflip2_simulation.py` at ece566c4 reproduces `artifacts/evidence/0.2.12/vflip2_simulation.md`
    byte for byte: null accepted 18 of 100.
  - The 0.2.13 default nuisance cell gives 24 of 100.
  - These are two null designs, not one figure measured twice:
    - 18: `synth_laminar_motif` at snr 0, seeds 0 to 99, sharing each planted probe's 1/f background;
    - 24: AR(1) background, tau 0.03 s, SeedSequence 0x1511, the contract's matched null with a 95% CI.
  - `_vflip2.py:288` already states both. The other four state 18 alone.
- **Recommendation: 1.** Each site states 24 of 100 (95% CI 0.16 to 0.34, matched SNR-0 null, target at
  most 5) and cites `vflip2_recovery.md`. 18 stays in its receipt only.
  - Why: one figure per claim. 24 is the null that the acceptance target and ruling 2026-11-30 use, and
    the one `docs/laminar.md:84` states. 18's null shares background with its planted twin, so it is
    the weaker null for a false-acceptance claim.
- **Alternatives.**
  - 2: every site states both figures, each with its design, as `_vflip2.py:288` does. Longer, but no
    measurement is dropped.
  - 3: keep 18 per G-01 (2026-10-19). Its receipt is current, but it disagrees with `docs/laminar.md` and
    the ruling.
- **Acceptance test.** `grep -rn "of 100 noise-only"` over the five files returns one figure. A test pins
  the cited receipt's count to the stated figure.
- **Dependents.** 18-04. Two of the lines are your skill lines (G-01), so this answer also rules them.

### A3. Response z: baseline SD ddof (17-132, part 1)

- **Question.**
  - `compute_response_metrics` divides by `np.std(baseline_rates)`, which is ddof 0 (`jnwb/spiking.py:191`).
  - The library's other dispersion measures use ddof 1: `noise_correlation` (`jnwb/spiking.py:945`),
    `_count_fano` (`jnwb/spiking.py:980`) and `isi_cv` (`jnwb/unit_quality.py:603`).
- **Recommendation: 1, ddof 1.**
  - The baseline SD estimates the trial-to-trial SD from n trials, so the unbiased variance estimator
    applies, and it matches the module's other dispersion measures.
  - Effect: z scales by sqrt((n - 1)/n), which is 0.949 at n = 10 and 0.990 at n = 50. This is
    conservative for `classify_response_significance`.
  - The function is not frozen. A `.changed.md` fragment records the change.
- **Alternative.** 2: keep ddof 0 (the MLE) and name it in the docstring. The output is unchanged, and
  the inconsistency stays, documented.
- **Acceptance test.** On a planted baseline, `response_zscore` equals
  (mean_r - mean_b) / std(baseline, ddof=1) at rtol 1e-12, and the docstring names ddof. The two
  boundaries keep today's behaviour (`jnwb/spiking.py:190-203`), each pinned by a test: one baseline
  trial sets no `response_zscore`, and a constant baseline gives NaN.
- **Dependents.** None.

### A4. `detect_trial_cycles`: zero gaps in the median (17-132, part 2)

- **Question.** `thresh = gap_factor * np.median(gaps)` counts zero gaps (`statistics/_trials.py:33-34`).
  - Zero gaps come from rows sharing a `start_time`, such as several epoch rows per trial.
  - When more than half of the gaps are zero, the median is 0, so every positive gap becomes a break and
    each distinct time becomes its own cycle.
- **Recommendation: 1, take the median over positive gaps.** With no positive gap, there is one cycle.
  Why: a cycle boundary is a long inter-event interval, and simultaneous rows carry no interval.
- **Alternatives.**
  - 2: refuse duplicate `start_time` with a ValueError. Stricter, and it breaks tables that hold several
    rows per trial.
  - 3: keep the current rule and document it.
- **Acceptance test.** A table with every trial duplicated gives the same cycle ids as its deduplicated
  table, and this fails on the current code.
- **Dependents.** None. The function is not frozen.

### A5. `gaussian_smooth_rate` NaN handling (17-131)

- **Question.**
  - There is no `nan_policy`.
  - A NaN bin spreads to 17 bins in the interior and 9 at an edge (`bin_ms` 10, `sigma_ms` 20), with a
    RuntimeWarning.
- **Recommendation: 1.** Add `nan_policy="propagate" | "omit" | "raise"`, default `"propagate"`, so the
  default output is unchanged.
  - `"omit"` is normalized convolution, `G*(x·m) / G*m` with m the finite mask. The output is NaN where
    `G*m` is below 1e-12 of the kernel mass.
  - Why: this is the standard local weighted mean over observed bins (Knutsson and Westin 1993). The
    estimand near a gap becomes the mean over the bins that exist, which the docstring states.
- **Alternatives.**
  - 2: `"omit"` by linear interpolation before smoothing. This invents values inside gaps.
  - 3: no argument. Keep the warning and document masking.
- **Acceptance test.**
  - For each value, a planted interior NaN and a NaN in the first and in the last bin are tested.
  - `"omit"` equals the explicit masked weighted mean at rtol 1e-12.
  - `"omit"` on an all-NaN trace returns all NaN.
  - +Inf and -Inf are non-finite like NaN: `"omit"` masks them, `"raise"` refuses them, `"propagate"` is
    unchanged; the docstring says so.
  - `"raise"` names `rate`.
  - The routing row matches `inspect.signature`.
- **Dependents.** The routing row is a skill line, so this answer rules it.

### A6. Issue 46 Q2: admit (a) and (b), their estimands and names (18-02)

- **Question.** Should jnwb admit these two pieces?
  - (a) Resample per-probe depth profiles onto a common grid relative to a crossover.
  - (b) A pooled laminar contrast with within-probe shuffles and a per-probe sign test.
- **Recommendation: 1, admit both, with these estimands and this contract.**
  - **`resample_to_crossover_grid(profiles, depths_um, crossover_um, grid_um)`**
    - Linear interpolation onto `grid_um` relative to each probe's crossover; NaN outside each probe's
      support, never extrapolated.
    - It returns, per grid point, the number of probes with support there.
    - The crossover is an input of any source, so (a) inherits no vFLIP2 claim (A1).
  - **`pooled_laminar_contrast(a, b, probe_ids, n_shuffles, rng, unit_ids=None, null="units")`**
    - Support. At depth bin d, a probe's effect is its mean a minus mean b over its finite trials at d;
      a probe with no finite trial of either condition at d is absent there. Under `null="trials"` a
      probe is present at d only if all its trials are finite there, so no label shuffle changes `n_d`
      or the family. `unit_ids` names the
      independent unit (animal or session; default `probe_ids`); probes sharing a unit are averaged
      into one unit effect. `n_d`, the units present, is returned per bin. Bins with `n_d` below 2
      return NaN statistics and p values and are left out of every family below.
    - Statistic. Per bin, the one-sample t of the unit effects (mean over units over its standard
      error), so bins with unequal `n_d` enter the family on one scale; T_d is its absolute value. Where the
      standard error is zero, T_d = 0 if the unit effects are all zero and +inf if they are one non-zero
      constant; the rule applies to the data and to every resample alike. The max-t family is every bin
      with `n_d` at least 2, a set no sign flip or label shuffle changes, so the statistic and the family
      are defined for every assignment under both nulls.
    - Magnitude, population (`null="units"`, the default). Null: units are independent, and each unit's
      whole depth profile has the same distribution as its negative (joint sign symmetry across bins).
      Each resample draws every unit's sign independently and uniformly from {+1, -1} and flips that
      unit's whole depth profile. The docstring states
      both as the caller's assumptions, and that a population claim also needs the units to be a random
      sample of the population it names. Family-wise control
      over bins: T*max, the largest T_d of the resample. With random flips,
      p_d = (1 + #{T*max >= T_d}) / (1 + `n_shuffles`) (Phipson and Smyth 2010); when 2^n is at most
      `n_shuffles`, all 2^n flips are enumerated, the identity included, and p_d = #{T*max >= T_d} / 2^n. This is
      inference over the population the units sample, so a claim over animals needs `unit_ids` set to
      animals.
    - Magnitude, fixed effects (`null="trials"`). Condition labels are shuffled within each unit; probes
      sharing a unit share one permutation, so they must hold the same trials in the same order; the
      function refuses unequal trial counts within a unit, and the docstring states trial order as the
      caller's assumption. Shuffles never cross units, whose probes differ in gain and impedance.
      Randomized condition assignment makes labels exchangeable by design; interleaving alone does not
      establish it. The function cannot test this, and the docstring states it as the caller's assumption. The p value has the
      random-resample form above; when M, the product over units of C(n_a + n_b, n_a), is at most
      `n_shuffles`, all M label splits are enumerated, the identity included, and
      p_d = #{T*max >= T_d} / M. The docstring states that this inference covers the sampled units only.
    - Prevalence. Per bin, an exact two-sided sign test over the units present; a unit with zero effect
      is dropped and the count reports it; a bin whose units are all dropped has p NaN and leaves the
      family. The per-bin p values are Holm-corrected across bins. With n units the smallest p is
      2^(1-n), so the docstring states the n below which no bin can pass Holm.
    - Results are labelled magnitude (with the null used) and prevalence, with `n_d` per bin.
  - Why:
    - Equal weighting over units keeps one probe's trial count from setting the pooled effect.
    - Sign flips over units test the population effect; trial shuffles test only the sampled units.
    - The sign test is invariant to per-unit scale.
    - Holm controls the family-wise error over depth in the strong sense, given valid per-bin p values.
      Max-t controls it in the weak sense (under the global null), and in the strong sense under
      subset pivotality. The null-calibration arms below test the global null; the localization arms
      test one partial alternative with independent bins, where subset pivotality holds; partial
      alternatives with dependent bins are untested. The docstring and `docs/laminar.md` say so.
- **Alternatives.**
  - 2: admit (a) only. (b) is assembled from `cluster_permutation_test` with `scheme="within_group"` and
    `groups=probe_ids`, which already shuffles within probe.
  - 3: admit neither, and answer the issue with that recipe.
  - Option 2 is defensible, because (b) largely recomposes public operations and AGENTS.md 4.7 prefers
    reuse.
- **Acceptance test.** A calibration script, committed and independently reviewed before its first
  run, fixes this design. Its receipt is bound to the script and package SHAs; a design change is a new
  script version, and the earlier receipt stays cited.
  - Generator: 16 units of one probe each; 32 bins at a grid step equal to the 100 um contact pitch;
    crossovers at whole multiples of the pitch, so resampling shifts indices with no fractional weights,
    and every unit covers all 32 bins (`n_d` 16); 40 trials per condition with normal trial noise of SD
    1, independent across trials and bins. Unit u's true effect at
    bin d is delta * 1[d in S] + tau * eta(u, d), eta standard normal and independent across units and
    bins. Arms: `null="units"` null, delta 0 and tau 0.2; `null="trials"` null, delta 0 and tau 0 (its
    sharp null); each shifted arm, delta 0.448 and tau 0.2. `n_shuffles` 10000; 1000 runs per arm.
  - Counting: on a noise-free set where k of n units carry a positive shift and the rest none, the sign
    test counts k positive, drops the n - k ties and reports them.
  - Numerics, each against an independent direct implementation at rtol 1e-12 and on at least 3 bins:
    the per-bin sign p against `scipy.stats.binomtest`; the Holm step; the `null="units"` p at n = 6
    against all 64 flips; the `null="trials"` p on 2 units of 4 trials per condition against all
    70 x 70 = 4900 joint splits; T_d against `scipy.stats.ttest_1samp` on bins with unequal `n_d`; and,
    for each null, the random-resample p with `n_shuffles` below 2^n and below M against a direct
    computation from the same seeded draws.
  - Edge rules: a bin with `n_d` 1 gives NaN for both tests and leaves both families (the other bins'
    p values equal those computed without it); a bin whose unit effects are all zero has T_d = 0 and
    max-t p 1, and its sign p is NaN and leaves the Holm family; a bin whose unit effects are one
    non-zero constant, alone at n = 6 with all 64 flips enumerated, has T_d = +inf, max-t p 2/64 (the
    two flips that leave every sign equal) and raw sign p 2^(1-n_d); under `null="trials"`, on 2 units
    of 4 trials per condition with a bin whose trial values make some of the 4900 splits give all-zero
    unit effects, those splits give that bin T* = 0 and the p matches the direct enumeration; a probe with
    some trials NaN at bin d is present there under `null="units"` and absent under `null="trials"`, a
    probe with every trial of one condition NaN is absent under both, and `n_d` matches a direct count.
  - Units with several probes: 4 units of 2 probes each; the unit effect equals the mean of its probes'
    effects, `n_d` counts units, and under `null="trials"` both probes of a unit receive the same
    permutation and unequal trial counts within a unit raise ValueError (`null="units"` accepts them).
  - `resample_to_crossover_grid`: at a fractional offset the output equals `np.interp` at rtol 1e-12;
    grid points outside a probe's support are NaN, not extrapolated; the support count matches a direct
    count.
  - Null calibration, each test under each null: a run is a false positive if any bin has p below 0.05;
    accept at most 62 of 1000 (one-sided binomial at 0.05, P(X > 62 | p = 0.05) = 0.038; a true rate of
    0.08 fails with probability 0.98). The earlier rule (the Clopper-Pearson interval of k/200 contains
    0.05) passed 16 of 200, a rate of 0.08 (`scipy.stats.binom`, `beta`).
  - Localization, each test under each null: S is 3 contiguous bins. Bins more than one contact pitch
    beyond S (the reach of linear interpolation from contacts) are off-support; at most 62 of 1000 runs
    have a significant off-support bin.
  - Power at the centre bin of S, a check on lost power rather than a tuned target. A run counts if
    that bin is significant.
    - Prevalence: Holm rejects wherever Bonferroni does, and the exact Bonferroni sign-test power at
      this shift is 0.703 (15 of 16 positive needed); accept at least 679 of 1000 (P(X < 679) = 0.044).
    - Magnitude, each null: no analytic bound holds for the sign-flip max-t threshold at n = 16. The
      shift is chosen so that a t-test at a per-bin level of 0.05 / (32 x 3) has power 0.900 (noncentral
      t); the factor 3 is an assumed margin for the planted bins' conditional tail, which the outside
      review put at 2.7 to 6.6 times nominal. The floor is relative: an independent direct
      implementation of each null (`numpy` only, written and reviewed with the script) runs the same
      design on disjoint seeds and runs first. The reference must itself pass the null calibration
      (at most 62 of 1000) and reach at least 700 of 1000 at the centre bin. A calibration failure is a
      reference defect, fixed before the library runs; a power shortfall stops the run and returns delta
      to you. The library's count must then be at
      least the reference count minus the one-sided 0.05 bound of the difference of two independent
      binomial counts at the reference rate (22 at a rate of 0.9, normal approximation).
  - Frozen by this ruling before any run: delta 0.448, tau 0.2, the 62 of 1000 calibration and
    localization bounds, the 679 and 700 power floors and the relative bound. A change to any of them returns to you.
  - Acceptance procedure amended 2026-12-02 (Hamm: "Option (b)"; record in
    `artifacts/rulings/2026-12-02.md`, "A6 acceptance, procedure 2"). Procedure 1 ran at 0151fd45 and
    stopped at the reference: units null 66 of 1000 against at most 62 (trials null 62; power 967 and
    969); the library did not run. That receipt is kept byte-identical as
    `artifacts/benchmarks/calibration/pooled_laminar_contrast_0.2.18_stopped.json` (SHA-256
    `ac2f1dd28931d36ec41f9fae9a396e9d1029da9b68cd42d8c757b6d86bb0378f`). Procedure 2 replaces only the
    reference false-positive checks: a 10,000-run reference diagnostic per null arm on seed root
    `0xD1A60218`, disjoint from both acceptance roots, gave units null 493 (0.0493, 95% Clopper-Pearson
    0.0451 to 0.0537) and trials null 512 (0.0512, 0.0470 to 0.0557), and is accepted as the
    reference's calibration evidence; the script reproduces it (`--reference-diagnostic --write`) and
    the library run refuses any other counts. Reference power comes from the stopped receipt (967 and
    969, at least 700), and so does the relative bound (13 and 12). The library runs once on its
    original seed root `0xA6021801` against every frozen bound above. A library failure stands as the
    result: no reseeding, and no seed is settable from the command line.
  - Each function has an `api.md` entry and a routing row.
- **Dependents.** 18-02, B4 (names), A1.

## B. Owner-reserved, not scientific (Hamm by rule)

B3 is ruled. Every other row recommends option 1, except B8 (option 2).

| Id | Question | Option 1 | Alternatives | Acceptance test | Dependents |
|---|---|---|---|---|---|
| B1 | D6 line in `skills/jnwb/SKILL.md:27` (from the deleted docs-skills-cleanup branch): "takes its row here, which names the whole set in the order a chain runs it, not the first routing row it matches" becomes "takes the row here that names the whole set in run order, not the first matching routing row" | 1: accept (same meaning, 9 words shorter) | 2: drop it | the line on `dev` as ruled | 18-01 |
| B2 | Issue 46 Q1: link the lab agent from `docs/agents.md`? `vysha-exe/vFLIP-GLO` returns 404 to this account (private, or renamed) | 1: no link while the repository is not public; answer the issue (draft R3 in `external_requests_0.2.18.md`), close PR 47 with a pointer (draft R4), and invite a link PR once it is public; you post both, or approve their posting | 2: link now with a "third party, not tested by jnwb" line | issue 46 and PR 47 closed; `docs/agents.md` changed or not as ruled | 18-02 |
| B3 | Ruled 2026-12-02, option 2 (Hamm: "lets update it"): `dashboard.yml` re-enabled (it was `disabled_manually` since run 43462038160, 2026-11-13, 9252d0cd); manual run 46817660374 published `739f2302` | done | rollback: `gh workflow disable dashboard --repo HNXJ/jnwb` | `build_dashboard.py --out <dir>` rc 0 at this wave's tip; the dashboard run on the 0.2.18 `main` push succeeds at that SHA | 18-03 |
| B4 | 17-130 naming scheme. Inventory at ece566c4 (`jnwb.__all__` signatures): 14 time and frequency names without a unit suffix, used 36 times (`freq_range` 7, `window` 6, `freqs` 5, `baseline` 4, `bands` 3); `fs` 27 against `sampling_rate` 6 (the 6 accept both); `window` names a time span, a probe-row pair (`vflip_from_lfp`, `xflip`, `zflip`), a jrsa sample window and a PSI segment; bin width as `bin_ms` 6 and `bin_size_ms` 4 | 1: suffix every dimensioned scalar or range with `_s`, `_ms`, `_hz` or `_um`; `fs` (Hz) is canonical; bin width is `bin_ms`; `window` means only a time span (`window_s`) and the probe-row pair becomes `rows`; each old name keeps a DeprecationWarning for one minor series; frozen functions get new independent verification (F1). The full rename table follows the ruling, in 0.2.19 | 2: suffixes only, leaving `window` and `fs` alone; 3: no renames, units documented in docstrings | a test scans `inspect.signature` of `jnwb.__all__` against the ruled scheme; each old name warns and maps to the new one | 18-02 names, 17-163 |
| B5 | 17-159: `enrich_units_dataframe` gives 'Unknown' per unit for a NaN, Inf or negative `threshold`; `classify_layer_from_depth` refuses them | 1: refuse by name through `_refuse_bad_depth_arguments`; `.changed.md` | 2: keep 'Unknown' and document it | the three values raise ValueError naming `threshold`; `depth_unit` refusal unchanged | none |
| B6 | 17-161: a skill routing row for `jnwb.assert_mergeable` (in `docs/api.md:367`; no skill row) | 1: one row in `jnwb-lfp-spectral` beside the TFR accumulator: merge check for two accumulator attribute dicts | 2: no row | `tests/test_skills_validation.py` binds the row | 17-161's last part; the test work waits on B11 |
| B7 | 17-155 removals. Downstream-use record `artifacts/evidence/0.2.18/17-155_downstream_use.md` (346 local repositories, 93b3c148): `DEFAULT_BANDS` is imported by omission (`scripts/extract_condition_tfr_maps.py:123`, omission 081f3642, and 49 other omission-family checkouts); `LEGACY_VIZ_BANDS`, the five `MADELANE_*`, `ALPHA_FDR` and `mode=` have no code consumer outside jnwb, including `mode=` passed through `read_nwb`, which forwards `**kwargs` to `nwb_read_io` (159 `read_nwb(` calls in consumer `.py` files, 0 with `mode`). Consumers on other hosts, GitHub or PyPI are not established. Reach: `nwb_read_io` and `read_nwb` are in `jnwb.__all__`, `LEGACY_VIZ_BANDS` and `ALPHA_FDR` are attributes of the exported `TFRAnalyzer` and `StatisticalAnalysis`, and the `MADELANE_*` are in `visual_qc.__all__` with `visual_qc` in `jnwb.__all__` (`jnwb/__init__.py:392`), so `.github/CONTRIBUTING.md:203` (a deprecation cycle before removal) applies to them; `DEFAULT_BANDS` is reachable only as `jnwb.artifact_repair.DEFAULT_BANDS`. `CHANGELOG.md` 0.2.17 (`:56-60`) announces removal in 0.2.18 for all but `ALPHA_FDR`, whose entry (`:55`) names no version and whose warning says "the next version". Every option-1 removal warned with a DeprecationWarning in the released 0.2.17 (tag `v0.2.17`, 739f2302: `analyzers.py:61`, `visual_qc.py:32-38` via `__getattr__`, `nwb_io.py:356`, `statistics/_analysis.py:94`), which is the cycle `.github/CONTRIBUTING.md:203` requires. `nwb_read_io` is frozen (F1) | 1: in 0.2.18 remove `LEGACY_VIZ_BANDS`, the five `MADELANE_*`, `nwb_read_io(mode=)` and `ALPHA_FDR` (`.breaking.md`; `nwb_read_io` re-verified); keep `DEFAULT_BANDS` warning until omission stops importing it: its warning (`jnwb/artifact_repair.py:326`, "will be removed in 0.2.18") and a 0.2.18 `.changed.md` fragment say "removed once no known consumer imports it", and the 0.2.17 entry stays as released | 2: remove all, `ALPHA_FDR` included (omission breaks on upgrade); 3: hold all to 0.2.19, with each warning and a 0.2.18 fragment naming 0.2.19 | under 1 and 2: each removed name raises AttributeError or TypeError with a test; under 1, omission's import still resolves and the kept warning's text is tested; under 3: every warning names 0.2.19 and a test reads it | 17-155 |
| B8 | D4 (17-101, 17-138): `jnwb_push.sh:32` runs a CI helper from `~/.claude/bin`; `standing.md:20` says "the scratchpad" | 1: `jnwb_push.sh` skips the in-flight check with a printed reason when the helper is absent, so a fresh clone reaches its gate check. Not recommended since the outside review: on such a host it pushes with no in-flight check, a weakened gate | **Recommended, 2:** vendor the helper (`ci_inflight.py`, 37 lines, standard library only) into `scripts/` and call it at `jnwb_push.sh:46` and `:183`. 3: name the dependency in `CONTRIBUTING.md` (puts harness paths in public docs). Under every option `standing.md:20` reads "a local scratch directory outside the repository" | with `HOME` set to an empty directory and the API pointed at a local stub (as `JNWB_CI_API` does for `scripts/ci_gate.py:31`), a push with a valid stamp reaches `:183` and `--tag` reaches `:46`, each reading the stub's count from the vendored script; `git grep -lE 'scratchpad|C:/Users/nejath'` over tracked rules returns records only | 17-101, 17-138 |
| B9 | D5 (17-100): keep the three parts (redirect stub serving a published URL, the inline `sys.path` guard an installed-copy test requires, the fig22/fig23 id gap) | 1: keep all three; the Check becomes "D5 recorded, strict docs build passes" | 2: change one or more (redirect plugin, move the guard, renumber figures) | `python scripts/docs_build.py` rc 0 | 17-100 |
| B10 | Send the external requests R1 (17-144, jaxfne) and R2 (15-11, Bastos) (drafts in `artifacts/process/external_requests_0.2.18.md`) | 1: you send both now; they gate 0.2.19 rows 17-144, 16-12 and 15-11 | 2: hold | reply received; the roadmap row cites it | 17-144, 16-12, 15-11 |
| B11 | 17-161. Extended to called helpers, public methods and the `jnwb.paths`/`jnwb.testing` exports, the raises check fails with 162 rows (`artifacts/evidence/0.2.18/17-161_walk.md`; test as `17-161_walk.patch`): raises a public function can propagate that its Raises section omits. 162 bounds the gap in neither direction: argument guards are not modelled (some rows unreachable), and `Class.method`, `self.`, `cls.` calls and local imports are not followed (some raises missed); the record lists the walk's limits | 1: first remove the walk's six recorded limits except argument guards (follow method calls and local imports, carry try-guards into nested defs, resolve handlers in the caller's namespace, scope bindings per def, keep every raise site per class), then read each row; a reachable raise is added to the caller's Raises section, an unreachable one goes into the exclusion table with its reason (the table then needs per-exception entries and names outside `jnwb.__all__`, which `test_exclusions_are_live` refuses today); move 17-161 to 0.2.19 after 17-130, whose renames rewrite the same docstrings | 2: same, in 0.2.18; 3: keep the check at own bodies and nested helpers, and rule the extension not required | under 1 or 2: the extended test passes, and each fails it when planted: an undocumented raise in a called helper, in a called method, in a nested def called outside its try, and a second undocumented class on a callable whose first is excluded; under 3: the ruling recorded and 17-161 closed with the current test | 17-161 |

## C. Engineering the agent resolves (stated, executed)

| Id | Decision and reason | Check |
|---|---|---|
| C1 | 17-132, part 3: `bipolar_reference` returns depth order because n - 1 differences have no input row to return to (its docstring says so: row i is `data[order[i+1]] - data[order[i]]`); `laplacian_reference` keeps n rows, so it returns them at input positions. Both are right. The defect is the Laplacian docstring: it says output row i is `data[order[i]] - mean(neighbours)`, but the code writes that value to row `order[i]` (`result[order] = out`, `spectral/_reference.py`). Only the docstring changes, so goal F1 is not touched (gate 19 hashes bodies without docstrings) | a test pins each order on a permuted `channel_order`; gate 19 passes |
| C2 | 17-167: `README.md:22` says label permutation "requires" a scheme; `cluster_permutation_test` defaults it (`statistics/_cluster.py:130-131`). The sentence changes to the code's behaviour: "Label permutation uses a stated exchangeability scheme (`global` or `within_group`); `cluster_permutation_test` takes `within_group` when `groups` is given, else `global`." Making `scheme` required would be a breaking API change, which is yours, and nothing asks for it | `grep -n exchangeability README.md` returns that sentence |
| C3 | 17-161: extend `tests/test_public_raises_documented.py` to called module helpers, public-class methods and the 45 `jnwb.paths` and `jnwb.testing` exports; the skill row waits on B6. Run 2026-12-02: the extension fails with 162 rows, so the rest moved to B11 | a planted undocumented raise in a called helper fails the test |
| C4 | 17-170, 17-164, 17-166, 17-160: executed in separate clones and integrated in this wave; independent review and a SHA-bound receipt in `artifacts/evidence/0.2.18/blocks.md` | per item Check |
| C5 | 18-01, except the B1 line: the 12 agent and review-skill lines and seven of the eight wording edits land from their bundles; the handoff notes, the checklist snapshot and the C901 step drop as the item states | per item Check |

## Order once answered

A1 then A2 (17-171, 18-04); A3, A4 and C1 (17-132); A5 (17-131); B4 then A6 and B2 (18-02);
B5 to B9 and B11 each unblock one item; B10 unblocks the 0.2.19 rows it names.
