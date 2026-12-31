#!/usr/bin/env python3
"""Apply staged H3 / PSLV / Atlas V webcast replays to a site tree.

Usage:
  apply_h3.py <tree> <build-tag>

The build tag may be passed as v=20261230i or 20261230i.
Idempotent. Does not deploy.

Adds each staged flight in staged/<slug>/ (data JSON, insights, report page, CSV), index,
sources, api, catalog card, sitemap and llms.txt entries, and adds viewer support for the
new families h3, pslv and atlasv (badge, picker group, family allow list, colours, stack
height). Writes the patched verifier verify_stage_h3.py beside this script.
"""
import html
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
STAGED = os.path.join(HERE, "staged")

# slug, family, catalog vehicle tag, provider, site region
FLIGHTS = [
    ("h3f7", "h3", "H3", "JAXA", "Tanegashima"),
    ("h3f2", "h3", "H3", "JAXA", "Tanegashima"),
    ("h3f3", "h3", "H3", "JAXA", "Tanegashima"),
    ("h3f4", "h3", "H3", "JAXA", "Tanegashima"),
    ("h3f5", "h3", "H3", "JAXA", "Tanegashima"),
    ("h3f6", "h3", "H3", "JAXA", "Tanegashima"),
    ("h3f8", "h3", "H3", "JAXA", "Tanegashima"),
    ("h3f9", "h3", "H3", "JAXA", "Tanegashima"),
    ("h3f10", "h3", "H3", "JAXA", "Tanegashima"),
    ("pslv-c58", "pslv", "PSLV", "ISRO", "Sriharikota"),
    ("atlasv-ussf51", "atlasv", "Atlas V", "ULA", "Cape Canaveral"),
]
NEW_FAMILIES = ("h3", "pslv", "atlasv")
NASA_FAMILIES = ("saturnv", "sls", "saturn1", "saturnib", "gemini", "atlascentaur")

def die(msg):
    raise SystemExit(msg)

def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()

def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)

def replace_once(text, old, new, label):
    if new in text and old not in text:
        return text, False
    if old not in text:
        die("pattern missing for " + label + ": " + old[:120])
    if text.count(old) != 1:
        die("pattern not unique for " + label + ": " + str(text.count(old)))
    return text.replace(old, new, 1), True

def esc(s):
    return html.escape(str(s), quote=True)

def patch_hud(text):
    old = "falcon: 'FALCON 9' };"
    new = "falcon: 'FALCON 9', h3: 'JAXA H3', pslv: 'ISRO PSLV', atlasv: 'ULA ATLAS V' };"
    text, _ = replace_once(text, old, new, "hud badge")

    old = "    addGroup('Rocket Lab Electron', items.filter((it) => it.family === 'electron').sort(byNewest));\n"
    new = (old +
           "    addGroup('JAXA H3', items.filter((it) => it.family === 'h3').sort(byNewest));\n"
           "    addGroup('ISRO PSLV', items.filter((it) => it.family === 'pslv').sort(byNewest));\n"
           "    addGroup('ULA Atlas V', items.filter((it) => it.family === 'atlasv').sort(byNewest));\n")
    if "addGroup('JAXA H3'" not in text:
        text, _ = replace_once(text, old, new, "hud picker groups")

    old = "it.family !== 'newglenn' && it.family !== 'electron');"
    new = "it.family !== 'newglenn' && it.family !== 'electron' && it.family !== 'h3' && it.family !== 'pslv' && it.family !== 'atlasv');"
    text, _ = replace_once(text, old, new, "hud falcon catch-all")
    return text

def patch_app(text):
    old = "  atlascentaur: { first: '#ffaa44', upper: '#7ad4ff' },\n};"
    new = ("  atlascentaur: { first: '#ffaa44', upper: '#7ad4ff' },\n"
           "  h3:       { first: '#ff9838', upper: '#38bdff' },\n"
           "  pslv:     { first: '#ff9838', upper: '#38bdff' },\n"
           "  atlasv:   { first: '#ff9838', upper: '#38bdff' },\n};")
    text, _ = replace_once(text, old, new, "app colors")
    old = "rawFam === 'atlascentaur') ? rawFam : 'falcon';"
    new = "rawFam === 'atlascentaur' || rawFam === 'h3' || rawFam === 'pslv' || rawFam === 'atlasv') ? rawFam : 'falcon';"
    text, _ = replace_once(text, old, new, "app family allow list")
    return text

