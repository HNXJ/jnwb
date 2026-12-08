#!/usr/bin/env python3
"""Documentation form gate: the rules of ``docs/documentation_form.md`` a machine can settle.

Twelve checks, each run against a repository root (the live tree from the command line, a seeded
fixture tree from the suite):

  1. Vocabulary (F5). No superseded surface form from the contract's vocabulary table survives
     in the prose of the documentation corpus.
  2. Heading depth (F1). No heading deeper than ``###`` outside fenced code, indented up to three
     spaces or not.
  3. Navigation (N1, N2, N3, N5). Every top-level ``nav`` entry of ``mkdocs.yml`` is a group,
     every group holds pages and no further groups, no group holds fewer than two pages, and
     every local target resolves to a file under ``docs/``. N3 is checked through its premise:
     the contract derives it from N1 "given every page is in a group", so a page outside a
     group fails. N4 is a review item.
  4. Figure theme independence (G2). Every image a page shows is a light/dark pair
     (``#only-light`` and ``#only-dark``, the dark file named ``<stem>.dark.png``, both on
     disk), or is listed in ``THEME_NEUTRAL`` with a reason, or is unsuffixed on a page of
     ``LIGHT_ONLY_PAGES`` whose light-only line is on the page. A figure file referenced without a
     scheme fragment is shown the same under both schemes, unless its page is light-only. An inline ``<svg>`` passes only
     when every color it draws with comes from the theme (``currentColor``, ``var(...)``,
     ``none``, ``transparent``, ``inherit``). Every fixed color a figure generator writes
     outside its per-theme table reads on both page backgrounds. G1 (transparent corners) stays
     with ``tests/test_figure_form.py``, which reads the pixels.
  5. Parallel facts in prose (F2, partly). A paragraph in which three or more distinct inline
     code subjects each open a clause with the same kind of predicate ("`a` returns ...,
     `b` returns ..., `c` returns ...") states comparable facts that belong in a table.
  6. Slop lexicon (F8). No term of the contract's slop lexicon appears, as a whole word in any
     case, in the prose of the documentation corpus, the skills included.
  7. Validation detail (F9). No page under ``docs/`` but ``references.md`` names a path under
     the evidence or benchmarks folders of ``artifacts/``.
  8. Concept headings (F10). On each concept page, every H2 but ``References`` is numbered and
     no H3 is.
  9. Module headings (F11). On each concept page, an H2 names a module (``jnwb.x`` or
     ``jnwb/x.py``) or a class, never a function: a function is named in an H3.
  10. Repeated table rows (F12). No data row of an authored page appears in two of its tables.
  11. References (F13). A page under ``docs/`` that cites a source ends with a ``## References``
      section, and a page that cites none has none. ``references.md``, the list itself, is not read.
  12. Micrometers (F14). No micrometre unit (the abbreviation, the micro sign or the LaTeX symbol)
      in the prose of a page. Code spans, code blocks, identifiers and link targets are not prose.

**What check 5 does not see.** It is a detector for one shape, tuned to report nothing on the
live tree, and F2 stays a review item beyond it:

* Only inline-code subjects count. "The median is ..., the mean is ..., the mode is ..." is
  three comparable facts with plain-English subjects and is not reported.
* Only paragraphs are read. Lists, table cells, admonition bodies (indented), block quotes and
  HTML blocks are skipped, so a bulleted list of three "`x` returns ..." items is not reported.
* Only the predicates in ``_PREDICATES`` open a clause. "`a` gives ..." is not seen.
* Facts spread across paragraphs or sentences joined by other punctuation are not counted
  together.
* It cannot judge comparability. Three code subjects with a listed predicate in one paragraph
  are reported whether or not the facts are of one kind; the fix is a table or a rewrite.

**One implementation per rule.** This module holds the readers (the corpus, the vocabulary table,
the navigation, the themed-image patterns, the prose stripper, the fixed-color legibility test)
and the rule that uses each. The tests under ``tests/`` call these functions and add the guards
that show each reader reaches what it claims to read; they restate no rule. The root parameter
lets each rule be shown to fail on a seeded fixture tree.

Exit code 0 when every check passes, 1 otherwise. A check that raises is reported ERROR and
the others still run.
"""

from __future__ import annotations

import ast
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Optional, Sequence, Tuple

import numpy as np
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))  # never insert(0): pyproject sets pythonpath = ["."]
from scripts.stack_parse import cells as _cells  # noqa: E402

CONTRACT = Path("docs") / "documentation_form.md"

#: Generated from `jnwb.__all__` by `scripts/generate_api_md.py`. An edit to it is discarded by
#: the next build, so the corpus carries it under its full path and the fix goes to the generator.
GENERATED = "api.md"

#: Images shown identically under both palette schemes, each with the reason that is safe.
THEME_NEUTRAL: Dict[str, str] = {
    "assets/jnwb-logo.png": "the project mark: transparent ground and a mid-tone mark, the same "
                            "file the theme header shows under both schemes",
}

#: Pages whose figure is one unsuffixed PNG that `jnwb.vis` exports with a light-only theme, by
#: page name under `docs/`, each with the line the page states its theme by. An unsuffixed image
#: passes only on a page here whose line is on the page; the line's absence is a violation.
LIGHT_ONLY_PAGES: Dict[str, str] = {
    "vis.md": ("The theme is light only: every figure has an opaque white background "
               "and near-black text,"),
}

#: The sources that write a figure colour, relative to the root: the figure generators and the
#: style module that holds the palette they draw with.
GENERATORS: Tuple[Path, ...] = (Path("scripts") / "figures" / "generate_figures.py",
                                Path("scripts") / "figures" / "_figs_quickstart.py",
                                Path("scripts") / "figures" / "figure_style.py")

#: A themed figure on a page, as a Markdown image line or an `<img>` tag: (stem, ".dark", scheme).
#: A page below `docs/` reaches `assets/` through `../`; the stem keeps it, relative to the page.
IMAGE_LINE = re.compile(
    r"^!\[[^\]]*\]\(((?:\.\./)*assets/[^)\s]+?)(\.dark)?\.png#only-(light|dark)\)$", re.M)
