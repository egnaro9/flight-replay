"""Lock on the hand-written text of README.md (round 20, R19-1; every paragraph since round 21, R20 F5).

Every number in README.md is one of three kinds:

1. generated: the results block (<!-- verify_all:begin/end -->) and the sentences between
   <!-- gen:NAME --> markers (scripts/readme_fragments.py), rendered from the committed outputs;
2. locked: every other paragraph (history of earlier rounds, constants and design choices, red team
   repro measurements, figures typed in from outside sources, and the wording around them: round 21,
   R20 F5, locks paragraphs without digits too, so a disclosure cannot be dropped unnoticed);
3. inputs: figures read straight from committed input files, pinned by data/INPUTS.sha256.

This script handles kind 2. data/README_NUMBERS.lock lists the sha256 of each locked paragraph
(generated parts replaced by a placeholder, whitespace collapsed) and a hash of the outputs those
paragraphs sit beside. `check` fails when a locked paragraph was edited, added or removed, or when
the outputs changed since the lock was written. Renewing the lock is a deliberate act:

    python scripts/readme_lock.py --write

A locked number is not recomputed. The lock shows that it did not change after the last review,
not that it is right.
"""
import argparse
import glob
import hashlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCK = os.path.join("data", "README_NUMBERS.lock")
BLOCK = re.compile(r"<!-- verify_all:begin -->.*?<!-- verify_all:end -->", re.S)
GEN = re.compile(r"<!-- gen:([a-z0-9_]+) -->(.*?)<!-- /gen:\1 -->", re.S)
# round 30 (critic 7 L3): the per-row csv files too, so a quick check notices an edited mutation row
OUTPUT_GLOBS = ("runs/*/telemetry.json", "runs/*/telemetry.csv", "runs/*/insights.json",
                "crosscheck/*.json", "validation/results/*.json", "validation/results/*.csv")


def paragraphs(text):
    """Locked paragraphs of README text (every non-empty one): (sha256, first 60 characters), in order."""
    text = BLOCK.sub("<results block>", text)
    text = GEN.sub(lambda m: f"<gen:{m.group(1)}>", text)
    out = []
    for para in re.split(r"\n\s*\n", text):
        norm = " ".join(para.split())
        if norm:
            out.append((hashlib.sha256(norm.encode("utf-8")).hexdigest(), norm[:60]))
    return out


def outputs_sha256(root=ROOT):
    h = hashlib.sha256()
    for pat in OUTPUT_GLOBS:
        for p in sorted(glob.glob(os.path.join(root, pat))):
            h.update(os.path.relpath(p, root).replace(os.sep, "/").encode() + b"\0")
            with open(p, "rb") as f:
                h.update(hashlib.sha256(f.read()).digest())
    return h.hexdigest()


def render(root=ROOT):
    with open(os.path.join(root, "README.md"), encoding="utf-8") as f:
        paras = paragraphs(f.read())
    lines = ["# README_NUMBERS.lock: written by scripts/readme_lock.py --write; see that script.",
             "# A line per hand-written README paragraph: sha256, then its start.",
             f"outputs {outputs_sha256(root)}"]
    lines += [f"{d} {start}" for d, start in paras]
    return "\n".join(lines) + "\n"


def read_lock(root=ROOT):
    path = os.path.join(root, LOCK)
    if not os.path.exists(path):
        return None, []
    outputs, paras = None, []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            if line.startswith("outputs "):
                outputs = line.split()[1]
            else:
                d, _, start = line.partition(" ")
                paras.append((d, start))
    return outputs, paras


def check(root=ROOT):
    """List of problems (empty when README.md and the outputs match the lock)."""
    outputs, locked = read_lock(root)
    if outputs is None:
        return [f"{LOCK} is missing or has no outputs line"]
    with open(os.path.join(root, "README.md"), encoding="utf-8") as f:
        now = paragraphs(f.read())
    problems = []
    have = {d for d, _ in now}
    want = {d for d, _ in locked}
    for d, start in now:
        if d not in want:
            problems.append(f"changed or new paragraph: {start!r}")
    for d, start in locked:
        if d not in have:
            problems.append(f"locked paragraph changed or removed: {start!r}")
    # round 22 (R21 L2): the lock is an ordered list, so a moved paragraph (a caveat taken out of its
    # section) or a removed duplicate is a problem too; headings are paragraphs, so sections count
    seq_now, seq_lock = [d for d, _ in now], [d for d, _ in locked]
    if not problems and seq_now != seq_lock:
        k = next((i for i, (a, b) in enumerate(zip(seq_now, seq_lock)) if a != b), min(len(seq_now), len(seq_lock)))
        at = now[k][1] if k < len(now) else "(end of README)"
        problems.append(f"paragraph order or count differs from the lock ({len(seq_now)} now, "
                        f"{len(seq_lock)} locked), first at paragraph {k + 1}: {at!r}")
    cur = outputs_sha256(root)
    if cur != outputs:
        problems.append(f"the outputs changed since the lock was written ({outputs[:12]} -> {cur[:12]}): "
                        "reread the locked paragraphs, then renew the lock")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true", help="renew the lock (after reading the paragraphs)")
    a = ap.parse_args(argv)
    if a.write:
        with open(os.path.join(ROOT, LOCK), "w", encoding="utf-8") as f:
            f.write(render(ROOT))
        print(f"wrote {LOCK}: {len(paragraphs(open(os.path.join(ROOT, 'README.md'), encoding='utf-8').read()))} paragraphs")
        return 0
    problems = check(ROOT)
    for p in problems:
        print(p)
    print("lock ok" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
