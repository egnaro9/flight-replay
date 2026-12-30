#!/usr/bin/env python3
"""Build staged report pages for Starship Flights 1 to 8 from the live ss11 page template
(read only). Writes only under starship_early_build/staged."""
import html, json, os, re, shutil

ROOT = "/workspace/flight-replay-archive/starship_early_build"
OUT = os.path.join(ROOT, "staged")
TPL = "/workspace/bh146-work/stage_site/flights/ss11/index.html"
tpl = open(TPL, encoding="utf-8").read()
T_TITLE = "Starship Flight 11 (Oct 13 2025 UTC)"
report = json.load(open(os.path.join(OUT, "stage_report.json")))

def esc(s): return html.escape(str(s), quote=True)
def clock(t):
    t = int(t); return f"T+{t//3600:02d}:{(t%3600)//60:02d}:{t%60:02d}"

def callout(m):
    li = ""
    for g in m.get("partial_gaps") or []:
        rng = f"{clock(g['t_start'])} to {clock(g['t_end'])}" if g.get("t_end") is not None else f"from {clock(g['t_start'])} onward"
        li += f"<li><strong>{esc(rng)}</strong> ({esc(g.get('vehicle', 'telemetry'))}): {esc(g['label'])}</li>"
    return ("\n  <section class='partial-note' style='margin:16px 0;padding:14px 16px;border:1px solid #d9822b;"
            "border-left:4px solid #f59e0b;border-radius:8px;background:rgba(245,158,11,0.08)'>"
            "<div style='font-weight:700;color:#fbbf24;letter-spacing:.04em;font-size:13px;text-transform:uppercase;margin-bottom:6px'>"
            "Partial Replay (Webcast Telemetry Incomplete)</div>"
            f"<p style='margin:0 0 8px'>{esc(m.get('partial_note', ''))}</p>"
            + (f"<ul style='margin:4px 0 6px;padding-left:20px'>{li}</ul>" if li else "")
            + "</section>\n")

