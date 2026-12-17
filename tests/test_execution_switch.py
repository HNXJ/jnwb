"""One execution switch: every backend argument selects a device or says what ran instead.

``device=`` resolves through ``jnwb._backend.resolve_device`` and ``n_jobs=`` through
``jnwb._parallel.parallel_map``. This module holds every public export that takes either to
that contract, and measures the CUDA paths against the CPU on this machine.

Tolerances, stated before anything was measured:

* **CUDA against CPU**, float64 paths: ``max|cuda - cpu| <= 1e-9 * max|cpu|`` per output
  array. The two use different FFT and solver libraries and different reduction orders, so
  bit equality is not the claim. float64 rounding over the sizes here is about 1e-13; 1e-9
  leaves four orders of margin and is still 100x tighter than a float32 cast (about 1e-7),
  so an estimator swap or a silent downcast fails.
* **Metal against CPU**, 32-bit output requested: ``1e-5 * max|cpu|``. float32 epsilon is
  1.2e-7 and an FFT of these lengths accumulates about ``log2(n)`` of it.
* **Parallel CPU against serial**: bit equality, held by ``tests/test_parallel.py`` for every
  export that takes ``n_jobs``. Seeds are drawn before the loop, so worker count cannot change
  a number.

Measured on an RTX A4000 the worst CUDA disagreement of ``granger`` was 1.2e-13 at the call
below, and 2.2e-11 with conditioning and surrogates over 20 trials. No machine here has Metal, so the JAX code path is exercised on
JAX's CPU platform and the Metal device itself is unverified.
"""

from __future__ import annotations

# PyTorch is imported at collection, before any test can call into cupy.linalg. On Windows,
# once CuPy has loaded its cuSPARSE, `import torch` fails to load torch's own
# (WinError 127), so the PyTorch CUDA check below would pass, skip or fail by whichever test
# ran first in the worker. `test_pytorch_loads_after_cupy_linalg` holds this.
try:
    import torch  # noqa: F401
except Exception:  # absent, or broken: the fresh-process check below tells the two apart
    pass

import functools
import inspect
import subprocess
import sys
import warnings
from dataclasses import fields, is_dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import jnwb
import jnwb._backend as backend
# analyzers binds backend.torch_cuda_available by name: import it before a fixture patches it.
import jnwb.analyzers  # noqa: F401
from jnwb import tfr as tfr_module
from jnwb._lazy_exports import OPTIONAL_SUBMODULES
from jnwb._parallel import parallel_map
from jnwb.trajectory import compute_population_trajectory

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))  # needed: the installed-wheel run clears pythonpath

from scripts import stack_parse  # noqa: E402

CUDA_RTOL = 1e-9
METAL_RTOL = 1e-5

FS = 1000.0
_rng = np.random.default_rng(0)
_T = np.arange(4000) / FS
X = np.sin(2 * np.pi * 20 * _T) + 0.5 * _rng.standard_normal(_T.size)
Y = np.roll(X, 7) + 0.5 * _rng.standard_normal(_T.size)
P = _rng.random((20, 10)) + 0.1
B = _rng.random((20, 10)) + 0.1
SPIKES = np.sort(_rng.uniform(0.0, 50.0, 1500))
POP = _rng.standard_normal((200, 12))
LAMINAR = _rng.standard_normal((16, 2000))


class _Session:
    """Row-index lookup, the convention of ``build_time_resolved_matrix``."""

    def __init__(self, n_units=12):
        r = np.random.default_rng(1)
        self._df = pd.DataFrame({"unit_id": list(range(n_units)), "area": ["V1"] * n_units,
                                 "quality": ["stable"] * n_units})
        self._spikes = {i: np.sort(r.uniform(0.0, 30.0, 200)) for i in range(n_units)}

    def get_units(self, quality=None, area=None):
        return self._df

    def get_spike_times(self, unit_id):
        return self._spikes.get(unit_id, np.array([]))


_EPOCHS = pd.DataFrame({"start_time": np.arange(2.0, 26.0, 1.5)})

