"""Package-index, archive-manifest, dependency-floor, and wheel-install release checks."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib
import urllib.error
import urllib.request
import zipfile
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

from scripts.release.common import (
    INDEX_SKIPPED,
    PYPI_JSON_URL,
    REPO_ROOT,
    REQUIRED_EXTRAS,
    SKIP_INDEX_ENV,
    _get,
    _record_skip,
    _remove_tree,
    jnwb_source_version,
    log,
)

def published_versions(name: str = "jnwb", timeout: float = 30.0) -> Optional[Set[str]]:
    """Versions the index already serves, or ``None`` when it could not be reached.

    ``None`` is not "nothing is published". The caller must treat an unreachable index as
    unverified rather than clear, or the gate passes hardest exactly when the network is
    down.
    """
    url = PYPI_JSON_URL.format(name=name)
    _urllib = _get("urllib", urllib)
    try:
        with _urllib.request.urlopen(url, timeout=timeout) as response:
            payload = json.load(response)
    except _urllib.error.HTTPError as exc:
        if exc.code == 404:
            return set()  # never published; a first release is not a collision
        return None
    except Exception:  # noqa: BLE001 - any transport failure is "unverified"
        return None
    return set(payload.get("releases", {}))


def unreleased_entry_lines(changelog: Optional[str] = None) -> List[str]:
    """Non-empty lines under ``## [Unreleased]``, up to the next ``## `` heading."""
    text = changelog if changelog is not None else (
        REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    body = text.partition("## [Unreleased]")[2]
    end = body.find("\n## ")
    if end != -1:
        body = body[:end]
    return [line for line in body.splitlines() if line.strip()]


def check_version_is_not_already_published(
    version: str,
    published: Optional[Set[str]],
    unreleased: Optional[List[str]] = None,
) -> List[str]:
    """Two distributions can never share a version string.

    Split from the network call so the suite can exercise every branch without reaching the
    index, and so an offline run has one named way through rather than a silent one.
    """
    if published is None:
        if os.environ.get(SKIP_INDEX_ENV) == "1":
            _record_skip(INDEX_SKIPPED)
            return []
        return [
            f"the package index could not be reached, so it is unknown whether {version} "
            f"is already published. Set {SKIP_INDEX_ENV}=1 to build anyway."
        ]
    if version not in published:
        return []
    pending = unreleased if unreleased is not None else unreleased_entry_lines()
    detail = (
        f" and CHANGELOG.md has {len(pending)} non-empty lines under [Unreleased], so the "
        f"two would not even carry the same contents"
        if pending else ""
    )
    return [
        f"version {version} is already on the index{detail}. Bump "
        f"jnwb/__init__.py and move [Unreleased] under a new heading before building a "
        f"release."
    ]


#: Post-publication mode, for the gate run after the tag is published: the version is then on the
#: index by design, and the index's files must hold what this tag builds.
POST_PUBLICATION_FLAG = "--published"


def archive_content_digest(path: pathlib.Path) -> str:
    """A sha256 over a wheel's or sdist's members, by name and content, not over its bytes.

    Two setuptools builds of one commit differ in archive bytes (member timestamps) and, from a
    Windows checkout, in line endings carried into the metadata; so each member's content is read
    with CRLF as LF, and a wheel's ``RECORD``, which hashes the other members, is left out.
    """
    entries: List[Tuple[str, str]] = []
    name = path.name
    if name.endswith(".whl"):
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                if not info.is_dir() and not info.filename.endswith(".dist-info/RECORD"):
                    data = archive.read(info).replace(b"\r\n", b"\n")
                    entries.append((info.filename, hashlib.sha256(data).hexdigest()))
    elif name.endswith((".tar.gz", ".tgz")):
        with tarfile.open(path) as archive:
            for member in archive.getmembers():
                if member.isfile():
                    data = archive.extractfile(member).read().replace(b"\r\n", b"\n")
                    entries.append((member.name, hashlib.sha256(data).hexdigest()))
    else:
        raise ValueError(f"{name} is neither a wheel nor an sdist")
    listing = "".join(f"{member}\0{sha}\n" for member, sha in sorted(entries))
    return hashlib.sha256(listing.encode("utf-8")).hexdigest()


def fetch_served_content_digest(entry: dict) -> Tuple[Optional[str], Optional[str]]:
    """``(content digest, None)`` for one file the index serves, or ``(None, reason)``.

    The file is downloaded, checked against the sha256 the index records for it, and read with
    :func:`archive_content_digest`.
    """
    name = str(entry.get("filename") or "")
    url = entry.get("url")
    recorded = (entry.get("digests") or {}).get("sha256")
    if not url:
        return None, f"{name}: the index gives no URL for it"
    workdir = pathlib.Path(tempfile.mkdtemp(prefix="jnwb-served-"))
    _urllib = _get("urllib", urllib)
    try:
        target = workdir / name
        try:
            with _urllib.request.urlopen(url, timeout=120) as response:
                target.write_bytes(response.read())
        except (_urllib.error.URLError, OSError) as exc:
            return None, f"{name}: download failed ({type(exc).__name__})"
        actual = hashlib.sha256(target.read_bytes()).hexdigest()
        if actual != recorded:
            return None, f"{name}: the download's sha256 {actual} is not the index's {recorded}"
        return archive_content_digest(target), None
    finally:
        _remove_tree(workdir)


def check_index_matches_tag_build(
    version: str,
    payload: Optional[dict],
    build: Callable[[], Tuple[Optional[Dict[str, str]], List[str]]],
    fetch: Optional[Callable[[dict], Tuple[Optional[str], Optional[str]]]] = None,
) -> List[str]:
    """Post-publication 0b: a version the index serves is accepted only as the same contents.

    ``payload`` is the index's JSON (:func:`package_releases`), ``None`` when unreachable. ``build``
    runs only for a version the index serves, and returns ``(digests, problems)`` as
    :func:`build_tag_digests` does: archive content digests by file name. ``fetch`` (default
    :func:`fetch_served_content_digest`) gives the same digest for a served file. An unpublished
    version is not a collision and is not built.
    """
    fetch = fetch if fetch is not None else _get("fetch_served_content_digest", fetch_served_content_digest)
    if payload is None:
        if os.environ.get(SKIP_INDEX_ENV) == "1":
            _record_skip(INDEX_SKIPPED)
            return []
        return [
            f"the package index could not be reached, so the files it serves for {version} are "
            f"unverified. Set {SKIP_INDEX_ENV}=1 to proceed without them."
        ]
    releases = payload.get("releases") or {}
    if version not in releases:
        return []
    digests, problems = build()
    if digests is None:
        return problems or [f"no distribution was built for {version}"]
    if not digests:
        return [f"the build of {version} produced no distribution, so nothing can be matched"]
    served = {str(entry.get("filename") or ""): entry for entry in releases[version] or []}
    problems = []
    for name in sorted(set(served) | set(digests)):
        if name not in digests:
            problems.append(
                f"{name}: the index serves it for {version}, but the tag's build does not produce it")
        elif name not in served:
            problems.append(
                f"{name}: the tag's build produces it, but the index does not serve it for {version}")
        elif not (served[name].get("digests") or {}).get("sha256"):
            problems.append(f"{name}: the index records no sha256 for it")
        else:
            content, why = fetch(served[name])
            if content is None:
                problems.append(why or f"{name}: the served file could not be read")
            elif content != digests[name]:
                problems.append(
                    f"{name}: the served contents {content} differ from the tag's build {digests[name]}")
    return problems


def build_tag_digests(
    version: str,
    root: Optional[pathlib.Path] = None,
    runner=None,
) -> Tuple[Optional[Dict[str, str]], List[str]]:
    """``(filename -> archive content digest, [])`` for the distributions built from tag
    ``v<version>``, or ``(None, reasons)``.

    The build reads the working tree, so it is the tag's build only when HEAD is the commit the
    tag names. Any other HEAD is refused rather than built.
    """
    run = runner if runner is not None else subprocess.run
    tree = pathlib.Path(root or REPO_ROOT)
    tag = f"v{version}"

    def resolve(spec: str) -> Optional[str]:
        result = run(["git", "rev-parse", "--verify", "--quiet", spec], cwd=str(tree),
                     capture_output=True, text=True, timeout=60)
        return result.stdout.strip() if result.returncode == 0 else None

    head = resolve("HEAD")
    tagged = resolve(f"{tag}^{{commit}}")
    if tagged is None:
        return None, [f"tag {tag} does not resolve, so the index files cannot be matched to it; "
                      f"fetch the tag and re-run"]
    if head is None or head.lower() != tagged.lower():
        return None, [f"HEAD {(head or 'unresolved')[:12]} is not the commit {tag} names "
                      f"({tagged[:12]}); run the gate at the tag"]
    outdir = pathlib.Path(tempfile.mkdtemp(prefix="jnwb-tag-build-"))
    try:
        result = run([sys.executable, "-m", "build", "--outdir", str(outdir), str(tree)],
                     cwd=str(tree), capture_output=True, text=True)
        if result.returncode != 0:
            return None, [f"building {tag} failed (exit {result.returncode})"]
        try:
            digests = {path.name: archive_content_digest(path)
                       for path in sorted(outdir.iterdir()) if path.is_file()}
        except (ValueError, zipfile.BadZipFile, tarfile.TarError) as exc:
            return None, [f"the build of {tag} produced an unreadable distribution: {exc}"]
        return digests, []
    finally:
        _remove_tree(outdir)


#: Directory names that must not appear as a path component anywhere in a distribution.
#: Matched on components rather than as substrings: the previous rule searched for
#: ``/tests/``, which no wheel entry contains -- wheel entries have no leading distribution
#: directory, so ``"/tests/" in "tests/__init__.py"`` is False and a wheel carrying the whole
#: suite passed. Component matching also stops the reverse error, where ``artifacts`` would
#: reject a module legitimately named ``foo_artifacts.py``.
FORBIDDEN_COMPONENTS = frozenset({
    # Every `prune` target in MANIFEST.in. The two lists said different things: the gate
    # never rejected `site` or `_build`, which the sdist prunes.
    "tests", "scripts", "artifacts", "omission", "site", "_build",
    # Build, cache and checkout noise. `.lab_bundle_build` is the directory that actually
    # exists; the old rule caught it only because `.lab` was a substring match.
    "dist", ".git", ".github", ".venv", ".pytest_cache", ".ruff_cache", "__pycache__",
    ".lab", ".lab_bundle_build", "outputs",
    # The repository's example scripts and data, which neither a wheel nor an sdist may carry. No
    # package directory is named `examples` or `data`; one added later would be refused here.
    "examples", "data",
    # The repository's working rules and the skills about working on this repository. All
    # stay out of the sdist; a component match on the file and folder names catches each
    # one wherever a manifest change puts it.
    "AGENTS.md", "jnwb-fact-action", "jnwb-review",
})

#: Pollution markers forbidden anywhere in an entry name, including inside a file name.
#: These are not directories, so a component check would be the weaker rule here.
FORBIDDEN_SUBSTRINGS = ("omission", "_unused")


def forbidden_entries(names: Iterable[str]) -> List[str]:
    """Every archive entry that must not ship, each with the rule that rejected it.

    Entries are split on both separators. A zip written by a tool that did not normalise
    paths can carry backslashes, and splitting on ``/`` alone would read
    ``tests\\test_x.py`` as a single component and miss it.
    """
    problems = []
    for name in names:
        parts = [part for part in re.split(r"[\\/]+", name) if part and part != "."]
        hit = next((part for part in parts if part in FORBIDDEN_COMPONENTS), None)
        if hit is not None:
            problems.append(f"{name}: forbidden path component {hit!r}")
            continue
        token = next((t for t in FORBIDDEN_SUBSTRINGS if t in name), None)
        if token is not None:
            problems.append(f"{name}: forbidden token {token!r}")
    return problems


#: A dependency floor written as ``name>=version``. Anything else -- an unpinned requirement,
#: an extra reference like ``jnwb[all]`` -- states no floor and is nothing to check.
_FLOOR_RE = re.compile(r"^([A-Za-z0-9_.\-]+)\s*>=\s*([0-9][^\s,;\[]*)")


def declared_dependency_floors() -> List[Tuple[str, str, str]]:
    """``(extra, name, floor)`` for every ``>=`` pin in pyproject.toml.

    ``extra`` is ``""`` for a core dependency, so a failure says where the pin lives.
    """
    import tomllib

    with open(REPO_ROOT / "pyproject.toml", "rb") as fh:
        project = tomllib.load(fh)["project"]

    groups = [("", project.get("dependencies", []))]
    for extra, items in (project.get("optional-dependencies") or {}).items():
        groups.append((extra, items))

    floors = []
    for extra, items in groups:
        for item in items:
            match = _FLOOR_RE.match(item.strip())
            if match:
                floors.append((extra, match.group(1), match.group(2)))
    return floors


def interpreter_floor_tag(requires_python: Optional[str] = None) -> str:
    """The cp tag of the oldest interpreter this package claims to support.

    Derived from ``requires-python`` rather than written down: a floor check that hardcodes
    ``cp312`` keeps passing after the support window moves, which is the drift that produced
    the defect it exists to catch.
    """
    import tomllib

    if requires_python is None:
        with open(REPO_ROOT / "pyproject.toml", "rb") as fh:
            requires_python = tomllib.load(fh)["project"]["requires-python"]
    match = re.search(r">=\s*(\d+)\.(\d+)", requires_python or "")
    if not match:
        raise RuntimeError(f"no minimum interpreter in requires-python {requires_python!r}")
    return f"cp{match.group(1)}{match.group(2)}"


def package_releases(name: str, timeout: float = 30.0) -> Optional[dict]:
    """Every release of a package, or ``None`` when the index is unreachable."""
    url = PYPI_JSON_URL.format(name=name)
    _urllib = _get("urllib", urllib)
    try:
        with _urllib.request.urlopen(url, timeout=timeout) as response:
            return json.load(response)
    except _urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {"releases": {}}  # no such package at all
        return None
    except Exception:  # noqa: BLE001
        return None


def lowest_release_satisfying(payload: dict, floor: str) -> Optional[str]:
    """The oldest final release at or above ``floor`` -- what a minimal resolution installs.

    A ``>=`` pin is a lower bound, not a version that has to exist: ``pytest-xdist>=3.0`` is
    satisfied by ``3.0.2`` and there is no ``3.0`` on the index. Checking the literal floor
    string reported that as missing, which is a fact about PyPI's URL scheme rather than about
    whether the requirement can be installed.
    """
    from packaging.version import InvalidVersion, Version

    try:
        wanted = Version(floor)
    except InvalidVersion:
        return None
    candidates = []
    for version in payload.get("releases", {}):
        try:
            parsed = Version(version)
        except InvalidVersion:
            continue
        if parsed.is_prerelease or parsed.is_devrelease:
            continue
        if parsed >= wanted:
            candidates.append((parsed, version))
    if not candidates:
        return None
    return min(candidates)[1]


def check_floor_is_installable(
    name: str,
    floor: str,
    payload: Optional[dict],
    tag: str,
    extra: str = "",
) -> List[str]:
    """A declared floor must be installable on the interpreter the package declares.

    Seven core floors and two extras were copied from an older support window and never
    re-derived: ``scipy>=1.8.0`` declares ``requires_python '>=3.8,<3.11'``, which contradicts
    ``requires-python = ">=3.12"`` outright, and six more ship no wheel any 3.12 can use.
    Nothing noticed, because the resolutions in use are years above the floors.

    What is checked is the oldest release the pin allows, because that is what a resolver
    asked for a minimal install would choose.
    """
    where = f"{name}>={floor}" + (f" [{extra}]" if extra else "")
    if payload is None:
        if os.environ.get(SKIP_INDEX_ENV) == "1":
            _record_skip(INDEX_SKIPPED)
            return []
        return [f"{where}: the index could not be reached, so the floor is unverified"]

    resolved = lowest_release_satisfying(payload, floor)
    if resolved is None:
        return [f"{where}: the index serves no release satisfying that floor"]

    files = payload.get("releases", {}).get(resolved) or []
    # Per-file, because that is where the index records it on this endpoint.
    declared = ""
    for entry in files:
        declared = str(entry.get("requires_python") or "") or declared
    urls = files
    if resolved != floor:
        where = f"{where} (oldest allowed: {resolved})"
    if _python_excluded(declared, tag):
        return [
            f"{where}: that release declares requires_python {declared!r}, which excludes the "
            f"{tag} this package requires"
        ]

    tags: Set[str] = set()
    for entry in urls:
        filename = entry.get("filename", "")
        if filename.endswith(".whl"):
            tags.update(filename.rsplit("-", 3)[1].split("."))
    if tags & {tag, "py3", "py2"}:
        return []
    return [
        f"{where}: no {tag} or pure-python wheel; that release ships {sorted(tags) or 'no wheel'}"
    ]


def _python_excluded(requires_python: str, tag: str) -> bool:
    """Whether ``requires_python`` rules out the interpreter named by ``tag``.

    Only the upper bound is read. A lower bound below the floor is the normal case, and an
    exact parse of every specifier form is a packaging library's job, not a gate's.
    """
    if not requires_python:
        return False
    major, minor = int(tag[2]), int(tag[3:])
    for clause in requires_python.split(","):
        clause = clause.strip()
        match = re.match(r"^<\s*(\d+)\.(\d+)", clause)
        if match and (major, minor) >= (int(match.group(1)), int(match.group(2))):
            return True
        match = re.match(r"^<=\s*(\d+)\.(\d+)", clause)
        if match and (major, minor) > (int(match.group(1)), int(match.group(2))):
            return True
    return False



def declared_extra_requirements(extras=REQUIRED_EXTRAS) -> List[str]:
    """Distribution names pyproject.toml declares for the given extras."""
    import re
    import tomllib

    with open(REPO_ROOT / "pyproject.toml", "rb") as fh:
        pyproject = tomllib.load(fh)
    optional = pyproject.get("project", {}).get("optional-dependencies", {})

    names: List[str] = []
    for extra in extras:
        for spec in optional.get(extra, []):
            if spec.lstrip().startswith("jnwb["):
                continue                      # self-referential aggregate (the `all` extra)
            name = re.split(r"[<>=!~\[;\s]", spec.strip(), maxsplit=1)[0]
            if name and name not in names:
                names.append(name)
    return names


def verify_declared_environment(extras=REQUIRED_EXTRAS) -> List[str]:
    """Return declared tooling distributions absent from the RUNNING interpreter.

    Release qualification must inspect the environment it claims to qualify. The supported-Python
    contract lives in pyproject.toml and CI (which installs ``.[test,docs]`` on every matrix
    leg) -- not in whatever happens to be installed on the machine invoking this script. An
    interpreter missing declared tooling does not fail loudly; it silently produces a different
    and better-looking result, because a test that cannot import its tool reports one failure
    rather than exercising the surface it was written for.

    This is not hypothetical: an RC audit measured "1 failed, 1021 passed" against a receipt of
    "1026 passed, 1 skipped" purely because the invoking 3.12 interpreter lacked the declared
    ``docs`` tooling. Both numbers were honest; only one described the declared environment.

    Scope, deliberately narrow: this is a PRESENCE check on the distributions named by the
    extras -- it answers "is the tooling installed here at all". It does NOT prove every
    dependency constraint is satisfied, does not read version specifiers, and does not detect a
    conflicting or broken dependency graph. ``pip check`` in STEP 6, run against the isolated
    wheel installation, remains the authoritative installed-distribution consistency check. Use
    this to stop a qualification run that would measure the wrong environment, not as evidence
    that the environment is fully correct.
    """
    from importlib.metadata import PackageNotFoundError, distribution

    missing: List[str] = []
    for name in declared_extra_requirements(extras):
        try:
            distribution(name)
        except PackageNotFoundError:
            missing.append(name)
    return missing



def check_resolves_under(resolved: str, purelib: str) -> None:
    """Exit unless `import jnwb` resolved under `purelib`, the installed package root.

    A tutorial that fell back to the checkout would pass STEP 8 while testing the source tree;
    the message names both paths so the fallback is visible. An empty purelib resolves to the
    cwd, and an empty or "None" resolution is no evidence at all, so both are refused first.
    """
    if not purelib or not resolved or resolved == "None":
        raise SystemExit(f"cannot verify where jnwb resolved: resolved={resolved!r}, purelib={purelib!r}")
    if not pathlib.Path(resolved).resolve().is_relative_to(pathlib.Path(purelib).resolve()):
        raise SystemExit(f"jnwb resolved to {resolved}, outside the installed package root {purelib}")


def isolated_env() -> dict:
    """The caller's environment without PYTHONPATH. Each process the gate runs in the isolated
    venv gets it, so a checkout on PYTHONPATH cannot satisfy `import jnwb` there."""
    return {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}


def check_jnwb_installed(purelib: str) -> None:
    """Exit unless the wheel's jnwb package is under `purelib`, the venv's site-packages.

    pip skips a wheel whose requirement the checkout's egg-info already meets, so an install
    that reports success does not prove the package reached the venv.
    """
    if not (pathlib.Path(purelib) / "jnwb" / "__init__.py").is_file():
        raise SystemExit(f"jnwb is not installed in the isolated venv: no jnwb/__init__.py under {purelib}")


