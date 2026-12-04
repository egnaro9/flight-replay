```python
"""glyphex.py - glyph segmentation and template matching for telemetry overlay strips."""
import argparse
import csv
import json
import os
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

GH, GW = 24, 20          # normalised glyph size (rows, cols) -> 480-vector
MIN_SCORE = 0.80
CLUSTER_THR = 0.92
WORKERS = 8
_LIB = None              # (vec, lab) in worker processes


def _unit(v):
    v = np.asarray(v, np.float32).ravel().copy()
    v -= v.mean()
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-6 else v * 0


def normalise(src, box):
    """Crop box from masked gray, resize to height 24, pad to width 20, zero-mean unit-norm."""
    x, y, w, h = box
    crop = src[y:y + h, x:x + w]
    nw = int(min(GW, max(1, round(w * GH / max(h, 1)))))
    interp = cv2.INTER_AREA if h > GH else cv2.INTER_LINEAR
    small = cv2.resize(crop, (nw, GH), interpolation=interp)
    out = np.zeros((GH, GW), np.float32)
    o = (GW - nw) // 2
    out[:, o:o + nw] = small
    return _unit(out)


def _sign(stats, first, s):
    """Find '+' or '-' left of the first clock digit. Returns +1, -1 or None."""
    x0, y0, _, h0 = first
    best = None
    for x, y, w, h, _a in stats[1:].tolist():
        if x + w > x0 - 2 or x < x0 - 80 * s or y < y0 - 2 or y + h > y0 + h0 + 2:
            continue
        if not (6 * s <= w <= 22 * s):
            continue
        if 9 * s <= h <= 20 * s:
            cand = (x, 1)
        elif 2 * s <= h <= 7 * s and w >= 1.5 * h:
            cand = (x, -1)
        else:
            continue
        if best is None or cand[0] > best[0]:
            best = cand
    return best[1] if best else None


def segment(bar_bgr):
    """Return list of groups (dicts) sorted by x: kind, boxes, dots, vecs, sign, cx, cy, bbox."""
    gray = cv2.cvtColor(bar_bgr, cv2.COLOR_BGR2GRAY)
    H, W = gray.shape
    s = W / 1920.0
    k = int(round(13 * s)) | 1
    kern = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    tophat = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kern)   # local contrast: kills clouds
    mask = ((gray >= 200) & (tophat >= 40)).astype(np.uint8)
    src = gray.astype(np.float32) * mask
    _n, _lab, stats, _c = cv2.connectedComponentsWithStats(mask, connectivity=8)
    tol = max(2.0, 3 * s)
    digits, smalls = [], []
    for x, y, w, h, a in stats[1:].tolist():
        if 20 * s - 1 <= h <= 40 * s + 1 and 0.15 <= w / h <= 0.9 and a >= 0.2 * w * h:
            digits.append((x, y, w, h))
        elif max(w, h) <= 6 * s + 1 and min(w, h) >= 2:
            smalls.append((x, y, w, h))
    digits.sort()
    chains = []
    for d in digits:
        for g in chains:
            p = g[-1]
            gap = d[0] - (p[0] + p[2])
            if gap < -2 or abs((d[1] + d[3]) - (p[1] + p[3])) > tol:
                continue
            if abs(d[3] - p[3]) > max(3.0, 4 * s):
                continue
            between = any(m[0] >= p[0] + p[2] - 1 and m[0] + m[2] <= d[0] + 1 and
                          m[1] >= p[1] and m[1] + m[3] <= p[1] + p[3] + tol for m in smalls)
            if gap <= (30 * s if between else 14 * s):
                g.append(d)
                break
        else:
            chains.append([d])
    out = []
    for g in chains:
        hmed = float(np.median([d[3] for d in g]))
        base = float(np.median([d[1] + d[3] for d in g]))
        top = min(d[1] for d in g)
        glyphs = [(d, False) for d in g]
        sign = None
        if hmed >= 30.5 * s:
            if len(g) != 6:
                continue                      # clock-height clutter such as the 'T'
            kind = "clock"
            sign = _sign(stats, g[0], s)
        else:
            kind = "gauge"
            for m in smalls:                  # decimal dots: on baseline, in a gap between digits
                if m[0] < g[0][0] + g[0][2] - 1 or m[0] + m[2] > g[-1][0] + 1:
                    continue
                if abs(m[1] + m[3] - base) > tol:
                    continue
                if not all(m[0] >= d[0] + d[2] - 1 or m[0] + m[2] <= d[0] + 1 for d in g):
                    continue
                xa, xb = max(0, m[0] - 2), min(W, m[0] + m[2] + 2)
                hh = int(round(base)) - top
                if hh > 0:                    # context box: full digit height so the dot sits low
                    glyphs.append(((xa, top, xb - xa, hh), True))
            glyphs.sort()
        boxes = [b for b, _ in glyphs]
        x0 = min(b[0] for b in boxes)
        y0 = min(b[1] for b in boxes)
        x1 = max(b[0] + b[2] for b in boxes)
        y1 = max(b[1] + b[3] for b in boxes)
        out.append(dict(kind=kind, boxes=boxes, dots=[f for _, f in glyphs],
                        vecs=[normalise(src, b) for b in boxes], sign=sign,
                        cx=(x0 + x1) / 2.0 / W, cy=(y0 + y1) / 2.0 / H,
                        bbox=(x0, y0, x1 - x0, y1 - y0)))
    out.sort(key=lambda g: g["bbox"][0])
    return out


def load_lib(path):
    z = np.load(path, allow_pickle=False)
    vec = np.stack([_unit(v) for v in z["vec"]]).astype(np.float32)
    return vec, [str(c) for c in z["lab"]]


def classify(v, lib):
    """Best normalised correlation against the library. Returns (char, score)."""
    vec, lab = lib
    sc = vec @ v
    i = int(sc.argmax())
    score = float(sc[i])
    return (lab[i] if score >= MIN_SCORE else "?"), score


def read_group(g, lib):
    """Return (text or None, value or None, min_score)."""
    chars, scores = [], []
    for v, is_dot in zip(g["vecs"], g["dots"]):
        c, sc = classify(v, lib)
        if (is_dot and c != ".") or (not is_dot and not c.isdigit()):
            c = "?"
        chars.append(c)
        scores.append(sc)
    min_score = min(scores) if scores else 0.0
    if "?" in chars:
        return None, None, min_score
    text = "".join(chars)
    if g["kind"] == "clock":
        secs = int(text[0:2]) * 3600 + int(text[2:4]) * 60 + int(text[4:6])
        value = None if g["sign"] is None else float(g["sign"] * secs)
        return text, value, min_score
    try:
        return text, float(text), min_score
    except ValueError:                        # e.g. two dots
        return None, None, min_score


def list_strips(bar_dir):
    names = [f for f in os.listdir(bar_dir)
             if f.lower().endswith(".png") and os.path.splitext(f)[0].isdigit()]
    names.sort(key=lambda f: int(os.path.splitext(f)[0]))
    return [os.path.join(bar_dir, f) for f in names]


def _init(lib_path):
    global _LIB
    cv2.setNumThreads(1)
    if lib_path:
        _LIB = load_lib(lib_path)


def _boot_one(path):
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        return np.zeros((0, GH * GW), np.float32)
    vecs = [v for g in segment(img) for v in g["vecs"] if float(np.abs(v).sum()) > 0]
    return np.stack(vecs) if vecs else np.zeros((0, GH * GW), np.float32)


def _extract_one(path):
    t = int(os.path.splitext(os.path.basename(path))[0])
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    rows = []
    if img is None:
        return rows
    for g in segment(img):
        text, value, ms = read_group(g, _LIB)
        x, y, w, h = g["bbox"]
        rows.append([t, g["kind"], "%.4f" % g["cx"], "%.4f" % g["cy"],
                     "None" if text is None else text,
                     "None" if value is None else repr(value),
                     "%.3f" % ms, len(g["boxes"]), x, y, w, h])
    return rows


def cluster(vecs, thr=CLUSTER_THR):
    """Greedy clustering with running means. Returns (means, counts), largest first."""
    means = np.zeros((0, GH * GW), np.float32)
    sums, cnt = [], []
    for v in vecs:
        if sums:
            c = means @ v
            i = int(c.argmax())
            if c[i] > thr:
                sums[i] += v
                cnt[i] += 1
                means[i] = _unit(sums[i])
                continue
        sums.append(v.astype(np.float32).copy())
        cnt.append(1)
        means = np.vstack([means, v[None].astype(np.float32)])
    order = np.argsort(-np.asarray(cnt, np.int64), kind="stable")
    return means[order], np.asarray(cnt, np.int64)[order]


def make_sheet(means, cnt, path, limit=80, cols=10):
    n = min(limit, len(means))
    cw, ch, z = 90, 130, 3
    rows = max(1, (n + cols - 1) // cols)
    sheet = np.full((rows * ch, cols * cw, 3), 40, np.uint8)
    for i in range(n):
        m = means[i].reshape(GH, GW)
        m = (m - m.min()) / max(float(m.max() - m.min()), 1e-6) * 255.0
        tile = cv2.resize(m.astype(np.uint8), (GW * z, GH * z), interpolation=cv2.INTER_NEAREST)
        ox, oy = (i % cols) * cw, (i // cols) * ch
        sheet[oy + 26:oy + 26 + GH * z, ox + 15:ox + 15 + GW * z] = tile[:, :, None]
        cv2.putText(sheet, str(i), (ox + 15, oy + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                    (0, 255, 255), 1, cv2.LINE_AA)
        cv2.putText(sheet, "n=%d" % cnt[i], (ox + 8, oy + 120), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                    (0, 255, 0), 1, cv2.LINE_AA)
    cv2.imwrite(path, sheet)


def cmd_bootstrap(args):
    paths = []
    for d in args.bar_dirs:
        paths.extend(list_strips(d)[::max(1, args.every)])
    os.makedirs(args.out, exist_ok=True)
    with ProcessPoolExecutor(WORKERS, initializer=_init, initargs=(None,)) as ex:
        parts = list(ex.map(_boot_one, paths, chunksize=8))
    vecs = np.concatenate(parts) if parts else np.zeros((0, GH * GW), np.float32)
    means, cnt = cluster(vecs)
    np.savez(os.path.join(args.out, "clusters.npz"), vec=means, cnt=cnt)
    make_sheet(means, cnt, os.path.join(args.out, "sheet.png"))
    print("strips=%d glyphs=%d clusters=%d (sheet shows top %d)"
          % (len(paths), len(vecs), len(means), min(80, len(means))))


def cmd_build(args):
    z = np.load(os.path.join(args.boot, "clusters.npz"))
    with open(os.path.join(args.boot, "labels.json"), "r", encoding="utf-8") as f:
        labels = json.load(f)
    vec, lab = [], []
    for key, ch in labels.items():
        i = int(key)
        if ch == "x" or not (0 <= i < len(z["vec"])):
            continue
        if not (len(ch) == 1 and (ch.isdigit() or ch == ".")):
            raise SystemExit("bad label %r for cluster %s" % (ch, key))
        vec.append(z["vec"][i])
        lab.append(ch)
    if not vec:
        raise SystemExit("no usable labels")
    np.savez(args.out, vec=np.stack(vec).astype(np.float32), lab=np.array(lab))
    print("library: %d templates, chars=%s" % (len(lab), "".join(sorted(set(lab)))))


def cmd_extract(args):
    paths = list_strips(args.bar_dir)
    with ProcessPoolExecutor(WORKERS, initializer=_init, initargs=(args.lib,)) as ex:
        results = list(ex.map(_extract_one, paths, chunksize=16))
    n = 0
    with open(args.out_csv, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["t", "kind", "cx", "cy", "text", "value", "min_score", "n_glyphs",
                     "x", "y", "w", "h"])
        for rows in results:                  # already ordered by t, then by x
            wr.writerows(rows)
            n += len(rows)
    print("strips=%d rows=%d -> %s" % (len(paths), n, args.out_csv))


def main():
    ap = argparse.ArgumentParser(description="glyph segmentation and template matching")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bootstrap")
    b.add_argument("bar_dirs", nargs="+")
    b.add_argument("--every", type=int, default=3)
    b.add_argument("--out", default="boot/")
    b.set_defaults(fn=cmd_bootstrap)
    u = sub.add_parser("build")
    u.add_argument("boot")
    u.add_argument("--out", default="lib.npz")
    u.set_defaults(fn=cmd_build)
    e = sub.add_parser("extract")
    e.add_argument("bar_dir")
    e.add_argument("out_csv")
    e.add_argument("--lib", default="lib.npz")
    e.set_defaults(fn=cmd_extract)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
```

