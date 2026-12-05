"""Release-body metadata and live GitHub release claim checks."""
from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import tomllib
from typing import List, NamedTuple, Optional, Tuple

from scripts.gates.boundary import git
from scripts.release.common import REPO_ROOT, jnwb_source_version
from scripts.release.packaging import _FLOOR_RE

class ReleaseMetadata(NamedTuple):
    """What the package itself says, as the release body's claims will be judged against it."""

    name: str
    version: str
    python_floor: str
    python_ceiling: str
    python_supported: Tuple[str, ...]


def _version_tuple(value: str) -> Tuple[int, ...]:
    return tuple(int(part) for part in value.split("."))


def release_metadata(root: Optional[pathlib.Path] = None) -> ReleaseMetadata:
    """Derive the release's mechanically knowable facts from package metadata.

    Every field is read, never written down here. A second copy of the supported-Python
    window in this file would be the defect the body check exists to catch, one surface
    further in: a record lists four places in this repository asserting a stale gate count
    right now, each of them a replica that drifted because nothing derived it.

    The floor comes from ``requires-python`` and the ceiling from the highest versioned
    classifier. Harness gate 8 independently enforces that those two agree with each other,
    with ``.readthedocs.yaml`` and with the CI matrix, so reading them here adds a consumer
    of that invariant rather than a competing statement of it.
    """
    root = root or REPO_ROOT
    import tomllib

    with open(root / "pyproject.toml", "rb") as handle:
        project = tomllib.load(handle)["project"]

    requires = project.get("requires-python") or ""
    floor = re.search(r">=\s*(\d+\.\d+)", requires)
    if floor is None:
        raise RuntimeError(f"no minimum interpreter in requires-python {requires!r}")

    supported = sorted(
        {
            m.group(1)
            for m in re.finditer(
                r"Programming Language :: Python :: (\d+\.\d+)",
                "\n".join(project.get("classifiers", [])),
            )
        },
        key=_version_tuple,
    )
    if not supported:
        raise RuntimeError(f"{root / 'pyproject.toml'} declares no versioned Python classifier")

    return ReleaseMetadata(
        name=project["name"],
        version=jnwb_source_version(root),
        python_floor=floor.group(1),
        python_ceiling=supported[-1],
        python_supported=tuple(supported),
    )


def _normalize_distribution(name: str) -> str:
    """PEP 503 normalisation, so ``jnwb``, ``jnwb_`` and ``JNWB`` are one name."""
    return re.sub(r"[-_.]+", "-", name).lower()


#: An install instruction. The version pin is optional so an *unpinned* command is reported
#: rather than skipped -- "no `==` was found" must not read as "the version agrees".
_INSTALL_RE = re.compile(
    r"pip\s+install\s+(?:(?:-U|--upgrade|--pre)\s+)*"
    r"(?P<name>[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)"
    r"(?:\s*==\s*(?P<version>[0-9][A-Za-z0-9.!+-]*))?"
)

#: A statement about supported Python. Three shapes, distinguished because they claim
#: different things: a closed range ("3.12 through 3.14") claims a floor and a ceiling, an
#: open one ("3.12+", "3.12 or newer") claims only a floor, and a bare mention ("Python
#: 3.11") claims only that the version is relevant to this package.
_PY_SUPPORT_RE = re.compile(
    r"Python\s*(?P<ge>>=\s*)?(?P<low>\d+\.\d+)"
    r"(?:\s*(?:through|thru|to|[-‐-―])\s*(?P<high>\d+\.\d+)"
    r"|\s*(?P<plus>\+)"
    r"|(?P<ornewer>\s+or\s+(?:newer|later|above|higher)))?",
    re.IGNORECASE,
)


def _claims_a_floor(match: "re.Match[str]") -> bool:
    """Whether a matched statement asserts a support window rather than merely naming a version.

    Every open-ended form needs its own group. Leaving ``>=`` and "or newer" uncaptured made
    both parse as bare mentions: ``Python >=3.12`` then satisfied nothing, and a body whose
    only support statement used that spelling was reported as stating no range at all.
    """
    return any(match.group(name) for name in ("high", "plus", "ge", "ornewer"))


