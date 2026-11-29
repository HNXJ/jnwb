"""Per-area laminar omission report in the layout of the lab's TEBA spectrolaminar report.

    uv run --no-project --python 3.12 python agent/omission_report.py [--interim] [--min-entries 2]

Uses the agent's derived cache (agent/cache/derived, built by process_nwbs.py). For every brain
area: (A) spectrolaminar grand average aligned to each probe's vFLIP crossover (L4), as in the TEBA
report; (B) omission responses by depth (MUAe) for omissions in predictable vs. random sequences;
(C) layer time courses for MUAe, alpha/beta (10-19 Hz) and gamma (75-150 Hz) LFP power, with
presented stimuli at the same slots as a reference. A summary page and per-area statistics
(probe-level sign tests) come first. Output: agent/outputs/<time>_omission_report/ (HTML, PDF,
CSVs of every table).
"""

from __future__ import annotations

import argparse
import json
import site
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

AGENT = Path(__file__).resolve().parent
for path in [AGENT / ".venv" / "Lib" / "site-packages", *(AGENT / ".venv" / "lib").glob("python3*/site-packages"), AGENT / ".deps"]:
    if path.is_dir():
        site.addsitedir(str(path))
sys.path.insert(0, str(AGENT))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.stats import binomtest  # noqa: E402

import conditions as cond  # noqa: E402
from make_report import esc, export_pdf, img_html, parse_session, table_html  # noqa: E402

DERIVED = AGENT / "cache" / "derived"
OUTPUTS = AGENT / "outputs"
GRID = np.arange(-1000.0, 1000.0 + 1e-9, 25.0)  # depth re L4, µm (TEBA grid)
COMPARTMENTS = {"superficial": (-np.inf, -150.0), "L4": (-150.0, 150.0), "deep": (150.0, np.inf)}
PRED = ["AAAX", "AAXB", "AXAB", "BBBX", "BBXA", "BXBA"]
RAND = ["RRRX", "RRXR", "RXRR"]
STANDARD = ["AAAB", "BBBA", "RRRR"]
AB_BAND = (10.0, 19.0)
G_BAND = (75.0, 150.0)
GROUP_STYLE = {"pred": ("omission, predictable", "#c0392b"), "rand": ("omission, random", "#2471a3"),
               "pres": ("presented, standard (same slots)", "#7f8c8d")}


def passes_teba(lm: dict) -> tuple[bool, str]:
    om, g = lm.get("omega"), lm.get("goodness")
    if om is None or om < 0:
        return False, "vFLIP found no motif"
    if om > 12:
        return True, "omega > 12"
    if om > 6 and g is not None and abs(g) > 0.5:
        return True, "6 < omega <= 12 with |G| > 0.5"
    return False, f"omega {om:.1f}, |G| {abs(g or 0):.2f}"


def entry_geometry(pr: dict) -> dict | None:
    """Channels of the area containing L4, their depth re L4 (negative = superficial), area name."""
    lm = pr.get("vflip_landmarks") or {}
    l4 = lm.get("crossover_ch", pr.get("native_flip_L4"))
    if l4 is None:
        return None
    n = int(pr["n_channels"])
    areas = cond.split_area(pr["area"], n)
    name, lo, hi = next((a for a in areas if a[1] <= l4 <= a[2]), areas[0])
    chans = np.arange(lo, hi + 1)
    sgn = 1.0 if pr["superficial_is_low_channel"] else -1.0
    depth = sgn * (chans - l4) * float(pr["spacing_um"])
    order = np.argsort(depth)
    return {"area": name.replace(" ", ""), "rows": chans[order] - 1, "depth": depth[order], "l4": l4}


def to_grid(values: np.ndarray, depth: np.ndarray) -> np.ndarray:
    """Interpolate (..., channels) onto GRID along the last axis; NaN outside the covered depths."""
    out = np.full(values.shape[:-1] + (len(GRID),), np.nan, dtype=float)
    inside = (GRID >= depth[0]) & (GRID <= depth[-1])
    flat = values.reshape(-1, values.shape[-1])
    o = out.reshape(-1, len(GRID))
    for k in range(flat.shape[0]):
        o[k, inside] = np.interp(GRID[inside], depth, flat[k])
    return out


