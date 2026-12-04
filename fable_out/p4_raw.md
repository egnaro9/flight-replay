```python
def segment(bar_bgr):
    """Return list of groups (dicts) sorted by x: kind, boxes, dots, vecs, sign, cx, cy, bbox.

    Groups with a digit box touching the strip edge are dropped (so the field
    reads as missing/None downstream instead of a truncated number).
    """
    gray = cv2.cvtColor(bar_bgr, cv2.COLOR_BGR2GRAY)
    H, W = gray.shape
    s = W / 1920.0
    k = int(round(13 * s)) | 1
    kern = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    tophat = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kern)   # local contrast: kills clouds
    strong = _hysteresis_mask(gray, tophat, s) > 0

    # Weak-pixel growth done here, because on s < 1 strips the helper returns
    # only the strong (~200+) pixels. Weak = at least 40 % of the typical
    # strong level, within r px of a strong pixel (r never rounds to zero),
    # and 8-connected to a strong pixel.
    mask = strong
    if strong.any():
        level = float(np.median(tophat[strong]))
        low = max(30.0, 0.40 * level)
        r = max(2, int(np.ceil(4 * s)))
        near = cv2.dilate(strong.astype(np.uint8),
                          cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
        weak = (((tophat >= low) & (near > 0)) | strong).astype(np.uint8)
        _nw, wlab = cv2.connectedComponents(weak, connectivity=8)
        keep = np.unique(wlab[strong])
        mask = np.isin(wlab, keep[keep > 0])
    mask = mask.astype(np.uint8)

    src = gray.astype(np.float32) * mask
    _n, _lab, stats, _c = cv2.connectedComponentsWithStats(mask, connectivity=8)
    tol = max(2.0, 3 * s)
    comps = _merge_fragments([tuple(r) for r in stats[1:].tolist()], s)
    digits, smalls = [], []
    for x, y, w, h, a in comps:
        if _digit_like(w, h, a, s):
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
        if any(d[0] <= 0 or d[1] <= 0 or d[0] + d[2] >= W or d[1] + d[3] >= H for d in g):
            continue                          # glyph clipped by the strip edge: unreliable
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
```

I have not run this, and the 40 % weak threshold is my choice, so re-run the three passing launches as a regression check. By hand it gives roughly (74,69,12,19) for the '3' in 02941.

- **Root cause - hysteresis growth is a no-op at s=0.667.** The box (80,70,5,17) is exactly what a plain threshold at about 200 gives. The one-pixel-wide necks of the '3' dip just below it at x=80 in row 70 (194), x=80 in row 78 (197) and x=79 in row 86 (188). Cutting there leaves the right stroke as x 80..84, y 70..86. Proper hysteresis would have absorbed those pixels, so no weak pixels are being added.
- **Where the bug lives.** It is inside `_hysteresis_mask`, which was not in your paste, so I could not pin the line. My best guess is the growth cap rounding to zero for s < 1 (something like `int(c * s)`); check that and fix it there too. The patch above works around it by doing the growth in `segment()` with a radius that cannot reach zero.
- **Why the lobes vanished instead of merging.** The cut-off lobes are about 6x3 and 4x3 px. That is too short for a digit (h < 13.3) and too wide for a small (max side > 5), and the merge rule did not rejoin them, so they were silently dropped. The 5x17 stroke passes the aspect check (0.29) and survives as a fake digit. Tophat (strokes of 3-4 px against a 9 px kernel) and the touches-edge rule are not involved. The 9-wide '1' and 11-wide '3' in 02663 are probably the same effect, but I could not check that without its pixels.