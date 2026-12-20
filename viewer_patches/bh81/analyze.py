import json, math, statistics as st
def L(x): return math.log(max(x,1e-3))
for cam in ('onboard','chase'):
    for tag in ('beforeF','afterF'):
        d=json.load(open(f'{tag}_{cam}_alt.json')); rows=[r for r in d['rows'] if r['realAlt'] is not None]
        back_v=sum(1 for a,b in zip(rows,rows[1:]) if b['vehAlt']<a['vehAlt']-1e-6)
        back_c=sum(1 for a,b in zip(rows,rows[1:]) if b['camAlt']<a['camAlt']-1e-6)
        def win(lo,hi):
            rr=[(a,b) for a,b in zip(rows,rows[1:]) if lo<=a['req'] and b['req']<=hi]
            dc=[(L(b['camAlt'])-L(a['camAlt']))/(b['req']-a['req'])*100 for a,b in rr]
            dr=[(L(b['realAlt'])-L(a['realAlt']))/(b['req']-a['req'])*100 for a,b in rr]
            dv=[(b['vehAlt']-a['vehAlt'])/(b['req']-a['req']) for a,b in rr]
            return st.median(dc), st.median(dr), st.median(dv)
        print(cam,tag,'rows',len(rows),'errors',d['errors'][:2],'| backward steps (2s grid) veh',back_v,'cam',back_c)
        for n,(lo,hi) in (('T10-35',(10,35)),('T35-80',(35,80)),('T80-150',(80,150))):
            w=win(lo,hi); print('   %s median dln(camAlt) %.2f %%/s | real dln(alt) %.2f %%/s | rendered veh climb %.2f km/s'%(n,*w))
