"""Step 4a (p4.1): Generate all 5 publication figures for JNWB p4.1."""
from __future__ import annotations

import json
import pathlib
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import signal

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import jnwb  # noqa: E402

RES_DIR = REPO_ROOT / "artifacts" / "manuscript" / "results"
OUT_DIR = REPO_ROOT / "artifacts" / "manuscript" / "figures" / "p4_1"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 8.5,
    "axes.titlesize": 9.5,
    "axes.labelsize": 8.5,
    "xtick.labelsize": 7.6,
    "ytick.labelsize": 7.8,
    "legend.fontsize": 7.5,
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


def build_fig1() -> None:
    wf = json.loads((RES_DIR / "public_nwb_workflow.json").read_text(encoding="utf-8"))
    cf = json.loads((RES_DIR / "dandi_audit_p4_1.json").read_text(encoding="utf-8"))["schedule_and_confound"]
    fig, axes = plt.subplots(2, 2, figsize=(11.4, 7.8))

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
        (u249, f"Unit {u249['unit_index']} (cluster p={u249['min_cluster_p']:.3f})", "#1b8a5a"),
        (u3, f"Unit {u3['unit_index']} (0 clusters, p=1.0)", "#6c5b9e"),
    ]:
        m = np.array(item["mean_hz"])
        s = np.array(item["sem_hz"])
        ax.plot(t_ms, m, color=col, lw=1.8, label=lbl)
        ax.fill_between(t_ms, m - s, m + s, color=col, alpha=0.18)
    ax.axvline(0.0, color="#b22222", ls="--", lw=1.1)
    ax.set_ylim(0, 96)
    ax.set_xlabel("Time from grating onset (ms)")
    ax.set_ylabel("Firing rate (Hz)")
    ax.set_title("B. Responsive vs. Honest Null Unit PSTH (±SEM)")
    ax.legend(frameon=False, loc="upper right", ncol=1)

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
    ax.text(0.03, 0.89, "Within-trial swap null: p ≤ 0.001 (1,000 perms)",
            transform=ax.transAxes, fontsize=7.6, bbox=dict(boxstyle="round,pad=0.25", fc="#eef6fc", ec="#245c8a", lw=0.8))
    ax.set_xticks(np.arange(len(ctrl_lbls)))
    ax.set_xticklabels(ctrl_lbls, fontsize=7.5)
    ax.set_ylim(0, 1.32)
    ax.set_ylabel("5-fold CV balanced accuracy")
    ax.set_title("C. Dual Schedule & Stimulus-Locked Controls")
    ax.legend(frameon=False, loc="lower left")

    # D: Concurrent VISpm LFP
    ax = axes[1, 1]
    st_d = wf["stage_d_lfp_mne_csd"]
    ch = np.arange(len(st_d["gamma_db_log_last"]))
    mor = np.array(st_d["gamma_db_log_last"])
    nai = np.array(st_d["gamma_db_naive_mean"])
    ax.plot(ch, mor, "o-", color="#1f4e78", lw=1.8, label="aggregate_to_db (log-last)")
    ax.plot(ch, nai, "s--", color="#d62728", lw=1.5, label="Naive mean(10 log10 P/B)")
    ax.fill_between(ch, nai, mor, color="#ff9f43", alpha=0.25,
                    label=f"Jensen bias (+{st_d['mean_jensen_bias_db']:.3f} dB mean)")
    c_sink = st_d["csd_strongest_contact"]
    ax.axvline(c_sink, color="#2e7d32", ls=":", lw=1.4,
               label=f"CSD sink ch {c_sink} (80 µm, z={st_d['csd_strongest_z']:.2f})")
    ax.set_xticks(ch)
    ax.set_ylim(-0.55, 2.05)
    ax.set_xlabel("VISpm LFP contact index (80 µm verified pitch)")
    ax.set_ylabel("Gamma (30–80 Hz) power change (dB)")
    ax.set_title("D. Concurrent VISpm LFP: Log-Last vs. Naive dB & CSD")
    ax.legend(frameon=False, loc="lower left", ncol=2, fontsize=7.3)

    _save(fig, "fig1_public_nwb_workflow")


