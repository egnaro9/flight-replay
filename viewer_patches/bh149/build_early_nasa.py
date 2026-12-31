#!/usr/bin/env python3
"""Build Saturn I NASA flight-report replays from official checkpoint tables."""
import json, math, pathlib, sys
sys.path.insert(0, "/workspace/flight-replay-archive/saturnv_build")
from build_saturnv_12 import (
    ussa76_rho, ussa76_sound_ms, pchip_eval, space_to_earth_fixed_ms,
    build_vehicle_series, check_no_dashes, R_EARTH_KM,
)

OUT = pathlib.Path("/workspace/flight-replay-archive/early_nasa_build/generated_json")
OUT.mkdir(parents=True, exist_ok=True)

LC37B = (28.5319, -80.5649, "LC-37B, Cape Kennedy, FL")
LC34 = (28.5219, -80.5612, "LC-34, Cape Kennedy, FL")
LC39B = (28.6272, -80.6208, "LC-39B, Kennedy Space Center, FL")

def kmh(ms):
    return ms * 3.6

def mach_speed_kmh(alt):
    return ussa76_sound_ms(alt) * 3.6

def maxq_speed_kmh(q_ncm2, alt):
    q_pa = q_ncm2 * 10000.0
    return math.sqrt(2.0 * q_pa / max(1e-9, ussa76_rho(alt))) * 3.6

def series_from_anchors(anchors, site, az, t_start, t_end):
    anchors = sorted(anchors, key=lambda a: a["t"])
    ts_a = [a["t"] for a in anchors]
    assert all(ts_a[i] < ts_a[i+1] for i in range(len(ts_a)-1)), ts_a
    ts = list(range(int(round(t_start)), int(round(t_end)) + 1))
    alt = pchip_eval(ts_a, [a["alt"] for a in anchors], ts)
    spd = pchip_eval(ts_a, [a["spd"] for a in anchors], ts)
    dr = pchip_eval(ts_a, [a["dr"] for a in anchors], ts)
    v = build_vehicle_series(ts, spd, alt, site[0], site[1], az, downrange_override=dr)
    v["proper_g"] = [None] * len(ts)
    return v

def fill_dr(anchors):
    known = [(a["t"], a["dr"]) for a in anchors if a["dr"] is not None]
    kt = [k[0] for k in known]
    kd = [k[1] for k in known]
    for a in anchors:
        if a["dr"] is None:
            a["dr"] = pchip_eval(kt, kd, [a["t"]])[0]
    return anchors

def ev(key, label, t, value, vehicle, method):
    return {"key": key, "label": label, "t": int(round(t)), "value": value, "vehicle": vehicle, "method": method}

ASSUME_COMMON = [
    "Anchor milestones come directly from actual post-flight values in the cited NASA tables.",
    "Where the table prints Earth-fixed velocity, that printed value is used. Where only space-fixed velocity is printed, it is converted to Earth-relative km/h by Earth-rotation vector subtraction using the printed flight-path angle and heading.",
    "Mach 1 speed is the USSA76 speed of sound at the official Mach 1 altitude, and Max Q speed is derived from the official dynamic pressure and altitude, matching the Saturn V flight-report builder. These two speeds are derived, not printed velocities.",
    "1 Hz curves between official NASA table anchor points use monotone cubic Hermite (PCHIP) interpolation with no overshoot; dynamic pressure uses USSA76 atmospheric density.",
    "No synced webcast proof is attached because archival launch films are edited multi-camera compilations rather than a continuous real-time ascent telemetry overlay.",
]

def pack(slug, meta, events, s1, s2):
    doc = {
        "schema": "flightreplay/1",
        "meta": meta,
        "warnings": [],
        "events": events,
        "events_withheld": [],
        "vehicles": {"stage1": s1, "stage2": s2},
        "fills": {"speed": [], "alt": []},
        "anomalies": {
            "status": "unavailable",
            "reason": "Historical NASA flight-report telemetry (no webcast OCR baseline).",
            "flags": [],
            "incomplete": [],
            "ok": False,
        },
    }
    raw = json.dumps(doc, separators=(",", ":"), ensure_ascii=False)
    check_no_dashes(raw, slug)
    (OUT / (slug + ".json")).write_text(raw, encoding="utf-8")

