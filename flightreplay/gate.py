"""gate.py - the single support gate for flightreplay events (replaces support.py).

Every detected event passes through gate() before it is reported.

Transitions (max_q, meco, stage_sep, ses1, boostback_start, boostback_end,
seco) are kept only if:
  - READ speed samples of the basis track cover a window around the event,
  - no second of uncertain stage identity (taint) lies in that window,
  - the events they depend on are kept,
  - the kept events are in physical order.

Extremes (peak_speed, apogee) are kept as exact only if the data proves no
larger value can hide in missing data or after the end of data. Otherwise
they are reported as a lower bound, and the reason is listed in withheld.

Expected events that were never detected are listed in withheld with the
detector's reason.

Choices made where the rule is silent:
  - Event keys not named in the rule are gated like a transition with the
    default W/W window.
  - Withholding for order re-runs the dependency rule, so dependents of a
    withheld event are withheld too.
  - An extreme with no finite proper_g on its track is not exact (the thrust
    state at end of data is unknown).
  - Reported extreme values are compared to the data with VALUE_TOL.
"""

import math

import numpy as np
import pandas as pd

from .physics import supported, EXCLUDED_STATUS, STILL_V_KMH, FLAT_RES_KMH, SLOPE_WIN_S, _reference


# s: covers the 5 s sustain and confirmation spans of the detectors twice.
W = 10
# s: SECO is confirmed by 5 s of quiet after it; data often ends soon after.
W_AFTER_SECO = 5
# s: longest step between consecutive read samples counted as continuous
# (one missing second between two reads is tolerated, two are not).
GAP_S = 2
# km/h per s: 6 g = 6 * 9.80665 m/s2 * 3.6 = 211.8, rounded up; above any
# Falcon or Starship stage acceleration.
A_MAX_KMH_S = 212.0
# m/s2: above surface gravity everywhere on Earth (max about 9.83 at the poles).
G_MAX = 9.85
# proper g above which a stage is under thrust (same threshold as the detectors).
POWERED_G = 0.6
# km: the last read altitude must be this far below the apogee to show descent.
APOGEE_DROP_KM = 1.0
# Reported values are rounded to 2 decimals; allow that rounding when comparing.
VALUE_TOL = 0.01

# (W_BEFORE, W_AFTER) per transition key; W/W except SECO.
WINDOWS = {
    "max_q": (W, W),
    "meco": (W, W),
    "stage_sep": (W, W),
    "ses1": (W, W),
    "boostback_start": (W, W),
    "boostback_end": (W, W),
    "seco": (W, W_AFTER_SECO),
}

# Evaluation order of transitions (rule 3).
ORDER = ["max_q", "meco", "stage_sep", "ses1", "boostback_start",
         "boostback_end", "seco"]

# key -> key of the event that must be kept first.
DEPS = {
    "ses1": "meco",
    "stage_sep": "meco",
    "boostback_start": "meco",
    "boostback_end": "boostback_start",
}

# (earlier, later) pairs that must satisfy earlier.t < later.t (rule 4).
ORDER_PAIRS = [
    ("max_q", "meco"),
    ("meco", "stage_sep"),
    ("meco", "ses1"),
    ("ses1", "seco"),
    ("meco", "boostback_start"),
    ("boostback_start", "boostback_end"),
]

EXTREME_COL = {"peak_speed": "speed_kmh", "apogee": "alt_km"}
STATUS_COL = {"speed_kmh": "speed_status", "alt_km": "alt_status"}
COL_WORD = {"speed_kmh": "speed", "alt_km": "altitude"}

NAMES = {
    "liftoff": "liftoff",
    "max_q": "Max-Q",
    "meco": "MECO",
    "stage_sep": "stage separation",
    "ses1": "SES-1",
    "seco": "SECO",
    "boostback_start": "boostback start",
    "boostback_end": "boostback end",
}


def _tp(x):
    """Format a mission time as T+x or T-x."""
    return "T+%g" % x if x >= 0 else "T-%g" % -x


def _empty():
    """Return an empty (times, values) pair."""
    return np.array([], dtype=float), np.array([], dtype=float)


def read_series(d, col, taint=()):
    """Return (times, values) of READ samples of col, sorted, unique, without the tainted
    seconds given. The gate itself passes no taint here (director edit): samples that reached
    a track already passed the stage identity rules in vehicles.py; taint near an event
    is checked separately on the event window."""
    status = STATUS_COL.get(col)
    if d is None or len(d) == 0:
        return _empty()
    if col not in d or status not in d or "mt" not in d:
        return _empty()
    mt = pd.to_numeric(d["mt"], errors="coerce")
    v = pd.to_numeric(d[col], errors="coerce")
    ok = (d[status] == "read") & mt.notna() & np.isfinite(v)
    ok &= ~mt.isin(list(taint))
    s = pd.DataFrame({"t": mt[ok], "v": v[ok]})
    s = s.drop_duplicates("t").sort_values("t")
    return s["t"].to_numpy(dtype=float), s["v"].to_numpy(dtype=float)


def _gaps(times):
    """Yield index i of every step times[i] -> times[i+1] longer than GAP_S."""
    for i in np.nonzero(np.diff(times) > GAP_S)[0]:
        yield int(i)


