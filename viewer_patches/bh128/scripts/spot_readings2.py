import csv, json
R='/workspace/flight-replay-archive/wave2_runs/'
S='/workspace/bh128-work/stage_site/data/'
flights=['f9-20250831-starlink-10-14','f9-20250421-dragon-crs-2-spx-32','f9-20250227-nova-c-im-2-others','f9-20250723-tracers']
out={}
for s in flights:
    rows={int(round(float(r['mt']))):r for r in csv.DictReader(open(R+s+'/readings.csv')) if r['mt'] not in ('',None) and r['tb_reason']=='ok'}
    d=json.load(open(S+s+'.json'))
    print('==',s)
    res=[]
    for vn,v in d['vehicles'].items():
        idx={t:i for i,t in enumerate(v['t'])}
        for mt in [0,10,30,60,71,100,137,149,153,200,250,300,400,500]:
            if mt not in idx or mt not in rows: continue
            i=idx[mt]; r=rows[mt]
            line=(vn, mt, 'json spd', v['speed_kmh'][i], v['speed_status'][i], 'alt', v['alt_km'][i], v['alt_status'][i], '| raw L1', r['L1'], 'L2', r['L2'], 'R1', r['R1'], 'R2', r['R2'])
            print('  ', *line)
            res.append(line)
    out[s]=res
