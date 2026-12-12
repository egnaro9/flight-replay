"""Fetch and cache the radiosonde soundings in data/soundings (needs network; not run by the gate).

Selection rule, fixed before any flight was scored, checkable from the data files:
  1. For each launch (launch time from GCAT Launch_Date, UTC), take the station list for the pad
     in order (nearest station first).
  2. For a station, try the 00Z and 12Z soundings of the launch day and the neighbouring days,
     closest to the launch first; skip any further than 13 h.
  3. Accept the first sounding with more than 20 levels that reaches above 15 km.
  4. The cached file records launch_utc, sounding_utc and offset_h = sounding minus launch.
flightreplay/insights/density.py then refuses offsets beyond 6 h (USSA76 fallback).
tests/test_v1_density.py checks every file against this rule.

Radiosonde data: University of Wyoming upper air archive (NOAA/NWS)."""
import json, re, subprocess, datetime as dt, time
from pathlib import Path
OUT = str(Path(__file__).resolve().parents[1] / "data" / "soundings")
# launch UTC from GCAT launch.tsv (planet4589.org/space/gcat/tsv/launch/launch.tsv, Launch_Date)
L = {"ss13": ("2026-07-24 22:51:00", "starbase"), "ss14": ("2026-09-28 12:48:59", "starbase"),
     "ss15": ("2026-11-13 22:47:36", "starbase"), "f9b": ("2026-10-31 04:04:34", "slc4e"),
     "u432": ("2026-11-07 00:48:42", "slc4e"), "f9a": ("2026-11-12 04:36:30", "slc4e"),
     "nrol": ("2026-11-22 12:23:56", "slc4e"), "ng25": ("2026-11-29 15:47:23", "slc40"),
     "old23": ("2023-09-01 02:21:50", "slc40")}
ST = {"starbase": [("72250", "BRO Brownsville TX")],
      "slc4e": [("72393", "VBG Vandenberg SFB CA"), ("72293", "NKX San Diego CA"), ("72493", "OAK Oakland CA")],
      "slc40": [("74794", "XMR Cape Canaveral FL"), ("72210", "TBW Tampa Bay FL"), ("72206", "JAX Jacksonville FL")]}
def fetch(stn, t):
    url = "https://weather.uwyo.edu/wsgi/sounding?datetime=%s&id=%s&type=TEXT:LIST&src=UNKNOWN" % (t.strftime("%Y-%m-%d%%20%H:%M:%S"), stn)
    s = subprocess.run(["curl", "-s", "-m", "60", url], capture_output=True, text=True).stdout
    m = re.search(r"<PRE>(.*?)</PRE>", s, re.S)
    if not m or "PRES" not in m.group(1): return None, url
    rows = []
    for line in m.group(1).splitlines():
        p = line.split()
        if len(p) < 4: continue
        try: pr, h, tc, td = float(line[0:7]), float(line[7:14]), float(line[14:21]), line[21:28].strip()
        except ValueError: continue
        rows.append([pr, h, tc, float(td) if td else None])
    return rows, url.replace("%20", " ")
res = {}
for run, (ts, site) in L.items():
    t0 = dt.datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
    base = t0.replace(hour=0, minute=0, second=0)
    cands = sorted([base + dt.timedelta(hours=h) for h in (-12, 0, 12, 24, 36)], key=lambda c: abs((c - t0).total_seconds()))
    got = None
    for stn, sname in ST[site]:
        for c in cands:
            if abs((c - t0).total_seconds()) > 13 * 3600: continue
            rows, url = fetch(stn, c); time.sleep(2)
            if rows and len(rows) > 20 and max(r[1] for r in rows) > 15000:
                got = (stn, sname, c, rows, url); break
        if got: break
    if not got:
        res[run] = "none found"; continue
    stn, sname, c, rows, url = got
    keep, last = [], -1e9
    for r in rows:
        if r[1] - last >= 250 or r is rows[-1]: keep.append(r); last = r[1]
    doc = {"run": run, "launch_utc": ts, "station_id": stn, "station": sname,
           "sounding_utc": c.strftime("%Y-%m-%d %H:%M"), "offset_h": round((c - t0).total_seconds() / 3600, 2),
           "source": "University of Wyoming upper air archive (NOAA/NWS radiosonde), " + url,
           "columns": ["pres_hpa", "hght_m", "temp_c", "dwpt_c"], "levels": keep}
    json.dump(doc, open("%s/%s.json" % (OUT, run), "w"), indent=0, sort_keys=True)
    res[run] = "%s %s %+.1f h, %d levels to %.0f m" % (stn, doc["sounding_utc"], doc["offset_h"], len(keep), keep[-1][1])
print(json.dumps(res, indent=1))
