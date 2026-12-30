#!/usr/bin/env python3
"""Apply the 20 early NASA flight-report replays to a site tree.

Usage:
  apply_early_nasa.py <tree> <build-tag>

The build tag may be passed as v=20261230h or 20261230h.
Idempotent. Does not deploy.
"""
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PAYLOAD = os.path.join(HERE, "payload")

FLIGHTS = [
    ("sa6", "saturn1"),
    ("sa7", "saturn1"),
    ("sa8", "saturn1"),
    ("sa9", "saturn1"),
    ("sa10", "saturn1"),
    ("as202", "saturnib"),
    ("as203", "saturnib"),
    ("apollo7", "saturnib"),
    ("skylab2", "saturnib"),
    ("skylab3", "saturnib"),
    ("skylab4", "saturnib"),
    ("gemini5", "gemini"),
    ("gemini7", "gemini"),
    ("gemini8", "gemini"),
    ("gemini9a", "gemini"),
    ("gemini10", "gemini"),
    ("gemini11", "gemini"),
    ("gemini12", "gemini"),
    ("ac3", "atlascentaur"),
    ("ac4", "atlascentaur"),
]
NEW_FAMILIES = ("saturn1", "saturnib", "gemini", "atlascentaur")
NASA_FAMILIES = ("saturnv", "sls") + NEW_FAMILIES
CK = "Checkpoint replay: measured values at BECO, SECO and separation from the mission report; values between are interpolated."

def die(msg):
    raise SystemExit(msg)

def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()

def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)

def replace_once(text, old, new, label):
    if new in text and old not in text:
        return text, False
    if old not in text:
        die("pattern missing for " + label + ": " + old[:120])
    if text.count(old) != 1:
        die("pattern not unique for " + label + ": " + str(text.count(old)))
    return text.replace(old, new, 1), True

def patch_hud(text):
    changed = False
    old = "F.family === 'saturnv' || F.family === 'sls')) ? 'NASA flight report' : 'webcast overlay'"
    new = "F.family === 'saturnv' || F.family === 'sls' || F.family === 'saturn1' || F.family === 'saturnib' || F.family === 'gemini' || F.family === 'atlascentaur')) ? 'NASA flight report' : 'webcast overlay'"
    text, c = replace_once(text, old, new, "hud subtitle")
    changed |= c

    old = "saturnv: 'NASA SATURN V', falcon: 'FALCON 9' };"
    new = "saturnv: 'NASA SATURN V', saturn1: 'NASA SATURN I', saturnib: 'NASA SATURN IB', gemini: 'NASA GEMINI-TITAN II', atlascentaur: 'NASA ATLAS-CENTAUR', falcon: 'FALCON 9' };"
    text, c = replace_once(text, old, new, "hud badge")
    changed |= c

    old = "    addGroup('NASA Saturn V', items.filter((it) => it.family === 'saturnv').sort(byNewest));\n"
    new = (
        "    addGroup('NASA Saturn V', items.filter((it) => it.family === 'saturnv').sort(byNewest));\n"
        "    addGroup('NASA Saturn I', items.filter((it) => it.family === 'saturn1').sort(byNewest));\n"
        "    addGroup('NASA Saturn IB', items.filter((it) => it.family === 'saturnib').sort(byNewest));\n"
        "    addGroup('NASA Gemini-Titan II', items.filter((it) => it.family === 'gemini').sort(byNewest));\n"
        "    addGroup('NASA Atlas-Centaur', items.filter((it) => it.family === 'atlascentaur').sort(byNewest));\n"
    )
    if "addGroup('NASA Saturn I'" in text:
        c = False
    else:
        text, c = replace_once(text, old, new, "hud picker groups")
    changed |= c

    old = "it.family !== 'saturnv' && it.family !== 'newglenn' && it.family !== 'electron'"
    new = "it.family !== 'saturnv' && it.family !== 'saturn1' && it.family !== 'saturnib' && it.family !== 'gemini' && it.family !== 'atlascentaur' && it.family !== 'newglenn' && it.family !== 'electron'"
    text, c = replace_once(text, old, new, "hud falcon catch-all")
    changed |= c

    old = "        discEl.textContent = 'From public NASA flight report; not affiliated with NASA.';"
    new = (
        "        discEl.textContent = (F.meta && F.meta.checkpoint_note)\n"
        "          ? F.meta.checkpoint_note\n"
        "          : 'From public NASA flight report; not affiliated with NASA.';"
    )
    text, c = replace_once(text, old, new, "hud checkpoint disclaimer")
    changed |= c
    return text, changed

