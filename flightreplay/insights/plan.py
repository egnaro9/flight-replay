"""Plan versus actual: derived events against SpaceX's published timeline.

Section "plan_vs_actual" of insights.json. Reads (never writes):
  telemetry.json events and events_withheld (passed in as doc)
  crosscheck/spacex/<name>.json   planned timeline, "All Times Approximate"

The published timeline is the planned sequence, not a measurement, so an
offset is "actual minus plan" and nothing more. Fail closed: offset_s is
given only for exact events with a parseable planned time. Bounds, withheld
events, duplicates and unparseable inputs get offset null and a reason.

MAP, EVENT_ORDER and the Falcon stage_sep / SES-1 notes are COPIED from
crosscheck/timeline_check.py. They are copied, not imported, because
crosscheck/ is a script directory that is not guaranteed to be an importable
package. tests/test_v1_plan.py checks the copy against the original.
parse_hms is a strict version of timeline_check.hms: same result for valid
"H:M:S" strings, None instead of an exception or a wrong number otherwise.
"""
import json
import math
import re
from pathlib import Path

SECTION_NAME = "plan_vs_actual"
PLAN_DIR_REL = "crosscheck/spacex"
ROUND_DIGITS = 3
NAME_RE = r"^[A-Za-z0-9_-]+$"
HMS_RE = r"^(\d+):(\d{1,2}):(\d{1,2})$"

TAG_EXACT = "exact"
TAG_WINDOW = "window midpoint"
TAG_BOUND = "lower bound"
TAG_WITHHELD = "withheld"

STATUS_ASSESSED = "assessed"
STATUS_NO_PLAN = "not assessed: no published timeline"
STATUS_BOUND = "not assessed: event is a bound"
STATUS_WITHHELD_PREFIX = "not assessed: withheld: "
STATUS_BAD_PLANNED_T = "not assessed: planned time unparseable"
STATUS_NO_FAMILY = "not assessed: family unknown, timeline cannot be mapped"
STATUS_BAD_NAME = "not assessed: run name is not a safe file name"
STATUS_NO_TIMELINE = "not assessed: published timeline file has no timeline list"
STATUS_NO_MAPPED = "not assessed: no mapped events in published timeline"
STATUS_UNREADABLE_PREFIX = "not assessed: published timeline unreadable"

KNOWN_FAMILIES = ("falcon", "starship")

# Copied from crosscheck/timeline_check.py MAP:
# (regex on the SpaceX description, event key, families)
MAP = [
    (r"^Max Q", "max_q", ("falcon", "starship")),
    (r"MECO", "meco", ("falcon", "starship")),
    (r"Hot-staging", "stage_sep", ("starship",)),
    (r"1st (and|&) 2nd stages? separate", "stage_sep", ("falcon",)),
    (r"SES-1", "ses1", ("falcon",)),
    (r"[Bb]oostback burn (begins|start)", "boostback_start", ("falcon", "starship")),
    (r"[Bb]oostback burn (ends|shutdown)", "boostback_end", ("falcon", "starship")),
    (r"SECO-1|^Starship engine cutoff", "seco", ("falcon", "starship")),
]
# Copied from the key loop in crosscheck/timeline_check.py main().
EVENT_ORDER = ("max_q", "meco", "stage_sep", "ses1", "boostback_start", "boostback_end", "seco")
# Copied from crosscheck/timeline_check.py note().
FALCON_STAGE_SEP_NOTE = ("flightreplay value is the overlay switch to the stage 2 view, "
                         "which comes after separation")
SES1_METHOD_MARK = "ignition may be earlier"
SES1_BOUND_NOTE = ("derived time is when stage 2 data starts (overlay switch); "
                   "ignition may be earlier, so this is an upper bound")
PLAN_NOTE = "planned time is from the published sequence (approximate), not a measurement"
SECTION_NOTE = ("offset_s is actual minus planned, for exact events only; "
                "the published timeline is a plan, not a measurement")


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def parse_hms(s):
    """Seconds for "H:M:S" (as timeline_check.hms), or None when malformed."""
    if not isinstance(s, str):
        return None
    m = re.match(HMS_RE, s.strip())
    if not m:
        return None
    h, mi, sec = (int(x) for x in m.groups())
    if mi >= 60 or sec >= 60:
        return None
    return h * 3600 + mi * 60 + sec


def _result(status, source, rows=None):
    return {"status": status, "source": source, "note": SECTION_NOTE, "rows": rows or []}


def _plan_source(rel, plan):
    retrieved = plan.get("retrieved")
    disclaimer = plan.get("disclaimer")
    r = ("retrieved " + retrieved) if isinstance(retrieved, str) and retrieved else "retrieved date not recorded"
    d = ("SpaceX disclaimer: " + disclaimer) if isinstance(disclaimer, str) and disclaimer else "disclaimer not recorded"
    return "%s (%s; %s)" % (rel, r, d)


def _published(timeline, family):
    """key -> (planned_t or None, description); first matching item wins."""
    pub = {}
    for item in timeline:
        if not isinstance(item, dict) or not isinstance(item.get("description"), str):
            continue
        desc = item["description"]
        for pat, key, fams in MAP:
            if family in fams and key not in pub and re.search(pat, desc):
                pub[key] = (parse_hms(item.get("time")), desc)
    return pub


