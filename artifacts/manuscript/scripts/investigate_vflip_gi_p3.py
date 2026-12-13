"""Priority 1: Mathematical derivation verification and 5-lineage vFLIP comparison (p3.0).

Strictly disjoint SeedSequence streams:
- Stream A (n_cal = 500): calibrate alpha=0.05 thresholds for prototype GI-OLS-Detrend and
  GI-Robust-DualBand on SNR=0 AR(1) nulls (32 x 100 um, fs=1000 Hz, n_samples=5000).
- Stream B (n_eval = 500 nulls/adversarial; n_planted = 200 per SNR x gain_mode): held-out
  evaluation across all 5 estimators: vFLIP, vFLIP2, vFLIP-GI, GI-OLS-Detrend, GI-Robust-DualBand.

Does not modify any released jnwb estimator or frozen benchmark file.
"""
from __future__ import annotations

import os

for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_var] = "1"

import concurrent.futures as futures  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import pathlib  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from typing import Any, Optional, Tuple  # noqa: E402

import numpy as np  # noqa: E402
from scipy import stats  # noqa: E402

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import jnwb  # noqa: E402
from jnwb.laminar import vflip, vflip2, vflip2_from_lfp, vflip_gi, vflip_gi_from_lfp  # noqa: E402
from jnwb.laminar._vflip2 import _psd_hanning  # noqa: E402
from jnwb.laminar._vflip_gi import gain_invariant_psd  # noqa: E402
from jnwb.testing import synth_vflip2_crossover  # noqa: E402

OUT_JSON = REPO_ROOT / "artifacts" / "manuscript" / "results" / "vflip_gi_investigation_p3.json"

FS = 1000.0
N_CONTACTS = 32
N_SAMPLES = 5000
SPACING_UM = 100.0
SNRS = (1.0, 2.0, 4.0, 8.0)
MAX_WORKERS = 8


def _cp_ci(k: int, n: int) -> list[float]:
    lo, hi = jnwb.clopper_pearson(int(k), int(n))
    return [float(lo), float(hi)]


def _irls_huber_loglog(x: np.ndarray, y: np.ndarray, k_huber: float = 1.345, n_iter: int = 12) -> Tuple[float, float]:
    """Robust Huber IRLS fit y ~ intercept + slope * x."""
    X = np.column_stack([np.ones_like(x), x])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    for _ in range(n_iter):
        resid = y - X @ beta
        mad = float(np.median(np.abs(resid - np.median(resid))))
        scale = max(mad / 0.6745, 1e-6)
        u = np.abs(resid) / scale
        w = np.where(u <= k_huber, 1.0, k_huber / np.maximum(u, 1e-12))
        Xw = X * w[:, None]
        yw = y * w
        beta, *_ = np.linalg.lstsq(Xw, yw, rcond=None)
    return float(beta[0]), float(beta[1])


def _gi_ols_detrend_psd(psd: np.ndarray, freqs: np.ndarray, norm_band: Tuple[float, float] = (5.0, 149.0)) -> np.ndarray:
    """Project out span{1, log(f)} per contact in log-PSD space on norm_band, then exponentiate."""
    mask = (freqs >= norm_band[0]) & (freqs <= norm_band[1])
    logf = np.log(freqs)
    X_band = np.column_stack([np.ones(int(np.sum(mask))), logf[mask]])
    X_full = np.column_stack([np.ones_like(logf), logf])
    log_psd = np.log(np.maximum(psd, 1e-30))
    out = np.empty_like(psd, dtype=float)
    for i in range(psd.shape[0]):
        coef, *_ = np.linalg.lstsq(X_band, log_psd[i, mask], rcond=None)
        resid = log_psd[i] - X_full @ coef
        out[i] = np.exp(np.clip(resid, -50.0, 50.0))
    return out


