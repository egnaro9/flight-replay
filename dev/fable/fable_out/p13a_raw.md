**Nothing here has been run: I had no interpreter or footage, so both files and the three replacement tests are checked by hand only.** Please run the full suite before merging; the real-footage cases (f9b, nrol, ss14) are the ones I could not reason through completely.

## flightreplay/timebase.py

```python
"""Time base: map video seconds to mission seconds using the on-screen mission clock.

Mission time = video_t - offset. fit_segments chooses one global clocked path by
dynamic programming: a sequence of runs, each with one offset, that maximises the
number of clocked strips on the path minus SWITCH_COST per offset change, with
mission time strictly increasing in video time. Stalls and catch-up jumps are
offset changes on the path; replays and clock glitches cannot be on the path and
are labelled per strip. Strips without a readable clock are placed only when
bracketed by on-path clocks of the same run and when their gauge values continue
the local trend of the clocked strips next to them.
"""
import re

import numpy as np
import pandas as pd

TOL_S = 1.5
BRACKET_S = 300             # clockless strip needs on-path clocks of its run within this, both sides
UNUSABLE_FRAC = 0.10
UNBRACKETED_RUN_WARN = 10   # warn for every run of at least this many consecutive unbracketed strips
SWITCH_COST = 8             # on-path strips one offset change must pay for
REPLAY_MIN_N = 30           # off-path block of this many strips that repeats path mission time: replay
GLITCH_WARN_MIN_N = 5       # off-path blocks shorter than this are single misreads: no warning
MIN_RUN = 5                 # fewer on-path strips than this: "no readable clock run" warning
TREND_N = 6                 # clocked strips per side used for the trend fit
TREND_WINDOW_S = 20.0       # they must lie within this many seconds of the run edge
TREND_JITTER_S = 1.0        # frame timing jitter: tolerance of 1 s times the local rate
TREND_ABS_KMH = 30.0
TREND_ABS_KM = 0.3
TREND_REL = 0.005
ALT_INT_STEP_KM = 1.0       # extra tolerance for altitudes displayed in whole km
COHERENT_MIN_N = 5          # rejected run with this many consecutive continuous speeds: high severity
NOCOMPARE_MAX_N = 3         # a run with nothing comparable passes only up to this length
# Aliases so pipeline.py keeps importing; its text will be updated by the director.
GLITCH_MAX_N = REPLAY_MIN_N
SHORT_RUN_S = COHERENT_MIN_N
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


# ---------------------------------------------------------------- gauges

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
    the frame has none of the gauge columns (the trend cannot be evaluated)."""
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


def _comparable(g):
    """Dict slot -> bool array: the value can be compared with a trend. Speed slots
    need an integer (a decimal there is a G reading); in the cinematic layout only
    L1 is used."""
    out = {}
    for s in GAUGE_SLOTS:
        val, isint = g[s]
        ok = np.isfinite(val)
        if s in SPEED_SLOTS:
            ok = ok & isint
        if s != "L1":
            ok = ok & ~g["cinema"]
        out[s] = ok
    return out


def _tol(slot, rate, pred, is_int):
    if slot in SPEED_SLOTS:
        base = TREND_ABS_KMH
    else:
        base = TREND_ABS_KM + (ALT_INT_STEP_KM if is_int else 0.0)
    return base + TREND_JITTER_S * abs(rate) + TREND_REL * abs(pred)


def _trend(x, y):
    """(prediction at x = 0, slope at x = 0) from a quadratic fit (linear when only
    3 points span under 3 s), or None with fewer than 3 points."""
    if len(x) < 3:
        return None
    nu = len(np.unique(x))
    if nu < 2:
        return None
    deg = 2 if (len(x) > 3 or float(np.ptp(x)) >= 3.0) else 1
    deg = min(deg, nu - 1)
    c = np.polyfit(x, y, deg)
    return float(c[-1]), float(c[-2])


def _check_clockless(t, off, idx, has, reason, g):
    """Set reason "clockless_jump" (in place) on bracketed clockless runs that do not
    continue the gauge trend of the on-path clocked strips next to them. Returns a
    bool array marking strips where the run breaks from the strip before."""
    n = len(t)
    brk = np.zeros(n, bool)
    order = np.argsort(t, kind="stable")
    ts = t[order]
    mt = t - off
    cin = g["cinema"]
    comp = _comparable(g)
    any_val = np.zeros(n, bool)
    for s in GAUGE_SLOTS:
        any_val |= np.isfinite(g[s][0])
    is_ok = np.array([x == "ok" for x in reason], bool)
    anchor = is_ok & has
    free = (is_ok & ~has)[order]
    edges = np.flatnonzero(np.diff(np.r_[False, free, False]))
    for a, b in zip(edges[::2].tolist(), edges[1::2].tolist()):
        run = order[a:b]
        if not any_val[run].any():
            continue                       # nothing that could be taken for a measurement
        if not (mt[run[-1]] >= -0.5):
            continue                       # ends before liftoff
        e0, e1 = int(run[0]), int(run[-1])
        lo = int(np.searchsorted(ts, t[e0] - TREND_WINDOW_S, side="left"))
        hi = int(np.searchsorted(ts, t[e1] + TREND_WINDOW_S, side="right"))
        res, seed = {}, {}
        for name, e, pool in (("before", e0, order[lo:a][::-1]), ("after", e1, order[b:hi])):
            pool = pool[anchor[pool] & (cin[pool] == cin[e]) & (idx[pool] == idx[e])
                        & (t[pool] != t[e])]
            ncmp = nbad = 0
            for s in GAUGE_SLOTS:
                val, isint = g[s]
                p = pool[comp[s][pool]][:TREND_N]
                f = _trend(mt[p] - mt[e], val[p])
                if f is None:
                    continue
                seed.setdefault(s, f[1])
                if not comp[s][e]:
                    continue
                ncmp += 1
                if abs(val[e] - f[0]) > _tol(s, f[1], f[0], isint[e]):
                    nbad += 1
            res[name] = (ncmp, nbad)
        # continuity inside the run
        cuts, last, rate = [], {}, dict(seed)
        for j, i in enumerate(run.tolist()):
            bad = False
            for s in GAUGE_SLOTS:
                if not comp[s][i]:
                    continue
                val, isint = g[s]
                p = last.get(s)
                if p is not None:
                    dt = float(t[i] - t[p])
                    if cin[p] == cin[i] and 0.0 < dt <= TREND_WINDOW_S:
                        step = float(val[i] - val[p]) / dt
                        r = rate.get(s)
                        if r is None:
                            rate[s] = step
                        else:
                            pred = float(val[p]) + r * dt
                            if abs(val[i] - pred) > _tol(s, r, pred, isint[i]):
                                bad = True
                            else:
                                rate[s] = step
                    else:
                        rate[s] = None     # layout change or long hole: rate unknown
                last[s] = i
            if bad and j > 0:
                cuts.append(j)
                brk[i] = True
        bounds = [0] + cuts + [len(run)]
        n_parts = len(bounds) - 1
        for k in range(n_parts):
            part = run[bounds[k]:bounds[k + 1]]
            first, final = k == 0, k == n_parts - 1
            ncmp = nbad = 0
            if first:
                ncmp += res["before"][0]
                nbad += res["before"][1]
            if final:
                ncmp += res["after"][0]
                nbad += res["after"][1]
            if (not (first or final)) or nbad or (ncmp == 0 and len(part) > NOCOMPARE_MAX_N):
                reason[part] = "clockless_jump"
    return brk


def _coherent_run(g, run, brk):
    """True when run holds COHERENT_MIN_N or more consecutive strips with a numeric
    speed and no continuity break between them (looks like real data, a replay)."""
    if g is None:
        return False
    comp = _comparable(g)
    spd = comp["L1"] | comp["R1"]
    best = cur = 0
    for i in run:
        if not spd[i]:
            cur = 0
        elif cur and not brk[i]:
            cur += 1
        else:
            cur = 1
        best = max(best, cur)
    return best >= COHERENT_MIN_N


# ---------------------------------------------------------------- clocked path

def _consistent(t, ca, off, tol):
    """Unsigned clock agrees with |t - off| (T+ and countdown strips alike)."""
    with np.errstate(invalid="ignore"):
        return np.isfinite(ca) & (np.abs(np.abs(t - off) - ca) <= tol)


def _candidate_offsets(tc, cc, tol):
    """Candidate offset set K from t - clock (T+) and t + clock (countdown) of the
    clocked strips (video order): greedy 1 s mode clusters refined by the median.
    Offsets that at most SWITCH_COST strips agree with can never be on the best
    path next to another run and are pruned (the best supported one always stays).
    Ordered by first supporting strip."""
    cand = np.r_[tc - cc, tc + cc]
    left = np.ones(len(cand), bool)
    offs = []
    while left.any():
        vals, counts = np.unique(np.floor(cand[left] + 0.5).astype(np.int64), return_counts=True)
        k = int(np.argmax(counts))
        if offs and counts[k] * 4 <= SWITCH_COST:
            break
        mode = float(vals[k])
        o = float(np.median(cand[left & (np.abs(cand - mode) <= tol)]))
        offs.append(o)
        left &= (np.abs(cand - o) > tol) & (np.abs(cand - mode) > 0.5)
    sup, first = [], []
    for o in offs:
        c = _consistent(tc, cc, o, tol)
        sup.append(int(c.sum()))
        first.append(int(np.argmax(c)) if c.any() else len(tc))
    keep = [k for k in range(len(offs)) if sup[k] > SWITCH_COST]
    if not keep:
        keep = [int(np.argmax(sup))]
    keep.sort(key=lambda k: (first[k], offs[k]))
    return [offs[k] for k in keep]


def _best_path(tc, cc, offs, tol):
    """Dynamic programme over (strip, offset) events. Returns the path as a list of
    runs (offset, index of first on-path strip, index of last, number on path)."""
    n, K = len(tc), len(offs)
    o = np.asarray(offs, float)
    M = tc[:, None] - o[None, :]
    A = np.abs(np.abs(M) - cc[:, None]) <= tol
    cost = float(SWITCH_COST) + 1e-6           # ties: fewer switches
    non = np.zeros((n, K), np.int64)
    nsw = np.zeros((n, K), np.int64)
    key = np.full((n, K), -np.inf)
    pj = np.full((n, K), -1, np.int64)
    pk = np.full((n, K), -1, np.int64)
    prev = [-1] * K
    tcol = tc[:, None]
    for i in range(n):
        ks = np.flatnonzero(A[i]).tolist()
        for k in ks:
            j = prev[k]
            if j >= 0:
                on, sw, bj, bk = int(non[j, k]) + 1, int(nsw[j, k]), j, k
            else:
                on, sw, bj, bk = 1, 0, -1, -1
            if K > 1 and i > 0:
                c = np.where((M[:i] < M[i, k]) & (tcol[:i] < tc[i]), key[:i], -np.inf)
                c[:, k] = -np.inf
                jj, kk = divmod(int(np.argmax(c)), K)
                if c[jj, kk] > -np.inf:
                    on2, sw2 = int(non[jj, kk]) + 1, int(nsw[jj, kk]) + 1
                    # on a tie switch here: the earlier offset keeps its strips
                    if on2 - cost * sw2 >= on - cost * sw:
                        on, sw, bj, bk = on2, sw2, jj, kk
            non[i, k], nsw[i, k], pj[i, k], pk[i, k] = on, sw, bj, bk
            key[i, k] = on - cost * sw
        for k in ks:
            prev[k] = i
    if not np.isfinite(key).any():
        return [(float(o[0]), 0, n - 1, 0)]
    i, k = divmod(int(np.argmax(key)), K)
    ev = []
    while i >= 0:
        ev.append((i, k))
        i, k = int(pj[i, k]), int(pk[i, k])
    ev.reverse()
    runs = []
    for i, k in ev:
        if runs and runs[-1][0] == k:
            runs[-1][2] = i
            runs[-1][3] += 1
        else:
            runs.append([k, i, i, 1])
    return [(float(o[k]), a, b, c) for k, a, b, c in runs]


def _seg_index(t, segments):
    bounds = np.array([s["t0"] for s in segments[1:]], float)
    idx = np.searchsorted(bounds, t, side="right")
    return idx, np.array([s["offset"] for s in segments], float)[idx]


def _label(t, ca, segments, tol, bracket_s, gauges):
    """Deterministic labels for the given path segments. Returns a dict with "off",
    "idx", "reason", "on" (on-path clocked strips), "blocks" (off-path clocked
    blocks) and "brk"."""
    n = len(t)
    idx, off = _seg_index(t, segments)
    has = np.isfinite(ca)
    t_on1 = np.array([float(s["t_on1"]) if s.get("t_on1") is not None else np.inf
                      for s in segments], float)[idx]
    with np.errstate(invalid="ignore"):
        on = _consistent(t, ca, off, tol) & (t <= t_on1)
    reason = np.full(n, "ok", object)
    reason[has & ~on] = "clock_mismatch"
    for k in range(len(segments)):
        in_k = idx == k
        sub = np.flatnonzero(in_k & ~has)
        tc, x = np.sort(t[in_k & on]), t[sub]
        br = np.zeros(len(x), bool)
        if len(tc) and len(x):
            i = np.searchsorted(tc, x)
            with np.errstate(invalid="ignore"):
                before = (i > 0) & (x - tc[np.maximum(i - 1, 0)] <= bracket_s)
                after = (i < len(tc)) & (tc[np.minimum(i, len(tc) - 1)] - x <= bracket_s)
            br = before & after
        reason[sub[~br]] = "unbracketed"
    # off-path clocked blocks: consecutive clocked strips agreeing on one other offset
    order = np.argsort(t, kind="stable")
    blocks, cur, cc = [], [], []

    def flush():
        if not cur:
            return
        o = float(np.median(cc))
        ii = np.array(cur, int)
        m0, m1 = int(np.round(t[ii].min() - o)), int(np.round(t[ii].max() - o))
        rep = False
        if len(ii) >= REPLAY_MIN_N:
            for s in segments:
                if s.get("mt0") is None or s.get("mt1") is None:
                    continue
                if min(m1, s["mt1"]) >= max(m0, s["mt0"]):
                    rep = True
                    break
        if rep:
            reason[ii] = "replay"
        blocks.append({"idx": ii, "offset": o, "replay": rep, "mt0": m0, "mt1": m1,
                       "t0": float(t[ii[0]]), "t1": float(t[ii[-1]]),
                       "clock_error_s": float(off[ii[0]] - o)})

    for i in order[has[order]].tolist():
        if on[i]:
            flush()
            cur, cc = [], []
            continue
        c = float(t[i] - ca[i])
        if cur and abs(c - float(np.median(cc))) <= tol:
            cur.append(i)
            cc.append(c)
        else:
            flush()
            cur, cc = [i], [c]
    flush()
    brk = np.zeros(n, bool)
    if gauges is not None:
        brk = _check_clockless(t, off, idx, has, reason, gauges)
    return {"off": off, "idx": idx, "reason": reason, "on": on, "blocks": blocks, "brk": brk}


def _reason_index_runs(t, reason, name):
    """Index arrays (video time order) of every run of consecutive strips with the
    given reason."""
    order = np.argsort(t, kind="stable")
    hit = np.array([x == name for x in reason[order]], bool)
    edges = np.flatnonzero(np.diff(np.r_[False, hit, False]))
    return [order[a:b] for a, b in zip(edges[::2].tolist(), edges[1::2].tolist())]


def fit_segments(readings, tol=TOL_S, min_run=MIN_RUN):
    """Piecewise time base from one global clocked path. Returns (segments, info).

    Each segment is one path run: {"t0", "t1", "offset", "n_clock", "n_mismatch",
    "mt0", "mt1", "replay" (always False), "t_on0", "t_on1", "n_on"}. Clocked strips
    off the path are "replay" (block of REPLAY_MIN_N or more strips repeating mission
    time the path covers, high severity) or "clock_mismatch". Clockless strips are
    "ok", "unbracketed" or "clockless_jump" (see _check_clockless)."""
    t, ca = _t_and_clock(readings)
    gauges = _gauge_arrays(readings)
    m = np.isfinite(t) & np.isfinite(ca)
    if not m.any():
        raise ValueError("no readable mission clock in any strip; cannot fit the time base")
    order = np.argsort(t[m], kind="stable")
    tc, cc = t[m][order], ca[m][order]
    offs = _candidate_offsets(tc, cc, tol)
    runs = _best_path(tc, cc, offs, tol)
    segs = []
    for o, i0, i1, n_on in runs:
        segs.append({"t0": float(tc[i0]), "t1": float(tc[i1]), "offset": float(o),
                     "n_clock": 0, "n_mismatch": 0,
                     "mt0": int(np.round(tc[i0] - o)) if n_on else None,
                     "mt1": int(np.round(tc[i1] - o)) if n_on else None,
                     "replay": False, "t_on0": float(tc[i0]), "t_on1": float(tc[i1]),
                     "n_on": int(n_on)})
    segs[0]["t0"] = float(np.nanmin(t))
    lab = _label(t, ca, segs, tol, BRACKET_S, gauges)
    off, idx, reason, on = lab["off"], lab["idx"], lab["reason"], lab["on"]
    has = np.isfinite(ca)
    for k, s in enumerate(segs):
        in_k = (idx == k) & np.isfinite(t)
        if in_k.any():
            s["t1"] = float(t[in_k].max())
        s["n_clock"] = int((in_k & has).sum())
        s["n_mismatch"] = int((in_k & has & ~on).sum())
    n_on_total = int(sum(s["n_on"] for s in segs))
    fallback = n_on_total < min_run

    counts = {k: int((reason == k).sum()) for k in REASONS}
    n = int(len(t))
    warns = []
    for a, b in zip(segs[:-1], segs[1:]):
        warns.append(f"stream gap or stall: mission clock offset changed by "
                     f"{b['offset'] - a['offset']:+.0f} s at video t {b['t0']:.0f}")
    replays, glitches = [], []
    for blk in lab["blocks"]:
        rec = {"t0": blk["t0"], "t1": blk["t1"], "n": int(len(blk["idx"])),
               "clock_error_s": blk["clock_error_s"]}
        if blk["replay"]:
            replays.append(rec)
            warns.append(f"replay: video t {blk['t0']:.0f} to {blk['t1']:.0f} repeats mission "
                         f"time {blk['mt0']} to {blk['mt1']} s that the time base already "
                         "covers; these strips are not used")
        elif len(blk["idx"]) >= GLITCH_WARN_MIN_N:
            glitches.append(rec)
            warns.append(f"clock glitch: video t {blk['t0']:.0f} to {blk['t1']:.0f} read a "
                         f"clock off by {blk['clock_error_s']:+.0f} s; not used")
    n_coherent, n_junk = 0, 0
    for run in _reason_index_runs(t, reason, "clockless_jump"):
        n_run, ta, tb_ = len(run), float(t[run[0]]), float(t[run[-1]])
        if _coherent_run(gauges, run.tolist(), lab["brk"]):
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
    for run in _reason_index_runs(t, reason, "unbracketed"):
        if len(run) >= UNBRACKETED_RUN_WARN:
            warns.append(f"{len(run)} strips at video t {float(t[run[0]]):.0f} to "
                         f"{float(t[run[-1]]):.0f} have no readable "
                         "clock and no consistent clocks on both sides; not used. Normal before "
                         "the clock appears or after it goes away, but it can also be a replay "
                         "with the clock hidden")
    if fallback:
        warns.append(f"no readable clock run: fewer than {min_run} agreeing mission "
                     "clock readings; the time base uses the most common offset only")
    n_noclock = int((~has).sum())
    if n and n_noclock / n > 0.5:
        warns.append(f"no readable clock in {n_noclock} of {n} strips")
    with np.errstate(invalid="ignore"):
        fl = np.round(t - off) >= 0
    frac_fl = float((reason[fl] != "ok").mean()) if fl.any() else 0.0
    high = frac_fl > UNUSABLE_FRAC or bool(replays) or n_coherent > 0
    if frac_fl > UNUSABLE_FRAC:
        warns.append(f"{100.0 * frac_fl:.0f} percent of in-flight strips cannot be placed on "
                     "the time base and are not used")
    info = {"offset": segs[0]["offset"], "n_strips": n, "n_clock": int(m.sum()),
            "n_on_path": n_on_total, "n_segments": len(segs), "fallback_mode": bool(fallback),
            "candidate_offsets": [float(x) for x in offs],
            "reason_counts": counts, "in_flight_unusable_frac": round(frac_fl, 4),
            "warnings": warns, "clock_glitches": glitches, "replays": replays,
            "clockless_jump_runs": {"coherent": n_coherent, "junk": n_junk},
            "severity": "high" if high else ("warn" if warns else "ok")}
    return segs, info


def apply_segments(readings, segments, bracket_s=BRACKET_S):
    """Copy of readings with mt (int), clock_ok (bool) and tb_reason: "ok",
    "clock_mismatch", "unbracketed", "replay" or "clockless_jump". clock_ok is True
    only for "ok". Labels are recomputed from the segment dicts and match
    fit_segments."""
    if not segments:
        raise ValueError("no time base segments; cannot assign mission time")
    r = readings.copy()
    t, ca = _t_and_clock(r)
    lab = _label(t, ca, list(segments), TOL_S, bracket_s, _gauge_arrays(r))
    reason = lab["reason"]
    r["mt"] = np.round(t - lab["off"]).astype(int)
    r["clock_ok"] = np.array([x == "ok" for x in reason], bool)
    r["tb_reason"] = [str(x) for x in reason]
    return r
```

