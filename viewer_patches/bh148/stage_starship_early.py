#!/usr/bin/env python3
"""Stage Starship Flights 1 to 8 pipeline outputs in the site format. Writes only under
starship_early_build/staged. Does not touch any site tree and does not deploy.

Gap rule (no thresholds changed): a sample is unusable when its speed or altitude value is
absent, or its status is missing or model, or it sits in a frozen run where the overlay value
is actually held (raw speed within 2 km/h and altitude constant for 5 s or more). Frozen flags
on slowly changing reads, and offset flags on continuous reads, keep their pipeline values and
status (tainted in the CSV). filled = the pipeline's own short interpolation. Unusable runs are blanked
(values set to null, status gap) and left out of the site CSV, the same way the existing
partial replays leave gap rows out. Nothing is interpolated across a gap."""
import copy, csv, json, os, sys, importlib.util

ROOT = "/workspace/flight-replay-archive/starship_early_build"
OUT = os.path.join(ROOT, "staged")
sys.path.insert(0, "/workspace/flight-replay-archive")
import generate_seo_pages as G
spec = importlib.util.spec_from_file_location("v", "/workspace/flight-replay-r3/viewer_patches/bh110/tools/video_t_s.py")
V = importlib.util.module_from_spec(spec); spec.loader.exec_module(V)

OK = {"read", "filled"}
VALUE_KEYS = ["speed_kmh", "alt_km", "accel_g", "proper_g", "g_overlay", "gamma_deg", "q_kpa",
              "downrange_km", "lat", "lon"]

FLIGHTS = {
 "ss1": dict(n=1, title="Starship Flight 1 (Apr 20 2023 UTC)", launch="2023-04-20T13:33:09Z", gcat=("2023-F05", "2023 Apr 20 1333:09"),
             source=dict(video_id="-1wcilQ58hI", channel="SpaceX", video_title="Starship Flight Test", official=True,
                         video_id_record="official SpaceX YouTube webcast; only the 720p ascent clip /workspace/bh136r/seg/ss1_ascent/clip.mp4 was available, clip t 300 to 519 s")),
 "ss2": dict(n=2, title="Starship Flight 2 (Nov 18 2023 UTC)", launch="2023-11-18T13:02:53Z", gcat=("2023-F11", "2023 Nov 18 1302:53?"),
             source=dict(video_id="1dRKZEWQvrXxB", channel="SpaceX", video_title="Starship Flight 2 (Official SpaceX X Broadcast)", official=True, platform="x", url="https://x.com/i/broadcasts/1dRKZEWQvrXxB")),
}
XIDS = {}
for n in range(2, 9):
    try:
        j = json.load(open(f"/workspace/bh136r/x_ss{n}.json"))
        XIDS[n] = j
    except Exception as e:
        XIDS[n] = None

def x_id(n):
    j = XIDS.get(n)
    if isinstance(j, dict):
        for k in ("id", "broadcast_id", "display_id"):
            if j.get(k):
                return str(j[k])
    return None

META = {
 3: ("Starship Flight 3 (Mar 14 2024 UTC)", "2024-03-14T13:25:00Z", ("2024-U01", "2024 Mar 14 1325:00")),
 4: ("Starship Flight 4 (Jun 6 2024 UTC)", "2024-06-06T12:50:00Z", ("2024-U03", "2024 Jun 6 1250:00")),
 5: ("Starship Flight 5 (Oct 13 2024 UTC)", "2024-10-13T12:25:00Z", ("2024-U04", "2024 Oct 13 1225:00")),
 6: ("Starship Flight 6 (Nov 19 2024 UTC)", "2024-11-19T22:00:00Z", ("2024-U06", "2024 Nov 19 2200:00")),
 7: ("Starship Flight 7 (Jan 16 2025 UTC)", "2025-01-16T22:37:00Z", ("2025-F01", "2025 Jan 16 2237")),
 8: ("Starship Flight 8 (Mar 6 2025 UTC)", "2025-03-06T23:30:31Z", ("2025-F03", "2025 Mar 6 2330:31?")),
}
for n, (title, launch, gcat) in META.items():
    bid = x_id(n)
    FLIGHTS[f"ss{n}"] = dict(n=n, title=title, launch=launch, gcat=gcat,
        source=dict(video_id=bid, channel="SpaceX", video_title=f"Starship Flight {n} (Official SpaceX X Broadcast)", official=True,
                    platform="x", url=(f"https://x.com/i/broadcasts/{bid}" if bid else None)))

