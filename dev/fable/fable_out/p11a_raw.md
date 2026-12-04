=== FILE: flightreplay/timebase.py ===
```python
"""Time base: map video seconds to mission seconds using the on-screen mission clock.

Mission time = video_t - offset. The clock sign glyph is rarely read, so the fit
uses the unsigned clock (clock_abs) and a mode search that is robust to misreads,
countdown strips and holds. fit_segments / apply_segments give a piecewise time
base (one offset per segment) that survives stream stalls and flags replays.
"""
import numpy as np
import pandas as pd

TOL_S = 1.5
BRACKET_S = 10           # unreadable clock needs a consistent reading this close on both sides
REPLAY_OVERLAP_S = 5     # mission time overlap with an earlier segment above this is a replay
UNUSABLE_FRAC = 0.10
REASONS = ("ok", "clock_mismatch", "unbracketed", "replay")


def _t_and_clock(readings):
    t = pd.to_numeric(readings["t"], errors="coerce").to_numpy(float)
    ca = pd.to_numeric(readings["clock_abs"], errors="coerce").to_numpy(float)
    return t, ca


def fit_offset(readings):
    """Return (offset, info) with mission_time = video_t - offset.

    Candidates t - clock_abs (assuming T+) are binned at 1 s; the mode is refined
    by the median of candidates within TOL_S of it. Countdown strips satisfy
    t + clock_abs ~ offset and are only counted (info["n_minus"]).
    """
    t, ca = _t_and_clock(readings)
    m = np.isfinite(t) & np.isfinite(ca)
    if not m.any():
        raise ValueError("no readable mission clock in any strip; cannot fit the time base")
    cand = t[m] - ca[m]
    vals, counts = np.unique(np.floor(cand + 0.5).astype(int), return_counts=True)
    k = int(np.argmax(counts))
    mode = float(vals[k])
    offset = float(np.median(cand[np.abs(cand - mode) <= TOL_S]))
    info = {
        "offset": offset,
        "mode": mode,
        "mode_count": int(counts[k]),
        "n_clock": int(m.sum()),
        "n_plus": int((np.abs(cand - offset) <= TOL_S).sum()),
        "n_minus": int((np.abs(t[m] + ca[m] - offset) <= TOL_S).sum()),
        "n_strips": int(len(readings)),
    }
    info["n_disagree"] = max(info["n_clock"] - info["n_plus"] - info["n_minus"], 0)
    return offset, info


def add_mission_time(readings, offset):
    """Copy of readings with mt = round(t - offset) (int, liftoff = 0) and clock_ok
    (unsigned clock within TOL_S of |t - offset|, or clock missing)."""
    r = readings.copy()
    t, ca = _t_and_clock(r)
    r["mt"] = np.round(t - offset).astype(int)
    r["clock_ok"] = ~np.isfinite(ca) | (np.abs(np.abs(t - offset) - ca) <= TOL_S)
    return r


# ---------------------------------------------------------------- piecewise time base

def _mode_offset(cand, tol):
    """fit_offset logic on a set of candidates: 1 s mode refined by the median near it."""
    vals, counts = np.unique(np.floor(cand + 0.5).astype(int), return_counts=True)
    mode = float(vals[int(np.argmax(counts))])
    return float(np.median(cand[np.abs(cand - mode) <= tol]))


def _consistent(t, ca, off, tol):
    """Unsigned clock agrees with |t - off| (T+ and countdown strips alike)."""
    with np.errstate(invalid="ignore"):
        return np.isfinite(ca) & (np.abs(np.abs(t - off) - ca) <= tol)


def _seg_index(t, segments):
    bounds = np.array([s["t0"] for s in segments[1:]], float)
    idx = np.searchsorted(bounds, t, side="right")
    return idx, np.array([s["offset"] for s in segments], float)[idx]


def _classify(t, ca, segments, tol, bracket_s):
    """(offset per strip, reason per strip) for the given segments."""
    idx, off = _seg_index(t, segments)
    has = np.isfinite(ca)
    cons = _consistent(t, ca, off, tol)
    reason = np.where(has & ~cons, "clock_mismatch", "ok").astype(object)
    for k, s in enumerate(segments):
        in_k = idx == k
        sub = np.flatnonzero(in_k & ~has)
        tc, x = np.sort(t[in_k & cons]), t[sub]
        br = np.zeros(len(x), bool)
        if len(tc) and len(x):
            i = np.searchsorted(tc, x)
            with np.errstate(invalid="ignore"):
                before = (i > 0) & (x - tc[np.maximum(i - 1, 0)] <= bracket_s)
                after = (i < len(tc)) & (tc[np.minimum(i, len(tc) - 1)] - x <= bracket_s)
            br = before & after
        reason[sub[~br]] = "unbracketed"
        if s.get("replay"):
            reason[in_k] = "replay"
    return off, reason


def fit_segments(readings, tol=TOL_S, min_run=5):
    """Piecewise time base. Returns (segments, info).

    Each segment is {"t0", "t1", "offset", "n_clock", "n_mismatch"} plus "mt0", "mt1"
    (mission time range of its consistent clock readings) and "replay". A new segment
    needs min_run consecutive clock readings agreeing on a different offset; isolated
    disagreeing readings stay in the current segment as mismatches."""
    t, ca = _t_and_clock(readings)
    m = np.isfinite(t) & np.isfinite(ca)
    if not m.any():
        raise ValueError("no readable mission clock in any strip; cannot fit the time base")
    order = np.argsort(t[m], kind="stable")
    tc, cc = t[m][order], ca[m][order]
    cand = tc - cc
    cur, starts, offs, pend = None, [], [], []
    for k in range(len(tc)):
        if cur is not None and abs(abs(tc[k] - cur) - cc[k]) <= tol:
            pend = []                                  # agrees with the current segment
            continue
        if pend and abs(cand[k] - float(np.median(cand[pend]))) <= tol:
            pend.append(k)
        else:
            pend = [k]
        if len(pend) < min_run:
            continue
        new = _mode_offset(cand[pend], tol)
        if cur is not None and abs(new - cur) <= tol:
            continue
        starts.append(float(tc[pend[0]]))
        offs.append(new)
        cur, pend = new, []
    fallback = cur is None
    if fallback:                                       # no consistent run: global mode
        starts, offs = [float(tc[0])], [_mode_offset(cand, tol)]

    segs = [{"t0": s, "offset": float(o)} for s, o in zip(starts, offs)]
    idx, off = _seg_index(t, segs)
    has, cons = np.isfinite(ca), _consistent(t, ca, off, tol)
    for k, s in enumerate(segs):
        in_k = (idx == k) & np.isfinite(t)
        tk, mk = t[in_k], np.round(t[in_k & cons] - s["offset"])
        s.update({"t0": float(tk.min()), "t1": float(tk.max()),
                  "n_clock": int((in_k & has).sum()),
                  "n_mismatch": int((in_k & has & ~cons).sum()),
                  "mt0": int(mk.min()) if len(mk) else None,
                  "mt1": int(mk.max()) if len(mk) else None})
        s["replay"] = bool(s["mt0"] is not None and any(
            e["mt0"] is not None
            and min(s["mt1"], e["mt1"]) - max(s["mt0"], e["mt0"]) > REPLAY_OVERLAP_S
            for e in segs[:k]))
    segs[0]["t0"] = float(np.nanmin(t))

    _, reason = _classify(t, ca, segs, tol, BRACKET_S)
    counts = {k: int((reason == k).sum()) for k in REASONS}
    n = int(len(t))
    warns = []
    for a, b in zip(segs[:-1], segs[1:]):
        warns.append(f"stream gap or stall: mission clock offset changed by "
                     f"{b['offset'] - a['offset']:+.0f} s at video t {b['t0']:.0f}")
    for s in segs:
        if s["replay"]:
            warns.append(f"replay: video t {s['t0']:.0f} to {s['t1']:.0f} repeats mission time "
                         f"{s['mt0']} to {s['mt1']} s already covered earlier; "
                         "these strips are not used")
    bad = counts["clock_mismatch"] + counts["unbracketed"]
    if n and bad / n > UNUSABLE_FRAC:
        warns.append(f"{bad} of {n} strips ({100.0 * bad / n:.0f} percent) have a mission clock "
                     "that disagrees with the time base or is unreadable without consistent "
                     "readings close by; they are not used")
    if fallback:
        warns.append(f"no readable clock run: fewer than {min_run} consecutive agreeing mission "
                     "clock readings; the time base uses the most common offset only")
    n_noclock = int((~has).sum())
    if n and n_noclock / n > 0.5:
        warns.append(f"no readable clock in {n_noclock} of {n} strips")
    with np.errstate(invalid="ignore"):
        fl = np.round(t - off) >= 0
    frac_fl = float((reason[fl] != "ok").mean()) if fl.any() else 0.0
    high = frac_fl > UNUSABLE_FRAC or any(s["replay"] for s in segs)
    if frac_fl > UNUSABLE_FRAC:
        warns.append(f"{100.0 * frac_fl:.0f} percent of in-flight strips cannot be placed on "
                     "the time base and are not used")
    info = {"offset": segs[0]["offset"], "n_strips": n, "n_clock": int(m.sum()),
            "n_segments": len(segs), "fallback_mode": bool(fallback), "reason_counts": counts,
            "in_flight_unusable_frac": round(frac_fl, 4), "warnings": warns,
            "severity": "high" if high else ("warn" if warns else "ok")}
    return segs, info


def apply_segments(readings, segments, bracket_s=BRACKET_S):
    """Copy of readings with mt (int), clock_ok (bool) and tb_reason: "ok",
    "clock_mismatch", "unbracketed" or "replay". clock_ok is True only for "ok"."""
    if not segments:
        raise ValueError("no time base segments; cannot assign mission time")
    r = readings.copy()
    t, ca = _t_and_clock(r)
    off, reason = _classify(t, ca, list(segments), TOL_S, bracket_s)
    r["mt"] = np.round(t - off).astype(int)
    r["clock_ok"] = np.array([x == "ok" for x in reason], bool)
    r["tb_reason"] = [str(x) for x in reason]
    return r
```

