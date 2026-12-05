"""Generate docs/api.md from the runtime public surface (jnwb.__all__)."""
from __future__ import annotations

import importlib
import inspect
import os
import sys
import types
import typing
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, get_args, get_origin

REPO_ROOT = Path(__file__).resolve().parents[1]


def _public_stdlib_module(module: str, qualname: str) -> str:
    """Collapse a private standard-library submodule to the module that re-exports it.

    CPython reorganises standard-library internals between releases, and a class's
    ``__module__`` follows the reorganisation. ``pathlib.Path.__module__`` is ``pathlib``
    on 3.12, ``pathlib._local`` on 3.13 (3.13 split ``pathlib`` into a package), and
    ``pathlib`` again on 3.14. Rendering that raw makes this page interpreter-dependent,
    and six CI legs check ``--check`` against one committed file, so at most one of them
    could ever have been green.

    The shorter name is accepted only when the public parent re-exports the very object
    the private path names, so this cannot invent a name that does not resolve. Scope is
    the standard library: a third-party module path varies with the dependency version,
    not the interpreter, and is handled by the explicit map in ``_canonical_type_name``.
    """
    parts = module.split(".")
    if not parts or parts[0] not in sys.stdlib_module_names or "." in qualname:
        return module
    while len(parts) > 1 and parts[-1].startswith("_"):
        candidate = ".".join(parts[:-1])
        try:
            parent = importlib.import_module(candidate)
        except Exception:
            break
        obj = getattr(parent, qualname, None)
        if getattr(obj, "__module__", None) != module:
            break
        if getattr(obj, "__qualname__", None) != qualname:
            break
        parts = parts[:-1]
    return ".".join(parts)


def _canonical_type_name(module: str, qualname: str) -> str:
    """Map implementation modules to stable public names across dependency versions."""
    if module.startswith("pandas."):
        if qualname == "DataFrame":
            return "pandas.DataFrame"
        if qualname == "Series":
            return "pandas.Series"
    if module in ("builtins",):
        return qualname
    if module and qualname:
        return f"{_public_stdlib_module(module, qualname)}.{qualname}"
    return qualname or module


def _first_doc_line(obj: Any) -> str:
    return _first_paragraph(inspect.getdoc(obj) or "")


def _first_paragraph(doc: str) -> str:
    if not doc:
        return ""
    return doc.strip().split("\n\n")[0].replace("\n", " ").strip()


def _optional_submodule_cell(name: str) -> str:
    """The cell for a submodule whose dependencies are an optional extra, read from source.

    Importing ``jnwb.vis`` needs Plotly, so rendering its row from the imported module would
    make this page depend on which extras the generating environment has. The docstring is
    read with ``ast.get_docstring``, which applies the same ``inspect.cleandoc`` that
    ``inspect.getdoc`` applies to an imported module, so the row is the one an import would
    have produced and is byte-identical with or without the extra.
    """
    import ast
    import importlib.util

    spec = importlib.util.find_spec(f"jnwb.{name}")
    if spec is None or spec.origin is None:
        raise RuntimeError(f"jnwb.{name} is declared optional but has no source to read")
    tree = ast.parse(Path(spec.origin).read_text(encoding="utf-8"))
    line = _first_paragraph(ast.get_docstring(tree) or "")
    return f"*{line}*" if line else "*"


def _format_default(value: Any) -> str:
    if value is None:
        return "None"
    if isinstance(value, str):
        return repr(value)
    if isinstance(value, bool):
        return "True" if value else "False"
    return repr(value)


def _format_annotation(annotation: Any) -> str:
    """Render annotations in a Python-version-stable canonical form."""
    if annotation is inspect.Parameter.empty:
        return ""
    if isinstance(annotation, str):
        text = annotation.strip()
        while len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
            text = text[1:-1]
        return text
    if annotation is type(None):
        return "None"
    if isinstance(annotation, types.UnionType):
        return " | ".join(_format_annotation(arg) for arg in get_args(annotation))

    origin = get_origin(annotation)
    args = get_args(annotation)

    if origin is typing.Union:
        non_none = [arg for arg in args if arg is not type(None)]
        has_none = type(None) in args
        rendered = " | ".join(_format_annotation(arg) for arg in non_none)
        if has_none:
            rendered = f"{rendered} | None" if rendered else "None"
        return rendered

    if origin is typing.Literal:
        return f"Literal[{', '.join(repr(arg) for arg in args)}]"

    if origin in (list, typing.List):
        inner = _format_annotation(args[0]) if args else "Any"
        return f"List[{inner}]"

    if origin in (tuple, typing.Tuple):
        if not args:
            return "Tuple"
        if len(args) == 2 and args[1] is Ellipsis:
            return f"Tuple[{_format_annotation(args[0])}, ...]"
        return "Tuple[" + ", ".join(_format_annotation(arg) for arg in args) + "]"

    if origin in (dict, typing.Dict):
        if len(args) == 2:
            return f"Dict[{_format_annotation(args[0])}, {_format_annotation(args[1])}]"
        return "Dict"

    if isinstance(annotation, type):
        return _canonical_type_name(annotation.__module__, annotation.__qualname__)

    # Any other parameterized `typing` alias (`Collection[str]`, `Sequence[str]`) keeps its
    # arguments; the module and qualname below would drop them.
    if origin is not None and args and getattr(annotation, "_name", None):
        return f"{annotation._name}[" + ", ".join(_format_annotation(a) for a in args) + "]"

    module = getattr(annotation, "__module__", "")
    qualname = getattr(annotation, "__qualname__", None) or getattr(annotation, "_name", "")
    if module and qualname:
        return _canonical_type_name(module, qualname)

    text = str(annotation).replace("typing.", "")
    if text.startswith("<class '") and text.endswith("'>"):
        return text[len("<class '") : -len("'>")]
    return text


