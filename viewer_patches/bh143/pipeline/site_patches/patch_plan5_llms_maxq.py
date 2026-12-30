#!/usr/bin/env python3
"""Reusable staged patch for promotion/PLAN.md section 5, items 1 and 4. Never deploys.

  python3 patch_plan5_llms_maxq.py TREE [--dry-run] [--allow-deploy-tree]

Item 1: llms.txt summary (the opening "> ..." line) lists every vehicle on the site, derived from
        data/index.json families: SpaceX Starship and Falcon 9, Rocket Lab Electron, Blue Origin New Glenn,
        plus NASA flight-report replays (Artemis I, Apollo 11) when present.
Item 4: flight page meta descriptions that read "Max Q Withheld" are reworded to "Max Q not shown"
        (meta description, og:description, twitter:description and JSON-LD description).

Idempotent: running it twice changes nothing the second time. Refuses to write into a tree that has a
DEPLOYED marker beside it (bh*-work) unless --allow-deploy-tree is given, so staged trees are patched
before the deploy owner ships them.
"""
import argparse, glob, json, os, re, sys

FAMILY_LABEL = [
    ("starship", "SpaceX Starship"),
    ("falcon", "SpaceX Falcon 9"),
    ("electron", "Rocket Lab Electron"),
    ("newglenn", "Blue Origin New Glenn"),
]
NASA = {"sls": "Artemis I", "saturnv": "Apollo 11"}
SUMMARY_RE = re.compile(r"^> Interactive 3D globe and flight simulator replaying .*?read directly from public webcast overlays.*$", re.M)
OLD_MAXQ = "Max Q Withheld"
NEW_MAXQ = "Max Q not shown"


def join_and(items):
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def summary_line(tree):
    idx = json.load(open(os.path.join(tree, "data", "index.json")))
    fams = {e.get("family") for e in idx}
    vehicles = [label for fam, label in FAMILY_LABEL if fam in fams]
    nasa = [NASA[f] for f in ("sls", "saturnv") if f in fams]
    text = join_and(vehicles)
    if nasa:
        text += ", plus NASA " + join_and(nasa) + " flight-report replays,"
    return "> Interactive 3D globe and flight simulator replaying verified launch telemetry from %s read directly from public webcast overlays." % text


def is_deploy_tree(tree):
    parent = os.path.dirname(os.path.abspath(tree).rstrip("/"))
    return os.path.basename(parent).startswith("bh") and os.path.exists(os.path.join(parent, "DEPLOYED")) and \
        os.path.realpath(tree) == os.path.realpath(os.path.join(parent, "stage_site"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tree")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--allow-deploy-tree", action="store_true")
    a = ap.parse_args()
    tree = a.tree.rstrip("/")
    if not os.path.isfile(os.path.join(tree, "llms.txt")) or not os.path.isfile(os.path.join(tree, "data", "index.json")):
        print("not a Flight Replay site tree:", tree)
        return 2
    if is_deploy_tree(tree) and not a.allow_deploy_tree:
        print("refusing to patch a deployed tree:", tree)
        return 2
    changed = []
    # item 1
    p = os.path.join(tree, "llms.txt")
    t = open(p, encoding="utf-8").read()
    want = summary_line(tree)
    m = SUMMARY_RE.search(t)
    if not m:
        print("WARN llms.txt summary line not found; item 1 not applied")
    elif all(v in m.group(0) for v in ("Starship", "Falcon 9", "Electron", "New Glenn")) and ("Artemis" in m.group(0) or not any(e.get("family") in ("sls", "saturnv") for e in json.load(open(os.path.join(tree, "data", "index.json"))))):
        print("llms.txt summary already lists all vehicles:", m.group(0).strip())
    elif m.group(0).strip() != want:
        t2 = t[:m.start()] + want + t[m.end():]
        if not a.dry_run:
            open(p, "w", encoding="utf-8").write(t2)
        changed.append("llms.txt")
        print("llms.txt summary ->", want)
    else:
        print("llms.txt summary already lists all vehicles")
    # item 4
    n_files = 0
    for p in sorted(glob.glob(os.path.join(tree, "**", "*.html"), recursive=True)):
        t = open(p, encoding="utf-8").read()
        if OLD_MAXQ not in t:
            continue
        n_files += 1
        if not a.dry_run:
            open(p, "w", encoding="utf-8").write(t.replace(OLD_MAXQ, NEW_MAXQ))
        changed.append(os.path.relpath(p, tree))
    left = sum(open(p, encoding="utf-8", errors="ignore").read().count(OLD_MAXQ)
               for p in glob.glob(os.path.join(tree, "**", "*"), recursive=True)
               if os.path.isfile(p) and p.endswith((".html", ".txt", ".json", ".xml")))
    print("%s 'Max Q Withheld' in %d html files%s" % ("would replace" if a.dry_run else "replaced", n_files, "" if a.dry_run else "; remaining occurrences in site text files: %d" % left))
    for c in changed:
        print("  ", c)
    print("PATCH", "DRY RUN" if a.dry_run else "APPLIED", "changed files:", len(changed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
