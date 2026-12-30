#!/workspace/flight-replay/venv/bin/python3
"""Trim post-SECO overlay-off tail and booster-loss frozen tail on New Glenn v3 runs,
apply tight 4.5 km/s altitude spike filter (marking replaced points as 'filled'),
recompute physics & telemetry.csv (with video_t_s last), and write to output dir."""
import argparse, csv, json, math, os
import numpy as np
from scipy.signal import savgol_filter

G0, R_E = 9.80665, 6371.0

def rho_ussa76(h_km):
    if h_km < 0: h_km = 0.0
    if h_km > 150: return 0.0
    layers = [(0,1.225,8.5),(11,0.3639,6.34),(20,0.08803,6.68),(32,0.01322,7.10),
              (47,0.001427,7.92),(51,0.0008616,7.92),(71,0.0000642,6.2),(86,0.000006958,5.8)]
    h0, r0, H = layers[0]
    for lh, lr, lH in layers:
        if h_km >= lh: h0, r0, H = lh, lr, lH
    return r0 * math.exp(-(h_km - h0) / H)

def recompute_vehicle(t_list, spd_in, alt_in, spd_st_in, alt_st_in, site, az_deg, max_spd_step, max_spd, max_alt_step, max_alt):
    n = len(t_list)
    def clean(vals, st_in, step, vmax):
        arr = list(vals)
        st = list(st_in)
        spikes = 0
        for i, v in enumerate(arr):
            if v is not None and (v < 0 or v > vmax):
                arr[i] = None; st[i] = "absent"; spikes += 1
        for _ in range(3):
            for i in range(n):
                if arr[i] is None: continue
                win = [arr[j] for j in range(max(0, i - 4), min(n, i + 5)) if j != i and arr[j] is not None]
                if len(win) >= 3:
                    med = float(np.median(win))
                    if abs(arr[i] - med) > step:
                        arr[i] = None; st[i] = "absent"; spikes += 1
        valid = [i for i, v in enumerate(arr) if v is not None]
        if valid and len(valid) < n:
            interp = np.interp(range(n), valid, [arr[i] for i in valid])
            for i in range(n):
                if arr[i] is None:
                    arr[i] = round(float(interp[i]), 3)
                    st[i] = "filled"
        return arr, st, spikes

    spd, spd_st, spd_sp = clean(spd_in, spd_st_in, max_spd_step, max_spd)
    alt, alt_st, alt_sp = clean(alt_in, alt_st_in, max_alt_step, max_alt)

    spd_np = np.array(spd, dtype=float)
    alt_np = np.array(alt, dtype=float)
    v_ms = spd_np / 3.6
    h_m = alt_np * 1000.0
    win = 7 if n >= 7 else (n if n % 2 == 1 else max(3, n - 1))
    dv_dt = savgol_filter(v_ms, win, 2, deriv=1, delta=1.0)
    dh_dt = savgol_filter(h_m, win, 2, deriv=1, delta=1.0)

    az_rad = math.radians(az_deg)
    lat0_rad = math.radians(site["lat"])
    lon0_rad = math.radians(site["lon"])

    accel_g, proper_g, gamma_deg, q_kpa = [], [], [], []
    downrange_km, lat_arr, lon_arr = [0.0], [site["lat"]], [site["lon"]]
    dh_viol = 0
    for i in range(n):
        ag = float(dv_dt[i] / G0)
        v = float(v_ms[i])
        vh = float(dh_dt[i])
        if v < 5.0:
            gam = 90.0 if vh >= 0 else -90.0
        else:
            ratio = vh / v
            if abs(ratio) > 1.15 and i > 10:
                dh_viol += 1
            ratio = max(-1.0, min(1.0, ratio))
            gam = math.degrees(math.asin(ratio))
        g_local = G0 * (R_E / (R_E + max(0.0, alt_np[i]))) ** 2
        pg = ag + (g_local / G0) * math.sin(math.radians(gam))
        rho = rho_ussa76(float(alt_np[i]))
        q = 0.5 * rho * v * v / 1000.0
        accel_g.append(round(ag, 3))
        proper_g.append(round(pg, 3))
        gamma_deg.append(round(gam, 2))
        q_kpa.append(round(q, 3))
        if i > 0:
            v_horiz = max(0.0, v * math.cos(math.radians(gam)))
            ds_km = (v_horiz / 1000.0) * (R_E / (R_E + max(0.0, alt_np[i])))
            dr = downrange_km[-1] + ds_km
            downrange_km.append(round(dr, 3))
            ang = dr / R_E
            lat_r = math.asin(math.sin(lat0_rad) * math.cos(ang) + math.cos(lat0_rad) * math.sin(ang) * math.cos(az_rad))
            lon_r = lon0_rad + math.atan2(math.sin(az_rad) * math.sin(ang) * math.cos(lat0_rad), math.cos(ang) - math.sin(lat0_rad) * math.sin(lat_r))
            lat_arr.append(round(math.degrees(lat_r), 4))
            lon_arr.append(round(math.degrees(lon_r), 4))

    veh = {
        "t": t_list,
        "speed_kmh": [round(float(x), 1) for x in spd],
        "alt_km": [round(float(x), 2) for x in alt],
        "alt_status": alt_st,
        "speed_status": spd_st,
        "accel_g": accel_g,
        "proper_g": proper_g,
        "g_overlay": [None] * n,
        "gamma_deg": gamma_deg,
        "q_kpa": q_kpa,
        "downrange_km": downrange_km,
        "lat": lat_arr,
        "lon": lon_arr,
        "g_status": ["model"] * n,
        "track_status": ["model"] * n,
    }
    stats = {
        "n": n,
        "spd_read_pct": round(100.0 * sum(1 for x in spd_st if x == "read") / max(1, n), 2),
        "alt_read_pct": round(100.0 * sum(1 for x in alt_st if x == "read") / max(1, n), 2),
        "spd_spikes": spd_sp,
        "alt_spikes": alt_sp,
        "max_proper_g": round(float(max(proper_g)), 3),
        "min_proper_g": round(float(min(proper_g)), 3),
        "dh_viol": dh_viol,
    }
    return veh, stats

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--dst", required=True)
    ap.add_argument("--s1-end", type=int, required=True)
    ap.add_argument("--s2-end", type=int, required=True)
    ap.add_argument("--booster-lost", action="store_true")
    ap.add_argument("--gcat-tag", required=True)
    ap.add_argument("--launch-utc", required=True)
    ap.add_argument("--launch-utc-source", required=True)
    ap.add_argument("--title", default=None)
    a = ap.parse_args()

    os.makedirs(a.dst, exist_ok=True)
    d = json.load(open(os.path.join(a.src, "telemetry.json")))
    m = d["meta"]
    if a.title:
        m["title"] = a.title
    m["gcat_tag"] = a.gcat_tag
    m["launch_utc"] = a.launch_utc
    m["launch_utc_source"] = a.launch_utc_source
    site = m["site"]
    az = float(m.get("azimuth_deg", 90.0))

    s1_raw = d["vehicles"]["stage1"]
    s2_raw = d["vehicles"]["stage2"]
    n1 = min(len(s1_raw["t"]), a.s1_end + 1)
    n2 = min(len(s2_raw["t"]), a.s2_end + 1)

    veh_s1, st_s1 = recompute_vehicle(
        s1_raw["t"][:n1], s1_raw["speed_kmh"][:n1], s1_raw["alt_km"][:n1],
        s1_raw["speed_status"][:n1], s1_raw["alt_status"][:n1],
        site, az, max_spd_step=500.0, max_spd=12000.0, max_alt_step=4.5, max_alt=250.0
    )
    veh_s2, st_s2 = recompute_vehicle(
        s2_raw["t"][:n2], s2_raw["speed_kmh"][:n2], s2_raw["alt_km"][:n2],
        s2_raw["speed_status"][:n2], s2_raw["alt_status"][:n2],
        site, az, max_spd_step=600.0, max_spd=32000.0, max_alt_step=4.5, max_alt=500.0
    )

    d["vehicles"]["stage1"] = veh_s1
    d["vehicles"]["stage2"] = veh_s2

    # Rebuild events cleanly
    events = [{"key": "liftoff", "label": "Liftoff", "t": 0, "value": None, "vehicle": "stage1",
               "method": "mission clock zero from webcast MET bar"}]
    q_slice = veh_s1["q_kpa"][:min(151, len(veh_s1["q_kpa"]))]
    mq = max(q_slice); mqt = q_slice.index(mq)
    events.append({"key": "max_q", "label": "Max Q", "t": mqt, "value": round(mq, 2), "vehicle": "stage1",
                   "method": "peak USSA76 dynamic pressure in T+0..150 s; value kPa"})
    meco_t = None
    for i in range(120, min(250, len(veh_s1["proper_g"]) - 5)):
        if veh_s1["proper_g"][i] > 1.2 and min(veh_s1["proper_g"][i+1:i+6]) < 0.5:
            meco_t = i; break
    if meco_t is not None:
        events.append({"key": "meco", "label": "MECO", "t": meco_t, "value": round(veh_s1["speed_kmh"][meco_t], 1), "vehicle": "stage1",
                       "method": "first sustained proper_g > 1.2 followed within 5 s by < 0.5; value km/h"})
    orig_sep = next((e for e in d.get("events", []) if e.get("key") == "stage_sep"), None)
    sep_t = orig_sep["t"] if orig_sep else 195
    events.append({"key": "stage_sep", "label": "Stage separation / GS2 telemetry active", "t": sep_t,
                   "value": round(veh_s2["speed_kmh"][sep_t], 1), "vehicle": "stage2",
                   "method": "GS2 telemetry activation on webcast bar; value km/h"})
    ap_s1 = max(veh_s1["alt_km"]); ap_s1_t = veh_s1["alt_km"].index(ap_s1)
    events.append({"key": "apogee", "label": "Apogee (Stage 1)", "t": ap_s1_t, "value": round(ap_s1, 1), "vehicle": "stage1",
                   "method": "Stage 1 maximum altitude; value km"})
    if not a.booster_lost:
        # Find landing where speed drops to <= 5 km/h after T+400
        land_t = next((i for i in range(400, len(veh_s1["speed_kmh"])) if veh_s1["speed_kmh"][i] <= 5.0), len(veh_s1["speed_kmh"]) - 1)
        events.append({"key": "landing", "label": "Booster landing (Jacklyn)", "t": land_t, "value": 0.0, "vehicle": "stage1",
                       "method": "Stage 1 speed reaches zero at touchdown"})

    seco_t = None
    for i in range(600, len(veh_s2["proper_g"]) - 5):
        if veh_s2["proper_g"][i] > 1.0 and max(veh_s2["proper_g"][i+1:i+6]) < 0.35:
            seco_t = i; break
    if seco_t is None:
        # fallback: first t >= 650 where speed stops rising (< 5 km/h/s for 5s)
        for i in range(650, len(veh_s2["speed_kmh"]) - 5):
            if veh_s2["speed_kmh"][i] > 25000 and all(abs(veh_s2["speed_kmh"][j+1] - veh_s2["speed_kmh"][j]) < 10.0 for j in range(i, i+5)):
                seco_t = i; break
    if seco_t is not None:
        events.append({"key": "seco", "label": "SECO", "t": seco_t, "value": round(veh_s2["speed_kmh"][seco_t], 1), "vehicle": "stage2",
                       "method": "GS2 proper_g drops below 0.35 after sustained burn; value km/h"})
    pk = max(veh_s2["speed_kmh"]); pkt = veh_s2["speed_kmh"].index(pk)
    events.append({"key": "peak_speed", "label": "Peak speed (Stage 2)", "t": pkt, "value": round(pk, 1), "vehicle": "stage2",
                   "method": "Stage 2 maximum speed; value km/h"})
    d["events"] = events

    passed = (
        st_s1["spd_read_pct"] > 90 and st_s1["alt_read_pct"] > 90 and
        st_s2["spd_read_pct"] > 90 and st_s2["alt_read_pct"] > 90 and
        st_s1["max_proper_g"] <= 6.0 and st_s1["min_proper_g"] >= -8.0 and
        st_s2["max_proper_g"] <= 6.0 and st_s2["min_proper_g"] >= -6.0 and
        st_s1["dh_viol"] <= 5 and st_s2["dh_viol"] <= 5
    )
    m["physics_validation"] = {
        "passed": passed,
        "stage1": st_s1,
        "stage2": st_s2,
        "trim_note": (
            f"Stage 1 trimmed at T+{a.s1_end}s" + (" (booster telemetry froze during reentry burn / booster loss)" if a.booster_lost else "") +
            f"; Stage 2 trimmed at T+{a.s2_end}s (overlay off after SECO)."
        ),
    }

    # Check warnings
    d["warnings"] = [w for w in d.get("warnings", []) if "frozen" not in w.lower()]
    if a.booster_lost:
        d["warnings"].append(f"Stage 1 booster telemetry froze at T+{a.s1_end}s during reentry burn (booster lost); track ends at T+{a.s1_end}s.")

    t_out = os.path.join(a.dst, "telemetry.json")
    open(t_out, "w").write(json.dumps(d, indent=2))

    # Write insights.json matching bo_newglenn_ng2.insights.json
    ins = {
        "schema": "flightreplay-insights/1",
        "flight": m["name"],
        "family": "newglenn",
        "baseline_size": 1,
        "events": {},
        "notes": [
            "Public webcast overlay OCR only; not official provider telemetry and not affiliated with Rocket Lab or Blue Origin."
        ],
    }
    open(os.path.join(a.dst, "insights.json"), "w").write(json.dumps(ins, indent=2))

    # Write telemetry.csv with video_t_s as last column (matching bo_newglenn_ng2)
    clk_off = int(round(m["clock_offset_s"]))
    csv_out = os.path.join(a.dst, "telemetry.csv")
    with open(csv_out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t_s", "stage", "speed_kmh", "alt_km", "proper_g", "q_kpa", "tainted", "provenance", "video_t_s"])
        for st_name in ("stage1", "stage2"):
            v = d["vehicles"][st_name]
            for i in range(len(v["t"])):
                t_val = v["t"][i]
                sst = v["speed_status"][i]
                ast = v["alt_status"][i]
                tainted = 0 if (sst == "read" and ast == "read") else 1
                prov = f"speed:{sst};alt:{ast}"
                w.writerow([t_val, st_name, v["speed_kmh"][i], v["alt_km"][i], v["proper_g"][i], v["q_kpa"][i], tainted, prov, clk_off + t_val])

    print(f"Trimmed {m['name']}: passed={passed}")
    print("  S1:", st_s1)
    print("  S2:", st_s2)
    print("  events:", [(e["key"], e["t"], e["value"]) for e in events])

if __name__ == "__main__":
    main()
