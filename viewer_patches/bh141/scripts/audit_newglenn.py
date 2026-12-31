#!/workspace/flight-replay/venv/bin/python3
"""Documented audit for Blue Origin New Glenn flights (same standard as
viewer_patches/bh129/audit_electron.py). Validates schema, meta, insights, CSV video_t_s,
read rates (>90%), physical bounds, speed/altitude jumps, MECO/SECO events, and physics_validation.

Additional documented limits:
- Stage 1 altitude 60 to 160 km, as in Falcon 9 and Electron audits; stage 1 speed
  5000 to 10000 km/h, stage 2 speed at least 25000 km/h and altitude 120 to 500 km.
- Valid fraction at least 0.90 and direct read rates above 90 percent for both stages.
- No speed jumps above 1500 km/h/s; speed increases above 400 km/h/s hold the flight.
- Ascent and overall positive proper acceleration at most 6 g.
- Stage 2 minimum proper acceleration above -3 g, matching the Electron upper-stage gate.
  Stage 1 minimum may reach -6 g because New Glenn booster recovery includes entry
  deceleration (live NG-2 booster reaches -5.4 g).
- CSV must contain every sample with matching values, provenance and video timestamps.
- Timebase must not be high severity; NG-1 must not report a booster landing.
"""
import argparse, json, math, os

JUMP_HOLD = 400.0

def ok(x):
    return isinstance(x, (int, float)) and not (isinstance(x, float) and (math.isnan(x) or math.isinf(x)))

def track_metrics(v):
    T, A, S = v["t"], v["alt_km"], v["speed_kmh"]
    n = len(T)
    valid = [i for i in range(n) if ok(T[i]) and ok(A[i]) and ok(S[i])]
    vf = len(valid) / max(1, n)
    mxa = max([A[i] for i in valid] or [0])
    mxs = max([S[i] for i in valid] or [0])
    jumps, ajumps, worst, worst_up, hits = 0, 0, 0, 0, []
    for a, b in zip(valid, valid[1:]):
        dt = T[b] - T[a]
        if 0 < dt <= 1.5:
            dv = abs(S[b] - S[a]) / dt
            dv_up = (S[b] - S[a]) / dt
            da = abs(A[b] - A[a]) / dt
            worst = max(worst, dv)
            worst_up = max(worst_up, dv_up)
            if dv > 1500: jumps += 1
            if da > 5.0: ajumps += 1
            if dv_up > JUMP_HOLD: hits.append([T[a], T[b], S[a], S[b], round(dv_up)])
    ast = v.get("alt_status") or []
    sst = v.get("speed_status") or []
    alt_read = round(100.0 * sum(1 for x in ast if x == "read") / max(1, n), 2)
    spd_read = round(100.0 * sum(1 for x in sst if x == "read") / max(1, n), 2)
    pg = [x for x in (v.get("proper_g") or []) if ok(x)]
    return {
        "n": n, "vf": round(vf, 3), "mxa": mxa, "mxs": mxs,
        "jumps": jumps, "ajumps": ajumps, "worst": round(worst), "worst_up": round(worst_up),
        "up_hits": hits, "spd_read_pct": spd_read, "alt_read_pct": alt_read,
        "max_proper_g": round(max(pg), 3) if pg else None,
        "min_proper_g": round(min(pg), 3) if pg else None,
    }

