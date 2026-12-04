import json, sys, pandas as pd, numpy as np, readings
F=["L1","L2","R1","R2"]
def norm(x): 
    if x is None or (isinstance(x,float) and np.isnan(x)): return None
    return str(x).strip()
def compare(name, col=None, df=None, tag=""):
    tr=json.load(open(f"out/{name}_truth{tag}.json"))["truth"]
    r=readings.assemble(f"out/{name}_groups.csv").set_index("t") if df is None else df
    rows=[]
    for t,v in tr.items():
        t=int(t)
        for f in F:
            tv=norm(v.get(f))
            ev=norm(r.loc[t,f]) if t in r.index else None
            rows.append(dict(t=t,field=f,truth=tv,ext=ev))
    d=pd.DataFrame(rows)
    return d
if __name__=="__main__":
    import os
    tag=os.environ.get("VTAG","")
    for n in ["f9a","f9b","ss15"]:
        d=compare(n,tag=tag); d.to_csv(f"out/{n}_cmp{tag}.csv",index=False)
        vis=d[d.truth.notna()]
        em=(vis.truth==vis.ext)
        emitted=vis[vis.ext.notna()]
        print(n,"truth fields",len(vis),"exact",em.sum(),f"({em.mean():.3f}) missing(None)",vis.ext.isna().sum(),"wrong-emitted",(emitted.truth!=emitted.ext).sum(),"spurious(extracted but truth null)",((d.truth.isna())&d.ext.notna()).sum())
