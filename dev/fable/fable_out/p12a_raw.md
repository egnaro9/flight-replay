=== FILE: flightreplay/timebase.py ===
```python
"""Time base: map video seconds to mission seconds using the on-screen mission clock.

Mission time = video_t - offset. The clock sign glyph is rarely read, so the fit
uses the unsigned clock (clock_abs) and a mode search that is robust to misreads,
countdown strips and holds. fit_segments / apply_segments give a piecewise time
base (one offset per segment) that survives stream stalls and flags replays,
short clock glitches and clockless footage whose gauge values do not continue
the clocked footage around it.
"""
import re

import numpy as np
import pandas as pd

TOL_S = 1.5
BRACKET_S = 300    # director edit (was 10): a clockless strip is used when consistent clocks of the same segment lie on both sides within 300 s; a stall in between would have changed the offset
REPLAY_OVERLAP_S = 0     # any mission time overlap with another segment is a replay (director edit, was 5)
UNUSABLE_FRAC = 0.10
UNBRACKETED_RUN_WARN = 10   # warn for every run of at least this many consecutive unbracketed strips
SHORT_RUN_S = 10         # bracketed clockless runs longer than this many strips need gauge continuity
GLITCH_MAX_N = 30        # a segment shorter than this between two agreeing segments is a clock glitch
JUMP_KMH_PER_S = 6.0 * 9.80665 * 3.6   # 6 g in km/h per second
JUMP_KM_PER_S = 3.0      # altitude change bound in km per second
JUMP_PAD_S = 2.0         # seconds added to dt in the continuity bound
JUMP_REL = 0.02          # plus 2 percent of the larger value
SPEED_SLOTS, ALT_SLOTS = ("L1", "R1"), ("L2", "R2")
GAUGE_SLOTS = ("L1", "L2", "R1", "R2")
REASONS = ("ok", "clock_mismatch", "unbracketed", "replay", "clockless_jump")
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
_INT_RE = re.compile(r"\d+")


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


# ---------------------------------------------------------------- gauge continuity

def _parse_gauge(x):
    """(value, is_integer) of one slot reading; (NaN, False) if not numeric."""
    if x is None or isinstance(x, bool):
        return np.nan, False
    if isinstance(x, str):
        s = x.strip()
        if _NUM_RE.fullmatch(s):
            return float(s), bool(_INT_RE.fullmatch(s))
        return np.nan, False
    if isinstance(x, (int, float, np.integer, np.floating)):
        v = float(x)
        if np.isfinite(v):
            return v, bool(v == round(v))
    return np.nan, False


def _gauge_arrays(readings):
    """Dict slot -> (values, is_integer) plus "cinema" -> bool array, or None when
    the frame has none of the gauge columns (continuity cannot be evaluated)."""
    if not any(s in readings for s in GAUGE_SLOTS):
        return None
    n = len(readings)
    out = {}
    for s in GAUGE_SLOTS:
        val, isint = np.full(n, np.nan), np.zeros(n, bool)
        if s in readings:
            for i, x in enumerate(readings[s].tolist()):
                val[i], isint[i] = _parse_gauge(x)
        out[s] = (val, isint)
    if "cinema" in readings:
        out["cinema"] = np.array([bool(x) if isinstance(x, (bool, np.bool_)) else False
                                  for x in readings["cinema"].tolist()], bool)
    else:
        out["cinema"] = np.zeros(n, bool)
    return out


def _link(g, t, a, b):
    """Gauge continuity between strips a and b: "ok", "jump" or "none" (no slot has a
    comparable value in both). Speed slots need integer values on both sides and may
    change by 6 g * (dt + 2 s) plus 2 percent of the larger value; altitude slots by
    3 km/s * (dt + 2 s) plus 2 percent."""
    cin = g["cinema"]
    if cin[a] != cin[b]:
        return "none"                       # different layouts: slots mean different things
    slots = ("L1",) if cin[a] else GAUGE_SLOTS
    dt = abs(float(t[b]) - float(t[a])) + JUMP_PAD_S
    seen = False
    for s in slots:
        val, isint = g[s]
        x, y = val[a], val[b]
        if not (np.isfinite(x) and np.isfinite(y)):
            continue
        if s in SPEED_SLOTS:
            if not (isint[a] and isint[b]):
                continue
            lim = JUMP_KMH_PER_S * dt
        else:
            lim = JUMP_KM_PER_S * dt
        seen = True
        if abs(y - x) > lim + JUMP_REL * max(abs(x), abs(y)):
            return "jump"
    return "ok" if seen else "none"


def _mark_clockless_jumps(t, off, has, reason, g):
    """Set reason "clockless_jump" (in place) on bracketed clockless runs longer than
    SHORT_RUN_S strips whose gauge values do not continue the clocked strips on both
    sides, and on inner parts of accepted runs that are cut off from both edges by a
    jump. Runs with no gauge value at all, and runs that end before liftoff, carry
    nothing that could be taken for a measurement and are left unchanged."""
    order = np.argsort(t, kind="stable")
    is_ok = np.array([x == "ok" for x in reason[order]], bool)
    free = is_ok & ~has[order]
    apos = np.flatnonzero(is_ok & has[order])
    any_val = np.zeros(len(t), bool)
    for s in GAUGE_SLOTS:
        any_val |= np.isfinite(g[s][0])
    edges = np.flatnonzero(np.diff(np.r_[False, free, False]))
    for a, b in zip(edges[::2].tolist(), edges[1::2].tolist()):
        if b - a <= SHORT_RUN_S:
            continue
        run = order[a:b]
        if not any_val[run].any():
            continue
        if not (t[run[-1]] - off[run[-1]] >= -0.5):
            continue
        k = int(np.searchsorted(apos, a))
        left = order[apos[k - 1]] if k > 0 else None
        right = order[apos[k]] if k < len(apos) else None
        good = (left is not None and right is not None
                and _link(g, t, left, run[0]) == "ok"
                and _link(g, t, run[-1], right) == "ok")
        if not good:
            reason[run] = "clockless_jump"
            continue
        cut = [j for j in range(1, len(run)) if _link(g, t, run[j - 1], run[j]) == "jump"]
        if cut:
            reason[run[cut[0]:cut[-1]]] = "clockless_jump"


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


def _classify(t, ca, segments, tol, bracket_s, gauges=None):
    """(offset per strip, reason per strip) for the given segments. With gauges
    (from _gauge_arrays) long bracketed clockless runs are checked for continuity."""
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
    if gauges is not None:
        _mark_clockless_jumps(t, off, has, reason, gauges)
    return off, reason


def _reason_runs(t, reason, name):
    """(n, t_first, t_last) for every run of consecutive strips with the given
    reason, in video time order."""
    order = np.argsort(t, kind="stable")
    hit = np.array([x == name for x in reason[order]], bool)
    edges = np.flatnonzero(np.diff(np.r_[False, hit, False]))
    return [(int(b - a), float(t[order[a]]), float(t[order[b - 1]]))
            for a, b in zip(edges[::2], edges[1::2])]


def _unbracketed_runs(t, reason):
    """(n, t_first, t_last) for every run of consecutive unbracketed strips."""
    return _reason_runs(t, reason, "unbracketed")


def _merge_glitches(t, starts, offs, tol):
    """Remove clock glitch segments: a segment with fewer than GLITCH_MAX_N strips
    whose two neighbours agree on the offset within tol. The neighbours merge into
    one segment. Returns (starts, offs, glitches) with glitches = [(t_first, t_last,
    clock error in s)]."""
    starts, offs, found = list(starts), list(offs), []
    fin = t[np.isfinite(t)]
    k = 1
    while k < len(starts) - 1:
        in_k = (fin >= starts[k]) & (fin < starts[k + 1])
        if int(in_k.sum()) < GLITCH_MAX_N and abs(offs[k - 1] - offs[k + 1]) <= tol:
            ta = float(fin[in_k].min()) if in_k.any() else float(starts[k])
            tb_ = float(fin[in_k].max()) if in_k.any() else float(starts[k])
            found.append((ta, tb_, float(offs[k - 1] - offs[k])))
            del starts[k:k + 2]
            del offs[k:k + 2]
            k = max(k - 1, 1)
        else:
            k += 1
    return starts, offs, found


def fit_segments(readings, tol=TOL_S, min_run=5):
    """Piecewise time base. Returns (segments, info).

    Each segment is {"t0", "t1", "offset", "n_clock", "n_mismatch"} plus "mt0", "mt1"
    (mission time range of its consistent clock readings) and "replay". A new segment
    needs min_run consecutive clock readings agreeing on a different offset; isolated
    disagreeing readings stay in the current segment as mismatches. A segment shorter
    than GLITCH_MAX_N strips between two segments that agree with each other is a
    clock glitch: it is removed, its neighbours merge and its strips become
    clock_mismatch. When two segments overlap in mission time the one with fewer
    strips is the replay (ties: the later one)."""
    t, ca = _t_and_clock(readings)
    gauges = _gauge_arrays(readings)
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
    starts, offs, glitches = _merge_glitches(t, starts, offs, tol)

    segs = [{"t0": s, "offset": float(o)} for s, o in zip(starts, offs)]
    idx, off = _seg_index(t, segs)
    has, cons = np.isfinite(ca), _consistent(t, ca, off, tol)
    n_in = []
    for k, s in enumerate(segs):
        in_k = (idx == k) & np.isfinite(t)
        tk, mk = t[in_k], np.round(t[in_k & cons] - s["offset"])
        n_in.append(int(in_k.sum()))
        s.update({"t0": float(tk.min()), "t1": float(tk.max()),
                  "n_clock": int((in_k & has).sum()),
                  "n_mismatch": int((in_k & has & ~cons).sum()),
                  "mt0": int(mk.min()) if len(mk) else None,
                  "mt1": int(mk.max()) if len(mk) else None,
                  "replay": False})
    for k, s in enumerate(segs):
        for j, e in enumerate(segs[:k]):
            if s["replay"]:
                break
            if e["replay"] or s["mt0"] is None or e["mt0"] is None:
                continue
            if min(s["mt1"], e["mt1"]) - max(s["mt0"], e["mt0"]) > REPLAY_OVERLAP_S:
                if n_in[k] <= n_in[j]:
                    s["replay"] = True
                else:
                    e["replay"] = True
    segs[0]["t0"] = float(np.nanmin(t))

    _, reason = _classify(t, ca, segs, tol, BRACKET_S, gauges)
    counts = {k: int((reason == k).sum()) for k in REASONS}
    n = int(len(t))
    warns = []
    for a, b in zip(segs[:-1], segs[1:]):
        warns.append(f"stream gap or stall: mission clock offset changed by "
                     f"{b['offset'] - a['offset']:+.0f} s at video t {b['t0']:.0f}")
    for s in segs:
        if s["replay"]:
            warns.append(f"replay: video t {s['t0']:.0f} to {s['t1']:.0f} repeats mission time "
                         f"{s['mt0']} to {s['mt1']} s that a longer part of the video also "
                         "covers; these strips are not used")
    for ta, tb_, err in glitches:
        warns.append(f"clock glitch: video t {ta:.0f} to {tb_:.0f} read a clock off by "
                     f"{err:+.0f} s; not used")
    jump_runs = _reason_runs(t, reason, "clockless_jump")
    for n_run, ta, tb_ in jump_runs:
        warns.append(f"HIGH: clockless jump: {n_run} strips at video t {ta:.0f} to {tb_:.0f} "
                     "have no readable clock and their gauge values do not continue the "
                     "clocked strips around them (possibly a replay with the clock hidden); "
                     "not used")
    bad = counts["clock_mismatch"] + counts["unbracketed"] + counts["clockless_jump"]
    if n and bad / n > UNUSABLE_FRAC:
        warns.append(f"{bad} of {n} strips ({100.0 * bad / n:.0f} percent) have a mission clock "
                     "that disagrees with the time base or is unreadable without consistent "
                     "readings close by; they are not used")
    for n_run, ta, tb_ in _unbracketed_runs(t, reason):
        if n_run >= UNBRACKETED_RUN_WARN:
            warns.append(f"{n_run} strips at video t {ta:.0f} to {tb_:.0f} have no readable "
                         "clock and no consistent clocks on both sides; not used. Normal before "
                         "the clock appears or after it goes away, but it can also be a replay "
                         "with the clock hidden")  # director edit: wording
    if fallback:
        warns.append(f"no readable clock run: fewer than {min_run} consecutive agreeing mission "
                     "clock readings; the time base uses the most common offset only")
    n_noclock = int((~has).sum())
    if n and n_noclock / n > 0.5:
        warns.append(f"no readable clock in {n_noclock} of {n} strips")
    with np.errstate(invalid="ignore"):
        fl = np.round(t - off) >= 0
    frac_fl = float((reason[fl] != "ok").mean()) if fl.any() else 0.0
    high = (frac_fl > UNUSABLE_FRAC or any(s["replay"] for s in segs)
            or counts["clockless_jump"] > 0)
    if frac_fl > UNUSABLE_FRAC:
        warns.append(f"{100.0 * frac_fl:.0f} percent of in-flight strips cannot be placed on "
                     "the time base and are not used")
    info = {"offset": segs[0]["offset"], "n_strips": n, "n_clock": int(m.sum()),
            "n_segments": len(segs), "fallback_mode": bool(fallback), "reason_counts": counts,
            "in_flight_unusable_frac": round(frac_fl, 4), "warnings": warns,
            "clock_glitches": [{"t0": a, "t1": b, "clock_error_s": e} for a, b, e in glitches],
            "severity": "high" if high else ("warn" if warns else "ok")}
    return segs, info


def apply_segments(readings, segments, bracket_s=BRACKET_S):
    """Copy of readings with mt (int), clock_ok (bool) and tb_reason: "ok",
    "clock_mismatch", "unbracketed", "replay" or "clockless_jump". clock_ok is True
    only for "ok"."""
    if not segments:
        raise ValueError("no time base segments; cannot assign mission time")
    r = readings.copy()
    t, ca = _t_and_clock(r)
    off, reason = _classify(t, ca, list(segments), TOL_S, bracket_s, _gauge_arrays(r))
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
STAGE1_MAX_KMH = 12000   # Falcon: a left speed above this after separation is stage 2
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
    n = len(d)
    nan = np.full(n, np.nan)
    stack = ~cin
    # overlay G: one decimal, below 10. Before separation it belongs to the stack
    # (both tracks); after separation a non-integer R1 is the stage 2 G, never a speed.
    r1_g = stack & ~r1_int & np.isfinite(r1) & (r1 < 10)
    g = np.where(r1_g & ~after, r1, nan)
    g2 = np.where(r1_g, r1, nan)
    # after separation: a left pair is stage 2 (alone on the left, for example after
    # SECO) only when the right pair shows no stage 2 speed or altitude and the left
    # speed is above STAGE1_MAX_KMH. Speed continuity with the last stage 2 reading is
    # not used: just after separation both vehicles have nearly the same speed.
    with np.errstate(invalid="ignore"):
        left2 = (after & ~cin & ~r1_int & np.isfinite(l1) & ~np.isfinite(r2)
                 & (l1 > STAGE1_MAX_KMH))
    s1m = stack & ~left2
    s1 = _frame(mt, np.where(s1m, l1, nan), np.where(s1m, l2, nan), g,
                np.full(n, "L", object), sep)
    out = {"stage1": s1}
    c2, r2m = cin & after, stack & after & ~left2
    r1_speed = np.where(r1_int, r1, nan)
    v2 = np.where(c2 | left2, l1, np.where(r2m, r1_speed, np.where(stack, l1, nan)))
    h2 = np.where(c2, r1, np.where(left2, l2, np.where(r2m, r2, np.where(stack, l2, nan))))
    slot2 = np.where(c2, "cinema",
                     np.where(left2, "L", np.where(r2m, "R", STACK_SLOT))).astype(object)
    own2 = (c2 | r2m | left2) & (np.isfinite(v2) | np.isfinite(h2))
    if own2.any():                                # no own stage 2 readings: no stage2 track
        out["stage2"] = _frame(mt, v2, h2, g2, slot2, sep)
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
    the booster readout appears). Falcon stage2 rows read from the left pair after
    separation (speed above STAGE1_MAX_KMH, no right pair) carry source_slot "L".
    Only mt >= 0 is used; duplicate mt keep the first strip."""
    if family not in FAMILY_TRACKS:
        raise ValueError("family must be 'falcon' or 'starship'")
    d = _prep(r)
    return _falcon(d) if family == "falcon" else _starship(d)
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


def _telemetry_path(o):
    """Path of the telemetry.json for a run directory or file argument, or None."""
    src = Path(o)
    src = src / "telemetry.json" if src.is_dir() else src
    return src if src.is_file() else None


def _first_missing(outs):
    return next((o for o in outs if _telemetry_path(o) is None), None)


def _bundle(outs, dest):
    """Copy the telemetry.json of each run into dest and write index.json.
    Returns 0, or 2 (nothing written) when a run directory does not exist."""
    bad = _first_missing(outs)
    if bad is not None:
        print(f"error: run directory not found: {bad}", file=sys.stderr)
        return 2
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    index = []
    for o in outs:
        src = _telemetry_path(o)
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
    return 0


VIEWER_DIR = Path(__file__).resolve().parent.parent / "viewer"


def _view(outs, port, open_browser):
    """Serve the static viewer; with run directories, show those flights instead of the demo data."""
    import functools
    import http.server
    import tempfile
    import threading
    import webbrowser
    bad = _first_missing(outs or [])
    if bad is not None:
        print(f"error: run directory not found: {bad}", file=sys.stderr)
        return 2
    if not (VIEWER_DIR / "index.html").exists():
        print(f"viewer not found at {VIEWER_DIR}; run from a clone of the repository", file=sys.stderr)
        return 2
    data_dir = VIEWER_DIR / "data"
    if outs:
        data_dir = Path(tempfile.mkdtemp(prefix="flightreplay_view_"))
        rc = _bundle(outs, data_dir)
        if rc:
            return rc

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
        return _bundle(a.outs, a.out)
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

=== FILE: flightreplay/physics.py ===
```python
"""Physics: track cleaning, altitude model fill, derived quantities, ground track, events.

All tracks are on a 1 s mission-time grid (column mt). Speeds are km/h as shown on
the overlay (taken as Earth-relative), altitudes km.
"""
import warnings

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view
from scipy.interpolate import PchipInterpolator
from scipy.optimize import brentq
from scipy.signal import savgol_filter

