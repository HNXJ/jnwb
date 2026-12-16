"""Documentation figure builders: spiking, decoding, ensemble, and statistics figures."""
from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

import figure_style as style
from figure_context import FigureContext, resolve_context
from jnwb import StatisticalAnalysis
from jnwb.testing import synth_correlation_blocks

REPO_ROOT = Path(__file__).resolve().parents[2]



#: The window and bin width of fig02's PSTH, in ms relative to onset.
PSTH_WINDOW_MS = (-300.0, 600.0)
PSTH_BIN_MS = 15.0


def fig02_spikes_psth(ctx: FigureContext | None = None):
    """Figure 2: Spiking raster and PSTH with right-open time bins."""
    ctx = resolve_context(ctx)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 4.4), sharex=True, dpi=style.DPI,
                                   gridspec_kw={"height_ratios": [1.2, 1]})

    rng = ctx.rng                   (42)
    n_trials = 30
    trial_starts = np.arange(n_trials) * 1.5
    all_spikes = []

    for t_idx, t_start in enumerate(trial_starts):
        # Baseline: ~5 Hz; Response (0.0 to 0.25s): ~35 Hz
        t_base = rng.uniform(-0.3, 0.0, rng.poisson(0.3 * 5.0))
        t_resp = rng.uniform(0.04, 0.25, rng.poisson(0.21 * 35.0))
        t_post = rng.uniform(0.25, 0.6, rng.poisson(0.35 * 8.0))
        spk_rel = np.sort(np.concatenate([t_base, t_resp, t_post]))
        all_spikes.extend(spk_rel + t_start)
        ax1.vlines(spk_rel * 1000, t_idx, t_idx + 0.8, color=ctx.c_dark, lw=style.LW_THIN)

    ax1.axvline(0, color=style.NEUTRAL, ls=":", lw=style.LW_THIN)
    ax1.set_ylabel("Trial index")
    style.panel_title(ax1, "A", f"Spike raster ({n_trials} trials)")
    ax1.set_ylim(-0.5, n_trials + 0.5)

    centers_ms, mean_rate, sem_rate = ctx.jnwb.raster_psth(
        np.asarray(all_spikes), trial_starts, win_ms=PSTH_WINDOW_MS, bin_ms=PSTH_BIN_MS)

    ax2.plot(centers_ms, mean_rate, color=style.SERIES[0], lw=style.LW, label="Mean rate")
    ax2.fill_between(centers_ms, mean_rate - sem_rate, mean_rate + sem_rate, color=style.SERIES[0],
                     alpha=0.35, lw=0, label="±1 SEM")
    ax2.axvline(0, color=style.NEUTRAL, ls=":", lw=style.LW_THIN)
    ax2.set_ylim(0, float(np.max(mean_rate + sem_rate)) * 1.45)
    ax2.set_xlabel("Time relative to onset (ms)")
    ax2.set_ylabel("Firing rate (Hz)")
    style.panel_title(ax2, "B", f"PSTH (jnwb.raster_psth, Δ = {PSTH_BIN_MS:.0f} ms, right-open bins)")
    ax2.legend(frameon=False, loc="upper right", ncol=2)

    fig.tight_layout()
    ctx.sample(n_trials, "trials")
    ctx.save(fig, "fig02_raster_psth.png")
    plt.close(fig)


def fig03_onset(ctx: FigureContext | None = None):
    """Figure 3: Causal exponential smoothing and bounded onset latency fit."""
    ctx = resolve_context(ctx)
    fig, ax = plt.subplots(figsize=(style.NARROW_WIDTH, 4.0), dpi=style.DPI)

    rng = ctx.rng                   (7)
    bin_ms = 5.0
    smooth_tau_ms = 25.0
    t = np.arange(-150.0, 400.0, bin_ms)
    t0_true = 85.0
    tau_true = 30.0
    true_rate = 6.0 + 24.0 * np.where(t >= t0_true, 1.0 - np.exp(-(t - t0_true) / tau_true), 0.0)
    noisy_rate = np.maximum(0, true_rate + rng.normal(0, 3.0, len(t)))

    smoothed = ctx.jnwb.causal_exp_smooth(noisy_rate, bin_ms=bin_ms, tau_ms=smooth_tau_ms)
    fit = ctx.jnwb.fit_exponential_onset(t, smoothed, t0_bounds_ms=(0.0, 250.0))
    pred = ctx.jnwb.onset_model(t, fit["t0"], fit["tau"], fit["amplitude"], fit["baseline"])

    ax.scatter(t, noisy_rate, color=ctx.c_light_gray, s=10, label="Simulated noisy rate", zorder=2)
    ax.plot(t, smoothed, color=style.VARIABLE["smoothed"], lw=style.LW,
            label=f"Causal filter (tau = {smooth_tau_ms:.0f} ms, no backward leakage)", zorder=3)
    ax.plot(t, pred, color=style.VARIABLE["fitted"], lw=style.LW_THICK,
            label=f"Bounded fit: t0 = {fit['t0']:.1f} ms, tau = {fit['tau']:.1f} ms "
                  f"(R² = {fit['r2']:.2f})", zorder=4)
    # The two onsets differ by line style as well as color (long dashes against dots), and each
    # is named beside its line, so neither the color nor the legend is needed to tell them apart.
    ax.axvline(fit["t0"], color=style.VARIABLE["fitted"], ls=(0, (6, 3)), lw=style.LW_THIN, zorder=1)
    ax.axvline(t0_true, color=style.VARIABLE["truth"], ls=":", lw=style.LW,
               label=f"Ground truth (t0 = {t0_true:.0f} ms, tau = {tau_true:.0f} ms)", zorder=1)
    top = ax.get_xaxis_transform()
    ax.text(t0_true - 6.0, 0.97, f"true onset\n{t0_true:.0f} ms", transform=top,
            ha="right", va="top", fontsize=style.SMALL, color=ctx.c_dark)
    ax.text(fit["t0"] + 6.0, 0.97, f"fitted onset\n{fit['t0']:.1f} ms", transform=top,
            ha="left", va="top", fontsize=style.SMALL, color=ctx.c_dark)

    ax.set_ylim(0, float(np.max(noisy_rate)) * 1.22)
    ax.set_xlabel("Time (ms)")
    ax.set_ylabel("Firing rate (Hz)")
    ax.set_title("Causality-bounded onset latency fit\n(jnwb.fit_exponential_onset)", pad=8)
    ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(0.0, -0.2), ncol=1)

    fig.tight_layout()
    ctx.sample(1, "signals")
    ctx.save(fig, "fig03_onset_fitting.png")
    plt.close(fig)


#: Chance AUC: an uninformative score ranks a random positive above a random negative half the
#: time. F1 has no such constant, so no chance line is drawn for it.
AUC_CHANCE = 0.5


