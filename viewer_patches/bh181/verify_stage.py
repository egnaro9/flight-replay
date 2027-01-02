#!/workspace/flight-replay/venv/bin/python3
"""Verify an assembled next stage tree against its base. Read only."""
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
base_cards = re.findall(r'<article class="card" data-id="([^"]+)"', open(B + "flights/index.html").read())
check(len(cards) == len(base_cards) + len(added) + len(added_nasa)
      and len(cards) == len(set(cards))
      and set(base_cards).issubset(cards)
      and set(added).issubset(cards)
      and {f['id'] for f in api['flights']}.issubset(cards),
      f"catalog cards {len(cards)} = base {len(base_cards)} + added {len(added) + len(added_nasa)}, preserving existing cards and including all API flights")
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
    check(g is None or re.fullmatch(r"\d{4}-[A-Z]?\d{3}", str(g)) is not None, f"{s} GCAT tag {g}")
    if g is None:
        check("GCAT had not listed" in (m.get("launch_utc_source") or ""), f"{s} documented GCAT fallback")
    src = srcs.get(s, {})
    h = open(S + "flights/" + s + "/index.html", encoding="utf-8").read()
    check(src.get("video_id") and src["video_id"] in h and src.get("channel") in h, f"{s} source credit on page ({src.get('channel')} {src.get('video_id')})")
    check(s in ap and ((src.get("platform") == "x" and ap[s].get("x_broadcast_id") == src.get("video_id") and ap[s].get("youtube_video_id") is None) or (src.get("platform") != "x" and ap[s].get("youtube_video_id") == src.get("video_id"))), f"{s} API source matches")
    check(f"https://flightreplay.org/flights/{s}/" in sm, f"{s} in sitemap")
    _proof_links = re.findall(r'href="/verify/([^"/]+)\.json"', h)
    check(all(os.path.exists(S + "verify/" + v + ".json") and v == s for v in _proof_links), f"{s} no broken or unrelated proof links")
    if s.startswith("f9-"):
        _sec = re.search(r'<h2>Source Proof</h2>(.*?)<h2>Provenance', h, re.S)
        check(_sec is not None and "<code>" + str(src.get("video_id")) + "</code>" in _sec.group(1), f"{s} report Source Proof section names its own video")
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
        l = re.sub(r"v=202[67]\d{4}[a-z]", "v=TAG", l)
        return re.sub(r"Family baseline size: <strong>N=\d+</strong>", "Family baseline size: <strong>N=N</strong>", l)
    if [norm(l) for l in la] != [norm(l) for l in lb]:
        page_bad.append(e["name"])
check(not page_bad, f"base report pages differ only by baseline size, build tag or Max Q wording ({len(page_bad)} other: {page_bad[:8]})")
viewer_bad = []
for p in ("globe.js", "app.js", "hud.js", "sim_vehicles.js", "charts.js", "proof.js", "tlm_panel.js", "sim_hud.js", "sim_overlay.js", "sim_csv_drop.js", "compare/compare3d.js", "sim/sim.js"):
    if not os.path.exists(B + p):
        continue
    ta = re.sub(r"v=202[67]\d{4}[a-z]", "v=TAG", open(B + p, encoding="utf-8").read())
    tb = re.sub(r"v=202[67]\d{4}[a-z]", "v=TAG", open(S + p, encoding="utf-8").read()) if os.path.exists(S + p) else None
    if ta != tb:
        viewer_bad.append(p)
check(not viewer_bad, f"viewer code identical to base except build tag (differs: {viewer_bad})")
print(f"base flight data files changed: {len(changed)} (family baseline recompute only: {len(baseline_only)}, unexpected: {len(unexpected)}) {changed[:8]}")
if added:
    import importlib.util as _bt_util
    _bt_spec = _bt_util.spec_from_file_location("flight_replay_build_tag", "/workspace/flight-replay-archive/new_launches/lib/build_tag.py")
    _bt = _bt_util.module_from_spec(_bt_spec)
    _bt_spec.loader.exec_module(_bt)
    _bt_errors = _bt.consistency_errors(S, require_summary=True)
    _bt_base = json.load(open(B + "api/flights.json")).get("build") or ""
    _bt_new = json.load(open(S + "api/flights.json")).get("build") or ""
    if _bt_new <= _bt_base:
        _bt_errors.append(f"staged build {_bt_new!r} is not newer than base build {_bt_base!r}")
    check(not _bt_errors, f"new build tag is consistent and newer than base ({_bt_base} -> {_bt_new}; errors: {_bt_errors})")

