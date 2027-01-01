#!/usr/bin/env python3
"""Catch up SEO notifications for a recorded deployment, without deploying anything."""
import sys
from pathlib import Path
sys.path.insert(0, "/workspace/flight-replay-archive/seo")
import build_seo as seo
import indexnow_ping as ping
import fcntl

def main():
    deployed = seo.deployed_trees()
    if not deployed:
        return 0
    tree = deployed[-1][2]
    if not (tree / "api/summary.json").is_file():
        return 0
    with open(seo.STATE / ".seo.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        submitted = seo.read_json(ping.SUBMITTED)
        # The first full submission is performed explicitly after the first SEO deploy.
        if submitted is None:
            return 0
        manifest = seo.read_json(seo.MANIFEST)
        candidate = seo.calculate(tree, manifest, reuse_staged=True)
        if candidate == manifest and not ping.select_urls(manifest, submitted):
            return 0
        return ping.commit_and_ping(tree)

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("SEO catch-up failed: " + str(e), file=sys.stderr)
        sys.exit(1)
