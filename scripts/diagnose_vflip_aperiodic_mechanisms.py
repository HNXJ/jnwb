"""Mechanistic diagnosis of vFLIP-Aperiodic-GI limitations (diagnostic only).

    python scripts/diagnose_vflip_aperiodic_mechanisms.py

Uses a fresh diagnostic SeedSequence (0xD1A601) with seeds >= 5_000_000_000,
mathematically disjoint from both the development stream (100_000..209_199) and
the held-out calibration stream (0x31A9E2, <= 4_314_967_295).
Does NOT modify or retune ``vflip_aperiodic_gi``.

Writes ``artifacts/evidence/0.3.0/vflip_aperiodic_mechanisms.md`` and
``artifacts/evidence/0.3.0/vflip_aperiodic_mechanisms_raw.json``.
"""
from __future__ import annotations

import concurrent.futures as futures
import json
import os
import pathlib
import platform
import sys
import time

import numpy as np
import scipy
from scipy.ndimage import gaussian_filter1d

ROOT = pathlib.Path(__file__).resolve().parents[1]
if not os.environ.get("JNWB_EXPECTED_PACKAGE_ROOT"):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

import jnwb  # noqa: E402
from jnwb.laminar import aperiodic_excess_psd, vflip_aperiodic_gi  # noqa: E402
from jnwb.laminar._vflip_aperiodic import _crossover_contact, _unit_range  # noqa: E402
from scripts.calibrate_vflip_aperiodic import estimator_shas  # noqa: E402

OUT_DIR = ROOT / "artifacts" / "evidence" / "0.3.0"
STEM = "vflip_aperiodic_mechanisms"
DIAGNOSTIC_SEED_HEX = "0xD1A601"
DIAGNOSTIC_SEED_INT = 0xD1A601


def _corr_with_linear_depth(prof: np.ndarray) -> float:
    z = np.arange(prof.size, dtype=np.float64)
    zc = z - np.mean(z)
    zn = zc / np.linalg.norm(zc)
    pc = prof - np.mean(prof)
    pn = float(np.linalg.norm(pc))
    return float((pc / pn) @ zn) if pn > 0.0 else 0.0


def _lag1_autocorr(x: np.ndarray) -> float:
    xc = x - np.mean(x)
    denom = float(np.dot(xc, xc))
    if denom <= 0.0:
        return 0.0
    return float(np.dot(xc[:-1], xc[1:]) / denom)


def _circ_shift_p(L: np.ndarray, H: np.ndarray) -> tuple[bool, float, float]:
    n = L.size
    z = np.arange(n, dtype=np.float64)
    zc = z - np.mean(z)
    zn = zc / np.linalg.norm(zc)
    Lc = L - np.mean(L)
    Hc = H - np.mean(H)
    Ln = Lc / np.linalg.norm(Lc) if np.linalg.norm(Lc) > 0 else np.zeros_like(Lc)
    Hn = Hc / np.linalg.norm(Hc) if np.linalg.norm(Hc) > 0 else np.zeros_like(Hc)
    r_low = float(Ln @ zn)
    r_high = float(Hn @ zn)
    r_low_s = np.array([float(np.roll(Ln, k) @ zn) for k in range(1, n)])
    r_high_s = np.array([float(np.roll(Hn, k) @ zn) for k in range(1, n)])
    p_low = float((1 + np.sum(np.abs(r_low_s) >= abs(r_low) - 1e-12)) / n)
    p_high = float((1 + np.sum(np.abs(r_high_s) >= abs(r_high) - 1e-12)) / n)
    opp = (r_low > 0 and r_high < 0) or (r_low < 0 and r_high > 0)
    return bool(opp and max(p_low, p_high) <= 0.05), p_low, p_high


