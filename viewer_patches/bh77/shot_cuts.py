#!/usr/bin/env python3
"""Shot-cut detection + sampling for AUTO CAM camera_cues.
Usage: shot_cuts.py VIDEO T0_VIDEO_S OUTDIR [--pre 10] [--post 665] [--thr 0.22] [--step 2]
Writes OUTDIR/cuts.json (scene-change cuts in MET seconds), OUTDIR/frames/f_<MET>.jpg (every STEP s),
and OUTDIR/sheet_XX.jpg contact sheets labelled with MET seconds.
Free and local: ffmpeg + PIL only."""
import argparse, json, os, re, subprocess
from PIL import Image, ImageDraw
ap = argparse.ArgumentParser()
ap.add_argument('video'); ap.add_argument('t0', type=float); ap.add_argument('out')
ap.add_argument('--pre', type=float, default=10); ap.add_argument('--post', type=float, default=665)
ap.add_argument('--thr', type=float, default=0.22); ap.add_argument('--step', type=float, default=2)
a = ap.parse_args()
os.makedirs(a.out + '/frames', exist_ok=True)
ss = a.t0 - a.pre; dur = a.pre + a.post
# 1) scene cuts (pts are relative to -ss)
p = subprocess.run(['ffmpeg','-hide_banner','-ss',str(ss),'-t',str(dur),'-i',a.video,'-vf',
    f"select='gt(scene,{a.thr})',showinfo",'-an','-f','null','-'],capture_output=True,text=True)
cuts = []
for m in re.finditer(r'pts_time:([0-9.]+)', p.stderr):
    cuts.append(round(float(m.group(1)) - a.pre, 2))
json.dump({'thr': a.thr, 'cuts_met_s': cuts}, open(a.out + '/cuts.json', 'w'), indent=1)
print('cuts', len(cuts))
# 2) interval frames
subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-ss',str(ss),'-t',str(dur),'-i',a.video,
    '-vf',f'fps=1/{a.step},scale=320:-1','-q:v','4',a.out + '/frames/n_%05d.jpg'],check=True)
files = sorted(f for f in os.listdir(a.out + '/frames') if f.startswith('n_'))
# rename to MET
for i, f in enumerate(files):
    met = -a.pre + i * a.step
    os.replace(f'{a.out}/frames/{f}', f'{a.out}/frames/f_{met:+07.1f}.jpg')
files = sorted(os.listdir(a.out + '/frames'), key=lambda s: float(s[2:-4]))
# 3) contact sheets 5 cols x 8 rows
cols, rows = 5, 8; per = cols * rows
for si in range(0, len(files), per):
    chunk = files[si:si + per]
    ims = [Image.open(f'{a.out}/frames/{f}') for f in chunk]
    w, h = ims[0].size
    sh = Image.new('RGB', (cols * w, rows * h), 'black'); d = ImageDraw.Draw(sh)
    for k, (f, im) in enumerate(zip(chunk, ims)):
        x, y = (k % cols) * w, (k // cols) * h
        sh.paste(im, (x, y)); d.rectangle([x, y, x + 62, y + 12], fill='black')
        d.text((x + 2, y + 1), f'T{float(f[2:-4]):+.0f}', fill='yellow')
    sh.save(f'{a.out}/sheet_{si // per:02d}.jpg', quality=80)
print('frames', len(files))
