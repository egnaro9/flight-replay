"""Section "orbit_truth": overlay state at SECO against the published GCAT orbit.

Truth: data/orbit/gcat_launch_rows.tsv (GCAT launch catalog rows, tab separated,
header line starts with '#', '-' means unknown). CelesTrak was unreachable from
the build machine and Space-Track needs an account, so neither was used.

Method (physics as in crosscheck/orbit_check.py): the state at the cutoff is the
exact SECO event of stage2 (Falcon) or ship (Starship) plus samples with status
read only. Speed is the median of the read samples from PLATEAU_START_S to
PLATEAU_END_S after the event (the post cutoff plateau; speed_event_kmh is the
sample at the event, reported only). Altitude and flight path angle come from a
line fit of read altitudes within GAMMA_WINDOW_S of the event, latitude from the
approximate ground track at the event sample. The overlay speed is treated as
Earth-relative: the inertial azimuth has sin(Az) = cos(i) / cos(lat), co-rotation
is removed, vis-viva gives perigee and apogee above 6378.137 km. The reverse
direction gives the Earth-relative speed the published orbit implies at the
cutoff radius.

Uncertainty: the overlay shows rounded values (altitude in whole km at 100 km
or more, in 0.1 km below, speed in whole km/h). Half a display step is the
possible rounding error of each value. The worst case slope error of the line
fit gives a flight path angle range. derive() is evaluated on a grid over the
gamma range, altitude +- half a step and the plateau speed range; the minimum
and maximum are the reported range. No linear step is used anywhere.

Verdict: from the joint search alone, no tolerance. "not contradicted" when one
state inside the display rounding box reaches both the published perigee and
apogee (+-0.5 km each); "not determinable" otherwise, or when the range is
withheld. A miss is never reported as a wrong published orbit.

Timing check (round 19, R18 N6): speed is taken on the plateau, 2 to 6 s after the
event, while altitude and angle are fitted at the event. timing_check repeats the
fit and the joint search with altitude and angle centred on the plateau middle, so
all three values belong to one time. Its miss is reported next to the main one; a
"not contradicted" verdict needs both timings to reach the published pair.

Fail closed: any missing or uncertain input gives "not assessed: <reason>" and
no derived number. telemetry.json is never written.
"""
import math
import statistics
from pathlib import Path

import numpy as np

from .. import numeric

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
READ_WINDOW_S = 2.0
GAMMA_WINDOW_S = 5.0
GAMMA_MIN_SAMPLES = 3
ALT_STEP_HI_KM = 1.0        # altitude display step at ALT_STEP_SWITCH_KM or more
ALT_STEP_LO_KM = 0.1        # altitude display step below ALT_STEP_SWITCH_KM
ALT_STEP_SWITCH_KM = 100.0
SPEED_STEP_KMH = 1.0
GAMMA_GRID_N = 21
PUBLISHED_ROUND_KM = 0.5    # GCAT lists whole km
# Post cutoff speed plateau, frozen before any flight was scored with it. The SECO event
# is an instant; the engine thrust tail-off takes about 2 s, so the plateau is the exact
# (read) speed samples from PLATEAU_START_S to PLATEAU_END_S after the event. The speed
# then falls slowly (gravity on a near horizontal path: about g * sin(gamma) per second,
# up to about 1 km/h per s at 2 deg), so PLATEAU_MAX_SPREAD_KMH = 6 allows 4 s of that.
PLATEAU_START_S = 2.0
PLATEAU_END_S = 6.0
PLATEAU_MIN_SAMPLES = 3
PLATEAU_MAX_SPREAD_KMH = 6.0
JOINT_GAMMA_N = 201          # joint search grid, then JOINT_REFINE_LEVELS finer passes
JOINT_ALT_N = 9
JOINT_SPEED_N = 9
JOINT_REFINE_LEVELS = 3
ROUND_DIGITS = 3
STATUS_READ = "read"
SECO_KEY = "seco"
SECO_VEHICLES = ("stage2", "ship")
ASSESSED = "assessed"
NOT_ASSESSED = "not assessed: "
WITHHELD = "withheld: "
VERDICT_OK = "not contradicted"
VERDICT_UNDET = "not determinable"
REASON_GAMMA_UNBOUNDED = "gamma range not bounded"
REASON_GRID_UNBOUND = "some states inside the display uncertainty have no bound orbit"
REASON_NO_PLATEAU = "no post cutoff speed plateau"
REASON_SLOPE = "slope uncertainty of the altitude fit not computable"
FLAG_TRANSATMOSPHERIC = "transatmospheric insertion"
FLAG_UNCERTAIN = "published orbit flagged uncertain in GCAT (Apoflag ?)"
NOTE_LATER_BURN = ("the published orbit may include a later second stage burn "
                   "(Falcon Starlink), in which case it does not describe the state at this "
                   "cutoff and a miss says nothing about the overlay")
