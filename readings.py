"""Assemble per-strip field readings from glyphex group CSVs (director glue code)."""
import pandas as pd, numpy as np, re
BINS = {"L1": (0.04, 0.115), "L2": (0.12, 0.205), "R1": (0.78, 0.875), "R2": (0.88, 0.96)}
def assemble(csv):
    d = pd.read_csv(csv, dtype={"text": str})
    rows = []
    for t, g in d.groupby("t"):
        r = {"t": t, "clock_txt": None}
        c = g[g.kind == "clock"]
        if len(c):
            r["clock_txt"] = c.iloc[0].text
        gg = g[(g.kind == "gauge")]
        gg = gg[(gg.cy > 0.5) & (gg.cy < 0.75)].sort_values("cx")
        for f in BINS: r[f] = None; r[f + "_present"] = False; r[f + "_score"] = np.nan
        used = set()
        for f, (lo, hi) in BINS.items():
            sel = gg[(gg.cx >= lo) & (gg.cx < hi)]
            if len(sel):
                # prefer a readable group, then the one with most glyphs (junk fragments sit in the same bin)
                sel = sel.assign(_ok=sel.text.notna().astype(int)).sort_values(["_ok", "n_glyphs"], ascending=False)
                row = sel.iloc[0]; used.add(sel.index[0])
                r[f] = row.text if isinstance(row.text, str) else None
                r[f + "_present"] = True; r[f + "_score"] = row.min_score
        # centred "cinema" layout fallback: unmatched readable numbers away from the standard bins
        left_over = gg[~gg.index.isin(used) & gg.text.notna() & (gg.n_glyphs >= 3 if False else True)]
        if not any(r[f + "_present"] for f in BINS) and len(left_over):
            lo_ = left_over[left_over.cx < 0.5]; ro_ = left_over[left_over.cx >= 0.5]
            if len(lo_): r["L1"] = lo_.iloc[0].text; r["L1_present"] = True; r["L1_score"] = lo_.iloc[0].min_score
            if len(ro_): r["R1"] = ro_.iloc[0].text; r["R1_present"] = True; r["R1_score"] = ro_.iloc[0].min_score
        rows.append(r)
    r = pd.DataFrame(rows).sort_values("t").reset_index(drop=True)
    def cs(x):
        if not isinstance(x, str) or not re.fullmatch(r"\d{6}", x): return np.nan
        return int(x[:2]) * 3600 + int(x[2:4]) * 60 + int(x[4:])
    r["clock_abs"] = r.clock_txt.map(cs)
    return r
