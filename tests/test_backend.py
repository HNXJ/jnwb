"""Tests for jnwb._backend -- one device probe, one fallback policy, and no silence.

The defect this module replaces: ~15 call sites across 7 modules each carried their own
GPU probe and their own fallback, two of them asking different questions (a bare
`import cupy` vs `torch.cuda.is_available()`), and none of them telling the caller when
a requested GPU quietly became a CPU.
"""
from __future__ import annotations

import warnings

import numpy as np
import pytest

from jnwb._backend import (
    CPU,
    CUDA,
    cupy_available,
    gpu_available,
    resolve_device,
    torch_cuda_available,
    warn_device_fallback,
)


class TestCapabilityProbes:
    def test_probes_return_booleans(self):
        assert isinstance(cupy_available(), bool)
        assert isinstance(torch_cuda_available(), bool)
        assert isinstance(gpu_available(), bool)

    def test_gpu_available_is_the_disjunction_of_the_backends(self):
        assert gpu_available() == (cupy_available() or torch_cuda_available())

    def test_prefer_selects_a_single_backend(self):
        assert gpu_available(prefer="cupy") == cupy_available()
        assert gpu_available(prefer="torch") == torch_cuda_available()

    def test_probes_never_raise_without_a_gpu(self):
        """A capability probe that throws is worse than one that returns False."""
        for probe in (cupy_available, torch_cuda_available, gpu_available):
            probe()


class TestResolveDevice:
    def test_cpu_and_none_resolve_to_cpu_silently(self):
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            assert resolve_device("cpu", context="t") == CPU
            assert resolve_device(None, context="t") == CPU
        assert record == [], "a caller who asked for CPU was denied nothing"

    def test_case_and_whitespace_tolerated(self):
        assert resolve_device("  CPU ", context="t") == CPU

    def test_unrecognised_device_raises_rather_than_running_on_cpu(self):
        """A typo used to fall through every `if device == 'cuda'` and run on CPU."""
        with pytest.raises(ValueError, match="unrecognised device"):
            resolve_device("gpu0", context="t")
        with pytest.raises(ValueError, match="unrecognised device"):
            resolve_device("CUDA:1", context="t")

    def test_cuda_request_resolves_to_a_real_device_or_warns(self):
        """Whatever this machine has, the answer and the warning must agree."""
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            resolved = resolve_device("cuda", context="t")
        warned = [w for w in record if issubclass(w.category, RuntimeWarning)]
        if gpu_available():
            assert resolved == CUDA
            assert warned == [], "a delivered GPU must not warn"
        else:
            assert resolved == CPU
            assert len(warned) == 1, "a denied GPU must always warn"
            assert "cuda" in str(warned[0].message).lower()

    def test_denied_gpu_warning_names_the_caller(self, monkeypatch):
        import jnwb._backend as backend

        monkeypatch.setattr(backend, "gpu_available", lambda prefer=None: False)
        with pytest.warns(RuntimeWarning, match="my_function"):
            assert backend.resolve_device("cuda", context="my_function") == CPU

    def test_gpu_alias_is_accepted(self, monkeypatch):
        import jnwb._backend as backend

        monkeypatch.setattr(backend, "gpu_available", lambda prefer=None: True)
        assert backend.resolve_device("gpu", context="t") == CUDA


def _oserror(message, winerror=None):
    exc = OSError(message)
    exc.winerror = winerror
    return exc