def build_two_stage(cfg):
    site = cfg["site"]
    az = cfg["az"]
    s1 = [{"t": 0.0, "alt": 0.0, "spd": 0.0, "dr": 0.0}]
    if cfg.get("mach1"):
        t, alt = cfg["mach1"]
        s1.append({"t": t, "alt": alt, "spd": mach_speed_kmh(alt), "dr": None})
    if cfg.get("maxq"):
        t, q, alt = cfg["maxq"]
        s1.append({"t": t, "alt": alt, "spd": maxq_speed_kmh(q, alt), "dr": None})
    s1.extend(cfg["s1_pts"])
    if cfg.get("s1_apex"):
        s1.append(cfg["s1_apex"])
    fill_dr(s1)
    v1 = series_from_anchors(s1, site, az, 0, s1[-1]["t"])
    s2 = [dict(p) for p in cfg["s2_pts"]]
    if cfg.get("coast_s"):
        last = s2[-1]
        dt = cfg["coast_s"]
        ddr = (last["spd"] / 3.6) * dt / 1000.0 * (R_EARTH_KM / (R_EARTH_KM + last["alt"]))
        s2.append({"t": last["t"] + dt, "alt": last["alt"], "spd": last["spd"], "dr": last["dr"] + ddr})
    v2 = series_from_anchors(s2, site, az, s2[0]["t"], s2[-1]["t"])
    return v1, v2

def emit(cfg, seco_label, ieco_label, oeco_label, insertion=True):
    v1, v2 = build_two_stage(cfg)
    rep = cfg["report"]
    events = [ev("liftoff", "Liftoff (Range Zero)", 0, None, "stage1", "NASA %s Range Zero (%s UTC)" % (rep, cfg["launch_utc"]))]
    if cfg.get("maxq"):
        t, q, alt = cfg["maxq"]
        events.append(ev("max_q", "Max Q", t, round(q * 10.0, 2), "stage1", "NASA %s significant events actual (%.3f N/cm^2 = %.2f kPa at %.2f km)" % (rep, q, q * 10.0, alt)))
    events += [
        ev("s1_ceco", ieco_label, cfg["ieco"][0], round(kmh(cfg["ieco"][1]), 1), "stage1", "NASA %s %s actual (T+%.2f s)" % (rep, cfg["cite_cut"], cfg["ieco"][0])),
        ev("meco", oeco_label, cfg["oeco"][0], round(kmh(cfg["oeco"][1]), 1), "stage1", "NASA %s %s actual (T+%.2f s)" % (rep, cfg["cite_cut"], cfg["oeco"][0])),
        ev("stage_sep", "First stage cutoff, upper stage start", cfg["oeco"][0], round(kmh(cfg["oeco"][1]), 1), "stage2", "NASA %s %s actual outboard cutoff (T+%.2f s). Upper stage series starts at this measured cutoff state." % (rep, cfg["cite_cut"], cfg["oeco"][0])),
    ]
    if cfg.get("s1_apex"):
        ap = cfg["s1_apex"]
        events.append(ev("apogee", "First stage apex", ap["t"], round(ap["alt"], 2), "stage1", "NASA %s significant events actual (T+%.1f s, %.2f km, %.1f km range)" % (rep, ap["t"], ap["alt"], ap["dr"])))
    events.append(ev("seco", seco_label, cfg["seco"][0], round(kmh(cfg["seco"][1]), 1), "stage2", "NASA %s %s actual (T+%.3f s)" % (rep, cfg["cite_cut"], cfg["seco"][0])))
    if insertion:
        events.append(ev("orbit_ins", "Orbital insertion", cfg["ins"][0], round(cfg["ins"][1], 2), "stage2", "NASA %s insertion table actual (T+%.3f s, %.2f km)" % (rep, cfg["ins"][0], cfg["ins"][1])))
    assumptions = list(ASSUME_COMMON) + [cfg["notes"]]
    meta = {
        "name": cfg["slug"],
        "title": cfg["title"],
        "provider": "NASA",
        "vehicle": cfg["vehicle"],
        "family": cfg["family"],
        "mission": cfg["mission"],
        "gcat_tag": cfg["gcat"],
        "launch_utc": cfg["launch_utc"],
        "launch_utc_source": cfg["launch_src"],
        "site": {"name": cfg["site"][2], "lat": cfg["site"][0], "lon": cfg["site"][1]},
        "azimuth_deg": cfg["az"],
        "data_source_type": "nasa_flight_report",
        "vehicle_labels": cfg["labels"],
        "source_url": cfg["source_url"],
        "sources": cfg["sources"],
        "provenance": cfg["provenance"],
        "assumptions": assumptions,
        "tool": "early_nasa_build/build_early_nasa.py (NASA %s)" % rep,
    }
    pack(cfg["slug"], meta, events, v1, v2)
    print(cfg["slug"], "s1", len(v1["t"]), "t_end", v1["t"][-1], "s2", len(v2["t"]), "end_alt", v2["alt_km"][-1], "end_v", v2["speed_kmh"][-1], "maxq", max(v1["q_kpa"]))

