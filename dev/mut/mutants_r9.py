"""Round 9 mutants: the new code of round 9 (frozen rule, proper_g coverage, pair swap at
separation) plus the red team's round 9 survivors that still apply (d03, d05), and round 10
(n01-n08: smoothing-window support, the end rule, extremes on frozen samples, cut-off apogee; n09-n14 edge-local detector support; r01-r03 red team survivors; v01-v03 V1). Format:
(id, file, exact snippet, replacement). Run with dev/mut/run_mutants.py."""
P, G, V, PL = "flightreplay/physics.py", "flightreplay/gate.py", "flightreplay/vehicles.py", "flightreplay/pipeline.py"
M = [
    ("base00", P, "STILL_S = 5 ", "STILL_S = 5 "),
    # constants
    ("f01_still_s_6", P, "STILL_S = 5 ", "STILL_S = 6 "),
    ("f02_still_s_4", P, "STILL_S = 5 ", "STILL_S = 4 "),
    ("f03_still_v_1", P, "STILL_V_KMH = 2.0 ", "STILL_V_KMH = 1.0 "),
    ("f04_still_v_3", P, "STILL_V_KMH = 2.0 ", "STILL_V_KMH = 3.0 "),
    ("f05_still_gap_3", P, "STILL_GAP_S = 2 ", "STILL_GAP_S = 3 "),
    ("f06_ground_005", P, "GROUND_ALT_KM = 0.1 ", "GROUND_ALT_KM = 0.05 "),
    ("f07_resume_v_8", P, "RESUME_V_KMH = 2 * (STILL_V_KMH + 1)", "RESUME_V_KMH = 2 * (STILL_V_KMH + 2)"),
    # run detection
    ("f08_run_gt", P, "        if t[last] - t[p] >= STILL_S:", "        if t[last] - t[p] > STILL_S:"),
    ("f09_run_gap_ignored", P, "            if t[nxt] - t[last] > STILL_GAP_S:\n                break", "            if False:\n                break"),
    ("f10_range_ge", P, "            if nhi - nlo > tol:", "            if nhi - nlo >= tol:"),
    # rule A
    ("f11_first_sample_frozen", P, "            if not _resumes(tv, vv, b, mt, h, h_ok):\n                v_frozen[run[1:]] = True", "            if not _resumes(tv, vv, b, mt, h, h_ok):\n                v_frozen[run] = True"),
    ("f12_no_ground_exempt", P, "            if np.max(np.abs(rv)) <= STILL_V_KMH and (hs.size == 0 or np.all(hs <= GROUND_ALT_KM)):\n                continue", "            if False:\n                continue"),
    ("f13_ground_any_alt", P, "and (hs.size == 0 or np.all(hs <= GROUND_ALT_KM)):", ":"),
    ("f14_resume_always", P, "            if not _resumes(tv, vv, b, mt, h, h_ok):", "            if False:"),
    ("f15_resume_never", P, "    c = b + 1\n    if c >= len(tv)", "    return False\n    c = b + 1\n    if c >= len(tv)"),
    ("f16_resume_no_jump_check", P, " or abs(vv[c] - vv[b]) > RESUME_V_KMH:", ":"),
    ("f17_resume_no_gap_check", P, " or tv[c] - tv[b] > STILL_GAP_S or", " or"),
    ("f18_resume_no_alt_check", P, "        if abs(h1 - h0) > 2 * alt_step([h0, h1]) + 1e-9:\n            return False", "        if False:\n            return False"),
    ("f19_alt_inconsistent_ignored", P, "                if dh > allow + _EPS:\n                    v_frozen[run[1:]] = True\n                    continue", "                if False:\n                    v_frozen[run[1:]] = True\n                    continue"),
    ("f20_alt_allow_x100", P, "                if dh > allow + _EPS:", "                if dh > 100 * allow + _EPS:"),
    ("f21_flat_alt_not_frozen", P, "                if flat:\n                    h_frozen", "                if False:\n                    h_frozen"),
    ("f22_flat_always", P, "            flat = hs.size < 2 or np.max(hs) == np.min(hs)", "            flat = True"),
    # rule B
    ("f23_ruleB_off", P, "            if any(r is not None and abs(r) > limit for r in (r_in, r_out)):", "            if False:"),
    ("f24_ruleB_limit_x10", P, "            limit = step / STILL_S + A_V_KMS2 * STILL_S / 2.0", "            limit = 10 * (step / STILL_S + A_V_KMS2 * STILL_S / 2.0)"),
    ("f25_ruleB_no_ground", P, "            if np.max(rh) <= GROUND_ALT_KM:\n                continue", "            if False:\n                continue"),
    # glue
    ("f26_derived_keeps_frozen", P, '            x[out[c].to_numpy(object).astype(str) == "frozen"] = np.nan', "            pass"),
    ("f27_no_mark_frozen", PL, "    return derived(mark_frozen(d)), fl", "    return derived(d), fl"),
    ("f28_no_frozen_warning", PL, "        if st.any():\n            mts = ", "        if False:\n            mts = "),
    # gate: proper_g coverage
    ("f29_pg_reason_off", G, "            or _pg_reason(ev, tracks[name], family, before, after))", "            or None)"),
    ("f30_pg_overlay_not_exempt", G, '    if ev["key"] == "stage_sep" and family == "falcon":\n        return None', '    if False:\n        return None'),
    # vehicles / pipeline: pair swap at separation (F4)
    ("f31_dual_after_kept", V, "        v1[i] = h1[i] = v2[i] = h2[i] = np.nan", "        pass"),
    ("f32_dual_after_any_alt", V, "        one_alt = np.isfinite(l2) != np.isfinite(r2)", "        one_alt = np.isfinite(l2) | ~np.isfinite(l2)"),
    ("f33_dual_after_no_alt_cond", V, "        one_alt = np.isfinite(l2) != np.isfinite(r2)", "        one_alt = ~np.isfinite(r2)"),
    ("f34_no_withhold", PL, "        if dual_after:\n            why", "        if False:\n            why"),
    ("d03_dual_gap_min", V, "    dual_gap = float(np.max(np.abs(r1[dual] - l1[dual])))", "    dual_gap = float(np.min(np.abs(r1[dual] - l1[dual])))"),
    ("d05_dual_cinema", V, "        dual = ~cin & ~after & l1_int", "        dual = ~after & l1_int"),
    # round 10
    ("n01_end_rule_any_finite", G, "    ok = supported(d)\n    if not ok.any():\n        return None, None", "    ok = np.isfinite(pd.to_numeric(d[\"proper_g\"], errors=\"coerce\").to_numpy(dtype=float))\n    if not ok.any():\n        return None, None"),
    ("n02_no_trailing_still", P, "    tail = trailing_still(d)\n", "    tail = np.zeros(n, bool)\n"),
    ("n04_alt_support_3", P, "SUPPORT_H_S = ALT_RATE_WIN // 2 + GAMMA_SMOOTH_S // 2", "SUPPORT_H_S = 3"),
    ("n05_covered_no_gap", P, "    return bool(w.size == 1 or np.max(np.diff(w)) <= GAP_S)", "    return True"),
    ("n06_extremes_on_frozen", P, "                x[d[c].to_numpy(object).astype(str) == \"frozen\"] = np.nan\n        if np.isfinite(v).any():", "                pass\n        if np.isfinite(v).any():"),
    ("n07_no_cutoff_apogee", P, "            elif i > fin[0] + 5:", "            elif False:"),
    ("n08_covered_edge_3", P, "    if w.size == 0 or w[0] - (t - half) > 1.0 + 1e-9 or (t + half) - w[-1] > 1.0 + 1e-9:", "    if w.size == 0 or w[0] - (t - half) > 3.0 + 1e-9 or (t + half) - w[-1] > 3.0 + 1e-9:"),
    # round 10, 5:07 PM and 5:15 PM briefs: edge-local detector support, red team survivors, V1
    ('n09_edge_check_off', 'flightreplay/physics.py', '            if bad:\n                w["i"] = None', '            if False:\n                w["i"] = None'),
    ('n10_recovery_event_only', 'flightreplay/physics.py', '        return list(range(i, min(i + SUSTAIN_S, n)))', '        return [i]'),
    ('n11_no_confirming_sample', 'flightreplay/physics.py', '    return [i] if j is None else [i, j]', '    return [i]'),
    ('n12_meco_confirm_seco_lo', 'flightreplay/physics.py', '    lo = MECO_LO if fn is walk_meco else SECO_LO', '    lo = SECO_LO'),
    ('n13_detector_alt_support', 'flightreplay/physics.py', '    return supported(d, alt=False)\n', '    return supported(d, alt=True)\n'),
    ('n14_seco_no_support', 'flightreplay/physics.py', 'w = on_usable(walk_seco, mt, pg, usable(d, taint), sup=_detector_support(d))', 'w = on_usable(walk_seco, mt, pg, usable(d, taint))'),
    ('r01_resumes_one_step', 'flightreplay/physics.py', '        if abs(h1 - h0) > 2 * alt_step([h0, h1]) + 1e-9:', '        if abs(h1 - h0) > 1 * alt_step([h0, h1]) + 1e-9:'),
    ('r02_slope_win_3', 'flightreplay/physics.py', 'SLOPE_WIN_S = 6.0 ', 'SLOPE_WIN_S = 3.0 '),
    ('r03_derived_keeps_frozen_alt', 'flightreplay/physics.py', '    for c, x in (("speed_status", v), ("alt_status", h)):\n        if c in out:', '    for c, x in (("speed_status", v),):\n        if c in out:'),
    ('v01_broken_readers_installed_pkg', 'validation/broken_readers.py', 'sys.path.insert(0, ROOT)\nimport accuracy', 'import accuracy'),
    ('v02_mutation_suite_installed_pkg', 'validation/mutation_suite.py', 'sys.path.insert(0, ROOT)   # round 10 (V1)', 'pass   # round 10 (V1)'),
    ('v03_verify_env_off', 'scripts/verify_all.py', 'text=True, env=env, **kw)', 'text=True, **kw)'),
    # round 10 final report (6:03 PM): N3 rule C, N4 rule 7f, O4 general
    # round 11 (8:42 PM): rule C is now unresolved flat runs (replaces the round 10 catch-up mutants)
    ('c01_flat_rule_off', 'flightreplay/physics.py', '            v_frozen[vi[a + 1:b + 1]] = True\n\n    # ---- B.', '            pass\n\n    # ---- B.'),
    ('c02_flat_res_10', 'flightreplay/physics.py', 'FLAT_RES_KMH = 50.0', 'FLAT_RES_KMH = 10.0'),
    ('c03_one_sample_after', 'flightreplay/physics.py', '    if b + 3 > len(t) - 1:', '    if b + 1 > len(t) - 1:'),
    ('c04_slot_ignored', 'flightreplay/physics.py', 'if t[k] - t[k - 1] > STILL_GAP_S or (slot is not None and slot[k] != slot[b]):', 'if t[k] - t[k - 1] > STILL_GAP_S:'),
    ('c05_freeze_run_start', 'flightreplay/physics.py', '            v_frozen[vi[a + 1:b + 1]] = True\n\n    # ---- B.', '            v_frozen[vi[a:b + 1]] = True\n\n    # ---- B.'),
    ('c06_coast_always_confirmed', 'flightreplay/physics.py', '    return abs(a_p) <= SECO_LO * G0', '    return True'),
    ('c07_two_samples_by_slope', 'flightreplay/physics.py', '        return abs(float(x[1] - x[0])) <= FLAT_RES_KMH', '        return abs(float(x[1] - x[0])) <= FLAT_RATE_KMHS'),
    ('c08_no_jump_test', 'flightreplay/physics.py', '    return bool(lo <= r0 <= hi)', '    return True'),
    ('c09_no_altitude_change_needed', 'flightreplay/physics.py', 'if float(np.max(hs) - np.min(hs)) < 2 * alt_step(hs) - 1e-9:', 'if False:'),
    ('c10_no_landing_exemption', 'flightreplay/physics.py', ' or (hg.size and np.all(hg <= GROUND_ALT_KM)):', ':'),
    ('g01_rival_off', 'flightreplay/gate.py', '            or _rival_reason(times, vals, m, t))', '            or None)'),
    ('g02_rival_rel_1pct', 'flightreplay/gate.py', 'RIVAL_REL = 0.02', 'RIVAL_REL = 0.01'),
    ('g03_rival_window_ignores_level', 'flightreplay/gate.py', '    while b < len(times) - 1 and near[b + 1] and times[b + 1] - times[b] <= GAP_S:', '    while b < len(times) - 1 and times[b + 1] - times[b] <= GAP_S:'),
    ('o01_unlisted_extremes_off', 'flightreplay/pipeline.py', '        ev_withheld += unlisted_extremes(ev, ev_withheld, vehicles)\n', ''),
]
