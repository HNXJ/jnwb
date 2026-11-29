"""MCP server: lets Claude Code analyse Spectrolaminar Analysis Tool session packages.

Run by Claude Code through the repo's ``.mcp.json`` (``uv run --project agent python
agent/mcp_server.py``). It works on the *session packages* the website saves to S3 (repaired
per-trial LFP, PSDs, MUA trial statistics, manifest with human L4), so no NWB is needed for
most tools. NWB files are opened read-only, and only by the ``nwb_*`` tools.

Every tool that computes something writes its result plus a receipt (git SHA, parameters,
time) under ``agent/outputs/`` and returns the paths.

Data-safety rules built in:
- S3 is read-only here: the server lists and downloads packages, it never uploads or deletes.
- Downloaded packages are cached in ``agent/cache/sessions`` (separate from the website's
  and the local processor's caches).
- Reopened packages hold only MUA trial *statistics*, not real per-trial MUA (see
  ``session_store._load_mua_stats``), so per-trial MUA analyses are refused.
"""

from __future__ import annotations

import contextlib
import csv
import io
import json
import hashlib
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

AGENT_DIR = Path(__file__).resolve().parent
REPO = AGENT_DIR.parent
BACKEND = REPO / "Frontend" / "backend"
OUTPUTS = AGENT_DIR / "outputs"
CACHE = AGENT_DIR / "cache" / "sessions"
ENV_FILE = BACKEND / "secrets" / "lightsail.env"
# Only storage settings are taken from the website's env file (never the lab password).
_S3_KEYS = {"SESSION_STORE", "S3_BUCKET", "S3_PREFIX", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_DEFAULT_REGION"}


def _configure_env() -> None:
    if ENV_FILE.is_file() and not os.environ.get("SPECTRO_AGENT_NO_S3"):
        for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                if k.strip() in _S3_KEYS:
                    os.environ.setdefault(k.strip(), v.strip())
    os.environ.pop("SESSIONS_TABLE", None)  # DynamoDB index is not set up; list from S3.
    os.environ.pop("VFLIP_ML_ENABLE", None)
    CACHE.mkdir(parents=True, exist_ok=True)
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    os.environ["VFLIP_SESSIONS_DIR"] = str(CACHE)
    os.environ.setdefault("MPLBACKEND", "Agg")
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))


_configure_env()

from mcp.server.fastmcp import FastMCP  # noqa: E402

mcp = FastMCP(
    "spectrolaminar",
    instructions=(
        "Tools over Bastos Lab Spectrolaminar Analysis Tool session packages (vFLIP / GLO laminar "
        "analysis of Neuropixels NWB recordings). Start with list_sessions, then session_summary. "
        "Channel numbers are 1-based native channels unless a field says otherwise. Read the "
        "PNG paths returned by render_view to look at figures."
    ),
)

# Backend modules are heavy (matplotlib, vFLIP); import them on first use, with stdout
# redirected so their prints can't corrupt the MCP stdio stream.
_backend: dict[str, Any] = {}
_open: dict[tuple[str, str], Any] = {}  # (package name, vflip module) -> SessionCache


@contextlib.contextmanager
def _quiet():
    with contextlib.redirect_stdout(sys.stderr):
        yield


def _b() -> dict[str, Any]:
    if not _backend:
        with _quiet():
            import session_folders
            import session_store
            from l4_audit.extractors import extract_all_probes
            from l4_audit.syx_decision import build_audit_row
            import render

            _backend.update(
                session_store=session_store,
                session_folders=session_folders,
                extract_all_probes=extract_all_probes,
                build_audit_row=build_audit_row,
                render=render,
            )
    return _backend


def _git_sha() -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10,
            stdin=subprocess.DEVNULL,  # never inherit the MCP stdio pipe
        ).stdout.strip()
    except Exception:
        return "unknown"


def _run_dir(tool: str, params: dict[str, Any]) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    d = OUTPUTS / f"{stamp}_{tool}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "receipt.json").write_text(
        json.dumps(
            {"tool": tool, "params": params, "git_sha": _git_sha(), "utc": stamp, "server": "agent/mcp_server.py"},
            indent=2,
        ),
        encoding="utf-8",
    )
    return d


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    cols: list[str] = []
    for r in rows:
        cols.extend(k for k in r if k not in cols)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({k: (json.dumps(v) if isinstance(v, (list, dict)) else v) for k, v in r.items()})


def _num(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) else None


# --------------------------------------------------------------------------- package cache
#
# Packages are mirrored from S3 into CACHE. Each server process re-reads a session's small
# manifest from S3 once (so human L4 picks and settings stay current) and downloads the
# arrays only when the package's data_saved_at changed. Arrays download in parallel, into a
# temporary folder that replaces the old copy only when complete.

_ARRAYS_MARKER = ".arrays_data_saved_at"
_synced: dict[str, bool] = {}  # package name -> arrays known current in this process


_s3_client = None


def _s3():
    global _s3_client
    if _s3_client is None:
        _s3_client = _make_s3()
    return _s3_client


def _make_s3():
    import boto3
    from botocore.config import Config

    region = os.environ.get("AWS_DEFAULT_REGION") or os.environ.get("AWS_REGION")
    return boto3.client("s3", region_name=region, config=Config(max_pool_connections=64, retries={"max_attempts": 5}))


def _s3_loc(name: str) -> tuple[str, str]:
    prefix = os.environ.get("S3_PREFIX", "sessions").strip().strip("/")
    return os.environ["S3_BUCKET"], f"{prefix}/{name}/"


def _download_arrays(client, bucket: str, prefix: str, dest: Path, manifest_bytes: bytes, data_saved_at: str) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from boto3.s3.transfer import TransferConfig

    keys = []
    for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        keys += [(o["Key"], o["Size"]) for o in page.get("Contents", []) if not o["Key"].endswith("/manifest.json")]
    tmp = dest.parent / f".{dest.name}.partial"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    cfg = TransferConfig(multipart_threshold=8 * 2**20, multipart_chunksize=8 * 2**20, max_concurrency=8)

    def fetch(item):
        key, _size = item
        local = tmp / key[len(prefix):]
        local.parent.mkdir(parents=True, exist_ok=True)
        client.download_file(bucket, key, str(local), Config=cfg)

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=12) as pool:
        list(pool.map(fetch, keys))
    (tmp / "manifest.json").write_bytes(manifest_bytes)
    (tmp / _ARRAYS_MARKER).write_text(data_saved_at, encoding="utf-8")
    if dest.exists():
        shutil.rmtree(dest)
    tmp.rename(dest)
    mb = sum(sz for _, sz in keys) / 1e6
    print(f"[agent] downloaded {dest.name}: {mb:.0f} MB in {time.time() - t0:.0f} s", file=sys.stderr)


def _sync(name: str, *, arrays: bool) -> dict[str, Any]:
    """Return the session's current manifest, refreshing it from S3 once per process.

    With `arrays`, also make sure the cached arrays match it (parallel download when the
    package is new or was re-processed). Without `arrays`, a package that is not cached is only
    peeked at (its manifest is returned but not written), so the backend never finds a manifest
    without arrays. Falls back to the cached copy when S3 is unreachable.
    """
    store = _b()["session_store"]
    safe = store._safe_name(name)
    dest = CACHE / safe
    man_path = dest / "manifest.json"
    marker = dest / _ARRAYS_MARKER
    if store._use_s3() and (name not in _synced or (arrays and not _synced[name])):
        client = _s3()
        bucket, prefix = _s3_loc(safe)
        body = None
        try:
            body = client.get_object(Bucket=bucket, Key=prefix + "manifest.json")["Body"].read()
        except Exception as exc:
            if not man_path.is_file():
                raise FileNotFoundError(f"Cannot fetch {name} from S3 and it is not cached: {exc}") from exc
            print(f"[agent] S3 unavailable for {name}, using cached copy: {exc}", file=sys.stderr)
        if body is not None:
            remote = json.loads(body)
            stamp = str(remote.get("data_saved_at") or "")
            current = marker.is_file() and marker.read_text(encoding="utf-8") == stamp
            if arrays and not current:
                _download_arrays(client, bucket, prefix, dest, body, stamp)
                current = True
            if not current:
                _synced[name] = False
                return remote
            if not man_path.is_file() or man_path.read_bytes() != body:
                for key in [k for k in _open if k[0] == name]:
                    del _open[key]  # reopen so human L4 / settings come from the new manifest
                man_path.write_bytes(body)
            _synced[name] = True
    if not man_path.is_file():
        raise FileNotFoundError(f"Saved session not found: {name}")
    return json.loads(man_path.read_text(encoding="utf-8"))


def _open_session(name: str, vflip_module: str | None = None):
    m = _sync(name, arrays=True)
    module = vflip_module or m.get("vflip_module") or "vysha"
    key = (name, module)
    if key not in _open:
        with _quiet():
            _open[key] = _b()["session_store"].open_session_package(name, vflip_module=module)
    return _open[key]


def _manifest(name: str) -> dict[str, Any]:
    return _sync(name, arrays=True)


def _bundle(cache, probe_index: int, subset: str):
    bundle = cache.bundles.get(f"p{probe_index}_{subset}")
    if bundle is None:
        raise ValueError(f"No bundle p{probe_index}_{subset}. Available: {sorted(cache.bundles)}")
    return bundle


def _psd_freqs(psd: np.ndarray) -> np.ndarray:
    """Frequency axis the website's vFLIP uses for a stored PSD: its columns (~2 Hz bins from
    0.5 s trials) are spread evenly over 1-150 Hz (vflip2-vysha1-edited.py, data_type="psd")."""
    return np.linspace(1.0, 150.0, psd.shape[1])


