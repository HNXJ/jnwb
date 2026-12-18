#!/usr/bin/env python3
"""Build 1:1 print-width (6.74 in main / 6.70 in supp), TrueType (pdf.fonttype=42),
>= 6.0 pt publication figures for fig2, fig5, and figS1 in artifacts/manuscript/figures/p6_0/.
"""
from __future__ import annotations

import json
import pathlib
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[2]
RES_DIR = REPO_ROOT / "artifacts" / "manuscript" / "results"
OUT_P6 = SCRIPT_DIR.parent / "figures" / "p6_0"
OUT_P6.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(SCRIPT_DIR))
import build_p5_1_figures as leg  # noqa: E402

PRINT_W_MAIN = 6.74  # exact LaTeX \textwidth (485.28 pt)
PRINT_W_SUPP = 6.70  # exact Supplement \textwidth (482.40 pt)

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
    "font.size": 7.0,
    "axes.titlesize": 7.6,
    "axes.labelsize": 7.0,
    "xtick.labelsize": 6.3,
    "ytick.labelsize": 6.3,
    "legend.fontsize": 6.0,
})


def _save(fig: plt.Figure, name: str) -> None:
    fig.savefig(OUT_P6 / f"{name}.pdf")
    fig.savefig(OUT_P6 / f"{name}.png", dpi=220)
    plt.close(fig)
    print(f"wrote {name}.{{pdf,png}}")


def build_fig2_1to1() -> None:
    """Rebuild Fig. 2 (DANDI 000253) at exact 6.74 in print width with >=6.0 pt fonts."""
    leg.OUT_DIR = OUT_P6
    _orig_subplots = plt.subplots
    _orig_save = leg._save

    def _patched_subplots(*args, **kwargs):
        kwargs["figsize"] = (PRINT_W_MAIN, 4.85)
        kwargs["constrained_layout"] = True
        return _orig_subplots(*args, **kwargs)

    def _patched_save(fig: plt.Figure, name: str) -> None:
        # Clean up Panel B/C/D titles, legend positions and font sizes for 1:1 6.74 in width
        if len(fig.axes) >= 4:
            fig.axes[1].set_title("B. Unit 249 vs. Comparator Unit 3 PSTH", fontsize=7.4)
            fig.axes[2].set_ylim(0.0, 1.54)
            fig.axes[3].set_title("D. VISpm LFP: Estimand & CSD Smoothing", fontsize=7.4)
            for txt in fig.axes[2].texts:
                if "Within-trial swap" in txt.get_text():
                    txt.set_text("Within-trial swap null: p <= 0.001\n(cond. on exchangeability)")
                    txt.set_position((0.02, 0.80))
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
        _save(fig, name)

    plt.subplots = _patched_subplots
    leg._save = _patched_save
    try:
        leg.build_fig2_dandi_workflow()
    finally:
        plt.subplots = _orig_subplots
        leg._save = _orig_save


def build_fig5_1to1() -> None:
    """Rebuild Fig. 5 (Agent Benchmarks) at exact 6.74 in print width with distinct construct vs arm palettes."""
    adj_p3 = json.loads((RES_DIR / "blinded_adjudication_p3.json").read_text(encoding="utf-8"))
    exp1_raw = json.loads((RES_DIR / "agentic_benchmark_results.json").read_text(encoding="utf-8"))
    adj = json.loads((RES_DIR / "adjudication_p4_1" / "adjudication_summary_p4_1.json").read_text(encoding="utf-8"))
    raw = json.loads((RES_DIR / "challenge_benchmark_results.json").read_text(encoding="utf-8"))

    arms = ["C0", "C1", "C2"]
    conf = [adj_p3["exp1"]["methodological_conformity"][a] for a in arms]
    sem = [adj["exp1_exploratory_semantic"]["consensus_min"]["means"][a] for a in arms]
    rel = [adj_p3["exp1"]["execution_reliability"][a] for a in arms]

    fig, axes = plt.subplots(1, 3, figsize=(PRINT_W_MAIN, 2.75), constrained_layout=True)
    x = np.arange(len(arms))
    w = 0.25

    # Panel A: DISTINCT construct palette (purple / amber / brown) — never reused for arms!
    ax = axes[0]
    c_constructs = ["#6A3D9A", "#E69F00", "#B15928"]
    ax.bar(x - w, conf, w, color=c_constructs[0], label="Oracle conformity")
    ax.bar(x, sem, w, color=c_constructs[1], label="Blinded consensus")
    ax.bar(x + w, rel, w, color=c_constructs[2], label="Exec. reliability")
    for xi, (vc, vs, vr) in enumerate(zip(conf, sem, rel)):
        ax.text(xi - w, vc + 0.02, f"{vc:.2f}", ha="center", va="bottom", fontsize=6.0, rotation=45)
        ax.text(xi, vs + 0.02, f"{vs:.2f}", ha="center", va="bottom", fontsize=6.0, rotation=45)
        ax.text(xi + w, vr + 0.02, f"{vr:.2f}", ha="center", va="bottom", fontsize=6.0, rotation=45)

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
    ax.set_ylim(0.0, 1.82)
    ax.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
    ax.set_ylabel("Score / completion rate")
    ax.set_title("A. Exp. 1 (n=18 Tasks)", fontweight="bold")
    ax.legend(frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC",
              loc="upper left", bbox_to_anchor=(0.01, 0.88), fontsize=6.0, handlelength=1.1)

    # Panels B & C: Arm palette (gray / blue / green)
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
                    label="Blinded" if i == 0 else None)
    ax1.set_xticks(x2)
    ax1.set_xticklabels(k_lbls)
    ax1.set_ylim(0.0, 1.32)
    ax1.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
    ax1.set_ylabel("Task accuracy (12 tasks)")
    ax1.set_title("B. Exp. 2 Accuracy", fontweight="bold")
    ax1.legend(frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC",
               loc="upper right", fontsize=6.0, ncol=2, handlelength=1.0, columnspacing=0.6)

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

    _save(fig, "fig5_agent_benchmarks")