class TestLoaderErrorClassification:
    @pytest.mark.parametrize("exc", [
        _oserror("opaque", winerror=126),
        _oserror("opaque", winerror=193),
        _oserror("opaque", winerror=1114),
        _oserror("DLL load failed while importing _core"),
        _oserror("libtorch_cuda.so: undefined symbol: cudaGetDriverEntryPoint"),
        _oserror("libcudart.so.12: cannot open shared object file"),
        _oserror('Error loading "cusparse64_12.dll" or one of its dependencies.'),
        _oserror("dlopen(libcudart.dylib, 6): image not found"),
        _oserror("dlopen(libcudart.dylib, 6): Library not loaded: @rpath/libcudart.12.dylib"),
    ], ids=["winerror-126", "winerror-193", "winerror-1114", "dll-load-failed",
            "undefined-symbol", "cannot-open-shared-object", "error-loading", "image-not-found",
            "library-not-loaded"])
    def test_a_library_that_failed_to_load_is_a_loader_error(self, exc):
        from jnwb._backend import _is_loader_error
        assert _is_loader_error(exc)

    def test_a_permission_error_is_not_a_loader_error(self):
        from jnwb._backend import _is_loader_error
        assert not _is_loader_error(PermissionError(13, "Permission denied", "libcuda.so"))
        assert not _is_loader_error(_oserror("opaque", winerror=5))

    def test_mixed_failures_name_each_and_advise_for_the_loader_failure(self, monkeypatch):
        import jnwb._backend as backend

        def cupy_denied():
            raise PermissionError(13, "Permission denied", "libcuda.so")

        def torch_unloadable():
            raise _oserror("opaque", winerror=127)

        monkeypatch.setattr(backend, "_cupy_device_count", cupy_denied)
        monkeypatch.setattr(backend, "_torch_cuda", torch_unloadable)
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            assert backend.resolve_device("cuda", context="t") == CPU
        messages = [str(w.message) for w in record if issubclass(w.category, RuntimeWarning)]
        assert len(messages) == 1, messages
        assert "CuPy raised PermissionError: [Errno 13] Permission denied" in messages[0]
        assert "PyTorch could not load its libraries (OSError: opaque)" in messages[0]
        assert "import torch first" in messages[0] and "import cupy first" not in messages[0]


    def test_two_loader_failures_advise_for_the_first_backend(self, monkeypatch):
        import jnwb._backend as backend

        def cupy_unloadable():
            raise _oserror("opaque", winerror=126)

        def torch_unloadable():
            raise _oserror("opaque", winerror=127)

        monkeypatch.setattr(backend, "_cupy_device_count", cupy_unloadable)
        monkeypatch.setattr(backend, "_torch_cuda", torch_unloadable)
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            assert backend.resolve_device("cuda", context="t") == CPU
        messages = [str(w.message) for w in record if issubclass(w.category, RuntimeWarning)]
        assert len(messages) == 1, messages
        assert "CuPy could not load its libraries" in messages[0]
        assert "PyTorch could not load its libraries" in messages[0]
        assert "import cupy first" in messages[0] and "import torch first" not in messages[0]


class TestFallbackWarning:
    def test_warns_and_names_the_exception(self):
        with pytest.warns(RuntimeWarning, match="RuntimeError: simulated OOM"):
            warn_device_fallback("some_function", RuntimeError("simulated OOM"))

    def test_says_partial_work_was_discarded(self):
        """A mixed result is the thing this warning exists to rule out."""
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            warn_device_fallback("f", ValueError("x"))
        mine = [w for w in record if issubclass(w.category, RuntimeWarning)]
        assert "discarded" in str(mine[0].message)


class TestCallSitesAreRouted:
    """Every GPU decision must come from _backend, not a local probe."""

    ROUTED_MODULES = ["spectral", "analyzers", "connectivity", "tfr", "trajectory"]

    def test_routed_modules_import_the_shared_resolver(self):
        import importlib
        import pathlib

        root = pathlib.Path(__file__).resolve().parents[1] / "jnwb"
        for name in self.ROUTED_MODULES:
            module = importlib.import_module(f"jnwb.{name}")
            has_resolver = hasattr(module, "resolve_device")
            if not has_resolver and hasattr(module, "__path__"):
                for sub in sorted((root / name).glob("*.py")):
                    if sub.name == "__init__.py":
                        continue
                    if hasattr(importlib.import_module(f"jnwb.{name}.{sub.stem}"), "resolve_device"):
                        has_resolver = True
                        break
            assert has_resolver, (
                f"jnwb.{name} does not route its device decision through _backend"
            )

    def test_no_routed_module_decides_capability_by_importing_a_gpu_library(self):
        """`import cupy` succeeds with no driver, so it never proved a GPU existed.

        Named for cupy, this searched only for `torch.cuda.is_available()`, so the
        defect in its own docstring -- a bare cupy import standing in for a capability
        decision -- was the one case it could not report. The rule is checked over both
        libraries and by import rather than by one spelling of one probe: a function
        that imports a GPU library must also resolve capability, unless it is a `*_gpu`
        implementation, which by construction runs only after a caller has resolved.
        """
        import ast
        import pathlib

        root = pathlib.Path(__file__).resolve().parents[1] / "jnwb"
        gpu_libs = {"cupy", "torch"}

        def imports_a_gpu_library(node):
            for child in ast.walk(node):
                if isinstance(child, ast.Import):
                    for alias in child.names:
                        if alias.name.split(".")[0] in gpu_libs:
                            yield child.lineno, alias.name
                elif isinstance(child, ast.ImportFrom) and child.module:
                    if child.module.split(".")[0] in gpu_libs:
                        yield child.lineno, child.module

        def resolves_capability(node):
            return any(
                (getattr(c.func, "id", None) or getattr(c.func, "attr", None))
                in ("resolve_device", "gpu_available")
                for c in ast.walk(node)
                if isinstance(c, ast.Call)
            )

        offenders = []
        checked = 0
        for name in self.ROUTED_MODULES:
            # a module, or every file of a package
            single = root / f"{name}.py"
            paths = [single] if single.is_file() else sorted((root / name).glob("*.py"))
            assert paths, f"jnwb.{name} has no source file under {root}"
            for path in paths:
                where = path.relative_to(root).as_posix()
                tree = ast.parse(path.read_text(encoding="utf-8"))
                for node in tree.body:
                    for lineno, mod in imports_a_gpu_library(
                        ast.Module(body=[node], type_ignores=[])
                    ):
                        if isinstance(node, (ast.Import, ast.ImportFrom)):
                            offenders.append(f"{where}:{lineno}: module-level {mod}")
                for fn in ast.walk(tree):
                    if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        continue
                    found = list(imports_a_gpu_library(fn))
                    if not found:
                        continue
                    checked += 1
                    if fn.name.endswith("_gpu") or resolves_capability(fn):
                        continue
                    for lineno, mod in found:
                        offenders.append(f"{where}:{lineno}: {fn.name} imports {mod}")

        assert checked, "no routed module imports a GPU library; this test checks nothing"
        assert offenders == [], (
            "device capability must be decided by _backend.resolve_device, not by whether "
            "an import succeeded: " + "; ".join(offenders)
        )


