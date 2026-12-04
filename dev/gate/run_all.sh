#!/bin/bash
# Re-run the pipeline on all six launches from saved overlay strips (director glue).
. "$(dirname "$0")/../../venv/bin/activate"
cd "$(dirname "$0")/../.."
while IFS='|' read n t s az; do
  flightreplay from-strips bars/$n -o runs/$n --name $n --title "$t" --site $s --azimuth $az > dev/gate/runs_$n.log 2>&1
  echo "== $n exit $?"; grep -vE "warn" runs_$n.log | head -18
done <<'LIST'
f9a|Falcon 9 USSF-627 (Nov 11 2026)|slc4e|180
f9b|Falcon 9 Starlink 15-18 (Oct 30 2026)|slc4e|155.4
nrol|Falcon 9 NROL-136 (Nov 22 2026)|slc4e|180
old23|Falcon 9 Starlink (Sep 1 2023, older overlay)|slc40|56.4
ss14|Starship Flight 14 (Sep 28 2026)|starbase|97
ss15|Starship Flight 15 (Nov 13 2026)|starbase|97
LIST
