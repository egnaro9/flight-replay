"""Fit anomaly thresholds from the declared normal flights only.

Held-out launches (ss14) are refused. Run this, commit the output file, and
record its sha256 before assessing any held-out flight.
"""
import argparse, sys
from pathlib import Path

from flightreplay import anomaly

NORMALS = ("f9a", "f9b", "nrol", "old23", "ng25", "u432", "ss13", "ss15")
HOLDOUT = ("ss14",)
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "data" / "anomaly_thresholds.json"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=Path, default=Path("runs"))
    ap.add_argument("-o", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--overwrite-frozen", action="store_true",
                    help="replace the frozen data/anomaly_thresholds.json (breaks its published sha256)")
    args = ap.parse_args(argv)
    if args.o.resolve() == DEFAULT_OUT.resolve() and DEFAULT_OUT.exists() and not args.overwrite_frozen:
        sys.exit("refusing to overwrite the frozen %s; write elsewhere with -o" % DEFAULT_OUT.name)
    missing = [n for n in NORMALS if not (args.runs / n / "telemetry.json").is_file()]
    if missing:
        sys.exit("missing run(s): %s" % ", ".join(missing))
    docs = {n: anomaly.load_doc(args.runs / n) for n in NORMALS}
    thresholds = anomaly.fit_thresholds(docs, holdout=HOLDOUT)
    args.o.parent.mkdir(parents=True, exist_ok=True)
    anomaly.save_thresholds(args.o, thresholds)
    digest = anomaly.sha256_file(args.o)
    print("wrote %s" % args.o)
    print("sha256 %s" % digest)
    print("baselines %s" % ", ".join(thresholds["baseline_names"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
