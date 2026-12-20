
import sys, json, os
D=sys.argv[1] if len(sys.argv)>1 else '/workspace/bh84/site/'
s=open(D+'globe.js').read()
old="""        const bc = attCues.find((x) => x && (x.vehicle === 'booster' || x.vehicle === 'first') && isNum(x.t) && isNum(x.nose_elev_deg));
        if (bc && t > bc.t - 25) {
          const w = smooth(bc.t - 20, bc.t, t);
"""
new="""        // BH-84: several booster attitude cues are keyframes (smooth blend between them, last one holds); one cue behaves as before
        const bcs = attCues.filter((x) => x && (x.vehicle === 'booster' || x.vehicle === 'first') && isNum(x.t) && isNum(x.nose_elev_deg)).sort((a, b) => a.t - b.t);
        const bc0 = bcs.length ? bcs[0] : null;
        if (bc0 && t > bc0.t - 25) {
          const w = smooth(bc0.t - 20, bc0.t, t);
          let kA = 0;
          while (kA < bcs.length - 1 && bcs[kA + 1].t <= t) kA++;
          const cA = bcs[kA], cB = bcs[kA + 1] || null;
          const bc = { t: bc0.t, nose_elev_deg: (cB && t > cA.t) ? cA.nose_elev_deg + (cB.nose_elev_deg - cA.nose_elev_deg) * smooth(cA.t, cB.t, t) : cA.nose_elev_deg };
"""
assert s.count(old)==1
s=s.replace(old,new)
open(D+'globe.js','w').write(s)
print('globe ok')
