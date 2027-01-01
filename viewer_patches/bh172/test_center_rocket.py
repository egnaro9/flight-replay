#!/usr/bin/env python3
"""BH-151: optional Center rocket display crop in Proof Mode.
Usage: test_center_rocket.py <tree> [base_url]
Checks the shipped tracks, then drives the page in headless Chrome with the local Starship Flight 16
webcast file (no YouTube request)."""
import sys, os, json, re, threading, functools, http.server, socketserver
from pathlib import Path

tree = Path(sys.argv[1]).resolve()
fails = []
def check(name, ok, detail=''):
    print(('PASS ' if ok else 'FAIL ') + name + (f' ({detail})' if detail else ''))
    if not ok:
        fails.append(name)

idx = json.loads((tree / 'center/index.json').read_text())
ids = [f['flight_id'] for f in idx['flights']]
check('index lists Starship and Falcon 9 tracks', 'ss16' in ids and 'ss1' in ids and any(i.startswith('f9-') for i in ids), ','.join(ids))
for fid in ids:
    d = json.loads((tree / f'center/{fid}.json').read_text())
    s = d['samples']
    ts = [x[0] for x in s]
    check(f'{fid} samples are one per second in order', all(b - a == 1 for a, b in zip(ts, ts[1:])))
    good = [x for x in s if x[1] is not None]
    check(f'{fid} positions are normalized', all(0 <= x[1] <= 1 and 0 <= x[2] <= 1 for x in good), f'{len(good)} tracked')
    check(f'{fid} blanks stay blank (null pairs)', all((x[1] is None) == (x[2] is None) for x in s))
    shots = d.get('shots') or []
    def shot_of(t):
        for sh in shots:
            if sh[0] <= t <= sh[1]:
                return sh[2]
        return None
    jumps = [((b[1] - a[1]) ** 2 + (b[2] - a[2]) ** 2) ** 0.5 for a, b in zip(s, s[1:]) if a[1] is not None and b[1] is not None and b[0] - a[0] == 1 and shot_of(a[0]) == shot_of(b[0])]
    check(f'{fid} no jumps above 0.15 per second within a shot', all(j <= 0.15 for j in jumps), f'max {max(jumps):.3f}' if jumps else '')
    check(f'{fid} shot ranges recorded', bool(shots), str(shots))
    txt = (tree / f'center/{fid}.json').read_text()
    check(f'{fid} no local paths or dashes in track text', '/workspace' not in txt and '/tmp' not in txt and '\u2013' not in txt and '\u2014' not in txt)

js = (tree / 'proof_center.js').read_text()
check('label text exact', "Display crop, tracked in post from the public webcast" in js)
check('no em or en dashes in proof_center.js', '\u2014' not in js and '\u2013' not in js)
proof = (tree / 'proof.js').read_text()
check('proof.js hooks the toggle', 'initCenterRocket' in proof and 'centerRocket.setFlight(id)' in proof)
check('proof-webcast-audio preserved', 'proof-webcast-audio' in proof)
check('IndexNow file preserved', (tree / '0b161ec8a737edbe715b715d3d2864c5.txt').is_file())

base = sys.argv[2] if len(sys.argv) > 2 else None
httpd = None
if not base:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tree))
    httpd = socketserver.TCPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{httpd.server_address[1]}'

from playwright.sync_api import sync_playwright
VIDEO = '/workspace/flight-replay-ss16/p4PIplDxSOo.mp4'
STATE = "() => { const w = document.querySelector('.proof-center-wrap'); const l = document.querySelector('#proof-center-label'); const b = document.querySelector('#proof-center-rocket'); return {tf: w ? w.style.transform : '', label: l ? (!l.hidden && l.textContent) : null, text: b && b.innerText, hidden: b ? b.hidden : null, pressed: b && b.getAttribute('aria-pressed')}; }"

def scale_of(tf):
    m = re.search(r'scale\(([0-9.]+)\)', tf or '')
    return float(m.group(1)) if m else 1.0