def patch_globe(text):
    # H3: 63 m (H3-22/24), PSLV: 44 m, Atlas V: 58.3 m
    old = "atlascentaur: 0.033 };"
    new = "atlascentaur: 0.033, h3: 0.063, pslv: 0.044, atlasv: 0.0583 };"
    text, _ = replace_once(text, old, new, "globe stack heights")
    old_s = "const stackKm = REAL_STACK_H_KM[F.family] || REAL_STACK_H_KM.falcon;"
    new_s = "const stackKm = (F && F.meta && isNum(F.meta.stack_height_km)) ? F.meta.stack_height_km : (REAL_STACK_H_KM[F.family] || REAL_STACK_H_KM.falcon);"
    if new_s not in text:
        n = text.count(old_s)
        if n != 3:
            die("unexpected stackKm count: " + str(n))
        text = text.replace(old_s, new_s)
    return text

def bump_tag(tree, tag):
    tag = tag[2:] if tag.startswith("v=") else tag
    if not re.fullmatch(r"2026\d{4}[a-z]", tag):
        die("bad build tag: " + tag)
    n = 0
    for root, dirs, files in os.walk(tree):
        for fn in files:
            if not fn.endswith((".html", ".js", ".css")):
                continue
            p = os.path.join(root, fn)
            rel = os.path.relpath(p, tree)
            if rel.startswith("flights" + os.sep) and rel.count(os.sep) >= 2:
                continue  # report pages stay byte-identical
            text = read(p)
            new = re.sub(r"v=2026\d{4}[a-z]", "v=" + tag, text)
            if new != text:
                write(p, new)
                n += 1
    return tag, n

def ev(d, k):
    for e in d.get("events", []):
        if e.get("key") == k:
            return e
    return None

def update_counts(tree, total, webcast, nasa):
    def sub_counts(text):
        text = re.sub(r"(\d+) webcast-read flights", lambda m: "%d webcast-read flights" % webcast, text)
        text = re.sub(r"(\d+) flights total", lambda m: "%d flights total" % total, text)
        text = re.sub(r"Covers (\d+) flights", lambda m: "Covers %d flights" % total, text)
        text = re.sub(r"for (\d+) flights across", lambda m: "for %d flights across" % total, text)
        text = re.sub(r"(\d+) total\)", lambda m: "%d total)" % total, text)
        text = re.sub(r"Open 3D Viewer \(\d+ Flights\)", "Open 3D Viewer (%d Flights)" % total, text)
        text = re.sub(r'(<div class="lbl">Webcast Reports</div><div class="val">)\d+(</div>)', lambda m: m.group(1) + str(webcast) + m.group(2), text)
        text = re.sub(r"\(0 of \d+ currently pass", "(0 of %d currently pass" % webcast, text)
        return text
    for rel in ("index.html", "404.html", "llms.txt", os.path.join("flights", "index.html")):
        p = os.path.join(tree, rel)
        if os.path.exists(p):
            write(p, sub_counts(read(p)))

