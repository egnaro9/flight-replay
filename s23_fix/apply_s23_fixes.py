#!/usr/bin/env python3
"""BH-169: apply the Galaxy S23 phone fixes to a Flight Replay site tree.

Usage: python3 apply_s23_fixes.py <tree> [--tag 20261231f]

Repeatable: copies s23.css (viewer, compare, home) and s23_sim.css (Sim) next to this
script into the tree, links them last in index.html and sim/index.html, and optionally
replaces the previous build tag with --tag. Running it twice changes nothing.
Phone and short landscape rules only, so desktop layout is unchanged.
"""
import argparse, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARK = "s23.css"


def link_after(html: str, anchor_re: str, link: str) -> str:
    if MARK in html and link in html:
        return html
    m = re.search(anchor_re, html)
    if not m:
        raise SystemExit("anchor not found: " + anchor_re)
    return html[: m.end()] + "\n" + link + html[m.end():]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("tree")
    ap.add_argument("--tag")
    a = ap.parse_args()
    tree = Path(a.tree).resolve()
    (tree / "s23.css").write_text((HERE / "s23.css").read_text())
    (tree / "s23_sim.css").write_text((HERE / "s23_sim.css").read_text())

    idx = tree / "index.html"
    s = idx.read_text()
    tag = a.tag
    cur = re.search(r'home_compare\.css\?v=([0-9a-z]+)', s).group(1)
    use = tag or cur
    link = '<link rel="stylesheet" href="/s23.css?v=%s">' % use
    if "/s23.css" not in s:
        s = link_after(s, r'<link rel="stylesheet" href="/home_compare\.css\?v=[0-9a-z]+">', link)
    idx.write_text(s)

    sim = tree / "sim" / "index.html"
    t = sim.read_text()
    if "s23_sim.css" not in t:
        m = re.search(r'<link rel="stylesheet" href="\./sim\.css\?v=[0-9a-z]+">', t)
        if not m:
            raise SystemExit("sim.css link not found")
        t = t[: m.end()] + '\n<link rel="stylesheet" href="/s23_sim.css?v=%s">' % use + t[m.end():]
    sim.write_text(t)

    if tag and tag != cur:
        n = 0
        for p in tree.rglob("*"):
            if not p.is_file() or p.suffix.lower() not in {".html", ".js", ".json", ".css", ".xml", ".txt", ".webmanifest"}:
                continue
            try:
                txt = p.read_text()
            except UnicodeDecodeError:
                continue
            if cur in txt:
                p.write_text(txt.replace(cur, tag)); n += 1
        man = Path(str(tree) + ".seo_manifest.json")
        if man.exists() and cur in man.read_text():
            man.write_text(man.read_text().replace(cur, tag)); n += 1
        print("tag %s -> %s in %d files" % (cur, tag, n))
    print("applied s23 fixes to", tree)


if __name__ == "__main__":
    main()
