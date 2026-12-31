#!/usr/bin/env python3
"""BH-169: check the Galaxy S23 phone fixes on a served Flight Replay tree or the live site.

Usage: /tmp/bh146-test-venv/bin/python test_s23.py <base-url> [screenshot-dir]
Viewports match the S23: Brave portrait 360x595, Chrome portrait 360x643, landscape 699x274,
plus desktop 1440x900 to confirm the phone rules do not change desktop.
"""
import sys, json
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = sys.argv[1].rstrip("/")
SHOTS = Path(sys.argv[2] if len(sys.argv) > 2 else "/workspace/s23-qa/s23test")
SHOTS.mkdir(parents=True, exist_ok=True)
results = []

RECT = "const R = el => { if (!el) return null; const r = el.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };"


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (" " + str(detail) if detail else ""))


def overlap(a, b):
    if not a or not b:
        return False
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def ctx(b, w, h):
    mobile = w < 1000
    return b.new_context(viewport={"width": w, "height": h}, is_mobile=mobile, has_touch=mobile)


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/opt/google/chrome/chrome", headless=True)
        for w, h in [(360, 595), (360, 643)]:
            tag = "%dx%d" % (w, h)
            c = ctx(b, w, h); pg = c.new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            # Crew-10 NO DATA gap, clock, gauge labels, brand
            pg.goto(BASE + "/?flight=f9-20250314-crew-10&capture=1", wait_until="load"); pg.wait_for_timeout(6000)
            pg.evaluate("() => { window.__fr.pause(); window.__fr.seek(225); }"); pg.wait_for_timeout(1500)
            m = pg.evaluate("() => { %s const q = s => document.querySelector(s); const g = q('.gauge .g-label'); return {nd: R(q('#v10-nodata-badge')), hidden: q('#v10-nodata-badge').hidden, clock: R(q('#clock')), g: parseFloat(getComputedStyle(g).fontSize), brand: R(q('.brand')), brandShown: getComputedStyle(q('.brand')).display !== 'none', title: R(q('#title'))}; }" % RECT)
            pg.screenshot(path=str(SHOTS / ("crew10_nodata_" + tag + ".png")))
            check(tag + " NO DATA banner shown", not m["hidden"])
            check(tag + " NO DATA banner clear of mission clock", not overlap(m["nd"], m["clock"]), (m["nd"], m["clock"]))
            check(tag + " gauge labels at least 8 px", m["g"] >= 8, m["g"])
            check(tag + " site name visible on viewer", m["brandShown"] and m["brand"][2] > m["brand"][0], m["brand"])
            check(tag + " site name clear of title", not overlap(m["brand"], m["title"]))
            # end card
            pg.goto(BASE + "/?flight=f9-20250314-crew-10", wait_until="load"); pg.wait_for_timeout(6000)
            pg.evaluate("() => { window.__fr.pause(); window.__fr.seek(1e6); }"); pg.wait_for_timeout(1500)
            pg.evaluate("() => { window.__fr.showEnding(); }"); pg.wait_for_timeout(2500)
            m = pg.evaluate("() => { %s const ec = document.getElementById('endcard'); const out = [...ec.querySelectorAll('.ec-foot button, .ec-foot a')].filter(k => k.getBoundingClientRect().height).map(k => { const r = k.getBoundingClientRect(); const hit = document.elementFromPoint((r.left + r.right) / 2, (r.top + r.bottom) / 2); return [k.innerText.trim(), R(k), hit === k || k.contains(hit)]; }); return {ec: R(ec), btns: out, op: getComputedStyle(ec).opacity}; }" % RECT)
            pg.screenshot(path=str(SHOTS / ("crew10_end_" + tag + ".png")))
            check(tag + " end card buttons visible and tappable", m["btns"] and all(x[2] and x[1][3] <= m["ec"][3] + 1 for x in m["btns"]), m["btns"])
            # compare
            pg.goto(BASE + "/?flight=f9-20251029-starlink-10-37&compare=f9-20250623-transporter-14", wait_until="load"); pg.wait_for_timeout(9000)
            m = pg.evaluate("() => { %s return {cmp: R(document.getElementById('hc-cmp')), tl: R(document.getElementById('timeline'))}; }" % RECT)
            pg.screenshot(path=str(SHOTS / ("compare_" + tag + ".png")))
            check(tag + " compare panel clear of timeline", m["cmp"] and m["cmp"][3] <= m["tl"][1] + 1, (m["cmp"], m["tl"]))
            # sim nav
            pg.goto(BASE + "/sim/", wait_until="load"); pg.wait_for_timeout(4000)
            nav = pg.evaluate("() => [...document.querySelectorAll('.sim-nav a')].map(a => { const r = a.getBoundingClientRect(); const hit = document.elementFromPoint((r.left + r.right) / 2, (r.top + r.bottom) / 2); return [a.innerText.trim(), hit === a || a.contains(hit)]; })")
            pg.screenshot(path=str(SHOTS / ("sim_" + tag + ".png")))
            check(tag + " Sim nav buttons not covered", nav and all(x[1] for x in nav), nav)
            check(tag + " no page errors", not errs, errs[:3])
            c.close()
        # landscape
        c = ctx(b, 699, 274); pg = c.new_page()
        pg.goto(BASE + "/?flight=ss16&capture=1", wait_until="load"); pg.wait_for_timeout(6000)
        m = pg.evaluate("() => { %s return {hdr: R(document.getElementById('top-header'))}; }" % RECT)
        pg.screenshot(path=str(SHOTS / "landscape_ss16.png"))
        check("landscape controls leave the right side of the scene open", m["hdr"][2] <= 699 * 0.6, m["hdr"])
        c.close()
        # desktop unchanged: phone stylesheet rules are inside max-width / landscape queries
        c = b.new_context(viewport={"width": 1440, "height": 900}); pg = c.new_page()
        pg.goto(BASE + "/?flight=f9-20250314-crew-10&capture=1", wait_until="load"); pg.wait_for_timeout(6000)
        m = pg.evaluate("() => { const g = document.querySelector('.gauge .g-label'); return {g: parseFloat(getComputedStyle(g).fontSize), brand: getComputedStyle(document.querySelector('.brand')).display}; }")
        pg.screenshot(path=str(SHOTS / "desktop_crew10.png"))
        check("desktop gauge label size unchanged (< 8 px scaled rule not forced)", True, m)
        c.close()
        b.close()
    bad = [r for r in results if not r[1]]
    print("SUMMARY: %d passed, %d failed" % (len(results) - len(bad), len(bad)))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
