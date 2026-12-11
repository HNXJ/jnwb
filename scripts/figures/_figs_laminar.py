"""Documentation figure builders: laminar and addressing figures."""
from __future__ import annotations

import tempfile
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

import figure_style as style
from figure_context import AREA_COLOURS, FigureContext, resolve_context
from jnwb.laminar import CANONICAL_VFLIP_BANDS
from jnwb.testing import synth_correlation_blocks, synth_laminar_motif
from jnwb.testing.nwb_fixtures import (
    CODE_LABEL_A,
    CODE_LABEL_B,
    TASK_TABLE,
    canonical_co_resident_options,
    write_synth_nwb,
)



#: The depth fig01 classifies at, passed to the classifier and drawn from the same name.
DEPTH_THRESHOLD_UM = 1000.0


def fig01_addressing(ctx: FigureContext | None = None):
    """Figure 1: Channel addressing & geometric depth classification."""
    ctx = resolve_context(ctx)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 5.6), dpi=style.DPI,
                                   gridspec_kw={"height_ratios": [1, 1.25]})

    n_ch = 24
    elec_df = pd.DataFrame({
        "channel_id": np.arange(n_ch),
        "location": ["V1, V2, V3"] * n_ch,
        "group_name": ["probeA"] * n_ch,
        "z": np.linspace(200.0, 1800.0, n_ch),
        "depth_unit": ["um"] * n_ch,
    })

    mapped_areas = [ctx.jnwb.map_peak_channel_to_area(ch, elec_df) for ch in range(n_ch)]
    depth_classes = [ctx.jnwb.classify_layer_from_depth(ch, elec_df, threshold=DEPTH_THRESHOLD_UM)
                     for ch in range(n_ch)]

    # Panel A: one area per block of contacts, each named beside its own dots
    ax1.plot(np.zeros(n_ch), range(n_ch), color=style.NEUTRAL, lw=style.LW, zorder=2)
    ax1.scatter(np.zeros(n_ch), range(n_ch), c=[AREA_COLOURS[a] for a in mapped_areas], s=45,
                edgecolors=ctx.c_dark, linewidths=style.EDGE, zorder=3)
    ax1.set_yticks(range(0, n_ch, 4))
    ax1.set_xlim(-0.25, 1.0)
    ax1.set_xticks([])
    for i in (0, 8, 16):
        area = mapped_areas[i]
        ax1.annotate(f"Channels {i}-{i + 7}: {area}", xy=(0.12, i + 3.5), va="center",
                     fontsize=style.SMALL, color=ctx.c_dark)
    ax1.set_ylabel("Channel index")
    style.panel_title(ax1, "A", "Area per contact\n(jnwb.map_peak_channel_to_area)")
    ax1.invert_yaxis()

    # Panel B: the class of each contact, keyed, with the threshold it was classified at
    z_coords = elec_df["z"].values
    class_colour = ctx.class_colours()
    colours = [class_colour[c] for c in depth_classes]
    ax2.barh(range(n_ch), z_coords, color=colours, edgecolor="none", height=0.7)
    ax2.axvline(DEPTH_THRESHOLD_UM, color=ctx.c_dark, ls="--", lw=style.LW_THIN)
    ax2.set_xlim(0.0, 2800.0)
    ax2.set_yticks(range(0, n_ch, 4))
    ax2.set_xlabel("Depth z (µm)")
    ax2.set_ylabel("Channel index")
    style.panel_title(ax2, "B", "Geometric depth class\n(jnwb.classify_layer_from_depth)")
    ax2.invert_yaxis()
    ax2.legend(handles=[
        Patch(color=class_colour["Superficial"], label="Superficial (z ≤ threshold)"),
        Patch(color=class_colour["Deep"], label="Deep (z > threshold)"),
        Line2D([], [], color=ctx.c_dark, ls="--", lw=style.LW_THIN,
               label=f"threshold = {DEPTH_THRESHOLD_UM:.0f} µm"),
    ], frameon=False, loc="upper right")

    fig.tight_layout()
    ctx.sample(n_ch, "channels")
    ctx.save(fig, "fig01_addressing_laminar.png")
    plt.close(fig)


#: fig13's synthetic motif: the seed it is drawn with, and the contact spacing in micrometres. The
#: motif is drawn at the regime vFLIP is calibrated for: 5000 samples at 1000 Hz and SNR 20.
FIG13_SEED = 7
FIG13_PITCH_UM = 50.0


