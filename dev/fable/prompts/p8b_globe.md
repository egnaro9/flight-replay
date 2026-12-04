CONTEXT: below is the original specification you were given, then the files you already wrote (index.html, style.css, app.js: FINAL, do not change them), and your unfinished globe.js (your output ran out of tokens). Write the remaining module(s) so they match EXACTLY the classes, methods, exports, DOM ids and CSS classes that app.js, index.html and style.css use. Be economical with deliberation: the design is settled, write the code directly. Return each file as a block starting with a line `=== FILE: viewer/<name> ===` followed by one fenced code block, then at most 5 lines of notes. ASCII only.

=== ORIGINAL SPECIFICATION ===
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

=== FILES ALREADY WRITTEN ===

=== FILE: viewer/index.html ===
```
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>flightreplay - launch telemetry replay</title>
<link rel="icon" href="data:,">
<link rel="stylesheet" href="style.css">
<script type="importmap">
{"imports": {"three": "./vendor/three.module.js", "three/addons/": "./vendor/addons/"}}
</script>
</head>
<body>
<div id="app">
  <div id="stage"></div>
  <div id="shade"></div>
  <div id="labels"></div>

  <header id="titleblock">
    <div class="tb-row"><span id="badge" class="badge"></span><span class="brand">FLIGHTREPLAY</span></div>
    <h1 id="title"></h1>
    <div id="subtitle"></div>
    <div id="legend"></div>
  </header>

  <nav id="topbar" class="ctl">
    <select id="flight-select" class="btn" aria-label="Flight"></select>
    <button id="btn-cine" class="btn" type="button" title="Cinematic camera (C)">CINEMATIC</button>
    <button id="btn-charts" class="btn" type="button" title="Toggle charts panel">CHARTS</button>
    <button id="btn-info" class="btn round" type="button" title="About this replay">?</button>
  </nav>

  <aside id="charts" class="glass">
    <div class="ch-top"><span>TELEMETRY</span><span class="ch-sub">webcast overlay</span></div>
    <div id="charts-body"></div>
    <div class="ch-axis"><span id="ch-t0"></span><span id="ch-t1"></span></div>
  </aside>

  <div id="toasts"></div>

  <section id="deck">
    <div id="veh-first" class="veh-slot"></div>
    <div id="center">
      <div id="clock">T-00:00:05</div>
      <div id="caption"><span id="cap-now"></span><span id="cap-next"></span></div>
      <div id="qrow">
        <span class="q-label">DYNAMIC PRESSURE</span>
        <span class="q-bar"><i id="q-fill"></i></span>
        <span class="q-val"><b id="q-num">--</b> kPa</span>
        <span id="q-tag">MAX Q</span>
      </div>
    </div>
    <div id="veh-upper" class="veh-slot"></div>
  </section>

  <footer id="timeline">
    <div id="transport" class="ctl">
      <button id="btn-play" class="btn icon" type="button" title="Play / pause (Space)" aria-label="Play or pause">
        <svg class="i-play" viewBox="0 0 16 16" aria-hidden="true"><path d="M4 2.5v11l9-5.5z"/></svg>
        <svg class="i-pause" viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 2.5h3v11h-3zM9.5 2.5h3v11h-3z"/></svg>
      </button>
      <button id="btn-restart" class="btn icon" type="button" title="Restart (R)" aria-label="Restart">
        <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 2.5h2v11H3zM13.5 2.5v11L6 8z"/></svg>
      </button>
      <div id="speeds" class="seg"></div>
    </div>
    <div id="tl">
      <div id="tl-flags"></div>
      <div id="tl-track"><div id="tl-fill"></div><div id="tl-head"></div></div>
      <div id="tl-ends"><span id="tl-start"></span><span id="tl-end"></span></div>
    </div>
  </footer>

  <div id="endcard" class="glass"></div>

  <div id="info">
    <div class="info-card glass">
      <button id="info-close" class="btn round" type="button" aria-label="Close">x</button>
      <div id="info-body"></div>
    </div>
  </div>

  <div id="loading">
    <div class="spinner"></div>
    <div class="loading-text">LOADING TELEMETRY</div>
  </div>

  <div id="error" hidden>
    <div class="error-card glass">
      <h2>Could not load the replay</h2>
      <p id="error-msg"></p>
      <p>This viewer has to be served over http. Run <code>flightreplay view</code>
      (or <code>python -m http.server</code> inside the viewer folder) and open the printed address.</p>
    </div>
  </div>
</div>
<script>
if (location.protocol === 'file:') {
  document.getElementById('loading').style.display = 'none';
  document.getElementById('error-msg').textContent = 'The page was opened directly from disk (file://).';
  document.getElementById('error').hidden = false;
}
</script>
<script type="module" src="app.js"></script>
</body>
</html>

```

