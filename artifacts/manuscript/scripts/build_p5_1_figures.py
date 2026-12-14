"""Build all 6 publication figures (Fig 1-5 + Fig S1) for JNWB p5.2."""
from __future__ import annotations

import json
import pathlib
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
import numpy as np

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import jnwb  # noqa: E402
from jnwb.rf import map_rf_grid  # noqa: E402

RES_DIR = REPO_ROOT / "artifacts" / "manuscript" / "results"
OUT_DIR = REPO_ROOT / "artifacts" / "manuscript" / "figures" / "p5_1"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 8.5,
    "axes.titlesize": 9.5,
    "axes.labelsize": 8.5,
    "xtick.labelsize": 7.6,
    "ytick.labelsize": 7.8,
    "legend.fontsize": 7.4,
    "figure.dpi": 200,
    "axes.spines.top": False,
    "axes.spines.right": False,
})


def _save(fig: plt.Figure, name: str) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(OUT_DIR / f"{name}.pdf", bbox_inches="tight")
    fig.savefig(OUT_DIR / f"{name}.png", dpi=220, bbox_inches="tight")
    plt.close(fig)


def _box(ax: plt.Axes, x: float, y: float, w: float, h: float, title: str,
         subtitle: str = "", fc: str = "#f5f8fc", ec: str = "#245c8a",
         lw: float = 1.2, title_fs: float = 8.8, sub_fs: float = 7.4) -> None:
    patch = FancyBboxPatch(
        (x, y), w, h, boxstyle="round,pad=0.015,rounding_size=0.02",
        facecolor=fc, edgecolor=ec, linewidth=lw,
    )
    ax.add_patch(patch)
    if subtitle:
        ax.text(x + w / 2, y + h * 0.65, title, ha="center", va="center",
                fontsize=title_fs, fontweight="bold", color="#111111")
        ax.text(x + w / 2, y + h * 0.28, subtitle, ha="center", va="center",
                fontsize=sub_fs, color="#333333")
    else:
        ax.text(x + w / 2, y + h / 2, title, ha="center", va="center",
                fontsize=title_fs, fontweight="bold", color="#111111")


def _arrow(ax: plt.Axes, x1: float, y1: float, x2: float, y2: float, color: str = "#444444") -> None:
    ax.annotate(
        "", xy=(x2, y2), xytext=(x1, y1),
        arrowprops=dict(arrowstyle="-|>,head_width=0.35,head_length=0.5", color=color, lw=1.3),
    )


