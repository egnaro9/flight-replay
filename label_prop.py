import numpy as np, json, sys
boot, seedstr = sys.argv[1], sys.argv[2]
seed = seedstr.split()
z = np.load(f'{boot}/clusters.npz'); V = z['vec']; V = V/np.linalg.norm(V, axis=1, keepdims=True)
n = len(seed)
lab = {str(i): seed[i] for i in range(n)}
good = [i for i in range(n) if seed[i] != 'x']
bad = [i for i in range(n) if seed[i] == 'x']
for i in range(n, len(V)):
    cg = max((V[j]@V[i], j) for j in good); cb = max((V[j]@V[i], j) for j in bad) if bad else (0, 0)
    if cg[0] > 0.90 and cg[0] > cb[0] + 0.02:
        # ambiguity check among good labels
        near = {seed[j] for j in good if V[j]@V[i] > cg[0]-0.03}
        lab[str(i)] = seed[cg[1]] if len(near) == 1 else 'x'
    else: lab[str(i)] = 'x'
json.dump(lab, open(f'{boot}/labels.json', 'w'))
cnt = z['cnt']; xs = [int(k) for k, v in lab.items() if v == 'x']
print('x clusters', len(xs), 'glyphs in x', int(cnt[xs].sum()), 'of', int(cnt.sum()))
