"""Decide whether each reported flight event is supported by read data.

Every reported event must be supported by READ samples (status exactly
"read") of the signal and stage it comes from, on both sides, within a
fixed window. Unsupported transitions are withheld. Unsupported extremes
are reported only as an "at least" lower bound computed from read samples.
"""

import numpy as np
import pandas as pd

EVENT_MARGIN_S = 10     # extremes: own read samples this far on both sides
EVENT_EDGE_S = 2        # transitions: own support this far on both sides
EVENT_GAP_S = 2         # longest allowed step between consecutive support samples in a window
RATE_KMH_PER_S = 212.0  # 6 g: fastest physical speed change, bounds what a hole can hide
MECO_HI, MECO_LO, RECOVER_G = 1.2, 0.6, 0.6
TRANSITION_KEYS = ("meco", "seco", "stage_sep", "ses1", "boostback_start", "boostback_end")
EXTREME_KEYS = {"peak_speed": "speed_kmh", "apogee": "alt_km"}

_STATUS_COL = {"speed_kmh": "speed_status", "alt_km": "alt_status"}
_EMPTY = np.array([], dtype=float)


def _n(x):
    """Format a number of seconds compactly."""
    x = float(x)
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return str(round(x, 1))


def _read_mask(d, col, exclude_stack=False):
    """Return (mt, values, mask) for read rows of col, or None if no data."""
    sc = _STATUS_COL.get(col)
    if d is None or sc is None:
        return None
    try:
        if "mt" not in d.columns or col not in d.columns or sc not in d.columns:
            return None
        mt = pd.to_numeric(d["mt"], errors="coerce").to_numpy(dtype=float)
        v = pd.to_numeric(d[col], errors="coerce").to_numpy(dtype=float)
        st = d[sc].astype(str).to_numpy()
        ok = np.isfinite(mt) & np.isfinite(v) & (st == "read")
        if exclude_stack and "source_slot" in d.columns:
            ok &= ~(d["source_slot"].astype(str).to_numpy() == "stack")
    except Exception:
        return None
    return mt, v, ok


def read_series(d, col, exclude_stack=False):
    """Sorted unique read times of col and the matching values."""
    r = _read_mask(d, col, exclude_stack)
    if r is None:
        return _EMPTY.copy(), _EMPTY.copy()
    mt, v, ok = r
    t = mt[ok]
    vals = v[ok]
    if t.size == 0:
        return _EMPTY.copy(), _EMPTY.copy()
    order = np.argsort(t, kind="stable")
    t = t[order]
    vals = vals[order]
    ut, idx = np.unique(t, return_index=True)
    return ut.astype(float), vals[idx].astype(float)


def read_times(d, col, exclude_stack=False):
    """Sorted unique mission seconds at which col is a read sample."""
    return read_series(d, col, exclude_stack=exclude_stack)[0]


def window_reason(times, t, before, after):
    """None if times support an event at t; otherwise a short reason."""
    times = np.asarray(times if times is not None else [], dtype=float)
    if times.size == 0:
        return "no read data"
    lo = t - before
    hi = t + after
    if times[0] > lo:
        n = t - times[0]
        if n >= 0:
            return "data starts %s s before the event" % _n(n)
        return "data starts %s s after the event" % _n(-n)
    if times[-1] < hi:
        n = times[-1] - t
        if n >= 0:
            return "data ends %s s after the event" % _n(n)
        return "data ends %s s before the event" % _n(-n)
    i0 = int(np.searchsorted(times, lo, side="right")) - 1
    i1 = int(np.searchsorted(times, hi, side="left"))
    seg = times[i0:i1 + 1]
    steps = np.diff(seg)
    bad = np.nonzero(steps > EVENT_GAP_S)[0]
    if bad.size:
        k = int(bad[0])
        return "gap of %s s without read data (T+%s..%s) within %s s of the event" % (
            _n(steps[k]), _n(seg[k]), _n(seg[k + 1]), _n(max(before, after)))
    return None


def holes(times):
    """Consecutive sample pairs (a, b) with b - a > EVENT_GAP_S."""
    times = np.asarray(times if times is not None else [], dtype=float)
    out = []
    for i in range(times.size - 1):
        a, b = float(times[i]), float(times[i + 1])
        if b - a > EVENT_GAP_S:
            out.append((a, b))
    return out


def _g_near(times, g, edge):
    """proper_g at the read sample nearest to edge within 3 s, else NaN."""
    if times.size == 0:
        return float("nan")
    dist = np.abs(times - edge)
    k = int(np.argmin(dist))
    if dist[k] > 3:
        return float("nan")
    return float(g[k])


def state_change_in_hole(d, t_from, t_to, kind, support=None):
    """First hole in read speed data between t_from and t_to hiding a thrust change.
    With support (director edit), a hole is a gap in the support times (read samples plus
    slot presence) rather than in the read samples alone."""
    r = _read_mask(d, "speed_kmh")
    if r is None:
        return None
    mt, _v, ok = r
    try:
        if "proper_g" in d.columns:
            g_all = pd.to_numeric(d["proper_g"], errors="coerce").to_numpy(dtype=float)
        else:
            g_all = np.full(mt.shape, np.nan)
    except Exception:
        g_all = np.full(mt.shape, np.nan)
    t = mt[ok]
    g = g_all[ok]
    if t.size == 0:
        return None
    order = np.argsort(t, kind="stable")
    t = t[order]
    g = g[order]
    ut, idx = np.unique(t, return_index=True)
    ug = g[idx]
    for a, b in holes(ut if support is None else np.unique(np.concatenate([ut, np.asarray(support, float)]))):
        if a < t_from or b > t_to:
            continue
        ga = _g_near(ut, ug, a)
        gb = _g_near(ut, ug, b)
        if kind == "cutoff":
            if np.isfinite(ga) and ga > MECO_HI and (not np.isfinite(gb) or gb < MECO_LO):
                return (a, b)
        elif kind == "ignition":
            if (not np.isfinite(ga) or ga < RECOVER_G) and np.isfinite(gb) and gb > RECOVER_G:
                return (a, b)
    return None