=== FILE: flightreplay/vehicles.py ===
```python
"""Vehicle family detection and per-vehicle raw tracks from overlay slot readings.

Input is the readings frame from readings.assemble() after timebase.add_mission_time().
Each track has columns mt, speed_kmh, alt_km, g_overlay, source_slot and carries
df.attrs["stage_sep"] (mission second of the overlay switch to two vehicles, or None).

source_slot "stack" marks rows copied from the combined-vehicle readout into a
track before that vehicle has its own readout. The pipeline keeps such rows in
the booster (Starship) and stage2 (Falcon) tracks only up to MECO + 3 s.
"""
import re

import numpy as np
import pandas as pd

FAMILY_TRACKS = {"falcon": ("stage1", "stage2"), "starship": ("booster", "ship")}
FIRST_STAGE_MAX_KMH = {"starship": 10000.0, "falcon": 12000.0}   # family sanity check
SHIP_CONTINUITY = 0.06   # Starship layout (c): L reading is the ship if within 6 percent
CONFIRM_WINDOW_S = 5     # separation condition must recur within this many seconds
STACK_SLOT = "stack"     # source_slot value of copied combined-vehicle rows
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
_INT_RE = re.compile(r"\d+")


def parse_number(s):
    """Float from a digit string like '1234' or '12.3'; NaN for anything else."""
    if isinstance(s, bool):
        return np.nan
    if isinstance(s, (int, float, np.integer, np.floating)):
        x = float(s)
        return x if np.isfinite(x) else np.nan
    if isinstance(s, str) and _NUM_RE.fullmatch(s.strip()):
        return float(s.strip())
    return np.nan


def _is_int(s):
    if isinstance(s, str):
        return bool(_INT_RE.fullmatch(s.strip()))
    return isinstance(s, (int, np.integer)) and not isinstance(s, bool)


def _nums(d, col):
    return np.array([parse_number(x) for x in d[col]], float)


def _prep(r):
    if "mt" not in r:
        raise ValueError("readings have no 'mt' column; run timebase.add_mission_time first")
    d = r[r["mt"] >= 0].sort_values("mt", kind="stable")
    return d.drop_duplicates("mt", keep="first").reset_index(drop=True)


def _first_confirmed(mt, cond):
    """First mt where cond holds and holds again within CONFIRM_WINDOW_S seconds."""
    idx = np.flatnonzero(cond)
    for a, b in zip(idx[:-1], idx[1:]):
        if mt[b] - mt[a] <= CONFIRM_WINDOW_S:
            return int(mt[a])
    return None


def _frame(mt, speed, alt, g, slot, sep):
    df = pd.DataFrame({"mt": mt, "speed_kmh": speed, "alt_km": alt, "g_overlay": g,
                       "source_slot": slot})
    keep = df[["speed_kmh", "alt_km", "g_overlay"]].notna().any(axis=1)
    df = df[keep].drop_duplicates("mt", keep="first").reset_index(drop=True)
    df.attrs["stage_sep"] = sep
    return df


def detect_family(r):
    """'starship' or 'falcon' from the first 60 s after liftoff (needs column mt)."""
    w = r[(r["mt"] >= 0) & (r["mt"] <= 60)]
    l1, l2, r1, r2 = (_nums(w, s) for s in ("L1", "L2", "R1", "R2"))
    n_star = int((np.isfinite(r1) & np.isfinite(r2) & ~np.isfinite(l1)).sum())
    n_falc = int((np.isfinite(l1) & np.isfinite(l2)).sum())
    if n_star == 0 and n_falc == 0:
        raise ValueError("cannot detect vehicle family: no gauge readings in T+0..60 s; "
                         "pass family explicitly")
    return "starship" if n_star > n_falc else "falcon"


def family_warnings(family, readings=None, tracks=None):
    """Plain-English warnings when the family looks wrong.

    readings (optional, with mt): the overlay layout is compared with the family.
    tracks (optional, dict of cleaned tracks): the first-stage peak speed is checked
    against FIRST_STAGE_MAX_KMH. Any warning returned means severity "high"."""
    out = []
    if readings is not None:
        try:
            seen = detect_family(readings)
        except (ValueError, KeyError):
            seen = None
        if seen is not None and seen != family:
            out.append(f"family '{family}' requested but the overlay layout looks like "
                       f"{seen.capitalize()}")
    first = FAMILY_TRACKS[family][0]
    d = (tracks or {}).get(first)
    if d is not None and "speed_kmh" in d:
        v = pd.to_numeric(d["speed_kmh"], errors="coerce").to_numpy(float)
        lim = FIRST_STAGE_MAX_KMH[family]
        if np.isfinite(v).any() and float(np.nanmax(v)) > lim:
            out.append(f"{family.capitalize()} {first} track reaches {float(np.nanmax(v)):.0f} "
                       f"km/h, above the {lim:.0f} km/h expected for a first stage; the "
                       "vehicle family or the track assignment is probably wrong")
    return out


def _falcon(d):
    mt = d["mt"].to_numpy(int)
    l1, l2, r1, r2 = (_nums(d, s) for s in ("L1", "L2", "R1", "R2"))
    cin = d["cinema"].to_numpy(bool)
    r1_int = np.array([_is_int(x) for x in d["R1"]], bool)
    r2_pres = d["R2_present"].to_numpy(bool)
    sep = _first_confirmed(mt, r1_int & r2_pres & ~cin)
    after = (mt >= sep) if sep is not None else np.zeros(len(d), bool)
    nan = np.full(len(d), np.nan)
    stack = ~cin
    # overlay G: one decimal, below 10, only before separation
    g = np.where(stack & ~after & ~r1_int & np.isfinite(r1) & (r1 < 10), r1, nan)
    s1 = _frame(mt, np.where(stack, l1, nan), np.where(stack, l2, nan), g,
                np.full(len(d), "L", object), sep)
    out = {"stage1": s1}
    c2, r2m = cin & after, stack & after
    v2 = np.where(c2, l1, np.where(r2m, r1, np.where(stack, l1, nan)))
    h2 = np.where(c2, r1, np.where(r2m, r2, np.where(stack, l2, nan)))
    slot2 = np.where(c2, "cinema", np.where(r2m, "R", STACK_SLOT)).astype(object)
    own2 = (c2 | r2m) & (np.isfinite(v2) | np.isfinite(h2))
    if own2.any():                                # no own stage 2 readings: no stage2 track
        out["stage2"] = _frame(mt, v2, h2, g, slot2, sep)
    return out


def _starship(d):
    mt = d["mt"].to_numpy(int)
    l1, l2, r1, r2 = (_nums(d, s) for s in ("L1", "L2", "R1", "R2"))
    ln, rn = np.isfinite(l1), np.isfinite(r1)
    sep = _first_confirmed(mt, ln & rn)
    n = len(d)
    bv, bh, sv, sh = (np.full(n, np.nan) for _ in range(4))
    bs, ss = np.full(n, None, object), np.full(n, None, object)
    last_ship = np.nan
    for i in range(n):
        if sep is None or mt[i] < sep:            # layout (a): stack on R1/R2
            if rn[i] or np.isfinite(r2[i]):
                bv[i] = sv[i] = r1[i]
                bh[i] = sh[i] = r2[i]
                bs[i] = ss[i] = STACK_SLOT
                if rn[i]:
                    last_ship = r1[i]
        elif rn[i]:                               # layout (b): ship speed on R1, booster on L
            sv[i], ss[i], last_ship = r1[i], "R", r1[i]
            if ln[i] or np.isfinite(l2[i]):
                bv[i], bh[i], bs[i] = l1[i], l2[i], "L"
        elif ln[i]:                               # layout (c) or R1 unread: continuity test
            if np.isfinite(last_ship) and abs(l1[i] - last_ship) <= SHIP_CONTINUITY * last_ship:
                sv[i], sh[i], ss[i], last_ship = l1[i], l2[i], "L", l1[i]
            else:
                bv[i], bh[i], bs[i] = l1[i], l2[i], "L"
    nan = np.full(n, np.nan)
    return {"booster": _frame(mt, bv, bh, nan, bs, sep), "ship": _frame(mt, sv, sh, nan, ss, sep)}


def build_tracks(r, family):
    """Dict of raw tracks: Falcon -> stage1 and (only if stage 2 has own readings)
    stage2; Starship -> booster, ship.

    Rows copied from the combined-vehicle readout carry source_slot "stack"
    (Falcon stage2 before the overlay switch; Starship booster and ship before
    the booster readout appears). Only mt >= 0 is used; duplicate mt keep the
    first strip."""
    if family not in FAMILY_TRACKS:
        raise ValueError("family must be 'falcon' or 'starship'")
    d = _prep(r)
    return _falcon(d) if family == "falcon" else _starship(d)
```