def _actuals(doc, key):
    """List of (vehicle, t, tag, reason, event) for one event key."""
    events = doc.get("events") if isinstance(doc.get("events"), list) else []
    withheld = doc.get("events_withheld") if isinstance(doc.get("events_withheld"), list) else []
    reasons = {}
    for w in withheld:
        if isinstance(w, dict):
            reasons.setdefault((w.get("key"), w.get("vehicle")), w.get("reason"))
    by_vehicle = {}
    for e in events:
        if isinstance(e, dict) and e.get("key") == key:
            by_vehicle.setdefault(e.get("vehicle"), []).append(e)
    out = []
    for veh in sorted(by_vehicle, key=str):
        entries = by_vehicle[veh]
        e = entries[0]
        bound = e.get("bound")
        if len(entries) > 1:
            out.append((veh, None, TAG_WITHHELD, "duplicate event entries in telemetry.json", None))
        elif not _num(e.get("t")):
            out.append((veh, None, TAG_WITHHELD, "event time missing in telemetry.json", None))
        elif bound is None:
            win = e.get("window")
            is_win = (isinstance(win, list) and len(win) == 2
                      and _num(win[0]) and _num(win[1]))
            tag = TAG_WINDOW if (key == "max_q" or is_win) else TAG_EXACT
            out.append((veh, float(e["t"]), tag, None, e))
        elif bound == "lower":
            reason = reasons.get((key, veh)) or "reported as a lower bound in telemetry.json"
            out.append((veh, float(e["t"]), TAG_BOUND, str(reason), e))
        else:
            out.append((veh, None, TAG_WITHHELD, "unrecognised bound type %r" % (bound,), None))
    extra = {}
    for w in withheld:
        if isinstance(w, dict) and w.get("key") == key and w.get("vehicle") not in by_vehicle:
            extra.setdefault(w.get("vehicle"), str(w.get("reason") or "no reason recorded"))
    for veh in sorted(extra, key=str):
        out.append((veh, None, TAG_WITHHELD, extra[veh], None))
    if not out:
        out.append((None, None, TAG_WITHHELD, "event not present in telemetry.json", None))
    return out


def _row(key, family, planned, actual, source):
    planned_t, planned_text = planned
    veh, t, tag, reason, event = actual
    notes = []
    offset = None
    if tag == TAG_WITHHELD:
        status = STATUS_WITHHELD_PREFIX + str(reason)
    elif tag == TAG_BOUND:
        status = STATUS_BOUND
        notes.append(str(reason))
    elif key == "ses1" and SES1_METHOD_MARK in str((event or {}).get("method") or ""):
        status = STATUS_BOUND
        notes.append(SES1_BOUND_NOTE)
    elif planned_t is None:
        status = STATUS_BAD_PLANNED_T
    else:
        status = STATUS_ASSESSED
        offset = round(t - planned_t, ROUND_DIGITS)
        notes.append(PLAN_NOTE)
    win = (event or {}).get("window")
    actual_window = None
    offset_window_s = None
    if isinstance(win, list) and len(win) == 2 and _num(win[0]) and _num(win[1]):
        actual_window = [round(float(win[0]), ROUND_DIGITS), round(float(win[1]), ROUND_DIGITS)]
        if planned_t is not None and offset is not None:
            offset_window_s = [round(float(win[0]) - planned_t, ROUND_DIGITS),
                               round(float(win[1]) - planned_t, ROUND_DIGITS)]
            notes.append("window T+%s..%s s (flat plateau midpoint, biased late)" % (
                actual_window[0], actual_window[1]))
    elif tag == TAG_WINDOW and offset is not None:
        notes.append("flat plateau midpoint, biased late")
    if key == "stage_sep" and family == "falcon" and t is not None:
        notes.append(FALCON_STAGE_SEP_NOTE)
    return {
        "event": key, "vehicle": veh,
        "actual_t": round(t, ROUND_DIGITS) if t is not None else None,
        "actual_tag": tag, "actual_window": actual_window,
        "planned_t": planned_t, "planned_text": planned_text,
        "offset_s": offset, "offset_window_s": offset_window_s,
        "status": status, "note": "; ".join(notes),
        "source": "telemetry.json events and events_withheld; " + source,
    }


def section(doc, ctx):
    root = Path(ctx["root"])
    names = [ctx.get("name")] + sorted(ctx.get("own_names") or [])
    safe = []
    for n in names:
        if isinstance(n, str) and re.match(NAME_RE, n) and n not in safe:
            safe.append(n)
    if not safe:
        return _result(STATUS_BAD_NAME, PLAN_DIR_REL + "/<name>.json (not looked up)")
    rel = None
    for n in safe:
        cand = "%s/%s.json" % (PLAN_DIR_REL, n)
        if (root / cand).is_file():
            rel = cand
            break
    if rel is None:
        return _result(STATUS_NO_PLAN, "%s/%s.json (not found)" % (PLAN_DIR_REL, safe[0]))
    try:
        with open(root / rel, encoding="utf-8") as f:
            plan = json.load(f)
    except (OSError, ValueError) as exc:
        return _result("%s (%s)" % (STATUS_UNREADABLE_PREFIX, type(exc).__name__), rel + " (unreadable)")
    if not isinstance(plan, dict) or not isinstance(plan.get("timeline"), list):
        return _result(STATUS_NO_TIMELINE, rel + " (no timeline list)")
    source = _plan_source(rel, plan)
    family = ctx.get("family")
    if family not in KNOWN_FAMILIES:
        return _result(STATUS_NO_FAMILY, source)
    pub = _published(plan["timeline"], family)
    if not pub:
        return _result(STATUS_NO_MAPPED, source)
    doc = doc if isinstance(doc, dict) else {}
    rows = []
    for key in EVENT_ORDER:
        if key not in pub:
            continue
        for actual in _actuals(doc, key):
            rows.append(_row(key, family, pub[key], actual, source))
    return _result(STATUS_ASSESSED, source, rows)
