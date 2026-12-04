#!/bin/bash
cd /workspace/flight-replay/crosscheck/captions
. ../../venv/bin/activate
for p in f9b:OVOVtaf15eY ss14:bEQPaCNdD68 nrol:CjN4lPx7mD8 old23:iFY7mtzsNKo f9a:1jhH0mR5ICA; do
 n=${p%%:*}; id=${p#*:}
 for try in 1 2 3; do
  [ -s $n.en-orig.vtt ] || [ -s $n.en.vtt ] && break
  sleep 150
  ../../yt.sh --skip-download --write-auto-subs --write-subs --sub-langs "en-orig,en" --sub-format vtt --sleep-subtitles 5 -o "$n.%(ext)s" "https://www.youtube.com/watch?v=$id" > $n.log 2>&1
 done
done
ls -la