def _gi_robust_dualband(
    psd: np.ndarray,
    freqs: np.ndarray,
    stat_cut: float,
    norm_band: Tuple[float, float] = (5.0, 149.0),
) -> dict[str, Any]:
    """Prototype: Huber log-log aperiodic subtraction + opposing-gradient Spearman statistic."""
    mask = (freqs >= norm_band[0]) & (freqs <= norm_band[1])
    logf = np.log(freqs)
    logf_band = logf[mask]
    log_psd = np.log(np.maximum(psd, 1e-30))
    excess = np.empty_like(log_psd, dtype=float)
    for i in range(psd.shape[0]):
        a0, a1 = _irls_huber_loglog(logf_band, log_psd[i, mask])
        excess[i] = log_psd[i] - (a0 + a1 * logf)

    low_mask = (freqs >= 8.0) & (freqs <= 30.0)
    high_mask = (freqs >= 50.0) & (freqs <= 150.0)
    low_prof = np.mean(excess[:, low_mask], axis=1)
    high_prof = np.mean(excess[:, high_mask], axis=1)

    ch = np.arange(psd.shape[0], dtype=float)
    rho_l, p_l = stats.spearmanr(ch, low_prof)
    rho_h, p_h = stats.spearmanr(ch, high_prof)
    if not (np.isfinite(rho_l) and np.isfinite(rho_h)):
        return {"accepted": False, "stat": 0.0, "cross": None, "orient": None}

    opposing = (rho_l * rho_h) < 0.0 and (p_l < 0.05) and (p_h < 0.05)
    stat_val = float(abs(rho_l * rho_h)) if opposing else 0.0
    orient = "upright" if (rho_l > 0.0 and rho_h < 0.0) else ("inverted" if (rho_l < 0.0 and rho_h > 0.0) else None)

    # Zero crossing of standardized excess profiles
    l_sd = float(np.std(low_prof))
    h_sd = float(np.std(high_prof))
    cross = None
    if l_sd > 1e-12 and h_sd > 1e-12:
        lz = (low_prof - np.mean(low_prof)) / l_sd
        hz = (high_prof - np.mean(high_prof)) / h_sd
        diff = lz - hz  # upright: negative -> positive; inverted: positive -> negative
        crossings = []
        for idx in range(len(diff) - 1):
            if diff[idx] == 0.0:
                crossings.append(float(idx))
            elif diff[idx] * diff[idx + 1] < 0.0:
                frac = abs(diff[idx]) / (abs(diff[idx]) + abs(diff[idx + 1]))
                crossings.append(float(idx + frac))
        if crossings:
            # Pick crossing closest to center if multiple
            mid = (psd.shape[0] - 1) / 2.0
            cross = float(min(crossings, key=lambda c: abs(c - mid)))

    accepted = bool(opposing and (stat_val > stat_cut) and (cross is not None))
    return {"accepted": accepted, "stat": stat_val, "cross": cross, "orient": orient}


