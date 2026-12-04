"""Turn per-strip field readings into one primary-vehicle series (director glue code, uses declared layout rules)."""
import numpy as np, pandas as pd, readings
def f(x):
    try: return float(x)
    except: return np.nan
def isint(x): return isinstance(x, str) and "." not in x
def build(name):
    r = readings.assemble(f"out/{name}_groups.csv")
    r = r[r.clock_abs.notna()].copy()
    # liftoff: first strip where clock sequence starts increasing (min of abs clock); strips before are T-
    i0 = r.clock_abs.idxmin(); t_lift = r.loc[i0, "t"]
    r = r[r.t >= t_lift].copy()
    rows = []
    for _, x in r.iterrows():
        sp = al = g = np.nan; veh = ""
        if name == "f9a":
            sp, al, g = f(x.L1), f(x.L2), f(x.R1); veh = "stage1"
        elif name == "f9b":
            if pd.isna(x.L2) and pd.notna(x.L1) and pd.notna(x.R1) and not x.R2_present:   # centred "cinema" layout: speed, then altitude
                sp, al = f(x.L1), f(x.R1); veh = "stage2"
            elif isint(x.R1) and pd.notna(x.R2):      # stage 2 pair visible
                sp, al = f(x.R1), f(x.R2); veh = "stage2"
            else:
                sp, al, g = f(x.L1), f(x.L2), f(x.R1); veh = "stage1"
        elif name == "ss15":
            if x.R1_present:
                sp = f(x.R1); al = f(x.R2) if x.R2_present else np.nan; veh = "stack/ship"
            else:
                sp, al = f(x.L1), f(x.L2); veh = "ship"
        rows.append(dict(t=x.t, clock=x.clock_abs, speed_kmh=sp, alt_km=al, g_overlay=g, vehicle=veh))
    out = pd.DataFrame(rows); out.to_csv(f"out/{name}_tracks_raw.csv", index=False); return out
if __name__ == "__main__":
    for n in ["f9a", "f9b", "ss15"]:
        d = build(n); print(n, len(d), d.speed_kmh.notna().mean().round(3), d.alt_km.notna().mean().round(3))
