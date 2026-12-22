#!/usr/bin/env python3
import os, re
SITE = "/tmp/bh113/site"

def patch_sim_physics():
    p = os.path.join(SITE, "sim", "sim-physics.js")
    with open(p) as f: txt = f.read()
    txt = txt.replace("autopilotDefaults: { kickAlt_m: 500, kickDeg: 13.5, targetApogee_km: 195, maxQCap_kpa: 38 },", "autopilotDefaults: { kickAlt_m: 500, kickDeg: 16.0, targetApogee_km: 195, maxQCap_kpa: 38 },")
    txt = txt.replace("dryMass: 330000,   // Booster dry mass + landing reserve", "dryMass: 835200,   // Booster dry mass + calibrated landing reserve")
    txt = txt.replace("propMass: 3150000, // Usable ascent propellant", "propMass: 2644800, // Calibrated usable ascent propellant")
    txt = txt.replace("dryMass: 42000,    // 25.6t dry + ~16.4t ASDS recovery reserve", "dryMass: 61040,    // 25.6t dry + calibrated ASDS recovery reserve")
    txt = txt.replace("propMass: 394000,  // Usable ascent propellant", "propMass: 374960,  // Calibrated usable ascent propellant")
    txt = txt.replace('defaultSite: { name: "LC-1, Mahia Peninsula", lat: -39.2615, lon: 177.8649, azimuth_deg: 180 },\n    defaultGhost: "none",', 'defaultSite: { name: "LC-1, Mahia Peninsula", lat: -39.2615, lon: 177.8649, azimuth_deg: 85 },\n    defaultGhost: "rl_electron_n101",')
    txt = txt.replace("autopilotDefaults: { kickAlt_m: 400, kickDeg: 13.5, targetApogee_km: 240, maxQCap_kpa: 30 },", "autopilotDefaults: { kickAlt_m: 400, kickDeg: 13.0, targetApogee_km: 240, maxQCap_kpa: 30 },")
    txt = txt.replace("dryMass: 950,\n        propMass: 9250,", "dryMass: 2244,\n        propMass: 7956,")
    txt = txt.replace('defaultSite: { name: "LC-36, Cape Canaveral", lat: 28.4696, lon: -80.5393, azimuth_deg: 90 },\n    defaultGhost: "none",', 'defaultSite: { name: "LC-36, Cape Canaveral", lat: 28.4696, lon: -80.5393, azimuth_deg: 90 },\n    defaultGhost: "bo_newglenn_ng2",')
    txt = txt.replace("autopilotDefaults: { kickAlt_m: 550, kickDeg: 11.5, targetApogee_km: 215, maxQCap_kpa: 32 },", "autopilotDefaults: { kickAlt_m: 550, kickDeg: 11.0, targetApogee_km: 215, maxQCap_kpa: 32 },")
    txt = txt.replace("dryMass: 110000,   // Booster dry + recovery reserve", "dryMass: 177300,   // Booster dry + calibrated recovery reserve")
    txt = txt.replace("propMass: 875000,", "propMass: 807700,")

    old_cutoff = """    if (this.stageIndex === this.preset.stages.length - 1) {
      if (tel.perigee_km >= 165 || (tel.perigee_km >= 150 && tel.apogee_km >= cfg.targetApogee_km * 0.95)) {
        this.throttle = 0;
        this.status = "orbit";
        this.seco_t = this.t;
        this.events.push({ t: this.t, label: "SECO (Orbit)" });
        return;
      }"""
    new_cutoff = """    if (this.stageIndex === this.preset.stages.length - 1) {
      // F-14: Cut off Stage 2 when predicted apogee reaches targetApogee_km (strict upper limit)
      if (tel.alt_km >= 95 && tel.apogee_km >= cfg.targetApogee_km) {
        this.throttle = 0;
        this.seco_t = this.t;
        this.apogee_miss_km = tel.apogee_km - cfg.targetApogee_km;
        this.status = tel.perigee_km >= 140 ? "orbit" : "seco";
        return;
      }"""
    assert old_cutoff in txt, "cutoff not found"
    txt = txt.replace(old_cutoff, new_cutoff, 1)

    old_s2 = "      const targetAlt_m = cfg.targetApogee_km * 1000.0;"
    new_s2 = "      const targetAlt_m = cfg.targetApogee_km * 1000.0;\n      const apRem = cfg.targetApogee_km - tel.apogee_km;\n      if (tel.alt_km >= 95 && apRem < 18 && apRem > 0) { this.throttle = Math.min(this.throttle, Math.max(0.08, apRem / 18)); }"
    assert old_s2 in txt, "s2 pitch not found"
    txt = txt.replace(old_s2, new_s2, 1)
    with open(p, "w") as f: f.write(txt)
    print("[F-14/F-28] Patched sim-physics.js")