def window_reason(times, t, before, after, what="speed"):
    """Return None if read times cover [t - before, t + after], else a reason."""
    times = np.asarray(times, dtype=float)
    if times.size == 0:
        return "no read %s samples" % what
    lo, hi, w = t - before, t + after, max(before, after)
    if times[0] > t:
        return "no read %s before the event (first at %s)" % (what, _tp(times[0]))
    if times[0] > lo:
        return "data starts only %g s before the event" % (t - times[0])
    if times[-1] < t:
        return "data ends %g s before the event" % (t - times[-1])
    if times[-1] < hi:
        return "data ends %g s after the event" % (times[-1] - t)
    for i in _gaps(times):
        a, b = times[i], times[i + 1]
        if a < hi and b > lo:
            return ("gap of %g s without read %s (%s..%g) within %g s of the event"
                    % (b - a, what, _tp(a), b, w))
    return None


def _taint_reason(taint, lo, hi, w, of="the event"):
    """Return a reason if any tainted second lies in [lo, hi], else None."""
    hits = sorted(s for s in taint if lo <= s <= hi)
    if not hits:
        return None
    where = _tp(hits[0])
    if len(hits) > 1:
        where += "..%g (%d s)" % (hits[-1], len(hits))
    return ("readings of uncertain stage identity at %s within %g s of %s"
            % (where, w, of))


def _entry(ev, reason):
    """Build a withheld entry for an event."""
    return {"key": ev["key"], "label": ev.get("label", ev["key"]),
            "t": ev.get("t"), "vehicle": ev.get("vehicle"), "reason": reason}


def _basis(ev, tracks, family):
    """Return the name of the track whose read samples support the event (rule 5)."""
    if ev["key"] == "meco" and family == "starship":
        return "ship"
    if ev["key"] == "stage_sep" and family == "falcon" and "stage2" in tracks:
        return "stage2"
    return ev.get("vehicle")


def _dep_reason(ev, kept, family):
    """Return a reason if the event's dependency is not kept, else None (rule 3)."""
    need = DEPS.get(ev["key"])   # director edit: SECO is decided on stage 2's own data, no SES-1 needed
    if need is None or any(k["key"] == need for k in kept):
        return None
    return "needs %s, which is not reported" % NAMES.get(need, need)


def _max_q_reason(ev, taint):
    """Return the taint reason for max_q over its window widened by W (rule 2)."""
    a, b = ev.get("window") or (ev["t"], ev["t"])
    return _taint_reason(taint, a - W, b + W, W, "the Max-Q window")


def _transition_reason(ev, tracks, family, taint):
    """Return a reason to withhold a transition by rules 1 and 2, else None."""
    if ev["key"] == "max_q":
        return _max_q_reason(ev, taint)
    before, after = WINDOWS.get(ev["key"], (W, W))
    name = _basis(ev, tracks, family)
    if tracks.get(name) is None:
        return "no %s track to support the event" % name
    t = ev["t"]
    times, _ = read_series(tracks[name], "speed_kmh")
    return (_taint_reason(taint, t - before, t + after, max(before, after))
            or window_reason(times, t, before, after)
            or _pg_reason(ev, tracks[name], family, before, after)
            or _thrust_floor_reason(ev, tracks.get(ev.get("vehicle")), family)
            or _post_rise_reason(ev, tracks.get(ev.get("vehicle")), family)
            or _stall_reason(ev, tracks.get(ev.get("vehicle"))))


# ---- round 14 (R14-4 and R14-2, event side): an engine cutoff is exact only if the overlay shows
# thrust on its powered side right up to the identified time. Floor, derived once (round 14,
# before the grid was looked at) and not tuned afterwards:
# - THRUST_RATE_KMHS = 30: the smallest displayed speed rise over a 2 s window within W s before any
#   exact MECO or SECO of the nine real runs (ss14 ship, the last 2 s before SECO: 26443 to 26503,
#   throttled down and tailing off; booster windows 32 to 34.5, Falcon stage 1 above 50). It is
#   about 0.85 g along the track, where a stage under thrust near cutoff still is.
# - COAST_RATE_KMHS = 13: the smallest displayed speed change over a 2 s window from 2 s to W s
#   after any exact first-stage MECO (old23, 7983 to 7964 at T+150 to 152; f9a, f9b, u432 13.5 to
#   14, ng25 22): an unpowered first stage near 30 degrees flight path angle loses about g sin(gamma),
#   some 5 m/s2 or 18 km/h per s, so a coast cannot be flat. Starship booster data end 3 to 4 s after
#   MECO, so its coast side is judged only where windows exist; no Starship SECO coast side is judged
#   (an orbital coast can be nearly flat).
# - Margin: a 2 s window between two strips can hold only 1 s of motion when the later strip lags by
#   GATE_JITTER_S, and each integer display rounds by up to 0.5 km/h; so a 2 s window must change by
#   at least rate * (2 - GATE_JITTER_S) - 1 km/h. Windows: powered side all 2 s windows inside
#   [t - W, t]; coast side (first-stage MECO only) inside [t + 2, t + W], the 2 s skipping the
#   thrust tail-off (the displayed maximum is 1 s after MECO on every Falcon run) and one jitter
#   second. Samples used: every displayed speed (read, frozen, offset or recovering), so a held
#   stretch fails whether or not the stillness rules marked it.
THRUST_RATE_KMHS = 30.0
COAST_RATE_KMHS = 13.0
FLOOR_WIN_S = 2
FLOOR_JITTER_S = 1.0
FLOOR_ROUND_KMH = 1.0
FLOOR_COAST_SKIP_S = 2


