"""Documentation figure builders: connectivity figures."""
from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
import warnings
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

import figure_style as style
from figure_context import FigureContext, resolve_context



#: fig09's Granger order and the band its net PSI sums.
GC_ORDER = 15
PSI_BAND = (10.0, 45.0)


def fig09_directed_connectivity(ctx: FigureContext | None = None):
    """Figure 9: Directed Functional Connectivity (Granger causality & Phase Slope Index)."""
    ctx = resolve_context(ctx)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 5.8), dpi=style.DPI)

    fs = 1000.0
    n_trials = 30
    n_t = 600
    rng = ctx.rng                   (55)

    # Simulate true directional lead X -> Y with delay = 10ms (10 samples)
    lag = 10
    x_trials = rng.normal(0, 1, (n_trials, n_t))
    # Filter to broadband 10-40 Hz
    from scipy.signal import butter, filtfilt
    b, a = butter(3, [12.0 / (fs / 2), 35.0 / (fs / 2)], btype="bandpass")
    x_filt = filtfilt(b, a, x_trials, axis=-1)

    y_trials = rng.normal(0, 0.6, (n_trials, n_t))
    y_trials[:, lag:] += 0.8 * x_filt[:, :-lag]

    # Panel A: Granger causality
    ctx.record_seed(0)
    gc = ctx.jnwb.granger(x_filt, y_trials, order=GC_ORDER, signal_class="lfp")
    bars = ax1.bar(["X → Y\n(simulated lead)", "Y → X\n(none simulated)"], [gc.x_to_y, gc.y_to_x],
                   color=[style.SERIES[0], style.NEUTRAL], width=0.5, edgecolor=ctx.c_dark,
                   lw=style.EDGE)
    for b_item, val, p_val in zip(bars, [gc.x_to_y, gc.y_to_x], [gc.p_x_to_y, gc.p_y_to_x]):
        p_str = "p < 0.001" if p_val < 0.001 else f"p = {p_val:.3f}"
        ax1.annotate(f"{style.num(val, '.3f')}\n({p_str})", (b_item.get_x() + b_item.get_width() / 2, val),
                     xytext=(0, 3), textcoords="offset points", ha="center", va="bottom",
                     fontsize=style.SMALL)
    ax1.set_ylabel("Log variance ratio")
    ax1.set_ylim(0, max(gc.x_to_y, gc.y_to_x) * 1.4)
    style.panel_title(ax1, "A", f"Bivariate Granger causality\n(jnwb.granger, order={GC_ORDER})")

    # Panel B: Phase Slope Index, per frequency bin, with the band the net value sums
    psi = ctx.jnwb.phase_slope_index(x_filt, y_trials, fs=fs, bands_hz=PSI_BAND, signal_class="lfp")
    psi_freqs = psi.spectrum["psi_freqs"]
    psi_spec = psi.spectrum["psi_per_freq"]
    mask = (psi_freqs >= 5.0) & (psi_freqs <= 50.0)
    # The net value sums the slope terms between adjacent spectral bins inside the band, so the
    # shading spans the first to the last of those bins, not the band's nominal edges.
    f_lo, f_hi = psi.per_band["band"]["band_hz"]
    freqs = psi.spectrum["freqs"]
    summed = freqs[(freqs >= f_lo) & (freqs <= f_hi)]
    ax2.axvspan(summed[0], summed[-1], color=ctx.c_highlight, alpha=0.4, lw=0,
                label=f"Summed bins ({summed[0]:.1f}–{summed[-1]:.1f} Hz)")
    ax2.plot(psi_freqs[mask], psi_spec[mask], color=style.SERIES[0], lw=style.LW, marker="o",
             ms=3.5, label=f"Net PSI = {style.num(psi.x_to_y, '+.3f')} (positive: X leads Y)")
    ax2.axhline(0, color=style.NEUTRAL, ls="--", lw=style.LW_THIN)
    ax2.set_xlabel("Frequency (Hz)")
    ax2.set_ylabel("PSI per frequency bin (dimensionless)")
    style.panel_title(ax2, "B", "Phase slope index spectrum\n(jnwb.phase_slope_index)")
    ax2.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2))

    fig.tight_layout()
    ctx.sample(n_trials, "trials")
    ctx.save(fig, "fig09_directed_connectivity.png")
    plt.close(fig)


