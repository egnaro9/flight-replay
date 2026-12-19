"""Automated red-team security test suite for Flight Replay Private Telemetry Mode."""

from __future__ import annotations

import http.client
import json
import os
import re
import threading
from pathlib import Path

import pytest

from flightreplay.local_view import (
    MAX_CUSTOM_CHANNELS,
    MAX_PUSH_BYTES,
    NO_CACHE_CONTROL,
    STRICT_CSP,
    TOKEN_HEADER,
    create_local_view_server,
    load_local_telemetry_file,
    parse_telemetry_csv,
)

ROOT = Path(__file__).resolve().parents[1]
VIEWER_DIR = ROOT / "viewer"
PATCH_JS = ROOT / "viewer_patches" / "sim_private_telemetry.js"
PATCH_HEADERS = ROOT / "viewer_patches" / "_headers"
DOCKERFILE = ROOT / "Dockerfile"


def _start_server(httpd):
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    return th


def _raw_request(
    port: int,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        hdrs = dict(headers or {})
        if body is not None and "Content-Length" not in hdrs:
            hdrs["Content-Length"] = str(len(body))
        conn.putrequest(method, path, skip_host=("Host" in hdrs))
        for k, v in hdrs.items():
            conn.putheader(k, v)
        conn.endheaders()
        if body is not None:
            try:
                conn.send(body)
            except (BrokenPipeError, ConnectionResetError):
                # Server fast-failed (e.g., 413 Payload Too Large) before consuming body
                pass
        resp = conn.getresponse()
        resp_body = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, resp_body
    finally:
        conn.close()


@pytest.fixture()
def hardened_server(tmp_path):
    csv_file = tmp_path / "secret_flight.csv"
    csv_file.write_text(
        "t,alt_km,vel_ms,chamber_press_bar\n0,0.0,0.0,300.0\n10,1.5,200.0,295.0\n",
        encoding="utf-8",
    )
    httpd = create_local_view_server(VIEWER_DIR, telemetry_path=csv_file, port=0, stream=True)
    th = _start_server(httpd)
    try:
        yield httpd
    finally:
        httpd.shutdown()
        httpd.server_close()
        th.join(timeout=3)


# ---------------------------------------------------------------------------
# 1. Attack Vector: DNS Rebinding (Host header spoofing)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "evil_host",
    [
        "attacker.example:8765",
        "127.0.0.1.attacker.example",
        "localhost.evil.com:8000",
        "evil.local",
        "",
    ],
)
def test_redteam_dns_rebinding_blocked(hardened_server, evil_host):
    port = hardened_server.server_address[1]
    headers = {
        "Host": evil_host,
        TOKEN_HEADER: hardened_server.session_token,
    }
    status, resp_hdrs, body = _raw_request(port, "GET", "/api/local-flight.json", headers=headers)
    assert status == 403
    assert b"chamber_press_bar" not in body
    assert "access-control-allow-origin" not in resp_hdrs

    # Even static index.html must reject DNS rebinding Host headers
    status_s, _, body_s = _raw_request(port, "GET", "/index.html", headers={"Host": evil_host})
    assert status_s == 403
    assert b"<html" not in body_s.lower()


# ---------------------------------------------------------------------------
# 2. Attack Vector: Tokenless & Wrong-Token API Access
# ---------------------------------------------------------------------------

def test_redteam_token_auth_required_on_all_api_endpoints(hardened_server):
    port = hardened_server.server_address[1]
    assert len(hardened_server.session_token) >= 32  # 256-bit urlsafe token

    endpoints = [
        ("GET", "/api/local-flight.json", None),
        ("GET", "/api/local-status.json", None),
        ("GET", "/api/local-stream", None),
        ("POST", "/api/local-push", b'{"t":20,"alt_km":3.0,"vel_ms":300.0}'),
    ]
    for method, path, payload in endpoints:
        # Missing token -> 401 with zero telemetry leakage
        status, resp_hdrs, body = _raw_request(port, method, path, body=payload)
        assert status == 401, f"{method} {path} should reject missing token"
        assert b"chamber_press_bar" not in body
        assert b"secret_flight" not in body
        assert "access-control-allow-origin" not in resp_hdrs

        # Wrong token -> 401 with zero telemetry leakage
        wrong_hdrs = {TOKEN_HEADER: "wrong-token-" + ("a" * 32)}
        status2, _, body2 = _raw_request(port, method, path, headers=wrong_hdrs, body=payload)
        assert status2 == 401, f"{method} {path} should reject wrong token"
        assert b"chamber_press_bar" not in body2

        # Token in query string is NOT accepted (must be in header)
        status3, _, body3 = _raw_request(
            port,
            method,
            f"{path}?token={hardened_server.session_token}",
            body=payload,
        )
        assert status3 == 401
        assert b"chamber_press_bar" not in body3


