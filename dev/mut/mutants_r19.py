"""Round 19 mutants: the fixes for the round 18 findings (N1 to N10). Format as mutants_r9.
Run with: python dev/mut/run_mutants.py --list mutants_r19"""
D, O, E, B, C = ("flightreplay/insights/density.py", "flightreplay/insights/orbit.py",
                 "flightreplay/insights/engine.py", "flightreplay/insights/build.py", "flightreplay/cli.py")
PL, RF, VA = "flightreplay/pipeline.py", "scripts/readme_fragments.py", "scripts/verify_all.py"
M = [
    ("base00", D, "PEAK_WINDOW_FRAC = 0.01", "PEAK_WINDOW_FRAC = 0.01"),
    # N3 density Max Q window
    ("w01_frac_2pct", D, "PEAK_WINDOW_FRAC = 0.01", "PEAK_WINDOW_FRAC = 0.02"),
    ("w02_no_low_extend", D, "    while lo > 0 and math.isfinite(q[lo - 1]) and q[lo - 1] >= lim:", "    while False:"),
    ("w03_no_high_extend", D, "    while hi < len(win) - 1 and math.isfinite(q[hi + 1]) and q[hi + 1] >= lim:", "    while False:"),
    ("w04_edge_not_withheld", D, "    if lo == 0 or hi == len(win) - 1:\n        return done(", "    if False:\n        return done("),
    ("w05_range_swapped", D, '[_r(snd["t_window"][0] - tel["t"]), _r(snd["t_window"][1] - tel["t"])]', '[_r(snd["t_window"][1] - tel["t"]), _r(snd["t_window"][0] - tel["t"])]'),
    # N5 sounding selection
    ("s01_closer_ignored", D, "    if closer:\n        when", "    if False:\n        when"),
    # N2 stale insights
    ("i01_no_hash", B, '        "telemetry_sha256": telemetry_sha256(run_dir / "telemetry.json"),\n', ""),
    ("i02_pipeline_keeps_stale", PL, "    if stale.exists():\n        stale.unlink()", "    if False:\n        stale.unlink()"),
    ("i03_bundle_ignores_hash", C, '    if recorded != _ib.telemetry_sha256(telemetry):', '    if False:'),
    ("i04_bundle_allows_missing_hash", C, "    if not recorded:\n        return", "    if False:\n        return"),
    ("i05_bundle_keeps_old_copy", C, "        if ins_dest.exists():\n            ins_dest.unlink()", "        if False:\n            ins_dest.unlink()"),
    # N6 orbit timing check
    ("o01_timing_ignored", O, "    if out[\"verdict\"] == VERDICT_OK and tc is not True:", "    if False:"),
    ("o02_timing_at_event", O, "    tm = ts + 0.5 * (PLATEAU_START_S + PLATEAU_END_S)", "    tm = ts"),
    # N9 engine bound wording
    ("e01_bound_after_withheld", E, '    if len(ev) == 1 and ev[0].get("bound") is not None:\n        out["status"] = ("not assessed: booster MECO is a %s bound', '    if False:\n        out["status"] = ("not assessed: booster MECO is a %s bound'),
    # N1 README fragments and tree compare
    ("r01_orbit_gap_drops_timing", RF, 'f"taken at the time of the speed instead of at the event: {tc_txt}), the overlay speed "', 'f"taken at the time of the speed instead of at the event), the overlay speed "'),
    ("r02_q_pct_max_only", RF, '    return f"{min(v):g} to {max(v):g} percent"', '    return f"{max(v):g} to {max(v):g} percent"'),
    ("r03_fallback_empty", RF, '    fb = [(n, d["density"]["status"]) for n, d in _runs(root).items() if d["density"]["status"] != "assessed"]', '    fb = []'),
    # round 23: the render call moved into a try block
    ("r04_apply_no_render", RF, '        return f"<!-- gen:{name} -->{body}<!-- /gen:{name} -->"', '        return m.group(0)'),
    ("v01_compare_ignores_changes", VA, "        if before.get(rel) == after.get(rel):\n            # round 21", "        if True:\n            # round 21"),
    # round 21: the chart compare is same_chart(); v02 now lets any changed chart pass
    ("v02_png_any_size", VA, "            if same_chart(png_before.get(rel), png_state(os.path.join(ROOT, rel)), tolerant):", "            if True:"),  # round 23: line changed
    # v02 follows the round 20 chart compare (R19-7): size, plotted-data hash and non-blank
    ("v03_new_files_ignored", VA, "    for rel in sorted(set(before) | set(after)):", "    for rel in sorted(set(before) & set(after)):"),
]