def _phase_rand_p(L: np.ndarray, H: np.ndarray, rng: np.random.Generator, n_surr: int = 199) -> tuple[bool, float, float]:
    n = L.size
    z = np.arange(n, dtype=np.float64)
    zc = z - np.mean(z)
    zn = zc / np.linalg.norm(zc)
    Lc = L - np.mean(L)
    Hc = H - np.mean(H)
    Ln = Lc / np.linalg.norm(Lc) if np.linalg.norm(Lc) > 0 else np.zeros_like(Lc)
    Hn = Hc / np.linalg.norm(Hc) if np.linalg.norm(Hc) > 0 else np.zeros_like(Hc)
    r_low = float(Ln @ zn)
    r_high = float(Hn @ zn)
    FL = np.fft.rfft(Ln)
    FH = np.fft.rfft(Hn)
    n_pos = FL.size - 2 if n % 2 == 0 else FL.size - 1
    r_low_s = np.empty(n_surr, dtype=np.float64)
    r_high_s = np.empty(n_surr, dtype=np.float64)
    for k in range(n_surr):
        ph_l = np.exp(1j * rng.uniform(0.0, 2.0 * np.pi, size=n_pos))
        ph_h = np.exp(1j * rng.uniform(0.0, 2.0 * np.pi, size=n_pos))
        FL_s = FL.copy()
        FH_s = FH.copy()
        FL_s[1 : 1 + n_pos] *= ph_l
        FH_s[1 : 1 + n_pos] *= ph_h
        ls = np.fft.irfft(FL_s, n=n)
        hs = np.fft.irfft(FH_s, n=n)
        ls_n = ls / np.linalg.norm(ls) if np.linalg.norm(ls) > 0 else ls
        hs_n = hs / np.linalg.norm(hs) if np.linalg.norm(hs) > 0 else hs
        r_low_s[k] = float(ls_n @ zn)
        r_high_s[k] = float(hs_n @ zn)
    p_low = float((1 + np.sum(np.abs(r_low_s) >= abs(r_low) - 1e-12)) / (n_surr + 1))
    p_high = float((1 + np.sum(np.abs(r_high_s) >= abs(r_high) - 1e-12)) / (n_surr + 1))
    opp = (r_low > 0 and r_high < 0) or (r_low < 0 and r_high > 0)
    return bool(opp and max(p_low, p_high) <= 0.05), p_low, p_high


def _eval_mech_a_sigma(sigma: float, n_trials: int, seed_base: int) -> dict:
    freqs = np.arange(1.0, 151.0, 1.0)
    n_ch = 24
    perm_acc = 0
    circ_acc = 0
    phase_acc = 0
    rho1_list = []
    r_low_list = []
    r_high_list = []

    for i in range(n_trials):
        rng = np.random.default_rng(seed_base + i)
        raw_l = rng.normal(0.0, 1.0, size=n_ch)
        raw_h = rng.normal(0.0, 1.0, size=n_ch)
        if sigma > 0.0:
            low_p = gaussian_filter1d(raw_l, sigma=sigma)[:, None]
            high_p = gaussian_filter1d(raw_h, sigma=sigma)[:, None]
        else:
            low_p = raw_l[:, None]
            high_p = raw_h[:, None]
        low_p = low_p - np.min(low_p)
        high_p = high_p - np.min(high_p)
        noise = np.exp(rng.normal(0.0, 0.08, size=(n_ch, freqs.size)))
        psd = (freqs[None, :] ** -1.5) * np.exp(
            0.7 * np.exp(-0.5 * ((freqs[None, :] - 18.0) / 4.0) ** 2) * low_p
            + 0.7 * np.exp(-0.5 * ((freqs[None, :] - 80.0) / 15.0) ** 2) * high_p
        ) * noise
        res = vflip_aperiodic_gi(psd, freqs, contact_spacing_um=100.0, n_permutations=400, rng=seed_base + i)
        if res.accepted:
            perm_acc += 1
        rho1_list.append(0.5 * (_lag1_autocorr(res.low_profile) + _lag1_autocorr(res.high_profile)))
        r_low_list.append(res.low_depth_stat)
        r_high_list.append(res.high_depth_stat)
        c_ok, _, _ = _circ_shift_p(res.low_profile, res.high_profile)
        if c_ok:
            circ_acc += 1
        p_ok, _, _ = _phase_rand_p(res.low_profile, res.high_profile, np.random.default_rng(seed_base + 5000 + i))
        if p_ok:
            phase_acc += 1

    var_low = float(np.var(r_low_list, ddof=1))
    var_high = float(np.var(r_high_list, ddof=1))
    null_var = 1.0 / (n_ch - 1)
    return {
        "sigma": sigma,
        "n_trials": n_trials,
        "mean_rho1": float(np.mean(rho1_list)),
        "var_r_low": var_low,
        "var_r_high": var_high,
        "iid_null_var": null_var,
        "var_inflation": float(0.5 * (var_low + var_high) / null_var),
        "perm_fpr": float(perm_acc / n_trials),
        "circ_shift_fpr": float(circ_acc / n_trials),
        "phase_rand_fpr": float(phase_acc / n_trials),
    }


