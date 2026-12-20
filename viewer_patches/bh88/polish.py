#!/usr/bin/env python3
import json, sys

SITE = sys.argv[1] if len(sys.argv) > 1 else '/workspace/bh88/site'

# 1. Polish sim_pbr_wear.js (hex scale 56, bandLo=0.12/bandHi=0.62, S42 decal facing ONBOARD camera)
p = SITE + '/sim_pbr_wear.js'
s = open(p).read()
s = s.replace('const cols = options.tileColumns || 44;', 'const cols = options.tileColumns || 56;')
s = s.replace('const bandLo = 0.255;\n    const bandHi = 0.745;', 'const bandLo = 0.12;\n    const bandHi = 0.62;')
s = s.replace('const px = Math.round(w * 0.785);\n    const py = Math.round(h * 0.24);', 'const px = Math.round(w * 0.655);\n    const py = Math.round(h * 0.24);')
s = s.replace('const pw = Math.round(w * 0.078);\n    const ph = Math.round(h * 0.155);', 'const pw = Math.round(w * 0.088);\n    const ph = Math.round(h * 0.175);')
open(p, 'w').write(s)

# 2. Polish sim_vehicles.js (Cue 10 splashdown cloud tighter width + brighter surface fire core)
p2 = SITE + '/sim_vehicles.js'
sv = open(p2).read()
sv = sv.replace('const spreadW = H * (0.9 + 1.45 * grow);', 'const spreadW = H * (0.48 + 0.62 * grow);')
sv = sv.replace('const cloudH = H * (0.45 + 0.55 * grow);', 'const cloudH = H * (0.38 + 0.42 * grow);')
sv = sv.replace('const s = H * p.sz * (0.65 + 0.55 * grow);', 'const s = H * p.sz * (0.42 + 0.36 * grow);')
sv = sv.replace('f.mat.opacity = 0.65 * fireFade * flick;', 'f.mat.opacity = 0.92 * fireFade * flick;')
open(p2, 'w').write(sv)

# 3. Polish data/ss15.json (measured +32 deg ONBOARD mount offset for T+33..T+203 so Earth sits in upper-right)
p3 = SITE + '/data/ss15.json'
d = json.load(open(p3))
for c in d.get('attitude_cues', []):
    if c.get('vehicle') == 'ship':
        if c['t'] <= 150:
            c['roll_deg'] = 171.0
            c['source'] = 'webcast onboard T+33.3..T+149.2 limb normal 139.1 deg + 32 deg mount offset (roll_from_frames.py, Earth upper-right)'
        elif c['t'] <= 210:
            c['roll_deg'] = 166.0
            c['source'] = 'webcast onboard T+202.8 limb normal 133.7 deg + 32 deg mount offset (roll_from_frames.py, Earth upper-right)'
open(p3, 'w').write(json.dumps(d, separators=(',', ':')))

# 4. Polish verify/ss15.json (Cue 10 wide offshore framing)
p4 = SITE + '/verify/ss15.json'
v = json.load(open(p4))
for c in v.get('camera_cues', []):
    if abs(c.get('t', 0) - 408.4) < 0.5:
        c['shot'].update({
            'dist': 10.5,
            'el': 4.5,
            'fov': 26,
            'look': 0.25,
            'sy': -0.04,
        })
open(p4, 'w').write(json.dumps(v, indent=2) + '\n')

# 5. Update capture_verify.py Proof Mode check to wait for ready
p5 = '/workspace/bh88/capture_verify.py'
cv = open(p5).read()
cv = cv.replace(
    'page2.goto(base + "/?flight=ss15&proof=1", wait_until="load")\n        page2.wait_for_timeout(1200)',
    'page2.goto(base + "/?flight=ss15&proof=1", wait_until="load")\n        for _ in range(120):\n            if page2.evaluate("() => !!(window.__fr && window.__fr.state && window.__fr.state().ready)"):\n                break\n            page2.wait_for_timeout(150)\n        page2.wait_for_timeout(800)'
)
open(p5, 'w').write(cv)
print("Polish patches applied OK")
