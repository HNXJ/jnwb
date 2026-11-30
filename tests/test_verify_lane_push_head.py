"""verify_lane.py --push-item checks the commit the push sends: the SHA it is given, not the live HEAD."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))  # needed: the wheel-qualification leg does not put the checkout on sys.path

from scripts import verify_lane  # noqa: E402

TODO = """# 0.2.17

### 17-900 A demo item

Release: deferred-0.2.17.
Role: jnwb-developer. Skill: none. Blocked by: none.
Writes: `scripts/helper.py`
"""


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)
    return proc.stdout.strip()


def _commit(repo: Path, rel: str, text: str, message: str) -> str:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def test_the_item_check_reads_the_pinned_head_not_the_live_one(tmp_path):
    """A commit outside the Writes is pinned, then the live HEAD moves on to a clean commit inside them. The
    check of the pinned SHA refuses the push; the live HEAD alone would pass. The check reads the SHA it is given."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    _commit(repo, "artifacts/todo_stack.md", TODO, "base")
    _git(repo, "branch", "target")
    pinned = _commit(repo, "scripts/outside.py", "X = 1\n", "outside the Writes")
    _git(repo, "checkout", "-q", "-b", "live", "target")
    _commit(repo, "scripts/helper.py", "H = 1\n", "inside the Writes")
    problems, _ = verify_lane.push_check("17-900", "target", cwd=repo, head=pinned)
    assert problems and "scripts/outside.py" in problems[0], problems
    problems, count = verify_lane.push_check("17-900", "target", cwd=repo)
    assert not problems and count == 1, (problems, count)
