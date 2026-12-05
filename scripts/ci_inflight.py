"""Print the number of non-completed Actions runs on a branch.

Usage: python scripts/ci_inflight.py <owner/repo> [branch=dev]
Exit 0 when the count was read and printed.
Exit 1 when the response could not be read (network, HTTP, timeout, bad JSON: one
"unreadable" line) or was malformed (no "workflow_runs": one "malformed" line).
Never prints a count for a response that could not be read.
JNWB_CI_API overrides the API base; the tests point it at a local server.
"""
import json
import os
import sys
import urllib.request


def fetch(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)


def main(argv):
    repo = argv[0]
    branch = argv[1] if len(argv) > 1 else "dev"
    base = os.environ.get("JNWB_CI_API", "https://api.github.com")
    url = f"{base}/repos/{repo}/actions/runs?branch={branch}&per_page=30"
    try:
        data = fetch(url)
    except Exception as exc:  # network, HTTP, timeout or bad JSON: no count
        print(f"unreadable: {exc}")
        return 1
    runs = data.get("workflow_runs") if isinstance(data, dict) else None
    if not isinstance(runs, list) or not all(isinstance(x, dict) and "status" in x for x in runs):
        print("malformed response:", str(data)[:200])
        return 1
    print(sum(x["status"] != "completed" for x in runs))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
