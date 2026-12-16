"""Compare the vFLIP2 crossover with the earliest evoked CSD sink and MUAe onset on laminar probes.

    python scripts/vflip2_physiology_receipt.py --nwb-dir DIR --primary-location S [...]
        --multi-location S [...] --frontal-location S [...] [--out PATH] [--write]

Reads every top-level *.nwb file in DIR in sorted order, read-only. Each electrode group is a probe;
its LFP and MUAe are the acquisition ElectricalSeries whose names end in --lfp-suffix and
--muae-suffix and whose electrodes region selects exactly that group's rows. Flash onsets (rows of
--event-table with code --event-code) are moved to the first photodiode change within
--photodiode-max-ms after them. Per probe, on epochs of round(fs) samples from -0.2 s:

- x_v: jnwb.vflip2_from_lfp crossover_channel times the contact pitch, accepted probes only;
- x_c: jnwb.evoked_csd_sink earliest_position_um on the mean LFP epoch cut at 150 ms;
- x_m: the contact with the earliest evoked MUAe onset times the pitch.

Contacts are indexed in ascending electrode z. The statistics are the medians of |x_v - x_c|,
|x_v - x_m| and |x_c - x_m| over the probes of the primary locations, each with a session bootstrap,
and for the first two a within-pitch permutation null, Holm over the two, and a verdict.

Every electrode group's location must be named in exactly one of the three location lists; an
unknown location is a refusal. Without --write the receipt JSON goes to stdout. With --write it goes
to --out, and the script refuses unless the tree is clean apart from that file. Exit 0 when a
receipt was produced, 2 on a refusal or a dirty tree.
"""

from __future__ import annotations

import os

for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import pathlib  # noqa: E402
import platform  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from typing import Dict, List, Optional, Sequence  # noqa: E402

import h5py  # noqa: E402
import numpy as np  # noqa: E402
import pynwb  # noqa: E402
import scipy  # noqa: E402
from scipy.ndimage import gaussian_filter1d  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
# Under JNWB_EXPECTED_PACKAGE_ROOT the checkout goes last, so the copy it names wins.
if os.environ.get("JNWB_EXPECTED_PACKAGE_ROOT"):
    if str(ROOT) not in sys.path:
        sys.path.append(str(ROOT))
elif str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import jnwb  # noqa: E402
from jnwb.nwb_inspect import _to_physical  # noqa: E402
from scripts import calibrate_xflip as _xflip_receipt  # noqa: E402
from scripts.vflip2_recovery import dependency_sha256, sha256_of  # noqa: E402

DEFAULT_OUT = ROOT / "artifacts" / "benchmarks" / "realdata" / "vflip2_physiology_receipt.json"
SEED = 20261203
WIN_S = (-0.2, 0.8)
CSD_CUT_MS = 150.0
MUAE_SMOOTH_UM = 50.0
ONSET_Z = 3.0
ONSET_MIN_MS = 5.0
ONSET_WINDOW_MS = (25.0, 150.0)
MIN_EPOCHS = 50
PITCH_TOL_MM = 1e-6
PITCH_MAX_UM = 200.0
AGREE_UM = 200.0
MIN_PROBES = 10
MIN_SESSIONS = 6
N_BOOT = 10_000
N_PERM = 10_000
HOLM_ALPHA = 0.05
REFERENCES = ("csd", "muae")
QUESTION = ("On real laminar probes, does the crossover vFLIP2 reports sit at layer 4 as the "
            "earliest evoked CSD sink and the earliest evoked MUAe onset locate it?")
ESTIMAND = ("D_c = median |x_v - x_c|, D_m = median |x_v - x_m| and D_cm = median |x_c - x_m| in um, "
            "each over the primary-location probes where both of its positions are defined; "
            "positions are contact index (ascending electrode z) times the contact pitch.")


class Refusal(Exception):
    """An input the receipt cannot be computed from; the run stops with exit 2."""


