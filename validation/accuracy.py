"""Reading accuracy of the shipped pipeline against independent truth.

Truth (data/truth/<launch>_truth<tag>.json) is a transcription of randomly sampled strips by the
vision model claude-fable-5-2, which saw only the strip image. The AI director spot-checked 36
strips by eye; no human checked the truth. Sets: "" development (reader and cleaning tuned on it),
"_holdout" reader holdout and "_gen" new launch, reader frozen (both in-sample for the cleaning),
"_r1" true holdout (drawn after the cleaning was frozen; out of sample for both).

  raw      per slot string (L1, L2, R1, R2) from runs/<launch>/readings.csv, before any time base
           filtering: raw_correct (equal after stripping spaces), raw_wrong, raw_unread.
  cleaned  per vehicle value from telemetry.csv, by final status: read_correct / read_wrong (a read
           must equal truth exactly), filled_correct / filled_wrong, removed (any other final status:
           frozen, recovering, model, dropped or missing; not scored. Round 24 (R23 L3): frozen,
           recovering and model values stay in telemetry.csv under that status, so "removed"
           means not scored as a reading, not gone from the output).
  Fill tolerance: a filled value is correct if within max(1 percent of truth, one display step) of
  truth; one display step is 1 km/h for speed, 1 km for altitude of 100 km or more, else 0.1 km.
  g        Falcon stage 1 G-force (truth R1 not an integer, before stage 2 appears) against g_overlay.
Usage: python validation/accuracy.py [--runs DIR] [--out FILE] [--sets TAG,...]   ("dev" = tag "")
"""
import argparse, json, os, re, sys
import numpy as np, pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SET_NAME = {"": "development", "_holdout": "reader holdout", "_gen": "new launch, reader frozen", "_r1": "true holdout"}
SLOTS = ("L1", "L2", "R1", "R2")
ACCEPT_SCORE = 0.80
FILL_TOLERANCE = ("a filled value counts as correct if it is within max(1 percent of truth, one display step) of truth; "
                  "one display step is 1 km/h for speed, 1 km for altitude of 100 km or more, 0.1 km below that")
CLS = ("read_correct", "read_wrong", "filled_correct", "filled_wrong", "removed")
CCOLS = ["launch", "set", "video_t", "t", "vehicle", "field", "truth", "raw", "final", "status", "raw_ok", "result", "cls",
         "timebase_excluded"]
RCOLS = ["launch", "set", "video_t", "slot", "truth", "read", "score", "result", "timebase_excluded"]
COLS = {"speed": ("speed_kmh", "speed_kmh_raw", "speed_status"), "alt": ("alt_km", "alt_km_raw", "alt_status"),
        "g": ("g_overlay", "g_overlay", "g_status")}


def fill_ok(truth, value, step):
    """A filled value is correct within max(1 percent of truth, one display step) of truth."""
    return abs(value - truth) <= max(0.01 * abs(truth), step)


def truth_path(name, tag):
    return os.path.join(ROOT, "data", "truth", f"{name}_truth{tag}.json")


def tables():
    cfg = json.load(open(os.path.join(ROOT, "data", "launches.json")))
    fam, sets = {}, {}
    for n, c in cfg.items():
        if n.startswith("_") or not isinstance(c, dict):
            continue
        fam[n] = c.get("family") or ("starship" if "Starship" in c.get("title", "") else "falcon")
        sets[n] = list(c["truth_sets"]) if "truth_sets" in c else [t for t in SET_NAME if os.path.exists(truth_path(n, t))]
    return fam, sets


LAUNCHES, SETS = tables()


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return np.nan


def is_int(x):
    return isinstance(x, str) and x.strip().isdigit()


def _txt(x):
    return "" if x is None else "".join(str(x).split())


def _flag(x):
    return str(x).strip().lower() not in ("false", "0")


