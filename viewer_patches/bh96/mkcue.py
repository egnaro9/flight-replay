import json, sys
site='/workspace/bh96/site'
params=json.load(open('/workspace/bh96/pad_params.json'))
d=json.load(open('/workspace/bh94/site/verify/ss15.json'))
cues=d['camera_cues']
c1=cues[1]; assert c1['t']==5.8 and c1['cam']=='chase'
CUT=params.get('cut',10.0)
# chase cue: keep keyframes up to the cut (dt 4.2 = T+10), drop the unused later ones
ks=c1['shot']['k']
keep=[k for k in ks if k['dt']<=CUT-5.8+0.0001]
nxt=[k for k in ks if k['dt']>CUT-5.8+0.0001][0]
# add an exact keyframe at the cut by interpolating (smoothstep, same as resolveShot) so the last chase frame is unchanged
import math
a=keep[-1]; b=nxt
u=(CUT-5.8-a['dt'])/(b['dt']-a['dt']); s=u*u*(3-2*u)
if abs(CUT-5.8-a['dt'])>1e-6:
    k={'dt':round(CUT-5.8,3),'frame':'world'}
    for key in ('az','el','dist','fov','sx','sy'):
        k[key]=round(a[key]+(b[key]-a[key])*s,3)
    keep.append(k)
c1['shot']['k']=keep
c1['note']='aerial tracking shot of climbing Starship (BH-92 webcast-measured keyframes T+8..T+10, BH-96 cut to the PAD cue at T+10)'
pad={'t':CUT,'cam':'pad','note':'BH-96 ground based telephoto tracking camera looking up at the pitching stack (T+10 to T+32)','shot':params['shot']}
cues=[c for c in cues if not (c.get('cam')=='pad' and c['t']==CUT)]
cues.insert(2,pad)
d['camera_cues']=cues
open(site+'/verify/ss15.json','w').write(json.dumps(d,indent=2,ensure_ascii=True))
print('cues',[(c['t'],c['cam']) for c in cues][:5])