def verify_analytical_identities() -> dict[str, Any]:
    """Verify exact multiplicative invariance, compositional leakage matrix, and 1/f pivot."""
    rng = np.random.default_rng(12345)
    freqs = np.arange(1.0, 151.0)
    norm_mask = (freqs >= 5.0) & (freqs <= 149.0)
    n_norm = int(np.sum(norm_mask))

    # 1. Multiplicative gain invariance check (< 1e-12)
    base_psd = (1.0 / freqs[None, :]) * rng.uniform(0.5, 2.0, size=(N_CONTACTS, freqs.size))
    gains = np.exp(rng.uniform(-2.0, 2.0, size=N_CONTACTS))
    gained_psd = (gains ** 2)[:, None] * base_psd

    gi_base = gain_invariant_psd(base_psd, freqs)
    gi_gain = gain_invariant_psd(gained_psd, freqs)
    gi_max_rel_err = float(np.max(np.abs(gi_gain - gi_base) / np.maximum(gi_base, 1e-30)))

    ols_base = _gi_ols_detrend_psd(base_psd, freqs)
    ols_gain = _gi_ols_detrend_psd(gained_psd, freqs)
    ols_max_rel_err = float(np.max(np.abs(ols_gain - ols_base) / np.maximum(ols_base, 1e-30)))

    rob_base = _gi_robust_dualband(base_psd, freqs, stat_cut=0.0)
    rob_gain = _gi_robust_dualband(gained_psd, freqs, stat_cut=0.0)
    rob_stat_diff = float(abs(rob_gain["stat"] - rob_base["stat"]))

    # 2. Exact compositional leakage matrix: log P_i(f) = 2 log g_i + a(f) + u_i 1_{B_L} + v_i 1_{B_H}
    b_l = (freqs >= 10.0) & (freqs <= 30.0)
    b_h = (freqs >= 60.0) & (freqs <= 90.0)
    b_0 = norm_mask & (~b_l) & (~b_h)
    pi_l = float(np.sum(b_l & norm_mask) / n_norm)
    pi_h = float(np.sum(b_h & norm_mask) / n_norm)
    a_f = -np.log(freqs)
    u_i = np.linspace(-0.5, 1.2, N_CONTACTS)
    v_i = np.linspace(0.8, -0.4, N_CONTACTS)
    log_p = 2.0 * np.log(gains)[:, None] + a_f[None, :] + u_i[:, None] * b_l[None, :] + v_i[:, None] * b_h[None, :]
    log_p_a0 = a_f[None, :]
    gi_p = np.log(gain_invariant_psd(np.exp(log_p), freqs))
    gi_a0 = np.log(gain_invariant_psd(np.exp(log_p_a0), freqs))
    delta_gi = gi_p - gi_a0  # isolate band-perturbation effect

    err_bl = float(np.max(np.abs(delta_gi[:, b_l] - ((1.0 - pi_l) * u_i - pi_h * v_i)[:, None])))
    err_bh = float(np.max(np.abs(delta_gi[:, b_h] - (-pi_l * u_i + (1.0 - pi_h) * v_i)[:, None])))
    err_b0 = float(np.max(np.abs(delta_gi[:, b_0] - (-pi_l * u_i - pi_h * v_i)[:, None])))
    zero_sum_err = float(np.max(np.abs(np.sum(gi_p[:, norm_mask], axis=1))))

    # 3. Exact 1/f^{beta_i} pivot frequency f_* = exp(mean(log f on F_norm))
    f_star = float(np.exp(np.mean(np.log(freqs[norm_mask]))))
    betas = np.linspace(0.5, 2.0, N_CONTACTS)
    psd_1f = freqs[None, :] ** (-betas[:, None])
    log_gi_1f = np.log(gain_invariant_psd(psd_1f, freqs))
    expected_1f = -betas[:, None] * (np.log(freqs)[None, :] - math.log(f_star))
    err_1f_pivot = float(np.max(np.abs(log_gi_1f - expected_1f)))

    return {
        "gain_invariance": {
            "vflip_gi_max_rel_err": gi_max_rel_err,
            "gi_ols_max_rel_err": ols_max_rel_err,
            "gi_robust_stat_diff": rob_stat_diff,
        },
        "compositional_leakage": {
            "n_norm_bins": n_norm,
            "pi_L": pi_l,
            "pi_H": pi_h,
            "max_err_B_L": err_bl,
            "max_err_B_H": err_bh,
            "max_err_B_0": err_b0,
            "max_zero_sum_err": zero_sum_err,
        },
        "aperiodic_1f_pivot": {
            "f_star_hz": f_star,
            "max_err_exact_formula": err_1f_pivot,
        },
    }


def _lfp_to_psd(lfp: np.ndarray) -> np.ndarray:
    """Compute Hanning PSD matching vflip2_from_lfp / vflip_gi_from_lfp."""
    per_trial = int(FS)
    n_trials = lfp.shape[1] // per_trial
    trials = lfp[:, : n_trials * per_trial].reshape(lfp.shape[0], n_trials, per_trial).transpose(0, 2, 1)
    return _psd_hanning(trials, FS)


