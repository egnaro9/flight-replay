"""Cold critic 3 mutants: the fixes for M1 (the HUD, the globe labels and the flight model run under
test on every viewer data file), M2 (the Max Q window is the contiguous run; the samples outside it
are listed), M3 (the apogee plateau figure is generated), L1 (baseline flights, not past flights),
L2 (whole-km altitudes without a decimal; derived Max Q not called exact) and L4 (the GCAT orbit in a
pinned file). The h, g and f mutants reproduce the critic's surviving viewer bugs cc01 to cc09.
Format as mutants_r9.
Run with: python dev/mut/run_mutants.py --list mutants_c3"""
HU, GL, FL, RO, RF, IM = ("viewer/hud.js", "viewer/globe.js", "viewer/flight.js", "viewer/readout.js",
                          "scripts/readme_fragments.py", "scripts/inputs_manifest.py")
M = [
    ("base00", HU, "export const isNum = (x) => typeof x === 'number' && isFinite(x);", "export const isNum = (x) => typeof x === 'number' && isFinite(x);"),
    # M1: viewer/hud.js (cc01, cc02, cc03, cc05, cc06, cc08, cc09 and more)
    ("h01_incomplete_badge_hidden", HU, "    } else if (bInc.length) {", "    } else if (false) {"),
    ("h02_low_conf_dropped", HU, "        (nLow ? ' (' + nLow + ' LOW CONF)' : '');", "        '';"),
    ("h03_unavailable_badge_hidden", HU, "      ab.hidden = false;\n      ab.className = 'badge anomaly unavailable';", "      ab.hidden = true;\n      ab.className = 'badge anomaly unavailable';"),
    ("h04_low_conf_info_dropped", HU, "          if (f.confidence === 'low') {", "          if (false) {"),
    ("h05_toast_bare_key", HU, "    el.innerHTML = '<b>' + esc(ev.title) + '</b>'", "    el.innerHTML = '<b>' + esc(ev.key) + '</b>'"),
    ("h06_toast_no_value", HU, "(ev.valueText ? '<span>' + esc(ev.valueText) + '</span>' : '') +", "'' +"),
    ("h07_flag_bare_short", HU, "      s.textContent = flagText(ev);", "      s.textContent = ev.short;"),
    ("h08_end_card_raw_value", HU, "      g += cell(esc(c.label), esc(x.value), esc(x.unit), esc(x.sub));", "      g += cell(esc(c.label), esc(String(c.value)), esc(x.unit), esc(x.sub));"),
    ("h09_speed_gauge_raw", HU, "      const sp = shown ? v.sample('speed_kmh', t) : null;", "      const sp = shown ? (v.d.speed_kmh[Math.round(t - v.t0)] ?? null) : null;"),
    ("h10_alt_gauge_no_decimal", HU, "(al >= 1000 || wholeKmAt(v, t) ? fmtInt(al) : al.toFixed(1))", "fmtInt(al)"),
    ("h11_upper_always_shown", HU, "      const shown = p.role === 'first' || !F.first || t >= v.showFrom - 1e-6;", "      const shown = true;"),
    ("h12_unavailable_reason_lost", HU, "        esc(String(anom.reason || 'no anomaly result in this file')) + '</p>';", "        '</p>';"),
    ("h13_flag_count_lost", HU, "      ab.textContent = 'ANOMALY' + (nFlag > 1 ? ' x' + nFlag : '') +", "      ab.textContent = 'ANOMALY' +"),
    # M1: viewer/globe.js (cc04)
    ("g01_label_bare_key", GL, "      b.textContent = ev.title;", "      b.textContent = ev.key;"),
    ("g02_label_no_value", GL, "      if (ev.valueText) { const sp = document.createElement('span');", "      if (false) { const sp = document.createElement('span');"),
    # M1: viewer/flight.js
    ("f01_staging_ignored", FL, "    upper.showFrom = clamp(stagingT, upper.t0, upper.t1);", "    upper.showFrom = upper.t0;"),
    ("f02_sample_raw", FL, "  v.sample = (key, tt) => interpAt(d, key, v.fidx(tt));", "  v.sample = (key, tt) => { const f = v.fidx(tt); return f < 0 ? null : d[key][Math.floor(f)]; };"),
    # L1, L2: viewer/readout.js
    ("l01_past_flights", RO, "  const tail = 'median of ' + n + ' baseline flights' + names + thin;", "  const tail = 'median of ' + n + ' past flights' + names + thin;"),
    ("l02_km_decimal", RO, "function kmText(x) { return x >= 100 && Number.isInteger(x) ? fmtThousands(x) : x.toFixed(1); }", "function kmText(x) { return x.toFixed(1); }"),
    ("l03_derived_called_exact", RO, "        : derivedV ? 'gated, derived from overlay speed and altitude (USSA76)' : 'exact';", "        : 'exact';"),
    # M2, M3: README fragments
    ("r01_outside_threshold", RF, "and v[\"q_kpa\"][i] >= 0.99 * e[\"value\"] and not a <= v[\"t\"][i] <= b]", "and v[\"q_kpa\"][i] >= 0.995 * e[\"value\"] and not a <= v[\"t\"][i] <= b]"),
    ("r02_plateau_short", RF, "        lens[n] = len(ts)", "        lens[n] = len(ts) - 6"),
    # L4
    ("o01_gcat_unpinned", IM, '"crosscheck/gcat_orbits.json",', '"crosscheck/gcat_orbits.unused",'),
]
