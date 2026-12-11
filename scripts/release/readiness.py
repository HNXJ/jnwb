"""Release readiness, stack/roadmap/receipt history, and containment checks."""
from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import tomllib
from typing import Iterable, List, Optional, Set, Tuple

from scripts.gates.boundary import git
from scripts.release.body import _version_tuple
from scripts.release.common import (
    REPO_ROOT,
    _ITEM_HEADING,
    _ITEM_SHAPED,
    _VERSION_RE,
    _get,
    _parse_todo_stack,
    _remove_tree,
    _split_cells,
    _text_at as _default_text_at,
    _todo_sections,
    jnwb_source_version,
)
from scripts.release.ci_status import CI_WORKFLOW_PATH, publication_continue_on_error


def _text_at(root: pathlib.Path, rev: str, path: str) -> Optional[str]:
    fn = _get("_text_at", _default_text_at)
    return fn(root, rev, path)


def check_known_gaps_hold(root: pathlib.Path = REPO_ROOT,
                          runner=subprocess.run) -> Tuple[bool, str]:
    """Run the recorded mutation gaps against HEAD in a throwaway worktree.

    A gap that has closed is an UNEXPECTED-KILL, which the harness reports as a failed run; so
    does a gap whose anchor has moved. Either way the record says something that is no longer
    true, and the release waits until it is corrected. The mutation happens in a detached
    worktree of HEAD, never in this checkout, because a mutant here is visible to anything else
    reading the tree.
    """
    scratch = pathlib.Path(tempfile.mkdtemp(prefix="jnwb-known-gaps-"))
    tree = scratch / "tree"
    add = runner(["git", "worktree", "add", "--detach", str(tree), "HEAD"],
                 cwd=str(root), capture_output=True, text=True)
    if add.returncode != 0:
        _remove_tree(scratch)
        return False, f"could not create a worktree of HEAD: {add.stderr.strip()}"
    # The administrative directory git keeps for the tree. On Windows it holds read-only
    # directories that `git worktree prune` cannot delete, so it is removed here by force.
    pointer = tree / ".git"
    admin = None
    if pointer.is_file():
        first = pointer.read_text(encoding="utf-8").splitlines()[0]
        if first.startswith("gitdir:"):
            admin = pathlib.Path(first.split(":", 1)[1].strip())
    try:
        res = runner([sys.executable, str(tree / "scripts" / "mutation_harness.py"),
                      "--known-gaps", "--worktree", str(tree)],
                     cwd=str(tree), capture_output=True, text=True)
        return res.returncode == 0, (res.stdout + res.stderr).strip()
    finally:
        _remove_tree(scratch)
        if admin is not None and admin.is_dir():
            _remove_tree(admin)
        runner(["git", "worktree", "prune"], cwd=str(root), capture_output=True, text=True)


OPEN_STACK = "artifacts/open_stack.md"
_SEPARATOR_CELL = re.compile(r"^:?-+:?$")


def _cells(line: str) -> Optional[List[str]]:
    stripped = line.strip()
    if not stripped.startswith("|"):
        return None
    return _split_cells(stripped)


def _table_cells(line: str) -> Optional[List[str]]:
    """The cells of a table line, blockquote markers removed; ``None`` for any other line."""
    body = line.lstrip(" \t>").strip()
    if not body.startswith("|"):
        return None
    return _split_cells(body)


def _is_separator(cells: Optional[List[str]]) -> bool:
    return bool(cells) and all(_SEPARATOR_CELL.match(cell) for cell in cells)


def table_data_rows(text: str) -> List[Tuple[int, str]]:
    """``(line number, line)`` for every table data row in ``text``.

    A table line is one whose first non-blank character, after any blockquote marker, is a
    ``|``. A data row is a table line that is neither a separator row nor a header; a header is
    the table line directly above a separator row. Prose does not count, whatever it contains.
    """
    lines = text.splitlines()
    cells = [_table_cells(line) for line in lines]
    rows = []
    for index, line in enumerate(lines):
        if cells[index] is None or _is_separator(cells[index]):
            continue
        if index + 1 < len(lines) and _is_separator(cells[index + 1]):
            continue
        rows.append((index + 1, line.strip()))
    return rows


def open_rows(root: pathlib.Path = REPO_ROOT) -> Optional[List[str]]:
    """Every table data row in the open stack, or ``None`` when the file is missing.

    A release requires none: a row leaves the stack by being repaired, by being shown false, or
    by moving into the todo stack as an item.
    """
    path = root / OPEN_STACK
    if not path.is_file():
        return None
    return _open_rows_in(path.read_text(encoding="utf-8"))


def _open_rows_in(text: str) -> List[str]:
    """:func:`open_rows` for the text of an open stack."""
    return [line[:120] for _, line in table_data_rows(text)]


# A release value written into a line without the `Release:` label: `required-0.2.7` as a
# bullet's own marker, or the prose form `Required for 0.2.7`.
_REQUIRED_MARKER = re.compile(
    r"(?<![\w-])[*_`]*required[*_`]*(?:-|\s+for[*_`]*\s+[*_`]*)v?(\d+(?:\.\d+)+)", re.IGNORECASE)

# A line that starts a list entry or a table row; any other non-blank line continues the one above.
_ENTRY_START = re.compile(r"^\s*(?:[-*+]\s|\d+[.)]\s|\|)")


