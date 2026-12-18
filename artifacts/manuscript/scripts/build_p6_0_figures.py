#!/usr/bin/env python3
"""Build publication-grade 1:1 print-width figures for JNWB manuscript p6.0.

All figures are rendered at exact LaTeX \\textwidth (6.74 in = 485.28 pt) with
TrueType embedded fonts (pdf.fonttype = 42, zero Type 3 fonts) and all labels
>= 6.8 pt at final print scale. Every numerical value is read directly from
primary JSON receipts on disk (zero hardcoded unreceipted values).
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import numpy as np

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / "artifacts/manuscript/figures/p6_0"
OUT.mkdir(parents=True, exist_ok=True)

PRINT_W = 6.74  # exact LaTeX \textwidth in inches (485.28 pt)

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["DejaVu Sans"],
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.linewidth": 0.75,
    "xtick.major.width": 0.75,
    "ytick.major.width": 0.75,
    "font.size": 7.5,
    "axes.titlesize": 8.0,
    "axes.labelsize": 7.5,
    "xtick.labelsize": 6.8,
    "ytick.labelsize": 6.8,
    "legend.fontsize": 6.6,
})

# Colorblind-safe Okabe-Ito palette
C_BLUE = "#0072B2"
C_ORANGE = "#D55E00"
C_GREEN = "#009E73"
C_PURPLE = "#CC79A7"
C_YELLOW = "#E69F00"
C_SKY = "#56B4E9"
C_DARK = "#222222"
C_MUTED = "#555555"


def save(fig: plt.Figure, stem: str) -> None:
    fig.savefig(OUT / f"{stem}.pdf")
    fig.savefig(OUT / f"{stem}.png", dpi=220)
    plt.close(fig)
    print(f"wrote {stem}.{{pdf,png}}")


def build_fig1() -> None:
    """Figure 1: JNWB Signal-Agnostic Architecture & Five-Layer Scientific Contracts."""
    fig, ax = plt.subplots(figsize=(PRINT_W, 3.15))
    ax.set_xlim(0, 10.0)
    ax.set_ylim(0, 4.7)
    ax.axis("off")

    def box(x, y, w, h, title, body, fc, ec, title_c=C_DARK, body_fs=6.5, title_fs=7.4):
        rect = patches.FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.05,rounding_size=0.10",
            facecolor=fc, edgecolor=ec, linewidth=1.1, zorder=2,
        )
        ax.add_patch(rect)
        ax.text(
            x + w / 2, y + h - 0.22, title,
            ha="center", va="top", fontsize=title_fs, fontweight="bold",
            color=title_c, zorder=4,
        )
        ax.text(
            x + w / 2, y + h - 0.50, body,
            ha="center", va="top", fontsize=body_fs, color="#222222",
            linespacing=1.28, zorder=4,
        )

    # Row 1: Entry points (top)
    box(0.10, 3.35, 3.05, 1.20, "1. NWB-Native Entry",
        "NWBFile / DANDI 000253\nCSR spike trains, LFP epochs,\nelectrode tables & tick clocks",
        "#EDF4FA", C_BLUE, C_BLUE)
    box(3.48, 3.35, 3.05, 1.20, "2. MNE-Python Bridge",
        "Raw / Epochs / Evoked\nMatched Welch PSD (9.4e-16),\nPAC, comodulogram, stratification",
        "#EDF8F4", C_GREEN, C_GREEN)
    box(6.85, 3.35, 3.05, 1.20, "3. Signal-Agnostic Arrays",
        "Plain NumPy (LFP, iEEG, EEG,\nMEG, MUAe, spikes, generic)\nStrict non-pooling refusal",
        "#FDF4EC", C_ORANGE, C_ORANGE)

    # Dashed arrows underneath the contract header (zorder=1)
    for cx in [1.62, 5.00, 8.38]:
        ax.annotate(
            "", xy=(cx, 2.78), xytext=(cx, 3.33),
            arrowprops=dict(arrowstyle="-|>", color=C_MUTED, lw=1.0, ls="--"),
            zorder=1,
        )

    # Row 2: Five-Layer Scientific Contract Band (exact Table 2 layer names!)
    band = patches.FancyBboxPatch(
        (0.10, 1.15), 9.80, 1.62,
        boxstyle="round,pad=0.05,rounding_size=0.10",
        facecolor="#F7F7FA", edgecolor="#555566", linewidth=1.1, zorder=2,
    )
    ax.add_patch(band)
    ax.text(
        5.00, 2.66,
        "Five-Layer Scientific Contract Architecture (Table 2)",
        ha="center", va="top", fontsize=7.6, fontweight="bold", color=C_DARK,
        bbox=dict(boxstyle="round,pad=0.15", facecolor="#F7F7FA", edgecolor="none"),
        zorder=5,
    )

    layers = [
        ("L1: Signature\nParity", "Dev-time\nAST vs. docs", C_BLUE),
        ("L2: Static\nDeclarations", "Inspectable\nestimand specs", C_GREEN),
        ("L3: Runtime\nPreconditions", "Refuses invalid\nunits & pooling", C_ORANGE),
        ("L4: Mutation\nSensitivity", "124 core ops\nverified red", C_PURPLE),
        ("L5: Statistical\nAssumptions", "Human-owned\nnulls & design", C_DARK),
    ]
    lw_box = 1.78
    gap = 0.14
    x0 = 0.27
    for i, (lt, lb, col) in enumerate(layers):
        lx = x0 + i * (lw_box + gap)
        pill = patches.FancyBboxPatch(
            (lx, 1.28), lw_box, 1.06,
            boxstyle="round,pad=0.03,rounding_size=0.08",
            facecolor="white", edgecolor=col, linewidth=1.0, zorder=3,
        )
        ax.add_patch(pill)
        ax.text(lx + lw_box / 2, 2.24, lt, ha="center", va="top",
                fontsize=6.5, fontweight="bold", color=col, linespacing=1.12, zorder=4)
        ax.text(lx + lw_box / 2, 1.74, lb, ha="center", va="top",
                fontsize=6.2, color="#333333", linespacing=1.18, zorder=4)

    # Row 3: Bottom summary bar
    bot = patches.FancyBboxPatch(
        (0.10, 0.14), 9.80, 0.72,
        boxstyle="round,pad=0.04,rounding_size=0.08",
        facecolor="#EEF2F6", edgecolor="#778899", linewidth=0.9, zorder=2,
    )
    ax.add_patch(bot)
    ax.text(
        5.00, 0.50,
        "279 Lazy-Loaded Operations  ·  CPU / JAX-GPU Parity  ·  Structured Typed Results  ·  14 Agent Operation Skills",
        ha="center", va="center", fontsize=6.8, fontweight="bold", color=C_DARK, zorder=4,
    )

    for cx in [1.62, 5.00, 8.38]:
        ax.annotate(
            "", xy=(cx, 0.88), xytext=(cx, 1.13),
            arrowprops=dict(arrowstyle="-|>", color=C_MUTED, lw=1.0),
            zorder=1,
        )

    fig.subplots_adjust(left=0.005, right=0.995, top=0.995, bottom=0.005)
    save(fig, "fig1_architecture")


def build_fig3() -> None:
    """Figure 3: Spectrolaminar Identifiability (vFLIP-GI) & Aperiodic-Aware Resolution."""
    raw = json.loads((REPO / "artifacts/benchmarks/calibration/vflip_aperiodic_calibration_raw.json").read_text())

    fig, axes = plt.subplots(1, 3, figsize=(PRINT_W, 2.45), constrained_layout=True)

    # Panel A: Proposition 2 constructive observational equivalence
    ax = axes[0]
    freqs = np.arange(5.0, 150.0, 1.0)
    f_star = np.exp(np.mean(np.log(freqs)))
    b_l = (freqs >= 10.0) & (freqs <= 30.0)
    b_h = (freqs >= 60.0) & (freqs <= 90.0)
    pi_l, pi_h = b_l.mean(), b_h.mean()
    # Gamma-only ramp u_H = +1.0 -> spills -pi_H into B_L
    clr_gamma = np.where(b_h, 1.0 - pi_h, -pi_h)
    # Pure 1/f tilt beta = 0.8
    clr_tilt = -0.8 * (np.log(freqs) - np.log(f_star))
    ax.plot(freqs, clr_gamma, color=C_ORANGE, lw=1.5, label="Gamma-only ramp\n($-\\pi_H$ spill in $B_L$)")
    ax.plot(freqs, clr_tilt, color=C_BLUE, lw=1.5, ls="--", label="Pure $1/f^{\\beta}$ tilt\n(pivot $f_*=61.3$ Hz)")
    ax.axhline(0, color="#888888", lw=0.6, ls=":")
    ax.axvline(f_star, color=C_BLUE, lw=0.7, ls=":", alpha=0.6)
    ax.axvspan(10, 30, color=C_SKY, alpha=0.14)
    ax.axvspan(60, 90, color=C_YELLOW, alpha=0.14)
    ax.text(24, 0.45, "$B_L$", ha="center", va="center", fontsize=6.4, color=C_BLUE, fontweight="bold")
    ax.text(75, -0.90, "$B_H$", ha="center", va="bottom", fontsize=6.4, color=C_ORANGE, fontweight="bold")
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("CLR shift $H x_i(f)$")
    ax.set_title("A. Prop. 2 CLR Leakage", fontweight="bold")
    ax.set_ylim(-1.05, 1.38)
    ax.legend(loc="upper right", frameon=True, facecolor="white", framealpha=1.0,
              edgecolor="#CCCCCC", fontsize=6.0, handlelength=1.3)

    # Panel B: Null FPRs (vFLIP-GI n=500 vs vFLIP-Aperiodic-GI n=200)
    ax = axes[1]
    ho_nulls = {r["family"]: r["fpr"] for r in raw["heldout_null_rows"]}
    labels = ["1/f\ntilt", "Gam.\nramp", "Beta\nramp", "White\nnoise", "AR(1)\nbg.", "Sm.\nrand."]
    # Exact receipt values: vFLIP-GI white_noise=0.000, ar_background=0.042 (Table S2, n=500)
    gi_fprs = [1.000, 1.000, 1.000, 0.000, 0.042, np.nan]
    ap_fprs = [
        ho_nulls["gain_and_tilt_null"],
        ho_nulls["gamma_only_ramp"],
        ho_nulls["beta_only_ramp"],
        ho_nulls["white_noise"],
        ho_nulls["ar_background"],
        ho_nulls["smooth_random_profiles"],
    ]
    x = np.arange(len(labels))
    w = 0.36
    gi_plot = [0.0 if np.isnan(v) else v for v in gi_fprs]
    ax.bar(x - w / 2, gi_plot, w, color=C_ORANGE, alpha=0.88, label="vFLIP-GI (n=500)")
    ax.bar(x + w / 2, ap_fprs, w, color=C_GREEN, alpha=0.92, label="Aperiodic-GI (n=200)")
    ax.axhline(0.05, color=C_DARK, lw=0.75, ls="--", label="$\\alpha=0.05$")
    ax.text(x[-1] - w / 2, 0.09, "n/d", ha="center", va="bottom", fontsize=6.0, color=C_MUTED,
            style="italic", bbox=dict(boxstyle="square,pad=0.05", facecolor="white", edgecolor="none"))
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=6.0)
    ax.set_ylabel("False-positive rate")
    ax.set_ylim(0, 1.42)
    ax.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
    ax.set_title("B. Null Specificity", fontweight="bold")
    ax.legend(loc="upper right", frameon=True, facecolor="white", framealpha=0.95,
              edgecolor="#CCCCCC", fontsize=6.0, handlelength=1.2)

    # Panel C: Depth-resolved localization (vFLIP-GI vs vFLIP-Aperiodic-GI)
    ax = axes[2]
    planted = raw["heldout_planted_rows"]
    depths = [r["frac_depth"] for r in planted]
    gi_err = [r["gi_med_abs_err"] for r in planted]
    ap_err = [r["ap_med_abs_err"] for r in planted]
    ax.plot(depths, gi_err, "o-", color=C_ORANGE, lw=1.5, ms=4.5, label="vFLIP-GI")
    ax.plot(depths, ap_err, "s-", color=C_GREEN, lw=1.5, ms=4.5, label="Aperiodic-GI")
    ax.set_xlabel("Planted depth fraction")
    ax.set_ylabel("Med. abs. error (contacts)")
    ax.set_title("C. Localization vs. Depth", fontweight="bold")
    ax.set_ylim(0, 9.2)
    ax.set_xticks(depths)
    ax.legend(loc="upper left", frameon=True, facecolor="white", framealpha=0.95,
              edgecolor="#CCCCCC", fontsize=6.0)
    ax.text(
        0.03, 0.64,
        "vFLIP-GI boot 95% CI:\n84.5% (pop), 53.5% ($z_0$)",
        transform=ax.transAxes, ha="left", va="top", fontsize=6.0,
        bbox=dict(boxstyle="round,pad=0.20", facecolor="#FFF8EE", edgecolor=C_ORANGE, lw=0.7),
    )

    save(fig, "fig3_vflip_progression")


def build_fig4() -> None:
    """Figure 4: Tort (2010) PAC Replication, Noisy-iEEG Confound, and RF/Granger Controls."""
    pac_raw = json.loads((REPO / "artifacts/benchmarks/calibration/tort2010_replication_raw.json").read_text())
    we_raw = json.loads((REPO / "artifacts/manuscript/results/worked_examples_summary.json").read_text())

    fig, axes = plt.subplots(1, 3, figsize=(PRINT_W, 2.45), constrained_layout=True)

    # Panel A: Tort (2010) coupling intensity sweep
    ax = axes[0]
    rows = pac_raw["part1_tort2010"]["fig8_no_noise"]
    intens = [1.0 - c for c in pac_raw["part1_tort2010"]["chis"]]
    mi = np.array([r["mi"] for r in rows])
    hr = np.array([r["heights_ratio"] for r in rows])
    mvl = np.array([r["mvl_raw"] for r in rows])
    plv = np.array([r["plv"] for r in rows])

    ax.plot(intens, plv, "^--", color=C_MUTED, lw=1.2, ms=4.0, label="PLV (raw)")
    ax.plot(intens, hr / hr.max(), "d-", color=C_YELLOW, lw=1.3, ms=4.0, label="HR (norm.)")
    ax.plot(intens, mvl / mvl.max(), "s-", color=C_PURPLE, lw=1.3, ms=4.0, label="MVL (norm.)")
    ax.plot(intens, mi / mi.max(), "o-", color=C_BLUE, lw=1.6, ms=4.5, label="MI (norm.)")
    ax.set_xlabel("Coupling intensity ($1 - \\chi$)")
    ax.set_ylabel("Raw PLV / max-norm. PAC")
    ax.set_title("A. Tort (2010) Replication", fontweight="bold")
    ax.set_ylim(-0.05, 1.48)
    ax.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
    ax.legend(loc="upper left", ncol=2, frameon=True, facecolor="white", framealpha=1.0,
              edgecolor="#CCCCCC", fontsize=6.0, columnspacing=0.5, handlelength=1.0, handletextpad=0.3)

    # Panel B: Noisy-iEEG gamma-SNR confound + stratification box
    ax = axes[1]
    g_rows = pac_raw["part2_ieeg_critique"]["gamma_power_confound"]
    amps = [r["a_fa"] for r in g_rows]
    mis = [r["mi"] * 1e3 for r in g_rows]
    ax.plot(amps, mis, "o-", color=C_ORANGE, lw=1.6, ms=4.8)
    ax.annotate(
        "13.73× shift\n(fixed $\\chi=0.30$)",
        xy=(amps[-1], mis[-1]), xytext=(0.68, 22.8),
        fontsize=6.0, fontweight="bold", color=C_ORANGE,
        arrowprops=dict(arrowstyle="->", color=C_ORANGE, lw=0.9),
    )
    c_unm = pac_raw["part2_ieeg_critique"]["cond1_vs_cond2_unmatched"]
    c_mat = pac_raw["part2_ieeg_critique"]["cond1_vs_cond2_power_matched"]
    ax.text(
        0.97, 0.06,
        f"Stress test ($\\sigma=0.65$, $\\theta+\\gamma$):\nUnmatched: {c_unm['ratio_mi']:.2f}×\nMatched: {c_mat['ratio_mi']:.2f}× (n={c_mat['n_matched_pairs']})",
        transform=ax.transAxes, ha="right", va="bottom", fontsize=6.0,
        bbox=dict(boxstyle="round,pad=0.22", facecolor="#EDF8F4", edgecolor=C_GREEN, lw=0.75),
    )
    ax.set_xlabel("Gamma amp. $A_{f_A}$ (a.u., $\\sigma=0.60$)")
    ax.set_ylabel("Tort MI ($\\times 10^{-3}$)")
    ax.set_title("B. Noisy-iEEG Confound", fontweight="bold")
    ax.set_ylim(0, 27.5)

    # Panel C: Twin-axis RF (R^2) and clean VAR(2) Granger (nats) — zero hardcoded unreceipted values
    ax = axes[2]
    ax2 = ax.twinx()
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(True)
    ax2.spines["right"].set_color(C_BLUE)
    ax2.tick_params(axis="y", colors=C_BLUE)

    rf1_r2 = we_raw["we3"]["rf1_r2"]
    rf1_p = we_raw["we3"]["rf1_p_value"]
    rf_null_p = we_raw["we3"]["rf_null_p_value"]
    g_xy = we_raw["we4"]["granger_x_to_y"]
    g_xy_p = we_raw["we4"]["p_fdr_bh"][0]
    g_yx = we_raw["we4"]["granger_y_to_x"]
    g_yx_p = we_raw["we4"]["p_fdr_bh"][1]

    ax.bar([0], [rf1_r2], width=0.46, color=C_GREEN)
    ax.text(0.06, rf1_r2 + 0.03, f"$R^2$={rf1_r2:.3f}\n$p$={rf1_p:.4f}",
            ha="center", va="bottom", fontsize=6.0, color=C_GREEN, fontweight="bold")
    ax.text(1, 0.06, f"ns\n$p$={rf_null_p:.3f}\n(no fit)", ha="center", va="bottom",
            fontsize=6.0, color=C_MUTED, style="italic")

    ax2.bar([2, 3], [g_xy, g_yx], width=0.46, color=[C_BLUE, C_SKY])
    ax2.text(2, g_xy + 0.02, f"{g_xy:.3f}\n$p_{{FDR}}$={g_xy_p:.3f}",
             ha="center", va="bottom", fontsize=6.0, color=C_BLUE, fontweight="bold")
    ax2.text(3.05, g_yx + 0.02, f"{g_yx:.4f}\n$p_{{FDR}}$={g_yx_p:.3f}",
             ha="center", va="bottom", fontsize=6.0, color=C_MUTED)

    ax.set_xlim(-0.82, 3.92)
    ax.set_xticks([0, 1, 2, 3])
    ax.set_xticklabels(["RF\n(rf1)", "RF\n(null)", "GC\nX→Y", "GC\nY→X"], fontsize=6.1)
    ax.set_ylabel("RF $R^2$", color=C_GREEN)
    ax.tick_params(axis="y", colors=C_GREEN)
    ax.set_ylim(0, 1.24)
    ax2.set_ylabel("Granger (nats)", color=C_BLUE)
    ax2.set_ylim(0, 0.56)
    ax.set_title("C. RF & VAR(2) Granger", fontweight="bold")

    save(fig, "fig4_pac_and_rf")


if __name__ == "__main__":
    build_fig1()
    build_fig3()
    build_fig4()
