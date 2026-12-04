=== FILE: flightreplay/vehicles.py ===
"""Vehicle family detection and per-vehicle raw tracks from overlay slot readings.

Input is the readings frame from readings.assemble() after timebase.add_mission_time().
Each track has columns mt, speed_kmh, alt_km, g_overlay, source_slot and carries
df.attrs["stage_sep"] (mission second of the overlay switch to two vehicles, or None).

source_slot "stack" marks rows copied from the combined-vehicle readout into a
track before that vehicle has its own readout. The pipeline keeps such rows in
the booster (Starship) and stage2 (Falcon) tracks only up to MECO + 3 s.

Falcon, after separation: every gauge pair (left and right) is assigned by
continuity with each stage's own recent readings, never by its side alone.
Tracks carry df.attrs["left_ambiguous"] (frames with a gauge pair that could not
be assigned and was not used; read it with ambiguous_left_frames(tracks)) and
df.attrs["swapped"] (frames whose pairs were assigned to the stages on swapped
sides; read it with swapped_frames(tracks)).
"""
import re

import numpy as np
import pandas as pd

FAMILY_TRACKS = {"falcon": ("stage1", "stage2"), "starship": ("booster", "ship")}
FIRST_STAGE_MAX_KMH = {"starship": 10000.0, "falcon": 12000.0}   # family sanity check
SHIP_CONTINUITY = 0.06   # Starship layout (c): L reading is the ship if within 6 percent
STAGE1_MAX_KMH = 12000   # Falcon: a left speed above this after separation is never stage 1
CONFIRM_WINDOW_S = 5     # separation condition must recur within this many seconds
STACK_SLOT = "stack"     # source_slot value of copied combined-vehicle rows
# Falcon, gauge pairs after separation: fit against each stage's history
LEFT_FIT_ABS_KMH = 30.0  # speed tolerance, absolute part
LEFT_FIT_JITTER_S = 1.0  # timing jitter: tolerance grows by this many seconds of the rate
LEFT_FIT_REL = 0.005     # tolerance part relative to the predicted value (speed and altitude)
LEFT_FIT_ABS_KM = 0.3    # altitude tolerance, absolute part
LEFT_HIST_N = 6          # at most this many recent readings of a stage are used
LEFT_HIST_S = 20         # only readings within this many seconds before the frame are used
POST_MECO_RISE_KMH = 3000.0   # Falcon stage 1 speed may not rise this far above its MECO speed
POST_MECO_SKIP_S = 20    # the rise is looked for later than MECO + this many seconds
POST_MECO_PEAK_S = 200   # without a MECO time: stage 1 peak speed up to this second is MECO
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


def post_meco_rise(track, meco_t=None):
    """Rise in km/h of a first stage track above its speed at MECO, or None.

    The maximum speed later than MECO + POST_MECO_SKIP_S is compared with the speed
    at MECO. meco_t defaults to track.attrs["meco_t"]; if that is missing too, the
    time of the peak speed up to POST_MECO_PEAK_S is taken as MECO."""
    if track is None or "mt" not in track or "speed_kmh" not in track:
        return None
    mt = pd.to_numeric(track["mt"], errors="coerce").to_numpy(float)
    v = pd.to_numeric(track["speed_kmh"], errors="coerce").to_numpy(float)
    fin = np.isfinite(mt) & np.isfinite(v)
    if not fin.any():
        return None
    mt, v = mt[fin], v[fin]
    order = np.argsort(mt, kind="stable")
    mt, v = mt[order], v[order]
    if meco_t is None:
        meco_t = getattr(track, "attrs", {}).get("meco_t")
    if meco_t is None:
        early = mt <= POST_MECO_PEAK_S
        if not early.any():
            return None
        meco_t = mt[early][int(np.argmax(v[early]))]
    meco_t = float(meco_t)
    late = mt > meco_t + POST_MECO_SKIP_S
    if not late.any():
        return None
    v0 = float(np.interp(meco_t, mt, v))
    return float(v[late].max() - v0)


