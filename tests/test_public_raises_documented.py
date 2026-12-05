"""Every exception a public callable raises is named in its Raises section, however it is reached.

The walk covers three sets of callables:

* public: each function in `jnwb.__all__`;
* methods: each public method (name without a leading underscore, dunders included) written in the
  body of a class in `jnwb.__all__` or of a class `jnwb.testing` exports outside it;
* outside: each function `jnwb.paths` or `jnwb.testing` exports outside `jnwb.__all__`.

For each callable the walk takes the `raise` statements in its own body and in each nested function
it defines and uses (calls, or passes on as a callback), directly or through another nested function
it uses. It follows each jnwb function or method the body calls, by bare name, module attribute,
function-local import, `Class.method`, `self.`/`cls.`/`super().`, and takes that helper's raises
the same way, transitively. Every raise is checked against the callable's own docstring Raises
section, Google (`Raises:`) or NumPy (`Raises` / `------`) form, so a helper's exception must be
named by each public caller that lets it propagate. A raise site is reported at the helper's
path:line, keeping every raise site per exception class. Classes and nested functions never used
are skipped, as is a bare re-raise. A raised call to a helper whose return annotation names a
class counts as that class.

A try block that catches a raise, by its own class or a superclass resolved in the caller's own
namespace, stops it, both for a raise in its body and for a call or callback passed inside its
body (try-guards are carried into nested defs per call site, not from their definition site).
Variable bindings are scoped per def so nested-def bindings do not shadow enclosing globals.
Guards that depend on argument values are not modelled: a raise reachable only for some arguments
counts unless recorded with its reason in ``EXCLUDED``. Methods with no source in their class body
(dataclass-generated) are counted and skipped.
"""
from __future__ import annotations

import ast
import builtins
import functools
import importlib
import importlib.util
import inspect
import re
import sys
import types
from pathlib import Path

import pytest

import jnwb
from jnwb import paths, testing

_SECTION = re.compile(
    r"^\s*(Args|Arguments|Parameters|Returns|Return|Yields|Raises|Warns|Warnings|Example|"
    r"Examples|Notes|Note|References|See Also|Attributes|Todo)\s*:?\s*$")

#: Per-exception exclusions: (callable_key, exc_name) -> specific reason naming argument guards.
#: An entry that stops being flagged fails `test_exclusions_are_live`.
EXCLUDED: dict[tuple[str, str], str] = {}


def raises_section(doc: str | None) -> str:
    """The text of the docstring's Raises section, or '' when it has none."""
    out: list[str] = []
    inside = False
    for line in (doc or "").splitlines():
        match = _SECTION.match(line)
        if match:
            if inside:
                break
            inside = match.group(1) == "Raises"
            continue
        if inside:
            out.append(line)
    return "\n".join(out)


def _own_nodes(node: ast.AST):
    """Every node in `node`'s body, nested defs and classes excluded (their bodies are not read)."""
    stack = list(ast.iter_child_nodes(node))
    while stack:
        sub = stack.pop()
        if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        yield sub
        stack.extend(ast.iter_child_nodes(sub))


def _direct_child_defs(node: ast.AST) -> list[ast.AST]:
    """Direct FunctionDef/AsyncFunctionDef/ClassDef children inside `node` (not descending into
    their bodies)."""
    out: list[ast.AST] = []
    stack = list(ast.iter_child_nodes(node))
    while stack:
        sub = stack.pop(0)
        if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.append(sub)
            continue
        stack.extend(ast.iter_child_nodes(sub))
    return out


def _direct_nested_defs(node: ast.AST) -> dict[str, list[ast.AST]]:
    """Direct nested functions defined inside `node`, classes excluded: name -> [defs]."""
    out: dict[str, list[ast.AST]] = {}
    for sub in _direct_child_defs(node):
        if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.setdefault(sub.name, []).append(sub)
    return out


