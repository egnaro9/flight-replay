"""Final accuracy evaluation (director code). Truth = independent vision transcription of random strips.
Level 1 raw: per gauge field exact string match. Level 2 cleaned: track-level value after physics cleaning
(clean_plot output) vs truth mapped through the same track rules."""
import json, sys, numpy as np, pandas as pd
def num(x):
    try: return float(x)
    except: return np.nan
def isint(x): return isinstance(x, str) and "." not in x
def truth_track(name, v):
    L1, L2, R1, R2 = [v.get(k) for k in ("L1", "L2", "R1", "R2")]
    L1, L2, R1, R2 = [None if a is None else str(a) for a in (L1, L2, R1, R2)]
    if name == "f9a": return num(L1), num(L2)
    if name == "f9b":
        if L2 is None and L1 is not None and R1 is not None and R2 is None: return num(L1), num(R1)
        if isint(R1) and R2 is not None: return num(R1), num(R2)
        return num(L1), num(L2)
    if name == "ss15":
        if R1 is not None: return num(R1), num(R2)
        return num(L1), num(L2)
def clock_s(c):
    if not c: return None
    try:
        h, m, s = c.replace("T+", "").replace("T-", "").split(":"); return int(h)*3600+int(m)*60+int(s)
    except: return None
rows = []
for name in ["f9a", "f9b", "ss15"]:
    cl = pd.read_csv(f"out/{name}_clean.csv")
    ccol = "clock" if "clock" in cl.columns else cl.columns[0]
    cl = cl.drop_duplicates("t").set_index("t")
    for tag in ["", "_holdout"]:
        tr = json.load(open(f"out/{name}_truth{tag}.json"))["truth"]
        for t, v in tr.items():
            c = clock_s(v.get("clock"))
            tsp, tal = truth_track(name, v)
            c = int(t) if int(t) in cl.index else None   # evaluate by video time t; strips deduped by clock are excluded
            for kind, tv, col, scol in (("speed", tsp, "speed_kmh", "speed_status"), ("alt", tal, "alt_km", "alt_status")):
                if np.isnan(tv): continue
                cv = np.nan; st = "nogrid"
                for cc in ([c] if c is not None else []):
                    if cc in cl.index:
                        r = cl.loc[cc]; r = r.iloc[0] if isinstance(r, pd.DataFrame) else r
                        cv = r.get(col + "_clean", r.get(col, np.nan)); st = r.get(scol, "?")
                rows.append(dict(launch=name, sample="dev" if tag == "" else "holdout", t=int(t), kind=kind, truth=tv, clean=cv, status=st))
d = pd.DataFrame(rows); d.to_csv("out/final_eval_rows.csv", index=False)
print(d.status.value_counts().to_dict())