def build_fig1_architecture() -> None:
    fig, ax = plt.subplots(figsize=(11.4, 4.95))
    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(0.0, 1.03)
    ax.axis("off")

    # Top row: Data & Entry Workflows
    _box(ax, 0.03, 0.79, 0.27, 0.16, "NWB / MNE Electrophysiology Data",
         "DANDI · PyNWB · MNE RawArray · NumPy", fc="#eef4fa", ec="#1f4e79", title_fs=8.8, sub_fs=7.5)
    _box(ax, 0.36, 0.79, 0.29, 0.16, "Human Neuroscientist Workflow",
         "Python API · jnwb.inspect · jnwb.mne", fc="#edf7f1", ec="#1b8a5a", title_fs=8.8, sub_fs=7.5)
    _box(ax, 0.71, 0.79, 0.26, 0.16, "Agent-Assisted Workflow",
         "JSON DECLARATIONS · 14 Skills", fc="#fff6ea", ec="#c95a00", title_fs=8.8, sub_fs=7.5)
    _arrow(ax, 0.305, 0.87, 0.355, 0.87)
    ax.annotate(
        "", xy=(0.84, 0.96), xytext=(0.165, 0.96),
        arrowprops=dict(arrowstyle="-|>,head_width=0.35,head_length=0.5", color="#c95a00", lw=1.3,
                        connectionstyle="arc3,rad=-0.07"),
    )

    # Middle: Scientific Analysis Workflows (foregrounding user capabilities)
    outer = FancyBboxPatch(
        (0.03, 0.335), 0.94, 0.385, boxstyle="round,pad=0.015,rounding_size=0.02",
        facecolor="#fafbfd", edgecolor="#5c6b7a", linewidth=1.1, linestyle="--",
    )
    ax.add_patch(outer)
    ax.text(0.50, 0.695, "Unified Neurophysiological Analysis Workflows (jnwb==0.3.0 · CPU NumPy/SciPy & GPU JAX)",
            ha="center", va="center", fontsize=9.0, fontweight="bold", color="#1f4e79")

    domains = [
        ("Clock & NWB Inspect", "derive_tick_clock\nnwb_inspect · paths"),
        ("Spectral & Log-Order", "compute_psd · jnwb.mne\naggregate_to_db"),
        ("Laminar & CSD", "evoked_csd_sink\nvflip2 · vflip_gi"),
        ("RF & Spiking", "map_rf_grid · rf_overlap\nbin_spikes · raster_psth"),
        ("Coupling & Decoding", "wpli · granger\nCV decoding controls"),
        ("Permutation & FDR", "fdr_correct · seeded rng\ncluster_permutation_test"),
    ]
    bw, gap = 0.124, 0.030
    start_x = 0.056
    for idx, (t, sub) in enumerate(domains):
        _box(ax, start_x + idx * (bw + gap), 0.452, bw, 0.195, t, sub,
             fc="#ffffff", ec="#245c8a", lw=1.0, title_fs=7.4, sub_fs=6.4)

    _box(ax, 0.052, 0.352, 0.896, 0.064, "MNE-Python Interoperability (jnwb.mne) & CPU/GPU Dispatch Architecture",
         "Continuous RawArray / Welch PSD parity alongside lazy-isolated optional adapters",
         fc="#eef6fc", ec="#2b6cb0", title_fs=7.9, sub_fs=7.0)

    _arrow(ax, 0.505, 0.785, 0.505, 0.73)
    _arrow(ax, 0.84, 0.785, 0.76, 0.73, color="#c95a00")

    # Bottom: 5-Layer Contract Boundaries grouped in 3 tiers
    ax.text(0.50, 0.285, "Five-Layer Scientific Contract Boundaries (Three Operational Tiers)",
            ha="center", va="center", fontsize=8.8, fontweight="bold", color="#222222",
            bbox=dict(boxstyle="round,pad=0.18", fc="#ffffff", ec="none"))
    _box(ax, 0.03, 0.03, 0.29, 0.185, "L1–L2: Signatures & Metadata",
         "AST skill signature checks + passive\nDECLARATIONS (units, input class)", fc="#f3f5f8", ec="#6c757d", title_fs=8.0, sub_fs=7.0)
    _box(ax, 0.355, 0.03, 0.29, 0.185, "L3–L4: Guards & Mutation Tests",
         "Rejects negative linear power, tracked\nviews; 115 mutation-tested funcs", fc="#edf7f1", ec="#1b8a5a", title_fs=8.0, sub_fs=7.0)
    _box(ax, 0.68, 0.03, 0.29, 0.185, "L5: Human-Owned Assumptions",
         "Exchangeability, schedule confounds,\nidentifiability & null-model validity", fc="#fff6ea", ec="#b22222", title_fs=8.0, sub_fs=7.0)

    _arrow(ax, 0.175, 0.325, 0.175, 0.222)
    _arrow(ax, 0.50, 0.258, 0.50, 0.222, color="#1b8a5a")
    _arrow(ax, 0.825, 0.325, 0.825, 0.222, color="#b22222")

    _save(fig, "fig1_architecture")


