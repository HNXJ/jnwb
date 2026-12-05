"""The import profile must describe this release, and must not measure its own probe.

Two separate failures were shipped together.

The receipt went five releases stale -- ``artifacts/benchmarks/performance/import_profile.txt`` still
announced "jnwb 0.1.6 (111 public symbols)" while 0.2.4 exported 155 -- because nothing
gated it, unlike ``tests/test_vflip_calibration_receipt.py``.

The numbers in it were wrong anyway. The probe started ``tracemalloc`` before its timer,
so the import it timed was an import with allocation tracing switched on. Measured here
over seven interleaved fresh-process repetitions: 7724 ms traced against 2317 ms clean, a
3.33x over-report. Moving the ``tracemalloc.start()`` below the timed region is not a fix
-- it returns a 0.0 MB peak, because the allocations have already happened -- so the
memory measurement now runs in processes of its own.

The version gate covers the release; the symbol count is deliberately not gated, because
a public symbol is added far more often than a release is cut and regenerating the
receipt costs a cold import of about 40 s. A count can therefore be one release stale,
never five.
"""

import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

import pytest

import jnwb

ROOT = pathlib.Path(__file__).resolve().parents[1]

# `scripts/` is excluded from the wheel, and the leg that qualifies the built artifact runs this
# suite from outside the checkout, so nothing puts the repository on `sys.path` there. A
# module-scope `from scripts...` raises ModuleNotFoundError -- a collection *error*, which pytest
# reports as `Interrupted` and which can take unrelated modules down with it.
# `append`, never `insert(0, ...)`: inserting re-shadows the installed package for the whole
# session, which tests/test_the_suite_can_qualify_an_installed_copy.py forbids -- and this module
# imports `jnwb` above deliberately, so the installed copy must stay the one under test.
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))  # needed: the installed-wheel run clears pythonpath

from scripts.benchmark_import import (  # noqa: E402
    BREAKDOWN_PATH,
    MEMORY_PROBE,
    PROBE,
    PROFILE_PATH,
    render,
)


def _profile_text():
    return PROFILE_PATH.read_text(encoding="utf-8")


def test_receipt_and_generator_exist():
    assert (ROOT / "scripts" / "benchmark_import.py").is_file()
    assert PROFILE_PATH.is_file() and BREAKDOWN_PATH.is_file()


def test_the_profile_describes_this_release():
    m = re.search(r"^- jnwb (\S+) \((\d+) public symbols\)", _profile_text(), re.M)
    assert m is not None, "the profile no longer states the version it was generated from"
    assert m.group(1) == jnwb.__version__, (
        f"import_profile.txt was generated from jnwb {m.group(1)}, this is "
        f"{jnwb.__version__}; rerun `python scripts/benchmark_import.py --write`"
    )


def test_the_breakdown_describes_this_release():
    payload = json.loads(BREAKDOWN_PATH.read_text(encoding="utf-8"))
    assert payload["version"] == jnwb.__version__, (
        f"import_breakdown.json was generated from jnwb {payload['version']}, this is "
        f"{jnwb.__version__}; rerun `python scripts/benchmark_import.py --write`"
    )


def test_the_two_receipts_come_from_the_same_run():
    """The profile is rendered from the payload, so the round trip is available and is
    stronger than comparing a number out of each: the committed json must render to the
    committed profile. Whether `--profile` was passed is not recorded in the payload, so
    both renderings are accepted.
    """
    payload = json.loads(BREAKDOWN_PATH.read_text(encoding="utf-8"))
    assert _profile_text() in (render(payload), render(payload, profile=True)), (
        "import_profile.txt is not what import_breakdown.json renders to, so the two "
        "receipts are from different runs; rerun "
        "`python scripts/benchmark_import.py --write`"
    )


def test_the_timing_probe_does_not_instrument_the_import():
    assert "tracemalloc" not in PROBE, (
        "the timing probe traces allocations again; that inflates the import it is "
        "timing by about 3.3x"
    )
    for hook in ("setprofile", "settrace", "importtime"):
        assert hook not in PROBE, f"the timing probe enables {hook}"