def patch_app(text):
    changed = False
    old = "  saturnv:  { first: '#ffaa44', upper: '#7ad4ff' },\n};"
    new = (
        "  saturnv:  { first: '#ffaa44', upper: '#7ad4ff' },\n"
        "  saturn1:  { first: '#ffaa44', upper: '#7ad4ff' },\n"
        "  saturnib: { first: '#ffaa44', upper: '#7ad4ff' },\n"
        "  gemini:   { first: '#ffaa44', upper: '#7ad4ff' },\n"
        "  atlascentaur: { first: '#ffaa44', upper: '#7ad4ff' },\n"
        "};"
    )
    text, c = replace_once(text, old, new, "app colors")
    changed |= c

    old = "rawFam === 'sls' || rawFam === 'saturnv') ? rawFam : 'falcon';"
    new = "rawFam === 'sls' || rawFam === 'saturnv' || rawFam === 'saturn1' || rawFam === 'saturnib' || rawFam === 'gemini' || rawFam === 'atlascentaur') ? rawFam : 'falcon';"
    text, c = replace_once(text, old, new, "app family allow list")
    changed |= c
    return text, changed

def patch_globe(text):
    old = "saturnv: 0.1106 };"
    new = "saturnv: 0.1106, saturn1: 0.055, saturnib: 0.0683, gemini: 0.0332, atlascentaur: 0.033 };"
    return replace_once(text, old, new, "globe stack heights")

def patch_verify(text):
    """Return the prepared verifier that understands the early NASA families."""
    prepared = os.path.join(HERE, "verify_stage_early_nasa.py")
    if not os.path.exists(prepared):
        die("missing " + prepared)
    return read(prepared), True

def update_counts(tree, total, webcast, nasa):
    nasa_phrase_old_bits = []
    # catalog JSON-LD
    cat_path = os.path.join(tree, "flights", "index.html")
    cat = read(cat_path)
    cat2, n = re.subn(
        r'"description": "Catalog of \d+ Starship, Falcon 9, Rocket Lab Electron, and Blue Origin New Glenn launch telemetry replays extracted from public webcast overlays\.(?: Plus \d+ NASA flight-report replays in the 3D viewer, \d+ flights total\.)?"',
        '"description": "Catalog of %d Starship, Falcon 9, Rocket Lab Electron, and Blue Origin New Glenn launch telemetry replays extracted from public webcast overlays. Plus %d NASA flight-report replays in the 3D viewer, %d flights total."' % (webcast, nasa, total),
        cat,
        count=1,
    )
    if n != 1:
        die("catalog JSON-LD description not found")
    cat = cat2

    def sub_counts(text):
        text = re.sub(r"plus \d+ NASA flight-report replays \(Artemis I and all 13 Saturn V flights\)",
                      "plus %d NASA flight-report replays (Artemis I, Saturn V, Saturn I, Saturn IB, Gemini-Titan II and Atlas-Centaur)" % nasa,
                      text)
        text = re.sub(r"plus \d+ NASA flight-report replays \(Artemis I and all 13 Saturn V flights\) in the 3D viewer, \d+ total",
                      "plus %d NASA flight-report replays (Artemis I, Saturn V, Saturn I, Saturn IB, Gemini-Titan II and Atlas-Centaur) in the 3D viewer, %d total" % (nasa, total),
                      text)
        text = re.sub(r"Plus \d+ NASA in 3D \(\d+ total\)", "Plus %d NASA in 3D (%d total)" % (nasa, total), text)
        text = re.sub(r"in the 3D viewer, \d+ total\)", "in the 3D viewer, %d total)" % total, text)
        text = re.sub(r"\d+ NASA flight-report replays \(Artemis I and all 13 Saturn V flights\)",
                      "%d NASA flight-report replays (Artemis I, Saturn V, Saturn I, Saturn IB, Gemini-Titan II and Atlas-Centaur)" % nasa,
                      text)
        text = re.sub(r"(\d+) flights total", lambda m: "%d flights total" % total, text)
        text = re.sub(r"Open 3D Viewer \(\d+ Flights\)", "Open 3D Viewer (%d Flights)" % total, text)
        text = re.sub(r", \d+ Flights", lambda m: ", %d Flights" % total, text)
        text = re.sub(r"for \d+ flights across", "for %d flights across" % total, text)
        text = re.sub(r"Covers \d+ flights", "Covers %d flights" % total, text)
        text = re.sub(r"(\d+) NASA flight-report replays \(\d+ flights total\)",
                      "%d NASA flight-report replays (%d flights total)" % (nasa, total), text)
        return text

    cat = sub_counts(cat)
    write(cat_path, cat)

    for rel in ("index.html", "404.html", "llms.txt"):
        p = os.path.join(tree, rel)
        if os.path.exists(p):
            write(p, sub_counts(read(p)))

    sm = os.path.join(tree, "sitemap.xml")
    if os.path.exists(sm):
        # NASA viewer flights are not sitemap report pages. Leave locs unchanged.
        pass