def _logical_lines(body: List[str]) -> List[str]:
    """``body`` with each wrapped entry or paragraph joined onto one line, so a marker split
    across a line break is read whole."""
    joined: List[str] = []
    for line in body:
        if joined and joined[-1].strip() and line.strip() and not _ENTRY_START.match(line):
            joined[-1] = f"{joined[-1].rstrip()} {line.strip()}"
        else:
            joined.append(line)
    return joined


def required_work_outside_held_items(text: str) -> List[str]:
    """Lines that mark work required for this cycle or an earlier one, in a section that does
    not hold this cycle's release open.

    A section holds it open when it is an item whose release is anything but the deferred and
    release-step values, or a subsection of such an item. Anywhere else -- a deferred item, a
    release step, a subsection of either, or a section that is not an item -- a bullet marked
    ``required-<version>`` or ``Required for <version>`` is required work the item-level field
    does not report. A later version is that cycle's work and is not counted.
    """
    items = {i: r for i, _, r in _parse_todo_stack(text)[0]}
    cycle = _version_tuple(RELEASE_CYCLE)
    found = []
    for title, _, body, enclosing in _todo_sections(text):
        item = _ITEM_HEADING.match(title) if title is not None else None
        owner = item.group(1) if item else enclosing
        if owner is not None and items.get(owner) not in (DEFERRED_VALUE, RELEASE_STEP_VALUE):
            continue
        where = (f"{owner} [{items[owner]}]" if owner is not None
                 else "before the first heading" if title is None else repr(title[:40]))
        for line in _logical_lines(body):
            if any(_version_tuple(m.group(1)) <= cycle for m in _REQUIRED_MARKER.finditer(line)):
                found.append(f"{where}: {line.strip()[:60]!r}")
    return found


RELEASE_CYCLE = jnwb_source_version()
NEXT_CYCLE = "{}.{}.{}".format(
    *(int(p) + (i == 2) for i, p in enumerate(
        re.match(r"(\d+)\.(\d+)\.(\d+)", RELEASE_CYCLE).groups())))
RECEIPT_PATH = "artifacts/process/blocker_fixpoint_receipt.md"
# The path before the move to artifacts/process/. Its commits are part of the receipt's history,
# so the history reads take both paths: a single-path read starts at the move and loses the
# commit that recorded the finished row.
RECEIPT_PRE_MOVE_PATH = "artifacts/blocker_fixpoint_receipt.md"
RECEIPT_PATHS = (RECEIPT_PATH, RECEIPT_PRE_MOVE_PATH)
TODO_PATH = "artifacts/todo_stack.md"
# The files a commit may change after the closure pass without invalidating it. A committed
# receipt cannot name its own commit, so it names the one the pass ran against, and the commit
# that records it -- together with the todo-stack update the pass produced -- follows.
RECEIPT_MAY_FOLLOW = frozenset({RECEIPT_PATH, TODO_PATH})
# The two release values that do not hold this cycle open. A release step completes only after
# the tag, so STEP 0a cannot wait for it; any other cycle's value is not this cycle's.
DEFERRED_VALUE = f"deferred-{NEXT_CYCLE}"
RELEASE_STEP_VALUE = f"release-step-{RELEASE_CYCLE}"

#: Work deferred past the cycles the todo stack holds, one table row per item.
ROADMAP_PATH = "artifacts/roadmap.md"
ROADMAP_HEADER = ("ID", "Theme", "Defect", "Waits", "Release")
_ROADMAP_ID = re.compile(r"^\d\d-\d+$")
_ROADMAP_RELEASE = re.compile(r"^deferred-(\d+\.\d+\.\d+)$")
_BULLET = re.compile(r"^[ \t]*(?:>[ \t]*)*(?:[-*+]|\d+[.)])?[ \t]*")


def roadmap_rows(text: str, stack_ids: Iterable[str] = ()) -> Tuple[List[Tuple[str, str]],
                                                                     List[str]]:
    """``(rows, refused)`` read from roadmap text; each row is ``(id, release)``.

    A row is ``| id | theme | defect | waits | deferred-X.Y.Z |``. Refused: a table row other
    than the header and its separator that does not read as one, or an id-shaped line outside
    the table; a row with an empty ``waits`` cell; a version not later than this cycle; an id
    that appears twice, or also in ``stack_ids``; and any line marking work required. Only
    readable rows are returned, refused or not, so a caller that needs the ids still sees them.
    """
    rows: List[Tuple[str, str]] = []
    refused: List[str] = []
    cycle, stack, seen = _version_tuple(RELEASE_CYCLE), set(stack_ids), set()
    for lineno, line in enumerate(text.splitlines(), 1):
        if _REQUIRED_MARKER.search(line) or re.search(r"(?<![\w-])required-", line, re.I):
            refused.append(f"line {lineno} marks work required: {line.strip()[:60]!r}")
        cells = _cells(line)
        if cells is None:
            if _ITEM_SHAPED.match(_BULLET.sub("", line, count=1)):
                refused.append(f"line {lineno} is id-shaped outside the table: "
                               f"{line.strip()[:60]!r}")
            continue
        if tuple(cells) == ROADMAP_HEADER or (cells and all(_SEPARATOR_CELL.match(c)
                                                            for c in cells)):
            continue
        release = _ROADMAP_RELEASE.match(cells[4]) if len(cells) == 5 else None
        if not (release and _ROADMAP_ID.match(cells[0]) and cells[3]):
            refused.append(f"line {lineno} is not a readable row '| id | theme | defect | "
                           f"waits | deferred-X.Y.Z |': {line.strip()[:60]!r}")
            continue
        ident = cells[0]
        rows.append((ident, cells[4]))
        if _version_tuple(release.group(1)) <= cycle:
            refused.append(f"{ident} is deferred to {release.group(1)}, not later than "
                           f"{RELEASE_CYCLE}")
        if ident in seen or ident in stack:
            refused.append(f"{ident} appears twice" if ident in seen
                           else f"{ident} is also in {TODO_PATH}")
        seen.add(ident)
    return rows, refused


