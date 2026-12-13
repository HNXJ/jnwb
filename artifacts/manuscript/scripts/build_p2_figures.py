"""Build all 5 publication-grade figures for JNWB p2.0 under artifacts/manuscript/figures/p2/."""
from __future__ import annotations

import json
import pathlib
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
RES_DIR = REPO_ROOT / "artifacts" / "manuscript" / "results"
CAL_DIR = REPO_ROOT / "artifacts" / "benchmarks" / "calibration"
OUT_DIR = REPO_ROOT / "artifacts" / "manuscript" / "figures" / "p2"
OUT_DIR.mkdir(parents=True, exist_ok=True)

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from jnwb.connectivity import granger  # noqa: E402
from jnwb.rf import map_rf_grid  # noqa: E402
from jnwb.spectral import wpli  # noqa: E402
from jnwb.statistics import fdr_correct  # noqa: E402


def build_fig1(pub_wf: dict) -> None:
    """Figure 1: Integrated public DANDI 000253 workflow (4 panels)."""
    fig, axes = plt.subplots(2, 2, figsize=(11.4, 7.6), constrained_layout=True)
    pop = pub_wf["stage_b_population"]
    units = pop["units"]
    mods = np.array([u["mod_hz"] for u in units])
    sigs = np.array([u["significant_fdr"] for u in units])

    # Panel A: Population evoked modulation distribution (n=246 good units)
    ax = axes[0, 0]
    bins = np.linspace(-10.0, 22.0, 33)
    ax.hist(mods[~sigs], bins=bins, color="#9e9e9e", alpha=0.8, label=f"Not FDR sig. (n={int(np.sum(~sigs))})")
    ax.hist(mods[sigs], bins=bins, color="#1f4e79", alpha=0.88, label=f"BH-FDR q < 0.05 (n={int(np.sum(sigs))})")
    ax.axvline(0.0, color="#333333", linestyle=":", linewidth=1.0)
    ax.axvline(pop["mean_modulation_hz"], color="#b22222", linestyle="--", linewidth=1.4,
               label=f"Mean +{pop['mean_modulation_hz']:.2f} Hz")
    ax.set_xlabel("Evoked - baseline rate (Hz)")
    ax.set_ylabel("Curated good units (count)")
    ax.set_title("A. DANDI 000253 Population Responsiveness (n=246)")
    ax.legend(frameon=False, fontsize=7.5, loc="upper right")

    # Panel B: Contrasting PSTHs (Unit 249 responsive vs Unit 3 null)
    ax = axes[0, 1]
    top = pop["psth_compare"]["top_responsive"]
    null = pop["psth_compare"]["null_unit3"]
    c_ms = np.array(top["centers_ms"])
    t_mean, t_sem = np.array(top["mean_hz"]), np.array(top["sem_hz"])
    n_mean, n_sem = np.array(null["mean_hz"]), np.array(null["sem_hz"])
    ax.plot(c_ms, t_mean, color="#1b9e77", linewidth=1.8, label=f"Unit {top['unit_index']} (cluster p={top['min_cluster_p']:.3f})")
    ax.fill_between(c_ms, t_mean - t_sem, t_mean + t_sem, color="#1b9e77", alpha=0.20)
    ax.plot(c_ms, n_mean, color="#7570b3", linewidth=1.6, label=f"Unit {null['unit_index']} (0 clusters, p={null['min_cluster_p']:.1f})")
    ax.fill_between(c_ms, n_mean - n_sem, n_mean + n_sem, color="#7570b3", alpha=0.18)
    ax.axvline(0.0, color="#b22222", linestyle="--", linewidth=1.0)
    ax.set_xlabel("Time from grating onset (ms)")
    ax.set_ylabel("Firing rate (Hz)")
    ax.set_title("B. Responsive vs. Honest Null Unit PSTH (±SEM)")
    ax.legend(frameon=False, fontsize=7.5, loc="upper right")

    # Panel C: Orientation balanced decoding vs shuffled null (75:25 class split)
    ax = axes[1, 0]
    dec = pub_wf["stage_c_decoding"]
    ax.hist(dec["null_balanced_accuracies"], bins=np.linspace(0.35, 1.02, 22), color="#bdbdbd",
            edgecolor="white", label=f"Label-shuffled null (mean {dec['null_mean_balanced_accuracy']:.3f})")
    ax.axvline(0.50, color="#555555", linestyle=":", linewidth=1.2, label="Balanced chance (0.50)")
    ax.axvline(dec["observed_balanced_accuracy"], color="#d95f02", linewidth=2.0,
               label=f"Observed balanced acc. ({dec['observed_balanced_accuracy']:.3f}, p={dec['balanced_permutation_p_value']:.4f})")
    ax.set_xlabel("5-fold CV balanced accuracy (n=100, 75:25 split)")
    ax.set_ylabel("Permutation count (100 shuffles)")
    ax.set_title("C. Leakage-Free Orientation Decoding vs. Null")
    ax.legend(frameon=False, fontsize=7.2, loc="upper left")

    # Panel D: Concurrent VISpm LFP Jensen bias (aggregate_to_db vs naive mean-of-dB)
    ax = axes[1, 1]
    lfp = pub_wf["stage_d_lfp_mne_csd"]
    ch = np.arange(len(lfp["gamma_db_log_last"]))
    ax.plot(ch, lfp["gamma_db_log_last"], "o-", color="#1f4e79", linewidth=1.8,
            label="aggregate_to_db (log-last)")
    ax.plot(ch, lfp["gamma_db_naive_mean"], "s--", color="#e41a1c", linewidth=1.5,
            label="Naive mean(10 log10 P/B)")
    ax.fill_between(ch, lfp["gamma_db_naive_mean"], lfp["gamma_db_log_last"],
                    color="#fdae6b", alpha=0.35, label=f"Jensen bias (+{lfp['mean_jensen_bias_db']:.3f} dB mean)")
    ax.set_xticks(ch)
    ax.set_xlabel("VISpm LFP contact index (40 µm pitch)")
    ax.set_ylabel("Gamma (30–80 Hz) power change (dB)")
    ax.set_title("D. Concurrent VISpm LFP: Log-Last vs. Naive dB")
    ax.legend(frameon=False, fontsize=7.5, loc="lower left")

    fig.savefig(OUT_DIR / "fig1_public_nwb_workflow.png", dpi=220)
    fig.savefig(OUT_DIR / "fig1_public_nwb_workflow.pdf")
    plt.close(fig)