def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True,
                          check=True).stdout


def _num(x) -> Optional[float]:
    """A float for JSON: None for NaN, infinity or None."""
    if x is None:
        return None
    x = float(x)
    return x if math.isfinite(x) else None


# ---------------------------------------------------------------- per-probe positions


def muae_onset(mean_epoch: np.ndarray, times_ms: np.ndarray, pitch_um: float) -> Dict[str, Optional[float]]:
    """Earliest evoked MUAe onset along the shaft.

    The baseline (t < 0) mean is subtracted per contact, the profile is smoothed along the shaft
    with a Gaussian of SD MUAE_SMOOTH_UM / pitch_um contacts, and each contact is z-scored against
    the SD of its own smoothed baseline; a contact whose baseline SD is 0 is dropped. A contact's
    onset is the first time in ONSET_WINDOW_MS at which z stays at or above ONSET_Z for
    ONSET_MIN_MS, the whole run inside the window. The earliest onset wins, ties to the larger peak
    z in the window. Returns contact, onset_ms and position_um, None when no contact has an onset.
    """
    t = np.asarray(times_ms, dtype=float)
    base = t < 0
    x = mean_epoch - mean_epoch[:, base].mean(axis=1, keepdims=True)
    xs = gaussian_filter1d(x, MUAE_SMOOTH_UM / pitch_um, axis=0)
    sd = xs[:, base].std(axis=1)
    keep = sd > 0
    win = (t >= ONSET_WINDOW_MS[0]) & (t <= ONSET_WINDOW_MS[1])
    need = max(1, int(round(ONSET_MIN_MS / float(np.median(np.diff(t))))))
    onset = np.full(x.shape[0], np.inf)
    peak = np.full(x.shape[0], -np.inf)
    for i in np.flatnonzero(keep):
        z = xs[i] / sd[i]
        peak[i] = z[win].max()
        hit = np.flatnonzero(np.convolve(((z >= ONSET_Z) & win).astype(int), np.ones(need, dtype=int),
                                         "valid") == need)
        if len(hit):
            onset[i] = t[hit[0]]
    out = {"contact": None, "onset_ms": None, "position_um": None}
    if np.isfinite(onset).any():
        first = np.flatnonzero(onset == onset.min())
        j = int(first[np.argmax(peak[first])])
        out.update(contact=j, onset_ms=float(onset[j]), position_um=j * float(pitch_um))
    return out


def probe_positions(lfp_epochs: np.ndarray, muae_epochs: np.ndarray, times_ms: np.ndarray, fs: float,
                    pitch_um: float) -> dict:
    """x_v, x_c and x_m of one probe, with the vFLIP2 fit and the sensitivity run.

    lfp_epochs and muae_epochs are (n_contacts, round(fs), n_epochs), contacts in ascending z.
    """
    v = jnwb.vflip2_from_lfp(lfp_epochs, fs, contact_spacing_um=pitch_um)
    sub = jnwb.vflip2_from_lfp(lfp_epochs - lfp_epochs.mean(axis=2, keepdims=True), fs,
                               contact_spacing_um=pitch_um)
    t = np.asarray(times_ms, dtype=float)
    cut = t <= CSD_CUT_MS
    csd = jnwb.evoked_csd_sink(
        lfp_epochs.mean(axis=2)[:, cut], t[cut], pitch_um=pitch_um,
        edge_policy="repeat", baseline_mode="pooled", onset_earliest_ms=25.0,
    )
    mua = muae_onset(muae_epochs.mean(axis=2), t, pitch_um)

    def x_of(fit):
        return fit.crossover_channel * pitch_um if fit.accepted and fit.crossover_channel is not None else None

    x_v, x_v_sub = x_of(v), x_of(sub)
    return {
        "accepted": bool(v.accepted), "omega": _num(v.omega), "goodness": _num(v.goodness),
        "orientation": v.orientation, "crossover_channel": v.crossover_channel,
        "x_v_um": x_v,
        "sensitivity": {"accepted": bool(sub.accepted), "omega": _num(sub.omega), "x_v_um": x_v_sub,
                        "abs_shift_um": None if x_v is None or x_v_sub is None else abs(x_v - x_v_sub)},
        "x_c_um": _num(csd["earliest_position_um"]),
        "csd": {"earliest_contact": _num(csd["earliest_contact"]),
                "earliest_onset_ms": _num(csd["earliest_onset_ms"]),
                "strongest_position_um": _num(csd["strongest_position_um"]),
                "strongest_z": _num(csd["strongest_z"])},
        "x_m_um": mua["position_um"],
        "muae": {"contact": mua["contact"], "onset_ms": mua["onset_ms"]},
    }