#: Every public export with a ``device`` argument, and a small call that exercises it.
DEVICE_CALLS = {
    "band_power": lambda d: jnwb.band_power(X, fs=FS, freq_range=(13, 30), normalize=False, device=d),
    "relative_power": lambda d: jnwb.relative_power(P, B, axis=0, device=d),
    "spectral_tilt": lambda d: jnwb.spectral_tilt(X, fs=FS, device=d),
    "harmonic_analysis": lambda d: jnwb.harmonic_analysis(X, fs=FS, device=d),
    "imaginary_coherency": lambda d: jnwb.imaginary_coherency(X, Y, fs=FS, device=d),
    "wpli": lambda d: jnwb.wpli(X, Y, fs=FS, device=d),
    "cross_area_coherence": lambda d: jnwb.cross_area_coherence(
        X, Y, fs=FS, freq_bands="canonical", n_surrogates=5, device=d),
    "complex_tfr": lambda d: jnwb.complex_tfr(np.stack([X, Y]), FS, np.linspace(5, 80, 6), device=d),
    "granger": lambda d: jnwb.granger(X[:1500], Y[:1500], order=4, signal_class="lfp", device=d),
    "UnitAnalyzer.autocorrelogram": lambda d: jnwb.UnitAnalyzer.autocorrelogram(SPIKES, device=d),
    "PopulationAnalyzer.population_trajectory":
        lambda d: jnwb.PopulationAnalyzer.population_trajectory(POP, device=d),
    "compute_population_trajectory":
        lambda d: compute_population_trajectory(_Session(), "V1", _EPOCHS,
                                                time_window_ms=(-1000, 2000), device=d),
    "rdm": lambda d: jnwb.rdm(POP[:30], device=d),
    "vflip": lambda d: jnwb.vflip(np.abs(LAMINAR[:, :64]) + 1.0, np.linspace(1, 200, 64), device=d),
    "vflip_from_lfp": lambda d: jnwb.vflip_from_lfp(LAMINAR, FS, device=d),
    "jrsa": lambda d: jnwb.jrsa(POP[:30], POP[30:60], permutations=10, null="iid", rng=0, device=d),
}

#: Exports whose ``device`` is a record of what ran, not a request; they select nothing.
DEVICE_RECORDS = {"ComplexTFR", "ExecutionRecord"}

#: Exports whose ``backend`` is a record, likewise.
BACKEND_RECORDS = {"Provenance"}

#: Exports with no CUDA path, which say so and compute on the CPU. band_power and
#: relative_power return a bare float and array, which have nowhere to record a device, so
#: they compute on the CPU rather than on a device they could not name.
CPU_ONLY = {"rdm", "vflip", "vflip_from_lfp", "jrsa", "band_power", "relative_power"}

#: Exports with a CUDA path, for the agreement measurement. compute_population_trajectory
#: reaches CUDA only through PyTorch.
CUDA_CAPABLE = sorted(set(DEVICE_CALLS) - CPU_ONLY)

#: Where each result records the device, for the exports that record one.
RECORD = {
    "complex_tfr": lambda r: r.device,
    "jrsa": lambda r: r.execution["device"],
    "granger": lambda r: r.params["device_used"],
}
for _name in ("spectral_tilt", "harmonic_analysis", "imaginary_coherency", "wpli",
              "cross_area_coherence", "UnitAnalyzer.autocorrelogram",
              "PopulationAnalyzer.population_trajectory", "compute_population_trajectory"):
    RECORD[_name] = lambda r: r["device_used"]


def _public_callables():
    for name in jnwb.__all__:
        if name in OPTIONAL_SUBMODULES:
            # A submodule, so never a device-taking callable; importing it needs its extra.
            continue
        obj = getattr(jnwb, name, None)
        if inspect.isclass(obj):
            yield name, obj
            for member, fn in vars(obj).items():
                if not member.startswith("_"):
                    fn = getattr(obj, member)
                    if callable(fn):
                        yield f"{name}.{member}", fn
        elif callable(obj):
            yield name, obj


def _exports_with(param):
    found = set()
    for name, obj in _public_callables():
        try:
            params = inspect.signature(obj).parameters
        except ValueError:
            continue
        if param in params:
            found.add(name)
    return found


def _runtime_messages(fn):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = fn()
    return result, [str(w.message) for w in caught if issubclass(w.category, RuntimeWarning)]


