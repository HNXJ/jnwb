"""Tests for the jnwb MCP server tools.

The server exposes three tools and all of them ingest. A fourth, `add_tool`, wrote
caller-supplied Python into the installed package and was removed in 0.2.5; the tests that
exercised it went with it. What replaced them is a check that the documented tool table and
the live registry are the same set, which is the thing that was actually wrong.
"""
import importlib
import pathlib
import re
import sys
import tempfile
import unittest
from datetime import datetime, timezone

import numpy as np
import pynwb
import pytest

pytest.importorskip("mcp")
from jnwb.mcp_server import (  # noqa: E402
    get_event_codes_and_timings,
    inspect_nwb,
    prepare_signal_reference,
)

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))  # needed: the installed-wheel run clears pythonpath

#: The tool source every `add_tool` success path in this file registers.
DUMMY_TOOL_CODE = '''
def test_temp_dummy_tool(a: int) -> str:
    """A dummy test tool."""
    return f"val_{a}"
'''

#: Run by a fresh interpreter. It reads and resolves a file, then reports the jnwb modules it
#: loaded and which of them are `jnwb.testing` or `tests`. argv: the NWB file, the checkout root.
RUNTIME_PROBE = '''
import json
import sys

sys.path.insert(0, sys.argv[2])  # needed: child process has no pythonpath
from jnwb import acquisition_channel, read_nwb
from jnwb.mcp_server import prepare_signal_reference

path = sys.argv[1]
read_nwb(path)
acquisition_channel(path)
reference = prepare_signal_reference(path, "/acquisition/ElectricalSeries/data")
if "error" in reference:
    raise SystemExit(repr(reference))


def generator_or_test(name):
    return name == "jnwb.testing" or name.startswith("jnwb.testing.") or name == "tests" or name.startswith("tests.")


print(json.dumps({
    "loaded": sorted(name for name in sys.modules if name.startswith("jnwb.")),
    "offending": sorted(name for name in sys.modules if generator_or_test(name)),
}))
'''


