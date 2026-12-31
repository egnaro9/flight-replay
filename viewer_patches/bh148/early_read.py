#!/usr/bin/env python3
"""Early Starship overlay reader (Flights 1 to 8 layout).

Uses the copied pipeline's own segmentation (src/flightreplay/glyphs.py) and adds
templates for the earlier overlay font, learned from clusters whose labels were
voted by independent tesseract reads (>= 95 percent agreement, >= 5 votes).
Acceptance stays at the pipeline threshold MIN_SCORE = 0.80, plus a margin rule:
the best template of a different character must score at least MARGIN lower.
Writes glyphs.csv in the pipeline format.
"""
import sys, os, csv, pickle
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'src'))
from flightreplay import glyphs

MIN_SCORE = glyphs.MIN_SCORE   # 0.80, unchanged
MARGIN = 0.04

def load_templates(path='ocr/clusters_labeled.pkl'):
    d = pickle.load(open(path, 'rb'))
    vec, lab = [], []
    for j, ch in d['labels'].items():
        vec.append(d['centers'][j]); lab.append(ch)
    base_vec, base_lab = glyphs.load_lib(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'src/flightreplay/templates.npz'))
    vec = np.vstack([np.stack(vec)] + [base_vec]); lab = lab + list(base_lab)
    return vec.astype(np.float32), lab

def classify(v, lib):
    vec, lab = lib
    sc = vec @ v
    i = int(sc.argmax()); score = float(sc[i]); ch = lab[i]
    other = max([float(s) for s, l in zip(sc, lab) if l != ch] or [-1.0])
    if score >= MIN_SCORE and score - other >= MARGIN:
        return ch, score
    return '?', score

def field_of(g, clock_min_h):
    x, y, w, h = g['bbox']; cx, cy = g['cx'], g['cy']
    if g['kind'] == 'clock': return 'clock'
    # Clock whose colons were segmented as dot boxes: 6 digit boxes plus dot boxes.
    if 0.45 <= cx <= 0.56 and 0.3 <= cy <= 0.5 and h >= clock_min_h and len([d for d in g['dots'] if not d]) == 6: return 'clock'
    if 0.19 <= cx <= 0.235 and 0.2 <= cy <= 0.33: return 'LS'
    if 0.19 <= cx <= 0.25 and 0.38 <= cy <= 0.5: return 'LA'
    if 0.80 <= cx <= 0.85 and 0.2 <= cy <= 0.33: return 'RS'
    if 0.80 <= cx <= 0.86 and 0.38 <= cy <= 0.5: return 'RA'
    return None

def read_group(g, lib):
    chars, scores = [], []
    clock = g.get('_clock', False)
    for v, is_dot in zip(g['vecs'], g['dots']):
        if clock and is_dot:
            continue                      # colon in the mission clock, not a decimal point
        c, sc = classify(v, lib)
        if (is_dot and c != '.') or (not is_dot and not c.isdigit()):
            c = '?'
        chars.append(c); scores.append(sc)
    ms = min(scores) if scores else 0.0
    if '?' in chars:
        return None, ms
    return ''.join(chars), ms

def main():
    import cv2
    d, out, clock_min_h = sys.argv[1], sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 24
    lib = load_templates()
    rows = []
    for f in sorted(os.listdir(d)):
        if not f.endswith('.png'): continue
        t = int(f[:-4])
        img = cv2.imread(os.path.join(d, f))
        for g in glyphs.segment(img):
            fld = field_of(g, clock_min_h)
            g['_clock'] = fld == 'clock'
            text, ms = read_group(g, lib)
            kind = 'clock' if fld == 'clock' else 'gauge'
            value = None
            if text is not None and kind == 'clock':
                secs = int(text[0:2]) * 3600 + int(text[2:4]) * 60 + int(text[4:6])
                value = None if g['sign'] is None else float(g['sign'] * secs)
            elif text is not None:
                try: value = float(text)
                except ValueError: text = None
            x, y, w, h = g['bbox']
            rows.append([t, kind, '%.4f' % g['cx'], '%.4f' % g['cy'], 'None' if text is None else text,
                         'None' if value is None else repr(value), '%.3f' % ms, len(g['boxes']), x, y, w, h, fld or ''])
    with open(out, 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['t', 'kind', 'cx', 'cy', 'text', 'value', 'min_score', 'n_glyphs', 'x', 'y', 'w', 'h', 'field'])
        w.writerows(rows)
    print(out, len(rows))

if __name__ == '__main__':
    main()
