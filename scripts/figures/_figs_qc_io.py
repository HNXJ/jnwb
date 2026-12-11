"""Documentation figure builders: QC, NWB I/O, table, and visualization figures."""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

import figure_style as style
import jnwb
from figure_context import FigureContext, resolve_context
from jnwb.testing.nwb_fixtures import (
    CODE_LABEL_A,
    CODE_LABEL_B,
    TASK_TABLE,
    canonical_co_resident_options,
    write_synth_nwb,
)



#: fig10's detection threshold and contaminated trial.
Z_THRESH = 5.0
HIT_TRIAL = 5
#: Length of fig10's amplitude scale bar.
SCALE_AU = 30.0


def fig10_artifact_repair(ctx: FigureContext | None = None):
    """Figure 10: Multichannel trial-segmented LFP artifact detection and repair."""
    ctx = resolve_context(ctx)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 6.2), dpi=style.DPI)

    rng = ctx.rng                   (88)
    n_trials, n_ch, n_t = 30, 8, 500
    t = np.arange(n_t)
    seg = rng.normal(0, 1.0, (n_trials, n_ch, n_t))
    seg += 1.8 * np.sin(2 * np.pi * 12.0 * t / 1000.0)

    # Inject massive synchronous transient
    seg[HIT_TRIAL, :, 180:240] += 35.0

    repaired, frac, diag = ctx.jnwb.repair_lfp_trials(seg, times_ms=t, z_thresh=Z_THRESH)
    raw = seg[HIT_TRIAL, 0]
    # Both legends sit below their axes, so the traces keep the full height.
    y_lo, y_hi = float(raw.min()), float(raw.max())
    y_lim = (y_lo - 2.0, y_hi + 0.08 * (y_hi - y_lo))
    y_ticks = np.arange(0.0, y_hi, 10.0)

    # Panel A: every channel of the contaminated trial, stacked, so the artifact reads as
    # synchronous across channels, which is what the detector scores. Channel 0 is on top, as
    # in the addressing figure; each trace keeps its polarity (positive up).
    spacing = 1.2 * (y_hi - y_lo)
    offsets = -np.arange(n_ch) * spacing
    for ch in range(n_ch):
        ax1.plot(t, seg[HIT_TRIAL, ch] + offsets[ch], color=style.VARIABLE["observed"],
                 lw=style.LW_THIN,
                 label="Raw (contaminated), one trace per channel" if ch == 0 else None)
    ax1.set_xlabel("Time (ms)")
    ax1.set_ylabel("Channel index")
    ax1.set_yticks(offsets, [str(ch) for ch in range(n_ch)])
    # Amplitude scale: one bar of SCALE_AU rising from the last channel's baseline
    x_bar = t[-1] + 25
    ax1.plot([x_bar, x_bar], [offsets[-1], offsets[-1] + SCALE_AU], color=ctx.c_dark, lw=style.LW)
    ax1.annotate(f"{SCALE_AU:.0f} a.u.", xy=(x_bar, offsets[-1] + SCALE_AU / 2), xytext=(4, 0),
                 textcoords="offset points", va="center", fontsize=style.SMALL, color=ctx.c_dark)
    ax1.set_xlim(-10, t[-1] + 110)
    ax1.set_xticks(np.arange(0, t[-1] + 1, 100))
    style.panel_title(ax1, "A", f"Injected synchronous artifact\n(trial {HIT_TRIAL}, "
                                f"peak z = {diag['synchrony_z_max']:.0f})")
    ax1.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2))

    # Panel B: the same channel before and after repair
    ax2.plot(t, raw, color=style.VARIABLE["observed"], lw=style.LW_THIN,
             label="Raw (contaminated), channel 0")
    ax2.plot(t, repaired[HIT_TRIAL, 0], color=style.SERIES[0], lw=style.LW_THIN,
             label="Repaired (median substitution)")
    # The shaded samples are the detector's output: every sample the repair changed on any channel.
    replaced = np.any(repaired[HIT_TRIAL] != seg[HIT_TRIAL], axis=0)
    ax2.fill_between(t, y_lo, y_hi, where=replaced, step="mid", color=ctx.c_highlight,
                     alpha=0.4, lw=0, label=f"Samples replaced (z_thresh = {Z_THRESH:.1f})")
    ax2.set_ylim(*y_lim)
    ax2.set_yticks(y_ticks)
    ax2.set_xlabel("Time (ms)")
    ax2.set_ylabel("LFP (a.u.)")
    style.panel_title(ax2, "B", "Repaired signal overlay\n(jnwb.repair_lfp_trials)")
    ax2.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=1)

    fig.tight_layout()
    ctx.sample(n_trials, "trials")
    ctx.save(fig, "fig10_artifact_repair.png")
    plt.close(fig)


