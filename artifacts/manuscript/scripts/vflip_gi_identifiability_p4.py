"""Step 1 (p4.0): vFLIP-GI mathematical identifiability, oracle decomposition & calibrated abstention."""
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

import numpy as np  # noqa: E402
from scipy import signal, stats  # noqa: E402

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import jnwb  # noqa: E402
from jnwb.laminar import vflip2, vflip_gi  # noqa: E402
from jnwb.laminar._vflip2 import _psd_hanning  # noqa: E402
from jnwb.laminar._vflip_gi import gain_invariant_psd  # noqa: E402
from jnwb.testing import synth_vflip2_crossover  # noqa: E402
from jnwb.testing.synth import VFLIP2_HIGH_BAND_HZ, VFLIP2_LOW_BAND_HZ  # noqa: E402

OUT_JSON = REPO_ROOT / "artifacts" / "manuscript" / "results" / "vflip_gi_identifiability_p4.json"

FS = 1000.0
N_CONTACTS = 32
N_SAMPLES = 5000
SPACING_UM = 100.0
MAX_WORKERS = 8


def _cp_ci(k: int, n: int) -> list[float]:
    lo, hi = jnwb.clopper_pearson(int(k), int(n))
    return [float(lo), float(hi)]


def _lfp_to_trial_periodograms(lfp: np.ndarray) -> np.ndarray:
    """Return per-trial periodograms (n_trials, n_contacts, n_freqs_1_to_nyq) matching _psd_hanning."""
    per_trial = int(FS)
    n_trials = lfp.shape[1] // per_trial
    psds = []
    for t in range(n_trials):
        seg = lfp[:, t * per_trial : (t + 1) * per_trial]
        win = np.hanning(per_trial)
        # _psd_hanning uses scipy/hanning scaling; use _psd_hanning on single-trial 3D view for bit-exactness
        psds.append(_psd_hanning(seg[:, :, None], FS))
    return np.stack(psds, axis=0)  # (n_trials, n_contacts, n_freqs)


def _oracle_gi_crossover(psd: np.ndarray, freqs: np.ndarray) -> float | None:
    """Known-band ([13, 23] vs [60, 90] Hz) across-contact max-normalized GI crossover."""
    pgi = gain_invariant_psd(psd, freqs)
    normed = pgi / np.max(pgi, axis=0, keepdims=True)
    l_mask = (freqs >= VFLIP2_LOW_BAND_HZ[0]) & (freqs <= VFLIP2_LOW_BAND_HZ[1])
    h_mask = (freqs >= VFLIP2_HIGH_BAND_HZ[0]) & (freqs <= VFLIP2_HIGH_BAND_HZ[1])
    lp = np.mean(normed[:, l_mask], axis=1)
    hp = np.mean(normed[:, h_mask], axis=1)
    lam = hp - lp
    crossings = []
    for i in range(len(lam) - 1):
        if lam[i] == 0.0:
            crossings.append(float(i))
        elif lam[i] * lam[i + 1] < 0.0:
            frac = abs(lam[i]) / (abs(lam[i]) + abs(lam[i + 1]))
            crossings.append(float(i + frac))
    if not crossings:
        return None
    mid = (len(lam) - 1) / 2.0
    return float(min(crossings, key=lambda c: abs(c - mid)))