#: of channel y in panel B, in samples. 60 s (119 segments) keeps this step under 30 s; the wPLI of
#: two independent channels is biased upward at few segments.
FIG12_SECONDS = 60
FIG12_NPERSEG = 1000
FIG12_LAG_SAMPLES = 5
#: The frequencies fig12 draws, in Hz.
FIG12_BAND_HZ = (2.0, 60.0)


def _fig12_pair(lagged: bool, ctx: FigureContext):
    """Two channels that share two rhythms. Both panels draw the same source and the same noise;
    panel B delays channel y by a fixed lag, and panel A does not."""
    fs = 1000.0
    rng = ctx.rng                   (64)
    t = np.arange(int(FIG12_SECONDS * fs)) / fs
    source = np.sin(2 * np.pi * 12.0 * t) + np.sin(2 * np.pi * 22.0 * t)
    x = source + 0.8 * rng.standard_normal(len(t))
    noise_y = 0.8 * rng.standard_normal(len(t))
    shared = np.roll(source, FIG12_LAG_SAMPLES) if lagged else source
    return x, 0.7 * shared + noise_y


def _fig12_panel(ax, letter: str, lagged: bool, title: str, ctx: FigureContext):
    """Coherence, |imaginary coherency| and wPLI against frequency for one condition."""
    fs = 1000.0
    x, y = _fig12_pair(lagged, ctx)
    ctx.record_seed(42)
    coherence = ctx.jnwb.cross_area_coherence(x, y, fs=fs, freq_bands_hz=ctx.jnwb.CANONICAL_BANDS,
                                          nperseg=FIG12_NPERSEG)
    wpli = ctx.jnwb.wpli(x, y, fs=fs, freq_range_hz=FIG12_BAND_HZ, nperseg=FIG12_NPERSEG)
    coh_f, coh = coherence["frequencies"], coherence["coherence_spectrum"]
    shown_coh = (coh_f >= FIG12_BAND_HZ[0]) & (coh_f <= FIG12_BAND_HZ[1])
    freqs = wpli["freqs"]
    shown = (freqs >= FIG12_BAND_HZ[0]) & (freqs <= FIG12_BAND_HZ[1])
    # One frequency bin per window: imaginary_coherency returns a mean over its band, so a
    # window of one bin gives the value at that bin.
    icoh = [ctx.jnwb.imaginary_coherency(x, y, fs=fs, freq_range_hz=(f - 0.5, f + 0.5),
                                     nperseg=FIG12_NPERSEG, signal_class="lfp")["icoh_abs_mean"]
            for f in freqs[shown]]

    ax.plot(coh_f[shown_coh], coh[shown_coh], color=style.SERIES[0], lw=style.LW)
    ax.plot(freqs[shown], icoh, color=style.SERIES[1], lw=style.LW)
    ax.plot(freqs[shown], wpli["wpli_spectrum"][shown], color=style.SERIES[2], lw=style.LW)
    ax.set_xlim(*FIG12_BAND_HZ)
    ax.set_ylim(0.0, 1.05)
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("Estimate (dimensionless)")
    style.panel_title(ax, letter, title.format(segments=wpli["n_segments"]))


def fig12_coherence_zero_lag(ctx: FigureContext | None = None):
    """Figure 12: Coherence, |imaginary coherency| and wPLI against frequency, for two channels
    that share a rhythm at zero lag (A) and with a fixed lag on one channel (B)."""
    ctx = resolve_context(ctx)
    fig, (ax_a, ax_b) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 5.6), dpi=style.DPI, sharey=True)

    _fig12_panel(ax_a, "A", False, "Zero lag ({segments} Welch segments)", ctx)
    _fig12_panel(ax_b, "B", True, "Fixed lag on channel y ({segments} segments)", ctx)
    fig.legend(handles=[
        Line2D([], [], color=style.SERIES[0], lw=style.LW, label="Coherence"),
        Line2D([], [], color=style.SERIES[1], lw=style.LW, label="|Imaginary coherency|"),
        Line2D([], [], color=style.SERIES[2], lw=style.LW, label="wPLI"),
    ], frameon=False, loc="lower center", ncol=3)

    fig.tight_layout(rect=(0.0, 0.1, 1.0, 1.0))
    ctx.sample(1, "signal pairs")
    ctx.save(fig, "fig12_coherence_zero_lag.png")
    plt.close(fig)