def event_groups(ev: pd.DataFrame) -> dict[str, np.ndarray]:
    om = ev["omitted"].astype(bool).to_numpy()
    cnd = ev["condition_name"].astype(str).to_numpy()
    slots = sorted(ev.loc[om, "slot"].dropna().astype(int).unique())
    pres = (~om) & ev["slot"].isin(slots).to_numpy() & np.isin(cnd, STANDARD)
    return {"pred": np.where(om & np.isin(cnd, PRED))[0], "rand": np.where(om & np.isin(cnd, RAND))[0],
            "pres": np.where(pres)[0]}


def load_entry(sdir: Path, meta: dict, pr: dict) -> dict | None:
    geo = entry_geometry(pr)
    if geo is None:
        return None
    i = pr["probe_index"]
    ev_all = pd.read_csv(sdir / "events.csv")
    rows, depth = geo["rows"], geo["depth"]
    e = {"session": meta["session"], "probe": i, "label": f"{meta['session']}:p{i}", **geo,
         "omega": pr["vflip_landmarks"].get("omega"), "goodness": pr["vflip_landmarks"].get("goodness")}
    # Spectrolaminar: relative power (each frequency divided by its max over the area's channels).
    z = np.load(sdir / f"probe{i}_psd.npz")
    psd = np.asarray(z["psd"], dtype=float)[rows]  # (channels, freqs) in depth order
    freqs = np.asarray(z["freqs"], dtype=float)
    rel = psd / np.nanmax(psd, axis=0, keepdims=True)
    e["freqs"] = freqs
    e["relpow"] = to_grid(rel.T, depth)  # (freqs, grid)
    for nm, (lo, hi) in (("ab_prof", AB_BAND), ("g_prof", G_BAND)):
        m = (freqs >= lo) & (freqs <= hi)
        e[nm] = to_grid(rel[:, m].mean(axis=1), depth)
    # MUAe (events x channels x time), baseline-subtracted at extraction.
    zm = np.load(sdir / f"probe{i}.npz")
    ev = ev_all.iloc[zm["event_row"]].reset_index(drop=True)
    groups = event_groups(ev)
    x = zm["x"]
    e["t_mua"] = zm["times_ms"]
    e["n"] = {k: len(v) for k, v in groups.items()}
    e["mua"] = {k: to_grid(np.moveaxis(x[v][:, rows, :].mean(axis=0), 0, -1), depth) if len(v) else None
                for k, v in groups.items()}  # (time, grid)
    # LFP band power: log10 power -> dB re -200..0 ms baseline, per event, then mean.
    zb = np.load(sdir / f"probe{i}_bandpower.npz")
    evb = ev_all.iloc[zb["event_row"]].reset_index(drop=True)
    gb = event_groups(evb)
    tb = zb["times_ms"]
    base = tb < 0
    e["t_bp"] = tb
    for band in ("alphabeta", "gamma"):
        lp = zb[band].astype(np.float32)[:, rows, :]
        db = 10.0 * (lp - lp[:, :, base].mean(axis=2, keepdims=True))
        e[band] = {k: to_grid(np.moveaxis(db[v].mean(axis=0), 0, -1), depth) if len(v) else None
                   for k, v in gb.items()}
    return e


def comp_mean(arr_tg: np.ndarray, t: np.ndarray, comp: str, win=(0.0, 500.0)) -> float:
    lo, hi = COMPARTMENTS[comp]
    sel = (GRID > lo) & (GRID <= hi)
    tm = (t >= win[0]) & (t <= win[1])
    return float(np.nanmean(arr_tg[np.ix_(tm, sel)]))


