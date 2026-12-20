#!/usr/bin/env python3
"""Proof Mode matching harness (BH-84).

Captures the Flight Replay 3D viewer at the same mission times as real webcast frames and builds
side-by-side strips (Real Webcast | Flight Replay 3D) plus quantitative metrics.

usage:
  proof_match.py --base http://localhost:8784 --flight ss15 --tag before --out OUTDIR
         [--video /workspace/bh77/full_test.mp4] [--only c02,c04] [--targets targets_ss15.json]
Needs: playwright (chromium via /usr/bin/google-chrome), ffmpeg, PIL, numpy.
Camera for each timestamp = the cue camera that AUTO CAM would choose (verify/<flight>.json camera_cues).
Metrics per frame (webcast vs 3D, both resized to 854x480, bottom 17 percent HUD band masked):
  sky_lum / sky_sat / sky_hue  : top 18 percent band
  mean_lum, contrast (std lum), mean R,G,B
  rocket: tail/nose pixel + length + angle (3D side projected exactly from the scene graph;
          webcast side from hand annotated targets file, optional)
"""
import argparse, json, math, os, subprocess, sys, colorsys
import numpy as np
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

W, H = 854, 480
HUD_FRAC = 0.17

def lum_stats(im):
    a = np.asarray(im.convert('RGB').resize((W, H)), dtype=np.float32) / 255.0
    body = a[: int(H * (1 - HUD_FRAC))]
    sky = a[: int(H * 0.18)]
    L = lambda x: 0.2126 * x[..., 0] + 0.7152 * x[..., 1] + 0.0722 * x[..., 2]
    r, g, b = [float(sky[..., i].mean()) for i in range(3)]
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    return dict(mean_lum=round(float(L(body).mean()), 4), contrast=round(float(L(body).std()), 4),
                R=round(float(body[..., 0].mean()), 4), G=round(float(body[..., 1].mean()), 4), B=round(float(body[..., 2].mean()), 4),
                sky_lum=round(float(L(sky).mean()), 4), sky_rgb=[round(r*255), round(g*255), round(b*255)], sky_hue=round(h * 360, 1), sky_sat=round(s, 3))

PROJ_JS = """() => {
  const g = window.__fr.globe, rig = g.simRig; if (!rig) return null;
  const cam = g.camera; cam.updateMatrixWorld(true);
  const out = {fov: cam.fov, camMode: g.camMode};
  const NOSE = (grp) => new grp.position.constructor(0, 1, 0).applyQuaternion(grp.quaternion).normalize();   // true rendered nose (after flips and attitude cues)
  const P = (grp, att, h) => {
    if (!grp || !att || !grp.visible) return null;
    const t = grp.position.clone(); const n = grp.position.clone().addScaledVector(NOSE(grp), h);
    const a = t.clone().project(cam), b = n.clone().project(cam);
    const px = (v) => [ (v.x * 0.5 + 0.5) * 854, (1 - (v.y * 0.5 + 0.5)) * 480 ];
    return {tail: px(a), nose: px(b), behind: a.z > 1, noseBehind: b.z > 1};
  };
  out.ship = P(rig.upper && rig.upper.group, rig.upperAtt, rig.upper && rig.upper.height);
  out.booster = P(rig.first && rig.first.group, rig.firstAtt, rig.first && rig.first.height);
  if (rig.first && rig.upper && rig.first.group && rig.upper.group) {
    const a = rig.first.group.position.clone().project(cam);
    const n = rig.upper.group.position.clone().addScaledVector(NOSE(rig.upper.group), rig.upper.height).project(cam);
    const px = (v) => [ (v.x * 0.5 + 0.5) * 854, (1 - (v.y * 0.5 + 0.5)) * 480 ];
    out.stack = {tail: px(a), nose: px(n), behind: a.z > 1, noseBehind: n.z > 1};
  }
  return out;
}"""

def rocket_geom(p):
    if not p or p.get('behind'): return None
    (tx, ty), (nx, ny) = p['tail'], p['nose']
    if p.get('noseBehind'):
        return dict(cx=None, cy=None, length=None, angle=None, tail=[round(tx, 1), round(ty, 1)], nose=None)
    return dict(cx=round((tx + nx) / 2, 1), cy=round((ty + ny) / 2, 1), length=round(math.hypot(nx - tx, ny - ty), 1),
                angle=round(math.degrees(math.atan2(-(ny - ty), nx - tx)), 1), tail=[round(tx, 1), round(ty, 1)], nose=[round(nx, 1), round(ny, 1)])

