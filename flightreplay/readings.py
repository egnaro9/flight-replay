"""Assemble per-strip gauge readings from glyph groups (director glue code, Grok Bot).

Slots: L1, L2 (left gauge pair), R1, R2 (right gauge pair), by position as a fraction of strip width.
'cinema' is True for the centred end-of-webcast layout (one number left of centre, one right)."""
import re
import numpy as np
import pandas as pd

BINS = {"L1": (0.04, 0.115), "L2": (0.12, 0.205), "R1": (0.78, 0.875), "R2": (0.88, 0.96)}


def _clock_abs(x):
    if not isinstance(x, str) or not re.fullmatch(r"\d{6}", x):
        return np.nan
    return int(x[:2]) * 3600 + int(x[2:4]) * 60 + int(x[4:])


def assemble(groups):
    """groups: DataFrame (or CSV path) from glyphs.read_strips. One row per strip time t."""
    d = pd.read_csv(groups, dtype={"text": str}) if isinstance(groups, str) else groups.copy()
    d["text"] = d["text"].map(lambda s: s if isinstance(s, str) and s != "None" else None)
    d["value"] = pd.to_numeric(d["value"], errors="coerce")
    rows = []
    for t, g in d.groupby("t"):
        r = {"t": int(t), "clock_txt": None, "clock_signed": np.nan, "cinema": False}
        c = g[g.kind == "clock"]
        if len(c):
            r["clock_txt"] = c.iloc[0].text
            r["clock_signed"] = c.iloc[0].value
        gg = g[(g.kind == "gauge") & (g.cy > 0.5) & (g.cy < 0.75)].sort_values("cx")
        for f in BINS:
            r[f] = None; r[f + "_present"] = False; r[f + "_score"] = np.nan
        used = set()
        for f, (lo, hi) in BINS.items():
            sel = gg[(gg.cx >= lo) & (gg.cx < hi)]
            if len(sel):
                sel = sel.assign(_ok=sel.text.notna().astype(int)).sort_values(["_ok", "n_glyphs"], ascending=False)
                row = sel.iloc[0]; used.add(sel.index[0])
                r[f] = row.text
                r[f + "_present"] = True; r[f + "_score"] = row.min_score
        left_over = gg[~gg.index.isin(used) & gg.text.notna()]
        if not any(r[f + "_present"] for f in BINS) and len(left_over):
            lo_ = left_over[left_over.cx < 0.5]; ro_ = left_over[left_over.cx >= 0.5]
            if len(lo_) and len(ro_):
                r["cinema"] = True
            if len(lo_): r["L1"] = lo_.iloc[0].text; r["L1_present"] = True; r["L1_score"] = lo_.iloc[0].min_score
            if len(ro_): r["R1"] = ro_.iloc[0].text; r["R1_present"] = True; r["R1_score"] = ro_.iloc[0].min_score
        rows.append(r)
    r = pd.DataFrame(rows).sort_values("t").reset_index(drop=True)
    r["clock_abs"] = r.clock_txt.map(_clock_abs)
    return r
