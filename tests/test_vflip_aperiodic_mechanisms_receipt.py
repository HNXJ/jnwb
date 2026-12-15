"""Receipt checks for the vFLIP-Aperiodic-GI mechanistic diagnosis."""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from scripts import calibrate_vflip_aperiodic as cal  # noqa: E402

RAW_PATH = ROOT / "artifacts" / "evidence" / "0.3.0" / "vflip_aperiodic_mechanisms_raw.json"


def test_vflip_aperiodic_mechanisms_receipt_is_current_and_disjoint() -> None:
    assert (ROOT / "scripts" / "diagnose_vflip_aperiodic_mechanisms.py").is_file()
    assert RAW_PATH.is_file(), f"missing receipt {RAW_PATH}"
    raw = json.loads(RAW_PATH.read_text(encoding="utf-8"))
    assert raw["diagnostic_seed_sequence"] == "0xD1A601"
    assert raw["heldout_seed_sequence_excluded"] == "0x31A9E2"
    assert raw["estimator_modified"] is False
    assert raw["estimator_sha256"] == cal.estimator_shas()

    mech_a = raw["mechanism_a_spatial_smoothing"]
    assert len(mech_a) == 5
    assert mech_a[0]["sigma"] == 0.0
    assert mech_a[-1]["sigma"] == 3.0
    assert mech_a[-1]["mean_rho1"] > mech_a[0]["mean_rho1"] + 0.3
    assert mech_a[-1]["var_inflation"] > mech_a[0]["var_inflation"] * 2.0

    mech_bc = raw["mechanism_bc_depth_decomposition"]
    assert [r["frac_depth"] for r in mech_bc] == [0.2, 0.3, 0.5, 0.7, 0.8]
    assert mech_bc[0]["full_noisy_mean_bias"] > 0.5
    assert mech_bc[-1]["full_noisy_mean_bias"] < -1.0
