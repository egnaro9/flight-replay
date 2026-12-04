"""Time base: map video seconds to mission seconds using the on-screen mission clock.

Mission time = video_t - offset. The clock sign glyph is rarely read, so the fit
uses the unsigned clock (clock_abs) and a mode search that is robust to misreads,
countdown strips and holds. fit_segments / apply_segments give a piecewise time
base (one offset per segment) that survives stream stalls and flags replays,
short clock glitches and clockless footage whose gauge values do not continue
the clocked footage around it. Such a clockless run is high severity only when it
looks like real data (a coherent run, like a replay); sparse junk readings are
dropped with a plain warning.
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


def _coherent_run(g, t, run):
    """True when the strips in run (indices in video time order) contain more than
    SHORT_RUN_S consecutive strips that each have a numeric speed slot (L1 or R1)
    and are linked "ok" to the strip before them under the jump bound of _link.
    Such a run looks like real data (for example a replay with the clock hidden);
    anything else is junk."""
    if g is None:
        return False
    spd = np.zeros(len(t), bool)
    for s in SPEED_SLOTS:
        spd |= np.isfinite(g[s][0])
    best = cur = 0
    for j, i in enumerate(run):
        if not spd[i]:
            cur = 0
        elif cur and _link(g, t, run[j - 1], i) == "ok":
            cur += 1
        else:
            cur = 1
        best = max(best, cur)
    return best > SHORT_RUN_S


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


def _reason_index_runs(t, reason, name):
    """Index arrays (video time order) of every run of consecutive strips with the
    given reason."""
    order = np.argsort(t, kind="stable")
    hit = np.array([x == name for x in reason[order]], bool)
    edges = np.flatnonzero(np.diff(np.r_[False, hit, False]))
    return [order[a:b] for a, b in zip(edges[::2].tolist(), edges[1::2].tolist())]


def _reason_runs(t, reason, name):
    """(n, t_first, t_last) for every run of consecutive strips with the given
    reason, in video time order."""
    return [(int(len(r)), float(t[r[0]]), float(t[r[-1]]))
            for r in _reason_index_runs(t, reason, name)]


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
    strips is the replay (ties: the later one). A clockless_jump run makes the
    severity high only when it is coherent (see _coherent_run); otherwise it is
    reported as clockless junk with severity warn."""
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
    n_coherent, n_junk = 0, 0
    for run in _reason_index_runs(t, reason, "clockless_jump"):
        n_run, ta, tb_ = len(run), float(t[run[0]]), float(t[run[-1]])
        if _coherent_run(gauges, t, run):
            n_coherent += 1
            warns.append(f"HIGH: clockless jump: {n_run} strips at video t {ta:.0f} to "
                         f"{tb_:.0f} have no readable clock and their gauge values do not "
                         "continue the clocked strips around them (possibly a replay with "
                         "the clock hidden); not used")
        else:
            n_junk += 1
            warns.append(f"clockless junk: {n_run} strips at video t {ta:.0f} to {tb_:.0f} "
                         "have no readable clock and inconsistent gauge values; not used")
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
    high = (frac_fl > UNUSABLE_FRAC or any(s["replay"] for s in segs) or n_coherent > 0)
    if frac_fl > UNUSABLE_FRAC:
        warns.append(f"{100.0 * frac_fl:.0f} percent of in-flight strips cannot be placed on "
                     "the time base and are not used")
    info = {"offset": segs[0]["offset"], "n_strips": n, "n_clock": int(m.sum()),
            "n_segments": len(segs), "fallback_mode": bool(fallback), "reason_counts": counts,
            "in_flight_unusable_frac": round(frac_fl, 4), "warnings": warns,
            "clock_glitches": [{"t0": a, "t1": b, "clock_error_s": e} for a, b, e in glitches],
            "clockless_jump_runs": {"coherent": n_coherent, "junk": n_junk},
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