## tests/test_round3_timebase.py

```python
"""Round 3 tests: global clocked path and gauge trend check for clockless strips.
Pipeline repro cases on f9b glyphs plus unit pins for every constant. No footage."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from flightreplay import cli, timebase

ROOT = Path(__file__).resolve().parents[1]
GLYPHS = ROOT / "data" / "glyphs"
F9B = GLYPHS / "f9b.glyphs.csv"


# ---------------------------------------------------------------- pipeline helpers

def _run(csv, out, site="slc4e", azimuth="155.4", name="f9b"):
    rc = cli.main(["from-glyphs", str(csv), "-o", str(out), "--site", site,
                   "--azimuth", azimuth, "--name", name])
    return rc, Path(out)


def _find(out, fname):
    return next(Path(out).rglob(fname))


def _doc(out):
    return json.loads(_find(out, "telemetry.json").read_text(encoding="ascii"))


def _tel(out):
    return pd.read_csv(_find(out, "telemetry.csv"))


def _readings(out):
    return pd.read_csv(_find(out, "readings.csv"))


def _events(doc):
    ev = {}
    for e in doc["events"]:
        ev.setdefault(e["key"], e)
    return ev


def _glyphs():
    g = pd.read_csv(F9B, dtype=str, keep_default_na=False)
    return g, pd.to_numeric(g["t"]).to_numpy(float)


def _t_text(x):
    return str(int(x)) if float(x) == int(x) else repr(float(x))


def _shift(rows, d):
    rows = rows.copy()
    rows["t"] = [_t_text(float(x) + d) for x in rows["t"]]
    return rows


def _write(parts, path):
    g = pd.concat(parts, ignore_index=True) if isinstance(parts, list) else parts
    order = np.argsort(pd.to_numeric(g["t"]).to_numpy(float), kind="stable")
    g.iloc[order].to_csv(path, index=False)
    return path


def _merged(out, base_out):
    a, b = _tel(out), _tel(base_out)
    return b.merge(a, on=["vehicle", "t"], how="left", suffixes=("_b", ""))


def _wrong(out, base_out, tmax=None):
    """(wrong speed values, wrong altitude values) against the base run."""
    m = _merged(out, base_out)
    if tmax is not None:
        m = m[m["t"] <= tmax]
    res = []
    for col, st, floor in (("speed_kmh", "speed_status", 1.0), ("alt_km", "alt_status", 0.1)):
        x = pd.to_numeric(m[col], errors="coerce").to_numpy(float)
        y = pd.to_numeric(m[col + "_b"], errors="coerce").to_numpy(float)
        ok = (m[st].isin(["read", "filled"]) & m[st + "_b"].isin(["read", "filled"])).to_numpy()
        ok &= np.isfinite(x) & np.isfinite(y)
        with np.errstate(invalid="ignore"):
            bad = ok & (np.abs(x - y) > np.maximum(0.01 * np.abs(y), floor))
        res.append(int(bad.sum()))
    return tuple(res)


def _lost(out, base_out):
    m = _merged(out, base_out)
    n = 0
    for st in ("speed_status", "alt_status"):
        n += int((m[st + "_b"].isin(["read", "filled"]) & ~m[st].isin(["read", "filled"])).sum())
    return n


@pytest.fixture(scope="module")
def base_run(tmp_path_factory):
    rc, out = _run(F9B, tmp_path_factory.mktemp("r3_base"))
    assert rc == 0
    return rc, out


# ---------------------------------------------------------------- instant replay, clock hidden

@pytest.mark.parametrize("src0,dst0,n", [(980, 1000, 20), (990, 1000, 10), (988, 1000, 12),
                                         (1080, 1100, 20), (1090, 1100, 10)])
def test_instant_replay_without_clock_is_not_used(tmp_path, base_run, src0, dst0, n):
    g, t = _glyphs()
    keep = g[~((t >= dst0) & (t <= dst0 + n - 1))]
    cp = g[(g["kind"] == "gauge").to_numpy() & (t >= src0) & (t <= src0 + n - 1)]
    csv = _write([keep, _shift(cp, dst0 - src0)], tmp_path / "instrep.glyphs.csv")
    rc, out = _run(csv, tmp_path / "out")
    assert _wrong(out, base_run[1]) == (0, 0)
    if n == 20:
        assert rc == 3


# ---------------------------------------------------------------- clock glitches

def _clock_seconds(text):
    return int(text[:-4] or "0") * 3600 + int(text[-4:-2]) * 60 + int(text[-2:])


@pytest.mark.parametrize("lo,hi,delta", [(1285, 1289, 100), (1285, 1289, -100), (735, 739, 100),
                                         (900, 904, 100), (900, 904, -100), (1000, 1004, 1000)])
def test_short_clock_glitch_is_dropped_and_flight_is_kept(tmp_path, base_run, lo, hi, delta):
    g, t = _glyphs()
    m = (g["kind"] == "clock").to_numpy() & (t >= lo) & (t <= hi)
    assert int(m.sum()) == 5
    text = []
    for x in g.loc[m, "text"]:
        s = abs(_clock_seconds(x) + delta)
        text.append("%02d%02d%02d" % (s // 3600, s // 60 % 60, s % 60))
    g.loc[m, "text"] = text
    rc, out = _run(_write(g, tmp_path / "clockedit.glyphs.csv"), tmp_path / "out")
    assert rc == 0
    assert _wrong(out, base_run[1]) == (0, 0)
    doc = _doc(out)
    assert abs(_events(doc)["seco"]["t"] - _events(_doc(base_run[1]))["seco"]["t"]) <= 1
    r = _readings(out)
    blk = r[(r["t"] >= lo) & (r["t"] <= hi)]
    assert len(blk) == 5 and set(blk["tb_reason"]) == {"clock_mismatch"}
    assert not any(w.startswith("stream gap or stall") for w in doc["warnings"])


# ---------------------------------------------------------------- stalls

def test_stall_then_catch_up_keeps_the_delayed_run(tmp_path):
    g, t = _glyphs()
    parts = [g[t <= 899]]
    parts += [_shift(g[t == 899], k) for k in range(1, 21)]
    parts += [_shift(g[(t >= 900) & (t <= 924)], 20), g[t >= 945]]
    rc, out = _run(_write(parts, tmp_path / "stall.glyphs.csv"), tmp_path / "out")
    assert rc == 0
    r = _readings(out)
    sel = r[(r["t"] >= 920) & (r["t"] <= 944)]
    assert int((sel["tb_reason"] == "ok").sum()) >= 22
    doc = _doc(out)
    ev = _events(doc)
    assert "meco" in ev and abs(ev["meco"]["t"] - 150) <= 1
    assert sum(w.startswith("stream gap or stall") for w in doc["warnings"]) == 2


def test_stall_plus_long_clocked_replay_keeps_the_live_flight(tmp_path, base_run):
    g, t = _glyphs()
    parts = [g[t < 860], _shift(g[t >= 860], 20), _shift(g[(t >= 760) & (t <= 959)], 740)]
    rc, out = _run(_write(parts, tmp_path / "longreplay.glyphs.csv"), tmp_path / "out")
    assert rc == 3
    doc = _doc(out)
    assert any(w.startswith("replay") for w in doc["warnings"])
    r = _readings(out)
    sel = r[(r["t"] >= 1500) & (r["t"] <= 1699)]
    assert int((sel["tb_reason"] == "replay").sum()) >= 190
    assert _wrong(out, base_run[1], tmax=200) == (0, 0)
    ev, bev = _events(doc), _events(_doc(base_run[1]))
    for key in ("liftoff", "max_q", "meco"):
        assert key in ev and abs(ev[key]["t"] - bev[key]["t"]) <= 1


# ---------------------------------------------------------------- genuine clockless runs

@pytest.mark.parametrize("lo,hi", [(914, 934), (1000, 1019), (1100, 1129), (1000, 1059)])
def test_genuine_clockless_run_is_kept(tmp_path, base_run, lo, hi):
    g, t = _glyphs()
    drop = (g["kind"] == "clock").to_numpy() & (t >= lo) & (t <= hi)
    rc, out = _run(_write(g[~drop], tmp_path / "noclock.glyphs.csv"), tmp_path / "out")
    assert rc == 0
    assert _wrong(out, base_run[1]) == (0, 0)
    assert _lost(out, base_run[1]) <= 2


def test_ss14_clockless_run_is_used(tmp_path):
    rc, out = _run(GLYPHS / "ss14.glyphs.csv", tmp_path / "out", site="starbase",
                   azimuth="97", name="ss14")
    assert rc == 0
    r = _readings(out)
    m = ((r["tb_reason"] == "ok") & r["clock_txt"].isna() & (r["mt"] >= 441) & (r["mt"] <= 524))
    assert int(m.sum()) >= 60


# ---------------------------------------------------------------- unit helpers

def _clock(t, ca):
    return pd.DataFrame({"t": np.asarray(t), "clock_abs": np.asarray(ca, float)})


def _fit(df):
    segs, info = timebase.fit_segments(df)
    return timebase.apply_segments(df, segs), info


def _with_end_block(n_block, block_offset):
    """Video t 100..399 at offset 100, then n_block strips whose clock fits block_offset."""
    t = np.arange(100, 400 + n_block)
    ca = np.where(t < 400, t - 100, t - block_offset).astype(float)
    blk = t >= 400
    r, info = _fit(_clock(t, ca))
    return r, info, blk


def _gf(n=300, speed=lambda m: 100 * m, alt=None, off=100):
    mt = np.arange(n)
    df = pd.DataFrame({"t": mt + off, "clock_abs": mt.astype(float)})
    df["L1"] = [str(int(speed(m))) for m in mt]
    df["L2"] = [("%.1f" % alt(m)) if alt else None for m in mt]
    df["R1"] = None
    df["R2"] = None
    df["cinema"] = False
    return df


def _hide(df, a, b, off=100):
    m = ((df["t"] - off >= a) & (df["t"] - off <= b)).to_numpy()
    df.loc[m, "clock_abs"] = np.nan
    return m


def _bump(df, m, col, d, fmt="%d"):
    df.loc[m, col] = [fmt % (float(x) + d) for x in df.loc[m, col]]


def _speed_case(speed, shift, a=150, b=159):
    df = _gf(speed=speed)
    m = _hide(df, a, b)
    _bump(df, m, "L1", shift)
    r, info = _fit(df)
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}
    return set(r.loc[m, "tb_reason"]), info


def _alt_case(alt, shift, a=30, b=39):
    df = _gf(n=100, alt=alt)
    m = _hide(df, a, b)
    df.loc[m, "L1"] = None                       # the speed slots cannot see this run
    _bump(df, m, "L2", shift, "%.1f")
    r, _ = _fit(df)
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}
    return set(r.loc[m, "tb_reason"])


# ---------------------------------------------------------------- pins: clocked path

def test_switch_cost_6_strip_block_at_end_is_not_worth_a_switch(monkeypatch):
    r, info, blk = _with_end_block(6, 50)        # forward jump of 50 s, 6 strips
    assert info["n_segments"] == 1
    assert set(r.loc[blk, "tb_reason"]) == {"clock_mismatch"}
    assert set(r.loc[~blk, "tb_reason"]) == {"ok"}
    monkeypatch.setattr(timebase, "SWITCH_COST", 5)
    r, info, blk = _with_end_block(6, 50)
    assert info["n_segments"] == 2
    assert set(r["tb_reason"]) == {"ok"}


def test_switch_cost_10_strip_forward_jump_at_end_is_a_stall():
    r, info, blk = _with_end_block(10, 50)
    assert info["n_segments"] == 2
    assert set(r["tb_reason"]) == {"ok"}
    assert r.loc[blk, "mt"].tolist() == list(range(350, 360))
    assert sum(w.startswith("stream gap or stall") for w in info["warnings"]) == 1


def test_replay_min_n_35_strip_overlapping_block_is_a_replay():
    r, info, blk = _with_end_block(35, 350)      # shows T+50..84 again
    assert info["n_segments"] == 1
    assert set(r.loc[blk, "tb_reason"]) == {"replay"}
    assert set(r.loc[~blk, "tb_reason"]) == {"ok"}
    assert info["severity"] == "high"
    assert any(w.startswith("replay") for w in info["warnings"])
    assert not any(w.startswith("clock glitch") for w in info["warnings"])


def test_replay_min_n_25_strip_overlapping_block_is_a_glitch():
    r, info, blk = _with_end_block(25, 350)
    assert set(r.loc[blk, "tb_reason"]) == {"clock_mismatch"}
    assert info["severity"] == "warn"
    assert any(w.startswith("clock glitch") for w in info["warnings"])
    assert not any(w.startswith("replay") for w in info["warnings"])


@pytest.mark.parametrize("n_block,warned", [(4, False), (5, True)])
def test_glitch_warning_needs_5_strips(n_block, warned):
    r, info, blk = _with_end_block(n_block, 350)
    assert set(r.loc[blk, "tb_reason"]) == {"clock_mismatch"}
    assert any(w.startswith("clock glitch") for w in info["warnings"]) == warned


@pytest.mark.parametrize("n_hidden,placed", [(400, False), (200, True)])
def test_bracket_s(n_hidden, placed):
    t = np.arange(100, 1000)
    ca = (t - 100).astype(float)
    m = (t >= 300) & (t < 300 + n_hidden)
    ca[m] = np.nan
    r, info = _fit(_clock(t, ca))
    assert (set(r.loc[m, "tb_reason"]) == {"ok"}) == placed
    assert (info["reason_counts"]["unbracketed"] == 0) == placed
    assert r["mt"].tolist() == list(range(900))


# ---------------------------------------------------------------- pins: trend check

def test_trend_jitter_s(monkeypatch):
    # rate 100 km/h per s at 15000 km/h: tol = 30 + 100 + 75 = 205
    assert _speed_case(lambda m: 100 * m, -150)[0] == {"ok"}
    assert _speed_case(lambda m: 100 * m, -250)[0] == {"clockless_jump"}
    monkeypatch.setattr(timebase, "TREND_JITTER_S", 0.0)
    assert _speed_case(lambda m: 100 * m, -150)[0] == {"clockless_jump"}


def test_trend_abs_kmh(monkeypatch):
    # constant 1000 km/h: tol = 30 + 0 + 5 = 35
    assert _speed_case(lambda m: 1000, 20)[0] == {"ok"}
    assert _speed_case(lambda m: 1000, 50)[0] == {"clockless_jump"}
    monkeypatch.setattr(timebase, "TREND_ABS_KMH", 0.0)
    assert _speed_case(lambda m: 1000, 20)[0] == {"clockless_jump"}


def test_trend_rel(monkeypatch):
    # constant 20000 km/h: tol = 30 + 0 + 100 = 130
    assert _speed_case(lambda m: 20000, 100)[0] == {"ok"}
    assert _speed_case(lambda m: 20000, 160)[0] == {"clockless_jump"}
    monkeypatch.setattr(timebase, "TREND_REL", 0.0)
    assert _speed_case(lambda m: 20000, 100)[0] == {"clockless_jump"}


def test_altitude_only_replay_is_seen_by_the_altitude_slots():
    # 1 km/s at 30 km: tol = 0.3 + 1.0 + 0.15 = 1.45 km
    assert _alt_case(lambda m: 1.0 * m, -2.0) == {"clockless_jump"}
    assert _alt_case(lambda m: 1.0 * m, -0.5) == {"ok"}


def test_trend_abs_km(monkeypatch):
    # constant 40.0 km: tol = 0.3 + 0 + 0.2 = 0.5 km
    assert _alt_case(lambda m: 40.0, 0.4) == {"ok"}
    assert _alt_case(lambda m: 40.0, 0.7) == {"clockless_jump"}
    monkeypatch.setattr(timebase, "TREND_ABS_KM", 0.0)
    assert _alt_case(lambda m: 40.0, 0.4) == {"clockless_jump"}


def _integer_altitude_case():
    df = _gf()
    df["L2"] = [str(int(20 + 0.5 * m)) for m in range(len(df))]     # whole km display
    m = _hide(df, 100, 139)
    r, _ = _fit(df)
    return set(r.loc[m, "tb_reason"])


def test_integer_altitude_display_step_is_allowed(monkeypatch):
    assert _integer_altitude_case() == {"ok"}
    monkeypatch.setattr(timebase, "ALT_INT_STEP_KM", 0.0)
    assert "clockless_jump" in _integer_altitude_case()


def _window_case(last):
    """Clocked strips within 25 s of the run have no gauge values; the run is off by 1000."""
    df = _gf()
    mt = (df["t"] - 100).to_numpy()
    df.loc[((mt >= 125) & (mt < 150)) | ((mt > last) & (mt <= last + 25)), "L1"] = None
    m = _hide(df, 150, last)
    _bump(df, m, "L1", -1000)
    r, _ = _fit(df)
    return set(r.loc[m, "tb_reason"])


def test_trend_window_s(monkeypatch):
    assert _window_case(152) == {"ok"}               # nothing comparable, 3 strips: passes
    assert _window_case(153) == {"clockless_jump"}   # nothing comparable, 4 strips: rejected
    monkeypatch.setattr(timebase, "TREND_WINDOW_S", 40.0)
    assert _window_case(152) == {"clockless_jump"}   # now compared with strips 26 s away


@pytest.mark.parametrize("n_run,severity,prefix", [(4, "warn", "clockless junk"),
                                                   (6, "high", "HIGH: clockless jump")])
def test_coherent_min_n(n_run, severity, prefix):
    reasons, info = _speed_case(lambda m: 100 * m, -5000, 150, 150 + n_run - 1)
    assert reasons == {"clockless_jump"}
    assert info["severity"] == severity
    assert any(w.startswith(prefix) for w in info["warnings"])


@pytest.mark.parametrize("other_layout,expected", [(True, "ok"), (False, "clockless_jump")])
def test_other_layout_before_the_run_is_not_compared(other_layout, expected):
    df = _gf()
    mt = (df["t"] - 100).to_numpy()
    before = mt < 150
    _bump(df, before, "L1", 3000)                # the slot shows something else before the run
    df["cinema"] = before & other_layout
    m = _hide(df, 150, 159)
    r, _ = _fit(df)
    assert set(r.loc[m, "tb_reason"]) == {expected}
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}


@pytest.mark.parametrize("before_text,expected", [("4.0", "ok"), ("4", "clockless_jump")])
def test_g_reading_in_speed_slot_is_not_compared_as_speed(before_text, expected):
    df = _gf()
    mt = (df["t"] - 100).to_numpy()
    df["R1"] = [before_text if x < 150 else str(20000 + 50 * int(x)) for x in mt]
    m = _hide(df, 150, 159)
    r, _ = _fit(df)
    assert set(r.loc[m, "tb_reason"]) == {expected}
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}
```

