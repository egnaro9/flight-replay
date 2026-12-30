#!/usr/bin/env python3
"""Flight 1 (720p SpaceX YouTube clip, upscaled strips not used: native 1280x720 strips).
Same templates and acceptance (MIN_SCORE 0.80 plus 0.04 margin) as early_read.py.
Left column numbers are the digit boxes left of the KM/H and KM unit labels (x < 296 at 1280 wide).
Clock: the clock group digits, colon dot boxes skipped. Writes pipeline glyphs.csv with the
stack readout placed in the right slots (later Starship layout)."""
import sys, os, csv, cv2
sys.path.insert(0, 'src'); sys.path.insert(0, '.')
from flightreplay import glyphs
import early_read
lib = early_read.load_templates()
d, out = sys.argv[1], sys.argv[2]
rows = []
log = []
for f in sorted(os.listdir(d)):
    if not f.endswith('.png'): continue
    t = int(f[:-4])
    img = cv2.imread(os.path.join(d, f))
    W = img.shape[1]
    sc = W / 1280.0
    fields = {}
    for g in glyphs.segment(img):
        x, y, w, h = g['bbox']
        cx, cy = g['cx'], g['cy']
        if 0.44 <= cx <= 0.57 and 0.3 <= cy <= 0.5 and x > 560 * sc:
            chars, scores = [], []
            for v, b, dot in zip(g['vecs'], g['boxes'], g['dots']):
                if dot: continue
                c, s = early_read.classify(v, lib)
                chars.append(c if c.isdigit() else '?'); scores.append(s)
            txt = ''.join(chars)
            if len(txt) == 6 and '?' not in txt:
                fields['clock'] = (txt, min(scores), len(chars))
            else:
                fields.setdefault('clock_bad', (txt, min(scores) if scores else 0, len(chars)))
            continue
        if 245 * sc <= x < 296 * sc and h <= 17 * sc:
            fld = 'LS' if cy < 0.36 else ('LA' if cy < 0.5 else None)
            if fld is None: continue
            chars, scores = [], []
            for v, b, dot in zip(g['vecs'], g['boxes'], g['dots']):
                if b[0] >= 296 * sc: continue
                if dot: chars.append('?'); scores.append(0); continue
                c, s = early_read.classify(v, lib)
                chars.append(c if c.isdigit() else '?'); scores.append(s)
            txt = ''.join(chars)
            if txt and '?' not in txt:
                fields[fld] = (txt, min(scores), len(chars))
            else:
                fields[fld + '_bad'] = (txt, min(scores) if scores else 0, len(chars))
    log.append((t, {k: v[0] for k, v in fields.items()}))
    if 'clock' in fields:
        txt, ms, n = fields['clock']
        rows.append([t, 'clock', '0.5100', '0.5700', txt, 'None', '%.3f' % ms, n, 0, 0, 0, 0])
    for fld, slot in (('LS', (0.83, 0.58)), ('LA', (0.92, 0.58))):
        if fld in fields:
            txt, ms, n = fields[fld]
            rows.append([t, 'gauge', '%.4f' % slot[0], '%.4f' % slot[1], txt, repr(float(txt)), '%.3f' % ms, n, 0, 0, 0, 0])
with open(out, 'w', newline='') as fh:
    w = csv.writer(fh)
    w.writerow(['t', 'kind', 'cx', 'cy', 'text', 'value', 'min_score', 'n_glyphs', 'x', 'y', 'w', 'h'])
    w.writerows(rows)
for t, fl in log:
    if t % 5 == 0 or any(k.endswith('_bad') for k in fl):
        print(t, fl)