=== FILE: flightreplay/pipeline.py ===
```python
"""End-to-end pipeline: video (or strips) -> telemetry.csv, telemetry.json, chart.png."""
import json
import math
import re
import shutil
import subprocess
import tempfile
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from .charts import proof_chart
from .glyphs import read_strips
from .physics import (apply_boostback, MECO_FALLBACK_LIMIT_S, STACK_KEEP_S, clean_track, derived, events,
                      fill_altitude_model, find_meco, ground_track)
from .readings import assemble
from .timebase import BRACKET_S, add_mission_time, apply_segments, fit_offset, fit_segments
from .vehicles import FAMILY_TRACKS, build_tracks, detect_family, family_warnings

TOOL = "flightreplay 0.1.0"
DROP_CLOCK_MISMATCH = True   # drop strips that cannot be placed on the time base
G_STATUS_MIN, G_STATUS_MAX = -2.0, 10.0
SITES = {"slc4e": ("SLC-4E, Vandenberg", 34.632, -120.611),
         "slc40": ("SLC-40, Cape Canaveral", 28.5619, -80.5772),
         "lc39a": ("LC-39A, Kennedy", 28.6082, -80.6041),
         "starbase": ("Starbase Pad, Texas", 25.9960, -97.1550)}
ASSUMPTIONS = [
    "Overlay speed is treated as Earth-relative speed magnitude in km/h; overlay altitude in km.",
    "Time base: mission time = video time - offset, with one offset per segment (piecewise). A "
    "new segment starts only when at least 5 consecutive mission clock readings agree on a "
    "different offset (stream gap or stall); isolated disagreeing readings are misreads and "
    "are not used. A strip with an unreadable clock is used only if a consistent clock reading "
    f"exists within {BRACKET_S} s before and after it in the same segment. A segment whose "
    "mission time range overlaps an earlier segment by more than 5 s is a replay and is not used.",
    "Dynamic pressure uses US Standard Atmosphere 1976 density (zero above 86 km) and no wind.",
    "accel_g is the kinematic along-track acceleration d(speed)/dt (Savitzky-Golay, 7 s window).",
    "proper_g = accel_g + (g_local/g0)*sin(gamma), g_local = g0*(R/(R+h))^2: the acceleration an "
    "accelerometer would read along the velocity vector; lateral components are not observable.",
    "gamma (flight path angle) = asin((dh/dt)/v) from smoothed altitude rate; set to 90 deg below "
    "180 km/h in the first 60 s; undefined at very low speed later.",
    "Model fill: dh/dt = v sin(gamma), v = overlay speed (Earth-relative, km/h), gamma a smooth "
    "quadratic in time matched to the measured flight path angle before and after the gap and to "
    "the altitude readings at both ends. Not a measurement. Used for altitude gaps longer than "
    "5 s (alt_status 'model'); if gamma after the gap is not measurable, gamma is linear in "
    "time; trailing gaps hold gamma for at most 30 s.",
    "Inside a modelled altitude gap, speed holes of at most 30 s each and 40 percent in total "
    "are bridged linearly for the integration only (fills[].speed_interp_s); the speed column "
    "itself is not filled.",
    "Downrange integrates horizontal speed sqrt(v^2 - (dh/dt)^2) projected to the surface, "
    "spherical Earth R = 6371 km.",
    "Ground track is a great circle from the launch site along a fixed initial azimuth (no "
    "steering, no Earth rotation correction); approximate only.",
    "downrange_km, lat and lon are always derived, never read from the overlay. track_status is "
    "'derived' normally and 'model' on spans where they depend on a modelled altitude "
    "(alt_status 'model') or on an assumed boostback reversal (from boostback start to end, "
    "for both the detected burn and the readout-gap case). Values after such a span carry its "
    "accumulated error.",
    "g_status: 'read' where the overlay G value is finite and within -2 to 10 g, 'dropped' where "
    "a value outside that range was removed, 'absent' where the overlay shows no G value.",
    "Gaps up to 5 s in speed or altitude are PCHIP-interpolated (status 'filled').",
    "Cleaning assumes no real along-track acceleration above 6 g and no altitude rate above the "
    "speed: readings are accepted only if consistent with the last accepted reading (tolerance "
    "growing with the time gap), must agree with a local quadratic fitted to neighbours within "
    "6 s (speed 40 km/h or 0.5 percent, altitude 0.4 km or 0.6 percent, plus 3 robust sigma, "
    "x3 near acceleration kinks), and frozen readouts are rejected. Rejects have status "
    "'dropped'.",
    "Before a vehicle has its own readout its track holds the combined-stack readings "
    "(source_slot 'stack'). The Starship booster and Falcon stage 2 tracks keep them only up to "
    "MECO + 3 s; the Starship ship and Falcon stage 1 tracks keep them throughout.",
    "MECO is the first sustained drop of first-stage proper_g from above 1.2 to below 0.6 at or "
    "after T+90 s, so later burn cutoffs (boostback, entry) are not taken for MECO.",
    "Starship hot staging is the time the ship proper_g recovers above 0.6 after booster MECO. "
    "Falcon stage_sep is the overlay switch to the stage 2 view, not the physical separation; "
    "ses1 is the first sustained stage 2 proper_g above 0.6 after MECO + 3 s.",
    "SECO needs at least 5 s below 0.25 g after the last sustained thrust, or at least 3 s if "
    "the data ends there.",
    "Max Q: dynamic pressure is flat near its peak (within 1 percent for 2 to 9 s) and its "
    "argmax sits on the 11 km kink of the standard atmosphere, so the argmax time is "
    "ill-defined. The Max Q time is the midpoint of the contiguous window around the peak where "
    "q is at least 99 percent of the peak (event field 'window'); the value is the peak q. Only "
    "samples whose speed and altitude are read or filled are used.",
    "Boostback (director addition): the overlay gives only the speed magnitude, so downrange keeps "
    "growing through a boostback. A first stage burn of more than 1 g in magnitude starting 5 to "
    "120 s after MECO is taken as a boostback, and the horizontal speed is integrated with a "
    "negative sign after the speed minimum inside it. If the burn is hidden in a readout gap "
    "(Starship), the reversal is assumed linear across the gap. Approximate.",
]
_NUM_COLS = (("speed_kmh", 1), ("alt_km", 2), ("accel_g", 3), ("proper_g", 3), ("g_overlay", 3),
             ("gamma_deg", 2), ("q_kpa", 2), ("downrange_km", 2), ("lat", 5), ("lon", 5))


def probe_size(video):
    """(width, height) of the first video stream via ffprobe."""
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height", "-of", "csv=p=0:s=x", str(video)],
                       capture_output=True, text=True)
    m = re.search(r"(\d+)x(\d+)", p.stdout)
    if p.returncode != 0 or not m:
        raise RuntimeError(f"ffprobe failed for {video}: {p.stderr.strip() or p.stdout.strip()}")
    return int(m.group(1)), int(m.group(2))


def make_strips(video, strips_dir, t0=None, t1=None):
    """Extract the bottom 19.4 percent of each frame at 1 fps as NNNNN.png
    (NNNNN = video second). Returns the number of strips written."""
    w, h = probe_size(video)
    ch = round(h * 210 / 1080)
    t0 = int(t0 or 0)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-ss", str(t0)]
    if t1 is not None:
        if int(t1) <= t0:
            raise ValueError("t1 must be greater than t0")
        cmd += ["-t", str(int(t1) - t0)]
    Path(strips_dir).mkdir(parents=True, exist_ok=True)
    cmd += ["-i", str(video), "-vf", f"fps=1,crop={w}:{ch}:0:{h - ch}",
            "-start_number", str(t0), str(Path(strips_dir) / "%05d.png")]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {' '.join(cmd)}\n{p.stderr.strip()}")
    return len(list(Path(strips_dir).glob("*.png")))


def resolve_site(site):
    """Site dict {name, lat, lon} from a SITES key or a 'lat,lon' string; None passes through."""
    if site is None:
        return None
    key = str(site).strip().lower()
    if key in SITES:
        name, lat, lon = SITES[key]
        return {"name": name, "lat": lat, "lon": lon}
    try:
        lat, lon = (float(x) for x in key.split(","))
    except ValueError:
        raise ValueError(f"site must be one of {sorted(SITES)} or 'lat,lon', got {site!r}") from None
    if not (math.isfinite(lat) and math.isfinite(lon) and -90.0 <= lat <= 90.0
            and -180.0 <= lon <= 180.0):
        raise ValueError(f"site 'lat,lon' needs finite lat in [-90, 90] and lon in [-180, 180], "
                         f"got {site!r}")
    return {"name": f"{lat:.4f},{lon:.4f}", "lat": lat, "lon": lon}


def _num_list(s, nd):
    x = pd.to_numeric(s, errors="coerce").to_numpy(float)
    return [round(float(a), nd) if np.isfinite(a) else None for a in x]


def _vehicle_json(d):
    v = {"t": [int(a) for a in d["mt"]]}
    for col, nd in _NUM_COLS[:2]:
        v[col] = _num_list(d[col], nd)
    v["alt_status"] = [str(a) for a in d["alt_status"]]
    v["speed_status"] = [str(a) for a in d["speed_status"]]
    for col, nd in _NUM_COLS[2:]:
        v[col] = _num_list(d[col], nd)
    for col in ("g_status", "track_status"):
        if col in d:
            v[col] = [str(a) for a in d[col]]
    return v


def _is_stack(tr):
    if "source_slot" not in tr:
        return np.zeros(len(tr), bool)
    return (tr["source_slot"] == "stack").to_numpy(bool)


def _subset(tr, mask):
    out = tr[mask].reset_index(drop=True)
    out.attrs = dict(tr.attrs)
    return out


def _process(tr, kind):
    """clean -> altitude model fill -> derived for one raw track. Returns (df, fills)."""
    d, fl = fill_altitude_model(clean_track(tr, kind))
    return derived(d), fl


def add_g_status(d):
    """Add g_status next to g_overlay (in place): read, dropped (value outside
    -2..10 g, g_overlay set to NaN) or absent. Returns d."""
    if "g_overlay" not in d:
        d["g_overlay"] = np.nan
    g = pd.to_numeric(d["g_overlay"], errors="coerce").to_numpy(float)
    fin = np.isfinite(g)
    with np.errstate(invalid="ignore"):
        good = fin & (g >= G_STATUS_MIN) & (g <= G_STATUS_MAX)
    d["g_overlay"] = np.where(good, g, np.nan)
    st = np.where(good, "read", np.where(fin, "dropped", "absent")).astype(object)
    if "g_status" in d:
        d["g_status"] = st
    else:
        d.insert(list(d.columns).index("g_overlay") + 1, "g_status", st)
    return d


def add_track_status(d, boostback=None):
    """Add track_status for downrange_km, lat and lon (in place): 'model' where the
    altitude is modelled or inside the assumed boostback reversal, else 'derived'."""
    st = np.full(len(d), "derived", object)
    if "alt_status" in d:
        st[d["alt_status"].to_numpy(object).astype(str) == "model"] = "model"
    if boostback:
        mt = d["mt"].to_numpy(float)
        st[(mt >= boostback["t_start"]) & (mt <= boostback["t_end"])] = "model"
    d["track_status"] = st
    return d


def detect_stack_meco(raw, fam):
    """MECO mission second from the first-stage raw track, or None.

    Starship: only the combined-stack rows of the booster track are used (after
    hot staging those rows are the ship, so the booster readout that appears
    later cannot fake a speed drop). Falcon: the whole stage1 track."""
    first = FAMILY_TRACKS[fam][0]
    tr = raw.get(first)
    if tr is None or tr.empty:
        return None
    st = _is_stack(tr)
    det_raw = _subset(tr, st) if st.any() else tr
    sep = tr.attrs.get("stage_sep")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        det, _ = _process(det_raw, first)
    return find_meco(det, sep + 10 if sep is not None else MECO_FALLBACK_LIMIT_S)


def process_tracks(raw, fam, site_d=None, az=None):
    """Clean, fill and derive all raw tracks of one flight.

    Detects MECO on the stack readings first, then removes copied stack rows
    later than MECO + STACK_KEEP_S from the track that only borrows them
    (Starship booster, Falcon stage2). Returns (vehicles, fills, info)."""
    first, second = FAMILY_TRACKS[fam]
    trim_name = first if fam == "starship" else second
    meco_t = detect_stack_meco(raw, fam)
    info = {"meco_t": meco_t, "stack_trim_track": trim_name, "stack_rows_removed": 0,
            "clean_stats": {}}
    vehicles, fills, sep = {}, [], None
    for vname, tr in raw.items():
        sep = tr.attrs.get("stage_sep", sep)
        if vname == trim_name:
            st = _is_stack(tr)
            if st.any() and meco_t is None:
                warnings.warn(f"MECO not found; track '{vname}' keeps all copied stack rows")
            elif st.any():
                cut = st & (tr["mt"].to_numpy() > meco_t + STACK_KEEP_S)
                info["stack_rows_removed"] = int(cut.sum())
                tr = _subset(tr, ~cut)
        if tr.empty:
            warnings.warn(f"track '{vname}' has no readings; skipped")
            continue
        tr.attrs["meco_t"] = meco_t
        d, fl = _process(tr, vname)
        add_g_status(d)
        bb = None
        if vname == first:
            d = apply_boostback(d, meco_t)
            bb = d.attrs.get("boostback")
            info.setdefault("boostback", {})[vname] = bb
        if site_d is not None and az is not None:
            d["lat"], d["lon"] = ground_track(d["downrange_km"].to_numpy(float),
                                              site_d["lat"], site_d["lon"], az)
        else:
            d["lat"], d["lon"] = np.nan, np.nan
        add_track_status(d, bb)
        fills += [{"vehicle": vname, **f} for f in fl]
        info["clean_stats"][vname] = d.attrs.get("clean_stats")
        vehicles[vname] = d
    info["stage_sep_s"] = sep
    return vehicles, fills, info


def read_glyphs_csv(path):
    """Load a glyphs.csv written by run() with the same dtypes read_strips returns."""
    return pd.read_csv(path, dtype={"text": "string", "kind": "string"})


def _reason_counts(frame):
    return {str(k): int(v) for k, v in frame["tb_reason"].value_counts().items()}


def run(video=None, strips_dir=None, *, out_dir, t0=None, t1=None, family="auto", name=None,
        title=None, site=None, azimuth=None, keep_strips=False, glyphs_csv=None):
    """Run the full pipeline and return the telemetry.json dict.

    Give exactly one of video, strips_dir or glyphs_csv (a glyphs.csv written by an
    earlier run: the per-strip glyph readings, which reproduce every later step
    without the footage). t0/t1 are video seconds (whole video
    if None; with strips_dir they filter strips by time). Writes telemetry.csv,
    telemetry.json and chart.png, plus readings.csv and debug.json, into out_dir.
    doc["warnings"] and doc["meta"]["timebase"]["severity"] report data problems."""
    if sum(x is not None for x in (video, strips_dir, glyphs_csv)) != 1:
        raise ValueError("give exactly one of video, strips_dir or glyphs_csv")
    if family not in ("auto", "falcon", "starship"):
        raise ValueError("family must be 'auto', 'falcon' or 'starship'")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    site_d = resolve_site(site)
    az = float(azimuth) if azimuth is not None else None
    src = video if video is not None else (strips_dir if strips_dir is not None else glyphs_csv)
    name = name or (Path(src).stem if video is not None or glyphs_csv is not None else Path(src).name)
    title = title or name
    tmp = None
    try:
        if glyphs_csv is not None:
            groups = read_glyphs_csv(glyphs_csv)
            n_strips = int(groups["t"].nunique()) if len(groups) else 0
        elif video is not None:
            tmp = Path(tempfile.mkdtemp(prefix="strips_", dir=out))
            make_strips(video, tmp, t0, t1)
            bar_dir = tmp
        else:
            bar_dir = Path(strips_dir)
        if glyphs_csv is None:
            n_strips = len(list(bar_dir.glob("*.png")))
            groups = read_strips(str(bar_dir))
    finally:
        if tmp is not None and not keep_strips:
            shutil.rmtree(tmp, ignore_errors=True)
    if groups is None or len(groups) == 0:
        raise RuntimeError(f"no glyph groups read from {n_strips} strips")
    if glyphs_csv is None:
        groups.to_csv(out / "glyphs.csv", index=False)
    readings = assemble(groups)
    if t0 is not None:
        readings = readings[readings["t"] >= int(t0)]
    if t1 is not None:
        readings = readings[readings["t"] <= int(t1)]
    segments, tb = fit_segments(readings)
    offset = segments[0]["offset"]
    r = apply_segments(readings, segments)
    r.to_csv(out / "readings.csv", index=False)
    flight = r[r["mt"] >= 0]
    n_mismatch = int((~flight["clock_ok"]).sum())
    reason_counts = {"all_strips": _reason_counts(r), "in_flight": _reason_counts(flight)}
    if DROP_CLOCK_MISMATCH:
        flight = flight[flight["clock_ok"]]
    else:
        flight = flight[flight["tb_reason"] != "replay"]
    fam = detect_family(flight) if family == "auto" else family
    warns, severity = list(tb["warnings"]), tb["severity"]
    fam_warns = family_warnings(fam, readings=flight) if family != "auto" else []
    raw = build_tracks(flight, fam)

    vehicles, fills, info = process_tracks(raw, fam, site_d, az)
    if not vehicles:
        raise RuntimeError("no vehicle track could be built from the readings")
    fam_warns += family_warnings(fam, tracks=vehicles)
    if fam_warns:
        warns += fam_warns
        severity = "high"
    ev = events(vehicles, fam)
    for vname, bb in (info.get("boostback") or {}).items():
        if bb and bb.get("kind") == "burn":
            d = vehicles[vname]
            for key, label, t in (("boostback_start", "Boostback start", bb["t_start"]),
                                  ("boostback_end", "Boostback end", bb["t_end"])):
                row = d[d["mt"] == t]
                val = float(row["speed_kmh"].iloc[0]) if len(row) and np.isfinite(row["speed_kmh"].iloc[0]) else None
                ev.append({"key": key, "label": label, "t": int(t), "value": val, "vehicle": vname,
                           "method": "sustained proper_g above 1.0 g between MECO + 5 s and MECO + 120 s; value km/h"})
    ev.sort(key=lambda e: e["t"])

    csv = pd.concat([d.assign(vehicle=v) for v, d in vehicles.items()], ignore_index=True)
    csv = csv.rename(columns={"mt": "t"})
    csv[["vehicle"] + [c for c in csv.columns if c != "vehicle"]].to_csv(out / "telemetry.csv",
                                                                         index=False)
    proof_chart(vehicles, ev, title, out / "chart.png")
    timebase_meta = {"segments": [{**s, "offset": round(float(s["offset"]), 2)} for s in segments],
                     "warnings": list(tb["warnings"]), "severity": severity}
    doc = {"schema": "flightreplay/1",
           "meta": {"name": name, "title": title, "family": fam, "site": site_d,
                    "azimuth_deg": az, "clock_offset_s": round(float(offset), 2),
                    "n_strips": int(n_strips), "timebase": timebase_meta,
                    "assumptions": list(ASSUMPTIONS), "tool": TOOL},
           "warnings": warns,
           "events": ev,
           "vehicles": {v: _vehicle_json(d) for v, d in vehicles.items()},
           "fills": fills}
    with open(out / "telemetry.json", "w", encoding="ascii") as f:
        json.dump(doc, f, allow_nan=False)
    debug = {"timebase": tb, "timebase_segments": segments,
             "timebase_reason_counts": reason_counts,
             "warnings": warns, "severity": severity, "family_warnings": fam_warns,
             "family": fam, "family_requested": family,
             "stage_sep_s": info["stage_sep_s"], "meco_s": info["meco_t"],
             "stack_trim_track": info["stack_trim_track"],
             "stack_rows_removed": info["stack_rows_removed"],
             "n_strips": int(n_strips), "n_strips_with_groups": int(len(readings)),
             "n_flight_strips_used": int(len(flight)), "n_clock_mismatch": n_mismatch,
             "clock_mismatch_dropped": DROP_CLOCK_MISMATCH,
             "raw_track_rows": {v: int(len(t)) for v, t in raw.items()},
             "clean_stats": info["clean_stats"], "boostback": info.get("boostback")}
    with open(out / "debug.json", "w", encoding="ascii") as f:
        json.dump(debug, f, indent=2)
    return doc
```

