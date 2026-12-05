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
    - both pairs fit the swapped layout: swapped (handled by the d_fit == 0 case).
    - no pair fits the swapped layout: default layout (a left speed above
      STAGE1_MAX_KMH is then not used). A pair that misses its stage's history is
      still used there: during a burn change (ignition, boostback) a real pair can
      leave the linear fit (NG-25 lost 24 values to a stricter rule).
      A pair that fits both stages counts toward neither layout.
    - one pair fits the swapped layout and none the default: that pair is assigned
      swapped, the other is not used.
    - anything else (both pairs point to the same stage, or one pair fits both and
      the other neither): nothing is used."""
    if never1:
        a1 = -1
    # director fix: a pair that fits both stages carries no layout evidence (right
    # after separation the stages have not diverged yet), so it does not count
    # toward either layout; it is still used under the layout the other pair gives.
    left_both = a1 == 1 and a2 == 1
    right_both = b1 == 1 and b2 == 1
    d_fit = int(a1 == 1 and not left_both) + int(b2 == 1 and not right_both)
    s_fit = int(a2 == 1 and not left_both) + int(b1 == 1 and not right_both)
    if d_fit == 2:
        return 1, 2
    # (both pairs fit the swapped layout, s_fit == 2, needs no branch: neither pair counts
    # as fitting both stages then, so d_fit == 0 and the d_fit == 0 case below returns 2, 1)
    if s_fit == 0:
        # director fix: no evidence for the swapped layout, so the default side
        # convention holds (as before round 4); readings at separation often jump
        # away from the shared stack history, which is not evidence of anything.
        return (0 if never1 else 1), 2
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
    unused_t = []                                 # director edit: frames whose pairs were not used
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
            if unused:
                unused_t.append(t)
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
        df.attrs["unused_t"] = list(unused_t)
    return out


STACK_HOLE_S = 2
SHIP_RATE_KMH_S = 212.0
BOOSTER_MAX_KMH = 9000


def _starship(d):
    mt = d["mt"].to_numpy(int)
    l1, l2, r1, r2 = (_nums(d, s) for s in ("L1", "L2", "R1", "R2"))
    ln, rn = np.isfinite(l1), np.isfinite(r1)
    sep = _first_confirmed(mt, ln & rn)
    n = len(d)
    bv, bh, sv, sh = (np.full(n, np.nan) for _ in range(4))
    bs, ss = np.full(n, None, object), np.full(n, None, object)
    unassigned = []

    # Defect 1: find the last hole in the stack readings before sep. With no
    # confirmed sep, every row is treated as pre-sep and the rule still applies.
    pre = np.ones(n, bool) if sep is None else (mt < sep)
    r_present = rn | np.isfinite(r2)
    pt = mt[pre & r_present]
    ship_only_from = None
    if len(pt) > 1:
        holes = np.nonzero((np.diff(pt) - 1) > STACK_HOLE_S)[0]
        if len(holes):
            ship_only_from = int(pt[holes[-1] + 1])
            unassigned.append((ship_only_from, int(pt[-1])))

    last_ship = np.nan
    last_ship_t = 0
    for i in range(n):
        if sep is None or mt[i] < sep:            # layout (a): stack on R1/R2
            if rn[i] or np.isfinite(r2[i]):
                sv[i] = r1[i]
                sh[i] = r2[i]
                ss[i] = STACK_SLOT
                if ship_only_from is None or mt[i] < ship_only_from:
                    bv[i] = r1[i]
                    bh[i] = r2[i]
                    bs[i] = STACK_SLOT
                if rn[i]:
                    last_ship, last_ship_t = r1[i], mt[i]
        elif rn[i]:                               # layout (b): ship speed on R1, booster on L
            sv[i], ss[i], last_ship, last_ship_t = r1[i], "R", r1[i], mt[i]
            if ln[i] or np.isfinite(l2[i]):
                bv[i], bh[i], bs[i] = l1[i], l2[i], "L"
        elif ln[i]:                               # layout (c) or R1 unread: continuity test
            is_ship = False
            if np.isfinite(last_ship):
                tol = SHIP_CONTINUITY * last_ship + SHIP_RATE_KMH_S * (mt[i] - last_ship_t)
                is_ship = abs(l1[i] - last_ship) <= tol
            if is_ship:
                sv[i], sh[i], ss[i], last_ship, last_ship_t = l1[i], l2[i], "L", l1[i], mt[i]
            elif l1[i] > BOOSTER_MAX_KMH:         # stage identity uncertain: assign to neither
                unassigned.append((int(mt[i]), int(mt[i])))
            else:
                bv[i], bh[i], bs[i] = l1[i], l2[i], "L"
    nan = np.full(n, np.nan)
    result = {"booster": _frame(mt, bv, bh, nan, bs, sep), "ship": _frame(mt, sv, sh, nan, ss, sep)}
    result["booster"].attrs["unassigned"] = sorted(unassigned)
    return result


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