# --------------------------------------------------------------------------- discovery


@mcp.tool()
def list_sessions(folder: str | None = None) -> dict[str, Any]:
    """List saved session packages (S3 plus this machine's agent cache) and their lab folders.

    Args:
        folder: Optional folder name (e.g. "Four-Glo", "Omission") to keep only its sessions.
    """
    b = _b()
    with _quiet():
        rows = b["session_store"].list_saved_sessions()
        try:
            folders = b["session_folders"].load()
        except Exception as exc:  # folders index is optional
            folders = {"folders": [], "assignments": {}, "error": str(exc)}
    assign = folders.get("assignments", {})
    for r in rows:
        r["folder"] = assign.get(r["name"])
    if folder:
        rows = [r for r in rows if r.get("folder") == folder]
    return {"folders": folders.get("folders", []), "sessions": rows}


@mcp.tool()
def session_summary(name: str) -> dict[str, Any]:
    """Probes, areas, trial count, repaired (interpolated) channels, human L4 picks and plot
    variants for one session package. Downloads the package from S3 on first use (~150-210 MB).

    Args:
        name: Package name from list_sessions, e.g. "sub-V182_ses-260622".
    """
    m = _manifest(name)
    cache = _open_session(name)
    hints = _b()["session_store"].package_restore_hints(cache)
    variants = m.get("variants") or []
    return {
        "name": name,
        "session_name": m.get("session_name"),
        "vflip_module": m.get("vflip_module"),
        "epoch_source": m.get("epoch_source"),
        "n_trials": m.get("n_trials"),
        "nwb_path": m.get("nwb_path"),
        "data_saved_at": m.get("data_saved_at"),
        # cache.probes includes channels repaired on open for packages saved before repair existed.
        "probes": cache.probes,
        "human_l4_by_probe": hints.get("human_l4_by_probe") or {},
        "bundles": [
            {k: bb.get(k) for k in ("key", "probe_index", "probe_name", "area", "subset", "nchan", "spacing_um", "eff_spacing")}
            for bb in m.get("bundles") or []
        ],
        "variant_keys": [v["key"] for v in variants],
        "note": "Trial condition labels are NOT stored in packages; all trials are pooled.",
    }


# --------------------------------------------------------------------------- laminar / L4


# L4 results are cached per (package data, vFLIP module, pipeline code). Human L4 is merged in
# at read time from the current manifest, so new human picks never force a recompute.
L4_CACHE = AGENT_DIR / "cache" / "l4"
_L4_SOURCES = [
    BACKEND / "l4_audit" / "extractors.py",
    BACKEND / "l4_audit" / "syx_decision.py",
    BACKEND / "pipeline.py",
    BACKEND / "session_store.py",
    BACKEND / "bad_channels.py",
    REPO / "new-GLO" / "Original_GLO_Script_Sophy" / "original2.py",
    REPO / "new-GLO" / "vflip2-vysha1-edited.py",
    REPO / "new-GLO" / "vvflip2-vysha2-block.py",
    REPO / "vFLIP-Original" / "VFLIP2.py",
]
_code_hash_value: str | None = None


def _code_hash() -> str:
    global _code_hash_value
    if _code_hash_value is None:
        h = hashlib.sha1()
        for path in _L4_SOURCES:
            h.update(path.read_bytes() if path.is_file() else b"missing")
        _code_hash_value = h.hexdigest()[:12]
    return _code_hash_value


def _l4_cache_path(name: str, module: str) -> Path:
    safe = _b()["session_store"]._safe_name(name)
    return L4_CACHE / f"{safe}__{module}.json"


def _compute_l4(name: str, module: str) -> list[dict[str, Any]]:
    b = _b()
    cache = _open_session(name, module)
    rows: list[dict[str, Any]] = []
    with _quiet():
        exts = b["extract_all_probes"](cache)
    for ext in exts:
        audit = b["build_audit_row"](cache.session_name, ext, human_l4=None)
        rows.append(
            {
                "session": cache.session_name,
                "package": name,
                "probe_index": ext.probe_index,
                "probe_name": ext.probe_name,
                "area": ext.area,
                "vflip_module": cache.vflip_module,
                "native_flip_L4": _num(ext.native_flip),
                "split_zig_L4": _num(ext.split_zig),
                "split_zag_L4": _num(ext.split_zag),
                "flip_vysha_crossovers": [_num(v) for v in ext.flip_vysha or []],
                "mua_L4": [_num(v) for v in ext.mua_l4 or []],
                "csd_L4": [_num(v) for v in ext.csd_l4 or []],
                "final_pipeline_L4_decision": audit.final_pipeline_L4_decision,
                "goodness": _num(ext.goodness),
                "orientation": _num(ext.direction),
                "notes": "; ".join(ext.noisy_notes or []),
            }
        )
    return rows


def _l4_rows(name: str, vflip_module: str | None, *, compute: bool = True) -> list[dict[str, Any]] | None:
    """L4 rows for one package, from the on-disk cache when it is current, else computed
    (downloading the package if needed) unless `compute` is False (then None)."""
    m = _sync(name, arrays=False)
    module = vflip_module or m.get("vflip_module") or "vysha"
    key = {"data_saved_at": m.get("data_saved_at"), "vflip_module": module, "code": _code_hash()}
    path = _l4_cache_path(name, module)
    rows = None
    if path.is_file():
        cached = json.loads(path.read_text(encoding="utf-8"))
        if cached.get("key") == key:
            rows = cached["rows"]
    if rows is None:
        if not compute:
            return None
        rows = _compute_l4(name, module)
        L4_CACHE.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"key": key, "rows": rows}, indent=1), encoding="utf-8")
    human = m.get("human_l4_by_probe") or {}
    out = []
    for r in rows:
        h = _num(human.get(r["probe_name"]))
        primary = (r.get("flip_vysha_crossovers") or [None])[0]
        err = None if (h is None or primary is None) else abs(round(h) - round(primary))
        out.append({**r, "human_L4": h, "error_vs_human": err})
    return out


def _l4_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def first(v):
        if isinstance(v, list):
            return v[0] if v else None
        return v

    stats: dict[str, Any] = {}
    for method in ("native_flip_L4", "flip_vysha_crossovers", "mua_L4", "csd_L4"):
        errs = [
            abs(first(r[method]) - r["human_L4"])
            for r in rows
            if r["human_L4"] is not None and first(r[method]) is not None
        ]
        stats[method] = {
            "n_with_human": len(errs),
            "mean_abs_err_ch": float(np.mean(errs)) if errs else None,
            "median_abs_err_ch": float(np.median(errs)) if errs else None,
            "within_2ch": float(np.mean(np.array(errs) <= 2)) if errs else None,
        }
    return stats


@mcp.tool()
def laminar_l4(name: str, vflip_module: str | None = None) -> dict[str, Any]:
    """Every automatic L4 estimate per probe, next to the human L4, exactly as the website's
    Google Sheet audit computes them (native vFLIP, zig/zag split vFLIP, vysha curve
    crossovers, MUA and CSD gradient L4, final pipeline decision, goodness, notes).
    Cached per package version: instant after the first run.

    Args:
        name: Package name.
        vflip_module: "vysha" (default, vysha-edited), "vysha3" (impedance QC + block) or
            "original" (upstream vFLIP2). Defaults to the module the session was saved with.
    """
    rows = _l4_rows(name, vflip_module)
    d = _run_dir("laminar_l4", {"name": name, "vflip_module": vflip_module, "code": _code_hash()})
    _write_csv(d / "l4.csv", rows)
    return {"rows": rows, "csv": str(d / "l4.csv")}


@mcp.tool()
def compare_l4(names: list[str] | None = None, folder: str | None = None, vflip_module: str | None = None) -> dict[str, Any]:
    """L4 audit across many sessions: one row per probe, plus agreement statistics between
    the automatic methods and the human L4. Uses cached results; sessions without a cached
    result are downloaded (~200 MB) and computed once.

    Args:
        names: Package names. If omitted, uses every session in `folder`.
        folder: Lab folder (e.g. "Four-Glo") when `names` is omitted.
        vflip_module: Force one vFLIP version for all sessions (see laminar_l4).
    """
    if not names:
        if not folder:
            raise ValueError("Pass names or folder.")
        names = [r["name"] for r in list_sessions(folder)["sessions"] if not r.get("incomplete")]
    rows: list[dict[str, Any]] = []
    failures: dict[str, str] = {}
    for n in names:
        try:
            rows.extend(_l4_rows(n, vflip_module))
        except Exception as exc:
            failures[n] = f"{type(exc).__name__}: {exc}"
    stats = _l4_stats(rows)
    params = {"names": names, "folder": folder, "vflip_module": vflip_module, "code": _code_hash()}
    d = _run_dir("compare_l4", params)
    _write_csv(d / "l4_all.csv", rows)
    (d / "stats.json").write_text(json.dumps({"stats": stats, "failures": failures}, indent=2), encoding="utf-8")
    return {"n_probes": len(rows), "stats_vs_human": stats, "failures": failures, "rows": rows,
            "csv": str(d / "l4_all.csv")}