def write_verify():
    src = os.path.join(HERE, "verify_stage_base.py")
    text = read(src)
    old = 'viewer_bad = []\n'
    undo = '''def _undo_h3_viewer(name, text):
    nl = chr(10)
    reps = {
        "hud.js": [
            ("falcon: 'FALCON 9', h3: 'JAXA H3', pslv: 'ISRO PSLV', atlasv: 'ULA ATLAS V' };", "falcon: 'FALCON 9' };"),
            ("    addGroup('JAXA H3', items.filter((it) => it.family === 'h3').sort(byNewest));" + nl, ""),
            ("    addGroup('ISRO PSLV', items.filter((it) => it.family === 'pslv').sort(byNewest));" + nl, ""),
            ("    addGroup('ULA Atlas V', items.filter((it) => it.family === 'atlasv').sort(byNewest));" + nl, ""),
            (" && it.family !== 'h3' && it.family !== 'pslv' && it.family !== 'atlasv');", ");"),
        ],
        "app.js": [
            (nl + "  h3:       { first: '#ff9838', upper: '#38bdff' }," + nl + "  pslv:     { first: '#ff9838', upper: '#38bdff' }," + nl + "  atlasv:   { first: '#ff9838', upper: '#38bdff' },", ""),
            (" || rawFam === 'h3' || rawFam === 'pslv' || rawFam === 'atlasv'", ""),
        ],
        "globe.js": [
            (", h3: 0.063, pslv: 0.044, atlasv: 0.0583 };", " };"),
            ("const stackKm = (F && F.meta && isNum(F.meta.stack_height_km)) ? F.meta.stack_height_km : (REAL_STACK_H_KM[F.family] || REAL_STACK_H_KM.falcon);", "const stackKm = REAL_STACK_H_KM[F.family] || REAL_STACK_H_KM.falcon;"),
        ],
    }
    for a, b in reps.get(name, []):
        text = text.replace(a, b)
    return text

viewer_bad = []
'''
    if "_undo_h3_viewer" not in text:
        if text.count(old) != 1:
            die("verify anchor missing")
        text = text.replace(old, undo, 1)
        old2 = "    tb = re.sub(r\"v=2026\\d{4}[a-z]\", \"v=TAG\", open(S + p, encoding=\"utf-8\").read()) if os.path.exists(S + p) else None"
        if old2 not in text:
            die("verify viewer compare anchor missing")
        text = text.replace(old2, old2 + "\n    if tb is not None:\n        tb = _undo_h3_viewer(p, tb)", 1)
    out = os.path.join(HERE, "verify_stage_h3.py")
    write(out, text)
    return out

