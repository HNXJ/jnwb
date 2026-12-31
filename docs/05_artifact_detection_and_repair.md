# Artifact Detection & Repair

Artifact detection and repair in `jnwb`, for multichannel electrophysiology and trial-segmented LFP/TFR data.

---

## 1. Overview & Repair Strategy

High-channel-count probes (e.g. Neuropixels, multi-shank arrays) carry two kinds of artifact:

- **Electrode Pop & Drift**: single bad channels showing near-zero correlation or large amplitude spikes.
- **Chewing / Movement / Optical Transients**: synchronous, high-amplitude excursions spanning many or all channels on specific trials.

`jnwb` handles them in three stages:
- **Multichannel QC (`jnwb.channel_qc`)**: `assess_channel_quality` screens `(C, T)` or `(C, E, T)` LFP across six ordered criteria (non-finite, flatline, rail clipping, bridged pairs, narrowband line noise, and leave-bad-out neighbor correlation / band power outliers), returning `ChannelQualityReport`.
- **Detection (`jnwb.artifact_detection`)**: Statistical identification of bad channels and trials via cross-correlation and amplitude z-scores.
- **Repair & Masking (`jnwb.artifact_repair`, `jnwb.spectral`)**: `repair_lfp_trials` and `repair_band_artifacts` accept `groups=` (preventing cross-condition leakage), `donor_mask=` (preventing cross-validation leakage), and `action='mask'` (writing `NaN` instead of cross-trial medians). Downstream referencing (`common_average_reference`, `common_median_reference`, `bipolar_reference`, `laplacian_reference`, `voltage_curvature_1d`, `current_source_density_1d`) accepts `bad_channel_mask` to exclude bad contacts and mask affected stencils.

The diagram below is where the geometry is preserved: a mask enters the repair step and a tensor
of the same shape leaves it.

```mermaid
graph TD
    Raw[Raw Segmented LFP: N_trials x N_channels x N_times] --> Detect[Cross-Channel Synchrony & Amplitude Z-Score]
    Detect --> Mask[Artifact Boolean Mask]
    Mask --> Repair[Cross-Trial Median Substitution]
    Repair --> Clean[Repaired LFP Tensor + Diagnostics]
```