def patch_sim_index():
    p = os.path.join(SITE, "sim", "index.html")
    with open(p) as f: txt = f.read()
    old_tl = """    <div class="top-left glass">
      <a class="back-link" href="/" title="Return to Verified Telemetry Viewer">&larr; Verified Telemetry Viewer</a>
      <span class="sep">|</span>
      <span class="brand">FLIGHTREPLAY <span class="brand-sub">/SIM</span></span>
    </div>"""
    new_tl = """    <div class="top-left glass">
      <span class="brand">FLIGHTREPLAY <span class="brand-sub">/SIM</span></span>
      <span class="sep">|</span>
      <nav class="sim-nav" aria-label="Site navigation">
        <a class="nav-a" href="/">Replay</a>
        <a class="nav-a" href="/flights/">Catalog</a>
        <a class="nav-a" href="/compare/">Compare</a>
        <a class="nav-a" href="/sandbox/">Sandbox</a>
        <a class="nav-a active" href="/sim/">Sim</a>
      </nav>
    </div>"""
    assert old_tl in txt, "sim top-left not found"
    txt = txt.replace(old_tl, new_tl, 1)
    txt = txt.replace('<span class="ghost-swatch">VERIFIED</span>', '<span class="ghost-swatch">WEBCAST READ</span>')
    txt = txt.replace("Loading verified ghost...", "Loading webcast-read ghost...")
    txt = txt.replace('<strong id="t-pe">-6371 km</strong>', '<strong id="t-pe">--</strong>')
    if 'id="btn-export-sim-csv"' not in txt:
        txt = txt.replace('<div class="kv"><span>MECO (Sim / Real)</span><strong id="g-meco">--</strong></div>', '<div class="kv"><span>MECO (Sim / Real)</span><strong id="g-meco">--</strong></div>\n        <div class="kv"><span>Apogee Miss</span><strong id="g-ap-miss">--</strong></div>')
        txt = txt.replace("</aside>\n\n  <!-- Bottom Center: Navball & Status -->", '    <section class="card">\n      <div class="card-title">EXPORT &amp; COMPARE</div>\n      <button id="btn-export-sim-csv" class="btn-export" type="button">EXPORT RUN CSV</button>\n      <div class="tiny-note" style="margin-top:6px">Independent open-telemetry simulator, not affiliated with or endorsed by SpaceX, Rocket Lab, Blue Origin, ULA, or NASA.</div>\n    </section>\n  </aside>\n\n  <div id="mob-dock" class="mob-dock">\n    <button id="btn-mob-left" class="pill" type="button">CONTROLS</button>\n    <button id="btn-mob-right" class="pill" type="button">TELEMETRY</button>\n  </div>\n\n  <!-- Bottom Center: Navball & Status -->')
    txt = txt.replace("\u2014", " - ").replace("\u2013", "-")
    with open(p, "w") as f: f.write(txt)
    print("[F-07/F-22/F-23/F-24/F-25/F-40] Patched sim/index.html")

