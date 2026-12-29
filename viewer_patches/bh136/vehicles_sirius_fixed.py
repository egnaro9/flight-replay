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


def _n_recent(ts, t):
    """Number of readings _predict would use at t (at most LEFT_HIST_N within LEFT_HIST_S)."""
    n = 0
    for k in range(len(ts) - 1, -1, -1):
        if ts[k] < t - LEFT_HIST_S or n >= LEFT_HIST_N:
            break
        if ts[k] < t:
            n += 1
    return n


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
        # director edit (round 7): one altitude reading gives no climb rate; the altitude is then
        # not used for the fit (as with no reading) and only bounded by plausible()
        p = _predict(hist_h[0], hist_h[1], t) if _n_recent(hist_h[0], t) >= 2 else None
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


A_MAX_KMH_S = 212.0   # 6 g: no stage changes speed faster (km/h per s)
JITTER_S = 1.0        # frame timing jitter allowance (s), as in the cleaning gate
H_TOL_KM = 0.1        # altitude display resolution (km)


def plausible(prev, t, v, h):
    """True if the sample (t, v km/h, h km) can physically follow prev.

    prev is None or (t0, v0, h0), the stage's last ACCEPTED sample (v0/h0 may be
    NaN). The speed may change by at most A_MAX_KMH_S per second and the altitude
    by at most the larger finite speed (of v, v0) times the elapsed time plus the
    display resolution; JITTER_S is added to the elapsed time. A test whose
    values are missing is skipped."""
    if prev is None:
        return True
    t0, v0, h0 = prev
    dt = float(t - t0) + JITTER_S
    if np.isfinite(v) and np.isfinite(v0):
        if abs(v - v0) > A_MAX_KMH_S * dt:
            return False
    if np.isfinite(h) and np.isfinite(h0):
        vs = [float(x) for x in (v, v0) if np.isfinite(x)]
        if vs and abs(h - h0) > max(vs) / 3600.0 * dt + H_TOL_KM:
            return False
    return True


def _new_state():
    """Accepted-sample state of a stage: last finite speed and last finite
    altitude, each as (t, value) or None."""
    return {"v": None, "h": None}


def _accept(state, t, v, h):
    """Record an accepted sample; finite speed and altitude are kept separately."""
    if np.isfinite(v):
        state["v"] = (t, float(v))
    if np.isfinite(h):
        state["h"] = (t, float(h))


def _ok(state, t, v, h):
    """plausible() of (t, v, h) against a stage's accepted-sample state. The speed
    is tested against the last finite speed (with its own time), the altitude
    against the last finite altitude (with its own time), using the larger finite
    of v and the last finite speed as the climb/descent bound."""
    sv, sh = state["v"], state["h"]
    if sv is not None and np.isfinite(v):
        if not plausible((sv[0], sv[1], np.nan), t, v, np.nan):
            return False
    if sh is not None and np.isfinite(h):
        vs = [float(x) for x in (v, sv[1] if sv is not None else np.nan) if np.isfinite(x)]
        vmax = max(vs) if vs else np.nan
        if not plausible((sh[0], vmax, sh[1]), t, np.nan, h):
            return False
    return True


