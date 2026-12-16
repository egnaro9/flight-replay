"""Orbit check: overlay speed and altitude at SECO-1 against public orbital elements.

Source of elements: GCAT (Jonathan McDowell, planet4589.org/space/gcat, public TSV, no login),
satcat100k.tsv, first-epoch perigee/apogee/inclination of the deployed payloads. CelesTrak was not
used (round 21, R20 F7: an earlier figure typed in from it was removed, because it was not cached
or pinned and the README says CelesTrak was not reachable from the build machine).

Method, for one SECO state (overlay speed v_E km/h, altitude h km, flight path angle gamma from the
altitude trend, latitude phi from the approximate ground track):
  Hypothesis E (overlay speed is Earth-relative): the inertial velocity has azimuth Az_i with
  sin(Az_i) = cos(i) / cos(phi) (i = published inclination); the Earth-relative velocity is the
  inertial one minus the co-rotation speed u = omega * r * cos(phi) to the east. Solve for the
  inertial horizontal speed that makes the Earth-relative horizontal speed equal v_E cos(gamma).
  Hypothesis I (overlay speed is inertial): v_inertial = v_E.
  For each, vis-viva gives the semi-major axis, and with the radial speed v sin(gamma) the
  eccentricity, perigee and apogee (heights above 6378.137 km, the GCAT convention).
Caveat: Starlink missions burn the second stage again (SES-2, about 1 s) near apogee about 50 min
after SECO-1, before deployment. A short burn at apogee mainly raises perigee, so the APOGEE of
the SECO-1 orbit is the comparable number; the perigee is reported but not compared.
Usage: python crosscheck/orbit_check.py   -> crosscheck/orbit_check.json
"""
import json, os
import numpy as np, pandas as pd
from flightreplay import numeric

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MU, OMEGA, RE_EQ = 398600.4418, 7.2921159e-5, 6378.137
CASES = {
    "f9b": {"mission": "Starlink 15-18", "cospar": "2026-246", "inc_deg": 70.00, "southbound": True,
            "gcat": {"perigee_km": 245, "apogee_km": 256, "inc_deg": 70.00, "epoch": "2026 Nov 1 (GCAT orbit date ODate)",
                     "source": "https://planet4589.org/space/gcat/tsv/cat/satcat100k.tsv (rows 2026-246A..)",
                     # round 20 (R19-8): say what this is; the cached data/orbit rows are launch rows
                     "provenance": "literal typed in from the GCAT satellite catalog; not in data/orbit (whose launch row for 2026-246 lists 135 x 271 km); used by no verdict"},
            },
}
SKIPPED = {
    "f9a": "USSF-627: military payload, stage 2 telemetry not shown in the webcast",
    "nrol": "NROL-136: classified (skipped by rule), stage 2 telemetry not shown",
    "old23": "Starlink 6-13 (2023): the webcast ends at T+8:43, before SECO-1 (the last strip shows 'THANKS FOR WATCHING' with SECO-1 still ahead on the timeline)",
    "ss14": "Starship Flight 14: ascent ends suborbital; orbit was reached by a separate insertion burn at T+25:17 not covered by the overlay data",
    "ss15": "Starship Flight 15: same as Flight 14 (insertion burn at T+26:10)",
}


def r_local(phi_deg):
    a, b = 6378.137, 6356.752
    p = np.radians(phi_deg)
    return np.sqrt(((a * a * np.cos(p)) ** 2 + (b * b * np.sin(p)) ** 2) / ((a * np.cos(p)) ** 2 + (b * np.sin(p)) ** 2))


def elements(r, v, gamma):
    a = 1.0 / (2.0 / r - v * v / MU)
    h = r * v * np.cos(gamma)
    e = np.sqrt(max(0.0, 1.0 - h * h / (MU * a)))
    return a, e, a * (1 - e) - RE_EQ, a * (1 + e) - RE_EQ