=== FILE: viewer/style.css ===
```
:root {
  --bg: #04060b;
  --ink: #e6eefb;
  --dim: #8696b0;
  --faint: #5a6880;
  --line: rgba(150, 185, 255, 0.16);
  --panel: rgba(9, 15, 27, 0.56);
  --accent: #54c7ff;
  --warm: #ffa63d;
  --sans: "Inter", "Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif;
  --mono: "JetBrains Mono", "SF Mono", "Cascadia Mono", Consolas, Menlo, "DejaVu Sans Mono", monospace;
  --g: clamp(84px, min(6.8vw, 12.5vh), 136px);
  --pad: clamp(12px, 1.25vw, 24px);
  --tl-h: 86px;
  --ease: cubic-bezier(0.2, 0.8, 0.2, 1);
}

* { box-sizing: border-box; }
[hidden] { display: none !important; }

html, body {
  margin: 0; height: 100%; overflow: hidden;
  background: var(--bg); color: var(--ink);
  font-family: var(--sans); font-size: 13px;
  -webkit-font-smoothing: antialiased;
}

#app { position: fixed; inset: 0; overflow: hidden; user-select: none; -webkit-user-select: none; }
#stage { position: absolute; inset: 0; }
#stage canvas { display: block; width: 100%; height: 100%; outline: none; }

#shade {
  position: absolute; inset: 0; pointer-events: none;
  background:
    radial-gradient(ellipse at 50% 45%, rgba(0, 0, 0, 0) 55%, rgba(0, 0, 0, 0.5) 100%),
    linear-gradient(to top, rgba(2, 4, 8, 0.9) 0, rgba(2, 4, 8, 0.5) 15%, rgba(2, 4, 8, 0) 34%),
    linear-gradient(to bottom, rgba(2, 4, 8, 0.55), rgba(2, 4, 8, 0) 16%);
}

.glass {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 10px;
  -webkit-backdrop-filter: blur(14px) saturate(1.2);
  backdrop-filter: blur(14px) saturate(1.2);
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.35);
}
@supports not ((backdrop-filter: blur(1px)) or (-webkit-backdrop-filter: blur(1px))) {
  .glass { background: rgba(8, 13, 23, 0.9); }
}

/* ---------- event labels on the globe ---------- */
#labels { position: absolute; inset: 0; pointer-events: none; overflow: hidden; }
.evl { position: absolute; left: 0; top: 0; will-change: transform; }
.evl-in {
  transform: translate(14px, -50%);
  opacity: 0; transition: opacity 0.5s ease;
  white-space: nowrap; font-size: 11px; letter-spacing: 0.12em; line-height: 1;
  padding: 5px 9px 5px 8px;
  border-left: 2px solid var(--c);
  background: rgba(5, 9, 17, 0.66);
  border-radius: 0 4px 4px 0;
}
.evl-in b { font-weight: 600; }
.evl-in span { margin-left: 8px; color: var(--c); font-variant-numeric: tabular-nums; }
.evl.on .evl-in { opacity: 1; }

/* ---------- title block ---------- */
#titleblock {
  position: absolute; top: var(--pad); left: var(--pad);
  max-width: 38vw; pointer-events: none;
  text-shadow: 0 1px 12px rgba(0, 0, 0, 0.8);
}
.tb-row { display: flex; align-items: center; gap: 10px; }
.badge {
  font-weight: 700; font-size: 10px; letter-spacing: 0.18em;
  padding: 3px 7px 3px 8px; border-radius: 3px;
  background: var(--accent); color: #03131d; text-shadow: none;
}
.badge.starship { background: #e4f4ff; }
.brand { font-size: 10px; letter-spacing: 0.32em; color: var(--faint); }
#title {
  margin: 10px 0 4px; font-weight: 600; line-height: 1.15;
  font-size: clamp(18px, 1.55vw, 28px); letter-spacing: 0.01em;
}
#subtitle { font-size: 12px; color: var(--dim); letter-spacing: 0.04em; font-variant-numeric: tabular-nums; }
#legend { margin-top: 14px; display: flex; flex-direction: column; gap: 5px; font-size: 11px; color: var(--dim); }
.lg-row { display: flex; align-items: center; }
.lg-line { display: inline-block; width: 22px; height: 0; border-top: 2px solid var(--c, #b9c7dc); margin-right: 9px; box-shadow: 0 0 6px var(--c, transparent); }
.lg-line.dashed { border-top-style: dashed; box-shadow: none; }
.lg-row.note { color: var(--faint); letter-spacing: 0.06em; }

/* ---------- buttons ---------- */
.btn {
  height: 28px; padding: 0 11px;
  border-radius: 6px; border: 1px solid var(--line);
  background: rgba(9, 15, 27, 0.6); color: var(--ink);
  font: 600 11px var(--sans); letter-spacing: 0.1em;
  cursor: pointer; outline: none;
  transition: background 0.2s, border-color 0.2s, color 0.2s;
}
.btn:hover { background: rgba(40, 60, 95, 0.55); border-color: rgba(150, 185, 255, 0.4); }
.btn.on { border-color: var(--accent); color: var(--accent); background: rgba(84, 199, 255, 0.1); }
.btn.round { width: 28px; padding: 0; border-radius: 50%; }
.btn.icon { width: 32px; padding: 0; display: inline-flex; align-items: center; justify-content: center; }
.btn.icon svg { width: 14px; height: 14px; fill: currentColor; }
#btn-play .i-pause { display: none; }
#btn-play.playing .i-pause { display: block; }
#btn-play.playing .i-play { display: none; }
select.btn {
  -webkit-appearance: none; appearance: none; max-width: 260px; padding-right: 26px;
  letter-spacing: 0.04em; text-overflow: ellipsis;
  background-image: linear-gradient(45deg, transparent 50%, var(--dim) 50%), linear-gradient(135deg, var(--dim) 50%, transparent 50%);
  background-position: calc(100% - 14px) 12px, calc(100% - 9px) 12px;
  background-size: 5px 5px, 5px 5px; background-repeat: no-repeat;
}
select.btn option { background: #0b111d; color: var(--ink); }
.seg { display: flex; margin-left: 6px; }
.seg .btn { border-radius: 0; margin-left: -1px; padding: 0 9px; font-variant-numeric: tabular-nums; }
.seg .btn:first-child { border-radius: 6px 0 0 6px; margin-left: 0; }
.seg .btn:last-child { border-radius: 0 6px 6px 0; }
.seg .btn.on { position: relative; z-index: 1; }

#topbar { position: absolute; top: var(--pad); right: var(--pad); display: flex; gap: 6px; z-index: 5; }
.clean .ctl { display: none !important; }

/* ---------- charts panel ---------- */
#charts {
  position: absolute; right: var(--pad);
  top: calc(var(--pad) + 40px);
  bottom: calc(var(--tl-h) + var(--g) + 58px);
  width: clamp(280px, 19vw, 360px);
  display: flex; flex-direction: column;
  padding: 10px 12px 8px;
  transform: translateX(calc(100% + 48px)); opacity: 0;
  transition: transform 0.55s var(--ease), opacity 0.4s ease;
  pointer-events: none;
}
.charts-open #charts { transform: none; opacity: 1; }
.clean #charts { top: var(--pad); }
.ch-top { display: flex; justify-content: space-between; align-items: baseline; font-size: 10px; letter-spacing: 0.24em; color: var(--ink); padding-bottom: 8px; }
.ch-sub { color: var(--faint); letter-spacing: 0.12em; }
#charts-body { flex: 1; min-height: 0; display: flex; flex-direction: column; }
.chart { flex: 1; min-height: 0; display: flex; flex-direction: column; padding-top: 6px; border-top: 1px solid rgba(150, 185, 255, 0.09); }
.ch-head { display: flex; justify-content: space-between; align-items: baseline; font-size: 10px; letter-spacing: 0.14em; color: var(--dim); }
.ch-title i { font-style: normal; color: var(--faint); margin-left: 6px; letter-spacing: 0.04em; }
.ch-vals { display: flex; gap: 10px; font-weight: 600; font-size: 12px; letter-spacing: 0; font-variant-numeric: tabular-nums; }
.ch-plot { position: relative; flex: 1; min-height: 0; margin-top: 2px; }
.ch-plot canvas { position: absolute; left: 0; top: 0; width: 100%; height: 100%; }
.ch-axis { display: flex; justify-content: space-between; padding: 3px 0 0 36px; font: 10px var(--mono); color: var(--faint); }

/* ---------- toasts ---------- */
#toasts {
  position: absolute; top: 14%; left: 50%; transform: translateX(-50%);
  display: flex; flex-direction: column; align-items: center; gap: 8px;
  pointer-events: none; transition: left 0.5s var(--ease); z-index: 6;
}
.toast {
  display: flex; align-items: baseline; gap: 14px;
  padding: 11px 18px 11px 16px;
  border-left: 3px solid var(--c); border-radius: 3px 10px 10px 3px;
  animation: toast-in 0.55s var(--ease) both;
  white-space: nowrap;
}
.toast b { font-size: clamp(15px, 1.15vw, 21px); font-weight: 700; letter-spacing: 0.18em; }
.toast span { font-size: clamp(15px, 1.15vw, 21px); font-weight: 500; color: var(--c); font-variant-numeric: tabular-nums; }
.toast em { font: 11px var(--mono); color: var(--dim); font-style: normal; }
.toast.out { animation: toast-out 0.45s ease both; }
@keyframes toast-in { from { opacity: 0; transform: translateY(-14px) scale(0.97); } to { opacity: 1; transform: none; } }
@keyframes toast-out { from { opacity: 1; transform: none; } to { opacity: 0; transform: translateY(-8px); } }

/* ---------- bottom deck ---------- */
#deck {
  position: absolute; left: var(--pad); right: var(--pad);
  bottom: calc(var(--tl-h) + 4px);
  display: grid; grid-template-columns: 1fr auto 1fr; align-items: end;
  pointer-events: none;
}
#veh-first { justify-self: start; }
#veh-upper { justify-self: end; }
.veh { display: flex; flex-direction: column; gap: 8px; transition: opacity 0.6s ease, transform 0.6s var(--ease); }
.veh-first { align-items: flex-start; }
.veh-upper { align-items: flex-end; }
.veh.off { opacity: 0; transform: translateY(12px); }
.veh.off .chip { pointer-events: none; }
.veh-row { display: flex; align-items: flex-end; gap: 8px; }

.gauge { position: relative; width: var(--g); height: var(--g); }
.gauge svg { width: 100%; height: 100%; display: block; overflow: visible; }
.gauge circle { fill: none; }
.g-ticks { stroke: rgba(255, 255, 255, 0.3); stroke-width: 3; }
.g-track { stroke: rgba(255, 255, 255, 0.09); stroke-width: 5; stroke-linecap: round; }
.g-glow { stroke: var(--vc); stroke-width: 12; stroke-linecap: round; opacity: 0.16; }
.g-val { stroke: var(--vc); stroke-width: 5; stroke-linecap: round; }
.g-read { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; line-height: 1; text-shadow: 0 1px 10px rgba(0, 0, 0, 0.9); }
.g-label { font-size: calc(var(--g) * 0.082); letter-spacing: 0.16em; color: var(--dim); }
.g-num { font-size: calc(var(--g) * 0.2); font-weight: 600; font-variant-numeric: tabular-nums; margin: 0.2em 0 0.14em; }
.g-unit { font-size: calc(var(--g) * 0.085); color: var(--dim); }
.g-tag {
  position: absolute; bottom: 2%; font-size: calc(var(--g) * 0.074); letter-spacing: 0.12em;
  color: #ffd27a; border: 1px solid rgba(255, 210, 122, 0.55); background: rgba(30, 20, 0, 0.5);
  padding: 2px 5px; border-radius: 3px; opacity: 0; transition: opacity 0.25s;
}
.gauge.model .g-tag { opacity: 1; }

.gmeter { width: 40px; height: var(--g); display: flex; flex-direction: column; align-items: center; gap: 4px; opacity: 0; transition: opacity 0.45s ease; }
.veh.active .gmeter { opacity: 1; }
.gm-title { font-size: 9px; letter-spacing: 0.16em; color: var(--dim); }
.gm-body { flex: 1; min-height: 0; display: flex; gap: 5px; }
.gm-scale { display: flex; flex-direction: column; justify-content: space-between; font-size: 9px; color: var(--faint); line-height: 1; font-variant-numeric: tabular-nums; }
.gm-bar { position: relative; width: 8px; border-radius: 2px; background: rgba(255, 255, 255, 0.08); }
.gm-fill { position: absolute; inset: 0; border-radius: 2px; transform-origin: 50% 100%; transform: scaleY(0); background: linear-gradient(to top, var(--vc), #ffffff 160%); box-shadow: 0 0 10px var(--vc); }
.gm-ovl { position: absolute; left: -4px; right: -4px; height: 2px; margin-bottom: -1px; bottom: 0; background: #fff; opacity: 0; transition: opacity 0.2s; }
.gm-num { font-size: 13px; font-weight: 600; font-variant-numeric: tabular-nums; }

.chip {
  pointer-events: auto; display: inline-flex; align-items: center; gap: 8px;
  height: 26px; padding: 0 11px 0 9px; border-radius: 999px;
  border: 1px solid var(--line); background: rgba(9, 15, 27, 0.55);
  color: var(--ink); font: 600 11px var(--sans); letter-spacing: 0.12em; text-transform: uppercase;
  cursor: pointer; outline: none; transition: border-color 0.3s, background 0.3s;
}
.chip:hover { background: rgba(40, 60, 95, 0.55); }
.chip i { width: 8px; height: 8px; border-radius: 50%; background: var(--vc); box-shadow: 0 0 8px var(--vc); }
.chip em { font-style: normal; font-size: 9px; letter-spacing: 0.16em; color: var(--vc); }
.chip em:empty { display: none; }
.veh.active .chip { border-color: var(--vc); }

#center { display: flex; flex-direction: column; align-items: center; gap: 8px; padding: 0 24px 2px; }
#clock {
  font: 600 clamp(30px, 3.5vw, 64px)/1 var(--mono);
  font-variant-numeric: tabular-nums; letter-spacing: 0.02em; white-space: nowrap;
  text-shadow: 0 0 28px rgba(84, 199, 255, 0.35), 0 2px 14px rgba(0, 0, 0, 0.8);
}
#caption { display: flex; align-items: baseline; gap: 14px; white-space: nowrap; min-height: 16px; }
#cap-now { font-size: 13px; font-weight: 600; letter-spacing: 0.24em; }
#cap-next { font-size: 10px; letter-spacing: 0.14em; color: var(--dim); font-variant-numeric: tabular-nums; }
#qrow {
  display: flex; align-items: center; gap: 10px; white-space: nowrap;
  font-size: 10px; letter-spacing: 0.14em; color: var(--dim);
  padding: 5px 12px; border: 1px solid transparent; border-radius: 999px;
  transition: border-color 0.4s, color 0.4s, background 0.4s, box-shadow 0.4s;
}
.q-bar { position: relative; width: 90px; height: 3px; border-radius: 2px; background: rgba(255, 255, 255, 0.1); overflow: hidden; }
#q-fill { position: absolute; inset: 0; transform-origin: 0 50%; transform: scaleX(0); background: var(--accent); transition: background 0.4s; }
.q-val b { font-size: 13px; font-weight: 600; color: var(--ink); letter-spacing: 0; font-variant-numeric: tabular-nums; display: inline-block; min-width: 2.6em; text-align: right; }
#q-tag { display: none; font-weight: 700; color: #1a0d00; background: var(--warm); border-radius: 3px; padding: 2px 6px; }
#qrow.hot { border-color: rgba(255, 166, 61, 0.6); color: #ffd9a8; background: rgba(60, 30, 0, 0.35); box-shadow: 0 0 26px rgba(255, 140, 40, 0.25); }
#qrow.hot #q-fill { background: var(--warm); }
#qrow.hot #q-tag { display: inline-block; }

/* ---------- timeline ---------- */
#timeline {
  position: absolute; left: 0; right: 0; bottom: 0; height: var(--tl-h);
  display: flex; align-items: flex-end; gap: 16px;
  padding: 0 var(--pad) 8px; pointer-events: none;
}
#transport { display: flex; align-items: center; gap: 6px; pointer-events: auto; margin-bottom: 8px; }
#tl { position: relative; flex: 1; height: 100%; cursor: pointer; pointer-events: auto; touch-action: none; }
#tl-track { position: absolute; left: 0; right: 0; bottom: 22px; height: 4px; border-radius: 2px; background: rgba(255, 255, 255, 0.1); }
#tl-fill { position: absolute; inset: 0; border-radius: 2px; transform-origin: 0 50%; transform: scaleX(0); background: linear-gradient(90deg, rgba(84, 199, 255, 0.15), var(--accent)); }
#tl-head { position: absolute; left: 0; top: -6px; width: 2px; height: 16px; margin-left: -1px; background: #fff; border-radius: 1px; box-shadow: 0 0 10px rgba(255, 255, 255, 0.9), 0 0 22px var(--accent); }
#tl-head::after { content: ""; position: absolute; left: -4px; top: -5px; width: 10px; height: 10px; border-radius: 50%; background: #fff; transform: scale(0.6); transition: transform 0.2s; }
#tl:hover #tl-head::after, #tl.scrub #tl-head::after { transform: scale(1); }
#tl-flags { position: absolute; left: 0; right: 0; bottom: 26px; height: 50px; }
.tl-flag { position: absolute; bottom: 0; width: 0; height: 6px; border-left: 1px solid var(--c); opacity: 0.5; transition: opacity 0.4s; }
.tl-flag span { position: absolute; top: -2px; left: 4px; font-size: 9.5px; font-weight: 600; letter-spacing: 0.1em; white-space: nowrap; line-height: 1; color: var(--ink); }
.tl-flag.flip span { left: auto; right: 5px; }
.tl-flag.nolabel span { visibility: hidden; }
.tl-flag.past { opacity: 1; }
#tl-ends { position: absolute; left: 0; right: 0; bottom: 2px; display: flex; justify-content: space-between; font: 10px var(--mono); color: var(--faint); }

/* ---------- end card ---------- */
#endcard {
  position: absolute; left: 50%; top: 17%;
  transform: translate(-50%, 14px); opacity: 0; pointer-events: none;
  transition: opacity 0.7s ease, transform 0.7s var(--ease), left 0.5s var(--ease);
  padding: 22px 26px 20px; width: min(820px, 88vw); z-index: 7;
}
#endcard.show { opacity: 1; transform: translate(-50%, 0); pointer-events: auto; }
.ec-kicker { font-size: 10px; letter-spacing: 0.3em; color: var(--accent); }
#endcard h2 { margin: 8px 0 0; font-size: clamp(18px, 1.5vw, 26px); font-weight: 600; }
.ec-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); margin: 18px -14px 0; row-gap: 14px; }
.ec-cell { padding: 2px 14px; border-left: 1px solid var(--line); }
.ec-cell:first-child { border-left-color: transparent; }
.ec-l { font-size: 10px; letter-spacing: 0.16em; color: var(--dim); }
.ec-v { margin-top: 6px; font-size: clamp(20px, 1.7vw, 30px); font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; }
.ec-v i { font-style: normal; font-size: 11px; font-weight: 500; color: var(--dim); margin-left: 5px; }
.ec-s { margin-top: 4px; font-size: 10px; color: var(--faint); letter-spacing: 0.06em; font-variant-numeric: tabular-nums; }
.ec-foot { display: flex; justify-content: space-between; align-items: center; gap: 16px; margin-top: 18px; font-size: 11px; color: var(--faint); min-height: 28px; }

/* ---------- info / loading / error ---------- */
#info { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; background: rgba(2, 4, 8, 0.55); opacity: 0; pointer-events: none; transition: opacity 0.3s; z-index: 30; }
#info.show { opacity: 1; pointer-events: auto; }
.info-card { position: relative; width: min(680px, 92vw); max-height: 82vh; overflow: auto; padding: 24px 28px; user-select: text; -webkit-user-select: text; }
#info-close { position: absolute; top: 14px; right: 14px; }
.info-card h2 { margin: 0 0 10px; font-size: 18px; font-weight: 600; }
.info-card h3 { margin: 18px 0 6px; font-size: 10px; letter-spacing: 0.2em; color: var(--accent); font-weight: 600; }
.info-card p, .info-card li { font-size: 13px; line-height: 1.55; color: #c5d1e4; margin: 0 0 6px; }
.info-card ul { margin: 0; padding-left: 18px; }
.info-card .meta { margin-top: 16px; font: 11px var(--mono); color: var(--faint); }
kbd { font: 11px var(--mono); padding: 1px 5px; border: 1px solid var(--line); border-radius: 4px; color: var(--ink); }

#loading { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 18px; background: var(--bg); z-index: 40; transition: opacity 0.7s ease; }
#app.ready #loading { opacity: 0; pointer-events: none; }
.spinner { width: 42px; height: 42px; border-radius: 50%; border: 2px solid rgba(84, 199, 255, 0.15); border-top-color: var(--accent); animation: spin 0.9s linear infinite; }
.loading-text { font-size: 10px; letter-spacing: 0.34em; color: var(--dim); }
@keyframes spin { to { transform: rotate(360deg); } }

#error { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; background: var(--bg); z-index: 50; }
.error-card { width: min(560px, 90vw); padding: 26px 30px; border-color: rgba(255, 120, 90, 0.4); }
.error-card h2 { margin: 0 0 10px; font-size: 18px; color: #ffb199; }
.error-card p { margin: 0 0 10px; line-height: 1.55; color: #c5d1e4; }
.error-card code { font: 12px var(--mono); color: var(--accent); }

@media (min-width: 1000px) {
  .charts-open #toasts, .charts-open #endcard { left: calc(50% - 170px); }
}
@media (max-width: 900px) {
  #legend, .brand, #cap-next, .q-label { display: none; }
  #titleblock { max-width: 60vw; }
}
@media (max-height: 560px) {
  #legend { display: none; }
}

```

