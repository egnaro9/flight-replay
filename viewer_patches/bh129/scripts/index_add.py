import json
S='/workspace/bh129-work/stage_site/'
idx=json.load(open(S+'data/index.json'))
added=json.load(open('/workspace/bh129-work/added.json'))
names={e['name'] for e in idx}
assert not (set(added) & names)
def entry(slug):
    d=json.load(open(S+'data/'+slug+'.json'))
    m=d['meta']
    return {'name': slug, 'title': m['title'], 'family': m['family'], 'file': slug+'.json',
            'verification_status': 'not_fully_assessed', 'verification_label': 'Not Fully Assessed',
            'launch_utc': m['launch_utc'], 'launch_utc_precision': m['launch_utc_precision'], 'launch_utc_display': m['launch_utc_display']}
els=sorted([s for s in added if s.startswith('rl-')], key=lambda s: json.load(open(S+'data/'+s+'.json'))['meta']['launch_utc'], reverse=True)
pos=next(i for i,e in enumerate(idx) if e['name']=='rl_electron_n101')+1
for j,s in enumerate(els):
    idx.insert(pos+j, entry(s))
# starlink at end by date, after older flights
sl='f9-20250121-starlink-13-1'
d=sl[3:11]
tail_start=next(i for i,e in enumerate(idx) if e['name'].startswith('f9-2025'))
pos=next((i for i in range(tail_start, len(idx)) if idx[i]['name'][3:11] < d), len(idx))
idx.insert(pos, entry(sl))
json.dump(idx, open(S+'data/index.json','w'), separators=(',', ':'))
print('index', len(idx))
for i,e in enumerate(idx):
    if e['name'] in added or e['name'] in ('rl_electron_n101','bo_newglenn_ng2','f9-20250227-nova-c-im-2-others'):
        print(i, e['name'], e['family'], e['launch_utc'])