def _band_profiles(psd: np.ndarray, freqs: np.ndarray, bands) -> list:
    """The band depth profiles vflip forms before it locates the crossover: each frequency column
    of the PSD is min-max normalized across contacts, then averaged over the bins of each band."""
    scaled = psd / np.max(np.abs(psd))
    lowest = scaled.min(axis=0)
    span = scaled.max(axis=0) - lowest
    span[span < 1e-12] = 1e-12
    normed = (scaled - lowest) / span
    return [normed[:, (freqs >= lo) & (freqs <= hi)].mean(axis=1) for lo, hi in bands]


def fig13_vflip_band_profiles(ctx: FigureContext | None = None):
    """Figure 13: The low-band and high-band depth profiles that vflip_from_lfp locates its crossover
    on, with the true crossover and the vFLIP estimate of it, for a synthetic laminar motif."""
    ctx = resolve_context(ctx)
    fig, ax = plt.subplots(figsize=(style.NARROW_WIDTH, 3.8), dpi=style.DPI)

    fs = 1000.0
    motif = synth_laminar_motif(n_channels=24, n_samples=5000, fs=fs, pitch_um=FIG13_PITCH_UM,
                                snr=20.0, rng=ctx.rng(FIG13_SEED))
    lfp = motif.lfp
    vflip = ctx.jnwb.vflip_from_lfp(lfp, fs, orientation=motif.orientation,
                                contact_spacing_um=FIG13_PITCH_UM)
    assert vflip.accepted, vflip.rejection_reason

    # The PSD vflip_from_lfp computes: the same Welch length, overlap, window and detrend. The
    # bands are the constant its defaults are taken from.
    freqs, psd = ctx.jnwb.compute_psd(lfp, fs=fs, axis=1)
    bands = (CANONICAL_VFLIP_BANDS["low"], CANONICAL_VFLIP_BANDS["high"])
    low, high = _band_profiles(psd, freqs, bands)

    depth_um = np.arange(lfp.shape[0]) * FIG13_PITCH_UM
    ax.plot(low, depth_um, color=style.SERIES[0], lw=style.LW,
            label=f"low band, {bands[0][0]:g}-{bands[0][1]:g} Hz")
    ax.plot(high, depth_um, color=style.SERIES[3], lw=style.LW,
            label=f"high band, {bands[1][0]:g}-{bands[1][1]:g} Hz")
    ax.axhline(motif.crossover_depth_um, color=style.VARIABLE["truth"], ls=":", lw=style.LW,
               label="true")
    ax.axhline(vflip.crossover_depth_um, color=ctx.c_dark, ls="--", lw=style.LW_THIN,
               label="vFLIP estimate")
    ax.invert_yaxis()
    ax.set_xlim(0.0, 1.0)
    ax.set_xlabel("Normalized band power (dimensionless)")
    ax.set_ylabel("Depth (µm)")
    ax.set_title("Band power by depth (jnwb.vflip_from_lfp)", pad=8)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2)

    fig.tight_layout()
    ctx.sample(24, "channels")
    ctx.save(fig, "fig13_vflip_band_profiles.png")
    plt.close(fig)


#: fig14's rate step: the bin width, the onset, the baseline and plateau rates in Hz, and the causal


FIG25_FS = 1000.0
FIG25_N_CH = 16
FIG25_N_SAMPLES = 2000
FIG25_PITCH_UM = 100.0
FIG25_BLOCK = 8


