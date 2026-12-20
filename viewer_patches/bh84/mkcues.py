
import json,sys
base=json.load(open('/workspace/bh84/cues_base.json'))
shots=json.load(open(sys.argv[1]))   # {cue_index(1-based): shot}; shot may carry _cam to override the cue camera
for i,c in enumerate(base):
    s=shots.get(str(i+1))
    if s is not None:
        s=dict(s)
        if '_cam' in s: c['cam']=s.pop('_cam')
        c['shot']=s
json.dump(base,open(sys.argv[2],'w'),indent=1)
