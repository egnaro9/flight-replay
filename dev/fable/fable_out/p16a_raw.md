=== EDIT: flightreplay/physics.py ===
<<<<<<< OLD
def _event(key, label, t, value, vehicle, method, nd=2):
=======
EVENT_MARGIN_S = 10   # usable data must reach this far before and after a reported event
EVENT_GAP_S = 2       # longest allowed step between consecutive usable samples in that span
EXTREME_EDGE_FRAC = 0.05   # a gap whose edge value is within 5 percent of a reported maximum may hide the true maximum


def _coverage_reason(times, t):
    """Return None if times cover t with margin and no gaps, else a reason string."""
    times = np.asarray(times, dtype=float)
    if times.size == 0:
        return "no usable data"
    lo = t - EVENT_MARGIN_S
    hi = t + EVENT_MARGIN_S
    first = times[0]
    last = times[-1]
    if last < hi:
        if last < t:
            return "data ends %d s before the event" % int(round(t - last))
        return "data ends %d s after the event" % int(round(last - t))
    if first > lo:
        if first > t:
            return "data starts %d s after the event" % int(round(first - t))
        return "data starts %d s before the event" % int(round(t - first))
    i0 = int(np.searchsorted(times, lo, side="right")) - 1
    i1 = int(np.searchsorted(times, hi, side="left"))
    span = times[i0:i1 + 1]
    steps = np.diff(span)
    bad = np.nonzero(steps > EVENT_GAP_S)[0]
    if bad.size:
        j = int(bad[0])
        a = span[j]
        b = span[j + 1]
        return "gap of %d s without data (T+%d..%d) within %d s of the event" % (
            int(round(b - a)), int(round(a)), int(round(b)), EVENT_MARGIN_S)
    return None


def event_coverage(events, tracks):
    """Split events into (kept, withheld) based on data coverage around each event."""
    stream_parts = []
    for d in tracks.values():
        if d is None or len(d) == 0:
            continue
        mt = _col(d, "mt")
        sp = _col(d, "speed_kmh")
        al = _col(d, "alt_km")
        ok = (np.isfinite(sp) & _status_ok(d, "speed")) | (np.isfinite(al) & _status_ok(d, "alt"))
        ok = ok & np.isfinite(mt)
        stream_parts.append(mt[ok])
    if stream_parts:
        stream = np.unique(np.concatenate(stream_parts))
    else:
        stream = np.array([], dtype=float)

    quantities = {"peak_speed": ("speed_kmh", "speed"), "apogee": ("alt_km", "alt")}
    kept = []
    withheld = []
    for ev in events:
        key = ev.get("key")
        if key in ("liftoff", "max_q"):
            kept.append(ev)
            continue
        t = ev.get("t")
        reason = None
        try:
            t = float(t)
            if not np.isfinite(t):
                reason = "event time unknown"
        except (TypeError, ValueError):
            reason = "event time unknown"
        if reason is None:
            reason = _coverage_reason(stream, t)
        if reason is None and key in quantities:
            col, status = quantities[key]
            d = tracks.get(ev.get("vehicle"))
            if d is None or len(d) == 0:
                reason = "own track: no usable data"
            else:
                mt = _col(d, "mt")
                v = _col(d, col)
                ok = np.isfinite(v) & _status_ok(d, status) & np.isfinite(mt)
                tm = mt[ok]
                vals = v[ok]
                order = np.argsort(tm, kind="stable")
                tm = tm[order]
                vals = vals[order]
                r = _coverage_reason(tm, t)
                if r is not None:
                    reason = "own track: " + r
                else:
                    try:
                        value = float(ev.get("value"))
                    except (TypeError, ValueError):
                        value = float("nan")
                    if np.isfinite(value):
                        thresh = (1.0 - EXTREME_EDGE_FRAC) * value
                        steps = np.diff(tm)
                        for j in np.nonzero(steps > EVENT_GAP_S)[0]:
                            j = int(j)
                            if vals[j] >= thresh or vals[j + 1] >= thresh:
                                reason = ("gap of %d s (T+%d..%d) next to values within 5 percent "
                                          "of the maximum; the true maximum may lie in the gap") % (
                                    int(round(tm[j + 1] - tm[j])), int(round(tm[j])),
                                    int(round(tm[j + 1])))
                                break
        if reason is None:
            kept.append(ev)
        else:
            withheld.append({
                "key": key,
                "label": ev.get("label"),
                "t": ev.get("t"),
                "vehicle": ev.get("vehicle"),
                "reason": reason,
            })
    return kept, withheld


def _event(key, label, t, value, vehicle, method, nd=2):
>>>>>>> NEW