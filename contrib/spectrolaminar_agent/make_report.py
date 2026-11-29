"""Build a self-contained, fully labelled HTML report from the agent's derived session cache.

    uv run --no-project --python 3.12 python agent/make_report.py [--title "..."] [--n-permutations 1000]

Sections: 1 data processed, 2 laminar alignment per probe, 3 trial/condition counts,
4 per-probe QC figure (p1-evoked MUAe with L4), 5 pooled omission contrasts (figures,
cluster tables, per-probe consistency), 6 methods, 7 caveats, 8 provenance.
Output: agent/outputs/<time>_report/report.html (images embedded) plus CSVs of every table.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import site
import sys
from datetime import datetime, timezone
from pathlib import Path

AGENT = Path(__file__).resolve().parent
for path in [AGENT / ".venv" / "Lib" / "site-packages", *(AGENT / ".venv" / "lib").glob("python3*/site-packages"), AGENT / ".deps"]:
    if path.is_dir():
        site.addsitedir(str(path))
sys.path.insert(0, str(AGENT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import conditions as cond  # noqa: E402
import mcp_server as srv  # noqa: E402

PRESETS = [
    ("omission_predictable_vs_random",
     ["omitted slot, predictable sequence (AAAX, AAXB, AXAB, BBBX, BBXA, BXBA)",
      "omitted slot, random sequence (RRRX, RRXR, RXRR)"],
     "Expectation contrast. Both groups have no stimulus at the event, so a difference reflects the "
     "violated expectation rather than visual drive."),
    ("omission_vs_standard",
     ["omitted slot (any sequence)", "same slot presented, standard sequence (AAAB, BBBA, RRRR)"],
     "Stimulus absent vs. present. Dominated by the visual response; a check that the pipeline and "
     "depth alignment behave, not a prediction effect."),
]


def esc(x) -> str:
    return html.escape("" if x is None else str(x))


def table_html(df: pd.DataFrame, caption: str, number: int) -> str:
    head = "".join(f"<th>{esc(c)}</th>" for c in df.columns)
    rows = "".join("<tr>" + "".join(f"<td>{esc(v)}</td>" for v in r) + "</tr>" for r in df.itertuples(index=False))
    return (f'<figure class="tbl"><figcaption><b>Table {number}.</b> {esc(caption)}</figcaption>'
            f"<div class=scroll><table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div></figure>")


def img_html(png: Path, caption: str, number: int) -> str:
    b64 = base64.b64encode(png.read_bytes()).decode()
    return (f'<figure><img src="data:image/png;base64,{b64}" alt="Figure {number}">'
            f"<figcaption><b>Figure {number}.</b> {esc(caption)}</figcaption></figure>")


def export_pdf(html_path: Path, pdf_path: Path) -> Path | None:
    """Print the HTML to PDF with headless Edge or Chrome (Windows paths, then PATH)."""
    import shutil
    import subprocess

    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        shutil.which("msedge") or "", shutil.which("google-chrome") or "", shutil.which("chromium") or "",
    ]
    exe = next((c for c in candidates if c and Path(c).is_file()), None)
    if exe is None:
        return None
    subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf_path}", html_path.resolve().as_uri()],
                   capture_output=True, timeout=180, stdin=subprocess.DEVNULL)
    return pdf_path if pdf_path.is_file() else None


def parse_session(stem: str) -> tuple[str, str]:
    subj = stem.split("_")[0].replace("sub-", "")
    d = stem.split("ses-")[-1][:6]
    date = f"20{d[:2]}-{d[2:4]}-{d[4:6]}" if d.isdigit() else d
    return subj, date


def qc_figure(metas: list[dict], out: Path) -> Path:
    """Figure: p1-evoked MUAe (all correct p1 events) per probe, depth relative to L4."""
    import matplotlib.pyplot as plt

    probes = [(m, pr) for m in metas for pr in m["probes"]]
    n = len(probes)
    cols = min(4, n)
    rows = int(np.ceil(n / cols))
    fig, axs = plt.subplots(rows, cols, figsize=(4.2 * cols, 3.8 * rows), squeeze=False)
    for k, (m, pr) in enumerate(probes):
        ax = axs[k // cols][k % cols]
        z = np.load(srv.DERIVED / m["session"] / f"probe{pr['probe_index']}.npz")
        ev = pd.read_csv(srv.DERIVED / m["session"] / "events.csv").iloc[z["event_row"]]
        x, t = z["x"], z["times_ms"]
        sel = (ev["event_label"] == "p1").to_numpy()
        mean = x[sel].mean(0) if sel.any() else np.zeros(x.shape[1:])
        chans = np.arange(1, x.shape[1] + 1)
        l4 = pr["native_flip_L4"]
        if l4 is not None:
            sgn = 1.0 if pr["superficial_is_low_channel"] else -1.0
            depth = sgn * (chans - l4) * pr["spacing_um"]
        else:
            depth = chans.astype(float)
        order = np.argsort(depth)
        lim = float(np.nanpercentile(np.abs(mean), 99)) or 1.0
        im = ax.imshow(mean[order], aspect="auto", cmap="RdBu_r", vmin=-lim, vmax=lim,
                       extent=[t[0], t[-1], depth[order][-1], depth[order][0]])
        ax.axvline(0, color="k", lw=0.7)
        if l4 is not None:
            ax.axhline(0, color="k", ls="--", lw=0.8)
        areas = cond.split_area(pr["area"], x.shape[1])
        if len(areas) > 1 and l4 is not None:
            yb = (1.0 if pr["superficial_is_low_channel"] else -1.0) * (areas[0][2] + 0.5 - l4) * pr["spacing_um"]
            ax.axhline(yb, color="m", lw=0.9)
        subj, date = parse_session(m["session"])
        ax.set_title(f"({chr(97 + k)}) {subj} {date} probe {pr['probe_index']}\n{pr['area']}; L4 = ch {l4}; n = {int(sel.sum())} p1",
                     fontsize=8)
        ax.set_xlabel("time from p1 onset (ms)", fontsize=8)
        ax.set_ylabel("depth re L4 (µm; − = superficial)" if l4 is not None else "channel", fontsize=8)
        ax.tick_params(labelsize=7)
        cb = fig.colorbar(im, ax=ax, shrink=0.8)
        cb.set_label("MUAe, baseline-subtracted", fontsize=7)
        cb.ax.tick_params(labelsize=6)
    for k in range(n, rows * cols):
        axs[k // cols][k % cols].axis("off")
    fig.tight_layout()
    png = out / "qc_p1_by_probe.png"
    fig.savefig(png, dpi=100)
    plt.close(fig)
    return png


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--title", default="Omission GLO: laminar analysis report")
    ap.add_argument("--n-permutations", type=int, default=1000)
    ap.add_argument("--interim", action="store_true", help="Mark the report as interim (processing not finished)")
    ap.add_argument("--no-pdf", action="store_true", help="Skip the PDF export")
    args = ap.parse_args()
    srv._b()
    metas = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(srv.DERIVED.glob("*/meta.json"))]
    if not metas:
        raise SystemExit("No derived sessions yet (run agent/process_nwbs.py).")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = srv.OUTPUTS / f"{stamp}_report"
    out.mkdir(parents=True, exist_ok=True)
    parts: list[str] = []
    if args.interim:
        purpose = (
            "This is an interim pipeline and format check, not a scientific result. It was generated while the "
            "omission NWB files were still being downloaded and processed, to confirm before the full run that: "
            "(1) each NWB is read correctly (event table, conditions, omitted slots, probe areas); (2) L4 and laminar "
            "orientation are computed per probe with the website pipeline and line up with the evoked MUAe (Figure 1); "
            "(3) bad channels, contact spacing and dual-area probes are handled; (4) the pooled omission contrasts, "
            "statistics and exclusions run end to end; and (5) every table and figure is labelled the way the lab wants "
            "before the final report is produced. Numbers here will change as sessions are added."
        )
    else:
        purpose = (
            "Pooled laminar analysis of omission responses across all processed omission GLO sessions: event-aligned "
            "MUAe aligned to each probe's L4, compared between omissions in predictable and random sequences, and "
            "between omitted and presented stimuli."
        )
    parts.append(f"<h2>Purpose of this report</h2><p>{esc(purpose)}</p>")
    tno = fno = 0

    # 1. Data processed
    t1 = pd.DataFrame([{
        "Session": m["session"], "Subject": parse_session(m["session"])[0], "Recording date": parse_session(m["session"])[1],
        "NWB size (GB)": round(m["nwb_bytes"] / 1e9, 1), "Event table": m["table"],
        "Correct slot events (p1-p4, incl. omitted)": m["n_events"], "Probes": len(m["probes"]),
        "Processing time (s)": m["seconds"],
    } for m in metas])
    tno += 1
    parts.append("<h2>1. Data processed</h2>" + table_html(t1, "Sessions reduced to the agent's derived cache so far.", tno))

    # 2. Laminar alignment per probe
    rows = []
    for m in metas:
        for pr in m["probes"]:
            g = pr["goodness"]
            reasons = []
            if g is None or abs(g) < 0.15:
                reasons.append("|goodness| < 0.15 or vFLIP failed")
            if pr["native_flip_L4"] is None:
                reasons.append("no L4")
            lm = pr.get("vflip_landmarks") or {}
            al = pr.get("audit_L4") or {}

            def fmt(v):
                return "" if v is None else (f"{v:.0f}" if isinstance(v, float) else str(v))

            rows.append({
                "Session": m["session"], "Probe": pr["probe_index"], "Area (NWB electrodes.location)": pr["area"],
                "Contact spacing (µm, NWB)": pr["spacing_um"], "L4 channel (website vFLIP crossover)": pr["native_flip_L4"],
                "L4 zig / zag": f"{pr['split_zig_L4']} / {pr['split_zag_L4']}",
                "vFLIP alpha/beta peak ch": fmt(lm.get("alphabeta_peak_ch")) or "not stored yet",
                "vFLIP gamma peak ch": fmt(lm.get("gamma_peak_ch")) or "not stored yet",
                "vFLIP window (ch)": (f"{fmt(lm.get('window_proximal_ch'))}-{fmt(lm.get('window_distal_ch'))}"
                                      if lm.get("window_proximal_ch") is not None else ""),
                "vFLIP omega": "" if lm.get("omega") is None else round(lm["omega"], 2),
                "vFLIP goodness (signed)": None if g is None else round(g, 3),
                "vFLIP bands (Hz): low / high": (f"{fmt(lm['low_band_hz'][0])}-{fmt(lm['low_band_hz'][1])} / "
                                                 f"{fmt(lm['high_band_hz'][0])}-{fmt(lm['high_band_hz'][1])}"
                                                 if lm.get("low_band_hz") else ""),
                "All crossovers (ch)": ", ".join(fmt(v) for v in al.get("flip_vysha_crossovers") or []),
                "MUA L4 / CSD L4 (ch)": (f"{', '.join(fmt(v) for v in al.get('mua_L4') or [])} / "
                                         f"{', '.join(fmt(v) for v in al.get('csd_L4') or [])}" if al else ""),
                "Final pipeline L4 decision": al.get("final_pipeline_L4_decision", ""),
                "Superficial side": "low channel numbers" if pr["superficial_is_low_channel"] else "high channel numbers",
                "Orientation from": pr.get("orientation_source", "band-peak estimate"),
                "Landmarks from": lm.get("source", "not stored yet (re-extraction pending)"),
                "Interpolated channels (n)": len(pr["interpolated_channels"]),
                "Interpolated channels": ", ".join(map(str, pr["interpolated_channels"])) or "none",
                "Website notes": pr["notes"] or "",
                "Eligible for pooling": "no: " + "; ".join(reasons) if reasons else "yes",
            })
    t2 = pd.DataFrame(rows)
    tno += 1
    parts.append("<h2>2. Laminar alignment per probe</h2>" + table_html(
        t2, "Laminar landmarks per probe from the website's own vFLIP (vysha-edited) run on each NWB, or on its "
            "stored LFP power spectrum ('backfill'): crossover (L4), alpha/beta and gamma peak channels, the vFLIP "
            "regression window, omega, goodness and the chosen bands; plus the Google Sheet audit's other estimates "
            "(all crossovers, MUA and CSD L4, final decision) where the session was extracted with them. Channel "
            "numbers are 1-based in physical shank order. Superficial side = the side of the gamma peak. Per-channel "
            "labels (area, depth re L4, superficial / L4 / deep, repaired, landmark flags) are in "
            "agent/cache/derived/<session>/probe<i>_channel_labels.csv.", tno))

    # 3. Condition counts
    cnt_rows, om_rows = {}, {}
    for m in metas:
        ev = pd.read_csv(srv.DERIVED / m["session"] / "events.csv")
        p1 = ev[ev["event_label"] == "p1"]
        cnt_rows[m["session"]] = p1["condition_name"].value_counts()
        om = ev[ev["omitted"].astype(bool)]
        om_rows[m["session"]] = om.groupby("slot").size().rename(lambda s: f"omitted p{int(s)}")
    t3 = pd.DataFrame(cnt_rows).fillna(0).astype(int)
    t3.index.name = "Condition"
    t3["Total"] = t3.sum(axis=1)
    t3 = t3.reset_index()
    t3b = pd.DataFrame(om_rows).fillna(0).astype(int)
    t3b.index.name = "Omitted slot"
    t3b["Total"] = t3b.sum(axis=1)
    t3b = t3b.reset_index()
    tno += 1
    s3 = table_html(t3, "Correct trials per condition (one p1 per trial). X marks the omitted slot.", tno)
    tno += 1
    s3 += table_html(t3b, "Correct omission events per slot position.", tno)
    parts.append("<h2>3. Trials and conditions</h2>" + s3)

    # 4. QC figure
    fno += 1
    qpng = qc_figure(metas, out)
    parts.append("<h2>4. Per-probe QC: p1-evoked MUAe and L4</h2>" + img_html(
        qpng, "Mean MUAe after p1 onset (all correct trials) for each probe, depth relative to that probe's L4 "
              "(dashed line, 0 µm; negative = superficial). Magenta line: area boundary on dual-area probes "
              "(channels 1-64 vs. 65-128). Use it to check that the evoked response and L4 line up sensibly.", fno))

    # 5. Pooled contrasts
    s5 = "<h2>5. Pooled omission contrasts</h2>"
    for i, (preset, names, why) in enumerate(PRESETS, start=1):
        s5 += f"<h3>5.{i} {esc(preset)}</h3><p>{esc(why)}</p>"
        try:
            r = srv.pooled_condition_contrast(preset=preset, n_permutations=args.n_permutations, pooled_group_names=names)
        except ValueError as exc:
            s5 += f"<p class=warn>Not run: {esc(exc)}</p>"
            continue
        fno += 1
        s5 += img_html(Path(r["png"]), (
            f"Pooled {preset}. Panels (a-c): {r['n_probes']} probes whose L4 area spans the full depth grid; "
            f"panel (d): {r['n_probes_sign_test']} probes from {r['n_sessions_sign_test']} sessions "
            "(partial-coverage probes contribute the compartments they cover). "
            f"(a) A = {names[0]}, (b) B = {names[1]}, (c) A − B with clusters p < 0.05 outlined, "
            "(d) per-probe mean A − B (0-500 ms) in each compartment. Depth relative to each probe's L4."), fno)
        cl = pd.DataFrame([{
            "Cluster": k + 1, "Direction": c["sign"], "p (permutation)": round(c["p_value"], 4),
            "Cluster statistic (sum t)": round(c["statistic"], 1),
            "Time window (ms)": f"{c['time_ms'][0]:.0f} to {c['time_ms'][1]:.0f}",
            "Depth range re L4 (µm)": f"{c['depth_um'][0]:.0f} to {c['depth_um'][1]:.0f}",
        } for k, c in enumerate(r["clusters"][:5])])
        tno += 1
        s5 += table_html(cl, f"Five strongest clusters for {preset} (labels shuffled within each session-probe; "
                             f"{args.n_permutations} permutations). A = {names[0]}; B = {names[1]}.", tno)
        cons = pd.DataFrame([{
            "Compartment": {"superficial": "superficial (< -150 µm)", "L4_zone": "L4 zone (±150 µm)",
                            "deep": "deep (> 150 µm)"}.get(k, k), "Probes": v["n_probes"], "Probes with A > B": v["n_A_gt_B"],
            "Median A − B": None if v["median_diff"] is None else round(v["median_diff"], 4),
            "Sign test p": None if v["sign_test_p"] is None else round(v["sign_test_p"], 4),
        } for k, v in r["session_level_consistency"].items()])
        tno += 1
        s5 += table_html(cons, "Probe-level consistency (each probe counts once), mean over 0-500 ms.", tno)
        pp = pd.DataFrame(r["per_probe"]).rename(columns={
            "probe": "Probe", "n_A": "Events A", "n_B": "Events B", "L4": "L4 channel", "goodness": "vFLIP goodness",
            "coverage_um": "L4-area coverage re L4 (µm)", "in_cluster_test": "In cluster test (a-c)",
            "superficial": "A − B superficial", "L4_zone": "A − B L4 zone", "deep": "A − B deep"}).round(4)
        pp = pp.astype(object).where(pp.notna(), "not covered")
        tno += 1
        s5 += table_html(pp, "Per-probe values behind panel (d).", tno)
        if r["skipped"]:
            tno += 1
            s5 += table_html(pd.DataFrame(r["skipped"]).rename(columns={"probe": "Probe", "reason": "Reason"}),
                             "Probes excluded from this contrast, or from its cluster test only.", tno)
    parts.append(s5)

    # 6-8. Methods, caveats, provenance
    parts.append("""<h2>6. Methods</h2><ul>
