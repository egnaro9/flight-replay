import math
OMEGA=7.2921159e-5
RE=6378137.0
def ef_from_sf(vs, elev, az, alt_km, lat_deg, sign=1):
    g=math.radians(elev); a=math.radians(az)
    r=RE+alt_km*1000
    vrot=OMEGA*r*math.cos(math.radians(lat_deg))
    b=sign*2*math.cos(g)*math.sin(a)*vrot
    c=vrot*vrot-vs*vs
    disc=b*b-4*c
    return (-b+math.sqrt(disc))/2, vrot
cases=[
 ('SA-8 IECO',2965.3,39.295,105.732,79.19,28.53,2562.8),
 ('SA-8 OECO',3047.9,35.397,105.848,89.21,28.53,2722.6),
 ('SA-8 S-IV CO',7671.6,0.063,114.406,509.66,26.5,7347.0),
]
for n,vs,e,az,alt,lat,ef in cases:
    c1,vr=ef_from_sf(vs,e,az,alt,lat,1)
    c2,_=ef_from_sf(vs,e,az,alt,lat,-1)
    print(n,'vrot',round(vr,1),'plus',round(c1,1),'minus',round(c2,1),'printed',ef)
