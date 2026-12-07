"""Import-time behavior: public symbols resolve without eager heavy submodules."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath

_PROBE = """
import sys
before = set(sys.modules)
import jnwb
added = {{m for m in sys.modules if m not in before}}
loaded = [m for m in added if m.startswith({mod!r})]
assert not loaded, f"eager imports for {{mod!r}}: {{loaded}}"
value = getattr(jnwb, {symbol!r})
if {symbol!r} == "visual_qc":
    assert value.__name__.endswith("visual_qc")
else:
    assert getattr(value, "__name__", {symbol!r}) == {symbol!r}
print("OK")
"""


def _run(deferred: str, symbol: str) -> None:
    code = _PROBE.format(mod=deferred, symbol=symbol)
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT)
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        env=env,
        check=False,
    )
    assert "OK" in result.stdout, result.stdout + result.stderr


class TestDeferredImports:
    def test_statistics_not_eager(self):
        _run("jnwb.statistics", "StatisticalAnalysis")

    def test_ontology_not_eager(self):
        _run("jnwb.ontology", "Query")

    def test_metadata_not_eager(self):
        _run("jnwb.metadata", "filter_by_criteria")

    def test_decoding_not_eager(self):
        _run("jnwb.decoding", "nested_cv_linear_svm")

    def test_analyzers_not_eager(self):
        _run("jnwb.analyzers", "TFRAnalyzer")

    def test_visual_qc_submodule_not_eager(self):
        _run("jnwb.visual_qc", "visual_qc")

    def test_viz_not_eager(self):
        _run("jnwb.viz", "setup_vector_graphics")

    def test_nwb_integrity_not_eager(self):
        _run("jnwb.nwb_integrity", "check_waveform_blocks")

    def test_nwb_validate_not_eager(self):
        _run("jnwb.nwb_validate", "validate_nwb")

    def test_compression_not_eager(self):
        _run("jnwb.compression", "compress_fp32")

    def test_laminar_not_eager(self):
        _run("jnwb.laminar", "vflip2")

    def test_laminar_curation_not_eager(self):
        _run("jnwb.laminar_curation", "curate_and_label")

    def test_documented_nwb_submodule_attributes_resolve_and_stay_deferred(self):
        """`jnwb.nwb_io.read_nwb` is the documented path (docs/reading_nwb.md). Deferring the
        pynwb modules must keep their attributes, and pynwb must stay unloaded until one is used."""
        code = (
            "import sys\n"
            "import jnwb\n"
            "assert not [m for m in sys.modules if m.startswith('pynwb')], 'pynwb loaded eagerly'\n"
            "assert callable(jnwb.nwb_io.read_nwb)\n"
            "assert jnwb.nwb_events.events is not None\n"
            "assert jnwb.nwb_inspect.inspect is not None\n"
            "print('OK')\n"
        )
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO_ROOT)
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True, text=True, cwd=REPO_ROOT, env=env, check=False,
        )
        assert "OK" in result.stdout, result.stdout + result.stderr


class TestAnnotationIntrospection:
    """`typing.get_type_hints` reads a function's annotations from its module's globals. The
    pynwb-backed functions are deferred, so a pynwb name that is imported only under
    TYPE_CHECKING would leave `get_type_hints(jnwb.events)` raising NameError. Each deferred
    function must still resolve its annotations."""

    def test_deferred_nwb_functions_resolve_their_annotations(self):
        import inspect
        import typing

        import jnwb
        from jnwb._lazy_exports import EXPORT_MODULES

        deferred = {"nwb_io", "nwb_inspect", "nwb_events"}
        examined, unresolved = [], []
        for name, module in EXPORT_MODULES.items():
            obj = getattr(jnwb, name)
            if module not in deferred or not inspect.isfunction(obj):
                continue
            examined.append(name)
            try:
                typing.get_type_hints(obj)
            except Exception as exc:
                unresolved.append(f"{name}: {type(exc).__name__}: {exc}")
        assert "events" in examined and examined, "no deferred NWB function was examined"
        assert not unresolved, unresolved


class TestOptionalExtras:
    """The declared extras must be well formed and must aggregate.

    Installing every combination is not attempted: with five extras that is 32 clean
    environments per run, and `gpu` cannot resolve on a CI runner without CUDA. What is
    checked here is the failure that actually happens -- a requirement string that no
    resolver can parse, or an `all` that silently stops covering one of the others -- plus
    the property the base install depends on, which is that no extra is needed to import
    the package. Base-wheel install and `pip check` in a clean venv are covered by CI and
    by the release gate.
    """

    @staticmethod
    def _extras():
        import tomllib
        with open(REPO_ROOT / "pyproject.toml", "rb") as handle:
            return tomllib.load(handle)["project"]["optional-dependencies"]

    def test_every_requirement_string_is_parseable(self):
        from packaging.requirements import Requirement
        for extra, requirements in self._extras().items():
            for raw in requirements:
                try:
                    Requirement(raw)
                except Exception as exc:  # pragma: no cover - the assertion is the report
                    raise AssertionError(f"{extra!r} has an unparseable requirement {raw!r}: {exc}")

    def test_all_aggregates_every_other_extra(self):
        from packaging.requirements import Requirement
        extras = self._extras()
        others = {name for name in extras if name != "all"}
        covered = set()
        for raw in extras["all"]:
            requirement = Requirement(raw)
            assert requirement.name == "jnwb", (
                f"'all' should aggregate jnwb's own extras, got {raw!r}"
            )
            covered |= set(requirement.extras)
        assert covered == others, (
            f"'all' covers {sorted(covered)} but the declared extras are {sorted(others)}"
        )

    def test_no_extra_is_required_to_import_jnwb(self):
        """The base wheel must import with nothing optional present."""
        import subprocess
        import sys

        from packaging.requirements import Requirement
        requirements = {
            Requirement(raw).name.lower()
            for extra, reqs in self._extras().items()
            if extra != "all"
            for raw in reqs
        }
        result = subprocess.run(
            [sys.executable, "-c", "import jnwb; print(jnwb.__version__)"],
            capture_output=True, text=True, cwd=str(REPO_ROOT),
        )
        assert result.returncode == 0, result.stderr
        # None of the optional distributions may appear as an eager import of the package.
        eager = subprocess.run(
            [sys.executable, "-c",
             "import sys, jnwb; print(' '.join(sorted(m.split('.')[0] for m in sys.modules)))"],
            capture_output=True, text=True, cwd=str(REPO_ROOT),
        )
        loaded = set(eager.stdout.split())
        for optional in ("torch", "cupy", "jax", "mcp", "mkdocs"):
            if optional in requirements:
                assert optional not in loaded, f"importing jnwb eagerly loaded {optional}"


class TestWhatImportingJnwbActuallyCosts:
    """An earlier report put `import jnwb` at about 2 s with "80% of it two eager submodules",
    and prescribed moving `rsa` into `EXPORT_MODULES`. The cost reproduces; the
    mechanism does not.

    Measured on a repaired tree against a `HEAD` worktree, five interleaved repetitions:
    deferring `rsa` changed the import time by nothing. The item's discriminator --
    `scipy.spatial` absent from `sys.modules` -- cannot be reached that way either,
    because `laminar`, `spectral`, `connectivity` and `spiking` all import `scipy.stats`
    at module scope and are all imported eagerly, and `scipy.stats` pulls
    `scipy.spatial` itself through `scipy.spatial._kdtree`.

    `rsa` looked responsible only because it is the *first* eager module to touch scipy,
    so `-X importtime` charges it the whole shared cost. Three measurements of the same
    package have now blamed three different modules: `artifacts/benchmarks/` blamed
    `jnwb.tfr` and `jnwb.addressing` at 0.1.5, the audit blamed `rsa` and `nwb_inspect`,
    and a run at 0.2.4 blames `rsa` and `nwb_io`. The order changed; the cost did not.

    What the cost actually is, timed inside fresh interpreters, median of five:
    numpy 0.12 s, the first scipy submodule +1.09 s, every further scipy submodule about
    0.00 s, pandas +0.31 s, pynwb +0.30 s -- 1.82 s for everything the eager surface
    needs, against 1.87 s for `import jnwb`. (Measured before the pynwb modules were
    deferred; they now resolve through `_lazy_exports`.) jnwb's own module bodies are the
    remaining 0.05 s. Whichever scipy submodule is imported first pays: `scipy.signal` first costs
    1.22 s and makes `scipy.stats` free, while `scipy.stats` first costs 1.13 s and
    leaves `scipy.signal` at 0.09 s.

    So no single-module deferral can help. Removing scipy from the eager graph means
    deferring seven modules, pandas six more, pynwb three; that is most of the package
    and a different change from the one the item describes. These tests pin what is
    true now, so that a regression is caught and a deliberate improvement is noticed.
    """

    @staticmethod
    def _eager_top_level():
        import subprocess
        import sys

        code = (
            "import sys\n"
            "before = set(sys.modules)\n"
            "import jnwb\n"
            "std = set(sys.stdlib_module_names)\n"
            "added = {m.split('.')[0] for m in sys.modules if m not in before}\n"
            "print(' '.join(sorted(m for m in added if m not in std "
            "and not m.startswith('_'))))\n"
        )
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO_ROOT)
        result = subprocess.run([sys.executable, "-c", code], capture_output=True,
                                text=True, cwd=REPO_ROOT, env=env, check=False)
        assert result.returncode == 0, result.stderr
        return set(result.stdout.split())

    def test_no_heavy_optional_dependency_is_imported_eagerly(self):
        """The deferrals that do pay for themselves. `sklearn`, `statsmodels`,
        `matplotlib` and `joblib` are reached only through `EXPORT_MODULES`, and nothing
        guarded that until now -- `TestOptionalExtras` checks only the packages declared
        as extras, which these are not."""
        eager = self._eager_top_level()

        heavy = {"sklearn", "scikit_learn", "statsmodels", "matplotlib", "joblib",
                 "numba", "seaborn", "plotly", "networkx", "sympy", "torch", "cupy",
                 "jax"}
        found = sorted(eager & heavy)

        assert not found, (
            f"importing jnwb now eagerly loads {found}; defer the module that pulls it "
            f"through jnwb/_lazy_exports.py")

    def test_import_loads_no_pynwb_hdmf_zarr_or_cupy(self):
        """`import jnwb` loads neither numpy/scipy/pandas nor pynwb/hdmf/zarr/cupy."""
        eager = self._eager_top_level()
        assert "jnwb" in eager, f"the eager set is {sorted(eager)}: nothing was examined"
        found = sorted(eager & {"numpy", "scipy", "pandas", "pynwb", "hdmf", "zarr", "cupy"})
        assert not found, f"importing jnwb eagerly loads {found}"

    def test_the_eager_surface_is_the_one_the_docs_describe(self):
        """`docs/install.md` describes `import jnwb` as fully lazy via `_lazy_exports`."""
        eager = self._eager_top_level()

        assert eager == {"jnwb"}, (
            f"the eager surface is {sorted(eager)}; docs/install.md describes `import jnwb` "
            f"as fully lazy")

    @staticmethod
    def _scipy_importers():
        """Top-level jnwb modules (a package counts once) that import scipy at module scope."""
        import re

        from tests._sources import read_sources

        importers = []
        package = REPO_ROOT / "jnwb"
        for source in read_sources("scipy-importers"):
            head = source.text
            name = source.path.relative_to(package).parts[0].removesuffix(".py")
            if (re.search(r"^(from scipy|import scipy)", head, re.MULTILINE)
                    and name not in importers):
                importers.append(name)
        return importers

    def test_the_scipy_importer_scan_reads_every_file_that_defines_a_public_name(self):
        from tests._sources import unread_by

        self._scipy_importers()
        assert unread_by("scipy-importers") == []

    def test_no_scipy_importer_is_loaded_eagerly(self):
        """None of the scipy-importing modules are imported at `jnwb/__init__.py` top level."""
        import re

        importers = self._scipy_importers()
        init = (REPO_ROOT / "jnwb" / "__init__.py").read_text(encoding="utf-8")
        eager_importers = [m for m in importers
                           if re.search(rf"^from \.{m} import", init, re.MULTILINE)]
        assert eager_importers == [], f"eager scipy importers remain: {eager_importers}"

    def test_jrsa_and_wavemap_stay_callable_after_result_class_access(self):
        """Accessing JRSAResult or WaveMAPResult first must not leave jnwb.jrsa / jnwb.wavemap shadowed as modules."""
        code = (
            "import jnwb\n"
            "_ = jnwb.JRSAResult\n"
            "assert callable(jnwb.jrsa), type(jnwb.jrsa)\n"
            "_ = jnwb.WaveMAPResult\n"
            "assert callable(jnwb.wavemap), type(jnwb.wavemap)\n"
            "print('OK')\n"
        )
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO_ROOT)
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True, text=True, cwd=REPO_ROOT, env=env, check=False,
        )
        assert "OK" in result.stdout, result.stdout + result.stderr