=== FILE: flightreplay/cli.py ===
```python
"""Command line interface: flightreplay extract | from-strips | from-glyphs | bundle | view."""
import argparse
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd

from .charts import fmt_t
from .pipeline import SITES, resolve_site, run

GLYPH_COLS = ("t", "kind", "cx", "cy", "text", "value", "min_score", "n_glyphs")
EPILOG = ("exit codes: 0 = success (warnings, if any, are printed to stderr); "
          "2 = usage or input error, nothing useful written; "
          "3 = outputs written but a high-severity warning applies (unreliable time base, "
          "replay, or vehicle family mismatch).")


class _UserError(Exception):
    """Input problem that is reported without a traceback."""


def _add_common(p):
    p.add_argument("-o", "--out", required=True, help="output directory")
    p.add_argument("--t0", type=int, default=None, help="first video second to use")
    p.add_argument("--t1", type=int, default=None, help="last video second to use")
    p.add_argument("--family", choices=("auto", "falcon", "starship"), default="auto")
    p.add_argument("--name", default=None, help="short identifier (default: input name)")
    p.add_argument("--title", default=None, help="chart and viewer title")
    p.add_argument("--site", default=None,
                   help=f"launch site: one of {', '.join(sorted(SITES))} or lat,lon")
    p.add_argument("--azimuth", type=float, default=None, help="launch azimuth in degrees")
    p.add_argument("--keep-strips", action="store_true", help="keep the temporary strip images")


def _check_glyphs(path):
    p = Path(path)
    if not p.is_file():
        raise _UserError(f"glyphs CSV not found: {p}")
    if p.stat().st_size == 0:
        raise _UserError(f"glyphs CSV is empty: {p}")
    try:
        head = pd.read_csv(p, nrows=1)
    except Exception as e:      # unreadable or not a CSV at all
        raise _UserError(f"cannot read {p} as a CSV file ({e})") from None
    missing = [c for c in GLYPH_COLS if c not in head.columns]
    if missing:
        raise _UserError(f"{p} is not a glyphs.csv: missing column(s) {', '.join(missing)} "
                         f"(needs {','.join(GLYPH_COLS)})")
    if len(head) == 0:
        raise _UserError(f"glyphs CSV has a header but no rows: {p}")


def _check_strips(path):
    p = Path(path)
    if not p.is_dir():
        raise _UserError(f"strips directory not found: {p}")
    if not any(p.glob("*.png")):
        raise _UserError(f"no png files in strips directory: {p}")


def _check_video(path):
    p = Path(path)
    if not p.is_file():
        raise _UserError(f"video file not found: {p}")
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            raise _UserError(f"{tool} not found on PATH; install FFmpeg to use 'extract'")
    try:
        q = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=noprint_wrappers=1:nokey=1", str(p)],
                           capture_output=True, text=True)
        dur = float(q.stdout.strip().splitlines()[0]) if q.returncode == 0 else math.nan
    except (OSError, ValueError, IndexError):
        dur = math.nan
    if not (math.isfinite(dur) and dur > 0):
        raise _UserError(f"ffprobe could not read a duration from {p}; is it a video file?")


def _check_inputs(a):
    resolve_site(a.site)                      # ValueError with a clear message on bad input
    if a.azimuth is not None and not (math.isfinite(a.azimuth) and 0.0 <= a.azimuth < 360.0):
        raise _UserError(f"--azimuth must be a finite number in [0, 360), got {a.azimuth}")
    if a.cmd == "from-glyphs":
        _check_glyphs(a.glyphs_csv)
    elif a.cmd == "from-strips":
        _check_strips(a.strips_dir)
    else:
        _check_video(a.video)


def _summary(doc):
    m = doc["meta"]
    print(f"{m['title']} [{m['family']}]  clock offset {m['clock_offset_s']} s, "
          f"{m['n_strips']} strips")
    for name, v in doc["vehicles"].items():
        sp = [(x, t) for x, t in zip(v["speed_kmh"], v["t"]) if x is not None]
        al = [x for x in v["alt_km"] if x is not None]
        n_model = sum(1 for s in v["alt_status"] if s == "model")
        line = f"  {name}: {len(v['t'])} s"
        if sp:
            x, t = max(sp)
            line += f", peak speed {x:.0f} km/h at {fmt_t(t)}"
        if al:
            line += f", peak altitude {max(al):.1f} km"
        if n_model:
            line += f", {n_model} s of modelled altitude"
        print(line)
    mq = next((e for e in doc["events"] if e["key"] == "max_q"), None)
    if mq and mq["value"] is not None:
        print(f"  Max Q: {mq['value']:.1f} kPa at {fmt_t(mq['t'])}")
    print("  Events:")
    for e in doc["events"]:
        val = "" if e["value"] is None else f"{e['value']:.1f}"
        print(f"    {fmt_t(e['t']):>9}  {e['label']:<24} {val:>10}  {e['vehicle']}")


def _bundle(outs, dest):
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    index = []
    for o in outs:
        src = Path(o)
        src = src / "telemetry.json" if src.is_dir() else src
        with open(src, encoding="utf-8") as f:
            meta = json.load(f)["meta"]
        fname = re.sub(r"[^A-Za-z0-9._-]", "_", str(meta["name"])) + ".json"
        if any(e["file"] == fname for e in index):
            print(f"warning: duplicate name {meta['name']!r}; {src} overwrites the earlier one",
                  file=sys.stderr)
            index = [e for e in index if e["file"] != fname]
        shutil.copyfile(src, dest / fname)
        index.append({"name": meta["name"], "title": meta["title"], "family": meta["family"],
                      "file": fname})
    with open(dest / "index.json", "w", encoding="ascii") as f:
        json.dump(index, f, indent=2)
    print(f"bundled {len(index)} flight(s) into {dest}")


VIEWER_DIR = Path(__file__).resolve().parent.parent / "viewer"


def _view(outs, port, open_browser):
    """Serve the static viewer; with run directories, show those flights instead of the demo data."""
    import functools
    import http.server
    import tempfile
    import threading
    import webbrowser
    if not (VIEWER_DIR / "index.html").exists():
        print(f"viewer not found at {VIEWER_DIR}; run from a clone of the repository", file=sys.stderr)
        return 2
    data_dir = VIEWER_DIR / "data"
    if outs:
        data_dir = Path(tempfile.mkdtemp(prefix="flightreplay_view_"))
        _bundle(outs, data_dir)

    class Handler(http.server.SimpleHTTPRequestHandler):
        def translate_path(self, path):
            clean = path.split("?", 1)[0].split("#", 1)[0]
            if clean.startswith("/data/"):
                return str(data_dir / Path(clean[len("/data/"):]).name)
            return super().translate_path(path)

        def log_message(self, *args):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port),
                                            functools.partial(Handler, directory=str(VIEWER_DIR)))
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    print(f"Flight Replay viewer at {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


def main(argv=None):
    """Entry point for the flightreplay command."""
    ap = argparse.ArgumentParser(prog="flightreplay",
                                 description="Telemetry from SpaceX webcast overlays.",
                                 epilog=EPILOG)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("extract", help="video file to telemetry", epilog=EPILOG)
    p.add_argument("video")
    _add_common(p)
    p = sub.add_parser("from-strips", help="directory of strip images to telemetry", epilog=EPILOG)
    p.add_argument("strips_dir")
    _add_common(p)
    p = sub.add_parser("from-glyphs", help="glyphs.csv from an earlier run to telemetry (no footage needed)",
                       epilog=EPILOG)
    p.add_argument("glyphs_csv")
    _add_common(p)
    p = sub.add_parser("bundle", help="collect telemetry.json files for the viewer")
    p.add_argument("outs", nargs="+", help="output directories (or telemetry.json paths)")
    p.add_argument("-o", "--out", required=True, help="viewer data directory")
    p = sub.add_parser("view", help="open the 3D viewer (demo flights, or the given output directories)")
    p.add_argument("outs", nargs="*", help="output directories (or telemetry.json paths) to show")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--no-open", action="store_true", help="do not open a browser")
    a = ap.parse_args(argv)
    if a.cmd == "view":
        return _view(a.outs, a.port, not a.no_open)
    if a.cmd == "bundle":
        _bundle(a.outs, a.out)
        return 0
    try:
        _check_inputs(a)
        doc = run(video=a.video if a.cmd == "extract" else None,
                  glyphs_csv=a.glyphs_csv if a.cmd == "from-glyphs" else None,
                  strips_dir=a.strips_dir if a.cmd == "from-strips" else None,
                  out_dir=a.out, t0=a.t0, t1=a.t1, family=a.family, name=a.name, title=a.title,
                  site=a.site, azimuth=a.azimuth, keep_strips=a.keep_strips)
    except (_UserError, ValueError, RuntimeError) as e:
        print(f"flightreplay: error: {e}", file=sys.stderr)
        return 2
    _summary(doc)
    print(f"wrote {Path(a.out) / 'telemetry.json'}, telemetry.csv, chart.png")
    for w in doc.get("warnings") or []:
        print(f"warning: {w}", file=sys.stderr)
    severity = (doc.get("meta", {}).get("timebase") or {}).get("severity", "ok")
    if severity == "high":
        print("warning: high severity; outputs were written but should not be trusted "
              "without review (exit code 3)", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

=== SNIPPET: physics.events ===
```python
def _peak_window(q, m, frac=0.99):
    """(i_peak, a, b): argmax of q over mask m and the inclusive index range of the
    contiguous masked window around it where q >= frac * peak."""
    i = int(np.flatnonzero(m)[np.argmax(q[m])])
    thr = frac * q[i]
    a = b = i
    while a > 0 and m[a - 1] and q[a - 1] >= thr:
        a -= 1
    while b < len(q) - 1 and m[b + 1] and q[b + 1] >= thr:
        b += 1
    return i, a, b