# ---------------------------------------------------------------- reading


def _series_for_group(nwb, rows: set, suffix: str, group: str):
    """The one acquisition ElectricalSeries named *suffix whose region is exactly this group's rows."""
    group_of = nwb.electrodes["group_name"].data[:]
    found = []
    for name, obj in nwb.acquisition.items():
        if not name.endswith(suffix) or not hasattr(obj, "electrodes") or obj.electrodes is None:
            continue
        region = np.asarray(obj.electrodes.data[:], dtype=int)
        groups = {str(g) for g in np.asarray(group_of)[region]}
        if len(groups) > 1:
            raise Refusal(f"series {name} selects rows of groups {sorted(groups)}")
        if len(region) == len(rows) and set(region.tolist()) == rows:
            found.append((name, obj, region))
    if len(found) != 1:
        raise Refusal(f"group {group}: {len(found)} series named *{suffix} select exactly its rows")
    return found[0]


def _photodiode_onsets(nwb, flash: np.ndarray, table: str, max_s: float):
    """Each flash onset moved to the first photodiode change in [0, max_s] after it, or dropped."""
    try:
        pd = np.sort(jnwb.event_onsets(nwb, table=table, codes=None))
    except jnwb.IntervalTableNotFoundError:
        return np.array([]), np.array([]), int(len(flash))
    moved, lags = [], []
    for t in flash:
        i = int(np.searchsorted(pd, t, side="left"))
        if i < len(pd) and pd[i] - t <= max_s:
            moved.append(pd[i])
            lags.append(pd[i] - t)
    return np.asarray(moved), np.asarray(lags), int(len(flash) - len(moved))


