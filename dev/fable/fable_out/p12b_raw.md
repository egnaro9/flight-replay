=== FILE: flightreplay/timebase.py ===
```python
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
```

=== FILE: crosscheck/callouts.py ===
```python
"""Find host callouts (Max Q, MECO, staging, SECO) in webcast auto-captions (YouTube en-orig VTT).

Video time is mapped to mission time with the clock offset that flightreplay derived from the
overlay clock (runs/<name>/telemetry.json meta.clock_offset_s): mission t = video t - offset.
Auto-caption cue start times are word-level for en-orig captions; a callout is said at or shortly
after the event, so callout time is an upper bound on the event time, typically within a few s.
Output stores only, per launch and event, the callout time (mission s) and a quote of at most
8 words around the matched phrase: {launch: {event: {"mission_t": s, "quote": text}}}, plus a
top-level "_snapshot" object that describes the source.

The captions (crosscheck/captions/*.vtt) are not redistributed. Without them this script leaves
the frozen crosscheck/callouts.json unchanged and exits 0.
Usage: python crosscheck/callouts.py  -> crosscheck/callouts.json
"""
import datetime, json, os, re, glob, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATTERNS = {
    "max_q": r"\bmax(imum)? ?q\b|\bmax queue\b|\bmax cue\b",
    "meco": r"\bmeco\b|\bmeeko\b|\bmeek ?o\b|main engine cut ?off",
    "stage_sep": r"stage sep|separation confirmed|hot stag",
    "ses1": r"second stage (engine )?(start|ignition)|ses ?1\b|ses one",
    "seco": r"\bseco\b|\bsecko\b|second stage engine cut ?off|ship (engine )?cut ?off|\bshutdown\b|\bengine cut ?off",
}
ANTICIPATION = r"coming up|approaching|when we get|we expect|expect|in about|will |should |next|upcoming"
MIN_T = {"max_q": 30, "meco": 100, "stage_sep": 100, "ses1": 100, "seco": 400}
MAX_WORDS = 8
NO_CAPTIONS_MSG = ("captions not found in crosscheck/captions; crosscheck/callouts.json is a "
                   "frozen snapshot and was left unchanged")


def snapshot():
    return {"source": "webcast auto-captions (YouTube), cue times converted to mission time",
            "generated": datetime.date.today().isoformat(),
            "note": "frozen snapshot; captions are not redistributed"}


def cues(path):
    txt = open(path, encoding="utf-8").read()
    out = []
    for block in txt.split("\n\n"):
        m = re.search(r"(\d+):(\d+):(\d+)\.(\d+) --> ", block)
        if not m:
            continue
        t0 = int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) + int(m[4]) / 1000
        lines = [l for l in block.split("\n")[1:] if l.strip()]
        raw = " ".join(lines)
        # word-level timestamps <00:00:01.234><c> word</c>
        words = re.findall(r"<(\d+):(\d+):(\d+)\.(\d+)><c>\s*([^<]*)</c>", raw)
        plain = re.sub(r"<[^>]+>", "", raw)
        out.append((t0, plain.lower(), [(int(a) * 3600 + int(b) * 60 + int(c) + int(d) / 1000, w.lower()) for a, b, c, d, w in words]))
    return out


def quote(text, pat, n=MAX_WORDS):
    """At most n words of the cue around the matched phrase (speaker markers removed)."""
    text = text.replace("&gt;", " ").strip()
    m = re.search(pat, text)
    spans = [(w.start(), w.end()) for w in re.finditer(r"\S+", text)]
    if not spans:
        return ""
    hit = [i for i, (a, b) in enumerate(spans) if m and a < m.end() and b > m.start()] or [0]
    lo, hi = hit[0], min(hit[-1], hit[0] + n - 1)
    while hi - lo + 1 < n and (lo > 0 or hi < len(spans) - 1):
        if lo > 0:
            lo -= 1
        if hi - lo + 1 < n and hi < len(spans) - 1:
            hi += 1
    return " ".join(text[a:b] for a, b in spans[lo:hi + 1])


def bare_shutdown(q):
    """True when the quote is only the word "shutdown" (it does not say which engine)."""
    return re.sub(r"[^a-z]", "", q.lower()) == "shutdown"


def pick(hits):
    """One callout per event: the earliest cue that starts with the host-change marker '>>'
    (a new speaker, which is how the launch control callouts appear in the captions) and has the
    keyword within its first 40 characters, not phrased as anticipation, after MIN_T. A "seco"
    candidate whose quote is only "shutdown." is never used."""
    out = {}
    for ev, hs in hits.items():
        c = [h for h in hs if h["text"].startswith("&gt;&gt;") and not h["anticipation"]
             and h["mission_t"] >= MIN_T[ev] and re.search(PATTERNS[ev], h["text"][:48])]
        c = [(h, quote(h["text"], PATTERNS[ev])) for h in c]
        if ev == "seco":
            c = [(h, q) for h, q in c if not bare_shutdown(q)]
        if c:
            best, q = min(c, key=lambda x: x[0]["mission_t"])
            out[ev] = {"mission_t": best["mission_t"], "quote": q}
    return out


def main():
    if not glob.glob(os.path.join(ROOT, "crosscheck", "captions", "*.vtt")):
        print(NO_CAPTIONS_MSG)
        return 0
    cfg = json.load(open(os.path.join(ROOT, "data", "launches.json")))
    res = {}
    for name in [n for n, c in cfg.items() if not n.startswith("_") and isinstance(c, dict)]:
        files = sorted(glob.glob(os.path.join(ROOT, "crosscheck", "captions", f"{name}.en*.vtt")))
        tj = os.path.join(ROOT, "runs", name, "telemetry.json")
        if not files or not os.path.exists(tj):
            print(name, "no captions" if not files else "no run")
            continue
        off = json.load(open(tj))["meta"]["clock_offset_s"]
        hits = {}                                       # kept in memory only, never written
        seen = set()
        for t0, plain, words in cues(files[0]):
            key = (round(t0), plain)
            if key in seen:
                continue
            seen.add(key)
            for ev, pat in PATTERNS.items():
                m = re.search(pat, plain)
                if m:
                    anticipation = bool(re.search(ANTICIPATION, plain))
                    first = m.group(0).split()[0]
                    tw = next((tw for tw, w in words if w.strip(" .,!?").startswith(first[:3])), None)
                    mt = (tw if tw is not None else t0) - off
                    if -30 <= mt <= 700:
                        hits.setdefault(ev, []).append({"mission_t": round(mt, 1), "anticipation": anticipation, "text": plain[:120]})
        res[name] = pick(hits)
    doc = {"_snapshot": snapshot()}
    doc.update(res)
    with open(os.path.join(ROOT, "crosscheck", "callouts.json"), "w") as f:
        json.dump(doc, f, indent=1)
    for n, r in res.items():
        print(n)
        for ev, h in r.items():
            print(f"   {ev:9s} T+{h['mission_t']:7.1f}  {h['quote']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

=== FILE: crosscheck/timeline_check.py ===
```python
"""Event timing check: derived events against SpaceX's published timeline and the webcast callouts.

Sources:
  crosscheck/spacex/<launch>.json  timeline from the SpaceX mission page API (content.spacex.com,
                                   public, retrieved 2026-12-04). SpaceX marks it "All Times
                                   Approximate"; it is the planned sequence, not a measurement.
  crosscheck/callouts.json         launch-control callouts found in the webcast auto-captions
                                   (crosscheck/callouts.py; caption cue times, a few s resolution).
                                   Frozen snapshot; top-level keys starting with "_" are metadata.
Falcon "stage_sep" in flightreplay is the overlay switch to the stage 2 view, which comes after
the physical separation; it is listed next to SpaceX "1st and 2nd stages separate" with that note.
Launches come from data/launches.json (those with a crosscheck/spacex/<launch>.json); launches
without runs/<launch>/telemetry.json are skipped.
Usage: python crosscheck/timeline_check.py -> crosscheck/timeline_check.json (+ table on stdout)
"""
import json, os, re
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIRST = {"falcon": "stage1", "starship": "booster"}
MAP = [  # (regex on the SpaceX description, event key, families)
    (r"^Max Q", "max_q", ("falcon", "starship")),
    (r"MECO", "meco", ("falcon", "starship")),
    (r"Hot-staging", "stage_sep", ("starship",)),
    (r"1st (and|&) 2nd stages? separate", "stage_sep", ("falcon",)),
    (r"SES-1", "ses1", ("falcon",)),
    (r"[Bb]oostback burn (begins|start)", "boostback_start", ("falcon", "starship")),
    (r"[Bb]oostback burn (ends|shutdown)", "boostback_end", ("falcon", "starship")),
    (r"SECO-1|^Starship engine cutoff", "seco", ("falcon", "starship")),
]


