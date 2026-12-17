"""Engine behaviour inferred from overlay-derived proper_g. Never fact.

Every item is tagged certainty "inferred" and carries a basis string, an error
range, a status and a source. A sample is usable only if speed_status is
"read", proper_g is finite and g_status (when given) is "read" or null. Any
unusable sample or time gap inside an item's window gives "not assessed".
"""
import math

import numpy as np

SECTION_NAME = "engine_inferred"
BUCKET_T0 = 30.0
BUCKET_T1 = 100.0
SMOOTH_S = 5.0
BUCKET_PRIOR_S = 15.0
BUCKET_DROP_G = 0.15
BUCKET_RECOVER_G = 0.1
BUCKET_RECOVER_S = 25.0
MIN_RANGE_G = 0.05
RANGE_SIGMA = 2.0
HOT_G = 0.3
HOT_WINDOW_S = 20.0
HOT_RANGE_S = 1.0
THRUST_G = 0.5
EO_DROP_FRAC = 0.08
EO_STEP_S = 3.0
EO_PERSIST_S = 10.0
EO_GUARD_S = 5.0
MAX_GAP_S = 2.0
MIN_SAMPLES = 5
ROUND_DIGITS = 3
CERTAINTY = "inferred"
SUMMARY = "inferred from overlay speed; not engine telemetry"
GAP_REASON = "not assessed: data gap or excluded samples in window"
# round 28 (critic 5 L3): a vehicle whose overlay G was never read (g_status "absent" on every
# sample: every Starship run and old23) cannot be assessed at all; say that, not "data gap"
NO_G_REASON = "not assessed: no overlay G on this vehicle (g_status is never read)"
SOURCE = "telemetry.json vehicles[%s].proper_g (speed_status read only)"
BUCKET_VEHICLES = ("stage1", "booster")
GUARD_KEYS = ("meco", "seco", "stage_sep")
UPPER_VEHICLES = ("stage2", "ship")
STACK_TAIL_S = 3.0   # the Falcon stage 2 track keeps copied stack rows up to MECO + 3 s (pipeline)
STACK_REASON = ("not assessed: the only usable samples are combined-stack readings from before "
                "separation (T+%g s), whose proper_g is the first stage's thrust, not this vehicle's")
STACK_UNKNOWN = ("not assessed: no separation or MECO time, so this vehicle's own samples cannot be "
                 "told from the combined-stack readings")
EO_LABEL = "possible engine-out or throttle change"
BUCKET_BASIS = ("5 s median of proper_g, T+30 to T+100: dip below the max of the prior 15 s "
                "that recovers within 25 s. Mass loss makes proper_g rise, so a dip is "
                "consistent with throttling down. Range is +- max(0.05, 2 * residual std).")
HOT_BASIS = ("first upward crossing of HOT_G by ship proper_g within HOT_WINDOW_S of the "
             "booster MECO event time; range +- 1 s")
EO_BASIS = ("5 s median of proper_g under thrust: step drop within 3 s that persists 10 s "
            "with thrust still on, away from meco/seco/stage_sep events and the throttle "
            "bucket. Range is +- max(0.05, 2 * residual std).")