![Multichannel LFP Artifact Detection and Repair](assets/figures/fig10_artifact_repair.png#only-light)
![Multichannel LFP Artifact Detection and Repair](assets/figures/fig10_artifact_repair.dark.png#only-dark)

Panel A of that figure is the eight channels of one synthetic trial carrying an injected synchronous excursion, with the peak
synchrony z-score the detector reports; panel B overlays `jnwb.repair_lfp_trials` on the same
trial, so what the substitution changed and what it left alone are read off one pair of traces.

---

## 2. Artifact Detection (`jnwb.artifact_detection`)

### Channel Correlation Matrix & Bad Channel Rejection
Computes the inter-channel correlation matrix and identifies disconnected or noisy electrodes via median correlation z-scores:

```python
import jnwb

# data: (n_channels, n_timepoints)
corr = jnwb.channel_correlation_matrix(data)

# Flag channels whose median off-diagonal correlation is a robust z (median/MAD * 1.4826) of at least z_thresh below the other channels' medians
bad_chan_mask, median_corrs, z_scores = jnwb.bad_channels_from_correlation(corr, z_thresh=2.5)  # stricter than default 5.0
```

### Trial Correlation Matrix & Single-Channel Bad Trials

```python
# trials_data: (n_trials, n_timepoints)
trial_corr = jnwb.trial_correlation_matrix(trials_data)

bad_trials, corr_z, amp_z = jnwb.bad_trials_single_channel(
    trials_data,
    corr_z_thresh=5.0,  # Flag a trial whose median correlation to the OTHER trials
                        # is this many robust-z below theirs. It is a z-score, not a
                        # correlation, and there is no template: the comparison is
                        # against the rest of the trials on this channel.
    amp_z_thresh=5.0    # Maximum acceptable peak-amplitude robust-z
)
```

Either condition alone flags a trial. On a single channel that is deliberately
permissive; cross-channel consensus below is what decides exclusion.

### Consensus Bad Trials Across Channels

```python
# bad_flags: (n_channels, n_trials) boolean array
consensus_mask, bad_fractions = jnwb.consensus_bad_trials(
    bad_flags,
    min_frac_channels=0.5  # Flag a trial when at least 50% of channels detected an artifact
)
```

![Synthetic probe: bad channels and trials](assets/figures/fig20_bad_channels_and_trials.png#only-light)
![Synthetic probe: bad channels and trials](assets/figures/fig20_bad_channels_and_trials.dark.png#only-dark)

Synthetic probe: `jnwb.channel_correlation_matrix` and `jnwb.bad_channels_from_correlation` flag channels 4, 13 and 22 at robust z −286 to −285. `jnwb.bad_trials_single_channel` and `jnwb.consensus_bad_trials` flag trials 7 and 23 on all 29 unflagged channels; trial 15 is flagged on one channel only and kept.

---

## 3. Trial Repair (`jnwb.artifact_repair`)

### Synchrony Detection and Median Substitution (`repair_lfp_trials`)
Time-resolved cross-channel synchrony detection on trial-segmented LFP tensors, replacing flagged artifact intervals with the median over all trials passed in, per channel and time sample. Call once per condition:

```python
import jnwb

# segments: (n_trials, n_channels, n_times)
# times_ms: (n_times,) array of relative timestamps
repaired_lfp, frac_flagged, diagnostics = jnwb.repair_lfp_trials(
    segments,
    times_ms=times_ms,
    z_thresh=6.0,                    # Cross-channel synchronous-deviation threshold
    exclude_window_ms=(400.0, 600.0)  # PROTECTED, not analyzed: samples inside this
                                      # window are never flagged for repair. Use it
                                      # for an interval whose large deflection is
                                      # signal -- a reward artifact, say -- that the
                                      # synchrony detector would otherwise substitute
                                      # away. Omit it to evaluate the whole epoch.
)

print(f"Total time-samples flagged and repaired: {frac_flagged * 100:.2f}%")
```

### The Detection Rule, on Its Own (`detect_band_outliers`)

`repair_band_artifacts` pairs a detector with a substitution. `detect_band_outliers` is that
detector alone, for callers who need the rule without the substitution:

```python
# band_trace: (n_trials, n_times), already reduced to one value per (trial, time)
flagged, scale = jnwb.detect_band_outliers(band_trace, z_thresh=6.0, sided="upper")
```

`trend` is the median over trials (the shared evoked shape), `resid = value - trend`, and
`scale` is `median(|resid|)` **pooled** over all `(trial, time)`: one global scale, not one per
time bin. A per-bin MAD is itself inflated during the evoked response, and would mask a real
outlier exactly where one matters most. A returned `scale` of `0.0` means the trend was matched
to round-off (relative to the data, so the rule does not depend on power units) and nothing was flagged.

!!! warning "`sided="both"` is not the conservative choice"
    The default `"upper"` flags power *increases* only. `"both"` also flags decreases, so when
    the response under study **is** a power decrease, a two-sided detector flags that effect as
    artifact and substitutes it away. Choose `"both"` only when artifacts in your data go in
    both directions.

    A downstream reimplementation of this rule silently used a two-sided test while its own
    docstring claimed parity with the one-sided library version. The detector is exposed so the
    tail is an argument a caller states, rather than a detail buried in a copy that can drift.

`jnwb.DETECTION_TAILS` is the pair of accepted values, `("upper", "both")`, exported so a
caller can validate a configured tail before the call rather than after it:

```python
if tail not in jnwb.DETECTION_TAILS:
    raise ValueError(f"tail must be one of {list(jnwb.DETECTION_TAILS)}")
flagged, scale = jnwb.detect_band_outliers(band_trace, z_thresh=6.0, sided=tail)
```

`detect_band_outliers` raises `ValueError` naming the same list for anything else. There is
no `"lower"`: a detector that flags only power decreases has no artifact rationale, and
adding one would invite the mistake the warning above describes.

**Prefer calling over retyping.** A numerical rule that is easier to retype than to reuse will
be retyped, and the copy will diverge from its docstring without anyone noticing. The rule
therefore has exactly one implementation, and the function accepts channel-averaged input
(see below) rather than forcing a fork on anyone whose array is shaped differently.

### Time-Frequency Repair (`repair_band_artifacts`)
Extends artifact repair into the time-frequency domain across canonical frequency bands:

```python
# power: (n_trials, n_channels, n_freqs, n_times)
# freqs: (n_freqs,) exact frequency coordinates
repaired_power, frac_by_band = jnwb.repair_band_artifacts(
    power,
    freqs_hz=freqs,
    z_thresh=5.0
)
```

Channel-averaged power is accepted directly. Pass `(n_trials, n_freqs, n_times)` and the same
reduced shape comes back:

```python
repaired_avg, frac_by_band = jnwb.repair_band_artifacts(power.mean(axis=1), freqs_hz=freqs)
```

Both forms agree by construction: detection runs on the channel-averaged trace either way, so
the 3-D path is the 4-D path with a length-1 channel axis, not a second implementation. Pass
`sided="both"` only after reading the warning above. Pass `transform="log10"` to score multiplicative or heteroscedastic power in log-space while still substituting or masking the original linear power.

For continuous recordings `(n_channels, n_samples)`, `jnwb.notch_harmonics` sequentially attenuates line-noise harmonics while masking bad channels, `jnwb.detect_continuous_artifacts` flags cross-channel transients (optionally on first temporal differences via `use_derivative=True`), and `jnwb.artifact_repair.interpolate_intervals` merges overlapping intervals and repairs or NaN-masks along `axis=0` or `axis=-1`. For spontaneous or induced trials, `jnwb.bad_trials_single_channel(..., mode="amplitude_rms", demean=True)` avoids phase-locked correlation false rejections.

---

## 4. API Reference Summary

| Function | Primary Input | Returns | Purpose |
|----------|---------------|---------|---------|
| `channel_correlation_matrix` | $(C \times T)$ | $(C \times C)$ | Inter-channel correlation |
| `bad_channels_from_correlation` | $(C \times C)$ | `(bad_mask, median_corr, z_scores)` | Outlier channel detection |
| `detect_continuous_artifacts` | $(C \times T)$ | `dict` (`sample_mask`, `intervals`, ...) | Continuous transient detection |
| `trial_correlation_matrix` | $(N \times T)$ | $(N \times N)$ | Inter-trial waveform correlation |
| `bad_trials_single_channel` | $(N \times T)$ | `(bad_mask, corr_z, amp_z)` | Per-channel bad trial detection |
| `consensus_bad_trials` | $(C \times N)$ | `(consensus_mask, frac_channels)` | Multi-channel consensus voting |
| `notch_harmonics` | $(C \times T)$ | $(C \times T)$ | Harmonic line-noise notch filter |
| `repair_lfp_trials` | $(N \times C \times T)$ | `(repaired_lfp, frac_flagged, diag)` | Median substitution on raw LFP |
| `repair_band_artifacts` | $(N \times C \times F \times T)$ | `(repaired_power, frac_by_band)` | Median substitution on TFR |
