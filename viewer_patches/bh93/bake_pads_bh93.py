#!/usr/bin/env python3
"""BH-93 reproducible baker for Flight Replay static launchpad ground patches ($0 runtime).

Adds on top of the v6/v7 patches already shipped (starbase/canaveral/vandenberg *_sat_2048 and *_regional_2048):
  1. Mahia (Rocket Lab LC-1, NZ): mahia_sat_2048.webp (~27 km) and mahia_regional_2048.webp (~400 km),
     stitched from Sentinel-2 cloudless 2024 (EOX s2maps.eu, CC-BY-4.0). No public-domain aerial exists for NZ.
  2. Tight tier for the Starbase and Cape/KSC pad regions: <site>_tight_2048.webp, an RGBA patch of ~7 to 12 km
     (3 to 6 m/px) from USGS National Map ortho (Starbase) and USGS NAIP (Cape/KSC, Vandenberg).
     Alpha = aerial coverage x smooth border feather, so it blends into the 27 km patch with no seam.
All outputs are equirectangular (linear in lat and lon), north up, row 0 = latMax.
  3. Pad-scale ground tier <pad>_ground_2048.webp (+-1 km, ~1 m/px) draped on the 3D pad terrain disc.
Usage: python3 bake_pads_bh93.py [mahia|tight|ground|all] [outdir]
"""
import io, json, math, os, sys, time, urllib.request
import numpy as np
from PIL import Image
from scipy import ndimage

N = 2048
UA = {'User-Agent': 'Mozilla/5.0 flightreplay-bake'}
EARTH = os.environ.get('EARTH', '/workspace/flight-replay-pages-deploy/assets/earth/earth_day_4096.webp')

def get(url, tries=5):
    for i in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
        except Exception as e:
            err = e; time.sleep(1.5 * (i + 1))
    raise err

# ---------- Sentinel-2 cloudless (EOX) stitched and warped to equirectangular ----------
EOX = 'https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/{z}/{y}/{x}.jpg'
def merc(lat, lon, z):
    n = 2 ** z * 256.0
    x = (lon + 180.0) / 360.0 * n
    y = (0.5 - math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) / (2 * math.pi)) * n
    return x, y

