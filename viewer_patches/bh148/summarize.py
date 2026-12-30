import csv, collections, json, sys
for s in sys.argv[1:]:
    d=json.load(open(f'runs/{s}/telemetry.json'))
    print('=====', s, 'sev', d['meta']['timebase'].get('severity'), 'offset', d['meta'].get('clock_offset_s'))
    for w in d['warnings']: print('  W:', w[:260])
    rows=list(csv.DictReader(open(f'runs/{s}/telemetry.csv')))
    by=collections.defaultdict(list)
    for r in rows: by[r['vehicle']].append(r)
    for v,rs in by.items():
        n=len(rs)
        sc=collections.Counter(r['speed_status'] for r in rs); ac=collections.Counter(r['alt_status'] for r in rs)
        print(f'  {v} n={n} T+{rs[0]["t"]}..{rs[-1]["t"]} speed {dict(sc)} alt {dict(ac)}')
        # runs of non-read
        for key in ('speed_status','alt_status'):
            run=None
            for r in rs+[{'t':None,key:'read'}]:
                bad = r[key] not in ('read','filled')
                if bad and run is None: run=[r['t'], r['t'], r[key]]
                elif bad and run is not None: run[1]=r['t']; run[2]=run[2] if run[2]==r[key] else run[2]+'/'+r[key]
                elif not bad and run is not None:
                    print(f'     {key} {run[2]} T+{run[0]}..{run[1]}'); run=None
    print('  events:', [(e.get('key'), e.get('t'), e.get('vehicle'), e.get('value')) for e in d['events']])