<li><b>Source:</b> NWB files (task table <code>omission_glo_passive</code>), one row per event; condition = <code>condition_name</code>, event = <code>event_label</code> (p1-p4, <code>_omitted</code> on the missing slot). Only correct trials.</li>
<li><b>L4:</b> the Spectrolaminar website pipeline (<code>Frontend/backend/pipeline.load_session</code>, vysha-edited vFLIP, bad-channel interpolation) run on each NWB; L4 = native vFLIP crossover channel. Superficial side from the gamma vs. alpha/beta relative-power peaks.</li>
<li><b>Epochs:</b> MUAe (<code>acquisition/probe_&lt;i&gt;_muae</code>, 1 kHz), −200 to 600 ms around each event, photodiode offset 18 samples (25 for C31), website bad channels linearly interpolated, baseline −100 to 0 ms subtracted per event and channel, 5 ms bins.</li>
<li><b>Depth:</b> (channel − L4) × contact spacing from the NWB electrodes table, signed so negative = superficial; only the area containing L4 (dual-area probes: channels 1-64 or 65-128); interpolated onto a 40 µm grid from −800 to +800 µm.</li>
<li><b>Statistics:</b> cluster-based permutation test over depth × time (jnwb <code>cluster_permutation_test</code>, Welch t, |t| &gt; 2, labels shuffled only within each session-probe so session differences cannot produce an effect). Probe-level sign test per compartment (superficial &lt; −150 µm, L4 zone ±150 µm, deep &gt; 150 µm).</li>
<li><b>Exclusions:</b> probes with |vFLIP goodness| &lt; 0.15 or no L4; probes whose L4 area does not span the depth grid.</li></ul>""")
    caveats = [
        "Interim: only the sessions in Table 1 are included; the remaining omission NWBs are still being processed."
        if args.interim else "",
        "Omission groups are small (about 1-8 events per condition per session); pooled clusters treat events as "
        "samples, so read them together with the probe-level sign test.",
        "L4 is the website's automatic vFLIP estimate; no human L4 picks exist for these sessions yet.",
        "Contact spacing comes from the NWB device record. For sub-V198o_ses-230629 probe B the NWB and the pipeline "
        "run on it use 25 µm (DBCTWO128); the saved website package, built from the older _rec file, used 40 µm.",
        "Orientation now comes from the website vFLIP's gamma vs. alpha/beta peak channels. An earlier band-peak "
        "estimate disagreed on 15 of 46 probes (often both peaks fell on the same edge channel); interim results "
        "made before this change placed those probes upside down.",
        "vFLIP goodness is signed by motif orientation; the website flags negative goodness as 'low vFLIP goodness'. "
        "This report uses |goodness|.",
        "A sharp all-channel transient at exactly 200 ms appeared in omission trials of 230629; check event timing "
        "before interpreting omission responses near 200 ms.",
        "MUAe units are as stored in the NWB (baseline-subtracted); amplitudes are not normalised across probes.",
    ]
    parts.append("<h2>7. Caveats</h2><ul>" + "".join(f"<li>{esc(c)}</li>" for c in caveats if c) + "</ul>")
    parts.append(f"""<h2>8. Provenance</h2><ul>