def blocker_fixpoint_receipt(root: pathlib.Path = REPO_ROOT) -> Tuple[Optional[str], Optional[int]]:
    """``(commit, new_blockers)`` from the closure-pass receipt, or ``(None, None)``.

    ``commit`` is the commit the pass ran against. A committed receipt cannot name its own
    commit, so :func:`receipt_commit_violation` decides whether it still stands for HEAD.
    """
    path = root / RECEIPT_PATH
    if not path.exists():
        return None, None
    return _receipt_fields(path.read_text(encoding="utf-8"))


def _receipt_fields(text: str) -> Tuple[Optional[str], Optional[int]]:
    """:func:`blocker_fixpoint_receipt` for the text of a receipt."""
    commit = re.search(r"^\|\s*commit\s*\|\s*`([0-9a-f]{40})`\s*\|", text, re.M)
    found = re.search(r"^\|\s*new release-blocking problems found\s*\|\s*(\d+)\s*\|", text, re.M)
    return (commit.group(1) if commit else None,
            int(found.group(1)) if found else None)


#: The receipt row naming the items the closure pass verified as finished, which the commit that
#: records the receipt then deletes from the todo stack: ``| finished after the pass | 12-34, 12-35 |``.
RECEIPT_FINISHED_FIELD = "finished after the pass"


def receipt_finished_items(text: str) -> Set[str]:
    """The item ids the receipt's ``finished after the pass`` row names; empty when it has none."""
    row = re.search(r"^\|\s*" + re.escape(RECEIPT_FINISHED_FIELD) + r"\s*\|([^|\n]*)\|", text,
                    re.M)
    return set(re.findall(r"(?<![\w-])\d\d-\d+(?![\w-])", row.group(1))) if row else set()


def receipt_commit_violation(root: pathlib.Path, commit: str,
                             head: Optional[str]) -> Optional[str]:
    """Why the receipt's commit does not stand for HEAD, or ``None`` when it does.

    It stands for HEAD when it is HEAD, or when it is an ancestor of HEAD and the only files
    changed since are the receipt and the todo stack (``git diff --name-only <commit> HEAD``).
    An unresolvable HEAD, an unknown commit and a commit off HEAD's history are refused.
    """
    if head is None:
        return (f"HEAD could not be resolved, so whether the closure pass recorded in "
                f"{RECEIPT_PATH} ran against the tree being released is unknown")
    if commit == head:
        return None

    if git("cat-file", "-e", f"{commit}^{{commit}}", cwd=root).returncode != 0:
        return (f"{RECEIPT_PATH} records commit {commit[:12]}, which this repository does not "
                "know, so the closure pass cannot be tied to the tree being released")
    ancestry = git("merge-base", "--is-ancestor", commit, head, cwd=root)
    if ancestry.returncode == 1:
        return (f"{RECEIPT_PATH} records commit {commit[:12]}, which is not an ancestor of HEAD "
                f"{head[:12]}: the closure pass ran against a different history")
    if ancestry.returncode != 0:
        return (f"whether {RECEIPT_PATH}'s commit {commit[:12]} is an ancestor of HEAD "
                f"{head[:12]} could not be determined: {ancestry.stderr.strip()[:120]}")
    diff = git("diff", "--name-only", "-z", commit, head, cwd=root)
    if diff.returncode != 0:
        return (f"the files changed between {RECEIPT_PATH}'s commit {commit[:12]} and HEAD "
                f"{head[:12]} could not be listed: {diff.stderr.strip()[:120]}")
    outside = sorted(set(filter(None, diff.stdout.split("\0"))) - RECEIPT_MAY_FOLLOW)
    if outside:
        return (f"{RECEIPT_PATH} records commit {commit[:12]}, and {len(outside)} file(s) other "
                f"than the receipt and {TODO_PATH} changed between it and HEAD {head[:12]}, so "
                "the closure pass did not run against the tree being released: "
                + ", ".join(outside[:8]) + (" ..." if len(outside) > 8 else ""))
    return None



def _todo_stack_at(root: pathlib.Path, rev: str) -> Optional[str]:
    """The todo stack's text at ``rev``, or ``None`` when git cannot show it there."""
    return _text_at(root, rev, TODO_PATH)


#: What STEP 0a reads. It reads each from HEAD, never from the working copy: an uncommitted edit
#: that deletes required items and adds a receipt would otherwise pass condition 3 for a commit
#: whose stacks still hold them.
STEP_0A_PATHS = (OPEN_STACK, TODO_PATH, ROADMAP_PATH, RECEIPT_PATH)

#: The committed peak-memory record, and the file that declares the version it must name.
PEAK_MEMORY_PATH = "artifacts/benchmarks/performance/peak_memory.json"
#: Where releases up to v0.2.12 kept the record; read only for a previous release.
PEAK_MEMORY_PATH_BEFORE_0_2_13 = "artifacts/benchmarks/peak_memory.json"
VERSION_PATH = "jnwb/__init__.py"


