"""scripts/jnwb_push.sh pushes a branch only when CI ran at origin's tip of it and every run there succeeded.

The CI reads go to a local HTTP server standing in for the Actions API (`JNWB_CI_API`), and the
remote is a local bare repository, so nothing contacts GitHub or a real remote. The in-flight
count is read from the same server (its own state), and HOME is an empty directory.
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
# Appended, not prepended: prepending would put the checkout's jnwb/ ahead of an installed copy.
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath

from scripts.gates.boundary import git  # noqa: E402

PUSH = REPO_ROOT / "scripts" / "jnwb_push.sh"
CI_GATE = REPO_ROOT / "scripts" / "ci_gate.py"
OLDER_SHA = "b" * 40


def _bash() -> str:
    """Git for Windows bash; a bare `bash` can resolve to the WSL launcher."""
    if sys.platform != "win32":
        return "bash"
    git_bash = pathlib.Path("C:/Program Files/Git/usr/bin/bash.exe")
    if not git_bash.exists():
        pytest.skip("Git for Windows bash not found")
    return git_bash.as_posix()


def _git(cwd: pathlib.Path, *args: str) -> str:
    proc = git(*args, cwd=str(cwd))
    proc.check_returncode()
    return (proc.stdout or "").strip()


def _ref(bare: pathlib.Path, branch: str = "main"):
    """The sha of the branch in the bare remote, or None when the remote lacks it."""
    proc = git("rev-parse", "-q", "--verify", f"refs/heads/{branch}", cwd=bare)
    return proc.stdout.strip() if proc.returncode == 0 else None


@pytest.fixture
def ci_api():
    """A local stand-in for the Actions runs endpoint.

    Two independent answers: the CI gate's query (`status`, `body`, `paths`) and the in-flight
    count's query (`per_page=30`, from scripts/ci_inflight.py: `inflight_status`, `inflight_body`,
    `inflight_paths`). By default the in-flight count reads zero runs in flight.
    """
    state = {
        "status": 200, "body": b'{"workflow_runs": []}', "paths": [],
        "inflight_status": 200, "inflight_body": b'{"workflow_runs": []}', "inflight_paths": [],
    }

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if "per_page=30" in self.path:
                state["inflight_paths"].append(self.path)
                status, body = state["inflight_status"], state["inflight_body"]
            else:
                state["paths"].append(self.path)
                status, body = state["status"], state["body"]
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield state, f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def _repo(tmp_path: pathlib.Path, *, remote_has_dev: bool = True, branch: str = "main",
          message: str = "two"):
    """A jnwb-style clone on ``branch``, one commit ahead of origin's, with the suite stamp at HEAD.

    The remote's branch holds the first commit, the tip CI must have run on, unless ``remote_has_dev``
    is false. The local origin ref names that commit either way, so the wrapper has a diff to read.
    HEAD's commit message is ``message``. Returns (repo, bare, tip, head).
    """
    bare = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", bare.as_posix())
    repo = tmp_path / "_temp_ci"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "symbolic-ref", "HEAD", f"refs/heads/{branch}")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "README.md").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-q", "-m", "one")
    tip = _git(repo, "rev-parse", "HEAD")
    _git(repo, "remote", "add", "origin", bare.as_posix())
    if remote_has_dev:
        _git(repo, "push", "-q", bare.as_posix(), f"HEAD:refs/heads/{branch}")
    _git(repo, "update-ref", f"refs/remotes/origin/{branch}", tip)
    (repo / "README.md").write_text("y\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", message)
    head = _git(repo, "rev-parse", "HEAD")
    assert head != tip, "the fixture must leave HEAD ahead of origin's branch"
    (repo / ".git" / "jnwb_suite_ok").write_text(head + "\n", encoding="utf-8")
    return repo, bare, tip, head


def _run(name: str, sha: str, conclusion, status: str = "completed", run_id=None) -> dict:
    run = {"name": name, "head_sha": sha, "conclusion": conclusion, "status": status,
           "created_at": "2026-11-02T18:56:16Z"}
    if run_id is not None:
        run["id"] = run_id
    return run


def _body(runs: list) -> bytes:
    return json.dumps({"total_count": len(runs), "workflow_runs": runs}).encode("utf-8")


def _run_push(tmp_path, repo, api_url, *, override: bool = False, branch: str = "main",
              args: list | None = None):
    env = dict(os.environ)
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env["HOME"] = home.as_posix()
    env["PATH"] = os.pathsep.join([str(pathlib.Path(sys.executable).parent), env.get("PATH", "")])
    env["JNWB_CI_API"] = api_url
    env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1,localhost"
    env.pop("JNWB_PUSH_OVER_RED", None)
    if override:
        env["JNWB_PUSH_OVER_RED"] = "1"
    return subprocess.run(
        [_bash(), PUSH.as_posix(), *(args if args is not None else [repo.as_posix(), branch])],
        cwd=str(repo), env=env,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        stdin=subprocess.DEVNULL, timeout=300,
    )


@pytest.mark.parametrize("order", ["success_first", "failure_first"])
def test_a_failed_run_beside_a_green_run_at_the_tip_refuses(tmp_path, ci_api, order):
    state, url = ci_api
    repo, bare, tip, _head = _repo(tmp_path)
    dashboard, ci = _run("dashboard", tip, "success"), _run("CI/CD", tip, "failure")
    state["body"] = _body([dashboard, ci] if order == "success_first" else [ci, dashboard])
    proc = _run_push(tmp_path, repo, url)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert "refusing" in out, out
    assert _ref(bare) == tip, "a refused push reached the remote"


def test_two_green_runs_at_the_tip_pass(tmp_path, ci_api):
    state, url = ci_api
    repo, bare, tip, head = _repo(tmp_path)
    state["body"] = _body([_run("dashboard", tip, "success"), _run("CI/CD", tip, "success")])
    proc = _run_push(tmp_path, repo, url)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _ref(bare) == head, "the passing push did not reach the remote"


@pytest.mark.parametrize("order", ["older_first", "older_last"])
def test_green_runs_at_an_older_sha_do_not_authorize_the_tip(tmp_path, ci_api, order):
    """The defect of 2026-11-16: CI green at 9252d0cd passed the gate while origin/dev was fabe3c02."""
    state, url = ci_api
    repo, bare, tip, _head = _repo(tmp_path)
    older = [_run("CI/CD", OLDER_SHA, "success"), _run("dashboard", OLDER_SHA, "success")]
    state["body"] = _body(older if order == "older_first" else older[::-1])
    proc = _run_push(tmp_path, repo, url)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert f"no run at the branch tip {tip[:8]}" in out, out
    assert _ref(bare) == tip, "green runs at an older sha let a push through"


@pytest.mark.parametrize("at_tip, older, passes", [
    ("success", "failure", True),
    ("failure", "success", False),
])
@pytest.mark.parametrize("order", ["tip_first", "older_first"])
def test_only_the_tip_decides(tmp_path, ci_api, at_tip, older, passes, order):
    state, url = ci_api
    repo, bare, tip, head = _repo(tmp_path)
    runs = [_run("CI/CD", tip, at_tip), _run("CI/CD", OLDER_SHA, older)]
    state["body"] = _body(runs if order == "tip_first" else runs[::-1])
    proc = _run_push(tmp_path, repo, url)
    out = proc.stdout + proc.stderr
    assert (proc.returncode == 0) is passes, out
    assert _ref(bare) == (head if passes else tip), out


def test_a_cancelled_run_at_the_tip_refuses(tmp_path, ci_api):
    state, url = ci_api
    repo, bare, tip, _head = _repo(tmp_path)
    state["body"] = _body([_run("dashboard", tip, "success"), _run("CI/CD", tip, "cancelled")])
    proc = _run_push(tmp_path, repo, url)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert _ref(bare) == tip, "a push beside a cancelled run reached the remote"


@pytest.mark.parametrize("status", ["in_progress", "queued"])
def test_a_run_not_completed_at_the_tip_refuses(tmp_path, ci_api, status):
    state, url = ci_api
    repo, bare, tip, _head = _repo(tmp_path)
    state["body"] = _body([_run("CI/CD", tip, None, status=status), _run("dashboard", tip, "success")])
    proc = _run_push(tmp_path, repo, url)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert "not completed" in out, out
    assert _ref(bare) == tip, "a push beside a run still pending reached the remote"


def test_the_gate_asks_for_the_runs_at_the_tip_whatever_their_status(tmp_path, ci_api):
    """A `status=completed` filter hides a pending run from the gate, and a query without the tip
    lets the newest run of any sha decide."""
    state, url = ci_api
    repo, bare, tip, head = _repo(tmp_path)
    state["body"] = _body([_run("CI/CD", tip, "success")])
    proc = _run_push(tmp_path, repo, url)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _ref(bare) == head
    assert state["paths"], "the wrapper never read the CI stand-in"
    for path in state["paths"]:
        assert f"head_sha={tip}" in path, path
        assert "status=" not in path, path


def test_no_run_listed_refuses(tmp_path, ci_api):
    state, url = ci_api
    repo, bare, tip, _head = _repo(tmp_path)
    state["body"] = _body([])
    proc = _run_push(tmp_path, repo, url)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert _ref(bare) == tip, "a push with no CI run listed reached the remote"


def test_a_branch_the_remote_does_not_hold_refuses(tmp_path, ci_api):
    """With no main on origin there is no tip a run could be at, whatever runs the API lists."""
    state, url = ci_api
    repo, bare, tip, head = _repo(tmp_path, remote_has_dev=False)
    state["body"] = _body([_run("CI/CD", tip, "success"), _run("CI/CD", head, "success")])
    proc = _run_push(tmp_path, repo, url)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert "origin has no main" in out, out
    assert _ref(bare) is None, "a push to a branch with no CI-read tip reached the remote"


def test_a_dev_push_needs_no_remote_run_at_the_tip(tmp_path, ci_api):
    """dev has no remote CI gate, so its push is gated by the local suite stamp alone (decided
    2026-11-28): with no run listed anywhere, the push still goes through."""
    state, url = ci_api
    repo, bare, tip, head = _repo(tmp_path, branch="dev")
    state["body"] = _body([])
    proc = _run_push(tmp_path, repo, url, branch="dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out
    assert _ref(bare, "dev") == head, "the local-gated dev push did not reach the remote"


def test_a_second_ref_matching_the_branch_name_refuses(tmp_path, ci_api):
    """`git ls-remote origin refs/heads/main` also lists refs/heads/a/refs/heads/main, and lists it
    first; taking the first line would read CI at that ref's commit instead of main's tip."""
    state, url = ci_api
    repo, bare, tip, head = _repo(tmp_path)
    _git(repo, "push", "-q", bare.as_posix(), "HEAD:refs/heads/a/refs/heads/main")
    listed = _git(repo, "ls-remote", "origin", "refs/heads/main").splitlines()
    assert len(listed) == 2 and listed[0].startswith(head), "the fixture must list the decoy ref first"
    state["body"] = _body([_run("CI/CD", head, "success")])
    proc = _run_push(tmp_path, repo, url)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert "more than one ref" in out, out
    assert _ref(bare) == tip, "green CI at a decoy ref's commit let a push through"


@pytest.mark.parametrize("count", [{"total_count": 101}, {}, {"total_count": "1"}, {"total_count": None}],
                         ids=["more_than_read", "missing", "a_string", "null"])
def test_a_list_of_runs_not_known_to_be_complete_refuses(tmp_path, ci_api, count):
    """A failed run past the first page would be invisible; without a total_count that the runs
    read account for, the gate answers unreadable."""
    state, url = ci_api
    repo, bare, tip, _head = _repo(tmp_path)
    state["body"] = json.dumps({**count, "workflow_runs": [_run("CI/CD", tip, "success")]}).encode("utf-8")
    proc = _run_push(tmp_path, repo, url, override=True)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert "unreadable" in out, out
    assert _ref(bare) == tip, "a partly read list of runs let a push through"


def test_the_override_pushes_a_fix_whose_message_names_the_red_run(tmp_path, ci_api):
    """The override's success path: on a branch other than main or dev (main takes no push over red,
    and dev has no remote gate), a fix whose message names every red run at the tip goes through."""
    state, url = ci_api
    repo, bare, tip, head = _repo(tmp_path, branch="_temp_fix",
                                  message="fix: repairs CI run 43990836160")
    state["body"] = _body([_run("CI/CD", tip, "failure", run_id=43990836160),
                           _run("dashboard", tip, "success", run_id=43990836161)])
    proc = _run_push(tmp_path, repo, url, override=True, branch="_temp_fix")
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out
    assert "pushing anyway (JNWB_PUSH_OVER_RED=1)" in out, out
    assert _ref(bare, "_temp_fix") == head, "the named-red-run fix did not reach the remote"


@pytest.mark.parametrize("message", ["two", "fix: repairs CI run 4399083616", "fix: run 143990836160"],
                         ids=["no_run", "id_prefix", "id_inside_longer_number"])
def test_the_override_refuses_a_push_whose_message_names_no_red_run(tmp_path, ci_api, message):
    """The variable alone cannot bypass a failed gate; HEAD's message must name the red run."""
    state, url = ci_api
    repo, bare, tip, _head = _repo(tmp_path, branch="_temp_fix", message=message)
    state["body"] = _body([_run("CI/CD", tip, "failure", run_id=43990836160)])
    proc = _run_push(tmp_path, repo, url, override=True, branch="_temp_fix")
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert "pushing anyway" not in out, out
    assert "43990836160" in out, out
    assert _ref(bare, "_temp_fix") == tip, "JNWB_PUSH_OVER_RED pushed over a failed gate without naming the run"


