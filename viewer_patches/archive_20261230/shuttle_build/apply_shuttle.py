#!/usr/bin/env python3
"""Apply the NASA Space Shuttle planned-ascent replays to a site tree.

Usage:
  apply_shuttle.py <tree> <build-tag>

The build tag may be passed as v=20261230j or 20261230j.
Idempotent. Does not deploy.

Adds the ready Shuttle flights from payload/ to data/index.json and data/, adds viewer
support for the family "shuttle" (badge NASA SPACE SHUTTLE, picker group, Falcon catch-all
exclusion, family allow list, colours, stack height 56.14 m, planned-trajectory chip,
subtitle and disclaimer line). JS edits are additive insertions that leave the anchor
strings used by apply_h3.py unchanged, so the two scripts can run in either order.
Writes the patched verifier verify_stage_shuttle.py beside this script.
"""
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PAYLOAD = os.path.join(HERE, "payload")

FLIGHTS = [
    "sts-1", "sts-2", "sts-29", "sts-30", "sts-31", "sts-32", "sts-34", "sts-35", "sts-37",
    "sts-39", "sts-40", "sts-41", "sts-42", "sts-43", "sts-44", "sts-45", "sts-46", "sts-47",
    "sts-48", "sts-49", "sts-52", "sts-53", "sts-121", "sts-119", "sts-135",
]
HELD = {"sts-50": "Press kit table prints altitudes 55,799 ft at SRB separation, 63,636 ft at MECO and 62,770 ft at Zero Thrust, far below the neighbouring rows and other flights (about 155,000 ft and 364,000 ft). The printed values are not repaired."}
REPORT_FAMILIES = ("saturnv", "sls", "saturn1", "saturnib", "gemini", "atlascentaur")
STACK_KM = 0.05614  # Space Shuttle stack height 184 ft 2.4 in = 56.14 m

def die(msg):
    raise SystemExit(msg)

def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()

def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)

def insert_once(text, marker, present, make_new, label):
    """If present is already in text, do nothing. Otherwise replace the single marker with make_new(marker)."""
    if present in text:
        return text
    n = text.count(marker)
    if n != 1:
        die("marker for %s found %d times: %s" % (label, n, marker[:100]))
    return text.replace(marker, make_new(marker), 1)

def patch_hud(text):
    # subtitle chip text
    marker = ") ? 'NASA flight report' : 'webcast overlay';"
    def sub(m):
        return ") ? 'NASA flight report' : 'webcast overlay';"
    if "'NASA planned ascent (pre-launch)'" not in text:
        n = text.count(marker)
        if n != 1:
            die("hud subtitle marker count %d" % n)
        line_start = text.rfind("\n", 0, text.find(marker)) + 1
        line_end = text.find("\n", text.find(marker))
        line = text[line_start:line_end]
        new_line = ("    if (F && F.family === 'shuttle') { const chSubS = document.querySelector('.ch-sub'); if (chSubS) chSubS.textContent = 'NASA planned ascent (pre-launch)'; }\n")
        text = text[:line_end] + "\n" + new_line.rstrip("\n") + text[line_end:]

    text = insert_once(text, "falcon: 'FALCON 9'", "shuttle: 'NASA SPACE SHUTTLE'",
                       lambda m: "shuttle: 'NASA SPACE SHUTTLE', " + m, "hud badge")

    marker = "    addGroup('NASA Atlas-Centaur', items.filter((it) => it.family === 'atlascentaur').sort(byNewest));\n"
    text = insert_once(text, marker, "addGroup('NASA Space Shuttle'",
                       lambda m: m + "    addGroup('NASA Space Shuttle', items.filter((it) => it.family === 'shuttle').sort(byNewest));\n",
                       "hud picker group")

    text = insert_once(text, "it.family !== 'newglenn'", "it.family !== 'shuttle'",
                       lambda m: "it.family !== 'shuttle' && " + m, "hud falcon catch-all")

    # planned chip, before the NASA flight report branch
    marker = "    } else if (F.meta && F.meta.data_source_type === 'nasa_flight_report') {\n      ab.hidden = false;\n      ab.className = 'badge anomaly verified';\n      ab.textContent = 'NASA FLIGHT REPORT';"
    planned_branch = ("    } else if (F.family === 'shuttle' || (F.meta && F.meta.planned_trajectory)) {\n"
                      "      ab.hidden = false;\n"
                      "      ab.className = 'badge anomaly verified';\n"
                      "      ab.textContent = 'NASA PLANNED TRAJECTORY';\n"
                      "      ab.title = String((F.meta && F.meta.planned_note) || 'NASA planned ascent (pre-launch), not measured flight data.');\n")
    if "ab.textContent = 'NASA PLANNED TRAJECTORY';" not in text:
        if text.count(marker) != 1:
            die("hud chip marker count %d" % text.count(marker))
        text = text.replace(marker, planned_branch + marker, 1)

    # disclaimer line: planned note
    marker = "        discEl.textContent = (F.meta && F.meta.checkpoint_note)"
    if "F.meta.planned_note)\n          ? F.meta.planned_note" not in text:
        if text.count(marker) != 1:
            die("hud disclaimer marker count %d" % text.count(marker))
        text = text.replace(marker, "        discEl.textContent = (F.meta && F.meta.planned_note)\n          ? F.meta.planned_note\n          : (F.meta && F.meta.checkpoint_note)", 1)
    return text