def peak_memory_record_violation(root: pathlib.Path, rev: str = "HEAD") -> Optional[str]:
    """Why the peak-memory record committed at ``rev`` was not taken for the version ``rev``
    declares, or ``None``. The record is refreshed on the clean tree after the version bump is
    committed, so a record naming another version is one the closure pass did not see refreshed."""
    record, init = _text_at(root, rev, PEAK_MEMORY_PATH), _text_at(root, rev, VERSION_PATH)
    declared = _VERSION_RE.search(init) if init is not None else None
    if declared is None:
        return (f"{VERSION_PATH} declares no __version__ at {rev}, so whether {PEAK_MEMORY_PATH} "
                "is this version's is unknown")
    try:
        recorded = json.loads(record)["jnwb_version"] if record is not None else None
    except (ValueError, KeyError, TypeError):
        recorded = None
    if recorded is None:
        return (f"{PEAK_MEMORY_PATH} is missing at {rev} or names no jnwb_version; run "
                "`python scripts/measure_peak_memory.py --write` and commit it")
    if recorded != declared.group(1):
        return (f"{PEAK_MEMORY_PATH} was taken for jnwb {recorded}, and {rev} declares "
                f"{declared.group(1)}; run `python scripts/measure_peak_memory.py --write` and "
                "commit it with the version")
    return None


#: The figure registry; each entry names the jnwb version its figure was rendered with.
FIGURE_REGISTRY_PATH = "scripts/figures/figure_registry.toml"


def figure_registry_violation(root: pathlib.Path, rev: str = "HEAD") -> Optional[str]:
    """Why the figures committed at ``rev`` were not rendered by the version ``rev`` declares, or
    ``None``. Between releases an entry keeps the version that rendered it; a release regenerates
    every figure, so each entry names the released version."""
    registry, init = _text_at(root, rev, FIGURE_REGISTRY_PATH), _text_at(root, rev, VERSION_PATH)
    declared = _VERSION_RE.search(init) if init is not None else None
    if declared is None:
        return (f"{VERSION_PATH} declares no __version__ at {rev}, so whether the figures in "
                f"{FIGURE_REGISTRY_PATH} are this version's is unknown")
    try:
        entries = tomllib.loads(registry) if registry is not None else {}
    except tomllib.TOMLDecodeError:
        entries = {}
    if not entries:
        return f"{FIGURE_REGISTRY_PATH} is missing, unreadable or empty at {rev}"
    stale = sorted(name for name, entry in entries.items()
                   if entry.get("jnwb_version") != declared.group(1))
    if stale:
        return (f"{len(stale)} figure(s) in {FIGURE_REGISTRY_PATH} were rendered by another jnwb than "
                f"{declared.group(1)}: {', '.join(stale[:8])}" + (" ..." if len(stale) > 8 else "")
                + "; run `python scripts/figures/generate_figures.py --write-registry` and commit it")
    return None


#: An operation's added MiB may grow by more than this fraction of the previous release's value, and
#: by at least the floor, only with a reason in the declared version's CHANGELOG.md section.
PEAK_MEMORY_GROWTH_FRACTION = 0.20
PEAK_MEMORY_GROWTH_FLOOR_MIB = 5.0
_RELEASE_TAG_RE = re.compile(r"^v\d+\.\d+\.\d+$")


def _previous_release_tag(root: pathlib.Path, rev: str, version: str) -> Optional[str]:
    """The newest ``vX.Y.Z`` tag that is an ancestor of ``rev`` and names a version other than
    ``version``, or ``None``."""
    listed = git("tag", "--list", "v*", cwd=root)
    if listed.returncode != 0:
        return None
    candidates = sorted(
        (tag for tag in listed.stdout.split() if _RELEASE_TAG_RE.match(tag) and tag[1:] != version),
        key=lambda tag: _version_tuple(tag[1:]), reverse=True)
    for tag in candidates:
        ancestry = subprocess.run(["git", "merge-base", "--is-ancestor", tag, rev], cwd=root,
                                  capture_output=True)
        if ancestry.returncode == 0:
            return tag
    return None


def _peak_rows(text: Optional[str]) -> Optional[dict]:
    """Each operation's added MiB in a peak-memory record, or ``None`` when the record is absent or
    holds no ``operations`` mapping with an ``added_mib`` for each operation."""
    try:
        operations = json.loads(text)["operations"]
        return {str(name): float(row["added_mib"]) for name, row in operations.items()}
    except (TypeError, ValueError, KeyError, AttributeError):
        return None


def _names_operation(section: str, name: str) -> bool:
    """Whether ``section`` names ``name`` as a whole token, not as the start of a longer name."""
    return re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", section) is not None