def test_the_override_refuses_a_red_run_without_an_id(tmp_path, ci_api):
    """A red run the answer gives no id for cannot be named, so the override cannot apply."""
    state, url = ci_api
    repo, bare, tip, _head = _repo(tmp_path, message="fix: repairs CI run None")
    state["body"] = _body([_run("CI/CD", tip, "failure")])
    proc = _run_push(tmp_path, repo, url, override=True)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert "pushing anyway" not in out, out
    assert _ref(bare) == tip, "the override pushed over a red run it could not name"


def test_the_override_refuses_on_main(tmp_path, ci_api):
    """Main never takes a push over red, even one whose message names the run."""
    state, url = ci_api
    repo, bare, tip, _head = _repo(tmp_path, branch="main", message="fix: repairs CI run 43990836160")
    state["body"] = _body([_run("CI/CD", tip, "failure", run_id=43990836160)])
    proc = _run_push(tmp_path, repo, url, override=True, branch="main")
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert "pushing anyway" not in out, out
    assert _ref(bare, "main") == tip, "JNWB_PUSH_OVER_RED pushed over a failed gate on main"


def test_the_override_refuses_a_tip_with_no_run(tmp_path, ci_api):
    """A3: the override covers a completed red run at the tip. A tip no run covers refuses, even with it set."""
    state, url = ci_api
    repo, bare, tip, _head = _repo(tmp_path)
    state["body"] = _body([_run("CI/CD", OLDER_SHA, "failure"), _run("dashboard", OLDER_SHA, "success")])
    proc = _run_push(tmp_path, repo, url, override=True)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert f"no run at the branch tip {tip[:8]}" in out, out
    assert "pushing anyway" not in out, out
    assert _ref(bare) == tip, "the override pushed a tip that no CI run covers"


