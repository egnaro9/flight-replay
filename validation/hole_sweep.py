"""Hole sweep: cut glyph readings around every exact event of the nine real launches and
check that no event comes out exact and wrong, and no lower bound exceeds the truth.

Ground truth is the unholed run in runs/<launch>/ (events reported exact there).
For each event and each window (before, after) in WINDOWS, three hole kinds are made:
all readings in the mission-time window, only the left gauge pair, only the right pair.
An exact event more than 2 s or 1 percent from the clean value is EXACT_WRONG (also when the
clean run itself has only a lower bound); a lower bound above the clean value (0.1 percent
tolerance) is BOUND_ABOVE_TRUTH. Both count as silent
wrong when the run exits 0, and are reported for every exit code.

    python validation/hole_sweep.py --out DIR [--jobs 6] [--only ID,ID] [--list]
Adapted from the round 6 red team sweep (same windows, kinds and comparator).
"""
import argparse, collections, json, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAUNCHES = "f9a f9b nrol old23 ng25 u432 ss13 ss14 ss15".split()
KEYS = ("peak_speed", "apogee", "meco", "seco", "stage_sep", "ses1")
WINDOWS = ((5, 5), (20, 5), (5, 20), (30, 30))


REF = os.path.join(ROOT, "runs")


def clean_events(n):
    doc = json.load(open(os.path.join(REF, n, "telemetry.json")))
    return doc, {(e["key"], e.get("vehicle")): e for e in doc["events"]}


def jobs():
    L = json.load(open(os.path.join(ROOT, "data", "launches.json")))
    out = []
    for n in LAUNCHES:
        if not os.path.exists(os.path.join(REF, n, "telemetry.json")):
            continue                              # a reference subset (tests/fixtures/hole_sweep_ref)
        doc, _ = clean_events(n)
        rd = pd.read_csv(os.path.join(REF, n, "readings.csv"))[["t", "mt"]].dropna()
        mt = dict(zip(rd.t.astype(int), rd.mt.astype(float)))
        seen = set()
        for e in doc["events"]:
            if e["key"] not in KEYS or e.get("bound"):
                continue
            for a, b in WINDOWS:
                lo, hi = e["t"] - a, e["t"] + b
                if (lo, hi) in seen:
                    continue
                seen.add((lo, hi))
                for kind in ("all", "left", "right"):
                    jid = f"{n}__{e['key']}_{e.get('vehicle')}__{kind}_{a}_{b}"
                    out.append({"id": jid, "launch": n, "lo": lo, "hi": hi, "kind": kind,
                                "title": L[n]["title"], "site": L[n]["site"],
                                "azimuth": str(L[n]["azimuth"])})
    return out


def holed(job):
    n = job["launch"]
    g = pd.read_csv(os.path.join(ROOT, "data", "glyphs", f"{n}.glyphs.csv"), dtype=str)
    rd = pd.read_csv(os.path.join(REF, n, "readings.csv"))[["t", "mt"]].dropna()
    gm = g.t.astype(int).map(dict(zip(rd.t.astype(int), rd.mt.astype(float))))
    cx = g.cx.astype(float)
    m = (gm >= job["lo"]) & (gm <= job["hi"])
    if job["kind"] == "left":
        m &= (g.kind == "gauge") & (cx < 0.5)
    elif job["kind"] == "right":
        m &= (g.kind == "gauge") & (cx > 0.5)
    return g[~m], int(m.sum())


def compare(n, doc):
    _, base = clean_events(n)
    res = []
    for e in doc.get("events", []):
        if e["key"] not in KEYS:
            continue
        k = (e["key"], e.get("vehicle"))
        b = base.get(k)
        if b is None:
            # event absent from the clean run: cannot be scored
            res.append(("UNSCORED", k, e["t"], e.get("value"), e.get("bound")))
            continue
        # the clean value is the reference even when the clean run reports it as a lower
        # bound: a holed run has less data and may not claim more than the clean run
        bv, ev = b.get("value"), e.get("value")
        dv = 0 if bv in (None, 0) or ev is None else abs(ev - bv) / abs(bv)
        if e.get("bound"):
            bad = ev is not None and bv is not None and ev > bv * 1.001
            res.append(("BOUND_ABOVE_TRUTH" if bad else "bound_ok", k, b["t"], bv, e["t"], ev))
        elif abs(e["t"] - b["t"]) > 2 or dv > 0.01:
            res.append(("EXACT_WRONG", k, b["t"], bv, e["t"], ev))
        else:
            res.append(("exact_ok", k))
    return res


def run_one(job, outdir):
    d = os.path.join(outdir, job["id"])
    os.makedirs(d, exist_ok=True)
    g, nrm = holed(job)
    if nrm == 0:
        return job["id"], None, []
    g.to_csv(os.path.join(d, "in.csv"), index=False)
    r = subprocess.run([sys.executable, "-m", "flightreplay.cli", "from-glyphs",
                        os.path.join(d, "in.csv"), "-o", os.path.join(d, "out"),
                        "--name", job["launch"], "--title", job["title"], "--site", job["site"],
                        "--azimuth", job["azimuth"]], cwd=ROOT, capture_output=True, text=True,
                       timeout=600)
    p = os.path.join(d, "out", "telemetry.json")
    res = compare(job["launch"], json.load(open(p))) if os.path.exists(p) else [("NO_OUTPUT",)]
    os.remove(os.path.join(d, "in.csv"))
    png = os.path.join(d, "out", "chart.png")
    if os.path.exists(png):
        os.remove(png)
    return job["id"], r.returncode, res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--only", default="")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--ref", default=None, help="reference (unholed) runs directory; default runs/")
    a = ap.parse_args(argv)
    global REF
    if a.ref:
        REF = os.path.abspath(a.ref)
    J = jobs()
    if a.only:
        keep = set(a.only.split(","))
        J = [j for j in J if j["id"] in keep]
    if a.list:
        for j in J:
            print(j["id"])
        return 0
    with ThreadPoolExecutor(a.jobs) as ex:
        results = list(ex.map(lambda j: run_one(j, a.out), J))
    cnt = collections.Counter()
    bad = []
    runs_silent = set()
    for jid, rc, res in results:
        if rc is None:
            cnt["empty hole"] += 1
            continue
        cnt["runs"] += 1
        for r in res:
            cnt[r[0]] += 1
            if r[0] in ("EXACT_WRONG", "BOUND_ABOVE_TRUTH", "NO_OUTPUT"):
                bad.append((jid, rc) + r)
                if rc == 0:
                    runs_silent.add(jid)
    summary = {"counts": dict(cnt), "silent_wrong_runs": len(runs_silent),
               "runs_with_wrong": len({b[0] for b in bad}), "bad": bad}
    with open(os.path.join(a.out, "summary.json"), "w") as f:
        json.dump(summary, f, indent=1, default=str)
    print(json.dumps(summary["counts"]))
    print("runs with a wrong event: %d; silent (exit 0): %d" % (summary["runs_with_wrong"], len(runs_silent)))
    for b in bad:
        print(b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
