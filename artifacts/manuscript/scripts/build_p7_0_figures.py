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
            fig.axes[2].set_ylim(0.0, 1.48)
            leg2 = fig.axes[2].get_legend()
            if leg2 is not None:
                leg2.set_bbox_to_anchor((0.99, 0.99))
                leg2._loc = 1  # upper right, well above 0.98 bars at ylim=1.48
            for txt in fig.axes[2].texts:
                if "Within-trial swap" in txt.get_text():
                    txt.set_text("Within-trial swap: $p \\leq 0.001$\n(post vs. pre; cond. exch.)")
                    txt.set_position((0.02, 0.96))
                    txt.set_va("top")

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


if __name__ == "__main__":
    stage_museum_figures()
    build_fig2_p7()
    build_fig3_p7()
    build_fig4_p7()
    build_fig5_p7()