def family_warnings(family, readings=None, tracks=None, meco_t=None):
    """Plain-English warnings when the family or the track assignment looks wrong.

    readings (optional, with mt): the overlay layout is compared with the family.
    tracks (optional, dict of cleaned tracks): the first-stage peak speed is checked
    against FIRST_STAGE_MAX_KMH and, for Falcon, the stage 1 speed after MECO is
    checked against its speed at MECO (POST_MECO_RISE_KMH; meco_t as in
    post_meco_rise). Any warning returned means severity "high"."""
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
        if family == "falcon":
            rise = post_meco_rise(d, meco_t)
            if rise is not None and rise > POST_MECO_RISE_KMH:
                out.append(f"stage 1 speed rises by {rise:.0f} km/h after MECO; the stage "
                           "assignment is probably wrong")
    return out


def _attr_max(tracks, key):
    n = 0
    for d in (tracks or {}).values():
        n = max(n, int(getattr(d, "attrs", {}).get(key, 0) or 0))
    return n


def ambiguous_left_frames(tracks):
    """Number of Falcon frames after separation with a gauge pair (left or right)
    that could not be assigned to one stage by continuity and was not used
    (0 for Starship or when there are none)."""
    return _attr_max(tracks, "left_ambiguous")


def swapped_frames(tracks):
    """Number of Falcon frames after separation whose gauge pairs were assigned,
    by continuity, to the stages on swapped sides (stage 2 left or stage 1 right
    while a right pair is shown). 0 for Starship or when there are none."""
    return _attr_max(tracks, "swapped")


def _predict(ts, vals, t):
    """(value, rate per second) predicted at mission time t from the last up to
    LEFT_HIST_N readings within LEFT_HIST_S seconds before t; None without any.
    Linear fit with at least 2 readings, else the last value with rate 0."""
    xs, ys = [], []
    for k in range(len(ts) - 1, -1, -1):
        if ts[k] < t - LEFT_HIST_S or len(xs) >= LEFT_HIST_N:
            break
        if ts[k] < t:
            xs.append(float(ts[k] - t))
            ys.append(float(vals[k]))
    if not xs:
        return None
    if len(xs) == 1:
        return ys[0], 0.0
    x, y = np.array(xs), np.array(ys)
    xm, ym = x.mean(), y.mean()
    rate = float(((x - xm) * (y - ym)).sum() / ((x - xm) ** 2).sum())
    return float(ym - rate * xm), rate


def _fits(hist_v, hist_h, t, v, h):
    """True if the pair (v km/h, h km; either may be NaN) continues a stage's history."""
    used = False
    if np.isfinite(v):
        p = _predict(hist_v[0], hist_v[1], t)
        if p is None:
            return False
        tol = LEFT_FIT_ABS_KMH + LEFT_FIT_JITTER_S * abs(p[1]) + LEFT_FIT_REL * abs(p[0])
        if abs(v - p[0]) > tol:
            return False
        used = True
    if np.isfinite(h):
        p = _predict(hist_h[0], hist_h[1], t)
        if p is not None:
            tol = LEFT_FIT_ABS_KM + LEFT_FIT_JITTER_S * abs(p[1]) + LEFT_FIT_REL * abs(p[0])
            if abs(h - p[0]) > tol:
                return False
            used = True
    return used


def _state(hist_v, hist_h, t, v, h):
    """1: the pair fits the history; -1: there is history and the pair does not fit;
    0: the stage has no recent history for the quantities of this pair."""
    has = ((np.isfinite(v) and _predict(hist_v[0], hist_v[1], t) is not None)
           or (np.isfinite(h) and _predict(hist_h[0], hist_h[1], t) is not None))
    if not has:
        return 0
    return 1 if _fits(hist_v, hist_h, t, v, h) else -1