def check_release_body_claims(
    body: str,
    metadata: ReleaseMetadata,
    *,
    tag_name: Optional[str] = None,
    is_prerelease: Optional[bool] = None,
) -> List[str]:
    """Judge a release body's mechanically knowable claims against package metadata.

    Pure and offline: it takes the body as a string so the whole rule set is exercisable
    without a token, a network or a published release.

    Scope is deliberately the claims metadata can settle -- the distribution name and version
    in the install command, the supported-Python window, the tag, and whether the prerelease
    flag matches PEP 440. It does **not** judge the narrative: "120 entries", "18 survived"
    and "no API removals beyond those listed" are claims about the changelog and about an API
    diff, not about metadata, and inventing a source of truth for them here would be the
    replica this check exists to avoid.

    Absence is a violation, not a pass. A body stating no install command and no support
    range satisfies every comparison below by having nothing to compare, which is precisely
    the shape that lets a wrong body through. The v0.2.5 body shipped "Python 3.10 through
    3.14" against a ``>=3.12`` floor and no check read it.
    """
    from packaging.version import InvalidVersion, Version

    violations: List[str] = []

    installs = list(_INSTALL_RE.finditer(body))
    if not installs:
        violations.append(
            "the body states no `pip install` command, so its install instruction and the "
            f"version it pins cannot be checked. State one naming "
            f"{metadata.name}=={metadata.version}."
        )
    for match in installs:
        if _normalize_distribution(match.group("name")) != _normalize_distribution(metadata.name):
            violations.append(
                f"install command names distribution {match.group('name')!r}, but this package "
                f"is {metadata.name!r}"
            )
        pinned = match.group("version")
        if pinned is None:
            violations.append(
                f"install command `{match.group(0).strip()}` pins no version; a release body "
                f"must pin =={metadata.version} so the reader installs the release it describes"
            )
        elif pinned != metadata.version:
            violations.append(
                f"install command installs version {pinned}, but this release is "
                f"{metadata.version}"
            )

    statements = list(_PY_SUPPORT_RE.finditer(body))
    if not any(_claims_a_floor(m) for m in statements):
        violations.append(
            "the body states no Python support range, so its support claim cannot be checked. "
            f"State one, e.g. 'Python {metadata.python_floor} through {metadata.python_ceiling}'."
        )
    for match in statements:
        low, high = match.group("low"), match.group("high")
        if _claims_a_floor(match):
            if low != metadata.python_floor:
                violations.append(
                    f"{match.group(0).strip()!r} claims a {low} floor; pyproject.toml declares "
                    f">={metadata.python_floor}"
                )
            if high and high != metadata.python_ceiling:
                violations.append(
                    f"{match.group(0).strip()!r} claims a {high} ceiling; the highest classifier "
                    f"is {metadata.python_ceiling}"
                )
        elif low not in metadata.python_supported:
            violations.append(
                f"the body names Python {low}, which is not in the supported set "
                f"{list(metadata.python_supported)}"
            )

    if tag_name is not None and tag_name.lstrip("vV") != metadata.version:
        violations.append(
            f"release tag {tag_name!r} does not name the declared version {metadata.version}"
        )

    if is_prerelease is not None:
        try:
            expected = Version(metadata.version).is_prerelease
        except InvalidVersion:
            expected = None
        if expected is not None and bool(is_prerelease) != expected:
            violations.append(
                f"the release is marked prerelease={bool(is_prerelease)}, but version "
                f"{metadata.version} is "
                f"{'a prerelease' if expected else 'a final release'} under PEP 440"
            )

    return violations


#: The live check ran and its verdict is in ``violations``.
BODY_CHECKED = "checked"
#: The live check did not run. This is not a pass, and the two must never share a value:
#: ``artifacts/state.md``'s ``--check`` asserts ``"PASS" in out or "ERROR" in out``, which
#: both outcomes satisfy, and it has protected nothing for a cycle.
BODY_SKIPPED = "skipped"


class LiveBodyOutcome(NamedTuple):
    """Tri-state so a caller cannot read "could not check" as "checked and clean"."""

    status: str
    detail: str
    violations: List[str]


#: A GitHub remote: scp-like, ssh, git or https, with optional credentials. The owner and the
#: repository are read; credentials and ports are not, and a lookalike host does not match.
_GITHUB_REMOTE_RE = re.compile(
    r"^(?:(?:ssh|git|https?)://)?(?:[^@/\s]+@)?github\.com[:/]"
    r"(?P<owner>[^/\s]+)/(?P<repo>[^/\s]+?)(?:\.git)?/?$"
)


