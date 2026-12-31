#!/usr/bin/env python3
"""Convert early-layout field reads to pipeline glyphs.csv with canonical slot positions,
so the unmodified pipeline (from-glyphs) assigns L1/L2/R1/R2 and fits the time base."""
import csv, sys
src, dst = sys.argv[1], sys.argv[2]
slot = {'LS': (0.08, 0.58), 'LA': (0.16, 0.58), 'RS': (0.83, 0.58), 'RA': (0.92, 0.58)}
rows = list(csv.DictReader(open(src)))
# Early Starship overlay (Flights 2 to 8): before hot staging the combined stack is shown in the
# LEFT column and the right column is blank; from hot staging the booster stays left and the ship
# is right. The later Starship layout the pipeline expects shows the stack on the RIGHT. So, per
# strip, when the right column has no field group at all and the left column has one, move the
# left pair to the right slots. Values are not changed.
by_t = {}
for r in rows:
    by_t.setdefault(r['t'], set()).add(r['field'])
move = {t for t, fs in by_t.items() if not ({'RS', 'RA'} & fs) and ({'LS', 'LA'} & fs)}
# Both columns showing the same stack readout (Flight 4, T+7 to T+8): drop the left copy so the
# stack stays on the right and the pipeline does not take it as separation.
val = {}
for r in rows:
    if r['field'] in ('LS', 'RS') and r['text'] != 'None':
        val.setdefault(r['t'], {})[r['field']] = float(r['text'])
dup = {t for t, v in val.items() if 'LS' in v and 'RS' in v and abs(v['LS'] - v['RS']) <= max(20.0, 0.02 * v['RS'])}
# After the booster readout has gone, the ship stays in the RIGHT column on these flights, while
# the later layout puts the lone ship readout on the LEFT. Move it left once the booster column
# has been absent for 30 s (booster splashdown), so the ship altitude is read.
import sys
off = float(sys.argv[3]) if len(sys.argv) > 3 else None
last_left = None
ship_only = set()
if off is not None:
    for t in sorted(by_t, key=int):
        fs = by_t[t]
        mt = int(t) - off
        if {'LS', 'LA'} & fs:
            last_left = mt
        elif ({'RS', 'RA'} & fs) and last_left is not None and mt - last_left >= 30 and mt > 300:
            ship_only.add(t)
slot_left = {'RS': (0.08, 0.58), 'RA': (0.16, 0.58)}
slot_moved = {'LS': (0.83, 0.58), 'LA': (0.92, 0.58)}
out = []
for r in rows:
    f = r['field']
    if r['t'] in dup and f in ('LS', 'LA'):
        continue
    if r['t'] in ship_only and f in slot_left:
        cx, cy = slot_left[f]
        out.append([r['t'], 'gauge', '%.4f' % cx, '%.4f' % cy, r['text'], r['value'], r['min_score'], r['n_glyphs'], r['x'], r['y'], r['w'], r['h']])
        continue
    if r['t'] in move and f in slot_moved:
        cx, cy = slot_moved[f]
        out.append([r['t'], 'gauge', '%.4f' % cx, '%.4f' % cy, r['text'], r['value'], r['min_score'], r['n_glyphs'], r['x'], r['y'], r['w'], r['h']])
        continue
    if f == 'clock':
        out.append([r['t'], 'clock', '0.5100', '0.5700', r['text'], r['value'], r['min_score'], r['n_glyphs'], r['x'], r['y'], r['w'], r['h']])
    elif f in slot:
        cx, cy = slot[f]
        out.append([r['t'], 'gauge', '%.4f' % cx, '%.4f' % cy, r['text'], r['value'], r['min_score'], r['n_glyphs'], r['x'], r['y'], r['w'], r['h']])
with open(dst, 'w', newline='') as fh:
    w = csv.writer(fh)
    w.writerow(['t', 'kind', 'cx', 'cy', 'text', 'value', 'min_score', 'n_glyphs', 'x', 'y', 'w', 'h'])
    w.writerows(out)
print(dst, len(out), 'moved_to_right', len(move), 'dup_left_dropped', len(dup), 'ship_to_left', len(ship_only))