#: fig20's probe: channels, the planted bad channels, the samples of the continuous recording, the
#: width of its common-mode smoothing, and the independent noise each good channel adds to it.
FIG20_SEED = 20
FIG20_N_CH = 32
FIG20_BAD_CHANNELS = (4, 13, 22)
FIG20_N_SAMPLES = 6000
FIG20_SMOOTH = 20
FIG20_CH_NOISE = 0.6
FIG20_Z_THRESH = 5.0
#: The one labelled tick below the threshold on fig20's z axis, which is logarithmic there.
FIG20_Z_TICK = 100.0
#: fig20's trials: count, samples, the evoked deflection, the noise, and the transient artifact with
#: the trials that carry it on every channel (consensus) and on one channel (single).
FIG20_N_TRIALS = 40
FIG20_N_TIMES = 200
FIG20_EVOKED_AT = 100
FIG20_EVOKED_SD = 25.0
FIG20_NOISE = 0.5
FIG20_ARTIFACT_AT = 150
FIG20_ARTIFACT_SD = 6.0
FIG20_ARTIFACT_AMP = 12.0
FIG20_CONSENSUS_TRIALS = (7, 23)
FIG20_SINGLE_ARTIFACT = (15, 10)
FIG20_MIN_FRAC = 0.5


def _fig20_probe(ctx: FigureContext):
    """Continuous (channels, samples) data and (channels, trials, samples) trials. Good channels share a
    common mode; the planted bad channels carry independent noise only."""
    rng = ctx.rng                   (FIG20_SEED)
    common = np.convolve(rng.standard_normal(FIG20_N_SAMPLES), np.ones(FIG20_SMOOTH) / FIG20_SMOOTH,
                         mode="same")
    common = (common - common.mean()) / common.std()
    continuous = common[None, :] + FIG20_CH_NOISE * rng.standard_normal((FIG20_N_CH, FIG20_N_SAMPLES))
    bad = list(FIG20_BAD_CHANNELS)
    continuous[bad] = rng.standard_normal((len(bad), FIG20_N_SAMPLES))
    t = np.arange(FIG20_N_TIMES)
    evoked = np.exp(-0.5 * ((t - FIG20_EVOKED_AT) / FIG20_EVOKED_SD) ** 2)
    trials = evoked + FIG20_NOISE * rng.standard_normal((FIG20_N_CH, FIG20_N_TRIALS, FIG20_N_TIMES))
    transient = FIG20_ARTIFACT_AMP * np.exp(-0.5 * ((t - FIG20_ARTIFACT_AT) / FIG20_ARTIFACT_SD) ** 2)
    for trial in FIG20_CONSENSUS_TRIALS:
        trials[:, trial, :] += transient
    trial, channel = FIG20_SINGLE_ARTIFACT
    trials[channel, trial, :] += transient
    return continuous, trials


