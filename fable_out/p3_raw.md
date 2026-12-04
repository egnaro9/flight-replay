```python
def _digit_like(w, h, a, s):
    """Same digit-box test the original segment() used."""
    return (h > 0 and 20 * s - 1 <= h <= 40 * s + 1 and
            0.15 <= w / float(h) <= 0.9 and a >= 0.2 * w * h)


def _hysteresis_mask(gray, tophat, s):
    """Strict seed mask grown into weak (antialiased) pixels, with conservative fallbacks.

    A weak component is accepted only if it holds a strict seed, is not larger
    than 1.6x the max digit box, is digit-shaped, and does not extend any
    strict digit inside it by more than a few px (which would mean it swallowed
    a neighbouring digit or a decimal dot). Everything else keeps its strict
    pixels only, so dots, signs and cloud regions behave exactly as before.
    """
    strict = (gray >= 200) & (tophat >= 40)
    weak = (gray >= 130) & (tophat >= 25)
    strict_u8 = strict.astype(np.uint8)
    n_s, lab_s, st_s, _c = cv2.connectedComponentsWithStats(strict_u8, connectivity=8)
    if n_s <= 1:
        return strict_u8
    n_w, lab_w, st_w, _c = cv2.connectedComponentsWithStats(weak.astype(np.uint8), connectivity=8)
    pairs = np.unique(np.stack([lab_w[strict], lab_s[strict]], axis=1), axis=0)
    inside = {}
    for wl, sl in pairs.tolist():
        inside.setdefault(wl, []).append(sl)
    max_h = 40 * s + 1
    max_w = 0.9 * max_h
    grow = max(2, int(round(3 * s)))
    keep = np.zeros(n_w, dtype=bool)
    for wl, sls in inside.items():
        if wl == 0:
            continue
        x, y, w, h, a = st_w[wl].tolist()
        if w > 1.6 * max_w or h > 1.6 * max_h:
            continue                          # merged with a large bright region
        if not _digit_like(w, h, a, s):
            continue
        ok = True
        for sl in sls:
            sx, sy, sw, sh, sa = st_s[sl].tolist()
            if _digit_like(sw, sh, sa, s):
                if (sx - x > grow or sy - y > grow or
                        (x + w) - (sx + sw) > grow or (y + h) - (sy + sh) > grow):
                    ok = False                # swallowed a neighbour digit or a dot
                    break
        keep[wl] = ok
    return (strict | keep[lab_w]).astype(np.uint8)


def _merge_fragments(comps, s):
    """Merge vertically adjacent fragments (x overlap >= 60 percent of the narrower one)
    when the union box still fits the digit height and width limits."""
    min_h = 20 * s - 1
    max_h = 40 * s + 1
    max_w = 0.9 * max_h
    vtol = max(2.0, 3 * s)
    fixed = [c for c in comps if c[2] > max_w or c[3] > max_h]
    cand = [list(c) for c in comps if not (c[2] > max_w or c[3] > max_h)]
    if len(cand) > 400:                       # very noisy strip: skip merging
        return [tuple(c) for c in comps]
    changed = True
    while changed:
        changed = False
        n = len(cand)
        for i in range(n):
            a = cand[i]
            for j in range(i + 1, n):
                b = cand[j]
                if _digit_like(a[2], a[3], a[4], s) and _digit_like(b[2], b[3], b[4], s):
                    continue
                ox = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
                if ox < 0.6 * min(a[2], b[2]):
                    continue
                vgap = max(a[1], b[1]) - min(a[1] + a[3], b[1] + b[3])
                if vgap > vtol:
                    continue
                ux = min(a[0], b[0])
                uy = min(a[1], b[1])
                uw = max(a[0] + a[2], b[0] + b[2]) - ux
                uh = max(a[1] + a[3], b[1] + b[3]) - uy
                if uh > max_h or uw > 0.9 * max(uh, min_h):
                    continue
                cand[i] = [ux, uy, uw, uh, a[4] + b[4]]
                del cand[j]
                changed = True
                break
            if changed:
                break
    return [tuple(c) for c in cand] + [tuple(c) for c in fixed]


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
    mask = _hysteresis_mask(gray, tophat, s)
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