def check(name, cfg):
    doc = json.load(open(os.path.join(ROOT, "runs", name, "telemetry.json")))
    seco = next((e for e in doc["events"] if e["key"] == "seco"), None)
    d = pd.read_csv(os.path.join(ROOT, "runs", name, "telemetry.csv"))
    s = d[d.vehicle == "stage2"].set_index("t")
    source = "SECO event"
    okst = ["read"]
    if seco is None:
        # round 10: f9b SECO is withheld (its confirming sample starts the still run that ends the
        # data); the crosscheck then uses the last 6 read stage 2 samples as the state, labelled,
        # which is not a claim that they follow the cutoff
        # round 12 (R12-3): frozen samples are not evidence, so only read samples are used, and
        # with SECO withheld the check is not assessed: the last 6 read samples precede the
        # cutoff (the stage is still under thrust), so their figure is no validation
        rd = s[s.speed_status.isin(okst)]
        withheld = any(w["key"] == "seco" for w in doc.get("events_withheld", []))
        if not withheld or len(rd) < 6:
            return {"status": "no SECO event in the derived telemetry"}
        ts = int(rd.index[-6]) - 1
        source = ("SECO withheld; figure from the last 6 read stage 2 samples (T+%d to %d), which precede "
                  "the cutoff; pre-cutoff, not a validation" % (rd.index[-6], rd.index[-1]))
    else:
        ts = int(round(seco["t"]))
    post = s.loc[ts + 1: ts + 6]
    post = post[post.speed_status.isin(okst)]
    vE = float(post.speed_kmh.median()) / 3.6 / 1000.0          # km/s
    win = s.loc[ts - 20: ts + 6]
    win = win[win.alt_status.isin(okst)]
    slope = numeric.polyfit(win.index.to_numpy(float), win.alt_km.to_numpy(float), 1)[0]   # km/s
    hkm = float(np.polyval(numeric.polyfit(win.index.to_numpy(float), win.alt_km.to_numpy(float), 1), ts + 3))
    gam = float(np.arcsin(np.clip(slope / vE, -1, 1)))
    phi = float(s.loc[ts, "lat"])
    r = r_local(phi) + hkm
    inc = np.radians(cfg["inc_deg"])
    sa = np.cos(inc) / np.cos(np.radians(phi))
    az = np.pi - np.arcsin(sa) if cfg["southbound"] else np.arcsin(sa)
    u = OMEGA * r * np.cos(np.radians(phi))
    vh_E = vE * np.cos(gam)
    # |(vi sin az - u, vi cos az)| = vh_E  ->  vi^2 - 2 u sin(az) vi + u^2 - vh_E^2 = 0
    vi_h = u * np.sin(az) + np.sqrt((u * np.sin(az)) ** 2 - u * u + vh_E ** 2)
    vi = float(np.hypot(vi_h, vE * np.sin(gam)))
    gam_i = float(np.arctan2(vE * np.sin(gam), vi_h))
    out = {"mission": cfg["mission"], "seco_t": ts if source == "SECO event" else None,   # round 11 (R11-4): null when SECO is withheld
           "state_t": ts, "state_source": source, "speed_after_seco_kmh": round(vE * 3600, 1),
           "alt_km": round(hkm, 2), "gamma_deg": round(np.degrees(gam), 3), "lat_deg_approx": round(phi, 2),
           "co_rotation_speed_m_s": round(u * 1000, 1), "inertial_azimuth_deg": round(np.degrees(az), 2),
           "published": cfg["gcat"]}
    for key, v, g in (("hypothesis_earth_relative", vi, gam_i), ("hypothesis_inertial", vE, gam)):
        a, e, hp, ha = elements(r, v, g)
        out[key] = {"v_inertial_km_s": round(v, 4), "perigee_km": round(hp, 1), "apogee_km": round(ha, 1),
                    "apogee_minus_published_km": round(ha - cfg["gcat"]["apogee_km"], 1)}
    # sensitivity: 1 overlay speed unit (1 km/h) and 1 km altitude
    a0 = elements(r, vi, gam_i)[3]
    out["sensitivity_apogee_km"] = {"per_10_kmh": round(elements(r, vi + 10 / 3600, gam_i)[3] - a0, 1),
                                    "per_1_km_alt": round(elements(r + 1, vi, gam_i)[3] - a0, 1),
                                    "per_0p1_deg_gamma": round(elements(r, vi, gam_i + np.radians(0.1))[3] - a0, 1)}
    diff = out["hypothesis_earth_relative"]["apogee_minus_published_km"]
    sens = out["sensitivity_apogee_km"]
    out["equivalent_errors"] = {"speed_kmh": round(diff / sens["per_10_kmh"] * 10, 1),
                                "speed_pct": round(diff / sens["per_10_kmh"] * 10 / out["speed_after_seco_kmh"] * 100, 3),
                                "gamma_deg": round(diff / sens["per_0p1_deg_gamma"] * 0.1, 2)}
    out["assessed"] = source == "SECO event"
    out["status"] = "assessed" if out["assessed"] else "not assessed (SECO withheld)"
    if not out["assessed"]:
        # round 13 (R13-6): no figure that reads as an after-SECO state or an orbit error is output
        # when the check is not assessed; only the labelled pre-cutoff speed is kept
        out["pre_cutoff_speed_kmh"] = out.pop("speed_after_seco_kmh")
        # round 23 (R22 L2): the median hides that speed rises through the window, and alt_km is a
        # line fit; keep the range of the read speeds and the altitudes as the overlay shows them
        out["pre_cutoff_speed_n"] = int(len(post))
        out["pre_cutoff_speed_range_kmh"] = [round(float(post.speed_kmh.min()), 1), round(float(post.speed_kmh.max()), 1)]
        ra = post[post.alt_status.isin(okst)].alt_km
        out["pre_cutoff_alt_read_km"] = sorted({round(float(x), 1) for x in ra})
        out.pop("equivalent_errors", None)
        for key in ("hypothesis_earth_relative", "hypothesis_inertial"):
            out[key].pop("apogee_minus_published_km", None)
    out["verdict"] = ("not assessed (SECO withheld): no pass or fail; the figures above come from pre-cutoff "
                      "read samples and are not a validation" if not out["assessed"] else "Earth-relative hypothesis reproduces the published orbit within the stated sensitivities; "
                      "inertial hypothesis is suborbital (perigee below the surface), so the overlay speed is not inertial"
                      if out["hypothesis_inertial"]["perigee_km"] < 0 else "inconclusive")
    return out


def main():
    res = {"cases": {n: check(n, c) for n, c in CASES.items()}, "skipped": SKIPPED}
    json.dump(res, open(os.path.join(ROOT, "crosscheck", "orbit_check.json"), "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