def _thrust_floor_reason(ev, d, family):
    """Rule 9 (round 14): None if the displayed speed of the event's own stage shows thrust on the
    powered side of a MECO or SECO (and, for a first-stage MECO, a coast that changes speed on
    the far side) at every 2 s window within W s; else the reason naming the first flat stretch."""
    key = ev["key"]
    if key not in ("meco", "seco") or d is None or "mt" not in d or "speed_kmh" not in d \
            or "speed_status" not in d:
        return None
    mt = pd.to_numeric(d["mt"], errors="coerce").to_numpy(float)
    v = pd.to_numeric(d["speed_kmh"], errors="coerce").to_numpy(float)
    st = d["speed_status"].to_numpy(object).astype(str)
    shown = np.isin(st, ("read",) + tuple(EXCLUDED_STATUS)) & np.isfinite(mt) & np.isfinite(v)
    val = dict(zip(mt[shown].tolist(), v[shown].tolist()))
    t = float(ev["t"])
    span = FLOOR_WIN_S - FLOOR_JITTER_S
    need_p = THRUST_RATE_KMHS * span - FLOOR_ROUND_KMH
    for a in np.arange(t - W, t - FLOOR_WIN_S + 0.5):
        b = a + FLOOR_WIN_S
        if a in val and b in val and val[b] - val[a] < need_p:
            return ("the displayed speed rises only %g km/h from %s to %s, on the powered side of the "
                    "%s at %s; under thrust it rises at least %g km/h in %g s (rule 9), so the overlay "
                    "does not show the engine running up to the identified time (a held or catching-up "
                    "display)" % (val[b] - val[a], _tp(a), _tp(b), NAMES.get(key, key), _tp(t),
                                  need_p, FLOOR_WIN_S))
    first_stage = (family == "falcon" and ev.get("vehicle") == "stage1") or \
                  (family == "starship" and ev.get("vehicle") == "booster")
    if key == "meco" and first_stage:
        need_c = COAST_RATE_KMHS * span - FLOOR_ROUND_KMH
        for a in np.arange(t + FLOOR_COAST_SKIP_S, t + W - FLOOR_WIN_S + 0.5):
            b = a + FLOOR_WIN_S
            if a in val and b in val and abs(val[b] - val[a]) < need_c:
                return ("the displayed speed changes only %g km/h from %s to %s, on the coast side of "
                        "the %s at %s; an unpowered first stage changes at least %g km/h in %g s "
                        "(rule 9), so the overlay does not show the cutoff at the identified time (a "
                        "held or catching-up display)" % (val[b] - val[a], _tp(a), _tp(b),
                                                          NAMES.get(key, key), _tp(t), need_c,
                                                          FLOOR_WIN_S))
    return None


def _shown(d):
    """(times, values) of every displayed speed (read, frozen, offset or recovering), by time."""
    mt = pd.to_numeric(d["mt"], errors="coerce").to_numpy(float)
    v = pd.to_numeric(d["speed_kmh"], errors="coerce").to_numpy(float)
    st = d["speed_status"].to_numpy(object).astype(str)
    k = np.isin(st, ("read",) + tuple(EXCLUDED_STATUS)) & np.isfinite(mt) & np.isfinite(v)
    o = np.argsort(mt[k], kind="stable")
    return mt[k][o], v[k][o]


def _usable_track(ev, d):
    return ev["key"] in ("meco", "seco") and d is not None and "mt" in d and "speed_kmh" in d \
        and "speed_status" in d


# ---- round 14, principle A (approved by Erik, 8:50 AM): no speed gain after a cutoff. After the
# engines stop, the only forces along the track are drag and gravity: dv/dt = -D/m - g sin(gamma).
# While the stage still climbs (gamma > 0) both terms are negative, so the speed cannot rise. The
# displayed speed may still move up by display rounding (FLOOR_ROUND_KMH) plus the documented
# flicker tolerance (STILL_V_KMH, one display step plus one step of flicker). So from
# FLOOR_COAST_SKIP_S s after the cutoff (the thrust tail-off and one jitter second, rule 9) to the
# displayed apogee (the highest read altitude after the cutoff) or the start of an identified new
# burn (the first-stage boostback), no displayed speed may exceed the lowest earlier displayed
# speed of that stretch by more than POST_RISE_KMH. A rise means the candidate is not a real cutoff:
# the event is withheld, with the bound candidate .. end of the rise in the reason. Applies to every
# vehicle and stage, the Starship SECO coast side included. Not to the Starship booster: in hot
# staging its centre engines keep burning until separation, which its own readout never reaches
# (the booster track ends STACK_KEEP_S s after MECO), so its post-MECO samples are not a coast.
POST_RISE_KMH = FLOOR_ROUND_KMH + STILL_V_KMH


