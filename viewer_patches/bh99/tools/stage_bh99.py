#!/usr/bin/env python3
"""Stage verified Wave 2 flights into the Pages deploy dir (data, index, per-flight SEO pages). Idempotent.

Gate: wave2_stage/audit_strict.json (audit.py + strict.py). Only status clean with no failures is promoted;
review flights are never promoted here. Existing index order is kept (ss15 stays index 0); new flights are
appended newest first. Static app files are never touched. Per-flight pages are generated in a scratch dir,
patched to the flightreplay.org host, and copied only for flights that have no page yet. Catalog files
(flights/index.html, api/flights.json, llms.txt, sitemap.xml) carry hand edits and are merged by merge_catalog_wave2.py.
"""
import json, os, shutil, subprocess, sys, tempfile
B = "/workspace/flight-replay-archive"
D = "/workspace/flight-replay-pages-deploy"
audit = json.load(open("/workspace/flight-replay/viewer_patches/bh99/audit_strict.json"))
picked = sorted([k for k, f in audit.items() if f["status"] == "clean" and not f["fail"]], reverse=True)
WANT = set("f9-20250618-starlink-10-18 f9-20250625-starlink-10-16 f9-20250628-starlink-10-34 f9-20250701-mtg-s1 f9-20250702-starlink-10-25 f9-20250713-dror-1 f9-20250727-starlink-17-2 f9-20250731-starlink-13-4 f9-20250903-starlink-17-8".split())
assert set(picked) == WANT, set(picked) ^ WANT
assert "f9-20251102-bandwagon-4" not in picked
idx = json.load(open(D + "/data/index.json"))
assert idx[0]["name"] == "ss15", "ss15 must be index 0"
names = {e["name"] for e in idx}
add = []
for slug in picked:
    d = f"{B}/wave2_runs/{slug}"
    t = json.load(open(d + "/telemetry.json"))
    e = dict(name=slug, title=t["meta"]["title"], family=t["meta"]["family"], file=f"{slug}.json")
    if slug not in names:
        shutil.copy2(d + "/telemetry.json", f"{D}/data/{slug}.json")
        shutil.copy2(d + "/insights.json", f"{D}/data/{slug}.insights.json")
        idx.append(e)
        add.append(e)
assert idx[0]["name"] == "ss15"
if add:
    json.dump(idx, open(D + "/data/index.json.tmp", "w"), indent=2)
    os.replace(D + "/data/index.json.tmp", D + "/data/index.json")
if add:
    json.dump(add, open("/workspace/flight-replay/viewer_patches/bh99/wave2_index_additions.json", "w"), indent=2)
scratch = tempfile.mkdtemp(prefix="seo_w2_")
shutil.copytree(D + "/data", scratch + "/data")
for fn in ("index.html", "style.css", "readout.css"):
    shutil.copy2(f"{D}/{fn}", f"{scratch}/{fn}")  # inputs for the generator's dash check, scratch copies only
subprocess.run([sys.executable, B + "/generate_seo_pages.py", "--deploy-dir", scratch], check=True, capture_output=True)
for root, _, fns in os.walk(scratch):
    if root.startswith(scratch + "/data"): continue
    for fn in fns:
        if fn.endswith((".html", ".txt", ".xml", ".json", ".csv")):
            p = os.path.join(root, fn)
            s = open(p, encoding="utf-8").read().replace("https://flight-replay.pages.dev", "https://flightreplay.org")
            open(p, "w", encoding="utf-8").write(s)
copied = 0
for slug in picked:
    if os.path.exists(f"{D}/flights/{slug}/index.html"): continue
    os.makedirs(f"{D}/flights/{slug}", exist_ok=True)
    for fn in ("index.html", "telemetry.csv"):
        shutil.copy2(f"{scratch}/flights/{slug}/{fn}", f"{D}/flights/{slug}/{fn}"); copied += 1
print("added to index this run", len(add), "index total", len(idx), "page files copied", copied, "scratch", scratch)