def test_memory_is_measured_by_a_probe_that_does_not_time():
    assert "tracemalloc" in MEMORY_PROBE
    assert "perf_counter" not in MEMORY_PROBE, (
        "the memory probe times as well; its import is traced and therefore slow"
    )
    start = MEMORY_PROBE.index("tracemalloc.start()")
    assert start < MEMORY_PROBE.index("import jnwb"), (
        "tracing starts after the import, so the peak it reports is not the import's"
    )


def _time_import(source):
    """Run `source` in a fresh interpreter and return the ms it reports.

    The repo's real bytecode cache is used, so this is a warm import. `check=True`
    surfaces a probe that fails rather than letting it read as a fast one.
    """
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    out = subprocess.run(
        [sys.executable, "-c", source],
        capture_output=True, text=True, env=env,
        cwd=tempfile.gettempdir(), check=True,
    )
    return json.loads(out.stdout.strip().splitlines()[-1])["ms"]


REFERENCE = """
import json, time
t0 = time.perf_counter()
import jnwb
print(json.dumps({"ms": (time.perf_counter() - t0) * 1000.0}))
"""


def test_the_probe_agrees_with_an_independent_wall_clock():
    """The static guards above name the instrumentation they know about; this one
    needs no name, but only sees instrumentation that actually costs something.

    The two are complementary, and neither subsumes the other. A no-op
    `sys.setprofile` hook was killed by the static guard while passing this
    comparison, and anything not on the static list is only caught here.

    The margin is wide on both sides: healthy runs differed by at most 1.23x across
    seven repetitions on a contended machine, and the defect this replaces was 3.33x.

    One sample per side was not enough. Under `pytest -n auto` on 24 cores this failed
    once in 22 full-suite runs, and the run it failed was a mutation sweep, so the
    failure was recorded against `np.log` -> `np.log2` inside `granger_spectral` -- an
    expression no import executes, in a mutant two clean re-runs show the suite does not
    otherwise catch. A wall clock read once under contention is the only thing that
    moved. It passed six of six on an idle tree.

    Retrying is the repair rather than a wider threshold, because the defect is
    systematic: instrumentation that costs 3.33x costs it on every repetition, so three
    contended samples still fail while one unlucky sample no longer does. The threshold
    stays at 1.6 and the healthy path still pays for two imports.
    """
    attempts = 3
    ratios = []
    for _ in range(attempts):
        reference = _time_import(REFERENCE)
        shipped = _time_import(PROBE)
        assert reference > 0.0, "the uninstrumented reference import reported 0 ms"
        ratios.append(shipped / reference)
        if ratios[-1] < 1.6:
            break
    else:
        raise AssertionError(
            f"the shipped probe stayed above 1.6x an uninstrumented import across "
            f"{attempts} attempts (ratios {[round(r, 2) for r in ratios]}); something in "
            f"the probe is being measured too"
        )


# --- peak memory of the representative operations, recorded before each release -----------

def test_the_peak_memory_instrument_resolves_a_known_allocation():
    """The control operation allocates and touches 256 MiB and nothing else. What would pass
    while the instrument is wrong: a current-RSS reading (the block is freed before it is
    read, so it reports about 0), a unit slip of 1024, or a literal."""
    from scripts.measure_peak_memory import measure

    added = measure("control_256mib")["added_mib"]
    assert 230.0 <= added <= 290.0, f"256 MiB allocated, {added} MiB recorded"


def _assert_the_label_holds(row):
    added, added_is = row["added_mib"], row["added_is"]
    if added_is == "exact":
        assert 230.0 <= added <= 290.0, f"256 MiB allocated, {added} MiB recorded as exact"
    elif added_is == "upper bound":
        assert added >= 230.0, f"256 MiB allocated, {added} MiB recorded as an upper bound"
    else:
        assert added_is == "lower bound", row
        assert added <= 290.0, f"256 MiB allocated, {added} MiB recorded as a lower bound"