IMG_TAG = re.compile(r'<img src="((?:\.\./)*assets/[^"]+?)(\.dark)?\.png#only-(light|dark)"')
#: A figure file referenced with no scheme fragment, in a link, an image or an attribute.
BARE_FIGURE = re.compile(
    r"[(\"]((?:\.\./)*assets/(?:figures/[^)\s\"#]+|jnwb_quickstart[^)\s\"#]*)\.png)[)\"]")

#: Page backgrounds of the built site (`docs/_theme_override.css`), by theme.
PAGE = {"light": "#ffffff", "dark": "#1b1b1b"}
MIN_FIXED_CONTRAST = 2.0

Result = Tuple[List[str], str]


# ------------------------------------------------------------------------------- prose


_FENCE = re.compile(r"^```.*?^```", re.S | re.M)
_HTML = re.compile(r"<[^>]+>")
_MATH_BLOCK = re.compile(r"\$\$.*?\$\$", re.S)
_MATH_INLINE = re.compile(r"\$[^$\n]+\$")
_LINK_TARGET = re.compile(r"\]\([^)]*\)")
_INLINE_CODE = re.compile(r"`[^`\n]*`")
_SNIPPET = re.compile(r"^--8<--.*$", re.M)
_FENCE_BLOCK = re.compile(r"^```[^\n]*\n(.*?)^```", re.S | re.M)
#: A whole-line or trailing `#` comment inside a fenced block. A `#` inside a string literal is
#: not excluded; across the comment lines in `docs/*.md` that produces no false positive.
_FENCE_COMMENT = re.compile(r"#(.*)$", re.M)


def prose(text: str) -> str:
    """Everything on a page that a reader reads as English.

    Code is not prose and is not renameable: a parameter called `n_times` is the API's word, not
    the documentation's. Stripped, in order: fenced blocks, snippet includes, HTML tags and their
    attributes, display and inline math, markdown link *targets* (the text survives), and
    inline code spans.
    """
    text = _FENCE.sub(" ", text)
    text = _SNIPPET.sub(" ", text)
    text = _HTML.sub(" ", text)
    text = _MATH_BLOCK.sub(" ", text)
    text = _MATH_INLINE.sub(" ", text)
    text = _LINK_TARGET.sub("]", text)
    text = _INLINE_CODE.sub(" ", text)
    return text


def fenced_comments(text: str) -> str:
    """The comment text inside fenced code blocks, which `prose` strips along with the code."""
    return "\n".join(
        comment
        for block in _FENCE_BLOCK.findall(text)
        for comment in _FENCE_COMMENT.findall(block)
    )


_FENCE_LINE = re.compile(r"^ {0,3}(```|~~~)")


def unfenced_lines(text: str) -> Iterator[Tuple[int, str]]:
    """(line number, line) for every line outside fenced code, fence markers excluded."""
    in_fence = False
    for number, line in enumerate(text.splitlines(), start=1):
        if _FENCE_LINE.match(line):
            in_fence = not in_fence
        elif not in_fence:
            yield number, line


# ------------------------------------------------------------------------------ corpus


def _authored_pages(docs: Path) -> List[Path]:
    """`docs/*.md` without the generated reference, then `docs/tutorials/*.md`."""
    return ([p for p in sorted(docs.glob("*.md")) if p.name != GENERATED]
            + sorted((docs / "tutorials").glob("*.md")))


def _page_name(docs: Path, page: Path) -> str:
    return page.relative_to(docs).as_posix()


def corpus(root: Path) -> List[Tuple[str, str]]:
    """The pages the vocabulary, heading and slop rules apply to, as (name, text).

    | Surface | Read by | Fix goes to |
    |---|---|---|
    | `docs/*.md` and `docs/tutorials/*.md` | readers of the site | the page |
    | `README.md` | readers of the repository | the page |
    | fenced code comments of those pages | readers copying the code | the page |
    | `docs/api.md` | readers of the reference | the generator or a docstring |
    | `skills/*/SKILL.md` and `skills/*/references/*.md` | agents routing to the library | the skill file |
    | `examples/tutorials/*.py` | readers of the tutorials | the script |
    | `scripts/figures/_figs_quickstart.py` | readers who run `--quickstart` | the script |

    A tutorial page is its own prose around a ``--8<--`` include of the script; the include is
    stripped from the prose and the script is scanned as its own surface. The generated
    reference is named by its full path, never its bare name: the distinction is what sends a
    fix to the generator.
    """
    docs = root / "docs"
    authored_pages = [(_page_name(docs, p), p.read_text(encoding="utf-8"))
                      for p in _authored_pages(docs)]
    pages = list(authored_pages)
    readme = root / "README.md"
    if readme.is_file():
        pages.append(("README.md", readme.read_text(encoding="utf-8")))
    for name, text in authored_pages:
        comments = fenced_comments(text)
        if comments.strip():
            pages.append((f"{name} (code comments)", comments))
    generated = docs / GENERATED
    if generated.is_file():
        pages.append((f"docs/{GENERATED}", generated.read_text(encoding="utf-8")))
    for skill in sorted((root / "skills").glob("*/SKILL.md")):
        pages.append((f"skills/{skill.parent.name}/SKILL.md", skill.read_text(encoding="utf-8")))
    for ref in sorted((root / "skills").glob("*/references/*.md")):
        pages.append((f"skills/{ref.parent.parent.name}/references/{ref.name}",
                      ref.read_text(encoding="utf-8")))
    # Every example script a reader runs or copies: the tutorials and each top-level example
    # module (the quickstart). Read from the folders, so a new script is read without an edit.
    examples = root / "examples"
    for script in sorted([*examples.glob("*.py"), *(examples / "tutorials").glob("*.py")]):
        pages.append((script.relative_to(root).as_posix(), script.read_text(encoding="utf-8")))
    quickstart = root / "scripts" / "figures" / "_figs_quickstart.py"
    if quickstart.is_file():
        pages.append((quickstart.relative_to(root).as_posix(), quickstart.read_text(encoding="utf-8")))
    import json
    for nb in sorted((examples / "notebooks").glob("*.ipynb")):
        try:
            cells = json.loads(nb.read_text(encoding="utf-8")).get("cells", [])
        except (OSError, ValueError):
            continue
        md_text = "\n\n".join(
            "".join(c.get("source", []))
            for c in cells
            if c.get("cell_type") == "markdown"
        )
        if md_text.strip():
            pages.append((nb.relative_to(root).as_posix(), md_text))
    return pages


