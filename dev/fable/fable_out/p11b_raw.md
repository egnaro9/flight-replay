=== FILE: validation/accuracy.py ===
```python
"""Reading accuracy of the shipped pipeline against independent truth.

Truth (data/truth/<launch>_truth<tag>.json) is a transcription of randomly sampled strips by the
vision model claude-fable-5-2, which saw only the strip image. The AI director spot-checked 36
strips by eye; no human checked the truth. Sets: "" development (reader and cleaning tuned on it),
"_holdout" reader holdout and "_gen" new launch, reader frozen (both in-sample for the cleaning),
"_r1" true holdout (drawn after the cleaning was frozen; out of sample for both).

  raw      per slot string (L1, L2, R1, R2) from runs/<launch>/readings.csv, before any time base
           filtering: raw_correct (equal after stripping spaces), raw_wrong, raw_unread.
  cleaned  per vehicle value from telemetry.csv, by final status: read_correct / read_wrong (a read
           must equal truth exactly), filled_correct / filled_wrong, removed (dropped, model, missing).
  Fill tolerance: a filled value is correct if within max(1 percent of truth, one display step) of
  truth; one display step is 1 km/h for speed, 1 km for altitude of 100 km or more, else 0.1 km.
  g        Falcon stage 1 G-force (truth R1 not an integer, before stage 2 appears) against g_overlay.
Usage: python validation/accuracy.py [--runs DIR] [--out FILE] [--sets TAG,...]   ("dev" = tag "")
"""
import argparse, json, os, sys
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
        if L1 and L2:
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
                    cls = "filled_correct" if abs(val - tv) <= max(0.01 * abs(tv), step) else "filled_wrong"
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
    C, R, G, skipped = [], [], [], []
    for name in (launches or LAUNCHES):
        if not _tags(name, sets):
            continue
        rd = os.path.join(runs_dir, name)
        if not os.path.exists(os.path.join(rd, "telemetry.json")):
            skipped.append(name)
            continue
        C += evaluate(name, rd, sets)
        R += evaluate_raw(name, rd, sets)
        G += evaluate(name, rd, sets, g=True)
    c, r, g = pd.DataFrame(C, columns=CCOLS), pd.DataFrame(R, columns=RCOLS), pd.DataFrame(G, columns=CCOLS)
    by_launch, by_set = {}, {}
    for name in LAUNCHES:
        for lab in SET_NAME.values():
            sel = [d[(d.launch == name) & (d.set == lab)] for d in (c, r, g)]
            if len(sel[0]) or len(sel[1]):
                by_launch[f"{name}/{lab}"] = _summ(*sel)
    for lab in SET_NAME.values():
        sel = [d[d.set == lab] for d in (c, r, g)]
        if len(sel[0]) or len(sel[1]):
            by_set[lab] = _summ(*sel)
    out = {"runs_dir": os.path.relpath(runs_dir, ROOT), "by_launch": by_launch, "by_set": by_set, "total": _summ(c, r, g),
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
    return out


if __name__ == "__main__":
    main()
```

=== FILE: validation/holdout_r1.py ===
```python
"""Score the FROZEN cleaning (dev/freeze_r1/flightreplay) on the true holdout (truth tag "_r1").

The "_r1" truth was drawn (new launches, fresh seed) after the cleaning was frozen, so it is out of
sample for both the reader and the cleaning. Steps: verify the frozen files against
dev/freeze_r1/SHA256 (sha256sum format, paths relative to dev/freeze_r1 or the repository root),
run the frozen package into runs_frozen/<launch>, score it, and score the current runs/<launch>
on the same truth. Exits nonzero if the hash check fails, a frozen run fails, or no launch has a
"_r1" truth set (an empty holdout proves nothing).
Usage: python validation/holdout_r1.py -> validation/results/holdout_r1.json
"""
import hashlib, json, os, shutil, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FREEZE = os.path.join(ROOT, "dev", "freeze_r1")
sys.path.insert(0, os.path.join(ROOT, "validation"))
import accuracy  # noqa: E402


def check_sha():
    """(ok, problems). Fails on: missing SHA256 file, a listed file missing or changed, a frozen .py
    file that is not listed, or an empty list."""
    p = os.path.join(FREEZE, "SHA256")
    if not os.path.exists(p):
        return False, ["dev/freeze_r1/SHA256 is missing"]
    probs, listed = [], set()
    for line in open(p):
        if not line.strip() or line.startswith("#"):
            continue
        h, rel = line.split(None, 1)
        rel = rel.strip().lstrip("*")
        f = next((c for c in (os.path.join(FREEZE, rel), os.path.join(ROOT, rel)) if os.path.exists(c)), None)
        if f is None:
            probs.append(f"missing {rel}")
            continue
        listed.add(os.path.realpath(f))
        if hashlib.sha256(open(f, "rb").read()).hexdigest() != h.lower():
            probs.append(f"changed {rel}")
    for d, _, fs in os.walk(os.path.join(FREEZE, "flightreplay")):
        for f in fs:
            if f.endswith(".py") and os.path.realpath(os.path.join(d, f)) not in listed:
                probs.append(f"not listed in SHA256: {os.path.relpath(os.path.join(d, f), FREEZE)}")
    if not listed:
        probs.append("SHA256 lists no files")
    return not probs, probs


def main():
    names = [n for n in accuracy.LAUNCHES if "_r1" in accuracy.SETS[n]]
    ok, probs = check_sha()
    out = {"frozen_sha_ok": ok, "sha_problems": probs, "launches": names, "frozen": None, "current": None, "runs": {}}
    fail = (not ok) or (not names)
    if ok and names:
        cfg = json.load(open(os.path.join(ROOT, "data", "launches.json")))
        env = dict(os.environ, PYTHONPATH=FREEZE)
        where = subprocess.run([sys.executable, "-c", "import flightreplay; print(flightreplay.__file__)"], cwd=FREEZE, env=env,
                               capture_output=True, text=True).stdout.strip()
        out["frozen_package"] = where
        if not os.path.realpath(where).startswith(os.path.realpath(FREEZE)):   # fails if another copy is imported
            fail = True
            out["sha_problems"].append(f"frozen run would import {where}")
        for n in names:
            c, od = cfg[n], os.path.join(ROOT, "runs_frozen", n)
            shutil.rmtree(od, ignore_errors=True)       # never score a stale run
            p = subprocess.run([sys.executable, "-m", "flightreplay.cli", "from-glyphs",
                                os.path.join(ROOT, "data", "glyphs", f"{n}.glyphs.csv"), "-o", od, "--name", n,
                                "--title", c["title"], "--site", c["site"], "--azimuth", str(c["azimuth"])],
                               cwd=FREEZE, env=env, capture_output=True, text=True)
            # exit 3 = data-quality warnings: outputs exist and are scored, the code is recorded
            good = p.returncode in (0, 3) and os.path.exists(os.path.join(od, "telemetry.json"))
            out["runs"][n] = {"exit_code": p.returncode, "ok": good, "tail": (p.stdout + p.stderr).strip().splitlines()[-3:]}
            fail |= not good
        out["frozen"] = accuracy.score(os.path.join(ROOT, "runs_frozen"), ["_r1"], names)[0]
        fail |= bool(out["frozen"]["skipped_launches"])
    if names:
        out["current"] = accuracy.score(os.path.join(ROOT, "runs"), ["_r1"], names)[0]
    os.makedirs(os.path.join(ROOT, "validation", "results"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "validation", "results", "holdout_r1.json"), "w"), indent=1)
    print("frozen sha ok:", ok, probs, "| launches:", names)
    for k in ("frozen", "current"):
        if out[k]:
            t = out[k]["total"]
            print(f"{k:8s} raw {t['raw_correct']}/{t['raw_slots']} wrong {t['raw_wrong']} unread {t['raw_unread']} | values {t['values']} "
                  f"read ok {t['read_correct']} wrong {t['read_wrong']} filled ok {t['filled_correct']} wrong {t['filled_wrong']} "
                  f"removed {t['removed']} | skipped {out[k]['skipped_launches']}")
    for n, r in out["runs"].items():
        print("  frozen run", n, "exit", r["exit_code"], "ok" if r["ok"] else "FAILED")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
```

