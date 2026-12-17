"""Tests that all runtime type annotations across ``jnwb`` resolve cleanly."""
from __future__ import annotations

import importlib
import inspect
import typing
from pathlib import Path

import jnwb


def _iter_jnwb_modules():
    root = Path(jnwb.__file__).resolve().parent
    for py_path in sorted(root.rglob("*.py")):
        if "__pycache__" in py_path.parts:
            continue
        rel = py_path.relative_to(root.parent).with_suffix("")
        mod_name = ".".join(rel.parts)
        if mod_name.endswith(".__init__"):
            mod_name = mod_name[:-9]
        yield importlib.import_module(mod_name)


def test_all_module_type_hints_resolve() -> None:
    """Every function and method annotation in ``jnwb`` resolves via ``typing.get_type_hints``."""
    failures: list[str] = []
    for mod in _iter_jnwb_modules():
        for name, obj in list(mod.__dict__.items()):
            if getattr(obj, "__module__", None) != mod.__name__:
                continue
            if inspect.isfunction(obj):
                try:
                    typing.get_type_hints(obj)
                except Exception as exc:
                    failures.append(f"{mod.__name__}.{name}: {exc!r}")
            elif inspect.isclass(obj):
                for mname, mobj in list(obj.__dict__.items()):
                    if inspect.isfunction(mobj) and getattr(mobj, "__module__", None) == mod.__name__:
                        try:
                            typing.get_type_hints(mobj)
                        except Exception as exc:
                            failures.append(f"{mod.__name__}.{name}.{mname}: {exc!r}")
    assert not failures, "Unresolvable type hints:\n" + "\n".join(failures)
