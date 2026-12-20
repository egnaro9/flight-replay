
import sys
D=sys.argv[1] if len(sys.argv)>1 else '/workspace/bh84/site/'
s=open(D+'globe.js').read()
old="    const camAltKm = this.camMode === 'pad' ? 0.15 : Math.max(0, altKm);\n"
assert s.count(old)==1
s=s.replace(old,"""    // BH-84: a shot that follows the booster after separation takes its sky altitude from the booster, not the ship
    const bSkyAlt = folBoost && tvFirst && tvFirst.valid ? tvFirst.v.sample('alt_km', t) : NaN;
    const camAltKm = this.camMode === 'pad' ? 0.15 : Math.max(0, isNum(bSkyAlt) ? bSkyAlt : altKm);
""")
open(D+'globe.js','w').write(s)
print('ok')