def events(tracks, family):
    """Flight events from derived tracks: list of {key, label, t, value, vehicle, method}.

    value: max_q in kPa; meco, stage_sep, ses1, seco, peak_speed in km/h; apogee
    in km. max_q also has "window": [t_start, t_end], the span where q is within 1
    percent of the peak; its t is the window midpoint. A MECO time in attrs["meco_t"]
    of the first-stage track (set by the pipeline from the untrimmed stack readings)
    takes precedence over detection. Only events actually found are returned, sorted by t."""
    first, second = FAMILY_TRACKS[family]
    lead = first if first in tracks else next(iter(tracks), None)
    if lead is None:
        return []
    sep = next((d.attrs.get("stage_sep") for d in tracks.values()
                if d.attrs.get("stage_sep") is not None), None)
    ev = [_event("liftoff", "Liftoff", 0, None, lead, "mission clock zero from timebase fit")]
    d = tracks[lead]
    mt, q = _col(d, "mt"), _col(d, "q_kpa")
    m = ((mt >= 0) & (mt <= 150) & np.isfinite(q)
         & _status_ok(d, "speed_status") & _status_ok(d, "alt_status"))
    if m.any():
        i, a, b = _peak_window(q, m)
        t_mid = int(np.floor(0.5 * (mt[a] + mt[b]) + 0.5))
        e = _event("max_q", "Max Q", t_mid, q[i], lead,
                   "midpoint of the contiguous window around the q_kpa peak where q is at "
                   "least 99 percent of the peak, in T+0..150 s where speed and altitude are "
                   "both read or filled (USSA76, no wind); q is flat near its peak so the "
                   "argmax time is ill-defined; value is the peak in kPa")
        e["window"] = [int(mt[a]), int(mt[b])]
        ev.append(e)
    meco_t = None
    if first in tracks:
        d = tracks[first]
        meco_t = d.attrs.get("meco_t")
        if meco_t is None:
            meco_t = find_meco(d, sep + 10 if sep is not None else None)
        if meco_t is not None:
            ev.append(_event("meco", "MECO", meco_t, _at(d, "speed_kmh", meco_t), first,
                             "first sustained proper_g > 1.2 followed within 5 s by < 0.6 at or "
                             "after T+90 s (last sample above 1.2); value km/h", 1))
    if family == "starship":
        if meco_t is not None and second in tracks:
            d = tracks[second]
            mt, pg = _col(d, "mt"), _col(d, "proper_g")
            i = _first_recovery(mt, pg, meco_t, True, HOT_STAGE_WITHIN_S)
            if i is not None:
                ev.append(_event("stage_sep", "Hot staging", mt[i], _col(d, "speed_kmh")[i],
                                 second, "ship acceleration recovery after booster MECO", 1))
    else:
        if sep is not None:
            ev.append(_event("stage_sep", "Stage separation (overlay switch)", sep,
                             _at(tracks[lead], "speed_kmh", sep),
                             second if second in tracks else lead,
                             "overlay switch to stage 2 view (not the physical separation)", 1))
        if meco_t is not None and second in tracks:
            d = tracks[second]
            mt, pg = _col(d, "mt"), _col(d, "proper_g")
            i = _first_recovery(mt, pg, meco_t + STACK_KEEP_S, False)
            if i is not None:
                method = ("first stage 2 proper_g > 0.6 sustained 5 s after MECO + 3 s; "
                          "value km/h")
                if i == 0 or not np.isfinite(pg[i - 1]):
                    method += "; stage 2 data starts here, ignition may be earlier"
                ev.append(_event("ses1", "SES-1", mt[i], _col(d, "speed_kmh")[i], second,
                                 method, 1))
    if second in tracks:
        d = tracks[second]
        mt, pg = _col(d, "mt"), _col(d, "proper_g")
        i = _find_seco(mt, pg)
        if i is not None:
            ev.append(_event("seco", "SECO", mt[i], _col(d, "speed_kmh")[i], second,
                             "last sustained proper_g > 0.6 after T+300 s followed by at least "
                             "5 s < 0.25 (or at least 3 s to end of data); value km/h", 1))
    for name, d in tracks.items():
        mt, v, h = _col(d, "mt"), _col(d, "speed_kmh"), _col(d, "alt_km")
        if np.isfinite(v).any():
            i = int(np.nanargmax(v))
            ev.append(_event("peak_speed", f"Peak speed ({name})", mt[i], v[i], name,
                             "maximum cleaned speed; value km/h", 1))
        fin = np.flatnonzero(np.isfinite(h))
        if len(fin) > 12:
            hmax = np.nanmax(h)
            i = int(np.median(np.flatnonzero(h == hmax)))
            if fin[0] + 5 < i < fin[-1] - 5 and h[fin[-1]] <= hmax - 1.0:
                st = d["alt_status"].to_numpy()[i] if "alt_status" in d else "read"
                ev.append(_event("apogee", f"Apogee ({name})", mt[i], hmax, name,
                                 f"altitude maximum inside data (alt_status {st}); value km"))
    return sorted(ev, key=lambda e: e["t"])
