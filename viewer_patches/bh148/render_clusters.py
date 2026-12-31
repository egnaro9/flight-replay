import pickle, numpy as np, cv2, sys
d = pickle.load(open('ocr/clusters_labeled.pkl', 'rb'))
centers = d['centers']; labels = d['labels']
want = [int(x) for x in sys.argv[1].split(',')]
tiles=[]
for j in want:
    img = centers[j].reshape(24, 20)
    img = (img - img.min()) / (img.max() - img.min() + 1e-6)
    img = (255 - img * 255).astype(np.uint8)
    img = cv2.resize(img, (60, 72), interpolation=cv2.INTER_NEAREST)
    tile = np.full((100, 64), 255, np.uint8); tile[0:72, 2:62] = img
    cv2.putText(tile, f'{j}:{labels.get(j, "?")}', (2, 90), cv2.FONT_HERSHEY_SIMPLEX, 0.4, 0, 1)
    tiles.append(tile)
cv2.imwrite(sys.argv[2], np.hstack(tiles))
