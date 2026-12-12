You wrote the Flight Replay web viewer (sources below, as currently on disk). I served it and drove it in headless Chrome at 1920x1080 and 1280x720: it loads with no console errors and already looks very good. Attached are 4 screenshots (downscaled to 1280 wide): (1) Falcon 9 Starlink at SECO T+8:50, (2) Starship Flight 15 at T+6:40, (3) Starship Flight 15 at T-3 s, (4) Falcon 9 NROL-136 at T+3:20 in a 1280x720 window. Fix these defects and make these refinements, then return COMPLETE replacement files only for the files you change, each as a block starting with `=== FILE: viewer/<name> ===` followed by one fenced code block, then at most 8 lines of notes. Keep all ids, the window.__fr API and URL parameters working. ASCII only. Be economical with deliberation; write the code directly.

1. Jagged upper-stage path (screenshot 1): the overlay altitude is integer km above 100 km, and with the x6 altitude exaggeration the 1 km steps make a zigzag. For RENDERING ONLY (path lines, marker, trail, drop line, event markers), use a smoothed altitude: a centred moving average over 9 s (or a cubic smoothing) applied within each contiguous non-null run, so steps disappear; numeric readouts and charts keep the raw values.
2. Modelled altitude spans (screenshot 2) currently render as widely spaced dashes that look like a broken line at this zoom. Render them as a continuous line with about 45 percent of the normal opacity plus a fine screen-space dot pattern (or a soft dashed pattern with dash length in screen pixels, about 6 px on, 6 px off), so it reads as "estimated", never as "broken".
3. In screenshot 4 the legend line reads "ALTITUDE x6 (exaggerated for visibility)'" with a stray apostrophe-like glyph at the end; find and remove it.
4. Cinematic framing near the end of the flight (screenshot 1) cuts off the early ascent and the launch site. Over the last part of a flight (after the upper stage passes about 60 percent of its final downrange, or after SECO) slowly pull back so the whole flown path from the launch site to the vehicle is in frame, with the vehicle still prominent. During the first 30 s keep the dramatic close shot but limit the bright atmosphere band (screenshot 3): reduce the fresnel atmosphere intensity when the camera is close to the surface so the top of the frame is not a flat bright blue band.
5. End card: in ?ui=clean mode the end card covers the trajectory; position it in the top-left area under the title (or make it compact) so the full path stays visible, and fade it in over 0.8 s.
6. Add a subtle intro for screen recordings: when ?intro=1, start with the camera high above the launch region and descend to the cinematic launch shot over the first 2.5 s of wall time while a small centred title card "FLIGHT REPLAY" with the flight title fades in and out. Without intro=1 behave as now.
7. In ?ui=clean mode keep the timeline bar with its event labels but hide the play/speed buttons, the flight selector, and the CINEMATIC/CHARTS/? buttons.
8. Speed gauge readouts: format with thousands separators consistently (some show 1,604, check all), and the clock must never jitter in width (tabular digits, fixed width container).
9. Make playback deterministic for recording: all animation (camera smoothing, pulses, toasts, intro) must derive from the elapsed time passed to the frame loop from requestAnimationFrame timestamps (no Date.now or performance.now reads outside the loop), so a faked clock produces identical frames.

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

