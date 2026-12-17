"""Cold critic 5 mutants: the fixes for M1 (the altitude gauge's MODEL marker and its stylesheet
rules), L1 (the event panel rows and lines, readout.js evPanelRows and app.js), L2 (verify_all fails
on skipped tests), L3 (the engine checks name a vehicle with no overlay G; the README fragment), L4
(the hero caption) and L5 (plateau offsets in whole seconds). Format as mutants_r9.
Run with: python dev/mut/run_mutants.py --list mutants_c5"""
HU, CSS, RO, APP, VA, EN, RF, RM = (
    "viewer/hud.js", "viewer/style.css", "viewer/readout.js", "viewer/app.js", "scripts/verify_all.py",
    "flightreplay/insights/engine.py", "scripts/readme_fragments.py", "README.md")
M = [
    ("base00", RO, "function isNum(x) { return typeof x === 'number' && isFinite(x); }", "function isNum(x) { return typeof x === 'number' && isFinite(x); }"),
    # M1: the gauge marker (critic 5's h01, h02 and T1)
    ("h01_tag_gone", HU, "(tag ? '<span class=\"g-tag\">MODEL</span>' : '')", "''"),
    ("h02_toggle_gone", HU, "      if (p.al.model !== model) { p.al.el.classList.toggle('model', model); p.al.model = model; }\n", ""),
    ("h03_tag_on_speed", HU, "gaugeHTML('SPEED', 'km/h', false)", "gaugeHTML('SPEED', 'km/h', true)"),
    ("h04_model_ignores_null", HU, "const model = al != null && v.status('alt_status', t) === 'model';", "const model = v.status('alt_status', t) === 'model';"),
    ("h05_model_wrong_key", HU, "const model = al != null && v.status('alt_status', t) === 'model';", "const model = al != null && v.status('track_status', t) === 'model';"),
    ("s01_css_hidden", CSS, ".gauge.model .g-tag { opacity: 1; }", ".gauge.model .g-tag { opacity: 1; }\n.g-tag { display: none; }"),
    ("s02_css_shown_zero", CSS, ".gauge.model .g-tag { opacity: 1; }", ".gauge.model .g-tag { opacity: 0; }"),
    ("s03_css_transparent", CSS, "  color: #ffd27a; border:", "  color: transparent; border:"),
    # L1: the event panel
    ("e01_row_no_qualifier", RO, "    const row = d.lines[0] + (q && d.lines[0] !== 'time withheld' ? ' (' + q + ')' : '');", "    const row = d.lines[0];"),
    ("e02_detail_first_only", RO, "detail: i === sel ? d.lines.slice() : null", "detail: i === sel ? d.lines.slice(0, 1) : null"),
    ("e03_inferred_missed", RO, "    const q = isInferred(ev) || isInferred(ins) ? 'inferred'", "    const q = isInferred(ev) ? 'inferred'"),
    ("e04_bound_missed", RO, "      : tag === 'lower bound' || (!tag && ev.bound === 'lower') ? 'lower bound'", "      : tag === 'lower bound' ? 'lower bound'"),
    ("e05_vehicle_dropped", RO, "    const title = d.title + (ev.vehicle ? ' (' + (display[ev.vehicle] || ev.vehicle) + ')' : '');", "    const title = d.title;"),
    ("e06_app_first_line", APP, "      for (const line of r.detail) {", "      for (const line of r.detail.slice(0, 1)) {"),
    ("e07_app_row_title", APP, "    c.textContent = r.row;", "    c.textContent = r.title;"),
    # L2
    ("v01_skips_pass", VA, "            and (allow_skips or pytest_skipped(out) == 0))", "            )"),
    ("v02_flag_ignored", VA, "pytest_ok(rc, out, a.allow_skips)", "pytest_ok(rc, out, True)"),
    # L3
    ("g01_no_g_unused_eo", EN, "        if _no_g(doc, v):\n            item[\"status\"] = NO_G_REASON\n            continue\n", ""),
    ("g02_no_g_unused_bucket", EN, "    if _no_g(doc, vs[0]):\n        out[\"status\"] = NO_G_REASON\n        return out\n", ""),
    ("g03_partial_counts", EN, "not any(x in (\"read\", None) for x in gs)", "not all(x in (\"read\", None) for x in gs)"),
    ("r01_eo_runs_swapped", RF, "they run on {_join(yes)}, and on {_join(no)} they report", "they run on {_join(no)}, and on {_join(yes)} they report"),
    # L4
    ("m01_caption_drop", RM, " It also draws the booster's boostback as a solid line, although its altitude was not read there and its ground track is modelled; the current globe dims that span and the info panel lists it.", ""),
    # L5
    ("p01_plateau_tenth", RO, "    const r = Math.round(Math.abs(o));", "    const r = Math.abs(o).toFixed(1);"),
    ("p02_plateau_unqualified", RO, "    return 'about ' + (r === 0 ? '' : o < 0 ? '-' : '+') + r + ' s vs ' + tail2 + '; ' + what;", "    return 'about ' + (r === 0 ? '' : o < 0 ? '-' : '+') + r + ' s vs ' + tail2;"),
    ("p03_approx_never", RO, "tag === 'exact' && approxTime(key, false) ? key : ''", "''"),
]
