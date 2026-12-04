You are the code writer for the static web viewer of the open-source project `flightreplay`, which turns a SpaceX launch webcast into telemetry read from the on-screen overlay. I am the director: I will serve it locally, drive it in headless Chrome, screenshot it and record a 25 s video of it, then send you concrete defects. Write production quality code: this is the project's hero, judged by a 20 to 30 second screen recording on launch day. It must look striking, cinematic and polished, like a mission control product, not a dev demo.

DELIVERABLE: exactly these files, each as a block starting with a line `=== FILE: viewer/<name> ===` followed by one fenced code block: `viewer/index.html`, `viewer/style.css`, `viewer/app.js` (main ES module), `viewer/globe.js` (three.js scene), `viewer/charts.js` (2D canvas charts), `viewer/hud.js` (gauges, clock, event callouts, timeline). After the files, at most 12 lines of notes. ASCII only in code and UI text: no em or en dashes, no fancy quotes (use "-" or ":" in labels).

CONSTRAINTS
- No build step, no network at runtime, no CDN. three.js r187 is vendored: `viewer/vendor/three.module.js` (it imports `./three.core.js`, also present) and `viewer/vendor/addons/OrbitControls.js` (imports from 'three'). Use an importmap in index.html: {"imports": {"three": "./vendor/three.module.js", "three/addons/": "./vendor/addons/"}}.
- Served by a static file server (`python -m http.server` from viewer/); data loaded with fetch from `data/index.json` and `data/<file>`; coastlines from `vendor/coastline50.json` = {"source": str, "lines": [[lon0, lat0, lon1, lat1, ...], ...]} (about 1400 polylines, degrees).
- Use system fonts only (e.g. "Inter", "Segoe UI", system-ui, sans-serif; tabular numbers via font-variant-numeric: tabular-nums; a monospace stack for the clock). Dark theme.
- Must run smoothly at 60 fps in Chrome at 1920x1080 and degrade gracefully at 1280x720 and on a laptop. Handle window resize and devicePixelRatio (cap at 2).
- No console errors. Handle nulls in every data array (gaps), and flights without some vehicles or events.

DATA (schema "flightreplay/1"; a trimmed example follows the spec). Per flight: meta {name, title, family "falcon"|"starship", site {name, lat, lon}, azimuth_deg, assumptions [str]}, events [{key, label, t, value, vehicle, method}] with keys liftoff, max_q (value kPa), meco (value km/h), stage_sep, ses1, boostback_start, boostback_end, apogee, seco, peak_speed (labels already human readable; there can be two apogee and two peak_speed events, one per vehicle), vehicles {name: {t[], speed_kmh[], alt_km[], alt_status[] ("read"|"filled"|"model"|"dropped"|"missing"), speed_status[], accel_g[], proper_g[], g_overlay[] (Falcon only, null for Starship), gamma_deg[], q_kpa[], downrange_km[], lat[], lon[]}} with t in integer mission seconds (1 s grid, arrays aligned, null = no value). Vehicle names: Falcon "stage1", "stage2"; Starship "booster", "ship". Display names: Falcon 9 "Booster" / "Second stage"; Starship "Super Heavy" / "Starship". fills [{vehicle, t_a, t_b, kind, ...}] list the modelled altitude spans. index.json = [{name, title, family, file}].

WHAT TO BUILD
1. Globe scene (globe.js): Earth as a dark navy sphere with subtle fresnel atmosphere glow (custom ShaderMaterial, additive back-side shell), thin luminous coastlines from the coastline file (one merged LineSegments, low opacity cyan-grey), faint lat/lon graticule every 10 deg, a starfield (Points, a few thousand, static seed). Units: Earth radius = 1. Altitude is exaggerated for visibility: radial position r = 1 + EXAG * alt_km / 6371 with EXAG default 6 (show a small "altitude x6" note in the legend; a keyboard toggle "x" cycles 1, 3, 6, 12). Place the launch site with a small pulsing ring.
   Trajectory per vehicle: the full path as a faint line, plus a bright "flown" portion up to the current time (update draw range or rebuild cheaply), coloured per vehicle (first stage warm orange-amber, upper stage electric cyan-blue for Falcon; Super Heavy amber, Starship silver-white/cyan for Starship). Segments with alt_status "model" are drawn dashed or with lower opacity and are explained in the legend as "modelled altitude (not measured)". Also draw the ground track on the surface as a very faint line, and a thin vertical "drop line" from the vehicle to the surface. Vehicle marker: a glowing sprite (radial gradient CanvasTexture, additive) with a short bright fading trail (last ~30 s). Event markers along the path: small diamonds/rings at event positions, with a label that fades in when the playhead is near.
   Camera: default "cinematic" mode: smooth chase camera that frames the active vehicle(s) from behind and above the path, slowly orbiting, with damped motion (critically damped spring or lerp per frame, frame-rate independent). Start with a dramatic shot: close on the launch site at T-0, pulling back as altitude grows so that by staging both vehicles are framed, and for long flights showing the curvature. User drag/scroll switches to free OrbitControls ("C" key or a button returns to cinematic). Which vehicle is "active": the upper stage after staging, unless the user clicks a vehicle chip in the HUD to follow it.
