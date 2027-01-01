#!/usr/bin/env python3
"""Build the shipped Center rocket tracks from 1 Hz webcast frames already on disk.

Each shot is followed from a reviewed seed (a detection on the rocket or its plume) forward and
backward with follow.follow. Reviewed keep windows drop seconds where the visual check showed the
follow had slipped off the rocket. Output: stage_site/center/<flight>.json and center/index.json.
"""
import sys, os, json
sys.path.insert(0, os.path.dirname(__file__))
from follow import follow
from track import candidates
import cv2

ROOT = '/workspace/bh172-work'
FLIGHTS = {
  'ss16': {
    'frames': 'frames/ss16',
    'source': 'Starship Flight 16 ascent webcast (YouTube p4PIplDxSOo), frames sampled at 1 Hz',
    'video_id': 'p4PIplDxSOo',
    'shots': [
      # pad camera from before liftoff through the climb out of the pad shot
      dict(seed_t=30, x=0.484, y=0.48, t0=22, t1=33, keep=(22, 33), shot=0),
      dict(seed_t=35, x=0.48, y=0.51, t0=34, t1=36, keep=(34, 36), shot=0),
      # close pad camera looking up
      dict(seed_t=44, x=0.50, y=0.80, t0=43, t1=49, keep=(43, 49)),
      # distant tracking shot
      dict(seed_t=52, x=0.50, y=0.66, t0=50, t1=61, keep=(50, 61)),
    ],
    'coverage_window': (22, 61),
  },
  'ss1': {
    'frames': 'frames/ss1',
    'source': 'Starship Flight 1 public webcast, frames sampled at 1 Hz',
    'video_id': None,
    'shots': [
      dict(seed_t=345, x=0.495, y=0.60, t0=322, t1=345, keep=(322, 345)),
      dict(seed_t=352, x=0.55, y=0.541, t0=350, t1=359, keep=(350, 359)),
    ],
    'coverage_window': (322, 359),
  },
  'f9-20261226-starlink-15-21': {
    'frames': 'frames/sl1521',
    'source': 'Falcon 9 Starlink 15-21 public webcast recording, frames sampled at 1 Hz',
    'video_id': None,
    'shots': [
      dict(seed_t=510, x=0.55, y=0.50, t0=500, t1=600, keep=(500, 600)),
    ],
    'coverage_window': (469, 600),
  },
}

def snap_seed(frames, t, x, y):
    img = cv2.imread(os.path.join(ROOT, frames, f'v{t + 1:04d}.jpg'))
    best = None
    for c in candidates(img):
        d = ((c['x'] - x) ** 2 + (c['y'] - y) ** 2) ** 0.5
        if best is None or d < best[0]:
            best = (d, c)
    return [round(best[1]['x'], 4), round(best[1]['y'], 4), round(best[1]['size'], 4)] if best and best[0] < 0.08 else None

index = {'schema': 'flightreplay-center-track-index/1', 'flights': []}
for fid, cfg in FLIGHTS.items():
    pts = {}
    for sh in cfg['shots']:
        o = follow(os.path.join(ROOT, cfg['frames']), sh['seed_t'], sh['x'], sh['y'], sh['t1'], sh['t0'])
        for t, v in o.items():
            if not (sh['keep'][0] <= t <= sh['keep'][1]):
                continue
            if v[2] is None:
                # the seed itself is replaced by the detection nearest to it, never by the hand-placed seed point
                snap = snap_seed(cfg['frames'], t, float(v[0]), float(v[1]))
                if snap is None:
                    continue
                pts[t] = snap
                continue
            pts[t] = [round(float(v[0]), 4), round(float(v[1]), 4), round(float(v[2]), 4)]
    shot_ranges = []
    for i, sh in enumerate(cfg['shots']):
        shot_ranges.append([sh['keep'][0], sh['keep'][1], sh.get('shot', i)])
    ts = sorted(pts)
    t_lo, t_hi = ts[0], ts[-1]
    samples = []
    for t in range(t_lo, t_hi + 1):
        if t in pts:
            samples.append([t] + pts[t])
        else:
            samples.append([t, None, None, None])
    w0, w1 = cfg['coverage_window']
    tracked = sum(1 for t in pts if w0 <= t <= w1)
    doc = {
        'schema': 'flightreplay-center-track/1',
        'flight_id': fid,
        'time_base': 'video_t_s (seconds in the source webcast video)',
        'step_s': 1,
        'source': cfg['source'],
        'method': 'Bright compact regions (bright and brighter than local surroundings, HUD band ignored) are detected per second with OpenCV. A reviewed seed on the rocket or its plume is followed forward and backward to the nearest detection within a small jump. Split-screen frames and seconds without a nearby detection stay blank. Reviewed keep windows drop seconds where the follow slipped off the rocket. Display only: no telemetry is changed.',
        'samples': samples,
        'shots': shot_ranges,
        'tracked_seconds': len(pts),
        'coverage_window_video_s': [w0, w1],
        'coverage_pct': round(100.0 * tracked / (w1 - w0 + 1), 1),
    }
    json.dump(doc, open(os.path.join(ROOT, 'stage_site/center', fid + '.json'), 'w'), separators=(',', ':'))
    index['flights'].append({'flight_id': fid, 'track': f'/center/{fid}.json', 'tracked_seconds': len(pts), 'coverage_pct': doc['coverage_pct']})
    print(fid, 'tracked', len(pts), 'span', t_lo, t_hi, 'coverage', doc['coverage_pct'], '% of', w0, w1)
json.dump(index, open(os.path.join(ROOT, 'stage_site/center/index.json'), 'w'), separators=(',', ':'))