def fig20_bad_channels_and_trials(ctx: FigureContext | None = None):
    """Figure 20: Channel correlation and consensus bad trials of a synthetic probe with planted bad channels and artifacts."""
    ctx = resolve_context(ctx)
    fig = plt.figure(figsize=(style.NARROW_WIDTH, 10.4), dpi=style.DPI)
    grid = fig.add_gridspec(4, 1)
    ax_a, ax_b = fig.add_subplot(grid[0, 0]), fig.add_subplot(grid[1, 0])
    ax_c, ax_d = fig.add_subplot(grid[2, 0]), fig.add_subplot(grid[3, 0])

    continuous, trials = _fig20_probe(ctx)
    corr = ctx.jnwb.channel_correlation_matrix(continuous)
    bad, summary, z = ctx.jnwb.bad_channels_from_correlation(corr, z_thresh=FIG20_Z_THRESH)
    flagged = np.flatnonzero(bad)
    assert flagged.tolist() == list(FIG20_BAD_CHANNELS), flagged.tolist()
    good = np.flatnonzero(~bad)
    per_channel = np.stack([ctx.jnwb.bad_trials_single_channel(trials[c])[0] for c in good])
    consensus, fraction = ctx.jnwb.consensus_bad_trials(per_channel, min_frac_channels=FIG20_MIN_FRAC)
    assert np.flatnonzero(consensus).tolist() == list(FIG20_CONSENSUS_TRIALS), np.flatnonzero(consensus).tolist()
    trial, channel = FIG20_SINGLE_ARTIFACT
    assert per_channel[good.tolist().index(channel), trial], "the single-channel artifact is not flagged"

    channels = np.arange(FIG20_N_CH)
    image = ax_a.imshow(corr, cmap="magma", vmin=float(corr.min()), vmax=float(corr.max()),
                        interpolation="nearest")
    for index in flagged:
        ax_a.axhline(index, color=style.SERIES[1], ls="--", lw=style.LW_THIN)
        ax_a.axvline(index, color=style.SERIES[1], ls="--", lw=style.LW_THIN)
    ax_a.set_xticks(channels[::8])
    ax_a.set_yticks(channels[::8])
    ax_a.set_xlabel("Channel index")
    ax_a.set_ylabel("Channel index")
    fig.colorbar(image, ax=ax_a).set_label("Pearson r (dimensionless)")
    ax_a.legend(handles=[Line2D([], [], color=style.SERIES[1], ls="--", lw=style.LW_THIN,
                                label=f"flagged channel, {len(flagged)} of {FIG20_N_CH}")],
                frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2))
    style.panel_title(ax_a, "A", "Channel correlation\n(jnwb.channel_correlation_matrix)")

    kept = ~bad
    ax_b.bar(channels[kept], z[kept], color=style.NEUTRAL, width=0.7)
    ax_b.bar(channels[bad], z[bad], color=style.SERIES[3], edgecolor=ctx.c_dark, hatch="//", lw=style.EDGE,
             width=0.7)
    ax_b.axhline(-FIG20_Z_THRESH, color=ctx.c_dark, ls="--", lw=style.LW_THIN)
    # Linear within the threshold and logarithmic beyond it: the bad channels' z sits near -280.
    ax_b.set_yscale("symlog", linthresh=FIG20_Z_THRESH)
    z_ticks = [-FIG20_Z_TICK, -FIG20_Z_THRESH, 0.0, FIG20_Z_THRESH]
    ax_b.set_yticks(z_ticks)
    # The symlog formatter labels decades only, so the threshold tick is labelled here.
    ax_b.set_yticklabels([style.num(tick, ".0f") for tick in z_ticks])
    ax_b.set_xticks(channels[::8])
    ax_b.set_xlabel("Channel index")
    ax_b.set_ylabel("Robust z (dimensionless)")
    ax_b.legend(handles=[
        Patch(facecolor=style.NEUTRAL, label="kept"),
        Patch(facecolor=style.SERIES[3], edgecolor=ctx.c_dark, hatch="//",
              label=f"flagged, z below {style.num(-FIG20_Z_THRESH, '.1f')}"),
    ], frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2)
    style.panel_title(ax_b, "B", "Each channel's median correlation\n(jnwb.bad_channels_from_correlation)")

    image_c = ax_c.imshow(per_channel.astype(float), cmap="cividis", vmin=0.0, vmax=1.0, aspect="auto",
                          interpolation="nearest")
    cbar = fig.colorbar(image_c, ax=ax_c)
    cbar.set_ticks([0.0, 1.0])
    cbar.set_ticklabels(["kept", "flagged"])
    ax_c.set_yticks(np.arange(0, len(good), 4))
    ax_c.set_yticklabels(good[::4])
    ax_c.set_xticks(np.arange(0, FIG20_N_TRIALS, 8))
    ax_c.set_xlabel("Trial index")
    ax_c.set_ylabel("Channel index (good channels)")
    style.panel_title(ax_c, "C", "Single-channel trial flags on good channels\n(jnwb.bad_trials_single_channel)")

    trial_index = np.arange(FIG20_N_TRIALS)
    ax_d.bar(trial_index[~consensus], fraction[~consensus], color=style.NEUTRAL, width=0.7)
    ax_d.bar(trial_index[consensus], fraction[consensus], color=style.SERIES[3], edgecolor=ctx.c_dark,
             hatch="//", lw=style.EDGE, width=0.7)
    ax_d.axhline(FIG20_MIN_FRAC, color=ctx.c_dark, ls="--", lw=style.LW_THIN)
    ax_d.set_ylim(0.0, 1.0)
    ax_d.set_xticks(np.arange(0, FIG20_N_TRIALS, 8))
    ax_d.set_xlabel("Trial index")
    ax_d.set_ylabel("Fraction of good channels flagged")
    ax_d.legend(handles=[
        Patch(facecolor=style.NEUTRAL, label="not consensus"),
        Patch(facecolor=style.SERIES[3], edgecolor=ctx.c_dark, hatch="//",
              label=f"consensus bad, {len(FIG20_CONSENSUS_TRIALS)} trials, fraction at least "
                    f"{style.num(FIG20_MIN_FRAC, '.2f')}"),
    ], frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=1)
    style.panel_title(ax_d, "D", "Consensus bad trials across good channels\n(jnwb.consensus_bad_trials)")

    fig.tight_layout()
    ctx.sample(FIG20_N_TRIALS, "trials")
    ctx.save(fig, "fig20_bad_channels_and_trials.png")
    plt.close(fig)


