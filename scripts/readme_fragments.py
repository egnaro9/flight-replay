"""Sentences of README.md outside the results block that carry numbers produced by the pipeline.

Round 19 (R18 N1): each such sentence sits between <!-- gen:NAME --> and <!-- /gen:NAME --> and
is rendered here from the committed outputs, so `verify_all.py --check` and the test suite fail
when the README and the outputs disagree. verify_all.py (write mode) rewrites them.
"""
import math
import json
import re
from pathlib import Path

FRAGMENT = re.compile(r"<!-- gen:([a-z0-9_]+) -->(.*?)<!-- /gen:\1 -->", re.S)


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


class ProseMismatch(ValueError):
    """The outputs no longer fit the hand-written words around a fragment."""


def apply(text, root):
    """Return (new text, names found, names unknown)."""
    found, unknown = [], []

    def sub(m):
        name = m.group(1)
        found.append(name)
        if name not in RENDER:
            unknown.append(name)
            return m.group(0)
        try:
            body = RENDER[name](root)
        except ProseMismatch as e:     # round 23 (R22 M2): the prose around the fragment no longer fits
            unknown.append(f"{name} ({e})")
            return m.group(0)
        return f"<!-- gen:{name} -->{body}<!-- /gen:{name} -->"
    return FRAGMENT.sub(sub, text), found, unknown


# ---------------------------------------------------------------------------------------------
# Round 20 (R19-1): every number in the README prose that the current outputs determine is
# rendered here. Numbers outside the results block and these fragments are history (what an
# earlier round measured), constants, red-team repro measurements or outside figures; they are
# listed by paragraph in data/README_NUMBERS.lock (scripts/readme_lock.py), so an edit to any of
# them, or any change of the outputs they sit beside, fails `verify_all.py --check` until the
# lock is renewed on purpose.
# ---------------------------------------------------------------------------------------------

RUN_NAMES = ("f9a", "f9b", "nrol", "old23", "ng25", "u432", "ss13", "ss14", "ss15")
FALCON = ("f9a", "f9b", "nrol", "old23", "ng25", "u432")
STARSHIP = ("ss13", "ss14", "ss15")


def _tel(root, n):
    return json.loads(Path(root, "runs", n, "telemetry.json").read_text(encoding="utf-8"))


def _clk(t, prefix=True):
    t = int(round(t))
    s = f"{t // 60}:{t % 60:02d}"
    return ("T+" + s) if prefix else s


def _ts(t):
    return f"T+{t:g}"


def _span(a, b):
    return f"{_clk(a)} to {_clk(b, False)}"


def _ev(doc, key, vehicle, withheld=False):
    for e in doc["events_withheld" if withheld else "events"]:
        if e.get("key") == key and e.get("vehicle") == vehicle:
            return e
    return None


def _col(doc, vehicle, name):
    v = doc["vehicles"][vehicle]
    return v["t"], v[name]


def _status_runs(doc, vehicle, name, status):
    """Contiguous runs (t0, t1) of samples whose column `name` has `status` (1 s steps)."""
    t, st = _col(doc, vehicle, name)
    out = []
    for ti, s in zip(t, st):
        if s == status:
            if out and ti - out[-1][1] <= 1:
                out[-1][1] = ti
            else:
                out.append([ti, ti])
    return [tuple(r) for r in out]


def _warn(doc, pattern):
    for w in doc["warnings"]:
        m = re.search(pattern, w)
        if m:
            return m
    return None


def _block(root):
    t = Path(root, "README.md").read_text(encoding="utf-8")
    a, b = t.find("<!-- verify_all:begin -->"), t.find("<!-- verify_all:end -->")
    return t[a:b] if a >= 0 and b > a else ""


def model_span(root):
    runs = _status_runs(_tel(root, "ss15"), "ship", "alt_status", "model")
    a, b = max(runs, key=lambda r: r[1] - r[0])
    return f"{b - a + 1} s ({_clk(a)} to {_clk(b)})"


def model_span_s(root):
    runs = _status_runs(_tel(root, "ss15"), "ship", "alt_status", "model")
    a, b = max(runs, key=lambda r: r[1] - r[0])
    return f"{b - a + 1} s"


def test_count(root):
    m = re.search(r"Test suite: (\d+) tests", _block(root))
    return f"{m.group(1)} tests" if m else "the test suite (count not in the results block)"


def _mut(root, which):
    return json.loads(Path(root, "validation", "results", f"mutation_{which}.json").read_text(encoding="utf-8"))


def mut_cases(root):
    return str(_mut(root, "current")["cases"])


def mut_current(root):
    m = _mut(root, "current")
    return (f"{m['material_caught']} of {m['material_applied']} material mutants "
            f"({100 * m['material_caught'] / m['material_applied']:.1f} percent)")


def mut_gate(root):
    m = _mut(root, "gate")
    return f"{m['material_caught']} of {m['material_applied']} ({100 * m['material_caught'] / m['material_applied']:.1f} percent)"


