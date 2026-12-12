"""Section "orbit_truth": overlay state at SECO against the published GCAT orbit.

Truth: data/orbit/gcat_launch_rows.tsv (GCAT launch catalog rows, tab separated,
header line starts with '#', '-' means unknown). CelesTrak was unreachable from
the build machine and Space-Track needs an account, so neither was used.

Method (physics as in crosscheck/orbit_check.py): the state at the cutoff is the
exact SECO event of stage2 (Falcon) or ship (Starship) plus samples with status
read only. Speed is the nearest read sample within READ_WINDOW_S, altitude and
flight path angle come from a line fit of read altitudes within GAMMA_WINDOW_S,
latitude from the approximate ground track at the speed sample. The overlay
speed is treated as Earth-relative: the inertial azimuth has
sin(Az) = cos(i) / cos(lat), co-rotation is removed, vis-viva gives perigee and
apogee above 6378.137 km. The reverse direction gives the Earth-relative speed
the published orbit implies at the cutoff radius.

Fail closed: any missing or uncertain input gives "not assessed: <reason>" and
no derived number. telemetry.json is never written.
"""
import math
from pathlib import Path

import numpy as np

SECTION_NAME = "orbit_truth"
TRUTH_REL = "data/orbit/gcat_launch_rows.tsv"
RUN_TAG = {
    "ss13": "2026-U04", "ss14": "2026-225", "ss15": "2026-256",
    "f9b": "2026-246", "u432": "2026-251", "f9a": "2026-255",
    "nrol": "2026-262", "ng25": "2026-271", "old23": "2023-131",
}
MU = 398600.4418            # km^3 / s^2
OMEGA = 7.2921159e-5        # rad / s
RE_EQ = 6378.137            # km, GCAT height reference
RE_POLAR = 6356.752         # km
APOGEE_TOL_KM = 25.0
READ_WINDOW_S = 2.0
GAMMA_WINDOW_S = 5.0
GAMMA_MIN_SAMPLES = 3
SENS_SPEED_KMH = 10.0
SENS_ALT_KM = 1.0
SENS_GAMMA_DEG = 0.1
ROUND_DIGITS = 3
STATUS_READ = "read"
SECO_KEY = "seco"
SECO_VEHICLES = ("stage2", "ship")
ASSESSED = "assessed"
NOT_ASSESSED = "not assessed: "
WITHHELD = "withheld: "
VERDICT_OK = "consistent"
VERDICT_BAD = "inconsistent"
FLAG_TRANSATMOSPHERIC = "transatmospheric insertion"
FLAG_UNCERTAIN = "published orbit flagged uncertain in GCAT (Apoflag ?)"
NOTE_LATER_BURN = ("the published orbit may include a later second stage burn "
                   "(Falcon Starlink): compare apogee primarily")
NOTE_NO_CLAIM = ("no pass or fail claim beyond the numbers; verdict is only "
                 "|apogee difference| <= APOGEE_TOL_KM")
TRUTH_SOURCE = (TRUTH_REL + " (GCAT launch catalog, planet4589.org/space/gcat); "
                "CelesTrak unreachable from the build machine, not used; "
                "Space-Track needs an account, not used")
STATE_SOURCE = ("telemetry.json: exact SECO event and samples with status read only "
                "(speed: nearest read sample within 2 s; altitude and gamma: line fit "
                "of read altitudes within 5 s; lat: approximate ground track)")
DERIVED_SOURCE = ("derived: overlay speed as Earth-relative, co-rotation removed, "
                  "vis-viva, heights above 6378.137 km")
ITEMS = ("published", "state", "derived", "difference", "implied_speed", "sensitivity")
REQUIRED_COLUMNS = ("Launch_Tag", "Launch_Date", "Mission", "Perigee", "Apogee", "Inc")


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _r(x):
    return round(float(x), ROUND_DIGITS)


def _f(cell):
    """GCAT numeric cell to float, None when unknown ('-', empty, not a number)."""
    cell = (cell or "").strip()
    if cell in ("", "-"):
        return None
    try:
        v = float(cell)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def r_local(phi_deg):
    p = math.radians(phi_deg)
    a, b = RE_EQ, RE_POLAR
    num = (a * a * math.cos(p)) ** 2 + (b * b * math.sin(p)) ** 2
    den = (a * math.cos(p)) ** 2 + (b * math.sin(p)) ** 2
    return math.sqrt(num / den)


def _azimuth_sin(lat_deg, inc_deg):
    c = math.cos(math.radians(lat_deg))
    if c <= 0.0:
        return None
    sa = math.cos(math.radians(inc_deg)) / c
    return sa if abs(sa) <= 1.0 else None