def patch_sim_css():
    p = os.path.join(SITE, "sim", "sim.css")
    with open(p) as f: txt = f.read()
    if "F-21/F-22" not in txt:
        txt += """
/* F-21/F-22/F-25 */
.sim-nav { display: inline-flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.sim-nav .nav-a { color: var(--dim); text-decoration: none; font-size: 11px; font-weight: 600; padding: 2px 6px; border-radius: 4px; }
.sim-nav .nav-a:hover { color: var(--ink); background: rgba(150,185,255,0.12); }
.sim-nav .nav-a.active { color: var(--accent); background: rgba(84,199,255,0.16); border: 1px solid rgba(84,199,255,0.4); }
.btn-export { width: 100%; padding: 8px 10px; border-radius: 6px; cursor: pointer; border: 1px solid rgba(84,199,255,0.45); background: rgba(84,199,255,0.15); color: var(--accent); font: 700 11px/1 var(--sans); letter-spacing: 0.08em; }
.btn-export:hover { background: rgba(84,199,255,0.26); }
.mob-dock { display: none; }
@media (max-width: 1120px) {
  #topbar { flex-wrap: wrap; row-gap: 6px; padding: 8px 10px; }
  #sim-banner { order: 3; width: 100%; justify-content: center; font-size: 10px; padding: 4px 8px; }
  .top-left, .top-right { flex-wrap: wrap; }
  .panel { top: 96px; }
}
@media (max-width: 640px) {
  #topbar { padding: 6px 8px; gap: 4px; }
  .sim-nav .nav-a { font-size: 10px; padding: 2px 4px; }
  #sim-banner { display: none; }
  .panel { display: none; position: fixed; left: 8px !important; right: 8px !important; top: auto !important; bottom: 52px !important; width: auto !important; max-height: 55vh; overflow-y: auto; z-index: 40; }
  .panel.mob-open { display: flex; }
  #navball-wrap { display: none; }
  .mob-dock { display: flex; position: fixed; left: 50%; bottom: 10px; transform: translateX(-50%); gap: 8px; z-index: 45; }
  .mob-dock .pill { padding: 8px 14px; background: var(--panel); border: 1px solid var(--line); border-radius: 999px; color: var(--ink); font-weight: 700; font-size: 11px; }
  .mob-dock .pill.active { border-color: var(--accent); color: var(--accent); }
}
"""
        with open(p, "w") as f: f.write(txt)
        print("[F-21/F-22/F-25] Patched sim/sim.css")