def _eval_mech_a_planted_power(n_trials: int, seed_base: int) -> dict:
    freqs = np.arange(1.0, 151.0, 1.0)
    n_ch = 24
    depth = np.linspace(0.0, 1.0, n_ch)
    frac_depth = 0.5
    low_prof = np.clip((depth - frac_depth) / (1.0 - frac_depth), 0.0, 1.0)[:, None]
    high_prof = np.clip((frac_depth - depth) / frac_depth, 0.0, 1.0)[:, None]
    perm_acc = 0
    circ_acc = 0
    phase_acc = 0
    for i in range(n_trials):
        rng = np.random.default_rng(seed_base + i)
        noise = np.exp(rng.normal(0.0, 0.12, size=(n_ch, freqs.size)))
        psd = (freqs[None, :] ** -1.5) * np.exp(
            0.9 * np.exp(-0.5 * ((freqs[None, :] - 18.0) / 4.0) ** 2) * low_prof
            + 0.9 * np.exp(-0.5 * ((freqs[None, :] - 80.0) / 15.0) ** 2) * high_prof
        ) * noise
        res = vflip_aperiodic_gi(psd, freqs, contact_spacing_um=100.0, n_permutations=400, rng=seed_base + i)
        if res.accepted:
            perm_acc += 1
        c_ok, _, _ = _circ_shift_p(res.low_profile, res.high_profile)
        if c_ok:
            circ_acc += 1
        p_ok, _, _ = _phase_rand_p(res.low_profile, res.high_profile, np.random.default_rng(seed_base + 5000 + i))
        if p_ok:
            phase_acc += 1
    return {
        "frac_depth": frac_depth,
        "n_trials": n_trials,
        "perm_tpr": float(perm_acc / n_trials),
        "circ_shift_tpr": float(circ_acc / n_trials),
        "phase_rand_tpr": float(phase_acc / n_trials),
    }


def _localize_from_excess(excess: np.ndarray, freqs: np.ndarray) -> float | None:
    low_mask = (freqs >= 8.0) & (freqs <= 30.0)
    high_mask = (freqs >= 50.0) & (freqs <= 150.0)
    L = np.mean(excess[:, low_mask], axis=1)
    H = np.mean(excess[:, high_mask], axis=1)
    contrast = _unit_range(H) - _unit_range(L)
    c_sup = min(int(np.argmax(L)), int(np.argmax(H)))
    c_deep = max(int(np.argmax(L)), int(np.argmax(H)))
    return _crossover_contact(contrast, c_sup, c_deep)