def patch_app(text):
    text = insert_once(text, "  saturnv:  { first: '#ffaa44', upper: '#7ad4ff' },\n", "  shuttle:  { first:",
                       lambda m: m + "  shuttle:  { first: '#ffaa44', upper: '#7ad4ff' },\n", "app colors")
    text = insert_once(text, "rawFam === 'saturnv'", "rawFam === 'shuttle'",
                       lambda m: "rawFam === 'shuttle' || " + m, "app family allow list")
    return text

def patch_globe(text):
    return insert_once(text, "saturnv: 0.1106", "shuttle: 0.05614",
                       lambda m: m + ", shuttle: 0.05614", "globe stack height")

def update_counts(tree, total, webcast, reports, shuttle):
    nasa = reports + shuttle
    cat_path = os.path.join(tree, "flights", "index.html")
    cat = read(cat_path)
    cat2, n = re.subn(
        r'"description": "Catalog of \d+ Starship, Falcon 9, Rocket Lab Electron, and Blue Origin New Glenn launch telemetry replays extracted from public webcast overlays\.[^"]*"',
        '"description": "Catalog of %d Starship, Falcon 9, Rocket Lab Electron, and Blue Origin New Glenn launch telemetry replays extracted from public webcast overlays. Plus %d NASA flight-report replays and %d NASA Space Shuttle planned-ascent replays in the 3D viewer, %d flights total."' % (webcast, reports, shuttle, total),
        cat, count=1)
    if n != 1:
        die("catalog JSON-LD description not found")
    cat = cat2

    phrase_old = r"plus \d+ NASA flight-report replays \(Artemis I, Saturn V, Saturn I, Saturn IB, Gemini-Titan II and Atlas-Centaur\)( in the 3D viewer, \d+ total)?"
    def phrase(m):
        tail = " in the 3D viewer, %d total" % total if m.group(1) else ""
        return ("plus %d NASA flight-report replays (Artemis I, Saturn V, Saturn I, Saturn IB, Gemini-Titan II and Atlas-Centaur) and %d NASA Space Shuttle planned-ascent replays" % (reports, shuttle)) + tail

    def sub_counts(text):
        text = re.sub(r"(plus \d+ NASA flight-report replays(?: \([^)]*\))?)(?: and \d+ NASA Space Shuttle planned-ascent replays)+", r"\1", text)
        text = re.sub(phrase_old, phrase, text)
        text = re.sub(r"plus (\d+) NASA flight-report replays \((\d+) flights total\)",
                      lambda m: "plus %s NASA flight-report replays and %d NASA Space Shuttle planned-ascent replays (%d flights total)" % (m.group(1), shuttle, total), text)
        text = re.sub(r"Plus \d+ NASA in 3D \(\d+ total\)", "Plus %d NASA in 3D (%d total)" % (nasa, total), text)
        text = re.sub(r"(\d+) flights total", lambda m: "%d flights total" % total, text)
        text = re.sub(r"Open 3D Viewer \(\d+ Flights\)", "Open 3D Viewer (%d Flights)" % total, text)
        text = re.sub(r", \d+ Flights", lambda m: ", %d Flights" % total, text)
        text = re.sub(r"for \d+ flights across", "for %d flights across" % total, text)
        text = re.sub(r"Covers \d+ flights", "Covers %d flights" % total, text)
        return text

    write(cat_path, sub_counts(cat))
    for rel in ("index.html", "404.html", "llms.txt"):
        p = os.path.join(tree, rel)
        if os.path.exists(p):
            write(p, sub_counts(read(p)))