def test_the_override_refuses_a_pending_run(tmp_path, ci_api):
    """A3: a run still pending at the tip is not a red run; the override does not push over it."""
    state, url = ci_api
    repo, bare, tip, _head = _repo(tmp_path)
    state["body"] = _body([_run("CI/CD", tip, "failure"), _run("dashboard", tip, None, status="in_progress")])
    proc = _run_push(tmp_path, repo, url, override=True)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert "not completed" in out, out
    assert "pushing anyway" not in out, out
    assert _ref(bare) == tip, "the override pushed over a run still pending at the tip"


def test_the_override_refuses_a_branch_the_remote_does_not_hold(tmp_path, ci_api):
    """A3: with no main on origin no run can sit at its tip; the override does not push to it."""
    state, url = ci_api
    repo, bare, tip, head = _repo(tmp_path, remote_has_dev=False)
    state["body"] = _body([_run("CI/CD", tip, "success"), _run("CI/CD", head, "success")])
    proc = _run_push(tmp_path, repo, url, override=True)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert "origin has no main" in out, out
    assert _ref(bare) is None, "the override pushed to a branch with no CI-read tip"


@pytest.mark.parametrize("body", [b'{"message": "API rate limit exceeded"}', b"not json"])
def test_an_unreadable_response_refuses_even_with_the_override(tmp_path, ci_api, body):
    state, url = ci_api
    state["status"], state["body"] = 403, body
    repo, bare, tip, _head = _repo(tmp_path)
    proc = _run_push(tmp_path, repo, url, override=True)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert state["paths"], "the refusal came before the CI gate read the runs"
    assert "CI conclusion unreadable" in out, out
    assert _ref(bare) == tip, "an unreadable CI answer let a push through"