def peak_memory_growth_violations(root: pathlib.Path, rev: str = "HEAD") -> List[str]:
    """Why an operation's peak-memory growth since the previous release is unexplained; empty when
    none is.

    The previous release is the newest ``vX.Y.Z`` tag that is an ancestor of ``rev`` and names a
    version other than the one ``rev`` declares. An operation in both records is a violation when
    its added MiB rose by more than the fraction of the previous value and by at least the floor,
    unless the declared version's CHANGELOG.md section names it. An operation added or removed is
    not compared. Fails closed: when a record, the tag or the declared version cannot be read, the
    comparison is reported as not made.
    """
    # Local import: scripts/release_body.py imports this module, so a top-level import would cycle.
    from scripts.release_body import changelog_section

    declared = _VERSION_RE.search(_text_at(root, rev, VERSION_PATH) or "")
    if declared is None:
        return [f"{VERSION_PATH} declares no __version__ at {rev}, so the peak-memory growth "
                "against the previous release could not be compared"]
    version = declared.group(1)
    previous = _previous_release_tag(root, rev, version)
    if previous is None:
        return [f"no release tag v<X.Y.Z> other than {version} is an ancestor of {rev}, so the "
                "peak-memory growth against the previous release could not be compared"]
    before = _peak_rows(_text_at(root, previous, PEAK_MEMORY_PATH)
                        or _text_at(root, previous, PEAK_MEMORY_PATH_BEFORE_0_2_13))
    if before is None:
        return [f"{PEAK_MEMORY_PATH} (or {PEAK_MEMORY_PATH_BEFORE_0_2_13}) is absent or "
                f"unreadable at {previous}, the previous release, "
                "so the peak-memory growth could not be compared"]
    after = _peak_rows(_text_at(root, rev, PEAK_MEMORY_PATH))
    if after is None:
        return [f"{PEAK_MEMORY_PATH} is absent or unreadable at {rev}, so the peak-memory growth "
                f"against {previous} could not be compared"]
    changelog = _text_at(root, rev, "CHANGELOG.md")
    section = (changelog_section(changelog, version) if changelog is not None else None) or ""
    violations: List[str] = []
    for name in sorted(set(before) & set(after)):
        growth = after[name] - before[name]
        if growth <= PEAK_MEMORY_GROWTH_FRACTION * before[name] or growth < PEAK_MEMORY_GROWTH_FLOOR_MIB:
            continue
        if _names_operation(section, name):
            continue
        share = f"+{100 * growth / before[name]:.1f}%" if before[name] > 0 else "from zero"
        violations.append(
            f"{name}: added {before[name]:.1f} MiB at {previous} and {after[name]:.1f} MiB at "
            f"{rev}, {share} (the bound is {100 * PEAK_MEMORY_GROWTH_FRACTION:.0f}% and "
            f"{PEAK_MEMORY_GROWTH_FLOOR_MIB:.0f} MiB); name the operation in CHANGELOG.md's "
            f"{version} section with the reason")
    return violations


def uncommitted_paths(root: pathlib.Path) -> Optional[List[str]]:
    """Every path whose working copy differs from HEAD -- modified, staged, deleted, renamed or
    untracked and not ignored, or marked assume-unchanged or skip-worktree -- sorted, or ``None``
    when git cannot say.

    The whole tree, not only :data:`STEP_0A_PATHS`: the build in STEP 3 packages the working
    copy, so uncommitted code would ship under a receipt that names a commit without it.
    """
    status = git("status", "--porcelain", "-z", "--untracked-files=all", cwd=root)
    if status.returncode != 0:
        return None
    named = set()
    entries = iter(filter(None, status.stdout.split("\0")))
    for entry in entries:
        # `XY path`; a rename or copy is followed by its source as an entry of its own.
        named.add(entry[3:])
        if "R" in entry[:2] or "C" in entry[:2]:
            named.add(next(entries, ""))
    # `git status` does not report a file marked assume-unchanged or skip-worktree, however it was
    # edited. `ls-files -v` tags such a file with a lowercase letter or `S`, and every other
    # tracked file with `H`, so any other tag names the file.
    tags = git("ls-files", "-v", "-z", cwd=root)
    if tags.returncode != 0:
        return None
    for entry in filter(None, tags.stdout.split("\0")):
        if entry[:1] != "H":
            named.add(entry[2:])
    return sorted(filter(None, named))


def relabelled_after_receipt(root: pathlib.Path, commit: str, head: str,
                             finished: Iterable[str] = ()) -> List[str]:
    """Why the todo stack at HEAD does not carry the receipt's release values forward.

    The todo stack may change after the closure pass so that finished items can be deleted, but
    the pass judged what stays required. An item this cycle's release waited on at the receipt's
    commit (any value but the deferred and release-step ones) must carry the same value at HEAD,
    or be gone and named in ``finished``, the ids the receipt records as finished after the pass.
    A deletion alone cannot tell a finished item from a dropped one. Items added after the receipt
    are judged by condition 2 alone. A stack absent at either commit, or unreadable at the
    receipt's, is refused.
    """
    at_receipt, at_head = _todo_stack_at(root, commit), _todo_stack_at(root, head)
    if at_receipt is None or at_head is None:
        where = (f"the receipt's commit {commit[:12]}" if at_receipt is None
                 else f"HEAD {head[:12]}")
        return [f"{TODO_PATH} does not exist at {where}, so whether an item required for "
                f"{RELEASE_CYCLE} was relabelled after the closure pass is unknown"]
    before, unreadable = _parse_todo_stack(at_receipt)
    if unreadable:
        return [f"{len(unreadable)} section(s) of {TODO_PATH} at the receipt's commit "
                f"{commit[:12]} cannot be read, so whether one was relabelled after the closure "
                "pass is unknown: " + "; ".join(unreadable[:4])]
    held = {i: r for i, _, r in before if r not in (DEFERRED_VALUE, RELEASE_STEP_VALUE)}
    after = _parse_todo_stack(at_head)[0]
    changed = [f"{i}: {held[i][:40]} -> {r[:40]}" for i, _, r in after
               if i in held and r != held[i]]
    dropped = sorted(set(held) - {i for i, _, _ in after} - set(finished))
    violations = []
    if changed:
        violations.append(
            f"{len(changed)} todo item(s) held open for {RELEASE_CYCLE} at the receipt's commit "
            f"{commit[:12]} carry another release at HEAD {head[:12]}; only a new closure pass "
            "may relabel an item it judged, so finish and delete it or record a new receipt: "
            + "; ".join(changed[:8]) + (" ..." if len(changed) > 8 else ""))
    if dropped:
        violations.append(
            f"{len(dropped)} todo item(s) held open for {RELEASE_CYCLE} at the receipt's commit "
            f"{commit[:12]} are gone at HEAD {head[:12]}, and {RECEIPT_PATH} does not record them "
            f"under '{RECEIPT_FINISHED_FIELD}', so whether each was finished or dropped is "
            "unknown: " + ", ".join(dropped[:8]) + (" ..." if len(dropped) > 8 else ""))
    return violations + _finished_row_history(root, commit, head, set(finished), set(held))