def _run_all_five(lfp: Optional[np.ndarray], psd: Optional[np.ndarray], freqs: np.ndarray, ols_cut: float, rob_cut: float) -> dict[str, Any]:
    if psd is None:
        assert lfp is not None
        psd = _lfp_to_psd(lfp)
        freqs = np.arange(1, psd.shape[1] + 1, dtype=float)

    # 1. vFLIP (takes PSD and freqs_hz directly)
    res: dict[str, Any] = {}
    r1 = vflip(psd, freqs, contact_spacing_um=SPACING_UM)
    res["vflip"] = {
        "accepted": bool(r1.accepted),
        "cross": float(r1.crossover_contact) if r1.crossover_contact is not None else None,
        "orient": "upright" if r1.orientation == "superficial_to_deep" else ("inverted" if r1.orientation == "deep_to_superficial" else None),
    }

    # 2. vFLIP2
    r2 = vflip2(psd, freqs, contact_spacing_um=SPACING_UM)
    res["vflip2"] = {
        "accepted": bool(r2.accepted),
        "cross": float(r2.crossover_channel) if r2.crossover_channel is not None else None,
        "orient": r2.orientation,
        "omega": float(r2.omega) if r2.omega is not None else None,
    }

    # 3. vFLIP-GI (released 0.3.0)
    r3 = vflip_gi(psd, freqs, contact_spacing_um=SPACING_UM)
    res["vflip_gi"] = {
        "accepted": bool(r3.accepted),
        "cross": float(r3.crossover_channel) if r3.crossover_channel is not None else None,
        "orient": r3.orientation,
        "omega": float(r3.omega) if r3.omega is not None else None,
    }

    # 4. GI-OLS-Detrend
    psd_ols = _gi_ols_detrend_psd(psd, freqs)
    r4 = vflip2(psd_ols, freqs, contact_spacing_um=SPACING_UM, omega_cut=ols_cut)
    res["gi_ols_detrend"] = {
        "accepted": bool(r4.accepted),
        "cross": float(r4.crossover_channel) if r4.crossover_channel is not None else None,
        "orient": r4.orientation,
        "omega": float(r4.omega) if r4.omega is not None else None,
    }

    # 5. GI-Robust-DualBand
    r5 = _gi_robust_dualband(psd, freqs, stat_cut=rob_cut)
    res["gi_robust_dualband"] = {
        "accepted": bool(r5["accepted"]),
        "cross": float(r5["cross"]) if r5["cross"] is not None else None,
        "orient": r5["orient"],
        "stat": float(r5["stat"]),
    }
    return res


