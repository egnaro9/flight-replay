
# R7_PHYSICS_GATE: enforce X-02 physics gate and reject generic slugs on newly assembled flights
def _r7_validate_slug(slug):
    GENERIC = {"nrol", "starlink", "falcon", "falcon9", "electron", "newglenn", "starship", "unknown", "mission", "launch"}
    if not slug or slug in GENERIC or len(slug) < 6 or not re.search(r"\d", slug):
        raise SystemExit(f"R7 slug guard: refusing generic slug {slug!r}")

# R10_CLIMB_SPEED_GATE (Z-05): vertical climb rate cannot exceed total speed (with 1.05 km rounding tolerance)
def _r10_climb_speed_pass(tr):
    ts = tr.get("t") or []
    alts = tr.get("alt_km") or []
    spds = tr.get("speed_kmh") or []
    ast = tr.get("alt_status") or ["read"] * len(ts)
    sst = tr.get("speed_status") or ["read"] * len(ts)
    tr["alt_status"] = ast
    bad = {"missing", "dropped", "gap", "rejected", "withheld"}
    def vmax_kms(i, j):
        dt = ts[j] - ts[i]
        if dt <= 0: return None
        si = spds[i] if (i < len(spds) and spds[i] is not None and (i >= len(sst) or sst[i] not in bad)) else None
        sj = spds[j] if (j < len(spds) and spds[j] is not None and (j >= len(sst) or sst[j] not in bad)) else None
        if si is not None and sj is not None: return max(si, sj) / 3600.0
        if dt <= 3 and (si is not None or sj is not None): return (si if si is not None else sj) / 3600.0
        return None
    def pair_ok(i, j):
        vm = vmax_kms(i, j)
        if vm is None: return True
        return abs(alts[j] - alts[i]) <= vm * (ts[j] - ts[i]) + 1.05
    rej = 0
    for _ in range(200):
        vis = [i for i in range(min(len(ts), len(alts))) if alts[i] is not None and (i >= len(ast) or ast[i] not in bad)]
        hit = False
        for k in range(len(vis) - 1):
            p, q = vis[k], vis[k + 1]
            if not pair_ok(p, q):
                r = vis[k + 2] if k + 2 < len(vis) else None
                o = vis[k - 1] if k - 1 >= 0 else None
                sp_p = spds[p] if (p < len(spds) and spds[p] is not None and (p >= len(sst) or sst[p] not in bad)) else None
                sp_q = spds[q] if (q < len(spds) and spds[q] is not None and (q >= len(sst) or sst[q] not in bad)) else None
                if k == 0 and sp_p is None and sp_q is not None and r is not None and pair_ok(q, r):
                    pick = p
                elif r is not None and pair_ok(p, r):
                    pick = q
                elif o is not None and pair_ok(o, q):
                    pick = p
                elif k == 0 and r is not None and pair_ok(q, r):
                    pick = p
                elif ast[p] in ("filled", "model") and ast[q] == "read":
                    pick = p
                elif ast[q] in ("filled", "model") and ast[p] == "read":
                    pick = q
                elif r is not None and pair_ok(q, r) and (o is None or alts[o] == alts[p]):
                    pick = p
                else:
                    pick = q
                alts[pick] = None
                if pick < len(ast): ast[pick] = "rejected"
                if "q_kpa" in tr and pick < len(tr["q_kpa"]): tr["q_kpa"][pick] = None
                rej += 1; hit = True; break
        if not hit: break
    return rej

