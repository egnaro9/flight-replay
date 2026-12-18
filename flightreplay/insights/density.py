"""Insights section "density": real air density from a radiosonde sounding.

Reads data/soundings/<name>.json (read only) and telemetry.json (read only).
Density is rho = p / (Rd * Tv), with virtual temperature from the dewpoint
(dewpoint null: dry air). Inside the sounding the density is interpolated
log-linearly in height. Above the sounding top (and below its lowest level)
USSA76 is used, scaled by the sounding/USSA76 ratio at that edge so the
profile is continuous. Telemetry q_kpa (USSA76) is never changed.

Wind is ignored: speed is the Earth-relative overlay speed, so q here is
relative to the ground-fixed atmosphere.

Fail closed: no usable sounding means "USSA76 fallback: <reason>" and no
sounding numbers at all. No per-sample arrays are returned.
"""
import json
import math
from pathlib import Path

import numpy as np

from .. import physics

SECTION_NAME = "density"
RD = 287.05                 # J/(kg K), dry air gas constant
EPSILON = 0.622             # ratio of molar masses, water vapour / dry air
MAX_OFFSET_H = 6.0          # frozen up front: half the 12 h interval between synoptic soundings, so the closer of two is never further; beyond it: fallback
NEAR_OFFSET_H = 3.0         # within this the sounding is classed near, beyond it (to MAX_OFFSET_H) far
MIN_TOP_KM = 15.0           # sounding top below this: fallback
MAX_BOTTOM_KM = 1.0         # lowest sounding level above this: fallback
MAX_LEVEL_GAP_KM = 2.0      # larger gap between adjacent levels: fallback
MIN_LEVELS = 10             # fewer valid levels than this: fallback
RATIO_ALTS_KM = (5.0, 10.0, 12.0)
USABLE_STATUS = ("read", "filled")
EVIDENCE_STATUS = "read"
MIN_SAMPLES = 3             # fewer usable samples than this: not assessed
MAX_GAP_S = 5.0             # larger time gap next to the q peak: withheld
MAXQ_KEY = "maxq"           # event key or label, lower case alphanumerics only
# Round 19 (R18 N3): q is flat near its peak, so a single argmax time is not a meaningful point.
# The Max Q time is reported as the window of contiguous samples around the peak whose q is
# within PEAK_WINDOW_FRAC of the peak value. 1 percent was set in the round 19 fixes, after the
# round 18 review measured 4 to 8 s plateaus at that level; it is a reporting choice, not a fit.
PEAK_WINDOW_FRAC = 0.01
ROUND_DIGITS = 3
SOUNDINGS_REL = "data/soundings"
COLUMNS = ("pres_hpa", "hght_m", "temp_c", "dwpt_c")
FALLBACK = "USSA76 fallback: "
STATUS_OK = "assessed"
EVIDENCE_READ = "read"
EVIDENCE_FILLED = "filled (labelled, not direct evidence)"
CAUTION_NEAR = ("the ratios are point values for the sounding time; air density changes between "
                "soundings, so they carry an uncertainty of a few percent that is not quantified here")
CAUTION_FAR = ("the sounding is more than %s h from launch; the ratios are point values and the "
               "density can differ by several percent between soundings 12 h apart (about 4 percent "
               "at 12 km at Vandenberg, 2026-11-22 12Z against 2026-11-23 00Z, measured during the "
               "build; the 00Z sounding is not in this repository, so that figure is not reproducible "
               "from it)" % NEAR_OFFSET_H)
RATIO_UNCERTAINTY = ("not quantified: the ratios are point values; the only known size is an example "
                     "measured during the build, about 4 percent at 12 km between two Vandenberg "
                     "soundings 12 h apart (one of them is not in this repository), and no bound is given")
WIND_NOTE = ("wind is ignored: q uses the Earth-relative overlay speed, so it is "
             "relative to the ground-fixed atmosphere; telemetry q_kpa (USSA76) is unchanged")


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _r(x):
    if x is None:
        return None
    f = float(x)
    return round(f, ROUND_DIGITS) if math.isfinite(f) else None


