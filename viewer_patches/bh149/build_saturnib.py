#!/usr/bin/env python3
"""Build Saturn IB NASA flight-report replays."""
import math
import build_early_nasa as B
from build_saturnv_12 import space_to_earth_fixed_ms

kmh = B.kmh
LC37B, LC34, LC39B = B.LC37B, B.LC34, B.LC39B

def ef(vs, lat, alt, fpa, hdg):
    return space_to_earth_fixed_ms(vs, lat, alt, fpa, hdg)

def prop(dr, v_ms, alt, dt):
    return dr + v_ms * dt / 1000.0 * (6371.0 / (6371.0 + alt))

# Skylab converted Earth-fixed speeds
sk2 = dict(
    ieco=ef(2266.18, 28.9, 54.70, 24.615, 55.473),
    oeco=ef(2330.36, 28.9, 58.14, 23.958, 55.237),
    sep=ef(2326.16, 29.036, 59.34, 23.680, 55.244),
    gcs=ef(7865.54, 35.0, 158.37, -0.007, 55.398),
    ins=ef(7873.35, 39.271, 158.52, 0.011, 55.855),
)
sk3 = dict(
    ieco=ef(2238.27, 28.9, 55.41, 25.613, 53.150),
    oeco=ef(2301.84, 28.9, 58.71, 25.053, 52.911),
    sep=ef(2302.95, 29.046, 59.97, 24.806, 52.900),
    gcs=ef(7829.73, 36.0, 158.38, -0.013, 55.803),
    ins=ef(7836.81, 39.609, 158.52, 0.001, 56.268),
)
sk4 = dict(
    ieco=ef(2279.83, 28.9, 54.08, 24.236, 60.160),
    oeco=ef(2345.48, 28.9, 57.35, 23.682, 59.927),
    sep=ef(2345.79, 28.984, 58.54, 23.449, 59.918),
    gcs=ef(7829.82, 35.0, 158.18, -0.006, 54.426),
    ins=ef(7836.82, 38.5, 158.33, 0.006, 54.853),
)
a7_sep = ef(2320.3, 28.6, 61.84, 26.32, 72.35)
a7_ins = ef(7788.6, 28.0, 228.1, 0.005, 86.32)
as202 = dict(
    oeco=ef(7317*0.3048, 28.4, 58.235, 26.43, 101.83),
    les=ef(7494*0.3048, 28.3, 82.723, 21.44, 102.30),
    sivb=ef(22310*0.3048, 23.8, 217.233, 3.99, 111.84),
    sep=ef(22310*0.3048, 23.55, 221.923, 3.82, 112.08),
)


def _linear_series(anchors, site, az, t_start, t_end):
    anchors = sorted(anchors, key=lambda a: a["t"])
    ts = list(range(int(round(t_start)), int(round(t_end)) + 1))
    def lin(key):
        out=[]
        for t in ts:
            if t <= anchors[0]["t"]:
                out.append(anchors[0][key]); continue
            if t >= anchors[-1]["t"]:
                out.append(anchors[-1][key]); continue
            for i in range(len(anchors)-1):
                a,b=anchors[i], anchors[i+1]
                if a["t"] <= t <= b["t"]:
                    f=(t-a["t"])/(b["t"]-a["t"])
                    out.append(a[key]+f*(b[key]-a[key]))
                    break
        return out
    from build_saturnv_12 import build_vehicle_series
    v = build_vehicle_series(ts, lin("spd"), lin("alt"), site[0], site[1], az, downrange_override=lin("dr"))
    v["proper_g"] = [None]*len(ts)
    return v

_orig = B.series_from_anchors
def _series(anchors, site, az, t_start, t_end):
    if len(anchors) < 3:
        return _linear_series(anchors, site, az, t_start, t_end)
    return _orig(anchors, site, az, t_start, t_end)
B.series_from_anchors = _series

flights = []