def bump_tag(tree, tag):
    tag = tag[2:] if tag.startswith("v=") else tag
    if not re.fullmatch(r"2026\d{4}[a-z]", tag):
        die("bad build tag: " + tag)
    n = 0
    for root, dirs, files in os.walk(tree):
        for fn in files:
            if not fn.endswith((".html", ".js", ".css")):
                continue
            p = os.path.join(root, fn)
            rel = os.path.relpath(p, tree)
            if rel.startswith("flights" + os.sep) and rel.count(os.sep) >= 2:
                continue
            text = read(p)
            new = re.sub(r"v=2026\d{4}[a-z]", "v=" + tag, text)
            if new != text:
                write(p, new)
                n += 1
    return tag, n

def write_verify(tree):
    base = "/workspace/flight-replay-archive/early_nasa_build/verify_stage_early_nasa.py"
    text = read(base)
    old = '("saturnv", "sls", "saturn1", "saturnib", "gemini", "atlascentaur")]'
    if text.count(old) != 1:
        die("verify family list not found")
    text = text.replace(old, '("saturnv", "sls", "saturn1", "saturnib", "gemini", "atlascentaur", "shuttle")]', 1)
    anchor = "viewer_bad = []\n"
    undo = '''def _undo_shuttle_viewer(name, text):
    """Remove the Shuttle viewer additions so the rest can be compared with the base."""
    nl = chr(10)
    pairs = {
        "hud.js": [
            (nl + "    if (F && F.family === 'shuttle') { const chSubS = document.querySelector('.ch-sub'); if (chSubS) chSubS.textContent = 'NASA planned ascent (pre-launch)'; }", ""),
            ("shuttle: 'NASA SPACE SHUTTLE', ", ""),
            ("    addGroup('NASA Space Shuttle', items.filter((it) => it.family === 'shuttle').sort(byNewest));" + nl, ""),
            ("it.family !== 'shuttle' && ", ""),
            ("    } else if (F.family === 'shuttle' || (F.meta && F.meta.planned_trajectory)) {" + nl + "      ab.hidden = false;" + nl + "      ab.className = 'badge anomaly verified';" + nl + "      ab.textContent = 'NASA PLANNED TRAJECTORY';" + nl + "      ab.title = String((F.meta && F.meta.planned_note) || 'NASA planned ascent (pre-launch), not measured flight data.');" + nl, ""),
            ("(F.meta && F.meta.planned_note)" + nl + "          ? F.meta.planned_note" + nl + "          : (F.meta && F.meta.checkpoint_note)", "(F.meta && F.meta.checkpoint_note)"),
        ],
        "app.js": [
            (nl + "  shuttle:  { first: '#ffaa44', upper: '#7ad4ff' },", ""),
            ("rawFam === 'shuttle' || ", ""),
        ],
        "globe.js": [
            (", shuttle: 0.05614", ""),
        ],
    }
    for a, b in pairs.get(name, []):
        text = text.replace(a, b)
    return text

viewer_bad = []
'''
    if "_undo_shuttle_viewer" not in text:
        if text.count(anchor) != 1:
            die("verify anchor missing")
        text = text.replace(anchor, undo, 1)
    # The base tree (bh149) already contains the early NASA viewer additions, so they are not undone.
    # Only the Shuttle additions are removed before comparing viewer code with the base.
    call = "        tb = _undo_early_nasa_viewer(p, tb)\n"
    if "_undo_shuttle_viewer(p, tb)" not in text:
        if text.count(call) == 1:
            text = text.replace(call, "        tb = _undo_shuttle_viewer(p, tb)\n", 1)
        else:
            anchor2 = '    tb = re.sub(r"v=2026\\d{4}[a-z]", "v=TAG", open(S + p, encoding="utf-8").read()) if os.path.exists(S + p) else None'
            if text.count(anchor2) != 1:
                die("verify viewer compare anchor missing")
            text = text.replace(anchor2, anchor2 + "\n    if tb is not None:\n        tb = _undo_shuttle_viewer(p, tb)", 1)
    # shuttle-specific checks appended before the summary
    extra = '''
shuttle_names = [e["name"] for e in idx if e.get("family") == "shuttle"]
check(len(shuttle_names) > 0, f"shuttle flights present ({len(shuttle_names)})")
for s in shuttle_names:
    raw = open(S + "data/" + s + ".json", encoding="utf-8").read()
    d = json.loads(raw)
    m = d.get("meta", {})
    check(m.get("planned_trajectory") is True, f"{s} planned_trajectory flag")
    check(str(m.get("planned_note", "")).startswith("Planned trajectory: values are NASA's pre-launch planned ascent"), f"{s} planned trajectory line in data file")
    check("not measured flight data" in str(m.get("planned_note", "")), f"{s} planned line says not measured flight data")
    check("\\u2014" not in raw and "\\u2013" not in raw, f"{s} no em or en dashes")
    check(s not in ("sts-51l", "sts-107", "sts-50"), f"{s} is not a held or excluded flight")
    labs = m.get("vehicle_labels", {})
    check(labs.get("stage1") == "SRBs + Orbiter + External Tank" and labs.get("stage2") == "Orbiter + External Tank", f"{s} stage labels")
hud_s = open(S + "hud.js", encoding="utf-8").read()
check("NASA PLANNED TRAJECTORY" in hud_s and "NASA planned ascent (pre-launch)" in hud_s and "shuttle: 'NASA SPACE SHUTTLE'" in hud_s, "viewer has planned chip, subtitle and Shuttle badge")
'''
    marker = 'print(f"base flight data files changed:'
    if "shuttle flights present" not in text:
        if text.count(marker) != 1:
            die("verify summary marker missing")
        text = text.replace(marker, extra.lstrip("\n") + marker, 1)
    out = os.path.join(HERE, "verify_stage_shuttle.py")
    write(out, text)
    return out