def _population_psd(z0: int, snr: float, tau_s: float = 0.03) -> tuple[np.ndarray, np.ndarray]:
    """Analytical noiseless population PSD of synth_vflip2_crossover on 1..500 Hz."""
    freqs_full = np.arange(1.0, FS / 2.0 + 1.0, dtype=float)
    w_full = 2.0 * np.pi * freqs_full / FS
    phi = float(np.exp(-1.0 / (FS * tau_s)))
    s_ar1 = (1.0 - phi * phi) / np.abs(1.0 - phi * np.exp(-1j * w_full)) ** 2
    s_ar1 = s_ar1 / np.mean(s_ar1)

    sos_low = signal.butter(4, VFLIP2_LOW_BAND_HZ, btype="bandpass", fs=FS, output="sos")
    sos_high = signal.butter(4, VFLIP2_HIGH_BAND_HZ, btype="bandpass", fs=FS, output="sos")
    _, h_low = signal.sosfreqz(sos_low, worN=w_full)
    _, h_high = signal.sosfreqz(sos_high, worN=w_full)
    s_low = (np.abs(h_low) ** 4)
    s_high = (np.abs(h_high) ** 4)
    s_low = s_low / np.mean(s_low)
    s_high = s_high / np.mean(s_high)

    contacts = np.arange(N_CONTACTS, dtype=float)
    w_l = np.clip(0.5 + (contacts - z0) / (N_CONTACTS - 1), 0.05, 0.95)
    w_h = 1.0 - w_l
    psd_full = s_ar1[None, :] + snr * (w_l[:, None] * s_low[None, :] + w_h[:, None] * s_high[None, :])
    # Match _psd_hanning frequency grid (1..500 Hz)
    return psd_full, freqs_full


def _witness_observational_equivalence() -> dict:
    """Explicit witness Q^(1) (opposing two-band) vs Q^(2)_i = g_i^2 Q^(1)_i (single-band ramp)."""
    freqs = np.arange(1.0, 151.0, dtype=float)
    b_l = (freqs >= 10.0) & (freqs <= 25.0)
    b_h = (freqs >= 65.0) & (freqs <= 95.0)
    z = np.linspace(-1.0, 1.0, N_CONTACTS)
    u_i = 0.7 * z  # rises with depth
    # Construct Q^(1) with opposing two-band motif: L rises (+u_i), H falls (-u_i)
    log_q1 = -np.log(freqs)[None, :] + u_i[:, None] * b_l[None, :] - u_i[:, None] * b_h[None, :]
    q1 = np.exp(log_q1)
    # Apply positive frequency-independent gain g_i^2 = exp(u_i) -> H cancels to 0, L becomes 2 u_i (pure beta-only ramp!)
    g_sq = np.exp(u_i)
    q2 = g_sq[:, None] * q1
    # Verify Q^(2) is constant across contacts in B_H (within 1e-15)
    q2_bh_spread = float(np.max(np.ptp(np.log(q2[:, b_h]), axis=0)))
    r1 = vflip_gi(q1, freqs, contact_spacing_um=SPACING_UM)
    r2 = vflip_gi(q2, freqs, contact_spacing_um=SPACING_UM)
    return {
        "q2_high_band_log_spread": q2_bh_spread,
        "q1_omega": float(r1.omega),
        "q2_omega": float(r2.omega),
        "omega_abs_diff": float(abs(r1.omega - r2.omega)),
        "q1_goodness": float(r1.goodness),
        "q2_goodness": float(r2.goodness),
        "q1_crossover": int(r1.crossover_channel),
        "q2_crossover": int(r2.crossover_channel),
        "q1_accepted": bool(r1.accepted),
        "q2_accepted": bool(r2.accepted),
    }


