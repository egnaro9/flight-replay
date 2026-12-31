import math
OMEGA=7.2921159e-5
RE=6378137.0
def sf_from_ef(vef, elev, az, alt_km, lat_deg):
    g=math.radians(elev); a=math.radians(az)
    r=RE+alt_km*1000
    vrot=OMEGA*r*math.cos(math.radians(lat_deg))
    vh=vef*math.cos(g)
    ve=vh*math.sin(a); vn=vh*math.cos(a); vu=vef*math.sin(g)
    return math.sqrt((ve+vrot)**2 + vn**2 + vu**2)
cases=[
 ('SA-9 IECO',2556.9,40.32,105.40,80.02,28.5,2975.1),
 ('SA-9 OECO',2697.8,36.65,105.49,89.05,28.5,3018.8),
 ('SA-9 S-IV',7254.5,-0.04,114.54,499.73,26.0,7678.5),
 ('SA-10 IECO',2564.19,39.516,95.642,79.32,28.5,2894.69),
 ('SA-10 OECO',2724.63,35.693,95.735,89.59,28.5,3058.05),
 ('SA-10 S-IV',7150.68,0.014,105.374,535.71,27.0,7591.41),
 ('SA-8 IECO',2562.8,39.205,105.732,79.19,28.53,2965.3),
 ('SA-8 OECO',2722.4,35.397,105.848,89.21,28.53,3047.9),
 ('SA-8 S-IV',7347.0,0.003,114.406,509.66,26.0,7671.6),
]
for n,vef,e,az,alt,lat,vs in cases:
    calc=sf_from_ef(vef,e,az,alt,lat)
    print(f'{n:12} calc {calc:8.1f} printed {vs:8.2f} diff {calc-vs:7.1f}')