def mut_survivors(root):
    m = _mut(root, "current")
    return f"{m['material_applied'] - m['material_caught']} survivors"


def _mutant_count(root, name):
    ns = {}
    exec(compile(Path(root, "dev", "mut", name + ".py").read_text(encoding="utf-8"), name, "exec"), ns)
    return sum(1 for m in ns["M"] if m[0] != "base00")


MUTANT_LISTS = (("mutants_r9", "single-line mutants of the package"),
                ("mutants_r19", "for the round 19 fixes"),
                ("mutants_r20", "for the round 20 fixes"),
                ("mutants_r21", "for the round 21 fixes"),
                ("mutants_r22", "for the round 22 fixes"),
                ("mutants_r23", "for the round 23 fixes"),
                ("mutants_r24", "for the round 24 fixes"),
                ("mutants_r25", "for the round 25 fixes"),
                ("mutants_c2", "for the cold critic 2 fixes"),
                ("mutants_c3", "for the cold critic 3 fixes"),
                ("mutants_c4", "for the cold critic 4 fixes"),
                ("mutants_c5", "for the cold critic 5 fixes"),
                ("mutants_c6", "for the cold critic 6 fixes"),
                ("mutants_c7", "for the cold critic 7 fixes"))


def mutant_lists(root):
    parts = [f"{_mutant_count(root, n)} {what} in `dev/mut/{n}.py`" for n, what in MUTANT_LISTS
             if Path(root, "dev", "mut", n + ".py").exists()]
    return _join(parts)


def _holdout_sum(root, code="frozen"):
    h = json.loads(Path(root, "validation", "results", "holdout_r1.json").read_text(encoding="utf-8"))
    rows = h[code]["by_launch"]
    keys = ("values", "read_correct", "read_wrong", "filled_correct", "filled_wrong", "removed")
    tot = {k: sum(r[k] for r in rows.values()) for k in keys}
    wrong_by = {k.split("/")[0]: r["read_wrong"] + r["filled_wrong"] for k, r in rows.items()}
    return tot, wrong_by


def holdout_n(root):
    return f"{_holdout_sum(root)[0]['values']} values"


def holdout_row(root):
    t, _ = _holdout_sum(root)
    return (f"| {t['read_correct']} | {t['read_wrong']} | {t['filled_correct']} | "
            f"{t['filled_wrong']} | {t['removed']} |")


LAUNCH = {"f9a": "Falcon 9 USSF-627", "f9b": "Falcon 9 Starlink 15-18", "nrol": "Falcon 9 NROL-136",
          "old23": "Falcon 9 Starlink 6-13", "ng25": "Falcon 9 NG-25", "u432": "Falcon 9 USSF-432",
          "ss13": "Starship Flight 13", "ss14": "Starship Flight 14", "ss15": "Starship Flight 15"}


def holdout_wrong(root):
    t, by = _holdout_sum(root)
    n = t["read_wrong"] + t["filled_wrong"]
    who = [LAUNCH.get(k, k) for k, v in by.items() if v]
    if not n:
        # round 23 (R22 M2): both README sentences around this fragment go on to describe the wrong
        # values (one new overlay layout, a G reading taken as stage 2 speed), so a holdout with none
        # needs those sentences rewritten by hand, not a silent "no wrong values"
        raise ProseMismatch("the frozen holdout has no wrong values, but the README goes on to describe them")
    return f"{n} wrong value{'s' if n != 1 else ''}, all from {_join(who)}" if len(who) == 1 else \
        f"{n} wrong values, from {_join(who)}"


def _loo(root):
    return json.loads(Path(root, "validation", "results", "anomaly_loo.json").read_text(encoding="utf-8"))


def loo_count(root):
    d = _loo(root)
    return (f"{d['event_false_flags']} false flag{'s' if d['event_false_flags'] != 1 else ''} in "
            f"{d['event_compared']} comparisons")


def loo_detail(root):
    d = _loo(root)
    fams = sorted({f["family"] for f in d["flights"].values() if f["n_event_compared"]})
    flags = []
    for n, f in d["flights"].items():
        for e in f["event_flags"]:
            flags.append(f"{n} {e['key'].upper() if e['key'] in ('meco', 'seco') else e['key']} "
                         f"({_clk(e['t'])}, {abs(e['deviation']):g} s "
                         f"{'before' if e['deviation'] < 0 else 'after'} its peers, threshold {e['threshold']:g} s)")
    fam_txt = "all on Falcon" if fams == ["falcon"] else "on " + _join(fams)
    nf = d["event_false_flags"]
    return (f"makes {d['event_compared']} event comparisons, {fam_txt}, and raises {nf} false "
            f"flag{'s' if nf != 1 else ''}" + (": " + _join(flags) if flags else ""))


def _thresholds(root):
    return json.loads(Path(root, "data", "anomaly_thresholds.json").read_text(encoding="utf-8"))