def fig07_decoding(ctx: FigureContext | None = None):
    """Figure 7: Population decoding with nested CV and majority baseline."""
    ctx = resolve_context(ctx)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 5.8), dpi=style.DPI)

    rng = ctx.rng                   (21)
    n_trials = 80
    n_feat = 10
    n_splits = 5
    labels = np.array([0] * 40 + [1] * 40)
    # Signal in feature 0 and 1
    X = rng.normal(0, 1.0, (n_trials, n_feat))
    X[labels == 1, :2] += 0.95

    res = ctx.jnwb.nested_cv_linear_svm(X, labels, n_splits=n_splits)
    fold_accs = res["fold_accuracies"]
    mean_acc = res["accuracy"]
    base_acc = res["majority_baseline_accuracy"]

    # Panel A: Fold Accuracies vs Baseline
    ax1.bar(range(1, len(fold_accs) + 1), fold_accs * 100, color=style.SERIES[0], width=0.5,
            edgecolor=ctx.c_dark, lw=style.EDGE)
    ax1.axhline(mean_acc * 100, color=style.SERIES[3], ls="-", lw=style.LW,
                label=f"Outer-CV mean ({mean_acc * 100:.1f}%)")
    ax1.axhline(base_acc * 100, color=style.VARIABLE["baseline"], ls="--", lw=style.LW_THIN,
                label=f"Majority baseline ({base_acc * 100:.1f}%)")
    ax1.set_xlabel("Outer CV fold")
    ax1.set_ylabel("Decoding accuracy (%)")
    # Accuracy cannot pass 100%, so the band above it is free for the legend.
    ax1.set_ylim(0, 135)
    ax1.set_yticks(range(0, 101, 20))
    style.panel_title(ax1, "A", "Outer-fold accuracy\n(jnwb.nested_cv_linear_svm)")
    ax1.legend(frameon=False, loc="upper right")

    # Panel B: the out-of-fold AUC and F1 the decoder returns. The result carries no decision
    # scores, so no ROC curve can be drawn from it.
    scores = [res["auc"], res["f1"]]
    ax2.bar([0, 1], scores, color=style.SERIES[0], width=0.5, edgecolor=ctx.c_dark,
            lw=style.EDGE)
    for i, value in enumerate(scores):
        ax2.annotate(f"{value:.2f}", (i, value), xytext=(0, 3), textcoords="offset points",
                     ha="center", va="bottom", fontsize=style.SMALL)
    ax2.hlines(AUC_CHANCE, -0.4, 0.4, color=style.NEUTRAL, ls=":", lw=style.LW_THIN,
               label=f"Chance AUC ({AUC_CHANCE:.2f})")
    ax2.set_xticks([0, 1])
    ax2.set_xticklabels(["AUC", "F1"])
    ax2.set_ylim(0, 1.3)
    ax2.set_yticks(np.linspace(0.0, 1.0, 6))
    ax2.set_ylabel("Out-of-fold score")
    style.panel_title(ax2, "B", "Out-of-fold AUC and F1\n(pooled over the outer folds)")
    ax2.legend(frameon=False, loc="upper right")

    fig.tight_layout()
    ctx.sample(n_trials, "trials")
    ctx.save(fig, "fig07_population_decoding.png")
    plt.close(fig)


#: fig08's number of sign-flip draws, for the drawn null and for the p-value.
N_DRAWS = 2000
NULL_QUANTILE = 95.0


def fig08_permutation(ctx: FigureContext | None = None):
    """Figure 8: Within-pair sign-flip null distribution and a one-sided p-value."""
    ctx = resolve_context(ctx)
    fig, ax = plt.subplots(figsize=(style.NARROW_WIDTH, 3.6), dpi=style.DPI)

    rng = ctx.rng                   (101)
    n = 60
    # Paired firing rates (Hz) under two conditions, with a true positive difference
    effect = rng.normal(0.18, 0.45, n)
    rate_b = rng.normal(10.0, 2.0, n)
    rate_a = rate_b + effect
    diffs = rate_a - rate_b

    # The null: condition labels exchanged within each pair, which flips that pair's sign
    values = np.concatenate([rate_a, rate_b])
    labels = np.repeat([1, 0], n)
    pairs = np.tile(np.arange(n), 2)
    null = np.empty(N_DRAWS)
    for i in range(N_DRAWS):
        swapped = ctx.jnwb.permute_labels(labels, groups=pairs, scheme="within_group", rng=rng)
        null[i] = np.where(swapped == 1, 1.0, -1.0) @ values / n
    observed, p_value, _ = ctx.jnwb.exact_sign_flip(diffs, alternative="greater", n_mc=N_DRAWS, rng=rng)

    ax.hist(null, bins=35, color=ctx.c_light_gray, edgecolor="none", density=True,
            label="Sign-flip null (labels exchanged within pairs)")
    ax.axvline(observed, color=style.VARIABLE["observed"], lw=style.LW_THICK,
               label=f"Observed mean difference ({style.num(observed, '.3f')} Hz)")
    ax.axvline(np.percentile(null, NULL_QUANTILE), color=style.SERIES[0], ls="--", lw=style.LW_THIN,
               label=f"{NULL_QUANTILE:.0f}th percentile of the null")
    top = ax.get_ylim()[1]
    ax.set_ylim(0, top * 1.45)
    ax.annotate(f"one-sided\nMonte Carlo\np = {p_value:.4f}", xy=(observed, top * 1.2),
                xytext=(-6, 0), textcoords="offset points", ha="right", va="center",
                fontsize=style.SMALL, fontweight="bold", color=ctx.c_dark)

    ax.set_xlabel("Mean paired difference (Hz)")
    ax.set_ylabel("Probability density (1/Hz)")
    ax.set_title("Paired sign-flip null\n(jnwb.exact_sign_flip, jnwb.permute_labels)", pad=8)
    ax.legend(frameon=False, loc="upper left")

    fig.tight_layout()
    ctx.sample(n, "pairs")
    ctx.save(fig, "fig08_permutation_null.png")
    plt.close(fig)


#: filter's tau and the Gaussian's sigma, in ms.
FIG14_BIN_MS = 1.0
FIG14_ONSET_MS = 100.0
FIG14_BASE_HZ = 5.0
FIG14_PLATEAU_HZ = 40.0
FIG14_TAU_MS = 50.0
FIG14_SIGMA_MS = 20.0


def _first_rise(t, y, level):
    """The time a rising trace first reaches `level`, interpolated between the two bins it crosses."""
    i = int(np.argmax(y >= level))
    assert i > 0 and y[i] >= level, "the trace never rises to the level"
    return float(np.interp(level, y[i - 1:i + 1], t[i - 1:i + 1]))


def fig14_causal_vs_gaussian_step(ctx: FigureContext | None = None):
    """Figure 14: A noiseless rate step smoothed causally and with a symmetric Gaussian kernel."""
    ctx = resolve_context(ctx)
    fig, ax = plt.subplots(figsize=(style.NARROW_WIDTH, 4.0), dpi=style.DPI)

    t = np.arange(-200.0, 400.0, FIG14_BIN_MS)
    rate = np.where(t >= FIG14_ONSET_MS, FIG14_PLATEAU_HZ, FIG14_BASE_HZ)
    causal = ctx.jnwb.causal_exp_smooth(rate, bin_ms=FIG14_BIN_MS, tau_ms=FIG14_TAU_MS)
    gauss = ctx.jnwb.gaussian_smooth_rate(rate, bin_ms=FIG14_BIN_MS, sigma_ms=FIG14_SIGMA_MS)

    step = FIG14_PLATEAU_HZ - FIG14_BASE_HZ
    half, tenth = FIG14_BASE_HZ + 0.5 * step, FIG14_BASE_HZ + 0.1 * step
    causal_half = _first_rise(t, causal, half)
    gauss_half = _first_rise(t, gauss, half)
    gauss_tenth = _first_rise(t, gauss, tenth)
    causal_delay = causal_half - FIG14_ONSET_MS
    gauss_lead = FIG14_ONSET_MS - gauss_tenth

    ax.plot(t, rate, color=style.VARIABLE["truth"], ls=":", lw=style.LW,
            label=f"Noiseless step, onset {FIG14_ONSET_MS:.0f} ms")
    ax.plot(t, causal, color=style.VARIABLE["smoothed"], lw=style.LW,
            label=f"Causal, tau = {FIG14_TAU_MS:.0f} ms: 50% crossing "
                  f"{style.num(causal_delay, '+.1f')} ms after onset")
    ax.plot(t, gauss, color=style.SERIES[0], ls="--", lw=style.LW,
            label=f"Gaussian, sigma = {FIG14_SIGMA_MS:.0f} ms: 10% rise "
                  f"{gauss_lead:.1f} ms before onset")
    # The 50% crossings and the Gaussian's 10% rise, marked on their curves, against the onset.
    ax.axvline(FIG14_ONSET_MS, color=style.NEUTRAL, lw=style.LW_THIN)
    ax.scatter([causal_half, gauss_half, gauss_tenth], [half, half, tenth], s=24, zorder=4,
               c=[style.VARIABLE["smoothed"], style.SERIES[0], style.SERIES[0]],
               edgecolors=ctx.c_dark, linewidths=style.EDGE)
    ax.text(FIG14_ONSET_MS + 3.0, 0.97, "true onset", transform=ax.get_xaxis_transform(),
            ha="left", va="top", fontsize=style.SMALL, color=ctx.c_dark)

    ax.set_ylim(0.0, FIG14_PLATEAU_HZ * 1.45)
    ax.set_xlabel("Time (ms)")
    ax.set_ylabel("Firing rate (Hz)")
    ax.set_title("Smoothing a noiseless rate step\n"
                 "(jnwb.causal_exp_smooth, jnwb.gaussian_smooth_rate)", pad=8)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2))

    fig.tight_layout()
    ctx.sample(1, "signals")
    ctx.save(fig, "fig14_causal_vs_gaussian_step.png")
    plt.close(fig)