def build_l4_table(*, refresh: bool, folder: str | None = None, vflip_module: str | None = None) -> dict[str, Any]:
    """Assemble the lab-wide L4 table (also used by agent/refresh_l4.py)."""
    sessions = list_sessions(folder)["sessions"]
    rows: list[dict[str, Any]] = []
    missing: list[str] = []
    failures: dict[str, str] = {}
    for s in sessions:
        if s.get("incomplete"):
            failures[s["name"]] = "incomplete upload"
            continue
        try:
            got = _l4_rows(s["name"], vflip_module, compute=refresh)
        except Exception as exc:
            failures[s["name"]] = f"{type(exc).__name__}: {exc}"
            continue
        if got is None:
            missing.append(s["name"])
            continue
        for r in got:
            r["folder"] = s.get("folder")
        rows.extend(got)
    table = AGENT_DIR / "cache" / "l4_table.csv"
    _write_csv(table, rows)
    n_ok = len(sessions) - len(missing) - len(failures)
    return {"n_sessions": n_ok, "n_probes": len(rows), "not_cached_yet": missing, "failures": failures,
            "stats_vs_human": _l4_stats(rows), "csv": str(table), "rows": rows}


@mcp.tool()
def l4_table(folder: str | None = None, refresh: bool = False, vflip_module: str | None = None) -> dict[str, Any]:
    """The lab-wide L4 table: every probe of every saved session (or one folder), all automatic
    L4 methods, human L4 and folder, plus agreement statistics. Without `refresh` it answers in
    seconds from cached results and lists sessions not cached yet; with `refresh` it downloads
    and computes those first (minutes per new session). Batch way to fill the cache:
    `python agent/refresh_l4.py`.

    Args:
        folder: Optional lab folder to restrict to.
        refresh: Compute missing or outdated sessions.
        vflip_module: Force one vFLIP version (default: each session's own).
    """
    out = build_l4_table(refresh=refresh, folder=folder, vflip_module=vflip_module)
    params = {"folder": folder, "refresh": refresh, "vflip_module": vflip_module, "code": _code_hash()}
    d = _run_dir("l4_table", params)
    shutil.copy(out["csv"], d / "l4_table.csv")
    out["csv"] = str(d / "l4_table.csv")
    return out


@mcp.tool()
def laminar_profiles(
    name: str,
    probe_index: int,
    subset: str = "both",
    low_band_hz: list[float] = [10.0, 30.0],
    high_band_hz: list[float] = [50.0, 150.0],
    depth_smooth_rows: int = 5,
    min_crossover_gap_ch: float = 3.0,
) -> dict[str, Any]:
    """Depth profiles for one probe: low-band and high-band relative power per channel (the
    spectrolaminar motif), their crossover(s), and the alpha/beta and gamma peak channels.
    Relative power = power at each frequency / its max across depth (as in the website).
    This is a descriptive view of the motif; the authoritative L4 numbers are laminar_l4's.

    Args:
        name: Package name.
        probe_index: Probe index from session_summary (0-based as in the manifest).
        subset: "both", "zig" or "zag".
        low_band_hz: [lo, hi] for the low (alpha/beta) band.
        high_band_hz: [lo, hi] for the high (gamma) band.
        depth_smooth_rows: Moving-average width along depth before finding crossovers (1 = none).
        min_crossover_gap_ch: Crossovers closer than this to the previous one are merged.
    """
    cache = _open_session(name)
    bundle = _bundle(cache, probe_index, subset)
    psd = np.asarray(bundle.subset_psd, dtype=float)  # (channels, freqs)
    freqs = _psd_freqs(psd)
    rel = psd / np.nanmax(psd, axis=0, keepdims=True)

    def band(lohi):
        m = (freqs >= lohi[0]) & (freqs <= lohi[1])
        return np.nanmean(rel[:, m], axis=1)

    def smooth(x):
        if depth_smooth_rows <= 1:
            return x
        k = np.ones(depth_smooth_rows) / depth_smooth_rows
        pad = depth_smooth_rows // 2
        return np.convolve(np.pad(x, pad, mode="edge"), k, mode="valid")[: len(x)]

    low, high = smooth(band(low_band_hz)), smooth(band(high_band_hz))
    native = np.asarray(bundle.native_sel, dtype=int)
    diff = low - high
    cross: list[float] = []
    for i in range(len(diff) - 1):
        if np.isfinite(diff[i]) and np.isfinite(diff[i + 1]) and np.sign(diff[i]) != np.sign(diff[i + 1]):
            frac = diff[i] / (diff[i] - diff[i + 1])
            c = float(native[i] + frac * (native[i + 1] - native[i]))
            if not cross or abs(c - cross[-1]) > min_crossover_gap_ch:
                cross.append(c)
    table = [
        {"row": i + 1, "native_channel": int(native[i]), "low_relpow": _num(low[i]), "high_relpow": _num(high[i])}
        for i in range(len(native))
    ]
    d = _run_dir("laminar_profiles", {"name": name, "probe_index": probe_index, "subset": subset,
                                      "low_band_hz": low_band_hz, "high_band_hz": high_band_hz,
                                      "depth_smooth_rows": depth_smooth_rows, "min_crossover_gap_ch": min_crossover_gap_ch})
    _write_csv(d / "profile.csv", table)
    np.savez_compressed(d / "relpow.npz", relpow=rel.astype(np.float32), freqs=freqs, native_channels=native)
    return {
        "probe_name": bundle.probe_name,
        "area": bundle.area,
        "n_channels": len(native),
        "freq_range_hz": [float(freqs[0]), float(freqs[-1])],
        "crossovers_native": cross,
        "low_peak_native": int(native[int(np.nanargmax(low))]),
        "high_peak_native": int(native[int(np.nanargmax(high))]),
        "csv": str(d / "profile.csv"),
        "relpow_npz": str(d / "relpow.npz"),
        "profile": table,
    }