# ------------------------------------------------------------------ vocabulary table


#: The heading the vocabulary table sits under in the contract, matched as a whole line.
VOCABULARY_HEADING = "## Vocabulary"
VOCABULARY_HEADING_LINE = re.compile(rf"^{re.escape(VOCABULARY_HEADING)}\s*$", re.M)
BACKTICKED = re.compile(r"`([^`]+)`")


class VocabularyRow:
    """One concept: the surface forms to use, and the ones that are superseded.

    `preferred` is a tuple because English inflects: `normalize`, `normalized` and
    `normalization` are one surface form for F5, and what F5 forbids is `normalise`.
    """

    def __init__(self, concept: str, preferred: Tuple[str, ...], superseded: Tuple[str, ...]):
        self.concept = concept
        self.preferred = preferred
        self.superseded = superseded

    @property
    def head(self) -> str:
        """The form named first, used in the message a violation prints."""
        return self.preferred[0]

    def __repr__(self) -> str:  # pragma: no cover - diagnostic only
        return f"VocabularyRow({self.concept!r}, {self.preferred!r}, {self.superseded!r})"


def vocabulary_section(contract_text: str) -> Optional[str]:
    """The text under the vocabulary heading, or None when the heading is absent."""
    match = VOCABULARY_HEADING_LINE.search(contract_text)
    if match is None:
        return None
    return contract_text[match.end():].split("\n## ", 1)[0]


def parse_vocabulary(contract_text: str) -> List[VocabularyRow]:
    """The rows of the contract's vocabulary table: concept, accepted forms, superseded forms."""
    section = vocabulary_section(contract_text)
    if section is None:
        return []
    rows = []
    for line in section.splitlines():
        line = line.strip()
        if not line.startswith("|") or "|---" in line:
            continue
        cells = _cells(line)
        if len(cells) != 3 or cells[0].lower() == "concept":
            continue
        preferred = BACKTICKED.findall(cells[1])
        superseded = BACKTICKED.findall(cells[2])
        if preferred and superseded:
            rows.append(VocabularyRow(cells[0], tuple(preferred), tuple(superseded)))
    return rows


def word(term: str) -> "re.Pattern[str]":
    """Match `term` as a whole word, case-insensitively.

    `\\b` treats `_` as a word character, so `n_times` inside `fig_n_times_plot` does not match,
    which is right: those are identifiers rather than prose. A superseded form is matched
    exactly; an unlisted inflection is closed by adding it to the contract's table, not by a
    matcher that guesses at English (`analyse` plus `s` is "analyses", the plural of "analysis").
    """
    return re.compile(rf"\b{re.escape(term)}\b", re.I)


_REFERENCE_HEADER = re.compile(r"^\|\s*Reference\s*\|")


def cited_works_removed(text: str) -> str:
    """`text` without the first cell of each row of a table headed ``| Reference |``.

    That cell is a citation, and a cited title keeps its source's spelling ("Analysing the
    information flow ..."); the other cells are jnwb's prose and stay.
    """
    out: List[str] = []
    in_references = False
    for line in text.split("\n"):
        if not line.startswith("|"):
            in_references = False
        elif _REFERENCE_HEADER.match(line):
            in_references = True
        elif in_references:
            cells = line.split(" | ", 1)
            line = "| " + cells[1] if len(cells) == 2 else line
        out.append(line)
    return "\n".join(out)


def vocabulary_violations(pages: List[Tuple[str, str]], rows: List[VocabularyRow]) -> List[str]:
    """Every superseded surface form still in the prose, named with its page.

    The row's preferred form is removed from the text before its superseded forms are hunted;
    without that, a row whose superseded form is a substring of its preferred one (`unit` inside
    `single unit`) reports every correct use as a violation.
    """
    found: List[str] = []
    for name, text in pages:
        stripped = prose(cited_works_removed(text))
        for row in rows:
            scrubbed = stripped
            for good in row.preferred:
                scrubbed = word(good).sub(" ", scrubbed)
            for bad in row.superseded:
                if word(bad).search(scrubbed):
                    found.append(f"{name}: {bad!r} -- {row.concept} is written {row.head!r}")
    return sorted(set(found))


# ------------------------------------------------------------------------ 1. vocabulary


def check_vocabulary(root: Path) -> Result:
    rows = parse_vocabulary((root / CONTRACT).read_text(encoding="utf-8"))
    if not rows:
        return [f"no vocabulary rows parsed from {CONTRACT.as_posix()}; F5 has nothing to "
                "check against"], ""
    pages = corpus(root)
    return vocabulary_violations(pages, rows), (
        f"PASS: vocabulary (F5): no superseded form of {len(rows)} concepts in "
        f"{len(pages)} pages.")


# ---------------------------------------------------------------------- 2. heading depth


#: An ATX heading deeper than ``###``; up to three leading spaces still make a heading.
_DEEP_HEADING = re.compile(r"^ {0,3}#{4,}(?:\s|$)")


def check_heading_depth(root: Path) -> Result:
    pages = corpus(root)
    deep = [f"{name}:{number}: {line.strip()}"
            for name, text in pages
            for number, line in unfenced_lines(text)
            if _DEEP_HEADING.match(line)]
    return deep, f"PASS: heading depth (F1): no heading below ### in {len(pages)} pages."


# -------------------------------------------------------------------------- 3. navigation


def pages_under(node) -> List[str]:
    """Every string leaf of a ``nav`` node, in order: the targets, local or not."""
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [p for value in node.values() for p in pages_under(value)]
    if isinstance(node, list):
        return [p for item in node for p in pages_under(item)]
    return []