def _falcon(d):
    """Falcon overlay rows -> {"stage1": track, "stage2": track (if it has own readings)}.

    Every sample given to a stage continues that stage's own history and passes
    plausible(); uncertain samples go to no stage and their second is tainted."""
    mt = d["mt"].to_numpy(int)
    l1, l2, r1, r2 = (_nums(d, s) for s in ("L1", "L2", "R1", "R2"))
    cin = d["cinema"].to_numpy(bool)
    r1_int = np.array([_is_int(x) for x in d["R1"]], bool)
    l1_int = np.array([_is_int(x) for x in d["L1"]], bool)
    r2_pres = d["R2_present"].to_numpy(bool)
    n = len(d)
    # Separation candidates: the right pair shows an integer speed with an altitude
    # and the left pair is absent or a plausible stack/stage 1 pair with an integer
    # L1. An overlay L/R swap before separation (G on the left) is no candidate.
    cand = np.zeros(n, bool)
    st = _new_state()
    for i in range(n):
        if cin[i]:
            continue
        left_ok = True
        if np.isfinite(l1[i]) or np.isfinite(l2[i]):
            left_ok = bool(l1_int[i]) and _ok(st, int(mt[i]), l1[i], l2[i])
            if left_ok:
                _accept(st, int(mt[i]), l1[i], l2[i])
        cand[i] = bool(r1_int[i] and r2_pres[i] and left_ok)
    sep = _first_confirmed(mt, cand)
    after = (mt >= sep) if sep is not None else np.zeros(n, bool)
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
    # own recent readings (see _left_owner, _right_owner, _pair_layout) and must
    # then pass plausible() against the last accepted sample of its stage. Frames
    # are walked in mission time order so that every assigned pair extends the
    # history of its stage. History keys: 1 = stage 1 (stack, then own), 2 = stage 2
    # own readings only (used for left-only pairs), 3 = stage 2 including the stack
    # readings before separation (used when a right pair is shown).
    v1, h1, v2, h2 = (np.full(n, np.nan) for _ in range(4))
    slot1 = np.full(n, "L", object)
    slot2 = np.full(n, STACK_SLOT, object)
    own2 = np.zeros(n, bool)
    hist = {(s, q): ([], []) for s in (1, 2, 3) for q in ("v", "h")}
    st1, st2 = _new_state(), _new_state()         # st2 includes the stack copies
    n_amb = n_swap = 0
    tainted = set()
    unassigned = []
    own1_t = None                                 # last own stage 1 reading after separation
    for i in range(n):
        t = int(mt[i])
        to1 = to2 = False
        if cin[i]:
            if after[i]:                          # cinematic view: stage 2 speed L1, altitude R1
                if np.isfinite(l1[i]) or np.isfinite(r1[i]):
                    if _ok(st2, t, l1[i], r1[i]):
                        v2[i], h2[i], slot2[i], to2 = l1[i], r1[i], "cinema", True
                    else:
                        n_amb += 1
                        tainted.add(t)
                        unassigned.append((t, t))
                else:
                    slot2[i] = "cinema"
        elif not after[i]:                        # combined stack on the left pair
            lp = bool(np.isfinite(l1[i]) or np.isfinite(l2[i]))
            if lp and l1_int[i] and _ok(st1, t, l1[i], l2[i]):
                v1[i], h1[i], to1 = l1[i], l2[i], True
                v2[i], h2[i] = l1[i], l2[i]
                _push(hist, 3, t, l1[i], l2[i])
                _accept(st2, t, l1[i], l2[i])
            else:                                 # frame gives nothing to either stage
                g[i] = np.nan
                g2[i] = np.nan
                if lp or np.isfinite(r1[i]) or np.isfinite(r2[i]):
                    tainted.add(t)
                    unassigned.append((t, t))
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
            # director edit: a lone left pair continuing stage 2 is the normal one-vehicle layout,
            # not a swap; only frames counted as swapped (two pairs on swapped sides, or a lone
            # right pair given to stage 1) are tainted for it
            swapped = (lp and rp and (lt == 2 or rt == 1)) or (rp and not lp and rt == 1)
            # physical plausibility against the receiving stage's last accepted sample
            if lt == 1 and not _ok(st1, t, l1[i], l2[i]):
                lt, unused = 0, True
            elif lt == 2 and not _ok(st2, t, l1[i], l2[i]):
                lt, unused = 0, True
            if rt == 1 and not _ok(st1, t, vr, hr):
                rt, unused = 0, True
            elif rt == 2 and not _ok(st2, t, vr, hr):
                rt, unused = 0, True
            n_amb += int(unused)
            if unused:
                unassigned.append((t, t))
            if unused or swapped:
                tainted.add(t)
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
            _accept(st1, t, v1[i], h1[i])
            if after[i] and (np.isfinite(v1[i]) or np.isfinite(h1[i])):
                own1_t = t
        if to2:
            own2[i] = bool(np.isfinite(v2[i]) or np.isfinite(h2[i]))
            _push(hist, 2, t, v2[i], h2[i])
            _push(hist, 3, t, v2[i], h2[i])
            _accept(st2, t, v2[i], h2[i])
    # round 9 (director, F4): the same unverifiable pairing at or after separation, where one
    # side shows an integer speed without an altitude and the other an integer speed: a swap
    # of the two pairs there can itself supply the missing altitude and confirm separation
    # (the frames from sep on include the confirming ones), so such frames withhold
    # stage_sep and SES-1 (pipeline), are listed with the pre-separation ones, and give
    # nothing to either stage (tainted), since either pairing may be the wrong one.
    with np.errstate(invalid="ignore"):
        one_alt = np.isfinite(l2) != np.isfinite(r2)
        # Only treat as unverifiable swap if the two speeds could physically swap
        # (e.g. not when R1 > STAGE1_MAX_KMH and L1 <= STAGE1_MAX_KMH, where R1 cannot be stage 1).
        unambig_sep = (r1 > STAGE1_MAX_KMH) & (l1 <= STAGE1_MAX_KMH)
        dual_after = (~cin & after & l1_int & r1_int & np.isfinite(l1) & np.isfinite(r1)
                      & one_alt & ~unambig_sep)
    for i in np.flatnonzero(dual_after):
        v1[i] = h1[i] = v2[i] = h2[i] = np.nan
        t = int(mt[i])
        tainted.add(t)
        unassigned.append((t, t))
    s1 = _frame(mt, v1, h1, g, slot1, sep)
    out = {"stage1": s1}
    if own2.any():                                # no own stage 2 readings: no stage2 track
        out["stage2"] = _frame(mt, v2, h2, g2, slot2, sep)
    # round 8 (director): before separation a frame that shows an integer speed on BOTH sides
    # (left = stack, right R1 = stage 2 speed without R2 yet) cannot be checked for a speed
    # swap: the two values are within about 1.5 percent and each continues its own history
    # inside the fit tolerance. Such frames are listed so that the pipeline can warn.
    with np.errstate(invalid="ignore"):
        dual = ~cin & ~after & l1_int & r1_int & np.isfinite(l1) & np.isfinite(r1)
    dual = dual | dual_after
    dual_t = sorted(int(x) for x in mt[dual])
    dual_gap = float(np.max(np.abs(r1[dual] - l1[dual]))) if dual.any() else 0.0
    for df in out.values():
        df.attrs["dual_speed_t"] = dual_t
        df.attrs["dual_speed_gap"] = dual_gap
        df.attrs["dual_after_sep_t"] = sorted(int(x) for x in mt[dual_after])
        df.attrs["stage_sep"] = sep
        df.attrs["left_ambiguous"] = int(n_amb)
        df.attrs["swapped"] = int(n_swap)
        df.attrs["tainted_t"] = sorted(int(x) for x in tainted)
        df.attrs["unassigned"] = sorted(set(unassigned))
    return out