def launches():
    cfg = json.load(open(os.path.join(ROOT, "data", "launches.json")))
    return [n for n, c in cfg.items() if not n.startswith("_") and isinstance(c, dict)
            and os.path.exists(os.path.join(ROOT, "crosscheck", "spacex", f"{n}.json"))]


def load_callouts(path=None):
    """callouts.json without its metadata keys (top-level keys starting with "_")."""
    path = path or os.path.join(ROOT, "crosscheck", "callouts.json")
    raw = json.load(open(path))
    return {k: v for k, v in raw.items() if not k.startswith("_") and isinstance(v, dict)}


def note(n, key, d, fam):
    if d and key == "stage_sep" and fam == "falcon":
        return "flightreplay value is the overlay switch to the stage 2 view, which comes after separation"
    if d and key == "ses1" and "ignition may be earlier" in d.get("method", ""):
        return "derived time is when stage 2 data starts (overlay switch); ignition may be earlier, so this is an upper bound"
    if n == "ss14" and key == "seco":
        return ("Flight 14: a Raptor vacuum engine shut down early and the ship burned its other engines "
                "longer than planned (SpaceX mission page)")
    if d is None and n.startswith("ss") and key.startswith("boostback"):
        return "booster readout hidden during boostback (overlay shows only the ship)"
    if d is None and n in ("f9a", "nrol") and key in ("stage_sep", "ses1", "seco"):
        return "no stage 2 telemetry in this webcast"
    if d is None and n == "old23" and key == "seco":
        return "webcast ends before SECO-1"
    return ""