def is_external(target: str) -> bool:
    """A nav target that is a URL, not a file under ``docs/``."""
    return re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) is not None


def nav_entries(mkdocs: Path) -> list:
    """The parsed ``nav`` of ``mkdocs``. YAML drops comments, so a commented entry is not one."""
    config = yaml.safe_load(mkdocs.read_text(encoding="utf-8")) or {}
    return config.get("nav") or []


def nav_targets(mkdocs: Path) -> List[str]:
    """Every local ``.md`` file on the parsed nav of ``mkdocs``, in order, as written."""
    return [t for t in pages_under(nav_entries(mkdocs))
            if t.endswith(".md") and not is_external(t)]


def mkdocs_patterns(mkdocs: Path, key: str) -> List[str]:
    """The gitignore-style lines under ``key`` (``exclude_docs``, ``not_in_nav``), without
    comments and blanks."""
    config = yaml.safe_load(mkdocs.read_text(encoding="utf-8")) or {}
    return [line.strip() for line in (config.get(key) or "").splitlines()
            if line.strip() and not line.strip().startswith("#")]


def mkdocs_spec(mkdocs: Path, key: str):
    """The matcher MkDocs builds from ``key``: gitignore semantics, so ``*.md``, ``/top.md``,
    ``dir/`` and ``!keep.md`` all mean what they mean there. Needs ``pathspec``, which MkDocs
    brings with the ``docs`` extra."""
    import pathspec

    config = yaml.safe_load(mkdocs.read_text(encoding="utf-8")) or {}
    return pathspec.GitIgnoreSpec.from_lines((config.get(key) or "").splitlines())


def nav_groups(mkdocs: Path) -> List[Tuple[str, list]]:
    """The top-level ``{title: children}`` entries of the nav."""
    return [(title, children) for entry in nav_entries(mkdocs) if isinstance(entry, dict)
            for title, children in entry.items()]


def check_navigation(root: Path) -> Result:
    nav = nav_entries(root / "mkdocs.yml")
    if not nav:
        return ["mkdocs.yml has no nav entries"], ""
    violations: List[str] = []
    targets: List[str] = []
    groups = 0
    for entry in nav:
        if not (isinstance(entry, dict) and len(entry) == 1
                and isinstance(next(iter(entry.values())), list)):
            violations.append(f"N3: top-level entry outside a group: {entry!r}")
            targets.extend(pages_under(entry))
            continue
        (title, children), = entry.items()
        groups += 1
        pages = pages_under(children)
        targets.extend(pages)
        for child in children:
            if isinstance(child, dict) and not all(isinstance(v, str) for v in child.values()):
                violations.append(f"N1: group {title!r} nests a further group: {list(child)}")
            elif not isinstance(child, (str, dict)):
                violations.append(f"N1: group {title!r} holds an entry that is not a page: "
                                  f"{child!r}")
        if len(pages) < 2:
            violations.append(f"N2: group {title!r} holds {len(pages)} page(s)")
    local = [t for t in targets if not is_external(t)]
    for target in local:
        if not (root / "docs" / target).is_file():
            violations.append(f"N5: nav target docs/{target} does not exist")
    return violations, (
        f"PASS: navigation (N1, N2, N3, N5): {groups} groups, depth two, {len(local)} targets, "
        "all resolving, none holding one page.")


# ------------------------------------------------------------------------------ 4. figures


_MD_IMAGE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)")
_IMG_SRC = re.compile(r"<img\b[^>]*\bsrc=\"([^\"]+)\"")
_SVG = re.compile(r"<svg\b.*?</svg>", re.S | re.I)
_SVG_COLOR = re.compile(r"\b(fill|stroke|stop-color|color)\s*[=:]\s*[\"']?\s*([^\"';>\s]+)", re.I)
_THEME_COLORS = {"none", "currentcolor", "transparent", "inherit"}


def _local(src: str) -> bool:
    return not is_external(src)


def hex_colour(value: str, in_colour_argument: bool = False) -> Optional[str]:
    """The colour a string literal names, or None. A one-letter name counts only as an argument
    named for a colour, where it cannot be anything else."""
    import matplotlib.colors as mcolors

    if re.fullmatch(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})", value):
        return mcolors.to_hex(value)
    if value.lower() in mcolors.CSS4_COLORS or value.startswith(("xkcd:", "tab:")):
        try:
            return mcolors.to_hex(value)
        except ValueError:
            return None
    if in_colour_argument and value in mcolors.BASE_COLORS:
        return mcolors.to_hex(value)
    return None


def luminance(colour: str) -> float:
    import matplotlib.colors as mcolors

    rgb = np.array(mcolors.to_rgb(colour))
    lin = np.where(rgb <= 0.03928, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return float(0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2])


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


COLOUR_ARGUMENTS = {"color", "colors", "c", "facecolor", "edgecolor", "labelcolor", "fc", "ec",
                    "markerfacecolor", "markeredgecolor", "mfc", "mec"}