def assign(family, s):
    """List of (vehicle, field, value) from one truth strip, by layout."""
    L1, L2, R1, R2 = (None if s.get(k) in (None, "") else str(s.get(k)) for k in SLOTS)
    out = []
    if family == "falcon":
        if L1 and L2 and num(L1) > 12000 and not (R1 and R2 and is_int(R1)):
            # director edit (round 1): after SECO the NG-25 overlay shows stage 2 alone on the left
            # (G on the right); no first stage reaches 12,000 km/h, so this pair is stage 2
            out += [("stage2", "speed", num(L1)), ("stage2", "alt", num(L2))]
        elif L1 and L2:
            out += [("stage1", "speed", num(L1)), ("stage1", "alt", num(L2))]
            if R1 and R2 and is_int(R1):
                out += [("stage2", "speed", num(R1)), ("stage2", "alt", num(R2))]
        elif L1 and R1 and not L2 and not R2:          # end-of-webcast centred layout: stage 2
            out += [("stage2", "speed", num(L1)), ("stage2", "alt", num(R1))]
        elif R1 and R2 and is_int(R1):
            out += [("stage2", "speed", num(R1)), ("stage2", "alt", num(R2))]
    else:
        if R1 and not L1 and not L2:                    # stack on the right
            out += [("ship", "speed", num(R1))] + ([("ship", "alt", num(R2))] if R2 else [])
        elif R1 and (L1 or L2):                         # ship speed right, booster left
            out += [("ship", "speed", num(R1))]
            if L1:
                out += [("booster", "speed", num(L1))]
            if L2:
                out += [("booster", "alt", num(L2))]
        elif L1 and not R1:                             # one vehicle on the left
            veh = "ship" if num(L1) > 9000 else "booster"
            out += [(veh, "speed", num(L1))] + ([(veh, "alt", num(L2))] if L2 else [])
    return [o for o in out if np.isfinite(o[2])]


def g_items(family, s):
    """Falcon stage 1 G-force: stage 1 layout with a non-integer R1 (caller checks 'before stage 2')."""
    L1, L2, R1 = (None if s.get(k) in (None, "") else str(s.get(k)) for k in ("L1", "L2", "R1"))
    if family == "falcon" and L1 and L2 and R1 and not is_int(R1) and np.isfinite(num(R1)):
        return [("stage1", "g", num(R1))]
    return []


def mission_t(meta, vt):
    for s in (meta.get("timebase") or {}).get("segments") or []:
        if s["t0"] <= vt <= s["t1"]:
            return int(round(vt - s["offset"]))
    return int(round(vt - meta["clock_offset_s"]))


_CLOCK = re.compile(r"T([+-])(?:(\d+):)?(\d+):(\d\d)")
TIME_CHECK_MAX_OFF = 0.10    # at most this share of strips may differ from the truth clock


def clock_seconds(text):
    """Signed mission seconds from a truth clock like 'T+00:01:23' or 'T-00:00:05'; None if unreadable."""
    m = _CLOCK.fullmatch("".join(str(text).split())) if text is not None else None
    if not m:
        return None
    s = int(m.group(2) or 0) * 3600 + int(m.group(3)) * 60 + int(m.group(4))
    return -s if m.group(1) == "-" else s


def time_check(meta, truth):
    """Independent time check: d = mission_t(meta, video_t) - truth clock seconds over the truth
    strips with a T+ clock. Fails when the median of d is not 0, when more than 10 percent of the
    strips have d != 0, or when no strip has a T+ clock (nothing to check against)."""
    d = []
    for vt, s in truth.items():
        text = "".join(str((s or {}).get("clock") or "").split())
        c = clock_seconds(text)
        if c is None or not text.startswith("T+"):
            continue
        d.append(mission_t(meta, int(vt)) - c)
    if not d:
        return {"n": 0, "median_s": None, "n_off": 0, "max_abs_s": None, "ok": False}
    d = np.asarray(d, float)
    med, n_off = float(np.median(d)), int((d != 0).sum())
    return {"n": int(len(d)), "median_s": med, "n_off": n_off, "max_abs_s": int(np.abs(d).max()),
            "ok": bool(med == 0 and n_off <= TIME_CHECK_MAX_OFF * len(d))}


def _truth(name, tag):
    return {int(k): v for k, v in json.load(open(truth_path(name, tag)))["truth"].items()}


def _tags(name, sets):
    return [t for t in SETS.get(name, []) if sets is None or t in sets]


def _readings(run_dir):
    p = os.path.join(run_dir, "readings.csv")
    if not os.path.exists(p):
        return None
    d = pd.read_csv(p, dtype=str, keep_default_na=False)
    return {int(float(r["t"])): r for r in d.to_dict("records")}


def _excluded(r):
    """True if the time base rejected this strip (clock_ok False, or tb_reason not 'ok' when present)."""
    if r is None:
        return False
    return (not _flag(r.get("clock_ok", "True"))) or ("tb_reason" in r and str(r["tb_reason"]).strip() != "ok")


