#!/usr/bin/env python3
"""Add the home pitch, start-here picks and in-viewer compare mode to a Flight Replay tree.

Usage: apply_home_compare.py <tree> <build-tag>
Idempotent. Adds new files home_compare.js and home_compare.css and one marked block in index.html.
Does not touch app.js, globe.js, hud.js or data. Does not deploy.
Works in any order with apply_models.py, apply_shuttle_model.py, apply_shuttle_etsep.py,
apply_shuttle_orbit.py and apply_endings.py, which patch other files or other anchors.
"""
import os, re, sys, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
BEGIN = "<!-- HOME COMPARE BEGIN (apply_home_compare.py) -->"
END = "<!-- HOME COMPARE END -->"
ANCHOR = '<script type="module" src="/app.js'

def die(msg):
    raise SystemExit("ERROR: " + msg)

def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()

def write(p, s):
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)

def strip_block(html):
    pat = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END) + r"\n?", re.S)
    return pat.sub("", html)

def main():
    if len(sys.argv) != 3:
        die("usage: apply_home_compare.py <tree> <build-tag>")
    tree = os.path.abspath(sys.argv[1])
    tag = sys.argv[2][2:] if sys.argv[2].startswith("v=") else sys.argv[2]
    if not re.fullmatch(r"2026\d{4}[a-z]", tag):
        die("bad build tag " + tag)
    idx = os.path.join(tree, "index.html")
    if not os.path.exists(idx):
        die("no index.html in " + tree)

    changed = 0
    for fn in ("home_compare.js", "home_compare.css"):
        src = read(os.path.join(HERE, fn))
        src = src.replace("__TAG__", tag)
        dst = os.path.join(tree, fn)
        if not os.path.exists(dst) or read(dst) != src:
            write(dst, src)
            changed += 1

    html = read(idx)
    base = strip_block(html)
    if base.count(ANCHOR) != 1:
        die("index.html app.js script anchor found %d times" % base.count(ANCHOR))
    block = (BEGIN + "\n"
             + '<link rel="stylesheet" href="/home_compare.css?v=' + tag + '">\n'
             + '<script type="module" src="/home_compare.js?v=' + tag + '"></script>\n'
             + END + "\n")
    i = base.index(ANCHOR)
    start = base.rfind("\n", 0, i) + 1
    new = base[:start] + block + base[start:]
    if new != html:
        write(idx, new)
        changed += 1

    # Build tag: same rule as the other apply scripts.
    for root, dirs, files in os.walk(tree):
        for fn in files:
            if not fn.endswith((".html", ".js", ".css")):
                continue
            path = os.path.join(root, fn)
            rel = os.path.relpath(path, tree)
            if rel.startswith("flights" + os.sep) and rel.count(os.sep) >= 2:
                continue
            s = read(path)
            n = re.sub(r"v=2026\d{4}[a-z]", "v=" + tag, s)
            if n != s:
                write(path, n)
                changed += 1
    print("home compare applied; build tag v=%s files changed %d" % (tag, changed))

if __name__ == "__main__":
    main()