def test_a_control_under_an_earlier_higher_peak_is_never_mislabelled():
    """The child touches and frees 512 MiB before the 256 MiB control, so its peak is already
    above anything the control reaches. Before the repair the Linux legs recorded 0.0 MiB with
    nothing saying the number was a bound. Every platform must either resolve the control or
    say which side of it the number lies on."""
    from scripts.measure_peak_memory import measure

    row = measure("control_256mib", prepeak_mib=512)
    assert row["peak_mib"] >= 512.0, f"the earlier peak was not built: {row}"
    _assert_the_label_holds(row)


@pytest.mark.skipif(not sys.platform.startswith("linux"),
                    reason="only Linux can reset a process's peak resident size "
                           "(/proc/self/clear_refs); elsewhere the bound above is the claim")
def test_linux_resolves_the_control_under_an_earlier_peak_in_the_child_and_the_parent():
    """Two ways the peak is already high before the operation, both seen on CI: the child's
    own imports, and the spawning process, whose high-water mark ``ru_maxrss`` inherits across
    ``exec``. Both are forced here: the parent holds 512 MiB while the child touches 512 MiB
    and frees it. Dropping the reset, reading VmRSS for VmHWM, or scaling kB twice fails."""
    from scripts.measure_peak_memory import MIB, measure

    held = b"\x01" * (512 * MIB)
    row = measure("control_256mib", prepeak_mib=512)
    del held
    assert row["peak_mib"] >= 512.0, f"the earlier peak was not built: {row}"
    assert row["added_is"] == "exact", row
    _assert_the_label_holds(row)


def test_every_operation_in_the_fixed_set_runs():
    """The release gate runs the set late; an operation broken by an API change fails here."""
    import numpy as np

    from scripts.measure_peak_memory import OPERATIONS

    assert len(OPERATIONS) >= 5 and "control_256mib" in OPERATIONS
    for name, build in OPERATIONS.items():
        build(np.random.default_rng(0))()


def test_the_committed_peak_memory_record_measures_the_fixed_set():
    """A changed set with a record left from the old one would compare unlike operations."""
    from scripts.measure_peak_memory import OPERATIONS, RECORD_PATH

    record = json.loads(RECORD_PATH.read_text(encoding="utf-8"))
    assert list(record["operations"]) == list(OPERATIONS), (
        "peak_memory.json was taken with another operation set; rerun "
        "`python scripts/measure_peak_memory.py --write`")
    assert record["unit"] == "MiB"
    for name, row in record["operations"].items():
        assert row["peak_mib"] >= row["added_mib"] >= 0.0, (name, row)
        assert row["added_is"] in ("exact", "upper bound", "lower bound"), (name, row)


def test_the_release_gate_records_peak_memory_beside_the_suite_wall_time():
    source = (ROOT / "scripts" / "release_gate.py").read_text(encoding="utf-8")
    main = source[source.index("def main("):]
    step_1 = main.partition("=== STEP 1:")[2].partition("=== STEP 2:")[0]
    assert "Suite wall time" in step_1, "STEP 1 no longer records the suite wall time"
    # Without --write: STEP 0a has already required a clean tree, and a record written now
    # would be a change the closure receipt does not cover.
    call = re.search(r"run_cmd\(\[sys\.executable, str\(REPO_ROOT / \"scripts\" / "
                     r"\"measure_peak_memory\.py\"\)\]\)", step_1)
    assert call, "STEP 1 does not run scripts/measure_peak_memory.py"
    assert "--write" not in step_1, "STEP 1 writes the peak memory record into the tree"


def _peak_record(peak_mib):
    """A record of the fixed set, as build_record makes one, whose control peak is `peak_mib`."""
    row = {"peak_mib": peak_mib, "added_mib": 0.0, "added_is": "exact"}
    return {"jnwb_version": "0.2.12", "python": "3.14.3", "platform": "test", "unit": "MiB",
            "operations": {"control_256mib": row}}