def build_figS1_1to1() -> None:
    """Rebuild Fig. S1 at exact 6.70 in supplement width (stacked 2x1) with >=6.0 pt fonts."""
    d_p3 = json.loads((RES_DIR / "vflip_gi_investigation_p3.json").read_text(encoding="utf-8"))
    raw = json.loads((RES_DIR / "challenge_benchmark_results.json").read_text(encoding="utf-8"))
    tasks = json.loads((REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "challenge" / "challenge_tasks.json").read_text(encoding="utf-8"))["tasks"]

    fig, (ax0, ax1) = plt.subplots(2, 1, figsize=(PRINT_W_SUPP, 5.20),
                                   gridspec_kw={"height_ratios": [1.0, 1.35]},
                                   constrained_layout=True)

    # Panel A: 5-estimator null specificity
    est_keys = ["vflip", "vflip2", "vflip_gi", "gi_ols_detrend", "gi_robust_dualband"]
    est_short = ["vFLIP", "vFLIP2", "vFLIP-GI", "GI-OLS (proto)", "GI-Robust (proto)"]
    reg_keys = ["snr0_ar1", "gamma_only_ramp", "beta_only_ramp", "aperiodic_1f_tilt", "impedance_tilt", "broadband_ramp"]
    reg_lbls = ["SNR=0 AR(1)", "Gamma ramp", "Beta ramp", "1/f tilt", "Imped. tilt", "Broad. ramp"]
    cols = ["#7F7F7F", "#D55E00", "#0072B2", "#CC79A7", "#009E73"]

    x = np.arange(len(reg_keys))
    w = 0.15
    null_tbl = d_p3["stream_b_nulls"]
    for ei, (ek, es, col) in enumerate(zip(est_keys, est_short, cols)):
        vals = [null_tbl[rk][ek]["fpr"] for rk in reg_keys]
        lo = [null_tbl[rk][ek]["fpr"] - null_tbl[rk][ek]["ci_95"][0] for rk in reg_keys]
        hi = [null_tbl[rk][ek]["ci_95"][1] - null_tbl[rk][ek]["fpr"] for rk in reg_keys]
        ax0.bar(x + (ei - 2) * w, vals, w, yerr=[lo, hi], capsize=1.5, color=col, alpha=0.90,
                label=es, error_kw={"lw": 0.8})
    ax0.axhline(0.05, color="#222222", lw=0.75, ls="--")
    ax0.set_xticks(x)
    ax0.set_xticklabels(reg_lbls, fontsize=6.4)
    ax0.set_ylim(0, 1.32)
    ax0.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
    ax0.set_ylabel("False-positive rate")
    ax0.set_title("A. Five-Estimator Null Specificity (n=500 per cell)", fontweight="bold")
    ax0.legend(loc="upper right", ncol=3, frameon=True, facecolor="white", framealpha=0.95,
               edgecolor="#CCCCCC", fontsize=6.0, handlelength=1.1, columnspacing=0.8)

    # Panel B: 12x9 Exp. 2 heatmap
    tids = [t["id"] for t in tasks]
    models = ["claude-sonnet-5-5", "claude-haiku-5-5", "gemini-4-carbon-medium"]
    m_tag = ["Son", "Hai", "Gem"]
    arms = ["C0", "C1", "C2"]
    mat = np.zeros((len(tids), 9))
    stars = [[""] * 9 for _ in tids]
    col_lbls = []
    for mi, m in enumerate(models):
        for ai, a in enumerate(arms):
            col_lbls.append(f"{m_tag[mi]}\n{a}")
            ci = mi * 3 + ai
            for ti, tid in enumerate(tids):
                sub = [tr for tr in raw["trials"] if tr["task_id"] == tid and tr["model"] == m and tr["arm"] == a]
                mat[ti, ci] = float(np.mean([tr["score"] for tr in sub]))
                n_to = sum(1 for tr in sub if tr.get("timed_out", False))
                stars[ti][ci] = "*" * n_to

    im = ax1.imshow(mat, aspect="auto", cmap="viridis", vmin=0.0, vmax=1.0)
    for ti in range(len(tids)):
        for ci in range(9):
            v = mat[ti, ci]
            tc = "black" if v > 0.65 else "white"
            ax1.text(ci, ti, f"{v:.2f}{stars[ti][ci]}", ha="center", va="center",
                     fontsize=6.2, color=tc, fontweight="bold")
    ax1.set_xticks(np.arange(9))
    ax1.set_xticklabels(col_lbls, fontsize=6.4)
    ax1.set_yticks(np.arange(len(tids)))
    ax1.set_yticklabels(tids, fontsize=6.4)
    ax1.set_title("B. Experiment 2 Oracle Conformity (12 Tasks x 9 Model-Arm Cells; * = timeout)", fontweight="bold")
    cbar = fig.colorbar(im, ax=ax1, fraction=0.025, pad=0.02)
    cbar.ax.tick_params(labelsize=6.2)

    _save(fig, "figS1_vflip_nulls_and_exp2_grid")


if __name__ == "__main__":
    build_fig2_1to1()
    build_fig5_1to1()
    build_figS1_1to1()
