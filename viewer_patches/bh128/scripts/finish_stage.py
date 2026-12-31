import json, os, sys, shutil, subprocess, re
sys.path.insert(0, '/workspace/bh128-work')
import page_tpl
W = '/workspace/bh128-work/stage_site'
S = W + '/'
page_tpl.S = S
L = '/workspace/bh128-work/live_base/site/'
idx = json.load(open(S + 'data/index.json'))
live_names = {e['name'] for e in json.load(open(L + 'data/index.json'))}
new = [e for e in idx if e['name'] not in live_names]
print('new', len(new))

# index order: keep existing order, place new entries by slug date, newest first, inside the Wave 2 tail
old = [e for e in idx if e['name'] in live_names]
start = next(i for i, e in enumerate(old) if e['name'].startswith('f9-2025'))
head, tail = old[:start], old[start:]
tail_all = list(tail)
for e in sorted(new, key=lambda e: e['name'], reverse=True):
    d = e['name'][3:11]
    pos = next((i for i, x in enumerate(tail_all) if x['name'][3:11] < d), len(tail_all))
    tail_all.insert(pos, e)
# stable: keep existing relative order for equal keys; slug dates are unique per flight but same-day flights exist
idx2 = head + tail_all
assert idx2[0]['name'] == 'ss16'
assert [e['name'] for e in idx2 if e['name'] in live_names] == [e['name'] for e in old]
for e in idx2:
    if e['name'] in live_names: continue
    d = json.load(open(S + 'data/' + e['name'] + '.json'))
    m = d['meta']
    st = (d.get('anomalies') or {}).get('status')
    e['title'] = m['title']
    e['verification_status'] = 'flagged' if st == 'flagged' else 'not_fully_assessed'
    e['verification_label'] = 'Flagged' if st == 'flagged' else 'Not Fully Assessed'
    e['launch_utc'] = m['launch_utc']
    e['launch_utc_precision'] = m['launch_utc_precision']
    e['launch_utc_display'] = m['launch_utc_display']
    # key order like existing entries
    order = ['name', 'title', 'family', 'file', 'verification_status', 'verification_label', 'launch_utc', 'launch_utc_precision', 'launch_utc_display']
    ne = {k: e[k] for k in order}
    e.clear(); e.update(ne)
json.dump(idx2, open(S + 'data/index.json', 'w'), separators=(',', ':'))
print('index', len(idx2))
for i, e in enumerate(idx2):
    if i >= start - 1 and (e['name'] not in live_names or i > len(idx2) - 4 or i < start + 1):
        print(i, e['name'], '' if e['name'] in live_names else 'NEW')

# pages
for e in new:
    slug = e['name']
    d = json.load(open(S + 'data/' + slug + '.json'))
    has_mq = any(ev['key'] == 'max_q' for ev in d['events'])
    tpl = 'f9-20250618-starlink-10-18' if has_mq else 'f9-20251014-amazon-leo'
    if has_mq:
        page = page_tpl.build(slug, tpl)
    else:
        page = page_tpl.build(slug, tpl, withheld=True)
        wh = [w for w in d.get('events_withheld') or [] if w.get('key') == 'max_q']
        reason = wh[0]['reason'] if wh else 'Max Q not reported'
        generic_note = 'Withheld because altitude overlay has a modelled gap across the Max Q window'
        generic_tile = 'Withheld due to altitude overlay gap across Max Q window'
        if 'altitude overlay' not in reason:
            page = page.replace(generic_note, 'Withheld: ' + page_tpl.esc(reason))
            page = page.replace(generic_tile, 'Withheld: ' + page_tpl.esc(reason))
        print(slug, 'max q withheld reason:', reason)
    open(S + 'flights/' + slug + '/index.html', 'w', encoding='utf-8').write(page)
print('pages written')
