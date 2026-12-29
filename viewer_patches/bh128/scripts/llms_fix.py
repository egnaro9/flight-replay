import json, re
p='stage_site/llms.txt'
t=open(p,encoding='utf-8').read()
live={e['name'] for e in json.load(open('live_base/site/data/index.json'))}
idx=[e['name'] for e in json.load(open('stage_site/data/index.json'))]
new=[n for n in idx if n not in live]
lines=t.split('\n')
fixed=0
for i,l in enumerate(lines):
    for s in new:
        if '/flights/'+s+'/' in l and l.startswith('- ['):
            orig=l
            if 'Max Q' not in l:
                l=l.replace('Kennedy, ','Kennedy, Max Q -- (--), ',1).replace('Canaveral, ','Canaveral, Max Q -- (--), ',1).replace('Vandenberg, ','Vandenberg, Max Q -- (--), ',1)
            if 'MECO' not in l:
                l=l.replace('. [Chase Sim]',', MECO -- (--). [Chase Sim]',1)
            if l!=orig:
                fixed+=1; print(l)
            lines[i]=l
open(p,'w',encoding='utf-8').write('\n'.join(lines))
print('fixed',fixed)
csv=[l for l in lines if l.startswith('- ') and not l.startswith('- [') and '/telemetry.csv' in l]
cs={re.search(r'/flights/([^/]+)/',l).group(1) for l in csv}
cat=[l for l in lines if l.startswith('- [') and '/flights/' in l]
ct=[re.search(r'/flights/([^/]+)/',l).group(1) for l in cat]
print('in cat not csv', sorted(set(ct)-cs))
print('cat order follows index', ct==[n for n in idx if n in set(ct)])
cv=[re.search(r'/flights/([^/]+)/',l).group(1) for l in csv]
print('csv order follows index', cv==[n for n in idx if n in set(cv)])