def s2_equirect(b, z, n=N):
    x0, y1 = merc(b['latMin'], b['lonMin'], z); x1, y0 = merc(b['latMax'], b['lonMax'], z)
    tx0, tx1, ty0, ty1 = int(x0 // 256), int(x1 // 256), int(y0 // 256), int(y1 // 256)
    W = (tx1 - tx0 + 1) * 256; H = (ty1 - ty0 + 1) * 256
    mos = np.zeros((H, W, 3), np.uint8)
    from concurrent.futures import ThreadPoolExecutor
    def one(t):
        tx, ty = t
        im = Image.open(io.BytesIO(get(EOX.format(z=z, x=tx, y=ty)))).convert('RGB')
        mos[(ty - ty0) * 256:(ty - ty0 + 1) * 256, (tx - tx0) * 256:(tx - tx0 + 1) * 256] = np.asarray(im)
    tiles = [(tx, ty) for ty in range(ty0, ty1 + 1) for tx in range(tx0, tx1 + 1)]
    with ThreadPoolExecutor(6) as ex: list(ex.map(one, tiles))
    lats = b['latMax'] - (np.arange(n) + 0.5) / n * (b['latMax'] - b['latMin'])
    lons = b['lonMin'] + (np.arange(n) + 0.5) / n * (b['lonMax'] - b['lonMin'])
    nn = 2 ** z * 256.0
    xs = (lons + 180.0) / 360.0 * nn - tx0 * 256 - 0.5
    ys = (0.5 - np.log(np.tan(np.pi / 4 + np.radians(lats) / 2)) / (2 * np.pi)) * nn - ty0 * 256 - 0.5
    YY, XX = np.meshgrid(ys, xs, indexing='ij')
    out = np.stack([ndimage.map_coordinates(mos[..., c].astype(float), [YY, XX], order=1, mode='nearest') for c in range(3)], -1)
    return out, len(tiles)

def earth_sampler(b, n=N):
    E = np.asarray(Image.open(EARTH).convert('RGB')).astype(float); H, W, _ = E.shape
    lats = b['latMax'] - (np.arange(n) + 0.5) / n * (b['latMax'] - b['latMin'])
    lons = b['lonMin'] + (np.arange(n) + 0.5) / n * (b['lonMax'] - b['lonMin'])
    ys = (90 - lats) / 180 * H - 0.5; xs = (lons + 180) / 360 * W - 0.5
    YY, XX = np.meshgrid(ys, xs, indexing='ij')
    return np.stack([ndimage.map_coordinates(E[..., c], [YY, XX], order=1, mode='nearest') for c in range(3)], -1)

def feather(img, frac):
    d = np.minimum(np.minimum(*np.meshgrid(np.arange(N), np.arange(N), indexing='ij')),
                   np.minimum(*np.meshgrid(N - 1 - np.arange(N), N - 1 - np.arange(N), indexing='ij'))).astype(float)
    t = np.clip(d / (frac * N), 0, 1); return t * t * (3 - 2 * t)

def box(lat, lon, half_km_ns, half_km_ew):
    dlat = half_km_ns / 111.19; dlon = half_km_ew / (111.19 * math.cos(math.radians(lat)))
    return dict(latMin=lat - dlat, latMax=lat + dlat, lonMin=lon - dlon, lonMax=lon + dlon)

def save_webp(arr, path, q, alpha=None):
    rgb = np.clip(arr, 0, 255).astype(np.uint8)
    if alpha is not None:
        im = Image.fromarray(np.dstack([rgb, np.clip(alpha * 255, 0, 255).astype(np.uint8)]), 'RGBA')
        im.save(path, 'WEBP', quality=q, method=6, alpha_quality=80)
    else:
        Image.fromarray(rgb).save(path, 'WEBP', quality=q, method=6)
    return os.path.getsize(path)

def bake_mahia(out):
    lat, lon = -39.2610, 177.8650     # LC-1B, Mahia Peninsula
    res = {}
    for kind, b, z, q, fe in (('sat', box(lat, lon, 15.0, 15.0), 14, 80, 0.07),
                              ('regional', box(lat, lon, 200.0, 180.0), 10, 78, 0.0)):
        img, nt = s2_equirect(b, z)
        if fe > 0:
            t = feather(img, fe)[..., None]; img = img * t + earth_sampler(b) * (1 - t)
        name = 'mahia_%s_2048.webp' % kind
        nbytes = save_webp(img, os.path.join(out, name), q)
        meta = dict(site='mahia', name='Mahia Peninsula, Hawke\'s Bay, New Zealand (Rocket Lab LC-1)', file=name, width=N, height=N,
                    projection='equirectangular, linear in latitude and longitude, north up', bbox=b, bytes=nbytes, tiles=nt, zoom=z,
                    source='Sentinel-2 cloudless 2024 by EOX IT Services GmbH (s2maps.eu), CC-BY-4.0. Contains modified Copernicus Sentinel data 2024.')
        json.dump(meta, open(os.path.join(out, 'mahia_%s_meta.json' % kind), 'w'), indent=1)
        res[name] = nbytes; print(name, nbytes, b)
    return res

TIGHT = {
  'starbase':   dict(bbox=dict(latMin=25.960, latMax=26.030, lonMin=-97.190, lonMax=-97.120), src='usgs_ortho'),
  'canaveral':  dict(bbox=dict(latMin=28.525, latMax=28.645, lonMin=-80.645, lonMax=-80.535), src='naip'),
  # vandenberg: no public aerial coverage over the base interior (USGS ortho and NAIP return nodata), so no tight tier
}
USGS_ORTHO = 'https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/export?bbox={lonMin},{latMin},{lonMax},{latMax}&bboxSR=4326&imageSR=4326&size={s},{s}&format=png&f=image'
NAIP = 'https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPImagery/ImageServer/exportImage?bbox={lonMin},{latMin},{lonMax},{latMax}&bboxSR=4326&imageSR=4326&size={s},{s}&format=jpgpng&f=image'

def fetch_aerial(b, url):
    # fetch in 2x2 quadrants of 1024 px each (service-friendly), then assemble
    A = np.zeros((N, N, 4), np.uint8); h = N // 2
    for qy in range(2):
        for qx in range(2):
            lonw = (b['lonMax'] - b['lonMin']) / 2; latw = (b['latMax'] - b['latMin']) / 2
            sb = dict(lonMin=b['lonMin'] + qx * lonw, lonMax=b['lonMin'] + (qx + 1) * lonw,
                      latMax=b['latMax'] - qy * latw, latMin=b['latMax'] - (qy + 1) * latw, s=h)
            im = Image.open(io.BytesIO(get(url.format(**sb)))).convert('RGBA')
            A[qy * h:(qy + 1) * h, qx * h:(qx + 1) * h] = np.asarray(im.resize((h, h)))
    return A

def bake_tight(out, only=None):
    res = {}
    for site, c in TIGHT.items():
        if only and site not in only: continue
        b = c['bbox']; A = fetch_aerial(b, USGS_ORTHO if c['src'] == 'usgs_ortho' else NAIP)
        rgb = A[..., :3].astype(int); mn = rgb.min(-1); mx = rgb.max(-1)
        nod = (A[..., 3] < 8) | ((mn >= 245) & (mx - mn <= 6)) | (mx <= 3)
        lab, n = ndimage.label(nod)
        if n:
            sz = np.bincount(lab.ravel()); sz[0] = 0; nod = (sz > 1500)[lab]
        valid = ndimage.binary_erosion(~nod, iterations=6)
        a = ndimage.gaussian_filter(valid.astype(float), 14.0)
        a = np.clip((a - 0.5) * 2.0, 0, 1)
        alpha = a * feather(None, 0.08)
        # fill invalid colours with local valid colour so webp edge pixels do not bleed black or white
        idx = ndimage.distance_transform_edt(nod, return_distances=False, return_indices=True)
        filled = A[..., :3][tuple(idx)].astype(float)
        name = '%s_tight_2048.webp' % site
        nbytes = save_webp(filled, os.path.join(out, name), 76, alpha=alpha)
        mw = (b['lonMax'] - b['lonMin']) * 111.19 * math.cos(math.radians((b['latMin'] + b['latMax']) / 2))
        mh = (b['latMax'] - b['latMin']) * 111.19
        meta = dict(site=site, file=name, width=N, height=N, mode='RGBA', bbox=b, bytes=nbytes,
                    extentKm=dict(eastWest=round(mw, 2), northSouth=round(mh, 2)), metersPerPixel=round(mw * 1000 / N, 2),
                    projection='equirectangular, linear in latitude and longitude, north up, row 0 = latMax',
                    alpha='aerial coverage mask x smooth 8 percent border feather',
                    source=('USGS The National Map orthoimagery (USGSImageryOnly), public domain' if c['src'] == 'usgs_ortho'
                            else 'USGS National Agriculture Imagery Program (NAIP) via imagery.nationalmap.gov, public domain'),
                    nodataFraction=round(float(nod.mean()), 3))
        json.dump(meta, open(os.path.join(out, '%s_tight_meta.json' % site), 'w'), indent=1)
        res[name] = nbytes; print(name, nbytes, meta['extentKm'], meta['metersPerPixel'], 'nodata', meta['nodataFraction'])
    return res

# ---------- BH-93 pad-scale ground tier (draped on the 3D pad's coastal terrain disc) ----------
# The 3D pad is drawn about 126x larger than the globe, so its terrain disc shows only ~0.7 km of real ground.
# These +-1.0 km boxes (about 1 m/px) are mapped 1:1 onto that disc in sim_vehicles.js.
GROUND = {
  'starbase': dict(lat=25.9960, lon=-97.1550, src='usgs_ortho'),
  'slc40':    dict(lat=28.5619, lon=-80.5772, src='naip'),
  'lc39a':    dict(lat=28.6083, lon=-80.6041, src='naip'),
  'lc39b':    dict(lat=28.6272, lon=-80.6208, src='naip'),
  'lc36':     dict(lat=28.4696, lon=-80.5393, src='naip'),
}
GROUND_HALF_KM = 1.0

def bake_ground(out, only=None, q=68):
    res = {}
    for site, c in GROUND.items():
        if only and site not in only: continue
        b = box(c['lat'], c['lon'], GROUND_HALF_KM, GROUND_HALF_KM)
        url = USGS_ORTHO if c['src'] == 'usgs_ortho' else NAIP
        A = np.asarray(Image.open(io.BytesIO(get(url.format(s=N, **b)))).convert('RGBA'))
        rgb = A[..., :3].astype(int)
        nod = (A[..., 3] < 8) | ((rgb.min(-1) >= 245) & (rgb.max(-1) - rgb.min(-1) <= 6)) | (rgb.max(-1) <= 3)
        frac = float(nod.mean())
        if frac > 0.02:
            idx = ndimage.distance_transform_edt(nod, return_distances=False, return_indices=True)
            rgb = A[..., :3][tuple(idx)].astype(int)
        name = '%s_ground_2048.webp' % site
        if c['src'] == 'naip':   # NAIP carries film grain that costs bytes and adds nothing at pad scale
            rgb = np.stack([ndimage.gaussian_filter(rgb[..., k].astype(float), 0.8) for k in range(3)], -1)
        qq = q
        nbytes = save_webp(rgb.astype(float), os.path.join(out, name), qq)
        while nbytes > 450000 and qq > 40:   # keep each pad lean
            qq -= 6; nbytes = save_webp(rgb.astype(float), os.path.join(out, name), qq)
        meta = dict(site=site, file=name, width=N, height=N, bbox=b, quality=qq, center=dict(lat=c['lat'], lon=c['lon']), halfKm=GROUND_HALF_KM,
                    metersPerPixel=round(2 * GROUND_HALF_KM * 1000 / N, 3), bytes=nbytes, nodataFraction=round(frac, 4),
                    projection='equirectangular, linear in latitude and longitude, north up, row 0 = latMax',
                    source=('USGS The National Map orthoimagery, public domain' if c['src'] == 'usgs_ortho' else 'USGS NAIP, public domain'))
        json.dump(meta, open(os.path.join(out, '%s_ground_meta.json' % site), 'w'), indent=1)
        res[name] = nbytes; print(name, nbytes, 'nodata', meta['nodataFraction'], flush=True)
    return res


if __name__ == '__main__':
    what = sys.argv[1] if len(sys.argv) > 1 else 'all'
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'out')
    os.makedirs(out, exist_ok=True)
    if what in ('mahia', 'all'): bake_mahia(out)
    if what in ('tight', 'all'): bake_tight(out)
    if what in ('ground', 'all'): bake_ground(out)
