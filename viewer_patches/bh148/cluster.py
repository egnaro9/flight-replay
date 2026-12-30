import pickle, sys, numpy as np, cv2
src = sys.argv[1]
res = pickle.load(open(src, 'rb'))
items = []  # (t, field, idx, vec, box)
for t, gs in res.items():
    for g in gs:
        x, y, w, h = g['bbox']
        cx, cy = g['cx'], g['cy']
        field = None
        if g['kind'] == 'clock': field = 'clock'
        elif 0.19 <= cx <= 0.235 and 0.2 <= cy <= 0.33: field = 'LS'
        elif 0.19 <= cx <= 0.25 and 0.38 <= cy <= 0.5: field = 'LA'
        elif 0.80 <= cx <= 0.85 and 0.2 <= cy <= 0.33: field = 'RS'
        elif 0.80 <= cx <= 0.86 and 0.38 <= cy <= 0.5: field = 'RA'
        elif 0.45 <= cx <= 0.56 and 0.3 <= cy <= 0.5 and h >= 24: field = 'clockg'
        if field is None: continue
        for i, (v, b, dot) in enumerate(zip(g['vecs'], g['boxes'], g['dots'])):
            if dot: continue
            items.append((t, field, i, v, b))
print('items', len(items))
from collections import Counter
print(Counter(i[1] for i in items))
# cluster
V = np.stack([i[3] for i in items])
centers = []; members = []
for k, v in enumerate(V):
    if centers:
        sc = np.stack(centers) @ v
        j = int(sc.argmax())
    else:
        j = -1; sc = [0]
    if j >= 0 and sc[j] >= 0.93:
        members[j].append(k)
        c = np.mean(V[members[j]], axis=0); c = c / np.linalg.norm(c)
        centers[j] = c
    else:
        centers.append(v.copy()); members.append([k])
order = sorted(range(len(centers)), key=lambda j: -len(members[j]))
print('clusters', len(centers))
# render cluster means as images with counts and field breakdown
tiles = []
for j in order[:60]:
    m = members[j]
    fc = Counter(items[k][1] for k in m)
    img = centers[j].reshape(24, 20)
    img = (img - img.min()) / (img.max() - img.min() + 1e-6)
    img = (255 - img * 255).astype(np.uint8)
    img = cv2.resize(img, (60, 72), interpolation=cv2.INTER_NEAREST)
    tile = np.full((100, 64), 255, np.uint8)
    tile[0:72, 2:62] = img
    cv2.putText(tile, f'{j}:{len(m)}', (2, 86), cv2.FONT_HERSHEY_SIMPLEX, 0.35, 0, 1)
    tiles.append(tile)
    print(j, len(m), dict(fc))
cols = 15
rows = (len(tiles) + cols - 1) // cols
sheet = np.full((rows * 100, cols * 64), 255, np.uint8)
for k, tl in enumerate(tiles):
    sheet[(k // cols) * 100:(k // cols) * 100 + 100, (k % cols) * 64:(k % cols) * 64 + 64] = tl
cv2.imwrite(sys.argv[2], sheet)
pickle.dump(dict(items=items, members=[members[j] for j in order], order=order), open(sys.argv[2] + '.pkl', 'wb'))
