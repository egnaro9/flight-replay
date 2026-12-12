"""Reference-fleet style check of the cleaning layer (method of github.com/egnaro9/reference-fleet).

Each member is the real glyph reader broken in one documented way at a stated, seeded rate. The
defect is injected into the reader output (data/glyphs/<launch>.glyphs.csv) with a sha256 PRF over
(member, seed, launch, strip time, group), so the same seed always breaks the same readings. The
pipeline is re-run on the broken readings and scored by validation/accuracy.py.

Rule: a "material fault" is a truth value whose raw value in the broken run differs from the raw
value in the clean run by a material amount (speed: at least max(50 km/h, 1 percent of truth);
altitude: at least max(0.5 km, 1 percent of truth); both raw values must exist). It is "caught"
if the broken run's final value for it is correct or removed (not a wrong read or filled value).
caught_rate = caught / material faults. A launch is "detected" if caught_rate >= 0.90, "not
detected" below that, and "insufficient" with fewer than 5 material faults. A member is "not
detected" if any launch is, "detected" if at least one launch is and none is not detected.
The rule can fail: the CONTROL member altitude-bias-2pct (every altitude times 1.02 from T+120 s,
a smooth error the cleaning cannot see) must come out "not detected".
Usage: python validation/broken_readers.py -> validation/results/broken_readers.json
"""
import contextlib, hashlib, io, json, os, sys, tempfile, warnings
import numpy as np, pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "validation"))
# round 10 (V1): import the flightreplay of THIS checkout, not whatever copy is installed in the
# environment (an editable install of another checkout gave different results under --check)
sys.path.insert(0, ROOT)
import accuracy  # noqa: E402
from flightreplay.pipeline import read_glyphs_csv, run  # noqa: E402

SEED = 20261204
LAUNCHES = ["f9b", "ss15", "nrol"]
CONTROL = "altitude-bias-2pct"
MIN_FAULTS, MIN_RATE = 5, 0.90
KEY = ["set", "video_t", "vehicle", "field"]


def prf(*parts):
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(h[:8], "big") / 2 ** 64


def _num(text):
    try:
        return float(text)
    except ValueError:
        return np.nan


def m_eight_six(g, rate, key):
    t = g["text"]
    return t.replace("8", "6", 1) if "8" in t else None


def m_drop_last(g, rate, key):
    t = g["text"]
    return t[:-1] if len(t.replace(".", "")) >= 3 and not t.endswith(".") and not t[:-1].endswith(".") else None


def m_drop_decimal(g, rate, key):
    t = g["text"]
    return t.replace(".", "") if "." in t else None


def m_extra_digit(g, rate, key):
    t = g["text"]
    return t[0] + t


MEMBERS = {
    "glyph-8-as-6": (m_eight_six, 0.15, "gauge", "Starship Flight 15 holdout: altitude 78.0 read as 76.0 (gate evaluation)"),
    "last-digit-dropper": (m_drop_last, 0.10, "gauge", "gate development run: 3082 read as 308, 26517 as 2651"),
    "decimal-dropper": (m_drop_decimal, 0.15, "gauge", "the 4 px decimal dot can be lost by the area filter"),
    "digit-doubler": (m_extra_digit, 0.05, "gauge", "a glyph split in two by thresholding"),
    "stale-frame": (None, 0.08, "strip", "Starlink 6-13 (2023) restream: repeated frames shift readings by 1 s"),
    "slot-swapper": (None, 0.05, "strip", "end-of-webcast centred layout put altitude into the speed slot (fixed at the gate)"),
    CONTROL: (None, 1.0, "control", "CONTROL, not a real defect: a smooth 2 percent altitude bias from T+120 s that no "
                                    "plausibility check can see; it must come out not detected"),
}


def corrupt(groups, member, launch, ctx=None):
    fn, rate, scope, _ = MEMBERS[member]
    g = groups.copy()
    fired = 0
    if scope == "gauge":
        for i in np.flatnonzero((g["kind"] == "gauge").to_numpy() & g["text"].notna().to_numpy()):
            if prf(member, SEED, launch, int(g.at[i, "t"]), i) >= rate:
                continue
            new = fn({"text": str(g.at[i, "text"])}, rate, (launch, i))
            if new is None or new == g.at[i, "text"] or not np.isfinite(_num(new)):
                continue
            g.at[i, "text"] = new
            g.at[i, "value"] = _num(new)
            fired += 1
        return g, fired
    ts = sorted(g["t"].unique())
    if scope == "control":
        # altitude groups are found through the clean run's slot strings and accuracy.assign()
        meta, readings = ctx
        fam = accuracy.LAUNCHES[launch]
        for t in ts:
            r = readings.get(int(t))
            if r is None or accuracy.mission_t(meta, int(t)) < 120:
                continue
            items = accuracy.assign(fam, {k: (r.get(k) if accuracy._flag(r.get(k + "_present", "True")) else None)
                                          for k in accuracy.SLOTS})
            targets = {v for _, f, v in items if f == "alt"} - {v for _, f, v in items if f == "speed"}
            for i in g.index[(g["t"] == t) & (g["kind"] == "gauge") & g["text"].notna()]:
                txt = str(g.at[i, "text"])
                v = _num(txt)
                if v not in targets:
                    continue
                new = f"{v * 1.02:.{len(txt.split('.')[1]) if '.' in txt else 0}f}"
                if new != txt:
                    g.at[i, "text"] = new
                    g.at[i, "value"] = _num(new)
                    fired += 1
        return g, fired
    if member == "stale-frame":
        parts, prev = [], None
        for t in ts:
            cur = g[g["t"] == t]
            if prev is not None and prf(member, SEED, launch, t) < rate:
                rep = prev.copy()
                rep["t"] = t
                if sorted(rep["text"].fillna("").tolist()) != sorted(cur["text"].fillna("").tolist()):
                    fired += 1
                parts.append(rep)
            else:
                parts.append(cur)
            prev = cur
        return pd.concat(parts, ignore_index=True), fired
    if member == "slot-swapper":
        for t in ts:
            if prf(member, SEED, launch, t) >= rate:
                continue
            idx = g.index[(g["t"] == t) & (g["kind"] == "gauge")]
            left = [i for i in idx if g.at[i, "cx"] < 0.5 and pd.notna(g.at[i, "text"])]
            if len(left) == 2 and g.at[left[0], "text"] != g.at[left[1], "text"]:
                a, b = left
                for col in ("text", "value"):
                    g.at[a, col], g.at[b, col] = g.at[b, col], g.at[a, col]
                fired += 1
        return g, fired
    raise ValueError(member)


