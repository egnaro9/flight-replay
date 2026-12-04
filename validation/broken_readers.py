"""Reference-fleet style check of the accuracy harness (method of github.com/egnaro9/reference-fleet).

Each member below is the real glyph reader broken in exactly one documented way at a stated,
seeded rate. The defect is injected into the reader's output (the per-strip glyph readings in
data/glyphs/<launch>.glyphs.csv) with a sha256 PRF over (member, seed, launch, strip time, group),
so the same seed always breaks the same readings and the fired count is a constant, not a sample.
The pipeline is then re-run on the broken readings and scored by validation/accuracy.py against
the independent truth. The harness DETECTS a member if the raw accuracy on the truth sample
falls below 100 percent (or the clock offset changes). We also report whether the cleaning
layer still ends with zero wrong values (cleaned_wrong), which is the stronger property.
A member must be tellable: every injected change differs from the clean reading.
Usage: python validation/broken_readers.py -> validation/results/broken_readers.json
"""
import hashlib, json, os, sys, tempfile, warnings
import numpy as np, pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "validation"))
import accuracy  # noqa: E402
from flightreplay.pipeline import read_glyphs_csv, run  # noqa: E402

SEED = 20261204
LAUNCHES = ["f9b", "ss15", "nrol"]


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
}


def corrupt(groups, member, launch):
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
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "g.csv")
        glyph_df.to_csv(p, index=False)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import contextlib, io
            with contextlib.redirect_stdout(io.StringIO()):
                doc = run(glyphs_csv=p, out_dir=os.path.join(td, "o"), name=launch, title=cfg["title"],
                          site=cfg["site"], azimuth=cfg["azimuth"])
        rows = pd.DataFrame(accuracy.evaluate(launch, os.path.join(td, "o")))
    return doc["meta"]["clock_offset_s"], rows


def main():
    cfgs = json.load(open(os.path.join(ROOT, "data", "launches.json")))
    base = {}
    for n in LAUNCHES:
        g = read_glyphs_csv(os.path.join(ROOT, "data", "glyphs", f"{n}.glyphs.csv"))
        off, rows = score(n, g, cfgs[n])
        base[n] = (g, off, rows)
    out = {"seed": SEED, "launches": LAUNCHES, "clean_reader": {}, "members": {}}
    for n, (_, off, rows) in base.items():
        out["clean_reader"][n] = {"raw_wrong": int((rows.raw.notna() & ~rows.raw_ok).sum()),
                                  "cleaned_wrong": int((rows.result == "wrong").sum()), "clock_offset_s": off}
    for m, (_, rate, scope, origin) in MEMBERS.items():
        res = {"rate": rate, "scope": scope, "real_origin": origin, "per_launch": {}}
        det_all = True
        for n, (g0, off0, _) in base.items():
            g, fired = corrupt(g0, m, n)
            off, rows = score(n, g, cfgs[n])
            raw_wrong = int((rows.raw.notna() & ~rows.raw_ok).sum())
            detected = raw_wrong > 0 or off != off0
            det_all &= detected
            res["per_launch"][n] = {"fired": fired, "truth_values": int(len(rows)), "raw_wrong_on_truth": raw_wrong,
                                    "cleaned_wrong_on_truth": int((rows.result == "wrong").sum()),
                                    "removed_on_truth": int((rows.result == "removed").sum()),
                                    "cleaned_wrong_material": int(sum(1 for _, r in rows[rows.result == "wrong"].iterrows()
                                                                      if abs(r.final - r.truth) >= (max(50.0, 0.01 * abs(r.truth)) if r.field == "speed" else max(0.5, 0.01 * abs(r.truth))))),
                                    "cleaned_wrong_max_rel_err": round(float(((rows[rows.result == "wrong"].final - rows[rows.result == "wrong"].truth).abs()
                                                                              / rows[rows.result == "wrong"].truth.abs().clip(lower=1)).max()), 4) if (rows.result == "wrong").any() else 0.0,
                                    "clock_offset_s": off, "detected": bool(detected)}
        res["detected_on_all"] = bool(det_all)
        out["members"][m] = res
    os.makedirs(os.path.join(ROOT, "validation", "results"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "validation", "results", "broken_readers.json"), "w"), indent=1)
    print("clean reader:", out["clean_reader"])
    for m, r in out["members"].items():
        cells = "  ".join(f"{n}: fired {v['fired']:3d} raw-wrong {v['raw_wrong_on_truth']:3d} clean-wrong {v['cleaned_wrong_on_truth']:2d} (material {v['cleaned_wrong_material']}) removed {v['removed_on_truth']:2d}"
                          for n, v in r["per_launch"].items())
        print(f"{m:20s} rate {r['rate']:.2f} detected_all={r['detected_on_all']}  {cells}")
    return out


if __name__ == "__main__":
    main()