#: drawn and the seed.
FIG17_FS = 1000.0
FIG17_N = 4000
FIG17_PEAK_HZ = 22.0
FIG17_POLE_RADIUS = 0.97
FIG17_BAND_HZ = (14.0, 30.0)
FIG17_LAG_MS = 8.0
FIG17_GAIN = 0.8
FIG17_NOISE = 0.6
FIG17_SHOWN_HZ = 100.0
FIG17_SEED = 17


def fig17_spectral_granger(ctx: FigureContext | None = None):
    """Figure 17: Spectral Granger causality in both directions for a pair in which X drives Y."""
    ctx = resolve_context(ctx)
    from scipy.signal import lfilter

    fig, ax = plt.subplots(figsize=(style.NARROW_WIDTH, 3.8), dpi=style.DPI)

    rng = ctx.rng                   (FIG17_SEED)
    # X is a causal AR(2) resonance and Y a lagged copy plus noise, so the pair is itself a VAR of
    # low order, which the model behind granger_spectral can fit without reaching max_lag.
    theta = 2.0 * np.pi * FIG17_PEAK_HZ / FIG17_FS
    poles = [1.0, -2.0 * FIG17_POLE_RADIUS * np.cos(theta), FIG17_POLE_RADIUS ** 2]
    x = lfilter([1.0], poles, rng.normal(0.0, 1.0, FIG17_N))
    x /= np.std(x)
    lag = int(round(FIG17_LAG_MS * FIG17_FS / 1000.0))
    y = rng.normal(0.0, FIG17_NOISE, FIG17_N)
    y[lag:] += FIG17_GAIN * x[:-lag]

    ctx.record_seed(0)
    result = ctx.jnwb.granger_spectral(x, y, fs=FIG17_FS, bands_hz={"beta": FIG17_BAND_HZ}, signal_class="lfp")
    assert result.diagnostics["ok_for_interpretation"], result.diagnostics["warnings"]
    freqs = result.spectrum["freqs"]
    shown = freqs <= FIG17_SHOWN_HZ
    beta = result.per_band["beta"]
    ax.axvspan(*FIG17_BAND_HZ, color=ctx.c_highlight, alpha=0.4, lw=0,
               label=f"Band summarized, {FIG17_BAND_HZ[0]:.0f}–{FIG17_BAND_HZ[1]:.0f} Hz "
                     f"(X resonates at {FIG17_PEAK_HZ:.0f} Hz)")
    ax.plot(freqs[shown], result.spectrum["gc_x_to_y"][shown], color=style.SERIES[0], lw=style.LW,
            label=f"X → Y, band mean {style.num(beta['value'], '.3f')}")
    ax.plot(freqs[shown], result.spectrum["gc_y_to_x"][shown], color=style.SERIES[1], lw=style.LW,
            ls="--", label=f"Y → X, band mean {style.num(beta['value_reverse'], '.3f')}")

    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("Log variance ratio (spectral Granger)")
    ax.set_title("Spectral Granger causality (jnwb.granger_spectral)", pad=8)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2))

    fig.tight_layout()
    ctx.sample(1, "signal pairs")
    ctx.save(fig, "fig17_spectral_granger.png")
    plt.close(fig)


#: fig18's pair: the sampling rate, the length in samples, the delay of Y behind X in ms, the noise
#: on Y, the narrow and broad bands, the frequency range drawn and the seed.
FIG18_FS = 1000.0
FIG18_N = 2000
FIG18_DELAY_MS = 10.0
FIG18_NOISE = 0.3
FIG18_NARROW_HZ = (18.0, 24.0)
FIG18_BROAD_HZ = (15.0, 30.0)
FIG18_SHOWN_HZ = (5.0, 50.0)
FIG18_SEED = 42


