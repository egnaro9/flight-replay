import json
S='/workspace/bh131-work/stage_site/data/'
for s in json.load(open('/workspace/bh131-work/added.json')):
    d=json.load(open(S+s+'.json'))
    a=d['anomalies']
    print(s, d['meta']['family'], d['meta']['title'], '|', d['meta']['site']['name'], a.get('status'), a.get('family_baseline_n'), len(a.get('flags') or []))
    print('   events', [(e['key'], e['t'], e.get('value'), e.get('time_uncertainty_s')) for e in d['events']])
n=json.load(open(S+'rl_electron_n101.json'))
print('n101', n['anomalies'].get('status'), n['anomalies'].get('family_baseline_n'), n['meta']['site'])
