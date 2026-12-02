"""The release scripts import their sibling scripts from their own checkout.

A venv with an editable install of another checkout puts that checkout on ``sys.path`` ahead of
the root these scripts append, so a sibling submodule used to load from the other checkout.
The decoy below is that other checkout: a ``scripts`` package first on ``sys.path`` whose
``assemble_changelog`` names another fragment directory and whose other modules fall through to
this checkout's.

The decoy goes on the ``PYTHONPATH`` of a child process, never on this session's ``sys.path``:
the suite forbids a test module from rebinding the front of its own ``sys.path``. The child loads
the scripts by path and prints what the test asserts.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "scripts"

# Shared by every probe: argv[1] is the scripts directory of this checkout.
_PROLOGUE = """
import importlib.util, json, pathlib, sys
SCRIPTS = pathlib.Path(sys.argv[1])

def load(name):
    spec = importlib.util.spec_from_file_location("_under_test_" + name, SCRIPTS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def sibling_dir(name):
    return str(pathlib.Path(sys.modules[name].__file__).parent)
"""

# A decoy-first import that is not yet bound: the script must find its own siblings.
_FRAGMENTS_PROBE = _PROLOGUE + """
import importlib.machinery
precondition = importlib.machinery.PathFinder.find_spec("scripts").origin
release_gate = load("release_gate")
print(json.dumps({
    "precondition": precondition,
    "fragments": release_gate.unassembled_fragments(pathlib.Path(sys.argv[2])),
    "assembler": sibling_dir("scripts.assemble_changelog"),
}))
"""

_SIBLING_PROBE = _PROLOGUE + """
name, sibling = sys.argv[2], sys.argv[3]
load(name)
print(json.dumps({"sibling": sibling_dir("scripts." + sibling)}))
"""

# The decoy `scripts` package is already imported when the script is loaded.
_IMPORTED_FIRST_PROBE = _PROLOGUE + """
import scripts
name = sys.argv[2]
before = scripts.__file__
load(name)
print(json.dumps({"before": before, "bound": sys.modules["scripts"].__file__}))
"""

_IMPORTED_FIRST_FRAGMENTS_PROBE = _PROLOGUE + """
import scripts
import scripts.assemble_changelog
before = scripts.__file__
assembler_before = scripts.assemble_changelog.__file__
release_gate = load("release_gate")
print(json.dumps({
    "before": before,
    "assembler_before": assembler_before,
    "bound": sys.modules["scripts"].__file__,
    "fragments": release_gate.unassembled_fragments(pathlib.Path(sys.argv[2])),
}))
"""


@pytest.fixture
def decoy(tmp_path):
    """A decoy ``scripts`` package for a child process; this session's ``sys.path`` is untouched."""
    root = tmp_path / "other_checkout"
    package = root / "scripts"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(f"__path__.append({str(SCRIPTS)!r})\n", encoding="utf-8")
    (package / "assemble_changelog.py").write_text(
        "from pathlib import Path\n"
        f"FRAGMENT_DIR = Path({str(root)!r}) / 'artifacts' / 'changelog.d'\n"
        "NOT_FRAGMENTS = frozenset({'README.md'})\n", encoding="utf-8")
    return root


def _child(probe: str, decoy: pathlib.Path, workdir: pathlib.Path, *args: str) -> dict:
    """Run ``probe`` under the decoy's ``PYTHONPATH`` and return the JSON it printed last."""
    script = workdir / "probe.py"
    script.write_text(probe, encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(decoy)}
    done = subprocess.run([sys.executable, str(script), str(SCRIPTS), *args], env=env,
                          cwd=str(workdir), capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.splitlines()[-1])


def _git(root: pathlib.Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=root,
                   check=True, capture_output=True)


def _copy_with_fragments(tmp_path: pathlib.Path) -> pathlib.Path:
    copy = tmp_path / "copy"
    fragments = copy / "artifacts" / "changelog.d"
    fragments.mkdir(parents=True)
    (fragments / "README.md").write_text("readme\n", encoding="utf-8")
    (fragments / "one.md").write_text("- a change\n", encoding="utf-8")
    _git(copy, "init", "-q")
    _git(copy, "add", "artifacts")
    _git(copy, "commit", "-q", "-m", "fragments")
    return copy


def test_unassembled_fragments_reads_the_given_root_under_a_decoy(decoy, tmp_path):
    copy = _copy_with_fragments(tmp_path)

    got = _child(_FRAGMENTS_PROBE, decoy, tmp_path, str(copy))

    assert got["precondition"].startswith(str(decoy)), "precondition: the decoy wins an ordinary import"
    assert got["fragments"] == ["artifacts/changelog.d/one.md"]
    assert pathlib.Path(got["assembler"]) == SCRIPTS


@pytest.mark.parametrize("name, sibling", [("bump_version", "version_surfaces"),
                                           ("build_dashboard", "release_gate")])
def test_sibling_imports_come_from_this_checkout_under_a_decoy(decoy, tmp_path, name, sibling):
    (decoy / "scripts" / f"{sibling}.py").write_text("raise ImportError('decoy')\n",
                                                     encoding="utf-8")

    got = _child(_SIBLING_PROBE, decoy, tmp_path, name, sibling)

    assert pathlib.Path(got["sibling"]) == SCRIPTS


@pytest.mark.parametrize("name", ["release_gate", "bump_version", "build_dashboard"])
def test_an_imported_decoy_scripts_package_is_replaced_by_this_checkout(decoy, tmp_path, name):
    got = _child(_IMPORTED_FIRST_PROBE, decoy, tmp_path, name)

    assert got["before"].startswith(str(decoy)), "precondition: the decoy is imported first"
    assert pathlib.Path(got["bound"]) == SCRIPTS / "__init__.py"


def test_an_imported_decoy_scripts_package_still_reads_this_checkouts_fragments(decoy, tmp_path):
    copy = _copy_with_fragments(tmp_path)

    got = _child(_IMPORTED_FIRST_FRAGMENTS_PROBE, decoy, tmp_path, str(copy))

    assert got["before"].startswith(str(decoy)), "precondition: the decoy is imported first"
    assert got["assembler_before"].startswith(str(decoy)), "precondition: the decoy's submodule is cached"
    assert pathlib.Path(got["bound"]) == SCRIPTS / "__init__.py"
    assert got["fragments"] == ["artifacts/changelog.d/one.md"]