def _psi_panel(ax, letter: str, name: str, band, result, ylim, ctx: FigureContext):
    """PSI per frequency bin, the bins its net value sums, and the net value and z that band gave."""
    freqs = result.spectrum["psi_freqs"]
    shown = (freqs >= FIG18_SHOWN_HZ[0]) & (freqs <= FIG18_SHOWN_HZ[1])
    stats = result.per_band["band"]
    # Each PSI point sits between two adjacent FFT bins, and the net sums only the points whose
    # two bins both lie in the band, so the marking spans the band's bins, not its nominal edges.
    bins = result.spectrum["freqs"]
    summed = bins[(bins >= band[0]) & (bins <= band[1])]
    if summed.size == 1:
        ax.axvline(summed[0], color=ctx.c_highlight, lw=style.LW_THICK,
                   label=f"One bin in band, {summed[0]:.2f} Hz: no slope term")
    else:
        ax.axvspan(summed[0], summed[-1], color=ctx.c_highlight, alpha=0.4, lw=0,
                   label=f"Summed bins, {summed[0]:.1f}–{summed[-1]:.1f} Hz ({summed.size} bins)")
    ax.plot(freqs[shown], result.spectrum["psi_per_freq"][shown], color=style.SERIES[0], lw=style.LW,
            marker="o", ms=3.5,
            label=f"Net PSI = {style.num(result.net, '.3f')}, z = {style.num(stats['z'], '.2f')}")
    ax.axhline(0, color=style.NEUTRAL, ls="--", lw=style.LW_THIN)
    ax.set_ylim(*ylim)
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("PSI per frequency bin (dimensionless)")
    style.panel_title(ax, letter, f"{name}, {band[0]:.0f}–{band[1]:.0f} Hz\n(jnwb.phase_slope_index)")
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2))


def fig18_psi_narrowband_trap(ctx: FigureContext | None = None):
    """Figure 18: Phase slope index over a narrowband and a broadband band of one delayed pair."""
    ctx = resolve_context(ctx)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 5.8), dpi=style.DPI)

    rng = ctx.rng                   (FIG18_SEED)
    x = rng.normal(size=FIG18_N)
    lag = int(round(FIG18_DELAY_MS * FIG18_FS / 1000.0))
    y = np.roll(x, lag) + FIG18_NOISE * rng.normal(size=FIG18_N)
    ctx.record_seed(0)
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore", message=r"phase_slope_index: 1 trial\(s\)", category=RuntimeWarning
        )
        narrow = ctx.jnwb.phase_slope_index(x, y, fs=FIG18_FS, bands_hz=FIG18_NARROW_HZ, signal_class="lfp")
        broad = ctx.jnwb.phase_slope_index(x, y, fs=FIG18_FS, bands_hz=FIG18_BROAD_HZ, signal_class="lfp")
    assert narrow.per_band["band"]["n_freq_bins"] == 1, "fig18's narrow band must hold one bin"

    # One vertical scale for both panels, read from the two drawn spectra, so the bands compare by eye.
    lo_hi = FIG18_SHOWN_HZ
    values = np.concatenate([
        r.spectrum["psi_per_freq"][(r.spectrum["psi_freqs"] >= lo_hi[0]) & (r.spectrum["psi_freqs"] <= lo_hi[1])]
        for r in (narrow, broad)])
    pad = 0.15 * (float(values.max()) - float(values.min()))
    ylim = (float(values.min()) - pad, float(values.max()) + pad)

    _psi_panel(ax1, "A", "Narrowband", FIG18_NARROW_HZ, narrow, ylim, ctx)
    _psi_panel(ax2, "B", "Broadband", FIG18_BROAD_HZ, broad, ylim, ctx)

    fig.tight_layout()
    ctx.sample(1, "signal pairs")
    ctx.save(fig, "fig18_psi_narrowband_trap.png")
    plt.close(fig)


#: fraction of a cycle, so the coupling is non-zero-lag; the margins below sit far from the
#: measured band-power ratio (39.7) and wPLI values (0.75 coupled, 0.05 control).
FIG28_SEED = 23
FIG28_FS = 1000.0
FIG28_SECONDS = 30.0
FIG28_RHYTHM_HZ = 20.0
FIG28_LAG_SAMPLES = 8
FIG28_BAND_HZ = (15.0, 30.0)
FIG28_OFFBAND_HZ = (40.0, 55.0)
FIG28_MIN_POWER_RATIO = 5.0
FIG28_MIN_WPLI_GAP = 0.3