=== FILE: viewer/globe.js ===
```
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
    this._shiftInit = false;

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
      if (o.geometry && !o.isSprite) o.geometry.dispose();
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
    const tv = { v, n, segs, dirs, alt, arc, model, P: new Float32Array(n * 3), pos: new THREE.Vector3(), valid: false };
    const f0 = v.fidx(v.showFrom);
    tv.i0 = f0 > 0 ? Math.min(segs, Math.floor(f0)) : 0;

    tv.full = new THREE.LineSegments(lineGeo(), new THREE.LineBasicMaterial({ color: v.color, transparent: true, opacity: 0.3, depthWrite: false }));
    tv.ground = new THREE.LineSegments(lineGeo(), new THREE.LineBasicMaterial({ color: v.color, transparent: true, opacity: 0.2, depthWrite: false }));
    tv.full.geometry.setDrawRange(tv.i0 * 2, (segs - tv.i0) * 2);
    tv.ground.geometry.setDrawRange(tv.i0 * 2, (segs - tv.i0) * 2);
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
      this._snap = true;
      this.mode = 'cine';
      if (this.onMode) this.onMode('cine');
    } else if (this.mode === 'cine') {
      this._enterFree();
    }
  }

  _enterFree() {
    this.mode = 'free';
    this.ret = 1;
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
    this._applyShift();
  }

  _applyShift() {
    const sx = Math.round(this.shift.x), sy = Math.round(this.shift.y);
    if (sx === 0 && sy === 0) this.camera.clearViewOffset();
    else this.camera.setViewOffset(this.w, this.h, sx, sy, this.w, this.h);
    this.camera.updateProjectionMatrix();
    this._sx = sx; this._sy = sy;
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

    if (this._snap) {
      this.sTgt.copy(_tgt); this.sFwd.copy(_fw); this.sDist = dist;
      this._snap = false;
    } else {
      this.sTgt.lerp(_tgt, 1 - Math.exp(-dt * 5));
      this.sFwd.lerp(_fw, 1 - Math.exp(-dt * 1.5));
      if (this.sFwd.lengthSq() < 1e-8) this.sFwd.copy(_fw);
      this.sFwd.normalize();
      this.sDist += (dist - this.sDist) * (1 - Math.exp(-dt * 1.4));
    }

    // camera frame around the smoothed target
    _up.copy(this.sTgt).normalize();
    _f.copy(this.sFwd).addScaledVector(_up, -this.sFwd.dot(_up));
    if (_f.lengthSq() < 1e-8) _f.copy(_e);
    _f.normalize();
    _r.crossVectors(_f, _up).normalize();

    this.kickV = Math.max(0, this.kickV - dt / 1.4);
    const bump = Math.sin(Math.PI * this.kickV);
    const d = this.sDist * (1 - 0.09 * bump * bump);
    const th = 0.62 + 0.32 * Math.sin(s.wall * 0.07);
    const el = 0.3 + 0.26 * smooth(0.05, 1.2, this.sDist);
    const ce = Math.cos(el);
    _c.copy(this.sTgt)
      .addScaledVector(_f, -d * Math.cos(th) * ce)
      .addScaledVector(_r, d * Math.sin(th) * ce)
      .addScaledVector(_up, d * Math.sin(el));
    if (_c.length() < 1.003) _c.setLength(1.003);
    this.sCam.copy(_c);
    this.sUp.copy(_up);

    const cam = this.camera;
    if (this.ret < 1) {
      this.ret = Math.min(1, this.ret + dt / 1.3);
      const e = this.ret * this.ret * (3 - 2 * this.ret);
      cam.position.copy(this.fromPos).lerp(_c, e);
      _look.copy(this.fromLook).lerp(this.sTgt, e);
      _v.copy(this.fromUp).lerp(_up, e);
      if (_v.lengthSq() < 1e-8) _v.copy(_up);
      cam.up.copy(_v.normalize());
      if (cam.position.length() < 1.003) cam.position.setLength(1.003);
    } else {
      cam.position.copy(_c);
      cam.up.copy(_up);
      _look.copy(this.sTgt);
    }
    cam.lookAt(_look);
  }

  update(s) {
    if (!this.F) return;
    const t = s.t, dt = s.dt, wall = s.wall, cam = this.camera;

    // view shift (keeps the subject clear of the charts panel and the deck)
    if (!this._shiftInit) { this.shift.copy(this.shiftTarget); this._shiftInit = true; }
    else this.shift.lerp(this.shiftTarget, 1 - Math.exp(-dt * 4));
    if (Math.round(this.shift.x) !== this._sx || Math.round(this.shift.y) !== this._sy) this._applyShift();

    // vehicles
    let active = null;
    for (const tv of this.tvs) {
      const v = tv.v;
      const shown = t >= v.showFrom - 1e-6;
      tv.valid = shown && this._posAt(tv, t, tv.pos);
      if (s.active && s.active === v) active = tv;

      let cnt = 0;
      if (shown) {
        const f = v.fidx(t);
        const iEnd = f < 0 ? (t > v.t1 ? tv.segs : 0) : Math.min(tv.segs, Math.floor(f));
        cnt = Math.max(0, iEnd - tv.i0);
      }
      tv.flown.geo.setDrawRange(tv.i0 * 6, cnt * 6);

      tv.trail.mesh.visible = tv.valid;
      tv.drop.visible = tv.valid;
      tv.glow.visible = tv.valid;
      tv.core.visible = tv.valid;
      if (tv.valid) {
        this._updateTrail(tv, t);
        const dp = tv.drop.geometry.attributes.position.array;
        const rl = Math.max(1e-6, tv.pos.length()), g = R_GROUND / rl;
        dp[0] = tv.pos.x; dp[1] = tv.pos.y; dp[2] = tv.pos.z;
        dp[3] = tv.pos.x * g; dp[4] = tv.pos.y * g; dp[5] = tv.pos.z * g;
        tv.drop.geometry.attributes.position.needsUpdate = true;
        tv.glow.position.copy(tv.pos);
        tv.core.position.copy(tv.pos);
      }
    }
    if (!active) active = this.tvs.find((tv) => tv.valid) || null;
    for (const tv of this.tvs) {
      if (!tv.valid) continue;
      const isA = tv === active;
      const pulse = 1 + 0.08 * Math.sin(wall * 5.0 + (isA ? 0 : 1.7));
      tv.glow.scale.setScalar((isA ? 0.085 : 0.06) * pulse);
      tv.core.scale.setScalar(isA ? 0.022 : 0.017);
      tv.glow.material.opacity = isA ? 1 : 0.8;
    }

    // camera
    if (this.mode === 'cine') {
      this._cine(s, active);
    } else {
      if (active && active.valid) this.lastP.copy(active.pos);
      this.controls.update();
      if (cam.position.length() < 1.003) cam.position.setLength(1.003);
    }
    cam.updateMatrixWorld();

    // launch site
    const cd = cam.position.distanceTo(this.sitePos);
    const base = clamp(cd * 0.035, 0.0012, 0.06);
    const ph1 = (wall * 0.45) % 1, ph2 = (wall * 0.45 + 0.5) % 1;
    this.ring1.scale.setScalar(base * (0.25 + ph1));
    this.ring1.material.opacity = 0.75 * (1 - ph1) * (1 - ph1);
    this.ring2.scale.setScalar(base * (0.25 + ph2));
    this.ring2.material.opacity = 0.75 * (1 - ph2) * (1 - ph2);
    this.siteDot.visible = !occluded(cam.position, this.sitePos);

    // event markers and labels
    const win = Math.max(5, (s.playing ? s.speed : 1) * 1.6);
    const w = this.w, h = this.h;
    for (const em of this.ems) {
      if (!em.ok) { if (em.on) { em.on = false; em.el.classList.remove('on'); } continue; }
      const past = t >= em.ev.t;
      const hid = occluded(cam.position, em.pos);
      const near = Math.abs(t - em.ev.t) <= win;
      em.sprite.visible = !hid;
      em.sprite.material.opacity = past ? (near ? 1 : 0.8) : 0.3;
      _v.copy(em.pos).project(cam);
      const inView = _v.z > -1 && _v.z < 1 && Math.abs(_v.x) < 1.1 && Math.abs(_v.y) < 1.1;
      const on = near && !hid && inView && !em.ev.quiet;
      if (on || em.on) {
        const x = (_v.x * 0.5 + 0.5) * w, y = (-_v.y * 0.5 + 0.5) * h;
        if (isFinite(x) && isFinite(y)) em.el.style.transform = 'translate(' + x.toFixed(1) + 'px,' + y.toFixed(1) + 'px)';
      }
      if (on !== em.on) { em.on = on; em.el.classList.toggle('on', on); }
    }

    this.renderer.render(this.scene, cam);
  }
}

```