TIMING_SOURCE = ("round 19 (R18 N6): altitude and flight path angle refitted on the read altitudes "
                 "within GAMMA_WINDOW_S of the plateau middle (event + 4 s), the time of the speed; "
                 "same display rounding box and joint search as joint")
NOTE_NO_CLAIM = ("no pass or fail claim beyond the numbers; the verdict only says "
                 "whether the published perigee and apogee (+-0.5 km each) can both be "
                 "reached from one state inside the display rounding range, no "
                 "tolerance is applied, and a miss is never read as a wrong published orbit")
NOTE_SPEED_ASSUMPTION = ("the overlay speed is assumed to be Earth-relative with the "
                         "co-rotation removed; that definition is an assumption, not "
                         "something the overlay states")
NOTE_LATITUDE = ("latitude comes from the approximate ground track and is not "
                 "propagated into the range")
VERDICT_BASIS = ("the verdict asks whether one state inside the display rounding range "
                 "(flight path angle from the worst case altitude slope, altitude and "
                 "speed each +- half a display step, speed range widened by the spread of "
                 "the post cutoff plateau) gives both the published perigee and the "
                 "published apogee (+-0.5 km, GCAT lists whole km); no tolerance is "
                 "applied; 'not contradicted' is weaker than agreement; when the pair "
                 "cannot be reached the verdict is 'not determinable' with the miss in "
                 "km and the residual speed gap, never a claim that the published orbit "
                 "is wrong; apogee_range_km is the width of the apogee range and is "
                 "reported only")
JOINT_SOURCE = ("search over the display rounding box (gamma range x altitude +- half a "
                "step x speed range) for the state whose derived perigee and apogee are "
                "closest to the published pair; best_miss_km is the larger of the two "
                "differences minus 0.5 km (GCAT whole km rounding), 0 when reachable; "
                "the search is an upper bound of the true miss; residual_speed_gap_kmh "
                "is the distance from zero of the implied speed delta range, 0 if it "
                "contains zero")
TRUTH_SOURCE = (TRUTH_REL + " (GCAT launch catalog, planet4589.org/space/gcat); "
                "CelesTrak unreachable from the build machine, not used; "
                "Space-Track needs an account, not used")
STATE_SOURCE = ("telemetry.json: exact SECO event and samples with status read only "
                "(speed: median of the read samples from 2 s to 6 s after the SECO "
                "event, the post cutoff plateau, speed_event_kmh is the sample at the "
                "event; altitude and gamma: line fit of read altitudes within 5 s of "
                "the event; lat: approximate ground track at the event)")
DERIVED_SOURCE = ("derived: overlay speed as Earth-relative, co-rotation removed, "
                  "vis-viva, heights above 6378.137 km")
UNC_SOURCE = ("display quantization: altitude step 1 km at 100 km or more and 0.1 km "
              "below, speed step 1 km/h, half a step is the possible rounding error; "
              "worst case slope error of the altitude line fit gives the gamma range; "
              "the speed range is the plateau minimum and maximum +- half a step; "
              "ranges are the min and max of the derived orbit over a grid of 21 or "
              "more gamma values (range ends and fitted gamma included) times altitude "
              "minus, zero, plus half a step times speed range ends and median; "
              "apogee_diff_km is the apogee range minus the published apogee; "
              "contributions are apogee extremes when only one input is varied")
ITEMS = ("published", "state", "derived", "difference", "implied_speed", "uncertainty", "joint", "timing_check")
REQUIRED_COLUMNS = ("Launch_Tag", "Launch_Date", "Mission", "Perigee", "Apogee", "Inc")


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _r(x):
    return round(float(x), ROUND_DIGITS)


def _pair(lo, hi):
    return [_r(lo), _r(hi)]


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


def alt_step(alt_km):
    """Display step of the overlay altitude at this altitude (km)."""
    return ALT_STEP_HI_KM if alt_km >= ALT_STEP_SWITCH_KM else ALT_STEP_LO_KM


