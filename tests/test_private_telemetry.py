"""Unit and integration tests for Private Telemetry Mode (local CLI bridge, GNC schema, CSP)."""

from __future__ import annotations

import json
import math
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from flightreplay import cli
from flightreplay.local_view import (
    TOKEN_HEADER,
    STRICT_CSP,
    WGS84_A,
    WGS84_B,
    create_local_view_server,
    ecef_to_geodetic,
    geodetic_to_ecef,
    load_local_telemetry_file,
    parse_telemetry_csv,
)

ROOT = Path(__file__).resolve().parents[1]
VIEWER_DIR = ROOT / "viewer"


# ---------------------------------------------------------------------------
# 1. WGS-84 ECEF -> Geodetic accuracy tests
# ---------------------------------------------------------------------------

def test_ecef_to_geodetic_equator_and_poles():
    lat_eq, lon_eq, alt_eq = ecef_to_geodetic(WGS84_A, 0.0, 0.0)
    assert abs(lat_eq - 0.0) < 1e-9
    assert abs(lon_eq - 0.0) < 1e-9
    assert abs(alt_eq - 0.0) < 1e-9

    lat_np, lon_np, alt_np = ecef_to_geodetic(0.0, 0.0, WGS84_B + 50_000.0)
    assert abs(lat_np - 90.0) < 1e-9
    assert abs(lon_np - 0.0) < 1e-9
    assert abs(alt_np - 50.0) < 1e-6

    lat_sp, lon_sp, alt_sp = ecef_to_geodetic(0.0, 0.0, -(WGS84_B + 12_345.0))
    assert abs(lat_sp - (-90.0)) < 1e-9
    assert abs(alt_sp - 12.345) < 1e-6


@pytest.mark.parametrize(
    ("lat_deg", "lon_deg", "alt_km"),
    [
        (25.9972, -97.1566, 0.0),      # Starbase TX sea level
        (25.9972, -97.1566, 85.432),   # Starbase TX upper atmosphere
        (28.5620, -80.5772, 210.5),    # Cape Canaveral LEO insertion
        (34.6321, -120.6106, 42.1),    # Vandenberg
        (-33.8688, 151.2093, 15.0),    # Southern hemisphere
    ],
)
def test_ecef_geodetic_roundtrip_accuracy(lat_deg, lon_deg, alt_km):
    x, y, z = geodetic_to_ecef(lat_deg, lon_deg, alt_km)
    got_lat, got_lon, got_alt_km = ecef_to_geodetic(x, y, z)
    assert abs(got_lat - lat_deg) < 1e-7
    assert abs(got_lon - lon_deg) < 1e-7
    assert abs(got_alt_km - alt_km) < 1e-6


# ---------------------------------------------------------------------------
# 2. GNC CSV schema: ECEF, attitude quat/Euler, throttle, events, custom_channels
# ---------------------------------------------------------------------------