def hms(s):
    h, m, sec = (int(x) for x in s.split(":"))
    return h * 3600 + m * 60 + sec


def fmt(t):
    if t is None:
        return "-"
    t = round(t)
    return f"T+{t // 60}:{t % 60:02d}"


def main():
    calls = load_callouts()
    rows, sources, skipped = [], {}, []
    for n in launches():
        tj = os.path.join(ROOT, "runs", n, "telemetry.json")
        if not os.path.exists(tj):
            skipped.append(n)
            continue
        doc = json.load(open(tj))
        fam = doc["meta"]["family"]
        tel = pd.read_csv(os.path.join(ROOT, "runs", n, "telemetry.csv"))
        ev = {}
        for e in doc["events"]:
            ev.setdefault(e["key"], e)
        sx = json.load(open(os.path.join(ROOT, "crosscheck", "spacex", f"{n}.json")))
        sources[n] = sx["page"]
        pub = {}
        for item in sx["timeline"]:
            for pat, key, fams in MAP:
                if fam in fams and re.search(pat, item["description"]) and key not in pub:
                    pub[key] = (hms(item["time"]), item["description"])
        co = calls.get(n, {})
        co = co.get("callouts", co)                    # also accepts the older nested format
        for key in ("max_q", "meco", "stage_sep", "ses1", "boostback_start", "boostback_end", "seco"):
            d = ev.get(key)
            p = pub.get(key)
            c = co.get(key) if key in ("max_q", "meco", "seco") or (key == "stage_sep" and fam == "starship") else None
            if d is None and p is None and c is None:
                continue
            dt = d["t"] if d else None
            extra = {}
            if key == "meco" and fam == "falcon":
                g = tel[tel.vehicle == "stage1"].set_index("t")["g_overlay"].loc[90:200].dropna()
                hi = g[g >= 2.0]
                if len(hi):
                    after = g.loc[hi.index.min():]
                    low = after[after < 1.0]
                    if len(low):
                        extra = {"overlay_g_below_1_t": int(low.index.min()),
                                 "overlay_g_note": "first second the overlay's own G-FORCE readout is below 1.0 g after MECO (independent of the speed-derived event)"}
            if key == "max_q" and d:
                q = tel[tel.vehicle == FIRST[fam]].set_index("t")["q_kpa"].loc[0:150]
                win = q[q >= 0.95 * q.max()].index
                extra = {"q_95pct_window": [int(win.min()), int(win.max())]}
                if p:
                    extra["q_at_spacex_t_pct_of_peak"] = round(100 * float(q.get(p[0])) / float(q.max()), 1)
            rows.append({"launch": n, "event": key, "derived_t": dt,
                         "spacex_t": p[0] if p else None, "spacex_text": p[1] if p else None,
                         "callout_t": c["mission_t"] if c else None,
                         "derived_minus_spacex_s": (dt - p[0]) if (d and p) else None,
                         "derived_minus_callout_s": round(dt - c["mission_t"], 1) if (d and c) else None,
                         **extra, "note": note(n, key, d, fam)})
    json.dump({"rows": rows, "sources": sources, "skipped_no_run": skipped},
              open(os.path.join(ROOT, "crosscheck", "timeline_check.json"), "w"), indent=1)
    print(f"{'launch':6s} {'event':16s} {'derived':>8s} {'SpaceX':>8s} {'callout':>8s} {'d-SpX':>6s} {'d-call':>6s}")
    for r in rows:
        print(f"{r['launch']:6s} {r['event']:16s} {fmt(r['derived_t']):>8s} {fmt(r['spacex_t']):>8s} {fmt(r['callout_t']):>8s} "
              f"{'' if r['derived_minus_spacex_s'] is None else r['derived_minus_spacex_s']:>6} {'' if r['derived_minus_callout_s'] is None else r['derived_minus_callout_s']:>6} {r.get('q_at_spacex_t_pct_of_peak', '')}{('G<1 at ' + fmt(r['overlay_g_below_1_t'])) if r.get('overlay_g_below_1_t') else ''} {r['note']}")
    if skipped:
        print("skipped (no run):", ", ".join(skipped))
    return rows


