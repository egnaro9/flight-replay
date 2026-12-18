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

from . import numeric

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
NOCOMPARE_MAX_N = 3         # a run with nothing comparable passes only up to this length (round 15: and only if it shows no comparable gauge value)
# Aliases so pipeline.py keeps importing; its text will be updated by the director.
GLITCH_MAX_N = REPLAY_MIN_N
SHORT_RUN_S = COHERENT_MIN_N
SPEED_SLOTS, ALT_SLOTS = ("L1", "R1"), ("L2", "R2")
GAUGE_SLOTS = ("L1", "L2", "R1", "R2")
REASONS = ("ok", "clock_mismatch", "unbracketed", "replay", "clockless_jump", "clock_ambiguous")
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
    c = numeric.polyfit(x, y, deg)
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
    # layout of a strip: cinema flag plus the set of slots holding a finite value
    lay = cin.astype(np.int64) * 16
    for bit, s in enumerate(GAUGE_SLOTS):
        any_val |= np.isfinite(g[s][0])
        lay = lay + np.isfinite(g[s][0]).astype(np.int64) * (1 << bit)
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
        # compare at the first and last run strips that show a comparable value
        # (a blank frame at the edge, for example during an overlay switch, says nothing)
        anyc = np.zeros(len(run), bool)
        for s in GAUGE_SLOTS:
            anyc |= comp[s][run]
        hit = np.flatnonzero(anyc)
        e0, e1 = (int(run[hit[0]]), int(run[hit[-1]])) if hit.size else (int(run[0]), int(run[-1]))
        lo = int(np.searchsorted(ts, t[e0] - TREND_WINDOW_S, side="left"))
        hi = int(np.searchsorted(ts, t[e1] + TREND_WINDOW_S, side="right"))
        res, seed = {}, {}
        for name, e, pool in (("before", e0, order[lo:a][::-1]), ("after", e1, order[b:hi])):
            pool = pool[anchor[pool] & (idx[pool] == idx[e]) & (t[pool] != t[e])]
            ref = pool[any_val[pool]][:1]      # nearest anchor showing any value
            strict = (not any_val[e]) or len(ref) == 0 or lay[ref[0]] == lay[e]
            ncmp = nbad = 0
            if strict:
                # same layout: every comparable slot must continue its own trend
                pool = pool[cin[pool] == cin[e]]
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
            elif cin[ref[0]] != cin[e]:
                pass                       # cinematic switch: another view, not compared
            else:
                # the overlay switched layout: compare by quantity, not by slot
                pool = pool[lay[pool] == lay[ref[0]]]
                fits = {}
                for s in GAUGE_SLOTS:
                    p = pool[comp[s][pool]][:TREND_N]
                    f = _trend(mt[p] - mt[e], g[s][0][p])
                    if f is not None:
                        fits[s] = f
                nhit, spd_cmp, spd_hit = 0, False, False
                for s in GAUGE_SLOTS:
                    if not comp[s][e]:
                        continue
                    val, isint = g[s]
                    group = SPEED_SLOTS if s in SPEED_SLOTS else ALT_SLOTS
                    cands = [fits[q] for q in group if q in fits]
                    if not cands:
                        continue           # no same-quantity trend: not compared
                    ncmp += 1
                    hit = [f for f in cands
                           if abs(val[e] - f[0]) <= _tol(s, f[1], f[0], isint[e])]
                    if hit:
                        nhit += 1
                        seed.setdefault(s, hit[0][1])
                    if s in SPEED_SLOTS:
                        spd_cmp = True
                        spd_hit = spd_hit or bool(hit)
                if ncmp and (nhit == 0 or (spd_cmp and not spd_hit)):
                    nbad = 1
            res[name] = (ncmp, nbad)
        # continuity inside the run
        cuts, last, rate, plast = [], {}, dict(seed), None
        for j, i in enumerate(run.tolist()):
            bad = False
            switched = (plast is not None and any_val[i] and lay[i] != lay[plast]
                        and cin[i] == cin[plast])
            if switched:
                # layout change inside the run: a value may continue in another
                # slot of the same quantity; a slot that changed vehicle is not
                # a break as long as the speed (or anything, without speed) continues
                new_rate, n_c, n_h, spd_cmp, spd_hit = {}, 0, 0, False, False
                for s in GAUGE_SLOTS:
                    if not comp[s][i]:
                        continue
                    val, isint = g[s]
                    group = SPEED_SLOTS if s in SPEED_SLOTS else ALT_SLOTS
                    compared, step = False, None
                    for q in group:
                        p, r = last.get(q), rate.get(q)
                        if p is None or r is None:
                            continue
                        dt = float(t[i] - t[p])
                        if not (0.0 < dt <= TREND_WINDOW_S):
                            continue
                        compared = True
                        pv = float(g[q][0][p])
                        pred = pv + r * dt
                        if abs(val[i] - pred) <= _tol(s, r, pred, isint[i]):
                            step = float(val[i] - pv) / dt
                            break
                    new_rate[s] = step
                    if compared:
                        n_c += 1
                        n_h += step is not None
                        if s in SPEED_SLOTS:
                            spd_cmp = True
                            spd_hit = spd_hit or step is not None
                for s, r in new_rate.items():
                    rate[s] = r
                    last[s] = i
                bad = n_c > 0 and (n_h == 0 or (spd_cmp and not spd_hit))
            if any_val[i]:
                plast = i
            for s in GAUGE_SLOTS:
                if switched or not comp[s][i]:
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
            # round 15 (cold critic C1-TB-2): a part that shows comparable gauge values but could
            # be compared with no trend (the clocked strips beside it are dark or too far) is not
            # placed whatever its length; only a part with nothing comparable passes, up to
            # NOCOMPARE_MAX_N strips
            shows = bool(anyc[bounds[k]:bounds[k + 1]].any())
            if (not (first or final)) or nbad or (ncmp == 0 and (shows or len(part) > NOCOMPARE_MAX_N)):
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