@mcp.tool()
def jnwb_vflip2_crosscheck(name: str, probe_index: int, subset: str = "both", omega_cut: float = 6.0) -> dict[str, Any]:
    """Independent L4 check: run jnwb's published-vFLIP2 port (Major et al. 2025) on the same
    PSD the website uses, and compare with the lab vFLIP. Disagreement flags probes worth a
    human look. Returns omega, goodness, motif quality (absent/medium/strong) and channels
    converted to native channel numbers.

    Args:
        name: Package name.
        probe_index: Probe index.
        subset: "both", "zig" or "zag".
        omega_cut: Acceptance cut on omega (vFLIP2 default 6).
    """
    import jnwb

    cache = _open_session(name)
    bundle = _bundle(cache, probe_index, subset)
    psd = np.asarray(bundle.subset_psd, dtype=float)
    freqs = _psd_freqs(psd)
    with _quiet():
        res = jnwb.vflip2(psd, freqs, contact_spacing=float(bundle.eff_spacing), omega_cut=omega_cut)
    out = {k: (list(v) if isinstance(v, tuple) else v) for k, v in res.to_dict().items()}
    native = np.asarray(bundle.native_sel, dtype=int)
    for k in ("proximal_channel", "distal_channel", "low_peak_channel", "high_peak_channel", "crossover_channel"):
        row = out.get(k)
        out[k.replace("_channel", "_native")] = None if row is None else int(native[int(row)])
    lab = next((r for r in _l4_rows(name, None) if r["probe_index"] == probe_index), {})
    out["lab_native_flip_L4"] = lab.get("native_flip_L4")
    out["lab_flip_vysha_crossovers"] = lab.get("flip_vysha_crossovers")
    out["human_L4"] = lab.get("human_L4")
    d = _run_dir("jnwb_vflip2", {"name": name, "probe_index": probe_index, "subset": subset, "omega_cut": omega_cut})
    (d / "result.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    out["json"] = str(d / "result.json")
    return out


@mcp.tool()
def render_view(name: str, variant_key: str, plot_params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Render one website view (MUA, CSD, LFP relative power, mean relpow panels) to a PNG,
    with the same code as the website. Read the returned PNG path to see it.

    Args:
        name: Package name.
        variant_key: One of session_summary's variant_keys.
        plot_params: Optional overrides of the website's PlotParams (same names as the
            website's settings, e.g. {"human_l4": 42, "csd_clim_max": 80}). Unknown keys are ignored.
    """
    b = _b()
    cache = _open_session(name)
    render = b["render"]
    defaults = render.PlotParams().to_dict()
    saved = _b()["session_store"].package_restore_hints(cache)
    merged = {**defaults, **(saved.get("variant_plot_params", {}).get(variant_key) or {}), **(plot_params or {})}
    with _quiet():
        params = render.PlotParams.from_dict(merged)
        png, meta = render.render_variant_png(cache.session_id, variant_key, params)
    d = _run_dir("render_view", {"name": name, "variant_key": variant_key, "plot_params": plot_params})
    path = d / f"{variant_key}.png"
    path.write_bytes(png)
    return {"png": str(path), "meta": render._json_safe(meta)}


# --------------------------------------------------------------------------- NWB (local, read-only)


@mcp.tool()
def nwb_inspect(path: str) -> str:
    """Read-only overview of a local NWB file: acquisitions, electrodes, units and every
    interval table with sample values (via jnwb.inspect). Use it to find the trial/condition
    table (e.g. `passive_glo` with columns codes, seq_type, gloexp, go_/lo_ flags).

    Args:
        path: Absolute path to a .nwb file on this computer.
    """
    import jnwb

    p = Path(path)
    if not p.is_file() or p.suffix.lower() != ".nwb":
        raise ValueError(f"Not an NWB file: {path}")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        result = jnwb.inspect(str(p))
    text = buf.getvalue()
    if result is not None and not isinstance(result, str):
        text += "\n" + json.dumps(result, indent=1, default=str)[:20000]
    elif isinstance(result, str):
        text += result
    return text[:40000]


@mcp.tool()
def nwb_trial_table(path: str, table: str, max_rows: int = 50) -> dict[str, Any]:
    """Read one interval/trial table from a local NWB (read-only, h5py) and summarise it:
    columns, row count, value counts of categorical columns, and the first rows. This is the
    starting point for condition-resolved analyses (session packages pool all trials).

    Args:
        path: Absolute path to a .nwb file.
        table: Table name under /intervals (e.g. "passive_glo", "trials").
        max_rows: Rows to return in the preview.
    """
    import h5py

    out: dict[str, Any] = {"columns": {}, "preview": []}
    with h5py.File(path, "r") as f:
        grp = f.get(f"intervals/{table}")
        if grp is None:
            raise ValueError(f"No /intervals/{table}. Available: {list(f.get('intervals', {}).keys())}")
        cols: dict[str, np.ndarray] = {}
        for k, ds in grp.items():
            if isinstance(ds, h5py.Dataset) and not k.endswith("_index") and k != "id" and ds.ndim == 1:
                arr = ds[()]
                if arr.dtype.kind in ("S", "O"):
                    arr = np.array([x.decode() if isinstance(x, bytes) else str(x) for x in arr])
                cols[k] = arr
        n = max((len(v) for v in cols.values()), default=0)
        out["n_rows"] = n
        for k, v in cols.items():
            info: dict[str, Any] = {"dtype": str(v.dtype)}
            uniq = np.unique(v)
            if len(uniq) <= 30:
                vals, counts = np.unique(v, return_counts=True)
                info["value_counts"] = {str(a): int(c) for a, c in zip(vals, counts)}
            elif v.dtype.kind in "fiu":
                info["range"] = [float(np.nanmin(v)), float(np.nanmax(v))]
            out["columns"][k] = info
        for i in range(min(max_rows, n)):
            out["preview"].append({k: (v[i].item() if hasattr(v[i], "item") else v[i]) for k, v in cols.items() if i < len(v)})
    return out


# --------------------------------------------------------------------------- conditions (NWB)

import conditions as cond  # noqa: E402


def _check_nwb(path: str) -> Path:
    p = Path(path)
    if not p.is_file() or p.suffix.lower() != ".nwb":
        raise ValueError(f"Not an NWB file: {path}")
    return p


@mcp.tool()
def nwb_conditions(path: str, table: str | None = None) -> dict[str, Any]:
    """Condition overview of a local NWB task: trials per condition (correct / all), events per
    label and sequence type, omitted slots per condition, probe areas, and how many trials the
    website would epoch (p1 onsets of correct trials). Use before condition_contrast to see how
    many events each group would get.

    Args:
        path: Absolute path to a .nwb file.
        table: Event table (default: omission_glo_passive or passive_glo, whichever exists).
    """
    p = _check_nwb(path)
    df, name = cond.load_events(p, table)
    trials = df.drop_duplicates("trial_number") if "trial_number" in df else df
    out: dict[str, Any] = {"table": name, "n_events": len(df), "probe_areas": cond.probe_areas(p)}
    if "condition_name" in df:
        out["trials_per_condition"] = {
            c: {"correct": int(((g["correct"] == 1)).sum()), "all": int(len(g))}
            for c, g in trials.groupby("condition_name")
        }
    if "event_label" in df:
        ok = df[df.get("correct", 1) == 1]
        out["correct_events_by_label"] = ok["event_label"].value_counts().to_dict()
        om = ok[ok["omitted"]]
        if len(om):
            out["correct_omissions_by_condition_slot"] = {
                f"{c} p{int(s)}": int(n) for (c, s), n in om.groupby(["condition_name", "slot"]).size().items()
            }
        if "sequence" in ok:
            pres = ok[(~ok["omitted"]) & ok["slot"].notna()]
            out["correct_presented_by_sequence_slot"] = {
                f"{q} p{int(s)}": int(n) for (q, s), n in pres.groupby(["sequence", "slot"]).size().items()
            }
    try:
        out["website_epoch_trials"] = int(len(cond.pipeline_onset_events(df)))
    except KeyError:
        pass
    pres = df[df["slot"].notna() & ~df["omitted"]] if "slot" in df else df.iloc[:0]
    if "stop_time" in pres and len(pres):
        dur = (pres["stop_time"] - pres["start_time"]) * 1000
        out["stimulus_duration_ms_median"] = float(dur.median())
        t = pres.sort_values("start_time")
        same = t.groupby("trial_number")["start_time"].diff().dropna() * 1000
        if len(same):
            out["slot_onset_interval_ms_median"] = float(same.median())
    return out


@mcp.tool()
def check_package_alignment(path: str, package: str, probe_index: int = 0) -> dict[str, Any]:
    """Verify that a saved session package and a local NWB describe the same recording with the
    same trial onsets and channel order, before combining package-derived L4 with NWB epochs.
    Recomputes the website's LFP epochs (p1 onsets, -1..500 ms) from the NWB and correlates
    the trial-mean LFP per channel with the package's (interpolated channels excluded).

    Args:
        path: Local .nwb file.
        package: Session package name (e.g. "sub-V198o_ses-230629_rec").
        probe_index: Probe to compare.
    """
    p = _check_nwb(path)
    df, _ = cond.load_events(p)
    ev = cond.pipeline_onset_events(df)
    ep = cond.read_epochs(p, ev, probe_index=probe_index, signal="lfp", window_ms=(-1.0, 500.0))
    cache = _open_session(package)
    bundle = _bundle(cache, probe_index, "both")
    pk = np.asarray(bundle.base_data.lfp_interped, dtype=float)  # (ch, samples, trials), native order
    native = np.asarray(bundle.native_sel, dtype=int)
    nwb_mean = ep.data.mean(axis=0)[native - 1]  # (ch, samples)
    pk_mean = pk.mean(axis=2)
    probe = next((q for q in cache.probes if int(q.get("index", -1)) == probe_index), {})
    bad = set(int(c) for c in probe.get("interpolated_channels") or [])
    rows = [i for i, c in enumerate(native) if int(c) not in bad]
    n = min(nwb_mean.shape[1], pk_mean.shape[1])
    r = [float(np.corrcoef(nwb_mean[i, :n], pk_mean[i, :n])[0, 1]) for i in rows]
    # Shifted-channel control: a channel-order mismatch shows up as better neighbour correlation.
    r_shift = [float(np.corrcoef(nwb_mean[i, :n], pk_mean[i + 1, :n])[0, 1]) for i in rows if i + 1 < len(native)]
    ok = len(ev) == pk.shape[2] and np.median(r) > 0.95
    return {
        "nwb_trials": int(len(ev)),
        "package_trials": int(pk.shape[2]),
        "median_channel_corr": float(np.median(r)),
        "min_channel_corr": float(np.min(r)),
        "median_corr_vs_next_channel": float(np.median(r_shift)) if r_shift else None,
        "aligned": bool(ok),
        "verdict": "same trials and channel order" if ok else "MISMATCH: do not combine package L4 with these NWB epochs",
    }


def _l4_for(package: str, probe_index: int) -> dict[str, Any]:
    rows = _l4_rows(package, None) or []
    row = next((r for r in rows if r["probe_index"] == probe_index), None)
    if row is None:
        raise ValueError(f"No L4 row for probe {probe_index} in {package}")
    prof = laminar_profiles(package, probe_index)
    l4 = row["human_L4"] if row.get("human_L4") is not None else row["native_flip_L4"]
    return {
        "l4_channel": l4,
        "l4_source": "human" if row.get("human_L4") is not None else "native vFLIP (website)",
        # Gamma (high band) peaks superficial, alpha/beta deep (spectrolaminar motif).
        "superficial_is_low_channel": prof["high_peak_native"] < prof["low_peak_native"],
        "goodness": row.get("goodness"),
        "notes": row.get("notes"),
    }


@mcp.tool()
def condition_contrast(
    path: str,
    probe_index: int,
    preset: str | None = "omission_vs_standard",
    group_a: dict[str, Any] | None = None,
    group_b: dict[str, Any] | None = None,
    signal: str = "muae",
    window_ms: list[float] = [-200.0, 600.0],
    baseline_ms: list[float] = [-100.0, 0.0],
    bin_ms: float = 5.0,
    package: str | None = None,
    n_permutations: int = 1000,
    cluster_threshold: float = 2.0,
    exclude_channels: list[int] | None = None,
) -> dict[str, Any]:
    """Laminar condition contrast from a local NWB: event-aligned MUAe or LFP for two groups of
    events, depth x time maps, A-B difference and a cluster-based permutation test over
    channels x time (jnwb, Maris & Oostenveld; unpaired, Welch t, FWER-controlled).
    With `package`, depth is shown relative to that session's L4 (human L4 if present, else
    website vFLIP) and a superficial / L4 / deep summary is added; run check_package_alignment
    first. Writes a PNG (Read it), per-channel CSV, epochs NPZ and a receipt.

    Args:
        path: Local .nwb file.
        probe_index: Probe (acquisition probe_<i>).
        preset: "omission_vs_standard" (omitted slots vs. the same slots presented in standard
            sequences: stimulus absent vs. present, a sanity check) or
            "omission_predictable_vs_random" (omissions in predictable A/B sequences vs. in
            random R sequences: both stimulus-free, so a difference reflects expectation).
            Ignored when group_a and group_b are given.
        group_a, group_b: Event filters, keys (ANDed): labels (event_label list, e.g.
            ["p4"]), slots ([2,3,4]), omitted (bool), sequence ("standard"/"omission"),
            conditions (condition_name list, e.g. ["AAAB","BBBA"]), correct (default true),
            orientation, blocks.
        signal: "muae" or "lfp".
        window_ms: Epoch window around the event onset.
        baseline_ms: Baseline subtracted per event and channel.
        bin_ms: Time bin for the map and statistics.
        package: Session package of the same recording, for L4-relative depth.
        n_permutations: Permutations for the cluster test.
        cluster_threshold: |t| cluster-forming threshold.
        exclude_channels: Extra bad channels (1-based) to interpolate; with `package`, the
            channels the website repaired for this recording are always interpolated.
    """
    import jnwb
    import matplotlib.pyplot as plt

    p = _check_nwb(path)
    df, table = cond.load_events(p)
    if group_a and group_b:
        spec_a, spec_b, label = group_a, group_b, "custom"
    else:
        spec_a, spec_b = cond.preset_groups(preset or "", df)
        label = preset
    ev_a, ev_b = cond.select_events(df, spec_a), cond.select_events(df, spec_b)
    if len(ev_a) < 2 or len(ev_b) < 2:
        raise ValueError(f"Too few events: A={len(ev_a)}, B={len(ev_b)}. Check the filters with nwb_conditions.")
    win = (float(window_ms[0]), float(window_ms[1]))
    base = (float(baseline_ms[0]), float(baseline_ms[1]))
    ea = cond.read_epochs(p, ev_a, probe_index=probe_index, signal=signal, window_ms=win)
    eb = cond.read_epochs(p, ev_b, probe_index=probe_index, signal=signal, window_ms=win)
    # Repair the same bad channels the website repaired for this recording (package), plus any
    # the caller names, before averaging or testing.
    bad: list[int] = [int(c) for c in (exclude_channels or [])]
    if package:
        probe = next((q for q in _open_session(package).probes if int(q.get("index", -1)) == probe_index), {})
        bad += [int(c) for c in probe.get("interpolated_channels") or []]
    bad = sorted(set(bad))
    ea.data = cond.interpolate_channels(ea.data, bad)
    eb.data = cond.interpolate_channels(eb.data, bad)
    xa, t = cond.bin_time(cond.baseline(ea, base), ea.times_ms, bin_ms)
    xb, _ = cond.bin_time(cond.baseline(eb, base), eb.times_ms, bin_ms)
    with _quiet():
        res = jnwb.cluster_permutation_test(
            xa, xb, paired=False, threshold=cluster_threshold, n_permutations=int(n_permutations),
            rng=np.random.default_rng(0),
        )
    n_ch = xa.shape[1]
    chans = np.arange(1, n_ch + 1)
    spacing = ea.spacing_um or 40.0
    lam = _l4_for(package, probe_index) if package else None
    sig = np.zeros(xa.shape[1:], dtype=bool)
    clusters = []
    for c in res["clusters"]:
        mask = np.asarray(c["mask"], dtype=bool)
        if c["p_value"] < 0.05:
            sig |= mask
        ch_idx, t_idx = np.where(mask)
        clusters.append({
            "p_value": float(c["p_value"]), "statistic": float(c["statistic"]),
            "sign": "A>B" if c["statistic"] > 0 else "A<B",
            "time_ms": [float(t[t_idx.min()]), float(t[t_idx.max()])],
            "channels": [int(chans[ch_idx.min()]), int(chans[ch_idx.max()])],
        })
    clusters.sort(key=lambda c: c["p_value"])

    ma, mb = xa.mean(axis=0), xb.mean(axis=0)
    diff = ma - mb
    if lam and lam["l4_channel"] is not None:
        # Negative depth = superficial: channels on the superficial side of L4 come out < 0.
        sgn = 1.0 if lam["superficial_is_low_channel"] else -1.0
        depth = sgn * (chans - lam["l4_channel"]) * spacing
        ylab = "depth re L4 (µm, - = superficial)"
    else:
        depth = chans.astype(float)
        ylab = "channel (1-based, NWB physical order)"

    resp = (t >= 0) & (t <= min(win[1], 500))
    per_channel = [
        {"channel": int(c), "depth": float(d), "mean_A": float(ma[i, resp].mean()), "mean_B": float(mb[i, resp].mean()),
         "diff": float(diff[i, resp].mean()), "in_sig_cluster": bool(sig[i].any())}
        for i, (c, d) in enumerate(zip(chans, depth))
    ]
    names = sorted(cond.probe_areas(p))
    area_label = ", ".join(cond.probe_areas(p).get(names[probe_index], ["?"])) if probe_index < len(names) else "?"
    areas = cond.split_area(area_label, n_ch)
    layers = None
    layer_area = None
    if lam and lam["l4_channel"] is not None:
        # Layers only make sense inside the area whose L4 this is (dual-area probes: one half).
        l4c = lam["l4_channel"]
        a_name, a_lo, a_hi = next((a for a in areas if a[1] <= l4c <= a[2]), areas[0])
        layer_area = f"{a_name} (channels {a_lo}-{a_hi})"
        in_area = (chans >= a_lo) & (chans <= a_hi)
        layers = {}
        for nm, sel in (("superficial (< -150 µm)", in_area & (depth < -150)),
                        ("L4 (±150 µm)", in_area & (np.abs(depth) <= 150)),
                        ("deep (> 150 µm)", in_area & (depth > 150))):
            if sel.any():
                layers[nm] = {"n_channels": int(sel.sum()), "mean_A": float(ma[sel][:, resp].mean()),
                              "mean_B": float(mb[sel][:, resp].mean()), "diff": float(diff[sel][:, resp].mean())}

    d = _run_dir("condition_contrast", {
        "path": str(p), "probe_index": probe_index, "preset": preset, "group_a": spec_a, "group_b": spec_b,
        "signal": signal, "window_ms": win, "baseline_ms": base, "bin_ms": bin_ms, "package": package,
        "n_permutations": n_permutations, "cluster_threshold": cluster_threshold, "code": _code_hash()})
    order = np.argsort(depth)
    ext = [t[0], t[-1], depth[order][-1], depth[order][0]]
    vmax = float(np.nanpercentile(np.abs(np.concatenate([ma, mb])), 99)) or 1.0
    dmax = float(np.nanpercentile(np.abs(diff), 99)) or 1.0
    fig, axs = plt.subplots(1, 4, figsize=(18, 6), gridspec_kw={"width_ratios": [1, 1, 1, 0.6]})
    for ax, m, title, lim in ((axs[0], ma, f"A (n={len(xa)})", vmax), (axs[1], mb, f"B (n={len(xb)})", vmax),
                              (axs[2], diff, "A - B (contours: p<0.05 clusters)", dmax)):
        im = ax.imshow(m[order], aspect="auto", extent=ext, cmap="RdBu_r", vmin=-lim, vmax=lim, origin="upper")
        ax.set_title(title)
        ax.axvline(0, color="k", lw=0.8)
        if lam:
            ax.axhline(0, color="k", ls="--", lw=0.8)
        ax.set_xlabel("time from event (ms)")
        fig.colorbar(im, ax=ax, shrink=0.7)
    if sig.any():
        axs[2].contour(t, depth[order], sig[order].astype(float), levels=[0.5], colors="k", linewidths=1.0)
    axs[0].set_ylabel(ylab)
    axs[3].plot(diff[order][:, resp].mean(axis=1), depth[order], color="k")
    axs[3].axvline(0, color="grey", lw=0.8)
    if lam:
        axs[3].axhline(0, color="k", ls="--", lw=0.8)
    axs[3].invert_yaxis()
    if len(areas) > 1:  # dual-area probe: mark the area boundary
        sgn_b = 1.0 if not lam or lam["l4_channel"] is None else (1.0 if lam["superficial_is_low_channel"] else -1.0)
        yb = (areas[0][2] + 0.5) if not lam or lam["l4_channel"] is None else sgn_b * (areas[0][2] + 0.5 - lam["l4_channel"]) * spacing
        for ax in axs:
            ax.axhline(yb, color="m", lw=1.0)
        axs[3].text(axs[3].get_xlim()[0], yb, f" {areas[0][0]} / {areas[1][0]}", color="m", va="bottom", fontsize=8)
    axs[3].set_title(f"mean A-B, 0-{int(min(win[1], 500))} ms")
    fig.suptitle(f"{p.stem} probe {probe_index} {signal} | {label}: A={spec_a} vs B={spec_b}", fontsize=9)
    fig.tight_layout()
    png = d / "contrast.png"
    fig.savefig(png, dpi=110)
    plt.close(fig)
    _write_csv(d / "per_channel.csv", per_channel)
    np.savez_compressed(d / "epochs.npz", A=xa.astype(np.float32), B=xb.astype(np.float32), times_ms=t,
                        channels=chans, depth=depth)
    ea.events.to_csv(d / "events_A.csv", index=False)
    eb.events.to_csv(d / "events_B.csv", index=False)

    def counts(e):
        return e["condition_name"].value_counts().to_dict() if "condition_name" in e else {}

    return {
        "table": table, "signal": signal, "n_A": len(xa), "n_B": len(xb),
        "A_by_condition": counts(ea.events), "B_by_condition": counts(eb.events),
        "laminar_reference": lam, "probe_area": area_label, "layer_summary_area": layer_area,
        "interpolated_channels": bad, "clusters": clusters[:10], "layers": layers,
        "png": str(png), "csv": str(d / "per_channel.csv"), "epochs_npz": str(d / "epochs.npz"),
        "caveat": "Unpaired test across events of one session; small groups (<10) have little power.",
    }


# --------------------------------------------------------------------------- pooled sessions
#
# Each NWB is reduced once to a compact "derived" folder (agent/cache/derived/<session>/):
# L4 per probe computed with the website pipeline straight from the NWB, and baseline-
# corrected, binned MUAe epochs for every slot event (p1-p4, presented or omitted) with labels.
# Pooled analyses then run on these folders, so the 20-50 GB NWBs need not stay on disk.

DERIVED = AGENT_DIR / "cache" / "derived"
DERIVED_VERSION = 3  # v2: LFP PSD + band power; v3: website vFLIP landmarks + channel labels


def _band_peaks(psd: np.ndarray, native: np.ndarray) -> tuple[int, int]:
    """(low-band peak, high-band peak) native channels from a stored PSD, as laminar_profiles."""
    freqs = _psd_freqs(psd)
    rel = psd / np.nanmax(psd, axis=0, keepdims=True)
    low = np.nanmean(rel[:, (freqs >= 10) & (freqs <= 30)], axis=1)
    high = np.nanmean(rel[:, (freqs >= 50) & (freqs <= 150)], axis=1)
    k = np.ones(5) / 5
    low = np.convolve(np.pad(low, 2, mode="edge"), k, mode="valid")
    high = np.convolve(np.pad(high, 2, mode="edge"), k, mode="valid")
    return int(native[int(np.nanargmax(low))]), int(native[int(np.nanargmax(high))])


def _flip_landmarks(r, native: np.ndarray) -> dict[str, Any]:
    """The website vFLIP's own landmarks (VFLIP2Results, vysha-edited vFLIP) as native channels.
    Rows convert with the website's helper (original2._native_from_flip_row), as for L4."""
    o2 = sys.modules["original2"]
    if r is None:
        return {"vflip_ok": False}

    def ch(v):
        try:
            v = float(v)
        except (TypeError, ValueError):
            return None
        return _num(o2._native_from_flip_row(v, native, startrow=0)) if np.isfinite(v) else None

    return {
        "vflip_ok": True,
        "crossover_ch": ch(r.crossoverchannel),
        "alphabeta_peak_ch": ch(r.lowfreqmaxchannel),
        "gamma_peak_ch": ch(r.highfreqmaxchannel),
        "window_proximal_ch": ch(r.proximalchannel),
        "window_distal_ch": ch(r.distalchannel),
        "omega": _num(r.omega),
        "goodness": _num(r.goodnessvalue),
        "orientation": _num(r.orientation),
        "low_band_hz": [_num(r.startinglowfreq), _num(r.endinglowfreq)],
        "high_band_hz": [_num(r.startinghighfreq), _num(r.endinghighfreq)],
    }


def _vflip_on_psd(psd: np.ndarray, intdist_mm: float, omega_cut: float = 6.0):
    """Run the website's vFLIP on a stored PSD exactly as pipeline.attach_psd does."""
    o2 = sys.modules["original2"]
    from vflip2 import VFLIP2

    with _quiet():
        flip = VFLIP2(np.asarray(psd, dtype=float), data_type="psd", intdist=intdist_mm, omega_cut=omega_cut,
                      layer4_thickness=0.2, plot_result=False)
    return o2.effective_flip_results(flip)


def _orient_from_landmarks(pr: dict[str, Any]) -> None:
    """Superficial side from the website vFLIP's gamma vs. alpha/beta peak channels when present
    (gamma peaks superficial); keeps the earlier band-peak estimate for comparison."""
    lm = pr.get("vflip_landmarks") or {}
    g, a = lm.get("gamma_peak_ch"), lm.get("alphabeta_peak_ch")
    pr.setdefault("superficial_is_low_channel_bandpeak", pr.get("superficial_is_low_channel"))
    if g is not None and a is not None and g != a:
        pr["superficial_is_low_channel"] = bool(g < a)
        pr["orientation_source"] = "website vFLIP peaks"
    else:
        pr["orientation_source"] = "band-peak estimate (vFLIP peaks unavailable)"


def _channel_labels(pr: dict[str, Any]) -> pd.DataFrame:
    """One row per channel: area, depth re L4 (negative = superficial), laminar compartment,
    repaired flag, and position relative to the website's vFLIP landmarks."""
    n = int(pr["n_channels"])
    chans = np.arange(1, n + 1)
    lm = pr.get("vflip_landmarks") or {}
    l4 = lm.get("crossover_ch") if lm.get("crossover_ch") is not None else pr.get("native_flip_L4")
    areas = cond.split_area(pr["area"], n)
    area_of = np.array([next((a[0] for a in areas if a[1] <= c <= a[2]), "?") for c in chans], dtype=object)
    bad = set(int(c) for c in pr.get("interpolated_channels") or [])
    rows = []
    if l4 is None:
        l4_area = None
    else:
        l4_area = next((a for a in areas if a[1] <= l4 <= a[2]), areas[0])
    sgn = 1.0 if pr.get("superficial_is_low_channel") else -1.0
    for c, a in zip(chans, area_of):
        depth = None if l4 is None else sgn * (c - l4) * float(pr["spacing_um"])
        if l4 is None:
            comp = "unassigned (no L4)"
        elif not (l4_area[1] <= c <= l4_area[2]):
            comp = f"other area ({a})"
        elif depth < -150:
            comp = "superficial"
        elif depth > 150:
            comp = "deep"
        else:
            comp = "L4"
        rows.append({
            "channel": int(c), "area": a, "depth_re_L4_um": None if depth is None else round(depth, 1),
            "compartment": comp, "interpolated": int(c) in bad,
            "is_L4_channel": l4 is not None and int(round(l4)) == int(c),
            "is_gamma_peak": lm.get("gamma_peak_ch") is not None and int(round(lm["gamma_peak_ch"])) == int(c),
            "is_alphabeta_peak": lm.get("alphabeta_peak_ch") is not None and int(round(lm["alphabeta_peak_ch"])) == int(c),
            "in_vflip_window": (lm.get("window_proximal_ch") is not None and lm.get("window_distal_ch") is not None
                                and min(lm["window_proximal_ch"], lm["window_distal_ch"]) <= c
                                <= max(lm["window_proximal_ch"], lm["window_distal_ch"])),
        })
    return pd.DataFrame(rows)


def backfill_landmarks(session: str | None = None) -> list[dict[str, Any]]:
    """Add the website vFLIP landmarks and channel_labels to derived sessions that lack them,
    from the stored PSD (no NWB needed). The website's contact spacing is not stored in older
    metas, so candidate spacings are tried and the one that reproduces the stored L4 is kept."""
    _b()
    report = []
    for m in sorted(DERIVED.glob("*/meta.json")):
        meta = json.loads(m.read_text(encoding="utf-8"))
        if session and meta["session"] != session:
            continue
        changed = False
        for pr in meta["probes"]:
            psd_path = m.parent / f"probe{pr['probe_index']}_psd.npz"
            if pr.get("vflip_landmarks") or not psd_path.is_file():
                if not psd_path.is_file() and not pr.get("vflip_landmarks"):
                    report.append({"session": meta["session"], "probe": pr["probe_index"],
                                   "status": "no PSD stored (needs re-extraction from the NWB)"})
                continue
            z = np.load(psd_path)
            psd, native = z["psd"], z["native_channels"]
            target = pr.get("native_flip_L4")
            tried = []
            best = None
            for sp in dict.fromkeys([pr.get("website_spacing_um"), pr.get("spacing_um"), 40.0, 25.0, 100.0]):
                if not sp:
                    continue
                r = _vflip_on_psd(psd, float(sp) / 1000.0)
                lm = _flip_landmarks(r, native)
                tried.append((sp, lm.get("crossover_ch")))
                if target is None or (lm.get("crossover_ch") is not None and abs(lm["crossover_ch"] - target) <= 0.5):
                    best = (sp, lm)
                    break
            if best is None:
                sp, lm = tried[0][0], _flip_landmarks(_vflip_on_psd(psd, float(tried[0][0]) / 1000.0), native)
                lm["backfill_warning"] = f"no tried spacing reproduced stored L4 {target}: {tried}"
            else:
                sp, lm = best
            lm["source"] = "backfill from stored PSD"
            lm["website_spacing_um"] = sp
            pr["vflip_landmarks"] = lm
            _orient_from_landmarks(pr)
            _channel_labels(pr).to_csv(m.parent / f"probe{pr['probe_index']}_channel_labels.csv", index=False)
            changed = True
            report.append({"session": meta["session"], "probe": pr["probe_index"], "status": "ok" if best else "warning",
                           "spacing_um_used": sp, "crossover_ch": lm.get("crossover_ch"), "stored_L4": target,
                           "alphabeta_peak_ch": lm.get("alphabeta_peak_ch"), "gamma_peak_ch": lm.get("gamma_peak_ch")})
        if changed:
            m.write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return report


def extract_session(
    path: str | Path,
    *,
    window_ms: tuple[float, float] = (-200.0, 600.0),
    baseline_ms: tuple[float, float] = (-100.0, 0.0),
    bin_ms: float = 5.0,
    signal: str = "muae",
    force: bool = False,
) -> dict[str, Any]:
    """Reduce one NWB to agent/cache/derived/<stem>/ (meta.json, events.csv, probe<i>.npz)."""
    p = _check_nwb(str(path))
    out = DERIVED / p.stem
    meta_path = out / "meta.json"
    if meta_path.is_file() and not force:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("version") == DERIVED_VERSION and meta.get("code") == _code_hash():
            return meta
    b = _b()
    import pipeline  # backend, already on sys.path

    # Analyses only read sessions that have meta.json, which is written last: hide this session
    # while it is being (re)written so no one reads half-written arrays.
    meta_path.unlink(missing_ok=True)
    t0 = time.time()
    with _quiet():
        cache = pipeline.load_session(p)
        exts = b["extract_all_probes"](cache)
    df, table = cond.load_events(p)
    ev = df[df["slot"].notna() & (df.get("correct", 1) == 1)].reset_index(drop=True)
    areas_by_probe = cond.probe_areas(p)
    probe_names = sorted(areas_by_probe)
    out.mkdir(parents=True, exist_ok=True)
    probes = []
    for ext in exts:
        i = ext.probe_index
        both = cache.bundles.get(f"p{i}_both")
        native = np.asarray(both.native_sel, dtype=int)
        lowpk, highpk = _band_peaks(np.asarray(both.subset_psd, dtype=float), native)
        probe_meta = next((q for q in cache.probes if int(q.get("index", -1)) == i), {})
        bad = [int(c) for c in probe_meta.get("interpolated_channels") or []]
        ep = cond.read_epochs(p, ev, probe_index=i, signal=signal, window_ms=window_ms)
        ep.data = cond.interpolate_channels(ep.data, bad)
        x, t = cond.bin_time(cond.baseline(ep, baseline_ms), ep.times_ms, bin_ms)
        np.savez_compressed(out / f"probe{i}.npz", x=x.astype(np.float32), times_ms=t,
                            event_row=ep.rows)
        # v2: whole-session LFP power spectrum (the website's vFLIP input) for spectrolaminar
        # grand averages, and per-event alpha/beta and gamma LFP power for condition contrasts.
        psd = np.asarray(both.subset_psd, dtype=np.float32)
        np.savez_compressed(out / f"probe{i}_psd.npz", psd=psd, freqs=_psd_freqs(psd), native_channels=native)
        bp, tb, brows = cond.band_power_epochs(p, ev, probe_index=i, bad_channels=bad, window_ms=window_ms)
        # Stored as log10(power) in float16: compact, and raw power overflows float16.
        np.savez_compressed(out / f"probe{i}_bandpower.npz", times_ms=tb, event_row=brows, units="log10(uV^2)",
                            **{k: np.log10(np.maximum(v, 1e-12)).astype(np.float16) for k, v in bp.items()})
        area = ", ".join(areas_by_probe.get(probe_names[i], ["?"])) if i < len(probe_names) else ext.area
        # v3: the website's own landmarks for this probe (vFLIP on the full "both" bundle, as the
        # website and the Google Sheet audit compute them) and the audit's other L4 estimates.
        lm = _flip_landmarks(both.full_flip_results, native)
        lm.update({"source": "website pipeline on NWB", "website_spacing_um": float(both.spacing_um),
                   "website_intdist_mm": float(both.intdist_mm)})
        audit = b["build_audit_row"](cache.session_name, ext, human_l4=None)
        audit_l4 = {
            "flip_vysha_crossovers": [_num(v) for v in ext.flip_vysha or []],
            "mua_L4": [_num(v) for v in ext.mua_l4 or []], "csd_L4": [_num(v) for v in ext.csd_l4 or []],
            "final_pipeline_L4_decision": audit.final_pipeline_L4_decision,
        }
        probes.append({
            "probe_index": i, "probe_name": ext.probe_name, "area": area,
            "n_channels": int(x.shape[1]), "spacing_um": ep.spacing_um or float(both.spacing_um),
            "native_flip_L4": _num(ext.native_flip), "split_zig_L4": _num(ext.split_zig),
            "split_zag_L4": _num(ext.split_zag), "goodness": _num(ext.goodness),
            "notes": "; ".join(ext.noisy_notes or []), "low_peak": lowpk, "high_peak": highpk,
            "superficial_is_low_channel": highpk < lowpk, "interpolated_channels": bad,
            "n_events": int(x.shape[0]),
            "bands_hz": cond.BANDS_HZ, "has_psd": True, "has_bandpower": True,
            "vflip_landmarks": lm, "audit_L4": audit_l4,
        })
        _orient_from_landmarks(probes[-1])
        _channel_labels(probes[-1]).to_csv(out / f"probe{i}_channel_labels.csv", index=False)
    ev.to_csv(out / "events.csv", index=False)
    meta = {
        "version": DERIVED_VERSION, "code": _code_hash(), "session": p.stem, "nwb": str(p),
        "nwb_bytes": p.stat().st_size, "table": table, "signal": signal, "window_ms": list(window_ms),
        "baseline_ms": list(baseline_ms), "bin_ms": bin_ms, "n_events": len(ev), "probes": probes,
        "seconds": round(time.time() - t0, 1), "git_sha": _git_sha(),
    }
    meta_path.write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return meta


@mcp.tool()
def nwb_extract_session(path: str, force: bool = False) -> dict[str, Any]:
    """Reduce a local NWB to the agent's derived cache for pooled analyses: L4 per probe from
    the website pipeline (run on the NWB itself, no package needed), band-peak orientation,
    repaired channels, and baseline-corrected 5 ms-binned MUAe epochs (-200..600 ms) for every
    correct p1-p4 event, presented or omitted, with condition labels. After this the NWB can be
    deleted; pooled_condition_contrast uses only the derived files.

    Args:
        path: Local .nwb file.
        force: Recompute even if a current derived copy exists.
    """
    return extract_session(path, force=force)


@mcp.tool()
def derived_backfill_landmarks(session: str | None = None) -> dict[str, Any]:
    """Add the website vFLIP's landmarks (crossover, alpha/beta and gamma peak channels, window,
    omega, bands) and per-channel layer labels to derived sessions that lack them, from each
    probe's stored LFP power spectrum (no NWB needed). Reports any probe whose stored L4 could
    not be reproduced, and sessions without a stored spectrum (need re-extraction).

    Args:
        session: Optional session stem; default all.
    """
    rows = backfill_landmarks(session)
    return {"n": len(rows), "rows": rows}


@mcp.tool()
def derived_sessions() -> dict[str, Any]:
    """Sessions already reduced for pooled analyses, with per-probe L4, area, goodness, notes."""
    rows = []
    for m in sorted(DERIVED.glob("*/meta.json")):
        meta = json.loads(m.read_text(encoding="utf-8"))
        for pr in meta["probes"]:
            lm = pr.get("vflip_landmarks") or {}
            rows.append({"session": meta["session"], **{k: pr.get(k) for k in (
                "probe_index", "area", "native_flip_L4", "goodness", "notes", "superficial_is_low_channel",
                "orientation_source", "n_events")},
                "alphabeta_peak_ch": lm.get("alphabeta_peak_ch"), "gamma_peak_ch": lm.get("gamma_peak_ch"),
                "omega": lm.get("omega"), "has_lfp_features": bool(pr.get("has_psd"))})
    return {"n_sessions": len({r["session"] for r in rows}), "probes": rows}


def _depth_profile(pr: dict[str, Any]) -> tuple[np.ndarray, np.ndarray] | None:
    """(channel indices 0-based, depth re L4 in µm, negative = superficial) for the L4's area."""
    l4 = pr.get("native_flip_L4")
    if l4 is None:
        return None
    n = pr["n_channels"]
    chans = np.arange(1, n + 1)
    a_name, lo, hi = next((a for a in cond.split_area(pr["area"], n) if a[1] <= l4 <= a[2]),
                          cond.split_area(pr["area"], n)[0])
    sel = (chans >= lo) & (chans <= hi)
    sgn = 1.0 if pr["superficial_is_low_channel"] else -1.0
    depth = sgn * (chans - l4) * pr["spacing_um"]
    return np.where(sel)[0], depth[sel]


@mcp.tool()
def pooled_condition_contrast(
    preset: str | None = "omission_predictable_vs_random",
    group_a: dict[str, Any] | None = None,
    group_b: dict[str, Any] | None = None,
    sessions: list[str] | None = None,
    area_contains: str | None = None,
    depth_range_um: list[float] = [-800.0, 800.0],
    depth_step_um: float = 40.0,
    min_goodness: float = 0.15,
    n_permutations: int = 1000,
    cluster_threshold: float = 2.0,
    pooled_group_names: list[str] | None = None,
) -> dict[str, Any]:
    """Cross-session laminar condition contrast on the derived cache (nwb_extract_session).
    Every probe's MUAe is put on a common depth grid relative to its own L4 (website vFLIP,
    within the L4's area; negative = superficial), events are pooled, and a cluster permutation
    test runs with labels shuffled only within each session-probe (jnwb 'within_group'), so
    session differences cannot create the effect. A session-level check is added: the per-probe
    A-B in superficial / L4 / deep compartments and how many probes agree in sign (sign test).
    Writes a PNG (Read it), CSVs and a receipt.

    Args:
        preset: "omission_predictable_vs_random" (default) or "omission_vs_standard"; ignored
            when group_a and group_b are given (same filter keys as condition_contrast).
        sessions: Session stems to include (default: all derived sessions).
        area_contains: Keep probes whose area label contains this text (e.g. "V1", "PFC").
        depth_range_um: Depth window re L4 for the common grid.
        depth_step_um: Grid step.
        min_goodness: Skip probes whose |vFLIP goodness| is below this (or vFLIP failed).
        n_permutations, cluster_threshold: Cluster test settings.
        pooled_group_names: Optional [name A, name B] for figure labels.
    """
    import jnwb
    import matplotlib.pyplot as plt
    from scipy.stats import binomtest

    grid = np.arange(depth_range_um[0], depth_range_um[1] + 1e-9, depth_step_um)
    XA, XB, GA, GB, used, skipped, per_probe = [], [], [], [], [], [], []
    t = None
    for m in sorted(DERIVED.glob("*/meta.json")):
        meta = json.loads(m.read_text(encoding="utf-8"))
        if sessions and meta["session"] not in sessions:
            continue
        events = pd.read_csv(m.parent / "events.csv")
        for col in ("omitted",):
            events[col] = events[col].astype(bool)
        if group_a and group_b:
            spec_a, spec_b = group_a, group_b
        else:
            spec_a, spec_b = cond.preset_groups(preset or "", events)
        for pr in meta["probes"]:
            tag = f"{meta['session']}:p{pr['probe_index']} ({pr['area']})"
            if area_contains and area_contains.lower() not in str(pr["area"]).lower():
                continue
            # vFLIP goodness is signed by motif orientation; its size is the fit quality.
            if pr.get("goodness") is None or abs(pr["goodness"]) < min_goodness:
                skipped.append({"probe": tag, "reason": f"vFLIP goodness {pr.get('goodness')}"})
                continue
            prof = _depth_profile(pr)
            if prof is None:
                skipped.append({"probe": tag, "reason": "no L4"})
                continue
            rows, depth = prof
            # Allow one grid step of edge extrapolation; more means the area is too short for the
            # depth x time cluster test, but the probe still counts in the per-compartment sign test.
            full = not (depth.min() > grid[0] + depth_step_um or depth.max() < grid[-1] - depth_step_um)
            z = np.load(m.parent / f"probe{pr['probe_index']}.npz")
            x, t = z["x"], z["times_ms"]
            ev = events.iloc[z["event_row"]] if "event_row" in z.files else events
            ia = np.where(ev.index.isin(cond.select_events(ev, spec_a).index))[0]
            ib = np.where(ev.index.isin(cond.select_events(ev, spec_b).index))[0]
            if len(ia) < 1 or len(ib) < 1:
                skipped.append({"probe": tag, "reason": f"A={len(ia)}, B={len(ib)} events"})
                continue
            resp = (t >= 0) & (t <= 500)
            dch = x[ia][:, rows].mean(0) - x[ib][:, rows].mean(0)  # (channels in area, time)

            def comp(sel):
                return float(dch[sel][:, resp].mean()) if sel.any() else None

            row = {
                "probe": tag, "n_A": len(ia), "n_B": len(ib), "L4": pr["native_flip_L4"], "goodness": pr["goodness"],
                "coverage_um": f"{depth.min():.0f} to {depth.max():.0f}", "in_cluster_test": full,
                "superficial": comp(depth < -150), "L4_zone": comp(np.abs(depth) <= 150), "deep": comp(depth > 150),
            }
            per_probe.append(row)
            if not full:
                skipped.append({"probe": tag, "reason": f"cluster test only: area covers {depth.min():.0f}.."
                                                        f"{depth.max():.0f} µm re L4, not the full grid "
                                                        f"(still in the compartment sign test)"})
                continue
            order = np.argsort(depth)
            xs = x[:, rows[order], :]
            dsorted = depth[order]
            # Interpolate every event's depth profile onto the grid: (events, grid, time).
            xg = np.empty((x.shape[0], len(grid), x.shape[2]), dtype=np.float32)
            for k in range(len(grid)):
                j = np.searchsorted(dsorted, grid[k])
                j = min(max(j, 1), len(dsorted) - 1)
                w = (grid[k] - dsorted[j - 1]) / (dsorted[j] - dsorted[j - 1])
                xg[:, k, :] = (1 - w) * xs[:, j - 1, :] + w * xs[:, j, :]
            gid = len(used)
            XA.append(xg[ia]); XB.append(xg[ib])
            GA += [gid] * len(ia); GB += [gid] * len(ib)
            used.append(tag)
    if len(per_probe) < 2:
        raise ValueError(f"Need at least 2 usable probes; got {len(per_probe)}. Skipped: {skipped}")
    if len(used) >= 1:
        xa, xb = np.concatenate(XA), np.concatenate(XB)
        with _quiet():
            res = jnwb.cluster_permutation_test(
                xa, xb, paired=False, groups=(np.array(GA), np.array(GB)), scheme="within_group",
                threshold=cluster_threshold, n_permutations=int(n_permutations), rng=np.random.default_rng(0))
    else:
        xa = xb = np.zeros((1, len(grid), len(t)), dtype=np.float32)
        res = {"clusters": []}
    sig = np.zeros(xa.shape[1:], dtype=bool)
    clusters = []
    for c in res["clusters"]:
        mask = np.asarray(c["mask"], dtype=bool)
        if c["p_value"] < 0.05:
            sig |= mask
        gi, ti = np.where(mask)
        clusters.append({"p_value": float(c["p_value"]), "statistic": float(c["statistic"]),
                         "sign": "A>B" if c["statistic"] > 0 else "A<B",
                         "time_ms": [float(t[ti.min()]), float(t[ti.max()])],
                         "depth_um": [float(grid[gi.min()]), float(grid[gi.max()])]})
    clusters.sort(key=lambda c: c["p_value"])
    consistency = {}
    for comp in ("superficial", "L4_zone", "deep"):
        vals = np.array([r[comp] for r in per_probe if r[comp] is not None])
        npos = int((vals > 0).sum())
        consistency[comp] = {"n_probes": len(vals), "n_A_gt_B": npos,
                             "median_diff": float(np.median(vals)) if len(vals) else None,
                             "sign_test_p": float(binomtest(npos, len(vals), 0.5).pvalue) if len(vals) else None}
    label = "custom" if (group_a and group_b) else preset
    d = _run_dir("pooled_condition_contrast", {
        "preset": preset, "group_a": group_a, "group_b": group_b, "sessions": sessions, "area_contains": area_contains,
        "depth_range_um": depth_range_um, "depth_step_um": depth_step_um, "min_goodness": min_goodness,
        "n_permutations": n_permutations, "cluster_threshold": cluster_threshold, "probes_used": used,
        "code": _code_hash()})
    ma, mb = xa.mean(0), xb.mean(0)
    diff = ma - mb
    ext = [t[0], t[-1], grid[-1], grid[0]]
    vmax = float(np.nanpercentile(np.abs(np.concatenate([ma, mb])), 99)) or 1.0
    dmax = float(np.nanpercentile(np.abs(diff), 99)) or 1.0
    fig, axs = plt.subplots(1, 4, figsize=(18, 6), gridspec_kw={"width_ratios": [1, 1, 1, 0.8]})
    names_ab = pooled_group_names or ("A", "B")
    for ax, mm, title, lim in ((axs[0], ma, f"(a) A: {names_ab[0]} (n={len(xa)} events)", vmax),
                               (axs[1], mb, f"(b) B: {names_ab[1]} (n={len(xb)} events)", vmax),
                               (axs[2], diff, "(c) A - B; black contours = clusters p<0.05", dmax)):
        im = ax.imshow(mm, aspect="auto", extent=ext, cmap="RdBu_r", vmin=-lim, vmax=lim, origin="upper")
        ax.axvline(0, color="k", lw=0.8)
        ax.axhline(0, color="k", ls="--", lw=0.8)
        ax.set_title(title, fontsize=9)
        ax.set_xlabel("time from event onset (ms)")
        cb = fig.colorbar(im, ax=ax, shrink=0.7)
        cb.set_label("MUAe, baseline-subtracted (NWB units)")
    if sig.any():
        axs[2].contour(t, grid, sig.astype(float), levels=[0.5], colors="k", linewidths=1.0)
    axs[0].set_ylabel("depth relative to L4 (µm; negative = superficial)")
    comps = ["superficial", "L4_zone", "deep"]
    for k, comp in enumerate(comps):
        vals = [r[comp] for r in per_probe if r[comp] is not None]
        if not vals:
            continue
        axs[3].scatter(np.full(len(vals), k) + np.random.default_rng(k).uniform(-0.15, 0.15, len(vals)), vals,
                       s=18, color="k", alpha=0.7)
        axs[3].hlines(np.median(vals), k - 0.3, k + 0.3, color="r")
    axs[3].axhline(0, color="grey", lw=0.8)
    axs[3].set_xticks(range(3), ["superficial" + chr(10) + "(< -150 µm)", "L4 zone" + chr(10) + "(±150 µm)", "deep" + chr(10) + "(> 150 µm)"])
    axs[3].set_ylabel("mean A - B, 0-500 ms (NWB units)")
    axs[3].set_title("(d) per probe (dots), median (red)", fontsize=9)
    fig.suptitle(f"Pooled {label}: maps (a-c) from {len(used)} full-coverage probes; "
                 f"panel (d) from {len(per_probe)} probes in {len({r['probe'].split(':')[0] for r in per_probe})} sessions",
                 fontsize=10)
    fig.tight_layout()
    png = d / "pooled_contrast.png"
    fig.savefig(png, dpi=110)
    plt.close(fig)
    _write_csv(d / "per_probe.csv", per_probe)
    _write_csv(d / "skipped.csv", skipped)
    return {"n_probes": len(used), "n_probes_sign_test": len(per_probe),
            "n_sessions": len({u.split(':')[0] for u in used}),
            "n_sessions_sign_test": len({r["probe"].split(':')[0] for r in per_probe}),
            "n_A": len(xa) if used else 0, "n_B": len(xb) if used else 0,
            "clusters": clusters[:10], "session_level_consistency": consistency, "per_probe": per_probe,
            "skipped": skipped, "png": str(png), "csv": str(d / "per_probe.csv")}


if __name__ == "__main__":
    # Import the scientific stack before the stdio transport starts. On Windows, loading
    # scipy's BLAS DLL from a tool call (while the transport's stdin thread is blocked in a
    # read) deadlocks, so lazy imports would hang the first tool call forever. Costs ~15 s
    # at startup (measured warm).
    _b()
    import jnwb  # noqa: F401

    if _b()["session_store"]._use_s3():
        _s3()  # build the S3 client (botocore imports, endpoint data) before serving too

    mcp.run()
