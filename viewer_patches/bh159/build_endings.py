#!/usr/bin/env python3
"""Build endings_catalog.json from GCAT TSVs, CelesTrak GP cache, and NASA flight report metadata."""
import json, math, os, re, sys
from collections import Counter, defaultdict

SITE = sys.argv[1] if len(sys.argv) > 1 else "/workspace/bh156-work/stage_site"
CACHE = "/workspace/flight-replay-archive/endings_build/gcat_cache"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/workspace/flight-replay-archive/endings_build/endings_catalog.json"

def load_tsv(path):
    rows = []
    with open(path, encoding="utf-8", errors="ignore") as f:
        hdr = None
        for line in f:
            if line.startswith("#"):
                if hdr is None:
                    hdr = [c.strip().lstrip("#") for c in line.rstrip("\n").split("\t")]
                continue
            if not line.strip() or hdr is None:
                continue
            parts = [c.strip() for c in line.rstrip("\n").split("\t")]
            if len(parts) < len(hdr):
                parts += [""] * (len(parts) - len(parts))
            rows.append(dict(zip(hdr, parts)))
    return rows

def fnum(s):
    if s is None: return None
    s = str(s).strip()
    if not s or s in ("-", "?", "Inf", "inf"): return None
    s = re.sub(r'[?~*+]+$', '', s)
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except ValueError:
        return None

def clean_nasa_source(label):
    # Extract concise report identifier without mid-word truncation
    m_code = re.search(r'\b(MPR-SAT-FE-[0-9-]+|MSC-[A-Z0-9-]+|NASA TM X-[0-9]+)\b', label)
    m_miss = re.search(r'\b(Apollo \d+|Skylab \d+|Gemini \d+[A-Z]?|Artemis I|SA-\d+|AC-\d+|AS-\d+)\b', label)
    if m_miss and m_code:
        return f"NASA {m_miss.group(1)} Flight Report ({m_code.group(1)})"
    if m_miss:
        return f"NASA {m_miss.group(1)} Flight Report"
    return label.split("(")[0].strip()

launches = load_tsv(f"{CACHE}/launch.tsv")
launch_by_tag = {r["Launch_Tag"].strip(): r for r in launches if r.get("Launch_Tag")}

months = {"Jan":"01","Feb":"02","Mar":"03","Apr":"04","May":"05","Jun":"06",
          "Jul":"07","Aug":"08","Sep":"09","Oct":"10","Nov":"11","Dec":"12"}
launch_by_date = defaultdict(list)
for r in launches:
    m = re.match(r'^(\d{4})\s+([A-Za-z]{3})\s+(\d{1,2})', r.get("Launch_Date","").strip())
    if m and m.group(2) in months:
        launch_by_date[f"{m.group(1)}-{months[m.group(2)]}-{int(m.group(3)):02d}"].append(r)

sat_by_tag = defaultdict(list)
for fname in ["satcat.tsv", "satcat070k.tsv", "auxcat.tsv", "ftocat.tsv"]:
    for r in load_tsv(f"{CACHE}/{fname}"):
        lt = r.get("Launch_Tag", "").strip()
        if lt and lt != "-":
            r["_src"] = fname
            sat_by_tag[lt].append(r)

ct_cache = json.load(open(f"{CACHE}/celestrak_gp.json")) if os.path.exists(f"{CACHE}/celestrak_gp.json") else {}
tag_re = re.compile(r'\b((?:19|20)\d{2}-(?:\d{3}|[UF]\d{2})[A-Z]?)\b')