def build_fig2(cal: dict) -> None:
    """Figure 2: vFLIP-GI mathematical calibration, spectral segregation & localization trade-off."""
    fig, axes = plt.subplots(1, 3, figsize=(13.2, 4.1), constrained_layout=True)

    # Panel A: Held-out SNR=0 FPR across 100 um & 200 um probe geometries (16, 24, 32, 64 ch)
    ax = axes[0]
    geoms = ["16x100", "24x100", "32x100", "64x100", "32x200", "64x200"]
    g_labels = ["16×100", "24×100", "32×100", "64×100", "32×200", "64×200"]
    x = np.arange(len(geoms))
    w = 0.25
    def _ci_errs(key: str):
        vals = [cal["geometry_eval"][g][key]["fpr_or_tpr"] for g in geoms]
        lo = [max(0.0, v - cal["geometry_eval"][g][key]["ci_95"][0]) for g, v in zip(geoms, vals)]
        hi = [max(0.0, cal["geometry_eval"][g][key]["ci_95"][1] - v) for g, v in zip(geoms, vals)]
        return vals, [lo, hi]
    v2_vals, v2_err = _ci_errs("v2_at_6")
    fx_vals, fx_err = _ci_errs("gi_at_fixed_ref")
    gc_vals, gc_err = _ci_errs("gi_at_geom_cut")

    ax.bar(x - w, v2_vals, width=w, yerr=v2_err, capsize=2, color="#7f7f7f", label="vFLIP2 (@6.0)")
    ax.bar(x, fx_vals, width=w, yerr=fx_err, capsize=2, color="#377eb8", label="vFLIP-GI (@7.06)")
    ax.bar(x + w, gc_vals, width=w, yerr=gc_err, capsize=2, color="#1b9e77", label="vFLIP-GI (geom cut)")
    ax.axhline(0.05, color="#b22222", linestyle="--", linewidth=1.0, label="Nominal α=0.05")
    ax.set_xticks(x)
    ax.set_xticklabels(g_labels, fontsize=7.5, rotation=20)
    ax.set_ylim(0.0, 0.85)
    ax.set_ylabel("Null FPR (SNR=0, n=500, ±95% CP CI)")
    ax.set_title("A. Geometry-Conditioned Null Calibration")
    ax.legend(frameon=False, fontsize=7.0, loc="upper left")

    # Panel B: Normalization-induced spectral segregation
    ax = axes[1]
    fams = ["broadband_ramp", "gamma_only_ramp", "beta_only_ramp", "aperiodic_1f_tilt"]
    f_labels = ["Broadband\nramp", "Gamma-only\nramp", "Beta-only\nramp", "Aperiodic\n1/f tilt"]
    sn = cal["spectral_null_eval"]
    fx = np.arange(len(fams))
    v2_r = [sn[f]["v2_rate"] for f in fams]
    gi_r = [sn[f]["gi_rate"] for f in fams]
    v2_err = [[sn[f]["v2_rate"] - sn[f]["v2_ci_95"][0] for f in fams], [sn[f]["v2_ci_95"][1] - sn[f]["v2_rate"] for f in fams]]
    gi_err = [[sn[f]["gi_rate"] - sn[f]["gi_ci_95"][0] for f in fams], [sn[f]["gi_ci_95"][1] - sn[f]["gi_rate"] for f in fams]]
    ax.bar(fx - 0.17, v2_r, width=0.34, yerr=v2_err, capsize=3, color="#7f7f7f", label="vFLIP2")
    ax.bar(fx + 0.17, gi_r, width=0.34, yerr=gi_err, capsize=3, color="#1b9e77", label="vFLIP-GI")
    ax.set_xticks(fx)
    ax.set_xticklabels(f_labels, fontsize=7.5)
    ax.set_ylim(0.0, 1.18)
    ax.set_ylabel("Motif acceptance rate (n=500, ±95% CI)")
    ax.set_title("B. Single-Band & Aperiodic Slope Segregation")
    ax.legend(frameon=False, fontsize=7.5, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.01))

    # Panel C: Invariance vs accuracy (SNR=4 across gain modes) with 95% Clopper-Pearson CIs
    from scipy.stats import binomtest
    ax = axes[2]
    pr = cal["planted_recovery"]["4"]
    gmodes = ["uniform", "checker", "random"]
    gm_labels = ["Uniform\ngain", "Checker\ngain", "Random\ngain"]
    gx = np.arange(len(gmodes))
    def _acc_ci(est: str):
        vals = [pr[m][est]["accept_rate"] for m in gmodes]
        lo, hi = [], []
        for m, v in zip(gmodes, vals):
            ci = binomtest(pr[m][est]["n_accepted"], pr[m][est]["n_total"]).proportion_ci(method="exact")
            lo.append(max(0.0, v - ci.low))
            hi.append(max(0.0, ci.high - v))
        return vals, [lo, hi]
    def _rec_ci(est: str):
        vals = [pr[m][est]["recovery_rate_1c"] for m in gmodes]
        lo = [max(0.0, v - pr[m][est]["recovery_ci_95"][0]) for m, v in zip(gmodes, vals)]
        hi = [max(0.0, pr[m][est]["recovery_ci_95"][1] - v) for m, v in zip(gmodes, vals)]
        return vals, [lo, hi]
    v2_acc, v2_acc_err = _acc_ci("v2")
    gi_acc, gi_acc_err = _acc_ci("gi")
    v2_rec, v2_rec_err = _rec_ci("v2")
    gi_rec, gi_rec_err = _rec_ci("gi")
    w4 = 0.19
    ax.bar(gx - 1.5 * w4, v2_acc, width=w4, yerr=v2_acc_err, capsize=2, color="#bdbdbd", label="vFLIP2 Accept")
    ax.bar(gx - 0.5 * w4, gi_acc, width=w4, yerr=gi_acc_err, capsize=2, color="#a6dba0", label="vFLIP-GI Accept")
    ax.bar(gx + 0.5 * w4, v2_rec, width=w4, yerr=v2_rec_err, capsize=2, color="#525252", label="vFLIP2 ±1 ch")
    b_gi_rec = ax.bar(gx + 1.5 * w4, gi_rec, width=w4, yerr=gi_rec_err, capsize=2, color="#1b7837", label="vFLIP-GI ±1 ch")
    for idx_m, m in enumerate(gmodes):
        med = pr[m]["gi"]["median_abs_err_c"]
        ax.text(gx[idx_m] + 1.5 * w4, gi_rec[idx_m] + gi_rec_err[1][idx_m] + 0.03,
                f"med\n{med:.0f}c", ha="center", va="bottom", fontsize=6.2, color="#1b7837")
    ax.set_xticks(gx)
    ax.set_xticklabels(gm_labels, fontsize=8)
    ax.set_ylim(0.0, 1.26)
    ax.set_ylabel("Rate (SNR=4, n=200, ±95% CP CI)")
    ax.set_title("C. Gain Invariance vs. ±1 Contact Localization")
    ax.legend(frameon=False, fontsize=6.8, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.01))

    fig.savefig(OUT_DIR / "fig2_vflip_gi_foundations.png", dpi=220)
    fig.savefig(OUT_DIR / "fig2_vflip_gi_foundations.pdf")
    plt.close(fig)


