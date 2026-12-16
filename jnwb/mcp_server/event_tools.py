import math
from pathlib import Path
from typing import Optional, Dict, Any
from jnwb.mcp_server.server import mcp
from jnwb.nwb_events import (
    AmbiguousIntervalTableError,
    ColumnNotFoundError,
    IntervalTableNotFoundError,
    InvalidOnsetValueError,
    _interval_table_object,
    _table_path,
    events,
    resolve_interval_table,
)
from jnwb.nwb_io import nwb_read_io


def _table_from_event_group_path(event_group_path: str | None) -> str | None:
    if not event_group_path:
        return None
    clean = event_group_path.lstrip("/")
    parts = clean.split("/")
    if len(parts) >= 2 and parts[0] == "intervals":
        return parts[1]
    return clean


def _events_to_mcp_payload(et) -> Dict[str, Any]:
    rows = []
    stops = et.stop_times
    if stops is None:
        stops = [None] * len(et.onsets)
    for code, start, stop in zip(et.codes, et.onsets, stops):
        if isinstance(code, float):
            if not math.isfinite(code):
                code_out: Any = None
            elif code.is_integer():
                code_out = int(code)
            else:
                code_out = code
        else:
            code_out = code
        start_f = float(start)
        if not math.isfinite(start_f):
            raise InvalidOnsetValueError(f"Non-finite event start_time: {start!r}")
        stop_out = float(stop) if stop is not None and math.isfinite(float(stop)) else None
        rows.append(
            {
                "code": code_out,
                "start_time": start_f,
                "stop_time": stop_out,
            }
        )
    return {
        "event_group_path": et.path,
        "events": rows,
        "total_events": et.n_events,
        "time_unit": et.time_unit,
    }


@mcp.tool()
def get_event_codes_and_timings(
    file_path: str, event_group_path: Optional[str] = None, code_column: Optional[str] = None
) -> Dict[str, Any]:
    """
    Extract all event/trial codes and their corresponding sample timestamps from an NWB file using jnwb.

    Args:
        file_path: Path to the .nwb file.
        event_group_path: HDF5 path to the events/trials group, e.g. '/intervals/trials'.
            When omitted: '/intervals/trials', else the file's only interval table, else an
            AmbiguousPath error listing the tables.
        code_column: Column holding the codes, e.g. 'orientation'. Required: no column is
            guessed, and an omitted one is a ParseError listing the table's columns. A
            column named here that the table lacks is a ParseError.

    Returns:
        Structured JSON metadata and list of events or error dictionary.
    """
    path = Path(file_path)
    if not path.exists():
        return {
            "error": f"File not found: {file_path}",
            "error_type": "FileNotFound"
        }

    table_arg = _table_from_event_group_path(event_group_path)
    try:
        with nwb_read_io(str(path), load_namespaces=True) as io:
            nwb = io.read()
            table = resolve_interval_table(nwb, table_arg)
            if code_column is None:
                columns = list(_interval_table_object(nwb, table).colnames)
                return {
                    "error": f"No code column named for {_table_path(table)}; its columns are "
                             f"{columns}. Pass code_column=<name>.",
                    "error_type": "ParseError",
                }
            et = events(nwb, table=table, code_column=code_column)
        return _events_to_mcp_payload(et)
    except IntervalTableNotFoundError as exc:
        return {"error": str(exc), "error_type": "PathNotFound"}
    except AmbiguousIntervalTableError as exc:
        return {"error": str(exc), "error_type": "AmbiguousPath"}
    except (ColumnNotFoundError, InvalidOnsetValueError) as exc:
        return {"error": str(exc), "error_type": "ParseError"}
    except Exception as e:
        return {
            "error": f"Failed to extract events: {str(e)}",
            "error_type": "Unknown"
        }