def _eval_worker(args):
    seed, snr, z0, gain_mode, do_boot = args
    rng = np.random.default_rng(seed)
    rec = synth_vflip2_crossover(N_CONTACTS, N_SAMPLES, FS, z0=int(z0), snr=snr, rng=rng)
    lfp = rec.lfp
    if gain_mode == "random":
        gains = np.exp(rng.uniform(-np.log(2.0), np.log(2.0), size=N_CONTACTS))
        lfp = gains[:, None] * lfp

    trial_psds = _lfp_to_trial_periodograms(lfp)
    psd = np.mean(trial_psds, axis=0)
    freqs = np.arange(1, psd.shape[1] + 1, dtype=float)

    r2 = vflip2(psd, freqs, contact_spacing_um=SPACING_UM)
    rgi = vflip_gi(psd, freqs, contact_spacing_um=SPACING_UM)
    z_or_gi = _oracle_gi_crossover(psd, freqs)

    # Huber dual-band orientation check for composite abstention gate
    norm_mask = (freqs >= 5.0) & (freqs <= 149.0)
    logf = np.log(freqs)
    log_psd = np.log(np.maximum(psd, 1e-30))
    excess = np.empty_like(log_psd)
    X_b = np.column_stack([np.ones(int(np.sum(norm_mask))), logf[norm_mask]])
    for i in range(N_CONTACTS):
        beta, *_ = np.linalg.lstsq(X_b, log_psd[i, norm_mask], rcond=None)
        for _ in range(8):
            res = log_psd[i, norm_mask] - X_b @ beta
            sc = max(float(np.median(np.abs(res - np.median(res)))) / 0.6745, 1e-6)
            u = np.abs(res) / sc
            w = np.where(u <= 1.345, 1.0, 1.345 / np.maximum(u, 1e-12))
            beta, *_ = np.linalg.lstsq(X_b * w[:, None], log_psd[i, norm_mask] * w, rcond=None)
        excess[i] = log_psd[i] - (beta[0] + beta[1] * logf)
    lp = np.mean(excess[:, (freqs >= 8.0) & (freqs <= 30.0)], axis=1)
    hp = np.mean(excess[:, (freqs >= 50.0) & (freqs <= 150.0)], axis=1)
    ch = np.arange(N_CONTACTS, dtype=float)
    rl, pl = stats.spearmanr(ch, lp)
    rh, ph = stats.spearmanr(ch, hp)
    huber_upright_ok = bool((rl > 0) and (rh < 0) and (pl < 0.05) and (ph < 0.05))

    boot_sd = None
    boot_ci = None
    if do_boot:
        b_cross = []
        n_tr = trial_psds.shape[0]
        for _ in range(40):
            idx = rng.integers(0, n_tr, size=n_tr)
            bpsd = np.mean(trial_psds[idx], axis=0)
            rb = vflip_gi(bpsd, freqs, contact_spacing_um=SPACING_UM)
            if rb.accepted and rb.crossover_channel is not None:
                b_cross.append(float(rb.crossover_channel))
        if len(b_cross) >= 10:
            boot_sd = float(np.std(b_cross, ddof=1))
            boot_ci = [float(np.percentile(b_cross, 2.5)), float(np.percentile(b_cross, 97.5))]

    return {
        "z0": int(z0),
        "v2_acc": bool(r2.accepted),
        "v2_cross": float(r2.crossover_channel) if r2.crossover_channel is not None else None,
        "gi_acc": bool(rgi.accepted),
        "gi_cross": float(rgi.crossover_channel) if rgi.crossover_channel is not None else None,
        "oracle_gi_cross": z_or_gi,
        "huber_upright_ok": huber_upright_ok,
        "boot_sd": boot_sd,
        "boot_ci": boot_ci,
    }