#: The fixture's interval table that holds the photodiode changes, by the name it is written under.
FIG31_CHANGE_TABLE = "photodiode_1_detected_changes"


def fig31_table_alignment(ctx: FigureContext | None = None):
    """Figure 31: Synthetic. One unit of the synthetic NWB fixture aligned to its task table (A) and
    to its photodiode table (B). The unit fires 10 ms after each task onset, so only the task table
    shows a response, and the mean rate on the photodiode table is zero."""
    ctx = resolve_context(ctx)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "synthetic_recording.nwb"
        ctx.record_seed(42)
        write_synth_nwb(path, canonical_co_resident_options(seed=42))
        spikes = ctx.jnwb.unit_spike_times(path, unit_index=0)
        psths = []
        for table in (TASK_TABLE, FIG31_CHANGE_TABLE):
            onsets = ctx.jnwb.event_onsets(path, table=table, code_column=None)
            t_ms, rate, sem = ctx.jnwb.raster_psth(spikes, onsets, win_ms=(-100.0, 300.0), bin_ms=10.0)
            psths.append((table, onsets.size, t_ms, rate, sem))
    top = max(float(np.max(rate + sem)) for _, _, _, rate, sem in psths)
    assert psths[0][3].max() > 0.0, "fig31 must show a response on the task table"

    fig, (ax_a, ax_b) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 5.6), dpi=style.DPI, sharey=True)
    for ax, letter, (table, n_onsets, t_ms, rate, sem) in zip((ax_a, ax_b), "AB", psths):
        ax.fill_between(t_ms, rate - sem, rate + sem, color=style.VARIABLE["observed"], alpha=0.35, lw=0)
        ax.plot(t_ms, rate, color=style.VARIABLE["observed"], lw=style.LW,
                label=f"Mean rate {style.num(float(np.mean(rate)), '.2f')} Hz")
        ax.axvline(0.0, color=style.NEUTRAL, ls=":", lw=style.LW_THIN)
        ax.set_ylim(0.0, top * 1.3 if top > 0 else 1.0)
        ax.set_xlabel("Time from onset (ms)")
        ax.legend(frameon=False, loc="upper right")
        style.panel_title(ax, letter, f"Aligned to {table}\n({n_onsets} onsets)")
        ax.set_ylabel("Firing rate (Hz)")

    fig.tight_layout()
    ctx.sample(psths[0][1], "onsets")
    ctx.save(fig, "fig31_table_alignment.png")
    plt.close(fig)


def fig32_interval_tables(ctx: FigureContext | None = None):
    """Figure 32: Synthetic. Every interval table of the synthetic NWB fixture, as jnwb.inspect lists
    them, with the onsets of each table in seconds (A) and the spacing between them (B)."""
    ctx = resolve_context(ctx)
    fig, (ax_a, ax_b) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 5.6), dpi=style.DPI,
                                     gridspec_kw={"height_ratios": [1.5, 1]})
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "synthetic_recording.nwb"
        ctx.record_seed(42)
        write_synth_nwb(path, canonical_co_resident_options(seed=42))
        names = [t["name"] for t in ctx.jnwb.inspect(path)["interval_tables"]]
        assert len(names) == 5, f"fig32 must list all five interval tables, found {names}"
        for row, name in enumerate(names):
            onsets = ctx.jnwb.event_onsets(path, table=name, code_column=None)
            spacing = np.diff(onsets)
            ax_a.scatter(onsets, np.full(onsets.size, row), s=16, color=style.SERIES[0], zorder=3)
            ax_b.scatter(spacing, np.full(spacing.size, row), s=16, color=style.SERIES[2], zorder=3)
    for ax in (ax_a, ax_b):
        ax.set_yticks(range(len(names)))
        ax.set_ylim(-0.6, len(names) - 0.4)
    ax_a.set_yticklabels(names)
    ax_b.set_yticklabels(names)
    ax_a.set_xlabel("Onset time in the session (s)")
    ax_b.set_xlabel("Spacing between onsets (s)")
    style.panel_title(ax_a, "A", "Interval tables\n(jnwb.inspect,\njnwb.event_onsets)")
    style.panel_title(ax_b, "B", "Onset spacing\n(jnwb.event_onsets)")

    fig.tight_layout()
    ctx.sample(len(names), "interval tables")
    ctx.save(fig, "fig32_interval_tables.png")
    plt.close(fig)


