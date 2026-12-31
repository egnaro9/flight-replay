#!/usr/bin/env python3
"""Splice the Wave 2 flights into the hand edited catalog files of the deploy dir, without regenerating them.

usage: merge_catalog_wave2.py <scratch_dir_from_stage_wave2_bundle>
Touches only: flights/index.html, api/flights.json, llms.txt, sitemap.xml.
The deployed flights/index.html on Dec 20 2026 was truncated after 66 cards (no closing tags); this rebuilds it
with every catalog card, the electron/newglenn filter pills and cards kept from the deployed file, and apollo11 and
artemis1 left out (they have no report pages).
"""
import json, os, re, sys, datetime
S = sys.argv[1]
D = "/workspace/flight-replay-pages-deploy"
add = [e["name"] for e in json.load(open("/workspace/flight-replay-archive/wave2_stage/wave2_index_additions.json"))]
today = datetime.date.today().isoformat()
rd = lambda p: open(p, encoding="utf-8").read()
def wr(p, s): open(p, "w", encoding="utf-8").write(s)

# ---- api/flights.json
a = json.load(open(D + "/api/flights.json")); g = json.load(open(S + "/api/flights.json"))
have = {c["id"] for c in a["flights"]}
gm = {c["id"]: c for c in g["flights"]}
for n in add:
    if n not in have: a["flights"].append(gm[n])
a["count"] = len(a["flights"]); a["generated_at"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
for k in list(a):
    if k == "flights" and isinstance(a[k], int): a[k] = len(a["flights"])
json.dump(a, open(D + "/api/flights.json", "w"), indent=2, ensure_ascii=False)
total = len(a["flights"])
fams = {}
for c in a["flights"]: fams[c["family"]] = fams.get(c["family"], 0) + 1

# ---- sitemap.xml
sm = rd(D + "/sitemap.xml")
for n in add:
    loc = f"https://flightreplay.org/flights/{n}/"
    if loc not in sm:
        sm = sm.replace("</urlset>", f"  <url><loc>{loc}</loc><lastmod>{today}</lastmod><priority>0.8</priority></url>\n</urlset>")
wr(D + "/sitemap.xml", sm)

# ---- llms.txt
lm = rd(D + "/llms.txt").split("\n"); gl = rd(S + "/llms.txt").split("\n")
def find(lines, pre, n): return next((l for l in lines if l.startswith(pre) and f"/flights/{n}/" in l), None)
sec1 = [i for i, l in enumerate(lm) if l.startswith("## CSV Downloads")][0]
ins1 = []; ins2 = []
for n in add:
    if f"/flights/{n}/" in "\n".join(lm): continue
    ins1.append(find(gl, "- [", n)); ins2.append(find(gl, "- ", n.join(["", ""])) if False else next(l for l in gl if l.startswith("- ") and not l.startswith("- [") and l.endswith(f"/flights/{n}/telemetry.csv")))
# end of flights list = last line starting with "- [" before CSV header
last = max(i for i in range(sec1) if lm[i].startswith("- ["))
lm = lm[:last + 1] + ins1 + lm[last + 1:]
while lm and lm[-1] == "": lm.pop()
lm += ins2 + [""]
txt = "\n".join(lm)
txt = re.sub(r"## Verified Flights \(\d+ launches\)", f"## Verified Flights ({total} launches)", txt)
wr(D + "/llms.txt", txt)

# ---- flights/index.html
dh = rd(D + "/flights/index.html"); gh = rd(S + "/flights/index.html")
card = lambda t, i: (re.search(r'<article class="card" data-id="%s".*?</article>' % re.escape(i), t, re.S) or [None])[0]
dcards = {m.group(1): m.group(0) for m in re.finditer(r'<article class="card" data-id="([^"]+)".*?</article>', dh, re.S)}
order = re.findall(r'<article class="card" data-id="([^"]+)"', gh)
cards = []
for i in order:
    if i in ("apollo11", "artemis1"): continue
    if i in ("rl_electron_n101", "bo_newglenn_ng2"): cards.append(dcards[i])
    else: cards.append(card(gh, i))
prefix = dh[:dh.index('<article class="card"')]
suffix = gh[gh.rindex("</article>") + len("</article>"):]
def row(t, label): return re.search(r'<div class="filter-row"[^>]*aria-label="Filter by %s">.*?</div>' % label, t, re.S).group(0)
for lab in ("year", "launch site"):
    prefix = prefix.replace(row(prefix, lab), row(gh, lab))
nf = sum(1 for c in a["flights"] if c["family"] == "falcon")
ns = fams.get("starship", 0)
prefix = re.sub(r"Browse \d+ launch telemetry replays \((\d+) Starship, \d+ Falcon 9,", lambda m: f"Browse {total} launch telemetry replays ({ns} Starship, {nf} Falcon 9,", prefix)
prefix = re.sub(r"Catalog of \d+ Starship", f"Catalog of {total} Starship", prefix)
prefix = re.sub(r'(<div class="lbl">Total Flights</div><div class="val">)\d+', lambda m: m.group(1) + str(total), prefix)
prefix = re.sub(r'(<div class="lbl">Falcon 9</div><div class="val">)\d+', lambda m: m.group(1) + str(nf), prefix)
prefix = re.sub(r"Showing \d+ of \d+ flights", f"Showing {total} of {total} flights", prefix)
out = prefix + "".join(cards) + suffix
assert len(cards) == total, (len(cards), total)
assert "\u2014" not in out and "\u2013" not in out
wr(D + "/flights/index.html", out)
print("total", total, "falcon", nf, "starship", ns, "cards", len(cards), "added", len(add))