=== FILE: viewer/app.js ===
```
// flightreplay viewer - main module: data loading, playback clock, wiring.
import { Globe } from './globe.js';
import { Charts } from './charts.js';
import { Hud, isNum, clamp, fmtInt, niceCeil } from './hud.js';

const SPEEDS = [1, 5, 10, 20, 50];
const EXAGS = [1, 3, 6, 12];
const FIRST = new Set(['stage1', 'booster']);
const UPPER = new Set(['stage2', 'ship']);
const DISPLAY = { stage1: 'Booster', stage2: 'Second stage', booster: 'Super Heavy', ship: 'Starship' };
const COLORS = {
  falcon: { first: '#ff9838', upper: '#38bdff' },
  starship: { first: '#ffb03a', upper: '#d4f2ff' },
};
const SHORT = {
  liftoff: 'LIFTOFF', max_q: 'MAX Q', meco: 'MECO', stage_sep: 'STAGING', ses1: 'SES-1',
  boostback_start: 'BB START', boostback_end: 'BB END', apogee: 'APOGEE', seco: 'SECO', peak_speed: 'V MAX',
};

const $ = (id) => document.getElementById(id);
const Q = new URLSearchParams(location.search);
const qNum = (k, def) => { const v = parseFloat(Q.get(k)); return isFinite(v) ? v : def; };

const S = {
  index: [], flight: null, t: 0, playing: false, ended: false, ready: false,
  speed: clamp(qNum('speed', 10), 0.1, 500),
  exag: clamp(qNum('exag', 6), 0.5, 50),
  follow: null,
  clean: Q.get('ui') === 'clean',
  chartsOpen: Q.has('charts') ? Q.get('charts') !== '0' : window.innerWidth >= 1400,
  loadToken: 0, resumeAfterScrub: false,
};

let globe = null, hud = null, charts = null, lastNow = 0;

// ---------------------------------------------------------------- data model

function makeVehicle(id, d, role, color) {
  const t = d.t, n = t.length, t0 = t[0], t1 = t[n - 1];
  const uniform = Math.abs((t1 - t0) - (n - 1)) < 1e-6;
  const v = { id, role, color, label: DISPLAY[id] || id, d, t, n, t0, t1, showFrom: t0 };

  // Fractional sample index for mission time tt, or -1 when outside the data.
  v.fidx = (tt) => {
    if (tt < t0) return (t0 <= 1 && tt >= t0 - 120) ? 0 : -1;
    if (tt > t1) return -1;
    if (uniform) return tt - t0;
    let lo = 0, hi = n - 1;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (t[m] <= tt) lo = m; else hi = m; }
    const span = t[hi] - t[lo];
    return lo + (span > 0 ? (tt - t[lo]) / span : 0);
  };
  // Linear interpolation between 1 s samples; null is held, never bridged.
  v.sample = (key, tt) => {
    const a = d[key];
    if (!Array.isArray(a)) return null;
    const f = v.fidx(tt);
    if (f < 0) return null;
    const i = Math.min(n - 1, Math.floor(f));
    const x = a[i];
    if (!isNum(x)) return null;
    const y = a[i + 1];
    if (!isNum(y)) return x;
    return x + (y - x) * (f - i);
  };
  v.status = (key, tt) => {
    const a = d[key];
    if (!Array.isArray(a)) return null;
    const f = v.fidx(tt);
    if (f < 0) return null;
    const s = a[Math.min(n - 1, Math.floor(f))];
    return s == null ? null : s;
  };

  v.firstT = t1; v.maxSpeed = 0; v.maxAlt = 0; v.maxAltT = t0; v.maxAltModel = false; v.maxQ = 0;
  const sp = d.speed_kmh || [], al = d.alt_km || [], qq = d.q_kpa || [], st = d.alt_status || [];
  let seen = false;
  for (let i = 0; i < n; i++) {
    const hasS = isNum(sp[i]), hasA = isNum(al[i]);
    if (!seen && (hasS || hasA)) { seen = true; v.firstT = t[i]; }
    if (hasS && sp[i] > v.maxSpeed) v.maxSpeed = sp[i];
    if (hasA && al[i] > v.maxAlt) { v.maxAlt = al[i]; v.maxAltT = t[i]; v.maxAltModel = st[i] === 'model'; }
    if (isNum(qq[i]) && qq[i] > v.maxQ) v.maxQ = qq[i];
  }
  return v;
}

function eventValueText(ev) {
  if (!isNum(ev.value)) return '';
  switch (ev.key) {
    case 'max_q': return ev.value.toFixed(1) + ' kPa';
    case 'meco': case 'seco': case 'peak_speed': return fmtInt(ev.value) + ' km/h';
    case 'apogee': return ev.value.toFixed(1) + ' km';
    default: return '';
  }
}

function buildFlight(raw, entry) {
  if (!raw || typeof raw !== 'object' || !raw.vehicles || typeof raw.vehicles !== 'object') {
    throw new Error('Unexpected data format (no vehicles).');
  }
  const meta = raw.meta || {};
  const family = (meta.family || entry.family) === 'starship' ? 'starship' : 'falcon';
  const pal = COLORS[family];
  const vehicles = [];
  Object.keys(raw.vehicles).forEach((id, k) => {
    const d = raw.vehicles[id];
    if (!d || !Array.isArray(d.t) || d.t.length < 2 || !isNum(d.t[0])) return;
    const role = FIRST.has(id) ? 'first' : UPPER.has(id) ? 'upper' : (k === 0 ? 'first' : 'upper');
    vehicles.push(makeVehicle(id, d, role, pal[role]));
  });
  if (!vehicles.length) throw new Error('Flight has no vehicle telemetry.');
  vehicles.sort((a, b) => (a.role === 'first' ? 0 : 1) - (b.role === 'first' ? 0 : 1));

  const byId = {};
  for (const v of vehicles) byId[v.id] = v;
  const first = vehicles.find((v) => v.role === 'first') || null;
  const upper = vehicles.find((v) => v.role === 'upper') || null;
  const tMin = Math.min(...vehicles.map((v) => v.t0));
  const tEnd = Math.max(...vehicles.map((v) => v.t1));
  const tStart = Math.min(-5, tMin);

  const events = (Array.isArray(raw.events) ? raw.events : [])
    .filter((e) => e && isNum(e.t) && e.t >= tStart && e.t <= tEnd)
    .map((e) => {
      const veh = byId[e.vehicle] || null;
      const ev = { key: String(e.key || ''), label: String(e.label || e.key || 'Event'), t: e.t, value: e.value, veh };
      ev.title = ev.label.toUpperCase();
      ev.short = SHORT[ev.key] || ev.title.slice(0, 10);
      ev.color = veh ? veh.color : '#a9bbd6';
      ev.valueText = eventValueText(ev);
      ev.quiet = false;
      return ev;
    })
    .sort((a, b) => a.t - b.t);
  for (const ev of events) {
    if (ev.key === 'peak_speed') ev.quiet = events.some((o) => o !== ev && o.key !== 'peak_speed' && Math.abs(o.t - ev.t) <= 10);
  }
  const find = (k) => events.find((e) => e.key === k) || null;

  const sep = find('stage_sep') || find('meco');
  const stagingT = sep ? sep.t : Infinity;
  if (first && upper && isFinite(stagingT) && first.t0 <= stagingT) {
    upper.showFrom = clamp(stagingT, upper.t0, upper.t1);
  }

  let peakAltV = vehicles[0], peakSpV = vehicles[0];
  for (const v of vehicles) {
    if (v.maxAlt > peakAltV.maxAlt) peakAltV = v;
    if (v.maxSpeed > peakSpV.maxSpeed) peakSpV = v;
  }
  const site = meta.site && isNum(meta.site.lat) && isNum(meta.site.lon)
    ? { name: String(meta.site.name || 'Launch site'), lat: meta.site.lat, lon: meta.site.lon }
    : { name: 'Launch site', lat: firstNum(vehicles[0].d.lat, 0), lon: firstNum(vehicles[0].d.lon, 0) };

  return {
    name: meta.name || entry.name, title: meta.title || entry.title || entry.name, family, meta, site,
    azimuth: isNum(meta.azimuth_deg) ? meta.azimuth_deg : 90,
    assumptions: Array.isArray(meta.assumptions) ? meta.assumptions.map(String) : [],
    fills: Array.isArray(raw.fills) ? raw.fills : [],
    schema: raw.schema || '',
    vehicles, byId, first, upper, events, stagingT, tStart, tEnd,
    speedMax: niceCeil(Math.max(1000, peakSpV.maxSpeed) * 1.02),
    altMax: niceCeil(Math.max(50, peakAltV.maxAlt) * 1.02),
    qPeak: Math.max(...vehicles.map((v) => v.maxQ)),
    stats: {
      maxQ: find('max_q'), meco: find('meco'), seco: find('seco'),
      peakSpeed: { value: peakSpV.maxSpeed, veh: peakSpV },
      peakAlt: { value: peakAltV.maxAlt, veh: peakAltV, t: peakAltV.maxAltT, model: peakAltV.maxAltModel },
      duration: tEnd,
    },
  };
}

function firstNum(a, def) {
  if (Array.isArray(a)) for (const x of a) if (isNum(x)) return x;
  return def;
}

// ---------------------------------------------------------------- playback

function activeVehicle() {
  const F = S.flight;
  const hasPos = (v) => v && v.sample('lat', S.t) != null;
  if (S.follow && hasPos(F.byId[S.follow])) return F.byId[S.follow];
  if (F.upper && S.t >= F.stagingT && hasPos(F.upper)) return F.upper;
  if (hasPos(F.first)) return F.first;
  if (hasPos(F.upper)) return F.upper;
  return F.first || F.upper || F.vehicles[0];
}

function play() {
  const F = S.flight;
  if (!F) return;
  if (S.ended || S.t >= F.tEnd - 1e-6) seek(F.tStart);
  S.playing = true; S.ended = false;
  hud.hideEnd(); hud.setPlaying(true);
}
function pause() { S.playing = false; if (hud) hud.setPlaying(false); }
function toggle() { if (S.playing) pause(); else play(); }
function seek(t) {
  const F = S.flight;
  if (!F || !isFinite(t)) return;
  S.t = clamp(t, F.tStart, F.tEnd);
  S.ended = false;
  hud.hideEnd();
  globe.snapCamera();
}
function restart() { if (S.flight) { seek(S.flight.tStart); play(); } }
function setSpeed(x) {
  x = parseFloat(x);
  if (!isFinite(x) || x <= 0) return;
  S.speed = clamp(x, 0.1, 500);
  hud.setSpeed(S.speed);
}
function setExag(x) { S.exag = x; globe.setExag(x); hud.setExag(x); }
function cycleExag() {
  const i = EXAGS.indexOf(S.exag);
  setExag(EXAGS[(i + 1) % EXAGS.length]);
}
function setFollow(id) {
  S.follow = S.follow === id ? null : id;
  globe.setMode('cine');
}
function setCharts(open) {
  S.chartsOpen = !!open;
  $('app').classList.toggle('charts-open', S.chartsOpen);
  hud.setChartsOpen(S.chartsOpen);
  applyShift();
}
function applyShift() {
  const w = window.innerWidth, h = window.innerHeight;
  const cw = S.chartsOpen && w >= 1000 ? ($('charts').offsetWidth + 16) / 2 : 0;
  globe.setViewShift(cw, h * 0.06);
}

function frame(now) {
  requestAnimationFrame(frame);
  const dt = clamp((now - lastNow) / 1000, 0, 0.1);
  lastNow = now;
  const F = S.flight;
  if (!F) return;
  if (S.playing) {
    const prev = S.t;
    let t = prev + dt * S.speed;
    let done = false;
    if (t >= F.tEnd) { t = F.tEnd; done = true; }
    S.t = t;
    for (const ev of F.events) {
      if (ev.t > prev && ev.t <= t) {
        if (!ev.quiet) { hud.toast(ev); globe.kick(); }
      }
    }
    if (done) {
      S.playing = false; S.ended = true;
      hud.setPlaying(false); hud.showEnd(F);
    }
  }
  const snap = { t: S.t, dt, wall: now / 1000, playing: S.playing, speed: S.speed, active: activeVehicle(), follow: S.follow };
  globe.update(snap);
  hud.update(snap);
  charts.update(S.t);
  if (!S.ready) { S.ready = true; $('app').classList.add('ready'); }
}

// ---------------------------------------------------------------- loading

async function fetchJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(url + ': HTTP ' + r.status);
  return r.json();
}

function fail(msg) {
  $('loading').style.display = 'none';
  $('error-msg').textContent = msg;
  $('error').hidden = false;
}

async function loadFlight(entry, initial) {
  const token = ++S.loadToken;
  S.ready = false;
  $('app').classList.remove('ready');
  let F;
  try {
    const raw = await fetchJSON('data/' + entry.file);
    F = buildFlight(raw, entry);
  } catch (e) {
    if (token === S.loadToken) fail('Flight "' + (entry.name || '?') + '" could not be loaded (' + (e && e.message ? e.message : e) + ').');
    return;
  }
  if (token !== S.loadToken) return;
  S.flight = F;
  S.follow = null; S.ended = false;
  S.t = initial ? clamp(qNum('t', F.tStart), F.tStart, F.tEnd) : F.tStart;
  globe.setFlight(F);
  hud.setFlight(F);
  hud.setFlightSelection(entry.name);
  hud.setExag(S.exag);
  hud.hideEnd();
  charts.setFlight(F);
  S.playing = Q.get('autoplay') !== '0';
  hud.setPlaying(S.playing);
  hud.setSpeed(S.speed);
  applyShift();
  document.title = F.title + ' - flightreplay';
}

function onFlightChosen(name) {
  const entry = S.index.find((e) => e.name === name);
  if (!entry) return;
  try {
    const u = new URL(location.href);
    u.searchParams.set('flight', name);
    u.searchParams.delete('t');
    history.replaceState(null, '', u);
  } catch (e) { /* ignore */ }
  loadFlight(entry, false);
}

function bindKeys() {
  window.addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const tag = e.target && e.target.tagName;
    if (tag === 'SELECT' || tag === 'INPUT' || tag === 'TEXTAREA') return;
    const k = e.key;
    if (k === ' ' || e.code === 'Space') { e.preventDefault(); toggle(); }
    else if (k >= '1' && k <= '5') setSpeed(SPEEDS[+k - 1]);
    else if (k === 'r' || k === 'R') restart();
    else if (k === 'c' || k === 'C') globe.setMode('cine');
    else if (k === 'x' || k === 'X') cycleExag();
    else if (k === 'ArrowLeft') seek(S.t - 10);
    else if (k === 'ArrowRight') seek(S.t + 10);
    else if (k === 'Escape') hud.showInfo(false);
    else if (k === '?' && !S.clean) hud.showInfo();
  });
  document.addEventListener('click', (e) => {
    const b = e.target && e.target.closest ? e.target.closest('button') : null;
    if (b) b.blur();
  });
  window.addEventListener('resize', () => { globe.resize(); hud.layout(); applyShift(); });
}

window.__fr = {
  seek: (t) => seek(+t),
  play: () => play(),
  pause: () => pause(),
  setSpeed: (x) => setSpeed(x),
  state: () => {
    const F = S.flight;
    return {
      ready: S.ready, flight: F ? F.name : null, t: S.t, playing: S.playing, speed: S.speed, ended: S.ended,
      tStart: F ? F.tStart : null, tEnd: F ? F.tEnd : null,
      camera: globe ? globe.mode : null, follow: S.follow, active: F ? activeVehicle().id : null,
      exag: S.exag, charts: S.chartsOpen,
    };
  },
};

async function boot() {
  if (location.protocol === 'file:') return;
  $('app').classList.toggle('clean', S.clean);
  try {
    globe = new Globe($('stage'), $('labels'));
  } catch (e) {
    fail('WebGL could not be initialised in this browser.');
    return;
  }
  globe.setExag(S.exag);
  hud = new Hud({
    onPlayPause: toggle, onRestart: restart, onSpeed: setSpeed, onSeek: seek,
    onScrub: (on) => {
      if (on) { S.resumeAfterScrub = S.playing; pause(); }
      else if (S.resumeAfterScrub) play();
    },
    onFollow: setFollow,
    onCinematic: () => globe.setMode('cine'),
    onCharts: () => setCharts(!S.chartsOpen),
    onFlight: onFlightChosen,
  }, { speeds: SPEEDS, clean: S.clean });
  globe.onMode = (m) => hud.setMode(m);
  hud.setMode(globe.mode);
  charts = new Charts($('charts-body'));
  setCharts(S.chartsOpen);
  bindKeys();

  let index;
  try {
    index = await fetchJSON('data/index.json');
  } catch (e) {
    fail('data/index.json could not be fetched (' + (e && e.message ? e.message : e) + ').');
    return;
  }
  if (!Array.isArray(index) || !index.length) { fail('data/index.json lists no flights.'); return; }
  S.index = index.filter((e) => e && e.name && e.file);
  if (!S.index.length) { fail('data/index.json has no usable entries.'); return; }
  hud.setIndex(S.index);
  fetchJSON('vendor/coastline50.json').then((c) => globe.setCoastlines(c)).catch(() => {});
  const want = Q.get('flight');
  const entry = S.index.find((e) => e.name === want) || S.index[0];
  await loadFlight(entry, true);
  lastNow = performance.now();
  requestAnimationFrame(frame);
}

boot();

```