def _guarded_nodes(nodes, guards=()):
    """(node, guards) for each node in `nodes` and below, nested defs and classes excluded.

    `guards` holds the handler lists of the try blocks whose body contains the node. A node in a
    handler, else or finally block is not guarded by its own try."""
    for node in nodes:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        yield node, guards
        if isinstance(node, (ast.Try, ast.TryStar)):
            yield from _guarded_nodes(node.body, guards + (node.handlers,))
            yield from _guarded_nodes([*node.handlers, *node.orelse, *node.finalbody], guards)
        else:
            yield from _guarded_nodes(ast.iter_child_nodes(node), guards)


def _own_non_import_bound(scope_node: ast.AST) -> set[str]:
    """Names bound in `scope_node` itself (parameters, assignments, except names, direct nested
    defs/classes), excluding nested def bodies and imports."""
    out: set[str] = set()
    args = getattr(scope_node, "args", None)
    if args is not None:
        for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]:
            if arg is not None:
                out.add(arg.arg)
    for sub in _own_nodes(scope_node):
        if isinstance(sub, ast.Name) and isinstance(sub.ctx, (ast.Store, ast.Del)):
            out.add(sub.id)
        elif isinstance(sub, ast.ExceptHandler) and sub.name:
            out.add(sub.name)
    for child in _direct_child_defs(scope_node):
        out.add(child.name)
    return out


def _local_imports(scope_node: ast.AST, func_globals: dict) -> dict[str, object]:
    """Resolve `jnwb` imports written directly in `scope_node`'s body (never third-party modules)."""
    out: dict[str, object] = {}
    package = func_globals.get("__package__") or func_globals.get("__name__", "").rpartition(".")[0]
    for sub in _own_nodes(scope_node):
        if isinstance(sub, ast.Import):
            for alias in sub.names:
                if alias.name != "jnwb" and not alias.name.startswith("jnwb."):
                    continue
                try:
                    mod = importlib.import_module(alias.name)
                except ImportError:
                    continue
                if alias.asname:
                    out[alias.asname] = mod
                else:
                    top = alias.name.split(".")[0]
                    out[top] = sys.modules.get(top) or importlib.import_module(top)
        elif isinstance(sub, ast.ImportFrom):
            if sub.level > 0:
                if not package and not sub.module:
                    continue
                try:
                    resolved = importlib.util.resolve_name(
                        "." * sub.level + (sub.module or ""), package)
                except ImportError:
                    continue
            else:
                resolved = sub.module or ""
            if resolved != "jnwb" and not resolved.startswith("jnwb."):
                continue
            try:
                mod = importlib.import_module(resolved)
            except ImportError:
                continue
            for alias in sub.names:
                if alias.name == "*":
                    continue
                key = alias.asname or alias.name
                val = getattr(mod, alias.name, None)
                if val is None:
                    try:
                        val = importlib.import_module(f"{resolved}.{alias.name}")
                    except ImportError:
                        val = None
                if val is not None:
                    out[key] = val
    return out


def _resolve_expr(expr: ast.AST, local_imports: dict, namespace: dict, non_import_bound: set[str]):
    """Resolve a Name or Attribute chain in `local_imports` / `namespace`, respecting local shadows."""
    if isinstance(expr, ast.Name):
        name = expr.id
        if name in local_imports and name not in non_import_bound:
            return local_imports[name]
        if name not in non_import_bound and name in namespace:
            return namespace[name]
        return None
    if isinstance(expr, ast.Attribute):
        owner = _resolve_expr(expr.value, local_imports, namespace, non_import_bound)
        if owner is None:
            return None
        if inspect.isclass(owner):
            return inspect.getattr_static(owner, expr.attr, None)
        return getattr(owner, expr.attr, None)
    return None


def _extract_class_callable(cls: type, attr: str):
    """Return `(func, cls, is_static)` for a jnwb callable defined on `cls`, or None."""
    raw = inspect.getattr_static(cls, attr, None)
    if raw is None:
        return None
    is_static = False
    if isinstance(raw, staticmethod):
        func = raw.__func__
        is_static = True
    elif isinstance(raw, classmethod):
        func = raw.__func__
    elif isinstance(raw, property):
        func = raw.fget
    else:
        func = raw
    if func is None:
        return None
    target = inspect.unwrap(func)
    if inspect.isfunction(target) and target.__module__.split(".")[0] == "jnwb":
        return (target, cls, is_static)
    return None