def u432_peak(root):
    st = _thresholds(root)["families"]["falcon"]["event_stats"]["peak_speed|stage1"]
    e = _ev(_tel(root, "u432"), "peak_speed", "stage1")
    return f"{st['threshold']:g} s threshold (u432's peak is a descent sample at {_clk(e['t'])})"


def ss15_shift(root):
    import copy
    import sys
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from flightreplay import anomaly
    th = anomaly.load_thresholds(str(Path(root, "data", "anomaly_thresholds.json")))
    doc = _tel(root, "ss15")
    out = []
    for s in (3, -3):
        x = copy.deepcopy(doc)
        for v in x["vehicles"].values():
            v["t"] = [t + s for t in v["t"]]
        for e in x["events"]:
            if e.get("t") is not None:
                e["t"] = e["t"] + s
        out.append(len(anomaly.assess(x, "ss15", th)["flags"]))
    return f"{out[0]} flags ({out[1]} when shifted 3 s earlier)"


def _spacex_t(root, n, words):
    tl = json.loads(Path(root, "crosscheck", "spacex", n + ".json").read_text(encoding="utf-8"))["timeline"]
    for r in tl:
        if all(w.lower() in r["description"].lower() for w in words):
            h, m, s = (int(x) for x in r["time"].split(":"))
            return 3600 * h + 60 * m + s
    return None


def _flags(root, n):
    return _tel(root, n)["anomalies"]["flags"]


def ss14_count(root):
    f = _flags(root, "ss14")
    ev = sum(1 for x in f if x["kind"] == "event")
    low = all(x.get("confidence") == "low" for x in f)
    return (f"{len(f)} flags ({ev} on event times, {len(f) - ev} on speed or altitude profiles), "
            f"{'all' if low else 'not all'} low confidence by that rule (n = 2)")


def ss14_seco(root):
    f = next((x for x in _flags(root, "ss14") if x["kind"] == "event" and x["key"] == "seco"), None)
    if f is None:
        return "Ship SECO is not flagged"
    plan = _spacex_t(root, "ss14", ["starship engine cutoff"])
    names = ", ".join(f"{n} at {t:g} s" for n, t in zip(f["baseline_names"], f["baseline_times"]))
    kmax = f["deviation"] / max(1.0, f["baseline_spread"])
    # round 27 (critic 4 M1): the flagged time is inferred from the speed trend, not a measured cutoff
    inf = str(f.get("basis") or "").startswith("inferred")
    how = ", inferred from the speed trend, not engine telemetry" if inf else ""
    cut = "inferred cutoff" if inf else "measured cutoff"
    return (f"Ship SECO at {_clk(f['t'])} ({f['t']:g} s{how}) is {f['deviation']:g} s after the baseline median "
            f"{f['baseline_median']:g} s ({names}; threshold {f['threshold']:g} s). SpaceX's archived timeline "
            f"(`crosscheck/spacex/ss14.json`) planned the cutoff at {_clk(plan)}, so the {cut} is "
            f"about {f['t'] - plan:g} s later than Flight 14's own plan as well as the baseline. The deviation "
            f"is {f['deviation'] / f['threshold']:.1f} times the threshold and the flag holds for any K below "
            f"{kmax:g}")


def ss14_maxq_sep(root):
    fl = {x["key"]: x for x in _flags(root, "ss14") if x["kind"] == "event"}
    parts = []
    for k, label in (("max_q", "Max Q window"), ("stage_sep", "stage separation")):
        x = fl.get(k)
        if x:
            parts.append(f"{label} {abs(x['deviation']):g} s {'late' if x['deviation'] > 0 else 'early'} "
                         f"(threshold {x['threshold']:g} s{', at the floor' if x.get('floor_bound') else ''})")
        else:
            parts.append(f"{label} not flagged")
    mq = [_spacex_t(root, n, ["max q"]) for n in STARSHIP]
    hs = [_spacex_t(root, n, ["hot-staging"]) for n in STARSHIP]
    return (f"{_join(parts)}: SpaceX's nominal timelines give Max Q {_join(sorted({_clk(t, False) for t in mq}))} "
            f"for Flights 13, 14 and 15 and hot staging {_join([_clk(t, False) for t in hs])}")


QTY = {"speed_kmh": "speed", "alt_km": "altitude"}


def ss14_profiles(root):
    f = [x for x in _flags(root, "ss14") if x["kind"] == "profile"]
    groups = {}
    for x in f:
        groups.setdefault((x["vehicle"], x["quantity"]), []).append(_span(x["t0"], x["t1"]))
    order = [(v, q) for v in ("booster", "ship") for q in ("speed_kmh", "alt_km") if (v, q) in groups]
    return "; ".join(f"{v} {QTY[q]} {_join(groups[(v, q)])}" for v, q in order)


def ss14_not_compared(root):
    inc = _tel(root, "ss14")["anomalies"]["incomplete"]
    b = [f"{x['vehicle']} {x['key'].replace('_', ' ').replace('meco', 'MECO')}" for x in inc
         if x.get("status") == "bound_only"]
    return _join(b)


