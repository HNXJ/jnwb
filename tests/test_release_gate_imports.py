"""The release scripts import their sibling scripts from their own checkout.

A venv with an editable install of another checkout puts that checkout on ``sys.path`` ahead of
the root these scripts append, so ``import scripts.x`` used to load the other checkout's module.
The decoy below is that other checkout: a ``scripts`` package first on ``sys.path`` whose
``assemble_changelog`` names another fragment directory and whose other modules fall through to
this checkout's.
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import pathlib
import subprocess
import sys

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "scripts"


@pytest.fixture
def decoy_first(tmp_path):
    """Put a decoy ``scripts`` package first on ``sys.path`` with no ``scripts`` imported."""
    decoy = tmp_path / "other_checkout"
    package = decoy / "scripts"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(f"__path__.append({str(SCRIPTS)!r})\n", encoding="utf-8")
    (package / "assemble_changelog.py").write_text(
        "from pathlib import Path\n"
        f"FRAGMENT_DIR = Path({str(decoy)!r}) / 'artifacts' / 'changelog.d'\n"
        "NOT_FRAGMENTS = frozenset({'README.md'})\n", encoding="utf-8")
    saved_modules, saved_path = dict(sys.modules), list(sys.path)
    for name in [n for n in sys.modules if n == "scripts" or n.startswith("scripts.")]:
        del sys.modules[name]
    sys.path.insert(0, str(decoy))
    try:
        yield decoy
    finally:
        sys.path[:] = saved_path
        for name in [n for n in sys.modules if n not in saved_modules]:
            del sys.modules[name]
        sys.modules.update(saved_modules)


def _load(name: str):
    """Load ``scripts/<name>.py`` by path, as ``python scripts/<name>.py`` does."""
    spec = importlib.util.spec_from_file_location(f"_under_test_{name}", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git(root: pathlib.Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=root,
                   check=True, capture_output=True)


def test_unassembled_fragments_reads_the_given_root_under_a_decoy(decoy_first, tmp_path):
    copy = tmp_path / "copy"
    fragments = copy / "artifacts" / "changelog.d"
    fragments.mkdir(parents=True)
    (fragments / "README.md").write_text("readme\n", encoding="utf-8")
    (fragments / "one.md").write_text("- a change\n", encoding="utf-8")
    _git(copy, "init", "-q")
    _git(copy, "add", "artifacts")
    _git(copy, "commit", "-q", "-m", "fragments")
    assert importlib.machinery.PathFinder.find_spec("scripts").origin.startswith(
        str(decoy_first)), "precondition: the decoy wins an ordinary import"

    release_gate = _load("release_gate")

    assert release_gate.unassembled_fragments(copy) == ["artifacts/changelog.d/one.md"]
    assert pathlib.Path(sys.modules["scripts.assemble_changelog"].__file__).parent == SCRIPTS


@pytest.mark.parametrize("name, sibling", [("bump_version", "version_surfaces"),
                                           ("build_dashboard", "release_gate")])
def test_sibling_imports_come_from_this_checkout_under_a_decoy(decoy_first, name, sibling):
    (decoy_first / "scripts" / f"{sibling}.py").write_text("raise ImportError('decoy')\n",
                                                           encoding="utf-8")
    _load(name)
    assert pathlib.Path(sys.modules[f"scripts.{sibling}"].__file__).parent == SCRIPTS
