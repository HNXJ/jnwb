"""Checks for AGENTS.md path citations, todo pointers, and section 8 skill rules."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath

from scripts.gates.boundary import git  # noqa: E402

AGENTS = REPO_ROOT / "AGENTS.md"


def _is_generated_by_a_script(rel_path: str) -> bool:
    """True only for a git-ignored path that some `scripts/*.py` names as an output."""
    if git("check-ignore", "-q", rel_path, cwd=REPO_ROOT).returncode != 0:
        return False
    name = Path(rel_path).name
    return any(
        name in script.read_text(encoding="utf-8", errors="replace")
        for script in (REPO_ROOT / "scripts").glob("*.py")
    )


@pytest.mark.requires_git_checkout
def test_every_repository_path_agents_md_cites_exists():
    """A pointer to a file that is not there is the same defect as a stale signature."""
    lines = [ln for ln in AGENTS.read_text(encoding="utf-8").splitlines()
             if "when the repository has no" not in ln]
    cited = set(re.findall(r"`((?:jnwb|tests|docs|skills|scripts|examples|artifacts)/[\w./-]+)`",
                           "\n".join(lines)))
    assert len(cited) >= 10, f"only {len(cited)} paths matched; the sweep has stopped working"
    missing = sorted(p for p in cited if not (REPO_ROOT / p).exists())
    missing = [p for p in missing if not _is_generated_by_a_script(p)]
    assert not missing, f"AGENTS.md cites paths that do not exist: {missing}"


@pytest.mark.requires_git_checkout
def test_the_generated_path_exemption_does_not_excuse_an_ordinary_missing_file():
    assert not _is_generated_by_a_script("artifacts/not_a_real_artifact.md")
    assert not _is_generated_by_a_script("jnwb/__init__.py")
    assert _is_generated_by_a_script("artifacts/state.md")


def test_agents_md_does_not_point_at_a_todo_item_that_is_not_there():
    text = AGENTS.read_text(encoding="utf-8")
    assert "non-blocking scan item in the todo stack" not in text
    for match in re.finditer(r"the (\S+) item in the todo stack", text):
        stack = (REPO_ROOT / "artifacts" / "todo_stack.md").read_text(encoding="utf-8")
        assert match.group(1) in stack, (
            f"AGENTS.md points at the {match.group(1)!r} item, which is not in the stack"
        )


def test_the_change_rule_requires_the_skills_to_move_with_the_api():
    section = AGENTS.read_text(encoding="utf-8").split("## 8. Changes", 1)[1].split("\n## ", 1)[0]
    assert "skills/" in section and "same commit" in section