def test_the_threshold_is_the_0_2_7_peak_plus_the_fixed_margin():
    """RP-7: the 0.2.7 record (commit 66766b2a) holds the largest peak of the fixed set, the
    control's 404.7 MiB, and the margin is a quarter of it."""
    from scripts.measure_peak_memory import PEAK_BASELINE_0_2_7_MIB, PEAK_MARGIN, PEAK_THRESHOLD_MIB

    assert PEAK_BASELINE_0_2_7_MIB == 404.7
    assert PEAK_MARGIN == 0.25
    assert PEAK_THRESHOLD_MIB == pytest.approx(505.875)


def test_a_peak_just_under_the_threshold_passes(monkeypatch, capsys):
    from scripts import measure_peak_memory

    assert 505.8 < 505.875 < 505.9, "fixture: the two cases must straddle the threshold"
    monkeypatch.setattr(measure_peak_memory, "build_record", lambda: _peak_record(505.8))
    assert measure_peak_memory.main([]) == 0, capsys.readouterr().out


def test_a_peak_just_over_the_threshold_fails_and_names_the_operation(monkeypatch, capsys):
    from scripts import measure_peak_memory

    assert 505.8 < 505.875 < 505.9, "fixture: the two cases must straddle the threshold"
    monkeypatch.setattr(measure_peak_memory, "build_record", lambda: _peak_record(505.9))
    assert measure_peak_memory.main([]) == 1, capsys.readouterr().out
    assert "FAIL: control_256mib peaked at 505.9 MiB" in capsys.readouterr().out


# --- f8: JNWB_EXPECTED_PACKAGE_ROOT names the copy timed; the profile probe runs on request ------

PLANTED_VERSION = "0.0.0+planted"


def _planted_site(tmp_path):
    site = tmp_path / "site"
    (site / "jnwb").mkdir(parents=True)
    (site / "jnwb" / "__init__.py").write_text(
        f"__version__ = {PLANTED_VERSION!r}\n__all__ = []\n", encoding="utf-8")
    return site


def test_the_expected_package_root_is_the_copy_timed(tmp_path, monkeypatch):
    from scripts import benchmark_import

    site = _planted_site(tmp_path)
    monkeypatch.setenv("JNWB_EXPECTED_PACKAGE_ROOT", str(site))
    monkeypatch.setenv("PYTHONPATH", str(site))
    with tempfile.TemporaryDirectory() as cache:
        result = benchmark_import._run(cache, PROBE)
    assert result["version"] == PLANTED_VERSION, result
    assert "file" not in result, "the import path must not reach the receipt"


def test_a_copy_outside_the_expected_root_is_refused(tmp_path, monkeypatch):
    from scripts import benchmark_import

    site = _planted_site(tmp_path)
    (tmp_path / "elsewhere").mkdir()
    monkeypatch.setenv("JNWB_EXPECTED_PACKAGE_ROOT", str(tmp_path / "elsewhere"))
    monkeypatch.setenv("PYTHONPATH", str(site))
    with tempfile.TemporaryDirectory() as cache, pytest.raises(SystemExit, match="refusing"):
        benchmark_import._run(cache, PROBE)


def test_the_profile_probe_runs_only_on_request(monkeypatch):
    from scripts import benchmark_import

    probes = []

    def fake_run(cache_dir, probe=PROBE):
        probes.append(probe)
        return {"ms": 1.0, "modules": 1, "version": "v", "symbols": 0, "torch_loaded": False,
                "peak_mb": 1.0}

    monkeypatch.setattr(benchmark_import, "_run", fake_run)
    plain = benchmark_import.measure(1)
    assert benchmark_import.PROFILE_PROBE not in probes and plain["breakdown"] is None, probes
    benchmark_import.measure(1, profile=True)
    assert probes.count(benchmark_import.PROFILE_PROBE) == 1