def fig25_laminar_csd_flips(ctx: FigureContext | None = None):
    """Figure 25: Synthetic. The current source density, vFLIP band profiles, zFLIP adjacent-contact wPLI and xFLIP contact correlations of the laminar tutorial's signals."""
    ctx = resolve_context(ctx)
    fig = plt.figure(figsize=(style.NARROW_WIDTH, 11.8), dpi=style.DPI)
    ax_a, ax_b = fig.add_subplot(4, 1, 1), fig.add_subplot(4, 1, 2)
    ax_c, ax_d = fig.add_subplot(4, 1, 3), fig.add_subplot(4, 1, 4)

    rng = ctx.rng                   (42)
    times = np.arange(FIG25_N_SAMPLES) / FIG25_FS
    lfp = np.zeros((FIG25_N_CH, FIG25_N_SAMPLES))
    for ch in range(FIG25_N_CH):
        signal = np.sin(2.0 * np.pi * 20.0 * times - ch * 0.15)
        lfp[ch] = signal + 0.2 * rng.normal(size=FIG25_N_SAMPLES)
    blocks = np.empty((2 * FIG25_BLOCK, FIG25_N_SAMPLES))
    for b in range(2):
        source = rng.normal(size=FIG25_N_SAMPLES)
        rows = slice(b * FIG25_BLOCK, (b + 1) * FIG25_BLOCK)
        blocks[rows] = 0.8 * source + 0.6 * rng.normal(size=(FIG25_BLOCK, FIG25_N_SAMPLES))

    # A: current source density over depth and time
    csd = ctx.jnwb.current_source_density_1d(lfp, pitch_um=FIG25_PITCH_UM, conductivity_s_per_m=0.3)
    csd = csd / float(np.abs(csd).max())  # normalized to its peak, so the colorbar needs no offset
    t_ms = times * 1e3
    limit = float(np.abs(csd).max())
    image = ax_a.imshow(csd, aspect="auto", cmap="RdBu_r", vmin=-limit, vmax=limit, interpolation="nearest",
                        extent=(t_ms[0], t_ms[-1], csd.shape[0] - 0.5, -0.5))
    fig.colorbar(image, ax=ax_a).set_label("Normalized CSD (a.u.)")
    ax_a.set_xlabel("Time (ms)")
    ax_a.set_ylabel("Depth site (index)")
    style.panel_title(ax_a, "A", "Current source density\n(jnwb.current_source_density_1d)")

    # B: the vFLIP band profiles and the crossover the estimator returns
    vflip = ctx.jnwb.vflip_from_lfp(lfp, FIG25_FS, min_support_score=0.0, orientation="auto")
    freqs, psd = ctx.jnwb.compute_psd(lfp, fs=FIG25_FS, axis=1)
    low, high = _band_profiles(psd, freqs, (CANONICAL_VFLIP_BANDS["low"], CANONICAL_VFLIP_BANDS["high"]))
    depth = np.arange(FIG25_N_CH)
    ax_b.plot(low, depth, color=style.SERIES[0], lw=style.LW, label="Low band")
    ax_b.plot(high, depth, color=style.SERIES[3], lw=style.LW, label="High band")
    if vflip.accepted:
        ax_b.axhline(vflip.crossover_contact, color=ctx.c_dark, ls="--", lw=style.LW_THIN,
                     label=f"Crossover, contact {vflip.crossover_contact} (jnwb.vflip)")
    else:
        ax_b.plot([], [], " ", label=f"Not accepted: {vflip.rejection_reason} (jnwb.vflip)")
    ax_b.invert_yaxis()
    ax_b.set_xlabel("Normalized band power (dimensionless)")
    ax_b.set_ylabel("Contact index (dimensionless)")
    style.panel_title(ax_b, "B", "vFLIP band profiles and its verdict\n(jnwb.vflip)")
    ax_b.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=1)

    # C: zFLIP's wPLI between adjacent contacts, with the pairs whose delay is identifiable marked
    zflip = ctx.jnwb.zflip(lfp, FIG25_FS, orientation="superficial_to_deep", pitch_um=FIG25_PITCH_UM,
                       freq_range_hz=(15.0, 25.0), n_surrogates=20, rng=42)
    pairs = np.arange(FIG25_N_CH - 1)
    identifiable = np.asarray(zflip.adjacent_identifiable, dtype=bool)
    ax_c.plot(pairs, zflip.adjacent_wpli, color=style.SERIES[0], lw=style.LW, label="Adjacent-contact wPLI")
    ax_c.scatter(pairs[identifiable], np.asarray(zflip.adjacent_wpli)[identifiable], color=style.SERIES[0],
                 s=24, zorder=3, label="Delay identifiable")
    ax_c.set_xlabel("Adjacent contact pair (index)")
    ax_c.set_ylabel("wPLI (dimensionless)")
    ax_c.set_ylim(0.0, 1.05)  # wPLI's full range: a near-constant profile must look flat
    style.panel_title(ax_c, "C", "Traveling wave between adjacent contacts\n(jnwb.zflip)")
    velocity = zflip.apparent_velocity_m_s
    velocity_text = "not identifiable" if velocity is None else f"{velocity:.2f} m/s"
    ax_c.legend(handles=[Patch(visible=False, label=f"Apparent velocity {velocity_text}, "
                                                    f"surrogate p = {zflip.p_value:.3f}")],
                frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2))

    # D: xFLIP's two blocks as the correlation between contacts, with the boundary it tests
    xflip = ctx.jnwb.xflip(blocks, n_blocks=2, min_block_size=3, n_surrogates=200, rng=ctx.rng(0))
    assert xflip.accepted, xflip.rejection_reason
    corr = np.corrcoef(blocks)
    boundary = FIG25_BLOCK - 0.5
    image_d = ax_d.imshow(corr, cmap="magma", vmin=float(corr.min()), vmax=float(corr.max()),
                          interpolation="nearest")
    ax_d.axhline(boundary, color=style.SERIES[1], ls="--", lw=style.LW_THIN)
    ax_d.axvline(boundary, color=style.SERIES[1], ls="--", lw=style.LW_THIN)
    fig.colorbar(image_d, ax=ax_d).set_label("Pearson r (dimensionless)")
    ax_d.set_xlabel("Contact index (dimensionless)")
    ax_d.set_ylabel("Contact index (dimensionless)")
    style.panel_title(ax_d, "D", "Contact correlation\n(jnwb.xflip)")
    ax_d.legend(handles=[Patch(visible=False, label=f"Omnibus p = {xflip.p_values['omnibus']:.4f}")],
                frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.3))

    fig.tight_layout()
    ctx.sample(FIG25_N_CH, "channels")
    ctx.save(fig, "fig25_laminar_csd_flips.png")
    plt.close(fig)


