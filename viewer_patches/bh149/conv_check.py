import math
OMEGA=7.2921159e-5
RE=6378137.0
def ef_from_sf(vs, elev, az, alt_km, lat_deg):
    g=math.radians(elev); a=math.radians(az)
    # earth rotation speed at radius
    r=RE+alt_km*1000
    vrot=OMEGA*r*math.cos(math.radians(lat_deg))
    # vs^2 = vef^2 + 2*vef*cos(g)*sin(a)*vrot + vrot^2
    b=2*math.cos(g)*math.sin(a)*vrot
    c=vrot*vrot-vs*vs
    disc=b*b-4*c
    return (-b+math.sqrt(disc))/2
cases=[
 # name, vs, elev, az, alt, lat, efv_printed
 ('SA-8 IECO',2965.3,39.295,105.732,79.19,28.5,2562.8),
 ('SA-8 OECO',3047.9,35.397,105.848,89.21,28.5,2722.6),
 ('SA-8 S-IV CO',7671.6,0.063,114.406,509.66,27.0,7347.0),
]
for n,vs,e,az,alt,lat,ef in cases:
    calc=ef_from_sf(vs,e,az,alt,lat)
    print(n, 'calc', round(calc,2), 'printed', ef, 'diff', round(calc-ef,2))
