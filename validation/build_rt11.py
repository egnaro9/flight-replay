"""Round 11: build tests/fixtures/rt11_repros/*.json (ops-diff fixtures, rebuilt by
validation/repro7.py --set rt11). Sources: the four repros the red team handed over with
REPORT_round11.md (their in.csv given with --given DIR). No other cases are copied; the
synthetic cases of round 11 are unit tests written from the report text (tests/test_round11.py).

    python validation/build_rt11.py --given DIR
"""
import argparse, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_rt9 as B  # noqa: E402

B.OUT = os.path.join(B.ROOT, "tests", "fixtures", "rt11_repros")
GIVEN = {"f9b__meco_stage1__jit_alt3_k12_a-6": "R11-1", "f9b__peak_speed_stage1__flick7_k12_a-8": "R11-1",
         "old23__peak_speed_stage2__flick15_k12_a-8": "R11-1b", "ss15__peak_speed_ship__creepB7_k12_a-6": "R11-5"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--given", required=True)
    a = ap.parse_args(argv)
    os.makedirs(B.OUT, exist_ok=True)
    for fid, cls in GIVEN.items():
        launch = fid.split("__")[0]
        lbase = open(os.path.join(B.ROOT, "data", "glyphs", f"{launch}.glyphs.csv")).read()
        new = open(os.path.join(a.given, fid, "in.csv")).read()
        B.write(fid, launch, cls, "red team round 11 (REPORT_round11.md), given repro", lbase, new)


if __name__ == "__main__":
    main()