class TestMCPServer(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.file_path = str(pathlib.Path(self.temp_dir.name) / "test_synthetic.nwb")

        nwbfile = pynwb.NWBFile(
            session_description="Synthetic session for MCP testing",
            identifier="SYNTH_MCP_001",
            session_start_time=datetime.now(timezone.utc)
        )
        device = nwbfile.create_device(name="probe0")
        eg = nwbfile.create_electrode_group(name="eg0", description="desc", location="V1", device=device)
        nwbfile.add_electrode(x=0.0, y=0.0, z=0.0, imp=0.0, location="V1", filtering="none", group=eg)
        region = nwbfile.create_electrode_table_region(region=[0], description="all electrodes")

        rng = np.random.default_rng(24)
        es = pynwb.ecephys.ElectricalSeries(
            name="ElectricalSeries",
            data=rng.standard_normal((100, 1)).astype(np.float32),
            electrodes=region,
            starting_time=0.0,
            rate=1000.0
        )
        nwbfile.add_acquisition(es)

        epochs = pynwb.epoch.TimeIntervals(name="stim_events", description="events")
        epochs.add_column(name="code", description="event code")
        epochs.add_row(start_time=1.0, stop_time=2.0, code="STIM_A")
        epochs.add_row(start_time=3.0, stop_time=4.0, code="STIM_B")
        nwbfile.add_time_intervals(epochs)

        with pynwb.NWBHDF5IO(self.file_path, "w") as io:
            io.write(nwbfile)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_inspect_nwb_success(self):
        res = inspect_nwb(self.file_path)
        self.assertNotIn("error", res)
        self.assertEqual(
            res["session"]["session_description"],
            "Synthetic session for MCP testing",
        )
        self.assertEqual(res["session"]["identifier"], "SYNTH_MCP_001")
        self.assertIn("session_start_time", res["session"])
        self.assertIn("interval_tables", res)
        self.assertIn("acquisitions", res)
        self.assertTrue(len(res["interval_tables"]) >= 1)
        self.assertTrue(len(res["acquisitions"]) >= 1)

    def test_inspect_nwb_file_not_found(self):
        res = inspect_nwb("non_existent_file.nwb")
        self.assertIn("error", res)
        self.assertEqual(res["error_type"], "FileNotFound")

    def test_get_event_codes_and_timings_autodiscover(self):
        res = get_event_codes_and_timings(self.file_path, code_column="code")
        self.assertNotIn("error", res)
        self.assertIn("event_group_path", res)
        self.assertIn("events", res)
        self.assertIn("total_events", res)
        self.assertIn("time_unit", res)

        self.assertTrue(len(res["events"]) > 0)
        first_event = res["events"][0]
        self.assertIn("code", first_event)
        self.assertIn("start_time", first_event)
        self.assertIn("stop_time", first_event)

    def test_get_event_codes_and_timings_explicit(self):
        res = get_event_codes_and_timings(self.file_path, event_group_path="/intervals/stim_events",
                                          code_column="code")
        self.assertNotIn("error", res)
        self.assertEqual(res["event_group_path"], "/intervals/stim_events")
        self.assertEqual(len(res["events"]), 2)

    def test_event_table_is_never_chosen_by_project_name(self):
        """With several tables and no 'trials', the caller must choose; jnwb never guesses."""
        path = str(pathlib.Path(self.temp_dir.name) / "two_tables.nwb")
        nwbfile = pynwb.NWBFile(session_description="two tables", identifier="TWO",
                                session_start_time=datetime.now(timezone.utc))
        for name in ("omission_glo_passive", "other_events"):
            t = pynwb.epoch.TimeIntervals(name=name, description="events")
            t.add_row(start_time=1.0, stop_time=2.0)
            nwbfile.add_time_intervals(t)
        with pynwb.NWBHDF5IO(path, "w") as io:
            io.write(nwbfile)

        res = get_event_codes_and_timings(path)
        self.assertEqual(res.get("error_type"), "AmbiguousPath")
        self.assertIn("other_events", res["error"])

    def test_missing_explicit_path_errors_instead_of_substituting(self):
        res = get_event_codes_and_timings(self.file_path, event_group_path="/intervals/absent")
        self.assertEqual(res.get("error_type"), "PathNotFound")

    def test_prepare_signal_reference_success(self):
        target_ds = "/acquisition/ElectricalSeries/data"
        res = prepare_signal_reference(self.file_path, target_ds)
        self.assertNotIn("error", res)
        self.assertEqual(res["dataset_path"], target_ds)
        self.assertIn("dtype", res)
        self.assertIn("shape", res)
        self.assertIn("chunk_shape", res)
        self.assertIn("compression", res)
        self.assertIn("estimated_size_mb", res)
        self.assertIn("access_hint", res)
        self.assertIsInstance(res["estimated_size_mb"], float)

    def _scaled_file(self):
        """Two int16 channels with every NWB scaling and timing field set away from its default."""
        path = str(pathlib.Path(self.temp_dir.name) / "scaled.nwb")
        nwbfile = pynwb.NWBFile(session_description="scaled", identifier="SCALED",
                                session_start_time=datetime.now(timezone.utc))
        device = nwbfile.create_device(name="probe0")
        eg = nwbfile.create_electrode_group(name="eg0", description="d", location="V1", device=device)
        for _ in range(2):
            nwbfile.add_electrode(x=0.0, y=0.0, z=0.0, imp=0.0, location="V1", filtering="none", group=eg)
        region = nwbfile.create_electrode_table_region(region=[0, 1], description="both")
        stored = np.random.default_rng(0).integers(-500, 500, size=(100, 2)).astype(np.int16)
        nwbfile.add_acquisition(pynwb.ecephys.ElectricalSeries(
            name="Scaled", data=stored, electrodes=region, conversion=2.5e-6, offset=0.125,
            channel_conversion=[1.0, 4.0], starting_time=3.0, rate=1000.0,
        ))
        with pynwb.NWBHDF5IO(path, "w") as io:
            io.write(nwbfile)
        return path, stored

    def test_the_reference_carries_what_turns_stored_values_into_physical_ones(self):
        import jnwb

        path, stored = self._scaled_file()
        res = prepare_signal_reference(path, "/acquisition/Scaled/data")
        self.assertNotIn("error", res)
        self.assertEqual(res["conversion"], 2.5e-6)
        self.assertEqual(res["offset"], 0.125)
        self.assertEqual(res["channel_conversion"], [1.0, 4.0])
        self.assertEqual((res["rate_hz"], res["starting_time"]), (1000.0, 3.0))
        self.assertEqual((res["layout"], res["layout_basis"]), ("time_by_channel", "electrode_count"))
        self.assertEqual(res["reader"], f"jnwb.acquisition_channel({path!r}, name='Scaled', channel=k)")
        for field in ("conversion", "channel_conversion", "offset", "starting_time"):
            self.assertIn(field, res["access_hint"])
        # The fields alone reproduce what the named reader returns, channel by channel.
        for k in range(2):
            by_fields = res["conversion"] * res["channel_conversion"][k] * stored[:, k] + res["offset"]
            with pytest.warns(UserWarning, match="starting_time"):
                by_reader, rate = jnwb.acquisition_channel(path, name="Scaled", channel=k)
            np.testing.assert_allclose(by_reader, by_fields, rtol=0, atol=1e-12)
            self.assertEqual(rate, res["rate_hz"])

    def test_the_reference_says_the_layout_is_unknown_instead_of_guessing_it(self):
        import h5py

        # No type and no electrode region: nothing in the file says which axis is channels.
        with h5py.File(self.file_path, "a") as f:
            group = f["acquisition"].create_group("untyped")
            group.create_dataset("data", data=np.zeros((10, 50), dtype=np.float32))
            group.create_dataset("starting_time", data=0.0).attrs["rate"] = 1000.0
        res = prepare_signal_reference(self.file_path, "/acquisition/untyped/data")
        self.assertNotIn("error", res)
        self.assertEqual((res["layout"], res["layout_basis"], res["reader"]), ("unknown", None, None))
        self.assertIn("layout is unknown", res["access_hint"])
        self.assertNotIn("channels, time", res["access_hint"])

    def test_the_reader_is_named_only_where_it_reads(self):
        """No reader for a series without a rate, or one the resolver cannot name; a reader
        wherever one is named returns the series."""
        import warnings

        import jnwb
        from pynwb.behavior import Position

        path = str(pathlib.Path(self.temp_dir.name) / "readers.nwb")
        nwbfile = pynwb.NWBFile(session_description="r", identifier="R",
                                session_start_time=datetime.now(timezone.utc))
        nwbfile.add_acquisition(pynwb.TimeSeries(
            name="stamped", data=np.arange(20.0), unit="m", timestamps=np.linspace(0, 1, 20)))
        mod = nwbfile.create_processing_module(name="behavior", description="b")
        position = Position(name="Position")
        position.create_spatial_series(name="xy", data=np.ones((50, 2)), reference_frame="r", rate=60.0)
        mod.add(position)
        mod.add(pynwb.TimeSeries(name="direct", data=np.arange(50.0), unit="a", rate=60.0))
        with pynwb.NWBHDF5IO(path, "w") as io:
            io.write(nwbfile)

        stamped = prepare_signal_reference(path, "/acquisition/stamped/data")
        self.assertEqual((stamped["rate_hz"], stamped["reader"]), (None, None))
        self.assertEqual(stamped["timestamps_path"], "/acquisition/stamped/timestamps")
        wrapped = prepare_signal_reference(path, "/processing/behavior/Position/xy/data")
        self.assertEqual(wrapped["rate_hz"], 60.0)
        self.assertEqual(wrapped["reader"],
                         f"jnwb.acquisition_channel({path!r}, name='behavior/Position/xy', channel=k)")
        values, rate = jnwb.acquisition_channel(path, name="behavior/Position/xy", channel=1)
        self.assertEqual((values.shape, rate), ((50,), 60.0))
        direct = prepare_signal_reference(path, "/processing/behavior/direct/data")
        self.assertEqual(direct["reader"],
                         f"jnwb.acquisition_channel({path!r}, name='behavior/direct', channel=k)")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            values, rate = jnwb.acquisition_channel(path, name="behavior/direct")
        np.testing.assert_array_equal(values, np.arange(50.0))
        self.assertEqual(rate, 60.0)

    def test_no_reader_for_a_series_the_reader_refuses(self):
        """A NaN rate and a channel_conversion of the wrong length each make
        `acquisition_channel` raise, so neither gets a reader; the rest of the reference stays."""
        import h5py

        import jnwb

        path, _ = self._scaled_file()
        with h5py.File(path, "a") as f:
            f["acquisition/Scaled/starting_time"].attrs["rate"] = float("nan")
        res = prepare_signal_reference(path, "/acquisition/Scaled/data")
        self.assertNotIn("error", res)
        self.assertTrue(np.isnan(res["rate_hz"]))
        self.assertIsNone(res["reader"])
        with self.assertRaises(jnwb.NWBInspectError):
            jnwb.acquisition_channel(path, name="Scaled", channel=0)

        with h5py.File(path, "a") as f:
            f["acquisition/Scaled/starting_time"].attrs["rate"] = 1000.0
            del f["acquisition/Scaled/channel_conversion"]
            f["acquisition/Scaled"].create_dataset("channel_conversion", data=[1.0, 2.0, 3.0])
        res = prepare_signal_reference(path, "/acquisition/Scaled/data")
        self.assertNotIn("error", res)
        self.assertEqual((res["rate_hz"], res["channel_conversion"]), (1000.0, [1.0, 2.0, 3.0]))
        self.assertIsNone(res["reader"])
        with self.assertRaisesRegex(ValueError, "channel_conversion"):
            jnwb.acquisition_channel(path, name="Scaled", channel=0)

    def test_the_reference_pins_the_axis_of_a_channel_by_time_series(self):
        """Stored channel-by-time: axis 0 is the electrode axis, so `channel=k` is row k."""
        import warnings

        import jnwb

        path = str(pathlib.Path(self.temp_dir.name) / "axis.nwb")
        stored = np.arange(100.0).reshape(2, 50)
        nwbfile = pynwb.NWBFile(session_description="a", identifier="A",
                                session_start_time=datetime.now(timezone.utc))
        device = nwbfile.create_device(name="d")
        eg = nwbfile.create_electrode_group(name="g", description="g", location="V1", device=device)
        for _ in range(2):
            nwbfile.add_electrode(x=0.0, y=0.0, z=0.0, imp=0.0, location="V1",
                                  filtering="none", group=eg)
        region = nwbfile.create_electrode_table_region(region=[0, 1], description="both")
        with warnings.catch_warnings():
            # pynwb warns that this data is oriented for the electrodes on axis 1; it is built so on purpose.
            warnings.simplefilter("ignore", UserWarning)
            nwbfile.add_acquisition(pynwb.ecephys.ElectricalSeries(
                name="cbt", data=stored, electrodes=region, rate=1000.0))
            with pynwb.NWBHDF5IO(path, "w") as io:
                io.write(nwbfile)
            res = prepare_signal_reference(path, "/acquisition/cbt/data")
            values, rate = jnwb.acquisition_channel(path, name="cbt", channel=1)

        self.assertNotIn("error", res)
        self.assertEqual((res["layout"], res["layout_basis"], res["n_channels"]),
                         ("channel_by_time", "electrode_count", 2))
        self.assertEqual(res["reader"], f"jnwb.acquisition_channel({path!r}, name='cbt', channel=k)")
        np.testing.assert_array_equal(values, stored[1])
        self.assertEqual(rate, 1000.0)

    def test_an_out_of_schema_channel_conversion_gets_no_reader_and_says_why(self):
        """The schema defines `channel_conversion` on ElectricalSeries only. A TimeSeries that
        carries one is read unscaled, so the reference names no reader and says why."""
        import h5py

        path = str(pathlib.Path(self.temp_dir.name) / "out_of_schema.nwb")
        nwbfile = pynwb.NWBFile(session_description="o", identifier="O",
                                session_start_time=datetime.now(timezone.utc))
        nwbfile.add_acquisition(pynwb.TimeSeries(name="ts_cc", data=np.arange(50.0), unit="V",
                                                 rate=1000.0))
        with pynwb.NWBHDF5IO(path, "w") as io:
            io.write(nwbfile)
        with h5py.File(path, "a") as f:
            f["acquisition/ts_cc"].create_dataset("channel_conversion", data=[2.0])

        res = prepare_signal_reference(path, "/acquisition/ts_cc/data")
        self.assertNotIn("error", res)
        self.assertEqual(res["channel_conversion"], [2.0])
        self.assertIsNone(res["reader"])
        self.assertIn("channel_conversion", res["access_hint"])
        self.assertIn("no reader is named", res["access_hint"])

    def test_a_rate_that_is_not_finite_and_positive_gets_no_reader_and_says_why(self):
        """`acquisition_channel` refuses a rate that is not finite and positive, naming the rate.
        The reference likewise names no reader at such a rate, and its access hint says why."""
        import h5py

        path = str(pathlib.Path(self.temp_dir.name) / "rates.nwb")
        nwbfile = pynwb.NWBFile(session_description="r", identifier="R",
                                session_start_time=datetime.now(timezone.utc))
        nwbfile.add_acquisition(pynwb.TimeSeries(name="ts_rate", data=np.arange(50.0), unit="V",
                                                 rate=1000.0))
        with pynwb.NWBHDF5IO(path, "w") as io:
            io.write(nwbfile)

        for rate in (float("inf"), 0.0, -1.0):
            with self.subTest(rate=rate), h5py.File(path, "a") as f:
                f["acquisition/ts_rate/starting_time"].attrs["rate"] = rate
            with self.subTest(rate=rate):
                res = prepare_signal_reference(path, "/acquisition/ts_rate/data")
                self.assertNotIn("error", res)
                self.assertIsNone(res["reader"])
                self.assertIn("finite positive rate", res["access_hint"])

    def test_the_substitution_sweep_lists_the_reference_handler(self):
        """`prepare_signal_reference` ends in an `except` that returns an error dict. The sweep must
        list that handler as a declared failure, and its live scan must still find it."""
        from tests import test_substitution_class_sweep as sweep

        key = ("mcp_server/nwb_tools.py", "prepare_signal_reference", "Exception", (), True, 1)
        self.assertIn(key, sweep.ACCEPTED_HANDLER_RECOVERY)
        live = sweep._live_findings(sweep.scan_recovering_handlers)
        self.assertIn(key, [f.key for f in live])

    def test_a_file_the_resolver_cannot_open_still_gets_its_reference(self):
        """HDF5 that is not NWB: pynwb refuses it, which means no reader, not an error."""
        import h5py

        path = str(pathlib.Path(self.temp_dir.name) / "plain.h5")
        with h5py.File(path, "w") as f:
            group = f.create_group("acquisition/X")
            group.create_dataset("data", data=np.arange(10.0))
            group.create_dataset("starting_time", data=0.0).attrs["rate"] = 100.0
        res = prepare_signal_reference(path, "/acquisition/X/data")
        self.assertNotIn("error", res)
        self.assertEqual((res["rate_hz"], res["starting_time"], res["layout"]), (100.0, 0.0, "time"))
        self.assertIsNone(res["reader"])

    def test_prepare_signal_reference_not_found(self):
        res = prepare_signal_reference(self.file_path, "/non/existent/path")
        self.assertIn("error", res)
        self.assertEqual(res["error_type"], "PathNotFound")

    def test_every_registered_tool_leaves_the_file_and_working_directory_unchanged(self):
        """`docs/agents.md` says the server writes nothing. A source scan for one writer's
        name cannot hold that: `open(..., "w")`, an h5py or pynwb write mode and a sidecar
        file all pass it. This runs every registered tool on its success path and compares
        the bytes on disk before and after, and the repository tree (paths, sizes and
        mtimes, `.git` and the ignored scratch directory `artifacts/_temp` excluded) before and
        after, so a write under the repository root is caught as well.
        """
        import asyncio
        import hashlib
        import os

        import jnwb.mcp_server as package

        calls = {
            "inspect_nwb": {"file_path": self.file_path},
            "get_event_codes_and_timings": {"file_path": self.file_path, "code_column": "code"},
            "prepare_signal_reference": {
                "file_path": self.file_path,
                "dataset_path": "/acquisition/ElectricalSeries/data",
            },
        }
        live = {tool.name for tool in asyncio.run(package.mcp.list_tools())}
        self.assertEqual(set(calls), live, "a registered tool has no call in this test")

        def snapshot(*roots):
            return {
                path: hashlib.sha256(path.read_bytes()).hexdigest()
                for root in roots
                for path in pathlib.Path(root).rglob("*")
                if path.is_file()
            }

        def tree(root):
            entries = {}
            for folder, dirs, files in os.walk(root):
                dirs[:] = [name for name in dirs if name not in {".git", "__pycache__"}
                           and pathlib.Path(folder, name) != pathlib.Path(root, "artifacts", "_temp")]
                for name in files:
                    path = pathlib.Path(folder, name)
                    stat = path.stat()
                    entries[path.relative_to(root).as_posix()] = (stat.st_size, stat.st_mtime_ns)
            return entries

        with tempfile.TemporaryDirectory() as cwd:
            before = snapshot(self.temp_dir.name, cwd)
            self.assertIn(pathlib.Path(self.file_path), before)
            repo_before = tree(ROOT)
            self.assertIn("tests/test_mcp_server.py", repo_before, "the repository snapshot examined no files")
            previous = os.getcwd()
            os.chdir(cwd)
            try:
                for name, kwargs in sorted(calls.items()):
                    result = getattr(package, name)(**kwargs)
                    self.assertNotIn("error", result, f"{name} did not reach its success path")
            finally:
                os.chdir(previous)
            after = snapshot(self.temp_dir.name, cwd)
            repo_after = tree(ROOT)
        self.assertEqual(before, after, "an MCP tool created or changed a file")
        self.assertEqual(repo_before, repo_after, "an MCP tool created, changed or removed a file under the repository root")

    def test_a_fresh_interpreter_that_reads_and_resolves_loads_no_generator_or_test_module(self):
        """The static scan in `tests/test_api_surface.py` reads import statements, so it cannot
        see `importlib.import_module("jnwb.testing")` or `__import__`. This runs the read, the
        acquisition-channel and the MCP reader paths in a fresh interpreter and lists what it
        loaded from `jnwb.testing` or `tests`.
        """
        import json
        import subprocess
        import sys

        probe = pathlib.Path(self.temp_dir.name) / "runtime_probe.py"
        probe.write_text(RUNTIME_PROBE, encoding="utf-8")
        run = subprocess.run(
            [sys.executable, str(probe), self.file_path, str(ROOT)],
            capture_output=True, text=True, timeout=180, cwd=self.temp_dir.name,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout.strip().splitlines()[-1])
        self.assertIn("jnwb.mcp_server", report["loaded"], "the probe loaded no MCP module")
        self.assertIn("jnwb.nwb_io", report["loaded"], "the probe did not read the file")
        self.assertEqual(report["offending"], [], "a fresh interpreter loaded a generator or test module")


class TestMCPServerEntrypoint(unittest.TestCase):
    def test_server_module_exposes_fastmcp_instance(self):
        from jnwb.mcp_server import server
        from mcp.server.fastmcp import FastMCP

        self.assertIsInstance(server.mcp, FastMCP)
        self.assertEqual(server.mcp.name, "jnwb-mcp-server")

    def test_the_documented_launch_command_actually_launches(self):
        """`docs/agents.md` tells the reader to run
        `python -m jnwb.mcp_server`. That failed with "'jnwb.mcp_server' is a package and
        cannot be directly executed", including against the published wheel with the `mcp`
        extra installed, because the package had no `__main__` submodule -- the
        `if __name__ == "__main__": mcp.run()` guard sat in `__init__.py`, where it can
        never be true. The class above passed throughout: it checked that a FastMCP object
        exists, not that the server starts.
        """
        import subprocess
        import sys

        result = subprocess.run(
            [sys.executable, "-m", "jnwb.mcp_server"],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120,
        )
        self.assertNotIn("cannot be directly executed", result.stderr)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])

    def test_the_entry_point_is_a_module_not_an_unreachable_guard(self):
        import importlib.util

        self.assertIsNotNone(importlib.util.find_spec("jnwb.mcp_server.__main__"))
        init = (
            pathlib.Path(__file__).resolve().parents[1]
            / "jnwb" / "mcp_server" / "__init__.py"
        ).read_text(encoding="utf-8")
        self.assertNotIn("mcp.run()", init)


