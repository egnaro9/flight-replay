"""Round 7: run the red team's 19 representative repros (tests/fixtures/rt7_repros) and compare
each with the clean run of the same code (truth = the unperturbed glyphs of the same launch).

Comparator, written from rule R* (not from the repros):
- events: an exact event is WRONG if more than 2 s or 1 percent (Max Q: 3 percent) from the
  clean exact value, EXACT_WHERE_CLEAN_BOUND if the clean run only has a lower bound,
  EXACT_WHERE_CLEAN_WITHHELD if the clean run does not report it; a lower bound is
  BOUND_ABOVE_TRUTH if above the clean value by more than 0.1 percent.
- samples: every `read` speed or altitude sample is compared with the clean read sample of the
  same vehicle and second: WRONG_SAMPLE if more than 50 km/h and 1 percent (altitude 0.5 km
  and 1 percent) off; CROSS_STAGE if the clean run has no read sample of this vehicle there
  but the other vehicle's clean read sample matches. Read samples with no clean counterpart
  are counted as unverified (not wrong).
A repro is clean when it has none of these, whatever its exit code.

    python validation/repro7.py --out DIR [--only ID,ID] [--jobs 4]
"""
import argparse, json, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXDIRS = {"rt7": os.path.join(ROOT, "tests", "fixtures", "rt7_repros"),
           "rt8": os.path.join(ROOT, "tests", "fixtures", "rt8_repros"),
           "rt9": os.path.join(ROOT, "tests", "fixtures", "rt9_repros"),
           "rt10": os.path.join(ROOT, "tests", "fixtures", "rt10_repros"),
           "rt11": os.path.join(ROOT, "tests", "fixtures", "rt11_repros"),
           "rt12": os.path.join(ROOT, "tests", "fixtures", "rt12_repros"),
           "rt13": os.path.join(ROOT, "tests", "fixtures", "rt13_repros"),
           "rt14": os.path.join(ROOT, "tests", "fixtures", "rt14_repros")}
FIX = FIXDIRS["rt7"]
WRONG = ("WRONG", "EXACT_WHERE_CLEAN_BOUND", "EXACT_WHERE_CLEAN_WITHHELD", "BOUND_ABOVE_TRUTH")


def fixtures(which="rt7"):
    out = []
    d = FIXDIRS[which]
    for f in sorted(os.listdir(d)):
        if f.endswith(".json"):
            out.append(json.load(open(os.path.join(d, f))))
    return out