def ef_from_sf_earth_angles(vs, elev, az, alt_km, lat_deg):
    """Earth-fixed speed from space-fixed speed when elevation and azimuth are Earth-fixed."""
    g=math.radians(elev); a=math.radians(az)
    r=(6371.0+alt_km)*1000.0
    vrot=7.2921159e-5*r*math.cos(math.radians(lat_deg))
    b=2*math.cos(g)*math.sin(a)*vrot
    c=vrot*vrot-vs*vs
    return (-b+math.sqrt(b*b-4*c))/2

sa7_ieco_efv = ef_from_sf_earth_angles(2845.8, 30.61, 105.43, 65.65, 28.53)

flights = []

flights.append(dict(
    slug="sa6", title="SA-6 Saturn I (May 28 1964)", vehicle="Saturn I (SA-6)",
    family="saturn1", mission="SA-6 (Apollo boilerplate BP-13)", gcat="1964-025",
    launch_utc="1964-05-28T17:07:00Z", launch_src="GCAT 1964-025",
    site=LC37B, az=105.7, report="MPR-SAT-FE-64-18",
    source_url="https://klabs.org/history/history_docs/jsc_t/sa06_launch_results.pdf",
    sources=[
        {"label": "NASA Results of the Sixth Saturn I Launch Vehicle Test Flight SA-6 (MPR-SAT-FE-64-18, Tables 5-I and 5-III)", "url": "https://klabs.org/history/history_docs/jsc_t/sa06_launch_results.pdf"},
        {"label": "GCAT Launch Catalog (1964-025)", "url": "https://planet4589.org/space/gcat/data/cat/launch.html"},
    ],
    provenance="Official public-domain NASA historical flight-report telemetry reconstructed from Results of the Sixth Saturn I Launch Vehicle Test Flight (MPR-SAT-FE-64-18, Tables 5-I and 5-III). Not webcast OCR. Not affiliated with or endorsed by NASA.",
    mach1=(54.7, 6.76), maxq=None,
    s1_pts=[
        {"t": 117.28, "alt": 39.97, "spd": kmh(1496.50), "dr": 37.04},
        {"t": 143.21, "alt": 64.10, "spd": kmh(2403.97), "dr": 80.03},
        {"t": 149.23, "alt": 70.69, "spd": kmh(2551.0), "dr": 93.36},
    ],
    s1_apex=None,
    s2_pts=[
        {"t": 149.23, "alt": 70.69, "spd": kmh(2551.0), "dr": 93.36},
        {"t": 674.86, "alt": 182.72, "spd": kmh(7404.47), "dr": 2054.34},
        {"t": 684.86, "alt": 182.76, "spd": kmh(7404.47), "dr": 2126.24},
    ],
    coast_s=30.0, cite_cut="Table 5-I",
    notes="SA-6 Table 5-II significant events are too faint for Max Q and spent-stage apex, so stage 1 ends at outboard cutoff and Max Q is omitted. Mach 1 time 54.7 s and altitude 6.76 km were read from the faint Table 5-II and are consistent with SA-7 through SA-10. Insertion Earth-fixed speed is held at the printed S-IV cutoff Earth-fixed speed because Table 5-III prints space-fixed insertion speed only.",
    ieco=(143.21, 2403.97), oeco=(149.23, 2551.0), seco=(674.86, 7404.47), ins=(684.86, 182.76),
    labels={"stage1": "Saturn I S-I", "stage2": "S-IV + Apollo boilerplate"},
))