def _starship(d):
    """Starship overlay rows -> {"booster": track, "ship": track}.

    Before separation the right pair is the combined stack (ship, plus a copy for
    the booster). From separation on R1 is the ship speed and a simultaneous left
    pair the booster; a left pair alone goes to the one stage whose recent history
    it fits. Every assigned sample must pass plausible() against the last accepted
    sample of its stage; anything else goes to no stage and its second is tainted."""
    mt = d["mt"].to_numpy(int)
    l1, l2, r1, r2 = (_nums(d, s) for s in ("L1", "L2", "R1", "R2"))
    ln, rn = np.isfinite(l1), np.isfinite(r1)
    sep = _first_confirmed(mt, ln & rn)
    n = len(d)
    bv, bh, sv, sh = (np.full(n, np.nan) for _ in range(4))
    bs, ss = np.full(n, None, object), np.full(n, None, object)
    B, S = 1, 2                                   # history keys: booster, ship
    hist = {(s, q): ([], []) for s in (B, S) for q in ("v", "h")}
    stb, sts = _new_state(), _new_state()
    tainted = set()
    unassigned = []

    def drop(t):
        tainted.add(t)
        unassigned.append((t, t))

    for i in range(n):
        t = int(mt[i])
        l2n, r2n = bool(np.isfinite(l2[i])), bool(np.isfinite(r2[i]))
        if sep is None or t < sep:                # combined stack on R1/R2
            if rn[i] or r2n:
                if _ok(sts, t, r1[i], r2[i]):
                    sv[i], sh[i], ss[i] = r1[i], r2[i], STACK_SLOT
                    bv[i], bh[i], bs[i] = r1[i], r2[i], STACK_SLOT
                    # director edit: only the ship continues the stack history; after hot
                    # staging these rows are the ship, so the booster starts its own history
                    # at its first own reading (its copies are trimmed to MECO by the pipeline)
                    _accept(sts, t, r1[i], r2[i])
                    _push(hist, S, t, r1[i], r2[i])
                else:
                    drop(t)
            elif ln[i] or l2n:                    # left readings before separation: no owner
                drop(t)
        elif rn[i]:                               # ship speed on R1, booster on the left
            bad = False
            if _ok(sts, t, r1[i], np.nan):
                sv[i], ss[i] = r1[i], "R"
                _accept(sts, t, r1[i], np.nan)
                _push(hist, S, t, r1[i], np.nan)
            else:
                bad = True
            if ln[i] or l2n:
                if _ok(stb, t, l1[i], l2[i]):
                    bv[i], bh[i], bs[i] = l1[i], l2[i], "L"
                    _accept(stb, t, l1[i], l2[i])
                    _push(hist, B, t, l1[i], l2[i])
                else:
                    bad = True
            if bad:
                drop(t)
        elif ln[i]:                               # left pair alone: owner by history fit
            # director edit: a stage without readings in the last LEFT_HIST_S cannot be
            # continued within the fixed tolerance, so it does not fit (_fits is False).
            # As in _left_owner for Falcon, a left speed above STAGE1_MAX_KMH is never the
            # booster (recovers Ship after a webcast clock dropout across the catch switch).
            owner = 0
            if np.isfinite(l1[i]) and l1[i] > STAGE1_MAX_KMH:
                owner = S
            else:
                fb = _fits(hist[(B, "v")], hist[(B, "h")], t, l1[i], l2[i])
                fs = _fits(hist[(S, "v")], hist[(S, "h")], t, l1[i], l2[i])
                if fb and not fs:
                    owner = B
                elif fs and not fb:
                    owner = S
            if owner == B and _ok(stb, t, l1[i], l2[i]):
                bv[i], bh[i], bs[i] = l1[i], l2[i], "L"
                _accept(stb, t, l1[i], l2[i])
                _push(hist, B, t, l1[i], l2[i])
            elif owner == S and _ok(sts, t, l1[i], l2[i]):
                sv[i], sh[i], ss[i] = l1[i], l2[i], "L"
                _accept(sts, t, l1[i], l2[i])
                _push(hist, S, t, l1[i], l2[i])
            else:                                 # stage identity uncertain: assign to neither
                drop(t)
        elif l2n or r2n:                          # lone altitude without a speed: no owner
            drop(t)
    nan = np.full(n, np.nan)
    result = {"booster": _frame(mt, bv, bh, nan, bs, sep), "ship": _frame(mt, sv, sh, nan, ss, sep)}
    for df in result.values():
        df.attrs["stage_sep"] = sep
        df.attrs["left_ambiguous"] = 0
        df.attrs["swapped"] = 0
        df.attrs["tainted_t"] = sorted(int(x) for x in tainted)
        df.attrs["unassigned"] = sorted(set(unassigned))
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