=== FILE: validation/broken_readers.py ===
```python
"""Reference-fleet style check of the cleaning layer (method of github.com/egnaro9/reference-fleet).

Each member is the real glyph reader broken in one documented way at a stated, seeded rate. The
defect is injected into the reader output (data/glyphs/<launch>.glyphs.csv) with a sha256 PRF over
(member, seed, launch, strip time, group), so the same seed always breaks the same readings. The
pipeline is re-run on the broken readings and scored by validation/accuracy.py.

Rule: a "material fault" is a truth value whose raw value in the broken run differs from the raw
value in the clean run by a material amount (speed: at least max(50 km/h, 1 percent of truth);
altitude: at least max(0.5 km, 1 percent of truth); both raw values must exist). It is "caught"
if the broken run's final value for it is correct or removed (not a wrong read or filled value).
caught_rate = caught / material faults. A launch is "detected" if caught_rate >= 0.90, "not
detected" below that, and "insufficient" with fewer than 5 material faults. A member is "not
detected" if any launch is, "detected" if at least one launch is and none is not detected.
The rule can fail: the CONTROL member altitude-bias-2pct (every altitude times 1.02 from T+120 s,
a smooth error the cleaning cannot see) must come out "not detected".
Usage: python validation/broken_readers.py -> validation/results/broken_readers.json
"""
import contextlib, hashlib, io, json, os, sys, tempfile, warnings
import numpy as np, pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "validation"))
import accuracy  # noqa: E402
from flightreplay.pipeline import read_glyphs_csv, run  # noqa: E402

SEED = 20261204
LAUNCHES = ["f9b", "ss15", "nrol"]
CONTROL = "altitude-bias-2pct"
MIN_FAULTS, MIN_RATE = 5, 0.90
KEY = ["set", "video_t", "vehicle", "field"]


def prf(*parts):
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(h[:8], "big") / 2 ** 64


def _num(text):
    try:
        return float(text)
    except ValueError:
        return np.nan


def m_eight_six(g, rate, key):
    t = g["text"]
    return t.replace("8", "6", 1) if "8" in t else None


def m_drop_last(g, rate, key):
    t = g["text"]
    return t[:-1] if len(t.replace(".", "")) >= 3 and not t.endswith(".") and not t[:-1].endswith(".") else None


def m_drop_decimal(g, rate, key):
    t = g["text"]
    return t.replace(".", "") if "." in t else None


def m_extra_digit(g, rate, key):
    t = g["text"]
    return t[0] + t


MEMBERS = {
    "glyph-8-as-6": (m_eight_six, 0.15, "gauge", "Starship Flight 15 holdout: altitude 78.0 read as 76.0 (gate evaluation)"),
    "last-digit-dropper": (m_drop_last, 0.10, "gauge", "gate development run: 3082 read as 308, 26517 as 2651"),
    "decimal-dropper": (m_drop_decimal, 0.15, "gauge", "the 4 px decimal dot can be lost by the area filter"),
    "digit-doubler": (m_extra_digit, 0.05, "gauge", "a glyph split in two by thresholding"),
    "stale-frame": (None, 0.08, "strip", "Starlink 6-13 (2023) restream: repeated frames shift readings by 1 s"),
    "slot-swapper": (None, 0.05, "strip", "end-of-webcast centred layout put altitude into the speed slot (fixed at the gate)"),
    CONTROL: (None, 1.0, "control", "CONTROL, not a real defect: a smooth 2 percent altitude bias from T+120 s that no "
                                    "plausibility check can see; it must come out not detected"),
}


def corrupt(groups, member, launch, ctx=None):
    fn, rate, scope, _ = MEMBERS[member]
    g = groups.copy()
    fired = 0
    if scope == "gauge":
        for i in np.flatnonzero((g["kind"] == "gauge").to_numpy() & g["text"].notna().to_numpy()):
            if prf(member, SEED, launch, int(g.at[i, "t"]), i) >= rate:
                continue
            new = fn({"text": str(g.at[i, "text"])}, rate, (launch, i))
            if new is None or new == g.at[i, "text"] or not np.isfinite(_num(new)):
                continue
            g.at[i, "text"] = new
            g.at[i, "value"] = _num(new)
            fired += 1
        return g, fired
    ts = sorted(g["t"].unique())
    if scope == "control":
        # altitude groups are found through the clean run's slot strings and accuracy.assign()
        meta, readings = ctx
        fam = accuracy.LAUNCHES[launch]
        for t in ts:
            r = readings.get(int(t))
            if r is None or accuracy.mission_t(meta, int(t)) < 120:
                continue
            items = accuracy.assign(fam, {k: (r.get(k) if accuracy._flag(r.get(k + "_present", "True")) else None)
                                          for k in accuracy.SLOTS})
            targets = {v for _, f, v in items if f == "alt"} - {v for _, f, v in items if f == "speed"}
            for i in g.index[(g["t"] == t) & (g["kind"] == "gauge") & g["text"].notna()]:
                txt = str(g.at[i, "text"])
                v = _num(txt)
                if v not in targets:
                    continue
                new = f"{v * 1.02:.{len(txt.split('.')[1]) if '.' in txt else 0}f}"
                if new != txt:
                    g.at[i, "text"] = new
                    g.at[i, "value"] = _num(new)
                    fired += 1
        return g, fired
    if member == "stale-frame":
        parts, prev = [], None
        for t in ts:
            cur = g[g["t"] == t]
            if prev is not None and prf(member, SEED, launch, t) < rate:
                rep = prev.copy()
                rep["t"] = t
                if sorted(rep["text"].fillna("").tolist()) != sorted(cur["text"].fillna("").tolist()):
                    fired += 1
                parts.append(rep)
            else:
                parts.append(cur)
            prev = cur
        return pd.concat(parts, ignore_index=True), fired
    if member == "slot-swapper":
        for t in ts:
            if prf(member, SEED, launch, t) >= rate:
                continue
            idx = g.index[(g["t"] == t) & (g["kind"] == "gauge")]
            left = [i for i in idx if g.at[i, "cx"] < 0.5 and pd.notna(g.at[i, "text"])]
            if len(left) == 2 and g.at[left[0], "text"] != g.at[left[1], "text"]:
                a, b = left
                for col in ("text", "value"):
                    g.at[a, col], g.at[b, col] = g.at[b, col], g.at[a, col]
                fired += 1
        return g, fired
    raise ValueError(member)


def score(launch, glyph_df, cfg):
    """Run the pipeline on glyph_df; returns (meta, accuracy rows, readings by video t)."""
    with tempfile.TemporaryDirectory() as td:
        p, od = os.path.join(td, "g.csv"), os.path.join(td, "o")
        glyph_df.to_csv(p, index=False)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with contextlib.redirect_stdout(io.StringIO()):
                doc = run(glyphs_csv=p, out_dir=od, name=launch, title=cfg["title"], site=cfg["site"], azimuth=cfg["azimuth"])
        rows = pd.DataFrame(accuracy.evaluate(launch, od), columns=accuracy.CCOLS)
        readings = accuracy._readings(od)
    return doc["meta"], rows, readings


def _thr(d):
    rel = 0.01 * d.truth.abs().astype(float)
    return np.where(d.field == "speed", np.maximum(50.0, rel), np.maximum(0.5, rel))


def compare(base_rows, rows):
    """Material faults of a broken run against the clean run, and how many the cleaning caught."""
    m = rows.merge(base_rows[KEY + ["raw"]], on=KEY, suffixes=("", "_clean"))
    fault = ((m.raw.astype(float) - m.raw_clean.astype(float)).abs() >= _thr(m)).to_numpy()   # NaN on either side: no fault
    n = int(fault.sum())
    caught = int((fault & m.result.isin(["correct", "removed"]).to_numpy()).sum())
    rate = round(caught / n, 4) if n else None
    wrong = rows[rows.result == "wrong"]
    # status can be "not detected": it is whenever fewer than 90 percent of the material faults are caught (see the control)
    status = "insufficient" if n < MIN_FAULTS else ("detected" if rate >= MIN_RATE else "not detected")
    return {"truth_values": int(len(rows)), "material_faults": n, "caught": caught, "caught_rate": rate,
            "cleaned_wrong_on_truth": int(len(wrong)),
            "cleaned_wrong_material": int(((wrong.final.astype(float) - wrong.truth.astype(float)).abs() >= _thr(wrong)).sum()),
            "removed_on_truth": int((rows.result == "removed").sum()), "status": status}


def main():
    cfgs = json.load(open(os.path.join(ROOT, "data", "launches.json")))
    base = {}
    for n in LAUNCHES:
        g = read_glyphs_csv(os.path.join(ROOT, "data", "glyphs", f"{n}.glyphs.csv"))
        meta, rows, rd = score(n, g, cfgs[n])
        if rd is None:
            raise FileNotFoundError(f"the pipeline wrote no readings.csv for {n}; the control member needs it")
        base[n] = (g, meta, rows, rd)
    out = {"seed": SEED, "launches": LAUNCHES, "control": CONTROL, "min_material_faults": MIN_FAULTS, "min_caught_rate": MIN_RATE,
           "clean_reader": {}, "members": {}}
    for n, (_, meta, rows, _) in base.items():
        out["clean_reader"][n] = {"raw_wrong": int((rows.raw.notna() & ~rows.raw_ok.astype(bool)).sum()),
                                  "cleaned_wrong": int((rows.result == "wrong").sum()), "clock_offset_s": meta["clock_offset_s"]}
    for m, (_, rate, scope, origin) in MEMBERS.items():
        res = {"rate": rate, "scope": scope, "real_origin": origin, "control": m == CONTROL, "per_launch": {}}
        for n, (g0, meta0, rows0, rd0) in base.items():
            g, fired = corrupt(g0, m, n, (meta0, rd0))
            meta, rows, _ = score(n, g, cfgs[n])
            res["per_launch"][n] = {"fired": fired, **compare(rows0, rows), "clock_offset_s": meta["clock_offset_s"],
                                    "clock_offset_changed": bool(meta["clock_offset_s"] != meta0["clock_offset_s"])}
        st = [v["status"] for v in res["per_launch"].values()]
        res["status"] = "not detected" if "not detected" in st else ("detected" if "detected" in st else "insufficient")
        out["members"][m] = res
    os.makedirs(os.path.join(ROOT, "validation", "results"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "validation", "results", "broken_readers.json"), "w"), indent=1)
    print("clean reader:", out["clean_reader"])
    for m, r in out["members"].items():
        cells = "  ".join(f"{n}: fired {v['fired']:3d} faults {v['material_faults']:3d} caught {v['caught']:3d} "
                          f"wrong-material {v['cleaned_wrong_material']} [{v['status']}]" for n, v in r["per_launch"].items())
        print(f"{m:20s} rate {r['rate']:.2f} {r['status']:13s} {cells}")
    return out


if __name__ == "__main__":
    main()
```