def read_epochs(series, region_order: np.ndarray, onsets: np.ndarray, fs: float):
    """Epochs (n_contacts, n_window, n_epochs) of one series, in volts, and their read receipt.

    Each onset's centre sample is the one jnwb.epoch_continuous computes on the whole series,
    round((t - starting_time) * fs); the epoch is cut by jnwb.epoch_continuous from a slice two
    samples wider than its window on each side, with the centre given in samples of the slice, so
    only the windows are read from disk. An epoch whose window leaves the recording is dropped.
    Stored values are scaled by conversion, channel_conversion and offset, as jnwb's NWB readers do.
    The receipt lists the indices of the onsets kept, the scaling and the sha256 of the scaled epochs.
    """
    data = series.data
    if data.ndim != 2 or data.shape[1] != len(region_order):
        raise Refusal(f"series {series.name}: data shape {data.shape} does not match its region")
    s0 = 0.0 if series.starting_time is None else float(series.starting_time)
    if not math.isfinite(s0):
        raise Refusal(f"series {series.name}: starting_time {series.starting_time!r} is not finite")
    n = data.shape[0]
    lo_off, hi_off = int(math.floor(WIN_S[0] * fs)) - 2, int(math.ceil(WIN_S[1] * fs)) + 2
    centres = np.round((np.asarray(onsets, dtype=float) - s0) * fs).astype(np.int64)
    epochs, kept, t_axis = [], [], None
    for k, c in enumerate(centres):
        lo, hi = max(0, int(c) + lo_off), min(n, int(c) + hi_off)
        if hi <= lo:
            continue
        block = np.asarray(data[lo:hi], dtype=np.float64)[:, region_order]
        ep, t_axis_k = jnwb.epoch_continuous(block, [int(c) - lo], win_s=WIN_S, fs=fs,
                                             onset_unit="samples", boundary_policy="drop")
        t_axis = t_axis_k
        if len(ep):
            epochs.append(ep[0])
            kept.append(k)
    arr = (np.transpose(np.stack(epochs, axis=0), (2, 1, 0)) if epochs
           else np.empty((len(region_order), 0, 0)))
    for i, ch in enumerate(region_order):
        arr[i] = _to_physical(series, arr[i], int(ch), len(region_order), series.name)
    cc = getattr(series, "channel_conversion", None)
    meta = {"series": series.name, "dataset_shape": list(data.shape), "dtype": str(data.dtype),
            "starting_time": s0, "conversion": _num(getattr(series, "conversion", None)),
            "channel_conversion": None if cc is None else [_num(x) for x in np.asarray(cc[:]).ravel()],
            "offset": _num(getattr(series, "offset", None)), "n_epochs": len(epochs),
            "n_dropped_at_edge": len(onsets) - len(epochs),
            "epochs_sha256": hashlib.sha256(np.ascontiguousarray(arr).tobytes()).hexdigest(),
            "kept_onsets": kept}
    return arr, (None if t_axis is None else np.asarray(t_axis) * 1e3), meta


def _strata(args) -> Dict[str, str]:
    table = {}
    for stratum, names in (("primary", args.primary_location), ("multi_area", args.multi_location),
                           ("frontal", args.frontal_location)):
        for s in names:
            if s in table:
                raise Refusal(f"location {s!r} named in two strata")
            table[s] = stratum
    return table


