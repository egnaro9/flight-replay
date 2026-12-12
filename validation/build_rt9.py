"""Round 9: build tests/fixtures/rt9_repros/*.json (ops-diff fixtures against data/glyphs, the
format of rt7/rt8; rebuilt by validation/repro7.py --set rt9).

Two sources:
- the red team's six representative repros (their in.csv files, given by path with --given DIR;
  the sweep itself stays held out);
- synthetic cases written from the round 9 report text, where no repro was handed over:
  flicker (gauges frozen at the first strip, speeds alternating +1/-1 km/h, clock running),
  freezeV (speed only frozen), freezeH (altitude only frozen) and the dual-window pair swap
  (left and right gauge pairs exchanged for k strips from mission time s).

    python validation/build_rt9.py [--given DIR]
"""
import argparse, difflib, hashlib, io, json, os

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "tests", "fixtures", "rt9_repros")
GIVEN = {  # id -> class (finding)
    "f9a__meco_stage1__freezeV_k15_a0": "F2",
    "old23__peak_speed_stage2__freeze_k25_a-8": "F1",
    "ng25__boostback_end_stage1__freeze_k9_a-7": "F2",
    "ss13__seco_ship__freeze_k9_a2": "F2",
    "ss14__seco_ship__freeze_k9_a-2": "F2",
    "ss15__peak_speed_booster__drift_R1": "F3",
}
# id: (launch, kind, mission start s, strips k, class)
SYNTH = {
    "f9a__meco_stage1__flicker_k20_a-7": ("f9a", "flicker", 143, 20, "F2"),
    "ss15__meco_booster__flicker_k20_a-5": ("ss15", "flicker", 134, 20, "F2"),
    "ss14__seco_ship__freezeV_k15_a-6": ("ss14", "freezeV", 500, 15, "F2"),
    "ng25__boostback_end_stage1__freezeH_k15_a-8": ("ng25", "freezeH", 195, 15, "F2"),
    "f9b__dual__pairswap_k3_s154": ("f9b", "pairswap", 154, 3, "F4"),
    "f9b__dual__pairswap_k6_s154": ("f9b", "pairswap", 154, 6, "F4"),
    "ng25__dual__pairswap_k3_s141": ("ng25", "pairswap", 141, 3, "F4"),
    "ng25__dual__pairswap_k6_s141": ("ng25", "pairswap", 141, 6, "F4"),
}
SPEED_BINS = ((0.04, 0.115), (0.78, 0.875))      # L1, R1 centre-x
ALT_BINS = ((0.12, 0.205), (0.88, 0.96))         # L2, R2
SHIFT = 0.7604                                   # L -> R centre-x offset
W_PX = 1920


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _in(cx, bins):
    return any(a <= cx <= b for a, b in bins)


def _mission_t(g):
    """Video second -> mission second from the clock strips (HHMMSS), constant offset."""
    c = g[g.kind == "clock"]
    off = {}
    for t, s in zip(c.t.astype(int), c.text.astype(str)):
        if len(s) == 6 and s.isdigit():
            off[t] = t - (int(s[:2]) * 3600 + int(s[2:4]) * 60 + int(s[4:]))
    o = pd.Series(list(off.values())).mode().iloc[0]
    return lambda mt: int(mt + o)


def synth(base, kind, s, k):
    g = pd.read_csv(io.StringIO(base), dtype=str, keep_default_na=False)
    vt = _mission_t(g)
    t0 = vt(s)
    gt = g.t.astype(int)
    gauge = g.kind == "gauge"
    cx = g.cx.astype(float)
    src = g[gauge & (gt == t0)]
    out = []
    for t, grp in g.groupby(gt, sort=True):
        if not (t0 <= t < t0 + k):
            out.append(grp)
            continue
        i = t - t0
        clocks = grp[grp.kind != "gauge"]
        live = grp[grp.kind == "gauge"]
        if kind == "pairswap":
            sw = live.copy()
            c = sw.cx.astype(float)
            left = c < 0.5
            sw["cx"] = ["%.4f" % (v + SHIFT if l else v - SHIFT) for v, l in zip(c, left)]
            px = sw.x.astype(int)
            sw["x"] = [str(int(v + round(SHIFT * W_PX)) if l else int(v - round(SHIFT * W_PX)))
                       for v, l in zip(px, left)]
            out.append(pd.concat([sw, clocks]))
            continue
        fz = src.copy()
        fz["t"] = str(t)
        fcx = fz.cx.astype(float)
        if kind == "flicker":
            d = 1 if i % 2 else -1 if i else 0
            for j in fz.index:
                txt = fz.at[j, "text"]
                if _in(fcx[j], SPEED_BINS) and txt.isdigit():
                    fz.at[j, "text"] = str(int(txt) + d)
                    fz.at[j, "value"] = "%.1f" % (int(txt) + d)
            out.append(pd.concat([fz, clocks]))
        elif kind == "freezeV":   # speed frozen, everything else live
            lcx = live.cx.astype(float)
            keep = live[[not _in(v, SPEED_BINS) for v in lcx]]
            out.append(pd.concat([fz[[_in(v, SPEED_BINS) for v in fcx]], keep, clocks]))
        elif kind == "freezeH":   # altitude frozen
            lcx = live.cx.astype(float)
            keep = live[[not _in(v, ALT_BINS) for v in lcx]]
            out.append(pd.concat([fz[[_in(v, ALT_BINS) for v in fcx]], keep, clocks]))
        else:
            raise ValueError(kind)
    res = io.StringIO()
    pd.concat(out).to_csv(res, index=False)
    return res.getvalue()


def ops(base, new):
    a, b = base.splitlines(True), new.splitlines(True)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return [[tag, i1, i2, b[j1:j2]] for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal"]


def write(fid, launch, cls, source, base, new, extra=None):
    fx = {"id": fid, "class": cls, "launch": launch, "source": source,
          "base_sha256": _sha(base), "in_sha256": _sha(new), "ops": ops(base, new)}
    fx.update(extra or {})
    import sys
    sys.path.insert(0, os.path.join(ROOT, "validation"))
    import repro7
    assert _sha(repro7.rebuild(fx)) == fx["in_sha256"], fid
    json.dump(fx, open(os.path.join(OUT, fid + ".json"), "w"), indent=0)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--given", default="")
    a = ap.parse_args(argv)
    os.makedirs(OUT, exist_ok=True)
    if a.given:
        for fid, cls in GIVEN.items():
            launch = fid.split("__")[0]
            base = open(os.path.join(ROOT, "data", "glyphs", launch + ".glyphs.csv")).read()
            new = open(os.path.join(a.given, fid, "in.csv")).read()
            write(fid, launch, cls, "red team round 9 (REPORT_round9.md), representative repro", base, new)
    for fid, (launch, kind, s, k, cls) in SYNTH.items():
        base = open(os.path.join(ROOT, "data", "glyphs", launch + ".glyphs.csv")).read()
        write(fid, launch, cls, "synthetic (build_rt9.py %s from mission T+%d for %d strips), "
              "written from REPORT_round9.md" % (kind, s, k), base, synth(base, kind, s, k))


if __name__ == "__main__":
    main()
