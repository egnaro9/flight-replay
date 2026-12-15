"""Pin every outside reference file and every input of the pipeline by sha256.

Round 20 (R19-4): the anomaly thresholds and the frozen cleaning were pinned, but the reference data
the results rest on was not, so an edited GCAT row with regenerated outputs passed `verify_all.py
--check`. data/INPUTS.sha256 lists the sha256 of every file under the globs below. verify_all.py
and tests/test_r20_inputs_manifest.py fail when a listed file is changed, removed or added.
A deliberate change of an input is a manifest update (`python scripts/inputs_manifest.py --write`)
that is committed together with the data and recorded in BUILD_LOG.md.

    python scripts/inputs_manifest.py           # check, exit 1 on any difference
    python scripts/inputs_manifest.py --write   # rewrite data/INPUTS.sha256
"""
import glob
import hashlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = "data/INPUTS.sha256"
GLOBS = (
    "data/glyphs/*",               # the glyph readings of each webcast (pipeline input)
    "data/launches.json",          # titles, sites and azimuths of the launches
    "data/truth/*",                # truth transcriptions (accuracy and holdout)
    "data/orbit/*",                # GCAT rows and their notice (orbit check, orbit_truth)
    "data/soundings/*",            # radiosonde soundings (density)
    "crosscheck/spacex/*.json",    # archived SpaceX timelines
    "crosscheck/callouts.json",    # frozen caption callout snapshot
    "data/anomaly_thresholds.json",  # also pinned by its own hash in flightreplay/anomaly.py
)


def files():
    out = set()
    for g in GLOBS:
        out.update(p for p in glob.glob(os.path.join(ROOT, g)) if os.path.isfile(p))
    return sorted(os.path.relpath(p, ROOT).replace(os.sep, "/") for p in out)


def current():
    return {rel: hashlib.sha256(open(os.path.join(ROOT, rel), "rb").read()).hexdigest() for rel in files()}


def committed():
    out = {}
    with open(os.path.join(ROOT, MANIFEST), encoding="ascii") as f:
        for line in f:
            if line.strip() and not line.startswith("#"):
                h, rel = line.rstrip("\n").split("  ", 1)
                out[rel] = h
    return out


def diff():
    """List of (path, problem) between the tree and the manifest."""
    try:
        want = committed()
    except (OSError, ValueError) as exc:
        return [(MANIFEST, "unreadable: " + type(exc).__name__)]
    have = current()
    out = []
    for rel in sorted(set(want) | set(have)):
        if rel not in have:
            out.append((rel, "listed but missing"))
        elif rel not in want:
            out.append((rel, "not listed"))
        elif want[rel] != have[rel]:
            out.append((rel, "sha256 differs"))
    return out


def write():
    lines = ["# sha256 of every pipeline input and outside reference file (scripts/inputs_manifest.py)\n"]
    lines += [f"{h}  {rel}\n" for rel, h in current().items()]
    open(os.path.join(ROOT, MANIFEST), "w", encoding="ascii", newline="\n").write("".join(lines))


def main(argv):
    if "--write" in argv:
        write()
        print(f"wrote {MANIFEST}: {len(current())} files")
        return 0
    d = diff()
    for rel, why in d:
        print(f"{rel}: {why}")
    print(f"{len(current())} input files, {len(d)} difference(s) from {MANIFEST}")
    return 1 if d else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