def test_csv_ecef_attitude_throttle_events_and_custom_channels():
    x0, y0, z0 = geodetic_to_ecef(25.9972, -97.1566, 0.0)
    x1, y1, z1 = geodetic_to_ecef(26.0100, -97.1200, 12.5)
    x2, y2, z2 = geodetic_to_ecef(26.0500, -97.0200, 48.0)

    csv_text = "\n".join([
        "t,x,y,z,vx,vy,vz,qw,qx,qy,qz,pitch_deg,yaw_deg,roll_deg,throttle,event,aoa_deg,chamber_press_bar,lox_mass_kg,notes",
        f"0,{x0:.3f},{y0:.3f},{z0:.3f},0,0,0,2,0,0,0,90.0,90.0,0.0,100,Ignition,0.0,285.5,1200000,pad",
        f"60,{x1:.3f},{y1:.3f},{z1:.3f},300,400,0,0.7071,0.7071,0,0,48.5,90.2,1.1,75,,2.4,240.0,780000,ascent",
        f"150,{x2:.3f},{y2:.3f},{z2:.3f},1200,1600,0,0.5,0.5,0.5,0.5,18.0,91.0,-0.4,0,MECO,0.3,0.0,110000,cutoff",
    ])
    doc = parse_telemetry_csv(csv_text, source_name="starbase_gnc.csv")
    assert doc["schema"] == "flightreplay-local/1"
    assert doc["meta"]["isLocalData"] is True
    assert doc["meta"]["hasEcef"] is True
    assert doc["meta"]["hasMeasuredAttitude"] is True
    assert doc["meta"]["hasMeasuredThrottle"] is True
    assert set(doc["meta"]["customChannelNames"]) == {"aoa_deg", "chamber_press_bar", "lox_mass_kg"}

    v = doc["vehicles"]["stage1"]
    # WGS-84 ECEF -> geodetic conversion verified
    assert abs(v["lat"][0] - 25.9972) < 1e-4
    assert abs(v["lon"][0] - (-97.1566)) < 1e-4
    assert abs(v["alt_km"][1] - 12.5) < 1e-3
    assert abs(v["alt_km"][2] - 48.0) < 1e-3
    # ECEF velocity -> speed_kmh: hypot(300, 400, 0) = 500 m/s = 1800 km/h
    assert abs(v["speed_kmh"][1] - 1800.0) < 1e-3
    assert abs(v["speed_kmh"][2] - 7200.0) < 1e-3
    # Raw ECEF preserved
    assert len(v["ecef_x_m"]) == 3 and abs(v["ecef_x_m"][0] - x0) < 1e-2
    assert v["ecef_vx_ms"] == [0.0, 300.0, 1200.0]
    # Quaternions normalized to unit length
    assert v["attitude_quat"][0] == [1.0, 0.0, 0.0, 0.0]
    q1 = v["attitude_quat"][1]
    assert abs(math.sqrt(sum(c * c for c in q1)) - 1.0) < 1e-6
    # Euler preserved
    assert v["attitude_euler_deg"]["pitch"] == [90.0, 48.5, 18.0]
    assert v["attitude_euler_deg"]["yaw"] == [90.0, 90.2, 91.0]
    assert v["attitude_euler_deg"]["roll"] == [0.0, 1.1, -0.4]
    # Throttle 0..100% normalized to 0..1
    assert v["throttle"] == [1.0, 0.75, 0.0]
    # Custom numeric channels preserved, non-numeric 'notes' excluded
    assert v["custom_channels"]["aoa_deg"] == [0.0, 2.4, 0.3]
    assert v["custom_channels"]["chamber_press_bar"] == [285.5, 240.0, 0.0]
    assert v["custom_channels"]["lox_mass_kg"] == [1200000.0, 780000.0, 110000.0]
    assert "notes" not in v["custom_channels"]
    # Explicit discrete events preserved
    ev_labels = {e["label"] for e in doc["events"]}
    assert "Ignition" in ev_labels
    assert "MECO" in ev_labels


def test_throttle_fractional_zero_to_one_preserved():
    csv_text = "t,alt_km,vel_ms,throttle\n0,0,0,0.0\n10,0.5,120,0.85\n20,2.0,260,1.0\n"
    doc = parse_telemetry_csv(csv_text)
    assert doc["vehicles"]["stage1"]["throttle"] == [0.0, 0.85, 1.0]


# ---------------------------------------------------------------------------
# 3. Local HTTP server integration tests (127.0.0.1, CSP, CSV/JSON, SSE push)
# ---------------------------------------------------------------------------

def _start_server(httpd):
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    return th


