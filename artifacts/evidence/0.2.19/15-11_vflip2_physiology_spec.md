# 15-11: vFLIP2 against CSD and MUA layer 4 on the omission probes (preregistration)

Fixed before any run on the corpus. Hamm, 2026-12-02: the vFLIP2 validation is checked against CSD and MUA L4
(`artifacts/rulings/2026-12-02.md`, "15-11 reference"). It replaces the planted-crossover table on the Bastos
lab simulation code, which LANSA could not supply (no crossover known by construction) and which is not requested.

## Question and estimand

Question: on real laminar probes, does the crossover vFLIP2 reports sit at layer 4 as two independent
physiological markers locate it?

Per probe p with all three positions defined, in um along the shaft from its first contact (z order):

- `x_v(p)`: vFLIP2's `crossover_channel` times the pitch;
- `x_c(p)`: the earliest evoked CSD sink, `jnwb.evoked_csd_sink(...)["earliest_position_um"]`;
- `x_m(p)`: the earliest evoked MUAe onset (definition below).

Estimand, per reference r in {c, m}: `D_r = median_p |x_v(p) - x_r(p)|`, um. Ceiling: `D_cm = median_p |x_c(p) - x_m(p)|`,
the agreement of the two references with each other.

## Inputs

- The 22 top-level `*.nwb` files in `/mnt/f/nwb-omission` (the set the isi_cv receipt hashed); `_staging_ks2/` and
  other subfolders are excluded.
- Probes: each electrode group. The LFP and MUAe series of a probe are the `acquisition` ElectricalSeries whose
  `electrodes` region selects that group's rows; a series that selects rows of two groups is a refusal.
- Contacts sorted by electrode `z`; pitch = the unique `diff(z)` in um. A probe whose `diff(z)` is not constant
  (to 1e-6 mm) is excluded and counted.
- Primary set: probes whose `location` is given by `--primary-location` (run with the visual-area strings the
  files carry). Other probes are computed and reported as a secondary stratum, never pooled into `D_r`.
- Sampling rate from the series (`starting_time` rate); a series with timestamps is a refusal.

## Events

- Flash onset: each `intervals/flash` row with `codes == 101`, moved to the first
  `intervals/photodiode_1_detected_changes` start in `[0, 60]` ms after it. A row with no photodiode change in
  that window is dropped and counted. Every table, column and code name is a command-line argument; these are
  the defaults.
- Epochs: `[-200, 800)` ms around each onset, 1000 samples at 1 kHz. An epoch outside the recording is dropped.
- A probe with fewer than 50 epochs is excluded and counted.

## The three positions

1. vFLIP2: `jnwb.vflip2_from_lfp(lfp_epochs, fs, contact_spacing=pitch_mm)`, `lfp_epochs` (n_contacts, 1000,
   n_epochs), default `omega_cut` 6. Primary: probes with `accepted` True. Secondary: every probe with a
   `crossover_channel`, accepted or not, reported apart.
2. CSD: trial-averaged LFP epochs, `jnwb.evoked_csd_sink(erp, times_ms, pitch_um=pitch)` with its defaults
   (baseline t < 0, smooth 50 um, onset z 3 for 5 ms from 25 ms). Primary: `earliest_position_um`; secondary:
   `strongest_position_um`.
3. MUAe: trial-averaged MUAe epochs; baseline (t < 0) mean subtracted and divided by the baseline SD per contact;
   Gaussian smoothing along the shaft with SD 50 um (`jnwb` helper if one exists, else `scipy.ndimage.gaussian_filter1d`
   with SD 50/pitch contacts); onset per contact = first t >= 25 ms at which z stays >= 3 for 5 ms; `x_m` = the
   contact with the earliest onset, ties to the larger peak z in `[25, 150]` ms. Undefined when no contact has an onset.

Positions are not snapped to each other; each uses its own contact grid of the same probe.

## Inference

- Uncertainty: 95% percentile bootstrap of `D_r` and `D_cm`, resampling sessions (a session's probes move
  together), 10,000 draws.
- Null: `D_r` against the same statistic with references deranged across probes of the primary set
  (each probe's `x_v` paired with another probe's `x_r`), 10,000 derangements; one-sided
  `p = (1 + #{null <= observed}) / (1 + 10000)` (Phipson and Smyth 2010).
- Seed: one `numpy.random.SeedSequence(20261203)`; bootstrap and null take separate children.
- n: probes per stratum, sessions, subjects, and every exclusion by reason.

## Verdict (fixed now)

Per reference r: `agrees` when `D_r <= 200` um (half the 400 um default granular thickness, `label_layers`)
and `p_r < 0.05`. Overall: `reproduces` when both references agree, `partial` when one does, `does_not` when
neither. `D_cm` is reported beside it; when `D_cm > 200` um the references disagree with each other, and the
verdict carries that as a limitation. A primary set with fewer than 10 probes for a reference makes that
reference `unresolved`, never a pass.

## Controls

- Known positive: a synthetic probe (`jnwb.testing` laminar generator) with a planted crossover and a planted
  evoked sink and MUAe onset at declared contacts; the script recovers each within one contact.
- Known negative: the same probe with epochs time-shuffled per contact (onsets destroyed): CSD and MUAe
  positions undefined or the check fails.
- Null: the derangement above; the synthetic unit test also checks that a deranged synthetic set gives p >= 0.05.

## Output

`artifacts/benchmarks/realdata/vflip2_physiology_receipt.json`: question, estimand, every per-probe position
with its inputs (file, group, location, pitch, n_epochs, omega, accepted), each statistic with its CI and p, the
verdict, the exclusions, input hashes (dataset shape, dtype, sha256 of the epochs read), script and estimator
sha256 (`vflip2_from_lfp`, `evoked_csd_sink`), seed. Written by `scripts/vflip2_physiology_receipt.py --write`
on a clean tree. Omission results stay in the repository (ruling 2026-11-09, decision 2): no dashboard card.

## Limitations stated now

- Neither reference is ground truth. Agreement between three methods measures consistency, not accuracy.
- Probe insertion depth varies; the derangement null pairs positions from different insertions, so a small `D_r`
  under the null needs only that L4 sits at a consistent shaft position across probes. The receipt reports the
  spread of `x_c` and `x_m` so a reader can judge how hard the null is.
- Bad channels are not removed (no curation step); a bad contact can move a CSD sink.
