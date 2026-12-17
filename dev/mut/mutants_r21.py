"""Round 21 mutants: the fixes for the round 20 findings (F1 to F9). Format as mutants_r9.
Run with: python dev/mut/run_mutants.py --list mutants_r21"""
RO, HUD, APP, CJ = "viewer/readout.js", "viewer/hud.js", "viewer/app.js", "viewer/charts.js"
FL = "viewer/flight.js"   # round 26: the flight model moved out of app.js
CH, VA, RL = "flightreplay/charts.py", "scripts/verify_all.py", "scripts/readme_lock.py"
RF, OC = "scripts/readme_fragments.py", "crosscheck/orbit_check.py"
M = [
    ("base00", RO, "const VALUE_BOUND = new Set(['peak_speed', 'apogee']);", "const VALUE_BOUND = new Set(['peak_speed', 'apogee']);"),
    # F1 viewer evidence only
    ("e01_evidence_ignores_status", RO, "    if (typeof st === 'string' && WITHHELD.has(st)) return false;", "    if (false) return false;"),
    ("e02_q_speed_only", RO, "  if (key === 'proper_g' || key === 'q_kpa' || key === 'accel_g') return ['speed_status', 'alt_status'];", "  if (key === 'proper_g' || key === 'q_kpa' || key === 'accel_g') return ['speed_status'];"),  # round 22: line moved
    ("e03_interp_bridges", RO, "  if (!(i + 1 < a.length && isEvidence(d, key, i + 1))) return x;", "  if (!(i + 1 < a.length)) return x;"),
    ("e04_interp_any_sample", RO, "  if (!isEvidence(d, key, i)) return null;", "  if (false) return null;"),
    ("e05_max_any_sample", RO, "    if (isEvidence(d, key, i) && (best.index < 0", "    if (isNum(a[i]) && (best.index < 0"),
    ("e06_proper_g_speed_only", RO, "  if (key === 'proper_g' || key === 'q_kpa'", "  if (key === 'proper_g') return ['speed_status'];\n  if (key === 'q_kpa'"),  # round 22: line moved
    ("a01_app_raw_sample", FL, "  v.sample = (key, tt) => interpAt(d, key, v.fidx(tt));", "  v.sample = (key, tt) => { const a = d[key], f = v.fidx(tt); return Array.isArray(a) && f >= 0 ? a[Math.floor(f)] : null; };"),
    ("a02_app_raw_max", FL, "  const ms = evidenceMax(d, 'speed_kmh'),", "  const ms = { value: Math.max(0, ...sp.filter(isNum)), index: 0 },"),
    ("k01_chart_lines_bridge", CJ, "!v.ok(def.key, i) || ", ""),
    ("p01_chart_unmasked", CH, "            x[bad] = np.nan", "            pass"),
    ("p02_chart_q_speed_only", CH, '    if col in ("proper_g", "q_kpa", "accel_g"):\n        return ["speed_status", "alt_status"]', '    if col in ("proper_g", "q_kpa", "accel_g"):\n        return ["speed_status"]'),  # round 22: line moved
    ("p03_chart_raw_speed", CH, 'axes[0].plot(t, evidence(d, "speed_kmh")', 'axes[0].plot(t, d["speed_kmh"].to_numpy(float)'),
    ("p04_chart_raw_q", CH, 'axes[3].plot(t, evidence(d, "q_kpa")', 'axes[3].plot(t, d["q_kpa"].to_numpy(float)'),
    ("p05_chart_note_key", CH, "        axes[0].annotate(event_note(e), (e[\"t\"], 1.0),", "        axes[0].annotate(e[\"key\"], (e[\"t\"], 1.0),"),
    # F3, F4 end card words
    ("n01_bound_no_at_least", RO, "  const value = (c.bound ? 'at least ' : '') + num;", "  const value = num;"),
    ("n02_peak_at_or_after", RO, "(VALUE_BOUND.has(c.key) ? 'largest read sample at ' : 'at or after ')", "('at or after ')"),
    ("n03_no_inferred", RO, "c.inferred ? 'inferred' : ''", "''"),
    ("n04_no_thousands", RO, "  const num = c.digits === 0 ? fmtThousands(c.value) : c.key === 'apogee' ? kmText(c.value) : c.value.toFixed(c.digits);", "  const num = c.digits === 0 ? c.value.toFixed(0) : c.key === 'apogee' ? kmText(c.value) : c.value.toFixed(c.digits);"),
    ("n05_clock_no_hours", RO, "(h > 0 ? p2(h) + ':' : '')", "''"),
    ("n06_withheld_blank", RO, "return { value: 'withheld', unit: '', sub: 'not reported, see warnings' };", "return { value: '', unit: '', sub: '' };"),
    ("h01_hud_own_words", HUD, "const x = endCardText(c, veh);", "const x = { value: String(c.value), unit: c.unit, sub: '' };"),
    # F2 committed chart pixels
    ("c01_ink_threshold_low", VA, "INK_MIN = 0.01", "INK_MIN = 0.0001"),
    ("c02_tolerance_wide", VA, "THUMB_TOL = 0.004", "THUMB_TOL = 0.05"),
    ("c03_pixels_not_compared", VA, "    return float(d.mean()) < THUMB_TOL and float(d.max()) <= BLOCK_MAX", "    return True"),  # round 22: line moved
    ("c04_blank_not_checked_in_compare", VA, "    if png_blank(pb[2]) or png_blank(pa[2]) or pb[2].shape != pa[2].shape:", "    if pb[2].shape != pa[2].shape:"),
    ("c05_equal_blank_passes", VA, "            if rel.endswith(\".png\") and rel in after and png_blank(os.path.join(ROOT, rel)):", "            if False:"),
    # F5 lock on every paragraph
    ("l01_digits_only", RL, "        if norm:\n", "        if norm and re.search(r\"\\d\", norm):\n"),
    # F7, F8, F9
    ("o01_celestrak_back", OC, "import json, os\n", "import json, os\nCELESTRAK = {\"celestrak_current\": [362, 366]}\n"),
    ("f01_frozen_moved_dropped", RF, "    if m:\n        out +=", "    if False:\n        out +="),
    ("f02_ng25_cells_window", RF, 'and 517 <= float(r["t"]) <= 519]', 'and 517 <= float(r["t"]) <= 518]'),
]
