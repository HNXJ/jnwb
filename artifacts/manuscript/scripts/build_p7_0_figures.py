#!/usr/bin/env python3
"""Build 1:1 print-width (485.28 pt main / 482.40 pt supp), TrueType (pdf.fonttype=42),
>= 6.0 pt publication figures for JNWB manuscript p7.0 into artifacts/manuscript/figures/p7_0/.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as patches
import matplotlib.pyplot as plt
import numpy as np

REPO = Path(__file__).resolve().parents[3]
P6_FIG = REPO / "artifacts/manuscript/figures/p6_0"
OUT = REPO / "artifacts/manuscript/figures/p7_0"
OUT.mkdir(parents=True, exist_ok=True)

PRINT_W = 6.74  # exact LaTeX \textwidth (485.28 pt)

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
    "xtick.labelsize": 6.6,
    "ytick.labelsize": 6.6,
    "legend.fontsize": 6.0,
})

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


import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_p5_1_figures as leg  # noqa: E402
import build_p6_0_legacy_figures as leg6  # noqa: E402


def stage_museum_figures() -> None:
    for stem in ("fig1_architecture", "figS1_vflip_nulls_and_exp2_grid"):
        for ext in ("pdf", "png"):
            shutil.copy2(P6_FIG / f"{stem}.{ext}", OUT / f"{stem}.{ext}")
    print("staged fig1, figS1 into figures/p7_0/")


def build_fig2_p7() -> None:
    """Rebuild Fig. 2 (DANDI 000253) with Panel D from p7_0_experiments.json (D_arith, D_rom, D_geom)."""
    p7 = json.loads((REPO / "artifacts/manuscript/results/p7_0_experiments.json").read_text())
    db = p7["exp_c_dandi_and_analytic_psd"]["db_estimands_10_contacts"]

    leg.OUT_DIR = OUT
    _orig_subplots = plt.subplots
    _orig_save = leg._save

    def _patched_subplots(*args, **kwargs):
        kwargs["figsize"] = (PRINT_W, 4.95)
        kwargs["constrained_layout"] = True
        return _orig_subplots(*args, **kwargs)

    def _patched_save(fig: plt.Figure, name: str) -> None:
        if len(fig.axes) >= 4:
            fig.axes[0].set_title("A. Curated Units (n=246; Grat: 83, Blk: 3)", fontsize=7.4, fontweight="bold")
            fig.axes[1].set_title("B. Unit 249 vs. Comparator Unit 3 PSTH", fontsize=7.4, fontweight="bold")
            fig.axes[2].set_title("C. Period-4 Confound & Swap Control", fontsize=7.4, fontweight="bold")
            fig.axes[2].set_ylim(0.0, 1.50)
            leg2 = fig.axes[2].get_legend()
            if leg2 is not None:
                leg2.set_bbox_to_anchor((0.99, 0.99))
                leg2._loc = 1
            for txt in fig.axes[2].texts:
                if "Within-trial swap" in txt.get_text():
                    txt.set_text("Within-trial swap: $p \\leq 0.001$\n(post vs. pre; cond. exch.)")
                    txt.set_position((0.02, 0.97))
                    txt.set_va("top")
                    txt.set_fontsize(5.7)

            # Replace Panel D completely with p7.1 per-contact dB estimands + 95% trial-bootstrap CIs
            ax = fig.axes[3]
            ax.clear()
            ch = np.arange(1, len(db["d_arith_per_contact"]) + 1)
            da = np.array(db["d_arith_per_contact"], dtype=float)
            dr = np.array(db["d_rom_per_contact"], dtype=float)
            dg = np.array(db["d_geom_per_contact"], dtype=float)

            ax.axhline(0.0, color="#888888", lw=0.7, ls=":")
            ax.plot(ch, da, "o-", color=C_ORANGE, lw=1.4, ms=3.8,
                    label=f"$D_{{\\mathrm{{arith}}}}$ ({db['d_arith_mean']:+.2f} dB)")
            ax.plot(ch, dr, "s-", color=C_BLUE, lw=1.4, ms=3.6,
                    label=f"$D_{{\\mathrm{{RoM}}}}$ ({db['d_rom_mean']:+.2f} dB)")
            ax.plot(ch, dg, "^--", color=C_GREEN, lw=1.2, ms=3.6,
                    label=f"$D_{{\\mathrm{{geom}}}}$ ({db['d_geom_mean']:+.2f} dB)")
            ax.fill_between(ch, dg, da, color=C_ORANGE, alpha=0.12)
            ax.text(
                0.03, 0.05,
                f"Mean gap $D_{{\\mathrm{{arith}}}} - D_{{\\mathrm{{geom}}}}$:\n"
                f"{db['arith_minus_geom_mean']:+.3f} dB [{db['arith_minus_geom_ci95'][0]:+.3f}, {db['arith_minus_geom_ci95'][1]:+.3f}]",
                transform=ax.transAxes, ha="left", va="bottom", fontsize=6.0,
                bbox=dict(boxstyle="round,pad=0.18", facecolor="#FFF8EE", edgecolor=C_ORANGE, lw=0.65),
            )
            ax.set_xticks(ch)
            ax.set_xlabel("VISpm LFP contact index")
            ax.set_ylabel("Gamma power change (dB)")
            ax.set_ylim(-1.75, 1.35)
            ax.set_title("D. VISpm LFP: Aggregation Estimands (Eq. 1)", fontsize=7.4, fontweight="bold")
            ax.legend(loc="upper right", frameon=True, facecolor="white", framealpha=0.95,
                      edgecolor="#CCCCCC", fontsize=6.0, handlelength=1.2)

        for ax in fig.axes:
            ax.title.set_fontsize(7.4)
            ax.xaxis.label.set_fontsize(6.8)
            ax.yaxis.label.set_fontsize(6.8)
            ax.tick_params(labelsize=6.2)
            for txt in ax.texts:
                if txt.get_fontsize() < 6.0:
                    txt.set_fontsize(6.0)
            leg_obj = ax.get_legend()
            if leg_obj is not None:
                leg_obj.set_frame_on(True)
                leg_obj.get_frame().set_facecolor("white")
                leg_obj.get_frame().set_alpha(0.95)
                leg_obj.get_frame().set_edgecolor("#CCCCCC")
                for t in leg_obj.get_texts():
                    t.set_fontsize(6.0)
        save(fig, name)

    plt.subplots = _patched_subplots
    leg._save = _patched_save
    try:
        leg.build_fig2_dandi_workflow()
    finally:
        plt.subplots = _orig_subplots
        leg._save = _orig_save


def build_fig3_p7() -> None:
    """Figure 3: Paired 24-ch Null Specificity (vFLIP2, vFLIP-GI, Aperiodic perm & phase) + Localization."""
    p7 = json.loads((REPO / "artifacts/manuscript/results/p7_0_experiments.json").read_text())
    raw = json.loads((REPO / "artifacts/benchmarks/calibration/vflip_aperiodic_calibration_raw.json").read_text())

    fig, axes = plt.subplots(1, 3, figsize=(PRINT_W, 2.55), constrained_layout=True)

    # Panel A: Lemma 2 CLR leakage
    ax = axes[0]
    freqs = np.arange(5.0, 150.0, 1.0)
    f_star = np.exp(np.mean(np.log(freqs)))
    b_l = (freqs >= 10.0) & (freqs <= 30.0)
    b_h = (freqs >= 60.0) & (freqs <= 90.0)
    pi_h = b_h.mean()
    clr_gamma = np.where(b_h, 1.0 - pi_h, -pi_h)
    clr_tilt = -0.8 * (np.log(freqs) - np.log(f_star))
    ax.plot(freqs, clr_gamma, color=C_ORANGE, lw=1.5, label="Gamma-only\n($-\\pi_H$ in $B_L$)")
    ax.plot(freqs, clr_tilt, color=C_BLUE, lw=1.5, ls="--", label="$1/f^{\\beta}$ tilt\n($f_*=61.3$ Hz)")
    ax.axhline(0, color="#888888", lw=0.6, ls=":")
    ax.axvline(f_star, color=C_BLUE, lw=0.7, ls=":", alpha=0.6)
    ax.axvspan(10, 30, color=C_SKY, alpha=0.14)
    ax.axvspan(60, 90, color=C_YELLOW, alpha=0.14)
    ax.text(22, 0.55, "$B_L$", ha="center", va="center", fontsize=6.4, color=C_BLUE, fontweight="bold")
    ax.text(75, -0.95, "$B_H$", ha="center", va="bottom", fontsize=6.4, color=C_ORANGE, fontweight="bold")
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("CLR shift $H x_i(f)$")
    ax.set_title("A. Lemma 2 CLR Leakage", fontweight="bold")
    ax.set_ylim(-1.08, 2.25)
    ax.legend(loc="upper right", frameon=True, facecolor="white", framealpha=0.95,
              edgecolor="#CCCCCC", fontsize=5.9, handlelength=1.2)

    # Panel B: PAIRED 24-ch Null Specificity (n=100, 95% Clopper-Pearson CI)
    ax = axes[1]
    null_map = {r["family"]: r for r in p7["exp_b_laminar_paired"]["paired_null_rows"]}
    fams = ["gain_and_tilt_null", "gamma_only_ramp", "beta_only_ramp", "smooth_random_profiles"]
    lbls = ["Gain+\n1/f", "Gam.\nramp", "Beta\nramp", "Sm.\nrand."]
    x = np.arange(len(fams))
    w = 0.20
    series = [
        ("vflip2", "vFLIP2", C_MUTED),
        ("vflip_gi", "vFLIP-GI", C_ORANGE),
        ("ap_perm", "Ap. (perm)", C_GREEN),
        ("ap_phase", "Ap. (phase)", C_BLUE),
    ]
    for si, (key, lbl, col) in enumerate(series):
        vals = [null_map[f][key]["fpr"] for f in fams]
        lo = [null_map[f][key]["fpr"] - null_map[f][key]["ci95"][0] for f in fams]
        hi = [null_map[f][key]["ci95"][1] - null_map[f][key]["fpr"] for f in fams]
        ax.bar(x + (si - 1.5) * w, vals, w, yerr=[lo, hi], capsize=1.3, color=col, alpha=0.90,
               label=lbl, error_kw={"lw": 0.7})
    ax.axhline(0.05, color=C_DARK, lw=0.75, ls="--")
    ax.set_xticks(x)
    ax.set_xticklabels(lbls, fontsize=6.2)
    ax.set_ylabel("Paired 24-ch FPR (n=100)")
    ax.set_ylim(0, 1.32)
    ax.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
    ax.set_title("B. Paired Null Specificity", fontweight="bold")
    ax.legend(loc="upper center", ncol=2, frameon=True, facecolor="white", framealpha=0.95,
              edgecolor="#CCCCCC", fontsize=5.8, handlelength=1.0, columnspacing=0.6)

    # Panel C: Exact-paired unconditional ±2c accuracy vs gain-SD sigma_g at depth 0.5 (with 95% CP CIs)
    ax = axes[2]
    gsw = p7["exp_b_laminar_paired"]["paired_gain_sigma_sweep_d05"]
    sigs = np.array([r["gain_sigma"] for r in gsw], dtype=float)
    specs = [
        ("vflip2", "vFLIP2", "^--", C_MUTED, -0.008),
        ("vflip_gi", "vFLIP-GI", "o-", C_ORANGE, +0.008),
        ("ap_perm", "Ap. (perm)", "s-", C_GREEN, -0.004),
        ("ap_phase", "Ap. (phase)", "d:", C_BLUE, +0.004),
    ]
    for key, lbl, fmt, col, dx in specs:
        ys = np.array([r[key]["uncond_pm2c_rate"] for r in gsw])
        lo = ys - np.array([r[key]["uncond_pm2c_ci95"][0] for r in gsw])
        hi = np.array([r[key]["uncond_pm2c_ci95"][1] for r in gsw]) - ys
        ax.errorbar(sigs + dx, ys, yerr=[lo, hi], fmt=fmt, color=col, lw=1.3, ms=4.0, capsize=1.8, elinewidth=0.75, label=lbl)
    ax.set_xlabel("Contact gain log-SD $\\sigma_g$ (d=0.5)")
    ax.set_ylabel("Uncond. $\\pm 2$c accuracy")
    ax.set_title("C. Paired Gain-SD Sweep", fontweight="bold")
    ax.set_ylim(-0.04, 1.12)
    ax.set_xticks(sigs)
    ax.legend(loc="upper right", frameon=True, facecolor="white", framealpha=0.95,
              edgecolor="#CCCCCC", fontsize=5.8, handlelength=1.1, ncol=2, columnspacing=0.5)

    save(fig, "fig3_vflip_progression")


def build_fig4_p7() -> None:
    """Figure 4: Tort (2010) Trends, 100-Seed Low-SNR PAC Stress Test, and RF/wPLI/Granger Controls."""
    pac_raw = json.loads((REPO / "artifacts/benchmarks/calibration/tort2010_replication_raw.json").read_text())
    p7 = json.loads((REPO / "artifacts/manuscript/results/p7_0_experiments.json").read_text())
    we_raw = json.loads((REPO / "artifacts/manuscript/results/worked_examples_summary.json").read_text())

    fig, axes = plt.subplots(1, 3, figsize=(PRINT_W, 2.55), constrained_layout=True)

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
    ax.set_title("A. Tort (2010) Trends", fontweight="bold")
    ax.set_ylim(-0.05, 1.48)
    ax.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
    ax.legend(loc="upper left", ncol=2, frameon=True, facecolor="white", framealpha=1.0,
              edgecolor="#CCCCCC", fontsize=6.0, columnspacing=0.5, handlelength=1.0, handletextpad=0.3)

    # Panel B: 100-seed Monte Carlo gamma-SNR sweep (median + 95% CI) + 2-cond stress test box
    ax = axes[1]
    gs = p7["exp_a_pac_montecarlo"]["gamma_sweep"]
    amps = [r["a_fa"] for r in gs]
    meds = np.array([r["mi_median"] * 1e3 for r in gs])
    lo = meds - np.array([r["mi_ci95"][0] * 1e3 for r in gs])
    hi = np.array([r["mi_ci95"][1] * 1e3 for r in gs]) - meds
    ax.errorbar(amps, meds, yerr=[lo, hi], fmt="o-", color=C_ORANGE, lw=1.5, ms=4.5, capsize=2.5)
    gr = p7["exp_a_pac_montecarlo"]["gamma_ratio_2p0_over_0p15"]["median"]
    ax.annotate(
        f"{gr:.1f}× median\n(R=100, $\\chi=0.30$)",
        xy=(amps[-1], meds[-1]), xytext=(0.45, 25.5),
        fontsize=6.0, fontweight="bold", color=C_ORANGE,
        arrowprops=dict(arrowstyle="->", color=C_ORANGE, lw=0.9),
    )
    st = p7["exp_a_pac_montecarlo"]["two_condition_stress_test"]
    c25 = st["caliper_sweep"][0]
    ax.text(
        0.97, 0.04,
        f"2-cond FPR (MW, R=100):\n"
        f"Unm: {st['type1_error_unmatched_raw']['rate']:.0%} | z: {st['type1_error_unmatched_z_mw']['rate']:.0%}\n"
        f"Cal 0.75/0.25: {st['type1_error_matched_raw_mw']['rate']:.0%}/{c25['type1_error_matched_mw']['rate']:.0%} | OLS: {st['type1_error_ols_logmi']['rate']:.0%}",
        transform=ax.transAxes, ha="right", va="bottom", fontsize=5.7,
        bbox=dict(boxstyle="round,pad=0.18", facecolor="#EDF8F4", edgecolor=C_GREEN, lw=0.75),
    )
    ax.set_xlabel("Gamma amp. $A_{f_A}$ (a.u., $\\sigma=0.60$)")
    ax.set_ylabel("Tort MI ($\\times 10^{-3}$, med. & 95% spread)")
    ax.set_title("B. Low-SNR PAC (R=100)", fontweight="bold")
    ax.set_ylim(0, 32.0)

    # Panel C: Twin-axis RF (R^2), wPLI (lagged vs zero-lag), and clean VAR(2) Granger (nats)
    ax = axes[2]
    ax2 = ax.twinx()
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(True)
    ax2.spines["right"].set_color(C_BLUE)
    ax2.tick_params(axis="y", colors=C_BLUE)

    rf1_r2 = we_raw["we3"]["rf1_r2"]
    wpli_lag = we_raw["we4"]["wpli_mean"]
    wpli_zero = p7["exp_d_wpli_zero_lag_control"]["zero_lag_noise_only_wpli_mean"]
    g_xy = we_raw["we4"]["granger_x_to_y"]
    g_yx = we_raw["we4"]["granger_y_to_x"]

    ax.bar([0, 1, 2], [rf1_r2, wpli_lag, wpli_zero], width=0.52, color=[C_GREEN, C_YELLOW, C_MUTED])
    ax.text(0, rf1_r2 + 0.03, f"{rf1_r2:.2f}", ha="center", va="bottom", fontsize=6.0, color=C_GREEN, fontweight="bold")
    ax.text(1, wpli_lag + 0.03, f"{wpli_lag:.2f}", ha="center", va="bottom", fontsize=6.0, color=C_YELLOW, fontweight="bold")
    ax.text(2, wpli_zero + 0.03, f"{wpli_zero:.2f}", ha="center", va="bottom", fontsize=6.0, color=C_MUTED)

    ax2.bar([3, 4], [g_xy, g_yx], width=0.52, color=[C_BLUE, C_SKY])
    ax2.text(3, g_xy + 0.02, f"{g_xy:.2f}", ha="center", va="bottom", fontsize=6.0, color=C_BLUE, fontweight="bold")
    ax2.text(4, g_yx + 0.02, "0.00", ha="center", va="bottom", fontsize=6.0, color=C_MUTED)

    ax.axvline(2.5, color="#888888", lw=0.8, ls="--")
    ax.set_xlim(-0.65, 4.65)
    ax.set_xticks([0, 1, 2, 3, 4])
    ax.set_xticklabels(["RF\n$R^2$", "wPLI\nlag", "wPLI\n0-lag", "GC\nX→Y", "GC\nY→X"], fontsize=6.0)
    ax.set_ylabel("RF $R^2$ / wPLI (left)", color=C_DARK)
    ax.tick_params(axis="y", colors=C_DARK)
    ax.set_ylim(0, 1.18)
    ax2.set_ylabel("Granger nats (right)", color=C_BLUE)
    ax2.set_ylim(0, 0.54)
    ax.set_title("C. RF, wPLI | VAR(2) GC", fontweight="bold")

    save(fig, "fig4_pac_and_rf")


def build_fig5_p7() -> None:
    """Rebuild Fig. 5 (Agent Benchmarks) with Rater 2 (self) labels and clean Panel A bar labels."""
    res_dir = REPO / "artifacts/manuscript/results"
    adj_p3 = json.loads((res_dir / "blinded_adjudication_p3.json").read_text(encoding="utf-8"))
    exp1_raw = json.loads((res_dir / "agentic_benchmark_results.json").read_text(encoding="utf-8"))
    adj = json.loads((res_dir / "adjudication_p4_1/adjudication_summary_p4_1.json").read_text(encoding="utf-8"))
    raw = json.loads((res_dir / "challenge_benchmark_results.json").read_text(encoding="utf-8"))

    arms = ["C0", "C1", "C2"]
    conf = [adj_p3["exp1"]["methodological_conformity"][a] for a in arms]
    sem = [adj["exp1_exploratory_semantic"]["consensus_min"]["means"][a] for a in arms]
    rel = [adj_p3["exp1"]["execution_reliability"][a] for a in arms]

    fig, axes = plt.subplots(1, 3, figsize=(PRINT_W, 2.75), constrained_layout=True)
    x = np.arange(len(arms))
    w = 0.25

    ax = axes[0]
    c_constructs = ["#6A3D9A", "#E69F00", "#B15928"]
    ax.bar(x - w, conf, w, color=c_constructs[0], label="Oracle conformity")
    ax.bar(x, sem, w, color=c_constructs[1], label="Dual-rater consensus")
    ax.bar(x + w, rel, w, color=c_constructs[2], label="Exec. reliability")
    for xi, (vc, vs, vr) in enumerate(zip(conf, sem, rel)):
        ax.text(xi - w, vc + 0.02, f"{vc:.2f}", ha="center", va="bottom", fontsize=5.8)
        ax.text(xi, vs + 0.09, f"{vs:.2f}", ha="center", va="bottom", fontsize=5.8)
        ax.text(xi + w, vr + 0.02, f"{vr:.2f}", ha="center", va="bottom", fontsize=5.8)

    trials = exp1_raw["trials"]
    tids_e1 = sorted({tr["task_id"] for tr in trials})
    costs = [float(np.mean([np.mean([tr["total_cost_usd"] for tr in trials if tr["task_id"] == tid and tr["arm"] == a]) for tid in tids_e1])) for a in arms]
    ax.text(
        0.50, 0.97,
        f"Cost: C0 ${costs[0]:.3f}, C1 ${costs[1]:.3f}, C2 ${costs[2]:.3f}",
        transform=ax.transAxes, ha="center", va="top", fontsize=6.0,
        bbox=dict(boxstyle="round,pad=0.18", fc="#F7F9FC", ec="#6A3D9A", lw=0.6),
    )
    ax.set_xticks(x)
    ax.set_xticklabels(arms)
    ax.set_ylim(0.0, 1.85)
    ax.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
    ax.set_ylabel("Score / completion rate")
    ax.set_title("A. Exp. 1 (n=18 Tasks)", fontweight="bold")
    ax.legend(frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC",
              loc="upper left", bbox_to_anchor=(0.01, 0.88), fontsize=5.8, handlelength=1.1)

    c_arms = ["#7F7F7F", "#0072B2", "#009E73"]
    ax1 = axes[1]
    models = ["claude-sonnet-5-5", "claude-haiku-5-5", "gemini-4-carbon-medium"]
    k_lbls = ["Son.", "Hai.", "Gem.", "Pool."]
    keys = models + ["pooled"]
    x2 = np.arange(4)
    for i, a in enumerate(arms):
        conf_vals = [adj_p3["exp2"][k]["methodological_conformity"][a] for k in keys]
        sem_vals = [adj["exp2_exploratory_semantic"][k]["consensus_min"]["means"][a] for k in keys]
        ax1.bar(x2 + (i - 1) * w, conf_vals, w, color=c_arms[i], alpha=0.88, label=a)
        ax1.scatter(x2 + (i - 1) * w, sem_vals, color="#111111", marker="D", s=14, zorder=5,
                    label="Consensus" if i == 0 else None)
    ax1.set_xticks(x2)
    ax1.set_xticklabels(k_lbls)
    ax1.set_ylim(0.0, 1.32)
    ax1.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
    ax1.set_ylabel("Task accuracy (12 tasks)")
    ax1.set_title("B. Exp. 2 Accuracy", fontweight="bold")
    ax1.legend(frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC",
               loc="upper right", fontsize=5.8, ncol=2, handlelength=1.0, columnspacing=0.6)

    ax2 = axes[2]
    rng_l = np.random.default_rng(20261213)
    for i, a in enumerate(arms):
        lats, lo, hi, to_ci_hi = [], [], [], []
        for m in models:
            vals = np.array([tr["elapsed_s"] for tr in raw["trials"] if tr["model"] == m and tr["arm"] == a], dtype=float)
            mv = float(np.mean(vals))
            boot = np.mean(vals[rng_l.integers(0, len(vals), size=(4000, len(vals)))], axis=1)
            blo, bhi = np.percentile(boot, [2.5, 97.5])
            lats.append(mv)
            lo.append(mv - float(blo))
            hi.append(float(bhi) - mv)
            to_ci_hi.append(float(bhi))
        ax2.bar(np.arange(3) + (i - 1) * w, lats, w, yerr=[lo, hi], capsize=2.0,
                color=c_arms[i], label=a, error_kw={"lw": 0.8})
        for mi, m in enumerate(models):
            to_rate = 1.0 - float(np.mean([
                1.0 if (not tr.get("timed_out", False) and isinstance(tr.get("output"), dict) and len(tr["output"]) > 0)
                else 0.0 for tr in raw["trials"] if tr["model"] == m and tr["arm"] == a
            ]))
            if to_rate > 0:
                y_off = 32 if i == 1 else (12 if i == 2 else 6)
                ax2.text(mi + (i - 1) * w, to_ci_hi[mi] + y_off, f"{int(round(to_rate * 100))}%",
                         ha="center", va="bottom", fontsize=6.0, color="#B22222", fontweight="bold")
    ax2.set_xticks(np.arange(3))
    ax2.set_xticklabels(["Son.", "Hai.", "Gem."])
    ax2.set_ylim(0, 345)
    ax2.set_ylabel("Latency (s, 300s cap)")
    ax2.set_title("C. Latency & %TO (red)", fontweight="bold")
    ax2.legend(frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC",
               loc="upper left", fontsize=6.0, handlelength=1.0)

    save(fig, "fig5_agent_benchmarks")


def build_fig_workflows() -> None:
    """Figure 2: Standard JNWB Research Workflows & 9-Step Dual-Gate Closed-Loop Protocol."""
    fig, ax = plt.subplots(figsize=(PRINT_W, 3.35))
    ax.set_xlim(0.0, 10.0)
    ax.set_ylim(0.0, 5.20)
    ax.axis("off")

    def box(x: float, y: float, w: float, h: float, title: str, body: str, fc: str, ec: str, tc: str = C_DARK) -> None:
        p = patches.FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.04,rounding_size=0.09",
            facecolor=fc, edgecolor=ec, linewidth=1.05, zorder=3,
        )
        ax.add_patch(p)
        ax.text(x + w / 2, y + h - 0.14, title, ha="center", va="top",
                fontsize=6.6, fontweight="bold", color=tc, zorder=4)
        ax.text(x + w / 2, y + h / 2 - 0.14, body, ha="center", va="center",
                fontsize=6.1, color="#222222", linespacing=1.18, zorder=4)

    def diamond(cx: float, cy: float, rx: float, ry: float, text: str, fc: str, ec: str) -> None:
        pts = [(cx, cy + ry), (cx + rx, cy), (cx, cy - ry), (cx - rx, cy)]
        poly = patches.Polygon(pts, closed=True, facecolor=fc, edgecolor=ec, linewidth=1.05, zorder=3)
        ax.add_patch(poly)
        ax.text(cx, cy, text, ha="center", va="center", fontsize=6.1, fontweight="bold", color=C_DARK, zorder=4)

    def arrow(x0: float, y0: float, x1: float, y1: float, col: str = C_MUTED, rad: float = 0.0) -> None:
        ax.annotate(
            "", xy=(x1, y1), xytext=(x0, y0),
            arrowprops=dict(arrowstyle="-|>", color=col, lw=1.05,
                            connectionstyle=f"arc3,rad={rad}"),
            zorder=2,
        )

    # Colors: Blue = JNWB software substrate (Steps 2 & 4); Slate = Agent orchestration (Steps 3, 5-8); Green = Human gate (Step 9)
    FC_IN, EC_IN = "#F4F6F9", "#607080"
    FC_JNWB, EC_JNWB = "#EBF5FB", C_BLUE
    FC_ORCH, EC_ORCH = "#FDF6EC", C_ORANGE
    FC_HUM, EC_HUM = "#EAF7F1", C_GREEN

    # Top row (y = 3.65..4.90): Steps 1 -> 2 -> 3 -> 4
    box(0.10, 3.65, 1.55, 1.25, "1. Inputs", "Data $D$\nMetadata $M$\nLiterature $L$", FC_IN, EC_IN)
    diamond(2.45, 4.28, 0.56, 0.50, "2. $D$ in\nNWB?", FC_JNWB, EC_JNWB)
    box(1.78, 2.60, 1.75, 0.78, "2b. jnwb.devour", "from_arrays / _mat / _mne\nwrite_nwb(verify=True)", FC_JNWB, EC_JNWB, C_BLUE)
    box(3.65, 3.65, 2.45, 1.25, "3. Inspect & Initialize State",
        "Read $L, M$; inspect $D$\nForm methods $C$ & hypotheses $H$\n$S_0 = (D, M, L, C, H)$", FC_ORCH, EC_ORCH, "#A04000")
    box(6.65, 3.65, 3.20, 1.25, "4. Analyze & Explore (JNWB)",
        "279 ops · 5-layer contracts · 14 skills\nConfound controls & negative checks\nReceipted results $R_t = f(S_t)$", FC_JNWB, EC_JNWB, C_BLUE)

    arrow(1.68, 4.28, 1.88, 4.28)
    arrow(3.03, 4.28, 3.62, 4.28)
    ax.text(3.32, 4.38, "Yes", ha="center", va="bottom", fontsize=6.0, color=C_GREEN, fontweight="bold")
    arrow(2.45, 3.76, 2.45, 3.41, C_BLUE)
    ax.text(2.54, 3.58, "No", ha="left", va="center", fontsize=6.0, color=C_ORANGE, fontweight="bold")
    arrow(3.56, 2.98, 4.25, 3.62, C_BLUE, rad=0.18)
    arrow(6.14, 4.28, 6.62, 4.28)

    # Row 2 (y = 0.95..2.10): Steps 5 -> 6 -> 7 -> 8 -> 9
    box(0.10, 0.95, 1.75, 1.15, "5. Compose Draft", "Main, supplement,\nappendices, receipts,\nreviewer letter ($\\mathcal{D}_t$)", FC_ORCH, EC_ORCH, "#A04000")
    box(2.15, 0.95, 1.85, 1.15, "6. Reviewer Agents", "$n$ read-only reviewers\n(e.g., $n=3$) inspect\n$\\mathcal{D}_t, R_t \\to E_t$", FC_ORCH, EC_ORCH, "#A04000")
    box(4.30, 0.95, 1.75, 1.15, "7. Update State", "$S_{t+1} \\leftarrow$\nUpdate$(S_t, R_t, \\mathcal{D}_t, E_t)$", FC_ORCH, EC_ORCH, "#A04000")
    diamond(6.95, 1.52, 0.68, 0.56, "8. All $e_i$\nACCEPT?", FC_ORCH, EC_ORCH)
    box(8.05, 0.95, 1.85, 1.15, "9. Human Gate", "Review digest &\ndecision letter.\nAccept $\\to$ release", FC_HUM, EC_HUM, "#006B4F")

    # Planar Step 4 -> Step 5 connector strictly BELOW Step 2b (y=2.36) and LEFT of Step 8 feedback (x=6.72)
    ax.plot([6.72, 6.72, 0.98, 0.98], [3.63, 2.36, 2.36, 2.16], color=C_MUTED, lw=1.05, zorder=2)
    ax.annotate("", xy=(0.98, 2.13), xytext=(0.98, 2.25),
                arrowprops=dict(arrowstyle="-|>", color=C_MUTED, lw=1.05), zorder=2)

    arrow(1.88, 1.52, 2.12, 1.52)
    arrow(4.03, 1.52, 4.27, 1.52)
    arrow(6.08, 1.52, 6.26, 1.52)
    arrow(7.65, 1.52, 8.02, 1.52, C_GREEN)
    ax.text(7.83, 1.62, "Yes", ha="center", va="bottom", fontsize=6.0, color=C_GREEN, fontweight="bold")

    # Feedback loop: Step 8 (No) -> Step 4 (strictly to the RIGHT of x=6.72, zero crossings!)
    arrow(7.15, 2.02, 7.65, 3.62, C_ORANGE, rad=-0.08)
    ax.text(7.48, 2.86, "No\n(revise)", ha="left", va="center", fontsize=5.9, color=C_ORANGE, fontweight="bold")

    # Feedback loop: Step 9 (Revise) -> Step 4
    arrow(8.98, 2.13, 8.98, 3.62, C_GREEN, rad=0.0)
    ax.text(9.06, 2.86, "Revise\n(update $S$)", ha="left", va="center", fontsize=5.9, color="#006B4F", fontweight="bold")

    # Bottom legend bar with colored square swatches
    leg_bar = patches.FancyBboxPatch(
        (0.10, 0.12), 9.80, 0.56,
        boxstyle="round,pad=0.03,rounding_size=0.07",
        facecolor="#F8F9FA", edgecolor="#CCCCCC", linewidth=0.8, zorder=2,
    )
    ax.add_patch(leg_bar)
    swatches = [
        (0.45, FC_JNWB, EC_JNWB, "JNWB substrate (Steps 2, 4)"),
        (3.45, FC_ORCH, EC_ORCH, "External agent orchestration (Steps 3, 5–8)"),
        (7.35, FC_HUM, EC_HUM, "Human authority (Step 9)"),
    ]
    for sx, sfc, sec, slbl in swatches:
        ax.add_patch(patches.Rectangle((sx, 0.29), 0.22, 0.22, facecolor=sfc, edgecolor=sec, lw=1.0, zorder=4))
        ax.text(sx + 0.30, 0.40, slbl, ha="left", va="center", fontsize=6.0, fontweight="bold", color=C_DARK, zorder=4)

    fig.subplots_adjust(left=0.005, right=0.995, top=0.995, bottom=0.005)
    save(fig, "fig_standard_workflows")


def build_fig_replications_highlights() -> None:
    """Figure 6: 6-Panel Highlights from the 6 x 10 = 60 Canonical Replications Battery (p8.0)."""
    p8 = json.loads((REPO / "artifacts/manuscript/results/p8_0_replications.json").read_text(encoding="utf-8"))
    fams = p8["families"]
    by_id = {r["id"]: r for flist in fams.values() for r in flist}

    fig, axes = plt.subplots(2, 3, figsize=(PRINT_W, 4.15), constrained_layout=True)

    # Panel A (Spectral): Donoghue aperiodic_fit exponent recovery & knee bias (R1.5, R1.6)
    ax = axes[0, 0]
    r15, r16 = by_id["R1.5"]["metrics"], by_id["R1.6"]["metrics"]
    t_chi = np.array(r15["true_exponents"])
    e_chi = np.array(r15["estimated_exponents"])
    ax.plot([0.3, 2.2], [0.3, 2.2], ":", color="#888888", lw=0.9)
    ax.plot(t_chi, e_chi, "o-", color=C_BLUE, lw=1.4, ms=4.5, label="Fixed (exact)")
    ax.scatter([2.0], [r16["knee_mode_exp"]], color=C_GREEN, marker="s", s=30, zorder=5, label=f"Knee ({r16['knee_mode_exp']:.2f})")
    ax.scatter([2.0], [r16["fixed_mode_exp"]], color=C_ORANGE, marker="X", s=36, zorder=5, label=f"Fixed on knee ({r16['fixed_mode_exp']:.2f})")
    ax.set_xlabel("True exponent $\\chi$")
    ax.set_ylabel("Estimated $\\hat{\\chi}$")
    ax.set_title("A. Spectral: Aperiodic & Knee", fontweight="bold")
    ax.set_xlim(0.3, 2.25)
    ax.set_ylim(0.3, 2.25)
    ax.legend(loc="upper left", frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC", fontsize=5.6)

    # Panel B (PAC & Phase): Vinck PPC vs PLV sample-size bias (R3.10) + Tort bimodal inset (R3.2)
    ax = axes[0, 1]
    r310 = by_id["R3.10"]["metrics"]
    r32 = by_id["R3.2"]["metrics"]
    ns = r310["n_trials"]
    ax.plot(ns, r310["plv_null_mean"], "o-", color=C_ORANGE, lw=1.4, ms=4.2, label="PLV (biased)")
    ax.plot(ns, r310["ppc_null_mean"], "s-", color=C_GREEN, lw=1.4, ms=4.2, label="PPC (unbiased)")
    ax.axhline(0.0, color="#888888", lw=0.7, ls=":")
    ax.set_xscale("log")
    ax.set_xticks(ns)
    ax.set_xticklabels([str(n) for n in ns])
    ax.set_xlabel("Trials $N$ (uniform null)")
    ax.set_ylabel("Mean null value")
    ax.set_ylim(-0.04, 0.36)
    ax.set_title("B. Phase: PPC vs. PLV & Bimodal", fontweight="bold")
    ax.legend(loc="upper right", frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC", fontsize=5.7)
    ax.text(0.97, 0.66, f"Bimodal PAC (R3.2):\nMI={r32['bimodal_mi']:.3f} vs MVL={r32['bimodal_mvl_norm']:.3f}",
            transform=ax.transAxes, ha="right", va="center", fontsize=5.6,
            bbox=dict(boxstyle="round,pad=0.18", facecolor="#FFF8EE", edgecolor=C_ORANGE, lw=0.65))

    # Panel C (Connectivity): Nolte Im(Coh) (R4.1), Bastos bipolar (R4.4), Schreiber nonlinear TE (R4.10)
    ax = axes[0, 2]
    r41, r44, r410 = by_id["R4.1"]["metrics"], by_id["R4.4"]["metrics"], by_id["R4.10"]["metrics"]
    vals_c = [r41["std_coherence_mean"], r41["abs_imag_coherency"], r44["raw_mean_coherence"], r44["bipolar_mean_coherence"]]
    cols_c = [C_ORANGE, C_GREEN, C_ORANGE, C_GREEN]
    ax.bar(np.arange(4), vals_c, width=0.58, color=cols_c, alpha=0.90)
    for i, v in enumerate(vals_c):
        ax.text(i, v + 0.03, f"{v:.2f}", ha="center", va="bottom", fontsize=5.7, fontweight="bold")
    ax.set_xticks(np.arange(4))
    ax.set_xticklabels(["Coh\n0-lag", "|Im|\n0-lag", "Mono\nref", "Bip.\nref"], fontsize=5.9)
    ax.set_ylabel("Coherence / |Im(Coh)|")
    ax.set_ylim(0.0, 1.22)
    ax.set_title("C. Connectivity Controls", fontweight="bold")
    ax.text(0.97, 0.94, f"Nonlinear TE (R4.10):\nTE={r410['te_x_to_y_bits']:.2f} vs GC={r410['linear_granger_x_to_y']:.3f}",
            transform=ax.transAxes, ha="right", va="top", fontsize=5.5,
            bbox=dict(boxstyle="round,pad=0.16", facecolor="#EBF5FB", edgecolor=C_BLUE, lw=0.65))

    # Panel D (Spiking & Pop): Churchland Fano (R5.2) & Shinomoto ISI CV (R5.4) & Varma-Simon CV (R5.7)
    ax = axes[1, 0]
    r52, r54, r57 = by_id["R5.2"]["metrics"], by_id["R5.4"]["metrics"], by_id["R5.7"]["metrics"]
    vals_d = [r52["ff_pre_median"], r52["ff_post_median"], r54["cv_regular"], r54["cv_poisson"], r54["cv_bursty"]]
    cols_d = [C_ORANGE, C_GREEN, C_SKY, C_BLUE, C_PURPLE]
    ax.bar(np.arange(5), vals_d, width=0.58, color=cols_d, alpha=0.90)
    ax.axhline(1.0, color="#666666", lw=0.75, ls="--")
    for i, v in enumerate(vals_d):
        ax.text(i, v + 0.06, f"{v:.2f}", ha="center", va="bottom", fontsize=5.6, fontweight="bold")
    ax.set_xticks(np.arange(5))
    ax.set_xticklabels(["FF\npre", "FF\npost", "CV\nreg", "CV\nPoi", "CV\nbur"], fontsize=5.8)
    ax.set_ylabel("Fano factor / ISI CV")
    ax.set_ylim(0.0, max(vals_d) * 1.28)
    ax.set_title("D. Spiking: Fano & ISI CV", fontweight="bold")
    ax.text(0.03, 0.94, f"Nested CV null (R5.7): {r57['nested_cv_accuracy']:.2f}",
            transform=ax.transAxes, ha="left", va="top", fontsize=5.5,
            bbox=dict(boxstyle="round,pad=0.16", facecolor="#EDF8F4", edgecolor=C_GREEN, lw=0.65))

    # Panel E (Statistics): Clopper-Pearson vs Wald coverage (R6.5) + Cluster FWER (R6.1)
    ax = axes[1, 1]
    r65, r61 = by_id["R6.5"]["metrics"], by_id["R6.1"]["metrics"]
    ps = ["0.05", "0.2", "0.5"]
    x_e = np.arange(3)
    w_e = 0.34
    cp_v = [r65["cp_coverage"][p] * 100 for p in ps]
    wa_v = [r65["wald_coverage"][p] * 100 for p in ps]
    ax.bar(x_e - w_e / 2, cp_v, w_e, color=C_GREEN, label="Clopper-Pearson")
    ax.bar(x_e + w_e / 2, wa_v, w_e, color=C_ORANGE, label="Wald")
    ax.axhline(95.0, color=C_DARK, lw=0.8, ls="--")
    for i, (vc, vw) in enumerate(zip(cp_v, wa_v)):
        ax.text(i - w_e / 2, vc + 1.5, f"{vc:.0f}%", ha="center", va="bottom", fontsize=5.5)
        ax.text(i + w_e / 2, vw + 1.5, f"{vw:.0f}%", ha="center", va="bottom", fontsize=5.5)
    ax.set_xticks(x_e)
    ax.set_xticklabels(["p=0.05", "p=0.20", "p=0.50"], fontsize=6.0)
    ax.set_ylabel("95% CI coverage (n=20)")
    ax.set_ylim(50, 114)
    ax.set_title("E. Stats: Coverage & FWER", fontweight="bold")
    ax.legend(loc="lower right", frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC", fontsize=5.6)
    ax.text(0.03, 0.94, f"Cluster FWER (R6.1): {r61['empirical_fwer']:.3f}",
            transform=ax.transAxes, ha="left", va="top", fontsize=5.5,
            bbox=dict(boxstyle="round,pad=0.16", facecolor="#F7F9FC", edgecolor=C_BLUE, lw=0.65))

    # Panel F (Scorecard): 6 x 10 = 60 Replications by Family & Control Type
    ax = axes[1, 2]
    fam_labels = ["1. Spectral", "2. Laminar", "3. PAC/Phase", "4. Connect.", "5. Spiking/RF", "6. Stats/QC"]
    fam_keys = list(fams.keys())
    cats = ["Positive oracle", "Null calibration", "Confound control", "Boundary / public / contract"]
    cat_cols = [C_BLUE, C_GREEN, C_ORANGE, C_PURPLE]
    y_f = np.arange(len(fam_keys))
    left = np.zeros(len(fam_keys))
    for cat, col in zip(cats, cat_cols):
        cnts = []
        for fk in fam_keys:
            if cat == "Boundary / public / contract":
                c = sum(1 for r in fams[fk] if r["control_type"] not in ("Positive oracle", "Null calibration", "Confound control"))
            else:
                c = sum(1 for r in fams[fk] if r["control_type"] == cat)
            cnts.append(c)
        cnts_arr = np.array(cnts, dtype=float)
        ax.barh(y_f, cnts_arr, left=left, height=0.60, color=col, alpha=0.90, label=cat.split()[0])
        left += cnts_arr
    ax.set_yticks(y_f)
    ax.set_yticklabels(fam_labels, fontsize=5.9)
    ax.set_ylim(6.6, -0.6)
    ax.set_xlim(0, 11.2)
    ax.set_xticks([0, 5, 10])
    ax.set_xlabel("Replications per family (60 total)")
    ax.set_title("F. 6 x 10 Replication Battery", fontweight="bold")
    ax.legend(loc="lower center", frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC", fontsize=5.3, ncol=4, columnspacing=0.45, handlelength=0.8, handletextpad=0.3)

    save(fig, "fig6_replications_highlights")


if __name__ == "__main__":
    stage_museum_figures()
    build_fig_workflows()
    build_fig2_p7()
    build_fig3_p7()
    build_fig4_p7()
    build_fig5_p7()
    build_fig_replications_highlights()
