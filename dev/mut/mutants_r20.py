"""Round 20 mutants: the fixes for the round 19 findings (R19-1 to R19-10). Format as mutants_r9.
Run with: python dev/mut/run_mutants.py --list mutants_r20"""
PL, E, B = "flightreplay/pipeline.py", "flightreplay/insights/engine.py", "flightreplay/insights/build.py"
TC, CH, VA = "crosscheck/timeline_check.py", "flightreplay/charts.py", "scripts/verify_all.py"
RL, RF, IM = "scripts/readme_lock.py", "scripts/readme_fragments.py", "scripts/inputs_manifest.py"
RO = "viewer/readout.js"
M = [
    ("base00", RL, "OUTPUT_GLOBS = (", "OUTPUT_GLOBS = ("),
    # R19-1 README number lock
    ("l01_lock_skips_bullets", RL, '        if norm and re.search(r"\\d", norm):', '        if norm and re.search(r"\\d", norm) and not norm.startswith("-"):'),
    ("l02_lock_ignores_new", RL, "        if d not in want:\n            problems.append", "        if False:\n            problems.append"),
    ("l03_lock_ignores_removed", RL, "        if d not in have:\n            problems.append", "        if False:\n            problems.append"),
    ("l04_lock_ignores_outputs", RL, "    if cur != outputs:", "    if False:"),
    ("l05_outputs_skip_insights", RL, '"runs/*/insights.json"', '"runs/*/insights.jsonx"'),
    ("l06_lock_case_folds", RL, '        norm = " ".join(para.split())', '        norm = " ".join(para.split()).lower()'),
    ("l07_verify_skips_lock", VA, "    step(\"README hand-written numbers match data/README_NUMBERS.lock\", not lock_problems,", "    step(\"README hand-written numbers match data/README_NUMBERS.lock\", True,"),
    ("f01_loo_count_plural", RF, "{'s' if d['event_false_flags'] != 1 else ''}", "s"),
    # R19-2 bounds are not exact times
    ("t01_bound_compared", TC, "            exact = d is not None and bound is None", "            exact = d is not None"),
    ("t02_bound_dropped", TC, '"derived_bound": bound,', '"derived_bound": None,'),
    ("t03_basis_dropped", TC, '"derived_basis": d.get("basis") if d else None,', '"derived_basis": None,'),
    # R19-3 viewer end card
    ("j01_end_bound_ignored", RO, "      const bound = e.bound === 'lower';", "      const bound = false;"),
    ("j02_end_inferred_ignored", RO, "      const inferred = typeof e.basis === 'string' && e.basis.indexOf('inferred') === 0;", "      const inferred = false;"),
    ("j03_end_withheld_dropped", RO, "    } else if (wh.some((w) => w && w.key === c.key)) {", "    } else if (false) {"),
    ("j04_end_first_peak", RO, "      e = c.pick === 'max' ? mine.reduce((a, b) => (b.value > a.value ? b : a)) : mine[0];", "      e = mine[0];"),
    ("j05_end_untimed_kept", RO, "  const evs = (Array.isArray(raw.events) ? raw.events : []).filter((e) => e && isNum(e.t));", "  const evs = (Array.isArray(raw.events) ? raw.events : []).filter((e) => e);"),
    # R19-4 inputs manifest
    ("m01_manifest_ignores_unlisted", IM, '        elif rel not in want:\n            out.append((rel, "not listed"))', '        elif rel not in want:\n            pass'),
    ("m02_manifest_ignores_hash", IM, "        elif want[rel] != have[rel]:", "        elif False:"),
    # R19-5 engine event basis
    ("b01_engine_not_inferred", PL, "    if key in ENGINE_KEYS or (key == \"stage_sep\" and family == \"starship\"):", "    if key in (\"meco\",):"),
    ("b02_starship_sep_exact", PL, "    if key in ENGINE_KEYS or (key == \"stage_sep\" and family == \"starship\"):", "    if key in ENGINE_KEYS:"),
    ("b03_insights_basis_dropped", B, '            "basis": e.get("basis") if isinstance(e.get("basis"), str) else None,  # round 20 (R19-5)', '            "basis": None,'),
    # R19-7 charts
    ("c01_blank_not_checked", VA, "    return float(a[..., :3].std()) < 0.02", "    return False"),
    ("c02_hash_not_compared", VA, "            if (pb is not None and pa is not None and pb[1] is not None and pb == pa", "            if (pb is not None and pa is not None and pb[0] == pa[0]"),
    ("c03_chart_hash_missing", CH, "                metadata={DATA_KEY: chart_data_sha256(tracks, events, title), \"Software\": None})", "                metadata={\"Software\": None})"),
    # R19-10 engine-out warning
    ("o01_bounds_reported_lost", E, "                   if _is_guard(w.get(\"key\")) and not _fin(w.get(\"t\"))})", "                   if _is_guard(w.get(\"key\"))})"),
]