def _left_owner(hist, t, v, h):
    """1 or 2: the stage a left-only pair belongs to; 0: ambiguous (both or neither)."""
    if np.isfinite(v) and v > STAGE1_MAX_KMH:
        return 2                                  # never a first stage speed
    f1 = _fits(hist[(1, "v")], hist[(1, "h")], t, v, h)
    f2 = _fits(hist[(2, "v")], hist[(2, "h")], t, v, h)
    if f1 != f2:
        return 1 if f1 else 2
    return 0


def _right_owner(hist, t, v, h, own1_recent):
    """1 or 2: the stage a right-only pair belongs to; 0: not decidable.

    Stage 2 history here includes the stack readings before separation (key 3).
    A pair that fits both histories is stage 2 only while stage 1 has no own
    readings since separation (its history is then the shared stack)."""
    b1 = _state(hist[(1, "v")], hist[(1, "h")], t, v, h)
    b2 = _state(hist[(3, "v")], hist[(3, "h")], t, v, h)
    if b2 == 1 and b1 != 1:
        return 2
    if b1 == 1 and b2 != 1:
        return 1
    if b1 == 1 and b2 == 1:
        return 0 if own1_recent else 2
    return 2 if b2 == 0 else 0


def _pair_layout(a1, a2, b1, b2, never1):
    """Stages (left_to, right_to) for a frame with both pairs; 0 means not used.

    a1, a2: _state of the left pair against stage 1 and stage 2; b1, b2: the same
    for the right pair. never1: the left speed is above STAGE1_MAX_KMH.
    - both pairs fit the default layout: default (also when both fit both stages:
      the stages have not diverged beyond the fit tolerance yet).
    - both pairs fit the swapped layout: swapped.
    - no pair fits the swapped layout: default layout, but a pair that misses its
      stage's history is used only when the other pair fits its own stage (the
      layout is then confirmed by that pair); a pair whose stage has no recent
      history is used.
    - one pair fits the swapped layout and none the default: that pair is assigned
      swapped, the other is not used.
    - anything else (both pairs point to the same stage, or one pair fits both and
      the other neither): nothing is used."""
    if never1:
        a1 = -1
    d_fit = int(a1 == 1) + int(b2 == 1)
    s_fit = int(a2 == 1) + int(b1 == 1)
    if d_fit == 2:
        return 1, 2
    if s_fit == 2:
        return 2, 1
    if s_fit == 0:
        lt = 1 if (not never1 and (a1 >= 0 or b2 == 1)) else 0
        rt = 2 if (b2 >= 0 or a1 == 1) else 0
        return lt, rt
    if d_fit == 0:
        return (2 if a2 == 1 else 0), (1 if b1 == 1 else 0)
    return 0, 0


def _push(hist, key, t, v, h):
    for q, x in (("v", v), ("h", h)):
        if np.isfinite(x):
            hist[(key, q)][0].append(t)
            hist[(key, q)][1].append(float(x))


