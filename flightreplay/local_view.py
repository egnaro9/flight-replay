"""Local-only private telemetry parser, WGS-84 GNC converter, and hardened 127.0.0.1 viewer bridge."""

from __future__ import annotations

import csv
import hmac
import http.server
import io
import json
import math
import mimetypes
import queue
import re
import secrets
import sys
import tempfile
import threading
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any

# Hardened Content-Security-Policy blocking outbound requests, framing, plugins, and form exfiltration.
STRICT_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "connect-src 'self'; "
    "font-src 'self' data:; "
    "object-src 'none'; "
    "frame-ancestors 'none'; "
    "base-uri 'none'; "
    "form-action 'none';"
)

NO_CACHE_CONTROL = "no-store, no-cache, must-revalidate, max-age=0"
TOKEN_HEADER = "X-FlightReplay-Token"

# Resource / DoS limits
MAX_FILE_BYTES = 50 * 1024 * 1024      # 50 MiB max local CSV/JSON file
MAX_PUSH_BYTES = 2 * 1024 * 1024       # 2 MiB max POST /api/local-push body
MAX_ROWS = 200_000                     # 200,000 max telemetry rows
MAX_CUSTOM_CHANNELS = 64               # 64 max custom numeric channels

# WGS-84 ellipsoid constants
WGS84_A = 6378137.0
WGS84_F = 1.0 / 298.257223563
WGS84_B = WGS84_A * (1.0 - WGS84_F)
WGS84_E2 = 2.0 * WGS84_F - WGS84_F * WGS84_F
WGS84_EP2 = (WGS84_A * WGS84_A - WGS84_B * WGS84_B) / (WGS84_B * WGS84_B)

G0 = 9.80665
R_EARTH_KM = 6371.0
DEG = math.pi / 180.0

DEFAULT_SITE = {
    "name": "Local Telemetry Site (Spaceport America)",
    "lat": 32.990,
    "lon": -106.975,
}

TIME_ALIASES = ("t", "t_s", "time", "time_s", "mission_time", "mission_time_s", "met", "met_s", "elapsed_s", "sec", "seconds")
ALT_ALIASES = ("alt_km", "altitude_km", "alt_m", "altitude_m", "height_m", "alt", "altitude", "h_km", "h_m")
VEL_ALIASES = ("speed_kmh", "vel_kmh", "velocity_kmh", "v_kmh", "vel_ms", "velocity_ms", "speed_ms", "v_ms", "speed", "vel", "velocity")
LAT_ALIASES = ("lat", "latitude", "lat_deg")
LON_ALIASES = ("lon", "lng", "longitude", "lon_deg")
VEH_ALIASES = ("vehicle", "stage", "veh", "body")
Q_ALIASES = ("q_kpa", "dynamic_pressure_kpa", "q")
G_ALIASES = ("g_load", "proper_g", "accel_g", "g")
ALT_STATUS_ALIASES = ("alt_status", "altitude_status")
SPEED_STATUS_ALIASES = ("speed_status", "vel_status", "velocity_status")

ECEF_X_ALIASES = ("x", "x_m", "ecef_x", "ecef_x_m")
ECEF_Y_ALIASES = ("y", "y_m", "ecef_y", "ecef_y_m")
ECEF_Z_ALIASES = ("z", "z_m", "ecef_z", "ecef_z_m")
ECEF_VX_ALIASES = ("vx", "vx_ms", "ecef_vx", "ecef_vx_ms")
ECEF_VY_ALIASES = ("vy", "vy_ms", "ecef_vy", "ecef_vy_ms")
ECEF_VZ_ALIASES = ("vz", "vz_ms", "ecef_vz", "ecef_vz_ms")

QW_ALIASES = ("qw", "q_w", "quat_w")
QX_ALIASES = ("qx", "q_x", "quat_x")
QY_ALIASES = ("qy", "q_y", "quat_y")
QZ_ALIASES = ("qz", "q_z", "quat_z")

PITCH_ALIASES = ("pitch_deg", "pitch")
YAW_ALIASES = ("yaw_deg", "yaw")
ROLL_ALIASES = ("roll_deg", "roll")

THROTTLE_ALIASES = ("throttle", "throttle_frac", "throttle_pct", "throttle_percent")
EVENT_ALIASES = ("event", "event_label", "discrete_event", "events")

_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")
_HTML_TAG_RE = re.compile(r"<[^>]*>")
_UNSAFE_CHARS_RE = re.compile(r"[<>\x22\x27&\x60]+")


def _reject_nonfinite_json_const(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant is not allowed: {token}")


def _strict_json_loads(text: str) -> Any:
    return json.loads(text, parse_constant=_reject_nonfinite_json_const)


def sanitize_text(val: Any, max_len: int = 120) -> str:
    """Strip control characters, HTML tags, and angle brackets, and cap length."""
    s = str(val or "")
    s = _CTRL_RE.sub(" ", s)
    s = _HTML_TAG_RE.sub("", s)
    s = _UNSAFE_CHARS_RE.sub("", s)
    s = " ".join(s.split())
    if len(s) > max_len:
        s = s[:max_len].rstrip()
    return s


def sanitize_channel_name(name: Any, max_len: int = 64) -> str:
    """Sanitize a custom numeric channel name to safe identifier characters."""
    s = sanitize_text(name, max_len=max_len)
    s = re.sub(r"[^A-Za-z0-9_.:/-]+", "_", s).strip("_")
    if len(s) > max_len:
        s = s[:max_len]
    return s or "channel"


def ecef_to_geodetic(x_m: float, y_m: float, z_m: float) -> tuple[float, float, float]:
    """Convert WGS-84 ECEF coordinates (meters) to geodetic (lat_deg, lon_deg, alt_km)."""
    p = math.hypot(x_m, y_m)
    if p < 1e-12:
        lat_rad = math.copysign(math.pi / 2.0, z_m)
        lon_rad = 0.0
        alt_m = abs(z_m) - WGS84_B
        return (math.degrees(lat_rad), math.degrees(lon_rad), alt_m / 1000.0)

    lon_rad = math.atan2(y_m, x_m)
    theta = math.atan2(z_m * WGS84_A, p * WGS84_B)
    sin_t = math.sin(theta)
    cos_t = math.cos(theta)
    lat_rad = math.atan2(
        z_m + WGS84_EP2 * WGS84_B * sin_t * sin_t * sin_t,
        p - WGS84_E2 * WGS84_A * cos_t * cos_t * cos_t,
    )
    for _ in range(2):
        sin_lat = math.sin(lat_rad)
        n = WGS84_A / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
        lat_rad = math.atan2(z_m + WGS84_E2 * n * sin_lat, p)

    sin_lat = math.sin(lat_rad)
    cos_lat = math.cos(lat_rad)
    n = WGS84_A / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
    if abs(cos_lat) > 1e-10:
        alt_m = p / cos_lat - n
    else:
        alt_m = abs(z_m) / abs(sin_lat) - n * (1.0 - WGS84_E2)

    return (math.degrees(lat_rad), math.degrees(lon_rad), alt_m / 1000.0)


def geodetic_to_ecef(lat_deg: float, lon_deg: float, alt_km: float) -> tuple[float, float, float]:
    """Convert WGS-84 geodetic (lat_deg, lon_deg, alt_km) to ECEF (x_m, y_m, z_m)."""
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    alt_m = alt_km * 1000.0
    sin_lat = math.sin(lat)
    cos_lat = math.cos(lat)
    n = WGS84_A / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
    x = (n + alt_m) * cos_lat * math.cos(lon)
    y = (n + alt_m) * cos_lat * math.sin(lon)
    z = (n * (1.0 - WGS84_E2) + alt_m) * sin_lat
    return (x, y, z)


def _norm_col(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name or "").strip().lower()).strip("_")