def themes_node(tree):
    """The value assigned to ``THEMES`` in a parsed generator, or None."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "THEMES"
                                                for t in node.targets):
            return node.value
    return None


def illegible_literals(source: str) -> List[str]:
    """Colour literals outside a `THEMES` table that fail contrast on either page."""
    tree = ast.parse(source)
    table = themes_node(tree)
    in_table = {id(n) for n in ast.walk(table)} if table is not None else set()
    in_colour_argument = set()
    for kw in (n for n in ast.walk(tree) if isinstance(n, ast.keyword)):
        if kw.arg in COLOUR_ARGUMENTS:
            in_colour_argument.update(id(n) for n in ast.walk(kw.value))
    offenders = []
    for node in ast.walk(tree):
        if (not (isinstance(node, ast.Constant) and isinstance(node.value, str))
                or id(node) in in_table):
            continue
        colour = hex_colour(node.value, id(node) in in_colour_argument)
        if colour is None:
            continue
        worst = min(contrast(colour, bg) for bg in PAGE.values())
        if worst < MIN_FIXED_CONTRAST:
            offenders.append(f"line {node.lineno}: {node.value} (contrast {worst:.2f})")
    return offenders


def check_figures(root: Path) -> Result:
    docs = root / "docs"
    violations: List[str] = []
    shown: Dict[Tuple[str, str], set] = {}
    light_only = 0
    for page in sorted(docs.rglob("*.md")):
        name = page.relative_to(docs).as_posix()
        text = page.read_text(encoding="utf-8")
        body = "\n".join(line for _, line in unfenced_lines(text))
        paired: Counter = Counter()
        for stem, dark, scheme in IMAGE_LINE.findall(body) + IMG_TAG.findall(body):
            if (scheme == "dark") != bool(dark):
                violations.append(f"{name}: {stem} shows the {'dark' if dark else 'light'} file "
                                  f"under #only-{scheme}")
            shown.setdefault((name, stem), set()).add(scheme)
            paired[f"{stem}{dark}.png#only-{scheme}"] += 1
        for src in _MD_IMAGE.findall(body) + _IMG_SRC.findall(body):
            path = src.split("#", 1)[0]
            themed = src.endswith(("#only-light", "#only-dark"))
            if not _local(src) or path in THEME_NEUTRAL:
                continue
            if paired[src] > 0:  # counted, so a second reference of one src is read on its own
                paired[src] -= 1
                continue
            if themed:
                # Shown under one scheme in a form the pairing above does not read (mid-line,
                # outside `assets/`, not a PNG), so its partner cannot be confirmed.
                violations.append(f"{name}: {src} is shown under one scheme in a form whose "
                                  "light/dark partner cannot be confirmed")
            elif name in LIGHT_ONLY_PAGES:
                if LIGHT_ONLY_PAGES[name] in text:
                    light_only += 1
                else:
                    violations.append(f"{name}: {path} is unsuffixed, and the page does not state "
                                      f"its light-only theme: {LIGHT_ONLY_PAGES[name]!r}")
            else:
                violations.append(f"{name}: {path} is shown the same under both schemes and is "
                                  "not listed as theme-neutral")
        for bare in BARE_FIGURE.findall(text):  # the whole page: a fenced example is a reference
            violations.append(f"{name}: {bare} is referenced without #only-light or #only-dark, "
                              "so it reads the same under both schemes")
        for svg in _SVG.findall(body):
            fixed = sorted({value for _, value in _SVG_COLOR.findall(svg)
                            if value.lower() not in _THEME_COLORS
                            and not value.lower().startswith(("var(", "url("))})
            if fixed:
                violations.append(f"{name}: an inline <svg> draws with fixed colors {fixed}")
    for (name, stem), schemes in sorted(shown.items()):
        if schemes != {"light", "dark"}:
            violations.append(f"{name}: {stem} is shown only under {sorted(schemes)}")
        for suffix in (".png", ".dark.png"):
            if not (docs / Path(name).parent / f"{stem}{suffix}").is_file():
                violations.append(f"{name}: {stem}{suffix} is missing")
    generators = [root / g for g in GENERATORS]
    figure_submodules = sorted((root / "scripts" / "figures").glob("_figs_*.py"))
    context_module = root / "scripts" / "figures" / "figure_context.py"
    if context_module.is_file():
        figure_submodules.append(context_module)
    unique_generators: List[Path] = []
    seen_paths: set[Path] = set()
    for generator in [*generators, *figure_submodules]:
        resolved = generator.resolve()
        if resolved not in seen_paths:
            seen_paths.add(resolved)
            unique_generators.append(generator)
    for generator in unique_generators:
        label = generator.relative_to(root).as_posix()
        if not generator.is_file():
            violations.append(f"{label}: figure generator is missing")
            continue
        for offender in illegible_literals(generator.read_text(encoding="utf-8")):
            violations.append(f"{label}: {offender} is fixed outside THEMES and fails contrast "
                              "on a page background")
    return violations, (
        f"PASS: figure theme independence (G2): {len(shown)} figures shown as light/dark pairs, "
        f"{len(THEME_NEUTRAL)} listed theme-neutral, {light_only} light-only, "
        f"fixed colors legible in {len(unique_generators)} generators.")


# ------------------------------------------------------------------------ 5. parallel facts


_PARAGRAPH_SKIP = re.compile(r"^(\||#|[-*+]\s|>|!|<|\d+\.\s|--8<--|\$\$|\\\[)")
_CODE = r"`[^`\n]+`"
_PREDICATES = (r"is|are|returns|return|takes|take|means|computes|yields|reports|holds|accepts|"
               r"raises|measures|contains|controls|selects")
_CLAUSE = re.compile(rf"(?:^|[.;:!?]\s+|,\s+(?:and\s+|or\s+)?)({_CODE})\s+(?:{_PREDICATES})\b")
PARALLEL_FACTS = 3


def paragraphs(text: str) -> Iterator[Tuple[int, str]]:
    """(first line number, joined text) for every prose paragraph outside fenced code.

    A block is skipped when its first line opens a table, heading, list, block quote,
    admonition, HTML block, snippet include or display math, or is indented.
    """
    block: List[Tuple[int, str]] = []
    in_fence = False

    def flush() -> Optional[Tuple[int, str]]:
        if not block:
            return None
        number, first = block[0]
        joined = " ".join(line.strip() for _, line in block)
        block.clear()
        if first.startswith((" ", "\t")) or _PARAGRAPH_SKIP.match(first):
            return None
        return number, joined

    for number, line in enumerate(text.splitlines(), start=1):
        if _FENCE_LINE.match(line):
            in_fence = not in_fence
            done = flush()
            if done:
                yield done
            continue
        if in_fence:
            continue
        if line.strip():
            block.append((number, line))
        else:
            done = flush()
            if done:
                yield done
    done = flush()
    if done:
        yield done


def parallel_fact_subjects(paragraph: str) -> List[str]:
    """The distinct inline-code subjects that open a clause with a listed predicate."""
    return sorted(set(_CLAUSE.findall(paragraph)))


def f2_pages(root: Path) -> List[Tuple[str, str]]:
    """Authored and contract pages: ``docs/*.md`` and ``docs/tutorials/*.md``, without the
    generated reference."""
    docs = root / "docs"
    return [(_page_name(docs, p), p.read_text(encoding="utf-8")) for p in _authored_pages(docs)]


def check_parallel_facts(root: Path) -> Result:
    pages = f2_pages(root)
    violations: List[str] = []
    count = 0
    for name, text in pages:
        for number, paragraph in paragraphs(text):
            count += 1
            subjects = parallel_fact_subjects(paragraph)
            if len(subjects) >= PARALLEL_FACTS:
                violations.append(f"{name}:{number}: {len(subjects)} parallel facts in one "
                                  f"paragraph ({', '.join(subjects)}); a table carries them")
    return violations, (
        f"PASS: parallel facts (F2 detector): no paragraph states {PARALLEL_FACTS} or more "
        f"parallel facts, {count} paragraphs in {len(pages)} pages.")


# --------------------------------------------------------------------------- 6. slop lexicon


SLOP_HEADING = re.compile(r"^## Slop lexicon\s*$", re.M)


def parse_slop_lexicon(contract_text: str) -> List[str]:
    """Every backticked term in the table rows of the contract's slop lexicon section."""
    match = SLOP_HEADING.search(contract_text)
    if match is None:
        return []
    section = contract_text[match.end():].split("\n## ", 1)[0]
    terms: List[str] = []
    for line in section.splitlines():
        line = line.strip()
        if line.startswith("|") and "|---" not in line:
            terms.extend(BACKTICKED.findall(line))
    return list(dict.fromkeys(terms))


def check_slop(root: Path) -> Result:
    terms = parse_slop_lexicon((root / CONTRACT).read_text(encoding="utf-8"))
    if not terms:
        return [f"no slop lexicon parsed from {CONTRACT.as_posix()}; F8 has nothing to check "
                "against"], ""
    pages = corpus(root)
    patterns = [(term, re.compile(rf"(?<![\w-]){re.escape(term)}(?![\w-])", re.I))
                for term in terms]
    violations = sorted({f"{name}: {term!r} is in the slop lexicon (F8)"
                         for name, text in pages
                         for stripped in (prose(text),)
                         for term, pattern in patterns if pattern.search(stripped)})
    return violations, (
        f"PASS: slop lexicon (F8): none of {len(terms)} terms in {len(pages)} pages.")


# ----------------------------------------------------------------- 7. validation detail


#: A path to working evidence or a measured baseline. User docs describe how to use the
#: library; this detail lives on the dashboard, so a page that names one fails.
_EVIDENCE_PATH = re.compile(r"artifacts/(?:evidence|benchmarks)/[^\s)\]\"']*")


def evidence_path_violations(pages: List[Tuple[str, str]]) -> List[str]:
    """Every validation path in `pages`, in prose, code, a link target or a fenced example,
    named with its file and line."""
    found: List[str] = []
    for name, text in pages:
        for number, line in enumerate(text.splitlines(), start=1):
            for hit in _EVIDENCE_PATH.findall(line):
                found.append(f"{name}:{number}: {hit} is validation detail; user docs "
                             "describe use, the dashboard carries the evidence")
    return sorted(set(found))


def check_evidence_paths(root: Path) -> Result:
    """F9 over every ``docs/**/*.md`` page (but ``references.md``) and every ``skills/**/*.md``
    page, as (violations, pass line). The references page may cite the evidence its rows rest on."""
    docs = root / "docs"
    pages = [(p.relative_to(docs).as_posix(), p.read_text(encoding="utf-8"))
             for p in sorted(docs.rglob("*.md"))
             if p.relative_to(docs).as_posix() != "references.md"]
    skills = root / "skills"
    if skills.is_dir():
        pages.extend(
            (p.relative_to(root).as_posix(), p.read_text(encoding="utf-8"))
            for p in sorted(skills.rglob("*.md"))
        )
    return evidence_path_violations(pages), (
        f"PASS: validation detail (F9): no path under artifacts/evidence/ or "
        f"artifacts/benchmarks/ outside references.md, {len(pages)} pages read.")


# ------------------------------------------------------------------ 8. concept headings


_HEADING = re.compile(r"^(#{2,3})\s+(.*\S)\s*$")
_NUMBERED = re.compile(r"^\d+\.\s")
REFERENCES = "References"
_CONCEPT_ROW = re.compile(r"^\| Concept \((.+?)\) \|", re.M)
_PAGE_RANGE = re.compile(r"`(\d\d)`–`(\d\d)`")


def concept_page_names(root: Path) -> List[str]:
    """The concept pages the contract's Length table names in its Concept row, by file name under
    ``docs/``: a ``NN``–``NN`` range expands to the numbered pages present, a backticked name is
    one page. Read from the contract, so a page added to the row is checked without an edit here."""
    contract = root / CONTRACT
    if not contract.is_file():
        return []
    section = contract.read_text(encoding="utf-8").split("\n## Length\n", 1)
    row = _CONCEPT_ROW.search(section[1]) if len(section) == 2 else None
    if row is None:
        return []
    cell = row.group(1)
    names = [page.name for lo, hi in _PAGE_RANGE.findall(cell) for n in range(int(lo), int(hi) + 1)
             for page in sorted((root / "docs").glob(f"{n:02d}_*.md"))]
    names += [f"{name}.md" for name in re.findall(r"`([^`]+)`", _PAGE_RANGE.sub("", cell))]
    return names


def concept_pages(root: Path) -> Tuple[List[Tuple[str, str]], List[str]]:
    """(name, text) for each concept page under ``docs/`` present, and the names of the missing."""
    docs = root / "docs"
    names = concept_page_names(root)
    present = [(name, (docs / name).read_text(encoding="utf-8"))
               for name in names if (docs / name).is_file()]
    return present, [name for name in names if not (docs / name).is_file()]


def headings(text: str) -> Iterator[Tuple[int, int, str]]:
    """(line number, level, title) of every H2 and H3 outside fenced code."""
    for number, line in unfenced_lines(text):
        match = _HEADING.match(line)
        if match:
            yield number, len(match.group(1)), match.group(2)


def check_concept_numbering(root: Path) -> Result:
    pages, missing = concept_pages(root)
    violations = [f"docs/{name}: concept page is missing" for name in missing]
    read = 0
    for name, text in pages:
        for number, level, title in headings(text):
            if level == 2 and title == REFERENCES:
                continue
            read += 1
            numbered = _NUMBERED.match(title) is not None
            if level == 2 and not numbered:
                violations.append(f"{name}:{number}: H2 '{title}' is not numbered")
            if level == 3 and numbered:
                violations.append(f"{name}:{number}: H3 '{title}' is numbered")
    if not read:
        violations.append("no heading read from the concept pages; F10 has nothing to check")
    return violations, (
        f"PASS: concept headings (F10): H2 numbered and H3 unnumbered on {len(pages)} concept "
        f"pages, {read} headings read.")


# ------------------------------------------------------------------ 9. module headings


_BACKTICKED_NAME = re.compile(r"`([^`\n]+)`")
_MODULE_PATH = re.compile(r"^jnwb[./]")


def function_names(title: str) -> List[str]:
    """The backticked names in a heading that are functions: lower case and not a module path.

    A class is capitalised and is allowed; a module path is `jnwb.` or `jnwb/`, and it stays
    allowed even where its last part is a function (the check reads the prefix, not the API).
    """
    return [name for name in _BACKTICKED_NAME.findall(title)
            if not _MODULE_PATH.match(name) and not name[:1].isupper()]


def check_module_headings(root: Path) -> Result:
    pages, _ = concept_pages(root)
    violations: List[str] = []
    read = 0
    for name, text in pages:
        for number, level, title in headings(text):
            if level != 2 or title == REFERENCES:
                continue
            read += 1
            for function in function_names(title):
                violations.append(f"{name}:{number}: H2 '{title}' names the function {function}; "
                                  "a function is named in an H3")
    if not read:
        violations.append("no H2 read from the concept pages; F11 has nothing to check")
    return violations, (
        f"PASS: module headings (F11): no H2 of {len(pages)} concept pages names a function, "
        f"{read} H2s read.")


# ------------------------------------------------------------------ 10. repeated table rows


_SEPARATOR = re.compile(r"\|[\s|:-]+\|")


def table_rows(text: str) -> List[List[Tuple[int, str]]]:
    """Each table of the unfenced text, as (line number, stripped line) rows, header included."""
    tables: List[List[Tuple[int, str]]] = []
    current: List[Tuple[int, str]] = []
    for number, line in [*unfenced_lines(text), (0, "")]:
        if line.lstrip().startswith("|"):
            current.append((number, line.strip()))
        elif current:
            tables.append(current)
            current = []
    return tables


def repeated_rows(text: str) -> List[Tuple[str, List[int], int]]:
    """Each data row found in two or more tables of one page: (row, line numbers, table count).

    A table's first row is its header and the separator line is not data, so a header that
    repeats across tables is not reported.
    """
    where: Dict[str, List[Tuple[int, int]]] = {}
    for index, table in enumerate(table_rows(text)):
        for number, row in table[1:]:
            if not _SEPARATOR.fullmatch(row):
                where.setdefault(row, []).append((index, number))
    found = []
    for row, hits in where.items():
        tables = {index for index, _ in hits}
        if len(tables) > 1:
            found.append((row, [number for _, number in hits], len(tables)))
    return found


def check_repeated_rows(root: Path) -> Result:
    pages = f2_pages(root)
    violations = [f"{name}: the row {row!r} is in {count} tables (lines {lines}); the table "
                  "whose subject owns it keeps it"
                  for name, text in pages
                  for row, lines, count in repeated_rows(text)]
    return violations, (
        f"PASS: repeated table rows (F12): no data row repeats across the tables of a page, "
        f"{len(pages)} pages read.")


# ------------------------------------------------------------------ 11. references (F13)


#: The reference list itself. It is the list the rule points to, so it carries no ``## References``
#: section of its own; F9 exempts it from the evidence-path rule for the same reason.
REFERENCE_LIST = "references.md"

#: A source named in prose: a DOI, a link to an entry of the reference list (``references.md#entry``)
#: or an author-year form the pages use ("Lee et al. (2021)", "Maris & Oostenveld (2007)",
#: "Schreiber (2000)"). A bare link to the reference list is a pointer to it, not a citation.
_DOI = re.compile(r"\b10\.\d{4,9}/[^\s\])<>]+")
_NAMED_ENTRY = re.compile(r"references\.md#[\w-]+")
_NAME = r"[A-Z][\w'’-]*(?:\s+[A-Z][\w'’-]*)?"
_AUTHOR_YEAR = re.compile(
    rf"\b{_NAME}(?:(?:[.,]*\s+et al\.?|[ ,]+(?:and|&)\s+{_NAME}),?\s*\(?|\s*\()"
    r"(?:19|20)\d{2}[a-z]?\b")


def documents(root: Path) -> List[Tuple[str, str]]:
    """Every page under ``docs/`` as (name, text), the generated reference included."""
    docs = root / "docs"
    return [(_page_name(docs, page), page.read_text(encoding="utf-8"))
            for page in sorted(docs.rglob("*.md"))]


def cited_text(text: str) -> str:
    """The prose a citation can sit in: unfenced, outside code spans, and outside the
    ``## References`` section, which lists the sources rather than citing them in the text."""
    kept: List[str] = []
    in_references = False
    for _, line in unfenced_lines(text):
        match = _HEADING.match(line)
        if match and len(match.group(1)) == 2:
            in_references = match.group(2).strip() == REFERENCES
        if not in_references:
            kept.append(line)
    return _INLINE_CODE.sub(" ", "\n".join(kept))