#: fig15's LFP: its frequency, duration and sampling rate. The locked unit's preferred phase in
#: radians, its concentration and its spike count; the uniform control has the same spike count.
FIG15_LFP_HZ = 10.0
FIG15_SECONDS = 60.0
FIG15_FS = 1000.0
FIG15_MU = np.pi / 4
FIG15_KAPPA = 2.0
FIG15_N_SPIKES = 400
FIG15_BINS = 18
FIG15_SEED = 15


def _spike_phases(spike_times, lfp_phase, lfp_timestamps):
    """The LFP phase at each spike, interpolated through its unit vector as phase_locking_index does."""
    cos_phase = np.interp(spike_times, lfp_timestamps, np.cos(lfp_phase))
    sin_phase = np.interp(spike_times, lfp_timestamps, np.sin(lfp_phase))
    return np.arctan2(sin_phase, cos_phase)


def _phase_panel(ax, letter: str, name: str, result: dict, ppc: float, ctx: FigureContext):
    """A polar histogram of spike phases, with the preferred phase and the statistics its result returns."""
    edges = np.linspace(-np.pi, np.pi, FIG15_BINS + 1)
    centers = (edges[:-1] + edges[1:]) / 2
    counts = result["phase_hist"]
    top = float(counts.max()) * 1.2
    ax.bar(centers, counts, width=2 * np.pi / FIG15_BINS, color=style.SERIES[0], edgecolor=ctx.c_dark,
           lw=style.EDGE)
    ax.plot([result["preferred_phase"]] * 2, [0.0, top], color=style.SERIES[1], ls="--", lw=style.LW)
    ax.set_rlim(0.0, top)
    ax.set_yticklabels([])  # the radius is the spike count of one 20-degree bin; no radial scale
    ax.grid(True, color=style.NEUTRAL, linewidth=style.EDGE)
    style.panel_title(ax, letter, f"{name}, {result['n_spikes']} spikes\n(jnwb.phase_locking_index)")
    ax.legend(handles=[
        Line2D([], [], color=style.SERIES[1], ls="--", lw=style.LW,
               label=f"Preferred phase {style.num(result['preferred_phase'], '.2f')} rad"),
        Patch(visible=False, label=f"Rayleigh z = {style.num(result['rayleigh_z'], '.1f')}"),
        Patch(visible=False, label=f"PPC = {style.num(ppc, '.3f')} (jnwb.pairwise_phase_consistency)"),
    ], frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.12))


def fig15_spike_phase_locking(ctx: FigureContext | None = None):
    """Figure 15: Spike phases against a 10 Hz LFP, for a phase-locked unit and a uniform control."""
    ctx = resolve_context(ctx)
    fig = plt.figure(figsize=(style.NARROW_WIDTH, 6.8), dpi=style.DPI)
    ax1 = fig.add_subplot(2, 1, 1, projection="polar")
    ax2 = fig.add_subplot(2, 1, 2, projection="polar")

    rng = ctx.rng                   (FIG15_SEED)
    n_cycles = int(FIG15_SECONDS * FIG15_LFP_HZ)
    # A spike in cycle k at LFP phase phi sits at (k + phi / 2 pi) / f, so its LFP phase is phi.
    cycle = rng.integers(0, n_cycles, FIG15_N_SPIKES)
    phi = np.mod(rng.vonmises(FIG15_MU, FIG15_KAPPA, FIG15_N_SPIKES), 2 * np.pi)
    locked_times = np.sort((cycle + phi / (2 * np.pi)) / FIG15_LFP_HZ)
    uniform_cycle = rng.integers(0, n_cycles, FIG15_N_SPIKES)
    uniform_times = np.sort((uniform_cycle + rng.uniform(0.0, 1.0, FIG15_N_SPIKES)) / FIG15_LFP_HZ)

    lfp_timestamps = np.arange(int(FIG15_SECONDS * FIG15_FS)) / FIG15_FS
    lfp_phase = np.angle(np.exp(2j * np.pi * FIG15_LFP_HZ * lfp_timestamps))
    locked = ctx.jnwb.phase_locking_index(locked_times, lfp_phase, lfp_timestamps, n_bins=FIG15_BINS)
    control = ctx.jnwb.phase_locking_index(uniform_times, lfp_phase, lfp_timestamps, n_bins=FIG15_BINS)
    ppc_locked = ctx.jnwb.pairwise_phase_consistency(_spike_phases(locked_times, lfp_phase, lfp_timestamps))
    ppc_control = ctx.jnwb.pairwise_phase_consistency(_spike_phases(uniform_times, lfp_phase, lfp_timestamps))
    # PPC must read the phases phase_locking_index binned; a drift in either copy fails here.
    for times, result in ((locked_times, locked), (uniform_times, control)):
        phases = _spike_phases(times, lfp_phase, lfp_timestamps)
        hist = np.histogram(phases, bins=FIG15_BINS, range=(-np.pi, np.pi))[0]
        assert np.array_equal(hist, result["phase_hist"]), "fig15's phases differ from the library's"

    _phase_panel(ax1, "A", "Phase-locked unit", locked, ppc_locked, ctx)
    _phase_panel(ax2, "B", "Uniform-phase control", control, ppc_control, ctx)

    fig.tight_layout()
    ctx.sample(FIG15_N_SPIKES, "spikes")
    ctx.save(fig, "fig15_spike_phase_locking.png")
    plt.close(fig)


#: fig16's simulated conditions: the sampling rate, the epoch start in ms, the sample count, the
#: frequency grid and the trials per condition. Condition B alone carries a 30 Hz burst from 200 to
#: 400 ms. The caption names the permutation count and alpha.
FIG16_FS = 500.0
FIG16_START_MS = -200.0
FIG16_N = 500
FIG16_FREQS = np.arange(8.0, 61.0, 2.0)
FIG16_TRIALS = 20
FIG16_CYCLES = 5.0
FIG16_TAIL = "both"
FIG16_PLANT_HZ = 30.0
FIG16_PLANT_MS = (200.0, 400.0)
FIG16_PLANT_AMP = 1.2
FIG16_THRESHOLD = 2.5
FIG16_PERMUTATIONS = 1000
FIG16_ALPHA = 0.05
FIG16_SEED = 16
FIG16_PERM_SEED = 160
_FIG16_CACHE: dict[str, tuple[np.ndarray, np.ndarray, dict]] = {}


