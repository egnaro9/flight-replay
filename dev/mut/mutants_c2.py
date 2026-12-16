"""Cold critic 2 mutants: the fixes for M1 (the event panel says "inferred"), M2 (the viewer's event
list, panel rows and insights check moved to viewer/events.js and tested), M3 (past-flight medians use
each baseline flight's current exact time), L1 (MEDIA.json pinned) and L3 (the critic's surviving
latent-branch bugs cc08, cc12, cc15). Format as mutants_r9.
Run with: python dev/mut/run_mutants.py --list mutants_c2"""
EV, RO, IB, IM, TC = ("viewer/events.js", "viewer/readout.js", "flightreplay/insights/build.py",
                      "scripts/inputs_manifest.py", "crosscheck/timeline_check.py")
M = [
    ("base00", EV, "export const INSIGHTS_SCHEMA = 'flightreplay-insights/1';", "export const INSIGHTS_SCHEMA = 'flightreplay-insights/1';"),
    # M1 and M2: viewer/events.js
    ("e01_basis_dropped", EV, "      ev.basis = typeof e.basis === 'string' ? e.basis : null;   // round 20 (R19-5)", "      ev.basis = null;"),
    ("e02_bound_dropped", EV, "      ev.bound = e.bound == null ? null : e.bound;", "      ev.bound = null;"),
    ("e03_item_no_basis", EV, "          basis: ev.basis, window: ev.window },", "          window: ev.window },"),
    ("e04_item_no_bound", EV, "    ev: { key: ev.key, label: ev.label, t: ev.t, value: ev.value, vehicle: ev.vid, bound: ev.bound,", "    ev: { key: ev.key, label: ev.label, t: ev.t, value: ev.value, vehicle: ev.vid,"),
    ("e05_key_only", EV, "    ins: list.find((x) => x && x.key === ev.key && same(x.vehicle, ev.vid)),", "    ins: list.find((x) => x && x.key === ev.key),"),
    ("e06_hash_skipped", EV, "  return doc.telemetry_sha256 === telemetryHex ? doc : null;", "  return doc;"),
    ("e07_schema_skipped", EV, "  if (!doc || doc.schema !== INSIGHTS_SCHEMA || !Array.isArray(doc.events)) return null;", "  if (!doc || !Array.isArray(doc.events)) return null;"),
    ("e08_no_withheld_rows", EV, "    if (x && x.tag === 'withheld') {", "    if (false) {"),
    ("e09_window_dropped", EV, "      ev.window = Array.isArray(e.window) ? e.window.slice(0, 2) : null;   // round 25 (R24 L7)", "      ev.window = null;"),
    ("e10_no_time_filter", EV, "    .filter((e) => e && isNum(e.t) && e.t >= tStart && e.t <= tEnd)", "    .filter((e) => e && isNum(e.t))"),
    ("e11_panel_ignores_ev_basis", RO, "    const inferred = isInferred(ev) || isInferred(ins);", "    const inferred = isInferred(ins);"),
    # M3: insights past-flight baseline
    ("p01_frozen_times", IB, "            pairs.append((n, now))", "            pairs.append((n, x))"),
    ("p02_bound_kept", IB, "            if e.get(\"bound\") is None:\n                return float(e[\"t\"]), None", "            if True:\n                return float(e[\"t\"]), None"),
    ("p03_withheld_kept", IB, "        if now is None:\n            out[\"dropped\"].append", "        if now is None and False:\n            out[\"dropped\"].append"),
    ("p04_any_vehicle", IB, "        if isinstance(e, dict) and e.get(\"key\") == key and e.get(\"vehicle\") == vehicle and _num(e.get(\"t\")):", "        if isinstance(e, dict) and e.get(\"key\") == key and _num(e.get(\"t\")):"),
    ("p05_unchecked_unlisted", IB, "            out[\"unchecked\"].append(n)", "            pass"),
    ("p06_drop_note_lost", IB, "    if out[\"dropped\"]:\n        head.append(", "    if False:\n        head.append("),
    ("p07_peer_missing_dropped", IB, "        if pdoc is None:\n            pairs.append((n, x))", "        if pdoc is None:\n            continue"),
    ("p08_viewer_drop_text", RO, "  if (!d.length) return '';", "  return '';"),
    # L1
    ("m01_media_unpinned", IM, '"data/MEDIA.json"', '"data/MEDIA.json.unused"'),
    # L3 the critic's surviving latent-branch bugs
    ("cc08_bound_callout_diff", TC, "round(dt - c[\"mission_t\"], 1) if (exact and c) else None", "round(dt - c[\"mission_t\"], 1) if (d and c) else None"),
    ("cc12_last_meco", RO, "mine.reduce((a, b) => (b.value > a.value ? b : a)) : mine.reduce((a, b) => (b.t < a.t ? b : a));", "mine.reduce((a, b) => (b.value > a.value ? b : a)) : mine[mine.length - 1];"),
    ("cc15_indicative_lost", IB, "            notes.append(\"event is a lower bound, offset is indicative only\")", "            pass"),
]
