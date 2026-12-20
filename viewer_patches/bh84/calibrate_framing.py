#!/usr/bin/env python3
"""Framing auto calibration for AUTO CAM shots (BH-84). Repeatable per flight.
Coordinate descent over the shot parameters so the projected 3D rocket (tail and nose pixels) lands on the hand annotated
webcast rocket (targets_<flight>.json). Only parameters listed in --free are moved.
usage: calibrate_framing.py --shots shots.json --out shots_out.json --cue 4 --frame c04_chase_mid_T+0076.8 --free az,dist,fov,sx,sy [--key 1]
"""
import argparse, json, math, os, subprocess, sys
from playwright.sync_api import sync_playwright
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proof_match as pm

STEP = dict(az=12.0, el=8.0, dist=0.25, fov=0.15, sx=0.08, sy=0.08, roll=5.0, look=0.1, side=0.5, height=0.05)   # dist and fov are relative steps
LIMITS = dict(az=(-180, 180), el=(-80, 85), dist=(0.3, 200), fov=(4, 90), sx=(-1.5, 1.5), sy=(-1.5, 1.5), roll=(-45, 45), look=(-1.5, 1.5), side=(-8, 8), height=(-1, 3))

def cost(proj, tg):
    v = proj.get(tg.get('veh', 'stack'))
    if not v or v.get('behind'): return 1e6
    c = math.hypot(v['tail'][0] - tg['tail'][0], v['tail'][1] - tg['tail'][1])
    if tg.get('nose') and not v.get('noseBehind'):
        c += math.hypot(v['nose'][0] - tg['nose'][0], v['nose'][1] - tg['nose'][1])
    return c

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='http://localhost:8784'); ap.add_argument('--flight', default='ss15')
    ap.add_argument('--shots', required=True); ap.add_argument('--out', required=True); ap.add_argument('--cues', default=None)
    ap.add_argument('--cue', required=True); ap.add_argument('--frame', required=True); ap.add_argument('--free', required=True)
    ap.add_argument('--key', type=int, default=None); ap.add_argument('--rounds', type=int, default=5)
    ap.add_argument('--targets', default=None)
    a = ap.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))
    man = json.loads(subprocess.check_output(['curl', '-s', f'{a.base}/verify/{a.flight}.json']))
    base = sorted(json.load(open(a.cues)) if a.cues else man['camera_cues'], key=lambda c: c['t'])
    shots = json.load(open(a.shots))
    targets = json.load(open(a.targets or os.path.join(here, f'targets_{a.flight}.json')))
    frames = {f['name']: f['t'] for f in json.load(open(os.path.join(here, f'frames_{a.flight}.json')))}
    tg = targets[a.frame]; t = frames[a.frame]
    ci = int(a.cue); cue = base[ci - 1]
    shot = json.loads(json.dumps(shots[a.cue]))
    cam = shot.pop('_cam', cue['cam'])
    tgt = shot['k'][a.key] if a.key is not None else shot
    free = a.free.split(',')
    defaults = dict(az=30, el=10, dist=2.9, fov=48, sx=0, sy=0, roll=0, look=0, side=1.45 if cam == 'pad' else 3.1, height=0.3)
    for k in free: tgt.setdefault(k, defaults[k])
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--use-gl=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist', '--no-sandbox'])
        pg = b.new_page(viewport={'width': 1280, 'height': 720})
        pg.goto(f'{a.base}/?flight={a.flight}&cam={cam}&t=0&ui=clean', wait_until='load')
        for _ in range(240):
            if pg.evaluate("() => !!(window.__fr && window.__fr.state && window.__fr.state().ready && window.__fr.globe)"): break
            pg.wait_for_timeout(500)
        pg.evaluate('() => window.__fr.pause()')
        pg.evaluate('(m) => window.__fr.setCam(m)', cam)
        pg.evaluate('(t) => window.__fr.seek(t)', t)
        cache = {}
        def ev(sh):
            key = json.dumps(sh, sort_keys=True)
            if key in cache: return cache[key]
            pg.evaluate('(c) => window.__fr.globe.setShot(c.s, c.t)', dict(s=sh, t=cue['t']))
            pg.wait_for_timeout(450)
            pr = pg.evaluate(pm.PROJ_JS)
            c = cost(pr, tg) if pr else 1e6
            cache[key] = c
            return c
        cur = ev(shot)
        print('start cost', round(cur, 1))
        for rd in range(a.rounds):
            improved = False
            for k in free:
                step = STEP[k]
                for sgn in (1, -1):
                    while True:
                        old = tgt[k]
                        new = old * (1 + sgn * step) if k in ('dist', 'fov') else old + sgn * step
                        lo, hi = LIMITS[k]; new = min(hi, max(lo, new))
                        if new == old: break
                        tgt[k] = round(new, 4)
                        c = ev(shot)
                        if c < cur - 0.3: cur = c; improved = True
                        else: tgt[k] = old; break
            print('round', rd, 'cost', round(cur, 1), {k: tgt[k] for k in free})
            if not improved:
                for k in free: STEP[k] *= 0.5
            if cur < 6: break
        b.close()
    shot_out = json.loads(json.dumps(shots[a.cue]))
    dst = shot_out['k'][a.key] if a.key is not None else shot_out
    for k in free: dst[k] = tgt[k]
    shots[a.cue] = shot_out
    json.dump(shots, open(a.out, 'w'), indent=1)
    print('final cost', round(cur, 1), {k: tgt[k] for k in free})

if __name__ == '__main__':
    main()