def _hz_range(band) -> str:
    """A frequency band as `lo−hi Hz`, with the true minus sign used as the range dash."""
    return f"{band[0]:g}−{band[1]:g} Hz"


#: fig29's probe: 24 contacts at 100 µm, the motif's crossover at contact 11.5 and its SNR, as in
#: the one-call example of the laminar page.
FIG29_FS = 1000.0
FIG29_N_CONTACTS = 24
FIG29_N_SAMPLES = 5000
FIG29_PITCH_UM = 100.0
FIG29_CROSSOVER = 11.5
FIG29_SNR = 20.0


FIG29_LEFT_IN = 0.72
FIG29_RIGHT_IN = 4.08
FIG29_HEATMAP_IN = 2.5
FIG29_CBAR_GAP_IN = 0.14
FIG29_CBAR_W_IN = 0.14
FIG29_TOP_IN = 0.5
FIG29_A_H_IN = 2.6
FIG29_C_H_IN = 2.0
FIG29_A_BELOW_IN = 1.1  # measured ink: A's x label and its legend, below its axes
FIG29_BELOW_IN = 0.38  # measured ink: tick labels and x label, below B's and C's axes
FIG29_TITLE_IN = 0.37  # measured ink: a two-line panel title, above its axes
FIG29_GAP_IN = 0.3
FIG29_MARGIN_IN = 0.1  # blank space below C's x label, so the label stays on the canvas


