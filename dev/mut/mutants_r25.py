"""Round 25 mutants: the fixes for the round 24 low findings (L1 and L5 README wording, L2 runs/
holds only pipeline files, L4 in-sample mutation score, L7 Max Q and plateau apogee times say
"about", L8 the round 24 reviewer's surviving checker bugs c01, c07 and c09). Format as mutants_r9.
Run with: python dev/mut/run_mutants.py --list mutants_r25"""
VA, RO, MC, RD = "scripts/verify_all.py", "viewer/readout.js", "scripts/media_check.py", "README.md"
M = [
    ("base00", VA, "    return new == readme\n", "    return new == readme\n"),
    # L7 viewer timing qualifiers
    ("t01_no_approx", RO, "function approxTime(key, bound) { return !bound && APPROX_TIME.has(key); }", "function approxTime(key, bound) { return false; }"),
    ("t02_bound_approx", RO, "function approxTime(key, bound) { return !bound && APPROX_TIME.has(key); }", "function approxTime(key, bound) { return APPROX_TIME.has(key); }"),
    ("t03_apogee_note_lost", RO, "  if (key === 'apogee') return 'middle of a flat plateau';", "  if (key === 'apogee') return '';"),
    ("t04_window_lost", RO, "  const w = Array.isArray(win) && win.length === 2", "  const w = false && Array.isArray(win) && win.length === 2"),
    ("t05_not_late", RO, "  return w + 'biased late';", "  return w.replace(/, $/, '');"),
    ("t06_endcard_no_about", RO, "  else if (approxTime(c.key, c.bound)) when = 'about ' + when;", ""),
    ("t07_endcard_no_note", RO, "               note ? '(' + note + ')' : '']", "               '']"),
    ("t08_endcard_no_window", RO, "                 window: Array.isArray(e.window) ? e.window.slice(0, 2) : null });", "                 window: null });"),
    ("t09_caption_no_about", RO, "  if (!isBound(ev)) return approxTime(ev.key, false) ? 'about ' + c : c;", "  if (!isBound(ev)) return c;"),
    ("t10_title_no_note", RO, "          timingNote(ev.key, isBound(ev), ev.window)]", "          '']"),
    ("t11_panel_no_note", RO, "      if (note) lines.push('time: about ' + fmtT(t) + ' (' + note + ')');", ""),
    ("t12_meco_approx", RO, "const APPROX_TIME = new Set(['max_q', 'apogee']);", "const APPROX_TIME = new Set(['max_q', 'apogee', 'meco']);"),
    # L2 runs/ holds only what the pipeline writes
    ("r01_runs_unchecked", VA, "        if len(parts) != 3 or parts[1] not in launches or parts[2] not in RUN_FILES:", "        if False:"),
    ("r02_any_launch", VA, "        if len(parts) != 3 or parts[1] not in launches or parts[2] not in RUN_FILES:", "        if len(parts) != 3 or parts[2] not in RUN_FILES:"),
    ("r03_any_name", VA, "        if len(parts) != 3 or parts[1] not in launches or parts[2] not in RUN_FILES:", "        if len(parts) != 3 or parts[1] not in launches:"),
    ("r04_step_always", VA, '    step("runs/ holds only what the pipeline writes (" + ", ".join(RUN_FILES) + ")", not xr,', '    step("runs/ holds only what the pipeline writes (" + ", ".join(RUN_FILES) + ")", True,'),
    ("r05_extra_name", VA, 'RUN_FILES = ("chart.png", "glyphs.csv", "insights.json", "readings.csv", "telemetry.csv", "telemetry.json")', 'RUN_FILES = ("chart.png", "glyphs.csv", "insights.json", "readings.csv", "telemetry.csv", "telemetry.json", "debug.json")'),
    # L8 the round 24 reviewer's surviving checker bugs
    ("c01_tracked_only", VA, '    p = subprocess.run(["git", "ls-files", "-z", "-co", "--exclude-standard"], cwd=root,', '    p = subprocess.run(["git", "ls-files", "-z", "-c", "--exclude-standard"], cwd=root,'),
    ("c07_no_svg", MC, '".svg",', ''),
    ("c09_no_restore", VA, "            f.write(png_bytes[rel])", "            pass"),
    ("c09b_restore_skipped", VA, "            restore_charts(ROOT, png_only, png_bytes)", "            pass"),
    # L1, L4, L5 README wording
    ("d01_uninformative_claim", RD, "so each run lists it in `incomplete` as `bound_only` and it never reaches the `uninformative` test (every run's `uninformative` list is empty).", "and cannot flag anything; runs list it under `uninformative`."),
    ("d02_in_sample_dropped", RD, "  This score is in-sample: the planted faults", "  This score: the planted faults"),
    ("d03_orbit_only", RD, "`crosscheck/orbit_check.json` still keeps the pre-cutoff speed and the", "it outputs only the labelled pre-cutoff speed and the"),
]