from .vehicles import FAMILY_TRACKS

G0 = 9.80665
R_SPHERE = 6371.0
A_MAX_G, V_MAX_KMH, H_MAX_KM = 6.0, 32000.0, 450.0
MAX_GAP_S, SG_WIN, SG_POLY = 5, 7, 2
ALT_RATE_WIN = 21        # Savitzky-Golay window (s) for the altitude rate
GAMMA_SMOOTH_S = 9       # centred rolling mean on gamma
GAMMA_WIN_S = 10         # window before/after an altitude gap used to estimate gamma
EXTRAP_MAX_S = 30        # cap for constant-gamma extrapolation without right anchor
V_MIN_KMS = 0.05         # below this speed gamma is undefined (vertical near liftoff)
MAX_SPEED_HOLE_S, MAX_SPEED_HOLE_FRAC = 30, 0.4
MECO_HI, MECO_LO, MECO_WITHIN_S, MECO_FALLBACK_LIMIT_S = 1.2, 0.6, 5, 400
MECO_MIN_S = 90          # the first sustained drop at or after this time is MECO
SECO_AFTER_S, SECO_HI, SECO_LO, SECO_QUIET_S, SECO_LAG_S = 300, 0.6, 0.25, 5, 10
SECO_QUIET_END_S = 3     # quiet run may be this short if it lasts to the end of data
SUSTAIN_S = 5
RECOVER_G = 0.6          # proper g level for hot staging / second stage engine start
HOT_STAGE_WITHIN_S = 60  # hot staging is searched this long after MECO
STACK_KEEP_S = 3         # copied stack rows are kept up to MECO + this
TRACK_KINDS = ("stage1", "stage2", "booster", "ship")