def scan_file(path: pathlib.Path, args, strata: Dict[str, str]) -> dict:
    """Every probe of one file: its stratum, pitch, epochs and positions, or why it was excluded."""
    with h5py.File(path, "r", rdcc_nbytes=64 * 2 ** 20) as h5, pynwb.NWBHDF5IO(file=h5, mode="r") as io:
        nwb = io.read()
        rec = {"file": path.name, "session": path.stem, "session_id": nwb.session_id,
               "subject": None if nwb.subject is None else nwb.subject.subject_id, "probes": [],
               "excluded": None}
        if rec["subject"] is None:
            raise Refusal(f"{path.name}: no subject_id")
        try:
            flash = jnwb.event_onsets(nwb, table=args.event_table, codes=[args.event_code])
        except jnwb.IntervalTableNotFoundError:
            rec["excluded"] = "no_event_table"
            return rec
        onsets, lags, n_unmatched = _photodiode_onsets(nwb, flash, args.photodiode_table,
                                                       args.photodiode_max_ms / 1e3)
        rec["events"] = {"n_flash": int(len(flash)), "n_unmatched": n_unmatched,
                         "lag_ms_median": _num(np.median(lags) * 1e3) if len(lags) else None,
                         "lag_ms_min": _num(lags.min() * 1e3) if len(lags) else None,
                         "lag_ms_max": _num(lags.max() * 1e3) if len(lags) else None,
                         "lag_ms": [round(float(x) * 1e3, 4) for x in lags]}
        el = nwb.electrodes
        group_of = np.array([str(g) for g in el["group_name"].data[:]])
        loc_of = np.array([str(s) for s in el["location"].data[:]])
        z_of = np.asarray(el["z"].data[:], dtype=float)
        for group in sorted(set(group_of)):
            rows = np.flatnonzero(group_of == group)
            locs = sorted(set(loc_of[rows]))
            if len(locs) != 1:
                raise Refusal(f"{path.name} {group}: {len(locs)} location strings {locs}")
            if locs[0] not in strata:
                raise Refusal(f"{path.name} {group}: location {locs[0]!r} is in no stratum")
            probe = {"group": group, "location": locs[0], "stratum": strata[locs[0]],
                     "n_contacts": int(len(rows)), "excluded": None}
            rec["probes"].append(probe)
            lfp_name, lfp, lfp_region = _series_for_group(nwb, set(rows.tolist()), args.lfp_suffix, group)
            mua_name, mua, mua_region = _series_for_group(nwb, set(rows.tolist()), args.muae_suffix, group)
            dz = np.diff(np.sort(z_of[rows]))
            if not len(dz) or not np.all(np.isfinite(dz)) or np.ptp(dz) > PITCH_TOL_MM:
                probe["excluded"] = "pitch_not_constant"
                continue
            # Rounded to the 1e-3 um tolerance, so equal pitches compare equal in the null.
            pitch = round(float(np.median(dz)) * 1e3, 3)
            probe["pitch_um"] = pitch
            if not 0 < pitch <= PITCH_MAX_UM:
                probe["excluded"] = "pitch_out_of_range"
                continue
            per = {}
            for role, s, region in (("lfp", lfp, lfp_region), ("muae", mua, mua_region)):
                if s.timestamps is not None:
                    raise Refusal(f"{path.name} {s.name}: timestamps instead of a rate")
                if s.rate is None or not math.isfinite(float(s.rate)) or float(s.rate) <= 0:
                    raise Refusal(f"{path.name} {s.name}: rate {s.rate!r} is not a positive number")
                order = np.argsort(z_of[region], kind="stable")
                per[role] = (float(s.rate),) + read_epochs(s, order, onsets, float(s.rate))
            probe["inputs"] = {role: per[role][3] for role in per}
            fs = per["lfp"][0]
            if per["muae"][0] != fs:
                raise Refusal(f"{path.name} {group}: LFP rate {fs} and MUAe rate {per['muae'][0]} differ")
            if per["lfp"][3]["kept_onsets"] != per["muae"][3]["kept_onsets"]:
                raise Refusal(f"{path.name} {group}: LFP and MUAe kept different epochs")
            n_ep = per["lfp"][1].shape[2]
            probe["n_epochs"] = int(n_ep)
            if n_ep < MIN_EPOCHS:
                probe["excluded"] = "too_few_epochs"
                continue
            if per["lfp"][1].shape[1] != int(round(fs)):
                raise Refusal(f"{path.name} {group}: epoch length {per['lfp'][1].shape[1]} != round(fs)")
            probe["fs"] = fs
            probe.update(probe_positions(per["lfp"][1], per["muae"][1], per["lfp"][2], fs, pitch))
    return rec


# ---------------------------------------------------------------- statistics


def _pairs(probes: Sequence[dict], a: str, b: str):
    rows = [p for p in probes if p.get(a) is not None and p.get(b) is not None]
    return rows, np.array([p[a] - p[b] for p in rows], dtype=float)


def summarize(rows: List[dict], diff: np.ndarray) -> dict:
    """n, the median |difference| and its signed median and IQR."""
    if not len(rows):
        return {"n_probes": 0, "n_sessions": 0, "n_subjects": 0, "D_um": None, "signed_median_um": None,
                "abs_iqr_um": None}
    a = np.abs(diff)
    q1, q3 = np.percentile(a, [25, 75])
    return {"n_probes": len(rows), "n_sessions": len({p["session"] for p in rows}),
            "n_subjects": len({p["subject"] for p in rows}), "D_um": float(np.median(a)),
            "signed_median_um": float(np.median(diff)), "abs_iqr_um": [float(q1), float(q3)]}