def _post_rise_reason(ev, d, family):
    if not _usable_track(ev, d) or (family == "starship" and ev.get("vehicle") == "booster"):
        return None
    t = float(ev["t"])
    tv, vv = _shown(d)
    end = tv[-1] if tv.size else t
    bb = (d.attrs or {}).get("boostback") if hasattr(d, "attrs") else None
    if bb and bb.get("t_start") is not None and float(bb["t_start"]) > t:
        end = min(end, float(bb["t_start"]))
    if "alt_km" in d and "alt_status" in d:
        mt = pd.to_numeric(d["mt"], errors="coerce").to_numpy(float)
        h = pd.to_numeric(d["alt_km"], errors="coerce").to_numpy(float)
        ok = (d["alt_status"].to_numpy(object).astype(str) == "read") & np.isfinite(h) & \
            (mt > t) & (mt <= end)
        if ok.any():
            hm, hh = mt[ok], h[ok]
            end = min(end, float(hm[int(np.argmax(hh))]))
        else:
            end = min(end, t + W)
    k = (tv >= t + FLOOR_COAST_SKIP_S) & (tv <= end)
    lo, lo_t = None, None
    for a, x in zip(tv[k], vv[k]):
        if lo is not None and x - lo > POST_RISE_KMH:
            return ("the displayed speed rises %g km/h from %s to %s, after the %s at %s and before "
                    "apogee or any identified burn; a stage coasting upward cannot gain speed "
                    "(principle A: more than %g km/h of rounding and flicker), so this is not a real "
                    "cutoff (the cutoff lies between %s and %s or the display was held)"
                    % (x - lo, _tp(lo_t), _tp(a), NAMES.get(ev["key"], ev["key"]), _tp(t),
                       POST_RISE_KMH, _tp(t), _tp(a)))
        if lo is None or x < lo:
            lo, lo_t = x, a
    return None


# ---- round 14, principle B (approved by Erik, 8:50 AM): generalized recovery. A stall candidate
# is any window during a burn whose net displayed rise is below the rule 9 floor, whatever marked
# it or not and whatever flicker it carries. Window: the shortest one in which integer display
# rounding cannot hide a floor-rate rise, THRUST_RATE_KMHS * (w - FLOOR_JITTER_S) > FLOOR_ROUND_KMH,
# so w = 2 s at 1 s sampling (STALL_WIN_S, computed below; not the 5 s stillness constant). "During a
# burn": the SLOPE_WIN_S s before the window rise at least at the floor rate (the floor is the
# least powered rate near cutoff; a heavy stage just after liftoff is slower, and is not judged).
# After a stall the samples are recovering until the data rejoin the pre-stall trend (least squares
# line over those SLOPE_WIN_S s) extrapolated across the elapsed time, by the R14-4 rejoin test:
# within FLAT_RES_KMH of it (reaching or passing it counts; a stage under thrust only gains
# acceleration as its mass falls). A cutoff with recovering samples between it and the stall cannot
# be exact: withheld, with the bound stall start .. candidate in the reason.
STALL_WIN_S = next(w for w in range(1, 10) if THRUST_RATE_KMHS * (w - FLOOR_JITTER_S) > FLOOR_ROUND_KMH)


def _stall_reason(ev, d):
    if not _usable_track(ev, d):
        return None
    t = float(ev["t"])
    tv, vv = _shown(d)
    val = dict(zip(tv.tolist(), vv.tolist()))
    need = THRUST_RATE_KMHS * (STALL_WIN_S - FLOOR_JITTER_S) - FLOOR_ROUND_KMH
    for a in tv[(tv <= t - STALL_WIN_S)]:          # earliest stall first: the widest bound
        b = a + STALL_WIN_S
        if b not in val or val[b] - val[a] >= need:
            continue
        k = (tv >= a - SLOPE_WIN_S) & (tv <= a)
        if k.sum() < 3 or np.ptp(tv[k]) < SLOPE_WIN_S - 1e-9:
            continue
        r, c0 = np.polyfit(tv[k] - a, vv[k], 1)
        if r < THRUST_RATE_KMHS:
            continue
        j = (tv > b) & (tv <= t)
        back = vv[j] >= c0 + r * (tv[j] - a) - FLAT_RES_KMH
        if not back.any():
            return ("the displayed speed rises only %g km/h from %s to %s during the burn (pre-stall "
                    "trend %.0f km/h per s) and has not rejoined that trend, extrapolated across the "
                    "elapsed time, by the %s at %s (principle B: the samples between are recovering), "
                    "so the cutoff lies between %s and %s" % (val[b] - val[a], _tp(a), _tp(b), r,
                                                              NAMES.get(ev["key"], ev["key"]),
                                                              _tp(t), _tp(a), _tp(t)))
    return None


# ---- round 14, principle C (approved by Erik, 9:07 AM): the Starship booster and stack readout
# is one continuous signal through hot staging. After a booster MECO the stack readout holds a
# plateau (the booster's centre engines tail off, then the ship lights) until the identified ship
# ignition ramp (the stage_sep event, "ship acceleration recovery after booster MECO"). Plateau =
# the time from the candidate MECO to that ignition. Measured once on the real Starship runs only
# (the set holds ss13, ss14, ss15), before any grid run:
#   ss13 MECO T+139, ignition T+146: 7 s (5909 5940 5961 5966 5964 5962 5963 5969)
#   ss14 MECO T+141, ignition T+149: 8 s (6039 6074 6100 6111 6111 6108 6108 6111 6118)
#   ss15 MECO T+139, ignition T+145: 6 s (5845 5872 5883 5883 5877 5873 5874)
# Longest real plateau 8 s (ss14); limit = 8 + 2 s (one jitter second plus one display step),
# PLATEAU_MAX_S = 10, not changed afterwards. A longer plateau means the display held: the MECO is
# not exact and is bounded from the candidate to the plateau end (the true cutoff can only be
# later than a hold start). No identified ship ignition: withheld.
REAL_PLATEAU_S = 8.0
PLATEAU_MAX_S = REAL_PLATEAU_S + FLOOR_JITTER_S + 1.0