def slope_halfwidth(times, alts):
    """Worst case slope error (km/s) of a line fit when every altitude may be off
    by half of its own display step: sum(step_i / 2 * |t_i - tbar|) / Sxx.
    None when the times do not spread."""
    n = len(times)
    if n < 2 or n != len(alts):
        return None
    tbar = math.fsum(times) / n
    sxx = math.fsum((t - tbar) ** 2 for t in times)
    if not math.isfinite(sxx) or sxx <= 0.0:
        return None
    num = math.fsum(0.5 * alt_step(a) * abs(t - tbar) for t, a in zip(times, alts))
    out = num / sxx
    return out if math.isfinite(out) else None


def gamma_range(slope, dslope, speed_kmh):
    """(lo_deg, hi_deg, bounded). Ends are clipped to +-90 deg when a ratio
    leaves [-1, 1]; bounded is False in that case."""
    v = speed_kmh / 3600.0
    if not (v > 0.0):
        return -90.0, 90.0, False
    r_lo, r_hi = (slope - dslope) / v, (slope + dslope) / v
    bounded = (math.isfinite(r_lo) and math.isfinite(r_hi)
               and abs(r_lo) <= 1.0 and abs(r_hi) <= 1.0)
    if not math.isfinite(r_lo):
        r_lo = -1.0
    if not math.isfinite(r_hi):
        r_hi = 1.0
    lo = math.degrees(math.asin(min(1.0, max(-1.0, r_lo))))
    hi = math.degrees(math.asin(min(1.0, max(-1.0, r_hi))))
    return lo, hi, bounded


def gamma_grid(lo, hi, fitted):
    """GAMMA_GRID_N values evenly across [lo, hi] plus the ends and the fitted value."""
    vals = set(float(x) for x in np.linspace(lo, hi, GAMMA_GRID_N).tolist())
    vals.update((float(lo), float(hi), float(fitted)))
    return sorted(vals)


def _extremes(states, lat, inc):
    """(perigee lo, perigee hi, apogee lo, apogee hi) of derive() over the states
    (speed, alt, gamma), or None when any state has no bound finite orbit."""
    pers, apos = [], []
    for speed, alt, gam in states:
        res = derive(speed, alt, gam, lat, inc)
        if res is None or not (math.isfinite(res[0]) and math.isfinite(res[1])):
            return None
        pers.append(res[0])
        apos.append(res[1])
    if not pers:
        return None
    return min(pers), max(pers), min(apos), max(apos)


def propagate(speed, alt, gamma, g_lo, g_hi, lat, inc, speed_lo=None, speed_hi=None):
    """Ranges of the derived orbit over the display uncertainty grid, or None
    when any grid state has no bound orbit."""
    h = 0.5 * alt_step(alt)
    s = 0.5 * SPEED_STEP_KMH
    speed_lo = speed - s if speed_lo is None else speed_lo
    speed_hi = speed + s if speed_hi is None else speed_hi
    gs = gamma_grid(g_lo, g_hi, gamma)
    alts = (alt - h, alt, alt + h)
    speeds = (speed_lo, speed, speed_hi)
    full = _extremes([(v, a, g) for g in gs for a in alts for v in speeds], lat, inc)
    only_g = _extremes([(speed, alt, g) for g in gs], lat, inc)
    only_a = _extremes([(speed, a, gamma) for a in alts], lat, inc)
    only_v = _extremes([(v, alt, gamma) for v in speeds], lat, inc)
    if full is None or only_g is None or only_a is None or only_v is None:
        return None
    return {
        "perigee": (full[0], full[1]), "apogee": (full[2], full[3]),
        "gamma_only": (only_g[2], only_g[3]), "alt_only": (only_a[2], only_a[3]),
        "speed_only": (only_v[2], only_v[3]),
    }


def _lin(lo, hi, n):
    return [lo + (hi - lo) * k / (n - 1) for k in range(n)]