def _push_args(repo, path: str) -> dict:
    """The keyword arguments of _run_push for the branch form or the --tag form."""
    if path == "tag":
        return {"args": [repo.as_posix(), "--tag", "v9.9.9"]}
    return {"branch": "main"}


@pytest.mark.parametrize("path", ["branch", "tag"])
def test_no_run_in_flight_goes_on_to_the_ci_gate(tmp_path, ci_api, path):
    state, url = ci_api
    repo, bare, tip, _head = _repo(tmp_path)
    state["body"] = _body([_run("CI/CD", tip, "success")])
    proc = _run_push(tmp_path, repo, url, **_push_args(repo, path))
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out
    assert state["inflight_paths"], f"the in-flight count was never read on the {path} path"
    assert "in flight" not in out, out
    assert state["paths"], f"zero in flight did not reach the CI gate on the {path} path: {out}"


@pytest.mark.parametrize("path", ["branch", "tag"])
def test_a_run_in_flight_refuses_before_the_ci_gate(tmp_path, ci_api, path):
    state, url = ci_api
    repo, bare, tip, _head = _repo(tmp_path)
    state["inflight_body"] = _body([_run("CI/CD", tip, None, status="in_progress")])
    state["body"] = _body([_run("CI/CD", tip, "success")])
    proc = _run_push(tmp_path, repo, url, **_push_args(repo, path))
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert "1 run(s) in flight on main" in out, out
    assert not state["paths"], f"the {path} path read CI past an in-flight refusal"
    assert _ref(bare) == tip, "an in-flight refusal still reached the remote"
    assert not git("tag", "-l", cwd=bare).stdout.strip(), "an in-flight refusal still tagged"