def build_fig2_dandi_workflow() -> None:
    wf = json.loads((RES_DIR / "public_nwb_workflow.json").read_text(encoding="utf-8"))
    cf = json.loads((RES_DIR / "dandi_audit_p4_1.json").read_text(encoding="utf-8"))["schedule_and_confound"]
    fig, axes = plt.subplots(2, 2, figsize=(11.4, 7.6))

    # A: Population modulation histogram
    ax = axes[0, 0]
    units = wf["stage_b_population"]["units"]
    mods_sig = [u["mod_hz"] for u in units if u["significant_fdr"]]
    mods_ns = [u["mod_hz"] for u in units if not u["significant_fdr"]]
    bins = np.linspace(-10, 22, 33)
    ax.hist([mods_ns, mods_sig], bins=bins, stacked=True, color=["#b8bec4", "#245c8a"],
            label=[f"Not FDR sig. (n={len(mods_ns)})", f"BH-FDR q < 0.05 (n={len(mods_sig)})"])
    ax.axvline(0.0, color="#333333", ls=":", lw=1.1)
    ax.axvline(wf["stage_b_population"]["mean_modulation_hz"], color="#b22222", ls="--", lw=1.4,
               label=f"Mean +{wf['stage_b_population']['mean_modulation_hz']:.2f} Hz")
    ax.set_xlabel("Evoked - baseline rate (Hz)")
    ax.set_ylabel("Curated good units (count)")
    ax.set_title("A. DANDI 000253 Population Responsiveness (n=246)")
    ax.legend(frameon=False, loc="upper right")

    # B: PSTH Unit 249 vs Unit 3
    ax = axes[0, 1]
    u249 = wf["stage_b_population"]["psth_compare"]["top_responsive"]
    u3 = wf["stage_b_population"]["psth_compare"]["null_unit3"]
    t_ms = np.array(u249["centers_ms"])
    for item, lbl, col in [
        (u249, f"Unit {u249['unit_index']} (selected max |Δ|, cluster p={u249['min_cluster_p']:.3f})", "#1b8a5a"),
        (u3, f"Unit {u3['unit_index']} (comparator, 0 clusters, p=1.0)", "#6c5b9e"),
    ]:
        m = np.array(item["mean_hz"])
        s = np.array(item["sem_hz"])
        ax.plot(t_ms, m, color=col, lw=1.8, label=lbl)
        ax.fill_between(t_ms, m - s, m + s, color=col, alpha=0.18)
    ax.axvline(0.0, color="#b22222", ls="--", lw=1.1)
    ax.set_ylim(0, 98)
    ax.set_xlabel("Time from grating onset (ms)")
    ax.set_ylabel("Firing rate (Hz)")
    ax.set_title("B. Illustrative Data-Selected vs. Nonresponsive Unit PSTH")
    ax.legend(frameon=False, loc="upper right", fontsize=7.1)

    # C: Dual Schedule & Period-4 Confound Controls
    ax = axes[1, 0]
    ctrl_lbls = [
        "Full-tbl\nmod 4",
        "Grat.-ord.\nmod 4",
        "Prestim\n[-200,0)",
        "Matched\nPrev=45°\n(Evoked)",
        "Evoked\n[0,300]",
        "Incr.\n(Evk-Pre)",
    ]
    ctrl_vals = [
        cf["schedule_full_table_mod4_bal_acc"],
        cf["schedule_grating_ordinal_mod4_shuf_bal_acc"],
        cf["prestimulus_shuf_bal_acc"],
        cf["matched_prev45_evoked_bal_acc"],
        cf["evoked_shuf_bal_acc"],
        cf["increment_shuf_bal_acc"],
    ]
    ctrl_cols = ["#9e9e9e", "#b22222", "#6c5b9e", "#1b8a5a", "#245c8a", "#c95a00"]
    bars = ax.bar(np.arange(len(ctrl_lbls)), ctrl_vals, color=ctrl_cols, width=0.58)
    for b, v in zip(bars, ctrl_vals):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.02, f"{v:.2f}", ha="center", va="bottom", fontsize=7.8)
    ax.axhline(0.5, color="#333333", ls=":", lw=1.2, label="Balanced chance (0.50)")
    ax.text(0.03, 0.88, "Within-trial swap null: p ≤ 0.001 (cond. on exchangeability)",
            transform=ax.transAxes, fontsize=7.2, bbox=dict(boxstyle="round,pad=0.25", fc="#eef6fc", ec="#245c8a", lw=0.8))
    ax.set_xticks(np.arange(len(ctrl_lbls)))
    ax.set_xticklabels(ctrl_lbls, fontsize=7.5)
    ax.set_ylim(0, 1.38)
    ax.set_ylabel("5-fold CV balanced accuracy")
    ax.set_title("C. Dual Schedule & Stimulus-Locked Controls")
    ax.legend(frameon=False, loc="upper right", bbox_to_anchor=(1.0, 0.85), fontsize=7.2)

    # D: Concurrent VISpm LFP (M1 estimand sensitivity + S3 smoothing-dependent CSD)
    ax = axes[1, 1]
    st_d = wf["stage_d_lfp_mne_csd"]
    ch = np.arange(len(st_d["gamma_db_log_last"]))
    mor = np.array(st_d["gamma_db_log_last"])
    nai = np.array(st_d["gamma_db_naive_mean"])
    ax.plot(ch, mor, "o-", color="#1f4e78", lw=1.8, label=r"$D_{\mathrm{arith}} = 10\log_{10}\mathbb{E}[R]$ (log-last)")
    ax.plot(ch, nai, "s--", color="#d62728", lw=1.5, label=r"$D_{\mathrm{geom}} = 10\mathbb{E}[\log_{10} R]$ (mean-of-logs)")
    ax.fill_between(ch, nai, mor, color="#ff9f43", alpha=0.25,
                    label=f"Estimand diff. (+{st_d['mean_jensen_bias_db']:.3f} dB mean)")
    c_sink = st_d["csd_strongest_contact"]
    ax.axvline(c_sink, color="#2e7d32", ls=":", lw=1.5,
               label=f"CSD sink ch {c_sink} (σ=0.625, z={st_d['csd_strongest_z']:.2f})")
    ax.text(
        0.98, 0.97,
        "CSD smoothing dependence (80 µm):\nσ=0: ch 7 (z=7.46) · σ=0.625: ch 2 (z=7.99)\nσ=1.25: ch 2 (z=5.73) · σ=1.5: ch 2 (z=4.88)",
        transform=ax.transAxes, ha="right", va="top", fontsize=6.7,
        bbox=dict(boxstyle="round,pad=0.22", fc="#f4fbf6", ec="#2e7d32", lw=0.7),
    )
    ax.set_xticks(ch)
    ax.set_ylim(-0.78, 2.45)
    ax.set_xlabel("VISpm LFP contact index (80 µm pitch)")
    ax.set_ylabel("Gamma (30–80 Hz) power change (dB)")
    ax.set_title("D. VISpm LFP: Estimand Sensitivity & Smoothing-Dependent CSD")
    ax.legend(frameon=False, loc="lower right", ncol=1, fontsize=6.8)

    _save(fig, "fig2_dandi_workflow")


