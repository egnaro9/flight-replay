
import sys, os
src=sys.argv[1]; dst=sys.argv[2]
s=open(src).read()
old='"source":"webcast frame T+6:10 (3.0 km descent, nose-down engines-up orientation)"}]}'
assert s.count(old)==1
new='"source":"webcast frame T+6:10 (3.0 km descent, nose-down engines-up orientation)"},{"vehicle":"booster","t":378,"nose_elev_deg":80,"source":"webcast frame T+6:20 (0.7 km, landing burn, engines down, nose up, BH-84)"}]}'
open(dst,'w').write(s.replace(old,new))
print('data ok')