def joint_miss(hp, ha, box, lat, inc):
    """Closest approach of the derived (perigee, apogee) to the published pair over the
    box ((gamma lo, hi), (alt lo, hi), (speed lo, hi)). Returns (miss_km, state) where
    miss_km is the larger of the two absolute differences at the best state, or None
    when no state has a bound orbit. The search is a grid followed by JOINT_REFINE_LEVELS
    passes that shrink the box around the best state, so the miss is an upper bound of
    the true minimum."""
    (g0, g1), (a0, a1), (v0, v1) = box
    best = None
    ns = (JOINT_GAMMA_N, JOINT_ALT_N, JOINT_SPEED_N)
    for level in range(JOINT_REFINE_LEVELS + 1):
        for g in _lin(g0, g1, ns[0]):
            for a in _lin(a0, a1, ns[1]):
                for v in _lin(v0, v1, ns[2]):
                    d = derive(v, a, g, lat, inc)
                    if d is None or not (math.isfinite(d[0]) and math.isfinite(d[1])):
                        continue
                    m = max(abs(d[0] - hp), abs(d[1] - ha))
                    if best is None or m < best[0]:
                        best = (m, (g, a, v), d)
        if best is None:
            return None
        (bg, ba, bv) = best[1]
        gw, aw, vw = (g1 - g0) / (ns[0] - 1), (a1 - a0) / (ns[1] - 1), (v1 - v0) / (ns[2] - 1)
        g0, g1 = max(box[0][0], bg - gw), min(box[0][1], bg + gw)
        a0, a1 = max(box[1][0], ba - aw), min(box[1][1], ba + aw)
        v0, v1 = max(box[2][0], bv - vw), min(box[2][1], bv + vw)
        if level == 0:
            ns = (21, 9, 9)
    return best[0], best[1], best[2]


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
    return {
        "status": None, "source": TRUTH_SOURCE + "; " + STATE_SOURCE,
        "launch_tag": None, "vehicle": None, "verdict": None,
        "verdict_basis": VERDICT_BASIS, "apogee_range_km": None,
        "flags": [], "notes": [NOTE_NO_CLAIM, NOTE_LATITUDE, NOTE_SPEED_ASSUMPTION],
        "published": {"status": None, "source": TRUTH_SOURCE, "perigee_km": None,
                      "apogee_km": None, "inc_deg": None, "mission": None,
                      "launch_date": None},
        "state": {"status": None, "source": STATE_SOURCE, "seco_t": None,
                  "speed_sample_t": None, "speed_kmh": None, "alt_km": None,
                  "gamma_deg": None, "lat_deg": None, "n_alt_samples": None,
                  "speed_event_kmh": None, "plateau_window_s": None,
                  "n_plateau_samples": None, "plateau_spread_kmh": None},
        "derived": {"status": None, "source": DERIVED_SOURCE,
                    "perigee_km": None, "apogee_km": None},
        "difference": {"status": None, "source": "derived minus published (km)",
                       "perigee_km": None, "apogee_km": None},
        "implied_speed": {"status": None,
                          "source": ("vis-viva with a = Re + (hp + ha) / 2 on the published orbit "
                                     "at the cutoff radius, converted to Earth-relative; "
                                     "delta is overlay minus implied; the ranges are the "
                                     "overlay speed range (plateau minimum and maximum +- half of the 1 km/h "
                                     "display step)"),
                          "published_kmh": None, "overlay_kmh": None, "delta_kmh": None,
                          "overlay_range_kmh": None, "delta_range_kmh": None},
        "uncertainty": {"status": None, "source": UNC_SOURCE,
                        "gamma_deg": None, "alt_km": None, "speed_kmh": None,
                        "apogee_km": None, "perigee_km": None, "apogee_diff_km": None,
                        "contributions": {"apogee_km_gamma_only": None,
                                          "apogee_km_alt_only": None,
                                          "apogee_km_speed_only": None}},
        "joint": {"status": None, "source": JOINT_SOURCE, "reachable": None,
                  "best_miss_km": None, "best_gamma_deg": None, "best_alt_km": None,
                  "best_speed_kmh": None, "best_perigee_km": None,
                  "best_apogee_km": None, "residual_speed_gap_kmh": None},
        "timing_check": {"status": None, "source": TIMING_SOURCE, "t_s": None,
                         "alt_km": None, "gamma_deg": None, "reachable": None,
                         "best_miss_km": None},
        "verdict_reason": None,
    }


def _stop(out, reason):
    s = NOT_ASSESSED + reason
    out["status"] = s
    for k in ITEMS:
        if out[k]["status"] is None:
            out[k]["status"] = s
    return out