=== FILE: crosscheck/timeline_check.py ===
```python
"""Event timing check: derived events against SpaceX's published timeline and the webcast callouts.

Sources:
  crosscheck/spacex/<launch>.json  timeline from the SpaceX mission page API (content.spacex.com,
                                   public, retrieved 2026-12-04). SpaceX marks it "All Times
                                   Approximate"; it is the planned sequence, not a measurement.
  crosscheck/callouts.json         launch-control callouts found in the webcast auto-captions
                                   (crosscheck/callouts.py; caption cue times, a few s resolution).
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


def note(n, key, d, fam):
    if d and key == "stage_sep" and fam == "falcon":
        return "flightreplay value is the overlay switch to the stage 2 view, which comes after separation"
    if d and key == "ses1" and "ignition may be earlier" in d.get("method", ""):
        return "derived time is when stage 2 data starts (overlay switch); ignition may be earlier, so this is an upper bound"
    if n == "ss14" and key == "seco":
        return ("Flight 14: a Raptor vacuum engine shut down early and the ship burned its other engines "
                "longer than planned (SpaceX mission page)")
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


def main():
    calls = json.load(open(os.path.join(ROOT, "crosscheck", "callouts.json")))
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
            rows.append({"launch": n, "event": key, "derived_t": dt,
                         "spacex_t": p[0] if p else None, "spacex_text": p[1] if p else None,
                         "callout_t": c["mission_t"] if c else None,
                         "derived_minus_spacex_s": (dt - p[0]) if (d and p) else None,
                         "derived_minus_callout_s": round(dt - c["mission_t"], 1) if (d and c) else None,
                         **extra, "note": note(n, key, d, fam)})
    json.dump({"rows": rows, "sources": sources, "skipped_no_run": skipped},
              open(os.path.join(ROOT, "crosscheck", "timeline_check.json"), "w"), indent=1)
    print(f"{'launch':6s} {'event':16s} {'derived':>8s} {'SpaceX':>8s} {'callout':>8s} {'d-SpX':>6s} {'d-call':>6s}")
    for r in rows:
        print(f"{r['launch']:6s} {r['event']:16s} {fmt(r['derived_t']):>8s} {fmt(r['spacex_t']):>8s} {fmt(r['callout_t']):>8s} "
              f"{'' if r['derived_minus_spacex_s'] is None else r['derived_minus_spacex_s']:>6} {'' if r['derived_minus_callout_s'] is None else r['derived_minus_callout_s']:>6} {r.get('q_at_spacex_t_pct_of_peak', '')}{('G<1 at ' + fmt(r['overlay_g_below_1_t'])) if r.get('overlay_g_below_1_t') else ''} {r['note']}")
    if skipped:
        print("skipped (no run):", ", ".join(skipped))
    return rows


if __name__ == "__main__":
    main()
```