def test_local_server_csv_and_csp_and_127_binding(tmp_path):
    csv_file = tmp_path / "sample.csv"
    csv_file.write_text(
        "t,alt_km,vel_ms,aoa_deg\n0,0.0,0.0,0.0\n10,1.2,180.0,1.5\n25,6.4,420.0,0.8\n",
        encoding="utf-8",
    )
    httpd = create_local_view_server(VIEWER_DIR, telemetry_path=csv_file, port=0)
    assert httpd.bind_host == "127.0.0.1"
    assert httpd.server_address[0] == "127.0.0.1"
    port = httpd.server_address[1]
    th = _start_server(httpd)
    try:
        # Static asset serves with strict CSP
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/index.html", timeout=5) as resp:
            assert resp.status == 200
            csp = resp.headers.get("Content-Security-Policy", "")
            assert "connect-src 'self'" in csp
            assert csp == STRICT_CSP
            assert resp.headers.get("X-Content-Type-Options") == "nosniff"

        tok_hdr = {TOKEN_HEADER: httpd.session_token}
        # /api/local-flight.json serves normalized CSV flight with CSP
        req_f = urllib.request.Request(f"http://127.0.0.1:{port}/api/local-flight.json", headers=tok_hdr)
        with urllib.request.urlopen(req_f, timeout=5) as resp:
            assert resp.status == 200
            assert "connect-src 'self'" in resp.headers.get("Content-Security-Policy", "")
            data = json.loads(resp.read().decode("utf-8"))
            assert data["meta"]["isLocalData"] is True
            assert data["vehicles"]["stage1"]["alt_km"] == [0.0, 1.2, 6.4]
            assert data["vehicles"]["stage1"]["custom_channels"]["aoa_deg"] == [0.0, 1.5, 0.8]

        # /api/local-status.json reports local-only metadata
        req_s = urllib.request.Request(f"http://127.0.0.1:{port}/api/local-status.json", headers=tok_hdr)
        with urllib.request.urlopen(req_s, timeout=5) as resp:
            st = json.loads(resp.read().decode("utf-8"))
            assert st["local_only"] is True
            assert st["bind"] == "127.0.0.1"
            assert st["has_flight"] is True
            assert st["row_count"] == 3
    finally:
        httpd.shutdown()
        httpd.server_close()
        th.join(timeout=3)