def _finished_row_history(root: pathlib.Path, commit: str, head: str, finished: Set[str],
                          held: Set[str]) -> List[str]:
    """Why the receipt's finished row does not come from the closure pass, or ``[]``.

    Between the receipt's commit and HEAD the receipt changes in exactly one commit, and that
    commit deletes from the todo stack every id the row names; every such id was held open at the
    receipt's commit. A row written or extended later names deletions the pass never saw.
    """
    # `--full-history`, then kept only where the receipt differs from every parent. The default
    # simplification follows one side of a merge, so a receipt written on both sides counted as
    # one write; and a merge that only takes one side's receipt is not a write of its own.
    listed = git("rev-list", "--full-history", f"{commit}..{head}", "--", *RECEIPT_PATHS,
                 cwd=root)
    if listed.returncode != 0:
        return [f"the commits that changed {RECEIPT_PATH} after {commit[:12]} could not be "
                f"listed: {listed.stderr.strip()[:120]}"]

    def blob(rev: str) -> str:
        # The receipt's content at a commit, under whichever of its two paths holds it there. A
        # move commit carries the same blob at the new path, so it is not a write.
        for path in RECEIPT_PATHS:
            shown = git("rev-parse", "-q", "--verify", f"{rev}:{path}", cwd=root)
            if shown.returncode == 0:
                return shown.stdout.strip()
        return ""

    writes, parents_of = [], {}
    for rev in listed.stdout.split():
        # The commit's own parents; `--parents` on a path-limited walk prints rewritten ones.
        parents = git("rev-list", "--no-walk", "--parents", rev, cwd=root).stdout.split()[1:]
        if all(blob(rev) != blob(p) for p in parents):
            writes.append(rev)
            parents_of[rev] = parents
    if len(writes) != 1:
        return [f"{RECEIPT_PATH} changed in {len(writes)} commit(s) between the receipt's commit "
                f"{commit[:12]} and HEAD {head[:12]}; it is recorded once, by the commit that "
                "follows the closure pass"]
    violations = []
    unheld = sorted(finished - held)
    if unheld:
        violations.append(
            f"{RECEIPT_PATH} records as finished {len(unheld)} item(s) that were not held open at "
            f"its commit {commit[:12]}: " + ", ".join(unheld[:8]))
    ids_in = (lambda text: {i for i, _, _ in _parse_todo_stack(text)[0]} if text is not None
              else set())
    child = ids_in(_todo_stack_at(root, writes[0]))
    # Deleted by the recording commit means deleted against each of its parents: against the
    # first alone, a merge would count an item the other side had already deleted, and which
    # side is first is only the order the merge was made in.
    deleted = None
    for parent in parents_of[writes[0]] or [f"{writes[0]}^"]:
        gone = ids_in(_todo_stack_at(root, parent)) - child
        deleted = gone if deleted is None else deleted & gone
    kept = sorted((finished & held) - deleted)
    if kept:
        violations.append(
            f"{RECEIPT_PATH} records as finished {len(kept)} item(s) that the commit recording it, "
            f"{writes[0][:12]}, does not delete from {TODO_PATH}: " + ", ".join(kept[:8]))
    return violations


#: The action every PyPI publication step uses. A job with a step that uses it publishes.

