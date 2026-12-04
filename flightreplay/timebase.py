"""Time base: map video seconds to mission seconds using the on-screen mission clock.

Mission time = video_t - offset. The clock sign glyph is rarely read, so the fit
uses the unsigned clock (clock_abs) and a mode search that is robust to misreads,
countdown strips and holds. fit_segments / apply_segments give a piecewise time
base (one offset per segment) that survives stream stalls and flags replays.
"""
import numpy as np
import pandas as pd

TOL_S = 1.5
BRACKET_S = 300    # director edit (was 10): a clockless strip is used when consistent clocks of the same segment lie on both sides within 300 s; a stall in between would have changed the offset
REPLAY_OVERLAP_S = 0     # any mission time overlap with an earlier segment is a replay (director edit, was 5)
UNUSABLE_FRAC = 0.10
UNBRACKETED_RUN_WARN = 10   # warn for every run of at least this many consecutive unbracketed strips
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


def _unbracketed_runs(t, reason):
    """(n, t_first, t_last) for every run of consecutive unbracketed strips, in
    video time order."""
    order = np.argsort(t, kind="stable")
    unb = np.array([x == "unbracketed" for x in reason[order]], bool)
    edges = np.flatnonzero(np.diff(np.r_[False, unb, False]))
    return [(int(b - a), float(t[order[a]]), float(t[order[b - 1]]))
            for a, b in zip(edges[::2], edges[1::2])]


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
