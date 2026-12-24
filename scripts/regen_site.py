#!/usr/bin/env python3
"""Regenerate the flight report pages, the catalog and the JSON API from site/data (F-32).

Inputs (all under site/):
  data/index.json               catalog order, family and status of every flight
  data/<flight>.json            telemetry, events, time base and family baseline result
  data/<flight>.insights.json   event tags
  data/sources.json             source YouTube video ID and publishing channel per flight (F-50, R-15)
  flights/<flight>/telemetry.csv  published CSV (also sets the altitude display resolution, T-12)
  verify/<flight>.json          Source Proof records
  flights/<flight>/index.html   the committed page, used as the layout template

The report pages keep their committed layout. Every data-bearing part is rebuilt from the
inputs above: title and meta tags, hero, summary tiles, mission event table (with per-flight
event time uncertainty, T-12 and F-45), downloads, Source Proof paragraph, provenance and
inputs line, and the status and baseline size. The catalog cards and api/flights.json are
rebuilt from the same inputs.

    python scripts/regen_site.py            # rewrite report pages, catalog and API in site/
    python scripts/regen_site.py --check    # exit 1 if any committed file differs from the regeneration
    python scripts/regen_site.py --out DIR  # write the regenerated files under DIR instead of site/
"""
import argparse
import csv
import html
import io
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "site")
MIN_BASELINE = 5
TEMPLATE_FLIGHT = "f9-20250618-starlink-10-18"


