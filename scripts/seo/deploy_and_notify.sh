#!/usr/bin/env bash
# Deploy an already staged and tested new-launch tree, then notify IndexNow.
# Usage: deploy_and_notify.sh <tree> <wrangler-directory>
# The wrangler directory needs package.json {}, and functions linked to <tree>/functions.
set -euo pipefail
if [ "$#" -ne 2 ]; then
  echo "usage: $0 <tree> <wrangler-directory>" >&2
  exit 2
fi
TREE="$(cd "$1" && pwd)"
WR="$(cd "$2" && pwd)"
SEO="$(cd "$(dirname "$0")" && pwd)"
test -f "$TREE/api/summary.json"
test "$(readlink -f "$WR/functions")" = "$(readlink -f "$TREE/functions")"
test ! -e "$TREE/stage_site"
test -f "$WR/functions/api/feedback.js"

exec 9>/workspace/flight-replay-deploy.lock
flock -x 9

# Refuse to overwrite a newer live deployment.
python3 - "$TREE" <<'PY'
import json, sys, urllib.request
from pathlib import Path
sys.path.insert(0, "/workspace/flight-replay-archive/seo")
import build_seo as seo
root = Path(sys.argv[1])
req = urllib.request.Request(seo.BASE_URL + "/api/summary.json", headers={"User-Agent": "FlightReplay-SEO/1.0", "Cache-Control": "no-cache"})
with urllib.request.urlopen(req, timeout=30) as r:
    live = json.load(r)
local = seo.read_json(root / "api/summary.json")
base = seo.deployed_trees()
if not base:
    raise SystemExit("no deployed base found")
base_summary = seo.read_json(base[-1][2] / "api/summary.json", {})
if live.get("build") != base_summary.get("build"):
    raise SystemExit("live build differs from newest DEPLOYED marker; refusing to deploy")
if local.get("build", "") <= live.get("build", ""):
    raise SystemExit("staged build must be newer than the live build")
previous = seo.read_json(seo.MANIFEST)
m = seo.calculate(root, previous, reuse_staged=True)
if seo.parse_sitemap((root / "sitemap.xml").read_text()) != {u: e["lastmod"] for u, e in m["urls"].items()}:
    raise SystemExit("staged sitemap is stale; rebase and regenerate SEO files")
PY

cd "$WR"
/home/box/.npm/_npx/06dec04646385401/node_modules/.bin/wrangler pages deploy "$TREE"   --project-name flight-replay --branch main --commit-dirty=true

sleep 50
rc=1
for attempt in 1 2 3 4 5; do
  if "$SEO/post_deploy.sh" "$TREE"; then
    rc=0
    break
  fi
  # Retry only while the live deployment has not propagated. Avoid repeated external POSTs.
  if python3 - "$TREE" <<'PY'
import sys
sys.path.insert(0, "/workspace/flight-replay-archive/seo")
from indexnow_ping import verify_live
try:
    verify_live(sys.argv[1])
except Exception:
    sys.exit(1)
PY
  then
    echo "The deployment is live, but the post-deploy step failed. See the error above." >&2
    exit 1
  fi
  sleep 15
done
exit "$rc"