class TestComplexTfrDevice:
    """complex_tfr(device='cuda') must match the CPU transform or fall back wholesale, loudly."""

    @staticmethod
    def _data():
        return np.random.default_rng(0).normal(size=(3, 1200))

    def test_cpu_is_the_default_and_is_recorded(self):
        from jnwb.tfr import complex_tfr

        out = complex_tfr(self._data(), fs=1000.0, freqs=np.array([10.0, 20.0, 40.0]))
        assert out.device == CPU

    def test_cuda_matches_cpu_or_warns(self):
        from jnwb.tfr import complex_tfr

        freqs = np.array([10.0, 20.0, 40.0])
        cpu = complex_tfr(self._data(), fs=1000.0, freqs=freqs)
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            gpu = complex_tfr(self._data(), fs=1000.0, freqs=freqs, device="cuda")
        if gpu_available(prefer="cupy"):
            assert gpu.device == CUDA
            np.testing.assert_allclose(gpu.z, cpu.z, rtol=0, atol=1e-10)
        else:
            assert gpu.device == CPU
            assert any(issubclass(w.category, RuntimeWarning) for w in record)
        np.testing.assert_array_equal(gpu.coi_mask, cpu.coi_mask)

    def test_gpu_failure_falls_back_wholesale_and_warns(self, monkeypatch):
        import jnwb._backend as backend
        import jnwb.tfr as tfr

        def boom(*args, **kwargs):
            raise RuntimeError("simulated CUDA failure")

        monkeypatch.setattr(backend, "gpu_available", lambda prefer=None: True)
        monkeypatch.setattr(tfr, "_convolve_gpu", boom)
        freqs = np.array([10.0, 20.0])
        with pytest.warns(RuntimeWarning, match="complex_tfr"):
            out = tfr.complex_tfr(self._data(), fs=1000.0, freqs=freqs, device="cuda")
        assert out.device == CPU
        np.testing.assert_array_equal(out.z, tfr.complex_tfr(self._data(), fs=1000.0, freqs=freqs).z)


def test_concurrent_resolutions_each_name_only_their_own_load_failure(monkeypatch):
    """io-13: one module-level failure dict served every thread, so a second resolution's
    clear and write replaced the first's cause before the first read it."""
    import threading
    from types import SimpleNamespace

    import jnwb._backend as backend

    both_probed = threading.Barrier(2, timeout=10)

    def cupy_unloadable():
        raise OSError(f"cannot open shared object in {threading.current_thread().name}")

    def torch_absent():
        both_probed.wait()
        raise ImportError("no torch")

    seen = []
    monkeypatch.setattr(backend, "_cupy_device_count", cupy_unloadable)
    monkeypatch.setattr(backend, "_torch_cuda", torch_absent)
    monkeypatch.setattr(backend, "warnings", SimpleNamespace(
        warn=lambda message, *a, **k: seen.append((threading.current_thread().name, message))))
    results = {}

    def resolve():
        results[threading.current_thread().name] = backend.resolve_device("cuda", context="t")

    threads = [threading.Thread(target=resolve, name=name) for name in ("lane-a", "lane-b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    assert results == {"lane-a": CPU, "lane-b": CPU}
    assert sorted(name for name, _ in seen) == ["lane-a", "lane-b"], seen
    for name, message in seen:
        assert f"cannot open shared object in {name}" in message, (name, message)
        other = "lane-b" if name == "lane-a" else "lane-a"
        assert other not in message, (name, message)
