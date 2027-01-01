#!/usr/bin/env python3
"""bh167: fit BETWEEN REPORT POINTS tags under each gauge; align early-flight envelope verdict count."""
import os, sys

SITE = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "/workspace/bh167-work/stage_site")

def read(rel):
    with open(os.path.join(SITE, rel), encoding="utf-8") as f:
        return f.read()

def write(rel, s):
    with open(os.path.join(SITE, rel), "w", encoding="utf-8") as f:
        f.write(s)

def main():
    h = read("hud.js")
    if "BH167 TAG FIT" not in h:
        anchor = "      const spIsRead = spSt == null || spSt === 'read';"
        assert h.count(anchor) == 1
        block = """      // BH167 TAG FIT: constrain each between-report-points label to its own gauge.
      for (const panel of [p.sp, p.al]) {
        if (!panel.tagEl) continue;
        const fit = panel.tagEl.textContent === 'BETWEEN REPORT POINTS';
        if (panel.tagEl.classList.contains('g-tag-between') !== fit) {
          panel.tagEl.classList.toggle('g-tag-between', fit);
          if (fit) panel.tagEl.title = 'BETWEEN REPORT POINTS: interpolated between printed NASA report points';
          else panel.tagEl.removeAttribute('title');
        }
        const row = panel.el.closest('.veh-row');
        if (row) row.classList.toggle('has-between-tags', !!row.querySelector('.g-tag-between'));
      }
"""
        write("hud.js", h.replace(anchor, block + anchor, 1))

    c = read("style.css")
    if "BH167 TAG FIT" not in c:
        c += """
/* BH167 TAG FIT: keep each long label directly under its own gauge. */
.gauge .g-tag.g-tag-between {
  box-sizing: border-box;
  width: 62%;
  max-width: 100%;
  min-height: calc(3 * 1.05em + 6px);
  white-space: normal;
  overflow-wrap: normal;
  word-break: normal;
  text-align: center;
  font-family: "Inter", "Segoe UI", system-ui, -apple-system, sans-serif;
  font-weight: 600;
  font-size: clamp(8px, calc(var(--g) * 0.105), 10px);
  line-height: 1.05;
  letter-spacing: 0;
  padding: 2px 1px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.veh-row.has-between-tags { margin-bottom: 38px; }
@media (max-width: 600px) {
  .gauge .g-tag.g-tag-between { width: 100%; font-size: 8px; }
}
"""
        write("style.css", c)

    s = read("sandbox/index.html")
    if "BH167 EARLY BASELINE" not in s:
        old = "meta: 'Family baseline N=' + (stored.family_baseline_n != null ? stored.family_baseline_n : baselineN) + ' (selected flight excluded) | same result as data/' + selected.meta.name + '.json, the API and the catalog'"
        lines = s.splitlines(True)
        found = [i for i, l in enumerate(lines) if l.strip().startswith("meta: 'Family baseline N='")]
        assert len(found) == 1, found
        i = found[0]
        lines[i] = """        // BH167 EARLY BASELINE: early partial replays store a count but no list of baseline flights.
        meta: (!bh166BaselineNames(selected).length && baselineNames.length)
          ? 'Envelope baseline N=' + baselineN + ' (selected flight excluded) | catalog verdict from data/' + selected.meta.name + '.json, the API and the catalog'
          : 'Family baseline N=' + (stored.family_baseline_n != null ? stored.family_baseline_n : baselineN) + ' (selected flight excluded) | same result as data/' + selected.meta.name + '.json, the API and the catalog'
"""
        write("sandbox/index.html", "".join(lines))

    import json, re
    with open(os.path.join(SITE, "data", "index.json"), encoding="utf-8") as f:
        index = json.load(f)
    with open(os.path.join(SITE, "api", "flights.json"), encoding="utf-8") as f:
        api_ids = {fl["id"] for fl in json.load(f)["flights"]}
    nav = ('<nav class="nav-links" aria-label="Site navigation">'
           '<a class="btn" href="/">Replay</a>'
           '<a class="btn primary" aria-current="page" href="/flights/">Catalog</a>'
           '<a class="btn" href="/compare/">Compare</a>'
           '<a class="btn" href="/sandbox/">Sandbox</a>'
           '<a class="btn" href="/sim/">Sim</a></nav>')
    for item in index:
        fid = item["name"]
        if fid in api_ids:
            continue
        rel = "flights/" + fid + "/index.html"
        page = read(rel)
        page, count = re.subn(r'<nav class="nav-links"[^>]*>.*?</nav>', lambda m: nav, page, count=1, flags=re.S)
        assert count == 1, fid
        write(rel, page)

    n = 0
    for root, dirs, files in os.walk(SITE):
        for fn in files:
            if not fn.endswith((".html", ".js", ".json", ".txt", ".xml", ".css")):
                continue
            p = os.path.join(root, fn)
            try:
                with open(p, encoding="utf-8", newline="") as f:
                    t = f.read()
            except UnicodeDecodeError:
                continue
            if "20261231c" in t:
                with open(p, "w", encoding="utf-8", newline="") as f:
                    f.write(t.replace("20261231c", "20261231d"))
                n += 1
    print("applied bh167; tag files", n)

if __name__ == "__main__":
    main()