def elements(r, v, gamma):
    """(perigee_km, apogee_km) above RE_EQ, or None when the orbit is not bound."""
    inv_a = 2.0 / r - v * v / MU
    if not math.isfinite(inv_a) or inv_a <= 0.0:
        return None
    a = 1.0 / inv_a
    h = r * v * math.cos(gamma)
    e = math.sqrt(max(0.0, 1.0 - h * h / (MU * a)))
    return a * (1.0 - e) - RE_EQ, a * (1.0 + e) - RE_EQ


def derive(speed_kmh, alt_km, gamma_deg, lat_deg, inc_deg):
    """Perigee and apogee from an Earth-relative overlay state, or None."""
    sa = _azimuth_sin(lat_deg, inc_deg)
    if sa is None or speed_kmh <= 0.0:
        return None
    r = r_local(lat_deg) + alt_km
    v_e = speed_kmh / 3600.0
    gam = math.radians(gamma_deg)
    u = OMEGA * r * math.cos(math.radians(lat_deg))
    vh = v_e * math.cos(gam)
    disc = (u * sa) ** 2 - u * u + vh * vh
    if disc < 0.0:
        return None
    vi_h = u * sa + math.sqrt(disc)
    vr = v_e * math.sin(gam)
    return elements(r, math.hypot(vi_h, vr), math.atan2(vr, vi_h))


def implied_speed_kmh(perigee_km, apogee_km, alt_km, lat_deg, inc_deg):
    """Earth-relative speed of the published orbit at the cutoff radius, or None."""
    sa = _azimuth_sin(lat_deg, inc_deg)
    if sa is None:
        return None
    r = r_local(lat_deg) + alt_km
    rp, ra = RE_EQ + perigee_km, RE_EQ + apogee_km
    if rp <= 0.0 or ra < rp or not (rp <= r <= ra):
        return None
    a = 0.5 * (rp + ra)
    vi = math.sqrt(MU * (2.0 / r - 1.0 / a))
    vh = min(math.sqrt(MU * 2.0 * rp * ra / (rp + ra)) / r, vi)
    u = OMEGA * r * math.cos(math.radians(lat_deg))
    vhe2 = vh * vh - 2.0 * u * vh * sa + u * u
    vr2 = max(0.0, vi * vi - vh * vh)
    return math.sqrt(max(0.0, vhe2) + vr2) * 3600.0


def verdict(apogee_diff_km):
    return VERDICT_OK if abs(apogee_diff_km) <= APOGEE_TOL_KM else VERDICT_BAD


def load_truth(root):
    """Return (rows by tag, error string). Rows are dicts of stripped cells."""
    path = Path(root) / TRUTH_REL
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, ValueError) as exc:
        return {}, TRUTH_REL + " unreadable (" + type(exc).__name__ + ")"
    header = None
    rows = {}
    for line in lines:
        if not line.strip():
            continue
        if line.startswith("#"):
            if header is None:
                header = [c.strip() for c in line[1:].split("\t")]
            continue
        if header is None:
            return {}, TRUTH_REL + " has no header line"
        cells = [c.strip() for c in line.split("\t")]
        idx = {c: header.index(c) for c in REQUIRED_COLUMNS if c in header}
        if len(idx) != len(REQUIRED_COLUMNS):
            return {}, TRUTH_REL + " lacks a required column"
        if len(cells) <= max(idx.values()):
            return {}, TRUTH_REL + " has a malformed row"
        row = {c: cells[i] for c, i in idx.items()}
        row["Apoflag"] = ""
        if "Apoflag" in header and header.index("Apoflag") < len(cells):
            row["Apoflag"] = cells[header.index("Apoflag")]
        rows.setdefault(row["Launch_Tag"], []).append(row)
    if header is None:
        return {}, TRUTH_REL + " has no header line"
    return rows, ""


def _read(v, key, skey):
    t, x, s = v.get("t"), v.get(key), v.get(skey)
    if not all(isinstance(a, list) for a in (t, x, s)) or not (len(t) == len(x) == len(s)):
        return None
    return [(float(a), float(b), i) for i, (a, b, c) in enumerate(zip(t, x, s))
            if c == STATUS_READ and _num(a) and _num(b)]


