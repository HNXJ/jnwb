"""Unified execution and CLI tests for consolidated examples (tutorials, notebooks, quickstart figure)."""
from __future__ import annotations

import atexit
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import matplotlib
import numpy as np
import pytest

matplotlib.use("Agg")

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))  # needed: the installed-wheel run clears pythonpath

from scripts.gates.docs import tutorial_scripts  # noqa: E402

TUTORIAL_DIR = REPO_ROOT / "examples" / "tutorials"
NOTEBOOK_DIR = REPO_ROOT / "examples" / "notebooks"
TUTORIALS = tutorial_scripts(REPO_ROOT)
NOTEBOOKS = sorted(NOTEBOOK_DIR.glob("*.ipynb"))

KERNEL_START_TIMEOUT_S = 180
CELL_TIMEOUT_S = 300
KERNEL_SHUTDOWN_TIMEOUT_S = 15
KERNEL_START_ATTEMPTS = 3
PORT_TAKEN = ("Address in use", "Address already in use")
_LAST_RUN: dict = {}


def _example_env() -> dict[str, str]:
    env = os.environ.copy()
    if not env.get("JNWB_EXPECTED_PACKAGE_ROOT"):
        env["PYTHONPATH"] = os.pathsep.join([str(REPO_ROOT), env.get("PYTHONPATH", "")]).rstrip(os.pathsep)
    return env


