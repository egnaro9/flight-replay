#!/usr/bin/env python3
"""Adapted strict audit for Wave 2 Rocket Lab Electron flights.

Electron stores one vehicle named "rocket". This audit splits that track at the
flight's MECO event into stage 1 (t <= MECO) and stage 2 (t > MECO), then applies
the same numeric limits as the bh79/bh99/bh128 strict audit:

  window T in [-5, 700]
  stage 1: valid fraction >= 0.75, max altitude 60 to 160 km, max speed 3500 to 10000 km/h,
           speed jumps above 1500 km/h per second no more than twice
  stage 2: valid fraction >= 0.75, max speed >= 24000 km/h, max altitude 100 to 500 km,
           speed jumps above 1500 km/h per second no more than twice

Plus the structural checks of audit.py (schema, meta.name, title, insights present and
named, equal array lengths, t monotonic, altitude not below -1, not already deployed),
the Electron extractor physics gate (physics_validation.passed true and speed and
altitude read rates above 90 percent), and no em or en dashes.

Hold rules added for Electron:
  implausible speed jump: any speed increase above 400 km/h in one second between
    consecutive samples (dt <= 1.5 s). The held examples jump about 460 km/h in one
    second (about 13 g). None of the 31 Falcon flights deployed in the previous batch
    exceeded 400 km/h per second.
  truncated track: no SECO event, or the track ends before T+500 s, or stage 2 never
    reaches 24000 km/h.

Usage:
  python3 audit_electron.py --runs DIR --status FILE --site SITE_DIR --out OUT.json [--insights-from DIR]

--runs holds <slug>/telemetry.json (and insights.json unless --insights-from is given).
--insights-from is a directory of <slug>/insights.json copies, used when the run folder
has no insights.json. Status file is read only. Only status clean flights are candidates.
"""
import argparse, json, math, os, hashlib

JUMP_HOLD = 400.0

def ok(x):
    return isinstance(x, (int, float)) and not (isinstance(x, float) and (math.isnan(x) or math.isinf(x)))

def bad(x):
    return isinstance(x, float) and (math.isnan(x) or math.isinf(x))

def stage_metrics(T, A, S, idx):
    win = [i for i in idx if T[i] is not None and -5 <= T[i] <= 700]
    valid = [i for i in win if ok(A[i]) and ok(S[i])]
    vf = len(valid) / max(1, len(win))
    mxa = max([A[i] for i in valid] or [0])
    mxs = max([S[i] for i in valid] or [0])
    jumps = 0
    worst = 0
    for a, b in zip(valid, valid[1:]):
        dt = T[b] - T[a]
        if 0 < dt <= 1.5:
            dv = abs(S[b] - S[a]) / dt
            worst = max(worst, dv)
            if dv > 1500:
                jumps += 1
    return dict(n=len(idx), win=len(win), vf=round(vf, 2), mxa=mxa, mxs=mxs, jumps=jumps, worst=round(worst))