def check_release_readiness(root: pathlib.Path = REPO_ROOT,
                            head: Optional[str] = None) -> List[str]:
    """AGENTS.md section 11 condition 3, as amended 2026-09-23.

    The open stack holds only problems not yet triaged; the record of a triaged problem is
    its repair, the commit that showed it false, or its todo entry. What is required,
    mechanically:

      1. the open stack exists and holds no table data row, in any section;
      2. no todo item is still required for this cycle, and every item's release is readable.
         An item is not required when it is deferred to the next cycle, or when it is this
         cycle's release step, which completes only after the tag; and no line inside such an
         item, or outside any item, marks work required for this cycle; and the roadmap exists
         and :func:`roadmap_rows` refuses none of its lines;
      3. the independent blocker-focused closure receipt exists and reports zero, and its
         commit is HEAD or an ancestor of HEAD that differs from it only in the receipt and
         the todo stack, where no item held open at the receipt's commit changed its release,
         and every one deleted since is one the receipt records as finished;
      4. the committed peak-memory record names the version HEAD declares, and no operation in it
         grew past the bound since the previous release without a reason in CHANGELOG.md;
      5. ``artifacts/changelog.d/`` holds nothing but its README, so every fragment is in CHANGELOG.md.
      6. the workflow at HEAD exists, and no publication job in it continues on error, so a failed
         upload cannot read as a release.

    Deliberately not a harness gate: this is false for almost all of a cycle, and a gate that
    fails every day is a gate people learn to skip.

    The stacks and receipt are read as committed at HEAD, and an uncommitted change anywhere in the
    working tree is itself a violation: the release is of a commit, and a working-copy edit is
    not in it.
    """
    violations: List[str] = []

    # 0. the evidence is what HEAD commits
    dirty = uncommitted_paths(root)
    if dirty is None:
        violations.append(
            "git cannot report whether the working tree has uncommitted changes, so whether "
            f"the tree being released, and the {', '.join(STEP_0A_PATHS)} STEP 0a reads from "
            "HEAD, are the ones in the working copy is unknown")
    elif dirty:
        violations.append(
            f"{len(dirty)} file(s) have uncommitted changes: {', '.join(dirty[:8])}"
            + (" ..." if len(dirty) > 8 else "") + ". The release, and the stacks and receipt "
            "STEP 0a reads, are the commit at HEAD; commit or discard the changes")

    # 1. the open stack holds no table data row
    open_text = _text_at(root, "HEAD", OPEN_STACK)
    if open_text is None:
        violations.append(
            f"{OPEN_STACK} is missing at HEAD, so whether any open row remains is unknown")
    elif _open_rows_in(open_text):
        rows = _open_rows_in(open_text)
        violations.append(
            f"{len(rows)} table row(s) remain in {OPEN_STACK}; each must be repaired, "
            "shown false, or moved into the todo stack: " + "; ".join(r[:40] for r in rows[:8])
            + (" ..." if len(rows) > 8 else ""))

    # 2. no required item remains
    todo = _text_at(root, "HEAD", TODO_PATH)
    if todo is None:
        violations.append(f"{TODO_PATH} is missing at HEAD, so whether any item is still "
                          f"required for {RELEASE_CYCLE} is unknown")
    items, unreadable = _parse_todo_stack(todo) if todo is not None else ([], [])
    # A value other than this cycle's `required-` is named, so a release step or a deferral
    # written for the wrong cycle says why it still counts.
    required = [f"{i} {t}" + ("" if r == f"required-{RELEASE_CYCLE}" else f" [{r[:40]}]")
                for i, t, r in items if r not in (DEFERRED_VALUE, RELEASE_STEP_VALUE)]
    if required:
        violations.append(
            f"{len(required)} todo item(s) are still required for {RELEASE_CYCLE}: "
            + "; ".join(required[:8]) + (" ..." if len(required) > 8 else ""))
    if unreadable:
        violations.append(
            f"{len(unreadable)} todo section(s) look like items but cannot be read, so whether "
            f"they are required for {RELEASE_CYCLE} is unknown: " + "; ".join(unreadable[:8])
            + (" ..." if len(unreadable) > 8 else ""))
    marked = required_work_outside_held_items(todo) if todo is not None else []
    if marked:
        violations.append(
            f"{len(marked)} line(s) mark work required for {RELEASE_CYCLE} or earlier inside a "
            "section that does not hold the release open, so the item's own field under-reports "
            "it: " + "; ".join(marked[:8]) + (" ..." if len(marked) > 8 else ""))
    roadmap = _text_at(root, "HEAD", ROADMAP_PATH)
    if roadmap is None:
        violations.append(f"{ROADMAP_PATH} is missing at HEAD, so whether work deferred past "
                          f"{NEXT_CYCLE} is recorded is unknown")
    else:
        refused = roadmap_rows(roadmap, {i for i, _, _ in items})[1]
        if refused:
            violations.append(
                f"{len(refused)} line(s) of {ROADMAP_PATH} are refused: " + "; ".join(refused[:8])
                + (" ..." if len(refused) > 8 else ""))

    # 3. the independent closure receipt
    receipt = _text_at(root, "HEAD", RECEIPT_PATH)
    commit, found = _receipt_fields(receipt) if receipt is not None else (None, None)
    if commit is None:
        violations.append(
            f"{RECEIPT_PATH} is missing at HEAD or states no commit; the blocker-focused "
            "fixpoint pass has not been recorded")
    else:
        stale = receipt_commit_violation(root, commit, head)
        if stale:
            violations.append(stale)
        elif commit != head:
            violations.extend(relabelled_after_receipt(root, commit, head,
                                                       receipt_finished_items(receipt)))
    if found is None:
        violations.append(f"{RECEIPT_PATH} does not state how many new release-blocking "
                          "problems the closure pass found")
    elif found != 0:
        violations.append(
            f"the closure pass found {found} new release-blocking problem(s); the fixpoint is "
            "zero NEW BLOCKERS, not zero new observations")

    # 4. the peak-memory record is this version's, and no operation in it grew past the bound
    stale_record = peak_memory_record_violation(root)
    if stale_record:
        violations.append(stale_record)
    else:
        violations.extend(peak_memory_growth_violations(root))
    stale_figures = figure_registry_violation(root)
    if stale_figures:
        violations.append(stale_figures)

    # 5. every changelog fragment has been assembled into CHANGELOG.md
    leftover = unassembled_fragments(root)
    if leftover is None:
        violations.append("git cannot list artifacts/changelog.d/ at HEAD, so whether every changelog "
                          "fragment reached CHANGELOG.md is unknown")
    elif leftover:
        violations.append(
            f"{len(leftover)} file(s) in artifacts/changelog.d/ at HEAD are not assembled into "
            f"CHANGELOG.md, so the release notes would omit them: {', '.join(leftover[:8])}"
            + (" ..." if len(leftover) > 8 else "") + ". Run scripts/assemble_changelog.py")

    # 6. no publication job continues on error, so a failed upload cannot read as a release
    workflow = _text_at(root, "HEAD", CI_WORKFLOW_PATH)
    if workflow is None:
        violations.append(f"{CI_WORKFLOW_PATH} is missing at HEAD, so whether a publication job "
                          "continues on error is unknown")
    else:
        try:
            violations.extend(publication_continue_on_error(workflow))
        except Exception as exc:  # noqa: BLE001 - an unreadable workflow is unknown, not clean
            violations.append(f"{CI_WORKFLOW_PATH} at HEAD cannot be read, so whether a "
                              f"publication job continues on error is unknown: {exc}")
    return violations