def _worker_cal_null(seed):
    rng = np.random.default_rng(seed)
    rec = synth_vflip2_crossover(N_CONTACTS, N_SAMPLES, FS, z0=N_CONTACTS // 2, snr=0.0, rng=rng)
    psd = _lfp_to_psd(rec.lfp)
    freqs = np.arange(1, psd.shape[1] + 1, dtype=float)
    psd_ols = _gi_ols_detrend_psd(psd, freqs)
    r4 = vflip2(psd_ols, freqs, contact_spacing_um=SPACING_UM, omega_cut=0.0)
    r5 = _gi_robust_dualband(psd, freqs, stat_cut=0.0)
    return {"ols_omega": r4.omega, "rob_stat": r5["stat"]}


def _worker_null_eval(args):
    seed, kind, ols_cut, rob_cut = args
    rng = np.random.default_rng(seed)
    if kind == "snr0_ar1":
        rec = synth_vflip2_crossover(N_CONTACTS, N_SAMPLES, FS, z0=N_CONTACTS // 2, snr=0.0, rng=rng)
        return _run_all_five(rec.lfp, None, np.empty(0), ols_cut, rob_cut)

    freqs = np.arange(1.0, 151.0)
    base = 1.0 / (freqs ** 1.0)
    noise = rng.chisquare(10.0, size=(N_CONTACTS, freqs.size)) / 10.0
    psd = base[None, :] * noise
    if kind == "broadband_ramp":
        t = np.linspace(-0.5, 0.5, N_CONTACTS)
        gains = np.exp(np.log(4.0) * t)
        psd = (gains ** 2)[:, None] * psd
    elif kind == "gamma_only_ramp":
        ramp = np.linspace(1.0, 4.0, N_CONTACTS)[:, None]
        psd[:, freqs >= 60.0] *= ramp
    elif kind == "beta_only_ramp":
        ramp = np.linspace(1.0, 4.0, N_CONTACTS)[:, None]
        psd[:, (freqs >= 10.0) & (freqs <= 30.0)] *= ramp
    elif kind == "aperiodic_1f_tilt":
        chi = np.linspace(0.5, 2.0, N_CONTACTS)[:, None]
        psd = (freqs[None, :] ** (-chi)) * noise
    elif kind == "impedance_tilt":
        # Frequency-dependent electrode impedance Z_i(f) ~ f^{-alpha_i} -> |Z_i(f)|^2 ~ f^{-2 alpha_i}
        alpha_i = rng.uniform(0.0, 0.5, size=N_CONTACTS)[:, None]
        psd = (freqs[None, :] ** (-2.0 * alpha_i)) * psd
    return _run_all_five(None, psd, freqs, ols_cut, rob_cut)


def _worker_planted_eval(args):
    seed, snr, z0, gain_mode, flip, ols_cut, rob_cut = args
    rng = np.random.default_rng(seed)
    rec = synth_vflip2_crossover(N_CONTACTS, N_SAMPLES, FS, z0=int(z0), snr=snr, rng=rng)
    lfp = rec.lfp
    target_z = float(z0)
    if flip:
        lfp = lfp[::-1].copy()
        target_z = float((N_CONTACTS - 1) - z0)
    if gain_mode == "checker":
        gains = np.where(np.arange(N_CONTACTS) % 2 == 1, 1.5, 1.0)
        lfp = gains[:, None] * lfp
    elif gain_mode == "random":
        gains = np.exp(rng.uniform(-np.log(2.0), np.log(2.0), size=N_CONTACTS))
        lfp = gains[:, None] * lfp
    out = _run_all_five(lfp, None, np.empty(0), ols_cut, rob_cut)
    out["target_z"] = target_z
    out["expected_orient"] = "inverted" if flip else "upright"
    return out


def _summarize_null(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    out = {}
    for est in ("vflip", "vflip2", "vflip_gi", "gi_ols_detrend", "gi_robust_dualband"):
        vals = [r[est]["accepted"] for r in rows if r[est]["accepted"] is not None]
        if not vals:
            out[est] = {"evaluated": False}
            continue
        k = sum(1 for v in vals if v)
        out[est] = {
            "evaluated": True,
            "n_total": len(vals),
            "n_accepted": k,
            "fpr": float(k / len(vals)),
            "ci_95": _cp_ci(k, len(vals)),
        }
    return out


def _summarize_planted(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    out = {}
    for est in ("vflip", "vflip2", "vflip_gi", "gi_ols_detrend", "gi_robust_dualband"):
        acc = [r for r in rows if r[est]["accepted"]]
        hit = [
            r for r in acc
            if r[est]["cross"] is not None and abs(float(r[est]["cross"]) - r["target_z"]) <= 1.0
        ]
        orient_ok = [r for r in acc if r[est]["orient"] == r["expected_orient"]]
        signed = [float(r[est]["cross"]) - r["target_z"] for r in acc if r[est]["cross"] is not None]
        abs_e = [abs(e) for e in signed]
        out[est] = {
            "n_total": n,
            "n_accepted": len(acc),
            "accept_rate": float(len(acc) / n),
            "accept_ci_95": _cp_ci(len(acc), n),
            "n_localized_1c": len(hit),
            "recovery_1c": float(len(hit) / n),
            "recovery_1c_ci_95": _cp_ci(len(hit), n),
            "orient_acc_given_acc": float(len(orient_ok) / len(acc)) if acc else None,
            "signed_median_err_c": float(np.median(signed)) if signed else None,
            "median_abs_err_c": float(np.median(abs_e)) if abs_e else None,
            "p90_abs_err_c": float(np.percentile(abs_e, 90.0)) if abs_e else None,
        }
    return out


def _decompose_bias(rows_seed: list[int]) -> dict[str, Any]:
    """Decompose signed crossover bias on SNR=4 uniform: full search vs fixed window vs vflip2."""
    errs_v2, errs_gi, errs_v2_fixed, errs_gi_fixed = [], [], [], []
    for idx, s in enumerate(rows_seed):
        z0 = 8 + (idx % 16)
        rec = synth_vflip2_crossover(N_CONTACTS, N_SAMPLES, FS, z0=z0, snr=4.0, rng=s)
        psd = _lfp_to_psd(rec.lfp)
        freqs = np.arange(1, psd.shape[1] + 1, dtype=float)
        r2 = vflip2(psd, freqs, contact_spacing_um=SPACING_UM)
        rgi = vflip_gi(psd, freqs, contact_spacing_um=SPACING_UM)
        if r2.crossover_channel is not None:
            errs_v2.append(float(r2.crossover_channel - z0))
        if rgi.crossover_channel is not None:
            errs_gi.append(float(rgi.crossover_channel - z0))
        # Direct band-profile crossing on full probe [0, 31] with known bands 13-23 vs 60-90 Hz
        l_mask = (freqs >= 13.0) & (freqs <= 23.0)
        h_mask = (freqs >= 60.0) & (freqs <= 90.0)
        psd_gi = gain_invariant_psd(psd, freqs)
        for arr, store in ((psd, errs_v2_fixed), (psd_gi, errs_gi_fixed)):
            normed = arr / np.max(arr, axis=0, keepdims=True)
            lp = np.mean(normed[:, l_mask], axis=1)
            hp = np.mean(normed[:, h_mask], axis=1)
            diff = lp - hp
            cross = int(np.argmin(np.abs(diff)))
            store.append(float(cross - z0))
    return {
        "n_probes": len(rows_seed),
        "vflip2_search_signed_median": float(np.median(errs_v2)),
        "vflip2_search_abs_median": float(np.median(np.abs(errs_v2))),
        "vflip_gi_search_signed_median": float(np.median(errs_gi)),
        "vflip_gi_search_abs_median": float(np.median(np.abs(errs_gi))),
        "vflip2_fullprobe_fixedbands_signed_median": float(np.median(errs_v2_fixed)),
        "vflip2_fullprobe_fixedbands_abs_median": float(np.median(np.abs(errs_v2_fixed))),
        "vflip_gi_fullprobe_fixedbands_signed_median": float(np.median(errs_gi_fixed)),
        "vflip_gi_fullprobe_fixedbands_abs_median": float(np.median(np.abs(errs_gi_fixed))),
    }


def main() -> None:
    t0 = time.time()
    identities = verify_analytical_identities()

    root_ss = np.random.SeedSequence(20261213)
    cal_ss, eval_ss = root_ss.spawn(2)

    with futures.ProcessPoolExecutor(max_workers=MAX_WORKERS) as pool:
        # Stream A: calibrate alpha=0.05 thresholds
        cal_seeds = cal_ss.spawn(500)
        cal_res = list(pool.map(_worker_cal_null, cal_seeds))
        ols_omegas = sorted(float(r["ols_omega"]) for r in cal_res if r["ols_omega"] is not None and math.isfinite(r["ols_omega"]))
        all_ols = [-np.inf] * (500 - len(ols_omegas)) + ols_omegas
        ols_cut = round(float(np.percentile(all_ols, 95.0)), 2)
        rob_stats = [float(r["rob_stat"]) for r in cal_res]
        rob_cut = round(float(np.percentile(rob_stats, 95.0)), 4)

        # Stream B: Null & adversarial evaluations (500 each)
        null_kinds = ("snr0_ar1", "broadband_ramp", "gamma_only_ramp", "beta_only_ramp", "aperiodic_1f_tilt", "impedance_tilt")
        null_results = {}
        for kind in null_kinds:
            tasks = [(k, kind, ols_cut, rob_cut) for k in eval_ss.spawn(500)]
            rows = list(pool.map(_worker_null_eval, tasks))
            null_results[kind] = _summarize_null(rows)

        # Stream B: Planted evaluations (200 each)
        planted_results = {}
        z0_range = (8, 23)
        for snr in SNRS:
            for mode in ("uniform", "checker", "random"):
                tasks = [
                    (k, snr, z0_range[0] + (i % 16), mode, False, ols_cut, rob_cut)
                    for i, k in enumerate(eval_ss.spawn(200))
                ]
                rows = list(pool.map(_worker_planted_eval, tasks))
                planted_results[f"snr{int(snr)}_{mode}"] = _summarize_planted(rows)

        inv_tasks = [
            (k, 4.0, z0_range[0] + (i % 16), "uniform", True, ols_cut, rob_cut)
            for i, k in enumerate(eval_ss.spawn(200))
        ]
        planted_results["snr4_inverted_uniform"] = _summarize_planted(list(pool.map(_worker_planted_eval, inv_tasks)))

    bias_decomp = _decompose_bias(list(range(1000, 1200)))

    out = {
        "analytical_identities": identities,
        "stream_a_calibration": {
            "n_cal": 500,
            "gi_ols_detrend_omega_cut_95": ols_cut,
            "gi_robust_dualband_stat_cut_95": rob_cut,
        },
        "stream_b_nulls": null_results,
        "stream_b_planted": planted_results,
        "bias_decomposition_snr4_uniform": bias_decomp,
        "elapsed_s": round(time.time() - t0, 2),
    }
    OUT_JSON.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON} in {out['elapsed_s']}s; ols_cut={ols_cut}, rob_cut={rob_cut}")


if __name__ == "__main__":
    main()