def _arrays(obj, prefix=""):
    """Numeric leaves of a result, keyed by path. Device records are not numbers."""
    if is_dataclass(obj):
        obj = {f.name: getattr(obj, f.name) for f in fields(obj) if prefix or f.name not in ("execution", "parameters")}
    elif hasattr(obj, "execution") and hasattr(obj, "to_dict"):
        obj = {k: v for k, v in obj.to_dict().items() if k not in ("execution", "parameters")}
    out = {}
    if isinstance(obj, dict):
        for key, value in obj.items():
            out.update(_arrays(value, f"{prefix}.{key}"))
    elif isinstance(obj, (list, tuple)):
        for i, value in enumerate(obj):
            out.update(_arrays(value, f"{prefix}[{i}]"))
    elif isinstance(obj, (np.ndarray, float, int, np.number)) and not isinstance(obj, (bool, np.bool_)):
        arr = np.asarray(obj)
        if arr.dtype.kind in "fciu":
            out[prefix or "."] = arr
    return out


def _worst_relative_gap(ref, got):
    a, b = _arrays(ref), _arrays(got)
    assert a.keys() == b.keys()
    worst = 0.0
    for key in a:
        assert a[key].shape == b[key].shape, key
        assert np.array_equal(np.isfinite(a[key]), np.isfinite(b[key])), key
        finite = np.isfinite(a[key])
        if finite.any():
            scale = float(np.max(np.abs(a[key][finite]))) or 1.0
            worst = max(worst, float(np.max(np.abs(a[key][finite] - b[key][finite]))) / scale)
    return worst


@functools.lru_cache(maxsize=None)
def _torch_has_cuda_in_a_fresh_process() -> bool:
    """Whether PyTorch reaches a CUDA device in an interpreter nothing else has touched.

    The reference the in-process probe is held to: this process may have loaded CuPy's
    libraries first, a fresh one has not.
    """
    probe = "import torch, sys; sys.exit(0 if torch.cuda.is_available() else 3)"
    try:
        done = subprocess.run([sys.executable, "-c", probe], capture_output=True, timeout=300)
    except subprocess.TimeoutExpired:
        return False
    return done.returncode == 0


@pytest.fixture
def no_cuda(monkeypatch):
    monkeypatch.setattr(backend, "gpu_available", lambda prefer=None: False)


@pytest.fixture
def failing_gpu(monkeypatch):
    """A device that probes as present and fails at the first upload, where an
    out-of-memory surfaces. Without CuPy the GPU branch's own import fails instead."""
    monkeypatch.setattr(backend, "gpu_available", lambda prefer=None: True)
    monkeypatch.setattr(backend, "torch_cuda_available", lambda: False)

    def out_of_memory(*args, **kwargs):
        raise MemoryError("simulated")

    for module, attr in (("cupy", "asarray"), ("torch", "as_tensor")):
        try:
            monkeypatch.setattr(__import__(module), attr, out_of_memory)
        except ImportError:
            pass


@pytest.fixture
def jax_cpu_as_metal(monkeypatch, require_optional):
    """The Metal code path, run on JAX's CPU platform: what can be verified here."""
    jax = require_optional("jax", "JNWB_REQUIRE_JAX")
    monkeypatch.setattr(backend, "jax_metal_device", lambda: jax.devices("cpu")[0])


class TestEveryBackendArgumentIsCovered:

    def test_the_device_table_is_every_export_that_takes_device(self):
        assert _exports_with("device") == set(DEVICE_CALLS) | DEVICE_RECORDS

    def test_the_backend_records_are_every_other_backend_argument(self):
        assert _exports_with("backend") == {"jrsa"} | BACKEND_RECORDS

    def test_the_sweep_passes_without_the_vis_extra(self):
        """With Plotly unimportable, `jnwb.vis` is skipped instead of resolved."""
        from pathlib import Path

        root = str(Path(__file__).resolve().parents[1])
        script = (
            "import sys\n"
            f"sys.path.append({root!r})\n"  # needed: child process has no pythonpath
            "sys.modules['plotly'] = None\n"
            "from tests.test_execution_switch import _public_callables\n"
            "names = [name for name, _ in _public_callables()]\n"
            "assert 'vis' not in names, 'the optional submodule was resolved without its extra'\n"
            "assert len(names) > 100, f'only {len(names)} callables found; the sweep is wrong'\n"
            "print('SWEEP_OK')\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=300,
            cwd=root,
        )
        assert result.returncode == 0, result.stderr
        assert "SWEEP_OK" in result.stdout, result.stdout