def _falcon(d):
    mt = d["mt"].to_numpy(int)
    l1, l2, r1, r2 = (_nums(d, s) for s in ("L1", "L2", "R1", "R2"))
    cin = d["cinema"].to_numpy(bool)
    r1_int = np.array([_is_int(x) for x in d["R1"]], bool)
    r2_pres = d["R2_present"].to_numpy(bool)
    sep = _first_confirmed(mt, r1_int & r2_pres & ~cin)
    after = (mt >= sep) if sep is not None else np.zeros(len(d), bool)
    n = len(d)
    nan = np.full(n, np.nan)
    stack = ~cin
    # overlay G: one decimal, below 10. Before separation it belongs to the stack
    # (both tracks); after separation a non-integer R1 is the stage 2 G, never a speed.
    with np.errstate(invalid="ignore"):
        r1_g = stack & ~r1_int & np.isfinite(r1) & (r1 < 10)
    g = np.where(r1_g & ~after, r1, nan)
    g2 = np.where(r1_g, r1, nan)
    r1_speed = np.where(r1_int, r1, nan)
    # After separation every gauge pair is assigned by continuity with the stages'
    # own recent readings (see _left_owner, _right_owner, _pair_layout). Frames are
    # walked in mission time order so that every assigned pair extends the history
    # of its stage. History keys: 1 = stage 1 (stack, then own), 2 = stage 2 own
    # readings only (used for left-only pairs, as before), 3 = stage 2 including
    # the stack readings before separation (used when a right pair is shown).
    v1, h1, v2, h2 = (np.full(n, np.nan) for _ in range(4))
    slot1 = np.full(n, "L", object)
    slot2 = np.full(n, STACK_SLOT, object)
    own2 = np.zeros(n, bool)
    hist = {(s, q): ([], []) for s in (1, 2, 3) for q in ("v", "h")}
    n_amb = n_swap = 0
    own1_t = None                                 # last own stage 1 reading after separation
    for i in range(n):
        t = int(mt[i])
        to1 = to2 = False
        if cin[i]:
            if after[i]:                          # cinematic view: stage 2 speed L1, altitude R1
                v2[i], h2[i], slot2[i], to2 = l1[i], r1[i], "cinema", True
        elif not after[i]:                        # combined stack on the left pair
            v1[i], h1[i], to1 = l1[i], l2[i], True
            v2[i], h2[i] = l1[i], l2[i]
            _push(hist, 3, t, l1[i], l2[i])
        else:
            slot2[i] = "R"
            vr, hr = r1_speed[i], r2[i]
            lp = bool(np.isfinite(l1[i]) or np.isfinite(l2[i]))
            rp = bool(np.isfinite(vr) or np.isfinite(hr))
            lt = rt = 0
            unused = False
            if lp and not rp:
                lt = _left_owner(hist, t, l1[i], l2[i])
                unused = lt == 0
            elif rp and not lp:
                recent = own1_t is not None and own1_t >= t - LEFT_HIST_S
                rt = _right_owner(hist, t, vr, hr, recent)
                unused = rt == 0
                n_swap += int(rt == 1)
            elif lp and rp:
                never1 = bool(np.isfinite(l1[i]) and l1[i] > STAGE1_MAX_KMH)
                a1 = _state(hist[(1, "v")], hist[(1, "h")], t, l1[i], l2[i])
                a2 = _state(hist[(3, "v")], hist[(3, "h")], t, l1[i], l2[i])
                b1 = _state(hist[(1, "v")], hist[(1, "h")], t, vr, hr)
                b2 = _state(hist[(3, "v")], hist[(3, "h")], t, vr, hr)
                lt, rt = _pair_layout(a1, a2, b1, b2, never1)
                unused = lt == 0 or rt == 0
                n_swap += int(lt == 2 or rt == 1)
            n_amb += int(unused)
            if lt == 1:
                v1[i], h1[i], to1 = l1[i], l2[i], True
            elif lt == 2:
                v2[i], h2[i], slot2[i], to2 = l1[i], l2[i], "L", True
            if rt == 1:
                v1[i], h1[i], slot1[i], to1 = vr, hr, "R", True
            elif rt == 2:
                v2[i], h2[i], slot2[i], to2 = vr, hr, "R", True
        if to1:
            _push(hist, 1, t, v1[i], h1[i])
            if after[i] and (np.isfinite(v1[i]) or np.isfinite(h1[i])):
                own1_t = t
        if to2:
            own2[i] = bool(np.isfinite(v2[i]) or np.isfinite(h2[i]))
            _push(hist, 2, t, v2[i], h2[i])
            _push(hist, 3, t, v2[i], h2[i])
    s1 = _frame(mt, v1, h1, g, slot1, sep)
    out = {"stage1": s1}
    if own2.any():                                # no own stage 2 readings: no stage2 track
        out["stage2"] = _frame(mt, v2, h2, g2, slot2, sep)
    for df in out.values():
        df.attrs["left_ambiguous"] = int(n_amb)
        df.attrs["swapped"] = int(n_swap)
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
    the booster readout appears). Falcon: after separation every gauge pair goes
    to the stage whose own recent readings it continues, whatever side it is
    shown on (stage2 rows read from the left carry source_slot "L", stage1 rows
    read from the right carry "R"); a left speed above STAGE1_MAX_KMH is never
    stage 1; a pair that cannot be decided is not used and is counted
    (ambiguous_left_frames); frames assigned on swapped sides are counted
    (swapped_frames).
    Only mt >= 0 is used; duplicate mt keep the first strip."""
    if family not in FAMILY_TRACKS:
        raise ValueError("family must be 'falcon' or 'starship'")
    d = _prep(r)
    return _falcon(d) if family == "falcon" else _starship(d)

=== EDIT: flightreplay/pipeline.py ===
<<<<<<< OLD
from .vehicles import (FAMILY_TRACKS, ambiguous_left_frames, build_tracks, detect_family,
                       family_warnings)
=======
from .vehicles import (FAMILY_TRACKS, ambiguous_left_frames, build_tracks, detect_family,
                       family_warnings, swapped_frames)
>>>>>>> NEW

=== EDIT: flightreplay/pipeline.py ===
<<<<<<< OLD
    n_ambiguous = ambiguous_left_frames(raw)
=======
    n_ambiguous = ambiguous_left_frames(raw)
    n_swapped = swapped_frames(raw)
    if n_swapped:
        warns.append(f"{n_swapped} frames after separation show the stages on swapped sides; "
                     "assigned by continuity")
        if severity == "ok":
            severity = "warn"
>>>>>>> NEW

=== EDIT: flightreplay/pipeline.py ===
<<<<<<< OLD
             "falcon_ambiguous_left_frames": int(n_ambiguous)}
=======
             "falcon_ambiguous_left_frames": int(n_ambiguous),
             "falcon_swapped_frames": int(n_swapped)}
>>>>>>> NEW

=== FILE: tests/test_round4_vehicles.py ===
"""Round 4 tests (vehicles): Falcon stage assignment by continuity for every gauge
pair after separation (swapped sides, fail closed), and behaviour tests for the
mutants q31, q34 and p17. No footage needed."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from flightreplay import cli, vehicles