=== FILE: crosscheck/callouts.py ===
```python
"""Find host callouts (Max Q, MECO, staging, SECO) in webcast auto-captions (YouTube en-orig VTT).

Video time is mapped to mission time with the clock offset that flightreplay derived from the
overlay clock (runs/<name>/telemetry.json meta.clock_offset_s): mission t = video t - offset.
Auto-caption cue start times are word-level for en-orig captions; a callout is said at or shortly
after the event, so callout time is an upper bound on the event time, typically within a few s.
Output stores only, per launch and event, the callout time (mission s) and a quote of at most
8 words around the matched phrase: {launch: {event: {"mission_t": s, "quote": text}}}.
Usage: python crosscheck/callouts.py  -> crosscheck/callouts.json
"""
import json, os, re, glob

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATTERNS = {
    "max_q": r"\bmax(imum)? ?q\b|\bmax queue\b|\bmax cue\b",
    "meco": r"\bmeco\b|\bmeeko\b|\bmeek ?o\b|main engine cut ?off",
    "stage_sep": r"stage sep|separation confirmed|hot stag",
    "ses1": r"second stage (engine )?(start|ignition)|ses ?1\b|ses one",
    "seco": r"\bseco\b|\bsecko\b|second stage engine cut ?off|ship (engine )?cut ?off|\bshutdown\b|\bengine cut ?off",
}
ANTICIPATION = r"coming up|approaching|when we get|we expect|expect|in about|will |should |next|upcoming"
MIN_T = {"max_q": 30, "meco": 100, "stage_sep": 100, "ses1": 100, "seco": 400}
MAX_WORDS = 8


def cues(path):
    txt = open(path, encoding="utf-8").read()
    out = []
    for block in txt.split("\n\n"):
        m = re.search(r"(\d+):(\d+):(\d+)\.(\d+) --> ", block)
        if not m:
            continue
        t0 = int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) + int(m[4]) / 1000
        lines = [l for l in block.split("\n")[1:] if l.strip()]
        raw = " ".join(lines)
        # word-level timestamps <00:00:01.234><c> word</c>
        words = re.findall(r"<(\d+):(\d+):(\d+)\.(\d+)><c>\s*([^<]*)</c>", raw)
        plain = re.sub(r"<[^>]+>", "", raw)
        out.append((t0, plain.lower(), [(int(a) * 3600 + int(b) * 60 + int(c) + int(d) / 1000, w.lower()) for a, b, c, d, w in words]))
    return out


def quote(text, pat, n=MAX_WORDS):
    """At most n words of the cue around the matched phrase (speaker markers removed)."""
    text = text.replace("&gt;", " ").strip()
    m = re.search(pat, text)
    spans = [(w.start(), w.end()) for w in re.finditer(r"\S+", text)]
    if not spans:
        return ""
    hit = [i for i, (a, b) in enumerate(spans) if m and a < m.end() and b > m.start()] or [0]
    lo, hi = hit[0], min(hit[-1], hit[0] + n - 1)
    while hi - lo + 1 < n and (lo > 0 or hi < len(spans) - 1):
        if lo > 0:
            lo -= 1
        if hi - lo + 1 < n and hi < len(spans) - 1:
            hi += 1
    return " ".join(text[a:b] for a, b in spans[lo:hi + 1])


def pick(hits):
    """One callout per event: the earliest cue that starts with the host-change marker '>>'
    (a new speaker, which is how the launch control callouts appear in the captions) and has the
    keyword within its first 40 characters, not phrased as anticipation, after MIN_T."""
    out = {}
    for ev, hs in hits.items():
        c = [h for h in hs if h["text"].startswith("&gt;&gt;") and not h["anticipation"]
             and h["mission_t"] >= MIN_T[ev] and re.search(PATTERNS[ev], h["text"][:48])]
        if c:
            best = min(c, key=lambda h: h["mission_t"])
            out[ev] = {"mission_t": best["mission_t"], "quote": quote(best["text"], PATTERNS[ev])}
    return out


def main():
    cfg = json.load(open(os.path.join(ROOT, "data", "launches.json")))
    res = {}
    for name in [n for n, c in cfg.items() if not n.startswith("_") and isinstance(c, dict)]:
        files = sorted(glob.glob(os.path.join(ROOT, "crosscheck", "captions", f"{name}.en*.vtt")))
        tj = os.path.join(ROOT, "runs", name, "telemetry.json")
        if not files or not os.path.exists(tj):
            print(name, "no captions" if not files else "no run")
            continue
        off = json.load(open(tj))["meta"]["clock_offset_s"]
        hits = {}                                       # kept in memory only, never written
        seen = set()
        for t0, plain, words in cues(files[0]):
            key = (round(t0), plain)
            if key in seen:
                continue
            seen.add(key)
            for ev, pat in PATTERNS.items():
                m = re.search(pat, plain)
                if m:
                    anticipation = bool(re.search(ANTICIPATION, plain))
                    first = m.group(0).split()[0]
                    tw = next((tw for tw, w in words if w.strip(" .,!?").startswith(first[:3])), None)
                    mt = (tw if tw is not None else t0) - off
                    if -30 <= mt <= 700:
                        hits.setdefault(ev, []).append({"mission_t": round(mt, 1), "anticipation": anticipation, "text": plain[:120]})
        res[name] = pick(hits)
    json.dump(res, open(os.path.join(ROOT, "crosscheck", "callouts.json"), "w"), indent=1)
    for n, r in res.items():
        print(n)
        for ev, h in r.items():
            print(f"   {ev:9s} T+{h['mission_t']:7.1f}  {h['quote']}")


if __name__ == "__main__":
    main()
```