def _fmt(x):
    s = ("%.6f" % float(x)).rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def _ussa(alt_km):
    """USSA76 density in kg/m^3, nan when unavailable."""
    try:
        rho = float(physics.rho_ussa76(float(alt_km)))
    except Exception:
        return float("nan")
    return rho if math.isfinite(rho) and rho > 0.0 else float("nan")


def level_rho(pres_hpa, temp_c, dwpt_c):
    """Moist air density (kg/m^3) at one level; dwpt_c None means dry air."""
    tk = temp_c + 273.15
    tv = tk
    if dwpt_c is not None:
        e = 6.112 * math.exp(17.67 * dwpt_c / (dwpt_c + 243.5))
        tv = tk / (1.0 - (e / pres_hpa) * (1.0 - EPSILON))
    return pres_hpa * 100.0 / (RD * tv)


def parse_profile(raw):
    """Return (profile, "") or (None, reason)."""
    if not isinstance(raw, dict):
        return None, "sounding file is not an object"
    cols, levels, off = raw.get("columns"), raw.get("levels"), raw.get("offset_h")
    if not isinstance(cols, list) or any(c not in cols for c in COLUMNS):
        return None, "sounding columns missing"
    if not isinstance(levels, list):
        return None, "sounding levels missing"
    if not _num(off):
        return None, "sounding offset_h missing"
    # Round 19 (R18 N5): a file that records a closer synoptic sounding it did not use breaks the
    # selection rule unless the reason is known; without a recorded reason it is not used.
    closer = raw.get("closer_candidates_not_used")
    if closer:
        when = ", ".join(str(c.get("sounding_utc")) for c in closer if isinstance(c, dict)) or "unknown"
        return None, ("selection rule not verified: a closer sounding (%s) was not used and no "
                      "reason was recorded" % when)
    if abs(off) > MAX_OFFSET_H:
        return None, "sounding is %s h from launch, more than %s h" % (_fmt(off), _fmt(MAX_OFFSET_H))
    ip, ih, it, id_ = [cols.index(c) for c in COLUMNS]
    hs, rhos = [], []
    skipped = dry = capped = 0
    for row in levels:
        if not isinstance(row, list) or len(row) != len(cols):
            skipped += 1
            continue
        p, h, tc, td = row[ip], row[ih], row[it], row[id_]
        if not (_num(p) and _num(h) and _num(tc)) or p <= 0 or tc <= -273.15:
            skipped += 1
            continue
        if not _num(td) or td < -150.0:
            td = None
            dry += 1
        elif td > tc:
            td = tc
            capped += 1
        rho = level_rho(float(p), float(tc), td)
        if not (math.isfinite(rho) and rho > 0.0):
            skipped += 1
            continue
        hs.append(float(h) / 1000.0)
        rhos.append(rho)
    if len(hs) < MIN_LEVELS:
        return None, "sounding has fewer than %d valid levels" % MIN_LEVELS
    gaps = np.diff(np.asarray(hs))
    if bool((gaps <= 0).any()):
        return None, "sounding heights not strictly increasing"
    if float(gaps.max()) > MAX_LEVEL_GAP_KM:
        return None, "sounding has a gap between levels larger than %s km" % _fmt(MAX_LEVEL_GAP_KM)
    bottom, top = hs[0], hs[-1]
    if top < MIN_TOP_KM:
        return None, "sounding top %s km is below %s km" % (_fmt(top), _fmt(MIN_TOP_KM))
    if bottom > MAX_BOTTOM_KM:
        return None, "sounding lowest level %s km is above %s km" % (_fmt(bottom), _fmt(MAX_BOTTOM_KM))
    u_top, u_bot = _ussa(top), _ussa(bottom)
    if not (math.isfinite(u_top) and math.isfinite(u_bot)):
        return None, "USSA76 unavailable at the sounding top or bottom"
    tag = "sounding %s %s %s (%s h from launch)" % (
        str(raw.get("station_id") or "unknown"), str(raw.get("station") or "unknown"),
        str(raw.get("sounding_utc") or "unknown"), _fmt(off))
    return {
        "h": np.asarray(hs), "ln_rho": np.log(np.asarray(rhos)),
        "top_km": top, "bottom_km": bottom,
        "scale_top": rhos[-1] / u_top, "scale_bottom": rhos[0] / u_bot,
        "levels_used": len(hs), "levels_skipped": skipped, "levels_dry": dry,
        "levels_dewpoint_capped": capped, "tag": tag, "offset_h": float(off),
        "above": "USSA76 scaled above %s km" % _fmt(top),
        "below": "USSA76 scaled below %s km" % _fmt(bottom),
    }, ""


