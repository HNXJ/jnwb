"""Build all 5 publication-grade p3.0 figures into artifacts/manuscript/figures/p3/."""
from __future__ import annotations

import json
import pathlib
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import jnwb  # noqa: E402

RES_DIR = REPO_ROOT / "artifacts" / "manuscript" / "results"
OUT_DIR = REPO_ROOT / "artifacts" / "manuscript" / "figures" / "p3"
OUT_DIR.mkdir(parents=True, exist_ok=True)

plt.rcParams.update({
    "font.size": 9.5,
    "axes.titlesize": 10.5,
    "axes.labelsize": 9.5,
    "xtick.labelsize": 8.5,
    "ytick.labelsize": 8.5,
    "legend.fontsize": 8.0,
    "figure.dpi": 300,
    "savefig.dpi": 300,
    "axes.spines.top": False,
    "axes.spines.right": False,
})


def _save(fig: plt.Figure, stem: str) -> None:
    fig.savefig(OUT_DIR / f"{stem}.pdf", bbox_inches="tight")
    fig.savefig(OUT_DIR / f"{stem}.png", bbox_inches="tight", dpi=300)
    plt.close(fig)


def build_fig1() -> None:
    wf = json.loads((RES_DIR / "public_nwb_workflow.json").read_text(encoding="utf-8"))
    au = json.loads((RES_DIR / "public_nwb_workflow_audit_p3.json").read_text(encoding="utf-8"))
    fig, axes = plt.subplots(2, 2, figsize=(11.2, 7.6), constrained_layout=True)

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
    ax.set_xlabel("Time from grating onset (ms)")
    ax.set_ylabel("Firing rate (Hz)")
    ax.set_title("B. Responsive vs. Honest Null Unit PSTH (±SEM)")
    ax.legend(frameon=False, loc="upper right")

    # C: Balanced orientation decoding + blocked CV + IID vs periodic circular caveat
    ax = axes[1, 0]
    st_c = wf["stage_c_decoding"]
    null_bal = np.array(st_c["null_balanced_accuracies"])
    ax.hist(null_bal, bins=np.linspace(0.35, 0.72, 16), color="#b8bec4", edgecolor="white",
            label=f"IID shuffled null (mean {np.mean(null_bal):.3f})")
    ax.axvline(0.5, color="#333333", ls=":", lw=1.2, label="Balanced chance (0.50)")
    ax.axvline(st_c["observed_balanced_accuracy"], color="#c95a00", lw=2.2,
               label=f"Shuffled & block CV ({st_c['observed_balanced_accuracy']:.3f}, p={st_c['balanced_permutation_p_value']:.4f})")
    ax.text(0.52, 0.72, "75:25 class split\nPeriodic (p_circ=0.25)", transform=ax.transAxes,
            fontsize=8.0, bbox=dict(boxstyle="round,pad=0.25", fc="#fff8eb", ec="#d9a441", lw=0.8))
    ax.set_xlim(0.34, 1.04)
    ax.set_xlabel("5-fold CV balanced accuracy (n=100, 75:25 split)")
    ax.set_ylabel("Permutation count (100 shuffles)")
    ax.set_title("C. Leakage-Free Shuffled & Block Orientation Decoding")
    ax.legend(frameon=False, loc="upper left")

    # D: Concurrent VISpm LFP (80 um physical pitch)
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
    ax.set_xlabel("VISpm LFP contact index (80 µm verified pitch)")
    ax.set_ylabel("Gamma (30–80 Hz) power change (dB)")
    ax.set_title("D. Concurrent VISpm LFP: Log-Last vs. Naive dB & CSD")
    ax.legend(frameon=False, loc="lower left")

    _save(fig, "fig1_public_nwb_workflow")