## Replacement tests

=== REPLACE TEST: tests/test_round2.py::test_short_run_10_discontinuous_clockless_strips_are_used_unchecked ===
```python
def test_short_discontinuous_clockless_run_is_rejected_at_any_length():
    df = _tb(300)
    m = _hide(df, 100, 109)
    df.loc[m, "L1"] += 5000.0
    r, info = _fit(df)
    assert set(r.loc[m, "tb_reason"]) == {"clockless_jump"}
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}
    assert info["severity"] == "high"
```
Why: it pinned SHORT_RUN_S; runs of any length are now checked against the trend.

=== REPLACE TEST: tests/test_round2.py::test_glitch_40_strip_off_clock_block_is_not_a_glitch ===
```python
def test_glitch_40_strip_off_clock_block_is_a_replay():
    r, info, blk = _off_clock_block(40)
    assert info["n_segments"] == 1
    assert not any(w.startswith("clock glitch") for w in info["warnings"])
    assert any(w.startswith("replay") for w in info["warnings"])
    assert set(r.loc[blk, "tb_reason"]) == {"replay"}
    assert set(r.loc[~blk, "tb_reason"]) == {"ok"}
    assert info["severity"] == "high"
```
Why: the block can no longer become a path segment (mission time would go back after it); at 30 or more strips overlapping covered mission time it is a replay.