def patch_sim_js():
    p = os.path.join(SITE, "sim", "sim.js")
    with open(p) as f: txt = f.read()
    txt = txt.replace("Loading verified telemetry...", "Loading webcast-read telemetry...")
    txt = txt.replace("(verified overlay)", "(webcast-read overlay)")
    txt = txt.replace('const mecoEv = (json.events || []).find((e) => e.key === "meco");', 'const mecoEv = (json.events || []).find((e) => e.key === "meco");\n    const apEv = (json.events || []).find((e) => e.key === "apogee");')
    txt = txt.replace("meco_t: mecoEv ? mecoEv.t : null,", "meco_t: mecoEv ? mecoEv.t : null,\n      meco_spd_kmh: mecoEv && mecoEv.value != null ? mecoEv.value : null,\n      meco_bound: !!(mecoEv && (mecoEv.bound === 'lower' || String(mecoEv.tag || '').toLowerCase().includes('bound'))),\n      apogee_bound: !!(apEv && (apEv.bound === 'lower' || String(apEv.tag || '').toLowerCase().includes('bound'))),")
    # Replace updateGhostDeltaUI metrics block cleanly via regex
    new_block = """  const r1 = (v) => (Math.round((v + 1e-9) * 10) / 10).toFixed(1);
  maxQEl.textContent = r1(sim.maxQ_kpa) + " / " + r1(ghostData.maxQ_kpa) + " kPa";
  const simMeco = sim.meco_t != null ? ("T+" + sim.meco_t.toFixed(0) + "s") : "--";
  const realMeco = ghostData.meco_t != null ? ((ghostData.meco_bound ? ">=" : "") + "T+" + ghostData.meco_t + "s") : "--";
  let mecoDelta = "";
  if (sim.meco_vel_ms != null && ghostData.meco_spd_kmh != null) {
    const dSpd = Math.round(sim.meco_vel_ms * 3.6) - Math.round(ghostData.meco_spd_kmh);
    mecoDelta = " (" + (dSpd >= 0 ? "+" : "") + dSpd + " km/h, " + sim.meco_alt_km.toFixed(1) + " km)";
  }
  mecoEl.textContent = simMeco + " / " + realMeco + mecoDelta;
  const missEl = document.getElementById("g-ap-miss");
  if (missEl) {
    if (sim.apogee_miss_km != null && Number.isFinite(sim.apogee_miss_km)) {
      const m = sim.apogee_miss_km;
      missEl.textContent = (m >= 0 ? "+" : "") + m.toFixed(1) + " km vs " + sim.apConfig.targetApogee_km + " km target";
    } else {
      missEl.textContent = "Target " + sim.apConfig.targetApogee_km + " km";
    }
  }
  const simAp = Number.isFinite(tel.apogee_km) ? tel.apogee_km.toFixed(0) : "ESC";
  apEl.textContent = simAp + " / " + (ghostData.apogee_bound ? ">=" : "") + ghostData.peakAlt_km.toFixed(0) + " km";"""
    txt, n1 = re.subn(r"  maxQEl\.textContent = .*?apEl\.textContent = .*?;", new_block, txt, count=1, flags=re.S)
    assert n1 == 1, "updateGhostDeltaUI regex failed"
    # F-23: Perigee displays -- or Suborbital until > 0 km
    txt, n2 = re.subn(r'document\.getElementById\("t-pe"\)\.textContent = [^;]+;', 'document.getElementById("t-pe").textContent = (sim.t < 1 ? "--" : (tel.perigee_km <= 0 ? "Suborbital" : (tel.perigee_km.toFixed(1) + " km")));', txt, count=1)
    assert n2 == 1, "t-pe regex failed"
    # F-14: Report apogee miss in status banner
    txt = re.sub(r"orbit: `ORBIT ACHIEVED[^`]+`,", 'orbit: "ORBIT ACHIEVED - " + tel.apogee_km.toFixed(0) + " x " + tel.perigee_km.toFixed(0) + " KM (miss " + ((sim.apogee_miss_km || 0) >= 0 ? "+" : "") + (sim.apogee_miss_km || 0).toFixed(1) + " km)",', txt, count=1)
    if "btn-export-sim-csv" not in txt:
        txt += """
// F-40: Export simulated run as 1 Hz CSV in standard Flight Replay telemetry schema
const _simLog = [];
let _lastLogSec = -1;
const _origStep = sim.step.bind(sim);
sim.step = function (dt) {
  _origStep(dt);
  const sec = Math.floor(sim.t);
  if (sim.t >= 0 && sec > _lastLogSec && sim.telemetry) {
    _lastLogSec = sec;
    const t = sim.telemetry;
    _simLog.push([sec, t.stage === 1 ? "booster" : "ship", ((t.vel_rel_ms || 0) * 3.6).toFixed(1), (t.alt_km || 0).toFixed(2), (t.g_load || 0).toFixed(3), (t.q_kpa || 0).toFixed(3), 0, "speed:sim;alt:sim", ""].join(","));
  }
};
const _expBtn = document.getElementById("btn-export-sim-csv");
if (_expBtn) {
  _expBtn.addEventListener("click", () => {
    const hdr = "t_s,stage,speed_kmh,alt_km,proper_g,q_kpa,tainted,provenance,video_t_s";
    const rows = _simLog.length ? _simLog : ["0,booster,0.0,0.00,1.000,0.000,0,speed:sim;alt:sim,"];
    const blob = new Blob([hdr + "\n" + rows.join("\n") + "\n"], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "sim-" + sim.preset.id + "-telemetry.csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  });
}
// F-22: Mobile bottom-sheet toggle buttons
const _btnML = document.getElementById("btn-mob-left");
const _btnMR = document.getElementById("btn-mob-right");
const _pL = document.getElementById("left-panel");
const _pR = document.getElementById("right-panel");
if (_btnML && _btnMR && _pL && _pR) {
  _btnML.addEventListener("click", () => { const open = !_pL.classList.contains("mob-open"); _pL.classList.toggle("mob-open", open); _pR.classList.remove("mob-open"); _btnML.classList.toggle("active", open); _btnMR.classList.remove("active"); });
  _btnMR.addEventListener("click", () => { const open = !_pR.classList.contains("mob-open"); _pR.classList.toggle("mob-open", open); _pL.classList.remove("mob-open"); _btnMR.classList.toggle("active", open); _btnML.classList.remove("active"); });
}
"""
    txt = txt.replace("\u2014", " - ").replace("\u2013", "-")
    with open(p, "w") as f: f.write(txt)
    print("[F-07/F-10/F-11/F-14/F-22/F-23/F-28/F-40] Patched sim/sim.js")

if __name__ == "__main__":
    patch_sim_physics()
    patch_sim_index()
    patch_sim_css()
    patch_sim_js()
    print("WORKSTREAM E COMPLETE.")
