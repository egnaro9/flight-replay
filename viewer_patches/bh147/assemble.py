#!/usr/bin/env python3
"""Assemble the next Flight Replay stage tree from the new-launch ready queue. Never deploys.

usage: assemble.py --base BASE_TREE --out OUT_TREE [--queue MANIFEST] [--tag v=YYYYMMDDX]

Copies BASE_TREE to OUT_TREE, adds every ready flight with the same steps bh141 used for v=20261229l
(GCAT launch time and tag, source credit, CSV with video_t_s last, family baseline, report page, catalog,
API, sitemap, llms.txt), then runs the bh140 Round 5 post-processing and viewer patch, restores the base
ss16.json, fixes credits and apogee notes, and optionally bumps the build tag. Launch Library 2 ids are
written beside OUT_TREE (OUT_TREE + '.ll2_ids.json'), not inside it, so nothing new is published by accident.
"""
import argparse, copy, datetime as dt, html, importlib.util, json, math, os, re, shutil, subprocess, sys

NL = "/workspace/flight-replay-archive/new_launches"
VENVPY = "/workspace/flight-replay/venv/bin/python3"
R5 = "/workspace/flight-replay-r3/viewer_patches/bh140"

ap = argparse.ArgumentParser()
ap.add_argument("--base", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--queue", default=os.path.join(NL, "ready_queue", "manifest.json"))
ap.add_argument("--tag", default=None)
a = ap.parse_args()
BASE = os.path.abspath(a.base).rstrip("/")
S = os.path.abspath(a.out).rstrip("/") + "/"
assert BASE != S.rstrip("/"), "out must differ from base"
if os.path.exists(S):
    shutil.rmtree(S)
subprocess.run(["cp", "-a", BASE, S.rstrip("/")], check=True)
print(f"copied base {BASE} -> {S}")

q = json.load(open(a.queue)) if os.path.exists(a.queue) else {"ready": []}
ready = q.get("ready", [])
idx = json.load(open(S + "data/index.json"))
existing = {e["name"] for e in idx}
ADDED = []

sys.path.insert(0, "/workspace/flight-replay-archive")
import generate_seo_pages as G
spec = importlib.util.spec_from_file_location("v", "/workspace/flight-replay-r3/viewer_patches/bh110/tools/video_t_s.py")
V = importlib.util.module_from_spec(spec); spec.loader.exec_module(V)


def g_series(doc, vid):
    v = doc["vehicles"].get(vid)
    if not v:
        return {}
    return {int(round(t)): g for t, g in zip(v["t"], v.get("proper_g") or []) if t is not None}


def cutoff(doc, ev):
    if ev.get("bound"):
        return None
    lo = 0.6 if ev["key"] == "meco" else 0.25
    g = g_series(doc, ev["vehicle"]); t = int(round(ev["t"]))
    for k in range(t, t + 60):
        if k not in g or g[k] is None:
            return None
        if g[k] < lo:
            return max(1, k - t)
    return None


def maxq_u(ev):
    w = ev.get("window")
    if not w:
        return 1
    t = ev["t"]
    return max(1, int(math.ceil(max(t - w[0], w[1] - t))))


def utc_title(title, iso):
    d = dt.date.fromisoformat(iso[:10])
    lbl = d.strftime("%b ") + str(d.day) + d.strftime(" %Y UTC")
    m = re.search(r"\([A-Z][a-z]{2}\s+\d{1,2}\s+\d{4}(?:\s+UTC)?\)", title)
    return title[:m.start()] + f"({lbl})" + title[m.end():] if m else title


def precision(iso):
    if iso.endswith(":00Z"):
        return "minute", iso[:16].replace("T", " ") + " UTC"
    return "second", iso[:19].replace("T", " ") + " UTC"


def add_uncertainty(d):
    for ev in d.get("events", []):
        k = ev["key"]
        if k in ("liftoff", "apogee"):
            ev["time_uncertainty_s"] = 1; ev["time_uncertainty_basis"] = "1 Hz overlay sampling"
        elif k == "max_q":
            ev["time_uncertainty_s"] = maxq_u(ev)
            ev["time_uncertainty_basis"] = "largest distance from the window midpoint to an edge of this flight's >=99 percent peak window, at least 1 s"
        elif k in ("meco", "seco"):
            u = cutoff(d, ev)
            if u is not None:
                ev["time_uncertainty_s"] = u
                ev["time_uncertainty_basis"] = "seconds from this time until derived proper g falls below the cutoff threshold"
            elif ev.get("bound"):
                ev["time_uncertainty_s"] = None
                ev["time_uncertainty_basis"] = "lower bound: the cutoff is at or after this time"


def entry(s):
    dd = json.load(open(S + "data/" + s + ".json")); mm = dd["meta"]
    return {"name": s, "title": mm["title"], "family": mm["family"], "file": s + ".json",
            "verification_status": "not_fully_assessed", "verification_label": "Not Fully Assessed",
            "launch_utc": mm["launch_utc"], "launch_utc_precision": mm["launch_utc_precision"], "launch_utc_display": mm["launch_utc_display"]}


sources = json.load(open(S + "data/sources.json"))
for r in sorted(ready, key=lambda x: x["launch_utc"]):
    slug = r["slug"]
    assert slug not in existing, f"duplicate {slug}"
    assert all(r["gates"].values()), f"{slug} has failing gates: {r['gates']}"
    SRC = r["run_dir"].rstrip("/") + "/"
    d = json.load(open(SRC + "telemetry.json"))
    m = d["meta"]
    g = r["gcat"]
    if g["status"] == "listed":
        m["launch_utc_source"] = "GCAT %s (J. McDowell, planet4589.org/space/gcat: %s)" % (g["tag"], g["gdate"])
        m["gcat_tag"] = g["tag"]
        m["launch_utc"] = g.get("launch_utc") or r["launch_utc"]
    else:
        m["launch_utc_source"] = "Launch Library 2 NET %s (GCAT had not listed this launch when staged; replace with the GCAT tag once listed)" % r["launch_utc"]
        m["gcat_tag"] = None
        m["launch_utc"] = r["launch_utc"]
    m["title"] = utc_title(m["title"], m["launch_utc"])
    prec, disp = precision(m["launch_utc"])
    m["launch_utc_precision"] = prec
    m["launch_utc_display"] = disp
    if r.get("site_info"):
        m["site"]["name"] = r["site_info"]["name"]
    fam = m["family"]
    if fam == "newglenn":
        m["provider"] = "Blue Origin"; m["vehicle"] = "New Glenn"
        ng2 = json.load(open(S + "data/bo_newglenn_ng2.json"))
        d["anomalies"] = copy.deepcopy(ng2["anomalies"])
    elif fam == "electron":
        m["provider"] = "Rocket Lab"; m["vehicle"] = "Electron"
    else:
        m["provider"] = "SpaceX"; m["vehicle"] = "Falcon 9"
    src = r["source"]
    if src.get("platform") == "x":
        m["source_url"] = src.get("url") or ("https://x.com/i/broadcasts/" + src["video_id"])
    else:
        m["source_url"] = "https://www.youtube.com/watch?v=" + src["video_id"]
    add_uncertainty(d)
    open(S + "data/" + slug + ".json", "w", encoding="utf-8").write(json.dumps(d, separators=(",", ":"), ensure_ascii=False))
    shutil.copy2(SRC + "insights.json", S + "data/" + slug + ".insights.json")
    sources["flights"][slug] = {"video_id": src["video_id"], "channel": src["channel"], "video_title": src["video_title"],
                                "official": bool(src.get("official")), "video_id_record": ("new_launches pipeline (official SpaceX webcast broadcast on X, listed by Launch Library 2; broadcast id stored as video_id)"
                                                                               if src.get("platform") == "x" else "new_launches pipeline (Launch Library 2 vidURLs / channel listing, checked by oEmbed)"),
                                **({"platform": "x", "url": m["source_url"]} if src.get("platform") == "x" else {})}
    tel = json.load(open(S + "data/" + slug + ".json"))
    txt = V.add_column(G.build_telemetry_csv(tel), tel, None)
    os.makedirs(S + "flights/" + slug, exist_ok=True)
    open(S + "flights/" + slug + "/telemetry.csv", "w", encoding="utf-8").write(txt)
    assert txt.splitlines()[0].endswith(",video_t_s"), slug
    if fam == "newglenn":
        pos = next(i for i, e in enumerate(idx) if e["family"] == "newglenn")
        j = pos
        while j < len(idx) and idx[j]["family"] == "newglenn" and (idx[j].get("launch_utc") or "") > m["launch_utc"]:
            j += 1
        idx.insert(j, entry(slug))
    elif fam == "electron":
        pos = next(i for i, e in enumerate(idx) if e["name"] == "rl_electron_n101")
        j = pos + 1
        while j < len(idx) and idx[j]["family"] == "electron" and idx[j]["launch_utc"] > m["launch_utc"]:
            j += 1
        idx.insert(j, entry(slug))
    else:
        pos = next(i for i, e in enumerate(idx) if e["family"] == "falcon" and e.get("launch_utc"))
        j = pos
        while j < len(idx) and idx[j]["family"] == "falcon" and (idx[j].get("launch_utc") or "") > m["launch_utc"]:
            j += 1
        idx.insert(j, entry(slug))
    existing.add(slug)
    ADDED.append(slug)
    print(f"staged {slug} ({fam})")

json.dump(sources, open(S + "data/sources.json", "w"), indent=1, ensure_ascii=False)
open(S + "data/sources.json", "a").write("\n")
json.dump(idx, open(S + "data/index.json", "w"), separators=(",", ":"))
json.dump(ADDED, open(S.rstrip("/") + ".added.json", "w"), indent=1)
print("index total", len(idx), "added", len(ADDED))

if ADDED:
    fb = open("/workspace/bh141-work/family_baseline_stage.py").read()
    fb = fb.replace("/workspace/bh141-work/stage_site", S.rstrip("/"))
    fbp = S.rstrip("/") + ".family_baseline_stage.py"
    open(fbp, "w").write(fb)
    subprocess.run([VENVPY, fbp], check=True)
    shutil.copy2(BASE + "/data/ss16.json", S + "data/ss16.json")

    # report pages
    sys.path.insert(0, "/workspace/bh128-work")
    import page_tpl
    page_tpl.S = S

    def hu(x, dd=0):
        f = 10 ** dd
        return math.copysign(math.floor(abs(x) * f + 0.5) / f, x)

    def clock(t):
        t = int(round(t)); return "T+%02d:%02d:%02d" % (t // 3600, (t % 3600) // 60, t % 60)

    def esc(s):
        return html.escape(str(s), quote=False)

    def ev(d, k):
        return next((e for e in d["events"] if e["key"] == k), None)

    DET = page_tpl.DET; DER = page_tpl.DER
    for slug in ADDED:
        if slug.startswith("rl-"):
            d = json.load(open(S + "data/" + slug + ".json")); m = d["meta"]
            tpl = open(S + "flights/rl_electron_n101/index.html", encoding="utf-8").read()
            td = json.load(open(S + "data/rl_electron_n101.json"))["meta"]
            page = tpl.replace("rl_electron_n101", slug)
            page = page.replace(esc(td["title"]), esc(m["title"])).replace(td["title"], m["title"])
            page = page.replace('<span class="badge tag-exact">Source-Proofed (17/18)</span>', "")
            mq = ev(d, "max_q"); meco = ev(d, "meco"); seco = ev(d, "seco"); apo = ev(d, "apogee")
            desc = "%s webcast-read launch telemetry from public webcast overlays. Max Q %d kPa. Replay in 3D globe or chase mode." % (esc(m["title"]), int(hu(hu(mq["value"], 1))))
            page = re.sub(r'(<meta name="description" content=")[^"]*(")', lambda x: x.group(1) + desc + x.group(2), page)
            page = re.sub(r'(<meta property="og:description" content=")[^"]*(")', lambda x: x.group(1) + desc + x.group(2), page)
            page = re.sub(r'(\n  "description": ")[^"]*(")', lambda x: x.group(1) + desc + x.group(2), page)
            disp = m["launch_utc_display"] + (" (minute precision)" if m.get("launch_utc_precision") == "minute" else "")
            page = re.sub(r"Launch UTC: [^|]*\|", "Launch UTC: %s |" % esc(disp), page)
            page = page.replace(esc(td["site"]["name"]), esc(m["site"]["name"]))
            ts = [t for v in d["vehicles"].values() for t in v["t"] if t is not None]
            alt = max(x for v in d["vehicles"].values() for x in v["alt_km"] if x is not None)
            spd = max(x for v in d["vehicles"].values() for x in v["speed_kmh"] if x is not None)
            page = re.sub(r"T\+00:00:00 to T\+\d{2}:\d{2}:\d{2} \(\d+ s\)", "T+00:00:00 to %s (%d s)" % (clock(max(ts)), int(round(max(ts)))), page)
            page = re.sub(r'(<div class="lbl">Duration</div><div class="val">)[^<]*(</div>)', lambda x: x.group(1) + "%d s" % int(round(max(ts))) + x.group(2), page)
            page = re.sub(r'(<div class="lbl">Peak Altitude</div><div class="val">)[^<]*(</div>)', lambda x: x.group(1) + "%.1f km" % hu(alt, 1) + x.group(2), page)
            page = re.sub(r'(<div class="lbl">Peak Speed</div><div class="val">)[^<]*(</div>)', lambda x: x.group(1) + "%s km/h" % "{:,}".format(int(hu(spd))) + x.group(2), page)
            page = re.sub(r'(<div class="lbl">Max Q</div><div class="val">)[^<]*(</div>)', lambda x: x.group(1) + "%.1f kPa" % hu(mq["value"], 1) + x.group(2), page)
            rows = ["<tr><td>Liftoff</td><td>%s</td><td>--</td><td>%s</td></tr>" % (clock(0), DET)]
            if mq: rows.append("<tr><td>Max Q</td><td>%s</td><td>%.1f kPa</td><td>%s</td></tr>" % (clock(mq["t"]), hu(mq["value"], 1), DER))
            if meco: rows.append("<tr><td>MECO</td><td>%s</td><td>%s km/h</td><td>%s</td></tr>" % (clock(meco["t"]), "{:,}".format(int(hu(meco["value"]))), DET))
            if seco: rows.append("<tr><td>SECO</td><td>%s</td><td>%s km/h</td><td>%s</td></tr>" % (clock(seco["t"]), "{:,}".format(int(hu(seco["value"]))), DET))
            if apo: rows.append("<tr><td>Apogee</td><td>%s</td><td>%.1f km</td><td>%s</td></tr>" % (clock(apo["t"]), hu(apo["value"], 1), DET))
            page = re.sub(r"(<tbody>).*?(</tbody>)", lambda x: x.group(1) + "\n      " + "\n      ".join(rows) + "\n    " + x.group(2), page, count=1, flags=re.S)
            src = json.load(open(S + "data/sources.json"))["flights"][slug]
            chan = src["channel"] + (" (official webcast)" if src.get("official") else "")
            aa = page.index("<h2>Source Proof</h2>"); bb = page.index("<h2>Provenance &amp; Verification</h2>")
            page = page[:aa] + '<h2>Source Proof</h2>\n  <p class="sub">Automated webcast HUD proof stills for this flight are pending; telemetry was extracted by OCR from the public webcast stream (channel: <strong>%s</strong>). Open <a href="/?flight=%s&amp;proof=1&amp;split=1">Proof Mode</a> to compare against a local video file.</p>\n\n  ' % (esc(chan), slug) + page[bb:]
            page = page.replace(', <a href="/verify/%s.json">verify/%s.json</a>' % (slug, slug), "")
            page = re.sub(r"channel: [^)<]*\)", "channel: %s)" % esc(chan), page)
            page = re.sub(r"video ID <code>[^<]*</code>", "video ID <code>%s</code>" % src["video_id"], page)
            open(S + "flights/" + slug + "/index.html", "w", encoding="utf-8").write(page)
            print("page ok (Electron)", slug)
        elif slug.startswith("bo_newglenn_"):
            ng = open("/workspace/bh141-work/scripts/newglenn_page.py").read().replace("/workspace/bh141-work/stage_site/", S).replace("slug='bo_newglenn_ng1'", "slug=%r" % slug)
            p = S.rstrip("/") + ".newglenn_page_%s.py" % slug
            open(p, "w").write(ng)
            subprocess.run([VENVPY, p], check=True)
        else:
            d = json.load(open(S + "data/" + slug + ".json"))
            has_mq = any(e.get("key") == "max_q" for e in d.get("events", []))
            tpl_s = "f9-20250528-starlink-10-32" if has_mq else "f9-20251014-amazon-leo"
            page = page_tpl.build(slug, tpl_s, withheld=(not has_mq))
            open(S + "flights/" + slug + "/index.html", "w", encoding="utf-8").write(page)
            print("page ok (F9)", slug)

    # catalog, API, sitemap, llms.txt, home counts: derived from the base tree counts
    base_idx = json.load(open(BASE + "/data/index.json"))
    base_api = json.load(open(BASE + "/api/flights.json"))
    T0, W0 = len(base_idx), len(base_api["flights"])
    F0 = sum(1 for e in base_idx if e["family"] == "falcon")
    E0 = sum(1 for e in base_idx if e["family"] == "electron")
    T, W = len(idx), W0 + len(ADDED)
    F = F0 + sum(1 for s in ADDED if s.startswith("f9-"))
    E = E0 + sum(1 for s in ADDED if s.startswith("rl-"))
    NS = sum(1 for e in idx if e["family"] == "starship")
    cat = open("/workspace/bh141-work/scripts/catalog.py").read()
    cat = cat.replace("S='/workspace/bh141-work/stage_site/'", "S=%r" % S)
    cat = cat.replace("added=json.load(open('/workspace/bh141-work/added.json'))", "added=%r" % ADDED)
    cat = cat.replace("W=321+len(added); T=323+len(added); F=279+sum(1 for s in added if s.startswith('f9-')); E=35+sum(1 for s in added if s.startswith('rl-'))",
                      "W=%d+len(added); T=%d+len(added); F=%d+sum(1 for s in added if s.startswith('f9-')); E=%d+sum(1 for s in added if s.startswith('rl-'))" % (W0, T0, F0, E0))
    for old, new in [
        ("Browse 321 webcast-read launch telemetry replays (6 Starship, 279 Falcon 9, 35 Rocket Lab Electron,", "Browse %d webcast-read launch telemetry replays (%d Starship, %d Falcon 9, %d Rocket Lab Electron," % (W0, NS, F0, E0)),
        ("Catalog of 321 Starship", "Catalog of %d Starship" % W0),
        ('<div class="lbl">Webcast Reports</div><div class="val">321</div><div class="note">Plus 2 NASA in 3D (323 total)</div>', '<div class="lbl">Webcast Reports</div><div class="val">%d</div><div class="note">Plus 2 NASA in 3D (%d total)</div>' % (W0, T0)),
        ('<div class="lbl">Falcon 9</div><div class="val">279</div>', '<div class="lbl">Falcon 9</div><div class="val">%d</div>' % F0),
        ("Showing 321 of 321 flights", "Showing %d of %d flights" % (W0, W0)),
        ("(0 of 321 currently pass all criteria", "(0 of %d currently pass all criteria" % W0),
        (", 323 flights total. Filter by", ", %d flights total. Filter by" % T0),
        ("'321 webcast-read flights'", "'%d webcast-read flights'" % W0),
        ("## Webcast Telemetry Catalog (321 webcast-read flights; plus 2 NASA flight-report replays Artemis I and Apollo 11 in the 3D viewer, 323 total)",
         "## Webcast Telemetry Catalog (%d webcast-read flights; plus 2 NASA flight-report replays Artemis I and Apollo 11 in the 3D viewer, %d total)" % (W0, T0)),
        ("hp.replace('321 webcast-read flights','%d webcast-read flights'%W).replace('323 flights total','%d flights total'%T).replace('323 Flights','%d Flights'%T).replace('for 323 flights across','for %d flights across'%T).replace('Covers 323 flights','Covers %d flights'%T)",
         "hp.replace('%d webcast-read flights','%%d webcast-read flights'%%W).replace('%d flights total','%%d flights total'%%T).replace('%d Flights','%%d Flights'%%T).replace('for %d flights across','for %%d flights across'%%T).replace('Covers %d flights','Covers %%d flights'%%T)" % (W0, T0, T0, T0, T0)),
        ("replace('Open 3D Viewer (323 Flights)','Open 3D Viewer (%d Flights)'%T)", "replace('Open 3D Viewer (%d Flights)','Open 3D Viewer (%%d Flights)'%%T)" % T0),
    ]:
        if old not in cat:
            print("WARN catalog pattern missing:", old[:70])
        cat = cat.replace(old, new)
    # catalog.py's home page and 404 count updates look for the bh141 base literals (321/323). When the base tree
    # already carries newer counts, retarget those literals to the counts actually present in the base home page.
    _hp0 = open(BASE + "/index.html", encoding="utf-8").read()
    _mw = re.search(r"(\d+) webcast-read flights", _hp0)
    _mt = re.search(r"(\d+) flights total", _hp0)
    if _mw and _mt:
        _bw, _bt = _mw.group(1), _mt.group(1)
        cat = cat.replace("hp=hp.replace('321 webcast-read flights','%d webcast-read flights'%W)", "hp=hp.replace('%s webcast-read flights','%%d webcast-read flights'%%W)" % _bw)
        for _lit in ("323 flights total", "323 Flights", "for 323 flights across", "Covers 323 flights"):
            cat = cat.replace("'" + _lit + "'", "'" + _lit.replace("323", _bt) + "'", 1)
        _p404 = open(BASE + "/404.html", encoding="utf-8").read()
        _m4 = re.search(r"Open 3D Viewer \((\d+) Flights\)", _p404)
        if _m4:
            cat = cat.replace("replace('Open 3D Viewer (323 Flights)'", "replace('Open 3D Viewer (%s Flights)'" % _m4.group(1))
        print("catalog count literals retargeted to base home page: webcast %s, total %s" % (_bw, _bt))
    cp = S.rstrip("/") + ".catalog.py"
    open(cp, "w").write(cat)
    subprocess.run(["python3", cp], check=True)

subprocess.run([VENVPY, os.path.join(R5, "postprocess_round5.py"), S.rstrip("/")], check=True)
_pv = subprocess.run([VENVPY, os.path.join(R5, "patch_viewer.py"), S.rstrip("/")])
if _pv.returncode != 0:
    # bh142 batch 2 rewrote globe.js code that bh140 patch_viewer.py looks for. If every viewer file still equals the
    # deployed base, the bh140 viewer patch is already contained in the base (via bh142) and nothing was half-patched.
    _vf = ["app.js", "globe.js", "hud.js", "sim_vehicles.js", "compare/index.html"]  # index.html differs from base by design (counts, new cards)
    _diff = [f for f in _vf if os.path.exists(S + f) and open(S + f, "rb").read() != open(BASE + "/" + f, "rb").read()]
    if _diff:
        raise SystemExit("bh140 patch_viewer.py failed and changed viewer files %s; stopping" % _diff)
    print("bh140 patch_viewer.py: patterns superseded by later deployed patches; viewer files identical to base, continuing")
shutil.copy2(BASE + "/data/ss16.json", S + "data/ss16.json")

if ADDED:
    for name in ["fix_apogee_notes.py", "fix_credits_compare.py"]:
        src = open("/workspace/bh141-work/scripts/" + name).read()
        # fix_credits_compare.py builds its site path as W + 'stage_site/', so give it a work dir that holds a stage_site symlink
        wk = S.rstrip("/") + ".work/"
        os.makedirs(wk, exist_ok=True)
        link = wk + "stage_site"
        if os.path.islink(link) or os.path.exists(link):
            os.remove(link)
        os.symlink(S.rstrip("/"), link)
        src = src.replace("/workspace/bh141-work/stage_site/", S).replace("W = '/workspace/bh141-work/'", "W = %r" % wk)
        src = src.replace("json.load(open(W + 'added.json'))", "json.load(open(%r))" % (S.rstrip("/") + ".added.json"))
        src = src.replace("json.load(open('/workspace/bh141-work/added.json'))", "json.load(open(%r))" % (S.rstrip("/") + ".added.json"))
        os.makedirs(S.rstrip("/") + ".work", exist_ok=True)
        p = S.rstrip("/") + ".work/" + name
        open(p, "w").write(src)
        subprocess.run([VENVPY, p], check=True)

# bh142 Round 5 batch 2 patches (live v=20261229m): data/report/llms post-processing, then frontend patches.
# Both are idempotent, so on a bh142 base they only touch what the new flights added (tool version, llms counts).
B142 = "/workspace/flight-replay-r3/viewer_patches/bh142"
for script in ["postprocess_batch2_data.py", "patch_batch2_frontend.py"]:
    subprocess.run([VENVPY, os.path.join(B142, script), S.rstrip("/")], check=True)
    print("applied bh142", script)

_protected_rel = set()
for _e in idx:
    if _e.get("partial_replay"):
        _protected_rel.add("data/" + _e["file"])
        _protected_rel.add("flights/" + _e["name"] + "/index.html")
        _protected_rel.add("flights/" + _e["name"] + "/telemetry.csv")
    elif _e.get("family") in ("saturnv", "sls"):
        _protected_rel.add("data/" + _e["file"])

if a.tag:
    tags = set()
    for root, dirs, files in os.walk(BASE):
        for fn in files:
            if fn.endswith((".html", ".js")):
                try:
                    tags |= set(re.findall(r"v=2026\d{4}[a-z]", open(os.path.join(root, fn), encoding="utf-8", errors="ignore").read()))
                except Exception:
                    pass
    n = 0
    for root, dirs, files in os.walk(S):
        for fn in files:
            if fn.endswith((".html", ".js", ".css", ".json", ".txt", ".xml")):
                p = os.path.join(root, fn)
                if p == S + "data/ss16.json":
                    continue
                rel = os.path.relpath(p, S)
                if rel in _protected_rel:
                    continue
                t = open(p, encoding="utf-8", errors="ignore").read()
                t2 = t
                for tg in tags:
                    if tg != a.tag:
                        t2 = t2.replace(tg, a.tag)
                if t2 != t:
                    open(p, "w", encoding="utf-8").write(t2); n += 1
    print(f"build tag {sorted(tags)} -> {a.tag} in {n} files")

# LL2 ids beside the tree
ids = json.load(open(os.path.join(NL, "ll2_ids_staged.json"))) if os.path.exists(os.path.join(NL, "ll2_ids_staged.json")) else None
if ids:
    shutil.copy2(os.path.join(NL, "ll2_ids_staged.json"), S.rstrip("/") + ".ll2_ids.json")
# X broadcast sources: the page label "video ID" becomes "broadcast ID" and gets a link to the broadcast
_srcs = json.load(open(S + "data/sources.json"))["flights"]
for slug in ADDED:
    src = _srcs.get(slug, {})
    if src.get("platform") != "x":
        continue
    p = S + "flights/" + slug + "/index.html"
    h = open(p, encoding="utf-8").read()
    bid = src["video_id"]
    h2 = h.replace("video ID <code>%s</code>" % bid, 'broadcast ID <code>%s</code> (<a href="%s" rel="noopener">%s</a>)' % (bid, src.get("url"), src.get("url")))
    open(p, "w", encoding="utf-8").write(h2)
    print("x source credit label", slug, "changed" if h2 != h else "NOT FOUND")

print("assemble done:", S, "added", ADDED)