def _assert_package_root(env: dict[str, str]) -> None:
    expected = env.get("JNWB_EXPECTED_PACKAGE_ROOT")
    if not expected:
        return
    check_code = (
        "import os, pathlib, jnwb; "
        "p = pathlib.Path(jnwb.__file__).resolve(); "
        "print(p); "
        "root = pathlib.Path(os.environ['JNWB_EXPECTED_PACKAGE_ROOT']).resolve(); "
        "assert root in p.parents, f'imported jnwb from {p}, outside {root}'"
    )
    res = subprocess.run(
        [sys.executable, "-c", check_code],
        cwd=tempfile.gettempdir(), env=env, capture_output=True, text=True,
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_tutorials_and_notebooks_are_nonempty_and_paired():
    assert len(TUTORIALS) >= 5, [p.name for p in TUTORIALS]
    for script in TUTORIALS:
        assert (REPO_ROOT / "docs" / "tutorials" / f"{script.stem}.md").is_file()
    assert [p.name for p in NOTEBOOKS] == ["unit_quality.ipynb"]


@pytest.fixture(scope="session")
def _package_root_verified():
    _assert_package_root(_example_env())


@pytest.fixture(scope="module")
def _wavemap_cli_run(tmp_path_factory, _package_root_verified):
    target = TUTORIAL_DIR / "10_wavemap.py"
    out_dir = tmp_path_factory.mktemp("wavemap_out")
    env = _example_env()
    cwd = tempfile.gettempdir() if env.get("JNWB_EXPECTED_PACKAGE_ROOT") else REPO_ROOT
    res = subprocess.run([sys.executable, str(target), str(out_dir)], cwd=cwd, env=env, capture_output=True, text=True)
    return res, out_dir


@pytest.mark.parametrize("path", TUTORIALS, ids=lambda p: p.name)
def test_tutorial_executes(path: Path, _package_root_verified, request):
    if path.name == "10_wavemap.py":
        res, _ = request.getfixturevalue("_wavemap_cli_run")
        assert res.returncode == 0, res.stdout + res.stderr
        return
    env = _example_env()
    cwd = tempfile.gettempdir() if env.get("JNWB_EXPECTED_PACKAGE_ROOT") else REPO_ROOT
    res = subprocess.run([sys.executable, str(path)], cwd=cwd, env=env, capture_output=True, text=True)
    assert res.returncode == 0, res.stdout + res.stderr


def _external_nwb(path: Path) -> Path:
    from pynwb import NWBHDF5IO, NWBFile
    from pynwb.ecephys import ElectricalSeries

    nwb = NWBFile(
        session_description="written by a lab that has never heard of jnwb",
        identifier="EXTERNAL_FIXTURE",
        session_start_time=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    device = nwb.create_device(name="probe")
    group = nwb.create_electrode_group(name="shank0", description="one shank", location="cortex", device=device)
    for index in range(4):
        nwb.add_electrode(group=group, location="cortex", x=0.0, y=0.0, z=float(index))
    region = nwb.create_electrode_table_region(list(range(4)), "all four")
    rng = np.random.default_rng(11)
    nwb.add_acquisition(
        ElectricalSeries(
            name="ElectricalSeries",
            data=rng.standard_normal((5_000, 4)).astype("float32"),
            electrodes=region, starting_time=0.0, rate=1000.0,
        )
    )
    nwb.add_epoch_column(name="stimulus", description="stimulus code")
    for index in range(6):
        nwb.add_epoch(start_time=index * 0.5, stop_time=index * 0.5 + 0.3, stimulus=index % 3)
    with NWBHDF5IO(str(path), "w") as io:
        io.write(nwb)
    return path


def test_tutorial_00_cli_branches(tmp_path: Path):
    target = TUTORIAL_DIR / "00_your_own_file.py"
    external = _external_nwb(tmp_path / "foreign.nwb")
    env = _example_env()
    cwd = tempfile.gettempdir() if env.get("JNWB_EXPECTED_PACKAGE_ROOT") else REPO_ROOT
    for args in ([str(external)], [str(external), "epochs"]):
        res = subprocess.run([sys.executable, str(target), *args], cwd=cwd, env=env, capture_output=True, text=True)
        assert res.returncode == 0, res.stdout + res.stderr
        assert "No path given" not in res.stdout


def test_wavemap_cli_writes_html(_wavemap_cli_run):
    res, out_dir = _wavemap_cli_run
    assert res.returncode == 0, res.stdout + res.stderr
    html = out_dir / "10_wavemap.html"
    assert html.is_file() and html.stat().st_size > 0


def _make_client(nb, tmp_path, ipc, kernel_argv):
    from jupyter_client.manager import AsyncKernelManager
    import nbclient

    km = AsyncKernelManager(kernel_name="python3", **ipc)
    km.kernel_spec.argv[0] = sys.executable
    if kernel_argv is not None:
        km.kernel_spec.argv = list(kernel_argv)
    km.shutdown_wait_time = KERNEL_SHUTDOWN_TIMEOUT_S
    _LAST_RUN.update(km=km)
    return nbclient.NotebookClient(
        nb, timeout=CELL_TIMEOUT_S, startup_timeout=KERNEL_START_TIMEOUT_S,
        km=km, resources={"metadata": {"path": str(tmp_path)}},
    )


def _unregister_hooks(clients: list) -> None:
    for client in clients:
        hook = getattr(client, "_cleanup_kernel", None)
        if hook is not None:
            atexit.unregister(hook)


def _run_bounded(path, nb, tmp_path, ipc, kernel_argv):
    budget = KERNEL_START_TIMEOUT_S + CELL_TIMEOUT_S * len(nb.cells) + KERNEL_SHUTDOWN_TIMEOUT_S
    _LAST_RUN.update(budget=budget, starts=0)
    outcome, clients = {}, []
    abandoned = threading.Event()

    def run():
        for attempt in range(KERNEL_START_ATTEMPTS):
            log = tmp_path / f"kernel_stderr_{attempt}.txt"
            try:
                clients.append(_make_client(nb, tmp_path, ipc, kernel_argv))
                _LAST_RUN["starts"] = attempt + 1
                with open(log, "w") as stderr:
                    outcome["nb"] = clients[-1].execute(stderr=stderr)
                outcome.pop("error", None)
                return
            except BaseException as exc:
                outcome["error"] = exc
            text = log.read_text(errors="replace") if log.exists() else ""
            if not (isinstance(outcome["error"], RuntimeError) and any(s in text for s in PORT_TAKEN)) or abandoned.is_set():
                return

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(budget)
    if worker.is_alive():
        abandoned.set()
    _unregister_hooks(clients)
    if worker.is_alive():
        try:
            _LAST_RUN["km"].provisioner.process.kill()
        except Exception:
            pass
        pytest.fail(f"{path.name}: kernel did not finish within {budget} s", pytrace=False)
    if "error" in outcome:
        raise outcome["error"]
    return outcome["nb"]


def _execute_notebook(path, tmp_path, monkeypatch, kernel_argv=None):
    nbformat = pytest.importorskip("nbformat")
    pytest.importorskip("nbclient")
    nb = nbformat.read(path, as_version=4)
    if not os.environ.get("JNWB_EXPECTED_PACKAGE_ROOT"):
        monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(REPO_ROOT), os.environ.get("PYTHONPATH", "")]).rstrip(os.pathsep))
    ipc, ipc_dir = {}, None
    if os.name == "posix":
        ipc_dir = tempfile.mkdtemp(prefix="jnwb-kernel-")
        ipc = {"transport": "ipc", "ip": os.path.join(ipc_dir, "k")}
    try:
        return _run_bounded(path, nb, tmp_path, ipc, kernel_argv)
    finally:
        if ipc_dir:
            shutil.rmtree(ipc_dir, ignore_errors=True)