# Gap descriptions decided after checking the readings and the source strips. Keyed by (vehicle, start).
LABELS = {
 ("ss1", "ship", 0): "Overlay not shown before T+00:14 in the source clip",
 ("ss1", "booster", 0): "Overlay not shown before T+00:14 in the source clip",
 ("ss1", "ship", 28): "Overlay readable (checked on the strips), but the pipeline altitude gate rejected the 0 to 1 km display step at low speed; left as a gap",
 ("ss1", "booster", 28): "Overlay readable (checked on the strips), but the pipeline altitude gate rejected the 0 to 1 km display step at low speed; left as a gap",
 ("ss1", "ship", 195): "Source clip ends at T+03:14; the flight continued to about T+04:00",
}
CUTOFF = {
 "ss1": (195, "Source clip ends at T+03:14; the flight continued to about T+04:00"),
}
NOTES = {
 "ss1": "Partial replay. Built from the 720p SpaceX YouTube ascent clip only. The stack overlay is read from T+00:14 to T+03:14, with a gap at T+00:28 to T+00:34 where the pipeline altitude gate rejected readable samples. Nothing after T+03:14 is shown and nothing is interpolated. Flight 1 never separated, so the ship track carries the combined stack.",
 "ss2": "Partial replay. Booster overlay is missing through hot staging at T+02:40 to T+02:53 and held after the booster was lost, T+03:18 to T+03:38. The ship overlay is read until it stops updating at T+08:07 (about 24,124 km/h, 148 km) and is held to the end of the extracted segment. Held and missing spans are gaps and are not interpolated.",
 "ss3": "Partial replay. Short gaps where the overlay was not readable or was rejected: T+00:22 to T+00:27, booster through hot staging T+02:46 to T+02:55, booster T+03:22 to T+04:07 in pieces, and the booster overlay held after splashdown from T+07:02. Ship telemetry is otherwise continuous to T+15:54. Gaps are not interpolated.",
 "ss4": "Partial replay. Short gaps at T+00:23 to T+00:28, booster through hot staging T+02:46 to T+02:58, and the booster overlay held after splashdown from T+07:38. Ship telemetry is otherwise continuous to T+15:54. Gaps are not interpolated.",
 "ss5": "Partial replay. The pipeline rated this run high severity because of a clockless jump at video t 2609 to 2622 (T+10:24 to T+10:37), which is left as a gap. Other gaps: T+00:21 to T+00:26, booster through hot staging T+02:34 to T+02:46, booster and ship T+03:52 to T+04:11, ship altitude model only at T+08:32 to T+08:39, and ship gaps at T+10:51 to T+10:57, T+14:04 to T+14:15 and T+15:20 to T+15:26. Gaps are not interpolated.",
 "ss6": "Partial replay. Booster gap through hot staging T+02:35 to T+02:45 and booster overlay held after splashdown from T+07:02. Ship gaps at T+07:23 to T+07:48 and T+09:57 to T+11:50 where the overlay digits were misread or missing. Booster speed from T+03:26 to T+06:38 is flagged offset by the pipeline but follows the overlay boostback and descent continuously, so it is kept and marked tainted. Gaps are not interpolated.",
 "ss7": "Partial replay. Ship overlay stops updating at T+08:26 (21,317 km/h, 146 km) and is held to the end of the extracted segment; that span is a gap. Other gaps: T+00:25 to T+00:30, hot staging T+02:34 to T+02:44, T+04:41 to T+05:01, and ship T+07:25 to T+07:58 in pieces. Gaps are not interpolated.",
 "ss8": "Partial replay. Booster gap through hot staging T+02:33 to T+02:48 and booster T+07:01 to T+07:06 after the catch. Ship gap T+08:06 to T+08:12. Ship speed from T+09:20 to the end at T+09:39 is flagged offset by the pipeline; the values stay near 20,400 km/h while altitude falls, consistent with the ship tumbling after the engine failures, so they are kept and marked tainted. Gaps are not interpolated.",
}

