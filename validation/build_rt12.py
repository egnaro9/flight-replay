"""Round 12: build tests/fixtures/rt12_repros/*.json (ops-diff fixtures, rebuilt by
validation/repro7.py --set rt12). Sources: the three repros the red team handed over with
REPORT_round12.md (their in.csv given with --given DIR). No other cases are copied; the
synthetic cases of round 12 are unit tests written from the report text (tests/test_round12.py).

    python validation/build_rt12.py --given DIR
"""
import argparse, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_rt9 as B  # noqa: E402

B.OUT = os.path.join(B.ROOT, "tests", "fixtures", "rt12_repros")
GIVEN = {"f9a__peak_speed_stage1__flat60_two_k14_gap3_a-10": "R12-1", "ss14__stage_sep_ship__flat3_rnd_k14_smooth3_a-5": "R12-4",
         "ss15__peak_ship__rival1.005_L1": "R12-2"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--given", required=True)
    a = ap.parse_args(argv)
    os.makedirs(B.OUT, exist_ok=True)
    for fid, cls in GIVEN.items():
        launch = fid.split("__")[0]
        lbase = open(os.path.join(B.ROOT, "data", "glyphs", f"{launch}.glyphs.csv")).read()
        new = open(os.path.join(a.given, fid, "in.csv")).read()
        B.write(fid, launch, cls, "red team round 12 (REPORT_round12.md), given repro", lbase, new)


if __name__ == "__main__":
    main()
