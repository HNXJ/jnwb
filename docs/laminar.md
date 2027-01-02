# Laminar Depth

Seven operations read cortical depth from the contacts of one linear probe shaft. Six return
`accepted=False` when the recording does not support their pattern; `label_layers` labels every
contact `"na"` when the `vflip` result it is given is not accepted. Read `accepted` before
any number. Probe geometry and the unit-to-layer lookup are on
[Addressing & Metadata](02_paths_addressing_metadata.md), with the identifiability criteria of
a `zflip` delay; the [laminar tutorial](tutorials/02_laminar.md) runs the same calls on a
longer synthetic session.

| Operation | Reads | Returns |
|---|---|---|
| `vflip` | a channels-by-frequency PSD | the crossover contact between superficial gamma and deep alpha-beta power |
| `vflip2` | a channels-by-frequency PSD, or LFP through `vflip2_from_lfp` | the published vFLIP2's best window, its omega, orientation and crossover row |
| `vflip_gi` | a channels-by-frequency PSD, or LFP through `vflip_gi_from_lfp` | gain-invariant vFLIP-GI's best window, omega, orientation and crossover row (relative spectral composition) |
| `vflip_aperiodic_gi` | a channels-by-frequency PSD, or LFP through `vflip_aperiodic_gi_from_lfp` | gain- and tilt-invariant crossover via aperiodic excess PSD and Berger's Intersection-Union Test |
| `label_layers` | an accepted `vflip` result and its probe geometry | `"superficial"`, `"input"`, `"deep"` or `"na"` per contact |
| `xflip` | channels-by-time data or a correlation matrix | contiguous blocks of correlated contacts, tested against surrogates |
| `zflip` | channels-by-time LFP in depth order | the phase-delay gradient across contacts, and an apparent velocity |

### Which variant should I use?