2. HUD (hud.js), SpaceX-webcast-inspired but original:
   - Top-left: flight title, site and date, a small family badge.
   - Bottom centre: big mission clock "T+00:02:19" (monospace, tabular), current event caption under it.
   - Bottom left and right: per vehicle a pair of radial arc gauges (speed km/h, altitude km) with animated arcs and numeric readouts, vehicle name under them; left = first stage, right = upper stage (hidden until it has data). When the value is null show "--". When altitude is modelled show a small "MODEL" tag next to the altitude readout.
   - A vertical G meter (proper acceleration in g, 0 to 6) next to the active vehicle gauges, with the overlay G for Falcon as a tick if available; and a dynamic pressure readout in kPa that highlights near Max Q.
   - Event callouts: when the playhead crosses an event, a slick toast slides in (e.g. "MAX Q  35.1 kPa", "MECO  7,986 km/h", "HOT STAGING", "BOOSTBACK START", "SECO  27,748 km/h") and fades after ~3 s of wall time; also a brief camera emphasis is fine.
   - Timeline bar along the bottom edge: full flight duration, playhead, event ticks with short labels (avoid overlapping: stagger), draggable scrub, click to seek. Controls: play/pause (space), speed buttons 1x 5x 10x 20x 50x (keys 1-5), restart (r), flight selector dropdown, a "?" info panel listing meta.assumptions and data provenance text: "Telemetry read from the SpaceX webcast overlay by flightreplay. Speed is Earth-relative; downrange and ground track are approximate (fixed launch azimuth, spherical Earth). No webcast footage is included."
3. Charts (charts.js): a collapsible right-side panel (open by default at widths >= 1400 px) with 4 stacked sparkline charts: speed, altitude, acceleration (proper g, plus overlay G dots for Falcon), dynamic pressure. Each plots all vehicles in their colours, model altitude dashed, event vertical lines, and a moving playhead with current values. Draw on canvas with DPR scaling; redraw only the playhead layer per frame (cache the static layer).
4. App (app.js): load index, pick flight from URL ?flight=name (default first), seek ?t=seconds, ?speed=, ?autoplay=1 (default on, starting at T-5 s), ?ui=clean (hide controls and info buttons, keep HUD and charts: for screen recording), ?charts=0/1, ?exag=. Playback time is continuous (interpolate linearly between 1 s samples for smooth motion; never interpolate across nulls: hold null). At the end of data, pause and show a tasteful end card with key numbers (Max Q, MECO, SECO or peak speed, peak altitude, duration). Expose `window.__fr = {seek(t), play(), pause(), setSpeed(x), state()}` for automated recording.
5. Polish: smooth easing, subtle glassmorphism panels (backdrop-filter blur with fallback), consistent spacing, crisp 1 px lines, tasteful motion. Loading screen with a spinner while data loads. Error message panel if fetch fails (tell the user to serve the folder over http, e.g. `flightreplay view`).

