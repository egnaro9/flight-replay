"""Round 24 mutants: the fixes for the round 23 findings (M1 viewer flags and caption, M2 verify_all
criteria, L1 run glyph copies, L2 media outside docs/, L3 what "removed" counts, L4 upper stage
engine check on the stack phase), including the round 23 reviewer's surviving bugs x01, x03, x12
and x13. Format as mutants_r9.
Run with: python dev/mut/run_mutants.py --list mutants_r24"""
VA, RO, HU, MC = "scripts/verify_all.py", "viewer/readout.js", "viewer/hud.js", "scripts/media_check.py"
EN = "flightreplay/insights/engine.py"
M = [
    ("base00", VA, "    return new == readme\n", "    return new == readme\n"),
    # M1 timeline flags and "NEXT:" caption
    ("v01_flag_bare", HU, "      s.textContent = flagText(ev);", "      s.textContent = ev.short;"),
    ("v02_caption_bare", HU, "next ? nextCaption(next) : ''", "next ? 'NEXT: ' + next.short : ''"),
    ("v03_flag_no_bound_mark", RO, "isBound(ev) ? '\\u2265' : ''", "''"),
    ("v04_when_ignores_bound", RO, "  if (!isBound(ev)) return approxTime(ev.key, false) ? 'about ' + c : c;", "  return approxTime(ev.key, false) ? 'about ' + c : c;"),
    ("v05_value_bound_as_time", RO, "(VALUE_BOUND.has(ev.key) ? 'lower bound, largest read sample at ' : 'at or after ')", "'at or after '"),
    ("v06_caption_no_inferred", RO, "  return 'NEXT: ' + [String(ev.short || ''), whenText(ev), isInferred(ev) ? 'inferred' : '']", "  return 'NEXT: ' + [String(ev.short || ''), whenText(ev), '']"),
    ("v07_no_bound_style", HU, "el.className = 'tl-flag' + (ev.bound != null ? ' bound' : '');", "el.className = 'tl-flag';"),
    # M2 verify_all criteria (x01, x03, x12, x13 are the round 23 reviewer's, on the new code)
    ("x01_acc_crit", VA, '    return (rc == 0 and tot["values"] > 0 and tot["read_wrong"] == 0 and tot["filled_wrong"] == 0\n', '    return (rc == 0 and tot["values"] > 0\n'),
    ("x03_block_always", VA, 'step("README results block matches the regenerated report", block_ok(new, readme))', 'step("README results block matches the regenerated report", True)'),
    ("x03b_block_ok_true", VA, "    return new == readme\n", "    return True\n"),
    ("x12_pytest_failed_ok", VA, "    return (rc == 0 and pytest_passed(out) > 0", "    return (pytest_passed(out) > 0"),
    ("x13_deadgate_ignored", VA, 'step("deadgate (no CI check that cannot fail)", tool_ok(rc_dg), last(out_dg))', 'step("deadgate (no CI check that cannot fail)", True, last(out_dg))'),
    ("x13b_tool_ok_true", VA, "    return rc == 0\n", "    return True\n"),
    ("x14_orbit_always", VA, "    assessed, orb_ok = orbit_ok(rc, orb)", "    assessed, orb_ok = True, True"),
    ("x15_holdout_sha", VA, '    return rc == 0 and bool(hold) and bool(hold.get("frozen_sha_ok"))', '    return rc == 0 and bool(hold)'),
    ("x16_mutation_errors", VA, '    return mc["material_kill_rate"] >= 0.95 and mc["errors"] == 0 and mc["baseline_failures"] == 0', '    return mc["material_kill_rate"] >= 0.95 and mc["baseline_failures"] == 0'),
    # L1 run glyph copies
    ("g01_copy_unchecked", VA, '        elif open(src, "rb").read() != open(os.path.join(runs, n, "glyphs.csv"), "rb").read():', '        elif False:'),
    ("g02_step_always", VA, '    step("runs/*/glyphs.csv equal data/glyphs (the readings each run was made from)", not gp,', '    step("runs/*/glyphs.csv equal data/glyphs (the readings each run was made from)", True,'),
    ("g03_missing_ok", VA, "    for n in sorted(set(todo) - set(have)):", "    for n in []:"),
    # L2 media outside docs/
    ("m01_outside_unscanned", MC, '    other = [p for p in media_files(root) if not p.startswith("docs/")]', '    other = []'),
    ("m02_stale_outside_ok", MC, '                out.append((p, "not current outside docs/, where no caption is shown: delete it"))', '                pass'),
    ("m03_runs_scanned", MC, 'if not r.startswith("runs/") and os.path.isfile', 'if os.path.isfile'),
    # L3 what "removed" counts
    ("r01_no_removed_note", VA, '    L.append(removed_note(acc.get("removed_rows", [])))\n', ''),
    # L4 upper stage engine check
    ("e01_stack_unmasked", EN, "                tr = (tr[0], tr[1], tr[2] & (tr[0] > stack_end))", "                tr = tr"),
    ("e02_no_meco_tail", EN, "    return max(meco) + STACK_TAIL_S if meco else None", "    return max(meco) if meco else None"),
    ("e03_withheld_sep_ignored", EN, '    ev = _dicts(doc, "events") + _dicts(doc, "events_withheld")', '    ev = _dicts(doc, "events")'),
    ("e04_unknown_unmasked", EN, "                tr = (tr[0], tr[1], np.zeros_like(tr[2]))", "                tr = tr"),
]