def _r7_physics_gate_flight(d):
    import importlib.util
    spec = importlib.util.spec_from_file_location("apply_r7_fixes", "/workspace/flight-replay-archive/critic_r7_fix/apply_r7_fixes.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    tot_a = tot_s = 0
    for vk, tr in (d.get("vehicles") or {}).items():
        ra, rs = mod.physics_gate_track(tr)
        ra += _r10_climb_speed_pass(tr)
        tot_a += ra; tot_s += rs
    if tot_a or tot_s:
        warns = list(d.get("warnings") or [])
        warns.append(f"Physics gate rejected {tot_a} altitude and {tot_s} speed readings exceeding physical limits.")
        d["warnings"] = warns
    return tot_a, tot_s

#!/usr/bin/env python3
"""Assemble the next Flight Replay stage tree from the new-launch ready queue. Never deploys.

usage: assemble.py --base BASE_TREE --out OUT_TREE [--queue MANIFEST] [--tag v=YYYYMMDDX]

Copies BASE_TREE (whose deployed viewer is authoritative) to OUT_TREE, adds endings and critic round 6 report/API
data, and adds every ready flight with the same steps bh141 used for v=20261229l
(GCAT launch time and tag, source credit, CSV with video_t_s last, family baseline, report page, catalog,
API, sitemap, llms.txt), then runs the bh140 Round 5 post-processing and viewer patch, restores the base
ss16.json, fixes credits and apogee notes, and optionally bumps the build tag. Launch Library 2 ids are
written beside OUT_TREE (OUT_TREE + '.ll2_ids.json'), not inside it, so nothing new is published by accident.
"""
import argparse, ast, copy, datetime as dt, html, importlib.util, json, math, os, re, shutil, subprocess, sys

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


# The queue can still list flights that were deployed after the previous queue refresh.
# Leave those base flights untouched; duplicate entries within the queue remain errors.
_base_names = set(existing)
_pending = []
for _r in ready:
    if _r["slug"] in _base_names:
        assert all(_r["gates"].values()), f"{_r['slug']} has failing gates: {_r['gates']}"
        print(f"SKIPPED queued flight {_r['slug']}: already present in the base tree")
    else:
        _pending.append(_r)
ready = _pending

sources = json.load(open(S + "data/sources.json"))
for r in sorted(ready, key=lambda x: x["launch_utc"]):
    slug = r["slug"]
    assert slug not in existing, f"duplicate {slug}"
    _r7_validate_slug(slug)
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
    _r7_physics_gate_flight(d)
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
# Always give a newly assembled batch its own build tag, even when --tag is omitted.
import importlib.util as _bt_util
_bt_spec = _bt_util.spec_from_file_location("flight_replay_build_tag", os.path.join(NL, "lib", "build_tag.py"))
_bt = _bt_util.module_from_spec(_bt_spec)
_bt_spec.loader.exec_module(_bt)
if a.tag:
    a.tag = "v=" + _bt.bare(a.tag)
elif ADDED:
    a.tag = _bt.next_build_tag(BASE)
    print("auto build tag", a.tag)
if ADDED and a.tag:
    _bt_base = json.load(open(os.path.join(BASE, "api", "flights.json"), encoding="utf-8")).get("build") or ""
    if _bt.bare(a.tag) <= _bt_base:
        raise SystemExit(f"build tag {a.tag} must be newer than base build {_bt_base}")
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
    sys.path.insert(0, "/workspace/flight-replay-archive/new_launches/lib")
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
    cat = open("/workspace/flight-replay-archive/new_launches/lib/catalog.py").read()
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
LEGACY_APPLIED = []
# The base tree's deployed viewer is authoritative. Reapplying old viewer patches would undo newer releases.
def _viewer_files(root):
    found = set()
    for base_root, dirs, files in os.walk(root):
        for fn in files:
            if fn.endswith((".js", ".mjs", ".css")):
                found.add(os.path.relpath(os.path.join(base_root, fn), root))
    if os.path.isfile(os.path.join(root, "compare", "index.html")):
        found.add(os.path.join("compare", "index.html"))
    return found

def restore_authoritative_viewer(reason):
    changed = []
    for rel in sorted(_viewer_files(BASE)):
        bp = os.path.join(BASE, rel); sp = os.path.join(S, rel)
        bc = open(bp, "rb").read()
        if not os.path.isfile(sp) or open(sp, "rb").read() != bc:
            os.makedirs(os.path.dirname(sp), exist_ok=True)
            shutil.copy2(bp, sp)
            changed.append(rel)
    if changed:
        print(f"restored base viewer files after {reason}: {changed}")

def _legacy_present(script):
    """Count the old patch's resulting code that is still present in the base viewer."""
    try:
        tree = ast.parse(open(script, encoding="utf-8").read())
    except (OSError, SyntaxError):
        return 0, 0
    present = total = 0
    cache = {}
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Call) and getattr(n.func, "id", "") == "replace_once" and len(n.args) >= 4):
            continue
        new, label = n.args[2], n.args[3]
        if not (isinstance(new, ast.Constant) and isinstance(new.value, str) and isinstance(label, ast.Constant) and isinstance(label.value, str)):
            continue
        name = label.value.split(":")[0]
        candidates = [name, "compare/" + name, "sim/" + name]
        for rel in candidates:
            p = os.path.join(BASE, rel)
            if os.path.isfile(p):
                if rel not in cache:
                    cache[rel] = open(p, encoding="utf-8", errors="ignore").read()
                total += 1
                if new.value and new.value in cache[rel]:
                    present += 1
                break
    return present, total

