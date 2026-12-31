#!/workspace/flight-replay/venv/bin/python3
"""Verify an assembled next stage tree against its base. Read only.
Copy of new_launches/verify_stage.py for the Starship Flights 1 to 8 partial merge: accepts GCAT Starship
letter-suffix tags, and checks the added partial labels, partial metadata and starship baseline exclusion."""
import argparse, csv, filecmp, glob, json, os, re
ap = argparse.ArgumentParser()
ap.add_argument("--base", required=True)
ap.add_argument("--out", required=True)
a = ap.parse_args()
B = a.base.rstrip("/") + "/"
S = a.out.rstrip("/") + "/"
fails = []
def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)

base_idx = json.load(open(B + "data/index.json"))
idx = json.load(open(S + "data/index.json"))
added_p = S.rstrip("/") + ".added.json"
added = json.load(open(added_p)) if os.path.exists(added_p) else []
base_names = {e["name"] for e in base_idx}
added_nasa = [e["name"] for e in idx if e["name"] not in base_names and e["name"] not in set(added) and e.get("family") in ("saturnv", "sls")]
check(len(idx) == len(base_idx) + len(added) + len(added_nasa), f"index {len(idx)} = base {len(base_idx)} + added {len(added)} + added_nasa {len(added_nasa)}")
names = [e["name"] for e in idx]
check(len(names) == len(set(names)), "no duplicate flight ids")
check(all(n in names for n in (e["name"] for e in base_idx)), "every base flight still present")
check(os.path.exists(S + "0b161ec8a737edbe715b715d3d2864c5.txt") and filecmp.cmp(S + "0b161ec8a737edbe715b715d3d2864c5.txt", B + "0b161ec8a737edbe715b715d3d2864c5.txt", shallow=False), "IndexNow file preserved")
alltext = ""
for fn in ("sim_vehicles.js", "globe.js", "app.js", "index.html", "proof.js"):
    if os.path.exists(S + fn):
        alltext += open(S + fn, encoding="utf-8", errors="ignore").read()
for tok in ("createHotStageMaterial", "analysis-exit", "proof-webcast-audio", "wallops"):
    check(tok in alltext, f"{tok} present")
check(filecmp.cmp(S + "data/ss16.json", B + "data/ss16.json", shallow=False), "ss16.json identical to base (bh140 ss16.json)")
api = json.load(open(S + "api/flights.json"))
base_api = json.load(open(B + "api/flights.json"))
check(len(api["flights"]) == len(base_api["flights"]) + len(added), f"api {len(api['flights'])} = base {len(base_api['flights'])} + added {len(added)}")
sm = open(S + "sitemap.xml").read()
check(sm.count("<loc>") == open(B + "sitemap.xml").read().count("<loc>") + len(added), "sitemap locs grew by added count")
cards = re.findall(r'<article class="card" data-id="([^"]+)"', open(S + "flights/index.html").read())
check(len(cards) == len(api["flights"]), f"catalog cards {len(cards)} = api {len(api['flights'])}")
srcs = json.load(open(S + "data/sources.json"))["flights"]
ap = {f["id"]: f for f in api["flights"]}
for s in added:
    d = json.load(open(S + "data/" + s + ".json")); m = d["meta"]
    check(os.path.exists(S + "flights/" + s + "/index.html"), f"{s} report page exists")
    rows = list(csv.DictReader(open(S + "flights/" + s + "/telemetry.csv")))
    check(bool(rows) and list(rows[0])[-1] == "video_t_s", f"{s} CSV video_t_s last column")
    check(all(r["video_t_s"] != "" for r in rows), f"{s} CSV no blank video_t_s")
    check(all(r.get("provenance") for r in rows) and not any("unknown" in r["provenance"] for r in rows), f"{s} CSV provenance filled")
    g = m.get("gcat_tag")
    # Starship flight tests are listed in GCAT with a letter suffix (for example 2023-F05, 2025-U04), not a catalog number.
    _gcat_ok = g is None or re.fullmatch(r"\d{4}-[A-Z]?\d{3}", str(g)) is not None or (m.get("family") == "starship" and re.fullmatch(r"\d{4}-[FU]\d{2}", str(g)) is not None)
    check(_gcat_ok, f"{s} GCAT tag {g}")
    if g is None:
        check("GCAT had not listed" in (m.get("launch_utc_source") or ""), f"{s} documented GCAT fallback")
    src = srcs.get(s, {})
    h = open(S + "flights/" + s + "/index.html", encoding="utf-8").read()
    check(src.get("video_id") and src["video_id"] in h and src.get("channel") in h, f"{s} source credit on page ({src.get('channel')} {src.get('video_id')})")
    check(s in ap and ((src.get("platform") == "x" and ap[s].get("x_broadcast_id") == src.get("video_id") and ap[s].get("youtube_video_id") is None) or (src.get("platform") != "x" and ap[s].get("youtube_video_id") == src.get("video_id"))), f"{s} API source matches")
    check(f"https://flightreplay.org/flights/{s}/" in sm, f"{s} in sitemap")
    txt = re.sub(r"<script.*?</script>|<style.*?</style>", "", h, flags=re.S)
    check("\u2014" not in txt and "\u2013" not in txt, f"{s} no em or en dashes on page")
    # same rule as bh140 test_round5 V-13: the label is false only when no apogee event is a lower bound
    _false_climb = "ends during climb" in h and not any(ev.get("bound") == "lower" for ev in d.get("events", []) if ev.get("key") == "apogee")
    check(not _false_climb, f"{s} no false 'ends during climb'")