@pytest.fixture(scope="module")
def executed_notebooks(tmp_path_factory):
    pytest.importorskip("nbformat")
    pytest.importorskip("nbclient")
    cache = {}
    root = tmp_path_factory.mktemp("notebooks")
    for path in NOTEBOOKS:
        nb_dir = root / path.stem
        nb_dir.mkdir(parents=True, exist_ok=True)
        with pytest.MonkeyPatch.context() as mp:
            cache[path] = _execute_notebook(path, nb_dir, mp)
    return cache


@pytest.mark.parametrize("path", NOTEBOOKS, ids=lambda p: p.name)
def test_notebook_executes(path, executed_notebooks):
    assert executed_notebooks[path] is not None


def test_unit_quality_notebook_reaches_each_outcome(executed_notebooks):
    nb = executed_notebooks[NOTEBOOK_DIR / "unit_quality.ipynb"]
    text = "\n".join("".join(o.get("text", "")) for c in nb.cells if c.cell_type == "code" for o in c.outputs)
    assert "request the probe geometry: spatial_derivative_sharpness" in text
    assert "contaminated unit: nan" in text
    assert "snr of one spike: nan" in text
    assert "isi_cv of two spikes: nan" in text
    assert "Declined" in text


def test_run_that_outlives_the_bounds_fails_by_name_and_counts_every_cell(tmp_path, monkeypatch):
    nbformat = pytest.importorskip("nbformat")
    nbclient = pytest.importorskip("nbclient")
    module = sys.modules[__name__]
    monkeypatch.setattr(module, "KERNEL_START_TIMEOUT_S", 1)
    monkeypatch.setattr(module, "CELL_TIMEOUT_S", 1)
    monkeypatch.setattr(module, "KERNEL_SHUTDOWN_TIMEOUT_S", 1)
    monkeypatch.setattr(nbclient.NotebookClient, "execute", lambda self, **kw: time.sleep(60))
    nb = nbformat.v4.new_notebook(cells=[nbformat.v4.new_code_cell("import time; time.sleep(1000)") for _ in range(3)])
    path = tmp_path / "stalled.ipynb"
    nbformat.write(nb, path)
    with pytest.raises(pytest.fail.Exception, match="stalled.ipynb: kernel did not finish within 5 s"):
        _execute_notebook(path, tmp_path, monkeypatch)


def test_quickstart_figure_renders(tmp_path: Path):
    env = _example_env()
    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "figures" / "generate_figures.py"), "--quickstart", "--out-dir", str(tmp_path)],
        cwd=REPO_ROOT, env=env, capture_output=True, text=True,
    )
    assert res.returncode == 0, res.stdout + res.stderr
    for name in ("jnwb_quickstart.svg", "jnwb_quickstart.png", "jnwb_quickstart.dark.png"):
        written = tmp_path / name
        assert written.is_file() and written.stat().st_size > 0, f"no {name} was written"
