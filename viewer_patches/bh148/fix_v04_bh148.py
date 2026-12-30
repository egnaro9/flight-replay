#!/usr/bin/env python3
"""V-04 invariant for the added Starship partials: proper_g is null where speed is not a direct read.
Same rule as partial_build/prepare_partial_flights.py enforce_v04. Only ss1 to ss8 in site_bh148 are touched."""
import csv, io, json, sys
sys.path.insert(0, "/workspace/flight-replay-archive")
import generate_seo_pages as G
import importlib.util
spec = importlib.util.spec_from_file_location("v", "/workspace/flight-replay-r3/viewer_patches/bh110/tools/video_t_s.py")
V = importlib.util.module_from_spec(spec); spec.loader.exec_module(V)
S = "/workspace/flight-replay-archive/starship_early_build/site_bh148/"
for n in range(1, 9):
    slug = f"ss{n}"
    p = S + f"data/{slug}.json"
    d = json.load(open(p))
    nulled = 0
    for v in d["vehicles"].values():
        pg, ss = v.get("proper_g"), v.get("speed_status")
        if not isinstance(pg, list):
            continue
        for i in range(len(pg)):
            if pg[i] is not None and ss[i] != "read":
                pg[i] = None; nulled += 1
    open(p, "w", encoding="utf-8").write(json.dumps(d, separators=(",", ":"), ensure_ascii=False))
    txt = V.add_column(G.build_telemetry_csv(d), d, None)
    rows = list(csv.reader(txt.splitlines()))
    pi = rows[0].index("provenance")
    kept = [rows[0]] + [r for r in rows[1:] if "gap" not in r[pi]]
    buf = io.StringIO(); csv.writer(buf, lineterminator="\n").writerows(kept)
    out = buf.getvalue()
    assert out.splitlines()[0].endswith(",video_t_s")
    open(S + f"flights/{slug}/telemetry.csv", "w", encoding="utf-8").write(out)
    print(slug, "proper_g nulled on non-read speed samples:", nulled, "csv rows", len(kept) - 1)