ROOT = Path(__file__).resolve().parents[1]
GLYPHS = ROOT / "data" / "glyphs"
F9B = GLYPHS / "f9b.glyphs.csv"
AMBIGUOUS_TEXT = "show one gauge pair that matches neither stage or both; not used"
SWAP_TEXT = "show the stages on swapped sides; assigned by continuity"


# ---------------------------------------------------------------- helpers

def _run(csv, out, site="slc4e", azimuth="155.4", name="f9b"):
    rc = cli.main(["from-glyphs", str(csv), "-o", str(out), "--site", site,
                   "--azimuth", azimuth, "--name", name])
    return rc, Path(out)


def _find(out, fname):
    return next(Path(out).rglob(fname))


def _doc(out):
    return json.loads(_find(out, "telemetry.json").read_text(encoding="ascii"))


def _debug(out):
    return json.loads(_find(out, "debug.json").read_text(encoding="ascii"))


def _tel(out):
    return pd.read_csv(_find(out, "telemetry.csv"))


def _glyphs():
    g = pd.read_csv(F9B, dtype=str, keep_default_na=False)
    t = pd.to_numeric(g["t"]).to_numpy(float)
    cx = pd.to_numeric(g["cx"], errors="coerce").to_numpy(float)
    return g, t, cx


def _write(g, path):
    order = np.argsort(pd.to_numeric(g["t"]).to_numpy(float), kind="stable")
    g.iloc[order].to_csv(path, index=False)
    return path