def check_release_facts() -> List[str]:
    """STEP 0a's fact condition: no typed fact is VIOLATED in release mode. An UNHELD fact whose
    item is due in this cycle (``RELEASE_CYCLE``) fails here; the everyday gate does not run it."""
    from scripts import build_fact_graph, fact_gate  # the fact gate imports this module, so the import is local

    _, results = fact_gate.run(package=build_fact_graph._checkout_jnwb(), release=True)
    return [f"fact {fact_id} is VIOLATED on the release check: {'; '.join(reasons)}"
            for fact_id, status, reasons in results if status == fact_gate.VIOLATED]


def main_ancestry_violations(root: pathlib.Path = REPO_ROOT,
                             head: Optional[str] = None) -> List[str]:
    """Why the commit being released drops a commit of ``main``; empty when it does not.

    ``main`` moves by merging ``dev`` into it. At a two-parent commit that is ``origin/main``
    (else ``main``) or whose first parent is, the first parent (the old ``main``) must be an
    ancestor of the second (``dev``). At any other commit, including a branch merged into ``dev``,
    ``origin/main`` (else ``main``) must be an ancestor of it; with neither, the answer is
    unknown and refused. Nothing here fetches.
    """
    target = head or "HEAD"
    listed = git("rev-list", "--parents", "-n", "1", target, cwd=root)
    words = listed.stdout.split()
    if listed.returncode != 0 or not words:
        return [f"{target[:12]} does not resolve, so whether it contains main is unknown"]
    full, parents = words[0], words[1:]
    ref = next((r for r in ("origin/main", "main")
                if git("rev-parse", "--verify", "--quiet", f"{r}^{{commit}}",
                       cwd=root).returncode == 0),
               None)
    if ref is None:
        return ["neither origin/main nor main resolves, so whether main is an ancestor of "
                "the commit being released is unknown"]
    main_sha = git("rev-parse", f"{ref}^{{commit}}", cwd=root).stdout.strip()
    # A merge commit is a release merge only when it is main or merges onto main; any other
    # two-parent commit (a branch merged into dev) is read as a plain commit.
    if len(parents) == 2 and main_sha in (full, parents[0]):
        container, contained = parents[1], parents[0]
        what = f"the first parent {contained[:12]} (the old main) of the merge {target[:12]}"
        where = f"its second parent {container[:12]}"
    else:
        contained, container = ref, target
        what, where = ref, target[:12]
    ancestry = git("merge-base", "--is-ancestor", contained, container, cwd=root)
    if ancestry.returncode == 0:
        return []
    if ancestry.returncode == 1:
        return [f"{what} is not an ancestor of {where}: bring main's commits into dev before "
                "releasing, so the release contains every commit on main"]
    return [f"whether {what} is an ancestor of {where} could not be determined: "
            f"{ancestry.stderr.strip()[:120]}"]


def unassembled_fragments(root: pathlib.Path = REPO_ROOT) -> Optional[List[str]]:
    """Files committed under ``artifacts/changelog.d/`` at HEAD other than its README, or ``None``.

    Anything else there is a change the assembled section does not carry. The exempt names are
    the assembler's own, imported rather than retyped.
    """
    from scripts.assemble_changelog import FRAGMENT_DIR, NOT_FRAGMENTS

    fragment_path = FRAGMENT_DIR.relative_to(REPO_ROOT).as_posix()
    listed = git("ls-tree", "-r", "--name-only", "HEAD", "--", fragment_path, cwd=root)
    if listed.returncode != 0:
        return None
    return sorted(name for name in listed.stdout.splitlines()
                  if pathlib.PurePosixPath(name).name not in NOT_FRAGMENTS)


def check_state_is_current(root: pathlib.Path = REPO_ROOT) -> List[str]:
    """Harness gate 20's rule, run first: a present ``artifacts/state.md`` records HEAD.

    The same function the harness runs, not a copy. The harness runs only after the suite, so a
    stale state file used to fail the release twelve to thirty minutes in; it costs a third of a
    second to find here. Imported late because the harness imports this module.
    """
    from scripts.harness_gate import check_state_file_head

    return check_state_file_head(root)


