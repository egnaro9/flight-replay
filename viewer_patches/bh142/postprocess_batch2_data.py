#!/usr/bin/env python3
"""Reusable Round 5 Batch 2 data/report/llms post-processor:
  - V-08: Reclassify verified 102 catch-leg descent speed samples (T+22:28:55..22:30:36)
          in data/ss16_catch.json from 'frozen' to 'read', and compute q_kpa & proper_g.
  - U-01: Sync ss16.json SECO and ship apogee time_uncertainty_s to 3 s (matching report page).
  - V-14: Reconcile Flight 16 SECO perigee estimate with 21 h 50 min coast gap on flights/ss16/index.html.
  - V-11 (site-side) + T-08 + F-24/F-49: Rebuild /llms.txt counts, Source Proof totals, version 1.2,
          and multi-provider disclaimer; unify data/*.json meta.tool version 1.1.0 -> 1.2.
"""
import json
import math
import os
import re
import sys

G0 = 9.80665

def ussa76_density(alt_km):
    h = max(0.0, float(alt_km)) * 1000.0
    layers = [
        (0.0, 288.15, -0.0065, 101325.0),
        (11000.0, 216.65, 0.0, 22632.06),
        (20000.0, 216.65, 0.001, 5474.889),
        (32000.0, 228.65, 0.0028, 868.0187),
        (47000.0, 270.65, 0.0, 110.9063),
        (51000.0, 270.65, -0.0028, 66.93887),
        (71000.0, 214.65, -0.002, 3.956420),
        (84852.0, 186.946, 0.0, 0.373380),
    ]
    R = 287.05287
    if h >= 86000.0:
        return 0.0
    b = layers[0]
    for lay in layers:
        if h >= lay[0]:
            b = lay
        else:
            break
    hb, Tb, Lb, Pb = b
    dh = h - hb
    if abs(Lb) < 1e-12:
        T = Tb
        P = Pb * math.exp(-G0 * dh / (R * Tb))
    else:
        T = Tb + Lb * dh
        P = Pb * (T / Tb) ** (-G0 / (R * Lb))
    return P / (R * T)

def fix_v08_catch_json(site):
    p = os.path.join(site, "data", "ss16_catch.json")
    d = json.load(open(p, encoding="utf-8"))
    v = d["vehicles"]["ship"]
    ts = v["t"]; sp = v["speed_kmh"]; al = v["alt_km"]; ss = v["speed_status"]
    pg = v["proper_g"]; q = v["q_kpa"]
    n = len(ts)
    reclassified = 0
    for i in range(n):
        if 80935 <= ts[i] <= 81036 and ss[i] == "frozen" and sp[i] is not None:
            ss[i] = "read"
            reclassified += 1
    # Compute q_kpa and proper_g on 80935..81036 using 5-point smoothed dv/dt and dh/dt
    filled_gq = 0
    for i in range(n):
        if not (80935 <= ts[i] <= 81036):
            continue
        if sp[i] is None or al[i] is None:
            continue
        v_ms = sp[i] / 3.6
        rho = ussa76_density(al[i])
        q[i] = round(0.5 * rho * v_ms * v_ms / 1000.0, 6)
        # Centered 4-second window for smooth dv/dt & dh/dt
        lo = max(0, i - 2)
        hi = min(n - 1, i + 2)
        while hi > i and (sp[hi] is None or ss[hi] != "read"):
            hi -= 1
        while lo < i and (sp[lo] is None or ss[lo] != "read"):
            lo += 1
        dt = ts[hi] - ts[lo]
        if dt >= 1 and sp[hi] is not None and sp[lo] is not None and al[hi] is not None and al[lo] is not None:
            dv_dt = ((sp[hi] - sp[lo]) / 3.6) / dt
            dh_dt = ((al[hi] - al[lo]) * 1000.0) / dt
            sin_gamma = max(-1.0, min(1.0, dh_dt / max(1.0, v_ms)))
            pg[i] = round((dv_dt / G0) + sin_gamma, 7)
            filled_gq += 1
    open(p, "w", encoding="utf-8").write(json.dumps(d, separators=(",", ":"), ensure_ascii=False))
    print(f"  [V-08] ss16_catch.json: reclassified={reclassified}, filled_gq={filled_gq}")

def fix_u01_ss16_json(site):
    p = os.path.join(site, "data", "ss16.json")
    d = json.load(open(p, encoding="utf-8"))
    changed = 0
    for ev in d.get("events", []):
        if ev.get("vehicle") == "ship" and ev.get("key") in ("seco", "apogee"):
            if ev.get("time_uncertainty_s") != 3:
                ev["time_uncertainty_s"] = 3
                ev["time_uncertainty_basis"] = "includes +2.2 s SpaceX broadcast clock shift after T+07:35 (rounded up to +/-3 s)"
                changed += 1
    if changed:
        open(p, "w", encoding="utf-8").write(json.dumps(d, separators=(",", ":"), ensure_ascii=False))
    print(f"  [U-01] ss16.json updated {changed} ship events to +/-3 s (size={os.path.getsize(p)} bytes)")

def fix_v14_ss16_report(site):
    p = os.path.join(site, "flights", "ss16", "index.html")
    h = open(p, encoding="utf-8").read()
    orig = h
    h = h.replace(
        "The roughly 21 hour coast in between has no telemetry and is not interpolated.",
        "The 21 h 50 min coast gap (T+00:10:06 to T+22:00:20) has no webcast telemetry and is not interpolated. Because the two-body perigee estimate above (-175 to 26 km) is computed solely from the T+00:08:07 SECO state with no post-SECO telemetry, either an unrecorded orbital burn occurred after webcast telemetry ended at T+00:10:06, or that SECO-only ballistic estimate does not describe the final coast orbit.",
    )
    if h != orig:
        open(p, "w", encoding="utf-8").write(h)
        print("  [V-14] flights/ss16/index.html updated with 21 h 50 min gap & perigee reconciliation")
    else:
        print("  [V-14] flights/ss16/index.html already updated or pattern not matched")