if __name__ == "__main__":
    main()
```

=== FILE: tests/test_round2.py ===
```python
"""Round 2 tests: regressions N1 to N4, NROL and ss14 time base cases, the gate
jitter pin, constant pins through behaviour, and the Max Q window. No footage."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from flightreplay import cli, physics, timebase, vehicles

ROOT = Path(__file__).resolve().parents[1]
GLYPHS = ROOT / "data" / "glyphs"
F9B = GLYPHS / "f9b.glyphs.csv"
F9B_OFFSET = 759
G_KMH = 9.80665 * 3.6            # 1 g in km/h per second


# ---------------------------------------------------------------- helpers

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


def _glyphs():
    """f9b glyph rows as strings (clock text keeps its leading zeros) and numeric t."""
    g = pd.read_csv(F9B, dtype=str, keep_default_na=False)
    return g, pd.to_numeric(g["t"]).to_numpy(float)


def _t_text(x):
    return str(int(x)) if float(x) == int(x) else repr(float(x))


def _write(g, path):
    order = np.argsort(pd.to_numeric(g["t"]).to_numpy(float), kind="stable")
    g.iloc[order].to_csv(path, index=False)
    return path


def _events(doc):
    ev = {}
    for e in doc["events"]:
        ev.setdefault(e["key"], e)
    return ev


# ---------------------------------------------------------------- pipeline fixtures

@pytest.fixture(scope="module")
def base_run(tmp_path_factory):
    return _run(F9B, tmp_path_factory.mktemp("f9b_base"))


@pytest.fixture(scope="module")
def n1_run(tmp_path_factory):
    d = tmp_path_factory.mktemp("n1")
    g, t = _glyphs()
    keep = g[~((t >= 1000) & (t <= 1039))]
    cp = g[(g["kind"] == "gauge") & (t >= 760) & (t <= 799)].copy()
    cp["t"] = [_t_text(float(x) + 240) for x in cp["t"]]
    csv = _write(pd.concat([keep, cp], ignore_index=True), d / "n1.glyphs.csv")
    return _run(csv, d / "out")


@pytest.fixture(scope="module")
def nrol_run(tmp_path_factory):
    return _run(GLYPHS / "nrol.glyphs.csv", tmp_path_factory.mktemp("nrol"),
                site="slc4e", azimuth="180", name="nrol")


@pytest.fixture(scope="module")
def ss14_run(tmp_path_factory):
    return _run(GLYPHS / "ss14.glyphs.csv", tmp_path_factory.mktemp("ss14"),
                site="starbase", azimuth="97", name="ss14")


@pytest.fixture(scope="module", params=[100, -100], ids=["plus100", "minus100"])
def n2_run(request, tmp_path_factory):
    d = tmp_path_factory.mktemp("n2")
    g, t = _glyphs()
    m = (g["kind"] == "clock").to_numpy() & (t >= 900) & (t <= 904)
    assert int(m.sum()) == 5
    text = []
    for x in t[m]:
        s = int(round(x)) - F9B_OFFSET + request.param      # unsigned clock, T+ in both cases
        text.append("%02d%02d%02d" % (s // 3600, s // 60 % 60, s % 60))
    g.loc[m, "text"] = text
    csv = _write(g, d / "n2.glyphs.csv")
    return _run(csv, d / "out")


@pytest.fixture(scope="module")
def n3_run(tmp_path_factory):
    d = tmp_path_factory.mktemp("n3")
    g, t = _glyphs()
    cx = pd.to_numeric(g["cx"], errors="coerce").to_numpy(float)
    drop = (g["kind"] == "gauge").to_numpy() & (cx > 0.7) & (t >= 930) & (t <= 939)
    csv = _write(g[~drop], d / "n3.glyphs.csv")
    return _run(csv, d / "out")


# ---------------------------------------------------------------- a. N1

def test_n1_clockless_replay_exits_3_and_is_not_used(n1_run):
    rc, out = n1_run
    assert rc == 3
    assert any("clockless jump" in w for w in _doc(out)["warnings"])
    tel = _tel(out)
    s1 = tel[(tel["vehicle"] == "stage1") & (tel["t"] >= 241) & (tel["t"] <= 280)]
    assert not ((s1["speed_status"] == "read") & (s1["speed_kmh"] < 5000)).any()
    assert not ((s1["alt_status"] == "read") & (s1["alt_km"] < 50)).any()


# ---------------------------------------------------------------- b. NROL junk

def test_nrol_clockless_junk_is_dropped_without_high_severity(nrol_run):
    rc, out = nrol_run
    assert rc == 0
    r = _readings(out)
    sel = r[(r["t"] >= 1034) & (r["t"] <= 1044)]
    assert len(sel) == 11
    assert set(sel["tb_reason"]) == {"clockless_jump"}


# ---------------------------------------------------------------- c. ss14

SS14_MIN_CLOCKLESS_OK = 60     # see note in the reply: T+441..524 holds 84 strips at most


def test_ss14_clockless_run_between_clocks_is_used(ss14_run):
    rc, out = ss14_run
    assert rc == 0
    r = _readings(out)
    m = ((r["tb_reason"] == "ok") & r["clock_txt"].isna()
         & (r["mt"] >= 441) & (r["mt"] <= 524))
    assert int(m.sum()) >= SS14_MIN_CLOCKLESS_OK


# ---------------------------------------------------------------- d. N2

def test_n2_clock_glitch_is_dropped_and_events_hold(n2_run):
    rc, out = n2_run
    assert rc == 0
    r = _readings(out)
    blk = r[(r["t"] >= 900) & (r["t"] <= 904)]
    assert len(blk) == 5 and set(blk["tb_reason"]) == {"clock_mismatch"}
    doc = _doc(out)
    tb = doc["meta"]["timebase"]
    n_seg = tb["n_segments"] if "n_segments" in tb else len(tb["segments"])
    assert n_seg == 1
    ev = _events(doc)
    assert abs(ev["meco"]["t"] - 150) <= 2
    assert abs(ev["seco"]["t"] - 525) <= 2
    assert any(w.startswith("clock glitch") for w in doc["warnings"])


# ---------------------------------------------------------------- e. N3

def test_n3_missing_right_pair_keeps_left_pair_on_stage1(n3_run, base_run):
    rc, out = n3_run
    assert rc == 0 and base_run[0] == 0
    tel, base = _tel(out), _tel(base_run[1])
    win = (tel["t"] >= 171) & (tel["t"] <= 180)
    s2 = tel[(tel["vehicle"] == "stage2") & win]
    assert not (s2["speed_status"] == "read").any()
    s1 = tel[(tel["vehicle"] == "stage1") & win].set_index("t")
    b1 = base[(base["vehicle"] == "stage1") & (base["t"] >= 171)
              & (base["t"] <= 180)].set_index("t")
    assert sorted(s1.index) == list(range(171, 181))
    assert set(s1["speed_status"]) == {"read"}
    for t in range(171, 181):
        assert s1.loc[t, "speed_kmh"] == pytest.approx(b1.loc[t, "speed_kmh"], rel=0.01)


# ---------------------------------------------------------------- f. gate (GATE_JITTER_S)

def _step_track(step_g):
    mt = np.arange(300, 361)
    v = 30000.0 + 10.0 * (mt - 300)
    v[mt >= 330] += step_g * G_KMH               # one 1 s step, the track stays shifted
    raw = pd.DataFrame({"mt": mt, "speed_kmh": v, "alt_km": 200.0, "g_overlay": np.nan,
                        "source_slot": "L"})
    out = physics.clean_track(raw, "stage1")
    status = out.loc[out["mt"] == 330, "speed_status"].iloc[0]
    return status, out.attrs["clean_stats"]["speed"]["gate"]


def test_gate_keeps_11_g_step_over_1_s():
    status, n_gate = _step_track(11.0)
    assert n_gate == 0
    assert status == "read"


def test_gate_drops_13_g_step_over_1_s():
    status, n_gate = _step_track(13.0)
    assert n_gate >= 1
    assert status != "read"


# ---------------------------------------------------------------- g. pins: time base

def _clock(t, ca):
    return pd.DataFrame({"t": np.asarray(t), "clock_abs": np.asarray(ca, float)})


def _tb(n, off=100):
    """Clocked strips with smooth gauges: mission time 0..n-1, 10 km/h and 0.1 km per s."""
    mt = np.arange(n)
    return pd.DataFrame({"t": mt + off, "clock_abs": mt.astype(float),
                         "L1": 10.0 * mt, "L2": 0.1 * mt})


def _hide(df, a, b):
    """Rows (bool mask) with mission time a..b; their clock is removed."""
    m = ((df["t"] - 100 >= a) & (df["t"] - 100 <= b)).to_numpy()
    df.loc[m, "clock_abs"] = np.nan
    return m


def _fit(df):
    segs, info = timebase.fit_segments(df)
    return timebase.apply_segments(df, segs), info


def test_bracket_400_strip_clockless_run_is_not_fully_bracketed():
    df = _tb(900)
    m = _hide(df, 200, 599)
    r, info = _fit(df)
    assert info["reason_counts"]["unbracketed"] > 0
    assert "unbracketed" in set(r.loc[m, "tb_reason"])
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}


def test_bracket_200_strip_clockless_run_is_used():
    df = _tb(900)
    m = _hide(df, 200, 399)
    r, info = _fit(df)
    assert set(r.loc[m, "tb_reason"]) == {"ok"}
    assert r["clock_ok"].all()
    assert info["reason_counts"]["unbracketed"] == 0


@pytest.mark.parametrize("period,high", [(5, True), (20, False)])
def test_unusable_fraction_sets_high_severity(period, high):
    t = np.arange(100, 400)
    mt = t - 100
    ca = mt.astype(float)
    ca[(mt % period == 2) & (mt >= 20)] = 9999.0     # about 19 percent or 5 percent
    _, info = timebase.fit_segments(_clock(t, ca))
    assert info["n_segments"] == 1
    assert (info["severity"] == "high") == high


def test_short_run_10_discontinuous_clockless_strips_are_used_unchecked():
    df = _tb(300)
    m = _hide(df, 100, 109)
    df.loc[m, "L1"] += 5000.0
    r, info = _fit(df)
    assert set(r["tb_reason"]) == {"ok"}
    assert info["reason_counts"]["clockless_jump"] == 0


def test_short_run_12_discontinuous_clockless_strips_are_clockless_jump():
    df = _tb(300)
    m = _hide(df, 100, 111)
    df.loc[m, "L1"] += 5000.0                        # coherent among themselves: like a replay
    r, info = _fit(df)
    assert set(r.loc[m, "tb_reason"]) == {"clockless_jump"}
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}
    assert info["severity"] == "high"
    assert any("clockless jump" in w for w in info["warnings"])


def test_clockless_junk_run_is_dropped_with_severity_warn():
    df = _tb(300)
    m = _hide(df, 100, 111)
    df.loc[m, "L1"] = [5, np.nan, 17, 4000, np.nan, 522, 9000, 32, np.nan, 7000, 3, 8000]
    df.loc[m, "L2"] = np.nan
    r, info = _fit(df)
    assert set(r.loc[m, "tb_reason"]) == {"clockless_jump"}
    assert info["severity"] == "warn"
    assert any(w == "clockless junk: 12 strips at video t 200 to 211 have no readable clock "
               "and inconsistent gauge values; not used" for w in info["warnings"])
    assert not any("clockless jump" in w for w in info["warnings"])


def _off_clock_block(n_block):
    t = np.arange(100, 400)
    ca = (t - 100).astype(float)
    blk = (t >= 200) & (t < 200 + n_block)
    ca[blk] += 100.0
    df = _clock(t, ca)
    segs, info = timebase.fit_segments(df)
    return timebase.apply_segments(df, segs), info, blk


def test_glitch_25_strip_off_clock_block_is_a_glitch():
    r, info, blk = _off_clock_block(25)
    assert info["n_segments"] == 1
    assert any(w.startswith("clock glitch") for w in info["warnings"])
    assert set(r.loc[blk, "tb_reason"]) == {"clock_mismatch"}
    assert set(r.loc[~blk, "tb_reason"]) == {"ok"}


def test_glitch_40_strip_off_clock_block_is_not_a_glitch():
    r, info, blk = _off_clock_block(40)
    assert info["n_segments"] > 1
    assert not any(w.startswith("clock glitch") for w in info["warnings"])
    assert "clock_mismatch" not in set(r.loc[blk, "tb_reason"])


# ---------------------------------------------------------------- g. pins: vehicles, accuracy

@pytest.mark.parametrize("family,track,peak,flagged", [
    ("falcon", "stage1", 13000.0, True), ("falcon", "stage1", 11500.0, False),
    ("starship", "booster", 10500.0, True), ("starship", "booster", 9500.0, False)])
def test_first_stage_max_speed_check(family, track, peak, flagged):
    d = pd.DataFrame({"mt": np.arange(5), "speed_kmh": np.linspace(1000.0, peak, 5)})
    w = vehicles.family_warnings(family, tracks={track: d})
    assert bool(w) == flagged
    if flagged:
        assert "above the" in w[0] and track in w[0]


def test_fill_tolerance_is_one_percent_or_one_step():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from validation.accuracy import fill_ok
    assert fill_ok(1000, 1030, 1) is False
    assert fill_ok(1000, 1005, 1) is True


# ---------------------------------------------------------------- h. N4

def test_bundle_missing_run_directory_returns_2(tmp_path, capsys):
    rc = cli.main(["bundle", str(tmp_path / "no_such_run"), "-o", str(tmp_path / "dest")])
    err = capsys.readouterr().err
    assert rc == 2
    assert "run directory not found" in err and "Traceback" not in err
    assert not (tmp_path / "dest").exists()


def test_view_missing_run_directory_returns_2(tmp_path, capsys):
    rc = cli.main(["view", str(tmp_path / "no_such_run"), "--no-open"])
    err = capsys.readouterr().err
    assert rc == 2
    assert "run directory not found" in err and "Traceback" not in err


# ---------------------------------------------------------------- i. Max Q

def test_max_q_value_is_window_maximum(base_run):
    rc, out = base_run
    assert rc == 0
    e = _events(_doc(out))["max_q"]
    assert e["value_is"] == "window maximum"
    a, b = e["window"]
    assert a <= e["t"] <= b
    tel = _tel(out)
    q = tel.loc[(tel["vehicle"] == "stage1") & (tel["t"] >= a) & (tel["t"] <= b), "q_kpa"]
    assert e["value"] == pytest.approx(float(q.max()), rel=1e-6)
```

=== REPLACE TEST: test_falcon_left_only_pair_continuing_stage2_speed_goes_to_stage2 ===
```python
def test_falcon_left_only_pair_below_12000_after_separation_stays_stage1():
    tr = _falcon([_row(150, L1="10000", L2="101"), _row(151, L1="10100", L2="102")])
    assert _at(tr["stage1"], 150)["speed_kmh"] == 10000.0
    r = _at(tr["stage1"], 151)
    assert (r["source_slot"], r["speed_kmh"], r["alt_km"]) == ("L", 10100.0, 102.0)
    assert tr["stage2"]["mt"].max() == 149
```

Notes
1. Nothing here was run: I had no repository, glyph data or interpreter. Run `pytest tests/test_round2.py` before merging.
2. Test c deviates from the spec. T+441..524 holds at most 84 strips at 1 fps, so "at least 100" cannot pass. I assert at least 60 (`SS14_MIN_CLOCKLESS_OK`); correct the range or the count if you meant something else.
3. The BRACKET_S pin also deviates. With 300 s, the middle 200 strips of a 400-strip clockless run are still bracketed, so I assert that some are unbracketed, not all. With 3000 that test fails.
4. CHANGE 1 coherence rule: a strip joins the chain only if it has a numeric L1 or R1 and its link to the previous strip is "ok". Both "jump" and "none" break the chain, so more than 10 strips in a row must qualify.
5. The NROL result depends on the real data. A 1 s junk step below about 635 km/h passes the bound, so exit 0 relies on empty slots breaking the chain. If `test_nrol_...` still exits 3, send me the 11 rows.
6. Gate test risk: the 11 g case asserts status "read" at the step, and I could not see `_clean_channel`. If the leave-one-out filter drops that point, keep only the `gate == 0` assertion.
7. In the 13 g case the dropped point is probably refilled as "filled", so I assert `gate >= 1` and status not "read" instead of "dropped".
8. The N2 test accepts either `meta.timebase.n_segments` or a `segments` list, because I could not see pipeline.py. It also assumes the pipeline passes time base warnings through without a prefix.
9. Small additions you did not ask for: `info["clockless_jump_runs"]` in timebase.py, a `load_callouts()` helper in timeline_check.py, and the bundle test also checks that no destination directory is created.
10. Expected runtime is 7 pipeline runs, about 28 s at 4 s each (ss14 may take longer).