def _resolve_guards(guards, local_imports: dict, namespace: dict,
                    non_import_bound: set[str]) -> frozenset:
    """Resolve try-block handler specs in the caller's own namespace."""
    items: list[object] = []
    for handlers in guards:
        for handler in handlers:
            if handler.type is None:
                items.append(None)
                continue
            elts = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
            for elt in elts:
                resolved = _resolve_expr(elt, local_imports, namespace, non_import_bound)
                if resolved is None and isinstance(elt, ast.Name):
                    resolved = getattr(builtins, elt.id, None)
                if isinstance(resolved, type):
                    items.append(resolved)
                elif isinstance(resolved, tuple):
                    items.extend(t for t in resolved if isinstance(t, type))
                elif isinstance(elt, ast.Name):
                    items.append(elt.id)
                elif isinstance(elt, ast.Attribute):
                    items.append(elt.attr)
    return frozenset(items)


def _resolve_raise_class(raise_node: ast.Raise, local_imports: dict, namespace: dict,
                         non_import_bound: set[str]):
    """Resolve the exception class at a `raise` node in its own namespace."""
    exc = raise_node.exc
    if isinstance(exc, ast.Call):
        exc = exc.func
    obj = _resolve_expr(exc, local_imports, namespace, non_import_bound)
    if obj is None and isinstance(exc, ast.Name):
        obj = getattr(builtins, exc.id, None)
    return obj if inspect.isclass(obj) else None


def _caught(exc_name: str, exc_cls, resolved_guards: frozenset) -> bool:
    """True when a handler in `resolved_guards` catches `exc_name`/`exc_cls`."""
    for h in resolved_guards:
        if h is None:
            return True
        if isinstance(h, type):
            if h.__name__ == exc_name:
                return True
            if exc_cls is not None and issubclass(exc_cls, h):
                return True
        elif isinstance(h, str):
            if h == exc_name:
                return True
            if exc_cls is not None:
                b = getattr(builtins, h, None)
                if isinstance(b, type) and issubclass(exc_cls, b):
                    return True
    return False


def _factories(scopes) -> dict[str, str]:
    """Functions in `scopes` whose return annotation names a class: name -> that class."""
    out: dict[str, str] = {}
    for scope in scopes:
        for sub in ast.walk(scope):
            if (isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and isinstance(sub.returns, ast.Name)):
                out[sub.name] = sub.returns.id
    return out


def _exception_name(raise_node: ast.Raise, factories: dict[str, str]) -> str | None:
    exc = raise_node.exc
    if isinstance(exc, ast.Call):
        exc = exc.func
        if isinstance(exc, ast.Name) and exc.id in factories:
            return factories[exc.id]
    if isinstance(exc, ast.Attribute):
        return exc.attr
    if isinstance(exc, ast.Name):
        return exc.id
    return None


@functools.lru_cache(maxsize=None)
def _parse(path: str) -> ast.Module:
    return ast.parse(Path(path).read_text(encoding="utf-8"))


def _def_node(func):
    path = inspect.getsourcefile(func)
    tree = _parse(path)
    scope, node = tree.body, None
    for part in [p for p in func.__qualname__.split(".") if p != "<locals>"]:
        matches = [s for s in scope
                   if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                   and s.name == part]
        if not matches:
            return path, None, tree
        node = matches[-1]
        scope = node.body
    return path, node, tree


def _receiver_param(fnode: ast.AST, owner_cls: type | None, is_static: bool) -> str | None:
    """First parameter name (`self`/`cls`) for a non-static method on `owner_cls`."""
    if owner_cls is None or is_static:
        return None
    args = getattr(fnode, "args", None)
    if args is None:
        return None
    if args.posonlyargs:
        return args.posonlyargs[0].arg
    if args.args:
        return args.args[0].arg
    return None


