"""Flight-to-flight trends for the "trends" section of insights.json.

Corpus: every other runs/<other>/telemetry.json under the repo root whose
meta.family equals this run's family. Only EXACT events (no bound, finite t)
enter statistics. Lower bounds are listed separately and never used in any
statistic. Anything ambiguous or unreadable is excluded and reported.
All files are opened read only.
"""
import datetime
import json
import math
import re
from pathlib import Path

import numpy as np

SECTION_NAME = "trends"
SOURCE = "runs/*/telemetry.json events"
SOURCE_THIS = "telemetry.json events"
LAUNCHES_REL = "data/launches.json"
KEYS = ("meco", "stage_sep", "max_q", "seco", "peak_speed", "apogee", "boostback_end")
MIN_EXACT = 2
ROUND_DIGITS = 3
TAG_EXACT = "exact"
TAG_BOUND = "lower bound"
TAG_WITHHELD = "withheld"
STATUS_ASSESSED = "assessed"
STATUS_TOO_FEW = "not assessed: fewer than 2 exact flights"
STATUS_NO_FAMILY = "not assessed: family unknown"
ORDER_DATE = "launch date"
ORDER_NAME = "name"
ID_FIELDS = ("name", "id", "run", "slug")
DATE_FIELDS = ("date", "launch_date", "date_utc", "net")
MONTHS = ("january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december")

_ISO_RE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
_MDY_RE = re.compile(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})(?!\d)")
_DMY_RE = re.compile(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})(?!\d)")


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _r(x):
    return round(float(x), ROUND_DIGITS) if _num(x) else None


def _month(word):
    w = word.lower()
    if len(w) < 3:
        return None
    for i, name in enumerate(MONTHS, 1):
        if name.startswith(w):
            return i
    return None


def parse_date(text):
    """Return YYYY-MM-DD when text holds exactly one valid date, else None."""
    if not isinstance(text, str):
        return None
    cands = []
    for y, m, d in _ISO_RE.findall(text):
        cands.append((int(y), int(m), int(d)))
    for mon, d, y in _MDY_RE.findall(text):
        m = _month(mon)
        if m:
            cands.append((int(y), m, int(d)))
    for d, mon, y in _DMY_RE.findall(text):
        m = _month(mon)
        if m:
            cands.append((int(y), m, int(d)))
    found = set()
    for y, m, d in cands:
        try:
            found.add(datetime.date(y, m, d).isoformat())
        except ValueError:
            continue
    return sorted(found)[0] if len(found) == 1 else None


def _load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        return None, type(exc).__name__
    return data, None


def _launch_lookup(root):
    """Map identifier (name or title) to a date string, None when unusable."""
    data, err = _load(Path(root) / LAUNCHES_REL)
    if err is not None:
        return {}, LAUNCHES_REL + " unreadable (" + err + ")"
    if isinstance(data, dict) and isinstance(data.get("launches"), list):
        data = data["launches"]
    if isinstance(data, list):
        entries = [(None, e) for e in data]
    elif isinstance(data, dict):
        entries = [(k, data[k]) for k in sorted(data)]
    else:
        return {}, LAUNCHES_REL + " has no launch entries"
    lookup = {}
    for key, e in entries:
        if isinstance(e, str):
            e = {"title": e}
        if not isinstance(e, dict):
            continue
        title = e.get("title") if isinstance(e.get("title"), str) else None
        date = parse_date(title)
        if date is None:
            for f in DATE_FIELDS:
                date = parse_date(e.get(f))
                if date is not None:
                    break
        for i in [key] + [e.get(f) for f in ID_FIELDS] + [title]:
            if not isinstance(i, str) or not i:
                continue
            if i in lookup and lookup[i] != date:
                lookup[i] = None
            else:
                lookup[i] = date
    return lookup, ""


def _date_for(lookup, ids):
    found = [lookup[i] for i in ids if isinstance(i, str) and i in lookup]
    if not found or None in found or len(set(found)) != 1:
        return None
    return found[0]


