import math
OMEGA=7.2921159e-5
RE=6378137.0
def sf_from_ef(vef, elev, az, alt_km, lat_deg, cross_v=0.0):
    g=math.radians(elev); a=math.radians(az)
    r=RE+alt_km*1000
    vrot=OMEGA*r*math.cos(math.radians(lat_deg))
    vh=vef*math.cos(g)
    ve=vh*math.sin(a)
    vn=vh*math.cos(a)
    vu=vef*math.sin(g)
    # cross range velocity is perpendicular; already included if az is heading
    vs=math.sqrt((ve+vrot)**2 + vn**2 + vu**2)
    return vs, vrot
cases=[
 ('SA-8 IECO',2562.8,39.205,105.732,79.19,28.53,2965.3),
 ('SA-8 OECO',2722.4,35.397,105.848,89.21,28.53,3047.9),
 ('SA-8 S-IV CO',7347.0,0.003,114.406,509.66,26.0,7671.6),
]
for n,vef,e,az,alt,lat,vs in cases:
    calc,vr=sf_from_ef(vef,e,az,alt,lat)
    print(n,'calc SFV',round(calc,1),'printed',vs,'diff',round(calc-vs,1),'vrot',round(vr,1))