=== YOUR UNFINISHED globe.js (complete it; you may rewrite it) ===
=== FILE: viewer/globe.js ===
```js
// flightreplay viewer - three.js globe scene, trajectories and cinematic camera.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/OrbitControls.js';

const R_KM = 6371;
const DEG = Math.PI / 180;
const TRAIL_N = 30;          // trail length in mission seconds
const DASH = 0.01;           // dash length for modelled spans (ground arc, Earth radii)
const R_COAST = 1.0008, R_GROUND = 1.0016;
const Y_AXIS = new THREE.Vector3(0, 1, 0);
const Z_AXIS = new THREE.Vector3(0, 0, 1);

const isNum = (x) => typeof x === 'number' && isFinite(x);
const clamp = (x, a, b) => (x < a ? a : x > b ? b : x);
const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };

function mulberry32(a) {
  return function () {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function llToVec(lat, lon, out, r) {
  const la = lat * DEG, lo = lon * DEG, c = Math.cos(la), k = r || 1;
  return out.set(k * c * Math.cos(lo), k * Math.sin(la), -k * c * Math.sin(lo));
}

function hexVec(hex) {
  const n = parseInt(String(hex).slice(1), 16) || 0xffffff;
  return new THREE.Vector3(((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255);
}

function glowTexture() {
  const c = document.createElement('canvas');
  c.width = c.height = 128;
  const g = c.getContext('2d');
  const gr = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  gr.addColorStop(0, 'rgba(255,255,255,1)');
  gr.addColorStop(0.1, 'rgba(255,255,255,0.9)');
  gr.addColorStop(0.28, 'rgba(255,255,255,0.32)');
  gr.addColorStop(0.6, 'rgba(255,255,255,0.07)');
  gr.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = gr;
  g.fillRect(0, 0, 128, 128);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

function diamondTexture() {
  const c = document.createElement('canvas');
  c.width = c.height = 64;
  const g = c.getContext('2d');
  g.strokeStyle = '#fff'; g.lineWidth = 5; g.lineJoin = 'miter';
  g.beginPath(); g.moveTo(32, 6); g.lineTo(58, 32); g.lineTo(32, 58); g.lineTo(6, 32); g.closePath(); g.stroke();
  g.fillStyle = 'rgba(255,255,255,0.9)';
  g.beginPath(); g.arc(32, 32, 5, 0, Math.PI * 2); g.fill();
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

// ---- screen-space ribbon (fat line) --------------------------------------

const RIBBON_VS = `
attribute vec3 other;
attribute float side;
attribute float alpha;
uniform vec2 uRes;
uniform float uPr;
uniform float uWidth;
varying float vA;
varying float vS;
void main() {
  vec4 a = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  vec4 b = projectionMatrix * modelViewMatrix * vec4(other, 1.0);
  vec2 sa = a.xy / max(a.w, 1e-5) * uRes;
  vec2 sb = b.xy / max(b.w, 1e-5) * uRes;
  vec2 d = sb - sa;
  float l = length(d);
  d = l > 1e-4 ? d / l : vec2(1.0, 0.0);
  if (abs(side) > 1.5) d = -d;
  float s = sign(side);
  vec2 n = vec2(-d.y, d.x);
  a.xy += n * s * (uWidth * uPr * 0.5) / uRes * a.w;
  gl_Position = a;
  vA = alpha;
  vS = s;
}`;

const RIBBON_FS = `
uniform vec3 uColor;
uniform float uOpacity;
varying float vA;
varying float vS;
void main() {
  float x = abs(vS);
  float core = 1.0 - smoothstep(0.16, 0.42, x);
  float halo = (1.0 - x) * (1.0 - x);
  float a = vA * uOpacity;
  vec3 col = uColor * (core * 0.9 + halo * 0.45) * a + vec3(1.0) * core * a * 0.28;
  gl_FragColor = vec4(col, 1.0);
}`;

function makeRibbon(nSeg, colorVec, width, shared) {
  const pos = new Float32Array(nSeg * 12), oth = new Float32Array(nSeg * 12);
  const side = new Float32Array(nSeg * 4), alpha = new Float32Array(nSeg * 4);
  const idx = nSeg * 4 > 65535 ? new Uint32Array(nSeg * 6) : new Uint16Array(nSeg * 6);
  for (let s = 0; s < nSeg; s++) {
    const v = s * 4, k = s * 6;
    side[v] = 1; side[v + 1] = -1; side[v + 2] = 2; side[v + 3] = -2;
    idx[k] = v; idx[k + 1] = v + 1; idx[k + 2] = v + 2;
    idx[k + 3] = v + 2; idx[k + 4] = v + 1; idx[k + 5] = v + 3;
  }
  const geo = new THREE.BufferGeometry();
  const aPos = new THREE.BufferAttribute(pos, 3), aOth = new THREE.BufferAttribute(oth, 3), aAl = new THREE.BufferAttribute(alpha, 1);
  geo.setAttribute('position', aPos);
  geo.setAttribute('other', aOth);
  geo.setAttribute('side', new THREE.BufferAttribute(side, 1));
  geo.setAttribute('alpha', aAl);
  geo.setIndex(new THREE.BufferAttribute(idx, 1));
  const mat = new THREE.ShaderMaterial({
    uniforms: { uRes: shared.res, uPr: shared.pr, uWidth: { value: width }, uColor: { value: colorVec }, uOpacity: { value: 1 } },
    vertexShader: RIBBON_VS, fragmentShader: RIBBON_FS,
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.frustumCulled = false;
  return {
    mesh, geo,
    set(s, ax, ay, az, bx, by, bz, a0, a1) {
      const o = s * 12, q = s * 4;
      pos[o] = pos[o + 3] = ax; pos[o + 1] = pos[o + 4] = ay; pos[o + 2] = pos[o + 5] = az;
      pos[o + 6] = pos[o + 9] = bx; pos[o + 7] = pos[o + 10] = by; pos[o + 8] = pos[o + 11] = bz;
      oth[o] = oth[o + 3] = bx; oth[o + 1] = oth[o + 4] = by; oth[o + 2] = oth[o + 5] = bz;
      oth[o + 6] = oth[o + 9] = ax; oth[o + 7] = oth[o + 10] = ay; oth[o + 8] = oth[o + 11] = az;
      alpha[q] = alpha[q + 1] = a0; alpha[q + 2] = alpha[q + 3] = a1;
    },
    commit() { aPos.needsUpdate = true; aOth.needsUpdate = true; aAl.needsUpdate = true; },
  };
}

// scratch vectors
const _a = new THREE.Vector3(), _b = new THREE.Vector3(), _p = new THREE.Vector3(), _dir = new THREE.Vector3();
const _e = new THREE.Vector3(), _n = new THREE.Vector3(), _fw = new THREE.Vector3(), _t = new THREE.Vector3();
const _tgt = new THREE.Vector3(), _up = new THREE.Vector3(), _f = new THREE.Vector3(), _r = new THREE.Vector3();
const _c = new THREE.Vector3(), _look = new THREE.Vector3(), _v = new THREE.Vector3();

function occluded(cam, p) {
  // true when the segment camera -> p passes through the Earth
  const dx = p.x - cam.x, dy = p.y - cam.y, dz = p.z - cam.z;
  const a = dx * dx + dy * dy + dz * dz;
  const b = 2 * (cam.x * dx + cam.y * dy + cam.z * dz);
  const c = cam.x * cam.x + cam.y * cam.y + cam.z * cam.z - 0.996 * 0.996;
  const disc = b * b - 4 * a * c;
  if (disc <= 0 || a <= 0) return false;
  const t = (-b - Math.sqrt(disc)) / (2 * a);
  return t > 0 && t < 1;
}

export class Globe {
  constructor(container, labelLayer) {
    this.container = container;
    this.labelLayer = labelLayer;
    this.exag = 6;
    this.mode = 'cine';
    this.onMode = null;
    this.F = null;
    this.tvs = [];
    this.ems = [];
    this.w = 1; this.h = 1;

    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
    renderer.setClearColor(0x04060b, 1);
    this.renderer = renderer;
    container.appendChild(renderer.domElement);

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(40, 1, 0.001, 200);
    this.camera.position.set(0, 0, 3);

    this.shared = { res: { value: new THREE.Vector2(1, 1) }, pr: { value: 1 } };
    this.texGlow = glowTexture();
    this.texDiamond = diamondTexture();

    this._makeStars();
    this._makeEarth();
    this._makeGraticule();
    this._makeSite();
    this.flightGroup = new THREE.Group();
    this.scene.add(this.flightGroup);

    // camera state
    this.siteDir = new THREE.Vector3(1, 0, 0);
    this.az = 90 * DEG;
    this.lastP = new THREE.Vector3(1, 0, 0);
    this.sTgt = new THREE.Vector3(1, 0, 0);
    this.sFwd = new THREE.Vector3(0, 0, -1);
    this.sUp = new THREE.Vector3(1, 0, 0);
    this.sCam = new THREE.Vector3(1.05, 0, 0);
    this.sDist = 0.06;
    this.kickV = 0;
    this._snap = true;
    this.ret = 1;
    this.fromPos = new THREE.Vector3(); this.fromLook = new THREE.Vector3(); this.fromUp = new THREE.Vector3(0, 1, 0);
    this.shift = new THREE.Vector2(); this.shiftTarget = new THREE.Vector2();

    const controls = new OrbitControls(this.camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.rotateSpeed = 0.6;
    controls.zoomSpeed = 0.8;
    controls.minDistance = 0.01;
    controls.maxDistance = 30;
    controls.addEventListener('start', () => { if (this.mode === 'cine') this._enterFree(); });
    this.controls = controls;

    this.resize();
  }

  // ------------------------------------------------------------ static scene

  _makeStars() {
    const rnd = mulberry32(20240613), N = 3600;
    const pos = new Float32Array(N * 3), col = new Float32Array(N * 3);
    for (let i = 0; i < N; i++) {
      const u = rnd() * 2 - 1, th = rnd() * Math.PI * 2, s = Math.sqrt(1 - u * u);
      pos[3 * i] = 60 * s * Math.cos(th); pos[3 * i + 1] = 60 * u; pos[3 * i + 2] = 60 * s * Math.sin(th);
      const b = 0.18 + 0.82 * Math.pow(rnd(), 3), tint = rnd();
      col[3 * i] = b * (0.82 + 0.18 * tint); col[3 * i + 1] = b * 0.9; col[3 * i + 2] = b * (1.0 - 0.15 * tint);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geo.setAttribute('color', new THREE.BufferAttribute(col, 3));
    const pts = new THREE.Points(geo, new THREE.PointsMaterial({ size: 1.5, sizeAttenuation: false, vertexColors: true, transparent: true, opacity: 0.9, depthWrite: false }));
    pts.frustumCulled = false;
    this.scene.add(pts);
  }

  _makeEarth() {
    this.uSun = { value: new THREE.Vector3(1, 0.3, 0.2).normalize() };
    const earth = new THREE.Mesh(
      new THREE.SphereGeometry(1, 128, 96),
      new THREE.ShaderMaterial({
        uniforms: { uSun: this.uSun },
        vertexShader: `
          varying vec3 vN; varying vec3 vV; varying vec3 vW;
          void main() {
            vec4 mv = modelViewMatrix * vec4(position, 1.0);
            vN = normalize(normalMatrix * normal);
            vV = normalize(-mv.xyz);
            vW = normalize(position);
            gl_Position = projectionMatrix * mv;
          }`,
        fragmentShader: `
          uniform vec3 uSun;
          varying vec3 vN; varying vec3 vV; varying vec3 vW;
          void main() {
            float f = pow(1.0 - max(dot(normalize(vN), normalize(vV)), 0.0), 3.0);
            float d = dot(normalize(vW), uSun) * 0.5 + 0.5;
            vec3 base = mix(vec3(0.012, 0.020, 0.043), vec3(0.030, 0.062, 0.125), d * d);
            vec3 col = base + vec3(0.13, 0.36, 0.70) * f * 0.5;
            gl_FragColor = vec4(col, 1.0);
          }`,
      }),
    );
    this.scene.add(earth);

    // Atmosphere: additive back-side shell, brightest at the limb.
    const atmo = new THREE.Mesh(
      new THREE.SphereGeometry(1.07, 96, 64),
      new THREE.ShaderMaterial({
        vertexShader: `
          varying vec3 vN; varying vec3 vV;
          void main() {
            vec4 mv = modelViewMatrix * vec4(position, 1.0);
            vN = normalize(normalMatrix * normal);
            vV = normalize(-mv.xyz);
            gl_Position = projectionMatrix * mv;
          }`,
        fragmentShader: `
          varying vec3 vN; varying vec3 vV;
          void main() {
            float d = -dot(normalize(vN), normalize(vV));
            float i = smoothstep(0.0, 0.36, d) * (1.0 - smoothstep(0.36, 0.8, d));
            i = pow(i, 2.0);
            gl_FragColor = vec4(vec3(0.22, 0.52, 1.0) * i * 0.85, 1.0);
          }`,
        side: THREE.BackSide, blending: THREE.AdditiveBlending, transparent: true, depthWrite: false,
      }),
    );
    this.scene.add(atmo);
  }

  _makeGraticule() {
    const pts = [];
    const r = R_COAST - 0.0002;
    const push = (la0, lo0, la1, lo1) => {
      llToVec(la0, lo0, _a, r); llToVec(la1, lo1, _b, r);
      pts.push(_a.x, _a.y, _a.z, _b.x, _b.y, _b.z);
    };
    for (let lon = -180; lon < 180; lon += 10) for (let lat = -80; lat < 80; lat += 2) push(lat, lon, lat + 2, lon);
    for (let lat = -80; lat <= 80; lat += 10) for (let lon = -180; lon < 180; lon += 2) push(lat, lon, lat, lon + 2);
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(pts), 3));
    const lines = new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: 0x4d76b8, transparent: true, opacity: 0.13, depthWrite: false }));
    this.scene.add(lines);
  }

  setCoastlines(json) {
    if (!json || !Array.isArray(json.lines)) return;
    let segs = 0;
    for (const l of json.lines) if (Array.isArray(l) && l.length >= 4) segs += (l.length >> 1) - 1;
    if (!segs) return;
    const pos = new Float32Array(segs * 6);
    let o = 0;
    for (const l of json.lines) {
      if (!Array.isArray(l) || l.length < 4) continue;
      const n = l.length >> 1;
      for (let i = 0; i < n - 1; i++) {
        const lo0 = l[2 * i], la0 = l[2 * i + 1], lo1 = l[2 * i + 2], la1 = l[2 * i + 3];
        if (!isNum(lo0) || !isNum(la0) || !isNum(lo1) || !isNum(la1)) continue;
        llToVec(la0, lo0, _a, R_COAST); llToVec(la1, lo1, _b, R_COAST);
        pos[o++] = _a.x; pos[o++] = _a.y; pos[o++] = _a.z;
        pos[o++] = _b.x; pos[o++] = _b.y; pos[o++] = _b.z;
      }
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos.subarray(0, o), 3));
    if (this.coast) { this.scene.remove(this.coast); this.coast.geometry.dispose(); this.coast.material.dispose(); }
    this.coast = new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: 0x86c4e2, transparent: true, opacity: 0.5, depthWrite: false }));
    this.scene.add(this.coast);
  }

  _makeSite() {
    const mk = () => {
      const m = new THREE.Mesh(
        new THREE.RingGeometry(0.88, 1, 64),
        new THREE.MeshBasicMaterial({ color: 0xbfe6ff, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false, blending: THREE.AdditiveBlending }),
      );
      m.visible = false;
      this.scene.add(m);
      return m;
    };
    this.ring1 = mk(); this.ring2 = mk();
    this.siteDot = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.texGlow, color: 0xcfeaff, transparent: true, depthTest: false, depthWrite: false, sizeAttenuation: false, blending: THREE.AdditiveBlending }));
    this.siteDot.scale.setScalar(0.022);
    this.siteDot.visible = false;
    this.siteDot.renderOrder = 4;
    this.scene.add(this.siteDot);
    this.sitePos = new THREE.Vector3(1, 0, 0);
  }

  // ------------------------------------------------------------ flight data

  _clearFlight() {
    const g = this.flightGroup;
    for (let i = g.children.length - 1; i >= 0; i--) {
      const o = g.children[i];
      g.remove(o);
      if (o.geometry) o.geometry.dispose();
      if (o.material) o.material.dispose();
    }
    for (const em of this.ems) em.el.remove();
    this.tvs = []; this.ems = [];
  }

  setFlight(F) {
    this._clearFlight();
    this.F = F;
    llToVec(F.site.lat, F.site.lon, this.siteDir);
    this.az = (isNum(F.azimuth) ? F.azimuth : 90) * DEG;
    this.sitePos.copy(this.siteDir).multiplyScalar(1.0014);
    for (const r of [this.ring1, this.ring2]) {
      r.position.copy(this.sitePos);
      r.quaternion.setFromUnitVectors(Z_AXIS, this.siteDir);
      r.visible = true;
    }
    this.siteDot.position.copy(this.sitePos);
    _e.crossVectors(Y_AXIS, this.siteDir);
    if (_e.lengthSq() < 1e-8) _e.set(0, 0, -1);
    _e.normalize();
    this.uSun.value.copy(this.siteDir).multiplyScalar(0.8).addScaledVector(_e, 0.55).addScaledVector(Y_AXIS, 0.2).normalize();
    this.lastP.copy(this.siteDir);

    this.tvs = F.vehicles.map((v) => this._makeTV(v));
    for (const ev of F.events) {
      if (ev.key === 'liftoff') continue;
      const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.texDiamond, color: ev.color, transparent: true, opacity: 0.3, depthTest: false, depthWrite: false, sizeAttenuation: false }));
      sprite.scale.setScalar(ev.quiet ? 0.011 : 0.016);
      sprite.renderOrder = 5;
      this.flightGroup.add(sprite);
      const el = document.createElement('div');
      el.className = 'evl';
      el.style.setProperty('--c', ev.color);
      const inner = document.createElement('div');
      inner.className = 'evl-in';
      const b = document.createElement('b');
      b.textContent = ev.title;
      inner.appendChild(b);
      if (ev.valueText) { const sp = document.createElement('span'); sp.textContent = ev.valueText; inner.appendChild(sp); }
      el.appendChild(inner);
      this.labelLayer.appendChild(el);
      this.ems.push({ ev, sprite, el, pos: new THREE.Vector3(), ok: false, on: false, offWall: -10 });
    }
    this._rebuild();
    this._snap = true;
  }

  _makeTV(v) {
    const n = v.n, d = v.d;
    const lat = Array.isArray(d.lat) ? d.lat : [], lon = Array.isArray(d.lon) ? d.lon : [];
    const altA = Array.isArray(d.alt_km) ? d.alt_km : [], st = Array.isArray(d.alt_status) ? d.alt_status : [];
    const dirs = new Float32Array(n * 3), alt = new Float32Array(n), arc = new Float32Array(n), model = new Uint8Array(n);
    let lastAlt = 0, acc = 0, havePrev = false;
    for (let i = 0; i < n; i++) {
      if (isNum(lat[i]) && isNum(lon[i])) {
        llToVec(lat[i], lon[i], _a);
        dirs[3 * i] = _a.x; dirs[3 * i + 1] = _a.y; dirs[3 * i + 2] = _a.z;
        if (havePrev) acc += _b.distanceTo(_a);
        _b.copy(_a); havePrev = true;
      } else {
        dirs[3 * i] = dirs[3 * i + 1] = dirs[3 * i + 2] = NaN;
      }
      arc[i] = acc;
      if (isNum(altA[i])) lastAlt = Math.max(0, altA[i]);
      alt[i] = lastAlt;
      model[i] = st[i] === 'model' ? 1 : 0;
    }
    const segs = Math.max(1, n - 1);
    const colV = hexVec(v.color);
    const lineGeo = () => {
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(segs * 6), 3));
      return g;
    };
    const tv = { v, n, dirs, alt, arc, model, P: new Float32Array(n * 3), pos: new THREE.Vector3(), valid: false };
    const f0 = v.fidx(v.showFrom);
    tv.i0 = f0 > 0 ? Math.floor(f0) : 0;

    tv.full = new THREE.LineSegments(lineGeo(), new THREE.LineBasicMaterial({ color: v.color, transparent: true, opacity: 0.3, depthWrite: false }));
    tv.ground = new THREE.LineSegments(lineGeo(), new THREE.LineBasicMaterial({ color: v.color, transparent: true, opacity: 0.2, depthWrite: false }));
    tv.flown = makeRibbon(segs, colV, 5, this.shared);
    tv.trail = makeRibbon(TRAIL_N, colV, 9, this.shared);
    const dg = new THREE.BufferGeometry();
    dg.setAttribute('position', new THREE.BufferAttribute(new Float32Array(6), 3));
    tv.drop = new THREE.Line(dg, new THREE.LineBasicMaterial({ color: v.color, transparent: true, opacity: 0.45, depthWrite: false }));
    const sm = (color, op) => new THREE.SpriteMaterial({ map: this.texGlow, color, opacity: op, transparent: true, depthTest: false, depthWrite: false, sizeAttenuation: false, blending: THREE.AdditiveBlending });
    tv.glow = new THREE.Sprite(sm(v.color, 1));
    tv.core = new THREE.Sprite(sm(0xffffff, 1));
    tv.glow.renderOrder = 6; tv.core.renderOrder = 7;
    tv.core.scale.setScalar(0.02);
    for (const o of [tv.ground, tv.full, tv.flown.mesh, tv.trail.mesh, tv.drop, tv.glow, tv.core]) {
      o.frustumCulled = false;
      this.flightGroup.add(o);
    }
    tv.flown.geo.setDrawRange(0, 0);
    return tv;
  }

  // Recompute all altitude-dependent geometry (called on flight load and exaggeration change).
  _rebuild() {
    const k = this.exag / R_KM;
    for (const tv of this.tvs) {
      const { n, dirs, alt, arc, model, P } = tv;
      for (let i = 0; i < n; i++) {
        const r = 1 + alt[i] * k;
        P[3 * i] = dirs[3 * i] * r; P[3 * i + 1] = dirs[3 * i + 1] * r; P[3 * i + 2] = dirs[3 * i + 2] * r;
      }
      const fp = tv.full.geometry.attributes.position.array;
      const gp = tv.ground.geometry.attributes.position.array;
      for (let i = 0; i < n - 1; i++) {
        const a = 3 * i, b = a + 3, o = 6 * i;
        const ok = P[a] === P[a] && P[b] === P[b];
        const isModel = model[i] || model[i + 1];
        const dashOn = !isModel || Math.floor(arc[i] / DASH) % 2 === 0;
        if (ok) {
          gp[o] = dirs[a] * R_GROUND; gp[o + 1] = dirs[a + 1] * R_GROUND; gp[o + 2] = dirs[a + 2] * R_GROUND;
          gp[o + 3] = dirs[b] * R_GROUND; gp[o + 4] = dirs[b + 1] * R_GROUND; gp[o + 5] = dirs[b + 2] * R_GROUND;
        } else {
          gp[o] = gp[o + 1] = gp[o + 2] = gp[o + 3] = gp[o + 4] = gp[o + 5] = 0;
        }
        if (ok && dashOn) {
          fp[o] = P[a]; fp[o + 1] = P[a + 1]; fp[o + 2] = P[a + 2];
          fp[o + 3] = P[b]; fp[o + 4] = P[b + 1]; fp[o + 5] = P[b + 2];
          const al = isModel ? 0.55 : 1;
          tv.flown.set(i, P[a], P[a + 1], P[a + 2], P[b], P[b + 1], P[b + 2], al, al);
        } else {
          fp[o] = fp[o + 1] = fp[o + 2] = fp[o + 3] = fp[o + 4] = fp[o + 5] = 0;
          tv.flown.set(i, 0, 0, 0, 0, 0, 0, 0, 0);
        }
      }
      tv.full.geometry.attributes.position.needsUpdate = true;
      tv.ground.geometry.attributes.position.needsUpdate = true;
      tv.flown.commit();
    }
    for (const em of this.ems) {
      em.ok = false;
      const own = this.tvs.find((tv) => tv.v === em.ev.veh);
      const cands = own ? [own, ...this.tvs.filter((tv) => tv !== own)] : this.tvs;
      for (const tv of cands) {
        if (this._posAt(tv, em.ev.t, em.pos)) { em.ok = true; break; }
      }
      em.sprite.position.copy(em.pos);
      em.sprite.visible = em.ok;
    }
  }

  _posAt(tv, t, out) {
    const f = tv.v.fidx(t);
    if (f < 0) return false;
    const n = tv.n, P = tv.P;
    let i = Math.floor(f);
    if (i > n - 1) i = n - 1;
    const j = Math.min(i + 1, n - 1), u = f - i;
    const ax = P[3 * i];
    if (ax !== ax) return false;
    const bx = P[3 * j];
    if (bx !== bx || u <= 0) { out.set(ax, P[3 * i + 1], P[3 * i + 2]); return true; }
    out.set(ax + (bx - ax) * u, P[3 * i + 1] + (P[3 * j + 1] - P[3 * i + 1]) * u, P[3 * i + 2] + (P[3 * j + 2] - P[3 * i + 2]) * u);
    return true;
  }

  // ------------------------------------------------------------ public controls

  setExag(x) {
    if (!isNum(x) || x <= 0) return;
    this.exag = x;
    if (this.F) this._rebuild();
  }

  setMode(m) {
    if (m === 'cine') {
      if (this.mode === 'cine') return;
      this.fromPos.copy(this.camera.position);
      this.fromLook.copy(this.controls.target);
      this.fromUp.copy(this.camera.up);
      this.ret = 0;
      this.mode = 'cine';
      if (this.onMode) this.onMode('cine');
    } else if (this.mode === 'cine') {
      this._enterFree();
    }
  }

  _enterFree() {
    this.mode = 'free';
    const c = this.controls;
    c.target.copy(this.sTgt);
    if (c._quat && c._quatInverse) {
      // keep the current local "up" as the orbit axis so there is no roll jump
      c._quat.setFromUnitVectors(this.camera.up, Y_AXIS);
      c._quatInverse.copy(c._quat).invert();
    } else {
      this.camera.up.set(0, 1, 0);
    }
    if (this.onMode) this.onMode('free');
  }

  kick() { this.kickV = 1; }
  snapCamera() { this._snap = true; }
  setViewShift(x, y) { this.shiftTarget.set(x || 0, y || 0); }

  resize() {
    const w = Math.max(1, this.container.clientWidth), h = Math.max(1, this.container.clientHeight);
    const pr = Math.min(window.devicePixelRatio || 1, 2);
    this.w = w; this.h = h;
    this.renderer.setPixelRatio(pr);
    this.renderer.setSize(w, h, false);
    this.shared.pr.value = pr;
    this.shared.res.value.set(w * pr * 0.5, h * pr * 0.5);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
  }

  // ------------------------------------------------------------ per frame

  _updateTrail(tv, t) {
    const rb = tv.trail, from = tv.v.showFrom;
    let have = tv.valid;
    if (have) _a.copy(tv.pos);
    for (let k = 0; k < TRAIL_N; k++) {
      const tb = Math.max(t - (k + 1), from);
      const okB = have && this._posAt(tv, tb, _b);
      if (have && okB) {
        const a0 = Math.pow(1 - k / TRAIL_N, 1.6), a1 = Math.pow(1 - (k + 1) / TRAIL_N, 1.6);
        rb.set(k, _a.x, _a.y, _a.z, _b.x, _b.y, _b.z, a0, a1);
      } else {
        rb.set(k, 0, 0, 0, 0, 0, 0, 0, 0);
      }
      if (okB) _a.copy(_b);
      have = okB;
    }
    rb.commit();
  }

  _cine(s, active) {
    const dt = s.dt;
    if (active && active.valid) this.lastP.copy(active.pos);
    const p = _p.copy(this.lastP);
    const r = Math.max(1e-6, p.length());
    _dir.copy(p).divideScalar(r);
    const hA = Math.max(0, r - 1);

    let sep = 0, other = null;
    for (const tv of this.tvs) {
      if (tv === active || !tv.valid) continue;
      const d = tv.pos.distanceTo(p);
      if (d > sep) { sep = d; other = tv; }
    }
    const ang = Math.acos(clamp(_dir.dot(this.siteDir), -1, 1));
    const ext = Math.max(0.016, hA * 1.5, Math.min(sep, 0.45) * 1.15, Math.min(ang, 0.9) * 0.85);
    const dist = 0.02 + ext * 2.3;

    _tgt.copy(_dir).multiplyScalar(1 + hA * 0.5);
    if (other) _tgt.lerp(other.pos, 0.3 * (1 - smooth(0.25, 0.45, sep)));

    // forward: launch azimuth near the pad, "away from the site" further downrange
    _e.crossVectors(Y_AXIS, _dir);
    if (_e.lengthSq() < 1e-8) _e.set(0, 0, -1);
    _e.normalize();
    _n.crossVectors(_dir, _e);
    _fw.copy(_n).multiplyScalar(Math.cos(this.az)).addScaledVector(_e, Math.sin(this.az));
    _t.copy(_dir).multiplyScalar(_dir.dot(this.siteDir)).sub(this.siteDir);
    const tl = _t.length();
    if (tl > 1e-6) {
      _t.divideScalar(tl);
      _fw.lerp(_t, smooth(0.002, 0.03, ang));
      if (_fw.lengthSq() < 1e-8) _fw.copy(_t);
      _fw.normalize();
    }

    const snap = this._snap;
    if (snap) {
      this.sTgt.copy(_tgt); this.sFwd.copy(_fw); this.sDist = dist;
    } else {
      this.sTgt.lerp(_tgt, 1 - Math.exp(-dt * 5));
      this.sFwd.lerp(_fw, 1 - Math.exp(-dt * 1.5));
      if (this.sFwd.lengthSq() < 1e-8) this.sFwd.copy(_fw);
      

TASK: write the complete viewer/globe.js only (class Globe).