def evaluate_raw(name, run_dir=None, sets=None):
    """One row per truth slot string, compared with readings.csv at the same video t."""
    run_dir = run_dir or os.path.join(ROOT, "runs", name)
    rd = _readings(run_dir)
    if rd is None:
        raise FileNotFoundError(os.path.join(run_dir, "readings.csv"))
    rows = []
    for tag in _tags(name, sets):
        for vt, s in _truth(name, tag).items():
            r = rd.get(vt)
            for k in SLOTS:
                tv = _txt(s.get(k))
                if not tv:
                    continue
                txt = _txt(r.get(k)) if r is not None and _flag(r.get(k + "_present", "True")) else ""
                res = "raw_unread" if not txt else ("raw_correct" if txt == tv else "raw_wrong")
                rows.append(dict(launch=name, set=SET_NAME[tag], video_t=vt, slot=k, truth=tv, read=txt,
                                 score=num(r.get(k + "_score")) if r is not None else np.nan, result=res,
                                 timebase_excluded=_excluded(r)))
    return rows


def evaluate(name, run_dir=None, sets=None, g=False):
    """Cleaned accuracy rows (speed, altitude) for one launch; g=True returns the G-force rows instead."""
    fam = LAUNCHES[name]
    run_dir = run_dir or os.path.join(ROOT, "runs", name)
    meta = json.load(open(os.path.join(run_dir, "telemetry.json")))["meta"]
    tel = pd.read_csv(os.path.join(run_dir, "telemetry.csv"))
    idx = {(v, int(t)): r for v, t, r in zip(tel.vehicle, tel.t, tel.to_dict("records"))}
    rd = _readings(run_dir) or {}
    t_s2 = min((vt for tag in SETS[name] for vt, s in _truth(name, tag).items()
                if any(o[0] == "stage2" for o in assign(fam, s))), default=float("inf"))
    rows = []
    for tag in _tags(name, sets):
        for vt, s in _truth(name, tag).items():
            mt = mission_t(meta, vt)
            if mt < 0:
                continue
            items = (g_items(fam, s) if vt < t_s2 else []) if g else assign(fam, s)
            for veh, field, tv in items:
                col, rawcol, stcol = COLS[field]
                r = idx.get((veh, mt))
                val, raw = (num(r.get(col)), num(r.get(rawcol))) if r else (np.nan, np.nan)
                st = r.get(stcol) if r else "no_row"
                if not isinstance(st, str):           # g_status missing in old runs
                    st = ("read" if np.isfinite(val) else "absent") if field == "g" else "no_status"
                step = 1.0 if (field == "speed" or tv >= 100) else 0.1
                if st == "read":
                    cls = "read_correct" if abs(val - tv) < 1e-6 else "read_wrong"
                elif st == "filled" and field != "g":
                    cls = "filled_correct" if fill_ok(tv, val, step) else "filled_wrong"
                else:
                    cls = "removed"
                rows.append(dict(launch=name, set=SET_NAME[tag], video_t=vt, t=mt, vehicle=veh, field=field, truth=tv,
                                 raw=raw, final=val, status=st, raw_ok=bool(np.isfinite(raw) and abs(raw - tv) < 1e-6),
                                 result=cls.split("_")[-1], cls=cls, timebase_excluded=_excluded(rd.get(vt))))
    return rows


def _summ(c, r, g):
    cnt = lambda d, col, k: int((d[col] == k).sum())
    w = r[r.result == "raw_wrong"]
    ex = r[r.timebase_excluded.astype(bool)]
    out = {"raw_slots": len(r), **{k: cnt(r, "result", k) for k in ("raw_correct", "raw_wrong", "raw_unread")},
           "raw_wrong_accepted_080": int((w.score.astype(float) >= ACCEPT_SCORE).sum()),
           "values": len(c), **{k: cnt(c, "cls", k) for k in CLS},
           # truth strips (with at least one truth slot string) that the time base rejected
           "timebase_excluded": int(len(ex[["launch", "set", "video_t"]].drop_duplicates())),
           "g": {"values": len(g), **{k: cnt(g, "cls", k) for k in ("read_correct", "read_wrong", "removed")}}}
    return out


def _recs(d):
    return json.loads(d.to_json(orient="records"))


