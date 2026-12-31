import os, filecmp, json
L='live_base/site'; S='stage_site'
def walk(root):
    out=set()
    for dp,dn,fn in os.walk(root):
        for f in fn:
            out.add(os.path.relpath(os.path.join(dp,f),root))
    return out
a=walk(L); b=walk(S)
added=sorted(b-a); removed=sorted(a-b)
changed=sorted(f for f in a&b if not filecmp.cmp(os.path.join(L,f),os.path.join(S,f),shallow=False))
print('added',len(added),'removed',len(removed),'changed',len(changed))
print('removed',removed)
from collections import Counter
def grp(f):
    p=f.split('/')
    if p[0] in ('data','flights') and len(p)>1: return p[0]+'/'+('*' if len(p)>2 or p[1].endswith('.json') else p[1])
    return f
print('added groups',Counter(grp(f) for f in added))
print('changed groups',Counter(grp(f) for f in changed))
print('changed non data/flights', [f for f in changed if not f.startswith(('data/','flights/'))])
print('changed flights pages', [f for f in changed if f.startswith('flights/') and not f.endswith('.csv')][:10], sum(1 for f in changed if f.startswith('flights/') and not f.endswith('.csv')))
print('changed csv', sum(1 for f in changed if f.endswith('.csv')))
json.dump({'added':added,'removed':removed,'changed':changed},open('treediff.json','w'),indent=1)
