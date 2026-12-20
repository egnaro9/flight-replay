#!/bin/sh
# Rebuild split.css (run from the site folder): generated phone rules + hand written split layout.
set -e
D="$(dirname "$0")"
python3 "$D/gen_split_css.py" style.css readout.css proof.css > split.css
cat "$D/split_extra.css" >> split.css