def resolve_ltag(fid, fam, m):
    tag = m.get("gcat_tag", "")
    if not tag:
        for k in ["launch_utc_source", "assumptions", "checkpoint_note", "partial_note"]:
            v = str(m.get(k, ""))
            mt = tag_re.search(v)
            if mt:
                tag = mt.group(1)
                break
    ltag = re.sub(r'[A-Z]+$', '', tag) if tag and not re.search(r'-[UF]\d{2}$', tag) else tag
    if ltag in launch_by_tag:
        return ltag
    if m.get("launch_utc"):
        dt = str(m["launch_utc"])[:10]
        cands = launch_by_date.get(dt, [])
        fam_lv = {
            "falcon": ["falcon"], "electron": ["electron"], "starship": ["starship", "super heavy"],
            "newglenn": ["new glenn"], "h3": ["h3"], "saturnv": ["saturn v", "saturn 5"],
            "saturn1": ["saturn i", "saturn 1", "saturn c-1"], "saturnib": ["saturn ib", "saturn 1b"],
            "gemini": ["titan ii", "gemini"], "atlascentaur": ["atlas", "centaur"], "sls": ["sls"],
        }.get(fam, [])
        good = [c for c in cands if any(w in (c.get("LV_Type","") + " " + c.get("Variant","") + " " + c.get("Flight","") + " " + c.get("Mission","")).lower() for w in fam_lv)]
        if len(good) == 1:
            return good[0]["Launch_Tag"].strip()
        elif len(good) > 1:
            hhmm = re.sub(r'[^0-9]', '', str(m["launch_utc"])[11:16])
            if len(hhmm) == 4:
                mins = int(hhmm[:2])*60 + int(hhmm[2:])
                best, best_diff = None, 999999
                for c in good:
                    mt2 = re.search(r'\b(\d{2})(\d{2})', c.get("Launch_Date","")[11:])
                    if mt2:
                        diff = abs(int(mt2.group(1))*60 + int(mt2.group(2)) - mins)
                        if diff < best_diff:
                            best_diff, best = diff, c
                if best and best_diff <= 15:
                    return best["Launch_Tag"].strip()
    return ""

def pick_sat_orbit(ltag):
    sats = sat_by_tag.get(ltag, [])
    def score(s):
        pe = fnum(s.get("Perigee"))
        ap = fnum(s.get("Apogee"))
        inc = fnum(s.get("Inc"))
        # Require bound Earth orbit (both perigee and apogee >= 80 km)
        if pe is None or ap is None or pe < 80 or ap < 80:
            return -1000
        sc = 0
        tp = s.get("Type", "")
        if tp.startswith("P"): sc += 100
        elif tp.startswith("R"): sc += 20
        piece = s.get("Piece", "")
        if piece.endswith("A"): sc += 50
        if inc is not None: sc += 20
        if s.get("_src") == "satcat.tsv": sc += 10
        elif s.get("_src") == "satcat070k.tsv": sc += 9
        return sc
    valid = [s for s in sats if score(s) > -1000]
    if not valid:
        return None
    valid.sort(key=score, reverse=True)
    s = valid[0]
    return {
        "piece": s.get("Piece", ltag).strip(),
        "name": s.get("PLName", "").strip() or s.get("Name", "").strip(),
        "perigee_km": fnum(s.get("Perigee")),
        "apogee_km": fnum(s.get("Apogee")),
        "inclination_deg": fnum(s.get("Inc")),
        "src": "GCAT",
    }

def pick_ct_orbit(ltag):
    objs = ct_cache.get(ltag) or []
    if not objs:
        return None
    o = objs[0]
    n = float(o["MEAN_MOTION"])
    e = float(o["ECCENTRICITY"])
    inc = float(o["INCLINATION"])
    a = (398600.4418 / ((2 * math.pi * n / 86400.0) ** 2)) ** (1.0 / 3.0)
    pe = round(a * (1 - e) - 6378.137, 1)
    ap = round(a * (1 + e) - 6378.137, 1)
    if pe < 80 or ap < 80:
        return None
    return {
        "piece": o["OBJECT_ID"],
        "name": o["OBJECT_NAME"],
        "perigee_km": pe,
        "apogee_km": ap,
        "inclination_deg": round(inc, 2),
        "src": "CelesTrak",
    }