flights.append(dict(
    slug="as203", title="AS-203 Saturn IB (Jul 5 1966)", vehicle="Saturn IB (AS-203)",
    family="saturnib", mission="AS-203 (S-IVB orbital test)", gcat="1966-059",
    launch_utc="1966-07-05T14:53:17Z", launch_src="GCAT 1966-059",
    site=LC37B, az=72.5, report="MPR-SAT-FE-66-12",
    source_url="https://klabs.org/history/history_docs/jsc_t/as203_launch_results.pdf",
    sources=[
        {"label": "NASA Results of the Second Saturn IB Launch Vehicle Test Flight AS-203 (MPR-SAT-FE-66-12, Tables 7-IV and 7-V)", "url": "https://klabs.org/history/history_docs/jsc_t/as203_launch_results.pdf"},
        {"label": "GCAT Launch Catalog (1966-059)", "url": "https://planet4589.org/space/gcat/data/cat/launch.html"},
    ],
    provenance="Official public-domain NASA historical flight-report telemetry reconstructed from Results of the Second Saturn IB Launch Vehicle Test Flight AS-203 (MPR-SAT-FE-66-12, Tables 7-IV and 7-V). Not webcast OCR. Not affiliated with or endorsed by NASA.",
    mach1=(51.54, 8.67), maxq=(70.00, 4.10, 12.16),
    s1_pts=[
        {"t": 139.24, "alt": 62.34, "spd": kmh(2620.72), "dr": 85.53},
        {"t": 142.68, "alt": 66.01, "spd": kmh(2714.46), "dr": 93.87},
        {"t": 143.44, "alt": 66.82, "spd": kmh(2723.4), "dr": 95.75},
    ],
    s1_apex={"t": 271.5, "alt": 134.0, "spd": kmh(2434.1), "dr": 403.8},
    s2_pts=[
        {"t": 143.44, "alt": 66.82, "spd": kmh(2723.4), "dr": 95.75},
        {"t": 433.148, "alt": 191.01, "spd": kmh(7378.73), "dr": 1336.87},
    ],
    coast_s=30.0, cite_cut="Table 7-IV",
    notes="AS-203 Table 7-II compares insertion solutions but does not print an absolute insertion state, so the upper stage ends at S-IVB cutoff plus a 30 s coast held at the cutoff altitude and Earth-fixed speed. The narrative gives insertion perigee 185.2 km and apogee 187.3 km. Separation Earth-fixed speed 2723.4 m/s is converted from the printed separation space-fixed velocity 3086.2 m/s. Stage 1 includes the official S-IB apex and stops there because impact speed is not tabulated.",
    ieco=(139.24, 2620.72), oeco=(142.68, 2714.46), seco=(433.148, 7378.73), ins=(443.148, 191.01),
    labels={"stage1": "Saturn IB S-IB", "stage2": "S-IVB"},
    insertion=False,
))

# Fix AS-203 separation range issue: if range decreases, PCHIP may be odd but it's published.
# I'll leave it and check later.