def score(runs_dir=None, sets=None, launches=None):
    """Score every launch that has a run in runs_dir. Returns (summary dict, cleaned df, raw df, g df)."""
    runs_dir = runs_dir or os.path.join(ROOT, "runs")
    C, R, G, skipped, tc = [], [], [], [], {}
    for name in (launches or LAUNCHES):
        if not _tags(name, sets):
            continue
        rd = os.path.join(runs_dir, name)
        if not os.path.exists(os.path.join(rd, "telemetry.json")):
            skipped.append(name)
            continue
        meta = json.load(open(os.path.join(rd, "telemetry.json")))["meta"]
        for tag in _tags(name, sets):
            tc[f"{name}/{SET_NAME[tag]}"] = time_check(meta, _truth(name, tag))
        C += evaluate(name, rd, sets)
        R += evaluate_raw(name, rd, sets)
        G += evaluate(name, rd, sets, g=True)
    c, r, g = pd.DataFrame(C, columns=CCOLS), pd.DataFrame(R, columns=RCOLS), pd.DataFrame(G, columns=CCOLS)
    by_launch, by_set = {}, {}
    for name in LAUNCHES:
        for lab in SET_NAME.values():
            sel = [d[(d.launch == name) & (d.set == lab)] for d in (c, r, g)]
            key = f"{name}/{lab}"
            if len(sel[0]) or len(sel[1]) or key in tc:
                by_launch[key] = _summ(*sel)
                if key in tc:
                    by_launch[key]["time_check"] = tc[key]
    for lab in SET_NAME.values():
        sel = [d[d.set == lab] for d in (c, r, g)]
        if len(sel[0]) or len(sel[1]):
            by_set[lab] = _summ(*sel)
    total = _summ(c, r, g)
    total["time_check_failed"] = [k for k, v in tc.items() if not v["ok"]]
    total["time_check_ok"] = not total["time_check_failed"]
    out = {"runs_dir": os.path.relpath(runs_dir, ROOT), "by_launch": by_launch, "by_set": by_set, "total": total,
           "raw_wrong_rows": _recs(r[r.result == "raw_wrong"][["launch", "set", "video_t", "slot", "truth", "read", "score"]]),
           "wrong_rows": _recs(c[c.result == "wrong"]), "removed_rows": _recs(c[c.result == "removed"]),
           "g_wrong_rows": _recs(g[g.result == "wrong"]), "fill_tolerance": FILL_TOLERANCE,
           "accept_score": ACCEPT_SCORE, "skipped_launches": skipped}
    return out, c, r, g


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default=os.path.join(ROOT, "runs"))
    ap.add_argument("--out", default=os.path.join(ROOT, "validation", "results", "accuracy.json"))
    ap.add_argument("--sets", default=None, help='comma separated tags, e.g. "_r1" or "dev,_holdout"')
    a = ap.parse_args(argv)
    sets = None if a.sets is None else ["" if s in ("dev", "development") else s for s in a.sets.split(",")]
    out, c, r, g = score(os.path.abspath(a.runs), sets)
    od, stem = os.path.dirname(os.path.abspath(a.out)), os.path.splitext(os.path.basename(a.out))[0]
    os.makedirs(od, exist_ok=True)
    pd.concat([c, g]).to_csv(os.path.join(od, stem + "_rows.csv"), index=False)
    r.to_csv(os.path.join(od, "raw_rows.csv" if stem == "accuracy" else stem + "_raw_rows.csv"), index=False)
    json.dump(out, open(a.out, "w"), indent=1)
    for k, v in list(out["by_launch"].items()) + [("TOTAL", out["total"])]:
        print(f"{k:34s} raw {v['raw_correct']}/{v['raw_slots']} wrong {v['raw_wrong']} (score>=0.80: {v['raw_wrong_accepted_080']}) "
              f"unread {v['raw_unread']} | values {v['values']} read ok {v['read_correct']} wrong {v['read_wrong']} "
              f"filled ok {v['filled_correct']} wrong {v['filled_wrong']} removed {v['removed']} tb-excluded {v['timebase_excluded']} | g {v['g']}")
    for x in out["raw_wrong_rows"]:
        print("   raw_wrong", x["launch"], x["set"], "video t", x["video_t"], x["slot"], "truth", x["truth"], "read", x["read"], "score", x["score"])
    for x in out["wrong_rows"] + out["removed_rows"]:
        print("  ", x["cls"], x["launch"], x["vehicle"], x["field"], "T+", x["t"], "truth", x["truth"], "raw", x["raw"], "final", x["final"], x["status"])
    if out["skipped_launches"]:
        print("WARNING: no run for", out["skipped_launches"], file=sys.stderr)
    for k in out["total"]["time_check_failed"]:
        v = out["by_launch"][k]["time_check"]
        print(f"TIME CHECK FAILED {k}: mission time minus truth clock has median {v['median_s']} s, "
              f"{v['n_off']} of {v['n']} strips off, max {v['max_abs_s']} s", file=sys.stderr)
    return 0 if out["total"]["time_check_ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