def fix_t08_catch_tool(site):
    p = os.path.join(site, "data", "ss16_catch.json")
    raw = open(p, encoding="utf-8").read()
    if "flightreplay 1.1.0" in raw:
        open(p, "w", encoding="utf-8").write(raw.replace("flightreplay 1.1.0", "flightreplay 1.2"))
        print("  [T-08] ss16_catch.json tool version 1.1.0 -> 1.2")
    else:
        print("  [T-08] ss16_catch.json tool version already 1.2")

def fix_t08_tool_versions(site):
    idx = json.load(open(os.path.join(site, "data", "index.json"), encoding="utf-8"))
    updated = 0
    for e in idx:
        if e.get("partial_replay"):
            continue
        jp = os.path.join(site, e["file"]) if os.path.exists(os.path.join(site, e["file"])) else os.path.join(site, "data", e["name"] + ".json")
        raw = open(jp, encoding="utf-8").read()
        if "flightreplay 1.1.0" in raw or '"1.1.0"' in raw:
            raw2 = raw.replace("flightreplay 1.1.0", "flightreplay 1.2").replace('"1.1.0"', '"1.2"')
            open(jp, "w", encoding="utf-8").write(raw2)
            updated += 1
    print(f"  [T-08] unified tool version 1.1.0 -> 1.2 in {updated} data JSON files")

def fix_v11_llms_txt(site):
    lp = os.path.join(site, "llms.txt")
    if not os.path.exists(lp):
        return
    txt = open(lp, encoding="utf-8").read()
    idx = json.load(open(os.path.join(site, "data", "index.json"), encoding="utf-8"))
    api = json.load(open(os.path.join(site, "api", "flights.json"), encoding="utf-8"))
    vidx = json.load(open(os.path.join(site, "verify", "index.json"), encoding="utf-8"))
    tot = vidx.get("totals", {})
    n_pf = tot.get("flights", 9)
    n_ok = tot.get("exact_matches", 221)
    n_cmp = tot.get("hud_fields_compared", 234)
    w_cnt = len(api.get("flights", []))
    t_cnt = len(idx)

    # Fix overclaiming summary line: no flight is Fully Assessed, so do not say "verified".
    # Name every launch family in the catalog, derived from data/index.json.
    txt = txt.replace("replaying verified telemetry", "replaying public webcast-read launch telemetry")
    fam_names = {"falcon": "Falcon 9", "starship": "Starship", "electron": "Electron", "newglenn": "New Glenn"}
    fams = []
    for e in idx:
        f = e.get("family")
        if f in fam_names and fam_names[f] not in fams:
            fams.append(fam_names[f])
    order = ["Starship", "Falcon 9", "Electron", "New Glenn"]
    fams = [f for f in order if f in fams]
    fam_txt = ", ".join(fams[:-1]) + " and " + fams[-1] if len(fams) > 1 else "".join(fams)
    txt = txt.replace(
        "replaying verified SpaceX Starship and Falcon 9 launch telemetry read directly from public webcast overlays.",
        f"replaying {fam_txt} launch telemetry read directly from public webcast overlays, plus NASA flight-report replays of Artemis I and Apollo 11. No flight is Fully Assessed.",
    )
    # Sync Source Proof counts with verify/index.json
    txt = re.sub(r"\b124 of 134\b", f"{n_ok} of {n_cmp}", txt)
    txt = re.sub(r"across 7 flights", f"across {n_pf} flights", txt)
    # T-08: unify version to 1.2, remove v1.0 & Zenodo v1.1 pending line
    txt = txt.replace("v1.0", "v1.2")
    txt = re.sub(r"Zenodo DOI pending v1\.1 release", "Version 1.2 (CC-BY-4.0 data, MIT code)", txt)
    # F-24/F-49: no SpaceX-only disclaimer
    txt = txt.replace(
        "is not SpaceX data, and is not affiliated with or endorsed by SpaceX",
        "is not official launch provider data, and is not affiliated with or endorsed by SpaceX, Rocket Lab, Blue Origin, ULA, or NASA",
    )
    txt = txt.replace("not SpaceX data", "not official launch provider data")
    # Keep header counts synced (preserve NASA flight-report count and wording)
    nasa_cnt = max(0, t_cnt - w_cnt)
    txt = re.sub(
        r"(## Webcast Telemetry Catalog \()\d+( webcast-read flights; plus )\d+( NASA flight-report replays [^,]+ in the 3D viewer, )\d+( total\))",
        lambda m: f"{m.group(1)}{w_cnt}{m.group(2)}{nasa_cnt}{m.group(3)}{t_cnt}{m.group(4)}",
        txt,
    )
    open(lp, "w", encoding="utf-8").write(txt)
    print(f"  [V-11/T-08/F-24] llms.txt synced (webcast={w_cnt}, total={t_cnt}, proof={n_ok}/{n_cmp} across {n_pf} flights, version 1.2)")

def main():
    if len(sys.argv) < 2:
        print("Usage: postprocess_batch2_data.py <site_dir>")
        sys.exit(1)
    site = sys.argv[1]
    print(f"Running Batch 2 data/report post-processor in {site} ...")
    fix_v08_catch_json(site)
    fix_u01_ss16_json(site)
    fix_v14_ss16_report(site)
    fix_t08_tool_versions(site)
    fix_t08_catch_tool(site)
    fix_v11_llms_txt(site)
    print("Batch 2 data/report post-processing complete.")

if __name__ == "__main__":
    main()
