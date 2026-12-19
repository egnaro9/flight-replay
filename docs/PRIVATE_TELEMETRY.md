# Using Flight Replay With Private Telemetry (Zero Upload / Air-Gapped)

Flight Replay can visualize proprietary, internal, or export-controlled flight telemetry without
uploading telemetry to any remote server. Three deployment tiers are supported depending on your
network boundary.

## Tier 1: Zero-Upload Browser Mode (In-Tab Parsing)

Dragging a `.csv` file onto the static viewer (or using **Export -> Load Local CSV**) parses the
file strictly inside the browser tab using `FileReader`. No telemetry bytes leave the tab.

### Security Reviewer Verification

1. Open Chrome DevTools -> **Network** tab and clear existing requests.
2. Check **Disable cache** and drop a local CSV file onto the viewer.
3. Confirm **0** outbound requests occur during parsing and playback.
4. Inspect the HTTP response headers for `index.html` and confirm:
   ```
   Content-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; font-src 'self' data:;
   ```
   Because `connect-src 'self'` is enforced by the browser itself, third-party endpoints are blocked
   at the browser security boundary. When local data is loaded, the HUD displays a
   `LOCAL DATA ONLY · ZERO NETWORK UPLOAD` pill.

---

## Tier 2: Air-Gapped Self-Hosting (Offline Tarball or Docker)

Because the viewer is static HTML, JavaScript, CSS, and local assets with zero runtime CDN
dependencies, it runs on disconnected laptops or internal air-gapped networks.

### Option A: Offline Tarball With Audit and SHA-256 Checksum

```bash
./scripts/build_offline_bundle.sh viewer /tmp/flight-replay-offline
cd /tmp/flight-replay-offline
sha256sum -c SHA256SUMS.txt
tar -xzf flight-replay-offline-viewer.tar.gz
cd flight-replay-offline-viewer
python3 -m http.server 8080 --bind 127.0.0.1
```

`build_offline_bundle.sh` fails fast if any HTML, JS, or CSS file references an external `http://`
or `https://` runtime script, stylesheet, ES import, `fetch()`, `WebSocket`, or CSS `url()`.

### Option B: Minimal Air-Gapped Docker Container

```bash
docker build -t flight-replay-viewer .
docker run --rm -p 127.0.0.1:8080:8080 flight-replay-viewer
```

The container serves the static viewer via `nginx:alpine` with `connect-src 'self'` and requires
no outbound internet access at runtime.

---

## Tier 3: Local CLI & 127.0.0.1 Live Telemetry Bridge

For Python, MATLAB, or internal GNC/flight-dynamics workflows, run the built-in local bridge:

```bash
# View a local CSV or JSON file on 127.0.0.1 (auto-opens ?local=1)
flight-replay view my_flight.csv

# Serve a custom static viewer directory without opening a browser
flight-replay view my_flight.csv --viewer-dir ./viewer --port 8080 --no-browser

# Live streaming / push server on 127.0.0.1 (no initial file required)
flight-replay view --serve-only --stream --port 8080 --no-browser
```

Both `flight-replay` and `flightreplay` invoke the same CLI entrypoint. By default, the server
binds strictly to `127.0.0.1`. Passing `--allow-lan` explicitly opts into `0.0.0.0` with a
warning on stderr.

### Localhost Bridge Endpoints

All endpoints return `Content-Security-Policy` with `connect-src 'self'`,
`X-Content-Type-Options: nosniff`, and `Referrer-Policy: no-referrer`:

- `GET /api/local-flight.json`: normalized local flight JSON
- `GET /api/local-status.json`: server bind address, port, and row count
- `POST /api/local-push`: push a single row object, `{"rows": [...]}`, or full flight JSON
- `GET /api/local-stream`: Server-Sent Events (SSE) stream emitting `snapshot` and `telemetry` updates

### Python Streaming Example

```python
import json
import urllib.request

url = "http://127.0.0.1:8080/api/local-push"
rows = [
    {"t": 0.0, "alt_km": 0.0, "vel_ms": 0.0, "throttle": 1.0, "aoa_deg": 0.0},
    {"t": 10.0, "alt_km": 0.5, "vel_ms": 110.0, "throttle": 1.0, "aoa_deg": 0.8},
    {"t": 20.0, "alt_km": 2.1, "vel_ms": 245.0, "throttle": 0.78, "aoa_deg": 1.4},
]
req = urllib.request.Request(
    url,
    data=json.dumps({"rows": rows}).encode("utf-8"),
    headers={"Content-Type": "application/json"},
    method="POST",
)
with urllib.request.urlopen(req) as resp:
    print(resp.read().decode("utf-8"))
```

### MATLAB Streaming Example

