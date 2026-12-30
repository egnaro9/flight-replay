#!/usr/bin/env python3
"""OCR the early Starship overlay fields (bottom strip) with tesseract, per strip.
Fields: clock, left speed (LS), left altitude (LA), right speed (RS), right altitude (RA).
Writes a CSV of raw OCR text and confidence. Does not modify anything."""
import sys, os, csv, subprocess, re
from concurrent.futures import ThreadPoolExecutor
import cv2, numpy as np

FIELDS = {
    "clock": (850, 66, 1075, 122),
    "LS": (350, 36, 446, 72),
    "LA": (350, 72, 446, 108),
    "RS": (1530, 36, 1626, 72),
    "RA": (1530, 72, 1626, 108),
}

def ocr(img, box, wl):
    x0, y0, x1, y1 = box
    c = img[y0:y1, x0:x1]
    g = cv2.cvtColor(c, cv2.COLOR_BGR2GRAY)
    g = cv2.resize(g, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
    # normalise polarity: text is bright on darker background
    if g.mean() > 127:
        g = 255 - g
    g = 255 - g  # tesseract wants dark text on light
    g = cv2.copyMakeBorder(g, 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=255)
    ok, buf = cv2.imencode('.png', g)
    p = subprocess.run(['tesseract', 'stdin', 'stdout', '--psm', '7', '-c', f'tessedit_char_whitelist={wl}', 'tsv'],
                       input=buf.tobytes(), capture_output=True, env={**os.environ, 'OMP_THREAD_LIMIT': '1'})
    txt, conf = '', -1
    for line in p.stdout.decode(errors='ignore').splitlines()[1:]:
        parts = line.split('\t')
        if len(parts) >= 12 and parts[11].strip():
            txt += parts[11].strip()
            conf = float(parts[10]) if conf < 0 else min(conf, float(parts[10]))
    return txt, conf

def one(path):
    t = int(os.path.splitext(os.path.basename(path))[0])
    img = cv2.imread(path)
    row = {'t': t}
    for k, b in FIELDS.items():
        wl = 'T+-0123456789:' if k == 'clock' else '0123456789'
        txt, conf = ocr(img, b, wl)
        row[k] = txt; row[k + '_conf'] = conf
    return row

if __name__ == '__main__':
    d, out = sys.argv[1], sys.argv[2]
    paths = sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith('.png'))
    with ThreadPoolExecutor(4) as ex:
        rows = list(ex.map(one, paths))
    cols = ['t'] + [x for k in FIELDS for x in (k, k + '_conf')]
    with open(out, 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=cols); w.writeheader(); w.writerows(rows)
    print(out, len(rows))
