#!/bin/bash
cd /workspace/flight-replay/crosscheck/captions
for p in f9a:1jhH0mR5ICA f9b:OVOVtaf15eY ss15:yJl5iujO76g ss14:bEQPaCNdD68 nrol:CjN4lPx7mD8 old23:iFY7mtzsNKo; do
 n=${p%%:*}; id=${p#*:}
 ../../yt.sh --skip-download --write-auto-subs --write-subs --sub-langs "en.*,en" --sub-format vtt -o "$n.%(ext)s" "https://www.youtube.com/watch?v=$id" > $n.log 2>&1
done
ls -la
