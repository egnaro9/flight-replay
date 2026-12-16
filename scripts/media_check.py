"""Check the media under docs/ against data/MEDIA.json (round 22, R21 M1).

The README's hero GIF and demo video were recorded on Dec 4 (round 2), before the event gating of
rounds 7 to 21, and show some events as exact values that the current outputs report only as
bounds or as inferred. Nothing checked docs/. Now every file under docs/ has to be listed in
data/MEDIA.json with its sha256, and every listed recording that is not current (current false)
has to carry STALE_CAPTION in README.md, in the paragraph that links it or the one right after
it (the image caption), so a reader sees it.

    python scripts/media_check.py    # exit 1 on any problem
"""
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIST = "data/MEDIA.json"
STALE_CAPTION = ("This recording dates from Dec 4 2026 (red team round 2), before the event "
                 "gating added in rounds 7 to 21")


def problems(root=ROOT):
    """List of (path, problem)."""
    try:
        listed = {k: v for k, v in json.load(open(os.path.join(root, LIST), encoding="utf-8")).items()
                  if not k.startswith("_")}
    except (OSError, ValueError) as exc:
        return [(LIST, "unreadable: " + type(exc).__name__)]
    docs = os.path.join(root, "docs")
    have = sorted("docs/" + f for f in os.listdir(docs)
                  if os.path.isfile(os.path.join(docs, f))) if os.path.isdir(docs) else []
    out = [(p, "under docs/ but not listed") for p in have if p not in listed]
    readme = open(os.path.join(root, "README.md"), encoding="utf-8").read()
    paras = readme.split("\n\n")
    for p, meta in sorted(listed.items()):
        if p not in have:
            out.append((p, "listed but missing"))
            continue
        if hashlib.sha256(open(os.path.join(root, p), "rb").read()).hexdigest() != meta.get("sha256"):
            out.append((p, "sha256 differs from the list"))
        if meta.get("current") is not True:
            linked = [k for k, q in enumerate(paras) if f"({p})" in q]
            if not linked:
                out.append((p, "not current and not linked from README.md (remove it or link it with the caption)"))
            elif not all(STALE_CAPTION in paras[k] or (k + 1 < len(paras) and STALE_CAPTION in paras[k + 1])
                         for k in linked):
                out.append((p, "not current, and a README paragraph that links it lacks the stale-recording caption"))
    return out


def main():
    pr = problems()
    for p, why in pr:
        print(f"{p}: {why}")
    print(f"{len(pr)} media problem(s)")
    return 1 if pr else 0


if __name__ == "__main__":
    sys.exit(main())
