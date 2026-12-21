#!/usr/bin/env python3
"""BH-97 baker: ~60 to 80 km 'mid' regional satellite tier (about 30 to 40 m/px) for Flight Replay ($0 runtime, static WebP).
Sits between the 27 km pad patch (about 13 m/px) and the 400 km regional patch (about 176 m/px).
Source: Sentinel-2 cloudless 2024 by EOX IT Services GmbH (s2maps.eu), CC-BY-4.0. Contains modified Copernicus Sentinel data 2024.
Equirectangular (linear in lat and lon), north up, row 0 = latMax, RGB WebP. Edge feather is applied in the Earth shader.
Usage: python3 bake_mid_bh97.py [outdir]
"""
import io, json, math, os, sys, time, hashlib, urllib.request
import numpy as np
from PIL import Image
from scipy import ndimage
from concurrent.futures import ThreadPoolExecutor

N = 2048
UA = {'User-Agent': 'Mozilla/5.0 flightreplay-bake'}
EOX = 'https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/{z}/{y}/{x}.jpg'

def get(url, tries=6):
    err = None
    for i in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
        except Exception as e:
            err = e; time.sleep(1.5 * (i + 1))
    raise err

def merc(lat, lon, z):
    n = 2 ** z * 256.0
    return (lon + 180.0) / 360.0 * n, (0.5 - math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) / (2 * math.pi)) * n

def box(lat, lon, half_ns, half_ew):
    dlat = half_ns / 111.19; dlon = half_ew / (111.19 * math.cos(math.radians(lat)))
    return dict(latMin=round(lat - dlat, 6), latMax=round(lat + dlat, 6), lonMin=round(lon - dlon, 6), lonMax=round(lon + dlon, 6))

def s2_equirect(b, z):
    x0, y1 = merc(b['latMin'], b['lonMin'], z); x1, y0 = merc(b['latMax'], b['lonMax'], z)
    tx0, tx1, ty0, ty1 = int(x0 // 256), int(x1 // 256), int(y0 // 256), int(y1 // 256)
    mos = np.zeros(((ty1 - ty0 + 1) * 256, (tx1 - tx0 + 1) * 256, 3), np.uint8)
    def one(t):
        tx, ty = t
        im = Image.open(io.BytesIO(get(EOX.format(z=z, x=tx, y=ty)))).convert('RGB')
        mos[(ty - ty0) * 256:(ty - ty0 + 1) * 256, (tx - tx0) * 256:(tx - tx0 + 1) * 256] = np.asarray(im)
    tiles = [(tx, ty) for ty in range(ty0, ty1 + 1) for tx in range(tx0, tx1 + 1)]
    with ThreadPoolExecutor(6) as ex: list(ex.map(one, tiles))
    # pre-blur to avoid aliasing when downsampling the z13 mosaic to the 2048 grid
    src_px = (x1 - x0) / N
    sig = max(0.0, 0.45 * src_px)
    lats = b['latMax'] - (np.arange(N) + 0.5) / N * (b['latMax'] - b['latMin'])
    lons = b['lonMin'] + (np.arange(N) + 0.5) / N * (b['lonMax'] - b['lonMin'])
    nn = 2 ** z * 256.0
    xs = (lons + 180.0) / 360.0 * nn - tx0 * 256 - 0.5
    ys = (0.5 - np.log(np.tan(np.pi / 4 + np.radians(lats) / 2)) / (2 * np.pi)) * nn - ty0 * 256 - 0.5
    YY, XX = np.meshgrid(ys, xs, indexing='ij')
    chans = []
    for c in range(3):
        ch = mos[..., c].astype(float)
        if sig > 0.3: ch = ndimage.gaussian_filter(ch, sig)
        chans.append(ndimage.map_coordinates(ch, [YY, XX], order=1, mode='nearest'))
    return np.clip(np.stack(chans, -1), 0, 255).astype(np.uint8), len(tiles)

SITES = {
  'starbase':   dict(name='Starbase and Boca Chica, South Texas Gulf Coast (about 80 km, centred east of the pad)', c=(25.997, -97.010), h=(40.0, 40.0)),
  'canaveral':  dict(name='Cape Canaveral, Merritt Island and the Atlantic coast (about 80 km)', c=(28.560, -80.500), h=(40.0, 40.0)),
  'mahia':      dict(name='Mahia Peninsula and Hawke Bay, New Zealand (about 60 km)', c=(-39.240, 177.940), h=(30.0, 30.0)),
  'vandenberg': dict(name='Vandenberg and the Santa Barbara Channel coast (about 80 km)', c=(34.560, -120.640), h=(40.0, 40.0)),
}

def main():
    out = sys.argv[1] if len(sys.argv) > 1 else '.'
    only = sys.argv[2].split(',') if len(sys.argv) > 2 else list(SITES)
    os.makedirs(out, exist_ok=True)
    for k in only:
        s = SITES[k]; b = box(s['c'][0], s['c'][1], *s['h'])
        z = 13
        img, nt = s2_equirect(b, z)
        name = '%s_mid_2048.webp' % k
        path = os.path.join(out, name)
        Image.fromarray(img).save(path, 'WEBP', quality=74, method=6)
        meta = dict(site=k, name=s['name'], file=name, width=N, height=N, projection='equirectangular, linear in latitude and longitude, north up',
                    bbox=b, bytes=os.path.getsize(path), sha256=hashlib.sha256(open(path, 'rb').read()).hexdigest(), tiles=nt, zoom=z,
                    source='Sentinel-2 cloudless 2024 by EOX IT Services GmbH (s2maps.eu), CC-BY-4.0. Contains modified Copernicus Sentinel data 2024.')
        json.dump(meta, open(os.path.join(out, '%s_mid_meta.json' % k), 'w'), indent=1)
        print(name, meta['bytes'], b, nt, flush=True)

main()
