#!/usr/bin/env python3
"""Checkpoint replays for Gemini-Titan II and Atlas-Centaur from official tables."""
import build_early_nasa as B
import build_saturnib as IB
from build_saturnv_12 import space_to_earth_fixed_ms

FT = 0.0003048
FPS = 0.3048
NMI = 1.852
LC19 = (28.5064, -80.5541, "LC-19, Cape Kennedy, FL")
LC36 = (28.4707, -80.5407, "LC-36, Cape Kennedy, FL")

def ef(vs_fps, lat, alt_km, fpa, hdg):
    return space_to_earth_fixed_ms(vs_fps * FPS, lat, alt_km, fpa, hdg)

def pt(t, alt_ft, rng_nmi, spd_ms, alt_nmi=None):
    alt = alt_ft * FT if alt_ft is not None else alt_nmi * NMI
    return {"t": t, "alt": alt, "spd": B.kmh(spd_ms), "dr": rng_nmi * NMI}

# Gemini actual final columns. Speeds converted from space-fixed ft/s.
G = []

def gem(slug, title, mission, gcat, launch, report, url, becO, seco, sep, az, notes):
    b_alt = becO["alt_ft"] * FT
    s_alt = seco["alt_ft"] * FT
    p_alt = sep["alt_ft"] * FT
    b_ef = ef(becO["sfv"], becO["lat"], b_alt, becO["fpa"], becO["hdg"])
    s_ef = ef(seco["sfv"], seco["lat"], s_alt, seco["fpa"], seco["hdg"])
    p_ef = ef(sep["sfv"], sep["lat"], p_alt, sep["fpa"], sep["hdg"])
    cfg = dict(
        slug=slug, title=title, vehicle="Gemini-Titan II", family="gemini",
        mission=mission, gcat=gcat, launch_utc=launch, launch_src="GCAT " + gcat,
        site=LC19, az=az, report=report, source_url=url,
        sources=[{"label": report, "url": url}, {"label": "GCAT Launch Catalog (" + gcat + ")", "url": "https://planet4589.org/space/gcat/data/cat/launch.html"}],
        provenance="Official public-domain NASA historical flight-report telemetry reconstructed from the " + report + ". Not webcast OCR. Not affiliated with or endorsed by NASA.",
        mach1=None, maxq=None,
        s1_pts=[pt(becO["t"], becO["alt_ft"], becO["rng"], b_ef)],
        s1_apex=None,
        s2_pts=[
            pt(becO["t"], becO["alt_ft"], becO["rng"], b_ef),
            pt(seco["t"], seco["alt_ft"], seco["rng"], s_ef),
            pt(sep["t"], sep["alt_ft"], sep["rng"], p_ef),
        ],
        coast_s=0.0, cite_cut="planned and actual trajectory parameters table",
        notes=notes,
        ieco=(becO["t"], b_ef), oeco=(becO["t"], b_ef), seco=(seco["t"], s_ef), ins=(sep["t"], p_alt),
        labels={"stage1": "Titan II Stage I", "stage2": "Titan II Stage II + Gemini"},
        insertion=False,
        conv={"beco": round(b_ef, 2), "seco": round(s_ef, 2), "sep": round(p_ef, 2)},
    )
    G.append(cfg)

note = "This is a checkpoint replay. The mission report launch-phase figures are continuous curves, but they were not digitized. Anchors are the printed actual BECO, SECO and spacecraft separation states. Samples between those anchors are PCHIP interpolation, or linear interpolation where only two anchors exist, and are not additional measured points. Space-fixed velocities in ft/s are converted to Earth-fixed speed using the printed flight-path and heading angles. Altitudes are converted from feet and ranges from nautical miles. No Mach 1 or Max Q altitude and speed pair is used."

gem("gemini5", "Gemini 5 Titan II (Aug 21 1965)", "Gemini 5", "1965-068", "1965-08-21T14:00:00Z",
    "Gemini 5 Mission Report Table 4.3-I", "https://tothemoon.im-ldi.com/download_document?file_name=Gemini5MissionReport.pdf&project=GEMINI",
    dict(t=153.58, alt_ft=213550, rng=52.1, sfv=9833, fpa=19.87, hdg=74.42, lat=28.77),
    dict(t=335.28, alt_ft=530298, rng=448.4, sfv=25720, fpa=-0.02, hdg=77.90, lat=27.25),
    dict(t=356.91, alt_ft=531068, rng=539.6, sfv=25895, fpa=0.0, hdg=78.52, lat=26.84),
    74.4, note)

gem("gemini7", "Gemini 7 Titan II (Dec 4 1965)", "Gemini 7", "1965-100", "1965-12-04T19:30:04Z",
    "Gemini 7 Mission Report Table 4.3-I", "https://tothemoon.im-ldi.com/download_document?file_name=gemini_7_mission_report.pdf&project=GEMINI",
    dict(t=155.61, alt_ft=207100, rng=52.3, sfv=10042, fpa=18.62, hdg=84.87, lat=28.60),
    dict(t=337.01, alt_ft=529440, rng=461.8, sfv=25714, fpa=0.04, hdg=88.67, lat=29.02),
    dict(t=368.79, alt_ft=529970, rng=585.4, sfv=25793, fpa=0.06, hdg=89.88, lat=29.05),
    84.9, note)