def _walk_function_body(fnode, fpath, ftree, func_globals, owner_cls, is_static, outer_guards,
                        key, documented, sites, unresolved):
    """Walk `fnode` and its reached nested defs, carrying try-guards per call site.

    Returns external `(target, target_owner, target_is_static, combined_guards)` calls."""
    top = [s for s in ftree.body if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))]
    top_factories = _factories(top)

    root_imports = _local_imports(fnode, func_globals)
    root_bound = _own_non_import_bound(fnode) - set(root_imports)
    root_nested = _direct_nested_defs(fnode)
    root_receiver = _receiver_param(fnode, owner_cls, is_static)
    if root_receiver in root_imports:
        root_receiver = None

    external_calls: list[tuple] = []
    # Worklist: (scope_node, scope_guards, scope_bound, scope_imports, visible_nested, receiver)
    work = [(fnode, outer_guards, root_bound, root_imports, root_nested, root_receiver)]
    seen: set[tuple[int, frozenset]] = set()

    while work:
        scope, scope_guards, scope_bound, scope_imports, visible_nested, receiver = work.pop()
        sig = (id(scope), scope_guards)
        if sig in seen:
            continue
        seen.add(sig)

        factories = {**top_factories, **_factories([scope])}
        for sub, local_guards in _guarded_nodes(scope.body):
            combined_guards = scope_guards | _resolve_guards(
                local_guards, scope_imports, func_globals, scope_bound)

            if isinstance(sub, ast.Raise) and sub.exc is not None:
                exc = _exception_name(sub, factories)
                exc_cls = _resolve_raise_class(sub, scope_imports, func_globals, scope_bound)
                if exc is None or not (exc[:1].isupper() or inspect.isclass(exc_cls)):
                    unresolved.append((key, fpath, sub.lineno, f"raises a value: {exc}"))
                elif not _caught(exc, exc_cls, combined_guards) and exc not in documented:
                    sites.setdefault(exc, set()).add(f"{fpath}:{sub.lineno}")
                continue

            if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load):
                if sub.id in visible_nested and sub.id not in scope_imports:
                    for ndef in visible_nested[sub.id]:
                        n_imports = _local_imports(ndef, func_globals)
                        n_own_bound = _own_non_import_bound(ndef)
                        merged_imports = {k: v for k, v in scope_imports.items()
                                          if k not in n_own_bound}
                        merged_imports.update(n_imports)
                        merged_bound = (scope_bound | n_own_bound) - set(n_imports)
                        merged_nested = {**visible_nested, **_direct_nested_defs(ndef)}
                        n_receiver = receiver
                        if n_receiver is not None and (
                            n_receiver in n_own_bound or n_receiver in n_imports
                        ):
                            n_receiver = None
                        work.append((ndef, combined_guards, merged_bound, merged_imports,
                                     merged_nested, n_receiver))
                target = _resolve_expr(sub, scope_imports, func_globals, scope_bound)
                if target is not None:
                    target = inspect.unwrap(target)
                if inspect.isfunction(target) and target.__module__.split(".")[0] == "jnwb":
                    external_calls.append((target, None, False, combined_guards))

            elif isinstance(sub, ast.Attribute):
                # super().method
                if (isinstance(sub.value, ast.Call)
                        and isinstance(sub.value.func, ast.Name)
                        and sub.value.func.id == "super"
                        and owner_cls is not None
                        and "super" not in scope_bound
                        and "super" not in scope_imports):
                    for base in owner_cls.__mro__[1:]:
                        found = _extract_class_callable(base, sub.attr)
                        if found is not None:
                            external_calls.append((*found, combined_guards))
                            break
                    continue

                # self.method / cls.method
                if (isinstance(sub.value, ast.Name)
                        and receiver is not None
                        and sub.value.id == receiver
                        and owner_cls is not None):
                    found = _extract_class_callable(owner_cls, sub.attr)
                    if found is not None:
                        external_calls.append((*found, combined_guards))
                    continue

                # mod.func, Class.method, mod.Class.method
                owner = _resolve_expr(sub.value, scope_imports, func_globals, scope_bound)
                if inspect.isclass(owner) and owner.__module__.split(".")[0] == "jnwb":
                    found = _extract_class_callable(owner, sub.attr)
                    if found is not None:
                        external_calls.append((*found, combined_guards))
                elif isinstance(owner, types.ModuleType):
                    target = getattr(owner, sub.attr, None)
                    if target is not None:
                        target = inspect.unwrap(target)
                    if inspect.isfunction(target) and target.__module__.split(".")[0] == "jnwb":
                        external_calls.append((target, None, False, combined_guards))

    return external_calls


