"""Round 13: build tests/fixtures/rt13_repros/*.json (ops-diff fixtures, rebuilt by
validation/repro7.py --set rt13). Sources: the four repros the red team handed over with
the round 13 report (their in.csv given with --given DIR). No other cases are copied; the
synthetic cases of round 13 are unit tests written from the report text (tests/test_round13.py).

    python validation/build_rt13.py --given DIR
"""
import argparse, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_rt9 as B  # noqa: E402

B.OUT = os.path.join(B.ROOT, "tests", "fixtures", "rt13_repros")
GIVEN = {"f9a__meco_stage1__xtrV_m10_k12_amp30_a-6": "R13-2", "ss13__seco_ship__xtrfull_m6_k10_amp30_a-6": "R13-2",
         "f9a__peak_speed_stage1__step250_w1_pre_p_a-15": "R13-3", "ss14__peak_speed_booster__flat3_two_k8_jump-_a-4": "R13-4"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--given", required=True)
    a = ap.parse_args(argv)
    os.makedirs(B.OUT, exist_ok=True)
    for fid, cls in GIVEN.items():
        launch = fid.split("__")[0]
        lbase = open(os.path.join(B.ROOT, "data", "glyphs", f"{launch}.glyphs.csv")).read()
        new = open(os.path.join(a.given, fid, "in.csv")).read()
        B.write(fid, launch, cls, "red team round 13, given repro", lbase, new)


if __name__ == "__main__":
    main()