def _eval_mech_bc_depth(frac_depth: float, n_trials: int, seed_base: int) -> dict:
    freqs = np.arange(1.0, 151.0, 1.0)
    n_ch = 24
    depth = np.linspace(0.0, 1.0, n_ch)
    c_true = frac_depth * (n_ch - 1)
    low_prof = np.clip((depth - frac_depth) / max(1e-6, 1.0 - frac_depth), 0.0, 1.0)[:, None]
    high_prof = np.clip((frac_depth - depth) / max(1e-6, frac_depth), 0.0, 1.0)[:, None]
    true_ap_log = -1.5 * np.log10(freqs)[None, :]

    signal_only = (freqs[None, :] ** -1.5) * np.exp(
        0.9 * np.exp(-0.5 * ((freqs[None, :] - 18.0) / 4.0) ** 2) * low_prof
        + 0.9 * np.exp(-0.5 * ((freqs[None, :] - 80.0) / 15.0) ** 2) * high_prof
    )
    oracle_nl_cross = _localize_from_excess(np.log10(signal_only) - true_ap_log, freqs)
    res_est_nl = vflip_aperiodic_gi(signal_only, freqs, contact_spacing_um=100.0, n_permutations=400, rng=seed_base)

    oracle_noisy_errs = []
    est_noisy_all_errs = []
    full_noisy_errs = []
    accepted = 0
    rej_insuff = 0
    rej_nonopp = 0
    r_lows = []
    r_highs = []
    p_low_fail = 0
    p_high_fail = 0

    for i in range(n_trials):
        rng = np.random.default_rng(seed_base + i)
        noise = np.exp(rng.normal(0.0, 0.12, size=(n_ch, freqs.size)))
        psd = signal_only * noise
        c_on = _localize_from_excess(np.log10(psd) - true_ap_log, freqs)
        if c_on is not None:
            oracle_noisy_errs.append(c_on - c_true)

        est_excess, _, _ = aperiodic_excess_psd(psd, freqs)
        c_en = _localize_from_excess(est_excess, freqs)
        if c_en is not None:
            est_noisy_all_errs.append(c_en - c_true)

        res = vflip_aperiodic_gi(psd, freqs, contact_spacing_um=100.0, n_permutations=400, rng=seed_base + i)
        r_lows.append(res.low_depth_stat)
        r_highs.append(res.high_depth_stat)
        if res.p_low > 0.05:
            p_low_fail += 1
        if res.p_high > 0.05:
            p_high_fail += 1
        if res.accepted and res.crossover_contact is not None:
            accepted += 1
            full_noisy_errs.append(res.crossover_contact - c_true)
        elif res.rejection_reason == "insufficient_evidence":
            rej_insuff += 1
        elif res.rejection_reason == "non_opposing_gradients":
            rej_nonopp += 1

    est_noisy_all_mean = float(np.mean(est_noisy_all_errs))
    full_noisy_mean = float(np.mean(full_noisy_errs))
    return {
        "frac_depth": frac_depth,
        "c_true": c_true,
        "n_trials": n_trials,
        "oracle_noiseless_bias": float(oracle_nl_cross - c_true) if oracle_nl_cross is not None else float("nan"),
        "est_noiseless_bias": float(res_est_nl.crossover_contact - c_true) if res_est_nl.crossover_contact is not None else float("nan"),
        "oracle_noisy_mean_bias": float(np.mean(oracle_noisy_errs)),
        "est_noisy_all_mean_bias": est_noisy_all_mean,
        "full_noisy_mean_bias": full_noisy_mean,
        "selection_shift": float(full_noisy_mean - est_noisy_all_mean),
        "tpr": float(accepted / n_trials),
        "rej_insufficient_evidence": rej_insuff,
        "rej_non_opposing": rej_nonopp,
        "mean_r_low": float(np.mean(r_lows)),
        "mean_r_high": float(np.mean(r_highs)),
        "p_low_fail_rate": float(p_low_fail / n_trials),
        "p_high_fail_rate": float(p_high_fail / n_trials),
    }