class TestAnUnavailableDeviceIsAnnounced:

    @pytest.mark.parametrize("name", sorted(DEVICE_CALLS))
    def test_an_unrecognised_device_raises(self, name):
        with pytest.raises(ValueError, match="unrecognised device"):
            DEVICE_CALLS[name]("tpu")

    @pytest.mark.parametrize("metal_present", [False, True], ids=["no-metal", "metal"])
    @pytest.mark.parametrize("name", sorted(DEVICE_CALLS))
    def test_metal_warns_and_names_the_cpu_unless_the_function_runs_there(
            self, name, metal_present, monkeypatch):
        # With a Metal device present, every function but complex_tfr has no Metal path,
        # and complex_tfr's default dtype is 64-bit, which Metal cannot compute.
        monkeypatch.setattr(backend, "jax_metal_available", lambda: metal_present)
        result, messages = _runtime_messages(lambda: DEVICE_CALLS[name]("metal"))
        assert any("device='metal'" in m and "CPU" in m for m in messages), messages
        if name in RECORD:
            assert RECORD[name](result) == "cpu"

    @pytest.mark.parametrize("name", CUDA_CAPABLE)
    def test_a_cuda_failure_midway_is_announced_and_recorded(self, name, failing_gpu):
        result, messages = _runtime_messages(lambda: DEVICE_CALLS[name]("cuda"))
        assert any("GPU computation failed" in m for m in messages), messages
        if name in RECORD:
            assert RECORD[name](result) == "cpu"

    @pytest.mark.parametrize("name", sorted(DEVICE_CALLS))
    def test_cuda_without_a_device_warns_and_names_the_cpu(self, name, no_cuda):
        result, messages = _runtime_messages(lambda: DEVICE_CALLS[name]("cuda"))
        assert any("device='cuda'" in m and "CPU" in m for m in messages), messages
        if name in RECORD:
            assert RECORD[name](result) == "cpu"

    @pytest.mark.parametrize("name", ["band_power", "relative_power"])
    def test_a_bare_return_computes_on_the_cpu_even_with_a_gpu_present(self, name, failing_gpu):
        # A usable GPU is exactly the case that used to run there with no record. The GPU
        # here fails at its first upload, so a GPU attempt would show as a fallback warning.
        result, messages = _runtime_messages(lambda: DEVICE_CALLS[name]("cuda"))
        assert any("no CUDA implementation" in m and "CPU" in m for m in messages), messages
        assert not [m for m in messages if "GPU computation failed" in m], messages
        assert np.array_equal(result, DEVICE_CALLS[name]("cpu"))

    def test_jrsa_says_an_accelerator_backend_was_not_used(self):
        result, messages = _runtime_messages(
            lambda: jnwb.jrsa(POP[:30], POP[30:60], permutations=10, null="iid", rng=0, backend="cupy"))
        assert any("backend='cupy'" in m and "CPU" in m for m in messages), messages
        assert result.execution["backend"] == "numpy"

    def test_jrsa_is_silent_about_a_cpu_backend(self):
        _, messages = _runtime_messages(
            lambda: jnwb.jrsa(POP[:30], POP[30:60], permutations=10, null="iid", rng=0, backend="numpy"))
        assert not [m for m in messages if "backend=" in m]

    def test_parallel_map_says_it_ran_serially_without_joblib(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "joblib", None)
        result, messages = _runtime_messages(lambda: parallel_map(abs, [-1, -2, -3], n_jobs=2))
        assert result == [1, 2, 3]
        assert any("joblib" in m and "serially" in m for m in messages), messages


def _unrecorded(cuda_capable, record):
    """The exports with a CUDA path whose result names no device."""
    return sorted(set(cuda_capable) - set(record))


def _cuda_capable_exports():
    """The device-taking exports whose CUDA path runs, measured through the backend dispatch.

    Read from the package, not from a list. Each export is called with ``device='cuda'`` under
    the ``failing_gpu`` fixture, which makes the dispatch report a GPU whose first upload fails.
    An export whose GPU branch runs announces that failure. One that resolves to CUDA and then
    computes on the CPU says so instead (``jrsa``, ``rdm``, ``vflip``), and one that never asks
    for CUDA says that (``band_power``, ``relative_power``).
    """
    found = set()
    for name in sorted(_exports_with("device") - DEVICE_RECORDS):
        _, messages = _runtime_messages(functools.partial(DEVICE_CALLS[name], "cuda"))
        if any("GPU computation failed" in m for m in messages):
            found.add(name)
    return found