def audit_one(slug, run_dir, ins_path, deployed):
    f = {'fail': [], 'hold': [], 'note': []}
    try:
        raw = open(os.path.join(run_dir, 'telemetry.json'), 'rb').read()
        t = json.loads(raw)
        ins = json.load(open(ins_path))
    except Exception as e:
        f['fail'].append('load:' + repr(e))
        return f
    if t.get('schema') != 'flightreplay/1':
        f['fail'].append('schema')
    m = t.get('meta', {})
    if m.get('name') != slug:
        f['fail'].append('meta.name %s' % m.get('name'))
    if not m.get('title'):
        f['fail'].append('no title')
    if m.get('family') != 'electron':
        f['fail'].append('family %s' % m.get('family'))
    if slug in deployed:
        f['fail'].append('duplicate id in deploy')
    if ins.get('schema') is None or ins.get('name') != slug:
        f['fail'].append('insights name/schema')
    sha = ins.get('telemetry_sha256')
    if sha and sha != hashlib.sha256(raw).hexdigest():
        f['fail'].append('insights telemetry hash mismatch')
    V = t.get('vehicles') or {}
    if list(V) != ['rocket']:
        f['fail'].append('vehicles %s, expected single rocket track' % list(V))
        return f
    v = V['rocket']
    n = len(v.get('t', []))
    for k, a in v.items():
        if isinstance(a, list) and len(a) != n:
            f['fail'].append('%s len %d!=%d' % (k, len(a), n))
    T = v['t']
    tt = [x for x in T if ok(x)]
    if any(tt[i] >= tt[i + 1] for i in range(len(tt) - 1)):
        f['fail'].append('rocket t not strictly monotonic')
    alts = [x for x in v['alt_km'] if ok(x)]
    if alts and min(alts) < -1:
        f['fail'].append('alt<-1')
    text = raw.decode('utf-8', 'replace')
    if '–' in text or '—' in text:
        f['fail'].append('dash')
    pv = m.get('physics_validation') or {}
    f['physics_validation'] = {k: pv.get(k) for k in ('passed', 'spd_read_pct', 'alt_read_pct')}
    if pv.get('passed') is not True:
        f['fail'].append('physics_validation.passed %s' % pv.get('passed'))
    if not (isinstance(pv.get('spd_read_pct'), (int, float)) and pv['spd_read_pct'] > 90):
        f['fail'].append('speed read rate %s' % pv.get('spd_read_pct'))
    if not (isinstance(pv.get('alt_read_pct'), (int, float)) and pv['alt_read_pct'] > 90):
        f['fail'].append('altitude read rate %s' % pv.get('alt_read_pct'))
    meco = next((e for e in t.get('events', []) if e.get('key') == 'meco'), None)
    if not meco or not ok(meco.get('t')):
        f['fail'].append('no MECO event to split the rocket track')
        return f
    tm = meco['t']
    s1 = [i for i in range(n) if ok(T[i]) and T[i] <= tm]
    s2 = [i for i in range(n) if ok(T[i]) and T[i] > tm]
    A, S = v['alt_km'], v['speed_kmh']
    m1 = stage_metrics(T, A, S, s1)
    m2 = stage_metrics(T, A, S, s2)
    f['meco_t'] = tm
    f['m'] = {'stage1': m1, 'stage2': m2}
    if m1['vf'] < 0.75:
        f['fail'].append('stage1 valid %s' % m1['vf'])
    if not (60 <= m1['mxa'] <= 160):
        f['fail'].append('stage1 maxalt %s' % m1['mxa'])
    if not (3500 <= m1['mxs'] <= 10000):
        f['fail'].append('stage1 maxspeed %s' % m1['mxs'])
    if m1['jumps'] > 2:
        f['fail'].append('stage1 speed jumps %s' % m1['jumps'])
    if m2['vf'] < 0.75:
        f['fail'].append('stage2 valid %s' % m2['vf'])
    if m2['mxs'] < 24000:
        f['fail'].append('stage2 maxspeed %s' % m2['mxs'])
    if not (100 <= m2['mxa'] <= 500):
        f['fail'].append('stage2 maxalt %s' % m2['mxa'])
    if m2['jumps'] > 2:
        f['fail'].append('stage2 speed jumps %s worst %s' % (m2['jumps'], m2['worst']))
    # hold: implausible speed increases
    worst_up = 0
    hits = []
    prev = None
    for i in range(n):
        if not ok(S[i]) or not ok(T[i]):
            continue
        if prev is not None:
            dt = T[i] - T[prev]
            if 0 < dt <= 1.5:
                dv = (S[i] - S[prev]) / dt
                worst_up = max(worst_up, dv)
                if dv > JUMP_HOLD:
                    hits.append([T[prev], T[i], S[prev], S[i], round(dv)])
        prev = i
    f['worst_speed_increase_per_s'] = round(worst_up)
    if hits:
        f['hold'].append('implausible speed jump %s' % hits)
    # hold: truncated track
    seco = next((e for e in t.get('events', []) if e.get('key') == 'seco'), None)
    end_t = max(tt) if tt else None
    f['end_t'] = end_t
    f['seco_t'] = seco.get('t') if seco else None
    if seco is None:
        f['hold'].append('truncated track: no SECO event, track ends at T+%s' % end_t)
    if end_t is None or end_t < 500:
        f['hold'].append('truncated track: ends at T+%s, before T+500' % end_t)
    if m2['mxs'] < 24000 and 'stage2 maxspeed %s' % m2['mxs'] not in f['fail']:
        f['hold'].append('truncated track: stage2 max speed %s' % m2['mxs'])
    f['verdict'] = 'pass' if not f['fail'] and not f['hold'] else 'hold'
    return f

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--runs', required=True)
    ap.add_argument('--status', required=True)
    ap.add_argument('--site', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--insights-from')
    a = ap.parse_args()
    st = json.load(open(a.status))
    st = st.get('flights', st)
    deployed = {e['name'] for e in json.load(open(os.path.join(a.site, 'data', 'index.json')))}
    out = {}
    for slug, s in sorted(st.items()):
        if not slug.startswith('rl-') or s.get('status') != 'clean':
            continue
        run_dir = os.path.join(a.runs, slug)
        ins = os.path.join(run_dir, 'insights.json')
        if not os.path.exists(ins) and a.insights_from:
            ins = os.path.join(a.insights_from, slug, 'insights.json')
        r = audit_one(slug, run_dir, ins, deployed)
        r['status'] = s.get('status')
        out[slug] = r
    json.dump(out, open(a.out, 'w'), indent=1)
    for slug, r in out.items():
        print(slug.ljust(44), r.get('verdict'), r['fail'], r['hold'], r.get('worst_speed_increase_per_s'))

if __name__ == '__main__':
    main()
