"""Documentation figure builders: spectral and aggregation figures."""
from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

import figure_style as style
from figure_context import FigureContext, resolve_context



#: The rhythm fig04 adds to its aperiodic background.
FIG04_RHYTHM_HZ = 10.0
#: The highest frequency fig04 draws its spectrum to.
FIG04_SHOWN_HZ = 119.0


def fig04_spectral_tilt(ctx: FigureContext | None = None):
    """Figure 4: Power Spectral Density and aperiodic spectral tilt."""
    ctx = resolve_context(ctx)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 5.4), dpi=style.DPI)

    fs = 1000.0
    duration = 5.0
    t = np.arange(int(fs * duration)) / fs
    rng = ctx.rng                   (12)

    # Random-walk noise, whose spectrum falls as 1/f squared, + 10 Hz rhythm
    white = rng.standard_normal(len(t))
    pink = np.cumsum(white)
    pink -= pink.mean()
    pink /= pink.std()
    lfp = pink + 0.8 * np.sin(2 * np.pi * FIG04_RHYTHM_HZ * t)

    # Panel A: Time trace
    ax1.plot(t[:1000] * 1000, lfp[:1000], color=ctx.c_dark, lw=style.LW_THIN)
    ax1.set_xlabel("Time (ms)")
    ax1.set_ylabel("LFP (a.u.)")
    style.panel_title(ax1, "A", f"Raw LFP time series\n(random-walk background + "
                                f"{FIG04_RHYTHM_HZ:.0f} Hz rhythm)")

    # Panel B: PSD + power-law fit to that same PSD. spectral_tilt fits its own Welch
    # spectrum, on a different grid, so its line cannot be drawn over this one.
    freqs, psd = ctx.jnwb.compute_psd(lfp, fs=fs)
    freqs, psd = freqs[1:], psd[1:]  # aperiodic_fit takes positive frequencies only; drop DC
    # aperiodic_fit removes no peaks, so the range starts above the rhythm's.
    fit_range = (15.0, 90.0)
    fit = ctx.jnwb.aperiodic_fit(freqs, psd, freq_range_hz=fit_range)

    mask = (freqs >= fit_range[0]) & (freqs <= fit_range[1])
    f_fit = freqs[mask]
    fitted_psd = 10.0 ** (fit.offset - fit.exponent * np.log10(f_fit))

    shown = freqs <= FIG04_SHOWN_HZ
    ax2.loglog(freqs[shown], psd[shown], color=style.NEUTRAL, lw=style.LW_THIN, label="Welch PSD")
    ax2.loglog(f_fit, fitted_psd, color=style.VARIABLE["fitted"], lw=style.LW_THICK,
               label=f"Power-law fit: slope = {style.num(-fit.exponent)}\n"
                     f"(R² = {fit.r_squared:.2f})")
    ax2.set_xlabel("Frequency (Hz)")
    ax2.set_ylabel("Power spectral density (a.u.²/Hz)")
    style.panel_title(ax2, "B", "Aperiodic fit (jnwb.aperiodic_fit)")
    ax2.legend(frameon=False, loc="lower left")

    fig.tight_layout()
    ctx.sample(1, "signals")
    ctx.save(fig, "fig04_psd_spectral_tilt.png")
    plt.close(fig)


#: fig05's injected burst: its frequency and its window in ms.
BURST_HZ = 30.0
BURST_MS = (200.0, 400.0)


