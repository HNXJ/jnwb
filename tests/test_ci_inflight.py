"""scripts/ci_inflight.py: the in-flight run count that jnwb_push.sh reads before a push.

The script is run as a subprocess with an empty HOME, so nothing outside the repository is
read, and JNWB_CI_API points at a local stub server (the same override scripts/ci_gate.py uses).
The push wrapper must call the vendored copy, not a helper under the user's home directory.
"""

from __future__ import annotations

import json
import os
import pathlib
import socket
import subprocess
import sys
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
INFLIGHT = ROOT / "scripts" / "ci_inflight.py"
PUSH = ROOT / "scripts" / "jnwb_push.sh"


@contextmanager
def _serve(body: bytes, seen: list):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def _run(tmp_path: pathlib.Path, api: str):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = {"HOME": home.as_posix(), "PATH": os.environ.get("PATH", ""), "JNWB_CI_API": api}
    return subprocess.run(
        [sys.executable, INFLIGHT.as_posix(), "hnxj/jnwb", "main"],
        env=env, capture_output=True, text=True, timeout=60,
    )


def test_counts_the_runs_not_completed(tmp_path):
    body = json.dumps({"workflow_runs": [{"status": "completed"}, {"status": "in_progress"}]})
    seen: list = []
    with _serve(body.encode("utf-8"), seen) as api:
        proc = _run(tmp_path, api)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip() == "1"
    assert seen and seen[0].startswith("/repos/hnxj/jnwb/actions/runs?branch=main"), seen


def test_a_response_without_workflow_runs_is_malformed(tmp_path):
    seen: list = []
    with _serve(b"{}", seen) as api:
        proc = _run(tmp_path, api)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert proc.stdout.startswith("malformed"), proc.stdout


@pytest.mark.parametrize("runs", [[{}], [{"status": "completed"}, "x"], [None], {"a": 1}],
                         ids=["no-status", "not-a-dict", "null-run", "runs-not-a-list"])
def test_a_run_without_a_status_is_malformed(tmp_path, runs):
    """f9: a run lacking ``status`` printed a KeyError traceback and no reason line."""
    seen: list = []
    with _serve(json.dumps({"workflow_runs": runs}).encode("utf-8"), seen) as api:
        proc = _run(tmp_path, api)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert proc.stdout.startswith("malformed"), proc.stdout + proc.stderr
    assert "Traceback" not in proc.stderr, proc.stderr


def test_an_unreachable_api_is_unreadable(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = _run(tmp_path, f"http://127.0.0.1:{port}")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert proc.stdout.startswith("unreadable"), proc.stdout


def test_the_push_wrapper_does_not_read_the_user_home():
    assert ".claude" not in PUSH.read_text(encoding="utf-8")
