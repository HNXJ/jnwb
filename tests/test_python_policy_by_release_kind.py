"""Gate 8 by release kind (2026-11-28 amendment of the 2026-09-09 rule).

A minor release (``X.Y.Z`` with ``Z > 0``) must test the declared floor and the newest declared
version (jnwb: 3.12 and 3.15). A major release (``X.Y.0``) must test every claimed version. A version
the gate cannot read is held to the major rule. Each case builds a scratch tree with its version,
CI matrix and install prose set, then reads the verdict of ``check_python_floor_consistency``.
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath

from scripts.harness_gate import check_python_floor_consistency  # noqa: E402

ALL = ("3.12", "3.13", "3.14", "3.15")
MINOR = ("3.12", "3.15")
COPIED = (
    "pyproject.toml",
    ".readthedocs.yaml",
    "README.md",
    "docs/install.md",
    "jnwb/__init__.py",
)


def _join(versions: tuple) -> str:
    return ", ".join(versions[:-1]) + " and " + versions[-1] if len(versions) > 2 else " and ".join(versions)


def _tree(root: Path, version: str, matrix: tuple, oses: tuple = ("ubuntu-latest",),
          excluded: tuple = (), runs_on: str = "${{ matrix.os }}", extra: str = "") -> Path:
    for rel in COPIED:
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / rel, target)
    init = root / "jnwb" / "__init__.py"
    init.write_text(
        re.sub(r"__version__\s*=\s*['\"][^'\"]*['\"]", f"__version__ = '{version}'",
               init.read_text(encoding="utf-8"), count=1),
        encoding="utf-8",
    )
    workflow = root / ".github" / "workflows" / "workflow.yml"
    workflow.parent.mkdir(parents=True, exist_ok=True)
    listed = ", ".join(f'"{v}"' for v in matrix)
    os_listed = ", ".join(f'"{o}"' for o in oses)
    exclude_block = "".join(
        f'          - os: "{o}"\n            python-version: "{v}"\n' for o, v in excluded
    )
    workflow.write_text(
        "jobs:\n  test:\n"
        f"    runs-on: {runs_on}\n"
        "    strategy:\n      matrix:\n"
        f"        os: [ {os_listed} ]\n"
        f"        python-version: [ {listed} ]\n"
        + (f"        exclude:\n{exclude_block}" if excluded else "")
        + extra,
        encoding="utf-8",
    )
    for rel in ("README.md", "docs/install.md"):
        page = root / rel
        page.write_text(
            re.sub(r"Tested in CI on [\d., and]+\d", f"Tested in CI on {_join(matrix)}",
                   page.read_text(encoding="utf-8")),
            encoding="utf-8",
        )
    return root


def _ci_verdicts(root: Path, version: str, matrix: tuple, **shape) -> list:
    return check_python_floor_consistency(_tree(root, version, matrix, **shape))


def test_a_windows_leg_is_refused(tmp_path):
    """The CI matrix runs Ubuntu only (2026-11-28): a Windows leg is refused at any release kind."""
    violations = _ci_verdicts(tmp_path, "0.2.17", MINOR, oses=("ubuntu-latest", "windows-latest"))
    assert any("PYTHON_CI_OS" in v and "windows-latest" in v for v in violations), violations


def test_a_minor_release_needs_the_floor_and_3_15_on_ubuntu(tmp_path):
    """Excluding Ubuntu 3.15 leaves no Ubuntu leg for the newest version: a minor release is refused."""
    violations = _ci_verdicts(tmp_path, "0.2.17", MINOR, excluded=(("ubuntu-latest", "3.15"),))
    assert any("PYTHON_CI_UNTESTED" in v and "3.15" in v for v in violations), violations


def test_a_minor_release_needs_3_15_on_ubuntu_not_on_another_runner(tmp_path):
    """An include adds a 3.15 leg on Windows, and Ubuntu's 3.15 is excluded: the Windows leg is no
    Ubuntu 3.15, so the minor release is refused. Reading every runner's versions would pass it."""
    windows_3_15 = '        include:\n          - os: "windows-latest"\n            python-version: "3.15"\n'
    violations = _ci_verdicts(tmp_path, "0.2.17", MINOR, excluded=(("ubuntu-latest", "3.15"),),
                              extra=windows_3_15)
    assert any("PYTHON_CI_UNTESTED" in v and "3.15" in v for v in violations), violations


def test_an_include_that_adds_a_windows_leg_is_refused(tmp_path):
    """An include entry is a leg or augments one, so a Windows include is a Windows leg."""
    windows = '        include:\n          - os: "windows-latest"\n            python-version: "3.12"\n'
    violations = _ci_verdicts(tmp_path, "0.2.17", MINOR, extra=windows)
    assert any("PYTHON_CI_OS" in v and "windows-latest" in v for v in violations), violations


def test_an_include_that_names_no_python_version_is_refused(tmp_path):
    """An include with no python-version cannot be placed by version, so it is refused, not skipped."""
    macos = '        include:\n          - os: "macos-latest"\n            figures: compared\n'
    violations = _ci_verdicts(tmp_path, "0.2.17", MINOR, extra=macos)
    assert any("PYTHON_CI_OS" in v and "macos-latest" in v for v in violations), violations
    assert any("PYTHON_CI_LEG_UNREAD" in v for v in violations), violations


def test_a_test_job_on_another_runner_is_refused(tmp_path):
    """A literal runner on the test job sends every leg there, whatever the matrix's os says."""
    violations = _ci_verdicts(tmp_path, "0.2.17", MINOR, runs_on="windows-latest")
    assert any("PYTHON_CI_OS" in v and "windows-latest" in v for v in violations), violations


def test_a_minor_release_passes_on_the_floor_and_3_15(tmp_path):
    """Known positive for the amendment: the 2026-09-09 gate reports 3.13 and 3.14 untested here."""
    assert _ci_verdicts(tmp_path, "0.2.17", MINOR) == []


def test_a_minor_release_without_3_15_fails(tmp_path):
    violations = _ci_verdicts(tmp_path, "0.2.17", ("3.12", "3.13", "3.14"))
    assert any("PYTHON_CI_UNTESTED" in v and "3.15" in v for v in violations), violations


def test_a_minor_release_without_the_floor_fails(tmp_path):
    violations = _ci_verdicts(tmp_path, "0.2.17", ("3.13", "3.15"))
    assert any("PYTHON_CI_UNTESTED" in v and "3.12" in v for v in violations), violations


def test_a_major_release_must_test_every_claimed_version(tmp_path):
    violations = _ci_verdicts(tmp_path, "0.3.0", MINOR)
    for version in ("3.13", "3.14"):
        assert any("PYTHON_CI_UNTESTED" in v and version in v for v in violations), violations
        assert any("PYTHON_CLASSIFIER_UNTESTED" in v and version in v for v in violations), violations


def test_a_major_release_with_every_version_passes(tmp_path):
    assert _ci_verdicts(tmp_path, "0.3.0", ALL) == []


def test_a_version_the_gate_cannot_read_is_held_to_the_major_rule(tmp_path):
    violations = _ci_verdicts(tmp_path, "0.2.17rc1", MINOR)
    assert any("PYTHON_RELEASE_KIND_UNKNOWN" in v for v in violations), violations
    assert any("PYTHON_CI_UNTESTED" in v and "3.13" in v for v in violations), violations