def _build_segs(t, tc, runs):
    """Segment dicts for the path runs (offset, first index, last index, n on path)."""
    segs = []
    for o, i0, i1, n_on in runs:
        segs.append({"t0": float(tc[i0]), "t1": float(tc[i1]), "offset": float(o),
                     "n_clock": 0, "n_mismatch": 0,
                     "mt0": int(np.round(tc[i0] - o)) if n_on else None,
                     "mt1": int(np.round(tc[i1] - o)) if n_on else None,
                     "replay": False, "t_on0": float(tc[i0]), "t_on1": float(tc[i1]),
                     "n_on": int(n_on)})
    segs[0]["t0"] = float(np.nanmin(t))
    return segs


def _arbitrate(t, tc, cc, ci, runs, segs, tol, gauges):
    """Gauge arbitration of short path runs and short off-path clocked blocks.

    tc, cc: clocked strips in video order; ci: their row indices in the gauge arrays.
    Returns (segments, events); events are (t0, t1, mt0, mt1, claimed offset,
    alternative offset) of every ambiguous candidate. Ambiguous video spans are stored
    in segments[0]["ambiguous"], forced replays in segments[0]["forced_replay"]."""
    n = len(tc)
    events = []
    if n == 0 or sum(r[3] for r in runs) == 0:
        return segs, events
    pos = np.arange(n)
    rk = np.searchsorted(np.array([r[1] for r in runs[1:]], int), pos, side="right")
    poff = np.array([r[0] for r in runs], float)[rk]
    onp = _consistent(tc, cc, poff, tol) & (pos <= np.array([r[2] for r in runs], int)[rk])
    big = int(np.argmax([r[3] for r in runs]))      # the path keeps one reference run
    cand_a = [k for k, r in enumerate(runs)
              if len(runs) > 1 and r[3] < REPLAY_MIN_N and k != big]
    is_cand = np.zeros(len(runs), bool)
    is_cand[cand_a] = True
    amt = tc - poff
    # director fix: a strip whose clock repeats the previous clocked strip's reading
    # is a frozen or repeated frame (a stall); it is never an anchor, never an edge
    # of a fit and never evidence that a mission time is already covered
    dup = np.r_[False, cc[1:] == cc[:-1]]
    aidx = np.flatnonzero(onp & ~is_cand[rk] & ~dup)
    aidx = aidx[np.argsort(amt[aidx], kind="stable")]
    asort = amt[aidx]
    if gauges is not None:
        comp = _comparable(gauges)
        cmpc = {s: comp[s][ci] for s in GAUGE_SLOTS}
        vals = {s: gauges[s][0][ci] for s in GAUGE_SLOTS}
        ints = {s: gauges[s][1][ci] for s in GAUGE_SLOTS}
        cin = gauges["cinema"][ci]

    def fits(bi, off):
        if gauges is None:
            return None
        anyc = np.zeros(len(bi), bool)
        for s in GAUGE_SLOTS:
            anyc |= cmpc[s][bi]
        hit = np.flatnonzero(anyc & ~dup[bi])
        if not hit.size:
            return None
        ncmp = nbad = 0
        for e, before in ((int(bi[hit[0]]), True), (int(bi[hit[-1]]), False)):
            me = float(tc[e] - off)
            if before:
                lo = int(np.searchsorted(asort, me - TREND_WINDOW_S, side="left"))
                hi = int(np.searchsorted(asort, me, side="left"))
                pool = aidx[lo:hi][::-1]
            else:
                lo = int(np.searchsorted(asort, me, side="right"))
                hi = int(np.searchsorted(asort, me + TREND_WINDOW_S, side="right"))
                pool = aidx[lo:hi]
            pool = pool[cin[pool] == cin[e]]
            for s in GAUGE_SLOTS:
                if not cmpc[s][e]:
                    continue
                p = pool[cmpc[s][pool]][:TREND_N]
                f = _trend(amt[p] - me, vals[s][p])
                if f is None:
                    continue
                ncmp += 1
                if abs(vals[s][e] - f[0]) > _tol(s, f[1], f[0], ints[s][e]):
                    nbad += 1
        if ncmp == 0:
            return None
        return nbad == 0

    def event(bi, oc, oa):
        a, b = float(tc[bi[0]]), float(tc[bi[-1]])
        amb.append([a, b])
        events.append((a, b, int(np.round(a - oc)), int(np.round(b - oc)),
                       float(oc), float(oa)))

    onmask, newoff = onp.copy(), poff.copy()
    amb, forced = [], []
    # (a) short path runs
    for k in cand_a:
        o, i0, i1, _ = runs[k]
        bi = np.flatnonzero(onp[i0:i1 + 1] & (rk[i0:i1 + 1] == k)) + i0
        if not bi.size:
            continue
        nb = [runs[j][0] for j in (k - 1, k + 1) if 0 <= j < len(runs)]
        fc = fits(bi, o)
        fas = [fits(bi, x) for x in nb]
        fa = True if any(x is True for x in fas) else (
            False if any(x is False for x in fas) else None)
        if fc is True and fa is not True:
            continue                        # real: the run stays
        onmask[bi] = False                  # glitch or ambiguous: off the path
        if not (fa is True and fc is not True):
            event(bi, o, nb[0])
    # (b) short off-path clocked blocks (same grouping as _label)
    blocks, cur, cv = [], [], []
    for i in np.flatnonzero(~onp).tolist():
        c = float(tc[i] - cc[i])
        if cur and i == cur[-1] + 1 and abs(c - float(np.median(cv))) <= tol:
            cur.append(i)
            cv.append(c)
        else:
            if cur:
                blocks.append((cur, cv))
            cur, cv = [i], [c]
    if cur:
        blocks.append((cur, cv))
    for cur, cv in blocks:
        if not (GLITCH_WARN_MIN_N <= len(cur) < REPLAY_MIN_N):
            continue
        bi = np.array(cur, int)
        oc, oa = float(np.median(cv)), float(poff[int(bi[0])])
        # director fix: first ask whether the block can sit at its own clock at all
        # (mission time strictly increasing against the nearest on-path strips;
        # frozen frames are ignored). If it cannot, the clock alone already rules it
        # out (a repeat): it is never used, so no gauge arbitration is needed; it is
        # a replay when the gauges show real flight data at its claimed time,
        # otherwise a clock glitch as before.
        bk = bi[~dup[bi]]
        if not bk.size:
            continue
        b0, b1 = int(bk[0]), int(bk[-1])
        p, q = b0 - 1, b1 + 1
        while p >= 0 and (not onmask[p] or dup[p]):
            p -= 1
        while q < n and (not onmask[q] or dup[q]):
            q += 1
        ok_p = p < 0 or tc[p] - newoff[p] < tc[b0] - oc
        ok_q = q >= n or tc[b1] - oc < tc[q] - newoff[q]
        fc, fa = fits(bi, oc), fits(bi, oa)
        if not (ok_p and ok_q):
            if fc is True and fa is not True:
                forced.append([float(tc[b0]), float(tc[b1])])   # replay
            continue
        if fc is True and fa is not True:
            onmask[bk] = True               # real: a new run at its own clock
            newoff[bk] = oc
            lo, hi = max(p, 0), min(q, n)
            onmask[lo:hi][dup[lo:hi]] = False   # frozen frames between neighbours
        elif fa is True and fc is not True:
            pass                            # glitch: stays off the path
        else:
            event(bi, oc, oa)
    new_runs = []
    for i in np.flatnonzero(onmask).tolist():
        o = float(newoff[i])
        if new_runs and new_runs[-1][0] == o:
            new_runs[-1][2] = i
            new_runs[-1][3] += 1
        else:
            new_runs.append([o, i, i, 1])
    if not new_runs:
        return segs, []
    segs = _build_segs(t, tc, [tuple(r) for r in new_runs])
    if amb:
        segs[0].setdefault("ambiguous", []).extend(amb)
    if forced:
        segs[0].setdefault("forced_replay", []).extend(forced)
    return segs, events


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
        ta, tb = float(t[ii[0]]), float(t[ii[-1]])
        if any(a <= ta and tb <= b for a, b in segments[0].get("forced_replay", ())):
            rep = True
        if rep:
            reason[ii] = "replay"
        is_amb = any(a <= tb and ta <= b for a, b in segments[0].get("ambiguous", ()))
        blocks.append({"idx": ii, "offset": o, "replay": rep, "mt0": m0, "mt1": m1,
                       "ambiguous": is_amb,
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
    for a, b in segments[0].get("ambiguous", ()):
        with np.errstate(invalid="ignore"):
            reason[(t >= a) & (t <= b)] = "clock_ambiguous"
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
    segs = _build_segs(t, tc, runs)
    ci = np.flatnonzero(m)[order]
    segs, amb_events = _arbitrate(t, tc, cc, ci, runs, segs, tol, gauges)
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
        elif not blk.get("ambiguous") and len(blk["idx"]) >= GLITCH_WARN_MIN_N:
            glitches.append(rec)
            warns.append(f"clock glitch: video t {blk['t0']:.0f} to {blk['t1']:.0f} read a "
                         f"clock off by {blk['clock_error_s']:+.0f} s; not used")
    for a_t0, a_t1, a_m0, a_m1, a_oc, a_oa in amb_events:
        warns.append(f"HIGH: ambiguous clock: video t {a_t0:.0f} to {a_t1:.0f} claims mission "
                     f"time {a_m0} to {a_m1} (offset {a_oc:.0f}) but the gauges cannot tell "
                     f"it from offset {a_oa:.0f}; not used")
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
    high = frac_fl > UNUSABLE_FRAC or bool(replays) or n_coherent > 0 or bool(amb_events)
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