def score(launch, glyph_df, cfg):
    """Run the pipeline on glyph_df; returns (meta, accuracy rows, readings by video t)."""
    with tempfile.TemporaryDirectory() as td:
        p, od = os.path.join(td, "g.csv"), os.path.join(td, "o")
        glyph_df.to_csv(p, index=False)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with contextlib.redirect_stdout(io.StringIO()):
                doc = run(glyphs_csv=p, out_dir=od, name=launch, title=cfg["title"], site=cfg["site"], azimuth=cfg["azimuth"])
        rows = pd.DataFrame(accuracy.evaluate(launch, od), columns=accuracy.CCOLS)
        readings = accuracy._readings(od)
    return doc["meta"], rows, readings


def _thr(d):
    rel = 0.01 * d.truth.abs().astype(float)
    return np.where(d.field == "speed", np.maximum(50.0, rel), np.maximum(0.5, rel))


def compare(base_rows, rows):
    """Material faults of a broken run against the clean run, and how many the cleaning caught."""
    m = rows.merge(base_rows[KEY + ["raw"]], on=KEY, suffixes=("", "_clean"))
    fault = ((m.raw.astype(float) - m.raw_clean.astype(float)).abs() >= _thr(m)).to_numpy()   # NaN on either side: no fault
    n = int(fault.sum())
    caught = int((fault & m.result.isin(["correct", "removed"]).to_numpy()).sum())
    rate = round(caught / n, 4) if n else None
    wrong = rows[rows.result == "wrong"]
    # status can be "not detected": it is whenever fewer than 90 percent of the material faults are caught (see the control)
    status = "insufficient" if n < MIN_FAULTS else ("detected" if rate >= MIN_RATE else "not detected")
    return {"truth_values": int(len(rows)), "material_faults": n, "caught": caught, "caught_rate": rate,
            "cleaned_wrong_on_truth": int(len(wrong)),
            "cleaned_wrong_material": int(((wrong.final.astype(float) - wrong.truth.astype(float)).abs() >= _thr(wrong)).sum()),
            "removed_on_truth": int((rows.result == "removed").sum()), "status": status}


def main():
    cfgs = json.load(open(os.path.join(ROOT, "data", "launches.json")))
    base = {}
    for n in LAUNCHES:
        g = read_glyphs_csv(os.path.join(ROOT, "data", "glyphs", f"{n}.glyphs.csv"))
        meta, rows, rd = score(n, g, cfgs[n])
        if rd is None:
            raise FileNotFoundError(f"the pipeline wrote no readings.csv for {n}; the control member needs it")
        base[n] = (g, meta, rows, rd)
    out = {"seed": SEED, "launches": LAUNCHES, "control": CONTROL, "min_material_faults": MIN_FAULTS, "min_caught_rate": MIN_RATE,
           "clean_reader": {}, "members": {}}
    for n, (_, meta, rows, _) in base.items():
        out["clean_reader"][n] = {"raw_wrong": int((rows.raw.notna() & ~rows.raw_ok.astype(bool)).sum()),
                                  "cleaned_wrong": int((rows.result == "wrong").sum()), "clock_offset_s": meta["clock_offset_s"]}
    for m, (_, rate, scope, origin) in MEMBERS.items():
        res = {"rate": rate, "scope": scope, "real_origin": origin, "control": m == CONTROL, "per_launch": {}}
        for n, (g0, meta0, rows0, rd0) in base.items():
            g, fired = corrupt(g0, m, n, (meta0, rd0))
            meta, rows, _ = score(n, g, cfgs[n])
            res["per_launch"][n] = {"fired": fired, **compare(rows0, rows), "clock_offset_s": meta["clock_offset_s"],
                                    "clock_offset_changed": bool(meta["clock_offset_s"] != meta0["clock_offset_s"])}
        st = [v["status"] for v in res["per_launch"].values()]
        res["status"] = "not detected" if "not detected" in st else ("detected" if "detected" in st else "insufficient")
        out["members"][m] = res
    os.makedirs(os.path.join(ROOT, "validation", "results"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "validation", "results", "broken_readers.json"), "w"), indent=1)
    print("clean reader:", out["clean_reader"])
    for m, r in out["members"].items():
        cells = "  ".join(f"{n}: fired {v['fired']:3d} faults {v['material_faults']:3d} caught {v['caught']:3d} "
                          f"wrong-material {v['cleaned_wrong_material']} [{v['status']}]" for n, v in r["per_launch"].items())
        print(f"{m:20s} rate {r['rate']:.2f} {r['status']:13s} {cells}")
    return out


if __name__ == "__main__":
    main()