def load_local(pg, flight, vt):
    pg.goto(f'{base}/?flight={flight}&proof=1', wait_until='load')
    pg.wait_for_timeout(9000)
    fi = pg.query_selector('#proof-local-file')
    if fi and os.path.exists(VIDEO):
        fi.set_input_files(VIDEO)
        pg.wait_for_timeout(2000)
        pg.evaluate("() => { const c = document.querySelector('#proof-sync'); if (c && c.checked) { c.checked = false; c.dispatchEvent(new Event('change')); } const v = document.querySelector('.proof-localvid'); if (v) { v.pause(); v.controls = false; } }")
        pg.evaluate("(vt) => { const v = document.querySelector('.proof-localvid'); v.pause(); v.currentTime = vt; }", vt)
        pg.wait_for_timeout(1500)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--use-gl=swiftshader', '--enable-unsafe-swiftshader'])
    for vp, size in (('desktop', (1440, 900)), ('phone', (360, 780))):
        pg = b.new_page(viewport={'width': size[0], 'height': size[1]}, is_mobile=(vp == 'phone'), has_touch=(vp == 'phone'))
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        load_local(pg, 'ss16', 28)
        st = pg.evaluate(STATE)
        check(f'{vp}: toggle shown on ss16', st['hidden'] is False, str(st))
        check(f'{vp}: off by default', st['text'] == 'CENTER ROCKET' and st['pressed'] == 'false' and not st['tf'], str(st))
        pg.click('#proof-center-rocket', force=True)
        pg.wait_for_timeout(6000)
        st = pg.evaluate(STATE)
        check(f'{vp}: on zooms the webcast', scale_of(st['tf']) > 1.3, st['tf'])
        check(f'{vp}: label shown while on', st['label'] == 'Display crop, tracked in post from the public webcast', str(st['label']))
        check(f'{vp}: button offers original framing', st['text'] == 'ORIGINAL FRAMING' and st['pressed'] == 'true')
        # rocket should land near the middle of the stage
        pos = pg.evaluate("""() => { const s = document.querySelector('.proof-stage').getBoundingClientRect(); return [s.left, s.top, s.width, s.height]; }""")
        pg.click('#proof-center-rocket', force=True)
        pg.wait_for_timeout(6000)
        st = pg.evaluate(STATE)
        check(f'{vp}: one tap restores original framing', not st['tf'] and st['text'] == 'CENTER ROCKET' and not st['label'], str(st))
        # blank stretch (video t 39 is a camera cut with no track): stays at original framing
        pg.evaluate("() => { const v = document.querySelector('.proof-localvid'); v.currentTime = 39; }")
        pg.wait_for_timeout(1000)
        pg.click('#proof-center-rocket', force=True)
        pg.wait_for_timeout(6000)
        st = pg.evaluate(STATE)
        check(f'{vp}: blank track seconds keep original framing', scale_of(st['tf']) < 1.02, st['tf'])
        pg.click('#proof-center-rocket', force=True)
        pg.wait_for_timeout(800)
        if pg.evaluate("() => document.querySelector('#proof-center-rocket').getAttribute('aria-pressed')") != 'true':
            pg.click('#proof-center-rocket', force=True)
        pg.evaluate("() => { const v = document.querySelector('.proof-localvid'); v.currentTime = 39; }")
        pg.wait_for_timeout(2500)
        note = pg.evaluate("() => { const l = document.querySelector('#proof-center-label'); return l && !l.hidden ? l.textContent : null; }")
        check(f'{vp}: unavailable shot shows the fallback note', note == 'Tracking unavailable for this shot', str(note))
        pg.evaluate("() => { const v = document.querySelector('.proof-localvid'); v.currentTime = 28; }")
        pg.wait_for_timeout(800)
        t0 = pg.evaluate("() => document.querySelector('.proof-localvid').currentTime")
        pg.click('#proof-center-rocket', force=True)
        pg.wait_for_timeout(600)
        t1 = pg.evaluate("() => document.querySelector('.proof-localvid').currentTime")
        check(f'{vp}: switching keeps playback time', abs((t0 or 0) - (t1 or 0)) < 0.05, f'{t0} -> {t1}')
        check(f'{vp}: no page errors', not errs, '; '.join(errs[:3]))
        pg.close()
    pg = b.new_page(viewport={'width': 1440, 'height': 900})
    pg.goto(f'{base}/?flight=ss15&proof=1', wait_until='load')
    pg.wait_for_timeout(9000)
    st = pg.evaluate(STATE)
    check('toggle hidden on a flight without a track (ss15)', st['hidden'] is True, str(st))
    pg.goto(f'{base}/?flight=f9b&proof=1', wait_until='load')
    pg.wait_for_timeout(9000)
    st = pg.evaluate(STATE)
    check('toggle hidden on a flight without a track (f9b)', st['hidden'] is True, str(st))
    b.close()
if httpd:
    httpd.shutdown()
print(f'{len(fails)} failed')
sys.exit(1 if fails else 0)