def fig05_complex_tfr(ctx: FigureContext | None = None):
    """Figure 5: Complex Morlet Wavelet TFR and Cone of Influence (COI)."""
    ctx = resolve_context(ctx)
    fig = plt.figure(figsize=(style.NARROW_WIDTH, 5.4), dpi=style.DPI)
    # The colorbar takes a column of its own, so the two time axes keep one width.
    grid = fig.add_gridspec(2, 2, height_ratios=[1, 2], width_ratios=[1, 0.04])
    ax1 = fig.add_subplot(grid[0, 0])
    ax2 = fig.add_subplot(grid[1, 0], sharex=ax1)
    cax = fig.add_subplot(grid[1, 1])

    fs = 1000.0
    t = np.arange(700) / fs
    t_ms = t * 1000.0
    rng = ctx.rng                   (3)
    sig = rng.normal(0, 0.4, len(t))
    burst_mask = (t_ms >= BURST_MS[0]) & (t_ms <= BURST_MS[1])
    sig[burst_mask] += 2.0 * np.sin(2 * np.pi * BURST_HZ * t[burst_mask])

    ax1.plot(t_ms, sig, color=ctx.c_dark, lw=style.LW_THIN)
    ax1.axvspan(*BURST_MS, color=ctx.c_highlight, alpha=0.4, lw=0)
    ax1.set_ylabel("LFP (a.u.)")
    style.panel_title(ax1, "A", "LFP signal with a transient oscillatory burst")
    ax1.tick_params(labelbottom=False)

    freqs = np.linspace(8.0, 60.0, 50)
    tfr = ctx.jnwb.complex_tfr(sig, fs=fs, freqs_hz=freqs, n_cycles=5.0, normalization="amplitude")

    im = ax2.pcolormesh(t_ms, freqs, tfr.power, cmap="magma", shading="auto")
    cbar = fig.colorbar(im, cax=cax)
    cbar.set_label("Power (a.u.²)")

    # coi_mask is True where a coefficient is free of edge effects; the rest is veiled.
    excluded = (~tfr.coi_mask).astype(float)
    ax2.contourf(t_ms, freqs, excluded, levels=[0.5, 1.5], colors=[style.NEUTRAL], alpha=0.6)
    ax2.contour(t_ms, freqs, tfr.coi_mask.astype(float), levels=[0.5], colors=[style.SERIES[2]],
                linewidths=style.LW_THIN, linestyles="--")
    ax2.set_xlabel("Time (ms)")
    ax2.set_ylabel("Frequency (Hz)")
    style.panel_title(ax2, "B", "Complex Morlet TFR and cone of influence\n(jnwb.complex_tfr)")
    ax2.legend(handles=[
        Patch(color=ctx.c_highlight, alpha=0.4, label=f"Injected {BURST_HZ:.0f} Hz burst (panel A)"),
        Line2D([], [], color=style.SERIES[2], ls="--", lw=style.LW_THIN,
               label="Cone of influence (tfr.coi_mask)"),
        Patch(color=style.NEUTRAL, alpha=0.6, label="Edge-affected, excluded"),
    ], frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.24), ncol=1)

    fig.tight_layout()
    # tight_layout spaces the colorbar column like a panel; close it up to the TFR it keys.
    tfr_box = ax2.get_position()
    cax.set_position([tfr_box.x1 + 0.012, tfr_box.y0, 0.018, tfr_box.height])
    ctx.sample(1, "signals")
    ctx.save(fig, "fig05_complex_tfr_coi.png")
    plt.close(fig)


def fig06_aggregate_db(ctx: FigureContext | None = None):
    """Figure 6: Power ratio aggregation and the Log-Last rule."""
    ctx = resolve_context(ctx)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 5.4), dpi=style.DPI)

    rng = ctx.rng                   (99)
    n_units = 40
    baseline_power = rng.uniform(2.0, 15.0, n_units)
    # Per-unit modulation around 2.5x with the right-skewed spread of real power ratios
    power = baseline_power * rng.lognormal(np.log(2.5), 0.8, n_units)

    ratios = power / baseline_power
    db_individual = ctx.jnwb.to_db(ratios)

    # Method 1: mean of ratios (equal weight)
    db_mean_ratios = ctx.jnwb.aggregate_to_db(power, baseline_power, how="mean_of_ratios", aggregate_over=0)
    # Method 2: ratio of means (weighted by baseline power)
    db_ratio_means = ctx.jnwb.aggregate_to_db(power, baseline_power, how="ratio_of_means", aggregate_over=0)
    # Wrong: mean of decibels (Jensen inequality error)
    db_wrong_mean = float(np.mean(db_individual))

    # Panel A: Distribution of individual unit power ratios
    ax1.hist(ratios, bins=16, color=style.SERIES[0], edgecolor=ctx.c_dark, lw=style.EDGE)
    ax1.axvline(np.mean(ratios), color=style.SERIES[3], lw=style.LW,
                label=f"Mean ratio ({np.mean(ratios):.2f})")
    ax1.set_xlabel("Power ratio (target / baseline)")
    ax1.set_ylabel("Unit count")
    style.panel_title(ax1, "A", "Per-unit power ratios")
    ax1.legend(frameon=False, loc="upper right")

    # Panel B: Aggregated Decibel Estimands
    labels = ["Mean of\nratios", "Ratio of\nmeans", "Mean of dB\n(Jensen error)"]
    values = [float(db_mean_ratios), float(db_ratio_means), db_wrong_mean]
    bars = ax2.bar(range(3), values, color=[style.SERIES[0], style.SERIES[2], style.SERIES[3]], width=0.55,
                   edgecolor=ctx.c_dark, lw=style.EDGE)
    ax2.set_xticks(range(3))
    ax2.set_xticklabels(labels)
    for b, val in zip(bars, values):
        ax2.annotate(f"{style.num(val)} dB", (b.get_x() + b.get_width() / 2, val), xytext=(0, 3),
                     textcoords="offset points", ha="center", va="bottom", fontsize=style.SMALL,
                     fontweight="bold")
    ax2.set_ylim(0, max(values) * 1.2)
    ax2.set_ylabel("Aggregate (dB)")
    style.panel_title(ax2, "B", "Decibel aggregation\n(jnwb.aggregate_to_db)")

    fig.tight_layout()
    ctx.sample(n_units, "units")
    ctx.save(fig, "fig06_aggregate_to_db.png")
    plt.close(fig)