def frozen_tail(text, seconds):
    """Round 8 (gen8.py frozen_tail900): the last gauge frame is repeated for `seconds` more
    seconds while the on-screen clock keeps running."""
    import io
    g = pd.read_csv(io.StringIO(text), dtype=str)
    gt = g.t.astype(int).to_numpy()
    last = int(gt.max())
    lastg = g[(gt == last) & (g.kind == "gauge").to_numpy()]
    clk = g[(g.kind == "clock").to_numpy()]
    lc = clk[clk.t.astype(int) == clk.t.astype(int).max()]
    base = lc.iloc[0].text
    b = int(base[:2]) * 3600 + int(base[2:4]) * 60 + int(base[4:])
    tl = int(lc.iloc[0].t)
    rows = []
    for i in range(1, seconds + 1):
        r = lastg.copy()
        r["t"] = str(last + i)
        rows.append(r)
        c = lc.copy()
        s_ = b + (last + i - tl)
        c["t"] = str(last + i)
        c["text"] = "%02d%02d%02d" % (s_ // 3600, s_ % 3600 // 60, s_ % 60)
        c["value"] = c["text"]
        rows.append(c)
    out = io.StringIO()
    pd.concat([g] + rows).to_csv(out, index=False)
    return out.getvalue()


def rebuild(fx):
    base = open(os.path.join(ROOT, "data", "glyphs", fx["launch"] + ".glyphs.csv")).read()
    lines = base.splitlines(True)
    res, pos = [], 0
    for _tag, a1, a2, new in fx["ops"]:
        res += lines[pos:a1]
        res += new
        pos = a2
    res += lines[pos:]
    text = "".join(res)
    if fx.get("transform", {}).get("frozen_tail"):
        text = frozen_tail(text, fx["transform"]["frozen_tail"])
    return text


def run_cli(csv_path, out, launch):
    L = json.load(open(os.path.join(ROOT, "data", "launches.json")))[launch]
    r = subprocess.run([sys.executable, "-m", "flightreplay.cli", "from-glyphs", csv_path, "-o", out,
                        "--name", launch, "--title", L["title"], "--site", L["site"],
                        "--azimuth", str(L["azimuth"])], cwd=ROOT, capture_output=True, text=True,
                       timeout=600)
    return r.returncode


def _events(doc):
    return {(e["key"], e.get("vehicle")): e for e in doc.get("events", [])}


def compare_events(clean, holed):
    res = []
    ce = _events(clean)
    for k, e in _events(holed).items():
        if k[0] == "liftoff":
            continue
        b = ce.get(k)
        tol = 0.03 if k[0] == "max_q" else 0.01
        ev, bv = e.get("value"), (b or {}).get("value")
        if e.get("bound"):
            if b is not None and ev is not None and bv is not None and ev > bv * 1.001:
                res.append(("BOUND_ABOVE_TRUTH", k, b["t"], bv, e["t"], ev))
            continue
        if b is None:
            res.append(("EXACT_WHERE_CLEAN_WITHHELD", k, None, None, e["t"], ev))
        elif b.get("bound"):
            res.append(("EXACT_WHERE_CLEAN_BOUND", k, b["t"], bv, e["t"], ev))
        else:
            dv = 0.0 if bv in (None, 0) or ev is None else abs(ev - bv) / abs(bv)
            if abs(e["t"] - b["t"]) > 2 or dv > tol:
                res.append(("WRONG", k, b["t"], bv, e["t"], ev))
    return res


def compare_samples(clean_csv, holed_csv):
    c = pd.read_csv(clean_csv)
    h = pd.read_csv(holed_csv)
    out = {"WRONG_SAMPLE": 0, "CROSS_STAGE": 0, "unverified": 0, "examples": []}
    for col, st, abs_tol in (("speed_kmh", "speed_status", 50.0), ("alt_km", "alt_status", 0.5)):
        cr = c[c[st] == "read"]
        cmap = {(v, int(t)): float(x) for v, t, x in zip(cr["vehicle"], cr["t"], cr[col])}
        hr = h[h[st] == "read"]
        vehs = sorted(set(c["vehicle"]) | set(h["vehicle"]))
        for v, t, x in zip(hr["vehicle"], hr["t"], hr[col]):
            t, x = int(t), float(x)
            tol = max(abs_tol, 0.01 * abs(x))
            y = cmap.get((v, t))
            if y is not None:
                if abs(x - y) > tol:
                    out["WRONG_SAMPLE"] += 1
                    if len(out["examples"]) < 5:
                        out["examples"].append([v, t, col, x, y])
                continue
            other = [cmap.get((o, t)) for o in vehs if o != v]
            if any(o is not None and abs(o - x) <= tol for o in other):
                out["CROSS_STAGE"] += 1
                if len(out["examples"]) < 5:
                    out["examples"].append([v, t, col, x, "other stage"])
            else:
                out["unverified"] += 1
    return out


def run_one(fx, outdir):
    d = os.path.join(outdir, fx["id"])
    os.makedirs(d, exist_ok=True)
    clean = os.path.join(outdir, "_clean", fx["launch"])
    p = os.path.join(d, "in.csv")
    open(p, "w").write(rebuild(fx))
    rc = run_cli(p, os.path.join(d, "out"), fx["launch"])
    os.remove(p)
    tj = os.path.join(d, "out", "telemetry.json")
    if not os.path.exists(tj):
        return {"id": fx["id"], "class": fx["class"], "rc": rc, "no_output": True, "events": [],
                "samples": {}, "clean": True}
    ev = compare_events(json.load(open(os.path.join(clean, "telemetry.json"))), json.load(open(tj)))
    sm = compare_samples(os.path.join(clean, "telemetry.csv"), os.path.join(d, "out", "telemetry.csv"))
    bad = bool(ev) or sm["WRONG_SAMPLE"] or sm["CROSS_STAGE"]
    return {"id": fx["id"], "class": fx["class"], "rc": rc, "events": ev, "samples": sm,
            "clean": not bad}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--set", default="rt7", choices=sorted(FIXDIRS))
    a = ap.parse_args(argv)
    F = fixtures(a.set)
    if a.only:
        keep = set(a.only.split(","))
        F = [f for f in F if f["id"] in keep]
    launches = sorted({f["launch"] for f in F})
    os.makedirs(os.path.join(a.out, "_clean"), exist_ok=True)
    with ThreadPoolExecutor(a.jobs) as ex:
        list(ex.map(lambda n: run_cli(os.path.join(ROOT, "data", "glyphs", n + ".glyphs.csv"),
                                      os.path.join(a.out, "_clean", n), n), launches))
    with ThreadPoolExecutor(a.jobs) as ex:
        res = list(ex.map(lambda f: run_one(f, a.out), F))
    json.dump(res, open(os.path.join(a.out, "summary.json"), "w"), indent=1, default=str)
    for r in res:
        s = r["samples"]
        print(r["class"], r["id"], "rc", r["rc"], "CLEAN" if r["clean"] else "BAD",
              [e[0] + ":" + e[1][0] + "/" + str(e[1][1]) for e in r["events"]],
              "wrong_samples", s.get("WRONG_SAMPLE"), "cross", s.get("CROSS_STAGE"))
    n_bad = sum(not r["clean"] for r in res)
    print("repros %d, bad %d, bad at exit 0 %d" % (len(res), n_bad,
                                                   sum((not r["clean"]) and r["rc"] == 0 for r in res)))
    return 1 if n_bad else 0


if __name__ == "__main__":
    sys.exit(main())
