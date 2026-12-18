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


def note(n, key, d, fam, p=None):
    if d and key == "stage_sep" and fam == "falcon":
        return "flightreplay value is the overlay switch to the stage 2 view, which comes after separation"
    if d and key == "ses1" and "ignition may be earlier" in d.get("method", ""):
        return "derived time is when stage 2 data starts (overlay switch); ignition may be earlier, so this is an upper bound"
    if n == "ss14" and key == "seco" and d and p:
        # round 20 (R19-1): the difference and the planned time come from the files, not a literal
        # round 27 (critic 4 M1): the cutoff is inferred from the speed trend, not measured
        how = ("inferred cutoff (from the speed trend)" if str(d.get("basis", "")).startswith("inferred")
               else "measured cutoff")
        return (f"Flight 14: {how} is {round(d['t'] - p[0])} s later than the planned "
                f"{fmt(p[0])} in the archived SpaceX timeline (crosscheck/spacex/ss14.json); the "
                "cause is not in this repo")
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


def build():
    """The check's document: {"rows", "sources", "skipped_no_run"} (round 20: testable without writing)."""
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
            # round 20 (R19-2): a lower bound is "at or after" its time; it gets no difference from
            # the plan or the callout, because that difference would read as an agreement
            bound = d.get("bound") if d else None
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
            exact = d is not None and bound is None
            rows.append({"launch": n, "event": key, "derived_t": dt, "derived_bound": bound,
                         "derived_basis": d.get("basis") if d else None,
                         "spacex_t": p[0] if p else None, "spacex_text": p[1] if p else None,
                         "callout_t": c["mission_t"] if c else None,
                         "derived_minus_spacex_s": (dt - p[0]) if (exact and p) else None,
                         "derived_minus_callout_s": round(dt - c["mission_t"], 1) if (exact and c) else None,
                         **extra, "note": note(n, key, d, fam, p)})
    return {"rows": rows, "sources": sources, "skipped_no_run": skipped}


def main():
    doc = build()
    rows, skipped = doc["rows"], doc["skipped_no_run"]
    json.dump(doc, open(os.path.join(ROOT, "crosscheck", "timeline_check.json"), "w"), indent=1)
    print(f"{'launch':6s} {'event':16s} {'derived':>8s} {'SpaceX':>8s} {'callout':>8s} {'d-SpX':>6s} {'d-call':>6s}")
    for r in rows:
        print(f"{r['launch']:6s} {r['event']:16s} {fmt(r['derived_t']):>8s} {fmt(r['spacex_t']):>8s} {fmt(r['callout_t']):>8s} "
              f"{'' if r['derived_minus_spacex_s'] is None else r['derived_minus_spacex_s']:>6} {'' if r['derived_minus_callout_s'] is None else r['derived_minus_callout_s']:>6} {r.get('q_at_spacex_t_pct_of_peak', '')}{('G<1 at ' + fmt(r['overlay_g_below_1_t'])) if r.get('overlay_g_below_1_t') else ''} {r['note']}")
    if skipped:
        print("skipped (no run):", ", ".join(skipped))
    return rows


if __name__ == "__main__":
    main()
