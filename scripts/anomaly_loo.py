"""True leave-one-out of the anomaly event rule on the eight normal flights.

For each normal flight, thresholds are REFIT on the other normals (anomaly.leave_one_out)
and the flight is assessed against them. This is out of sample for the threshold and the
median. It does not change data/anomaly_thresholds.json (the frozen file). Writes
validation/results/anomaly_loo.json and prints the counts.
usage: python scripts/anomaly_loo.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from flightreplay import anomaly as A  # noqa: E402

NORMALS = ("f9a", "f9b", "nrol", "old23", "ng25", "u432", "ss13", "ss15")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run():
    docs = {n: A.load_doc(os.path.join(ROOT, "runs", n)) for n in NORMALS}
    res = A.leave_one_out(docs, holdout=("ss14",))
    out = {"method": "refit thresholds on the other normals, assess the held-out normal",
           "flights": {}}
    tot_c = tot_f = 0
    for n in NORMALS:
        r = res[n]
        ev = [f for f in r["flags"] if f["kind"] == "event"]
        fam = A._family(docs[n])
        out["flights"][n] = {
            "family": fam, "n_event_compared": r["n_event_compared"],
            "event_flags": [{"key": f["key"], "vehicle": f["vehicle"], "t": f["t"],
                             "deviation": round(f["deviation"], 1),
                             "threshold": round(f["threshold"], 1),
                             "baseline_names": f["baseline_names"]} for f in ev],
            "profile_flags": len([f for f in r["flags"] if f["kind"] == "profile"]),
            "incomplete": len(r["incomplete"])}
        tot_c += r["n_event_compared"]
        tot_f += len(ev)
    out["event_compared"] = tot_c
    out["event_false_flags"] = tot_f
    out["flights_with_false_flags"] = sorted(n for n, v in out["flights"].items() if v["event_flags"])
    return out


if __name__ == "__main__":
    o = run()
    os.makedirs(os.path.join(ROOT, "validation", "results"), exist_ok=True)
    with open(os.path.join(ROOT, "validation", "results", "anomaly_loo.json"), "w") as f:
        json.dump(o, f, indent=1)
    for n, v in o["flights"].items():
        print(n, v["family"], "compared", v["n_event_compared"], "flags",
              [(e["key"], e["vehicle"], e["deviation"], e["threshold"]) for e in v["event_flags"]])
    print("true leave-one-out: %d event comparisons, %d false flags on %s"
          % (o["event_compared"], o["event_false_flags"], ", ".join(o["flights_with_false_flags"])))