class TestTheResultRecordsTheDevice:

    def test_every_export_with_a_cuda_path_records_its_device(self, failing_gpu):
        assert _unrecorded(_cuda_capable_exports(), RECORD) == []

    def test_the_cuda_list_is_the_set_the_package_runs(self, failing_gpu):
        assert set(CUDA_CAPABLE) == _cuda_capable_exports()

    def test_a_planted_cuda_path_with_no_record_is_reported(self, failing_gpu, monkeypatch):
        """``rdm`` with a GPU branch that fails and announces it, and no entry in RECORD."""
        real = jnwb.rdm

        def planted(X, device=None, **kwargs):
            if backend.resolve_device(device, context="rdm", prefer="cupy") == backend.CUDA:
                try:
                    import cupy

                    cupy.asarray(X)
                except Exception as exc:
                    backend.warn_device_fallback("rdm", exc)
            return real(X, device="cpu", **kwargs)

        monkeypatch.setattr(jnwb, "rdm", planted)
        assert _unrecorded(_cuda_capable_exports(), RECORD) == ["rdm"]

    @pytest.mark.parametrize("name", sorted(RECORD))
    def test_a_cpu_run_records_the_cpu(self, name):
        result, _ = _runtime_messages(lambda: DEVICE_CALLS[name]("cpu"))
        assert RECORD[name](result) == "cpu"

    def test_covariance_pca_records_cuda_on_its_pytorch_path(self, monkeypatch):
        """With CuPy absent the covariance PCA runs its SVD through PyTorch, and a result
        computed there says so."""
        if not _torch_has_cuda_in_a_fresh_process():
            pytest.skip("PyTorch is absent or reaches no CUDA device, in a fresh process")
        # One key, restored alone: clearing sys.modules evicts a torch loaded inside.
        monkeypatch.setitem(sys.modules, "cupy", None)
        result, messages = _runtime_messages(
            lambda: jnwb.PopulationAnalyzer.population_trajectory(POP, device="cuda"))
        assert result["device_used"] == "cuda", messages
        cpu = jnwb.PopulationAnalyzer.population_trajectory(POP, device="cpu")
        assert _worst_relative_gap(cpu, result) <= CUDA_RTOL

    def test_covariance_pca_pins_each_component_sign_on_the_cpu(self):
        components = jnwb.PopulationAnalyzer.population_trajectory(POP, device="cpu")["components"]
        pivots = components[np.arange(components.shape[0]), np.argmax(np.abs(components), axis=1)]
        assert np.all(pivots > 0)


@pytest.mark.skipif(not backend.cupy_available(),
                    reason="no CUDA device through CuPy: CI has no GPU, so these agreement "
                           "measurements run only on a GPU machine")