#: amplitude 0.3 that rises to 1.0 for the 0.3 s after each condition A onset, and a unit that fires
#: 4 Hz with an extra 12 Hz in those same bursts after condition A onsets.
FIG34_SEED = 8
FIG34_FS = 1000.0
FIG34_RHYTHM_HZ = 20.0
FIG34_BURST_S = 0.3
FIG34_N_TRIALS = 40
FIG34_SPACING_S = 1.5


def fig34_end_to_end_synthetic(ctx: FigureContext | None = None):
    """Figure 34: Synthetic, not the tutorial's fixture. The PSTH of one unit by condition (A), and the
    beta power of condition A trials before and after onset (B), from the calls of the end-to-end
    pipeline on a planted beta increase."""
    ctx = resolve_context(ctx)
    rng = ctx.rng                   (FIG34_SEED)
    onsets = 2.0 + FIG34_SPACING_S * np.arange(FIG34_N_TRIALS)
    is_a = np.arange(FIG34_N_TRIALS) % 2 == 0
    onsets_a, onsets_b = onsets[is_a], onsets[~is_a]
    n = int(np.ceil((onsets[-1] + 1.0) * FIG34_FS))
    t = np.arange(n) / FIG34_FS
    amplitude = np.full(n, 0.3)
    for onset in onsets_a:
        amplitude[int(round(onset * FIG34_FS)):int(round((onset + FIG34_BURST_S) * FIG34_FS))] = 1.0
    lfp = amplitude * np.sin(2.0 * np.pi * FIG34_RHYTHM_HZ * t) + 0.5 * rng.standard_normal(n)
    background = rng.uniform(0.0, n / FIG34_FS, rng.poisson(4.0 * n / FIG34_FS))
    bursts = np.concatenate([rng.uniform(onset, onset + FIG34_BURST_S, rng.poisson(12.0 * FIG34_BURST_S))
                             for onset in onsets_a])
    spikes = np.sort(np.concatenate([background, bursts]))

    # A: the PSTH of each condition, with the calls the pipeline uses
    t_ms, rate_a, sem_a = ctx.jnwb.raster_psth(spikes, onsets_a, win_ms=(-100.0, 300.0), bin_ms=10.0)
    _, rate_b, sem_b = ctx.jnwb.raster_psth(spikes, onsets_b, win_ms=(-100.0, 300.0), bin_ms=10.0)

    # B: the beta power before and after each condition A onset, and its baseline-normalized response
    beta = ctx.jnwb.CANONICAL_BANDS["beta"]
    post_epochs, _ = ctx.jnwb.epoch_continuous(lfp, onsets_a, win_s=(0.0, FIG34_BURST_S), fs=FIG34_FS)
    base_epochs, _ = ctx.jnwb.epoch_continuous(lfp, onsets_a, win_s=(-0.2, -0.05), fs=FIG34_FS)
    post = np.array([ctx.jnwb.band_power(ep, fs=FIG34_FS, freq_range_hz=beta, normalize=False) for ep in post_epochs])
    base = np.array([ctx.jnwb.band_power(ep, fs=FIG34_FS, freq_range_hz=beta, normalize=False) for ep in base_epochs])
    db = float(ctx.jnwb.aggregate_to_db(post, base, how="mean_of_ratios", aggregate_over=0))
    assert db > 0.0, "fig34 must hold the planted beta increase above baseline"

    fig, (ax_a, ax_b) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 5.6), dpi=style.DPI,
                                     gridspec_kw={"height_ratios": [1.3, 1]})
    for rate, sem, colour, label in ((rate_a, sem_a, style.SERIES[0], "Condition A"),
                                     (rate_b, sem_b, style.SERIES[1], "Condition B")):
        ax_a.fill_between(t_ms, rate - sem, rate + sem, color=colour, alpha=0.3, lw=0)
        ax_a.plot(t_ms, rate, color=colour, lw=style.LW, label=label)
    ax_a.axvline(0.0, color=style.NEUTRAL, ls=":", lw=style.LW_THIN)
    ax_a.set_xlabel("Time from onset (ms)")
    ax_a.set_ylabel("Firing rate (Hz)")
    style.panel_title(ax_a, "A", "PSTH by condition\n(jnwb.raster_psth)")
    ax_a.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=2)

    for i in range(post.size):
        ax_b.plot([0, 1], [base[i], post[i]], color=ctx.c_light_gray, lw=style.LW_THIN, zorder=1)
    ax_b.scatter(np.zeros(base.size), base, s=20, color=ctx.c_dark, zorder=3)
    ax_b.scatter(np.ones(post.size), post, s=20, color=ctx.c_dark, zorder=3)
    ax_b.set_xticks([0, 1])
    ax_b.set_xticklabels(["Baseline", "0 to 0.3 s"])
    ax_b.set_xlim(-0.3, 1.3)
    ax_b.set_ylim(0.0, float(max(base.max(), post.max())) * 1.15)
    ax_b.set_ylabel("Beta band power (a.u.)")
    style.panel_title(ax_b, "B", "Beta power, condition A\n(jnwb.band_power)")
    ax_b.plot([], [], " ", label=f"Response {style.num(db, '.1f')} dB (jnwb.aggregate_to_db)")
    ax_b.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2))

    fig.tight_layout()
    ctx.sample(FIG34_N_TRIALS, "trials")
    ctx.save(fig, "fig34_end_to_end_synthetic.png")
    plt.close(fig)