def bootstrap_ci(rows: List[dict], diff: np.ndarray, rng: np.random.Generator, n_boot: int = N_BOOT):
    """95% percentile interval of the median |difference|, resampling sessions with replacement."""
    if not len(rows):
        return None
    sessions = sorted({p["session"] for p in rows})
    by = {s: np.abs(diff[[i for i, p in enumerate(rows) if p["session"] == s]]) for s in sessions}
    stats = np.empty(n_boot)
    for b in range(n_boot):
        pick = rng.integers(0, len(sessions), len(sessions))
        stats[b] = np.median(np.concatenate([by[sessions[k]] for k in pick]))
    lo, hi = np.percentile(stats, [2.5, 97.5])
    return [float(lo), float(hi)]


def permutation_p(rows: List[dict], ref: str, rng: np.random.Generator, n_perm: int = N_PERM) -> dict:
    """p of D under permutation of the reference positions among probes of the same pitch."""
    if not len(rows):
        return {"p": None, "n_permutable": 0, "D_observed_um": None}
    xv = np.array([p["x_v_um"] for p in rows], dtype=float)
    xr = np.array([p[ref] for p in rows], dtype=float)
    pitch = np.array([p["pitch_um"] for p in rows], dtype=float)
    groups = [np.flatnonzero(pitch == u) for u in np.unique(pitch)]
    observed = np.median(np.abs(xv - xr))
    count = 0
    for _ in range(n_perm):
        perm = xr.copy()
        for g in groups:
            if len(g) > 1:
                perm[g] = xr[rng.permutation(g)]
        count += np.median(np.abs(xv - perm)) <= observed
    return {"p": float((1 + int(count)) / (1 + n_perm)), "n_permutable": int(sum(len(g) for g in groups if len(g) > 1)),
            "D_observed_um": float(observed)}


def holm(p: Dict[str, Optional[float]], alpha: float = HOLM_ALPHA) -> Dict[str, bool]:
    """Holm step-down over the references; a missing p counts as 1."""
    keys = sorted(p, key=lambda k: (1.0 if p[k] is None else p[k], k))
    out, m, going = {}, len(keys), True
    for i, k in enumerate(keys):
        going = going and (1.0 if p[k] is None else p[k]) <= alpha / (m - i)
        out[k] = going
    return out


def infer(probes: List[dict], seed: int = SEED, n_boot: int = N_BOOT, n_perm: int = N_PERM) -> dict:
    """Statistics, Holm and the verdict over analysed primary probes."""
    boot_ss, null_ss = np.random.SeedSequence(seed).spawn(2)
    boot_rng = [np.random.default_rng(s) for s in boot_ss.spawn(3)]
    null_rng = [np.random.default_rng(s) for s in null_ss.spawn(2)]
    stats, ps = {}, {}
    for i, (name, a, b) in enumerate((("csd", "x_v_um", "x_c_um"), ("muae", "x_v_um", "x_m_um"),
                                      ("csd_vs_muae", "x_c_um", "x_m_um"))):
        rows, diff = _pairs(probes, a, b)
        s = summarize(rows, diff)
        s["ci95_um"] = bootstrap_ci(rows, diff, boot_rng[i], n_boot)
        s["per_subject"] = {subj: summarize([p for p in rows if p["subject"] == subj],
                                            diff[[k for k, p in enumerate(rows) if p["subject"] == subj]])
                            for subj in sorted({p["subject"] for p in rows})}
        if name in REFERENCES:
            s["resolved"] = s["n_probes"] >= MIN_PROBES and s["n_sessions"] >= MIN_SESSIONS
            s["null"] = permutation_p(rows, b, null_rng[i], n_perm)
            ps[name] = s["null"]["p"] if s["resolved"] else None
        stats[name] = s
    passed = holm(ps)
    agree = {}
    for r in REFERENCES:
        s = stats[r]
        s["holm_pass"] = passed[r]
        agree[r] = bool(s["resolved"] and s["D_um"] is not None and s["D_um"] <= AGREE_UM and passed[r])
        s["agrees"] = agree[r]
    resolved = all(stats[r]["resolved"] for r in REFERENCES)
    n_agree = sum(agree.values())
    verdict = ("reproduces" if n_agree == 2 else "partial" if n_agree == 1
               else "does_not" if resolved else "unresolved")
    return {"statistics": stats, "verdict": verdict,
            "limitations_triggered": {
                "D_cm_above_agree": (stats["csd_vs_muae"]["D_um"] or 0) > AGREE_UM}}


