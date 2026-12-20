#!/usr/bin/env python3
"""Insert (or refresh) the Source Proof section on each verified /flights/<id>/index.html (BH-64).
Idempotent: the section sits between two marker comments. Re-run after regenerating the static flight pages.
Usage: add_source_proof_to_flight_pages.py [deploy_dir]
"""
import html, json, os, sys
DEPLOY = sys.argv[1] if len(sys.argv) > 1 else "/workspace/flight-replay-pages-deploy"
START, END = "<!-- source-proof:start -->", "<!-- source-proof:end -->"
CSS = ("<style>.sp-box{border:1px solid var(--line,rgba(130,165,215,.22));border-radius:10px;padding:14px;background:var(--panel,rgba(18,26,40,.6));margin:12px 0}"
       ".sp-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:10px;margin:12px 0}"
       ".sp-fig{margin:0;border:1px solid var(--line,rgba(130,165,215,.22));border-radius:8px;padding:6px;background:rgba(5,8,15,.5)}"
       ".sp-fig img{display:block;width:100%;height:auto;border-radius:4px;background:#05080f;aspect-ratio:1100/200;object-fit:contain}"
       ".sp-fig figcaption{font:12px ui-monospace,Menlo,Consolas,monospace;color:var(--dim,#95adc9);margin-top:6px;display:flex;gap:8px;justify-content:space-between;flex-wrap:wrap}"
       ".sp-btn{display:inline-block;padding:8px 14px;border-radius:8px;border:1px solid rgba(150,185,255,.3);background:rgba(255,255,255,.06);color:#dbe9ff;text-decoration:none;margin:0 6px 6px 0;font-size:13px}"
       ".sp-btn.sp-primary{background:#2d8cff;border-color:#2d8cff;color:#fff}"
       ".sp-ok{color:var(--ok,#5be0a5)}.sp-warn{color:#ffd49c}.sp-small{font-size:12px;color:var(--dim,#95adc9)}</style>")


def clock(t):
    t = int(t); h, m, s = t // 3600, (t % 3600) // 60, t % 60
    return "T+%02d:%02d:%02d" % (h, m, s) if h else "T+%02d:%02d" % (m, s)


def esc(x):
    return html.escape(str(x), quote=True)


def section(m):
    fid = m["flight_id"]
    ok = m["matches"] == m["compared"]
    figs = []
    for ms in m["milestones"]:
        cls = "sp-ok" if ms["status"] == "match" else "sp-warn"
        figs.append('<figure class="sp-fig"><img src="%s" width="1100" height="200" loading="lazy" decoding="async" alt="%s">'
                    '<figcaption><span>%s %s</span><span class="%s">%s</span></figcaption></figure>' % (
                        esc(ms["img"]), esc("Webcast HUD crop at %s (%s)" % (clock(ms["t_s"]), ms["label"])), clock(ms["t_s"]), esc(ms["label"]), cls,
                        esc(ms["status"].replace("_", " ").upper())))
    disc = ""
    if m["discrepancies"]:
        li = []
        for d in m["discrepancies"]:
            t = d["t_s"]
            tl = ("T+%s" % t) if (isinstance(t, int) or str(t)[:1].isdigit()) else str(t).capitalize()
            if d["kind"] == "value":
                li.append("<li>%s: %s HUD %s vs JSON %s%s. %s</li>" % (esc(tl), esc(d.get("vehicle") or ""), esc(d["hud"]), esc(d["json"]), esc(" (%s)" % d["json_status"] if d.get("json_status") else ""), esc(d.get("note", ""))))
            else:
                li.append("<li>%s: %s</li>" % (esc(tl), esc(d.get("note", ""))))
        disc = "<details><summary>Documented differences (%d)</summary><ul>%s</ul></details>" % (len(li), "".join(li))
    body = (
            '<h2 id="source-proof">Source Proof</h2><div class="sp-box">'
            '<p><strong>%d of %d HUD fields verified</strong> against the public webcast overlay at %d milestones. %s '
            'Frames were sampled programmatically from the public stream at video time = T+0 offset + mission time + %s s, cropped to the telemetry overlay, and compared digit by digit with this page\'s data by eye on static proof sheets. No video was watched and no OCR was used for this check.</p>'
            '<p class="sp-small">%s</p>'
            '<p><a class="sp-btn sp-primary" href="/?flight=%s&amp;proof=1">Open Source Proof in the 3D viewer</a> '
            '<a class="sp-btn" href="/?flight=%s&amp;proof=video">Synced webcast video</a> '
            '<a class="sp-btn" href="%s" rel="noopener">Source webcast (YouTube)</a> '
            '<a class="sp-btn" href="/verify/%s.json">Proof manifest (JSON)</a></p>'
            '<div class="sp-grid">%s</div>%s'
            '<p class="sp-small">Cropped telemetry-overlay stills are shown strictly for independent verification, research, and educational reference. Telemetry is OCR-extracted from public webcasts and is not official provider data. Not affiliated with or endorsed by SpaceX, Rocket Lab, Blue Origin, ULA, or NASA. Method: <a href="https://github.com/egnaro9/flight-replay/blob/master/VERIFICATION_METHODOLOGY.md">VERIFICATION_METHODOLOGY.md</a>.</p>'
            '</div>') % (m["matches"], m["compared"], len(m["milestones"]), esc(m.get("clock_badge", "")) + ".", m["phase_s"],
                               esc(m["clock_offset_note"]), esc(fid), esc(fid), esc(m["source_url"]), esc(fid), "".join(figs), disc)
    return START + CSS + body + END


idx = json.load(open(os.path.join(DEPLOY, "verify", "index.json")))
for f in idx["flights"]:
    fid = f["flight_id"]
    m = json.load(open(os.path.join(DEPLOY, "verify", fid + ".json")))
    p = os.path.join(DEPLOY, "flights", fid, "index.html")
    h = open(p, encoding="utf-8").read()
    sec = section(m)
    if START in h:
        a = h.index(START); b = h.index(END) + len(END)
        h = h[:a] + sec + h[b:]
    else:
        anchor = "<h2>Provenance &amp; Verification</h2>"
        if h.count(anchor) == 1:
            h = h.replace(anchor, sec + "\n\n  " + anchor)
        else:   # compact template used by the Electron and New Glenn pages
            anchor = '<div class="prov">'
            assert h.count(anchor) == 1, (fid, "anchor")
            h = h.replace(anchor, sec + "\n  " + anchor)
    open(p, "w", encoding="utf-8").write(h)
    print("updated", fid, "stills", len(m["milestones"]))