def citation(text: str) -> Optional[str]:
    """The first source the page cites in its prose, as written, or None."""
    body = cited_text(text)
    for pattern in (_DOI, _NAMED_ENTRY, _AUTHOR_YEAR):
        match = pattern.search(body)
        if match:
            return match.group(0)
    return None


def citing_pages(root: Path) -> List[Tuple[str, str]]:
    """(name, first citation) for each page the rule reads that cites a source."""
    found = [(name, citation(text)) for name, text in documents(root)
             if name not in (REFERENCE_LIST, GENERATED)]
    return [(name, source) for name, source in found if source is not None]


def check_references(root: Path) -> Result:
    # The generated reference is skipped: each entry's sources are in the docstring it is built from.
    pages = [(name, text) for name, text in documents(root)
             if name not in (REFERENCE_LIST, GENERATED)]
    violations: List[str] = []
    cited = 0
    for name, text in pages:
        found = citation(text)
        sections = [(number, title) for number, level, title in headings(text) if level == 2]
        references = [number for number, title in sections if title == REFERENCES]
        if found is not None:
            cited += 1
        if found is not None and not references:
            violations.append(f"{name}: cites {found!r} and has no ## References section (F13)")
        if references and found is None:
            violations.append(f"{name}:{references[0]}: has a ## References section and cites "
                              "no source (F13)")
        if len(references) > 1:
            violations.append(f"{name}: {len(references)} ## References sections; a page has one "
                              "(F13)")
        if references and sections[-1][1] != REFERENCES:
            violations.append(f"{name}:{references[0]}: ## References is not the last section "
                              "(F13)")
    if not pages:
        violations.append("no page read; F13 has nothing to check")
    return violations, (
        f"PASS: references (F13): {cited} pages cite a source and end with ## References; "
        f"{len(pages) - cited} cite none and have none; {len(pages)} pages read.")


