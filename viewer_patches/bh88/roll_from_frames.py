#!/usr/bin/env python3
"""
Measure Starship S42 body roll_deg from real ss15 onboard webcast frames.
Uses Earth blue-atmosphere/ocean limb vs black space for high-altitude frames
(T+149..T+555) and downrange Gulf-of-Mexico ocean vs uprange Texas land for
low-altitude ascent frames (T+33..T+93), since both nadir (-up) and downrange
(+fwdH) project along -back0 perpendicular to the nose axis.
"""
import json, math, os
import numpy as np
from PIL import Image, ImageDraw

FRAMES_DIR = "/workspace/bh84/webcast_frames"
OUT_JSON = "/workspace/bh88/measured_roll.json"
OUT_DIAG = "/workspace/bh88/shots/roll_measurement_diag.png"

ONBOARD_FRAMES = [
    ("c03_onboard_start_T+0033.3.png", 33.3, "low_alt"),
    ("c03_onboard_mid_T+0047.2.png",   47.25, "low_alt"),
    ("c05_onboard_start_T+0092.5.png", 92.5, "mid_alt"),
    ("c05_onboard_mid_T+0149.2.png",   149.15, "limb"),
    ("c05_onboard_late_T+0202.8.png",  202.8, "limb"),
    ("c09_onboard_start_T+0405.3.png", 405.3, "limb"),
    ("c09_onboard_mid_T+0406.4.png",   406.35, "limb"),
    ("c11_onboard_start_T+0414.3.png", 414.3, "limb"),
    ("c11_onboard_mid_T+0486.0.png",   486.05, "limb"),
    ("c11_onboard_late_T+0554.8.png",  554.8, "limb_glare"),
]

def make_bg_mask(h, w):
    yy, xx = np.mgrid[0:h, 0:w]
    xn = xx / float(w)
    yn = yy / float(h)
    mask = yn < 0.84
    hull_upper = xn < (0.33 + 0.52 * yn)
    hull_lower = yn < (0.98 - 0.72 * xn)
    hull = hull_upper & hull_lower & (xn < 0.63)
    mask = mask & (~hull)
    return mask, xn, yn

results = []
tiles = []

for fname, t_sec, mode in ONBOARD_FRAMES:
    path = os.path.join(FRAMES_DIR, fname)
    im = Image.open(path).convert("RGB")
    arr = np.asarray(im, dtype=np.float32) / 255.0
    h, w, _ = arr.shape
    mask, xn, yn = make_bg_mask(h, w)
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b

    bg_use = mask.copy()
    if mode == "limb":
        if 395 <= t_sec <= 425:
            sun_mask = ((xn - 0.85)**2 + (yn - 0.16)**2) < 0.16**2
            bg_use = bg_use & (~sun_mask)
        earth_px = bg_use & ((lum > 0.18) | (b > 0.24))
        space_px = bg_use & (lum < 0.08) & (b < 0.10)
        ex, ey = xn[earth_px].mean(), yn[earth_px].mean()
        sx, sy = xn[space_px].mean(), yn[space_px].mean()
    elif mode == "limb_glare":
        # T+554.8 has heavy white sun glare on the right; detect the blue Earth limb (b - r > 0.06) vs dark space
        earth_px = bg_use & ((b - r) > 0.06) & (b > 0.25)
        space_px = bg_use & (lum < 0.10)
        ex, ey = xn[earth_px].mean(), yn[earth_px].mean()
        sx, sy = xn[space_px].mean(), yn[space_px].mean()
    else:
        # Low/mid alt: downrange Gulf of Mexico is deep blue (b - r > 0.08), uprange Texas land/coast is warmer/tan
        if t_sec < 60:
            plume_mask = (xn > 0.52) & (xn < 0.88) & (yn > 0.18) & (yn < 0.62) & (lum > 0.55)
            bg_use = bg_use & (~plume_mask)
        blueness = b - 0.5 * (r + g)
        # Gulf (downrange = -back0 direction) is bluer; land (uprange = +back0 direction) is warmer
        gulf_px = bg_use & (blueness > np.percentile(blueness[bg_use], 70))
        land_px = bg_use & (blueness < np.percentile(blueness[bg_use], 30))
        ex, ey = xn[gulf_px].mean(), yn[gulf_px].mean()
        sx, sy = xn[land_px].mean(), yn[land_px].mean()

    dx = ex - sx
    dy = -(ey - sy)
    norm = math.hypot(dx, dy) + 1e-9
    nx, ny = dx / norm, dy / norm
    roll_deg = math.degrees(math.atan2(nx, -ny))
    # Unwrap to continuous [0, 360) range so interpolation never wraps backwards
    if roll_deg < 0:
        roll_deg += 360.0

    results.append({
        "file": fname,
        "t": t_sec,
        "mode": mode,
        "earth_centroid": [round(float(ex), 3), round(float(ey), 3)],
        "space_centroid": [round(float(sx), 3), round(float(sy), 3)],
        "nadir_dir_screen": [round(float(nx), 3), round(float(ny), 3)],
        "roll_deg": round(float(roll_deg), 1),
    })

    tw, th = 427, 240
    tile = im.resize((tw, th), Image.Resampling.BILINEAR)
    dr = ImageDraw.Draw(tile)
    cx, cy = int(tw * 0.72), int(th * 0.50)
    ax, ay = int(cx + nx * 55), int(cy - ny * 55)
    dr.line([(cx, cy), (ax, ay)], fill=(255, 220, 40), width=3)
    dr.ellipse([(cx - 4, cy - 4), (cx + 4, cy + 4)], fill=(255, 220, 40))
    dr.ellipse([(int(ex * tw) - 5, int(ey * th) - 5), (int(ex * tw) + 5, int(ey * th) + 5)], outline=(80, 255, 120), width=2)
    dr.ellipse([(int(sx * tw) - 5, int(sy * th) - 5), (int(sx * tw) + 5, int(sy * th) + 5)], outline=(255, 80, 80), width=2)
    dr.rectangle([(4, 4), (270, 24)], fill=(0, 0, 0))
    dr.text((8, 7), f"T+{t_sec:.1f}s  roll={roll_deg:.1f} deg ({mode})", fill=(255, 255, 255))
    tiles.append(tile)

grid = Image.new("RGB", (427 * 2, 240 * 5), (16, 16, 16))
for idx, tile in enumerate(tiles):
    r_i, c_i = divmod(idx, 2)
    grid.paste(tile, (c_i * 427, r_i * 240))
grid.save(OUT_DIAG)

with open(OUT_JSON, "w") as f:
    json.dump(results, f, indent=2)

for r in results:
    print(f"T+{r['t']:5.1f}s ({r['mode']:10s}): roll={r['roll_deg']:5.1f} deg  nadir={r['nadir_dir_screen']}")