def build_fig3_rf_connectivity() -> None:
    we_sum = json.loads((RES_DIR / "worked_examples_summary.json").read_text(encoding="utf-8"))

    # Exact WE3 generator from run_worked_examples.py:222-239 (rng=12, 7x7 on [-6, 6] deg)
    rng = np.random.default_rng(12)
    gx, gy = np.meshgrid(np.linspace(-6.0, 6.0, 7), np.linspace(-6.0, 6.0, 7))
    x = np.repeat(gx.ravel(), 8)
    y = np.repeat(gy.ravel(), 8)
    baseline = rng.normal(10.0, 1.5, size=len(x))
    rf1_true = 45.0 * np.exp(-0.5 * (((x - 1.5) / 1.8) ** 2 + ((y + 1.0) / 1.4) ** 2))
    _ = 40.0 * np.exp(-0.5 * (((x - 2.2) / 1.6) ** 2 + ((y + 0.5) / 1.7) ** 2))
    resp1 = baseline + rf1_true + rng.normal(0.0, 2.0, size=len(x))
    rf1 = map_rf_grid(resp1, x, y, coord_unit="deg", signal_class="spikes",
                      n_permutations=300, baseline=baseline, n_bootstrap=100, rng=1)

    # Exact WE4 generator from run_worked_examples.py:295-308 (rng=99)
    rng4 = np.random.default_rng(99)
    fs = 500.0
    n_trials, n_t = 30, 500
    x_sig = rng4.normal(0.0, 1.0, size=(n_trials, n_t))
    y_sig = rng4.normal(0.0, 0.7, size=(n_trials, n_t))
    for t in range(2, n_t):
        x_sig[:, t] = 0.6 * x_sig[:, t - 1] + rng4.normal(0.0, 0.7, size=n_trials)
        y_sig[:, t] = 0.5 * y_sig[:, t - 1] + 0.55 * x_sig[:, t - 2] + rng4.normal(0.0, 0.6, size=n_trials)
    common = rng4.normal(0.0, 0.8, size=(n_trials, n_t))
    w_res = jnwb.wpli((x_sig + common).ravel(), (y_sig + common).ravel(), fs=fs, freq_range_hz=(4.0, 80.0), detrend="constant")

    fig, axes = plt.subplots(1, 3, figsize=(13.2, 4.1))

    ax = axes[0]
    im = ax.imshow(
        rf1.response_map, origin="lower", cmap="viridis",
        extent=[rf1.grid_x[0] - 1.0, rf1.grid_x[-1] + 1.0, rf1.grid_y[0] - 1.0, rf1.grid_y[-1] + 1.0],
    )
    ax.plot(1.5, -1.0, "o", color="white", markersize=7, markeredgecolor="black", label="Planted (1.5, -1.0)°")
    ax.plot(rf1.center[0], rf1.center[1], "r+", markersize=11, markeredgewidth=2.2,
            label=f"Fit rf1 ({rf1.center[0]:.2f}, {rf1.center[1]:.2f}), R²={rf1.r2:.3f}")
    ax.text(0.03, 0.04, f"rf1 perm p={rf1.p_value:.4f} (300 perms)\nNeg. ctrl (rf_null): p={we_sum['we3']['rf_null_p_value']:.3f}",
            transform=ax.transAxes, fontsize=7.0, bbox=dict(boxstyle="round,pad=0.22", fc="white", alpha=0.88, ec="#333333", lw=0.6))
    ax.set_xlabel("Azimuth (deg)")
    ax.set_ylabel("Elevation (deg)")
    ax.set_title("A. 2D RF Ground Truth vs. Fit & Null Control")
    ax.legend(frameon=True, facecolor="white", framealpha=0.88, fontsize=7.1, loc="upper left")
    fig.colorbar(im, ax=ax, shrink=0.82, label="Baseline-corr. rate (Hz)")

    ax = axes[1]
    freqs = np.asarray(w_res["freqs"], dtype=float)
    vals = np.asarray(w_res["wpli_spectrum"], dtype=float)
    bmask = (freqs >= 4.0) & (freqs <= 80.0)
    ax.plot(freqs[bmask], vals[bmask], color="#2b8cbe", lw=1.8, label="wPLI(X+noise, Y+noise)")
    ax.axhline(we_sum["we4"]["wpli_mean"], color="#333333", ls="--", lw=1.1,
               label=f"Detrended mean = {we_sum['we4']['wpli_mean']:.3f}")
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("Detrended wPLI (unitless)")
    ax.set_ylim(0.0, 1.05)
    ax.set_title("B. Phase-Lagged Coupling Under 0-Lag Noise")
    ax.legend(frameon=False, fontsize=7.5, loc="lower left")

    ax = axes[2]
    g_xy = we_sum["we4"]["granger_x_to_y"]
    g_yx = we_sum["we4"]["granger_y_to_x"]
    p_xy, p_yx = we_sum["we4"]["p_fdr_bh"]
    ax.bar([0, 1], [g_xy, g_yx], color=["#1f4e79", "#bdbdbd"], width=0.52)
    ax.text(0, g_xy + 0.015, f"{g_xy:.3f} nats\n(p_FDR={p_xy:.4f})", ha="center", fontsize=8.0)
    ax.text(1, g_yx + 0.015, f"{g_yx:.5f} nats\n(p_FDR={p_yx:.4f})", ha="center", fontsize=8.0)
    ax.set_xticks([0, 1])
    ax.set_xticklabels(["X → Y (planted)", "Y → X (null)"], fontsize=8.5)
    ax.set_ylim(0, 0.54)
    ax.set_ylabel("Granger causality (nats)")
    ax.set_title("C. Directed Granger & Surrogate FDR")

    _save(fig, "fig3_rf_connectivity")


