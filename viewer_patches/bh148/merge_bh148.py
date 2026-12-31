#!/usr/bin/env python3
"""Merge staged Starship Flights 1 to 8 partial replays into site_bh148 (copy of the live bh147 tree).
Never deploys."""
import html, json, os, re, shutil

ROOT = "/workspace/flight-replay-archive/starship_early_build"
S = ROOT + "/site_bh148/"
PREP = ROOT + "/staged"
SLUGS = [f"ss{n}" for n in range(8, 0, -1)]  # newest first, placed after ss11
OLD_TAG, NEW_TAG = "v=20261230f", "v=20261230g"
sources_staged = json.load(open(PREP + "/sources_staged.json"))

def esc(s): return html.escape(str(s), quote=True)

def ev(d, k, veh=None):
    for e in d.get("events", []):
        if e.get("key") == k and (veh is None or e.get("vehicle") == veh):
            return e
    return None

idx = json.load(open(S + "data/index.json"))
sources = json.load(open(S + "data/sources.json"))
api = json.load(open(S + "api/flights.json"))
base_index_n, base_api_n = len(idx), len(api["flights"])
existing = {e["name"] for e in idx}
ss11_api = next(f for f in api["flights"] if f["id"] == "ss11")
star_bn = ss11_api.get("baseline_n")

for slug in SLUGS:
    assert slug not in existing, slug
    d = json.load(open(f"{PREP}/{slug}/data/{slug}.json"))
    m = d["meta"]
    m["verification_status"] = "partial_replay"
    m["verification_label"] = "Partial Replay"
    m["extraction_note"] = m.get("extraction_note", "").replace(" Staged only, not deployed.", "")
    d["anomalies"] = {
        "status": "incomplete", "family": "starship", "family_baseline_n": star_bn,
        "in_baseline": False, "flags": [], "incomplete": ["partial_replay"],
        "reason": "Partial replay (webcast telemetry incomplete); excluded from full-flight family baseline.",
    }
    raw = json.dumps(d, separators=(",", ":"), ensure_ascii=False)
    assert "\u2014" not in raw and "\u2013" not in raw
    open(S + f"data/{slug}.json", "w", encoding="utf-8").write(raw)
    shutil.copy2(f"{PREP}/{slug}/data/{slug}.insights.json", S + f"data/{slug}.insights.json")
    os.makedirs(S + f"flights/{slug}", exist_ok=True)
    shutil.copy2(f"{PREP}/{slug}/flights/{slug}/telemetry.csv", S + f"flights/{slug}/telemetry.csv")
    shutil.copy2(f"{PREP}/{slug}/flights/{slug}/index.html", S + f"flights/{slug}/index.html")
    src = dict(sources_staged[slug])
    if src.get("platform") == "x":
        src["video_id_record"] = "official SpaceX webcast broadcast on X (broadcast id stored as video_id); early Starship overlay layout, partial replay"
    sources["flights"][slug] = src

    entry = {
        "name": slug, "title": m["title"], "family": "starship", "file": slug + ".json",
        "verification_status": "partial_replay", "verification_label": "Partial Replay", "partial_replay": True,
        "partial_note": m["partial_note"], "partial_gaps": m["partial_gaps"],
        "launch_utc": m["launch_utc"], "launch_utc_precision": m["launch_utc_precision"], "launch_utc_display": m["launch_utc_display"],
    }
    pos = next(i for i, e in enumerate(idx) if e["name"] == "ss11") + 1
    while pos < len(idx) and idx[pos]["name"] in SLUGS:
        pos += 1
    idx.insert(pos, entry)
    existing.add(slug)

    ts = [t for v in d["vehicles"].values() for i, t in enumerate(v["t"]) if v["alt_km"][i] is not None and v["speed_kmh"][i] is not None]
    alt = max(x for v in d["vehicles"].values() for x in v["alt_km"] if x is not None)
    spd = max(x for v in d["vehicles"].values() for x in v["speed_kmh"] if x is not None)
    mq = ev(d, "max_q"); meco = ev(d, "meco"); seco = ev(d, "seco"); apo = ev(d, "apogee", "ship")
    rec = {
        "id": slug, "name": m["title"], "vehicle": "Starship", "family": "starship", "provider": "SpaceX",
        "launch_site": m["site"]["name"], "site_region": "Starbase",
        "date": m["launch_utc"][:10], "year": int(m["launch_utc"][:4]),
        "launch_utc": m["launch_utc"], "launch_utc_precision": m["launch_utc_precision"], "launch_utc_display": m["launch_utc_display"],
        "provenance": "public_webcast_ocr",
        "verification_status": "partial_replay", "verification_label": "Partial Replay",
        "partial_replay": True, "partial_note": m["partial_note"], "partial_gaps": m["partial_gaps"],
        "final_orbit": {"confirmed": False, "summary": "Not applicable: Starship flight test, no confirmed final orbit published"},
        "anomalies_status": "incomplete", "high_confidence_flags": 0, "profile_differences_low_conf": 0,
        "source_proof": False, "source_proof_score": None,
        "duration_s": int(round(max(ts))), "peak_altitude_km": round(alt, 1), "peak_speed_kmh": round(spd, 1),
        "milestones": {
            "max_q_t_s": mq["t"] if mq else None,
            "max_q_kpa": round(mq["value"], 1) if (mq and mq.get("value") is not None) else None,
            "max_q_tag": "derived" if mq else None,
            "meco_t_s": meco["t"] if meco else None,
            "meco_speed_kmh": round(meco["value"], 1) if (meco and meco.get("value") is not None) else None,
            "meco_tag": "detected" if meco else None,
            "seco_t_s": seco["t"] if seco else None,
            "seco_speed_kmh": round(seco["value"], 1) if (seco and seco.get("value") is not None) else None,
            "seco_tag": "detected" if seco else None,
            "apogee_t_s": apo["t"] if apo else None,
            "apogee_km": round(apo["value"], 1) if (apo and apo.get("value") is not None) else None,
            "apogee_tag": ("lower_bound" if apo.get("bound") == "lower" else "detected") if apo else None,
        },
        "report_url": f"https://flightreplay.org/flights/{slug}/",
        "viewer_url": f"https://flightreplay.org/?flight={slug}",
        "csv_url": f"https://flightreplay.org/flights/{slug}/telemetry.csv",
        "json_url": f"https://flightreplay.org/data/{slug}.json",
        "youtube_video_id": None if src.get("platform") == "x" else src["video_id"],
        **({"x_broadcast_id": src["video_id"], "source_video_url": src["url"]} if src.get("platform") == "x" else {}),
        "baseline_n": star_bn, "source_channel": src["channel"], "ship_catch": None,
    }
    apos = next(i for i, f in enumerate(api["flights"]) if f["id"] == "ss11") + 1
    while apos < len(api["flights"]) and api["flights"][apos]["id"] in SLUGS:
        apos += 1
    api["flights"].insert(apos, rec)