=== FILE: viewer/hud.js ===
```
// flightreplay viewer - HUD: title block, gauges, clock, toasts, timeline, end card, info panel.

export const isNum = (x) => typeof x === 'number' && isFinite(x);
export const clamp = (x, a, b) => (x < a ? a : x > b ? b : x);

export function fmtInt(x) {
  if (!isNum(x)) return '--';
  const r = Math.round(x);
  const s = String(Math.abs(r)).replace(/\B(?=(\d{3})+$)/g, ',');
  return (r < 0 ? '-' : '') + s;
}

export function niceCeil(x) {
  if (!isNum(x) || x <= 0) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(x)));
  const m = x / p;
  const steps = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10];
  for (const s of steps) if (m <= s + 1e-9) return s * p;
  return 10 * p;
}

const $ = (id) => document.getElementById(id);
const pad2 = (n) => (n < 10 ? '0' : '') + n;

function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function fmtClock(t, long) {
  const neg = t < 0;
  const s = neg ? Math.ceil(-t) : Math.floor(t);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), ss = s % 60;
  const body = (long || h > 0) ? pad2(h) + ':' + pad2(m) + ':' + pad2(ss) : pad2(m) + ':' + pad2(ss);
  return 'T' + (neg && s > 0 ? '-' : '+') + body;
}

const PROVENANCE = 'Telemetry read from the SpaceX webcast overlay by flightreplay. Speed is Earth-relative; ' +
  'downrange and ground track are approximate (fixed launch azimuth, spherical Earth). No webcast footage is included.';

const GR = 44, GC = 2 * Math.PI * GR, GL = GC * 0.75;
const G_MAX = 6;
const FLAG_LEVELS = [12, 24, 36, 48];

function gaugeHTML(label, unit, tag) {
  const r2 = 36.5, c2 = 2 * Math.PI * r2, l2 = c2 * 0.75, n = 12, step = l2 / n;
  let da = '';
  for (let i = 0; i < n; i++) da += '0.8 ' + (step - 0.8).toFixed(3) + ' ';
  da += '0.8 ' + c2.toFixed(1);
  const full = GL.toFixed(2) + ' ' + GC.toFixed(2);
  return '<div class="gauge"><svg viewBox="0 0 100 100" aria-hidden="true"><g transform="rotate(135 50 50)">' +
    '<circle class="g-ticks" cx="50" cy="50" r="' + r2 + '" stroke-dasharray="' + da + '" stroke-dashoffset="0.4"/>' +
    '<circle class="g-track" cx="50" cy="50" r="' + GR + '" stroke-dasharray="' + full + '"/>' +
    '<circle class="g-glow" cx="50" cy="50" r="' + GR + '" stroke-dasharray="0 ' + GC.toFixed(2) + '"/>' +
    '<circle class="g-val" cx="50" cy="50" r="' + GR + '" stroke-dasharray="0 ' + GC.toFixed(2) + '"/>' +
    '</g></svg><div class="g-read"><span class="g-label">' + label + '</span><span class="g-num">--</span>' +
    '<span class="g-unit">' + unit + '</span>' + (tag ? '<span class="g-tag">MODEL</span>' : '') + '</div></div>';
}

function gmeterHTML() {
  return '<div class="gmeter"><span class="gm-title">G</span><div class="gm-body">' +
    '<div class="gm-scale"><span>6</span><span>4</span><span>2</span><span>0</span></div>' +
    '<div class="gm-bar"><div class="gm-fill"></div><div class="gm-ovl"></div></div></div>' +
    '<span class="gm-num">--</span></div>';
}

function gaugeRefs(el) {
  return {
    el, num: el.querySelector('.g-num'), val: el.querySelector('.g-val'), glow: el.querySelector('.g-glow'),
    txt: null, da: null, vis: null, model: false,
  };
}

function setGauge(g, value, max, text) {
  const txt = value == null ? '--' : text;
  if (g.txt !== txt) { g.num.textContent = txt; g.txt = txt; }
  const frac = value == null ? 0 : clamp(value / max, 0, 1);
  const da = (GL * frac).toFixed(1);
  if (g.da !== da) {
    const s = da + ' ' + GC.toFixed(2);
    g.val.setAttribute('stroke-dasharray', s);
    g.glow.setAttribute('stroke-dasharray', s);
    g.da = da;
  }
  const vis = value != null && frac > 0.002;
  if (g.vis !== vis) {
    g.val.style.visibility = g.glow.style.visibility = vis ? 'visible' : 'hidden';
    g.vis = vis;
  }
}

export class Hud {
  constructor(cb, opts) {
    this.cb = cb || {};
    this.opts = opts || {};
    this.F = null;
    this.panels = [];
    this.flags = [];
    this.exag = 6;
    this.cache = {};
    this.toastTimers = [];

    const speeds = this.opts.speeds || [1, 5, 10, 20, 50];
    const seg = $('speeds');
    seg.innerHTML = '';
    this.speedBtns = speeds.map((s) => {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'btn'; b.textContent = s + 'x';
      b.title = 'Playback speed ' + s + 'x';
      b.addEventListener('click', () => this.cb.onSpeed && this.cb.onSpeed(s));
      seg.appendChild(b);
      return { s, b };
    });

    $('btn-play').addEventListener('click', () => this.cb.onPlayPause && this.cb.onPlayPause());
    $('btn-restart').addEventListener('click', () => this.cb.onRestart && this.cb.onRestart());
    $('btn-cine').addEventListener('click', () => this.cb.onCinematic && this.cb.onCinematic());
    $('btn-charts').addEventListener('click', () => this.cb.onCharts && this.cb.onCharts());
    $('btn-info').addEventListener('click', () => this.showInfo());
    $('info-close').addEventListener('click', () => this.showInfo(false));
    $('info').addEventListener('click', (e) => { if (e.target === $('info')) this.showInfo(false); });
    $('flight-select').addEventListener('change', (e) => {
      const v = e.target.value;
      e.target.blur();
      if (this.cb.onFlight) this.cb.onFlight(v);
    });
    $('endcard').addEventListener('click', (e) => {
      const b = e.target && e.target.closest ? e.target.closest('[data-act="replay"]') : null;
      if (b && this.cb.onRestart) this.cb.onRestart();
    });

    this._bindTimeline();
  }

  _bindTimeline() {
    const tl = $('tl'), track = $('tl-track');
    let active = false;
    const tAt = (e) => {
      const F = this.F;
      const r = track.getBoundingClientRect();
      const f = r.width > 0 ? clamp((e.clientX - r.left) / r.width, 0, 1) : 0;
      return F.tStart + f * (F.tEnd - F.tStart);
    };
    tl.addEventListener('pointerdown', (e) => {
      if (!this.F || (e.button != null && e.button > 0)) return;
      active = true;
      tl.classList.add('scrub');
      try { tl.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
      if (this.cb.onScrub) this.cb.onScrub(true);
      if (this.cb.onSeek) this.cb.onSeek(tAt(e));
      e.preventDefault();
    });
    tl.addEventListener('pointermove', (e) => {
      if (!active || !this.F) return;
      if (this.cb.onSeek) this.cb.onSeek(tAt(e));
    });
    const end = (e) => {
      if (!active) return;
      active = false;
      tl.classList.remove('scrub');
      try { tl.releasePointerCapture(e.pointerId); } catch (err) { /* ignore */ }
      if (this.cb.onScrub) this.cb.onScrub(false);
    };
    tl.addEventListener('pointerup', end);
    tl.addEventListener('pointercancel', end);
  }

  // ------------------------------------------------------------ simple setters

  setIndex(index) {
    const sel = $('flight-select');
    sel.innerHTML = '';
    for (const e of index) {
      const o = document.createElement('option');
      o.value = e.name;
      o.textContent = e.title || e.name;
      sel.appendChild(o);
    }
  }
  setFlightSelection(name) { $('flight-select').value = name; }
  setPlaying(on) { $('btn-play').classList.toggle('playing', !!on); }
  setSpeed(x) { for (const o of this.speedBtns) o.b.classList.toggle('on', Math.abs(o.s - x) < 1e-6); }
  setMode(m) { $('btn-cine').classList.toggle('on', m === 'cine'); }
  setChartsOpen(on) { $('btn-charts').classList.toggle('on', !!on); }
  setExag(x) {
    this.exag = x;
    const el = $('lg-exag');
    if (el) el.textContent = 'ALTITUDE x' + (Math.round(x * 10) / 10) + ' (exaggerated for visibility)';
  }
  showInfo(v) {
    const el = $('info');
    const on = v === undefined ? !el.classList.contains('show') : !!v;
    el.classList.toggle('show', on);
  }

  // ------------------------------------------------------------ flight setup

  setFlight(F) {
    this.F = F;
    this.cache = {};
    this._clearToasts();

    // title block
    let title = F.title, date = '';
    const m = /^(.*\S)\s*\(([^)]+)\)\s*$/.exec(title);
    if (m) { title = m[1]; date = m[2]; }
    $('title').textContent = title;
    $('subtitle').textContent = F.site.name + (date ? '  -  ' + date : '');
    const badge = $('badge');
    badge.textContent = F.family === 'starship' ? 'STARSHIP' : 'FALCON 9';
    badge.classList.toggle('starship', F.family === 'starship');

    // legend
    let lg = '';
    for (const v of F.vehicles) {
      lg += '<div class="lg-row"><span class="lg-line" style="--c:' + v.color + '"></span>' + esc(v.label) + '</div>';
    }
    lg += '<div class="lg-row"><span class="lg-line dashed"></span>modelled altitude (not measured)</div>';
    lg += '<div class="lg-row note" id="lg-exag"></div>';
    $('legend').innerHTML = lg;
    this.setExag(this.exag);

    // vehicle panels
    this.panels = [];
    this._buildPanel($('veh-first'), F.first, 'first');
    this._buildPanel($('veh-upper'), F.upper, 'upper');

    // timeline
    $('tl-start').textContent = fmtClock(F.tStart, false);
    $('tl-end').textContent = fmtClock(F.tEnd, false);
    const flags = $('tl-flags');
    flags.innerHTML = '';
    this.flags = [];
    const span = Math.max(1e-6, F.tEnd - F.tStart);
    for (const ev of F.events) {
      const el = document.createElement('div');
      el.className = 'tl-flag';
      el.style.setProperty('--c', ev.color);
      el.style.left = (clamp((ev.t - F.tStart) / span, 0, 1) * 100).toFixed(3) + '%';
      const s = document.createElement('span');
      s.textContent = ev.short;
      el.appendChild(s);
      flags.appendChild(el);
      this.flags.push({ ev, el, span: s, past: false, frac: clamp((ev.t - F.tStart) / span, 0, 1) });
    }
    this.layout();

    // info panel
    let h = '<h2>' + esc(F.title) + '</h2>';
    h += '<h3>DATA PROVENANCE</h3><p>' + esc(PROVENANCE) + '</p>';
    if (F.assumptions.length) {
      h += '<h3>ASSUMPTIONS</h3><ul>';
      for (const a of F.assumptions) h += '<li>' + esc(a) + '</li>';
      h += '</ul>';
    }
    if (F.fills.length) {
      h += '<h3>MODELLED ALTITUDE SPANS</h3><ul>';
      for (const f of F.fills) {
        if (!f) continue;
        const v = F.byId[f.vehicle];
        h += '<li>' + esc(v ? v.label : String(f.vehicle || '?')) + ': ' +
          (isNum(f.t_a) ? fmtClock(f.t_a, false) : '?') + ' to ' + (isNum(f.t_b) ? fmtClock(f.t_b, false) : '?') +
          (f.kind ? ' (' + esc(f.kind) + ')' : '') + '</li>';
      }
      h += '</ul>';
    }
    h += '<h3>KEYBOARD</h3><p><kbd>Space</kbd> play / pause &nbsp; <kbd>1</kbd>-<kbd>5</kbd> speed &nbsp; ' +
      '<kbd>R</kbd> restart &nbsp; <kbd>C</kbd> cinematic camera &nbsp; <kbd>X</kbd> altitude exaggeration &nbsp; ' +
      '<kbd>Left</kbd> <kbd>Right</kbd> seek 10 s</p>';
    const tool = F.meta && F.meta.tool ? String(F.meta.tool) : 'flightreplay';
    h += '<div class="meta">' + esc(tool) + (F.schema ? ' | schema ' + esc(F.schema) : '') +
      ' | site ' + F.site.lat.toFixed(3) + ', ' + F.site.lon.toFixed(3) + ' | azimuth ' + F.azimuth.toFixed(1) + ' deg</div>';
    $('info-body').innerHTML = h;
  }

  _buildPanel(slot, v, role) {
    slot.innerHTML = '';
    if (!v) return;
    const el = document.createElement('div');
    el.className = 'veh veh-' + role + ' off';
    el.style.setProperty('--vc', v.color);
    const gauges = gaugeHTML('SPEED', 'km/h', false) + gaugeHTML('ALTITUDE', 'km', true);
    const row = role === 'first' ? gauges + gmeterHTML() : gmeterHTML() + gauges;
    el.innerHTML = '<div class="veh-row">' + row + '</div>' +
      '<button class="chip" type="button" title="Follow this vehicle"><i></i><span>' + esc(v.label) + '</span><em></em></button>';
    slot.appendChild(el);
    const gs = el.querySelectorAll('.gauge');
    const chip = el.querySelector('.chip');
    chip.addEventListener('click', () => this.cb.onFollow && this.cb.onFollow(v.id));
    this.panels.push({
      v, el, role,
      sp: gaugeRefs(gs[0]), al: gaugeRefs(gs[1]),
      gmFill: el.querySelector('.gm-fill'), gmOvl: el.querySelector('.gm-ovl'), gmNum: el.querySelector('.gm-num'),
      chipEm: chip.querySelector('em'),
      off: true, active: false, gTxt: null, gFrac: null, ovl: null, follow: null,
    });
  }

  layout() {
    const box = $('tl-flags');
    const W = box.clientWidth;
    if (!W || !this.flags.length) return;
    const lastEnd = FLAG_LEVELS.map(() => -1e9);
    for (const f of this.flags) {
      f.el.classList.remove('flip', 'nolabel');
      if (f.ev.quiet) {
        f.el.classList.add('nolabel');
        f.el.style.height = '7px';
        continue;
      }
      const x = f.frac * W;
      const w = f.span.offsetWidth + 12;
      const flip = x + w > W;
      const a = flip ? x - w : x - 2, b = flip ? x + 2 : x + w;
      let lvl = -1;
      for (let i = 0; i < FLAG_LEVELS.length; i++) {
        if (lastEnd[i] <= a) { lvl = i; break; }
      }
      if (lvl < 0) {
        f.el.classList.add('nolabel');
        f.el.style.height = '7px';
        continue;
      }
      lastEnd[lvl] = b;
      f.el.style.height = FLAG_LEVELS[lvl] + 'px';
      if (flip) f.el.classList.add('flip');
    }
  }

  // ------------------------------------------------------------ per frame

  _text(key, el, txt) {
    if (this.cache[key] !== txt) { el.textContent = txt; this.cache[key] = txt; }
  }

  update(snap) {
    const F = this.F;
    if (!F) return;
    const t = snap.t;
    const c = this.cache;

    this._text('clock', $('clock'), fmtClock(t, true));

    // caption
    let now = null, next = null;
    for (const ev of F.events) {
      if (ev.t <= t) { if (!ev.quiet || !now) now = ev; }
      else if (!ev.quiet && !next) next = ev;
    }
    let capNow = now ? now.title : (t < 0 ? 'COUNTDOWN' : '');
    if (now && now.key === 'liftoff' && t < 0) capNow = 'COUNTDOWN';
    this._text('capNow', $('cap-now'), capNow);
    this._text('capNext', $('cap-next'), next ? 'NEXT: ' + next.short + ' ' + fmtClock(next.t, false) : '');

    // vehicle panels
    for (const p of this.panels) {
      const v = p.v;
      const shown = p.role === 'first' || !F.first || t >= v.showFrom - 1e-6;
      if (p.off !== !shown) { p.el.classList.toggle('off', !shown); p.off = !shown; }
      const isActive = snap.active === v;
      if (p.active !== isActive) { p.el.classList.toggle('active', isActive); p.active = isActive; }
      const fol = snap.follow === v.id;
      if (p.follow !== fol) { p.chipEm.textContent = fol ? 'FOLLOWING' : ''; p.follow = fol; }

      const sp = shown ? v.sample('speed_kmh', t) : null;
      const al = shown ? v.sample('alt_km', t) : null;
      setGauge(p.sp, sp, F.speedMax, sp == null ? '' : fmtInt(sp));
      setGauge(p.al, al, F.altMax, al == null ? '' : (al >= 1000 ? fmtInt(al) : al.toFixed(1)));
      const model = al != null && v.status('alt_status', t) === 'model';
      if (p.al.model !== model) { p.al.el.classList.toggle('model', model); p.al.model = model; }

      const g = shown ? v.sample('proper_g', t) : null;
      const gTxt = g == null ? '--' : g.toFixed(1);
      if (p.gTxt !== gTxt) { p.gmNum.textContent = gTxt; p.gTxt = gTxt; }
      const gFrac = g == null ? '0.000' : clamp(g / G_MAX, 0, 1).toFixed(3);
      if (p.gFrac !== gFrac) { p.gmFill.style.transform = 'scaleY(' + gFrac + ')'; p.gFrac = gFrac; }
      const go = shown ? v.sample('g_overlay', t) : null;
      const ovl = go == null ? '' : (clamp(go / G_MAX, 0, 1) * 100).toFixed(1);
      if (p.ovl !== ovl) {
        if (ovl === '') p.gmOvl.style.opacity = '0';
        else { p.gmOvl.style.opacity = '0.9'; p.gmOvl.style.bottom = ovl + '%'; }
        p.ovl = ovl;
      }
    }

    // dynamic pressure
    const av = snap.active;
    const q = av ? av.sample('q_kpa', t) : null;
    this._text('q', $('q-num'), q == null ? '--' : q.toFixed(1));
    const qMax = F.qPeak > 0 ? F.qPeak : 1;
    const qf = q == null ? '0.000' : clamp(q / qMax, 0, 1).toFixed(3);
    if (c.qf !== qf) { $('q-fill').style.transform = 'scaleX(' + qf + ')'; c.qf = qf; }
    const mq = F.stats.maxQ;
    const hot = (q != null && F.qPeak > 1 && q >= 0.93 * F.qPeak) || (!!mq && q != null && q > 1 && Math.abs(t - mq.t) <= 4);
    if (c.hot !== hot) { $('qrow').classList.toggle('hot', hot); c.hot = hot; }

    // timeline
    const span = Math.max(1e-6, F.tEnd - F.tStart);
    const f = clamp((t - F.tStart) / span, 0, 1);
    const fs = f.toFixed(4);
    if (c.tl !== fs) {
      $('tl-fill').style.transform = 'scaleX(' + fs + ')';
      $('tl-head').style.left = (f * 100).toFixed(2) + '%';
      c.tl = fs;
    }
    for (const fl of this.flags) {
      const past = t >= fl.ev.t;
      if (fl.past !== past) { fl.el.classList.toggle('past', past); fl.past = past; }
    }
  }

  // ------------------------------------------------------------ toasts

  _clearToasts() {
    for (const id of this.toastTimers) clearTimeout(id);
    this.toastTimers = [];
    $('toasts').innerHTML = '';
  }

  toast(ev) {
    const box = $('toasts');
    while (box.children.length >= 3) box.removeChild(box.firstChild);
    const el = document.createElement('div');
    el.className = 'toast glass';
    el.style.setProperty('--c', ev.color || '#54c7ff');
    el.innerHTML = '<b>' + esc(ev.title) + '</b>' + (ev.valueText ? '<span>' + esc(ev.valueText) + '</span>' : '') +
      '<em>' + fmtClock(ev.t, false) + '</em>';
    box.appendChild(el);
    this.toastTimers.push(setTimeout(() => {
      el.classList.add('out');
      this.toastTimers.push(setTimeout(() => { if (el.parentNode) el.parentNode.removeChild(el); }, 480));
    }, 3000));
    if (this.toastTimers.length > 40) this.toastTimers.splice(0, 20);
  }

  // ------------------------------------------------------------ end card

  showEnd(F) {
    const st = F.stats;
    const cell = (l, v, unit, sub) => '<div class="ec-cell"><div class="ec-l">' + l + '</div><div class="ec-v">' + v +
      (unit ? '<i>' + unit + '</i>' : '') + '</div><div class="ec-s">' + (sub || '&nbsp;') + '</div></div>';
    let g = '';
    if (st.maxQ && isNum(st.maxQ.value)) g += cell('MAX Q', st.maxQ.value.toFixed(1), 'kPa', fmtClock(st.maxQ.t, false));
    else if (F.qPeak > 0) g += cell('MAX Q', F.qPeak.toFixed(1), 'kPa', 'peak in data');
    if (st.meco && isNum(st.meco.value)) g += cell('MECO', fmtInt(st.meco.value), 'km/h', fmtClock(st.meco.t, false));
    else if (st.meco) g += cell('MECO', fmtClock(st.meco.t, false), '', '');
    if (st.seco && isNum(st.seco.value)) g += cell('SECO', fmtInt(st.seco.value), 'km/h', fmtClock(st.seco.t, false));
    else if (st.peakSpeed && st.peakSpeed.value > 0) g += cell('PEAK SPEED', fmtInt(st.peakSpeed.value), 'km/h', esc(st.peakSpeed.veh.label));
    if (st.peakAlt && st.peakAlt.value > 0) {
      g += cell('PEAK ALTITUDE', st.peakAlt.value.toFixed(1), 'km',
        esc(st.peakAlt.veh.label) + (st.peakAlt.model ? ' (modelled)' : '') + ' ' + fmtClock(st.peakAlt.t, false));
    }
    g += cell('DURATION', fmtClock(st.duration, false), '', 'end of telemetry');
    const el = $('endcard');
    el.innerHTML = '<div class="ec-kicker">REPLAY COMPLETE</div><h2>' + esc(F.title) + '</h2>' +
      '<div class="ec-grid">' + g + '</div>' +
      '<div class="ec-foot"><span>Read from the webcast overlay by flightreplay. No webcast footage is included.</span>' +
      '<button class="btn ctl" type="button" data-act="replay">REPLAY</button></div>';
    el.classList.add('show');
    this.endShown = true;
  }

  hideEnd() {
    if (!this.endShown) return;
    this.endShown = false;
    $('endcard').classList.remove('show');
  }
}

```

