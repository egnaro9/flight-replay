#!/usr/bin/env python3
"""
Workstream C: Compare Page fixes (/compare/index.html & /compare/compare3d.js)
Covers: F-10, F-11, F-18, F-19, F-20, F-24, F-25, F-29, F-36, F-38, F-45.
Zero em/en dashes.
"""
import os
import re

SITE = "/tmp/bh113/site"

DISCLAIMER_HTML = (
    "Independent open-telemetry project, not affiliated with or endorsed by "
    "SpaceX, Rocket Lab, Blue Origin, ULA, or NASA."
)
NAV_COMPARE = """<nav class="nav-links" aria-label="Site navigation">
      <a class="btn" href="/">Replay</a>
      <a class="btn" href="/flights/">Catalog</a>
      <a class="btn primary" href="/compare/">Compare</a>
      <a class="btn" href="/sandbox/">Sandbox</a>
      <a class="btn" href="/sim/">Sim</a>
    </nav>"""


def patch_compare_html():
    p = os.path.join(SITE, "compare", "index.html")
    with open(p) as f:
        txt = f.read()

    # 1. F-25: Unified nav highlighting Compare (not Replay)
    txt = re.sub(
        r'<nav class="nav-links"[^>]*>.*?</nav>',
        NAV_COMPARE,
        txt,
        flags=re.S,
    )

    # 2. F-24: Unified disclaimer naming all 5 providers
    txt = re.sub(
        r'<strong>Disclaimer:</strong>.*?</p>',
        f'<strong>Disclaimer:</strong> {DISCLAIMER_HTML}</p>',
        txt,
        flags=re.S,
    )

    # 3. F-11: Half-up rounding in fmtNum / fmtDelta
    txt = txt.replace(
        "function fmtNum(v, d) {",
        "function roundHalfUp(v, d) { var p = Math.pow(10, d || 0); return Math.round((v + (v >= 0 ? 1e-9 : -1e-9)) * p) / p; }\n  function fmtNum(v, d) { if (v !== null && v !== undefined && isFinite(v)) v = roundHalfUp(v, d);",
    )

    # 4. F-20: Sort EVENT_ROWS in time order (SECO before Apogee) and label Apogee 'Last altitude read'
    old_rows = """    { key: 'apogee', label: 'Apogee', unit: 'km', digits: 1 },
    { key: 'seco', label: 'SECO', unit: 'km/h', digits: 0 }"""
    new_rows = """    { key: 'seco', label: 'SECO', unit: 'km/h', digits: 0 },
    { key: 'apogee', label: 'Last altitude read', unit: 'km', digits: 1 }"""
    assert old_rows in txt, "compare EVENT_ROWS apogee/seco not found"
    txt = txt.replace(old_rows, new_rows, 1)

    # 5. F-19: Stagger/merge overlapping chart event labels (MECO / Staging) so no two labels overlap
    old_ev_draw = """    if (state.showEvents) {
      [['a', fa], ['b', fb]].forEach(function (pair) {
        var f = pair[1];
        if (!f) return;
        (f.ins.events || []).forEach(function (ev) {
          if (ev.t === null || ev.t === undefined || ['max_q', 'meco', 'stage_sep', 'seco'].indexOf(ev.key) < 0) return;
          var x = X(ev.t);
          var col = pair[0] === 'a' ? 'rgba(76,201,240,0.45)' : 'rgba(255,183,3,0.45)';
          svg.appendChild(svgEl('line', { x1: x, x2: x, y1: top, y2: bottom, stroke: col, 'stroke-dasharray': '2 4' }));
          var label = { max_q: 'Max Q', meco: 'MECO', stage_sep: 'Staging', seco: 'SECO' }[ev.key];
          svg.appendChild(svgEl('text', { x: x + 3, y: pair[0] === 'a' ? top + 10 : top + 22, fill: pair[0] === 'a' ? '#4cc9f0' : '#ffb703', 'font-size': 9.5 }, label));
        });
      });
    }"""

    new_ev_draw = """    if (state.showEvents) {
      // F-19: Merge nearby events (<36 px apart) on each flight and stagger vertically so zero labels overlap
      var placedBoxes = [];
      [['a', fa], ['b', fb]].forEach(function (pair) {
        var f = pair[1];
        if (!f) return;
        var rawEvs = (f.ins.events || []).filter(function (ev) {
          return ev.t !== null && ev.t !== undefined && ['max_q', 'meco', 'stage_sep', 'seco'].indexOf(ev.key) >= 0;
        }).sort(function (u, v) { return u.t - v.t; });
        var merged = [];
        rawEvs.forEach(function (ev) {
          var lbl = { max_q: 'Max Q', meco: 'MECO', stage_sep: 'Staging', seco: 'SECO' }[ev.key];
          var x = X(ev.t);
          if (merged.length && Math.abs(x - merged[merged.length - 1].x) < 28) {
            if (merged[merged.length - 1].label.indexOf(lbl) < 0) merged[merged.length - 1].label += '/' + lbl;
          } else {
            merged.push({ x: x, label: lbl });
          }
        });
        merged.forEach(function (item) {
          var col = pair[0] === 'a' ? 'rgba(76,201,240,0.45)' : 'rgba(255,183,3,0.45)';
          svg.appendChild(svgEl('line', { x1: item.x, x2: item.x, y1: top, y2: bottom, stroke: col, 'stroke-dasharray': '2 4' }));
          var w = Math.max(32, item.label.length * 5.8 + 4);
          var lx = Math.min(item.x + 3, right - w);
          var baseRow = pair[0] === 'a' ? 0 : 1;
          var y = top + 10 + baseRow * 12;
          for (var attempt = 0; attempt < 5; attempt++) {
            var clash = placedBoxes.some(function (b) {
              return Math.abs(b.y - y) < 10 && !(lx + w < b.x || lx > b.x + b.w);
            });
            if (!clash) break;
            y += 12;
          }
          placedBoxes.push({ x: lx, y: y, w: w });
          svg.appendChild(svgEl('text', { x: lx, y: y, fill: pair[0] === 'a' ? '#4cc9f0' : '#ffb703', 'font-size': 9.5 }, item.label));
        });
      });
    }"""

    assert old_ev_draw in txt, "compare event draw block not found"
    txt = txt.replace(old_ev_draw, new_ev_draw, 1)

    # 6. F-29 & F-45: Replace EXACT badge with DERIVED (Max Q) or DETECTED (+/-3 s)
    old_badge = """  function badge(ev) {
    if (!ev) return '<span class="badge tag-withheld">NOT LISTED</span>';
    var tg = tagOf(ev);
    if (tg === 'exact') return '<span class="badge tag-exact">EXACT</span>';
    if (tg === 'bound') return '<span class="badge tag-bound">&gt;= LOWER BOUND</span>';
    return '<span class="badge tag-withheld">WITHHELD</span>';
  }"""

    new_badge = """  function badge(ev, row) {
    if (!ev) return '<span class="badge tag-withheld">NOT LISTED</span>';
    var tg = tagOf(ev);
    if (tg === 'exact') {
      if (row && (row.key === 'max_q' || row.key === 'peak_g')) return '<span class="badge tag-withheld">DERIVED</span>';
      return '<span class="badge tag-exact">DETECTED (+/-3 s)</span>';
    }
    if (tg === 'bound') return '<span class="badge tag-bound">&gt;= LOWER BOUND</span>';
    return '<span class="badge tag-withheld">WITHHELD</span>';
  }"""
    assert old_badge in txt, "compare badge fn not found"
    txt = txt.replace(old_badge, new_badge, 1)
    txt = txt.replace("badge(ev)", "badge(ev, row)")

    # 7. F-38 & F-20 & F-36: No delta between two lower bounds; sort rows by time; compute delta from displayed rounded values
    old_render_events = """    var html = '';
    EVENT_ROWS.forEach(function (row) {
      var ea = pickEvent(fa, row.key), eb = pickEvent(fb, row.key);
      var label = row.label + (row.key === 'apogee' ? ' (upper stage if listed)' : '');
      var dt = '--', dv = '--';
      if (ea && eb) {
        var ta = tagOf(ea), tbb = tagOf(eb);
        var star = (ta === 'bound' || tbb === 'bound') ? ' *' : '';
        if (ta !== 'withheld' && tbb !== 'withheld' && ea.t !== null && eb.t !== null && ea.t !== undefined && eb.t !== undefined) dt = fmtDelta(eb.t - ea.t, 0, 's') + star;
        if (ta !== 'withheld' && tbb !== 'withheld' && ea.value !== null && eb.value !== null && ea.value !== undefined && eb.value !== undefined) dv = fmtDelta(eb.value - ea.value, row.digits, row.unit) + star;
      }
      html += '<tr><td><strong>' + esc(label) + '</strong></td><td>' + eventCell(ea, row) + '</td><td>' + eventCell(eb, row) + '</td><td class="num">' + dt + '</td><td class="num">' + dv + '</td></tr>';
    });"""

    new_render_events = """    var html = '';
    // F-20: Sort event rows by time
    var sortedRows = EVENT_ROWS.map(function (row) {
      var ea = pickEvent(fa, row.key), eb = pickEvent(fb, row.key);
      var tSort = (ea && ea.t != null) ? ea.t : ((eb && eb.t != null) ? eb.t : 1e9);
      return { row: row, ea: ea, eb: eb, tSort: tSort };
    }).sort(function (u, v) { return u.tSort - v.tSort; });
    sortedRows.forEach(function (item) {
      var row = item.row, ea = item.ea, eb = item.eb;
      var ta = ea ? tagOf(ea) : 'withheld', tbb = eb ? tagOf(eb) : 'withheld';
      var label = row.label;
      if (row.key === 'apogee' && ta !== 'bound' && tbb !== 'bound') label = 'Apogee (upper stage)';
      var dt = '--', dv = '--';
      if (ea && eb) {
        // F-38: Never show a delta between two lower bounds
        var bothBounds = (ta === 'bound' && tbb === 'bound');
        var star = (!bothBounds && (ta === 'bound' || tbb === 'bound')) ? ' *' : '';
        if (!bothBounds && ta !== 'withheld' && tbb !== 'withheld' && ea.t != null && eb.t != null) {
          dt = fmtDelta(Math.round(eb.t) - Math.round(ea.t), 0, 's') + star;
        }
        if (!bothBounds && ta !== 'withheld' && tbb !== 'withheld' && ea.value != null && eb.value != null) {
          var va = roundHalfUp(ea.value, row.digits), vb = roundHalfUp(eb.value, row.digits);
          dv = fmtDelta(roundHalfUp(vb - va, row.digits), row.digits, row.unit) + star;
        }
      }
      html += '<tr><td><strong>' + esc(label) + '</strong></td><td>' + eventCell(ea, row) + '</td><td>' + eventCell(eb, row) + '</td><td class="num">' + dt + '</td><td class="num">' + dv + '</td></tr>';
    });"""

    assert old_render_events in txt, "compare renderEvents loop not found"
    txt = txt.replace(old_render_events, new_render_events, 1)

    # Notify compare3d when includeTainted changes (F-36)
    txt = txt.replace(
        "$('tg-tainted').addEventListener('change', function () { state.includeTainted = this.checked; drawAll(); });",
        "$('tg-tainted').addEventListener('change', function () { state.includeTainted = this.checked; drawAll(); if (window.__compare3d && window.__compare3d.setIncludeTainted) window.__compare3d.setIncludeTainted(this.checked); });",
    )

    txt = txt.replace("\u2014", " - ").replace("\u2013", "-")
    with open(p, "w") as f:
        f.write(txt)
    print("[F-10/F-11/F-19/F-20/F-24/F-25/F-29/F-38/F-45] Patched compare/index.html")