def legacy_viewer_patch(script, label):
    present, total = _legacy_present(script)
    modern = os.path.isfile(os.path.join(BASE, "data", "endings.json")) and os.path.isfile(os.path.join(BASE, "app.js"))
    if (total and present * 2 > total) or modern:
        print(f"SKIPPED obsolete viewer patch {label}: base viewer already contains its effects or later replacements "
              f"({present}/{total} patch results present); base viewer is authoritative")
        return
    if not os.path.isfile(script):
        print(f"SKIPPED obsolete viewer patch {label}: patch script is missing; keeping base viewer")
        return
    print(f"applying viewer patch {label} to base without a newer viewer ({present}/{total} patch results present)")
    sys.stdout.flush()
    try:
        result = subprocess.run([VENVPY, script, S.rstrip("/")])
        rc = result.returncode
    except OSError as ex:
        print(f"WARN {label}: {ex}")
        rc = 1
    if rc != 0:
        restore_authoritative_viewer(label)
        print(f"SKIPPED obsolete viewer patch {label}: exit {rc}; kept the base viewer and continued")
    else:
        # Keep legacy behavior only for genuinely older bases.
        LEGACY_APPLIED.append(label)
    print(f"finished viewer patch {label}")

sys.stdout.flush()
legacy_viewer_patch(os.path.join(R5, "patch_viewer.py"), "bh140/patch_viewer.py")
shutil.copy2(BASE + "/data/ss16.json", S + "data/ss16.json")

if ADDED:
    for name in ["fix_apogee_notes.py", "fix_credits_compare.py"]:
        _script_dir = "/workspace/flight-replay-archive/new_launches/lib/" if name == "fix_credits_compare.py" else "/workspace/bh141-work/scripts/"
        src = open(_script_dir + name).read()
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
subprocess.run([VENVPY, os.path.join(B142, "postprocess_batch2_data.py"), S.rstrip("/")], check=True)
print("applied bh142 postprocess_batch2_data.py")
sys.stdout.flush()
legacy_viewer_patch(os.path.join(B142, "patch_batch2_frontend.py"), "bh142/patch_batch2_frontend.py")

_protected_rel = set()
for _e in idx:
    if _e.get("partial_replay"):
        _protected_rel.add("data/" + _e["file"])
        _protected_rel.add("flights/" + _e["name"] + "/index.html")
        _protected_rel.add("flights/" + _e["name"] + "/telemetry.csv")
    elif _e.get("family") in ("saturnv", "sls"):
        _protected_rel.add("data/" + _e["file"])

# Current flight endings and critic round 6 report/API rules.
ENDINGS_BUILD = "/workspace/flight-replay-archive/endings_build"
R6_SCRIPT = "/workspace/flight-replay-archive/critic_r6_fix/apply_r6_fixes.py"

def _current_tag():
    if a.tag:
        return a.tag[2:] if a.tag.startswith("v=") else a.tag
    hp = open(os.path.join(BASE, "index.html"), encoding="utf-8").read()
    m = re.search(r"\?v=(202[67]\d{4}[a-z0-9]*)", hp)
    assert m, "cannot determine build tag; pass --tag"
    return m.group(1)