def _spread(probes: List[dict]) -> dict:
    out = {}
    for key in ("x_c_um", "x_m_um"):
        vals = np.array([p[key] for p in probes if p.get(key) is not None], dtype=float)
        out[f"sd_{key}"] = float(vals.std(ddof=1)) if len(vals) > 1 else None
    return out


def _acceptance(probes: List[dict]) -> dict:
    n = len(probes)
    k = sum(p["accepted"] for p in probes)
    lo, hi = jnwb.clopper_pearson(k, n) if n else (None, None)
    return {"k_accepted": int(k), "n_probes_with_epochs": n, "rate": k / n if n else None,
            "ci95": [_num(lo), _num(hi)]}


def build(files: List[dict], seed: int = SEED, n_boot: int = N_BOOT, n_perm: int = N_PERM) -> dict:
    """The result block from scanned files."""
    probes = []
    for f in files:
        for p in f["probes"]:
            probes.append({**p, "file": f["file"], "session": f["session"], "subject": f["subject"]})
    analysed = [p for p in probes if p["excluded"] is None]
    primary = [p for p in analysed if p["stratum"] == "primary"]
    excluded = {}
    for f in files:
        if f["excluded"]:
            excluded.setdefault(f["excluded"], []).append(f["file"])
    for p in probes:
        if p["excluded"]:
            excluded.setdefault(p["excluded"], []).append(f"{p['file']}:{p['group']}")
    sens = [p["sensitivity"]["abs_shift_um"] for p in primary if p["sensitivity"]["abs_shift_um"] is not None]
    result = infer(primary, seed, n_boot, n_perm)
    result.update({
        "acceptance": {s: _acceptance([p for p in analysed if p["stratum"] == s])
                       for s in ("primary", "multi_area", "frontal")},
        "reported_apart": {s: {name: summarize(*_pairs([p for p in analysed if p["stratum"] == s], a, b))
                               for name, a, b in (("csd", "x_v_um", "x_c_um"), ("muae", "x_v_um", "x_m_um"),
                                                  ("csd_vs_muae", "x_c_um", "x_m_um"))}
                           for s in ("multi_area", "frontal")},
        "reference_spread_primary": _spread(primary),
        "sensitivity_erp_subtracted": {"n": len(sens), "median_abs_shift_um": _num(np.median(sens)) if sens else None,
                                       "above_agree": bool(sens) and float(np.median(sens)) > AGREE_UM},
        "excluded": excluded,
        "n_probes": {"total": len(probes), "analysed": len(analysed), "primary": len(primary)},
    })
    return {"result": result, "probes": probes}


# ---------------------------------------------------------------- receipt