json.dump(sources, open(S + "data/sources.json", "w"), indent=1, ensure_ascii=False)
open(S + "data/sources.json", "a").write("\n")
json.dump(idx, open(S + "data/index.json", "w"), separators=(",", ":"))
new_api_n = len(api["flights"])
new_index_n = len(idx)
api["count"] = new_api_n
api["source_note"] = api["source_note"].replace(f"{base_api_n} webcast-read flights", f"{new_api_n} webcast-read flights")
json.dump(api, open(S + "api/flights.json", "w"), indent=2, ensure_ascii=False)
open(S + "api/flights.json", "a").write("\n")
json.dump(SLUGS, open(S.rstrip("/") + ".added.json", "w"), indent=1)
print("index", base_index_n, "->", new_index_n, "api", base_api_n, "->", new_api_n)

# catalog
cat = open(S + "flights/index.html", encoding="utf-8").read()
cards = ""
ap = {f["id"]: f for f in api["flights"]}
for slug in SLUGS:
    rec = ap[slug]
    search = f"{slug} {rec['name']} starship {rec['launch_site']} starbase {rec['date']} {rec['year']} partial replay".lower()
    cards += (
        f'<article class="card" data-id="{slug}" data-vehicle="starship" data-site="Starbase" data-year="{rec["year"]}" '
        f'data-status="partial_replay" data-search="{esc(search)}">'
        f'<div class="card-top"><span class="veh-tag">Starship</span><span class="badge tag-partial">Partial Replay</span></div>'
        f'<h3><a href="/flights/{slug}/">{esc(rec["name"])}</a></h3>'
        f'<p class="meta">{esc(rec["launch_site"])} &middot; {esc(rec["launch_utc_display"])}</p>'
        f'<p class="nums">Partial replay &middot; Peak {rec["peak_altitude_km"]:.1f} km &middot; {int(round(rec["peak_speed_kmh"])):,} km/h &middot; gaps marked</p>'
        f'<div class="card-links"><a href="/?flight={slug}">3D Replay</a> '
        f'<a href="/flights/{slug}/">Report</a> '
        f'<a href="/flights/{slug}/telemetry.csv">CSV</a></div></article>'
    )
