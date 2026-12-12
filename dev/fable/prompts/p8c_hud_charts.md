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

TASK: write viewer/hud.js (class Hud and the exported helpers isNum, clamp, fmtInt, niceCeil) and viewer/charts.js (class Charts) only. globe.js is being written separately.