class TestCudaAgreesWithTheCpu:

    @pytest.mark.parametrize("name", CUDA_CAPABLE)
    def test_within_tolerance_and_recorded(self, name):
        if name == "compute_population_trajectory":
            # Its CUDA path is PyTorch's. Skip only when PyTorch has no CUDA device even in a
            # fresh interpreter; if it has one there, it must have one here.
            if not _torch_has_cuda_in_a_fresh_process():
                pytest.skip("PyTorch is absent or reaches no CUDA device, in a fresh process")
            assert backend.torch_cuda_available(), (
                "PyTorch reaches CUDA in a fresh process but not in this one"
            )
        cpu, _ = _runtime_messages(lambda: DEVICE_CALLS[name]("cpu"))
        cuda, messages = _runtime_messages(lambda: DEVICE_CALLS[name]("cuda"))
        assert not [m for m in messages if "device" in m or "GPU" in m], messages
        assert _worst_relative_gap(cpu, cuda) <= CUDA_RTOL
        if name in RECORD:
            assert RECORD[name](cuda) == "cuda"

    def test_granger_with_trials_conditioning_and_surrogates_agrees(self):
        """Every fit of the call on the GPU: order selection, Z in both models, the null."""
        r = np.random.default_rng(3)
        x = r.standard_normal((20, 400))
        y = 0.4 * np.roll(x, 2, axis=1) + r.standard_normal((20, 400))
        z = r.standard_normal((20, 400))

        def call(device):
            return jnwb.granger(x, y, order="auto", Z=z, n_surrogates=19, signal_class="lfp",
                                device=device)

        cpu, _ = _runtime_messages(lambda: call("cpu"))
        cuda, messages = _runtime_messages(lambda: call("cuda"))
        assert messages == []
        assert cuda.params["device_used"] == "cuda"
        assert cuda.params["order_x_to_y"] == cpu.params["order_x_to_y"]
        assert cuda.params["order_y_to_x"] == cpu.params["order_y_to_x"]
        assert _worst_relative_gap(cpu, cuda) <= CUDA_RTOL

    def test_a_granger_fit_that_fails_midway_recomputes_the_whole_call_on_the_cpu(self, monkeypatch):
        import cupy

        real, calls = cupy.linalg.lstsq, []

        def fail_on_the_third(*args, **kwargs):
            calls.append(1)
            if len(calls) == 3:
                raise MemoryError("simulated")
            return real(*args, **kwargs)

        def call(device):
            return jnwb.granger(X[:1500], Y[:1500], order="auto", n_surrogates=9,
                                signal_class="lfp", device=device)

        cpu = call("cpu")
        monkeypatch.setattr(cupy.linalg, "lstsq", fail_on_the_third)
        got, messages = _runtime_messages(lambda: call("cuda"))
        assert any("granger: GPU computation failed" in m for m in messages), messages
        assert len(calls) == 3, "the failure must come part-way, after GPU fits ran"
        assert got.params["device_used"] == "cpu"
        assert (got.x_to_y, got.y_to_x) == (cpu.x_to_y, cpu.y_to_x)
        assert (got.p_x_to_y, got.p_y_to_x, got.p_net) == (cpu.p_x_to_y, cpu.p_y_to_x, cpu.p_net)
        assert got.params["order_x_to_y"] == cpu.params["order_x_to_y"]

    def test_pytorch_loads_after_cupy_linalg(self):
        """After a cupy.linalg call, PyTorch still reaches CUDA wherever a fresh process says it
        can, so the PyTorch agreement check above runs whatever ran before it."""
        import cupy

        cupy.linalg.svd(cupy.ones((4, 3)), full_matrices=False)
        cupy.cuda.Device().synchronize()
        if not _torch_has_cuda_in_a_fresh_process():
            pytest.skip("PyTorch is absent or reaches no CUDA device, in a fresh process")
        assert backend.torch_cuda_available()


_DOCS = __import__("pathlib").Path(__file__).resolve().parents[1] / "docs"


def _named_exports(text):
    """The exports in DEVICE_CALLS that `text` names in backticks."""
    import re

    return {name for name in re.findall(r"`([A-Za-z_.]+)`", text) if name in DEVICE_CALLS}


class TestTheDeviceDocumentationMatchesTheCode:
    """The pages that list which functions reach a GPU name the sets this module measures.

    The proxy to avoid: checking that a stale phrase is gone. Each page's GPU list and its
    CPU-only list must each equal the set the tests above hold to behaviour, so a function
    that gains or loses a GPU path fails here until the pages say so.
    """

    def test_the_install_page(self):
        text = (_DOCS / "install.md").read_text(encoding="utf-8")
        section = text.split("### GPU and parallel execution", 1)[1].split("\n\n")[1]
        sentences = " ".join(section.split()).split(". ")
        gpu = [s for s in sentences if "runs on an NVIDIA GPU in" in s]
        cpu = [s for s in sentences if "have no GPU path" in s]
        assert len(gpu) == 1 and len(cpu) == 1, sentences
        assert _named_exports(gpu[0]) == set(CUDA_CAPABLE)
        assert _named_exports(cpu[0]) == CPU_ONLY

    def test_the_operation_specifications(self):
        text = (_DOCS / "10_operation_specifications.md").read_text(encoding="utf-8")
        lines = text.splitlines()
        gpu = [line for line in lines if line.startswith("- **GPU paths**")]
        cpu = [line for line in lines if line.startswith("- **No GPU path**")]
        assert len(gpu) == 1 and len(cpu) == 1
        assert _named_exports(gpu[0]) == set(CUDA_CAPABLE)
        assert _named_exports(cpu[0]) == CPU_ONLY

    def test_every_operation_row_states_the_measured_device(self):
        """Each row's device cell agrees with the sets above: a CPU-only export says "CPU only"
        and names no CUDA, a CUDA-capable one names CUDA, and a row with no `device` argument
        claims no GPU."""
        import re

        text = (_DOCS / "10_operation_specifications.md").read_text(encoding="utf-8")
        table = text.split("## 2. Operation Specifications", 1)[1]
        rows = [stack_parse.cells(line)
                for line in table.splitlines() if line.startswith("|")]
        header, body = rows[0], [r for r in rows[2:] if len(r) == len(rows[0])]
        assert len(body) == len(rows) - 2, "a row has a different cell count from the header"
        column = header.index("Randomness & Device")
        checked = set()
        for row in body:
            match = re.fullmatch(r"`([A-Za-z_.]+)`", row[0])
            name, cell = (match.group(1) if match else row[0]), row[column]
            claims_gpu = "CUDA" in cell or "GPU" in cell
            if name in CPU_ONLY:
                assert "CPU only" in cell and not claims_gpu, (name, cell)
            elif name in DEVICE_CALLS:
                assert "CUDA" in cell, (name, cell)
            else:
                assert not claims_gpu, (name, cell)
            checked.add(name)
        assert CPU_ONLY & checked, "the table must hold at least one device-taking row"