def _q_peak_shift(doc):
    import numpy as np
    from flightreplay.physics import rho_ussa76, _peak_window
    lead = "stage1" if "stage1" in doc["vehicles"] else "booster"
    v = doc["vehicles"][lead]
    t = np.array(v["t"], float)
    s = np.array([np.nan if x is None else x for x in v["speed_kmh"]], float)
    h = np.array([np.nan if x is None else x for x in v["alt_km"]], float)
    ok = np.array([a in ("read", "filled") and b in ("read", "filled")
                   for a, b in zip(v["speed_status"], v["alt_status"])])
    peaks = []
    for dh in (0.0, -1.0, 1.0):
        q = 0.5 * rho_ussa76(h + dh) * (s / 3.6) ** 2 / 1000.0
        m = (t >= 0) & (t <= 150) & np.isfinite(q) & ok
        peaks.append(t[_peak_window(q, m)[0]])
    return max(abs(peaks[1] - peaks[0]), abs(peaks[2] - peaks[0]))


def alt_shift(root):
    import sys
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    sh = {n: _q_peak_shift(_tel(root, n)) for n in RUN_NAMES}
    lo, hi = min(sh.values()), max(sh.values())
    return (f"{lo:g} to {hi:g} s (the larger move of the two per run, highest q sample; "
            f"{_join([n for n in RUN_NAMES if sh[n] == hi])} move {hi:g} s"
            + (f", {_join([n for n in RUN_NAMES if sh[n] == lo])} {lo:g} s" if lo != hi else "") + ")")


def _rows_tl(root):
    return json.loads(Path(root, "crosscheck", "timeline_check.json").read_text(encoding="utf-8"))["rows"]


def maxq_callouts(root):
    out = []
    for n in ("f9a", "ss15"):
        e = _ev(_tel(root, n), "max_q", "stage1" if n in FALCON else "booster")
        r = next(x for x in _rows_tl(root) if x["launch"] == n and x["event"] == "max_q")
        c, (a, b) = r["callout_t"], e["window"]
        if c is None:
            out.append(f"{LAUNCH[n]} has no Max Q callout")
        elif a > c:
            out.append(f"{LAUNCH[n].replace('Falcon 9 ', '')}'s window {_clk(a)} to {_clk(b, False)} is entirely "
                       f"after the {_clk(c)} callout (T+{c:g} s), so it is at least {a - c:.1f} s late")
        elif b < c:
            out.append(f"{LAUNCH[n]}'s window {_clk(a)} to {_clk(b, False)} is entirely before the "
                       f"{_clk(c)} callout (T+{c:g} s)")
        else:
            out.append(f"{LAUNCH[n]}'s window {_clk(a)} to {_clk(b, False)} contains the {_clk(c)} callout, "
                       f"but its midpoint {_clk(e['t'])} is {'after' if e['t'] > c else 'at or before'} it")
    return "; ".join(out)


def maxq_late(root):
    rows = _rows_tl(root)

    def rng(names, ev):
        v = [r["derived_minus_spacex_s"] for r in rows if r["launch"] in names and r["event"] == ev
             and r.get("derived_minus_spacex_s") is not None]
        return f"{min(v):g} to {max(v):g} s"
    return (f"Falcon Max Q is {rng(FALCON, 'max_q')} late and Starship {rng(STARSHIP, 'max_q')} late. "
            f"Part of the Falcon difference may be a common offset to the nominal timeline (Falcon MECO is "
            f"also {rng(FALCON, 'meco')} later than nominal)")


def maxq_half(root):
    """round 22 (R21 L4): which Max Q times are rounded up by 0.5 s, and the lateness on exact midpoints."""
    half = {}
    for n in FALCON + STARSHIP:
        e = next((x for x in _tel(root, n)["events"] if x["key"] == "max_q"), None)
        if e and e.get("window"):
            a, b = e["window"]
            half[n] = 0.5 if (a + b) % 2 else 0.0
    rows = [r for r in _rows_tl(root) if r["event"] == "max_q" and r.get("derived_minus_spacex_s") is not None]

    def rng(names):
        v = [r["derived_minus_spacex_s"] - half.get(r["launch"], 0.0) for r in rows if r["launch"] in names]
        return f"{min(v):g} to {max(v):g} s"
    up = [n for n in FALCON + STARSHIP if half.get(n)]
    return (f"{_join(up)} have windows with an even number of samples, so their times are 0.5 s after the "
            f"exact midpoint; on exact midpoints Falcon Max Q is {rng(FALCON)} late and Starship "
            f"{rng(STARSHIP)} late")


def f627_meco(root):
    r = next(x for x in _rows_tl(root) if x["launch"] == "f9a" and x["event"] == "meco")
    d = r["derived_minus_callout_s"]
    return (f"its derived MECO ({_clk(r['derived_t'])}) is {abs(d):g} s from the host callout "
            f"(T+{r['callout_t']:g} s)")