def fig28_lfp_spectral_wpli(ctx: FigureContext | None = None):
    """Figure 28: Synthetic. The Welch spectrum and the wPLI of two LFP channels sharing a rhythm
    with a fixed lag on one channel, against an independent-noise control."""
    ctx = resolve_context(ctx)
    fig, (ax_a, ax_b) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 4.6), sharex=True, dpi=style.DPI,
                                     gridspec_kw={"height_ratios": [1, 1]})

    rng = ctx.rng                   (FIG28_SEED)
    t = np.arange(int(FIG28_SECONDS * FIG28_FS)) / FIG28_FS
    shared = 1.5 * np.sin(2.0 * np.pi * FIG28_RHYTHM_HZ * t)
    ch0 = shared + rng.standard_normal(len(t))
    ch1 = np.roll(shared, FIG28_LAG_SAMPLES) + rng.standard_normal(len(t))
    control = rng.standard_normal(len(t))

    # The spectrum and band powers are the calls the LFP tutorial draws with.
    freqs, psd = ctx.jnwb.compute_psd(ch0, fs=FIG28_FS)
    beta = ctx.jnwb.band_power(ch0, fs=FIG28_FS, freq_range_hz=FIG28_BAND_HZ, normalize=False)
    off = ctx.jnwb.band_power(ch0, fs=FIG28_FS, freq_range_hz=FIG28_OFFBAND_HZ, normalize=False)
    assert beta / off > FIG28_MIN_POWER_RATIO, "fig28 must hold band power above the noise"
    coupled = ctx.jnwb.wpli(ch0, ch1, fs=FIG28_FS, freq_range_hz=FIG28_BAND_HZ)
    independent = ctx.jnwb.wpli(ch0, control, fs=FIG28_FS, freq_range_hz=FIG28_BAND_HZ)
    assert independent["wpli"] < coupled["wpli"] < 1.0, "fig28 must order the wPLI below one"
    assert coupled["wpli"] - independent["wpli"] > FIG28_MIN_WPLI_GAP, \
        "fig28 must hold the coupling clear of the control"

    ax_a.plot(freqs, psd, color=style.NEUTRAL, lw=style.LW_THIN)
    ax_a.axvspan(FIG28_BAND_HZ[0], FIG28_BAND_HZ[1], color=ctx.c_highlight, alpha=0.4, lw=0)
    ax_a.set_xlim(0.0, 60.0)
    ax_a.set_ylabel("Power spectral density\n(a.u.²/Hz)")
    style.panel_title(ax_a, "A", "Welch spectrum (jnwb.compute_psd)")
    ax_a.legend(handles=[
        Line2D([], [], color=style.NEUTRAL, lw=style.LW_THIN, label="Welch PSD"),
        Patch(color=ctx.c_highlight, alpha=0.4,
              label=f"{FIG28_BAND_HZ[0]:.0f}−{FIG28_BAND_HZ[1]:.0f} Hz band"),
    ], frameon=False, loc="upper right")

    band = (coupled["freqs"] >= FIG28_BAND_HZ[0]) & (coupled["freqs"] <= FIG28_BAND_HZ[1])
    coupled_mean = float(np.mean(coupled["wpli_spectrum"][band]))
    control_mean = float(np.mean(independent["wpli_spectrum"][band]))
    ax_b.plot(coupled["freqs"], coupled["wpli_spectrum"], color=style.SERIES[0], lw=style.LW)
    ax_b.plot(independent["freqs"], independent["wpli_spectrum"], color=style.SERIES[1], lw=style.LW)
    ax_b.set_xlim(0.0, 60.0)
    ax_b.set_ylim(0.0, 1.05)  # wPLI's full range: the control must read as low against it
    ax_b.set_xlabel("Frequency (Hz)")
    ax_b.set_ylabel("wPLI (dimensionless)")
    style.panel_title(ax_b, "B", "wPLI against an independent-noise control (jnwb.wpli)")
    ax_b.legend(handles=[
        Line2D([], [], color=style.SERIES[0], lw=style.LW,
               label=f"Lagged shared rhythm, band mean {style.num(coupled_mean, '.2f')}"),
        Line2D([], [], color=style.SERIES[1], lw=style.LW,
               label=f"Independent-noise control, band mean {style.num(control_mean, '.2f')}"),
        Patch(visible=False, label=f"{coupled['n_segments']} Welch segments"),
    ], frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.25), ncol=1)

    fig.tight_layout()
    ctx.sample(1, "signal pairs")
    ctx.save(fig, "fig28_lfp_spectral_wpli.png")
    plt.close(fig)
