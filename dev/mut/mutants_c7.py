"""Cold critic 7 mutants: the fixes for L1 (whole-km altitude in the hover readout and the chart
header), L2 (the "now" caption and the pop-up notices carry the event's qualifiers), L3 (the README
lock covers validation/results/*.csv), L4 (a picture embedded in a text file as a data: URI is a
media file), L5 (the "[threshold at the 3 s floor]" note is tested; critic 7's own x02) and L6 (the
planted-bug snapshot is a git checkout; a base00 run that skips a test fails). Format as mutants_r9.
Run with: python dev/mut/run_mutants.py --list mutants_c7"""
HU, RO, CH, RL, MC, RM = (
    "viewer/hud.js", "viewer/readout.js", "viewer/charts.js", "scripts/readme_lock.py",
    "scripts/media_check.py", "dev/mut/run_mutants.py")
M = [
    ("base00", HU, "const G_MAX = 6;", "const G_MAX = 6;"),
    # L1: whole km
    ("a01_readout_decimal", RO, "  const text = def.key === 'alt_km' ? kmText(value) : value.toFixed(def.digits);",
     "  const text = value.toFixed(def.digits);"),
    ("a02_chart_decimal", CH, "fmt: (x, v, t) => (wholeKmAt(v, t) ? fmtInt(x) : x.toFixed(1))",
     "fmt: (x, v, t) => x.toFixed(1)"),
    ("a03_chart_no_vehicle", CH, "        txt = def.fmt(val, v, t);", "        txt = def.fmt(val);"),
    ("a04_readout_whole_any", RO, "  const text = def.key === 'alt_km' ? kmText(value) : value.toFixed(def.digits);",
     "  const text = def.key === 'alt_km' ? fmtThousands(value) : value.toFixed(def.digits);"),
    # L2: qualifiers on the caption and the pop-up notices
    ("b01_caption_title", HU, "let capNow = now ? nowCaption(now) :", "let capNow = now ? now.title :"),
    ("b02_no_inferred", RO, "  if (isInferred(ev)) q.push('inferred');\n", ""),
    ("b03_no_approx", RO, "  if (approxTime(ev.key, isBound(ev))) q.push('time approximate');\n", ""),
    ("b04_toast_clock", HU, "esc(toastWhen(ev) || fmtClock(ev.t, false))", "fmtClock(ev.t, false)"),
    ("b05_toast_no_note", RO, "[whenText(ev), timingNote(ev.key, isBound(ev), ev.window)]", "[whenText(ev)]"),
    ("b06_no_bound", RO, "  if (isBound(ev) && !titleSaysBound(ev)) q.push(", "  if (false) q.push("),
    ("b07_bound_twice", RO, "  if (isBound(ev) && !titleSaysBound(ev)) q.push(", "  if (isBound(ev)) q.push("),
    # L3: the lock covers the csv rows
    ("c01_csv_unlocked", RL, ', "validation/results/*.csv")', ")"),
    # L4: embedded pictures
    ("d01_embedded_ignored", MC, "            return embedded_media(fh.read())", "            return False"),
    ("d02_inline_svg_ignored", MC, '|,\\s*(?:%3Csvg|<svg))"', ')"'),
    ("d03_long_payload_only", MC, ";base64,[A-Za-z0-9+/]{32}", ";base64,[A-Za-z0-9+/]{3200}"),
    ("d04_scan_nothing", MC, "EMBED_SCAN_MAX = 64 * 1024 * 1024", "EMBED_SCAN_MAX = 0"),
    # L5: the floor note (critic 7's x02)
    ("e01_floor_note_gone", HU, "if (f.floor_bound) tail += ' [threshold at the 3 s floor]';",
     "if (false) tail += ' [threshold at the 3 s floor]';"),
    # L6: the harness
    ("f01_skips_pass", RM, '    if name == "base00" and "skipped" in last:', "    if False:"),
    ("f02_snapshot_not_git", RM, '    subprocess.run(["git", "init", "-q"], cwd=dst, check=True)\n'
     '    subprocess.run(["git", "add", "-A"], cwd=dst, check=True)\n', ""),
]
