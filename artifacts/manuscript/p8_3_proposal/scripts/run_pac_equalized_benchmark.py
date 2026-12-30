#!/usr/bin/env python3
"""M2: Equalized PAC comparator benchmark on exact jnwb==0.3.6.

Fixes all M2 criticisms from peer-reviewer-major (D2) and blind-peer-reviewer (D2):
  1. Equalized extraction: BOTH Tort MI and GLM-CFC use jnwb.spectral._pac._extract_phase_and_amp
     at full 2,000 samples/trial (ZERO stride-4 decimation).
  2. Vectorized Gamma log-link IRLS for BOTH 1-harmonic (matched to cosine envelope) and
     2-harmonic (general Kramer & Eden 2013) GLM-CFC, verified < 1e-8 vs statsmodels.GLM on 5 trials.
  3. Explicit fit-failure accounting (NEVER silently swallows exceptions to 0.0).
  4. Restores ALL 11 comparators (incl. all size-matched Mann-Whitney comparators).
  5. Identical band power definition (nperseg=1024, trapezoid matching jnwb.stratify_trials_by_power).
  6. Fresh seeds calibrated at chi=0.50 (R=200), verified on held-out chi=0.50 (R=200) PLUS
     chi=0.30 (R=100), zero-coupling chi=1.00 (R=100), and independent a_fp/a_fa chi=0.50 (R=100).
  7. Power curves (R=100 fresh seeds/regime) using unambiguous Delta(1 - chi) intensity notation,
     exact McNemar p, Holm-Bonferroni p_Holm (within-regime and across 24 contrasts),
     10k paired-seed bootstrap 95% CI, and 2k 2-stage cal+power bootstrap 95% CI.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
from scipy import stats
import statsmodels.api as sm

REPO = Path(__file__).resolve().parents[4]
V036_SRC = Path("/home/hamm/.cache/claude-tmp/jnwb_v036_src")
if V036_SRC.is_dir():
    sys.path.insert(0, str(V036_SRC))
import jnwb  # noqa: E402
from jnwb.spectral._pac import _extract_phase_and_amp, modulation_index  # noqa: E402

OUT_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/pac_equalized_benchmark_v036.json"

FS = 1000.0
TRIAL_LEN = 2000
N_TRIALS = 40
P_BAND = (4.0, 10.0)
A_BAND = (45.0, 85.0)
SIGMA_NOISE = 0.65
FILTER_ORDER = 4
PHASE_GRID = np.linspace(-np.pi, np.pi, 64, endpoint=False)
XG_1H = np.column_stack([np.cos(PHASE_GRID), np.sin(PHASE_GRID)])
XG_2H = np.column_stack([np.cos(PHASE_GRID), np.sin(PHASE_GRID), np.cos(2.0 * PHASE_GRID), np.sin(2.0 * PHASE_GRID)])

METHODS = [
    "unm_raw_mi_mw",
    "cheb05_mw",
    "cheb05_wilc",
    "euc050_mw",
    "euc050_wilc",
    "euc025_mw",
    "euc025_wilc",
    "ols_logmi",
    "glm_cfc_1h_unadj_mw",
    "glm_cfc_1h_ols_log",
    "glm_cfc_2h_ols_log",
]

KEY_PAIRS = [
    ("ols_logmi", "euc050_mw"),
    ("ols_logmi", "euc025_mw"),
    ("ols_logmi", "euc025_wilc"),
    ("ols_logmi", "glm_cfc_1h_ols_log"),
    ("ols_logmi", "glm_cfc_2h_ols_log"),
    ("euc050_mw", "glm_cfc_1h_ols_log"),
]


def _cp_ci(k: int, n: int, alpha: float = 0.05) -> list[float]:
    lo = 0.0 if k == 0 else float(stats.beta.ppf(alpha / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(stats.beta.ppf(1 - alpha / 2, k + 1, n - k))
    return [lo, hi]


def _holm_adjust(pvals: list[float]) -> list[float]:
    m = len(pvals)
    order = np.argsort(pvals)
    adj = np.empty(m, dtype=np.float64)
    running = 0.0
    for rank, idx in enumerate(order):
        val = min(1.0, (m - rank) * float(pvals[idx]))
        running = max(running, val)
        adj[idx] = running
    return [float(x) for x in adj]


def _gamma_log_irls(X: np.ndarray, y: np.ndarray, maxiter: int = 40, tol: float = 1e-10) -> tuple[np.ndarray, bool]:
    """Exact IRLS for Gamma(link='log') GLM; working weights are identically 1."""
    mu_mean = float(np.mean(y))
    if not np.isfinite(mu_mean) or mu_mean <= 0.0:
        return np.full(X.shape[1], np.nan), False
    beta = np.zeros(X.shape[1], dtype=np.float64)
    beta[0] = np.log(mu_mean)
    XtX = X.T @ X
    try:
        XtX_inv = np.linalg.inv(XtX)
    except np.linalg.LinAlgError:
        return np.full(X.shape[1], np.nan), False
    for _ in range(maxiter):
        eta = np.clip(X @ beta, -30.0, 30.0)
        mu = np.exp(eta)
        z = eta + (y - mu) / np.maximum(mu, 1e-30)
        beta_new = XtX_inv @ (X.T @ z)
        if not np.all(np.isfinite(beta_new)):
            return np.full(X.shape[1], np.nan), False
        if float(np.max(np.abs(beta_new - beta))) < tol:
            return beta_new, True
        beta = beta_new
    return beta, bool(np.all(np.isfinite(beta)))


def _verify_irls_vs_statsmodels() -> float:
    rng = np.random.default_rng(12345)
    max_diff = 0.0
    for _ in range(5):
        t = np.arange(TRIAL_LEN) / FS
        phi = 2.0 * np.pi * 7.0 * t + np.cumsum(0.04 * rng.normal(size=TRIAL_LEN))
        tr = 0.5 * ((1.0 - 0.5) * np.cos(phi) + 1.5) * np.sin(2.0 * np.pi * 65.0 * t) + 0.5 * np.sin(phi) + rng.normal(0.0, 0.65, size=TRIAL_LEN)
        p_ext, a_ext = _extract_phase_and_amp(tr, tr, FS, P_BAND, A_BAND, FILTER_ORDER, 0)
        y = np.maximum(a_ext, 1e-8)
        X2 = np.column_stack([np.ones_like(p_ext), np.cos(p_ext), np.sin(p_ext), np.cos(2.0 * p_ext), np.sin(2.0 * p_ext)])
        b_irls, ok = _gamma_log_irls(X2, y, maxiter=60, tol=1e-12)
        assert ok
        b_sm = sm.GLM(y, X2, family=sm.families.Gamma(link=sm.families.links.Log())).fit(maxiter=60, tol=1e-12).params
        max_diff = max(max_diff, float(np.max(np.abs(b_irls - b_sm))))
    assert max_diff < 1e-8, f"IRLS vs statsmodels diff={max_diff}"
    return max_diff


def _synth_pac(rng: np.random.Generator, chi: float, a_fp: float, a_fa: float) -> np.ndarray:
    t = np.arange(TRIAL_LEN) / FS
    phi = 2.0 * np.pi * 7.0 * t + np.cumsum(0.04 * rng.normal(size=TRIAL_LEN))
    env = a_fa * ((1.0 - chi) * np.cos(phi) + 1.0 + chi) / 2.0
    return env * np.sin(2.0 * np.pi * 65.0 * t) + a_fp * np.sin(phi) + rng.normal(0.0, SIGMA_NOISE, size=TRIAL_LEN)


def _band_log10_power_trapz(trials: np.ndarray, f_lo: float, f_hi: float) -> np.ndarray:
    """Matches jnwb.stratify_trials_by_power (nperseg=1024, trapezoidal integration)."""
    freqs_p, pxx = jnwb.compute_psd(trials, fs=FS, nperseg=min(1024, trials.shape[-1]), axis=-1)
    mask = (freqs_p >= f_lo) & (freqs_p <= f_hi)
    bp = np.trapezoid(pxx[:, mask], freqs_p[mask], axis=1)
    return np.log10(np.maximum(bp, 1e-30))


def _ols_cond_p(y_vec: np.ndarray, cond_vec: np.ndarray, lp_th: np.ndarray, lp_ga: np.ndarray) -> float:
    mask = np.isfinite(y_vec)
    yv, cv, lpt, lpg = y_vec[mask], cond_vec[mask], lp_th[mask], lp_ga[mask]
    X = np.column_stack([np.ones(yv.size), cv, lpt, lpg])
    df_ols = yv.size - X.shape[1]
    if df_ols <= 2:
        return 1.0
    xtx_inv = np.linalg.inv(X.T @ X)
    beta = xtx_inv @ (X.T @ yv)
    resid = yv - X @ beta
    s2 = float(resid @ resid) / df_ols
    se_cond = float(np.sqrt(max(s2 * xtx_inv[1, 1], 1e-30)))
    t_stat = float(beta[1]) / max(se_cond, 1e-30)
    return float(2.0 * stats.t.sf(abs(t_stat), df=df_ols))


def _roc_auc(null_p: list[float], alt_p: list[float]) -> float:
    s0 = -np.asarray(null_p, dtype=float)
    s1 = -np.asarray(alt_p, dtype=float)
    u = float(stats.mannwhitneyu(s1, s0, alternative="two-sided").statistic)
    return u / (s0.size * s1.size)


def _eval_one_seed(
    seed: int, chi1: float, chi2: float, independent_amps: bool, fail_log: dict[str, int]
) -> dict[str, float]:
    r = np.random.default_rng(seed)
    a1_fa = r.lognormal(mean=np.log(0.45), sigma=0.45, size=N_TRIALS)
    a2_fa = r.lognormal(mean=np.log(1.05), sigma=0.45, size=N_TRIALS)
    if independent_amps:
        a1_fp = r.lognormal(mean=np.log(0.45), sigma=0.45, size=N_TRIALS)
        a2_fp = r.lognormal(mean=np.log(1.05), sigma=0.45, size=N_TRIALS)
    else:
        a1_fp, a2_fp = a1_fa, a2_fa

    c1 = np.stack([_synth_pac(r, chi1, float(a1_fp[i]), float(a1_fa[i])) for i in range(N_TRIALS)])
    c2 = np.stack([_synth_pac(r, chi2, float(a2_fp[i]), float(a2_fa[i])) for i in range(N_TRIALS)])

    mi = np.empty(2 * N_TRIALS, dtype=np.float64)
    rg1 = np.full(2 * N_TRIALS, np.nan, dtype=np.float64)
    rg2 = np.full(2 * N_TRIALS, np.nan, dtype=np.float64)
    all_tr = np.vstack([c1, c2])
    for i in range(2 * N_TRIALS):
        tr = all_tr[i]
        phi, amp = _extract_phase_and_amp(tr, tr, FS, P_BAND, A_BAND, FILTER_ORDER, 0)
        mi[i] = float(modulation_index(phi, amp, n_bins=18)["mi"])
        y = np.maximum(amp, 1e-8)
        cp, sp = np.cos(phi), np.sin(phi)
        X1 = np.column_stack([np.ones_like(phi), cp, sp])
        X2 = np.column_stack([np.ones_like(phi), cp, sp, np.cos(2.0 * phi), np.sin(2.0 * phi)])
        b1, ok1 = _gamma_log_irls(X1, y)
        b2, ok2 = _gamma_log_irls(X2, y)
        fail_log["glm_1h_total"] += 1
        fail_log["glm_2h_total"] += 1
        if ok1 and np.all(np.isfinite(b1)):
            rg1[i] = float(np.max(np.abs(np.exp(np.clip(XG_1H @ b1[1:], -10.0, 10.0)) - 1.0)))
        else:
            fail_log["glm_1h_failed"] += 1
        if ok2 and np.all(np.isfinite(b2)):
            rg2[i] = float(np.max(np.abs(np.exp(np.clip(XG_2H @ b2[1:], -10.0, 10.0)) - 1.0)))
        else:
            fail_log["glm_2h_failed"] += 1

    mi1, mi2 = mi[:N_TRIALS], mi[N_TRIALS:]
    g1_a, g1_b = rg1[:N_TRIALS], rg1[N_TRIALS:]
    g1_a = g1_a[np.isfinite(g1_a)]
    g1_b = g1_b[np.isfinite(g1_b)]

    lp_th = np.concatenate([_band_log10_power_trapz(c1, *P_BAND), _band_log10_power_trapz(c2, *P_BAND)])
    lp_ga = np.concatenate([_band_log10_power_trapz(c1, *A_BAND), _band_log10_power_trapz(c2, *A_BAND)])
    cond = np.concatenate([np.zeros(N_TRIALS), np.ones(N_TRIALS)])

    out: dict[str, float] = {
        "unm_raw_mi_mw": float(stats.mannwhitneyu(mi1, mi2, alternative="two-sided").pvalue),
        "ols_logmi": _ols_cond_p(np.log(np.maximum(mi, 1e-12)), cond, lp_th, lp_ga),
        "glm_cfc_1h_unadj_mw": float(stats.mannwhitneyu(g1_a, g1_b, alternative="two-sided").pvalue) if (g1_a.size >= 5 and g1_b.size >= 5) else 1.0,
        "glm_cfc_1h_ols_log": _ols_cond_p(np.where(np.isfinite(rg1), np.log(np.maximum(rg1, 1e-12)), np.nan), cond, lp_th, lp_ga),
        "glm_cfc_2h_ols_log": _ols_cond_p(np.where(np.isfinite(rg2), np.log(np.maximum(rg2, 1e-12)), np.nan), cond, lp_th, lp_ga),
    }

    for tag, metric, cal in [("cheb05", "chebyshev", 0.50), ("euc050", "euclidean", 0.50), ("euc025", "euclidean", 0.25)]:
        st = jnwb.stratify_trials_by_power(c1, c2, fs=FS, bands_hz={"theta": P_BAND, "gamma": A_BAND}, max_z_distance=cal, metric=metric)
        ia, ib = st["indices_a"], st["indices_b"]
        if len(ia) >= 5:
            out[f"{tag}_mw"] = float(stats.mannwhitneyu(mi1[ia], mi2[ib], alternative="two-sided").pvalue)
            out[f"{tag}_wilc"] = float(stats.wilcoxon(mi1[ia], mi2[ib]).pvalue)
        else:
            out[f"{tag}_mw"] = 1.0
            out[f"{tag}_wilc"] = 1.0
    return out


def _paired_contrast(
    alt_a: np.ndarray, alt_b: np.ndarray, cal_a: np.ndarray, cal_b: np.ndarray, pca: float, pcb: float, seed_off: int
) -> dict:
    da = (alt_a <= pca).astype(np.int64)
    db = (alt_b <= pcb).astype(np.int64)
    n11 = int(np.sum((da == 1) & (db == 1)))
    n10 = int(np.sum((da == 1) & (db == 0)))
    n01 = int(np.sum((da == 0) & (db == 1)))
    n00 = int(np.sum((da == 0) & (db == 0)))
    n_disc = n10 + n01
    mcnemar_p = 1.0 if n_disc == 0 else float(stats.binomtest(min(n10, n01), n_disc, 0.5).pvalue)
    diff = da - db
    delta = float(np.mean(diff))
    rng_p = np.random.default_rng(20261230 + seed_off)
    boot_d = np.mean(diff[rng_p.integers(0, alt_a.size, size=(10000, alt_a.size))], axis=1)
    paired_ci = [float(np.percentile(boot_d, 2.5)), float(np.percentile(boot_d, 97.5))]
    rng_2 = np.random.default_rng(20261231 + seed_off)
    b2 = np.empty(2000, dtype=np.float64)
    for b in range(2000):
        ic = rng_2.integers(0, cal_a.size, size=cal_a.size)
        ip = rng_2.integers(0, alt_a.size, size=alt_a.size)
        pa = float(np.quantile(cal_a[ic], 0.05))
        pb = float(np.quantile(cal_b[ic], 0.05))
        b2[b] = float(np.mean((alt_a[ip] <= pa).astype(np.float64) - (alt_b[ip] <= pb).astype(np.float64)))
    return {
        "delta": delta,
        "n_11": n11, "n_10": n10, "n_01": n01, "n_00": n00,
        "mcnemar_exact_p": mcnemar_p,
        "paired_boot_ci95": paired_ci,
        "two_stage_cal_boot_ci95": [float(np.percentile(b2, 2.5)), float(np.percentile(b2, 97.5))],
    }


def _run_stream(seed_base: int, n_rep: int, chi1: float, chi2: float, indep: bool, fail_log: dict[str, int]) -> dict[str, list[float]]:
    out = {m: [] for m in METHODS}
    for s in range(n_rep):
        res = _eval_one_seed(seed_base + s, chi1, chi2, indep, fail_log)
        for m in METHODS:
            out[m].append(res[m])
    return out


def main() -> int:
    assert jnwb.__version__ == "0.3.6", jnwb.__version__
    t0 = time.time()
    irls_sm_diff = _verify_irls_vs_statsmodels()
    print(f"IRLS vs statsmodels max |diff| = {irls_sm_diff:.2e}", flush=True)

    fail_log = {"glm_1h_total": 0, "glm_1h_failed": 0, "glm_2h_total": 0, "glm_2h_failed": 0}
    print("1/3 Calibration null chi=0.50 (R=200, 400000..400199)...", flush=True)
    cal_p = _run_stream(400000, 200, 0.50, 0.50, False, fail_log)
    p_crit = {m: float(np.quantile(cal_p[m], 0.05)) for m in METHODS}

    print("2/3 Null verification streams...", flush=True)
    null_streams = {
        "heldout_chi050": (430000, 200, 0.50, False),
        "cross_chi030": (410000, 100, 0.30, False),
        "zero_coupling_chi100": (420000, 100, 1.00, False),
        "indep_amps_chi050": (440000, 100, 0.50, True),
    }
    null_summary = {"p_crit_chi050": p_crit, "streams": {}}
    ho_p_050 = None
    for sname, (sb, nr, ch, ind) in null_streams.items():
        ps = _run_stream(sb, nr, ch, ch, ind, fail_log)
        if sname == "heldout_chi050":
            ho_p_050 = ps
        ss = {}
        for m in METHODS:
            arr = np.asarray(ps[m])
            kn = int(np.sum(arr < 0.05))
            kc = int(np.sum(arr <= p_crit[m]))
            ss[m] = {
                "n": nr,
                "nominal_fpr": {"rate": kn / nr, "ci95": _cp_ci(kn, nr)},
                "cal_chi050_fpr": {"rate": kc / nr, "ci95": _cp_ci(kc, nr)},
            }
        null_summary["streams"][sname] = ss
        print(
            f"  {sname:22s}: OLS nom={ss['ols_logmi']['nominal_fpr']['rate']:.2f}/cal={ss['ols_logmi']['cal_chi050_fpr']['rate']:.2f} | "
            f"Euc50MW={ss['euc050_mw']['nominal_fpr']['rate']:.2f}/{ss['euc050_mw']['cal_chi050_fpr']['rate']:.2f} | "
            f"GLM1h={ss['glm_cfc_1h_ols_log']['nominal_fpr']['rate']:.2f}/{ss['glm_cfc_1h_ols_log']['cal_chi050_fpr']['rate']:.2f}",
            flush=True,
        )

    assert ho_p_050 is not None
    print("3/3 Power-curve streams (R=100 per regime, 450000+...)...", flush=True)
    regimes = [
        ("aligned_dInt_+0.05", 0.50, 0.45, 450000),
        ("aligned_dInt_+0.10", 0.50, 0.40, 451000),
        ("aligned_dInt_+0.20", 0.60, 0.40, 452000),
        ("opposing_dInt_-0.10", 0.40, 0.50, 453000),
    ]
    power_rows = []
    all_raw_p = []
    all_refs = []
    for r_idx, (label, c1, c2, sb) in enumerate(regimes):
        alt_p = _run_stream(sb, 100, c1, c2, False, fail_log)
        mrow = {}
        for m in METHODS:
            arr = np.asarray(alt_p[m])
            kn = int(np.sum(arr < 0.05))
            kc = int(np.sum(arr <= p_crit[m]))
            mrow[m] = {
                "nominal_power": {"rate": kn / 100, "ci95": _cp_ci(kn, 100)},
                "size_matched_power": {"rate": kc / 100, "ci95": _cp_ci(kc, 100)},
                "roc_auc_vs_heldout_chi050": _roc_auc(ho_p_050[m], alt_p[m]),
            }
        pcs = {}
        raw_ps_reg = []
        keys_reg = []
        for p_idx, (ma, mb) in enumerate(KEY_PAIRS):
            key = f"{ma}__vs__{mb}"
            pc = _paired_contrast(
                np.asarray(alt_p[ma]), np.asarray(alt_p[mb]),
                np.asarray(cal_p[ma]), np.asarray(cal_p[mb]),
                p_crit[ma], p_crit[mb], r_idx * 10 + p_idx,
            )
            pcs[key] = pc
            raw_ps_reg.append(pc["mcnemar_exact_p"])
            keys_reg.append(key)
            all_raw_p.append(pc["mcnemar_exact_p"])
            all_refs.append((r_idx, key))
        holm_reg = _holm_adjust(raw_ps_reg)
        for k, hp in zip(keys_reg, holm_reg):
            pcs[k]["mcnemar_p_holm_within_regime"] = hp
        power_rows.append({"regime": label, "chi_1": c1, "chi_2": c2, "delta_intensity": round((1 - c2) - (1 - c1), 2), "n_seeds": 100, "methods": mrow, "paired_contrasts": pcs})
        print(
            f"  {label:20s}: OLS={mrow['ols_logmi']['size_matched_power']['rate']:.2f} "
            f"Euc50MW={mrow['euc050_mw']['size_matched_power']['rate']:.2f} "
            f"Euc25MW={mrow['euc025_mw']['size_matched_power']['rate']:.2f} "
            f"Euc25W={mrow['euc025_wilc']['size_matched_power']['rate']:.2f} "
            f"GLM1h={mrow['glm_cfc_1h_ols_log']['size_matched_power']['rate']:.2f} "
            f"GLM2h={mrow['glm_cfc_2h_ols_log']['size_matched_power']['rate']:.2f}",
            flush=True,
        )

    holm_all = _holm_adjust(all_raw_p)
    for (r_idx, key), hp in zip(all_refs, holm_all):
        power_rows[r_idx]["paired_contrasts"][key]["mcnemar_p_holm_all24"] = hp

    payload = {
        "schema": "jnwb.p8_4.pac_equalized_benchmark.v1",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "jnwb_version": jnwb.__version__,
        "irls_vs_statsmodels_max_abs_diff": irls_sm_diff,
        "elapsed_s": round(time.time() - t0, 2),
        "design": {
            "extraction": "shared jnwb.spectral._pac._extract_phase_and_amp (order=4, edge_trim=0, full 2000 samples/trial, NO decimation)",
            "band_power": "jnwb.compute_psd(nperseg=1024) + trapezoid integration matching stratify_trials_by_power",
            "glm_cfc_bases": "1-harmonic (1, cos phi, sin phi) and 2-harmonic (1, cos phi, sin phi, cos 2phi, sin 2phi)",
            "calibration_null": "chi=0.50, R=200, seeds 400000..400199",
            "power_regimes": "R=100 fresh seeds/regime, 450000..453099",
        },
        "glm_fit_accounting": fail_log,
        "null_summary": null_summary,
        "power_curve": power_rows,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"GLM fits: {fail_log}")
    print(f"Wrote {OUT_JSON} in {payload['elapsed_s']} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