TRIMMED DATA EXAMPLE (ss15.json, arrays cut to 4 entries):
```json
{
 "schema": "flightreplay/1",
 "meta": {
  "name": "ss15",
  "title": "Starship Flight 15 (Nov 13 2026)",
  "family": "starship",
  "site": {
   "name": "Starbase Pad, Texas",
   "lat": 25.996,
   "lon": -97.155
  },
  "azimuth_deg": 97.0,
  "clock_offset_s": 2594.0,
  "n_strips": 700,
  "assumptions": [
   "Overlay speed is treated as Earth-relative speed magnitude in km/h; overlay altitude in km.",
   "Dynamic pressure uses US Standard Atmosphere 1976 density (zero above 86 km) and no wind.",
   "..."
  ],
  "tool": "flightreplay 0.1.0"
 },
 "events": [
  {
   "key": "liftoff",
   "label": "Liftoff",
   "t": 0,
   "value": null,
   "vehicle": "booster",
   "method": "mission clock zero from timebase fit"
  },
  {
   "key": "max_q",
   "label": "Max Q",
   "t": 68,
   "value": 39.55,
   "vehicle": "booster",
   "method": "peak q_kpa in T+0..150 s where speed and altitude are both read or filled (USSA76, no wind); value kPa"
  },
  {
   "key": "meco",
   "label": "MECO",
   "t": 139,
   "value": 5845.0,
   "vehicle": "booster",
   "method": "first sustained proper_g > 1.2 followed within 5 s by < 0.6 at or after T+90 s (last sample above 1.2); value km/h"
  },
  {
   "key": "peak_speed",
   "label": "Peak speed (booster)",
   "t": 141,
   "value": 5883.0,
   "vehicle": "booster",
   "method": "maximum cleaned speed; value km/h"
  },
  {
   "key": "stage_sep",
   "label": "Hot staging",
   "t": 145,
   "value": 5874.0,
   "vehicle": "ship",
   "method": "ship acceleration recovery after booster MECO"
  },
  {
   "key": "apogee",
   "label": "Apogee (booster)",
   "t": 221,
   "value": 92.3,
   "vehicle": "booster",
   "method": "altitude maximum inside data (alt_status read); value km"
  },
  {
   "key": "seco",
   "label": "SECO",
   "t": 491,
   "value": 26508.0,
   "vehicle": "ship",
   "method": "last sustained proper_g > 0.6 after T+300 s followed by at least 5 s < 0.25 (or at least 3 s to end of data); value km/h"
  },
  {
   "key": "peak_speed",
   "label": "Peak speed (ship)",
   "t": 493,
   "value": 26520.0,
   "vehicle": "ship",
   "method": "maximum cleaned speed; value km/h"
  }
 ],
 "vehicles": {
  "booster": {
   "t": [
    0,
    1,
    2,
    3,
    "..."
   ],
   "speed_kmh": [
    0.0,
    0.0,
    2.0,
    9.0,
    "..."
   ],
   "alt_km": [
    0.1,
    0.1,
    0.1,
    0.1,
    "..."
   ],
   "alt_status": [
    "read",
    "read",
    "read",
    "read",
    "..."
   ],
   "speed_status": [
    "read",
    "read",
    "read",
    "read",
    "..."
   ],
   "accel_g": [
    -0.054,
    0.043,
    0.139,
    0.236,
    "..."
   ],
   "proper_g": [
    0.946,
    1.043,
    1.139,
    1.236,
    "..."
   ],
   "g_overlay": [
    null,
    null,
    null,
    null,
    "..."
   ],
   "gamma_deg": [
    90.0,
    90.0,
    90.0,
    90.0,
    "..."
   ],
   "q_kpa": [
    0.0,
    0.0,
    0.0,
    0.0,
    "..."
   ],
   "downrange_km": [
    0.0,
    0.0,
    0.0,
    0.0,
    "..."
   ],
   "lat": [
    25.996,
    25.996,
    25.996,
    25.996,
    "..."
   ],
   "lon": [
    -97.155,
    -97.155,
    -97.155,
    -97.155,
    "..."
   ]
  },
  "ship": {
   "t": [
    0,
    1,
    2,
    3,
    "..."
   ],
   "speed_kmh": [
    0.0,
    0.0,
    2.0,
    9.0,
    "..."
   ],
   "alt_km": [
    0.1,
    0.1,
    0.1,
    0.1,
    "..."
   ],
   "alt_status": [
    "read",
    "read",
    "read",
    "read",
    "..."
   ],
   "speed_status": [
    "read",
    "read",
    "read",
    "read",
    "..."
   ],
   "accel_g": [
    -0.054,
    0.043,
    0.139,
    0.236,
    "..."
   ],
   "proper_g": [
    0.946,
    1.043,
    1.139,
    1.236,
    "..."
   ],
   "g_overlay": [
    null,
    null,
    null,
    null,
    "..."
   ],
   "gamma_deg": [
    90.0,
    90.0,
    90.0,
    90.0,
    "..."
   ],
   "q_kpa": [
    0.0,
    0.0,
    0.0,
    0.0,
    "..."
   ],
   "downrange_km": [
    0.0,
    0.0,
    0.0,
    0.0,
    "..."
   ],
   "lat": [
    25.996,
    25.996,
    25.996,
    25.996,
    "..."
   ],
   "lon": [
    -97.155,
    -97.155,
    -97.155,
    -97.155,
    "..."
   ]
  }
 },
 "fills": [
  {
   "vehicle": "ship",
   "t_a": 139,
   "t_b": 413,
   "kind": "bridge_quadratic",
   "gamma_a_deg": 33.288,
   "gamma_b_deg": -2.34,
   "gamma_mid_deg": 8.412,
   "speed_interp_s": 0
  }
 ]
}
```