def _collect(doc):
    """(key, vehicle) -> {"exact": [(t, value)], "bounds": [(t, value)]}."""
    out = {}
    events = doc.get("events") if isinstance(doc.get("events"), list) else []
    for e in events:
        if not isinstance(e, dict) or e.get("key") not in KEYS:
            continue
        veh = e.get("vehicle") if isinstance(e.get("vehicle"), str) else None
        slot = out.setdefault((e["key"], veh), {"exact": [], "bounds": [], "unusable": 0})
        t = e.get("t")
        bound = e.get("bound")
        value = float(e["value"]) if _num(e.get("value")) else None
        if not _num(t) or bound not in (None, "lower"):
            slot["unusable"] += 1
        elif bound is None:
            slot["exact"].append((float(t), value))
        else:
            slot["bounds"].append((float(t), value))
    return out


def _stats(xs, mine, mine_reason):
    out = {
        "n": len(xs), "median": None, "min": None, "max": None,
        "delta_to_median": None, "rank": None, "rank_of": None,
        "this_status": mine_reason, "status": STATUS_TOO_FEW, "source": SOURCE,
    }
    if len(xs) < MIN_EXACT:
        return out
    arr = np.asarray(xs, dtype=float)
    med = float(np.median(arr))
    out["median"] = _r(med)
    out["min"] = _r(float(arr.min()))
    out["max"] = _r(float(arr.max()))
    out["status"] = STATUS_ASSESSED
    if mine is not None:
        out["delta_to_median"] = _r(mine - med)
        out["rank"] = 1 + int(sum(1 for x in xs if x < mine))
        out["rank_of"] = len(xs) + 1
        out["this_status"] = STATUS_ASSESSED
    return out


def _this(slot, withheld_reason):
    out = {"t": None, "value": None, "tag": None, "source": SOURCE_THIS}
    if slot is None or (not slot["exact"] and not slot["bounds"]):
        if withheld_reason is not None:
            out["tag"] = TAG_WITHHELD
            out["status"] = "withheld: " + str(withheld_reason)
        elif slot is not None and slot["unusable"]:
            out["tag"] = TAG_WITHHELD
            out["status"] = "withheld: event has no usable time or an unrecognised bound"
        else:
            out["status"] = "not assessed: event absent in this flight"
        return out
    if len(slot["exact"]) + len(slot["bounds"]) + slot["unusable"] > 1:
        out["tag"] = TAG_WITHHELD
        out["status"] = "withheld: more than one event with this key and vehicle"
        return out
    if slot["bounds"]:
        t, value = slot["bounds"][0]
        out.update({"t": _r(t), "value": _r(value), "tag": TAG_BOUND,
                    "status": "withheld: this flight's event is a lower bound, no delta or rank"})
        return out
    t, value = slot["exact"][0]
    out.update({"t": _r(t), "value": _r(value), "tag": TAG_EXACT, "status": STATUS_ASSESSED})
    return out


