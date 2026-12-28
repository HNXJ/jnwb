"""The vFLIP2 receipts are current: each names the producer, the inputs and the output it was written from,
and the bytes on disk still match. Numerical correctness is a separate check: the receipts are recomputed by
hand (`scripts/vflip2_recovery.py --oracle-file ...` and `scripts/vflip2_nuisance.py --write`), and no release
gate runs either script. This file checks identity and completeness only.

Limit: an edit that changes a receipt's values and rewrites its own provenance hashes (and, for the nuisance
receipt, the recovery receipt's hash too) in the same change passes every test here. Such an edit is visible
only in the commit that makes it.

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

import numpy as np
import pytest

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
    assert prov["producer"] == "scripts/vflip2_recovery.py" and prov["oracle"] == "artifacts/evidence/0.2.13/vflip2_oracle.json"
    assert prov["dependencies"] == {"jnwb": rec.dependency_sha256()}, (
        "the recovery receipt was produced through another jnwb package")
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
    assert prov["producer"] == "scripts/vflip2_nuisance.py" and prov["recovery"] == "artifacts/evidence/0.2.13/vflip2_recovery.json"
    assert prov["dependencies"] == {
        "scripts/vflip2_recovery.py": rec.sha256_of(ROOT / "scripts" / "vflip2_recovery.py"),
        "scripts/__init__.py": rec.sha256_of(ROOT / "scripts" / "__init__.py"),
        "jnwb": rec.dependency_sha256(),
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


def test_the_package_digest_is_deterministic_and_changes_on_add_edit_rename_and_remove(tmp_path):
    """The receipts' package digest covers paths and bytes of every jnwb module, so each kind of change moves
    it; __pycache__ is not part of the package and does not move it."""
    root = tmp_path / "tree"
    (root / "jnwb" / "sub").mkdir(parents=True)
    (root / "jnwb" / "__init__.py").write_text("A = 1\n", encoding="utf-8")
    (root / "jnwb" / "a.py").write_text("B = 2\n", encoding="utf-8")
    (root / "jnwb" / "sub" / "b.py").write_text("C = 3\n", encoding="utf-8")
    base = rec.dependency_sha256(root)
    assert base == rec.dependency_sha256(root), "the digest is not deterministic"
    assert base["files"] == 3, base
    seen = [base["sha256"]]

    def moved(label):
        digest = rec.dependency_sha256(root)["sha256"]
        assert digest not in seen, f"{label} left the digest at an earlier state"
        seen.append(digest)

    (root / "jnwb" / "new.py").write_text("D = 4\n", encoding="utf-8")
    moved("add")
    (root / "jnwb" / "a.py").write_text("B = 5\n", encoding="utf-8")
    moved("edit")
    (root / "jnwb" / "a.py").rename(root / "jnwb" / "renamed.py")
    moved("rename")
    (root / "jnwb" / "sub" / "b.py").unlink()
    moved("remove")
    cache = root / "jnwb" / "__pycache__"
    cache.mkdir()
    (cache / "x.py").write_text("junk = 0\n", encoding="utf-8")
    after = rec.dependency_sha256(root)
    assert after["sha256"] == seen[-1] and after["files"] == 3, after


def test_the_package_digest_refuses_a_symlink_under_the_package(tmp_path):
    """rglob does not follow a symlinked directory, so the .py files behind one would sit outside the digest.
    The digest refuses a symlink under jnwb/ rather than reading it as absent."""
    if os.name == "nt":
        pytest.skip("creating a symlink needs privilege on Windows")
    root = tmp_path / "tree"
    (root / "jnwb").mkdir(parents=True)
    (root / "jnwb" / "__init__.py").write_text("A = 1\n", encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "hidden.py").write_text("B = 2\n", encoding="utf-8")
    os.symlink(elsewhere, root / "jnwb" / "linked")
    with pytest.raises(ValueError, match="symlink"):
        rec.dependency_sha256(root)


def test_the_package_digest_counts_a_checkout_under_a_pycache_directory(tmp_path):
    """__pycache__ is excluded inside the package only: a checkout whose own path holds that name still counts."""
    root = tmp_path / "__pycache__" / "tree"
    (root / "jnwb").mkdir(parents=True)
    (root / "jnwb" / "a.py").write_text("A = 1\n", encoding="utf-8")
    (root / "jnwb" / "b.py").write_text("B = 2\n", encoding="utf-8")
    assert rec.dependency_sha256(root)["files"] == 2


def test_the_provenance_blocks_hold_exactly_the_recorded_keys():
    """A key added to or dropped from a provenance block is a change the payload hash does not see."""
    assert set(_recovery()["provenance"]) == {
        "producer", "producer_sha256", "oracle", "oracle_sha256", "oracle_source", "probes_sha256",
        "md_sha256", "payload_sha256", "dependencies"}
    assert set(_nuisance()["provenance"]) == {
        "producer", "producer_sha256", "recovery", "recovery_sha256", "md_sha256", "payload_sha256",
        "dependencies"}


def _tree(tmp_path: pathlib.Path) -> pathlib.Path:
    root = tmp_path / "tree"
    (root / "jnwb").mkdir(parents=True)
    (root / "jnwb" / "__init__.py").write_text("A = 1\n", encoding="utf-8")
    return root


def test_the_package_digest_refuses_a_symlink_to_a_file_under_the_package(tmp_path):
    """A symlinked module is a .py entry the digest would hash through the link, so it is refused too."""
    if os.name == "nt":
        pytest.skip("creating a symlink needs privilege on Windows")
    root = _tree(tmp_path)
    target = tmp_path / "elsewhere.py"
    target.write_text("B = 2\n", encoding="utf-8")
    os.symlink(target, root / "jnwb" / "linked.py")
    with pytest.raises(ValueError, match="symlink"):
        rec.dependency_sha256(root)


def test_the_package_digest_refuses_a_package_root_that_is_a_symlink(tmp_path):
    """rglob follows a symlinked package root, so the modules it reaches would be hashed under the wrong tree."""
    if os.name == "nt":
        pytest.skip("creating a symlink needs privilege on Windows")
    root = tmp_path / "tree"
    root.mkdir()
    real = tmp_path / "real_package"
    real.mkdir()
    (real / "__init__.py").write_text("A = 1\n", encoding="utf-8")
    os.symlink(real, root / "jnwb")
    with pytest.raises(ValueError, match="symlink"):
        rec.dependency_sha256(root)


def test_the_package_digest_refuses_a_directory_named_like_a_module(tmp_path):
    """A directory named x.py is not a module: the digest refuses it with a message, not an IsADirectoryError."""
    root = _tree(tmp_path)
    (root / "jnwb" / "odd.py").mkdir()
    with pytest.raises(ValueError, match="not a regular file"):
        rec.dependency_sha256(root)


def test_the_package_digest_refuses_a_package_with_no_module(tmp_path):
    """An empty package would digest to a fixed value that binds nothing: refused."""
    root = tmp_path / "tree"
    (root / "jnwb").mkdir(parents=True)
    with pytest.raises(ValueError, match="no .py module"):
        rec.dependency_sha256(root)


def test_a_table_that_examines_no_window_counts_as_differing():
    """verify_job counts an empty table, and a table with no good window, as differing (never agreeing).
    Planted PSDs: one row gives an empty table; seven rows give one table with no good window. Both must
    report one differing table; the real oracle depth below is the negative control."""
    z0 = rec.Z0_FIRST
    freqs = 1.0 + 0.5 * np.arange(300)
    for n_rows, want_rows in ((1, 0), (7, 1)):
        psd = np.ones((n_rows, freqs.size))
        helper = rec.window_table(psd, freqs, rec.low_weight_for(z0))
        assert len(helper) == want_rows, (n_rows, len(helper))
        assert not any(row["good"] for row in helper), n_rows
        assert rec.verify_job(("s1", z0, psd, freqs, False)) == ("s1", z0, 1, 1), n_rows


def test_a_real_oracle_depth_counts_as_agreeing_not_only_a_planted_table():
    """The negative control for the test above: one frozen depth's table is rederived and agrees."""
    oracle = json.loads(rec.ORACLE_PATH.read_text(encoding="utf-8"))
    z0 = rec.Z0_FIRST
    freqs = np.array(oracle["freqs"]["s1"], dtype=float)
    psd = np.array(oracle["psd"]["s1"][str(z0)]["psd"], dtype=float)
    assert rec.verify_job(("s1", z0, psd, freqs, False)) == ("s1", z0, 1, 0)


def test_write_refuses_an_oracle_file_off_the_canonical_path(tmp_path):
    """--write with --oracle-file at another path is refused by the parser (exit code 2)."""
    other = tmp_path / "other_oracle.json"
    other.write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit) as refused:
        rec.main(["--write", "--oracle-file", str(other)])
    assert refused.value.code == 2


def test_recovery_receipt_records_oracle_source_and_skill_safeguard_matches():
    """The recovery receipt records whether the oracle was loaded with --oracle-file or built,
    and safeguard 6 of jnwb-sim-benchmark describes loading rather than rebuilding."""
    prov = _recovery()["provenance"]
    assert prov.get("oracle_source") == "loaded (--oracle-file)"
    skill_text = (ROOT / "artifacts" / "skills" / "jnwb-sim-benchmark" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    safeguard = [line for line in skill_text.splitlines() if line.startswith("6. **Frozen oracle:**")]
    assert len(safeguard) == 1
    assert "loads" in safeguard[0].lower()
    assert "reproduce the frozen oracle identically" not in safeguard[0].lower()