def _seco(doc):
    """Return (vehicle, t, reason). t is None unless the SECO event is exact."""
    events = doc.get("events") if isinstance(doc.get("events"), list) else []
    withheld = doc.get("events_withheld") if isinstance(doc.get("events_withheld"), list) else []
    for veh in SECO_VEHICLES:
        hits = [e for e in events if isinstance(e, dict)
                and e.get("key") == SECO_KEY and e.get("vehicle") == veh]
        wh = [w for w in withheld if isinstance(w, dict)
              and w.get("key") == SECO_KEY and w.get("vehicle") == veh]
        if not hits and not wh:
            continue
        if len(hits) > 1:
            return veh, None, "more than one SECO event for " + veh
        if not hits:
            return veh, None, "SECO withheld (%s)" % (wh[0].get("reason") or "no reason recorded")
        e = hits[0]
        if e.get("bound") is not None:
            return veh, None, "SECO is a bound (%s), not an exact time" % (e.get("bound"),)
        if wh:
            return veh, None, "SECO listed both as an event and as withheld"
        if not _num(e.get("t")):
            return veh, None, "SECO time missing"
        return veh, float(e["t"]), ""
    return None, None, "no SECO event for stage2 or ship in telemetry.json"


def _blank():
    sens = {"per_10_kmh": None, "per_1_km_alt": None, "per_0p1_deg_gamma": None}
    return {
        "status": None, "source": TRUTH_SOURCE + "; " + STATE_SOURCE,
        "launch_tag": None, "vehicle": None, "verdict": None,
        "apogee_tol_km": _r(APOGEE_TOL_KM), "flags": [], "notes": [NOTE_NO_CLAIM],
        "published": {"status": None, "source": TRUTH_SOURCE, "perigee_km": None,
                      "apogee_km": None, "inc_deg": None, "mission": None,
                      "launch_date": None},
        "state": {"status": None, "source": STATE_SOURCE, "seco_t": None,
                  "speed_sample_t": None, "speed_kmh": None, "alt_km": None,
                  "gamma_deg": None, "lat_deg": None, "n_alt_samples": None},
        "derived": {"status": None, "source": DERIVED_SOURCE,
                    "perigee_km": None, "apogee_km": None},
        "difference": {"status": None, "source": "derived minus published (km)",
                       "perigee_km": None, "apogee_km": None},
        "implied_speed": {"status": None,
                          "source": ("vis-viva with a = Re + (hp + ha) / 2 on the published orbit "
                                     "at the cutoff radius, converted to Earth-relative; "
                                     "delta is overlay minus implied"),
                          "published_kmh": None, "overlay_kmh": None, "delta_kmh": None},
        "sensitivity": {"status": None,
                        "source": ("derived orbit recomputed with overlay speed +10 km/h, "
                                   "altitude +1 km, gamma +0.1 deg"),
                        "apogee_km": dict(sens), "perigee_km": dict(sens)},
    }


def _stop(out, reason):
    s = NOT_ASSESSED + reason
    out["status"] = s
    for k in ITEMS:
        if out[k]["status"] is None:
            out[k]["status"] = s
    return out