def dual_speed(root):
    out = []
    for n in ("f9b", "ng25"):
        m = _warn(_tel(root, n), r"around separation \(T\+(\d+) to T\+(\d+)\).*?up to (\d+) km/h apart")
        out.append(f"{n} T+{m.group(1)} to T+{m.group(2)}, up to {m.group(3)} km/h apart" if m
                   else f"{n} no such frames")
    return "; ".join(out)


def maxq_interp(root):
    hits = []
    for n in RUN_NAMES:
        m = _warn(_tel(root, n), r"Max Q uses (\d+) interpolated")
        if m:
            lead = "stage 1" if n in FALCON else "booster"
            hits.append(f"{n} {lead} has {m.group(1)} such sample{'s' if m.group(1) != '1' else ''}")
    return _join(hits) if hits else "no run has such a sample"


def _frozen_spans(root, names, vehicle="stage1"):
    out = []
    for n in names:
        for w in _tel(root, n)["warnings"]:
            m = re.match(vehicle + r": (\d+) samples \(T\+(\d+) to T\+(\d+)\) are implausibly still", w)
            if m:
                out.append(f"{n} T+{m.group(2)} to {m.group(3)}")
    return out


def _frozen_runs(root, n, vehicle="stage1"):
    """round 22 (R21 L3): the runs of frozen speed samples themselves, from the CSV (the warning gives
    only the first and last frozen second, with read stretches between)."""
    import csv
    runs, cur = [], None
    for r in csv.DictReader(Path(root, "runs", n, "telemetry.csv").open(encoding="utf-8")):
        if r["vehicle"] != vehicle:
            continue
        t = int(round(float(r["t"])))
        if r["speed_status"] == "frozen":
            if cur is not None and t == cur[1] + 1:
                cur[1] = t
            else:
                cur = [t, t]
                runs.append(cur)
        else:
            cur = None
    return runs


def frozen_falcon(root):
    out = []
    for n in FALCON:
        runs = _frozen_runs(root, n)
        if runs:
            spans = _join([f"{a} to {b}" for a, b in runs])
            out.append(f"{n} T+{spans} ({sum(b - a + 1 for a, b in runs)} samples)")
    return _join(out) or "none"


def stage2_peak_bounds(root):
    out = []
    for n in ("f9b", "ng25"):
        e = _ev(_tel(root, n), "peak_speed", "stage2")
        e = e if e and e.get("bound") else None
        out.append(f"{n} at least {e['value']:g} km/h at {_ts(e['t'])}" if e else f"{n} not a bound")
    return _join(out)


def _end_reason(e):
    return re.search(r"\(T\+(\d+), ([\d.]+) g\)", e.get("bound_reason", ""))


def f9b_apogee(root):
    e = _ev(_tel(root, "f9b"), "apogee", "stage2")
    if not e or not e.get("bound"):
        return "f9b stage 2 apogee is not an at least bound"
    m = _end_reason(e)
    why = (f"the stage was under thrust at the last supported sample (T+{m.group(1)}, {m.group(2)} g)"
           if m else e["bound_reason"])
    return f"f9b stage 2 apogee ({e['value']:g} km, {_ts(e['t'])}) is an at least bound, since {why}"


def f9b_seco_speeds(root):
    doc = _tel(root, "f9b")
    t, v = _col(doc, "stage2", "speed_kmh")
    pts = [(ti, vi) for ti, vi in zip(t, v) if ti >= 524 and vi is not None]
    fr = _frozen_spans(root, ["f9b"], "stage2")
    seco = _ev(doc, "seco", "stage2", True)
    return (f"the stage 2 read speeds T+{pts[0][0]} to {pts[-1][0]} are "
            f"{_join([f'{x:g}' for _, x in pts])} km/h"
            + (f"; these samples ({fr[0].split(' ', 1)[1]}) are a flat run that ends the data and are marked "
               f"frozen, so the detector reports: {seco['reason']}" if fr and seco else ""))


def end_apogees(root):
    out = []
    for n, veh in (("ng25", "stage2"), ("ss14", "ship"), ("ss15", "ship")):
        e = _ev(_tel(root, n), "apogee", veh)
        if e and e.get("bound"):
            out.append(f"{n} {'stage 2' if veh == 'stage2' else veh} at least {e['value']:g} km at {_ts(e['t'])} "
                       f"({e['bound_reason']})")
        else:
            out.append(f"{n} {veh} apogee not a bound")
    return "; ".join(out)


def stage1_peaks(root):
    out = []
    for n in FALCON:
        e = _ev(_tel(root, n), "peak_speed", "stage1")
        if e and e.get("bound"):
            out.append(f"{n} at least {e['value']:g} km/h at {_ts(e['t'])} ({e['bound_reason']})")
        else:
            out.append(f"{n} exact or absent")
    return "; ".join(out)