class TestMetal:
    """Implemented and unverified on Metal hardware; the JAX path is verified here."""

    def _tfr(self, device, dtype=np.complex64):
        return jnwb.complex_tfr(np.stack([X, Y]), FS, np.linspace(5, 80, 6), dtype=dtype, device=device)

    def test_complex_tfr_runs_its_jax_path_and_agrees_with_the_cpu(self, jax_cpu_as_metal, monkeypatch):
        ran = []
        real = tfr_module._convolve_jax
        monkeypatch.setattr(tfr_module, "_convolve_jax", lambda *a: ran.append(1) or real(*a))
        cpu = self._tfr("cpu")
        metal, messages = _runtime_messages(lambda: self._tfr("metal"))
        assert ran and not messages
        assert metal.device == "metal" and metal.z.dtype == np.complex64
        assert np.max(np.abs(metal.z - cpu.z)) <= METAL_RTOL * np.max(np.abs(cpu.z))

    def test_a_64_bit_request_is_computed_on_the_cpu_and_says_why(self, jax_cpu_as_metal):
        result, messages = _runtime_messages(lambda: self._tfr("metal", dtype=np.complex128))
        assert any("64-bit" in m and "CPU" in m for m in messages), messages
        assert result.device == "cpu"

    def test_a_metal_failure_recomputes_on_the_cpu(self, jax_cpu_as_metal, monkeypatch):
        def broken(*args):
            raise RuntimeError("simulated")

        monkeypatch.setattr(tfr_module, "_convolve_jax", broken)
        result, messages = _runtime_messages(lambda: self._tfr("metal"))
        assert any("GPU computation failed" in m for m in messages), messages
        assert result.device == "cpu"
        assert np.array_equal(result.z, self._tfr("cpu").z)


class TestConvolveGpuTransferCounts:
    """_convolve_gpu performs <= 2 H2D transfers and == 1 D2H transfer regardless of n_freqs."""

    def test_convolve_gpu_transfer_budget_and_cpu_parity(self, monkeypatch):
        import sys
        import types

        h2d_count = 0
        d2h_count = 0

        class _FakeCpArray:
            def __init__(self, arr):
                self._arr = np.asarray(arr)

            def __getitem__(self, item):
                return _FakeCpArray(self._arr[item])

            def __setitem__(self, item, val):
                self._arr[item] = val._arr if isinstance(val, _FakeCpArray) else val

            def __mul__(self, other):
                o = other._arr if isinstance(other, _FakeCpArray) else other
                return _FakeCpArray(self._arr * o)

            def astype(self, dtype, copy=False):
                return _FakeCpArray(self._arr.astype(dtype, copy=copy))

        def _asarray(arr):
            nonlocal h2d_count
            h2d_count += 1
            return _FakeCpArray(np.array(arr, copy=True))

        def _asnumpy(obj):
            nonlocal d2h_count
            d2h_count += 1
            return np.array(obj._arr, copy=True)

        fake_cp = types.SimpleNamespace(
            asarray=_asarray,
            asnumpy=_asnumpy,
            empty=lambda shape, dtype=np.complex128: _FakeCpArray(np.empty(shape, dtype=dtype)),
            moveaxis=lambda a, src, dst: _FakeCpArray(np.moveaxis(a._arr, src, dst)),
            fft=types.SimpleNamespace(
                fft=lambda a, n=None, axis=-1: _FakeCpArray(np.fft.fft(a._arr, n=n, axis=axis)),
                ifft=lambda a, axis=-1: _FakeCpArray(np.fft.ifft(a._arr, axis=axis)),
            ),
        )
        monkeypatch.setitem(sys.modules, "cupy", fake_cp)

        rng = np.random.default_rng(77)
        arr = rng.standard_normal((3, 256))
        freqs = np.geomspace(8.0, 80.0, 12)
        kernels = [jnwb.morlet_wavelet(f, 500.0, n_cycles=5.0)[1].reshape(1, -1) for f in freqs]
        out_gpu = tfr_module._convolve_gpu(arr, kernels, time_dim=1, out_shape=(3, 12, 256), dtype=np.complex128)
        out_cpu = jnwb.complex_tfr(arr, fs=500.0, freqs_hz=freqs, n_cycles=5.0, dtype=np.complex128, device="cpu").z

        assert h2d_count <= 2, f"expected <= 2 H2D transfers, got {h2d_count}"
        assert d2h_count == 1, f"expected == 1 D2H transfer, got {d2h_count}"
        np.testing.assert_allclose(out_gpu, out_cpu, rtol=1e-11, atol=1e-12)