def load_profile(root, names):
    """Return (profile or None, reason, source path string)."""
    root = Path(root)
    for n in names:
        if not isinstance(n, str) or not n or ".." in n or any(c in n for c in "/\\"):
            continue
        path = root / SOUNDINGS_REL / (n + ".json")
        if not path.is_file():
            continue
        rel = SOUNDINGS_REL + "/" + n + ".json"
        try:
            with open(path, encoding="utf-8") as f:
                raw = json.load(f)
        except (OSError, ValueError) as exc:
            return None, "sounding file unreadable (" + type(exc).__name__ + ")", rel
        prof, reason = parse_profile(raw)
        return prof, reason, rel
    return None, "no sounding file in " + SOUNDINGS_REL + " for this run", SOUNDINGS_REL


def rho_at(prof, alt_km):
    """Return (rho kg/m^3 or nan, label of the profile part used)."""
    alt = float(alt_km)
    if alt > prof["top_km"]:
        return _ussa(alt) * prof["scale_top"], prof["above"]
    if alt < prof["bottom_km"]:
        return _ussa(alt) * prof["scale_bottom"], prof["below"]
    return float(math.exp(float(np.interp(alt, prof["h"], prof["ln_rho"])))), "sounding"


def _ratio_item(prof, alt_km, src, why=None):
    out = {"alt_km": _r(alt_km), "ratio": None, "rho_sounding": None, "rho_ussa76": None,
           "density_part": None, "status": STATUS_OK,
           "source": src + " vs flightreplay.physics.rho_ussa76"}
    if prof is None or alt_km is None:
        out["status"] = "not assessed: " + (why or "no usable sounding")
        return out
    rho, part = rho_at(prof, alt_km)
    u = _ussa(alt_km)
    if not (math.isfinite(rho) and math.isfinite(u)):
        out["status"] = "not assessed: density unavailable at this altitude"
        return out
    out.update({"ratio": _r(rho / u), "rho_sounding": _r(rho), "rho_ussa76": _r(u),
                "density_part": part})
    return out


def _norm(s):
    return "".join(c for c in str(s).lower() if c.isalnum())


def _is_maxq(e):
    return _norm(e.get("key")) == MAXQ_KEY or _norm(e.get("label")) == MAXQ_KEY


def _telemetry_maxq(doc, vehicle):
    out = {"t": None, "q_kpa": None, "status": STATUS_OK,
           "source": "telemetry.json events (USSA76 density, value taken as kPa)"}
    events = doc.get("events") if isinstance(doc.get("events"), list) else []
    withheld = doc.get("events_withheld") if isinstance(doc.get("events_withheld"), list) else []
    hits = [e for e in events if isinstance(e, dict) and e.get("vehicle") == vehicle and _is_maxq(e)]
    if len(hits) > 1:
        out["status"] = "withheld: more than one Max Q event for this vehicle"
        return out
    if len(hits) == 1:
        e = hits[0]
        if e.get("bound") is not None:
            out["status"] = "withheld: telemetry Max Q is a bound (%s), not an exact value" % (e.get("bound"),)
        elif not (_num(e.get("t")) and _num(e.get("value"))):
            out["status"] = "withheld: telemetry Max Q time or value missing"
        else:
            out["t"], out["q_kpa"] = _r(e["t"]), _r(e["value"])
        return out
    for w in withheld:
        if isinstance(w, dict) and w.get("vehicle") == vehicle and _is_maxq(w):
            out["status"] = "withheld: " + str(w.get("reason") or "no reason recorded")
            out["source"] = "telemetry.json events_withheld"
            return out
    out["status"] = "not assessed: no Max Q event for this vehicle in telemetry.json"
    return out