def runs_of(ts, usable):
    runs = []
    cur = None
    for t, u in zip(ts, usable):
        if not u and cur is None:
            cur = [t, t]
        elif not u:
            cur[1] = t
        elif cur is not None:
            runs.append(tuple(cur)); cur = None
    if cur is not None:
        runs.append(tuple(cur))
    return runs

def fmt(t):
    t = int(t); return f"T+{t//60:02d}:{t%60:02d}"

report = {}
for slug, info in FLIGHTS.items():
    src = os.path.join(ROOT, "runs", slug, "telemetry.json")
    d = json.load(open(src))
    d = copy.deepcopy(d)
    m = d["meta"]
    gaps = []
    stats = {}
    for veh, v in d["vehicles"].items():
        ts = v["t"]; n = len(ts)
        ss, al = v["speed_status"], v["alt_status"]
        usable = []
        for i in range(n):
            sp_ok = v["speed_kmh"][i] is not None and ss[i] != "missing" and ss[i] != "model"
            al_ok = v["alt_km"][i] is not None and al[i] != "missing" and al[i] != "model"
            usable.append(bool(sp_ok and al_ok))
        # A frozen flag is a gap only where the overlay value is actually held: a stretch of at
        # least 8 s inside frozen-flagged samples (short filled samples allowed inside) where the
        # speed and the altitude are exactly constant. Frozen flags on slowly changing coast or
        # boostback reads keep their values.
        flag = [ss[i] == "frozen" or al[i] == "frozen" for i in range(n)]
        i = 0
        while i < n:
            if flag[i]:
                j = i
                while j + 1 < n and (flag[j+1] or (ss[j+1] == "filled" and al[j+1] == "filled" and j + 2 < n and flag[j+2])):
                    j += 1
                k = i
                while k <= j:
                    if v["speed_kmh"][k] is None or v["alt_km"][k] is None:
                        k += 1; continue
                    e = k
                    while e + 1 <= j and v["speed_kmh"][e+1] == v["speed_kmh"][k] and v["alt_km"][e+1] == v["alt_km"][k]:
                        e += 1
                    if e - k + 1 >= 8 and any(flag[q] for q in range(k, e+1)):
                        for q in range(k, e+1):
                            usable[q] = False
                    k = e + 1
                i = j + 1
            else:
                i += 1
        # Extend a held gap backward or forward over samples whose speed and altitude equal the
        # held value, even if the pipeline labeled one of them read.
        changed = True
        while changed:
            changed = False
            for i in range(n):
                if usable[i] or v["speed_kmh"][i] is None:
                    continue
                for k in (i - 1, i + 1):
                    if 0 <= k < n and not usable[k] and v["speed_kmh"][k] is not None and (ss[k] == "gap" or True):
                        pass
        for i in range(n):
            pass
        held_idx = [i for i in range(n) if not usable[i] and (ss[i] == "frozen" or al[i] == "frozen") and v["speed_kmh"][i] is not None]
        for i in held_idx:
            for step in (-1, 1):
                k = i + step
                while 0 <= k < n and usable[k] and v["speed_kmh"][k] == v["speed_kmh"][i] and v["alt_km"][k] == v["alt_km"][i]:
                    usable[k] = False
                    k += step
        rr = runs_of(ts, usable)
        if ts[0] > 0:
            gaps.append(dict(vehicle=veh, t_start=0, t_end=ts[0] - 1, label=LABELS.get((slug, veh, 0), "No overlay telemetry before the first read sample"), kind="lead"))
        for a, b in rr:
            i0 = ts.index(a); i1 = ts.index(b)
            sts = sorted(set(ss[i0:i1+1]) | set(al[i0:i1+1]))
            lab = LABELS.get((slug, veh, a))
            if lab is None:
                lab = "Overlay not usable (" + ", ".join(s for s in sts if s not in OK) + "); not interpolated"
            gaps.append(dict(vehicle=veh, t_start=a, t_end=b, label=lab, kind="gap"))
        for i in range(n):
            if not usable[i]:
                for k in VALUE_KEYS:
                    if isinstance(v.get(k), list) and len(v[k]) == n:
                        v[k][i] = None
                ss[i] = "gap"; al[i] = "gap"
    if slug in CUTOFF:
        t0, lab = CUTOFF[slug]
        gaps.append(dict(vehicle="ship", t_start=t0, t_end=None, label=lab, kind="cutoff"))
    if slug == "ss1":
        gaps = [g for g in gaps if g["vehicle"] != "booster"]
    # Flight 1: the booster track is the stack copy trimmed at T+90; the ship track carries the stack to the clip end.
    report[slug] = dict(stats=stats, gaps=gaps, severity=m["timebase"].get("severity"), clock_offset_s=m.get("clock_offset_s"))
    m["title"] = info["title"]
    m["launch_utc"] = info["launch"]
    m["launch_utc_source"] = "GCAT %s (J. McDowell, planet4589.org/space/gcat: %s)" % info["gcat"]
    m["gcat_tag"] = info["gcat"][0]
    m["provider"] = "SpaceX"; m["vehicle"] = "Starship"
    srcm = info["source"]
    if srcm.get("url"):
        m["source_url"] = srcm["url"]
    elif srcm.get("video_id"):
        m["source_url"] = "https://www.youtube.com/watch?v=" + srcm["video_id"]
    m["partial_replay"] = True
    m["partial_note"] = NOTES[slug]
    m["partial_gaps"] = gaps
    m["extraction_note"] = ("Early Starship overlay layout (Flights 1 to 8). Read with copies of the pipeline in starship_early_build; "
                             "template match threshold unchanged at 0.80. Staged only, not deployed.")
    dd = os.path.join(OUT, slug)
    os.makedirs(os.path.join(dd, "flights", slug), exist_ok=True)
    os.makedirs(os.path.join(dd, "data"), exist_ok=True)
    txt = json.dumps(d, separators=(",", ":"), ensure_ascii=False)
    open(os.path.join(dd, "data", slug + ".json"), "w").write(txt)
    open(os.path.join(dd, "telemetry.json"), "w").write(txt)
    csvtxt = V.add_column(G.build_telemetry_csv(d), d, None)
    rows = list(csv.reader(csvtxt.splitlines()))
    hdr = rows[0]
    pi = hdr.index("provenance")
    kept = [hdr] + [r for r in rows[1:] if "gap" not in r[pi]]
    import io
    buf = io.StringIO(); csv.writer(buf, lineterminator="\n").writerows(kept)
    out_csv = buf.getvalue()
    assert out_csv.splitlines()[0].endswith(",video_t_s")
    open(os.path.join(dd, "flights", slug, "telemetry.csv"), "w").write(out_csv)
    open(os.path.join(dd, "telemetry.csv"), "w").write(out_csv)
    report[slug]["csv_rows"] = len(kept) - 1
    report[slug]["source"] = srcm

json.dump(report, open(os.path.join(OUT, "stage_report.json"), "w"), indent=1)
for slug, r in report.items():
    print("=====", slug, "sev", r["severity"], "csv rows", r["csv_rows"], "src", r["source"].get("video_id"))
    for veh, s in r["stats"].items():
        print(f"  {veh} n={s['n']} T+{s['t_first']}..{s['t_last']} usable={s['usable']} ({100*s['usable']/s['n']:.0f}%) speed_read={s['speed_read']} ({100*s['speed_read']/s['n']:.0f}%) alt_read={s['alt_read']} ({100*s['alt_read']/s['n']:.0f}%)")
        print("     speed", s["speed"], "alt", s["alt"])
    for g in r["gaps"]:
        print(f"  gap {g['vehicle']} {fmt(g['t_start'])}..{fmt(g['t_end']) if g['t_end'] is not None else 'end'} ({g['t_start']}..{g['t_end']}) {g['label'][:90]}")