def _examine(obj, key, missing, unresolved, helpers, owner_cls=None, is_static=False) -> bool:
    """Walk one callable and the jnwb helpers/methods it reaches; record its undocumented raises.

    Returns False when the callable's source is not found."""
    path, node, tree = _def_node(obj)
    if node is None:
        unresolved.append((key, path, 0, "definition not found"))
        return False
    documented = set(re.findall(r"\b\w+\b", raises_section(ast.get_docstring(node))))
    sites: dict[str, set[str]] = {}
    queue = [(obj, owner_cls, is_static, frozenset())]
    seen: set[tuple[int, type | None, bool, frozenset]] = set()
    while queue:
        func, cur_owner, cur_static, outer = queue.pop()
        sig = (id(func), cur_owner, cur_static, outer)
        if sig in seen:
            continue
        seen.add(sig)
        fpath, fnode, ftree = _def_node(func)
        if fnode is None:
            unresolved.append((key, fpath, 0, f"helper definition not found: {func.__qualname__}"))
            continue
        if func is not obj:
            helpers.add(f"{func.__module__}.{func.__qualname__}")
        calls = _walk_function_body(
            fnode, fpath, ftree, func.__globals__, cur_owner, cur_static, outer,
            key, documented, sites, unresolved)
        queue.extend(calls)
    if sites:
        missing[key] = (
            path,
            node.lineno,
            tuple(sorted(sites)),
            {exc: tuple(sorted(locs)) for exc, locs in sorted(sites.items())},
        )
    return True


def _offending(missing: dict, excluded: dict[tuple[str, str], str]) -> dict[str, tuple]:
    """Filter out only excluded `(callable_key, exc)` pairs, keeping any other missing class."""
    out = {}
    for key, (path, line, _, sites) in missing.items():
        kept = {exc: locs for exc, locs in sites.items() if (key, exc) not in excluded}
        if kept:
            out[key] = (path, line, tuple(sorted(kept)), kept)
    return out


def audit():
    """(missing, unresolved, examined) over the callables named in the module docstring.

    missing: {key: (path, line, sorted undocumented exception names, {name: sorted path:lines})};
    unresolved: [(key, path, line, why)] for raises whose class the walk cannot name, and for
    callables or helpers whose source is not found;
    examined: {"public", "methods", "outside", "helpers", "generated"}; the first three are the keys
    walked in each set, "helpers" the jnwb helpers reached, "generated" the dataclass-generated
    methods skipped for having no source.
    """
    missing, unresolved = {}, []
    examined = {"public": [], "methods": [], "outside": [], "helpers": set(), "generated": 0}

    def examine_class(cls, key):
        for attr, value in sorted(vars(cls).items()):
            if attr.startswith("_") and not (attr.startswith("__") and attr.endswith("__")):
                continue
            is_static = isinstance(value, staticmethod)
            func = value
            if is_static or isinstance(value, classmethod):
                func = value.__func__
            elif isinstance(value, property):
                func = value.fget
            if not inspect.isfunction(func) or func.__module__.split(".")[0] != "jnwb":
                continue
            func = inspect.unwrap(func)
            try:
                _, node, _ = _def_node(func)
            except (TypeError, OSError):
                node = None
            if node is None:
                examined["generated"] += 1
                continue
            examined["methods"].append(f"{key}.{attr}")
            _examine(func, f"{key}.{attr}", missing, unresolved, examined["helpers"],
                     owner_cls=cls, is_static=is_static)

    for name in sorted(jnwb.__all__):
        obj = inspect.unwrap(getattr(jnwb, name))
        if inspect.isfunction(obj):
            examined["public"].append(name)
            _examine(obj, name, missing, unresolved, examined["helpers"])
        elif inspect.isclass(obj):
            examine_class(obj, name)
    for module in (paths, testing):
        for name in sorted(set(module.__all__) - set(jnwb.__all__)):
            obj = inspect.unwrap(getattr(module, name))
            key = f"{module.__name__}.{name}"
            if inspect.isfunction(obj):
                examined["outside"].append(key)
                _examine(obj, key, missing, unresolved, examined["helpers"])
            elif inspect.isclass(obj):
                examine_class(obj, key)
    return missing, unresolved, examined


