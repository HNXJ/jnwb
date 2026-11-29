"""The vFLIP2 receipts are current: each names the producer, the inputs and the output it was written from,
and the bytes on disk still match. Numerical correctness is a separate check (the recomputation the
release runs, and the frozen oracle below). This file checks identity and completeness only.

Each receipt's payload (everything except its provenance block) is hashed, so a change to any recorded value,
including the nuisance sweeps, fails the test. The recovery receipt's probe set is checked whole, not by its
two smoke probes; the frozen oracle is checked at every depth. The depth 8 and 23 test in
test_vflip2_recovery.py is partial by design.
"""

from __future__ import annotations

import concurrent.futures as futures
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))  # needed: the installed-wheel run clears pythonpath

from scripts import vflip2_nuisance as nui  # noqa: E402
from scripts import vflip2_recovery as rec  # noqa: E402


def _recovery() -> dict:
    return json.loads(rec.JSON_PATH.read_text(encoding="utf-8"))


def _nuisance() -> dict:
    return json.loads(nui.EVIDENCE_JSON.read_text(encoding="utf-8"))


def _payload(doc: dict) -> dict:
    return {k: v for k, v in doc.items() if k != "provenance"}


def test_recovery_receipt_names_the_producer_oracle_probes_and_markdown_it_was_written_from():
    doc = _recovery()
    prov = doc.get("provenance")
    assert prov, "the recovery receipt records no provenance"
    assert prov["producer_sha256"] == rec.sha256_of(ROOT / "scripts" / "vflip2_recovery.py")
    assert prov["dependencies"] == {rel: rec.sha256_of(ROOT / rel) for rel in rec.DEPENDENCY_FILES}, (
        "the recovery receipt was produced through other jnwb modules")
    assert prov["oracle_sha256"] == rec.sha256_of(rec.ORACLE_PATH)
    assert prov["probes_sha256"] == rec.canonical_sha256(doc["probes"])
    assert prov["payload_sha256"] == rec.canonical_sha256(_payload(doc)), (
        "a recorded value of the recovery receipt changed after it was written")
    assert prov["md_sha256"] == rec.sha256_of(rec.MD_PATH)
    oracle = json.loads(rec.ORACLE_PATH.read_text(encoding="utf-8"))
    assert doc["entropy"] == rec.ENTROPY, "the recovery receipt was produced from another SeedSequence entropy"
    assert doc["frozen_count"] == oracle["frozen_count"], "the recovery receipt was produced at other frozen counts"


def test_recovery_probe_set_is_the_complete_declared_set():
    """Each kind holds every probe its declared child range names, in order: the whole set, not two smoke
    probes. Numerical recomputation of the set is the release step's check, and it is not run here."""
    doc = _recovery()
    n = doc["n"]
    assert n == rec.N_PROBES, (n, rec.N_PROBES)
    measured = range(rec.CHILD_MEASURED, rec.CHILD_MEASURED + n)
    declared = {
        "control": range(rec.CHILD_CONTROL, rec.CHILD_MEASURED),
        "primary": measured,
        "null": measured,
        "reversal": measured,
        "grid": range(rec.CHILD_GRID, rec.CHILD_GRID + n),
    }
    assert set(doc["probes"]) == set(declared), sorted(doc["probes"])
    for kind, kids in declared.items():
        assert [p["child"] for p in doc["probes"][kind]] == list(kids), kind


def test_nuisance_receipt_binds_the_recovery_receipt_and_markdown_it_reproduced():
    doc = _nuisance()
    prov = doc.get("provenance")
    assert prov, "the nuisance receipt records no provenance"
    assert prov["producer_sha256"] == rec.sha256_of(ROOT / "scripts" / "vflip2_nuisance.py")
    assert prov["dependencies"] == {
        "scripts/vflip2_recovery.py": rec.sha256_of(ROOT / "scripts" / "vflip2_recovery.py"),
        **{rel: rec.sha256_of(ROOT / rel) for rel in rec.DEPENDENCY_FILES},
    }, "the nuisance receipt was produced through other code"
    assert prov["recovery_sha256"] == rec.sha256_of(rec.JSON_PATH), (
        "the nuisance receipt was reproduced against a different recovery receipt")
    assert prov["payload_sha256"] == rec.canonical_sha256(_payload(doc)), (
        "a recorded value of the nuisance receipt changed after it was written, sweeps included")
    assert prov["md_sha256"] == rec.sha256_of(nui.EVIDENCE_MD)
    assert doc["entropy"] == rec.ENTROPY, "the nuisance receipt was reproduced from another SeedSequence entropy"
    assert doc["n"] == nui.N_PROBES, (doc["n"], nui.N_PROBES)
    assert doc["sweeps"], "the nuisance receipt holds no sweep"
    rep = doc["reproduction"]
    assert rep["ok"] and set(rep["mismatch"]) == {"accepted", "window", "child_and_depth", "omega", "zhat"}, rep
    assert not any(rep["mismatch"].values()), rep
    assert rep["recovery_file"] == rec.JSON_PATH.name
    recovery_null = sum(1 for p in _recovery()["probes"]["null"] if p["accepted"])
    assert rep["recovery_k"] == recovery_null, (rep["recovery_k"], recovery_null)
    assert rep["k"] == rep["recovery_k"], (rep["k"], rep["recovery_k"])


def test_the_frozen_oracle_verifies_at_every_depth_not_only_two():
    """The complete check: every frozen depth's window table, for s1, s2 and the control, rederived from the
    stored PSD and compared with plain numpy. 16 depths, 80 tables; each table must examine rows, so an
    empty table fails. Partial coverage is test_vflip2_recovery.py's depth 8 and 23 test, which this
    supersedes for completeness."""
    oracle = json.loads(rec.ORACLE_PATH.read_text(encoding="utf-8"))
    depths = [str(z) for z in range(rec.Z0_FIRST, rec.Z0_FIRST + rec.N_Z0)]
    for kind in rec.KINDS:
        assert sorted(oracle["psd"][kind], key=int) == depths, (kind, sorted(oracle["psd"][kind], key=int))
    assert sorted(oracle["control_oracle"]["psd"], key=int) == depths, "the control oracle lacks depths"
    with futures.ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        assert rec.verify_frozen(rec.ORACLE_PATH, pool) == 0
