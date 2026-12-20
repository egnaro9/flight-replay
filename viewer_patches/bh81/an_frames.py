import json,math
for tag in ('beforeP','afterP'):
    d=json.load(open(f'{tag}_frames.json')); print(tag,'errors',d['errors'][:3])
    for t0,rows in d['res'].items():
        def sd(f):
            v=[f(r) for r in rows]; return max(abs(v[i+1]-2*v[i]+v[i-1]) for i in range(1,len(v)-1))
        fw=lambda k:(lambda r:r['fwd'][k])
        print(f" T{t0}: frames {len(rows)} span {rows[-1]['t']-rows[0]['t']:.2f}s | camAlt rise {rows[-1]['camAlt']-rows[0]['camAlt']:.3f} km | max 2nd-diff camAlt {sd(lambda r:r['camAlt']):.5f} km, cam-vs-vehicle x/y/z {sd(lambda r:r['rel'][0]):.5f}/{sd(lambda r:r['rel'][1]):.5f}/{sd(lambda r:r['rel'][2]):.5f} km, look dir {max(sd(fw(0)),sd(fw(1)),sd(fw(2))):.6f} | Earth-center screen drift x {abs(rows[-1]['earth'][0]-rows[0]['earth'][0]):.4f} y {abs(rows[-1]['earth'][1]-rows[0]['earth'][1]):.4f} NDC")