# cleaning: forward-gated continuity
ANCHOR_MIN_N, ANCHOR_EARLY_S = 5, 30
REANCHOR_N, REANCHOR_AHEAD_S = 8, 10
ISLAND_MAX_N = 15        # short segment accepted after a gap is undone on re-anchor
V_ROUND_MS = 1.0 / 3.6   # display rounding of speed (1 km/h) in m/s
# cleaning: leave-one-out local fit
LOO_WIN_S, LOO_MIN_N, LOO_SIDE_N, LOO_PASSES = 6, 5, 2, 3
V_TOL_KMH, V_TOL_REL = 40.0, 0.005
H_TOL_KM, H_TOL_REL = 0.4, 0.006
KINK_G, KINK_PAD_S, KINK_TOL_X = 1.0, 4, 3.0
STUCK_N = 3
GATE_JITTER_S = 1.0     # gate allows one second of frame-timing jitter, only next to a stale (exactly repeated) frame

# US Standard Atmosphere 1976, geopotential layers up to 86 km geometric
R_USSA, GMR, R_AIR = 6356.766, 34.163195, 287.053
_HB = np.array([0.0, 11.0, 20.0, 32.0, 47.0, 51.0, 71.0, 84.852])
_LR = np.array([-6.5, 0.0, 1.0, 2.8, 0.0, -2.8, -2.0])
_HALF_PI = np.pi / 2.0


def _layer_bases():
    T, P = [288.15], [101325.0]
    for i in range(7):
        dh, L = _HB[i + 1] - _HB[i], _LR[i]
        Tn = T[i] + L * dh
        P.append(P[i] * (np.exp(-GMR * dh / T[i]) if L == 0 else (T[i] / Tn) ** (GMR / L)))
        T.append(Tn)
    return np.array(T), np.array(P)


_TB, _PB = _layer_bases()