def bump_tag(tree, tag):
    tag = tag[2:] if tag.startswith("v=") else tag
    if not re.fullmatch(r"2026\d{4}[a-z]", tag):
        die("bad build tag: " + tag)
    n = 0
    for root, dirs, files in os.walk(tree):
        dirs[:] = [d for d in dirs if d not in ("data",)]
        for fn in files:
            if not fn.endswith((".html", ".js", ".css")):
                continue
            p = os.path.join(root, fn)
            rel = os.path.relpath(p, tree)
            if rel.startswith("flights" + os.sep) and rel.count(os.sep) >= 2:
                # report pages, including partial replays, stay byte-identical
                continue
            text = read(p)
            new = re.sub(r"v=2026\d{4}[a-z]", "v=" + tag, text)
            if new != text:
                write(p, new)
                n += 1
    return tag, n

def main():
    if len(sys.argv) != 3:
        die("usage: apply_early_nasa.py <tree> <build-tag>")
    tree = os.path.abspath(sys.argv[1])
    tag_arg = sys.argv[2]
    if not os.path.isdir(tree):
        die("tree not found: " + tree)
    if not os.path.isdir(PAYLOAD):
        die("payload missing: " + PAYLOAD)

    idx_path = os.path.join(tree, "data", "index.json")
    idx = json.load(open(idx_path, encoding="utf-8"))
    by_name = {e["name"]: e for e in idx}

    copied = 0
    for slug, fam in FLIGHTS:
        src = os.path.join(PAYLOAD, slug + ".json")
        if not os.path.exists(src):
            die("missing payload " + slug)
        dst = os.path.join(tree, "data", slug + ".json")
        shutil.copy2(src, dst)
        copied += 1
        d = json.load(open(src, encoding="utf-8"))
        entry = {"name": slug, "title": d["meta"]["title"], "family": fam, "file": slug + ".json"}
        if slug in by_name:
            # replace existing entry in place if reapplied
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
        new, _ = patcher(text)
        if new != text:
            write(p, new)

    api = json.load(open(os.path.join(tree, "api", "flights.json"), encoding="utf-8"))
    total = len(idx)
    webcast = len(api["flights"])
    nasa = sum(1 for e in idx if e.get("family") in NASA_FAMILIES)
    update_counts(tree, total, webcast, nasa)
    tag, ntag = bump_tag(tree, tag_arg)

    # patched verifier lives beside this script, not in the live pipeline
    live_verify = "/workspace/flight-replay-archive/new_launches/verify_stage.py"
    src_verify = os.path.join(tree, "verify_stage.py")
    if not os.path.exists(src_verify):
        src_verify = live_verify
    vtext = read(src_verify)
    vnew, _ = patch_verify(vtext)
    out_verify = os.path.join(HERE, "verify_stage.py")
    write(out_verify, vnew)
    if os.path.exists(os.path.join(tree, "verify_stage.py")):
        write(os.path.join(tree, "verify_stage.py"), vnew)

    print("copied", copied)
    print("index", total, "webcast", webcast, "nasa", nasa)
    print("build tag", "v=" + tag, "files", ntag)
    print("verify", out_verify)

if __name__ == "__main__":
    main()