# ---------------------------------------------------------------------------
# 3. Attack Vector: Cross-Origin & CSRF (Origin / Sec-Fetch-Site / CORS)
# ---------------------------------------------------------------------------

def test_redteam_cross_origin_and_csrf_blocked(hardened_server):
    port = hardened_server.server_address[1]
    tok = hardened_server.session_token

    # Cross-origin Origin header -> 403
    for bad_origin in ("https://evil.example", "http://127.0.0.1:9999", "null"):
        status, resp_hdrs, body = _raw_request(
            port,
            "GET",
            "/api/local-flight.json",
            headers={"Origin": bad_origin, TOKEN_HEADER: tok},
        )
        assert status == 403
        assert b"chamber_press_bar" not in body
        assert "access-control-allow-origin" not in resp_hdrs

    # Cross-site Sec-Fetch-Site header -> 403
    for bad_sfs in ("cross-site", "same-site"):
        status, resp_hdrs, body = _raw_request(
            port,
            "POST",
            "/api/local-push",
            headers={"Sec-Fetch-Site": bad_sfs, TOKEN_HEADER: tok, "Content-Type": "application/json"},
            body=b'{"t":20,"alt_km":3.0,"vel_ms":300.0}',
        )
        assert status == 403
        assert "access-control-allow-origin" not in resp_hdrs

    # Same-origin valid request succeeds and NEVER emits Access-Control-Allow-Origin
    status_ok, hdrs_ok, _ = _raw_request(
        port,
        "GET",
        "/api/local-flight.json",
        headers={
            "Origin": f"http://127.0.0.1:{port}",
            "Sec-Fetch-Site": "same-origin",
            TOKEN_HEADER: tok,
        },
    )
    assert status_ok == 200
    assert "access-control-allow-origin" not in hdrs_ok


# ---------------------------------------------------------------------------
# 4. Attack Vector: Path Traversal & Symlink Escape
# ---------------------------------------------------------------------------

def test_redteam_path_traversal_and_symlink_escape_blocked(tmp_path):
    vdir = tmp_path / "viewer_sandbox"
    vdir.mkdir()
    (vdir / "index.html").write_text("<html><body>ok</body></html>", encoding="utf-8")

    # Create a symlink inside viewer_dir pointing to /etc/hostname (outside viewer_dir)
    target = Path("/etc/hostname")
    if not target.is_file():
        target = tmp_path / "outside_secret.txt"
        target.write_text("TOP_SECRET_OUTSIDE_FILE\n", encoding="utf-8")
    escape_link = vdir / "escape.txt"
    os.symlink(target, escape_link)

    httpd = create_local_view_server(vdir, telemetry_path=None, port=0)
    port = httpd.server_address[1]
    th = _start_server(httpd)
    try:
        traversal_paths = [
            "/../../etc/passwd",
            "/%2e%2e/%2e%2e/etc/passwd",
            "/..%2f..%2fetc/passwd",
            "/index.html%00.png",
            "/escape.txt",
        ]
        for p in traversal_paths:
            status, _, body = _raw_request(port, "GET", p)
            assert status in (403, 404), f"Expected 403/404 for {p}, got {status}"
            assert b"root:x:0:0" not in body
            assert b"TOP_SECRET_OUTSIDE_FILE" not in body
            if target == Path("/etc/hostname"):
                hostname_bytes = target.read_bytes().strip()
                if hostname_bytes:
                    assert hostname_bytes not in body
    finally:
        httpd.shutdown()
        httpd.server_close()
        th.join(timeout=3)


# ---------------------------------------------------------------------------
# 5. Security Headers: No Disk Caching + Hardened CSP Across All Artifacts
# ---------------------------------------------------------------------------

def test_redteam_cache_control_and_hardened_csp_headers(hardened_server):
    port = hardened_server.server_address[1]
    tok = hardened_server.session_token

    # API response: strict no-store cache control + hardened CSP + frame/CORP headers
    status, hdrs, _ = _raw_request(
        port,
        "GET",
        "/api/local-flight.json",
        headers={TOKEN_HEADER: tok},
    )
    assert status == 200
    assert hdrs.get("cache-control") == NO_CACHE_CONTROL
    assert hdrs.get("pragma") == "no-cache"
    assert hdrs.get("content-security-policy") == STRICT_CSP
    assert "frame-ancestors 'none'" in hdrs.get("content-security-policy", "")
    assert "object-src 'none'" in hdrs.get("content-security-policy", "")
    assert "connect-src 'self'" in hdrs.get("content-security-policy", "")
    assert hdrs.get("x-frame-options") == "DENY"
    assert hdrs.get("x-content-type-options") == "nosniff"
    assert hdrs.get("referrer-policy") == "no-referrer"
    assert hdrs.get("cross-origin-resource-policy") == "same-origin"
    assert "access-control-allow-origin" not in hdrs

    # Static response: hardened CSP + security headers
    status_s, hdrs_s, _ = _raw_request(port, "GET", "/index.html")
    assert status_s == 200
    assert hdrs_s.get("content-security-policy") == STRICT_CSP
    assert hdrs_s.get("x-frame-options") == "DENY"
    assert hdrs_s.get("cross-origin-resource-policy") == "same-origin"

    # Verify _headers and Dockerfile carry the same hardened directives
    for path in (PATCH_HEADERS, DOCKERFILE):
        text = path.read_text(encoding="utf-8")
        assert "connect-src 'self'" in text
        assert "object-src 'none'" in text
        assert "frame-ancestors 'none'" in text
        assert "base-uri 'none'" in text
        assert "form-action 'none'" in text
        assert "X-Frame-Options" in text
        assert "Cross-Origin-Resource-Policy" in text