@pytest.fixture(scope="module")
def result():
    return audit()


def test_every_public_raise_is_documented(result):
    missing, _, examined = result
    assert len(examined["public"]) > 100, (
        f"fixture must walk the public functions, walked {len(examined['public'])}")
    offending = _offending(missing, EXCLUDED)
    assert not offending, "\n".join(
        f"{name} ({path}:{line}): Raises omits {exc}, raised at {', '.join(locs)}"
        for name, (path, line, _, sites) in sorted(offending.items())
        for exc, locs in sorted(sites.items()))


def test_every_raise_names_a_class(result):
    _, unresolved, _ = result
    assert not unresolved, unresolved


def test_exclusions_are_live(result):
    missing, _, examined = result
    all_keys = set(examined["public"]) | set(examined["methods"]) | set(examined["outside"])
    for (name, exc), reason in EXCLUDED.items():
        assert reason.strip(), f"{(name, exc)}: exclusion must record a reason"
        assert name in all_keys, f"{name} is no longer walked; drop its exclusion for {exc}"
        assert name in missing and exc in missing[name][3], (
            f"{(name, exc)}: no longer flagged by the walk; update or drop it")


def test_the_walk_covers_the_three_sets(result):
    _, _, examined = result
    assert examined["helpers"], "the walk reached no jnwb helper"
    assert "ExecutionRecord.__post_init__" in examined["methods"], examined["methods"][:5]
    assert len(examined["methods"]) > 0
    assert "jnwb.paths.describe" in examined["outside"]
    assert "jnwb.testing.build_synth_nwb" in examined["outside"]
    assert len(examined["outside"]) > 0


def test_the_walk_flags_a_planted_undocumented_raise():
    source = (
        "def f(x):\n"
        "    '''Doc.\n\n    Raises:\n        ValueError: If x is negative.\n    '''\n"
        "    if x < 0:\n        raise ValueError(x)\n"
        "    if x > 9:\n        raise TypeError(x)\n"
        "    def never_called():\n        raise KeyError(x)\n"
        "    def called():\n        return reached()\n"
        "    def reached():\n        raise LookupError(x)\n"
        "    def callback():\n        raise OSError(x)\n"
        "    called()\n"
        "    run_with(callback)\n"
        "    raise\n")
    tree = ast.parse(source)
    node = tree.body[0]
    documented = set(re.findall(r"\b\w+\b", raises_section(ast.get_docstring(node))))
    sites: dict[str, set[str]] = {}
    unresolved: list = []
    _walk_function_body(node, "x.py", tree, {}, None, False, frozenset(), "f",
                        documented, sites, unresolved)
    assert not unresolved, unresolved
    assert set(sites) == {"TypeError", "LookupError", "OSError"}, sites


def test_a_try_block_stops_the_raise_it_catches():
    source = (
        "def f(x):\n"
        "    '''Doc.\n    '''\n"
        "    try:\n        raise KeyError(x)\n"
        "    except KeyError:\n        raise ValueError(x)\n")
    tree = ast.parse(source)
    node = tree.body[0]
    sites: dict[str, set[str]] = {}
    unresolved: list = []
    _walk_function_body(node, "x.py", tree, {}, None, False, frozenset(), "f",
                        set(), sites, unresolved)
    assert sites == {"ValueError": {"x.py:7"}}, sites
    assert not unresolved, unresolved


