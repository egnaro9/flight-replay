"""Round 22 mutants: the fixes for the round 21 findings (M1 to M3, L1 to L7), and the round 21
reviewer's surviving bugs x01, x03, x08 and x09. Format as mutants_r9.
Run with: python dev/mut/run_mutants.py --list mutants_r22"""
RO, APP, CH, VA = "viewer/readout.js", "viewer/app.js", "flightreplay/charts.py", "scripts/verify_all.py"
RL, RF, PL = "scripts/readme_lock.py", "scripts/readme_fragments.py", "flightreplay/pipeline.py"
IM, MC = "scripts/inputs_manifest.py", "scripts/media_check.py"
M = [
    ("base00", RO, "const VALUE_BOUND = new Set(['peak_speed', 'apogee']);", "const VALUE_BOUND = new Set(['peak_speed', 'apogee']);"),
    # M3 end card (x01) and the results table (x08, x09)
    ("x01_end_card_first_apogee", RO, "      e = c.pick === 'max' ? mine.reduce((a, b) => (b.value > a.value ? b : a)) : mine.reduce((a, b) => (b.t < a.t ? b : a));", "      e = mine[0];"),
    ("x01b_end_card_list_order", RO, " : mine.reduce((a, b) => (b.t < a.t ? b : a));", " : mine[0];"),
    ("x01c_end_card_last_event", RO, " : mine.reduce((a, b) => (b.t < a.t ? b : a));", " : mine.reduce((a, b) => (b.t > a.t ? b : a));"),
    ("x08_table_no_at_or_after", VA, "            dcell = \"at or after \" + dcell", "            pass"),
    ("x09_table_inferred_read", VA, "BASIS_CELL = {BASIS_INFERRED: \"inferred from speed\",", "BASIS_CELL = {BASIS_INFERRED: \"read\","),
    # x03 chart evidence
    ("x03_chart_draws_recovering", CH, 'WITHHELD = ("frozen", "offset", "recovering", "dropped")', 'WITHHELD = ("frozen", "offset", "dropped")'),
    ("x03b_viewer_draws_recovering", RO, "const WITHHELD = new Set(['frozen', 'offset', 'recovering', 'dropped']);", "const WITHHELD = new Set(['frozen', 'offset', 'dropped']);"),
    # M2 proper g rests on speed and altitude, the overlay G on g_status
    ("g01_proper_g_on_g_status", RO, "  if (key === 'proper_g' || key === 'q_kpa'", "  if (key === 'proper_g') return ['g_status'];\n  if (key === 'q_kpa'"),
    ("g02_overlay_g_unstatused", RO, "  if (key === 'g_overlay') return ['g_status'];", ""),
    ("g03_chart_proper_g_on_g", CH, '    if col in ("proper_g", "q_kpa", "accel_g"):', '    if col == "proper_g":\n        return ["g_status"]\n    if col in ("q_kpa", "accel_g"):'),
    # L1 every block of the chart image
    ("b01_block_max_wide", VA, "BLOCK_MAX = 0.03", "BLOCK_MAX = 0.3"),
    ("b02_block_max_unused", VA, "    return float(d.mean()) < THUMB_TOL and float(d.max()) <= BLOCK_MAX", "    return float(d.mean()) < THUMB_TOL"),
    # L2 ordered lock
    ("l01_lock_as_set", RL, "    if not problems and seq_now != seq_lock:", "    if False:"),
    # L3 frozen spans from the CSV, L4 Max Q half second
    ("f01_frozen_any_status", RF, '        if r["speed_status"] == "frozen":', '        if r["speed_status"] in ("frozen", "read"):'),
    # (merging runs across a read stretch is equivalent here: the t == end + 1 test splits them too)
    ("f02_frozen_run_end_off_by_one", RF, "                cur[1] = t\n", "                cur[1] = t + 1\n"),
    ("q01_maxq_half_odd", RF, "            half[n] = 0.5 if (a + b) % 2 else 0.0", "            half[n] = 0.0 if (a + b) % 2 else 0.5"),
    ("q02_maxq_exact_not_corrected", RF, '        v = [r["derived_minus_spacex_s"] - half.get(r["launch"], 0.0) for r in rows if r["launch"] in names]', '        v = [r["derived_minus_spacex_s"] for r in rows if r["launch"] in names]'),
    # L5 track status
    ("t01_no_interpolated", PL, '    st[gap] = "interpolated"', '    pass'),
    ("t02_speed_gap_only_nan", PL, "                bad |= np.isin(d[stc].to_numpy(object).astype(str), EXCLUDED_STATUS)", "                pass"),
    ("t03_interpolated_over_model", PL, '    st[gap] = "interpolated"\n    if "alt_status" in d:\n        st[d["alt_status"].to_numpy(object).astype(str) == "model"] = "model"', '    if "alt_status" in d:\n        st[d["alt_status"].to_numpy(object).astype(str) == "model"] = "model"\n    st[gap] = "interpolated"'),
    # L6 second pin on the outside data
    ("i01_pin_ignored", IM, "    if h != PINNED_SHA256:", "    if False:"),
    ("i02_verify_ignores_pin", VA, "    return (not md and mpin is None), detail", "    return (not md), detail"),
    # M1 docs/ media
    ("m01_unlisted_media_ok", MC, '    out = [(p, "under docs/ but not listed") for p in in_docs if p not in listed]', "    out = []"),  # round 24
    ("m02_caption_not_checked", MC, "        if meta.get(\"current\") is not True:\n            linked", "        if False:\n            linked"),
    ("m03_media_sha_ignored", MC, '        if hashlib.sha256(open(os.path.join(root, p), "rb").read()).hexdigest() != meta.get("sha256"):', "        if False:"),
    ("m04_verify_ignores_media", VA, "    return (not mp), (", "    return True, ("),
    ("m05_verify_no_media_step", VA, '    step("docs/ media listed in data/MEDIA.json, stale recordings captioned", *media_verdict(media_check))\n', ""),
    ("i03_verify_no_inputs_step", VA, "         *inputs_verdict(inputs_manifest))", "         True, \"\")"),
    # L7 globe labels and toasts
    ("v01_value_text_no_inferred", RO, "  return [v, inf ? 'inferred' : ''].filter(Boolean).join(' ');", "  return v;"),
    ("v02_app_own_text", "viewer/events.js", "      ev.valueText = eventValueText(ev);", "      ev.valueText = typeof ev.value === 'number' ? String(ev.value) : '';"),
]
