#!/usr/bin/env bash
# Usage: post_deploy.sh <deployed-tree> [--dry-run]
# Verifies that the tree is live, commits its content manifest, then pings IndexNow.
set -euo pipefail
if [ "$#" -lt 1 ] || [ "$#" -gt 2 ]; then
  echo "usage: $0 <deployed-tree> [--dry-run]" >&2
  exit 2
fi
DIR="$(cd "$(dirname "$0")" && pwd)"
if [ "$#" -eq 2 ] && [ "$2" != "--dry-run" ]; then
  echo "unknown option: $2" >&2
  exit 2
fi
TREE="$(cd "$1" && pwd)"
exec env PYTHONDONTWRITEBYTECODE=1 python3 "$DIR/indexnow_ping.py" "$TREE" --commit "${@:2}"