sources = {}
for n in range(1, 9):
    slug = f"ss{n}"
    dd = os.path.join(OUT, slug)
    d = json.load(open(os.path.join(dd, "data", slug + ".json")))
    m = d["meta"]
    ins_src = os.path.join(dd, "insights_run", "insights.json")
    shutil.copy2(ins_src, os.path.join(dd, "data", slug + ".insights.json"))
    shutil.copy2(ins_src, os.path.join(dd, "insights.json"))
    src = report[slug]["source"]
    sources[slug] = src
    page = tpl.replace("ss11", slug)
    page = page.replace(T_TITLE, m["title"])
    page = page.replace("flightreplay_ss11_2025", f"flightreplay_{slug}_{m['launch_utc'][:4]}").replace(f"flightreplay_{slug}_2025", f"flightreplay_{slug}_{m['launch_utc'][:4]}")
    # launch time
    prec = "minute" if slug == "ss7" else "second"
    disp = m["launch_utc"].replace("T", " ").replace("Z", " UTC")
    if prec == "minute":
        disp = disp[:16] + " UTC"
    m["launch_utc_precision"] = prec
    m["launch_utc_display"] = disp
    page = re.sub(r"Launch time: [^|<]*\|", f"Launch time: {esc(disp)} |", page)
    # descriptions
    ts = [t for v in d["vehicles"].values() for i, t in enumerate(v["t"]) if v["speed_kmh"][i] is not None and v["alt_km"][i] is not None]
    covered = len(set(ts))
    desc = f"{esc(m['title'])} partial webcast-read launch telemetry ({covered} s covered; gaps marked and not interpolated). Replay in 3D globe or chase mode."
    page = re.sub(r'(<meta name="description" content=")[^"]*(")', lambda x: x.group(1) + desc + x.group(2), page)
    page = re.sub(r'(<meta property="og:description" content=")[^"]*(")', lambda x: x.group(1) + desc + x.group(2), page)
    page = re.sub(r'(\n  "description": ")[^"]*(")', lambda x: x.group(1) + desc + x.group(2), page)
    page = page.replace('<span class="badge tag-bound">Flagged</span>', '<span class="badge tag-partial">Partial Replay</span>')
    # stats and events from this flight's own events
    evs = {}
    for e in d["events"]:
        evs.setdefault(e["key"], e)
    box = [page]
    def stat(lbl_pat, lbl, val, note):
        box[0] = re.sub(r'(<div class="lbl">' + lbl_pat + r'</div><div class="val">)[^<]*(</div><div class="note">)[^<]*(</div>)',
                      lambda x: x.group(1) + val + x.group(2) + note + x.group(3), box[0], count=1)
    mq = evs.get("max_q")
    stat("Max Q \\(Derived\\)", "", f"{mq['value']:.0f} kPa" if mq and mq.get("value") is not None else "--",
         f"Standard atmosphere, no wind | {clock(mq['t'])}" if mq and mq.get("value") is not None else "Not reported: gap or uncertain stage identity near the Max Q window")
    stat("Booster MECO", "", "--", "Not reported by the pipeline for this flight")
    seco = evs.get("seco")
    stat("Upper Stage SECO", "", f"{seco['value']:,.0f} km/h" if seco and seco.get("value") is not None else "--",
         f"{clock(seco['t'])}" if seco else "Not reported in webcast span")
    apo = [e for e in d["events"] if e["key"] == "apogee" and e.get("vehicle") == "ship"]
    apo = apo[0] if apo else None
    stat("Observed Apogee", "", f"{apo['value']:.0f} km" if apo and apo.get("value") is not None else "--",
         (f"Observed peak altitude at {clock(apo['t'])}" + (" (lower bound)" if apo.get("bound") == "lower" else "")) if apo else "Not reported")
    page = box[0]
    rows = []
    for e in d["events"]:
        val = e.get("value")
        if val is None:
            vs = "--"
        elif e["key"] in ("max_q",):
            vs = f"{val:.1f} kPa"
        elif "apogee" in e["key"]:
            vs = f"{val:g} km"
        else:
            vs = f"{val:,.0f} km/h"
        veh = e.get("vehicle") or ""
        rows.append(f"<tr><td>{esc(e.get('label') or e['key'])} ({esc(veh)})</td><td>{clock(e['t'])}</td><td>{vs}</td><td>{esc(e.get('bound') or 'reported')}</td><td>{esc((e.get('method') or '')[:220])}</td></tr>")
    page = re.sub(r"(<tbody>).*?(</tbody>)", lambda x: x.group(1) + "\n        " + "\n        ".join(rows) + "\n      " + x.group(2), page, count=1, flags=re.S)
    # source proof and provenance
    chan = "SpaceX (official webcast)"
    sid = src.get("video_id") or ""
    idlabel = "broadcast ID" if src.get("platform") == "x" else "video ID"
    page = re.sub(r"channel: <strong>[^<]*</strong>", f"channel: <strong>{esc(chan)}</strong>", page)
    page = re.sub(r"YouTube video ID <code>[^<]*</code> \(channel: [^)]*\)\)?",
                  f"{idlabel} <code>{esc(sid)}</code> (channel: {esc(chan)}, <a href=\"{esc(m.get('source_url') or '')}\" rel=\"noopener\">source link</a>)", page)
    page = page.replace("channel: SPACE AFFAIRS (re-stream of SpaceX webcast)", f"channel: {chan}")
    page = page.replace("Status: <strong>Flagged</strong>", "Status: <strong>Partial Replay</strong>")
    page = page.replace("<h2>Mission Events</h2>", callout(m) + "\n  <h2>Mission Events</h2>", 1)
    page = page.replace("\u2014", " - ").replace("\u2013", "-")
    open(os.path.join(dd, "flights", slug, "index.html"), "w", encoding="utf-8").write(page)
    txt = json.dumps(d, separators=(",", ":"), ensure_ascii=False)
    open(os.path.join(dd, "data", slug + ".json"), "w").write(txt)
    open(os.path.join(dd, "telemetry.json"), "w").write(txt)
    left = [w for w in ("ss11", "Flight 11", "HfUbb3L4f0g", "SPACE AFFAIRS", "Flagged") if w in page]
    print(slug, "page bytes", len(page), "leftover", left, "dashes", page.count("\u2014") + page.count("\u2013"), "covered s", covered)
json.dump(sources, open(os.path.join(OUT, "sources_staged.json"), "w"), indent=1)