def github_repository(remote: str) -> Optional[str]:
    """``OWNER/REPO`` when ``remote`` is a GitHub remote, else ``None``."""
    match = _GITHUB_REMOTE_RE.match(remote.strip())
    return f"{match.group('owner')}/{match.group('repo')}" if match else None


def _origin_of(checkout: pathlib.Path, run) -> Optional[str]:
    try:
        result = run(["git", "remote", "get-url", "origin"], cwd=str(checkout),
                     capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def resolve_github_repository(root=None, runner=None) -> Tuple[Optional[str], str]:
    """``(OWNER/REPO, how)``, or ``(None, why)`` when no GitHub repository can be named.

    ``gh release view`` finds the repository from the checkout's remotes, and a ``git clone
    --shared`` has a local path as its origin, which gh cannot resolve. A local origin is followed
    once, to its own origin. The names are printed, never the URLs: a URL may carry credentials.
    """
    run = runner if runner is not None else subprocess.run
    start = pathlib.Path(root or REPO_ROOT)
    origin = _origin_of(start, run)
    if origin is None:
        return None, f"{start} has no origin remote"
    repo = github_repository(origin)
    if repo is not None:
        return repo, "origin is a GitHub remote"
    local = pathlib.Path(origin) if os.path.isabs(origin) else start / origin
    if not local.is_dir():
        return None, f"origin of {start} is not a GitHub remote or a local clone"
    upstream = _origin_of(local, run)
    if upstream is None:
        return None, f"origin {local} has no origin remote, so no GitHub repository can be named"
    repo = github_repository(upstream)
    if repo is None:
        return None, f"origin {local} is not a GitHub remote, so no repository can be named"
    return repo, f"origin is the local clone {local}, whose origin is a GitHub remote"


def check_live_release_body(
    metadata: ReleaseMetadata,
    runner=None,
    timeout: float = 30.0,
    repo: Optional[str] = None,
) -> LiveBodyOutcome:
    """Check the published release body for this version, or say why it was not checked.

    Every way of not reaching the release -- no ``gh``, no token, no network, no release
    published for this version yet -- returns ``BODY_SKIPPED`` with the reason. None of them
    fails the gate: before the tag exists there is no body to read, which is the normal
    pre-tag state rather than a defect. None of them passes it either. ``repo`` (``OWNER/REPO``)
    is passed to ``gh`` explicitly when given.
    """
    run = runner if runner is not None else subprocess.run
    tag = f"v{metadata.version}"
    command = ["gh", "release", "view", tag, "--json", "body,tagName,isDraft,isPrerelease"]
    if repo is not None:
        command += ["--repo", repo]
    try:
        result = run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        return LiveBodyOutcome(BODY_SKIPPED, "the `gh` CLI is not on PATH", [])
    except Exception as exc:  # noqa: BLE001 - any transport or tooling failure is "not checked"
        return LiveBodyOutcome(BODY_SKIPPED, f"`gh release view {tag}` failed: {exc}", [])

    if result.returncode != 0:
        reason = (result.stderr or result.stdout or "").strip().splitlines()
        return LiveBodyOutcome(
            BODY_SKIPPED,
            f"`gh release view {tag}` exited {result.returncode}: "
            f"{reason[0] if reason else 'no diagnostic'}",
            [],
        )

    try:
        payload = json.loads(result.stdout)
    except ValueError as exc:
        return LiveBodyOutcome(BODY_SKIPPED, f"`gh release view {tag}` returned non-JSON: {exc}", [])

    violations = check_release_body_claims(
        payload.get("body") or "",
        metadata,
        tag_name=payload.get("tagName"),
        is_prerelease=payload.get("isPrerelease"),
    )
    detail = f"tag {payload.get('tagName')!r}, draft={payload.get('isDraft')}"
    return LiveBodyOutcome(BODY_CHECKED, detail, violations)


#: The workflow whose jobs constitute "CI passed". One file, read rather than summarised:
#: a list of required job names written down here would drift from the matrix the moment a
#: Python version is added, and drift silently, because a leg nobody asks about is a leg
#: nobody misses.