#: fig35's recording: nine made-up units on three probes. The first probe's rows hold 4, 3 and 5


#: samples, the second probe's 2, 4 and 3, the third's 5, 2 and 4.
FIG35_ROW_SIZES = (4, 3, 5, 2, 4, 3, 5, 2, 4)
FIG35_PROBE_STARTS = (0, 3, 6)


def _defect_index(sizes, starts):
    """The index the defect writes: the first row of each probe after the first ends at the first
    element of the index plus its own length, and the rows after it carry on from there."""
    index = np.zeros(len(sizes), dtype=np.int64)
    for i, size in enumerate(sizes):
        if i == 0:
            index[i] = size
        elif i in starts[1:]:
            index[i] = index[0] + size
        else:
            index[i] = index[i - 1] + size
    return index


def _write_defect_units(path, sizes, defect, ctx: FigureContext):
    """Write a units table of synthetic spike trains, one row per unit, then overwrite its
    spike_times index with the defect's values. pynwb writes the correct running total first."""
    from datetime import datetime

    import h5py
    from dateutil.tz import tzlocal
    from pynwb import NWBFile, NWBHDF5IO

    nwb = NWBFile(session_description="synthetic offset-defect fixture", identifier="fig35",
                  session_start_time=datetime(2026, 1, 1, tzinfo=tzlocal()))
    rng = ctx.rng                   (0)
    for n in sizes:
        nwb.add_unit(spike_times=np.sort(rng.uniform(0.0, 10.0, int(n))))
    with NWBHDF5IO(str(path), "w") as io:
        io.write(nwb)
    with h5py.File(path, "r+") as f:
        index = f["units"]["spike_times_index"]
        index[...] = defect.astype(index.dtype)


def fig35_ragged_index_defect(ctx: FigureContext | None = None):
    """Figure 35: Synthetic. Nine made-up units on three probes, written to a file with the offset
    defect and checked by jnwb.check_ragged_indices: the index entries the defect leaves, against the
    corrected running total the check returns (A), and the span of flat data each row reads under each
    (B), with the correct span outlined."""
    ctx = resolve_context(ctx)
    sizes = np.asarray(FIG35_ROW_SIZES)
    defect = _defect_index(sizes, FIG35_PROBE_STARTS)
    assert np.any(np.diff(defect) < 0), "fig35 must show the decrease the defect causes"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "defect_recording.nwb"
        _write_defect_units(path, sizes, defect, ctx)
        report = ctx.jnwb.check_ragged_indices(path, probe_starts=list(FIG35_PROBE_STARTS))
    check = next(c for c in report.columns if c.column == "spike_times")
    assert check.offset_bug == "detected" and check.corrected_index is not None, \
        "fig35 must be detected as the offset defect"
    correct = np.asarray(check.corrected_index)
    assert np.array_equal(correct, np.cumsum(sizes)), "fig35 corrected index must be the running total"
    rows = np.arange(sizes.size)
    probe_of_row = np.searchsorted(FIG35_PROBE_STARTS, rows, side="right") - 1
    fig, (ax_a, ax_b) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 5.6), dpi=style.DPI,
                                     gridspec_kw={"height_ratios": [1, 1.2]})

    ax_a.plot(rows, correct, color=ctx.c_light_gray, lw=style.LW, marker="o", ms=4, label="Running total")
    ax_a.plot(rows, defect, color=style.SERIES[3], lw=style.LW_THIN, marker="o", ms=4, label="Defect")
    for start in FIG35_PROBE_STARTS[1:]:
        ax_a.axvline(start - 0.5, color=style.NEUTRAL, ls=":", lw=style.LW_THIN)
    ax_a.set_xlabel("Row (unit)")
    ax_a.set_ylabel("Index entry (exclusive end)")
    style.panel_title(ax_a, "A", "Index entries by row\n(correct and defective)")
    ax_a.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.25), ncol=2, fontsize=style.SMALL)

    read_start = np.concatenate(([0], defect[:-1]))
    read_end = np.maximum(defect, read_start)  # an end before its start reads nothing
    correct_start = np.concatenate(([0], correct[:-1]))
    for r in rows:
        ax_b.barh(r, correct[r] - correct_start[r], left=correct_start[r], height=0.7,
                  facecolor="none", edgecolor=ctx.c_light_gray, lw=style.LW_THIN, zorder=2)
        if read_end[r] > read_start[r]:
            ax_b.barh(r, read_end[r] - read_start[r], left=read_start[r], height=0.36,
                      color=style.SERIES[probe_of_row[r]], zorder=3)
        else:
            ax_b.plot(read_start[r], r, marker="x", color=style.SERIES[3], ms=6, mew=1.5, zorder=4)
    ax_b.invert_yaxis()
    ax_b.set_yticks(rows)
    ax_b.set_xlabel("Position in the flat data (element)")
    ax_b.set_ylabel("Row (unit)")
    style.panel_title(ax_b, "B", "Data each row reads\n(defective and correct spans)")
    ax_b.legend(handles=[
        Patch(facecolor="none", edgecolor=ctx.c_light_gray, label="Correct span"),
        Line2D([], [], color=style.SERIES[3], marker="x", ls="", label="Reads nothing"),
    ], frameon=False, loc="upper right", fontsize=style.SMALL)

    fig.tight_layout()
    ctx.sample(sizes.size, "rows")
    ctx.save(fig, "fig35_ragged_index_defect.png")
    plt.close(fig)