| Question / nuisance condition | Use | Key caveat |
|---|---|---|
| Quick baseline crossover with range normalization | `vflip` | Fixed default bands; not the published FLIP/vFLIP procedure |
| Reproducing published Major et al. (2025) | `vflip2` / `vflip2_from_lfp` | Sensitive to per-contact gain; default `omega_cut=6` accepts 24/100 noise-only probes at 100 micrometers SNR 0 (37–39 at 150–200 micrometers; accepted = candidate only) |
| Contact gains vary (impedance/amplification) | `vflip_gi` / `vflip_gi_from_lfp` | Measures relative composition; accepts pure `1/f` tilt or single-band ramps (1.000 in synthetic sweeps), recovers within 1 contact on 18–26% of planted probes at 100 micrometers; inspect `diagnose_vflip_gi` heuristic flags (`aperiodic_tilt_flag`, `single_band_flag`); `vflip2` rejects tilt (0/500) but accepts 63–93% of single-band ramps and is gain-sensitive |
| Contact gains *and* `1/f` spectral tilt vary | `vflip_aperiodic_gi` / `vflip_aperiodic_gi_from_lfp` | Permutation null anti-conservative on smooth random profiles; see [§2](#vflip_aperiodic_gi-aperiodic-aware-gain-and-tilt-invariant-estimation) |
| Contiguous correlated contact blocks | `xflip` | Pass `contact_spacing_um` to set the minimum block to layer-4 thickness; otherwise it is 2 contacts |
| Inter-contact phase delay | `zflip` | Reports apparent phase velocity, not conduction speed or causality |
| Epoched LFP with bad-channel curation + layer labels | `curate_and_label` | Grades A/B carry laminar claims; C/D are sensitivity checks |
| Stimulus-evoked current sink depth | `evoked_csd_sink` | Unadjusted `min_sink_z=3.0` fires on global noise nulls; see [§7](#7-evoked-current-source-density) |

## 1. One call each

```python
import numpy as np
import pandas as pd

import jnwb
import jnwb.testing

fs = 1000.0
rec = jnwb.testing.synth_laminar_motif(24, 5000, fs, c_crossover=11.5, pitch_um=100.0,
                                       snr=20.0, rng=0)
electrodes = pd.DataFrame({"x": 0.0, "y": 0.0, "z": 100.0 * np.arange(24),
                           "channel_id": [f"ch{k}" for k in range(24)]})
geom = jnwb.probe_geometry(electrodes, units="um")

# The spectrolaminar crossover, with depth measured from the shallow end of z.
freqs, psd = jnwb.compute_psd(rec.lfp, fs, axis=-1)
fit = jnwb.vflip(psd, freqs, probe_geometry=geom, depth_axis="z", shallow_end="min")
layers = jnwb.label_layers(fit, geom, depth_axis="z", shallow_end="min")
assert fit.accepted and layers["ch0"] == "superficial" and layers["ch23"] == "deep"

# Blocks of 8 and 16 correlated contacts.
data, _, _ = jnwb.testing.synth_correlation_blocks((8, 16), n_samples=400, rng=0)
blocks = jnwb.xflip(data, rng=0)
assert blocks.accepted and blocks.boundaries == (8,)

# One broadband wave reaching each deeper contact 5 ms later.
noise = np.random.default_rng(0)
spectrum = np.fft.rfft(noise.normal(size=4000))
f = np.fft.rfftfreq(4000, 1 / fs)
wave = np.array([np.fft.irfft(spectrum * np.exp(-2j * np.pi * f * 0.005 * k), n=4000)
                 for k in range(6)]) + 0.1 * noise.normal(size=(6, 4000))
delay = jnwb.zflip(wave, fs, orientation="superficial_to_deep", pitch_um=100.0, rng=0)
assert delay.accepted and delay.directionality == "superficial_to_deep"
```

![vFLIP band profiles with layer labels and crossover, xFLIP contact blocks, zFLIP adjacent-contact wPLI](assets/figures/fig29_laminar_one_call.png#only-light)
![vFLIP band profiles with layer labels and crossover, xFLIP contact blocks, zFLIP adjacent-contact wPLI](assets/figures/fig29_laminar_one_call.dark.png#only-dark)

Synthetic: the example's seeded motif probe. A: the band profiles of `jnwb.vflip` and the layers of `jnwb.label_layers`, with the crossover near the motif's contact 11.5. B: `jnwb.xflip` on two blocks of 8 and 16 contacts. C: `jnwb.zflip` on a wave that reaches each deeper contact 5 ms later.

## 2. vFLIP, vFLIP2 and vFLIP-GI (`jnwb.laminar`)

### `vflip` is not the published vFLIP

`vflip` tests for the spectrolaminar motif of Mendoza-Halliday et al. (2024) and shares its
name with that paper's FLIP and frequency-variable vFLIP, not their procedure. The paper
divides each frequency by the power of the channel with the highest power, uses 10-19 Hz and
75-150 Hz, and fits linear regressions over the channel range that maximizes a goodness of
fit; vFLIP also searches over band pairs. `vflip` normalizes by the range across contacts,
uses fixed default bands and scores the fit by its support score, so its crossover is not a
FLIP or vFLIP crossover.

A fit with no support at all scores `-inf`, so no finite `min_support_score` accepts it.

### `vflip2`, the published vFLIP2

`vflip2` ports vFLIP2.m of Major et al. (2025) step by step; its docstring lists the steps
with their MATLAB lines and the known differences from the vFLIP2 description, which the port
reproduces rather than fixes. It searches windows of rows at least one layer 4 thick
(0.586 mm by default) whose proximal and distal rows advance in steps of `round(0.1 mm / spacing)` rows,
so every row is visited at 100 micrometers spacing and coarser, and finer shafts are strided; within each window it finds a low band (between 4 and 70 Hz, exclusive) and a high band
(between 40 and 150 Hz, exclusive) where the two halves of the window differ, and scores the window by omega. The window is accepted when
omega exceeds `omega_cut`, 6 by default; a rejected window keeps its values so they can be
read. The cut matches `vFLIP2.m`. On noise-only synthetic probes it accepts
24 of 100 (95% CI 0.16 to 0.34; default nuisance cell, SNR 0; target at most 5 of 100, missed), so an accepted fit is a candidate crossover, not by itself evidence
of one. The unconditional planted recovery is 29 of 100 (95% CI 0.20 to 0.39) against a target of at least 90, also missed. At matched SNR 0 it accepts, by contact spacing, 0 of 100 at 25 and
50 micrometers, 24 at 100 micrometers, 37 at 150 micrometers and 39 at 200 micrometers. Omega counts frequency bins, so it changes with the bin width and
frequency range of the PSD.

Rows are 0-based PSD rows in shaft order. `orientation` is `"upright"` when the deep group,
with more alpha-beta power, lies in the window's higher rows, and `"inverted"` when it lies
in the lower rows. `vflip2_from_lfp` computes vFLIP2.m's Hanning-window PSD from continuous
LFP (cut into 1 s trials) or from trials, then calls `vflip2`.

```python
import numpy as np

import jnwb
import jnwb.testing

fs = 1000.0
rec = jnwb.testing.synth_laminar_motif(24, 5000, fs, c_crossover=11.5, pitch_um=100.0,
                                       snr=20.0, rng=0)
gen = np.random.default_rng(0)
f = np.fft.rfftfreq(5000, 1 / fs)
# Notch the motif's per-contact beta (10-25 Hz); share one waveform per probe half and
# run a 15-35 Hz wave across the contacts, 5 ms per contact.
motif = np.fft.irfft(np.fft.rfft(rec.lfp, axis=-1) * ((f < 10.0) | (f > 25.0)), n=5000,
                     axis=-1)
shared = gen.normal(size=(2, 5000))
spectrum = np.fft.rfft(gen.normal(size=5000)) * ((f >= 15.0) & (f <= 35.0))
wave = np.array([np.fft.irfft(spectrum * np.exp(-2j * np.pi * f * 0.005 * k), n=5000)
                 for k in range(24)])
lfp = motif + 3.0 * np.repeat(shared, 12, axis=0) + 12.0 * wave
fit2 = jnwb.vflip2_from_lfp(lfp, fs, contact_spacing_um=100.0)
assert fit2.accepted
# fit2.crossover_channel is where the relative band powers cross, which need not be the
# generator's amplitude-weight crossover.

# The accepted window restricts xflip and zflip to its rows; its orientation names
# zflip's depth direction.
blocks2 = jnwb.xflip(lfp, rows=fit2, contact_spacing_um=100.0, rng=0)
delay2 = jnwb.zflip(lfp, fs, orientation=fit2, rows=fit2, rng=0)
assert blocks2.accepted and blocks2.boundaries == (12,)
assert fit2.orientation == "upright" and delay2.accepted
assert delay2.directionality == "superficial_to_deep"
```

`xflip` given `contact_spacing_um` reports `boundaries_um` from row 0 and sets its shortest
block to the layer-4 thickness in contacts. A rejected `VFlip2Result`, or one with no window,
raises `ValueError` in both.

### `vflip_gi`, gain-invariant vFLIP

`vflip_gi` (and `vflip_gi_from_lfp`) applies per-contact geometric-mean normalization
(`gain_invariant_psd`) over `DEFAULT_NORM_BAND_HZ` (`(5.0, 149.0)` Hz) before running vFLIP2's
window search, band selection, quadratic regression goodness, and omega scoring. Because scalar
contact gains $g_i^2$ cancel identically in log-space, `vflip_gi` measures **relative spectral
composition across cortical depth**, whereas `vflip2` measures **relative spectral power across
cortical depth** (including broadband biological amplitude differences).

Scientific scope and limitations:
- **Geometry-conditioned threshold:** By default (`omega_cut="geometry"`), `vflip_gi` interpolates
  the 95th-percentile `snr=0` null threshold across `(n_active_channels, contact_spacing_um)`
  (`jnwb.laminar.VFLIP_GI_OMEGA_CUT` is the 32-contact, 100 micrometers reference `7.06`). On held-out
  disjoint seeds (`n=500`), geometry-conditioned cuts hold null FPR to `0.036–0.076` across
  `16–64` contacts and `100–200` micrometers spacing (versus `0.014–0.498`, above `0.05` in 9 of 12 geometries, for a fixed 100 micrometers cut); at `64` contacts with `50` or `100` micrometers spacing, FPR reaches `0.076` (`38/500`, exact 95% Clopper-Pearson CI `[0.054, 0.103]`), above nominal `0.05`.
- **Single-band and $1/f$ slope segregation:** Because normalized log power sums to zero per
  contact, a single-band depth gradient (e.g., gamma-only or beta-only) or a pure aperiodic
  $1/f^{\chi(i)}$ tilt manufactures an opposing gradient in the complementary band (`1.000`
  acceptance in synthetic sweeps). Inspect `diagnose_vflip_gi` heuristic flags (`aperiodic_tilt_flag`,
  `single_band_flag`; an unset flag does not clear a fit); unnormalized `vflip2` rejects pure
  $1/f$ tilt (0/500) but accepts 63–93% of single-band ramps in 32-contact, 100 micrometers synthetic
  sweeps and is gain-sensitive.
- **Crossover localization:** In 100 micrometers planted-motif sweeps, `vflip_gi`
  recovers within 1 contact on `18–26%` of probes (`median_abs_err = 3.0` contacts, P90 `5–6` contacts) and can
  diverge from `vflip2` when low and high bands have unequal bandwidths. For downstream `xflip`/`zflip`, pass
  `rows=res` (or `rows=(res.proximal_channel, res.distal_channel)`).

```python
import jnwb
import jnwb.testing

rec = jnwb.testing.synth_vflip2_crossover(32, 5000, 1000.0, z0=15, snr=4.0, rng=0)
res_gi = jnwb.vflip_gi_from_lfp(rec.lfp, 1000.0, contact_spacing_um=100.0)
assert res_gi.accepted and res_gi.observable == "relative_spectral_composition"
freqs, psd = jnwb.compute_psd(rec.lfp, 1000.0, axis=-1)
diag_gi = jnwb.diagnose_vflip_gi(psd, freqs, contact_spacing_um=100.0)
```

Use `jnwb.diagnose_vflip_gi` (returning `VFlipGIDiagnosis`) to run `vflip_gi` unmodified alongside heuristic calibration-domain bounds (`in_calibration_domain`, `domain_warnings`), heuristic $1/f$ tilt and single-band gradient flags (`aperiodic_tilt_flag`, `single_band_flag`), and optional `vflip2` concordance (`compare_vflip2=True`).

### `vflip_aperiodic_gi`, aperiodic-aware gain- and tilt-invariant estimation

`vflip_aperiodic_gi` and `vflip_aperiodic_gi_from_lfp` (returning `VFlipAperiodicResult`) form a distinct lineage from `vflip_gi`. First, `aperiodic_excess_psd` subtracts a per-contact log-log aperiodic baseline using octave-weighted quantile-L1 + asymmetric Tukey biweight regression, making the excess spectrum exact-invariant (`< 1e-12` on noisy probes) to contact-wise scalar gains and $1/f^{\delta_i}$ power-law tilts. Next, `vflip_aperiodic_gi` tests opposing low- and high-band depth gradients with Berger's Intersection-Union Test (`p_value = max(p_low, p_high)` across surrogates). With the default `null_method="permutation"` on synthetic controls (`n=200` per stream), false-positive rate is `0.000` on `1/f` exponent depth gradients, parallel bands, and 128-channel Neuropixels nulls (`0.000` held-out), `0.020`–`0.025` (`0.020`–`0.030` held-out) on single-band ramps, and `0.150` (`0.125` held-out) on `smooth_random_profiles` because the depth-permutation null assumes conditionally exchangeable contacts given the aperiodic baseline and is anti-conservative under unmodeled spatially smooth random band profiles. Detection power is `0.970`–`1.000` (`0.960`–`1.000` held-out) for interior crossovers (`0.3`–`0.8` shaft depth), and `0.870` (`0.880` held-out) near the `0.2` shaft edge where one band spans few contacts; crossover localization is biased ~1–4 contacts toward the shaft center at off-center depths: `0.2` (`+1.99`; `+1.57` held-out), `0.3` (`+0.91`; `+1.28` held-out), `0.7` (`-2.87`; `-2.45` held-out), and `0.8` (`-2.81`; `-3.83` held-out), with a `-0.40` (`-0.90` held-out) offset at `0.5`. Opt-in `null_method="phase_randomization"` preserves per-band spatial autocorrelation (assuming approximately uniform contact spacing along unmasked channels); on a held-out stream (`SeedSequence(0x5A7E01)`), it lowers `smooth_random_profiles` FPR to `0.035` (`7/200`; primary nulls `0.000`–`0.040`) while trading off planted-crossover TPR (`0.360`, `0.550`, `0.810`, `0.640`, `0.460` at depths `0.2`, `0.3`, `0.5`, `0.7`, `0.8`). When `probe_geometry` is supplied, `index_space` is `"shaft_rank"` and `low_profile`, `high_profile`, `contrast_profile`, `crossover_contact`, `low_peak_contact`, and `high_peak_contact` are indexed in shaft-rank order (`"channel"` order otherwise), while `aperiodic_exponents`, `aperiodic_offsets`, and `bad_channel_mask` always remain in input channel order. Pass `bad_channel_mask` to mask unusable contacts without distorting the fit or bridging gaps.

**Choosing `n_permutations`, `null_method`, and `orientation`:**
- `n_permutations` is required keyword-only (Phipson-Smyth $p$-value floor is $1 / (n_{\mathrm{perm}} + 1)$). Use `n_permutations >= 999` (e.g., `1000`) for $\alpha = 0.05$ resolution in publication runs (`199`–`400` for fast checks).
- **`null_method` rule:** use `"phase_randomization"` as primary on real uniformly spaced laminar probes (spatially smooth volume-conducted LFP; held-out smooth-profile FPR `0.035` vs. `0.125` for `"permutation"`), and report `"permutation"` only as a higher-sensitivity secondary check or when contact spacing is markedly irregular.
- **`orientation`:** defaults to `"auto"` (accepts `"auto"`, `"superficial_to_deep"`, `"deep_to_superficial"`). Keep `bad_channel_mask` in **input channel order** when calling `vflip_aperiodic_gi` (it reorders internally via `geom.linear_order`); only `current_source_density_1d` (which takes no `probe_geometry`) requires reordering both `lfp` and `bad_channel_mask` along `geom.linear_order` beforehand.

**Reconciling `vflip2`, `vflip_aperiodic_gi`, and evoked CSD** (`fuse_laminar_anchors` takes float positions rather than `VFlipAperiodicResult`; `label_layers` accepts `VFlipAperiodicResult` by duck typing when `depth_axis`/`shallow_end` are omitted):

| Outcome | Interpretation & Action |
|---|---|
| Both accept & agree | Strongest candidate crossover; confirm against evoked CSD sink and histology. |
| `vflip2` accepts, `vflip_aperiodic_gi` abstains | Suspect contact-gain variance, $1/f^{\delta_i}$ tilt, or a single-band ramp; do **not** claim a crossover from `vflip2` alone. |
| `vflip_aperiodic_gi` accepts, `vflip2` abstains | Common under large contact-gain spread ($\sigma_g \ge 0.4$); report the gain-invariant crossover and its `null_method` and `p_value`. |
| Both abstain | Report unlocalized (do not impute L4 or assign layer labels). |

```python
res_ap = jnwb.vflip_aperiodic_gi_from_lfp(
    rec.lfp, 1000.0, contact_spacing_um=100.0, null_method="phase_randomization", n_permutations=999, rng=0
)
```

## 3. Declaring the shallow end

Without a declaration, depth runs from the first row of the probe's shaft order, which can be
the deep end. `depth_axis` and `shallow_end` anchor it at the shallow contact, and
`label_layers` must be given the same pair. The declared column must be monotone along the
shaft: on a staggered shaft the lateral column alternates between the two columns of contacts,
and declaring it raises `ValueError`.

## 4. Reproducing a surrogate test

`xflip` and `zflip` record the seed of their surrogates as `surrogate_seed_entropy`; passing
it back as `rng` reproduces the p-values. For a NumPy `Generator` the seed is one child draw
from it, so the caller's stream advances by one draw.

Pooled contrasts (`resample_to_crossover_grid`, `pooled_laminar_contrast`, returning
`PooledLaminarContrastResult`): see
[section 7 of the statistics page](07_statistical_inference_and_nulls.md).

## 5. Curated Layer Labels

`curate_and_label` runs bad-contact detection, short-run interpolation and a graded spectrolaminar
anchor on epoched LFP, then labels every contact. Widths are in micrometers, so it needs the
pitch; the defaults are working values from 25 and 40 micrometer probes, and each is a parameter; vFLIP keeps its own bands.

```python
# lfp: (n_channels, n_epochs, n_samples) in recording order; erp: (n_channels, n_times)
res = jnwb.curate_and_label(lfp, fs, pitch_um=25.0, erp=erp, erp_times_ms=t_ms)
res.grade, res.anchor_um     # "A".."D" or "F"; position from the first contact, um
res.labels                   # "superficial" | "input" | "deep" | "WM" | "outside_cortex" | "na"
```

The grade rests on the anchor's stability across blocks of epochs and on spectral consistency; A and B
carry a laminar claim; C and D are sensitivity checks. xFLIP and the evoked CSD are reported as distances
to the anchor and never move it. One cortical sheet is assumed: `n_crossings` above 1 means the shaft
may need splitting into contiguous ranges. Contacts on one shaft are not independent, so the probe
is the unit of inference. The parts (`detect_bad_channels`, `interpolate_channel_runs`,
`evoked_csd_sink`, `fuse_laminar_anchors`) are public.

## 6. Laminar Phase Profiling & Delay Estimation

Estimates phase gradients across ordered laminar contacts and, only when every adjacent pair's wPLI is at least `min_wpli` (default 0.15) and its phase is linear in frequency, an apparent per-contact phase delay and velocity:

```python
# lfp_matrix: (n_channels, n_samples) ordered along probe shaft
z_res = jnwb.zflip(
    lfp_matrix,
    fs=1000.0,
    orientation="superficial_to_deep",   # row 0 is the most superficial contact
    freq_range_hz=(15.0, 35.0),
    pitch_um=geom.nominal_pitch,
    n_surrogates=50,
)
print("Direction:", z_res.directionality)
print("Delay gradient (s/contact):", z_res.tau_per_channel_s)
print("Apparent velocity (m/s):", z_res.apparent_velocity_m_s)
```

**What these three numbers license.** `tau_per_channel_s` is an apparent phase delay per
contact in seconds, fitted to the phase gradient across depth, and `NaN` with
`delay_identifiable=False` when any adjacent pair or the fit across depth fails its
identifiability gate (phase-frequency $R^2$ at least `min_linearity_r2`, at least 3
frequency bins, a delay inside the unambiguous interval, pair wPLI at least `min_wpli`,
pair wPLI significant against its own phase-randomized surrogates at `alpha`, each contact
carrying at least `min_band_power_fraction` of its detrended power inside `freq_range_hz`,
depth-fit $R^2 \ge 0.5$). With `n_surrogates=0` no pair has its null, so no delay is
reported. The in-band fraction does not catch power leaking
into either band edge: with the default band and segment length, a sinusoid from about
9.5 Hz up to the lower edge, and from the upper edge to about 38 Hz, i.e. within the main
lobe of an edge bin, can carry 0.01 to 0.7 of its power in the band, pass it and still give
a delay. The segments are linearly detrended, so drift and shared slow power do not bias the
delay; broadband background independent at each contact still can (about +7% for a 1/f$^2$
background three times the wave's amplitude);
`apparent_velocity_m_s` is that
gradient expressed as a speed in meters per second, using `pitch_um` for the spacing.
It is an *apparent* phase velocity, not a conduction velocity: a phase gradient of this
shape is produced by axonal conduction, but also by two sources with a fixed phase offset,
by a traveling wave in the local field, and by volume conduction from a single distant
generator. `directionality` is a direction in *depth*, not a direction of causal influence.
It comes from the sign of the gradient along the rows and the `orientation` you state, which has
no default: an electrode table can list contacts from either end, and the LFP cannot say which.
Pass `"deep_to_superficial"` when row 0 is the deepest contact. Reporting any of the
three as a conduction speed or as evidence that one layer drives another is the
association-to-causality step that [Architecture](architecture.md#causal-and-directional-verbs) rules out.

## 7. Evoked Current Source Density

### 1-D CSD stencil (`current_source_density_1d`)

`jnwb.current_source_density_1d(lfp_matrix, pitch_um, conductivity_s_per_m, axis=0)` computes the second spatial derivative $-\sigma\,\partial^2 V / \partial z^2$ via a three-point central difference (`-sigma * (V[k-1] - 2*V[k] + V[k+1]) / h^2`, with `h = pitch_um * 1e-6` meters). When potential is in Volts and conductivity is in S/m, output units are $\text{A}/\text{m}^3$; negative values denote inward current sinks and positive values denote return sources. The three-point stencil assumes uniform conductivity and constant contact spacing along a linear shaft, and drops the two outer contacts (`output[k]` corresponds to `depths[1:-1]`).

### Kernel Current Source Density (1-D kCSD, `kernel_csd`)

`jnwb.kernel_csd(potentials, positions_um, *, conductivity_s_per_m, source_radius_um=500.0, basis_width_um=None, n_basis=300, eval_positions_um=None, reg_lambda=None, lambda_grid=None, bad_channel_mask=None, signal_class=...)` estimates smooth 1-D CSD along uniform or non-uniform linear electrode arrays assuming a homogeneous, isotropic, infinite volume conductor with cylindrical Gaussian source basis functions (Potworowski et al., 2012), returning a `KernelCSDResult` with `csd`, `reconstructed_potentials`, and analytical leave-one-electrode-out cross-validation diagnostics (`selected_lambda`, `cv_errors`, `cv_r2`). It preserves probe-edge contacts and reconstructs across masked `bad_channel_mask` gaps (non-finite entries permitted on masked rows only). `reg_lambda` is normalized by `lambda_max(K)` (growing as `~ source_radius_um^2`, so fixed values are not invariant to `source_radius_um` or probe span), evaluating `eval_positions_um` outside the good-contact range is prior-dominated extrapolation, and finite-radius DC offsets induce nonzero edge CSD (baseline-subtract ERPs beforehand). Negative values denote inward current sinks and positive values denote return sources, matching `current_source_density_1d`.

### Stimulus-evoked sink localization (`evoked_csd_sink`)

`jnwb.evoked_csd_sink(erp, times_ms, *, pitch_um, usable_mask=None, interpolated_mask=None, smooth_um=50.0, sink_window_ms=(40.0, 150.0), min_sink_z=3.0, onset_z=3.0, onset_min_duration_ms=5.0, onset_earliest_ms=10.0, min_contacts=8, edge_policy="interior", baseline_mode="per_contact", baseline_shrinkage=0.0, fwer_correction="none")` subtracts the pre-stimulus baseline (`times_ms < 0`), smooths along the shaft with Gaussian SD `smooth_um` micrometers, computes the negative second difference across usable contacts, and locates both the strongest sink and the earliest sustained sink onset (Mitzdorf, 1985). Non-uniform `times_ms` grids enforce physical elapsed duration `onset_min_duration_ms`, `baseline_shrinkage` shrinks per-contact baseline variances toward the pooled variance, and `fwer_correction` (`"none"`, `"bonferroni"`, or `"baseline_max"`) adjusts `effective_min_sink_z` across contacts and window samples. The returned dictionary records `edge_policy`, `baseline_mode`, `onset_earliest_ms`, `baseline_shrinkage`, `fwer_correction`, and `effective_min_sink_z` alongside the sink metrics.

- **Default vs legacy behavior:** Default parameters (`edge_policy="interior"`, `baseline_mode="per_contact"`, `onset_earliest_ms=10.0`) mask shaft-edge contacts from second differentiation, standardize each contact by its own baseline SD (`ddof=1`), and permit early cortical onsets down to 10 ms. Pass `edge_policy="repeat"`, `baseline_mode="pooled"`, and `onset_earliest_ms=25.0` to reproduce legacy behavior.
- **Standardized strength vs physical magnitude:** Standardized sink strength (`strongest_z`, in baseline-SD units) is reported separately from physical CSD magnitude (`strongest_csd_magnitude`, `peak_csd_contact`, `peak_csd_magnitude`, `peak_csd_position_um`, in ERP units per $\text{m}^2$).
- **Preserved negative results & limits:** `min_sink_z=3.0` is an unadjusted per-contact threshold, so under pure `SNR=0` noise nulls, outer-contact edge false acceptance drops to `0/50` (`0.00`) under `edge_policy="interior"`, whereas global shaft-wide false acceptance remains `50/50` (`1.00`) on 32-contact white-noise probes (`49/50` [`0.98`] on 40 Hz low-pass LFP noise and `40/40` [`1.00`] on 16-contact white-noise probes). Under autocorrelated 40 Hz low-pass noise, `baseline_mode="per_contact"` amplifies false positives relative to `"pooled"` due to low-degree-of-freedom baseline SD estimates. Residual onset-time bias should be reported separately from floor censoring at `onset_earliest_ms`. Empirically, evoked CSD sink depth and multi-unit onset depth do not always coincide across probes.

## References

- Mendoza-Halliday et al. (2024)
- Major et al. (2025)
- Mitzdorf (1985)
- Potworowski et al. (2012)
