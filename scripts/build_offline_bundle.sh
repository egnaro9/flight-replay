#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -lt 2 ]; then
  echo "usage: $0 <viewer_dir> <out_dir>" >&2
  exit 2
fi

VIEWER_DIR="$(cd "$1" && pwd)"
OUT_DIR="$2"
mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"

if [ ! -f "$VIEWER_DIR/index.html" ]; then
  echo "error: index.html not found in $VIEWER_DIR" >&2
  exit 1
fi

echo "[1/4] Auditing $VIEWER_DIR for external runtime CDN or network dependencies..."
python3 - "$VIEWER_DIR" <<'PY'
import os
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])
SCAN_EXT = {".html", ".htm", ".js", ".mjs", ".css"}
SKIP_DIRS = {".git", "node_modules", "__pycache__"}

# Patterns that indicate external runtime asset loading or outbound network calls.
# Metadata links (rel="canonical", og:url, schema.org, xmlns, <a href=...>) are allowed.
PATTERNS = [
    ("external <script src>", re.compile(r"<script\b[^>]*\bsrc\s*=\s*['\"]https?://", re.IGNORECASE)),
    ("external <link> runtime asset", re.compile(
        r"<link\b(?=[^>]*\brel\s*=\s*['\"](?:stylesheet|preload|modulepreload|prefetch|icon|manifest)['\"])[^>]*\bhref\s*=\s*['\"]https?://",
        re.IGNORECASE,
    )),
    ("external ES module import", re.compile(r"\bimport\s+(?:[^;]*?from\s+)?['\"]https?://", re.IGNORECASE)),
    ("external dynamic import()", re.compile(r"\bimport\s*\(\s*['\"]https?://", re.IGNORECASE)),
    ("external fetch()", re.compile(r"\bfetch\s*\(\s*['\"`]https?://", re.IGNORECASE)),
    ("external WebSocket/EventSource", re.compile(r"\bnew\s+(?:WebSocket|EventSource)\s*\(\s*['\"`](?:https?|wss?)://", re.IGNORECASE)),
    ("external CSS url()", re.compile(r"url\s*\(\s*['\"]?https?://", re.IGNORECASE)),
]

hits = []
scanned = 0
for dirpath, dirnames, filenames in os.walk(root):
    dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
    for name in filenames:
        p = Path(dirpath) / name
        if p.suffix.lower() not in SCAN_EXT:
            continue
        scanned += 1
        text = p.read_text(encoding="utf-8", errors="replace")
        for label, rx in PATTERNS:
            for m in rx.finditer(text):
                line_no = text.count("\n", 0, m.start()) + 1
                snippet = text[m.start():m.start() + 90].replace("\n", " ")
                hits.append(f"{p.relative_to(root)}:{line_no}: [{label}] {snippet}")

if hits:
    print(f"AUDIT FAILED: found {len(hits)} external runtime asset/network dependency(ies):", file=sys.stderr)
    for h in hits:
        print("  " + h, file=sys.stderr)
    sys.exit(1)

print(f"AUDIT PASSED: scanned {scanned} HTML/JS/CSS files, 0 external runtime dependencies.")
PY

echo "[2/4] Staging offline bundle directory..."
STAGE_ROOT="$(mktemp -d)"
trap 'rm -rf "$STAGE_ROOT"' EXIT
BUNDLE_NAME="flight-replay-offline-viewer"
STAGE_DIR="$STAGE_ROOT/$BUNDLE_NAME"
mkdir -p "$STAGE_DIR"
cp -a "$VIEWER_DIR"/. "$STAGE_DIR"/

echo "[3/4] Writing strict _headers CSP and README-OFFLINE.txt..."
CSP_LINE="  Content-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; font-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none';"
if [ -f "$STAGE_DIR/_headers" ]; then
  if ! grep -q "connect-src 'self'" "$STAGE_DIR/_headers"; then
    cat <<EOF >> "$STAGE_DIR/_headers"

/*
$CSP_LINE
  X-Frame-Options: DENY
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer
  Cross-Origin-Resource-Policy: same-origin
EOF
  fi
else
  cat <<EOF > "$STAGE_DIR/_headers"
/*
$CSP_LINE
  X-Frame-Options: DENY
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer
  Cross-Origin-Resource-Policy: same-origin
EOF
fi

cat <<'EOF' > "$STAGE_DIR/README-OFFLINE.txt"
Flight Replay Offline Viewer (Air-Gapped Bundle)
================================================

Run locally on 127.0.0.1 with zero internet access:

  python3 -m http.server 8080 --bind 127.0.0.1

Then open http://127.0.0.1:8080/ in a browser.
All scripts, styles, textures, and data are local to this folder.
Drag and drop a local CSV telemetry file onto the page to inspect it in-tab
with zero network uploads.
EOF

echo "[4/4] Packaging tarball and SHA256SUMS.txt..."
TARBALL="$OUT_DIR/$BUNDLE_NAME.tar.gz"
tar -C "$STAGE_ROOT" -czf "$TARBALL" "$BUNDLE_NAME"
(
  cd "$OUT_DIR"
  sha256sum "$BUNDLE_NAME.tar.gz" > SHA256SUMS.txt
)

echo "Wrote $TARBALL"
echo "Wrote $OUT_DIR/SHA256SUMS.txt"
cat "$OUT_DIR/SHA256SUMS.txt"