=== FILE: viewer/charts.js ===
```
// flightreplay viewer - 2D canvas sparkline charts (static layer cached, playhead layer per frame).
import { isNum, clamp, fmtInt, niceCeil } from './hud.js';

const DEFS = [
  { key: 'speed_kmh', title: 'SPEED', unit: 'km/h', fmt: (v) => fmtInt(v) },
  { key: 'alt_km', title: 'ALTITUDE', unit: 'km', fmt: (v) => v.toFixed(1), model: true },
  { key: 'proper_g', title: 'ACCELERATION', unit: 'g', fmt: (v) => v.toFixed(2), dots: 'g_overlay' },
  { key: 'q_kpa', title: 'DYNAMIC PRESSURE', unit: 'kPa', fmt: (v) => v.toFixed(1) },
];
const ML = 36, MR = 5, MT = 5, MB = 3;

function axisLabel(v) {
  if (v >= 1000) return (Math.round(v / 100) / 10) + 'k';
  return String(Math.round(v * 10) / 10);
}

export class Charts {
  constructor(root) {
    this.root = root;
    this.F = null;
    this.dirty = true;
    this.lastT = NaN;
    this.app = document.getElementById('app');
    this.charts = DEFS.map((def) => {
      const el = document.createElement('div');
      el.className = 'chart';
      el.innerHTML = '<div class="ch-head"><span class="ch-title">' + def.title + '<i>' + def.unit + '</i></span>' +
        '<span class="ch-vals"></span></div><div class="ch-plot"><canvas></canvas><canvas></canvas></div>';
      root.appendChild(el);
      const cv = el.querySelectorAll('canvas');
      return {
        def, el, vals: el.querySelector('.ch-vals'), plot: el.querySelector('.ch-plot'),
        base: cv[0], over: cv[1], bctx: cv[0].getContext('2d'), octx: cv[1].getContext('2d'),
        w: 0, h: 0, dpr: 1, max: 1, spans: [],
      };
    });
    const mark = () => { this.dirty = true; };
    if (typeof ResizeObserver !== 'undefined') {
      this.ro = new ResizeObserver(mark);
      for (const c of this.charts) this.ro.observe(c.plot);
    }
    window.addEventListener('resize', mark);
  }

  setFlight(F) {
    this.F = F;
    for (const c of this.charts) {
      const k = c.def.key;
      if (k === 'speed_kmh') c.max = F.speedMax;
      else if (k === 'alt_km') c.max = F.altMax;
      else if (k === 'proper_g') c.max = 6;
      else c.max = niceCeil(Math.max(10, F.qPeak || 0) * 1.05);
      c.vals.innerHTML = '';
      c.spans = F.vehicles.map((v) => {
        const s = document.createElement('span');
        s.style.color = v.color;
        s.textContent = '--';
        c.vals.appendChild(s);
        return { v, el: s, txt: '--' };
      });
    }
    const t0 = document.getElementById('ch-t0'), t1 = document.getElementById('ch-t1');
    const lab = (t) => {
      const s = Math.abs(Math.round(t));
      const m = Math.floor(s / 60), ss = s % 60;
      return 'T' + (t < 0 ? '-' : '+') + (m < 10 ? '0' : '') + m + ':' + (ss < 10 ? '0' : '') + ss;
    };
    if (t0) t0.textContent = lab(F.tStart);
    if (t1) t1.textContent = lab(F.tEnd);
    this.dirty = true;
    this.lastT = NaN;
  }

  _x(c, t) {
    const F = this.F;
    const span = Math.max(1e-6, F.tEnd - F.tStart);
    return ML + clamp((t - F.tStart) / span, 0, 1) * (c.w - ML - MR);
  }
  _y(c, v) {
    return c.h - MB - clamp(v / c.max, 0, 1) * (c.h - MT - MB);
  }

  _resize(c) {
    const w = c.plot.clientWidth, h = c.plot.clientHeight;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (w < 8 || h < 8) { c.w = 0; c.h = 0; return false; }
    if (w !== c.w || h !== c.h || dpr !== c.dpr) {
      c.w = w; c.h = h; c.dpr = dpr;
      for (const cv of [c.base, c.over]) {
        cv.width = Math.round(w * dpr);
        cv.height = Math.round(h * dpr);
      }
    }
    return true;
  }

  _drawStatic(c) {
    const F = this.F, ctx = c.bctx, def = c.def;
    ctx.setTransform(c.dpr, 0, 0, c.dpr, 0, 0);
    ctx.clearRect(0, 0, c.w, c.h);
    ctx.lineWidth = 1;
    ctx.setLineDash([]);
    ctx.globalAlpha = 1;

    // grid and axis labels
    ctx.font = '9px "JetBrains Mono", "SF Mono", Consolas, Menlo, monospace';
    ctx.textAlign = 'right';
    ctx.fillStyle = 'rgba(134, 150, 176, 0.75)';
    const fr = [0, 0.5, 1];
    for (const f of fr) {
      const y = Math.round(this._y(c, f * c.max)) + 0.5;
      ctx.strokeStyle = f === 0 ? 'rgba(150, 185, 255, 0.22)' : 'rgba(150, 185, 255, 0.08)';
      ctx.beginPath(); ctx.moveTo(ML, y); ctx.lineTo(c.w - MR, y); ctx.stroke();
      ctx.textBaseline = f === 1 ? 'top' : f === 0 ? 'bottom' : 'middle';
      ctx.fillText(axisLabel(f * c.max), ML - 6, f === 1 ? y - 2 : f === 0 ? y + 2 : y);
    }

    // event lines
    for (const ev of F.events) {
      if (ev.quiet) continue;
      const x = Math.round(this._x(c, ev.t)) + 0.5;
      ctx.globalAlpha = 0.26;
      ctx.strokeStyle = ev.color;
      ctx.beginPath(); ctx.moveTo(x, MT); ctx.lineTo(x, c.h - MB); ctx.stroke();
    }
    ctx.globalAlpha = 1;

    // series
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    for (const v of F.vehicles) {
      const a = v.d[def.key];
      if (!Array.isArray(a)) continue;
      const st = def.model && Array.isArray(v.d.alt_status) ? v.d.alt_status : null;
      const from = v.role === 'upper' && F.first ? v.showFrom : -Infinity;
      ctx.strokeStyle = v.color;
      ctx.lineWidth = 1.5;
      for (let pass = 0; pass < (st ? 2 : 1); pass++) {
        const dashed = pass === 1;
        ctx.setLineDash(dashed ? [3, 3] : []);
        ctx.globalAlpha = dashed ? 0.7 : 0.95;
        ctx.beginPath();
        let pen = false, prevModel = false;
        for (let i = 0; i < v.n; i++) {
          if (!isNum(a[i]) || v.t[i] < from) { pen = false; continue; }
          const x = this._x(c, v.t[i]), y = this._y(c, a[i]);
          const isModel = !!st && st[i] === 'model';
          if (pen && (isModel || prevModel) === dashed) ctx.lineTo(x, y);
          else ctx.moveTo(x, y);
          pen = true; prevModel = isModel;
        }
        ctx.stroke();
      }
      ctx.setLineDash([]);
      ctx.globalAlpha = 1;

      if (def.dots && Array.isArray(v.d[def.dots])) {
        const o = v.d[def.dots];
        ctx.fillStyle = '#ffffff';
        ctx.globalAlpha = 0.55;
        let k = 0;
        for (let i = 0; i < v.n; i++) {
          if (!isNum(o[i]) || v.t[i] < from) continue;
          if ((k++ % 4) !== 0) continue;
          ctx.beginPath();
          ctx.arc(this._x(c, v.t[i]), this._y(c, o[i]), 1.1, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.globalAlpha = 1;
      }
    }
  }

  _drawOver(c, t) {
    const F = this.F, ctx = c.octx, def = c.def;
    ctx.setTransform(c.dpr, 0, 0, c.dpr, 0, 0);
    ctx.clearRect(0, 0, c.w, c.h);
    const x = this._x(c, t);
    const xl = Math.round(x) + 0.5;
    ctx.lineWidth = 1;
    ctx.strokeStyle = 'rgba(255, 255, 255, 0.7)';
    ctx.beginPath(); ctx.moveTo(xl, MT - 2); ctx.lineTo(xl, c.h - MB); ctx.stroke();
    for (const s of c.spans) {
      const v = s.v;
      const hidden = v.role === 'upper' && F.first && t < v.showFrom - 1e-6;
      const val = hidden ? null : v.sample(def.key, t);
      let txt = '--';
      if (val != null) {
        txt = def.fmt(val);
        const y = this._y(c, val);
        ctx.fillStyle = v.color;
        ctx.globalAlpha = 0.25;
        ctx.beginPath(); ctx.arc(x, y, 6, 0, Math.PI * 2); ctx.fill();
        ctx.globalAlpha = 1;
        ctx.beginPath(); ctx.arc(x, y, 2.6, 0, Math.PI * 2); ctx.fill();
        ctx.strokeStyle = 'rgba(4, 6, 11, 0.9)';
        ctx.stroke();
      }
      if (s.txt !== txt) { s.el.textContent = txt; s.txt = txt; }
    }
  }

  update(t) {
    if (!this.F) return;
    if (!this.app.classList.contains('charts-open')) { this.lastT = NaN; return; }
    const redraw = this.dirty;
    if (redraw) {
      this.dirty = false;
      for (const c of this.charts) {
        if (this._resize(c)) this._drawStatic(c);
      }
    }
    if (!redraw && t === this.lastT) return;
    this.lastT = t;
    for (const c of this.charts) {
      if (c.w > 0) this._drawOver(c, t);
    }
  }
}

```
