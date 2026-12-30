#!/bin/bash
# One command: build the next Flight Replay stage tree from the new-launch ready queue on the newest live tree,
# then verify it. Never deploys.
#   usage: assemble_and_verify.sh [OUT_DIR] [TAG]
#   OUT_DIR default: /workspace/flight-replay-archive/new_launches/stage_next
#   TAG optional, e.g. v=20261230a (only set it once the deploy owner picks the tag)
set -euo pipefail
NL=/workspace/flight-replay-archive/new_launches
OUT=${1:-$NL/stage_next}
TAG=${2:-}
PY=/workspace/flight-replay/venv/bin/python3
BASE=$(python3 - <<'EOF'
import glob, os, datetime as dt
best=None
for p in glob.glob("/workspace/bh*-work/DEPLOYED"):
    info=dict(l.strip().split("=",1) for l in open(p) if "=" in l)
    tree=info.get("tree") or os.path.join(os.path.dirname(p),"stage_site")
    if not os.path.isdir(tree): continue
    key=info.get("verified_utc") or ""
    if not key and info.get("verified_et"):
        try:
            key=dt.datetime.strptime(info["verified_et"].strip(), "%a %b %d %H:%M:%S %Z %Y").replace(tzinfo=dt.timezone(dt.timedelta(hours=-5))).astimezone(dt.timezone.utc).isoformat()
        except ValueError:
            key=""
    if not key:
        key=dt.datetime.fromtimestamp(os.path.getmtime(p), dt.timezone.utc).isoformat()
    if best is None or key>best[0]: best=(key,tree,info.get("tag"))
print(best[1] if best else "/workspace/bh141-work/stage_site")
EOF
)
case "$OUT" in
  /workspace/bh14*-work*|/workspace/flight-replay-pages-deploy*|/workspace/flight-replay-r3*) echo "refusing to write into a live or deploy-owned tree: $OUT"; exit 2;;
esac
echo "base (newest DEPLOYED marker): $BASE"
echo "out: $OUT"
mkdir -p "$(dirname "$OUT")"
if [ -n "$TAG" ]; then
  python3 $NL/assemble.py --base "$BASE" --out "$OUT" --tag "$TAG" 2>&1 | grep -v skip-already
else
  python3 $NL/assemble.py --base "$BASE" --out "$OUT" 2>&1 | grep -v skip-already
fi
python3 $NL/site_patches/fix_x_source_api.py "$OUT"
python3 $NL/site_patches/patch_plan5_llms_maxq.py "$OUT" || true
$PY $NL/verify_stage.py --base "$BASE" --out "$OUT"
# test_round5.py unchanged except its local server port, moved off 8997 when another worker holds it
PORT=$(python3 -c 'import socket
for p in range(8997, 9100):
    s=socket.socket()
    try:
        s.bind(("127.0.0.1", p)); s.close(); print(p); break
    except OSError:
        s.close()')
T=/tmp/nl_test_round5_$PORT.py
sed "s/^PORT = 8997/PORT = $PORT/" /workspace/flight-replay-r3/viewer_patches/bh140/test_round5.py > $T
# V-03 flake: about 1.5 s after a flight is ready, the BH-105 shader prewarm calls globe.update() at sample times
# across the flight (rendering stubbed out) and leaves _lastSimT, phase and stage visibility at the last sample until
# the next real frame. A test that reads that state in the window can see e.g. Electron at T+29 s (ASCENT, first stage
# shown). warm=0 turns the prewarm off, as bh142 test_bh142.py already does. Checks themselves are unchanged.
python3 - "$T" <<'PYEOF'
import re, sys
p = sys.argv[1]
t = open(p).read()
n = 0
def fix(m):
    global n
    url = m.group(0)
    if "flight=" in url and "warm=" not in url:
        n += 1
        return url + "&warm=0"
    return url
t = re.sub(r'http://127\.0\.0\.1:\{PORT\}/\?[^"]*', fix, t)
open(p, "w").write(t)
print(f"test_round5 copy: warm=0 added to {n} viewer URLs")
PYEOF
echo "test_round5 on local port $PORT"
set +e
python3 $T "$OUT" > /tmp/nl_test_round5_$PORT.log 2>&1
RC5=$?
tail -5 /tmp/nl_test_round5_$PORT.log
grep -E 'FAIL' /tmp/nl_test_round5_$PORT.log | head -10
# bh142 checks (unchanged). static_bh142.py hardcodes 326 index flights, so it is only informative once flights are added.
python3 /workspace/flight-replay-r3/viewer_patches/bh142/test_bh142.py "$OUT" /tmp/nl_test_bh142_shots > /tmp/nl_test_bh142.log 2>&1
RCB=$?
grep -E 'FAIL|SUMMARY' /tmp/nl_test_bh142.log | head -10
echo "full logs: /tmp/nl_test_round5_$PORT.log /tmp/nl_test_bh142.log"
set -e
if [ $RC5 -ne 0 ] || ! grep -q 'SUMMARY: 0 failures' /tmp/nl_test_round5_$PORT.log || [ $RCB -ne 0 ]; then
  echo "VERIFY FAILED (test_round5 rc=$RC5, test_bh142 rc=$RCB). Staged at $OUT, not ready."
  exit 1
fi
echo "NOT DEPLOYED. Staged at $OUT for review."