def _smooth(y: np.ndarray, t: np.ndarray, ms: float) -> np.ndarray:
    k = max(1, int(round(ms / float(np.median(np.diff(t))))))
    if k <= 1:
        return y
    ker = np.ones(k) / k
    return np.convolve(np.pad(y, k // 2, mode="edge"), ker, mode="valid")[: len(y)]


def area_figure(area: str, ents: list[dict], out: Path, fig_no: int) -> Path:
    n = len(ents)
    fig = plt.figure(figsize=(20, 25))
    gs = fig.add_gridspec(5, 12, height_ratios=[1.1, 1.1, 0.8, 0.8, 0.8], hspace=0.55, wspace=2.6)
    keep = np.sum([np.isfinite(e["ab_prof"]) for e in ents], axis=0) >= max(1, n / 2)  # >= half the entries
    ext_d = (GRID[keep][0], GRID[keep][-1])

    def cbar(im, ax, label):
        cb = fig.colorbar(im, ax=ax, fraction=0.05, pad=0.03)
        cb.set_label(label, fontsize=8)
        cb.ax.tick_params(labelsize=7)

    # (a, b) spectrolaminar, as in the TEBA report
    freqs = ents[0]["freqs"]
    rel = np.nanmean([e["relpow"] for e in ents], axis=0)[:, keep]
    ax = fig.add_subplot(gs[0, 0:6])
    im = ax.imshow(rel.T, aspect="auto", origin="lower", cmap="viridis", extent=[freqs[0], freqs[-1], *ext_d])
    ax.axhline(0, color="w", ls="--", lw=0.8)
    ax.invert_yaxis()
    ax.set_xlabel("frequency (Hz)")
    ax.set_ylabel("depth from crossover (µm; negative = superficial)")
    ax.set_title(f"(a) {area}: LFP relative power, {n} entries")
    cbar(im, ax, "relative power (max over channels = 1)")
    ax = fig.add_subplot(gs[0, 6:12])
    for nm, col, lab in (("ab_prof", "#27ae60", "alpha/beta 10-19 Hz"), ("g_prof", "#e67e22", "gamma 75-150 Hz")):
        a = np.array([e[nm] for e in ents])[:, keep]
        mu, se = np.nanmean(a, 0), np.nanstd(a, 0) / np.sqrt(np.sum(np.isfinite(a), 0))
        ax.plot(mu, GRID[keep], color=col, label=lab)
        ax.fill_betweenx(GRID[keep], mu - se, mu + se, color=col, alpha=0.25)
    ax.axhline(0, color="k", ls=":", lw=0.8)
    ax.invert_yaxis()
    ax.set_xlabel("relative power (max over channels = 1)")
    ax.set_ylabel("depth from crossover (µm)")
    ax.set_title("(b) band relative power, mean ± s.e.m. across entries")
    ax.legend(fontsize=8, loc="lower right")

    # (c-e) MUAe omission maps, (f) per-entry compartment differences
    t = ents[0]["t_mua"]
    maps = {}
    for k in ("pred", "rand"):
        stack = [e["mua"][k] for e in ents if e["mua"][k] is not None]
        maps[k] = np.nanmean(stack, axis=0)[:, keep] if stack else None
    have = [m for m in maps.values() if m is not None]
    lim = float(np.nanpercentile(np.abs(np.concatenate(have)), 99)) if have else 1.0
    for c0, k, title in ((0, "pred", "(c) MUAe: omission, predictable sequence"),
                         (3, "rand", "(d) MUAe: omission, random sequence")):
        ax = fig.add_subplot(gs[1, c0:c0 + 3])
        if maps[k] is not None:
            im = ax.imshow(maps[k].T, aspect="auto", origin="lower", cmap="RdBu_r", vmin=-lim, vmax=lim,
                           extent=[t[0], t[-1], *ext_d])
            cbar(im, ax, "MUAe (baseline-subtracted)")
        ax.axvline(0, color="k", lw=0.7)
        ax.axhline(0, color="k", ls="--", lw=0.7)
        ax.invert_yaxis()
        ax.set_title(title, fontsize=9)
        ax.set_xlabel("time from omitted-stimulus onset (ms)", fontsize=8)
        ax.set_ylabel("depth from crossover (µm)", fontsize=8)
    ax = fig.add_subplot(gs[1, 6:9])
    if maps["pred"] is not None and maps["rand"] is not None:
        d = maps["pred"] - maps["rand"]
        dl = float(np.nanpercentile(np.abs(d), 99)) or 1.0
        im = ax.imshow(d.T, aspect="auto", origin="lower", cmap="RdBu_r", vmin=-dl, vmax=dl, extent=[t[0], t[-1], *ext_d])
        cbar(im, ax, "Δ MUAe (predictable − random)")
    ax.axvline(0, color="k", lw=0.7)
    ax.axhline(0, color="k", ls="--", lw=0.7)
    ax.invert_yaxis()
    ax.set_title("(e) predictable − random", fontsize=9)
    ax.set_xlabel("time from omitted-stimulus onset (ms)", fontsize=8)
    ax.set_ylabel("depth from crossover (µm)", fontsize=8)
    ax = fig.add_subplot(gs[1, 9:12])
    for j, comp in enumerate(COMPARTMENTS):
        vals = [comp_mean(e["mua"]["pred"] - e["mua"]["rand"], t, comp) for e in ents
                if e["mua"]["pred"] is not None and e["mua"]["rand"] is not None]
        vals = [v for v in vals if np.isfinite(v)]
        ax.scatter(np.full(len(vals), j) + np.random.default_rng(j).uniform(-0.15, 0.15, len(vals)), vals, s=16, c="k")
        if vals:
            ax.hlines(np.median(vals), j - 0.3, j + 0.3, color="r")
    ax.axhline(0, color="grey", lw=0.8)
    ax.set_xticks(range(3), ["superficial", "L4", "deep"], fontsize=8)
    ax.set_ylabel("Δ MUAe, mean 0-500 ms", fontsize=8)
    ax.set_title("(f) predictable − random, per entry\n(dots) and median (red)", fontsize=9)

    # (g-i) layer time courses: one row per measure, one column per compartment
    rows = (("mua", "t_mua", 25.0, "MUAe (baseline-subtracted)", "g", "MUAe"),
            ("alphabeta", "t_bp", 0.0, "power (dB re baseline)", "h", "alpha/beta 10-19 Hz LFP power"),
            ("gamma", "t_bp", 0.0, "power (dB re baseline)", "i", "gamma 75-150 Hz LFP power"))
    for r, (key, tkey, sm, ylab, letter, mname) in enumerate(rows, start=2):
        tt = ents[0][tkey]
        for j, comp in enumerate(COMPARTMENTS):
            ax = fig.add_subplot(gs[r, 4 * j:4 * j + 4])
            lo, hi = COMPARTMENTS[comp]
            sel = (GRID > lo) & (GRID <= hi)
            for g, (glab, gc) in GROUP_STYLE.items():
                tr = [np.nanmean(e[key][g][:, sel], axis=1) for e in ents if e[key][g] is not None]
                if not tr:
                    continue
                tr = np.array([_smooth(x, tt, sm) for x in tr])
                mu, se = np.nanmean(tr, 0), np.nanstd(tr, 0) / np.sqrt(np.sum(np.isfinite(tr), 0))
                ax.plot(tt, mu, color=gc, lw=1.3, label=glab)
                ax.fill_between(tt, mu - se, mu + se, color=gc, alpha=0.2)
            ax.axvline(0, color="k", lw=0.6)
            ax.axhline(0, color="grey", lw=0.5)
            ax.set_title(f"({letter}{j + 1}) {mname}, {comp}", fontsize=9)
            ax.set_xlabel("time from omitted-stimulus onset (ms)", fontsize=8)
            ax.set_ylabel(ylab, fontsize=8)
            ax.tick_params(labelsize=7)
            if r == 2 and j == 2:
                ax.legend(fontsize=7, loc="upper right")
    fig.suptitle(f"Figure {fig_no}. {area}: laminar omission responses ({n} entries)", fontsize=13, y=0.93)
    png = out / f"area_{area.replace('/', '-')}.png"
    fig.savefig(png, dpi=85, bbox_inches="tight")
    plt.close(fig)
    return png


def area_stats(ents: list[dict]) -> pd.DataFrame:
    rows = []
    for key, tkey, lab in (("mua", "t_mua", "MUAe"), ("alphabeta", "t_bp", "alpha/beta power"),
                           ("gamma", "t_bp", "gamma power")):
        for comp in COMPARTMENTS:
            vals = []
            for e in ents:
                a, b = e[key]["pred"], e[key]["rand"]
                if a is None or b is None:
                    continue
                v = comp_mean(a - b, e[tkey], comp)
                if np.isfinite(v):
                    vals.append(v)
            npos = int(np.sum(np.array(vals) > 0))
            rows.append({"Measure": lab, "Compartment": comp, "Entries": len(vals), "Predictable > random": npos,
                         "Median difference (0-500 ms)": round(float(np.median(vals)), 4) if vals else None,
                         "Sign test p": round(float(binomtest(npos, len(vals), 0.5).pvalue), 4) if vals else None})
    return pd.DataFrame(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--interim", action="store_true")
    ap.add_argument("--min-entries", type=int, default=2, help="Areas with fewer passing entries are listed, not plotted")
    ap.add_argument("--no-pdf", action="store_true")
    args = ap.parse_args()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = OUTPUTS / f"{stamp}_omission_report"
    out.mkdir(parents=True, exist_ok=True)

    inventory, by_area = [], defaultdict(list)
    sessions = sorted(DERIVED.glob("*/meta.json"))
    for mpath in sessions:
        meta = json.loads(mpath.read_text(encoding="utf-8"))
        for pr in meta["probes"]:
            lm = pr.get("vflip_landmarks")
            row = {"Session": meta["session"], "Probe": pr["probe_index"], "Area label (NWB)": pr["area"]}
            if not lm or not pr.get("has_bandpower"):
                row.update({"Included": "no", "Reason": "LFP features / landmarks not extracted yet (second download pending)"})
                inventory.append(row)
                continue
            ok, why = passes_teba(lm)
            geo = entry_geometry(pr)
            om = lm.get("omega")
            row.update({"L4 (crossover ch)": lm.get("crossover_ch"),
                        "omega": "no motif" if om is None or om < 0 else round(om, 2),
                        "goodness": None if lm.get("goodness") is None else round(lm["goodness"], 3),
                        "Area of L4": geo["area"] if geo else "", "Included": "yes" if ok else "no", "Reason": why})
            inventory.append(row)
            if ok:
                e = load_entry(mpath.parent, meta, pr)
                if e is not None:
                    by_area[e["area"]].append(e)
    inv = pd.DataFrame(inventory)
    areas = sorted(by_area, key=lambda a: -len(by_area[a]))
    plotted = [a for a in areas if len(by_area[a]) >= args.min_entries]

    parts, tno, fno = [], 0, 0
    n_inc = int((inv["Included"] == "yes").sum())
    pending = int(inv["Reason"].astype(str).str.startswith("LFP features").sum())
    summary = [
        f"Coverage: {len(sessions)} omission sessions ({', '.join(sorted({parse_session(s.parent.name)[0] for s in sessions}))}), "
        f"{len(inv)} probes" + (f"; {pending} probes still await LFP features." if pending else "."),
        f"Inclusion: vFLIP (the Spectrolaminar tool's vysha-edited vFLIP2) omega > 12, or 6 < omega <= 12 with |G| > 0.5, "
        f"as in the TEBA report: {n_inc} probe entries pass.",
        "Entries per area (area of the L4 half on dual-area probes): " + ", ".join(f"{a} {len(by_area[a])}" for a in areas) + ".",
        "Alignment: each entry's depth is relative to its own crossover (0 µm), superficial up (negative), "
        "from the vFLIP gamma vs. alpha/beta peaks; interpolated to 25 µm; depths shown where at least half the entries have data.",
        "Contrast: omitted stimuli in predictable sequences (AAAX, AAXB, AXAB, BBBX, BBXA, BXBA) vs. omitted stimuli in "
        "random sequences (RRRX, RRXR, RXRR); presented stimuli at the same slots in standard sequences (AAAB, BBBA, RRRR) "
        "are drawn as a grey reference. Correct trials only.",
    ]
    parts.append("<h2>Summary</h2><ul>" + "".join(f"<li>{esc(s)}</li>" for s in summary) + "</ul>")
    stats_all = []
    for a in plotted:
        st = area_stats(by_area[a])
        st.insert(0, "Area", a)
        stats_all.append(st)
    if stats_all:
        tno += 1
        sa = pd.concat(stats_all)
        parts.append(table_html(sa, "Predictable vs. random omissions per area, compartment and measure: each entry's "
                                    "mean difference over 0-500 ms after the omitted-stimulus onset; sign test across entries.", tno))
        sa.to_csv(out / "area_stats.csv", index=False)
    if [a for a in areas if a not in plotted]:
        parts.append("<p>Areas with fewer than "
                     f"{args.min_entries} passing entries (not plotted): "
                     + esc(", ".join(f"{a} ({len(by_area[a])})" for a in areas if a not in plotted)) + ".</p>")
    for a in plotted:
        fno += 1
        ents = by_area[a]
        png = area_figure(a, ents, out, fno)
        n_ev = {g: sum(e["n"][g] for e in ents) for g in ("pred", "rand", "pres")}
        cap = (f"Laminar omission responses in {a}, grand average of the {len(ents)} probe entries that pass vFLIP's "
               f"omega criteria (sessions: {', '.join(sorted({e['session'] for e in ents}))}). (a) LFP relative power "
               "(each frequency divided by its maximum across the area's channels, whole-session spectrum) by depth "
               "from the vFLIP crossover; (b) alpha/beta (10-19 Hz) and gamma (75-150 Hz) band relative power, mean ± "
               "s.e.m. across entries. (c, d) MUAe (baseline −100 to 0 ms subtracted) after omitted stimuli in "
               f"predictable ({n_ev['pred']} events) and random ({n_ev['rand']} events) sequences; (e) their difference; "
               "(f) each entry's difference averaged over 0-500 ms in superficial (< −150 µm), L4 (±150 µm) and deep "
               "(> 150 µm) compartments. (g-i) Time courses per compartment of MUAe (25 ms running mean) and of alpha/beta and gamma LFP "
               "power (Hilbert envelope, dB re −200 to 0 ms), mean ± s.e.m. across entries, for predictable (red) and "
               f"random (blue) omissions and presented stimuli at the same slots (grey, {n_ev['pres']} events). "
               "Depths covered by at least half the entries are shown.")
        # Heading, figure and caption kept together on one page (see .areasec print rules).
        parts.append(f"<section class=areasec><h2>{fno}. {esc(a)}</h2>" + img_html(png, cap, fno) + "</section>")
    parts.append("<h2>Caveats</h2><ul>" + "".join(f"<li>{esc(c)}</li>" for c in [
        "L4 is the automatic vFLIP crossover; no human L4 picks exist for these sessions.",
        "Statistics are probe-level sign tests (each entry counts once); event-level cluster tests are in the agent's "
        "pooled_condition_contrast tool.",
        "Omission events per entry are few (roughly 20-40 per group per session), so single-area results with few "
        "entries are descriptive.",
        "sub-V182o_ses-260629 comes from an older NWB export (labels derived from task_condition_number; see the "
        "agent's conditions.py).",
        "A sharp all-channel transient at exactly 200 ms appeared in omission trials of V198o 230629; check event timing "
        "before interpreting omission responses near 200 ms.",
    ]) + "</ul>")
    tno += 1
    parts.append("<h2 class=area>Appendix: probe inclusion</h2>" + table_html(
        inv, "Every probe: inclusion by the TEBA vFLIP criteria (omega > 12, or 6 < omega <= 12 with |G| > 0.5) "
             "and the area of its L4. 'no motif' = vFLIP found no window passing its checks.", tno))
    inv.to_csv(out / "probe_inclusion.csv", index=False)
    title = "Omission GLO: per-area laminar omission report" + (" (interim)" if args.interim else "")
    page = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title><style>
body{{font-family:system-ui,Segoe UI,Arial,sans-serif;margin:24px auto;max-width:1200px;padding:0 16px;color:#1d1d1f;background:#fff;line-height:1.45}}
h1{{font-size:24px}} h2{{font-size:19px;margin-top:32px;border-bottom:1px solid #ddd;padding-bottom:4px}}
table{{border-collapse:collapse;font-size:12px;width:100%}} th,td{{border:1px solid #d6d6d6;padding:3px 6px;text-align:left}}
th{{background:#f3f3f5}} .scroll{{overflow-x:auto}} figure{{margin:16px 0}} img{{max-width:100%}} figcaption{{font-size:12.5px;color:#444}}
.areasec img{{display:block;margin:0 auto;max-width:100%;max-height:1150px;width:auto;height:auto}}
@media print{{body{{max-width:none;margin:0}} figure{{break-inside:avoid}} h2.area{{break-before:page}} table{{font-size:9px}}
.areasec{{break-before:page;break-inside:avoid}} .areasec h2{{margin-top:0;break-after:avoid}}
.areasec img{{max-height:8.3in;max-width:7.6in}} .areasec figcaption{{font-size:9px;line-height:1.3}}}}
@page{{size:letter;margin:10mm}}
</style></head><body><h1>{esc(title)}</h1>
{''.join(parts)}</body></html>"""
    (out / "report.html").write_text(page, encoding="utf-8")
    print(out / "report.html")
    if not args.no_pdf:
        print(export_pdf(out / "report.html", out / "report.pdf") or "PDF export skipped")


if __name__ == "__main__":
    main()