flights.append(dict(
    slug="sa7", title="SA-7 Saturn I (Sep 18 1964)", vehicle="Saturn I (SA-7)",
    family="saturn1", mission="SA-7 (Apollo boilerplate BP-15)", gcat="1964-057",
    launch_utc="1964-09-18T16:22:43Z", launch_src="GCAT 1964-057",
    site=LC37B, az=105.5, report="MPR-SAT-FE-64-19",
    source_url="https://klabs.org/history/history_docs/jsc_t/results_of_saturn_I_sa7_launch.pdf",
    sources=[
        {"label": "NASA Results of the Seventh Saturn I Launch Vehicle Test Flight SA-7 (MPR-SAT-FE-64-19, Tables 5-I, 5-II and 5-V)", "url": "https://klabs.org/history/history_docs/jsc_t/results_of_saturn_I_sa7_launch.pdf"},
        {"label": "GCAT Launch Catalog (1964-057)", "url": "https://planet4589.org/space/gcat/data/cat/launch.html"},
    ],
    provenance="Official public-domain NASA historical flight-report telemetry reconstructed from Results of the Seventh Saturn I Launch Vehicle Test Flight (MPR-SAT-FE-64-19, Tables 5-I, 5-II and 5-V). Not webcast OCR. Not affiliated with or endorsed by NASA.",
    mach1=(55.265, 7.18), maxq=(73.0, 3.680, 13.53),
    s1_pts=[
        {"t": 141.54, "alt": 65.65, "spd": kmh(sa7_ieco_efv), "dr": 75.87},
        {"t": 147.64, "alt": 72.90, "spd": kmh(2697.4), "dr": 89.95},
    ],
    s1_apex={"t": 293.000, "alt": 159.41, "spd": kmh(2360.1), "dr": 428.05},
    s2_pts=[
        {"t": 147.64, "alt": 72.90, "spd": kmh(2697.4), "dr": 89.95},
        {"t": 621.375, "alt": 184.11, "spd": kmh(7403.2), "dr": 2084.84},
        {"t": 631.375, "alt": 184.35, "spd": kmh(7403.2), "dr": 2156.82},
    ],
    coast_s=30.0, cite_cut="Table 5-I",
    notes="SA-7 Table 5-I inboard cutoff Earth-fixed velocity is blank on the scan. It is derived from the printed space-fixed velocity 2845.8 m/s, Earth-fixed elevation 30.61 deg and azimuth 105.43 deg. Outboard cutoff Earth-fixed velocity is read as 2697.4 m/s because the printed actual minus nominal difference is 39.4 m/s above the nominal 2658.0 m/s. Stage 1 includes the official S-I apex and stops there because impact speed is not tabulated. Insertion Earth-fixed speed is held at the printed S-IV cutoff Earth-fixed speed.",
    ieco=(141.54, sa7_ieco_efv), oeco=(147.64, 2697.4), seco=(621.375, 7403.2), ins=(631.375, 184.35),
    labels={"stage1": "Saturn I S-I", "stage2": "S-IV + Apollo boilerplate"},
))

