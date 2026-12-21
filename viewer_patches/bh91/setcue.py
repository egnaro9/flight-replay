import json,sys
p='/workspace/bh91/site/verify/ss15.json'
d=json.load(open(p))
c=[x for x in d['camera_cues'] if abs(x['t']-5.8)<1e-6][0]
ks=c['shot']['k'][:2]
last=dict(ks[1])
extra=json.loads(sys.argv[1])
new=[]
for e in extra:
    k=dict(last); k.update(e); new.append(k)
c['shot']['k']=ks+new
json.dump(d,open(p,'w'),indent=2)
print(json.dumps(c['shot']['k']))