def rho_ussa76(alt_km):
    """Air density in kg/m^3 at geometric altitude (km); 0 above 86 km."""
    z = np.clip(np.asarray(alt_km, float), 0.0, None)
    h = R_USSA * z / (R_USSA + z)
    i = np.clip(np.searchsorted(_HB, h, side="right") - 1, 0, 6)
    dh, L = h - _HB[i], _LR[i]
    T = _TB[i] + L * dh
    with np.errstate(all="ignore"):
        p = np.where(L == 0, _PB[i] * np.exp(-GMR * dh / _TB[i]),
                     _PB[i] * (T / _TB[i]) ** (-GMR / np.where(L == 0, 1.0, L)))
        rho = p / (R_AIR * T)
    return np.where(np.isnan(z), np.nan, np.where(z > 86.0, 0.0, rho))


def runs(mask):
    """List of (i, j) half-open index ranges of contiguous True runs."""
    edges = np.flatnonzero(np.diff(np.r_[False, np.asarray(mask, bool), False]))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def _neighbour_outliers(ok, viol):
    """Drop samples that violate viol(a, b) against BOTH nearest valid neighbours,
    iterating until stable. An end sample is dropped only if its sole neighbour
    is itself consistent with the next valid sample."""
    ok = ok.copy()
    while True:
        idx = np.flatnonzero(ok)
        if len(idx) < 3:
            return ok
        bad = np.array([viol(a, b) for a, b in zip(idx[:-1], idx[1:])], bool)
        flag = np.zeros(len(idx), bool)
        flag[1:-1] = bad[:-1] & bad[1:]
        flag[0] = bad[0] and not bad[1]
        flag[-1] = bad[-1] and not bad[-2]
        if not flag.any():
            return ok
        ok[idx[flag]] = False


def _mono_keep(y, rel, abs_tol):
    """Keep-mask of the longest non-decreasing chain (within tolerance), so a
    single high misread is removed instead of the good samples after it."""
    n = len(y)
    if n < 2:
        return np.ones(n, bool)
    best, prev = np.ones(n, int), np.full(n, -1)
    for i in range(1, n):
        cand = np.flatnonzero(y[i] >= y[:i] * (1.0 - rel) - abs_tol)
        if len(cand):
            j = cand[np.argmax(best[cand])]
            best[i], prev[i] = best[j] + 1, j
    keep = np.zeros(n, bool)
    i = n - 1 - int(np.argmax(best[::-1]))
    while i >= 0:
        keep[i] = True
        i = prev[i]
    return keep


def _fill(c, y, ok):
    """PCHIP-fill interior runs of at most MAX_GAP_S invalid samples."""
    out = np.where(ok, y, np.nan)
    status = np.where(ok, "read", np.where(np.isfinite(y), "dropped", "missing")).astype(object)
    idx = np.flatnonzero(ok)
    if len(idx) >= 2:
        f = PchipInterpolator(c[idx], y[idx])
        for a, b in zip(idx[:-1], idx[1:]):
            if 1 < b - a <= MAX_GAP_S + 1:
                out[a + 1:b] = f(c[a + 1:b])
                status[a + 1:b] = "filled"
    return out, status


def _sg_rate(y, win, shrink=False):
    """Savitzky-Golay first derivative (per second) over each contiguous finite run.
    Runs shorter than win use np.gradient, or a shrunken odd window if shrink."""
    d = np.full(len(y), np.nan)
    for i, j in runs(np.isfinite(y)):
        n = j - i
        w = win if n >= win else ((n if n % 2 else n - 1) if shrink else 0)
        if w >= 5:
            d[i:j] = savgol_filter(y[i:j], w, SG_POLY, deriv=1, delta=1.0)
        elif n >= 2:
            d[i:j] = np.gradient(y[i:j])
    return d


def _alt_step(*vals):
    """Display resolution (km) shared by the given finite altitude readings."""
    for s in (1.0, 0.1):
        if all(abs(x / s - round(x / s)) < 1e-6 for x in vals):
            return s
    return 0.0


def _speed_step(*vals):
    return 1.0


# ---------------------------------------------------------------- cleaning

def _anchor_run(c, idx, cons):
    """Inclusive positions (i, j) in idx of the trusted anchor run, or None.
    A run is a chain of readings at most MAX_GAP_S apart, each consistent with
    the next. The earliest run wins if it starts within ANCHOR_EARLY_S of the
    first reading, otherwise the longest."""
    if len(idx) < ANCHOR_MIN_N:
        return None
    link = np.array([(c[b] - c[a] <= MAX_GAP_S) and cons(a, b)
                     for a, b in zip(idx[:-1], idx[1:])], bool)
    cand = [(i, j) for i, j in runs(link) if j - i + 1 >= ANCHOR_MIN_N]
    if not cand:
        return None
    i, j = cand[0]
    if c[idx[i]] - c[idx[0]] <= ANCHOR_EARLY_S:
        return i, j
    return max(cand, key=lambda r: r[1] - r[0])


def _walk(c, order, start, cons, keep):
    """Walk away from the anchor through 'order' (grid indices in walking order).
    A reading is accepted only if consistent with the last accepted one. The
    chain re-anchors on REANCHOR_N consecutive mutually consistent rejects when
    no reading in the following REANCHOR_AHEAD_S would fit the old chain."""
    order = [int(k) for k in order]
    last, seg, protected, pend = int(start), [], True, []
    for pos, k in enumerate(order):
        if cons(last, k):
            if abs(c[k] - c[last]) > MAX_GAP_S:
                seg, protected = [], False
            keep[k] = True
            seg.append(k)
            last, pend = k, []
            continue
        pend = pend + [k] if (pend and cons(pend[-1], k)) else [k]
        if len(pend) < REANCHOR_N:
            continue
        fits_old = False
        for m in order[pos + 1:]:
            if abs(c[m] - c[k]) > REANCHOR_AHEAD_S:
                break
            if cons(last, m):
                fits_old = True
                break
        if fits_old:
            continue
        if not protected and 0 < len(seg) < ISLAND_MAX_N:
            keep[np.array(seg, int)] = False       # short island accepted across a gap
        keep[np.array(pend, int)] = True
        seg, protected, last, pend = list(pend), False, k, []


def _gate(c, ok, cons):
    """Forward-gated continuity from a trusted anchor run. Returns a keep-mask;
    unchanged ok if no anchor run exists."""
    idx = np.flatnonzero(ok)
    anc = _anchor_run(c, idx, cons)
    if anc is None:
        return ok.copy()
    i, j = anc
    keep = np.zeros(len(ok), bool)
    keep[idx[i:j + 1]] = True
    _walk(c, idx[j + 1:], idx[j], cons, keep)
    _walk(c, idx[:i][::-1], idx[i], cons, keep)
    return keep


def _stuck(c, y, ok, step_fn, abs_tol, rel_tol, cons=None):
    """Flag all but the first sample of a run of at least STUCK_N identical
    consecutive readings when the bracketing readings imply a change across the
    run above 2 display steps and above the tolerance. With cons, the reading
    before the run must be consistent with the run start (pre-gate use)."""
    ok = ok.copy()
    idx = np.flatnonzero(ok)
    if len(idx) < STUCK_N + 2:
        return ok
    vals = y[idx]
    same = np.r_[False, (vals[1:] == vals[:-1]) & (np.diff(c[idx]) <= MAX_GAP_S)]
    for i, j in runs(same):
        a, b = i - 1, j - 1                        # first and last position of the run
        if b - a + 1 < STUCK_N or a == 0 or b == len(idx) - 1:
            continue
        p, q = idx[a - 1], idx[b + 1]
        if cons is not None and not cons(p, idx[a]):
            continue
        rate = (y[q] - y[p]) / (c[q] - c[p])
        change = abs(rate) * (c[idx[b]] - c[idx[a]])
        step = step_fn(y[p], vals[a], y[q]) or 0.1
        if change > 2.0 * step and change > max(abs_tol, rel_tol * abs(vals[a])):
            ok[idx[a + 1:b + 1]] = False
    return ok