def _build_receipt(args, head: str, started: float) -> dict:
    strata = _strata(args)
    paths = sorted(args.nwb_dir.glob("*.nwb"))
    if not paths:
        raise Refusal(f"no *.nwb files in {args.nwb_dir}")
    files = [scan_file(p, args, strata) for p in paths]
    out = build(files)
    return {
        "question": QUESTION,
        "estimand": ESTIMAND,
        "preregistration": "artifacts/evidence/0.2.19/15-11_vflip2_physiology_spec.md",
        "parameters": {"win_s": list(WIN_S), "csd_cut_ms": CSD_CUT_MS, "muae_smooth_um": MUAE_SMOOTH_UM,
                       "onset_z": ONSET_Z, "onset_min_ms": ONSET_MIN_MS, "onset_window_ms": list(ONSET_WINDOW_MS),
                       "min_epochs": MIN_EPOCHS, "pitch_tol_mm": PITCH_TOL_MM, "pitch_max_um": PITCH_MAX_UM,
                       "agree_um": AGREE_UM, "min_probes": MIN_PROBES, "min_sessions": MIN_SESSIONS,
                       "n_boot": N_BOOT, "n_perm": N_PERM, "holm_alpha": HOLM_ALPHA, "seed": SEED,
                       "event_table": args.event_table, "event_code": args.event_code,
                       "photodiode_table": args.photodiode_table, "photodiode_max_ms": args.photodiode_max_ms,
                       "lfp_suffix": args.lfp_suffix, "muae_suffix": args.muae_suffix, "strata": strata},
        "inputs": [{"file": f["file"], "sha256_of_name_and_size": hashlib.sha256(
            f"{f['file']}:{(args.nwb_dir / f['file']).stat().st_size}".encode()).hexdigest(),
            "size_bytes": (args.nwb_dir / f["file"]).stat().st_size, "session_id": f["session_id"],
            "subject": f["subject"], "excluded": f["excluded"], "events": f.get("events")} for f in files],
        **out,
        "provenance": {
            "head": head,
            "producer_sha256": sha256_of(pathlib.Path(__file__).resolve()),
            "estimator_sha256": {name: _xflip_receipt.estimator_sha256(fn) for name, fn in (
                ("vflip2_from_lfp", jnwb.vflip2_from_lfp), ("evoked_csd_sink", jnwb.evoked_csd_sink),
                ("epoch_continuous", jnwb.epoch_continuous), ("event_onsets", jnwb.event_onsets))},
            "jnwb": {"version": jnwb.__version__, **dependency_sha256(ROOT)},
            "environment": {"python": platform.python_version(), "numpy": np.__version__,
                            "scipy": scipy.__version__, "h5py": h5py.__version__, "pynwb": pynwb.__version__},
            "seconds": round(time.time() - started, 1),
        },
    }


def _dirty_outside(out: pathlib.Path) -> list[str]:
    try:
        keep = out.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        keep = None
    lines = _git("status", "--porcelain", "--untracked-files=all").splitlines()
    return [line for line in lines if line[3:] != keep]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--nwb-dir", required=True, type=pathlib.Path, help="directory of *.nwb files")
    parser.add_argument("--primary-location", nargs="+", required=True, help="locations of the primary stratum")
    parser.add_argument("--multi-location", nargs="*", default=[], help="multi-area locations, reported apart")
    parser.add_argument("--frontal-location", nargs="*", default=[], help="frontal locations, reported apart")
    parser.add_argument("--event-table", default="flash", help="interval table of the flash events")
    parser.add_argument("--event-code", type=int, default=101, help="code of the flash rows")
    parser.add_argument("--photodiode-table", default="photodiode_1_detected_changes",
                        help="interval table of the photodiode changes")
    parser.add_argument("--photodiode-max-ms", type=float, default=60.0,
                        help="largest event-to-photodiode lag accepted, ms")
    parser.add_argument("--lfp-suffix", default="_lfp", help="name suffix of the LFP series")
    parser.add_argument("--muae-suffix", default="_muae", help="name suffix of the MUAe series")
    parser.add_argument("--out", type=pathlib.Path, default=DEFAULT_OUT,
                        help="receipt path written by --write (default: %(default)s)")
    parser.add_argument("--write", action="store_true",
                        help="write the receipt to --out instead of printing it (clean tree only)")
    args = parser.parse_args(argv)
    started = time.time()
    if args.write:
        dirty = _dirty_outside(args.out)
        if dirty:
            print("refused: --write needs a clean tree apart from the output file:",
                  *dirty, sep="\n  ", file=sys.stderr)
            return 2
    head = _git("rev-parse", "HEAD").strip()
    try:
        receipt = _build_receipt(args, head, started)
    except Refusal as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(receipt, indent=1, allow_nan=False) + "\n"
    if args.write:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(text)
    print(f"verdict: {receipt['result']['verdict']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
