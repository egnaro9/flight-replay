
import json, math, ephem
rows=json.load(open('/workspace/flight-replay-w/sun_rows.json'))
worst=dict(el=0,az=0,sub=0); n=0; out=[]
for r in rows:
    o=ephem.Observer(); o.lat=str(r['lat']); o.lon=str(r['lon']); o.elevation=0; o.pressure=0
    o.date=r['utc'].replace('T',' ').replace('Z','').split('.')[0]
    s=ephem.Sun(o)
    el=math.degrees(s.alt); az=math.degrees(s.az)
    # subsolar from ephem apparent coords
    g=ephem.Observer(); g.lat='0'; g.lon='0'; g.pressure=0; g.date=o.date
    s2=ephem.Sun(g)
    sublat=math.degrees(s2.dec); sublon=math.degrees(s2.ra - g.sidereal_time())
    sublon=(sublon+180)%360-180
    d=r['dir']; mlat=math.degrees(math.asin(d['y'])); mlon=math.degrees(math.atan2(-d['z'],d['x']))
    dsub=math.degrees(math.acos(max(-1,min(1,math.sin(math.radians(sublat))*math.sin(math.radians(mlat))+math.cos(math.radians(sublat))*math.cos(math.radians(mlat))*math.cos(math.radians(sublon-mlon))))))
    dez=abs(el-r['elev']); daz=abs((az-r['az']+180)%360-180)
    worst['el']=max(worst['el'],dez); worst['sub']=max(worst['sub'],dsub)
    if r['elev']>-0.5 and r['elev']<89: worst['az']=max(worst['az'],daz)
    n+=1
    if r['name'] in ('ss15','f9a','nrol','rl_electron_n101','bo_newglenn_ng2','ss14','f9b'):
        out.append((r['name'],r['utc'],'model el %.2f az %.2f | ephem el %.2f az %.2f | subsolar model %.2f,%.2f ephem %.2f,%.2f | sep %.3f deg'%(r['elev'],r['az'],el,az,mlat,mlon,sublat,sublon,dsub)))
print('n',n,'worst elev diff %.3f deg, worst az diff %.3f deg, worst subsolar sep %.3f deg'%(worst['el'],worst['az'],worst['sub']))
for o in out: print(*o)