def build_fig2() -> None:
    d_p3 = json.loads((RES_DIR / "vflip_gi_investigation_p3.json").read_text(encoding="utf-8"))
    d_p4 = json.loads((RES_DIR / "vflip_gi_identifiability_p4_1.json").read_text(encoding="utf-8"))
    nulls = d_p3["stream_b_nulls"]
    decomp = d_p4["oracle_decomposition"]
    ua = d_p4["uncertainty_and_abstention_snr4_random"]

    fig, axes = plt.subplots(1, 3, figsize=(13.6, 4.4))

    # A: 5-lineage Null & Adversarial FPR
    ax = axes[0]
    lineages = [
        ("vflip", "vFLIP", "#7f8c8d"),
        ("vflip2", "vFLIP2", "#34495e"),
        ("vflip_gi", "vFLIP-GI", "#1b8a5a"),
        ("gi_ols_detrend", "GI-OLS-Detrend", "#2b6cb0"),
        ("gi_robust_dualband", "GI-Robust-DualBand", "#c95a00"),
    ]
    null_specs = [
        ("snr0_ar1", "SNR=0\nAR(1)"),
        ("gamma_only_ramp", "Gamma\nramp"),
        ("beta_only_ramp", "Beta\nramp"),
        ("aperiodic_1f_tilt", "1/f\ntilt"),
        ("impedance_tilt", "Impedance\ntilt"),
    ]
    x = np.arange(len(null_specs))
    w = 0.155
    for idx, (k, lbl, col) in enumerate(lineages):
        vals = [nulls[ns][k]["fpr"] for ns, _ in null_specs]
        lo = [nulls[ns][k]["fpr"] - nulls[ns][k]["ci_95"][0] for ns, _ in null_specs]
        hi = [nulls[ns][k]["ci_95"][1] - nulls[ns][k]["fpr"] for ns, _ in null_specs]
        ax.bar(x + (idx - 2) * w, vals, w, yerr=[lo, hi], capsize=2.0, color=col, label=lbl, error_kw={"lw": 0.9})
    ax.axhline(0.05, color="#b22222", ls="--", lw=1.1, label="Nominal α=0.05")
    ax.set_xticks(x)
    ax.set_xticklabels([lbl for _, lbl in null_specs])
    ax.set_ylim(0, 1.18)
    ax.set_ylabel("False-positive rate (n=500, ±95% CP CI)")
    ax.set_title("A. Null & Adversarial Specificity (5 Lineages)")
    ax.legend(frameon=False, ncol=2, loc="upper left", fontsize=7.0)

    # B: Structural Bias vs Finite-Sample Error (SNR=1..8 Random Gain)
    ax = axes[1]
    snrs = [1, 2, 4, 8]
    y_z0 = [decomp[f"snr{s}_random"]["gi_1c_vs_z0"] for s in snrs]
    y_pop = [decomp[f"snr{s}_random"]["gi_1c_vs_pop_estimand"] for s in snrs]
    y_or = [decomp[f"snr{s}_random"]["oracle_gi_1c_vs_z0"] for s in snrs]
    ax.plot(snrs, y_pop, "o-", color="#1b8a5a", lw=2.0, label="vFLIP-GI vs. T_GI(E[P]) (med 1.0c)")
    ax.plot(snrs, y_z0, "s--", color="#245c8a", lw=1.8, label="vFLIP-GI vs. z₀ (med 3.0c)")
    ax.plot(snrs, y_or, "^:", color="#c95a00", lw=1.8, label="Oracle-GI vs. z₀ (med 2.0–3.0c)")
    ax.text(0.04, 0.72, "Pop. shift (T_GI(E[P]) − z₀):\nsigned 0..+2c, abs 2.5–3.0c", transform=ax.transAxes, fontsize=7.2,
            bbox=dict(boxstyle="round,pad=0.25", fc="#f7f9fc", ec="#245c8a", lw=0.7))
    ax.set_xticks(snrs)
    ax.set_ylim(0, 0.95)
    ax.set_xlabel("Signal-to-noise ratio (SNR, random gain)")
    ax.set_ylabel("±1-contact localization rate (n=200)")
    ax.set_title("B. Estimand Shift vs. Finite-Sample Variance")
    ax.legend(frameon=False, loc="upper left", fontsize=7.2)

    # C: Exact 126-Multiset Bootstrap Undercoverage & Disjoint Kept-vs-Abstained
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
    ax.bar(x3 - w3 / 2, loc_pop, w3, color="#1b8a5a", label="±1c vs. T_GI(E[P])")
    ax.bar(x3 + w3 / 2, loc_z0, w3, color="#245c8a", label="±1c vs. planted z₀")
    for xi, (vp, vz) in enumerate(zip(loc_pop, loc_z0)):
        ax.text(xi - w3 / 2, vp + 0.02, f"{vp:.2f}", ha="center", va="bottom", fontsize=7.3)
        ax.text(xi + w3 / 2, vz + 0.02, f"{vz:.2f}", ha="center", va="bottom", fontsize=7.3)
    ax.text(
        0.03, 0.87,
        f"Exact 126-boot 95% CI cov (undercovers 95%):\n"
        f"{ua['ci95_coverage_pop_estimand']*100:.1f}% (T_GI(E[P])) vs {ua['ci95_coverage_z0']*100:.1f}% (z₀)",
        transform=ax.transAxes, fontsize=7.2,
        bbox=dict(boxstyle="round,pad=0.25", fc="#fff8eb", ec="#d9a441", lw=0.8),
    )
    ax.set_xticks(x3)
    ax.set_xticklabels(groups, fontsize=7.5)
    ax.set_ylim(0, 1.08)
    ax.set_ylabel("±1-contact accuracy (disjoint subsets)")
    ax.set_title("C. Bootstrap Undercoverage & Disjoint Abstention")
    ax.legend(frameon=False, loc="upper right", fontsize=7.2)

    _save(fig, "fig2_vflip_gi_identifiability")


