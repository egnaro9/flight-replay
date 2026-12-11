"""Round 14: build tests/fixtures/rt14_repros/*.json (ops-diff fixtures, rebuilt by
validation/repro7.py --set rt14). Sources: the three repros the red team handed over with
the round 14 report (their in.csv given with --given DIR). No other cases are copied; the
synthetic cases of round 14 are unit tests written from the report text (tests/test_round14.py).

    python validation/build_rt13.py --given DIR
"""
import argparse, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_rt9 as B  # noqa: E402

B.OUT = os.path.join(B.ROOT, "tests", "fixtures", "rt14_repros")
GIVEN = {"ss13__seco_ship__longramp_m22_k8_a-6": "R14-4", "u432__meco_stage1__delay4_long_a-40": "R14-1",
         "f9a__peak_speed_stage1__xtrV_m10_k6_amp8_a-2": "R14-2"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--given", required=True)
    a = ap.parse_args(argv)
    os.makedirs(B.OUT, exist_ok=True)
    for fid, cls in GIVEN.items():
        launch = fid.split("__")[0]
        lbase = open(os.path.join(B.ROOT, "data", "glyphs", f"{launch}.glyphs.csv")).read()
        new = open(os.path.join(a.given, fid, "in.csv")).read()
        B.write(fid, launch, cls, "red team round 14, given repro", lbase, new)


if __name__ == "__main__":
    main()
