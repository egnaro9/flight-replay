#!/usr/bin/env python3
import json, os, sys, subprocess

S = '/workspace/bh135-work/stage_site/'
W = '/workspace/bh135-work/'
ADDED = json.load(open(W + 'added.json'))

# Ensure uncertainty_s fallback on MECO/SECO for single-track splits where stage1 ends at MECO
for slug in ['f9-20250314-crew-10', 'f9-20251024-spainsat-ng-ii', 'f9-20250607-sirius-sxm-10']:
    p = S + 'data/' + slug + '.json'
    d = json.load(open(p))
    changed = False
    for e in d.get('events', []):
        if e.get('key') in ('meco', 'seco', 'max_q') and e.get('time_uncertainty_s') is None:
            e['time_uncertainty_s'] = 1
            changed = True
    if changed:
        json.dump(d, open(p, 'w'))

sys.path.insert(0, '/workspace/bh128-work')
import page_tpl
page_tpl.S = S
for slug in ADDED:
    d = json.load(open(S + 'data/' + slug + '.json'))
    has_mq = any(e.get('key') == 'max_q' for e in d.get('events', []))
    tpl_s = 'f9-20250528-starlink-10-32' if has_mq else 'f9-20251014-amazon-leo'
    page = page_tpl.build(slug, tpl_s, withheld=(not has_mq))
    open(S + 'flights/' + slug + '/index.html', 'w', encoding='utf-8').write(page)
    print(f'Page ok (F9, has_mq={has_mq}): {slug}')

# Update catalog.py path to bh135-work
cat_p = W + 'catalog.py'
ct = open(cat_p).read().replace('/workspace/bh134-work/', '/workspace/bh135-work/')
open(cat_p, 'w').write(ct)
subprocess.run(['python3', cat_p], check=True)

n_bumped = 0
for root, dirs, files in os.walk(S):
    for fn in files:
        if fn.endswith(('.html', '.js', '.css', '.json', '.txt', '.xml')):
            p = os.path.join(root, fn)
            txt = open(p, encoding='utf-8', errors='ignore').read()
            if 'v=20261229e' in txt:
                open(p, 'w', encoding='utf-8').write(txt.replace('v=20261229e', 'v=20261229f'))
                n_bumped += 1
print(f'Bumped v=20261229e -> v=20261229f in {n_bumped} files')