flights.append(dict(
    slug="as202", title="AS-202 Saturn IB (Aug 25 1966)", vehicle="Saturn IB (AS-202)",
    family="saturnib", mission="AS-202 (Apollo spacecraft 011 suborbital reentry test)", gcat="1966-U06",
    launch_utc="1966-08-25T17:15:32Z", launch_src="GCAT 1966-U06",
    site=LC34, az=101.8, report="MSC-A-R-66-5",
    source_url="https://ibiblio.org/apollo/Documents/59690251-Post-Launch-Report-for-Mission-AS-202.pdf",
    sources=[
        {"label": "NASA MSC Postlaunch Report for Mission AS-202 (MSC-A-R-66-5, Table 5.1-1)", "url": "https://ibiblio.org/apollo/Documents/59690251-Post-Launch-Report-for-Mission-AS-202.pdf"},
        {"label": "GCAT Launch Catalog (1966-U06)", "url": "https://planet4589.org/space/gcat/data/cat/launch.html"},
    ],
    provenance="Official public-domain NASA historical flight-report telemetry reconstructed from the MSC Postlaunch Report for Mission AS-202 (MSC-A-R-66-5, Table 5.1-1). Not webcast OCR. Not affiliated with or endorsed by NASA.",
    mach1=None, maxq=None,
    s1_pts=[
        {"t": 143.5, "alt": 58.235, "spd": kmh(as202["oeco"]), "dr": 56.301},
    ],
    s1_apex=None,
    s2_pts=[
        {"t": 143.5, "alt": 58.235, "spd": kmh(as202["oeco"]), "dr": 56.301},
        {"t": 170.5, "alt": 82.723, "spd": kmh(as202["les"]), "dr": 100.378},
        {"t": 588.5, "alt": 217.233, "spd": kmh(as202["sivb"]), "dr": 1556.976},
        {"t": 598.7, "alt": 221.923, "spd": kmh(as202["sep"]), "dr": 1620.130},
    ],
    coast_s=0.0, cite_cut="Table 5.1-1",
    notes="AS-202 was a suborbital reentry test. The replay covers the launch vehicle ascent through S-IVB/CSM separation and does not include the later service propulsion burns or entry. Table 5.1-1 does not give an inboard cutoff state, Mach 1 altitude, or Max Q altitude, so stage 1 starts at liftoff and ends at the printed S-IB outboard engine cutoff. Speeds are converted from printed space-fixed velocities using the printed flight-path and heading angles. Altitudes are converted from feet and ranges from nautical miles.",
    ieco=(143.5, as202["oeco"]), oeco=(143.5, as202["oeco"]), seco=(588.5, as202["sivb"]), ins=(598.7, 221.923),
    labels={"stage1": "Saturn IB S-IB", "stage2": "S-IVB + CSM"},
    insertion=False, suborbital=True,
))

flights.append(dict(
    slug="apollo7", title="Apollo 7 Saturn IB (Oct 11 1968)", vehicle="Saturn IB (AS-205)",
    family="saturnib", mission="Apollo 7 (first crewed Apollo flight)", gcat="1968-089",
    launch_utc="1968-10-11T15:02:45Z", launch_src="GCAT 1968-089 and Chrysler TN-AP-68-369 Range Zero 10:02:45 AM EST",
    site=LC34, az=72.3, report="TN-AP-68-369",
    source_url="https://apollojournals.org/afj/ap07fj/pdf/as205-postflight-traj-rep-19920075302.pdf",
    sources=[
        {"label": "Chrysler Saturn AS-205/CSM-101 Postflight Trajectory (TN-AP-68-369, Tables II, III, IV, V and VI)", "url": "https://apollojournals.org/afj/ap07fj/pdf/as205-postflight-traj-rep-19920075302.pdf"},
        {"label": "NASA Results of the Fifth Saturn IB Launch Vehicle Test Flight AS-205 (MPR-SAT-FE-68-4)", "url": "https://ntrs.nasa.gov/citations/19900067467"},
        {"label": "GCAT Launch Catalog (1968-089)", "url": "https://planet4589.org/space/gcat/data/cat/launch.html"},
    ],
    provenance="Official public-domain NASA historical flight-report telemetry reconstructed from the Chrysler Saturn AS-205/CSM-101 Postflight Trajectory (TN-AP-68-369, Tables II, III, IV, V and VI). Not webcast OCR. Not affiliated with or endorsed by NASA.",
    mach1=(62.15, 7.63), maxq=(75.5, 3.20, 12.16),
    s1_pts=[
        {"t": 140.65, "alt": 56.72, "spd": kmh(1909.5), "dr": 54.05},
        {"t": 144.32, "alt": 60.52, "spd": kmh(1974.8), "dr": 60.04},
        {"t": 145.59, "alt": 61.84, "spd": kmh(a7_sep), "dr": 62.15},
    ],
    s1_apex={"t": 259.4, "alt": 119.3, "spd": kmh(1628.1), "dr": 245.6},
    s2_pts=[
        {"t": 145.59, "alt": 61.84, "spd": kmh(a7_sep), "dr": 62.15},
        {"t": 616.76, "alt": 228.1, "spd": kmh(7370.4), "dr": 1821.1},
        {"t": 626.76, "alt": 228.1, "spd": kmh(a7_ins), "dr": 1892.3},
    ],
    coast_s=30.0, cite_cut="Table IV",
    notes="Separation space-fixed velocity 2320.3 m/s and insertion space-fixed velocity 7788.6 m/s are converted to Earth-fixed speed. Cutoff Earth-fixed velocities are the printed Table IV values. Stage 1 includes the official S-IB apex and stops there because impact speed is not tabulated.",
    ieco=(140.65, 1909.5), oeco=(144.32, 1974.8), seco=(616.76, 7370.4), ins=(626.76, 228.1),
    labels={"stage1": "Saturn IB S-IB", "stage2": "S-IVB + CSM"},
    insertion=True,
))