for s in added_nasa:
    jp = S + "data/" + s + ".json"
    check(os.path.exists(jp), f"{s} (NASA) data JSON exists")
    if os.path.exists(jp):
        raw = open(jp, encoding="utf-8").read()
        d = json.loads(raw)
        check(d.get("meta", {}).get("data_source_type") == "nasa_flight_report", f"{s} (NASA) data_source_type")
        check("\u2014" not in raw and "\u2013" not in raw, f"{s} (NASA) no em or en dashes")
partial_base = [e for e in base_idx if e.get("partial_replay")]
partial_data_bad = [e["name"] for e in partial_base if not (os.path.exists(S + "data/" + e["file"]) and filecmp.cmp(S + "data/" + e["file"], B + "data/" + e["file"], shallow=False))]
check(not partial_data_bad, f"partial replay data files byte-identical to base ({len(partial_base)} checked, bad: {partial_data_bad})")
partial_page_bad = [e["name"] for e in partial_base if os.path.exists(B + "flights/" + e["name"] + "/index.html") and not (os.path.exists(S + "flights/" + e["name"] + "/index.html") and filecmp.cmp(S + "flights/" + e["name"] + "/index.html", B + "flights/" + e["name"] + "/index.html", shallow=False))]
check(not partial_page_bad, f"partial replay report pages byte-identical to base ({len(partial_base)} checked, bad: {partial_page_bad})")
partial_api_bad = [e["name"] for e in partial_base if e["name"] not in ap or ap[e["name"]].get("verification_status") != "partial_replay" or ap[e["name"]].get("verification_label") != "Partial Replay" or not ap[e["name"]].get("partial_note")]
check(not partial_api_bad, f"partial replay API entries preserve label and partial_note ({len(partial_base)} checked, bad: {partial_api_bad})")
# Base flight data files must equal the base byte for byte, except for the family baseline block.
# Adding flights of a family recomputes that family's baseline (family_baseline_stage.py), as every earlier
# addition did (bh141: Falcon 9 baseline 278 -> 280). That may only touch these anomalies keys:
BASELINE_KEYS = {"family_baseline_n", "incomplete", "uninformative", "n_event_compared", "baseline", "in_baseline"}
def _baseline_only(pa, pb):
    try:
        a = json.load(open(pa)); b = json.load(open(pb))
    except Exception:
        return False
    if not (isinstance(a, dict) and isinstance(b, dict)):
        return False
    a2 = {k: v for k, v in a.items() if k != "anomalies"}
    b2 = {k: v for k, v in b.items() if k != "anomalies"}
    if a2 != b2:
        return False
    aa = a.get("anomalies") or {}; bb = b.get("anomalies") or {}
    if not (isinstance(aa, dict) and isinstance(bb, dict)):
        return False
    keys = set(aa) | set(bb)
    return all(aa.get(k) == bb.get(k) for k in keys - BASELINE_KEYS)

changed, baseline_only, unexpected = [], [], []
for e in base_idx:
    p = "data/" + e["file"]
    if not os.path.exists(S + p) or not filecmp.cmp(S + p, B + p, shallow=False):
        changed.append(e["name"])
        (baseline_only if os.path.exists(S + p) and _baseline_only(B + p, S + p) else unexpected).append(e["name"])
if baseline_only and not added:
    unexpected += baseline_only
    baseline_only = []
check(not unexpected, f"base flight data files unchanged except family baseline recompute (unexpected changes: {len(unexpected)} {unexpected[:8]})")
ins_changed = [e["name"] for e in base_idx if os.path.exists(B + "data/" + e["name"] + ".insights.json") and not (os.path.exists(S + "data/" + e["name"] + ".insights.json") and filecmp.cmp(S + "data/" + e["name"] + ".insights.json", B + "data/" + e["name"] + ".insights.json", shallow=False))]
check(not ins_changed, f"base insights files unchanged ({len(ins_changed)} changed)")
page_bad = []
for e in base_idx:
    p = "flights/" + e["name"] + "/index.html"
    if not os.path.exists(B + p):
        continue
    if not os.path.exists(S + p):
        page_bad.append(e["name"]); continue
    if filecmp.cmp(S + p, B + p, shallow=False):
        continue
    la = open(B + p, encoding="utf-8").read().replace("Max Q not shown", "Max Q Withheld").splitlines()
    lb = open(S + p, encoding="utf-8").read().replace("Max Q not shown", "Max Q Withheld").splitlines()
    def norm(l):
        l = re.sub(r"v=2026\d{4}[a-z]", "v=TAG", l)
        return re.sub(r"Family baseline size: <strong>N=\d+</strong>", "Family baseline size: <strong>N=N</strong>", l)
    if [norm(l) for l in la] != [norm(l) for l in lb]:
        page_bad.append(e["name"])