```matlab
url = 'http://127.0.0.1:8080/api/local-push';
opts = weboptions('MediaType', 'application/json', 'RequestMethod', 'post');
payload = struct('rows', { ...
    struct('t', 0.0, 'x', -745403.0, 'y', -5696957.0, 'z', 2778806.0, 'vx', 0, 'vy', 0, 'vz', 0), ...
    struct('t', 10.0, 'x', -745500.0, 'y', -5697400.0, 'z', 2779200.0, 'vx', 12, 'vy', -45, 'vz', 95) ...
});
resp = webwrite(url, payload, opts);
```

---

## Supported GNC & Flight-Dynamics Schema

The local parser accepts CSV or JSON inputs with flexible column aliases:

| Category | Accepted Columns | Behavior |
|---|---|---|
| Time (required) | `t`, `t_s`, `time`, `time_s`, `met_s` | Mission elapsed time in seconds |
| Geodetic state | `alt_km` / `alt_m`, `speed_kmh` / `vel_ms`, `lat`, `lon` | Unit-aware; synthesizes ground track if `lat`/`lon` omitted |
| WGS-84 ECEF state | `x`, `y`, `z` (m), `vx`, `vy`, `vz` (m/s) | Converts WGS-84 ECEF to geodetic `lat`, `lon`, `alt_km`, `speed_kmh` when geodetic columns are absent; preserves raw `ecef_*` arrays |
| Measured attitude | `qw`, `qx`, `qy`, `qz` or `pitch_deg`, `yaw_deg`, `roll_deg` | Normalized to unit quaternions (`attitude_quat`) or preserved as `attitude_euler_deg`; viewer uses measured attitude when present and falls back to physics derivation when omitted |
| Throttle & events | `throttle` (0..1 or 0..100%), `throttle_pct`, `event` | Normalizes throttle to 0..1 (`throttle`); emits discrete `events` with `basis: "telemetry"` |
| Custom numeric channels | Any extra numeric column (e.g. `aoa_deg`, `chamber_press_bar`, `lox_mass_kg`) | Preserved verbatim under `vehicles.<id>.custom_channels.<col>` for plotting in the charts panel |

---

## Security Architecture & Threat Model

The local CLI bridge (`flightreplay/local_view.py`) and staged viewer patch (`viewer_patches/`)
are designed for teams handling proprietary or export-controlled telemetry on shared workstations
where other browser tabs may be open:

1. **Per-session 256-bit cryptographic authentication:**
   - Each server startup generates a fresh `secrets.token_urlsafe(32)` token.
   - The CLI passes the token to the browser tab only via the URL hash fragment (`#token=...`),
     never in query strings or server logs, and `sim_private_telemetry.js` immediately scrubs it
     from `location.hash` into memory.
   - Every `/api/local-*` endpoint (`/api/local-flight.json`, `/api/local-status.json`,
     `POST /api/local-push`, `GET /api/local-stream`) requires the token in the
     `X-FlightReplay-Token` header checked via `hmac.compare_digest`. Missing or invalid tokens
     return `401 Unauthorized` with zero telemetry bytes.
   - SSE streaming uses `fetch()` + `ReadableStream` with the `X-FlightReplay-Token` header so no
     secret ever appears in a URL.

2. **DNS rebinding and cross-origin / CSRF blocking:**
   - Default binding is strictly `127.0.0.1`.
   - Every request validates `Host` against `{127.0.0.1:<port>, localhost:<port>, 127.0.0.1, localhost}`.
   - Every request with an `Origin` header must exactly match `http://127.0.0.1:<port>` or
     `http://localhost:<port>`.
   - Every request with `Sec-Fetch-Site` must be `same-origin` or `none`.
   - `Access-Control-Allow-Origin` is never emitted on any response.

3. **Zero disk caching and hardened CSP:**
   - All `/api/local-*` responses return `Cache-Control: no-store, no-cache, must-revalidate, max-age=0`
     and `Pragma: no-cache`.
   - Static and API responses enforce:
     `Content-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; font-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none';`
     along with `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`,
     `Referrer-Policy: no-referrer`, and `Cross-Origin-Resource-Policy: same-origin`.

4. **Path traversal, symlink escape, XSS, and DoS hardening:**
   - Static file paths are canonicalized with `Path.resolve()` and verified with
     `is_relative_to(viewer_root)`; `..`, `%2e%2e`, null bytes, and symlinks pointing outside
     `viewer_dir` are rejected with `403`/`404`.
   - Telemetry inputs enforce size and resource caps (50 MiB file cap, 2 MiB `POST /api/local-push`
     cap returning `413`, 200,000 row cap, 64 custom channel cap, non-finite JSON rejection).
   - Flight titles, site names, event labels, and custom channel names are sanitized on ingest, and
     `sim_private_telemetry.js` uses strictly `createElement` / `textContent` (zero `innerHTML`,
     `eval`, `Function`, or `document.write`).

### Self-Audit With the Red-Team Test Suite

Internal security reviewers can verify all controls locally in under 5 seconds:

```bash
pytest tests/test_private_telemetry_security.py -v
```