# ------------------------------------------------------------------ 12. micrometers (F14)


#: A micrometre written as a unit: ``um``, the micro sign or Greek mu before ``m``, or the LaTeX
#: symbol. A letter or an underscore beside the match makes it part of a word (``depth_um``,
#: ``umbrella``), so it is not a unit; a digit or a space beside it leaves it one.
_MICROMETRE = re.compile(
    r"(?<![A-Za-z_])(?:um|µm|μm)(?![A-Za-z_])"
    r"|\$\\mu\$m(?![A-Za-z_])"
    r"|\\mu\s*\\(?:text|mathrm)\{m\}")


def _prose_units(line: str) -> str:
    """A line as a reader sees its units: code spans, HTML tags, snippet includes and link targets
    removed. Math stays, since a micrometre is often typed as math."""
    line = _SNIPPET.sub(" ", line)
    line = _INLINE_CODE.sub(" ", line)
    line = _HTML.sub(" ", line)
    return _LINK_TARGET.sub("]", line)


def micrometre_units(text: str) -> List[Tuple[int, str]]:
    """(line number, unit) for each micrometre unit in the prose of ``text``; fences are not read."""
    return [(number, match.group(0))
            for number, line in unfenced_lines(text)
            for match in _MICROMETRE.finditer(_prose_units(line))]