def _format_parameter(param: inspect.Parameter) -> str:
    name = param.name
    if param.kind is inspect.Parameter.VAR_POSITIONAL:
        name = f"*{name}"
    elif param.kind is inspect.Parameter.VAR_KEYWORD:
        name = f"**{name}"
    if param.annotation is inspect.Parameter.empty:
        rendered = name
    else:
        rendered = f"{name}: {_format_annotation(param.annotation)}"
    if param.default is not inspect.Parameter.empty:
        rendered = f"{rendered} = {_format_default(param.default)}"
    return rendered


def _format_parameters(sig: inspect.Signature) -> List[str]:
    """Each parameter rendered, with the ``/`` and ``*`` markers ``inspect`` would print.

    Without the markers a keyword-only parameter reads as positional, and a reader who
    passes it by position gets a TypeError from a call the page shows as valid.
    """
    rendered: List[str] = []
    seen_positional_only = False
    star_written = False
    for param in sig.parameters.values():
        kind = param.kind
        if seen_positional_only and kind is not inspect.Parameter.POSITIONAL_ONLY:
            rendered.append("/")
            seen_positional_only = False
        if kind is inspect.Parameter.POSITIONAL_ONLY:
            seen_positional_only = True
        elif kind is inspect.Parameter.VAR_POSITIONAL:
            star_written = True
        elif kind is inspect.Parameter.KEYWORD_ONLY and not star_written:
            rendered.append("*")
            star_written = True
        rendered.append(_format_parameter(param))
    if seen_positional_only:
        rendered.append("/")
    return rendered


def _format_signature(obj: Any) -> str:
    if inspect.isclass(obj):
        line = _first_doc_line(obj)
        return f"*{line}*" if line else "*"
    try:
        sig = inspect.signature(obj)
    except (TypeError, ValueError):
        line = _first_doc_line(obj)
        return f"*{line}*" if line else "*"
    params = _format_parameters(sig)
    suffix = ""
    if sig.return_annotation is not inspect.Signature.empty:
        suffix = f" -> {_format_annotation(sig.return_annotation)}"
    return f"({', '.join(params)}){suffix}"


def _object_type_name(obj: Any) -> str:
    """Classify by asking the object what it is.

    ``callable`` replaces ``isinstance(obj, (dict, tuple, frozenset, list))``. That
    enumeration had to be maintained, and the one scalar constant in ``__all__`` was missing
    from it, so a ``str`` URL was typed "function" and described by the ``str`` constructor.
    """
    if inspect.isclass(obj):
        return "class"
    if inspect.ismodule(obj):
        return "module"
    if callable(obj):
        return "function"
    return "constant"


def _format_cell(obj: Any, kind: str) -> str:
    """Render the Signature / Description cell.

    A constant renders as its type. ``inspect.getdoc`` falls back to ``type(obj).__doc__``
    for an instance, so asking a value for its docstring returns the builtin type's: the
    ``str`` constructor signature described a URL constant, and a 370-character ``dict()``
    constructor docstring described a band table. That held for all five constants --
    ``inspect.getdoc(obj) == inspect.getdoc(type(obj))`` for every one.

    The value stays out of the cell. ``SKILLS_URL`` interpolates ``jnwb.__version__``, and
    this page regenerates on demand, so rendering the value would freeze one release's
    version into a committed file.
    """
    if kind == "constant":
        return _canonical_type_name(type(obj).__module__, type(obj).__qualname__)
    sig = _format_signature(obj)
    # A `|` in the description (`P(fire | window)`) ends the table cell; the entity keeps it
    # a pipe in GFM and in Python-Markdown (a `\|` would show its backslash on the site).
    desc = _first_doc_line(obj).replace("|", "&#124;")
    if sig.startswith("*"):
        return sig
    # A code span, so Markdown reads the signature literally: a bare `*` marker otherwise
    # opens emphasis that runs to the next `*`, and a `|` in `str | None` ends the table cell.
    fence = "``" if "`" in sig else "`"
    sig = f"{fence}{sig}{fence}"
    if desc:
        return f"{sig}<br>*{desc}*"
    return sig