def build_fig3() -> None:
    we_sum = json.loads((RES_DIR / "worked_examples_summary.json").read_text(encoding="utf-8"))
    rng = np.random.default_rng(101)
    xs = np.linspace(-5.0, 5.0, 7)
    ys = np.linspace(-5.0, 5.0, 7)
    gx, gy = np.meshgrid(xs, ys)
    true1 = (1.5, -1.0)
    lam1 = 2.0 + 35.0 * np.exp(-0.5 * (((gx - true1[0]) / 1.4) ** 2 + ((gy - true1[1]) / 1.4) ** 2))
    rates1 = np.array([rng.poisson(lam1) for _ in range(8)]).mean(axis=0)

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
    im = ax.imshow(rates1, origin="lower", extent=[-5.83, 5.83, -5.83, 5.83], cmap="viridis")
    ax.plot(true1[0], true1[1], "o", color="white", markersize=7, markeredgecolor="black", label="Planted (1.5, -1.0)°")
    rf1_c = we_sum["we3"]["rf1_center"]
    ax.plot(rf1_c[0], rf1_c[1], "r+", markersize=11, markeredgewidth=2.2,
            label=f"Fit ({rf1_c[0]:.2f}, {rf1_c[1]:.2f}), R²={we_sum['we3']['rf1_r2']:.3f}")
    ax.set_xlabel("Azimuth (deg)")
    ax.set_ylabel("Elevation (deg)")
    ax.set_title(f"A. 2D RF Ground Truth vs. Fit (null p={we_sum['we3']['rf_null_p_value']:.2f})")
    ax.legend(frameon=True, facecolor="white", framealpha=0.85, fontsize=7.2, loc="upper left")
    fig.colorbar(im, ax=ax, shrink=0.82, label="Rate (Hz)")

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

    _save(fig, "fig3_rf_connectivity_controls")


