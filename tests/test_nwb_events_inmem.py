"""Interval-table resolution on an unwritten in-memory NWBFile matches the written file (17-165).

pynwb keeps `trials`, `epochs` and `invalid_times` on their own NWBFile attributes until a write;
`nwb.intervals` holds them only after a write and read back. Resolution must not depend on that.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pynwb
import pytest
from dateutil.tz import tzutc
from pynwb import NWBHDF5IO
from pynwb.epoch import TimeIntervals

from jnwb.nwb_events import (
    IntervalTableNotFoundError,
    event_onsets,
    events,
    resolve_interval_table,
)

TRIAL_ONSETS = (1.0, 2.0, 3.0)
CUSTOM_ONSETS = (10.0, 11.0)
EPOCH_ONSETS = (20.0, 30.0)


def _new_nwb() -> pynwb.NWBFile:
    return pynwb.NWBFile(
        session_description="in-memory interval test",
        identifier="INMEM_INTERVALS",
        session_start_time=datetime(2020, 1, 1, tzinfo=tzutc()),
    )


def _add_trials(nwb: pynwb.NWBFile) -> None:
    for onset in TRIAL_ONSETS:
        nwb.add_trial(start_time=onset, stop_time=onset + 0.5)


def _add_custom(nwb: pynwb.NWBFile) -> None:
    custom = TimeIntervals(name="custom", description="custom intervals")
    for onset in CUSTOM_ONSETS:
        custom.add_interval(start_time=onset, stop_time=onset + 0.5)
    nwb.add_time_intervals(custom)


def _add_epochs(nwb: pynwb.NWBFile) -> None:
    for onset in EPOCH_ONSETS:
        nwb.add_epoch(start_time=onset, stop_time=onset + 1.0)


def _add_invalid_times(nwb: pynwb.NWBFile) -> None:
    for onset in CUSTOM_ONSETS:
        nwb.add_invalid_time_interval(start_time=onset, stop_time=onset + 0.25)


CASES = [
    pytest.param(_add_trials, None, "trials", id="trials-only"),
    pytest.param(
        lambda nwb: (_add_trials(nwb), _add_custom(nwb)), None, "trials", id="trials-and-custom"
    ),
    pytest.param(_add_epochs, "epochs", "epochs", id="epochs"),
    pytest.param(_add_invalid_times, None, "invalid_times", id="invalid-times-only"),
]


def _write(nwb: pynwb.NWBFile, path: Path) -> Path:
    with NWBHDF5IO(str(path), "w") as io:
        io.write(nwb)
    return path


@pytest.mark.parametrize(("build", "table", "expected"), CASES)
def test_in_memory_resolution_matches_written_file(build, table, expected, tmp_path):
    mem_nwb = _new_nwb()
    build(mem_nwb)
    disk_path = _write(_build_fresh(build), tmp_path / "written.nwb")

    disk = events(disk_path, table=table, code_column=None)
    assert disk.table == expected  # positive control: the written file is unchanged
    assert disk.n_events > 0, "fixture must build rows"

    assert resolve_interval_table(mem_nwb, table) == expected
    mem = events(mem_nwb, table=table, code_column=None)
    assert mem.table == expected
    np.testing.assert_array_equal(mem.onsets, disk.onsets)
    np.testing.assert_array_equal(
        event_onsets(mem_nwb, table=table, code_column=None), disk.onsets
    )


def _build_fresh(build) -> pynwb.NWBFile:
    nwb = _new_nwb()
    build(nwb)
    return nwb


def test_in_memory_trials_are_not_hidden_behind_another_table():
    nwb = _new_nwb()
    _add_trials(nwb)
    _add_custom(nwb)
    assert resolve_interval_table(nwb) == "trials"


def test_empty_in_memory_file_still_raises_not_found():
    nwb = _new_nwb()
    with pytest.raises(IntervalTableNotFoundError, match="No interval tables"):
        resolve_interval_table(nwb)
    with pytest.raises(IntervalTableNotFoundError):
        resolve_interval_table(nwb, "epochs")


def test_in_memory_trials_only_has_no_epochs_table():
    nwb = _new_nwb()
    _add_trials(nwb)
    with pytest.raises(IntervalTableNotFoundError, match="'epochs' not found"):
        resolve_interval_table(nwb, "epochs")


INTERVALS_TRIALS_ONSETS = (50.0, 60.0)


def _trials_beside_an_intervals_entry_named_trials() -> pynwb.NWBFile:
    nwb = _new_nwb()
    nwb.add_trial(start_time=1.0, stop_time=1.5)
    table = TimeIntervals(name="trials", description="added with add_time_intervals")
    for onset in INTERVALS_TRIALS_ONSETS:
        table.add_interval(start_time=onset, stop_time=onset + 1.0)
    nwb.add_time_intervals(table)
    return nwb


def test_an_intervals_entry_named_trials_wins_as_on_disk(tmp_path):
    nwb = _trials_beside_an_intervals_entry_named_trials()
    assert nwb.trials is not nwb.intervals["trials"], "fixture must hold two distinct tables named trials"
    path = _write(_trials_beside_an_intervals_entry_named_trials(), tmp_path / "written.nwb")
    disk = event_onsets(path, code_column=None)
    np.testing.assert_array_equal(disk, INTERVALS_TRIALS_ONSETS)  # the on-disk precedence
    assert resolve_interval_table(path) == resolve_interval_table(nwb) == "trials"
    np.testing.assert_array_equal(event_onsets(nwb, code_column=None), disk)


def _trials_epochs_invalid_times() -> pynwb.NWBFile:
    nwb = _new_nwb()
    _add_trials(nwb)
    _add_epochs(nwb)
    _add_invalid_times(nwb)
    return nwb


def test_inspect_lists_the_interval_tables_events_resolves():
    from jnwb.nwb_inspect import inspect

    nwb = _trials_epochs_invalid_times()
    assert not nwb.intervals, "fixture must hold its tables outside nwb.intervals"
    listed = {entry["name"]: entry["n_rows"] for entry in inspect(nwb)["interval_tables"]}
    expected = {
        "trials": len(TRIAL_ONSETS),
        "epochs": len(EPOCH_ONSETS),
        "invalid_times": len(CUSTOM_ONSETS),
    }
    assert listed == expected
    for name, n_rows in listed.items():
        assert resolve_interval_table(nwb, name) == name
        assert events(nwb, table=name, code_column=None).n_events == n_rows


def test_inspect_and_events_agree_on_the_table_named_trials():
    from jnwb.nwb_inspect import inspect

    nwb = _trials_beside_an_intervals_entry_named_trials()
    listed = {entry["name"]: entry["n_rows"] for entry in inspect(nwb)["interval_tables"]}
    assert listed == {"trials": len(INTERVALS_TRIALS_ONSETS)}
    assert events(nwb, table="trials", code_column=None).n_events == listed["trials"]


def test_inspect_resolves_its_interval_tables_through_the_events_module(monkeypatch):
    import jnwb.nwb_events as nwb_events
    from jnwb.nwb_inspect import inspect

    nwb = _trials_epochs_invalid_times()
    original = nwb_events._interval_tables
    calls = []

    def spy(*args, **kwargs):
        calls.append(args)
        return original(*args, **kwargs)

    monkeypatch.setattr(nwb_events, "_interval_tables", spy)
    inspect(nwb)
    assert calls and calls[0][0] is nwb


def _processing_intervals() -> pynwb.NWBFile:
    nwb = _new_nwb()
    for mod_name, table_name, n_rows in (
        ("behavior", "stimulus", 3),
        ("ecephys", "bursts", 4),
        ("behavior", "reward", 2),
    ):
        if mod_name not in nwb.processing:
            nwb.create_processing_module(mod_name, "processing-module interval tables")
        table = TimeIntervals(name=table_name, description="processing-module intervals")
        for k in range(n_rows):
            table.add_interval(start_time=float(k), stop_time=float(k) + 0.5)
        nwb.processing[mod_name].add(table)
    # A non-TimeIntervals interface in a module is not an interval table.
    speed = pynwb.TimeSeries(name="speed", data=np.arange(5.0), unit="cm/s", rate=1.0)
    nwb.processing["behavior"].add(speed)
    return nwb


PROCESSING_LISTED = [
    ("behavior", "reward", 2),
    ("behavior", "stimulus", 3),
    ("ecephys", "bursts", 4),
]


def test_inspect_and_events_agree_on_a_processing_module_table():
    from jnwb.nwb_inspect import inspect

    nwb = _processing_intervals()
    listed = [entry for entry in inspect(nwb)["interval_tables"] if "module" in entry]
    assert [(e["module"], e["name"], e["n_rows"]) for e in listed] == PROCESSING_LISTED
    for entry in listed:
        path = f"processing/{entry['module']}/{entry['name']}"
        assert entry["path"] == f"/{path}"
        assert events(nwb, table=path, code_column=None).table == path
        assert events(nwb, table=path, code_column=None).n_events == entry["n_rows"]


def test_inspect_lists_processing_tables_through_the_events_helper(monkeypatch):
    import jnwb.nwb_events as nwb_events
    from jnwb.nwb_inspect import inspect

    nwb = _processing_intervals()
    original_names = nwb_events._processing_names
    original_table = nwb_events._processing_table
    name_calls = []
    table_calls = []

    def names_spy(*args, **kwargs):
        name_calls.append(args)
        return original_names(*args, **kwargs)

    def table_spy(*args, **kwargs):
        table_calls.append(args)
        return original_table(*args, **kwargs)

    monkeypatch.setattr(nwb_events, "_processing_names", names_spy)
    monkeypatch.setattr(nwb_events, "_processing_table", table_spy)
    listed = [entry for entry in inspect(nwb)["interval_tables"] if "module" in entry]
    assert table_calls and all(args[0] is nwb for args in table_calls)
    looked_up = [args[1] for args in table_calls]
    for entry in listed:
        assert f"processing/{entry['module']}/{entry['name']}" in looked_up
    assert name_calls and name_calls[0][0] is nwb
    assert [(e["module"], e["name"], e["n_rows"]) for e in listed] == PROCESSING_LISTED


def test_a_non_timeintervals_processing_interface_is_not_an_interval_table():
    from jnwb.nwb_inspect import inspect

    nwb = _processing_intervals()
    assert isinstance(nwb.processing["behavior"].data_interfaces["speed"], pynwb.TimeSeries)
    listed = [entry["path"] for entry in inspect(nwb)["interval_tables"] if "module" in entry]
    assert listed == [f"/processing/{m}/{n}" for m, n, _ in PROCESSING_LISTED]
    with pytest.raises(IntervalTableNotFoundError) as info:
        resolve_interval_table(nwb)
    message = str(info.value)
    for mod_name, name, _ in PROCESSING_LISTED:
        assert f"processing/{mod_name}/{name}" in message
    assert "speed" not in message
    with pytest.raises(IntervalTableNotFoundError):
        events(nwb, table="processing/behavior/speed", code_column=None)