def build_fig3(we_sum: dict) -> None:
    """Figure 3: Synthetic ground-truth recovery & null controls (RF, wPLI, Granger)."""
    rng = np.random.default_rng(101)
    xs = np.linspace(-5.0, 5.0, 7)
    ys = np.linspace(-5.0, 5.0, 7)
    gx, gy = np.meshgrid(xs, ys)
    true1, true2 = (1.5, -1.0), (2.1, -0.5)
    lam1 = 2.0 + 35.0 * np.exp(-0.5 * (((gx - true1[0]) / 1.4) ** 2 + ((gy - true1[1]) / 1.4) ** 2))
    lam2 = 2.5 + 32.0 * np.exp(-0.5 * (((gx - true2[0]) / 1.5) ** 2 + ((gy - true2[1]) / 1.5) ** 2))
    rates1 = np.array([rng.poisson(lam1) for _ in range(8)]).mean(axis=0)
    rates2 = np.array([rng.poisson(lam2) for _ in range(8)]).mean(axis=0)

    # Multi-area connectivity seeded simulation matching WE4 exactly
    rng4 = np.random.default_rng(99)
    fs = 500.0
    n_trials, n_t = 30, 500
    x_sig = rng4.normal(0.0, 1.0, size=(n_trials, n_t))
    y_sig = rng4.normal(0.0, 0.7, size=(n_trials, n_t))
    for t in range(2, n_t):
        x_sig[:, t] = 0.6 * x_sig[:, t - 1] + rng4.normal(0.0, 0.7, size=n_trials)
        y_sig[:, t] = 0.5 * y_sig[:, t - 1] + 0.55 * x_sig[:, t - 2] + rng4.normal(0.0, 0.6, size=n_trials)
    common = rng4.normal(0.0, 0.8, size=(n_trials, n_t))
    w_res = wpli((x_sig + common).ravel(), (y_sig + common).ravel(), fs=fs, freq_range_hz=(4.0, 80.0), detrend="constant")

    fig, axes = plt.subplots(1, 3, figsize=(12.6, 3.8), constrained_layout=True)

    # Panel A: RF map with explicit ground truth vs fitted center
    ax = axes[0]
    im = ax.imshow(rates1, origin="lower", extent=[-5.83, 5.83, -5.83, 5.83], cmap="viridis")
    ax.plot(true1[0], true1[1], "o", color="white", markersize=7, markeredgecolor="black", label="Planted center (1.5, -1.0)")
    rf1_c = we_sum["we3"]["rf1_center"]
    ax.plot(rf1_c[0], rf1_c[1], "r+", markersize=11, markeredgewidth=2.2,
            label=f"Fit ({rf1_c[0]:.2f}, {rf1_c[1]:.2f}), R²={we_sum['we3']['rf1_r2']:.3f}")
    ax.set_xlabel("Azimuth (deg)")
    ax.set_ylabel("Elevation (deg)")
    ax.set_title(f"A. 2D RF Ground Truth vs. Fit (null p={we_sum['we3']['rf_null_p_value']:.2f})")
    ax.legend(frameon=True, facecolor="white", framealpha=0.85, fontsize=6.8, loc="upper left")
    fig.colorbar(im, ax=ax, shrink=0.82, label="Rate (Hz)")

    # Panel B: wPLI spectrum under zero-lag noise
    ax = axes[1]
    freqs = np.asarray(w_res["freqs"], dtype=float)
    vals = np.asarray(w_res["wpli_spectrum"], dtype=float)
    bmask = (freqs >= 4.0) & (freqs <= 80.0)
    ax.plot(freqs[bmask], vals[bmask], color="#2b8cbe", linewidth=1.8, label="wPLI(X+noise, Y+noise)")
    ax.axhline(we_sum["we4"]["wpli_mean"], color="#333333", linestyle="--", linewidth=1.1,
               label=f"WE4 mean = {we_sum['we4']['wpli_mean']:.3f}")
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("wPLI (unitless)")
    ax.set_ylim(0.0, 1.05)
    ax.set_title("B. Phase-Lagged Coupling Under 0-Lag Noise")
    ax.legend(frameon=False, fontsize=7.5, loc="lower left")

    # Panel C: Directed Granger causality with BH-FDR
    ax = axes[2]
    g_xy = we_sum["we4"]["granger_x_to_y"]
    g_yx = we_sum["we4"]["granger_y_to_x"]
    p_xy, p_yx = we_sum["we4"]["p_fdr_bh"]
    bars = ax.bar([0, 1], [g_xy, g_yx], color=["#1f4e79", "#bdbdbd"], width=0.52)
    ax.text(0, g_xy + 0.015, f"{g_xy:.3f}\n(p_FDR={p_xy:.4f})", ha="center", fontsize=7.8)
    ax.text(1, g_yx + 0.015, f"{g_yx:.5f}\n(p_FDR={p_yx:.4f})", ha="center", fontsize=7.8)
    ax.set_xticks([0, 1])
    ax.set_xticklabels(["X → Y (planted)", "Y → X (null)"], fontsize=8.5)
    ax.set_ylim(0.0, 0.52)
    ax.set_ylabel("Granger causality (nats)")
    ax.set_title("C. Directed Granger & Surrogate FDR")

    fig.savefig(OUT_DIR / "fig3_rf_connectivity_controls.png", dpi=220)
    fig.savefig(OUT_DIR / "fig3_rf_connectivity_controls.pdf")
    plt.close(fig)


