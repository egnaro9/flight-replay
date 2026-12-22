"""Check the media under docs/ against data/MEDIA.json (round 22, R21 M1).

The README's hero GIF and demo video were recorded on Dec 4 (round 2), before the event gating of
rounds 7 to 21, and show some events as exact values that the current outputs report only as
bounds or as inferred. Nothing checked docs/. Now every file under docs/ has to be listed in
data/MEDIA.json with its sha256, and every listed recording that is not current (current false)
has to carry STALE_CAPTION in README.md, in the paragraph that links it or the one right after
it (the image caption), so a reader sees it.

Round 24 (R23 L2): the check covers every image and video in the repository outside run/ (runs/
holds the generated charts, which verify_all.py regenerates and compares), not only docs/. Old
figures of results outside docs/ (dev/gate/plots, Dec 4) were deleted; every other media file
must be listed with its sha256 and, outside docs/, with "current": true and a "what" note, since
nothing there carries a caption.

Round 30 (critic 7 L4): a text file that holds a picture or video as a data: URI counts as a media
file too (EMBEDDED), so a picture cannot escape the list by being pasted into a page.

    python scripts/media_check.py    # exit 1 on any problem
"""
import hashlib
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIST = "data/MEDIA.json"
STALE_CAPTION = ("This recording dates from Dec 4 2026 (red team round 2), before the event "
                 "gating added in rounds 7 to 21")


MEDIA_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".bmp", ".tif", ".tiff", ".svg",
             ".mp4", ".webm", ".mov", ".mkv", ".avi", ".apng", ".pdf", ".m4v", ".ogv", ".ogg",
             ".heic", ".heif", ".jxl", ".eps", ".ps", ".mpg", ".mpeg", ".wmv", ".flv", ".3gp", ".ico")


def magic_media(head):
    """Round 29 (critic 6 L1): a picture, video or PDF known by its first bytes, whatever its name."""
    return (head.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a", b"%PDF-",
                             b"II*\x00", b"MM\x00*", b"\x1aE\xdf\xa3", b"OggS", b"\xff\x0a",
                             b"\x00\x00\x00\x0cJXL ", b"%!PS"))
            or (head[:4] == b"RIFF" and head[8:12] in (b"WEBP", b"AVI "))
            or head[4:8] == b"ftyp"
            or (head[:2] == b"BM" and len(head) >= 14 and int.from_bytes(head[10:14], "little") in (26, 54, 70, 122, 138))
            or b"<svg" in head[:256].lower())


# Round 30 (critic 7 L4): a picture or video can also sit inside a text file (HTML, Markdown, CSS, JS)
# as a data: URI. A file that holds one counts as a media file: it must be listed like any other.
# The pattern needs the payload itself (32 or more base64 characters, or an inline SVG), so code
# that only names the scheme is not a media file.
EMBEDDED = re.compile(rb"data:(?:image|video)/[a-z0-9.+-]+(?:;[a-z0-9=._-]+)*"
                      rb"(?:;base64,[A-Za-z0-9+/]{32}|,\s*(?:%3Csvg|<svg))", re.I)
EMBED_SCAN_MAX = 64 * 1024 * 1024


# Polish-v1 (critic 8 L1): Jupyter notebooks (.ipynb) embed images under MIME keys such as
# "image/png": "<base64>" (string or list of strings) without a data: URI prefix.
IPYNB_EMBEDDED = re.compile(
    rb'"(?:image|video)/[a-z0-9.+-]+"\s*:\s*(?:\[\s*)?"(?:[A-Za-z0-9+/]{32}|[^"]*<svg)',
    re.I,
)


def _ipynb_has_media(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and k.lower().startswith(("image/", "video/")):
                joined = "".join(v) if isinstance(v, list) and all(isinstance(x, str) for x in v) else (v if isinstance(v, str) else "")
                compact = re.sub(r"\s+", "", joined)
                if "<svg" in joined.lower() or (len(compact) >= 32 and re.fullmatch(r"[A-Za-z0-9+/=]+", compact)):
                    return True
            if _ipynb_has_media(v):
                return True
    elif isinstance(obj, list):
        for item in obj:
            if _ipynb_has_media(item):
                return True
    return False


def embedded_media(data):
    if EMBEDDED.search(data) is not None or IPYNB_EMBEDDED.search(data) is not None:
        return True
    if data.lstrip()[:1] == b"{" and (b"image/" in data or b"video/" in data):
        try:
            return _ipynb_has_media(json.loads(data.decode("utf-8")))
        except (UnicodeDecodeError, ValueError):
            return False
    return False


def _is_media(root, rel):
    if rel.lower().endswith(MEDIA_EXT):
        return True
    path = os.path.join(root, rel)
    try:
        with open(path, "rb") as fh:
            if magic_media(fh.read(256)):
                return True
            if os.path.getsize(path) > EMBED_SCAN_MAX:
                return False
            fh.seek(0)
            return embedded_media(fh.read())
    except OSError:
        return False
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".pytest_cache"}


def media_files(root=ROOT):
    """Every image or video outside runs/: the files git tracks or would track (not ignored) when
    root is a git checkout, else every file found by walking root."""
    p = subprocess.run(["git", "ls-files", "-z", "-co", "--exclude-standard"], cwd=root, capture_output=True)
    if p.returncode == 0 and os.path.isdir(os.path.join(root, ".git")):
        rels = [x for x in p.stdout.decode().split("\0") if x]
    else:
        rels = []
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith(("venv", ".venv"))]
            rels += [os.path.relpath(os.path.join(d, f), root).replace(os.sep, "/") for f in files]
    # F-32: site/ is the committed copy of the deployed public site; its imagery is checked by
    # scripts/build_site.py and the site tests, not by the results-figure list in data/MEDIA.json.
    return sorted(r for r in rels if not r.startswith(("runs/", "site/", "site_build/")) and os.path.isfile(os.path.join(root, r))
                  and _is_media(root, r))


def problems(root=ROOT):
    """List of (path, problem)."""
    try:
        listed = {k: v for k, v in json.load(open(os.path.join(root, LIST), encoding="utf-8")).items()
                  if not k.startswith("_")}
    except (OSError, ValueError) as exc:
        return [(LIST, "unreadable: " + type(exc).__name__)]
    docs = os.path.join(root, "docs")
    in_docs = sorted("docs/" + f for f in os.listdir(docs)
                     if os.path.isfile(os.path.join(docs, f))) if os.path.isdir(docs) else []
    out = [(p, "under docs/ but not listed") for p in in_docs if p not in listed]
    other = [p for p in media_files(root) if not p.startswith("docs/")]
    out += [(p, "media file outside docs/ and runs/ not listed") for p in other if p not in listed]
    have = set(in_docs) | set(other)
    readme = open(os.path.join(root, "README.md"), encoding="utf-8").read()
    paras = readme.split("\n\n")
    for p, meta in sorted(listed.items()):
        if p not in have:
            out.append((p, "listed but missing"))
            continue
        if hashlib.sha256(open(os.path.join(root, p), "rb").read()).hexdigest() != meta.get("sha256"):
            out.append((p, "sha256 differs from the list"))
        if not p.startswith("docs/"):
            if meta.get("current") is not True:
                out.append((p, "not current outside docs/, where no caption is shown: delete it"))
            if not str(meta.get("what", "")).strip():
                out.append((p, "outside docs/ and listed without a \"what\" note"))
            continue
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