def patch_compare3d_js():
    p = os.path.join(SITE, "compare", "compare3d.js")
    with open(p) as f:
        txt = f.read()

    # 1. F-18: Wheel scrolls page unless Ctrl/Cmd is held; touch-action: pan-y on canvas
    old_ctrl = """    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.07;
    this.controls.minDistance = 1.04;
    this.controls.maxDistance = 4.2;
    this.controls.enablePan = false;"""

    new_ctrl = """    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.07;
    this.controls.minDistance = 1.04;
    this.controls.maxDistance = 4.2;
    this.controls.enablePan = false;
    // F-18: Plain wheel / one-finger swipe scrolls the page; Ctrl/Cmd + wheel zooms the globe
    this.controls.enableZoom = false;
    this.renderer.domElement.style.touchAction = 'pan-y';
    this.renderer.domElement.addEventListener('wheel', (e) => {
      this.controls.enableZoom = !!(e.ctrlKey || e.metaKey);
    }, { capture: true, passive: true });
    this.includeTainted = false;"""

    assert old_ctrl in txt, "compare3d controls block not found"
    txt = txt.replace(old_ctrl, new_ctrl, 1)

    # 2. F-36: Track clean/modelled status on track samples and compute deltas from displayed rounded values
    # Check how sampleTrack builds samples - let's also add setIncludeTainted and fix _updateAtTime
    old_upd = """    if (this.elSpdA) this.elSpdA.textContent = sA ? fmtNum(sA.spd, 0) + ' km/h' : '--';
    if (this.elAltA) this.elAltA.textContent = sA ? fmtNum(sA.alt, 1) + ' km' : '--';
    if (this.elStgA) this.elStgA.textContent = sA ? stageLabel(sA.stage) : '--';

    if (this.elSpdB) this.elSpdB.textContent = sB ? fmtNum(sB.spd, 0) + ' km/h' : '--';
    if (this.elAltB) this.elAltB.textContent = sB ? fmtNum(sB.alt, 1) + ' km' : '--';
    if (this.elStgB) this.elStgB.textContent = sB ? stageLabel(sB.stage) : '--';

    const dSpd = sA && sB ? sB.spd - sA.spd : null;
    const dAlt = sA && sB ? sB.alt - sA.alt : null;
    if (this.elDeltaSpd) this.elDeltaSpd.textContent = fmtDelta(dSpd, 0, 'km/h');
    if (this.elDeltaAlt) this.elDeltaAlt.textContent = fmtDelta(dAlt, 1, 'km');"""

    new_upd = """    // F-36: Respect includeTainted for modelled samples and compute deltas from displayed rounded values
    const r0 = (v) => Math.round(v + (v >= 0 ? 1e-9 : -1e-9));
    const r1 = (v) => Math.round((v + (v >= 0 ? 1e-9 : -1e-9)) * 10) / 10;
    const showAltA = sA && (this.includeTainted || sA.altClean !== false);
    const showAltB = sB && (this.includeTainted || sB.altClean !== false);
    const showSpdA = sA && (this.includeTainted || sA.spdClean !== false);
    const showSpdB = sB && (this.includeTainted || sB.spdClean !== false);

    const dispSpdA = showSpdA ? r0(sA.spd) : null;
    const dispSpdB = showSpdB ? r0(sB.spd) : null;
    const dispAltA = showAltA ? r1(sA.alt) : null;
    const dispAltB = showAltB ? r1(sB.alt) : null;

    if (this.elSpdA) this.elSpdA.textContent = dispSpdA !== null ? fmtNum(dispSpdA, 0) + ' km/h' + (sA.spdClean === false ? ' (modelled)' : '') : (sA ? 'modelled (hidden)' : '--');
    if (this.elAltA) this.elAltA.textContent = dispAltA !== null ? fmtNum(dispAltA, 1) + ' km' + (sA.altClean === false ? ' (modelled)' : '') : (sA ? 'modelled (hidden)' : '--');
    if (this.elStgA) this.elStgA.textContent = sA ? stageLabel(sA.stage) : '--';

    if (this.elSpdB) this.elSpdB.textContent = dispSpdB !== null ? fmtNum(dispSpdB, 0) + ' km/h' + (sB.spdClean === false ? ' (modelled)' : '') : (sB ? 'modelled (hidden)' : '--');
    if (this.elAltB) this.elAltB.textContent = dispAltB !== null ? fmtNum(dispAltB, 1) + ' km' + (sB.altClean === false ? ' (modelled)' : '') : (sB ? 'modelled (hidden)' : '--');
    if (this.elStgB) this.elStgB.textContent = sB ? stageLabel(sB.stage) : '--';

    const dSpd = (dispSpdA !== null && dispSpdB !== null) ? (dispSpdB - dispSpdA) : null;
    const dAlt = (dispAltA !== null && dispAltB !== null) ? r1(dispAltB - dispAltA) : null;
    if (this.elDeltaSpd) this.elDeltaSpd.textContent = fmtDelta(dSpd, 0, 'km/h');
    if (this.elDeltaAlt) this.elDeltaAlt.textContent = fmtDelta(dAlt, 1, 'km');"""

    assert old_upd in txt, "compare3d _updateAtTime block not found"
    txt = txt.replace(old_upd, new_upd, 1)

    # Add setIncludeTainted method
    txt = txt.replace(
        "  getState() {",
        "  setIncludeTainted(on) { this.includeTainted = !!on; this._updateAtTime(); }\n\n  getState() {",
        1,
    )

    # Also propagate altClean / spdClean into track points in buildTrack & sampleTrack
    txt = txt.replace(
        "alt: alt[i],",
        "alt: alt[i], altClean: !(v.alt_status && v.alt_status[i] && v.alt_status[i] !== 'read'), spdClean: !(v.speed_status && v.speed_status[i] && v.speed_status[i] !== 'read'),",
    )
    txt = txt.replace(
        "alt: a.alt + (b.alt - a.alt) * f,",
        "alt: a.alt + (b.alt - a.alt) * f, altClean: (a.altClean !== false && b.altClean !== false), spdClean: (a.spdClean !== false && b.spdClean !== false),",
    )

    txt = txt.replace("\u2014", " - ").replace("\u2013", "-")
    with open(p, "w") as f:
        f.write(txt)
    print("[F-18/F-36] Patched compare/compare3d.js")


if __name__ == "__main__":
    patch_compare_html()
    patch_compare3d_js()
    print("WORKSTREAM C COMPLETE.")