def _veh(tel, vehicle):
    return tel[tel["vehicle"] == vehicle].set_index("t")


def _wrong(tel, base, vehicle):
    """Number of read or filled speed and altitude values of one vehicle that differ
    from the base run by more than max(1 percent, 1 km/h or 0.1 km)."""
    a, b = _veh(tel, vehicle), _veh(base, vehicle)
    n = 0
    for col, st, floor in (("speed_kmh", "speed_status", 1.0), ("alt_km", "alt_status", 0.1)):
        ok = a[st].isin(["read", "filled"]) & a[col].notna()
        common = a.index[ok].intersection(b.index)
        x = a.loc[common, col].to_numpy(float)
        y = b.loc[common, col].to_numpy(float)
        fin = np.isfinite(y)
        tol = np.maximum(0.01 * np.abs(y[fin]), floor)
        n += int((np.abs(x[fin] - y[fin]) > tol).sum())
    return n


def _boostback_keys(doc):
    return {e["key"] for e in doc["events"] if e["key"].startswith("boostback")}


def _row(mt, L1=None, L2=None, R1=None, R2=None, cinema=False):
    return dict(mt=mt, L1=L1, L2=L2, R1=R1, R2=R2, R2_present=R2 is not None, cinema=cinema)


def _s1(mt):
    return 5000 - 20 * (mt - 100), 50 + 0.2 * (mt - 100)


def _s2(mt):
    return 5000 + 100 * (mt - 100), float(mt - 50)


def _pair_row(mt, swapped=False, s1=None, s2=None):
    """Frame after separation: stage 1 left and stage 2 right, or swapped."""
    a = s1 if s1 is not None else _s1(mt)
    b = s2 if s2 is not None else _s2(mt)
    if swapped:
        a, b = b, a
    return _row(mt, L1=str(int(a[0])), L2="%.1f" % a[1], R1=str(int(b[0])), R2="%.1f" % b[1])


def _cont_rows(end=150):
    """Stack up to mt 99, then both stages (continuous with the stack) to end - 1."""
    rows = [_row(mt, L1=str(50 * mt), L2="%.1f" % (0.5 * mt), R1="1.5") for mt in range(100)]
    return rows + [_pair_row(mt) for mt in range(100, end)]


def _build(rows):
    return vehicles.build_tracks(pd.DataFrame(rows), "falcon")


def _at(track, mt):
    sel = track[track["mt"] == mt]
    assert len(sel) == 1
    return sel.iloc[0]


def _mts(tr, name):
    return tr[name]["mt"].tolist() if name in tr else []


def _hist_rows(v1, h1, v2=9000, h2=150.0):
    rows = [_row(mt, L1=str(50 * mt), L2="%.1f" % (0.5 * mt), R1="1.5") for mt in range(100)]
    for mt in range(100, 150):
        rows.append(_row(mt, L1=str(v1), L2="%.1f" % h1, R1=str(v2), R2="%.1f" % h2))
    return rows


# ---------------------------------------------------------------- pipeline fixtures

@pytest.fixture(scope="module")
def base_run(tmp_path_factory):
    rc, out = _run(F9B, tmp_path_factory.mktemp("r4_base"))
    assert rc == 0
    return _tel(out), _doc(out)


@pytest.fixture(scope="module")
def swap30_run(tmp_path_factory):
    d = tmp_path_factory.mktemp("r4_swap30")
    g, t, cx = _glyphs()
    gauge = (g["kind"] == "gauge").to_numpy() & (t >= 1000) & (t <= 1029)
    left, right = gauge & (cx < 0.3), gauge & (cx > 0.7)
    assert left.any() and right.any()
    g.loc[left, "cx"] = ["%.4f" % round(x + 0.761, 4) for x in cx[left]]
    g.loc[right, "cx"] = ["%.4f" % round(x - 0.761, 4) for x in cx[right]]
    return _run(_write(g, d / "swap30.glyphs.csv"), d / "out")