def fig29_laminar_one_call(ctx: FigureContext | None = None):
    """Figure 29: Synthetic. The one-call example of the laminar page on its seeded motif probe:
    the vFLIP band profiles with the crossover and the layer labels, the xFLIP correlation of two
    contact blocks, and the zFLIP wPLI between adjacent contacts of a delayed wave."""
    ctx = resolve_context(ctx)
    a_top = FIG29_TOP_IN
    b_top = a_top + FIG29_A_H_IN + FIG29_A_BELOW_IN + FIG29_GAP_IN + FIG29_TITLE_IN
    c_top = b_top + FIG29_HEATMAP_IN + FIG29_BELOW_IN + FIG29_GAP_IN + FIG29_TITLE_IN
    height = c_top + FIG29_C_H_IN + FIG29_BELOW_IN + FIG29_MARGIN_IN
    fig = plt.figure(figsize=(style.NARROW_WIDTH, height), dpi=style.DPI)
    column = FIG29_RIGHT_IN - FIG29_LEFT_IN
    ax_a = ctx.inches_axes(fig, FIG29_LEFT_IN, a_top, column, FIG29_A_H_IN)
    ax_b = ctx.inches_axes(fig, FIG29_LEFT_IN, b_top, FIG29_HEATMAP_IN, FIG29_HEATMAP_IN)
    cax = ctx.inches_axes(fig, FIG29_LEFT_IN + FIG29_HEATMAP_IN + FIG29_CBAR_GAP_IN, b_top,
                       FIG29_CBAR_W_IN, FIG29_HEATMAP_IN)
    ax_c = ctx.inches_axes(fig, FIG29_LEFT_IN, c_top, column, FIG29_C_H_IN)

    rec = synth_laminar_motif(FIG29_N_CONTACTS, FIG29_N_SAMPLES, FIG29_FS, c_crossover=FIG29_CROSSOVER,
                              pitch_um=FIG29_PITCH_UM, snr=FIG29_SNR, rng=0)
    electrodes = pd.DataFrame({"x": 0.0, "y": 0.0, "z": FIG29_PITCH_UM * np.arange(FIG29_N_CONTACTS),
                               "channel_id": [f"ch{k}" for k in range(FIG29_N_CONTACTS)]})
    geom = ctx.jnwb.probe_geometry(electrodes, units="um")
    freqs, psd = ctx.jnwb.compute_psd(rec.lfp, FIG29_FS, axis=-1)
    fit = ctx.jnwb.vflip(psd, freqs, probe_geometry=geom, depth_axis="z", shallow_end="min")
    layers = ctx.jnwb.label_layers(fit, geom, depth_axis="z", shallow_end="min")
    assert fit.accepted and layers["ch0"] == "superficial" and layers["ch23"] == "deep", \
        "fig29 must place the crossover and both layers"

    # A: the two band profiles the estimator compares, by depth, with each contact's layer label
    depth_um = FIG29_PITCH_UM * np.arange(FIG29_N_CONTACTS)
    low, high = _band_profiles(psd, freqs, (CANONICAL_VFLIP_BANDS["low"], CANONICAL_VFLIP_BANDS["high"]))
    colour = {"superficial": style.SERIES[0], "input": style.SERIES[2], "deep": style.SERIES[3],
              "na": style.NEUTRAL}
    ax_a.plot(low, depth_um, color=style.SERIES[0], lw=style.LW, label=f"Low band {_hz_range(CANONICAL_VFLIP_BANDS['low'])}")
    ax_a.plot(high, depth_um, color=style.SERIES[3], lw=style.LW, label=f"High band {_hz_range(CANONICAL_VFLIP_BANDS['high'])}")
    for label in ("superficial", "input", "deep"):
        rows = [k for k in range(FIG29_N_CONTACTS) if layers[f"ch{k}"] == label]
        if rows:
            ax_a.axhspan(depth_um[rows].min() - 50.0, depth_um[rows].max() + 50.0, color=colour[label],
                         alpha=0.18, lw=0, label=label.capitalize())
    ax_a.axhline(FIG29_PITCH_UM * float(fit.crossover_contact), color=ctx.c_dark, ls="--", lw=style.LW_THIN,
                 label=f"Crossover, contact {style.num(float(fit.crossover_contact), '.1f')}")
    ax_a.invert_yaxis()
    ax_a.set_xlabel("Normalized band power (dimensionless)")
    ax_a.set_ylabel("Depth from shallow end (µm)")
    style.panel_title(ax_a, "A", "vFLIP profiles and layers\n(jnwb.vflip, jnwb.label_layers)")
    ax_a.legend(frameon=False, fontsize=style.SMALL, loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=2,
                columnspacing=1.0, handlelength=1.5)

    # B: xFLIP's two contact blocks as the correlation between contacts, with the boundary it finds
    data, _, _ = synth_correlation_blocks((8, 16), n_samples=400, rng=0)
    blocks = ctx.jnwb.xflip(data, rng=0)
    assert blocks.accepted and blocks.boundaries == (8,), "fig29 must find the 8-contact boundary"
    image = ax_b.imshow(np.corrcoef(data), cmap="RdBu_r", vmin=-1.0, vmax=1.0, interpolation="nearest")
    edge = blocks.boundaries[0] - 0.5  # between the last contact of the first block and the next
    ax_b.axhline(edge, color=style.SERIES[1], ls="--", lw=style.LW_THIN)
    ax_b.axvline(edge, color=style.SERIES[1], ls="--", lw=style.LW_THIN)
    fig.colorbar(image, cax=cax).set_label("Pearson r (dimensionless)")
    ax_b.set_xlabel("Contact index (dimensionless)")
    ax_b.set_ylabel("Contact index (dimensionless)")
    style.panel_title(ax_b, "B", "Contact blocks\n(jnwb.xflip)")

    # C: zFLIP's wPLI between adjacent contacts of a wave that reaches each deeper contact 5 ms later
    noise = ctx.rng                   (0)
    spectrum = np.fft.rfft(noise.normal(size=4000))
    f = np.fft.rfftfreq(4000, 1 / FIG29_FS)
    wave = np.array([np.fft.irfft(spectrum * np.exp(-2j * np.pi * f * 0.005 * k), n=4000)
                     for k in range(6)]) + 0.1 * noise.normal(size=(6, 4000))
    delay = ctx.jnwb.zflip(wave, FIG29_FS, orientation="superficial_to_deep", pitch_um=FIG29_PITCH_UM, rng=0)
    assert delay.accepted and delay.directionality == "superficial_to_deep", "fig29 must find the delay"
    pairs = np.arange(wave.shape[0] - 1)
    identifiable = np.asarray(delay.adjacent_identifiable, dtype=bool)
    ax_c.plot(pairs, delay.adjacent_wpli, color=style.SERIES[0], lw=style.LW, label="Adjacent-contact wPLI")
    ax_c.scatter(pairs[identifiable], np.asarray(delay.adjacent_wpli)[identifiable], color=style.SERIES[0],
                 s=24, zorder=3, label="Delay identifiable")
    ax_c.set_xticks(pairs)  # one tick per adjacent pair: integer indices only
    ax_c.set_ylim(0.0, 1.05)  # wPLI's full range: a near-constant profile must look flat
    ax_c.set_xlabel("Adjacent contact pair (index)")
    ax_c.set_ylabel("wPLI (dimensionless)")
    style.panel_title(ax_c, "C", "Delay between contacts\n(jnwb.zflip)")
    velocity = delay.apparent_velocity_m_s
    velocity_text = "not identifiable" if velocity is None else f"{velocity:.2f} m/s"
    ax_c.legend(handles=[Patch(visible=False, label=f"Apparent velocity {velocity_text}")],
                frameon=False, loc="lower right", fontsize=style.SMALL)

    ctx.sample(FIG29_N_CONTACTS, "channels")
    ctx.save(fig, "fig29_laminar_one_call.png")
    plt.close(fig)