=== REPLACE TEST: tests/test_round2.py::test_overlap_of_9_s_is_a_replay_and_no_overlap_is_not ===
```python
def test_rewind_of_10_s_keeps_the_continuation_and_drops_the_repeat():
    from flightreplay import timebase
    df = _r2_two_segments(190)                   # mission 190..299 again: 190..199 repeat
    segs, info = timebase.fit_segments(df)
    r = timebase.apply_segments(df, segs)
    rep = (r["t"] >= 300) & (r["t"] <= 309)
    assert set(r.loc[rep, "tb_reason"]) == {"clock_mismatch"}
    assert set(r.loc[~rep, "tb_reason"]) == {"ok"}
    assert r.loc[~rep, "mt"].tolist() == list(range(300))
    assert info["n_segments"] == 2
    assert any(w.startswith("stream gap or stall") for w in info["warnings"])
    assert not any(w.startswith("replay") for w in info["warnings"])
    df = _r2_two_segments(200)                   # continues at 200: no overlap
    segs, info = timebase.fit_segments(df)
    r = timebase.apply_segments(df, segs)
    assert set(r["tb_reason"]) == {"ok"}
    assert not any(w.startswith("replay") for w in info["warnings"])
```
Why: it pinned REPLAY_OVERLAP_S; the global path now keeps the monotone continuation (T+200 onward) and drops only the 10 repeated strips.

`tests/test_round1.py::test_block_of_8_repeated_mission_times_is_dropped_as_glitch` should still hold as written, so I left it.

## Where I departed from your spec

Please confirm or reject each of these; all are small and named in the code.

1. **Whole-km altitude all