def check_micrometres(root: Path) -> Result:
    import json

    pages = documents(root)
    violations = [f"{name}:{number}: {unit} is a unit in prose; write micrometers (F14)"
                  for name, text in pages for number, unit in micrometre_units(text)]
    nb_dir = root / "examples" / "notebooks"
    nb_count = 0
    if nb_dir.is_dir():
        for nb_path in sorted(nb_dir.glob("*.ipynb")):
            nb_count += 1
            nb = json.loads(nb_path.read_text(encoding="utf-8"))
            rel = nb_path.relative_to(root).as_posix()
            for idx, cell in enumerate(nb.get("cells", [])):
                if cell.get("cell_type") != "markdown":
                    continue
                src = cell.get("source", "")
                text = "".join(src) if isinstance(src, list) else str(src)
                for number, unit in micrometre_units(text):
                    violations.append(f"{rel}#cell{idx}:{number}: {unit} is a unit in prose; write micrometers (F14)")
                for number, line in unfenced_lines(text):
                    if re.search(r"\bmicrometres?\b", _prose_units(line), re.I):
                        violations.append(f"{rel}#cell{idx}:{number}: write micrometer, not micrometre (F14)")
    return violations, (
        f"PASS: micrometers (F14): no micrometre unit in the prose of {len(pages)} pages and {nb_count} notebooks.")


# ---------------------------------------------------------------------------------- runner


CHECKS: Sequence[Tuple[str, Callable[[Path], Result]]] = (
    ("vocabulary", check_vocabulary),
    ("heading depth", check_heading_depth),
    ("navigation", check_navigation),
    ("figure theme independence", check_figures),
    ("parallel facts", check_parallel_facts),
    ("slop lexicon", check_slop),
    ("validation detail", check_evidence_paths),
    ("concept headings", check_concept_numbering),
    ("module headings", check_module_headings),
    ("repeated table rows", check_repeated_rows),
    ("references", check_references),
    ("micrometers", check_micrometres),
)


def run_checks(root: Path = REPO_ROOT) -> List[Tuple[str, List[str], str]]:
    """Every check on ``root``, as (name, violations, pass line). A raise is caught."""
    results = []
    for name, check in CHECKS:
        try:
            violations, pass_line = check(Path(root))
            results.append((name, violations, pass_line))
        except Exception as exc:  # one broken check must not hide the others
            results.append((name, [f"ERROR: {type(exc).__name__}: {exc}"], "ERROR"))
    return results


def main(root: Path = REPO_ROOT) -> int:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(errors="backslashreplace")
    print("=== Documentation form ===")
    failed = []
    for name, violations, pass_line in run_checks(root):
        if not violations:
            print(pass_line)
            continue
        failed.append(name)
        errored = violations[0].startswith("ERROR:")
        print(f"{'ERROR' if errored else 'FAIL'}: {name}:")
        for violation in violations:
            print(f"  - {violation}")
    if failed:
        print(f"OVERALL: FAIL. failed: {', '.join(failed)}.")
        return 1
    print(f"ALL DOCUMENTATION FORM CHECKS PASSED. {len(CHECKS)} of {len(CHECKS)} checks executed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