def _uncertainty(unc, fit, ts, slope, speed, alt, gamma, lat, inc, ha, spd_lo, spd_hi):
    """Fill the uncertainty item. Return (apogee lo, apogee hi, box) or None when withheld."""
    dslope = slope_halfwidth([p[0] - ts for p in fit], [p[1] for p in fit])
    if dslope is None:
        unc["status"] = WITHHELD + REASON_SLOPE
        return None
    g_lo, g_hi, bounded = gamma_range(slope, dslope, speed)
    h = 0.5 * alt_step(alt)
    unc["gamma_deg"] = _pair(g_lo, g_hi)
    unc["alt_km"] = _pair(alt - h, alt + h)
    unc["speed_kmh"] = _pair(spd_lo, spd_hi)
    if not bounded:
        unc["status"] = WITHHELD + REASON_GAMMA_UNBOUNDED
        return None
    res = propagate(speed, alt, gamma, g_lo, g_hi, lat, inc, spd_lo, spd_hi)
    if res is None:
        unc["status"] = WITHHELD + REASON_GRID_UNBOUND
        return None
    a_lo, a_hi = res["apogee"]
    unc["status"] = ASSESSED
    unc["apogee_km"] = _pair(a_lo, a_hi)
    unc["perigee_km"] = _pair(*res["perigee"])
    unc["apogee_diff_km"] = _pair(a_lo - ha, a_hi - ha)
    unc["contributions"] = {
        "apogee_km_gamma_only": _pair(*res["gamma_only"]),
        "apogee_km_alt_only": _pair(*res["alt_only"]),
        "apogee_km_speed_only": _pair(*res["speed_only"]),
    }
    return a_lo, a_hi, ((g_lo, g_hi), (alt - h, alt + h), (spd_lo, spd_hi))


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
    st, speed_event, i = min(near_v, key=lambda p: (abs(p[0] - ts), -p[0]))
    if speed_event <= 0.0:
        return _stop(out, "read speed at SECO is not positive")
    plateau = [p[1] for p in speeds if ts + PLATEAU_START_S <= p[0] <= ts + PLATEAU_END_S]
    if len(plateau) < PLATEAU_MIN_SAMPLES:
        return _stop(out, "%s: fewer than %d read speed samples from %g s to %g s after SECO"
                     % (REASON_NO_PLATEAU, PLATEAU_MIN_SAMPLES, PLATEAU_START_S, PLATEAU_END_S))
    spread = max(plateau) - min(plateau)
    if not (spread <= PLATEAU_MAX_SPREAD_KMH) or min(plateau) <= 0.0:
        return _stop(out, "%s: speed spread %.1f km/h after SECO exceeds %g km/h"
                     % (REASON_NO_PLATEAU, spread, PLATEAU_MAX_SPREAD_KMH))
    speed = float(statistics.median(plateau))
    spd_lo = min(plateau) - 0.5 * SPEED_STEP_KMH
    spd_hi = max(plateau) + 0.5 * SPEED_STEP_KMH
    lats = v.get("lat")
    lat = lats[i] if isinstance(lats, list) and i < len(lats) else None
    if not _num(lat):
        return _stop(out, "no latitude at the cutoff sample")
    lat = float(lat)
    fit = [p for p in alts if abs(p[0] - ts) <= GAMMA_WINDOW_S]
    if len({p[0] for p in fit}) < GAMMA_MIN_SAMPLES:
        return _stop(out, "fewer than %d read altitude samples within 5 s of SECO" % GAMMA_MIN_SAMPLES)
    coef = numeric.polyfit(np.asarray([p[0] - ts for p in fit], dtype=float),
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
        "speed_event_kmh": _r(speed_event),
        "plateau_window_s": _pair(PLATEAU_START_S, PLATEAU_END_S),
        "n_plateau_samples": len(plateau), "plateau_spread_kmh": _r(spread),
    })

    base = derive(speed, alt, gamma, lat, inc)
    if base is None:
        return _stop(out, "no bound orbit from the overlay state (latitude above "
                          "inclination, or speed outside the elliptic range)")
    out["derived"].update({"status": ASSESSED, "perigee_km": _r(base[0]), "apogee_km": _r(base[1])})
    out["difference"].update({"status": ASSESSED, "perigee_km": _r(base[0] - hp),
                              "apogee_km": _r(base[1] - ha)})

    rng = _uncertainty(out["uncertainty"], fit, ts, slope, speed, alt, gamma, lat, inc, ha,
                       spd_lo, spd_hi)

    imp = implied_speed_kmh(hp, ha, alt, lat, inc)
    gap = None
    if imp is None:
        out["implied_speed"]["status"] = (WITHHELD + "cutoff radius outside the published "
                                          "perigee to apogee range")
    else:
        out["implied_speed"].update({
            "status": ASSESSED, "published_kmh": _r(imp),
            "overlay_kmh": _r(speed), "delta_kmh": _r(speed - imp),
            "overlay_range_kmh": _pair(spd_lo, spd_hi),
            "delta_range_kmh": _pair(spd_lo - imp, spd_hi - imp),
        })
        gap = max(0.0, spd_lo - imp, imp - spd_hi)

    out["verdict"] = VERDICT_UNDET
    if rng is None:
        out["joint"]["status"] = WITHHELD + "display uncertainty range not available"
        out["verdict_reason"] = out["uncertainty"]["status"]
    else:
        out["apogee_range_km"] = _r(rng[1] - rng[0])
        jm = joint_miss(hp, ha, rng[2], lat, inc)
        if jm is None:
            out["joint"]["status"] = WITHHELD + "no bound orbit in the display rounding box"
            out["verdict_reason"] = out["joint"]["status"]
        else:
            miss = max(0.0, jm[0] - PUBLISHED_ROUND_KM)
            (bg, ba, bv), (bp, bapo) = jm[1], jm[2]
            out["joint"].update({
                "status": ASSESSED, "reachable": miss == 0.0, "best_miss_km": _r(miss),
                "best_gamma_deg": _r(bg), "best_alt_km": _r(ba), "best_speed_kmh": _r(bv),
                "best_perigee_km": _r(bp), "best_apogee_km": _r(bapo),
                "residual_speed_gap_kmh": None if gap is None else _r(gap)})
            if miss == 0.0:
                out["verdict"] = VERDICT_OK
            else:
                out["verdict_reason"] = (
                    "the published orbit (perigee %.1f km, apogee %.1f km) lies outside the "
                    "display rounding range: best joint miss %.1f km%s; %s"
                    % (hp, ha, miss,
                       "" if gap is None else ", residual speed gap %.1f km/h" % gap,
                       NOTE_SPEED_ASSUMPTION))
    tc = _timing_check(out["timing_check"], alts, ts, speed, lat, inc, hp, ha, spd_lo, spd_hi)
    if out["verdict"] == VERDICT_OK and tc is not True:
        out["verdict"] = VERDICT_UNDET
        out["verdict_reason"] = ("the published pair is reachable at the event time but not with "
                                 "altitude and angle taken at the time of the speed: "
                                 + str(out["timing_check"]["status"]))
    out["status"] = ASSESSED
    if veh == "stage2":
        out["notes"].append(NOTE_LATER_BURN)
    return out


