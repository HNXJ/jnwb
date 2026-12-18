"""Shared constants, git/facade helpers, and environment runners for release checks."""
from __future__ import annotations

import logging
import os
import pathlib
import re
import shutil
import subprocess
import sys
from typing import List, Optional

from scripts.stack_parse import (
    ITEM_HEADING as _ITEM_HEADING,
    ITEM_SHAPED as _ITEM_SHAPED,
    cells as _split_cells,
    parse_todo_stack as _parse_todo_stack,
    sections as _todo_sections,
)

__all__ = [
    "INDEX_SKIPPED",
    "PYPI_JSON_URL",
    "REPO_ROOT",
    "REQUIRED_EXTRAS",
    "SKIPPED_CHECKS",
    "SKIP_INDEX_ENV",
    "TUTORIAL_EXTRAS",
    "_ITEM_HEADING",
    "_ITEM_SHAPED",
    "_VERSION_RE",
    "_get",
    "_parse_todo_stack",
    "_record_skip",
    "_remove_tree",
    "_split_cells",
    "_text_at",
    "_todo_sections",
    "jnwb_source_version",
    "log",
    "run_cmd",
    "verified_banner",
]

log = logging.getLogger("release_gate")
REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SKIPPED_CHECKS: List[str] = []


def _facade():
    """Return the ``scripts.release_gate`` facade module when loaded, so monkeypatches apply."""
    return sys.modules.get("scripts.release_gate") or sys.modules.get("release_gate")


def _get(name: str, default):
    mod = _facade()
    return getattr(mod, name, default) if mod is not None else default


REQUIRED_EXTRAS = ("test", "docs", "vis", "wavemap", "mne")
# The extras STEP 8 installs before running the tutorials, as CI's tutorial step has them.
TUTORIAL_EXTRAS = ("vis", "wavemap", "mne")


_VERSION_RE = re.compile(r"^__version__\s*=\s*['\"]([^'\"]+)['\"]", re.MULTILINE)


def jnwb_source_version(root: Optional[pathlib.Path] = None) -> str:
    """The version the source tree declares, parsed textually.

    Read rather than imported: the gate compares the *source* declaration against what the
    built wheel reports, so importing the package under test would make the comparison
    tautological. Pinning the expected version as a literal here is the same drift failure
    class the documentation gates exist to prevent.

    ``root`` is parameterised so the release-body checks below can be driven over a
    constructed tree. A check that can only run against the live repository is one whose
    failure branch is never exercised.
    """
    init = (root or REPO_ROOT) / "jnwb" / "__init__.py"
    match = _VERSION_RE.search(init.read_text(encoding="utf-8"))
    if match is None:
        raise RuntimeError(f"could not parse __version__ from {init}")
    return match.group(1)


#: Where the published version list is read from. A release gate that never asks the index
#: cannot tell a rebuild from a release: it compares the declared version to the changelog
#: entry the same tree wrote, which agrees with itself by construction.
PYPI_JSON_URL = "https://pypi.org/pypi/{name}/json"

#: Set to "1" to build without consulting the index. Named, logged and deliberate -- an
#: offline release is a decision, not a default.
SKIP_INDEX_ENV = "JNWB_SKIP_INDEX_CHECK"

#: Checks this run skipped, each named once, for the closing banner. A skip is never a pass.
SKIPPED_CHECKS: list[str] = []
INDEX_SKIPPED = "package index unreachable: version collision and dependency floors unverified"


def _record_skip(name: str) -> None:
    skipped = _get("SKIPPED_CHECKS", SKIPPED_CHECKS)
    if name not in skipped:
        skipped.append(name)


def verified_banner(skipped) -> str:
    """The closing line. Names every skipped check, so a run with a skip is not VERIFIED."""
    if not skipped:
        return "=== RELEASE GATE VERIFIED: DISTRIBUTABLE PACKAGE READY ==="
    return (f"=== RELEASE GATE NOT FULLY VERIFIED: {len(skipped)} CHECK(S) SKIPPED, NOT A PASS: "
            + "; ".join(skipped) + " ===")



def run_cmd(cmd: list[str], cwd: pathlib.Path = REPO_ROOT) -> None:
    log.info(f"Executing: {' '.join(cmd)} (cwd={cwd})")
    res = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
    if res.returncode != 0:
        log.error(f"Command failed with code {res.returncode}:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
        sys.exit(res.returncode)
    if res.stdout.strip():
        log.info(res.stdout.strip())


def _remove_tree(path: pathlib.Path) -> None:
    """Delete a directory whose files git may have marked read-only."""
    def _writable_then_retry(func, target, _exc):
        os.chmod(target, 0o700)
        func(target)
    shutil.rmtree(path, onexc=_writable_then_retry)



def _text_at(root: pathlib.Path, rev: str, path: str) -> Optional[str]:
    """``path``'s committed text at ``rev``, or ``None`` when git cannot show it there."""
    shown = subprocess.run(["git", "show", f"{rev}:{path}"], cwd=root, capture_output=True)
    return shown.stdout.decode("utf-8", errors="replace") if shown.returncode == 0 else None