def _load_jnwb_fixture(tmp_path: Path, name: str, source: str):
    fixture = tmp_path / f"{name}.py"
    fixture.write_text(source, encoding="utf-8")
    mod_name = f"jnwb._fixture_{name}"
    spec = importlib.util.spec_from_file_location(mod_name, fixture)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return fixture, module, mod_name


def test_the_walk_follows_a_helper_by_name_and_by_module_attribute(tmp_path):
    """A helper's raise is charged to each public caller, at the helper's raise site, and only
    the callers whose Raises section omits it are flagged; a call inside a try block that catches
    the helper's raise is not charged."""
    source = (
        "def _bad(x):\n"
        "    if x < 0:\n        raise KeyError(x)\n"
        "    return x\n"
        "def flagged(x):\n"
        "    '''Doc.\n\n    Raises:\n        ValueError: If x is negative.\n    '''\n"
        "    return _bad(x)\n"
        "def clean(x):\n"
        "    '''Doc.\n\n    Raises:\n        KeyError: If x is negative.\n    '''\n"
        "    return _bad(x)\n"
        "def through_attribute(x):\n"
        "    '''Doc.\n    '''\n"
        "    return helper_module._bad(x)\n"
        "def guarded(x):\n"
        "    '''Doc.\n    '''\n"
        "    try:\n        return _bad(x)\n"
        "    except KeyError:\n        return None\n")
    fixture, module, mod_name = _load_jnwb_fixture(tmp_path, "helper_walk", source)
    try:
        helper_module = types.ModuleType("helper_mod")
        helper_module._bad = module._bad
        module.helper_module = helper_module
        missing, unresolved, helpers = {}, [], set()
        for name in ("flagged", "clean", "through_attribute", "guarded"):
            assert _examine(getattr(module, name), name, missing, unresolved, helpers)
        assert not unresolved, unresolved
        assert set(missing) == {"flagged", "through_attribute"}, sorted(missing)
        assert missing["flagged"][3] == {"KeyError": (f"{fixture}:3",)}, missing["flagged"]
        assert missing["through_attribute"][2] == ("KeyError",), missing["through_attribute"]
        assert any(h.endswith("._bad") for h in helpers), helpers
    finally:
        sys.modules.pop(mod_name, None)


def test_the_walk_follows_method_calls_and_local_imports(tmp_path):
    """Planted undocumented raises in Class.method, self.method, cls.method, and a function-local
    jnwb import must all be flagged."""
    helper_src = (
        "def local_bad():\n"
        "    raise RuntimeError('local')\n")
    _, _, helper_mod = _load_jnwb_fixture(tmp_path, "local_imp_target", helper_src)
    caller_src = (
        "class Box:\n"
        "    def _inner(self):\n"
        "        raise KeyError('self')\n"
        "    @classmethod\n"
        "    def _cls_helper(cls):\n"
        "        raise LookupError('cls')\n"
        "    @staticmethod\n"
        "    def _static_helper():\n"
        "        raise ValueError('static')\n"
        "    def via_self(self):\n"
        "        return self._inner()\n"
        "    @classmethod\n"
        "    def via_cls(cls):\n"
        "        return cls._cls_helper()\n"
        "def via_class():\n"
        "    return Box._static_helper()\n"
        "def via_local_import():\n"
        f"    from {helper_mod} import local_bad\n"
        "    return local_bad()\n")
    _, module, caller_mod = _load_jnwb_fixture(tmp_path, "method_and_local", caller_src)
    try:
        missing, unresolved, _ = {}, [], set()
        _examine(module.Box.via_self, "Box.via_self", missing, unresolved, set(),
                 owner_cls=module.Box)
        _examine(module.Box.via_cls.__func__, "Box.via_cls", missing, unresolved, set(),
                 owner_cls=module.Box)
        _examine(module.via_class, "via_class", missing, unresolved, set())
        _examine(module.via_local_import, "via_local_import", missing, unresolved, set())
        assert not unresolved, unresolved
        assert missing["Box.via_self"][2] == ("KeyError",)
        assert missing["Box.via_cls"][2] == ("LookupError",)
        assert missing["via_class"][2] == ("ValueError",)
        assert missing["via_local_import"][2] == ("RuntimeError",)
    finally:
        sys.modules.pop(caller_mod, None)
        sys.modules.pop(helper_mod, None)