I have not run this against real strips, so the pixel thresholds are guesses from your description.

- **Deviations from your spec:** the minimum width/height ratio is 0.15, not 0.2, so a thin "1" survives. Glyphs are cropped from gray masked by the threshold, to keep bright backgrounds out of the vectors. Colons are not emitted as glyphs, so clock text is 6 digits. A clock-height group without exactly 6 digits (the "T", or a clock with a missed digit) is dropped with no row. Missing text/value is written as the literal `None`.
- **Local contrast check:** it is a top-hat with a 13*s square kernel plus the fixed 200 threshold. It assumes strokes are thinner than 13*s and the background is below about 215 gray. Glyphs over near-white cloud will drop out or fragment, and that group is then missing or has text None.
- **Touching or split glyphs:** a digit touching an arc ring or another digit, or one broken in two by thresholding, is lost. Nothing splits or merges components.
- **Decimal dot:** the dot is matched as a strip of full digit height, so the blob sits low in the vector. You will see it on the sheet as its own cluster or clusters to label ".". A junk speck on the baseline between two digits makes that group's text None.
- **Clock sign:** it is found by geometry only, as the nearest component within 80*s left of the first clock digit, tall for "+" and flat for "-". If the spacing is wider than that or the sign is washed out, value is None while text is still filled.