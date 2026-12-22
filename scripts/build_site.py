"""Build the public Flight Replay site from the committed site tree (F-32).

The deployed site (https://flightreplay.org/) is committed as one tree in site/. This script
copies that tree into an output directory, so a clean checkout builds every public page, and
checks the result:

  * every file in site/ is copied byte for byte (sha256 compared);
  * the 187 flight report pages, the catalog, compare, sandbox and sim pages, the viewer and
    the IndexNow key file are present;
  * every telemetry CSV ends with the video_t_s column;
  * every same-origin script and stylesheet reference carries one uniform ?v= cache tag.

    python scripts/build_site.py                 # builds into site_build/
    python scripts/build_site.py --out DIR       # builds into DIR
    python scripts/build_site.py --check         # checks site/ without writing a copy
"""
import argparse
import hashlib
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "site")
DEFAULT_OUT = os.path.join(ROOT, "site_build")
INDEXNOW = "0b161ec8a737edbe715b715d3d2864c5.txt"
REQUIRED = ["index.html", "flights/index.html", "compare/index.html", "sandbox/index.html",
            "sim/index.html", "404.html", INDEXNOW, "_headers", "app.js", "globe.js", "style.css"]
SKIP = {".wrangler"}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_files(root):
    out = []
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in SKIP)
        for f in sorted(files):
            out.append(os.path.relpath(os.path.join(d, f), root).replace(os.sep, "/"))
    return sorted(out)


def check(root):
    problems = []
    if not os.path.isdir(root):
        return [f"{root}: missing"]
    files = tree_files(root)
    for rel in REQUIRED:
        if rel not in files:
            problems.append(f"{rel}: required public file missing")
    pages = [f for f in files if f.startswith("flights/") and f.endswith("/index.html") and f.count("/") == 2]
    if len(pages) != 187:
        problems.append(f"expected 187 flight report pages, found {len(pages)}")
    csvs = [f for f in files if f.startswith("flights/") and f.endswith("/telemetry.csv")]
    if len(csvs) != 187:
        problems.append(f"expected 187 telemetry CSVs, found {len(csvs)}")
    for rel in csvs:
        with open(os.path.join(root, rel), "rb") as fh:
            hdr = fh.readline().decode("utf-8").strip()
        if hdr.split(",")[-1] != "video_t_s":
            problems.append(f"{rel}: last column is not video_t_s")
    tags = set()
    attr_re = re.compile(r'(?:src|href)=["\']([^"\']+\.(?:js|css)(?:\?[^"\']*)?)["\']')
    imp_re = re.compile(r'(?:from|import)\s*["\']([^"\']+\.js(?:\?[^"\']*)?)["\']')
    for rel in files:
        if not rel.endswith((".html", ".js")):
            continue
        text = open(os.path.join(root, rel), encoding="utf-8", errors="ignore").read()
        for pat in ((attr_re,) if rel.endswith(".html") else (imp_re,)):
            for m in pat.finditer(text):
                url = m.group(1)
                if url.startswith(("http://", "https://", "//")):
                    continue
                q = re.search(r"\?v=([0-9a-z]+)", url)
                if q:
                    tags.add(q.group(1))
    if len(tags) > 1:
        problems.append(f"cache tags are not uniform: {sorted(tags)}")
    return problems


def build(out):
    if os.path.abspath(out) == os.path.abspath(SRC):
        raise SystemExit("refusing to build over site/")
    if os.path.isdir(out):
        shutil.rmtree(out)
    shutil.copytree(SRC, out, ignore=shutil.ignore_patterns(*SKIP))
    src_files, out_files = tree_files(SRC), tree_files(out)
    problems = []
    if src_files != out_files:
        problems.append("built file list differs from site/")
    for rel in src_files:
        if rel in out_files and sha256(os.path.join(SRC, rel)) != sha256(os.path.join(out, rel)):
            problems.append(f"{rel}: built copy differs from site/")
    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    problems = check(SRC)
    if not a.check and not problems:
        problems += build(a.out)
        problems += check(a.out)
    for p in problems:
        print(p)
    n = len(tree_files(SRC)) if os.path.isdir(SRC) else 0
    pages = len([f for f in tree_files(SRC) if f.startswith("flights/") and f.endswith("/index.html") and f.count("/") == 2]) if n else 0
    print(f"{'checked' if a.check else 'built'} {n} files, {pages} flight report pages, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