def skylab(slug, title, mission, gcat, launch, report, url, src_label, vals, mach1, maxq, pts, ins_alt, ins_t, gcs_t, gcs_alt, gcs_dr, sep_t, sep_alt, sep_dr, ieco_t, oeco_t, note):
    ins_dr = prop(gcs_dr, vals["ins"], ins_alt, ins_t - gcs_t)
    return dict(
        slug=slug, title=title, vehicle="Saturn IB", family="saturnib", mission=mission, gcat=gcat,
        launch_utc=launch, launch_src="GCAT " + gcat, site=LC39B, az=pts["hdg"], report=report,
        source_url=url,
        sources=[{"label": src_label, "url": url}, {"label": "GCAT Launch Catalog (" + gcat + ")", "url": "https://planet4589.org/space/gcat/data/cat/launch.html"}],
        provenance="Official public-domain NASA historical flight-report telemetry reconstructed from the Saturn IB Launch Vehicle Flight Evaluation Report " + report + ". Not webcast OCR. Not affiliated with or endorsed by NASA.",
        mach1=mach1, maxq=maxq,
        s1_pts=[
            {"t": ieco_t, "alt": pts["ieco_alt"], "spd": kmh(vals["ieco"]), "dr": pts["ieco_dr"]},
            {"t": oeco_t, "alt": pts["oeco_alt"], "spd": kmh(vals["oeco"]), "dr": pts["oeco_dr"]},
            {"t": sep_t, "alt": sep_alt, "spd": kmh(vals["sep"]), "dr": sep_dr},
        ],
        s1_apex=None,
        s2_pts=[
            {"t": sep_t, "alt": sep_alt, "spd": kmh(vals["sep"]), "dr": sep_dr},
            {"t": gcs_t, "alt": gcs_alt, "spd": kmh(vals["gcs"]), "dr": gcs_dr},
            {"t": ins_t, "alt": ins_alt, "spd": kmh(vals["ins"]), "dr": ins_dr},
        ],
        coast_s=30.0, cite_cut="Table 4-2",
        notes=note,
        ieco=(ieco_t, vals["ieco"]), oeco=(oeco_t, vals["oeco"]), seco=(gcs_t, vals["gcs"]), ins=(ins_t, ins_alt),
        labels={"stage1": "Saturn IB S-IB", "stage2": "S-IVB + CSM"},
        insertion=True,
    )