@pytest.fixture(scope="module")
def bothdrop_run(tmp_path_factory):
    d = tmp_path_factory.mktemp("r4_bothdrop")
    g, t, cx = _glyphs()
    gauge = (g["kind"] == "gauge").to_numpy()
    drop = gauge & (t >= 940) & (t <= 975)
    span = gauge & (t >= 976) & (t <= 1005)
    drop_left, move = span & (cx < 0.3), span & (cx > 0.7)
    assert drop.any() and drop_left.any() and move.any()
    g.loc[move, "cx"] = ["%.4f" % round(x - 0.761, 4) for x in cx[move]]
    return _run(_write(g[~(drop | drop_left)], d / "bothdrop.glyphs.csv"), d / "out")


# ---------------------------------------------------------------- F-N1: pipeline

def test_swap30_no_wrong_values_and_warned(swap30_run, base_run):
    rc, out = swap30_run
    base, base_doc = base_run
    assert rc in (0, 3)
    tel, doc = _tel(out), _doc(out)
    assert _wrong(tel, base, "stage1") == 0
    assert _wrong(tel, base, "stage2") == 0
    assert _boostback_keys(doc) <= _boostback_keys(base_doc)
    assert any(SWAP_TEXT in w or AMBIGUOUS_TEXT in w for w in doc["warnings"])
    s1 = _veh(tel, "stage1")
    late = s1[(s1.index >= 241) & (s1.index <= 270)
              & s1["speed_status"].isin(["read", "filled"])]
    assert not (late["speed_kmh"] > 9000).any()


def test_bothdrop_ambiguous_frames_are_warned(bothdrop_run, base_run):
    # kills q34: the ambiguous count must reach doc["warnings"]
    rc, out = bothdrop_run
    base, _ = base_run
    assert rc in (0, 3)
    doc = _doc(out)
    n_amb = _debug(out)["falcon_ambiguous_left_frames"]
    assert n_amb >= 1
    assert any(w.startswith(f"{n_amb} frames after separation") and AMBIGUOUS_TEXT in w
               for w in doc["warnings"])
    assert doc["meta"]["timebase"]["severity"] != "ok"
    assert _wrong(_tel(out), base, "stage1") == 0


def test_ng25_exits_0_with_seco(tmp_path):
    rc, out = _run(GLYPHS / "ng25.glyphs.csv", tmp_path / "ng25", site="slc40",
                   azimuth="44", name="ng25")
    assert rc == 0
    assert any(e["key"] == "seco" for e in _doc(out)["events"])


# ---------------------------------------------------------------- F-N1: units

def test_default_layout_is_followed_without_ambiguity():
    tr = _build(_cont_rows())
    for mt in (100, 103, 120, 149):
        assert _at(tr["stage1"], mt)["speed_kmh"] == float(_s1(mt)[0])
        assert _at(tr["stage2"], mt)["speed_kmh"] == float(_s2(mt)[0])
    assert vehicles.ambiguous_left_frames(tr) == 0
    assert vehicles.swapped_frames(tr) == 0


def test_swapped_sides_are_assigned_by_continuity():
    rows = _cont_rows() + [_pair_row(mt, swapped=True) for mt in range(150, 160)]
    rows += [_pair_row(mt) for mt in range(160, 170)]
    tr = _build(rows)
    for mt in range(150, 170):
        a, b = _at(tr["stage1"], mt), _at(tr["stage2"], mt)
        assert (a["speed_kmh"], a["alt_km"]) == pytest.approx(_s1(mt))
        assert (b["speed_kmh"], b["alt_km"]) == pytest.approx(_s2(mt))
        assert a["source_slot"] == ("R" if mt < 160 else "L")
        assert b["source_slot"] == ("L" if mt < 160 else "R")
    assert float(tr["stage1"]["speed_kmh"].max()) <= 5000.0
    assert vehicles.swapped_frames(tr) == 10
    assert vehicles.ambiguous_left_frames(tr) == 0