def run_diagnosis() -> dict:
    t0 = time.perf_counter()
    sigmas = (0.0, 0.5, 1.0, 2.0, 3.0)
    depths = (0.2, 0.3, 0.5, 0.7, 0.8)
    ss = np.random.SeedSequence(DIAGNOSTIC_SEED_INT)
    kids = ss.spawn(len(sigmas) + len(depths) + 1)
    seeds_a = [int(c.generate_state(1, dtype=np.uint32)[0]) + 5_000_000_000 for c in kids[: len(sigmas)]]
    seeds_bc = [int(c.generate_state(1, dtype=np.uint32)[0]) + 5_000_000_000 for c in kids[len(sigmas) : len(sigmas) + len(depths)]]
    seed_pwr = int(kids[-1].generate_state(1, dtype=np.uint32)[0]) + 5_000_000_000

    with futures.ProcessPoolExecutor(max_workers=8) as pool:
        futs_a = [pool.submit(_eval_mech_a_sigma, s, 200, seeds_a[idx]) for idx, s in enumerate(sigmas)]
        futs_bc = [pool.submit(_eval_mech_bc_depth, d, 100, seeds_bc[idx]) for idx, d in enumerate(depths)]
        fut_pwr = pool.submit(_eval_mech_a_planted_power, 100, seed_pwr)
        mech_a_rows = [f.result() for f in futs_a]
        mech_bc_rows = [f.result() for f in futs_bc]
        planted_pwr = fut_pwr.result()

    elapsed = time.perf_counter() - t0
    shas = estimator_shas()
    raw = {
        "schema_version": 1,
        "diagnostic_seed_sequence": DIAGNOSTIC_SEED_HEX,
        "heldout_seed_sequence_excluded": "0x31A9E2",
        "estimator_modified": False,
        "estimator_sha256": shas,
        "environment": {
            "jnwb": jnwb.__version__,
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "python": platform.python_version(),
        },
        "elapsed_s": round(elapsed, 2),
        "mechanism_a_spatial_smoothing": mech_a_rows,
        "mechanism_a_planted_power_05": planted_pwr,
        "mechanism_bc_depth_decomposition": mech_bc_rows,
    }

    lines = [
        "# vFLIP-Aperiodic-GI mechanistic diagnosis",
        "",
        f"Generated by `python scripts/diagnose_vflip_aperiodic_mechanisms.py` using fresh diagnostic `SeedSequence({DIAGNOSTIC_SEED_HEX})` "
        f"(disjoint from development and held-out `0x31A9E2` streams; estimator unmodified, SHA-256 `{shas['vflip_aperiodic_gi_from_lfp'][:16]}`; {elapsed:.1f} s).",
        "",
        "All existing calibration qualifications remain preserved: `12.5%` held-out false acceptance under `smooth_random_profiles`, depth-dependent localization bias, and conditional edge sensitivity. No retuning was performed.",
        "",
        "## Mechanism A — Spatial smoothing breaks contact exchangeability (`smooth_random_profiles`)",
        "",
        "I.i.d. depth permutation assumes `Var(r) = 1 / (N - 1) = 0.0435` (`N = 24`). Gaussian smoothing across contacts induces spatial autocorrelation (increasing effective correlation length across contacts as sigma grows, with `rho_1` saturating near `0.53–0.62`), inflating `Var(r)` and Berger IUT FPR:",
        "",
        "| Sigma (contacts) | Mean rho_1 | Var(r_low) | Var(r_high) | Var inflation | Perm FPR | Circ-shift FPR | Phase-rand FPR |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in mech_a_rows:
        lines.append(
            f"| {r['sigma']:.1f} | {r['mean_rho1']:+.3f} | {r['var_r_low']:.4f} | {r['var_r_high']:.4f} | "
            f"{r['var_inflation']:.2f}x | {r['perm_fpr']:.3f} | {r['circ_shift_fpr']:.3f} | {r['phase_rand_fpr']:.3f} |"
        )
    lines += [
        "",
        f"Diagnostic specificity–power check on `frac_depth=0.5` planted crossover (`n=100`): "
        f"permutation TPR = `{planted_pwr['perm_tpr']:.3f}`, circular-shift TPR = `{planted_pwr['circ_shift_tpr']:.3f}`, "
        f"phase-randomized TPR = `{planted_pwr['phase_rand_tpr']:.3f}`. Excluding the 0-shift leaves `N - 1 = 23` "
        f"non-trivial shifts (`min p = 1 / 24 = 0.0417`), which still has low power on monotone ramps because cyclic "
        f"wrapping creates an artificial jump at the shaft boundary, while phase randomization preserves PSD autocorrelation "
        f"but discards boundary/ramp structure.",
        "",
        "## Mechanism B — Depth-dependent localization bias decomposition",
        "",
        "Decomposing the held-out localization biases (`+1.57` at `0.2`, `+1.28` at `0.3`, `-0.90` at `0.5`, `-2.45` at `0.7`, `-3.83` at `0.8`) relative to `Oracle noiseless` (`±0.26` at `0.2`/`0.8` from the localization rule itself; `Est noiseless` minus `Oracle noiseless` is `<= 0.003` contacts):",
        "1. **Oracle noisy (`Oracle noisy` minus `Oracle noiseless`):** Multiplicative noise produces a depth-independent negative offset (`-0.57` at `0.5`, consistent with unequal bin counts between the low and high bands) superposed on a center-ward component (`+0.22` at `0.2` vs `-0.87` at `0.8`).",
        "2. **Noisy aperiodic-fit variance (`Est noisy all` minus `Oracle noisy`):** Estimating the per-contact aperiodic baseline under multiplicative spectral noise amplifies excess variance on the flat plateau, accounting for the largest share of the center-ward shift.",
        "3. **Acceptance selection (`Full noisy (accepted)` minus `Est noisy all`):** Conditioning on `accepted=True` contributes a modest residual shift (`-0.13` to `+0.06` contacts).",
        "",
        "| Depth | True contact | Oracle noiseless | Est noiseless | Oracle noisy | Est noisy (all) | Full noisy (accepted) | Selection shift |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in mech_bc_rows:
        lines.append(
            f"| {r['frac_depth']:.1f} | {r['c_true']:.1f} | {r['oracle_noiseless_bias']:+.2f} | "
            f"{r['est_noiseless_bias']:+.2f} | {r['oracle_noisy_mean_bias']:+.2f} | "
            f"{r['est_noisy_all_mean_bias']:+.2f} | {r['full_noisy_mean_bias']:+.2f} | {r['selection_shift']:+.2f} |"
        )
    lines += [
        "",
        "## Mechanism C — Conditional sensitivity near shaft edges",
        "",
        "Because `vflip_aperiodic_gi` uses unweighted linear Pearson correlation `r(L, z)` and `r(H, z)` along depth, an off-center piecewise-linear hinge (`0.2` or `0.8`) leaves the shorter band flat across ~80% of the shaft, lowering `|r|` for that single band and making Berger's IUT (`max(p_low, p_high)`) fail primarily on the short-tail band:",
        "",
        "| Depth | TPR | Rej (insuff_evid) | Rej (non_opp) | Mean r_low | Mean r_high | p_low > 0.05 | p_high > 0.05 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in mech_bc_rows:
        lines.append(
            f"| {r['frac_depth']:.1f} | {r['tpr']:.3f} | {r['rej_insufficient_evidence']} | {r['rej_non_opposing']} | "
            f"{r['mean_r_low']:+.3f} | {r['mean_r_high']:+.3f} | {r['p_low_fail_rate']:.3f} | {r['p_high_fail_rate']:.3f} |"
        )
    lines.append("")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"{STEM}_raw.json").write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
    (OUT_DIR / f"{STEM}.md").write_text("\n".join(lines), encoding="utf-8")
    return raw


if __name__ == "__main__":
    raw = run_diagnosis()
    print(f"wrote {STEM}.md and {STEM}_raw.json in {raw['elapsed_s']} s")