def build_fig4() -> None:
    adj_p3 = json.loads((RES_DIR / "blinded_adjudication_p3.json").read_text(encoding="utf-8"))
    exp1_raw = json.loads((RES_DIR / "agentic_benchmark_results.json").read_text(encoding="utf-8"))
    adj = json.loads((RES_DIR / "adjudication_p4_1" / "adjudication_summary_p4_1.json").read_text(encoding="utf-8"))

    arms = ["C0", "C1", "C2"]
    conf = [adj_p3["exp1"]["methodological_conformity"][a] for a in arms]
    sem = [adj["exp1_exploratory_semantic"]["consensus_min"]["means"][a] for a in arms]
    rel = [adj_p3["exp1"]["execution_reliability"][a] for a in arms]

    fig, axes = plt.subplots(1, 3, figsize=(12.6, 4.0))
    x = np.arange(len(arms))
    w = 0.25

    ax = axes[0]
    ax.bar(x - w, conf, w, color="#245c8a", label="Oracle conformity (prereg.)")
    ax.bar(x, sem, w, color="#1b8a5a", label="Dual-rater consensus (expl.)")
    ax.bar(x + w, rel, w, color="#d9822b", label="Execution reliability")
    for xi, (vc, vs, vr) in enumerate(zip(conf, sem, rel)):
        ax.text(xi - w, vc + 0.015, f"{vc:.3f}", ha="center", va="bottom", fontsize=6.8, rotation=45)
        ax.text(xi, vs + 0.015, f"{vs:.3f}", ha="center", va="bottom", fontsize=6.8, rotation=45)
        ax.text(xi + w, vr + 0.015, f"{vr:.3f}", ha="center", va="bottom", fontsize=6.8, rotation=45)
    ax.set_xticks(x)
    ax.set_xticklabels(arms)
    ax.set_ylim(0.75, 1.24)
    ax.set_ylabel("Mean score / completion rate")
    ax.set_title("A. Exp. 1: Three Constructs (n=18 Tasks)")
    ax.legend(frameon=False, loc="upper left", fontsize=7.2)

    ax = axes[1]
    trials = exp1_raw["trials"]
    tids_e1 = sorted({tr["task_id"] for tr in trials})
    rng_e1 = np.random.default_rng(20261213)
    costs, c_lo, c_hi = [], [], []
    for a in arms:
        cvecs = np.array([np.mean([tr["total_cost_usd"] for tr in trials if tr["task_id"] == tid and tr["arm"] == a]) for tid in tids_e1])
        m = float(np.mean(cvecs))
        bm = np.mean(cvecs[rng_e1.integers(0, len(cvecs), size=(5000, len(cvecs)))], axis=1)
        costs.append(m)
        c_lo.append(m - float(np.percentile(bm, 2.5)))
        c_hi.append(float(np.percentile(bm, 97.5)) - m)
    ax.bar(arms, costs, yerr=[c_lo, c_hi], capsize=3.5, color=["#6c757d", "#245c8a", "#1b8a5a"], width=0.5)
    for xi, (c, hi) in enumerate(zip(costs, c_hi)):
        ax.text(xi, c + hi + 0.004, f"${c:.3f}", ha="center", va="bottom", fontsize=7.8)
    ax.set_ylim(0, 0.165)
    ax.set_ylabel("Mean cost per trial (USD, ±95% CI)")
    ax.set_title("B. Exp. 1 Cost (C2 vs. C1 p_Holm=0.00014)")

    ax = axes[2]
    st = adj["strata"]
    cats = ["Non-1.0\nvalid (R1)", "Non-1.0\nvalid (R2)", "Orig 1.0\nvalid (R1)", "Orig 1.0\nvalid (R2)", "Planted\nerr (R1)", "Planted\nerr (R2)"]
    counts = [
        st["non_1_0"]["r1_valid_1_0"], st["non_1_0"]["r2_valid_1_0"],
        st["orig_1_0_audit"]["r1_valid_1_0"], st["orig_1_0_audit"]["r2_valid_1_0"],
        st["planted_wrong_control"]["r1_caught_error"], st["planted_wrong_control"]["r2_caught_error"],
    ]
    denoms = [49, 49, 24, 24, 12, 12]
    pcts = [c / d for c, d in zip(counts, denoms)]
    cols_c = ["#245c8a", "#5c8cb8", "#1b8a5a", "#65b592", "#c95a00", "#e69a5c"]
    bars = ax.bar(range(len(cats)), pcts, color=cols_c, width=0.6)
    for b, c, d, p in zip(bars, counts, denoms, pcts):
        ax.text(b.get_x() + b.get_width() / 2, p + 0.02, f"{c}/{d}", ha="center", va="bottom", fontsize=7.4)
    ax.set_xticks(range(len(cats)))
    ax.set_xticklabels(cats, fontsize=7.0)
    ax.set_ylim(0, 1.15)
    ax.set_ylabel("Proportion")
    ax.set_title(f"C. Dual-Rater Audit (n=85, κ={adj['inter_rater_reliability']['cohens_kappa']:.3f})")

    _save(fig, "fig4_exp1_three_constructs")