def _to_float(x):
    try:
        return float(x)
    except Exception:
        return float("nan")


def event_support(events, tracks, slot_times=None):
    """Split events into (kept, withheld) according to read data support."""
    events = list(events or [])
    tracks = tracks or {}
    slot_times = slot_times or {}

    meco_ts = [_to_float(e.get("t")) for e in events if e.get("key") == "meco"]
    meco_ts = [x for x in meco_ts if np.isfinite(x)]
    meco_t = min(meco_ts) if meco_ts else None

    def transition_reason(ev):
        veh = ev.get("vehicle")
        key = ev.get("key")
        t = _to_float(ev.get("t"))
        d = tracks.get(veh)
        # stack rows are reads of the combined vehicle and so of this stage before separation
        support = read_times(d, "speed_kmh")
        st = slot_times.get(veh)
        if st is not None:
            extra = np.asarray(st, dtype=float).ravel()
            extra = extra[np.isfinite(extra)]
            support = np.unique(np.concatenate([support, extra]))
        if not np.isfinite(t):
            return "event has no time"
        reason = window_reason(support, t, EVENT_EDGE_S, EVENT_EDGE_S)
        if reason is not None:
            return reason
        if key == "meco":
            h = state_change_in_hole(d, 90, t, "cutoff", support)
            if h is not None:
                return ("thrust ends in a gap of %s s (T+%s..%s) before the reported MECO; "
                        "MECO may lie in the gap" % (_n(h[1] - h[0]), _n(h[0]), _n(h[1])))
        if key in ("ses1", "stage_sep") and meco_t is not None:
            h = state_change_in_hole(d, meco_t, t, "ignition", support)
            if h is not None:
                return ("thrust resumes in a gap of %s s (T+%s..%s) after MECO; "
                        "ignition may lie in the gap" % (_n(h[1] - h[0]), _n(h[0]), _n(h[1])))
        return None

    def extreme_check(ev):
        """Return (reason, m, tm); reason None means exact; m None means no data."""
        key = ev.get("key")
        col = EXTREME_KEYS[key]
        veh = ev.get("vehicle")
        d = tracks.get(veh)
        t = _to_float(ev.get("t"))
        times, vals = read_series(d, col)
        if times.size == 0:
            return "no read samples", None, None
        k = int(np.argmax(vals))
        m = float(vals[k])
        tm = float(times[k])
        value = _to_float(ev.get("value"))
        # director edit: a flat maximum (altitude read to 0.1 or 1 km) is reported at the middle
        # of the plateau; any read sample at t holding the maximum supports it
        at_t = vals[times == t] if np.isfinite(t) else _EMPTY
        if not (np.isfinite(value) and abs(value - m) <= 1e-6 and at_t.size
                and abs(float(at_t[0]) - m) <= 1e-6):
            return "reported value is not a read sample", m, tm
        tm = t
        after = EVENT_MARGIN_S
        if key == "peak_speed":
            for e in events:
                if e.get("key") == "seco" and e.get("vehicle") == veh:
                    st = _to_float(e.get("t"))
                    if np.isfinite(st) and st <= t and transition_reason(e) is None:
                        after = 0
                        break
        reason = window_reason(times, t, EVENT_MARGIN_S, after)
        if reason is not None:
            return reason, m, tm
        if col == "speed_kmh":
            rate = RATE_KMH_PER_S
        else:
            sv = read_series(d, "speed_kmh")[1]
            top = float(np.max(sv)) if sv.size else 30000.0
            rate = top / 3600.0
        for i in range(times.size - 1):
            a, b = float(times[i]), float(times[i + 1])
            if b - a <= EVENT_GAP_S:
                continue
            reach = (float(vals[i]) + float(vals[i + 1]) + rate * (b - a)) / 2.0
            if reach > m:
                return ("gap of %s s without read data (T+%s..%s) could hide a larger value"
                        % (_n(b - a), _n(a), _n(b))), m, tm
        return None, m, tm

    kept = []
    withheld = []
    for ev in events:
        key = ev.get("key")
        if key in ("liftoff", "max_q"):
            kept.append(ev)
        elif key in TRANSITION_KEYS:
            reason = transition_reason(ev)
            if reason is None:
                kept.append(ev)
            else:
                withheld.append({"key": key, "label": ev.get("label"), "t": ev.get("t"),
                                 "vehicle": ev.get("vehicle"), "reason": reason})
        elif key in EXTREME_KEYS:
            reason, m, tm = extreme_check(ev)
            if reason is None:
                kept.append(ev)
                continue
            rec = {"key": key, "label": ev.get("label"), "t": ev.get("t"),
                   "vehicle": ev.get("vehicle"), "reason": reason}
            if m is not None:
                bound = dict(ev)
                bound["value"] = round(m, 2)
                bound["t"] = int(tm)
                bound["bound"] = "lower"
                bound["label"] = str(ev.get("label") or "") + ", at least"
                bound["bound_reason"] = reason
                bound["method"] = (str(ev.get("method") or "")
                                   + "; LOWER BOUND: largest READ value in the data; the true "
                                     "maximum and its time may lie in missing or modelled data ("
                                   + reason + ")")
                kept.append(bound)
                rec["bound"] = "lower"
            withheld.append(rec)
        else:
            kept.append(ev)
    return kept, withheld
