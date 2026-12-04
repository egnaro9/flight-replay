You wrote `glyphex.py` (glyph segmentation plus template matching to read a SpaceX webcast overlay). I ran it. Results on 60 random strips per launch against an independent transcription:
- Falcon 9 webcasts at 1920 px wide: 97 to 98 percent exact, zero wrong digits, all errors are dropouts (None).
- Starship webcast at 1280 px wide (s=0.667): only 71 percent exact. 13 emitted numbers were WRONG because the LAST digit was lost, e.g. 3082 read as 308, 26517 as 2651, 10239 as 1, 9782 as 9, 1299 for 12991, and 27 fields were dropouts (None), often over bright backgrounds.
Diagnosis for strip 02891 (1280 wide, text "3082", gauge digits 11-12 px wide, 17 px tall): connected components of (gray>200) were: '3' (74,70,11x17), '0' (89,70,11x17), '8' (104,70,12x17), and the final '2' FRAGMENTED into three pieces at (120,70,10x11), (120,82,2x4), (124,86,6x1) because the bottom stroke of the '2' is antialiased below 200. So the combined mask `gray>=200 & tophat>=40` is too strict at lower resolution.

Fix `segment()` (and only what it needs) so that:
1. Use hysteresis: seed = current strict mask; grow into 8-connected neighbours with gray >= 130 and tophat >= 25 (or similar), so antialiased strokes rejoin the glyph, while still limiting growth into bright cloud background (do not let a glyph merge with large bright regions; reject components larger than 1.6x the max digit box).
2. After component extraction, merge vertically adjacent fragments that overlap in x by at least 60 percent of the narrower one and whose union box is within the digit height and width limits.
3. Reject a group (return text None later) when a glyph box touches the strip edge. Keep the output dict format identical so the rest of the file works unchanged.
4. Drop-outs over bright background: consider also an inverted-contrast fallback is NOT needed; just make the thresholds degrade gracefully via the hysteresis.
Return ONLY the complete replacement text of `segment()` (and any new helper functions) in ONE ```python block. Do not rewrite other functions. Hyphens only, no other dashes. Here is the current segment():

```python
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


```
Constants and helpers in the file that you may use: `normalise(src, box)`, `_sign(stats, first, s)`, `_unit`.
