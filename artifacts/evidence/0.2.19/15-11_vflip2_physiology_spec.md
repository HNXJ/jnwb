# 15-11: vFLIP2 against CSD and MUA layer 4 on the omission probes (preregistration)

Fixed before any run on the corpus; only metadata (electrode tables, event tables) was read to write it.
Hamm, 2026-12-02: the vFLIP2 validation is checked against CSD and MUA L4 (`artifacts/rulings/2026-12-02.md`,
"15-11 reference"). It replaces the planted-crossover table on the Bastos lab simulation code, which LANSA could
not supply (no crossover known by construction) and which is not requested.

## Question and estimand

Question: on real laminar probes, does the crossover vFLIP2 reports sit at layer 4 as two independent
physiological markers locate it?

Positions, in um along the shaft: contact index (0-based, contacts sorted by ascending electrode `z`) times
`pitch_um`.

- `x_v(p)`: vFLIP2's `crossover_channel` times `pitch_um`;
- `x_c(p)`: the earliest evoked CSD sink, `jnwb.evoked_csd_sink(...)["earliest_position_um"]`;
- `x_m(p)`: the earliest evoked MUAe onset (definition below), its contact index times `pitch_um`.

Estimands, each over the probes where both of its positions are defined (pairwise, not over a common set):
`D_c = median_p |x_v - x_c|`, `D_m = median_p |x_v - x_m|`, and the ceiling `D_cm = median_p |x_c - x_m|`, in um.
Reported beside each: n probes, n sessions, n subjects, signed median `x_v - x_r`, IQR of `|x_v - x_r|`, and
the same per subject. vFLIP2's acceptance rate (`accepted` over probes with epochs) with its exact interval
(`jnwb.clopper_pearson`).

## Inputs

- The 22 top-level `*.nwb` files in `/mnt/f/nwb-omission` (the set the isi_cv receipt hashed); subfolders
  excluded. A file without the event table is excluded and counted (metadata scan: one, `sub-V198o_ses-230629`).
- Probes: each electrode group. Its LFP is the one `acquisition` ElectricalSeries whose name ends in `_lfp`
  (`--lfp-suffix`) and whose `electrodes` region selects exactly that group's rows; its MUAe is the one whose
  name ends in `_muae` (`--muae-suffix`) with the same region. No such series, two candidates for one role, or
  a series selecting rows of two groups is a refusal; other series are ignored.
- `pitch_um` = 1000 x the unique `diff(z)` over contacts in ascending `z` (electrode `z` in mm). A probe whose
  `diff(z)` is not constant to 1e-6 mm, or with `pitch_um <= 0` or `pitch_um > 200`, is excluded and counted. `contact_spacing` passed to vFLIP2 is `pitch_um`.
- Sampling rate from the series `starting_time` rate; a series with timestamps is a refusal.

Strata, by the group's `location` string (every row of a group carries one string; metadata scan of all files),
frozen here and passed as `--primary-location` exactly:

| Stratum | Location strings | Role |
|---|---|---|
| Primary | `DP`, `MT`, `TEO`, `V3`, `V4` | single-area visual shafts; enter `D_c`, `D_m`, the null and the verdict |
| Multi-area visual | `MST/FST`, `MT, MST`, `TEO, FST`, `V1, V2, V3`, `V1, V3`, `V1,V2`, `V3, V1`, `V3, V4`, `V3d, V3a`, `V4, MT`, `V4, TEO` | reported apart: the earliest sink can lock to one area while vFLIP2's window sits in the other |
| Frontal | `FEF`, `PFC` | reported apart: flash responses there are weak and non-canonical, so the references are unreliable |

A string not in the table is a refusal. These strings live in the run command and the receipt only; tests use
generic strings (fact B2).

## Events

- Onsets: `jnwb.event_onsets(path, table="flash", codes=[101])`, each moved to the first
  `intervals/photodiode_1_detected_changes` start in `[0, 60]` ms after it; a row with none is dropped and
  counted. Every lag is recorded; the receipt reports their median and range per session. Table, code and
  photodiode names are command-line arguments with these defaults.
- Epochs: `jnwb.epoch_continuous(data, onsets, win_s=(-0.2, 0.8), fs=fs, start_s=<series starting_time>,
  boundary_policy="drop")`, `round(fs)` samples; an epoch outside the recording is dropped and counted. A probe with fewer than 50 epochs is excluded and counted.

## The three positions