flights.append(dict(
    slug="sa8", title="SA-8 Saturn I (May 25 1965)", vehicle="Saturn I (SA-8)",
    family="saturn1", mission="SA-8 (Pegasus 2)", gcat="1965-039",
    launch_utc="1965-05-25T07:35:01Z", launch_src="GCAT 1965-039",
    site=LC37B, az=105.8, report="MPR-SAT-FE-66-10",
    source_url="https://klabs.org/history/history_docs/jsc_t/sa08_launch_results.pdf",
    sources=[
        {"label": "NASA Results of the Ninth Saturn I Launch Vehicle Test Flight SA-8 (MPR-SAT-FE-66-10, Tables 5-I, 5-II and 5-IV)", "url": "https://klabs.org/history/history_docs/jsc_t/sa08_launch_results.pdf"},
        {"label": "GCAT Launch Catalog (1965-039)", "url": "https://planet4589.org/space/gcat/data/cat/launch.html"},
    ],
    provenance="Official public-domain NASA historical flight-report telemetry reconstructed from Results of the Ninth Saturn I Launch Vehicle Test Flight SA-8 (MPR-SAT-FE-66-10, Tables 5-I, 5-II and 5-IV). Not webcast OCR. Not affiliated with or endorsed by NASA.",
    mach1=(54.006, 7.17), maxq=(67.00, 3.371, 11.75),
    s1_pts=[
        {"t": 142.00, "alt": 79.19, "spd": kmh(2562.8), "dr": 67.17},
        {"t": 148.65, "alt": 89.21, "spd": kmh(2722.4), "dr": 79.49},
    ],
    s1_apex={"t": 351.0, "alt": 258.27, "spd": kmh(2049.2), "dr": 487.37},
    s2_pts=[
        {"t": 148.65, "alt": 89.21, "spd": kmh(2722.4), "dr": 79.49},
        {"t": 624.151, "alt": 509.66, "spd": kmh(7247.0), "dr": 1849.70},
        {"t": 634.151, "alt": 509.6, "spd": kmh(7247.0), "dr": 1916.8},
    ],
    coast_s=30.0, cite_cut="Table 5-I",
    notes="Stage 1 includes the official S-I apex and stops there because impact speed is not tabulated. Insertion Earth-fixed speed is held at the printed S-IV cutoff Earth-fixed speed.",
    ieco=(142.00, 2562.8), oeco=(148.65, 2722.4), seco=(624.151, 7247.0), ins=(634.151, 509.6),
    labels={"stage1": "Saturn I S-I", "stage2": "S-IV + Pegasus 2"},
))

flights.append(dict(
    slug="sa9", title="SA-9 Saturn I (Feb 16 1965)", vehicle="Saturn I (SA-9)",
    family="saturn1", mission="SA-9 (Pegasus 1)", gcat="1965-009",
    launch_utc="1965-02-16T14:37:03Z", launch_src="GCAT 1965-009",
    site=LC37B, az=105.5, report="MPR-SAT-FE-66-4",
    source_url="https://klabs.org/history/history_docs/jsc_t/sa09_launch_results.pdf",
    sources=[
        {"label": "NASA Results of the Eighth Saturn I Launch Vehicle Test Flight SA-9 (MPR-SAT-FE-66-4, Tables 5-I, 5-II and 5-IV)", "url": "https://klabs.org/history/history_docs/jsc_t/sa09_launch_results.pdf"},
        {"label": "GCAT Launch Catalog (1965-009)", "url": "https://planet4589.org/space/gcat/data/cat/launch.html"},
    ],
    provenance="Official public-domain NASA historical flight-report telemetry reconstructed from Results of the Eighth Saturn I Launch Vehicle Test Flight SA-9 (MPR-SAT-FE-66-4, Tables 5-I, 5-II and 5-IV). Not webcast OCR. Not affiliated with or endorsed by NASA.",
    mach1=(53.208, 7.10), maxq=(66.0, 3.313, 11.64),
    s1_pts=[
        {"t": 140.22, "alt": 80.02, "spd": kmh(2556.9), "dr": 64.73},
        {"t": 145.56, "alt": 89.05, "spd": kmh(2697.8), "dr": 75.35},
    ],
    s1_apex={"t": 351.0, "alt": 263.29, "spd": kmh(1990.3), "dr": 476.32},
    s2_pts=[
        {"t": 145.56, "alt": 89.05, "spd": kmh(2697.8), "dr": 75.35},
        {"t": 621.659, "alt": 499.73, "spd": kmh(7254.5), "dr": 1837.69},
        {"t": 631.659, "alt": 499.6, "spd": kmh(7254.5), "dr": 1905.0},
    ],
    coast_s=30.0, cite_cut="Table 5-I",
    notes="Stage 1 includes the official S-I apex and stops there because impact speed is not tabulated. Insertion Earth-fixed speed is held at the printed S-IV cutoff Earth-fixed speed.",
    ieco=(140.22, 2556.9), oeco=(145.56, 2697.8), seco=(621.659, 7254.5), ins=(631.659, 499.6),
    labels={"stage1": "Saturn I S-I", "stage2": "S-IV + Pegasus 1"},
))