class _Interval(str):
    """A withheld reason that carries a bound interval [lo, hi] (s)."""
    def __new__(cls, text, lo, hi):
        o = str.__new__(cls, text)
        o.lo, o.hi = lo, hi
        return o


def _plateau_reason(ev, events, family):
    if family != "starship" or ev["key"] != "meco" or ev.get("vehicle") != "booster":
        return None
    t = float(ev["t"])
    ign = [float(e["t"]) for e in events if e.get("key") == "stage_sep" and e.get("vehicle") == "ship"
           and e.get("t") is not None and float(e["t"]) > t]
    if not ign:
        return ("no ship ignition is identified after the booster MECO at %s, so the stack readout "
                "plateau cannot be measured (principle C)" % _tp(t))
    p = min(ign) - t
    if p > PLATEAU_MAX_S:
        lo, hi = ev["t"], min(ign)
        hi = int(hi) if float(hi).is_integer() else hi
        return _Interval("the stack readout holds a plateau of %g s from the booster MECO at %s to "
                         "the ship ignition at %s, longer than the %g s limit (the longest real "
                         "plateau, %g s on ss14, plus one jitter second and one display step; "
                         "principle C): the display held, so the cutoff lies between %s and %s"
                         % (p, _tp(t), _tp(min(ign)), PLATEAU_MAX_S, REAL_PLATEAU_S, _tp(t),
                            _tp(min(ign))), lo, hi)
    return None


# ---- round 14, principle D (approved by Erik, 9:18 AM): velocity continuity across staging. Until
# separation the stack is one body, so the ship's steady ramp must start from the booster MECO speed
# plus what the plateau adds (tail-off and the ship's first thrust). The ramp: the R14-4 reference
# (physics._reference, the first SLOPE_WIN_S s window from CONT_SKIP_S s after the ignition that is
# not a catch-up ramp), on the read stack/ship samples, back-extrapolated to the identified ignition.
# Tolerance set once from the real Starship runs only, before any grid run:
#   ss13 MECO T+139 5909, ignition T+146 5969; window T+148..154 (5995 6011 6028 6046 6065 6083
#        6102), slope 17.93 km/h per s, back 5957.5, residual -11.5, plateau rise 60, excess 48.5
#   ss14 MECO T+141 6039, ignition T+149 6118; window T+151..157 (6145 6161 6178 6195 6213 6230
#        6247), slope 17.11, back 6110.0, residual -8.0, plateau rise 79, excess 71.0
#   ss15 MECO T+139 5845, ignition T+145 5874; window T+147..153 (5890 5903 5917 5931 5946 5961
#        5976), slope 14.39, back 5860.0, residual -14.0, plateau rise 29, excess 15.0
# Largest plateau rise allowed: 79 km/h (ss14). Tolerance: largest |residual| 14 + one display step
# (FLOOR_ROUND_KMH) + the flicker tolerance (STILL_V_KMH) = 17 km/h. Limit on back - MECO speed:
# 79 + 17 = 96 km/h. Above it the booster burned past the candidate: MECO withheld, bounded from
# the candidate to the ignition. No reference (every window a catch-up ramp, or too few samples):
# withheld.
REAL_PLATEAU_RISE_KMH = 79.0
REAL_BACK_RESID_KMH = 14.0
CONTINUITY_MAX_KMH = REAL_PLATEAU_RISE_KMH + REAL_BACK_RESID_KMH + FLOOR_ROUND_KMH + STILL_V_KMH


def _continuity_reason(ev, events, tracks, family):
    if family != "starship" or ev["key"] != "meco" or ev.get("vehicle") != "booster":
        return None
    t = float(ev["t"])
    ign = [float(e["t"]) for e in events if e.get("key") == "stage_sep" and e.get("vehicle") == "ship"
           and e.get("t") is not None and float(e["t"]) > t]
    d = (tracks or {}).get("ship")
    if not ign or d is None or "mt" not in d or "speed_kmh" not in d or "speed_status" not in d:
        return None                                  # principle C or the other rules decide
    ti = min(ign)
    mt = pd.to_numeric(d["mt"], errors="coerce").to_numpy(float)
    v = pd.to_numeric(d["speed_kmh"], errors="coerce").to_numpy(float)
    ok = (d["speed_status"].to_numpy(object).astype(str) == "read") & np.isfinite(mt) & np.isfinite(v)
    tv, vv = mt[ok], v[ok]
    o = np.argsort(tv, kind="stable")
    tv, vv = tv[o], vv[o]
    ia, ib = np.flatnonzero(tv == t), np.flatnonzero(tv == ti)
    lo, hi = ev["t"], (int(ti) if float(ti).is_integer() else ti)
    if not ia.size or not ib.size:
        return _Interval("the stack readout is not read at the booster MECO at %s or the ship ignition "
                         "at %s, so velocity continuity across staging cannot be checked "
                         "(principle D); the cutoff lies between %s and %s"
                         % (_tp(t), _tp(ti), _tp(t), _tp(ti)), lo, hi)
    kind, ref, s_ref, _ = _reference(tv, vv, int(ia[0]), int(ib[0]))
    if kind != "ok":
        return _Interval("no steady ship ramp after the ignition at %s to extrapolate back (every "
                         "window is a catch-up ramp or too few samples; principle D); the booster MECO "
                         "at %s lies between %s and %s" % (_tp(ti), _tp(t), _tp(t), _tp(ti)), lo, hi)
    ex = ref[1] - float(ev.get("value") if ev.get("value") is not None else vv[ia[0]])
    if ex > CONTINUITY_MAX_KMH:
        return _Interval("the ship's steady ramp (%.1f km/h per s from %s) extrapolates back to %.0f "
                         "km/h at the ignition at %s, %.0f km/h above the booster MECO speed, more than "
                         "the %g km/h allowed (largest real plateau rise plus fit residual, display "
                         "step and flicker; principle D): the booster burned past %s, so the cutoff "
                         "lies between %s and %s" % (ref[0], _tp(ti + s_ref), ref[1], _tp(ti), ex,
                                                     CONTINUITY_MAX_KMH, _tp(t), _tp(t), _tp(ti)),
                         lo, hi)
    return None