def build_fig4_vflip_gi_identifiability() -> None:
    d_p4 = json.loads((RES_DIR / "vflip_gi_identifiability_p4_1.json").read_text(encoding="utf-8"))
    decomp = d_p4["oracle_decomposition"]
    ua = d_p4["uncertainty_and_abstention_snr4_random"]
    wit = d_p4["observational_equivalence_witness"]

    n_ch = 32
    freqs = np.arange(1.0, 151.0, dtype=float)
    b_l = (freqs >= 10.0) & (freqs <= 30.0)
    b_h = (freqs >= 60.0) & (freqs <= 90.0)
    f_norm = (freqs >= 5.0) & (freqs <= 149.0)
    z_vec = np.linspace(-1.0, 1.0, n_ch)
    u_i = 0.7 * z_vec
    log_q1 = -np.log(freqs)[None, :] + u_i[:, None] * b_l[None, :] - u_i[:, None] * b_h[None, :]
    q1 = np.exp(log_q1)
    q2 = np.exp(u_i)[:, None] * q1

    p_gi_1 = q1 / np.exp(np.mean(np.log(q1[:, f_norm]), axis=1, keepdims=True))
    p_gi_2 = q2 / np.exp(np.mean(np.log(q2[:, f_norm]), axis=1, keepdims=True))

    l1, h1 = np.mean(p_gi_1[:, b_l], axis=1), np.mean(p_gi_1[:, b_h], axis=1)
    l2, h2 = np.mean(p_gi_2[:, b_l], axis=1), np.mean(p_gi_2[:, b_h], axis=1)
    l1_n, h1_n = l1 / np.max(l1), h1 / np.max(h1)
    l2_n, h2_n = l2 / np.max(l2), h2 / np.max(h2)

    fig, axes = plt.subplots(1, 3, figsize=(13.8, 4.5))

    # A: CLR Projection (H) Maximal Invariant witness
    ax = axes[0]
    contacts = np.arange(n_ch)
    ax.plot(h1_n, contacts, "-", color="#d95f02", lw=2.0, label=r"$B_H$ (60–90 Hz): $Q^{(1)}$")
    ax.plot(h2_n, contacts, "o", color="#d95f02", ms=3.5, mfc="none", lw=1.0, label=r"$B_H$: $Q^{(2)}$ (flat raw $B_H$)")
    ax.plot(l1_n, contacts, "-", color="#7570b3", lw=2.0, label=r"$B_L$ (10–30 Hz): $Q^{(1)}$")
    ax.plot(l2_n, contacts, "s", color="#7570b3", ms=3.3, mfc="none", lw=1.0, label=r"$B_L$: $Q^{(2)}$ ($+2u_i$)")
    ax.invert_yaxis()
    ax.set_xlim(0.28, 1.04)
    ax.text(0.03, 0.03,
            f"$\\log P^{{\\mathrm{{GI}}}} = H x_i$,  $Q^{{(2)}}$ raw $B_H$ spread = {wit['q2_high_band_log_spread']:.2e}\n"
            f"$\\max |P^{{\\mathrm{{GI}}}}_{(1)} - P^{{\\mathrm{{GI}}}}_{(2)}|$ = {wit['q2_algebraic_formula_max_err']:.2e}\n"
            f"vflip_gi adaptive: z={wit['q1_crossover']}, $\\omega$={wit['q1_omega']:.2f}, $\\Delta\\omega$={wit['omega_abs_diff']:.1f}, $R^2_G$={wit['q1_goodness']:.4f}",
            transform=ax.transAxes, fontsize=7.1,
            bbox=dict(boxstyle="round,pad=0.25", fc="#f7f9fc", ec="#245c8a", lw=0.75))
    ax.set_xlabel(r"Max-normalized $P^{\mathrm{GI}}$ fixed-band power")
    ax.set_ylabel("Probe contact index")
    ax.set_title("A. CLR Projection (H) Maximal Invariant")
    ax.legend(frameon=False, loc="upper left", fontsize=6.8)

    # B: Target Discrepancy vs Finite-Sample Error (SNR=1..8 Random Gain)
    ax = axes[1]
    snrs = [1, 2, 4, 8]
    y_z0 = [decomp[f"snr{s}_random"]["gi_1c_vs_z0"] for s in snrs]
    y_pop = [decomp[f"snr{s}_random"]["gi_1c_vs_pop_estimand"] for s in snrs]
    y_or = [decomp[f"snr{s}_random"]["oracle_gi_1c_vs_z0"] for s in snrs]
    ax.plot(snrs, y_pop, "o-", color="#1b8a5a", lw=2.0, label=r"vFLIP-GI vs. $\tilde{z}_{\mathrm{pop},M}$ (med 1.0c)")
    ax.plot(snrs, y_z0, "s--", color="#245c8a", lw=1.8, label="vFLIP-GI vs. $z_0$ (med 3.0c)")
    ax.plot(snrs, y_or, "^:", color="#c95a00", lw=1.8, label="Known-band oracle (not GI) vs. $z_0$")
    ax.text(0.04, 0.37,
            "Target discrepancy ($\\tilde{z}_{\\mathrm{pop},M} - z_0$):\nsigned 0..+2c, abs 2.5–3.0c\n(2-seed MC agreement: 84.4%)",
            transform=ax.transAxes, fontsize=7.3,
            bbox=dict(boxstyle="round,pad=0.25", fc="#f7f9fc", ec="#245c8a", lw=0.75))
    ax.set_xticks(snrs)
    ax.set_ylim(0, 0.96)
    ax.set_xlabel("Signal-to-noise ratio (SNR, random gain)")
    ax.set_ylabel("±1-contact recovery rate (n=200)")
    ax.set_title("B. Target Discrepancy vs. Finite-Sample Error")
    ax.legend(frameon=False, loc="upper left", fontsize=7.0)

    # C: Exact-Enumeration Bootstrap 95% CI & Abstention
    ax = axes[2]
    rc = ua["disjoint_risk_coverage"]
    groups = ["q75 Kept\n(n=139)", "q75 Abst.\n(n=61)", "q50 Kept\n(n=104)", "q50 Abst.\n(n=96)"]
    loc_pop = [
        rc["boot_sd_le_q75"]["kept"]["loc_1c_vs_pop"],
        rc["boot_sd_le_q75"]["abstained"]["loc_1c_vs_pop"],
        rc["boot_sd_le_q50"]["kept"]["loc_1c_vs_pop"],
        rc["boot_sd_le_q50"]["abstained"]["loc_1c_vs_pop"],
    ]
    loc_z0 = [
        rc["boot_sd_le_q75"]["kept"]["loc_1c_vs_z0"],
        rc["boot_sd_le_q75"]["abstained"]["loc_1c_vs_z0"],
        rc["boot_sd_le_q50"]["kept"]["loc_1c_vs_z0"],
        rc["boot_sd_le_q50"]["abstained"]["loc_1c_vs_z0"],
    ]
    x3 = np.arange(len(groups))
    w3 = 0.34
    ax.bar(x3 - w3 / 2, loc_pop, w3, color="#1b8a5a", label=r"±1c vs. $\tilde{z}_{\mathrm{pop},M}$")
    ax.bar(x3 + w3 / 2, loc_z0, w3, color="#245c8a", label="±1c vs. planted z₀")
    for xi, (vp, vz) in enumerate(zip(loc_pop, loc_z0)):
        ax.text(xi - w3 / 2, vp + 0.02, f"{vp:.2f}", ha="center", va="bottom", fontsize=7.4)
        ax.text(xi + w3 / 2, vz + 0.02, f"{vz:.2f}", ha="center", va="bottom", fontsize=7.4)
    ax.text(
        0.03, 0.84,
        f"126-multiset bootstrap 95% CI coverage:\n"
        f"{ua['ci95_coverage_pop_estimand']*100:.1f}% ($\\tilde{{z}}_{{\\mathrm{{pop}},M}}$) vs {ua['ci95_coverage_z0']*100:.1f}% (z₀)",
        transform=ax.transAxes, fontsize=7.5,
        bbox=dict(boxstyle="round,pad=0.25", fc="#fff8eb", ec="#d9a441", lw=0.8),
    )
    ax.set_xticks(x3)
    ax.set_xticklabels(groups, fontsize=7.5)
    ax.set_ylim(0, 1.10)
    ax.set_ylabel("±1-contact accuracy (disjoint subsets)")
    ax.set_title("C. Exact-Enumeration Bootstrap 95% CI & Abstention")
    ax.legend(frameon=False, loc="upper right", fontsize=7.2)

    _save(fig, "fig4_vflip_gi_identifiability")