def _kink_mask(c, y, ok, thresh):
    """True within KINK_PAD_S of a sharp slope change: median of the 3 one-second
    differences before a sample versus after it differ by more than thresh.
    Needs 3 consecutive accepted readings on each side; robust to one misread."""
    n = len(c)
    mask = np.zeros(n, bool)
    if n < 7:
        return mask
    d = np.diff(np.where(ok, y, np.nan))
    win = sliding_window_view(d, 3)
    fin = np.isfinite(win).all(axis=1)
    med = np.where(fin, np.median(np.where(np.isfinite(win), win, 0.0), axis=1), np.nan)
    with np.errstate(invalid="ignore"):
        hit = np.flatnonzero(np.abs(med[3:] - med[:-3]) > thresh) + 3
    for i in hit:
        mask[max(i - KINK_PAD_S, 0):i + KINK_PAD_S + 1] = True
    return mask


def _loo_filter(c, y, ok, abs_tol, rel_tol, step_fn, kink):
    """Leave-one-out quadratic fit residual filter. Each accepted reading is
    compared with a quadratic fitted to the other accepted readings within
    LOO_WIN_S. Only the worst flagged reading per window is removed per pass."""
    ok = ok.copy()
    for _ in range(LOO_PASSES):
        idx = np.flatnonzero(ok)
        if len(idx) < LOO_MIN_N + 1:
            break
        t, yy = c[idx], y[idx]
        lo = np.searchsorted(t, t - LOO_WIN_S, side="left")
        hi = np.searchsorted(t, t + LOO_WIN_S, side="right")
        score = np.zeros(len(idx))
        for p in range(len(idx)):
            a, b = int(lo[p]), int(hi[p])
            if p - a < LOO_SIDE_N or b - p - 1 < LOO_SIDE_N or b - a - 1 < LOO_MIN_N:
                continue
            sel = np.r_[a:p, p + 1:b]
            x, w = t[sel] - t[p], yy[sel]
            coef = np.polyfit(x, w, 2)
            scale = 1.4826 * float(np.median(np.abs(w - np.polyval(coef, x))))
            tol = max(abs_tol, rel_tol * abs(yy[p])) + 3.0 * scale
            tol = max(tol, 1.05 * step_fn(yy[p], *w))   # one display step is never a misread
            if kink[idx[p]]:
                tol *= KINK_TOL_X
            score[p] = abs(yy[p] - coef[2]) / tol
        flag = np.flatnonzero(score > 1.0)
        if not len(flag):
            break
        drop = [idx[p] for p in flag if score[p] >= score[lo[p]:hi[p]].max()]
        ok[np.array(drop, int)] = False
    return ok


def _clean_channel(c, y, ok, cons, mono, step_fn, abs_tol, rel_tol, kink, kink_thresh=None, gate_cons=None):
    """Full cleaning chain for one channel. mono = (t_until, rel, abs) or None.
    Returns (keep-mask, kink mask, stats)."""
    stats = {"valid": int(ok.sum())}
    cur = _neighbour_outliers(ok, lambda a, b: not cons(a, b))
    stats["neighbour"] = int(ok.sum() - cur.sum())
    n_prev = int(cur.sum())
    if mono is not None:
        w = np.flatnonzero(cur & (c <= mono[0]))
        cur[w[~_mono_keep(y[w], mono[1], mono[2])]] = False
    stats["monotonic"] = n_prev - int(cur.sum())
    n_prev = int(cur.sum())
    cur = _stuck(c, y, cur, step_fn, abs_tol, rel_tol, cons)
    n_stuck = n_prev - int(cur.sum())
    n_prev = int(cur.sum())
    cur = _gate(c, cur, gate_cons or cons)
    stats["gate"] = n_prev - int(cur.sum())
    n_prev = int(cur.sum())
    cur = _stuck(c, y, cur, step_fn, abs_tol, rel_tol)
    stats["stuck"] = n_stuck + n_prev - int(cur.sum())
    n_prev = int(cur.sum())
    if kink is None:
        kink = _kink_mask(c, y, cur, kink_thresh)
    cur = _loo_filter(c, y, cur, abs_tol, rel_tol, step_fn, kink)
    stats["residual"] = n_prev - int(cur.sum())
    stats["kept"] = int(cur.sum())
    return cur, kink, stats


def clean_track(df, track_kind):
    """Clean one raw track (columns mt, speed_kmh, alt_km, g_overlay, source_slot).

    Per channel: range; consistency against both neighbours (speed 6 g, altitude
    vertical rate against speed); early-ascent monotonicity; stuck-run detector;
    forward-gated continuity from a trusted anchor run (speed 6 g, with one second
    of timing jitter only next to a stale, exactly repeated frame); leave-one-out
    local quadratic residual filter (tolerance widened near acceleration kinks).
    Gaps up to MAX_GAP_S are PCHIP-filled. Status values: read, filled, dropped,
    missing. Per-filter drop counts are stored in attrs["clean_stats"].
    """
    if track_kind not in TRACK_KINDS:
        raise ValueError(f"track_kind must be one of {TRACK_KINDS}")
    d = df.dropna(subset=["mt"]).copy()
    if d.empty:
        raise ValueError(f"track '{track_kind}' has no rows")
    d["mt"] = d["mt"].round().astype(int)
    d = d.drop_duplicates("mt", keep="first").set_index("mt").sort_index()
    d = d.reindex(np.arange(d.index.min(), d.index.max() + 1))
    c = d.index.to_numpy(float)
    rv = pd.to_numeric(d["speed_kmh"], errors="coerce").to_numpy(float)
    rh = pd.to_numeric(d["alt_km"], errors="coerce").to_numpy(float)
    n, early = len(d), c[0] <= 30          # early-ascent filters need the liftoff phase
    t_asc = max(c[0], 0.0)

    ms = rv / 3.6
    # stale frame: the raw speed is finite and exactly equal to the raw speed one
    # second before or after (a repeated restream frame)
    stale = np.zeros(n, bool)
    if n > 1:
        fin_v = np.isfinite(rv)
        same = fin_v[1:] & fin_v[:-1] & (rv[1:] == rv[:-1])
        stale[1:] |= same
        stale[:-1] |= same

    def v_cons(a, b):
        return abs(ms[b] - ms[a]) <= A_MAX_G * G0 * abs(c[b] - c[a]) + V_ROUND_MS

    def v_gate(a, b):
        # Director change: real stale or repeated restream frames shift a reading by one
        # second, which made correct booster entry-burn readings (about 6 g) fail a strict
        # 6 g gate on the 2023 webcast. The gate tolerates one second of timing jitter, but
        # only where a stale frame is detected at a, at b or between them; otherwise it is
        # the plain 6 g bound.
        lo, hi = (a, b) if a <= b else (b, a)
        jitter = GATE_JITTER_S if stale[lo:hi + 1].any() else 0.0
        return abs(ms[b] - ms[a]) <= A_MAX_G * G0 * (abs(c[b] - c[a]) + jitter) + V_ROUND_MS

    ok = np.isfinite(rv) & (rv >= 0) & (rv <= V_MAX_KMH)
    ok, kink, st_v = _clean_channel(c, rv, ok, v_cons,
                                    (t_asc + 120, 0.015, 0.0) if early else None,
                                    _speed_step, V_TOL_KMH, V_TOL_REL, None,
                                    KINK_G * G0 * 3.6, gate_cons=v_gate)
    v, vs = _fill(c, rv, ok)
    vk = v / 3600.0

    def h_cons(a, b):
        if a > b:
            a, b = b, a
        span = vk[a:b + 1]
        fin = np.isfinite(span)
        if not fin.any():
            return True
        dt = c[b] - c[a]
        vmax = span[fin].max()
        if not fin.all():                  # speed may have grown inside the hole
            vmax += A_MAX_G * G0 * dt / 1000.0
        lim = 1.05 * vmax * dt + 0.2 + _alt_step(rh[a], rh[b])
        return abs(rh[b] - rh[a]) <= lim

    ok = np.isfinite(rh) & (rh >= 0) & (rh <= H_MAX_KM)
    ok, _, st_h = _clean_channel(c, rh, ok, h_cons,
                                 (t_asc + 90, 0.0, 0.15) if early else None,
                                 _alt_step, H_TOL_KM, H_TOL_REL, kink)
    h, hs = _fill(c, rh, ok)

    g = np.full(n, np.nan)
    if track_kind in ("stage1", "stage2") and "g_overlay" in d:
        g = pd.to_numeric(d["g_overlay"], errors="coerce").to_numpy(float)
        g = np.where((g >= 0) & (g < 10), g, np.nan)
    slot = d["source_slot"].to_numpy(object) if "source_slot" in d else np.full(n, None, object)
    out = pd.DataFrame({"mt": d.index.to_numpy(int), "speed_kmh_raw": rv, "alt_km_raw": rh,
                        "speed_kmh": v, "alt_km": h, "speed_status": vs, "alt_status": hs,
                        "g_overlay": g, "source_slot": slot})
    out.attrs = dict(df.attrs)
    out.attrs["clean_stats"] = {"speed": st_v, "alt": st_h}
    return out