def detect_booster_ending(fid, fam, d):
    if fam not in ("falcon", "newglenn", "starship"):
        return None
    vkey = "booster" if fam == "starship" else "stage1"
    v = d.get("vehicles", {}).get(vkey)
    if not v:
        return None
    ts = v.get("t") or []
    al = v.get("alt_km") or []
    sp = v.get("speed_kmh") or []
    pts = [(ts[i], al[i], sp[i] if i < len(sp) else None)
           for i in range(min(len(ts), len(al)))
           if ts[i] is not None and al[i] is not None]
    if len(pts) < 10:
        return None
    max_alt = max(p[1] for p in pts)
    max_idx = max(range(len(pts)), key=lambda i: pts[i][1])
    if max_alt < 20.0 or max_idx >= len(pts) - 5:
        return None
    tail = pts[max_idx:]
    last_t, last_a, _ = tail[-1]
    if last_a > 0.5:
        return None
    # Require a REAL non-null speed sample within the last 12 s of the track <= 80 km/h
    # (never mark LANDED if speed telemetry cut off at 900+ km/h!)
    recent_sp = [(t, a, s) for (t, a, s) in tail if t >= last_t - 12 and s is not None]
    if not recent_sp or min(s for (_, _, s) in recent_sp) > 80.0:
        return None
    # Find earliest touchdown sample in the last 20 s where alt <= 0.25 and speed <= 40
    td_t = last_t
    for t, a, s in tail[-25:]:
        if t >= last_t - 20 and a <= 0.25 and s is not None and s <= 40.0:
            td_t = t
            break
    if fam == "starship":
        if fid in ("ss5", "ss7", "ss8"):
            return {"type": "catch", "t": td_t, "label": "BOOSTER CAUGHT", "vehicle": vkey}
        return {"type": "splashdown", "t": td_t, "label": "BOOSTER SPLASHDOWN", "vehicle": vkey}
    return {"type": "landed", "t": td_t, "label": "BOOSTER LANDED", "vehicle": vkey}

PAGE_NOTES = {
    "f9-20251102-bandwagon-4": "CelesTrak SATCAT 2025-248A lists 570 x 571 km, 45.41 deg (catalogs disagree on inclination: 42.41 vs 45.41 deg).",
    "f9-20250527-starlink-17-1": "Initial insertion; CelesTrak SATCAT 2025-112A lists raised operational orbit 465 x 466 km, 97.29 deg.",
    "f9-20250422-bandwagon-3": "Cross-check: CelesTrak SATCAT 2025-081A (KORSAT-3) lists 554 x 581 km, 45.41 deg.",
    "rl-20260619-victus-haze-puma": "Cross-check: CelesTrak SATCAT 2026-142A lists 489 x 511 km, 97.45 deg.",
    "bo_newglenn_ng3": "Partial failure (lower-than-intended orbit, reentered Apr 20, 2026). CelesTrak SATCAT 2026-085A lists 265 x 485 km, 42.96 deg (catalogs disagree on perigee and inclination).",
}

FAILURE_INFO = {
    "ss1": ("Vehicle lost, T+3:59 (FTS)", "First stage anomaly; flight termination activated at T+3:59 (apogee 39 km)."),
    "ss2": ("Vehicle lost, T+8:05 (FTS)", "Booster lost after hot staging; Ship flight termination activated at T+8:05 (apogee 149 km)."),
    "ss7": ("Vehicle lost, T+8:27", "Ship lost after engine shutdowns during ascent at T+8:27 (apogee 146 km). Booster caught."),
    "ss8": ("Vehicle lost, T+9:30", "Ship lost after engine shutdowns during ascent at T+9:30 (apogee 146 km). Booster caught."),
    "h3f8": ("Vehicle lost (PAF failure)", "Payload attach fitting failed; satellite separated early and failed to reach orbit."),
    "ac3": ("Vehicle lost, T+8:16", "Centaur hydraulic pump failure caused early cutoff at T+496 s; failed to reach orbit."),
}