```

NOTES
- Nothing here has been run; treat it as untested until your suite passes.
- Segment dicts carry three extra keys beyond the five you listed: `mt0`, `mt1` (mission time range of the consistent clock readings) and `replay`. Replay overlap uses that range, not `t0`/`t1`, so frozen strips at the end of a stalled segment do not fake an overlap.
- `fit_segments` still raises ValueError when no strip has a readable clock, which the CLI turns into a friendly exit 2. The "no readable clock" warnings cover two softer cases: no run of `min_run` agreeing readings (falls back to the global mode offset), and more than half the strips unreadable.
- All time base warnings come from `fit_segments` (it classifies strips internally with the default `BRACKET_S`), so `apply_segments` returns only the frame.
- Severity is "warn" whenever any warning exists, slightly wider than "segments or replay handled". "high" uses strips with mt >= 0; trailing strips with junk glyphs after the overlay ends count as in-flight and can push it over 10 percent.
- Family warnings set `meta.timebase.severity` to "high" (the field the CLI reads) but appear only in the top-level `warnings`; `meta.timebase.warnings` holds time base warnings only.
- `track_status` is "model" from boostback `t_start` to `t_end` inclusive, for both the burn and the gap case. Later samples stay "derived" although they carry the accumulated error; ASSUMPTIONS says so.
- `g_status` is computed on the cleaned `g_overlay`. The frozen cleaning already blanks values outside 0 to 10, so "dropped" will not appear in practice.
- `resolve_site` now rejects non-finite or out-of-range lat,lon (ValueError), so the check also applies to library callers. Azimuth is validated in the CLI only.
- The CLI also turns RuntimeError from the pipeline (ffmpeg failure, no glyph groups, no vehicle track) into a friendly exit 2, beyond the ValueError you asked for.
- Max Q `t` is the window midpoint rounded half up to a whole second.
- `readings.csv` gains a `tb_reason` column; `telemetry.csv` gains `g_status` and `track_status`.