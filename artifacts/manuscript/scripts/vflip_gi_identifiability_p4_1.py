"""Step 2 (p4.1): vFLIP-GI identifiability, 2-seed MC population estimand, cause ablation, exact 126-multiset bootstrap & disjoint risk-coverage."""
from __future__ import annotations

import os

for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_var] = "1"

import concurrent.futures as futures  # noqa: E402
import itertools
import json
import math
import pathlib
import sys
import time

import numpy as np
from scipy import signal, stats

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from jnwb.laminar import vflip2, vflip_gi  # noqa: E402
from jnwb.testing import synth_vflip2_crossover  # noqa: E402

OUT_JSON = REPO_ROOT / "artifacts" / "manuscript" / "results" / "vflip_gi_identifiability_p4_1.json"

N_CONTACTS = 32
SPACING_UM = 100.0
FS = 1000.0
N_SAMPLES = 5000  # 5 x 1s trials
MAX_WORKERS = 10

# Precompute all 126 exact 5-trial multinomial bootstrap multisets and weights
_MULTISETS = list(itertools.combinations_with_replacement(range(5), 5))
_MULTISET_WEIGHTS = np.array(
    [
        120.0 / math.prod(math.factorial(ms.count(j)) for j in range(5))
        for ms in _MULTISETS
    ],
    dtype=float,
)
_MULTISET_WEIGHTS /= np.sum(_MULTISET_WEIGHTS)


def _cp_ci(k: int, n: int) -> list[float]:
    if n <= 0:
        return [0.0, 1.0]
    lo = 0.0 if k == 0 else float(stats.beta.ppf(0.025, k, n - k + 1))
    hi = 1.0 if k == n else float(stats.beta.ppf(0.975, k + 1, n - k))
    return [lo, hi]