def test_both_pairs_fitting_the_same_stage_are_not_used():
    v, h = _s2(150)
    row = _row(150, L1=str(v), L2="%.1f" % h, R1=str(v), R2="%.1f" % h)
    tr = _build(_cont_rows() + [row])
    assert 150 not in _mts(tr, "stage1") and 150 not in _mts(tr, "stage2")
    assert vehicles.ambiguous_left_frames(tr) == 1
    assert vehicles.swapped_frames(tr) == 0


def test_swapped_pair_is_used_and_the_unmatched_pair_is_not():
    v, h = _s2(150)
    tr = _build(_cont_rows() + [_row(150, L1=str(v), L2="%.1f" % h, R1="7000", R2="80.0")])
    r = _at(tr["stage2"], 150)
    assert (r["source_slot"], r["speed_kmh"]) == ("L", float(v))
    assert 150 not in _mts(tr, "stage1")
    assert vehicles.ambiguous_left_frames(tr) == 1
    assert vehicles.swapped_frames(tr) == 1


def test_pairs_fitting_neither_stage_are_not_used():
    tr = _build(_cont_rows() + [_row(150, L1="7000", L2="80.0", R1="3000", R2="30.0")])
    assert 150 not in _mts(tr, "stage1") and 150 not in _mts(tr, "stage2")
    assert vehicles.ambiguous_left_frames(tr) == 1


def test_stage1_burn_start_is_kept_when_the_right_pair_confirms_the_layout():
    # stage 1 starts to decelerate by 200 km/h per second: its pair leaves the linear
    # fit, but the right pair still fits stage 2 and nothing fits the swapped layout
    rows = _cont_rows()
    for mt in range(150, 160):
        rows.append(_pair_row(mt, s1=(4000 - 200 * (mt - 149), _s1(mt)[1])))
    tr = _build(rows)
    for mt in range(150, 160):
        assert _at(tr["stage1"], mt)["speed_kmh"] == float(4000 - 200 * (mt - 149))
        assert _at(tr["stage2"], mt)["speed_kmh"] == float(_s2(mt)[0])
    assert vehicles.ambiguous_left_frames(tr) == 0
    assert vehicles.swapped_frames(tr) == 0


def test_default_layout_after_a_long_dropout():
    tr = _build(_cont_rows() + [_row(200, L1="2000", L2="70.0", R1="15000", R2="150.0")])
    assert _at(tr["stage1"], 200)["speed_kmh"] == 2000.0
    assert _at(tr["stage2"], 200)["speed_kmh"] == 15000.0
    assert vehicles.ambiguous_left_frames(tr) == 0
    assert vehicles.swapped_frames(tr) == 0


def test_right_only_pair_fitting_stage1_is_not_given_to_stage2():
    # stage 2 has no reading for 27 s; a right-only pair that continues stage 1 must
    # not fall back to the default side
    rows = _cont_rows()
    for mt in range(150, 176):
        v, h = _s1(mt)
        rows.append(_row(mt, L1=str(v), L2="%.1f" % h))
    v, h = _s1(176)
    rows.append(_row(176, R1=str(v), R2="%.1f" % h))
    tr = _build(rows)
    assert _at(tr["stage1"], 176)["speed_kmh"] == float(v)
    assert 176 not in _mts(tr, "stage2")
    assert vehicles.swapped_frames(tr) == 1


def test_left_speed_above_stage1_max_with_right_pair_is_never_stage1():
    v, h = _s2(150)
    tr = _build(_cont_rows() + [_row(150, L1="15000", L2="60.0", R1=str(v), R2="%.1f" % h)])
    assert 150 not in _mts(tr, "stage1")
    assert _at(tr["stage2"], 150)["speed_kmh"] == float(v)
    assert vehicles.ambiguous_left_frames(tr) == 1


# ---------------------------------------------------------------- F-N5