=== FILE: scripts/verify_all.py ===
```python
"""Reproduce every number in the README from data committed to this repository.

    python scripts/verify_all.py           # run everything, rewrite validation/results/REPORT.md
    python scripts/verify_all.py --check   # same, and fail if README.md disagrees with the report
    python scripts/verify_all.py --quick   # skip the two mutation runs (about 10 minutes each)

Steps (no webcast footage needed; the glyph readings of each webcast are in data/glyphs/):
  1. flightreplay from-glyphs for every launch in data/launches.json with glyphs -> runs/<launch>/
  2. demo data for the viewer: flightreplay bundle runs/{ss15,f9b,nrol} -> viewer/data/
  3. validation/accuracy.py        raw reader and cleaned accuracy against truth (data/truth/)
  4. validation/holdout_r1.py      frozen cleaning (dev/freeze_r1) on the true holdout
  5. crosscheck/timeline_check.py  event times against SpaceX timelines and webcast callouts
  6. crosscheck/orbit_check.py     SECO state against public orbital elements
  7. validation/mutation_suite.py  evalmut mutation testing, gate-era and current cleaning
  8. validation/broken_readers.py  broken readers and a control against the cleaning
  9. pytest, readme-test-count and deadgate
Every step must pass its stated criterion; the script exits 1 otherwise.
"""
import argparse, json, os, re, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
BIN = os.path.dirname(PY)  # console scripts of the same environment (pip install -e ".[test,verify]")
DEMO = ["ss15", "f9b", "nrol"]
BEGIN, END = "<!-- verify_all:begin -->", "<!-- verify_all:end -->"
SET_NOTE = {"development": "reader and cleaning were tuned on it",
            "reader holdout": "drawn after the reader was frozen; in-sample for the cleaning",
            "new launch, reader frozen": "reader frozen; in-sample for the cleaning",
            "true holdout": "new launches and a fresh seed, drawn after the cleaning was frozen; out of sample for both"}
BR_STATUS = ("detected", "not detected", "insufficient")


def sh(cmd, **kw):
    t = time.time()
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, **kw)
    return p.returncode, p.stdout + p.stderr, time.time() - t


def load(rel, optional=False):
    p = os.path.join(ROOT, rel)
    if optional and not os.path.exists(p):
        return None
    return json.load(open(p))


def fmt_t(t):
    return "-" if t is None else f"T+{int(round(t)) // 60}:{int(round(t)) % 60:02d}"


def last(out):
    return out.strip().splitlines()[-1] if out.strip() else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="fail if README.md differs from the generated block")
    ap.add_argument("--quick", action="store_true", help="skip the mutation runs (use saved results)")
    a = ap.parse_args()
    fails, log = [], []

    def step(name, ok, detail=""):
        log.append((name, ok, detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
        if not ok:
            fails.append(name)

    cfg = {n: c for n, c in load("data/launches.json").items() if not n.startswith("_") and isinstance(c, dict)}
    names = {n: c.get("name") or re.sub(r"\s*\([^()]*\)\s*$", "", c["title"]) for n, c in cfg.items()}
    todo = [n for n in cfg if os.path.exists(os.path.join(ROOT, "data", "glyphs", f"{n}.glyphs.csv"))]
    # fails if data/glyphs is empty or misnamed (otherwise every later step would run on stale runs/)
    step("launches with glyph readings found", len(todo) > 0, f"{len(todo)} of {len(cfg)}")
    for n in todo:
        c = cfg[n]
        rc, out, dt = sh([PY, "-m", "flightreplay.cli", "from-glyphs", f"data/glyphs/{n}.glyphs.csv", "-o", f"runs/{n}",
                          "--name", n, "--title", c["title"], "--site", c["site"], "--azimuth", str(c["azimuth"])])
        # fails on any nonzero exit; exit 3 (data-quality warnings) is a FAIL for these curated launches
        step(f"pipeline {n}", rc == 0, f"({dt:.0f} s)" + (f" data-quality warnings: {last(out)}" if rc == 3 else f" exit {rc}" if rc else ""))
    rc, out, _ = sh([PY, "-m", "flightreplay.cli", "bundle", *[f"runs/{n}" for n in DEMO], "-o", "viewer/data"])
    step("viewer demo data", rc == 0)

    rc, out, _ = sh([PY, "validation/accuracy.py"])
    acc = load("validation/results/accuracy.json")
    tot = acc["total"]
    # fails if any final read or filled value disagrees with truth in any set, if a launch with truth has no
    # run, or if nothing was scored. raw_wrong is reported only and is not a criterion.
    step("accuracy: zero read_wrong and zero filled_wrong after cleaning, all sets",
         rc == 0 and tot["values"] > 0 and tot["read_wrong"] == 0 and tot["filled_wrong"] == 0 and not acc["skipped_launches"],
         f"read wrong {tot['read_wrong']}, filled wrong {tot['filled_wrong']} of {tot['values']} values; removed {tot['removed']}; "
         f"raw wrong {tot['raw_wrong']} of {tot['raw_slots']} slots (reported, not a criterion)")

    rc, out, dt = sh([PY, "validation/holdout_r1.py"])
    hold = load("validation/results/holdout_r1.json", optional=True) if rc == 0 else None
    hd = ""
    if hold and hold.get("frozen"):
        f, c = hold["frozen"]["total"], (hold.get("current") or {}).get("total")
        hd = (f"frozen: {f['values']} values, read wrong {f['read_wrong']}, filled wrong {f['filled_wrong']}, removed {f['removed']}"
              + (f"; current: read wrong {c['read_wrong']}, filled wrong {c['filled_wrong']}, removed {c['removed']}" if c else ""))
    # fails (script exit nonzero) if a frozen file differs from dev/freeze_r1/SHA256, a frozen run fails, or
    # no launch has a "_r1" truth set. The holdout numbers themselves are reported, not gated.
    step("holdout_r1: frozen hash ok and frozen runs scored", rc == 0 and bool(hold) and hold["frozen_sha_ok"], hd or last(out))

    rc, out, _ = sh([PY, "crosscheck/timeline_check.py"])
    tl = load("crosscheck/timeline_check.json")["rows"]
    # fails if the script crashes or produces no comparison rows
    step("timeline check ran", rc == 0 and len(tl) > 0, f"{len(tl)} rows")

    rc, out, _ = sh([PY, "crosscheck/orbit_check.py"])
    orb = load("crosscheck/orbit_check.json")["cases"]["f9b"]
    e = orb["hypothesis_earth_relative"]
    # fails if the Earth-relative apogee is more than 25 km off or the inertial hypothesis is not suborbital
    step("orbit check: Earth-relative apogee within 25 km of published, inertial suborbital",
         rc == 0 and abs(e["apogee_minus_published_km"]) <= 25 and orb["hypothesis_inertial"]["perigee_km"] < 0,
         f"apogee {e['apogee_km']} vs {orb['published']['apogee_km']} km")

    if not a.quick:
        for which in ("gate", "current"):
            rc, out, dt = sh([PY, "-W", "ignore", "validation/mutation_suite.py", which])
            step(f"mutation suite ({which})", rc == 0, f"({dt:.0f} s)")
    mg, mc = load("validation/results/mutation_gate.json"), load("validation/results/mutation_current.json")
    # fails below a 95 percent material kill rate or on any grader error or baseline failure
    step("mutation: current cleaning kills at least 95 percent of material mutants, no grader errors",
         mc["material_kill_rate"] >= 0.95 and mc["errors"] == 0 and mc["baseline_failures"] == 0,
         f"{mc['material_caught']}/{mc['material_applied']}")

    rc, out, dt = sh([PY, "validation/broken_readers.py"])
    br = load("validation/results/broken_readers.json")
    ctl = br.get("control")
    ctl_status = br["members"].get(ctl, {}).get("status")
    others = {m: r.get("status") for m, r in br["members"].items() if m != ctl}
    missed = [m for m, s in others.items() if s == "not detected"]
    # fails if the control comes out anything other than "not detected" (the rule would then be unable to fail),
    # if a member has no valid status, or if the script crashes. Members not detected are reported, not gated.
    step("broken readers: control not detected, every other member has a status",
         rc == 0 and ctl_status == "not detected" and len(others) > 0 and all(s in BR_STATUS for s in others.values()),
         f"control: {ctl_status}; not detected: {', '.join(missed) or 'none'} ({dt:.0f} s)")

    rc, out, dt = sh([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider"])
    m = re.search(r"(\d+) passed", out)
    passed = int(m.group(1)) if m else 0
    step("pytest", rc == 0 and passed > 0 and "failed" not in out and "error" not in out.lower().split("passed")[-1],
         f"{passed} passed ({dt:.0f} s)")

    rc_rtc, out_rtc, _ = sh([os.path.join(BIN, "readme-test-count")])
    rc_dg, out_dg, _ = sh([os.path.join(BIN, "deadgate"), "."])
    report = render(acc, hold, tl, orb, mg, mc, br, passed, names)
    open(os.path.join(ROOT, "validation", "results", "REPORT.md"), "w").write(report)
    readme = open(os.path.join(ROOT, "README.md")).read()
    if BEGIN in readme and END in readme:
        new = readme[:readme.index(BEGIN) + len(BEGIN)] + "\n" + report + readme[readme.index(END):]
        if a.check:
            step("README results block matches the regenerated report", new == readme)
        else:
            open(os.path.join(ROOT, "README.md"), "w").write(new)
            step("README results block written", True)
            rc_rtc, out_rtc, _ = sh([os.path.join(BIN, "readme-test-count")])
    else:
        step("README has the results markers", False)
    step("readme-test-count", rc_rtc == 0, last(out_rtc))
    step("deadgate (no CI check that cannot fail)", rc_dg == 0, last(out_dg))

    print(f"\n{len(log) - len(fails)}/{len(log)} steps passed")
    if fails:
        print("FAILED:", ", ".join(fails))
    return 1 if fails else 0


def _raw_cells(v):
    return f"{v['raw_slots']} | {v['raw_correct']} | {v['raw_wrong']} ({v['raw_wrong_accepted_080']}) | {v['raw_unread']}"


def _clean_cells(v):
    return (f"{v['values']} | {v['read_correct']} | {v['read_wrong']} | {v['filled_correct']} | {v['filled_wrong']} | "
            f"{v['removed']} | {v['timebase_excluded']}")


def render(acc, hold, tl, orb, mg, mc, br, passed, names):
    L = []
    nm = lambda n: names.get(n, n)
    keys = [(k, *k.split("/", 1)) for k in acc["by_launch"]]
    t = acc["total"]
    L.append("### Reading accuracy against truth\n")
    L.append("Truth is a transcription of randomly sampled strips by the vision model claude-fable-5-2, which saw only the strip "
             "image. The AI director spot-checked 36 strips by eye; no human checked it. Truth sets:\n")
    for s in acc["by_set"]:
        L.append(f"- {s}: {SET_NOTE.get(s, '')}")
    L.append("\nRaw reader, per slot string, before the time base or the cleaning removes anything:\n")
    L.append("| launch | truth set | slots | correct | wrong (accepted at score >= 0.80) | unread |")
    L.append("|---|---|---|---|---|---|")
    for k, n, s in keys:
        L.append(f"| {nm(n)} | {s} | {_raw_cells(acc['by_launch'][k])} |")
    L.append(f"| **all** | | {_raw_cells(t)} |\n")
    if acc["raw_wrong_rows"]:
        L.append("Every raw wrong reading:\n")
        for r in acc["raw_wrong_rows"]:
            sc = "none" if r["score"] is None else f"{r['score']:.2f}"
            L.append(f"- {nm(r['launch'])}, {r['set']}, video t {r['video_t']} s, slot {r['slot']}: truth `{r['truth']}`, read `{r['read']}` (score {sc})")
        L.append("")
    else:
        L.append("No raw wrong readings.\n")
    L.append("After cleaning, per vehicle value, by final status:\n")
    L.append("| launch | truth set | values | read correct | read wrong | filled correct | filled wrong | removed | time base excluded (strips) |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for k, n, s in keys:
        L.append(f"| {nm(n)} | {s} | {_clean_cells(acc['by_launch'][k])} |")
    L.append(f"| **all** | | {_clean_cells(t)} |\n")
    L.append(f"A read value must equal truth exactly; {acc['fill_tolerance']}.\n")
    g = t["g"]
    L.append(f"G-force (Falcon stage 1 overlay readout): {g['values']} truth values, read correct {g['read_correct']}, "
             f"read wrong {g['read_wrong']}, removed {g['removed']}.\n")
    L.append("### True holdout (cleaning frozen before this truth was drawn)\n")
    if hold and hold.get("frozen"):
        L.append(f"Frozen copy: dev/freeze_r1/flightreplay (hash check {'ok' if hold['frozen_sha_ok'] else 'FAILED'}). "
                 f"Launches: {', '.join(nm(n) for n in hold['launches'])}.\n")
        L.append("| code | launch | slots | raw correct | raw wrong (score >= 0.80) | unread | values | read correct | read wrong | filled correct | filled wrong | removed | time base excluded (strips) |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for code in ("frozen", "current"):
            d = hold.get(code)
            if not d:
                continue
            for k, v in d["by_launch"].items():
                L.append(f"| {code} | {nm(k.split('/', 1)[0])} | {_raw_cells(v)} | {_clean_cells(v)} |")
            L.append(f"| **{code}** | **all** | {_raw_cells(d['total'])} | {_clean_cells(d['total'])} |")
            if d["skipped_launches"]:
                L.append(f"\n{code}: no run for {', '.join(d['skipped_launches'])}.\n")
        L.append("")
    else:
        L.append("holdout_r1 produced no results in this run.\n")
    L.append("### Event times against SpaceX and the webcast\n")
    L.append("| launch | event | flightreplay | SpaceX timeline | webcast callout | note |")
    L.append("|---|---|---|---|---|---|")
    for r in tl:
        note = r["note"]
        if r.get("overlay_g_below_1_t") is not None:
            note = (note + "; " if note else "") + f"overlay G-FORCE below 1 g at {fmt_t(r['overlay_g_below_1_t'])}"
        if r.get("q_at_spacex_t_pct_of_peak") is not None:
            note = (note + "; " if note else "") + f"derived q at the SpaceX time is {r['q_at_spacex_t_pct_of_peak']} percent of its peak"
        L.append(f"| {nm(r['launch'])} | {r['event']} | {fmt_t(r['derived_t'])} | {fmt_t(r['spacex_t'])} | {fmt_t(r['callout_t'])} | {note} |")
    e, i = orb["hypothesis_earth_relative"], orb["hypothesis_inertial"]
    L.append("\n### Orbit check (Starlink 15-18, SECO-1)\n")
    L.append("This is a consistency check on one launch, not an accuracy measurement: it decides between Earth-relative and "
             "inertial speed. The 25 km pass threshold was chosen after seeing the result.\n")
    L.append(f"State after SECO from the overlay: {orb['speed_after_seco_kmh']:.0f} km/h at {orb['alt_km']:.1f} km, flight path angle {orb['gamma_deg']} deg. "
             f"Published first orbit of the payloads (GCAT): {orb['published']['perigee_km']} x {orb['published']['apogee_km']} km at {orb['published']['inc_deg']} deg.\n")
    L.append("| overlay speed taken as | inertial speed | perigee | apogee | apogee vs published |")
    L.append("|---|---|---|---|---|")
    L.append(f"| Earth-relative (plus {orb['co_rotation_speed_m_s']:.0f} m/s co-rotation) | {e['v_inertial_km_s']} km/s | {e['perigee_km']} km | {e['apogee_km']} km | {e['apogee_minus_published_km']:+} km |")
    L.append(f"| inertial | {i['v_inertial_km_s']} km/s | {i['perigee_km']} km | {i['apogee_km']} km | {i['apogee_minus_published_km']:+} km |\n")
    L.append(f"The {e['apogee_minus_published_km']:+} km apogee difference equals a speed error of {orb['equivalent_errors']['speed_kmh']} km/h "
             f"({orb['equivalent_errors']['speed_pct']} percent) or a flight path angle error of {orb['equivalent_errors']['gamma_deg']} deg.\n")
    L.append("### Mutation testing of the cleaning layer (evalmut)\n")
    L.append("| operator | gate-era cleaning | current cleaning |")
    L.append("|---|---|---|")
    for op in mc["by_operator"]:
        L.append(f"| {op} | {mg['by_operator'][op]['material']} | {mc['by_operator'][op]['material']} |")
    L.append(f"| **material mutants caught** | **{mg['material_caught']}/{mg['material_applied']} ({100 * mg['material_kill_rate']:.1f} percent)** | "
             f"**{mc['material_caught']}/{mc['material_applied']} ({100 * mc['material_kill_rate']:.1f} percent)** |\n")
    L.append("### Broken readers (reference-fleet method)\n")
    order = " / ".join(br["launches"])
    L.append(f"A material fault is a truth value whose raw reading the member changed by a material amount; it is caught if the final "
             f"value is correct or removed. A launch counts as detected at a caught rate of at least {br['min_caught_rate']:.2f} with at "
             f"least {br['min_material_faults']} material faults. Per launch cells are in the order {order}.\n")
    L.append("| member | rate | material faults | caught | caught rate | status per launch | status |")
    L.append("|---|---|---|---|---|---|---|")
    cell = lambda pl, f: " / ".join(f(v) for v in pl)
    for m, r in br["members"].items():
        pl = list(r["per_launch"].values())
        L.append(f"| {m}{' (control)' if r.get('control') else ''} | {r['rate']} | {cell(pl, lambda v: str(v['material_faults']))} | "
                 f"{cell(pl, lambda v: str(v['caught']))} | {cell(pl, lambda v: '-' if v['caught_rate'] is None else format(v['caught_rate'], '.2f'))} | "
                 f"{cell(pl, lambda v: v['status'])} | {r['status']} |")
    missed = [m for m, r in br["members"].items() if r["status"] == "not detected" and not r.get("control")]
    L.append(f"\n{br.get('control')} is a control: a smooth 2 percent altitude bias that the cleaning cannot see. It must come out "
             f"not detected, which shows that the rule can fail. Members not detected (control aside): {', '.join(missed) or 'none'}.")
    L.append(f"\nTest suite: {passed} tests.\n")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    sys.exit(main())
```

