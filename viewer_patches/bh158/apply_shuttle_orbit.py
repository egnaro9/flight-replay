#!/usr/bin/env python3
"""Extend Shuttle planned-ascent replays from ET separation through orbit insertion.

Usage: apply_shuttle_orbit.py <tree> <build-tag>
Idempotent. Works before or after apply_shuttle_etsep.py. Does not deploy.
Post-MECO values are NASA planned OMS data. Coast arcs between published events are
computed two-body coasts, not measured.
"""
import os, re, sys, json, math, base64

HERE = os.path.dirname(os.path.abspath(__file__))
MU = 398600.4418
RE = 6378.137
NM = 1.852
OMEGA = 7.2921159e-5
G0 = 9.80665
R_TRACK = 6371.0
VISUAL_BURN_S = 8.0
TAIL_S = 20.0
NOTE_PREFIX = "ORBIT INSERTION: "
LINE = " After MECO: OMS burns and orbit from the press kit plan; coast arcs between published events are computed, not measured."

def die(msg):
    raise SystemExit("ERROR: " + msg)

def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()

def write(p, s):
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)

def met(t):
    m = int(t // 60)
    s = t - 60 * m
    if abs(s - round(s)) < 1e-6:
        return "%02d:%02d" % (m, int(round(s)))
    return "%02d:%04.1f" % (m, s)

FLIGHTS = {
 "sts-1": {
  "kind": "two",
  "cite": 'NASA STS-1 Press Kit, table "STS-1 FLIGHT SEQUENCE OF EVENTS", page 15',
  "meco_orbit": (80, 13),
  "burns": [
   {"name": "OMS-1", "ign": 632, "cut": 721, "dv": "165 fps", "after": (130, 57)},
   {"name": "OMS-2", "ign": 2640, "cut": 2715, "dv": "137 fps", "after": (130, 130)},
  ],
  "printed": "MECO 0:08:32 Orbit = 13/80 n. mi.; OMS-1 Ignition 0:10:32 Delta V=165 fps; OMS-1 Cutoff 0:12:01 Orbit=130/57 n. mi.; OMS-2 Ignition 0:44:00 Delta V-137 fps; OMS-2 Cutoff 0:45:15 Orbit=130/130 n. mi.",
 },
 "sts-2": {
  "kind": "two",
  "cite": 'NASA STS-2 Press Kit, table "SPACE SHUTTLE MISSION EVENTS", page 13',
  "meco_orbit": (80.2, 13.5),
  "burns": [
   {"name": "OMS-1", "ign": 633.4, "cut": 716.4, "dv": "146 fps", "after": (120.2, 53.5), "cut_alt_km": 131.6},
   {"name": "OMS-2", "ign": 2511.4, "cut": 2584.4, "dv": "122 fps", "after": (120.2, 120.2), "cut_alt_km": 222.4},
  ],
  "printed": "OMS-1 Ignition 000:10:33.4 alt 126.2 km orbit 80.2x13.5; OMS-1 Cutoff 000:11:56.4 alt 131.6 km V-146 fps orbit 120.2x53.5; OMS-2 Ignition 000:41:51.4 alt 223.7 km; OMS-2 Cutoff 000:43:04.4 alt 222.4 km V-122 fps orbit 120.2x120.2. The orbit figures sit in the range columns and are nautical miles: 120.2 n. mi. is 222.6 km, matching the printed altitude 223.7 km at OMS-2 ignition.",
 },
}

DIRECT = [
 ("sts-29", 2393, (156, 35), (160, 160), 14, "OMS 2 Burn 0/00:39:53; Direct insertion ascent: No OMS 1 required; post-OMS 2: 160 x 160"),
 ("sts-30", 2667, (85, 3), (160, 160), 15, "OMS 1 Burn 00/00:10:31; OMS 2 Burn 00/00:44:27; post-OMS 1: 160 x 51 nm; post-OMS 2: 160 x 160 nm"),
 ("sts-31", 2558, (325, 27), (330, 310), 9, "OMS 2 Burn 00/00:42:38; post-OMS 2: 330 x 310"),
 ("sts-32", 2427, (186, 34), (190, 160), 13, "OMS 2 Burn 00/00:40:27; post-OMS 2: 190 x 160, footnote: highly variable depending on real-time LDEF altitude"),
 ("sts-34", 2388, (157, 39), (161, 161), 13, "OMS 2 Burn 00/00:39:48; post-OMS 2: 161 x 161 nm"),
 ("sts-35", 2422, (185, 33), (190, 190), 11, "OMS 2 Burn 00/00:40:22; post-OMS 2: 190 x 190"),
 ("sts-37", 2504, (238, 32), (243, 243), 11, "OMS 2 Burn 00/00:41:44; post-OMS 2: 243 x 243 nautical miles"),
 ("sts-39", 2280, (136, 23), (140, 140), 11, "OMS 2 Burn 00/00:38:00; post-OMS 2: 140 x 140 nautical miles"),
 ("sts-40", 2540, (155, 40), (160, 150), 12, "OMS 2 Burn 00/00:42:20; post-OMS 2: 160 x 150 nautical miles"),
 ("sts-41", 2395, (157, 35), (160, 160), 9, "OMS 2 Burn (160 x 160 n.m.) 00/00:39:55; post-OMS 2: 160/160 n.m."),
 ("sts-42", 2172, (160, 17), (163, 163), 8, "OMS-2 Burn 00/00:36:12; post-OMS 2: 163 x 163 nautical miles"),
 ("sts-43", 2397, (157, 35), (160, 159), 11, "OMS-2 Burn 00/00:39:57; post-OMS 2: 160 x 159 nautical miles"),
 ("sts-44", 2447, (192, 34), (196, 195), 9, "OMS-2 Burn 00/00:40:47; post-OMS 2: 196 x 195 nautical miles"),
 ("sts-45", 2228, (157, 19), (161, 160), 10, "OMS-2 Burn 00/00:37:08; post-OMS 2: 161 x 160 nautical miles"),
 ("sts-46", 2484, (226, 32), (230, 230), 12, "OMS-2 Burn 00/00:41:24; post-OMS 2: 230 x 230 nautical miles"),
 ("sts-47", 2172, (160, 17), (163, 163), 13, "OMS-2 Burn 00/00:36:12; post-OMS 2: 163 x 163 nautical miles"),
 ("sts-48", 2621, (287, 35), (291, 293), 12, "OMS-2 Burn 00/00:43:41; post-OMS 2: 291 x 293 nautical miles. The same kit ON-ORBIT EVENTS table lists OMS-2 at 00/00:48:00 with 291x293; the trajectory sequence time is used"),
 ("sts-49", 2398, (179, 32), (183, 95), 12, "OMS-2 Burn 00/00:39:58; post-OMS 2: 183 x 95 nautical miles"),
 ("sts-52", 2395, (156, 35), (163, 160), 11, "OMS-2 Burn 00/00:39:55; after OMS-2: 163 x 160 nautical miles"),
 ("sts-53", 2217, (198, 11), (201, 200), 10, "OMS-2 Burn 00/00:36:57; after OMS-2: 201 x 200 nautical miles"),
]
NAMED = {"sts-29","sts-31","sts-32","sts-35","sts-42","sts-43","sts-44","sts-45","sts-46","sts-48","sts-49","sts-52","sts-53"}
for slug, t2, meco, after, page, printed in DIRECT:
    burns = [{"name": "OMS-2", "ign": t2, "cut": None, "dv": None, "after": after}]
    if slug == "sts-30":
        burns = [
            {"name": "OMS-1", "ign": 631, "cut": None, "dv": None, "after": (160, 51)},
            {"name": "OMS-2", "ign": t2, "cut": None, "dv": None, "after": after},
        ]
    if slug == "sts-40":
        title = "FLIGHT SEQUENCE OF EVENTS"
    elif slug in NAMED:
        title = slug.upper() + " TRAJECTORY SEQUENCE OF EVENTS"
    else:
        title = "TRAJECTORY SEQUENCE OF EVENTS"
    FLIGHTS[slug] = {
        "kind": "direct",
        "cite": 'NASA %s Press Kit, table "%s", page %d' % (slug.upper(), title, page),
        "meco_orbit": meco,
        "burns": burns,
        "printed": printed,
    }

HELD = {
 "sts-119": "NASA STS-119 Press Kit, mission profile, PDF page 19: Altitude 122 Nautical Miles (140 Miles) Orbital Insertion; inclination 51.6 degrees. No OMS burn time and no apogee by perigee pair are printed.",
 "sts-121": "NASA STS-121 Press Kit, mission profile, PDF page 21: Altitude 122 nautical miles Orbital insertion; inclination 51.6 degrees. No OMS burn time and no apogee by perigee pair are printed.",
 "sts-135": "NASA STS-135 Press Kit, mission profile, PDF page 69: Altitude 122 Nautical Miles (140 Miles) Orbital Insertion; inclination 51.6 degrees. No OMS burn time and no apogee by perigee pair are printed. The NASA STS-135 ascent replay continues planned altitude and speed points after ET SEP, but it does not print OMS burn times.",
}

GCAT = json.load(open(os.path.join(HERE, "orbit", "gcat_orbits.json")))
GCAT_TAGS = {
 "sts-1":"1981-034","sts-2":"1981-111","sts-29":"1989-021","sts-30":"1989-033","sts-31":"1990-037","sts-32":"1990-002",
 "sts-34":"1989-084","sts-35":"1990-106","sts-37":"1991-027","sts-39":"1991-031","sts-40":"1991-040","sts-41":"1990-090",
 "sts-42":"1992-002","sts-43":"1991-054","sts-44":"1991-080","sts-45":"1992-015","sts-46":"1992-049","sts-47":"1992-061",
 "sts-48":"1991-063","sts-49":"1992-026","sts-52":"1992-070","sts-53":"1992-086","sts-121":"2006-028","sts-119":"2009-012","sts-135":"2011-031",
}

def kepler_E(M, e):
    E = M
    for _ in range(80):
        E = E - (E - e * math.sin(E) - M) / (1 - e * math.cos(E))
    return E

def orbit_ab(apo_nmi, peri_nmi):
    ra = RE + apo_nmi * NM
    rp = RE + peri_nmi * NM
    a = 0.5 * (ra + rp)
    e = 0.0 if a == 0 else (ra - rp) / (ra + rp)
    return a, e

def nu_at_radius(a, e, r, ascending):
    if e < 1e-8:
        return 0.0
    c = ((a * (1 - e * e)) / r - 1) / e
    c = max(-1.0, min(1.0, c))
    nu = math.acos(c)
    return nu if ascending else -nu

def propagate(a, e, nu, dt):
    if e < 1e-9:
        n = math.sqrt(MU / a ** 3)
        return a, nu + n * dt
    E = 2 * math.atan(math.sqrt((1 - e) / (1 + e)) * math.tan(nu / 2.0))
    M = E - e * math.sin(E) + math.sqrt(MU / a ** 3) * dt
    E2 = kepler_E(M, e)
    nu2 = 2 * math.atan2(math.sqrt(1 + e) * math.sin(E2 / 2.0), math.sqrt(1 - e) * math.cos(E2 / 2.0))
    r = a * (1 - e * math.cos(E2))
    return r, nu2

def inertial_rv(a, e, nu):
    p = a * (1 - e * e)
    vr = math.sqrt(MU / p) * e * math.sin(nu)
    vt = math.sqrt(MU / p) * (1 + e * math.cos(nu))
    return vr, vt

def earth_relative(vr, vt, r, lat_deg, inc_deg):
    lat = math.radians(lat_deg)
    inc = math.radians(inc_deg)
    c = math.cos(lat)
    sin_ai = math.cos(inc) / c if abs(c) > 1e-6 else 1.0
    sin_ai = max(-1.0, min(1.0, sin_ai))
    ai = math.asin(sin_ai)
    ve = OMEGA * r * math.cos(lat)
    vte = vt * math.sin(ai) - ve
    vtn = vt * math.cos(ai)
    vh = math.hypot(vte, vtn)
    spd = math.hypot(vh, vr)
    gam = math.degrees(math.atan2(vr, vh)) if spd > 1e-9 else 0.0
    return spd * 3600.0, gam, vh

def great_circle_step(lat0_deg, lon0_deg, az_deg, dist_km):
    lat1 = math.radians(lat0_deg)
    lon1 = math.radians(lon0_deg)
    brng = math.radians(az_deg)
    ang = dist_km / R_TRACK
    sin_lat2 = math.sin(lat1) * math.cos(ang) + math.cos(lat1) * math.sin(ang) * math.cos(brng)
    lat2 = math.asin(max(-1.0, min(1.0, sin_lat2)))
    y = math.sin(brng) * math.sin(ang) * math.cos(lat1)
    x = math.cos(ang) - math.sin(lat1) * math.sin(lat2)
    lon2 = lon1 + math.atan2(y, x)
    lon = (math.degrees(lon2) + 180) % 360 - 180
    return math.degrees(lat2), lon

def clamp_r(r, a, e):
    rp = a * (1 - e)
    ra = a * (1 + e)
    return min(max(r, rp), ra)

class Coast:
    def __init__(self, apo, peri, r):
        self.a, self.e = orbit_ab(apo, peri)
        r = clamp_r(r, self.a, self.e)
        self.nu = nu_at_radius(self.a, self.e, r, True)

    def at(self, dt):
        return propagate(self.a, self.e, self.nu, dt)

def build_segment(d, spec):
    v = d["vehicles"]["stage2"]
    t0 = float(v["t"][-1])
    r0 = RE + float(v["alt_km"][-1])
    inc = float(d["meta"].get("planned_inclination_deg") or 28.5)
    az = float(d["meta"].get("azimuth_deg") or 90)
    site = d["meta"]["site"]
    current = Coast(spec["meco_orbit"][0], spec["meco_orbit"][1], r0)
    current_ref = t0
    cursor = t0
    pieces = []
    windows = []

    def state_on(coast, t, t_ref):
        r, nu = coast.at(t - t_ref)
        vr, vt = inertial_rv(coast.a, coast.e, nu)
        return r, vr, vt

    for b in spec["burns"]:
        ign = float(b["ign"])
        duration_printed = b["cut"] is not None
        cut = float(b["cut"]) if duration_printed else ign + VISUAL_BURN_S
        r_ign, vr_ign, vt_ign = state_on(current, ign, current_ref)
        if b.get("cut_alt_km") is not None:
            r_cut = RE + float(b["cut_alt_km"])
        else:
            r_cut, _, _ = state_on(current, cut, current_ref)
        after = Coast(b["after"][0], b["after"][1], r_cut)
        r_cut_on, nu_cut = after.at(0)
        vr_cut, vt_cut = inertial_rv(after.a, after.e, nu_cut)
        w = {
            "name": b["name"], "ign": ign, "cut": cut, "duration_printed": duration_printed,
            "r_ign": r_ign, "vr_ign": vr_ign, "vt_ign": vt_ign,
            "r_cut": r_cut_on, "vr_cut": vr_cut, "vt_cut": vt_cut,
        }
        windows.append(w)
        pieces.append(("coast", current, current_ref, cursor, ign))
        pieces.append(("burn", w, ign, cut))
        current = after
        current_ref = cut
        cursor = cut

    end = cursor + TAIL_S
    pieces.append(("coast", current, current_ref, cursor, end))

    times = set()
    t = math.floor(t0) + 1.0
    while t <= end + 1e-9:
        if t > t0 + 1e-6:
            times.add(round(t, 3))
        t += 1.0
    for w in windows:
        times.add(round(w["ign"], 3))
        times.add(round(w["cut"], 3))
    times.add(round(end, 3))
    times = sorted(x for x in times if x > t0 + 1e-6 and x <= end + 1e-6)

    def eval_t(tt):
        for p in pieces:
            if p[0] == "coast":
                _, c, ref, a, b = p
                if a - 1e-6 <= tt <= b + 1e-6:
                    r, nu = c.at(tt - ref)
                    vr, vt = inertial_rv(c.a, c.e, nu)
                    return r, vr, vt
            else:
                _, w, a, b = p
                if a - 1e-6 <= tt <= b + 1e-6:
                    f = 0.0 if b <= a else (tt - a) / (b - a)
                    r = w["r_ign"] + (w["r_cut"] - w["r_ign"]) * f
                    vr = w["vr_ign"] + (w["vr_cut"] - w["vr_ign"]) * f
                    vt = w["vt_ign"] + (w["vt_cut"] - w["vt_ign"]) * f
                    return r, vr, vt
        raise RuntimeError("time outside segment")

    lat = float(v["lat"][-1])
    lon = float(v["lon"][-1])
    dr = float(v["downrange_km"][-1])
    prev_t = t0
    samples = []
    for tt in times:
        r, vr, vt = eval_t(tt)
        alt = r - RE
        spd, gam, vh = earth_relative(vr, vt, r, lat, inc)
        dt = tt - prev_t
        dr = dr + (vh * dt) * (R_TRACK / (R_TRACK + max(0.0, alt)))
        lat, lon = great_circle_step(site["lat"], site["lon"], az, dr)
        samples.append([tt, spd, alt, gam, dr, lat, lon])
        prev_t = tt

    ts_all = [t0] + [s[0] for s in samples]
    sp_all = [float(v["speed_kmh"][-1])] + [s[1] for s in samples]
    out = {k: [] for k in v if isinstance(v[k], list)}
    for i, s in enumerate(samples):
        j = i + 1
        if j == len(ts_all) - 1:
            dv = (sp_all[j] - sp_all[j - 1]) / 3.6 / max(1e-6, ts_all[j] - ts_all[j - 1])
        else:
            dv = (sp_all[j + 1] - sp_all[j - 1]) / 3.6 / max(1e-6, ts_all[j + 1] - ts_all[j - 1])
        tt, spd, alt, gam, ddr, la, lo = s
        published = any(abs(tt - w["ign"]) < 1e-6 or (w["duration_printed"] and abs(tt - w["cut"]) < 1e-6) for w in windows)
        status = "planned" if published else "planned_coast"
        row = {
            "t": int(round(tt)) if abs(tt - round(tt)) < 1e-6 else round(tt, 3),
            "speed_kmh": round(spd, 1),
            "alt_km": round(max(0.0, alt), 3),
            "alt_status": status,
            "speed_status": status,
            "accel_g": round(dv / G0, 3),
            "proper_g": None,
            "g_overlay": None,
            "gamma_deg": round(gam, 2),
            "q_kpa": 0.0,
            "downrange_km": round(ddr, 2),
            "lat": round(la, 5),
            "lon": round(lo, 5),
            "g_status": "derived",
            "track_status": "derived",
        }
        for k in out:
            out[k].append(row.get(k))
    return out, windows, end


def canon_et_note(d):
    """Make the ET SEP note independent of whether the orbit extension was applied before or after it."""
    m = d["meta"]
    et = m.get("et_sep")
    orb = m.get("orbit_insert")
    if not et or not orb or orb.get("held") or orb.get("end_t") is None:
        return
    note = et.get("note") or ""
    note2 = re.sub(
        r"The viewer timeline continues to [^;]+; after the last telemetry sample the orbiter and tank hold the last state\.",
        "The replay then continues on the planned post-MECO segment to %s s." % orb["end_t"],
        note,
    )
    note2 = re.sub(
        r"The replay then continues on the planned post-MECO segment to [^ ]+ s\.",
        "The replay then continues on the planned post-MECO segment to %s s." % orb["end_t"],
        note2,
    )
    if note2 != note:
        et["note"] = note2
        m["assumptions"] = [note2 if a == note else a for a in m.get("assumptions", [])]
        for e in d.get("events", []):
            if e.get("key") == "et_sep" and e.get("method") == note:
                e["method"] = note2
    aa = m.get("assumptions", [])
    et_notes = [a for a in aa if str(a).startswith("ET SEP: ")]
    orb_notes = [a for a in aa if str(a).startswith(NOTE_PREFIX)]
    rest = [a for a in aa if a not in et_notes and a not in orb_notes]
    m["assumptions"] = rest + et_notes + orb_notes
    srcs = m.get("sources") or []
    oms = [x for x in srcs if str(x.get("label","")).startswith("Planned OMS burns")]
    nom = [x for x in srcs if str(x.get("label","")).startswith("Nominal ET separation")]
    other = [x for x in srcs if x not in oms and x not in nom]
    m["sources"] = other + nom + oms

def restore_data(d):
    m = d["meta"]
    info = m.get("orbit_insert")
    if not info:
        return
    v = d["vehicles"]["stage2"]
    n = info.get("base_n")
    if isinstance(n, int):
        for k, arr in list(v.items()):
            if isinstance(arr, list) and len(arr) > n:
                v[k] = arr[:n]
    if "base_planned_note" in info:
        m["planned_note"] = info["base_planned_note"]
    notes = set(info.get("added_assumptions") or [])
    m["assumptions"] = [a for a in m.get("assumptions", []) if a not in notes and not str(a).startswith(NOTE_PREFIX)]
    added_src = info.get("added_source")
    if added_src:
        m["sources"] = [s for s in m.get("sources", []) if s != added_src]
    keys = set(info.get("added_events") or [])
    d["events"] = [e for e in d.get("events", []) if e.get("key") not in keys]
    et = m.get("et_sep")
    if et and isinstance(n, int):
        base_end = v["t"][n - 1]
        et["timeline_end_t"] = int(__import__("math").ceil(max(base_end, et["t"]))) + 12
        et["telemetry_end_t"] = base_end
    m.pop("orbit_insert", None)

def gcat_note(slug, planned):
    g = GCAT.get(slug) or {}
    if not g or not g.get("Perigee"):
        return "GCAT orbit not found."
    pk = float(g["Perigee"]); ak = float(g["Apogee"])
    pn = pk / NM; an = ak / NM
    tag = GCAT_TAGS.get(slug, "")
    if planned:
        return ("GCAT %sA catalog orbit on %s: %s x %s km (%0.1f x %0.1f n. mi.), inclination %s deg. "
                "Planned insertion orbit %s x %s n. mi. Catalog minus planned: apogee %+0.1f n. mi., perigee %+0.1f n. mi. "
                "The catalog orbit is the orbit on the catalog date, which can be after later burns, so it is not always the insertion orbit."
                % (tag, g.get("ODate"), g["Apogee"], g["Perigee"], an, pn, g.get("Inc"),
                   planned[0], planned[1], an - planned[0], pn - planned[1]))
    return ("GCAT %sA catalog orbit on %s: %s x %s km (%0.1f x %0.1f n. mi.), inclination %s deg."
            % (tag, g.get("ODate"), g["Apogee"], g["Perigee"], an, pn, g.get("Inc")))

def apply_flight(d, slug):
    restore_data(d)
    m = d["meta"]
    v = d["vehicles"]["stage2"]
    base_n = len(v["t"])
    base_note = m.get("planned_note", "")
    et = m.get("et_sep")
    base_timeline = et.get("timeline_end_t") if et else None

    if slug in HELD:
        note = NOTE_PREFIX + "Held at the current end, 12 s after ET SEP. " + HELD[slug] + " " + gcat_note(slug, None)
        m.setdefault("assumptions", []).append(note)
        info = {
            "held": True, "base_n": base_n, "base_planned_note": base_note,
            "added_assumptions": [note], "added_events": [], "reason": HELD[slug],
            "base_end_t": v["t"][-1],
        }
        m["orbit_insert"] = info
        aa = m.get("assumptions", [])
        et_notes = [a for a in aa if str(a).startswith("ET SEP: ")]
        orb_notes = [a for a in aa if str(a).startswith(NOTE_PREFIX)]
        rest = [a for a in aa if a not in et_notes and a not in orb_notes]
        m["assumptions"] = rest + et_notes + orb_notes
        return

    spec = FLIGHTS[slug]
    out, windows, end = build_segment(d, spec)
    for k in out:
        v[k] = v[k] + out[k]

    planned = spec["burns"][-1]["after"]
    burn_bits = []
    for b, w in zip(spec["burns"], windows):
        if w["duration_printed"]:
            burn_bits.append("%s ignition MET %s (%s s), cutoff MET %s (%s s), delta-v %s, orbit after cutoff %s x %s n. mi."
                             % (b["name"], met(w["ign"]), w["ign"], met(w["cut"]), w["cut"], b.get("dv") or "not printed", b["after"][0], b["after"][1]))
        else:
            burn_bits.append("%s burn time MET %s (%s s); duration, cutoff and delta-v are not printed. The orbit change is interpolated over an %s s visual interval after the printed burn time, and that interval is not a published burn duration. Orbit after the burn %s x %s n. mi."
                             % (b["name"], met(w["ign"]), w["ign"], int(VISUAL_BURN_S), b["after"][0], b["after"][1]))
    note = (NOTE_PREFIX + "Extended through orbit insertion using planned data from %s: %s. "
            "Printed MECO orbit %s x %s n. mi. %s "
            "The coast starts at the last published position and follows the printed MECO orbit, because the last sample's derived flight-path angle does not reproduce that printed orbit. "
            "Between published events the coast is a two-body Kepler arc. Burns with printed ignition and cutoff are interpolated between those states. "
            "Speeds shown after the last published sample are planned Earth-relative speeds computed from the planned orbit. "
            "The replay ends at MET %s (%s s), %s s after the final OMS cutoff, with an ORBIT event at the end of the replay. %s"
            % (spec["cite"], spec["printed"], spec["meco_orbit"][0], spec["meco_orbit"][1],
               " ".join(burn_bits), met(end), round(end, 3), int(TAIL_S), gcat_note(slug, planned)))
    if LINE.strip() not in str(base_note):
        m["planned_note"] = str(base_note).rstrip() + LINE
    m.setdefault("assumptions", []).append(note)
    src = {"label": "Planned OMS burns and insertion orbit: " + spec["cite"], "url": m.get("source_url") or ""}
    sources = m.setdefault("sources", [])
    if src not in sources:
        sources.append(src)
    added_events = []
    for w in windows:
        key = "oms1" if w["name"] == "OMS-1" else "oms2"
        d["events"].append({"key": key, "label": w["name"], "t": w["ign"], "value": None, "vehicle": "stage2", "method": note})
        added_events.append(key)
        if w["duration_printed"]:
            ckey = key + "_cutoff"
            d["events"].append({"key": ckey, "label": w["name"] + " cutoff", "t": w["cut"], "value": None, "vehicle": "stage2", "method": note})
            added_events.append(ckey)
    d["events"].append({"key": "orbit", "label": "ORBIT", "t": end, "value": None, "vehicle": "stage2", "method": note})
    added_events.append("orbit")
    d["events"].sort(key=lambda e: e["t"])
    if et:
        et["timeline_end_t"] = end
    info = {
        "held": False, "base_n": base_n, "base_planned_note": base_note,
        "added_assumptions": [note], "added_source": src, "added_events": added_events,
        "base_end_t": v["t"][base_n - 1],
        "end_t": end,
        "burns": [{"name": w["name"], "ign": w["ign"], "cut": w["cut"], "duration_printed": w["duration_printed"]} for w in windows],
        "planned_orbit_nmi": list(planned),
        "source": spec["cite"],
    }
    m["orbit_insert"] = info
    canon_et_note(d)

P = []

def add(file, name, anchor, replacement=None, before="", after=""):
    P.append({"file": file, "name": name, "anchor": anchor, "replacement": replacement, "before": before, "after": after})

add("app.js", "event-label",
    "      if (ev.key === 'apogee' && ev.vid) {",
    before="""      if (ev.key === 'oms1') { ev.short = 'OMS-1'; ev.title = 'OMS-1'; }
      if (ev.key === 'oms2') { ev.short = 'OMS-2'; ev.title = 'OMS-2'; }
      if (ev.key === 'oms1_cutoff') { ev.short = 'OMS-1 CO'; ev.title = 'OMS-1 cutoff'; }
      if (ev.key === 'oms2_cutoff') { ev.short = 'OMS-2 CO'; ev.title = 'OMS-2 cutoff'; }
      if (ev.key === 'orbit') { ev.short = 'ORBIT'; ev.title = 'ORBIT'; }""")

add("hud.js", "coast-flag",
    "      const spSt = sp != null ? v.status('speed_status', tRead) : null;",
    before="""      const shOrbit = F.meta && F.meta.orbit_insert && !F.meta.orbit_insert.held ? F.meta.orbit_insert : null;
      const coastNow = !!(shOrbit && t > shOrbit.base_end_t);""")

add("hud.js", "speed-tag",
    "        if (p.sp.tagEl) p.sp.tagEl.textContent = spFilled ? 'FILLED' : '';",
    replacement="""        if (p.sp.tagEl) p.sp.tagEl.textContent = spFilled ? 'FILLED' : '';
        if (coastNow && p.sp.tagEl) { p.sp.tagEl.textContent = 'PLANNED, COMPUTED COAST'; p.sp.el.classList.add('filled'); p.sp.tagEl.style.opacity = '1'; }
        else if (!coastNow && p.sp.tagEl && p.sp.tagEl.textContent === 'PLANNED, COMPUTED COAST') { p.sp.tagEl.textContent = ''; p.sp.el.classList.remove('filled'); }""")

add("hud.js", "alt-tag",
    "        if (p.al.tagEl) p.al.tagEl.textContent = model ? 'MODEL' : (alFilled ? 'FILLED' : '');",
    replacement="""        if (p.al.tagEl) p.al.tagEl.textContent = model ? 'MODEL' : (alFilled ? 'FILLED' : '');
        if (coastNow && p.al.tagEl) { p.al.tagEl.textContent = 'PLANNED, COMPUTED COAST'; p.al.el.classList.add('filled'); p.al.tagEl.style.opacity = '1'; }""")


add("hud.js", "coast-tags",
    "      const atRest = shown && tRead <= 0 && (sp == null || sp <= 1) && spSt !== 'filled';",
    before="""      if (coastNow && v === F.upper) {
        if (p.sp.tagEl) { p.sp.tagEl.textContent = 'PLANNED, COMPUTED COAST'; p.sp.el.classList.add('filled'); p.sp.tagEl.style.opacity = '1'; }
        if (p.al.tagEl) { p.al.tagEl.textContent = 'PLANNED, COMPUTED COAST'; p.al.el.classList.add('filled'); p.al.tagEl.style.opacity = '1'; }
      } else {
        if (p.sp.tagEl && p.sp.tagEl.textContent === 'PLANNED, COMPUTED COAST') { p.sp.tagEl.textContent = p.sp.filled ? 'FILLED' : ''; p.sp.tagEl.style.opacity = ''; p.sp.el.classList.toggle('filled', !!p.sp.filled); }
        if (p.al.tagEl && p.al.tagEl.textContent === 'PLANNED, COMPUTED COAST') { p.al.tagEl.textContent = p.al.model ? 'MODEL' : (p.al.filled ? 'FILLED' : ''); p.al.tagEl.style.opacity = ''; p.al.el.classList.toggle('filled', !!p.al.filled); }
      }""")

add("hud.js", "caption",
    "    // T-03: Blank the caption when the selected vehicle has no telemetry at time t.",
    after="""    const shOrb = F.meta && F.meta.orbit_insert && !F.meta.orbit_insert.held ? F.meta.orbit_insert : null;
    if (shOrb && t > shOrb.base_end_t) {
      const burns = shOrb.burns || [];
      const burning = burns.find((b) => t >= b.ign && t <= b.cut);
      const lastCut = burns.length ? burns[burns.length - 1].cut : 1e12;
      capNow = burning ? (burning.name + ' | PLANNED') : (t >= lastCut ? 'ORBIT | PLANNED' : 'PLANNED, COMPUTED COAST');
    }""")

BLOCK = re.compile(r"(?m)^[ \t]*// SHUTTLE ORBIT BEGIN ([a-z0-9-]+) ([A-Za-z0-9+/=]*)\n.*?^[ \t]*// SHUTTLE ORBIT END \1\n", re.S)

def restore_viewer(text):
    def undo(m):
        return base64.b64decode(m.group(2)).decode("utf-8")
    out = BLOCK.sub(undo, text)
    if "// SHUTTLE ORBIT BEGIN" in out or "// SHUTTLE ORBIT END" in out:
        die("malformed orbit patch markers")
    return out

def patch_viewer(text, patches):
    text = restore_viewer(text)
    for p in patches:
        a = p["anchor"]
        if text.count(a) != 1:
            die("%s: anchor %s found %d times" % (p["file"], p["name"], text.count(a)))
        i = text.index(a)
        start = text.rfind("\n", 0, i) + 1
        end = text.find("\n", i + len(a))
        if end < 0:
            die("anchor without newline")
        end += 1
        orig = text[start:end]
        middle = orig if p["replacement"] is None else orig.replace(a, p["replacement"], 1)
        before = p["before"] + "\n" if p["before"] else ""
        after = p["after"] + "\n" if p["after"] else ""
        saved = base64.b64encode(orig.encode("utf-8")).decode("ascii")
        block = "// SHUTTLE ORBIT BEGIN %s %s\n%s// SHUTTLE ORBIT END %s\n" % (p["name"], saved, before + middle + after, p["name"])
        text = text[:start] + block + text[end:]
    return text

OMS_HOOK = """    if (F && F.family === 'shuttle' && rig.upper && rig.upper.shuttle && F.meta && F.meta.orbit_insert && !F.meta.orbit_insert.held) {
      const etOrb = rig.upper.orbiter || rig.upper.group.getObjectByName('shuttleOrbiter');
      if (etOrb) {
        let oms = rig.upper._omsPlume;
        if (!oms) {
          const U = 0.0020 / 70;
          const group = new THREE.Group();
          group.name = 'shuttleOmsPlumes';
          const canvas = document.createElement('canvas');
          canvas.width = 64; canvas.height = 128;
          const cx = canvas.getContext('2d');
          const grad = cx.createLinearGradient(0, 0, 0, 128);
          grad.addColorStop(0, 'rgba(255,244,214,0.95)');
          grad.addColorStop(0.4, 'rgba(255,186,90,0.8)');
          grad.addColorStop(1, 'rgba(255,120,40,0)');
          cx.fillStyle = grad;
          cx.beginPath();
          cx.moveTo(24, 0); cx.lineTo(40, 0); cx.lineTo(54, 128); cx.lineTo(10, 128); cx.closePath();
          cx.fill();
          const tex = new THREE.CanvasTexture(canvas);
          let hullY = 0;
          const hull = etOrb.getObjectByName('shuttleOrbiterHull');
          if (hull) { hull.geometry.computeBoundingBox(); hullY = hull.geometry.boundingBox.min.y; }
          const fH = 3.1 * U;
          for (const side of [-1, 1]) {
            const mat = new THREE.SpriteMaterial({ map: tex, color: 0xffffff, transparent: true, opacity: 0.95, depthWrite: false });
            const sp = new THREE.Sprite(mat);
            sp.center.set(0.5, 1.0);
            sp.position.set(side * 2.35 * U, hullY + 0.4 * U, -fH * 0.72);
            sp.scale.set(2.2 * U, 9.0 * U, 1);
            sp.renderOrder = 21;
            group.add(sp);
          }
          group.visible = false;
          etOrb.add(group);
          oms = rig.upper._omsPlume = { group: group };
        }
        const burns = F.meta.orbit_insert.burns || [];
        oms.group.visible = burns.some((b) => t >= b.ign && t <= b.cut);
      }
      const mecoT = F.shuttleEt ? F.shuttleEt.meco_t : null;
      if (mecoT != null && t >= mecoT && rig.upper.plume) rig.upper.plume.update(0, 0, wall);
    }
"""

def patch_globe(text):
    text = restore_viewer(text)
    anchor = "    // SHUTTLE MODEL HOOK END"
    if text.count(anchor) != 1:
        die("globe anchor missing")
    i = text.index(anchor)
    start = text.rfind("\n", 0, i) + 1
    end = text.find("\n", i) + 1
    orig = text[start:end]
    saved = base64.b64encode(orig.encode()).decode()
    block = "// SHUTTLE ORBIT BEGIN oms-plume %s\n%s%s// SHUTTLE ORBIT END oms-plume\n" % (saved, OMS_HOOK, orig)
    return text[:start] + block + text[end:]

def main():
    if len(sys.argv) != 3:
        die("usage: apply_shuttle_orbit.py <tree> <build-tag>")
    tree = os.path.abspath(sys.argv[1])
    tag = sys.argv[2][2:] if sys.argv[2].startswith("v=") else sys.argv[2]
    if not re.fullmatch(r"2026\d{4}[a-z]", tag):
        die("bad build tag " + tag)
    changes = {}
    for fn in ("app.js", "hud.js"):
        path = os.path.join(tree, fn)
        changes[path] = patch_viewer(read(path), [p for p in P if p["file"] == fn])
    gpath = os.path.join(tree, "globe.js")
    changes[gpath] = patch_globe(read(gpath))

    slugs = sorted(set(FLIGHTS) | set(HELD), key=lambda s: int(s.split("-")[1]))
    for slug in slugs:
        path = os.path.join(tree, "data", slug + ".json")
        raw = read(path)
        d = json.loads(raw)
        apply_flight(d, slug)
        s = json.dumps(d, separators=(",", ":"), ensure_ascii=False) + ("\n" if raw.endswith("\n") else "")
        if s != raw:
            changes[path] = s

    for root, dirs, files in os.walk(tree):
        for fn in files:
            if not fn.endswith((".html", ".js", ".css")):
                continue
            path = os.path.join(root, fn)
            rel = os.path.relpath(path, tree)
            if rel.startswith("flights" + os.sep) and rel.count(os.sep) >= 2:
                continue
            s = changes[path] if path in changes else read(path)
            n = re.sub(r"v=2026\d{4}[a-z]", "v=" + tag, s)
            if n != s:
                changes[path] = n
    count = 0
    for path, s in changes.items():
        if not os.path.exists(path) or read(path) != s:
            write(path, s)
            count += 1
    print("shuttle orbit insertion applied; build tag v=%s files %d" % (tag, count))

if __name__ == "__main__":
    main()