def main() -> None:
    t0 = time.time()
    witness = _witness_observational_equivalence()

    # Analytical noiseless PSD + tiny clip-tie-breaker? Even better: compute empirical population PSD
    # from N=40 Stream-A probes per (snr, z0) via _population_psd_mc? No, _population_psd with 1e-6 slope
    # breaks the flat clip plateau cleanly OR we average 40 probes in _pop_worker. Let's use 1e-6 linear tie-breaker
    # ONLY on clipped plateau? No, averaging 40 probes is completely assumption-free!
    pop_ss = np.random.SeedSequence(2026121399)
    pop_map = {}
    for snr in (1.0, 2.0, 4.0, 8.0):
        pop_map[int(snr)] = {}
        shifts_gi, shifts_v2, shifts_orgi = [], [], []
        for z0 in range(8, 24):
            # Average PSD over 40 independent realizations to obtain smooth population PSD
            kids = pop_ss.spawn(40)
            psds = []
            for k in kids:
                rec = synth_vflip2_crossover(N_CONTACTS, N_SAMPLES, FS, z0=z0, snr=snr, rng=np.random.default_rng(k))
                psds.append(np.mean(_lfp_to_trial_periodograms(rec.lfp), axis=0))
            p_pop = np.mean(np.stack(psds, axis=0), axis=0)
            f_pop = np.arange(1, p_pop.shape[1] + 1, dtype=float)
            r2p = vflip2(p_pop, f_pop, contact_spacing_um=SPACING_UM)
            rgip = vflip_gi(p_pop, f_pop, contact_spacing_um=SPACING_UM)
            z_or = _oracle_gi_crossover(p_pop, f_pop)
            pop_map[int(snr)][str(z0)] = {
                "v2_pop_cross": int(r2p.crossover_channel) if r2p.crossover_channel is not None else None,
                "gi_pop_cross": int(rgip.crossover_channel) if rgip.crossover_channel is not None else None,
                "oracle_gi_pop_cross": z_or,
            }
            if r2p.crossover_channel is not None:
                shifts_v2.append(float(r2p.crossover_channel - z0))
            if rgip.crossover_channel is not None:
                shifts_gi.append(float(rgip.crossover_channel - z0))
            if z_or is not None:
                shifts_orgi.append(float(z_or - z0))
        pop_map[int(snr)]["summary"] = {
            "v2_pop_signed_median_shift": float(np.median(shifts_v2)) if shifts_v2 else None,
            "gi_pop_signed_median_shift": float(np.median(shifts_gi)) if shifts_gi else None,
            "gi_pop_abs_median_shift": float(np.median(np.abs(shifts_gi))) if shifts_gi else None,
            "oracle_gi_pop_signed_median_shift": float(np.median(shifts_orgi)) if shifts_orgi else None,
        }

    root_ss = np.random.SeedSequence(2026121304)
    cal_ss, eval_ss = root_ss.spawn(2)

    with futures.ProcessPoolExecutor(max_workers=MAX_WORKERS) as pool:
        # Stream A: calibrate boot_sd quantiles on 100 SNR=4 random-gain probes
        cal_tasks = [(k, 4.0, 8 + (i % 16), "random", True) for i, k in enumerate(cal_ss.spawn(100))]
        cal_rows = list(pool.map(_eval_worker, cal_tasks))
        cal_sds = [r["boot_sd"] for r in cal_rows if r["boot_sd"] is not None]
        tau_q50 = float(np.percentile(cal_sds, 50.0))
        tau_q75 = float(np.percentile(cal_sds, 75.0))

        # Stream B: held-out SNR=1,2,4,8 uniform & random (bootstrap on SNR=4 random)
        eval_summary = {}
        snr4_rand_rows = []
        for snr in (1.0, 2.0, 4.0, 8.0):
            for mode in ("uniform", "random"):
                do_b = (snr == 4.0 and mode == "random")
                tasks = [(k, snr, 8 + (i % 16), mode, do_b) for i, k in enumerate(eval_ss.spawn(200))]
                rows = list(pool.map(_eval_worker, tasks))
                if do_b:
                    snr4_rand_rows = rows
                gi_acc = [r for r in rows if r["gi_acc"] and r["gi_cross"] is not None]
                err_z0 = [abs(r["gi_cross"] - r["z0"]) for r in gi_acc]
                err_pop = [
                    abs(r["gi_cross"] - pop_map[int(snr)][str(r["z0"])]["gi_pop_cross"])
                    for r in gi_acc
                    if pop_map[int(snr)][str(r["z0"])]["gi_pop_cross"] is not None
                ]
                or_errs = [abs(r["oracle_gi_cross"] - r["z0"]) for r in rows if r["oracle_gi_cross"] is not None]
                eval_summary[f"snr{int(snr)}_{mode}"] = {
                    "n_total": 200,
                    "gi_accept_rate": float(len(gi_acc) / 200),
                    "gi_1c_vs_z0": float(sum(1 for e in err_z0 if e <= 1.0) / 200),
                    "gi_med_abs_err_vs_z0": float(np.median(err_z0)),
                    "gi_1c_vs_pop_estimand": float(sum(1 for e in err_pop if e <= 1.0) / len(err_pop)) if err_pop else None,
                    "gi_med_abs_err_vs_pop_estimand": float(np.median(err_pop)) if err_pop else None,
                    "oracle_gi_1c_vs_z0": float(sum(1 for e in or_errs if e <= 1.0) / 200),
                    "oracle_gi_med_abs_err_vs_z0": float(np.median(or_errs)),
                }

    # Bootstrap CI coverage & selective abstention risk-coverage on SNR=4 random
    with_ci = [r for r in snr4_rand_rows if r["boot_ci"] is not None]
    cov_z0 = sum(1 for r in with_ci if r["boot_ci"][0] <= r["z0"] <= r["boot_ci"][1]) / len(with_ci)
    with_ci_pop = [r for r in with_ci if pop_map[4][str(r["z0"])]["gi_pop_cross"] is not None]
    cov_pop = (
        sum(1 for r in with_ci_pop if r["boot_ci"][0] <= pop_map[4][str(r["z0"])]["gi_pop_cross"] <= r["boot_ci"][1]) / len(with_ci_pop)
        if with_ci_pop else 0.0
    )

    abstention = {}
    for name, filt in [
        ("all_accepted", [r for r in with_ci if r["gi_acc"]]),
        ("boot_sd_le_q75", [r for r in with_ci if r["gi_acc"] and r["boot_sd"] <= tau_q75]),
        ("boot_sd_le_q50", [r for r in with_ci if r["gi_acc"] and r["boot_sd"] <= tau_q50]),
        ("composite_huber_agree", [r for r in snr4_rand_rows if r["gi_acc"] and r["huber_upright_ok"]]),
    ]:
        n_kept = len(filt)
        hit_z0 = sum(1 for r in filt if abs(r["gi_cross"] - r["z0"]) <= 1.0)
        filt_pop = [r for r in filt if pop_map[4][str(r["z0"])]["gi_pop_cross"] is not None]
        hit_pop = sum(1 for r in filt_pop if abs(r["gi_cross"] - pop_map[4][str(r["z0"])]["gi_pop_cross"]) <= 1.0)
        abstention[name] = {
            "coverage": float(n_kept / 200),
            "n_kept": n_kept,
            "risk_abs_err_gt_1c_vs_z0": float(1.0 - hit_z0 / n_kept) if n_kept else None,
            "loc_1c_given_kept_vs_z0": float(hit_z0 / n_kept) if n_kept else None,
            "loc_1c_given_kept_vs_pop": float(hit_pop / len(filt_pop)) if filt_pop else None,
            "med_abs_err_vs_z0": float(np.median([abs(r["gi_cross"] - r["z0"]) for r in filt])) if n_kept else None,
        }

    out = {
        "observational_equivalence_witness": witness,
        "population_structural_bias": {str(k): v["summary"] for k, v in pop_map.items()},
        "oracle_decomposition": eval_summary,
        "uncertainty_and_abstention_snr4_random": {
            "stream_a_n_cal": 100,
            "tau_q50_contacts": tau_q50,
            "tau_q75_contacts": tau_q75,
            "stream_b_n_with_ci": len(with_ci),
            "ci95_coverage_z0": float(cov_z0),
            "ci95_coverage_z0_ci95": _cp_ci(int(round(cov_z0 * len(with_ci))), len(with_ci)),
            "ci95_coverage_pop_estimand": float(cov_pop),
            "ci95_coverage_pop_ci95": _cp_ci(int(round(cov_pop * len(with_ci))), len(with_ci)),
            "risk_coverage": abstention,
        },
        "elapsed_s": round(time.time() - t0, 2),
    }
    OUT_JSON.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON} in {out['elapsed_s']}s")
    print("Witness omega_abs_diff:", witness["omega_abs_diff"])
    print("Pop GI shift SNR=4:", pop_map[4]["summary"])
    print("CI95 coverage z0 vs pop:", cov_z0, cov_pop)


if __name__ == "__main__":
    main()