def fig16_cluster_permutation(ctx: FigureContext | None = None):
    """Figure 16: A planted time-frequency difference and the significant cluster that tests it."""
    ctx = resolve_context(ctx)
    fig, ax = plt.subplots(figsize=(style.NARROW_WIDTH, 3.8), dpi=style.DPI)

    rng = ctx.rng                   (FIG16_SEED)
    perm_rng = ctx.rng              (FIG16_PERM_SEED)
    t_ms = FIG16_START_MS + np.arange(FIG16_N) * 1000.0 / FIG16_FS
    if isinstance(ctx.jnwb, types.ModuleType) and "data" in _FIG16_CACHE:
        power_a, power_b, result = _FIG16_CACHE["data"]
    else:
        burst = (t_ms >= FIG16_PLANT_MS[0]) & (t_ms <= FIG16_PLANT_MS[1])
        cond_a = rng.normal(0.0, 1.0, (FIG16_TRIALS, FIG16_N))
        cond_b = rng.normal(0.0, 1.0, (FIG16_TRIALS, FIG16_N))
        cond_b[:, burst] += FIG16_PLANT_AMP * np.sin(2 * np.pi * FIG16_PLANT_HZ * t_ms[burst] / 1000.0)
        power_a = ctx.jnwb.complex_tfr(cond_a, fs=FIG16_FS, freqs_hz=FIG16_FREQS, n_cycles=FIG16_CYCLES).power
        power_b = ctx.jnwb.complex_tfr(cond_b, fs=FIG16_FS, freqs_hz=FIG16_FREQS, n_cycles=FIG16_CYCLES).power

        result = ctx.jnwb.cluster_permutation_test(
            power_b, power_a, paired=False, threshold=FIG16_THRESHOLD, n_permutations=FIG16_PERMUTATIONS,
            tail=FIG16_TAIL, rng=perm_rng)
        if isinstance(ctx.jnwb, types.ModuleType):
            _FIG16_CACHE["data"] = (power_a, power_b, result)
    significant = [c for c in result["clusters"] if c["p_value"] < FIG16_ALPHA]
    assert len(significant) == 1, f"fig16 must hold one significant cluster; it holds {len(significant)}"
    cluster = significant[0]

    diff = power_b.mean(axis=0) - power_a.mean(axis=0)
    limit = float(np.abs(diff).max())
    mesh = ax.pcolormesh(t_ms, FIG16_FREQS, diff, cmap="RdBu_r", vmin=-limit, vmax=limit, shading="auto")
    ax.contour(t_ms, FIG16_FREQS, cluster["mask"].astype(float), levels=[0.5],
               colors=[style.SERIES[2]], linewidths=style.LW_THIN)
    cbar = fig.colorbar(mesh, ax=ax, pad=0.02)
    cbar.set_label("Power difference, B minus A (a.u.²)")

    ax.set_xlabel("Time (ms)")
    ax.set_ylabel("Frequency (Hz)")
    ax.set_title("Cluster-based permutation test\n(jnwb.cluster_permutation_test)", pad=8)
    ax.legend(handles=[
        Line2D([], [], color=style.SERIES[2], lw=style.LW_THIN,
               label=f"Significant cluster, p = {cluster['p_value']:.3f} "
                     f"({FIG16_PERMUTATIONS} permutations)"),
        Patch(visible=False, label=f"Planted effect: {FIG16_PLANT_HZ:.0f} Hz in B, "
                                   f"{FIG16_PLANT_MS[0]:.0f}–{FIG16_PLANT_MS[1]:.0f} ms"),
    ], frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2))

    fig.tight_layout()
    ctx.sample(FIG16_TRIALS, "trials")
    ctx.save(fig, "fig16_cluster_permutation.png")
    plt.close(fig)


#: fig17's pair: the sampling rate, the length in samples, X's resonance frequency and pole radius,
#: the band summarized, the lag of X's drive on Y, its gain, the noise on Y, the highest frequency


#: fig19's two populations: conditions, units and samples; the shared pattern rides on a Gaussian
#: envelope, and each population also carries a private pattern and noise.
FIG19_SEED = 19
FIG19_N_COND = 12
FIG19_N_UNITS = 40
FIG19_N_SHARED = 2
FIG19_N_PRIVATE = 2
FIG19_N_SAMPLES = 120
FIG19_PEAK = 60
FIG19_ENVELOPE_SD = 12.0
FIG19_NOISE = 0.5
FIG19_PRIVATE_GAIN = 0.5
#: fig19's jRSA trace: the window and step in samples, the permutations per window, and the
#: percentiles that bound the null band.
FIG19_WINDOW = 20
FIG19_STEP = 10
FIG19_PERMUTATIONS = 1000
FIG19_BAND_PCT = (2.5, 97.5)


def _fig19_populations(ctx: FigureContext):
    """Two (conditions, units, samples) populations sharing one condition pattern while the envelope is up."""
    rng = ctx.rng                   (FIG19_SEED)
    t = np.arange(FIG19_N_SAMPLES)
    envelope = np.exp(-0.5 * ((t - FIG19_PEAK) / FIG19_ENVELOPE_SD) ** 2)
    shared = rng.standard_normal((FIG19_N_COND, FIG19_N_SHARED))
    populations = []
    for _ in range(2):
        private = rng.standard_normal((FIG19_N_COND, FIG19_N_PRIVATE))
        units_shared = rng.standard_normal((FIG19_N_UNITS, FIG19_N_SHARED))
        units_private = rng.standard_normal((FIG19_N_UNITS, FIG19_N_PRIVATE))
        drive = ((shared @ units_shared.T)[:, :, None] * envelope
                 + FIG19_PRIVATE_GAIN * (private @ units_private.T)[:, :, None])
        populations.append(drive + FIG19_NOISE * rng.standard_normal(drive.shape))
    return rng, populations


def _fig19_trace(populations, rng, ctx: FigureContext):
    """jrsa(metric='rsa') on each window, with the percentile band of its own permutation null."""
    starts = np.arange(0, FIG19_N_SAMPLES - FIG19_WINDOW + 1, FIG19_STEP)
    values, bands = [], []
    for start in starts:
        result = ctx.jnwb.jrsa(populations[0], populations[1], adim=-1, metric="rsa", null="iid",
                           window=(int(start), int(start) + FIG19_WINDOW),
                           permutations=FIG19_PERMUTATIONS, rng=rng, return_null=True)
        values.append(float(result.value))
        bands.append(np.percentile(result.null_distribution, FIG19_BAND_PCT))
    return starts, np.asarray(values), np.asarray(bands)


def fig19_rdms_and_jrsa(ctx: FigureContext | None = None):
    """Figure 19: RDMs of two synthetic populations that share a condition pattern, and a windowed jrsa trace against its null band."""
    ctx = resolve_context(ctx)
    fig = plt.figure(figsize=(style.NARROW_WIDTH, 8.6), dpi=style.DPI)
    grid = fig.add_gridspec(3, 2, height_ratios=[1.0, 1.0, 0.9], width_ratios=[1.0, 0.04])
    ax_a, ax_b = fig.add_subplot(grid[0, 0]), fig.add_subplot(grid[1, 0])
    cax = fig.add_subplot(grid[0:2, 1])
    ax_c = fig.add_subplot(grid[2, :])

    rng, populations = _fig19_populations(ctx)
    starts, values, bands = _fig19_trace(populations, rng, ctx)
    peak = int(np.argmax(values))
    start, stop = int(starts[peak]), int(starts[peak]) + FIG19_WINDOW
    windowed = [pop[:, :, start:stop].reshape(FIG19_N_COND, -1) for pop in populations]
    squares = [ctx.jnwb.rdm(x, metric="correlation", condensed=False) for x in windowed]
    vectors = [ctx.jnwb.rdm(x, metric="correlation", condensed=True) for x in windowed]
    rho, _ = ctx.jnwb.rdm_similarity(vectors[0], vectors[1], metric="spearman")
    # The trace's value at the peak window is the same comparison of the same two RDMs.
    assert np.isclose(rho, values[peak], rtol=1e-12, atol=0.0), (rho, values[peak])

    limit = max(float(square.max()) for square in squares)
    for ax, square, letter, name in zip((ax_a, ax_b), squares, ("A", "B"),
                                        ("Population 1", "Population 2")):
        image = ax.imshow(square, cmap="magma", vmin=0.0, vmax=limit, interpolation="nearest")
        ax.set_xlabel("Condition index")
        ax.set_ylabel("Condition index")
        ax.set_xticks(range(0, FIG19_N_COND, 2))
        ax.set_yticks(range(0, FIG19_N_COND, 2))
        style.panel_title(ax, letter, f"{name} RDM, samples {start}-{stop}\n(jnwb.rdm)")
    fig.colorbar(image, cax=cax).set_label("Correlation distance (dimensionless)")

    centers = starts + FIG19_WINDOW / 2
    width = FIG19_BAND_PCT[1] - FIG19_BAND_PCT[0]
    ax_c.fill_between(centers, bands[:, 0], bands[:, 1], color=style.NEUTRAL, alpha=0.35, lw=0,
                      label=f"{width:.0f}% null band, {FIG19_PERMUTATIONS} permutations")
    ax_c.axhline(0.0, color=style.NEUTRAL, ls=":", lw=style.LW_THIN)
    ax_c.plot(centers, values, color=style.SERIES[0], marker="o", lw=style.LW,
              label=f"jRSA value, peak rho = {style.num(values[peak], '.2f')}")
    ax_c.set_xlabel("Window center (sample index)")
    ax_c.set_ylabel("Spearman rho (dimensionless)")
    style.panel_title(ax_c, "C", "Windowed jRSA (metric 'rsa', null 'iid')\nagainst its null band (jnwb.jrsa)")
    ax_c.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2)

    fig.tight_layout()
    ctx.sample(FIG19_N_COND, "conditions")
    ctx.save(fig, "fig19_rdms_and_jrsa.png")
    plt.close(fig)