def build_fig4(exp1_res: dict, exp1_ana: dict, audit_p2: dict) -> None:
    """Figure 4: Experiment 1 confirmatory benchmark with task-clustered 95% bootstrap CIs."""
    fig, axes = plt.subplots(1, 3, figsize=(12.4, 3.9), constrained_layout=True)
    trials = exp1_res["trials"]
    strata_keys = ["A_single_op", "B_composite", "C_refusal_null", "D_neutral"]
    strata_labels = ["Single\nOp (n=6)", "Composite\n(n=5)", "Refusal/\nNull (n=4)", "Neutral\n(n=3)", "Overall\n(n=18)"]
    arms = ["C0", "C1", "C2"]
    colors = {"C0": "#7f7f7f", "C1": "#377eb8", "C2": "#1b9e77"}
    rng = np.random.default_rng(20261212)

    # Panel A: Accuracy by stratum + overall with 95% task-clustered bootstrap CIs
    ax = axes[0]
    x = np.arange(len(strata_labels))
    w = 0.25
    for idx_a, arm in enumerate(arms):
        means, lo_err, hi_err = [], [], []
        for s in strata_keys + ["ALL"]:
            sub_tids = sorted({tr["task_id"] for tr in trials if (s == "ALL" or tr["stratum"] == s)})
            tvecs = np.array([np.mean([tr["score"] for tr in trials if tr["task_id"] == tid and tr["arm"] == arm]) for tid in sub_tids])
            m = float(np.mean(tvecs))
            bidx = rng.integers(0, len(tvecs), size=(5000, len(tvecs)))
            bmeans = np.mean(tvecs[bidx], axis=1)
            means.append(m)
            lo_err.append(max(0.0, m - float(np.percentile(bmeans, 2.5))))
            hi_err.append(max(0.0, float(np.percentile(bmeans, 97.5)) - m))
        ax.bar(x + (idx_a - 1) * w, means, width=w, yerr=[lo_err, hi_err], capsize=2,
               label=arm, color=colors[arm])
    ax.set_xticks(x)
    ax.set_xticklabels(strata_labels, fontsize=7.5)
    ax.set_ylim(0.0, 1.18)
    ax.set_ylabel("Mean task accuracy (±95% boot. CI)")
    ax.set_title("A. Accuracy by Stratum (p_holm = 1.000)")
    ax.legend(frameon=False, fontsize=8, loc="upper center", ncol=3, bbox_to_anchor=(0.5, 1.01))

    # Panel B: Per-execution USD cost with 95% CIs
    ax = axes[1]
    bx = np.arange(len(arms))
    c_means, c_lo, c_hi = [], [], []
    for arm in arms:
        tids = sorted({tr["task_id"] for tr in trials})
        cvecs = np.array([np.mean([tr["total_cost_usd"] for tr in trials if tr["task_id"] == tid and tr["arm"] == arm]) for tid in tids])
        m = float(np.mean(cvecs))
        bidx = rng.integers(0, len(cvecs), size=(5000, len(cvecs)))
        bm = np.mean(cvecs[bidx], axis=1)
        c_means.append(m)
        c_lo.append(m - float(np.percentile(bm, 2.5)))
        c_hi.append(float(np.percentile(bm, 97.5)) - m)
    bars = ax.bar(bx, c_means, yerr=[c_lo, c_hi], capsize=4, width=0.5, color=["#7f7f7f", "#377eb8", "#1b9e77"])
    for bar, val, hi in zip(bars, c_means, c_hi):
        ax.text(bar.get_x() + bar.get_width() / 2.0, val + hi + 0.004, f"${val:.3f}", ha="center", fontsize=8)
    ax.set_xticks(bx)
    ax.set_xticklabels(arms)
    ax.set_ylim(0.0, 0.155)
    ax.set_ylabel("Mean cost / execution (USD, ±95% CI)")
    ax.set_title("B. Cost Trade-Off (C2 vs C1 p_holm=0.00014)")

    # Panel C: Diagnostic breakdown of all 15 non-1.0 executions
    ax = axes[2]
    fc = exp1_ana["failure_categories"]
    cats = ["T04 Oracle\nNaN Onset", "T09 C0 Alt.\nThreshold", "Missing\nresult.json"]
    cat_vals = [fc["T04_onset_oracle_nan"], fc["T09_c0_cluster_threshold"], fc["execution_missing_result_json"]]
    ax.bar(range(len(cats)), cat_vals, color=["#e6ab02", "#e41a1c", "#984ea3"], width=0.55)
    for idx_c, v in enumerate(cat_vals):
        ax.text(idx_c, v + 0.25, str(v), ha="center", fontsize=8.5)
    ax.set_xticks(range(len(cats)))
    ax.set_xticklabels(cats, fontsize=7.8)
    ax.set_ylim(0, 11.2)
    ax.set_ylabel("Execution count (of 162)")
    ax.set_title("C. All 15 Non-1.0 Executions", fontsize=10.5)

    fig.savefig(OUT_DIR / "fig4_exp1_confirmatory.png", dpi=220)
    fig.savefig(OUT_DIR / "fig4_exp1_confirmatory.pdf")
    plt.close(fig)


