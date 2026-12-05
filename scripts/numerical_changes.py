#!/usr/bin/env python3
"""Generate ``docs/numerical_changes.md`` from ``[results change]`` entries in ``CHANGELOG.md``
and ``artifacts/archive/changelog_archive.md``.

Usage:
    python scripts/numerical_changes.py --write
    python scripts/numerical_changes.py --check
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = REPO_ROOT / "CHANGELOG.md"
ARCHIVE = REPO_ROOT / "artifacts" / "archive" / "changelog_archive.md"
OUT_PATH = REPO_ROOT / "docs" / "numerical_changes.md"

_VERSION_RE = re.compile(r"^## \[(\d+(?:\.\d+)+)\]")
_TAG_RE = re.compile(
    r"^- \[results change(?::\s*([^\]]+))?\]\s+(.+)$"
)
_CODE_SPAN_RE = re.compile(r"`([^`]+)`")


def _extract_entries(text: str) -> list[tuple[str, str, str, str]]:
    """Return ``(version, symbol_or_file, description, seed_kind)`` tuples in document order."""
    entries: list[tuple[str, str, str, str]] = []
    version = None
    for raw in text.splitlines():
        vm = _VERSION_RE.match(raw)
        if vm:
            version = vm.group(1)
            continue
        if not version:
            continue
        tm = _TAG_RE.match(raw.strip())
        if not tm:
            continue
        seed_kind = (tm.group(1) or "").strip()
        body = tm.group(2).strip()
        if not seed_kind:
            m_tail = re.search(r"\((deterministic|seed-dependent)\)\.?$", body)
            if m_tail:
                seed_kind = m_tail.group(1)
                body = body[: m_tail.start()].strip()
            else:
                seed_kind = "unspecified"
        codes = _CODE_SPAN_RE.findall(body)
        symbol_or_file = f"`{codes[0]}`" if codes else "—"
        desc = body.rstrip(".")
        if body.startswith(f"`{codes[0]}`: ") if codes else False:
            desc = body[len(f"`{codes[0]}`: "):].rstrip(".")
            if len(codes) >= 2 and (codes[0].endswith(".py") or "/" in codes[0]):
                symbol_or_file = f"`{codes[1]}` (`{codes[0]}`)"
        elif len(codes) >= 2 and (codes[-1].endswith(".py") or "/" in codes[-1]):
            symbol_or_file = f"`{codes[0]}` (`{codes[-1]}`)"
        desc = desc.replace("|", "\\|")
        entries.append((version, symbol_or_file, desc, seed_kind))
    return entries


def _ver_key(ver: str) -> tuple[int, ...]:
    return tuple(int(p) for p in ver.split("."))


def render(
    changelog_text: str | None = None,
    archive_text: str | None = None,
) -> str:
    """Render ``docs/numerical_changes.md`` newest release first."""
    cl = changelog_text if changelog_text is not None else CHANGELOG.read_text(encoding="utf-8")
    ar = archive_text if archive_text is not None else (
        ARCHIVE.read_text(encoding="utf-8") if ARCHIVE.is_file() else ""
    )
    rows = _extract_entries(cl)
    if "## [" in ar:
        rows.extend(_extract_entries(ar[ar.index("## ["):]))
    # Sort newest version first while preserving within-version order.
    indexed = sorted(enumerate(rows), key=lambda item: (_ver_key(item[1][0]), -item[0]), reverse=True)
    lines = [
        "# Numerical changes",
        "",
        "Release-by-release index of changes that alter numerical outputs, generated from "
        "the `[results change]` entries in `CHANGELOG.md` and `artifacts/archive/changelog_archive.md`.",
        "",
        "| Version | Symbol or file | Numerical change | Seed kind |",
        "|---|---|---|---|",
    ]
    for _, (ver, sym, desc, kind) in indexed:
        lines.append(f"| `{ver}` | {sym} | {desc} | `{kind}` |")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="write docs/numerical_changes.md")
    mode.add_argument("--check", action="store_true", help="exit 1 if docs/numerical_changes.md drifts")
    args = parser.parse_args(argv)
    expected = render()
    if args.write:
        OUT_PATH.write_text(expected, encoding="utf-8")
        print(f"wrote {OUT_PATH.relative_to(REPO_ROOT)} ({len(_extract_entries(CHANGELOG.read_text(encoding='utf-8')))} changelog entries)")
        return 0
    if not OUT_PATH.is_file() or OUT_PATH.read_text(encoding="utf-8") != expected:
        print("FAIL: docs/numerical_changes.md drifts from CHANGELOG.md; run python scripts/numerical_changes.py --write", file=sys.stderr)
        return 1
    print("PASS: docs/numerical_changes.md matches CHANGELOG.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