def build_fig2() -> None:
    inv = json.loads((RES_DIR / "vflip_gi_investigation_p3.json").read_text(encoding="utf-8"))
    nulls = inv["stream_b_nulls"]
    planted = inv["stream_b_planted"]

    lineages = [
        ("vflip", "vFLIP", "#7f8c8d"),
        ("vflip2", "vFLIP2", "#34495e"),
        ("vflip_gi", "vFLIP-GI", "#1b8a5a"),
        ("gi_ols_detrend", "GI-OLS-Detrend", "#2b6cb0"),
        ("gi_robust_dualband", "GI-Robust-DualBand", "#c95a00"),
    ]

    fig, axes = plt.subplots(1, 3, figsize=(13.6, 4.4), constrained_layout=True)

    # A: Null & Adversarial FPR across all 5 lineages
    ax = axes[0]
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
        ax.bar(x + (idx - 2) * w, vals, w, yerr=[lo, hi], capsize=2.0, color=col, label=lbl,
               error_kw={"lw": 0.9})
    ax.axhline(0.05, color="#b22222", ls="--", lw=1.1, label="Nominal α=0.05")
    ax.set_xticks(x)
    ax.set_xticklabels([lbl for _, lbl in null_specs])
    ax.set_ylim(0, 1.15)
    ax.set_ylabel("False-positive rate (n=500, ±95% CP CI)")
    ax.set_title("A. Null & Adversarial Specificity (5 Lineages)")
    ax.legend(frameon=False, ncol=2, loc="upper left", fontsize=7.2)

    # B: SNR=4 Random-Gain Acceptance vs +-1c Localization
    ax = axes[1]
    s4r = planted["snr4_random"]
    x2 = np.arange(len(lineages))
    acc_v = [s4r[k]["accept_rate"] for k, _, _ in lineages]
    acc_lo = [s4r[k]["accept_rate"] - s4r[k]["accept_ci_95"][0] for k, _, _ in lineages]
    acc_hi = [s4r[k]["accept_ci_95"][1] - s4r[k]["accept_rate"] for k, _, _ in lineages]
    loc_v = [s4r[k]["recovery_1c"] for k, _, _ in lineages]
    loc_lo = [s4r[k]["recovery_1c"] - s4r[k]["recovery_1c_ci_95"][0] for k, _, _ in lineages]
    loc_hi = [s4r[k]["recovery_1c_ci_95"][1] - s4r[k]["recovery_1c"] for k, _, _ in lineages]
    w2 = 0.34
    ax.bar(x2 - w2 / 2, acc_v, w2, yerr=[acc_lo, acc_hi], capsize=2.5, color="#9ecae1", label="Motif accept rate", error_kw={"lw": 1.0})
    ax.bar(x2 + w2 / 2, loc_v, w2, yerr=[loc_lo, loc_hi], capsize=2.5, color="#1f4e78", label="±1-contact loc. rate", error_kw={"lw": 1.0})
    for xi, (k, _, _) in enumerate(lineages):
        med_e = s4r[k]["median_abs_err_c"]
        ax.text(xi + w2 / 2, loc_v[xi] + loc_hi[xi] + 0.03, f"{med_e:.1f}c", ha="center", va="bottom", fontsize=7.5, color="#1f4e78")
    ax.set_xticks(x2)
    ax.set_xticklabels(["vFLIP", "vFLIP2", "vFLIP-GI", "GI-OLS", "GI-Robust"], rotation=18, ha="right")
    ax.set_ylim(0, 1.18)
    ax.set_ylabel("Rate (SNR=4 random gain, n=200, ±95% CP CI)")
    ax.set_title("B. Random-Gain Acceptance vs. ±1c Localization")
    ax.legend(frameon=False, loc="upper right")

    # C: Localization +-1c accuracy across SNR=1, 2, 4, 8 (Random gain)
    ax = axes[2]
    snrs = [1, 2, 4, 8]
    for k, lbl, col in lineages:
        ys = [planted[f"snr{s}_random"][k]["recovery_1c"] for s in snrs]
        lo = [planted[f"snr{s}_random"][k]["recovery_1c"] - planted[f"snr{s}_random"][k]["recovery_1c_ci_95"][0] for s in snrs]
        hi = [planted[f"snr{s}_random"][k]["recovery_1c_ci_95"][1] - planted[f"snr{s}_random"][k]["recovery_1c"] for s in snrs]
        ax.errorbar(snrs, ys, yerr=[lo, hi], marker="o", lw=1.6, capsize=2.5, color=col, label=lbl)
    ax.set_xticks(snrs)
    ax.set_xlabel("Signal-to-noise ratio (SNR, random gain)")
    ax.set_ylabel("±1-contact localization rate (±95% CP CI)")
    ax.set_ylim(0, 0.50)
    ax.set_title("C. Random-Gain Localization Across SNR 1–8")
    ax.legend(frameon=False, loc="upper left", fontsize=7.5)

    _save(fig, "fig2_vflip_gi_lineage_comparison")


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

    fig, axes = plt.subplots(1, 3, figsize=(13.2, 4.1), constrained_layout=True)

    # A: RF fit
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

    # B: wPLI
    ax = axes[1]
    freqs = np.asarray(w_res["freqs"], dtype=float)
    vals = np.asarray(w_res["wpli_spectrum"], dtype=float)
    bmask = (freqs >= 4.0) & (freqs <= 80.0)
    ax.plot(freqs[bmask], vals[bmask], color="#2b8cbe", lw=1.8, label="wPLI(X+noise, Y+noise)")
    ax.axhline(we_sum["we4"]["wpli_mean"], color="#333333", ls="--", lw=1.1,
               label=f"WE4 mean = {we_sum['we4']['wpli_mean']:.3f}")
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("Detrended wPLI (unitless)")
    ax.set_ylim(0.0, 1.05)
    ax.set_title("B. Phase-Lagged Coupling Under 0-Lag Noise")
    ax.legend(frameon=False, fontsize=7.5, loc="lower left")

    # C: Granger
    ax = axes[2]
    g_xy = we_sum["we4"]["granger_x_to_y"]
    g_yx = we_sum["we4"]["granger_y_to_x"]
    p_xy, p_yx = we_sum["we4"]["p_fdr_bh"]
    ax.bar([0, 1], [g_xy, g_yx], color=["#1f4e79", "#bdbdbd"], width=0.52)
    ax.text(0, g_xy + 0.015, f"{g_xy:.3f} nats\n(p_FDR={p_xy:.4f})", ha="center", fontsize=8.0)
    ax.text(1, g_yx + 0.015, f"{g_yx:.5f} nats\n(p_FDR={p_yx:.4f})", ha="center", fontsize=8.0)
    ax.set_xticks([0, 1])
    ax.set_xticklabels(["X → Y (planted)", "Y → X (null)"], fontsize=8.5)
    ax.set_ylim(0.0, 0.54)
    ax.set_ylabel("Granger causality (nats)")
    ax.set_title("C. Directed Granger & Surrogate FDR")

    _save(fig, "fig3_rf_connectivity_controls")