# ---------------------------------------------------------------- altitude model

def _gamma_fit(c, h, v, idx, ref):
    idx = idx[np.isfinite(h[idx]) & np.isfinite(v[idx])]
    if len(idx) < 3:
        return np.nan
    vm = v[idx].mean() / 3600.0
    if vm < 0.01:
        return np.nan
    slope = np.polyfit(c[idx] - c[ref], h[idx], 1)[0]
    return float(np.arcsin(np.clip(slope / vm, -1.0, 1.0)))


def _gamma_before(c, h, v, a):
    """Flight path angle (rad) from a linear fit of altitude over the GAMMA_WIN_S
    seconds ending at index a: sin gamma = (dh/dt) / v. NaN if not estimable."""
    return _gamma_fit(c, h, v, np.arange(max(a - GAMMA_WIN_S, 0), a + 1), a)


def _gamma_after(c, h, v, b):
    """Mirror of _gamma_before over the GAMMA_WIN_S seconds starting at index b."""
    return _gamma_fit(c, h, v, np.arange(b, min(b + GAMMA_WIN_S, len(h) - 1) + 1), b)


def _speed_through(seg):
    """Speed (km/s) over a gap for integration only. Holes of at most
    MAX_SPEED_HOLE_S each and MAX_SPEED_HOLE_FRAC in total are linearly
    interpolated (held flat at the ends). Returns (array, n_interpolated) or
    (None, 0) if not usable."""
    fin = np.isfinite(seg)
    if fin.all():
        return seg / 3600.0, 0
    if fin.sum() < 2:
        return None, 0
    holes = runs(~fin)
    if ((~fin).sum() > MAX_SPEED_HOLE_FRAC * len(seg)
            or max(j - i for i, j in holes) > MAX_SPEED_HOLE_S):
        return None, 0
    x = np.arange(len(seg), dtype=float)
    return np.interp(x, x[fin], seg[fin]) / 3600.0, int((~fin).sum())


def _climb(vk, gam):
    """Cumulative altitude change (km) of dh/dt = v sin(gamma) on a 1 s grid."""
    rate = vk * np.sin(gam)
    return np.r_[0.0, np.cumsum(0.5 * (rate[1:] + rate[:-1]))]


def _root(f, brackets=((-30.0, 60.0), (-89.0, 89.0))):
    for lo, hi in brackets:
        if f(lo) * f(hi) <= 0:
            return float(brentq(f, lo, hi))
    return None


def fill_altitude_model(df):
    """Fill altitude gaps longer than MAX_GAP_S by integrating dh/dt = v sin(gamma).

    Model fill: dh/dt = v sin(gamma), v = overlay speed (Earth-relative, km/h), gamma a smooth quadratic in time matched to the measured flight path angle before and after the gap and to the altitude readings at both ends. Not a measurement.

    Bridged gaps: gamma(tau) = gamma_a + (gamma_b - gamma_a) tau + k tau (1 - tau)
    with gamma_a, gamma_b from linear altitude fits over GAMMA_WIN_S before and
    after the gap and the curvature k solved so the integral reaches the right
    anchor (kind "bridge_quadratic"). If gamma_b is not estimable or no root
    exists, gamma is linear in time with gamma_b solved (kind "bridge_linear").
    Speed holes inside a gap (each at most MAX_SPEED_HOLE_S, total at most 40
    percent) are bridged linearly for the integration only. Trailing gaps:
    constant gamma_a for at most EXTRAP_MAX_S (kind "extrapolation"). Filled
    samples get alt_status "model". Returns (df, fills) with fills = [{t_a, t_b,
    kind, gamma_a_deg, gamma_b_deg, gamma_mid_deg, speed_interp_s}]. Gaps that
    cannot be filled raise a warning and stay NaN."""
    out = df.copy()
    out.attrs = dict(df.attrs)
    c = out["mt"].to_numpy(float)
    h = out["alt_km"].to_numpy(float).copy()
    v = out["speed_kmh"].to_numpy(float)
    status = out["alt_status"].to_numpy(object).copy()
    n, fills = len(out), []
    for i, j in runs(~np.isfinite(h)):
        a, b = i - 1, j
        if a < 0:
            continue
        ga = _gamma_before(c, h, v, a)
        if b >= n:                                   # no right anchor: extrapolate
            seg = v[a:min(n, a + EXTRAP_MAX_S + 1)]
            m = len(seg) if np.isfinite(seg).all() else int(np.argmin(np.isfinite(seg)))
            if not np.isfinite(ga) or m < 2:
                continue
            h[a + 1:a + m] = h[a] + _climb(seg[:m] / 3600.0, np.full(m, ga))[1:]
            status[a + 1:a + m] = "model"
            ga_deg = round(float(np.degrees(ga)), 3)
            fills.append({"t_a": int(c[a]), "t_b": int(c[a + m - 1]), "kind": "extrapolation",
                          "gamma_a_deg": ga_deg, "gamma_b_deg": ga_deg,
                          "gamma_mid_deg": ga_deg, "speed_interp_s": 0})
            continue
        if j - i <= MAX_GAP_S:
            continue
        vk, n_interp = _speed_through(v[a:b + 1])
        if vk is None:
            warnings.warn(f"altitude gap T+{int(c[a])}..{int(c[b])} s not filled: speed missing")
            continue
        tau = (c[a:b + 1] - c[a]) / (c[b] - c[a])
        target = h[b] - h[a]
        gb_m = _gamma_after(c, h, v, b)
        kind, gam = None, None
        if np.isfinite(ga) and np.isfinite(gb_m):
            def quad(k_deg):
                g = ga + (gb_m - ga) * tau + np.radians(k_deg) * tau * (1.0 - tau)
                return np.clip(g, -_HALF_PI, _HALF_PI)
            k = _root(lambda x: float(_climb(vk, quad(x))[-1] - target),
                      ((-45.0, 45.0), (-180.0, 180.0), (-400.0, 400.0)))
            if k is not None:
                kind, gam = "bridge_quadratic", quad(k)
        if kind is None:
            if np.isfinite(ga):
                def profile(gb_deg):
                    return ga + (np.radians(gb_deg) - ga) * tau
            else:                                    # no gamma_a estimate: constant gamma
                def profile(gb_deg):
                    return np.full(len(tau), np.radians(gb_deg))
            gb = _root(lambda x: float(_climb(vk, profile(x))[-1] - target))
            if gb is None:
                warnings.warn(f"altitude gap T+{int(c[a])}..{int(c[b])} s not filled: "
                              "no gamma root")
                continue
            kind, gam = "bridge_linear", profile(gb)
        h[a + 1:b] = h[a] + _climb(vk, gam)[1:-1]
        status[a + 1:b] = "model"
        fills.append({"t_a": int(c[a]), "t_b": int(c[b]), "kind": kind,
                      "gamma_a_deg": round(float(np.degrees(gam[0])), 3),
                      "gamma_b_deg": round(float(np.degrees(gam[-1])), 3),
                      "gamma_mid_deg": round(float(np.degrees(np.interp(0.5, tau, gam))), 3),
                      "speed_interp_s": n_interp})
    out["alt_km"], out["alt_status"] = h, status
    return out, fills