def cam_for(cues, t):
    k = None
    for c in cues:
        if c['t'] <= t: k = c
    return k

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='http://localhost:8784'); ap.add_argument('--flight', default='ss15')
    ap.add_argument('--tag', default='run'); ap.add_argument('--out', required=True)
    ap.add_argument('--video', default='/workspace/bh77/full_test.mp4'); ap.add_argument('--frames', default=None)
    ap.add_argument('--only', default=''); ap.add_argument('--targets', default=None)
    ap.add_argument('--cues', default=None); ap.add_argument('--keep-hud', action='store_true')
    ap.add_argument('--vcue', default='?flight={f}&cam=chase&t=0&ui=clean')
    a = ap.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))
    os.makedirs(a.out, exist_ok=True)
    man = json.load(open(os.path.join(os.environ.get('PM_SITE', '/workspace/bh84/site'), 'verify', a.flight + '.json'))) if not a.base.startswith('http') else json.loads(subprocess.check_output(['curl', '-s', f'{a.base}/verify/{a.flight}.json']))
    cues = sorted(json.load(open(a.cues)) if a.cues else man['camera_cues'], key=lambda c: c['t'])
    off = man['t0_video_s'] + man.get('phase_s', 0)
    frames = json.load(open(a.frames or os.path.join(here, f'frames_{a.flight}.json')))
    only = [x for x in a.only.split(',') if x]
    targets = json.load(open(a.targets)) if a.targets and os.path.exists(a.targets) else {}
    wdir = os.path.join(a.out, 'webcast'); os.makedirs(wdir, exist_ok=True)
    results, errors = [], []
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--use-gl=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist', '--no-sandbox'])
        pg = b.new_page(viewport={'width': 1280, 'height': 720})
        pg.on('console', lambda m: errors.append('console:' + m.text) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errors.append('pageerror:' + str(e)))
        pg.goto(a.base + '/' + a.vcue.format(f=a.flight), wait_until='load')
        for _ in range(240):
            if pg.evaluate("() => !!(window.__fr && window.__fr.state && window.__fr.state().ready && window.__fr.globe)"): break
            pg.wait_for_timeout(500)
        pg.evaluate('() => window.__fr.pause()')
        if not a.keep_hud:  # compare the picture only: hide every HUD/panel layer, keep the WebGL stage
            pg.add_style_tag(content='#app > *:not(#stage){display:none !important} body > *:not(#app):not(script){display:none !important}')
        for fr in frames:
            name, t = fr['name'], fr['t']
            if only and not any(name.startswith(o) for o in only): continue
            cue = cam_for(cues, t)
            wpath = os.path.join(wdir, name + '.png')
            if not os.path.exists(wpath):
                subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', str(off + t), '-i', a.video, '-frames:v', '1', '-s', f'{W}x{H}', wpath], check=True)
            pg.evaluate('(m) => window.__fr.setCam(m)', cue['cam'])
            pg.evaluate('(t) => window.__fr.seek(t)', t)
            # same call AUTO CAM makes (proof.js autoCamTick): hand the cue's optional shot to the globe
            pg.evaluate('(c) => { const g = window.__fr.globe; if (g && g.setShot) g.setShot(c.shot || null, c.t); }', cue)
            pg.wait_for_timeout(1800)
            ppath = os.path.join(a.out, f'{a.tag}_{name}.png')
            pg.screenshot(path=ppath)
            proj = pg.evaluate(PROJ_JS)
            wim, pim = Image.open(wpath).convert('RGB'), Image.open(ppath).convert('RGB').resize((W, H))
            mw, mp = lum_stats(wim), lum_stats(pim)
            row = dict(name=name, t=t, cam=cue['cam'], web=mw, viewer=mp,
                       delta={k: round(mp[k] - mw[k], 4) for k in mw if k != 'sky_rgb'},
                       ship3d=rocket_geom(proj and proj.get('ship')), booster3d=rocket_geom(proj and proj.get('booster')), stack3d=rocket_geom(proj and proj.get('stack')), fov=proj and proj.get('fov'))
            tg = targets.get(name)
            if tg:
                row['target'] = tg
                v = row.get(tg.get('veh', 'stack') + '3d')
                if v and tg.get('tail'):
                    err = dict(dtail=[round(v['tail'][0] - tg['tail'][0], 1), round(v['tail'][1] - tg['tail'][1], 1)])
                    if tg.get('nose') and v.get('nose'):
                        (tx, ty), (nx, ny) = tg['tail'], tg['nose']
                        wl = math.hypot(nx - tx, ny - ty); wa = math.degrees(math.atan2(-(ny - ty), nx - tx))
                        err.update(dnose=[round(v['nose'][0] - nx, 1), round(v['nose'][1] - ny, 1)], length_ratio=round(v['length'] / max(1, wl), 3), dangle=round(((v['angle'] - wa + 180) % 360) - 180, 1))
                    row['rocket_err'] = err
                elif tg.get('tail'):
                    row['rocket_err'] = 'vehicle not in frame'
            strip = Image.new('RGB', (W * 2 + 6, H + 22), (20, 20, 20))
            strip.paste(wim, (0, 22)); strip.paste(pim, (W + 6, 22))
            d = ImageDraw.Draw(strip)
            d.text((6, 5), f'Real Webcast  T{t:+.1f}s  cue {cue["cam"]}', fill=(255, 255, 255)); d.text((W + 12, 5), f'Flight Replay 3D ({a.tag})', fill=(255, 255, 255))
            strip.save(os.path.join(a.out, f'sbs_{a.tag}_{name}.png'))
            results.append(row)
        b.close()
    json.dump(dict(tag=a.tag, errors=errors[:10], rows=results), open(os.path.join(a.out, f'metrics_{a.tag}.json'), 'w'), indent=1)
    keys = ['mean_lum', 'contrast', 'sky_lum', 'sky_sat']
    print('frame'.ljust(26), ' '.join(k.rjust(9) for k in keys), 'rocket_err')
    for r in results:
        print(r['name'].ljust(26), ' '.join(str(r['delta'][k]).rjust(9) for k in keys), r.get('rocket_err', ''))
    print('mean |delta|', {k: round(float(np.mean([abs(r['delta'][k]) for r in results])), 4) for k in keys}, 'errors', errors[:3])

if __name__ == '__main__':
    main()