def audit_one(slug, run_dir, deployed, check_duplicate=True):
    f = {"fail": [], "hold": [], "note": []}
    try:
        raw = open(os.path.join(run_dir, "telemetry.json"), "rb").read()
        t = json.loads(raw)
        ins = json.load(open(os.path.join(run_dir, "insights.json")))
    except Exception as e:
        f["fail"].append("load:" + repr(e))
        return f
    if t.get("schema") != "flightreplay/1":
        f["fail"].append("schema")
    m = t.get("meta", {})
    if m.get("name") != slug:
        f["fail"].append(f"meta.name {m.get('name')}")
    if not m.get("title"):
        f["fail"].append("no title")
    if m.get("family") != "newglenn":
        f["fail"].append(f"family {m.get('family')}")
    if not m.get("gcat_tag"):
        f["fail"].append("missing gcat_tag")
    if check_duplicate and slug in deployed:
        f["fail"].append("duplicate id in deploy")
    if ins.get("schema") != "flightreplay-insights/1" or ins.get("flight") != slug:
        f["fail"].append("insights schema/flight")
    text = raw.decode("utf-8", "replace")
    if "–" in text or "—" in text:
        f["fail"].append("dash")

    csv_path = os.path.join(run_dir, "telemetry.csv")
    if os.path.exists(csv_path):
        hdr = open(csv_path).readline().strip()
        if not hdr.endswith(",video_t_s"):
            f["fail"].append(f"csv missing video_t_s last col: {hdr}")
    else:
        f["fail"].append("missing telemetry.csv")

    V = t.get("vehicles") or {}
    if set(V.keys()) != {"stage1", "stage2"}:
        f["fail"].append(f"vehicles {list(V.keys())}, expected stage1+stage2")
        return f
    for vn in ("stage1", "stage2"):
        v = V[vn]
        n = len(v.get("t", []))
        for k, a in v.items():
            if isinstance(a, list) and len(a) != n:
                f["fail"].append(f"{vn}.{k} len {len(a)}!={n}")
        tt = [x for x in v["t"] if ok(x)]
        if any(tt[i] >= tt[i+1] for i in range(len(tt) - 1)):
            f["fail"].append(f"{vn} t not strictly monotonic")
        alts = [x for x in v["alt_km"] if ok(x)]
        if alts and min(alts) < -1:
            f["fail"].append(f"{vn} alt<-1")

    m1 = track_metrics(V["stage1"])
    m2 = track_metrics(V["stage2"])
    f["m"] = {"stage1": m1, "stage2": m2}

    pv = m.get("physics_validation") or {}
    if pv.get("passed") is not True:
        f["fail"].append(f"physics_validation.passed {pv.get('passed')}")

    # Stage 1 checks (New Glenn GS1)
    if m1["vf"] < 0.90: f["fail"].append(f"stage1 valid {m1['vf']}")
    if m1["spd_read_pct"] <= 90: f["fail"].append(f"stage1 spd_read_pct {m1['spd_read_pct']}")
    if m1["alt_read_pct"] <= 90: f["fail"].append(f"stage1 alt_read_pct {m1['alt_read_pct']}")
    if not (60 <= m1["mxa"] <= 160): f["fail"].append(f"stage1 maxalt {m1['mxa']}")
    if not (5000 <= m1["mxs"] <= 10000): f["fail"].append(f"stage1 maxspeed {m1['mxs']}")
    if m1["jumps"] > 0: f["fail"].append(f"stage1 speed jumps {m1['jumps']}")
    if m1["ajumps"] > 0: f["fail"].append(f"stage1 alt jumps {m1['ajumps']}")
    if m1["max_proper_g"] is not None and m1["max_proper_g"] > 6.0: f["fail"].append(f"stage1 max_proper_g {m1['max_proper_g']}")
    if m1["min_proper_g"] is not None and m1["min_proper_g"] < -6.0: f["fail"].append(f"stage1 min_proper_g {m1['min_proper_g']}")
    if m1["up_hits"]: f["hold"].append(f"stage1 speed increase > {JUMP_HOLD}: {m1['up_hits'][:3]}")

    # Stage 2 checks (New Glenn GS2)
    if m2["vf"] < 0.90: f["fail"].append(f"stage2 valid {m2['vf']}")
    if m2["spd_read_pct"] <= 90: f["fail"].append(f"stage2 spd_read_pct {m2['spd_read_pct']}")
    if m2["alt_read_pct"] <= 90: f["fail"].append(f"stage2 alt_read_pct {m2['alt_read_pct']}")
    if not (120 <= m2["mxa"] <= 500): f["fail"].append(f"stage2 maxalt {m2['mxa']}")
    if m2["mxs"] < 25000: f["fail"].append(f"stage2 maxspeed {m2['mxs']}")
    if m2["jumps"] > 0: f["fail"].append(f"stage2 speed jumps {m2['jumps']}")
    if m2["ajumps"] > 0: f["fail"].append(f"stage2 alt jumps {m2['ajumps']}")
    if m2["max_proper_g"] is not None and m2["max_proper_g"] > 6.0: f["fail"].append(f"stage2 max_proper_g {m2['max_proper_g']}")
    if m2["min_proper_g"] is not None and m2["min_proper_g"] <= -3.0: f["fail"].append(f"stage2 min_proper_g {m2['min_proper_g']}")
    if m2["up_hits"]: f["hold"].append(f"stage2 speed increase > {JUMP_HOLD}: {m2['up_hits'][:3]}")

    evs = {e.get("key"): e for e in t.get("events", [])}
    if "meco" not in evs: f["fail"].append("no MECO event")
    if "seco" not in evs: f["hold"].append("no SECO event")
    else:
        seco_t = evs["seco"].get("t")
        end_t = max(V["stage2"]["t"])
        if seco_t is None or end_t < seco_t:
            f["hold"].append(f"stage2 ends {end_t} before SECO {seco_t}")
    # Additional checks: CSV completeness and time mapping, frozen tails, timebase.
    import csv
    tb = m.get("timebase") or {}
    segs = tb.get("segments") or []
    if not segs or tb.get("severity") == "high":
        f["fail"].append("timebase missing or high severity")
    elif sum(s.get("n_mismatch", 0) for s in segs) > 0.05 * max(1, sum(s.get("n_clock", 0) for s in segs)):
        f["fail"].append("timebase clock mismatches above 5 percent")
    with open(csv_path, newline="") as fh:
        rd = csv.DictReader(fh)
        rows = list(rd)
    expected = sum(len(V[vn]["t"]) for vn in ("stage1", "stage2"))
    if len(rows) != expected:
        f["fail"].append("csv rows %d != %d" % (len(rows), expected))
    lookup = {}
    for row in rows:
        lookup[(row.get("stage"), row.get("t_s"))] = row
    csv_bad = 0
    for vn in ("stage1", "stage2"):
        v = V[vn]
        for i, tt0 in enumerate(v["t"]):
            row = lookup.get((vn, str(tt0)))
            if row is None:
                csv_bad += 1
                continue
            off = m.get("clock_offset_s")
            for s in reversed(segs):
                if s.get("mt0") is not None and tt0 >= s["mt0"]:
                    off = s.get("offset")
                    break
            try:
                badrow = off is None or float(row["video_t_s"]) != float(tt0) + float(off)
                for col in ("speed_kmh", "alt_km"):
                    x, y = row.get(col, ""), v[col][i]
                    if y is None:
                        badrow = badrow or x != ""
                    elif x == "" or abs(float(x) - float(y)) > 0.051:
                        badrow = True
                prov = "speed:%s;alt:%s" % (v["speed_status"][i], v["alt_status"][i])
                if row.get("provenance") != prov:
                    badrow = True
            except (KeyError, TypeError, ValueError):
                badrow = True
            csv_bad += int(badrow)
        # A frozen tail longer than 30 s while descending or climbing is not live telemetry.
        A, S, T = v["alt_km"], v["speed_kmh"], v["t"]
        j = len(T) - 1
        while j > 0 and A[j-1] == A[-1] and S[j-1] == S[-1]:
            j -= 1
        if len(T) - j > 30 and (vn == "stage1" and (A[-1] or 0) > 1):
            f["hold"].append("%s frozen tail from T+%s" % (vn, T[j]))
    if csv_bad:
        f["fail"].append("csv mismatches %d" % csv_bad)
    if slug == "bo_newglenn_ng1" and "landing" in evs:
        f["fail"].append("NG-1 booster was lost; landing event is incorrect")

    f["verdict"] = "pass" if not f["fail"] and not f["hold"] else "hold"
    return f

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--site", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    deployed = {e["name"] for e in json.load(open(os.path.join(a.site, "data", "index.json")))}
    r = audit_one(a.slug, a.run, deployed)
    out = {}
    if os.path.exists(a.out):
        try: out = json.load(open(a.out))
        except Exception: out = {}
    out[a.slug] = r
    json.dump(out, open(a.out, "w"), indent=1)
    print(f"{a.slug}: verdict={r['verdict']} fail={r['fail']} hold={r['hold']}")
    print("  S1:", r["m"]["stage1"])
    print("  S2:", r["m"]["stage2"])

if __name__ == "__main__":
    main()