anchor = '<article class="card" data-id="ss11"'
i = cat.find(anchor); assert i != -1
j = cat.find("</article>", i) + len("</article>")
cat = cat[:j] + cards + cat[j:]
n_star_old = 6
n_star_new = sum(1 for f in api["flights"] if f["family"] == "starship")
cat = cat.replace(f"{base_api_n} webcast-read", f"{new_api_n} webcast-read")
cat = cat.replace(f"{base_index_n} flights total", f"{new_index_n} flights total")
cat = cat.replace(f'<div class="val">{base_api_n}</div>', f'<div class="val">{new_api_n}</div>')
cat = cat.replace(f"3D ({base_index_n} total)", f"3D ({new_index_n} total)")
cat = cat.replace(f"Showing {base_api_n} of {base_api_n} flights", f"Showing {new_api_n} of {new_api_n} flights")
cat = cat.replace(f"0 of {base_api_n} currently pass", f"0 of {new_api_n} currently pass")
cat = cat.replace(f"({n_star_old} Starship,", f"({n_star_new} Starship,")
open(S + "flights/index.html", "w", encoding="utf-8").write(cat)
print("catalog cards added; starship", n_star_old, "->", n_star_new)

# home page counts
home = open(S + "index.html", encoding="utf-8").read()
home = home.replace(f"{base_api_n} webcast-read", f"{new_api_n} webcast-read")
home = re.sub(rf"\b{base_index_n} (Flights|flights)\b", lambda x: f"{new_index_n} {x.group(1)}", home)
open(S + "index.html", "w", encoding="utf-8").write(home)

# sitemap
sm = open(S + "sitemap.xml", encoding="utf-8").read()
add = "".join(f"  <url><loc>https://flightreplay.org/flights/{slug}/</loc><lastmod>2026-12-30</lastmod></url>\n" for slug in SLUGS)
sm = sm.replace("</urlset>", add + "</urlset>")
open(S + "sitemap.xml", "w", encoding="utf-8").write(sm)

# llms.txt
L = open(S + "llms.txt", encoding="utf-8").read().splitlines()
def insert_after(lines, pred_last_match, new_lines):
    k = max(i for i, l in enumerate(lines) if pred_last_match(l))
    return lines[:k+1] + new_lines + lines[k+1:]
cat_lines = []
csv_lines = []
for slug in SLUGS:
    rec = ap[slug]
    cat_lines.append(f"- [{rec['name']}](https://flightreplay.org/flights/{slug}/): STARSHIP from {rec['launch_site']} (Partial Replay, gaps marked and not interpolated). [Chase Sim](https://flightreplay.org/?flight={slug}&cam=chase&speed=1)")
    csv_lines.append(f"- {rec['name']}: https://flightreplay.org/flights/{slug}/telemetry.csv")
csv_start = next(i for i, l in enumerate(L) if l.startswith("## CSV Downloads"))
L = insert_after(L, lambda l: l.startswith("- ") and "/flights/ss11/telemetry.csv" in l and L.index(l) > csv_start, csv_lines)
L = insert_after(L, lambda l: l.startswith("- [") and "https://flightreplay.org/flights/ss11/" in l, cat_lines)
llms = "\n".join(L) + "\n"
llms = llms.replace(f"({base_api_n} webcast-read flights;", f"({new_api_n} webcast-read flights;")
llms = llms.replace(f"in the 3D viewer, {base_index_n} total)", f"in the 3D viewer, {new_index_n} total)")
open(S + "llms.txt", "w", encoding="utf-8").write(llms)
print("sitemap and llms updated")