def f9b_plateau(root):
    doc = _tel(root, "f9b")
    t, v = _col(doc, "stage1", "speed_kmh")
    _, h = _col(doc, "stage1", "alt_km")
    ap = _ev(doc, "apogee", "stage1")
    i = t.index(ap["t"])
    v0 = v[i]
    a = b = i
    while a > 0 and v[a - 1] is not None and abs(v[a - 1] - v0) <= 1:
        a -= 1
    while b < len(t) - 1 and v[b + 1] is not None and abs(v[b + 1] - v0) <= 1:
        b += 1
    vals = v[a:b + 1]
    runs = []
    for x in vals:
        if runs and runs[-1][0] == x:
            runs[-1][1] += 1
        else:
            runs.append([x, 1])
    txt = ", ".join(f"{x:g}" + (f" x{k}" if k > 1 else "") for x, k in runs)
    hh = sorted(set(h[a:b + 1]))
    return (f"on f9b the real speed also stays within {max(vals) - min(vals):g} km/h for {t[b] - t[a] + 1:g} s "
            f"there ({txt} at T+{t[a]:g} to {t[b]:g}) at {_join([f'{x:g}' for x in hh])} km; the reported "
            f"apogee is {ap['value']:g} km at {_clk(ap['t'])}")


def booster_end(root):
    ends, mecos = [], []
    for n in STARSHIP:
        doc = _tel(root, n)
        t, v = _col(doc, "booster", "speed_kmh")
        _, st = _col(doc, "booster", "speed_status")
        m = _ev(doc, "meco", "booster")
        mt = m["t"]
        last = max(ti for ti, x, s in zip(t, v, st) if x is not None and s == "read" and ti <= mt + 30)
        ends.append(f"T+{last}")
        mecos.append(f"T+{mt:g}")
    return f"Flights 13, 14 and 15: {_join(ends)} for MECO at {_join(mecos)}"


def sep_gap(root):
    out = []
    for n in ("f9b", "ng25"):
        e = _ev(_tel(root, n), "stage_sep", "stage2", True)
        m = re.search(r"T\+(\d+)\.\.(\d+)", e["reason"]) if e else None
        out.append(f"{n} T+{int(m.group(1)) + 1} to T+{int(m.group(2)) - 1}, read again from T+{m.group(2)}"
                   if m else f"{n} not withheld for a gap")
    return "; ".join(out)


def nrol_gap(root):
    e = _ev(_tel(root, "nrol"), "meco", "stage1", True)
    m = re.search(r"T\+(\d+)\.\.(\d+)", e["reason"]) if e else None
    return (f"no read speed from T+{int(m.group(1)) + 1} to T+{int(m.group(2)) - 1}" if m
            else "MECO not withheld for a gap")


# round 21 (R20 F9): baseline times in the frozen thresholds file that the current outputs no
# longer report as the same exact time
EV_WORDS = {"meco": "MECO", "seco": "SECO", "ses1": "SES-1", "stage_sep": "stage separation",
            "boostback_start": "boostback start", "boostback_end": "boostback end",
            "peak_speed": "peak speed", "apogee": "apogee", "max_q": "Max Q"}


def _frozen_vs_now(root):
    th = json.loads(Path(root, "data", "anomaly_thresholds.json").read_text(encoding="utf-8"))
    gone, moved = [], []
    for fam in sorted(th["families"]):
        for k, st in sorted(th["families"][fam]["event_stats"].items()):
            key, veh = k.split("|")
            for n, t in zip(st["names"], st["times"]):
                cur = [e for e in _tel(root, n)["events"] if e["key"] == key and e.get("vehicle") == veh]
                if not cur:
                    gone.append((n, key, veh, t))
                elif abs(float(cur[0]["t"]) - float(t)) > 0.5:
                    moved.append((n, key, veh, t, float(cur[0]["t"]), cur[0].get("bound") == "lower"))
    return gone, moved


def frozen_stale(root):
    gone, moved = _frozen_vs_now(root)
    g = [f"{n} {EV_WORDS.get(k, k)} ({_ts(t)})" for n, k, v, t in gone]
    m = [f"{n} {v} {EV_WORDS.get(k, k)} ({_ts(t)}, now {'a lower bound at ' if b else ''}{_ts(c)})"
         for n, k, v, t, c, b in moved]
    out = f"{len(g)} of its baseline times are events that the current pipeline withholds: {_join(g)}"
    if m:
        out += f". {len(m)} more have moved since it was frozen: {_join(m)}"
    return out


def ng25_frozen_cells(root):
    """round 21 (R20 F8): what the current CSV holds for ng25 stage 2 accel and proper g, T+517 to 519."""
    import csv
    rows = [r for r in csv.DictReader(Path(root, "runs", "ng25", "telemetry.csv").open(encoding="utf-8"))
            if r["vehicle"] == "stage2" and 517 <= float(r["t"]) <= 519]
    vals = [r[c] for r in rows for c in ("accel_g", "proper_g")]
    if rows and all(v == "" for v in vals):
        return f"the current CSV leaves those {len(vals)} cells empty (speed status {_join(sorted({r['speed_status'] for r in rows}))})"
    return "the current CSV has accel " + ", ".join(r["accel_g"] or "empty" for r in rows) + \
        " and proper g " + ", ".join(r["proper_g"] or "empty" for r in rows) + " g there"


