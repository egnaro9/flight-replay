#!/usr/bin/env python3
"""Idempotent. In api/flights.json, a flight whose source is an X broadcast (sources.json platform "x") must not
carry the X id in youtube_video_id. Sets youtube_video_id to null and adds x_broadcast_id and source_video_url.
Usage: fix_x_source_api.py STAGE_DIR. Refuses a tree that has a DEPLOYED marker beside it."""
import json, sys, os
S = sys.argv[1].rstrip('/')
if os.path.exists(os.path.join(os.path.dirname(S), 'DEPLOYED')):
    sys.exit('refusing to write into a deployed tree')
src = json.load(open(os.path.join(S, 'data/sources.json')))['flights']
p = os.path.join(S, 'api/flights.json')
a = json.load(open(p))
n = 0
for f in a['flights']:
    s = src.get(f.get('id')) or {}
    if s.get('platform') == 'x':
        f['x_broadcast_id'] = s['video_id']
        f['source_video_url'] = s['url']
        f['youtube_video_id'] = None
        n += 1
with open(p, 'w') as fh:
    json.dump(a, fh, ensure_ascii=False, separators=(',', ':'))
print('x-source API entries fixed:', n)
