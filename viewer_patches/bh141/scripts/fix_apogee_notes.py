#!/usr/bin/env python3
"""Correct the leftover note on new report rows that Round 5 changed to Observed Apogee."""
import json
S='/workspace/bh141-work/stage_site/'
old='Still climbing at end of webcast telemetry; true apogee is higher; time from the 1 Hz overlay samples (+/-1 s)'
new='Observed peak altitude; later readings descend; time from the 1 Hz overlay samples (+/-1 s)'
for f in json.load(open('/workspace/bh141-work/added.json')):
 p=S+'flights/'+f+'/index.html'
 h=open(p,encoding='utf-8').read()
 if '<tr><td>Observed Apogee</td>' in h and old in h:
  open(p,'w',encoding='utf-8').write(h.replace(old,new))
  print('corrected note',f)