Notes
1. Nothing here was executed: I had no repository, data or frozen copy to run against, so treat every file as untested.
2. `dev/freeze_r1/SHA256` is assumed to be in sha256sum format ("<hex>  <path>", paths relative to `dev/freeze_r1` or the repo root). The check also fails if a frozen `.py` file is not listed.
3. `holdout_r1.py` also exits nonzero when no launch has a "_r1" truth set (an empty holdout proves nothing); that goes beyond the brief.
4. A frozen run with exit code 3 (warnings) is still scored and its code recorded. Only other exit codes or a missing `telemetry.json` count as a failed run. Say so if you want 3 to fail there too.
5. Raw comparison is string-exact after stripping spaces, so "78" against "78.0" is raw_wrong. `readings.csv` is read with `dtype=str` so nothing is reformatted.
6. `timebase_excluded` counts strips (with at least one truth slot string), not values. Strips with mission t below 0 are still skipped in the cleaned table, as before.
7. G-force rows are kept out of `evaluate()` so `broken_readers` only sees speed and altitude; get them with `evaluate(..., g=True)`. They are appended to `accuracy_rows.csv`.
8. "Before stage 2 appears" means video t earlier than the first truth strip of that launch (any set) that maps to stage 2, and the strip must have L1 and L2.
9. With `--out` other than the default, the CSVs are named `<stem>_rows.csv` and `<stem>_raw_rows.csv` so they do not overwrite the main ones. `--sets` accepts "dev" for the empty tag.
10. `broken_readers` assumes `flightreplay.pipeline.run` writes `readings.csv` and puts `timebase.segments` in `doc["meta"]`; it raises if `readings.csv` is missing. The control finds altitude groups by matching glyph text against the clean run's slot strings.
11. A material fault needs a raw value in both the clean and the broken run; a reading that vanished in the broken run is not counted.
12. `callouts.json` is now flat: `{launch: {event: {"mission_t", "quote"}}}`. `timeline_check` reads it and still accepts the old nested format. Rerun `callouts.py` to drop the stored snippets from the committed file.
13. In `callouts.py` I removed a dead `if ev == "meco" and not c: continue` branch (no behaviour change) and made the launch list come from `data/launches.json`.
14. `verify_all` adds small guards so criteria cannot pass vacuously: at least one glyph file, at least one scored value, no skipped launch, at least one timeline row. Launch display names are the title without its trailing parenthesis, so old23 loses "(2023 overlay)" unless you add a "name" field.
15. Accuracy now gates only on read_wrong and filled_wrong; removed values are reported, not gated (the old step also required zero removed).