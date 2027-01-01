#!/usr/bin/env python3
"""Submit changed Flight Replay URLs to IndexNow after verifying the live deployment."""
import argparse, fcntl, json, os, sys, urllib.request, urllib.error
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_seo as seo

SUBMITTED = seo.STATE / "indexnow_submitted.json"
LOG = seo.STATE / "indexnow.log"
ENDPOINT = "https://api.indexnow.org/indexnow"
KEY_URL = seo.BASE_URL + "/" + seo.KEY + ".txt"

def fetch(path):
    url = seo.BASE_URL + path
    req = urllib.request.Request(url, headers={"User-Agent": "FlightReplay-SEO/1.0", "Cache-Control": "no-cache", "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=30) as r:
        if r.status != 200:
            raise RuntimeError("unexpected HTTP %s for %s" % (r.status, path))
        return r.read()

def verify_live(tree):
    root = Path(tree).resolve()
    key = root / (seo.KEY + ".txt")
    if not key.is_file() or key.read_text().strip() != seo.KEY:
        raise RuntimeError("local IndexNow verification file is missing or incorrect")
    for rel in ["api/summary.json", "sitemap.xml", seo.KEY + ".txt", "index.html", "flights/index.html", "llms.txt"]:
        path = "/"
        if rel == "flights/index.html":
            path = "/flights/"
        elif rel != "index.html":
            path = "/" + rel
        local = root / rel
        if not local.is_file():
            raise RuntimeError("missing local file: " + rel)
        live = fetch(path)
        if not seo.matches_live(live, local.read_bytes(), rel):
            raise RuntimeError("live content does not match staged tree: " + path + "; nothing submitted")
    summary = seo.read_json(root / "api/summary.json")
    api = json.loads(fetch("/api/flights.json"))
    if api.get("build") != summary.get("build"):
        raise RuntimeError("live build mismatch")
    return summary

def select_urls(manifest, submitted):
    current = manifest["urls"]
    if submitted is None:
        return list(current) + [seo.BASE_URL + "/sitemap.xml"]
    previous = submitted.get("urls", {})
    changed = [u for u, e in current.items()
               if u not in previous or previous[u].get("hash") != e.get("hash")]
    removed = [u for u in previous if u not in current]
    if not changed and not removed:
        return []
    # The home page and catalog are included only when those pages themselves changed.
    return list(dict.fromkeys(changed + removed + [seo.BASE_URL + "/sitemap.xml"]))

def log(record):
    seo.STATE.mkdir(parents=True, exist_ok=True)
    record = dict(time=seo.now().isoformat(timespec="seconds"), **record)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(json.dumps(record, ensure_ascii=False), flush=True)

def send(urls, tree, dry_run=False):
    manifest = seo.read_json(seo.MANIFEST)
    if not manifest:
        raise RuntimeError("committed lastmod manifest is missing")
    submitted = seo.read_json(SUBMITTED)
    selected = select_urls(manifest, submitted)
    if not selected:
        print("IndexNow: no changed URLs; no request sent.")
        return 0
    if dry_run:
        print(json.dumps({"dry_run": True, "initial": submitted is None, "count": len(selected), "urls": selected[:20]}, indent=2))
        return 0

    current = manifest["urls"]
    # Keep a separate record of successfully submitted URLs so failed requests retry.
    state = json.loads(json.dumps(submitted)) if submitted is not None else {"urls": {}}
    for start in range(0, len(selected), 10000):
        chunk = selected[start:start + 10000]
        payload = {
            "host": "flightreplay.org",
            "key": seo.KEY,
            "keyLocation": KEY_URL,
            "urlList": chunk,
        }
        req = urllib.request.Request(ENDPOINT, data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json; charset=utf-8",
                                              "User-Agent": "FlightReplay-SEO/1.0"}, method="POST")
        status = None
        body = ""
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                status = r.status
                body = r.read(4096).decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            status = e.code
            body = e.read(4096).decode("utf-8", errors="replace")
        except Exception as e:
            body = str(e)
        ok = status in (200, 202)
        log({"build": manifest.get("build"), "tree": str(Path(tree).resolve()), "http_status": status,
             "accepted": ok, "url_count": len(chunk), "initial": submitted is None, "response": body})
        if not ok:
            return 1
        for u in chunk:
            if u in current:
                state["urls"][u] = current[u]
            else:
                state["urls"].pop(u, None)
        # Do not mark a partial initial submission complete until every chunk succeeds.
        if submitted is not None or start + 10000 >= len(selected):
            state["build"] = manifest.get("build")
            state["submitted_at"] = seo.now().isoformat(timespec="seconds")
            seo.save_json(SUBMITTED, state)
    return 0

def check_manifest_matches(tree):
    root = Path(tree).resolve()
    manifest = seo.read_json(seo.MANIFEST)
    if not manifest:
        raise RuntimeError("run post_deploy.sh first to commit the manifest")
    sitemap = seo.parse_sitemap((root / "sitemap.xml").read_text())
    entries = manifest["urls"]
    if sitemap != {u: e["lastmod"] for u, e in entries.items()}:
        raise RuntimeError("tree sitemap differs from committed manifest; run post_deploy.sh")
    actual = seo.calculate(root, manifest)
    if actual["urls"] != entries or actual.get("build") != manifest.get("build"):
        raise RuntimeError("tree content differs from committed manifest; run post_deploy.sh")

def commit_and_ping(tree, dry_run=False):
    root = Path(tree).resolve()
    verify_live(root)
    previous = seo.read_json(seo.MANIFEST)
    if previous is None:
        raise RuntimeError("lastmod manifest missing; generate SEO files before deploying")
    candidate = seo.calculate(root, previous, reuse_staged=True)
    pending_path = Path(str(root) + ".seo_manifest.json")
    pending = seo.read_json(pending_path)
    if pending and pending.get("build") == candidate.get("build"):
        if pending.get("urls") != candidate.get("urls"):
            raise RuntimeError("tree changed after SEO generation or is based on an older manifest; regenerate SEO files")
    sitemap = seo.parse_sitemap((root / "sitemap.xml").read_text())
    expected = {u: e["lastmod"] for u, e in candidate["urls"].items()}
    if sitemap != expected:
        diff = [u for u in set(sitemap) | set(expected) if sitemap.get(u) != expected.get(u)]
        raise RuntimeError("deployed sitemap is inconsistent with content manifest: " + ", ".join(sorted(diff)[:10])
                           + "; regenerate SEO files before deployment")
    if dry_run:
        urls = select_urls(candidate, seo.read_json(SUBMITTED))
        print(json.dumps({"dry_run": True, "verified_live": True, "count": len(urls), "urls": urls[:20]}, indent=2))
        return 0
    seo.save_json(seo.MANIFEST, candidate)
    print("Committed lastmod manifest: %d URLs, build %s" % (len(candidate["urls"]), candidate["build"]), flush=True)
    return send(None, root)

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("tree")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--commit", action="store_true", help="Also commit the verified tree's lastmod manifest")
    a = ap.parse_args()
    seo.STATE.mkdir(parents=True, exist_ok=True)
    try:
        with open(seo.STATE / ".seo.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if a.commit:
                return commit_and_ping(a.tree, a.dry_run)
            verify_live(a.tree)
            check_manifest_matches(a.tree)
            return send(None, a.tree, a.dry_run)
    except Exception as e:
        print("SEO post-deploy failed: " + str(e), file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