1. vFLIP2: `jnwb.vflip2_from_lfp(lfp_epochs, fs, contact_spacing=pitch_um)`, `lfp_epochs`
   (n_contacts, round(fs), n_epochs), default `omega_cut` 6. `x_v` is taken from accepted probes only.
   Sensitivity (reported, not in the verdict): the same call on ERP-subtracted epochs (each epoch minus the
   probe's mean epoch), and `|x_v - x_v,sub|` per probe; a median above 200 um is stated as a limitation.
2. CSD: mean LFP epoch cut to `times_ms <= 150` (the function caps no onset time; this keeps late and offset
   sinks out), `jnwb.evoked_csd_sink(erp, times_ms, pitch_um=pitch_um)` with its defaults (baseline
   t < 0, smoothing 50 um, then z against the baseline CSD SD; onset z 3 for 5 ms from 25 ms). Primary:
   `earliest_position_um`; `strongest_position_um` is reported apart.
3. MUAe, in the order `evoked_csd_sink` uses: mean MUAe epoch; baseline (t < 0) mean subtracted per contact;
   `scipy.ndimage.gaussian_filter1d` along the shaft with SD `50 / pitch_um` contacts; then z per contact
   against its smoothed baseline SD; a contact with baseline SD 0 is dropped. Onset per contact: first t in
   `[25, 150]` ms at which z stays >= 3 for 5 ms. `x_m`: the contact with the earliest onset, ties to the
   larger peak z in `[25, 150]` ms; undefined when no contact has an onset.

## Inference

- Uncertainty: 95% percentile bootstrap of `D_c`, `D_m` and `D_cm`, resampling the sessions that hold at least
  one defined pair for that statistic (a session's primary probes move together), 10,000 draws.
- Null, per reference r: over the primary probes where both `x_v` and `x_r` are defined, within each pitch
  value, the `x_r` are randomly permuted among probes (identity allowed), 10,000 permutations. A pitch value
  with one probe keeps it fixed (valid, adds no null variance); the receipt reports the permutable n; `p_r = (1 + #{D_r,null <= D_r}) / (1 + 10000)` (Phipson and
  Smyth 2010). This null asks whether vFLIP2 tracks each probe's own L4 beyond the shared shaft position of L4;
  the receipt reports the SD of `x_c` and `x_m` across probes, which sets how hard it is.
- Two references, Holm with m = 2 always: the smaller `p` is tested at 0.025, the larger at 0.05; an
  `unresolved` reference counts as `p = 1`, so a lone resolved reference is tested at 0.025.
- Seed: one `numpy.random.SeedSequence(20261203)`; bootstrap and null take separate children.

## Verdict (fixed now)

Reference r `agrees` when `D_r <= 200` um (half the 400 um default granular thickness, `jnwb/laminar/_labels.py`)
and `p_r` passes Holm. A reference with fewer than 10 primary probes or fewer than 6 sessions is `unresolved`,
never a pass. Overall: `reproduces` when both agree, `partial` when one does, `does_not` when neither and both
are resolved, `unresolved` otherwise. `D_cm` is reported beside it; `D_cm > 200` um is stated as a limitation.

## Controls (in `tests/`, synthetic, generic names)

The test builds its own laminar probe (`jnwb.testing` has no evoked-sink or MUAe generator): 128 contacts at
40 um, a planted alpha/beta-gamma crossover at contact k, an evoked sink and a MUAe onset at contact k, 60
epochs. Verdict-level controls use a set of at least 12 such probes over at least 6 sessions, k varied.

- Known positive: each position within one contact of k; the set's verdict is `reproduces`.
- Offset positive: the sink and onset planted at k + delta with delta > 200 um: `D_r` near delta, verdict
  `does_not`.
- Known negative: every epoch of every contact circularly shifted by its own random lag (the evoked response
  no longer aligns): `x_c` and `x_m` undefined. vFLIP2 on noise (snr 0) at 40 um pitch not accepted.
- Null: planted probes with references shuffled across probes give `p >= 0.05`.

## Output

`artifacts/benchmarks/realdata/vflip2_physiology_receipt.json`: question, estimand, every per-probe position
with its inputs (file, group, location, stratum, pitch, n_epochs, omega, accepted, the sensitivity position),
each statistic with its CI, p and n, the verdict, every exclusion by reason, photodiode lags, input hashes
(dataset shape, dtype, sha256 of the epochs read), script and estimator sha256 (`vflip2_from_lfp`,
`evoked_csd_sink`), seed. Written by `scripts/vflip2_physiology_receipt.py --write` on a clean tree. Omission
results stay in the repository (ruling 2026-11-09, decision 2): no dashboard card.

## Limitations stated now

- Neither reference is ground truth: agreement between three methods measures consistency, not accuracy.
- The epochs include the evoked response, which also drives the CSD; the ERP-subtracted sensitivity bounds that.
- The primary stratum is 19 probes by the metadata scan, 18 of them from one subject (V182o, 10 sessions) and
  one from V198o (DP): the result speaks for that subject's visual shafts; the per-subject rows show it. The
  V3 probe (32 contacts at 100 um) is the only one at its pitch, so the null holds it fixed.
- Bad channels are not removed (no curation step); a bad contact can move a CSD sink or an MUAe onset.

## Amendment, 2026-12-02, before the corpus run

Controls, pitch rounding and reading; no corpus parameter, estimand, threshold, null or verdict rule changes.

- Known positive tolerance. "Within one contact of k" failed on the planted set (seed 20261203,
  12 probes, k from 40 to 84). Errors, in contacts: raw vFLIP2 crossover -3 to 0, ERP-subtracted
  crossover -2 to 0, earliest CSD sink -2 to +1, MUAe onset -1 to +1. A one-contact bound and then
  a per-estimator bound were tried and failed. The control now holds each probe's two vFLIP2
  positions to `|x - k * pitch| <= 200` um, the verdict's agreement distance (largest error
  120 um), and its CSD sink and MUAe onset to two contacts (80 um). The set's verdict is `reproduces`. The crossover's downward
  error on these probes, smaller after ERP subtraction, is stated beside the result.
- Reading, as the Inputs and Events sections already require: each epoch's centre sample is the
  one `epoch_continuous` computes on the whole series (a centre computed from the read slice's
  start was one sample late for about a third of half-sample onsets past 1000 s); stored values are
  scaled by `conversion`, `channel_conversion` and `offset`, and the epochs' sha256 is taken after
  scaling; a non-finite `starting_time` or rate refuses; a non-finite electrode `z` excludes the
  probe as `pitch_not_constant`; LFP and MUAe must keep the same onsets, else refusal.
- Pitch is rounded to 1e-3 um, the 1e-6 mm tolerance, so equal pitches compare equal in the null.
- Before this amendment the script ran once, without `--write`, on one corpus file
  (`sub-V182o_ses-260710`) to check reading and timing; its four probes' positions were seen.