flights.append(skylab(
    "skylab2", "Skylab 2 Saturn IB (May 25 1973)", "Skylab 2 (first crew to Skylab)", "1973-032",
    "1973-05-25T13:00:00Z", "MPR-SAT-FE-73-3",
    "https://ibiblio.org/apollo/Documents/lvfea-SA206-Skylab2.pdf",
    "NASA Saturn IB Launch Vehicle Flight Evaluation Report SA-206 Skylab 2 (MPR-SAT-FE-73-3, Tables 4-2, 4-3, 4-4 and 4-7)",
    sk2, (60.500, 7.66), (75.500, 3.381, 12.84),
    dict(hdg=55.3, ieco_alt=54.70, ieco_dr=59.35, oeco_alt=58.14, oeco_dr=65.71),
    158.52, 596.21, 586.21, 158.37, 1782.73, 143.7, 59.34, 67.98, 138.7, 142.26,
    "Space-fixed velocities are converted to Earth-fixed speed using the printed flight-path and heading angles. Spent S-IB tracking was not available, and the report free-flight trajectory is theoretical, so stage 1 ends at separation. Insertion surface range is not printed, so it is carried forward from the official guidance cutoff range over the 10 s to insertion using the converted insertion Earth-fixed speed.",
))

flights.append(skylab(
    "skylab3", "Skylab 3 Saturn IB (Jul 28 1973)", "Skylab 3 (second crew to Skylab)", "1973-050",
    "1973-07-28T11:10:50Z", "MPR-SAT-FE-73-5",
    "https://ibiblio.org/apollo/Documents/lvfea-SA207-Skylab3.pdf",
    "NASA Saturn IB Launch Vehicle Flight Evaluation Report SA-207 Skylab 3 (MPR-SAT-FE-73-5, Tables 4-2, 4-3, 4-4 and 4-7)",
    sk3, (59.00, 7.54), (75.00, 3.523, 13.17),
    dict(hdg=53.0, ieco_alt=55.41, ieco_dr=57.30, oeco_alt=58.71, oeco_dr=63.13),
    158.52, 602.93, 592.93, 158.38, 1797.54, 142.02, 59.97, 65.42, 137.36, 140.73,
    "Space-fixed velocities are converted to Earth-fixed speed using the printed flight-path and heading angles. Spent S-IB tracking was not available, so stage 1 ends at separation. Insertion surface range is not printed, so it is carried forward from the official guidance cutoff range over the 10 s to insertion using the converted insertion Earth-fixed speed.",
))

flights.append(skylab(
    "skylab4", "Skylab 4 Saturn IB (Nov 16 1973)", "Skylab 4 (third crew to Skylab)", "1973-090",
    "1973-11-16T14:01:23Z", "MPR-SAT-FE-74-1",
    "https://ibiblio.org/apollo/Documents/19750002068.pdf",
    "NASA Saturn IB Launch Vehicle Flight Evaluation Report SA-208 Skylab 4 (MPR-SAT-FE-74-1, Tables 4-2, 4-3, 4-4 and 4-7)",
    sk4, (59.500, 7.48), (69.500, 3.258, 10.72),
    dict(hdg=60.0, ieco_alt=54.08, ieco_dr=59.55, oeco_alt=57.35, oeco_dr=65.64),
    158.33, 587.18, 577.18, 158.18, 1747.44, 142.54, 58.54, 67.89, 137.82, 141.29,
    "Space-fixed velocities are converted to Earth-fixed speed using the printed flight-path and heading angles. Spent S-IB tracking was not available, so stage 1 ends at separation. Insertion latitude printed as 28.432 deg is not used because it conflicts with the nominal 38.487 deg and with the ground range. Insertion surface range is not printed, so it is carried forward from the official guidance cutoff range over the 10 s to insertion using the converted insertion Earth-fixed speed.",
))

if __name__ == "__main__":
    for cfg in flights:
        B.emit(cfg, "S-IVB Cutoff", "S-IB Inboard Cutoff (IECO)", "S-IB Outboard Cutoff (OECO)", insertion=cfg.get("insertion", True))
    print("sk2", {k: round(v,2) for k,v in sk2.items()})
    print("sk3", {k: round(v,2) for k,v in sk3.items()})
    print("sk4", {k: round(v,2) for k,v in sk4.items()})
    print("a7 sep", round(a7_sep,2), "a7 ins", round(a7_ins,2))
    print("as202", {k: round(v,2) for k,v in as202.items()})