def _pg_reason(ev, d, family, before, after):
    """Round 9 (director, F2 freezeH): every transition except the Falcon overlay switch is
    decided from proper_g, which needs speed AND altitude (flight path angle). Read speed
    around the event is not enough: proper_g itself must cover the window without a gap,
    or a dropped or frozen altitude hides the change the detector looks for."""
    if ev["key"] == "stage_sep" and family == "falcon":
        return None
    if d is None or "proper_g" not in d or "mt" not in d:
        return "no proper g to support the event"
    mt = pd.to_numeric(d["mt"], errors="coerce").to_numpy(dtype=float)
    pg = pd.to_numeric(d["proper_g"], errors="coerce").to_numpy(dtype=float)
    times = np.unique(mt[np.isfinite(mt) & np.isfinite(pg)])
    return window_reason(times, ev["t"], before, after, what="proper g (speed and altitude)")


def _order_reasons(kept):
    """Return {id(event): reason} for kept events in violated order pairs (rule 4)."""
    out = {}
    for ka, kb in ORDER_PAIRS:
        for a in (e for e in kept if e["key"] == ka):
            for b in (e for e in kept if e["key"] == kb):
                if a["t"] < b["t"]:
                    continue
                r = ("event order not physical (%s at %s after %s at %s)"
                     % (NAMES[ka], _tp(a["t"]), NAMES[kb], _tp(b["t"])))
                out.setdefault(id(a), r)
                out.setdefault(id(b), r)
    return out


def _dep_reasons(kept, family):
    """Return {id(event): reason} for kept events whose dependency is gone."""
    out = {}
    for e in kept:
        r = _dep_reason(e, kept, family)
        if r:
            out[id(e)] = r
    return out


def _settle(kept, withheld, family):
    """Withhold order violations and orphaned dependents until nothing changes."""
    while True:
        drop = _order_reasons(kept) or _dep_reasons(kept, family)
        if not drop:
            return kept
        withheld.extend(_entry(e, drop[id(e)]) for e in kept if id(e) in drop)
        kept = [e for e in kept if id(e) not in drop]


def _gate_transitions(events, tracks, family, taint, withheld):
    """Apply rules 1 to 4 and 8 to liftoff and transitions; return kept list."""
    rank = {k: i for i, k in enumerate(ORDER)}
    kept = [e for e in events if e["key"] == "liftoff"]
    trans = [e for e in events
             if e["key"] != "liftoff" and e["key"] not in EXTREME_COL]
    for ev in sorted(trans, key=lambda e: rank.get(e["key"], len(ORDER))):
        reason = (_dep_reason(ev, kept, family)
                  or _transition_reason(ev, tracks, family, taint)
                  or _plateau_reason(ev, events, family)
                  or _continuity_reason(ev, events, tracks, family))
        if reason:
            entry = _entry(ev, reason)
            if isinstance(reason, _Interval):
                entry["bound_interval"] = [reason.lo, reason.hi]
            withheld.append(entry)
        else:
            kept.append(ev)
    return _settle(kept, withheld, family)


def _value_reason(ev, times, vals, m):
    """Rule 7a: the reported value is the read maximum and is read at t."""
    v = ev.get("value")
    at = vals[times == ev["t"]]
    if v is not None and abs(float(v) - m) <= VALUE_TOL and at.size and at.max() >= m:
        return None
    return ("reported value at %s is not the largest read value (%g at %s)"
            % (_tp(ev["t"]), round(m, 2), _tp(times[int(np.argmax(vals))])))


def _hole_reason(times, vals, m, rate, what):
    """Rule 7d: no gap in the read samples is long enough to hide a value above m."""
    for i in _gaps(times):
        a, b = times[i], times[i + 1]
        reach = (vals[i] + vals[i + 1] + rate * (b - a)) / 2.0
        if not reach <= m:
            return ("gap of %g s without read %s (%s..%g) could hide a higher value"
                    % (b - a, what, _tp(a), b))
    return None