def build_fig4() -> None:
    adj = json.loads((RES_DIR / "blinded_adjudication_p3.json").read_text(encoding="utf-8"))
    exp1_ana = json.loads((RES_DIR / "agentic_benchmark_analysis.json").read_text(encoding="utf-8"))
    aud = json.loads((RES_DIR / "benchmark_methodological_audit_p2.json").read_text(encoding="utf-8"))

    fig, axes = plt.subplots(1, 3, figsize=(13.2, 4.2), constrained_layout=True)

    # A: Exp 1 Methodological Conformity vs Blinded Scientific Correctness vs Execution Reliability
    ax = axes[0]
    e1 = adj["exp1"]
    metrics = ["Methodological\nConformity", "Blinded Sci.\nCorrectness", "Execution\nReliability"]
    x = np.arange(len(metrics))
    w = 0.24
    for idx, (arm, col) in enumerate([("C0", "#7f8c8d"), ("C1", "#2b6cb0"), ("C2", "#1b8a5a")]):
        ys = [e1["methodological_conformity"][arm], e1["blinded_scientific_correctness"][arm], e1["execution_reliability"][arm]]
        ax.bar(x + (idx - 1) * w, ys, w, color=col, label=arm)
        for xi, yv in zip(x, ys):
            ax.text(xi + (idx - 1) * w, yv + 0.015, f"{yv:.3f}", ha="center", va="bottom", fontsize=7.0, rotation=90)
    ax.set_xticks(x)
    ax.set_xticklabels(metrics)
    ax.set_ylim(0, 1.26)
    ax.set_ylabel("Task-clustered mean score (n=18 tasks)")
    ax.set_title("A. Exp. 1: Conformity vs. Blinded Correctness (p_holm=1.00)")
    ax.legend(frameon=False, ncol=3, loc="upper center")

    # B: Cost trade-off (task-clustered 95% bootstrap CI from agentic_benchmark_results.json)
    ax = axes[1]
    exp1_res = json.loads((RES_DIR / "agentic_benchmark_results.json").read_text(encoding="utf-8"))
    trials = exp1_res["trials"]
    tids = sorted({tr["task_id"] for tr in trials})
    rng = np.random.default_rng(20261213)
    arms = ["C0", "C1", "C2"]
    cost_m, cost_lo, cost_hi = [], [], []
    for arm in arms:
        cvecs = np.array([np.mean([tr["total_cost_usd"] for tr in trials if tr["task_id"] == tid and tr["arm"] == arm]) for tid in tids])
        m = float(np.mean(cvecs))
        bm = np.mean(cvecs[rng.integers(0, len(cvecs), size=(5000, len(cvecs)))], axis=1)
        cost_m.append(m)
        cost_lo.append(m - float(np.percentile(bm, 2.5)))
        cost_hi.append(float(np.percentile(bm, 97.5)) - m)
    ax.bar(arms, cost_m, yerr=[cost_lo, cost_hi], capsize=3.5, color=["#7f8c8d", "#2b6cb0", "#1b8a5a"], width=0.5)
    for i, (m, hi) in enumerate(zip(cost_m, cost_hi)):
        ax.text(i, m + hi + 0.004, f"${m:.3f}", ha="center", va="bottom", fontsize=8.5)
    ax.set_ylim(0, 0.16)
    ax.set_ylabel("Mean cost / execution (USD, ±95% CI)")
    ax.set_title("B. Cost Trade-Off (C2 vs C1 p_holm=0.00014)")

    # C: Audit of 15 non-1.0 executions
    ax = axes[2]
    cats = ["T04 Oracle\nNaN Onset", "T09 C0 Valid\nAlt. Threshold", "Missing\nresult.json"]
    cnts = [9, 3, 3]
    cols = ["#e6ab02", "#2b6cb0", "#984ea3"]
    bars = ax.bar(cats, cnts, color=cols, width=0.55)
    for b, c in zip(bars, cnts):
        ax.text(b.get_x() + b.get_width() / 2, c + 0.25, str(c), ha="center", va="bottom", fontsize=9.0)
    ax.set_ylim(0, 11.5)
    ax.set_ylabel("Execution count (of 162)")
    ax.set_title("C. Audit of All 15 Non-1.0 Executions")

    _save(fig, "fig4_exp1_confirmatory_audit")


