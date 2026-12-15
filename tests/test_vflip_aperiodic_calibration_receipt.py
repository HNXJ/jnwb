"""Receipt-currency and operating-characteristic checks for vflip_aperiodic_gi."""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from scripts import calibrate_vflip_aperiodic as cal  # noqa: E402

RAW_PATH = ROOT / "artifacts" / "benchmarks" / "calibration" / "vflip_aperiodic_calibration_raw.json"


def test_vflip_aperiodic_receipt_is_current_and_passes_controls() -> None:
    assert RAW_PATH.is_file(), f"missing receipt {RAW_PATH}"
    raw = json.loads(RAW_PATH.read_text(encoding="utf-8"))
    assert raw["estimator_sha256"] == cal.estimator_shas()
    assert raw.get("heldout_seed_sequence") == "0x31A9E2"
    assert raw.get("phase_rand_seed_sequence") == "0x5A7E01"
    for row in raw["phase_rand_null_rows"]:
        assert row["fpr"] <= 0.05, f"phase_randomization {row['family']} FPR {row['fpr']}"
    for row in raw["phase_rand_planted_rows"]:
        min_tpr = 0.50 if 0.3 <= row["frac_depth"] <= 0.7 else 0.30
        assert row["ap_tpr"] >= min_tpr, f"phase_randomization depth {row['frac_depth']} TPR {row['ap_tpr']}"
        assert row["max_invariance_diff"] < 1e-9

    for stream_name, null_key, planted_key in (
        ("in_sample", "null_rows", "planted_rows"),
        ("heldout", "heldout_null_rows", "heldout_planted_rows"),
    ):
        assert null_key in raw and planted_key in raw, f"missing {stream_name} stream in {RAW_PATH}"
        by_family = {row["family"]: row for row in raw[null_key]}
        for primary in (
            "white_noise",
            "ar_background",
            "gain_and_tilt_null",
            "gamma_only_ramp",
            "beta_only_ramp",
            "parallel_bands",
            "neuropixels_null",
        ):
            assert by_family[primary]["fpr"] <= 0.08, (
                f"{stream_name} {primary} FPR too high: {by_family[primary]}"
            )
        assert by_family["smooth_random_profiles"]["fpr"] <= 0.25

        for row in raw[planted_key]:
            min_tpr = 0.65 if row["frac_depth"] <= 0.2 else 0.90
            assert row["ap_tpr"] >= min_tpr, (
                f"{stream_name} low TPR at depth {row['frac_depth']}: {row}"
            )
            assert row["max_invariance_diff"] < 1e-9