def _last_supported(d):
    """(mission time, proper_g) of the last supported sample (see _last_proper_g), or (None, None)."""
    if d is None or "proper_g" not in d or "mt" not in d:
        return None, None
    d = d.sort_values("mt").reset_index(drop=True)
    ok = supported(d)
    if not ok.any():
        return None, None
    i = int(np.flatnonzero(ok)[-1])
    return float(d["mt"].iloc[i]), float(pd.to_numeric(d["proper_g"], errors="coerce").iloc[i])


def _last_proper_g(d):
    """Return the proper_g of the last SUPPORTED sample of the track by mission time, or None
    (round 10, N1): its smoothing windows are fully covered by genuine read samples, so neither
    a frozen run, a short still run that ends the data (a few copied strips) nor the one-sided
    fit at a gap or at the end of the data can show a stage as unpowered."""
    if d is None or "proper_g" not in d or "mt" not in d:
        return None
    d = d.sort_values("mt")
    pg = pd.to_numeric(d["proper_g"], errors="coerce").to_numpy(dtype=float)
    pg = pg[supported(d.reset_index(drop=True))]
    return float(pg[-1]) if pg.size else None


def _fall_reason(m, speeds, alts):
    """Rule 7e for peak_speed: an unpowered fall from the last state stays <= m."""
    if alts.size == 0:
        return "no read altitude at end of data to bound the speed of the fall"
    v_e, h_e = speeds[-1], max(alts[-1], 0.0)
    v_max = 3.6 * math.sqrt((v_e / 3.6) ** 2 + 2.0 * G_MAX * 1000.0 * h_e)
    if v_max > m:
        return ("data ends at %.1f km; an unpowered fall from there could reach "
                "%.0f km/h" % (h_e, v_max))
    return None


def _end_reason(key, d, m, speeds, alts):
    """Rule 7e: the end of data cannot hide a larger value."""
    t_s, pg = _last_supported(d)
    if pg is None:
        return "no proper acceleration to show the stage is unpowered at end of data"
    if pg > POWERED_G:
        return ("stage still under thrust at the last sample whose smoothing windows are covered "
                "by genuine read data (%s, %.2f g); the end of data cannot show it unpowered" % (_tp(t_s), pg))
    if key == "peak_speed":
        return _fall_reason(m, speeds, alts)
    if alts[-1] > m - APOGEE_DROP_KM:
        return ("data ends %.2f km below the largest read altitude, less than "
                "%g km" % (m - alts[-1], APOGEE_DROP_KM))
    return None


def _seco_before(ev, kept):
    """True if a kept SECO of the same vehicle is at or before a peak_speed event."""
    if ev["key"] != "peak_speed":
        return False
    return any(k["key"] == "seco" and k.get("vehicle") == ev.get("vehicle")
               and k["t"] <= ev["t"] for k in kept)


# round 10 (N4): the overlay can drift by up to 1.5 percent (README drift limit), so two read
# values within RIVAL_REL of each other cannot be ordered; a near-equal value far from the event
# means the time of the maximum is not determined
RIVAL_REL = 0.02


def _rival_reason(times, vals, m, t):
    """Rule 7f (round 10, N4): None if every read value within RIVAL_REL of the maximum m lies in
    the contiguous window (steps of at most GAP_S s) of such values around the event time t;
    else the reason naming the largest such value."""
    thr = (1.0 - RIVAL_REL) * m
    near = vals >= thr
    if not near.any():
        return None
    k = int(np.argmin(np.abs(times - t)))
    a = b = k
    while a > 0 and near[a - 1] and times[a] - times[a - 1] <= GAP_S:
        a -= 1
    while b < len(times) - 1 and near[b + 1] and times[b + 1] - times[b] <= GAP_S:
        b += 1
    out = np.flatnonzero(near)
    out = out[(out < a) | (out > b)]
    if not out.size:
        return None
    j = int(out[np.argmax(vals[out])])
    return ("a read value of %g at %s lies within %g percent of the maximum but outside its window "
            "(%s..%s): the overlay can drift by that much, so the time of the maximum is not "
            "determined" % (vals[j], _tp(times[j]), RIVAL_REL * 100, _tp(times[a]), _tp(times[b])))


def _excluded_reason(d, col, times, vals, m, rate, what):
    """Rule 7g (round 14, R14-1): an extreme is exact only if no excluded sample of the stage
    (status frozen, offset or recovering: a displayed value that is not evidence) could exceed
    it. A sample could exceed it if its displayed value lies within RIVAL_REL of the maximum (an
    offset or drift of that size is not excluded), or, for excluded samples before the first or
    after the last read sample (no read value bounds them on that side), if the read value at
    that edge plus the reach rate over the excluded time passes the maximum. Excluded samples
    between read samples are gaps of the read series and are judged by rule 7d."""
    status = STATUS_COL.get(col)
    if d is None or len(d) == 0 or status not in d or col not in d or "mt" not in d or not times.size:
        return None
    mt = pd.to_numeric(d["mt"], errors="coerce").to_numpy(float)
    v = pd.to_numeric(d[col], errors="coerce").to_numpy(float)
    st = d[status].to_numpy(object).astype(str)
    ex = np.isin(st, EXCLUDED_STATUS) & np.isfinite(mt) & np.isfinite(v)
    if not ex.any():
        return None
    near = ex & (v >= (1.0 - RIVAL_REL) * m)
    if near.any():
        j = int(np.flatnonzero(near)[np.argmax(v[near])])
        return ("an excluded %s value of %g at %s (status %s, not evidence) lies within %g percent of "
                "the maximum or above it, so the maximum is not determined" % (what, v[j], _tp(mt[j]), st[j],
                                                                               RIVAL_REL * 100))
    for side, sel, edge_t, edge_v in (("after", ex & (mt > times[-1]), times[-1], vals[-1]),
                                      ("before", ex & (mt < times[0]), times[0], vals[0])):
        if sel.any():
            far = float(mt[sel].max() if side == "after" else mt[sel].min())
            if not edge_v + rate * abs(far - edge_t) <= m:
                kinds = "/".join(sorted(set(st[sel])))
                return ("%d %s %s samples (%s..%s, not evidence) %s could hide a higher value"
                        % (int(sel.sum()), kinds, what, _tp(min(edge_t, far)), _tp(max(edge_t, far)),
                           "after the last read sample" if side == "after" else "before the first read sample"))
    return None


