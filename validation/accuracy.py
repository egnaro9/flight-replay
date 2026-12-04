"""Reading accuracy of the shipped pipeline against independent truth (director code).

Truth: strips sampled at random (fixed seeds) and transcribed by a vision model that never saw the
extractor output (out/<launch>_truth*.json, made by verify_vision.py). Each truth strip gives the
gauge slot strings L1, L2, R1, R2. This script maps slots to vehicles with its own layout rules
(written independently of flightreplay/vehicles.py) and compares with runs/<launch>/telemetry.csv:

  raw      the extracted reading before cleaning equals the truth value (exact); raw_absent
           counts truth values whose strip was not used (e.g. excluded by the time base check
           because the clock on that strip was misread) and raw_wrong real misreads
  cleaned  the final value with status read or filled equals the truth value (read: exact,
           filled: within 1 percent or one display step); 'model' altitude never counts as read
  wrong    a final read/filled value that disagrees with truth
  removed  truth exists but cleaning removed the value (dropped or missing)
Usage: python validation/accuracy.py   -> validation/results/accuracy.json and accuracy_rows.csv
"""
import json, os, glob
import numpy as np, pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAUNCHES = {"f9a": "falcon", "f9b": "falcon", "nrol": "falcon", "old23": "falcon", "ss14": "starship", "ss15": "starship"}
SETS = {"f9a": ["", "_holdout"], "f9b": ["", "_holdout"], "ss15": ["", "_holdout"], "nrol": ["_gen"], "old23": ["_gen"], "ss14": ["_gen"]}
SET_NAME = {"": "development", "_holdout": "holdout", "_gen": "generalisation"}


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return np.nan


def is_int(x):
    return isinstance(x, str) and x.strip().isdigit()


def assign(family, s):
    """List of (vehicle, field, value) from one truth strip, by layout."""
    L1, L2, R1, R2 = (None if s.get(k) in (None, "") else str(s.get(k)) for k in ("L1", "L2", "R1", "R2"))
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


def evaluate(name, run_dir=None):
    """Accuracy rows for one launch from run_dir (default runs/<name>)."""
    fam = LAUNCHES[name]
    run_dir = run_dir or os.path.join(ROOT, "runs", name)
    rows = []
    if True:
        doc = json.load(open(os.path.join(run_dir, "telemetry.json")))
        off = doc["meta"]["clock_offset_s"]
        tel = pd.read_csv(os.path.join(run_dir, "telemetry.csv"))
        idx = {(v, int(t)): r for v, t, r in zip(tel.vehicle, tel.t, tel.to_dict("records"))}
        for tag in SETS[name]:
            tr = json.load(open(os.path.join(ROOT, "data", "truth", f"{name}_truth{tag}.json")))["truth"]
            for vt, s in tr.items():
                mt = int(round(int(vt) - off))
                if mt < 0:
                    continue
                for veh, field, tv in assign(fam, s):
                    col = "speed_kmh" if field == "speed" else "alt_km"
                    r = idx.get((veh, mt))
                    raw = r[col + "_raw"] if r else np.nan
                    val = r[col] if r else np.nan
                    st = r[field + "_status" if field == "speed" else "alt_status"] if r else "no_row"
                    step = 1.0 if (field == "speed" or tv >= 100) else 0.1
                    if st == "read":
                        res = "correct" if abs(val - tv) < 1e-6 else "wrong"
                    elif st == "filled":
                        res = "correct" if abs(val - tv) <= max(0.01 * abs(tv), step) else "wrong"
                    else:
                        res = "removed"
                    rows.append(dict(launch=name, set=SET_NAME[tag], video_t=int(vt), t=mt, vehicle=veh, field=field,
                                     truth=tv, raw=raw, final=val, status=st, raw_ok=bool(np.isfinite(raw) and abs(raw - tv) < 1e-6),
                                     result=res))
    return rows


def main():
    rows = []
    for name in LAUNCHES:
        rows += evaluate(name)
    d = pd.DataFrame(rows)
    os.makedirs(os.path.join(ROOT, "validation", "results"), exist_ok=True)
    d.to_csv(os.path.join(ROOT, "validation", "results", "accuracy_rows.csv"), index=False)
    summ = {}
    for (name, sset), g in d.groupby(["launch", "set"]):
        c, w, rm = (int((g.result == k).sum()) for k in ("correct", "wrong", "removed"))
        summ[f"{name}/{sset}"] = {"truth_values": len(g), "raw_correct": int(g.raw_ok.sum()),
                                  "raw_wrong": int((g.raw.notna() & ~g.raw_ok).sum()), "raw_absent": int(g.raw.isna().sum()),
                                  "cleaned_correct": c,
                                  "cleaned_wrong": w, "removed": rm,
                                  "cleaned_accuracy": round(c / (c + w), 4) if c + w else None,
                                  "coverage": round((c + w) / len(g), 4)}
    tot = {"truth_values": len(d), "raw_correct": int(d.raw_ok.sum()),
           "raw_wrong": int((d.raw.notna() & ~d.raw_ok).sum()), "raw_absent": int(d.raw.isna().sum()),
           "cleaned_correct": int((d.result == "correct").sum()), "cleaned_wrong": int((d.result == "wrong").sum()),
           "removed": int((d.result == "removed").sum())}
    out = {"by_launch": summ, "total": tot, "wrong_rows": d[d.result == "wrong"].to_dict("records"),
           "removed_rows": d[d.result == "removed"].to_dict("records")}
    json.dump(out, open(os.path.join(ROOT, "validation", "results", "accuracy.json"), "w"), indent=1, default=str)
    for k, v in summ.items():
        print(f"{k:24s} truth {v['truth_values']:4d}  raw ok {v['raw_correct']:4d} wrong {v['raw_wrong']} absent {v['raw_absent']}  cleaned ok {v['cleaned_correct']:4d}  wrong {v['cleaned_wrong']}  removed {v['removed']}")
    print("TOTAL", tot)
    for r in out["wrong_rows"] + out["removed_rows"]:
        print("  ", r["result"], r["launch"], r["vehicle"], r["field"], "T+", r["t"], "truth", r["truth"], "raw", r["raw"], "final", r["final"], r["status"])
    return out


if __name__ == "__main__":
    main()
