Thanks, your hysteresis patch worked: wrong digits dropped to zero on all three test launches. Remaining problem is dropouts on the 1280 px wide Starship strips (s=0.667).
Failing example: strip 02941.png, true text "3797" (left gauge). segment() returns for this gauge four glyph boxes (x,y,w,h): (80,70,5,17), (89,70,11,17), (104,70,12,18), (120,69,11,18). The first box is wrong: the real '3' spans x 73..85 and y 69..87, but the box starts at x=80 and is only 5 wide, so the template match scores 0.66 and the whole number is rejected. Another failing example: for the number "1731" (strip 02663.png) the boxes returned were (1039,70,9,17), (1052,70,12,17), (1068,69,11,19), (1085,70,5,17): the last digit '1' is fine at 5 wide but the first box is wrongly 9 wide, and the group score is 0.67, probably the same left-part loss problem on a different digit.
Gray values of that region (rows 66..89, cols 70..91; the '3' is on the left, the '7'-ish next glyph begins around col 88):
[[  2   1   1   2   1   2   0   0   0   0   0   0   0   0   0   0   0   0   1   1   1   1]
 [  2   1   1   5   1   3   0   0   0   0   0   0   0   0   0   0   0   0   1   1   1   1]
 [  2   1   1   3   9   3   0   0   0   4   0   0  12  13   0   4   0   0   0   0   0   0]
 [  2   2   4   0   0   0 107 121 100  90  74 103  91  37   0   0   0   0  33  73  94 102]
 [  3   3   9   0  29  89 228 239 237 223 194 231 237 190  67   0   5   0  48 175 242 225]
 [  4   4   3   0  89 193 251 222 163 132 150 168 221 236 171  41  20   0  27 146 157 114]
 [  4   4   0  58 202 255 188 125  62  29  58  52  97 234 255 102   4   0   0  29  48  41]
 [  2   2   0  32 112 152  62  29   0   0  34   1  34 227 255 102   4   0   8   5   4   0]
 [  2   1   0   0  16  17   3   0   0   0   3   0  13 216 255 102   4   0   8   0   0   0]
 [  2   1   0   0  10  11   1   0   0   0   0   9  55 213 255 102   4   0   5   0   0  12]
 [  3   2   0   0   5   6   0   0  23  10   8  16  93 244 248 100   0   0   9   0   0   4]
 [  3   3   1   0   4   4   0   0  71  88 114 122 188 255 150  36   9   0  12   0   2   0]
 [  4   4   2   1   4   4   0   0 144 229 197 211 248 255 119  31  11  15  18   0   2   0]
 [  4   4   4   3   4   6   4   2  87 146 151 166 206 231 197  38   0  17   0   0   0   0]
 [  5   5   4   2   1   0   1   1  23  80  51  45  83 249 251 119  41   0  45  19   5   0]
 [  5   5   4   3   0   0   0   0   4  23   0   0  34 217 255 131   1   0  13   0  23   0]
 [  4   4   0   9  16  69   6   0   0   0   0   0  37 223 255 126   2   0   6  11  22   3]
 [  4   4   0  33 128 197  80   6   4   6  11  20  48 194 255 102   3   0  11   0  16  10]
 [  4   4   0  23 164 255 216  68   0  27   6  29 145 230 255  96   3   0   5   8   8 119]
 [  1   1   0  10 103 204 255 185 121 118  95 124 221 255 197  65   3   0   0   0  52 201]
 [  1   1   0   0  17  89 225 236 217 188 215 225 222 199  80   3   1   0   0   9  67 195]
 [  0   0   0   0   0  18  47  89 135 143 147 157  91  20  20   0   0   0   0   0   0  72]
 [  1   1   0   0   2   1   6  20  51  90  26  26  23  20   3   0   0   0   0   0   0   0]
 [  1   1   0   0   0   0   1   5  11  16  17  16  15  12   3   0   0   0   0   0   1   2]]
You can see the left lobes of the '3' (values 200 to 255 at rows 70-73, cols 73-77) are bright and connected to the body through row 70-71 (cols 76-83, values 220-239), so I do not know why they are excluded. Possible causes in your code: the tophat mask, the hysteresis growth cap, the fragment merge rule, the digits-vs-smalls split (a fragment with h < 20*s is dropped), the 0.15 to 0.9 aspect check, or the 'touches-edge' rule.
Please find the actual bug by reasoning over the code and the data, and return a corrected `segment()` (complete, same output format) in ONE ```python block, plus 3 bullets naming the root cause. Hyphens only. Current segment():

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
