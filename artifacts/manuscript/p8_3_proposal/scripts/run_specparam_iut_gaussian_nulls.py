#!/usr/bin/env python3
"""Controlled specparam+IUT(phase) ablation on Gaussian single-band nulls
(matching the Gaussian peak widths sigma=15/4 Hz and amplitude 0.9 used in
planted crossovers; laminar_composite_null_audit_v036.json used amplitude 1.2
for gaussian_*_only_ramp), isolating aperiodic estimator
(IRLS vs specparam(2-12) vs specparam(2-40)) with IUT(phase_randomization) fixed.

Does NOT overwrite specparam_iut_ablation_v036.json.
Fresh seeds: 590000 + fam_idx*1000 + s (n=100, n_perm=400).
Uses /home/hamm/.cache/claude-tmp/venv-specparam/bin/python.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
from scipy import stats
import specparam

REPO = Path(__file__).resolve().parents[4]
V036_SRC = Path("/home/hamm/.cache/claude-tmp/jnwb_v036_src")
if V036_SRC.is_dir():
    sys.path.insert(0, str(V036_SRC))
import jnwb  # noqa: E402
from jnwb.laminar._vflip_aperiodic import aperiodic_excess_psd  # noqa: E402

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
from run_specparam_iut_ablation import _cp_ci, _phase_rand_iut, _specparam_log_excess  # noqa: E402

OUT_JSON = REPO / "artifacts/manuscript/p8_3_proposal/results/specparam_iut_gaussian_nulls_v036.json"
ALPHA = 0.05
N_PERM = 400
N_NULL = 100


def _gen_gaussian_null(fam: str, rng: np.random.Generator, freqs: np.ndarray, n_ch: int = 24) -> np.ndarray:
    z = np.linspace(0.0, 1.0, n_ch)
    g80 = np.exp(-0.5 * ((freqs - 80.0) / 15.0) ** 2)[None, :]
    g18 = np.exp(-0.5 * ((freqs - 18.0) / 4.0) ** 2)[None, :]
    base = np.exp(-1.5 * np.log(freqs)[None, :] + rng.normal(0.0, 0.06, size=(n_ch, freqs.size)))
    if fam == "gaussian_gamma_only_ramp":
        return base * np.exp(0.9 * (1.0 - z)[:, None] * g80)
    if fam == "gaussian_beta_only_ramp":
        return base * np.exp(0.9 * z[:, None] * g18)
    raise ValueError(fam)


def main() -> int:
    assert jnwb.__version__ == "0.3.6", jnwb.__version__
    t0 = time.time()
    freqs = np.arange(1.0, 151.0, 1.0)
    families = ["gaussian_gamma_only_ramp", "gaussian_beta_only_ramp"]
    null_rows = []
    for f_idx, fam in enumerate(families):
        acc = {"irls_iut_phase": 0, "sp12_iut_phase": 0, "sp40_iut_phase": 0}
        fb_tot = {"sp12": 0, "sp40": 0}
        for s in range(N_NULL):
            seed = 590000 + f_idx * 1000 + s
            psd = _gen_gaussian_null(fam, np.random.default_rng(seed), freqs)
            exc_i, _, _ = aperiodic_excess_psd(psd, freqs, fit_band_hz=(4.0, 150.0))
            exc_12, fb12 = _specparam_log_excess(psd, freqs, 12.0)
            exc_40, fb40 = _specparam_log_excess(psd, freqs, 40.0)
            fb_tot["sp12"] += fb12
            fb_tot["sp40"] += fb40
            acc["irls_iut_phase"] += int(_phase_rand_iut(exc_i, freqs, N_PERM, seed)[0])
            acc["sp12_iut_phase"] += int(_phase_rand_iut(exc_12, freqs, N_PERM, seed)[0])
            acc["sp40_iut_phase"] += int(_phase_rand_iut(exc_40, freqs, N_PERM, seed)[0])
        null_rows.append({
            "family": fam,
            "n": N_NULL,
            "fpr": {m: {"k": acc[m], "rate": acc[m] / N_NULL, "ci95": _cp_ci(acc[m], N_NULL)} for m in acc},
            "n_fallback_contacts": fb_tot,
        })
        print(
            f"null {fam:32s}: irls={acc['irls_iut_phase']/N_NULL:.2f} "
            f"sp12={acc['sp12_iut_phase']/N_NULL:.2f} sp40={acc['sp40_iut_phase']/N_NULL:.2f}",
            flush=True,
        )

    payload = {
        "schema": "jnwb.p8_4.specparam_iut_gaussian_nulls.v1",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "jnwb_version": jnwb.__version__,
        "specparam_version": getattr(specparam, "__version__", "unknown"),
        "alpha": ALPHA,
        "n_perm": N_PERM,
        "elapsed_s": round(time.time() - t0, 2),
        "null_rows": null_rows,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON} in {payload['elapsed_s']} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
