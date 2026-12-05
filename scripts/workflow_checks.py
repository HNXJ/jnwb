#!/usr/bin/env python3
"""Checks the release workflow hands to its jobs. Each is a plain function a test can drive.

``qualifying-run`` reads an Actions run listing on stdin and prints the id of the run that lets a
release tag skip the test legs. ``same-wheel`` refuses a wheel fetched from an index whose sha256
is not the build artifact's. It uses only the standard library, so a job can run it before any
install.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

WORKFLOW_PATH = ".github/workflows/workflow.yml"


def qualifying_run_id(listing: Any, sha: str, *, branch: str = "main") -> str:
    """The id of the first run of this workflow that passed on ``branch`` at ``sha``, or ``""``.

    A listing without ``workflow_runs``, such as a rate-limit body, names no run, so the caller
    runs the tests.
    """
    runs = listing.get("workflow_runs") if isinstance(listing, dict) else None
    for run in runs or []:
        if (run.get("head_sha") == sha and run.get("head_branch") == branch
                and run.get("path") == WORKFLOW_PATH and run.get("conclusion") == "success"):
            return str(run["id"])
    return ""


def missing_matrix_legs(matrix: dict, required: Iterable[str]) -> set:
    """The (os, Python version) legs the test matrix does not run, out of every version in
    ``required`` on every system the matrix lists. An ``exclude`` entry removes a leg; an
    ``include`` entry adds one, as GitHub runs it."""
    excluded = {(entry["os"], entry["python-version"]) for entry in matrix.get("exclude", [])}
    run = {(os, version) for os in matrix["os"] for version in matrix["python-version"]}
    run |= {(entry["os"], entry["python-version"]) for entry in matrix.get("include", [])}
    expected = {(os, version) for os in matrix["os"] for version in required}
    return expected - (run - excluded)


def wheel_problem(built: Path, fetched: Path) -> str:
    """``""`` when the fetched wheel is byte-for-byte the build artifact, else a message that
    names both sha256 digests."""
    built_digest = hashlib.sha256(built.read_bytes()).hexdigest()
    fetched_digest = hashlib.sha256(fetched.read_bytes()).hexdigest()
    if built_digest == fetched_digest:
        return ""
    return f"{fetched.name} sha256 {fetched_digest} is not the build artifact's {built_digest}"


def write_floors_in(out_path: Path = Path("/tmp/floors.in")) -> Path:
    """Write core dependency floor requirements from ``scripts.release_gate`` to ``out_path``."""
    repo_root = Path(__file__).resolve().parent.parent
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from scripts.release_gate import declared_dependency_floors

    core = [(name, floor) for extra, name, floor in declared_dependency_floors() if not extra]
    out_path.write_text("".join(f"{name}>={floor}\n" for name, floor in core), encoding="utf-8")
    return out_path


def check_floors_lock(
    lock_path: Path = Path("/tmp/floors.lock"),
    out_path: Path = Path("/tmp/floors.txt"),
) -> list[str]:
    """Verify resolved versions in ``lock_path`` equal declared floors; write constraints to ``out_path``."""
    repo_root = Path(__file__).resolve().parent.parent
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from scripts.release_gate import declared_dependency_floors

    core = {n.lower(): f for extra, n, f in declared_dependency_floors() if not extra}
    pins: dict[str, str] = {}
    for line in lock_path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"([A-Za-z0-9_.\-]+)==(\S+)", line)
        if m and m.group(1).lower() in core:
            pins[m.group(1).lower()] = m.group(2)
    missing = sorted(set(core) - set(pins))
    if missing:
        raise ValueError(f"no resolved version for {missing}")
    higher = []
    lines = []
    for name in sorted(pins):
        lines.append(f"{name}=={pins[name]}\n")
        print(f"{name}: declared >={core[name]}, installed {pins[name]}")
        if pins[name] != core[name]:
            higher.append(name)
            print(
                f"::error::{name}>={core[name]} resolves to {pins[name]} beside the "
                "other floors, so the declared floor cannot be installed or tested"
            )
    out_path.write_text("".join(lines), encoding="utf-8")
    return higher


def write_wheel_test_reqs(
    pyproject_path: Path = Path("pyproject.toml"),
    out_path: Path = Path("/tmp/test-requirements.txt"),
) -> Path:
    """Extract ``test, docs, vis, wavemap`` optional-dependency requirements into ``out_path``."""
    import tomllib

    extras = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))["project"]["optional-dependencies"]
    requirements = extras["test"] + extras["docs"] + extras["vis"] + extras["wavemap"]
    out_path.write_text("\n".join(requirements), encoding="utf-8")
    return out_path


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    qualifying = commands.add_parser(
        "qualifying-run", help="print the id of the passed main run a listing on stdin names")
    qualifying.add_argument("--sha", required=True, help="the commit the tag points at")
    same = commands.add_parser(
        "same-wheel", help="refuse a fetched wheel whose sha256 differs from the build artifact's")
    same.add_argument("built", type=Path)
    same.add_argument("fetched", type=Path)
    fi = commands.add_parser("floors-in", help="write declared core floors to /tmp/floors.in")
    fi.add_argument("--out", type=Path, default=Path("/tmp/floors.in"))
    fc = commands.add_parser("floors-check", help="verify resolved lock matches declared floors")
    fc.add_argument("--lock", type=Path, default=Path("/tmp/floors.lock"))
    fc.add_argument("--out", type=Path, default=Path("/tmp/floors.txt"))
    wt = commands.add_parser("wheel-test-reqs", help="write wheel suite requirements list")
    wt.add_argument("--pyproject", type=Path, default=Path("pyproject.toml"))
    wt.add_argument("--out", type=Path, default=Path("/tmp/test-requirements.txt"))
    args = parser.parse_args(argv)
    if args.command == "qualifying-run":
        print(qualifying_run_id(json.load(sys.stdin), args.sha))
    elif args.command == "same-wheel":
        problem = wheel_problem(args.built, args.fetched)
        if problem:
            print(f"FAIL: {problem}", file=sys.stderr)
            return 1
        print(f"{args.fetched.name}: sha256 matches the build artifact")
    elif args.command == "floors-in":
        write_floors_in(args.out)
    elif args.command == "floors-check":
        try:
            higher = check_floors_lock(args.lock, args.out)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        if higher:
            print(f"declared floors that do not hold: {higher}", file=sys.stderr)
            return 1
    elif args.command == "wheel-test-reqs":
        write_wheel_test_reqs(args.pyproject, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