class TestTheDocumentedSurfaceIsTheLiveSurface(unittest.TestCase):
    """Three sources gave three different tool counts, and none of them asked the server.

    `docs/agents.md` said three, `mcp.list_tools()` returned four, and
    `jnwb.mcp_server.__all__` had five entries. A count written down is a claim about code
    that drifts silently; these read the registry.
    """

    def _live_tool_names(self):
        import asyncio

        from jnwb.mcp_server import mcp

        return {tool.name for tool in asyncio.run(mcp.list_tools())}

    def _documented_tool_names(self):
        page = (ROOT / "docs" / "agents.md").read_text(encoding="utf-8")
        section = page.partition("## The MCP server")[2]
        self.assertTrue(section.strip(), "docs/agents.md has no MCP server section")
        # The tool table only: the page carries a skills table further down whose first
        # column is shaped the same way.
        table = section.partition("| Tool | Signature | Returns |")[2]
        table = table.partition("\n\n")[0]
        names = set(re.findall(r"^\| `(\w+)` \|", table, re.M))
        self.assertTrue(names, "the MCP tool table has no rows; this test checks nothing")
        return names

    def test_the_documented_table_lists_exactly_the_registered_tools(self):
        documented = self._documented_tool_names()
        live = self._live_tool_names()
        self.assertEqual(
            documented, live,
            f"documented {sorted(documented)} but the server registers {sorted(live)}",
        )

    def test_the_data_skill_names_every_registered_tool(self):
        """`jnwb-nwb-data` named two of the three tools after `prepare_signal_reference` landed."""
        base = ROOT / "skills" / "jnwb-nwb-data"
        parts = [(base / "SKILL.md").read_text(encoding="utf-8")]
        refdir = base / "references"
        if refdir.is_dir():
            parts += [p.read_text(encoding="utf-8") for p in sorted(refdir.glob("*.md"))]
        skill = "\n".join(parts)
        unnamed = sorted(name for name in self._live_tool_names() if f"`{name}`" not in skill)
        self.assertEqual(unnamed, [], f"jnwb-nwb-data never names the MCP tools {unnamed}")

    def test_the_prose_count_matches_the_number_of_tools(self):
        page = (ROOT / "docs" / "agents.md").read_text(encoding="utf-8")
        words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
        stated = {
            words[m.lower()]
            for m in re.findall(r"\b(One|Two|Three|Four|Five|Six|two|three|four|five|six)\b"
                                r"(?= tools)", page)
        }
        self.assertTrue(stated, "no page prose states a tool count; this test checks nothing")
        self.assertEqual(
            stated, {len(self._live_tool_names())},
            f"the page says {sorted(stated)} tools; the server registers "
            f"{len(self._live_tool_names())}",
        )

    def test_the_package_exports_exactly_the_registered_tools_and_the_server(self):
        import jnwb.mcp_server as package

        exported = set(package.__all__)
        self.assertIn("mcp", exported, "the server object is not exported")
        self.assertEqual(
            exported - {"mcp"}, self._live_tool_names(),
            f"__all__ carries {sorted(exported - {'mcp'})} against a registry of "
            f"{sorted(self._live_tool_names())}",
        )

    def test_no_tool_writes_executable_code_into_the_package(self):
        """`add_tool` appended caller-supplied Python to a module inside the install.

        The gate was one environment variable, the validation was `ast.parse` plus "has a
        function in it", and nothing imported the file it wrote, so the tool it registered
        never loaded at any restart. Its absence is the contract now.
        """
        package_dir = pathlib.Path(
            importlib.import_module("jnwb.mcp_server").__file__
        ).parent
        for module in sorted(package_dir.glob("*.py")):
            source = module.read_text(encoding="utf-8")
            self.assertNotIn(
                "write_text", source,
                f"{module.name} writes into the installed package directory",
            )
        self.assertFalse(
            (package_dir / "custom_tools.py").exists(),
            "custom_tools.py is back; it is a write target inside the install",
        )