# ---------------------------------------------------------------- derived

def derived(df):
    """Add accel_g, gamma_deg, proper_g, q_kpa, downrange_km to a cleaned track.

    accel_g is the along-track kinematic acceleration dv/dt. proper_g adds the
    gravity component along the velocity vector: accel_g + (g_local/g0) sin(gamma),
    which is what an accelerometer aligned with the velocity would read."""
    out = df.copy()
    out.attrs = dict(df.attrs)
    mt = out["mt"].to_numpy(float)
    v = out["speed_kmh"].to_numpy(float)
    h = out["alt_km"].to_numpy(float)
    vk = v / 3600.0
    acc = _sg_rate(v / 3.6, SG_WIN) / G0
    hd = _sg_rate(h, ALT_RATE_WIN, shrink=True)                      # km/s
    with np.errstate(all="ignore"):
        sin_g = np.where(vk >= V_MIN_KMS, hd / vk, np.nan)
    gam = np.degrees(np.arcsin(np.clip(sin_g, -1.0, 1.0)))
    gam[(vk < V_MIN_KMS) & (mt <= 60)] = 90.0                        # vertical off the pad
    sm = pd.Series(gam).rolling(GAMMA_SMOOTH_S, center=True, min_periods=1).mean().to_numpy()
    gam = np.clip(np.where(np.isfinite(gam), sm, np.nan), -90.0, 90.0)
    g_rel = (R_SPHERE / (R_SPHERE + h)) ** 2
    out["accel_g"] = acc
    out["gamma_deg"] = gam
    out["proper_g"] = acc + g_rel * np.sin(np.radians(gam))
    out["q_kpa"] = 0.5 * rho_ussa76(h) * (v / 3.6) ** 2 / 1000.0
    # downrange: horizontal speed projected to the surface, integrated in time
    fin = np.isfinite(h)
    hf = np.interp(mt, mt[fin], h[fin]) if fin.any() else np.zeros(len(h))
    hd0 = np.where(np.isfinite(hd), hd, 0.0)
    vh = np.sqrt(np.maximum(vk ** 2 - hd0 ** 2, 0.0)) * R_SPHERE / (R_SPHERE + hf)
    dr, fv = np.full(len(v), np.nan), np.isfinite(vh)
    if fv.sum() >= 2:
        i0, i1 = np.flatnonzero(fv)[[0, -1]]
        vhi = np.interp(mt[i0:i1 + 1], mt[fv], vh[fv])
        dr[i0:i1 + 1] = np.r_[0.0, np.cumsum(0.5 * (vhi[1:] + vhi[:-1]))]
    out["downrange_km"] = dr
    return out


BOOST_G, BOOST_MIN_S, BOOST_AFTER_S, BOOST_WITHIN_S, BOOST_MERGE_S = 1.0, 5, 5, 120, 8


def apply_boostback(df, meco_t):
    """Signed downrange for a first stage that flies a boostback burn (director code).

    The overlay shows only the speed magnitude, so downrange_km integrates |v_h| and keeps
    growing during and after a boostback. A boostback is a sustained burn (proper_g above
    BOOST_G in magnitude for at least BOOST_MIN_S s; it is negative while the burn still opposes the velocity) starting between MECO + 5 s and MECO + 120 s. During
    it the horizontal velocity reverses; the reversal is taken at the speed minimum inside the
    burn, after which the horizontal speed is integrated with a negative sign (towards the
    launch site). Adds attrs["boostback"] = {t_start, t_end, t_flip} or None. Approximate: the
    real reversal is when the horizontal component, not the magnitude, passes through zero."""
    out = df.copy()
    out.attrs = dict(df.attrs)
    out.attrs["boostback"] = None
    if meco_t is None or "proper_g" not in out:
        return out
    mt = out["mt"].to_numpy(float)
    pg = out["proper_g"].to_numpy(float)
    v = out["speed_kmh"].to_numpy(float)
    win = (mt >= meco_t + BOOST_AFTER_S) & (mt <= meco_t + BOOST_WITHIN_S)
    burn = win & np.nan_to_num(np.abs(pg) > BOOST_G)   # thrust opposes velocity first, so |proper_g|
    merged = []
    for a, b in runs(burn):              # proper_g passes through zero at the reversal: merge
        if merged and a - merged[-1][1] <= BOOST_MERGE_S:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    rr = [(i, j) for i, j in merged if j - i >= BOOST_MIN_S]
    if not rr:
        return _boostback_in_gap(out, meco_t)
    i, j = rr[0]
    seg = np.where(np.isfinite(v[i:j]), v[i:j], np.inf)
    if not np.isfinite(seg).any():
        return out
    k = i + int(np.argmin(seg))
    dr = out["downrange_km"].to_numpy(float)
    step = np.r_[0.0, np.diff(dr)]
    step[k + 1:] *= -1.0
    fin = np.isfinite(dr)
    signed = np.full(len(dr), np.nan)
    signed[fin] = np.cumsum(np.where(np.isfinite(step), step, 0.0))[fin] + (dr[fin][0] if fin.any() else 0.0)
    out["downrange_km"] = signed
    out.attrs["boostback"] = {"t_start": int(mt[i]), "t_end": int(mt[j - 1]), "t_flip": int(mt[k]), "kind": "burn"}
    return out