def main():
    idx = json.load(open(f"{SITE}/data/index.json"))
    endings = {}
    counts = Counter()
    no_card = []

    for e in idx:
        fid = e["name"]
        fam = e["family"]
        if fam == "shuttle":
            continue
        jp = os.path.join(SITE, e["file"]) if os.path.exists(os.path.join(SITE, e["file"])) else os.path.join(SITE, "data", fid + ".json")
        d = json.load(open(jp))
        m = d.get("meta", {})
        ltag = resolve_ltag(fid, fam, m)
        lr = launch_by_tag.get(ltag, {})
        lc = lr.get("LaunchCode", "")
        booster_end = detect_booster_ending(fid, fam, d)

        if fid in FAILURE_INFO or (lc.startswith(("OF", "NF", "SF")) and fid not in ("bo_newglenn_ng3", "ac4")):
            headline, detail = FAILURE_INFO.get(fid, ("Vehicle lost", lr.get("Notes", "Failed to reach intended orbit.")))
            ap = fnum(lr.get("Apogee"))
            endings[fid] = {
                "type": "lost",
                "headline": headline,
                "detail": detail,
                "apogee_km": round(ap, 1) if ap is not None and ap > 0 else None,
                "source": f"GCAT {ltag}" if ltag else "Official flight record",
                "source_kind": "catalog",
                "gcat_id": ltag or None,
                "booster_ending": booster_end,
            }
            counts["lost"] += 1
            continue

        # NASA flight report insertion orbit
        nasa_orb = None
        if fam in ("saturnv", "saturn1", "saturnib", "gemini", "atlascentaur", "sls"):
            for ev in d.get("events", []):
                if ev.get("key") == "orbit_ins" and ev.get("method"):
                    mt = re.search(r'(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*km(?:,\s*(\d+(?:\.\d+)?)\s*deg)?', ev["method"])
                    if mt:
                        v1, v2 = float(mt.group(1)), float(mt.group(2))
                        pe, ap = min(v1, v2), max(v1, v2)
                        inc = float(mt.group(3)) if mt.group(3) else fnum(lr.get("Inc"))
                        src_label = (m.get("sources") or [{}])[0].get("label", "NASA Flight Report")
                        nasa_orb = {
                            "perigee_km": round(pe, 1),
                            "apogee_km": round(ap, 1),
                            "inclination_deg": round(inc, 2) if inc is not None else None,
                            "source": clean_nasa_source(src_label),
                        }
            if not nasa_orb and fid == "apollo6":
                nasa_orb = {"perigee_km": 173.2, "apogee_km": 360.1, "inclination_deg": 32.55, "source": "NASA Apollo 6 Flight Report (AS-502)"}

        if fid in ("ss3", "ss4", "ss5", "ss6", "ss11", "ss12", "ss13", "as202", "f9-20260623-starfall-demo"):
            ap = fnum(lr.get("Apogee"))
            if ap is None:
                so = pick_sat_orbit(ltag)
                if so and so["apogee_km"] is not None:
                    ap = so["apogee_km"]
            lbl = "Transatmospheric test flight" if fam == "starship" else "Suborbital flight"
            if fid == "as202":
                lbl = "Suborbital test flight (Apollo CSM)"
            elif fid == "f9-20260623-starfall-demo":
                lbl = "Suborbital demonstration flight"
            endings[fid] = {
                "type": "suborbital",
                "headline": f"Suborbital, apogee {round(ap)} km" if ap is not None and ap > 0 else "Suborbital flight",
                "detail": lbl + (f" ({round(ap)} km apogee)" if ap is not None and ap > 0 else ""),
                "apogee_km": round(ap, 1) if ap is not None and ap > 0 else None,
                "source": f"GCAT {ltag}" if ltag else "Official flight record",
                "source_kind": "catalog",
                "gcat_id": ltag or None,
                "booster_ending": booster_end,
            }
            counts["suborbital"] += 1
            continue

        if nasa_orb:
            endings[fid] = {
                "type": "orbit",
                "perigee_km": nasa_orb["perigee_km"],
                "apogee_km": nasa_orb["apogee_km"],
                "inclination_deg": nasa_orb["inclination_deg"],
                "source": nasa_orb["source"],
                "source_kind": "report",
                "gcat_id": ltag or None,
                "note": "Parking orbit at insertion (NASA post-flight report)." if fam == "saturnv" and lc == "DS" else "Insertion orbit (NASA post-flight report).",
                "booster_ending": booster_end,
            }
            counts["orbit_report"] += 1
            continue

        so = pick_sat_orbit(ltag)
        use_ct = False
        if so is None:
            ct = pick_ct_orbit(ltag)
            if ct:
                so = ct
                use_ct = True
        if so is None:
            pe_l = fnum(lr.get("Perigee"))
            ap_l = fnum(lr.get("Apogee"))
            inc_l = fnum(lr.get("Inc"))
            if pe_l is not None and ap_l is not None and pe_l >= 80 and ap_l >= 80:
                so = {
                    "piece": ltag,
                    "name": lr.get("Mission", ""),
                    "perigee_km": pe_l,
                    "apogee_km": ap_l,
                    "inclination_deg": inc_l,
                    "src": "GCAT",
                }
                use_ct = False

        if so and so["perigee_km"] is not None and so["apogee_km"] is not None and so["perigee_km"] >= 80 and so["apogee_km"] >= 80:
            pe = round(so["perigee_km"], 1)
            ap = round(so["apogee_km"], 1)
            inc = round(so["inclination_deg"], 2) if so["inclination_deg"] is not None else fnum(lr.get("Inc"))
            if inc is not None: inc = round(inc, 2)
            if ap < pe: pe, ap = ap, pe
            src_prefix = "CelesTrak" if use_ct else "GCAT"
            piece = so["piece"] or ltag
            note = PAGE_NOTES.get(fid)
            if not note:
                if fid == "ac4":
                    note = "Reached parking orbit; Centaur second-burn restart failed."
                elif lc == "DS":
                    note = "Deep-space mission; initial Earth parking/transfer orbit shown."
                elif fam == "starship":
                    note = "Starlink payloads deployed to orbit; Ship flew transatmospheric profile."
            endings[fid] = {
                "type": "orbit",
                "perigee_km": pe,
                "apogee_km": ap,
                "inclination_deg": inc,
                "source": f"{src_prefix} {piece}",
                "source_kind": "catalog",
                "gcat_id": piece,
                "payload": so.get("name") or None,
                "note": note,
                "booster_ending": booster_end,
            }
            counts["orbit_celestrak" if use_ct else "orbit_gcat"] += 1
        else:
            no_card.append(fid)
            counts["no_card"] += 1

    with open(OUT, "w") as f:
        json.dump(endings, f, indent=2, sort_keys=True)
    print("Wrote", OUT)
    print("Counts:", dict(counts))
    print("Booster endings:", sum(1 for v in endings.values() if v.get("booster_ending")),
          dict(Counter(v["booster_ending"]["type"] for v in endings.values() if v.get("booster_ending"))))
    print("No-card:", no_card)
    # Sanity check: 0 weird orbits
    weird = [k for k, v in endings.items() if v["type"] == "orbit" and (v["perigee_km"] < 80 or v["apogee_km"] < 80 or v["perigee_km"] > v["apogee_km"] or v["inclination_deg"] is None)]
    print("Weird orbits:", weird)
    print("h3f10:", endings.get("h3f10"))
    print("apollo11:", endings.get("apollo11"))

if __name__ == "__main__":
    main()