gem("gemini8", "Gemini 8 Titan II (Mar 16 1966)", "Gemini 8", "1966-020", "1966-03-16T16:41:02Z",
    "Gemini 8 Mission Report Table 4.3-I", "https://tothemoon.im-ldi.com/download_document?file_name=gemini_8_mission_report.pdf&project=GEMINI",
    dict(t=154.62, alt_ft=208893, rng=51.4, sfv=9920, fpa=19.35, hdg=91.47, lat=28.36),
    dict(t=337.54, alt_ft=527125, rng=462.0, sfv=25655, fpa=-0.07, hdg=101.06, lat=27.09),
    dict(t=360.66, alt_ft=525734, rng=542.7, sfv=25738, fpa=0.04, hdg=101.88, lat=26.70),
    91.5, note + " Table 4.3-I continued prints maximum Earth-fixed velocity 24377 ft/s.")

gem("gemini9a", "Gemini 9A Titan II (Jun 3 1966)", "Gemini 9A", "1966-047", "1966-06-03T13:39:33Z",
    "Gemini 9A Mission Report Table 4.3-I", "https://tothemoon.im-ldi.com/download_document?file_name=gemini_9A_mission_report.pdf&project=GEMINI",
    dict(t=152.48, alt_ft=209963, rng=47.9, sfv=9766, fpa=19.97, hdg=88.38, lat=28.54),
    dict(t=339.79, alt_ft=528075, rng=462.0, sfv=25626, fpa=-0.11, hdg=86.84, lat=28.89),
    dict(t=360.80, alt_ft=526806, rng=567.3, sfv=25707, fpa=-0.11, hdg=87.86, lat=28.98),
    88.4, note + " Table 4.3-I continued prints maximum Earth-fixed velocity 24372 ft/s.")

gem("gemini10", "Gemini 10 Titan II (Jul 18 1966)", "Gemini 10", "1966-066", "1966-07-18T22:20:27Z",
    "Gemini 10 Mission Report Table 4-V", "https://tothemoon.im-ldi.com/download_document?file_name=gemini_10_mission_report.pdf&project=GEMINI",
    dict(t=152.38, alt_ft=206580, rng=47.8, sfv=9741, fpa=19.19, hdg=97.93, lat=28.38),
    dict(t=340.57, alt_ft=527832, rng=467.3, sfv=25633, fpa=0.0, hdg=100.69, lat=27.13),
    dict(t=371.44, alt_ft=526933, rng=588.0, sfv=25712, fpa=0.01, hdg=101.73, lat=26.72),
    97.9, note)

gem("gemini11", "Gemini 11 Titan II (Sep 12 1966)", "Gemini 11", "1966-081", "1966-09-12T14:42:27Z",
    "Gemini 11 Mission Report Table 4.3-I", "https://tothemoon.im-ldi.com/download_document?file_name=gemini_11_mission_report.pdf&project=GEMINI",
    dict(t=153.30, alt_ft=207967, rng=48.2, sfv=9740, fpa=19.53, hdg=98.95, lat=28.36),
    dict(t=340.30, alt_ft=526908, rng=468.9, sfv=25630, fpa=0.0, hdg=100.93, lat=27.02),
    dict(t=361.02, alt_ft=526683, rng=549.6, sfv=25706, fpa=0.01, hdg=101.63, lat=26.76),
    99.0, note)

gem("gemini12", "Gemini 12 Titan II (Nov 11 1966)", "Gemini 12", "1966-104", "1966-11-11T20:46:33Z",
    "Gemini 12 Mission Report Table 4.3-I", "https://tothemoon.im-ldi.com/download_document?file_name=gemini_12_mission_report.pdf&project=GEMINI",
    dict(t=154.75, alt_ft=204436, rng=50.9, sfv=9880, fpa=18.68, hdg=99.54, lat=28.35),
    dict(t=343.54, alt_ft=526195, rng=472.3, sfv=25637, fpa=0.0, hdg=101.16, lat=26.96),
    dict(t=366.72, alt_ft=525851, rng=562.8, sfv=25713, fpa=0.0, hdg=101.94, lat=26.65),
    99.5, note)

# Atlas-Centaur tracking rows. Relative velocity is Earth-relative.
def ac_pt(t, alt_nmi, rng_nmi, rel_fps):
    return {"t": t, "alt": alt_nmi * NMI, "spd": B.kmh(rel_fps * FPS), "dr": rng_nmi * NMI}