def _fin(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _r(x):
    return round(float(x), ROUND_DIGITS)


def _vehicles(doc):
    v = doc.get("vehicles")
    return v if isinstance(v, dict) else {}


def _dicts(doc, key):
    v = doc.get(key)
    return [e for e in v if isinstance(e, dict)] if isinstance(v, list) else []


def _track(doc, name):
    """Return (t, g, usable) arrays, or None when the track is malformed."""
    d = _vehicles(doc).get(name)
    if not isinstance(d, dict):
        return None
    t, g, ss, gs = d.get("t"), d.get("proper_g"), d.get("speed_status"), d.get("g_status")
    if not all(isinstance(a, list) for a in (t, g, ss)) or not t or not len(t) == len(g) == len(ss):
        return None
    if gs is not None and (not isinstance(gs, list) or len(gs) != len(t)):
        return None
    if not all(_fin(x) for x in t) or any(b <= a for a, b in zip(t, t[1:])):
        return None
    ok = [ss[i] == "read" and _fin(g[i]) and (gs is None or gs[i] in ("read", None))
          for i in range(len(t))]
    gg = [float(x) if _fin(x) else float("nan") for x in g]
    return np.array(t, dtype=float), np.array(gg, dtype=float), np.array(ok, dtype=bool)


def _no_g(doc, name):
    """True when the vehicle has a g_status column and no sample of it is read (or null)."""
    d = _vehicles(doc).get(name)
    gs = d.get("g_status") if isinstance(d, dict) else None
    return isinstance(gs, list) and bool(gs) and not any(x in ("read", None) for x in gs)


def _window(tr, a, b):
    """Samples with a <= t <= b, or None if any is unusable or coverage has a gap."""
    if tr is None:
        return None
    t, g, ok = tr
    m = (t >= a) & (t <= b)
    if int(m.sum()) < MIN_SAMPLES or not ok[m].all():
        return None
    tw = t[m]
    if tw[0] - a > MAX_GAP_S or b - tw[-1] > MAX_GAP_S or np.diff(tw).max() > MAX_GAP_S:
        return None
    return tw, g[m]


def _smooth(t, g):
    lo = np.searchsorted(t, t - SMOOTH_S / 2, "left")
    hi = np.searchsorted(t, t + SMOOTH_S / 2, "right")
    return np.array([np.median(g[a:b]) for a, b in zip(lo, hi)])


def _range(g, s):
    return max(MIN_RANGE_G, RANGE_SIGMA * float(np.std(g - s)))


def _base(vehicle, label, basis, **fields):
    out = {"certainty": CERTAINTY, "label": label, "basis": basis, "vehicle": vehicle,
           "status": GAP_REASON, "source": SOURCE % vehicle}
    out.update(fields)
    return out


def _bucket(doc):
    vs = [v for v in BUCKET_VEHICLES if v in _vehicles(doc)]
    out = _base(vs[0] if vs else None, "throttle bucket", BUCKET_BASIS, detected=None,
                t_start=None, t_min=None, t_end=None, depth_g=None, range_g=None, range_t_s=None)
    if not vs:
        out["status"] = "not assessed: no stage1 or booster vehicle"
        return out
    if _no_g(doc, vs[0]):
        out["status"] = NO_G_REASON
        return out
    w = _window(_track(doc, vs[0]), BUCKET_T0, BUCKET_T1)
    if w is None:
        return out
    t, g = w
    s = _smooth(t, g)
    out.update(status="assessed", detected=False)
    for i in range(1, len(t)):
        js = np.flatnonzero((t >= t[i] - BUCKET_PRIOR_S) & (t < t[i]))
        j = js[np.argmax(s[js])]
        if s[j] - s[i] >= BUCKET_DROP_G:
            break
    else:
        return out
    ms = np.flatnonzero((t >= t[i]) & (t <= t[i] + BUCKET_RECOVER_S))
    m = ms[np.argmin(s[ms])]
    rec = np.flatnonzero((t > t[m]) & (t <= t[m] + BUCKET_RECOVER_S) & (s >= s[m] + BUCKET_RECOVER_G))
    if rec.size == 0:
        out.update(status="withheld: drop seen but recovery not confirmed inside window", detected=None)
        return out
    out.update(detected=True, t_start=_r(t[j]), t_min=_r(t[m]), t_end=_r(t[rec[0]]),
               depth_g=_r(s[j] - s[m]), range_g=_r(_range(g, s)), range_t_s=_r(SMOOTH_S / 2))
    return out


def _hot(doc):
    veh = _vehicles(doc)
    out = _base("ship", "hot staging ignition", HOT_BASIS, ship_ignition_t=None,
                booster_meco_t=None, difference_s=None, range_s=None)
    out["source"] += "; telemetry.json events meco|booster"
    if "ship" not in veh or "booster" not in veh:
        out["status"] = "not assessed: not a starship run (needs booster and ship vehicles)"
        return out

    def is_meco(e):
        return e.get("key") == "meco" and e.get("vehicle") == "booster"

    ev = [e for e in _dicts(doc, "events") if is_meco(e)]
    # round 19 (R18 N9): a bound is reported as a bound, before the withheld-or-missing case
    if len(ev) == 1 and ev[0].get("bound") is not None:
        out["status"] = ("not assessed: booster MECO is a %s bound (%s), not an exact time"
                         % (ev[0].get("bound"), "T+%g" % ev[0]["t"] if _fin(ev[0].get("t")) else "no time"))
        return out
    if any(is_meco(w) for w in _dicts(doc, "events_withheld")) or len(ev) != 1 or not _fin(ev[0].get("t")):
        out["status"] = "not assessed: booster MECO withheld or missing"
        return out
    meco = float(ev[0]["t"])
    w = _window(_track(doc, "ship"), meco - HOT_WINDOW_S, meco + HOT_WINDOW_S)
    if w is None:
        return out
    t, g = w
    up = np.flatnonzero((g[1:] > HOT_G) & (g[:-1] <= HOT_G))
    if up.size == 0:
        out["status"] = "withheld: no upward crossing of HOT_G by ship proper_g near booster MECO"
        return out
    ts = float(t[up[0] + 1])
    out.update(status="assessed", ship_ignition_t=_r(ts), booster_meco_t=_r(meco),
               difference_s=_r(ts - meco), range_s=_r(HOT_RANGE_S))
    return out


def _spans(tr):
    """Index runs of usable samples without gaps, long enough to hold one candidate."""
    t, _, ok = tr
    idx = np.flatnonzero(ok)
    if idx.size == 0:
        return []
    cut = np.flatnonzero((np.diff(idx) > 1) | (np.diff(t[idx]) > MAX_GAP_S)) + 1
    return [p for p in np.split(idx, cut) if t[p[-1]] - t[p[0]] >= EO_STEP_S + EO_PERSIST_S]


def _is_guard(key):
    return any(k in str(key) for k in GUARD_KEYS)


def _stack_end(doc):
    """Round 24 (R23 L4): end of the combined-stack phase of an upper vehicle's track: the stage
    separation time (an event, a bound or a withheld entry with a time), else MECO + 3 s, else
    None. Before it the upper track holds the stack's readings, so its proper_g is the first
    stage's engines, not its own."""
    ev = _dicts(doc, "events") + _dicts(doc, "events_withheld")
    sep = [float(e["t"]) for e in ev if e.get("key") == "stage_sep" and _fin(e.get("t"))]
    if sep:
        return max(sep)
    meco = [float(e["t"]) for e in ev if e.get("key") == "meco" and _fin(e.get("t"))]
    return max(meco) + STACK_TAIL_S if meco else None


def _engine_out(doc, bucket):
    guards = [float(e["t"]) for e in _dicts(doc, "events") if _fin(e.get("t")) and _is_guard(e.get("key"))]
    # round 20 (R19-10): a lower bound keeps its time among the events and is used as a guard;
    # only entries withheld with no time cannot be guarded
    lost = sorted({str(w.get("key")) for w in _dicts(doc, "events_withheld")
                   if _is_guard(w.get("key")) and not _fin(w.get("t"))})
    warn = ["withheld event with no time, cannot be guarded: " + k for k in lost]
    items = []
    stack_end = _stack_end(doc)
    for v in sorted(_vehicles(doc)):
        item = _base(v, EO_LABEL, EO_BASIS, assessed_spans=[], candidates=[], warnings=warn)
        items.append(item)
        if _no_g(doc, v):
            item["status"] = NO_G_REASON
            continue
        tr = _track(doc, v)
        if tr is not None and v in UPPER_VEHICLES:
            had = bool(_spans(tr))
            if stack_end is None:
                tr = (tr[0], tr[1], np.zeros_like(tr[2]))
                if had:
                    item["status"] = STACK_UNKNOWN
            else:
                tr = (tr[0], tr[1], tr[2] & (tr[0] > stack_end))
                if had and not _spans(tr):
                    item["status"] = STACK_REASON % stack_end
        spans = _spans(tr) if tr is not None else []
        if not spans:
            continue
        item["status"] = "assessed"
        for p in spans:
            t, g = tr[0][p], tr[1][p]
            s = _smooth(t, g)
            rng = _range(g, s)
            item["assessed_spans"].append([_r(t[0]), _r(t[-1])])
            lo = np.searchsorted(t, t + EO_STEP_S, "left")
            hi = np.searchsorted(t, t + EO_STEP_S + EO_PERSIST_S, "right")
            i = 0
            while i < len(t) and t[i] + EO_STEP_S + EO_PERSIST_S <= t[-1]:
                post = s[lo[i]:hi[i]]
                if not (s[i] > THRUST_G and post.size and post.max() <= s[i] * (1 - EO_DROP_FRAC)
                        and post.min() > THRUST_G):
                    i += 1
                    continue
                a, b = float(t[i]), float(t[i]) + EO_STEP_S
                near = any(a - EO_GUARD_S <= x <= b + EO_GUARD_S for x in guards)
                if bucket.get("detected") is True and bucket.get("vehicle") == v:
                    near = near or (a <= bucket["t_end"] + EO_GUARD_S and b >= bucket["t_start"] - EO_GUARD_S)
                if not near:
                    item["candidates"].append({
                        "certainty": CERTAINTY, "label": EO_LABEL, "basis": EO_BASIS, "vehicle": v,
                        "status": "assessed", "source": SOURCE % v, "t_window": [_r(a), _r(b)],
                        "level_g": _r(s[i]), "drop_frac": _r(1 - float(np.median(post)) / s[i]),
                        "range_g": _r(rng), "range_frac": _r(rng / s[i])})
                i = int(hi[i])
    if not items:
        items.append(_base(None, EO_LABEL, EO_BASIS, assessed_spans=[], candidates=[], warnings=warn,
                           status="not assessed: no vehicles in telemetry.json"))
    return items


def section(doc, ctx):
    doc = doc if isinstance(doc, dict) else {}
    bucket = _bucket(doc)
    return {
        "summary": SUMMARY, "certainty": CERTAINTY, "status": "assessed",
        "source": "telemetry.json vehicles proper_g, events, events_withheld",
        "throttle_bucket": bucket, "hot_staging": _hot(doc),
        "engine_out_candidates": _engine_out(doc, bucket),
    }
