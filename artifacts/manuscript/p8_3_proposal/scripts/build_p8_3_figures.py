#!/usr/bin/env python3
"""Build upgraded 1:1 print-width (485.28 pt), TrueType (pdf.fonttype=42) figures
for the JNWB p8.3 proposal into artifacts/manuscript/p8_3_proposal/figures/.

Does not touch frozen artifacts/manuscript/figures/p7_0/ or p6_0/.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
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


def save(fig: plt.Figure, stem: str) -> None:
    fig.savefig(OUT / f"{stem}.pdf")
    fig.savefig(OUT / f"{stem}.png", dpi=220)
    plt.close(fig)
    print(f"wrote {OUT / stem}.{{pdf,png}}")


def build_fig1_p83() -> None:
    """Figure 1 with accurate backend label: CPU / CUDA (CuPy, PyTorch) & Metal (JAX f32*)."""
    fig, ax = plt.subplots(figsize=(PRINT_W, 3.22))
    ax.set_xlim(0, 10.0)
    ax.set_ylim(-0.08, 4.72)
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

    box(0.10, 3.35, 3.05, 1.20, "1. NWB-Native Entry",
        "NWBFile / DANDI 000253\nCSR spike trains, LFP epochs,\nelectrode tables & tick clocks",
        "#EDF4FA", C_BLUE, C_BLUE)
    box(3.48, 3.35, 3.05, 1.20, "2. MNE-Python Bridge",
        "Raw / Epochs / Evoked\nMatched Welch PSD (9.4e-16),\nPAC, comodulogram, stratification",
        "#EDF8F4", C_GREEN, C_GREEN)
    box(6.85, 3.35, 3.05, 1.20, "3. Signal-Agnostic Arrays",
        "Plain NumPy (LFP, iEEG, EEG,\nMEG, MUAe, spikes, generic)\nStrict non-pooling refusal",
        "#FDF4EC", C_ORANGE, C_ORANGE)

    for cx in [1.62, 5.00, 8.38]:
        ax.annotate(
            "", xy=(cx, 2.78), xytext=(cx, 3.33),
            arrowprops=dict(arrowstyle="-|>", color=C_MUTED, lw=1.0, ls="--"),
            zorder=1,
        )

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
        ("L4: Mutation\nSensitivity", "124 core ops\nmutant-tested", C_PURPLE),
        ("L5: Statistical\nAssumptions", "Human-owned\nnulls & design", C_DARK),
    ]
    lw_box, gap, x0 = 1.78, 0.14, 0.27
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

    bot = patches.FancyBboxPatch(
        (0.10, 0.20), 9.80, 0.68,
        boxstyle="round,pad=0.04,rounding_size=0.08",
        facecolor="#EEF2F6", edgecolor="#778899", linewidth=0.9, zorder=2,
    )
    ax.add_patch(bot)
    ax.text(
        5.00, 0.54,
        "279 Lazy-Loaded Ops  ·  CPU / CUDA (CuPy, PyTorch) & Metal (JAX f32*)  ·  Typed Results  ·  14 Skills",
        ha="center", va="center", fontsize=6.55, fontweight="bold", color=C_DARK, zorder=4,
    )
    ax.text(
        5.00, 0.03,
        "*CUDA float64 parity verified on RTX A4000 (Table 3; CuPy & PyTorch); Metal (JAX f32) implemented for complex_tfr only, unverified on Apple Silicon.",
        ha="center", va="center", fontsize=5.65, color=C_MUTED, style="italic", zorder=4,
    )

    for cx in [1.62, 5.00, 8.38]:
        ax.annotate(
            "", xy=(cx, 0.90), xytext=(cx, 1.13),
            arrowprops=dict(arrowstyle="-|>", color=C_MUTED, lw=1.0),
            zorder=1,
        )

    fig.subplots_adjust(left=0.005, right=0.995, top=0.995, bottom=0.005)
    save(fig, "fig1_architecture")


def build_fig6_p83() -> None:
    """Figure 6 with clean Panel E label placement (no collision with 95% dashed line) and decluttered callouts."""
    p8 = json.loads((REPO / "artifacts/manuscript/results/p8_0_replications.json").read_text(encoding="utf-8"))
    fams = p8["families"]
    by_id = {r["id"]: r for flist in fams.values() for r in flist}

    fig, axes = plt.subplots(2, 3, figsize=(PRINT_W, 4.35), constrained_layout=True)

    # Panel A
    ax = axes[0, 0]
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
    ax.legend(loc="upper left", frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC", fontsize=5.6)

    # Panel B
    ax = axes[0, 1]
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
    ax.set_title("B. Phase: PPC vs. PLV & Bimodal", fontweight="bold")
    ax.legend(loc="upper right", frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC", fontsize=5.7)
    ax.text(0.97, 0.56, f"Bimodal (R3.2):\nMI={r32['bimodal_mi']:.3f} vs MVL={r32['bimodal_mvl_norm']:.3f}",
            transform=ax.transAxes, ha="right", va="center", fontsize=5.4,
            bbox=dict(boxstyle="round,pad=0.18", facecolor="#FFF8EE", edgecolor=C_ORANGE, lw=0.65))

    # Panel C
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
    ax.set_ylim(0.0, 1.32)
    ax.set_title("C. Connectivity Controls", fontweight="bold")
    ax.text(0.50, 0.96, f"Nonlinear TE (R4.10): {r410['te_x_to_y_bits']:.2f} vs GC {r410['linear_granger_x_to_y']:.3f}",
            transform=ax.transAxes, ha="center", va="top", fontsize=5.3,
            bbox=dict(boxstyle="round,pad=0.16", facecolor="#EBF5FB", edgecolor=C_BLUE, lw=0.65))

    # Panel D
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
    ax.set_ylim(0.0, max(vals_d) * 1.32)
    ax.set_title("D. Spiking: Fano & ISI CV", fontweight="bold")
    ax.text(0.50, 0.96, f"Nested CV null (R5.7): {r57['nested_cv_accuracy']:.2f}",
            transform=ax.transAxes, ha="center", va="top", fontsize=5.3,
            bbox=dict(boxstyle="round,pad=0.16", facecolor="#EDF8F4", edgecolor=C_GREEN, lw=0.65))

    # Panel E — fixed label placement so '92%' never touches the 95% dashed line!
    ax = axes[1, 1]
    r65, r61 = by_id["R6.5"]["metrics"], by_id["R6.1"]["metrics"]
    ps = ["0.05", "0.2", "0.5"]
    x_e = np.arange(3)
    w_e = 0.36
    cp_v = [r65["cp_coverage"][p] * 100 for p in ps]
    wa_v = [r65["wald_coverage"][p] * 100 for p in ps]
    ax.bar(x_e - w_e / 2, cp_v, w_e, color=C_GREEN, label="Clopper-Pearson")
    ax.bar(x_e + w_e / 2, wa_v, w_e, color=C_ORANGE, label="Wald")
    ax.axhline(95.0, color=C_DARK, lw=0.85, ls="--", zorder=2)
    ax.set_xlim(-0.55, 2.74)
    ax.text(2.70, 95.8, "95%", ha="right", va="bottom", fontsize=5.1, color=C_DARK, style="italic")
    for i, (vc, vw) in enumerate(zip(cp_v, wa_v)):
        # Place labels clearly ABOVE 95% if bar >= 95%, or clearly INSIDE the bar if 87% <= bar < 95%
        if 86.0 <= vc < 95.0:
            ax.text(i - w_e / 2, vc - 3.0, f"{vc:.0f}%", ha="center", va="top", fontsize=5.3, fontweight="bold", color="white")
        else:
            ax.text(i - w_e / 2, vc + 1.8, f"{vc:.0f}%", ha="center", va="bottom", fontsize=5.4, fontweight="bold", color=C_DARK)
        if 86.0 <= vw < 95.0:
            ax.text(i + w_e / 2, vw - 3.0, f"{vw:.0f}%", ha="center", va="top", fontsize=5.3, fontweight="bold", color="white")
        else:
            ax.text(i + w_e / 2, vw + 1.8, f"{vw:.0f}%", ha="center", va="bottom", fontsize=5.4, fontweight="bold", color=C_DARK)
    ax.set_xticks(x_e)
    ax.set_xticklabels(["p=0.05", "p=0.20", "p=0.50"], fontsize=6.0)
    ax.set_ylabel("95% CI coverage (n=20)")
    ax.set_ylim(50, 118)
    ax.set_title("E. Stats: Coverage & FWER", fontweight="bold")
    ax.legend(loc="lower right", frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC", fontsize=5.5)
    ax.text(0.03, 0.96, f"Cluster FWER (R6.1): {r61['empirical_fwer']:.3f}",
            transform=ax.transAxes, ha="left", va="top", fontsize=5.3,
            bbox=dict(boxstyle="round,pad=0.16", facecolor="#F7F9FC", edgecolor=C_BLUE, lw=0.65))

    # Panel F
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
    ax.legend(loc="lower center", frameon=True, facecolor="white", framealpha=0.95, edgecolor="#CCCCCC",
              fontsize=5.3, ncol=4, columnspacing=0.45, handlelength=0.8, handletextpad=0.3)

    save(fig, "fig6_replications_highlights")


def build_fig2_p83() -> None:
    """Rebuild Fig. 3 (fig2_dandi_workflow) with separated grating vs. blank distributions in Panel A."""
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
            # Replace Panel A with separated grating vs. blank modulation histograms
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
            ax0.set_title("A. Separated Grating vs. Blank (n=246)", fontsize=7.4, fontweight="bold")
            ax0.legend(loc="upper right", frameon=True, facecolor="white", framealpha=0.95,
                       edgecolor="#CCCCCC", fontsize=5.8, handlelength=1.1)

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
                    t.set_fontsize(5.9)
        save(fig, name)

    plt.subplots = _patched_subplots
    leg._save = _patched_save
    try:
        leg.build_fig2_dandi_workflow()
    finally:
        plt.subplots = _orig_subplots
        leg._save = _orig_save


def main() -> None:
    p7f.OUT = OUT
    # Stage figS1 untouched
    for ext in ("pdf", "png"):
        shutil.copy2(P6_FIG / f"figS1_vflip_nulls_and_exp2_grid.{ext}", OUT / f"figS1_vflip_nulls_and_exp2_grid.{ext}")
    build_fig1_p83()
    p7f.build_fig_workflows()
    build_fig2_p83()
    p7f.build_fig3_p7()
    p7f.build_fig4_p7()
    p7f.build_fig5_p7()
    build_fig6_p83()
    print("All p8.3 figures built cleanly in", OUT)


if __name__ == "__main__":
    main()