# ---------------------------------------------------------------------------
# 6. Attack Vector: DoS / Oversized Payloads & Non-Finite JSON
# ---------------------------------------------------------------------------

def test_redteam_oversized_push_returns_413_and_rejects_nan(hardened_server, tmp_path):
    port = hardened_server.server_address[1]
    tok = hardened_server.session_token

    # > 2 MiB POST /api/local-push -> 413 Payload Too Large
    oversized = b" " * (MAX_PUSH_BYTES + 1024)
    status, _, _ = _raw_request(
        port,
        "POST",
        "/api/local-push",
        headers={TOKEN_HEADER: tok, "Content-Type": "application/json"},
        body=oversized,
    )
    assert status == 413

    # Non-finite JSON constants (NaN / Infinity) rejected with 400
    status_nan, _, _ = _raw_request(
        port,
        "POST",
        "/api/local-push",
        headers={TOKEN_HEADER: tok, "Content-Type": "application/json"},
        body=b'{"t": 1.0, "alt_km": NaN, "vel_ms": 100.0}',
    )
    assert status_nan == 400

    # File size cap enforced
    small_file = tmp_path / "tiny.csv"
    small_file.write_text("t,alt_km,vel_ms\n0,0,0\n1,1,1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="exceeds size limit"):
        load_local_telemetry_file(small_file, max_bytes=10)

    # Custom channel cap (MAX_CUSTOM_CHANNELS = 64) enforced
    extra_cols = [f"ch_{i}" for i in range(MAX_CUSTOM_CHANNELS + 20)]
    header = ",".join(["t", "alt_km", "vel_ms"] + extra_cols)
    row0 = ",".join(["0", "0", "0"] + ["1.0"] * len(extra_cols))
    row1 = ",".join(["1", "1", "10"] + ["2.0"] * len(extra_cols))
    doc = parse_telemetry_csv(f"{header}\n{row0}\n{row1}\n")
    assert len(doc["vehicles"]["stage1"]["custom_channels"]) == MAX_CUSTOM_CHANNELS


# ---------------------------------------------------------------------------
# 7. Attack Vector: XSS Payloads in CSV Headers, Titles, Events & JS Sink Audit
# ---------------------------------------------------------------------------

def test_redteam_xss_sanitization_and_zero_unsafe_js_sinks():
    evil_csv = "\n".join([
        't,alt_km,vel_ms,event,"<img src=x onerror=alert(1)>"',
        '0,0.0,0.0,"<script>alert(1)</script>Liftoff",10.5',
        '10,1.2,150.0,"<svg onload=alert(2)>MECO",20.5',
    ])
    doc = parse_telemetry_csv(evil_csv, source_name="<script>alert(1)</script>mission.csv")

    serialized = json.dumps(doc)
    assert "<script" not in serialized.lower()
    assert "<img" not in serialized.lower()
    assert "<svg" not in serialized.lower()
    assert "onerror=" not in serialized.lower()
    assert "onload=" not in serialized.lower()

    # Verify event labels and title were cleaned cleanly without breaking telemetry
    assert "Liftoff" in {e["label"] for e in doc["events"]}
    assert "<" not in doc["meta"]["title"] and ">" not in doc["meta"]["title"]

    # Static audit of sim_private_telemetry.js: zero dangerous DOM/code execution sinks
    js_src = PATCH_JS.read_text(encoding="utf-8")
    # Strip comments before checking sinks
    js_code = re.sub(r"//.*", "", js_src)
    js_code = re.sub(r"/\*.*?\*/", "", js_code, flags=re.S)
    for forbidden in ("innerHTML", "outerHTML", "document.write", "eval(", "new Function"):
        assert forbidden not in js_code, f"Forbidden JS sink found in sim_private_telemetry.js: {forbidden}"
    # Verify token is never passed in a query string
    assert "?token=" not in js_code and "&token=" not in js_code