def _band_label(name: str) -> str:
    """A canonical band's name as the figure writes it: `low_gamma` is `low γ`."""
    return name.replace("_", " ").replace("gamma", "γ")


def fig11_spectra_bands(ctx: FigureContext | None = None):
    """Figure 11: Welch and multitaper PSDs of one synthetic signal, with the canonical bands shaded."""
    ctx = resolve_context(ctx)
    fig, ax = plt.subplots(figsize=(style.NARROW_WIDTH, 3.6), dpi=style.DPI)

    fs = 1000.0
    rng = ctx.rng                   (31)
    t = np.arange(int(10.0 * fs)) / fs
    # Random-walk background, whose spectrum falls as 1/f squared, + 10, 22 and 40 Hz rhythms
    pink = np.cumsum(rng.standard_normal(len(t)))
    pink -= pink.mean()
    pink /= pink.std()
    lfp = (pink + 0.8 * np.sin(2 * np.pi * 10.0 * t) + 0.5 * np.sin(2 * np.pi * 22.0 * t)
           + 0.3 * np.sin(2 * np.pi * 40.0 * t))

    freqs, psd = ctx.jnwb.compute_psd(lfp, fs=fs)
    freqs_mt, psd_mt = ctx.jnwb.compute_multitaper_psd(lfp, fs=fs, nw=3.0, k_tapers=5)
    shown, shown_mt = (freqs >= 1.0) & (freqs <= 100.0), (freqs_mt >= 1.0) & (freqs_mt <= 100.0)

    ax.set_xscale("log")
    ax.set_yscale("log")
    for index, (name, (low, high)) in enumerate(ctx.jnwb.CANONICAL_BANDS.items()):
        # Alternate bands are shaded, so every boundary between two bands is an edge of shading.
        if index % 2 == 0:
            ax.axvspan(low, high, color=style.NEUTRAL, alpha=0.2, lw=0)
        # Each band is named above the axes, over its span, so no name sits on a band or a spectrum.
        ax.text(np.sqrt(low * high), 1.01, _band_label(name), transform=ax.get_xaxis_transform(),
                ha="center", va="bottom", fontsize=style.SMALL, color=ctx.c_dark)
    ax.plot(freqs[shown], psd[shown], color=style.SERIES[0], lw=style.LW_THIN, label="Welch")
    ax.plot(freqs_mt[shown_mt], psd_mt[shown_mt], color=style.SERIES[1], lw=style.LW,
            label="Multitaper")
    top = max(float(psd[shown].max()), float(psd_mt[shown_mt].max()))
    bottom = min(float(psd[shown].min()), float(psd_mt[shown_mt].min()))
    ax.set_ylim(bottom / 2.0, top * 10.0 ** 0.3)
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("Power spectral density (a.u.²/Hz)")
    ax.set_title("Welch (jnwb.compute_psd) and multitaper\n(jnwb.compute_multitaper_psd) PSDs",
                 pad=16)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2)

    fig.tight_layout()
    ctx.sample(1, "signals")
    ctx.save(fig, "fig11_spectra_canonical_bands.png")
    plt.close(fig)


#: fig12's record length and Welch segment length, in seconds and samples at 1000 Hz, and the lag