def section(doc, ctx):
    out = _blank()
    doc = doc if isinstance(doc, dict) else {}
    names = ctx.get("own_names") or [ctx.get("name")]
    tags = sorted({RUN_TAG[n] for n in names if isinstance(n, str) and n in RUN_TAG})
    if len(tags) != 1:
        return _stop(out, "run not mapped to a launch tag in RUN_TAG")
    tag = tags[0]
    out["launch_tag"] = tag
    rows, err = load_truth(ctx.get("root") or Path(__file__).resolve().parents[2])
    if err:
        return _stop(out, err)
    hits = rows.get(tag) or []
    if len(hits) != 1:
        return _stop(out, "launch tag %s found %d times in %s" % (tag, len(hits), TRUTH_REL))
    row = hits[0]
    hp, ha, inc = _f(row["Perigee"]), _f(row["Apogee"]), _f(row["Inc"])
    pub = out["published"]
    pub["mission"] = row["Mission"] or None
    pub["launch_date"] = " ".join(row["Launch_Date"].split()) or None
    pub["perigee_km"] = None if hp is None else _r(hp)
    pub["apogee_km"] = None if ha is None else _r(ha)
    pub["inc_deg"] = None if inc is None else _r(inc)
    if hp is None or ha is None:
        pub["status"] = WITHHELD + "published perigee or apogee unknown ('-')"
        return _stop(out, "published perigee or apogee unknown")
    if inc is None:
        pub["status"] = WITHHELD + "published inclination unknown ('-')"
        return _stop(out, "published inclination unknown")
    if ha < hp:
        pub["status"] = WITHHELD + "published apogee below perigee"
        return _stop(out, "published apogee below perigee")
    pub["status"] = ASSESSED
    if hp < 0.0:
        out["flags"].append(FLAG_TRANSATMOSPHERIC)
    if row["Apoflag"] == "?":
        out["flags"].append(FLAG_UNCERTAIN)

    veh, ts, reason = _seco(doc)
    out["vehicle"] = veh
    if ts is None:
        return _stop(out, reason)
    vehicles = doc.get("vehicles") if isinstance(doc.get("vehicles"), dict) else {}
    v = vehicles.get(veh)
    if not isinstance(v, dict):
        return _stop(out, "no samples for vehicle " + veh)
    speeds = _read(v, "speed_kmh", "speed_status")
    alts = _read(v, "alt_km", "alt_status")
    if speeds is None or alts is None:
        return _stop(out, "sample arrays missing or of unequal length")
    near_v = [p for p in speeds if abs(p[0] - ts) <= READ_WINDOW_S]
    if not near_v:
        return _stop(out, "no read speed sample within 2 s of SECO")
    if not [p for p in alts if abs(p[0] - ts) <= READ_WINDOW_S]:
        return _stop(out, "no read altitude sample within 2 s of SECO")
    st, speed, i = min(near_v, key=lambda p: (abs(p[0] - ts), -p[0]))
    if speed <= 0.0:
        return _stop(out, "read speed at SECO is not positive")
    lats = v.get("lat")
    lat = lats[i] if isinstance(lats, list) and i < len(lats) else None
    if not _num(lat):
        return _stop(out, "no latitude at the cutoff sample")
    lat = float(lat)
    fit = [p for p in alts if abs(p[0] - ts) <= GAMMA_WINDOW_S]
    if len({p[0] for p in fit}) < GAMMA_MIN_SAMPLES:
        return _stop(out, "fewer than %d read altitude samples within 5 s of SECO" % GAMMA_MIN_SAMPLES)
    coef = np.polyfit(np.asarray([p[0] - ts for p in fit], dtype=float),
                      np.asarray([p[1] for p in fit], dtype=float), 1)
    slope, alt = float(coef[0]), float(coef[1])
    ratio = slope / (speed / 3600.0)
    if not math.isfinite(ratio) or abs(ratio) > 1.0:
        return _stop(out, "altitude rate exceeds the overlay speed, no flight path angle")
    gamma = math.degrees(math.asin(ratio))
    out["state"].update({
        "status": ASSESSED, "seco_t": _r(ts), "speed_sample_t": _r(st),
        "speed_kmh": _r(speed), "alt_km": _r(alt), "gamma_deg": _r(gamma),
        "lat_deg": _r(lat), "n_alt_samples": len(fit),
    })

    base = derive(speed, alt, gamma, lat, inc)
    if base is None:
        return _stop(out, "no bound orbit from the overlay state (latitude above "
                          "inclination, or speed outside the elliptic range)")
    out["derived"].update({"status": ASSESSED, "perigee_km": _r(base[0]), "apogee_km": _r(base[1])})
    out["difference"].update({"status": ASSESSED, "perigee_km": _r(base[0] - hp),
                              "apogee_km": _r(base[1] - ha)})

    variants = {
        "per_10_kmh": derive(speed + SENS_SPEED_KMH, alt, gamma, lat, inc),
        "per_1_km_alt": derive(speed, alt + SENS_ALT_KM, gamma, lat, inc),
        "per_0p1_deg_gamma": derive(speed, alt, gamma + SENS_GAMMA_DEG, lat, inc),
    }
    sens = out["sensitivity"]
    if any(x is None for x in variants.values()):
        sens["status"] = WITHHELD + "a perturbed state has no bound orbit"
    else:
        sens["status"] = ASSESSED
        for k in sorted(variants):
            sens["perigee_km"][k] = _r(variants[k][0] - base[0])
            sens["apogee_km"][k] = _r(variants[k][1] - base[1])

    imp = implied_speed_kmh(hp, ha, alt, lat, inc)
    if imp is None:
        out["implied_speed"]["status"] = (WITHHELD + "cutoff radius outside the published "
                                          "perigee to apogee range")
    else:
        out["implied_speed"].update({"status": ASSESSED, "published_kmh": _r(imp),
                                     "overlay_kmh": _r(speed), "delta_kmh": _r(speed - imp)})

    out["verdict"] = verdict(base[1] - ha)
    out["status"] = ASSESSED
    if veh == "stage2":
        out["notes"].append(NOTE_LATER_BURN)
    return out
