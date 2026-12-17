"""Build runs/<name>/insights.json from telemetry.json (read only).

build() is a registry: SECTIONS is a list of (name, function(doc, ctx)) and
each function returns the JSON value stored under that name. Later features
append sections. The "events" section is a list, one entry per event or
withheld event.
"""
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from . import density
from . import engine
from . import orbit
from . import overlay_checks
from . import plan
from . import trends

SCHEMA = "flightreplay-insights/1"
ROUND_DIGITS = 3
MIN_BASELINE = 2          # fewer remaining baseline flights than this: "no baseline"
THIN_BASELINE = 2         # exactly this many: "thin baseline (n=2)"
THRESHOLDS_REL = "data/anomaly_thresholds.json"
TAG_EXACT = "exact"
TAG_BOUND = "lower bound"
TAG_WITHHELD = "withheld"
STATUS_COMPARED = "compared"
STATUS_NONE = "no baseline"
STATUS_THIN = "thin baseline (n=2)"


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _clean(obj):
    """Round floats, drop non-finite numbers to None, keep everything else."""
    if isinstance(obj, bool) or obj is None:
        return obj
    if isinstance(obj, (float, np.floating)):
        f = float(obj)
        # round 23: + 0.0 turns -0.0 into 0.0 (its sign depends on the processor's SIMD path)
        return round(f, ROUND_DIGITS) + 0.0 if math.isfinite(f) else None
    if isinstance(obj, (int, np.integer)):
        return int(obj)
    if isinstance(obj, dict):
        return {str(k): _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    return obj


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _context(doc, run_dir, root):
    run_dir = Path(run_dir)
    root = Path(root) if root is not None else Path(__file__).resolve().parents[2]
    meta = doc.get("meta") if isinstance(doc.get("meta"), dict) else {}
    name = str(meta.get("name") or run_dir.name)
    own = sorted({name, run_dir.name})
    families = {}
    note = ""
    path = root / THRESHOLDS_REL
    try:
        thr = _load_json(path)
        families = thr.get("families") if isinstance(thr.get("families"), dict) else {}
        if not families:
            note = THRESHOLDS_REL + " has no families"
    except (OSError, ValueError) as exc:
        note = THRESHOLDS_REL + " unreadable (" + type(exc).__name__ + ")"
    family = meta.get("family") if isinstance(meta.get("family"), str) else None
    family_source = "meta.family"
    if family is None:
        family_source = "none"
        hits = []
        for fam in sorted(families):
            stats = (families[fam] or {}).get("event_stats") or {}
            if any(n in own for s in stats.values() if isinstance(s, dict) for n in (s.get("names") or [])):
                hits.append(fam)
        if len(hits) == 1:
            family = hits[0]
            family_source = "baseline names in " + THRESHOLDS_REL
    stats = {}
    if family is None:
        note = note or "family unknown, no baseline looked up"
    elif family not in families:
        note = note or ("family " + family + " not in " + THRESHOLDS_REL)
    else:
        es = (families[family] or {}).get("event_stats")
        stats = es if isinstance(es, dict) else {}
    return {
        "run_dir": run_dir, "root": root, "name": name, "own_names": own,
        "family": family, "family_source": family_source,
        "event_stats": stats, "baseline_note": note,
    }


def _peer_doc(ctx, name):
    """The current telemetry.json of a baseline flight (runs/<name>/), cached; None if there is none."""
    cache = ctx.setdefault("peer_docs", {})
    if name not in cache:
        p = Path(ctx["root"]) / "runs" / name / "telemetry.json"
        try:
            cache[name] = _load_json(p) if p.is_file() else None
        except (OSError, ValueError):
            cache[name] = None
    return cache[name]


def _peer_now(doc, key, vehicle):
    """Round 25 (critic 2 M3): (time, why) of a baseline flight's event in its current outputs. time
    is set only for an exact event (a numeric time, no bound); otherwise why says what it is now."""
    for e in doc.get("events") or []:
        if isinstance(e, dict) and e.get("key") == key and e.get("vehicle") == vehicle and _num(e.get("t")):
            if e.get("bound") is None:
                return float(e["t"]), None
            return None, "now a lower bound (T+%g s)" % float(e["t"])
    for w in doc.get("events_withheld") or []:
        if isinstance(w, dict) and w.get("key") == key and w.get("vehicle") == vehicle:
            return None, "now withheld"
    return None, "not in its current outputs"


def _past(ctx, key, vehicle, t, tag):
    source = "%s families.%s.event_stats[%s|%s]" % (THRESHOLDS_REL, ctx["family"], key, vehicle)
    out = {
        "median_t": None, "n": 0, "names": [], "times": [], "threshold": None,
        "offset_s": None, "status": STATUS_NONE, "note": "", "source": source,
        "dropped": [], "unchecked": [],
    }
    st = ctx["event_stats"].get("%s|%s" % (key, vehicle))
    if not isinstance(st, dict):
        out["note"] = ctx["baseline_note"] or "no baseline-flight statistics for this event"
        return out
    names = st.get("names") if isinstance(st.get("names"), list) else []
    times = st.get("times") if isinstance(st.get("times"), list) else []
    if len(names) != len(times):
        out["note"] = "baseline names and times differ in length, baseline not used"
        return out
    frozen = [(str(n), float(x)) for n, x in zip(names, times) if n not in ctx["own_names"] and _num(x)]
    # Round 25 (critic 2 M3): the baseline flights are the ones the frozen file names, but each one's
    # time comes from its current outputs: a peer whose event is now withheld or a lower bound is
    # dropped (and listed), one whose exact time moved uses the current time. A peer with no run in
    # runs/ keeps the frozen time and is listed as unchecked.
    pairs = []
    for n, x in frozen:
        pdoc = _peer_doc(ctx, n)
        if pdoc is None:
            pairs.append((n, x))
            out["unchecked"].append(n)
            continue
        now, why = _peer_now(pdoc, key, vehicle)
        if now is None:
            out["dropped"].append({"name": n, "frozen_t": x, "why": why})
        else:
            pairs.append((n, now))
    out["n"] = len(pairs)
    out["names"] = [p[0] for p in pairs]
    out["times"] = [p[1] for p in pairs]
    if _num(st.get("threshold")):
        out["threshold"] = float(st["threshold"])
    head = []
    if out["dropped"]:
        head.append("%d baseline flight(s) dropped: %s" % (
            len(out["dropped"]), ", ".join("%s %s" % (d["name"], d["why"]) for d in out["dropped"])))
    if out["unchecked"]:
        head.append("no current run for %s, frozen time used" % ", ".join(out["unchecked"]))
    if len(pairs) < MIN_BASELINE:
        out["note"] = "; ".join(head + ["fewer than %d other flights have this event as an exact time, "
                                        "no comparison made" % MIN_BASELINE])
        return out
    med = float(np.median(np.asarray(out["times"], dtype=float)))
    out["median_t"] = med
    out["status"] = STATUS_THIN if len(pairs) == THIN_BASELINE else STATUS_COMPARED
    notes = head + ["median over the other baseline flights' current exact times (this run excluded)",
                    "threshold copied unchanged from " + THRESHOLDS_REL]
    if _num(t):
        out["offset_s"] = float(t) - med
        if tag == TAG_BOUND:
            notes.append("event is a lower bound, offset is indicative only")
    else:
        notes.append("event time withheld, no offset")
    if len(pairs) == THIN_BASELINE:
        notes.append("only 2 baseline flights, treat as weak evidence")
    out["note"] = "; ".join(notes)
    return out


def _events(doc, ctx):
    events = doc.get("events") if isinstance(doc.get("events"), list) else []
    withheld = doc.get("events_withheld") if isinstance(doc.get("events_withheld"), list) else []
    reasons = {}
    for w in withheld:
        if isinstance(w, dict):
            reasons.setdefault((w.get("key"), w.get("vehicle")), w.get("reason"))
    out = []
    seen = set()
    for e in events:
        if not isinstance(e, dict):
            continue
        key, veh = e.get("key"), e.get("vehicle")
        seen.add((key, veh))
        bound = e.get("bound")
        t = float(e["t"]) if _num(e.get("t")) else None
        value = e.get("value") if _num(e.get("value")) else None
        reason = None
        if t is None:
            tag, value, reason = TAG_WITHHELD, None, "event time missing in telemetry.json"
        elif bound is None:
            tag = TAG_EXACT
        elif bound == "lower":
            tag = TAG_BOUND
            reason = reasons.get((key, veh)) or "reported as a lower bound in telemetry.json"
        else:
            tag, t, value = TAG_WITHHELD, None, None
            reason = "unrecognised bound type %r" % (bound,)
        out.append({
            "key": key, "vehicle": veh, "label": e.get("label") or key, "t": t, "value": value,
            "tag": tag, "reason": reason, "past": _past(ctx, key, veh, t, tag),
            "basis": e.get("basis") if isinstance(e.get("basis"), str) else None,  # round 20 (R19-5)
            "source": "telemetry.json events",
        })
    for w in withheld:
        if not isinstance(w, dict):
            continue
        key, veh = w.get("key"), w.get("vehicle")
        if (key, veh) in seen:
            continue
        seen.add((key, veh))
        out.append({
            "key": key, "vehicle": veh, "label": w.get("label") or key, "t": None, "value": None,
            "tag": TAG_WITHHELD, "reason": w.get("reason") or "no reason recorded",
            "past": _past(ctx, key, veh, None, TAG_WITHHELD),
            "source": "telemetry.json events_withheld",
        })
    return out


SECTIONS = [
    ("events", _events),
    (overlay_checks.SECTION_NAME, overlay_checks.section),
    (plan.SECTION_NAME, plan.section),
    (orbit.SECTION_NAME, orbit.section),
    (density.SECTION_NAME, density.section),
    (trends.SECTION_NAME, trends.section),
    (engine.SECTION_NAME, engine.section),
]


def telemetry_sha256(path):
    """Round 19 (R18 N2): the hash that ties an insights file to the telemetry it was built from."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build(run_dir, root=None):
    run_dir = Path(run_dir)
    doc = _load_json(run_dir / "telemetry.json")
    if not isinstance(doc, dict):
        raise ValueError("telemetry.json is not an object: " + str(run_dir))
    ctx = _context(doc, run_dir, root)
    out = {
        "schema": SCHEMA, "name": ctx["name"],
        "family": ctx["family"], "family_source": ctx["family_source"],
        # round 19 (R18 N2): bundle and the viewer drop insights whose hash differs
        "telemetry_sha256": telemetry_sha256(run_dir / "telemetry.json"),
    }
    for name, fn in SECTIONS:
        out[name] = fn(doc, ctx)
    return _clean(out)


def write(run_dir, root=None):
    run_dir = Path(run_dir)
    text = json.dumps(build(run_dir, root=root), sort_keys=True, indent=1,
                      ensure_ascii=True, allow_nan=False) + "\n"
    path = run_dir / "insights.json"
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write(text)
    return path
