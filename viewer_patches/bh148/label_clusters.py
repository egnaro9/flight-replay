import pickle, sys, re, csv, numpy as np
from collections import Counter, defaultdict
S = sys.argv[1:]
allitems = []
for s in S:
    res = pickle.load(open(f'ocr/{s}.glyphs.pkl', 'rb'))
    ocr = {int(r['t']): r for r in csv.DictReader(open(f'ocr/{s}_raw.csv'))}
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
            boxes = [b for b, d in zip(g['boxes'], g['dots']) if not d]
            vecs = [v for v, d in zip(g['vecs'], g['dots']) if not d]
            allitems.append((s, t, field, vecs, boxes, ocr.get(t)))
V = np.stack([v for it in allitems for v in it[3]])
centers = []; members = []
owner = []
idx = 0
assign = []
for v in V:
    if centers:
        sc = np.stack(centers) @ v; j = int(sc.argmax())
    else:
        j = -1; sc = [0]
    if j >= 0 and sc[j] >= 0.93:
        members[j].append(idx); c = np.mean(V[members[j]], axis=0); centers[j] = c / np.linalg.norm(c)
    else:
        j = len(centers); centers.append(v / np.linalg.norm(v)); members.append([idx])
    assign.append(j); idx += 1
# label votes
votes = defaultdict(Counter)
k = 0
for s, t, field, vecs, boxes, o in allitems:
    n = len(vecs)
    lab = None
    if o is not None:
        if field in ('clock', 'clockg'):
            m = re.fullmatch(r'T[+-](\d\d):(\d\d):(\d\d)', o['clock'])
            if m and float(o['clock_conf']) >= 80:
                lab = ''.join(m.groups())
        else:
            txt = o[field]
            if re.fullmatch(r'\d+', txt or '') and float(o[field + '_conf']) >= 90:
                lab = txt
    if lab is not None and len(lab) == n:
        for i in range(n):
            votes[assign[k + i]][lab[i]] += 1
    k += n
labels = {}
for j in range(len(centers)):
    vt = votes[j]
    tot = sum(vt.values())
    if tot >= 5:
        ch, c = vt.most_common(1)[0]
        if c / tot >= 0.95:
            labels[j] = ch
    print(j, len(members[j]), dict(vt.most_common(3)), '->', labels.get(j))
pickle.dump(dict(centers=centers, labels=labels), open('ocr/clusters_labeled.pkl', 'wb'))