class TestTheCodeColumnIsNamedByTheCaller:
    """The tool took the first of six names, else any column containing 'code', as the codes:
    a table with a 'type' column and an 'orientation' code returned the types as codes."""

    def _file(self, tmp_path):
        path = str(tmp_path / "typed.nwb")
        nwbfile = pynwb.NWBFile(session_description="typed", identifier="TYPED",
                                session_start_time=datetime.now(timezone.utc))
        trials = pynwb.epoch.TimeIntervals(name="trials", description="trials")
        trials.add_column(name="type", description="trial type")
        trials.add_column(name="orientation", description="grating orientation")
        trials.add_row(start_time=1.0, stop_time=2.0, type="go", orientation=45.0)
        trials.add_row(start_time=3.0, stop_time=4.0, type="nogo", orientation=90.0)
        nwbfile.add_time_intervals(trials)
        with pynwb.NWBHDF5IO(path, "w") as io:
            io.write(nwbfile)
        return path

    def test_an_omitted_code_column_is_refused_and_lists_the_columns(self, tmp_path):
        res = get_event_codes_and_timings(self._file(tmp_path))
        assert res.get("error_type") == "ParseError", res
        assert "'type'" in res["error"] and "'orientation'" in res["error"], res["error"]
        assert "code_column=" in res["error"], res["error"]

    def test_a_named_code_column_is_read(self, tmp_path):
        res = get_event_codes_and_timings(self._file(tmp_path), code_column="orientation")
        assert "error" not in res, res
        assert [r["code"] for r in res["events"]] == [45, 90]