def test_complex_tfr_falls_back_to_jax_cuda_when_cupy_absent(monkeypatch):
    import jnwb._backend as _backend

    if not _backend.jax_cuda_available():
        pytest.skip("JAX CUDA device not available")
    monkeypatch.setattr(_backend, "cupy_available", lambda: False)
    rng = np.random.default_rng(19)
    sig = rng.normal(size=(4, 512))
    freqs = np.array([10.0, 20.0, 40.0])
    cpu = jnwb.complex_tfr(sig, fs=1000.0, freqs_hz=freqs, device="cpu", dtype=np.complex64)
    jax_gpu = jnwb.complex_tfr(sig, fs=1000.0, freqs_hz=freqs, device="cuda", dtype=np.complex64)
    assert jax_gpu.device == "cuda"
    rel_err = np.linalg.norm(jax_gpu.z - cpu.z) / np.linalg.norm(cpu.z)
    assert rel_err < 1e-5


def test_cpu_thread_cap_honors_env_and_warns_on_non_integer(monkeypatch):
    from jnwb._parallel import cpu_thread_cap

    monkeypatch.delenv("JNWB_NUM_THREADS", raising=False)
    monkeypatch.delenv("OMP_NUM_THREADS", raising=False)
    assert 1 <= cpu_thread_cap(max_threads=4) <= 4
    monkeypatch.setenv("OMP_NUM_THREADS", "1")
    assert cpu_thread_cap(max_threads=4) == 1
    monkeypatch.setenv("JNWB_NUM_THREADS", "2")
    monkeypatch.setenv("OMP_NUM_THREADS", "4")
    assert cpu_thread_cap(max_threads=4) == 2
    monkeypatch.setenv("JNWB_NUM_THREADS", "bogus")
    with pytest.warns(RuntimeWarning, match="JNWB_NUM_THREADS"):
        assert cpu_thread_cap(max_threads=4) == 4


def test_parallel_map_caches_threadpoolctl_lookup(monkeypatch):
    """Red-first check for 32-07: find_spec('threadpoolctl') is not called per chunk."""
    import importlib.util
    import joblib
    from jnwb import _parallel

    calls = 0
    orig_find_spec = importlib.util.find_spec

    def _counting_find_spec(name, *args, **kwargs):
        nonlocal calls
        if name == "threadpoolctl":
            calls += 1
        return orig_find_spec(name, *args, **kwargs)

    class _SyncParallel:
        def __init__(self, **_kwargs):
            pass

        def __call__(self, tasks):
            return [fn(*args, **kwargs) for fn, args, kwargs in tasks]

    monkeypatch.setattr(importlib.util, "find_spec", _counting_find_spec)
    monkeypatch.setattr(joblib, "Parallel", _SyncParallel)
    res1 = _parallel.parallel_map(lambda x: x * 2, list(range(12)), n_jobs=2, chunks_per_worker=2)
    res2 = _parallel.parallel_map(lambda x: x * 2, list(range(12)), n_jobs=2, chunks_per_worker=2)
    assert res1 == res2 == [x * 2 for x in range(12)]
    assert calls <= 1