#: fig36's recording: twelve made-up units, six with a narrow trough and six with a broad one, each


#: fig37's fixture: one written copy recast from float64 to float32 on a single dataset.
FIG37_CAST_PATH = "acquisition/raw/data"


def _write_verify_nwb(path):
    """A minimal writable NWB file for the verify figure: one series and one unit."""
    from datetime import datetime, timezone

    from pynwb import NWBFile, NWBHDF5IO
    from pynwb.ecephys import ElectricalSeries

    nwb = NWBFile(session_description="synthetic verify fixture", identifier="fig37",
                  session_start_time=datetime(2026, 1, 1, tzinfo=timezone.utc))
    dev = nwb.create_device(name="probe_dev", description="d", manufacturer="m")
    grp = nwb.create_electrode_group(name="probeA", description="g", location="V1",
                                     device=dev)
    for i in range(4):
        nwb.add_electrode(x=0.0, y=float(i), z=0.0, imp=1.0, location="V1",
                          filtering="none", group=grp, group_name="probeA")
    region = nwb.create_electrode_table_region(region=[0, 1, 2, 3], description="all")
    nwb.add_acquisition(ElectricalSeries(
        name="raw", data=np.arange(80, dtype="f8").reshape(20, 4),
        electrodes=region, rate=1000.0, conversion=1.0, starting_time=0.0))
    nwb.add_unit(spike_times=np.array([0.1, 0.4, 0.9]))
    with NWBHDF5IO(str(path), "w") as io:
        io.write(nwb)


