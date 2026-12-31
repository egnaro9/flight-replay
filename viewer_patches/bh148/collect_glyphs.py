import sys, os, pickle, cv2
sys.path.insert(0, 'src')
from flightreplay import glyphs
d, out = sys.argv[1], sys.argv[2]
res = {}
for f in sorted(os.listdir(d)):
    if not f.endswith('.png'): continue
    t = int(f[:-4])
    img = cv2.imread(os.path.join(d, f))
    gs = []
    for g in glyphs.segment(img):
        gs.append(dict(kind=g['kind'], bbox=g['bbox'], boxes=g['boxes'], dots=g['dots'], vecs=[v for v in g['vecs']], sign=g['sign'], cx=g['cx'], cy=g['cy']))
    res[t] = gs
pickle.dump(res, open(out, 'wb'))
print(out, len(res))