def _lfp_to_trial_periodograms(lfp: np.ndarray, trial_len: int = 1000) -> np.ndarray:
    n_tr = lfp.shape[1] // trial_len
    chunks = lfp[:, : n_tr * trial_len].reshape(lfp.shape[0], n_tr, trial_len)
    win = np.hanning(trial_len)
    scale = 1.0 / (FS * np.sum(win ** 2))
    seg = chunks * win[None, None, :]
    spec = np.fft.rfft(seg, axis=-1)
    psd = (np.abs(spec) ** 2) * scale
    psd[:, :, 1:-1] *= 2.0
    return np.transpose(psd[:, :, 1 : trial_len // 2 + 1], (1, 0, 2))  # (n_tr, C, 500)


def _oracle_gi_crossover(psd: np.ndarray, freqs: np.ndarray) -> float | None:
    """Across-contact max-normalized known-band (13-23 Hz vs 60-90 Hz) crossover."""
    low_m = (freqs >= 13.0) & (freqs <= 23.0)
    high_m = (freqs >= 60.0) & (freqs <= 90.0)
    low_c = np.mean(psd[:, low_m], axis=1)
    high_c = np.mean(psd[:, high_m], axis=1)
    low_n = low_c / max(float(np.max(low_c)), 1e-30)
    high_n = high_c / max(float(np.max(high_c)), 1e-30)
    diff = low_n - high_n
    for i in range(len(diff) - 1):
        if diff[i] >= 0.0 and diff[i + 1] <= 0.0 and (diff[i] - diff[i + 1]) > 1e-12:
            return float(i + diff[i] / (diff[i] - diff[i + 1]))
    return float(np.argmin(np.abs(diff)))


def _synth_ablation_psd(
    n_contacts: int,
    fs: float,
    z0: int,
    snr: float,
    rng: np.random.Generator,
    *,
    ar1_coeff: float,
    low_band: tuple[float, float],
    high_band: tuple[float, float],
) -> tuple[np.ndarray, np.ndarray]:
    """Analytical 1-s trial-mean PSD for 2x2 ablation (AR(1) vs white; unequal vs equal bands)."""
    n_tr = 5
    trial_len = 1000
    freqs = np.arange(1.0, trial_len // 2 + 1, dtype=float)
    w_full = 2.0 * np.pi * freqs / fs
    if abs(ar1_coeff) > 1e-12:
        s_bg = (1.0 - ar1_coeff ** 2) / (1.0 + ar1_coeff ** 2 - 2.0 * ar1_coeff * np.cos(w_full))
    else:
        s_bg = np.ones_like(freqs)
    s_bg = s_bg / np.mean(s_bg)

    sos_l = signal.butter(4, [low_band[0], low_band[1]], btype="bandpass", fs=fs, output="sos")
    sos_h = signal.butter(4, [high_band[0], high_band[1]], btype="bandpass", fs=fs, output="sos")
    _, hl = signal.sosfreqz(sos_l, worN=w_full)
    _, hh = signal.sosfreqz(sos_h, worN=w_full)
    sl = (np.abs(hl) ** 4)
    sh = (np.abs(hh) ** 4)
    sl = sl / np.mean(sl)
    sh = sh / np.mean(sh)

    contacts = np.arange(n_contacts, dtype=float)
    wl = np.clip(0.5 + (contacts - z0) / (n_contacts - 1), 0.05, 0.95)
    wh = 1.0 - wl
    pop = s_bg[None, :] + snr * (wl[:, None] * sl[None, :] + wh[:, None] * sh[None, :])
    chi2_draws = rng.exponential(scale=1.0, size=(n_tr, n_contacts, len(freqs)))
    return np.mean(chi2_draws * pop[None, :, :], axis=0), freqs


def _witness_observational_equivalence() -> dict:
    """Unified witness on Proposition 2's exact band partition: B_L=[10,30], B_H=[60,90] within F_norm=[5,149]."""
    freqs = np.arange(1.0, 151.0, dtype=float)
    b_l = (freqs >= 10.0) & (freqs <= 30.0)
    b_h = (freqs >= 60.0) & (freqs <= 90.0)
    f_norm = (freqs >= 5.0) & (freqs <= 149.0)
    b_0 = f_norm & (~b_l) & (~b_h)

    z = np.linspace(-1.0, 1.0, N_CONTACTS)
    u_i = 0.7 * z
    log_q1 = -np.log(freqs)[None, :] + u_i[:, None] * b_l[None, :] - u_i[:, None] * b_h[None, :]
    q1 = np.exp(log_q1)

    # g_i^2 = exp(u_i) cancels B_H gradient to 0 and shifts B_0 by +u_i (NOT a single-band ramp!)
    g_sq = np.exp(u_i)
    q2 = g_sq[:, None] * q1
    q2_bh_spread = float(np.max(np.ptp(np.log(q2[:, b_h]), axis=0)))
    q2_b0_expected = -np.log(freqs)[None, :] + u_i[:, None] * b_0[None, :] + 2.0 * u_i[:, None] * b_l[None, :]
    q2_formula_err = float(np.max(np.abs(np.log(q2[:, f_norm]) - q2_b0_expected[:, f_norm])))

    r1 = vflip_gi(q1, freqs, contact_spacing_um=SPACING_UM)
    r2 = vflip_gi(q2, freqs, contact_spacing_um=SPACING_UM)
    return {
        "band_partition_hz": {"F_norm": [5.0, 149.0], "B_L": [10.0, 30.0], "B_H": [60.0, 90.0]},
        "q2_description": "zero high-band contact gradient with +u_i residual drift on B_0 and +2u_i on B_L",
        "q2_high_band_log_spread": q2_bh_spread,
        "q2_algebraic_formula_max_err": q2_formula_err,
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


def _weighted_percentile(vals: np.ndarray, weights: np.ndarray, q: float) -> float:
    order = np.argsort(vals)
    v_s = vals[order]
    w_s = weights[order] / np.sum(weights)
    cdf = np.cumsum(w_s)
    return float(np.interp(q / 100.0, cdf, v_s))


def _eval_worker(args):
    seed, snr, z0, gain_mode, do_exact_boot = args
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

    boot_sd = None
    boot_ci = None
    if do_exact_boot:
        b_vals, b_wts = [], []
        for ms, wt in zip(_MULTISETS, _MULTISET_WEIGHTS):
            bpsd = np.mean(trial_psds[list(ms)], axis=0)
            rb = vflip_gi(bpsd, freqs, contact_spacing_um=SPACING_UM)
            if rb.accepted and rb.crossover_channel is not None:
                b_vals.append(float(rb.crossover_channel))
                b_wts.append(float(wt))
        if len(b_vals) >= 10:
            bv = np.asarray(b_vals, dtype=float)
            bw = np.asarray(b_wts, dtype=float)
            bw /= np.sum(bw)
            mu = float(np.sum(bw * bv))
            boot_sd = float(np.sqrt(np.sum(bw * (bv - mu) ** 2)))
            boot_ci = [_weighted_percentile(bv, bw, 2.5), _weighted_percentile(bv, bw, 97.5)]

    return {
        "z0": int(z0),
        "v2_acc": bool(r2.accepted),
        "v2_cross": float(r2.crossover_channel) if r2.crossover_channel is not None else None,
        "gi_acc": bool(rgi.accepted),
        "gi_cross": float(rgi.crossover_channel) if rgi.crossover_channel is not None else None,
        "oracle_gi_cross": z_or_gi,
        "boot_sd": boot_sd,
        "boot_ci": boot_ci,
    }


def _compute_pop_map(seed_int: int, m_draws: int = 100) -> dict:
    pop_ss = np.random.SeedSequence(seed_int)
    pop_map = {}
    for snr in (1.0, 2.0, 4.0, 8.0):
        pop_map[int(snr)] = {}
        shifts_gi, shifts_v2, shifts_orgi = [], [], []
        for z0 in range(8, 24):
            kids = pop_ss.spawn(m_draws)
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
            "v2_signed_median_shift": float(np.median(shifts_v2)) if shifts_v2 else None,
            "v2_abs_median_shift": float(np.median(np.abs(shifts_v2))) if shifts_v2 else None,
            "gi_signed_median_shift": float(np.median(shifts_gi)) if shifts_gi else None,
            "gi_abs_median_shift": float(np.median(np.abs(shifts_gi))) if shifts_gi else None,
            "oracle_gi_signed_median_shift": float(np.median(shifts_orgi)) if shifts_orgi else None,
            "oracle_gi_abs_median_shift": float(np.median(np.abs(shifts_orgi))) if shifts_orgi else None,
        }
    return pop_map


def main() -> None:
    t0 = time.time()
    witness = _witness_observational_equivalence()

    band_registry = {
        "vflip_gi_norm_band_hz": [5.0, 149.0],
        "vflip_gi_prop2_witness_hz": {"B_L": [10.0, 30.0], "B_H": [60.0, 90.0]},
        "synth_vflip2_crossover_hz": {"low": [13.0, 23.0], "high": [60.0, 90.0]},
        "vflip2_search_range_hz": {"alpha_beta": [4.0, 70.0], "gamma": [40.0, 150.0]},
        "gi_robust_dualband_huber_hz": {"low": [8.0, 30.0], "high": [50.0, 150.0]},
    }

    # 2-seed MC convergence for plug-in population estimand T_GI(E[P]) with M=100 draws per cell
    pop_a = _compute_pop_map(2026121399, m_draws=100)
    pop_b = _compute_pop_map(2026121499, m_draws=100)
    exact_matches = 0
    total_cells = 0
    max_cell_diff = 0
    for snr in (1, 2, 4, 8):
        for z0 in range(8, 24):
            a = pop_a[snr][str(z0)]["gi_pop_cross"]
            b = pop_b[snr][str(z0)]["gi_pop_cross"]
            total_cells += 1
            if a == b:
                exact_matches += 1
            if a is not None and b is not None:
                max_cell_diff = max(max_cell_diff, abs(a - b))

    # 2x2 Mechanistic cause ablation at SNR=4 (AR(1) vs white; unequal vs equal bands)
    abl_ss = np.random.SeedSequence(2026121555)
    ablation = {}
    for name, ar1_c, lb, hb in [
        ("ar1_unequal_bands", 0.85, (13.0, 23.0), (60.0, 90.0)),
        ("ar1_equal_bands", 0.85, (15.0, 35.0), (65.0, 85.0)),
        ("white_unequal_bands", 0.0, (13.0, 23.0), (60.0, 90.0)),
        ("white_equal_bands", 0.0, (15.0, 35.0), (65.0, 85.0)),
    ]:
        shifts = []
        for z0 in range(8, 24):
            kids = abl_ss.spawn(60)
            psds = []
            freqs_ab = None
            for k in kids:
                p_k, freqs_ab = _synth_ablation_psd(
                    N_CONTACTS, FS, z0, 4.0, np.random.default_rng(k), ar1_coeff=ar1_c, low_band=lb, high_band=hb
                )
                psds.append(p_k)
            p_mean = np.mean(np.stack(psds, axis=0), axis=0)
            rg = vflip_gi(p_mean, freqs_ab, contact_spacing_um=SPACING_UM)
            if rg.crossover_channel is not None:
                shifts.append(float(rg.crossover_channel - z0))
        ablation[name] = {
            "n_accepted": len(shifts),
            "signed_median_shift": float(np.median(shifts)) if shifts else None,
            "abs_median_shift": float(np.median(np.abs(shifts))) if shifts else None,
        }

    root_ss = np.random.SeedSequence(2026121304)
    cal_ss, eval_ss = root_ss.spawn(2)

    with futures.ProcessPoolExecutor(max_workers=MAX_WORKERS) as pool:
        cal_tasks = [(k, 4.0, 8 + (i % 16), "random", True) for i, k in enumerate(cal_ss.spawn(100))]
        cal_rows = list(pool.map(_eval_worker, cal_tasks))
        cal_sds = [r["boot_sd"] for r in cal_rows if r["boot_sd"] is not None]
        tau_q50 = float(np.percentile(cal_sds, 50.0))
        tau_q75 = float(np.percentile(cal_sds, 75.0))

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
                    abs(r["gi_cross"] - pop_a[int(snr)][str(r["z0"])]["gi_pop_cross"])
                    for r in gi_acc
                    if pop_a[int(snr)][str(r["z0"])]["gi_pop_cross"] is not None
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

    # Exact 126-multiset bootstrap CI95 undercoverage (using len(with_ci_pop) properly)
    with_ci = [r for r in snr4_rand_rows if r["boot_ci"] is not None]
    n_z0_cov = sum(1 for r in with_ci if r["boot_ci"][0] <= r["z0"] <= r["boot_ci"][1])
    cov_z0 = n_z0_cov / len(with_ci)
    with_ci_pop = [r for r in with_ci if pop_a[4][str(r["z0"])]["gi_pop_cross"] is not None]
    n_pop_cov = sum(
        1 for r in with_ci_pop if r["boot_ci"][0] <= pop_a[4][str(r["z0"])]["gi_pop_cross"] <= r["boot_ci"][1]
    )
    cov_pop = n_pop_cov / len(with_ci_pop) if with_ci_pop else 0.0

    # Disjoint kept vs abstained comparison (Fisher's exact test)
    disjoint_abstention = {}
    for gate_name, thresh in [("boot_sd_le_q75", tau_q75), ("boot_sd_le_q50", tau_q50)]:
        kept = [r for r in with_ci if r["gi_acc"] and r["boot_sd"] <= thresh]
        abst = [r for r in with_ci if r["gi_acc"] and r["boot_sd"] > thresh]

        def _part_stats(grp):
            n_g = len(grp)
            h_z0 = sum(1 for r in grp if abs(r["gi_cross"] - r["z0"]) <= 1.0)
            g_pop = [r for r in grp if pop_a[4][str(r["z0"])]["gi_pop_cross"] is not None]
            h_pop = sum(1 for r in g_pop if abs(r["gi_cross"] - pop_a[4][str(r["z0"])]["gi_pop_cross"]) <= 1.0)
            return {
                "n": n_g,
                "loc_1c_vs_z0": float(h_z0 / n_g) if n_g else None,
                "ci95_vs_z0": _cp_ci(h_z0, n_g),
                "med_err_vs_z0": float(np.median([abs(r["gi_cross"] - r["z0"]) for r in grp])) if n_g else None,
                "loc_1c_vs_pop": float(h_pop / len(g_pop)) if g_pop else None,
                "ci95_vs_pop": _cp_ci(h_pop, len(g_pop)),
                "hits_z0": h_z0,
                "hits_pop": h_pop,
                "n_pop": len(g_pop),
            }

        ks, as_ = _part_stats(kept), _part_stats(abst)
        _, p_z0 = stats.fisher_exact([[ks["hits_z0"], ks["n"] - ks["hits_z0"]], [as_["hits_z0"], as_["n"] - as_["hits_z0"]]])
        _, p_pop = stats.fisher_exact([[ks["hits_pop"], ks["n_pop"] - ks["hits_pop"]], [as_["hits_pop"], as_["n_pop"] - as_["hits_pop"]]])
        disjoint_abstention[gate_name] = {
            "threshold_contacts": thresh,
            "coverage": float(ks["n"] / 200),
            "kept": {k: v for k, v in ks.items() if k not in ("hits_z0", "hits_pop", "n_pop")},
            "abstained": {k: v for k, v in as_.items() if k not in ("hits_z0", "hits_pop", "n_pop")},
            "fisher_p_vs_z0": float(p_z0),
            "fisher_p_vs_pop": float(p_pop),
        }

    out = {
        "band_registry": band_registry,
        "observational_equivalence_witness": witness,
        "population_structural_bias": {str(k): v["summary"] for k, v in pop_a.items()},
        "population_mc_convergence_m100": {
            "exact_cell_agreement": f"{exact_matches}/{total_cells}",
            "exact_agreement_rate": float(exact_matches / total_cells),
            "max_cell_diff_contacts": max_cell_diff,
        },
        "mechanistic_cause_ablation_snr4": ablation,
        "oracle_decomposition": eval_summary,
        "uncertainty_and_abstention_snr4_random": {
            "bootstrap_method": "exact_126_multinomial_5_trial_multisets",
            "stream_a_n_cal": 100,
            "tau_q50_contacts": tau_q50,
            "tau_q75_contacts": tau_q75,
            "stream_b_n_with_ci": len(with_ci),
            "stream_b_n_with_ci_pop": len(with_ci_pop),
            "ci95_coverage_z0": float(cov_z0),
            "ci95_coverage_z0_ci95": _cp_ci(n_z0_cov, len(with_ci)),
            "ci95_coverage_pop_estimand": float(cov_pop),
            "ci95_coverage_pop_ci95": _cp_ci(n_pop_cov, len(with_ci_pop)),
            "disjoint_risk_coverage": disjoint_abstention,
        },
        "elapsed_s": round(time.time() - t0, 2),
    }
    OUT_JSON.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON} in {out['elapsed_s']}s")
    print("Witness omega_abs_diff:", witness["omega_abs_diff"], "q2_bh_spread:", witness["q2_high_band_log_spread"])
    print("MC 2-seed agreement:", out["population_mc_convergence_m100"])
    print("Pop SNR=4:", pop_a[4]["summary"])
    print("Exact 126-boot CI95 cov (z0 vs pop):", cov_z0, cov_pop)


if __name__ == "__main__":
    main()