if ADDED:
    import tempfile
    endings_path = S + "data/endings.json"
    if os.path.exists(endings_path):
        endings = json.load(open(endings_path, encoding="utf-8"))
        old_endings = copy.deepcopy(endings)
        shared_catalog_path = os.path.join(ENDINGS_BUILD, "endings_catalog.json")
        shared_catalog = json.load(open(shared_catalog_path, encoding="utf-8")) if os.path.exists(shared_catalog_path) else {}
        new_entries = [e for e in idx if e["name"] in set(ADDED)]
        with tempfile.TemporaryDirectory(prefix="endings_", dir=os.path.dirname(S.rstrip("/"))) as tmp:
            os.makedirs(os.path.join(tmp, "data"))
            with open(os.path.join(tmp, "data", "index.json"), "w") as f:
                json.dump([dict(e, file="data/" + e["name"] + ".json") for e in new_entries], f)
            # build_endings.py checks root/<e["file"]> before root/data/<id>.json.
            # Keep the index file names, and link the individual flight files into the temporary tree.
            for e in new_entries:
                shutil.copy2(S + "data/" + e["name"] + ".json", os.path.join(tmp, "data", e["name"] + ".json"))
            generated_path = os.path.join(tmp, "generated.json")
            sys.stdout.flush()
            subprocess.run([VENVPY, os.path.join(ENDINGS_BUILD, "build_endings.py"), tmp, generated_path], check=True)
            generated = json.load(open(generated_path, encoding="utf-8"))

        added_endings = {}
        for e in new_entries:
            slug = e["name"]
            if e.get("family") == "shuttle":
                continue
            end = generated.get(slug)
            if end is None and slug in shared_catalog:
                end = copy.deepcopy(shared_catalog[slug])
            if end is None:
                raise SystemExit(f"{slug}: no verified ending in the satellite catalog; cannot stage this flight without an ending card")
            end = copy.deepcopy(end)
            if end.get("type") == "orbit":
                assert end.get("perigee_km") is not None and end.get("apogee_km") is not None and end.get("inclination_deg") is not None, (slug, end)
                assert 80 <= end["perigee_km"] <= end["apogee_km"], (slug, end)
                # Same classification as critic_r6_fix/update_endings_cat.py.
                if not end.get("payload"):
                    end["payload"] = slug
                pe = float(end["perigee_km"]); apogee = float(end["apogee_km"])
                if pe > 1500:
                    end["orbit_kind"] = "payload_final"
                    if not end.get("note"):
                        end["note"] = "Later catalog orbit after spacecraft orbit-raising; launch vehicle delivered a lower transfer orbit."
                elif apogee > 2000:
                    end["orbit_kind"] = "transfer"
                    if not end.get("note"):
                        end["note"] = "Payload transfer orbit from satellite catalog."
                else:
                    end["orbit_kind"] = "insertion"
            endings[slug] = end
            added_endings[slug] = end
            print(f"ending {slug}: {end.get('type')} {end.get('source')}")
        assert all(endings.get(k) == v for k, v in old_endings.items()), "existing endings changed"
        with open(endings_path, "w", encoding="utf-8") as f:
            f.write(json.dumps(endings, indent=2, sort_keys=True) + "\n")
        with open(S.rstrip("/") + ".endings.json", "w", encoding="utf-8") as f:
            f.write(json.dumps(added_endings, indent=2, sort_keys=True) + "\n")

        # Remove any outcome copied from a template page so round 6 writes this flight's own outcome.
        for slug in ADDED:
            p = S + "flights/" + slug + "/index.html"
            h = open(p, encoding="utf-8").read()
            h2 = re.sub(r"[ \t]*<tr><td>Flight Outcome \([^<]*\)</td>.*?</tr>[ \t]*\n?", "", h, flags=re.S)
            if h2 != h:
                open(p, "w", encoding="utf-8").write(h2)

        # Preserve deployed partial replays and existing report pages across the round 6 rerun.
        protected_snapshot = {}
        for e in idx:
            if e["name"] in set(ADDED):
                continue
            for rel in ("data/" + e["name"] + ".json", "flights/" + e["name"] + "/index.html", "flights/" + e["name"] + "/telemetry.csv"):
                p = S + rel
                if os.path.exists(p):
                    protected_snapshot[rel] = open(p, "rb").read()
        api_before_r6 = json.load(open(S + "api/flights.json", encoding="utf-8"))
        sys.stdout.flush()
        subprocess.run([VENVPY, R6_SCRIPT, S.rstrip("/"), _current_tag(), S.rstrip("/") + ".added.json"], check=True)
        for rel, content in protected_snapshot.items():
            p = S + rel
            if not os.path.exists(p) or open(p, "rb").read() != content:
                open(p, "wb").write(content)
                print("kept existing flight file unchanged across round 6:", rel)

        # Round 6 originally wrote counts for the release in which it was introduced.
        api_path = S + "api/flights.json"
        api_now = json.load(open(api_path, encoding="utf-8"))
        base_api_now = json.load(open(os.path.join(BASE, "api", "flights.json"), encoding="utf-8"))
        note = base_api_now.get("source_note", "")
        w_new = len(api_now["flights"])
        sh_new = sum(1 for e in idx if e.get("family") == "shuttle")
        nasa_new = len(idx) - w_new - sh_new
        if re.match(r"\d+ webcast-read flights plus \d+ NASA flight-report replays and \d+ Space Shuttle planned trajectories", note):
            note = re.sub(
                r"^\d+ webcast-read flights plus \d+ NASA flight-report replays and \d+ Space Shuttle planned trajectories",
                f"{w_new} webcast-read flights plus {nasa_new} NASA flight-report replays and {sh_new} Space Shuttle planned trajectories",
                note, count=1)
            api_now["source_note"] = note
        elif "source_note" in api_before_r6:
            api_now["source_note"] = api_before_r6["source_note"]
        api_now["generated_at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if "count" in api_now:
            api_now["count"] = w_new

        # Keep existing API entries as they were before this final rerun.
        before_by_id = {f["id"]: f for f in api_before_r6["flights"]}
        api_now["flights"] = [before_by_id.get(f["id"], f) if f["id"] not in set(ADDED) else f for f in api_now["flights"]]
        with open(api_path, "w", encoding="utf-8") as f:
            json.dump(api_now, f, indent=2)
            f.write("\n")

        # Synchronize the descriptive home page counts whose wording changed in round 6.
        hp_path = S + "index.html"
        hp = open(hp_path, encoding="utf-8").read()
        b_idx = json.load(open(os.path.join(BASE, "data", "index.json"), encoding="utf-8"))
        b_sh = sum(1 for e in b_idx if e.get("family") == "shuttle")
        b_w = len(base_api_now["flights"])
        replacements = [
            (f"({len(b_idx) - b_sh} flights + {b_sh} Space Shuttle planned trajectories)", f"({len(idx) - sh_new} flights + {sh_new} Space Shuttle planned trajectories)"),
            (f"{len(b_idx) - b_sh} flights plus {b_sh} Space Shuttle planned trajectories", f"{len(idx) - sh_new} flights plus {sh_new} Space Shuttle planned trajectories"),
        ]
        # Apply all replacements in one pass to avoid changing a newly written value again.
        mapping = dict(replacements)
        hp = re.sub("|".join(re.escape(k) for k in sorted(mapping, key=len, reverse=True)), lambda m: mapping[m.group(0)], hp)
        open(hp_path, "w", encoding="utf-8").write(hp)

        # Hard checks for every new flight.
        api_check = {f["id"]: f for f in api_now["flights"]}
        for slug in ADDED:
            assert slug in api_check, f"{slug} missing from API"
            end = endings.get(slug)
            assert end is not None and api_check[slug].get("ending") == end, f"{slug}: API ending mismatch"
            h = open(S + "flights/" + slug + "/index.html", encoding="utf-8").read()
            assert h.count("<td>Flight Outcome (") == 1, f"{slug}: expected one Flight Outcome row"
        print(f"critic round 6 report and API rules applied to {len(ADDED)} new flights")

if not LEGACY_APPLIED:
    restore_authoritative_viewer("data assembly")



def reconcile_existing(BASE, S, ADDED):
    """Keep deployed flight content authoritative while retaining recomputed family baselines."""
    base_idx = json.load(open(os.path.join(BASE, "data", "index.json"), encoding="utf-8"))
    allowed = {"family_baseline_n", "incomplete", "uninformative", "n_event_compared", "baseline", "in_baseline"}
    restored = []
    for e in base_idx:
        fid = e["name"]
        rel = "data/" + e["file"]
        bp, sp = os.path.join(BASE, rel), os.path.join(S, rel)
        if os.path.isfile(bp) and os.path.isfile(sp):
            br = open(bp, "rb").read(); sr = open(sp, "rb").read()
            if br != sr:
                bd = json.loads(br); sd = json.loads(sr)
                changed = [k for k in set(bd) | set(sd) if k != "anomalies" and (k not in bd or k not in sd or bd[k] != sd[k])]
                ba = bd.get("anomalies"); sa = sd.get("anomalies")
                restored_an = []
                if isinstance(ba, dict) and isinstance(sa, dict):
                    restored_an = [k for k in set(ba) | set(sa) if k not in allowed and (k not in ba or k not in sa or ba[k] != sa[k])]
                else:
                    assert ba == sa, f"{fid}: unexpected anomalies structure change"
                if changed or restored_an:
                    for k in changed:
                        if k in bd: sd[k] = bd[k]
                        else: sd.pop(k, None)
                    for k in restored_an:
                        if k in ba: sa[k] = ba[k]
                        else: sa.pop(k, None)
                    if sd == bd:
                        open(sp, "wb").write(br)
                    else:
                        # Preserve the published byte layout and replace only its anomalies object.
                        text = br.decode("utf-8")
                        decoder = json.JSONDecoder()
                        pos = text.index("{") + 1
                        replaced = False
                        while pos < len(text):
                            while pos < len(text) and (text[pos].isspace() or text[pos] == ","):
                                pos += 1
                            if pos >= len(text) or text[pos] == "}":
                                break
                            key, pos = decoder.raw_decode(text, pos)
                            while text[pos].isspace():
                                pos += 1
                            assert text[pos] == ":"
                            pos += 1
                            while text[pos].isspace():
                                pos += 1
                            _, end = decoder.raw_decode(text, pos)
                            if key == "anomalies":
                                original_value = text[pos:end]
                                if "\n" in original_value:
                                    blob = json.dumps(sa, indent=1, ensure_ascii=False)
                                    line_start = text.rfind("\n", 0, pos) + 1
                                    prefix = text[line_start:pos]
                                    indent = prefix[:len(prefix) - len(prefix.lstrip(" "))]
                                    blob = blob.replace("\n", "\n" + indent)
                                else:
                                    separators = (", ", ": ") if '": ' in original_value else (",", ":")
                                    blob = json.dumps(sa, separators=separators, ensure_ascii=False)
                                merged = text[:pos] + blob + text[end:]
                                assert json.loads(merged) == sd, f"{fid}: failed to preserve existing data"
                                open(sp, "w", encoding="utf-8", newline="").write(merged)
                                replaced = True
                                break
                            pos = end
                        assert replaced, f"{fid}: anomalies not found"
                    restored.append(rel + " " + ",".join(sorted(changed + restored_an)))

        rel = f"flights/{fid}/telemetry.csv"
        bp, sp = os.path.join(BASE, rel), os.path.join(S, rel)
        if os.path.isfile(bp) and (not os.path.isfile(sp) or open(bp, "rb").read() != open(sp, "rb").read()):
            shutil.copy2(bp, sp)
            restored.append(rel)

        rel = f"flights/{fid}/index.html"
        bp, sp = os.path.join(BASE, rel), os.path.join(S, rel)
        if os.path.isfile(bp) and os.path.isfile(sp):
            bt = open(bp, encoding="utf-8").read()
            st = open(sp, encoding="utf-8").read()
            if bt == st:
                continue
            if e.get("partial_replay"):
                shutil.copy2(bp, sp)
                continue
            counts = re.findall(r"Family baseline size: <strong>N=(\d+)</strong>", st)
            it = iter(counts)
            base_counts = re.findall(r"Family baseline size: <strong>N=(\d+)</strong>", bt)
            if len(counts) == len(base_counts):
                wanted = re.sub(r"(Family baseline size: <strong>N=)\d+(</strong>)",
                                lambda m: m.group(1) + next(it) + m.group(2), bt)
            else:
                wanted = bt
            # Preserve the established Max Q wording update when the current page already made it.
            if "Max Q Withheld" in wanted and "Max Q Withheld" not in st:
                wanted = wanted.replace("Max Q Withheld", "Max Q not shown")
            if wanted != st:
                open(sp, "w", encoding="utf-8").write(wanted)
                restored.append(rel)
    print(f"preserved existing deployed flight files: {len(restored)} restored or reconciled")
    for rel in restored:
        if not rel.endswith("/index.html"):
            print("  preserved", rel)

    if not ADDED:
        return
    index = json.load(open(os.path.join(S, "data", "index.json"), encoding="utf-8"))
    api_doc = json.load(open(os.path.join(S, "api", "flights.json"), encoding="utf-8"))
    api_ids = {f["id"] for f in api_doc["flights"]}
    total = len(index); webcast = len(api_doc["flights"])
    families = {}
    for e in index:
        families[e["family"]] = families.get(e["family"], 0) + 1

    catp = os.path.join(S, "flights", "index.html")
    ct = open(catp, encoding="utf-8").read()
    ct = re.sub(
        r"(Browse \d+ webcast-read launch telemetry replays \()\d+ Starship, \d+ Falcon 9, \d+ Rocket Lab Electron,",
        lambda m: m.group(1) + f"{families.get('starship', 0)} Starship, {families.get('falcon', 0)} Falcon 9, {families.get('electron', 0)} Rocket Lab Electron,",
        ct)
    def fix_catalog_total(m):
        return re.sub(r"\b\d+ flights total\.", f"{total} flights total.", m.group(0))
    ct = re.sub(r'"description": "Catalog of \d+ Starship[^"]*"', fix_catalog_total, ct)
    ct = re.sub(r'Browse \d+ webcast-read launch telemetry replays[^<"]*', fix_catalog_total, ct)
    for label, fam in [("Starship", "starship"), ("Falcon 9", "falcon"), ("Rocket Lab Electron", "electron"), ("Blue Origin New Glenn", "newglenn")]:
        ct = re.sub(r'(<div class="lbl">' + re.escape(label) + r'</div><div class="val">)\d+(</div>)',
                    lambda m, fam=fam: m.group(1) + str(families.get(fam, 0)) + m.group(2), ct)
    _shown = len(set(re.findall(r'<article class="card" data-id="([^"]+)"', ct))) or webcast
    ct = re.sub(
        r'(<span id="catalog-count"[^>]*>)Showing \d+ of \d+ flights(</span>)',
        lambda m: m.group(1) + f"Showing {_shown} of {_shown} flights" + m.group(2), ct)
    open(catp, "w", encoding="utf-8").write(ct)

    lmp = os.path.join(S, "llms.txt")
    if os.path.isfile(lmp):
        lm = open(lmp, encoding="utf-8").read()
        def fix_lm(m):
            line = m.group(0)
            line = re.sub(r"\( *\d+ webcast-read flights", f"({webcast} webcast-read flights", line, count=1)
            line = re.sub(r"\d+ total\)", f"{total} total)", line)
            return line
        lm = re.sub(r"^## Webcast Telemetry Catalog .*$", fix_lm, lm, flags=re.M)
        open(lmp, "w", encoding="utf-8").write(lm)
    print(f"synchronized catalog and llms.txt counts: {webcast} webcast reports, {total} total flights")

reconcile_existing(BASE, S.rstrip("/"), ADDED)

if a.tag:
    tags = set()
    for root, dirs, files in os.walk(BASE):
        for fn in files:
            if fn.endswith((".html", ".js")):
                try:
                    tags |= set(re.findall(r"v=202[67]\d{4}[a-z]", open(os.path.join(root, fn), encoding="utf-8", errors="ignore").read()))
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
    # SEO reads the bare build identifier from the API, without the v= prefix.
    _api_path = S + "api/flights.json"
    _api_raw = open(_api_path, encoding="utf-8").read()
    _new_build = a.tag[2:] if a.tag.startswith("v=") else a.tag
    _old_build = json.loads(_api_raw).get("build")
    assert _old_build and re.fullmatch(r"20\d{6}[a-z]+", _new_build), (_old_build, _new_build)
    _api_new, _count = re.subn(r'("build"\s*:\s*")' + re.escape(_old_build) + '"', lambda m: m.group(1) + _new_build + '"', _api_raw, count=1)
    assert _count == 1 and json.loads(_api_new)["build"] == _new_build
    open(_api_path, "w", encoding="utf-8").write(_api_new)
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

if a.tag:
    _bt_errors = _bt.consistency_errors(S, expected=a.tag)
    if _bt_errors:
        raise SystemExit("build tag error: " + "; ".join(_bt_errors))

print("assemble done:", S, "added", ADDED)
