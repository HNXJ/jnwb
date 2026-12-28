"""Tests for deterministic multi-stage unit/session census provenance receipts."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from jnwb.unit_quality import (
    unit_census_receipt,
    verify_unit_census_receipt,
)


def _sample_units() -> pd.DataFrame:
    return pd.DataFrame({
        "session_id": ["s1", "s1", "s1", "s1", "s2", "s2", "s2", "s2"],
        "area": ["V1", "V1", "V4", "V4", "V1", "V1", "V4", "V4"],
        "is_valid_contact": [True, True, True, False, True, True, False, True],
        "is_good_quality": [True, False, True, True, True, True, False, False],
        "has_presence": [True, True, False, True, True, True, True, True],
    })


def test_unit_census_receipt_conservation_and_stratification():
    df = _sample_units()
    stages = [
        ("valid_contact", df["is_valid_contact"].to_numpy()),
        ("good_quality", df["is_good_quality"].to_numpy()),
        ("presence", df["has_presence"].to_numpy()),
    ]
    rec = unit_census_receipt(
        df, stages, session_col="session_id", area_col="area", metadata={"cohort": "synth"},
    )
    assert rec["n_raw"] == 8
    assert rec["n_final"] == 3
    assert rec["total_excluded"] == 5
    assert rec["n_raw"] == rec["n_final"] + sum(s["n_excluded"] for s in rec["stages"])

    assert [(s["name"], s["n_in"], s["n_kept"], s["n_excluded"]) for s in rec["stages"]] == [
        ("valid_contact", 8, 6, 2),
        ("good_quality", 6, 4, 2),
        ("presence", 4, 3, 1),
    ]
    assert rec["stages"][0]["exclusion_fraction"] == pytest.approx(2 / 8)
    assert rec["by_session"] == [
        {"session_id": "s1", "n_raw": 4, "n_final": 1, "total_excluded": 3},
        {"session_id": "s2", "n_raw": 4, "n_final": 2, "total_excluded": 2},
    ]
    assert len(rec["by_session_area"]) == 4
    assert rec["metadata"] == {"cohort": "synth"}


def test_unit_census_receipt_json_roundtrip_and_hash_integrity():
    df = _sample_units()
    stages = [("valid_contact", df["is_valid_contact"].to_numpy())]
    rec1 = unit_census_receipt(df, stages, session_col="session_id")
    rec2 = unit_census_receipt(df, stages, session_col="session_id")
    assert rec1["payload_sha256"] == rec2["payload_sha256"]
    assert verify_unit_census_receipt(rec1)

    roundtrip = json.loads(json.dumps(rec1, sort_keys=True, separators=(",", ":")))
    assert roundtrip == rec1
    assert verify_unit_census_receipt(roundtrip)

    tampered = dict(roundtrip)
    tampered["n_final"] = 999
    assert not verify_unit_census_receipt(tampered)


def test_unit_census_receipt_refuses_invalid_inputs():
    df = _sample_units()
    with pytest.raises(ValueError, match="DataFrame"):
        unit_census_receipt([1, 2, 3], [("s", [True, True, True])])  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="duplicate"):
        unit_census_receipt(df, [
            ("valid", df["is_valid_contact"].to_numpy()),
            ("valid", df["is_good_quality"].to_numpy()),
        ])

    with pytest.raises(ValueError, match="length"):
        unit_census_receipt(df, [("bad_len", np.array([True, False]))])

    with pytest.raises(ValueError, match="boolean"):
        unit_census_receipt(df, [("nan_mask", np.array([True, np.nan, True, True, True, True, True, True]))])

    with pytest.raises(ValueError, match="session_col"):
        unit_census_receipt(df, [("valid", df["is_valid_contact"].to_numpy())], session_col="missing")

    with pytest.raises(ValueError, match="area_col"):
        unit_census_receipt(df, [("valid", df["is_valid_contact"].to_numpy())], area_col="missing")