def _timing_check(tc, alts, ts, speed, lat, inc, hp, ha, spd_lo, spd_hi):
    """Joint search with altitude and angle fitted at the plateau middle. Returns True when the
    published pair is reachable there, False when not, None when withheld."""
    tm = ts + 0.5 * (PLATEAU_START_S + PLATEAU_END_S)
    tc["t_s"] = _r(tm)
    fit = [p for p in alts if abs(p[0] - tm) <= GAMMA_WINDOW_S]
    if len({p[0] for p in fit}) < GAMMA_MIN_SAMPLES:
        tc["status"] = WITHHELD + "fewer than %d read altitude samples near the plateau" % GAMMA_MIN_SAMPLES
        return None
    coef = numeric.polyfit(np.asarray([p[0] - tm for p in fit], dtype=float),
                      np.asarray([p[1] for p in fit], dtype=float), 1)
    slope, alt = float(coef[0]), float(coef[1])
    ratio = slope / (speed / 3600.0)
    if not math.isfinite(ratio) or abs(ratio) > 1.0:
        tc["status"] = WITHHELD + "altitude rate exceeds the overlay speed near the plateau"
        return None
    gamma = math.degrees(math.asin(ratio))
    tc["alt_km"], tc["gamma_deg"] = _r(alt), _r(gamma)
    scratch = {}
    rng = _uncertainty(scratch, fit, tm, slope, speed, alt, gamma, lat, inc, ha, spd_lo, spd_hi)
    if rng is None:
        tc["status"] = scratch.get("status")
        return None
    jm = joint_miss(hp, ha, rng[2], lat, inc)
    if jm is None:
        tc["status"] = WITHHELD + "no bound orbit in the display rounding box"
        return None
    miss = max(0.0, jm[0] - PUBLISHED_ROUND_KM)
    tc.update({"status": ASSESSED, "reachable": miss == 0.0, "best_miss_km": _r(miss)})
    return miss == 0.0