def _to_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    s = str(val).strip()
    if not s:
        return None
    try:
        f = float(s)
    except ValueError:
        return None
    return f if math.isfinite(f) else None


def _std_rho(h_km: float) -> float:
    h = max(0.0, h_km)
    if h > 120.0:
        return 0.0
    if h <= 11.0:
        return 1.225 * ((1.0 - 0.0065 * h * 1000.0 / 288.15) ** 4.2561)
    if h <= 25.0:
        return 0.3639 * math.exp(-(h - 11.0) / 6.3416)
    return 0.04008 * math.exp(-(h - 25.0) / 7.2)


def _dest_point(lat_deg: float, lon_deg: float, az_deg: float, dist_km: float) -> tuple[float, float]:
    lat1 = lat_deg * DEG
    lon1 = lon_deg * DEG
    brng = az_deg * DEG
    d = dist_km / R_EARTH_KM
    sin_lat1 = math.sin(lat1)
    cos_lat1 = math.cos(lat1)
    sin_d = math.sin(d)
    cos_d = math.cos(d)
    lat2 = math.asin(max(-1.0, min(1.0, sin_lat1 * cos_d + cos_lat1 * sin_d * math.cos(brng))))
    lon2 = lon1 + math.atan2(math.sin(brng) * sin_d * cos_lat1, cos_d - sin_lat1 * math.sin(lat2))
    return (lat2 / DEG, (((lon2 / DEG) + 540.0) % 360.0) - 180.0)


def _find_col(norm_headers: list[str], aliases: tuple[str, ...]) -> tuple[int, str] | None:
    for alias in aliases:
        if alias in norm_headers:
            idx = norm_headers.index(alias)
            return (idx, norm_headers[idx])
    return None


def _normalize_quat(qw: float | None, qx: float | None, qy: float | None, qz: float | None) -> list[float] | None:
    if qw is None or qx is None or qy is None or qz is None:
        return None
    norm = math.sqrt(qw * qw + qx * qx + qy * qy + qz * qz)
    if norm < 1e-12:
        return None
    return [
        round(qw / norm, 8),
        round(qx / norm, 8),
        round(qy / norm, 8),
        round(qz / norm, 8),
    ]