#: fig21 reads the open-data tutorial's analysis: the script's `analyze()`, loaded by path because its
#: name starts with a digit. The figure and the page show one analysis, not two.
OPEN_DATA_SCRIPT = REPO_ROOT / "examples" / "tutorials" / "09_open_data.py"


def _open_data_run(ctx: FigureContext):
    """The tutorial's analysis, run through this module's `jnwb`, so the figure records the calls it makes."""
    spec = importlib.util.spec_from_file_location("_open_data_tutorial", OPEN_DATA_SCRIPT)
    tutorial = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = tutorial  # the script's dataclass looks its module up while it loads
    spec.loader.exec_module(tutorial)
    tutorial.jnwb = ctx.jnwb
    return tutorial, tutorial.analyze(tutorial.EXCERPT)


def fig21_open_data_psth_db(ctx: FigureContext | None = None):
    """Figure 21: Empirical. PSTH of good cortical units by layer and high-gamma power by depth, from the DANDI 000253 excerpt."""
    ctx = resolve_context(ctx)
    fig, (ax_a, ax_b) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 5.8), dpi=style.DPI)

    tutorial, res = _open_data_run(ctx)
    t_ms = res["psth"]["t_ms"]
    for color, (where, layer) in zip(style.SERIES, res["psth"]["layers"].items()):
        ax_a.plot(t_ms, layer["rate_hz"], color=color, lw=style.LW, label=f"{where} (n={layer['n_units']})")
        ax_a.annotate(where, (t_ms[-1], layer["rate_hz"][-1]), xytext=(4, 0), textcoords="offset points",
                      va="center", fontsize=style.SMALL, color=ctx.c_dark)
    lo_ms, hi_ms = 1e3 * np.asarray(tutorial.POST_S)  # the grating on screen, as the tutorial names it
    ax_a.axvspan(lo_ms, hi_ms, color=ctx.c_highlight, alpha=0.4, zorder=0, lw=0)
    ax_a.set(xlabel="Time from grating onset (ms)", ylabel="Rate (Hz)")
    style.panel_title(ax_a, "A", "PSTH of good units by layer\n(jnwb.raster_psth)")
    ax_a.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2)

    lf = res["lfp"]
    ax_b.plot(lf["db"], lf["depth_um"], color=style.SERIES[0], linestyle="none", marker="o", ms=5)
    for db, depth, where in zip(lf["db"], lf["depth_um"], lf["location"]):
        ax_b.annotate(where, (db, depth), xytext=(6, 0), textcoords="offset points", va="center",
                      fontsize=style.SMALL, color=ctx.c_dark)
    ax_b.axvline(0.0, color=style.NEUTRAL, lw=style.LW_THIN)
    low, high = ctx.jnwb.CANONICAL_BANDS["high_gamma"]
    ax_b.set(xlabel=f"{low:.0f}–{high:.0f} Hz power, grating vs gray (dB)", ylabel="Contact position on probe (µm)")
    style.panel_title(ax_b, "B", "LFP band power by depth\n(jnwb.aggregate_to_db)")

    fig.tight_layout()
    ctx.sample(sum(layer["n_units"] for layer in res["psth"]["layers"].values()), "units")
    ctx.save(fig, "fig21_open_data_psth_db.png")
    plt.close(fig)


#: fig24 to fig26 draw the seeded inputs of tutorials 05 to 07, in the order each script draws them,
#: and call the same public functions. Each figure's numbers are printed from its own results.
FIG24_PERMUTATIONS = 100


def fig24_statistics_groups_cluster(ctx: FigureContext | None = None):
    """Figure 24: Synthetic. Two groups of trial rates with the bootstrap interval of their difference, and a cluster permutation test over time bins, from the statistics tutorial."""
    ctx = resolve_context(ctx)
    fig, (ax_a, ax_b) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 5.8), dpi=style.DPI)

    rng = ctx.rng                   (42)
    group_a = rng.normal(loc=12.0, scale=2.5, size=30)
    group_b = rng.normal(loc=15.0, scale=2.5, size=30)
    comp = StatisticalAnalysis.exploratory_compare(group_a, group_b)
    StatisticalAnalysis.bootstrap_ci(group_b, n_bootstrap=1000, rng=rng)
    ctx.jnwb.permute_labels(np.array(["condA"] * 30 + ["condB"] * 30), scheme="global", rng=rng)
    time_a = rng.normal(loc=0.0, size=(15, 50))
    time_b = rng.normal(loc=0.0, size=(15, 50))
    time_b[:, 20:30] += 1.5
    clust = ctx.jnwb.cluster_permutation_test(time_a, time_b, n_permutations=FIG24_PERMUTATIONS, rng=rng)
    assert clust["clusters"], "fig24 must hold the injected cluster"
    best = clust["clusters"][0]

    diff = float(np.mean(group_a) - np.mean(group_b))
    ci_lo, ci_hi = comp["mean_diff_ci"]["bootstrap_ci"]
    assert ci_lo <= diff <= ci_hi, "the library's interval must cover A minus B, its sign convention"
    for x, values, color in ((0, group_a, style.SERIES[0]), (1, group_b, style.SERIES[1])):
        ax_a.scatter(np.full(values.size, x), values, s=12, color=color, alpha=0.7, edgecolors="none")
        ax_a.hlines(values.mean(), x - 0.25, x + 0.25, color=color, lw=style.LW)
    ax_a.set_xticks([0, 1], ["Group A", "Group B"])
    ax_a.set_ylabel("Trial rate (Hz)")
    style.panel_title(ax_a, "A", "Trial rates by group, with the difference\nand its bootstrap interval")
    ax_a.legend(handles=[Patch(visible=False, label=f"Difference A − B = {style.num(diff, '.2f')} Hz; 95% "
                                                    f"bootstrap interval [{style.num(ci_lo, '.2f')}, "
                                                    f"{style.num(ci_hi, '.2f')}] Hz")],
                frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2))

    bins = np.arange(time_a.shape[1])
    ax_b.plot(bins, time_a.mean(axis=0), color=style.SERIES[0], lw=style.LW, label="Condition A mean")
    ax_b.plot(bins, time_b.mean(axis=0), color=style.SERIES[1], lw=style.LW, label="Condition B mean")
    low, high = ax_b.get_ylim()
    ax_b.fill_between(bins, low, high, where=np.asarray(best["mask"], dtype=bool), color=ctx.c_highlight,
                      alpha=0.4, lw=0, label=f"Cluster, p = {best['p_value']:.3f} "
                                             f"({FIG24_PERMUTATIONS} permutations)")
    ax_b.set_xlabel("Time bin (index)")
    ax_b.set_ylabel("Mean value (a.u.)")
    style.panel_title(ax_b, "B", "Cluster permutation test\n(jnwb.cluster_permutation_test)")
    ax_b.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=1)

    fig.tight_layout()
    ctx.sample(group_a.size, "trials per group")
    ctx.save(fig, "fig24_statistics_groups_cluster.png")
    plt.close(fig)