def build_fig5() -> None:
    raw = json.loads((RES_DIR / "challenge_benchmark_results.json").read_text(encoding="utf-8"))
    adj_p3 = json.loads((RES_DIR / "blinded_adjudication_p3.json").read_text(encoding="utf-8"))
    adj = json.loads((RES_DIR / "adjudication_p4_1" / "adjudication_summary_p4_1.json").read_text(encoding="utf-8"))
    tasks = json.loads((REPO_ROOT / "artifacts" / "manuscript" / "scripts" / "challenge" / "challenge_tasks.json").read_text(encoding="utf-8"))["tasks"]
    tids = [t["id"] for t in tasks]
    models = ["claude-sonnet-5-5", "claude-haiku-5-5", "gemini-4-carbon-medium"]
    m_short = ["Sonnet", "Haiku", "Gemini"]
    arms = ["C0", "C1", "C2"]

    fig = plt.figure(figsize=(13.6, 4.6))
    gs = fig.add_gridspec(1, 3, width_ratios=[1.05, 1.05, 1.35])

    ax1 = fig.add_subplot(gs[0, 0])
    x = np.arange(4)
    w = 0.25
    keys = models + ["pooled"]
    k_lbls = ["Sonnet", "Haiku", "Gemini", "Pooled"]
    for i, a in enumerate(arms):
        conf_vals = [adj_p3["exp2"][k]["methodological_conformity"][a] for k in keys]
        sem_vals = [adj["exp2_exploratory_semantic"][k]["consensus_min"]["means"][a] for k in keys]
        ax1.bar(x + (i - 1) * w, conf_vals, w, color=["#6c757d", "#245c8a", "#1b8a5a"][i], alpha=0.88,
                label=f"{a} conformity" if i < 3 else None)
        ax1.scatter(x + (i - 1) * w, sem_vals, color="#111111", marker="D", s=18, zorder=5,
                    label="Dual-rater consensus" if i == 0 else None)
    ax1.set_xticks(x)
    ax1.set_xticklabels(k_lbls)
    ax1.set_ylim(0.45, 1.06)
    ax1.set_ylabel("Task accuracy (12 tasks)")
    ax1.set_title("A. Exp. 2: Conformity vs. Blinded Consensus")
    ax1.legend(frameon=False, loc="lower left", fontsize=7.0)

    ax2 = fig.add_subplot(gs[0, 1])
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
            to_rate = 1.0 - float(np.mean([1.0 if (not tr.get("timed_out", False) and isinstance(tr.get("output"), dict) and len(tr["output"]) > 0)
                                           else 0.0 for tr in raw["trials"] if tr["model"] == m and tr["arm"] == a]))
            if to_rate > 0:
                y_off = 14 if i == 1 else 4
                ax2.text(mi + (i - 1) * w, to_ci_hi[mi] + y_off, f"{int(round(to_rate*100))}%TO",
                         ha="center", va="bottom", fontsize=6.0, color="#b22222", fontweight="bold")
    ax2.set_xticks(np.arange(3))
    ax2.set_xticklabels(m_short)
    ax2.set_ylim(0, 295)
    ax2.set_ylabel("Mean wall-clock latency (s, ±95% CI)")
    ax2.set_title("B. Latency & 300 s Timeout Rate (Gemini)")
    ax2.legend(frameon=False, loc="upper left", fontsize=7.5)

    ax3 = fig.add_subplot(gs[0, 2])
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
            txt = f"{val:.1f}" + ("*" * to_mat[ri, ci] if to_mat[ri, ci] > 0 else "")
            ax3.text(ci, ri, txt, ha="center", va="center", fontsize=6.4,
                     color="white" if val > 0.6 else "#111111")
    ax3.set_xticks(range(9))
    ax3.set_xticklabels(col_lbls, fontsize=6.8)
    ax3.set_yticks(range(len(tids)))
    ax3.set_yticklabels(tids, fontsize=7.2)
    ax3.set_title("C. 12×9 Model × Arm Conformity (* = timeout)")
    fig.colorbar(im, ax=ax3, shrink=0.82, label="Score")

    _save(fig, "fig5_exp2_three_constructs")


def main() -> None:
    build_fig1()
    build_fig2()
    build_fig3()
    build_fig4()
    build_fig5()
    print("Built all 5 p4.1 figures in", OUT_DIR)


if __name__ == "__main__":
    main()