def _chart_pixels(root):
    import matplotlib.image as mpimg
    import numpy as np
    out = {}
    for n in RUN_NAMES:
        a = np.asarray(mpimg.imread(str(Path(root, "runs", n, "chart.png"))), dtype=float)
        out[n] = a[..., :3] if a.ndim == 3 else np.repeat(a[..., None], 3, axis=2)   # round 23: colour
    return out


def chart_gap(root):
    """round 21 (R20 F2): how far apart the committed charts are, in the measure --check
    --chart-tolerance uses (mean absolute difference of 10 x 10 pixel block means per colour channel,
    round 23), and how much ink each has."""
    import numpy as np
    px = _chart_pixels(root)

    def thumb(a, f=10):
        h, w = a.shape[:2]
        return a[:h // f * f, :w // f * f].reshape(h // f, f, w // f, f, *a.shape[2:]).mean(axis=(1, 3))

    def ink(a):
        a = a.mean(axis=2)
        vals, counts = np.unique(np.round(a, 2), return_counts=True)
        return float((np.abs(a - vals[counts.argmax()]) > 0.1).mean())

    th = {n: thumb(a) for n, a in px.items()}
    pairs = [(float(np.abs(th[a] - th[b]).mean()), a, b) for i, a in enumerate(RUN_NAMES)
             for b in RUN_NAMES[i + 1:] if th[a].shape == th[b].shape]
    d, a, b = min(pairs)
    inks = [100 * ink(x) for x in px.values()]
    # round 29 (critic 6 L5): "or more" needs the closest distance rounded DOWN (0.0105 is 0.010)
    d = math.floor(d * 1000 + 1e-9) / 1000
    return (f"differ from each other by {d:.3f} or more (closest pair: {a} and {b}); they have "
            f"{min(inks):.1f} to {max(inks):.1f} percent of pixels off the background")


RENDER.update({
    "model_span": model_span, "model_span_s": model_span_s, "test_count": test_count,
    "mut_cases": mut_cases, "mut_current": mut_current, "mut_gate": mut_gate, "mut_survivors": mut_survivors,
    "mutant_lists": mutant_lists, "holdout_n": holdout_n, "holdout_row": holdout_row,
    "holdout_wrong": holdout_wrong, "loo_count": loo_count, "loo_detail": loo_detail,
    "u432_peak": u432_peak, "ss15_shift": ss15_shift, "ss14_count": ss14_count, "ss14_seco": ss14_seco,
    "ss14_maxq_sep": ss14_maxq_sep, "ss14_profiles": ss14_profiles, "ss14_not_compared": ss14_not_compared,
    "alt_shift": alt_shift, "maxq_callouts": maxq_callouts, "maxq_late": maxq_late, "f627_meco": f627_meco,
    "dual_speed": dual_speed, "maxq_interp": maxq_interp, "frozen_falcon": frozen_falcon,
    "stage2_peak_bounds": stage2_peak_bounds, "f9b_apogee": f9b_apogee, "f9b_seco_speeds": f9b_seco_speeds,
    "end_apogees": end_apogees, "stage1_peaks": stage1_peaks, "f9b_plateau": f9b_plateau,
    "booster_end": booster_end, "sep_gap": sep_gap, "nrol_gap": nrol_gap,
    "frozen_stale": frozen_stale, "ng25_frozen_cells": ng25_frozen_cells,
    "chart_gap": chart_gap, "maxq_half": maxq_half,
})


# Round 26 (cold critic 3 M2): the Max Q window is the contiguous run of samples around the peak; name
# the samples that are within 1 percent of the peak but outside that run (q dips below 99 percent between).
def _maxq_usable(v, i):
    return (v["q_kpa"][i] is not None and 0 <= v["t"][i] <= 150
            and v["speed_status"][i] in ("read", "filled") and v["alt_status"][i] in ("read", "filled"))


def maxq_outside(root):
    hits, far = [], 0
    for n in RUN_NAMES:
        doc = _tel(root, n)
        e = next((x for x in doc["events"] if x["key"] == "max_q"), None)
        if not e or not e.get("window"):
            continue
        v = doc["vehicles"][e["vehicle"]]
        a, b = e["window"]
        out = [v["t"][i] for i in range(len(v["t"]))
               if _maxq_usable(v, i) and v["q_kpa"][i] >= 0.99 * e["value"] and not a <= v["t"][i] <= b]
        if out:
            hits.append(f"{n} {_join([_ts(t) for t in out])}")
            far = max([far] + [a - t if t < a else t - b for t in out])
    if not hits:
        return "No usable sample outside a window is within 1 percent of the peak on the committed runs"
    return (f"On the committed runs, {_join(hits)} are also within 1 percent of the peak but outside the window, "
            f"up to {far:g} s from it, because q dips below 99 percent between them and the peak; a rule that "
            f"kept every sample within 1 percent would move those Max Q times")


# Round 26 (cold critic 3 M3): the stage 1 apogee plateau lengths are measured, not typed.
def apogee_plateau(root):
    lens = {}
    for n in FALCON:
        doc = _tel(root, n)
        v = doc["vehicles"]["stage1"]
        read = [(t, a) for t, a, s in zip(v["t"], v["alt_km"], v["alt_status"]) if s == "read" and a is not None]
        top = max(a for _, a in read)
        ts = [t for t, a in read if a == top]
        if ts[-1] - ts[0] + 1 != len(ts):
            raise ProseMismatch(f"{n}: the read samples at the top whole km are not one run")
        lens[n] = len(ts)
    lo, hi = min(lens.values()), max(lens.values())
    return (f"{lo:g} to {hi:g} s (read samples at the highest whole km: "
            f"{_join([f'{n} {k:g}' for n, k in lens.items()])} s); half a plateau is "
            f"{lo / 2:g} to {hi / 2:g} s")


RENDER.update({"maxq_outside": maxq_outside, "apogee_plateau": apogee_plateau})


# Round 27 (cold critic 4 L4): clock spans and the booster tail after MECO come from the runs.
def _none_runs(doc, vehicle, name):
    """Contiguous runs (t0, t1) of samples whose column `name` is null (1 s steps)."""
    t, x = _col(doc, vehicle, name)
    out = []
    for ti, xi in zip(t, x):
        if xi is None:
            if out and ti - out[-1][1] <= 1:
                out[-1][1] = ti
            else:
                out.append([ti, ti])
    return [tuple(r) for r in out]


def sep_gaps(root):
    """The first stage 2 gap without read speed on f9b and ng25, as clock spans."""
    parts = []
    for n in ("f9b", "ng25"):
        runs = _none_runs(_tel(root, n), "stage2", "speed_kmh")
        if not runs:
            raise ProseMismatch(f"{n}: stage 2 has no gap without read speed")
        parts.append(_span(*runs[0]))
    return " and ".join(parts)


def sep_gaps_s(root):
    parts = []
    for n in ("f9b", "ng25"):
        a, b = _none_runs(_tel(root, n), "stage2", "speed_kmh")[0]
        parts.append(f"T+{a:g} to T+{b:g}")
    return " and ".join(parts)


def booster_tail(root):
    """Seconds from the Starship booster MECO (exact or lower bound) to its last read speed before
    the first gap after it."""
    tails = {}
    for n in STARSHIP:
        doc = _tel(root, n)
        e = _ev(doc, "meco", "booster") or _ev(doc, "meco", "booster", withheld=True)
        if e is None or e.get("t") is None:
            raise ProseMismatch(f"{n}: no booster MECO time")
        t, x = _col(doc, "booster", "speed_kmh")
        after = [ti for ti, xi in zip(t, x) if ti > e["t"] and xi is None]
        if not after:
            raise ProseMismatch(f"{n}: booster speed has no gap after MECO")
        last = max(ti for ti, xi in zip(t, x) if ti < after[0] and xi is not None)
        tails[n] = last - e["t"]
    vals = sorted(set(tails.values()))
    span = f"{vals[0]:g} s" if len(vals) == 1 else f"{vals[0]:g} to {vals[-1]:g} s"
    every = " on every run" if len(vals) == 1 else ""
    return f"{span} after MECO{every} ({_join([f'{n} {k:g} s' for n, k in tails.items()])})"


RENDER.update({"sep_gaps": sep_gaps, "sep_gaps_s": sep_gaps_s, "booster_tail": booster_tail})


def eo_runs(root):
    """Round 28 (critic 5 L3): where the engine-out and throttle-bucket checks run. A run counts as
    assessed when any engine-out item was assessed; as "no overlay G" when every item says so."""
    import sys
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from flightreplay.insights.engine import NO_G_REASON
    yes, no = [], []
    for n, doc in _runs(root).items():
        ei = doc.get("engine_inferred") or {}
        items = list(ei.get("engine_out_candidates") or []) + [ei.get("throttle_bucket") or {}]
        st = [x.get("status") for x in items]
        if any(s == "assessed" for s in st):
            yes.append(n)
        elif st and all(s == NO_G_REASON for s in st):
            no.append(n)
        else:
            raise ProseMismatch(f"{n}: engine checks neither assessed nor 'no overlay G' ({st})")
    if not yes or not no:
        raise ProseMismatch("expected runs on both sides")
    return f"they run on {_join(yes)}, and on {_join(no)} they report \"no overlay G on this vehicle\""


RENDER.update({"eo_runs": eo_runs})
