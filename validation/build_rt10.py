"""Round 10: build tests/fixtures/rt10_repros/*.json (ops-diff fixtures, rebuilt by
validation/repro7.py --set rt10). Sources: the three repros the red team handed over
(old23__tailfreeze_k2/k3/k4, their in.csv given with --given DIR) and one synthetic case written
from the round 10 report text (O4: old23 data cut at mission T+266).

    python validation/build_rt10.py --given DIR
"""
import argparse, io, os, sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_rt9 as B  # noqa: E402

B.OUT = os.path.join(B.ROOT, "tests", "fixtures", "rt10_repros")
GIVEN = {"old23__tailfreeze_k2": "N1", "old23__tailfreeze_k3": "N1", "old23__tailfreeze_k4": "N1"}


def cut(base, mission_end):
    g = pd.read_csv(io.StringIO(base), dtype=str, keep_default_na=False)
    vt = B._mission_t(g)
    keep = g[g.t.astype(int) <= vt(mission_end)]
    out = io.StringIO()
    keep.to_csv(out, index=False)
    return out.getvalue()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--given", default="")
    a = ap.parse_args(argv)
    os.makedirs(B.OUT, exist_ok=True)
    base = open(os.path.join(B.ROOT, "data", "glyphs", "old23.glyphs.csv")).read()
    if a.given:
        for fid, cls in GIVEN.items():
            new = open(os.path.join(a.given, fid, "in.csv")).read()
            B.write(fid, "old23", cls, "red team round 10 (REPORT_round10.md), given repro", base, new)
    B.write("old23__trunc_t266", "old23", "O4", "synthetic (build_rt10.py: data cut at mission T+266), "
            "written from REPORT_round10.md", base, cut(base, 266))


if __name__ == "__main__":
    main()