def section(doc, ctx):
    family = ctx.get("family")
    out = {
        "status": STATUS_NO_FAMILY, "source": SOURCE, "family": family,
        "order": None, "order_note": "", "flights": [], "items": [], "warnings": [],
    }
    if not isinstance(family, str) or not family:
        return out
    root = Path(ctx["root"])
    run_dir = Path(ctx["run_dir"])
    own = set(ctx.get("own_names") or [])
    own.update([str(ctx.get("name")), run_dir.name])
    own_resolved = run_dir.resolve()
    runs = root / "runs"
    others = []
    if runs.is_dir():
        for path in sorted(runs.glob("*/telemetry.json")):
            d = path.parent
            if d.name in own or d.resolve() == own_resolved:
                continue
            other, err = _load(path)
            if err is None and not isinstance(other, dict):
                err = "not an object"
            if err is not None:
                out["warnings"].append({
                    "flight": d.name,
                    "status": "withheld: telemetry.json unreadable (" + err + ")",
                    "source": "runs/" + d.name + "/telemetry.json",
                })
                continue
            meta = other.get("meta") if isinstance(other.get("meta"), dict) else {}
            if meta.get("name") in own or meta.get("family") != family:
                continue
            others.append({"flight": d.name, "meta": meta, "events": _collect(other)})

    lookup, launches_note = _launch_lookup(root)
    for o in others:
        o["date"] = _date_for(lookup, [o["flight"], o["meta"].get("name"), o["meta"].get("title")])
    if others and all(o["date"] is not None for o in others):
        out["order"] = ORDER_DATE
        out["order_note"] = "launch dates parsed from " + LAUNCHES_REL
        others.sort(key=lambda o: (o["date"], o["flight"]))
    else:
        out["order"] = ORDER_NAME
        undated = [o["flight"] for o in others if o["date"] is None]
        out["order_note"] = launches_note or (
            "no parseable launch date for: " + ", ".join(sorted(undated)) if undated
            else "no other flights")
        others.sort(key=lambda o: o["flight"])
    out["flights"] = [{
        "flight": o["flight"],
        "launch_date": o["date"] if out["order"] == ORDER_DATE else None,
        "status": STATUS_ASSESSED, "source": "runs/" + o["flight"] + "/telemetry.json",
    } for o in others]

    mine = _collect(doc)
    reasons = {}
    withheld = doc.get("events_withheld") if isinstance(doc.get("events_withheld"), list) else []
    for w in withheld:
        if isinstance(w, dict) and w.get("key") in KEYS:
            veh = w.get("vehicle") if isinstance(w.get("vehicle"), str) else None
            reasons.setdefault((w["key"], veh), w.get("reason") or "no reason recorded")
    pairs = set(mine) | set(reasons)
    for o in others:
        pairs |= set(o["events"])
    pairs = sorted(pairs, key=lambda p: (KEYS.index(p[0]), p[1] is None, str(p[1])))

    for pair in pairs:
        flights, bounds, excluded = [], [], []
        for o in others:
            slot = o["events"].get(pair)
            if slot is None:
                continue
            total = len(slot["exact"]) + len(slot["bounds"]) + slot["unusable"]
            if total > 1:
                excluded.append({
                    "flight": o["flight"],
                    "status": "withheld: more than one event with this key and vehicle",
                    "source": "runs/" + o["flight"] + "/telemetry.json events"})
            elif slot["exact"]:
                t, value = slot["exact"][0]
                flights.append({"flight": o["flight"], "t": t, "value": value, "tag": TAG_EXACT})
            elif slot["bounds"]:
                t, value = slot["bounds"][0]
                bounds.append({"flight": o["flight"], "t": _r(t), "value": _r(value), "tag": TAG_BOUND})
            else:
                excluded.append({
                    "flight": o["flight"],
                    "status": "withheld: event has no usable time or an unrecognised bound",
                    "source": "runs/" + o["flight"] + "/telemetry.json events"})
        this = _this(mine.get(pair), reasons.get(pair))
        exact_here = this["tag"] == TAG_EXACT
        slot = mine.get(pair)
        my_t = slot["exact"][0][0] if exact_here else None
        my_v = slot["exact"][0][1] if exact_here else None
        v_reason = this["status"] if not exact_here else "not assessed: no value on this flight's event"
        t_stats = _stats([f["t"] for f in flights], my_t, this["status"])
        v_stats = _stats([f["value"] for f in flights if f["value"] is not None], my_v, v_reason)
        out["items"].append({
            "key": pair[0], "vehicle": pair[1],
            "flights": [{"flight": f["flight"], "t": _r(f["t"]), "value": _r(f["value"]),
                         "tag": f["tag"]} for f in flights],
            "bounds": bounds, "excluded": excluded, "this": this,
            "t": t_stats, "value": v_stats,
            "status": t_stats["status"], "source": SOURCE,
        })

    if any(i["status"] == STATUS_ASSESSED for i in out["items"]):
        out["status"] = STATUS_ASSESSED
    elif not others:
        out["status"] = "not assessed: no other flights of family " + family + " under runs/"
    else:
        out["status"] = STATUS_TOO_FEW
    return out
