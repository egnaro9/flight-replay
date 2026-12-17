"""Round 23 mutants: the fixes for the round 22 findings (M1, M2, L1 to L3), the round 22 reviewer's
surviving bugs rt01, rt02 and rt08, and the numeric pin that makes GitHub's CI regenerate the
committed outputs. Format as mutants_r9.
Run with: python dev/mut/run_mutants.py --list mutants_r23"""
VA, CH, PL, HO = "scripts/verify_all.py", "flightreplay/charts.py", "flightreplay/pipeline.py", "validation/holdout_r1.py"
NE, RF, OC, IB = "scripts/numeric_env.py", "scripts/readme_fragments.py", "crosscheck/orbit_check.py", "flightreplay/insights/build.py"
NU, GL, PH = "flightreplay/numeric.py", "flightreplay/glyphs.py", "flightreplay/physics.py"
M = [
    ("base00", CH, 'CHART_RC = {"font.family": ["DejaVu Sans"]}', 'CHART_RC = {"font.family": ["DejaVu Sans"]}'),
    # M1 colour, pixel for pixel
    ("c01_grey_pixels", VA, "    return a[..., :3]\n", "    return np.repeat(a[..., :3].mean(axis=2)[..., None], 3, axis=2)\n"),
    ("c02_tolerant_by_default", VA, "def same_chart(pb, pa, tolerant=False):", "def same_chart(pb, pa, tolerant=True):"),
    ("c03_exact_always_true", VA, "        return bool(np.array_equal(pb[2], pa[2]))", "        return True"),
    ("c04_tolerance_not_passed", VA, "png_state(os.path.join(ROOT, rel)), tolerant):", "png_state(os.path.join(ROOT, rel)), True):"),
    ("c05_flag_ignored", VA, "compare_trees(before, after, png_before, a.chart_tolerance)", "compare_trees(before, after, png_before, True)"),
    # L1 the machine's matplotlib settings
    ("l01_no_default_style", CH, '    with matplotlib.style.context("default"), matplotlib.rc_context(CHART_RC):', '    with matplotlib.rc_context(CHART_RC):'),
    # L3 inferred labels on the chart
    ("l03_no_inferred_note", CH, '        note += " inferred"', "        pass"),
    # M2 frozen holdout code (rt01, rt02 of the round 22 reviewer)
    ("h01_pin_ignored", HO, "    if sha_list_sha256(freeze) != pin:", "    if False:"),
    ("h02_changed_ignored", HO, "        if hashlib.sha256(open(f, \"rb\").read()).hexdigest() != h.lower():", "        if False:"),
    ("h03_unlisted_ok", HO, "            if f.endswith(\".py\") and os.path.realpath(os.path.join(d, f)) not in listed:", "            if False:"),
    ("h04_empty_ok", HO, "    if not listed:\n        probs.append(\"SHA256 lists no files\")", "    if False:\n        probs.append(\"SHA256 lists no files\")"),
    ("h05_prose_silent", RF, '        raise ProseMismatch("the frozen holdout has no wrong values, but the README goes on to describe them")', '        return "no wrong values"'),
    ("h06_prose_error_swallowed", RF, "            unknown.append(f\"{name} ({e})\")", "            pass"),
    # rt08 typed GCAT orbit
    # round 26 (critic 3 L4): the GCAT orbit moved to crosscheck/gcat_orbits.json
    ("o01_gcat_orbit", "crosscheck/gcat_orbits.json", '"perigee_km": 245,\n      "apogee_km": 256,', '"perigee_km": 255,\n      "apogee_km": 266,'),
    # L2 pre-cutoff state
    ("o02_alt_read_fitted", OC, "        out[\"pre_cutoff_alt_read_km\"] = sorted({round(float(x), 1) for x in ra})", "        out[\"pre_cutoff_alt_read_km\"] = [round(hkm, 1)]"),
    ("o03_speed_range_median", OC, "        out[\"pre_cutoff_speed_range_kmh\"] = [round(float(post.speed_kmh.min()), 1), round(float(post.speed_kmh.max()), 1)]", "        out[\"pre_cutoff_speed_range_kmh\"] = [round(vE * 3600, 1)] * 2"),
    # CI: one numeric code path and outputs without last-bit noise
    ("n01_pin_v3", NE, '    "NPY_DISABLE_CPU_FEATURES": "X86_V3 X86_V4 AVX512_ICL AVX512_SPR",', '    "NPY_DISABLE_CPU_FEATURES": "X86_V4 AVX512_ICL AVX512_SPR",'),
    ("n02_pin_threads", NE, '    "OPENBLAS_NUM_THREADS": "1",', '    "OPENBLAS_NUM_THREADS": "4",'),
    ("n03_problems_empty", NE, "    return probs\n", "    return []\n"),
    ("n04_verify_no_pin_step", VA, "    step(\"one numeric code path (numpy x86-64-v2 baseline, one BLAS thread)\", not np_probs,", "    step(\"one numeric code path (numpy x86-64-v2 baseline, one BLAS thread)\", True,"),
    ("n05_csv_unrounded", PL, "            out[c] = out[c].round(CSV_DECIMALS.get(c, CSV_DEFAULT_DECIMALS)) + 0.0", "            out[c] = out[c]"),
    ("n06_csv_negative_zero", PL, "            out[c] = out[c].round(CSV_DECIMALS.get(c, CSV_DEFAULT_DECIMALS)) + 0.0", "            out[c] = out[c].round(CSV_DECIMALS.get(c, CSV_DEFAULT_DECIMALS))"),
    ("n07_json_negative_zero", PL, "    return [round(float(a), nd) + 0.0 if np.isfinite(a) else None for a in x]", "    return [round(float(a), nd) if np.isfinite(a) else None for a in x]"),
    ("n08_insights_negative_zero", IB, "        return round(f, ROUND_DIGITS) + 0.0 if math.isfinite(f) else None", "        return round(f, ROUND_DIGITS) if math.isfinite(f) else None"),
    # CI: no BLAS or LAPACK in the pipeline (flightreplay/numeric.py)
    ("n09_savgol_edge_shift", NU, "        q = window - half + p\n", "        q = window - half + p - 1\n"),
    ("n10_polyfit_unscaled", NU, "    coef = [c / s for c, s in zip(solve(ys), scale)]", "    coef = solve(ys)"),
    ("n11_glyph_blas", GL, "    sc = numeric.rows_dot(vec, v)", "    sc = vec @ v"),
    ("n12_physics_scipy_savgol", PH, "            d[i:j] = numeric.savgol_rate(y[i:j], w, SG_POLY, delta=1.0)", "            d[i:j] = __import__(\"scipy.signal\", fromlist=[\"x\"]).savgol_filter(y[i:j], w, SG_POLY, deriv=1, delta=1.0)"),
    ("n13_polyfit_no_rank_check", NU, "    if rmax == 0.0 or min(abs(cols[k][k]) for k in range(m)) <= n * 2.2e-16 * rmax:", "    if False:"),
    ("n14_savgol_interior_pos", NU, "sg_weights(window, polyorder, half), y, 0, n - 2 * half)", "sg_weights(window, polyorder, half + 1), y, 0, n - 2 * half)"),
]