def fig26_ensembles_rdm_decoding(ctx: FigureContext | None = None):
    """Figure 26: Synthetic. An RDM, the second-order similarity of two RDMs, and nested cross-validated decoding, from the ensembles tutorial's patterns."""
    ctx = resolve_context(ctx)
    fig, (ax_a, ax_b, ax_c) = plt.subplots(3, 1, figsize=(style.NARROW_WIDTH, 7.8), dpi=style.DPI,
                                           gridspec_kw={"height_ratios": [1.0, 1.0, 1.2]})

    rng = ctx.rng                   (42)
    n_conditions, n_units = 6, 30
    patterns_v1 = rng.normal(loc=1.0, scale=0.5, size=(n_conditions, n_units))
    patterns_v2 = patterns_v1 + 0.3 * rng.normal(size=(n_conditions, n_units))
    # The two draws below are unused; they stay so that X keeps its rng stream.
    rng.normal(size=(n_conditions, n_units, 10))
    rng.normal(size=(n_conditions, n_units, 10))
    X = rng.normal(size=(40, n_units))
    X[:20, :5] += 0.8
    y = np.array([0] * 20 + [1] * 20)

    square = ctx.jnwb.rdm(patterns_v1, metric="correlation", condensed=False)
    vec1 = ctx.jnwb.rdm(patterns_v1, metric="correlation", condensed=True)
    vec2 = ctx.jnwb.rdm(patterns_v2, metric="correlation", condensed=True)
    rho, _ = ctx.jnwb.rdm_similarity(vec1, vec2, metric="spearman")
    cv = ctx.jnwb.nested_cv_linear_svm(X, y, n_splits=3)

    image = ax_a.imshow(square, cmap="magma", vmin=0.0, vmax=float(square.max()), interpolation="nearest")
    ax_a.set_xlabel("Condition index")
    ax_a.set_ylabel("Condition index")
    fig.colorbar(image, ax=ax_a, fraction=0.046).set_label("Distance (dimensionless)")
    style.panel_title(ax_a, "A", "RDM, pattern set 1\n(jnwb.rdm)")

    ax_b.scatter(vec1, vec2, color=style.SERIES[0], s=14, edgecolors="none")
    ax_b.set_xlabel("Pair distance, set 1 (dimensionless)")
    ax_b.set_ylabel("Pair distance, set 2 (dimensionless)")
    style.panel_title(ax_b, "B", "Second-order similarity\n(jnwb.rdm_similarity)")
    ax_b.legend(handles=[Patch(visible=False, label=f"Spearman rho = {rho:.2f}")],
                frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2))

    folds = np.asarray(cv["fold_accuracies"]) * 100
    ax_c.bar(range(1, folds.size + 1), folds, color=style.SERIES[0], width=0.5, edgecolor=ctx.c_dark, lw=style.EDGE)
    ax_c.axhline(cv["accuracy"] * 100, color=style.SERIES[3], lw=style.LW,
                 label=f"Outer-CV mean ({cv['accuracy'] * 100:.1f}%)")
    ax_c.axhline(cv["majority_baseline_accuracy"] * 100, color=style.VARIABLE["baseline"], ls="--",
                 lw=style.LW_THIN, label=f"Majority baseline ({cv['majority_baseline_accuracy'] * 100:.1f}%)")
    ax_c.set_ylim(0, 135)
    ax_c.set_yticks(range(0, 101, 20))
    ax_c.set_xlabel("Outer CV fold")
    ax_c.set_ylabel("Decoding accuracy (%)")
    style.panel_title(ax_c, "C", "Outer-fold accuracy\n(jnwb.nested_cv_linear_svm)")
    ax_c.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=1)

    fig.tight_layout()
    ctx.sample(n_units, "units")
    ctx.save(fig, "fig26_ensembles_rdm_decoding.png")
    plt.close(fig)


#: fig27's planted rate step: the seed, the trial count, the baseline and response rates in Hz,
#: the onset in ms, and the fit guards. The step is sustained to the window's end, so the trace
#: matches the plateau the onset model fits; the tolerance and R² floor sit far from the measured


#: error (3.1 ms) and R² (0.99).
FIG27_SEED = 11
FIG27_N_TRIALS = 80
FIG27_BASE_HZ = 6.0
FIG27_RESP_HZ = 60.0
FIG27_T0_MS = 80.0
FIG27_TOL_MS = 15.0
FIG27_MIN_R2 = 0.8


def fig27_spiking_psth_onset(ctx: FigureContext | None = None):
    """Figure 27: Synthetic. The raster and PSTH of Poisson spikes with a planted rate step, the
    causal smoothing and the exponential onset fit of the spiking tutorial, with the fit over the
    data."""
    ctx = resolve_context(ctx)
    fig, (ax_a, ax_b) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 5.2), sharex=True, dpi=style.DPI,
                                     gridspec_kw={"height_ratios": [1.2, 1]})

    rng = ctx.rng                   (FIG27_SEED)
    onsets = np.arange(FIG27_N_TRIALS) * 1.5
    t0_s = FIG27_T0_MS / 1000.0
    relatives, trains = [], []
    for start in onsets:
        base = rng.uniform(-0.1, t0_s, rng.poisson(FIG27_BASE_HZ * (t0_s + 0.1)))
        resp = rng.uniform(t0_s, 0.4, rng.poisson(FIG27_RESP_HZ * (0.4 - t0_s)))
        rel = np.sort(np.concatenate([base, resp]))
        relatives.append(rel)
        trains.extend(rel + start)
    trains = np.asarray(trains)

    for idx, rel in enumerate(relatives):
        ax_a.vlines(rel * 1000, idx, idx + 0.8, color=ctx.c_dark, lw=style.LW_THIN)
    ax_a.axvline(0, color=style.NEUTRAL, ls=":", lw=style.LW_THIN)
    ax_a.set_ylim(-0.5, FIG27_N_TRIALS + 0.5)
    ax_a.set_ylabel("Trial index")
    style.panel_title(ax_a, "A", f"Spike raster ({FIG27_N_TRIALS} trials)")

    # The PSTH, smoothing and fit are the calls the spiking tutorial draws with, on its window
    # and bin width.
    t_ms, rate_hz, sem_hz = ctx.jnwb.raster_psth(trains, onsets, win_ms=(-100.0, 400.0), bin_ms=10.0)
    smooth_hz = ctx.jnwb.causal_exp_smooth(rate_hz, bin_ms=10.0, tau_ms=25.0)
    fit = ctx.jnwb.fit_exponential_onset(t_ms, smooth_hz, t0_bounds_ms=(0.0, 200.0))
    assert abs(fit["t0"] - FIG27_T0_MS) <= FIG27_TOL_MS, "fig27 must recover the planted onset"
    assert fit["r2"] > FIG27_MIN_R2, "fig27 must hold a non-degenerate onset fit"
    pred = ctx.jnwb.onset_model(t_ms, fit["t0"], fit["tau"], fit["amplitude"], fit["baseline"])

    ax_b.plot(t_ms, rate_hz, color=style.VARIABLE["observed"], lw=style.LW, label="Mean rate")
    ax_b.fill_between(t_ms, rate_hz - sem_hz, rate_hz + sem_hz, color=style.VARIABLE["observed"],
                      alpha=0.35, lw=0, label="±1 SEM")
    ax_b.plot(t_ms, smooth_hz, color=style.VARIABLE["smoothed"], lw=style.LW,
              label="Causal smoothing (jnwb.causal_exp_smooth)")
    ax_b.plot(t_ms, pred, color=style.VARIABLE["fitted"], lw=style.LW_THICK,
              label=f"Onset fit: t0 = {style.num(fit['t0'], '.1f')} ms "
                    f"(R² = {style.num(fit['r2'], '.2f')})")
    ax_b.axvline(fit["t0"], color=style.VARIABLE["fitted"], ls=(0, (6, 3)), lw=style.LW_THIN)
    ax_b.axvline(FIG27_T0_MS, color=style.VARIABLE["truth"], ls=":", lw=style.LW,
                 label=f"Ground truth (t0 = {FIG27_T0_MS:.0f} ms)")
    ax_b.set_ylim(0, float(np.max(rate_hz + sem_hz)) * 1.3)
    ax_b.set_xlabel("Time relative to onset (ms)")
    ax_b.set_ylabel("Firing rate (Hz)")
    style.panel_title(ax_b, "B", "PSTH and onset fit\n(jnwb.raster_psth, jnwb.fit_exponential_onset)")
    ax_b.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.25), ncol=1)

    fig.tight_layout()
    ctx.sample(FIG27_N_TRIALS, "trials")
    ctx.save(fig, "fig27_spiking_psth_onset.png")
    plt.close(fig)