def fig37_verify_written_nwb(ctx: FigureContext | None = None):
    """Figure 37: Synthetic. A written copy re-read by jnwb.verify_nwb: the four standalone
    checks on the copy (A), and the comparison of the recast copy against its source, the
    byte-identical datasets beside the one declared cast (B)."""
    ctx = resolve_context(ctx)
    import h5py

    from jnwb.nwb_write import AppliedOperation, MutationReport
    from jnwb.ontology import Lineage, Provenance

    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "src.nwb"
        dst = Path(tmp) / "dst.nwb"
        _write_verify_nwb(src)
        shutil.copy(src, dst)
        standalone = ctx.jnwb.verify_nwb(dst)
        with h5py.File(dst, "r+") as handle:
            data = handle[FIG37_CAST_PATH]
            attrs = {k: data.attrs[k] for k in data.attrs}
            values = data[:].astype("f4")
            del handle[FIG37_CAST_PATH]
            recast = handle.create_dataset(FIG37_CAST_PATH, data=values)
            for k, v in attrs.items():
                recast.attrs[k] = v
        report = MutationReport(
            category="copy or transform", src=str(src), dst=str(dst),
            src_sha256=None, dst_sha256=None,
            applied=(AppliedOperation(name="cast", changed=(FIG37_CAST_PATH,)),),
            checks=(), issues=(), waived=(),
            provenance=Provenance(software_version=ctx.jnwb.__version__, backend="numpy"),
            lineage=Lineage(source_type="NWBFile", source_id="hand-built",
                            operation="copy or transform"),
            ok=True)
        against = ctx.jnwb.verify_nwb(dst, against=src, report=report)
    assert [c.name for c in standalone.checks] == [
        "pynwb read", "pynwb schema validation",
        "soft and external links resolve", "object references resolve"], \
        "fig37 plots the four standalone checks"
    assert standalone.ok and all(c.ok for c in standalone.checks), \
        "fig37 needs a copy that passes on its own"
    assert against.ok, "fig37 needs a recast the declared cast explains"
    cast = [c for c in against.checks if "cast of the source" in c.name]
    # pynwb embeds its schema under /specifications, and the release decides how many of those
    # datasets exist, so the count is of the datasets the fixture wrote.
    identical = [c for c in against.checks
                 if "matches the source as declared" in c.name and c.ok
                 and not c.name.startswith("/specifications/")]
    assert len(cast) == 1 and identical, \
        "fig37 needs one declared cast beside byte-identical datasets"
    passed = [int(c.ok) for c in standalone.checks]
    counts = [len(identical), len(cast)]

    fig, (ax_a, ax_b) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 5.6), dpi=style.DPI)
    ax_a.bar(np.arange(len(passed)), passed,
             color=[style.SERIES[0] if p else style.SERIES[3] for p in passed], zorder=3)
    ax_a.set_xticks(np.arange(len(passed)), ["Read", "Schema", "Links", "References"])
    ax_a.set_ylim(0, 1.2)
    ax_a.set_xlabel("Check (standalone run)")
    ax_a.set_ylabel("Result (pass = 1)")
    style.panel_title(ax_a, "A", "Standalone checks\n(jnwb.verify_nwb)")
    ax_a.legend(handles=[
        Patch(facecolor=style.SERIES[0], label="Pass"),
        Patch(facecolor=style.SERIES[3], label="Fail"),
    ], frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.25), ncol=2,
        fontsize=style.SMALL)

    ax_b.bar(["Identical", "Cast"], counts,
             color=[style.SERIES[0], style.SERIES[1]], zorder=3)
    ax_b.set_xlabel("Comparison outcome")
    ax_b.set_ylabel("Datasets (count)")
    style.panel_title(ax_b, "B", "Against the source\n(jnwb.verify_nwb)")

    fig.tight_layout()
    ctx.sample(len(passed), "checks")
    ctx.save(fig, "fig37_verify_written_nwb.png")
    plt.close(fig)


#: The plotting page's sorted-heatmap example, reproduced exactly: seeded normal draws, 40 units by
#: 70 time bins, sorted by the bin of each unit's peak.
VIS_BASENAME = "sorted_heatmap"


def write_vis_example(out_dir: Path) -> Path:
    """Export the plotting page's sorted-heatmap example with jnwb.vis, sealed with its argument
    sidecar, and copy its PNG to `out_dir`. Synthetic: seeded normal draws, not recorded data. The
    PNG is a Plotly export, so it is kept out of FIGURE_DIR, whose PNGs are all Matplotlib's."""
    from jnwb import vis

    rng = ctx.rng                   (0)
    time_ms = np.arange(-200.0, 500.0, 10.0)
    rates = rng.normal(size=(40, time_ms.size))
    order = np.argsort(np.argmax(rates[:, time_ms >= 0], axis=1))
    canvas = vis.PlotlyPublicationCanvas(layout="1col", height_mm=70.0, rows=1, cols=1, tags=[["A"]])
    vis.plot_sorted_heatmap(canvas, 0, 0, rates, time_ms, sort_idx=order,
                            title="Synthetic units sorted by peak time", colorbar_title="Rate",
                            value_unit="z")
    argument = vis.EpistemicArgumentObject(
        QUESTION="Does the heatmap render units sorted by peak time?",
        DATA="Synthetic normal draws, 40 units x 70 bins, seed 0",
        ESTIMAND="None: a rendering example",
        INFERENCE_UNIT="None",
        RESULT="A sorted heatmap",
        LICENSED_CLAIM="The canvas renders a supplied matrix",
        BARRED_CLAIM="Any claim about neural data",
        SOURCE_ARTIFACTS=["generated in this script, seed 0"],
    )
    with tempfile.TemporaryDirectory() as tmp:
        paths = canvas.save_and_seal(tmp, VIS_BASENAME, argument)
        out_dir.mkdir(parents=True, exist_ok=True)
        target = out_dir / f"{VIS_BASENAME}.png"
        shutil.copyfile(paths["png"], target)
    return target