def build_fig5(exp2_res: dict, exp2_ana: dict, exp2_diag: dict, audit_p2: dict) -> None:
    """Figure 5: Experiment 2 with 95% CIs, separated Gemini estimands, and explicit 12 x 9 Model x Arm heatmap."""
    fig, axes = plt.subplots(1, 3, figsize=(13.8, 4.4), gridspec_kw={"width_ratios": [1.0, 1.0, 1.35]}, constrained_layout=True)
    trials = exp2_res["trials"]
    models = ["claude-sonnet-5-5", "claude-haiku-5-5", "gemini-4-carbon-medium"]
    arms = ["C0", "C1", "C2"]
    colors = {"C0": "#7f7f7f", "C1": "#377eb8", "C2": "#1b9e77"}
    rng = np.random.default_rng(20261213)
    task_ids = sorted({tr["task_id"] for tr in trials})

    # Panel A: Unconditional accuracy + 95% bootstrap CIs + Gemini exploratory conditional diamonds
    ax = axes[0]
    g_labels = ["Sonnet 5.5", "Haiku 5.5", "Gemini 4\nCarbon", "Pooled\n(n=12 tasks)"]
    x = np.arange(4)
    w = 0.25
    for idx_a, arm in enumerate(arms):
        means, lo_err, hi_err = [], [], []
        for m in models + ["POOLED"]:
            if m == "POOLED":
                tvecs = np.array([np.mean([tr["score"] for tr in trials if tr["task_id"] == tid and tr["arm"] == arm]) for tid in task_ids])
            else:
                tvecs = np.array([np.mean([tr["score"] for tr in trials if tr["task_id"] == tid and tr["model"] == m and tr["arm"] == arm]) for tid in task_ids])
            mu = float(np.mean(tvecs))
            bidx = rng.integers(0, len(tvecs), size=(5000, len(tvecs)))
            bm = np.mean(tvecs[bidx], axis=1)
            means.append(mu)
            lo_err.append(max(0.0, mu - float(np.percentile(bm, 2.5))))
            hi_err.append(max(0.0, float(np.percentile(bm, 97.5)) - mu))
        ax.bar(x + (idx_a - 1) * w, means, width=w, yerr=[lo_err, hi_err], capsize=2, label=arm, color=colors[arm])

    # Overlay exploratory conditional-on-completion accuracy for Gemini (hollow diamonds)
    for idx_a, arm in enumerate(arms):
        cond_val = exp2_diag["per_model_arm"]["gemini-4-carbon-medium"][arm]["conditional_on_json_completion"]["trial_mean_accuracy"]
        ax.plot(2 + (idx_a - 1) * w, cond_val, "D", markerfacecolor="white", markeredgecolor="#b22222",
                markersize=5.5, markeredgewidth=1.4, label=("Gemini cond. (expl.)" if idx_a == 0 else None))
    ax.set_xticks(x)
    ax.set_xticklabels(g_labels, fontsize=7.5)
    ax.set_ylim(0.0, 1.24)
    ax.set_ylabel("Mean task accuracy (±95% boot. CI)")
    ax.set_title("A. Exp. 2 Accuracy (p_holm = 1.000)")
    ax.legend(frameon=False, fontsize=6.8, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.01))

    # Panel B: Wall-clock latency & 300 s timeout rate with task-clustered 95% bootstrap CIs
    ax = axes[1]
    mx = np.arange(len(models))
    m_short = ["Sonnet 5.5\n(0/24 T/O)", "Haiku 5.5\n(0/24 T/O)", "Gemini 4\n(7/10/9 T/O)"]
    for idx_a, arm in enumerate(arms):
        times_v, t_lo, t_hi = [], [], []
        for m in models:
            tvecs = np.array([np.mean([tr["elapsed_s"] for tr in trials if tr["task_id"] == tid and tr["model"] == m and tr["arm"] == arm]) for tid in task_ids])
            mu = float(np.mean(tvecs))
            bidx = rng.integers(0, len(tvecs), size=(5000, len(tvecs)))
            bm = np.mean(tvecs[bidx], axis=1)
            times_v.append(mu)
            t_lo.append(max(0.0, mu - float(np.percentile(bm, 2.5))))
            t_hi.append(max(0.0, float(np.percentile(bm, 97.5)) - mu))
        ax.bar(mx + (idx_a - 1) * w, times_v, width=w, yerr=[t_lo, t_hi], capsize=2, label=arm, color=colors[arm])
    ax.axhline(300.0, color="#b22222", linestyle="--", linewidth=1.0, label="300 s cap")
    ax.set_xticks(mx)
    ax.set_xticklabels(m_short, fontsize=7.5)
    ax.set_ylim(0.0, 365.0)
    ax.set_ylabel("Mean wall-clock time / exec. (s, ±95% CI)")
    ax.set_title("B. Runtime & 300 s Timeout Overhead")
    ax.legend(frameon=False, fontsize=7.2, loc="upper center", ncol=4, bbox_to_anchor=(0.5, 1.01),
              columnspacing=0.7, handletextpad=0.3)

    # Panel C: Explicit 12 x 9 Model x Arm heatmap (Sonnet C0/1/2 | Haiku C0/1/2 | Gemini C0/1/2)
    ax = axes[2]
    m12x9 = audit_p2["exp2_audit"]["matrix_12x9"]
    mat = np.zeros((len(task_ids), 9), dtype=float)
    to_mat = np.zeros((len(task_ids), 9), dtype=int)
    for r_i, tid in enumerate(task_ids):
        col = 0
        for m in models:
            for a in arms:
                cell = m12x9[tid][m][a]
                mat[r_i, col] = cell["mean_accuracy"]
                to_mat[r_i, col] = cell["n_timeouts"]
                col += 1
    im = ax.imshow(mat, aspect="auto", cmap="YlGnBu", vmin=0.0, vmax=1.0)
    ax.set_xticks(range(9))
    ax.set_xticklabels(["C0", "C1", "C2"] * 3, fontsize=7.0)
    ax.set_yticks(range(len(task_ids)))
    ax.set_yticklabels(task_ids, fontsize=7.5)
    for sep in (2.5, 5.5):
        ax.axvline(sep, color="white", linewidth=1.8)
    for r_i in range(len(task_ids)):
        for c_i in range(9):
            v = mat[r_i, c_i]
            t_cnt = to_mat[r_i, c_i]
            txt = f"{v:.1f}" if t_cnt == 0 else f"{v:.1f}*"
            ax.text(c_i, r_i, txt, ha="center", va="center",
                    color=("white" if v > 0.60 else "black"), fontsize=6.0)
    # Group headers above columns
    for grp_x, grp_name in [(1.0, "Sonnet 5.5"), (4.0, "Haiku 5.5"), (7.0, "Gemini 4 (*T/O)")]:
        ax.text(grp_x, -0.72, grp_name, ha="center", va="bottom", fontsize=7.2, fontweight="bold")
    ax.set_title("C. 12×9 Model × Arm Accuracy (*=timeout)", pad=24)
    fig.colorbar(im, ax=ax, shrink=0.84, label="Mean score")

    fig.savefig(OUT_DIR / "fig5_exp2_challenge.png", dpi=220)
    fig.savefig(OUT_DIR / "fig5_exp2_challenge.pdf")
    plt.close(fig)