def main():
    if len(sys.argv) != 3:
        die("usage: apply_shuttle.py <tree> <build-tag>")
    tree = os.path.abspath(sys.argv[1])
    if not os.path.isdir(tree):
        die("tree not found: " + tree)
    idx_path = os.path.join(tree, "data", "index.json")
    idx = json.load(open(idx_path, encoding="utf-8"))
    by_name = {e["name"]: e for e in idx}
    copied = 0
    for slug in FLIGHTS:
        src = os.path.join(PAYLOAD, slug + ".json")
        if not os.path.exists(src):
            die("missing payload " + slug)
        shutil.copyfile(src, os.path.join(tree, "data", slug + ".json"))
        copied += 1
        d = json.load(open(src, encoding="utf-8"))
        entry = {"name": slug, "title": d["meta"]["title"], "family": "shuttle", "file": slug + ".json"}
        if slug in by_name:
            for i, e in enumerate(idx):
                if e["name"] == slug:
                    idx[i] = entry
                    break
        else:
            idx.append(entry)
            by_name[slug] = entry
    write(idx_path, json.dumps(idx, separators=(",", ":"), ensure_ascii=False))

    for rel, patcher in (("hud.js", patch_hud), ("app.js", patch_app), ("globe.js", patch_globe)):
        p = os.path.join(tree, rel)
        text = read(p)
        new = patcher(text)
        if new != text:
            write(p, new)

    api = json.load(open(os.path.join(tree, "api", "flights.json"), encoding="utf-8"))
    total = len(idx)
    webcast = len(api["flights"])
    reports = sum(1 for e in idx if e.get("family") in REPORT_FAMILIES)
    shuttle = sum(1 for e in idx if e.get("family") == "shuttle")
    update_counts(tree, total, webcast, reports, shuttle)
    tag, ntag = bump_tag(tree, sys.argv[2])
    vout = write_verify(tree)
    print("copied", copied)
    print("index", total, "webcast", webcast, "nasa flight reports", reports, "shuttle planned", shuttle)
    print("build tag", "v=" + tag, "files", ntag)
    print("verify", vout)

if __name__ == "__main__":
    main()