def test_importing_the_server_without_mcp_names_the_extra(monkeypatch):
    """Without the `mcp` package the import failed with a bare ModuleNotFoundError for 'mcp',
    which does not say that `pip install jnwb[mcp]` provides it."""
    for name in [m for m in sys.modules if m == "jnwb.mcp_server" or m.startswith("jnwb.mcp_server.")]:
        monkeypatch.delitem(sys.modules, name)
    for name in [m for m in sys.modules if m == "mcp" or m.startswith("mcp.")]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, "mcp", None)
    with pytest.raises(ImportError, match=re.escape("jnwb[mcp]")):
        importlib.import_module("jnwb.mcp_server.server")


class TestProcessingTablesAndJsonSafetyV032:
    """Red-first checks for 32-05: /processing/ event tables and strict RFC 8259 JSON output."""

    def _processing_only_file(self, tmp_path):
        path = str(tmp_path / "proc_only.nwb")
        nwbfile = pynwb.NWBFile(
            session_description="proc", identifier="PROC",
            session_start_time=datetime.now(timezone.utc),
        )
        mod = nwbfile.create_processing_module(name="behavior", description="b")
        tbl = pynwb.epoch.TimeIntervals(name="events", description="events")
        tbl.add_column(name="code", description="code")
        tbl.add_row(start_time=1.0, stop_time=1.5, code=7.0)
        tbl.add_row(start_time=2.0, stop_time=2.5, code=float("nan"))
        mod.add(tbl)
        with pynwb.NWBHDF5IO(path, "w") as io:
            io.write(nwbfile)
        return path

    def test_processing_table_reads_and_emits_strict_json(self, tmp_path):
        import json

        path = self._processing_only_file(tmp_path)
        res = get_event_codes_and_timings(
            path, event_group_path="/processing/behavior/events", code_column="code"
        )
        assert "error" not in res, res
        assert res["total_events"] == 2
        assert res["events"][0]["code"] == 7
        assert res["events"][1]["code"] is None
        # Must serialize cleanly with allow_nan=False (RFC 8259)
        json.dumps(res, allow_nan=False)

    def test_processing_table_missing_code_column_lists_columns(self, tmp_path):
        path = self._processing_only_file(tmp_path)
        res = get_event_codes_and_timings(path, event_group_path="/processing/behavior/events")
        assert res.get("error_type") == "ParseError"
        assert "code" in res["error"]



if __name__ == "__main__":
    unittest.main()
