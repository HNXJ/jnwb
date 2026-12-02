"""The pooled laminar contrast calibration receipts are current and record the fixed design.

`scripts/calibrate_pooled_laminar_contrast.py` writes the reference diagnostic
(`--reference-diagnostic --write`) and then the receipt
`artifacts/benchmarks/calibration/pooled_laminar_contrast_0.2.18_raw.json` (`--write`); rerun them
when a check here fails. The stopped receipt of the first procedure stays unchanged.
"""

import hashlib
import importlib.util
import json
import pathlib

import jnwb

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "calibrate_pooled_laminar_contrast.py"


def _script():
    spec = importlib.util.spec_from_file_location("calibrate_pooled_laminar_contrast", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CAL = _script()


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_receipt_was_generated_from_the_current_estimators():
    raw = _json(CAL.OUT)
    assert raw["estimator_sha256"] == CAL.estimator_shas(), (
        "an estimator changed since the receipt was generated; rerun the script with --write"
    )
    assert CAL.OUT.name == "pooled_laminar_contrast_0.2.18_raw.json"
    assert raw["release"] == CAL.RELEASE == "0.2.18"
    assert raw["declared_version"] == jnwb.__version__, (
        "the receipt was generated under another declared version; rerun the script"
    )


def test_receipt_records_the_fixed_design_and_bounds():
    design = _json(CAL.OUT)["design"]
    assert design == CAL.design()
    assert (design["delta"], design["tau"]) == (0.448, 0.2)
    assert (design["n_units"], design["n_bins"], design["n_trials"]) == (16, 32, 40)
    assert (design["n_shuffles"], design["n_runs"], design["alpha"]) == (10_000, 1000, 0.05)
    bounds = design["bounds"]
    assert (bounds["false_positive_max"], bounds["off_support_max"]) == (62, 62)
    assert (bounds["prevalence_power_min"], bounds["reference_power_min"]) == (679, 700)
    assert design["entropy"]["library"] == hex(0xA6021801)


def test_the_stopped_receipt_is_unchanged_and_supplies_the_reference():
    raw = _json(CAL.OUT)
    assert _sha(CAL.STOPPED) == CAL.STOPPED_SHA256
    stopped = _json(CAL.STOPPED)
    assert stopped["verdict"] == "stopped: reference" and stopped["library"] is None
    assert raw["reference"] == stopped["reference"]
    assert raw["reference_evidence"]["stopped"]["sha256"] == CAL.STOPPED_SHA256


def test_the_reference_diagnostic_is_the_accepted_one_and_bound_by_hash():
    raw = _json(CAL.OUT)
    diag = _json(CAL.DIAGNOSTIC)
    assert diag["verdict"] == "reproduced"
    assert diag["design"] == CAL.design()
    d = diag["diagnostic"]
    assert (d["entropy"], d["runs"]) == (hex(0xD1A60218), 10_000)
    assert {a: d["arms"][a]["false_positives"] for a in CAL.DIAGNOSTIC_ARMS} == {
        "units_null": 493, "trials_null": 512}
    for arm in CAL.DIAGNOSTIC_ARMS:
        low, high = d["arms"][arm]["ci95"]
        assert low < d["arms"][arm]["rate"] < high
    assert raw["reference_evidence"]["diagnostic"]["sha256"] == _sha(CAL.DIAGNOSTIC)


def test_every_check_passed_and_each_test_was_counted():
    raw = _json(CAL.OUT)
    assert raw["procedure"] == 2
    assert raw["verdict"] == "pass"
    checks = raw["checks"]
    assert checks and all(c["pass"] for c in checks)
    # 2 reference power checks; per null arm 2 false-positive checks; per shift arm 2 off-support and 2 power.
    assert len(checks) == 2 + 2 * 2 + 2 * 4
    # The stored checks are what the script's rules give on the stored counts.
    recomputed = CAL.reference_power_checks(raw["reference"]) + CAL.library_checks(raw["library"], raw["reference"])
    assert checks == recomputed
    assert set(CAL.ARMS) == {"units_null", "trials_null", "units_shift", "trials_shift"}
    for arm in CAL.ARMS:
        assert set(raw["library"][arm]) == {"magnitude", "prevalence"}
        assert set(raw["reference"][arm]) == {"magnitude"}


def test_the_relative_bound_is_22_at_the_design_rate():
    assert CAL.relative_bound(900, 1000) == 22