def build_fig5() -> None:
    adj = json.loads((RES_DIR / "blinded_adjudication_p3.json").read_text(encoding="utf-8"))
    exp2_res = json.loads((RES_DIR / "challenge_benchmark_results.json").read_text(encoding="utf-8"))
    aud = json.loads((RES_DIR / "benchmark_methodological_audit_p2.json").read_text(encoding="utf-8"))

    fig = plt.figure(figsize=(14.4, 4.8), constrained_layout=True)
    gs = fig.add_gridspec(1, 3, width_ratios=[1.05, 0.95, 1.35])

    # A: Conformity vs Blinded Scientific Correctness across models + Pooled
    ax = fig.add_subplot(gs[0])
    models = [("claude-sonnet-5-5", "Sonnet 5.5"), ("claude-haiku-5-5", "Haiku 5.5"),
              ("gemini-4-carbon-medium", "Gemini 4"), ("pooled", "Pooled")]
    x = np.arange(len(models))
    w = 0.24
    for idx, (arm, col) in enumerate([("C0", "#7f8c8d"), ("C1", "#2b6cb0"), ("C2", "#1b8a5a")]):
        conf_y = [adj["exp2"][m]["methodological_conformity"][arm] for m, _ in models]
        sem_y = [adj["exp2"][m]["blinded_scientific_correctness"][arm] for m, _ in models]
        ax.bar(x + (idx - 1) * w, conf_y, w, color=col, label=f"{arm} conformity" if idx < 3 else None)
        ax.scatter(x + (idx - 1) * w, sem_y, marker="D", s=28, facecolors="white", edgecolors="#9e0142",
                   lw=1.3, zorder=5, label="Blinded correctness" if idx == 0 else None)
    ax.set_xticks(x)
    ax.set_xticklabels([lbl for _, lbl in models])
    ax.set_ylim(0, 1.24)
    ax.set_ylabel("Task-clustered mean score (n=12 tasks)")
    ax.set_title("A. Exp. 2: Conformity vs. Blinded Correctness")
    ax.legend(frameon=False, ncol=2, loc="upper right", fontsize=7.5)

    # B: Wall-clock latency + 95% bootstrap CI
    ax = fig.add_subplot(gs[1])
    rng = np.random.default_rng(20261213)
    m_keys = ["claude-sonnet-5-5", "claude-haiku-5-5", "gemini-4-carbon-medium"]
    m_lbls = ["Sonnet 5.5\n(0/24 T/O)", "Haiku 5.5\n(0/24 T/O)", "Gemini 4\n(7/10/9 T/O)"]
    x_b = np.arange(len(m_keys))
    for idx, (arm, col) in enumerate([("C0", "#7f8c8d"), ("C1", "#2b6cb0"), ("C2", "#1b8a5a")]):
        means, los, his = [], [], []
        for mk in m_keys:
            vals = np.array([tr["elapsed_s"] for tr in exp2_res["trials"] if tr["model"] == mk and tr["arm"] == arm], dtype=float)
            m_val = float(np.mean(vals))
            boot = np.mean(vals[rng.integers(0, len(vals), size=(4000, len(vals)))], axis=1)
            lo, hi = np.percentile(boot, [2.5, 97.5])
            means.append(m_val)
            los.append(m_val - lo)
            his.append(hi - m_val)
        ax.bar(x_b + (idx - 1) * w, means, w, yerr=[los, his], capsize=2.5, color=col, label=arm)
    ax.axhline(300.0, color="#b22222", ls="--", lw=1.2, label="300 s cap")
    ax.set_xticks(x_b)
    ax.set_xticklabels(m_lbls)
    ax.set_ylim(0, 360)
    ax.set_ylabel("Mean wall-clock time / exec. (s, ±95% CI)")
    ax.set_title("B. Runtime & 300 s Timeout Overhead")
    ax.legend(frameon=False, ncol=2, loc="upper left", fontsize=7.5)

    # C: 12 x 9 heatmap
    ax = fig.add_subplot(gs[2])
    tasks = [f"CH{i:02d}" for i in range(1, 13)]
    mat = np.zeros((12, 9))
    to_mat = np.zeros((12, 9), dtype=int)
    grid = aud["exp2_audit"]["matrix_12x9"]
    col_labels = []
    for mi, mk in enumerate(m_keys):
        for ai, arm in enumerate(["C0", "C1", "C2"]):
            col_labels.append(arm)
            c_idx = mi * 3 + ai
            for ti, tid in enumerate(tasks):
                cell = grid[tid][mk][arm]
                mat[ti, c_idx] = cell["mean_accuracy"]
                to_mat[ti, c_idx] = cell["n_timeouts"]
    im = ax.imshow(mat, cmap="YlGnBu", vmin=0.0, vmax=1.0, aspect="auto")
    for r in range(12):
        for c in range(9):
            val = mat[r, c]
            txt = f"{val:.1f}" + ("*" if to_mat[r, c] > 0 else "")
            ax.text(c, r, txt, ha="center", va="center", fontsize=7.2,
                    color="white" if val >= 0.65 else "black")
    ax.axvline(2.5, color="white", lw=2.0)
    ax.axvline(5.5, color="white", lw=2.0)
    ax.set_xticks(np.arange(9))
    ax.set_xticklabels(col_labels, fontsize=8.0)
    ax.set_yticks(np.arange(12))
    ax.set_yticklabels(tasks, fontsize=8.0)
    ax.text(1.0, -0.85, "Sonnet 5.5", ha="center", va="bottom", fontsize=8.5, fontweight="bold")
    ax.text(4.0, -0.85, "Haiku 5.5", ha="center", va="bottom", fontsize=8.5, fontweight="bold")
    ax.text(7.0, -0.85, "Gemini 4 (*T/O)", ha="center", va="bottom", fontsize=8.5, fontweight="bold")
    ax.set_title("C. 12×9 Model × Arm Accuracy (*=timeout)", pad=24)
    fig.colorbar(im, ax=ax, fraction=0.035, pad=0.02, label="Mean score")

    _save(fig, "fig5_exp2_challenge_audit")


def main() -> None:
    build_fig1()
    build_fig2()
    build_fig3()
    build_fig4()
    build_fig5()
    print("Built all 5 p3.0 figures in", OUT_DIR)


if __name__ == "__main__":
    main()
