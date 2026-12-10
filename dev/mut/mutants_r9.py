"""Round 9 mutants: the new code of round 9 (frozen rule, proper_g coverage, pair swap at
separation) plus the red team's round 9 survivors that still apply (d03, d05). Format:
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
]
