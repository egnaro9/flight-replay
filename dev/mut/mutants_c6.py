"""Cold critic 6 mutants: the fixes for M1 (the acceleration meter titled ACCEL, the overlay G mark
and OVL line only where G was read, the active vehicle's q, the q label, README and caption), L1
(media found by first bytes; pinned hiding rules), L2 (the GCAT orbit file named right), L3
(floor_bound at a spread equal to the floor), L4 (in-sample baseline flights) and L5 (the nrol
sentence, the chart distance rounded down, whole seconds and whole km). Format as mutants_r9.
Run with: python dev/mut/run_mutants.py --list mutants_c6"""
HU, CSS, IX, RM, MC, VA, AN, GA, RF = (
    "viewer/hud.js", "viewer/style.css", "viewer/index.html", "README.md", "scripts/media_check.py",
    "scripts/verify_all.py", "flightreplay/anomaly.py", "flightreplay/gate.py", "scripts/readme_fragments.py")
M = [
    ("base00", HU, "const G_MAX = 6;", "const G_MAX = 6;"),
    # M1: the meter, the overlay G and q (critic 6's k01 to k04 and more)
    ("k01_meter_accel", HU, "      const g = shown ? v.sample('proper_g', t) : null;", "      const g = shown ? v.sample('accel_g', t) : null;"),
    ("k02_q_late", HU, "    const q = av ? av.sample('q_kpa', t) : null;", "    const q = av ? av.sample('q_kpa', t - 5) : null;"),
    ("k03_q_scaled", HU, "this._text('q', $('q-num'), q == null ? '--' : q.toFixed(1));", "this._text('q', $('q-num'), q == null ? '--' : (q * 1.1).toFixed(1));"),
    ("k04_marker_proper", HU, "const go = shown && v.status('g_status', t) === 'read' ? v.sample('g_overlay', t) : null;", "const go = shown && v.status('g_status', t) === 'read' ? v.sample('proper_g', t) : null;"),
    ("k05_ovl_any_status", HU, "const go = shown && v.status('g_status', t) === 'read' ? v.sample('g_overlay', t) : null;", "const go = shown ? v.sample('g_overlay', t) : null;"),
    ("k06_title_g", HU, "<span class=\"gm-title\">ACCEL</span>", "<span class=\"gm-title\">G</span>"),
    ("k07_ovn_frozen", HU, "      if (p.ovn !== ovn) { p.gmOvn.textContent = ovn; p.ovn = ovn; }\n", ""),
    ("k08_q_first_vehicle", HU, "    const av = snap.active;\n", "    const av = F.first;\n"),
    ("k09_ovn_unrounded", HU, "      const ovn = 'OVL ' + (go == null ? '--' : go.toFixed(1));", "      const ovn = 'OVL ' + (go == null ? '--' : String(go));"),
    ("k10_q_label", IX, "<span class=\"q-label\">DYNAMIC PRESSURE (DERIVED)</span>", "<span class=\"q-label\">DYNAMIC PRESSURE</span>"),
    ("k11_readme_sentence", RM, " In the\nviewer, the meter titled ACCEL", " In the\nviewer, the meter titled G"),
    ("k12_caption", RM, " Its meter titled G shows the derived acceleration, not a G read from the overlay (this overlay shows none); the current viewer titles it ACCEL and shows any overlay G under it.", ""),
    # L1: media by first bytes, pinned hiding rules
    ("m01_png_magic_gone", MC, "(b\"\\x89PNG\\r\\n\\x1a\\n\", ", "("),
    ("m02_magic_unused", MC, "            if magic_media(fh.read(256)):\n                return True", "            if False:\n                return True"),
    ("m03_ftyp_gone", MC, "            or head[4:8] == b\"ftyp\"\n", ""),
    ("m04_svg_gone", MC, "            or b\"<svg\" in head[:256].lower())", "            )"),
    ("c01_css_hide_ec_s", CSS, ".gauge.model .g-tag { opacity: 1; }", ".gauge.model .g-tag { opacity: 1; }\n.ec-s { display: none; }"),
    ("c02_css_hide_flag_span", CSS, ".tl-flag.flip span { left: auto; right: 5px; }", ".tl-flag.flip span { left: auto; right: 5px; visibility: hidden; }"),
    ("c03_css_zero_font", CSS, ".gm-ovn { font-size: 8px;", ".gm-ovn { font-size: 0;"),
    # L2
    ("o01_readme_orbit_py", RM, "is typed into `crosscheck/gcat_orbits.json` from the GCAT", "is typed into `crosscheck/orbit_check.py` from the GCAT"),
    ("o02_verify_orbit_py", VA, "\"crosscheck/gcat_orbits.json from the GCAT satellite catalog", "\"crosscheck/orbit_check.py from the GCAT satellite catalog"),
    # L3
    ("f01_floor_strict", AN, "floor_bound = st[\"spread\"] <= SPREAD_FLOOR_S", "floor_bound = st[\"spread\"] < SPREAD_FLOOR_S"),
    # L4
    ("b01_in_baseline_false", AN, "result[\"in_baseline\"] = name in (th.get(\"baseline_names\") or [])", "result[\"in_baseline\"] = False"),
    ("b02_hud_line_gone", HU, "      if (anom.in_baseline === true) h += '<p>' + IN_SAMPLE + '</p>';\n", ""),
    ("b03_hud_line_always", HU, "      if (anom.in_baseline === true) h += ", "      if (true) h += "),
    # L5
    ("n01_nrol_span_back", RM, "(the same gap without read speed, before the cutoff;", "(no read speed T+2:00 to 2:12, before the cutoff;"),
    ("n02_chart_gap_rounded", RF, "    d = math.floor(d * 1000 + 1e-9) / 1000\n", ""),
    ("n03_sec_tenth", AN, "    return (\"%+g\" if sign else \"%g\") % v", "    return (\"%+.1f\" if sign else \"%.1f\") % v"),
    ("n04_km_tenth", GA, "        h_txt = (\"%d\" % round(h_e)) if abs(h_e - round(h_e)) < 1e-6 else (\"%.1f\" % h_e)", "        h_txt = \"%.1f\" % h_e"),
]