#: fig28's planted coupling: the shared rhythm, its lag on channel 1 in samples at 1000 Hz, the
#: record length, and the band the coupling is read in with its off-band control. The lag is a


#: 60 s blocks. A unit built to drift stops firing after 240 s; a contaminated unit carries 0.3 Hz of
#: spikes from a second source on top of its own; a flat unit has a trough of 4 µV.
FIG30_SEED = 3
FIG30_FS = 30000.0
FIG30_N_CONTACTS = 8
FIG30_N_SAMPLES = 82
FIG30_TROUGH_SAMPLE = 30
FIG30_SECONDS = 600.0
FIG30_BLOCK_S = 60.0
FIG30_REFRACTORY_MS = 2.0
FIG30_CENSORED_MS = 0.25
#: (peak contact, trough in µV, rate in Hz, kind) for each unit.
FIG30_UNITS = (
    (2, -90.0, 8.0, "clean"),
    (5, -60.0, 3.0, "clean"),
    (6, -40.0, 12.0, "drifts"),
    (3, -75.0, 6.0, "contaminated"),
    (4, -4.0, 5.0, "flat"),
)


def _unit_waveform(peak: int, trough_uv: float) -> np.ndarray:
    """A mean waveform, contacts by samples, in µV: a trough on the peak contact that spreads
    down the probe over 1.5 contacts, with a small positive hump after it."""
    t_ms = (np.arange(FIG30_N_SAMPLES) - FIG30_TROUGH_SAMPLE) / FIG30_FS * 1e3
    shape = -np.exp(-0.5 * (t_ms / 0.25) ** 2) + 0.35 * np.exp(-0.5 * ((t_ms - 0.8) / 0.4) ** 2)
    spread = np.exp(-np.abs(np.arange(FIG30_N_CONTACTS) - peak) / 1.5)
    return np.outer(spread, -shape) * trough_uv


def _refractory_train(rng, rate_hz: float, span_s: float) -> np.ndarray:
    """A Poisson spike train with a dead time of FIG30_REFRACTORY_MS after each spike, so that the
    train holds no violation of its own refractory period."""
    candidates = np.sort(rng.uniform(0.0, span_s, rng.poisson(1.5 * rate_hz * span_s)))
    kept, last = [], -np.inf
    for t in candidates:
        if t - last >= FIG30_REFRACTORY_MS / 1e3:
            kept.append(t)
            last = t
    return np.asarray(kept)


def fig30_unit_quality_waveforms(ctx: FigureContext | None = None):
    """Figure 30: Synthetic. Five made-up units: their mean waveforms down an eight-contact probe
    (A), and the presence ratio against the refractory contamination of each unit's spike train (B),
    from the unit-quality measures of the unit-quality example."""
    ctx = resolve_context(ctx)
    rng = ctx.rng                   (FIG30_SEED)
    waves = [_unit_waveform(peak, trough) for peak, trough, _, _ in FIG30_UNITS]
    trains = []
    for _, _, rate, kind in FIG30_UNITS:
        span = 240.0 if kind == "drifts" else FIG30_SECONDS
        times = _refractory_train(rng, rate, span)
        if kind == "contaminated":
            other = np.sort(rng.uniform(0.0, span, rng.poisson(0.3 * span)))
            times = np.sort(np.concatenate([times, other]))
        trains.append(times)
    blocks = np.column_stack([np.arange(0.0, FIG30_SECONDS, FIG30_BLOCK_S),
                              np.arange(FIG30_BLOCK_S, FIG30_SECONDS + FIG30_BLOCK_S, FIG30_BLOCK_S)])

    features = [ctx.jnwb.waveform_features(w, FIG30_FS) for w in waves]
    presence = [ctx.jnwb.presence_ratio(t, blocks) for t in trains]
    contamination = [ctx.jnwb.refractory_contamination(t, duration_s=FIG30_SECONDS,
                                                   refractory_ms=FIG30_REFRACTORY_MS,
                                                   censored_ms=FIG30_CENSORED_MS)["contamination"]
                     for t in trains]
    assert [f["peak_channel"] for f in features] == [p for p, _, _, _ in FIG30_UNITS], \
        "fig30 must find each unit's peak contact"
    assert presence[0] == 1.0 and presence[2] < 1.0, "fig30 must hold the drifting unit below full presence"
    assert np.isfinite(contamination[3]) and contamination[3] > contamination[0], \
        "fig30 must hold the contaminated unit above the clean one"

    fig = plt.figure(figsize=(style.NARROW_WIDTH, 7.6), dpi=style.DPI)
    grid = fig.add_gridspec(3, 1, height_ratios=[1.7, 1, 1])
    ax_a = fig.add_subplot(grid[0])
    ax_b1, ax_b2 = fig.add_subplot(grid[1]), fig.add_subplot(grid[2])
    colours = [style.SERIES[0], style.SERIES[2], style.SERIES[1], style.SERIES[3], style.NEUTRAL]

    # A: each unit's waveform on its own 2.7 ms window, contacts stacked 100 µV apart, shallow at top
    t_ms = (np.arange(FIG30_N_SAMPLES) - FIG30_TROUGH_SAMPLE) / FIG30_FS * 1e3
    for u, wave in enumerate(waves):
        x0 = 2.9 * u
        for c in range(FIG30_N_CONTACTS):
            ax_a.plot(x0 + t_ms, -100.0 * c + wave[c], color=colours[u], lw=style.LW_THIN)
        peak = FIG30_UNITS[u][0]
        ax_a.plot(x0 + t_ms, -100.0 * peak + wave[peak], color=colours[u], lw=style.LW)
        ax_a.text(x0, 180.0, f"Unit {u}", ha="center", color=ctx.c_dark, fontsize=style.SMALL)
    ax_a.set_yticks([-100.0 * c for c in range(FIG30_N_CONTACTS)])
    ax_a.set_yticklabels([str(c) for c in range(FIG30_N_CONTACTS)])
    ax_a.set_ylim(-750.0, 260.0)
    ax_a.set_xticks([])
    ax_a.set_ylabel("Contact (0 shallowest)")
    style.panel_title(ax_a, "A", "Mean waveforms down the probe, 100 µV per row\n"
                                 "(jnwb.waveform_features)")

    # B and C: the two spike-train measures, one point per unit
    units = np.arange(len(FIG30_UNITS))
    for ax, values in ((ax_b1, presence), (ax_b2, contamination)):
        for u in units:
            ax.scatter(u, values[u], s=36, color=colours[u], zorder=3)
        ax.set_xticks(units)
        ax.set_xlim(-0.6, len(FIG30_UNITS) - 0.4)
        ax.set_xlabel("Unit")
    ax_b1.set_ylim(0.0, 1.1)
    ax_b1.set_ylabel("Presence ratio (dimensionless)")
    ax_b2.set_ylim(0.0, max(contamination) * 1.3)
    ax_b2.set_ylabel("Contamination (dimensionless)")
    style.panel_title(ax_b1, "B", "Presence over 60 s blocks\n(jnwb.presence_ratio)")
    style.panel_title(ax_b2, "C", "Refractory contamination\n(jnwb.refractory_contamination)")

    fig.tight_layout()
    ctx.sample(len(FIG30_UNITS), "units")
    ctx.save(fig, "fig30_unit_quality_waveforms.png")
    plt.close(fig)