def test_local_server_json_file_loading(tmp_path):
    json_file = tmp_path / "flight.json"
    json_file.write_text(
        json.dumps([
            {"t": 0, "alt_m": 0, "vel_ms": 0, "chamber_press_bar": 250.0},
            {"t": 5, "alt_m": 450, "vel_ms": 130, "chamber_press_bar": 255.0},
            {"t": 10, "alt_m": 1500, "vel_ms": 270, "chamber_press_bar": 248.0},
        ]),
        encoding="utf-8",
    )
    httpd = create_local_view_server(VIEWER_DIR, telemetry_path=json_file, port=0)
    port = httpd.server_address[1]
    th = _start_server(httpd)
    try:
        req_j = urllib.request.Request(f"http://127.0.0.1:{port}/api/local-flight.json", headers={TOKEN_HEADER: httpd.session_token})
        with urllib.request.urlopen(req_j, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            assert data["vehicles"]["stage1"]["alt_km"] == [0.0, 0.45, 1.5]
            assert data["vehicles"]["stage1"]["custom_channels"]["chamber_press_bar"] == [250.0, 255.0, 248.0]
    finally:
        httpd.shutdown()
        httpd.server_close()
        th.join(timeout=3)


def test_local_server_live_push_and_sse_stream():
    httpd = create_local_view_server(VIEWER_DIR, telemetry_path=None, port=0, stream=True)
    port = httpd.server_address[1]
    th = _start_server(httpd)
    received: list[str] = []
    stream_ready = threading.Event()

    tok_hdr = {TOKEN_HEADER: httpd.session_token}

    def _consume_sse():
        req_sse = urllib.request.Request(f"http://127.0.0.1:{port}/api/local-stream", headers=tok_hdr)
        with urllib.request.urlopen(req_sse, timeout=5) as resp:
            assert "connect-src 'self'" in resp.headers.get("Content-Security-Policy", "")
            while True:
                line = resp.readline()
                if not line:
                    break
                text = line.decode("utf-8").strip()
                if text:
                    received.append(text)
                    if text.startswith("event: ready"):
                        stream_ready.set()
                    if text.startswith("data:") and '"stage1"' in text:
                        break

    sse_th = threading.Thread(target=_consume_sse, daemon=True)
    try:
        # Initially 404 before any push
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(
                urllib.request.Request(f"http://127.0.0.1:{port}/api/local-flight.json", headers=tok_hdr),
                timeout=5,
            )
        assert exc_info.value.code == 404

        sse_th.start()
        assert stream_ready.wait(timeout=3.0), "SSE stream did not emit initial ready event"

        # Push rows via POST /api/local-push
        payload = json.dumps({
            "rows": [
                {"t": 0.0, "alt_km": 0.0, "vel_ms": 0.0, "throttle": 1.0, "aoa_deg": 0.0},
                {"t": 10.0, "alt_km": 1.1, "vel_ms": 175.0, "throttle": 0.8, "aoa_deg": 1.2},
            ]
        }).encode("utf-8")
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/local-push",
            data=payload,
            headers={"Content-Type": "application/json", TOKEN_HEADER: httpd.session_token},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            assert "connect-src 'self'" in resp.headers.get("Content-Security-Policy", "")
            res = json.loads(resp.read().decode("utf-8"))
            assert res["ok"] is True
            assert res["rows"] == 2

        sse_th.join(timeout=3.0)
        assert any(line.startswith("event: telemetry") for line in received)
        data_lines = [line[len("data:"):].strip() for line in received if line.startswith("data:") and '"stage1"' in line]
        assert len(data_lines) >= 1
        pushed_doc = json.loads(data_lines[-1])
        assert pushed_doc["vehicles"]["stage1"]["alt_km"] == [0.0, 1.1]
        assert pushed_doc["vehicles"]["stage1"]["throttle"] == [1.0, 0.8]

        # /api/local-flight.json now returns the pushed flight
        req_after = urllib.request.Request(f"http://127.0.0.1:{port}/api/local-flight.json", headers=tok_hdr)
        with urllib.request.urlopen(req_after, timeout=5) as resp:
            got = json.loads(resp.read().decode("utf-8"))
            assert got["vehicles"]["stage1"]["custom_channels"]["aoa_deg"] == [0.0, 1.2]
    finally:
        httpd.shutdown()
        httpd.server_close()
        th.join(timeout=3)
        sse_th.join(timeout=2)


def test_allow_lan_warning_and_0_0_0_0_bind(capsys):
    httpd = create_local_view_server(VIEWER_DIR, telemetry_path=None, port=0, allow_lan=True)
    try:
        assert httpd.bind_host == "0.0.0.0"
        err = capsys.readouterr().err
        assert "--allow-lan" in err and "0.0.0.0" in err
    finally:
        httpd.server_close()


# ---------------------------------------------------------------------------
# 4. Graceful error handling for malformed CSVs, missing files, invalid push
# ---------------------------------------------------------------------------

def test_malformed_csv_and_missing_file_errors(tmp_path, capsys):
    # Missing CSV returns exit code 2
    rc = cli.main(["view", str(tmp_path / "does_not_exist.csv"), "--no-browser"])
    assert rc == 2
    assert "not found" in capsys.readouterr().err.lower()

    # Empty CSV returns exit code 2
    empty_csv = tmp_path / "empty.csv"
    empty_csv.write_text("", encoding="utf-8")
    rc = cli.main(["view", str(empty_csv), "--no-browser"])
    assert rc == 2
    assert "empty" in capsys.readouterr().err.lower()

    # CSV missing time column raises ValueError / returns exit code 2
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("foo,bar\n1,2\n3,4\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Missing time column"):
        load_local_telemetry_file(bad_csv)
    rc = cli.main(["view", str(bad_csv), "--no-browser"])
    assert rc == 2

    # Invalid JSON push returns HTTP 400
    httpd = create_local_view_server(VIEWER_DIR, telemetry_path=None, port=0)
    port = httpd.server_address[1]
    th = _start_server(httpd)
    try:
        bad_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/local-push",
            data=b"{not valid json",
            headers={"Content-Type": "application/json", TOKEN_HEADER: httpd.session_token},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(bad_req, timeout=5)
        assert exc_info.value.code == 400
    finally:
        httpd.shutdown()
        httpd.server_close()
        th.join(timeout=3)