print("VERIFY " + ("OK" if not fails else f"FAILED ({len(fails)})"))

# R7_PHYSICS_GATE_VERIFY: X-02 physics gate across all webcast flights + non-generic slug check
_r7_alt_bad = []
_r7_spd_bad = []
_r7_generic = []
_GENERIC_SLUGS = {"nrol", "starlink", "falcon", "falcon9", "electron", "newglenn", "starship", "unknown", "mission", "launch"}
for _s in added:
    if not _s or _s in _GENERIC_SLUGS or len(_s) < 6 or not re.search(r"\d", _s):
        _r7_generic.append(_s)
for _e in idx:
    _jp = S + "data/" + _e["file"]
    if not os.path.exists(_jp):
        continue
    _d = json.load(open(_jp, encoding="utf-8"))
    _m = _d.get("meta") or {}
    if _m.get("planned_trajectory") or _m.get("data_source_type") == "nasa_flight_report":
        continue
    for _vk, _tr in (_d.get("vehicles") or {}).items():
        _ts = _tr.get("t") or []
        _alts = _tr.get("alt_km") or []
        _spds = _tr.get("speed_kmh") or []
        _ast = _tr.get("alt_status") or []
        _sst = _tr.get("speed_status") or []
        _pa = None
        for _i in range(min(len(_ts), len(_alts))):
            if _alts[_i] is None: continue
            if _i < len(_ast) and _ast[_i] in ("missing", "dropped", "gap", "rejected", "withheld"): continue
            if _pa is not None:
                _dt = _ts[_i] - _ts[_pa]
                if _dt > 0 and abs(_alts[_i] - _alts[_pa]) / _dt > 9.5:
                    _r7_alt_bad.append((_e["name"], _vk, _ts[_i], round(abs(_alts[_i] - _alts[_pa]) / _dt, 2)))
            _pa = _i
        _ps = None
        for _i in range(min(len(_ts), len(_spds))):
            if _spds[_i] is None: continue
            if _i < len(_sst) and _sst[_i] in ("missing", "dropped", "gap", "rejected", "withheld"): continue
            if 0 <= _ts[_i] <= 30 and _spds[_i] > 40.0 * _ts[_i] + 150.0:
                _r7_spd_bad.append((_e["name"], _vk, _ts[_i], _spds[_i]))
            if _ps is not None:
                _dt = _ts[_i] - _ts[_ps]
                if _dt > 0 and abs(_spds[_i] - _spds[_ps]) / _dt > 500.0:
                    _r7_spd_bad.append((_e["name"], _vk, _ts[_i], round(abs(_spds[_i] - _spds[_ps]) / _dt, 1)))
            _ps = _i
check(not _r7_generic, f"no generic newly added slugs ({_r7_generic})")
check(not _r7_alt_bad, f"X-02 physics gate: 0 webcast altitude jumps >9.5 km/s (found {len(_r7_alt_bad)}: {_r7_alt_bad[:5]})")
check(not _r7_spd_bad, f"X-02 physics gate: 0 webcast speed anomalies (found {len(_r7_spd_bad)}: {_r7_spd_bad[:5]})")

raise SystemExit(1 if fails else 0)