#: trough a few samples from sample 30 at 30 kHz.
FIG36_SEED = 9
FIG36_FS = 30000.0
FIG36_N_SAMPLES = 82
FIG36_TROUGH_SAMPLE = 30
FIG36_JITTER = 4
FIG36_WIDTH_MS = (0.2, 0.45)


def fig36_wavemap_steps(ctx: FigureContext | None = None):
    """Figure 36: Synthetic. Twelve made-up mean waveforms in two trough widths, as recorded (A), and
    after the align and normalize steps of the WaveMAP page (B)."""
    ctx = resolve_context(ctx)
    rng = ctx.rng                   (FIG36_SEED)
    t_ms = (np.arange(FIG36_N_SAMPLES) - FIG36_TROUGH_SAMPLE) / FIG36_FS * 1e3
    raw = []
    for k in range(12):
        width = FIG36_WIDTH_MS[k // 6]
        shift = rng.integers(-FIG36_JITTER, FIG36_JITTER + 1) / FIG36_FS * 1e3
        amplitude = rng.uniform(60.0, 120.0)
        shape = (-np.exp(-0.5 * ((t_ms - shift) / width) ** 2)
                 + 0.35 * np.exp(-0.5 * ((t_ms - shift - 0.8) / 0.4) ** 2))
        raw.append(amplitude * shape)
    raw = np.asarray(raw)
    aligned, valid = ctx.jnwb.align_waveforms(raw, fs=FIG36_FS)
    assert valid.all(), "fig36 must align every unit"
    normalized = ctx.jnwb.normalize_waveforms(aligned)
    assert np.allclose(np.abs(normalized).max(axis=1), 1.0), "fig36 rows must reach unit amplitude"
    t_aligned = (np.arange(aligned.shape[1]) - int(np.argmin(aligned[0]))) / FIG36_FS * 1e3

    fig, (ax_a, ax_b) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 5.6), dpi=style.DPI)
    for k in range(12):
        colour = style.SERIES[0] if k < 6 else style.SERIES[1]
        ax_a.plot(t_ms, raw[k], color=colour, lw=style.LW_THIN, alpha=0.85)
        ax_b.plot(t_aligned, normalized[k], color=colour, lw=style.LW_THIN, alpha=0.85)
    for lo, hi, colour in ((0, 6, style.SERIES[0]), (6, 12, style.SERIES[1])):
        ax_b.plot(t_aligned, normalized[lo:hi].mean(axis=0), color=colour, lw=style.LW_THICK)
    ax_a.set_xlabel("Time from nominal trough (ms)")
    ax_a.set_ylabel("Voltage (µV)")
    style.panel_title(ax_a, "A", "Mean waveforms, as recorded\n(synthetic units)")
    ax_a.legend(handles=[
        Line2D([], [], color=style.SERIES[0], lw=style.LW_THIN, label="Narrow trough"),
        Line2D([], [], color=style.SERIES[1], lw=style.LW_THIN, label="Broad trough"),
    ], frameon=False, loc="lower right")
    ax_b.axvline(0, color=style.NEUTRAL, ls=":", lw=style.LW_THIN)
    ax_b.set_xlabel("Time from trough (ms)")
    ax_b.set_ylabel("Normalized amplitude (dimensionless)")
    style.panel_title(ax_b, "B", "Aligned, then normalized\n(jnwb.normalize_waveforms)")

    fig.tight_layout()
    ctx.sample(raw.shape[0], "waveforms")
    ctx.save(fig, "fig36_wavemap_steps.png")
    plt.close(fig)


def fig38_rf_map(ctx: FigureContext | None = None):
    """Figure 38: Synthetic. 2D spatial receptive-field map with fitted 1-sigma and 2-sigma
    ellipses (A), and multi-size bubble response summary (B)."""
    ctx = resolve_context(ctx)
    rng = ctx.rng(38)
    gx = np.linspace(-4.0, 4.0, 9)
    gy = np.linspace(-4.0, 4.0, 9)
    xx, yy = np.meshgrid(gx, gy)
    x = np.repeat(xx.ravel(), 4)
    y = np.repeat(yy.ravel(), 4)
    theta = np.pi / 4.0
    dx, dy = x - 1.0, y + 0.8
    xr = dx * np.cos(theta) + dy * np.sin(theta)
    yr = -dx * np.sin(theta) + dy * np.cos(theta)
    signal = 4.0 + 22.0 * np.exp(-0.5 * ((xr / 1.5) ** 2 + (yr / 0.8) ** 2))
    resp = signal + rng.normal(0.0, 1.5, size=x.size)

    rf = ctx.jnwb.map_rf_grid(
        resp, x, y, coord_unit="deg", signal_class="spikes",
        n_permutations=99, baseline=None, rng=38,
    )

    fig, (ax_a, ax_b) = plt.subplots(2, 1, figsize=(style.NARROW_WIDTH, 6.4), dpi=style.DPI)
    im = ax_a.imshow(
        rf.response_map,
        origin="lower",
        extent=[gx[0] - 0.5, gx[-1] + 0.5, gy[0] - 0.5, gy[-1] + 0.5],
        cmap="viridis",
        aspect="equal",
    )
    t = np.linspace(0.0, 2.0 * np.pi, 121)
    ct, st = np.cos(rf.angle_rad), np.sin(rf.angle_rad)
    for scale, ls in ((1.0, ":"), (2.0, "-")):
        ex = scale * rf.sigma[0] * np.cos(t)
        ey = scale * rf.sigma[1] * np.sin(t)
        px = rf.center[0] + ex * ct - ey * st
        py = rf.center[1] + ex * st + ey * ct
        ax_a.plot(px, py, color=style.HIGHLIGHT[ctx.theme], ls=ls, lw=style.LW)
    ax_a.scatter([rf.center[0]], [rf.center[1]], marker="+", s=60, color=style.HIGHLIGHT[ctx.theme], zorder=5)
    fig.colorbar(im, ax=ax_a, fraction=0.046, pad=0.04, label="Response (a.u.)")
    ax_a.set_xlabel("Horizontal (deg)")
    ax_a.set_ylabel("Vertical (deg)")
    style.panel_title(ax_a, "A", f"Spatial RF (1σ/2σ; R²={rf.r2:.2f}, p={rf.p_value:.3f})")

    ax_b.imshow(
        rf.fitted_map,
        origin="lower",
        extent=[gx[0] - 0.5, gx[-1] + 0.5, gy[0] - 0.5, gy[-1] + 0.5],
        cmap="viridis",
        aspect="equal",
    )
    ax_b.set_xlabel("Horizontal (deg)")
    ax_b.set_ylabel("Vertical (deg)")
    style.panel_title(ax_b, "B", f"Fitted 2D Gaussian (σ = {rf.sigma[0]:.2f}, {rf.sigma[1]:.2f} deg)")

    fig.tight_layout()
    ctx.sample(x.size, "trials")
    ctx.save(fig, "fig38_rf_map.png")
    plt.close(fig)