def build_fig5_agent_benchmarks() -> None:
    adj_p3 = json.loads((RES_DIR / "blinded_adjudication_p3.json").read_text(encoding="utf-8"))
    exp1_raw = json.loads((RES_DIR / "agentic_benchmark_results.json").read_text(encoding="utf-8"))
    adj = json.loads((RES_DIR / "adjudication_p4_1" / "adjudication_summary_p4_1.json").read_text(encoding="utf-8"))
    raw = json.loads((RES_DIR / "challenge_benchmark_results.json").read_text(encoding="utf-8"))

    arms = ["C0", "C1", "C2"]
    conf = [adj_p3["exp1"]["methodological_conformity"][a] for a in arms]
    sem = [adj["exp1_exploratory_semantic"]["consensus_min"]["means"][a] for a in arms]
    rel = [adj_p3["exp1"]["execution_reliability"][a] for a in arms]

    fig, axes = plt.subplots(1, 3, figsize=(13.6, 4.3))
    x = np.arange(len(arms))
    w = 0.25

    ax = axes[0]
    ax.bar(x - w, conf, w, color="#245c8a", label="Oracle conformity (prereg.)")
    ax.bar(x, sem, w, color="#1b8a5a", label="Blinded adj. correctness (cons.)")
    ax.bar(x + w, rel, w, color="#d9822b", label="Execution reliability")
    for xi, (vc, vs, vr) in enumerate(zip(conf, sem, rel)):
        ax.text(xi - w, vc + 0.015, f"{vc:.3f}", ha="center", va="bottom", fontsize=6.8, rotation=45)
        ax.text(xi, vs + 0.015, f"{vs:.3f}", ha="center", va="bottom", fontsize=6.8, rotation=45)
        ax.text(xi + w, vr + 0.015, f"{vr:.3f}", ha="center", va="bottom", fontsize=6.8, rotation=45)

    trials = exp1_raw["trials"]
    tids_e1 = sorted({tr["task_id"] for tr in trials})
    costs = [float(np.mean([np.mean([tr["total_cost_usd"] for tr in trials if tr["task_id"] == tid and tr["arm"] == a]) for tid in tids_e1])) for a in arms]
    ax.text(
        0.02, 0.91,
        f"Mean cost/trial: C0 ${costs[0]:.3f}, C1 ${costs[1]:.3f}, C2 ${costs[2]:.3f} (exact p_Holm=0.00014)",
        transform=ax.transAxes, fontsize=6.5,
        bbox=dict(boxstyle="round,pad=0.20", fc="#f7f9fc", ec="#245c8a", lw=0.7),
    )
    ax.set_xticks(x)
    ax.set_xticklabels(arms)
    ax.set_ylim(0.0, 1.54)
    ax.set_ylabel("Mean score / completion rate")
    ax.set_title("A. Exp. 1: Three Constructs (n=18 Tasks)")
    ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(0.01, 0.89), fontsize=6.9)

    ax1 = axes[1]
    models = ["claude-sonnet-5-5", "claude-haiku-5-5", "gemini-4-carbon-medium"]
    m_short = ["Sonnet", "Haiku", "Gemini"]
    keys = models + ["pooled"]
    k_lbls = ["Sonnet", "Haiku", "Gemini", "Pooled"]
    x2 = np.arange(4)
    for i, a in enumerate(arms):
        conf_vals = [adj_p3["exp2"][k]["methodological_conformity"][a] for k in keys]
        sem_vals = [adj["exp2_exploratory_semantic"][k]["consensus_min"]["means"][a] for k in keys]
        ax1.bar(x2 + (i - 1) * w, conf_vals, w, color=["#6c757d", "#245c8a", "#1b8a5a"][i], alpha=0.88,
                label=f"{a} conformity")
        ax1.scatter(x2 + (i - 1) * w, sem_vals, color="#111111", marker="D", s=18, zorder=5,
                    label="Blinded adj. (cons.)" if i == 0 else None)
    ax1.set_xticks(x2)
    ax1.set_xticklabels(k_lbls)
    ax1.set_ylim(0.0, 1.24)
    ax1.set_ylabel("Task accuracy (12 tasks)")
    ax1.set_title("B. Exp. 2: Conformity vs. Adjudicated Correctness")
    ax1.legend(frameon=False, loc="upper right", fontsize=6.9, ncol=2)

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
        ax2.bar(np.arange(3) + (i - 1) * w, lats, w, yerr=[lo, hi], capsize=2.5,
                color=["#6c757d", "#245c8a", "#1b8a5a"][i], label=a, error_kw={"lw": 0.9})
        for mi, m in enumerate(models):
            to_rate = 1.0 - float(np.mean([
                1.0 if (not tr.get("timed_out", False) and isinstance(tr.get("output"), dict) and len(tr["output"]) > 0)
                else 0.0 for tr in raw["trials"] if tr["model"] == m and tr["arm"] == a
            ]))
            if to_rate > 0:
                y_off = 18 if i == 1 else 6
                ax2.text(mi + (i - 1) * w, to_ci_hi[mi] + y_off, f"{int(round(to_rate * 100))}%TO",
                         ha="center", va="bottom", fontsize=5.6, color="#b22222", fontweight="bold")
    ax2.set_xticks(np.arange(3))
    ax2.set_xticklabels(m_short)
    ax2.set_ylim(0, 305)
    ax2.set_ylabel("Mean wall-clock latency (s, ±95% CI)")
    ax2.set_title("C. Latency & 300 s Timeout Rate (Gemini)")
    ax2.legend(frameon=False, loc="upper left", fontsize=7.4)

    _save(fig, "fig5_agent_benchmarks")


