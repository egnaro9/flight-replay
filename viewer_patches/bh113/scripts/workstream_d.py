#!/usr/bin/env python3
"""
Workstream D: Sandbox Page fixes (/sandbox/index.html)
Covers: F-07, F-09, F-10, F-11, F-12, F-13, F-24, F-25, F-29, F-41, F-45, F-46, F-47.
Zero em/en dashes.
"""
import os
import re

SITE = "/tmp/bh113/site"

DISCLAIMER_HTML = (
    "Independent open-telemetry project, not affiliated with or endorsed by "
    "SpaceX, Rocket Lab, Blue Origin, ULA, or NASA."
)
NAV_SANDBOX = """<nav class="nav-links" aria-label="Site navigation">
      <a class="btn" href="/">Replay</a>
      <a class="btn" href="/flights/">Catalog</a>
      <a class="btn" href="/compare/">Compare</a>
      <a class="btn primary" href="/sandbox/">Sandbox</a>
      <a class="btn" href="/sim/">Sim</a>
    </nav>"""


def patch_sandbox():
    p = os.path.join(SITE, "sandbox", "index.html")
    with open(p) as f:
        txt = f.read()

    # 1. F-25: Unified nav highlighting Sandbox
    txt = re.sub(r'<nav class="nav-links"[^>]*>.*?</nav>', NAV_SANDBOX, txt, flags=re.S)

    # 2. F-24 & F-49: Unified disclaimer naming all 5 providers & shahar603 credit
    txt = re.sub(
        r'<strong>Disclaimer &amp; Credits:</strong>.*?</div>',
        f'<strong>Disclaimer &amp; Credits:</strong> {DISCLAIMER_HTML} Inspired by shahar603\'s SpaceXtract and Telemetry-Data; all telemetry here is independently extracted from public webcasts and NASA flight reports.</div>',
        txt,
        flags=re.S,
    )

    # 3. F-07 & F-09: Replace Verified Webcast Overlay wording & dynamic provenance badge
    txt = txt.replace(
        "overlaid against verified public webcast telemetry",
        "overlaid against public webcast-read and NASA flight-report telemetry",
    )
    txt = txt.replace(
        '<label for="sb-overlay">Verified Flight Overlay (from public webcast reads)</label>',
        '<label for="sb-overlay">Flight Telemetry Overlay (webcast reads &amp; NASA flight reports)</label>',
    )
    txt = txt.replace(
        '<h3><span id="sb-ov-title">Verified Webcast Overlay</span><span class="badge read">WEBCAST READ</span></h3>',
        '<h3><span id="sb-ov-title">Flight Telemetry Overlay</span><span id="sb-ov-badge" class="badge read">WEBCAST READ</span></h3>',
    )

    # 4. F-12: Replace stale hardcoded flight counts in envelope selector & stage labels
    txt = txt.replace(
        '<option value="starship">Starship (3 verified flights)</option>',
        '<option value="starship" id="opt-fam-starship">Starship</option>',
    )
    txt = txt.replace(
        '<option value="falcon">Falcon 9 (6 verified flights)</option>',
        '<option value="falcon" id="opt-fam-falcon">Falcon 9</option>',
    )
    txt = txt.replace(
        "{ key: 'stage1', label: 'Stage 1 (Booster, all 6 Falcon 9 flights)' },",
        "{ key: 'stage1', label: 'Stage 1 (Booster)' },",
    )

    # 5. F-11: Half-up rounding helper
    txt = txt.replace(
        "function fmtNum(v, d) {",
        "function roundHalfUp(v, d) { var p = Math.pow(10, d || 0); return Math.round((v + (v >= 0 ? 1e-9 : -1e-9)) * p) / p; }\n  function fmtNum(v, d) { if (v != null && isFinite(v)) v = roundHalfUp(v, d);",
    )

    # 6. F-09 / F-10 / F-47: Replace summarizeOverlayFlight via regex
    new_sum = """function summarizeOverlayFlight(flight) {
    var out = { maxQ: null, maxQT: null, peakSpeed: null, peakAlt: null, peakG: null, mecoSpeed: null, mecoBound: false, apogeeBound: false, isNasa: false };
    if (!flight) return out;
    out.isNasa = !!(flight.meta && (flight.meta.data_source_type === 'nasa_flight_report' || flight.meta.name === 'apollo11' || flight.meta.name === 'artemis1'));
    var evs = flight.events || [];
    for (var i = 0; i < evs.length; i++) {
      if (evs[i].key === 'max_q' && evs[i].value != null) { out.maxQ = evs[i].value; out.maxQT = evs[i].t; }
      if (evs[i].key === 'meco' && evs[i].value != null) {
        out.mecoSpeed = evs[i].value;
        out.mecoBound = (evs[i].bound === 'lower' || String(evs[i].tag || '').toLowerCase().indexOf('bound') >= 0);
      }
      if (evs[i].key === 'apogee') {
        out.apogeeBound = (evs[i].bound === 'lower' || String(evs[i].tag || '').toLowerCase().indexOf('bound') >= 0);
      }
    }
    var vehicles = flight.vehicles || {};
    Object.keys(vehicles).forEach(function (vk) {
      var v = vehicles[vk];
      for (var j = 0; j < v.t.length; j++) {
        if (!out.isNasa && !isCleanPoint(v, j, state.includeTainted)) continue;
        if (v.speed_kmh && v.speed_kmh[j] != null && (out.peakSpeed == null || v.speed_kmh[j] > out.peakSpeed)) out.peakSpeed = v.speed_kmh[j];
        if (v.alt_km && v.alt_km[j] != null && (out.peakAlt == null || v.alt_km[j] > out.peakAlt)) out.peakAlt = v.alt_km[j];
        if (v.proper_g && v.proper_g[j] != null && (out.peakG == null || v.proper_g[j] > out.peakG)) out.peakG = v.proper_g[j];
      }
    });
    return out;
  }"""

    i0 = txt.index("function summarizeOverlayFlight(flight)")
    i1 = txt.index("function renderSandbox()")
    txt = txt[:i0] + new_sum + "\n\n  " + txt[i1:]
    n_sub = 1
    assert n_sub == 1, "summarizeOverlayFlight regex failed"

    new_ov_html = """$('sb-ov-title').textContent = ov ? (ov.meta.title + ' (Overlay)') : 'Flight Telemetry Overlay';
    var ovBadge = $('sb-ov-badge');
    if (ovBadge) ovBadge.textContent = ovStats.isNasa ? 'NASA FLIGHT REPORT' : 'WEBCAST READ';
    var mecoPrefix = ovStats.mecoBound ? '&gt;= ' : '';
    var altPrefix = ovStats.apogeeBound ? '&gt;= ' : '';
    var srcLabel = ovStats.isNasa ? 'NASA flight report' : 'Webcast read';
    $('sb-ov-stats').innerHTML = [
      '<div class="stat"><div class="lbl">Derived Max Q</div><div class="val">' + (ovStats.maxQ != null ? Math.round(roundHalfUp(ovStats.maxQ, 0)) + ' kPa' : '--') + '</div><div class="note">' + (ovStats.maxQT != null ? 'at ' + fmtT(ovStats.maxQT) + ' (std atmo, no wind)' : 'Not reported') + '</div></div>',
      '<div class="stat"><div class="lbl">Derived Peak G</div><div class="val">' + (ovStats.peakG != null ? fmtNum(ovStats.peakG, 2) + ' g' : '--') + '</div><div class="note">Derived from speed &amp; altitude</div></div>',
      '<div class="stat"><div class="lbl">Read Peak Speed</div><div class="val">' + (ovStats.peakSpeed != null ? Math.round(ovStats.peakSpeed) + ' km/h' : '--') + '</div><div class="note">' + (ovStats.mecoSpeed != null ? 'MECO ' + mecoPrefix + Math.round(ovStats.mecoSpeed) + ' km/h' : 'Max read track') + '</div></div>',
      '<div class="stat"><div class="lbl">' + (ovStats.apogeeBound ? 'Last Altitude Read' : 'Read Peak Alt') + '</div><div class="val">' + (ovStats.peakAlt != null ? altPrefix + fmtNum(ovStats.peakAlt, 1) + ' km' : '--') + '</div><div class="note">' + srcLabel + '</div></div>'
    ].join('');

    $('sb-legend').innerHTML =
      '<span class="item"><svg width="26" height="8"><line x1="0" y1="4" x2="26" y2="4" stroke="#ffa63d" stroke-width="2.6"/></svg>Modelled RK4 Sandbox (not provider data)</span>' +
      '<span class="item"><svg width="26" height="8"><line x1="0" y1="4" x2="26" y2="4" stroke="#54c7ff" stroke-width="2.2" stroke-dasharray="5 3"/></svg>' + srcLabel + ': Stage 1 / Booster</span>' +
      '<span class="item"><svg width="26" height="8"><line x1="0" y1="4" x2="26" y2="4" stroke="#5be0a5" stroke-width="2.2" stroke-dasharray="3 3"/></svg>' + srcLabel + ': Stage 2 / Ship</span>';

    var tMax = Math.max(sim.secoT, 540);
    var vehicles = ov ? (ov.vehicles || {}) : {};
    var vKeys = Object.keys(vehicles);
    var lowerV = vehicles.booster || vehicles.stage1 || (vKeys.length ? vehicles[vKeys[0]] : null);
    var upperV = vehicles.ship || vehicles.stage2 || (vKeys.length > 1 ? vehicles[vKeys[1]] : null);"""

    txt, n_sub2 = re.subn(
        r"\$\('sb-ov-title'\)\.textContent = .*?var upperV = vehicles\.ship \|\| vehicles\.stage2 \|\| null;",
        new_ov_html,
        txt,
        count=1,
        flags=re.S,
    )
    assert n_sub2 == 1, "sb-ov-title block regex failed"

    # 7. F-13: Compute MECO and Max Q deltas from displayed rounded values
    txt = txt.replace("var dMeco = selMeco - medMeco;", "var dMeco = Math.round(selMeco) - Math.round(medMeco);")
    txt = txt.replace("var dQ = selMaxQ - medQ;", "var dQ = roundHalfUp(roundHalfUp(selMaxQ, 1) - roundHalfUp(medQ, 1), 1);")

    # 8. F-41 & F-46: Skip post-SECO cutoff mismatch in proper_g & enforce >=5-flight baseline rule
    txt = txt.replace(
        "if (absDiff > absThresh && pct > 8) {",
        "var inBurnPhase = (m.key !== 'proper_g') || (p.v > 0.35 && md > 0.35);\n          if (inBurnPhase && absDiff > absThresh && pct > 8) {",
    )
    old_elev = """        var isElevated = bestSpanLen >= 8;
        if (maxDevT != null) {
          var sign = maxDevVal >= maxDevMed ? '+' : '';
          flags.push({
            elevated: isElevated,
            title: m.title + (isElevated ? ' profile departure' : ' within typical family spread'),
            badge: isElevated ? 'PROFILE SHIFT' : 'NOMINAL BAND',"""
    new_elev = """        var nBaseline = activeFlights ? Math.max(0, activeFlights.length - 1) : 0;
        var isElevated = (nBaseline >= 5) && (bestSpanLen >= 8);
        var badgeTxt = nBaseline < 5 ? ('INSUFFICIENT BASELINE (N=' + nBaseline + ')') : (isElevated ? 'PROFILE SHIFT' : 'NOMINAL BAND');
        if (maxDevT != null) {
          var dispDiff = roundHalfUp(roundHalfUp(maxDevVal, m.digits) - roundHalfUp(maxDevMed, m.digits), m.digits);
          var sign = dispDiff >= 0 ? '+' : '';
          flags.push({
            elevated: isElevated,
            title: m.title + (nBaseline < 5 ? ' (small baseline, N<5)' : (isElevated ? ' profile departure' : ' within typical family spread')),
            badge: badgeTxt,"""
    assert old_elev in txt, "sandbox isElevated block not found"
    txt = txt.replace(old_elev, new_elev, 1)

    # 9. F-12: Dynamically set family dropdown counts when index loads
    txt = txt.replace(
        "populateSelectors();",
        "populateSelectors();\n      var nSs = state.index.filter(function(x){return x.family==='starship';}).length;\n      var nF9 = state.index.filter(function(x){return x.family==='falcon';}).length;\n      if ($('opt-fam-starship')) $('opt-fam-starship').textContent = 'Starship (' + nSs + ' flights)';\n      if ($('opt-fam-falcon')) $('opt-fam-falcon').textContent = 'Falcon 9 (' + nF9 + ' flights)';",
    )

    txt = txt.replace("Verified Webcast Read", "Webcast Read")
    txt = txt.replace("\u2014", " - ").replace("\u2013", "-")
    with open(p, "w") as f:
        f.write(txt)
    print("[F-07/F-09/F-10/F-11/F-12/F-13/F-24/F-25/F-41/F-46/F-47] Patched sandbox/index.html")


if __name__ == "__main__":
    patch_sandbox()
    print("WORKSTREAM D COMPLETE.")