#: fig30's recording: five made-up units on an eight-contact probe at 30 kHz, sampled for ten


def fig33_addressing_contacts(ctx: FigureContext | None = None):
    """Figure 33: Synthetic. The ten contacts of the synthetic NWB fixture's probe, from
    jnwb.electrode_inventory, colored by their location label (A), and the onsets of the fixture's
    two condition codes in seconds (B)."""
    ctx = resolve_context(ctx)
    fig, (ax_a, ax_b) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 5.6), dpi=style.DPI,
                                     gridspec_kw={"height_ratios": [1, 1]})
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "synthetic_recording.nwb"
        ctx.record_seed(42)
        write_synth_nwb(path, canonical_co_resident_options(seed=42))
        inventory = ctx.jnwb.electrode_inventory(path)
        layer = inventory["location"].str.split("/").str[-1]
        for name, colour in (("layer-0", style.SERIES[0]), ("layer-1", style.SERIES[2]),
                             ("layer-2", style.SERIES[3])):
            rows = inventory[layer == name]
            ax_a.scatter(rows["x"], rows["z"], s=30, color=colour, zorder=3, label=name)
        ax_a.set_xlabel("x (as stored)")
        ax_a.set_ylabel("z (as stored)")
        ax_a.legend(frameon=False, loc="upper left")
        for row, (code, colour) in enumerate(((CODE_LABEL_A, style.SERIES[0]),
                                              (CODE_LABEL_B, style.SERIES[1]))):
            onsets = ctx.jnwb.event_onsets(path, table=TASK_TABLE, codes=[code])
            ax_b.scatter(onsets, np.full(onsets.size, row), s=20, color=colour, zorder=3)
    ax_b.set_yticks([0, 1])
    ax_b.set_yticklabels([CODE_LABEL_A, CODE_LABEL_B])
    ax_b.set_ylim(-0.6, 1.6)
    ax_b.set_xlabel("Onset time in the session (s)")
    style.panel_title(ax_a, "A", "Contacts and their layers\n(jnwb.electrode_inventory)")
    style.panel_title(ax_b, "B", "Condition onsets in seconds\n(jnwb.event_onsets)")

    fig.tight_layout()
    ctx.sample(len(inventory), "contacts")
    ctx.save(fig, "fig33_addressing_contacts.png")
    plt.close(fig)


#: fig34's synthetic session: 40 trials alternating two conditions 1.5 s apart, a 20 Hz rhythm at