def _track_maxq(vd, prof, src):
    out = {"t": None, "t_window": None, "q_kpa": None, "alt_km": None, "speed_kmh": None, "evidence": None,
           "speed_status": None, "alt_status": None, "density_part": None,
           "samples_used": 0, "samples_filled": 0, "status": STATUS_OK,
           "source": "telemetry.json speed_kmh, alt_km (status read or filled, ascent to peak altitude) with " + src}

    def done(status):
        out["status"] = status
        return out

    if prof is None:
        return done("not assessed: no usable sounding")
    if not isinstance(vd, dict):
        return done("withheld: vehicle track is not an object")
    cols = [vd.get(k) for k in ("t", "speed_kmh", "alt_km", "speed_status", "alt_status")]
    if any(not isinstance(c, list) for c in cols) or len({len(c) for c in cols}) != 1:
        return done("withheld: track arrays missing or differ in length")
    t, sp, al, ss, as_ = cols
    idx = [i for i in range(len(t))
           if ss[i] in USABLE_STATUS and as_[i] in USABLE_STATUS
           and _num(t[i]) and _num(sp[i]) and _num(al[i]) and sp[i] >= 0 and al[i] >= 0]
    if len(idx) < MIN_SAMPLES:
        return done("not assessed: fewer than %d samples with speed and altitude read or filled" % MIN_SAMPLES)
    tt = [float(t[i]) for i in idx]
    if any(b <= a for a, b in zip(tt, tt[1:])):
        return done("withheld: sample times not strictly increasing")
    apex = int(np.argmax(np.asarray([float(al[i]) for i in idx])))
    win = idx[:apex + 1]
    q, parts = [], []
    for i in win:
        rho, part = rho_at(prof, al[i])
        q.append(0.5 * rho * (float(sp[i]) / 3.6) ** 2 / 1000.0)
        parts.append(part)
    out["samples_used"] = len(win)
    out["samples_filled"] = sum(
        1 for i in win if not (ss[i] == EVIDENCE_STATUS and as_[i] == EVIDENCE_STATUS))
    qa = np.asarray(q, dtype=float)
    if not bool(np.isfinite(qa).any()):
        return done("not assessed: no density available along the track")
    k = int(np.nanargmax(qa))
    if k == 0 or k == len(win) - 1:
        return done("withheld: sounding q peak is at the edge of the usable ascent samples, true peak may be outside")
    if not (math.isfinite(q[k - 1]) and math.isfinite(q[k + 1])):
        return done("withheld: no density next to the q peak")
    if tt[k] - tt[k - 1] > MAX_GAP_S or tt[k + 1] - tt[k] > MAX_GAP_S:
        return done("withheld: gap larger than %s s next to the q peak, true peak may be in the gap" % _fmt(MAX_GAP_S))
    i = win[k]
    both_read = ss[i] == EVIDENCE_STATUS and as_[i] == EVIDENCE_STATUS
    lim = (1.0 - PEAK_WINDOW_FRAC) * q[k]
    lo = hi = k
    while lo > 0 and math.isfinite(q[lo - 1]) and q[lo - 1] >= lim:
        lo -= 1
    while hi < len(win) - 1 and math.isfinite(q[hi + 1]) and q[hi + 1] >= lim:
        hi += 1
    if lo == 0 or hi == len(win) - 1:
        return done("withheld: q within %s percent of its peak reaches the edge of the usable ascent "
                    "samples, the window may extend outside" % _fmt(100 * PEAK_WINDOW_FRAC))
    out.update({
        "t_window": [_r(tt[lo]), _r(tt[hi])],
        "t_window_rule": "contiguous samples with q within %s percent of the peak; t is the single "
                         "highest sample inside it and is not more precise than the window" % _fmt(100 * PEAK_WINDOW_FRAC),
        "t": _r(tt[k]), "q_kpa": _r(q[k]), "alt_km": _r(al[i]), "speed_kmh": _r(sp[i]),
        "evidence": EVIDENCE_READ if both_read else EVIDENCE_FILLED,
        "speed_status": ss[i], "alt_status": as_[i], "density_part": parts[k],
    })
    return out