def test_try_guards_flow_into_nested_defs_per_call_site(tmp_path):
    """A nested def called outside its try block is flagged even if defined inside try; a nested
    def called only inside a try block is caught."""
    source = (
        "def def_inside_called_outside():\n"
        "    try:\n"
        "        def inner():\n"
        "            raise KeyError('oops')\n"
        "    except KeyError:\n"
        "        pass\n"
        "    return inner()\n"
        "def called_only_inside_try():\n"
        "    def inner():\n"
        "        raise KeyError('caught')\n"
        "    try:\n"
        "        return inner()\n"
        "    except KeyError:\n"
        "        return None\n")
    _, module, mod_name = _load_jnwb_fixture(tmp_path, "nested_try", source)
    try:
        missing, unresolved, _ = {}, [], set()
        _examine(module.def_inside_called_outside, "def_inside_called_outside",
                 missing, unresolved, set())
        _examine(module.called_only_inside_try, "called_only_inside_try",
                 missing, unresolved, set())
        assert not unresolved, unresolved
        assert "def_inside_called_outside" in missing
        assert missing["def_inside_called_outside"][2] == ("KeyError",)
        assert "called_only_inside_try" not in missing
    finally:
        sys.modules.pop(mod_name, None)


def test_second_undocumented_class_still_fails_when_first_is_excluded():
    """Excluding one exception class on a callable must not suppress a second undocumented class."""
    missing = {
        "f": ("a.py", 1, ("KeyError", "ValueError"),
              {"KeyError": ("a.py:2",), "ValueError": ("a.py:4",)}),
    }
    off = _offending(missing, {("f", "KeyError"): "guarded by caller"})
    assert list(off) == ["f"]
    assert off["f"][2] == ("ValueError",)
    assert off["f"][3] == {"ValueError": ("a.py:4",)}


def test_cross_module_superclass_except_and_scoped_bindings_and_all_sites(tmp_path):
    """Handlers resolve in the caller's namespace, nested bindings do not shadow enclosing globals,
    and all raise sites per class are kept."""
    callee_src = (
        "class SubError(Exception):\n"
        "    pass\n"
        "def _raise_sub():\n"
        "    raise SubError('x')\n"
        "def _multi_site(x):\n"
        "    if x < 0:\n"
        "        raise ValueError('neg')\n"
        "    raise ValueError('other')\n")
    _, callee_mod_obj, callee_mod = _load_jnwb_fixture(tmp_path, "callee_ns", callee_src)
    caller_src = (
        f"from {callee_mod} import _raise_sub, _multi_site\n"
        "def caller_catches():\n"
        "    try:\n"
        "        return _raise_sub()\n"
        "    except Exception:\n"
        "        return None\n"
        "def nested_binding_does_not_shadow():\n"
        "    def inner():\n"
        "        _multi_site = lambda y: y\n"
        "        return _multi_site(1)\n"
        "    return _multi_site(1)\n")
    callee_file = tmp_path / "callee_ns.py"
    _, caller_mod_obj, caller_mod = _load_jnwb_fixture(tmp_path, "caller_ns", caller_src)
    try:
        missing, unresolved, _ = {}, [], set()
        _examine(caller_mod_obj.caller_catches, "caller_catches", missing, unresolved, set())
        _examine(caller_mod_obj.nested_binding_does_not_shadow,
                 "nested_binding_does_not_shadow", missing, unresolved, set())
        assert not unresolved, unresolved
        assert "caller_catches" not in missing
        assert missing["nested_binding_does_not_shadow"][3] == {
            "ValueError": (f"{callee_file}:7", f"{callee_file}:8"),
        }
    finally:
        sys.modules.pop(caller_mod, None)
        sys.modules.pop(callee_mod, None)