# R8_TWO_NEIGHBOUR_VERIFY: Y-05 two-neighbour altitude spike check (> 3.0 km/s against both neighbours)
import json as _r8_json, os as _r8_os, sys as _r8_sys
_r8_tree = _r8_sys.argv[1] if len(_r8_sys.argv) > 1 and _r8_os.path.isdir(_r8_sys.argv[1]) else None
if _r8_tree and _r8_os.path.exists(_r8_os.path.join(_r8_tree, "data", "index.json")):
    _r8_idx = _r8_json.load(open(_r8_os.path.join(_r8_tree, "data", "index.json"), encoding="utf-8"))
    _r8_fls = _r8_idx["flights"] if isinstance(_r8_idx, dict) else _r8_idx
    _r8_spikes = []
    for _f in _r8_fls:
        _fp = _r8_os.path.join(_r8_tree, "data", _f["file"])
        if not _r8_os.path.exists(_fp): continue
        _d = _r8_json.load(open(_fp, encoding="utf-8"))
        _m = _d.get("meta") or {}
        if _m.get("planned_trajectory") or _m.get("data_source_type") == "nasa_flight_report": continue
        for _vk, _tr in (_d.get("vehicles") or {}).items():
            _ts, _al, _st = _tr.get("t") or [], _tr.get("alt_km") or [], _tr.get("alt_status") or []
            _vis = [i for i in range(min(len(_ts), len(_al))) if _al[i] is not None and (i >= len(_st) or _st[i] not in ("missing","dropped","gap","rejected","withheld"))]
            for _k in range(1, len(_vis) - 1):
                _p, _i, _q = _vis[_k - 1], _vis[_k], _vis[_k + 1]
                _dt1, _dt2, _dts = _ts[_i] - _ts[_p], _ts[_q] - _ts[_i], _ts[_q] - _ts[_p]
                if _dt1 > 0 and _dt2 > 0 and _dts > 0:
                    if abs(_al[_i] - _al[_p]) / _dt1 > 3.0 and abs(_al[_q] - _al[_i]) / _dt2 > 3.0 and abs(_al[_q] - _al[_p]) / _dts <= 3.0:
                        _r8_spikes.append((_f["name"], _vk, _ts[_i], _al[_i]))
    if _r8_spikes:
        raise SystemExit(f"R8 Y-05 two-neighbour spike check failed ({len(_r8_spikes)} spikes): {_r8_spikes[:6]}")

# R10_CLIMB_SPEED_VERIFY: Z-05 climb-rate vs speed gate across all webcast flights
import json as _r10_json, os as _r10_os, sys as _r10_sys
_r10_tree = _r10_sys.argv[1] if len(_r10_sys.argv) > 1 and _r10_os.path.isdir(_r10_sys.argv[1]) else None
if _r10_tree and _r10_os.path.exists(_r10_os.path.join(_r10_tree, "data", "index.json")):
    _r10_idx = _r10_json.load(open(_r10_os.path.join(_r10_tree, "data", "index.json"), encoding="utf-8"))
    _r10_fls = _r10_idx["flights"] if isinstance(_r10_idx, dict) else _r10_idx
    _r10_bad = {"missing", "dropped", "gap", "rejected", "withheld"}
    _r10_viols = []
    for _f in _r10_fls:
        _fp = _r10_os.path.join(_r10_tree, "data", _f["file"])
        if not _r10_os.path.exists(_fp): continue
        _d = _r10_json.load(open(_fp, encoding="utf-8"))
        _m = _d.get("meta") or {}
        if _m.get("family") == "shuttle" or _m.get("planned_trajectory") or _m.get("data_source_type") == "nasa_flight_report": continue
        for _vk, _tr in (_d.get("vehicles") or {}).items():
            _ts, _al, _sp = _tr.get("t") or [], _tr.get("alt_km") or [], _tr.get("speed_kmh") or []
            _ast, _sst = _tr.get("alt_status") or [], _tr.get("speed_status") or []
            _vis = [i for i in range(min(len(_ts), len(_al))) if _al[i] is not None and (i >= len(_ast) or _ast[i] not in _r10_bad)]
            for _k in range(len(_vis) - 1):
                _p, _q = _vis[_k], _vis[_k + 1]
                _dt = _ts[_q] - _ts[_p]
                if _dt <= 0: continue
                _si = _sp[_p] if (_p < len(_sp) and _sp[_p] is not None and (_p >= len(_sst) or _sst[_p] not in _r10_bad)) else None
                _sj = _sp[_q] if (_q < len(_sp) and _sp[_q] is not None and (_q >= len(_sst) or _sst[_q] not in _r10_bad)) else None
                if _si is not None and _sj is not None: _vm = max(_si, _sj) / 3600.0
                elif _dt <= 3 and (_si is not None or _sj is not None): _vm = (_si if _si is not None else _sj) / 3600.0
                else: continue
                if abs(_al[_q] - _al[_p]) > _vm * _dt + 1.05:
                    _r10_viols.append((_f["name"], _vk, _ts[_p], _ts[_q], _al[_p], _al[_q], round(_vm, 2)))
    if _r10_viols:
        raise SystemExit(f"R10 Z-05 climb-rate vs speed check failed ({len(_r10_viols)} viols): {_r10_viols[:6]}")