def _detect_events(vehicles: dict[str, dict[str, Any]], explicit_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = list(explicit_events)
    seen = {(e.get("key"), e.get("vehicle"), round(float(e.get("t", 0.0)), 2)) for e in events}

    def add_ev(key: str, label: str, t_val: float, vid: str, value: float | None, basis: str) -> None:
        sig = (key, vid, round(t_val, 2))
        if sig in seen:
            return
        seen.add(sig)
        events.append({
            "key": key,
            "label": sanitize_text(label, max_len=80) or key,
            "t": round(t_val, 3),
            "vehicle": vid,
            "value": value,
            "basis": basis,
        })

    for vid, v in vehicles.items():
        ts = v["t"]
        alts = v["alt_km"]
        qs = v["q_kpa"]
        if not ts:
            continue
        add_ev("liftoff", "Liftoff", float(ts[0]), vid, 0.0, "telemetry")

        best_alt = -1.0
        best_alt_i = -1
        best_q = -1.0
        best_q_i = -1
        for i in range(len(ts)):
            if alts[i] is not None and alts[i] > best_alt:
                best_alt = alts[i]
                best_alt_i = i
            if qs[i] is not None and qs[i] > best_q:
                best_q = qs[i]
                best_q_i = i
        if best_q_i >= 0 and best_q > 0.1:
            add_ev("max_q", "Max Q", float(ts[best_q_i]), vid, round(best_q, 2), "derived")
        if best_alt_i >= 0 and best_alt > 0.05:
            add_ev("apogee", "Apogee", float(ts[best_alt_i]), vid, round(best_alt, 3), "telemetry")

    events.sort(key=lambda e: (float(e.get("t", 0.0)), str(e.get("key", ""))))
    return events


def parse_rows_to_flight(
    rows: list[dict[str, Any]],
    source_name: str = "local_flight.csv",
    azimuth_deg: float = 90.0,
) -> dict[str, Any]:
    """Normalize a list of row dicts (from CSV or row-array JSON) into Flight Replay local schema."""
    if not rows:
        raise ValueError("Telemetry input has no data rows.")
    if len(rows) > MAX_ROWS:
        raise ValueError(f"Telemetry input exceeds maximum row limit ({MAX_ROWS}).")

    raw_headers: list[str] = []
    seen_h: set[str] = set()
    for r in rows:
        for k in r.keys():
            ks = str(k)
            if ks not in seen_h:
                seen_h.add(ks)
                raw_headers.append(ks)

    norm_headers = [_norm_col(h) for h in raw_headers]
    norm_to_raw = {norm_headers[i]: raw_headers[i] for i in range(len(raw_headers))}

    time_col = _find_col(norm_headers, TIME_ALIASES)
    if time_col is None:
        raise ValueError(f"Missing time column (expected one of: {', '.join(TIME_ALIASES[:5])}).")

    alt_col = _find_col(norm_headers, ALT_ALIASES)
    vel_col = _find_col(norm_headers, VEL_ALIASES)
    lat_col = _find_col(norm_headers, LAT_ALIASES)
    lon_col = _find_col(norm_headers, LON_ALIASES)
    veh_col = _find_col(norm_headers, VEH_ALIASES)
    q_col = _find_col(norm_headers, Q_ALIASES)
    g_col = _find_col(norm_headers, G_ALIASES)
    alt_st_col = _find_col(norm_headers, ALT_STATUS_ALIASES)
    sp_st_col = _find_col(norm_headers, SPEED_STATUS_ALIASES)

    ex_col = _find_col(norm_headers, ECEF_X_ALIASES)
    ey_col = _find_col(norm_headers, ECEF_Y_ALIASES)
    ez_col = _find_col(norm_headers, ECEF_Z_ALIASES)
    evx_col = _find_col(norm_headers, ECEF_VX_ALIASES)
    evy_col = _find_col(norm_headers, ECEF_VY_ALIASES)
    evz_col = _find_col(norm_headers, ECEF_VZ_ALIASES)
    has_ecef_pos_cols = ex_col is not None and ey_col is not None and ez_col is not None
    has_ecef_vel_cols = evx_col is not None and evy_col is not None and evz_col is not None

    qw_col = _find_col(norm_headers, QW_ALIASES)
    qx_col = _find_col(norm_headers, QX_ALIASES)
    qy_col = _find_col(norm_headers, QY_ALIASES)
    qz_col = _find_col(norm_headers, QZ_ALIASES)
    has_quat_cols = qw_col is not None and qx_col is not None and qy_col is not None and qz_col is not None

    pitch_col = _find_col(norm_headers, PITCH_ALIASES)
    yaw_col = _find_col(norm_headers, YAW_ALIASES)
    roll_col = _find_col(norm_headers, ROLL_ALIASES)
    has_euler_cols = pitch_col is not None or yaw_col is not None or roll_col is not None

    thr_col = _find_col(norm_headers, THROTTLE_ALIASES)
    ev_col = _find_col(norm_headers, EVENT_ALIASES)

    if alt_col is None and vel_col is None and not has_ecef_pos_cols and not has_ecef_vel_cols:
        raise ValueError("Missing altitude, velocity, or ECEF state columns.")

    known_norm = {
        c[1]
        for c in (
            time_col, alt_col, vel_col, lat_col, lon_col, veh_col, q_col, g_col,
            alt_st_col, sp_st_col, ex_col, ey_col, ez_col, evx_col, evy_col, evz_col,
            qw_col, qx_col, qy_col, qz_col, pitch_col, yaw_col, roll_col, thr_col, ev_col,
        )
        if c is not None
    }
    extra_cols = [(raw_headers[i], norm_headers[i]) for i in range(len(raw_headers)) if norm_headers[i] not in known_norm]

    def get_val(row: dict[str, Any], col: tuple[int, str] | None) -> Any:
        if col is None:
            return None
        return row.get(norm_to_raw[col[1]])

    parsed: list[dict[str, Any]] = []
    max_abs_alt = 0.0
    max_abs_vel = 0.0
    max_thr = 0.0

    for r in rows:
        t_val = _to_float(get_val(r, time_col))
        if t_val is None:
            continue
        alt_val = _to_float(get_val(r, alt_col))
        vel_val = _to_float(get_val(r, vel_col))
        lat_val = _to_float(get_val(r, lat_col))
        lon_val = _to_float(get_val(r, lon_col))

        ex = _to_float(get_val(r, ex_col)) if has_ecef_pos_cols else None
        ey = _to_float(get_val(r, ey_col)) if has_ecef_pos_cols else None
        ez = _to_float(get_val(r, ez_col)) if has_ecef_pos_cols else None
        evx = _to_float(get_val(r, evx_col)) if has_ecef_vel_cols else None
        evy = _to_float(get_val(r, evy_col)) if has_ecef_vel_cols else None
        evz = _to_float(get_val(r, evz_col)) if has_ecef_vel_cols else None

        if alt_val is None and vel_val is None and (ex is None or ey is None or ez is None) and (evx is None or evy is None or evz is None):
            continue

        if alt_val is not None:
            max_abs_alt = max(max_abs_alt, abs(alt_val))
        if vel_val is not None:
            max_abs_vel = max(max_abs_vel, abs(vel_val))

        thr_val = _to_float(get_val(r, thr_col))
        if thr_val is not None:
            max_thr = max(max_thr, thr_val)

        raw_veh = get_val(r, veh_col)
        veh = _norm_col(raw_veh) if raw_veh else "stage1"
        if not veh:
            veh = "stage1"

        extras: dict[str, float | None] = {}
        for raw_h, _nh in extra_cols:
            extras[raw_h] = _to_float(r.get(raw_h))

        raw_ev = get_val(r, ev_col)
        ev_str = sanitize_text(raw_ev, max_len=80) if raw_ev is not None and str(raw_ev).strip() else None

        parsed.append({
            "t": t_val,
            "alt": alt_val,
            "vel": vel_val,
            "lat": lat_val,
            "lon": lon_val,
            "veh": veh,
            "q_kpa": _to_float(get_val(r, q_col)),
            "g_load": _to_float(get_val(r, g_col)),
            "alt_status": sanitize_text(get_val(r, alt_st_col), max_len=24) if get_val(r, alt_st_col) else None,
            "speed_status": sanitize_text(get_val(r, sp_st_col), max_len=24) if get_val(r, sp_st_col) else None,
            "ecef": (ex, ey, ez) if (ex is not None and ey is not None and ez is not None) else None,
            "ecef_v": (evx, evy, evz) if (evx is not None and evy is not None and evz is not None) else None,
            "quat": _normalize_quat(
                _to_float(get_val(r, qw_col)),
                _to_float(get_val(r, qx_col)),
                _to_float(get_val(r, qy_col)),
                _to_float(get_val(r, qz_col)),
            ) if has_quat_cols else None,
            "pitch": _to_float(get_val(r, pitch_col)) if has_euler_cols else None,
            "yaw": _to_float(get_val(r, yaw_col)) if has_euler_cols else None,
            "roll": _to_float(get_val(r, roll_col)) if has_euler_cols else None,
            "throttle": thr_val,
            "event": ev_str,
            "extras": extras,
        })

    if len(parsed) < 2:
        raise ValueError("Telemetry input has fewer than 2 valid numeric rows.")

    alt_unit = "km"
    alt_to_km = 1.0
    if alt_col is not None:
        an = alt_col[1]
        if an.endswith("_m") or an in ("alt_m", "altitude_m", "height_m", "h_m"):
            alt_unit = "m"
            alt_to_km = 0.001
        elif an.endswith("_km"):
            alt_unit = "km"
            alt_to_km = 1.0
        elif max_abs_alt > 600.0:
            alt_unit = "m (auto-detected)"
            alt_to_km = 0.001
        else:
            alt_unit = "km (auto-detected)"
            alt_to_km = 1.0
    elif has_ecef_pos_cols:
        alt_unit = "km (from WGS-84 ECEF)"

    vel_unit = "km/h"
    vel_to_kmh = 1.0
    if vel_col is not None:
        vn = vel_col[1]
        if vn.endswith("_ms") or vn in ("vel_ms", "velocity_ms", "speed_ms", "v_ms"):
            vel_unit = "m/s"
            vel_to_kmh = 3.6
        elif vn.endswith("_kmh"):
            vel_unit = "km/h"
            vel_to_kmh = 1.0
        elif alt_to_km == 0.001 and max_abs_vel < 4000.0:
            vel_unit = "m/s (auto-detected)"
            vel_to_kmh = 3.6
        elif max_abs_vel > 4500.0:
            vel_unit = "km/h (auto-detected)"
            vel_to_kmh = 1.0
        else:
            vel_unit = "m/s (auto-detected)"
            vel_to_kmh = 3.6
    elif has_ecef_vel_cols:
        vel_unit = "km/h (from ECEF velocity)"

    thr_is_pct = False
    if thr_col is not None:
        if thr_col[1].endswith("_pct") or thr_col[1].endswith("_percent") or max_thr > 1.5:
            thr_is_pct = True

    used_ecef_geo = False
    for row in parsed:
        if row["ecef"] is not None:
            glat, glon, galt_km = ecef_to_geodetic(*row["ecef"])
            if row["lat"] is None:
                row["lat"] = glat
                used_ecef_geo = True
            if row["lon"] is None:
                row["lon"] = glon
                used_ecef_geo = True
            if row["alt"] is None:
                row["alt_from_ecef_km"] = galt_km
                used_ecef_geo = True
        if row["ecef_v"] is not None and row["vel"] is None:
            vx, vy, vz = row["ecef_v"]
            row["vel_from_ecef_kmh"] = math.sqrt(vx * vx + vy * vy + vz * vz) * 3.6

    site = dict(DEFAULT_SITE)
    first_ll = next((p for p in parsed if p["lat"] is not None and p["lon"] is not None), None)
    if first_ll is not None:
        site = {
            "name": sanitize_text("Local Telemetry Site (ECEF)" if used_ecef_geo else "Local Telemetry Site", 80),
            "lat": round(float(first_ll["lat"]), 6),
            "lon": round(float(first_ll["lon"]), 6),
        }

    groups: dict[str, list[dict[str, Any]]] = {}
    for row in parsed:
        groups.setdefault(row["veh"], []).append(row)

    vehicles: dict[str, dict[str, Any]] = {}
    explicit_events: list[dict[str, Any]] = []
    all_custom_names: set[str] = set()

    for vid, vrows in groups.items():
        if len(vrows) < 2:
            continue
        vrows.sort(key=lambda r: r["t"])
        n = len(vrows)
        t_arr: list[float] = []
        alt_km_arr: list[float | None] = []
        speed_kmh_arr: list[float | None] = []
        q_kpa_arr: list[float | None] = []
        g_arr: list[float | None] = []
        lat_arr: list[float] = []
        lon_arr: list[float] = []
        alt_st_arr: list[str] = []
        sp_st_arr: list[str] = []

        has_ll = any(r["lat"] is not None and r["lon"] is not None for r in vrows)
        has_ecef_pos = any(r["ecef"] is not None for r in vrows)
        has_ecef_vel = any(r["ecef_v"] is not None for r in vrows)
        has_quat = any(r["quat"] is not None for r in vrows)
        has_euler = any(
            r["pitch"] is not None or r["yaw"] is not None or r["roll"] is not None
            for r in vrows
        )
        has_thr = any(r["throttle"] is not None for r in vrows)

        downrange_km = 0.0
        for i, r in enumerate(vrows):
            t_arr.append(float(r["t"]))
            if r["alt"] is not None:
                h_km: float | None = max(0.0, float(r["alt"]) * alt_to_km)
            elif "alt_from_ecef_km" in r:
                h_km = max(0.0, float(r["alt_from_ecef_km"]))
            else:
                h_km = None

            if r["vel"] is not None:
                v_kmh: float | None = max(0.0, abs(float(r["vel"])) * vel_to_kmh)
            elif "vel_from_ecef_kmh" in r:
                v_kmh = max(0.0, float(r["vel_from_ecef_kmh"]))
            else:
                v_kmh = None

            alt_km_arr.append(round(h_km, 6) if h_km is not None else None)
            speed_kmh_arr.append(round(v_kmh, 4) if v_kmh is not None else None)
            alt_st_arr.append(r["alt_status"] or ("read" if h_km is not None else "missing"))
            sp_st_arr.append(r["speed_status"] or ("read" if v_kmh is not None else "missing"))

            if r["q_kpa"] is not None:
                q_kpa_arr.append(round(max(0.0, float(r["q_kpa"])), 4))
            elif h_km is not None and v_kmh is not None:
                v_ms = v_kmh / 3.6
                q_kpa_arr.append(round(0.5 * _std_rho(h_km) * v_ms * v_ms / 1000.0, 4))
            else:
                q_kpa_arr.append(None)

            if r["g_load"] is not None:
                g_arr.append(round(float(r["g_load"]), 4))
            else:
                g_arr.append(None)

            if has_ll and r["lat"] is not None and r["lon"] is not None:
                lat_arr.append(round(float(r["lat"]), 7))
                lon_arr.append(round(float(r["lon"]), 7))
            else:
                if i > 0:
                    dt = max(0.0, float(r["t"]) - float(vrows[i - 1]["t"]))
                    v_prev = speed_kmh_arr[i - 1]
                    if v_kmh is not None and v_prev is not None and dt > 0.0:
                        v_avg_ms = 0.5 * (v_kmh + v_prev) / 3.6
                        dh_m = 0.0
                        if h_km is not None and alt_km_arr[i - 1] is not None:
                            dh_m = (h_km - float(alt_km_arr[i - 1])) * 1000.0
                        v_vert = dh_m / dt
                        v_horiz = math.sqrt(max(0.0, v_avg_ms * v_avg_ms - v_vert * v_vert))
                        downrange_km += (v_horiz * dt) / 1000.0
                dlat, dlon = _dest_point(site["lat"], site["lon"], azimuth_deg, downrange_km)
                lat_arr.append(round(dlat, 7))
                lon_arr.append(round(dlon, 7))

            if r["event"]:
                ev_label = sanitize_text(r["event"], max_len=80)
                if ev_label:
                    ev_key = _norm_col(ev_label) or "event"
                    explicit_events.append({
                        "key": ev_key,
                        "label": ev_label,
                        "t": round(float(r["t"]), 3),
                        "vehicle": vid,
                        "value": None,
                        "basis": "telemetry",
                    })

        for i in range(n):
            if g_arr[i] is not None:
                continue
            i0 = max(0, i - 1)
            i1 = min(n - 1, i + 1)
            dt = t_arr[i1] - t_arr[i0]
            if dt > 1e-6 and speed_kmh_arr[i0] is not None and speed_kmh_arr[i1] is not None:
                dv_ms = (float(speed_kmh_arr[i1]) - float(speed_kmh_arr[i0])) / 3.6
                g_arr[i] = round(max(0.0, (dv_ms / dt + G0) / G0), 4)
            else:
                g_arr[i] = 1.0

        veh_doc: dict[str, Any] = {
            "t": t_arr,
            "alt_km": alt_km_arr,
            "speed_kmh": speed_kmh_arr,
            "q_kpa": q_kpa_arr,
            "proper_g": g_arr,
            "lat": lat_arr,
            "lon": lon_arr,
            "alt_status": alt_st_arr,
            "speed_status": sp_st_arr,
            "has_measured_attitude": bool(has_quat or has_euler),
            "has_measured_throttle": bool(has_thr),
        }

        if has_ecef_pos:
            veh_doc["ecef_x_m"] = [r["ecef"][0] if r["ecef"] is not None else None for r in vrows]
            veh_doc["ecef_y_m"] = [r["ecef"][1] if r["ecef"] is not None else None for r in vrows]
            veh_doc["ecef_z_m"] = [r["ecef"][2] if r["ecef"] is not None else None for r in vrows]
        if has_ecef_vel:
            veh_doc["ecef_vx_ms"] = [r["ecef_v"][0] if r["ecef_v"] is not None else None for r in vrows]
            veh_doc["ecef_vy_ms"] = [r["ecef_v"][1] if r["ecef_v"] is not None else None for r in vrows]
            veh_doc["ecef_vz_ms"] = [r["ecef_v"][2] if r["ecef_v"] is not None else None for r in vrows]

        if has_quat:
            veh_doc["attitude_quat"] = [r["quat"] for r in vrows]
        if has_euler:
            veh_doc["attitude_euler_deg"] = {
                "pitch": [r["pitch"] for r in vrows],
                "yaw": [r["yaw"] for r in vrows],
                "roll": [r["roll"] for r in vrows],
            }
        if has_thr:
            thr_series: list[float | None] = []
            for r in vrows:
                tv = r["throttle"]
                if tv is None:
                    thr_series.append(None)
                else:
                    norm_tv = tv / 100.0 if thr_is_pct else tv
                    thr_series.append(round(max(0.0, min(1.0, norm_tv)), 6))
            veh_doc["throttle"] = thr_series

        custom_channels: dict[str, list[float | None]] = {}
        for raw_h, _nh in extra_cols:
            if len(custom_channels) >= MAX_CUSTOM_CHANNELS:
                break
            vals = [r["extras"].get(raw_h) for r in vrows]
            if any(v is not None for v in vals):
                safe_ch = sanitize_channel_name(raw_h)
                if safe_ch in custom_channels:
                    suffix = 2
                    while f"{safe_ch}_{suffix}" in custom_channels:
                        suffix += 1
                    safe_ch = f"{safe_ch}_{suffix}"
                custom_channels[safe_ch] = vals
                all_custom_names.add(safe_ch)
        if custom_channels:
            veh_doc["custom_channels"] = custom_channels

        vehicles[vid] = veh_doc

    if not vehicles:
        raise ValueError("No vehicle in the telemetry input had at least 2 valid rows.")

    safe_source = sanitize_text(Path(source_name).name, max_len=100) or "local_telemetry"
    clean_name = re.sub(r"\.(csv|json)$", "", safe_source, flags=re.IGNORECASE) or "local_telemetry"
    id_slug = re.sub(r"[^a-z0-9]+", "_", clean_name.lower()).strip("_") or "local_telemetry"
    events = _detect_events(vehicles, explicit_events)

    return {
        "schema": "flightreplay-local/1",
        "meta": {
            "name": id_slug,
            "title": sanitize_text(f"{clean_name} (Local)", max_len=120),
            "family": "falcon",
            "site": site,
            "azimuth_deg": azimuth_deg,
            "isLocalData": True,
            "sourceFile": safe_source,
            "hasEcef": has_ecef_pos_cols or has_ecef_vel_cols,
            "hasMeasuredAttitude": any(v.get("has_measured_attitude") for v in vehicles.values()),
            "hasMeasuredThrottle": any(v.get("has_measured_throttle") for v in vehicles.values()),
            "customChannelNames": sorted(all_custom_names),
            "csvStats": {
                "totalRows": len(rows),
                "validRows": len(parsed),
                "altUnit": alt_unit,
                "velUnit": vel_unit,
                "hasLatLon": first_ll is not None,
                "columns": [sanitize_channel_name(h) for h in raw_headers[:MAX_CUSTOM_CHANNELS + 32]],
            },
        },
        "anomalies": {
            "status": "local_data",
            "flags": [],
            "incomplete": [],
            "ok": True,
        },
        "fills": [],
        "events": events,
        "vehicles": vehicles,
    }


def parse_telemetry_csv(csv_text: str, source_name: str = "local_flight.csv") -> dict[str, Any]:
    """Parse CSV text into normalized Flight Replay local flight JSON."""
    text = str(csv_text or "").lstrip("\ufeff")
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if len(lines) < 3:
        raise ValueError("CSV must contain a header line and at least 2 telemetry rows.")
    if len(lines) - 1 > MAX_ROWS:
        raise ValueError(f"CSV exceeds maximum row limit ({MAX_ROWS}).")
    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    if not reader.fieldnames:
        raise ValueError("CSV header is empty.")
    rows = [dict(r) for r in reader]
    return parse_rows_to_flight(rows, source_name=source_name)


def normalize_telemetry_json(doc: Any, source_name: str = "local_flight.json") -> dict[str, Any]:
    """Normalize either a Flight Replay telemetry.json or a row-array JSON payload."""
    if isinstance(doc, list):
        if not all(isinstance(r, dict) for r in doc):
            raise ValueError("JSON array telemetry must contain objects.")
        return parse_rows_to_flight(doc, source_name=source_name)
    if not isinstance(doc, dict):
        raise ValueError("JSON telemetry must be an object or array of row objects.")
    if isinstance(doc.get("rows"), list):
        return parse_rows_to_flight(doc["rows"], source_name=source_name)
    if not isinstance(doc.get("vehicles"), dict) or not doc["vehicles"]:
        raise ValueError("JSON telemetry object must contain a non-empty 'vehicles' dict or 'rows' list.")

    out = _strict_json_loads(json.dumps(doc, allow_nan=False))
    meta = out.setdefault("meta", {})
    safe_source = sanitize_text(Path(source_name).name, max_len=100) or "local_json"
    clean_name = re.sub(r"\.json$", "", safe_source, flags=re.IGNORECASE) or "local_json"
    meta["name"] = re.sub(r"[^a-z0-9]+", "_", sanitize_text(meta.get("name", clean_name), 64).lower()).strip("_") or "local_json"
    meta["title"] = sanitize_text(meta.get("title", f"{clean_name} (Local)"), max_len=120)
    if isinstance(meta.get("site"), dict) and "name" in meta["site"]:
        meta["site"]["name"] = sanitize_text(meta["site"]["name"], max_len=80)
    meta.setdefault("family", "falcon")
    meta["isLocalData"] = True
    meta["sourceFile"] = safe_source
    out.setdefault("events", [])
    for ev in out["events"]:
        if isinstance(ev, dict) and "label" in ev:
            ev["label"] = sanitize_text(ev["label"], max_len=80)
    out.setdefault("schema", "flightreplay-local/1")

    all_custom: set[str] = set()
    total_rows = 0
    for _vid, v in out["vehicles"].items():
        if not isinstance(v, dict):
            continue
        if isinstance(v.get("t"), list):
            total_rows += len(v["t"])
            if total_rows > MAX_ROWS:
                raise ValueError(f"Telemetry JSON exceeds maximum row limit ({MAX_ROWS}).")
        if isinstance(v.get("custom_channels"), dict):
            sanitized_ch: dict[str, Any] = {}
            for k, vals in list(v["custom_channels"].items())[:MAX_CUSTOM_CHANNELS]:
                sk = sanitize_channel_name(k)
                sanitized_ch[sk] = vals
                all_custom.add(sk)
            v["custom_channels"] = sanitized_ch
        has_ecef = all(k in v for k in ("ecef_x_m", "ecef_y_m", "ecef_z_m"))
        if has_ecef and ("lat" not in v or "lon" not in v or "alt_km" not in v):
            xs, ys, zs = v["ecef_x_m"], v["ecef_y_m"], v["ecef_z_m"]
            lats, lons, alts = [], [], []
            for x, y, z in zip(xs, ys, zs):
                if x is None or y is None or z is None:
                    lats.append(None)
                    lons.append(None)
                    alts.append(None)
                else:
                    la, lo, al = ecef_to_geodetic(float(x), float(y), float(z))
                    lats.append(round(la, 7))
                    lons.append(round(lo, 7))
                    alts.append(round(al, 6))
            v.setdefault("lat", lats)
            v.setdefault("lon", lons)
            v.setdefault("alt_km", alts)
        v.setdefault("has_measured_attitude", bool(v.get("attitude_quat") or v.get("attitude_euler_deg")))
        v.setdefault("has_measured_throttle", bool(v.get("throttle")))

    meta["customChannelNames"] = sorted(all_custom)
    meta["hasMeasuredAttitude"] = any(
        isinstance(v, dict) and v.get("has_measured_attitude")
        for v in out["vehicles"].values()
    )
    meta["hasMeasuredThrottle"] = any(
        isinstance(v, dict) and v.get("has_measured_throttle")
        for v in out["vehicles"].values()
    )
    return out


def load_local_telemetry_file(path: str | Path, max_bytes: int = MAX_FILE_BYTES) -> dict[str, Any]:
    """Load and normalize a local .csv or .json telemetry file with size cap."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Telemetry file not found: {p}")
    size = p.stat().st_size
    if size == 0:
        raise ValueError(f"Telemetry file is empty: {p}")
    if size > max_bytes:
        raise ValueError(f"Telemetry file exceeds size limit ({size} > {max_bytes} bytes).")
    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() == ".json":
        try:
            doc = _strict_json_loads(text)
        except ValueError as e:
            raise ValueError(f"Invalid JSON in {p}: {e}") from None
        return normalize_telemetry_json(doc, source_name=p.name)
    return parse_telemetry_csv(text, source_name=p.name)


class LocalTelemetryState:
    """Thread-safe container for the active local flight and SSE subscribers."""

    def __init__(self, initial_flight: dict[str, Any] | None = None, source_name: str = "live_stream"):
        self._lock = threading.Lock()
        self._flight: dict[str, Any] | None = initial_flight
        self._live_rows: list[dict[str, Any]] = []
        self._source_name = source_name
        self._subscribers: list[queue.Queue[tuple[str, str] | None]] = []
        self._closed = False

    def get_flight(self) -> dict[str, Any] | None:
        with self._lock:
            return self._flight

    def row_count(self) -> int:
        with self._lock:
            if self._live_rows:
                return len(self._live_rows)
            if not self._flight:
                return 0
            return sum(len(v.get("t", [])) for v in self._flight.get("vehicles", {}).values() if isinstance(v, dict))

    def set_flight(self, flight: dict[str, Any]) -> None:
        payload = json.dumps(flight, allow_nan=False)
        with self._lock:
            self._flight = flight
            subs = list(self._subscribers)
        for q in subs:
            try:
                q.put_nowait(("telemetry", payload))
            except queue.Full:
                pass

    def push_payload(self, body: Any) -> dict[str, Any]:
        """Accept a single row dict, {'rows': [...]}, [...], or full flight dict."""
        if isinstance(body, dict) and isinstance(body.get("vehicles"), dict):
            flight = normalize_telemetry_json(body, source_name=self._source_name)
            self.set_flight(flight)
            return {"ok": True, "mode": "flight", "rows": self.row_count()}

        if isinstance(body, dict) and isinstance(body.get("rows"), list):
            new_rows = body["rows"]
        elif isinstance(body, list):
            new_rows = body
        elif isinstance(body, dict):
            new_rows = [body]
        else:
            raise ValueError("Push payload must be a JSON object or array of row objects.")

        if not new_rows or not all(isinstance(r, dict) for r in new_rows):
            raise ValueError("Push payload rows must be non-empty JSON objects.")

        for r in new_rows:
            norm_keys = {_norm_col(k): k for k in r.keys()}
            t_key = next((norm_keys[a] for a in TIME_ALIASES if a in norm_keys), None)
            if t_key is None or _to_float(r.get(t_key)) is None:
                raise ValueError("Each pushed telemetry row must include a finite numeric time field (e.g. 't').")

        with self._lock:
            if len(self._live_rows) + len(new_rows) > MAX_ROWS:
                raise ValueError(f"Live telemetry buffer exceeds maximum row limit ({MAX_ROWS}).")
            self._live_rows.extend(new_rows)
            rows_copy = list(self._live_rows)

        if len(rows_copy) >= 2:
            flight = parse_rows_to_flight(rows_copy, source_name=self._source_name)
            self.set_flight(flight)
        else:
            payload = json.dumps({"rows": rows_copy}, allow_nan=False)
            with self._lock:
                subs = list(self._subscribers)
            for q in subs:
                try:
                    q.put_nowait(("row", payload))
                except queue.Full:
                    pass

        return {"ok": True, "mode": "rows", "rows": len(rows_copy)}

    def subscribe(self) -> queue.Queue[tuple[str, str] | None]:
        q: queue.Queue[tuple[str, str] | None] = queue.Queue(maxsize=64)
        with self._lock:
            if not self._closed:
                self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[tuple[str, str] | None]) -> None:
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            subs = list(self._subscribers)
            self._subscribers.clear()
        for q in subs:
            try:
                q.put_nowait(None)
            except queue.Full:
                pass


class _LocalViewHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[http.server.BaseHTTPRequestHandler],
        state: LocalTelemetryState,
        bind_host: str,
        stream_enabled: bool,
        session_token: str,
    ):
        self.telemetry_state = state
        self.bind_host = bind_host
        self.stream_enabled = stream_enabled
        self.session_token = session_token
        super().__init__(server_address, handler_cls)

    def handle_error(self, request, client_address) -> None:
        _, exc, _ = sys.exc_info()
        if isinstance(exc, (BrokenPipeError, ConnectionResetError)):
            return
        super().handle_error(request, client_address)

    def server_close(self) -> None:
        self.telemetry_state.close()
        super().server_close()


def _make_handler(
    viewer_dir: Path,
    data_dir: Path | None,
    state: LocalTelemetryState,
    bind_host: str,
    stream_enabled: bool,
    session_token: str,
) -> type[http.server.BaseHTTPRequestHandler]:
    viewer_root = viewer_dir.resolve()
    data_root = data_dir.resolve() if data_dir is not None else None

    class LocalViewHandler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _send_security_headers(self, *, no_cache: bool = False) -> None:
            self.send_header("Content-Security-Policy", STRICT_CSP)
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            if no_cache:
                self.send_header("Cache-Control", NO_CACHE_CONTROL)
                self.send_header("Pragma", "no-cache")

        def _send_json(self, status: int, obj: Any, *, no_cache: bool = True) -> None:
            raw = json.dumps(obj, allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self._send_security_headers(no_cache=no_cache)
            self.end_headers()
            self.wfile.write(raw)

        def _check_request_guards(self) -> bool:
            """Block DNS rebinding, cross-origin requests, and CSRF via Host/Origin/Sec-Fetch-Site."""
            port = self.server.server_address[1]
            host_hdr = (self.headers.get("Host") or "").strip().lower()
            if bind_host == "127.0.0.1":
                allowed_hosts = {
                    f"127.0.0.1:{port}",
                    f"localhost:{port}",
                    "127.0.0.1",
                    "localhost",
                }
                if host_hdr not in allowed_hosts:
                    self._send_json(403, {"error": "Forbidden: invalid Host header."})
                    return False

            origin_hdr = (self.headers.get("Origin") or "").strip().lower()
            if origin_hdr:
                allowed_origins = {
                    f"http://127.0.0.1:{port}",
                    f"http://localhost:{port}",
                }
                if origin_hdr not in allowed_origins:
                    self._send_json(403, {"error": "Forbidden: cross-origin request blocked."})
                    return False

            sfs_hdr = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
            if sfs_hdr and sfs_hdr not in ("same-origin", "none"):
                self._send_json(403, {"error": "Forbidden: cross-site request blocked."})
                return False

            return True

        def _check_token(self) -> bool:
            """Require per-session 256-bit token in X-FlightReplay-Token header (constant-time)."""
            got = (self.headers.get(TOKEN_HEADER) or "").strip()
            if not got or not hmac.compare_digest(got, session_token):
                self._send_json(401, {"error": "Unauthorized"})
                return False
            return True

        def _resolve_static_file(self, raw_path: str) -> tuple[Path | None, int]:
            """Safely resolve a static path under viewer_root (or data_root), blocking traversal and symlink escapes."""
            clean = raw_path.split("?", 1)[0].split("#", 1)[0]
            if "\x00" in clean or "%00" in clean.lower() or "\\" in clean:
                return None, 403
            decoded = urllib.parse.unquote(clean)
            if "\x00" in decoded or "\\" in decoded:
                return None, 403
            parts = [p for p in decoded.split("/") if p]
            if any(p == ".." for p in parts) or ".." in clean.lower() or "%2e" in clean.lower():
                return None, 403

            if decoded.startswith("/data/") and data_root is not None:
                base_root = data_root
                rel = decoded[len("/data/"):].lstrip("/")
            else:
                base_root = viewer_root
                rel = decoded.lstrip("/")

            candidate = base_root / (rel if rel else "index.html")
            try:
                resolved = candidate.resolve(strict=False)
            except OSError:
                return None, 403

            if not resolved.is_relative_to(base_root):
                return None, 403

            if resolved.is_dir():
                resolved = (resolved / "index.html").resolve(strict=False)
                if not resolved.is_relative_to(base_root):
                    return None, 403

            if not resolved.is_file():
                return None, 404

            return resolved, 200

        def _serve_static(self, head_only: bool = False) -> None:
            resolved, status = self._resolve_static_file(self.path)
            if status != 200 or resolved is None:
                self._send_json(status, {"error": "Forbidden" if status == 403 else "Not Found"})
                return
            try:
                data = resolved.read_bytes()
            except OSError:
                self._send_json(404, {"error": "Not Found"})
                return
            ctype, _ = mimetypes.guess_type(str(resolved))
            if not ctype:
                ctype = "application/octet-stream"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self._send_security_headers(no_cache=False)
            self.end_headers()
            if not head_only:
                self.wfile.write(data)

        def do_HEAD(self) -> None:
            if not self._check_request_guards():
                return
            clean = self.path.split("?", 1)[0]
            if clean.startswith("/api/"):
                if not self._check_token():
                    return
                self._send_json(200, {"ok": True})
                return
            self._serve_static(head_only=True)

        def do_GET(self) -> None:
            if not self._check_request_guards():
                return
            clean = self.path.split("?", 1)[0]

            if clean == "/api/local-flight.json":
                if not self._check_token():
                    return
                flight = state.get_flight()
                if flight is None:
                    self._send_json(404, {"error": "No local flight loaded yet."})
                    return
                self._send_json(200, flight)
                return

            if clean == "/api/local-status.json":
                if not self._check_token():
                    return
                self._send_json(200, {
                    "local_only": True,
                    "bind": bind_host,
                    "port": self.server.server_address[1],
                    "has_flight": state.get_flight() is not None,
                    "stream_enabled": stream_enabled,
                    "row_count": state.row_count(),
                })
                return

            if clean == "/api/local-stream":
                if not self._check_token():
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Connection", "close")
                self._send_security_headers(no_cache=True)
                self.end_headers()
                q = state.subscribe()
                try:
                    flight = state.get_flight()
                    if flight is not None:
                        init_data = json.dumps(flight, allow_nan=False)
                        self.wfile.write(f"event: snapshot\ndata: {init_data}\n\n".encode("utf-8"))
                    else:
                        self.wfile.write(b"event: ready\ndata: {\"status\":\"waiting\"}\n\n")
                    self.wfile.flush()
                    while True:
                        try:
                            item = q.get(timeout=15.0)
                        except queue.Empty:
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                            continue
                        if item is None:
                            break
                        ev_name, ev_data = item
                        self.wfile.write(f"event: {ev_name}\ndata: {ev_data}\n\n".encode("utf-8"))
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    state.unsubscribe(q)
                return

            if clean.startswith("/api/"):
                if not self._check_token():
                    return
                self._send_json(404, {"error": f"Unknown endpoint: {clean}"})
                return

            self._serve_static(head_only=False)

        def do_POST(self) -> None:
            if not self._check_request_guards():
                return
            clean = self.path.split("?", 1)[0]
            if not self._check_token():
                return
            if clean != "/api/local-push":
                self._send_json(404, {"error": f"Unknown endpoint: {clean}"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(400, {"error": "Invalid Content-Length header."})
                return
            if length <= 0:
                self._send_json(400, {"error": "Request body must be non-empty."})
                return
            if length > MAX_PUSH_BYTES:
                self._send_json(413, {"error": f"Payload exceeds {MAX_PUSH_BYTES} byte limit."})
                return
            raw = self.rfile.read(length)
            try:
                body = _strict_json_loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as e:
                self._send_json(400, {"error": f"Invalid JSON body: {e}"})
                return
            try:
                result = state.push_payload(body)
            except ValueError as e:
                self._send_json(400, {"error": str(e)})
                return
            self._send_json(200, result)

        def log_message(self, *args: Any) -> None:
            pass

    return LocalViewHandler


def create_local_view_server(
    viewer_dir: str | Path,
    *,
    telemetry_path: str | Path | None = None,
    data_dir: str | Path | None = None,
    port: int = 8000,
    allow_lan: bool = False,
    stream: bool = False,
    session_token: str | None = None,
) -> _LocalViewHTTPServer:
    """Create a configured, security-hardened local HTTP server (does not call serve_forever)."""
    vdir = Path(viewer_dir)
    if not (vdir / "index.html").is_file():
        raise FileNotFoundError(f"viewer index.html not found in {vdir}")

    initial_flight: dict[str, Any] | None = None
    source_name = "live_stream"
    if telemetry_path is not None:
        tp = Path(telemetry_path)
        source_name = tp.name
        initial_flight = load_local_telemetry_file(tp)

    bind_host = "0.0.0.0" if allow_lan else "127.0.0.1"
    if allow_lan:
        print(
            "warning: --allow-lan enabled; binding to 0.0.0.0 exposes local telemetry on your LAN.",
            file=sys.stderr,
        )

    tok = session_token if session_token is not None else secrets.token_urlsafe(32)
    state = LocalTelemetryState(initial_flight=initial_flight, source_name=source_name)
    ddir = Path(data_dir) if data_dir is not None else None
    handler_cls = _make_handler(vdir, ddir, state, bind_host, stream, tok)
    return _LocalViewHTTPServer((bind_host, port), handler_cls, state, bind_host, stream, tok)


def _start_file_tailer(path: Path, state: LocalTelemetryState, stop_ev: threading.Event) -> threading.Thread:
    """Watch a CSV/JSON file for growth and push refreshed flight snapshots."""
    def _loop() -> None:
        last_mtime = path.stat().st_mtime if path.exists() else 0.0
        last_size = path.stat().st_size if path.exists() else 0
        while not stop_ev.wait(0.5):
            if not path.is_file():
                continue
            st = path.stat()
            if st.st_mtime != last_mtime or st.st_size != last_size:
                last_mtime = st.st_mtime
                last_size = st.st_size
                try:
                    flight = load_local_telemetry_file(path)
                    state.set_flight(flight)
                except (OSError, ValueError):
                    pass

    th = threading.Thread(target=_loop, daemon=True)
    th.start()
    return th


def run_view_command(
    outs: list[str],
    *,
    viewer_dir: Path,
    bundle_fn: Any,
    first_missing_fn: Any,
    port: int = 8000,
    open_browser: bool = True,
    serve_only: bool = False,
    stream: bool = False,
    allow_lan: bool = False,
) -> int:
    """Execute the 'flightreplay view' / 'flight-replay view' subcommand."""
    if not (viewer_dir / "index.html").is_file():
        print(f"viewer not found at {viewer_dir}; pass --viewer-dir or run from a clone", file=sys.stderr)
        return 2

    data_dir: Path | None = viewer_dir / "data" if (viewer_dir / "data").is_dir() else None
    telemetry_path: Path | None = None
    open_local_query = False

    if outs:
        first = Path(outs[0])
        if len(outs) == 1 and first.suffix.lower() in (".csv", ".json"):
            if not first.is_file():
                print(f"error: telemetry file not found: {first}", file=sys.stderr)
                return 2
            telemetry_path = first
            open_local_query = True
        else:
            bad = first_missing_fn(outs)
            if bad is not None:
                print(f"error: run directory not found: {bad}", file=sys.stderr)
                return 2
            tmp_data = Path(tempfile.mkdtemp(prefix="flightreplay_view_"))
            rc = bundle_fn(outs, tmp_data)
            if rc:
                return rc
            data_dir = tmp_data
            first_tp = first / "telemetry.json" if first.is_dir() else first
            if first_tp.is_file():
                telemetry_path = first_tp
    elif serve_only or stream:
        open_local_query = True

    try:
        httpd = create_local_view_server(
            viewer_dir,
            telemetry_path=telemetry_path,
            data_dir=data_dir,
            port=port,
            allow_lan=allow_lan,
            stream=stream,
        )
    except (FileNotFoundError, ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    stop_ev = threading.Event()
    if stream and telemetry_path is not None:
        _start_file_tailer(telemetry_path, httpd.telemetry_state, stop_ev)

    actual_port = httpd.server_address[1]
    display_host = "127.0.0.1" if httpd.bind_host == "127.0.0.1" else httpd.bind_host
    query = ""
    if open_local_query:
        query = "?local=1&stream=1" if stream else "?local=1"
    # Token is passed ONLY in the URL hash fragment (never in query string or server logs).
    url = f"http://{display_host}:{actual_port}/{query}#token={httpd.session_token}"
    base_url = f"http://{display_host}:{actual_port}/{query}"
    print(f"Flight Replay local viewer at {base_url}  (bind: {httpd.bind_host}, hardened CSP, Ctrl+C to stop)")
    print(f"Session token required in {TOKEN_HEADER} header for /api/local-* endpoints.")
    if stream or serve_only:
        print("Local bridge endpoints: GET /api/local-flight.json, POST /api/local-push, GET /api/local-stream")

    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_ev.set()
        httpd.server_close()
    return 0