check(not page_bad, f"base report pages differ only by baseline size, build tag or Max Q wording ({len(page_bad)} other: {page_bad[:8]})")
viewer_bad = []
for p in ("globe.js", "app.js", "hud.js", "sim_vehicles.js", "charts.js", "proof.js", "tlm_panel.js", "sim_hud.js", "sim_overlay.js", "sim_csv_drop.js", "compare/compare3d.js", "sim/sim.js"):
    if not os.path.exists(B + p):
        continue
    ta = re.sub(r"v=2026\d{4}[a-z]", "v=TAG", open(B + p, encoding="utf-8").read())
    tb = re.sub(r"v=2026\d{4}[a-z]", "v=TAG", open(S + p, encoding="utf-8").read()) if os.path.exists(S + p) else None
    if ta != tb:
        viewer_bad.append(p)
check(not viewer_bad, f"viewer code identical to base except build tag (differs: {viewer_bad})")

# Added partial replays: labels, partial metadata, and exclusion from the starship family baseline.
_cat_html = open(S + "flights/index.html", encoding="utf-8").read()
for s_ in added:
    d_ = json.load(open(S + "data/" + s_ + ".json")); m_ = d_["meta"]
    ie = next((e for e in idx if e["name"] == s_), {})
    check(ie.get("family") == "starship" and ie.get("partial_replay") is True and ie.get("verification_label") == "Partial Replay" and bool(ie.get("partial_note")) and isinstance(ie.get("partial_gaps"), list) and len(ie["partial_gaps"]) > 0, f"{s_} index entry starship Partial Replay with partial_note and partial_gaps")
    check(m_.get("partial_replay") is True and bool(m_.get("partial_note")) and bool(m_.get("partial_gaps")), f"{s_} data meta partial_replay, partial_note, partial_gaps")
    check(s_ in ap and ap[s_].get("verification_status") == "partial_replay" and ap[s_].get("verification_label") == "Partial Replay" and ap[s_].get("partial_replay") is True and bool(ap[s_].get("partial_note")), f"{s_} API entry labeled Partial Replay")
    an_ = d_.get("anomalies") or {}
    check(an_.get("in_baseline") is False and "partial_replay" in (an_.get("incomplete") or []), f"{s_} excluded from family baseline")
    pg = open(S + "flights/" + s_ + "/index.html", encoding="utf-8").read()
    check("partial-note" in pg and "Partial Replay" in pg, f"{s_} report page has Partial Replay callout")
    _card = re.search(r'<article class="card" data-id="' + s_ + r'"[^>]*>.*?</article>', _cat_html, flags=re.S)
    check(bool(_card) and 'data-vehicle="starship"' in _card.group(0) and 'data-status="partial_replay"' in _card.group(0), f"{s_} catalog card present and labeled partial")
base_star = [e["name"] for e in base_idx if e.get("family") == "starship"]
bl_bad = []
for s_ in base_star:
    dd_ = json.load(open(S + "data/" + s_ + ".json"))
    for f_ in (dd_.get("anomalies") or {}).get("flags", []) or []:
        if any(n_ in set(added) for n_ in (f_.get("baseline_names") or [])):
            bl_bad.append(s_)
    if not filecmp.cmp(S + "data/" + s_ + ".json", B + "data/" + s_ + ".json", shallow=False):
        bl_bad.append(s_ + " changed")
check(not bl_bad, f"existing starship flights unchanged and no added partial in their baseline ({base_star}, bad: {bl_bad})")
part_csv_bad = [e["name"] for e in partial_base if os.path.exists(B + "flights/" + e["name"] + "/telemetry.csv") and not filecmp.cmp(S + "flights/" + e["name"] + "/telemetry.csv", B + "flights/" + e["name"] + "/telemetry.csv", shallow=False)]
check(not part_csv_bad, f"partial replay CSV files byte-identical to base (bad: {part_csv_bad})")
nasa_bad = []
for e in base_idx:
    if e.get("family") in ("saturnv", "sls"):
        for p_ in ("data/" + e["file"], "flights/" + e["name"] + "/index.html", "flights/" + e["name"] + "/telemetry.csv"):
            if os.path.exists(B + p_) and not (os.path.exists(S + p_) and filecmp.cmp(S + p_, B + p_, shallow=False)):
                nasa_bad.append(p_)
check(not nasa_bad, f"NASA flight-report files byte-identical to base (bad: {nasa_bad})")
check(os.path.exists(S + "functions/api/feedback.js") and filecmp.cmp(S + "functions/api/feedback.js", B + "functions/api/feedback.js", shallow=False), "functions/api/feedback.js preserved")
print(f"base flight data files changed: {len(changed)} (family baseline recompute only: {len(baseline_only)}, unexpected: {len(unexpected)}) {changed[:8]}")
print("VERIFY " + ("OK" if not fails else f"FAILED ({len(fails)})"))
raise SystemExit(1 if fails else 0)
