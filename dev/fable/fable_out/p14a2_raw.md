=== EDIT: flightreplay/timebase.py ===
<<<<<<< OLD
REASONS = ("ok", "clock_mismatch", "unbracketed", "replay", "clockless_jump")
=======
REASONS = ("ok", "clock_mismatch", "unbracketed", "replay", "clockless_jump", "clock_ambiguous")
>>>>>>> NEW

=== EDIT: flightreplay/timebase.py ===
<<<<<<< OLD
def _seg_index(t, segments):
=======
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
    aidx = np.flatnonzero(onp & ~is_cand[rk])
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
        hit = np.flatnonzero(anyc)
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
        b0, b1 = int(bi[0]), int(bi[-1])
        oc, oa = float(np.median(cv)), float(poff[b0])
        fc, fa = fits(bi, oc), fits(bi, oa)
        if fc is True and fa is not True:
            p, q = b0 - 1, b1 + 1
            while p >= 0 and not onmask[p]:
                p -= 1
            while q < n and not onmask[q]:
                q += 1
            ok_p = p < 0 or tc[p] - newoff[p] < tc[b0] - oc
            ok_q = q >= n or tc[b1] - oc < tc[q] - newoff[q]
            if ok_p and ok_q:
                onmask[bi] = True           # real: a new run at its own clock
                newoff[bi] = oc
            else:
                forced.append([float(tc[b0]), float(tc[b1])])   # replay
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
>>>>>>> NEW

=== EDIT: flightreplay/timebase.py ===
<<<<<<< OLD
        if rep:
            reason[ii] = "replay"
        blocks.append({"idx": ii, "offset": o, "replay": rep, "mt0": m0, "mt1": m1,
=======
        ta, tb = float(t[ii[0]]), float(t[ii[-1]])
        if any(a <= ta and tb <= b for a, b in segments[0].get("forced_replay", ())):
            rep = True
        if rep:
            reason[ii] = "replay"
        is_amb = any(a <= tb and ta <= b for a, b in segments[0].get("ambiguous", ()))
        blocks.append({"idx": ii, "offset": o, "replay": rep, "mt0": m0, "mt1": m1,
                       "ambiguous": is_amb,
>>>>>>> NEW

=== EDIT: flightreplay/timebase.py ===
<<<<<<< OLD
    flush()
    brk = np.zeros(n, bool)
    if gauges is not None:
=======
    flush()
    for a, b in segments[0].get("ambiguous", ()):
        with np.errstate(invalid="ignore"):
            reason[(t >= a) & (t <= b)] = "clock_ambiguous"
    brk = np.zeros(n, bool)
    if gauges is not None:
>>>>>>> NEW

=== EDIT: flightreplay/timebase.py ===
<<<<<<< OLD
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
=======
    segs = _build_segs(t, tc, runs)
    ci = np.flatnonzero(m)[order]
    segs, amb_events = _arbitrate(t, tc, cc, ci, runs, segs, tol, gauges)
    lab = _label(t, ca, segs, tol, BRACKET_S, gauges)
>>>>>>> NEW

=== EDIT: flightreplay/timebase.py ===
<<<<<<< OLD
        elif len(blk["idx"]) >= GLITCH_WARN_MIN_N:
=======
        elif not blk.get("ambiguous") and len(blk["idx"]) >= GLITCH_WARN_MIN_N:
>>>>>>> NEW

=== EDIT: flightreplay/timebase.py ===
<<<<<<< OLD
    n_coherent, n_junk = 0, 0
    for run in _reason_index_runs(t, reason, "clockless_jump"):
=======
    for a_t0, a_t1, a_m0, a_m1, a_oc, a_oa in amb_events:
        warns.append(f"HIGH: ambiguous clock: video t {a_t0:.0f} to {a_t1:.0f} claims mission "
                     f"time {a_m0} to {a_m1} (offset {a_oc:.0f}) but the gauges cannot tell "
                     f"it from offset {a_oa:.0f}; not used")
    n_coherent, n_junk = 0, 0
    for run in _reason_index_runs(t, reason, "clockless_jump"):
>>>>>>> NEW

=== EDIT: flightreplay/timebase.py ===
<<<<<<< OLD
    high = frac_fl > UNUSABLE_FRAC or bool(replays) or n_coherent > 0
=======
    high = frac_fl > UNUSABLE_FRAC or bool(replays) or n_coherent > 0 or bool(amb_events)
>>>>>>> NEW

=== EDIT: flightreplay/pipeline.py ===
<<<<<<< OLD
ALWAYS_DROPPED = ("replay", "clockless_jump")   # never used, whatever DROP_CLOCK_MISMATCH says (p12a)
=======
ALWAYS_DROPPED = ("replay", "clockless_jump", "clock_ambiguous")   # never used, whatever DROP_CLOCK_MISMATCH says (p12a)
>>>>>>> NEW

Notes:
- Nothing here has been run; the edits are untested.
- The run with the most on-path strips is never a candidate (a), so the path always keeps one reference run; say so if you want every short run arbitrated even when all runs are short.
- When the frame has no gauge columns, fits returns None, so every short run or 5 to 29 strip off-path block becomes ambiguous (severity high); this follows the rule as written but may break clock-only test fixtures.
- "Covered by another run" is folded into the strictly-increasing check against the nearest on-path strips before and after the block; a real block that fails it is stored in `segs[0]["forced_replay"]` and marked "replay" in `_label`'s `flush`, so `apply_segments` reproduces it.
- With two neighbours the warning reports the earlier neighbour's offset as oa; `counts`, `bad` and the `apply_segments` docstring were left as they are apart from the new reason in REASONS.