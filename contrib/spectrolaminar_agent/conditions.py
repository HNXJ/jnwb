"""Condition-labelled, event-aligned epochs straight from an NWB (read-only, h5py).

Session packages keep only -1..500 ms around p1 with all trials pooled, so they cannot show
responses to later sequence slots or omissions. These helpers read the task's event table
(e.g. ``omission_glo_passive``), label every event with its trial's condition, and read only
the requested windows of MUAe / LFP from ``/acquisition/probe_<i>_<signal>``.

Conventions (match the website pipeline, Frontend/backend/pipeline.py):
- Sample index = nearest sample to the event time + the session's photodiode offset
  (``po_offset_for_session``: 25 samples for C31, 18 otherwise; 1 kHz so samples = ms).
- Channel n (1-based) = row n-1 of the series, which the NWB stores in physical shank order;
  this is the "native channel" numbering of the website and its L4 estimates.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import h5py
import numpy as np
import pandas as pd

EVENT_TABLES = ("omission_glo_passive", "passive_glo")
_SLOT_RE = re.compile(r"^p([1-9])(_omitted)?$")


def po_offset_samples(session_stem: str) -> int:
    """Photodiode offset the website applies (original2.po_offset_for_session)."""
    return 25 if "C31" in session_stem else 18


def _decode(arr: np.ndarray) -> np.ndarray:
    if arr.dtype.kind in ("S", "O"):
        return np.array([x.decode() if isinstance(x, bytes) else str(x) for x in arr])
    return arr


def event_table_name(f: h5py.File, table: str | None = None) -> str:
    names = list(f.get("intervals", {}).keys())
    if table:
        if table not in names:
            raise ValueError(f"No /intervals/{table}. Available: {names}")
        return table
    for t in EVENT_TABLES:
        if t in names:
            return t
    raise ValueError(f"No known event table ({', '.join(EVENT_TABLES)}). Available: {names}")


# task_condition_number -> sequence group, read off the re-converted (Drive) omission NWBs, whose
# condition_name column comes from jnwb_ext.session.condition_map_for_stem. Identical across all
# C31o and V198o sessions; V182o differs only in 36/38/40/42 (RRXR instead of RRRX). Used for older
# exports that lack condition_name / event_label (e.g. sub-V182o_ses-260629_ks2.nwb).
_CONDITION_MAP_DEFAULT = {
    1: "AAAB", 2: "AAAB", 3: "AXAB", 4: "AAXB", 5: "AAAX", 6: "BBBA", 7: "BBBA", 8: "BXBA", 9: "BBXA", 10: "BBBX",
    **{k: "RRRR" for k in range(11, 27)}, **{k: "RXRR" for k in range(27, 35)},
    **{k: "RRXR" for k in range(35, 43)}, **{k: "RRRX" for k in range(43, 51)},
}
for _k in (36, 38, 40, 42):
    _CONDITION_MAP_DEFAULT[_k] = "RRRX"
CONDITION_MAPS = {
    "default": _CONDITION_MAP_DEFAULT,  # C31o, V198o
    "V182o": {**_CONDITION_MAP_DEFAULT, 36: "RRXR", 38: "RRXR", 40: "RRXR", 42: "RRXR"},
}
# Omission-task event codes for the four sequence slots (task_event_2..5 = stimulus_number 2..5).
SLOT_CODES = {101: 1, 102: 2, 103: 3, 104: 4}


def _legacy_labels(df: pd.DataFrame, stem: str) -> pd.DataFrame:
    """Add trial_number / condition_name / event_label to an older export that only has codes,
    stimulus_number, task_condition_number and trial_num (its is_omission column duplicates
    oddball_status and is not an omission flag). The omitted slot is the X in condition_name."""
    subject = stem.split("_")[0].replace("sub-", "")
    cmap = CONDITION_MAPS.get(subject, CONDITION_MAPS["default"])
    df = df.copy()
    if "trial_number" not in df and "trial_num" in df:
        df["trial_number"] = df["trial_num"]
    df["condition_name"] = df["task_condition_number"].map(lambda v: cmap.get(int(v)) if pd.notna(v) else None)
    slot = df["codes"].map(SLOT_CODES)
    xpos = df["condition_name"].fillna("").str.find("X") + 1
    om = slot.notna() & (slot == xpos)
    lab = np.where(slot.notna(), "p" + slot.fillna(0).astype(int).astype(str), "")
    lab = np.where(om, np.char.add(lab.astype(str), "_omitted"), lab)
    other = {9: "trial_start", 100: "fixation", 50: "trial_end", 40: "reward", 14: "manual_reward"}
    df["event_label"] = [l if l else other.get(int(c), "") if pd.notna(c) else "" for l, c in zip(lab, df["codes"])]
    df["legacy_labels"] = f"derived ({'V182o' if subject == 'V182o' else 'default'} condition map)"
    return df


def load_events(path: str | Path, table: str | None = None) -> tuple[pd.DataFrame, str]:
    """All events of the task table as a DataFrame, with derived columns:
    slot (1-4 for p1..p4, presented or omitted), omitted (bool), sequence ("standard" when
    the trial's condition has no omission 'X', else "omission")."""
    with h5py.File(path, "r") as f:
        name = event_table_name(f, table)
        grp = f[f"intervals/{name}"]
        cols = {}
        for k, ds in grp.items():
            if isinstance(ds, h5py.Dataset) and ds.ndim == 1 and not k.endswith("_index"):
                cols[k] = _decode(ds[()])
    n = max(len(v) for v in cols.values())
    df = pd.DataFrame({k: v for k, v in cols.items() if len(v) == n})
    if "event_label" not in df and {"codes", "task_condition_number"} <= set(df.columns):
        df = _legacy_labels(df, Path(path).stem)
    label = df.get("event_label", pd.Series([""] * n)).astype(str)
    m = label.str.extract(_SLOT_RE)
    df["slot"] = pd.to_numeric(m[0], errors="coerce")
    df["omitted"] = m[1].notna()
    if "condition_name" in df:
        df["sequence"] = np.where(df["condition_name"].astype(str).str.contains("X"), "omission", "standard")
    return df, name


def select_events(df: pd.DataFrame, spec: dict[str, Any]) -> pd.DataFrame:
    """Filter events. Keys (all optional, ANDed):
    labels: event_label values, e.g. ["p2_omitted", "p3_omitted"]
    slots: [2, 3, 4]; omitted: true/false; sequence: "standard" | "omission"
    conditions: condition_name values, e.g. ["AAAB", "BBBA"]
    correct: true (default) / false / null for both
    orientation: [45] etc.; blocks: task_block_number values
    """
    out = df
    if spec.get("labels"):
        out = out[out["event_label"].isin(spec["labels"])]
    if spec.get("slots"):
        out = out[out["slot"].isin(spec["slots"])]
    if spec.get("omitted") is not None:
        out = out[out["omitted"] == bool(spec["omitted"])]
    if spec.get("sequence"):
        out = out[out["sequence"] == spec["sequence"]]
    if spec.get("conditions"):
        out = out[out["condition_name"].isin(spec["conditions"])]
    correct = spec.get("correct", True)
    if correct is not None and "correct" in out:
        out = out[out["correct"] == (1.0 if correct else 0.0)]
    if spec.get("orientation"):
        out = out[out["orientation"].isin(spec["orientation"])]
    if spec.get("blocks"):
        out = out[out["task_block_number"].isin(spec["blocks"])]
    return out


def preset_groups(name: str, df: pd.DataFrame) -> tuple[dict[str, Any], dict[str, Any]]:
    """Named contrasts.

    omission_vs_standard: omitted slots vs. the same slots presented in standard sequences.
        Stimulus absent vs. present, so it is dominated by the evoked response: a sanity check
        and a view of what is missing, not a prediction effect by itself.
    omission_predictable_vs_random: omitted slots in predictable sequences (A/B repeats, e.g.
        AXAB, AAXB, BBBX) vs. omitted slots in random sequences (RXRR, RRXR, RRRX). Both lack a
        stimulus, so a difference reflects the expectation that was violated.
    """
    slots = sorted(int(s) for s in df.loc[df["omitted"], "slot"].dropna().unique())
    if name == "omission_vs_standard":
        return ({"omitted": True, "slots": slots}, {"omitted": False, "sequence": "standard", "slots": slots})
    if name == "omission_predictable_vs_random":
        om = df.loc[df["omitted"], "condition_name"].astype(str).unique()
        rand = sorted(c for c in om if c.startswith("R"))
        pred = sorted(c for c in om if not c.startswith("R"))
        return ({"omitted": True, "conditions": pred}, {"omitted": True, "conditions": rand})
    raise ValueError(f"Unknown preset {name!r}. Known: omission_vs_standard, omission_predictable_vs_random")


@dataclass
class Epochs:
    data: np.ndarray  # (events, channels, samples) float32
    times_ms: np.ndarray  # (samples,)
    events: pd.DataFrame
    fs: float
    spacing_um: float | None
    rows: np.ndarray | None = None  # positions in the input `events` that were read


def _series(f: h5py.File, probe_index: int, signal: str):
    key = f"acquisition/probe_{probe_index}_{signal}"
    if key not in f:
        have = [k for k in f["acquisition"].keys() if k.startswith(f"probe_{probe_index}_")]
        raise ValueError(f"No /{key}. This probe has: {have}")
    grp = f[key]
    if "data" not in grp:
        # Older exports wrap the ElectricalSeries in a container: acquisition/probe_0_muae/probe_0_muae_data/data
        inner = [k for k, v in grp.items() if isinstance(v, h5py.Group) and "data" in v]
        if not inner:
            raise ValueError(f"No data under /{key}")
        grp = grp[inner[0]]
    ds = grp["data"]
    if "starting_time" in grp:
        fs = float(grp["starting_time"].attrs.get("rate", 1000.0))
        t0 = float(grp["starting_time"][()])
    else:
        ts = grp["timestamps"]
        fs = 1.0 / float(np.median(np.diff(ts[:1000])))
        t0 = float(ts[0])
    return ds, fs, t0


def probe_spacing_um(path: str | Path, probe_index: int) -> float | None:
    with h5py.File(path, "r") as f:
        e = f.get("general/extracellular_ephys/electrodes")
        if e is None or "rel_y" not in e:
            return None
        grp = _decode(e["group_name"][()])
        names = sorted(set(grp))
        if probe_index >= len(names):
            return None
        y = np.asarray(e["rel_y"][()], dtype=float)[grp == names[probe_index]]
        d = np.diff(np.sort(y))
        d = d[d > 0]
        return float(np.median(d)) if d.size else None


def probe_areas(path: str | Path) -> dict[str, list[str]]:
    with h5py.File(path, "r") as f:
        e = f.get("general/extracellular_ephys/electrodes")
        if e is None:
            return {}
        grp = _decode(e["group_name"][()])
        loc = _decode(e["location"][()]) if "location" in e else np.array(["?"] * len(grp))
    return {g: sorted(set(loc[grp == g])) for g in sorted(set(grp))}


def read_epochs(
    path: str | Path,
    events: pd.DataFrame,
    *,
    probe_index: int,
    signal: str = "muae",
    window_ms: tuple[float, float] = (-200.0, 600.0),
    po_samples: int | None = None,
) -> Epochs:
    """Read (events x channels x samples) windows around each event's start_time."""
    path = Path(path)
    po = po_offset_samples(path.stem) if po_samples is None else po_samples
    with h5py.File(path, "r") as f:
        ds, fs, t0 = _series(f, probe_index, signal)
        pre = int(round(-window_ms[0] * fs / 1000.0))
        post = int(round(window_ms[1] * fs / 1000.0))
        n_t, n_ch = ds.shape
        idx = np.rint((events["start_time"].to_numpy(float) - t0) * fs).astype(int) + po
        keep = (idx - pre >= 0) & (idx + post < n_t)
        idx = idx[keep]
        out = np.empty((len(idx), n_ch, pre + post + 1), dtype=np.float32)
        for i, k in enumerate(idx):
            out[i] = ds[k - pre : k + post + 1, :].T
    times = np.arange(-pre, post + 1) * 1000.0 / fs
    return Epochs(out, times, events[keep].reset_index(drop=True), fs, probe_spacing_um(path, probe_index),
                  rows=np.where(keep)[0])


def interpolate_channels(data: np.ndarray, bad_1based: list[int]) -> np.ndarray:
    """Linearly interpolate bad channels (1-based, axis 1) from the nearest good channels on
    each side, as the website does before PSD/CSD/vFLIP. End channels copy their neighbour."""
    n_ch = data.shape[1]
    bad = sorted({int(c) - 1 for c in bad_1based if 1 <= int(c) <= n_ch})
    if not bad:
        return data
    good = np.array([i for i in range(n_ch) if i not in set(bad)])
    out = data.copy()
    for b in bad:
        lo, hi = good[good < b], good[good > b]
        if lo.size and hi.size:
            a, c = lo[-1], hi[0]
            w = (b - a) / (c - a)
            out[:, b] = (1 - w) * data[:, a] + w * data[:, c]
        else:
            out[:, b] = data[:, (lo[-1] if lo.size else hi[0])]
    return out


def split_area(area: str, n_ch: int) -> list[tuple[str, int, int]]:
    """Areas along the probe: a dual-area label 'Y, Z' means channels 1-64 = Y, 65-128 = Z
    (per the NWB electrodes 'location' description). Returns [(name, first, last)]."""
    parts = [a.strip() for a in str(area).split(",") if a.strip()]
    if len(parts) == 2 and n_ch % 2 == 0:
        h = n_ch // 2
        return [(parts[0], 1, h), (parts[1], h + 1, n_ch)]
    return [(str(area).strip() or "?", 1, n_ch)]


def baseline(ep: Epochs, window_ms: tuple[float, float]) -> np.ndarray:
    m = (ep.times_ms >= window_ms[0]) & (ep.times_ms < window_ms[1])
    if not m.any():
        raise ValueError(f"Baseline window {window_ms} is outside the epoch {ep.times_ms[0]}..{ep.times_ms[-1]} ms")
    return ep.data - ep.data[:, :, m].mean(axis=2, keepdims=True)


def bin_time(x: np.ndarray, times: np.ndarray, bin_ms: float) -> tuple[np.ndarray, np.ndarray]:
    step = max(1, int(round(bin_ms / float(np.median(np.diff(times))))))
    n = x.shape[-1] // step
    xb = x[..., : n * step].reshape(*x.shape[:-1], n, step).mean(axis=-1)
    tb = times[: n * step].reshape(n, step).mean(axis=-1)
    return xb, tb


def pipeline_onset_events(df: pd.DataFrame) -> pd.DataFrame:
    """The events the website epochs on (original2.resolve_trial_onsets, omission tables):
    code 101, correct, stimulus_number 2 (= p1 onset of correct trials)."""
    m = (df["codes"] == 101) & (df["correct"] == 1) & (df["stimulus_number"] == 2)
    return df[m].reset_index(drop=True)


BANDS_HZ = {"alphabeta": (10.0, 19.0), "gamma": (75.0, 150.0)}  # TEBA report bands


def band_power_epochs(
    path: str | Path,
    events: pd.DataFrame,
    *,
    probe_index: int,
    bad_channels: list[int],
    window_ms: tuple[float, float] = (-200.0, 600.0),
    bin_ms: float = 25.0,
    pad_ms: float = 300.0,
    chunk: int = 300,
) -> tuple[dict[str, np.ndarray], np.ndarray, np.ndarray]:
    """Per-event LFP band power (Hilbert envelope squared of a 4th-order Butterworth band-pass,
    zero phase) in `bin_ms` bins over `window_ms`, for each band in BANDS_HZ. Epochs are read with
    `pad_ms` on each side so filter edges fall outside the kept window. Returns
    ({band: (events, channels, bins) float32}, bin centres in ms, rows read)."""
    from scipy.signal import butter, hilbert, sosfiltfilt

    win = (window_ms[0] - pad_ms, window_ms[1] + pad_ms)
    out: dict[str, list[np.ndarray]] = {b: [] for b in BANDS_HZ}
    rows_all: list[np.ndarray] = []
    times = None
    for s0 in range(0, len(events), chunk):
        ep = read_epochs(path, events.iloc[s0:s0 + chunk], probe_index=probe_index, signal="lfp", window_ms=win)
        rows_all.append(ep.rows + s0)
        data = interpolate_channels(ep.data, bad_channels).astype(np.float64)
        data -= data.mean(axis=2, keepdims=True)
        keep = (ep.times_ms >= window_ms[0]) & (ep.times_ms <= window_ms[1])
        for b, (lo, hi) in BANDS_HZ.items():
            sos = butter(4, [lo, min(hi, 0.45 * ep.fs)], btype="bandpass", fs=ep.fs, output="sos")
            env = np.abs(hilbert(sosfiltfilt(sos, data, axis=2), axis=2)) ** 2
            xb, tb = bin_time(env[:, :, keep], ep.times_ms[keep], bin_ms)
            out[b].append(xb.astype(np.float32))
            times = tb
    return {b: np.concatenate(v) for b, v in out.items()}, times, np.concatenate(rows_all)
