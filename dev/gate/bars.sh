#!/bin/bash
# bars.sh VIDEO OUTDIR T0 DURATION  -> bottom 210 px strip, 1 frame per second, native width
v=$1; o=$2; t0=$3; d=$4
mkdir -p $o
H=$(ffprobe -v error -select_streams v:0 -show_entries stream=height -of csv=p=0 $v)
W=$(ffprobe -v error -select_streams v:0 -show_entries stream=width -of csv=p=0 $v)
CH=$((H*210/1080))
ffmpeg -v error -y -ss $t0 -t $d -i $v -vf "fps=1,crop=$W:$CH:0:$((H-CH))" -start_number $t0 $o/%05d.png