def _comparison(snd, tel):
    out = {"q_ratio_sounding_over_telemetry": None, "q_delta_kpa": None, "t_delta_s": None,
           "t_delta_range_s": None, "status": STATUS_OK,
           "source": "sounding Max Q minus telemetry Max Q event (both from this section)"}
    if snd["status"] != STATUS_OK:
        out["status"] = "not assessed: sounding Max Q " + snd["status"]
    elif tel["status"] != STATUS_OK:
        out["status"] = "not assessed: telemetry Max Q " + tel["status"]
    elif not tel["q_kpa"] > 0:
        out["status"] = "not assessed: telemetry Max Q value not positive"
    else:
        out["q_ratio_sounding_over_telemetry"] = _r(snd["q_kpa"] / tel["q_kpa"])
        out["q_delta_kpa"] = _r(snd["q_kpa"] - tel["q_kpa"])
        out["t_delta_s"] = _r(snd["t"] - tel["t"])
        # round 19 (R18 N3): the sounding peak is a window, so the time difference is a range
        out["t_delta_range_s"] = [_r(snd["t_window"][0] - tel["t"]), _r(snd["t_window"][1] - tel["t"])]
    return out


def section(doc, ctx):
    doc = doc if isinstance(doc, dict) else {}
    names = []
    for n in (ctx.get("name"), Path(str(ctx.get("run_dir") or "")).name):
        if isinstance(n, str) and n and n not in names:
            names.append(n)
    root = ctx.get("root")
    if root is None:
        prof, reason, rel = None, "repo root unknown", SOUNDINGS_REL
    else:
        prof, reason, rel = load_profile(root, names)
    tag = prof["tag"] if prof is not None else FALLBACK + reason
    profile = None
    if prof is not None:
        profile = {
            "top_km": _r(prof["top_km"]), "bottom_km": _r(prof["bottom_km"]),
            "levels_used": prof["levels_used"], "levels_skipped": prof["levels_skipped"],
            "levels_dry": prof["levels_dry"],
            "levels_dewpoint_capped": prof["levels_dewpoint_capped"],
            "above_top": prof["above"], "below_bottom": prof["below"],
            "scale_top": _r(prof["scale_top"]), "scale_bottom": _r(prof["scale_bottom"]),
            "status": STATUS_OK, "source": rel,
        }
    vehicles = []
    vdocs = doc.get("vehicles") if isinstance(doc.get("vehicles"), dict) else {}
    for v in sorted(vdocs, key=str):
        snd = _track_maxq(vdocs[v], prof, rel)
        tel = _telemetry_maxq(doc, v)
        why = None if snd["status"] == STATUS_OK else "sounding Max Q " + snd["status"]
        vehicles.append({
            "vehicle": str(v),
            "status": snd["status"],
            "source": "telemetry.json vehicles." + str(v) + " with " + rel,
            "max_q_sounding": snd,
            "max_q_telemetry": tel,
            "comparison": _comparison(snd, tel),
            "ratio_at_max_q": _ratio_item(prof, snd["alt_km"] if why is None else None, rel, why),
        })
    off = None if prof is None else prof["offset_h"]
    near = off is not None and abs(off) <= NEAR_OFFSET_H
    return {
        "status": STATUS_OK if prof is not None else "not assessed: " + tag,
        "density_source": tag,
        "sounding_offset_h": None if off is None else _r(off),
        "offset_class": None if off is None else ("near" if near else "far"),
        "ratio_uncertainty": RATIO_UNCERTAINTY,
        "offset_caution": None if off is None else (CAUTION_NEAR if near else CAUTION_FAR),
        "source": rel,
        "note": WIND_NOTE,
        "profile": profile,
        "ratios": [_ratio_item(prof, a, rel) for a in RATIO_ALTS_KM],
        "vehicles": vehicles,
    }
