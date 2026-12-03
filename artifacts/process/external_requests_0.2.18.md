# 0.2.18 external requests and issue replies

Prepared 2026-12-01 at `dev` ece566c4. Sending is Hamm's: decision packet B10 and B2. B3 ran on Hamm's word of 2026-12-02 (option 2), which supersedes R5.

Sent on Hamm's word of 2026-12-02 ("Recommend all four"; R3's last paragraph replaced with his text):
- R1: sent to the main-jaxfne session over the local agent bus. Its reply on 2026-12-02: it holds none of the three commits. It indexed `jaxfne.bundle` (41,903 objects; 0 matches; its dev head 22adb682 resolves, the positive control; 4d049f8c is absent) and ran `cat-file` over 455 git stores on vlix (0 hits). It did not read Windows-only stores on vwin-pc, vmac, or the GitHub remote's unreferenced objects. Whether the commits are lost (R1 option 2) is Hamm's call.
- R2: a Gmail draft to Andre Bastos, waiting for Hamm to send it.
- R3: posted on issue 46 (comment 7364675187). Issue 46 stays open until Hamm closes it.
- R4: posted as the closing comment of pull request 47, which is now closed.

## R1. 17-144: the jaxfne isi_cv commits

To: jaxfne-orchestrator, or whoever holds the `cl-jnwb16e` clone from vwin-pc.

> jnwb needs three commits from the 16-12 isi_cv work: `0e06993c`, `9980f58d`, `5fa63dd3`. They were made in
> `E:/cl-jnwb16e` on vwin-pc, and that path no longer exists. None of the three is on `origin`. A sweep on
> 2026-11-25 searched every git store and bundle readable from vlix, including 22 bundles and the jaxfne
> salvage, and found none of them (`artifacts/evidence/0.2.17/17-144_provenance.md`). The one unread candidate
> is `/mnt/f/repo_salvage_2026-11-10/jaxfne/jaxfne.bundle`: its fetch failed on missing object `4d049f8c`.
>
> Please do one of the following:
> 1. Push the three commits to a branch of `HNXJ/jnwb`, or attach a bundle (`git bundle create isi_cv.bundle
>    <base>..5fa63dd3`) together with its base SHA.
> 2. Confirm that they are lost. jnwb will then rebuild the isi_cv receipt from its producer (16-12) and record
>    the loss.
>
> They gate the 0.2.19 rows 17-144 and 16-12.

## R2. 15-11: Andre Bastos's laminar simulation code

To: Andre Bastos (from Hamm).

> jnwb's vFLIP2 now has a fixed recovery table for a generator that plants vFLIP2's own crossover. Its
> measured rates are recovery 29 of 100 within one contact and false acceptance 24 of 100 on noise-only probes;
> both miss their targets and are reported as misses. The same table has to run on your simulation code before
> any validation claim is made. Could you share:
> 1. the simulation code that produces the laminar LFP your vFLIP analyses use, at a fixed commit or as an
>    archive, with any license terms;
> 2. the parameters for one planted-crossover condition and one noise-only condition (sampling rate, contact
>    count and pitch, duration, SNR definition, seed handling);
> 3. how its ground-truth crossover is defined, so that it can be matched to vFLIP2's (relative band-power
>    crossing inside the selected window).
>
> jnwb runs the table under the contract it uses for its own generator
> (`artifacts/evidence/0.2.13/vflip2_generator_design.md`: 100 probes per set, exact Clopper-Pearson intervals,
> fixed parameters, nothing tuned). It records the input and producer hashes and commits the receipt. The
> code is used only to produce that receipt; jnwb does not redistribute it unless you say so. The result enters
> the 0.2.19 release if it arrives in time for that cycle; otherwise vFLIP2 stays reported as unvalidated.

## R3. Issue 46 reply (after decision packet A6 and B2; text for recommendation 1)

> Thanks for the clear write-up. The boundary reading is right: the agent wraps the website pipeline and its
> condition tables, so it stays outside jnwb.
>
> 1. Link: `vysha-exe/vFLIP-GLO` is not reachable from outside the lab (GitHub returns 404). `docs/agents.md`
>    will not link it while that holds. Once it is public, a PR that adds one line under third-party agents is
>    welcome.
> 2. Both pieces are welcome, as two functions with synthetic ground-truth tests under `jnwb-laminar`:
>    - `resample_to_crossover_grid(profiles, depths_um, crossover_um, grid_um)`: linear interpolation onto a
>      grid relative to each probe's crossover, NaN outside each probe's support, with the crossover passed
>      in from any source;
>    - `pooled_laminar_contrast(a, b, probe_ids, n_shuffles, rng, unit_ids=None, null="units")`: per depth,
>      the one-sample t over independent units (probes of one animal or session averaged into one unit;
>      `unit_ids` names the unit, default the probe). Magnitude by sign flips of each unit's whole profile,
>      which supports a claim about the population of units (the default), or by label shuffles within
>      each unit (`null="trials"`), which covers the sampled units only; both with max-t correction across
>      depth. Prevalence by an exact per-unit sign test, Holm-corrected across depth. A claim over animals
>      needs `unit_ids` set to animals.
>
>    Two limits the docs will state. The label shuffles assume exchangeable labels: randomized condition
>    assignment establishes that, and interleaving trials alone does not. The calibration tests the global
>    null and one partial alternative with independent depth bins; max-t's strong family-wise control under
>    other partial alternatives needs subset pivotality, which it does not test (Holm's holds given valid
>    per-depth p values).
>
>    A note on vFLIP2 crossovers: at the current defaults, vFLIP2 recovers a planted crossover within one contact
>    in 29 of 100 probes and accepts 24 of 100 noise-only probes. Pooled contrasts aligned on vFLIP2 crossovers
>    inherit that misalignment, so the docs will say so.
>
> Both functions have now been integrated into the development branch of jnwb and are scheduled for inclusion
> in version 0.2.18, subject to the release verification process.

## R4. PR 47 closing comment

> Closing as discussed in #46: the agent depends on the website pipeline and condition code, which jnwb's
> boundary keeps out, and the PR is marked not for merge. The two generic pieces land in jnwb
> directly; see the answer in #46.

## R5. Dashboard reactivation (packet B3, recommendation 1; superseded)

Superseded 2026-12-02: B3 was ruled option 2 and executed (manual run 46817660374 published `739f2302`;
packet B3). Steps 4 and 5 still hold for the 0.2.18 `main` push. The plan as drafted:

1. Agent, after 17-170 lands: run `python scripts/build_dashboard.py --out <scratch>` at the `dev` tip and
   record rc 0.
2. Hamm: `gh workflow enable dashboard --repo HNXJ/jnwb`. This changes a repository setting; jnwb is eligible
   for hosted CI.
3. First publish: the 0.2.18 `main` push, which Hamm approves. A manual run is option 2.
4. Agent, after that push: `gh run list --repo HNXJ/jnwb --workflow dashboard -L 1` shows `success` at the
   `main` SHA, and the served page names that SHA.
5. Rollback: `gh workflow disable dashboard --repo HNXJ/jnwb`.