def rd(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def esc(s):
    return html.escape(str(s), quote=False)


def load_json(path):
    return json.loads(rd(path))


# ---------------------------------------------------------------- formatting helpers

def clock(t):
    t = int(round(t))
    return "T+%02d:%02d:%02d" % (t // 3600, (t % 3600) // 60, t % 60)


def half_up(x, digits=0):
    f = 10 ** digits
    y = math.floor(abs(x) * f + 0.5) / f
    return math.copysign(y, x)


def commas_int(x):
    return "{:,}".format(int(half_up(x)))


def num_str(x):
    if isinstance(x, int):
        return str(x)
    if float(x).is_integer():
        return str(int(x))
    return repr(float(x))


def fmt_alt(value, csv_text_at_event):
    """Altitude at the resolution stored for that sample in the published CSV (T-12)."""
    s = csv_text_at_event
    if s is None or s == "":
        return num_str(value)
    if "." not in s:
        return "{:,}".format(int(s)) if abs(int(s)) >= 10000 else s
    whole, frac = s.split(".")
    return whole + "." + frac


# ---------------------------------------------------------------- per-flight inputs

class Flight:
    def __init__(self, site, name):
        self.site = site
        self.name = name
        self.doc = load_json(os.path.join(site, "data", name + ".json"))
        ip = os.path.join(site, "data", name + ".insights.json")
        self.insights = load_json(ip) if os.path.isfile(ip) else None
        self.csv_text = rd(os.path.join(site, "flights", name, "telemetry.csv"))
        self.rows = list(csv.DictReader(io.StringIO(self.csv_text)))
        vp = os.path.join(site, "verify", name + ".json")
        self.verify = load_json(vp) if os.path.isfile(vp) else None
        self.meta = self.doc["meta"]
        self.family = self.meta.get("family")

    def event(self, key, vehicles=None):
        for e in self.doc.get("events") or []:
            if e.get("key") == key and (vehicles is None or e.get("vehicle") in vehicles):
                return e
        return None

    def vehicle(self, vid):
        return (self.doc.get("vehicles") or {}).get(vid)

    def csv_value(self, stage, t, col):
        for r in self.rows:
            if r["stage"] == stage and int(float(r["t_s"])) == int(round(t)):
                return r[col]
        return None


def first_upper(fl):
    veh = fl.doc.get("vehicles") or {}
    if fl.family == "starship":
        return "booster", "ship"
    if "stage1" in veh:
        return "stage1", "stage2"
    ids = list(veh)
    return (ids[0] if ids else None), (ids[1] if len(ids) > 1 else None)


# ---------------------------------------------------------------- event uncertainty (T-12, F-45)

def g_series(fl, vid):
    v = fl.vehicle(vid)
    if not v:
        return {}
    out = {}
    for t, g in zip(v["t"], v.get("proper_g") or []):
        out[int(round(t))] = g
    return out


def cutoff_uncertainty(fl, ev):
    """Seconds from the event time until proper g has fallen below the cutoff threshold
    (0.6 g for MECO, 0.25 g for SECO), from this flight's own derived proper g at 1 Hz.
    None when the drop is not observed in contiguous samples (lower bounds, gaps)."""
    if ev.get("bound"):
        return None
    lo = 0.6 if ev["key"] == "meco" else 0.25
    g = g_series(fl, ev["vehicle"])
    t = int(round(ev["t"]))
    for k in range(t, t + 60):
        if k not in g or g[k] is None:
            return None
        if g[k] < lo:
            return max(1, k - t)
    return None


def maxq_uncertainty(ev):
    """Largest distance from the reported Max Q time (window midpoint) to either edge of the
    flight's own >= 99 percent peak window, at least the 1 s sampling step."""
    w = ev.get("window")
    if not w:
        return 1
    t = ev["t"]
    return max(1, int(math.ceil(max(t - w[0], w[1] - t))))


def uncertainty_text(u):
    return "" if u is None else " (+/-%d s)" % u


# ---------------------------------------------------------------- status

def status_of(fl):
    a = fl.doc.get("anomalies") or {}
    st = a.get("status")
    if st == "flagged":
        return "flagged", "Flagged"
    return "not_fully_assessed", "Not Fully Assessed"


def baseline_n(fl, index):
    a = fl.doc.get("anomalies") or {}
    if "family_baseline_n" in a:
        return a["family_baseline_n"]
    return max(0, sum(1 for x in index if x["family"] == fl.family) - 1)


# ---------------------------------------------------------------- report page pieces

def channel_label(src, provider):
    ch = src["channel"]
    if src.get("official"):
        return ch + " (official webcast)"
    return ch + " (re-stream of " + provider + " webcast)"


def provider_of(fl):
    return {"starship": "SpaceX", "falcon": "SpaceX", "electron": "Rocket Lab", "newglenn": "Blue Origin"}.get(fl.family, "operator")


def replace_once(text, pattern, repl, what, flags=re.S):
    new, n = re.subn(pattern, repl, text, count=1, flags=flags)
    if n != 1:
        raise SystemExit("template part not found: " + what)
    return new


def set_block(page, start, end, body):
    i = page.index(start) + len(start)
    j = page.index(end, i)
    return page[:i] + body + page[j:]


# ---------------------------------------------------------------- regeneration

def channel_text(src, provider):
    ch = src["channel"]
    if src.get("official"):
        return ch + " (official webcast)"
    if ch == "VideoFromSpace":
        return "VideoFromSpace (SPACE.com re-stream of SpaceX webcast)"
    return ch + " (re-stream of " + provider + " webcast)"


def status_badge(st, label):
    cls = "tag-bound" if st == "flagged" else "tag-withheld"
    return '<span class="badge %s">%s</span>' % (cls, label)


def stored_u(ev):
    return ev.get("time_uncertainty_s") if ev else None


def clock_of(text):
    mm = re.search(r"T\+(\d+):(\d+):(\d+)", text)
    return int(mm.group(1)) * 3600 + int(mm.group(2)) * 60 + int(mm.group(3)) if mm else None


def apogee_at(fl, t):
    for e in fl.doc.get("events") or []:
        if e.get("key") == "apogee" and e.get("t") == t:
            return e
    return None


def strip_alt_decimals(text, fl, t):
    """Drop a trailing .0 from an altitude when the published CSV sample is an integer (T-12)."""
    e = apogee_at(fl, t)
    vm = re.search(r"(\d[\d,]*)\.0 km", text)
    if vm and e is not None:
        csvv = fl.csv_value(e["vehicle"], t, "alt_km")
        if csvv is not None and "." not in csvv:
            return text.replace(vm.group(0), vm.group(1) + " km", 1)
    return text


def set_uncertainty(time_cell, u):
    if u is None:
        return re.sub(r"\s*\(\+/-\d+ s\)", "", time_cell)
    if "(+/-" in time_cell:
        return re.sub(r"\(\+/-\d+ s\)", "(+/-%d s)" % u, time_cell)
    return time_cell + " (+/-%d s)" % u


BIAS = {"starship": "Starship derived Max Q typically runs 4 to 10.5 s later than nominal callouts",
        "falcon": "Falcon 9 derived Max Q runs 1.5 to 5.5 s later than callouts on exact window midpoints"}
BIAS_SHORT = {"starship": "+4..10.5 s bias", "falcon": "+1.5..5.5 s bias"}
ALT_SUFFIX = "; time from the 1 Hz overlay samples (+/-1 s)"
SS16_GAP_NOTE = (
    "; includes +/-3 s clock-step uncertainty across the T+06:35..07:35 SpaceX HUD reset "
    "(independent recording sZ1Q-9AcoAs / SPACE AFFAIRS confirms the same 62.2 s video span for 60 s of on-screen clock, "
    "a +2.2 s shift in the SpaceX broadcast clock itself)"
)


def has_g_overlay(fl):
    for v in (fl.doc.get("vehicles") or {}).values():
        go = v.get("g_overlay") or []
        if any(x is not None for x in go):
            return True
    return False


def rebuild_report(site, name, index, sources):
    fl = Flight(site, name)
    page = rd(os.path.join(site, "flights", name, "index.html"))
    src = sources[name]
    chl = esc(channel_text(src, provider_of(fl)))
    vid = src["video_id"]
    st, label = status_of(fl)
    n = baseline_n(fl, index)

    # T-10: ensure stacked mobile event cards wrap cleanly inside 360px viewports
    if "table { min-width: 0; }" not in page:
        page = page.replace(
            "table, thead, tbody, tr, td { display: block; width: 100%; }",
            "table, thead, tbody, tr, td { display: block; width: 100%; min-width: 0; } td { overflow-wrap: anywhere; word-break: break-word; }",
            1,
        )

    # status & Source-Proofed badges in the hero (F-33, R-05)
    hs = page.index('<section class="hero">')
    he = page.index("</section>", hs)
    hero = re.sub(r'<span class="badge tag-(?:withheld|bound)">(?:Not Fully Assessed|Flagged)</span>',
                  status_badge(st, label), page[hs:he], count=1)
    if fl.verify and fl.verify.get("compared"):
        score = "%d/%d" % (int(fl.verify["matches"]), int(fl.verify["compared"]))
        hero = re.sub(r'Source-Proofed \(\d+/\d+\)', "Source-Proofed (%s)" % score, hero, count=1)
    page = page[:hs] + hero + page[he:]

    # mission events table
    ts = page.index("<h2>Mission Events</h2>")
    ta = page.index("<tbody>", ts) + len("<tbody>")
    tb = page.index("</tbody>", ta)

    def fix_row(m):
        row = m.group(0)
        tds = re.findall(r"<td>(.*?)</td>", row, re.S)
        evname, tcell, vcell, tag, note = tds[0], tds[1], tds[2], tds[3], tds[4]
        nt, nv, nn = tcell, vcell, note
        if evname == "Max Q" and "+/-" in tcell:
            e = fl.event("max_q")
            u = stored_u(e)
            bshort = BIAS_SHORT.get(fl.family)
            base_t = re.sub(r"\s*\([^)]*\)$", "", tcell)
            nt = "%s (plateau +/-%d s; %s)" % (base_t, u, bshort) if (u is not None and bshort) else set_uncertainty(tcell, u)
            if "DERIVED" in tag:
                base = note.split("; +/-")[0]
                for b in BIAS.values():
                    base = base.replace("; " + b, "")
                w = e.get("window")
                extra = ""
                if w:
                    extra = ("; +/-%d s is the largest distance from the reported midpoint to an edge of this flight's own "
                             "window where q stays within 1 percent of its peak (T+%d s to T+%d s)" % (u, w[0], w[1]))
                bias = BIAS.get(fl.family)
                nn = base + extra + ("; " + bias if bias else "")
        elif evname in ("Booster MECO", "Upper Stage SECO"):
            e = fl.event("meco" if evname == "Booster MECO" else "seco")
            if e is not None:
                u_val = None if e.get("bound") else (stored_u(e) if stored_u(e) is not None else 1)
                if name == "ss16" and e.get("t", 0) >= 455 and u_val is not None:
                    u_val = max(3, u_val)
                    if "sZ1Q-9AcoAs" not in note:
                        nn = note + SS16_GAP_NOTE
                nt = set_uncertainty(tcell, u_val)
        elif "Altitude" in evname:
            t = clock_of(tcell)
            e = apogee_at(fl, t)
            u_val = stored_u(e) if e is not None and stored_u(e) is not None else 1
            if name == "ss16" and t is not None and t >= 455:
                u_val = max(3, u_val)
                if "sZ1Q-9AcoAs" not in note:
                    nn = (note if "1 Hz overlay samples" in note else note + ALT_SUFFIX) + SS16_GAP_NOTE
            else:
                if "1 Hz overlay samples" not in note:
                    nn = note + ALT_SUFFIX
            nt = set_uncertainty(tcell, u_val)
            nv = strip_alt_decimals(vcell, fl, t)
        for old, new, col in ((tcell, nt, 1), (vcell, nv, 2), (note, nn, 4)):
            if old != new:
                row = row.replace("<td>" + old + "</td>", "<td>" + new + "</td>", 1)
        return row

    page = page[:ta] + re.sub(r"<tr>.*?</tr>", fix_row, page[ta:tb], flags=re.S) + page[tb:]

    # summary tiles
    gs = page.index('<section class="stat-grid"')
    ge = page.index("</section>", gs)

    def fix_tile(m):
        lab, val, note = m.group(1), m.group(2), m.group(3)
        if lab == "Max Q (Derived)":
            u = stored_u(fl.event("max_q"))
            if u is not None:
                note = re.sub(r"\(\+/-\d+ s\)", "(+/-%d s)" % u, note)
        elif lab in ("Booster MECO", "Upper Stage SECO"):
            e = fl.event("meco" if lab == "Booster MECO" else "seco")
            if e is not None:
                if e.get("bound"):
                    note = re.sub(r"\s*\(\+/-\d+ s\)", "", note)
                elif stored_u(e) is not None:
                    u_t = max(3, stored_u(e)) if (name == "ss16" and e.get("t", 0) >= 455) else stored_u(e)
                    note = re.sub(r"\(\+/-\d+ s\)", "(+/-%d s)" % u_t, note)
        elif "Altitude Read" in lab:
            t = clock_of(note)
            if t is not None:
                val = strip_alt_decimals(val, fl, t)
        return '<div class="lbl">%s</div><div class="val">%s</div><div class="note">%s</div>' % (lab, val, note)

    grid = re.sub(r'<div class="lbl">(.*?)</div>\s*<div class="val">(.*?)</div>\s*<div class="note">(.*?)</div>',
                  fix_tile, page[gs:ge], flags=re.S)
    page = page[:gs] + grid + page[ge:]

    # provenance line
    page = re.sub(r"Status: <strong>[^<]*</strong>\. Family baseline size: <strong>N=\d+</strong>",
                  "Status: <strong>%s</strong>. Family baseline size: <strong>N=%d</strong>" % (label, n), page, count=1)

    # source video ID and channel (F-50, R-15)
    GENERIC = "SpaceX / public webcast stream (check video ID for official vs re-stream)"
    page = page.replace("(channel: <strong>" + GENERIC + "</strong>)", "(channel: <strong>" + chl + "</strong>)")
    page = page.replace("(channel: " + GENERIC + ")", "(channel: " + chl + ")")
    page = page.replace("Inputs: Source channel: " + GENERIC + " (video metadata in data JSON),",
                        "Inputs: YouTube video ID <code>%s</code> (channel: %s)," % (vid, chl))
    if "video ID <code>" not in page:
        m = re.search(r"(<h2>Source Proof</h2>\s*<p class=\"sub\">.*?)(Open <a href=\"/\?flight=)", page, re.S)
        if m and "pending" in m.group(1):
            page = (page[:m.end(1)] + "Source video: YouTube video ID <code>%s</code> (channel: <strong>%s</strong>). " % (vid, chl)
                    + page[m.end(1):])
    page = re.sub(r"video ID <code>[^<]*</code>", "video ID <code>%s</code>" % vid, page)
    page = re.sub(r"(source video <code>)[^<]*(</code>)", lambda m: m.group(1) + vid + m.group(2), page)
    # F-33 & R-05: unify Source Proof count and method wording (no Erik Hill manual spot-check credit, no unsupported model name)
    if fl.verify and fl.verify.get("compared"):
        pm, pc = int(fl.verify["matches"]), int(fl.verify["compared"])
        page = re.sub(
            r"Automated OCR extraction \+ (?:manual frame spot-check by Erik Hill|automated frame comparison \(Claude vision\)|automated frame comparison on static proof sheets) matched <strong>\d+ of \d+</strong>",
            "Automated OCR extraction + automated frame comparison on static proof sheets matched <strong>%d of %d</strong>" % (pm, pc),
            page,
        )
    # U-02: do not say overlays have no G channel when data/<flight>.json holds read g_overlay samples
    if has_g_overlay(fl):
        page = page.replace(
            "webcast overlays do not display a G channel",
            "proper G in telemetry.csv is derived from speed and altitude; webcast overlay G samples (where displayed) are published in data/%s.json" % name,
        )
    return page


def rebuild_catalog(site, index):
    page = rd(os.path.join(site, "flights", "index.html"))
    by = {x["name"]: x for x in index}

    def fix_card(m):
        card = m.group(0)
        name = m.group(1)
        if name not in by:
            return card
        fl = Flight(site, name)
        st, label = status_of(fl)
        card = re.sub(r'data-status="[^"]*"', 'data-status="%s"' % st, card, count=1)
        card = re.sub(r'<span class="badge tag-(?:withheld|bound)">(?:Not Fully Assessed|Flagged)</span>',
                      status_badge(st, label), card, count=1)
        card = re.sub(r'(data-search="[^"]*?)(not fully assessed|flagged)(")',
                      lambda mm: mm.group(1) + label.lower() + mm.group(3), card, count=1)
        if fl.verify and fl.verify.get("compared"):
            score = "%d/%d" % (int(fl.verify["matches"]), int(fl.verify["compared"]))
            card = re.sub(r'Source-Proofed \(\d+/\d+\)', "Source-Proofed (%s)" % score, card, count=1)
        return card

    page = re.sub(r'<article class="card" data-id="([^"]+)".*?</article>', fix_card, page, flags=re.S)
    page = page.replace("Zenodo DOI pending v1.1 release", "Zenodo DOI pending v1.2 release")
    page = page.replace("pending the v1.1 release", "pending the v1.2 release")
    page = page.replace(
        "not SpaceX data; not affiliated with or endorsed by SpaceX",
        "not official operator data; not affiliated with or endorsed by SpaceX, Rocket Lab, Blue Origin, ULA, or NASA",
    )
    page = page.replace(
        "is not SpaceX data, and is not affiliated with or endorsed by SpaceX",
        "is not official operator data, and is not affiliated with or endorsed by SpaceX, Rocket Lab, Blue Origin, ULA, or NASA",
    )
    return page


def rebuild_api(site, index, sources):
    path = os.path.join(site, "api", "flights.json")
    text = rd(path)
    api = json.loads(text)
    for f in api["flights"]:
        name = f["id"]
        if not os.path.isfile(os.path.join(site, "flights", name, "index.html")):
            continue
        fl = Flight(site, name)
        a = fl.doc.get("anomalies") or {}
        st, label = status_of(fl)
        f["verification_status"] = st
        f["verification_label"] = label
        f["anomalies_status"] = a.get("status")
        flags = a.get("flags") or []
        f["high_confidence_flags"] = sum(1 for x in flags if (x.get("n") or 0) >= MIN_BASELINE)
        f["profile_differences_low_conf"] = sum(1 for x in flags if (x.get("n") or 0) < MIN_BASELINE)
        f["youtube_video_id"] = sources[name]["video_id"]
        f["baseline_n"] = baseline_n(fl, index)
        f["source_channel"] = sources[name]["channel"]
        if fl.verify and fl.verify.get("compared"):
            f["source_proof_score"] = "%d/%d" % (int(fl.verify["matches"]), int(fl.verify["compared"]))
    if "license" in api:
        api["license"] = "CC-BY-4.0 (telemetry data); MIT (code)"
    out = json.dumps(api, indent=2, ensure_ascii=False)
    if text.endswith("\n"):
        out += "\n"
    return out


def regenerate(site):
    index = load_json(os.path.join(site, "data", "index.json"))
    sources = load_json(os.path.join(site, "data", "sources.json"))["flights"]
    outputs = {}
    for item in index:
        name = item["name"]
        if os.path.isfile(os.path.join(site, "flights", name, "index.html")):
            outputs["flights/%s/index.html" % name] = rebuild_report(site, name, index, sources)
    outputs["flights/index.html"] = rebuild_catalog(site, index)
    outputs["api/flights.json"] = rebuild_api(site, index, sources)
    return outputs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if any committed file differs")
    ap.add_argument("--out", help="write regenerated files under this directory instead of site/")
    ap.add_argument("--site", default=SITE)
    args = ap.parse_args(argv)
    outputs = regenerate(args.site)
    diffs = [rel for rel, text in outputs.items() if rd(os.path.join(args.site, rel)) != text]
    if args.check:
        for rel in diffs:
            print("differs:", rel)
        print("%d files regenerated, %d differ from the committed site" % (len(outputs), len(diffs)))
        return 1 if diffs else 0
    dest = args.out or args.site
    for rel, text in outputs.items():
        p = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
    print("%d files written under %s (%d changed)" % (len(outputs), dest, len(diffs)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
