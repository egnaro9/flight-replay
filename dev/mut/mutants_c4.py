"""Cold critic 4 mutants: the fixes for M1 (Flight 14's SECO is inferred, not measured; event flags
carry their basis into the warnings and the viewer), M2 (the globe bridges altitude gaps and dims
modelled or unread spans, and the info panel lists them), L1 (one baseline flight), L2 (chart notes
give the Max Q window and an "about" apogee; overlay G rests on its status), L3 (whole-km gauge),
L4 (generated separation gaps and booster tail; the fill span in the panel) and L5 (compare_trees and
tree_state cover viewer/data). Format as mutants_r9.
Run with: python dev/mut/run_mutants.py --list mutants_c4"""
TR, GL, HU, RO, CH, CJ, AN, TC, RF, VA = (
    "viewer/track.js", "viewer/globe.js", "viewer/hud.js", "viewer/readout.js", "flightreplay/charts.py",
    "viewer/charts.js", "flightreplay/anomaly.py", "crosscheck/timeline_check.py",
    "scripts/readme_fragments.py", "scripts/verify_all.py")
M = [
    ("base00", TR, "const isNum = (x) => typeof x === 'number' && isFinite(x);", "const isNum = (x) => typeof x === 'number' && isFinite(x);"),
    # M2: viewer/track.js and globe.js
    ("t01_track_model_ignored", TR, "st[i] === 'model' || ts[i] === 'model' || !isNum(al[i])", "st[i] === 'model' || !isNum(al[i])"),
    ("t02_unread_alt_bright", TR, "st[i] === 'model' || ts[i] === 'model' || !isNum(al[i])", "st[i] === 'model' || ts[i] === 'model'"),
    ("t03_gap_held", TR, "for (let k = prev + 1; k < i; k++) out[k] = a + (v - a) * (k - prev) / (i - prev);", "for (let k = prev + 1; k < i; k++) out[k] = a;"),
    ("t04_globe_old_mask", GL, "const alt = bridgeGaps(sm), model = modelMask(d, n);", "const alt = bridgeGaps(sm), model = new Uint8Array(n);"),
    ("t05_span_why_track", TR, "      if (ts[i] === 'model') cur.why.add('track modelled');", ""),
    ("t06_span_ignores_showfrom", TR, "&& t[i] >= from - 1e-9;", ";"),
    ("h20_dimmed_list_gone", HU, "    if (mspans.length) {", "    if (false) {"),
    # M1: viewer flag line, anomaly flags, the timeline note and the README fragment
    ("h21_flag_basis_hidden", HU, "(f.basis ? ' (' + esc(String(f.basis)) + ')' : '')", "''"),
    ("a01_flag_no_basis", AN, "                \"basis\": basis_tag(basis.get((key, vehicle))),\n", ""),
    ("a02_warning_no_basis", AN, "        how = \" (%s)\" % flag[\"basis\"] if flag.get(\"basis\") else \"\"", "        how = \"\""),
    ("a03_derived_untagged", AN, "        return \"derived from speed and altitude\"", "        return None"),
    ("x01_timeline_measured", TC, "        how = (\"inferred cutoff (from the speed trend)\" if", "        how = (\"measured cutoff\" if"),
    ("r01_seco_no_inferred", RF, "    how = \", inferred from the speed trend, not engine telemetry\" if inf else \"\"", "    how = \"\""),
    ("r02_seco_measured", RF, "    cut = \"inferred cutoff\" if inf else \"measured cutoff\"", "    cut = \"measured cutoff\""),
    # L4: generated spans
    ("r03_sep_gap_wide", RF, "        parts.append(_span(*runs[0]))", "        parts.append(_span(runs[0][0] - 1, runs[0][1] + 1))"),
    ("r04_booster_tail_plus1", RF, "        tails[n] = last - e[\"t\"]", "        tails[n] = last - e[\"t\"] + 1"),
    ("h23_fill_inner_lost", HU, "          if (ts.length) inner = [ts[0], ts[ts.length - 1]];", ""),
    # L1
    ("l01_one_called_none", RO, "    const head = k === 1 ? '1 baseline flight' + nm + ', too few to compare'", "    const head = k === 999 ? '1 baseline flight' + nm + ', too few to compare'"),
    # L2
    ("c01_maxq_exact", CH, "        return f\"Max Q window {window_text(w)}\"", "        return f\"Max Q {fmt_t(e['t'])}\""),
    ("c02_apogee_exact", CH, "    about = \" about\" if e.get(\"key\") == \"apogee\" and not e.get(\"bound\") else \"\"", "    about = \"\""),
    ("c03_overlay_g_ungated", CH, "    if col == \"g_overlay\":\n        return [\"g_status\"]", "    if col == \"g_overlay\":\n        return []"),
    ("c04_viewer_dots_ungated", CJ, "!isEvidence(v.d, def.dots, i) ||", "false ||"),
    # L3
    ("h22_gauge_ignores_neighbour", HU, "(f - i <= 1e-9 || Number.isInteger(a[j]))", "true"),
    # L5
    ("v01_compare_skips_viewer_data", VA, "        if before.get(rel) == after.get(rel):", "        if before.get(rel) == after.get(rel) or rel.startswith(\"viewer/data/\"):"),
    ("v02_tree_state_skips_viewer", VA, "        if os.path.isfile(fp):\n            out[rel] = hashlib", "        if os.path.isfile(fp) and not rel.startswith(\"viewer/\"):\n            out[rel] = hashlib"),
]
