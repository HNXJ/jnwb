#!/usr/bin/env python3
"""Build upgraded 1:1 print-width (485.28 pt), TrueType (pdf.fonttype=42) figures
for the JNWB p8.3/p8.4 proposal into artifacts/manuscript/p8_3_proposal/figures/.

Does not touch frozen artifacts/manuscript/figures/p7_0/ or p6_0/.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.gridspec as gridspec
import matplotlib.patches as patches
import matplotlib.pyplot as plt
import numpy as np

REPO = Path(__file__).resolve().parents[4]
SCRIPTS_DIR = REPO / "artifacts/manuscript/scripts"
P6_FIG = REPO / "artifacts/manuscript/figures/p6_0"
OUT = REPO / "artifacts/manuscript/p8_3_proposal/figures"
OUT.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(SCRIPTS_DIR))
import build_p7_0_figures as p7f  # noqa: E402

PRINT_W = 6.74
C_BLUE = "#0072B2"
C_ORANGE = "#D55E00"
C_GREEN = "#009E73"
C_PURPLE = "#CC79A7"
C_YELLOW = "#E69F00"
C_SKY = "#56B4E9"
C_DARK = "#222222"
C_MUTED = "#555555"

# Shared canonical estimator palette across Fig. 4 (fig3_vflip_progression) & Fig. S1
VFLIP_COLORS = {
    "vflip": "#7F7F7F",
    "vflip2": C_MUTED,
    "vflip_gi": C_ORANGE,
    "ap_perm": C_GREEN,
    "ap_phase": C_BLUE,
    "gi_ols": C_PURPLE,
    "gi_robust": C_YELLOW,
}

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
    "axes.titlesize": 7.6,
    "axes.labelsize": 7.2,
    "xtick.labelsize": 6.4,
    "ytick.labelsize": 6.4,
    "legend.fontsize": 6.0,
})


def save(fig: plt.Figure, stem: str) -> None:
    fig.savefig(OUT / f"{stem}.pdf")
    fig.savefig(OUT / f"{stem}.png", dpi=220)
    plt.close(fig)
    print(f"wrote {OUT / stem}.{{pdf,png}}")


def _task_bootstrap_ci(
    task_vals: dict[str, list[float]], n_boot: int = 10000, seed: int = 20261213
) -> tuple[float, float, float]:
    """Task-level paired mean with 95% nonparametric bootstrap CI (10,000 resamples)."""
    means = np.array([float(np.mean(v)) for v in task_vals.values()], dtype=float)
    pt = float(np.mean(means))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(means), size=(n_boot, len(means)))
    boot = means[idx].mean(axis=1)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    return pt, max(0.0, pt - float(lo)), max(0.0, float(hi) - pt)


def build_fig1_p83() -> None:
    """Figure 1: Signal-agnostic architecture with v0.3.6 label, >=6.4 pt text, and live CUDA footnote."""
    bench_path = REPO / "artifacts/manuscript/p8_3_proposal/results/cpu_gpu_benchmark_v036.json"
    if bench_path.exists():
        bdata = json.loads(bench_path.read_text(encoding="utf-8"))
        n_ok = bdata["summary"]["n_cuda_executed"]
        n_tot = bdata["summary"]["n_functions"]
        w_rel = bdata["summary"]["worst_max_rel_diff"]
        cuda_note = (
            f"*CUDA f64/c128 parity verified live on RTX A4000 (v0.3.6, {n_ok}/{n_tot} exports, "
            f"worst rel. diff {w_rel:.1e}; Table 3); Metal (JAX f32, complex_tfr only) unverified on hardware."
        )
    else:
        cuda_note = (
            "*CUDA float64 parity verified on RTX A4000 (Table 3; 9 CuPy + 1 PyTorch export); "
            "Metal (JAX f32, complex_tfr only) unverified on Apple Silicon."
        )

    fig, ax = plt.subplots(figsize=(PRINT_W, 3.30))
    ax.set_xlim(0, 10.0)
    ax.set_ylim(-0.08, 4.76)
    ax.axis("off")

    def box(x, y, w, h, title, body, fc, ec, title_c=C_DARK, body_fs=6.5, title_fs=7.5):
        rect = patches.FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.05,rounding_size=0.10",
            facecolor=fc, edgecolor=ec, linewidth=1.1, zorder=2,
        )
        ax.add_patch(rect)
        ax.text(
            x + w / 2, y + h - 0.20, title,
            ha="center", va="top", fontsize=title_fs, fontweight="bold",
            color=title_c, zorder=4,
        )
        ax.text(
            x + w / 2, y + h - 0.48, body,
            ha="center", va="top", fontsize=body_fs, color="#222222",
            linespacing=1.26, zorder=4,
        )

    box(0.10, 3.36, 3.05, 1.24, "1. NWB-Native Entry",
        "NWBFile / DANDI 000253\nCSR spike trains, LFP epochs,\nelectrode tables & tick clocks",
        "#EDF4FA", C_BLUE, C_BLUE)
    box(3.48, 3.36, 3.05, 1.24, "2. MNE-Python Bridge",
        "Raw / Epochs / Evoked\nMatched Welch PSD (9.4e-16),\nPAC, comodulogram, stratification",
        "#EDF8F4", C_GREEN, C_GREEN)
    box(6.85, 3.36, 3.05, 1.24, "3. Signal-Agnostic Arrays",
        "Plain NumPy (LFP, iEEG, EEG,\nMEG, MUAe, spikes, generic)\nStrict non-pooling refusal",
        "#FDF4EC", C_ORANGE, C_ORANGE)

    for cx in [1.62, 5.00, 8.38]:
        ax.annotate(
            "", xy=(cx, 2.80), xytext=(cx, 3.34),
            arrowprops=dict(arrowstyle="-|>", color=C_MUTED, lw=1.0, ls="--"),
            zorder=1,
        )

    band = patches.FancyBboxPatch(
        (0.10, 1.17), 9.80, 1.62,
        boxstyle="round,pad=0.05,rounding_size=0.10",
        facecolor="#F7F7FA", edgecolor="#555566", linewidth=1.1, zorder=2,
    )
    ax.add_patch(band)
    ax.text(
        5.00, 2.68,
        "Five-Layer Scientific Contract Architecture (jnwb v0.3.6, Table 2)",
        ha="center", va="top", fontsize=7.6, fontweight="bold", color=C_DARK,
        bbox=dict(boxstyle="round,pad=0.15", facecolor="#F7F7FA", edgecolor="none"),
        zorder=5,
    )

    layers = [
        ("L1: Signature\nParity", "Dev-time\nAST vs. docs", C_BLUE),
        ("L2: Static\nDeclarations", "Inspectable\nestimand specs", C_GREEN),
        ("L3: Runtime\nPreconditions", "Refuses invalid\nunits & pooling", C_ORANGE),
        ("L4: Mutation\nSensitivity", "124 core ops\nmutant-tested", C_PURPLE),
        ("L5: Statistical\nAssumptions", "Human-owned\nnulls & design", C_DARK),
    ]
    lw_box, gap, x0 = 1.78, 0.14, 0.27
    for i, (lt, lb, col) in enumerate(layers):
        lx = x0 + i * (lw_box + gap)
        pill = patches.FancyBboxPatch(
            (lx, 1.30), lw_box, 1.06,
            boxstyle="round,pad=0.03,rounding_size=0.08",
            facecolor="white", edgecolor=col, linewidth=1.0, zorder=3,
        )
        ax.add_patch(pill)
        ax.text(lx + lw_box / 2, 2.26, lt, ha="center", va="top",
                fontsize=6.5, fontweight="bold", color=col, linespacing=1.12, zorder=4)
        ax.text(lx + lw_box / 2, 1.76, lb, ha="center", va="top",
                fontsize=6.4, color="#333333", linespacing=1.18, zorder=4)

    bot = patches.FancyBboxPatch(
        (0.10, 0.24), 9.80, 0.66,
        boxstyle="round,pad=0.04,rounding_size=0.08",
        facecolor="#EEF2F6", edgecolor="#778899", linewidth=0.9, zorder=2,
    )
    ax.add_patch(bot)
    ax.text(
        5.00, 0.57,
        "279 Public Symbols (268 Lazy)  ·  CPU / CUDA (CuPy, PyTorch) & Metal (JAX f32*)  ·  Typed Results  ·  14 Skills",
        ha="center", va="center", fontsize=6.6, fontweight="bold", color=C_DARK, zorder=4,
    )
    ax.text(
        5.00, 0.04,
        cuda_note,
        ha="center", va="center", fontsize=5.8, color=C_MUTED, style="italic", zorder=4,
    )

    for cx in [1.62, 5.00, 8.38]:
        ax.annotate(
            "", xy=(cx, 0.92), xytext=(cx, 1.15),
            arrowprops=dict(arrowstyle="-|>", color=C_MUTED, lw=1.0),
            zorder=1,
        )

    fig.subplots_adjust(left=0.005, right=0.995, top=0.995, bottom=0.005)
    save(fig, "fig1_architecture")


def build_fig_workflows_p84() -> None:
    """Figure 2: Standard JNWB Research Workflows with >=6.4 pt labels and accurate legend."""
    fig, ax = plt.subplots(figsize=(PRINT_W, 3.45))
    ax.set_xlim(0.0, 10.0)
    ax.set_ylim(0.0, 5.28)
    ax.axis("off")

    def box(x: float, y: float, w: float, h: float, title: str, body: str, fc: str, ec: str, tc: str = C_DARK) -> None:
        p = patches.FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.04,rounding_size=0.09",
            facecolor=fc, edgecolor=ec, linewidth=1.05, zorder=3,
        )
        ax.add_patch(p)
        ax.text(x + w / 2, y + h - 0.12, title, ha="center", va="top",
                fontsize=6.7, fontweight="bold", color=tc, zorder=4)
        ax.text(x + w / 2, y + h / 2 - 0.14, body, ha="center", va="center",
                fontsize=6.4, color="#222222", linespacing=1.18, zorder=4)

    def diamond(cx: float, cy: float, rx: float, ry: float, text: str, fc: str, ec: str) -> None:
        pts = [(cx, cy + ry), (cx + rx, cy), (cx, cy - ry), (cx - rx, cy)]
        poly = patches.Polygon(pts, closed=True, facecolor=fc, edgecolor=ec, linewidth=1.05, zorder=3)
        ax.add_patch(poly)
        ax.text(cx, cy, text, ha="center", va="center", fontsize=6.4, fontweight="bold", color=C_DARK, zorder=4)

    def arrow(x0: float, y0: float, x1: float, y1: float, col: str = C_MUTED, rad: float = 0.0) -> None:
        ax.annotate(
            "", xy=(x1, y1), xytext=(x0, y0),
            arrowprops=dict(arrowstyle="-|>", color=col, lw=1.05,
                            connectionstyle=f"arc3,rad={rad}"),
            zorder=2,
        )

    FC_IN, EC_IN = "#F4F6F9", "#607080"
    FC_JNWB, EC_JNWB = "#EBF5FB", C_BLUE
    FC_ORCH, EC_ORCH = "#FDF6EC", C_ORANGE
    FC_HUM, EC_HUM = "#EAF7F1", C_GREEN

    box(0.08, 3.68, 1.54, 1.28, "1. Inputs", "Data $D$\nMetadata $M$\nLiterature $L$", FC_IN, EC_IN)
    diamond(2.43, 4.32, 0.58, 0.52, "2. $D$ in\nNWB?", FC_JNWB, EC_JNWB)
    box(1.74, 2.58, 1.80, 0.80, "2b. jnwb.devour", "from_arrays / _mat / _mne\nwrite_nwb(verify=True)", FC_JNWB, EC_JNWB, C_BLUE)
    box(3.62, 3.68, 2.48, 1.28, "3. Inspect & Init State",
        "Read $L, M$; inspect $D$\nSelect skills $C$ & hyp. $H$\n$S_0 = (D, M, L, C, H)$", FC_ORCH, EC_ORCH, "#A04000")
    box(6.62, 3.68, 3.26, 1.28, "4. Analyze & Explore (JNWB)",
        "279 public (268 lazy) · 14 skills\n5-layer contracts & negative controls\nReceipted results $R_t = f(S_t)$", FC_JNWB, EC_JNWB, C_BLUE)

    arrow(1.65, 4.32, 1.84, 4.32)
    arrow(3.03, 4.32, 3.59, 4.32)
    ax.text(3.31, 4.42, "Yes", ha="center", va="bottom", fontsize=6.4, color=C_GREEN, fontweight="bold")
    arrow(2.43, 3.78, 2.43, 3.41, C_BLUE)
    ax.text(2.53, 3.59, "No", ha="left", va="center", fontsize=6.4, color=C_ORANGE, fontweight="bold")
    arrow(3.56, 2.98, 4.24, 3.65, C_BLUE, rad=0.18)
    arrow(6.13, 4.32, 6.59, 4.32)

    box(0.08, 0.96, 1.76, 1.18, "5. Compose Draft", "Main, supplement,\nappendices, receipts,\nletter ($\\mathcal{D}_t$)", FC_ORCH, EC_ORCH, "#A04000")
    box(2.14, 0.96, 1.86, 1.18, "6. Reviewer Agents", "$n$ read-only reviewers\n(e.g., $n=3$) inspect\n$\\mathcal{D}_t, R_t \\to E_t$", FC_ORCH, EC_ORCH, "#A04000")
    box(4.28, 0.96, 1.78, 1.18, "7. Update State", "$S_{t+1} \\leftarrow$\nUpdate$(S_t, R_t, \\mathcal{D}_t, E_t)$", FC_ORCH, EC_ORCH, "#A04000")
    diamond(6.95, 1.55, 0.69, 0.56, "8. All $e_i$\nACCEPT?", FC_ORCH, EC_ORCH)
    box(8.05, 0.96, 1.85, 1.18, "9. Human Gate", "Review digest &\ndecision letter.\nAccept $\\to$ release", FC_HUM, EC_HUM, "#006B4F")

    ax.plot([6.70, 6.70, 0.96, 0.96], [3.66, 2.36, 2.36, 2.18], color=C_MUTED, lw=1.05, zorder=2)
    ax.annotate("", xy=(0.96, 2.15), xytext=(0.96, 2.27),
                arrowprops=dict(arrowstyle="-|>", color=C_MUTED, lw=1.05), zorder=2)

    arrow(1.87, 1.55, 2.11, 1.55)
    arrow(4.03, 1.55, 4.25, 1.55)
    arrow(6.09, 1.55, 6.24, 1.55)
    arrow(7.66, 1.55, 8.02, 1.55, C_GREEN)
    ax.text(7.84, 1.66, "Yes", ha="center", va="bottom", fontsize=6.4, color=C_GREEN, fontweight="bold")

    arrow(7.15, 2.05, 7.64, 3.65, C_ORANGE, rad=-0.08)
    ax.text(7.50, 2.86, "No\n(revise)", ha="left", va="center", fontsize=6.2, color=C_ORANGE, fontweight="bold")

    arrow(8.98, 2.16, 8.98, 3.65, C_GREEN, rad=0.0)
    ax.text(9.07, 2.86, "Revise\n(update $S$)", ha="left", va="center", fontsize=6.2, color="#006B4F", fontweight="bold")

    leg_bar = patches.FancyBboxPatch(
        (0.08, 0.12), 9.82, 0.56,
        boxstyle="round,pad=0.03,rounding_size=0.07",
        facecolor="#F8F9FA", edgecolor="#CCCCCC", linewidth=0.8, zorder=2,
    )
    ax.add_patch(leg_bar)
    swatches = [
        (0.28, FC_JNWB, EC_JNWB, "JNWB substrate (Steps 2, 2b, 4; skills in 3)"),
        (4.12, FC_ORCH, EC_ORCH, "Agent orchestration (Steps 3, 5–8)"),
        (7.52, FC_HUM, EC_HUM, "Human gate (Step 9)"),
    ]
    for sx, sfc, sec, slbl in swatches:
        ax.add_patch(patches.Rectangle((sx, 0.29), 0.20, 0.22, facecolor=sfc, edgecolor=sec, lw=1.0, zorder=4))
        ax.text(sx + 0.27, 0.40, slbl, ha="left", va="center", fontsize=6.1, fontweight="bold", color=C_DARK, zorder=4)

    fig.subplots_adjust(left=0.005, right=0.995, top=0.995, bottom=0.005)
    save(fig, "fig_standard_workflows")


def build_fig2_p83() -> None:
    """Fig. 3 (fig2_dandi_workflow): separated grating vs blank (A), PSTH (B),
    tightened C with matched prev=45° prestim bar (0.58) & p<=0.001, D with D_rom + archived summary 95% CIs."""
    import jnwb
    from pynwb import NWBHDF5IO
    from scipy import stats

    nwb_path = REPO / "examples/data/dandi000253_excerpt.nwb"
    with NWBHDF5IO(str(nwb_path), "r") as io:
        nwb = io.read()
        df = nwb.intervals["init_grating_presentations"].to_dataframe()
        onsets = df["start_time"].to_numpy(float)
        ori = df["orientation"].to_numpy(float)
        grating_mask = np.isfinite(ori)
        blank_mask = ~grating_mask
        units_df = nwb.units.to_dataframe()
        good_idx = np.where(units_df["quality"].to_numpy() == "good")[0]
        csr = jnwb.SpikeTrainsCSR.from_nwb(nwb)
        centers = np.linspace(-190.0, 490.0, 35)
        bmask, emask = centers < 0.0, (centers >= 0.0) & (centers <= 300.0)
        g_onsets, b_onsets = onsets[grating_mask], onsets[blank_mask]
        g_pre = np.zeros((len(good_idx), len(g_onsets)))
        g_post = np.zeros((len(good_idx), len(g_onsets)))
        b_pre = np.zeros((len(good_idx), len(b_onsets)))
        b_post = np.zeros((len(good_idx), len(b_onsets)))
        for ui, uid in enumerate(good_idx):
            sp = csr.unit_spikes(int(uid))
            rg = np.asarray(jnwb.bin_spikes(sp, window_s=(-0.2, 0.5), bin_ms=20.0, trial_starts=g_onsets, output="rate"), float)
            rb = np.asarray(jnwb.bin_spikes(sp, window_s=(-0.2, 0.5), bin_ms=20.0, trial_starts=b_onsets, output="rate"), float)
            g_pre[ui], g_post[ui] = rg[:, bmask].mean(1), rg[:, emask].mean(1)
            b_pre[ui], b_post[ui] = rb[:, bmask].mean(1), rb[:, emask].mean(1)

    g_mod = (g_post - g_pre).mean(axis=1)
    b_mod = (b_post - b_pre).mean(axis=1)
    _, gp = stats.ttest_rel(g_post, g_pre, axis=1)
    gp = np.where(np.isfinite(gp), gp, 1.0)
    gq = np.asarray(jnwb.fdr_correct(gp, method="bh"), float)
    _, bp = stats.ttest_rel(b_post, b_pre, axis=1)
    bp = np.where(np.isfinite(bp), bp, 1.0)
    bq = np.asarray(jnwb.fdr_correct(bp, method="bh"), float)
    g_sig, b_sig = int(np.sum(gq < 0.05)), int(np.sum(bq < 0.05))
    assert g_sig == 83 and b_sig == 3, (g_sig, b_sig)

    p7 = json.loads((REPO / "artifacts/manuscript/results/p7_0_experiments.json").read_text())
    db = p7["exp_c_dandi_and_analytic_psd"]["db_estimands_10_contacts"]
    dandi = json.loads((REPO / "artifacts/manuscript/results/dandi_audit_p4_1.json").read_text())
    sc = dandi["schedule_and_confound"]

    leg = p7f.leg
    leg.OUT_DIR = OUT
    _orig_subplots = plt.subplots
    _orig_save = leg._save

    def _patched_subplots(*args, **kwargs):
        kwargs["figsize"] = (PRINT_W, 4.95)
        kwargs["constrained_layout"] = True
        return _orig_subplots(*args, **kwargs)

    def _patched_save(fig: plt.Figure, name: str) -> None:
        if len(fig.axes) >= 4:
            # Panel A: separated grating vs blank modulation histograms
            ax0 = fig.axes[0]
            ax0.clear()
            bins = np.linspace(-10, 22, 33)
            ax0.hist(g_mod, bins=bins, color=C_BLUE, alpha=0.58, edgecolor="none",
                     label=f"Grating 100 tr. ({g_sig}/246 sig., +{g_mod.mean():.2f} Hz)")
            ax0.hist(b_mod, bins=bins, color=C_ORANGE, histtype="step", lw=1.45,
                     label=f"Blank 25 tr. ({b_sig}/246 sig., {b_mod.mean():+.2f} Hz)")
            ax0.axvline(0.0, color="#666666", ls=":", lw=0.8)
            ax0.axvline(g_mod.mean(), color=C_BLUE, ls="--", lw=1.0)
            ax0.axvline(b_mod.mean(), color=C_ORANGE, ls="--", lw=1.0)
            ax0.set_xlabel("Evoked - baseline rate (Hz)")
            ax0.set_ylabel("Curated good units (count)")
            ax0.set_ylim(0.0, 168.0)
            ax0.set_title("A. Separated Grating vs. Blank (n=246)", fontsize=7.5, fontweight="bold")
            ax0.legend(loc="upper right", frameon=True, facecolor="white", framealpha=0.95,
                       edgecolor="#CCCCCC", fontsize=6.0, handlelength=1.1)

            # Panel B: PSTH
            fig.axes[1].set_title("B. Unit 249 vs. Comparator Unit 3 PSTH", fontsize=7.5, fontweight="bold")

            # Panel C: exact deterministic 5-fold stratified CV fold SDs from dandi_cv_fold_sds_v036.json
            ax2 = fig.axes[2]
            ax2.clear()
            cv_path = REPO / "artifacts/manuscript/p8_3_proposal/results/dandi_cv_fold_sds_v036.json"
            cv_res = json.loads(cv_path.read_text(encoding="utf-8"))["results"] if cv_path.exists() else None
            lbls_c = ["Full\nmod 4", "Grat.\nmod 4", "Prestim\nall", "Prestim\nprev 45°", "Evoked\n[0,300]", "Evoked\nprev 45°", "ΔX\ninc."]
            if cv_res is not None:
                c_keys = ["full_table_mod4", "grating_ord_mod4", "prestim_all", "prestim_prev45", "evoked_all", "evoked_prev45", "increment_all"]
                vals_c = [cv_res[k]["mean"] for k in c_keys]
                sds_c = [cv_res[k]["sd_ddof1"] for k in c_keys]
            else:
                vals_c = [
                    sc["schedule_full_table_mod4_bal_acc"],
                    sc["schedule_grating_ordinal_mod4_shuf_bal_acc"],
                    sc["prestimulus_shuf_bal_acc"],
                    0.580,
                    sc["evoked_shuf_bal_acc"],
                    sc["matched_prev45_evoked_bal_acc"],
                    sc["increment_shuf_bal_acc"],
                ]
                sds_c = [0.0] * len(vals_c)
            cols_c = [C_MUTED, C_ORANGE, C_SKY, C_SKY, C_BLUE, C_BLUE, C_GREEN]
            ax2.bar(np.arange(len(vals_c)), vals_c, width=0.62, yerr=sds_c, capsize=1.8,
                    color=cols_c, alpha=0.92, error_kw={"lw": 0.75})
            ax2.axhline(0.50, color="#666666", lw=0.8, ls="--", label="Chance (0.50)")
            for i, (v, sd) in enumerate(zip(vals_c, sds_c)):
                ax2.text(i, v + sd + 0.02, f"{v:.2f}", ha="center", va="bottom", fontsize=5.8, fontweight="bold")
            swap_sd = sc["within_trial_swap_null_1000"]["null_sd_diff"]
            ax2.text(
                0.02, 0.96,
                f"Swap test: Δ=+0.373, $p \\leq 0.001$\n(null SD={swap_sd:.3f}; bars: ±1 fold SD)",
                transform=ax2.transAxes, ha="left", va="top", fontsize=5.7,
                bbox=dict(boxstyle="round,pad=0.16", facecolor="#F7F9FC", edgecolor=C_BLUE, lw=0.65),
            )
            ax2.set_xticks(np.arange(len(vals_c)))
            ax2.set_xticklabels(lbls_c, fontsize=5.7)
            ax2.set_ylabel("5-fold CV balanced acc.")
            ax2.set_ylim(0.0, 1.38)
            ax2.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
            ax2.set_title("C. Period-4 Confound & Swap Control", fontsize=7.5, fontweight="bold")
            ax2.legend(loc="upper right", frameon=True, facecolor="white", framealpha=0.95,
                       edgecolor="#CCCCCC", fontsize=5.9)

            # Panel D: per-contact curves + right-side Mean ± 95% trial-bootstrap CI strip (exact archived JSON values)
            ax = fig.axes[3]
            ax.clear()
            ch = np.arange(1, len(db["d_arith_per_contact"]) + 1)
            da = np.array(db["d_arith_per_contact"], dtype=float)
            dr = np.array(db["d_rom_per_contact"], dtype=float)
            dg = np.array(db["d_geom_per_contact"], dtype=float)
            ax.axhline(0.0, color="#888888", lw=0.7, ls=":")
            ax.plot(ch, da, "o-", color=C_ORANGE, lw=1.35, ms=3.8,
                    label=f"$D_{{\\mathrm{{arith}}}}$ ({db['d_arith_mean']:+.2f} dB)")
            ax.plot(ch, dr, "s-", color=C_BLUE, lw=1.35, ms=3.6,
                    label=f"$D_{{\\mathrm{{rom}}}}$ ({db['d_rom_mean']:+.2f} dB)")
            ax.plot(ch, dg, "^--", color=C_GREEN, lw=1.2, ms=3.6,
                    label=f"$D_{{\\mathrm{{geom}}}}$ ({db['d_geom_mean']:+.2f} dB)")
            ax.fill_between(ch, dg, da, color=C_ORANGE, alpha=0.11)

            # Across-contact summary means + 95% trial-bootstrap CIs (1,000 draws)
            ax.axvline(10.6, color="#AAAAAA", lw=0.75, ls="--")
            for x_pos, mean_v, ci_v, col, mk in [
                (11.1, db["d_arith_mean"], db["d_arith_ci95"], C_ORANGE, "o"),
                (11.55, db["d_rom_mean"], db["d_rom_ci95"], C_BLUE, "s"),
                (12.0, db["d_geom_mean"], db["d_geom_ci95"], C_GREEN, "^"),
            ]:
                ax.errorbar(
                    [x_pos], [mean_v],
                    yerr=[[mean_v - ci_v[0]], [ci_v[1] - mean_v]],
                    fmt=mk, color=col, ms=4.2, capsize=2.2, elinewidth=1.0, zorder=5,
                )

            ax.text(
                0.02, 0.04,
                f"Mean gap $D_{{\\mathrm{{arith}}}} - D_{{\\mathrm{{geom}}}}$: "
                f"{db['arith_minus_geom_mean']:+.3f} dB [{db['arith_minus_geom_ci95'][0]:+.3f}, {db['arith_minus_geom_ci95'][1]:+.3f}]",
                transform=ax.transAxes, ha="left", va="bottom", fontsize=5.8,
                bbox=dict(boxstyle="round,pad=0.16", facecolor="#FFF8EE", edgecolor=C_ORANGE, lw=0.65),
            )
            ax.set_xticks(list(ch) + [11.55])
            ax.set_xticklabels([str(c) for c in ch] + ["Mean\n95% CI"], fontsize=6.0)
            ax.set_xlim(0.5, 12.45)
            ax.set_xlabel("VISpm LFP contact index")
            ax.set_ylabel("Gamma power change (dB)")
            ax.set_ylim(-2.05, 1.38)
            ax.set_title("D. VISpm LFP: Aggregation Estimands (Eq. 1)", fontsize=7.5, fontweight="bold")
            ax.legend(loc="upper right", frameon=True, facecolor="white", framealpha=0.95,
                      edgecolor="#CCCCCC", fontsize=5.9, handlelength=1.2)

        for ax in fig.axes:
            ax.title.set_fontsize(7.5)
            ax.xaxis.label.set_fontsize(6.9)
            ax.yaxis.label.set_fontsize(6.9)
            ax.tick_params(labelsize=6.1)
            for txt in ax.texts:
                if txt.get_fontsize() < 5.7:
                    txt.set_fontsize(5.7)
            leg_obj = ax.get_legend()
            if leg_obj is not None:
                leg_obj.set_frame_on(True)
                leg_obj.get_frame().set_facecolor("white")
                leg_obj.get_frame().set_alpha(0.95)
                leg_obj.get_frame().set_edgecolor("#CCCCCC")
        save(fig, name)

    plt.subplots = _patched_subplots
    leg._save = _patched_save
    try:
        leg.build_fig2_dandi_workflow()
    finally:
        plt.subplots = _orig_subplots
        leg._save = _orig_save


def build_fig3_p84() -> None:
    """Fig. 4 (fig3_vflip_progression): labeled v_i=1, beta=0.8, jittered sigma_g=0.6, canonical palette."""
    p7 = json.loads((REPO / "artifacts/manuscript/results/p7_0_experiments.json").read_text())
    fig, axes = plt.subplots(
        1, 3, figsize=(PRINT_W, 2.60),
        gridspec_kw={"width_ratios": [0.92, 1.20, 0.92]},
        constrained_layout=True,
    )

    # Panel A: Lemma 2 CLR leakage
    ax = axes[0]
    freqs = np.arange(5.0, 150.0, 1.0)
    f_star = np.exp(np.mean(np.log(freqs)))
    b_h = (freqs >= 60.0) & (freqs <= 90.0)
    pi_h = b_h.mean()
    clr_gamma = np.where(b_h, 1.0 - pi_h, -pi_h)
    clr_tilt = -0.8 * (np.log(freqs) - np.log(f_star))
    ax.plot(freqs, clr_gamma, color=C_ORANGE, lw=1.5, label="Gamma-only ($v_i=1$)\n($-\\pi_H$ in $B_L$)")
    ax.plot(freqs, clr_tilt, color=C_BLUE, lw=1.5, ls="--", label="$1/f^{\\beta}$ tilt ($\\beta=0.8$)\n($f_*=61.3$ Hz)")
    ax.axhline(0, color="#888888", lw=0.6, ls=":")
    ax.axvline(f_star, color=C_BLUE, lw=0.7, ls=":", alpha=0.6)
    ax.axvspan(10, 30, color=C_SKY, alpha=0.14)
    ax.axvspan(60, 90, color=C_YELLOW, alpha=0.14)
    ax.text(20, 0.55, "$B_L$", ha="center", va="center", fontsize=6.6, color=C_BLUE, fontweight="bold")
    ax.text(75, -0.95, "$B_H$", ha="center", va="bottom", fontsize=6.6, color=C_ORANGE, fontweight="bold")
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("CLR shift $H x_i(f)$")
    ax.set_title("A. Lemma 2 CLR Leakage", fontweight="bold")
    ax.set_ylim(-1.10, 2.28)
    ax.legend(loc="upper right", frameon=True, facecolor="white", framealpha=0.95,
              edgecolor="#CCCCCC", fontsize=5.8, handlelength=1.2)

    # Panel B: Paired 24-ch Null Specificity (4 historical n=100 + 2 fresh n=200 composite nulls)
    ax = axes[1]
    null_map = {r["family"]: r for r in p7["exp_b_laminar_paired"]["paired_null_rows"]}
    lam_path = REPO / "artifacts/manuscript/p8_3_proposal/results/laminar_composite_null_audit_v036.json"
    lam_map = {r["family"]: r for r in json.loads(lam_path.read_text(encoding="utf-8"))["null_rows"]}
    fams = [
        ("hist", "gain_and_tilt_null", "Gain+\n1/f"),
        ("hist", "gamma_only_ramp", "Gam.\nramp"),
        ("hist", "beta_only_ramp", "Beta\nramp"),
        ("hist", "smooth_random_profiles", "Sm.\nrand."),
        ("comp", "boundary_gamma_ramp_plus_smooth_beta", "Gam+\nSm.B"),
        ("comp", "boundary_neg_gamma_trough_plus_white", "Neg.\nGam."),
    ]
    x = np.arange(len(fams))
    w = 0.19
    series = [
        ("vflip2", "vFLIP2", VFLIP_COLORS["vflip2"]),
        ("vflip_gi", "vFLIP-GI", VFLIP_COLORS["vflip_gi"]),
        ("ap_perm", "Ap. (perm)", VFLIP_COLORS["ap_perm"]),
        ("ap_phase", "Ap. (phase)", VFLIP_COLORS["ap_phase"]),
    ]
    for si, (key, lbl, col) in enumerate(series):
        vals, lo, hi = [], [], []
        for src, fam, _ in fams:
            if src == "hist":
                rec = null_map[fam][key]
                r, c0, c1 = rec["fpr"], rec["ci95"][0], rec["ci95"][1]
            else:
                rec = lam_map[fam]["fpr"][key]
                r, c0, c1 = rec["rate"], rec["ci95"][0], rec["ci95"][1]
            vals.append(r)
            lo.append(r - c0)
            hi.append(c1 - r)
        xpos = x + (si - 1.5) * w
        ax.bar(xpos, vals, w, yerr=[lo, hi], capsize=1.1, color=col, alpha=0.90,
               label=lbl, error_kw={"lw": 0.65})
        if key == "ap_phase":
            for fi, (src, fam, _) in enumerate(fams):
                if src == "comp":
                    ax.text(xpos[fi], vals[fi] + hi[fi] + 0.025, f"{vals[fi]:.3f}",
                            ha="center", va="bottom", fontsize=4.6, fontweight="bold",
                            color=VFLIP_COLORS["ap_phase"], rotation=90)
    ax.axvline(3.5, color="#888888", lw=0.7, ls=":", zorder=1)
    ax.axhline(0.05, color=C_DARK, lw=0.75, ls="--")
    ax.set_xticks(x)
    ax.set_xticklabels([f[2] for f in fams], fontsize=5.6)
    ax.set_ylabel("Paired 24-ch FPR (n=100 / 200)")
    ax.set_ylim(0, 1.38)
    ax.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
    ax.set_title("B. Paired Null Specificity", fontweight="bold")
    ax.legend(loc="upper center", ncol=2, frameon=True, facecolor="white", framealpha=0.95,
              edgecolor="#CCCCCC", fontsize=5.5, handlelength=0.9, columnspacing=0.5)

    # Panel C: Exact-paired unconditional ±2c accuracy vs gain-SD sigma_g at depth 0.5 (clear horizontal jitter)
    ax = axes[2]
    gsw = p7["exp_b_laminar_paired"]["paired_gain_sigma_sweep_d05"]
    sigs = np.array([r["gain_sigma"] for r in gsw], dtype=float)
    specs = [
        ("vflip2", "vFLIP2", "^--", VFLIP_COLORS["vflip2"], -0.022),
        ("vflip_gi", "vFLIP-GI", "o-", VFLIP_COLORS["vflip_gi"], -0.007),
        ("ap_perm", "Ap. (perm)", "s-", VFLIP_COLORS["ap_perm"], +0.007),
        ("ap_phase", "Ap. (phase)", "d:", VFLIP_COLORS["ap_phase"], +0.022),
    ]
    for key, lbl, fmt, col, dx in specs:
        ys = np.array([r[key]["uncond_pm2c_rate"] for r in gsw])
        lo = ys - np.array([r[key]["uncond_pm2c_ci95"][0] for r in gsw])
        hi = np.array([r[key]["uncond_pm2c_ci95"][1] for r in gsw]) - ys
        ax.errorbar(sigs + dx, ys, yerr=[lo, hi], fmt=fmt, color=col, lw=1.35, ms=4.2,
                    capsize=2.0, elinewidth=0.75, label=lbl)
    ax.axhline(5.0 / 24.0, color="#666666", lw=0.8, ls=":", zorder=1)
    ax.text(0.61, 5.0 / 24.0 + 0.025, "Chance (~21%)", fontsize=5.5, color="#555555", va="bottom", ha="right")
    ax.set_xlabel("Contact gain log-SD $\\sigma_g$ (d=0.5)")
    ax.set_ylabel("Uncond. $\\pm 2$c accuracy")
    ax.set_title("C. Paired Gain-SD Sweep", fontweight="bold")
    ax.set_ylim(-0.06, 1.15)
    ax.set_xlim(-0.06, 0.66)
    ax.set_xticks(sigs)
    ax.legend(loc="upper right", frameon=True, facecolor="white", framealpha=0.95,
              edgecolor="#CCCCCC", fontsize=5.8, handlelength=1.1, ncol=2, columnspacing=0.5)

    save(fig, "fig3_vflip_progression")


def build_figS1_p84() -> None:
    """Rebuild Fig. S1 cleanly using the exact shared VFLIP_COLORS palette."""
    res_dir = REPO / "artifacts/manuscript/results"
    d_p3 = json.loads((res_dir / "vflip_gi_investigation_p3.json").read_text(encoding="utf-8"))
    raw = json.loads((res_dir / "challenge_benchmark_results.json").read_text(encoding="utf-8"))
    tasks = json.loads((REPO / "artifacts/manuscript/scripts/challenge/challenge_tasks.json").read_text(encoding="utf-8"))["tasks"]

    fig, (ax0, ax1) = plt.subplots(
        2, 1, figsize=(6.70, 5.20),
        gridspec_kw={"height_ratios": [1.0, 1.35]},
        constrained_layout=True,
    )
    est_keys = ["vflip", "vflip2", "vflip_gi", "gi_ols_detrend", "gi_robust_dualband"]
    est_short = ["vFLIP", "vFLIP2", "vFLIP-GI", "GI-OLS (proto)", "GI-Robust (proto)"]
    reg_keys = ["snr0_ar1", "gamma_only_ramp", "beta_only_ramp", "aperiodic_1f_tilt", "impedance_tilt", "broadband_ramp"]
    reg_lbls = ["SNR=0 AR(1)", "Gamma ramp", "Beta ramp", "1/f tilt", "Imped. tilt", "Broad. ramp"]
    cols = [VFLIP_COLORS["vflip"], VFLIP_COLORS["vflip2"], VFLIP_COLORS["vflip_gi"], VFLIP_COLORS["gi_ols"], VFLIP_COLORS["gi_robust"]]

    x = np.arange(len(reg_keys))
    w = 0.15
    null_tbl = d_p3["stream_b_nulls"]
    for ei, (ek, es, col) in enumerate(zip(est_keys, est_short, cols)):
        vals = [null_tbl[rk][ek]["fpr"] for rk in reg_keys]
        lo = [null_tbl[rk][ek]["fpr"] - null_tbl[rk][ek]["ci_95"][0] for rk in reg_keys]
        hi = [null_tbl[rk][ek]["ci_95"][1] - null_tbl[rk][ek]["fpr"] for rk in reg_keys]
        ax0.bar(x + (ei - 2) * w, vals, w, yerr=[lo, hi], capsize=1.5, color=col, alpha=0.90,
                label=es, error_kw={"lw": 0.8})
    ax0.axhline(0.05, color=C_DARK, lw=0.75, ls="--")
    ax0.set_xticks(x)
    ax0.set_xticklabels(reg_lbls, fontsize=6.4)
    ax0.set_ylim(0, 1.32)
    ax0.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
    ax0.set_ylabel("False-positive rate")
    ax0.set_title("A. Five-Estimator Null Specificity (n=500 per cell)", fontweight="bold")
    ax0.legend(loc="upper right", ncol=3, frameon=True, facecolor="white", framealpha=0.95,
               edgecolor="#CCCCCC", fontsize=6.0, handlelength=1.1, columnspacing=0.8)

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

    save(fig, "figS1_vflip_nulls_and_exp2_grid")


def build_fig4_p84() -> None:
    """Fig. 5 (fig4_pac_and_rf): offset HR/MVL (A), inset upper-left & sigma=0.65 (B),
    split Panel C into C1 (RF R^2 + wPLI) and C2 (VAR(2) Granger nats) — zero dual axis."""
    pac_raw = json.loads((REPO / "artifacts/benchmarks/calibration/tort2010_replication_raw.json").read_text())
    p7 = json.loads((REPO / "artifacts/manuscript/results/p7_0_experiments.json").read_text())
    we_raw = json.loads((REPO / "artifacts/manuscript/results/worked_examples_summary.json").read_text())

    fig = plt.figure(figsize=(PRINT_W, 2.65), constrained_layout=True)
    gs = gridspec.GridSpec(1, 4, figure=fig, width_ratios=[1.05, 1.12, 0.66, 0.48])

    # Panel A: Tort (2010) coupling intensity sweep (markers/styles offset cleanly)
    ax = fig.add_subplot(gs[0, 0])
    rows = pac_raw["part1_tort2010"]["fig8_no_noise"]
    intens = np.array([1.0 - c for c in pac_raw["part1_tort2010"]["chis"]])
    mi = np.array([r["mi"] for r in rows])
    hr = np.array([r["heights_ratio"] for r in rows])
    mvl = np.array([r["mvl_raw"] for r in rows])
    plv = np.array([r["plv"] for r in rows])

    ax.plot(intens, plv, "^--", color=C_MUTED, lw=1.2, ms=4.0, label="PLV (raw)")
    ax.plot(intens - 0.012, hr / hr.max(), "d:", color=C_YELLOW, lw=1.35, ms=4.0, label="HR (norm.)")
    ax.plot(intens + 0.012, mvl / mvl.max(), "s-.", color=C_PURPLE, lw=1.3, ms=3.8, label="MVL (norm.)")
    ax.plot(intens, mi / mi.max(), "o-", color=C_BLUE, lw=1.55, ms=4.4, label="MI (norm.)")
    ax.set_xlabel("Coupling intensity ($1 - \\chi$)")
    ax.set_ylabel("Raw PLV / max-norm. PAC")
    ax.set_title("A. Tort (2010) Trends", fontweight="bold")
    ax.set_ylim(-0.05, 1.48)
    ax.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
    ax.legend(loc="upper left", ncol=2, frameon=True, facecolor="white", framealpha=1.0,
              edgecolor="#CCCCCC", fontsize=5.8, columnspacing=0.45, handlelength=1.0, handletextpad=0.3)

    # Panel B: 100-seed Monte Carlo gamma-SNR sweep; inset moved to empty upper-left with sigma=0.65
    ax = fig.add_subplot(gs[0, 1])
    gs_data = p7["exp_a_pac_montecarlo"]["gamma_sweep"]
    amps = [r["a_fa"] for r in gs_data]
    meds = np.array([r["mi_median"] * 1e3 for r in gs_data])
    lo = meds - np.array([r["mi_ci95"][0] * 1e3 for r in gs_data])
    hi = np.array([r["mi_ci95"][1] * 1e3 for r in gs_data]) - meds
    ax.errorbar(amps, meds, yerr=[lo, hi], fmt="o-", color=C_ORANGE, lw=1.5, ms=4.4, capsize=2.4)
    gr = p7["exp_a_pac_montecarlo"]["gamma_ratio_2p0_over_0p15"]["median"]
    ax.annotate(
        f"{gr:.1f}× med.\n(R=100, $\\chi=0.30$)",
        xy=(amps[-1], meds[-1]), xytext=(1.05, 10.5),
        fontsize=5.8, fontweight="bold", color=C_ORANGE,
        arrowprops=dict(arrowstyle="->", color=C_ORANGE, lw=0.9),
    )
    st = p7["exp_a_pac_montecarlo"]["two_condition_stress_test"]
    c25 = st["caliper_sweep"][0]
    ax.text(
        0.03, 0.97,
        f"2-cond MW FPR ($\\sigma=0.65$):\n"
        f"Unm {st['type1_error_unmatched_raw']['rate']:.0%} | z {st['type1_error_unmatched_z_mw']['rate']:.0%}\n"
        f"Cheb-0.5: 12% | Euc 0.25: {c25['type1_error_matched_mw']['rate']:.0%}\n"
        f"OLS log(MI): {st['type1_error_ols_logmi']['rate']:.0%}",
        transform=ax.transAxes, ha="left", va="top", fontsize=5.4,
        bbox=dict(boxstyle="round,pad=0.18", facecolor="#EDF8F4", edgecolor=C_GREEN, lw=0.75),
    )
    ax.set_xlabel("Gamma amp. $A_{f_A}$ (a.u., $\\sigma=0.60$)")
    ax.set_ylabel("Tort MI ($\\times 10^{-3}$, med. & 95% spread)")
    ax.set_title("B. Low-SNR PAC (R=100)", fontweight="bold")
    ax.set_ylim(0, 32.5)

    # Panel C: Equalized full-2000-sample matched-alpha=0.05 Power (ALL primary comparators incl. MW)
    pac_eq_path = REPO / "artifacts/manuscript/p8_3_proposal/results/pac_equalized_benchmark_v036.json"
    if pac_eq_path.exists():
        peq = json.loads(pac_eq_path.read_text(encoding="utf-8"))
        ax = fig.add_subplot(gs[0, 2:4])
        by_reg = {r["regime"]: r["methods"] for r in peq["power_curve"]}
        m_specs = [
            ("euc025_mw", "Euc .25\nMW", C_ORANGE),
            ("euc050_mw", "Euc .50\nMW", C_YELLOW),
            ("euc025_wilc", "Euc .25\nWilc.", C_PURPLE),
            ("ols_logmi", "OLS\nlog(MI)", C_BLUE),
            ("glm_cfc_1h_ols_log", "GLM-1h\nadj.", C_GREEN),
        ]
        xm = np.arange(len(m_specs))
        wm = 0.36
        for ri, (rkey, rlbl, hatch_v, alpha_v) in enumerate([
            ("aligned_dInt_+0.10", "Aligned Δ(1-χ)=+0.10", None, 0.92),
            ("opposing_dInt_-0.10", "Opposing Δ(1-χ)=-0.10", "//", 0.55),
        ]):
            ys = [by_reg[rkey][mk]["size_matched_power"]["rate"] * 100 for mk, _, _ in m_specs]
            lo_e = [ys[j] - by_reg[rkey][m_specs[j][0]]["size_matched_power"]["ci95"][0] * 100 for j in range(len(m_specs))]
            hi_e = [by_reg[rkey][m_specs[j][0]]["size_matched_power"]["ci95"][1] * 100 - ys[j] for j in range(len(m_specs))]
            cols_m = [c for _, _, c in m_specs]
            ax.bar(
                xm + (ri - 0.5) * wm, ys, wm, yerr=[lo_e, hi_e], capsize=1.4,
                color=cols_m, alpha=alpha_v, hatch=hatch_v, edgecolor=C_DARK, linewidth=0.5,
                label=rlbl, error_kw={"lw": 0.65},
            )
        ax.set_xticks(xm)
        ax.set_xticklabels([ml for _, ml, _ in m_specs], fontsize=5.2)
        ax.set_ylabel("Size-matched power (%)")
        ax.set_ylim(0, 120)
        ax.set_yticks([0, 25, 50, 75, 100])
        ax.set_title("C. Matched-α=0.05 Power (R=100)", fontweight="bold", fontsize=7.0)
        ax.legend(loc="upper left", frameon=True, facecolor="white", framealpha=0.95,
                  edgecolor="#CCCCCC", fontsize=5.0, handlelength=1.0)
    else:
        # Fallback: RF & wPLI and VAR(2) GC with unclipped title
        ax = fig.add_subplot(gs[0, 2])
        rf1_r2 = we_raw["we3"]["rf1_r2"]
        wpli_lag = we_raw["we4"]["wpli_mean"]
        wpli_zero = p7["exp_d_wpli_zero_lag_control"]["zero_lag_noise_only_wpli_mean"]
        vals_c1 = [rf1_r2, wpli_lag, wpli_zero]
        cols_c1 = [C_GREEN, C_YELLOW, C_MUTED]
        ax.bar([0, 1, 2], vals_c1, width=0.58, color=cols_c1)
        for i, v in enumerate(vals_c1):
            ax.text(i, v + 0.03, f"{v:.2f}", ha="center", va="bottom", fontsize=5.8,
                    color=C_DARK if i == 2 else cols_c1[i], fontweight="bold")
        ax.set_xticks([0, 1, 2])
        ax.set_xticklabels(["RF\n$R^2$", "wPLI\nlag", "wPLI\n0-lag"], fontsize=6.0)
        ax.set_ylabel("RF $R^2$ / wPLI")
        ax.set_ylim(0, 1.18)
        ax.set_title("C1. RF & wPLI", fontweight="bold")

        ax = fig.add_subplot(gs[0, 3])
        g_xy = we_raw["we4"]["granger_x_to_y"]
        g_yx = we_raw["we4"]["granger_y_to_x"]
        ax.bar([0, 1], [g_xy, g_yx], width=0.58, color=[C_BLUE, C_SKY])
        ax.text(0, g_xy + 0.018, f"{g_xy:.2f}", ha="center", va="bottom", fontsize=5.8, color=C_BLUE, fontweight="bold")
        ax.text(1, g_yx + 0.018, "0.00", ha="center", va="bottom", fontsize=5.8, color=C_MUTED)
        ax.set_xticks([0, 1])
        ax.set_xticklabels(["GC\nX→Y", "GC\nY→X"], fontsize=6.0)
        ax.set_ylabel("Granger (nats)")
        ax.set_ylim(0, 0.54)
        ax.set_title("C2. VAR(2)\nGC", fontweight="bold", fontsize=7.0)

    save(fig, "fig4_pac_and_rf")


def build_fig6_p84() -> None:
    """Fig. 6 (fig6_replications_highlights): split 6D into D1 (FF) and D2 (ISI CV),
    6E starts y at 0 + legend outside bars + plots R6.1 CI + separates 96% labels, enlarged 6F."""
    p8 = json.loads((REPO / "artifacts/manuscript/results/p8_0_replications.json").read_text(encoding="utf-8"))
    fams = p8["families"]
    by_id = {r["id"]: r for flist in fams.values() for r in flist}

    fig = plt.figure(figsize=(PRINT_W, 4.55), constrained_layout=True)
    gs = gridspec.GridSpec(2, 6, figure=fig)

    # Row 1: A (0:2), B (2:4), C (4:6)
    ax = fig.add_subplot(gs[0, 0:2])
    r15, r16 = by_id["R1.5"]["metrics"], by_id["R1.6"]["metrics"]
    t_chi = np.array(r15["true_exponents"])
    e_chi = np.array(r15["estimated_exponents"])
    ax.plot([0.3, 2.2], [0.3, 2.2], ":", color="#888888", lw=0.9)
    ax.plot(t_chi, e_chi, "o-", color=C_BLUE, lw=1.4, ms=4.5, label="Fixed (exact)")
    ax.scatter([2.0], [r16["knee_mode_exp"]], color=C_GREEN, marker="s", s=30, zorder=5,
               label=f"Knee ({r16['knee_mode_exp']:.2f})")
    ax.scatter([2.0], [r16["fixed_mode_exp"]], color=C_ORANGE, marker="X", s=36, zorder=5,
               label=f"Fixed on knee ({r16['fixed_mode_exp']:.2f})")
    ax.set_xlabel("True exponent $\\chi$")
    ax.set_ylabel("Estimated $\\hat{\\chi}$")
    ax.set_title("A. Spectral: Aperiodic & Knee", fontweight="bold")
    ax.set_xlim(0.3, 2.25)
    ax.set_ylim(0.3, 2.25)
    ax.legend(loc="upper left", frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC", fontsize=5.8)

    ax = fig.add_subplot(gs[0, 2:4])
    r310, r32 = by_id["R3.10"]["metrics"], by_id["R3.2"]["metrics"]
    ns = r310["n_trials"]
    ax.plot(ns, r310["plv_null_mean"], "o-", color=C_ORANGE, lw=1.4, ms=4.2, label="PLV (biased)")
    ax.plot(ns, r310["ppc_null_mean"], "s-", color=C_GREEN, lw=1.4, ms=4.2, label="PPC (unbiased)")
    ax.axhline(0.0, color="#888888", lw=0.7, ls=":")
    ax.set_xscale("log")
    ax.set_xticks(ns)
    ax.set_xticklabels([str(n) for n in ns])
    ax.set_xlabel("Trials $N$ (uniform null)")
    ax.set_ylabel("Mean null value")
    ax.set_ylim(-0.04, 0.37)
    ax.set_title("B. Phase: PPC vs. PLV (R3.10)", fontweight="bold")
    ax.legend(loc="upper right", frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC", fontsize=5.8)

    ax = fig.add_subplot(gs[0, 4:6])
    r41, r44 = by_id["R4.1"]["metrics"], by_id["R4.4"]["metrics"]
    vals_c = [r41["std_coherence_mean"], r41["abs_imag_coherency"], r44["raw_mean_coherence"], r44["bipolar_mean_coherence"]]
    cols_c = [C_ORANGE, C_GREEN, C_ORANGE, C_GREEN]
    ax.bar(np.arange(4), vals_c, width=0.58, color=cols_c, alpha=0.90)
    for i, v in enumerate(vals_c):
        ax.text(i, v + 0.03, f"{v:.2f}", ha="center", va="bottom", fontsize=5.8, fontweight="bold")
    ax.set_xticks(np.arange(4))
    ax.set_xticklabels(["Coh\n0-lag", "|Im|\n0-lag", "Mono\nref", "Bip.\nref"], fontsize=6.0)
    ax.set_ylabel("Coherence / |Im(Coh)|")
    ax.set_ylim(0.0, 1.18)
    ax.set_title("C. Connectivity Controls", fontweight="bold")

    # Row 2: D1 (0:1, Fano Factor), D2 (1:2, ISI CV), E (2:4, CI Coverage + R6.1 CI), F (4:6, 6x10 Battery)
    r52, r54 = by_id["R5.2"]["metrics"], by_id["R5.4"]["metrics"]
    ax_d1 = fig.add_subplot(gs[1, 0])
    ff_vals = [r52["ff_pre_median"], r52["ff_post_median"]]
    ax_d1.bar([0, 1], ff_vals, width=0.60, color=[C_ORANGE, C_GREEN], alpha=0.90)
    ax_d1.axhline(1.0, color="#666666", lw=0.75, ls="--")
    for i, v in enumerate(ff_vals):
        ax_d1.text(i, v + 0.08, f"{v:.2f}", ha="center", va="bottom", fontsize=5.6, fontweight="bold")
    ax_d1.set_xticks([0, 1])
    ax_d1.set_xticklabels(["Pre", "Post"], fontsize=6.0)
    ax_d1.set_ylabel("Fano factor")
    ax_d1.set_ylim(0.0, 3.75)
    ax_d1.set_title("D1. FF", fontweight="bold")

    ax_d2 = fig.add_subplot(gs[1, 1])
    cv_vals = [r54["cv_regular"], r54["cv_poisson"], r54["cv_bursty"]]
    ax_d2.bar([0, 1, 2], cv_vals, width=0.60, color=[C_SKY, C_BLUE, C_PURPLE], alpha=0.90)
    ax_d2.axhline(1.0, color="#666666", lw=0.75, ls="--")
    for i, v in enumerate(cv_vals):
        ax_d2.text(i, v + 0.08, f"{v:.2f}", ha="center", va="bottom", fontsize=5.5, fontweight="bold")
    ax_d2.set_xticks([0, 1, 2])
    ax_d2.set_xticklabels(["Reg", "Poi", "Bur"], fontsize=5.8)
    ax_d2.set_ylabel("ISI CV")
    ax_d2.set_ylim(0.0, 3.75)
    ax_d2.set_title("D2. ISI CV", fontweight="bold")

    # Panel E: y-axis starts at 0, all labels in black above bars, reference lines keyed cleanly
    ax = fig.add_subplot(gs[1, 2:4])
    r65, r61 = by_id["R6.5"]["metrics"], by_id["R6.1"]["metrics"]
    ps = ["0.05", "0.2", "0.5"]
    x_e = np.arange(3)
    w_e = 0.34
    cp_v = [r65["cp_coverage"][p] * 100 for p in ps]
    wa_v = [r65["wald_coverage"][p] * 100 for p in ps]
    ax.bar(x_e - w_e / 2, cp_v, w_e, color=C_GREEN, label="CP 95% CI")
    ax.bar(x_e + w_e / 2, wa_v, w_e, color=C_ORANGE, label="Wald 95% CI")
    ax.axhline(95.0, color=C_DARK, lw=0.8, ls="--", zorder=2, label="95% nom.")
    ax.axhline(5.0, color=C_BLUE, lw=0.7, ls=":", zorder=2, label="5% α")
    sq_path = REPO / "artifacts/manuscript/p8_3_proposal/results/stat_qual_powered_v036.json"
    if sq_path.exists():
        r61 = json.loads(sq_path.read_text(encoding="utf-8"))["R6_1_cluster_fwer"]
    else:
        r61 = by_id["R6.1"]["metrics"]
    fw = r61["empirical_fwer"] * 100
    fw_lo = (r61["empirical_fwer"] - r61["ci95_lo"]) * 100
    fw_hi = (r61["ci95_hi"] - r61["empirical_fwer"]) * 100
    ax.errorbar([3.15], [fw], yerr=[[fw_lo], [fw_hi]], fmt="o", color=C_BLUE,
                ms=4.5, capsize=2.5, elinewidth=1.1, label="R6.1 FWER")
    ax.text(3.15, r61["ci95_hi"] * 100 + 3.0, f"{fw:.2f}%", ha="center", va="bottom",
            fontsize=5.8, fontweight="bold", color=C_BLUE)

    for i, (vc, vw) in enumerate(zip(cp_v, wa_v)):
        if i == 1:  # p=0.20: CP=98%, Wald=92% — place 92% cleanly inside its bar below the 95% dashed line
            ax.text(i - w_e / 2 - 0.04, vc + 3.0, f"{vc:.0f}%", ha="center", va="bottom",
                    fontsize=5.5, fontweight="bold", color=C_DARK)
            ax.text(i + w_e / 2, vw - 10.0, f"{vw:.0f}%", ha="center", va="center",
                    fontsize=5.5, fontweight="bold", color="white")
        elif i == 2:
            ax.text(i - w_e / 2 - 0.07, vc + 3.0, f"{vc:.0f}%", ha="center", va="bottom",
                    fontsize=5.5, fontweight="bold", color=C_DARK)
            ax.text(i + w_e / 2 + 0.08, vw + 3.0, f"{vw:.0f}%", ha="center", va="bottom",
                    fontsize=5.5, fontweight="bold", color=C_DARK)
        else:
            ax.text(i - w_e / 2, vc + 3.0, f"{vc:.0f}%", ha="center", va="bottom",
                    fontsize=5.5, fontweight="bold", color=C_DARK)
            ax.text(i + w_e / 2, vw + 3.0, f"{vw:.0f}%", ha="center", va="bottom",
                    fontsize=5.5, fontweight="bold", color=C_DARK)

    ax.axvline(2.60, color="#AAAAAA", lw=0.7, ls="--")
    ax.set_xticks([0, 1, 2, 3.15])
    ax.set_xticklabels(["p=0.05", "p=0.20", "p=0.50", "R6.1\nFWER"], fontsize=6.2)
    ax.set_ylabel("Percentage (%)")
    ax.set_ylim(0, 142)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_title("E. Stats: Coverage & FWER", fontweight="bold")
    ax.legend(loc="upper right", bbox_to_anchor=(1.0, 1.0), ncol=2, frameon=True,
              facecolor="white", framealpha=0.95, edgecolor="#CCCCCC", fontsize=5.3,
              handlelength=0.9, columnspacing=0.45)

    # Panel F: 4 mutually exclusive evidence classes from compendium_criteria_audit_v036.json
    ax = fig.add_subplot(gs[1, 4:6])
    audit = json.loads((REPO / "artifacts/manuscript/p8_3_proposal/results/compendium_criteria_audit_v036.json").read_text(encoding="utf-8"))
    by_fam_prefix = ["R1.", "R2.", "R3.", "R4.", "R5.", "R6."]
    fam_labels = ["1. Spectral", "2. Laminar", "3. PAC/Phase", "4. Connect.", "5. Spiking/RF", "6. Stats/QC"]
    e_classes = [
        ("impl_verif", "Impl.", C_BLUE),
        ("failure_mode", "Fail.", C_ORANGE),
        ("stat_qual", "Stat.", C_GREEN),
        ("desc_repro", "Desc.", C_PURPLE),
    ]
    y_f = np.arange(len(by_fam_prefix))
    left = np.zeros(len(by_fam_prefix))
    for ec, elbl, col in e_classes:
        cnts = [
            sum(1 for it in audit["items"] if it["id"].startswith(pf) and it["evidence_class"] == ec)
            for pf in by_fam_prefix
        ]
        cnts_arr = np.array(cnts, dtype=float)
        ax.barh(y_f, cnts_arr, left=left, height=0.58, color=col, alpha=0.90, label=elbl)
        left += cnts_arr
    ax.set_yticks(y_f)
    ax.set_yticklabels(fam_labels, fontsize=6.4)
    ax.set_ylim(7.2, -0.6)
    ax.set_xlim(0, 10.6)
    ax.set_xticks([0, 5, 10])
    ax.set_xlabel("40 live / 19 froz. / 1 mixed\nImpl. 33/34, Stat. 10/11", fontsize=5.3)
    ax.set_title("F. Evidence Classes (v0.3.6)", fontweight="bold")
    ax.legend(loc="lower center", bbox_to_anchor=(0.50, 0.01), frameon=True, facecolor="white",
              framealpha=0.95, edgecolor="#CCCCCC", fontsize=5.3, ncol=4,
              columnspacing=0.35, handlelength=0.75, handletextpad=0.22)

    save(fig, "fig6_replications_highlights")


def build_fig5_p84() -> None:
    """Fig. 7 (fig5_agent_benchmarks): 10,000-resample task-level bootstrap CIs in 7A/7B/7C,
    offset Consensus diamonds, dashed 300 s cap line, '29%' lifted cleanly above whisker."""
    res_dir = REPO / "artifacts/manuscript/results"
    adj_p3 = json.loads((res_dir / "blinded_adjudication_p3.json").read_text(encoding="utf-8"))
    exp1_raw = json.loads((res_dir / "agentic_benchmark_results.json").read_text(encoding="utf-8"))
    adj = json.loads((res_dir / "adjudication_p4_1/adjudication_summary_p4_1.json").read_text(encoding="utf-8"))
    raw = json.loads((res_dir / "challenge_benchmark_results.json").read_text(encoding="utf-8"))

    arms = ["C0", "C1", "C2"]
    trials_e1 = exp1_raw["trials"]
    tids_e1 = sorted({tr["task_id"] for tr in trials_e1})

    # Compute 10,000-resample task-level bootstrap CIs for Exp 1 Oracle Conformity & Exec Reliability
    conf_pt, conf_lo, conf_hi = [], [], []
    rel_pt, rel_lo, rel_hi = [], [], []
    for a in arms:
        tv_conf = {tid: [float(tr["score"]) for tr in trials_e1 if tr["task_id"] == tid and tr["arm"] == a] for tid in tids_e1}
        pt, lo, hi = _task_bootstrap_ci(tv_conf, n_boot=10000, seed=20261212)
        conf_pt.append(adj_p3["exp1"]["methodological_conformity"][a])
        conf_lo.append(lo)
        conf_hi.append(hi)
        tv_rel = {
            tid: [1.0 if (not tr.get("timed_out", False) and not tr.get("is_error", False) and not tr.get("parse_error", False) and tr.get("returncode", 1) == 0) else 0.0
                  for tr in trials_e1 if tr["task_id"] == tid and tr["arm"] == a]
            for tid in tids_e1
        }
        pt_r, lo_r, hi_r = _task_bootstrap_ci(tv_rel, n_boot=10000, seed=20261212)
        rel_pt.append(adj_p3["exp1"]["execution_reliability"][a])
        rel_lo.append(lo_r)
        rel_hi.append(hi_r)

    sem = [adj["exp1_exploratory_semantic"]["consensus_min"]["means"][a] for a in arms]

    fig, axes = plt.subplots(1, 3, figsize=(PRINT_W, 2.85), constrained_layout=True)
    x = np.arange(len(arms))
    w = 0.25

    ax = axes[0]
    c_constructs = ["#6A3D9A", "#E69F00", "#B15928"]
    ax.bar(x - w, conf_pt, w, yerr=[conf_lo, conf_hi], capsize=1.8, color=c_constructs[0],
           label="Oracle conformity", error_kw={"lw": 0.75})
    ax.bar(x, sem, w, color=c_constructs[1], label="Dual-rater consensus")
    ax.bar(x + w, rel_pt, w, yerr=[rel_lo, rel_hi], capsize=1.8, color=c_constructs[2],
           label="Exec. reliability", error_kw={"lw": 0.75})
    for xi, (vc, hc, vs, vr, hr) in enumerate(zip(conf_pt, conf_hi, sem, rel_pt, rel_hi)):
        ax.text(xi - w - 0.04, vc + hc + 0.025, f"{vc:.2f}", ha="center", va="bottom", fontsize=4.8)
        ax.text(xi, max(vs, vc + hc, vr + hr) + 0.11, f"{vs:.2f}", ha="center", va="bottom", fontsize=4.8)
        ax.text(xi + w + 0.04, vr + hr + 0.025, f"{vr:.2f}", ha="center", va="bottom", fontsize=4.8)

    costs = [float(np.mean([np.mean([tr["total_cost_usd"] for tr in trials_e1 if tr["task_id"] == tid and tr["arm"] == a]) for tid in tids_e1])) for a in arms]
    ax.text(
        0.50, 0.97,
        f"Cost: C0 ${costs[0]:.3f}, C1 ${costs[1]:.3f}, C2 ${costs[2]:.3f}",
        transform=ax.transAxes, ha="center", va="top", fontsize=6.0,
        bbox=dict(boxstyle="round,pad=0.18", fc="#F7F9FC", ec="#6A3D9A", lw=0.6),
    )
    ax.set_xticks(x)
    ax.set_xticklabels(arms, fontsize=6.6)
    ax.set_ylim(0.0, 1.85)
    ax.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
    ax.set_ylabel("Score / completion rate", fontsize=6.8)
    ax.set_title("A. Exp. 1 (n=18 Tasks)", fontweight="bold")
    ax.legend(frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC",
              loc="upper left", bbox_to_anchor=(0.01, 0.88), fontsize=5.8, handlelength=1.1)

    c_arms = ["#7F7F7F", "#0072B2", "#009E73"]
    ax1 = axes[1]
    models = ["claude-sonnet-5-5", "claude-haiku-5-5", "gemini-4-carbon-medium"]
    k_lbls = ["Son.", "Hai.", "Gem.", "Pool."]
    keys = models + ["pooled"]
    tids_e2 = sorted({tr["task_id"] for tr in raw["trials"]})
    x2 = np.arange(4)
    for i, a in enumerate(arms):
        conf_vals, c_lo, c_hi = [], [], []
        for k in keys:
            if k == "pooled":
                tv = {tid: [float(tr["score"]) for tr in raw["trials"] if tr["task_id"] == tid and tr["arm"] == a] for tid in tids_e2}
            else:
                tv = {tid: [float(tr["score"]) for tr in raw["trials"] if tr["task_id"] == tid and tr["model"] == k and tr["arm"] == a] for tid in tids_e2}
            _, lo_k, hi_k = _task_bootstrap_ci(tv, n_boot=10000, seed=20261213)
            conf_vals.append(adj_p3["exp2"][k]["methodological_conformity"][a])
            c_lo.append(lo_k)
            c_hi.append(hi_k)
        sem_vals = [adj["exp2_exploratory_semantic"][k]["consensus_min"]["means"][a] for k in keys]
        ax1.bar(x2 + (i - 1) * w, conf_vals, w, yerr=[c_lo, c_hi], capsize=1.5,
                color=c_arms[i], alpha=0.88, label=a, error_kw={"lw": 0.7})
        ax1.scatter(x2 + (i - 1) * w + 0.04, sem_vals, color="#111111", edgecolor="white",
                    linewidths=0.45, marker="D", s=16, zorder=5,
                    label="Consensus" if i == 0 else None)
    ax1.set_xticks(x2)
    ax1.set_xticklabels(k_lbls, fontsize=6.5)
    ax1.set_ylim(0.0, 1.38)
    ax1.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
    ax1.set_ylabel("Task accuracy (12 tasks)", fontsize=6.8)
    ax1.set_title("B. Exp. 2 Accuracy (10k CI)", fontweight="bold")
    ax1.legend(frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC",
               loc="upper right", fontsize=5.8, ncol=2, handlelength=1.0, columnspacing=0.6)

    ax2 = axes[2]
    ax2.axhline(300.0, color="#888888", lw=0.85, ls="--", zorder=1)
    ax2.text(1.0, 305.0, "300 s cap", fontsize=5.6, color="#555555", va="bottom", ha="center")
    for i, a in enumerate(arms):
        lats, lo, hi, to_ci_hi = [], [], [], []
        for m in models:
            tv_lat = {
                tid: [float(tr["elapsed_s"]) for tr in raw["trials"] if tr["task_id"] == tid and tr["model"] == m and tr["arm"] == a]
                for tid in tids_e2
            }
            mv, elo, ehi = _task_bootstrap_ci(tv_lat, n_boot=10000, seed=20261213)
            lats.append(mv)
            lo.append(elo)
            hi.append(ehi)
            to_ci_hi.append(mv + ehi)
        ax2.bar(np.arange(3) + (i - 1) * w, lats, w, yerr=[lo, hi], capsize=2.0,
                color=c_arms[i], label=a, error_kw={"lw": 0.8})
        for mi, m in enumerate(models):
            to_rate = 1.0 - float(np.mean([
                1.0 if (not tr.get("timed_out", False) and isinstance(tr.get("output"), dict) and len(tr["output"]) > 0)
                else 0.0 for tr in raw["trials"] if tr["model"] == m and tr["arm"] == a
            ]))
            if to_rate > 0:
                x_off = -0.04 if i == 1 else (+0.07 if i == 2 else 0.0)
                y_off = 48 if i == 1 else (24 if i == 2 else 16)
                ax2.text(mi + (i - 1) * w + x_off, to_ci_hi[mi] + y_off, f"{int(round(to_rate * 100))}%",
                         ha="center", va="bottom", fontsize=5.8, color="#B22222", fontweight="bold")
    ax2.set_xticks(np.arange(3))
    ax2.set_xticklabels(["Son.", "Hai.", "Gem."], fontsize=6.5)
    ax2.set_ylim(0, 362)
    ax2.set_ylabel("Latency lower bound (s, 300 s cap)", fontsize=6.4)
    ax2.set_title("C. Latency & %TO (red)", fontweight="bold")
    ax2.legend(frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC",
               loc="upper left", fontsize=6.0, handlelength=1.0)

    save(fig, "fig5_agent_benchmarks")


def main() -> None:
    p7f.OUT = OUT
    build_fig1_p83()
    build_fig_workflows_p84()
    build_fig2_p83()
    build_fig3_p84()
    build_figS1_p84()
    build_fig4_p84()
    build_fig5_p84()
    build_fig6_p84()
    print("All p8.4 figures built cleanly in", OUT)


if __name__ == "__main__":
    main()