def _boostback_in_gap(out, meco_t):
    """Boostback hidden in a readout gap (Starship: the booster readout appears only after the
    boostback). If the speed is missing for at least 20 s starting within 10 s after MECO + 3 s
    and the speed after the gap is below 60 percent of the speed before it, the horizontal
    velocity is assumed to reverse linearly inside the gap: its integrand goes from +v_h before
    to -v_h after, and stays negative afterwards. Marked attrs["boostback"]["kind"] = "gap"."""
    mt = out["mt"].to_numpy(float)
    v = out["speed_kmh"].to_numpy(float)
    dr = out["downrange_km"].to_numpy(float)
    for i, j in runs(~np.isfinite(v)):
        if i == 0 or j >= len(v) or not (meco_t <= mt[i] <= meco_t + 13) or j - i < 20:
            continue
        if not v[j] < 0.6 * v[i - 1]:
            continue
        step = np.r_[0.0, np.diff(dr)]
        sa = step[i - 1] if i >= 2 else 0.0
        sb = step[j + 1] if j + 1 < len(step) else sa
        n = j - i + 1
        step[i:j + 1] = sa + (-abs(sb) - sa) * (np.arange(1, n + 1) / n)
        step[j + 1:] = -np.abs(step[j + 1:])
        fin = np.isfinite(dr)
        signed = np.cumsum(np.where(np.isfinite(step), step, 0.0)) + (dr[fin][0] if fin.any() else 0.0)
        out["downrange_km"] = np.where(fin, signed, np.nan)
        out.attrs["boostback"] = {"t_start": int(mt[i]), "t_end": int(mt[j]), "t_flip": int(mt[i] + n // 2), "kind": "gap"}
        return out
    return out


def ground_track(downrange_km, lat0, lon0, azimuth_deg):
    """Great-circle destination on a sphere (R = 6371 km) for each downrange
    distance along a fixed initial azimuth. Returns (lat, lon) arrays in degrees."""
    d = np.asarray(downrange_km, float) / R_SPHERE
    p1, l1, th = np.radians(lat0), np.radians(lon0), np.radians(azimuth_deg)
    sin_p2 = np.clip(np.sin(p1) * np.cos(d) + np.cos(p1) * np.sin(d) * np.cos(th), -1.0, 1.0)
    l2 = l1 + np.arctan2(np.sin(th) * np.sin(d) * np.cos(p1), np.cos(d) - np.sin(p1) * sin_p2)
    return np.degrees(np.arcsin(sin_p2)), (np.degrees(l2) + 180.0) % 360.0 - 180.0


# ---------------------------------------------------------------- events

def _col(d, name):
    if name not in d:
        return np.full(len(d), np.nan)
    return pd.to_numeric(d[name], errors="coerce").to_numpy(float)


def _at(d, name, t):
    y = _col(d, name)[d["mt"].to_numpy() == t]
    return float(y[0]) if len(y) and np.isfinite(y[0]) else None


def _status_ok(d, name):
    """True where the status column is read or filled (all True if absent)."""
    if name not in d:
        return np.ones(len(d), bool)
    return np.isin(d[name].to_numpy(object).astype(str), ("read", "filled"))


def _event(key, label, t, value, vehicle, method, nd=2):
    val = None if value is None or not np.isfinite(value) else round(float(value), nd)
    return {"key": key, "label": label, "t": int(t), "value": val, "vehicle": vehicle,
            "method": method}


def _sustained(pg, i, level):
    w = pg[max(i - SUSTAIN_S, 0):i + 1]
    return bool(np.isfinite(w).any() and np.nanmedian(w) > level)


def _find_meco(mt, pg, limit):
    """Index of MECO: last sample above MECO_HI of the first sustained drop
    (sustained > MECO_HI, then < MECO_LO within MECO_WITHIN_S) at or after
    MECO_MIN_S; if there is none that late, of the last such drop. Later drops
    (boostback or entry burn cutoff) are therefore not taken for MECO."""
    with np.errstate(invalid="ignore"):
        cand = [int(i) for i in np.flatnonzero((mt <= limit) & (pg > MECO_HI))
                if np.any(pg[i + 1:i + 1 + MECO_WITHIN_S] < MECO_LO)
                and _sustained(pg, i, MECO_HI)]
        if not cand:
            return None
        late = [i for i in cand if mt[i] >= MECO_MIN_S]
        if not late:
            return cand[-1]
        i = late[0]
        j = i + 1 + int(np.argmax(pg[i + 1:i + 1 + MECO_WITHIN_S] < MECO_LO))
        hi = np.flatnonzero(pg[i:j] > MECO_HI)
    return int(i + hi[-1]) if len(hi) else i


def find_meco(d, limit=None):
    """Mission second of MECO from the proper_g of a derived track, or None."""
    mt, pg = _col(d, "mt"), _col(d, "proper_g")
    i = _find_meco(mt, pg, MECO_FALLBACK_LIMIT_S if limit is None else limit)
    return None if i is None else int(mt[i])


def _find_seco(mt, pg):
    """Index of the last sustained sample above SECO_HI after SECO_AFTER_S that
    is followed within SECO_LAG_S by a quiet run (< SECO_LO) of SECO_QUIET_S, or
    of at least SECO_QUIET_END_S if the quiet lasts to the end of data."""
    fin = np.flatnonzero(np.isfinite(pg))
    if not len(fin):
        return None
    end = int(fin[-1]) + 1
    with np.errstate(invalid="ignore"):
        for i in np.flatnonzero((mt > SECO_AFTER_S) & (pg > SECO_HI))[::-1]:
            if not _sustained(pg, i, SECO_HI):
                continue
            for j in range(i + 1, min(i + 1 + SECO_LAG_S, end)):
                w = pg[j:min(j + SECO_QUIET_S, end)]
                if not (w[0] < SECO_LO) or np.any(w >= SECO_LO):
                    continue
                if len(w) == SECO_QUIET_S and np.isfinite(w).sum() >= SECO_QUIET_S - 1:
                    return int(i)
                if SECO_QUIET_END_S <= len(w) < SECO_QUIET_S and np.isfinite(w).all():
                    return int(i)
    return None


def _first_recovery(mt, pg, t0, need_dip, within=None):
    """Index of the first sample after t0 with proper g above RECOVER_G that
    stays above it for SUSTAIN_S. With need_dip the search starts only after a
    sample below RECOVER_G has been seen."""
    sel = mt > t0
    if within is not None:
        sel &= mt <= t0 + within
    armed = not need_dip
    with np.errstate(invalid="ignore"):
        for i in np.flatnonzero(sel):
            if not armed:
                armed = bool(pg[i] < RECOVER_G)
                continue
            if pg[i] > RECOVER_G:
                w = pg[i:i + SUSTAIN_S]
                if np.isfinite(w).sum() >= SUSTAIN_S - 1 and not np.any(w <= RECOVER_G):
                    return int(i)
    return None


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
    percent of the peak; its t is the window midpoint and its value is the maximum
    of q inside the window ("value_is": "window maximum"), which need not occur at
    t. A MECO time in attrs["meco_t"] of the first-stage track (set by the pipeline
    from the untrimmed stack readings) takes precedence over detection. Only events
    actually found are returned, sorted by t."""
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
        e = _event("max_q", "Max Q (window midpoint)", t_mid, q[i], lead,
                   "midpoint of the contiguous window around the q_kpa peak where q is at "
                   "least 99 percent of the peak, in T+0..150 s where speed and altitude are "
                   "both read or filled (USSA76, no wind); q is flat near its peak so the "
                   "argmax time is ill-defined; value is the peak in kPa (the maximum inside "
                   "the window, not the value at the midpoint)")
        e["value_is"] = "window maximum"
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
from .timebase import (BRACKET_S, GLITCH_MAX_N, SHORT_RUN_S, add_mission_time, apply_segments,
                       fit_offset, fit_segments)
from .vehicles import FAMILY_TRACKS, build_tracks, detect_family, family_warnings

TOOL = "flightreplay 0.1.0"
DROP_CLOCK_MISMATCH = True   # drop strips that cannot be placed on the time base
ALWAYS_DROPPED = ("replay", "clockless_jump")   # never used, whatever DROP_CLOCK_MISMATCH says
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
    f"exists within {BRACKET_S} s before and after it