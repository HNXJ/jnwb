"""Gate 8 holds the prose install surfaces to the interpreter set the files declare.

`README.md` and `docs/install.md` state the Python floor and the tested interpreters, and the
gate once read neither: `docs/install.md` was corrected by hand because nothing mechanical
held it. Each case copies the five surfaces into a scratch root and skews exactly one.
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath

from scripts.harness_gate import check_python_floor_consistency  # noqa: E402

SURFACES = (
    "pyproject.toml",
    ".readthedocs.yaml",
    ".github/workflows/workflow.yml",
    "README.md",
    "docs/install.md",
    "jnwb/__init__.py",  # the release kind (minor or major) is read from its version
)
# The live version, read from the file so a version bump leaves the fixtures valid.
LIVE = re.search(r"^__version__ = '([^']+)'$",
                 (REPO_ROOT / "jnwb/__init__.py").read_text(encoding="utf-8"), re.M).group(1)


@pytest.fixture
def scratch(tmp_path):
    for rel in SURFACES:
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / rel, target)
    return tmp_path


def _skew(root: Path, rel: str, old: str, new: str) -> None:
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, (rel, old)
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_the_pristine_surfaces_agree(scratch):
    assert check_python_floor_consistency(scratch) == []


@pytest.mark.parametrize("rel", ["README.md", "docs/install.md"])
def test_a_skewed_floor_fails(scratch, rel):
    _skew(scratch, rel, "Requires Python **3.12 or newer**", "Requires Python **3.11 or newer**")
    violations = check_python_floor_consistency(scratch)
    assert any("PYTHON_DOC_FLOOR_SKEW" in v and rel in v for v in violations), violations


@pytest.mark.parametrize("rel", ["README.md", "docs/install.md"])
def test_a_skewed_tested_set_fails(scratch, rel):
    text = (scratch / rel).read_text(encoding="utf-8")
    current = (
        "Tested in CI on 3.12, 3.13, 3.14 and 3.15 on Linux."
        if "Tested in CI on 3.12, 3.13, 3.14 and 3.15 on Linux." in text
        else "Tested in CI on 3.12 and 3.15 on Linux."
    )
    _skew(scratch, rel, current, "Tested in CI on 3.12 and 3.14.")
    violations = check_python_floor_consistency(scratch)
    assert any("PYTHON_DOC_CI_SKEW" in v and rel in v for v in violations), violations


@pytest.mark.parametrize("rel", ["README.md", "docs/install.md"])
def test_a_second_tested_sentence_is_also_read(scratch, rel):
    """The gate reads every sentence, not the first: a drift restated later still counts."""
    path = scratch / rel
    path.write_text(
        path.read_text(encoding="utf-8") + "\nTested in CI on 3.12 and 3.99.\n",
        encoding="utf-8",
    )
    violations = check_python_floor_consistency(scratch)
    assert any("PYTHON_DOC_CI_SKEW" in v and rel in v for v in violations), violations


def _at_a_major_release_with_every_version(scratch, excluded: str = "") -> None:
    """Turn the scratch copy into a major release (0.3.0) whose matrix lists every claimed version, so
    that an `exclude` entry is the only thing that can leave a version without a leg."""
    if LIVE != "0.3.0":
        _skew(scratch, "jnwb/__init__.py", f"__version__ = '{LIVE}'", "__version__ = '0.3.0'")
    listed = '        python-version: [ "3.12", "3.13", "3.14", "3.15" ]\n'
    if excluded:
        listed += "        exclude:\n" + excluded
    wf_text = (scratch / ".github/workflows/workflow.yml").read_text(encoding="utf-8")
    cur_wf = (
        '        python-version: [ "3.12", "3.13", "3.14", "3.15" ]\n'
        if '        python-version: [ "3.12", "3.13", "3.14", "3.15" ]\n' in wf_text
        else '        python-version: [ "3.12", "3.15" ]\n'
    )
    _skew(scratch, ".github/workflows/workflow.yml", cur_wf, listed)
    for rel in ("README.md", "docs/install.md"):
        doc_text = (scratch / rel).read_text(encoding="utf-8")
        if "Tested in CI on 3.12 and 3.15 on Linux" in doc_text:
            _skew(scratch, rel, "Tested in CI on 3.12 and 3.15 on Linux",
                  "Tested in CI on 3.12, 3.13, 3.14 and 3.15 on Linux")


def test_a_version_every_leg_of_which_is_excluded_is_untested(scratch):
    """At a major release, a claimed version whose every leg an `exclude` removes is untested. The matrix
    runs one OS, so an exclude on the version removes every leg of it."""
    _at_a_major_release_with_every_version(scratch, '          - python-version: "3.13"\n')
    violations = check_python_floor_consistency(scratch)
    assert any("3.13" in v and ("UNTESTED" in v or "CI_SKEW" in v) for v in violations), violations


def test_a_minor_release_may_leave_a_claimed_version_untested(scratch):
    """Since 2026-11-28, at a minor release a claimed version with no leg is not a violation."""
    assert "3.14" in (scratch / "pyproject.toml").read_text(encoding="utf-8"), "fixture must claim 3.14"
    _skew(scratch, "jnwb/__init__.py", f"__version__ = '{LIVE}'", "__version__ = '0.2.1'")
    assert [v for v in check_python_floor_consistency(scratch) if "3.14" in v] == []


@pytest.mark.parametrize("rel", ["README.md", "docs/install.md"])
def test_a_surface_that_stops_stating_the_floor_fails(scratch, rel):
    _skew(scratch, rel, "Requires Python **3.12 or newer**", "Requires a recent Python")
    violations = check_python_floor_consistency(scratch)
    assert any("does not state the Python floor" in v and rel in v for v in violations), violations