def _extreme_reason(ev, d, taint, kept, times, vals, m):
    """Return the first failing check of rule 7a to 7e, or None if exact."""
    key, t = ev["key"], ev["t"]
    what = COL_WORD[EXTREME_COL[key]]
    speeds = read_series(d, "speed_kmh")[1]
    alts = read_series(d, "alt_km")[1]
    rate = A_MAX_KMH_S
    if key == "apogee":
        rate = speeds.max() / 3600.0 if speeds.size else float("inf")
    after = 0 if _seco_before(ev, kept) else W
    return (_value_reason(ev, times, vals, m)
            or window_reason(times, t, W, after, what)
            or _taint_reason(taint, t - W, t + W, W)
            or _hole_reason(times, vals, m, rate, what)
            or _end_reason(key, d, m, speeds, alts)
            or _rival_reason(times, vals, m, t)
            or _excluded_reason(d, EXTREME_COL[key], times, vals, m, rate, what))


def _bound(ev, m, t_m, reason):
    """Return a lower-bound copy of an extreme event (rule 7)."""
    b = dict(ev)
    b["value"] = round(float(m), 2)
    b["t"] = int(t_m) if float(t_m).is_integer() else float(t_m)
    b["bound"] = "lower"
    b["label"] = str(ev.get("label", ev["key"])) + ", at least"
    b["bound_reason"] = reason
    b["method"] = (str(ev.get("method", "")) + "; LOWER BOUND: largest READ value "
                   "in the data; the true maximum and its time may lie in missing "
                   "data (" + reason + ")")
    return b


def _gate_extreme(ev, tracks, taint, kept):
    """Gate one extreme; return (event to keep or None, withheld entry or None)."""
    d = tracks.get(ev.get("vehicle"))
    times, vals = read_series(d, EXTREME_COL[ev["key"]])
    if times.size == 0:
        return None, _entry(ev, "no read samples")
    i = int(np.argmax(vals))
    m = float(vals[i])
    reason = _extreme_reason(ev, d, taint, kept, times, vals, m)
    if reason is None:
        return ev, None
    # director edit: a flat maximum keeps the detector's time (plateau middle) if it holds m
    at = vals[times == ev.get("t")]
    t_m = ev["t"] if at.size and float(at[0]) >= m else times[i]
    b = _bound(ev, m, t_m, reason)
    entry = _entry(ev, reason)
    entry["t"] = b["t"]
    entry["bound"] = "lower"
    return b, entry


def _expected(tracks, family):
    """Return (key, label, vehicle) of the events expected for the family (rule 6)."""
    if family == "starship":
        return [("meco", "MECO", "booster"),
                ("stage_sep", "Hot staging", "booster"),
                ("seco", "SECO", "ship")]
    out = [("meco", "MECO", "stage1"), ("max_q", "Max-Q", "stage1")]
    if "stage2" in tracks:
        out += [("stage_sep", "Stage separation", "stage2"),
                ("ses1", "SES-1", "stage2"),
                ("seco", "SECO", "stage2")]
    return out


def _missing(events, tracks, family, undecided, skip_missing):
    """Return withheld entries for expected events that were never detected."""
    have = {e["key"] for e in events} | set(skip_missing)
    return [{"key": k, "label": label, "t": None, "vehicle": veh,
             "reason": undecided.get(k, "not detected")}
            for k, label, veh in _expected(tracks, family) if k not in have]


def gate(events, tracks, family, taint=(), undecided=None, skip_missing=()):
    """-> (kept, withheld): kept sorted by t; withheld entries {key, label, t,
    vehicle, reason} (t None for not-detected events) plus "bound": "lower"
    for bounds."""
    taint = {int(s) for s in taint}
    undecided = undecided or {}
    withheld = []
    kept = _gate_transitions(events, tracks, family, taint, withheld)
    extremes = []
    for ev in (e for e in events if e["key"] in EXTREME_COL):
        keep, entry = _gate_extreme(ev, tracks, taint, kept)
        if keep is not None:
            extremes.append(keep)
        if entry is not None:
            withheld.append(entry)
    withheld += _missing(events, tracks, family, undecided, skip_missing)
    return sorted(kept + extremes, key=lambda e: e["t"]), withheld