def main():
    if len(sys.argv) != 3:
        die("usage: apply_h3.py <tree> <build-tag>")
    tree = os.path.abspath(sys.argv[1])
    if not os.path.isdir(tree):
        die("tree not found: " + tree)
    idx_path = os.path.join(tree, "data", "index.json")
    idx = json.load(open(idx_path, encoding="utf-8"))
    api_path = os.path.join(tree, "api", "flights.json")
    api = json.load(open(api_path, encoding="utf-8"))
    src_path = os.path.join(tree, "data", "sources.json")
    sources = json.load(open(src_path, encoding="utf-8"))
    staged_sources = json.load(open(os.path.join(STAGED, "sources_staged.json"), encoding="utf-8"))
    by_name = {e["name"]: e for e in idx}
    api_ids = {f["id"] for f in api["flights"]}
    added_p = tree.rstrip("/") + ".added.json"
    added = json.load(open(added_p)) if os.path.exists(added_p) else []

    applied = []
    for slug, fam, tag_name, provider, region in FLIGHTS:
        sd = os.path.join(STAGED, slug)
        if not os.path.isdir(sd):
            continue
        d = json.load(open(os.path.join(sd, "data", slug + ".json"), encoding="utf-8"))
        m = d["meta"]
        partial = bool(m.get("partial_replay"))
        d.setdefault("anomalies", {
            "status": "incomplete", "family": fam, "family_baseline_n": 0,
            "in_baseline": False, "flags": [], "incomplete": ["partial_replay" if partial else "family_baseline_too_small"],
            "reason": "Partial replay (webcast telemetry incomplete); excluded from full-flight family baseline." if partial else "Fewer than 5 flights of this family; no family baseline.",
        })
        raw = json.dumps(d, separators=(",", ":"), ensure_ascii=False)
        write(os.path.join(tree, "data", slug + ".json"), raw)
        shutil.copy2(os.path.join(sd, "data", slug + ".insights.json"), os.path.join(tree, "data", slug + ".insights.json"))
        os.makedirs(os.path.join(tree, "flights", slug), exist_ok=True)
        for fn in ("telemetry.csv", "index.html"):
            shutil.copy2(os.path.join(sd, "flights", slug, fn), os.path.join(tree, "flights", slug, fn))
        src = dict(staged_sources[slug])
        sources["flights"][slug] = src

        entry = {"name": slug, "title": m["title"], "family": fam, "file": slug + ".json"}
        if partial:
            entry.update({"verification_status": "partial_replay", "verification_label": "Partial Replay", "partial_replay": True,
                          "partial_note": m["partial_note"], "partial_gaps": m["partial_gaps"]})
        entry.update({"launch_utc": m["launch_utc"], "launch_utc_precision": m.get("launch_utc_precision", "second"),
                      "launch_utc_display": m["launch_utc_display"]})
        if slug in by_name:
            for i, e in enumerate(idx):
                if e["name"] == slug:
                    idx[i] = entry
        else:
            idx.append(entry)
            by_name[slug] = entry

        ts = [t for v in d["vehicles"].values() for i, t in enumerate(v["t"]) if v["alt_km"][i] is not None and v["speed_kmh"][i] is not None]
        alt = max(x for v in d["vehicles"].values() for x in v["alt_km"] if x is not None)
        spd = max(x for v in d["vehicles"].values() for x in v["speed_kmh"] if x is not None)
        mq = ev(d, "max_q"); apo = [e for e in d["events"] if e.get("key") == "apogee"]
        apo = apo[0] if apo else None
        rec = {
            "id": slug, "name": m["title"], "vehicle": m.get("vehicle", tag_name), "family": fam, "provider": provider,
            "launch_site": m["site"]["name"], "site_region": region,
            "date": m["launch_utc"][:10], "year": int(m["launch_utc"][:4]),
            "launch_utc": m["launch_utc"], "launch_utc_precision": m.get("launch_utc_precision", "second"), "launch_utc_display": m["launch_utc_display"],
            "provenance": "public_webcast_ocr",
            "verification_status": "partial_replay" if partial else m.get("verification_status", "unverified"),
            "verification_label": "Partial Replay" if partial else m.get("verification_label", "Unverified"),
            "final_orbit": {"confirmed": False, "summary": "Not checked"},
            "anomalies_status": "incomplete", "high_confidence_flags": 0, "profile_differences_low_conf": 0,
            "source_proof": False, "source_proof_score": None,
            "duration_s": int(round(max(ts))), "peak_altitude_km": round(alt, 1), "peak_speed_kmh": round(spd, 1),
            "milestones": {
                "max_q_t_s": mq["t"] if mq else None,
                "max_q_kpa": round(mq["value"], 1) if (mq and mq.get("value") is not None) else None,
                "max_q_tag": "derived" if mq else None,
                "meco_t_s": None, "meco_speed_kmh": None, "meco_tag": None,
                "seco_t_s": None, "seco_speed_kmh": None, "seco_tag": None,
                "apogee_t_s": apo["t"] if apo else None,
                "apogee_km": round(apo["value"], 1) if (apo and apo.get("value") is not None) else None,
                "apogee_tag": (("lower_bound" if apo.get("bound") == "lower" else "detected") if apo else None),
            },
            "report_url": f"https://flightreplay.org/flights/{slug}/",
            "viewer_url": f"https://flightreplay.org/?flight={slug}",
            "csv_url": f"https://flightreplay.org/flights/{slug}/telemetry.csv",
            "json_url": f"https://flightreplay.org/data/{slug}.json",
            "youtube_video_id": src.get("video_id") if src.get("platform") != "x" else None,
            "baseline_n": 0, "source_channel": src["channel"], "ship_catch": None,
        }
        if partial:
            rec.update({"partial_replay": True, "partial_note": m["partial_note"], "partial_gaps": m["partial_gaps"]})
        if slug in api_ids:
            api["flights"] = [rec if f["id"] == slug else f for f in api["flights"]]
        else:
            api["flights"].append(rec)
            api_ids.add(slug)
        if slug not in added:
            added.append(slug)
        applied.append((slug, fam, tag_name, rec, partial))

    write(idx_path, json.dumps(idx, separators=(",", ":"), ensure_ascii=False))
    json.dump(sources, open(src_path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    open(src_path, "a").write("\n")
    api["count"] = len(api["flights"])
    json.dump(api, open(api_path, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    open(api_path, "a").write("\n")
    json.dump(added, open(added_p, "w"), indent=1)

    # catalog cards, sitemap, llms
    cat_path = os.path.join(tree, "flights", "index.html")
    cat = read(cat_path)
    sm_path = os.path.join(tree, "sitemap.xml")
    sm = read(sm_path)
    ll_path = os.path.join(tree, "llms.txt")
    ll = read(ll_path) if os.path.exists(ll_path) else None
    for slug, fam, tag_name, rec, partial in applied:
        if f'data-id="{slug}"' not in cat:
            search = f"{slug} {rec['name']} {tag_name} {fam} {rec['launch_site']} {rec['date']} {rec['year']} {'partial replay' if partial else ''}".lower()
            badge = '<span class="badge tag-partial">Partial Replay</span>' if partial else ''
            nums = (f"Partial replay &middot; Peak {rec['peak_altitude_km']:.1f} km &middot; {int(round(rec['peak_speed_kmh'])):,} km/h &middot; gaps marked" if partial
                    else f"Peak {rec['peak_altitude_km']:.1f} km &middot; {int(round(rec['peak_speed_kmh'])):,} km/h")
            card = (
                f'<article class="card" data-id="{slug}" data-vehicle="{fam}" data-site="{esc(rec["site_region"])}" data-year="{rec["year"]}" '
                f'data-status="{"partial_replay" if partial else rec["verification_status"]}" data-search="{esc(search)}">'
                f'<div class="card-top"><span class="veh-tag">{esc(tag_name)}</span>{badge}</div>'
                f'<h3><a href="/flights/{slug}/">{esc(rec["name"])}</a></h3>'
                f'<p class="meta">{esc(rec["launch_site"])} &middot; {esc(rec["launch_utc_display"])}</p>'
                f'<p class="nums">{nums}</p>'
                f'<div class="card-links"><a href="/?flight={slug}">3D Replay</a> '
                f'<a href="/flights/{slug}/">Report</a> '
                f'<a href="/flights/{slug}/telemetry.csv">CSV</a></div></article>\n'
            )
            i = cat.rfind("</article>")
            if i == -1:
                die("catalog has no cards")
            i += len("</article>")
            cat = cat[:i] + "\n" + card + cat[i:]
        loc = f"https://flightreplay.org/flights/{slug}/"
        if loc not in sm:
            sm = sm.replace("</urlset>", f"  <url><loc>{loc}</loc><lastmod>2026-12-30</lastmod></url>\n</urlset>", 1)
        if ll is not None and loc + ")" not in ll:
            line = (f"- [{rec['name']}]({loc}): {tag_name.upper()} from {rec['launch_site']}"
                    + (" (Partial Replay, gaps marked and not interpolated)" if partial else "")
                    + f". [Chase Sim](https://flightreplay.org/?flight={slug}&cam=chase&speed=1)\n")
            anchor = "\n## CSV Downloads"
            k = ll.find(anchor)
            if k != -1:
                ll = ll[:k].rstrip("\n") + "\n" + line + ll[k:]
            k2 = ll.rfind("- Starship Flight 1 (Apr 20 2023 UTC): https://flightreplay.org/flights/ss1/telemetry.csv")
            if k2 != -1:
                e = ll.find("\n", k2) + 1
                ll = ll[:e] + f"- {rec['name']}: https://flightreplay.org/flights/{slug}/telemetry.csv\n" + ll[e:]
    write(cat_path, cat)
    write(sm_path, sm)
    if ll is not None:
        write(ll_path, ll)

    for rel, patcher in (("hud.js", patch_hud), ("app.js", patch_app), ("globe.js", patch_globe)):
        p = os.path.join(tree, rel)
        write(p, patcher(read(p)))

    total = len(idx)
    webcast = len(api["flights"])
    nasa = sum(1 for e in idx if e.get("family") in NASA_FAMILIES)
    update_counts(tree, total, webcast, nasa)
    tag, ntag = bump_tag(tree, sys.argv[2])
    vout = write_verify()
    print("applied", [a[0] for a in applied])
    print("index", total, "webcast", webcast, "nasa", nasa)
    print("build tag", "v=" + tag, "files", ntag)
    print("verify", vout)

if __name__ == "__main__":
    main()