def build_figS1_supplement() -> None:
    d_p3 = json.loads((RES_DIR / "vflip_gi_investigation_p3.json").read_text(encoding="utf-8"))
    raw = json.loads((RES_DIR / "challenge_benchmark_results.json").read_text(encoding="utf-8"))
    tasks = json.loads((REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "challenge" / "challenge_tasks.json").read_text(encoding="utf-8"))["tasks"]

    nulls = d_p3["stream_b_nulls"]
    tids = [t["id"] for t in tasks]
    models = ["claude-sonnet-5-5", "claude-haiku-5-5", "gemini-4-carbon-medium"]
    m_short = ["Sonnet", "Haiku", "Gemini"]
    arms = ["C0", "C1", "C2"]

    fig = plt.figure(figsize=(13.2, 4.6))
    gs = fig.add_gridspec(1, 2, width_ratios=[1.15, 1.0])

    ax = fig.add_subplot(gs[0, 0])
    lineages = [
        ("vflip", "vFLIP", "#7f8c8d", ""),
        ("vflip2", "vFLIP2", "#34495e", "//"),
        ("vflip_gi", "vFLIP-GI", "#1b8a5a", ""),
        ("gi_ols_detrend", "GI-OLS-Detrend", "#2b6cb0", ".."),
        ("gi_robust_dualband", "GI-Robust-DualBand", "#c95a00", "xx"),
    ]
    null_specs = [
        ("snr0_ar1", "SNR=0\nAR(1)"),
        ("gamma_only_ramp", "Gamma\nramp"),
        ("beta_only_ramp", "Beta\nramp"),
        ("aperiodic_1f_tilt", "1/f\ntilt"),
        ("impedance_tilt", "Impedance\ntilt"),
        ("broadband_ramp", "Broadband\nramp"),
    ]
    x = np.arange(len(null_specs))
    w = 0.135
    for idx, (k, lbl, col, hat) in enumerate(lineages):
        vals = [nulls[ns][k]["fpr"] for ns, _ in null_specs]
        lo = [nulls[ns][k]["fpr"] - nulls[ns][k]["ci_95"][0] for ns, _ in null_specs]
        hi = [nulls[ns][k]["ci_95"][1] - nulls[ns][k]["fpr"] for ns, _ in null_specs]
        ax.bar(x + (idx - 2) * w, vals, w, yerr=[lo, hi], capsize=1.8, color=col, hatch=hat,
               edgecolor="#222222", linewidth=0.4, label=lbl, error_kw={"lw": 0.9})
    ax.axhline(0.05, color="#b22222", ls="--", lw=1.1, label="Nominal α=0.05")
    ax.set_xticks(x)
    ax.set_xticklabels([lbl for _, lbl in null_specs], fontsize=7.6)
    ax.set_ylim(0, 1.18)
    ax.set_ylabel("False-positive rate (n=500, 95% Clopper–Pearson CI)")
    ax.set_title("A. Null & Adversarial Specificity (5 Estimators)")
    ax.legend(frameon=False, ncol=2, loc="upper left", fontsize=6.9)

    ax3 = fig.add_subplot(gs[0, 1])
    mat = np.zeros((len(tids), 9))
    to_mat = np.zeros((len(tids), 9), dtype=int)
    col_lbls = []
    for mi, (m, ms) in enumerate(zip(models, m_short)):
        for ai, a in enumerate(arms):
            col_lbls.append(f"{ms[:3]}\n{a}")
            c_idx = mi * 3 + ai
            for ri, tid in enumerate(tids):
                trs = [tr for tr in raw["trials"] if tr["model"] == m and tr["arm"] == a and tr["task_id"] == tid]
                mat[ri, c_idx] = float(np.mean([tr["score"] for tr in trs]))
                to_mat[ri, c_idx] = sum(1 for tr in trs if tr.get("timed_out", False))
    im = ax3.imshow(mat, cmap="YlGnBu", vmin=0.0, vmax=1.0, aspect="auto")
    for ri in range(len(tids)):
        for ci in range(9):
            val = mat[ri, ci]
            txt = f"{val:.2f}" + ("*" * to_mat[ri, ci] if to_mat[ri, ci] > 0 else "")
            ax3.text(ci, ri, txt, ha="center", va="center", fontsize=6.0,
                     color="white" if val > 0.6 else "#111111")
    ax3.set_xticks(range(9))
    ax3.set_xticklabels(col_lbls, fontsize=6.8)
    ax3.set_yticks(range(len(tids)))
    ax3.set_yticklabels(tids, fontsize=7.2)
    ax3.set_title("B. Exp. 2 12×9 Model × Arm Conformity (* = timeout)")
    fig.colorbar(im, ax=ax3, shrink=0.82, label="Score")

    _save(fig, "figS1_vflip_nulls_and_exp2_grid")


def main() -> None:
    build_fig1_architecture()
    build_fig2_dandi_workflow()
    build_fig3_rf_connectivity()
    build_fig4_vflip_gi_identifiability()
    build_fig5_agent_benchmarks()
    build_figS1_supplement()
    print("Built all 6 p5.1 figures in", OUT_DIR)


if __name__ == "__main__":
    main()
