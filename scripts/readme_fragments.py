"""Sentences of README.md outside the results block that carry numbers produced by the pipeline.

Round 19 (R18 N1): each such sentence sits between <!-- gen:NAME --> and <!-- /gen:NAME --> and
is rendered here from the committed outputs, so `verify_all.py --check` and the test suite fail
when the README and the outputs disagree. verify_all.py (write mode) rewrites them.
"""
import json
import re
from pathlib import Path

FRAGMENT = re.compile(r"<!-- gen:([a-z_]+) -->(.*?)<!-- /gen:\1 -->", re.S)


def _runs(root):
    out = {}
    for p in sorted(Path(root, "runs").glob("*/insights.json")):
        out[p.parent.name] = json.loads(p.read_text(encoding="utf-8"))
    return out


def _join(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _g(x, nd=1):
    return f"{x:.{nd}f}"


def orbit_gap(root):
    rows = [(n, d["orbit_truth"]) for n, d in _runs(root).items()
            if d["orbit_truth"]["status"] == "assessed" and d["orbit_truth"]["joint"]["status"] == "assessed"]
    miss = [(n, o) for n, o in rows if not o["joint"]["reachable"]]
    hit = [n for n, o in rows if o["joint"]["reachable"]]
    parts = []
    if miss:
        names = _join([n for n, _ in miss])
        gaps = [o["implied_speed"] for _, o in miss]
        side = {("below" if g["delta_range_kmh"][1] < 0 else "above" if g["delta_range_kmh"][0] > 0 else "around")
                for g in gaps}
        side = side.pop() if len(side) == 1 else "away from"
        tc = [o["timing_check"] for _, o in miss]
        tc_txt = ("not available" if any(t["status"] != "assessed" for t in tc)
                  else _join([_g(t["best_miss_km"]) for t in tc]) + " km")
        parts.append(
            f"On {names} the published orbit lies outside the display box: the best joint miss is "
            f"{_join([_g(o['joint']['best_miss_km']) for _, o in miss])} km (with altitude and angle "
            f"taken at the time of the speed instead of at the event: {tc_txt}), the overlay speed "
            f"range lies {_join([_g(o['joint']['residual_speed_gap_kmh']) for _, o in miss])} km/h "
            f"{side} the speed the published orbit implies at the cutoff radius (plateau speed minus "
            f"implied speed: {_join([_g(g['delta_kmh']) for g in gaps])} km/h), and the apogee ranges "
            f"are {_join(['%d to %d km' % (round(o['uncertainty']['apogee_km'][0]), round(o['uncertainty']['apogee_km'][1])) for _, o in miss])} "
            f"against {_join(['%d' % round(o['published']['apogee_km']) for _, o in miss])} km published.")
    if hit:
        parts.append(f"On {_join(hit)} the published pair is reachable from a state inside the display box.")
    if not rows:
        parts.append("No run has an assessed orbit comparison.")
    return " ".join(parts)


def event_speed(root):
    d = [o["orbit_truth"]["state"] for o in _runs(root).values()
         if o["orbit_truth"]["status"] == "assessed" and o["orbit_truth"]["vehicle"] == "ship"]
    if not d:
        return "not available (no assessed Starship run)"
    lo = min(s["speed_kmh"] - s["speed_event_kmh"] for s in d)
    hi = max(s["speed_kmh"] - s["speed_event_kmh"] for s in d)
    return f"{lo:g} to {hi:g} km/h lower on the {len(d)} assessed Starship flights"


def density_fallback(root):
    fb = [(n, d["density"]["status"]) for n, d in _runs(root).items() if d["density"]["status"] != "assessed"]
    if not fb:
        return "Every run has a usable sounding."
    pre = "not assessed: USSA76 fallback: "
    return "On the USSA76 fallback: " + "; ".join(
        f"{n} ({s[len(pre):] if s.startswith(pre) else s})" for n, s in fb) + "."


def q_at_spacex(root):
    rows = json.loads(Path(root, "crosscheck", "timeline_check.json").read_text(encoding="utf-8"))["rows"]
    v = [r["q_at_spacex_t_pct_of_peak"] for r in rows if r.get("q_at_spacex_t_pct_of_peak") is not None]
    return f"{min(v):g} to {max(v):g} percent"


def maxq_window(root):
    w = []
    for d in _runs(root).values():
        for v in d["density"]["vehicles"]:
            tw = v["max_q_sounding"].get("t_window")
            if v["max_q_sounding"]["status"] == "assessed" and tw:
                w.append(tw[1] - tw[0])
    if not w:
        return "a few seconds (no assessed sounding Max Q)"
    return f"{min(w):g} to {max(w):g} s"


RENDER = {"maxq_window": maxq_window, "orbit_gap": orbit_gap, "event_speed": event_speed,
          "density_fallback": density_fallback, "q_at_spacex": q_at_spacex}


def apply(text, root):
    """Return (new text, names found, names unknown)."""
    found, unknown = [], []

    def sub(m):
        name = m.group(1)
        found.append(name)
        if name not in RENDER:
            unknown.append(name)
            return m.group(0)
        return f"<!-- gen:{name} -->{RENDER[name](root)}<!-- /gen:{name} -->"
    return FRAGMENT.sub(sub, text), found, unknown