AC = []
AC.append(dict(
    slug="ac4", title="Atlas-Centaur 4 (Dec 11 1964)", vehicle="Atlas-Centaur (AC-4)",
    family="atlascentaur", mission="AC-4", gcat="1964-082",
    launch_utc="1964-12-11T14:25:02Z", launch_src="NASA TM X-1108 Table V-II footnote, 2-in. motion 0925:02.848 EST",
    site=LC36, az=100.0, report="NASA TM X-1108",
    source_url="https://ntrs.nasa.gov/citations/19710069676",
    sources=[{"label": "NASA TM X-1108 Postflight Evaluation of Atlas-Centaur AC-4, Table V-II tracking column", "url": "https://ntrs.nasa.gov/citations/19710069676"}],
    provenance="Official public-domain NASA historical flight-report telemetry reconstructed from NASA TM X-1108, Postflight Evaluation of Atlas-Centaur AC-4, Table V-II tracking values. Not webcast OCR. Not affiliated with or endorsed by NASA.",
    mach1=None, maxq=None,
    s1_pts=[ac_pt(149.06, 30.425, 43.666, 8070)],
    s1_apex=None,
    s2_pts=[
        ac_pt(149.06, 30.425, 43.666, 8070),
        ac_pt(198.47, 53.033, 110.494, 9561),
        ac_pt(212.38, 58.607, 131.928, 10106),
        ac_pt(224.25, 63.146, 151.292, 10618),
        ac_pt(226.65, 64.037, 155.315, 10611),
        ac_pt(233.87, 66.602, 167.407, 10567),
        ac_pt(572.65, 90.990, 1035.055, 24254),
    ],
    coast_s=0.0, cite_cut="Table V-II",
    notes="Checkpoint replay from the tracking column of Table V-II. Relative velocity is the printed Earth-relative velocity. The second Centaur burn was not achieved, and the replay ends at the printed MECO parking-orbit state. Azimuth is not printed in Table V-II, so the ground track uses an assumed eastward heading of 100 deg and is approximate. Samples between checkpoints are interpolation.",
    ieco=(149.06, 8070 * FPS), oeco=(149.06, 8070 * FPS), seco=(572.65, 24254 * FPS), ins=(572.65, 90.990 * NMI),
    labels={"stage1": "Atlas booster", "stage2": "Atlas sustainer + Centaur"},
    insertion=False,
))

AC.append(dict(
    slug="ac3", title="Atlas-Centaur 3 (Jun 30 1964)", vehicle="Atlas-Centaur (AC-3)",
    family="atlascentaur", mission="AC-3 (failed)", gcat="1964-F09",
    launch_utc="1964-06-30T14:04:22Z", launch_src="NASA AC-3 postflight evaluation, liftoff 0904:22.38 EST",
    site=LC36, az=100.0, report="NASA AC-3 postflight evaluation",
    source_url="https://ntrs.nasa.gov/citations/19710069675",
    sources=[{"label": "NASA postflight evaluation of Atlas-Centaur AC-3, Table IV-I BET column", "url": "https://ntrs.nasa.gov/citations/19710069675"}],
    provenance="Official public-domain NASA historical flight-report telemetry reconstructed from the NASA postflight evaluation of Atlas-Centaur AC-3, Table IV-I best estimate of trajectory values. Not webcast OCR. Not affiliated with or endorsed by NASA.",
    mach1=None, maxq=None,
    s1_pts=[ac_pt(147.8, 43.403, 28.904, 7740)],
    s1_apex=None,
    s2_pts=[
        ac_pt(147.8, 43.403, 28.904, 7740),
        ac_pt(177.6, 71.419, 55.454, 8235),
        ac_pt(202.6, 96.095, 80.447, 8831),
        ac_pt(226.3, 118.288, 107.170, 9625),
        ac_pt(232.1, 123.983, 114.078, 9529),
        ac_pt(242.2, 133.660, 126.185, 9343),
        ac_pt(432.2, 266.739, 422.958, 13700),
        ac_pt(496.3, 299.308, 566.882, 16395),
    ],
    coast_s=0.0, cite_cut="Table IV-I",
    notes="AC-3 failed. The replay follows the printed best estimate of trajectory checkpoints through the last tabulated event at 496.3 s and does not extend past the available table. Relative velocity is Earth-relative. Azimuth is not printed in Table IV-I, so the ground track uses an assumed eastward heading of 100 deg and is approximate.",
    ieco=(147.8, 7740 * FPS), oeco=(147.8, 7740 * FPS), seco=(496.3, 16395 * FPS), ins=(496.3, 299.308 * NMI),
    labels={"stage1": "Atlas booster", "stage2": "Atlas sustainer + Centaur"},
    insertion=False,
))

if __name__ == "__main__":
    for cfg in G:
        B.emit(cfg, "SECO", "BECO", "BECO", insertion=False)
        print(cfg["slug"], "converted EF m/s", cfg["conv"])
    for cfg in AC:
        B.emit(cfg, "Centaur cutoff", "BECO", "BECO", insertion=False)