def _module_for_symbol(jnwb: Any, name: str) -> str:
    from jnwb._lazy_exports import OPTIONAL_SUBMODULES

    if name in OPTIONAL_SUBMODULES:
        # A module carries no __module__, so an imported one groups under "jnwb" too.
        return "jnwb"
    obj = getattr(jnwb, name)
    mod = getattr(obj, "__module__", "jnwb") or "jnwb"
    if mod == "jnwb":
        return "jnwb"
    if mod.startswith("jnwb."):
        return mod.split(".", 1)[0] + "." + mod.split(".", 1)[1].split(".")[0]
    return "jnwb"


#: Submodules outside ``jnwb.__all__`` that are documented apart, with no stability promise. Their
#: rows are read from source, as optional submodules are, so ``nam`` needs no PyTorch here.
EXPERIMENTAL_SUBMODULES = ("bilinear", "nam")


def generate_api_markdown(repo_root: Path | None = None) -> str:
    root = repo_root or REPO_ROOT
    import sys

    # Under JNWB_EXPECTED_PACKAGE_ROOT the checkout goes last, so the copy it names wins.
    if os.environ.get("JNWB_EXPECTED_PACKAGE_ROOT"):
        if str(root) not in sys.path:
            sys.path.append(str(root))
    elif str(root) not in sys.path:
        sys.path.insert(0, str(root))
    import jnwb
    from jnwb._lazy_exports import OPTIONAL_SUBMODULES

    grouped: Dict[str, List[str]] = defaultdict(list)
    for name in jnwb.__all__:
        grouped[_module_for_symbol(jnwb, name)].append(name)

    lines = [
        "# Complete API Reference",
        "",
        f"All {len(jnwb.__all__)} core functions, classes, and constants exported in the "
        "top-level jnwb namespace.",
        "",
        "> Generated from `jnwb.__all__`, `inspect.signature`, and runtime docstrings. "
        "Do not edit by hand — run `python scripts/generate_api_md.py --write`.",
        "",
    ]

    for module_name in sorted(grouped):
        lines.append(f"## Module: {module_name}")
        lines.append("")
        lines.append("| Symbol | Type | Signature / Description |")
        lines.append("|---|---|---|")
        for symbol in sorted(grouped[module_name]):
            if symbol in OPTIONAL_SUBMODULES:
                lines.append(f"| jnwb.{symbol} | module | {_optional_submodule_cell(symbol)} |")
                continue
            obj = getattr(jnwb, symbol)
            typ = _object_type_name(obj)
            lines.append(f"| jnwb.{symbol} | {typ} | {_format_cell(obj, typ)} |")
        lines.append("")

    lines += [
        "## Experimental",
        "",
        "Outside `jnwb.__all__`, imported by name, with no stability promise: a release may "
        "change or remove them without a deprecation.",
        "",
        "| Symbol | Type | Description |",
        "|---|---|---|",
    ]
    for name in EXPERIMENTAL_SUBMODULES:
        # Backticked, so the rows of `jnwb.__all__` stay the only ones `| jnwb.NAME |` matches.
        lines.append(f"| `jnwb.{name}` | module | {_optional_submodule_cell(name)} |")
    lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def check_api_md_is_generated(repo_root: Path | None = None) -> List[str]:
    """Return violations when committed docs/api.md differs from generator output."""
    root = repo_root or REPO_ROOT
    api_path = root / "docs" / "api.md"
    if not api_path.exists():
        return ["MISSING_API_DOC: docs/api.md not found"]

    generated = generate_api_markdown(root)
    committed = api_path.read_text(encoding="utf-8")
    if generated != committed:
        return [
            "API_MD_DRIFT: docs/api.md does not match scripts/generate_api_md.py output; "
            "run python scripts/generate_api_md.py --write"
        ]
    return []


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Generate or check docs/api.md")
    parser.add_argument("--write", action="store_true", help="Write docs/api.md")
    parser.add_argument("--check", action="store_true", help="Exit 1 if drift detected")
    args = parser.parse_args()

    text = generate_api_markdown()
    if args.write:
        out = REPO_ROOT / "docs" / "api.md"
        # newline="\n": the default lets os.linesep decide, so the same generator
        # emitted CRLF here and LF on the Linux half of the matrix, rewriting every
        # line of a tracked file. --check compares read_text output, which normalizes
        # endings, so it stayed green either way.
        out.write_text(text, encoding="utf-8", newline="\n")
        print(f"Wrote {out}")
    elif args.check:
        violations = check_api_md_is_generated()
        if violations:
            for v in violations:
                print(v)
            raise SystemExit(1)
        print("PASS: docs/api.md matches generator")
    else:
        print(text)


if __name__ == "__main__":
    main()