<li>Generated: {stamp} (UTC) by <code>agent/make_report.py</code></li>
<li>Repository commit: <code>{esc(srv._git_sha())}</code>; pipeline code hash: <code>{esc(srv._code_hash())}</code></li>
<li>Derived data: <code>{esc(srv.DERIVED)}</code>; tool receipts: <code>{esc(srv.OUTPUTS)}</code></li></ul>""")

    for k, df in (("table1_sessions", t1), ("table2_probes", t2), ("table3_conditions", t3), ("table4_omissions", t3b)):
        df.to_csv(out / f"{k}.csv", index=False)
    title = args.title + (" (interim)" if args.interim else "")
    page = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title><style>
body{{font-family:system-ui,Segoe UI,Arial,sans-serif;margin:24px auto;max-width:1200px;padding:0 16px;color:#1d1d1f;background:#fff;line-height:1.45}}
h1{{font-size:24px;margin-bottom:4px}} h2{{font-size:19px;margin-top:36px;border-bottom:1px solid #ddd;padding-bottom:4px}} h3{{font-size:16px}}
table{{border-collapse:collapse;font-size:12.5px;width:100%}} th,td{{border:1px solid #d6d6d6;padding:4px 7px;text-align:left;vertical-align:top}}
th{{background:#f3f3f5}} .scroll{{overflow-x:auto}} figure{{margin:18px 0}} img{{max-width:100%;border:1px solid #eee}}
figcaption{{font-size:13px;color:#444;margin:6px 0}} .tbl figcaption{{margin-bottom:6px}} .meta{{color:#666;font-size:13px}} .warn{{color:#a33}}
code{{background:#f4f4f4;padding:0 3px;border-radius:3px}}
@media print{{body{{max-width:none;margin:0}} figure{{break-inside:avoid}} h2{{break-after:avoid}} table{{font-size:10px}}}}
@page{{size:letter landscape;margin:12mm}}
</style></head><body><h1>{esc(title)}</h1>
<p class=meta>{len(metas)} sessions, {sum(len(m['probes']) for m in metas)} probes. Generated {stamp} UTC.</p>
{''.join(parts)}</body></html>"""
    (out / "report.html").write_text(page, encoding="utf-8")
    print(out / "report.html")
    if not args.no_pdf:
        pdf = export_pdf(out / "report.html", out / "report.pdf")
        print(pdf if pdf else "PDF export skipped: no Edge or Chrome found")


if __name__ == "__main__":
    main()