@pytest.mark.parametrize("tip", ["9252d0cd", "g" * 40, ""])
def test_ci_gate_refuses_a_tip_that_is_not_a_full_sha(ci_api, tip):
    """A short or malformed tip would match no run or the wrong one; the gate answers 2, unreadable."""
    state, url = ci_api
    state["body"] = _body([_run("CI/CD", OLDER_SHA, "success")])
    env = dict(os.environ)
    env["JNWB_CI_API"] = url
    env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1,localhost"
    proc = subprocess.run([sys.executable, CI_GATE.as_posix(), "hnxj/jnwb", "dev", "--tip", tip],
                          env=env, capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert not state["paths"], "the gate read CI before it refused the tip"


def test_ci_gate_exits_3_for_a_red_run_and_1_for_no_run(ci_api):
    """The push wrapper overrides only exit 3 (a completed run that did not succeed), so the codes must differ."""
    state, url = ci_api
    env = dict(os.environ)
    env["JNWB_CI_API"] = url
    env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1,localhost"
    red_tip = "a" * 40
    state["body"] = _body([_run("CI/CD", red_tip, "failure")])
    red = subprocess.run([sys.executable, CI_GATE.as_posix(), "hnxj/jnwb", "dev", "--tip", red_tip],
                         env=env, capture_output=True, text=True, timeout=60, check=False)
    assert red.returncode == 3, red.stdout + red.stderr
    state["body"] = _body([_run("CI/CD", OLDER_SHA, "failure")])
    none = subprocess.run([sys.executable, CI_GATE.as_posix(), "hnxj/jnwb", "dev", "--tip", red_tip],
                          env=env, capture_output=True, text=True, timeout=60, check=False)
    assert none.returncode == 1, none.stdout + none.stderr


# --- f4: one tag pattern -------------------------------------------------------------------------


def test_the_wrapper_holds_the_one_tag_pattern():
    from scripts import version_surfaces

    assert f"tag_re='{version_surfaces.TAG_PATTERN}'" in PUSH.read_text(encoding="utf-8")


@pytest.mark.parametrize("tag", ["v9.9.9", "v0.2.19rc1", "v0.2.19a2", "v0.2.19b1"])
def test_a_release_or_pre_release_tag_is_pushed(tmp_path, ci_api, tag):
    state, url = ci_api
    repo, bare, tip, _head = _repo(tmp_path)
    state["body"] = _body([_run("CI/CD", tip, "success")])
    proc = _run_push(tmp_path, repo, url, args=[repo.as_posix(), "--tag", tag])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _git(bare, "rev-parse", f"refs/tags/{tag}") == tip


@pytest.mark.parametrize("tag", ["v0.2.19.x", "v0.2.19rc", "v0.2", "0.2.19", "v0.2.19.1", "v0.2.19-rc1"])
def test_a_tag_outside_the_pattern_is_refused(tmp_path, ci_api, tag):
    state, url = ci_api
    repo, bare, tip, _head = _repo(tmp_path)
    state["body"] = _body([_run("CI/CD", tip, "success")])
    proc = _run_push(tmp_path, repo, url, args=[repo.as_posix(), "--tag", tag])
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "refusing: tag must be" in proc.stdout, proc.stdout
    assert not git("tag", "-l", cwd=bare).stdout.strip()


# --- f5: the diff is read against a fetched origin, from the merge base ---------------------------


def test_a_stale_stamp_is_refused(tmp_path, ci_api):
    """The suite ran at origin's tip, before HEAD's code commit: the push is refused."""
    _state, url = ci_api
    repo, bare, tip, head = _repo(tmp_path, branch="dev")
    (repo / ".git" / "jnwb_suite_ok").write_text(tip + "\n", encoding="utf-8")
    proc = _run_push(tmp_path, repo, url, branch="dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert "no passing jnwb_suite.sh run at" in out, out
    assert _ref(bare, "dev") == tip, "a push with a stale suite stamp reached the remote"


def test_a_local_origin_ref_ahead_of_the_remote_does_not_skip_the_stamp(tmp_path, ci_api):
    """The local origin/dev names HEAD, while the remote still holds the tip. Unfetched, the
    wrapper saw no commit to add and skipped the stamp check; fetched, it sees HEAD's commit."""
    _state, url = ci_api
    repo, bare, tip, head = _repo(tmp_path, branch="dev")
    _git(repo, "update-ref", "refs/remotes/origin/dev", head)
    (repo / ".git" / "jnwb_suite_ok").unlink()
    proc = _run_push(tmp_path, repo, url, branch="dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert "no passing jnwb_suite.sh run on HEAD's history" in out, out
    assert _ref(bare, "dev") == tip, "an unfetched origin ref let an unsuited commit through"


def test_a_diverged_origin_does_not_hide_an_artifacts_only_push(tmp_path, ci_api):
    """origin/dev gained a code commit HEAD lacks; HEAD adds only artifacts/. A two-dot diff
    listed origin's code file as this push's change, so the stack checks were skipped."""
    _state, url = ci_api
    repo, bare, tip, _head = _repo(tmp_path, branch="dev")
    _git(repo, "checkout", "-q", "-b", "other", tip)
    (repo / "scripts").mkdir()
    (repo / "scripts" / "x.py").write_text("X = 1\n", encoding="utf-8")
    _git(repo, "add", "scripts/x.py")
    _git(repo, "commit", "-q", "-m", "code on origin")
    other = _git(repo, "rev-parse", "HEAD")
    _git(repo, "push", "-q", bare.as_posix(), "HEAD:refs/heads/dev")
    _git(repo, "checkout", "-q", "-B", "dev", tip)
    _git(repo, "branch", "-q", "-D", "other")
    (repo / "artifacts").mkdir()
    (repo / "artifacts" / "note.md").write_text("n\n", encoding="utf-8")
    _git(repo, "add", "artifacts/note.md")
    _git(repo, "commit", "-q", "-m", "stack note")
    head = _git(repo, "rev-parse", "HEAD")
    _git(repo, "update-ref", "refs/remotes/origin/dev", other)
    (repo / ".git" / "jnwb_suite_ok").write_text(head + "\n", encoding="utf-8")
    proc = _run_push(tmp_path, repo, url, branch="dev")
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert "refusing: stack gate (scripts/harness_gate.py) failed" in out, out
    assert _ref(bare, "dev") == other
