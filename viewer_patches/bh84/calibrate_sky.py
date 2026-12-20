#!/usr/bin/env python3
"""Sky tint auto calibration for AUTO CAM shots (BH-84). Repeatable per flight.
For every chase/pad cue it renders one representative frame, compares the mean RGB of the top sky band of the real
webcast frame with the 3D frame and iterates the per cue sky tint (tR,tG,tB) until the two match.
usage: calibrate_sky.py --shots shots_in.json --out shots_out.json --flight ss15 [--base URL]
"""
import argparse, json, os, subprocess, sys
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proof_match as pm

def band_rgb(im):
    a = np.asarray(im.convert('RGB').resize((pm.W, pm.H)), dtype=np.float32) / 255.0
    return a[: int(pm.H * 0.18)].reshape(-1, 3).mean(axis=0)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='http://localhost:8784'); ap.add_argument('--flight', default='ss15')
    ap.add_argument('--shots', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--tmp', default='/tmp/bh84_cal'); ap.add_argument('--iters', type=int, default=4)
    ap.add_argument('--cues', default=None); ap.add_argument('--only-cues', default='')
    a = ap.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))
    os.makedirs(a.tmp, exist_ok=True)
    man = json.loads(subprocess.check_output(['curl', '-s', f'{a.base}/verify/{a.flight}.json']))
    base = json.load(open(a.cues)) if a.cues else man['camera_cues']
    shots = json.load(open(a.shots))
    init = {}
    for i, c in enumerate(base):
        s = shots.get(str(i + 1))
        if s:
            s = dict(s)
            if '_cam' in s: c['cam'] = s.pop('_cam')
            c['shot'] = s
    off = man['t0_video_s'] + man.get('phase_s', 0)
    frames = json.load(open(os.path.join(here, f'frames_{a.flight}.json')))
    out = {k: dict(v) for k, v in shots.items()}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--use-gl=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist', '--no-sandbox'])
        pg = b.new_page(viewport={'width': 1280, 'height': 720})
        pg.goto(f'{a.base}/?flight={a.flight}&cam=chase&t=0&ui=clean', wait_until='load')
        for _ in range(240):
            if pg.evaluate("() => !!(window.__fr && window.__fr.state && window.__fr.state().ready && window.__fr.globe)"): break
            pg.wait_for_timeout(500)
        pg.evaluate('() => window.__fr.pause()')
        pg.add_style_tag(content='#app > *:not(#stage){display:none !important} body > *:not(#app):not(script){display:none !important}')
        for i, cue in enumerate(sorted(base, key=lambda c: c['t'])):
            idx = str(i + 1)
            if cue['cam'] not in ('chase', 'pad') or not cue.get('shot'): continue
            if a.only_cues and idx not in a.only_cues.split(','): continue
            nxt = [c['t'] for c in sorted(base, key=lambda c: c['t'])][i + 1:i + 2]
            cand = [f for f in frames if f['t'] >= cue['t'] and (not nxt or f['t'] < nxt[0])]
            if not cand: continue
            fr = next((f for f in cand if '_mid_' in f['name']), cand[0])
            wpath = os.path.join(a.tmp, fr['name'] + '.png')
            subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', str(off + fr['t']), '-i', '/workspace/bh77/full_test.mp4', '-frames:v', '1', '-s', f'{pm.W}x{pm.H}', wpath], check=True)
            target = band_rgb(Image.open(wpath))
            sh = dict(cue['shot'])
            t = [sh.get('tR', 1.0), sh.get('tG', 1.0), sh.get('tB', 1.0)]
            pg.evaluate('(m) => window.__fr.setCam(m)', cue['cam'])
            pg.evaluate('(t) => window.__fr.seek(t)', fr['t'])
            lo = [None] * 3; hi = [None] * 3   # per channel bracket: (tint, value) below / above the target
            best = (9.0, list(t))
            for it in range(a.iters):
                sh.update(tR=float(t[0]), tG=float(t[1]), tB=float(t[2]))
                pg.evaluate('(c) => window.__fr.globe.setShot(c.s, c.t)', dict(s=sh, t=cue['t']))
                pg.wait_for_timeout(900)
                pth = os.path.join(a.tmp, 'cal.png'); pg.screenshot(path=pth)
                cur = band_rgb(Image.open(pth).resize((pm.W, pm.H)))
                ratio = (target + 0.004) / (cur + 0.004)
                err = float(np.abs(np.log(ratio)).max())
                print(f'cue {idx} {fr["name"]} it{it} tint={[round(x,3) for x in t]} web={np.round(target*255).astype(int).tolist()} 3d={np.round(cur*255).astype(int).tolist()} err={err:.3f}')
                if err < best[0]: best = (err, list(t))
                if err < 0.06: break
                nt = []
                for k in range(3):
                    if cur[k] < target[k]: lo[k] = (t[k], float(cur[k]))
                    else: hi[k] = (t[k], float(cur[k]))
                    if lo[k] and hi[k]:   # regula falsi in log tint
                        (x0, y0), (x1, y1) = lo[k], hi[k]
                        u = (target[k] - y0) / max(1e-6, (y1 - y0))
                        nt.append(float(np.exp(np.log(x0) + (np.log(x1) - np.log(x0)) * min(0.95, max(0.05, u)))))
                    else:
                        nt.append(float(np.clip(t[k] * ratio[k] ** 1.0 * (1.6 if cur[k] < target[k] else 0.6) ** (0 if (lo[k] and hi[k]) else 0), 0.02, 12.0)))
                t = nt
            t = best[1]
            out[idx].update(tR=round(t[0], 3), tG=round(t[1], 3), tB=round(t[2], 3))
        b.close()
    json.dump(out, open(a.out, 'w'), indent=1)

if __name__ == '__main__':
    main()