def main() -> None:
    pub_wf = json.loads((RES_DIR / "public_nwb_workflow.json").read_text(encoding="utf-8"))
    cal = json.loads((CAL_DIR / "vflip_gi_calibration_raw.json").read_text(encoding="utf-8"))
    we_sum = json.loads((RES_DIR / "worked_examples_summary.json").read_text(encoding="utf-8"))
    exp1_res = json.loads((RES_DIR / "agentic_benchmark_results.json").read_text(encoding="utf-8"))
    exp1_ana = json.loads((RES_DIR / "agentic_benchmark_analysis.json").read_text(encoding="utf-8"))
    exp2_res = json.loads((RES_DIR / "challenge_benchmark_results.json").read_text(encoding="utf-8"))
    exp2_ana = json.loads((RES_DIR / "challenge_benchmark_analysis.json").read_text(encoding="utf-8"))
    exp2_diag = json.loads((RES_DIR / "exploratory_exp2_diagnostics.json").read_text(encoding="utf-8"))
    audit_p2 = json.loads((RES_DIR / "benchmark_methodological_audit_p2.json").read_text(encoding="utf-8"))

    build_fig1(pub_wf)
    build_fig2(cal)
    build_fig3(we_sum)
    build_fig4(exp1_res, exp1_ana, audit_p2)
    build_fig5(exp2_res, exp2_ana, exp2_diag, audit_p2)
    print(f"Built all 5 p2.0 figures in {OUT_DIR}")


if __name__ == "__main__":
    main()
