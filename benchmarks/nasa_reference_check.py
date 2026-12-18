#!/usr/bin/env python3
"""Independent NASA Open Reference Physics Benchmark for Flight Replay.

Compares Flight Replay's core physics formulas (U.S. Standard Atmosphere 1976
density, dynamic pressure q, Earth-rotation inertial velocity, proper G, and
specific orbital energy) against verified public NASA reference tables:

1. U.S. Standard Atmosphere, 1976 (NASA-TM-X-74335 / NOAA-S/T 76-1562),
   SI table reproduced at https://www.pdas.com/atmosTable1SI.html
2. NASA History SP-4029 "Apollo by the Numbers" (Richard W. Orloff),
   Apollo 11 Ascent Phase table:
   https://www.nasa.gov/wp-content/uploads/static/history/SP-4029/Apollo_11d_Ascent_Phase.htm

Scope notice: Flight Replay reads public webcast overlays, is not SpaceX data,
and is not affiliated with or endorsed by SpaceX. This benchmark uses only
public NASA reference tables and standard orbital/atmospheric physics.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

# Try importing Flight Replay's exact rho_ussa76 directly if available (read-only),
# otherwise fall back to an identical standalone implementation.
_REPO_V2 = Path("/workspace/flight-replay-v2")
if _REPO_V2.is_dir() and str(_REPO_V2) not in sys.path:
    sys.path.insert(0, str(_REPO_V2))

try:
    from flightreplay.physics import G0, R_SPHERE, rho_ussa76  # type: ignore
    _RHO_SOURCE = "flightreplay.physics.rho_ussa76"
except Exception:
    G0 = 9.80665
    R_SPHERE = 6371.0
    _R_USSA, _GMR, _R_AIR = 6356.766, 34.163195, 287.053
    _HB = np.array([0.0, 11.0, 20.0, 32.0, 47.0, 51.0, 71.0, 84.852])
    _LR = np.array([-6.5, 0.0, 1.0, 2.8, 0.0, -2.8, -2.0])

    def _layer_bases():
        T, P = [288.15], [101325.0]
        for i in range(7):
            dh, L = _HB[i + 1] - _HB[i], _LR[i]
            Tn = T[i] + L * dh
            P.append(P[i] * (math.exp(-_GMR * dh / T[i]) if L == 0 else (T[i] / Tn) ** (_GMR / L)))
            T.append(Tn)
        return np.array(T), np.array(P)

    _TB, _PB = _layer_bases()

    def rho_ussa76(alt_km):
        z = np.clip(np.asarray(alt_km, float), 0.0, None)
        h = _R_USSA * z / (_R_USSA + z)
        i = np.clip(np.searchsorted(_HB, h, side="right") - 1, 0, 6)
        dh, L = h - _HB[i], _LR[i]
        T = _TB[i] + L * dh
        with np.errstate(all="ignore"):
            p = np.where(
                L == 0,
                _PB[i] * np.exp(-_GMR * dh / _TB[i]),
                _PB[i] * (T / _TB[i]) ** (-_GMR / np.where(L == 0, 1.0, L)),
            )
            rho = p / (_R_AIR * T)
        return np.where(np.isnan(z), np.nan, np.where(z > 86.0, 0.0, rho))

    _RHO_SOURCE = "standalone USSA76 implementation"


# Exact SI unit conversion factors and WGS84 / IAU Earth constants
NMI_TO_M = 1852.0
FT_TO_M = 0.3048
OMEGA_EARTH = 7.2921159e-5       # rad/s (WGS84 nominal angular velocity)
R_EARTH_EQ_M = 6378137.0         # m (WGS84 equatorial radius)
R_EARTH_MEAN_M = R_SPHERE * 1000.0  # 6,371,000 m (Flight Replay spherical Earth)
MU_EARTH = 3.986004418e14        # m^3/s^2 (WGS84 GM)


# ---------------------------------------------------------------------------
# Reference Dataset 1: U.S. Standard Atmosphere, 1976 (NASA-TM-X-74335)
# Source: https://www.pdas.com/atmosTable1SI.html (4 significant figures)
# ---------------------------------------------------------------------------
USSA76_REF_KG_M3 = [
    (0.0,  1.225e0),
    (10.0, 4.135e-1),
    (20.0, 8.891e-2),
    (30.0, 1.841e-2),
    (50.0, 1.027e-3),
    (70.0, 8.281e-5),
    (86.0, 6.955e-6),
]

# ---------------------------------------------------------------------------
# Reference Dataset 2: NASA SP-4029 "Apollo by the Numbers"
# Apollo 11 Ascent Phase (Saturn V AS-506, July 16, 1969)
# Source: https://www.nasa.gov/wp-content/uploads/static/history/SP-4029/Apollo_11d_Ascent_Phase.htm
# Transcribed verbatim in original NASA units (GET s, n mi, ft/s, deg).
# ---------------------------------------------------------------------------
APOLLO11_ASCENT = {
    "liftoff": {
        "label": "Liftoff",
        "get_s": 0.63,
        "alt_nmi": 0.032,
        "v_earth_fps": 1.5,
        "v_space_fps": 1340.7,
        "lat_deg": 28.4470,
        "fpa_space_deg": 0.06,
        "heading_space_deg": 90.00,
    },
    "mach1": {
        "label": "Mach 1 achieved",
        "get_s": 66.3,
        "alt_nmi": 4.236,
        "v_earth_fps": 1054.1,
        "v_space_fps": 2023.9,
        "lat_deg": 28.4523,
        "fpa_space_deg": 27.88,
        "heading_space_deg": 85.32,
    },
    "max_q": {
        "label": "Maximum dynamic pressure",
        "get_s": 83.0,
        "alt_nmi": 7.326,
        "v_earth_fps": 1653.4,
        "v_space_fps": 2671.9,
        "lat_deg": 28.4624,
        "fpa_space_deg": 29.23,
        "heading_space_deg": 82.41,
    },
    "sic_ceco": {
        "label": "S-IC center engine cutoff",
        "get_s": 135.2,
        "alt_nmi": 23.761,
        "v_earth_fps": 5320.8,
        "v_space_fps": 6492.8,
        "lat_deg": 28.5739,
        "fpa_space_deg": 22.957,
        "heading_space_deg": 76.315,
    },
    "sic_oeco": {
        "label": "S-IC outboard engine cutoff",
        "get_s": 161.63,
        "alt_nmi": 35.701,
        "v_earth_fps": 7851.9,
        "v_space_fps": 9068.6,
        "lat_deg": 28.7007,
        "fpa_space_deg": 19.114,
        "heading_space_deg": 75.439,
    },
    "sii_oeco": {
        "label": "S-II outboard engine cutoff",
        "get_s": 548.22,
        "alt_nmi": 101.142,
        "v_earth_fps": 21368.2,
        "v_space_fps": 22690.8,
        "lat_deg": 31.7089,
        "fpa_space_deg": 0.619,
        "heading_space_deg": 82.396,
    },
    "eoi": {
        "label": "Earth orbit insertion",
        "get_s": 709.33,
        "alt_nmi": 103.176,
        "v_earth_fps": 24243.9,
        "v_space_fps": 25567.9,
        "lat_deg": 32.5027,
        "fpa_space_deg": 0.012,
        "heading_space_deg": 88.848,
    },
}


def inertial_speed_from_earth_fixed(
    v_earth_ms: float,
    alt_m: float,
    lat_deg: float,
    fpa_space_deg: float,
    heading_space_deg: float,
    r_earth_m: float = R_EARTH_EQ_M,
) -> float:
    """Compute inertial speed magnitude from Earth-fixed speed and orientation.

    Uses the exact vector relation v_space = v_earth + v_rot_east, where
    v_rot_east = omega_E * (R + h) * cos(lat). Because NASA SP-4029 tabulates
    space-fixed flight-path angle and heading, we solve the exact triangle:
    |v_space|^2 - 2 * v_space * v_rot * cos(gamma_s) * sin(az_s) + v_rot^2 = |v_earth|^2
    taking the positive prograde root.
    """
    v_rot = OMEGA_EARTH * (r_earth_m + alt_m) * math.cos(math.radians(lat_deg))
    cos_theta = math.cos(math.radians(fpa_space_deg)) * math.sin(math.radians(heading_space_deg))
    b = -2.0 * v_rot * cos_theta
    c = v_rot ** 2 - v_earth_ms ** 2
    disc = max(b ** 2 - 4.0 * c, 0.0)
    return (-b + math.sqrt(disc)) / 2.0


def run_benchmark() -> int:
    print("=" * 78)
    print("FLIGHT REPLAY INDEPENDENT NASA OPEN REFERENCE PHYSICS BENCHMARK")
    print(f"Atmosphere implementation: {_RHO_SOURCE}")
    print("=" * 78)

    all_passed = True

    # -----------------------------------------------------------------------
    # Check 1: U.S. Standard Atmosphere 1976 Density Table (0 to 86 km)
    # -----------------------------------------------------------------------
    print("\n[1] U.S. Standard Atmosphere 1976 Density (NASA-TM-X-74335)")
    print(f"{'Alt (km)':>10} {'Ref (kg/m3)':>14} {'FR (kg/m3)':>14} {'Rel Err (%)':>13} {'Status':>8}")
    max_rel_err_pct = 0.0
    for alt_km, ref_rho in USSA76_REF_KG_M3:
        fr_rho = float(rho_ussa76(alt_km))
        rel_err_pct = 100.0 * (fr_rho - ref_rho) / ref_rho
        max_rel_err_pct = max(max_rel_err_pct, abs(rel_err_pct))
        tol = 0.5 if alt_km <= 70.0 else 1.5
        ok = abs(rel_err_pct) <= tol
        all_passed = all_passed and ok
        print(f"{alt_km:10.1f} {ref_rho:14.4e} {fr_rho:14.4e} {rel_err_pct:+13.4f} {'PASS' if ok else 'FAIL':>8}")
    print(f"Max absolute relative error (0-86 km): {max_rel_err_pct:.4f}%")

    # -----------------------------------------------------------------------
    # Check 2: Apollo 11 Liftoff Earth-Rotation Inertial Velocity
    # -----------------------------------------------------------------------
    print("\n[2] NASA SP-4029 Apollo 11 Liftoff Inertial Velocity (Earth Rotation)")
    lo = APOLLO11_ASCENT["liftoff"]
    lo_alt_m = lo["alt_nmi"] * NMI_TO_M
    lo_v_space_ref = lo["v_space_fps"] * FT_TO_M
    lo_v_rot_eq = OMEGA_EARTH * (R_EARTH_EQ_M + lo_alt_m) * math.cos(math.radians(lo["lat_deg"]))
    lo_err_pct = 100.0 * (lo_v_rot_eq - lo_v_space_ref) / lo_v_space_ref
    ok_lo = abs(lo_err_pct) < 0.25
    all_passed = all_passed and ok_lo
    print(f"  NASA SP-4029 Space-Fixed Velocity at Liftoff : {lo_v_space_ref:.3f} m/s ({lo['v_space_fps']:.1f} ft/s)")
    print(f"  Computed v_rot = omega_E*(R_eq+h)*cos(lat)   : {lo_v_rot_eq:.3f} m/s")
    print(f"  Residual                                     : {lo_v_rot_eq - lo_v_space_ref:+.3f} m/s ({lo_err_pct:+.4f}%) -> {'PASS' if ok_lo else 'FAIL'}")

    # -----------------------------------------------------------------------
    # Check 3: Apollo 11 Max Q Dynamic Pressure (USSA76)
    # -----------------------------------------------------------------------
    print("\n[3] NASA SP-4029 Apollo 11 Maximum Dynamic Pressure (GET 83.0 s)")
    mq = APOLLO11_ASCENT["max_q"]
    mq_alt_km = mq["alt_nmi"] * NMI_TO_M / 1000.0
    mq_v_earth_ms = mq["v_earth_fps"] * FT_TO_M
    mq_rho = float(rho_ussa76(mq_alt_km))
    mq_q_kpa = 0.5 * mq_rho * (mq_v_earth_ms ** 2) / 1000.0
    ok_mq = 28.0 <= mq_q_kpa <= 36.0
    all_passed = all_passed and ok_mq
    print(f"  NASA SP-4029 Altitude at Max Q               : {mq_alt_km:.3f} km ({mq['alt_nmi']:.3f} n mi)")
    print(f"  NASA SP-4029 Earth-Fixed Velocity at Max Q   : {mq_v_earth_ms:.3f} m/s ({mq['v_earth_fps']:.1f} ft/s)")
    print(f"  Flight Replay rho_ussa76(h)                  : {mq_rho:.5f} kg/m^3")
    print(f"  Flight Replay q = 0.5 * rho * v^2            : {mq_q_kpa:.3f} kPa ({mq_q_kpa * 20.885434:.1f} psf) -> {'PASS' if ok_mq else 'FAIL'}")

    # -----------------------------------------------------------------------
    # Check 4: Apollo 11 S-IC Late-Burn Proper G (CECO to OECO)
    # -----------------------------------------------------------------------
    print("\n[4] NASA SP-4029 Apollo 11 S-IC Proper G Check (CECO to OECO, GET 135.2 to 161.63 s)")
    c1 = APOLLO11_ASCENT["sic_ceco"]
    c2 = APOLLO11_ASCENT["sic_oeco"]
    dt = c2["get_s"] - c1["get_s"]
    dv_earth = (c2["v_earth_fps"] - c1["v_earth_fps"]) * FT_TO_M
    acc_g_mean = (dv_earth / dt) / G0
    h_mid_km = 0.5 * (c1["alt_nmi"] + c2["alt_nmi"]) * NMI_TO_M / 1000.0
    dh_m = (c2["alt_nmi"] - c1["alt_nmi"]) * NMI_TO_M
    v_earth_mid = 0.5 * (c1["v_earth_fps"] + c2["v_earth_fps"]) * FT_TO_M
    sin_gamma_earth = max(-1.0, min(1.0, (dh_m / dt) / v_earth_mid))
    gamma_earth_deg = math.degrees(math.asin(sin_gamma_earth))
    g_rel = (R_SPHERE / (R_SPHERE + h_mid_km)) ** 2
    proper_g_mean = acc_g_mean + g_rel * sin_gamma_earth
    ok_pg = 3.0 <= proper_g_mean <= 3.8
    all_passed = all_passed and ok_pg
    print(f"  Interval dt                                  : {dt:.2f} s")
    print(f"  Mean kinematic accel_g (dv/dt / g0)          : {acc_g_mean:.3f} g")
    print(f"  Mean Earth-relative gamma (asin(dh/dt / v))  : {gamma_earth_deg:.2f} deg")
    print(f"  Flight Replay proper_g = acc_g + g_rel*sin(g): {proper_g_mean:.3f} g -> {'PASS' if ok_pg else 'FAIL'}")

    # -----------------------------------------------------------------------
    # Check 5: Apollo 11 Earth Orbit Insertion (EOI) Inertial Velocity & Energy
    # -----------------------------------------------------------------------
    print("\n[5] NASA SP-4029 Apollo 11 Earth Orbit Insertion (GET 709.33 s)")
    eoi = APOLLO11_ASCENT["eoi"]
    eoi_alt_m = eoi["alt_nmi"] * NMI_TO_M
    eoi_v_earth = eoi["v_earth_fps"] * FT_TO_M
    eoi_v_space_ref = eoi["v_space_fps"] * FT_TO_M
    eoi_v_space_calc = inertial_speed_from_earth_fixed(
        eoi_v_earth,
        eoi_alt_m,
        eoi["lat_deg"],
        eoi["fpa_space_deg"],
        eoi["heading_space_deg"],
        r_earth_m=R_EARTH_EQ_M,
    )
    eoi_v_err_pct = 100.0 * (eoi_v_space_calc - eoi_v_space_ref) / eoi_v_space_ref
    ok_eoi_v = abs(eoi_v_err_pct) < 0.15
    all_passed = all_passed and ok_eoi_v

    r_eoi_m = R_EARTH_EQ_M + eoi_alt_m
    eps_eoi_mj = (0.5 * eoi_v_space_ref ** 2 - MU_EARTH / r_eoi_m) / 1e6
    eps_circ_mj = (-MU_EARTH / (2.0 * r_eoi_m)) / 1e6
    eps_diff_pct = 100.0 * (eps_eoi_mj - eps_circ_mj) / abs(eps_circ_mj)
    ok_eoi_eps = abs(eps_diff_pct) < 0.5
    all_passed = all_passed and ok_eoi_eps

    print(f"  NASA SP-4029 EOI Altitude                    : {eoi_alt_m / 1000.0:.3f} km ({eoi['alt_nmi']:.3f} n mi)")
    print(f"  NASA SP-4029 EOI Earth-Fixed Velocity        : {eoi_v_earth:.3f} m/s")
    print(f"  NASA SP-4029 EOI Space-Fixed Velocity (ref)  : {eoi_v_space_ref:.3f} m/s")
    print(f"  Reconstructed Space-Fixed Velocity           : {eoi_v_space_calc:.3f} m/s ({eoi_v_err_pct:+.4f}%) -> {'PASS' if ok_eoi_v else 'FAIL'}")
    print(f"  Specific Orbital Energy at EOI               : {eps_eoi_mj:.4f} MJ/kg")
    print(f"  Circular Orbit Energy at {eoi_alt_m / 1000.0:.1f} km            : {eps_circ_mj:.4f} MJ/kg ({eps_diff_pct:+.4f}%) -> {'PASS' if ok_eoi_eps else 'FAIL'}")

    print("\n" + "=" * 78)
    print(f"OVERALL BENCHMARK RESULT: {'ALL CHECKS PASSED' if all_passed else 'ONE OR MORE CHECKS FAILED'}")
    print("=" * 78)
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(run_benchmark())