flights.append(dict(
    slug="sa10", title="SA-10 Saturn I (Jul 30 1965)", vehicle="Saturn I (SA-10)",
    family="saturn1", mission="SA-10 (Pegasus 3)", gcat="1965-060",
    launch_utc="1965-07-30T13:00:00Z", launch_src="GCAT 1965-060",
    site=LC37B, az=95.7, report="MPR-SAT-FE-66-11",
    source_url="https://klabs.org/history/history_docs/jsc_t/sa10_launch_results.pdf",
    sources=[
        {"label": "NASA Results of the Tenth Saturn I Launch Vehicle Test Flight SA-10 (MPR-SAT-FE-66-11, Tables 5-I, 5-II and 5-IV)", "url": "https://klabs.org/history/history_docs/jsc_t/sa10_launch_results.pdf"},
        {"label": "GCAT Launch Catalog (1965-060)", "url": "https://planet4589.org/space/gcat/data/cat/launch.html"},
    ],
    provenance="Official public-domain NASA historical flight-report telemetry reconstructed from Results of the Tenth Saturn I Launch Vehicle Test Flight SA-10 (MPR-SAT-FE-66-11, Tables 5-I, 5-II and 5-IV). Not webcast OCR. Not affiliated with or endorsed by NASA.",
    mach1=(54.965, 7.22), maxq=(68.75, 3.448, 12.83),
    s1_pts=[
        {"t": 142.22, "alt": 79.32, "spd": kmh(2564.19), "dr": 67.91},
        {"t": 148.32, "alt": 89.59, "spd": kmh(2724.63), "dr": 79.38},
    ],
    s1_apex={"t": 353.0, "alt": 261.80, "spd": kmh(2041.7), "dr": 489.32},
    s2_pts=[
        {"t": 148.32, "alt": 89.59, "spd": kmh(2724.63), "dr": 79.38},
        {"t": 630.252, "alt": 535.71, "spd": kmh(7150.68), "dr": 1842.88},
        {"t": 640.252, "alt": 535.7, "spd": kmh(7150.68), "dr": 1909.9},
    ],
    coast_s=30.0, cite_cut="Table 5-I",
    notes="Stage 1 includes the official S-I apex and stops there because impact speed is not tabulated. Insertion Earth-fixed speed is held at the printed S-IV cutoff Earth-fixed speed.",
    ieco=(142.22, 2564.19), oeco=(148.32, 2724.63), seco=(630.252, 7150.68), ins=(640.252, 535.7),
    labels={"stage1": "Saturn I S-I", "stage2": "S-IV + Pegasus 3"},
))

if __name__ == "__main__":
    for cfg in flights:
        emit(cfg, "S-IV Cutoff", "S-I Inboard Cutoff (IECO)", "S-I Outboard Cutoff (OECO)")
    print("SA-7 derived IECO EFV m/s", round(sa7_ieco_efv, 2))
